from __future__ import annotations

import re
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
    r"dec(?:ember)?)\s+\d{1,2}\s*[-–—]\s*\d{1,2},?\s+\d{4}\b",
    re.IGNORECASE,
)
HEADER_WORDS = {"event", "date", "start time", "end time", "time", "location", "description"}


def extract_events(
    pages: Iterable[str],
    source_file: str,
    preferred_date_format: str = "auto",
) -> list[ExtractedEvent]:
    """Extract events from both row-oriented spreadsheets and line-oriented documents."""
    events: list[ExtractedEvent] = []

    for page_number, page in enumerate(pages, start=1):
        lines = [line.strip() for line in page.splitlines() if line.strip()]
        last_event: ExtractedEvent | None = None
        last_event_line = -1

        for line_number, line in enumerate(lines):
            if line.lower().startswith("sheet:") or is_calendar_range_heading(line):
                continue

            fields = [part.strip() for part in line.split("|")]
            normalized = {re.sub(r"\s+", " ", part.lower()).strip(": ") for part in fields}
            if normalized and normalized.issubset(HEADER_WORDS):
                continue
            if len(fields) > 1 and fields[0].strip().lower() in {"event", "title", "activity"}:
                continue

            # Spreadsheet rows have an explicit Event | Date | Start | End | Location | Description layout.
            structured_date = parse_date(fields[1], preferred_date_format) if len(fields) >= 2 else None
            parsed = structured_date if structured_date and structured_date.value else parse_date(
                line, preferred_date_format
            )

            if parsed.value:
                if structured_date and structured_date.value:
                    title = clean_title(fields[0])
                    time_text = " ".join(fields[2:4]) if len(fields) >= 4 else line
                    location = fields[4] if len(fields) >= 5 else ""
                    description = fields[5] if len(fields) >= 6 else ""
                    start_time, end_time = parse_time_range(time_text)
                    all_day = contains_all_day_keyword(time_text)
                    if all_day:
                        start_time = end_time = None
                else:
                    # In PDFs, the date and title commonly share a line, while time/location
                    # are printed on the following line.
                    title = title_from_dated_line(line, fields)
                    start_time, end_time = parse_time_range(line)
                    location = ""
                    description = ""
                    all_day = contains_all_day_keyword(line)

                warnings: list[str] = []
                if parsed.ambiguous:
                    warnings.append("Ambiguous date format; confirm the intended date.")
                    warnings.append(parsed.format_used)
                if start_time is None and not all_day:
                    warnings.append("No time found; imported as an all-day event.")

                event = ExtractedEvent(
                    title=title or "Untitled event",
                    start_date=parsed.value,
                    end_date=parsed.value,
                    start_time=start_time,
                    end_time=end_time,
                    all_day=all_day or start_time is None,
                    location=clean_title(location) if location else "",
                    description=description.strip(),
                    category=classify(" ".join((title, description, line))),
                    recurrence_rule=detect_recurrence(" ".join((title, description, line))),
                    needs_review=bool(warnings),
                    warnings=warnings,
                    source_file=source_file,
                    source_page=page_number,
                    raw_text=line,
                )
                events.append(event)
                last_event = event
                last_event_line = line_number
                continue

            # Attach the immediately following detail lines to the event just created.
            if last_event is not None and line_number == last_event_line + 1:
                detail_fields = [part.strip() for part in line.split("|")]
                if contains_all_day_keyword(line):
                    last_event.all_day = True
                    last_event.start_time = None
                    last_event.end_time = None
                    if len(detail_fields) > 1:
                        last_event.location = detail_fields[1]
                else:
                    detail_start, detail_end = parse_time_range(line)
                    if detail_start is not None:
                        last_event.start_time = detail_start
                        last_event.end_time = detail_end
                        last_event.all_day = False
                        last_event.warnings = [
                            warning for warning in last_event.warnings
                            if "No time found" not in warning
                        ]
                        last_event.needs_review = bool(last_event.warnings)
                        if len(detail_fields) > 1:
                            last_event.location = detail_fields[1]
                    elif not line.lower().startswith(("page ", "sheet:")):
                        if not last_event.location and len(detail_fields) > 1:
                            last_event.location = detail_fields[-1]
                        last_event.description = " ".join(
                            part for part in (last_event.description, line) if part
                        )
                last_event.raw_text = " | ".join(
                    part for part in (last_event.raw_text, line) if part
                )
                last_event_line = line_number
            else:
                last_event = None
                last_event_line = -1

    return events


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
            "pd day", "no school", "all day", "winter break",
        )
    )
