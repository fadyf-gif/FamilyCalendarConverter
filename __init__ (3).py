from __future__ import annotations

import sys
from pathlib import Path


def get_resource_path(relative_path: str) -> Path:
    if hasattr(sys, "_MEIPASS"):
        base = Path(sys._MEIPASS)
    else:
        base = Path(__file__).resolve().parents[1]

    return base / relative_path


def get_bundled_ocr_directory() -> Path:
    return get_resource_path("ocr")


def get_bundled_tesseract_path() -> Path:
    return get_bundled_ocr_directory() / "tesseract.exe"


def get_bundled_tessdata_directory() -> Path:
    return get_bundled_ocr_directory() / "tessdata"
