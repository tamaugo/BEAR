# Sort car part photos into parts

`input/` holds car folders of photos of used car parts, taken in order (IMG_ numbers go up as
photos are taken). Each part has several photos: overall shots, close-ups, the label.
Sort every folder in `input/` into `sorted/`, one folder per part.

## Rules

1. **Look at every photo yourself.** Open each image; never guess from file names. Work in
   IMG_ number order.
2. **Never change `input/`.** Copy photos into `sorted/`; don't move, rename or edit originals.
3. **A new part usually starts** with a photo of the part next to a white card with the car on
   it. Photos after it belong to that part until the next part starts. Check by eye that it is
   still the same physical part.
4. **Not a part:** crate photos (a "Q" number written on a black crate), the car card on its
   own, and blurry shots of nothing. Copy these into `skipped - not a part/`.
5. **Part folder name:**
   - The part's own part number, exactly as printed on it, e.g. `L502-13-640-B`.
   - If it has a maker's number and a car-brand number, use the one for the car's brand.
   - Not a part number: date stamps, batch codes, moulding marks (`PBT-GF40`), supplier
     casting numbers next to a logo (`BOSCH 226612`), barcodes alone.
   - Number partly hidden: what you can read, then ` (partly hidden)`, e.g. `GAN6 (partly hidden)`.
   - No part number on any photo: `null-01`, `null-02`, … in order.
6. **Name one key photo per part** in `sorted/<car folder>/key-photos.json`, as part folder name
   to file name. Photos keep their own file names.
   - A part with a part number: the clearest photo of the number.
   - A null part: the clearest whole view of the part.
   - The key photo must show the part itself. A photo of only the car card is never a key photo:
     put it in `skipped - not a part/`. Bad: `"null-02": "IMG_2917.JPEG"` (just the card).
     Good: `"null-02": "IMG_2918.JPEG"` (the part, seen whole).
7. **Same part twice:** if a part number already has a folder in this car folder, skip the second copy
   (put its photos in `skipped - not a part/`).
8. Every photo in `input/<car folder>` ends up in exactly one folder in `sorted/<car folder>`.

## Layout

```
sorted/Q244 M6MK2-2 03-09/
  L502-13-640-B/          IMG_3104.JPEG, IMG_3108.JPEG, ...
  null-01/                IMG_3095.JPEG, IMG_3101.JPEG, ...
  GAN6 (partly hidden)/   IMG_3127.JPEG, ...
  skipped - not a part/   IMG_3094.JPEG, ...
  key-photos.json         {"L502-13-640-B": "IMG_3108.JPEG", "null-01": "IMG_3101.JPEG", ...}
```

## When finished

Check the photo counts match, then reply with only this, nothing else:

```
Done: <n> folders, <n> photos
Parts: <n> (<n> PN, <n> null, <n> partly hidden)
Skipped: <n> photos
Check: <one short line per part you were unsure about, or "none">
```
