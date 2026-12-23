"""The AI's photo suggestions: which photos it thinks show which line, for a person to say yes or no to.

The suggestions are files in suggestions/ inside the data folder, one for each photo folder, and are only ever read:

  {"folder": "...", "by": "<model>",
   "lines": [{"line": <parts.id>, "main": "<photos.path, or null>", "photos": ["<photos.path>", ...],
              "number_read": "...", "confidence": "high"}]}

The answers are kept in the database, not in the files, so a file can be added or replaced without losing one.
"""
import json, re

import parts_db as pdb


def same_number(a, b):
    """Spaces, dots, dashes and capitals don't matter. Anything else does, even one letter missing from the end."""
    plain = lambda s: re.sub(r"[\s.\-]", "", s).upper()  # noqa: E731
    return plain(a) == plain(b)


def look_closer(part, numbers_read, confidence, photos):
    """Why this line needs a closer look, worked out from the line as it is now."""
    if not photos:
        return ["No photo was found for this line"]
    why = []
    if not numbers_read and part["part_number"]:
        why.append("No number was read off the photos")
    elif numbers_read and not part["part_number"]:
        why.append("A number was read off the photo, but the line has none")
    elif not all(same_number(n, part["part_number"]) for n in numbers_read):
        why.append("The number read off the photo is different")
    if confidence != "high":
        why.append(f"The AI wasn't sure (confidence: {confidence or 'not given'})")
    return why


def read_file(path):
    """The file's lines with only what is used here. Raises if any of it isn't laid out as it should be."""
    data = json.loads(path.read_text(encoding="utf-8"))
    lines = []
    for s in data["lines"]:
        photos = [str(p) for p in s["photos"]]
        lines.append({"line": int(s["line"]), "folder": str(data["folder"]), "photos": photos, "main": str(s.get("main") or ""),
                      "number_read": str(s.get("number_read") or "").strip(),
                      "confidence": str(s.get("confidence") or "").strip().lower()})
    return lines


def one_suggestion(part, entries):
    """What the files say about one line. Its photos can be spread over two folders, so over two files: that is still
    one question, about all of them."""
    photos = list(dict.fromkeys(p for e in entries for p in e["photos"]))
    entries_with_photos = [e for e in entries if e["photos"]]
    numbers = list(dict.fromkeys(e["number_read"] for e in entries_with_photos if e["number_read"]))
    confidence = next((e["confidence"] for e in entries_with_photos if e["confidence"] != "high"), "high")
    return {"line": part["id"], "folder": (entries_with_photos or entries)[0]["folder"], "photos": photos,
            "main": next((e["main"] for e in entries if e["main"] in photos), photos[0] if photos else None),
            "number_read": " / ".join(numbers), "look_closer": look_closer(part, numbers, confidence, photos)}


def suggestions(db, where):
    """{"lines": one suggestion for each line, those needing a closer look first, "problems": what couldn't be used}."""
    parts = {r["id"]: r for r in db.execute("SELECT * FROM parts")}
    photo_ids = {r["path"]: r["id"] for r in db.execute("SELECT id, path FROM photos")}
    found, problems = {}, []
    for path in sorted((where / "suggestions").glob("*.json")):
        try:
            entries = read_file(path)
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            problems.append(f"{path.name} can't be read")
            continue
        missing = 0
        for e in entries:
            known = [photo_ids[p] for p in e["photos"] if p in photo_ids]
            missing += len(e["photos"]) - len(known) + (e["line"] not in parts)
            if e["line"] in parts:
                found.setdefault(e["line"], []).append({**e, "photos": known, "main": photo_ids.get(e["main"])})
        if missing:
            problems.append(f"{path.name} names {missing} lines or photos that aren't in the database")
    lines = [one_suggestion(parts[line], entries) for line, entries in found.items()]
    return {"lines": sorted(lines, key=lambda s: not s["look_closer"]), "problems": problems}


def answer(db, part_id, said, photo_ids=(), main_id=None):
    """"yes": match these photos to the line, with `main_id` as its main photo. "no": nothing is matched, and the
    line isn't asked about again. "no photo found": the same, until a file suggests a photo for it. Each is one press,
    undone together. Refused, with nothing changed, if it would touch a match or a "not needed" already there.
    Returns the line, the photos that changed, and the change to undo."""
    if said not in pdb.SUGGESTION_ANSWERS[1:]:
        raise pdb.Problem(f"The answer has to be one of: {', '.join(pdb.SUGGESTION_ANSWERS[1:])}")
    yes = said == "yes"
    with pdb.one_press(db) as before:
        mains = pdb.main_photos(db)
        if db.execute("SELECT 1 FROM photos WHERE part_id = ?", (part_id,)).fetchone():
            raise pdb.Problem("That line already has photos. Change them in Match photos")
        if yes and main_id not in photo_ids:
            raise pdb.Problem("The main photo has to be one of the line's photos")
        # Written down first, because the Changes tab shows a press by its first change.
        pdb.change(db, "parts", part_id, "suggested_photos", said)
        for photo_id in photo_ids if yes else ():
            photo = pdb.photo_row(db, photo_id)
            name = photo["path"].split("/")[-1]
            if photo["part_id"] is not None:
                raise pdb.Problem(f"{name} is already matched to a line")
            if photo["label"] == "not needed":
                raise pdb.Problem(f"{name} is marked not needed")
            pdb.change(db, "photos", photo_id, "part_id", part_id)
            pdb.change(db, "photos", photo_id, "label", "useful")
        if yes:
            pdb.keep_one_main(db, part_id, main_id)
            pdb.look_again(db, mains)
        change_id = db.execute("SELECT MIN(id) FROM changes WHERE id > ?", (before,)).fetchone()[0]
        if change_id is None:      # answered already, on a page open somewhere else
            raise pdb.Problem("That line already has that answer")
    return {"part": dict(db.execute("SELECT * FROM parts WHERE id = ?", (part_id,)).fetchone()),
            "photos": [dict(r) for r in db.execute("SELECT * FROM photos WHERE part_id = ?", (part_id,))],
            "change": change_id}
