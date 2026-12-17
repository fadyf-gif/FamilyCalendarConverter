"""Read month/week grid calendars (spreadsheet screenshots and straight photos).

Whole-page OCR reads straight across the day columns, so shifts from different
days are merged and the bare day numbers never form a date. This module finds
the seven day columns from the grid lines, OCRs one text line of one column at
a time, and derives each date from the line's position in the grid.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, time, timedelta
from statistics import median
from typing import Optional

import numpy as np
from PIL import Image, ImageFilter, ImageOps
from rapidfuzz import fuzz, process

from app.extraction.date_parser import MONTHS

WEEKDAYS = ["sunday", "monday", "tuesday", "wednesday",
            "thursday", "friday", "saturday"]
LOW_CONFIDENCE = 0.7
MIN_SHIFTS = 6           # fewer means some other kind of calendar
INK_LEVEL = 110          # brightest channel of "black" text or border pixels
MIN_WIDTH = 1400         # smaller images are enlarged before analysis
# (greyscale, blur, shrink, vertical padding, gamma); blur and padding are
# relative to text height. Chosen by measurement on a re-sharpened screenshot.
VARIANTS = (
    (False, 0.10, 1.00, 0.42, 1.0),
    (False, 0.10, 1.00, 0.25, 0.55),
    (True, 0.10, 0.75, 0.25, 0.55),
    (False, 0.00, 1.00, 0.33, 1.0),
    (False, 0.07, 0.55, 0.25, 1.0),
)
# Letters that smear into their neighbours and get dropped or swapped.
THIN_LETTERS = set("iIl1tjfr")

SHIFT = re.compile(
    r"^(?P<name>.*?[A-Za-z].*?)[\s|:]*"
    r"(?<![0-9])(?P<start>[0-9Oo]{4}|[0-9]{3})\s*[-–—~.:]+\s*"
    r"(?P<end>[0-9Oo]{4}|[0-9]{3})(?![0-9])(?P<rest>.*)$"
)
DAY_LABEL = re.compile(r"^(?:(?P<month>[A-Za-z]{3,9})\.?\s*)?(?P<day>\d{1,2})$")


@dataclass
class Line:
    column: int
    top: int
    bottom: int
    left: int
    right: int
    source: Image.Image
    text: str = ""
    confidence: float = 0.0
    readings: list = field(default_factory=list)


def read_schedule_grid(
    image: Image.Image,
    staff_names: tuple = (),
    today: Optional[date] = None,
) -> Optional[tuple[list[dict], list[dict]]]:
    """Return (shifts, notes), or None when this is not a staff schedule grid
    so that the other photo readers can try it."""
    image = ImageOps.exif_transpose(image).convert("RGB")

    if image.width < MIN_WIDTH:
        scale = MIN_WIDTH / image.width
        image = image.resize(
            (MIN_WIDTH, round(image.height * scale)), Image.Resampling.LANCZOS
        )

    # Brightest channel: coloured cell fills turn light, black text stays dark.
    ink = np.asarray(image).max(axis=2) < INK_LEVEL
    columns = find_columns(ink)

    if columns is None:
        return None

    lines = find_text_lines(image, ink, columns)

    for line in lines:
        ocr_line(line)

    headers = find_week_headers(lines)

    if not headers:
        return None

    return build_records(lines, headers, today or date.today(), staff_names)


def find_columns(ink: np.ndarray) -> Optional[list[int]]:
    """Find the 8 evenly spaced vertical borders of the 7 day columns."""
    for threshold in (0.35, 0.2, 0.1):
        positions = np.flatnonzero(ink.mean(axis=0) > threshold)
        borders: list[int] = []

        for x in positions:
            if not borders or x - borders[-1] > 4:
                borders.append(int(x))

        best: Optional[list[int]] = None
        best_error = 0.06

        for i, first in enumerate(borders):
            for last in borders[i + 7:]:
                pitch = (last - first) / 7

                if pitch < ink.shape[1] / 14:
                    continue

                chosen = [
                    min(borders, key=lambda x: abs(x - (first + n * pitch)))
                    for n in range(8)
                ]
                error = max(
                    abs(x - (first + n * pitch)) for n, x in enumerate(chosen)
                ) / pitch

                if error < best_error:
                    best, best_error = chosen, error

        if best:
            return best

    return None


def find_text_lines(
    source: Image.Image, ink: np.ndarray, columns: list[int]
) -> list[Line]:
    lines: list[Line] = []
    max_height = (columns[-1] - columns[0]) // 7 // 3

    for column in range(7):
        left, right = columns[column] + 4, columns[column + 1] - 3
        cell = ink[:, left:right].copy()
        cell[cell.mean(axis=1) > 0.6] = False          # horizontal borders
        cell[:, cell.mean(axis=0) > 0.35] = False      # leftover vertical ones
        rows = cell.sum(axis=1) >= 2
        edges = np.flatnonzero(np.diff(np.r_[False, rows, False].astype(int)))

        for top, bottom in zip(edges[::2], edges[1::2]):
            if not 9 <= bottom - top <= max_height:
                continue

            used = np.flatnonzero(cell[top:bottom].any(axis=0))
            x0, x1 = left + used[0], left + used[-1] + 1

            if x1 - x0 < 6:
                continue

            lines.append(Line(
                column, int(top), int(bottom),
                int(max(x0 - 5, left)), int(min(x1 + 5, right)), source,
            ))

    return lines


_engine = None


def get_engine():
    """PP-OCR recognition model; ships inside the rapidocr package (offline)."""
    global _engine

    if _engine is None:
        from rapidocr import RapidOCR

        _engine = RapidOCR(params={"Global.log_level": "error"})

    return _engine


def prepare(line: Line, variant: tuple) -> np.ndarray:
    """Cut one text line out and soften it by the given amounts."""
    grey, blur, shrink, pad, gamma = variant
    height = line.bottom - line.top
    margin = max(round(height * pad), 2)
    picture = line.source.crop((
        line.left, max(line.top - margin, 0),
        line.right, line.bottom + margin,
    ))

    if blur:
        picture = picture.filter(ImageFilter.GaussianBlur(height * blur))
    if shrink != 1:
        picture = picture.resize(
            (max(round(picture.width * shrink), 1),
             max(round(picture.height * shrink), 1)),
            Image.Resampling.BOX,
        )

    picture = picture.resize(
        (max(round(picture.width * 48 / picture.height), 1), 48),
        Image.Resampling.BICUBIC,
    )

    if grey:
        picture = picture.convert("L")
    if gamma != 1:
        picture = picture.point(
            [round(255 * (v / 255) ** gamma) for v in range(256)]
            * len(picture.getbands())
        )
    return np.asarray(picture.convert("RGB"))


def ocr_line(line: Line) -> None:
    """Read a line several ways; screenshots that were re-saved or sharpened
    confuse digits such as 8 and 5, and one rendering alone is not reliable."""
    for variant in VARIANTS:
        result = get_engine()(
            prepare(line, variant),
            use_det=False, use_cls=False, use_rec=True,
        )

        if result.txts and result.txts[0].strip():
            line.readings.append(
                (result.txts[0].strip(" |_[]"), float(result.scores[0]))
            )

    if line.readings:
        line.text, line.confidence = consensus(line.readings)


def consensus(readings: list[tuple[str, float]]) -> tuple[str, float]:
    """Vote on name, start and end separately for shifts, else on the text."""
    shifts = [(SHIFT.match(text), score) for text, score in readings]
    shifts = [(match, score) for match, score in shifts if match]

    def vote(pairs) -> tuple[str, float]:
        totals: Counter = Counter()
        for value, score in pairs:
            totals[value] += score
        value, total = totals.most_common(1)[0]
        return value, total / sum(totals.values())

    if len(shifts) * 2 < len(readings):
        text, share = vote(readings)
        best = max(score for value, score in readings if value == text)
        return text, min(best, share if len(readings) > 1 else best)

    name, name_share = vote((" ".join(m["name"].split()), c) for m, c in shifts)
    start, start_share = vote((m["start"].upper().replace("O", "0"), c) for m, c in shifts)
    end, end_share = vote((m["end"].upper().replace("O", "0"), c) for m, c in shifts)
    rest, _ = vote((m["rest"].strip(), c) for m, c in shifts)
    return (
        f"{name} {start}-{end} {rest}".strip(),
        min(name_share, start_share, end_share),
    )


def weekday_of(text: str) -> Optional[int]:
    word = re.sub(r"[^a-z]", "", text.lower())
    match = process.extractOne(word, WEEKDAYS, scorer=fuzz.ratio,
                               score_cutoff=75)
    return match[2] if match else None


def find_week_headers(lines: list[Line]) -> list[tuple[int, int]]:
    """Return (y, weekday shown in the first column) for each header row."""
    found = sorted(
        (line.top, (weekday_of(line.text) - line.column) % 7)
        for line in lines
        if weekday_of(line.text) is not None
    )
    groups: list[list[tuple[int, int]]] = []

    for item in found:
        if groups and item[0] - groups[-1][0][0] < 12:
            groups[-1].append(item)
        else:
            groups.append([item])

    return [
        (group[0][0], Counter(first for _, first in group).most_common(1)[0][0])
        for group in groups
        if len(group) >= 3
    ]


def build_records(
    lines: list[Line],
    headers: list[tuple[int, int]],
    today: date,
    staff_names: tuple,
) -> Optional[tuple[list[dict], list[dict]]]:
    tops = [y for y, _ in headers]
    gaps = [b - a for a, b in zip(tops, tops[1:])]
    pitch = median(gaps) if gaps else None

    # Week number of each header, tolerating a header row that was not read.
    weeks = [0]
    for gap in gaps:
        weeks.append(weeks[-1] + max(1, round(gap / pitch)))

    cells: dict[tuple[int, int], list[Line]] = {}

    for line in sorted(lines, key=lambda item: item.top):
        if weekday_of(line.text) is not None:
            continue

        above = [i for i, y in enumerate(tops) if y < line.top]

        if above:
            index = above[-1]
            extra = int((line.top - tops[index]) // (pitch * 1.15)) if pitch else 0
            week = weeks[index] + extra
        elif pitch and tops[0] - line.top <= pitch:
            week = -1                      # partial week above the first header
        else:
            continue                       # phone status bar, toolbar, etc.

        cells.setdefault((week, line.column), []).append(line)

    start = find_first_sunday(cells, headers[0][1], today)

    if start is None:
        return None

    mismatched = {
        week
        for (week, column), items in cells.items()
        if week >= 0
        and (label := DAY_LABEL.match(items[0].text))
        and int(label["day"]) != (start + timedelta(days=week * 7 + column)).day
    }
    shifts: list[dict] = []
    notes: list[dict] = []

    for (week, column), items in sorted(cells.items()):
        day = start + timedelta(days=week * 7 + column)
        date_note = (["day numbers in this week did not match, check the date"]
                     if week in mismatched else [])
        texts: list[Line] = []

        for line in items:
            if DAY_LABEL.match(line.text):
                continue

            match = SHIFT.match(line.text)

            if match:
                shifts.append(make_shift(match, line, day, staff_names, date_note))
            elif week >= 0 and len(re.findall(r"[A-Za-z]", line.text)) >= 3:
                previous = texts[-1] if texts else None

                if previous and line.top - previous.bottom < previous.bottom - previous.top:
                    previous.text += " - " + line.text
                    previous.bottom = line.bottom
                    previous.confidence = min(previous.confidence, line.confidence)
                else:
                    texts.append(line)

        for line in texts:
            unsure = line.confidence < LOW_CONFIDENCE or re.search(r"\d{3}", line.text)
            notes.append({
                "day": day,
                "text": line.text,
                "notes": date_note + (["entry was hard to read"] if unsure else []),
            })

    if len(shifts) < MIN_SHIFTS:
        return None

    return shifts, notes


def find_first_sunday(
    cells: dict[tuple[int, int], list[Line]], first_weekday: int, today: date
) -> Optional[date]:
    """Date of column 0 in week 0, anchored on a label such as 'July 1'.

    The sheet has no year, so use the year closest to today in which the
    anchor date falls on the weekday of its column.
    """
    votes: Counter = Counter()

    for (week, column), items in cells.items():
        for line in items[:2]:
            label = DAY_LABEL.match(line.text)

            if not label or not label["month"]:
                continue

            month = MONTHS.get(label["month"].lower())

            if not month:
                continue

            weekday = (first_weekday + column) % 7
            candidates = []

            for year in range(today.year - 3, today.year + 4):
                try:
                    anchor = date(year, month, int(label["day"]))
                except ValueError:
                    continue

                if anchor.isoweekday() % 7 == weekday:
                    candidates.append(anchor)

            if candidates:
                anchor = min(candidates, key=lambda d: abs((d - today).days))
                votes[anchor - timedelta(days=week * 7 + column)] += 1

    if not votes:
        return None

    return votes.most_common(1)[0][0]


def valid_time(text: str) -> Optional[str]:
    digits = text.upper().replace("O", "0").zfill(4)
    hour, minute = int(digits[:2]), int(digits[2:])
    return digits if (hour < 24 or digits == "2400") and minute < 60 else None


def name_distance(read: str, known: str) -> float:
    """Edit distance in which losing or swapping a thin letter costs little."""
    read = re.sub(r"[^a-z0-9]", "", read.lower())
    known = re.sub(r"[^a-z0-9]", "", known.lower())
    cost = lambda char: 0.4 if char in THIN_LETTERS else 1.0
    row = [0.0]
    for char in known:
        row.append(row[-1] + cost(char))

    for a in read:
        previous, row = row, [row[0] + cost(a)]
        for j, b in enumerate(known, start=1):
            swap = 0 if a == b else max(cost(a), cost(b))
            row.append(min(previous[j - 1] + swap,
                           previous[j] + cost(a),
                           row[j - 1] + cost(b)))

    return row[-1]


def match_staff(name: str, staff_names: tuple) -> tuple[str, str]:
    """Return (name to use, warning) using the user's list of staff names."""
    if not staff_names:
        return name, ""

    ranked = sorted((name_distance(name, known), known) for known in staff_names)
    best, known = ranked[0]

    if best > max(1.2, len(known) * 0.35):
        return name, "Name is not in your staff list."

    if len(ranked) > 1 and ranked[1][0] - best < 0.5 and best > 0:
        return known, f"Read as '{name}'; could also be '{ranked[1][1]}'."

    return known, ""


def make_shift(
    match: re.Match, line: Line, day: date, staff_names: tuple, date_note: list
) -> dict:
    name = " ".join(match["name"].split()).strip(" |.,:-")
    name, name_warning = match_staff(name, staff_names)
    tag = re.search(r"\(([^)]+)\)", match["rest"])
    start, end = valid_time(match["start"]), valid_time(match["end"])
    notes = list(date_note)

    if name_warning:
        notes.append(name_warning.rstrip("."))
    if not (start and end):
        notes.append(f'time "{match["start"]}-{match["end"]}" could not be read')
    if line.confidence < LOW_CONFIDENCE:
        notes.append("hard to read, compare with the picture")

    return {
        "day": day,
        "name": name,
        "tag": f" ({tag[1]})" if tag else "",
        "start": start or match["start"],
        "end": end or match["end"],
        "valid": bool(start and end),
        # "**" is often read as a quote mark.
        "flag": "**" if re.search(r'[*"\u201d]', match["rest"]) else "",
        "notes": notes,
    }
