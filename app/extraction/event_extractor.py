from __future__ import annotations

import re
from datetime import timedelta
from typing import Iterable

from app.models import EventCategory, ExtractedEvent
from app.extraction.date_parser import parse_date, parse_time_range

CATEGORY_RULES = [
    (r"\b(pa day|p\.?a\.? day|professional activity day|pd day)\b", EventCategory.SCHOOL),
    (r"\b(holiday|statutory holiday|closure|closed|no school|winter break)\b", EventCategory.HOLIDAY),
    (r"\b(soccer|hockey|baseball|basketball|swim|gymnastics|dance|karate|practice|game|tournament)\b", EventCategory.SPORTS),
    (r"\b(doctor|dentist|appointment|clinic|vaccination|medical)\b", EventCategory.MEDICAL),
    (r"\b(birthday|family|dinner|visit|party|grocery|shopping|library)\b", EventCategory.FAMILY),
    (r"\b(scout|club|lesson|music|piano|art|camp|activity)\b", EventCategory.ACTIVITIES),
    (r"\b(school|class|classroom|teacher|curriculum|report card|interview)\b", EventCategory.SCHOOL),
]

RECURRENCE_PATTERNS = [
    (r"\bevery\s+monday\b", "FREQ=WEEKLY;BYDAY=MO"),
    (r"\bevery\s+tuesday\b", "FREQ=WEEKLY;BYDAY=TU"),
    (r"\bevery\s+wednesday\b", "FREQ=WEEKLY;BYDAY=WE"),
    (r"\bevery\s+thursday\b", "FREQ=WEEKLY;BYDAY=TH"),
    (r"\bevery\s+friday\b", "FREQ=WEEKLY;BYDAY=FR"),
    (r"\bevery\s+saturday\b", "FREQ=WEEKLY;BYDAY=SA"),
    (r"\bevery\s+sunday\b", "FREQ=WEEKLY;BYDAY=SU"),
    (r"\bevery\s+week\b", "FREQ=WEEKLY"),
    (r"\bevery\s+month\b", "FREQ=MONTHLY"),
    (r"\bweekly\b", "FREQ=WEEKLY"),
    (r"\bmonthly\b", "FREQ=MONTHLY"),
]

DATE_RANGE_HEADER = re.compile(
    r"\b(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|"
    r"jul(?:y)?|aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|"
    r"dec(?:ember)?)\s+\d{1,2}\s*[-\u2013\u2014]\s*\d{1,2},?\s+\d{4}\b",
    re.IGNORECASE,
)
HEADER_WORDS = {"event", "date", "start time", "end time", "time", "location", "description"}


def extract_events(
    pages: Iterable[str],
    source_file: str,
    preferred_date_format: str = "auto",
) -> list[ExtractedEvent]:
    """Extract events while preserving context across document paragraphs."""
    events: list[ExtractedEvent] = []

    for page_number, page in enumerate(pages, start=1):
        lines = [line.strip() for line in page.splitlines() if line.strip()]
        pending_title = ""
        last_event: ExtractedEvent | None = None

        for position, line in enumerate(lines):
            lowered = line.lower().strip()
            if lowered.startswith("sheet:") or is_calendar_range_heading(line):
                continue
            if lowered in {"weekly schedule", "schedule", "notes", "agenda"}:
                continue
            if lowered.startswith(("this document is intended", "please review all")):
                continue

            fields = [part.strip() for part in line.split("|")]
            normalized = {
                re.sub(r"\s+", " ", part.lower()).strip(": ")
                for part in fields
            }
            if normalized and normalized.issubset(HEADER_WORDS):
                continue
            if len(fields) > 1 and fields[0].strip().lower() in {
                "event", "title", "activity"
            }:
                continue

            # Explicitly labelled Word paragraphs belong to the current event.
            label_match = re.match(
                r"^\s*(date|time|location|venue|description)\s*:\s*(.*)$",
                line,
                re.IGNORECASE,
            )
            if label_match:
                label, value = label_match.group(1).lower(), label_match.group(2).strip()
                if label == "date":
                    parsed = parse_date(value, preferred_date_format)
                    if parsed.value:
                        title = pending_title or "Untitled event"
                        event = make_event(
                            title, parsed, line, source_file, page_number,
                            preferred_date_format, time_text="", location="", description="",
                        )
                        events.append(event)
                        last_event = event
                        pending_title = ""
                    else:
                        last_event = None
                    continue

                if last_event is None:
                    continue
                if label == "time":
                    if contains_all_day_keyword(value):
                        last_event.all_day = True
                        last_event.start_time = None
                        last_event.end_time = None
                        last_event.warnings = [
                            w for w in last_event.warnings
                            if "No time found" not in w
                        ]
                    else:
                        start_time, end_time = parse_time_range(value)
                        if start_time is not None:
                            last_event.start_time = start_time
                            last_event.end_time = end_time
                            last_event.all_day = False
                            last_event.warnings = [
                                w for w in last_event.warnings
                                if "No time found" not in w
                            ]
                    last_event.needs_review = bool(last_event.warnings)
                elif label in {"location", "venue"}:
                    last_event.location = value
                elif label == "description":
                    last_event.description = value
                last_event.raw_text = " | ".join(
                    part for part in (last_event.raw_text, line) if part
                )
                if label == "description":
                    # In paragraph-oriented Word agendas, Description is the final
                    # field for this event; the next standalone paragraph is a new title.
                    last_event = None
                continue

            # Spreadsheet rows: Event | Date | Start | End | Location | Description | End date.
            structured_date = (
                parse_date(fields[1], preferred_date_format)
                if len(fields) >= 2 else None
            )
            if structured_date and structured_date.value:
                title = clean_title(fields[0])
                time_text = " ".join(fields[2:4]) if len(fields) >= 4 else ""
                location = fields[4] if len(fields) >= 5 else ""
                description = fields[5] if len(fields) >= 6 else ""
                end_date_text = fields[6] if len(fields) >= 7 else ""
                event = make_event(
                    title, structured_date, line, source_file, page_number,
                    preferred_date_format, time_text, location, description,
                    end_date_text,
                )
                events.append(event)
                last_event = event
                pending_title = ""
                continue

            parsed = parse_date(line, preferred_date_format)
            if parsed.value:
                # PDF line with title and date, or date-only line after a pending title.
                # A line that carries its own title wins over a heading above it.
                own_title, own_location = split_dated_line(line, fields)
                if pending_title and not has_words(own_title):
                    title, own_location = pending_title, ""
                else:
                    title = own_title
                event = make_event(
                    title, parsed, line, source_file, page_number,
                    preferred_date_format, line, own_location, "",
                )
                events.append(event)
                last_event = event
                pending_title = ""
                continue

            # Photo cards: a title line directly followed by a "date | time" line
            # starts a new event; it must not be absorbed by the previous event.
            next_line = lines[position + 1] if position + 1 < len(lines) else ""
            if (
                last_event is not None
                and "|" not in line
                and parse_time_range(line)[0] is None
                and looks_like_title(line)
                and is_date_time_line(next_line, preferred_date_format)
            ):
                pending_title = clean_title(line)
                last_event = None
                continue

            # Unlabelled PDF detail line, usually "6:00 PM - 7:30 PM | Venue".
            if last_event is not None:
                if contains_all_day_keyword(line):
                    last_event.all_day = True
                    last_event.start_time = None
                    last_event.end_time = None
                else:
                    start_time, end_time = parse_time_range(line)
                    if start_time is not None:
                        last_event.start_time = start_time
                        last_event.end_time = end_time
                        last_event.all_day = False
                        last_event.warnings = [
                            w for w in last_event.warnings
                            if "No time found" not in w
                        ]
                    elif not lowered.startswith(("page ", "sheet:")):
                        last_event.description = " ".join(
                            part for part in (last_event.description, line) if part
                        )

                if len(fields) > 1 and parse_time_range(line)[0] is not None:
                    last_event.location = fields[1]
                last_event.raw_text = " | ".join(
                    part for part in (last_event.raw_text, line) if part
                )
                last_event.needs_review = bool(last_event.warnings)
                continue

            # A standalone paragraph before a date is most likely the event title.
            if looks_like_title(line):
                pending_title = clean_title(line)

    for event in events:
        event.confidence = score_confidence(event)
    return events


IMAGE_SUFFIXES = (".jpg", ".jpeg", ".png", ".tif", ".tiff", ".heic", ".webp")


def score_confidence(event: ExtractedEvent) -> float:
    """Rough 0-1 score of how likely the event was read correctly.

    Used to sort and colour the review table so the user checks the shaky
    events first instead of reading every row.
    """
    score = 1.0
    title = (event.title or "").strip()
    warnings = " ".join(event.warnings).lower()

    if not title or title.lower() == "untitled event" or len(title) < 3:
        score -= 0.3
    else:
        letters = sum(character.isalpha() for character in title)
        if letters / max(len(title.replace(" ", "")), 1) < 0.5:
            score -= 0.25  # mostly symbols or digits: probably an OCR slip

    if "ambiguous" in warnings:
        score -= 0.35
    if (event.description or "").startswith("REVIEW"):
        score -= 0.3
    for warning in event.warnings:
        lowered = warning.lower()
        if "no time found" in lowered:
            score -= 0.1
        elif "ambiguous" not in lowered:
            score -= 0.15

    if event.end_date and event.start_date and event.end_date < event.start_date:
        score -= 0.2
    if (event.source_file or "").lower().endswith(IMAGE_SUFFIXES):
        score -= 0.1  # read from a photo, not from text

    return round(min(max(score, 0.05), 1.0), 2)


def make_event(
    title: str,
    parsed,
    raw_line: str,
    source_file: str,
    page_number: int,
    preferred_date_format: str,
    time_text: str = "",
    location: str = "",
    description: str = "",
    end_date_text: str = "",
) -> ExtractedEvent:
    start_time, end_time = parse_time_range(time_text)
    all_day = contains_all_day_keyword(time_text)
    if all_day:
        start_time = end_time = None

    # "REVIEW: note" in the description asks the reviewer to check this event.
    review_note = ""
    if description.strip().upper().startswith("REVIEW:"):
        review_note = description.strip()[len("REVIEW:"):].strip()
        description = ""

    end_date = parsed.value
    # A shift that ends at or before its start time (for example 4 PM-12 AM)
    # finishes on the following day.
    if parsed.value and start_time and end_time and end_time <= start_time:
        end_date = parsed.value + timedelta(days=1)
    if end_date_text and parsed.value:
        parsed_end = parse_date(end_date_text, preferred_date_format)
        if parsed_end.value and parsed_end.value >= parsed.value:
            end_date = parsed_end.value

    warnings: list[str] = []
    if parsed.ambiguous:
        warnings.append("Ambiguous date format; confirm the intended date.")
        warnings.append(parsed.format_used)
    if start_time is None and not all_day:
        warnings.append("No time found; imported as an all-day event.")
    if review_note:
        warnings.append(review_note)

    classify_text = title if review_note else " ".join((title, description, raw_line))

    return ExtractedEvent(
        title=clean_title(title),
        start_date=parsed.value,
        end_date=end_date,
        start_time=start_time,
        end_time=end_time,
        all_day=all_day or start_time is None,
        location=clean_title(location) if location else "",
        description=description.strip(),
        category=classify(classify_text),
        recurrence_rule=detect_recurrence(classify_text),
        needs_review=bool(warnings),
        warnings=warnings,
        source_file=source_file,
        source_page=page_number,
        raw_text=raw_line,
    )

def is_calendar_range_heading(line: str) -> bool:
    if not DATE_RANGE_HEADER.search(line):
        return False
    lowered = line.lower()
    return any(
        marker in lowered
        for marker in (
            "test calendar", "calendar for", "weekly agenda",
            "family agenda", "week of", "calendar overview",
        )
    )


def is_date_time_line(line: str, preferred_date_format: str = "auto") -> bool:
    """True for a card line such as "Monday, December 14, 2026 | 6:00 PM to 7:30 PM"."""
    fields = [part.strip() for part in line.split("|")]
    if len(fields) < 2 or not parse_date(fields[0], preferred_date_format).value:
        return False
    value = fields[1]
    return (
        parse_time_range(value)[0] is not None
        or re.sub(r"[\s-]+", "", value.lower()) == "allday"
    )


WEEKDAY_PREFIX = re.compile(
    r"^\s*(?:mon|tue|tues|wed|thu|thur|thurs|fri|sat|sun)(?:day|nesday|sday|rsday|urday)?\.?,?\s+",
    re.IGNORECASE,
)
TIME_OR_ALL_DAY = re.compile(
    r"\ball[\s-]?day\b"
    r"|\b\d{1,2}(?::\d{2})?\s*(?:[ap]\.?m\.?)?\s*(?:-|\u2013|\u2014|to)\s*\d{1,2}(?::\d{2})?\s*(?:[ap]\.?m\.?)?"
    r"|\b\d{1,2}:\d{2}\s*(?:[ap]\.?m\.?)?"
    r"|\b\d{1,2}\s*[ap]\.?m\.?",
    re.IGNORECASE,
)


def has_words(text: str) -> bool:
    """True when the text holds a real title, not just a time or "All day"."""
    text = TIME_OR_ALL_DAY.sub("", text)
    return sum(character.isalpha() for character in text) >= 3 and text.strip() != "Untitled event"


def split_dated_line(line: str, fields: list[str]) -> tuple[str, str]:
    """Title and location from a one-line listing such as
    "Monday, January 4, 2027  Soccer Practice  6:00 PM - 7:30 PM  Community Centre".

    The title is what sits between the date and the time; whatever follows the
    time is taken as the location.
    """
    title = title_from_dated_line(line, fields)
    if len(fields) > 1:
        return title, ""
    title = WEEKDAY_PREFIX.sub("", title)
    match = TIME_OR_ALL_DAY.search(title)
    if not match:
        return clean_title(title), ""
    before = title[:match.start()].strip(" ,;:|-\u2013")
    after = title[match.end():].strip(" ,;:|-\u2013")
    if has_words(before):
        location = after if after and len(after) <= 60 and not TIME_OR_ALL_DAY.search(after) else ""
        return clean_title(before), location
    if has_words(after):  # "6:00 PM Soccer Practice"
        return clean_title(after), ""
    return clean_title(title), ""


def title_from_dated_line(line: str, fields: list[str]) -> str:
    if len(fields) > 1:
        first_date = parse_date(fields[0])
        if first_date.value:
            return clean_title(fields[1])
    # Legacy single-line format: "PA Day - September 8, 2026".
    date_match = re.search(
        r"\b(?:\d{4}-\d{1,2}-\d{1,2}|\d{1,2}/\d{1,2}/\d{4}|"
        r"[A-Za-z]{3,9}\.?\s+\d{1,2},?\s+\d{4}|\d{1,2}\s+[A-Za-z]{3,9}\.?,?\s+\d{4})\b",
        line,
    )
    if date_match:
        title = line[:date_match.start()] + line[date_match.end():]
        return clean_title(title)
    return clean_title(line)


def looks_like_title(line: str) -> bool:
    return 3 <= len(line) <= 120 and not line.lower().startswith(
        ("page ", "sheet:", "date", "time", "family weekly agenda")
    )


def clean_title(line: str) -> str:
    line = re.sub(r"\s+", " ", line)
    line = re.sub(r"^[\-\*\u2022\d.\)\s]+", "", line)
    return line.strip(" |-\u2013") or "Untitled event"


def classify(text: str) -> EventCategory:
    lowered = text.lower()
    for pattern, category in CATEGORY_RULES:
        if re.search(pattern, lowered):
            return category
    return EventCategory.OTHER


def detect_recurrence(text: str) -> str:
    lowered = text.lower()
    for pattern, rule in RECURRENCE_PATTERNS:
        if re.search(pattern, lowered):
            return rule
    return ""


def extract_location(text: str) -> str:
    match = re.search(r"(?:at|location:|venue:)\s+([^|]+)", text, re.IGNORECASE)
    return match.group(1).strip() if match else ""


def contains_all_day_keyword(text: str) -> bool:
    lowered = text.lower()
    return any(
        keyword in lowered
        for keyword in (
            "holiday", "closure", "closed", "pa day", "p.a. day",
            "pd day", "no school", "all day", "allday", "all-day", "winter break",
        )
    )
