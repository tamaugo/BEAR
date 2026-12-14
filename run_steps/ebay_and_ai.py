"""BEAR v2 shared code: env loading (never printed), eBay Browse search with disk
cache, OpenRouter chat + Jev decisions calls with a call log.

Secrets: loaded from BEAR/.env into this process only. Nothing here ever prints,
logs or returns a secret value.
"""
import base64, contextlib, hashlib, json, os, sys, threading, time, urllib.error, urllib.parse, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "run_steps"))
import jev_client  # noqa: E402

CACHE = ROOT / "run_steps" / "cache"
CACHE.mkdir(parents=True, exist_ok=True)
LEDGER = Path(os.environ.get("BEAR_SPEND_LEDGER") or ROOT / "run_steps" / "spend.jsonl")   # the Discord bot gives each run its own
PHOTO_EXT = (".jpg", ".jpeg", ".png", ".webp")   # photos BEAR reads; everything else in the folder is ignored


def _env(name):
    v = os.environ.get(name)
    if v:
        return v.strip()
    v = jev_client._parse_dotenv(jev_client.ENV_FILE).get(name)
    if not v:
        raise RuntimeError(f"{name} missing from environment/.env")
    return v.strip()


def tokens(usage):
    """Token counts from an OpenRouter usage block, for the call log: prompt, completion, reasoning."""
    usage = usage or {}
    return {"prompt_tokens": usage.get("prompt_tokens"), "completion_tokens": usage.get("completion_tokens"),
            "reasoning_tokens": (usage.get("completion_tokens_details") or {}).get("reasoning_tokens")}


_thread_spend = threading.local()
_spend_lock = threading.Lock()
_log_fields = threading.local()


@contextlib.contextmanager
def log_as(**fields):
    """Every call log line this thread writes inside the block also carries these fields: step (the /run
    step), photo (the part photo) and why (why the call was made). Blocks inside blocks add to them."""
    before = getattr(_log_fields, "fields", {})
    _log_fields.fields = {**before, **fields}
    try:
        yield
    finally:
        _log_fields.fields = before


def short(text, n=300):
    """What a call found, for the call log: one line, at most n characters."""
    text = " ".join(str(text or "").split())
    return text if len(text) <= n else text[:n - 1] + "…"


@contextlib.contextmanager
def track_spend():
    """Track USD spend logged by this thread inside the block (safe when photos run in parallel)."""
    bucket = [0.0]
    buckets = getattr(_thread_spend, "buckets", None)
    if buckets is None:
        buckets = []
        _thread_spend.buckets = buckets
    buckets.append(bucket)
    try:
        yield bucket
    finally:
        buckets.pop()


def all_at_once(fn, jobs, workers=6):
    """[fn(job) for job in jobs], with up to `workers` running at the same time, in the same order.
    Spend logged inside fn still counts towards the caller's track_spend totals, and its call log
    lines carry the caller's log_as fields. If a job raises,
    the first failing job's error (in order) is raised, as a loop would."""
    jobs = list(jobs)
    if len(jobs) <= 1:
        return [fn(j) for j in jobs]
    caller = getattr(_thread_spend, "buckets", None)
    fields = getattr(_log_fields, "fields", {})

    def run(job):
        _thread_spend.buckets, _log_fields.fields = caller, fields
        try:
            return fn(job)
        finally:
            _thread_spend.buckets, _log_fields.fields = None, {}
    import concurrent.futures as cf
    with cf.ThreadPoolExecutor(min(workers, len(jobs))) as ex:
        return list(ex.map(run, jobs))


_spend_cache = {"path": None, "mtime_ns": None, "size": None, "total": 0.0}


def log_spend(kind, model, cost, extra=None, usage=None):
    """One call log line: what was called, its cost and the token counts (prompt, completion, reasoning)
    when known, the log_as fields (step, photo, why), and extra (tag, what it found, seconds, error,
    pushed_back)."""
    amt = float(cost or 0)
    line = json.dumps({"t": time.time(), "kind": kind, "model": model, "cost": cost, **tokens(usage),
                       **getattr(_log_fields, "fields", {}), **(extra or {})}) + "\n"
    with _spend_lock:
        with LEDGER.open("a") as f:
            f.write(line)
        if _spend_cache["path"] == LEDGER:
            try:
                st = LEDGER.stat()
                _spend_cache["total"] += amt
                _spend_cache["mtime_ns"] = st.st_mtime_ns
                _spend_cache["size"] = st.st_size
            except OSError:
                _spend_cache["path"] = None
    buckets = getattr(_thread_spend, "buckets", None)
    if buckets:
        with _spend_lock:   # helper threads from all_at_once add to the same totals
            for b in buckets:
                b[0] += amt


def total_spend():
    if not LEDGER.exists():
        return 0.0
    with _spend_lock:
        try:
            st = LEDGER.stat()
        except OSError:
            return 0.0
        if (_spend_cache["path"] == LEDGER and _spend_cache["mtime_ns"] == st.st_mtime_ns
                and _spend_cache["size"] == st.st_size):
            return _spend_cache["total"]
        total = sum(json.loads(l).get("cost") or 0 for l in LEDGER.read_text().splitlines() if l.strip())
        _spend_cache.update(path=LEDGER, mtime_ns=st.st_mtime_ns, size=st.st_size, total=total)
        return total


_SPEND_AT_IMPORT = total_spend()  # per-run cap: only spend since this process started counts


def _check_cap():
    raw = os.environ.get("BEAR_RUN_CAP_USD", "1.00")
    try:
        cap = float(raw)
    except ValueError:   # say what is wrong, not "could not convert string to float" on every photo
        raise RuntimeError(f"BEAR_RUN_CAP_USD in .env must be a number only (no comment after it), not {raw!r}") from None
    s = total_spend() - _SPEND_AT_IMPORT
    if s >= cap:
        raise RuntimeError(f"spend cap reached: ${s:.4f} this run (cap ${cap:.2f})")


# ---------------- eBay ----------------
_tok = {"v": None, "exp": 0}


def ebay_calls_file(day=None):
    """Where today's eBay API calls are counted: one byte per call, so the file's size is the count.
    One file a day (UTC), shared by every run and #part-id; the bot reads it and warns the error
    channel at 80% of eBay's daily allowance (discordbot/upkeep.py)."""
    return CACHE / f"calls-ebay-{day or time.strftime('%Y-%m-%d', time.gmtime())}.count"


def count_ebay_call():
    """Count one real call to eBay (a saved search read from the cache is not a call). Appending a
    byte is safe with several runs at once. Never raises: counting must not cost a part."""
    try:
        with ebay_calls_file().open("ab") as f:
            f.write(b".")
    except OSError:
        pass


# eBay hiccups (HTTP 429/5xx, a timeout, a dropped connection) are retried with backoff,
# 2+4+8s (or Retry-After), before a search counts as "eBay Lookup Unavailable". Other 4xx
# answers mean the request itself is wrong, so they are not retried.
EBAY_ATTEMPTS = 4
EBAY_DOWN_AFTER = 3   # this many searches in a row failing even with retries = eBay is down: later
_ebay_fails = [0]     # searches try once, no backoff, until one works (a run can't stall for hours)
EBAY_CONCURRENCY = 16  # max live eBay searches in flight at once across all parts (avoids 429 bursts)
_ebay_slots = threading.Semaphore(EBAY_CONCURRENCY)   # per process: each run is its own process
_tok_lock = threading.Lock()
_fails_lock = threading.Lock()
NETWORK_ERRORS = (urllib.error.URLError, TimeoutError, ConnectionError)


def _ebay_failed():
    """One more search (or login) failed even with its retries."""
    with _fails_lock:
        _ebay_fails[0] += 1


def _ebay_down():
    return _ebay_fails[0] >= EBAY_DOWN_AFTER


def _transient(e):
    return isinstance(e, NETWORK_ERRORS) and not isinstance(e, urllib.error.HTTPError) or \
        isinstance(e, urllib.error.HTTPError) and (e.code == 429 or e.code >= 500)


def answered_429(e):
    """1 when e is the service answering HTTP 429 (too many requests), else 0."""
    return int(isinstance(e, urllib.error.HTTPError) and e.code == 429)


def pushed_back_field(n):
    """The call log field for a call that got n 429 answers; nothing when it got none."""
    return {"pushed_back": n} if n else {}


def ebay_token():
    if _tok["v"] and time.time() < _tok["exp"] - 60:
        return _tok["v"]
    waited_from = time.time()
    with _tok_lock:
        if _tok["v"] and time.time() < _tok["exp"] - 60:
            return _tok["v"]
        if _tok.get("failed_at", 0) >= waited_from:   # the login this thread waited on failed
            raise RuntimeError(_tok["error"])
        basic = base64.b64encode(f"{_env('EBAY_APP_ID')}:{_env('EBAY_CERT_ID')}".encode()).decode()
        body = urllib.parse.urlencode({"grant_type": "client_credentials",
                                       "scope": "https://api.ebay.com/oauth/api_scope"}).encode()
        attempts = 1 if _ebay_down() else EBAY_ATTEMPTS   # eBay down: fail fast
        for attempt in range(attempts):
            req = urllib.request.Request("https://api.ebay.com/identity/v1/oauth2/token", data=body, method="POST")
            req.add_header("Content-Type", "application/x-www-form-urlencoded")
            req.add_header("Authorization", f"Basic {basic}")
            count_ebay_call()
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    d = json.loads(r.read())
                break
            except Exception as e:
                if not _transient(e) or attempt + 1 == attempts or _ebay_down():
                    if _transient(e):
                        _ebay_failed()   # a login outage counts towards "eBay is down" too
                    why = f"HTTP {e.code}" if isinstance(e, urllib.error.HTTPError) else type(e).__name__
                    _tok["error"], _tok["failed_at"] = f"eBay OAuth failed {why}", time.time()
                    raise RuntimeError(_tok["error"]) from None
                time.sleep(_retry_wait(e, attempt))
        _tok["v"], _tok["exp"] = d["access_token"], time.time() + int(d.get("expires_in", 7200))
        return _tok["v"]


CAR_PARTS_CATEGORY = "131090"   # eBay UK Vehicle Parts & Accessories. Without it a misread
                                # number ("0165-18", IMG_3931) matched a gold watch listing.


def prune_ebay_cache(max_age_h=24):
    """Delete eBay search results older than their 24-hour life (ebay_search_raw never reads them
    again), and half-written temp files left by a stopped run. Returns how many went."""
    gone, cutoff = 0, time.time() - max_age_h * 3600
    for f in list(CACHE.glob("ebay_*.json")) + list(CACHE.glob("ebay_*.tmp")):
        try:
            if f.stat().st_mtime < cutoff:
                f.unlink()
                gone += 1
        except OSError:   # another run removed it first
            pass
    return gone


def log_ebay(model, t0, what, found, error=None, **extra):
    """One call log line for an eBay search (cost 0): what was searched, how many listings came back
    or the error, and how long it took."""
    log_spend("ebay", model, 0, {"tag": what, "secs": round(time.time() - t0, 2), **extra,
                                 **({"error": short(error, 200)} if error else {"found": f"{len(found)} listings"})})


def ebay_search_raw(q, limit=200, max_age_h=24, category=CAR_PARTS_CATEGORY):
    """eBay UK listings for the search q (saved for max_age_h hours), with a call log line for each search."""
    t0, pushed = time.time(), [0]
    try:
        items, saved = _ebay_search_raw(q, limit, max_age_h, category, pushed)
    except Exception as e:
        log_ebay("ebay search", t0, q, None, error=f"{type(e).__name__}: {e}", **pushed_back_field(pushed[0]))
        raise
    log_ebay("ebay search", t0, q, items, **({"saved": True} if saved else {}), **pushed_back_field(pushed[0]))
    return items


def _ebay_search_raw(q, limit, max_age_h, category, pushed):
    """(listings, True when they came from a saved search and cost no eBay call). pushed[0] counts
    the 429 answers this search got."""
    key = hashlib.sha1(f"{q}|{limit}|{category}".encode()).hexdigest()[:16]
    cf = CACHE / f"ebay_{key}.json"
    if cf.exists() and time.time() - cf.stat().st_mtime < max_age_h * 3600:
        return json.loads(cf.read_text())["items"], True
    params = {"q": q, "filter": "itemLocationCountry:GB", "limit": str(limit), "fieldgroups": "EXTENDED"}
    if category:
        params["category_ids"] = category
    items = []
    attempts = 1 if _ebay_down() else EBAY_ATTEMPTS
    for attempt in range(attempts):
        req = urllib.request.Request("https://api.ebay.com/buy/browse/v1/item_summary/search?"
                                     + urllib.parse.urlencode(params))
        req.add_header("Authorization", f"Bearer {ebay_token()}")
        req.add_header("X-EBAY-C-MARKETPLACE-ID", "EBAY_GB")
        try:
            with _ebay_slots:
                count_ebay_call()
                with urllib.request.urlopen(req, timeout=45) as r:
                    items = json.loads(r.read()).get("itemSummaries", []) or []
        except Exception as e:
            pushed[0] += answered_429(e)
            if isinstance(e, urllib.error.HTTPError) and e.code == 401 and attempt + 1 < attempts:
                _tok["v"] = None   # token expired early: get a new one and try again
                continue
            # Many searches run at once, so eBay can be found down while this one is mid-retry: stop then.
            if not _transient(e) or attempt + 1 == attempts or _ebay_down():
                if _transient(e):
                    _ebay_failed()
                raise
            time.sleep(_retry_wait(e, attempt))
            continue
        _ebay_fails[0] = 0
        # Measured (IMG_3974): eBay occasionally returns a degraded payload with no
        # condition field on any item, which silently disables the used-first rule.
        if not items or sum(1 for i in items if i.get("condition")) >= 0.5 * len(items):
            # temp file + rename: two runs at once (Discord bot) never read a half-written file
            tmp = cf.with_name(f"{cf.name}.{os.getpid()}.{threading.get_ident()}.tmp")
            tmp.write_text(json.dumps({"q": q, "items": items}))
            os.replace(tmp, cf)
            return items, False
        time.sleep(1 + attempt)
    return items, False  # degraded, not cached


def norm(s):
    return "".join(ch for ch in s.upper() if ch.isalnum())


def match_text(it):
    chunks = [it.get(k) for k in ("title", "shortDescription", "mpn", "subtitle")]
    for a in it.get("localizedAspects") or []:
        if isinstance(a, dict):
            chunks += [a.get("name"), a.get("value")]
    return " ".join(c for c in chunks if isinstance(c, str))


def ebay_exact(part_number):
    """All UK active listings whose title/aspects contain the part number (alnum-normalised).
    Queries raw + normalised forms, dedup on itemId."""
    qs = [part_number] + ([norm(part_number)] if norm(part_number) != part_number else [])
    seen, out = set(), []
    needle = norm(part_number)
    for q in qs:
        for it in ebay_search_raw(q):
            iid = it.get("itemId")
            if iid in seen:
                continue
            seen.add(iid)
            if needle and needle in norm(match_text(it)):
                out.append(it)
    return out


def summarize(it):
    img = (it.get("image") or {}).get("imageUrl")
    if not img:
        for t in it.get("thumbnailImages") or []:
            img = t.get("imageUrl"); break
    url = it.get("itemWebUrl") or ""
    return {"id": it.get("legacyItemId") or it.get("itemId"), "title": it.get("title"),
            "price": float((it.get("price") or {}).get("value") or 0),
            "condition": it.get("condition") or "", "seller": (it.get("seller") or {}).get("username"),
            "url": url.split("?")[0], "image": img, "category": category_id(it)}


def category_id(it):
    """The eBay category the seller listed the item in, as its ID ("33546" = HVAC Blower Motors
    & Wheels); "" if eBay gave none. The ID, not the name: it is what a listing is filed under."""
    leaf = it.get("leafCategoryIds") or [x.get("categoryId") for x in it.get("categories") or []]
    return str(leaf[0] or "") if leaf else ""


# ---------------- OpenRouter chat ----------------
# Upstream rate limits (HTTP 429, e.g. "qwen3.8-flash is temporarily rate-limited upstream")
# outlast a few seconds of backoff: give it ~1 minute (2+4+8+16+30s, or Retry-After) before failing.
CHAT_ATTEMPTS = 6


def _retry_wait(err, attempt):
    try:
        ra = float(err.headers.get("Retry-After") or 0)
    except (TypeError, ValueError, AttributeError):
        ra = 0
    return min(30, max(ra, 2 ** (attempt + 1)))


def chat(model, messages, *, temperature=0, max_tokens=1500, response_format=None, extra=None, tag="",
         attempts=CHAT_ATTEMPTS, capped=True):
    """capped=False: this call goes ahead even when the run has reached BEAR_RUN_CAP_USD (the part
    names: see build_lines.clean_batch). It is still written to the call log."""
    if capped:
        _check_cap()
    body = {"model": model, "messages": messages, "temperature": temperature,
            "max_tokens": max_tokens, "usage": {"include": True}}
    if response_format:
        body["response_format"] = response_format
    if extra:
        body.update(extra)
    last, t0, pushed = None, time.time(), 0
    for attempt in range(attempts):
        req = urllib.request.Request("https://openrouter.ai/api/v1/chat/completions",
                                     data=json.dumps(body).encode(), method="POST")
        req.add_header("Authorization", f"Bearer {jev_client.resolve_api_key()}")
        req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                d = json.loads(r.read())
            cost = (d.get("usage") or {}).get("cost") or 0
            out = d["choices"][0]["message"].get("content") or ""
            log_spend("chat", model, cost, {"tag": tag, "secs": round(time.time() - t0, 2),
                                            "tries": attempt + 1, "found": short(out),
                                            **pushed_back_field(pushed)}, d.get("usage"))
            return out, d
        except urllib.error.HTTPError as e:
            msg = e.read().decode(errors="replace")[:300]
            last = RuntimeError(f"OpenRouter HTTP {e.code}: {msg}")
            pushed += answered_429(e)
            if e.code in (401, 402, 400):
                log_failed("chat", model, tag, t0, last, pushed)
                raise last from None
            if attempt + 1 < attempts:
                time.sleep(_retry_wait(e, attempt))
        except Exception as e:  # network
            last = RuntimeError(f"OpenRouter call failed: {type(e).__name__}: {str(e)[:200]}")
            if attempt + 1 < attempts:
                time.sleep(2 ** attempt)
    log_failed("chat", model, tag, t0, last, pushed)
    raise last


def log_failed(kind, model, tag, t0, err, pushed=0):
    """The call log line for a model or Jev call that failed after its retries (it cost nothing)."""
    log_spend(kind, model, 0, {"tag": tag, "secs": round(time.time() - t0, 2), "error": short(err, 200),
                               **pushed_back_field(pushed)})


_img_lock = threading.Lock()
_base_img_cache = {}   # (path_str, mtime_ns, size) -> 1600px RGB PIL image
_b64_cache = {}        # (path_str, mtime_ns, size, max_side, quality, rotate) -> base64 JPEG string
_BASE_CACHE_MAX = 64
_B64_CACHE_MAX = 256


def _photo_stat_key(path):
    p = str(path)
    try:
        st = os.stat(p)
        return (p, st.st_mtime_ns, st.st_size)
    except OSError:
        return None


def _base_image(path, max_side):
    """Open, EXIF-transpose and convert a photo once, reusing a cached 1600px RGB copy across
    rotated reads, photo checks and search-by-photo calls."""
    from PIL import Image, ImageOps
    skey = _photo_stat_key(path)
    if skey and max_side <= 1600:
        with _img_lock:
            cached = _base_img_cache.get(skey)
        if cached is not None:
            return cached.copy()
    with Image.open(path) as raw:
        if max_side <= 1600 and raw.format == "JPEG":
            raw.draft("RGB", (1600, 1600))
        im = ImageOps.exif_transpose(raw).convert("RGB")
    if skey and max_side <= 1600:
        im.thumbnail((1600, 1600))
        with _img_lock:
            if len(_base_img_cache) >= _BASE_CACHE_MAX:
                _base_img_cache.pop(next(iter(_base_img_cache)))
            _base_img_cache[skey] = im
        return im.copy()
    return im


def img_b64(path, max_side=1600, quality=88, rotate=0):
    """Base64-encoded JPEG of a photo, resized to max_side and rotated if asked. Reuses the cached
    result for the same file and settings so a photo is decoded and resized once per run."""
    import io
    skey = _photo_stat_key(path)
    ckey = (skey, max_side, quality, rotate) if skey else None
    if ckey:
        with _img_lock:
            cached = _b64_cache.get(ckey)
        if cached is not None:
            return cached
    im = _base_image(path, max_side)
    if rotate:
        im = im.rotate(rotate, expand=True)
    im.thumbnail((max_side, max_side))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=quality)
    encoded = base64.b64encode(buf.getvalue()).decode()
    if ckey:
        with _img_lock:
            if len(_b64_cache) >= _B64_CACHE_MAX:
                _b64_cache.pop(next(iter(_b64_cache)))
            _b64_cache[ckey] = encoded
    return encoded


def img_data_uri(path, max_side=1600, rotate=0):
    return "data:image/jpeg;base64," + img_b64(path, max_side=max_side, quality=88, rotate=rotate)


# ---------------- Jev ----------------
JEV_MODEL = "typesafe/jev-1.13"


def jev(state, questions, tag="", assets=None):
    return decide(JEV_MODEL, state, questions, tag, assets=assets)


class JevFailed(RuntimeError):
    """A Decisions (Jev) call failed after its retries. Its own type, so a part it costs is
    labelled "Jev Unavailable", not blamed on eBay (run_steps/run.py fail_cause)."""


JEV_DOWN_AFTER = 3   # this many Jev calls in a row failing after their minute of retries = Jev is
_jev_fails = [0]     # down: later calls try once, until one works (a run can't stall for hours)


def decide(model, state, questions, tag="", assets=None):
    """One Decisions API call (Jev, or openai/gpt-6-luna-decisions, which also takes photos).
    Retried like chat calls (CHAT_ATTEMPTS, about a minute), not jev_client's own ~3 seconds."""
    _check_cap()
    attempts = 1 if _jev_fails[0] >= JEV_DOWN_AFTER else CHAT_ATTEMPTS
    t0, pushed = time.time(), [0]

    def wait(err, attempt):   # only called before a retry, so the final answer is counted below
        pushed[0] += answered_429(err)
        return _retry_wait(err, attempt)
    try:
        r = jev_client.call_decisions(model, state, questions, max_attempts=attempts, wait=wait,
                                      assets=assets)
    except jev_client.JevPaymentError as e:   # same words as chat's 402, so the bot reports BEAR-K01
        log_failed("decisions", model, tag, t0, e, pushed[0])
        raise JevFailed(f"OpenRouter HTTP 402 (Jev): {str(e)[:200]}") from None
    except Exception as e:
        _jev_fails[0] += 1
        pushed[0] += getattr(e, "status", None) == 429
        log_failed("decisions", model, tag, t0, f"{type(e).__name__}: {e}", pushed[0])
        raise JevFailed(f"Jev failed: {type(e).__name__}: {str(e)[:200]}") from None
    _jev_fails[0] = 0
    log_spend("decisions", model, jev_client.get_cost(r), {"tag": tag, "secs": round(time.time() - t0, 2),
              "found": short(json.dumps(r.get("answers"), separators=(",", ":"))),
              **pushed_back_field(pushed[0])}, r.get("usage"))
    return r
