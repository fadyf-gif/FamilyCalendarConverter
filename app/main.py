from __future__ import annotations

import sys

# Must be loaded before Qt: on Windows the reverse order can make the
# onnxruntime DLL fail to initialise.
import onnxruntime  # noqa: F401
from PySide6.QtWidgets import QApplication

from app.ui.main_window import MainWindow


def self_test(image_path: str, report_path: str) -> int:
    """Used by the build to prove the packaged OCR engine works."""
    from pathlib import Path

    from app.extraction.document_reader import read_document

    try:
        report = read_document(Path(image_path)).pages[0]
        passed = report.count("Pharmacy Shift") >= 20
    except Exception as error:  # the windowed exe has no console
        report, passed = repr(error), False

    Path(report_path).write_text(report, encoding="utf-8")
    return 0 if passed else 1


def main() -> int:
    if len(sys.argv) == 4 and sys.argv[1] == "--self-test":
        return self_test(sys.argv[2], sys.argv[3])

    application = QApplication(sys.argv)
    application.setApplicationName("Family Calendar Converter")
    application.setOrganizationName("Family Calendar Converter")
    application.setWindowIcon(QIcon_from_app())

    window = MainWindow()
    window.show()
    return application.exec()


def QIcon_from_app():
    from PySide6.QtGui import QIcon
    from app.resources import get_resource_path

    return QIcon(str(get_resource_path("app.ico")))


if __name__ == "__main__":
    raise SystemExit(main())
