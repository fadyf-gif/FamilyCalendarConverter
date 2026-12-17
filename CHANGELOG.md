# Changelog

## 1.2.0

- **Calendar files:** all-day events are written correctly (the date tag was
  doubled), timed events include the time-zone definition Outlook needs, and
  overnight shifts end the next morning instead of one hour after they start.
- **No more duplicates on re-import:** each event gets the same ID every time
  it is exported, from Windows or Android, so importing a corrected schedule
  updates events instead of adding copies.
- **Weekly repeats:** four or more identical events exactly a week apart can be
  exported as one weekly repeating event (on by default, can be turned off).
- **Tilted photos are straightened** before they are read.
- **Confidence colours:** rows the reader is unsure of are shown in red or
  amber, and the review filter includes them.
- **Better reading:** spreadsheets with Start/End/Where/Notes columns, and
  one-line listings such as "Monday, January 4, 2027  Soccer  6:00 PM - 7:30 PM  Gym"
  in PDFs (title, time and place are now separated).
- **Easier to use:** drag and drop files, TIFF support on Windows (Android already
  had it), remembers the last folder, Open export folder button, and one
  unreadable file no longer stops the others; the message says what to do.
- **Android:** uses exactly the same parsing code as Windows (copied in at build
  time and checked), semicolons in titles are now escaped correctly, and long
  lines are folded as the calendar standard requires.
- **For developers:** real folder layout committed, accuracy scorecard in
  `tests/fixtures` that fails the build if any sample is read worse, tests on
  every push and pull request, and tagged releases.

## 1.1.0

- Staff schedule photos read one cell at a time with an offline OCR model.
