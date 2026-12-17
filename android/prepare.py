"""Copy the web app, OCR model and libraries into the Android assets folder.

Usage: python prepare.py <node_modules folder>
Needs: pip install rapidocr==3.10.1 onnxruntime
"""
import gzip
import json
import shutil
import sys
from importlib.util import find_spec
from pathlib import Path

import onnxruntime

root = Path(__file__).resolve().parent
modules = Path(sys.argv[1]).resolve()
assets = root / "app" / "src" / "main" / "assets"
shutil.rmtree(assets, ignore_errors=True)
shutil.copytree(root / "web", assets, ignore=shutil.ignore_patterns("vendor"))

# The phone runs the same parsing code as the desktop app: copy it in from the
# shared app/ folder so the two versions can never drift apart.
shared = root.parent / "app"
for source in ("models.py", "extraction/date_parser.py", "extraction/event_extractor.py",
               "extraction/document_reader.py"):
    shutil.copy(shared / source, assets / "py" / Path(source).name)
vendor = assets / "vendor"
vendor.mkdir()

model = Path(find_spec("rapidocr").origin).parent / "models" / "PP-OCRv6_rec_small.onnx"
shutil.copy(model, vendor / "rec.onnx")
chars = onnxruntime.InferenceSession(str(model)).get_modelmeta().custom_metadata_map["character"]
(vendor / "chars.json").write_text(json.dumps(chars.splitlines()), encoding="utf-8")

for source in (
    "onnxruntime-web/dist/ort.wasm.min.mjs",
    "onnxruntime-web/dist/ort-wasm-simd-threaded.mjs",
    "onnxruntime-web/dist/ort-wasm-simd-threaded.wasm",
    "pdfjs-dist/legacy/build/pdf.min.mjs",
    "pdfjs-dist/legacy/build/pdf.worker.min.mjs",
):
    shutil.copy(modules / source, vendor / Path(source).name)

for folder, sources in {
    "": ["xlsx/xlsx.mjs"],
    "pyodide": [f"pyodide/{n}" for n in ("pyodide.mjs", "pyodide.asm.js", "pyodide.asm.wasm",
                                           "python_stdlib.zip", "pyodide-lock.json")],
    "tesseract": ["tesseract.js/dist/tesseract.esm.min.js", "tesseract.js/dist/worker.min.js",
                  "tesseract.js-core/tesseract-core-simd-lstm.wasm.js",
                  "tesseract.js-core/tesseract-core-lstm.wasm.js"],
}.items():
    (vendor / folder).mkdir(exist_ok=True)
    for source in sources:
        shutil.copy(modules / source, vendor / folder / Path(source).name)

# Unpacked here because the Android build renames files that end in .gz.
packed = modules / "@tesseract.js-data/eng/4.0.0_best_int/eng.traineddata.gz"
(vendor / "tesseract" / "eng.traineddata").write_bytes(gzip.decompress(packed.read_bytes()))

print("Assets ready:", sum(f.stat().st_size for f in assets.rglob("*") if f.is_file()) // 1_000_000, "MB")
