"""The PzKpfw window on Qt: top bar, pages, side menu, right dock, status bar."""
from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

from PySide6.QtCore import (QEasingCurve, QPoint, QPropertyAnimation, QSize, Qt, QTimer)
from PySide6.QtGui import QAction, QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QButtonGroup, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
                               QMainWindow, QMessageBox, QPlainTextEdit, QPushButton, QScrollArea, QSplitter,
                               QStackedWidget, QStatusBar, QVBoxLayout, QWidget)

from .. import __version__
from .. import autosave as pz_autosave
from ..backups import create_project_backup, list_project_backups, restore_project_backup, backups_home
from ..coursework import build_course_scene, course_checklist, create_course_project, scene_svg
from ..document import ProjectDocument
from ..i18n import tr
from ..session import ProjectSession, SessionError
from ..ui_theme import (load_assistant_tour_done, load_recent_files, load_theme, load_tooltips, load_wheel_zoom,
                        remember_recent_file, save_theme, save_tooltips, save_wheel_zoom)
from . import hints
from .assistant import Assistant
from .feedback import Feedback
from .decomposition_page import DecompositionPage
from .diagram import DiagramView, wheel_hint
from .spd_page import SpdPage
from .tables_page import MatrixPage, ObjectsPage, ParamsPage, SpecsPage
from .theme import palette, style_sheet
from .widgets import FormDialog, QtAfter, button, label

PAGES = [
    ("spd", tr("Формирование СПД")),
    ("decomposition", tr("Декомпозиция")),
    ("params", tr("Параметры")),
    ("specs", tr("Спецификации")),
    ("matrix", tr("Матричная диаграмма")),
    ("objects", tr("Объекты")),
]


class _Fresh:
    """Marks a page that must be rebuilt although no session event is pending."""
    kind = ""


class SideMenu(QFrame):
    """The menu that slides in from the left over the window."""
    WIDTH = 320

    def __init__(self, window):
        super().__init__(window.centralWidget())
        self.window = window
        self.setObjectName("SideMenu")
        self.scrim = QWidget(window.centralWidget())
        self.scrim.setStyleSheet("background: rgba(0, 0, 0, 90);")
        self.scrim.hide()
        self.scrim.mousePressEvent = lambda _e: self.close_menu()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(10, 10, 10, 10)
        head = QHBoxLayout()
        head.addWidget(label(tr("Меню"), heading=True))
        head.addStretch(1)
        close = button("✕", self.close_menu, flat=True, tooltip="Esc")
        head.addWidget(close)
        outer.addLayout(head)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        outer.addWidget(self.scroll, 1)
        self.anim = QPropertyAnimation(self, b"pos", self)
        self.anim.setDuration(190)
        self.anim.setEasingCurve(QEasingCurve.OutCubic)
        self.anim.finished.connect(self._finished)
        self.is_open = False
        self.hide()

    def _fill(self):
        body = QWidget()
        body.setObjectName("ScrollBody")
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(1)
        for number, (heading, entries) in enumerate(self.window.menu_entries()):
            if number:
                rule = QFrame()
                rule.setProperty("menuRule", True)
                rule.setFrameShape(QFrame.NoFrame)
                layout.addWidget(rule)
            title = QLabel(heading.upper())
            title.setProperty("menuHeading", True)
            layout.addWidget(title)
            for text, callback in entries:
                item = QPushButton(text)
                item.setProperty("menuItem", True)
                item.setCursor(Qt.PointingHandCursor)
                item.setToolTip(text)
                if isinstance(callback, list):
                    # a submenu: the item unfolds its children in place instead of firing at once
                    children = []
                    item.setProperty("submenu", True)
                    item.setText("▸ " + text)
                    item.clicked.connect(lambda _c=False, it=item, kids=children: self._toggle_submenu(it, kids))
                else:
                    item.setEnabled(callback is not None)
                    if callback is not None:
                        item.clicked.connect(lambda _c=False, f=callback: self._choose(f))
                layout.addWidget(item)
                if isinstance(callback, list):
                    for sub_text, sub_callback in callback:
                        child = QPushButton(sub_text)
                        child.setProperty("menuItem", True)
                        child.setProperty("subItem", True)
                        child.setCursor(Qt.PointingHandCursor)
                        child.setToolTip(sub_text)
                        child.clicked.connect(lambda _c=False, f=sub_callback: self._choose(f))
                        child.hide()
                        children.append(child)
                        layout.addWidget(child)
        layout.addStretch(1)
        self.scroll.setWidget(body)

    def _toggle_submenu(self, item, children):
        """Open or close a submenu in place; the arrow shows its state."""
        opening = not children[0].isVisible()
        for child in children:
            child.setVisible(opening)
        item.setText(("▾ " if opening else "▸ ") + item.text().lstrip("▸▾ "))

    def _choose(self, callback):
        self.close_menu()
        QTimer.singleShot(0, callback)

    def _geometry(self):
        parent = self.parentWidget()
        self.setFixedSize(self.WIDTH, parent.height())
        self.scrim.setGeometry(parent.rect())

    def open_menu(self):
        self._fill()
        self._geometry()
        assist = getattr(self.window, "assistant", None)
        self._assist_was_visible = assist is not None and assist.isVisible()
        if self._assist_was_visible:
            assist.hide()          # the bubble must not lie over the menu
        self.scrim.show()
        self.scrim.raise_()
        self.show()
        self.raise_()
        self.is_open = True
        self.anim.stop()
        self.anim.setStartValue(QPoint(-self.WIDTH, 0))
        self.anim.setEndValue(QPoint(0, 0))
        self.anim.start()
        self.setFocus()

    def close_menu(self):
        if not self.is_open:
            return
        self.is_open = False
        self.scrim.hide()
        self.anim.stop()
        self.anim.setStartValue(self.pos())
        self.anim.setEndValue(QPoint(-self.WIDTH, 0))
        self.anim.start()
        if getattr(self, "_assist_was_visible", False):
            self._assist_was_visible = False
            assist = getattr(self.window, "assistant", None)
            if assist is not None and not assist.isVisible():
                assist.show()
                assist.reposition()

    def toggle(self):
        self.close_menu() if self.is_open else self.open_menu()

    def _finished(self):
        if not self.is_open:
            self.hide()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.close_menu()
            return
        super().keyPressEvent(event)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.session = ProjectSession()
        theme = load_theme()
        self.theme = theme if theme in ("dark", "light") else "dark"
        DiagramView.wheel_zooms = load_wheel_zoom()
        hints.install(load_tooltips())
        self.setWindowTitle("PzKpfw")
        self.resize(1440, 900)
        self.setAcceptDrops(True)
        central = QWidget()
        central.setObjectName("Page")
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(16, 10, 16, 4)
        root.setSpacing(8)

        # ---- top bar
        top = QHBoxLayout()
        top.setSpacing(6)
        self.menu_button = button("☰  " + tr("Меню"), self.toggle_menu, tooltip=tr("Проект, экспорт, вид"))
        self.menu_button.setProperty("nav", True)
        top.addWidget(self.menu_button)
        self.undo_button = button("↶ " + tr("Отменить"), self.undo, tooltip=tr("Отменить") + " (Ctrl+Z)")
        self.redo_button = button("↷ " + tr("Повторить"), self.redo, tooltip=tr("Повторить") + " (Ctrl+Y)")
        for history_button in (self.undo_button, self.redo_button):
            history_button.setProperty("history", True)
        top.addWidget(self.undo_button)
        top.addWidget(self.redo_button)
        top.addSpacing(6)
        self.nav = QButtonGroup(self)
        self.nav.setExclusive(True)
        self.nav_buttons = {}
        for key, title in PAGES:
            item = button(title, checkable=True)
            item.setProperty("nav", True)
            item.clicked.connect(lambda _c=False, k=key: self.show_page(k))
            self.nav.addButton(item)
            self.nav_buttons[key] = item
            top.addWidget(item)
        top.addStretch(1)
        self.file_label = label("", muted=True)
        self.file_label.setMaximumWidth(220)
        top.addWidget(self.file_label)
        self.dock_buttons = QHBoxLayout()
        self.dock_buttons.setSpacing(6)
        top.addLayout(self.dock_buttons)
        self.theme_button = button("", self.toggle_theme, flat=True)
        top.addWidget(self.theme_button)
        root.addLayout(top)

        # ---- pages | dock
        self.split = QSplitter(Qt.Horizontal)
        self.split.setChildrenCollapsible(False)
        self.stack = QStackedWidget()
        self.pages = {
            "spd": SpdPage(self), "decomposition": DecompositionPage(self), "params": ParamsPage(self),
            "objects": ObjectsPage(self), "specs": SpecsPage(self), "matrix": MatrixPage(self),
        }
        for key, _title in PAGES:
            self.stack.addWidget(self.pages[key])
        self.pages["spd"].status.connect(self.show_status)
        self.split.addWidget(self.stack)
        from .module_host import ModuleDock
        self.dock = ModuleDock(self)
        self.split.addWidget(self.dock)
        self.dock.hide()
        self.split.setStretchFactor(0, 1)
        root.addWidget(self.split, 1)
        self.setStatusBar(QStatusBar())
        self.status_label = QLabel(tr("Готово · откройте .is2 или создайте проект"))
        self.statusBar().addWidget(self.status_label, 1)
        self.statusBar().addPermanentWidget(QLabel("Ctrl+S — " + tr("сохранить") + " · Ctrl+Z — " + tr("отменить")))
        self.feedback = Feedback(self)
        self.assistant = Assistant(self)

        self.side_menu = SideMenu(self)
        self._refresh_pending = None
        self.session.subscribe(self._session_changed)
        self._shortcuts()

        # ---- autosave (shared with the classic interface)
        self._after = QtAfter(self)
        self.recovery = pz_autosave.RecoveryStore()
        self.autosave_writer = pz_autosave.BackgroundWriter(self._after)
        self.autosave = pz_autosave.AutosaveScheduler(self._after, self._autosave_now)
        self.autosave_to_file = bool(pz_autosave.load_settings().get("to_file", False))
        self._autosave_backed_up = set()
        QTimer.singleShot(1500, self._offer_recovery)

        self.apply_theme()
        QTimer.singleShot(0, self.dock.load)
        self.show_page("spd")
        self._update_chrome()
        self._refresh_all(None)
        if load_assistant_tour_done() is False:      # first launch: Lelik greets on its own
            QTimer.singleShot(700, self.assistant.show_tour)

    # ---- appearance --------------------------------------------------------------------------------
    def apply_theme(self):
        QApplication.instance().setStyleSheet(style_sheet(self.theme))
        self.theme_button.setText("☼" if self.theme == "dark" else "☾")
        self.theme_button.setToolTip(tr("Светлая тема") if self.theme == "dark" else tr("Тёмная тема"))
        for page in self.pages.values():
            page.set_theme()
        self.dock.theme_changed()
        self.assistant.theme_changed()

    def toggle_hints(self):
        on = not hints.enabled()
        hints.install(on)
        save_tooltips(on)
        self.show_status(tr("Подсказки при наведении: {state}").format(state=tr("включены") if on else tr("выключены")))

    def toggle_wheel_zoom(self):
        DiagramView.wheel_zooms = not DiagramView.wheel_zooms
        save_wheel_zoom(DiagramView.wheel_zooms)
        for page in self.pages.values():
            if hasattr(page, "update_hint"):
                page.update_hint()
        self.show_status(tr("Колесо мыши: {mode}").format(
            mode=tr("масштаб") if DiagramView.wheel_zooms else tr("прокрутка (масштаб — Ctrl + колесо)")))

    def toggle_theme(self):
        self.theme = "light" if self.theme == "dark" else "dark"
        save_theme(self.theme)
        self.apply_theme()

    def fresh_page(self, key):
        """Return a page, rebuilding it first if it missed changes while hidden."""
        page = self.pages[key]
        pending = getattr(page, "_stale_event", None)
        if pending is not None:
            page._stale_event = None
            page.refresh(None if isinstance(pending, _Fresh) else pending)
        return page

    def show_page(self, key):
        self.stack.setCurrentWidget(self.fresh_page(key))
        self.nav_buttons[key].setChecked(True)
        self.current_page = key

    def show_status(self, text):
        self.status_label.setText(text)

    def toggle_menu(self):
        self.side_menu.toggle()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.file_label.setVisible(self.width() >= 1380)
        if getattr(self, "feedback", None) is not None:
            self.feedback.resized()
        if self.assistant.isVisible():
            self.assistant.reposition()
        if self.side_menu.is_open:
            self.side_menu._geometry()

    # ---- session events ------------------------------------------------------------------------------
    def _session_changed(self, event):
        if getattr(self, "feedback", None) is not None:
            self.feedback.changed(event)
        if event.kind == "edit":
            self.autosave.note_edit()
        if event.kind in ("open", "new", "restore", "close", "save"):
            self.autosave.reset() if event.kind != "restore" else self.autosave.note_edit()
        # Coalesce: several changes in one event-loop turn refresh once.
        first = self._refresh_pending is None
        self._refresh_pending = event if first or event.kind in ("open", "new", "restore") else self._refresh_pending
        if first:
            QTimer.singleShot(0, self._flush_refresh)
        self._update_chrome()

    def _flush_refresh(self):
        event, self._refresh_pending = self._refresh_pending, None
        self._refresh_all(event)

    def _refresh_all(self, event):
        """Only the visible page is rebuilt now; the others when they are shown."""
        current = self.stack.currentWidget()
        for page in self.pages.values():
            if page is current:
                page.refresh(event)
                page._stale_event = None
            else:
                previous = getattr(page, "_stale_event", None)
                # Keep the strongest pending reason (open/new resets the view).
                if previous is None or getattr(event, "kind", "") in ("open", "new", "restore"):
                    page._stale_event = event if event is not None else _Fresh()
        self.dock.document_changed()

    def _update_chrome(self):
        s = self.session
        name = s.title
        self.setWindowTitle(f"PzKpfw — {name}{' •' if s.dirty else ''}")
        text = f"{name}{' •' if s.dirty else ''}" if s.doc is not None else tr("Файл не открыт")
        self.file_label.setToolTip(str(s.path) if s.path else text)
        self.file_label.setText(self.file_label.fontMetrics().elidedText(text, Qt.ElideMiddle, 210))
        self.undo_button.setEnabled(s.can_undo)
        self.redo_button.setEnabled(s.can_redo)
        if s.can_undo:
            self.undo_button.setToolTip(tr("Отменить: {label}").format(label=tr(s.history.undo_label)) + " (Ctrl+Z)")
        if s.can_redo:
            self.redo_button.setToolTip(tr("Повторить: {label}").format(label=tr(s.history.redo_label)) + " (Ctrl+Y)")

    # ---- shortcuts ------------------------------------------------------------------------------------
    def _shortcuts(self):
        bindings = [
            (QKeySequence.New, self.new_coursework), (QKeySequence.Open, self.open_file),
            (QKeySequence.Save, self.save), (QKeySequence("Ctrl+Shift+S"), self.save_as),
            (QKeySequence.Undo, self.undo), (QKeySequence("Ctrl+Y"), self.redo), (QKeySequence("Ctrl+Shift+Z"), self.redo),
            (QKeySequence("Ctrl+0"), self._fit_current), (QKeySequence("F1"), self.about),
            (QKeySequence("Ctrl+H"), self.assistant.show_tour),
        ]
        for sequence, slot in bindings:
            shortcut = QShortcut(sequence, self)
            shortcut.setContext(Qt.ApplicationShortcut)
            shortcut.activated.connect(slot)
        for number, (key, _title) in enumerate(PAGES, 1):
            QShortcut(QKeySequence(f"Ctrl+{number}"), self, activated=lambda k=key: self.show_page(k))
        QShortcut(QKeySequence(Qt.Key_Escape), self, activated=self.side_menu.close_menu)

    def _fit_current(self):
        page = self.stack.currentWidget()
        view = getattr(page, "view", None)
        if view is not None and hasattr(view, "fit"):
            view.fit()

    def _text_editing(self):
        widget = QApplication.focusWidget()
        return isinstance(widget, (QLineEdit, QPlainTextEdit)) and not getattr(widget, "isReadOnly", lambda: False)()

    def undo(self):
        if self._text_editing():
            QApplication.focusWidget().undo()
            return
        label_text = self.session.undo()
        if label_text:
            self.show_status(tr("Отменено") + ": " + tr(label_text))

    def redo(self):
        if self._text_editing():
            QApplication.focusWidget().redo()
            return
        label_text = self.session.redo()
        if label_text:
            self.show_status(tr("Повторено") + ": " + tr(label_text))

    # ---- files ----------------------------------------------------------------------------------------
    def _confirm_discard(self):
        if not self.session.dirty:
            return True
        from .widgets import SaveChangesDialog
        name = self.session.path.name if self.session.path is not None else ""
        answer = SaveChangesDialog(self, name).exec_choice()
        if answer == "cancel":
            return False
        if answer == "save":
            return self.save()
        return True

    def open_file(self, target=None):
        if not target:
            target, _ = QFileDialog.getOpenFileName(self, tr("Открыть проект IS-2"), "",
                                                    "IS-2 (*.is2 *.xml);;" + tr("Все файлы") + " (*.*)")
        if not target or not self._confirm_discard():
            return
        try:
            issues = self.session.open(target)
        except Exception as exc:
            QMessageBox.critical(self, tr("Ошибка открытия"), str(exc))
            return
        remember_recent_file(target)
        doc = self.session.doc
        self.show_status(tr("Открыт: {name} — {count} действий; замечаний: {issues}").format(
            name=Path(target).name, count=len(doc.actions), issues=len(issues)))

    def new_coursework(self):
        if not self._confirm_discard():
            return
        name = QLineEdit(tr("Новый проект"))
        root_title = QLineEdit(tr("Проектировочный расчёт"))
        author = QLineEdit()
        dialog = FormDialog(self, tr("Новый проект с главным действием"), [
            ("name", tr("Название проекта"), name), ("root", tr("Главное действие"), root_title),
            ("author", tr("Автор"), author)])
        if dialog.exec() != FormDialog.Accepted:
            return
        try:
            doc = create_course_project(name.text(), root_title.text(), author=author.text())
        except Exception as exc:
            QMessageBox.warning(self, tr("Новый проект"), str(exc))
            return
        self.session.adopt(doc, None, saved=False, kind="new")
        self.show_status(tr("Проект создан. Добавляйте действия, параметры и сохраняйте .is2 через Ctrl+S"))

    def save(self):
        if self.session.doc is None:
            return False
        if self.session.path is None:
            return self.save_as()
        return self._save_to(self.session.path)

    def save_as(self):
        if self.session.doc is None:
            return False
        target, _ = QFileDialog.getSaveFileName(self, tr("Сохранить проект"), str(self.session.path or ""), "IS-2 (*.is2)")
        if not target:
            return False
        if not target.lower().endswith((".is2", ".xml")):
            target += ".is2"
        return self._save_to(Path(target))

    def _save_to(self, path):
        try:
            backup = self.session.save(path)
        except SessionError as exc:
            QMessageBox.warning(self, tr("Проверка не пройдена"), str(exc))
            return False
        except Exception as exc:
            QMessageBox.critical(self, tr("Ошибка сохранения"), str(exc))
            return False
        remember_recent_file(path)
        self.recovery.discard()
        self.feedback.saved(Path(path).name)
        text = tr("Сохранено: {path}").format(path=path)
        if backup is not None:
            text += " · " + tr("резервная копия: {name}").format(name=backup.path.name)
        self.show_status(text)
        return True

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls() and any(u.toLocalFile().lower().endswith((".is2", ".xml"))
                                               for u in event.mimeData().urls()):
            event.acceptProposedAction()

    def dropEvent(self, event):
        for url in event.mimeData().urls():
            path = url.toLocalFile()
            if path.lower().endswith((".is2", ".xml")):
                self.open_file(path)
                break

    def closeEvent(self, event):
        if not self._confirm_discard():
            event.ignore()
            return
        self.autosave.reset()
        self.autosave_writer.wait()
        self.recovery.discard()
        self.dock.shutdown()
        event.accept()

    # ---- autosave --------------------------------------------------------------------------------------
    def _autosave_now(self):
        s = self.session
        if s.doc is None or not s.dirty:
            return
        doc, path, snapshot = s.doc, s.path, s.snapshot
        try:
            payload = doc.to_bytes()
        except Exception as exc:
            self.show_status(tr("Автосохранение не удалось: {error}").format(error=exc))
            return
        to_file = self.autosave_to_file and path is not None and not doc.validate()
        backup_first = to_file and path not in self._autosave_backed_up and path.exists()
        title = path.name if path is not None else tr("Новый проект")
        recovery = self.recovery

        def work():
            recovery.write(payload, str(path) if path else None, title)
            if to_file:
                pz_autosave.check_payload(payload)
                if backup_first and path.read_bytes() != payload:
                    create_project_backup(path)
                pz_autosave.atomic_write(path, payload)
            return to_file

        def done(written, error):
            stamp = time.strftime("%H:%M")
            if error is not None:
                self.show_status(tr("Автосохранение не удалось: {error}").format(error=error))
                return
            if written:
                self._autosave_backed_up.add(path)
                if s.mark_saved_externally(snapshot):
                    self.feedback.saved(path.name, auto=True)
                self.show_status(tr("Автосохранено: {time}").format(time=stamp))
            else:
                self.show_status(tr("Копия для восстановления: {time}").format(time=stamp))
        self.autosave_writer.submit(work, done)

    def _offer_recovery(self, manual=False):
        try:
            found = self.recovery.orphans()
        except OSError:
            found = []
        if not found:
            if manual:
                QMessageBox.information(self, tr("Восстановление"), tr("Несохранённой работы для восстановления нет."))
            return
        for item in found:
            when = time.strftime("%d.%m.%Y %H:%M", time.localtime(item.saved_at))
            answer = QMessageBox.question(
                self, tr("Найдена несохранённая работа"),
                tr("PzKpfw был закрыт, не сохранив изменения в «{name}» ({time}). Открыть восстановленную копию?\n\n"
                   "Да — открыть копию, Нет — удалить её, Отмена — решить позже.").format(
                    name=item.title or tr("Новый проект"), time=when),
                QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel)
            if answer == QMessageBox.Cancel:
                return
            if answer == QMessageBox.No:
                self.recovery.remove(item)
                continue
            if not self._confirm_discard():
                return
            try:
                doc = ProjectDocument.from_bytes(item.payload_path.read_bytes())
            except Exception as exc:
                QMessageBox.critical(self, tr("Восстановление"), str(exc))
                return
            source = Path(item.source) if item.source else None
            doc.source_path = str(source) if source else None
            self.session.adopt(doc, source, saved=False, kind="restore")
            self.recovery.remove(item)
            self.show_status(tr("Восстановлено: {name}. Сохраните проект.").format(name=item.title or tr("Новый проект")))
            return

    # ---- menu -------------------------------------------------------------------------------------------
    def menu_entries(self):
        has = self.session.doc is not None
        when = (lambda f: f if has else None)
        recent = []
        for path in load_recent_files():
            recent.append((Path(path).name, (lambda p=path: self.open_file(p))))
        return [
            (tr("Проект"), [
                (tr("Новый проект с главным действием…"), self.new_coursework),
                (tr("Открыть…"), self.open_file),
                (tr("Сохранить"), when(self.save)),
                (tr("Сохранить как…"), when(self.save_as)),
                (tr("Резервные копии…"), when(self.show_backups)),
                (tr("Восстановить несохранённую работу…"), lambda: self._offer_recovery(manual=True)),
                ((("✓ " if self.autosave_to_file else "") + tr("Автосохранение в файл проекта")), self._toggle_autosave_to_file),
            ]),
            (tr("Последние файлы"), recent or [(tr("Нет последних файлов"), None)]),
            (tr("Проверка"), [
                (tr("Проверить проект"), when(self.validate_project)),
                (tr("Проверить модель"), when(self.check_model)),
            ]),
            (tr("Экспорт"), [
                (tr("Комплект проекта (схемы, формы, проверка)…"), when(self.export_kit)),
                (tr("Отчёт в DOCX…"), when(self.export_docx)),
                (tr("Схема СПД в SVG…"), when(self.export_spd_svg)),
                (tr("Лист декомпозиции в SVG…"), when(lambda: self.fresh_page("decomposition").export())),
                (tr("Все листы декомпозиции…"), when(lambda: self.fresh_page("decomposition").export_all())),
                (tr("Спецификации в HTML…"), when(lambda: self._export("specifications"))),
                (tr("Матрица в CSV…"), when(lambda: self._export("primary-matrix"))),
                (tr("Отчёт в HTML…"), when(lambda: self._export("report"))),
            ]),
            (tr("Модули"), [(tr("Управление модулями…"), self.dock.manage_modules)] + self.dock.menu_commands()),
            (tr("Вид"), [
                ((tr("Светлая тема") if self.theme == "dark" else tr("Тёмная тема")), self.toggle_theme),
                ((("✓ " if DiagramView.wheel_zooms else "") + tr("Колесо мыши — масштаб схемы")), self.toggle_wheel_zoom),
                ((("✓ " if hints.enabled() else "") + tr("Подсказки при наведении")), self.toggle_hints),
                (tr("Классический интерфейс (Дополнительно, XML, граф)…"), self.open_classic),
            ]),
            (tr("Виртуальный помощник Лелик"), [
                (tr("Показать экскурсию"), self.assistant.show_tour),
                (tr("Сменить облик"), self.assistant.toggle_skin),
            ]),
            (tr("Справка"), [(tr("О программе"), self.about)]),
        ]

    def _toggle_autosave_to_file(self):
        self.autosave_to_file = not self.autosave_to_file
        pz_autosave.save_settings(to_file=self.autosave_to_file)
        self.show_status(tr("Автосохранение в файл проекта: {state}").format(
            state=tr("включено") if self.autosave_to_file else tr("выключено")))

    def validate_project(self):
        issues = self.session.doc.validate(deep=True)
        if not issues:
            QMessageBox.information(self, tr("Проверка"), tr("Проект корректен: ИС-2 сможет его открыть."))
        else:
            QMessageBox.warning(self, tr("Проверка"), "\n".join(issues[:40]))

    def check_model(self):
        report = course_checklist(self.session.doc)
        notes = [tr("Действий: {actions} (элементарных: {elementary}); параметров: {parameters}; объектов: {objects}").format(
            actions=report["actions"], elementary=report["elementary_actions"], parameters=report["parameters"],
            objects=report["objects"])]
        for key, title in [("errors", tr("Ошибки XML")), ("missing_codes", tr("Действия без кода")),
                           ("missing_names", tr("Без имени")), ("empty_composite_actions", tr("Пустые составные действия")),
                           ("placeholder_actions", tr("Заглушки"))]:
            data = report[key]
            notes.append(title + ": " + (", ".join(map(str, data[:12])) + ("…" if len(data) > 12 else "") if data else tr("нет")))
        notes.extend(report["remarks"])
        QMessageBox.information(self, tr("Проверка модели"), "\n".join(notes))

    def _export(self, kind):
        from ..exports import write_export
        extension = {"specifications": ".html", "primary-matrix": ".csv", "report": ".html"}[kind]
        target, _ = QFileDialog.getSaveFileName(self, tr("Экспорт"), "", f"*{extension}")
        if not target:
            return
        try:
            write_export(self.session.doc, target, kind, source_path=self.session.path, overwrite=True)
            self.show_status(tr("Сохранено: {path}").format(path=target))
        except Exception as exc:
            QMessageBox.warning(self, tr("Ошибка экспорта"), str(exc))

    def export_spd_svg(self):
        target, _ = QFileDialog.getSaveFileName(self, tr("Схема проекта SVG"), "", "SVG (*.svg)")
        if not target:
            return
        page = self.pages["spd"]
        scene = build_course_scene(self.session.doc, page.focus_id, max_depth=page.depth)
        Path(target).write_text(scene_svg(scene, selected=page.selected_id), encoding="utf-8")
        self.show_status(tr("Схема SVG сохранена: {path}").format(path=target))

    def export_kit(self):
        from ..exports import export_report
        from ..specifications import form_html
        folder = QFileDialog.getExistingDirectory(self, tr("Папка комплекта проекта"))
        if not folder:
            return
        doc = self.session.doc
        path = Path(folder)
        names = ("kursovoy_spd.svg", "kursovoy_decomposition.svg", "kursovoy_forms.html", "kursovoy_report.html", "kursovoy_check.json")
        destinations = [path / name for name in names]
        if any(p.exists() for p in destinations) and QMessageBox.question(
                self, tr("Экспорт"), tr("Некоторые файлы существуют. Перезаписать?")) != QMessageBox.Yes:
            return
        try:
            documents = [scene_svg(build_course_scene(doc, max_depth=2)), scene_svg(build_course_scene(doc, max_depth=None)),
                         form_html(doc), export_report(doc), json.dumps(course_checklist(doc), ensure_ascii=False, indent=2)]
            for target, data in zip(destinations, documents):
                target.write_text(data, encoding="utf-8")
            self.show_status(tr("Комплект проекта сохранён: {path}").format(path=path))
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, tr("Экспорт"), str(exc))

    REPORT_COMMAND = "Отчёт по курсовой в DOCX…"      # registered by the «Помощник по курсовой» module

    def export_docx(self):
        """The DOCX report is needed only for the coursework, so it lives in the «Помощник по курсовой»
        module (since 1.3.2). This item stays where people look for it and runs the module's command."""
        for label, run in self.dock.menu_commands():
            if label == self.REPORT_COMMAND:
                run()
                return
        answer = QMessageBox.question(
            self, tr("Отчёт в DOCX"),
            tr("Отчёт по курсовой формирует модуль «Помощник по курсовой». Открыть управление модулями, "
               "чтобы установить, включить или обновить его (нужна версия 1.3.0)?"))
        if answer == QMessageBox.Yes:
            self.dock.manage_modules()

    def show_backups(self):
        path = self.session.path
        if path is None or not path.exists():
            QMessageBox.information(self, tr("Резервные копии"), tr("Сначала сохраните проект в файл .is2."))
            return
        from .backups_dialog import BackupsDialog
        BackupsDialog(self, path).exec()

    def open_classic(self):
        """The classic (Tk) window has the pages not moved to the new interface yet."""
        if self.session.dirty:
            if QMessageBox.question(self, tr("Классический интерфейс"),
                                    tr("Сначала сохранить проект? Классический интерфейс откроет файл с диска.")) == QMessageBox.Yes:
                if not self.save():
                    return
        args = [sys.executable, "-m", "is2_re.app", "--classic"]
        if self.session.path is not None:
            args.append(str(self.session.path))
        import os
        import is2_re
        env = dict(os.environ)
        package_root = str(Path(is2_re.__file__).resolve().parent.parent)
        env["PYTHONPATH"] = package_root + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
        try:
            subprocess.Popen(args, close_fds=True, env=env)
        except OSError as exc:
            QMessageBox.warning(self, tr("Классический интерфейс"), str(exc))

    def about(self):
        from .about import AboutDialog
        controls = wheel_hint(capital=True) + ". " + tr(
            "Перетаскивание — прокрутка, Ctrl+0 — вписать, Ctrl+1…6 — вкладки, двойной щелчок по блоку — его лист.")
        AboutDialog(self, controls).exec()
