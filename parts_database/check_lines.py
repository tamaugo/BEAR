"""A person's answer about one line, after looking at its main photo: checked (with any corrections), or skipped.

Only the Check parts tab calls this, one line for each press, and nothing else marks a line checked: the Parts tab can only
clear a tick.
"""
import re

import parts_db as pdb

ANSWER = ("part_name", "part_number", "price")
SEEN = ("title", *ANSWER, "number_on_photo", "notes", "checked")     # what the page shows about a line


def price(text):
    """24.99 from "24.99", "£24.99" or "1,299.99". Anything unclear is refused, such as "24,99" or a blank."""
    text = text.strip().removeprefix("£").strip()
    if re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d+)?", text, re.ASCII):
        text = text.replace(",", "")
    if not re.fullmatch(r"\d+(\.\d{1,2})?", text, re.ASCII) or float(text) == 0:
        raise pdb.Problem("The price has to be a number, such as 24.99")
    return pdb.tidy_price(text)


def answer(db, part_id, said, typed, seen):
    """"yes": save the name, number and price in `typed` and mark the line checked. "skipped": leave those three as they
    are. Both save the note and whether the number can be read. One press, undone together.
    `seen` is the line and its main photo as the page showed them: refused if either has changed since, because then the
    person was looking at something else."""
    if said not in ("yes", "skipped"):
        raise pdb.Problem("The answer has to be yes or skipped")
    with pdb.one_press(db) as before:
        part = db.execute("SELECT * FROM parts WHERE id = ?", (part_id,)).fetchone()
        if part is None:
            raise pdb.Problem("That line isn't in the database")
        main = db.execute("SELECT id FROM photos WHERE part_id = ? AND is_main = 'yes'", (part_id,)).fetchone()
        if main is None:
            raise pdb.Problem("That line has no photo. Match one in Match photos first")
        if seen["main"] != main["id"] or any(seen[f] != part[f] for f in SEEN):
            raise pdb.Problem("That line was changed somewhere else. Reload the page and look again")
        new = {f: typed[f] for f in ("number_on_photo", "notes")}
        if said == "yes":
            new |= {f: " ".join(str(typed[f]).split()) for f in ANSWER}
            new["price"] = price(new["price"])
            if not new["part_name"]:
                raise pdb.Problem("The part needs a name")
            if new["number_on_photo"] == "not looked":
                raise pdb.Problem("Say whether the number can be read in the main photo")
            if new["number_on_photo"] == "readable" and not new["part_number"]:
                raise pdb.Problem("Type in the number you can read. If the part has no usable number, choose No number")
        pdb.change(db, "parts", part_id, "checked", said)      # first, because Changes shows a press by its first change
        for field, value in new.items():
            pdb.change(db, "parts", part_id, field, value)
        if not db.execute("SELECT 1 FROM changes WHERE id > ?", (before,)).fetchone():
            raise pdb.Problem("Nothing has changed on that line")
    part = dict(db.execute("SELECT * FROM parts WHERE id = ?", (part_id,)).fetchone())
    return {"part": {**part, "original": pdb.originals(db, part_id).get(part_id, {})}, "last_check": last(db)}


def last(db):
    """What Undo does next: {"id": the newest answer that can still be undone, "row_id": its line, "passed": the lines of
    newer answers that can't be, because those lines have changed since, newest first}. The first two are None when no answer
    can be undone. The page says which lines before it goes past them.

    It comes from the changes, so Undo still works after a reload."""
    passed = {}      # in order, each line once
    for row in db.execute(f"SELECT id, row_id FROM changes WHERE {pdb.CHECK_PRESS} ORDER BY id DESC").fetchall():
        if pdb.can_undo(db, row["id"]):
            return {"id": row["id"], "row_id": row["row_id"], "passed": list(passed)}
        passed[row["row_id"]] = True
    return {"id": None, "row_id": None, "passed": list(passed)}
