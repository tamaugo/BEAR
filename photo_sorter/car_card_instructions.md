# Read the car card

`sorted/` holds car folders of part photos, already sorted into one folder per part. Each car
folder has a white card with the car's details printed on it (make, model, year, body, engine,
gearbox, colour code, engine code). The card is in many photos: on its own (these are in
`skipped - not a part/`) and next to parts.

Do this only for the car folder named at the end of this file's prompt.

1. **Look at the photos yourself.** Open each image; never guess from file names. Start with
   `skipped - not a part/`; look in the part folders only if no photo there shows the card.
2. **Change nothing.** Don't move, rename, copy or edit any photo. The only file you write is the
   one in step 4.
3. Pick the one photo where the card's text is clearest. Read the card exactly as printed, line by
   line, keeping its spelling and capitals.
4. Write `car-card.txt` in that car folder (`sorted/<car folder>/car-card.txt`), in this layout:

```
Card photo: <part folder>/<file name>
Card on its own: <every photo in `skipped - not a part/` that shows only the card, comma separated, or "none">

<card text, one printed line per line>
```

   If no photo in the car folder shows a card, write only `No card photo found.`
   If a word on the card can't be read, write `[unreadable]` in its place.

When finished, reply with only: `Card: <first line of the card>` or `Card: none`.
