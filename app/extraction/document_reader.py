from __future__ import annotations

import calendar
import csv
import difflib
import os
import re
import statistics
import tempfile
import time
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

import fitz
import pandas as pd
import pytesseract
from docx import Document
from PIL import Image, ImageOps, ImageSequence

from app.extraction.date_parser import MONTHS, parse_date, parse_time_range
from app.extraction.grid_extractor import read_schedule_grid
from app.resources import get_bundled_tesseract_path, get_bundled_tessdata_directory

SUPPORTED_EXTENSIONS = {'.pdf', '.docx', '.xlsx', '.xls', '.csv', '.jpg', '.jpeg', '.png', '.tif', '.tiff'}

WEEKDAY_PREFIXES = {'mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun'}
MONTH_YEAR = re.compile(
    r'\b(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|'
    r'sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?\s+(\d{4})\b',
    re.IGNORECASE,
)
SHIFT_LINE = re.compile(
    r'^\s*(\d{1,2}(?::\d{2})?\s*[ap]\.?m\.?\s*[-\u2013\u2014]\s*\d{1,2}(?::\d{2})?\s*[ap]\.?m\.?)'
    r'\s*:\s*(.+?)\s*$',
    re.IGNORECASE,
)

EVENT_COLUMNS = ('event', 'title', 'activity', 'event name')
DETAIL_COLUMNS = {'time', 'start time', 'end time', 'location', 'venue', 'description'}
ROLE_SKIP_COLUMNS = {'date', 'start date', 'day', 'weekday'}


class DocumentReadResult:
    def __init__(self, pages: list[str], used_ocr: bool = False) -> None:
        self.pages = pages
        self.used_ocr = used_ocr


def configure_tesseract(user_path: str = '') -> bool:
    bundled = get_bundled_tesseract_path()
    executable = bundled if bundled.is_file() else Path(user_path) if user_path else None
    if executable is None or not executable.is_file():
        return False
    pytesseract.pytesseract.tesseract_cmd = str(executable)
    tessdata = get_bundled_tessdata_directory() if executable == bundled else executable.parent / 'tessdata'
    if tessdata.is_dir():
        os.environ['TESSDATA_PREFIX'] = str(tessdata)
    return True


def read_document(path: Path, tesseract_path: str = '', ocr_language: str = 'eng',
                  staff_names: tuple = ()) -> DocumentReadResult:
    configure_tesseract(tesseract_path)
    suffix = path.suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        raise ValueError(f'Unsupported file type: {suffix}')
    if suffix == '.pdf':
        return read_pdf(path, ocr_language, staff_names)
    if suffix == '.docx':
        return DocumentReadResult(read_docx(path))
    if suffix in {'.xlsx', '.xls'}:
        return DocumentReadResult(read_excel(path))
    if suffix == '.csv':
        return DocumentReadResult(read_csv(path))
    return DocumentReadResult([read_image(path, ocr_language, staff_names)], used_ocr=True)


def read_calendar_page(page):
    """Return event lines when a PDF page is a printed month calendar, else None."""
    try:
        words = [word[:5] for word in page.get_text('words')]
        boxes = [info['bbox'] for info in page.get_image_info()]
        return parse_calendar_grid(words, boxes, (page.rect.width, page.rect.height))
    except Exception:
        return None


def read_pdf(path: Path, ocr_language: str, staff_names: tuple = ()) -> DocumentReadResult:
    pages = []
    used_ocr = False
    with fitz.open(path) as document:
        for page in document:
            calendar_lines = read_calendar_page(page)
            if calendar_lines:
                pages.append('\n'.join(calendar_lines))
                continue
            text = page.get_text('text').strip()
            if not text:
                pixmap = page.get_pixmap(dpi=300, colorspace=fitz.csRGB, alpha=False)
                with Image.frombytes('RGB', (pixmap.width, pixmap.height), pixmap.samples) as image:
                    text = ocr_image(image, ocr_language, staff_names)
                used_ocr = True
            pages.append(text)
    return DocumentReadResult(pages, used_ocr)


def event_line(title, day, start='', end='', location='', description='', end_day=''):
    values = [title, day, start, end, location, description]
    if end_day:
        values.append(end_day)
    return ' | '.join(re.sub(r'\s+', ' ', value.replace('|', ' / ')).strip() for value in values)


COLUMN_ALIASES = {
    'start': 'start time', 'starts': 'start time', 'begins': 'start time', 'from': 'start time',
    'end': 'end time', 'ends': 'end time', 'finish': 'end time', 'until': 'end time',
    'place': 'location', 'where': 'location', 'address': 'location',
    'notes': 'description', 'details': 'description',
    'event title': 'event', 'what': 'event',
}


def header(value):
    return ' '.join(value.casefold().strip().rstrip(':').split())


def column_name(value):
    """Header text with common synonyms mapped to the names the reader knows."""
    name = header(value)
    return COLUMN_ALIASES.get(name, name)


def structured_rows(rows, allow_grid=False):
    columns = None
    grid_titles = []
    role_titles = []
    roster = False
    for row in rows:
        names = [column_name(cell) for cell in row]
        if 'date' in names or 'start date' in names:
            if any(name in names for name in EVENT_COLUMNS):
                columns, roster, grid_titles = names, False, []
                continue
            if not any(name in DETAIL_COLUMNS for name in names):
                columns, roster, role_titles = names, True, row[:]
                grid_titles = row[:] if allow_grid and names[0] == 'date' and len(names) > 1 else []
                continue
        if columns is not None:
            cells = dict(zip(columns, row))
            day = cells.get('date', cells.get('start date', ''))
            title = next((cells.get(key, '') for key in EVENT_COLUMNS if cells.get(key)), '')
            if title and day:
                yield event_line(title, day, cells.get('start time', cells.get('time', '')),
                                 cells.get('end time', ''), cells.get('location', cells.get('venue', '')),
                                 cells.get('description', ''))
                continue
            if day and grid_titles:
                slots = [(name, value) for name, value in zip(grid_titles[1:], row[1:]) if name and value]
                if slots and all(parse_time_range(value)[0] is not None or header(value) == 'all day' for _, value in slots):
                    for name, value in slots:
                        yield event_line(name, day, value)
                    continue
            if day and roster:
                # Roster tables: Day | Date | Holiday | On-Call | ... one all-day entry per filled column.
                day_text = re.sub(r'\s+\d{1,2}:\d{2}(?::\d{2})?$', '', day)
                if parse_date(day_text).value:
                    for index, (name, value) in enumerate(zip(columns, row)):
                        if name in ROLE_SKIP_COLUMNS or not value:
                            continue
                        if 'holiday' in name:
                            yield event_line(value, day_text, 'All day', description='Holiday')
                        else:
                            yield event_line(f'{role_titles[index]} \u2013 {value}', day_text, 'All day')
                    continue
        if any(row):
            yield ' | '.join(row)


def month_grid_lines(rows, sheet_name):
    """Read a month-grid calendar: weekday header row, one cell per day,
    each cell holding the day number followed by lines like "8 AM-4 PM: Name".
    Returns None when the sheet is not such a calendar."""
    month_year = None
    for text in [sheet_name] + [cell for row in rows for cell in row]:
        match = MONTH_YEAR.search(text or '')
        if match and MONTHS.get(match.group(1).lower().rstrip('.')):
            month_year = (int(match.group(2)), MONTHS[match.group(1).lower().rstrip('.')])
            break
    if month_year is None:
        return None

    header_index = None
    for index, row in enumerate(rows):
        names = [cell.strip().casefold()[:3] for cell in row if cell.strip()]
        if len(names) >= 5 and all(name in WEEKDAY_PREFIXES for name in names):
            header_index = index
            break
    if header_index is None:
        return None

    year, month = month_year
    lines = []
    found_day = False
    for row in rows[header_index + 1:]:
        for cell in row:
            parts = [part.strip() for part in cell.splitlines() if part.strip()]
            if not parts or not parts[0].isdigit():
                continue
            try:
                date(year, month, int(parts[0]))
            except ValueError:
                continue
            found_day = True
            day_text = f'{calendar.month_name[month]} {int(parts[0])}, {year}'
            for part in parts[1:]:
                shift = SHIFT_LINE.match(part)
                if shift:
                    time_range, person = shift.group(1), shift.group(2)
                    lines.append(event_line(f'Pharmacy Shift \u2013 {person}', day_text, time_range,
                                            description=f'{person}: {time_range}'))
                else:
                    lines.append(event_line(part, day_text, 'All day'))
    return lines if found_day else None


WEEKDAY_NAMES = ('sunday', 'monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday')
BREAK_WORDS = ('break', 'closed', 'holiday', 'vacation', 'no school')
SPECIAL_HELPER = re.compile(r'^(?:sh|sp)\s*:\s*(.+)$', re.IGNORECASE)
PICTURE_NOTE = ('REVIEW: A picture or graphic appears on this date (for example a holiday or event '
                'image). Check this entry, rename it, or delete it if it is only decoration.')
BREAK_NOTE = ('REVIEW: The dates come from the calendar cells this text covers; check whether the '
              'break starts or ends on other dates.')


def group_words_into_lines(words, tolerance=4.0, split_columns=False, gap_factor=1.0):
    groups = []
    for word in sorted(words, key=lambda item: (item[1], item[0])):
        for group in groups:
            if abs(group[0][1] - word[1]) <= tolerance:
                group.append(word)
                break
        else:
            groups.append([word])
    lines = []
    for group in groups:
        group.sort(key=lambda item: item[0])
        segments = [[group[0]]]
        for word in group[1:]:
            previous = segments[-1][-1]
            gap = word[0] - previous[2]
            if split_columns and gap > max(10.0, gap_factor * max(previous[3] - previous[1], word[3] - word[1])):
                segments.append([word])
            else:
                segments[-1].append(word)
        for segment in segments:
            lines.append({
                'top': min(item[1] for item in segment),
                'x0': segment[0][0],
                'x1': max(item[2] for item in segment),
                'text': ' '.join(item[4] for item in segment),
            })
    return sorted(lines, key=lambda item: (item['top'], item['x0']))


def parse_calendar_grid(words, image_boxes, page_size):
    """Read a printed month calendar (weekday header, one box per day) from word
    and picture positions. Returns event lines, or None if the page is not one."""
    words = [(float(w[0]), float(w[1]), float(w[2]), float(w[3]), str(w[4]).strip()) for w in words]
    words = [w for w in words if w[4]]

    header_rows = {}
    for word in words:
        name = word[4].lower().rstrip(':')
        if name in WEEKDAY_NAMES:
            header_rows.setdefault(round(word[1] / 6), {})[name] = word
    if not header_rows:
        return None
    header = max(header_rows.values(), key=len)
    if len(header) < 5:
        return None

    indexes = sorted(WEEKDAY_NAMES.index(name) for name in header)
    centers = {WEEKDAY_NAMES.index(name): (w[0] + w[2]) / 2 for name, w in header.items()}
    pitch = (centers[indexes[-1]] - centers[indexes[0]]) / (indexes[-1] - indexes[0])
    first_center = centers[indexes[0]] - indexes[0] * pitch
    header_bottom = max(w[3] for w in header.values())

    def column_of(x):
        index = int((x - (first_center - pitch / 2)) // pitch)
        return index if 0 <= index < 7 else None

    text = ' '.join(w[4] for w in words)
    match = None
    for candidate in MONTH_YEAR.finditer(text):
        if MONTHS.get(candidate.group(1).lower().rstrip('.')):
            match = candidate
            break
    if match is None:
        return None
    year, month = int(match.group(2)), MONTHS[match.group(1).lower().rstrip('.')]

    labels = []
    for word in words:
        if not word[4].isdigit() or not 1 <= int(word[4]) <= 31 or word[1] <= header_bottom:
            continue
        column = column_of(word[0])
        if column is None:
            continue
        cell_left = first_center + column * pitch - pitch / 2
        if word[0] - cell_left <= 0.3 * pitch:
            labels.append((word, column))
    if len(labels) < 7:
        return None

    clusters = []
    for label in sorted(labels, key=lambda item: item[0][1]):
        for cluster in clusters:
            if abs(cluster[0][0][1] - label[0][1]) <= 6:
                cluster.append(label)
                break
        else:
            clusters.append([label])
    solid = [c for c in clusters if len(c) >= 2]
    if not solid:
        return None
    solid_tops = sorted(c[0][0][1] for c in solid)
    gaps = sorted(b - a for a, b in zip(solid_tops, solid_tops[1:]))
    row_height = gaps[len(gaps) // 2] if gaps else 90.0
    kept = []
    for cluster in clusters:
        top = cluster[0][0][1]
        offset = (top - solid_tops[0]) / row_height
        if len(cluster) >= 2 or abs(offset - round(offset)) * row_height <= 8:
            kept.append(cluster)
    kept.sort(key=lambda c: c[0][0][1])
    row_tops = [c[0][0][1] for c in kept]

    cells = {}
    label_words = set()
    for row_index, cluster in enumerate(kept):
        for word, column in cluster:
            try:
                cells[(row_index, column)] = date(year, month, int(word[4]))
            except ValueError:
                continue
            label_words.add(word)
    if len(cells) < 7:
        return None

    def row_of(y):
        for index, top in enumerate(row_tops):
            bottom = row_tops[index + 1] - 4 if index + 1 < len(row_tops) else top + row_height * 0.9
            if top - 4 <= y < bottom:
                return index
        return None

    def day_text(day):
        return f'{calendar.month_name[day.month]} {day.day}, {day.year}'

    rows = {}
    for word in words:
        if word in label_words:
            continue
        row = row_of(word[1])
        if row is not None:
            rows.setdefault(row, []).append(word)

    found = []
    for row, row_words in rows.items():
        row_days = sorted(day for (r, _), day in cells.items() if r == row)
        cell_lines = {}
        spanning = []
        for line in group_words_into_lines(row_words, split_columns=True):
            if (line['x1'] - line['x0'] > 1.3 * pitch and len(row_days) >= 2
                    and any(word in line['text'].lower() for word in BREAK_WORDS)):
                spanning.append(line['text'])
                continue
            column = column_of(line['x0'] if line['x1'] - line['x0'] > 1.3 * pitch else (line['x0'] + line['x1']) / 2)
            if column is None or (row, column) not in cells:
                continue
            cell_lines.setdefault(column, []).append(line['text'])

        if spanning:
            found.append((row_days[0], 1, event_line(' '.join(spanning), day_text(row_days[0]), 'All day',
                                                    description=BREAK_NOTE, end_day=day_text(row_days[-1]))))

        for column, texts in cell_lines.items():
            day = cells[(row, column)]
            group = []

            def flush():
                if group:
                    found.append((day, 2, event_line(' '.join(group), day_text(day), 'All day')))
                    group.clear()

            for line_text in texts:
                helper = SPECIAL_HELPER.match(line_text.strip())
                if helper:
                    flush()
                    found.append((day, 3, event_line(f'Special Helper \u2013 {helper.group(1).strip()}', day_text(day),
                                                    'All day', description='School special helper (SH)')))
                    continue
                group.append(line_text)
                if line_text.rstrip().endswith(('!', '.', '?')):
                    flush()
            flush()

    page_area = float(page_size[0]) * float(page_size[1])
    pictures = {}
    for box in image_boxes:
        x0, y0, x1, y1 = (float(v) for v in box)
        if (x1 - x0) * (y1 - y0) >= 0.4 * page_area:
            continue
        column, row = column_of((x0 + x1) / 2), row_of((y0 + y1) / 2)
        if column is not None and (row, column) in cells:
            pictures[(row, column)] = pictures.get((row, column), 0) + 1
    for (row, column), count in pictures.items():
        day = cells[(row, column)]
        found.append((day, 4, event_line('Picture on calendar', day_text(day), 'All day', description=PICTURE_NOTE)))

    if not found:
        return None
    found.sort(key=lambda item: (item[0], item[1]))
    return [item[2] for item in found]


SHIFT_TEXT = re.compile(
    r'^(?P<name>[^\W\d_][^\d]*?)\s+(?P<start>\d{3,4})\s*[-\u2013\u2014~]\s*(?P<end>\d{3,4})'
    r'\s*(?P<flag>\*{0,3})\s*(?P<rest>.*)$')
SHIFT_ENTRY = re.compile(
    r'(?P<name>[^\W\d_][^\d]*?)\s+(?P<start>\d{3,4})\s*[-\u2013\u2014~]\s*(?P<end>\d{3,4})'
    r'\s*(?P<flag>\*{0,3})(?=\s|$)')
GLUED_MONTH = re.compile(r'^([A-Za-z]{3,9})\.?(\d{1,2})$')
REVIEW_PHOTO = 'REVIEW: Read from a photo; check the text and the date.'
REVIEW_FLAGGED = 'REVIEW: This shift is marked with ** on the schedule; check the note.'
REVIEW_INFERRED = ('REVIEW: The photo shows no month name, so the month was worked out from the weekdays '
                   'and today\'s date; check it.')
REVIEW_ABOVE = ('REVIEW: This week sits above the first weekday header in the photo, so its dates were '
                'worked out as the week before the first dated week; check them.')


def clock_text(value):
    digits = value.zfill(4)
    hours, minutes = int(digits[:2]), int(digits[2:])
    if hours == 24:
        hours = 0
    if hours > 23 or minutes > 59:
        return None
    suffix = 'AM' if hours < 12 else 'PM'
    return f'{hours % 12 or 12}:{minutes:02d} {suffix}'


def weekday_index(text):
    cleaned = re.sub(r'[^a-z]', '', text.lower())
    if len(cleaned) < 6:
        return None
    if cleaned in WEEKDAY_NAMES:
        return WEEKDAY_NAMES.index(cleaned)
    close = difflib.get_close_matches(cleaned, WEEKDAY_NAMES, n=1, cutoff=0.8)
    return WEEKDAY_NAMES.index(close[0]) if close else None


def looks_like_week_grid(text):
    found = {weekday_index(token) for token in re.findall(r'[A-Za-z]{6,}', text)}
    found.discard(None)
    return len(found) >= 3


def clean_ocr_words(words):
    """Strip cell-border noise such as '|21' and split glued labels such as 'July1'."""
    cleaned = []
    for left, top, right, bottom, text in words:
        text = re.sub(r'^[^\w*]+|[^\w*]+$', '', str(text).strip())
        if not text:
            continue
        glued = GLUED_MONTH.match(text)
        if glued and MONTHS.get(glued.group(1).lower()):
            split = left + (right - left) * len(glued.group(1)) / len(text)
            cleaned.append((left, top, split, bottom, glued.group(1)))
            cleaned.append((split, top, right, bottom, glued.group(2)))
        else:
            cleaned.append((left, top, right, bottom, text))
    return cleaned


def find_weekday_bands(words):
    """Group OCR weekday words into header bands (one per printed week) and return
    the bands sorted from the top, plus how many weekday words were seen."""
    heads = sorted(((w, weekday_index(w[4])) for w in words if weekday_index(w[4]) is not None),
                   key=lambda item: item[0][1])
    clusters = []
    for word, index in heads:
        tolerance = max(8.0, 0.6 * (word[3] - word[1]))
        for cluster in clusters:
            if abs(cluster[0][0][1] - word[1]) <= tolerance:
                cluster.append((word, index))
                break
        else:
            clusters.append([(word, index)])
    bands = [c for c in clusters if len({i for _, i in c}) >= 4]
    bands.sort(key=lambda c: c[0][0][1])
    return bands, len(heads)


def schedule_band_regions(words):
    """Top and bottom of every weekday header band found in raw OCR word boxes."""
    words = clean_ocr_words([(float(w[0]), float(w[1]), float(w[2]), float(w[3]), w[4]) for w in words])
    bands, _ = find_weekday_bands(words)
    return [(min(w[1] for w, _ in band), max(w[3] for w, _ in band)) for band in bands]


def repair_shift_records(records):
    """Use the names and shift times that repeat across the whole schedule to fix
    OCR slips such as "Camale" or "0809-1600". Every change is flagged for review."""
    if len(records) < 6:
        return
    name_counts = Counter(r['name'].lower() for r in records)
    display = {}
    for r in records:
        display.setdefault(r['name'].lower(), Counter())[r['name']] += 1
    known_names = sorted(name for name, count in name_counts.items() if count >= 3)
    pair_counts = Counter((r['start'].zfill(4), r['end'].zfill(4)) for r in records)
    known_pairs = [pair for pair, count in pair_counts.items() if count >= 3]
    for r in records:
        r['notes'] = []
        key = r['name'].lower()
        if known_names and key not in known_names:
            close = difflib.get_close_matches(key, known_names, n=1, cutoff=0.6)
            if close:
                fixed = display[close[0]].most_common(1)[0][0]
                r['notes'].append(f'name read as "{r["name"]}", changed to "{fixed}"')
                r['name'] = fixed
            else:
                r['notes'].append(f'name "{r["name"]}" was not recognised')
        pair = (r['start'].zfill(4), r['end'].zfill(4))
        if known_pairs and pair not in known_pairs:
            distances = sorted((sum(a != b for a, b in zip(''.join(pair), ''.join(other))), other) for other in known_pairs)
            if (distances[0][0] <= 1 and pair_counts[pair] <= 2
                    and (len(distances) == 1 or distances[1][0] > distances[0][0])):
                other = distances[0][1]
                r['notes'].append(f'time read as {pair[0]}-{pair[1]}, changed to {other[0]}-{other[1]}')
                r['start'], r['end'] = other
            elif any(int(value[2:]) % 15 for value in pair):
                r['notes'].append(f'unusual time {pair[0]}-{pair[1]}')


def parse_schedule_grid(words, today=None, report=None):
    """Read a spreadsheet-style schedule from OCR word boxes: repeated weekday
    header bands, a row of day numbers under each band, and one cell of text per
    day. The year (and month, if no label is visible) is worked out from the
    weekdays. Returns event lines or None. Reasons for failing go into report."""
    today = today or date.today()

    def fail(reason):
        if report is not None:
            report.append(reason)
        return None

    words = clean_ocr_words([(float(w[0]), float(w[1]), float(w[2]), float(w[3]), w[4]) for w in words])

    bands, head_count = find_weekday_bands(words)
    if not bands:
        return fail(f'no weekday header band with 4 or more days (weekday words seen: {head_count})')

    # Each repeated weekday header is its own coordinate system. A single
    # global fit drifts when the photographed sheet has uneven columns or
    # perspective distortion, silently dropping otherwise-readable shifts.
    band_columns = {}
    for band_number, band in enumerate(bands):
        centers = {}
        for word, weekday in band:
            centers.setdefault(weekday, []).append((word[0] + word[2]) / 2)
        centers = {weekday: statistics.median(xs) for weekday, xs in centers.items()}
        ordered_centers = sorted(centers.items(), key=lambda item: item[1])
        gaps = [b[1] - a[1] for a, b in zip(ordered_centers, ordered_centers[1:])
                if b[1] > a[1]]
        if len(ordered_centers) < 4 or not gaps:
            continue
        pitch = statistics.median(gaps)

        def local_column(x, centers=centers, pitch=pitch):
            weekday, center = min(centers.items(), key=lambda item: abs(item[1] - x))
            return weekday if abs(center - x) <= pitch * 0.72 else None

        band_columns[band_number] = local_column

    if not band_columns:
        return fail('weekday columns could not be measured from repeated headers')

    band_words = {id(word) for band in bands for word, _ in band}

    regions = []
    for number, band in enumerate(bands):
        band_top = min(w[1] for w, _ in band)
        band_bottom = max(w[3] for w, _ in band)
        limit = bands[number + 1][0][0][1] if number + 1 < len(bands) else max(w[3] for w in words) + 1
        regions.append((band_bottom, limit, band_bottom - band_top))

    sequence = []
    cells = {}
    region_content = {}
    for number, (top, limit, band_height) in enumerate(regions):
        inside = [w for w in words if top - 2 <= w[1] < limit - 2 and id(w) not in band_words
                  and number in band_columns and band_columns[number]((w[0] + w[2]) / 2) is not None]
        numbers = [w for w in inside if w[4].isdigit() and 1 <= int(w[4]) <= 31 and w[1] - top < 2.5 * band_height]
        if len(numbers) < 4:
            continue
        date_top = min(w[1] for w in numbers)
        number_height = statistics.median(w[3] - w[1] for w in numbers)
        date_tolerance = max(0.7 * band_height, 1.25 * number_height)
        date_row = [w for w in numbers if abs(w[1] - date_top) <= date_tolerance]
        date_row.sort(key=lambda w: w[0])
        date_bottom = max(w[3] for w in date_row)
        labels = {}
        for word in inside:
            month = MONTHS.get(re.sub(r'[^a-z]', '', word[4].lower()))
            if month and abs(word[1] - date_top) <= date_tolerance:
                following = [d for d in date_row if d[0] > word[0]]
                if following:
                    labels[id(min(following, key=lambda d: d[0]))] = month
        for word in date_row:
            column = band_columns[number]((word[0] + word[2]) / 2)
            if (number, column) in cells:
                continue
            cells[(number, column)] = len(sequence)
            sequence.append((number, column, int(word[4]), labels.get(id(word)), word))
        region_content[number] = [w for w in inside if w[1] >= date_bottom - 1
                                  and not (w[1] <= date_top + 0.7 * band_height)]

    if len(sequence) < 5:
        return fail(f'found {len(bands)} weekday band(s) but only {len(sequence)} day number(s) under them')

    segment, previous, segments = 0, None, []
    for _, _, day, label, _ in sequence:
        if previous is not None and (day < previous or label):
            segment += 1
        segments.append(segment)
        previous = day
    anchor = next(((segments[i], item[3]) for i, item in enumerate(sequence) if item[3]), None)

    def resolve(year, anchor_segment, anchor_month, position):
        offset = (anchor_month - 1) + (segments[position] - anchor_segment)
        try:
            return date(year + offset // 12, offset % 12 + 1, sequence[position][2])
        except ValueError:
            return None

    def weekdays_match(resolved):
        return all(d is not None and (d.weekday() + 1) % 7 == sequence[i][1] for i, d in enumerate(resolved))

    chosen, inferred = None, False
    years = sorted(range(today.year - 2, today.year + 3), key=lambda y: (abs(y - today.year), -y))
    if anchor is not None:
        for year in years:
            resolved = [resolve(year, anchor[0], anchor[1], i) for i in range(len(sequence))]
            if weekdays_match(resolved):
                chosen = resolved
                break
    if chosen is None:
        best = None
        for year in years:
            for month in range(1, 13):
                resolved = [resolve(year, 0, month, i) for i in range(len(sequence))]
                if weekdays_match(resolved):
                    distance = abs((resolved[0] - today).days)
                    if best is None or distance < best[0]:
                        best = (distance, resolved)
        if best is None:
            return fail('the day numbers do not line up with the weekdays for any nearby month and year')
        chosen, inferred = best[1], anchor is None
    day_of = {(item[0], item[1]): chosen[i] for i, item in enumerate(sequence)}

    def day_text(day):
        return f'{calendar.month_name[day.month]} {day.day}, {day.year}'

    # Rota mode: keep only valid staff/time assignments; discard OCR fragments.
    roster_mode = sum(
        len(list(SHIFT_ENTRY.finditer(line['text'])))
        for content in region_content.values()
        for line in group_words_into_lines(content)
    ) >= 4

    shift_records = []
    note_lines = []

    def read_cell(day, column_words, median_height, review=None, keep_notes=True):
        # OCR boxes for letters and digits on the same printed baseline often have
        # different top coordinates. Use a near-character-height tolerance (wider
        # than half a character) while keeping stacked shifts separate.
        tolerance = max(6.0, 1.2 * median_height)
        notes = []

        def flush_notes():
            if notes:
                note_lines.append((day, 2, event_line(' '.join(notes), day_text(day), 'All day',
                                                      description=review or (REVIEW_INFERRED if inferred else REVIEW_PHOTO))))
                notes.clear()

        previous_top = None
        for line in group_words_into_lines(column_words, tolerance=tolerance):
            if previous_top is not None and line['top'] - previous_top > 2.2 * median_height:
                flush_notes()
            previous_top = line['top']
            text = re.sub(r'\s+', ' ', line['text']).strip()
            valid_shifts = []
            for shift in SHIFT_ENTRY.finditer(text):
                if clock_text(shift.group('start')) and clock_text(shift.group('end')):
                    valid_shifts.append(shift)
            if valid_shifts:
                flush_notes()
                for shift in valid_shifts:
                    shift_records.append({'day': day, 'name': shift.group('name').strip(' -.'),
                                          'start': shift.group('start'), 'end': shift.group('end'),
                                          'flag': shift.group('flag'), 'review': review, 'notes': []})
            elif keep_notes:
                cleaned = re.sub(r"[^\w\s&'\-.()*/,:]", '', text).strip()
                # Retain meaningful rota annotations such as "Canada Day" or
                # "Alison back", but discard weekday labels and arbitrary OCR noise.
                note_lower = cleaned.casefold()
                meaningful_rota_note = (
                    not roster_mode
                    or any(term in note_lower for term in (
                        'canada day', 'civic holiday', 'labour day', 'victoria day',
                        'thanksgiving', 'christmas', 'good friday', 'holiday',
                        'back', 'vacation', 'sick', 'leave', 'training', 'on call',
                    ))
                )
                if meaningful_rota_note and len(re.findall(r'[A-Za-z]', cleaned)) >= 3:
                    notes.append(cleaned)
        flush_notes()

    for number, content in region_content.items():
        heights = sorted(w[3] - w[1] for w in content) or [10.0]
        median_height = heights[len(heights) // 2]
        by_column = {}
        for word in content:
            column = band_columns[number]((word[0] + word[2]) / 2)
            if (number, column) in day_of:
                by_column.setdefault(column, []).append(word)
        for column, column_words in by_column.items():
            read_cell(day_of[(number, column)], column_words, median_height)

    # A week printed above the first weekday header (cut off at the top of the photo).
    if 0 in region_content and 0 in band_columns:
        first_top = min(w[1] for w, _ in bands[0])
        above = [w for w in words if w[3] <= first_top + 1 and id(w) not in band_words
                 and band_columns[0]((w[0] + w[2]) / 2) is not None]
        previous_week = {column: day_of[(0, column)] - timedelta(days=7)
                         for column in range(7) if (0, column) in day_of}
        if above and len(previous_week) >= 5:
            heights = sorted(w[3] - w[1] for w in above)
            median_height = heights[len(heights) // 2]
            by_column = {}
            for word in above:
                by_column.setdefault(band_columns[0]((word[0] + word[2]) / 2), []).append(word)
            for column, column_words in by_column.items():
                if column in previous_week:
                    read_cell(previous_week[column], column_words, median_height, review=REVIEW_ABOVE, keep_notes=False)

    repair_shift_records(shift_records)

    found = list(note_lines)
    for r in shift_records:
        start, end = clock_text(r['start'].zfill(4)), clock_text(r['end'].zfill(4))
        if not start or not end:
            continue
        notes = list(r['notes'])
        if r['review']:
            description = r['review']
        elif inferred:
            description = REVIEW_INFERRED
        elif notes:
            description = 'REVIEW: OCR check - ' + '; '.join(notes) + '.'
        elif r['flag']:
            description = REVIEW_FLAGGED
        else:
            description = f'{r["name"]}: {start}-{end}'
        found.append((r['day'], 1, event_line(f'Pharmacy Shift \u2013 {r["name"]}', day_text(r['day']), start, end,
                                             description=description)))

    if not found:
        return fail(f'{len(sequence)} dates found, but no shift or note text under them')
    found.sort(key=lambda item: (item[0], item[1]))
    return [item[2] for item in found]


SHORT_SHIFT = re.compile(
    r'^\s*(\d{1,2})(?:[:.](\d{2}))?\s*([AaPp])\.?[Mm]?\.?\s*[-\u2013\u2014~]+\s*'
    r'(\d{1,2})(?:[:.](\d{2}))?\s*([AaPp])\.?[Mm]?\.?\s*[:;.,]?\s*(.+?)\s*$')
SHORT_SHIFT_HINT = re.compile(r'\b\d{1,2}\s*[AaPp]\s*[-\u2013\u2014~]+\s*\d{1,2}\s*[AaPp]\s*[:;]')


def short_clock(hour, minutes, marker):
    hour = int(hour)
    if not 1 <= hour <= 12:
        return None
    return f'{hour}:{int(minutes or 0):02d} {"AM" if marker in "Aa" else "PM"}'


def parse_month_grid(words, today=None, report=None):
    """Read a printed month calendar picture with a single weekday header: every day
    cell holds the day number followed by lines such as "8A-4P: Chris". The month and
    year come from the title, and the columns are found from the day numbers."""
    today = today or date.today()

    def fail(reason):
        if report is not None:
            report.append(reason)
        return None

    cleaned = []
    for word in words:
        left, top, right, bottom, text = float(word[0]), float(word[1]), float(word[2]), float(word[3]), str(word[4]).strip()
        stripped = re.sub(r'^[^\w*]+|[^\w*]+$', '', text)
        text = stripped or text
        if text:
            cleaned.append((left, top, right, bottom, text))
    words = cleaned
    if len(words) < 20:
        return fail('too few words for a month calendar')
    width = max(w[2] for w in words)
    full_text = ' '.join(w[4] for w in sorted(words, key=lambda item: (round(item[1] / 10), item[0])))

    bands = {}
    for word in words:
        if weekday_index(word[4]) is not None:
            bands.setdefault(round(word[1] / max(12.0, word[3] - word[1])), set()).add(weekday_index(word[4]))
    if sum(1 for names in bands.values() if len(names) >= 4) >= 2:
        return fail('the weekday header repeats, so this is not a single month calendar')

    month_year = None
    for match in MONTH_YEAR.finditer(full_text):
        month = MONTHS.get(match.group(1).lower().rstrip('.'))
        if month:
            month_year = (int(match.group(2)), month)
            break
    if month_year is None:
        return fail('no month and year (such as "December 2026") found in the picture')
    year, month = month_year
    days_in_month = calendar.monthrange(year, month)[1]

    heights = sorted(w[3] - w[1] for w in words)
    median_height = heights[len(heights) // 2]
    labels = [w for w in words if w[4].isdigit() and 1 <= int(w[4]) <= days_in_month and w[0] < 0.97 * width]
    if len(labels) < 7:
        return fail(f'only {len(labels)} day number(s) found')

    labels.sort(key=lambda w: w[0])
    columns = []
    for label in labels:
        for column in columns:
            if abs(label[0] - column[-1][0]) <= 0.03 * width:
                column.append(label)
                break
        else:
            columns.append([label])
    usable = []
    for column in columns:
        votes = {}
        for label in column:
            weekday = date(year, month, int(label[4])).weekday()
            votes[weekday] = votes.get(weekday, 0) + 1
        weekday, count = max(votes.items(), key=lambda item: item[1])
        if count >= 2:
            usable.append((weekday, [l for l in column if date(year, month, int(l[4])).weekday() == weekday]))
    if len(usable) < 5:
        return fail(f'day numbers line up in only {len(usable)} column(s)')
    lefts = sorted(statistics.median(l[0] for l in col) for _, col in usable)
    gaps = [b - a for a, b in zip(lefts, lefts[1:]) if b - a > 0.05 * width]
    pitch = statistics.median(gaps) if gaps else width / 7

    cells = []
    for weekday, column in usable:
        left = statistics.median(l[0] for l in column)
        ordered = sorted(column, key=lambda l: l[1])
        spacing = [b[1] - a[1] for a, b in zip(ordered, ordered[1:])]
        row_height = statistics.median(spacing) if spacing else 190.0
        for index, label in enumerate(ordered):
            bottom = ordered[index + 1][1] - 2 if index + 1 < len(ordered) else label[1] + row_height * 0.98
            cells.append((date(year, month, int(label[4])), label, left, bottom))

    prefix = 'Pharmacy Shift' if 'pharmacy' in full_text.lower() else 'Shift'
    used = {id(cell[1]) for cell in cells}

    def day_text(day):
        return f'{calendar.month_name[day.month]} {day.day}, {day.year}'

    found = []
    for day, label, left, bottom in cells:
        content = [w for w in words if id(w) not in used and left - 0.1 * pitch <= w[0] < left + 0.9 * pitch
                   and label[3] - 3 <= w[1] < bottom]
        notes = []
        for line in group_words_into_lines(content, tolerance=max(4.0, 0.5 * median_height)):
            text = re.sub(r'\s+', ' ', line['text']).strip()
            shift = SHORT_SHIFT.match(text)
            start = short_clock(shift.group(1), shift.group(2), shift.group(3)) if shift else None
            end = short_clock(shift.group(4), shift.group(5), shift.group(6)) if shift else None
            if shift and start and end:
                name = shift.group(7).strip(' -.')
                found.append((day, 1, event_line(f'{prefix} \u2013 {name}', day_text(day), start, end,
                                                description=f'{name}: {start}-{end}')))
            elif len(re.findall(r'[A-Za-z]', text)) >= 3:
                notes.append(re.sub(r"[^\w\s&'\-.()*/,:]", '', text).strip())
        if notes:
            found.append((day, 2, event_line(' '.join(notes), day_text(day), 'All day', description=REVIEW_PHOTO)))

    if not found:
        return fail(f'{len(cells)} day cells found, but no shift lines such as "8A-4P: Chris"')
    found.sort(key=lambda item: (item[0], item[1]))
    return [item[2] for item in found]


AGENDA_TIME = re.compile(r'(\d{1,2})\s*[:.;]\s*(\d{2})\s*[-\u2013\u2014~=]+\s*(\d{1,2})\s*[:.;]\s*(\d{2})')
AGENDA_RANGE = re.compile(r'(\w+)\s+(\d{1,2})\s*[-\u2013\u2014]\s*(?:(\w+)\s+)?(\d{1,2}),?\s+(\d{4})')
UPCOMING_LINE = re.compile(r'^([A-Za-z]{3,9})\.?\s+(\d{1,2})\s+(.+)$')


def clock_from_parts(hours, minutes):
    hours, minutes = int(hours), int(minutes)
    if hours == 24:
        hours = 0
    if hours > 23 or minutes > 59:
        return None
    return f'{hours % 12 or 12}:{minutes:02d} {"AM" if hours < 12 else "PM"}'


def parse_agenda_rows(words, today=None, report=None):
    """Read a one-week family agenda picture: a left label for each day ("Mon / Dec 8"),
    timed lines such as "8:30 - 17:00 Work" next to it, and an "Upcoming Events" list
    of dated lines below. Check-list items without a time are not imported."""
    today = today or date.today()

    def fail(reason):
        if report is not None:
            report.append(reason)
        return None

    words = [(float(w[0]), float(w[1]), float(w[2]), float(w[3]), str(w[4]).strip()) for w in words]
    words = [w for w in words if w[4]]
    if not words:
        return fail('no words')
    width = max(w[2] for w in words)
    full_text = ' '.join(w[4] for w in sorted(words, key=lambda item: (round(item[1] / 10), item[0])))

    year = today.year
    header_match = AGENDA_RANGE.search(full_text)
    if header_match:
        year = int(header_match.group(5))
    else:
        any_year = re.search(r'\b(20\d{2})\b', full_text)
        if any_year:
            year = int(any_year.group(1))

    upcoming_top = None
    for word in words:
        if re.sub(r'[^a-z]', '', word[4].lower()) == 'upcoming' or (
                len(word[4]) >= 7 and difflib.SequenceMatcher(None, word[4].lower(), 'upcoming').ratio() >= 0.8):
            upcoming_top = word[1] if upcoming_top is None else min(upcoming_top, word[1])
    limit = upcoming_top if upcoming_top is not None else max(w[3] for w in words) + 1

    anchors = []
    for word in words:
        month = MONTHS.get(word[4].lower().rstrip('.'))
        if not month or word[0] > 0.3 * width or word[1] >= limit:
            continue
        neighbours = [w for w in words if w[0] > word[0] and abs(w[1] - word[1]) <= 0.6 * (word[3] - word[1])
                      and w[0] - word[2] < 2.5 * (word[3] - word[1]) and w[4].isdigit() and 1 <= int(w[4]) <= 31]
        if not neighbours:
            continue
        number = min(neighbours, key=lambda w: w[0])
        try:
            anchors.append(((word[1] + word[3]) / 2, date(year, month, int(number[4]))))
        except ValueError:
            continue
    anchors.sort()
    if len(anchors) < 3:
        return fail(f'only {len(anchors)} day label(s) such as "Dec 8" found in the left column')

    boundaries = [(anchors[i][0] + anchors[i + 1][0]) / 2 for i in range(len(anchors) - 1)]
    first_top = anchors[0][0] - (boundaries[0] - anchors[0][0])
    boundaries = [first_top] + boundaries + [limit]

    def day_for(y):
        for index, (_, day) in enumerate(anchors):
            if boundaries[index] <= y < boundaries[index + 1]:
                return day
        return None

    def day_text(day):
        return f'{calendar.month_name[day.month]} {day.day}, {day.year}'

    found = []
    for line in group_words_into_lines(words, tolerance=max(4.0, 0.5 * sorted(w[3] - w[1] for w in words)[len(words) // 2]),
                                       split_columns=True, gap_factor=2.5):
        center = line['top'] + 0.5 * sorted(w[3] - w[1] for w in words)[len(words) // 2]
        if line['top'] >= limit:
            break
        match = AGENDA_TIME.search(line['text'])
        if not match:
            continue
        day = day_for(center)
        start, end = clock_from_parts(match.group(1), match.group(2)), clock_from_parts(match.group(3), match.group(4))
        title = re.sub(r"[^\w\s&'\-\u2013.()/,:+]", '', line['text'][match.end():]).strip(' -\u2013.')
        if day is None or not start or not end or len(re.findall(r'[A-Za-z]', title)) < 2:
            continue
        found.append((day, 1, event_line(title, day_text(day), start, end)))

    if upcoming_top is not None:
        for line in group_words_into_lines([w for w in words if w[1] > upcoming_top and w[0] < 0.36 * width],
                                           tolerance=max(4.0, 0.5 * sorted(w[3] - w[1] for w in words)[len(words) // 2]),
                                           split_columns=True, gap_factor=2.5):
            match = UPCOMING_LINE.match(line['text'])
            month = MONTHS.get(match.group(1).lower()) if match else None
            if not match or not month:
                continue
            try:
                day = date(year, month, int(match.group(2)))
            except ValueError:
                continue
            title = re.sub(r"[^\w\s&'\-\u2013.()/,:+]", '', match.group(3)).strip(' -\u2013.')
            if len(re.findall(r'[A-Za-z]', title)) >= 3:
                found.append((day, 2, event_line(title, day_text(day), 'All day')))

    if not found:
        return fail('day labels found, but no timed lines such as "8:30 - 17:00 Work"')
    found.sort(key=lambda item: (item[0], item[1]))
    return [item[2] for item in found]


def read_docx(path: Path) -> list[str]:
    document = Document(path)
    chunks = []
    paragraphs = iter(document.paragraphs)
    tables = iter(document.tables)
    for element in document.element.body:
        tag = element.tag.rsplit('}', 1)[-1]
        if tag == 'p':
            text = next(paragraphs).text.strip()
            if text:
                chunks.append(text)
        elif tag == 'tbl':
            rows = ([cell.text.strip() for cell in row.cells] for row in next(tables).rows)
            chunks.extend(structured_rows(rows))
    return ['\n'.join(chunks)] if chunks else []


def table_page(rows, name=''):
    """One page of text from spreadsheet-style rows (Excel sheet or CSV).

    Shared by the desktop and the phone so both read tables the same way:
    a month-grid calendar first, otherwise rows matched to their column headers.
    """
    lines = month_grid_lines(rows, str(name))
    if lines is None:
        lines = list(structured_rows(rows, allow_grid=True))
    return '\n'.join(lines)


def read_excel(path: Path) -> list[str]:
    workbook = pd.read_excel(path, sheet_name=None, header=None, dtype=str)
    pages = []
    for sheet_name, frame in workbook.items():
        rows = [['' if pd.isna(value) else str(value).strip() for value in row]
                for row in frame.itertuples(index=False, name=None)]
        pages.append(table_page(rows, sheet_name))
    return pages


def read_csv(path: Path) -> list[str]:
    with path.open('r', encoding='utf-8-sig', newline='') as handle:
        sample = handle.read(4096)
        handle.seek(0)
        try:
            delimiter = csv.Sniffer().sniff(sample, delimiters=',;\t').delimiter
        except csv.Error:
            delimiter = ','
        rows = [[value.strip() for value in row]
                for row in csv.reader(handle, delimiter=delimiter) if any(value.strip() for value in row)]
    # Same column matching as Excel, so Location/Notes columns are kept.
    return [table_page(rows, path.stem)]


def normalize_photo_cards(text):
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    result = []
    used = set()
    for index, line in enumerate(lines):
        parts = re.split(r'\s*[|¦]\s*', line, maxsplit=1)
        if len(parts) != 2 or not parse_date(parts[0]).value or index == 0:
            continue
        if not (parse_time_range(parts[1])[0] or header(parts[1]) == 'all day'):
            continue
        title = lines[index - 1]
        if '|' in title or parse_date(title).value or title.casefold().startswith(('test calendar', 'family weekly agenda')):
            continue
        location = description = ''
        if index + 1 < len(lines):
            details = re.split(r'\s*[|¦]\s*', lines[index + 1], maxsplit=1)
            if len(details) == 2 and not parse_date(details[0]).value:
                location, description = details
                used.add(index + 1)
        result.append((index, event_line(title, parts[0], parts[1], location=location, description=description)))
        used.update((index - 1, index))
    if not result:
        return text
    records = dict(result)
    return '\n'.join(records[index] if index in records else line
                     for index, line in enumerate(lines) if index in records or index not in used)


def write_ocr_debug(lines):
    try:
        path = Path(tempfile.gettempdir()) / 'FamilyCalendarConverter_ocr_debug.txt'
        path.write_text('\n'.join(lines), encoding='utf-8')
    except Exception:
        pass


def ocr_word_boxes(picture, language, mode):
    data = pytesseract.image_to_data(picture, lang=language, config=f'--psm {mode}',
                                     output_type=pytesseract.Output.DICT, timeout=90)
    words = []
    for index, text in enumerate(data['text']):
        try:
            confident = float(data['conf'][index]) >= 0
        except (TypeError, ValueError):
            confident = False
        if confident and str(text).strip():
            left, top = data['left'][index], data['top'][index]
            words.append((left, top, left + data['width'][index], top + data['height'][index], str(text)))
    return words


def parse_horizontal_weekly_agenda(words, picture, today=None):
    """Read a seven-column weekly agenda with days across the top and hours down
    the left. Colored appointment cards provide vertical boundaries; OCR supplies
    the card text. Returns event lines or None when the layout cannot be resolved."""
    today = today or date.today()
    words = [(float(w[0]), float(w[1]), float(w[2]), float(w[3]), str(w[4]).strip())
             for w in words if str(w[4]).strip()]
    if len(words) < 12:
        return None

    weekday_abbr = {
        'mon': 0, 'monday': 0, 'tue': 1, 'tues': 1, 'tuesday': 1,
        'wed': 2, 'wednesday': 2, 'thu': 3, 'thur': 3, 'thurs': 3,
        'thursday': 3, 'fri': 4, 'friday': 4, 'sat': 5, 'saturday': 5,
        'sun': 6, 'sunday': 6,
    }
    header_words = []
    for word in words:
        if word[1] > picture.height * 0.24:
            continue
        token = re.sub(r'[^a-z]', '', word[4].lower())
        if token in weekday_abbr:
            header_words.append((word, weekday_abbr[token]))
    by_day = {}
    for word, index in header_words:
        by_day.setdefault(index, []).append(word)
    if len(by_day) < 5:
        return None

    centers = {}
    for index, items in by_day.items():
        centers[index] = statistics.median((w[0] + w[2]) / 2 for w in items)
    ordered = sorted(centers.items(), key=lambda item: item[1])
    if len(ordered) < 5:
        return None
    x_centers = [x for _, x in ordered]
    gaps = [b - a for a, b in zip(x_centers, x_centers[1:])]
    pitch = statistics.median(gaps)
    if pitch <= 20:
        return None
    boundaries = [x_centers[0] - pitch / 2]
    boundaries.extend((a + b) / 2 for a, b in zip(x_centers, x_centers[1:]))
    boundaries.append(x_centers[-1] + pitch / 2)

    full_text = ' '.join(w[4] for w in sorted(words, key=lambda w: (round(w[1] / 12), w[0])))
    range_match = AGENDA_RANGE.search(full_text)
    if range_match:
        month = MONTHS.get(range_match.group(1).lower())
        year = int(range_match.group(5))
        first_day = date(year, month, int(range_match.group(2))) if month else None
    else:
        first_day = None
    if first_day is None:
        # Fall back to the month/day printed beside the first weekday header.
        first_header = min((w for w, _ in header_words), key=lambda w: w[0])
        nearby = [w for w in words if abs(w[1] - first_header[1]) < max(18, first_header[3] - first_header[1])
                  and w[0] > first_header[2] and w[0] - first_header[2] < pitch * 0.7]
        month_word = next((w for w in nearby if MONTHS.get(w[4].lower().rstrip('.,'))), None)
        day_word = next((w for w in nearby if w[4].isdigit() and 1 <= int(w[4]) <= 31), None)
        if month_word and day_word:
            first_day = date(today.year, MONTHS[month_word[4].lower().rstrip('.,')], int(day_word[4]))
    if first_day is None:
        return None

    # The day headings should form one consecutive week, left to right.
    ordered_days = [index for index, _ in ordered]
    if any((first_day.weekday() + i) % 7 != index for i, index in enumerate(ordered_days)):
        return None

    # Read the hourly labels in the narrow column to the left of the first day.
    axis_right = boundaries[0]
    axis_words = [w for w in words if w[2] < axis_right and w[1] > picture.height * 0.12
                  and w[1] < picture.height * 0.85]
    axis_lines = group_words_into_lines(axis_words, tolerance=12)
    hour_points = []
    for line in axis_lines:
        match = re.search(r'\b(1[0-2]|[1-9])\s*[:.]?\s*([AaPp])\s*[Mm]?\b', line['text'])
        if not match:
            continue
        hour = int(match.group(1)) % 12 + (12 if match.group(2).lower() == 'p' else 0)
        hour_points.append((line['top'] + 8, hour * 60))
    hour_points.sort()
    if len(hour_points) < 3:
        return None

    def minutes_at(y):
        if y <= hour_points[0][0]:
            a, b = hour_points[0], hour_points[1]
        elif y >= hour_points[-1][0]:
            a, b = hour_points[-2], hour_points[-1]
        else:
            for a, b in zip(hour_points, hour_points[1:]):
                if a[0] <= y <= b[0]:
                    break
        if b[0] == a[0]:
            return None
        return round(a[1] + (y - a[0]) * (b[1] - a[1]) / (b[0] - a[0]))

    # Find pastel appointment-card bands. Text and grid lines are excluded by
    # requiring a substantial run of bright, chromatic pixels across a column.
    rgb = picture.convert('RGB')
    pixels = rgb.load()
    card_regions = []
    for col in range(len(ordered)):
        left = max(0, int(boundaries[col] + 2))
        right = min(rgb.width, int(boundaries[col + 1] - 2))
        if right - left < 30:
            continue
        row_hits = []
        for y in range(int(picture.height * 0.18), int(picture.height * 0.78)):
            hits = 0
            for x in range(left, right, 3):
                r, g, b = pixels[x, y]
                if min(r, g, b) > 150 and max(r, g, b) - min(r, g, b) > 16:
                    hits += 1
            if hits >= max(5, int((right - left) / 3 * 0.30)):
                row_hits.append(y)
        runs = []
        for y in row_hits:
            if runs and y - runs[-1][-1] <= 3:
                runs[-1].append(y)
            else:
                runs.append([y])
        for run in runs:
            top, bottom = run[0], run[-1]
            if bottom - top >= 14:
                card_regions.append((col, top, bottom))

    if not card_regions:
        return None

    found = []
    for col, top, bottom in card_regions:
        x_left, x_right = boundaries[col], boundaries[col + 1]
        card_words = [w for w in words if x_left <= (w[0] + w[2]) / 2 < x_right
                      and top - 2 <= (w[1] + w[3]) / 2 <= bottom + 2
                      and re.search(r'[A-Za-z]', w[4])]
        if not card_words:
            continue
        lines = group_words_into_lines(card_words, tolerance=12)
        texts = [re.sub(r'\s+', ' ', line['text']).strip() for line in lines]
        texts = [t for t in texts if len(re.findall(r'[A-Za-z]', t)) >= 2]
        if not texts:
            continue
        location = ''
        if len(texts) > 1 and texts[-1].startswith('(') and texts[-1].endswith(')'):
            location = texts.pop()[1:-1].strip()
        title = ' '.join(texts)
        title = re.sub(r'^[^A-Za-z]+', '', title).strip()
        if len(re.findall(r'[A-Za-z]', title)) < 3:
            continue

        # Card edges sit just inside the corresponding hour grid lines. A small
        # inset aligns the inferred time with the grid rather than the text baseline.
        start_minutes = minutes_at(top + 10)
        end_minutes = minutes_at(bottom + 10)
        if start_minutes is None or end_minutes is None:
            continue
        start_minutes = max(0, min(1439, round(start_minutes / 5) * 5))
        end_minutes = max(0, min(1440, round(end_minutes / 5) * 5))
        if end_minutes <= start_minutes:
            continue
        start = f'{(start_minutes // 60) % 12 or 12}:{start_minutes % 60:02d} {"AM" if start_minutes < 720 else "PM"}'
        end = f'{(end_minutes // 60) % 12 or 12}:{end_minutes % 60:02d} {"AM" if end_minutes < 720 else "PM"}'
        day = first_day + timedelta(days=ordered_days[col] - first_day.weekday())
        day_text = f'{calendar.month_name[day.month]} {day.day}, {day.year}'
        found.append((day, top, event_line(title, day_text, start, end, location=location,
                                           description='REVIEW: Date and time inferred from the visual weekly grid; verify against the original.')))
    if not found:
        return None
    found.sort(key=lambda item: (item[0], item[1]))
    return [item[2] for item in found]


def ocr_agenda_rows(gray, language):
    """Try to read a weekly family agenda picture from OCR word positions."""
    started = time.monotonic()
    debug = ['Photo agenda reading log (FamilyCalendarConverter)', f'image size: {gray.size[0]}x{gray.size[1]}']
    sample = ''
    best = None
    black_on_white = gray.point(lambda value: 255 if value > 140 else 0)
    for name, picture in (('grayscale', gray), ('black-on-white', black_on_white)):
        for mode in (11, 6):
            if time.monotonic() - started > 240:
                debug.append('stopped: time limit reached')
                break
            label = f'{name} psm {mode}'
            try:
                words = ocr_word_boxes(picture, language, mode)
            except Exception as error:
                debug.append(f'{label}: OCR failed ({error})')
                continue
            report = []
            lines = parse_agenda_rows(words, report=report)
            sample = ' '.join(item[4] for item in words[:120])
            debug.append(f'{label}: {len(words)} words; ' +
                         (f'{len(lines)} entries' if lines else 'no entries - ' + '; '.join(report)))
            if lines and (best is None or len(lines) > len(best)):
                best = lines
            if best and len(best) >= 10:
                write_ocr_debug(debug + ['', 'First words of the last attempt:', sample])
                return best
    write_ocr_debug(debug + ['', 'First words of the last attempt:', sample])
    return best


def ocr_schedule_strips(gray, language, tops, mode, binary, text_height):
    """OCR a photographed schedule one printed week at a time, enlarged so the small
    cell text is readable, and return the word boxes in the coordinates of the whole picture."""
    width, height = gray.size
    factor = min(4.0, max(1.0, 36.0 / max(text_height, 6.0)))
    cuts = [0] + [max(0, int(top) - 6) for top in tops] + [height]
    words = []
    for index in range(len(cuts) - 1):
        top, bottom = cuts[index], cuts[index + 1]
        if bottom - top < 12:
            continue
        strip = gray.crop((0, top, width, bottom))
        if factor > 1.05:
            strip = strip.resize((round(width * factor), round((bottom - top) * factor)), Image.Resampling.LANCZOS)
        if binary:
            strip = strip.point(lambda value: 255 if value > 140 else 0)
        for left, y, right, lower, text in ocr_word_boxes(strip, language, mode):
            words.append((left / factor, top + y / factor, right / factor, top + lower / factor, text))
    return words


def ocr_schedule_grid(gray, language):
    """Try to read a photographed schedule (week grid or month calendar) from OCR word
    positions. A short log of what happened is written to the temp folder."""
    started = time.monotonic()
    debug = ['Photo schedule reading log (FamilyCalendarConverter)', f'image size: {gray.size[0]}x{gray.size[1]}']
    state = {'best': None, 'best_score': (-1, -1), 'sample': '', 'strips': False}

    def consider(label, words, lines, report):
        debug.append(f'{label}: {len(words)} words; ' +
                     (f'{len(lines)} entries' if lines else 'no entries - ' + '; '.join(report)))
        state['sample'] = ' '.join(item[4] for item in words[:120])
        # Compare every candidate and rank by timed shifts, not by notes or total
        # line count: low-resolution passes can agree on the same incomplete set.
        timed_count = sum(
            1 for line in (lines or [])
            if len(line.split(' | ')) >= 4 and parse_time_range(line.split(' | ')[2])[0] is not None
        )
        score = (timed_count, len(lines or []))
        if lines and score > state['best_score']:
            state['best'], state['best_score'] = lines, score
        return state['best_score'][0] >= 150

    def finish():
        score = state['best_score']
        debug.append(f'best candidate: {max(score[0], 0)} timed shifts; {max(score[1], 0)} total entries')
        write_ocr_debug(debug + ['', 'First words of the last attempt:', state['sample']])
        return state['best']

    for scale in (1.0, 1.6):
        base = gray if scale == 1.0 else gray.resize(
            tuple(round(size * scale) for size in gray.size), Image.Resampling.LANCZOS)
        black_on_white = base.point(lambda value: 255 if value > 120 else 0)
        for name, picture in (('black-on-white', black_on_white), ('grayscale', base)):
            for mode in (11, 6):
                if time.monotonic() - started > 420:
                    debug.append('stopped: time limit reached')
                    return finish()
                label = f'scale {scale} {name} psm {mode}'
                try:
                    words = ocr_word_boxes(picture, language, mode)
                except Exception as error:
                    debug.append(f'{label}: OCR failed ({error})')
                    continue

                # Several printed weeks: read each week on its own, enlarged. This finds
                # far more of the small cell text than one pass over the whole picture.
                if scale == 1.0 and not state['strips']:
                    tops = [top for top, _ in schedule_band_regions(words)]
                    if len(tops) >= 2:
                        state['strips'] = True
                        text_height = statistics.median([w[3] - w[1] for w in words]) if words else 12.0
                        for strip_label, strip_mode, strip_binary in (
                                ('weekly strips psm 6', 6, False), ('weekly strips psm 11', 11, False),
                                ('weekly strips psm 6 black-on-white', 6, True)):
                            try:
                                strip_words = ocr_schedule_strips(gray, language, tops, strip_mode, strip_binary, text_height)
                            except Exception as error:
                                debug.append(f'{strip_label}: OCR failed ({error})')
                                continue
                            strip_report = []
                            strip_lines = parse_schedule_grid(strip_words, report=strip_report)
                            if consider(strip_label, strip_words, strip_lines, strip_report):
                                return finish()

                report = []
                lines = parse_month_grid(words, report=report) or parse_schedule_grid(words, report=report)
                if consider(label, words, lines, report):
                    return finish()
    return finish()


def flag_rare_times(records):
    """Flag a rare time one digit from a very common one, e.g. 0500 for 0800."""
    counts = Counter((r['start'], r['end']) for r in records)
    for record in records:
        mine = (record['start'], record['end'])
        for other, count in counts.items():
            differs = sum(a != b for a, b in zip(''.join(mine), ''.join(other)))
            if differs == 1 and count >= 10 and count >= 8 * counts[mine]:
                record['notes'] = record['notes'] + [f'rare time, check it is not {other[0]}-{other[1]}']
                break


def read_cell_grid(image, staff_names=()):
    """Staff schedule with ruled day columns: read one cell line at a time.
    Returns event lines, or None for every other kind of picture."""
    grid = read_schedule_grid(image, staff_names)
    if grid is None:
        return None
    shifts, notes = grid

    # Repeated names repair one-off OCR slips (not needed with a staff list).
    # Times are never rewritten: a rare time such as 0800-1630 is often real.
    valid = [record for record in shifts if record['valid']]
    if not staff_names:
        before = [(record['start'], record['end'], record['notes']) for record in valid]
        repair_shift_records(valid)
        for record, (start, end, reasons) in zip(valid, before):
            record['start'], record['end'] = start, end
            record['notes'] = reasons + [n for n in record['notes'] if n.startswith('name ')]
    flag_rare_times(valid)

    def day_text(day):
        return f'{calendar.month_name[day.month]} {day.day}, {day.year}'

    found = []
    for note in notes:
        description = 'REVIEW: ' + '; '.join(note['notes']) + '.' if note['notes'] else note['text']
        found.append((note['day'], 2, event_line(note['text'], day_text(note['day']), 'All day',
                                                 description=description)))
    for record in shifts:
        title = f'Pharmacy Shift \u2013 {record["name"]}{record["tag"]}'
        reasons = list(record['notes'])
        if record['flag']:
            reasons.append('marked with ** on the schedule')
        start = clock_text(record['start']) if record['valid'] else ''
        end = clock_text(record['end']) if record['valid'] else ''
        description = ('REVIEW: ' + '; '.join(reasons) + '.' if reasons
                       else f'{record["name"]}: {start}-{end}')
        found.append((record['day'], 1, event_line(title, day_text(record['day']), start or 'All day', end,
                                                   description=description)))
    found.sort(key=lambda item: (item[0], item[1]))
    return [item[2] for item in found]


def skew_angle(image, limit=6.0):
    """Angle in degrees that makes the text lines of a photo horizontal.

    Text rows produce sharp peaks in the row-by-row count of dark pixels; that
    profile is sharpest when the page is straight, so the best of a sweep of
    small rotations is the correction. 0 when the photo is already straight.
    """
    import numpy as np

    small = ImageOps.grayscale(image)
    small.thumbnail((1000, 1000))
    pixels = np.asarray(small, dtype=np.uint8)
    threshold = min(int(pixels.mean()) - 30, 160)
    ink = Image.fromarray(((pixels < threshold) * 255).astype(np.uint8))
    if np.asarray(ink).mean() < 0.5:  # (almost) blank page
        return 0.0

    def sharpness(angle):
        rows = np.asarray(ink.rotate(angle, resample=Image.Resampling.NEAREST, fillcolor=0),
                          dtype=np.float32).sum(axis=1)
        return float(np.square(np.diff(rows)).sum())

    best = max(np.arange(-limit, limit + 0.001, 0.25), key=sharpness)
    best = max(np.arange(best - 0.25, best + 0.251, 0.05), key=sharpness)
    return float(round(best, 2)) if abs(best) >= 0.3 else 0.0


def straighten(image):
    """Rotate a tilted photo so its rows and columns line up with the axes."""
    image = ImageOps.exif_transpose(image)
    try:
        angle = skew_angle(image)
    except Exception:  # never let straightening stop the read
        return image
    if not angle:
        return image
    return image.convert('RGB').rotate(angle, resample=Image.Resampling.BICUBIC,
                                       expand=True, fillcolor='white')


def ocr_image(image, language, staff_names=()):
    image = straighten(image)
    grid_lines = read_cell_grid(image, staff_names)
    if grid_lines:
        return '\n'.join(grid_lines)

    gray = ImageOps.autocontrast(ImageOps.grayscale(ImageOps.exif_transpose(image)))
    factor = min(3.0, max(1.0, 3600 / max(gray.size)))
    if factor > 1:
        gray = gray.resize(tuple(round(size * factor) for size in gray.size), Image.Resampling.LANCZOS)
    variants = []
    for mode in (6, 11):
        try:
            text = pytesseract.image_to_string(gray, lang=language, config=f'--psm {mode}', timeout=60).strip()
        except pytesseract.TesseractNotFoundError as error:
            raise ValueError('Tesseract OCR was not found. Keep the complete application folder together.') from error
        variants.append(text)

    # Portrait rota screenshots often have small OCR text and repeated weekday bands.
    # Force the positional schedule reader for portrait images instead of relying only
    # on a successful first-pass text classification.
    roster_candidate = (
        gray.width / max(1, gray.height) < 0.80
        and max(sum(1 for _ in SHIFT_ENTRY.finditer(text)) for text in variants) >= 4
    )
    if (any(looks_like_week_grid(text) or len(SHORT_SHIFT_HINT.findall(text)) >= 6 for text in variants)
            or (gray.width / max(1, gray.height) < 0.80 and max(map(len, variants)) > 300)):
        grid_lines = ocr_schedule_grid(gray, language)
        if grid_lines:
            return '\n'.join(grid_lines)
        # Never send a recognizable staff rota to the generic photo-card parser.
        if roster_candidate:
            raise ValueError(
                'This looks like a staff rota, but its date grid could not be read reliably. '
                'No events were imported to avoid creating incorrect shifts. Try a sharper, '
                'straight-on photo that includes the full calendar.'
            )

    # A horizontal weekly planner uses seven day columns and a vertical hourly axis.
    # Preserve color card geometry while running OCR at the same scaled dimensions.
    if gray.width / max(1, gray.height) > 1.10:
        try:
            rgb = ImageOps.exif_transpose(image).convert('RGB')
            if rgb.size != gray.size:
                rgb = rgb.resize(gray.size, Image.Resampling.LANCZOS)
            # Retry both OCR segmentation modes; PSM 6 often recovers day headings
            # that PSM 11 fragments in dense weekly planner images.
            visual_candidates = []
            for mode in (11, 6):
                visual_words = ocr_word_boxes(gray, language, mode)
                visual_lines = parse_horizontal_weekly_agenda(visual_words, rgb)
                if visual_lines:
                    visual_candidates.append(visual_lines)
            if visual_candidates:
                return '\n'.join(max(visual_candidates, key=len))
        except Exception:
            pass

    # A weekly agenda picture has timed lines such as "8:30 - 17:00 Work" under day labels.
    if any(len(AGENDA_TIME.findall(text)) >= 3 for text in variants):
        agenda_lines = ocr_agenda_rows(gray, language)
        if agenda_lines:
            return '\n'.join(agenda_lines)

    def score(text):
        normalized = normalize_photo_cards(text)
        return (sum(len(line.split('|')) == 6 and bool(parse_date(line.split('|')[1]).value)
                    for line in normalized.splitlines()),
                sum(bool(parse_date(line).value) for line in text.splitlines()), len(text))

    return normalize_photo_cards(max(variants, key=score))


def read_image(path: Path, ocr_language: str, staff_names: tuple = ()) -> str:
    with Image.open(path) as image:
        # A TIFF may hold several pages.
        text = '\n'.join(ocr_image(frame.convert('RGB') if image.format == 'TIFF' else frame,
                                   ocr_language, staff_names)
                         for frame in ImageSequence.Iterator(image))
    if not text.strip():
        raise ValueError(f'OCR could not read any text from {path.name}. Try a sharper image or larger text.')
    return text
