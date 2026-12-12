"""«Отчёт по курсовой в DOCX…»: the options dialog, the file name, writing in the background.

The report itself is report.py (moved here from the program in 1.3.2: it is needed only for the coursework).
The author, the group and the topic are remembered between runs in the module's data folder.
"""
from __future__ import annotations

import json
from pathlib import Path

from .report import ReportOptions, write_docx_report

COMMAND = "Отчёт по курсовой в DOCX…"           # the program's «Отчёт в DOCX…» item looks for this label
SECTIONS = (("diagrams", "Функциональная диаграмма (листы декомпозиции)"), ("forms", "Формы A, B, C, D, D1, D2 и схема данных"),
            ("matrix", "Матричная диаграмма в приложении"), ("placeholders", "Разделы 9–10 для ручного заполнения"))
TEXT_FIELDS = (("author", "ФИО", "Иванов Иван Иванович"), ("group", "Группа", "ИДБ-24-17"),
               ("topic", "Тема", "тема курсовой работы"),
               ("source", "Пособие", "для формы C: название, авторы, год"))


# ---- remembered fields -----------------------------------------------------------------------------
def _settings_path(api) -> Path:
    return Path(api.data_dir) / "report.json"          # ModuleAPI.data_dir is a property


def load_fields(api, doc) -> dict:
    try:
        data = json.loads(_settings_path(api).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    data = data if isinstance(data, dict) else {}
    topic = (data.get("topics") or {}).get(str(api.project_path() or ""), "") or (doc.root.get("name", "") if doc is not None else "")
    return {"author": data.get("author", ""), "group": data.get("group", ""), "topic": topic,
            "source": data.get("source", ""),
            **{key: bool(data.get(key, True)) for key, _label in SECTIONS}}


def save_fields(api, fields: dict) -> None:
    path = _settings_path(api)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        data = data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        data = {}
    data.update({k: v for k, v in fields.items() if k != "topic"})
    project = str(api.project_path() or "")
    if project:
        data.setdefault("topics", {})[project] = fields.get("topic", "")
    try:
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass


def options_from(fields: dict) -> ReportOptions:
    return ReportOptions(author=fields.get("author", "").strip(), group=fields.get("group", "").strip(),
                         topic=fields.get("topic", "").strip(), source=fields.get("source", "").strip(), **{key: bool(fields.get(key, True)) for key, _ in SECTIONS})


def default_target(api) -> str:
    project = api.project_path()
    if project:
        project = Path(project)
        return str(project.with_name(project.stem + " — отчёт.docx"))
    return "отчёт.docx"


def write_in_background(api, target, fields, done, failed):
    """A copy of the project is written, so editing during the export changes nothing in the report."""
    doc = api.document().clone()
    source = api.project_path()
    api.run_in_background(lambda: write_docx_report(doc, target, options_from(fields), source_path=source) or target,
                          done, failed)


# ---- Qt -------------------------------------------------------------------------------------------
def export_qt(api):
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QDesktopServices
    from PySide6.QtWidgets import (QApplication, QCheckBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
                                   QLabel, QLineEdit, QMessageBox, QVBoxLayout)
    doc = api.document()
    parent = QApplication.activeWindow()
    if doc is None:
        QMessageBox.information(parent, "Отчёт по курсовой", "Сначала откройте проект .is2.")
        return
    fields = load_fields(api, doc)
    dialog = QDialog(parent)
    dialog.setWindowTitle("Отчёт по курсовой в DOCX")
    dialog.setMinimumWidth(480)
    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(20, 18, 20, 16)
    form = QFormLayout()
    edits = {}
    for key, caption, placeholder in TEXT_FIELDS:
        edit = QLineEdit(fields[key])
        edit.setPlaceholderText(placeholder)
        form.addRow(caption, edit)
        edits[key] = edit
    layout.addLayout(form)
    boxes = {}
    for key, caption in SECTIONS:
        box = QCheckBox(caption)
        box.setChecked(fields[key])
        layout.addWidget(box)
        boxes[key] = box
    note = QLabel("Отчёт по образцу курсовой: титульный лист СТАНКИНа, листы декомпозиции, формы A–D2 и схема "
                  "данных из проекта, матричная диаграмма в приложении. Описание таблиц пособия и программную "
                  "реализацию дополните вручную. Поля запоминаются.")
    note.setWordWrap(True)
    note.setProperty("muted", True)
    layout.addWidget(note)
    buttons = QDialogButtonBox()
    make = buttons.addButton("Сформировать…", QDialogButtonBox.AcceptRole)
    make.setProperty("primary", True)
    buttons.addButton("Отмена", QDialogButtonBox.RejectRole)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    if dialog.exec() != QDialog.Accepted:
        return
    fields = {**{k: e.text() for k, e in edits.items()}, **{k: b.isChecked() for k, b in boxes.items()}}
    save_fields(api, fields)
    target, _ = QFileDialog.getSaveFileName(parent, "Сохранить отчёт", default_target(api), "Документ Word (*.docx)")
    if not target:
        return
    if not target.lower().endswith(".docx"):
        target += ".docx"
    api.notify("Формирую отчёт…")

    def done(path):
        api.notify("Отчёт сохранён: " + str(path))
        box = QMessageBox(QMessageBox.Information, "Отчёт по курсовой",
                          "Отчёт сохранён:\n" + str(path) + "\n\nПроверьте схемы и формы и заполните оставленные разделы.",
                          parent=parent)
        open_button = box.addButton("Открыть", QMessageBox.AcceptRole)
        box.addButton("Закрыть", QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is open_button:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def failed(exc):
        QMessageBox.warning(parent, "Отчёт по курсовой", f"Отчёт не создан: {exc}")
    write_in_background(api, target, fields, done, failed)


# ---- classic (Tk) interface --------------------------------------------------------------------------
def export_tk(api):
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk
    doc = api.document()
    root = tk._default_root
    if doc is None:
        messagebox.showinfo("Отчёт по курсовой", "Сначала откройте проект .is2.", parent=root)
        return
    fields = load_fields(api, doc)
    window = tk.Toplevel(root)
    window.title("Отчёт по курсовой в DOCX")
    window.transient(root)
    body = ttk.Frame(window, padding=14)
    body.grid(sticky="nsew")
    variables = {}
    for row, (key, caption, _placeholder) in enumerate(TEXT_FIELDS):
        variables[key] = tk.StringVar(value=fields[key])
        ttk.Label(body, text=caption).grid(row=row, column=0, sticky="w", padx=(0, 10), pady=4)
        ttk.Entry(body, textvariable=variables[key], width=52).grid(row=row, column=1, sticky="ew", pady=4)
    for row, (key, caption) in enumerate(SECTIONS, start=len(TEXT_FIELDS)):
        variables[key] = tk.BooleanVar(value=fields[key])
        ttk.Checkbutton(body, text=caption, variable=variables[key]).grid(row=row, column=0, columnspan=2, sticky="w", pady=3)
    result = {}

    def accept():
        result.update({k: v.get() for k, v in variables.items()})
        window.destroy()
    buttons = ttk.Frame(body)
    buttons.grid(row=len(TEXT_FIELDS) + len(SECTIONS), column=0, columnspan=2, sticky="e", pady=(12, 0))
    ttk.Button(buttons, text="Отмена", command=window.destroy).pack(side="right", padx=(6, 0))
    ttk.Button(buttons, text="Сформировать…", command=accept).pack(side="right")
    body.columnconfigure(1, weight=1)
    window.bind("<Escape>", lambda _e: window.destroy())
    window.grab_set()
    window.wait_window()
    if not result:
        return
    save_fields(api, result)
    default = Path(default_target(api))
    target = filedialog.asksaveasfilename(parent=root, title="Сохранить отчёт", defaultextension=".docx",
                                          initialdir=str(default.parent), initialfile=default.name,
                                          filetypes=[("Документ Word", "*.docx")])
    if not target:
        return
    api.notify("Формирую отчёт…")
    write_in_background(api, target, result,
                        lambda path: messagebox.showinfo("Отчёт по курсовой", "Отчёт сохранён:\n" + str(path), parent=root),
                        lambda exc: messagebox.showerror("Отчёт по курсовой", f"Отчёт не создан: {exc}", parent=root))


def export(api):
    return export_qt(api) if getattr(api, "toolkit", "tk") == "qt" else export_tk(api)
