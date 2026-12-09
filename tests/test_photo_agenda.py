import unittest
from datetime import date, time

from app.extraction.document_reader import parse_agenda_rows
from app.extraction.event_extractor import extract_events


def box(x, y, text, height=18, width=None):
    return (x, y, x + (width or 10 * len(text)), y + height, text)


def build_words():
    words = [box(40, 170, 'Dec', 25, 50), box(100, 170, '8', 25, 15), box(110, 170, '-', 25, 15),
             box(130, 170, 'Dec', 25, 50), box(190, 170, '14,', 25, 30), box(225, 170, '2026', 25, 50)]
    rows = [
        ('Mon', 'Dec', '8', 270, [('8:30', '17:00', 'Work'), ('19:00', '19:30', 'Strength Training (Home Gym)')]),
        ('Tue', 'Dec', '9', 395, [('09:15', '10:00', 'Pharmacy Appointment'), ('20:00', '22:00', 'Gaming')]),
        ('Wed', 'Dec', '10', 520, [('19:45', '20:30', 'Family Dinner')]),
    ]
    for weekday, month, day, top, events in rows:
        words += [box(40, top, weekday, 30, 60), box(40, top + 34, month, 22, 40),
                  box(90, top + 34, day, 22, 20 * len(day)), box(40, top + 67, 'Start strong', 22, 100)]
        for number, (start, end, title) in enumerate(events):
            y = top - 5 + number * 34
            words += [box(215, y, 'Ic', 20, 25), box(262, y, start, 20, 50), box(318, y, '-', 20, 10),
                      box(335, y, end, 20, 50)]
            x = 393
            for part in title.split(' '):
                words.append(box(x, y, part, 20, 9 * len(part)))
                x += 9 * len(part) + 8
        words.append(box(858, top - 5, 'Review family budget', 20, 180))
    words += [box(66, 1090, 'Upcoming', 20, 80), box(150, 1090, 'Events', 20, 60),
              box(437, 1090, 'To-Do', 20, 60), box(440, 1122, 'Renew car insurance', 18, 160)]
    for number, (month, day, title) in enumerate([('Dec', '15', 'Son - Piano Exam'),
                                                  ('Dec', '18', 'Dentist Appointment (Family)')]):
        y = 1122 + number * 26
        words += [box(30, y, month, 18, 30), box(62, y, day, 18, 20)]
        x = 114
        for part in title.split(' '):
            words.append(box(x, y, part, 18, 9 * len(part)))
            x += 9 * len(part) + 7
    return words


class PhotoAgendaTests(unittest.TestCase):
    def test_week_agenda_picture(self):
        lines = parse_agenda_rows(build_words(), today=date(2026, 12, 8))
        self.assertIsNotNone(lines)
        events = extract_events(['\n'.join(lines)], 'agenda.jpg')
        by_key = {(event.title, event.start_date): event for event in events}

        work = by_key[('Work', date(2026, 12, 8))]
        self.assertEqual((work.start_time, work.end_time), (time(8, 30), time(17, 0)))
        self.assertIn(('Strength Training (Home Gym)', date(2026, 12, 8)), by_key)
        self.assertIn(('Pharmacy Appointment', date(2026, 12, 9)), by_key)
        self.assertEqual(by_key[('Gaming', date(2026, 12, 9))].end_time, time(22, 0))
        self.assertIn(('Family Dinner', date(2026, 12, 10)), by_key)

        upcoming = by_key[('Son - Piano Exam', date(2026, 12, 15))]
        self.assertTrue(upcoming.all_day)
        self.assertIn(('Dentist Appointment (Family)', date(2026, 12, 18)), by_key)
        self.assertNotIn('Review family budget', {event.title for event in events})
        self.assertNotIn('Renew car insurance', {event.title for event in events})

    def test_page_without_day_labels_is_ignored(self):
        report = []
        self.assertIsNone(parse_agenda_rows([(10, 10, 60, 30, 'Hello')], today=date(2026, 12, 8), report=report))
        self.assertTrue(report)


if __name__ == '__main__':
    unittest.main()
