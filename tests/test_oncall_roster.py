import tempfile
import unittest
from datetime import date
from pathlib import Path

from openpyxl import Workbook

from app.extraction.document_reader import read_document
from app.extraction.event_extractor import extract_events


class OnCallRosterTests(unittest.TestCase):
    def test_daily_roster_creates_one_all_day_event_per_filled_column(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'oncall.xlsx'
            workbook = Workbook()
            sheet = workbook.active
            sheet.title = 'Pharmacist On-Call 2026'
            sheet.append(['Day', 'Date', 'Holiday', 'On-Call', 'Saturday Shift'])
            sheet.append(['Thursday', date(2026, 1, 1), 'New Years Day', 'Hubert', None])
            sheet.append(['Friday', date(2026, 1, 2), None, 'Gary', None])
            sheet.append(['Saturday', date(2026, 1, 3), None, 'Gary', 'Vivian'])
            workbook.create_sheet('Comments')
            workbook.save(path)
            events = extract_events(read_document(path).pages, str(path))

        self.assertEqual(len(events), 5)
        titles = [(event.title, event.start_date) for event in events]
        self.assertIn(('New Years Day', date(2026, 1, 1)), titles)
        self.assertIn(('On-Call \u2013 Hubert', date(2026, 1, 1)), titles)
        self.assertIn(('On-Call \u2013 Gary', date(2026, 1, 2)), titles)
        self.assertIn(('Saturday Shift \u2013 Vivian', date(2026, 1, 3)), titles)
        self.assertTrue(all(event.all_day for event in events))
        self.assertEqual(sum('Gary' in event.title for event in events), 2)


if __name__ == '__main__':
    unittest.main()
