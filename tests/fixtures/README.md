# Sample documents and the accuracy scorecard

Every folder here is one sample document plus the answer key:

```
tests/fixtures/<short-name>/source.pdf      (or .docx .xlsx .csv .jpg .png .tif)
tests/fixtures/<short-name>/expected.json
```

`expected.json` lists the events a careful person would type in by hand:

```json
{
  "staff_names": ["Jordan", "Morgan"],
  "events": [
    {"title": "Soccer Practice", "date": "2027-01-04", "start": "18:00", "end": "19:30", "location": "Community Centre"},
    {"title": "PA Day - No School", "date": "2027-01-15"}
  ]
}
```

Leave out `start` and `end` for all-day events. Add `"location"` when the
document gives one; it is then checked too. `staff_names` is optional and
works like the Settings field.

## Adding a real sample (the most useful thing you can do)

1. **Remove anything private.** Real names, addresses and phone numbers must
   not go into a public repository: blur them in the photo, or retype the
   document with made-up names. Keep the layout exactly as it was.
2. Make a folder with a short name such as `school-board-2027-pdf` or
   `rota-photo-night-shifts`, and put the file in it as `source.<ext>`.
3. Write `expected.json` by hand from the document, not from what the app found.
4. Run `python -m tests.fixtures.score <short-name>` to see how the reader does.
5. Run `python -m tests.fixtures.score --update` to record the current scores
   as the baseline, and commit everything.

A sample the reader gets wrong is still worth adding: it shows up as a low
score, and the build stops anyone making it worse while it is being fixed.

## Commands

```
python -m tests.fixtures.score            # the scorecard
python -m tests.fixtures.score --check    # exit 1 if any sample got worse
python -m tests.fixtures.score --update   # accept current scores as the baseline
python -m tests.fixtures.make_synthetic   # rebuild the made-up starter samples
```

The `synthetic-*` samples are made up by `make_synthetic.py` (tilted and
shadowed photos included) so that every file type is covered from the start.
Real documents are what will find the remaining problems.
