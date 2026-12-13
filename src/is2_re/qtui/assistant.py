"""The virtual assistant (in the manner of Clippy): Lelik in a speech bubble at the corner.

At the first launch it gives a short tour of the program — seven lines in the bubble with «Назад»/«Далее»
arrows — and it can be called again from «☰ Меню → Справка → Виртуальный помощник Лелик» or with Ctrl+H. The fact that the tour
has been seen is remembered in the appearance settings, so it appears only once.
"""
from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QPoint, QPointF, QPropertyAnimation, Qt
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import QGraphicsOpacityEffect, QLabel, QPushButton, QWidget

from ..i18n import tr
from ..ui_theme import load_assistant_skin, load_assistant_tour_done, save_assistant_skin, save_assistant_tour_done
from . import ASSETS
from .theme import palette

# The tour of the program: what the assistant says, line by line.
TOUR = [
    "Привет! Я — Лелик, помощник PzKpfw. Это открытая программа для построения декомпозиций действий: "
    "аналог ИС-2 со своим интерфейсом.",
    "Вкладка «Формирование СПД» — сердце программы: дерево действий и схема с сеткой. Ставьте последовательность, "
    "альтернативы и циклы; колесо мыши масштабирует схему.",
    "«Декомпозиция» показывает полную диаграмму и отдельные листы составных действий (z11, z32…). Схему можно "
    "развернуть на весь экран и экспортнуть в SVG.",
    "Вкладки «Параметры», «Объекты», «Спецификации» и «Матричная диаграмма» — для редактирования данных проекта "
    "и наглядной матрицы.",
    "Кнопка «☰ Меню» слева вверху открывает боковое меню: новый проект, открытие и сохранение, проверка, экспорт, "
    "модули, тема и справка.",
    "«Проверить проект» сверит файл с правилами ИС-2, а «Экспорт» соберёт отчёт в DOCX, схемы в SVG и матрицу в "
    "CSV. Автосохранение и резервные копии не дадут потерять работу.",
    "Модули («Модули → Управление модулями…») добавляют панель «Курсовая» и ИИ-чат. Тёмная и светлая темы — кнопка "
    "☼/☾ справа вверху. На этом всё — удачи с проектом!",
]

BUBBLE_W = 396          # width of the speech bubble in pixels
BUBBLE_X = 80          # the bubble starts right of the container edge, over Lelik's shoulder
BUBBLE_Y = 2            # and a little lower, so it keeps clear of the line above the canvas
PHOTO_W = 232           # width of Lelik under the bubble
BODY_FRACTION = 0.78    # the share of the bubble picture that is the white body; the rest is the tail
OUTLINE_W = 2.6        # outline width of the bubble, in pixels at scale 1
_MIN_SCALE = 0.40       # in a very small window the assistant shrinks instead of covering the toolbar
_TOP_CLEAR = 74         # the two toolbar rows at the top stay free, even in a short window
_INK = "#23243a"        # the bubble is white in both themes, so its text stays dark


# The outline of assistant_bubble.png (white body and tail, without the drop shadow), traced once and
# smoothed: points in ten-thousandths of the body's width and height. The bubble is drawn from it as a vector
# shape, so its edge is crisp at any size and screen scaling and there is no shadow fringe.
_SHAPE = [
    (1708,9980), (1687,9997), (1666,10000), (1650,9975), (1644,9946), (1643,9916), (1660,9708), (1692,9440),
    (1702,9321), (1734,9054), (1744,8935), (1776,8667), (1786,8548), (1806,8370), (1811,8310), (1809,8281),
    (1800,8251), (1792,8238), (1771,8219), (1750,8212), (1708,8207), (1393,8208), (1267,8232), (1205,8236),
    (827,8235), (785,8232), (743,8222), (659,8186), (596,8150), (540,8102), (484,8043), (429,7964),
    (394,7894), (362,7805), (340,7716), (316,7478), (311,7270), (295,7121), (290,6883), (274,6734),
    (269,6497), (253,6348), (248,6110), (232,5961), (227,5724), (210,5545), (206,5337), (190,5188),
    (187,4980), (169,4802), (164,4564), (148,4415), (143,4177), (127,4029), (122,3791), (106,3642),
    (101,3404), (85,3256), (80,3018), (64,2869), (59,2631), (43,2483), (38,2245), (22,2096),
    (17,1888), (0,1710), (0,1620), (4,1561), (24,1442), (39,1382), (63,1323), (108,1234),
    (146,1174), (191,1115), (240,1066), (345,989), (408,953), (471,929), (743,869), (848,855),
    (1058,810), (1163,796), (1372,750), (1477,736), (1540,721), (1645,706), (1708,691), (1813,677),
    (1875,661), (1980,650), (2253,598), (2337,591), (2421,572), (2525,561), (2630,539), (2714,531),
    (2819,509), (2924,502), (3029,479), (3134,472), (3238,449), (3343,442), (3448,420), (3553,413),
    (3658,390), (3784,383), (3888,360), (4035,353), (4140,331), (4266,323), (4392,299), (4538,294),
    (4643,271), (4811,264), (4916,241), (5104,234), (5209,212), (5398,206), (5545,180), (5734,175),
    (5859,150), (6090,147), (6237,120), (6488,117), (6635,91), (6950,87), (7096,61), (7516,58),
    (7642,33), (7683,30), (8271,29), (8333,22), (8417,3), (8480,0), (9487,0), (9550,3),
    (9592,12), (9654,35), (9696,55), (9738,84), (9795,134), (9843,185), (9870,223), (9916,312),
    (9952,401), (9976,490), (9995,609), (10000,699), (9999,818), (9982,996), (9977,1264), (9961,1412),
    (9956,1650), (9940,1799), (9935,2037), (9919,2185), (9914,2423), (9898,2572), (9893,2839), (9877,2988),
    (9874,3196), (9856,3375), (9851,3612), (9835,3761), (9830,4029), (9814,4177), (9809,4415), (9793,4564),
    (9788,4802), (9772,4950), (9767,5188), (9751,5337), (9746,5605), (9730,5753), (9725,5991), (9709,6140),
    (9704,6378), (9688,6526), (9685,6764), (9667,6943), (9662,7180), (9646,7329), (9641,7567), (9626,7716),
    (9620,7954), (9593,8162), (9563,8281), (9543,8340), (9508,8421), (9471,8489), (9445,8526), (9403,8572),
    (9361,8610), (9298,8651), (9235,8678), (9172,8699), (9109,8707), (9004,8686), (8900,8678), (8795,8656),
    (8690,8649), (8585,8626), (8480,8619), (8375,8596), (8271,8589), (8166,8567), (8040,8560), (7935,8537),
    (7809,8530), (7704,8507), (7558,8500), (7432,8475), (7285,8470), (7159,8446), (7013,8441), (6887,8416),
    (6719,8411), (6593,8386), (6404,8383), (6258,8357), (6048,8351), (5922,8327), (5671,8324), (5545,8299),
    (5503,8296), (5209,8294), (5063,8267), (4664,8264), (4538,8240), (4496,8237), (3909,8235), (3846,8229),
    (3763,8210), (3700,8206), (2903,8210), (2861,8224), (2830,8251), (2672,8475), (2576,8637), (2463,8805),
    (2388,8935), (2274,9102), (2199,9232), (2085,9400), (2010,9529), (1908,9678), (1822,9827), (1750,9929),
]


class _Bubble(QWidget):
    """The speech bubble: the shape of the art, painted with an even outline in the theme colours."""

    def __init__(self, parent):
        super().__init__(parent)
        self.fill = QColor("#ffffff")
        self.outline = QColor("#101014")
        self.scale = 1.0

    def set_colors(self, fill: str, outline: str):
        self.fill, self.outline = QColor(fill), QColor(outline)
        self.update()

    def paintEvent(self, _event):
        pen_w = OUTLINE_W * self.scale
        m = pen_w / 2 + 1.0
        w, h = self.width() - 2 * m, self.height() - 2 * m
        poly = QPolygonF([QPointF(m + x * w / 10000, m + y * h / 10000) for x, y in _SHAPE])
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setPen(QPen(self.outline, pen_w, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(self.fill)
        p.drawPolygon(poly)


class Assistant(QWidget):
    """Lelik with the bubble; a child of the main window, drawn over everything."""

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.step = 0
        self._scale = 1.0
        self._anim = None
        self.bubble = _Bubble(self)
        self.text = QLabel(self.bubble)
        self.text.setWordWrap(True)
        self.counter = QLabel(self.bubble)
        self.back = QPushButton(self.bubble)
        self.back.clicked.connect(self.prev)
        self.next = QPushButton(self.bubble)
        self.next.clicked.connect(self.next_step)
        self.close_button = QPushButton(self.bubble)
        self.close_button.clicked.connect(self.close_tour)
        self.photo = QLabel(self)
        self._photo_pix = {skin: QPixmap(str(ASSETS / f"assistant_{skin}.png")) for skin in ("pharaoh", "suit")}
        self._skin_h = {skin: pix.height() * PHOTO_W / pix.width() for skin, pix in self._photo_pix.items()}
        self._skin = load_assistant_skin()
        self.setFocusPolicy(Qt.NoFocus)
        self._apply_fonts()
        self._update()
        self.hide()

    def _colors(self) -> dict:
        """The bubble follows the theme: dark like the working area, white on the light theme."""
        p = palette(self.window.theme)
        if self.window.theme == "light":
            return {"fill": "#ffffff", "outline": "#101014", "ink": _INK, "muted": "#666b82",
                    "border": "#b9bdd4", "hover": "#e8eaff", "disabled": "#a0a4b8"}
        return {"fill": p["surface"], "outline": p["button_border"], "ink": p["ink"], "muted": p["muted"],
                "border": p["border"], "hover": p["selected"], "disabled": p["muted"]}

    def theme_changed(self):
        self._apply_fonts()
        if self.isVisible():
            self._update()

    def _apply_fonts(self):
        f = self._scale
        c = self._colors()
        self.text.setStyleSheet(f"color: {c['ink']}; background: transparent; font-size: {10.5 * f:.1f}pt;")
        self.counter.setStyleSheet(f"color: {c['muted']}; background: transparent; font-size: {8.5 * f:.1f}pt;")
        self.bubble.set_colors(c["fill"], c["outline"])
        self.setStyleSheet(
            "QPushButton { background: transparent; border: 1px solid " + c["border"] + "; border-radius: 3px;"
            f" color: {c['ink']}; padding: 0 {10 * f:.0f}px; min-height: {24 * f:.0f}px; max-height: {24 * f:.0f}px;"
            f" font-size: {9 * f:.1f}pt; }}"
            f"QPushButton:hover {{ background: {c['hover']}; border-color: #5766f3; }}"
            f"QPushButton:disabled {{ color: {c['disabled']}; border-color: {c['border']}; }}")

    # ---- the tour ---------------------------------------------------------------------------------
    def show_tour(self):
        """Show the assistant from the first line (first launch or the menu item)."""
        self.window.side_menu.close_menu()      # the bubble must not lie over the menu
        self.step = 0
        self._update()
        self._reveal()

    def next_step(self):
        if self.step >= len(TOUR) - 1:
            self.close_tour()
            return
        self.step += 1
        self._update()

    def prev(self):
        if self.step:
            self.step -= 1
            self._update()

    def close_tour(self):
        self.hide()
        save_assistant_tour_done(True)

    def toggle_skin(self):
        """Switch between the pharaoh and the suit, remember the choice and show Lelik again."""
        self._skin = "suit" if self._skin == "pharaoh" else "pharaoh"
        save_assistant_skin(self._skin)
        self._update()
        if not self.isVisible():
            self.show()
        self.reposition()

    def _line(self, step: int) -> str:
        """The tour line for a step; on the suit the greeting names Sam instead of Lelik."""
        line = tr(TOUR[step])
        if step == 0 and self._skin == "suit":
            line = line.replace(tr("Лелик"), tr("Сэм"))
        return line

    def _update(self):
        self.text.setText(self._line(self.step))
        self.text.adjustSize()
        self.counter.setText(f"{self.step + 1} / {len(TOUR)}")
        self.back.setText("‹ " + tr("Назад"))
        self.back.setEnabled(self.step > 0)
        self.back.setToolTip(tr("Назад"))
        last = self.step >= len(TOUR) - 1
        self.next.setText(tr("Готово") if last else tr("Далее") + " ›")
        self.next.setToolTip(tr("Готово") if last else tr("Далее"))
        self.close_button.setText("✕")
        self.close_button.setToolTip(tr("Закрыть"))
        self._relayout()

    def _relayout(self):
        """Place the text, the arrows and Lelik; the bubble grows with the text and shrinks
        with the window (self._scale)."""
        f = self._scale
        bw = int(BUBBLE_W * f)
        photo_w = int(PHOTO_W * f)
        photo_h = int(self._skin_h[self._skin] * f)
        bx = int(BUBBLE_X * f)
        # the text column sits half as far from the bubble's left edge as before,
        # and ends left of the cross
        text_x = int(30 * f)
        text_w = bw - int(88 * f)
        # The bubble keeps one height for the whole tour: the tallest line decides it.
        text_h = 0
        for i, _line in enumerate(TOUR):
            self.text.setText(self._line(i))
            self.text.setGeometry(text_x, int(26 * f), text_w, 10000)
            text_h = max(text_h, self.text.sizeHint().height())
        self.text.setText(self._line(self.step))
        body_h = text_h + int(26 * f) + int(40 * f)    # top margin and the row of arrows inside the white body
        bubble_h = max(body_h, round(body_h / BODY_FRACTION))
        old = self.geometry()
        self.bubble.scale = f
        self.bubble.setGeometry(bx, int(BUBBLE_Y * f), bw, bubble_h)
        self.bubble.update()
        # The children live inside the bubble, so their coordinates do not add bx.
        self.text.setGeometry(text_x, int(26 * f), text_w, text_h)
        nav_y = body_h - int(34 * f)
        self.counter.setGeometry(int(30 * f), nav_y + int(4 * f), int(60 * f), int(20 * f))
        for widget in (self.back, self.next, self.close_button):
            widget.adjustSize()
        close_w = int(30 * f)
        next_w = self.next.width()
        back_w = self.back.width()
        right = bw - int(40 * f)                      # where the cross used to end: «Далее» ends here
        self.next.setGeometry(right - next_w, nav_y, next_w, int(26 * f))
        self.back.setGeometry(right - next_w - int(8 * f) - back_w, nav_y, back_w, int(26 * f))
        # the cross sits well below the slanted top edge, left of the bubble's right corner
        self.close_button.setGeometry(bw - int(24 * f) - close_w, int(14 * f), close_w, int(22 * f))
        # Lelik stands in front of the bubble; its tail points down at his head.
        self.photo.setPixmap(self._photo_pix[self._skin].scaledToWidth(photo_w, Qt.SmoothTransformation))
        by = int(BUBBLE_Y * f)
        self.photo.setGeometry(0, by + bubble_h - int(24 * f), photo_w, photo_h)
        self.photo.raise_()
        self.resize(bx + bw, by + bubble_h - int(24 * f) + photo_h)
        self._repaint_behind(old)

    def _repaint_behind(self, old):
        """Repaint what the assistant covered before it moved or changed size (with a margin for the
        fade effect and screen scaling), so no leftover strip stays on the window behind it."""
        parent = self.parentWidget()
        if parent is not None and old.isValid():
            parent.update(old.adjusted(-24, -24, 24, 24))

    def reposition(self):
        """Keep the assistant at the bottom left, above the status bar and inside the visible screen.

        The window may be taller or narrower than the screen and than the bubble itself, so the
        assistant is also scaled down to fit what the user can actually see."""
        win = self.window
        bar = win.statusBar()
        bar_h = bar.height() if bar is not None and bar.isVisible() else 0
        top_left = win.mapToGlobal(QPoint(0, 0))
        screen = QGuiApplication.screenAt(top_left) or QGuiApplication.primaryScreen()
        avail = screen.availableGeometry() if screen is not None else win.frameGeometry()
        vis_h = min(win.height(), avail.bottom() + 1 - top_left.y())
        vis_w = min(win.width(), avail.right() + 1 - top_left.x())
        # leave the two toolbar rows at the top free, so a short window shrinks the bubble
        # instead of covering the buttons
        # the scale is computed from the unscaled size, so a short window shrinks Lelik enough
        # for the whole photo to stay inside the window instead of cutting him off
        room = vis_h - bar_h - _TOP_CLEAR - 4
        h1 = max(self.height() / max(self._scale, 0.01), 1)
        w1 = max(self.width() / max(self._scale, 0.01), 1)
        fit = min(room / h1, vis_w / (w1 + 28))
        scale = min(1.0, fit)
        if fit >= _MIN_SCALE:            # the floor only binds while the figure still fits
            scale = max(scale, _MIN_SCALE)
        if abs(scale - self._scale) > 0.01:
            self._scale = scale
            self._apply_fonts()
            self._update()
        # the bottom edge of the assistant sits just above the bottom border of the working
        # area: the bottom of the central widget, which is the status bar's top when it shows
        central = win.centralWidget()
        if central is not None:
            work_bottom = central.mapTo(win, QPoint(0, central.height())).y()
        else:
            work_bottom = vis_h - bar_h
        old = self.geometry()
        # in a short window the bubble may not climb over the toolbar rows: it sits as low as
        # the working area allows and shrinks (above) rather than covering the buttons
        self.move(16, max(_TOP_CLEAR, work_bottom - self.height() - 26))
        self._repaint_behind(old)
        self.raise_()

    def _reveal_done(self):
        self.setGraphicsEffect(None)
        self._repaint_behind(self.geometry())

    def _reveal(self):
        self.reposition()
        self.show()
        self.raise_()
        effect = QGraphicsOpacityEffect(self)
        effect.setOpacity(0.0)
        self.setGraphicsEffect(effect)
        self._anim = QPropertyAnimation(effect, b"opacity", self)
        self._anim.setDuration(240)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self._anim.finished.connect(self._reveal_done)
        self._anim.start()


def should_greet() -> bool:
    """True while the first-launch tour has not been seen yet."""
    return not load_assistant_tour_done()