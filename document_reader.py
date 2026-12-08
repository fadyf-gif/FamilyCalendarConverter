from __future__ import annotations

import calendar
import csv
import os
import re
from datetime import date
from pathlib import Path

import fitz
import pandas as pd
import pytesseract
from docx import Document
from PIL import Image, ImageOps

from app.extraction.date_parser import MONTHS, parse_date, parse_time_range
from app.resources import get_bundled_tesseract_path, get_bundled_tessdata_directory

SUPPORTED_EXTENSIONS = {'.pdf', '.docx', '.xlsx', '.xls', '.csv', '.jpg', '.jpeg', '.png'}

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


def read_document(path: Path, tesseract_path: str = '', ocr_language: str = 'eng') -> DocumentReadResult:
    configure_tesseract(tesseract_path)
    suffix = path.suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        raise ValueError(f'Unsupported file type: {suffix}')
    if suffix == '.pdf':
        return read_pdf(path, ocr_language)
    if suffix == '.docx':
        return DocumentReadResult(read_docx(path))
    if suffix in {'.xlsx', '.xls'}:
        return DocumentReadResult(read_excel(path))
    if suffix == '.csv':
        return DocumentReadResult(read_csv(path))
    return DocumentReadResult([read_image(path, ocr_language)], used_ocr=True)


def read_calendar_page(page):
    """Return event lines when a PDF page is a printed month calendar, else None."""
    try:
        words = [word[:5] for word in page.get_text('words')]
        boxes = [info['bbox'] for info in page.get_image_info()]
        return parse_calendar_grid(words, boxes, (page.rect.width, page.rect.height))
    except Exception:
        return None


def read_pdf(path: Path, ocr_language: str) -> DocumentReadResult:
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
                    text = ocr_image(image, ocr_language)
                used_ocr = True
            pages.append(text)
    return DocumentReadResult(pages, used_ocr)


def event_line(title, day, start='', end='', location='', description='', end_day=''):
    values = [title, day, start, end, location, description]
    if end_day:
        values.append(end_day)
    return ' | '.join(re.sub(r'\s+', ' ', value.replace('|', ' / ')).strip() for value in values)


def header(value):
    return ' '.join(value.casefold().strip().rstrip(':').split())


def structured_rows(rows, allow_grid=False):
    columns = None
    grid_titles = []
    role_titles = []
    roster = False
    for row in rows:
        names = [header(cell) for cell in row]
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


def group_words_into_lines(words, tolerance=4.0, split_columns=False):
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
            if split_columns and gap > max(10.0, previous[3] - previous[1], word[3] - word[1]):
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


def read_excel(path: Path) -> list[str]:
    workbook = pd.read_excel(path, sheet_name=None, header=None, dtype=str)
    pages = []
    for sheet_name, frame in workbook.items():
        rows = [['' if pd.isna(value) else str(value).strip() for value in row]
                for row in frame.itertuples(index=False, name=None)]
        lines = month_grid_lines(rows, str(sheet_name))
        if lines is None:
            lines = list(structured_rows(rows, allow_grid=True))
        pages.append('\n'.join(lines))
    return pages


def read_csv(path: Path) -> list[str]:
    with path.open('r', encoding='utf-8-sig', newline='') as handle:
        sample = handle.read(4096)
        handle.seek(0)
        try:
            delimiter = csv.Sniffer().sniff(sample, delimiters=',;\t').delimiter
        except csv.Error:
            delimiter = ','
        return [' | '.join(value.strip() for value in row)
                for row in csv.reader(handle, delimiter=delimiter) if any(value.strip() for value in row)]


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


def ocr_image(image, language):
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

    def score(text):
        normalized = normalize_photo_cards(text)
        return (sum(len(line.split('|')) == 6 and bool(parse_date(line.split('|')[1]).value)
                    for line in normalized.splitlines()),
                sum(bool(parse_date(line).value) for line in text.splitlines()), len(text))

    return normalize_photo_cards(max(variants, key=score))


def read_image(path: Path, ocr_language: str) -> str:
    with Image.open(path) as image:
        text = ocr_image(image, ocr_language)
    if not text.strip():
        raise ValueError(f'OCR could not read any text from {path.name}. Try a sharper image or larger text.')
    return text
