# Family Calendar Converter

Turns school calendars, activity schedules, staff rotas and family documents into
calendar files (`.ics`) for Google Calendar, Apple Calendar, Outlook, Skylight,
Cozyla, Dragon Touch and other calendar apps.

Everything runs on your own computer or phone. No account, subscription or
online AI service is needed, and your documents are never uploaded.

Both apps read files the same way (they share one copy of the reading code)
and offer the same review and export tools:

| | Windows | Android |
|---|---|---|
| PDF (including scanned), Word, Excel, CSV, photos (JPG, PNG, TIFF) | ✓ | ✓ |
| Several files at once | ✓ (drag and drop) | ✓ |
| Tilted photos straightened, confidence colours | ✓ | ✓ |
| Search, category and "needs review" filters | ✓ | ✓ |
| Edit every field, add events by hand, delete, undo | ✓ | ✓ |
| Keep only shown / delete shown, duplicate check | ✓ | ✓ |
| Sort events into calendars; one file per calendar | ✓ | ✓ |
| .ics export (weekly repeats combined), CSV backup | ✓ | ✓ |
| Time zone and date-format settings, staff names | ✓ | ✓ |
| Adds events straight to the phone's calendar | | ✓ |

## Download

Open **[Releases](../../releases)** and download the newest version:

- **Windows:** `FamilyCalendarConverter-Windows-<version>.zip`. Unzip it and
  double-click `FamilyCalendarConverter.exe`. Keep the whole folder together.
- **Android:** `FamilyCalendarConverter-<version>.apk`. Open it on the phone and
  allow installing from this source when asked.

## Using it

1. **Upload:** drag files onto the list, or click **Add files**, then **Extract events**.
2. **Review events:** every event the reader found is listed. Rows in
   **red** (low confidence) or **amber** are the ones to check; tick
   **Show only events needing review** to see just those. Edit any cell to fix
   it, untick **Approved** to leave an event out, and use **Check duplicates**.
3. **Export:** choose one calendar, one file per calendar, or a CSV backup.
   With **Combine events that repeat every week** on, four or more identical
   events a week apart become one weekly repeating event.

Exported files go to `C:\Users\<you>\FamilyCalendarConverter\exports` unless you
choose another folder in **Settings**; **Open export folder** takes you there.

**Re-importing a corrected schedule** updates the events already in your
calendar instead of duplicating them, as long as the title, date and start
time are unchanged: each event has the same ID every time it is exported,
from Windows or Android.

**Staff rota photos:** enter the staff names in **Settings** first. Take the
photo straight on, with the whole grid and at least one month name in view.
Slightly tilted photos are straightened automatically.

## For developers

```
app/
  main.py               entry point (also --self-test used by the build)
  models.py, settings.py
  extraction/           reading documents and turning text into events
  export/               .ics and CSV writers
  ui/main_window.py     the desktop window (PySide6)
android/                Android app: a WebView running the same Python
                        parsing code (copied in from app/ at build time)
tests/                  unit tests
tests/fixtures/         real-world samples and the accuracy scorecard
```

```
pip install -r requirements.txt
python -m app.main                      # run the desktop app
python -m unittest discover -s tests    # all tests, including the scorecard
python -m tests.fixtures.score          # accuracy on every sample document
```

The Windows and Android apps share one copy of the parsing code in
`app/extraction`. The Android build copies it in and fails if the copies differ.

**Accuracy scorecard.** `tests/fixtures` holds sample documents with the events
a person would type in by hand. The build fails if any sample is read worse than
the scores saved in `baseline.json`. See [tests/fixtures/README.md](tests/fixtures/README.md)
for adding your own samples. This is the safety net for every change to the reader.

Builds run on GitHub Actions: **Tests** on every push and pull request,
**Build Windows Application** and **Build Android APK** on pushes to `main`,
and **Release** when a version tag is pushed. See [RELEASING.md](RELEASING.md).
