from __future__ import annotations

from pathlib import Path
from typing import Optional

import base64
import json
import uuid
from datetime import datetime

from PySide6.QtCore import QByteArray, QEvent, QPointF, QRect, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import (
    QBrush, QColor, QDesktopServices, QFont, QFontMetrics, QIcon, QImage, QLinearGradient,
    QPainter, QPainterPath, QPen, QPixmap,
)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
    QMainWindow, QMessageBox, QProgressBar, QPushButton, QScrollArea,
    QStackedWidget, QStatusBar, QTableWidget, QTableWidgetItem, QVBoxLayout,
    QWidget,
)

from app.models import EventCategory, ExtractedEvent
from app.resources import get_resource_path
from app.settings import APP_DIR, AppSettings, EXPORT_DIR
from app.extraction.date_parser import parse_date, parse_time
from app.extraction.document_reader import read_document
from app.extraction.event_extractor import extract_events
from app.extraction.duplicates import find_duplicates
from app.export.ics_exporter import export_ics
from app.export.csv_exporter import export_csv
from app.ui.title_bar import FramelessResizer, TitleBar, enable_windows_shadow


# ---------------------------------------------------------------- theme widgets
TAGLINE = "Precision Scheduling,\nSimplified"
SUBTITLE = "Professional schedule-to-calendar conversion"
HISTORY_DIR = APP_DIR / "history"
HISTORY_LIMIT = 20
INPUT_EXTENSIONS = (".pdf", ".docx", ".xlsx", ".xls", ".csv",
                    ".jpg", ".jpeg", ".png", ".tif", ".tiff")

ICONS = {
    "home": '<path d="M3 11.5 12 4l9 7.5V21h-6v-6H9v6H3z" fill="{c}"/>',
    "camera": '<path d="M3 7h4l2-3h6l2 3h4v13H3z M12 9.5a4 4 0 1 0 .01 0z" fill="{c}" fill-rule="evenodd"/>',
    "review": '<rect x="4" y="4" width="16" height="17" rx="2" fill="{c}"/><rect x="8" y="2" width="8" height="4" rx="1" fill="{c}"/><path d="m7.5 13 3 3 6-6" stroke="#0b3470" stroke-width="2.4" fill="none"/>',
    "export": '<path d="M9 3h6v8h4l-7 7-7-7h4z M4 19h16v3H4z" fill="{c}"/>',
    "settings": '<circle cx="12" cy="12" r="6" fill="none" stroke="{c}" stroke-width="4"/><path d="M12 2v4M12 18v4M2 12h4M18 12h4M5 5l3 3M16 16l3 3M19 5l-3 3M8 16l-3 3" stroke="{c}" stroke-width="2.6"/>',
    "help": '<circle cx="12" cy="12" r="10" fill="{c}"/><path d="M9 9.5a3 3 0 1 1 4.5 2.6c-1 .6-1.5 1-1.5 2.2" stroke="#0b3470" stroke-width="2.4" fill="none"/><circle cx="12" cy="17.6" r="1.4" fill="#0b3470"/>',
    "about": '<circle cx="12" cy="12" r="10" fill="{c}"/><circle cx="12" cy="7.4" r="1.5" fill="#0b3470"/><path d="M12 10.5v7" stroke="#0b3470" stroke-width="2.6"/>',
    "cloud": '<path d="M6.5 18C3.5 18 2 16 2 13.800 2 11.500 3.700 9.800 6 9.700 6.600 6.400 9 4.500 12 4.500s5.500 2 6 5.200c2.300.100 4 1.800 4 4.100S20.500 18 17.500 18" fill="none" stroke="#2f9bff" stroke-width="1.500" stroke-linecap="round"/><path d="M12 19.500V10.500m-3.200 3L12 10.200l3.200 3.300" fill="none" stroke="#ffe3a3" stroke-width="1.500" stroke-linecap="round"/>',
    "clock": '<circle cx="12" cy="12" r="9.500" fill="none" stroke="#f6c66a" stroke-width="2"/><path d="M12 6.500V12h4.500" fill="none" stroke="#f6c66a" stroke-width="2"/>',
    "done": '<circle cx="12" cy="12" r="11" fill="#4cc352"/><path d="m6.500 12.500 3.500 3.500 7.500-7.500" fill="none" stroke="#fff" stroke-width="2.600"/>',
    "folder": '<path d="M2 5h7l2 2.500h9V19H2z" fill="{c}"/>',
    "rocket": '<path d="M21 3c-6 0-10 3-12.500 8L5 12l3 2 2 3 1 3.500 2.500-4C19 14 21 9 21 3z" fill="#3d97ff"/><circle cx="15.500" cy="8.500" r="2" fill="#fff"/><path d="M7 15c-3 1-4 4-4 6 2 0 5-1 6-4z" fill="#ffb43d"/>',
    "calendar": '<rect x="3" y="4" width="18" height="17" rx="2" fill="#3d8bff"/><path d="M8 2v5M16 2v5" stroke="#bcd8ff" stroke-width="2.200"/><path d="M6 12h3M10.500 12h3M15 12h3M6 16.500h3M10.500 16.500h3M15 16.500h3" stroke="#fff" stroke-width="2.200"/>',
    "shield": '<path d="M12 2 21 5v7c0 5-4 8.500-9 10-5-1.500-9-5-9-10V5z" fill="#2fbf8f"/><path d="m7.500 12 3 3 6-6" fill="none" stroke="#fff" stroke-width="2.400"/>',
    "star": '<path d="m12 2 3 6.500 7 .900-5 5 1.300 7L12 18l-6.300 3.400 1.300-7-5-5 7-.900z" fill="#ffc94a"/>',
}


def svg_pixmap(name: str, size: int, color: str = "#8ec5ff") -> QPixmap:
    body = ICONS[name].replace("{c}", color)
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">{body}</svg>'
    pixmap = QPixmap(size * 2, size * 2)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    QSvgRenderer(QByteArray(svg.encode())).render(painter)
    painter.end()
    pixmap.setDevicePixelRatio(2)
    return pixmap


def icon_label(name: str, size: int) -> QLabel:
    label = QLabel()
    label.setPixmap(svg_pixmap(name, size))
    label.setFixedSize(size, size)
    return label


def text_label(text: str, name: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName(name)
    return label


def art(data: str) -> QPixmap:
    pixmap = QPixmap()
    pixmap.loadFromData(base64.b64decode(data))
    return pixmap


def faded(pixmap: QPixmap, left: float, edge: float) -> QPixmap:
    """Blend a picture's edges into the background."""
    image = pixmap.toImage().convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
    painter = QPainter(image)
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
    for start, end, fraction in (
        (QPointF(0, 0), QPointF(image.width(), 0), left),
        (QPointF(image.width(), 0), QPointF(0, 0), edge),
        (QPointF(0, image.height()), QPointF(0, 0), edge),
        (QPointF(0, 0), QPointF(0, image.height()), edge),
    ):
        gradient = QLinearGradient(start, end)
        gradient.setColorAt(0, QColor(0, 0, 0, 0))
        gradient.setColorAt(max(fraction, 0.001), QColor(0, 0, 0, 255))
        painter.fillRect(image.rect(), gradient)
    painter.end()
    return QPixmap.fromImage(image)


class Backdrop(QWidget):
    """Deep blue background with the blue and gold waves along the bottom."""

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        width, height = self.width(), self.height()
        base = QLinearGradient(0, 0, width, height)
        base.setColorAt(0, QColor("#08142b"))
        base.setColorAt(1, QColor("#0a1c40"))
        painter.fillRect(self.rect(), base)

        for color, lift, thickness in (
            ("#1f7dff", 0, 2.5), ("#ffc56b", -9, 1.8), ("#2457c9", 8, 1.2),
        ):
            path = QPainterPath(QPointF(0, height - 34 - lift))
            path.cubicTo(width * 0.2, height - lift + 2, width * 0.35,
                         height - 30 - lift, width * 0.55, height - 14 - lift)
            path.cubicTo(width * 0.75, height + 2 - lift, width * 0.9,
                         height - 16 - lift, width, height - 36 - lift)
            glow = QColor(color)
            glow.setAlpha(55)
            painter.setPen(QPen(glow, thickness * 4))
            painter.drawPath(path)
            painter.setPen(QPen(QColor(color), thickness))
            painter.drawPath(path)


class Header(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setFixedHeight(150)
        self.banner = faded(art(BANNER_ART), 0.3, 0.04)
        self.logo = faded(art(LOGO_ART), 0.1, 0.1)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        width = round(self.banner.width() * self.height() / self.banner.height())
        painter.drawPixmap(QRect(self.width() - width, 0, width, self.height()), self.banner)
        painter.drawPixmap(QRect(38, 6, 136, 136), self.logo)

        font = QFont("Segoe UI")
        font.setPixelSize(38 if self.width() >= 1200 else 32)
        font.setBold(True)
        painter.setFont(font)
        first = "Family Calendar "
        painter.setPen(QColor("#ffffff"))
        painter.drawText(214, 72, first)
        painter.setPen(QColor("#f6c66a"))
        painter.drawText(214 + QFontMetrics(font).horizontalAdvance(first), 72, "Converter")

        font.setPixelSize(18)
        font.setBold(False)
        font.setItalic(True)
        painter.setFont(font)
        painter.setPen(QColor("#d5e2f5"))
        painter.drawText(215, 108, SUBTITLE)


class DropZone(QFrame):
    clicked = Signal()
    dropped = Signal(list)

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("dropZone")
        self.setAcceptDrops(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(190)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(28, 18, 28, 18)
        centre = QVBoxLayout()
        centre.setSpacing(4)
        centre.addStretch()
        for widget in (
            icon_label("cloud", 84),
            text_label("Drop your file here", "dropTitle"),
            text_label("or click to browse", "link"),
        ):
            centre.addWidget(widget, 0, Qt.AlignmentFlag.AlignHCenter)
        centre.addStretch()
        layout.addLayout(centre, 1)

        divider = QFrame()
        divider.setObjectName("divider")
        divider.setFixedWidth(1)
        layout.addWidget(divider)

        side = QVBoxLayout()
        side.setContentsMargins(26, 0, 0, 0)
        side.addStretch()
        side.addWidget(QLabel("Supported formats:"))
        badges = QHBoxLayout()
        badges.setSpacing(14)
        for name, color in (("JPG", "#1677ee"), ("PNG", "#1fae68"),
                            ("PDF", "#e0434a"), ("TIFF", "#6a3fd1")):
            badge = QLabel(name)
            badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
            badge.setFixedSize(46, 56)
            badge.setStyleSheet(
                f"background:{color}; color:white; font-weight:700;"
                "border-radius:6px; border-top-right-radius:16px;"
            )
            badges.addWidget(badge)
        badges.addStretch()
        side.addLayout(badges)
        side.addWidget(text_label("Also Word, Excel and CSV.\nClear, high-quality files work best.", "hint"))
        side.addStretch()
        layout.addLayout(side)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()

    def dragEnterEvent(self, event) -> None:
        if dropped_files(event.mimeData()):
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        files = dropped_files(event.mimeData())
        if files:
            event.acceptProposedAction()
            self.dropped.emit(files)


def dropped_files(mime) -> list[str]:
    return [
        url.toLocalFile() for url in mime.urls()
        if url.isLocalFile() and Path(url.toLocalFile()).suffix.lower() in INPUT_EXTENSIONS
    ]


# ------------------------------------------------------------- recent activity
def load_history() -> list[dict]:
    try:
        entries = json.loads((HISTORY_DIR / "index.json").read_text(encoding="utf-8"))
        return [entry for entry in entries if isinstance(entry, dict)]
    except (OSError, ValueError, TypeError):
        return []


def add_history(files: list[Path], events: list[ExtractedEvent]) -> None:
    """Remember an extraction on this computer so it can be reopened."""
    try:
        HISTORY_DIR.mkdir(parents=True, exist_ok=True)
        key = uuid.uuid4().hex
        (HISTORY_DIR / f"{key}.json").write_text(
            json.dumps([event.to_dict() for event in events]), encoding="utf-8")
        picture = QImage(str(files[0]))
        if not picture.isNull():
            picture.scaled(
                104, 62, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            ).copy(0, 0, 104, 62).save(str(HISTORY_DIR / f"{key}.png"))
        name = files[0].name + (f" and {len(files) - 1} more" if len(files) > 1 else "")
        entries = [{"key": key, "name": name, "count": len(events),
                    "when": datetime.now().isoformat(timespec="seconds")}] + load_history()
        for old in entries[HISTORY_LIMIT:]:
            for path in HISTORY_DIR.glob(f"{old.get('key')}.*"):
                path.unlink()
        (HISTORY_DIR / "index.json").write_text(
            json.dumps(entries[:HISTORY_LIMIT]), encoding="utf-8")
    except OSError:
        pass  # history is a convenience; never lose an extraction over it


def time_ago(stamp: str) -> str:
    try:
        seconds = (datetime.now() - datetime.fromisoformat(stamp)).total_seconds()
    except ValueError:
        return ""
    for size, unit in ((86400, "day"), (3600, "hour"), (60, "min")):
        if seconds >= size:
            amount = int(seconds // size)
            plural = "s" if amount > 1 and unit != "min" else ""
            return f"{amount} {unit}{plural} ago"
    return "just now"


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
        self.resize(1440, 860)
        self.setMinimumSize(1080, 700)
        self.setAcceptDrops(True)
        self.show_all_history = False
        self.setStatusBar(QStatusBar())
        self.setStyleSheet(self.premium_stylesheet())

        shell = Backdrop()
        shell_layout = QVBoxLayout(shell)
        shell_layout.setContentsMargins(0, 0, 0, 42)
        shell_layout.setSpacing(6)
        shell_layout.addWidget(Header())

        body = QHBoxLayout()
        body.setContentsMargins(18, 0, 18, 0)
        body.setSpacing(18)
        sidebar = QVBoxLayout()
        sidebar.setSpacing(6)
        self.pages = QStackedWidget()
        self.nav_buttons: dict[str, QPushButton] = {}

        for key, label, icon, page in (
            ("home", "Home", "home", self.build_home_page()),
            ("extract", "Extract Schedule", "camera", self.build_upload_page()),
            ("review", "Review Events", "review", self.build_review_page()),
            ("export", "Export Calendar", "export", self.build_export_page()),
            ("settings", "Settings", "settings", self.build_settings_page()),
            ("help", "Help & Support", "help", self.build_help_page()),
            ("about", "About", "about", self.build_about_page()),
        ):
            button = QPushButton("   " + label.replace("&", "&&"))
            button.setObjectName("navButton")
            button.setIcon(QIcon(svg_pixmap(icon, 26)))
            button.setIconSize(button.iconSize() * 1.5)
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda _=False, k=key: self.show_page(k))
            sidebar.addWidget(button)
            self.nav_buttons[key] = button
            page.setProperty("key", key)
            self.pages.addWidget(page)

        sidebar.addStretch()
        tagline = text_label(TAGLINE, "tagline")
        tagline.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sidebar.addWidget(tagline)
        sidebar.addStretch()
        side_widget = QWidget()
        side_widget.setFixedWidth(232)
        side_widget.setLayout(sidebar)
        body.addWidget(side_widget)
        body.addWidget(self.pages, 1)
        shell_layout.addLayout(body, 1)
        self.setCentralWidget(shell)
        self.show_page("home")

        self.history_timer = QTimer(self)      # keeps "2 min ago" current
        self.history_timer.timeout.connect(self.refresh_history)
        self.history_timer.start(60_000)
        enable_windows_shadow(self)

    def changeEvent(self, event) -> None:  # noqa: N802 (Qt name)
        if event.type() in (QEvent.Type.WindowStateChange, QEvent.Type.ActivationChange):
            self.title_bar.update_state()
        super().changeEvent(event)

    def show_page(self, key: str) -> None:
        for name, button in self.nav_buttons.items():
            button.setChecked(name == key)
        for index in range(self.pages.count()):
            if self.pages.widget(index).property("key") == key:
                self.pages.setCurrentIndex(index)
        if key == "home":
            self.refresh_history()

    def dragEnterEvent(self, event) -> None:
        if dropped_files(event.mimeData()):
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        files = dropped_files(event.mimeData())
        if files:
            event.acceptProposedAction()
            self.add_paths(files)

    def build_home_page(self) -> QWidget:
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 6, 0)
        layout.setSpacing(14)

        zone = DropZone()
        zone.clicked.connect(self.choose_files)
        zone.dropped.connect(self.add_paths)
        zone.setMaximumHeight(250)
        layout.addWidget(zone, 1)

        card = QFrame()
        card.setObjectName("card")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(20, 12, 20, 12)
        title_row = QHBoxLayout()
        title_row.addWidget(icon_label("clock", 28))
        title_row.addWidget(text_label("Recent Activity", "cardTitle"))
        title_row.addStretch()
        self.view_all = QPushButton("View All \u2192")
        self.view_all.setObjectName("linkButton")
        self.view_all.clicked.connect(self.toggle_history)
        title_row.addWidget(self.view_all)
        card_layout.addLayout(title_row)
        self.history_layout = QVBoxLayout()
        self.history_layout.setSpacing(0)
        card_layout.addLayout(self.history_layout)
        layout.addWidget(card)

        features = QHBoxLayout()
        for index, (icon, label) in enumerate((
            ("rocket", "Fast && Accurate\nExtraction"),
            ("calendar", "Smart Calendar\nIntegration"),
            ("shield", "Privacy Focused\n&& Secure"),
            ("star", "Premium Quality\nResults"),
        )):
            if index:
                divider = QFrame()
                divider.setObjectName("divider")
                divider.setFixedWidth(1)
                features.addWidget(divider)
            features.addStretch()
            features.addWidget(icon_label(icon, 42))
            features.addWidget(QLabel(label.replace("&&", "&")))
            features.addStretch()
        layout.addLayout(features)
        layout.addStretch()

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(content)
        return scroll

    def toggle_history(self) -> None:
        self.show_all_history = not self.show_all_history
        self.refresh_history()

    def refresh_history(self) -> None:
        while self.history_layout.count():
            widget = self.history_layout.takeAt(0).widget()
            if widget:
                widget.hide()
                widget.deleteLater()

        entries = load_history()
        self.view_all.setVisible(len(entries) > 3)
        self.view_all.setText("Show Less" if self.show_all_history else "View All \u2192")

        if not entries:
            empty = text_label("Your processed files will appear here.", "hint")
            empty.setMinimumHeight(90)
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.history_layout.addWidget(empty)
            return

        for entry in entries if self.show_all_history else entries[:3]:
            row = QFrame()
            row.setObjectName("historyRow")
            layout = QHBoxLayout(row)
            layout.setContentsMargins(0, 7, 0, 7)
            layout.setSpacing(18)
            thumbnail = QLabel(Path(entry.get("name", "")).suffix[1:5].upper() or "FILE")
            thumbnail.setObjectName("thumbnail")
            thumbnail.setFixedSize(104, 62)
            thumbnail.setAlignment(Qt.AlignmentFlag.AlignCenter)
            picture = QPixmap(str(HISTORY_DIR / f"{entry.get('key')}.png"))
            if not picture.isNull():
                thumbnail.setPixmap(picture)
            layout.addWidget(thumbnail)
            layout.addWidget(icon_label("done", 34))
            words = QVBoxLayout()
            words.setSpacing(1)
            name = QLabel(entry.get("name", "Schedule"))
            name.setTextFormat(Qt.TextFormat.PlainText)
            words.addWidget(name)
            words.addWidget(text_label(
                f"{entry.get('count', 0)} events extracted  \u2022  {time_ago(entry.get('when', ''))}",
                "hint"))
            layout.addLayout(words, 1)
            open_button = QPushButton("  Open")
            open_button.setIcon(QIcon(svg_pixmap("folder", 18, "#cfe4ff")))
            open_button.clicked.connect(
                lambda _=False, k=entry.get("key"): self.open_history(k))
            layout.addWidget(open_button)
            self.history_layout.addWidget(row)

    def open_history(self, key: str) -> None:
        try:
            stored = json.loads((HISTORY_DIR / f"{key}.json").read_text(encoding="utf-8"))
            events = [ExtractedEvent.from_dict(item) for item in stored]
        except (OSError, ValueError, TypeError):
            QMessageBox.warning(self, "Cannot open", "This saved result is no longer available.")
            return

        # Events already in the review list keep any edits made to them.
        known = {event.id for event in self.events}
        self.events.extend(event for event in events if event.id not in known)
        self.refresh_event_table()
        self.show_page("review")

    def build_help_page(self) -> QWidget:
        return self.build_text_page("Help && Support", (
            "<h3>Getting started</h3><ol>"
            "<li>Drop a file on the Home screen, or click to browse.</li>"
            "<li>Press <b>Extract events</b>.</li>"
            "<li>Check every event on <b>Review Events</b>, especially rows shown in red or amber "
            "(low confidence) and those with warnings.</li>"
            "<li>Export an .ics file and import it into your calendar.</li></ol>"
            "<h3>Staff schedules</h3><p>Enter the names on your schedule under <b>Settings</b>, "
            "one spelling per person. Use the original picture, upright, with at least one "
            "cell showing the month.</p>"
        ))

    def build_about_page(self) -> QWidget:
        return self.build_text_page("About", (
            "<h3>Family Calendar Converter</h3><p>Version 1.2</p>"
            "<p>Your documents are processed on this computer and are not uploaded. "
            "Recent results are also stored on this computer, in your "
            "FamilyCalendarConverter folder.</p>"
        ))

    def build_text_page(self, title: str, html: str) -> QWidget:
        page = QFrame()
        page.setObjectName("card")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(26, 20, 26, 20)
        layout.addWidget(text_label(title.replace("&&", "&"), "cardTitle"))
        body = QLabel(html)
        body.setWordWrap(True)
        layout.addWidget(body)
        layout.addStretch()
        return page


    @staticmethod
    def premium_stylesheet() -> str:
        return """
            QWidget { color: #eaf2ff; font-family: "Segoe UI"; font-size: 10.5pt; }
            QMainWindow, QMessageBox, QDialog, QFileDialog { background: #0a1730; }
            QLabel { background: transparent; }
            QStackedWidget, QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; border: 0; }
            #card { background: rgba(21, 43, 88, 0.82); border: 1px solid #2b4a85; border-radius: 16px; }
            #cardTitle { font-size: 17pt; font-weight: 700; }
            #dropZone { background: rgba(14, 34, 74, 0.85); border: 2px dashed #2f6fd6; border-radius: 16px; }
            #dropZone:hover { background: rgba(24, 56, 112, 0.9); border-color: #4aa3ff; }
            #dropTitle { font-size: 19pt; font-weight: 700; }
            #link { color: #39c0ff; font-size: 12pt; }
            #hint { color: #9fb6da; font-size: 9.5pt; }
            #divider { background: #2f5190; border: 0; }
            #historyRow { border: 0; border-top: 1px solid #25427a; }
            #thumbnail { background: #17356b; border: 1px solid #3a5d9c; border-radius: 4px; color: #bcd4ff; font-weight: 700; }
            #tagline { color: #f6d9a0; font-family: "Segoe UI Semilight", "Segoe UI"; font-size: 13pt; letter-spacing: 1px; }
            QPushButton#navButton { background: rgba(17, 38, 78, 0.55); border: 1px solid transparent; border-radius: 10px; text-align: left; padding: 14px 18px; font-size: 11pt; }
            QPushButton#navButton:hover { background: #17356b; }
            QPushButton#navButton:checked { background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #0a7cf5, stop:1 #07409c); border: 1px solid #45b4ff; font-weight: 700; }
            QPushButton { background: #152f61; color: #e4efff; border: 1px solid #3a5d9c; border-radius: 8px; padding: 9px 16px; font-weight: 600; }
            QPushButton:hover { background: #1d3f7e; border-color: #5b93e0; }
            QPushButton:pressed { background: #10264f; }
            QPushButton:disabled { color: #7388ac; border-color: #29416d; }
            QPushButton#primaryButton { background: #1678e8; border-color: #4aa3ff; color: white; padding: 10px 22px; font-weight: 700; }
            QPushButton#primaryButton:hover { background: #2a8cfa; }
            QPushButton#linkButton { background: transparent; border: 0; color: #39c0ff; }
            QLineEdit, QComboBox { background: #0c1d3d; border: 1px solid #34548e; border-radius: 7px; padding: 8px 11px; selection-background-color: #2867b7; }
            QLineEdit:focus, QComboBox:focus { border-color: #5aa5ff; }
            QComboBox QAbstractItemView { background: #10254b; selection-background-color: #245b9e; border: 1px solid #34548e; }
            QCheckBox { spacing: 8px; }
            QTableWidget { background: #0c1d3d; alternate-background-color: #102448; gridline-color: #27447a; border: 1px solid #2b4a85; border-radius: 10px; selection-background-color: #1d5aa8; selection-color: white; }
            QHeaderView::section, QTableCornerButton::section { background: #17356b; color: #c3d8fb; border: 0; border-bottom: 1px solid #3a5d9c; padding: 9px 8px; font-weight: 700; }
            QProgressBar { background: #0c1d3d; border: 1px solid #34548e; border-radius: 4px; max-height: 8px; }
            QProgressBar::chunk { background: #2f9bff; }
            QStatusBar { background: #08142b; color: #9fb6da; }
            #titleBar { background: #08142b; border-bottom: 1px solid #1a2f5c; }
            #titleBar QLabel { background: transparent; }
            #titleText { color: #c3d8fb; font-size: 9pt; font-weight: 600; }
            #titleText[active="false"] { color: #5f7499; }
            QScrollBar:vertical { background: transparent; width: 11px; margin: 2px; }
            QScrollBar::handle:vertical { background: #34548e; min-height: 28px; border-radius: 4px; }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
            QScrollBar:horizontal { background: transparent; height: 11px; margin: 2px; }
            QScrollBar::handle:horizontal { background: #34548e; min-width: 28px; border-radius: 4px; }
            QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
            QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
        """

    def build_upload_page(self) -> QWidget:
        page = QFrame()
        page.setObjectName("card")
        layout = QVBoxLayout(page)

        heading = QLabel("Add school calendars, schedules, and family documents")
        heading.setStyleSheet("font-size: 20px; font-weight: 600;")
        layout.addWidget(heading)

        explanation = QLabel(
            "Supported files: PDF, scanned PDF, DOCX, XLSX, XLS, CSV, JPG, PNG, and TIFF.\n"
            "Your documents stay on this computer."
        )
        explanation.setWordWrap(True)
        layout.addWidget(explanation)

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

        self.extract_button = extract
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 0)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.hide()
        layout.addWidget(self.progress_bar)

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
        page = QFrame()
        page.setObjectName("card")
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
        layout.addLayout(controls)
        layout.addWidget(self.review_filter)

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
        self.event_table.setColumnWidth(1, 250)
        self.event_table.itemChanged.connect(self.on_event_table_changed)
        layout.addWidget(self.event_table)

        actions = QHBoxLayout()
        more_actions = QHBoxLayout()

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

        for button in (add_event, delete_event, keep_shown, delete_shown):
            actions.addWidget(button)
        for button in (undo_delete, approve_all, unapprove_all, find_duplicates):
            more_actions.addWidget(button)

        actions.addStretch()
        more_actions.addStretch()
        layout.addLayout(actions)
        layout.addLayout(more_actions)

        return page

    def build_export_page(self) -> QWidget:
        page = QFrame()
        page.setObjectName("card")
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
        open_folder = QPushButton("Open export folder")
        export_ics.clicked.connect(self.export_calendar)
        export_csv.clicked.connect(self.export_backup)
        open_folder.clicked.connect(self.open_export_folder)

        layout.addWidget(export_ics)
        layout.addWidget(export_csv)
        layout.addWidget(open_folder)
        layout.addStretch()

        return page

    def build_settings_page(self) -> QWidget:
        page = QFrame()
        page.setObjectName("card")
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

        layout.addWidget(QLabel("Staff names (for staff schedule pictures)"))
        layout.addWidget(self.staff_names)
        layout.addWidget(QLabel("Default timezone"))
        layout.addWidget(self.timezone_box)
        layout.addWidget(QLabel("Preferred numeric date format"))
        layout.addWidget(self.date_format_box)
        layout.addWidget(QLabel("Optional custom Tesseract OCR path"))
        layout.addWidget(self.tesseract_path)
        layout.addWidget(QLabel("Folder for generated .ics and .csv files"))
        layout.addLayout(export_dir_row)

        self.calendar_list = QLineEdit(", ".join(
            calendar["name"] if isinstance(calendar, dict) else str(calendar)
            for calendar in self.settings.get("calendars", [])
        ))
        self.calendar_list.setPlaceholderText("Calendars you sort events into, separated by commas")
        self.default_calendar = QLineEdit(self.settings.get("default_calendar_name", "Family"))
        layout.addWidget(QLabel("Calendars (type a name in an event's Calendar column to use it)"))
        layout.addWidget(self.calendar_list)
        layout.addWidget(QLabel("Calendar for new events"))
        layout.addWidget(self.default_calendar)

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
            self.settings.get("last_open_dir", ""),
            "Calendar documents (" + " ".join(f"*{e}" for e in INPUT_EXTENSIONS) + ")",
        )

        if files:
            self.settings.set("last_open_dir", str(Path(files[0]).parent))
            self.add_paths(files)

    def add_paths(self, files: list[str]) -> None:
        existing = {
            self.file_list.item(row, 0).text()
            for row in range(self.file_list.rowCount())
        }
        for file_name in files:
            if file_name in existing or Path(file_name).suffix.lower() not in INPUT_EXTENSIONS:
                continue  # already listed, or not a supported type
            existing.add(file_name)
            row = self.file_list.rowCount()
            self.file_list.insertRow(row)
            self.file_list.setItem(row, 0, QTableWidgetItem(file_name))
            self.file_list.setItem(row, 1, QTableWidgetItem("Ready"))

        self.show_page("extract")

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

        if self.worker and self.worker.isRunning():
            return

        self.extract_button.setEnabled(False)
        self.progress_bar.show()
        self.statusBar().showMessage("Extracting events...")
        self.worker = ExtractionWorker(files, self.settings)
        self.worker.progress.connect(self.statusBar().showMessage)
        self.worker.finished.connect(self.extraction_finished)
        self.worker.failed.connect(self.extraction_failed)
        self.worker.start()

    def extraction_finished(self, events: list[ExtractedEvent], problems: list[str]) -> None:
        self.extract_button.setEnabled(True)
        self.progress_bar.hide()
        self.events.extend(events)
        self.refresh_event_table()
        self.refresh_calendar_selector()
        if events and self.worker:
            add_history(self.worker.files, events)
            self.refresh_history()
        self.statusBar().showMessage(
            f"Extracted {len(events)} candidate events."
        )

        low = sum(1 for event in events if event.confidence < 0.6 or event.needs_review)
        message = f"{len(events)} candidate events were found."
        if low:
            message += (
                f"\n\n{low} of them are marked for checking (shown in red or amber). "
                "Tick \"Show only events needing review\" to see just those."
            )
        else:
            message += "\n\nReview all events before exporting."
        if problems:
            message += "\n\nThese files could not be read:\n" + "\n".join(problems)

        (QMessageBox.warning if problems else QMessageBox.information)(
            self,
            "Extraction complete",
            message,
        )
        if events:
            self.show_page("review")

    def extraction_failed(self, message: str) -> None:
        self.extract_button.setEnabled(True)
        self.progress_bar.hide()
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
                tint = QBrush(QColor("#5a1f33"))  # red: check this one
            elif event.confidence < 0.8 or event.needs_review:
                tint = QBrush(QColor("#4a3d14"))  # amber: worth a glance
            else:
                tint = None

            for column, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                item.setData(Qt.ItemDataRole.UserRole, event.id)
                if tint is not None:
                    item.setBackground(tint)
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
            self.refresh_calendar_selector()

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

    def events_for_export(self) -> list[ExtractedEvent]:
        if getattr(self, "export_filtered", None) and self.export_filtered.isChecked():
            return [event for event in self.events if self.event_matches_filters(event)]
        return list(self.events)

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


# ------------------------------------------------------------------- artwork
BANNER_ART = (
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAQDAwMDAgQDAwMEBAQFBgoGBgUFBgwICQcKDgwPDg4MDQ0PERYTDxAVEQ0NExoTFRcY"
    "GRkZDxIbHRsYHRYYGRj/2wBDAQQEBAYFBgsGBgsYEA0QGBgYGBgYGBgYGBgYGBgYGBgYGBgYGBgYGBgYGBgYGBgYGBgYGBgYGBgY"
    "GBgYGBgYGBj/wAARCADHAmUDASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUF"
    "BAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVW"
    "V1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi"
    "4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAEC"
    "AxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVm"
    "Z2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq"
    "8vP09fb3+Pn6/9oADAMBAAIRAxEAPwD5rC4pwWnhKeEr6o86wxVNSKpp4SnhaLjsNVakCVIicVIEp3HYjValC09Y6mWP2ouVykKp"
    "UioQMVMI/apVj4pXGokSLxwKsxLhgSKkSA4zU0cQDjPFQ5msYDltweQpqytlkCrttLCqiMqCPWtK3+zecPlGBXHOvKPQ7YUYy6mP"
    "DYyGQBYyfwrdtdLUbd/3sVvWyWkyDbJEgHXPFSNc6XBKCZQ5HUrXnVMXOTskd0MPGGtzJ/s6YfdiJHsKnh0qcuNybfrW5b39pOw+"
    "zzqPY8VZCiZ9zSKfoa5JYma0asdMaUXqmYgsobcFpSHPYVTa6jWUJJGREOuOtbs1mNzHqKwb8AsVxjFXRlzvUmpHlWgs13YSgwwQ"
    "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"
)
LOGO_ART = (
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAMCAgMCAgMDAwMEAwMEBQgFBQQEBQoHBwYIDAoMDAsKCwsNDhIQDQ4RDgsLEBYQERMU"
    "FRUVDA8XGBYUGBIUFRT/2wBDAQMEBAUEBQkFBQkUDQsNFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQU"
    "FBQUFBQUFBT/wAARCACoAKIDASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUF"
    "BAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVW"
    "V1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi"
    "4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAEC"
    "AxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVm"
    "Z2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq"
    "8vP09fb3+Pn6/9oADAMBAAIRAxEAPwD82qQ9KKaa+xZ4CFzSUUUihDS7c0Yr6H/Yb+A+h/H743rpHih5v+Eb0rTZ9ZvreBij3SRF"
    "FEO4cqGZxkjnAIGCcgUb3IlNQXNJ6HzwYyOcYphGK/VH9or9m74ReK/hP4ok8M+CtN8H6roenS6hYahpaGN28sbjHKM/vFYDHPIP"
    "Oa/LE8gH1Ga3q4adJJzVjystzbC5rCVTCyuk7EdIetOxzSEVx2PZQlFGDSqMmgYgUmlKkGvv79hz9n74c3/wN1j4m+MPDsHi/Vm1"
    "RtMs7HUButrZVVSW2dGY7upzjAxXl37avwg8JeFrXQ/F3hPSovDsepXctld6Va5+zh1Teskak/JkZBA46GvThl9WdGVZLRf5X/I+"
    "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"
)
