import unittest
from datetime import date

from app.extraction.document_reader import parse_calendar_grid
from app.extraction.event_extractor import extract_events

ROW_TOPS = [157, 244, 332, 420, 508]
NAMES = ['SUNDAY', 'MONDAY', 'TUESDAY', 'WEDNESDAY', 'THURSDAY', 'FRIDAY', 'SATURDAY']


def build_december_page():
    words = []
    for index, name in enumerate(NAMES):
        words.append((45 + 95 * index, 125, 97 + 95 * index, 138, name))
    words += [(661, 592, 735, 606, 'December'), (738, 592, 769, 606, '2026')]
    for day in range(1, 32):
        column, row = (day + 1) % 7, (day + 1) // 7
        left, top = 31 + 95 * column, ROW_TOPS[row]
        words.append((left, top, left + 9 * len(str(day)), top + 15, str(day)))

    def cell(day, lines):
        column, row = (day + 1) % 7, (day + 1) // 7
        for number, text in enumerate(lines):
            x = 31 + 95 * column
            top = ROW_TOPS[row] + 18 + 12 * number
            if text.startswith('SH:'):
                top = ROW_TOPS[row] + 66
            for part, word in enumerate(text.split()):
                words.append((x + 5 + 40 * part, top, x + 40 + 40 * part, top + 10, word))

    cell(1, ['Happy Birthday', 'Luka!', 'SH: Eve'])
    cell(2, ['Winter Concert', 'SH: Elle'])
    cell(18, ['Last Day of', 'School for 2026!', 'PJ Day'])
    words += [(240, 451, 362, 491, 'Winter'), (374, 451, 482, 491, 'Break')]
    boxes = [(0, 0, 792, 612), (544, 153, 592, 197), (532, 418, 592, 469)]
    return words, boxes


class SchoolCalendarTests(unittest.TestCase):
    def test_month_grid_pdf_events_and_pictures(self):
        words, boxes = build_december_page()
        lines = parse_calendar_grid(words, boxes, (792, 612))
        self.assertIsNotNone(lines)
        events = extract_events(['\n'.join(lines)], 'calendar.pdf')
        by_title = {}
        for event in events:
            by_title.setdefault(event.title, []).append(event)

        self.assertEqual(by_title['Happy Birthday Luka!'][0].start_date, date(2026, 12, 1))
        self.assertEqual(by_title['Special Helper \u2013 Eve'][0].start_date, date(2026, 12, 1))
        self.assertEqual(by_title['Special Helper \u2013 Elle'][0].start_date, date(2026, 12, 2))
        self.assertEqual(by_title['Winter Concert'][0].start_date, date(2026, 12, 2))
        self.assertEqual(by_title['Last Day of School for 2026!'][0].start_date, date(2026, 12, 18))
        self.assertEqual(by_title['PJ Day'][0].start_date, date(2026, 12, 18))

        winter_break = by_title['Winter Break'][0]
        self.assertEqual((winter_break.start_date, winter_break.end_date), (date(2026, 12, 20), date(2026, 12, 26)))
        self.assertTrue(winter_break.needs_review)

        pictures = by_title['Picture on calendar']
        self.assertEqual(sorted(event.start_date for event in pictures), [date(2026, 12, 4), date(2026, 12, 25)])
        self.assertTrue(all(event.needs_review and event.warnings for event in pictures))

    def test_non_calendar_page_is_ignored(self):
        self.assertIsNone(parse_calendar_grid([(10, 10, 50, 20, 'Hello')], [], (792, 612)))


if __name__ == '__main__':
    unittest.main()
