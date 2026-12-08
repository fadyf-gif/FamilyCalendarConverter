# -*- mode: python ; coding: utf-8 -*-
import os
from pathlib import Path

ocr_dir = Path("app") / "resources" / "ocr"
datas = [("app/resources/app.ico", ".")]

if ocr_dir.exists():
    datas.append((str(ocr_dir), "ocr"))

a = Analysis(
    ["app/main.py"],
    pathex=["."],
    binaries=[],
    datas=datas,
    hiddenimports=[
        "PySide6",
        "fitz",
        "docx",
        "openpyxl",
        "pandas",
        "icalendar",
        "pytesseract",
        "PIL",
        "rapidfuzz",
    ],
    hookspath=[],
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="FamilyCalendarConverter",
    debug=False,
    strip=False,
    upx=False,
    console=False,
    icon="app/resources/app.ico",
    version="version.txt",
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="FamilyCalendarConverter",
)
