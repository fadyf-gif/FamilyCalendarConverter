from __future__ import annotations

import re
from typing import Iterable

from app.models import EventCategory, ExtractedEvent
from app.extraction.date_parser import parse_date, parse_time_range

CATEGORY_RULES = [
    (r"\b(pa day|p\.?a\.? day|professional activity day|pd day)\b", EventCategory.SCHOOL),
    (r"\b(holiday|statutory holiday|closure|closed|no school)\b", EventCategory.HOLIDAY),
    (
        r"\b(soccer|hockey|baseball|basketball|swim|gymnastics|dance|karate|practice|game|tournament)\b",
        EventCategory.SPORTS,
    ),
    (
        r"\b(doctor|dentist|appointment|clinic|vaccination|medical)\b",
        EventCategory.MEDICAL,
    ),
    (r"\b(birthday|family|dinner|visit|party)\b", EventCategory.FAMILY),
    (
        r"\b(scout|club|lesson|music|piano|art|camp|activity)\b",
        EventCategory.ACTIVITIES,
    ),
    (
        r"\b(school|class|classroom|teacher|curriculum|report card|interview)\b",
        EventCategory.SCHOOL,
    ),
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


def extract_events(
    pages: Iterable[str],
    source_file: str,
    preferred_date_format: str = "auto",
) -> list[ExtractedEvent]:
    events: list[ExtractedEvent] = []
    current_title = ""

    for page_number, page in enumerate(pages, start=1):
        for raw_line in page.splitlines():
            line = raw_line.strip()

            if not line:
                continue

            parsed = parse_date(line, preferred_date_format)

            if not parsed.value and looks_like_title(line):
                current_title = clean_title(line)
                continue

            if not parsed.value:
                continue

            start_time, end_time = parse_time_range(line)
            all_day = start_time is None
            title = current_title or clean_title(line)
            warnings: list[str] = []

            if parsed.ambiguous:
                warnings.append("Ambiguous date format; confirm the intended date.")
                warnings.append(parsed.format_used)

            if all_day and not contains_all_day_keyword(line):
                warnings.append("No time found; imported as an all-day event.")

            end_date = parsed.value
            range_match = re.search(
                r"\b(?:to|through|until|-|\u2013)\b",
                line,
                re.IGNORECASE,
            )

            if range_match:
                dates_in_line = re.findall(
                    r"\b\d{1,2}/\d{1,2}/\d{4}\b|\b\d{4}-\d{1,2}-\d{1,2}\b",
                    line,
                )

                if len(dates_in_line) >= 2:
                    second = parse_date(dates_in_line[-1], preferred_date_format)

                    if second.value and second.value >= parsed.value:
                        end_date = second.value

            events.append(
                ExtractedEvent(
                    title=title,
                    start_date=parsed.value,
                    end_date=end_date,
                    start_time=start_time,
                    end_time=end_time,
                    all_day=all_day,
                    location=extract_location(line),
                    description=line,
                    category=classify(line),
                    recurrence_rule=detect_recurrence(line),
                    needs_review=bool(warnings),
                    warnings=warnings,
                    source_file=source_file,
                    source_page=page_number,
                    raw_text=line,
                )
            )

            current_title = ""

    return events


def looks_like_title(line: str) -> bool:
    return (
        3 <= len(line) <= 120
        and not line.lower().startswith(("page ", "sheet:", "date", "time"))
        and not re.fullmatch(r"[\d\s/:.\-|]+", line)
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
    match = re.search(
        r"(?:at|location:|venue:)\s+([^|]+)",
        text,
        re.IGNORECASE,
    )
    return match.group(1).strip() if match else ""


def contains_all_day_keyword(text: str) -> bool:
    lowered = text.lower()
    return any(
        keyword in lowered
        for keyword in (
            "holiday", "closure", "closed", "pa day", "p.a. day",
            "pd day", "no school", "all day",
        )
    )
