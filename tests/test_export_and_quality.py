import json
import subprocess
import shutil
import tempfile
import unittest
from datetime import date, time
from pathlib import Path

from icalendar import Calendar
from PIL import Image, ImageDraw

from app.export.ics_exporter import combine_weekly_repeats, event_uid, export_ics
from app.extraction.document_reader import column_name, skew_angle
from app.extraction.event_extractor import extract_events, score_confidence, split_dated_line
from app.models import ExtractedEvent

ROOT = Path(__file__).resolve().parents[1]


def export(events, **options):
    with tempfile.TemporaryDirectory() as folder:
        path = export_ics(events, Path(folder) / "out.ics", **options)
        return path.read_text(encoding="utf-8")


class IcsExportTests(unittest.TestCase):
    def test_all_day_event_has_a_single_value_date_parameter(self):
        text = export([ExtractedEvent(title="PA Day", start_date=date(2027, 1, 15), all_day=True)])
        self.assertIn("DTSTART;VALUE=DATE:20270115", text)
        self.assertIn("DTEND;VALUE=DATE:20270116", text)
        self.assertNotIn("VALUE=DATE;VALUE=DATE", text)

    def test_timed_events_carry_the_time_zone_definition(self):
        text = export([ExtractedEvent(title="Swim", start_date=date(2027, 1, 15), start_time=time(18))])
        self.assertIn("BEGIN:VTIMEZONE", text)
        self.assertIn("TZID:America/Toronto", text)

    def test_uid_is_the_same_for_the_same_event_on_every_export(self):
        make = lambda: ExtractedEvent(title="Swim  lesson", start_date=date(2027, 1, 15), start_time=time(18))
        self.assertEqual(event_uid(make()), event_uid(make()))
        first = Calendar.from_ical(export([make()])).walk("VEVENT")[0]["UID"]
        second = Calendar.from_ical(export([make()])).walk("VEVENT")[0]["UID"]
        self.assertEqual(first, second)

    def test_identical_events_on_one_day_get_different_uids(self):
        events = [ExtractedEvent(title="Shift", start_date=date(2027, 1, 15), start_time=time(8)) for _ in range(2)]
        uids = {e["UID"] for e in Calendar.from_ical(export(events, combine_weekly=False)).walk("VEVENT")}
        self.assertEqual(len(uids), 2)

    def test_weekly_runs_of_four_or_more_become_one_repeating_event(self):
        days = [date(2027, 1, 4), date(2027, 1, 11), date(2027, 1, 18), date(2027, 1, 25), date(2027, 2, 8)]
        events = [ExtractedEvent(title="Swim", start_date=d, start_time=time(18), end_time=time(19)) for d in days]
        pairs = combine_weekly_repeats(events)
        self.assertEqual(sorted(count for _, count in pairs), [1, 4])
        calendar = Calendar.from_ical(export(events))
        rules = [dict(e.get("RRULE", {})) for e in calendar.walk("VEVENT")]
        self.assertIn({"FREQ": ["WEEKLY"], "COUNT": [4]}, rules)
        self.assertEqual(len(calendar.walk("VEVENT")), 2)

    def test_short_runs_and_changed_times_are_not_combined(self):
        days = [date(2027, 1, 4), date(2027, 1, 11), date(2027, 1, 18)]
        events = [ExtractedEvent(title="Swim", start_date=d, start_time=time(18)) for d in days]
        events.append(ExtractedEvent(title="Swim", start_date=date(2027, 1, 25), start_time=time(17)))
        self.assertTrue(all(count == 1 for _, count in combine_weekly_repeats(events)))

    def test_overnight_shift_ends_the_next_morning(self):
        event = ExtractedEvent(title="Night", start_date=date(2027, 1, 15), start_time=time(19), end_time=time(7))
        vevent = Calendar.from_ical(export([event])).walk("VEVENT")[0]
        self.assertEqual(vevent["DTEND"].dt.date(), date(2027, 1, 16))
        self.assertEqual(vevent["DTEND"].dt.time(), time(7))

    def test_existing_rrule_text_is_written_as_a_rule(self):
        event = ExtractedEvent(title="Piano", start_date=date(2027, 1, 4), start_time=time(16),
                               recurrence_rule="FREQ=WEEKLY;BYDAY=MO,WE")
        text = export([event])
        self.assertIn("RRULE:FREQ=WEEKLY;BYDAY=MO,WE", text)

    @unittest.skipUnless(shutil.which("node"), "Node.js is needed to run the phone's export code")
    def test_phone_and_desktop_give_an_event_the_same_uid(self):
        script = (
            f"import {{ eventUid }} from '{(ROOT / 'android/web/ics.js').as_uri()}';"
            "console.log(eventUid({title: 'Swim  Lesson', date: '2027-01-15', start: '18:00'}));"
        )
        result = subprocess.run(["node", "--input-type=module", "-e", script],
                                capture_output=True, text=True, check=True)
        desktop = event_uid(ExtractedEvent(title="Swim  Lesson", start_date=date(2027, 1, 15),
                                           start_time=time(18), calendar_name="Family"))
        self.assertEqual(result.stdout.strip(), desktop)


class ReadingTests(unittest.TestCase):
    def test_one_line_listing_splits_title_time_and_location(self):
        line = "Tuesday, January 5, 2027  Piano Lesson  4:00 PM - 4:45 PM  Music Studio"
        self.assertEqual(split_dated_line(line, [line]), ("Piano Lesson", "Music Studio"))

    def test_line_with_own_title_is_not_renamed_after_the_heading_above_it(self):
        text = "Winter Dates 2027\nMonday, January 4, 2027  Soccer Practice  6:00 PM - 7:30 PM"
        events = extract_events([text], "news.pdf")
        self.assertEqual([e.title for e in events], ["Soccer Practice"])

    def test_common_column_names_are_understood(self):
        self.assertEqual([column_name(c) for c in ("Start", "End:", "Where", "Notes")],
                         ["start time", "end time", "location", "description"])

    def test_confidence_drops_for_ambiguous_or_garbled_events(self):
        clean = ExtractedEvent(title="Soccer Practice", start_date=date(2027, 1, 4), start_time=time(18))
        garbled = ExtractedEvent(title="7|:0 #1", start_date=date(2027, 1, 4),
                                 warnings=["Ambiguous date format; confirm the intended date."],
                                 source_file="photo.jpg")
        self.assertEqual(score_confidence(clean), 1.0)
        self.assertLess(score_confidence(garbled), 0.6)

    def test_tilted_photo_is_measured_and_straight_one_left_alone(self):
        page = Image.new("RGB", (900, 600), "white")
        pen = ImageDraw.Draw(page)
        for row in range(12):
            pen.rectangle([60, 40 + row * 45, 840, 52 + row * 45], fill="black")
        self.assertEqual(skew_angle(page), 0.0)
        self.assertAlmostEqual(skew_angle(page.rotate(2.5, expand=True, fillcolor="white")), -2.5, delta=0.2)

    def test_confidence_survives_a_csv_round_trip(self):
        event = ExtractedEvent(title="Swim", start_date=date(2027, 1, 4), confidence=0.42)
        data = json.loads(json.dumps(event.to_dict(), default=str))
        self.assertAlmostEqual(ExtractedEvent.from_dict(data).confidence, 0.42)


if __name__ == "__main__":
    unittest.main()
