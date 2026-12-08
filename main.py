from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication

from app.ui.main_window import MainWindow


def main() -> int:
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
