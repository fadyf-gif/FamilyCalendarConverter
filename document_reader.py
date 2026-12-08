from __future__ import annotations

import csv
import os
from pathlib import Path

import fitz
import pandas as pd
import pytesseract
from docx import Document
from PIL import Image

from app.resources import (
    get_bundled_tesseract_path,
    get_bundled_tessdata_directory,
)

SUPPORTED_EXTENSIONS = {
    ".pdf", ".docx", ".xlsx", ".xls", ".csv", ".jpg", ".jpeg", ".png"
}


class DocumentReadResult:
    def __init__(self, pages: list[str], used_ocr: bool = False) -> None:
        self.pages = pages
        self.used_ocr = used_ocr


def configure_tesseract(user_path: str = "") -> bool:
    bundled = get_bundled_tesseract_path()
    tessdata = get_bundled_tessdata_directory()

    if bundled.exists():
        pytesseract.pytesseract.tesseract_cmd = str(bundled)

        if tessdata.exists():
            os.environ["TESSDATA_PREFIX"] = str(tessdata)

        return True

    if user_path and Path(user_path).exists():
        pytesseract.pytesseract.tesseract_cmd = user_path
        user_tessdata = Path(user_path).parent / "tessdata"

        if user_tessdata.exists():
            os.environ["TESSDATA_PREFIX"] = str(user_tessdata)

        return True

    return False


def read_document(
    path: Path,
    tesseract_path: str = "",
    ocr_language: str = "eng",
) -> DocumentReadResult:
    configure_tesseract(tesseract_path)
    suffix = path.suffix.lower()

    if suffix not in SUPPORTED_EXTENSIONS:
        raise ValueError(f"Unsupported file type: {suffix}")

    if suffix == ".pdf":
        return read_pdf(path, ocr_language)

    if suffix == ".docx":
        return DocumentReadResult(read_docx(path))

    if suffix in {".xlsx", ".xls"}:
        return DocumentReadResult(read_excel(path))

    if suffix == ".csv":
        return DocumentReadResult(read_csv(path))

    return DocumentReadResult([read_image(path, ocr_language)], used_ocr=True)


def read_pdf(path: Path, ocr_language: str) -> DocumentReadResult:
    pages: list[str] = []
    used_ocr = False

    with fitz.open(path) as document:
        for page in document:
            text = page.get_text("text").strip()

            if not text:
                pixmap = page.get_pixmap(dpi=300)
                temporary_image = path.with_suffix(f".ocr_{page.number}.png")
                pixmap.save(temporary_image)

                try:
                    text = read_image(temporary_image, ocr_language)
                    used_ocr = True
                finally:
                    temporary_image.unlink(missing_ok=True)

            pages.append(text)

    return DocumentReadResult(pages, used_ocr)


def read_docx(path: Path) -> list[str]:
    """Read a Word document as one continuous page to preserve event context."""
    document = Document(path)
    chunks = [
        paragraph.text.strip()
        for paragraph in document.paragraphs
        if paragraph.text.strip()
    ]

    for table in document.tables:
        for row in table.rows:
            values = [cell.text.strip() for cell in row.cells]
            if any(values):
                chunks.append(" | ".join(values))

    # Paragraph boundaries are meaningful (title, date, time, location, description),
    # but treating every paragraph as a separate page destroys that relationship.
    return ["\n".join(chunks)] if chunks else []


def read_excel(path: Path) -> list[str]:
    chunks: list[str] = []
    workbook = pd.read_excel(path, sheet_name=None, header=None, dtype=str)

    for sheet_name, frame in workbook.items():
        chunks.append(f"Sheet: {sheet_name}")

        for _, row in frame.iterrows():
            values = [
                str(value)
                for value in row.tolist()
                if pd.notna(value) and str(value).strip()
            ]

            if values:
                chunks.append(" | ".join(values))

    return chunks


def read_csv(path: Path) -> list[str]:
    chunks: list[str] = []

    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        sample = handle.read(4096)
        handle.seek(0)

        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
            delimiter = dialect.delimiter
        except csv.Error:
            delimiter = ","

        reader = csv.reader(handle, delimiter=delimiter)

        for row in reader:
            values = [value.strip() for value in row]

            if any(values):
                chunks.append(" | ".join(values))

    return chunks


def read_image(path: Path, ocr_language: str) -> str:
    with Image.open(path) as image:
        return pytesseract.image_to_string(image, lang=ocr_language).strip()
