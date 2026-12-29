from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from icalendar import Calendar, Event, vText

from app.models import ExtractedEvent

UID_DOMAIN = "familycalendarconverter"
MIN_WEEKLY_REPEATS = 4


def stable_key(*parts: str) -> str:
    """64-bit FNV-1a hash as 16 hex digits.

    The Android app computes the same value in ics.js, so a schedule exported
    from either version gets the same event IDs.
    """
    value = 0xCBF29CE484222325
    for byte in "\x1f".join(parts).encode("utf-8"):
        value ^= byte
        value = (value * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    return f"{value:016x}"


def event_uid(event: ExtractedEvent) -> str:
    """An ID that stays the same when the same schedule is converted again.

    Calendar apps that receive a file with an ID they already know update that
    event instead of adding a second copy, so re-importing a revised schedule
    does not duplicate everything.
    """
    title = " ".join((event.title or "").lower().split())
    start = event.start_time.strftime("%H:%M") if event.start_time and not event.all_day else ""
    return stable_key(
        title,
        event.start_date.isoformat() if event.start_date else "",
        start,
        (event.calendar_name or "").lower(),
    )


def _weekly_signature(event: ExtractedEvent) -> tuple:
    return (
        " ".join((event.title or "").lower().split()),
        event.all_day,
        event.start_time,
        event.end_time,
        (event.end_date - event.start_date).days if event.end_date and event.start_date else 0,
        event.location,
        event.description,
        event.calendar_name,
        event.category,
    )


def combine_weekly_repeats(
    events: list[ExtractedEvent],
    minimum: int = MIN_WEEKLY_REPEATS,
) -> list[tuple[ExtractedEvent, int]]:
    """Group runs of the same event exactly one week apart.

    Returns (event, count) pairs. A count above 1 means the event repeats
    weekly that many times. Only unbroken runs of at least ``minimum`` weeks are
    combined, so the calendar looks exactly the same as with separate events.
    """
    groups: dict[tuple, list[ExtractedEvent]] = defaultdict(list)
    result: list[tuple[ExtractedEvent, int]] = []

    for event in events:
        if event.recurrence_rule or not event.start_date:
            result.append((event, 1))
        else:
            groups[_weekly_signature(event)].append(event)

    for members in groups.values():
        members.sort(key=lambda item: item.start_date)
        run: list[ExtractedEvent] = []

        def flush() -> None:
            if len(run) >= minimum:
                result.append((run[0], len(run)))
            else:
                result.extend((item, 1) for item in run)

        for event in members:
            if run and event.start_date == run[-1].start_date:
                result.append((event, 1))  # same day twice: keep both, never merge
                continue
            if run and event.start_date - run[-1].start_date != timedelta(days=7):
                flush()
                run = []
            run.append(event)
        flush()

    result.sort(key=lambda pair: (pair[0].start_date or date.min, pair[0].start_time or time.min))
    return result


def export_ics(
    events: list[ExtractedEvent],
    output_path: Path,
    timezone_name: str = "America/Toronto",
    calendar_name: str = "Family Calendar Converter",
    combine_weekly: bool = True,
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

    pairs = (
        combine_weekly_repeats(approved_events)
        if combine_weekly
        else [(event, 1) for event in approved_events]
    )

    used_uids: dict[str, int] = defaultdict(int)
    stamp = datetime.now(ZoneInfo("UTC"))

    for item, weekly_count in pairs:
        uid = event_uid(item)
        used_uids[uid] += 1
        if used_uids[uid] > 1:  # two identical events on one day stay separate
            uid = f"{uid}-{used_uids[uid]}"

        event = Event()
        event.add("UID", f"{uid}@{UID_DOMAIN}")
        event.add("DTSTAMP", stamp)
        event.add("SUMMARY", item.title or "Untitled event")

        if item.all_day:
            end_date = item.end_date if item.end_date and item.end_date > item.start_date else item.start_date
            # icalendar marks plain dates with VALUE=DATE by itself.
            event.add("DTSTART", item.start_date)
            event.add("DTEND", end_date + timedelta(days=1))
        else:
            start_time = item.start_time or time(9, 0)
            end_time = item.end_time

            if end_time is None:
                end_time = (datetime.combine(date.min, start_time) + timedelta(hours=1)).time()

            start = datetime.combine(item.start_date, start_time, timezone)
            end = datetime.combine(item.end_date or item.start_date, end_time, timezone)

            if end <= start:
                # An overnight shift such as 19:00-07:00 ends the next morning.
                end = datetime.combine(item.start_date + timedelta(days=1), end_time, timezone)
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
            event.add("RRULE", _parse_rrule(item.recurrence_rule))
        elif weekly_count > 1:
            event.add("RRULE", {"FREQ": "WEEKLY", "COUNT": weekly_count})

        calendar.add_component(event)

    # Outlook needs the time-zone definition inside the file, not just its name.
    calendar.add_missing_timezones()

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(calendar.to_ical())
    return output_path


def _parse_rrule(rule: str) -> dict:
    rule = rule.strip()
    if rule.upper().startswith("RRULE:"):
        rule = rule[6:]
    parts: dict[str, list[str] | str] = {}
    for piece in rule.split(";"):
        if "=" not in piece:
            continue
        key, value = piece.split("=", 1)
        key = key.strip().upper()
        values = [v.strip() for v in value.split(",") if v.strip()]
        parts[key] = values if len(values) > 1 else (values[0] if values else "")
    return parts
