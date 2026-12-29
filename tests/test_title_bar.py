import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app.ui.title_bar import cursor_for, resize_edges  # noqa: E402

APP = QApplication.instance() or QApplication([])


class TitleBarTests(unittest.TestCase):
    def setUp(self):
        from app.ui.main_window import MainWindow

        self.window = MainWindow()
        self.window.resize(1200, 760)
        self.window.move(100, 100)
        self.window.show()
        APP.processEvents()

    def tearDown(self):
        self.window.close()

    def test_window_draws_its_own_title_bar(self):
        flags = self.window.windowFlags()
        self.assertTrue(flags & Qt.WindowType.FramelessWindowHint)
        self.assertTrue(flags & Qt.WindowType.WindowMinMaxButtonsHint)  # taskbar minimise/restore
        bar = self.window.title_bar
        self.assertEqual(bar.geometry().top(), 0)
        buttons = [bar.minimize_button, bar.maximize_button, bar.close_button]
        xs = [button.geometry().x() for button in buttons]
        self.assertEqual(xs, sorted(xs))  # minimise, maximise, close from left to right
        self.assertEqual(buttons[-1].geometry().right(), self.window.width() - 1)
        self.assertFalse(self.window.windowIcon().isNull())

    def test_buttons_minimise_maximise_restore_and_close(self):
        bar = self.window.title_bar
        bar.maximize_button.click(); APP.processEvents()
        self.assertTrue(self.window.isMaximized())
        self.assertEqual(bar.maximize_button.kind, "restore")
        self.assertEqual(bar.maximize_button.toolTip(), "Restore Down")
        bar.maximize_button.click(); APP.processEvents()
        self.assertFalse(self.window.isMaximized())
        self.assertEqual(bar.maximize_button.kind, "maximize")
        bar.minimize_button.click(); APP.processEvents()
        self.assertTrue(self.window.isMinimized())
        self.window.showNormal(); APP.processEvents()
        bar.close_button.click(); APP.processEvents()
        self.assertFalse(self.window.isVisible())

    def test_edges_and_corners_resize_only_when_not_maximized(self):
        g = self.window.frameGeometry()
        self.assertEqual(resize_edges(self.window, QPoint(g.left() + 2, g.center().y())), Qt.Edge.LeftEdge)
        corner = resize_edges(self.window, QPoint(g.right() - 1, g.bottom() - 1))
        self.assertEqual(corner, Qt.Edge.RightEdge | Qt.Edge.BottomEdge)
        self.assertEqual(cursor_for(corner), Qt.CursorShape.SizeFDiagCursor)
        self.assertFalse(resize_edges(self.window, g.center()))
        self.window.showMaximized(); APP.processEvents()
        g = self.window.frameGeometry()
        self.assertFalse(resize_edges(self.window, QPoint(g.left() + 1, g.center().y())))


if __name__ == "__main__":
    unittest.main()
