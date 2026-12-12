"""The check panel for the Qt interface."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QCheckBox, QHBoxLayout, QHeaderView, QLabel, QPushButton, QTreeWidget, QTreeWidgetItem,
                               QVBoxLayout)

from .rules import check, hoist_branch_arguments, hoist_summary

LEVEL_LABEL = {"error": "Ошибка", "warning": "Внимание", "info": "Совет"}
LEVEL_MARK = {"error": "✖", "warning": "▲", "info": "•"}
HOIST_TOOLTIP = ("Правило преподавателя: у блоков внутри ветвей альтернативы аргументов нет, "
                 "все их аргументы стоят у самой альтернативы ячейками «?». Кнопка снимает «+» с блоков ветвей "
                 "и ставит «?» на альтернативу (с предпросмотром, отменяется Ctrl+Z).")



class CheckPanel:
    def __init__(self, api, frame):
        self.api = api
        self.handle = None
        self.findings = []
        layout = frame.layout() or QVBoxLayout(frame)
        top = QHBoxLayout()
        run = QPushButton("Проверить")
        run.setProperty("primary", True)
        run.clicked.connect(self.run)
        top.addWidget(run)
        self.auto = QCheckBox("Сразу после правок")
        self.auto.setChecked(True)
        top.addWidget(self.auto)
        top.addStretch(1)
        layout.addLayout(top)
        report = QPushButton("Отчёт по курсовой в DOCX…")
        report.setToolTip("Отчёт по курсовой в DOCX по образцу: титульный лист, листы декомпозиции, формы A–D2, "
                          "схема данных, матричная диаграмма в приложении")
        report.clicked.connect(self.report)
        self.hoist = QPushButton("Перенести аргументы ветвей")
        self.hoist.setToolTip(HOIST_TOOLTIP)
        self.hoist.clicked.connect(self.hoist_arguments)
        self.hoist.setEnabled(False)
        layout.addWidget(self.hoist)
        layout.addWidget(report)
        self.summary = QLabel("Откройте проект .is2.")
        self.summary.setWordWrap(True)
        self.summary.setProperty("muted", True)
        layout.addWidget(self.summary)
        filters = QHBoxLayout()
        self.show = {}
        for level, text in LEVEL_LABEL.items():
            box = QCheckBox(f"{LEVEL_MARK[level]} {text}")
            box.setChecked(True)
            box.toggled.connect(lambda _v: self._fill())
            self.show[level] = box
            filters.addWidget(box)
        filters.addStretch(1)
        layout.addLayout(filters)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Блок", "Замечание"])
        self.tree.setRootIsDecorated(False)
        self.tree.setWordWrap(True)
        self.tree.setUniformRowHeights(False)
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.tree.header().setSectionResizeMode(1, QHeaderView.Stretch)
        self.tree.itemDoubleClicked.connect(self._open)
        self.tree.itemActivated.connect(self._open)
        layout.addWidget(self.tree, 1)
        hint = QLabel("Двойной щелчок по замечанию показывает блок на схеме.")
        hint.setProperty("muted", True)
        hint.setWordWrap(True)
        layout.addWidget(hint)

    def visible(self):
        return self.handle is not None and self.handle.visible()

    def changed(self):
        if self.auto.isChecked() and self.visible():
            self.run()

    def run(self):
        doc = self.api.document()
        if doc is None:
            self.findings = []
            self.hoist.setEnabled(False)
            self.summary.setText("Откройте проект .is2.")
            self._fill()
            return
        self.findings = check(doc.root)
        self.hoist.setEnabled(any(f.rule == "branch-arg" for f in self.findings))
        counts = {level: sum(1 for f in self.findings if f.level == level) for level in LEVEL_LABEL}
        if not self.findings:
            self.summary.setText("Замечаний нет: проект соответствует правилам.")
        else:
            self.summary.setText(f"Ошибок: {counts['error']}   Внимание: {counts['warning']}   Советов: {counts['info']}"
                                 + ("\nОшибки нужно исправить: ИС-2 может не открыть файл или курсовую не примут."
                                    if counts["error"] else ""))
        self._fill()

    def _fill(self):
        p = self.api.palette()
        dark = p.get("bg", "#ffffff").lower() < "#808080"
        colours = {"error": "#ff6b61" if dark else "#c62828", "warning": "#e3b341" if dark else "#9a6700",
                   "info": p.get("muted", "#888888")}
        self.tree.clear()
        for finding in self.findings:
            if not self.show[finding.level].isChecked():
                continue
            item = QTreeWidgetItem([f"{LEVEL_MARK[finding.level]} {finding.code}", finding.message])
            item.setForeground(0, QColor(colours[finding.level]))
            item.setToolTip(1, finding.message)
            item.setData(0, Qt.UserRole, finding.action_id)
            self.tree.addTopLevelItem(item)

    def hoist_arguments(self):
        doc = self.api.document()
        summary = hoist_summary(doc) if doc is not None else []
        if not summary:
            self.run()
            return
        self.api.preview_change("Аргументы ветвей перенесены на альтернативы", summary,
                                lambda d: hoist_branch_arguments(d.root))
        self.run()

    def report(self):
        from .report_ui import export          # python-docx and Pillow are loaded only when a report is made
        export(self.api)

    def _open(self, item, _column=0):
        ident = item.data(0, Qt.UserRole)
        if ident:
            self.api.select_action(ident)


def register_qt(api):
    holder = {}

    def build(frame):
        holder["panel"] = CheckPanel(api, frame)

    handle = api.add_side_panel("Помощник по курсовой", build, button="✓ Курсовая",
                                tooltip="Помощник по курсовой: проверка по правилам ИС-2 и отчёт DOCX")
    panel = holder.get("panel")
    if panel is None:
        return
    panel.handle = handle
    handle.on_show(panel.run)
    api.on_document_changed(panel.changed)
    api.on_theme_changed(panel._fill)

    def run_from_menu():
        handle.show()
        panel.run()
    api.add_menu_command("Проверить по правилам ИС-2", run_from_menu)
