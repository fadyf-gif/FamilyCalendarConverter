FAMILY CALENDAR CONVERTER
=========================

Family Calendar Converter converts school calendars, activity schedules,
spreadsheets, and family documents into .ics calendar files for Google
Calendar, Apple Calendar, Outlook, Dragon Touch, Cozyla, Skylight, and other
calendar applications.

All document processing happens locally on the computer running the
application. No subscription, account, or paid AI service is required.


HOW TO GET THE WINDOWS APPLICATION
----------------------------------

This project is designed to be built automatically by GitHub Actions.

1. Create a free GitHub account at https://github.com if you do not have one.

2. Create a new repository named, for example:

   FamilyCalendarConverter

3. Upload every file and folder from this project to that repository.

   Important: Upload the contents of this folder, including the hidden folder
   named .github. GitHub needs the .github/workflows/build-windows.yml file to
   build the application.

4. On GitHub, open the Actions tab.

5. Select the workflow called:

   Build Windows Application

6. Click "Run workflow" and then click "Run workflow" again.

7. Wait for the build to finish. This normally takes several minutes.

8. When it finishes, open the completed workflow run.

9. Under "Artifacts", download:

   FamilyCalendarConverter-Windows

10. Unzip the downloaded file.

11. Open the FamilyCalendarConverter folder and double-click:

   FamilyCalendarConverter.exe

You do not need to install Python, pip, PyInstaller, or any development tools
on your own computer. GitHub builds the application for you.


USING THE APPLICATION
---------------------

1. Open the Upload tab.

2. Click "Add files."

3. Choose one or more documents:

   - PDF files, including scanned PDFs
   - Word documents (.docx)
   - Excel files (.xlsx or .xls)
   - CSV files
   - JPG or PNG images

4. Click "Extract events."

5. Wait for the progress message at the bottom of the window.

6. Open the Review events tab.

7. Review every event carefully.

   You can edit the title, dates, times, location, and category directly in
   the table.

   You can delete an event by selecting its row and clicking
   "Delete selected."

   You can add an event manually with "Add event."

   Uncheck the Approved box for any event you do not want to export.

   Use "Check duplicates" to find possible repeated events.

   Events with warnings should be checked carefully, especially dates that
   could be interpreted in more than one way.

8. Open the Export tab.

9. Choose one of the following:

   - One combined calendar
   - A specific calendar, such as School calendar
   - Separate file for each calendar

10. Click "Export .ics calendar."

11. Import the created .ics file into your calendar application.


WHERE EXPORTED FILES ARE SAVED
------------------------------

Exported calendar files are saved in:

C:\Users\YOUR-USERNAME\FamilyCalendarConverter\exports


IMPORTING INTO GOOGLE CALENDAR
------------------------------

1. Open Google Calendar in a web browser.

2. Click the gear icon and choose Settings.

3. Click "Import & export."

4. Click "Select file from your computer."

5. Choose the exported .ics file.

6. Choose the calendar where you want the events added.

7. Click "Import."


SCANNED DOCUMENTS AND PHOTOS
----------------------------

The GitHub Actions build bundles Tesseract OCR and English language data inside
the application package. You do not need to install Tesseract yourself.

OCR results can contain mistakes, especially with photographs, low-quality
scans, handwriting, or unusual calendar layouts. Always review the extracted
events before exporting.


PRIVACY
-------

Your documents, extracted text, settings, and exported calendar files remain on
the computer where you run the application. The application does not upload
your documents to a cloud service and does not require an online account.


IMPORTANT NOTE ABOUT AUTOMATIC EXTRACTION
-----------------------------------------

Automatic calendar extraction is helpful, but it is not perfect. Dates, event
titles, times, and locations can be misread from PDFs, spreadsheets, and
scanned pages.

Always use the Review events screen before exporting. The application is
designed to flag uncertain or ambiguous information instead of silently
guessing.

STAFF SCHEDULE PHOTOS (version 1.1)
-----------------------------------
Spreadsheet-style schedules with ruled Sunday-to-Saturday columns are read one
cell at a time by an offline OCR model included in the application. At least one
cell must show the month, such as "July 1". Before extracting, enter the staff
names in Settings, separated by commas, and check entries marked REVIEW.
