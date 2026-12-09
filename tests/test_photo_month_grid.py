import unittest
from datetime import date, time

from app.extraction.document_reader import SHORT_SHIFT_HINT, parse_month_grid
from app.extraction.event_extractor import extract_events

NAMES = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
PEOPLE = ['Chris', 'Jacs', 'Abs', 'Laks']
SHIFTS = ['8A-4P:', '12P-8P:', '4P-12A:']


def box(x, y, text, height=22, width=None):
    return (x, y, x + (width or 12 * len(text)), y + height, text)


def person(day, row):
    return PEOPLE[(day + row) % 4]


def build_words(with_header=True, noisy=False):
    words = [box(687, 28, 'Pharmacy', 34, 150), box(850, 28, 'Schedule', 34, 150), box(1010, 28, '-', 34, 20),
             box(1040, 28, 'December', 34, 160), box(1210, 28, '2026', 34, 90)]
    if with_header:
        words += [box(100 + column * 297, 100, name, 24, 100) for column, name in enumerate(NAMES)]
    for day in range(1, 32):
        column = date(2026, 12, day).weekday()
        week = day // 7
        x = 12 + column * 297
        y = 140 + week * 188
        label = f'|{day}' if noisy and day % 3 == 0 else str(day)
        words.append(box(x, y, label, 26, 14 * len(str(day))))
        for row, shift in enumerate(SHIFTS):
            line_y = y + 34 + row * 42
            words += [box(x, line_y, shift, 22, 90), box(x + 100, line_y, person(day, row), 22, 60)]
    return words


class PhotoMonthGridTests(unittest.TestCase):
    def events(self, **options):
        lines = parse_month_grid(build_words(**options), today=date(2026, 12, 8))
        self.assertIsNotNone(lines)
        self.assertEqual(len(lines), 93)
        events = extract_events(['\n'.join(lines)], 'schedule.jpg')
        return {(event.title, event.start_date, event.start_time): event for event in events}

    def test_month_calendar_picture(self):
        by_key = self.events()
        first = by_key[(f'Pharmacy Shift \u2013 {person(1, 0)}', date(2026, 12, 1), time(8))]
        self.assertEqual(first.end_time, time(16))
        midday = by_key[(f'Pharmacy Shift \u2013 {person(1, 1)}', date(2026, 12, 1), time(12))]
        self.assertEqual(midday.end_time, time(20))
        late = by_key[(f'Pharmacy Shift \u2013 {person(1, 2)}', date(2026, 12, 1), time(16))]
        self.assertEqual((late.end_time, late.end_date), (time(0), date(2026, 12, 2)))
        last = by_key[(f'Pharmacy Shift \u2013 {person(31, 2)}', date(2026, 12, 31), time(16))]
        self.assertEqual(last.end_date, date(2027, 1, 1))

    def test_works_without_a_readable_header_and_with_border_noise(self):
        by_key = self.events(with_header=False, noisy=True)
        self.assertIn((f'Pharmacy Shift \u2013 {person(1, 0)}', date(2026, 12, 1), time(8)), by_key)
        self.assertIn((f'Pharmacy Shift \u2013 {person(30, 0)}', date(2026, 12, 30), time(8)), by_key)
        self.assertIn((f'Pharmacy Shift \u2013 {person(9, 1)}', date(2026, 12, 9), time(12)), by_key)

    def test_hint_pattern(self):
        self.assertEqual(len(SHORT_SHIFT_HINT.findall('8A-4P: Chris 12P-8P: Jacs 4P-12A: Abs')), 3)


if __name__ == '__main__':
    unittest.main()
