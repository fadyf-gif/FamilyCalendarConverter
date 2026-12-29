from __future__ import annotations

import re
from datetime import date, time
from typing import Optional

MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4,
    "may": 5, "june": 6, "july": 7, "august": 8,
    "september": 9, "october": 10, "november": 11, "december": 12,
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "sept": 9, "oct": 10,
    "nov": 11, "dec": 12,
}

ISO_DATE = re.compile(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b")
MONTH_DAY_YEAR = re.compile(r"\b([A-Za-z]{3,9})\.?\s+(\d{1,2}),?\s+(\d{4})\b")
DAY_MONTH_YEAR = re.compile(r"\b(\d{1,2})\s+([A-Za-z]{3,9})\.?,?\s+(\d{4})\b")
SLASH_DATE = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b")
DASH_DATE = re.compile(r"\b(\d{1,2})-(\d{1,2})-(\d{4})\b")

TIME_PATTERN = re.compile(
    r"(?:(\d{1,2}):(\d{2})\s*([ap]\.?m\.?)?)|(?:(\d{1,2})\s*([ap]\.?m\.?))",
    re.IGNORECASE,
)


class ParsedDate:
    def __init__(
        self,
        value: Optional[date],
        ambiguous: bool = False,
        format_used: str = "",
    ) -> None:
        self.value = value
        self.ambiguous = ambiguous
        self.format_used = format_used


def parse_date(text: str, preferred_format: str = "auto") -> ParsedDate:
    cleaned = " ".join(text.strip().split())

    match = ISO_DATE.search(cleaned)
    if match:
        year, month, day = map(int, match.groups())
        return safe_date(year, month, day, "ISO date")

    match = MONTH_DAY_YEAR.search(cleaned)
    if match:
        month_name, day, year = match.groups()
        month = MONTHS.get(month_name.lower())
        if month:
            return safe_date(int(year), month, int(day), "Month Day, Year")

    match = DAY_MONTH_YEAR.search(cleaned)
    if match:
        day, month_name, year = match.groups()
        month = MONTHS.get(month_name.lower())
        if month:
            return safe_date(int(year), month, int(day), "Day Month Year")

    match = SLASH_DATE.search(cleaned)
    if match:
        first, second, year = map(int, match.groups())

        if preferred_format == "day_month":
            return safe_date(year, second, first, "DD/MM/YYYY")

        if preferred_format == "month_day":
            return safe_date(year, first, second, "MM/DD/YYYY")

        if first > 12 and second <= 12:
            return safe_date(year, second, first, "DD/MM/YYYY")

        if second > 12 and first <= 12:
            return safe_date(year, first, second, "MM/DD/YYYY")

        return ParsedDate(
            None,
            ambiguous=True,
            format_used=f"Ambiguous numeric date: {cleaned}",
        )

    match = DASH_DATE.search(cleaned)
    if match:
        first, second, year = map(int, match.groups())
        return ParsedDate(
            None,
            ambiguous=True,
            format_used=f"Ambiguous dashed date: {cleaned}",
        )

    return ParsedDate(None, format_used="No recognizable date")


def safe_date(year: int, month: int, day: int, format_used: str) -> ParsedDate:
    try:
        return ParsedDate(date(year, month, day), format_used=format_used)
    except ValueError:
        return ParsedDate(
            None,
            format_used=f"Invalid calendar date: {format_used}",
        )


def parse_time(text: str) -> Optional[time]:
    match = TIME_PATTERN.search(text)
    if not match:
        return None

    if match.group(1) is not None:
        return build_time(match.group(1), match.group(2), match.group(3))

    return build_time(match.group(4), "0", match.group(5))


def parse_time_range(text: str) -> tuple[Optional[time], Optional[time]]:
    matches = [
        match
        for match in TIME_PATTERN.finditer(text)
        if match.group(1) is not None or match.group(4) is not None
    ]

    if len(matches) >= 2:
        first = matches[0]
        second = matches[1]

        if first.group(1) is not None:
            start = build_time(first.group(1), first.group(2), first.group(3))
        else:
            start = build_time(first.group(4), "0", first.group(5))

        if second.group(1) is not None:
            end = build_time(second.group(1), second.group(2), second.group(3))
        else:
            end = build_time(second.group(4), "0", second.group(5))

        return start, end

    if len(matches) == 1:
        return parse_time(text), None

    return None, None


def build_time(hour: str, minute: str, meridiem: str) -> Optional[time]:
    try:
        hour_value = int(hour)
        minute_value = int(minute or 0)
        meridiem_value = (meridiem or "").replace(".", "").lower()

        if meridiem_value in {"pm", "p"} and hour_value != 12:
            hour_value += 12
        elif meridiem_value in {"am", "a"} and hour_value == 12:
            hour_value = 0

        if not 0 <= hour_value <= 23 or not 0 <= minute_value <= 59:
            return None

        return time(hour_value, minute_value)
    except (TypeError, ValueError):
        return None
