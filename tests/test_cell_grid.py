import unittest
from datetime import date, time

from PIL import Image

from app.extraction.document_reader import read_cell_grid
from app.extraction.event_extractor import extract_events
from app.extraction.grid_extractor import match_staff, read_schedule_grid
from tests.sample_calendar import draw_sample


class CellGridTests(unittest.TestCase):
    def test_every_cell_gets_its_own_date_and_times(self):
        events = extract_events(["\n".join(read_cell_grid(draw_sample()))], "sample.png")

        notes = [event for event in events if event.all_day]
        self.assertEqual([(e.title, e.start_date) for e in notes],
                         [("Canada Day", date(2026, 7, 1))])
        events = [event for event in events if not event.all_day]
        self.assertEqual(len(events), 28)
        self.assertEqual(events[0].start_date, date(2026, 6, 28))
        self.assertEqual(events[-1].start_date, date(2026, 7, 11))
        self.assertEqual(events[0].title, "Pharmacy Shift – Jordan")
        self.assertEqual(events[0].start_time, time(8, 0))
        # A shift ending at 0000 finishes on the following day.
        self.assertEqual(events[1].end_date, date(2026, 6, 29))

    def test_other_pictures_are_left_to_the_other_readers(self):
        self.assertIsNone(read_schedule_grid(Image.new("RGB", (900, 600), "white")))

    def test_staff_list_repairs_dropped_thin_letters(self):
        staff = ("Maria", "Kamil", "Kamila")
        self.assertEqual(match_staff("Mara", staff)[0], "Maria")
        self.assertEqual(match_staff("Kaml", staff)[0], "Kamil")
        self.assertEqual(match_staff("Kamla", staff)[0], "Kamila")


if __name__ == "__main__":
    unittest.main()
