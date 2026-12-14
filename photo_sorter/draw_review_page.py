#!/usr/bin/env python3
"""Draws web pages for checking the photo sorter's output by eye. Only reads the photos.

keys.html shows every part's key photo, nulls.html every photo of every null part, and each car
folder has its own page with all its parts and the photos set aside. index.html links to them.

usage: python3 photo_sorter/draw_review_page.py <sorted folder> <page folder>
"""
import html, json, os, re, sys
from pathlib import Path
from urllib.parse import quote

from PIL import Image, ImageOps

STYLE = """body{font-family:-apple-system,Segoe UI,Helvetica,Arial,sans-serif;margin:24px;background:#f4f4f6}
section{background:#fff;border-radius:10px;padding:12px 16px;margin:12px 0}
h2{font-size:17px;margin:0 0 8px}pre{white-space:pre-wrap}
.grid{display:flex;flex-wrap:wrap;gap:10px}
a.ph{width:200px;color:#333;text-decoration:none;text-align:center;font-size:13px;border:3px solid transparent;border-radius:8px}
a.ph img{width:100%;height:200px;object-fit:contain;background:#eee;display:block}
a.key{border-color:#1a7f37;background:#e9f7ee}"""


def number(p):
    m = re.search(r"IMG_(\d+)", p.name)
    return (int(m.group(1)) if m else 0, p.name)


def parts(car, key_photos):
    """Each part folder of a car with its photos, key photo first; the set-aside photos last."""
    folders = sorted((d for d in car.iterdir() if d.is_dir()),
                     key=lambda d: (d.name.startswith("skipped"), min(map(number, d.iterdir()), default=(0, ""))))
    for d in folders:
        files = [p for p in d.iterdir() if p.suffix.lower() in (".jpg", ".jpeg")]
        yield d, sorted(files, key=lambda p: (p not in key_photos, number(p)))


def photo(p, sorted_dir, out, label, key):
    rel = p.relative_to(sorted_dir)
    thumb = out / "thumbs" / rel.with_suffix(".jpg")
    if not thumb.exists():
        thumb.parent.mkdir(parents=True, exist_ok=True)
        with Image.open(p) as im:
            im.draft("RGB", (800, 800))
            small = ImageOps.exif_transpose(im).convert("RGB")
        small.thumbnail((400, 400))
        small.save(thumb, quality=80)
    return (f'<a class="ph{" key" if key else ""}" href="photos/{quote(rel.as_posix())}" target="_blank">'
            f'<img src="{quote(thumb.relative_to(out).as_posix())}" loading="lazy" alt="">{html.escape(label)}</a>')


def box(title, photos):
    return f'<section><h2>{html.escape(title)}</h2><div class="grid">{"".join(photos)}</div></section>'


def write(out, name, title, body):
    (out / name).write_text(f'<!DOCTYPE html><meta charset="utf-8"><title>{html.escape(title)}</title>'
                            f"<style>{STYLE}</style><h1>{html.escape(title)}</h1>{body}", encoding="utf-8")


def main(sorted_dir, out):
    out.mkdir(parents=True, exist_ok=True)
    link = out / "photos"
    if not link.is_symlink():
        os.symlink(sorted_dir, link)
    keys, nulls, links = [], [], []
    for car in sorted(d for d in sorted_dir.iterdir() if d.is_dir()):
        card = car / "car-card.txt"
        body = [f"<pre>{html.escape(card.read_text())}</pre>" if card.is_file() else ""]
        named = car / "key-photos.json"
        key_photos = {car / part / name for part, name in
                      (json.loads(named.read_text()) if named.is_file() else {}).items()}
        for part, files in parts(car, key_photos):
            body.append(box(f"{part.name} ({len(files)})",
                            [photo(p, sorted_dir, out, p.stem, p in key_photos) for p in files]))
            keys += [photo(p, sorted_dir, out, f"{car.name} / {part.name}", True)
                     for p in files if p in key_photos]
            if part.name.startswith("null-"):
                nulls.append(box(f"{car.name} / {part.name} ({len(files)})",
                                 [photo(p, sorted_dir, out, p.stem, p in key_photos) for p in files]))
        write(out, f"{car.name}.html", car.name, "".join(body))
        links.append(f'<li><a href="{quote(car.name)}.html">{html.escape(car.name)}</a></li>')
    write(out, "keys.html", f"Key photos: {len(keys)} parts", box("Every part's key photo", keys))
    write(out, "nulls.html", f"Null parts: {len(nulls)}", "".join(nulls))
    write(out, "index.html", "Check the photo sorter",
          f'<p><a href="keys.html">Key photos</a> | <a href="nulls.html">Null parts</a></p><ul>{"".join(links)}</ul>')
    print(f"{len(links)} car folders, {len(keys)} parts, {len(nulls)} null parts: {out / 'index.html'}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
