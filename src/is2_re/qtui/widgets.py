"""Small widgets shared by the Qt pages."""
from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, QSize, Qt, QTimer
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel, QLayout, QPushButton, QSizePolicy,
                               QStyle, QVBoxLayout, QWidget)

from ..i18n import tr


def button(text, slot=None, *, tooltip="", primary=False, checkable=False, flat=False, danger=False):
    widget = QPushButton(text)
    if slot is not None:
        widget.clicked.connect(slot)
    if tooltip:
        widget.setToolTip(tooltip)
    if primary:
        widget.setProperty("primary", True)
    if flat:
        widget.setProperty("flat", True)
    if danger:
        widget.setProperty("danger", True)
    widget.setCheckable(checkable)
    widget.setCursor(Qt.PointingHandCursor)
    return widget


def label(text="", *, muted=False, heading=False, wrap=False):
    widget = QLabel(text)
    if muted:
        widget.setProperty("muted", True)
    if heading:
        widget.setProperty("heading", True)
    widget.setWordWrap(wrap)
    return widget


class FlowLayout(QLayout):
    """Lays widgets out left to right and wraps them to the next line.

    Widgets added with add_right() are kept at the right end of the last line.
    """

    def __init__(self, parent=None, *, spacing=5, line_spacing=5):
        super().__init__(parent)
        self._items = []
        self._right = set()
        self._spacing = spacing
        self._line_spacing = line_spacing
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item):
        self._items.append(item)

    def add_right(self, widget):
        self.addWidget(widget)
        self._right.add(id(self._items[-1]))

    def count(self):
        return len(self._items)

    def itemAt(self, index):
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index):
        if 0 <= index < len(self._items):
            item = self._items.pop(index)
            self._right.discard(id(item))
            return item
        return None

    def expandingDirections(self):
        return Qt.Orientations()

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._do_layout(QRect(0, 0, width, 0), test=True)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._do_layout(rect, test=False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        margins = self.contentsMargins()
        return size + QSize(margins.left() + margins.right(), margins.top() + margins.bottom())

    def _do_layout(self, rect, *, test):
        margins = self.contentsMargins()
        area = rect.adjusted(margins.left(), margins.top(), -margins.right(), -margins.bottom())
        visible = [i for i in self._items if i.widget() is None or not i.widget().isHidden()]
        left = [i for i in visible if id(i) not in self._right]
        right = [i for i in visible if id(i) in self._right]
        lines, line, width = [], [], 0
        for item in left:
            w = item.sizeHint().width()
            if line and width + self._spacing + w > area.width():
                lines.append(line)
                line, width = [], 0
            width += (self._spacing if line else 0) + w
            line.append(item)
        right_width = sum(i.sizeHint().width() for i in right) + self._spacing * max(0, len(right) - 1)
        if right:
            if line and width + 3 * self._spacing + right_width <= area.width():
                pass
            elif line:
                lines.append(line)
                line, width = [], 0
        lines.append(line)
        y = area.y()
        for index, items in enumerate(lines):
            height = max([i.sizeHint().height() for i in items] +
                         ([i.sizeHint().height() for i in right] if index == len(lines) - 1 else []) + [0])
            x = area.x()
            for item in items:
                hint = item.sizeHint()
                if not test:
                    item.setGeometry(QRect(QPoint(x, y + (height - hint.height()) // 2), hint))
                x += hint.width() + self._spacing
            if index == len(lines) - 1 and right:
                x = area.right() - right_width + 1
                for item in right:
                    hint = item.sizeHint()
                    if not test:
                        item.setGeometry(QRect(QPoint(x, y + (height - hint.height()) // 2), hint))
                    x += hint.width() + self._spacing
            y += height + (self._line_spacing if index < len(lines) - 1 else 0)
        return y - rect.y() + margins.bottom()


class FormDialog(QDialog):
    """A small dialog with labelled fields: [(key, label, widget)]."""

    def __init__(self, parent, title, fields, *, note=""):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(420)
        layout = QVBoxLayout(self)
        if note:
            layout.addWidget(label(note, muted=True, wrap=True))
        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignRight)
        self.fields = {}
        for key, caption, widget in fields:
            form.addRow(caption, widget)
            self.fields[key] = widget
        layout.addLayout(form)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText(tr("Готово"))
        buttons.button(QDialogButtonBox.Ok).setProperty("primary", True)
        buttons.button(QDialogButtonBox.Cancel).setText(tr("Отмена"))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        if fields:
            QTimer.singleShot(0, fields[0][2].setFocus)


class SaveChangesDialog(QDialog):
    """«Сохранить изменения?» in the style of the application (the standard QMessageBox looked cramped and
    showed Save / Discard / Cancel in English). exec_choice() -> "save" | "discard" | "cancel"."""

    def __init__(self, parent, file_name=""):
        super().__init__(parent)
        self.setWindowTitle(tr("Несохранённые изменения"))
        self.choice = "cancel"
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 18)
        layout.setSpacing(8)
        # The window is at least as wide as its contents need. A fixed setMinimumWidth() on the dialog would switch
        # this off (Qt then keeps the dialog at that width), and with the wider Windows font the buttons ran 7 px
        # past the right edge. The 500 px minimum lives in the text width instead.
        layout.setSizeConstraint(QLayout.SetMinimumSize)
        question = (tr("Сохранить изменения в «{name}»?").format(name=file_name) if file_name
                    else tr("Сохранить изменения в проекте?"))
        title = label(question, heading=True, wrap=True)
        title.setMinimumWidth(500 - 48)
        layout.addWidget(title)
        layout.addWidget(label(tr("Если не сохранить, правки после последнего сохранения пропадут."), muted=True, wrap=True))
        layout.addSpacing(14)
        # Three equal buttons across the whole width, under the text: the same picture in every language
        # (right-aligned buttons of different widths looked shifted against the left-aligned text).
        row = QHBoxLayout()
        row.setSpacing(10)
        self.save_button = button(tr("Сохранить"), lambda: self._done("save"), primary=True)
        self.discard_button = button(tr("Не сохранять"), lambda: self._done("discard"))
        self.cancel_button = button(tr("Отмена"), self.reject)
        buttons = (self.save_button, self.discard_button, self.cancel_button)
        for widget in buttons:
            widget.ensurePolished()                  # measure with the style sheet applied (padding, font)
        widest = max(widget.sizeHint().width() for widget in buttons)
        for widget in buttons:
            widget.setMinimumWidth(widest)
            widget.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            row.addWidget(widget, 1)
        layout.addLayout(row)
        self.save_button.setDefault(True)            # Enter saves, Esc cancels
        self.save_button.setAutoDefault(True)
        QTimer.singleShot(0, self.save_button.setFocus)

    def _done(self, choice):
        self.choice = choice
        self.accept()

    def exec_choice(self) -> str:
        self.choice = "cancel"
        self.exec()
        return self.choice


class QtAfter:
    """The after()/after_cancel() pair of Tk on Qt timers, for code shared with
    the classic interface (autosave scheduler, background writer)."""

    def __init__(self, parent):
        self.parent = parent
        self._timers = {}
        self._next = 0

    def after(self, ms, callback=None, *args):
        self._next += 1
        ident = f"after#{self._next}"
        timer = QTimer(self.parent)
        timer.setSingleShot(True)

        def fire():
            self._timers.pop(ident, None)
            timer.deleteLater()
            callback(*args)
        timer.timeout.connect(fire)
        timer.start(max(0, int(ms)))
        self._timers[ident] = timer
        return ident

    def after_idle(self, callback, *args):
        return self.after(0, callback, *args)

    def after_cancel(self, ident):
        timer = self._timers.pop(ident, None)
        if timer is not None:
            timer.stop()
            timer.deleteLater()
