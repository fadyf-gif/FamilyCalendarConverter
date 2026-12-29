from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import QEvent, Qt, QThread, QUrl, Signal
from PySide6.QtGui import QBrush, QColor, QDesktopServices, QIcon
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStatusBar,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app.models import EventCategory, ExtractedEvent
from app.resources import get_resource_path
from app.settings import AppSettings, EXPORT_DIR
from app.extraction.date_parser import parse_date, parse_time
from app.extraction.document_reader import SUPPORTED_EXTENSIONS, read_document
from app.ui.title_bar import FramelessResizer, TitleBar, enable_windows_shadow
from app.extraction.event_extractor import extract_events
from app.extraction.duplicates import find_duplicates
from app.export.ics_exporter import export_ics
from app.export.csv_exporter import export_csv


class ExtractionWorker(QThread):
    finished = Signal(list, list)
    failed = Signal(str)
    progress = Signal(str)

    def __init__(self, files: list[Path], settings: AppSettings) -> None:
        super().__init__()
        self.files = files
        self.settings = settings

    def run(self) -> None:
        events: list[ExtractedEvent] = []
        problems: list[str] = []

        for file_path in self.files:
            try:
                self.progress.emit(f"Reading {file_path.name}...")

                result = read_document(
                    file_path,
                    self.settings.get("tesseract_path", ""),
                    self.settings.get("ocr_language", "eng"),
                    tuple(self.settings.get("staff_names", [])),
                )

                self.progress.emit(
                    f"Extracting events from {file_path.name}..."
                )

                events.extend(
                    extract_events(
                        result.pages,
                        str(file_path),
                        self.settings.get("preferred_date_format", "auto"),
                    )
                )
            except Exception as error:  # one bad file must not lose the others
                problems.append(f"{file_path.name}: {friendly_error(error)}")

        self.finished.emit(events, problems)


def friendly_error(error: Exception) -> str:
    """A message a non-programmer can act on."""
    if isinstance(error, FileNotFoundError):
        return "the file was moved or deleted."
    if isinstance(error, PermissionError):
        return "the file is open in another program or you do not have access to it. Close it and try again."
    text = str(error).strip()
    lowered = text.lower()
    if "password" in lowered or "encrypted" in lowered:
        return "the file is password-protected. Save an unprotected copy and try again."
    if "zip" in lowered or ("not a" in lowered and "file" in lowered):
        return "the file looks damaged or is not really the type its name says."
    return text or error.__class__.__name__


def confidence_label(value: float) -> str:
    if value >= 0.8:
        return f"High ({value:.0%})"
    if value >= 0.6:
        return f"Medium ({value:.0%})"
    return f"Low ({value:.0%})"


class FileDropTable(QTableWidget):
    """The file list also accepts files dragged in from Explorer."""

    files_dropped = Signal(list)

    def __init__(self, *args) -> None:
        super().__init__(*args)
        self.setAcceptDrops(True)

    def dragEnterEvent(self, event) -> None:  # noqa: N802 (Qt name)
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dragMoveEvent(self, event) -> None:  # noqa: N802
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragMoveEvent(event)

    def dropEvent(self, event) -> None:  # noqa: N802
        if not event.mimeData().hasUrls():
            super().dropEvent(event)
            return
        paths = [url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()]
        event.acceptProposedAction()
        self.files_dropped.emit(paths)


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.settings = AppSettings()
        self.events: list[ExtractedEvent] = []
        self.worker: Optional[ExtractionWorker] = None
        self.undo_snapshot: list[ExtractedEvent] = []

        self.setWindowTitle("Family Calendar Converter")
        self.setWindowIcon(QIcon(str(get_resource_path("app.ico"))))

        # Our own title bar replaces the Windows one so the minimise, maximise and
        # close buttons sit inside the window in the app's colours. The min/max
        # flags keep taskbar minimise/restore and the window menu working.
        self.setWindowFlags(
            Qt.WindowType.Window
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowSystemMenuHint
            | Qt.WindowType.WindowMinMaxButtonsHint
            | Qt.WindowType.WindowCloseButtonHint
        )
        self.title_bar = TitleBar(self, "Family Calendar Converter", self.windowIcon())
        self.setMenuWidget(self.title_bar)
        self.resizer = FramelessResizer(self)
        QApplication.instance().installEventFilter(self.resizer)
        self.resize(1440, 900)
        self.setMinimumSize(1080, 720)
        self.setStatusBar(QStatusBar())
        self.setStyleSheet(self.premium_stylesheet())

        shell = QWidget()
        shell_layout = QVBoxLayout(shell)
        shell_layout.setContentsMargins(28, 22, 28, 14)
        shell_layout.setSpacing(18)

        header = QWidget()
        header.setObjectName("appHeader")
        header_layout = QVBoxLayout(header)
        header_layout.setContentsMargins(4, 2, 4, 10)
        header_layout.setSpacing(5)

        eyebrow = QLabel("FAMILY  /  CALENDAR STUDIO")
        eyebrow.setObjectName("eyebrow")
        app_title = QLabel("Family Calendar Converter")
        app_title.setObjectName("appTitle")
        app_subtitle = QLabel("Turn schedules and school documents into calendars you can use.")
        app_subtitle.setObjectName("appSubtitle")
        header_layout.addWidget(eyebrow)
        header_layout.addWidget(app_title)
        header_layout.addWidget(app_subtitle)
        shell_layout.addWidget(header)

        tabs = QTabWidget()
        tabs.setObjectName("mainTabs")
        tabs.setDocumentMode(True)
        tabs.addTab(self.build_upload_page(), "01  UPLOAD")
        tabs.addTab(self.build_review_page(), "02  REVIEW EVENTS")
        tabs.addTab(self.build_export_page(), "03  EXPORT")
        tabs.addTab(self.build_settings_page(), "04  SETTINGS")
        shell_layout.addWidget(tabs, 1)
        self.setCentralWidget(shell)
        enable_windows_shadow(self)

    def changeEvent(self, event) -> None:  # noqa: N802 (Qt name)
        if event.type() in (QEvent.Type.WindowStateChange, QEvent.Type.ActivationChange):
            self.title_bar.update_state()
        super().changeEvent(event)


    @staticmethod
    def premium_stylesheet() -> str:
        return """
            QMainWindow, QWidget {
                background: #0b1019;
                color: #eaf1fb;
                font-family: "Segoe UI";
                font-size: 10pt;
            }
            #appHeader {
                background: transparent;
                border: none;
            }
            #titleBar {
                background: #0b1019;
                border-bottom: 1px solid #172334;
            }
            #titleBar QLabel {
                background: transparent;
            }
            #titleText {
                color: #c7d5e6;
                font-size: 9pt;
                font-weight: 600;
                letter-spacing: 0.3px;
            }
            #titleText[active="false"] {
                color: #5d6f86;
            }
            #eyebrow {
                color: #70aefc;
                font-size: 9pt;
                font-weight: 700;
                letter-spacing: 2px;
            }
            #appTitle {
                color: #f4f7fc;
                font-size: 25pt;
                font-weight: 650;
            }
            #appSubtitle {
                color: #91a2b8;
                font-size: 10pt;
            }
            QTabWidget::pane {
                background: #111a27;
                border: 1px solid #26364a;
                border-radius: 13px;
                top: -1px;
            }
            QTabBar::tab {
                background: transparent;
                color: #8fa2ba;
                padding: 13px 20px;
                margin-right: 7px;
                border: 0;
                border-bottom: 3px solid transparent;
                font-size: 9pt;
                font-weight: 700;
            }
            QTabBar::tab:selected {
                color: #f4f8ff;
                border-bottom: 3px solid #4c9cff;
            }
            QTabBar::tab:hover:!selected {
                color: #c8d8ec;
                background: #152235;
            }
            QLabel {
                color: #dce6f3;
            }
            QLabel[heading="true"] {
                color: #f4f7fc;
                font-size: 17pt;
                font-weight: 650;
            }
            QLineEdit, QComboBox {
                background: #0c1420;
                color: #eaf1fb;
                border: 1px solid #30435c;
                border-radius: 7px;
                padding: 9px 11px;
                selection-background-color: #2867b7;
            }
            QLineEdit:focus, QComboBox:focus {
                border: 1px solid #5aa5ff;
            }
            QComboBox QAbstractItemView {
                background: #111d2c;
                color: #eaf1fb;
                selection-background-color: #245b9e;
                border: 1px solid #30435c;
            }
            QPushButton {
                background: #1a293b;
                color: #dce9f8;
                border: 1px solid #344a64;
                border-radius: 8px;
                padding: 9px 15px;
                font-weight: 600;
            }
            QPushButton:hover {
                background: #233a55;
                border-color: #527ba8;
            }
            QPushButton:pressed {
                background: #142236;
            }
            QPushButton#primaryButton {
                background: #2878d5;
                color: white;
                border: 1px solid #438fe7;
                padding: 10px 20px;
                font-weight: 700;
            }
            QPushButton#primaryButton:hover {
                background: #368ce9;
            }
            QCheckBox {
                color: #c7d5e6;
                spacing: 8px;
            }
            QTableWidget {
                background: #0e1723;
                alternate-background-color: #121e2c;
                color: #e4edf8;
                gridline-color: #26374b;
                border: 1px solid #2a3b50;
                border-radius: 9px;
                selection-background-color: #214d7b;
                selection-color: white;
            }
            QHeaderView::section {
                background: #19283a;
                color: #a9bfd8;
                border: 0;
                border-bottom: 1px solid #30445c;
                padding: 10px 8px;
                font-weight: 700;
            }
            QTableWidget::item {
                padding: 6px;
            }
            QStatusBar {
                background: #0b1019;
                color: #8fa3ba;
                border-top: 1px solid #26364a;
            }
            QScrollBar:vertical {
                background: #101a27;
                width: 11px;
                margin: 2px;
            }
            QScrollBar::handle:vertical {
                background: #344a63;
                min-height: 28px;
                border-radius: 5px;
            }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
                height: 0;
            }
            QMessageBox {
                background: #111a27;
            }
        """

    def build_upload_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)

        heading = QLabel("Add school calendars, schedules, and family documents")
        heading.setStyleSheet("font-size: 20px; font-weight: 600;")
        layout.addWidget(heading)

        explanation = QLabel(
            "Supported files: PDF, scanned PDF, DOCX, XLSX, XLS, CSV, JPG, PNG, and TIFF.\n"
            "Drag files onto the list below or use Add files. Your documents stay on this computer."
        )
        explanation.setWordWrap(True)
        layout.addWidget(explanation)

        self.file_list = FileDropTable(0, 2)
        self.file_list.files_dropped.connect(self.add_files)
        self.file_list.setHorizontalHeaderLabels(["Selected file", "Status"])
        self.file_list.horizontalHeader().setStretchLastSection(True)
        self.file_list.setColumnWidth(0, 760)
        layout.addWidget(self.file_list)

        buttons = QHBoxLayout()
        add_files = QPushButton("Add files")
        remove_selected = QPushButton("Remove selected")
        extract = QPushButton("Extract events")
        extract.setObjectName("primaryButton")

        add_files.clicked.connect(self.choose_files)
        remove_selected.clicked.connect(self.remove_selected_files)
        extract.clicked.connect(self.start_extraction)

        buttons.addWidget(add_files)
        buttons.addWidget(remove_selected)
        buttons.addStretch()
        buttons.addWidget(extract)
        layout.addLayout(buttons)

        return page

    def build_review_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)

        controls = QHBoxLayout()

        self.search_box = QLineEdit()
        self.search_box.setPlaceholderText(
            "Search event title, location, or description"
        )
        self.search_box.textChanged.connect(self.refresh_event_table)

        self.category_filter = QComboBox()
        self.category_filter.addItem("All categories", "")

        for category in EventCategory:
            self.category_filter.addItem(category.value, category.value)

        self.category_filter.currentIndexChanged.connect(self.refresh_event_table)

        self.review_filter = QCheckBox("Show only events needing review")
        self.review_filter.stateChanged.connect(self.refresh_event_table)

        controls.addWidget(QLabel("Search:"))
        controls.addWidget(self.search_box, 1)
        controls.addWidget(QLabel("Category:"))
        controls.addWidget(self.category_filter)
        controls.addWidget(self.review_filter)
        layout.addLayout(controls)

        self.event_table = QTableWidget(0, 12)
        self.event_table.setHorizontalHeaderLabels(
            [
                "Approved", "Title", "Start date", "End date", "Start time",
                "End time", "All day", "Location", "Category", "Warnings",
                "Confidence", "Calendar",
            ]
        )
        self.event_table.horizontalHeader().setStretchLastSection(True)
        self.event_table.setSelectionBehavior(
            QTableWidget.SelectionBehavior.SelectRows
        )
        self.event_table.itemChanged.connect(self.on_event_table_changed)
        layout.addWidget(self.event_table)

        actions = QHBoxLayout()

        add_event = QPushButton("Add event")
        delete_event = QPushButton("Delete selected")
        keep_shown = QPushButton("Keep only shown")
        delete_shown = QPushButton("Delete all shown")
        undo_delete = QPushButton("Undo last delete")
        approve_all = QPushButton("Approve all")
        unapprove_all = QPushButton("Unapprove all")
        find_duplicates = QPushButton("Check duplicates")

        keep_shown.setToolTip(
            "Type a name in Search first, then delete every event that is NOT shown."
        )
        delete_shown.setToolTip(
            "Delete every event currently shown by the Search, Category and Review filters."
        )

        add_event.clicked.connect(self.add_manual_event)
        delete_event.clicked.connect(self.delete_selected_events)
        keep_shown.clicked.connect(self.keep_only_shown_events)
        delete_shown.clicked.connect(self.delete_shown_events)
        undo_delete.clicked.connect(self.undo_last_delete)
        approve_all.clicked.connect(lambda: self.set_all_approved(True))
        unapprove_all.clicked.connect(lambda: self.set_all_approved(False))
        find_duplicates.clicked.connect(self.review_duplicates)

        for button in (
            add_event,
            delete_event,
            keep_shown,
            delete_shown,
            undo_delete,
            approve_all,
            unapprove_all,
            find_duplicates,
        ):
            actions.addWidget(button)

        actions.addStretch()
        layout.addLayout(actions)

        return page

    def build_export_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)

        heading = QLabel("Export approved events")
        heading.setStyleSheet("font-size: 20px; font-weight: 600;")
        layout.addWidget(heading)

        self.calendar_selector = QComboBox()
        self.refresh_calendar_selector()

        self.export_filtered = QCheckBox(
            "Export only events matching the current Review filters"
        )
        self.export_filtered.setChecked(True)

        self.combine_weekly = QCheckBox(
            "Combine events that repeat every week into one repeating event"
        )
        self.combine_weekly.setToolTip(
            "Four or more identical events exactly a week apart become one weekly event. "
            "They look the same in your calendar and are easier to change later."
        )
        self.combine_weekly.setChecked(bool(self.settings.get("combine_weekly", True)))
        self.combine_weekly.toggled.connect(lambda on: self.settings.set("combine_weekly", on))

        layout.addWidget(QLabel("Calendar output:"))
        layout.addWidget(self.calendar_selector)
        layout.addWidget(self.export_filtered)
        layout.addWidget(self.combine_weekly)

        export_ics = QPushButton("Export .ics calendar")
        export_ics.setObjectName("primaryButton")
        export_csv = QPushButton("Export CSV backup")
        export_ics.clicked.connect(self.export_calendar)
        export_csv.clicked.connect(self.export_backup)

        open_folder = QPushButton("Open export folder")
        open_folder.clicked.connect(self.open_export_folder)

        layout.addWidget(export_ics)
        layout.addWidget(export_csv)
        layout.addWidget(open_folder)
        layout.addStretch()

        return page

    def build_settings_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)

        self.timezone_box = QComboBox()
        self.timezone_box.addItems(
            [
                "America/Toronto",
                "America/New_York",
                "America/Chicago",
                "America/Denver",
                "America/Vancouver",
                "UTC",
            ]
        )
        self.timezone_box.setCurrentText(self.settings.get("timezone"))

        self.date_format_box = QComboBox()
        self.date_format_box.addItems(["auto", "month_day", "day_month"])
        self.date_format_box.setCurrentText(
            self.settings.get("preferred_date_format")
        )

        self.staff_names = QLineEdit(", ".join(self.settings.get("staff_names", [])))
        self.staff_names.setPlaceholderText(
            "Names on your staff schedule, separated by commas (improves photo reading)"
        )
        self.tesseract_path = QLineEdit(self.settings.get("tesseract_path", ""))
        self.tesseract_path.setPlaceholderText(
            "Leave blank to use the OCR included with this application"
        )

        self.export_dir_box = QLineEdit(
            self.settings.get("export_dir", str(EXPORT_DIR))
        )
        self.export_dir_box.setReadOnly(True)
        browse_export_dir = QPushButton("Browse...")
        browse_export_dir.clicked.connect(self.choose_export_directory)
        export_dir_row = QHBoxLayout()
        export_dir_row.addWidget(self.export_dir_box, 1)
        export_dir_row.addWidget(browse_export_dir)

        self.calendar_list = QLineEdit(", ".join(self.calendar_names_from_settings()))
        self.calendar_list.setPlaceholderText("Calendars you sort events into, separated by commas")
        self.default_calendar = QLineEdit(self.settings.get("default_calendar_name", "Family"))

        layout.addWidget(QLabel("Staff names on your schedules, separated by commas"))
        layout.addWidget(self.staff_names)
        layout.addWidget(QLabel("Default timezone"))
        layout.addWidget(self.timezone_box)
        layout.addWidget(QLabel("Preferred numeric date format"))
        layout.addWidget(self.date_format_box)
        layout.addWidget(QLabel("Optional custom Tesseract OCR path"))
        layout.addWidget(self.tesseract_path)
        layout.addWidget(QLabel("Folder for generated .ics and .csv files"))
        layout.addLayout(export_dir_row)
        layout.addWidget(QLabel("Calendars (type a name in an event's Calendar column to use it)"))
        layout.addWidget(self.calendar_list)
        layout.addWidget(QLabel("Calendar for new events"))
        layout.addWidget(self.default_calendar)

        save = QPushButton("Save settings")
        save.clicked.connect(self.save_settings)
        layout.addWidget(save)
        layout.addStretch()

        return page

    def calendar_names_from_settings(self) -> list[str]:
        return [
            calendar["name"] if isinstance(calendar, dict) else str(calendar)
            for calendar in self.settings.get("calendars", [])
        ]

    def choose_export_directory(self) -> None:
        folder = QFileDialog.getExistingDirectory(
            self,
            "Choose export folder",
            self.export_dir_box.text() or str(EXPORT_DIR),
        )
        if folder:
            self.export_dir_box.setText(folder)

    def choose_files(self) -> None:
        patterns = " ".join(f"*{suffix}" for suffix in sorted(SUPPORTED_EXTENSIONS))
        files, _ = QFileDialog.getOpenFileNames(
            self,
            "Select calendar documents",
            self.settings.get("last_open_dir", ""),
            f"Calendar documents ({patterns})",
        )
        if files:
            self.settings.set("last_open_dir", str(Path(files[0]).parent))
        self.add_files(files)

    def add_files(self, file_names: list[str]) -> None:
        existing = {
            self.file_list.item(row, 0).text()
            for row in range(self.file_list.rowCount())
        }
        skipped: list[str] = []

        for file_name in file_names:
            path = Path(file_name)
            if path.is_dir():
                skipped.append(f"{path.name} (folder)")
                continue
            if path.suffix.lower() not in SUPPORTED_EXTENSIONS:
                skipped.append(path.name)
                continue
            if file_name in existing:
                continue
            existing.add(file_name)
            row = self.file_list.rowCount()
            self.file_list.insertRow(row)
            self.file_list.setItem(row, 0, QTableWidgetItem(file_name))
            self.file_list.setItem(row, 1, QTableWidgetItem("Ready"))

        if skipped:
            QMessageBox.information(
                self,
                "Some files were not added",
                "These are not a supported type:\n\n" + "\n".join(skipped),
            )

    def remove_selected_files(self) -> None:
        rows = sorted(
            {index.row() for index in self.file_list.selectedIndexes()},
            reverse=True,
        )

        for row in rows:
            self.file_list.removeRow(row)

    def start_extraction(self) -> None:
        files = [
            Path(self.file_list.item(row, 0).text())
            for row in range(self.file_list.rowCount())
        ]

        if not files:
            QMessageBox.warning(
                self,
                "No files",
                "Add at least one document first.",
            )
            return

        self.statusBar().showMessage("Extracting events...")
        self.worker = ExtractionWorker(files, self.settings)
        self.worker.progress.connect(self.statusBar().showMessage)
        self.worker.finished.connect(self.extraction_finished)
        self.worker.failed.connect(self.extraction_failed)
        self.worker.start()

    def extraction_finished(self, events: list[ExtractedEvent], problems: list[str]) -> None:
        self.events.extend(events)
        self.refresh_event_table()
        self.refresh_calendar_selector()
        low = sum(1 for event in events if event.confidence < 0.6 or event.needs_review)
        self.statusBar().showMessage(
            f"Extracted {len(events)} candidate events."
        )

        message = f"{len(events)} candidate events were found."
        if low:
            message += (
                f"\n\n{low} of them are marked for checking (shown in amber or red). "
                "Tick \"Show only events needing review\" on the Review tab to see just those."
            )
        else:
            message += "\n\nReview the events before exporting."
        if problems:
            message += "\n\nThese files could not be read:\n" + "\n".join(problems)

        (QMessageBox.warning if problems else QMessageBox.information)(
            self,
            "Extraction complete",
            message,
        )

    def extraction_failed(self, message: str) -> None:
        self.statusBar().showMessage("Extraction failed.")
        QMessageBox.critical(self, "Extraction failed", message)

    def event_matches_filters(self, event: ExtractedEvent) -> bool:
        search = self.search_box.text().strip().lower()
        category = self.category_filter.currentData()
        review_only = self.review_filter.isChecked()

        searchable = " ".join(
            [event.title, event.location, event.description]
        ).lower()

        if search and search not in searchable:
            return False

        if category and event.category.value != category:
            return False

        if review_only and not (event.needs_review or event.confidence < 0.6):
            return False

        return True

    def has_active_filter(self) -> bool:
        return bool(
            self.search_box.text().strip()
            or self.category_filter.currentData()
            or self.review_filter.isChecked()
        )

    def refresh_event_table(self) -> None:
        self.event_table.blockSignals(True)
        self.event_table.setRowCount(0)

        for event in self.events:
            if not self.event_matches_filters(event):
                continue

            row = self.event_table.rowCount()
            self.event_table.insertRow(row)

            values = [
                event.approved,
                event.title,
                event.start_date.isoformat() if event.start_date else "",
                event.end_date.isoformat() if event.end_date else "",
                event.start_time.isoformat() if event.start_time else "",
                event.end_time.isoformat() if event.end_time else "",
                event.all_day,
                event.location,
                event.category.value,
                "; ".join(event.warnings),
                confidence_label(event.confidence),
                event.calendar_name or self.settings.get("default_calendar_name", "Family"),
            ]

            if event.confidence < 0.6:
                tint = QBrush(QColor(254, 226, 226))  # red: check this one
            elif event.confidence < 0.8 or event.needs_review:
                tint = QBrush(QColor(254, 243, 199))  # amber: worth a glance
            else:
                tint = None

            for column, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                item.setData(Qt.ItemDataRole.UserRole, event.id)
                if tint is not None:
                    item.setBackground(tint)
                    item.setForeground(QBrush(QColor(17, 24, 39)))
                if column == 10:
                    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)

                if column == 0:
                    item.setCheckState(
                        Qt.CheckState.Checked
                        if event.approved
                        else Qt.CheckState.Unchecked
                    )

                self.event_table.setItem(row, column, item)

        self.event_table.blockSignals(False)

    def on_event_table_changed(self, item: QTableWidgetItem) -> None:
        event = self.find_event(item.data(Qt.ItemDataRole.UserRole))

        if not event:
            return

        column = item.column()
        value = item.text().strip()
        if column != 0:
            event.confidence = 1.0  # the user has looked at and fixed it

        if column == 0:
            event.approved = item.checkState() == Qt.CheckState.Checked
        elif column == 1:
            event.title = value
        elif column == 2:
            event.start_date = self.parse_user_date(value, event)
        elif column == 3:
            event.end_date = self.parse_user_date(value, event)
        elif column == 4:
            event.start_time = self.parse_user_time(value)
        elif column == 5:
            event.end_time = self.parse_user_time(value)
        elif column == 6:
            event.all_day = value.lower() in {"true", "yes", "1"}
        elif column == 7:
            event.location = value
        elif column == 8:
            try:
                event.category = EventCategory(value)
            except ValueError:
                pass
        elif column == 11:
            event.calendar_name = value or self.settings.get("default_calendar_name", "Family")

    def parse_user_date(self, value: str, event: ExtractedEvent):
        parsed = parse_date(
            value,
            self.settings.get("preferred_date_format", "auto"),
        )

        if parsed.ambiguous:
            event.needs_review = True
            event.warnings.append(parsed.format_used)

        return parsed.value

    def parse_user_time(self, value: str):
        return parse_time(value)

    def find_event(self, event_id: str) -> Optional[ExtractedEvent]:
        return next(
            (event for event in self.events if event.id == event_id),
            None,
        )

    def add_manual_event(self) -> None:
        event = ExtractedEvent(
            title="New event",
            calendar_name=self.settings.get("default_calendar_name", "Family"),
        )
        self.events.append(event)
        self.refresh_event_table()

    def delete_selected_events(self) -> None:
        selected_ids = {
            item.data(Qt.ItemDataRole.UserRole)
            for item in self.event_table.selectedItems()
        }

        self.events = [
            event for event in self.events if event.id not in selected_ids
        ]
        self.refresh_event_table()

    def keep_only_shown_events(self) -> None:
        if not self.has_active_filter():
            QMessageBox.information(
                self,
                "Set a filter first",
                "Type a name in Search (or choose a category) so the list shows "
                "only the events you want to keep, then press this button.",
            )
            return

        keep = [event for event in self.events if self.event_matches_filters(event)]
        remove = [event for event in self.events if not self.event_matches_filters(event)]

        if not keep:
            QMessageBox.warning(
                self,
                "Nothing to keep",
                "No events match the current filter, so nothing was deleted.",
            )
            return

        if not remove:
            QMessageBox.information(
                self,
                "Nothing to delete",
                "Every event already matches the current filter.",
            )
            return

        answer = QMessageBox.question(
            self,
            "Keep only shown events",
            f"Keep the {len(keep)} event(s) shown and delete the other "
            f"{len(remove)} event(s)?\n\nYou can undo this with 'Undo last delete'.",
        )

        if answer != QMessageBox.StandardButton.Yes:
            return

        self.undo_snapshot = list(self.events)
        self.events = keep
        self.refresh_event_table()
        self.statusBar().showMessage(
            f"Kept {len(keep)} event(s) and deleted {len(remove)}."
        )

    def delete_shown_events(self) -> None:
        if not self.has_active_filter():
            QMessageBox.information(
                self,
                "Set a filter first",
                "Type a name in Search (or choose a category) so the list shows "
                "only the events you want to delete. To delete a few rows, "
                "select them and use 'Delete selected'.",
            )
            return

        remove = [event for event in self.events if self.event_matches_filters(event)]

        if not remove:
            QMessageBox.information(
                self,
                "Nothing to delete",
                "No events match the current filter.",
            )
            return

        answer = QMessageBox.question(
            self,
            "Delete all shown events",
            f"Delete the {len(remove)} event(s) currently shown?\n\n"
            "You can undo this with 'Undo last delete'.",
        )

        if answer != QMessageBox.StandardButton.Yes:
            return

        remove_ids = {event.id for event in remove}
        self.undo_snapshot = list(self.events)
        self.events = [event for event in self.events if event.id not in remove_ids]
        self.refresh_event_table()
        self.statusBar().showMessage(f"Deleted {len(remove)} event(s).")

    def undo_last_delete(self) -> None:
        if not self.undo_snapshot:
            QMessageBox.information(
                self,
                "Nothing to undo",
                "There is no batch delete to undo.",
            )
            return

        current_ids = {event.id for event in self.events}
        snapshot_ids = {event.id for event in self.undo_snapshot}
        added_since = [event for event in self.events if event.id not in snapshot_ids]
        restored = len(snapshot_ids - current_ids)

        self.events = list(self.undo_snapshot) + added_since
        self.undo_snapshot = []
        self.refresh_event_table()
        self.statusBar().showMessage(f"Restored {restored} event(s).")

    def set_all_approved(self, approved: bool) -> None:
        for event in self.events:
            event.approved = approved

        self.refresh_event_table()

    def review_duplicates(self) -> None:
        groups = find_duplicates(self.events)

        if not groups:
            QMessageBox.information(
                self,
                "No duplicates",
                "No likely duplicate events were found.",
            )
            return

        for group in groups:
            titles = ", ".join(item.title for item in group.duplicates)
            answer = QMessageBox.question(
                self,
                "Possible duplicate",
                f'Keep "{group.primary.title}" and remove '
                f'{len(group.duplicates)} similar event(s)?\n\n{titles}',
            )

            if answer == QMessageBox.StandardButton.Yes:
                duplicate_ids = {item.id for item in group.duplicates}
                self.events = [
                    event for event in self.events
                    if event.id not in duplicate_ids
                ]

        self.refresh_event_table()

    def events_for_export(self) -> list[ExtractedEvent]:
        if getattr(self, "export_filtered", None) and self.export_filtered.isChecked():
            return [event for event in self.events if self.event_matches_filters(event)]
        return list(self.events)

    def calendar_names(self) -> list[str]:
        names = [self.settings.get("default_calendar_name", "Family")]
        for calendar in self.settings.get("calendars", []):
            names.append(calendar["name"] if isinstance(calendar, dict) else str(calendar))
        names += [event.calendar_name for event in self.events if event.calendar_name]
        return list(dict.fromkeys(name for name in names if name))

    def refresh_calendar_selector(self) -> None:
        previous = self.calendar_selector.currentData()
        self.calendar_selector.clear()
        self.calendar_selector.addItem("One combined calendar", "combined")
        for name in self.calendar_names():
            self.calendar_selector.addItem(name, name)
        self.calendar_selector.addItem("Separate file for each calendar", "separate")
        index = self.calendar_selector.findData(previous)
        self.calendar_selector.setCurrentIndex(max(index, 0))

    def open_export_folder(self) -> None:
        export_dir = Path(self.settings.get("export_dir") or EXPORT_DIR)
        export_dir.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(export_dir)))

    def export_calendar(self) -> None:
        try:
            self._export_calendar()
        except Exception as error:
            QMessageBox.critical(self, "Export failed", friendly_error(error))

    def export_backup(self) -> None:
        try:
            self._export_backup()
        except Exception as error:
            QMessageBox.critical(self, "Backup failed", friendly_error(error))

    def _export_calendar(self) -> None:
        approved = [
            event for event in self.events_for_export()
            if event.approved and event.start_date
        ]

        if not approved:
            QMessageBox.warning(
                self,
                "Nothing to export",
                "Approve at least one dated event.",
            )
            return

        mode = self.calendar_selector.currentData()
        timezone_name = self.settings.get("timezone", "America/Toronto")
        default_name = self.settings.get("default_calendar_name", "Family")

        if mode == "separate":
            calendar_names = sorted(
                {
                    event.calendar_name or default_name
                    for event in approved
                }
            )

            for calendar_name in calendar_names:
                calendar_events = [
                    event for event in approved
                    if (event.calendar_name or default_name) == calendar_name
                ]

                safe_name = "".join(
                    character if character.isalnum() else "_"
                    for character in calendar_name
                )

                export_dir = Path(self.settings.get("export_dir") or EXPORT_DIR)
                output = export_dir / f"{safe_name}.ics"
                export_ics(
                    calendar_events,
                    output,
                    timezone_name,
                    calendar_name,
                    combine_weekly=self.combine_weekly.isChecked(),
                )

            QMessageBox.information(
                self,
                "Export complete",
                f"Created {len(calendar_names)} separate .ics files in:\n{export_dir}",
            )
            return

        if mode == "combined":
            calendar_name = default_name
        else:
            calendar_name = mode
            approved = [
                event for event in approved
                if (event.calendar_name or default_name) == calendar_name
            ]

        export_dir = Path(self.settings.get("export_dir") or EXPORT_DIR)
        output = export_dir / f"{calendar_name.replace(' ', '_')}.ics"
        export_ics(
            approved,
            output,
            timezone_name,
            calendar_name,
            combine_weekly=self.combine_weekly.isChecked(),
        )

        QMessageBox.information(
            self,
            "Export complete",
            f"Calendar saved to:\n{output}",
        )

    def _export_backup(self) -> None:
        export_dir = Path(self.settings.get("export_dir") or EXPORT_DIR)
        output = export_dir / "family_calendar_converter_backup.csv"
        export_csv(self.events_for_export(), output)

        QMessageBox.information(
            self,
            "Backup complete",
            f"CSV saved to:\n{output}",
        )

    def save_settings(self) -> None:
        self.settings.set("timezone", self.timezone_box.currentText())
        self.settings.set(
            "preferred_date_format",
            self.date_format_box.currentText(),
        )
        self.settings.set(
            "tesseract_path",
            self.tesseract_path.text().strip(),
        )
        self.settings.set("export_dir", self.export_dir_box.text().strip())
        self.settings.set(
            "staff_names",
            [name.strip() for name in self.staff_names.text().split(",") if name.strip()],
        )
        colours = {
            calendar["name"]: calendar.get("color", "#2563EB")
            for calendar in self.settings.get("calendars", [])
            if isinstance(calendar, dict)
        }
        self.settings.set(
            "calendars",
            [
                {"name": name.strip(), "color": colours.get(name.strip(), "#2563EB"), "enabled": True}
                for name in self.calendar_list.text().split(",")
                if name.strip()
            ],
        )
        self.settings.set("default_calendar_name", self.default_calendar.text().strip() or "Family")
        self.refresh_calendar_selector()

        QMessageBox.information(
            self,
            "Settings saved",
            "Your preferences were saved.",
        )
