"""A title bar drawn inside the window, in the app's own colours.

The standard Windows title bar is removed (frameless window) and replaced by
this one: icon, title, and minimise / maximise / close buttons styled like the
rest of the app. Moving and resizing are still done by Windows itself
(startSystemMove / startSystemResize), so dragging to a screen edge to snap,
and Windows 11 snap layouts from the keyboard, keep working.
"""
from __future__ import annotations

import sys

from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QMouseEvent, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QAbstractButton, QHBoxLayout, QLabel, QWidget

TITLE_BAR_HEIGHT = 40
RESIZE_MARGIN = 6  # pixels at each window edge that start a resize

# Same palette as MainWindow.premium_stylesheet() (the deep-blue redesign).
COLOURS = {
    "bar": "#08142b",
    "glyph": "#c3d8fb",
    "glyph_inactive": "#5f7499",
    "hover": "#17356b",
    "pressed": "#10264f",
    "close_hover": "#c42b1c",
    "close_pressed": "#9b2216",
}


class TitleButton(QAbstractButton):
    """A caption button whose symbol is drawn, so it is sharp at any scale."""

    def __init__(self, kind: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.kind = kind  # "minimize", "maximize", "restore" or "close"
        self.setObjectName(f"{kind}Button")
        self.setFixedSize(46, TITLE_BAR_HEIGHT)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt name)
        return QSize(46, TITLE_BAR_HEIGHT)

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        is_close = self.kind == "close"

        if self.isDown():
            painter.fillRect(self.rect(), QColor(COLOURS["close_pressed" if is_close else "pressed"]))
        elif self.underMouse():
            painter.fillRect(self.rect(), QColor(COLOURS["close_hover" if is_close else "hover"]))

        active = self.window().isActiveWindow()
        colour = "#ffffff" if is_close and (self.underMouse() or self.isDown()) else (
            COLOURS["glyph"] if active else COLOURS["glyph_inactive"]
        )
        pen = QPen(QColor(colour), 1.1)
        pen.setCapStyle(Qt.PenCapStyle.FlatCap)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        cx, cy, s = self.width() / 2, self.height() / 2, 5.0  # 10 px symbols, like Windows
        if self.kind == "minimize":
            painter.drawLine(QPointF(cx - s, cy + 0.5), QPointF(cx + s, cy + 0.5))
        elif self.kind == "maximize":
            painter.drawRoundedRect(QRectF(cx - s, cy - s, 2 * s, 2 * s), 1.5, 1.5)
        elif self.kind == "restore":
            # Front window, plus the corner of the one behind it.
            gap = 2.5
            painter.drawRoundedRect(QRectF(cx - s, cy - s + gap, 2 * s - gap, 2 * s - gap), 1.2, 1.2)
            back = QPainterPath(QPointF(cx - s + gap, cy - s))
            back.lineTo(cx + s - 1.2, cy - s)
            back.quadTo(cx + s, cy - s, cx + s, cy - s + 1.2)
            back.lineTo(cx + s, cy + s - gap)
            painter.drawPath(back)
        else:
            painter.drawLine(QPointF(cx - s, cy - s), QPointF(cx + s, cy + s))
            painter.drawLine(QPointF(cx + s, cy - s), QPointF(cx - s, cy + s))
        painter.end()


class TitleBar(QWidget):
    def __init__(self, window: QWidget, title: str, icon: QIcon) -> None:
        super().__init__(window)
        self.setObjectName("titleBar")
        self.setFixedHeight(TITLE_BAR_HEIGHT)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self._window = window

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 0, 0, 0)
        layout.setSpacing(10)

        self.icon_label = QLabel()
        self.icon_label.setObjectName("titleIcon")
        self.icon_label.setPixmap(icon.pixmap(18, 18))
        self.icon_label.setFixedSize(18, 18)
        self.title_label = QLabel(title)
        self.title_label.setObjectName("titleText")

        self.minimize_button = TitleButton("minimize")
        self.minimize_button.setToolTip("Minimize")
        self.minimize_button.clicked.connect(window.showMinimized)
        self.maximize_button = TitleButton("maximize")
        self.maximize_button.clicked.connect(self.toggle_maximized)
        self.close_button = TitleButton("close")
        self.close_button.setToolTip("Close")
        self.close_button.clicked.connect(window.close)

        layout.addWidget(self.icon_label)
        layout.addWidget(self.title_label)
        layout.addStretch(1)
        for button in (self.minimize_button, self.maximize_button, self.close_button):
            layout.addWidget(button)
        self.update_state()

    def toggle_maximized(self) -> None:
        if self._window.isMaximized():
            self._window.showNormal()
        else:
            self._window.showMaximized()

    def update_state(self) -> None:
        """Swap maximise/restore and dim the symbols when the window is inactive."""
        maximized = self._window.isMaximized()
        self.maximize_button.kind = "restore" if maximized else "maximize"
        self.maximize_button.setToolTip("Restore Down" if maximized else "Maximize")
        active = self._window.isActiveWindow()
        self.title_label.setProperty("active", active)
        self.title_label.style().unpolish(self.title_label)
        self.title_label.style().polish(self.title_label)
        for button in (self.minimize_button, self.maximize_button, self.close_button):
            button.update()

    # Dragging the bar moves the window; double-click maximises or restores.
    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            handle = self._window.windowHandle()
            if handle is not None and handle.startSystemMove():
                event.accept()
                return
            self._drag_from = event.globalPosition().toPoint() - self._window.frameGeometry().topLeft()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        # Fallback for platforms without a native move.
        start = getattr(self, "_drag_from", None)
        if start is not None and event.buttons() & Qt.MouseButton.LeftButton and not self._window.isMaximized():
            self._window.move(event.globalPosition().toPoint() - start)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        self._drag_from = None
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.toggle_maximized()
            event.accept()


def resize_edges(window: QWidget, global_pos: QPoint, margin: int = RESIZE_MARGIN) -> Qt.Edge:
    """Which window edges (if any) the pointer is on, for resizing a frameless window."""
    if window.isMaximized() or window.isFullScreen():
        return Qt.Edge(0)
    rect = window.frameGeometry()
    x, y = global_pos.x(), global_pos.y()
    if not (rect.left() - 1 <= x <= rect.right() + 1 and rect.top() - 1 <= y <= rect.bottom() + 1):
        return Qt.Edge(0)
    edges = Qt.Edge(0)
    if x <= rect.left() + margin:
        edges |= Qt.Edge.LeftEdge
    elif x >= rect.right() - margin:
        edges |= Qt.Edge.RightEdge
    if y <= rect.top() + margin:
        edges |= Qt.Edge.TopEdge
    elif y >= rect.bottom() - margin:
        edges |= Qt.Edge.BottomEdge
    return edges


def cursor_for(edges: Qt.Edge) -> Qt.CursorShape:
    horizontal = bool(edges & (Qt.Edge.LeftEdge | Qt.Edge.RightEdge))
    vertical = bool(edges & (Qt.Edge.TopEdge | Qt.Edge.BottomEdge))
    if horizontal and vertical:
        main_diagonal = (edges & Qt.Edge.LeftEdge and edges & Qt.Edge.TopEdge) or (
            edges & Qt.Edge.RightEdge and edges & Qt.Edge.BottomEdge)
        return Qt.CursorShape.SizeFDiagCursor if main_diagonal else Qt.CursorShape.SizeBDiagCursor
    if horizontal:
        return Qt.CursorShape.SizeHorCursor
    if vertical:
        return Qt.CursorShape.SizeVerCursor
    return Qt.CursorShape.ArrowCursor


class FramelessResizer(QObject):
    """Lets the user resize a frameless window by dragging its edges and corners."""

    def __init__(self, window: QWidget) -> None:
        super().__init__(window)
        self._window = window
        self._cursor_set = False

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        kind = event.type()
        if kind not in (QEvent.Type.MouseMove, QEvent.Type.MouseButtonPress, QEvent.Type.HoverMove):
            return False
        if not isinstance(watched, QWidget) or watched.window() is not self._window:
            return False
        point = event.globalPosition().toPoint() if hasattr(event, "globalPosition") else None
        if point is None:
            return False
        if kind == QEvent.Type.MouseMove and event.buttons() != Qt.MouseButton.NoButton:
            return False  # a drag already in progress (text selection, table, ...)
        edges = resize_edges(self._window, point)
        if kind == QEvent.Type.MouseButtonPress:
            if edges and event.button() == Qt.MouseButton.LeftButton:
                handle = self._window.windowHandle()
                if handle is not None and handle.startSystemResize(edges):
                    return True
            return False
        if edges:
            self._window.setCursor(cursor_for(edges))
            self._cursor_set = True
        elif self._cursor_set:
            self._window.unsetCursor()
            self._cursor_set = False
        return False


def enable_windows_shadow(window: QWidget) -> None:
    """Keep the Windows drop shadow and, on Windows 11, rounded corners.

    A frameless window loses both by default. Best effort: does nothing on
    other systems or if the Windows calls are unavailable.
    """
    if sys.platform != "win32":
        return
    try:
        import ctypes
        from ctypes import wintypes

        hwnd = int(window.winId())
        dwmapi = ctypes.windll.dwmapi

        class Margins(ctypes.Structure):
            _fields_ = [("left", ctypes.c_int), ("right", ctypes.c_int),
                        ("top", ctypes.c_int), ("bottom", ctypes.c_int)]

        dwmapi.DwmExtendFrameIntoClientArea(wintypes.HWND(hwnd), ctypes.byref(Margins(1, 1, 1, 1)))
        round_corners = ctypes.c_int(2)  # DWMWCP_ROUND
        dwmapi.DwmSetWindowAttribute(wintypes.HWND(hwnd), 33, ctypes.byref(round_corners),  # DWMWA_WINDOW_CORNER_PREFERENCE
                                     ctypes.sizeof(round_corners))
        caption = ctypes.c_int(0x00854A2B)  # COLORREF (0x00BBGGRR) of the theme's border #2b4a85
        dwmapi.DwmSetWindowAttribute(wintypes.HWND(hwnd), 34, ctypes.byref(caption),  # DWMWA_BORDER_COLOR
                                     ctypes.sizeof(caption))
    except Exception:
        pass
