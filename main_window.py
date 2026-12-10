from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, Qt, QThread, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QGraphicsOpacityEffect,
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
from app.extraction.document_reader import read_document
from app.extraction.event_extractor import extract_events
from app.extraction.duplicates import find_duplicates
from app.export.ics_exporter import export_ics
from app.export.csv_exporter import export_csv


class ExtractionWorker(QThread):
    finished = Signal(list)
    failed = Signal(str)
    progress = Signal(str)

    def __init__(self, files: list[Path], settings: AppSettings) -> None:
        super().__init__()
        self.files = files
        self.settings = settings

    def run(self) -> None:
        try:
            events: list[ExtractedEvent] = []

            for file_path in self.files:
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

            self.finished.emit(events)

        except Exception as error:
            self.failed.emit(str(error))


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.settings = AppSettings()
        self.events: list[ExtractedEvent] = []
        self.worker: Optional[ExtractionWorker] = None
        self.undo_snapshot: list[ExtractedEvent] = []

        self.setWindowTitle("Family Calendar Converter")
        self.setWindowIcon(QIcon(str(get_resource_path("app.ico"))))
        self.resize(1440, 900)
        self.setMinimumSize(1080, 720)
        self.setStatusBar(QStatusBar())
        self.setStyleSheet(self.premium_stylesheet())

        shell = QWidget()
        shell.setObjectName("appShell")
        shell_layout = QVBoxLayout(shell)
        shell_layout.setContentsMargins(22, 18, 22, 14)
        shell_layout.setSpacing(14)

        header = QWidget()
        header.setObjectName("brandBanner")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(22, 16, 24, 16)
        header_layout.setSpacing(16)

        brand_mark = QLabel("FC")
        brand_mark.setObjectName("brandMark")
        brand_mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        brand_copy = QWidget()
        brand_copy_layout = QVBoxLayout(brand_copy)
        brand_copy_layout.setContentsMargins(0, 0, 0, 0)
        brand_copy_layout.setSpacing(3)
        eyebrow = QLabel("FAMILY CALENDAR STUDIO")
        eyebrow.setObjectName("eyebrow")
        app_title = QLabel("Family Calendar Converter")
        app_title.setObjectName("appTitle")
        app_subtitle = QLabel("Convert. Review. Stay Organized.")
        app_subtitle.setObjectName("appSubtitle")
        brand_copy_layout.addWidget(eyebrow)
        brand_copy_layout.addWidget(app_title)
        brand_copy_layout.addWidget(app_subtitle)
        header_layout.addWidget(brand_mark)
        header_layout.addWidget(brand_copy, 1)
        banner_note = QLabel("Your family's schedule,\none clear calendar.")
        banner_note.setObjectName("bannerNote")
        banner_note.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        header_layout.addWidget(banner_note)
        shell_layout.addWidget(header)

        tabs = QTabWidget()
        tabs.setObjectName("mainTabs")
        tabs.setDocumentMode(True)
        tabs.setTabPosition(QTabWidget.TabPosition.West)
        tabs.addTab(self.build_upload_page(), "  Overview")
        tabs.addTab(self.build_review_page(), "  Review Events")
        tabs.addTab(self.build_export_page(), "  Export Calendar")
        tabs.addTab(self.build_settings_page(), "  Settings")
        tabs.currentChanged.connect(self.animate_tab_change)
        shell_layout.addWidget(tabs, 1)
        self.setCentralWidget(shell)


    def animate_tab_change(self, index: int) -> None:
        """Apply a short, non-blocking fade to the newly selected workspace page."""
        tabs = self.sender()
        if not isinstance(tabs, QTabWidget) or index < 0:
            return
        page = tabs.widget(index)
        effect = QGraphicsOpacityEffect(page)
        page.setGraphicsEffect(effect)
        effect.setOpacity(0.82)
        animation = QPropertyAnimation(effect, b"opacity", self)
        animation.setDuration(150)
        animation.setStartValue(0.82)
        animation.setEndValue(1.0)
        animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        animation.finished.connect(lambda p=page: p.setGraphicsEffect(None))
        self._page_animation = animation
        animation.start()

    @staticmethod
    def premium_stylesheet() -> str:
        return """
            QMainWindow, QWidget {
                background: #f4f5f7;
                color: #253246;
                font-family: "Segoe UI";
                font-size: 10pt;
            }
            #appShell { background: #f4f5f7; }
            #brandBanner {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 #17283f, stop:0.72 #243d5b, stop:1 #354b61);
                border: 1px solid #405873;
                border-radius: 15px;
            }
            #brandMark {
                background: #d8b879;
                color: #17283f;
                border: 2px solid #f0dfb8;
                border-radius: 24px;
                min-width: 48px;
                max-width: 48px;
                min-height: 48px;
                max-height: 48px;
                font-size: 15pt;
                font-weight: 800;
            }
            #eyebrow {
                color: #e0c58e;
                font-size: 8pt;
                font-weight: 800;
                letter-spacing: 2px;
            }
            #appTitle {
                color: #fffaf0;
                font-size: 21pt;
                font-weight: 700;
            }
            #appSubtitle {
                color: #d7dfeb;
                font-size: 10pt;
                font-weight: 600;
            }
            #bannerNote {
                color: #f4ead6;
                font-size: 10pt;
                font-weight: 600;
            }
            QTabWidget::pane {
                background: #ffffff;
                border: 1px solid #e0e4ea;
                border-radius: 14px;
                left: -1px;
            }
            QTabBar::tab {
                background: transparent;
                color: #637187;
                text-align: left;
                min-width: 150px;
                padding: 16px 18px;
                margin: 4px 8px 4px 0;
                border: 0;
                border-left: 3px solid transparent;
                border-radius: 8px;
                font-size: 10pt;
                font-weight: 650;
            }
            QTabBar::tab:selected {
                background: #eaf1f8;
                color: #1e4268;
                border-left: 3px solid #c49b55;
            }
            QTabBar::tab:hover:!selected {
                background: #edf0f4;
                color: #263d59;
            }
            QLabel { color: #344256; }
            QLabel[heading="true"] {
                color: #1d2e43;
                font-size: 17pt;
                font-weight: 700;
            }
            QLineEdit, QComboBox {
                background: #ffffff;
                color: #253246;
                border: 1px solid #cfd6df;
                border-radius: 7px;
                padding: 9px 11px;
                selection-background-color: #2c6598;
            }
            QLineEdit:focus, QComboBox:focus {
                border: 1px solid #5785b0;
            }
            QComboBox QAbstractItemView {
                background: #ffffff;
                color: #253246;
                selection-background-color: #e5eef7;
                border: 1px solid #cfd6df;
            }
            QPushButton {
                background: #f4f6f8;
                color: #344256;
                border: 1px solid #d2d9e2;
                border-radius: 8px;
                padding: 9px 15px;
                font-weight: 650;
            }
            QPushButton:hover {
                background: #e9eff5;
                border-color: #aabaca;
            }
            QPushButton:pressed { background: #dce6ef; }
            QPushButton#primaryButton {
                background: #245b87;
                color: white;
                border: 1px solid #245b87;
                padding: 10px 20px;
                font-weight: 750;
            }
            QPushButton#primaryButton:hover {
                background: #316f9f;
                border-color: #316f9f;
            }
            QCheckBox { color: #43536a; spacing: 8px; }
            QTableWidget {
                background: #ffffff;
                alternate-background-color: #f6f8fa;
                color: #29384c;
                gridline-color: #e6eaf0;
                border: 1px solid #dfe4ea;
                border-radius: 9px;
                selection-background-color: #dce9f5;
                selection-color: #1e344b;
            }
            QHeaderView::section {
                background: #eef2f6;
                color: #45566d;
                border: 0;
                border-bottom: 1px solid #d9e0e8;
                padding: 10px 8px;
                font-weight: 750;
            }
            QTableWidget::item { padding: 6px; }
            QStatusBar {
                background: #f4f5f7;
                color: #66758a;
                border-top: 1px solid #e0e4ea;
            }
            QScrollBar:vertical {
                background: #f4f5f7;
                width: 11px;
                margin: 2px;
            }
            QScrollBar::handle:vertical {
                background: #c4ccd6;
                min-height: 28px;
                border-radius: 5px;
            }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
                height: 0;
            }
            QMessageBox { background: #ffffff; }
        """

    def build_upload_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)

        heading = QLabel("Bring your family's schedules together")
        heading.setStyleSheet("font-size: 21px; font-weight: 700; color: #20364f;")
        layout.addWidget(heading)

        explanation = QLabel(
            "Add school calendars, work rosters, activity schedules, and other family documents. "
            "Review extracted events before adding them to your calendar.\n"
            "Files are processed locally on this computer."
        )
        explanation.setWordWrap(True)
        explanation.setStyleSheet("color: #65748a; font-size: 10pt;")
        layout.addWidget(explanation)

        formats = QLabel("SUPPORTED FORMATS   PDF  ·  DOCX  ·  XLSX  ·  XLS  ·  CSV  ·  JPG  ·  JPEG  ·  PNG")
        formats.setStyleSheet(
            "background: #f3f6f9; color: #52657b; border: 1px solid #e1e7ed; "
            "border-radius: 7px; padding: 10px 12px; font-size: 9pt; font-weight: 650;"
        )
        layout.addWidget(formats)

        self.file_list = QTableWidget(0, 2)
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

        self.event_table = QTableWidget(0, 10)
        self.event_table.setHorizontalHeaderLabels(
            [
                "Approved", "Title", "Start date", "End date", "Start time",
                "End time", "All day", "Location", "Category", "Warnings",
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
        self.calendar_selector.addItem("One combined calendar", "combined")

        for calendar in self.settings.get("calendars", []):
            self.calendar_selector.addItem(calendar["name"], calendar["name"])

        self.calendar_selector.addItem(
            "Separate file for each calendar",
            "separate",
        )

        self.export_filtered = QCheckBox(
            "Export only events matching the current Review filters"
        )
        self.export_filtered.setChecked(True)

        layout.addWidget(QLabel("Calendar output:"))
        layout.addWidget(self.calendar_selector)
        layout.addWidget(self.export_filtered)

        export_ics = QPushButton("Export .ics calendar")
        export_ics.setObjectName("primaryButton")
        export_csv = QPushButton("Export CSV backup")
        export_ics.clicked.connect(self.export_calendar)
        export_csv.clicked.connect(self.export_backup)

        layout.addWidget(export_ics)
        layout.addWidget(export_csv)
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

        layout.addWidget(QLabel("Default timezone"))
        layout.addWidget(self.timezone_box)
        layout.addWidget(QLabel("Preferred numeric date format"))
        layout.addWidget(self.date_format_box)
        layout.addWidget(QLabel("Optional custom Tesseract OCR path"))
        layout.addWidget(self.tesseract_path)
        layout.addWidget(QLabel("Folder for generated .ics and .csv files"))
        layout.addLayout(export_dir_row)

        save = QPushButton("Save settings")
        save.clicked.connect(self.save_settings)
        layout.addWidget(save)
        layout.addStretch()

        return page

    def choose_export_directory(self) -> None:
        folder = QFileDialog.getExistingDirectory(
            self,
            "Choose export folder",
            self.export_dir_box.text() or str(EXPORT_DIR),
        )
        if folder:
            self.export_dir_box.setText(folder)

    def choose_files(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(
            self,
            "Select calendar documents",
            "",
            "Calendar documents (*.pdf *.docx *.xlsx *.xls *.csv *.jpg *.jpeg *.png)",
        )

        for file_name in files:
            row = self.file_list.rowCount()
            self.file_list.insertRow(row)
            self.file_list.setItem(row, 0, QTableWidgetItem(file_name))
            self.file_list.setItem(row, 1, QTableWidgetItem("Ready"))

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

    def extraction_finished(self, events: list[ExtractedEvent]) -> None:
        self.events.extend(events)
        self.refresh_event_table()
        self.statusBar().showMessage(
            f"Extracted {len(events)} candidate events."
        )

        QMessageBox.information(
            self,
            "Extraction complete",
            f"{len(events)} candidate events were found.\n\n"
            "Review all events before exporting.",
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

        if review_only and not event.needs_review:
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
            ]

            for column, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                item.setData(Qt.ItemDataRole.UserRole, event.id)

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

    def export_calendar(self) -> None:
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
        export_ics(approved, output, timezone_name, calendar_name)

        QMessageBox.information(
            self,
            "Export complete",
            f"Calendar saved to:\n{output}",
        )

    def export_backup(self) -> None:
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

        QMessageBox.information(
            self,
            "Settings saved",
            "Your preferences were saved.",
        )
