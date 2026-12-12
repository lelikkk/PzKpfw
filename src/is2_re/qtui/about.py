"""«О программе»: logo, version, a short description, versions of Python and Qt, licence, project page."""
from __future__ import annotations

import platform
from pathlib import Path

from PySide6.QtCore import QEvent, QUrl, Qt
from PySide6.QtGui import QDesktopServices, QGuiApplication, QPixmap
from PySide6.QtWidgets import QDialog, QGridLayout, QHBoxLayout, QLabel, QLayout, QSizePolicy, QVBoxLayout, QWidget

from .. import __version__
from ..i18n import tr
from .widgets import button, label

PROJECT_URL = "https://github.com/mcwkrsk/PzKpfw"
WIDTH = 560                 # the text wraps inside this width instead of widening the window


def _qt_version():
    try:
        import PySide6
        from PySide6.QtCore import qVersion
        return f"Qt {qVersion()} · PySide6 {PySide6.__version__}"
    except Exception:
        return "Qt"


def system_info() -> str:
    """Plain text for «Копировать сведения» (to paste into a bug report)."""
    return "\n".join([f"PzKpfw {__version__}", f"Python {platform.python_version()}", _qt_version(),
                      f"{platform.system()} {platform.release()} ({platform.machine()})"])


class AboutDialog(QDialog):
    def __init__(self, parent=None, wheel_text=""):
        super().__init__(parent)
        self.setWindowTitle(tr("О программе"))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(26, 22, 26, 18)
        layout.setSpacing(10)
        # The width is fixed, whatever the fonts of the system (Segoe UI on Windows is wider): the texts wrap,
        # the buttons are arranged when the window is shown, and the height follows the wrapped texts.
        self.setFixedWidth(WIDTH)
        layout.setSizeConstraint(QLayout.SetNoConstraint)

        head = QHBoxLayout()
        head.setSpacing(18)
        logo = QLabel()
        pixmap = QPixmap(str(Path(__file__).resolve().parent.parent / "assets" / "pzkpfw_logo_about.png"))
        if not pixmap.isNull():
            logo.setPixmap(pixmap.scaled(96, 96, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        logo.setAlignment(Qt.AlignTop)
        head.addWidget(logo)
        titles = QVBoxLayout()
        titles.setSpacing(2)
        name = label(f"PzKpfw {__version__}", heading=True)
        name.setStyleSheet("font-size: 16pt; font-weight: 700;")
        name.setFixedWidth(WIDTH - 96 - 18 - 52)
        titles.addWidget(name)
        subtitle = label(tr("Редактор проектов ИС-2 (.is2)"), muted=True, wrap=True)
        subtitle.setFixedWidth(WIDTH - 96 - 18 - 52)
        titles.addWidget(subtitle)
        titles.addSpacing(6)
        self.description = label(tr(
            "Открытый редактор моделей ИС-2: формирование СПД, декомпозиция, параметры и объекты, "
            "спецификации A-D2, матричная диаграмма. Модули добавляют проверку по правилам курсовой с отчётом "
            "в DOCX и ИИ-помощника."), wrap=True)
        self.description.setFixedWidth(WIDTH - 96 - 18 - 52)
        titles.addWidget(self.description)
        titles.addStretch(1)
        head.addLayout(titles, 1)
        layout.addLayout(head)

        note = label(tr("PzKpfw — независимая программа. Авторы — кооператив «Озеро»."),
                     muted=True, wrap=True)
        note.setFixedWidth(WIDTH - 52)
        layout.addWidget(note)

        details = QWidget()                     # a fixed width: the wrapped «Среда» line must not widen the window
        details.setFixedWidth(WIDTH - 52)
        grid = QGridLayout(details)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(4)
        from .theme import palette
        accent = palette(getattr(parent, "theme", "dark")).get("accent", "#70cfcb")     # readable in both themes
        link = QLabel(f'<a href="{PROJECT_URL}" style="color: {accent};">github.com/mcwkrsk/PzKpfw</a>')
        link.setOpenExternalLinks(True)
        link.setTextInteractionFlags(Qt.TextBrowserInteraction)
        rows = [(tr("Версия"), label(__version__)),
                (tr("Среда"), label(f"Python {platform.python_version()} · {_qt_version()}", wrap=True)),
                (tr("Лицензия"), label("GNU GPL v3")),
                (tr("Исходный код"), link)]
        for row, (caption, widget) in enumerate(rows):
            grid.addWidget(label(caption, muted=True), row, 0, Qt.AlignTop)
            grid.addWidget(widget, row, 1)
        grid.setColumnStretch(1, 1)
        layout.addSpacing(4)
        layout.addWidget(details)

        if wheel_text:
            layout.addSpacing(4)
            layout.addWidget(label(tr("Управление схемой"), heading=True))
            controls = label(wheel_text, muted=True, wrap=True)
            controls.setFixedWidth(WIDTH - 52)
            layout.addWidget(controls)

        layout.addSpacing(8)
        self.copy_button = button(tr("Копировать сведения"), self.copy_info)
        self.page_button = button(tr("Страница проекта"), lambda: QDesktopServices.openUrl(QUrl(PROJECT_URL)))
        self.close_button = button(tr("Закрыть"), self.accept, primary=True)
        self.buttons_box = QWidget()
        self.buttons_box.setFixedWidth(WIDTH - 52)
        self._buttons_layout = QVBoxLayout(self.buttons_box)
        self._buttons_layout.setContentsMargins(0, 0, 0, 0)
        self._buttons_layout.setSpacing(8)
        layout.addWidget(self.buttons_box)
        self._arrangement = None
        self._place_buttons()
        self.close_button.setDefault(True)

    def _place_buttons(self):
        """One row if the three buttons fit, otherwise «Закрыть» on its own row, otherwise a row per button.
        Measured with the real fonts (called again when the window is shown)."""
        buttons = (self.copy_button, self.page_button, self.close_button)
        spacing, available = 8, WIDTH - 52
        widths = []
        for widget in buttons:
            widget.ensurePolished()
            widths.append(max(widget.sizeHint().width(), widget.minimumSizeHint().width(),
                              widget.fontMetrics().horizontalAdvance(widget.text()) + 24))
        if sum(widths) + 2 * spacing + 24 <= available:
            arrangement = 1
        elif widths[0] + widths[1] + spacing <= available:
            arrangement = 2
        else:
            arrangement = 3
        if arrangement != self._arrangement:
            self._arrangement = arrangement
            while self._buttons_layout.count():
                item = self._buttons_layout.takeAt(0)
                if item.layout() is not None:
                    while item.layout().count():
                        item.layout().takeAt(0)
                    item.layout().deleteLater()
            rows = {1: [[self.copy_button, self.page_button, None, self.close_button]],
                    2: [[self.copy_button, self.page_button, None], [None, self.close_button]],
                    3: [[widget] for widget in buttons]}[arrangement]
            policy = QSizePolicy.Expanding if arrangement == 3 else QSizePolicy.Preferred
            for widget in buttons:
                widget.setSizePolicy(policy, QSizePolicy.Fixed)
            for items in rows:
                row = QHBoxLayout()
                row.setSpacing(spacing)
                for widget in items:
                    if widget is None:
                        row.addStretch(1)
                    else:
                        row.addWidget(widget)
                self._buttons_layout.addLayout(row)
        self._fit_height()

    def _fit_height(self):
        layout = self.layout()
        layout.activate()
        height = layout.totalHeightForWidth(WIDTH) if layout.hasHeightForWidth() else layout.totalSizeHint().height()
        self.setFixedHeight(max(height, layout.totalMinimumSize().height()))

    def showEvent(self, event):
        self._place_buttons()
        super().showEvent(event)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() in (QEvent.FontChange, QEvent.StyleChange) and hasattr(self, "_buttons_layout"):
            self._place_buttons()

    def copy_info(self):
        QGuiApplication.clipboard().setText(system_info())
        self.copy_button.setText("✓ " + tr("Скопировано"))
