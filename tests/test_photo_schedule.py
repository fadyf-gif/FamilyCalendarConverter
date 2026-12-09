import unittest
from datetime import date, time

from app.extraction.document_reader import looks_like_week_grid, parse_schedule_grid
from app.extraction.event_extractor import extract_events

SCALE = 2.25
NAMES = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday']
LEFT, WIDTH = 103 * SCALE, 83 * SCALE
TODAY = date(2026, 12, 8)


def word(x, y, text, height=7 * SCALE, width=None):
    return (x, y, x + (width or len(text) * 4 * SCALE), y + height, text)


def build_words(noisy=False, month_label=True):
    weeks = [
        (0, [21, 22, 23, 24, 25, 26, 27], None),
        (1, [28, 29, 30, 1, 2, 3, 4], 3),
        (2, [5, 6, 7, 8, 9, 10, 11], None),
    ]
    cells = {
        (0, 0): ['Christine 0800-1600', 'Zsa Zsa 1600-0000'],
        (0, 1): ['Alison 0800-1600'],
        (1, 3): ['Canada Day'],
        (1, 4): ['Christine 0800-1600'],
        (2, 4): ['Camille 0800-1430**', 'Divna 1000-1700 (PS)'],
        (2, 6): ['Nikhil 0800-1600', 'Alison back'],
    }
    words = []
    top = 100
    for number, days, label_column in weeks:
        for column, name in enumerate(NAMES):
            words.append(word(LEFT + column * WIDTH + 20, top, name, 9 * SCALE, 60 * SCALE))
        date_top = top + 12 * SCALE
        for column, day in enumerate(days):
            if label_column == column and month_label:
                if noisy:
                    words.append(word(LEFT + column * WIDTH + 10, date_top, 'July1', 8 * SCALE, 22 * SCALE))
                else:
                    words.append(word(LEFT + column * WIDTH + 30, date_top, 'July', 8 * SCALE, 16 * SCALE))
                    words.append(word(LEFT + column * WIDTH + 55 * SCALE, date_top, str(day), 8 * SCALE, 6 * SCALE))
            else:
                text = f'|{day}' if noisy and column % 2 == 0 else str(day)
                words.append(word(LEFT + column * WIDTH + 65 * SCALE, date_top, text, 8 * SCALE, 6 * SCALE))
        for column in range(7):
            for row, line in enumerate(cells.get((number, column), [])):
                for part, text in enumerate(line.split(' ')):
                    words.append(word(LEFT + column * WIDTH + 8 + part * 22 * SCALE,
                                      date_top + 20 * SCALE + row * 14 * SCALE, text, 7 * SCALE, len(text) * 4 * SCALE))
        top += 100 * SCALE
    return words


class PhotoScheduleTests(unittest.TestCase):
    def events_for(self, **options):
        lines = parse_schedule_grid(build_words(**options), today=TODAY)
        self.assertIsNotNone(lines)
        events = extract_events(['\n'.join(lines)], 'schedule.jpg')
        return {(event.title, event.start_date): event for event in events}

    def test_spreadsheet_photo_schedule(self):
        by_key = self.events_for()

        christine = by_key[('Pharmacy Shift \u2013 Christine', date(2026, 6, 21))]
        self.assertEqual((christine.start_time, christine.end_time), (time(8), time(16)))

        late = by_key[('Pharmacy Shift \u2013 Zsa Zsa', date(2026, 6, 21))]
        self.assertEqual((late.start_time, late.end_time, late.end_date), (time(16), time(0), date(2026, 6, 22)))

        self.assertIn(('Canada Day', date(2026, 7, 1)), by_key)
        self.assertIn(('Pharmacy Shift \u2013 Christine', date(2026, 7, 2)), by_key)
        self.assertTrue(by_key[('Pharmacy Shift \u2013 Camille', date(2026, 7, 9))].needs_review)
        self.assertIn(('Alison back', date(2026, 7, 11)), by_key)

    def test_cell_border_noise_and_glued_month_label(self):
        by_key = self.events_for(noisy=True)
        self.assertIn(('Pharmacy Shift \u2013 Christine', date(2026, 6, 21)), by_key)
        self.assertIn(('Pharmacy Shift \u2013 Christine', date(2026, 7, 2)), by_key)

    def test_name_and_time_with_misaligned_ocr_boxes_still_form_shift(self):
        words = build_words()
        # OCR can place digit boxes lower than capital letters on the same line.
        adjusted = []
        for left, top, right, bottom, text in words:
            if text == '0800-1600':
                top += 10
                bottom += 10
            adjusted.append((left, top, right, bottom, text))
        lines = parse_schedule_grid(adjusted, today=TODAY)
        self.assertIsNotNone(lines)
        events = extract_events(['\n'.join(lines)], 'schedule.jpg')
        christine = next(
            event for event in events
            if event.title == 'Pharmacy Shift \u2013 Christine' and event.start_date == date(2026, 6, 21)
        )
        self.assertEqual((christine.start_time, christine.end_time), (time(8), time(16)))

    def test_name_and_time_with_large_vertical_box_offset_still_form_shift(self):
        words = build_words()
        adjusted = []
        for left, top, right, bottom, text in words:
            if text == '0800-1600':
                top += 18
                bottom += 18
            adjusted.append((left, top, right, bottom, text))
        lines = parse_schedule_grid(adjusted, today=TODAY)
        self.assertIsNotNone(lines)
        events = extract_events(['\n'.join(lines)], 'schedule.jpg')
        christine = next(
            event for event in events
            if event.title == 'Pharmacy Shift \u2013 Christine' and event.start_date == date(2026, 6, 21)
        )
        self.assertEqual((christine.start_time, christine.end_time), (time(8), time(16)))

    def test_repeated_headers_use_each_band_own_column_geometry(self):
        words = build_words()
        adjusted = []
        band_height = 100 * SCALE
        for left, top, right, bottom, text in words:
            band = min(2, max(0, int((top - 100) / band_height)))
            # Simulate a photographed rota whose weekly blocks have different
            # horizontal scale and offset (for example, perspective/skew).
            factor = (0.82, 1.0, 1.16)[band]
            offset = band * 35
            adjusted.append((left * factor + offset, top,
                             right * factor + offset, bottom, text))
        lines = parse_schedule_grid(adjusted, today=TODAY)
        self.assertIsNotNone(lines)
        events = extract_events(['\n'.join(lines)], 'schedule.jpg')
        by_key = {(event.title, event.start_date): event for event in events}
        self.assertIn(('Pharmacy Shift \u2013 Christine', date(2026, 6, 21)), by_key)
        self.assertIn(('Pharmacy Shift \u2013 Christine', date(2026, 7, 2)), by_key)
        self.assertIn(('Pharmacy Shift \u2013 Camille', date(2026, 7, 9)), by_key)


    def test_schedule_survives_partial_ocr_of_day_numbers(self):
        words = build_words()
        # Simulate OCR missing just one date label (22) in the first weekly
        # band. Keep the other weeks and the July 1 month anchor intact.
        partial = [
            item for item in words
            if not (item[4] == '22' and item[1] < 200)
        ]
        lines = parse_schedule_grid(partial, today=TODAY)
        self.assertIsNotNone(lines)
        events = extract_events(['\n'.join(lines)], 'schedule.jpg')
        by_key = {(event.title, event.start_date): event for event in events}
        self.assertIn(('Pharmacy Shift \u2013 Christine', date(2026, 6, 21)), by_key)
        self.assertIn(('Pharmacy Shift \u2013 Zsa Zsa', date(2026, 6, 21)), by_key)

    def test_missing_month_name_is_inferred_and_flagged(self):
        by_key = self.events_for(month_label=False)
        shift = by_key[('Pharmacy Shift \u2013 Christine', date(2026, 6, 21))]
        self.assertTrue(shift.needs_review)

    def test_page_without_weekday_header_is_ignored(self):
        report = []
        self.assertIsNone(parse_schedule_grid([(10, 10, 60, 20, 'Hello')], today=TODAY, report=report))
        self.assertTrue(report)
        self.assertFalse(looks_like_week_grid('Soccer Practice at the community centre'))
        self.assertTrue(looks_like_week_grid('Sunday Monday Tuesday Wednesday'))


if __name__ == '__main__':
    unittest.main()
