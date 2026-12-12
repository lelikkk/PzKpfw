"""«Декомпозиция»: the IS-2 sheets (Полная диаграмма, z11, z32, …)."""
from __future__ import annotations

import re
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QCheckBox, QFileDialog, QMessageBox, QTabBar, QVBoxLayout, QWidget

from ..coursework import sheet_actions, sheet_parent
from ..decomposition_view import diagram_svg, primitives
from ..i18n import tr
from ..specifications import action_code
from .diagram import DiagramView, SheetScene, wheel_hint
from .widgets import FlowLayout, button, label


class DecompositionPage(QWidget):
    def __init__(self, window):
        super().__init__()
        self.setObjectName("Page")
        self.window = window
        self.focus = None
        self._keys = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        bar = QWidget()
        flow = FlowLayout(bar)
        self.codes = QCheckBox(tr("Коды"))
        self.codes.setChecked(True)
        self.symbols = QCheckBox(tr("Структурные символы"))
        self.symbols.setChecked(True)
        for box in (self.codes, self.symbols):
            box.toggled.connect(lambda _v: self.draw())
            flow.addWidget(box)
        self.export_button = button(tr("Сохранить лист SVG…"), self.export)
        self.export_all_button = button(tr("Все листы SVG…"), self.export_all)
        flow.add_right(self.export_button)
        flow.add_right(self.export_all_button)
        flow.add_right(button(tr("Вписать"), lambda: self.view.fit()))
        layout.addWidget(bar)
        self.tabs = QTabBar()
        self.tabs.setExpanding(False)
        self.tabs.setDrawBase(False)
        self.tabs.setUsesScrollButtons(True)
        self.tabs.currentChanged.connect(self._tab_changed)
        layout.addWidget(self.tabs)
        self.view = DiagramView(scene_class=SheetScene)
        self.view.opened.connect(self._open)
        self.view.selected.connect(lambda ident: self.view.diagram.select(ident))
        layout.addWidget(self.view, 1)
        self.hint = label("", muted=True)
        self.hint.setProperty("hint", True)
        layout.addWidget(self.hint)
        self.update_hint()

    def update_hint(self):
        self.hint.setText(tr("Двойной щелчок по блоку открывает его лист, по заголовку листа — возвращает назад. {wheel}.").format(
            wheel=wheel_hint(capital=True)))

    @property
    def doc(self):
        return self.window.session.doc

    def refresh(self, event=None):
        keys = [None] + (sheet_actions(self.doc) if self.doc is not None else [])
        if self.focus not in keys:
            self.focus = None
        titles = [tr("Полная диаграмма")] + [action_code(self.doc.action(i)) for i in keys[1:]] if self.doc else []
        self.tabs.blockSignals(True)
        if keys != self._keys or [self.tabs.tabText(i) for i in range(self.tabs.count())] != titles:
            while self.tabs.count():
                self.tabs.removeTab(0)
            for key, title in zip(keys, titles):
                index = self.tabs.addTab(title)
                if key is not None:
                    self.tabs.setTabToolTip(index, tr("Лист {code}: {name}").format(
                        code=title, name=self.doc.action(key).get("name", "")))
            self._keys = keys
        self.tabs.setCurrentIndex(keys.index(self.focus) if self.doc else -1)
        self.tabs.blockSignals(False)
        for widget in (self.export_button, self.export_all_button):
            widget.setEnabled(self.doc is not None)
        fit = getattr(event, "kind", "") in ("open", "new", "restore")
        self.draw(fit=fit)

    def set_theme(self):
        self.draw()

    def draw(self, *, fit=False):
        if self.doc is None:
            self.view.diagram.populate(None, theme=self.window.theme,
                                       placeholder=(tr("Откройте или создайте проект"), ""))
            return
        state = self.view.keep_view()
        ops, width, height = primitives(self.doc, self.focus, show_codes=self.codes.isChecked(),
                                        show_symbols=self.symbols.isChecked())
        kinds = {n.get("id", ""): n.get("type") for n in self.doc.actions}
        self.view.diagram.populate_primitives(ops, width, height, theme=self.window.theme, kinds=kinds)
        if fit:
            QTimer.singleShot(0, lambda: self.view.fit(animate=False))
        else:
            self.view.restore_view(state)

    def _tab_changed(self, index):
        if 0 <= index < len(self._keys):
            self.focus = self._keys[index]
            self.draw(fit=True)

    def _open(self, ident):
        if self.doc is None:
            return
        if ident == self.focus and ident is not None:
            # Double click on the sheet's own head block: go back up to the sheet
            # (or the full diagram) it was opened from and select it there.
            target = sheet_parent(self.doc, ident)
            if target in self._keys:
                self.tabs.setCurrentIndex(self._keys.index(target))
                self.view.diagram.select(ident)
                QTimer.singleShot(0, lambda: self.view.center_on(ident))
            return
        if ident in self._keys:
            self.tabs.setCurrentIndex(self._keys.index(ident))

    def export(self):
        if self.doc is None:
            return
        path, _ = QFileDialog.getSaveFileName(self, tr("Сохранить лист SVG"), "", "SVG (*.svg)")
        if not path:
            return
        try:
            Path(path).write_text(diagram_svg(self.doc, self.focus, show_codes=self.codes.isChecked(),
                                              show_symbols=self.symbols.isChecked()), encoding="utf-8")
            self.window.show_status(tr("Схема SVG сохранена: {path}").format(path=path))
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, tr("Экспорт"), str(exc))

    def export_all(self):
        if self.doc is None:
            return
        folder = QFileDialog.getExistingDirectory(self, tr("Папка для диаграмм SVG"))
        if not folder:
            return
        targets = [(Path(folder) / "00_full_diagram.svg", None)]
        for ident in self._keys[1:]:
            code = action_code(self.doc.action(ident))
            safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", code).strip("._") or "action"
            targets.append((Path(folder) / f"sheet_{ident}_{safe}.svg", ident))
        if any(p.exists() for p, _ in targets) and QMessageBox.question(
                self, tr("Экспорт"), tr("Некоторые SVG-файлы уже существуют. Перезаписать?")) != QMessageBox.Yes:
            return
        try:
            for path, ident in targets:
                path.write_text(diagram_svg(self.doc, ident, show_codes=self.codes.isChecked(),
                                            show_symbols=self.symbols.isChecked()), encoding="utf-8")
            self.window.show_status(tr("Сохранено SVG-файлов: {count}").format(count=len(targets)))
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, tr("Экспорт"), str(exc))
