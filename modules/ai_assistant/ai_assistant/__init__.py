"""PzKpfw module «ИИ-помощник»: a chat panel on the right of the editor.

The assistant sees the open project (structure, functions/arguments,
parameters and the findings of «Помощник по курсовой» if that module is
installed), answers questions and proposes edits. Edits are shown as a list
and applied only after the user confirms; one Ctrl+Z undoes them.

The API key is entered by the user and kept in the Windows Credential
Manager (see is2_re.secrets_store); it can be replaced or removed at any time.
"""
from __future__ import annotations

import json
import queue
import threading
import tkinter as tk
import webbrowser
from tkinter import messagebox, ttk

from .context import SYSTEM_PROMPT, check_findings, describe_project
from .edits import EditError, EditPlan, parse_edit_blocks, strip_edit_blocks
from .providers import (COMPATIBLE_PRESETS, PROVIDERS, ChatError, ChatRequest, list_models, stream_chat)

HISTORY_LIMIT = 20
QUICK_PROMPTS = (
    ("Проверь декомпозицию", "Проверь мою декомпозицию по правилам ИС-2 и курсовой. Перечисли ошибки по блокам и предложи исправления."),
    ("Объясни выбранный блок", "Объясни выбранный блок: что он делает, правильно ли заданы тип, степень формализации, функция, аргументы и Примечание."),
    ("Что дальше?", "Что мне делать дальше в этой курсовой? Дай короткий план следующих шагов."),
)


class Settings:
    def __init__(self, path):
        self.path = path
        self.data = {"provider": "anthropic", "models": {}, "base_url": PROVIDERS["compatible"].base_url,
                     "attach_project": True}
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                self.data.update(loaded)
        except (OSError, ValueError):
            pass

    def save(self):
        try:
            self.path.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError:
            pass

    @property
    def provider(self):
        return PROVIDERS.get(self.data.get("provider"), PROVIDERS["anthropic"])

    def model(self, provider):
        stored = (self.data.get("models") or {}).get(provider.key)
        return stored or (provider.models[0] if provider.models else "")

    def set_model(self, provider, model):
        self.data.setdefault("models", {})[provider.key] = model
        self.save()


class KeyDialog(tk.Toplevel):
    """Enter, replace or delete the API key of a provider."""

    def __init__(self, panel, provider):
        super().__init__(panel.frame.winfo_toplevel())
        self.panel, self.provider, self.api = panel, provider, panel.api
        self.title(f"Ключ API — {provider.label}")
        self.transient(panel.frame.winfo_toplevel())
        self.resizable(False, False)
        outer = ttk.Frame(self, padding=16)
        outer.pack(fill="both", expand=True)
        current = self.api.get_secret(provider.key) or ""
        from is2_re.secrets_store import mask
        state = f"Сейчас сохранён ключ {mask(current)}" if current else "Ключ ещё не сохранён."
        ttk.Label(outer, text=state, style="AppAccent.TLabel").pack(anchor="w")
        where = ("Ключ хранится в диспетчере учётных данных Windows (зашифрован Windows для вашей учётной записи). "
                 "В файлы программы и проекта он не попадает."
                 if self.api.secret_storage() == "windows" else
                 "Ключ хранится в файле настроек PzKpfw, доступном только вашей учётной записи.")
        ttk.Label(outer, text=where, style="Muted.TLabel", wraplength=440, justify="left").pack(anchor="w", pady=(6, 10))
        if provider.key == "compatible":
            ttk.Label(outer, text="Адрес сервиса (OpenAI-совместимый, …/v1):").pack(anchor="w")
            self.base = tk.StringVar(value=panel.settings.data.get("base_url") or provider.base_url)
            row = ttk.Frame(outer)
            row.pack(fill="x", pady=(2, 8))
            ttk.Entry(row, textvariable=self.base, width=40).pack(side="left", fill="x", expand=True)
            preset = ttk.Combobox(row, values=list(COMPATIBLE_PRESETS), state="readonly", width=20)
            preset.set("Готовые адреса…")
            preset.pack(side="left", padx=(6, 0))
            preset.bind("<<ComboboxSelected>>", lambda _e: self.base.set(COMPATIBLE_PRESETS[preset.get()]))
        else:
            self.base = None
        ttk.Label(outer, text="Новый ключ:" if current else "Ключ:").pack(anchor="w")
        self.value = tk.StringVar()
        entry = ttk.Entry(outer, textvariable=self.value, show="•", width=52)
        entry.pack(fill="x", pady=(2, 4))
        self.reveal = tk.BooleanVar(value=False)
        ttk.Checkbutton(outer, text="Показать", variable=self.reveal,
                        command=lambda: entry.configure(show="" if self.reveal.get() else "•")).pack(anchor="w")
        if provider.key_url:
            link = ttk.Label(outer, text="Где взять ключ: " + provider.key_url, style="Muted.TLabel", cursor="hand2")
            link.pack(anchor="w", pady=(8, 0))
            link.bind("<Button-1>", lambda _e: webbrowser.open(provider.key_url))
        if not provider.needs_key:
            ttk.Label(outer, text="Локальным серверам (Ollama, LM Studio) ключ обычно не нужен.",
                      style="Muted.TLabel").pack(anchor="w", pady=(4, 0))
        buttons = ttk.Frame(outer)
        buttons.pack(fill="x", pady=(14, 0))
        ttk.Button(buttons, text="Сохранить", style="Primary.TButton", command=self._save).pack(side="right")
        ttk.Button(buttons, text="Отмена", command=self.destroy).pack(side="right", padx=(0, 8))
        if current:
            ttk.Button(buttons, text="Удалить ключ", style="Danger.TButton", command=self._delete).pack(side="left")
        self.bind("<Return>", lambda _e: self._save())
        self.bind("<Escape>", lambda _e: self.destroy())
        entry.focus_set()

    def _save(self):
        if self.base is not None:
            url = self.base.get().strip().rstrip("/")
            if not url.startswith(("http://", "https://")):
                messagebox.showerror("Ключ API", "Адрес должен начинаться с http:// или https://", parent=self)
                return
            self.panel.settings.data["base_url"] = url
            self.panel.settings.save()
        value = self.value.get().strip()
        if value:
            try:
                self.api.set_secret(self.provider.key, value)
            except Exception as exc:
                messagebox.showerror("Ключ API", f"Не удалось сохранить ключ: {exc}", parent=self)
                return
        self.destroy()
        self.panel.update_state()

    def _delete(self):
        if not messagebox.askyesno("Ключ API", "Удалить сохранённый ключ?", parent=self):
            return
        try:
            self.api.delete_secret(self.provider.key)
        except Exception as exc:
            messagebox.showerror("Ключ API", f"Не удалось удалить ключ: {exc}", parent=self)
            return
        self.destroy()
        self.panel.update_state()

    @classmethod
    def open(cls, panel, provider):
        dialog = cls(panel, provider)
        dialog.grab_set()
        dialog.wait_window()


class AssistantPanel:
    def __init__(self, api, frame):
        self.api, self.frame = api, frame
        self.settings = Settings(api.data_dir / "settings.json")
        self.messages: list[dict] = []
        self._busy = False
        self._cancel = threading.Event()
        self._queue: queue.Queue = queue.Queue()
        self._reply = ""
        self._cards = []
        self.attach = tk.BooleanVar(value=bool(self.settings.data.get("attach_project", True)))

        # ---- provider and model
        row = ttk.Frame(frame)
        row.pack(fill="x")
        self.provider_box = ttk.Combobox(row, state="readonly", width=22,
                                         values=[p.label for p in PROVIDERS.values()])
        self.provider_box.pack(side="left")
        self.provider_box.bind("<<ComboboxSelected>>", self._provider_changed)
        self.key_button = ttk.Button(row, text="Ключ…", command=self._edit_key)
        self.key_button.pack(side="right")
        row2 = ttk.Frame(frame)
        row2.pack(fill="x", pady=(6, 0))
        ttk.Label(row2, text="Модель:", style="Muted.TLabel").pack(side="left")
        self.model = tk.StringVar()
        self.model_box = ttk.Combobox(row2, textvariable=self.model, width=24)
        self.model_box.pack(side="left", fill="x", expand=True, padx=(6, 4))
        self.model_box.bind("<<ComboboxSelected>>", lambda _e: self._model_changed())
        self.model_box.bind("<FocusOut>", lambda _e: self._model_changed())
        refresh = ttk.Button(row2, text="↻", width=3, command=self._load_models)
        refresh.pack(side="left")
        refresh._tooltip_text = "Загрузить список моделей сервиса"
        self.state_label = ttk.Label(frame, text="", style="Muted.TLabel", wraplength=340, justify="left")
        self.state_label.pack(fill="x", pady=(4, 6))

        # ---- input, quick prompts (packed from the bottom so they always stay visible)
        bottom = ttk.Frame(frame)
        bottom.pack(side="bottom", fill="x", pady=(6, 0))
        self.input = tk.Text(frame, height=3, wrap="word", padx=6, pady=4, undo=True, font="TkDefaultFont")
        self.input.pack(side="bottom", fill="x", pady=(6, 0))
        self.input.bind("<Return>", self._enter)
        self.input.bind("<KP_Enter>", self._enter)
        from is2_re.ui_layout import FlowRow
        quick = FlowRow(frame, gap=4, line_gap=4)
        quick.pack(side="bottom", fill="x", pady=(6, 0))
        quick.set_items([ttk.Button(quick, text=label, style="SheetTab.TButton", command=lambda p=prompt: self.send(p))
                         for label, prompt in QUICK_PROMPTS])

        # ---- transcript (takes the rest)
        body = ttk.Frame(frame)
        body.pack(fill="both", expand=True)
        scroll = ttk.Scrollbar(body)
        scroll.pack(side="right", fill="y")
        self.text = tk.Text(body, wrap="word", state="disabled", yscrollcommand=scroll.set, padx=8, pady=8,
                            borderwidth=0, highlightthickness=1, cursor="arrow", height=6, font="TkDefaultFont")
        self.text.pack(fill="both", expand=True)
        scroll.configure(command=self.text.yview)
        ttk.Checkbutton(bottom, text="Видит проект", variable=self.attach, command=self._attach_changed).pack(side="left")
        self.send_button = ttk.Button(bottom, text="Отправить", style="Primary.TButton", command=self._send_or_stop)
        self.send_button.pack(side="right")
        ttk.Button(bottom, text="Новый чат", command=self.clear).pack(side="right", padx=(0, 6))
        frame.bind("<Configure>", lambda e: self.state_label.configure(wraplength=max(200, e.width - 20)), add="+")

        self._select_provider(self.settings.provider)
        self.apply_colours()
        self._intro()

    # ---- appearance ----------------------------------------------------------------------------
    def apply_colours(self):
        p = self.api.palette()
        self.text.configure(background=p["field"], foreground=p["ink"], highlightbackground=p["border"],
                            insertbackground=p["ink"], selectbackground=p["selected"])
        self.input.configure(background=p["field"], foreground=p["ink"], insertbackground=p["ink"],
                             highlightthickness=1, highlightbackground=p["border"], highlightcolor=p["primary"],
                             borderwidth=0, selectbackground=p["selected"])
        self.text.tag_configure("who", foreground=p["muted"], spacing1=10, font=("Segoe UI", 9, "bold"))
        self.text.tag_configure("user", foreground=p["ink"], lmargin1=4, lmargin2=4)
        self.text.tag_configure("assistant", foreground=p["ink"], lmargin1=4, lmargin2=4, spacing3=2)
        self.text.tag_configure("note", foreground=p["muted"])
        self.text.tag_configure("error", foreground="#ff6b61" if p["bg"].lower() < "#808080" else "#c62828")
        self.text.tag_configure("code", font=("Consolas", 10), background=p["surface"])

    # ---- provider, model, key --------------------------------------------------------------------
    def _select_provider(self, provider):
        self.provider_box.set(provider.label)
        self.model_box.configure(values=list(provider.models) + [m for m in self.settings.data.get(
            "loaded_models", {}).get(provider.key, []) if m not in provider.models])
        self.model.set(self.settings.model(provider))
        self.update_state()

    def _provider_changed(self, _event=None):
        label = self.provider_box.get()
        provider = next(p for p in PROVIDERS.values() if p.label == label)
        self.settings.data["provider"] = provider.key
        self.settings.save()
        self._select_provider(provider)

    def _model_changed(self):
        value = self.model.get().strip()
        if value:
            self.settings.set_model(self.settings.provider, value)

    def _attach_changed(self):
        self.settings.data["attach_project"] = bool(self.attach.get())
        self.settings.save()

    def _key(self):
        try:
            return self.api.get_secret(self.settings.provider.key) or ""
        except Exception:
            return ""

    def update_state(self):
        provider = self.settings.provider
        if provider.needs_key and not self._key():
            self.state_label.configure(text="Нужен ключ API: нажмите «Ключ…». Запросы оплачиваются по тарифу сервиса.")
            self.key_button.configure(style="Primary.TButton")
        else:
            where = self.settings.data.get("base_url") if provider.key == "compatible" else provider.label
            self.state_label.configure(text=f"Готов. Сервис: {where}")
            self.key_button.configure(style="TButton")

    def _edit_key(self):
        KeyDialog.open(self, self.settings.provider)

    def _load_models(self):
        provider = self.settings.provider
        key, base = self._key(), self._base_url()
        self.state_label.configure(text="Загружаю список моделей…")

        def done(models):
            if not models:
                self.state_label.configure(text="Сервис не вернул список моделей; имя можно ввести вручную.")
                return
            self.settings.data.setdefault("loaded_models", {})[provider.key] = models
            self.settings.save()
            self._select_provider(provider)
            self.state_label.configure(text=f"Моделей: {len(models)}. Выберите в списке.")

        def failed(exc):
            self.state_label.configure(text=str(exc) if isinstance(exc, ChatError) else f"Не удалось: {exc}")
        self.api.run_in_background(lambda: list_models(provider, key, base), done, failed)

    def _base_url(self):
        return self.settings.data.get("base_url", "") if self.settings.provider.key == "compatible" else ""

    # ---- transcript ---------------------------------------------------------------------------------
    def _write(self, text, *tags):
        self.text.configure(state="normal")
        self.text.insert("end", text, tags)
        self.text.configure(state="disabled")
        self.text.see("end")

    def _intro(self):
        self._write("ИИ-помощник видит открытый проект и знает правила ИС-2. Спросите что-нибудь "
                    "или нажмите одну из кнопок ниже. Правки он только предлагает: вы смотрите список и "
                    "применяете кнопкой, отмена — Ctrl+Z.\n", "note")

    def clear(self):
        if self._busy:
            return
        self.messages.clear()
        for card in self._cards:
            card.destroy()
        self._cards.clear()
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.configure(state="disabled")
        self._intro()

    def _enter(self, event):
        if event.state & 0x0001:      # Shift+Enter: new line
            return None
        self._send_or_stop()
        return "break"

    def _send_or_stop(self):
        if self._busy:
            self._cancel.set()
            return
        text = self.input.get("1.0", "end").strip()
        if text:
            self.input.delete("1.0", "end")
            self.send(text)

    # ---- sending -------------------------------------------------------------------------------
    def system_prompt(self):
        doc = self.api.document()
        prompt = SYSTEM_PROMPT
        if self.attach.get() and doc is not None:
            selected_id = self.api.selected_action()
            prompt += "\n\nТЕКУЩИЙ ПРОЕКТ (обновляется перед каждым сообщением):\n" + describe_project(doc, selected_id)
            findings = check_findings(doc)
            if findings:
                prompt += "\n\n" + findings
        elif doc is None:
            prompt += "\n\nПроект сейчас не открыт."
        else:
            prompt += "\n\nПользователь не передал проект: отвечай без него."
        return prompt

    def send(self, text):
        if self._busy:
            return
        provider = self.settings.provider
        key = self._key()
        if provider.needs_key and not key:
            self._edit_key()
            key = self._key()
            if not key:
                return
        model = self.model.get().strip()
        if not model:
            messagebox.showinfo("ИИ-помощник", "Укажите модель (или нажмите ↻, чтобы загрузить список).",
                                parent=self.frame.winfo_toplevel())
            return
        self._model_changed()
        self.messages.append({"role": "user", "content": text})
        del self.messages[:-HISTORY_LIMIT]
        self._write("Вы\n", "who")
        self._write(text + "\n", "user")
        self._write("Помощник\n", "who")
        self.text.mark_set("reply_start", "end-1c")
        self.text.mark_gravity("reply_start", "left")
        self._reply = ""
        self._render_reply(streaming=True)
        request = ChatRequest(provider, model, self.system_prompt(), list(self.messages), key, self._base_url())
        self._busy = True
        self._cancel.clear()
        self.send_button.configure(text="Стоп")
        threading.Thread(target=self._worker, args=(request,), daemon=True).start()
        self.frame.after(40, self._poll)

    def _worker(self, request):
        try:
            for piece in stream_chat(request, self._cancel.is_set):
                self._queue.put(("piece", piece))
            self._queue.put(("done", None))
        except ChatError as exc:
            self._queue.put(("error", str(exc)))
        except Exception as exc:          # unexpected: report, do not crash the editor
            self._queue.put(("error", f"{type(exc).__name__}: {exc}"))

    def _poll(self):
        finished = None
        try:
            while True:
                kind, value = self._queue.get_nowait()
                if kind == "piece":
                    self._reply += value
                else:
                    finished = (kind, value)
                    break
        except queue.Empty:
            pass
        if finished is None and self._cancel.is_set():
            finished = ("cancelled", None)
        self._render_reply(streaming=finished is None)
        if finished is None:
            try:
                self.frame.after(60, self._poll)
            except tk.TclError:
                pass
            return
        self._busy = False
        self.send_button.configure(text="Отправить")
        kind, value = finished
        if kind == "error":
            self._write(value + "\n", "error")
            if self.messages and self.messages[-1]["role"] == "user":
                self.messages.pop()
            return
        if self._reply.strip():
            self.messages.append({"role": "assistant", "content": self._reply})
        if kind == "cancelled":
            self._write("(остановлено)\n", "note")
        self._show_edits(self._reply)

    def _render_reply(self, streaming):
        visible = strip_edit_blocks(self._reply)
        if "```pzkpfw-edit" in self._reply and streaming:
            visible = self._reply.split("```pzkpfw-edit", 1)[0].rstrip() + "\n\n… готовлю правки …"
        if streaming and not visible:
            visible = "…"
        self.text.configure(state="normal")
        self.text.delete("reply_start", "end-1c")
        self._insert_markdown(visible + "\n")
        self.text.configure(state="disabled")
        self.text.see("end")

    def _insert_markdown(self, text):
        """Plain text with `code` and ```code blocks``` set in a monospace font."""
        parts = text.split("```")
        for index, part in enumerate(parts):
            if index % 2 == 1:
                body = part.split("\n", 1)[1] if "\n" in part else part
                self.text.insert("end", body.rstrip("\n") + "\n", ("assistant", "code"))
                continue
            chunks = part.split("`")
            for k, chunk in enumerate(chunks):
                self.text.insert("end", chunk, ("assistant", "code") if k % 2 == 1 else ("assistant",))

    # ---- proposed edits -----------------------------------------------------------------------------
    def _show_edits(self, reply):
        for data in parse_edit_blocks(reply):
            try:
                plan = EditPlan.from_block(data)
            except EditError as exc:
                self._write(f"Предложенные правки не читаются: {exc}\n", "error")
                continue
            self._card(plan)

    def _card(self, plan):
        p = self.api.palette()
        card = tk.Frame(self.text, background=p["surface"], highlightthickness=1,
                        highlightbackground=p["primary"], padx=10, pady=8)
        tk.Label(card, text="Предложение правок", background=p["surface"], foreground=p["primary"],
                 font=("Segoe UI", 9, "bold")).pack(anchor="w")
        tk.Label(card, text=plan.summary, background=p["surface"], foreground=p["ink"], justify="left",
                 wraplength=max(220, self.text.winfo_width() - 80)).pack(anchor="w", pady=(2, 2))
        lines = plan.lines[:6] + ([f"… и ещё {len(plan.lines) - 6}"] if len(plan.lines) > 6 else [])
        tk.Label(card, text="\n".join("• " + line for line in lines), background=p["surface"], foreground=p["muted"],
                 justify="left", wraplength=max(220, self.text.winfo_width() - 80)).pack(anchor="w")
        status = tk.Label(card, text="", background=p["surface"], foreground=p["muted"])
        button = ttk.Button(card, text="Посмотреть и применить…", style="Primary.TButton",
                            command=lambda: self._apply(plan, button, status))
        button.pack(anchor="w", pady=(8, 0))
        status.pack(anchor="w")
        self.text.configure(state="normal")
        self.text.window_create("end", window=card, padx=2, pady=4)
        self.text.insert("end", "\n")
        self.text.configure(state="disabled")
        self.text.see("end")
        self._cards.append(card)

    def _apply(self, plan, button, status):
        if self.api.document() is None:
            messagebox.showinfo("ИИ-помощник", "Сначала откройте проект.", parent=self.frame.winfo_toplevel())
            return
        try:
            applied = self.api.preview_change(plan.summary, plan.lines, plan.apply)
        except EditError as exc:
            status.configure(text=f"Не применено: {exc}")
            return
        except Exception as exc:
            status.configure(text=f"Не применено: {type(exc).__name__}: {exc}")
            return
        if applied:
            button.state(["disabled"])
            status.configure(text="Применено ✓  (отменить — Ctrl+Z)")
            self.messages.append({"role": "user", "content": "[Пользователь применил предложенные правки.]"})
            self.messages.append({"role": "assistant", "content": "Хорошо, правки применены."})


def register(api):
    if getattr(api, "toolkit", "tk") == "qt":
        from .qt_panel import register_qt
        return register_qt(api)
    holder = {}

    def build(frame):
        holder["panel"] = AssistantPanel(api, frame)

    handle = api.add_side_panel("ИИ-помощник", build, button="✦ ИИ",
                                tooltip="Чат с ИИ: вопросы по ИС-2, проверка и правки проекта")
    panel = holder.get("panel")
    if panel is None:
        return

    def shown():
        panel.apply_colours()
        panel.update_state()
        panel.input.focus_set()
    handle.on_show(shown)
    api.on_theme_changed(panel.apply_colours)
    api.add_menu_command("ИИ-помощник", handle.show)
