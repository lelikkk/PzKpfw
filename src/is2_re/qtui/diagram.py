"""The SPD / decomposition diagram on one Qt canvas.

Everything is drawn once in scene units (the layout of coursework.CourseScene)
and the view transform does the zoom: text is scaled together with the
blocks, smoothly and with fractional sizes, antialiased. Wheel scrolling and
zoom are animated; touchpad gestures (two-finger scroll, pinch) are native.
"""
from __future__ import annotations

from PySide6.QtCore import (QEasingCurve, QPointF, QRectF, Qt, QVariantAnimation, Signal)
from PySide6.QtGui import (QBrush, QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPen, QPolygonF,
                           QTransform)
from PySide6.QtWidgets import (QGraphicsItem, QGraphicsObject, QGraphicsScene, QGraphicsSimpleTextItem, QGraphicsView,
                               QPlainTextEdit)

from ..coursework import CourseScene, edge_paths
from .theme import DIAGRAM

TITLE_PT, CODE_PT, SMALL_PT = 10.0, 8.5, 7.5
MIN_ZOOM, MAX_ZOOM = 0.12, 3.0
TEXT_LOD = 0.32          # below this scale text is not drawn (unreadable anyway)


def _font(size, bold=False):
    font = QFont("Arial")
    font.setPointSizeF(size)
    font.setBold(bold)
    font.setHintingPreference(QFont.PreferNoHinting)   # smooth scaling, no jumps between sizes
    return font


PAD = 4.0          # px around a text item: room for glyphs the font draws past their measured box


class PaddedText(QGraphicsSimpleTextItem):
    """Text on a sheet (names, codes, the structural symbols [ ? { * + next to blocks). Its bounding box has a
    margin, so a repaint that touches the glyph always repaints the item too; it paints with its own saved
    painter state and ignores mouse clicks (they go through to the view, like a click on empty space)."""

    def __init__(self, text, font):
        super().__init__(text)
        self.setFont(font)
        self.setAcceptedMouseButtons(Qt.NoButton)

    def boundingRect(self):
        return super().boundingRect().adjusted(-PAD, -PAD, PAD, PAD)

    def shape(self):
        path = QPainterPath()
        path.addRect(super().boundingRect())
        return path

    def paint(self, painter, option, widget=None):
        painter.save()
        super().paint(painter, option, widget)
        painter.restore()


class MarkItem(QGraphicsItem):
    """A structural symbol between blocks (the «+» of a loop). Paints with its own saved painter state and lies
    above the links, so a repaint of the neighbouring blocks cannot hide it."""

    def __init__(self, text, anchor: QPointF, colour: QColor):
        super().__init__()
        self.text, self.colour, self.font = text, colour, _font(12, True)
        metrics = QFontMetricsF(self.font)
        self.rect = QRectF(0, 0, metrics.horizontalAdvance(text) + 4, metrics.height())
        self.setPos(anchor.x() - 2, anchor.y() - self.rect.height() / 2)
        self.setZValue(1)
        self.setAcceptedMouseButtons(Qt.NoButton)      # clicks go through to the view (pan), as on empty space

    def boundingRect(self):
        return self.rect.adjusted(-PAD, -PAD, PAD, PAD)

    def paint(self, painter, option, widget=None):
        painter.save()
        painter.setFont(self.font)
        painter.setPen(self.colour)
        painter.drawText(self.rect, Qt.AlignCenter, self.text)
        painter.restore()


class NodeItem(QGraphicsObject):
    """One block: frame, title, code, function mark, alternative cells."""

    def __init__(self, node, scene_info: CourseScene, colours, *, mark="", sheet_head=False):
        super().__init__()
        self.node = node
        self.ident = node.ident
        self.w, self.h = scene_info.node_width, scene_info.node_height
        self.colours = colours
        self.mark = mark
        self.sheet_head = sheet_head
        self.selected = False
        self.hover = False
        self.setPos(node.x, node.y)
        self.setAcceptHoverEvents(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(f"{node.code}\n{node.title}")

    def boundingRect(self):
        return QRectF(-3, -3, self.w + 7, self.h + 8)       # shadow (+2, +3) and the 2.4 px selection frame

    def set_selected(self, value):
        if value != self.selected:
            self.selected = value
            self.update()

    def hoverEnterEvent(self, event):
        self.hover = True
        self.update()

    def hoverLeaveEvent(self, event):
        self.hover = False
        self.update()

    def paint(self, painter: QPainter, option, widget=None):
        c = self.colours
        lod = option.levelOfDetailFromTransform(painter.worldTransform())
        rect = QRectF(0, 0, self.w, self.h)
        alt = self.node.kind == "1"
        border = QColor(c["selected"] if self.selected else (c["alt_border"] if alt else c["node_border"]))
        fill = QColor(c["selected_fill"] if self.selected else (c["hover"] if self.hover else c["node"]))
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(c["shadow"]))
        painter.drawRoundedRect(rect.translated(2, 3), 4, 4)
        pen = QPen(border, 2.4 if self.selected else 1.3)
        pen.setCosmetic(lod < 0.6)
        painter.setPen(pen)
        painter.setBrush(fill)
        painter.drawRoundedRect(rect, 4, 4)
        if self.sheet_head:
            inner = QPen(border, 1.0)
            painter.setPen(inner)
            painter.setBrush(Qt.NoBrush)
            painter.drawRoundedRect(rect.adjusted(3, 3, -3, -3), 3, 3)
        band = 16.0 if alt else 0.0
        if alt:
            painter.setPen(QPen(border, 1.0))
            painter.drawLine(QPointF(0, self.h - band), QPointF(self.w, self.h - band))
            painter.drawLine(QPointF(self.w / 2, self.h - band), QPointF(self.w / 2, self.h))
        if lod < TEXT_LOD:
            return
        ink = QColor(c["ink"])
        painter.setPen(ink)
        pad = 6.0
        code_font = _font(CODE_PT, True)
        code_metrics = QFontMetricsF(code_font)
        code_h = code_metrics.height()
        bottom = self.h - band - 2
        title_rect = QRectF(pad, pad - 1, self.w - 2 * pad, bottom - code_h - pad)
        painter.setFont(_font(TITLE_PT))
        painter.drawText(title_rect, Qt.AlignHCenter | Qt.AlignTop | Qt.TextWordWrap,
                         _fit(self.node.title, _font(TITLE_PT), title_rect))
        painter.setFont(code_font)
        code_rect = QRectF(pad, bottom - code_h, self.w - 2 * pad, code_h)
        painter.drawText(code_rect, Qt.AlignRight | Qt.AlignVCenter, self.node.code)
        if self.mark:
            code_width = code_metrics.horizontalAdvance(self.node.code) + 8
            mark_rect = QRectF(pad, bottom - code_h, self.w - 2 * pad - code_width, code_h)
            painter.drawText(mark_rect, Qt.AlignLeft | Qt.AlignVCenter,
                             code_metrics.elidedText(self.mark, Qt.ElideRight, mark_rect.width()))
        if alt:
            painter.setFont(_font(SMALL_PT))
            for number, left in (("1", 0.0), ("2", self.w / 2)):
                painter.drawText(QRectF(left, self.h - band, self.w / 2, band), Qt.AlignCenter, number)


_FIT_CACHE: dict = {}


def _fit(text, font, rect):
    """Cut the title with … so that it fits the block (cached: layouts are stable)."""
    key = (text, rect.width(), rect.height())
    cached = _FIT_CACHE.get(key)
    if cached is not None:
        return cached
    metrics = QFontMetricsF(font)
    result = text
    flags = int(Qt.TextWordWrap)
    if metrics.boundingRect(rect, flags, text).height() > rect.height() + 0.5:
        words = text.split()
        while words:
            words.pop()
            candidate = " ".join(words) + "…"
            if metrics.boundingRect(rect, flags, candidate).height() <= rect.height() + 0.5:
                result = candidate
                break
        else:
            result = metrics.elidedText(text, Qt.ElideRight, rect.width())
    if len(_FIT_CACHE) > 20000:
        _FIT_CACHE.clear()
    _FIT_CACHE[key] = result
    return result


class DiagramScene(QGraphicsScene):
    """Every item the scene creates is also held in a Python list (self._keep).

    PySide6 6.12: QGraphicsItem.parentItem() on a top-level item returns None and hands the item's ownership to the
    temporary Python wrapper; when that wrapper is collected, the item is deleted from the scene. That is what made
    the texts and the loop «+» vanish after a click (the click looked for the block under the cursor with
    parentItem()) and come back when the tab was rebuilt. The list keeps every item alive whatever a call does to
    its ownership; _node_at no longer calls parentItem()."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.theme = "dark"
        self.nodes: dict[str, NodeItem] = {}
        self.selected_id: str | None = None
        self._keep = []

    # ---- items held by Python (see the class docstring) ---------------------------------------------
    def clear(self):
        super().clear()
        self._keep = []

    def addItem(self, item):
        super().addItem(item)
        self._keep.append(item)

    def addPath(self, *args):
        item = super().addPath(*args)
        self._keep.append(item)
        return item

    def addText(self, *args):
        item = super().addText(*args)
        self._keep.append(item)
        return item

    def addSimpleText(self, *args):
        item = super().addSimpleText(*args)
        self._keep.append(item)
        return item

    def drawBackground(self, painter, rect):
        c = DIAGRAM[self.theme]
        painter.fillRect(rect, QColor(c["bg"]))
        view = self.views()[0] if self.views() else None
        scale = view.transform().m11() if view else 1.0
        step = 215.0 / 2
        while step * scale < 18:
            step *= 2
        pen = QPen(QColor(c["grid"]), 0)
        painter.setPen(pen)
        left = int(rect.left() // step) * step
        top = int(rect.top() // step) * step
        lines = []
        x = left
        while x < rect.right():
            lines.append((QPointF(x, rect.top()), QPointF(x, rect.bottom())))
            x += step
        y = top
        while y < rect.bottom():
            lines.append((QPointF(rect.left(), y), QPointF(rect.right(), y)))
            y += step
        for a, b in lines:
            painter.drawLine(a, b)

    def populate(self, scene: CourseScene, *, theme: str, marks=None, sheet_heads=(), selected=None,
                 placeholder: tuple[str, str] | None = None):
        self.clear()
        self.nodes = {}
        self.theme = theme
        c = DIAGRAM[theme]
        if placeholder is not None:
            title, text = placeholder
            item = self.addText(title)
            item.setDefaultTextColor(QColor(c["ink"]))
            item.setFont(_font(14, True))
            sub = self.addText(text)
            sub.setDefaultTextColor(QColor(c["muted"]))
            sub.setFont(_font(10))
            sub.setPos(0, 34)
            self.setSceneRect(QRectF(-40, -40, 700, 300))
            return
        marks = marks or {}
        by_id = {n.ident: n for n in scene.nodes}
        edges = QPainterPath()
        arrows = QPainterPath()
        for edge, points in edge_paths(scene):
            x1, y1, x2, y2, x3, y3, x4, y4 = points
            edges.moveTo(x1, y1)
            edges.lineTo(x2, y2)
            edges.lineTo(x3, y3)
            edges.lineTo(x4, y4)
            if edge.kind == "1":
                arrows.addPolygon(QPolygonF([QPointF(x4, y4), QPointF(x4 - 4, y4 - 8), QPointF(x4 + 4, y4 - 8)]))
        pen = QPen(QColor(c["edge"]), 1.4)
        pen.setCosmetic(False)
        self.addPath(edges, pen)
        if not arrows.isEmpty():
            self.addPath(arrows, QPen(Qt.NoPen), QBrush(QColor(c["edge"])))
        seq = QPainterPath()
        seq_arrows = QPainterPath()
        children = {}
        for edge in scene.edges:
            if edge.target in by_id:
                children.setdefault(edge.source, []).append(by_id[edge.target])
        loop_marks = []
        for parent in scene.nodes:
            kids = sorted(children.get(parent.ident, ()), key=lambda n: n.x)
            if parent.kind == "2" and len(kids) > 1:
                for a, b in zip(kids, kids[1:]):
                    y = a.y + scene.node_height / 2
                    seq.moveTo(a.x + scene.node_width, y)
                    seq.lineTo(b.x - 2, y)
                    seq_arrows.addPolygon(QPolygonF([QPointF(b.x, y), QPointF(b.x - 7, y - 3.5), QPointF(b.x - 7, y + 3.5)]))
            if parent.kind == "3":
                for kid in kids:
                    loop_marks.append(((parent.x + scene.node_width / 2) + 7,
                                       (parent.y + scene.node_height + kid.y) / 2))
        if not seq.isEmpty():
            self.addPath(seq, QPen(QColor(c["seq"]), 1.3))
            self.addPath(seq_arrows, QPen(Qt.NoPen), QBrush(QColor(c["seq"])))
        for x, y in loop_marks:
            self.addItem(MarkItem("+", QPointF(x, y), QColor(c["ink"])))
        for node in scene.nodes:
            item = NodeItem(node, scene, c, mark=marks.get(node.ident, ""), sheet_head=node.ident in sheet_heads)
            self.addItem(item)
            self.nodes[node.ident] = item
        margin = 60
        self.setSceneRect(QRectF(-margin, -margin, scene.width + 2 * margin, scene.height + 2 * margin))
        self.select(selected)

    def select(self, ident):
        if self.selected_id in self.nodes:
            self.nodes[self.selected_id].set_selected(False)
        self.selected_id = ident if ident in self.nodes else None
        if self.selected_id:
            self.nodes[self.selected_id].set_selected(True)


class SheetNode(QGraphicsObject):
    """A block of a decomposition sheet (frame only; texts are separate items)."""

    def __init__(self, ident, rect, colours, alt=False):
        super().__init__()
        self.ident = ident
        self.rect = rect
        self.colours = colours
        self.alt = alt
        self.selected = False
        self.hover = False
        self.setAcceptHoverEvents(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setZValue(-1)

    def boundingRect(self):
        return self.rect.adjusted(-2, -2, 4, 5)

    def set_selected(self, value):
        if value != self.selected:
            self.selected = value
            self.update()

    def hoverEnterEvent(self, event):
        self.hover = True
        self.update()

    def hoverLeaveEvent(self, event):
        self.hover = False
        self.update()

    def paint(self, painter, option, widget=None):
        c = self.colours
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(c["shadow"]))
        painter.drawRect(self.rect.translated(2, 3))
        border = QColor(c["selected"] if self.selected else (c["alt_border"] if self.alt else c["node_border"]))
        painter.setPen(QPen(border, 2.2 if self.selected else 1.3))
        painter.setBrush(QColor(c["selected_fill"] if self.selected else (c["hover"] if self.hover else c["node"])))
        painter.drawRect(self.rect)


class SheetScene(DiagramScene):
    """A decomposition sheet from decomposition_view.primitives (the same drawing as the SVG export)."""

    def populate_primitives(self, ops, width, height, *, theme, kinds, selected=None):
        self.clear()
        self.nodes = {}
        self.theme = theme
        c = DIAGRAM[theme]
        plain = QPainterPath()
        arrowed = QPainterPath()
        heads = QPainterPath()
        fonts = {}
        for op in ops:
            if op[0] == "rect":
                _, x, y, w, h, ident = op
                item = SheetNode(ident, QRectF(x, y, w, h), c, alt=kinds.get(ident) == "1")
                self.addItem(item)
                self.nodes[ident] = item
            elif op[0] == "path":
                _, points, arrow = op
                path = arrowed if arrow else plain
                path.moveTo(*points[0])
                for point in points[1:]:
                    path.lineTo(*point)
                if arrow and len(points) >= 2:
                    (x1, y1), (x2, y2) = points[-2], points[-1]
                    from math import atan2, cos, sin
                    angle = atan2(y2 - y1, x2 - x1)
                    left = QPointF(x2 - 8 * cos(angle - 0.4), y2 - 8 * sin(angle - 0.4))
                    right = QPointF(x2 - 8 * cos(angle + 0.4), y2 - 8 * sin(angle + 0.4))
                    heads.addPolygon(QPolygonF([QPointF(x2, y2), left, right]))
            else:
                _, x, y, value, size, anchor = op
                font = fonts.get(size)
                if font is None:
                    font = fonts[size] = QFont("Arial")
                    font.setPixelSize(int(size))
                    font.setHintingPreference(QFont.PreferNoHinting)
                text = PaddedText(value, font)
                self.addItem(text)
                text.setBrush(QColor(c["ink"]))
                box = QGraphicsSimpleTextItem.boundingRect(text)        # the text itself, without the margin
                dx = {"start": 0, "middle": -box.width() / 2, "end": -box.width()}[anchor]
                text.setPos(x + dx, y - box.height() / 2)
        self.addPath(plain, QPen(QColor(c["edge"]), 1.1))
        self.addPath(arrowed, QPen(QColor(c["seq"]), 1.1))
        self.addPath(heads, QPen(Qt.NoPen), QBrush(QColor(c["seq"])))
        self.setSceneRect(QRectF(-40, -30, width + 80, height + 60))
        self.select(selected)


class InlineEditor(QPlainTextEdit):
    """Name editor laid over a block: Enter saves, Shift+Enter breaks the line, Esc cancels."""

    def __init__(self, parent, text, commit):
        super().__init__(parent)
        self.setObjectName("InlineEditor")
        self._commit = commit
        self._done = False
        self.setPlainText(text)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.selectAll()

    def finish(self, save=True):
        if self._done:
            return
        self._done = True
        text = self.toPlainText()
        self.hide()
        self.deleteLater()
        if save:
            self._commit(text)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and not event.modifiers() & Qt.ShiftModifier:
            self.finish(True)
            return
        if event.key() == Qt.Key_Escape:
            self.finish(False)
            return
        super().keyPressEvent(event)

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        self.finish(True)


def wheel_hint(capital=False) -> str:
    """How the wheel works now, for the hint lines under the diagrams."""
    from ..i18n import tr
    text = (tr("колесо — масштаб, Shift + колесо — вбок, Ctrl + колесо — вверх-вниз") if DiagramView.wheel_zooms
            else tr("Ctrl + колесо — масштаб"))
    return text[:1].upper() + text[1:] if capital else text


class DiagramView(QGraphicsView):
    """Canvas with animated zoom (wheel or Ctrl + wheel, pinch) and smooth scrolling."""

    # A mouse wheel zooms (the diagram is mostly looked at as a whole); a touchpad keeps panning
    # with two fingers. False: the old behaviour, the wheel scrolls and Ctrl + wheel zooms.
    wheel_zooms = True

    selected = Signal(str)          # block clicked
    opened = Signal(str)            # block double-clicked
    menu_requested = Signal(str, object)   # block (or '') and global position
    zoom_changed = Signal(float)

    def __init__(self, parent=None, scene_class=None):
        super().__init__(parent)
        self.diagram = (scene_class or DiagramScene)(self)
        self.setScene(self.diagram)
        self.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing | QPainter.SmoothPixmapTransform)
        self.setViewportUpdateMode(QGraphicsView.SmartViewportUpdate)
        # No DontSavePainterState: the blocks change pen, brush and font while painting and do not restore them.
        self.setTransformationAnchor(QGraphicsView.NoAnchor)
        self.setResizeAnchor(QGraphicsView.NoAnchor)
        self.setDragMode(QGraphicsView.NoDrag)
        self.setFrameShape(QGraphicsView.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self._zoom = 1.0
        self._zoom_anim = QVariantAnimation(self)
        self._zoom_anim.setDuration(170)
        self._zoom_anim.setEasingCurve(QEasingCurve.OutCubic)
        self._zoom_anim.valueChanged.connect(self._apply_animated_zoom)
        self._zoom_anchor = None
        self._scroll_anims = {}
        self._pan_from = None
        self._inline_editor = None

    # ---- inline editing ----------------------------------------------------------------------------
    def edit_inline(self, ident, text, commit):
        self.close_inline_editor()
        node = self.diagram.nodes.get(ident)
        if node is None:
            return None
        rect = self.mapFromScene(node.sceneBoundingRect()).boundingRect()
        width = max(rect.width(), 240)
        height = max(rect.height(), 64)
        rect.setWidth(width)
        rect.setHeight(height)
        rect = rect.intersected(self.viewport().rect().adjusted(4, 4, -4, -4)) if not self.viewport().rect().contains(rect) else rect
        editor = InlineEditor(self.viewport(), text, commit)
        editor.setGeometry(rect)
        editor.show()
        editor.setFocus(Qt.MouseFocusReason)
        self._inline_editor = editor
        return editor

    def close_inline_editor(self, save=True):
        editor = getattr(self, "_inline_editor", None)
        self._inline_editor = None
        if editor is not None:
            try:
                editor.finish(save)
            except RuntimeError:       # already deleted
                pass

    # ---- zoom ------------------------------------------------------------------------------------
    @property
    def zoom(self):
        return self._zoom

    def _set_zoom(self, value, anchor_view: QPointF | None):
        self.close_inline_editor()
        value = max(MIN_ZOOM, min(MAX_ZOOM, value))
        if anchor_view is None:
            anchor_view = QPointF(self.viewport().width() / 2, self.viewport().height() / 2)
        scene_point = self.mapToScene(anchor_view.toPoint())
        self.setTransform(QTransform.fromScale(value, value))
        self._zoom = value
        # Keep the scene point under the anchor where it was.
        moved = self.mapFromScene(scene_point)
        delta = moved - anchor_view.toPoint()
        self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() + delta.x())
        self.verticalScrollBar().setValue(self.verticalScrollBar().value() + delta.y())
        self.zoom_changed.emit(value)

    def _apply_animated_zoom(self, value):
        self._set_zoom(float(value), self._zoom_anchor)

    def zoom_to(self, value, anchor_view: QPointF | None = None, *, animate=True):
        value = max(MIN_ZOOM, min(MAX_ZOOM, value))
        target = value
        if self._zoom_anim.state() == QVariantAnimation.Running:
            self._zoom_anim.stop()
        self._zoom_anchor = anchor_view
        if not animate:
            self._set_zoom(target, anchor_view)
            return
        self._zoom_anim.setStartValue(self._zoom)
        self._zoom_anim.setEndValue(target)
        self._zoom_anim.start()

    def zoom_by(self, factor, anchor_view=None):
        base = self._zoom_anim.endValue() if self._zoom_anim.state() == QVariantAnimation.Running else self._zoom
        self.zoom_to(float(base) * factor, anchor_view)

    def fit(self, *, animate=True, max_zoom=1.4):
        rect = self.diagram.itemsBoundingRect()
        if rect.isEmpty():
            return
        view = self.viewport().rect()
        scale = min((view.width() - 40) / rect.width(), (view.height() - 40) / rect.height(), max_zoom)
        scale = max(MIN_ZOOM, scale)
        self.zoom_to(scale, animate=False)
        self.centerOn(rect.center())

    def reset_zoom(self):
        self.zoom_to(1.0)

    # ---- input -------------------------------------------------------------------------------------
    def wheelEvent(self, event):
        self.close_inline_editor()
        mods = event.modifiers()
        pixel = event.pixelDelta()
        angle = event.angleDelta()
        # A notched mouse wheel sends multiples of 120 and no pixel delta; touchpads (and free-spinning
        # wheels) send pixel deltas or small steps, and keep panning.
        mouse_wheel = pixel.isNull() and angle.x() == 0 and angle.y() != 0 and angle.y() % 120 == 0
        zoom_gesture = bool(mods & Qt.ControlModifier)
        if self.wheel_zooms and mouse_wheel and not (mods & Qt.ShiftModifier):
            zoom_gesture = not zoom_gesture         # wheel zooms, Ctrl + wheel scrolls up and down
        if zoom_gesture:
            steps = angle.y() / 120.0 if angle.y() else pixel.y() / 60.0
            if steps:
                self.zoom_by(1.15 ** steps, event.position())
            event.accept()
            return
        if not pixel.isNull():
            # Touchpad: already smooth, follow the fingers exactly.
            dx, dy = pixel.x(), pixel.y()
            if mods & Qt.ShiftModifier and not dx:
                dx, dy = dy, 0
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - dx)
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - dy)
            event.accept()
            return
        dx, dy = angle.x(), angle.y()
        if mods & Qt.ShiftModifier and not dx:
            dx, dy = dy, 0
        if dy:
            self._glide(self.verticalScrollBar(), -dy / 120.0 * 90)
        if dx:
            self._glide(self.horizontalScrollBar(), -dx / 120.0 * 90)
        event.accept()

    def _glide(self, bar, delta):
        anim = self._scroll_anims.get(bar)
        if anim is None:
            anim = QVariantAnimation(self)
            anim.setDuration(160)
            anim.setEasingCurve(QEasingCurve.OutCubic)
            anim.valueChanged.connect(lambda v, b=bar: b.setValue(round(v)))
            self._scroll_anims[bar] = anim
        target = (anim.endValue() if anim.state() == QVariantAnimation.Running else bar.value()) + delta
        target = max(bar.minimum(), min(bar.maximum(), target))
        anim.stop()
        anim.setStartValue(float(bar.value()))
        anim.setEndValue(float(target))
        anim.start()

    def viewportEvent(self, event):
        if event.type() == event.Type.NativeGesture:
            if event.gestureType() == Qt.ZoomNativeGesture:
                self._set_zoom(self._zoom * (1.0 + event.value()), event.position())
                return True
        return super().viewportEvent(event)

    def _node_at(self, pos):
        """The block under the point. Blocks are top-level items with an `ident`; texts and marks lie on top of
        them and are skipped. No parentItem() here: in PySide6 6.12 it deleted the text under the cursor."""
        for item in self.items(pos):
            if getattr(item, "ident", None) is not None:
                return item
        return None

    def mousePressEvent(self, event):
        self.close_inline_editor()
        if event.button() == Qt.MiddleButton or (event.button() == Qt.LeftButton and event.modifiers() & Qt.AltModifier):
            self._pan_from = event.position()
            self.viewport().setCursor(Qt.ClosedHandCursor)
            event.accept()
            return
        if event.button() == Qt.LeftButton:
            node = self._node_at(event.position().toPoint())
            if node is not None:
                self.selected.emit(node.ident)
            else:
                self._pan_from = event.position()      # drag on empty space pans
                self.viewport().setCursor(Qt.ClosedHandCursor)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._pan_from is not None:
            delta = event.position() - self._pan_from
            self._pan_from = event.position()
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - round(delta.x()))
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - round(delta.y()))
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._pan_from is not None:
            self._pan_from = None
            self.viewport().unsetCursor()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event):
        node = self._node_at(event.position().toPoint())
        if node is not None and event.button() == Qt.LeftButton:
            self.opened.emit(node.ident)
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def contextMenuEvent(self, event):
        node = self._node_at(event.pos())
        if node is not None:
            self.selected.emit(node.ident)
        self.menu_requested.emit(node.ident if node else "", event.globalPos())
        event.accept()

    # ---- helpers -----------------------------------------------------------------------------------
    def reveal(self, ident):
        item = self.diagram.nodes.get(ident)
        if item is not None:
            self.ensureVisible(item.sceneBoundingRect(), 60, 60)

    def center_on(self, ident):
        item = self.diagram.nodes.get(ident)
        if item is not None:
            self.centerOn(item.sceneBoundingRect().center())

    def keep_view(self):
        """Remember the view to restore it after the scene is rebuilt."""
        return (self.horizontalScrollBar().value(), self.verticalScrollBar().value())

    def restore_view(self, state):
        self.horizontalScrollBar().setValue(state[0])
        self.verticalScrollBar().setValue(state[1])
