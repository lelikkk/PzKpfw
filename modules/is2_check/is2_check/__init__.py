"""PzKpfw module «Помощник по курсовой» (id is2-check; until 1.4.0 «Проверка по правилам ИС-2»).

A panel on the right: the list of findings for the open project, refreshed
automatically after every change. Double-click a finding to see the block.
"""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from .rules import Finding, check, hoist_branch_arguments, hoist_summary

__all__ = ["register", "check", "Finding"]

LEVEL_LABEL = {"error": "Ошибка", "warning": "Внимание", "info": "Совет"}
LEVEL_MARK = {"error": "✖", "warning": "▲", "info": "•"}


class CheckPanel:
    def __init__(self, api, frame):
        self.api = api
        self.findings: list[Finding] = []
        self.auto = tk.BooleanVar(value=True)
        self.show = {level: tk.BooleanVar(value=True) for level in LEVEL_LABEL}

        top = ttk.Frame(frame)
        top.pack(fill="x")
        ttk.Button(top, text="Проверить", style="Primary.TButton", command=self.run).pack(side="left")
        ttk.Checkbutton(top, text="Сразу после правок", variable=self.auto).pack(side="left", padx=(10, 0))
        self.hoist = ttk.Button(frame, text="Перенести аргументы ветвей на альтернативы", command=self.hoist_arguments,
                                state="disabled")
        self.hoist.pack(fill="x", pady=(6, 0))
        ttk.Button(frame, text="Отчёт по курсовой в DOCX…", command=lambda: _report(api)).pack(fill="x", pady=(6, 0))
        self.summary = ttk.Label(frame, text="Откройте проект .is2.", style="Muted.TLabel", wraplength=340, justify="left")
        self.summary.pack(fill="x", pady=(8, 4))
        filters = ttk.Frame(frame)
        filters.pack(fill="x", pady=(0, 6))
        for level, label in LEVEL_LABEL.items():
            ttk.Checkbutton(filters, text=f"{LEVEL_MARK[level]} {label}", variable=self.show[level],
                            command=self._fill).pack(side="left", padx=(0, 10))

        body = ttk.Frame(frame)
        body.pack(fill="both", expand=True)
        scroll = ttk.Scrollbar(body)
        scroll.pack(side="right", fill="y")
        self.tree = ttk.Treeview(body, columns=("code", "message"), show="headings", yscrollcommand=scroll.set,
                                 selectmode="browse")
        scroll.configure(command=self.tree.yview)
        self.tree.heading("code", text="Блок")
        self.tree.heading("message", text="Замечание")
        self.tree.column("code", width=70, stretch=False, anchor="w")
        self.tree.column("message", width=300, stretch=True, anchor="w")
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<Double-1>", self._open)
        self.tree.bind("<Return>", self._open)
        self.tree.bind("<<TreeviewSelect>>", self._describe)
        self.detail = ttk.Label(frame, text="", wraplength=340, justify="left")
        self.detail.pack(fill="x", pady=(6, 0))
        frame.bind("<Configure>", self._wrap, add="+")
        self._colours()

    def _wrap(self, event):
        width = max(200, event.width - 20)
        self.summary.configure(wraplength=width)
        self.detail.configure(wraplength=width)

    def _colours(self):
        p = self.api.palette()
        dark = p.get("bg", "#ffffff").lower() < "#808080"
        self.tree.tag_configure("error", foreground="#ff6b61" if dark else "#c62828")
        self.tree.tag_configure("warning", foreground="#e3b341" if dark else "#9a6700")
        self.tree.tag_configure("info", foreground=p.get("muted", "#888888"))

    def changed(self):
        if self.auto.get() and self.visible():
            self.run()

    def visible(self):
        return self.handle is not None and self.handle.visible()

    handle = None

    def run(self):
        doc = self.api.document()
        if doc is None:
            self.findings = []
            self.summary.configure(text="Откройте проект .is2.")
            self._fill()
            return
        self.findings = check(doc.root)
        self.hoist.configure(state="normal" if any(f.rule == "branch-arg" for f in self.findings) else "disabled")
        counts = {level: sum(1 for f in self.findings if f.level == level) for level in LEVEL_LABEL}
        if not self.findings:
            text = "Замечаний нет: проект соответствует правилам."
        else:
            text = (f"Ошибок: {counts['error']}   Внимание: {counts['warning']}   Советов: {counts['info']}"
                    + ("\nОшибки нужно исправить: ИС-2 может не открыть файл или курсовую не примут."
                       if counts["error"] else ""))
        self.summary.configure(text=text)
        self._colours()
        self._fill()

    def hoist_arguments(self):
        doc = self.api.document()
        summary = hoist_summary(doc) if doc is not None else []
        if summary:
            self.api.preview_change("Аргументы ветвей перенесены на альтернативы", summary,
                                    lambda d: hoist_branch_arguments(d.root))
        self.run()

    def _fill(self):
        self.tree.delete(*self.tree.get_children())
        for index, finding in enumerate(self.findings):
            if not self.show[finding.level].get():
                continue
            self.tree.insert("", "end", iid=str(index), tags=(finding.level,),
                             values=(f"{LEVEL_MARK[finding.level]} {finding.code}", finding.message))

    def _current(self):
        selection = self.tree.selection()
        if not selection:
            return None
        return self.findings[int(selection[0])]

    def _describe(self, _event=None):
        finding = self._current()
        if finding is None:
            self.detail.configure(text="")
            return
        where = f"{finding.code}: " if finding.code else ""
        hint = "  Двойной щелчок — показать блок." if finding.action_id else ""
        self.detail.configure(text=f"{LEVEL_LABEL[finding.level]}. {where}{finding.message}.{hint}")

    def _open(self, _event=None):
        finding = self._current()
        if finding is not None and finding.action_id:
            self.api.select_action(finding.action_id)


def _report(api):
    from .report_ui import export          # python-docx and Pillow are loaded only when a report is made
    export(api)


def register(api):
    from .report_ui import COMMAND
    api.add_menu_command(COMMAND, lambda: _report(api))
    if getattr(api, "toolkit", "tk") == "qt":
        from .qt_panel import register_qt
        return register_qt(api)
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
    api.on_theme_changed(panel._colours)

    def run_from_menu():
        handle.show()
        panel.run()
    api.add_menu_command("Проверить по правилам ИС-2", run_from_menu)
