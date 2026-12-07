from __future__ import annotations

from datetime import datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from icalendar import Calendar, Event, vText

from app.models import ExtractedEvent


def export_ics(
    events: list[ExtractedEvent],
    output_path: Path,
    timezone_name: str = "America/Toronto",
    calendar_name: str = "Family Calendar Converter",
) -> Path:
    approved_events = [
        event for event in events
        if event.approved and event.start_date
    ]

    if not approved_events:
        raise ValueError("Select at least one approved event with a valid date.")

    timezone = ZoneInfo(timezone_name)
    calendar = Calendar()
    calendar.add("PRODID", "-//Family Calendar Converter//EN")
    calendar.add("VERSION", "2.0")
    calendar.add("CALSCALE", "GREGORIAN")
    calendar.add("METHOD", "PUBLISH")
    calendar.add("X-WR-CALNAME", vText(calendar_name))
    calendar.add("X-WR-TIMEZONE", vText(timezone_name))

    for item in approved_events:
        event = Event()
        event.add("UID", item.id)
        event.add("DTSTAMP", datetime.now(timezone))
        event.add("SUMMARY", item.title or "Untitled event")

        if item.all_day:
            event.add("DTSTART;VALUE=DATE", item.start_date)
            end_date = item.end_date or item.start_date
            event.add("DTEND;VALUE=DATE", end_date + timedelta(days=1))
        else:
            start_time = item.start_time or time(9, 0)
            end_time = item.end_time

            if end_time is None:
                end_time = time(
                    (start_time.hour + 1) % 24,
                    start_time.minute,
                )

            start = datetime.combine(item.start_date, start_time, timezone)
            end = datetime.combine(
                item.end_date or item.start_date,
                end_time,
                timezone,
            )

            if end <= start:
                end = start + timedelta(hours=1)

            event.add("DTSTART", start)
            event.add("DTEND", end)

        if item.location:
            event.add("LOCATION", item.location)

        if item.description:
            event.add("DESCRIPTION", item.description)

        event.add("CATEGORIES", item.category.value)

        if item.recurrence_rule:
            event.add("RRULE", item.recurrence_rule)

        calendar.add_component(event)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(calendar.to_ical())
    return output_path
