# Changelog

## Unreleased

- **Windows: the redesigned interface is back.** The deep-blue design with the
  family banner, sidebar (Home, Extract Schedule, Review Events, Export
  Calendar, Settings, Help & Support, About), drop zone and Recent Activity
  only existed on the design/claude-redesign branch and was missing from
  1.2.0, which was built on the older screen from main. 1.2.0's features are
  now part of the redesign: confidence colours and Confidence/Calendar columns
  in Review, weekly-repeat combining and Open export folder in Export, the
  calendar list in Settings, plain-language errors, one unreadable file no
  longer stopping the others, and duplicate files skipped when added.
- **Windows:** the minimise, maximise and close buttons are now part of the app,
  in its dark theme, in a title bar drawn inside the window instead of the
  standard Windows one. Dragging the bar moves the window (drag to a screen
  edge to snap), double-clicking it maximises or restores, and the window edges
  and corners still resize it. The Windows shadow and, on Windows 11, rounded
  corners are kept.
- The app icon now also shows when running from source (it was looked up in
  the wrong folder).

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
- **Android now has every Windows feature:** several files at once (added to
  the current list or as a new one), full editing (end date, all day, location,
  category, calendar, notes), add and delete events, delete shown / keep only
  shown with undo, duplicate check, category filter, an Export tab with one
  combined calendar / one calendar / a file per calendar, CSV backup in the
  desktop's format, and time-zone and date-format settings. Tilted photos are
  straightened on the phone too, and a later week whose header row is only
  partly readable is no longer given the first week's dates.
- **Windows:** the staff-names box was missing from Settings and is back;
  events have a Calendar column and Settings has a calendar list, so "Separate
  file for each calendar" now produces more than one file.
- **CSV files** keep their Location and Notes columns (they were dropped).
- **For developers:** real folder layout committed, accuracy scorecard in
  `tests/fixtures` that fails the build if any sample is read worse, tests on
  every push and pull request, and tagged releases.

## 1.1.0

- Staff schedule photos read one cell at a time with an offline OCR model.
