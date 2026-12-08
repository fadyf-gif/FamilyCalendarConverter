import tempfile
import unittest
from datetime import date, time
from pathlib import Path

from docx import Document
from openpyxl import Workbook

from app.extraction.document_reader import normalize_photo_cards, read_document
from app.extraction.event_extractor import extract_events


class ScheduleImportTests(unittest.TestCase):
    def test_word_table_title_takes_priority_over_document_heading(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'schedule.docx'
            document = Document()
            document.add_heading('January Activities')
            table = document.add_table(rows=0, cols=4)
            for values in [('Date', 'Event', 'Time', 'Location'),
                           ('Monday, January 4, 2027', 'Soccer Practice', '6:00 PM - 7:30 PM', 'Community Centre')]:
                for cell, value in zip(table.add_row().cells, values):
                    cell.text = value
            document.save(path)
            events = extract_events(read_document(path).pages, str(path))
        self.assertEqual(len(events), 1)
        self.assertEqual((events[0].title, events[0].start_time, events[0].location),
                         ('Soccer Practice', time(18), 'Community Centre'))

    def test_excel_preserves_empty_cells_and_multiple_slots_on_one_date(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'schedule.xlsx'
            workbook = Workbook()
            workbook.active.append(['Date', 'Soccer Practice', 'Piano Lesson', 'Library Visit'])
            workbook.active.append(['January 4, 2027', None, '4:00 PM - 4:45 PM', '6:00 PM - 7:00 PM'])
            workbook.save(path)
            events = extract_events(read_document(path).pages, str(path))
        self.assertEqual([(event.title, event.start_time) for event in events],
                         [('Piano Lesson', time(16)), ('Library Visit', time(18))])

    def test_photo_card_text_preserves_event_fields(self):
        text = ('Family Weekly Agenda\nDecember 14-20, 2026 - Test calendar\n'
                'Soccer Practice\nMonday, December 14, 2026 | 6:00 PM to 7:30 PM\n'
                'Community Centre | Bring cleats\nSchool PA Day\n'
                'Tuesday, December 15, 2026 | All day\nSchool | No classes')
        events = extract_events([normalize_photo_cards(text)], 'photo.jpg')
        self.assertEqual(len(events), 2)
        self.assertEqual((events[0].title, events[0].start_date, events[0].start_time,
                          events[0].location, events[0].description),
                         ('Soccer Practice', date(2026, 12, 14), time(18), 'Community Centre', 'Bring cleats'))
        self.assertEqual(events[1].title, 'School PA Day')
        self.assertTrue(events[1].all_day)
