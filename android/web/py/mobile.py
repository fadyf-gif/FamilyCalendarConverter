"""Run the desktop app's own readers on the phone.

Only the libraries that do not exist here (PyMuPDF, pandas, python-docx, Pillow,
Tesseract bindings) are replaced; the parsing code is the desktop's, unchanged.
"""
import csv
import io
import re
import sys
import types
import zipfile
from xml.etree import ElementTree


def _stub(name, **values):
    module = types.ModuleType(name)
    module.__dict__.update(values)
    sys.modules[name] = module


_stub('fitz')
_stub('pandas')
_stub('pytesseract')
_stub('docx', Document=None)
_stub('PIL', Image=None, ImageOps=None, ImageSequence=None)
_stub('app.resources', get_bundled_tesseract_path=None, get_bundled_tessdata_directory=None)
_stub('app.extraction.grid_extractor', read_schedule_grid=None)

from app.extraction import document_reader as D  # noqa: E402
from app.extraction.event_extractor import extract_events  # noqa: E402


def events(pages, name):
    found = []
    for event in extract_events(pages, name, 'auto'):
        if not event.start_date:
            continue
        timed = bool(event.start_time) and not event.all_day
        notes = list(event.warnings)
        if event.description.startswith('REVIEW'):
            notes.insert(0, re.sub(r'^REVIEW:\s*', '', event.description))
        elif event.needs_review and not notes:
            notes.append('compare with the original file')
        found.append({
            'title': event.title,
            'date': event.start_date.isoformat(),
            'endDate': (event.end_date or event.start_date).isoformat(),
            'start': event.start_time.strftime('%H:%M') if timed else '',
            'end': (event.end_time or event.start_time).strftime('%H:%M') if timed else '',
            'location': event.location,
            'description': '' if event.description.startswith('REVIEW') else event.description,
            'rrule': event.recurrence_rule,
            'note': '; '.join(notes),
            'confidence': event.confidence,
        })
    return found


# ---- spreadsheets (rows arrive from the page)
def sheet_pages(sheets):
    pages = []
    for name, rows in sheets:
        rows = [[str(value).strip() for value in row] for row in rows]
        lines = D.month_grid_lines(rows, str(name))
        if lines is None:
            lines = list(D.structured_rows(rows, allow_grid=True))
        pages.append('\n'.join(lines))
    return pages


def csv_pages(text):
    text = text.lstrip('﻿')
    try:
        delimiter = csv.Sniffer().sniff(text[:4096], delimiters=',;\t').delimiter
    except csv.Error:
        delimiter = ','
    return ['\n'.join(' | '.join(value.strip() for value in row)
                      for row in csv.reader(io.StringIO(text, newline=''), delimiter=delimiter)
                      if any(value.strip() for value in row))]


# ---- Word
W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'


def _paragraph(element):
    parts = []
    for node in element.iter():
        if node.tag == W + 't':
            parts.append(node.text or '')
        elif node.tag == W + 'tab':
            parts.append('\t')
        elif node.tag in (W + 'br', W + 'cr'):
            parts.append('\n')
    return ''.join(parts)


def _table(table):
    above = {}
    for row in table.findall(W + 'tr'):
        cells = []
        for cell in row.findall(W + 'tc'):
            span = cell.find(f'{W}tcPr/{W}gridSpan')
            merge = cell.find(f'{W}tcPr/{W}vMerge')
            width = int(span.get(W + 'val')) if span is not None else 1
            text = '\n'.join(_paragraph(p) for p in cell.findall(W + 'p')).strip()
            if merge is not None and merge.get(W + 'val') != 'restart':
                text = above.get(len(cells), '')
            for _ in range(width):
                above[len(cells)] = text
                cells.append(text)
        yield cells


def docx_pages(data):
    with zipfile.ZipFile(io.BytesIO(bytes(data))) as archive:
        body = ElementTree.fromstring(archive.read('word/document.xml')).find(W + 'body')
    chunks = []
    for element in body:
        if element.tag == W + 'p':
            text = _paragraph(element).strip()
            if text:
                chunks.append(text)
        elif element.tag == W + 'tbl':
            chunks.extend(D.structured_rows(_table(element)))
    return ['\n'.join(chunks)] if chunks else []


# ---- PDF pages with real text
def pdf_calendar(words, width, height):
    try:
        lines = D.parse_calendar_grid([tuple(w) for w in words], [], (width, height))
    except Exception:
        return None
    return '\n'.join(lines) if lines else None


# ---- photos: the same steps as the desktop ocr_image
class Picture:
    """The little of a Pillow image that the weekly-planner reader uses."""

    def __init__(self, width, height, data):
        self.width, self.height, self.data = width, height, data
        self.size = (width, height)

    def convert(self, _mode):
        return self

    def load(self):
        return self

    def __getitem__(self, position):
        x, y = position
        i = (y * self.width + x) * 4
        return self.data[i], self.data[i + 1], self.data[i + 2]


async def _words(scan, psm, scale=1.0, threshold=0, top=0, bottom=0):
    found = (await scan.words(psm, scale, threshold, top, bottom)).to_py()
    return [tuple(word) for word in found]


async def _agenda(scan):
    best = None
    for threshold in (0, 140):
        for psm in (11, 6):
            lines = D.parse_agenda_rows(await _words(scan, psm, threshold=threshold))
            if lines and (best is None or len(lines) > len(best)):
                best = lines
            if best and len(best) >= 10:
                return best
    return best


async def _strips(scan, tops, psm, threshold, text_height):
    factor = min(4.0, max(1.0, 36.0 / max(text_height, 6.0)))
    cuts = [0] + [max(0, int(top) - 6) for top in tops] + [scan.height]
    words = []
    for top, bottom in zip(cuts, cuts[1:]):
        if bottom - top < 12:
            continue
        for left, y, right, lower, text in await _words(scan, psm, factor, threshold, top, bottom):
            words.append((left / factor, top + y / factor, right / factor, top + lower / factor, text))
    return words


async def _schedule(scan):
    best, score, strips = None, (-1, -1), False

    def consider(lines):
        nonlocal best, score
        timed = sum(1 for line in (lines or []) if len(line.split(' | ')) >= 4
                    and D.parse_time_range(line.split(' | ')[2])[0] is not None)
        if lines and (timed, len(lines)) > score:
            best, score = lines, (timed, len(lines))
        return score[0] >= 150

    for scale in (1.0, 1.6):
        for threshold in (120, 0):
            for psm in (11, 6):
                words = await _words(scan, psm, scale, threshold)
                if scale == 1.0 and not strips:
                    tops = [top for top, _ in D.schedule_band_regions(words)]
                    if len(tops) >= 2:
                        strips = True
                        heights = sorted(w[3] - w[1] for w in words)
                        height = heights[len(heights) // 2] if heights else 12.0
                        for strip_psm, strip_threshold in ((6, 0), (11, 0), (6, 140)):
                            if consider(D.parse_schedule_grid(
                                    await _strips(scan, tops, strip_psm, strip_threshold, height))):
                                return best
                if consider(D.parse_month_grid(words) or D.parse_schedule_grid(words)):
                    return best
        if best:
            return best  # a second, larger pass is too slow on a phone once something was read
    return best


async def photo_page(scan):
    variants = [(await scan.text(psm)).strip() for psm in (6, 11)]
    ratio = scan.width / max(1, scan.height)
    roster = ratio < 0.80 and max(sum(1 for _ in D.SHIFT_ENTRY.finditer(t)) for t in variants) >= 4
    if (any(D.looks_like_week_grid(t) or len(D.SHORT_SHIFT_HINT.findall(t)) >= 6 for t in variants)
            or (ratio < 0.80 and max(map(len, variants)) > 300)):
        lines = await _schedule(scan)
        if lines:
            return '\n'.join(lines)
        if roster:
            raise ValueError('This looks like a staff schedule, but its date grid could not be read '
                             'reliably, so nothing was imported. Try a sharper, straight picture.')

    if ratio > 1.10:
        picture = Picture(scan.width, scan.height, scan.pixels().to_py())
        candidates = []
        for psm in (11, 6):
            try:
                lines = D.parse_horizontal_weekly_agenda(await _words(scan, psm), picture)
            except Exception:
                lines = None
            if lines:
                candidates.append(lines)
        if candidates:
            return '\n'.join(max(candidates, key=len))

    if any(len(D.AGENDA_TIME.findall(t)) >= 3 for t in variants):
        lines = await _agenda(scan)
        if lines:
            return '\n'.join(lines)

    def rank(text):
        normalized = D.normalize_photo_cards(text)
        return (sum(len(line.split('|')) == 6 and bool(D.parse_date(line.split('|')[1]).value)
                    for line in normalized.splitlines()),
                sum(bool(D.parse_date(line).value) for line in text.splitlines()), len(text))

    return D.normalize_photo_cards(max(variants, key=rank))
