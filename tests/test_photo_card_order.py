import unittest
from datetime import date, time

from app.extraction.event_extractor import extract_events


class PhotoCardOrderTests(unittest.TestCase):
    def test_next_card_title_is_not_absorbed_by_previous_event(self):
        text = (
            'Family Weekly Agenda\n'
            'December 14-20, 2026 - Test calendar\n'
            'Soccer Practice\n'
            'Monday, December 14, 2026 | 6:00 PM to 7:30 PM\n'
            'North London Community Centre | Weekly soccer practice for Child 1\n'
            'School PA Day\n'
            'Tuesday, December 15, 2026 | Allday\n'
            'School | No school for students; professional activity day for staff\n'
            'Library Visit\n'
            'Tuesday, December 15, 2026 | 3:30 PM to 4:30 PM\n'
            'Central Library | Return books and borrow new ones'
        )
        events = extract_events([text], 'photo.jpg')
        self.assertEqual([event.title for event in events],
                         ['Soccer Practice', 'School PA Day', 'Library Visit'])
        self.assertEqual(events[0].start_date, date(2026, 12, 14))
        self.assertEqual((events[0].start_time, events[0].end_time), (time(18), time(19, 30)))
        self.assertFalse(events[0].all_day)
        self.assertTrue(events[1].all_day)
        self.assertEqual(events[2].start_time, time(15, 30))


if __name__ == '__main__':
    unittest.main()
