# -*- mode: python ; coding: utf-8 -*-
import os
from pathlib import Path

from PyInstaller.utils.hooks import collect_all

ocr_dir = Path("app") / "resources" / "ocr"
datas = [("app/resources/app.ico", ".")]

if ocr_dir.exists():
    datas.append((str(ocr_dir), "ocr"))

# The OCR models and config files live inside these packages.
binaries = []
extra_imports = []
for package in ("rapidocr", "onnxruntime"):
    package_datas, package_binaries, package_imports = collect_all(package)
    datas += package_datas
    binaries += package_binaries
    extra_imports += package_imports

a = Analysis(
    ["app/main.py"],
    pathex=["."],
    binaries=binaries,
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
    ] + extra_imports,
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
