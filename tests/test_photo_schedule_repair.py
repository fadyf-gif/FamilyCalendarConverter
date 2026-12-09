import unittest
from datetime import date

from app.extraction.document_reader import parse_schedule_grid, schedule_band_regions
from app.extraction.event_extractor import extract_events

SCALE = 2.25
NAMES = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday']
LEFT, WIDTH = 103 * SCALE, 83 * SCALE
TODAY = date(2026, 12, 8)
BASE = ['Alison 0800-1600', 'Nikhil 1130-1830', 'Christine 1600-0000']


def word(x, y, text, height=7 * SCALE, width=None):
    return (x, y, x + (width or len(text) * 4 * SCALE), y + height, text)


def build_words(tweaks=True, week_above=False):
    weeks = [
        (0, [21, 22, 23, 24, 25, 26, 27], None),
        (1, [28, 29, 30, 1, 2, 3, 4], 3),
        (2, [5, 6, 7, 8, 9, 10, 11], None),
    ]
    cells = {(number, column): list(BASE) for number in range(3) for column in range(7)}
    if tweaks:
        cells[(0, 1)][0] = 'Alisen 0800-1600'
        cells[(1, 2)][1] = 'Nikhil 1130-1839'
        cells[(2, 3)][0] = 'Qwxz 0800-1600'
        cells[(1, 3)] = ['Canada Day']
    words = []
    top = 300 if week_above else 100
    if week_above:
        for column in range(7):
            words.append(word(LEFT + column * WIDTH + 8, 60, 'Alison', 7 * SCALE, 30 * SCALE))
            words.append(word(LEFT + column * WIDTH + 8 + 35 * SCALE, 60, '0800-1600', 7 * SCALE, 36 * SCALE))
    for number, days, label_column in weeks:
        for column, name in enumerate(NAMES):
            words.append(word(LEFT + column * WIDTH + 20, top, name, 9 * SCALE, 60 * SCALE))
        date_top = top + 12 * SCALE
        for column, day in enumerate(days):
            if label_column == column:
                words.append(word(LEFT + column * WIDTH + 30, date_top, 'July', 8 * SCALE, 16 * SCALE))
                words.append(word(LEFT + column * WIDTH + 55 * SCALE, date_top, str(day), 8 * SCALE, 6 * SCALE))
            else:
                words.append(word(LEFT + column * WIDTH + 65 * SCALE, date_top, str(day), 8 * SCALE, 6 * SCALE))
        for column in range(7):
            for row, line in enumerate(cells[(number, column)]):
                for part, text in enumerate(line.split(' ')):
                    words.append(word(LEFT + column * WIDTH + 8 + part * 22 * SCALE,
                                      date_top + 20 * SCALE + row * 14 * SCALE, text, 7 * SCALE, len(text) * 4 * SCALE))
        top += 100 * SCALE
    return words


class PhotoScheduleRepairTests(unittest.TestCase):
    def events(self, **options):
        lines = parse_schedule_grid(build_words(**options), today=TODAY)
        self.assertIsNotNone(lines)
        events = extract_events(['\n'.join(lines)], 'schedule.jpg')
        return {(event.title, event.start_date): event for event in events}

    def test_every_cell_is_read(self):
        by_key = self.events(tweaks=False)
        shifts = [key for key in by_key if key[0].startswith('Pharmacy Shift')]
        self.assertEqual(len(shifts), 63)
        self.assertFalse(any(event.needs_review for event in by_key.values()))

    def test_ocr_slips_are_repaired_and_flagged(self):
        by_key = self.events()
        fixed_name = by_key[('Pharmacy Shift \u2013 Alison', date(2026, 6, 22))]
        self.assertTrue(fixed_name.needs_review)
        fixed_time = by_key[('Pharmacy Shift \u2013 Nikhil', date(2026, 6, 30))]
        self.assertEqual((fixed_time.start_time.hour, fixed_time.start_time.minute), (11, 30))
        self.assertEqual((fixed_time.end_time.hour, fixed_time.end_time.minute), (18, 30))
        self.assertTrue(fixed_time.needs_review)
        self.assertTrue(by_key[('Pharmacy Shift \u2013 Qwxz', date(2026, 7, 8))].needs_review)
        self.assertIn(('Canada Day', date(2026, 7, 1)), by_key)

    def test_week_above_the_first_header_is_dated_as_the_week_before(self):
        by_key = self.events(tweaks=False, week_above=True)
        above = by_key[('Pharmacy Shift \u2013 Alison', date(2026, 6, 14))]
        self.assertTrue(above.needs_review)
        self.assertIn(('Pharmacy Shift \u2013 Alison', date(2026, 6, 20)), by_key)

    def test_band_regions(self):
        regions = schedule_band_regions(build_words())
        self.assertEqual(len(regions), 3)
        self.assertTrue(all(top < bottom for top, bottom in regions))


if __name__ == '__main__':
    unittest.main()
