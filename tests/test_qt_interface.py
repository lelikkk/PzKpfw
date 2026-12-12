"""The Qt interface (PySide6), offscreen. Skipped when PySide6 is not installed."""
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
except ImportError:          # the classic interface still works without Qt
    HAVE_QT = False

SAMPLE = Path(__file__).parent / "data" / "is2_sheets_variant2.is2"


@unittest.skipUnless(HAVE_QT, "PySide6 is not installed")
class QtInterfaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": self.tmp.name, "APPDATA": self.tmp.name,
                                                "XDG_DATA_HOME": self.tmp.name, "LOCALAPPDATA": self.tmp.name,
                                                "PZKPFW_SECRETS": "file"})
        self.env.start()
        # A modal dialog nobody answers would hang the test run: fail instead.
        from PySide6.QtWidgets import QMessageBox
        self.dialogs = [mock.patch.object(QMessageBox, name, side_effect=AssertionError(f"unexpected dialog: {name}"))
                        for name in ("question", "warning", "critical", "information")]
        for patcher in self.dialogs:
            patcher.start()
        from is2_re.qtui.main_window import MainWindow
        self.window = MainWindow()
        self.window.resize(1400, 860)
        self.window.show()
        self.pump()

    def tearDown(self):
        self.window.session._saved = None
        self.window.session.doc = None
        self.window.close()
        self.window.deleteLater()
        self.pump()
        for patcher in self.dialogs:
            patcher.stop()
        self.env.stop()
        self.tmp.cleanup()

    def pump(self, n=8):
        for _ in range(n):
            self.app.processEvents()
            time.sleep(0.005)

    def open(self):
        self.window.open_file(str(SAMPLE))
        self.pump()
        return self.window.session

    def test_open_shows_blocks_and_sheets(self):
        session = self.open()
        spd = self.window.pages["spd"]
        self.assertGreater(len(spd.view.diagram.nodes), 3)
        tabs = [spd.sheets.tabText(i) for i in range(spd.sheets.count())]
        self.assertEqual(tabs[:2], ["z11", "z32"])              # the IS-2 sheets first, as in IS-2
        self.assertEqual(tabs[-1], "Всё дерево")                # then the whole tree on one canvas
        self.assertEqual(spd.sheets.tabText(spd.sheets.currentIndex()), "z11")   # opens on the root sheet
        decomposition = self.window.pages["decomposition"]
        # Hidden pages are rebuilt only when shown (keeps edits fast on big projects).
        self.assertIsNotNone(getattr(decomposition, "_stale_event", None))
        self.window.show_page("decomposition")
        self.pump()
        self.assertIsNone(decomposition._stale_event)
        self.assertEqual(decomposition.tabs.count(), 14)          # «Полная диаграмма» + 13 sheets
        self.assertFalse(session.dirty)

    def test_double_click_on_sheet_head_goes_back_up(self):
        session = self.open()
        from is2_re.specifications import action_code
        code_of = lambda ident: action_code(session.doc.action(ident))
        z32 = next(n.get("id") for n in session.doc.actions if action_code(n) == "z32")
        spd = self.window.pages["spd"]
        spd.open_block(z32)                                     # z32 on the z11 sheet -> its own sheet
        self.pump()
        self.assertEqual(spd.sheets.tabText(spd.sheets.currentIndex()), "z32")
        spd.open_block(z32)                                     # its head on its own sheet -> back to z11
        self.pump()
        self.assertEqual(spd.sheets.tabText(spd.sheets.currentIndex()), "z11")
        self.assertEqual(spd.selected_id, z32)
        root = spd.focus_id
        spd.open_block(root)                                    # the root sheet -> the whole tree
        self.pump()
        self.assertEqual(spd.sheets.tabText(spd.sheets.currentIndex()), "Всё дерево")
        self.window.show_page("decomposition")
        self.pump()
        page = self.window.pages["decomposition"]
        page._open(z32)
        self.pump()
        self.assertEqual(code_of(page.focus), "z32")
        page._open(z32)                                         # back to the sheet z32 is drawn on
        self.pump()
        self.assertNotEqual(page.focus, z32)
        self.assertIn(z32, page.view.diagram.nodes)

    def test_feedback_after_an_action(self):
        from is2_re.parameter_dialog import group_label
        self.assertEqual([group_label(str(g)).split(" — ")[-1] for g in (4, 7)], ["Назначения", "Массы"])
        session = self.open()
        spd = self.window.pages["spd"]
        ident = session.doc.actions[3].get("id")
        spd.select(ident)
        spd.inspector.name.setPlainText("Новое имя для проверки, x")
        button = next(b for b in spd.inspector.findChildren(type(spd.add_child_button))
                      if b.text() == "Сохранить свойства действия")
        # The window is larger than the 800x600 offscreen screen, so the cursor cannot be put on this button
        # here; button_under_cursor itself is checked on a small window below.
        with mock.patch("is2_re.qtui.feedback.button_under_cursor", return_value=button):
            button.click()          # not QtTest: the installer's runtime has no PySide6.QtTest
            self.pump()
        self.assertEqual(session.doc.action(ident).get("name"), "Новое имя для проверки, x")
        self.assertTrue(self.window.feedback.toast.isVisible())                  # the note above the status bar
        self.assertIn("Изменены свойства действия", self.window.feedback.toast.text())
        self.assertIsNotNone(getattr(button, "_pz_flash", None))                 # «✓ Сохранено» on the button
        self.assertIn("Сохранено", button._pz_flash.text())

    def test_button_under_cursor(self):
        from PySide6.QtGui import QCursor
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QPushButton, QVBoxLayout, QWidget
        from is2_re.qtui.feedback import button_under_cursor
        box = QWidget()
        button = QPushButton("Проба", box)
        QVBoxLayout(box).addWidget(button)
        box.resize(240, 120)
        box.move(20, 20)
        box.show()
        self.pump()
        QCursor.setPos(button.mapToGlobal(button.rect().center()))
        self.assertIsNone(button_under_cursor())            # the cursor is there, but the mouse never entered
        button.setAttribute(Qt.WA_UnderMouse, True)          # the mouse entered (Qt sets it on a real screen;
        #                                                      offscreen cannot synthesize the Enter event)
        self.assertIs(button_under_cursor(), button)
        button.setEnabled(False)
        QCursor.setPos(button.mapToGlobal(button.rect().center()))
        self.assertIsNone(button_under_cursor())                               # disabled: no flash
        box.close()

    def test_click_does_not_delete_texts_and_marks(self):
        """PySide6 6.12: parentItem() on a top-level item gave it to a temporary wrapper, and the click deleted the
        text or the loop «+» under the cursor (it came back only when the tab was rebuilt)."""
        import gc
        from PySide6.QtCore import QEvent, QPointF, Qt
        from PySide6.QtGui import QMouseEvent

        def click_on_each_text(view):
            targets = [view.mapFromScene(item.sceneBoundingRect().center()) for item in view.diagram.items()
                       if getattr(item, "ident", None) is None and hasattr(item, "font")]
            self.assertTrue(targets)
            before = len(view.diagram.items())
            gc.collect()
            for point in targets:
                for kind, buttons in ((QEvent.MouseButtonPress, Qt.LeftButton), (QEvent.MouseButtonRelease, Qt.NoButton)):
                    event = QMouseEvent(kind, QPointF(point), QPointF(view.viewport().mapToGlobal(point)),
                                        Qt.LeftButton, buttons, Qt.NoModifier)
                    QApplication.sendEvent(view.viewport(), event)
                gc.collect()
            self.pump()
            self.assertEqual(len(view.diagram.items()), before)

        from PySide6.QtWidgets import QApplication
        self.open()
        click_on_each_text(self.window.pages["spd"].view)           # the loop «+», …
        self.window.show_page("decomposition")
        self.pump()
        page = self.window.pages["decomposition"]
        page.tabs.setCurrentIndex(1)
        self.pump()
        click_on_each_text(page.view)                                 # names, codes, [ ? { next to blocks

    def test_save_changes_dialog(self):
        from PySide6.QtCore import QTimer
        from is2_re.qtui.widgets import SaveChangesDialog
        session = self.open()
        session.change("Тест", lambda d: d.update_action(d.actions[3].get("id"), name="Имя, b"))
        dialog = SaveChangesDialog(self.window, "is2_sheets_variant2.is2")
        self.assertEqual([b.text() for b in (dialog.save_button, dialog.discard_button, dialog.cancel_button)],
                         ["Сохранить", "Не сохранять", "Отмена"])
        dialog.show()
        self.pump(4)
        self.assertGreaterEqual(dialog.width(), 500)
        QTimer.singleShot(0, dialog.discard_button.click)
        self.assertEqual(dialog.exec_choice(), "discard")
        with mock.patch("is2_re.qtui.widgets.SaveChangesDialog.exec_choice", return_value="cancel"):
            self.assertFalse(self.window._confirm_discard())             # «Отмена»: stay
        with mock.patch("is2_re.qtui.widgets.SaveChangesDialog.exec_choice", return_value="discard"):
            self.assertTrue(self.window._confirm_discard())              # «Не сохранять»: go on, file untouched
        self.assertTrue(session.dirty)

    def test_save_changes_dialog_in_every_language(self):
        from is2_re import i18n
        from is2_re.qtui.widgets import SaveChangesDialog
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance()
        previous, sheet = i18n.get_language(), app.styleSheet()
        # 14 pt: wider text, as with Segoe UI on Windows (there the buttons used to run past the right edge)
        cases = [(locale, size) for size in ("10pt", "14pt")
                 for locale in ("ru", "en", "de", "fr", "es", "uk", "el", "he", "ru_pre1918")]
        try:
            current = None
            for locale, size in cases:
                i18n.set_language(locale, persist=False)
                if size != current:                  # restyling the whole app is slow: once per size
                    app.setStyleSheet(sheet.replace("font-size: 10pt;", "font-size: %s;" % size))
                    current = size
                dialog = SaveChangesDialog(self.window, "variant13_chain.is2")
                dialog.show()
                self.pump(4)
                buttons = (dialog.save_button, dialog.discard_button, dialog.cancel_button)
                self.assertEqual(len({b.width() for b in buttons}), 1, locale)                  # equal buttons
                for b in buttons:                                                                 # text fits
                    self.assertGreaterEqual(b.width(), b.fontMetrics().horizontalAdvance(b.text()) + 20, locale)
                left = min(b.geometry().left() for b in buttons)
                right = dialog.width() - max(b.geometry().right() for b in buttons) - 1
                self.assertEqual(left, right, (locale, size))                                     # same margins
                self.assertGreaterEqual(dialog.width(), 500, (locale, size))
                self.assertNotIn("Сохранить", dialog.save_button.text() if locale not in ("ru", "ru_pre1918") else "")
                dialog.close()
        finally:
            i18n.set_language(previous, persist=False)
            app.setStyleSheet(sheet)

    def test_about_dialog_fits_in_every_language(self):
        import re
        from PySide6.QtGui import QGuiApplication
        from PySide6.QtWidgets import QApplication
        from is2_re import i18n
        from is2_re.qtui.about import WIDTH, AboutDialog
        app = QApplication.instance()
        previous, sheet = i18n.get_language(), app.styleSheet()
        try:
            # 1.0: as here; 1.5 and 2.0: wider fonts and padding, as Segoe UI on Windows (the CI failure: 704 px)
            for scale in (1.0, 1.25, 1.5, 1.75, 2.0, 2.5):
                app.setStyleSheet(re.sub(r"font-size: ([\d.]+)pt",
                                         lambda m: f"font-size: {float(m.group(1)) * scale:.1f}pt", sheet))
                for locale in ("ru", "en", "de", "fr", "es", "uk", "el", "he", "ru_pre1918"):
                    i18n.set_language(locale, persist=False)
                    dialog = AboutDialog(self.window, "Колесо — масштаб, Shift + колесо — вбок, Ctrl + колесо — вверх-вниз. "
                                                      "Перетаскивание — прокрутка, Ctrl+0 — вписать, Ctrl+1…6 — вкладки.")
                    dialog.show()
                    self.pump(3)
                    where = f"{locale} x{scale}"
                    self.assertLessEqual(dialog.width(), WIDTH + 2, where)       # the text wraps, the window does not grow
                    for child in (dialog.copy_button, dialog.page_button, dialog.close_button):
                        rect = child.geometry()
                        rect.moveTopLeft(child.mapTo(dialog, child.rect().topLeft()))
                        self.assertGreaterEqual(rect.left(), 0, where)
                        self.assertLessEqual(rect.right(), dialog.width(), where)
                        self.assertLessEqual(rect.bottom(), dialog.height(), where)      # not cut off at the bottom
                        self.assertGreaterEqual(child.width(), child.fontMetrics().horizontalAdvance(child.text()), where)
                    if scale == 1.0:
                        dialog.copy_button.click()
                        self.assertIn("PzKpfw", QGuiApplication.clipboard().text())
                    dialog.close()
                    dialog.deleteLater()
        finally:
            app.setStyleSheet(sheet)
            i18n.set_language(previous, persist=False)

    def test_ai_assistant_service_choice(self):
        import sys as _sys
        from PySide6.QtWidgets import QComboBox
        from is2_re.modules import InstalledModule, ModuleAPI, parse_manifest
        folder = str(Path(__file__).resolve().parents[1] / "modules" / "ai_assistant")
        if folder not in _sys.path:
            _sys.path.insert(0, folder)
        import ai_assistant
        manifest = parse_manifest({"id": "ai-assistant", "name": "ИИ-помощник", "version": "1.3.1",
                                   "entry": "ai_assistant:register", "min_app_version": "1.1.1"})
        with tempfile.TemporaryDirectory() as folder_:
            api = ModuleAPI(self.window.dock, InstalledModule(manifest, Path(folder_), True))
            with mock.patch.object(ModuleAPI, "get_secret", return_value=""):
                ai_assistant.register(api)
                self.pump()
                key = next(k for k in self.window.dock.panels if k.startswith("ai-assistant"))
                self.window.dock.show_panel(key)
                self.pump()
                combo = next(c for c in self.window.dock.findChildren(QComboBox) if c.count() > 5)
                self.assertEqual(combo.currentText(), "Определить по ключу")       # the old way stays the default
                panel_root = combo.parentWidget()
                groq = next(combo.itemText(i) for i in range(combo.count()) if combo.itemText(i).startswith("Groq"))
                combo.setCurrentText(groq)
                self.pump()
                from PySide6.QtWidgets import QLabel, QLineEdit, QPushButton
                fields = [e.text() for e in panel_root.findChildren(QLineEdit)]
                self.assertIn("https://api.groq.com/openai/v1", fields)
                texts = " ".join(l.text() for l in panel_root.findChildren(QLabel))
                self.assertIn("console.groq.com/keys", texts)
                ollama = next(combo.itemText(i) for i in range(combo.count()) if combo.itemText(i).startswith("Ollama"))
                combo.setCurrentText(ollama)
                self.pump()
                self.assertIn("Проверить подключение", [b.text() for b in panel_root.findChildren(QPushButton)])

    def test_docx_report_item_runs_the_module(self):
        from PySide6.QtWidgets import QMessageBox
        self.open()
        dock = self.window.dock
        saved = list(dock.commands)
        try:
            dock.commands = [c for c in dock.commands if c[0] != self.window.REPORT_COMMAND]
            with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.No) as ask:
                self.window.export_docx()                       # no module: offer the module manager
            self.assertTrue(ask.called)
            ran = []
            dock.commands.append((self.window.REPORT_COMMAND, lambda: ran.append(True)))
            self.window.export_docx()                           # with the module: its command runs
            self.assertEqual(ran, [True])
        finally:
            dock.commands = saved

    def test_coursework_assistant_panel_has_the_report_button(self):
        import sys as _sys
        from PySide6.QtWidgets import QPushButton
        from is2_re.modules import InstalledModule, ModuleAPI, parse_manifest
        folder = str(Path(__file__).resolve().parents[1] / "modules" / "is2_check")
        if folder not in _sys.path:
            _sys.path.insert(0, folder)
        import is2_check
        manifest = parse_manifest({"id": "is2-check", "name": "Помощник по курсовой", "version": "1.4.0",
                                   "entry": "is2_check:register", "min_app_version": "1.3.0"})
        self.open()
        with tempfile.TemporaryDirectory() as folder_:
            api = ModuleAPI(self.window.dock, InstalledModule(manifest, Path(folder_), True))
            is2_check.register(api)
            self.pump()
            key = next(k for k in self.window.dock.panels if k.startswith("is2-check"))
            self.window.dock.show_panel(key)
            self.pump()
            buttons = {b.text(): b for b in self.window.dock.findChildren(QPushButton)}
            self.assertIn("Отчёт по курсовой в DOCX…", buttons)
            self.assertEqual(self.window.dock.panels[key]["title"], "Помощник по курсовой")
            self.assertEqual(self.window.dock.panels[key]["button"].text(), "✓ Курсовая")
            with mock.patch("is2_check.report_ui.export") as export:
                buttons["Отчёт по курсовой в DOCX…"].click()
            export.assert_called_once()

    def test_hints_are_translated(self):
        import json
        import re
        from is2_re.qtui.hints import HINTS
        for locale in ("en", "de", "fr", "es", "uk", "el", "he", "ru_pre1918"):
            path = Path(__file__).resolve().parents[1] / "src" / "is2_re" / "locales" / locale / "messages.json"
            catalog = json.loads(path.read_text(encoding="utf-8"))
            missing = [text for label, hint in HINTS.items() for text in (label, hint)
                       if not catalog.get(text) and not re.fullmatch(r"[↑↓−+]|CSV…", text)]
            self.assertEqual(missing, [], locale)

    def test_hover_hints_and_their_switch(self):
        from PySide6.QtCore import QEvent, QPoint
        from PySide6.QtGui import QHelpEvent
        from PySide6.QtWidgets import QPushButton
        from is2_re.qtui import hints
        self.open()
        spd = self.window.pages["spd"]
        self.assertIn("последовательностью", hints.hint_for(spd.add_child_button.text()))
        self.assertIn("элементом", hints.hint_for(spd.convert_button.text()))       # «Изменить конструкцию ▾»
        self.assertIn("Лист z11:", spd.sheets.tabToolTip(0))                         # sheet tab: code and name
        # every button of the SPD toolbar has a hint
        for button in spd.findChildren(QPushButton):
            if button.isVisibleTo(spd) and button.text().strip() and not button.toolTip():
                self.assertTrue(hints.hint_for(button.text()), button.text())
        event = QHelpEvent(QEvent.ToolTip, QPoint(5, 5), spd.add_child_button.mapToGlobal(QPoint(5, 5)))
        previous = hints.enabled()
        try:
            hints.install(False)
            self.assertTrue(hints._filter.eventFilter(spd.add_child_button, event))     # swallowed
            hints.install(True)
            self.assertTrue(hints._filter.eventFilter(spd.add_child_button, event))     # shown by the filter
        finally:
            hints.install(previous)

    def test_mouse_wheel_zooms_and_touchpad_scrolls(self):
        from PySide6.QtCore import QPoint, QPointF, Qt
        from PySide6.QtGui import QWheelEvent
        from is2_re.qtui.diagram import DiagramView
        self.open()
        view = self.window.pages["spd"].view
        view._zoom_anim.setDuration(0)

        def wheel(pixel, angle, mods=Qt.NoModifier):
            center = QPointF(view.viewport().width() / 2, view.viewport().height() / 2)
            event = QWheelEvent(center, view.viewport().mapToGlobal(center.toPoint()).toPointF(), pixel, angle,
                                Qt.NoButton, mods, Qt.NoScrollPhase, False)
            view.wheelEvent(event)
            self.pump()

        previous = DiagramView.wheel_zooms
        try:
            DiagramView.wheel_zooms = True
            view.zoom_to(1.0, animate=False)
            wheel(QPoint(0, 0), QPoint(0, 120))                   # mouse notch: zoom in
            self.assertGreater(view.zoom, 1.05)
            zoom = view.zoom
            wheel(QPoint(0, -30), QPoint(0, -30))                 # touchpad: pans, zoom unchanged
            self.assertAlmostEqual(view.zoom, zoom)
            wheel(QPoint(0, 0), QPoint(0, 120), Qt.ControlModifier)   # Ctrl + wheel scrolls now
            self.assertAlmostEqual(view.zoom, zoom)
            DiagramView.wheel_zooms = False                       # the old way: wheel scrolls
            wheel(QPoint(0, 0), QPoint(0, -120))
            self.assertAlmostEqual(view.zoom, zoom)
            wheel(QPoint(0, 0), QPoint(0, -120), Qt.ControlModifier)
            self.assertLess(view.zoom, zoom)
        finally:
            DiagramView.wheel_zooms = previous

    def test_select_block_from_another_sheet_opens_that_sheet(self):
        session = self.open()
        spd = self.window.pages["spd"]
        from is2_re.specifications import action_code
        ident = next(n.get("id") for n in session.doc.actions if action_code(n) == "z41")
        spd.select(ident)
        self.assertIn(ident, spd.view.diagram.nodes)
        self.assertEqual(spd.sheets.tabText(spd.sheets.currentIndex()), "z32")
        self.assertEqual(spd.inspector.ident, ident)

    def test_inspector_edit_and_undo(self):
        session = self.open()
        spd = self.window.pages["spd"]
        ident = session.doc.actions[3].get("id")
        spd.select(ident)
        old = session.doc.action(ident).get("name")
        spd.inspector.name.setPlainText("Новое имя, x")
        spd.inspector.apply()
        self.pump()
        self.assertEqual(session.doc.action(ident).get("name"), "Новое имя, x")
        self.assertTrue(session.dirty)
        self.window.undo()
        self.pump()
        self.assertEqual(session.doc.action(ident).get("name"), old)

    def test_move_and_delete_commands(self):
        session = self.open()
        spd = self.window.pages["spd"]
        parent = next(n.get("id") for n in session.doc.actions if len(session.doc.composition_children(n.get("id"))) >= 3)
        first, second = session.doc.sibling_order(parent)[:2]
        spd.select(first)
        spd.move(1)
        self.pump()
        self.assertEqual(session.doc.sibling_order(parent)[:2], [second, first])
        from PySide6.QtWidgets import QMessageBox
        with mock.patch("is2_re.qtui.spd_page.QMessageBox.question", return_value=QMessageBox.Yes), \
                mock.patch("is2_re.qtui.spd_page.QMessageBox.warning", side_effect=AssertionError("error dialog")):
            spd.select(first)
            count = len(session.doc.actions)
            spd.delete()          # an element with function/arguments: its matrix links go too
        self.pump()
        self.assertLess(len(session.doc.actions), count)

    def test_zoom_is_smooth_and_anchored(self):
        self.open()
        view = self.window.pages["spd"].view
        view.zoom_to(1.0, animate=False)
        view.zoom_by(1.5)
        deadline = time.time() + 2
        from PySide6.QtCore import QAbstractAnimation
        while view._zoom_anim.state() == QAbstractAnimation.Running and time.time() < deadline:
            self.pump(1)
        self.assertAlmostEqual(view.zoom, 1.5, places=2)

    def test_tables_follow_the_project(self):
        session = self.open()
        params = self.window.pages["params"]
        matrix = self.window.pages["matrix"]
        self.window.show_page("params")
        self.window.show_page("matrix")
        self.assertEqual(params.model.rowCount(), len(session.doc.params_node.findall("param")))
        self.assertEqual(matrix.model.rowCount(), len(session.doc.actions))
        self.window.pages["specs"].refresh()
        self.assertGreater(self.window.pages["specs"].model.rowCount(), 0)

    def test_theme_switch_and_menu(self):
        self.open()
        before = self.window.theme
        self.window.toggle_theme()
        self.assertNotEqual(self.window.theme, before)
        self.window.side_menu.open_menu()
        self.pump(30)
        self.assertTrue(self.window.side_menu.isVisible())
        self.window.side_menu.close_menu()
        self.pump(40)
        self.assertFalse(self.window.side_menu.is_open)


if __name__ == "__main__":
    unittest.main()
