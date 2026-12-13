"""The virtual assistant: first-launch tour, navigation, menu item. Offscreen Qt."""
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

try:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    HAVE_QT = True
except ImportError:
    HAVE_QT = False

from is2_re import i18n
from is2_re.qtui.assistant import TOUR


@unittest.skipUnless(HAVE_QT, "PySide6 is not installed")
class AssistantTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": self.tmp.name, "APPDATA": self.tmp.name,
                                                "XDG_DATA_HOME": self.tmp.name, "LOCALAPPDATA": self.tmp.name,
                                                "PZKPFW_SECRETS": "file"})
        self.env.start()
        from is2_re.qtui.main_window import MainWindow
        self.window = MainWindow()
        self.window.resize(1400, 860)
        self.window.show()
        self.pump(1.2)                      # the first-launch tour arrives after 700 ms

    def tearDown(self):
        self.window.close()
        self.window.deleteLater()
        self.pump()
        self.env.stop()
        self.tmp.cleanup()

    def pump(self, seconds=0.1):
        end = time.time() + seconds
        while time.time() < end:
            self.app.processEvents()
            time.sleep(0.005)

    def test_tour_has_six_or_seven_lines(self):
        self.assertTrue(6 <= len(TOUR) <= 7)

    def test_first_launch_shows_the_assistant_at_the_corner(self):
        assistant = self.window.assistant
        self.assertTrue(assistant.isVisible())
        self.assertEqual(assistant.counter.text(), f"1 / {len(TOUR)}")
        self.assertEqual(assistant.text.text(), i18n.tr(TOUR[0]))
        # bottom left, above the status bar and inside the visible screen (the offscreen window
        # may hang below the screen, as a real one can too)
        self.assertLess(assistant.x(), 60)
        from PySide6.QtCore import QPoint
        from PySide6.QtGui import QGuiApplication
        top_left = self.window.mapToGlobal(QPoint(0, 0))
        screen = QGuiApplication.screenAt(top_left) or QGuiApplication.primaryScreen()
        avail = screen.availableGeometry()
        vis_h = min(self.window.height(), avail.bottom() + 1 - top_left.y())
        bar = self.window.statusBar()
        bar_h = bar.height() if bar is not None and bar.isVisible() else 0
        self.assertGreaterEqual(assistant.y() + assistant.height(), vis_h - bar_h - 40)

    def test_arrows_walk_the_tour_and_done_closes_it(self):
        assistant = self.window.assistant
        assistant.next_step()
        self.pump()
        self.assertEqual(assistant.counter.text(), f"2 / {len(TOUR)}")
        self.assertEqual(assistant.text.text(), i18n.tr(TOUR[1]))
        assistant.prev()
        self.pump()
        self.assertEqual(assistant.counter.text(), f"1 / {len(TOUR)}")
        self.assertFalse(assistant.back.isEnabled())
        for _ in range(len(TOUR) - 1):
            assistant.next_step()
        self.pump()
        self.assertEqual(assistant.counter.text(), f"{len(TOUR)} / {len(TOUR)}")
        self.assertTrue(assistant.next.text().startswith(i18n.tr("Готово")))
        assistant.next_step()                       # «Готово» on the last line
        self.pump()
        self.assertFalse(assistant.isVisible())
        self.assertTrue(self._tour_done())

    def test_tour_done_is_remembered_and_the_greeting_skipped(self):
        self.assertFalse(self._tour_done())         # the tour is on screen, not finished yet
        self.window.assistant.close_tour()
        self.pump()
        self.assertTrue(self._tour_done())
        from is2_re.qtui.main_window import MainWindow
        second = MainWindow()
        second.resize(1400, 860)
        second.show()
        self.pump(1.2)
        self.assertFalse(second.assistant.isVisible())
        second.close()
        second.deleteLater()
        self.pump()

    def _tour_done(self) -> bool:
        path = Path(self.tmp.name) / "PzKpfw" / "appearance.json"
        if not path.exists():
            return False
        return bool(json.loads(path.read_text(encoding="utf-8")).get("assistant_tour_done", False))

    def test_bubble_is_drawn_inside_its_widget(self):
        """The bubble is painted from the traced outline of the art, so no shadow fringe or stray
        strip can appear, and every child sits inside the bubble."""
        from is2_re.qtui.assistant import _SHAPE
        assistant = self.window.assistant
        bubble = assistant.bubble
        self.assertTrue(all(0 <= x <= 10000 and 0 <= y <= 10000 for x, y in _SHAPE))
        for child in (assistant.text, assistant.counter, assistant.back, assistant.next, assistant.close_button):
            g = child.geometry()
            self.assertGreaterEqual(g.left(), 0)
            self.assertLessEqual(g.right(), bubble.width())
            self.assertLessEqual(g.bottom(), bubble.height())

    def test_side_menu_offers_the_assistant(self):
        entries = dict(self.window.menu_entries())
        self.assertIn(tr_help := i18n.tr("Справка"), entries)
        labels = [text for text, _ in entries[tr_help]]
        self.assertIn(i18n.tr("Виртуальный помощник Лелик"), labels)

    def test_menu_item_reopens_the_tour(self):
        self.window.assistant.close_tour()
        self.pump()
        self.assertFalse(self.window.assistant.isVisible())
        self.window.assistant.show_tour()
        self.pump()
        self.assertTrue(self.window.assistant.isVisible())
        self.assertEqual(self.window.assistant.counter.text(), f"1 / {len(TOUR)}")

    def test_submenu_unfolds_and_both_items_work(self):
        from PySide6.QtWidgets import QPushButton
        self.window.assistant.close_tour()
        self.pump()
        self.window.toggle_menu()
        self.pump(0.4)
        self.assertFalse(self.window.assistant.isVisible())   # the bubble hides under the menu
        body = self.window.side_menu.scroll.widget()
        parent = next(b for b in body.findChildren(QPushButton) if b.property("submenu"))
        parent.click()
        self.pump()
        kids = [b for b in body.findChildren(QPushButton) if b.property("subItem") and b.isVisible()]
        self.assertEqual(len(kids), 2)
        kids[1].click()                                       # «Сменить облик»
        self.pump(0.3)
        self.assertFalse(self.window.side_menu.is_open)
        self.assertEqual(self.window.assistant._skin, "suit")
        self.window.toggle_menu()
        self.pump(0.4)
        body = self.window.side_menu.scroll.widget()          # the menu was refilled, old body gone
        parent = next(b for b in body.findChildren(QPushButton) if b.property("submenu"))
        parent.click()
        self.pump()
        kids = [b for b in body.findChildren(QPushButton) if b.property("subItem") and b.isVisible()]
        kids[0].click()                                       # «Показать экскурсию»
        self.pump(0.4)
        self.assertFalse(self.window.side_menu.is_open)
        self.assertTrue(self.window.assistant.isVisible())

    def test_ctrl_h_returns_the_assistant_after_the_menu(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        self.window.assistant.close_tour()
        self.pump()
        self.window.toggle_menu()
        self.pump(0.4)
        self.assertFalse(self.window.assistant.isVisible())
        self.window.side_menu.close_menu()
        self.pump(0.4)
        QTest.keyClick(self.window, Qt.Key_H, Qt.ControlModifier)
        self.pump(0.4)
        self.assertTrue(self.window.assistant.isVisible())


if __name__ == "__main__":
    unittest.main()