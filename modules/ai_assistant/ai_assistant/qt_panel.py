"""ИИ-помощник in the Qt interface.

Two screens:
  1. Connection and settings: paste the key (or the whole seller message);
     the service is recognised by trying it, then the models the key can use
     are offered. Shown on first start and by «⚙ Настройки».
  2. The chat: messages, three quick questions, the input line.
"""
from __future__ import annotations

import json
import queue
import threading

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QFrame, QHBoxLayout, QLabel, QLineEdit,
                               QMessageBox, QPlainTextEdit, QPushButton, QScrollArea, QStackedWidget, QVBoxLayout,
                               QWidget)

from .context import SYSTEM_PROMPT, check_findings, describe_project
from .edits import EditError, EditPlan, parse_edit_blocks, strip_edit_blocks
from .providers import (AUTO, PROVIDERS, SERVICES, ChatError, ChatRequest, detect_connection, parse_credentials,
                        pick_model, service_by_name, service_for_url, stream_chat)

HISTORY_LIMIT = 20
QUICK = (
    ("Проверь декомпозицию", "Проверь мою декомпозицию по правилам ИС-2 и курсовой. Перечисли ошибки по блокам и предложи исправления."),
    ("Объясни выбранный блок", "Объясни выбранный блок: что он делает, правильно ли заданы тип, степень формализации, функция, аргументы и Примечание."),
    ("Что дальше?", "Что мне делать дальше в этой курсовой? Дай короткий план следующих шагов."),
)


def _muted(text, wrap=True):
    widget = QLabel(text)
    widget.setProperty("muted", True)
    widget.setWordWrap(wrap)
    if not wrap:
        from PySide6.QtWidgets import QSizePolicy
        widget.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)   # never widens the panel
    return widget


class Settings:
    def __init__(self, path):
        self.path = path
        self.data = {"provider": None, "models": {}, "base_url": "", "attach_project": True}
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
        return PROVIDERS.get(self.data.get("provider") or "", None)

    def model(self, provider):
        return (self.data.get("models") or {}).get(provider.key) or (provider.models[0] if provider.models else "")


class _KeyEdit(QLineEdit):
    """Key field that recognises a whole pasted seller message (key + address)."""

    def __init__(self, on_message):
        super().__init__()
        self._on_message = on_message

    def keyPressEvent(self, event):
        from PySide6.QtGui import QKeySequence
        if event.matches(QKeySequence.Paste):
            text = QApplication.clipboard().text()
            if (any(ch.isspace() for ch in text.strip()) or "://" in text) and self._on_message(text):
                return
        super().keyPressEvent(event)

    def contextMenuEvent(self, event):
        menu = self.createStandardContextMenu()
        for action in menu.actions():
            if action.objectName() == "edit-paste":
                action.triggered.disconnect()
                action.triggered.connect(lambda: self._on_message(QApplication.clipboard().text())
                                         or self.insert(QApplication.clipboard().text().strip()))
        menu.exec(event.globalPos())
        menu.deleteLater()


class Message(QFrame):
    """One chat message (Markdown), optionally followed by a card with proposed edits."""

    def __init__(self, who, text=""):
        super().__init__()
        self.setObjectName("Card" if who == "assistant" else "")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(4)
        head = QLabel("Вы" if who == "user" else ("Помощник" if who == "assistant" else ""))
        head.setProperty("muted", True)
        if who in ("user", "assistant"):
            layout.addWidget(head)
        self.body = QLabel()
        self.body.setWordWrap(True)
        self.body.setTextFormat(Qt.MarkdownText if who == "assistant" else Qt.PlainText)
        self.body.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.LinksAccessibleByMouse)
        self.body.setOpenExternalLinks(True)
        if who in ("note", "error"):
            self.body.setProperty("muted", who == "note")
            if who == "error":
                self.body.setStyleSheet("color: #ff6b61;")
        layout.addWidget(self.body)
        self.set_text(text)

    def set_text(self, text):
        self.body.setText(text)


class AssistantPanel:
    def __init__(self, api, frame):
        self.api, self.frame = api, frame
        self.settings = Settings(api.data_dir / "settings.json")
        self.messages: list[dict] = []
        self.busy = False
        self.cancel = threading.Event()
        self.pieces: queue.Queue = queue.Queue()
        self.reply = ""
        self.reply_widget = None
        layout = frame.layout() or QVBoxLayout(frame)
        self.pages = QStackedWidget()
        layout.addWidget(self.pages, 1)
        self.setup_page = self._build_setup()
        self.chat_page = self._build_chat()
        self.pages.addWidget(self.setup_page)
        self.pages.addWidget(self.chat_page)
        self.timer = QTimer(frame)
        self.timer.setInterval(50)
        self.timer.timeout.connect(self._poll)
        self._show_start()
        self.update_project_hint()

    # ---- screens ---------------------------------------------------------------------------------
    def _key(self, provider=None):
        provider = provider or self.settings.provider
        if provider is None:
            return ""
        try:
            return self.api.get_secret(provider.key) or ""
        except Exception:
            return ""

    def _ready(self):
        provider = self.settings.provider
        return provider is not None and bool(self._key(provider) or self.settings.data.get("base_url")) and \
            bool(self.settings.model(provider))

    def _show_start(self):
        if self._ready():
            self._enter_chat()
        else:
            self._enter_setup()

    # ---- connection and settings ------------------------------------------------------------------
    def _build_setup(self):
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body = QWidget()
        body.setObjectName("ScrollBody")
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 4, 6, 0)
        scroll.setWidget(body)
        outer.addWidget(scroll, 1)
        self.setup_title = QLabel("Подключите ИИ-помощника")
        self.setup_title.setProperty("heading", True)
        layout.addWidget(self.setup_title)
        layout.addWidget(_muted("Помощнику нужен ключ API одного из сервисов ниже. Запросы оплачиваются по тарифу "
                                "того, кто выдал ключ; у Groq, Gemini и части моделей OpenRouter есть бесплатный тариф."))
        layout.addSpacing(6)
        # «Определить по ключу» (the default) keeps the old behaviour; choosing a service fills its address and
        # shows where to get a key.
        layout.addWidget(QLabel("<b>Сервис</b>"))
        self.service_combo = QComboBox()
        for service in SERVICES:
            self.service_combo.addItem(service.name)
        self.service_combo.currentTextChanged.connect(self._service_changed)
        layout.addWidget(self.service_combo)
        self.service_help = QLabel("")
        self.service_help.setWordWrap(True)
        self.service_help.setProperty("muted", True)
        self.service_help.setOpenExternalLinks(True)
        self.service_help.setTextInteractionFlags(Qt.TextBrowserInteraction)
        layout.addWidget(self.service_help)
        layout.addSpacing(4)
        layout.addWidget(QLabel("<b>Ключ API</b>"))
        self.key_edit = _KeyEdit(self._pasted)
        self.key_edit.setEchoMode(QLineEdit.Password)
        self.key_edit.setPlaceholderText("sk-…  (Ctrl+V)")
        self.key_edit.returnPressed.connect(self._connect)
        key_row = QHBoxLayout()
        key_row.addWidget(self.key_edit, 1)
        self.show_key = QPushButton("Показать")
        self.show_key.setCheckable(True)
        self.show_key.toggled.connect(lambda on: self.key_edit.setEchoMode(QLineEdit.Normal if on else QLineEdit.Password))
        key_row.addWidget(self.show_key)
        layout.addLayout(key_row)
        layout.addWidget(_muted("Купили ключ у посредника? Вставьте в это поле всё сообщение продавца целиком — "
                                "ключ и адрес найдутся сами."))
        layout.addSpacing(4)
        layout.addWidget(QLabel("<b>Адрес сервиса</b> — только для посредников и своих серверов"))
        self.base_url = QLineEdit()
        self.base_url.setPlaceholderText("пусто — определить по ключу; иначе «Base URL» сервиса или продавца")
        self.base_url.returnPressed.connect(self._connect)
        layout.addWidget(self.base_url)
        row = QHBoxLayout()
        self.connect_button = QPushButton("Проверить ключ")
        self.connect_button.setProperty("primary", True)
        self.connect_button.clicked.connect(self._connect)
        row.addWidget(self.connect_button)
        row.addStretch(1)
        layout.addLayout(row)
        self.setup_status = QLabel("")
        self.setup_status.setWordWrap(True)
        self.setup_status.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(self.setup_status)

        # shown once a key works
        self.model_box = QWidget()
        model_layout = QVBoxLayout(self.model_box)
        model_layout.setContentsMargins(0, 6, 0, 0)
        model_layout.addWidget(QLabel("<b>Модель</b>"))
        self.model_combo = QComboBox()
        self.model_combo.setEditable(True)
        self.model_combo.setInsertPolicy(QComboBox.NoInsert)
        self.model_combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.model_combo.setMinimumContentsLength(16)
        model_layout.addWidget(self.model_combo)
        self.model_hint = _muted("Для курсовой хорошо подходят Claude Sonnet или GPT; на Groq — gpt-oss-120b или "
                                 "llama-3.3-70b. «mini», «haiku», «flash», «8b» дешевле или быстрее, но ошибаются чаще.")
        model_layout.addWidget(self.model_hint)
        self.attach_box = QCheckBox("Передавать открытый проект помощнику")
        model_layout.addWidget(self.attach_box)
        layout.addWidget(self.model_box)

        actions = QHBoxLayout()
        self.save_button = QPushButton("Готово — к чату")
        self.save_button.setProperty("primary", True)
        self.save_button.clicked.connect(self._save_settings)
        actions.addWidget(self.save_button)
        self.back_button = QPushButton("Отмена")
        self.back_button.clicked.connect(self._enter_chat)
        actions.addWidget(self.back_button)
        actions.addStretch(1)
        layout.addLayout(actions)
        layout.addSpacing(10)
        self.forget_button = QPushButton("Удалить сохранённый ключ")
        self.forget_button.setProperty("danger", True)
        self.forget_button.clicked.connect(self._delete_key)
        layout.addWidget(self.forget_button, 0, Qt.AlignLeft)
        storage = ("Ключ хранится в диспетчере учётных данных Windows и не попадает в файлы проекта."
                   if self.api.secret_storage() == "windows" else
                   "Ключ хранится в файле настроек PzKpfw, доступном только вашей учётной записи.")
        layout.addWidget(_muted(storage))
        layout.addStretch(1)
        self.detected = None
        return page

    def _service_changed(self, name):
        """Fill the address of the chosen service and say where its key comes from."""
        service = service_by_name(name)
        self.base_url.setText(service.base_url)
        try:
            accent = self.api.palette().get("accent", "#70cfcb")      # readable in the dark and the light theme
        except Exception:
            accent = "#70cfcb"
        link = (f' <a href="{service.key_url}" style="color: {accent};">{service.key_url.split("://")[-1]}</a>'
                if service.key_url else "")
        prefix = service.key_hint.rstrip("…")
        hint = f" Ключ начинается с <code>{prefix}</code>." if prefix else ""
        self.service_help.setText(service.steps + hint + (("<br>Где взять:" + link) if link else ""))
        self.connect_button.setText("Проверить ключ" if service.needs_key else "Проверить подключение")
        if not service.needs_key:
            self.key_edit.setPlaceholderText("ключ не нужен — оставьте пустым")
        elif service.key_hint:
            self.key_edit.setPlaceholderText(service.key_hint + "  (Ctrl+V)")
        else:
            self.key_edit.setPlaceholderText("ключ API  (Ctrl+V)")

    def _pasted(self, text):
        """A whole seller message was pasted: take the key and the address out of it."""
        key, url = parse_credentials(text)
        if key:
            self.key_edit.setText(key)
        if url:
            self.base_url.setText(url)
        if key or url:
            self._status("Из вставленного текста взяты ключ" + (" и адрес " + url if url else "") +
                         ". Нажмите «Проверить ключ».")
        return bool(key or url)

    def _status(self, text, kind="muted"):
        colour = {"error": "#ff6b61", "ok": "#3fb27f"}.get(kind)
        self.setup_status.setStyleSheet(f"color: {colour};" if colour else "")
        self.setup_status.setProperty("muted", kind == "muted")
        self.setup_status.setText(text)

    def _enter_setup(self):
        ready = self._ready()
        provider = self.settings.provider
        self.setup_title.setText("Настройки помощника" if ready else "Подключите ИИ-помощника")
        self.key_edit.clear()
        self.key_edit.setPlaceholderText("Ключ сохранён — вставьте новый, чтобы заменить" if ready else "sk-…  (Ctrl+V)")
        saved_base = self.settings.data.get("base_url", "") if ready else ""
        self.service_combo.blockSignals(True)
        self.service_combo.setCurrentText(service_for_url(saved_base).name)
        self.service_combo.blockSignals(False)
        self._service_changed(self.service_combo.currentText())
        self.base_url.setText(saved_base)
        if ready:
            self.key_edit.setPlaceholderText("Ключ сохранён — вставьте новый, чтобы заменить")
        self.attach_box.setChecked(bool(self.settings.data.get("attach_project", True)))
        self.detected = None
        self._status("")
        if ready:
            self._fill_models(self._known_models(provider), self.settings.model(provider))
        self.model_box.setVisible(ready)
        self.save_button.setVisible(ready)
        self.back_button.setVisible(ready)
        self.forget_button.setVisible(ready and bool(self._key(provider)))
        self.pages.setCurrentWidget(self.setup_page)
        self.key_edit.setFocus()

    def _known_models(self, provider):
        if provider is None:
            return []
        loaded = self.settings.data.get("loaded_models", {}).get(provider.key, [])
        return sorted(set(loaded) | (set(provider.models) if not self.settings.data.get("base_url") else set()))

    def _fill_models(self, models, current):
        self.model_combo.clear()
        for name in models:
            self.model_combo.addItem(name)
        if current and current not in models:
            self.model_combo.addItem(current)
        self.model_combo.setCurrentText(current or "")

    def _connect(self):
        text = self.key_edit.text().strip()
        if text and (any(ch.isspace() for ch in text) or "://" in text):
            self._pasted(text)
        key = self.key_edit.text().strip()
        if not key and self._ready():
            key = self._key(self.settings.provider)          # re-check the saved key (e.g. after changing the address)
        base = self.base_url.text().strip()
        if not key and not base:
            self._status("Вставьте ключ API.", "error")
            return
        self.connect_button.setEnabled(False)
        self._status("Проверяю ключ…")

        def done(found):
            self.connect_button.setEnabled(True)
            self.detected = (found, key)
            current = self.settings.model(found.provider) if self.settings.provider == found.provider else ""
            if current not in found.models:
                current = pick_model(found.models, found.provider)
            self._fill_models(found.models, current)
            count = f"доступно моделей: {len(found.models)}" if found.models else \
                "список моделей сервис не отдаёт — впишите имя модели вручную"
            self._status(f"✓ Ключ работает: {found.title}, {count}. Выберите модель и нажмите «Готово».", "ok")
            self.model_box.setVisible(True)
            self.save_button.setVisible(True)
            self.save_button.setFocus()

        def failed(exc):
            self.connect_button.setEnabled(True)
            self._status(str(exc) if isinstance(exc, ChatError) else f"Не удалось: {type(exc).__name__}: {exc}",
                         "error")
        self.api.run_in_background(lambda: detect_connection(key, base), done, failed)

    def _save_settings(self):
        model = self.model_combo.currentText().strip()
        if self.detected is not None:
            found, key = self.detected
            if not model:
                self._status("Выберите или впишите модель.", "error")
                return
            try:
                if key:
                    self.api.set_secret(found.provider.key, key)
            except Exception as exc:
                self._status(f"Не удалось сохранить ключ: {exc}", "error")
                return
            self.settings.data["provider"] = found.provider.key
            self.settings.data["base_url"] = found.base_url
            self.settings.data["service_title"] = found.title
            if found.models:
                self.settings.data.setdefault("loaded_models", {})[found.provider.key] = found.models
            provider = found.provider
        else:
            provider = self.settings.provider
            if provider is None:
                return
        if model:
            self.settings.data.setdefault("models", {})[provider.key] = model
        self.settings.data["attach_project"] = self.attach_box.isChecked()
        self.settings.save()
        first = self.detected is not None and self.list.count() == 1
        self.detected = None
        self._enter_chat()
        if not first:
            self._note(f"Настройки сохранены: {self._service_title()}.")

    # ---- chat ----------------------------------------------------------------------------------------
    def _build_chat(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        head = QHBoxLayout()
        self.service_label = _muted("", wrap=False)
        head.addWidget(self.service_label, 1)
        new_chat = QPushButton("Новый чат")
        new_chat.setToolTip("Начать разговор заново")
        new_chat.clicked.connect(self.clear)
        head.addWidget(new_chat)
        gear = QPushButton("⚙ Настройки")
        gear.setToolTip("Ключ, сервис, модель")
        gear.clicked.connect(self._enter_setup)
        head.addWidget(gear)
        layout.addLayout(head)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        body = QWidget()
        body.setObjectName("ScrollBody")
        self.list = QVBoxLayout(body)
        self.list.setContentsMargins(0, 0, 6, 0)
        self.list.setSpacing(8)
        self.list.addStretch(1)
        self.scroll.setWidget(body)
        layout.addWidget(self.scroll, 1)
        from is2_re.qtui.widgets import FlowLayout
        chips = QWidget()
        quick = FlowLayout(chips, spacing=4, line_spacing=4)
        for title, prompt in QUICK:
            chip = QPushButton(title)
            chip.setToolTip(prompt)
            chip.clicked.connect(lambda _c=False, p=prompt: self.send(p))
            quick.addWidget(chip)
        layout.addWidget(chips)
        self.input = QPlainTextEdit()
        self.input.setPlaceholderText("Спросите о проекте или попросите исправить… (Enter — отправить, Shift+Enter — новая строка)")
        self.input.setFixedHeight(76)
        self.input.keyPressEvent = self._input_key
        layout.addWidget(self.input)
        row = QHBoxLayout()
        self.project_hint = _muted("", wrap=False)
        row.addWidget(self.project_hint, 1)
        self.send_button = QPushButton("Отправить")
        self.send_button.setProperty("primary", True)
        self.send_button.clicked.connect(self._send_or_stop)
        row.addWidget(self.send_button)
        layout.addLayout(row)
        return page

    def _service_title(self):
        provider = self.settings.provider
        if provider is None:
            return ""
        name = self.settings.data.get("service_title") or \
            {"anthropic": "Claude", "openai": "ChatGPT"}.get(provider.key, self.settings.data.get("base_url", ""))
        return f"{name} · {self.settings.model(provider)}"

    def _enter_chat(self):
        if not self._ready():
            self._enter_setup()
            return
        self.service_label.setText(self._service_title())
        self.update_project_hint()
        self.pages.setCurrentWidget(self.chat_page)
        if self.list.count() == 1:
            self._note("Спросите что-нибудь или нажмите кнопку ниже. Правки помощник только предлагает: "
                       "вы смотрите список и применяете кнопкой, отмена — Ctrl+Z.")
        self.input.setFocus()

    def _delete_key(self):
        provider = self.settings.provider
        if QMessageBox.question(self.frame, "ИИ-помощник", "Удалить сохранённый ключ?") != QMessageBox.Yes:
            return
        try:
            self.api.delete_secret(provider.key)
        except Exception as exc:
            QMessageBox.warning(self.frame, "ИИ-помощник", str(exc))
        self.settings.data["provider"] = None
        self.settings.data["base_url"] = ""
        self.settings.save()
        self._enter_setup()

    # ---- transcript -----------------------------------------------------------------------------------
    def _add(self, widget):
        self.list.insertWidget(self.list.count() - 1, widget)
        QTimer.singleShot(0, self._scroll_down)
        return widget

    def _scroll_down(self):
        bar = self.scroll.verticalScrollBar()
        bar.setValue(bar.maximum())

    def _note(self, text, kind="note"):
        return self._add(Message(kind, text))

    def clear(self):
        if self.busy:
            return
        self.messages.clear()
        while self.list.count() > 1:
            item = self.list.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        self._enter_chat()

    def _input_key(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and not (event.modifiers() & Qt.ShiftModifier):
            self._send_or_stop()
            return
        QPlainTextEdit.keyPressEvent(self.input, event)

    def _send_or_stop(self):
        if self.busy:
            self.cancel.set()
            return
        text = self.input.toPlainText().strip()
        if text:
            self.input.clear()
            self.send(text)

    def system_prompt(self):
        return SYSTEM_PROMPT

    def project_context(self):
        """The open project as text. It goes into the user's message (not only the system prompt):
        some API resellers cut or replace long system prompts, and then the model would not see it."""
        doc = self.api.document()
        if doc is None:
            return "[Проект в редакторе сейчас не открыт.]"
        if not self.settings.data.get("attach_project", True):
            return "[Пользователь не передаёт проект: отвечай без него.]"
        text = "ТЕКУЩИЙ ПРОЕКТ В РЕДАКТОРЕ (снимок на момент вопроса):\n" + \
            describe_project(doc, self.api.selected_action())
        findings = check_findings(doc)
        if findings:
            text += "\n\n" + findings
        return text

    def update_project_hint(self):
        doc = self.api.document()
        if not self.settings.data.get("attach_project", True):
            text = "Проект не передаётся (⚙ Настройки)"
        elif doc is None:
            text = "Проект не открыт — помощник его не видит"
        else:
            path = self.api.project_path()
            name = getattr(path, "name", "") or "новый проект"
            text = f"Видит проект: {name} · блоков: {len(doc.actions)}"
        self.project_hint.setText(text)
        self.project_hint.setToolTip(text)

    def send(self, text):
        if self.busy:
            return
        if not self._ready():
            self._enter_setup()
            return
        provider = self.settings.provider
        self.messages.append({"role": "user", "content": text})
        del self.messages[:-HISTORY_LIMIT]
        self._add(Message("user", text))
        self.reply = ""
        self.reply_widget = self._add(Message("assistant", "…"))
        outgoing = [dict(m) for m in self.messages]
        outgoing[-1]["content"] = self.project_context() + "\n\n---\nВОПРОС ПОЛЬЗОВАТЕЛЯ:\n" + text
        self.update_project_hint()
        request = ChatRequest(provider, self.settings.model(provider), self.system_prompt(), outgoing,
                              self._key(provider), self.settings.data.get("base_url", ""))
        self.busy = True
        self.cancel.clear()
        self.send_button.setText("Стоп")
        threading.Thread(target=self._worker, args=(request,), daemon=True).start()
        self.timer.start()

    def _worker(self, request):
        try:
            for piece in stream_chat(request, self.cancel.is_set):
                self.pieces.put(("piece", piece))
            self.pieces.put(("done", None))
        except ChatError as exc:
            self.pieces.put(("error", str(exc)))
        except Exception as exc:
            self.pieces.put(("error", f"{type(exc).__name__}: {exc}"))

    def _poll(self):
        finished = None
        try:
            while True:
                kind, value = self.pieces.get_nowait()
                if kind == "piece":
                    self.reply += value
                else:
                    finished = (kind, value)
                    break
        except queue.Empty:
            pass
        if finished is None and self.cancel.is_set():
            finished = ("cancelled", None)
        visible = strip_edit_blocks(self.reply)
        if finished is None and "```pzkpfw-edit" in self.reply:
            visible = self.reply.split("```pzkpfw-edit", 1)[0].rstrip() + "\n\n*… готовлю правки …*"
        self.reply_widget.set_text(visible or "…")
        bar = self.scroll.verticalScrollBar()
        if bar.maximum() - bar.value() < 80:
            QTimer.singleShot(0, self._scroll_down)
        if finished is None:
            return
        self.timer.stop()
        self.busy = False
        self.send_button.setText("Отправить")
        kind, value = finished
        if kind == "error":
            self.reply_widget.deleteLater()
            self._note(value, "error")
            if self.messages and self.messages[-1]["role"] == "user":
                self.messages.pop()
            if "Ключ API не принят" in value:
                self._note("Проверьте ключ: кнопка «⚙ Настройки» вверху панели.")
            return
        if self.reply.strip():
            self.messages.append({"role": "assistant", "content": self.reply})
        if kind == "cancelled":
            self._note("(остановлено)")
        for data in parse_edit_blocks(self.reply):
            try:
                plan = EditPlan.from_block(data)
            except EditError as exc:
                self._note(f"Предложенные правки не читаются: {exc}", "error")
                continue
            self._card(plan)

    def _card(self, plan):
        card = QFrame()
        card.setObjectName("Card")
        card.setStyleSheet("QFrame#Card { border: 1px solid #5766f3; }")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(10, 8, 10, 8)
        title = QLabel("<b>Предложение правок</b>")
        layout.addWidget(title)
        summary = QLabel(plan.summary)
        summary.setWordWrap(True)
        layout.addWidget(summary)
        lines = plan.lines[:6] + ([f"… и ещё {len(plan.lines) - 6}"] if len(plan.lines) > 6 else [])
        details = _muted("\n".join("• " + line for line in lines))
        layout.addWidget(details)
        status = _muted("")
        apply = QPushButton("Посмотреть и применить…")
        apply.setProperty("primary", True)
        apply.clicked.connect(lambda: self._apply(plan, apply, status))
        layout.addWidget(apply, 0, Qt.AlignLeft)
        layout.addWidget(status)
        self._add(card)

    def _apply(self, plan, apply, status):
        if self.api.document() is None:
            status.setText("Сначала откройте проект.")
            return
        try:
            applied = self.api.preview_change(plan.summary, plan.lines, plan.apply)
        except Exception as exc:
            status.setText(f"Не применено: {exc}")
            return
        if applied:
            apply.setEnabled(False)
            status.setText("Применено ✓  (отменить — Ctrl+Z)")
            self.messages.append({"role": "user", "content": "[Пользователь применил предложенные правки.]"})
            self.messages.append({"role": "assistant", "content": "Хорошо, правки применены."})


def register_qt(api):
    holder = {}

    def build(frame):
        holder["panel"] = AssistantPanel(api, frame)

    handle = api.add_side_panel("ИИ-помощник", build, button="✦ ИИ",
                                tooltip="Чат с ИИ: вопросы по ИС-2, проверка и правки проекта")
    panel = holder.get("panel")
    if panel is None:
        return
    handle.on_show(panel._show_start)
    api.on_document_changed(panel.update_project_hint)
    api.add_menu_command("ИИ-помощник", handle.show)
