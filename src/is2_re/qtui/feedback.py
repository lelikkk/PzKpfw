"""Visible feedback after an action: the button that did it flashes «✓ Готово», a short note appears above the
status bar, and saving shows «✓ Сохранено» next to the file name (as in Word).

The button is found without touching every page: when the project changes, the button under the mouse is the one
that was just clicked, and it flashes.
"""
from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, QSequentialAnimationGroup, Qt, QTimer
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import QAbstractButton, QApplication, QGraphicsOpacityEffect, QLabel, QWidget

from ..i18n import tr

def _colours(theme: str):
    """(fill, text) of the «✓» signs: the accent of the theme (teal), so they look like the rest of the window."""
    from .theme import palette
    p = palette(theme)
    return p["accent"], (p["bg"] if theme == "dark" else "#ffffff")


def _fade(widget: QWidget, *, appear=120, hold=900, vanish=450, done=None):
    effect = QGraphicsOpacityEffect(widget)
    effect.setOpacity(0.0)
    widget.setGraphicsEffect(effect)
    group = QSequentialAnimationGroup(widget)
    show = QPropertyAnimation(effect, b"opacity", widget)
    show.setDuration(appear)
    show.setStartValue(0.0)
    show.setEndValue(1.0)
    show.setEasingCurve(QEasingCurve.OutCubic)
    group.addAnimation(show)
    group.addPause(hold)
    hide = QPropertyAnimation(effect, b"opacity", widget)
    hide.setDuration(vanish)
    hide.setStartValue(1.0)
    hide.setEndValue(0.0)
    hide.setEasingCurve(QEasingCurve.InCubic)
    group.addAnimation(hide)
    if done is not None:
        group.finished.connect(done)
    group.start()
    return group


def flash_button(button: QAbstractButton, theme: str = "dark", text: str | None = None):
    """A green «✓» layer over the button, fading out after a second; the button itself is not changed."""
    if button is None or not button.isVisible():
        return None
    old = getattr(button, "_pz_flash", None)
    if old is not None:
        try:
            old.deleteLater()
        except RuntimeError:
            pass
    if text is None:
        label = button.text().replace("&", "").strip()
        if label.lstrip("☰✓↶↷ ").startswith(tr("Сохранить")):
            text = "✓ " + tr("Сохранено")
        elif button.width() >= 96:
            text = "✓ " + tr("Готово")
        else:
            text = "✓"
    layer = QLabel(text, button)
    layer.setAttribute(Qt.WA_TransparentForMouseEvents)
    layer.setAlignment(Qt.AlignCenter)
    fill, ink = _colours(theme)
    layer.setStyleSheet(f"background: {fill}; color: {ink}; border-radius: 2px; font-weight: 600;")
    layer.setGeometry(button.rect())
    layer.show()
    layer.raise_()
    button._pz_flash = layer
    _fade(layer, appear=80, hold=570, vanish=300, done=layer.deleteLater)     # ~1 s in all
    return layer


class Toast(QLabel):
    """A short note above the status bar; a new note replaces the old one."""

    def __init__(self, window):
        super().__init__(window)
        self.window_ = window
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setAlignment(Qt.AlignCenter)
        self.setWordWrap(False)
        self.hide()
        self._anim = None

    def show_text(self, text: str, theme: str, palette: dict, *, ok=True):
        if not text:
            return
        border = _colours(theme)[0] if ok else palette.get("border", "#414153")
        self.setStyleSheet(f"background: {palette.get('surface', '#242432')}; color: {palette.get('ink', '#ffffff')};"
                           f"border: 1px solid {border}; border-left: 4px solid {border}; border-radius: 4px;"
                           "padding: 7px 16px; font-size: 11pt;")
        mark = "✓  " if ok else ""
        width = self.window_.width() - 80
        self.setText(self.fontMetrics().elidedText(mark + text, Qt.ElideMiddle, max(200, width - 40)))
        self.adjustSize()
        self._place()
        self.show()
        self.raise_()
        if self._anim is not None:
            self._anim.stop()
        self._anim = _fade(self, appear=150, hold=2200, vanish=600, done=self.hide)

    def _place(self):
        bar = self.window_.statusBar()
        bottom = (bar.geometry().top() if bar is not None and bar.isVisible() else self.window_.height()) - 44   # above the hint line under the diagram
        self.move(max(10, (self.window_.width() - self.width()) // 2), bottom - self.height())


def button_under_cursor(window=None):
    """The enabled button under the mouse right now (or None).

    Called at the moment the project changes: if the change came from a click, the cursor is on that button.
    No application-wide event filter is needed (in PySide every event passing a Python filter costs time)."""
    widget = QApplication.widgetAt(QCursor.pos())
    for _ in range(3):                      # a label inside a button, the button itself
        if widget is None:
            return None
        if isinstance(widget, QAbstractButton):
            break
        widget = widget.parentWidget()
    else:
        return None
    if not isinstance(widget, QAbstractButton) or not widget.isEnabled() or not widget.isVisible():
        return None
    # underMouse: the mouse really entered this button. After «Готово» in a dialog the dialog is gone and the
    # cursor may rest over a button of the main window that was never hovered: that one must not flash.
    return widget if widget.underMouse() else None


class Feedback:
    """Wires everything to the main window: call changed(event) from the session listener."""

    def __init__(self, window):
        self.window = window
        self.toast = Toast(window)
        self.saved_badge = None

    def changed(self, event):
        kind, label = event.kind, tr(getattr(event, "label", "") or "")
        texts = {"edit": label, "undo": tr("Отменено") + (": " + label if label else ""),
                 "redo": tr("Повторено") + (": " + label if label else "")}
        if kind not in texts:
            return
        theme = self.window.theme
        from .theme import palette
        button = button_under_cursor()
        if kind in ("undo", "redo") and button is not None and \
                not button.text().lstrip("↶↷ ").startswith((tr("Отменить"), tr("Повторить"))):
            button = None                   # Ctrl+Z with the cursor resting on some other button
        # after the click handler has finished (the page may have rebuilt its buttons)
        QTimer.singleShot(0, lambda: flash_button(button, theme) if button is not None else None)
        self.toast.show_text(texts[kind], theme, palette(theme), ok=kind in ("edit", "redo"))

    def saved(self, name: str, *, auto=False):
        """After saving: the badge next to the file name; a note only when the user saved by hand."""
        self.show_saved(tr("Автосохранено") if auto else tr("Сохранено"))
        if not auto:
            from .theme import palette
            button = button_under_cursor()
            if button is not None and button.text().lstrip("☰ ").startswith(tr("Сохранить")):
                QTimer.singleShot(0, lambda: flash_button(button, self.window.theme))
            self.toast.show_text(tr("Проект сохранён: {name}").format(name=name), self.window.theme,
                                 palette(self.window.theme))

    def show_saved(self, text=None):
        """«✓ Сохранено» next to the file name for a couple of seconds, as Word does."""
        anchor = getattr(self.window, "file_label", None)
        if anchor is None:
            return
        if self.saved_badge is not None:
            try:
                self.saved_badge.deleteLater()
            except RuntimeError:
                pass
        badge = QLabel("✓ " + (text or tr("Сохранено")), anchor.parentWidget())
        colour = _colours(self.window.theme)[0]
        badge.setStyleSheet(f"color: {colour}; font-weight: 600; background: transparent;")
        badge.adjustSize()
        if anchor.isVisible():
            geometry = anchor.geometry()
            badge.move(geometry.left() - badge.width() - 10, geometry.center().y() - badge.height() // 2)
        else:
            parent = anchor.parentWidget()
            badge.move(parent.width() - badge.width() - 120, (parent.height() - badge.height()) // 2)
        badge.show()
        badge.raise_()
        self.saved_badge = badge
        _fade(badge, appear=150, hold=1800, vanish=600, done=badge.deleteLater)

    def resized(self):
        if self.toast.isVisible():
            self.toast._place()
