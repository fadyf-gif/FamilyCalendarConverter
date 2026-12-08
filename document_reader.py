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


def read_pdf(path: Path, ocr_language: str) -> DocumentReadResult:
    pages = []
    used_ocr = False
    with fitz.open(path) as document:
        for page in document:
            text = page.get_text('text').strip()
            if not text:
                pixmap = page.get_pixmap(dpi=300, colorspace=fitz.csRGB, alpha=False)
                with Image.frombytes('RGB', (pixmap.width, pixmap.height), pixmap.samples) as image:
                    text = ocr_image(image, ocr_language)
                used_ocr = True
            pages.append(text)
    return DocumentReadResult(pages, used_ocr)


def event_line(title, day, start='', end='', location='', description=''):
    return ' | '.join(re.sub(r'\s+', ' ', value.replace('|', ' / ')).strip()
                      for value in (title, day, start, end, location, description))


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
