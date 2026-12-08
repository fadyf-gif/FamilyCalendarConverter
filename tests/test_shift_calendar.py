import tempfile
import unittest
from datetime import date, time
from pathlib import Path

from openpyxl import Workbook

from app.extraction.document_reader import read_document
from app.extraction.event_extractor import extract_events


class ShiftCalendarTests(unittest.TestCase):
    def test_month_grid_shifts_are_extracted_with_overnight_end(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'shifts.xlsx'
            workbook = Workbook()
            sheet = workbook.active
            sheet.title = 'December 2026'
            sheet.append(['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'])
            sheet.append([None,
                          '1\n\n8 AM\u20134 PM: Chris\n12 PM\u20138 PM: Jacs\n4 PM\u201312 AM: Abs',
                          '2\n\n8 AM\u20134 PM: Abs\n12 PM\u20138 PM: Laks\n4 PM\u201312 AM: Chris'])
            totals = workbook.create_sheet('Shift Totals')
            totals.append(['Pharmacist', '8 AM\u20134 PM', '12 PM\u20138 PM', '4 PM\u201312 AM', 'Total shifts'])
            totals.append(['Chris', 9, 9, 6, 24])
            workbook.save(path)
            events = extract_events(read_document(path).pages, str(path))

        self.assertEqual(len(events), 6)
        first, second, third = events[:3]
        self.assertEqual(first.title, 'Pharmacy Shift \u2013 Chris')
        self.assertEqual(first.start_date, date(2026, 12, 1))
        self.assertEqual((first.start_time, first.end_time), (time(8), time(16)))
        self.assertFalse(first.all_day)
        self.assertEqual(second.start_time, time(12))
        self.assertEqual(third.title, 'Pharmacy Shift \u2013 Abs')
        self.assertEqual((third.start_time, third.end_time), (time(16), time(0)))
        self.assertEqual(third.end_date, date(2026, 12, 2))
        self.assertEqual(events[5].end_date, date(2026, 12, 3))


if __name__ == '__main__':
    unittest.main()
