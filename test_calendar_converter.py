from __future__ import annotations

import tempfile
import unittest
from datetime import date, time
from pathlib import Path

from openpyxl import Workbook
from docx import Document

from app.extraction.date_parser import parse_date, parse_time_range
from app.extraction.document_reader import read_document
from app.extraction.event_extractor import extract_events
from app.extraction.duplicates import find_duplicates
from app.export.ics_exporter import export_ics
from app.export.csv_exporter import export_csv
from app.models import EventCategory, ExtractedEvent


class CalendarConverterTests(unittest.TestCase):
    def test_ambiguous_numeric_date_is_flagged(self):
        result = parse_date("08/09/2026")
        self.assertTrue(result.ambiguous)
        self.assertIsNone(result.value)

    def test_written_date_is_parsed(self):
        result = parse_date("September 8, 2026")
        self.assertEqual(result.value, date(2026, 9, 8))
        self.assertFalse(result.ambiguous)

    def test_time_range_is_parsed(self):
        start, end = parse_time_range("9:00 AM to 10:30 AM")
        self.assertEqual(start, time(9, 0))
        self.assertEqual(end, time(10, 30))

    def test_event_extraction_finds_pa_day(self):
        events = extract_events(
            ["PA Day - September 8, 2026"],
            "test.txt",
        )

        self.assertEqual(len(events), 1)
        self.assertEqual(events[0].start_date, date(2026, 9, 8))
        self.assertEqual(events[0].category, EventCategory.SCHOOL)
        self.assertTrue(events[0].all_day)


    def test_pdf_weekly_agenda_layout_keeps_title_and_following_time(self):
        pages = ["""Family Weekly Agenda
December 14-20, 2026 - Test calendar for Family Calendar Converter
Mon, December 14, 2026 | Soccer Practice
06:00 PM - 07:30 PM | North London Community Centre
Weekly soccer practice for Child 1
Tue, December 15, 2026 | School PA Day
All day | School
No school for students; professional activity day for staff
Wed, December 16, 2026 | Dentist Appointment
10:30 AM - 11:15 AM | Bright Smiles Dental, 123 Main Street
Child 2 routine dental cleaning
"""]
        events = extract_events(pages, "weekly_agenda.pdf")

        self.assertEqual(len(events), 3)
        self.assertEqual(events[0].title, "Soccer Practice")
        self.assertEqual(events[0].start_date, date(2026, 12, 14))
        self.assertEqual(events[0].start_time, time(18, 0))
        self.assertEqual(events[0].end_time, time(19, 30))
        self.assertEqual(events[0].location, "North London Community Centre")
        self.assertIn("Weekly soccer practice", events[0].description)
        self.assertEqual(events[1].title, "School PA Day")
        self.assertTrue(events[1].all_day)
        self.assertEqual(events[2].title, "Dentist Appointment")
        self.assertEqual(events[2].start_time, time(10, 30))
        self.assertEqual(events[2].end_time, time(11, 15))

    def test_excel_header_is_not_imported_and_columns_are_mapped(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "weekly_agenda.xlsx"
            workbook = Workbook()
            sheet = workbook.active
            sheet.title = "Weekly Agenda"
            sheet.append(["Event", "Date", "Start Time", "End Time", "Location", "Description"])
            sheet.append(["Soccer Practice", "December 14, 2026", "06:00 PM", "07:30 PM",
                          "North London Community Centre", "Weekly soccer practice"])
            sheet.append(["School PA Day", "December 15, 2026", "All day", "",
                          "School", "No school"])
            workbook.save(path)

            result = read_document(path)
            events = extract_events(result.pages, str(path))

            self.assertEqual(len(events), 2)
            self.assertEqual(events[0].title, "Soccer Practice")
            self.assertEqual(events[0].start_time, time(18, 0))
            self.assertEqual(events[0].end_time, time(19, 30))
            self.assertEqual(events[0].location, "North London Community Centre")
            self.assertEqual(events[1].title, "School PA Day")
            self.assertTrue(events[1].all_day)

    def test_duplicate_detection(self):
        event_one = ExtractedEvent(
            title="Soccer Practice",
            start_date=date(2026, 9, 10),
        )
        event_two = ExtractedEvent(
            title="soccer practice",
            start_date=date(2026, 9, 10),
        )

        groups = find_duplicates([event_one, event_two])
        self.assertEqual(len(groups), 1)
        self.assertEqual(len(groups[0].duplicates), 1)

    def test_word_document_extracts_complete_events_across_paragraphs(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "calendar.docx"
            document = Document()
            document.add_paragraph("Family Weekly Agenda")
            document.add_paragraph("December 14-20, 2026")
            document.add_paragraph("Test calendar for Family Calendar Converter")
            document.add_paragraph("Weekly Schedule")

            entries = [
                ("Soccer Practice", "Monday, December 14, 2026", "6:00 PM to 7:30 PM",
                 "North London Community Centre", "Weekly soccer practice for Child 1"),
                ("School PA Day", "Tuesday, December 15, 2026", "All day",
                 "School", "No school for students; professional activity day for staff"),
                ("Library Visit", "Tuesday, December 15, 2026", "3:30 PM to 4:30 PM",
                 "Central Library", "Return books and borrow new ones"),
                ("Dentist Appointment", "Wednesday, December 16, 2026", "10:30 AM to 11:15 AM",
                 "Bright Smiles Dental, 123 Main Street", "Child 2 routine dental cleaning"),
                ("Family Dinner", "Wednesday, December 16, 2026", "6:30 PM to 8:00 PM",
                 "Home", "Family dinner and weekly planning"),
                ("Piano Lesson", "Thursday, December 17, 2026", "4:00 PM to 4:45 PM",
                 "Home", "Weekly piano lesson"),
                ("Hockey Game", "Friday, December 18, 2026", "7:00 PM to 8:30 PM",
                 "City Sports Arena", "Child 1 hockey game"),
                ("Winter Break Begins", "Saturday, December 19, 2026", "All day",
                 "School", "School closed for winter break"),
                ("Grocery Shopping", "Saturday, December 19, 2026", "11:00 AM to 12:30 PM",
                 "Costco", "Weekly grocery shopping"),
                ("Birthday Party", "Sunday, December 20, 2026", "2:00 PM to 4:30 PM",
                 "Community Hall", "Family birthday celebration"),
            ]

            for title, event_date, event_time, location, description in entries:
                document.add_paragraph(title)
                document.add_paragraph(f"Date: {event_date}")
                document.add_paragraph(f"Time: {event_time}")
                document.add_paragraph(f"Location: {location}")
                document.add_paragraph(f"Description: {description}")

            document.add_paragraph("Notes")
            document.add_paragraph("This document is intended for testing Family Calendar Converter.")
            document.save(path)

            result = read_document(path)
            self.assertEqual(len(result.pages), 1)
            events = extract_events(result.pages, str(path))

            self.assertEqual(len(events), 10)
            self.assertEqual(events[0].title, "Soccer Practice")
            self.assertEqual(events[0].start_date, date(2026, 12, 14))
            self.assertEqual(events[0].start_time, time(18, 0))
            self.assertEqual(events[0].end_time, time(19, 30))
            self.assertEqual(events[0].location, "North London Community Centre")
            self.assertEqual(events[0].description, "Weekly soccer practice for Child 1")
            self.assertTrue(events[1].all_day)
            self.assertEqual(events[2].title, "Library Visit")
            self.assertEqual(events[2].start_time, time(15, 30))
            self.assertEqual(events[3].location, "Bright Smiles Dental, 123 Main Street")
            self.assertEqual(events[9].title, "Birthday Party")
            self.assertEqual(events[9].start_time, time(14, 0))

    def test_excel_document_reading(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "calendar.xlsx"
            workbook = Workbook()
            sheet = workbook.active
            sheet.append(["Event", "Date", "Time"])
            sheet.append(["Dentist", "2026-09-12", "2:00 PM"])
            workbook.save(path)

            result = read_document(path)
            self.assertTrue(any("Dentist" in page for page in result.pages))

    def test_csv_document_reading(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "calendar.csv"
            path.write_text(
                "Event,Date,Time\nSoccer Practice,2026-09-10,4:00 PM\n",
                encoding="utf-8",
            )

            result = read_document(path)
            self.assertTrue(any("Soccer Practice" in page for page in result.pages))

    def test_ics_export(self):
        with tempfile.TemporaryDirectory() as folder:
            event = ExtractedEvent(
                title="Soccer Practice",
                start_date=date(2026, 9, 10),
                start_time=time(18, 0),
                end_time=time(19, 0),
                location="Community Centre",
                category=EventCategory.SPORTS,
            )

            output = export_ics([event], Path(folder) / "test.ics")
            content = output.read_text(encoding="utf-8")

            self.assertIn("BEGIN:VCALENDAR", content)
            self.assertIn("BEGIN:VEVENT", content)
            self.assertIn("SUMMARY:Soccer Practice", content)
            self.assertIn("LOCATION:Community Centre", content)

    def test_csv_export(self):
        with tempfile.TemporaryDirectory() as folder:
            event = ExtractedEvent(title="Dentist", start_date=date(2026, 9, 12))
            output = export_csv([event], Path(folder) / "backup.csv")
            content = output.read_text(encoding="utf-8-sig")

            self.assertIn("Dentist", content)
            self.assertIn("2026-09-12", content)


if __name__ == "__main__":
    unittest.main()
