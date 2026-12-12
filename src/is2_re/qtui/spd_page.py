"""«Формирование СПД»: the action structure, its sheets and the block inspector."""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (QComboBox, QFrame, QHBoxLayout, QHeaderView, QLineEdit, QMenu, QMessageBox,
                               QPlainTextEdit, QScrollArea, QSplitter, QTabBar, QTableWidget, QTableWidgetItem,
                               QToolButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget, QFormLayout)

from ..coursework import (SPD_SHEET_DEPTH, spd_sheet_parent, build_course_scene, renumber_structure, set_alternative_labels,
                          spd_sheet_heads)
from ..decomposition import convert_action, insert_sibling
from ..gui_models import action_tree_rows
from ..i18n import tr
from ..is2_spd_view import is2_block_marks
from ..specifications import (action_code, add_primary_link, parameter_code, primary_links, remove_primary_link)
from ..ui_theme import load_spd_tree_visible, save_spd_tree_visible
from .diagram import DiagramView, wheel_hint
from .widgets import FlowLayout, FormDialog, button, label

KINDS = [("elementary", tr("Элементарное")), ("sequence", tr("Последовательность")),
         ("alternative", tr("Альтернатива")), ("iteration", tr("Цикл"))]
KIND_TEXT = {"0": tr("Элемент"), "1": tr("Альтернатива"), "2": tr("Последовательность"), "3": tr("Цикл")}
FORMAL = [("0", tr("Аналитическая")), ("1", tr("Эмпирическая")), ("2", tr("Алгоритмическая")), ("3", tr("Статистическая"))]
STATUS = [("0", tr("0 — элемент")), ("1", tr("1 — составное"))]
MARK_NAME = {"*": tr("функция"), "+": tr("аргумент"), ".": tr("по умолчанию"), "?": tr("аргумент альтернативы"),
             "!": tr("параметр цикла")}


class SpdPage(QWidget):
    status = Signal(str)

    def __init__(self, window):
        super().__init__()
        self.setObjectName("Page")
        self.window = window
        self.focus_id = None
        self.depth = None
        self.selected_id = None
        self._scene_key = None
        self._marks_cache = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        # ---- commands
        commands = QWidget()
        flow = FlowLayout(commands, spacing=5, line_spacing=5)
        self.tree_button = button(tr("Дерево действий"), self._toggle_tree, checkable=True)
        self.add_root_button = button(tr("+ Корневое"), self.add_root)
        self.add_child_button = button(tr("+ Дочернее"), self.add_child, primary=True)
        self.insert_before_button = button(tr("Вставить до"), lambda: self.insert(False))
        self.insert_after_button = button(tr("Вставить после"), lambda: self.insert(True))
        self.labels_button = button(tr("Условия ветвей…"), self.alternative_labels)
        self.up_button = button("↑", lambda: self.move(-1))
        self.down_button = button("↓", lambda: self.move(1))
        self.delete_button = button(tr("Удалить"), self.delete, danger=True)
        self.convert_button = QToolButton()
        self.convert_button.setText(tr("Изменить конструкцию") + " ▾")
        self.convert_button.setPopupMode(QToolButton.InstantPopup)
        menu = QMenu(self.convert_button)
        for kind, text in KINDS:
            menu.addAction(text, lambda k=kind: self.convert(k))
        self.convert_button.setMenu(menu)
        for widget in (self.tree_button, self.add_root_button, self.add_child_button, self.insert_before_button,
                       self.insert_after_button, self.labels_button, self.up_button, self.down_button,
                       self.delete_button, self.convert_button):
            flow.addWidget(widget)
        self.renumber_button = button(tr("Перенумеровать z…"), self.renumber)
        self.fit_button = button(tr("Вписать"), lambda: self.view.fit())
        flow.add_right(self.renumber_button)
        flow.add_right(self.fit_button)
        layout.addWidget(commands)

        # ---- sheets
        self.sheets = QTabBar()
        self.sheets.setExpanding(False)
        self.sheets.setDrawBase(False)
        self.sheets.setUsesScrollButtons(True)
        self.sheets.currentChanged.connect(self._sheet_changed)
        self._sheet_keys = []
        layout.addWidget(self.sheets)

        # ---- tree | diagram | inspector
        self.split = QSplitter(Qt.Horizontal)
        self.split.setChildrenCollapsible(False)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels([tr("Действие"), tr("Код")])
        self.tree.setUniformRowHeights(True)
        self.tree.header().setStretchLastSection(False)
        self.tree.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.tree.header().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.tree.setEditTriggers(QTreeWidget.NoEditTriggers)
        self.tree.itemDoubleClicked.connect(self._tree_rename)
        self.tree.itemChanged.connect(self._tree_renamed)
        self.tree.itemSelectionChanged.connect(self._tree_selected)
        self.tree.setMinimumWidth(260)
        center = QWidget()
        center_layout = QVBoxLayout(center)
        center_layout.setContentsMargins(0, 0, 0, 0)
        center_layout.setSpacing(4)
        self.view = DiagramView()
        self.view.selected.connect(self.select)
        self.view.opened.connect(self.open_block)
        self.view.menu_requested.connect(self._context_menu)
        self.view.zoom_changed.connect(lambda _z: self._update_caption())
        center_layout.addWidget(self.view, 1)
        self.caption = label("", muted=True)
        self.caption.setProperty("hint", True)
        from PySide6.QtWidgets import QSizePolicy
        self.caption.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)   # long hint must not widen the window
        center_layout.addWidget(self.caption)
        self.inspector = Inspector(self)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        self.inspector.setObjectName("ScrollBody")
        scroll.setWidget(self.inspector)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setMinimumWidth(300)
        self.split.addWidget(self.tree)
        self.split.addWidget(center)
        self.split.addWidget(scroll)
        self.split.setStretchFactor(0, 0)
        self.split.setStretchFactor(1, 1)
        self.split.setStretchFactor(2, 0)
        self.split.setSizes([400, 820, 340])
        layout.addWidget(self.split, 1)
        self.tree.setVisible(load_spd_tree_visible())
        self.tree_button.setChecked(self.tree.isVisible())
        self._pending_fit = False

    # ---- data ----------------------------------------------------------------------------------
    @property
    def doc(self):
        return self.window.session.doc

    def refresh(self, event=None):
        doc = self.doc
        kind = getattr(event, "kind", "")
        if doc is None:
            self.selected_id = None
            self.focus_id = None
            self._refresh_sheets()
            self.tree.clear()
            self.view.diagram.populate(None, theme=self.window.theme,
                                       placeholder=(tr("Создайте или откройте проект"),
                                                    tr("Здесь появится схема вашей модели.")))
            self.inspector.show_action(None)
            self._update_buttons()
            self.caption.setText("")
            return
        ids = {n.get("id", "") for n in doc.actions}
        if kind in ("open", "new", "restore"):
            self._show_root_sheet()
            self.selected_id = None
            self._pending_fit = True
        if self.selected_id not in ids:
            self.selected_id = None
        if self.focus_id is not None and self.focus_id not in ids:
            self._show_root_sheet()
        self._marks_cache = None
        self._refresh_sheets()
        self._refresh_tree()
        self.draw()
        self.inspector.show_action(self.selected_id)
        self._update_buttons()

    def set_theme(self):
        self.draw()

    def _marks(self):
        if self._marks_cache is None:
            self._marks_cache = is2_block_marks(self.doc)
        return self._marks_cache

    def draw(self, *, keep_view=True):
        doc = self.doc
        if doc is None:
            return
        state = self.view.keep_view() if keep_view and not self._pending_fit else None
        scene = build_course_scene(doc, self.focus_id, max_depth=self.depth)
        heads = set(spd_sheet_heads(doc)) - {self.focus_id} if self.depth == SPD_SHEET_DEPTH else set()
        self.view.diagram.populate(scene, theme=self.window.theme, marks=self._marks(), sheet_heads=heads,
                                   selected=self.selected_id)
        if self._pending_fit:
            self._pending_fit = False
            QTimer.singleShot(0, lambda: self.view.fit(animate=False))
        elif state is not None:
            self.view.restore_view(state)
        self._update_caption()

    def _update_caption(self):
        doc = self.doc
        if doc is None:
            return
        title = tr("Весь проект") if self.focus_id is None else action_code(doc.action(self.focus_id))
        scope = (tr("лист") if self.depth == SPD_SHEET_DEPTH else
                 tr("глубина {depth}").format(depth=self.depth) if isinstance(self.depth, int) else tr("всё дерево"))
        self.caption.setText(tr("{title} · {scope} · {zoom}%{hint}").format(
            title=title, scope=scope, zoom=round(self.view.zoom * 100), hint="") +
            "   " + tr("{wheel} · перетаскивание по пустому месту — прокрутка · двойной щелчок — открыть лист").format(
                wheel=wheel_hint(capital=True)))

    def update_hint(self):
        self._update_caption()

    # ---- sheets ------------------------------------------------------------------------------------
    def _show_root_sheet(self):
        """Start as IS-2 does: on the sheet of the root (z11); without actions, the whole tree."""
        heads = spd_sheet_heads(self.doc) if self.doc is not None else []
        self.focus_id, self.depth = (heads[0], SPD_SHEET_DEPTH) if heads else (None, None)

    def _sheet_list(self):
        """The IS-2 sheets (z11, then decStr), and the whole tree on one canvas: no 6x6 limit,
        zoom and scroll (the old «Общая схема» showed depth 2, i.e. almost the z11 sheet)."""
        sheets = []
        if self.doc is not None:
            sheets += [(ident, action_code(self.doc.action(ident))) for ident in spd_sheet_heads(self.doc)]
        return sheets + [(None, tr("Всё дерево"))]

    def _refresh_sheets(self):
        sheets = self._sheet_list() if self.doc is not None else []
        keys = [k for k, _ in sheets]
        self.sheets.blockSignals(True)
        if keys != self._sheet_keys or [self.sheets.tabText(i) for i in range(self.sheets.count())] != [t for _, t in sheets]:
            while self.sheets.count():
                self.sheets.removeTab(0)
            for key, text in sheets:
                index = self.sheets.addTab(text)
                name = self.doc.action(key).get("name", "") if key is not None and self.doc is not None else ""
                if name:
                    self.sheets.setTabToolTip(index, tr("Лист {code}: {name}").format(code=text, name=name))
            self._sheet_keys = keys
        current = self.focus_id if (self.focus_id is None and self.depth is None) or self.depth == SPD_SHEET_DEPTH else "∅"
        index = keys.index(current) if current in keys else -1
        self.sheets.setCurrentIndex(index)
        self.sheets.blockSignals(False)
        self.sheets.setVisible(bool(sheets))

    def _sheet_changed(self, index):
        if 0 <= index < len(self._sheet_keys):
            key = self._sheet_keys[index]
            self.show_scene(key, None if key is None else SPD_SHEET_DEPTH)

    def show_scene(self, focus, depth):
        self.focus_id, self.depth = focus, depth
        self._pending_fit = True
        self._refresh_sheets()
        self.draw()

    def open_block(self, ident):
        """Double click: a sheet head opens its sheet; the head of the sheet that is
        already shown leads back up to the sheet it was opened from (as in IS-2)."""
        if self.doc is None:
            return
        heads = spd_sheet_heads(self.doc)
        if ident not in heads:
            return                      # only sheet heads have a sheet of their own
        if ident == self.focus_id and self.depth == SPD_SHEET_DEPTH:
            parent = spd_sheet_parent(self.doc, ident)
            if parent is None:
                self.show_scene(None, None)
            else:
                self.show_scene(parent, SPD_SHEET_DEPTH)
            self.select(ident)
            QTimer.singleShot(0, lambda: self.view.center_on(ident))
            return
        self.show_scene(ident, SPD_SHEET_DEPTH)

    def rename_inline(self, ident):
        """Double click on a block: edit its name right on the diagram."""
        if self.doc is None or self.doc.action(ident) is None:
            return
        self.select(ident)

        def commit(text, ident=ident):
            self._rename(ident, text)
        self.view.edit_inline(ident, self.doc.action(ident).get("name", ""), commit)

    def _rename(self, ident, text):
        text = " ".join(text.split())
        doc = self.doc
        if doc is None or doc.action(ident) is None or not text or text == doc.action(ident).get("name", ""):
            return
        self._change(tr("Изменены свойства действия {code}").format(code=action_code(doc.action(ident))),
                     lambda d: d.update_action(ident, name=text))

    def _tree_rename(self, item, column):
        item.setFlags(item.flags() | Qt.ItemIsEditable)
        self.tree.editItem(item, 0)

    def _tree_renamed(self, item, column):
        if column == 0 and item.flags() & Qt.ItemIsEditable:
            item.setFlags(item.flags() & ~Qt.ItemIsEditable)
            QTimer.singleShot(0, lambda ident=item.data(0, Qt.UserRole), text=item.text(0): self._rename(ident, text))

    # ---- tree --------------------------------------------------------------------------------------
    def _toggle_tree(self):
        visible = self.tree_button.isChecked()
        self.tree.setVisible(visible)
        save_spd_tree_visible(visible)

    def _refresh_tree(self):
        if not self.tree.isVisible() and self.tree.topLevelItemCount():
            self.tree.clear()          # rebuilt when shown
            return
        self.tree.blockSignals(True)
        self.tree.clear()
        nodes = {n.get("id", ""): n for n in self.doc.actions}
        stack = []
        self._tree_items = {}
        for row in action_tree_rows(self.doc):
            node = nodes[row.action_id]
            item = QTreeWidgetItem([node.get("name", ""), action_code(node)])
            item.setData(0, Qt.UserRole, row.action_id)
            del stack[row.depth:]
            if stack:
                stack[-1].addChild(item)
            else:
                self.tree.addTopLevelItem(item)
            stack.append(item)
            self._tree_items[row.action_id] = item
        self.tree.expandAll()
        if self.selected_id in self._tree_items:
            self.tree.setCurrentItem(self._tree_items[self.selected_id])
        self.tree.blockSignals(False)

    def _tree_selected(self):
        item = self.tree.currentItem()
        if item is not None:
            self.select(item.data(0, Qt.UserRole), from_tree=True)

    # ---- selection ---------------------------------------------------------------------------------
    def select(self, ident, from_tree=False):
        if self.doc is None:
            return
        self.selected_id = ident
        if ident not in self.view.diagram.nodes and ident:
            # Not on this sheet: open the SPD sheet the block is drawn on.
            heads = spd_sheet_heads(self.doc)
            sheet, current = None, ident
            while current is not None:
                if current in heads[1:]:
                    sheet = current
                    break
                current = self._parent(current)
            self.focus_id, self.depth = (sheet, SPD_SHEET_DEPTH) if sheet else (heads[0] if heads else None, SPD_SHEET_DEPTH)
            self._refresh_sheets()
            self.draw(keep_view=False)
            self.view.center_on(ident)
        self.view.diagram.select(ident)
        self.inspector.show_action(ident)
        if not from_tree and self.tree.isVisible() and ident in getattr(self, "_tree_items", {}):
            self.tree.blockSignals(True)
            self.tree.setCurrentItem(self._tree_items[ident])
            self.tree.blockSignals(False)
        self._update_buttons()

    def reveal(self, ident):
        self.select(ident)
        self.view.center_on(ident)

    def _update_buttons(self):
        doc = self.doc
        has_doc = doc is not None
        node = doc.action(self.selected_id) if has_doc and self.selected_id else None
        parent = self._parent(self.selected_id) if node is not None else None
        for widget in (self.add_root_button, self.renumber_button, self.fit_button, self.tree_button):
            widget.setEnabled(has_doc)
        for widget in (self.add_child_button, self.delete_button, self.convert_button):
            widget.setEnabled(node is not None)
        for widget in (self.insert_before_button, self.insert_after_button, self.up_button, self.down_button):
            widget.setEnabled(parent is not None)
        self.labels_button.setEnabled(node is not None and node.get("type") == "1")

    def _parent(self, ident):
        for link in self.doc.links:
            if link.get("type") == "2" and link.get("afe2") == ident:
                return link.get("afe1")
        return None

    def _context_menu(self, ident, position):
        if self.doc is None:
            return
        menu = QMenu(self)
        if ident:
            menu.addAction(tr("+ Дочернее"), self.add_child)
            menu.addAction(tr("Вставить до"), lambda: self.insert(False))
            menu.addAction(tr("Вставить после"), lambda: self.insert(True))
            sub = menu.addMenu(tr("Изменить конструкцию"))
            for kind, text in KINDS:
                sub.addAction(text, lambda k=kind: self.convert(k))
            if self.doc.action(ident).get("type") == "1":
                menu.addAction(tr("Условия ветвей…"), self.alternative_labels)
            menu.addSeparator()
            if self.doc.composition_children(ident):
                menu.addAction(tr("Открыть лист"), lambda: self.open_block(ident))
            menu.addAction(tr("Удалить"), self.delete)
        else:
            menu.addAction(tr("+ Корневое"), self.add_root)
            menu.addAction(tr("Вписать"), self.view.fit)
        menu.exec(position)

    # ---- commands ----------------------------------------------------------------------------------
    def _change(self, label_text, edit, select_result=False):
        try:
            result = self.window.session.change(label_text, edit)
        except Exception as exc:
            QMessageBox.warning(self, tr("Действие"), str(exc))
            return None
        if select_result and isinstance(result, str):
            self.select(result)
        self.status.emit(label_text)
        return result

    def _ask_new_action(self, title, *, with_kind=True):
        name = QLineEdit(tr("Новое действие"))
        name.selectAll()
        kind = QComboBox()
        for key, text in KINDS:
            kind.addItem(text, key)
        formal = QComboBox()
        for key, text in FORMAL:
            formal.addItem(text, key)
        fields = [("name", tr("Название"), name)]
        if with_kind:
            fields += [("kind", tr("Тип конструкции"), kind), ("formal", tr("Степень формализации"), formal)]
        dialog = FormDialog(self, title, fields)
        if dialog.exec() != FormDialog.Accepted or not name.text().strip():
            return None
        return name.text().strip(), kind.currentData(), formal.currentData()

    def _add(self, parent_id, title):
        answer = self._ask_new_action(title)
        if answer is None:
            return
        name, kind, formal = answer

        def edit(doc):
            ident = doc.add_action(name, action_type="0", formalization=formal, parent_id=parent_id)
            if kind != "elementary":
                convert_action(doc, ident, kind)
            return ident
        self._change(tr("Создано действие {name}").format(name=name), edit, select_result=True)

    def add_root(self):
        if self.doc is not None:
            self._add(None, tr("Новое действие"))

    def add_child(self):
        if self.doc is None or not self.selected_id:
            return
        node = self.doc.action(self.selected_id)
        if node.get("type") == "0":
            answer = QMessageBox.question(
                self, tr("Действие"),
                tr("Выбранный блок — элемент. Сделать его последовательностью и добавить в неё действие?"))
            if answer != QMessageBox.Yes:
                return
            name_answer = self._ask_new_action(tr("Новое действие"), with_kind=False)
            if name_answer is None:
                return
            parent = self.selected_id

            def edit(doc):
                result = convert_action(doc, parent, "sequence", child_names=[name_answer[0], tr("Новое действие")])
                return result["created_child_ids"][0]
            self._change(tr("Действие {code} стало последовательностью").format(code=action_code(node)), edit,
                         select_result=True)
            return
        self._add(self.selected_id, tr("Новое действие"))

    def insert(self, after):
        if self.doc is None or not self.selected_id or self._parent(self.selected_id) is None:
            return
        answer = self._ask_new_action(tr("Вставка действия"), with_kind=False)
        if answer is None:
            return
        anchor = self.selected_id

        def edit(doc):
            result = insert_sibling(doc, anchor, after=after, name=answer[0])
            return result["created_action_id"]
        self._change(tr("Добавлено соседнее действие"), edit, select_result=True)

    def convert(self, kind):
        if self.doc is None or not self.selected_id:
            return
        ident = self.selected_id
        self._change(tr("Преобразовано действие {code}").format(code=action_code(self.doc.action(ident))),
                     lambda doc: convert_action(doc, ident, kind))

    def alternative_labels(self):
        if self.doc is None or not self.selected_id:
            return
        node = self.doc.action(self.selected_id)
        if node.get("type") != "1":
            return
        old = [x.get("text", "") for x in node.findall("alts")]
        first = QLineEdit(old[0] if old else tr("Условие 1"))
        second = QLineEdit(old[1] if len(old) > 1 else tr("Условие 2"))
        dialog = FormDialog(self, tr("Варианты альтернативы"), [("a", tr("Вариант 1"), first), ("b", tr("Вариант 2"), second)])
        if dialog.exec() != FormDialog.Accepted:
            return
        ident = self.selected_id
        self._change(tr("Подписи альтернативы {action_id}").format(action_id=action_code(node)),
                     lambda doc: set_alternative_labels(doc, ident, [first.text(), second.text()]))

    def move(self, direction):
        if self.doc is None or not self.selected_id:
            return
        ident = self.selected_id
        parent = self._parent(ident)
        if parent is None:
            return

        def edit(doc):
            order = doc.sibling_order(parent)
            index = order.index(ident)
            target = index + direction
            if 0 <= target < len(order):
                order[index], order[target] = order[target], order[index]
                doc.reorder_children(parent, order)
        self._change(tr("Изменён порядок действия {code}").format(code=action_code(self.doc.action(ident))), edit)

    def delete(self):
        if self.doc is None or not self.selected_id:
            return
        ident = self.selected_id
        subtree, stack = set(), [ident]
        while stack:
            current = stack.pop()
            if current not in subtree:
                subtree.add(current)
                stack.extend(self.doc.composition_children(current))
        content = self.doc.root.find("models/ConceptModel/content")
        content_refs = [n for n in (list(content) if content is not None else []) if n.get("e1") in subtree]
        code = action_code(self.doc.action(ident))
        text = tr("Удалить действие {ident}?").format(ident=code)
        if len(subtree) > 1:
            text = tr("Удалить {code} вместе с вложенными действиями ({count})?").format(code=code, count=len(subtree) - 1)
        matrix = self.doc.root.find("./models/primaryModel/matrix")
        matrix_refs = [c for c in (list(matrix) if matrix is not None else []) if c.get("e1") in subtree]
        if matrix_refs:
            text += "\n\n" + tr("Связи с параметрами в матрице тоже удалятся: {count}.").format(count=len(matrix_refs))
        if content_refs:
            text += "\n\n" + tr("Вместе с ними удалятся связи концептуальной модели: {count}.").format(count=len(content_refs))
        if QMessageBox.question(self, tr("Удаление действия"), text) != QMessageBox.Yes:
            return
        self.selected_id = self._parent(ident)

        def edit(doc):
            cells = doc.root.find("./models/primaryModel/matrix")
            if cells is not None:
                for cell in list(cells):
                    if cell.get("e1") in subtree:
                        cells.remove(cell)
            doc.delete_action(ident, cascade=len(subtree) > 1, cascade_content=bool(content_refs))
        self._change(tr("Удалено действие {code}").format(code=code), edit)

    def renumber(self):
        if self.doc is None:
            return
        if QMessageBox.question(self, tr("Нумерация действий"),
                                tr("Назначить коды вида z11, z21, z3.10 по глубине дерева и порядку обхода?")) != QMessageBox.Yes:
            return
        self._change(tr("Коды действий перенумерованы (PzKpfw)"), renumber_structure)


class Inspector(QWidget):
    """Properties of the selected block and its functions/arguments."""

    def __init__(self, page: SpdPage):
        super().__init__()
        self.page = page
        self.ident = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 0, 6, 0)
        layout.setSpacing(6)
        layout.addWidget(label(tr("СВОЙСТВА ДЕЙСТВИЯ"), heading=True))
        self.code = label(tr("Выберите действие"), muted=True, wrap=True)
        layout.addWidget(self.code)
        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignLeft)
        form.setRowWrapPolicy(QFormLayout.WrapAllRows)
        self.name = QPlainTextEdit()
        self.name.setFixedHeight(64)
        self.formal = QComboBox()
        for key, text in FORMAL:
            self.formal.addItem(text, key)
        self.status = QComboBox()
        for key, text in STATUS:
            self.status.addItem(text, key)
        self.mark = QLineEdit()
        self.mark.setPlaceholderText(tr("По формуле (N): …, По таблице N, Определяется специалистом или Константа: …"))
        self.mark.returnPressed.connect(self.apply)
        form.addRow(tr("Наименование"), self.name)
        form.addRow(tr("Степень формализации"), self.formal)
        form.addRow(tr("Статус"), self.status)
        form.addRow(tr("Примечание (метка)"), self.mark)
        layout.addLayout(form)
        self.apply_button = button(tr("Сохранить свойства действия"), self.apply, primary=True)
        layout.addWidget(self.apply_button)
        line = QFrame()
        line.setFrameShape(QFrame.HLine)
        layout.addWidget(line)
        layout.addWidget(label(tr("ФУНКЦИИ И АРГУМЕНТЫ"), heading=True))
        self.param = QComboBox()
        self.param.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.param.setMinimumContentsLength(12)
        self.param.setEditable(True)
        self.param.setInsertPolicy(QComboBox.NoInsert)
        self.param.completer().setFilterMode(Qt.MatchContains)
        self.param.completer().setCompletionMode(self.param.completer().CompletionMode.PopupCompletion)
        layout.addWidget(self.param)
        row_widget = QWidget()
        row = FlowLayout(row_widget, spacing=5, line_spacing=5)
        self.add_function = button(tr("+ Функция (*)"), lambda: self.link("*"))
        self.add_argument = button(tr("+ Аргумент (+)"), lambda: self.link("+"))
        self.add_alt_argument = button(tr("+ Аргумент (?)"), lambda: self.link("?"))
        for widget in (self.add_function, self.add_argument, self.add_alt_argument):
            row.addWidget(widget)
        layout.addWidget(row_widget)
        self.links = QTableWidget(0, 2)
        self.links.setHorizontalHeaderLabels([tr("Роль"), tr("Параметр")])
        self.links.verticalHeader().hide()
        self.links.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.links.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.links.setSelectionBehavior(QTableWidget.SelectRows)
        self.links.setEditTriggers(QTableWidget.NoEditTriggers)
        self.links.setMinimumHeight(140)
        layout.addWidget(self.links, 1)
        self.remove_link = button(tr("Убрать выбранную связь"), self.unlink)
        layout.addWidget(self.remove_link)
        self.new_param = button(tr("+ Новый параметр…"), lambda: page.window.fresh_page("params").add_parameter())
        layout.addWidget(self.new_param)
        layout.addStretch(1)
        self.setEnabled(False)

    def show_action(self, ident):
        doc = self.page.doc
        self.ident = ident
        node = doc.action(ident) if doc is not None and ident else None
        self.setEnabled(node is not None)
        self.links.setRowCount(0)
        if node is None:
            self.code.setText(tr("Выберите действие"))
            self.name.setPlainText("")
            self.mark.setText("")
            return
        kind = node.get("type", "")
        extra = ""
        if kind == "1":
            extra = " · " + " / ".join(x.get("text", "") for x in node.findall("alts"))
        self.code.setText(f"<b>{action_code(node)}</b> · {KIND_TEXT.get(kind, kind)}{extra}")
        self.name.setPlainText(node.get("name", ""))
        self.formal.setCurrentIndex(max(0, self.formal.findData(node.get("formalization", "0"))))
        self.status.setCurrentIndex(max(0, self.status.findData(node.get("status", "0"))))
        self.mark.setText(node.get("mark", ""))
        params = {p.get("id", ""): p for p in doc.params_node.findall("param")}
        current = self.param.currentData()
        self.param.blockSignals(True)
        self.param.clear()
        for pid, p in params.items():
            self.param.addItem(f"{p.get('sign', '')} · {parameter_code(p)} · {p.get('name', '')}", pid)
        if current is not None:
            index = self.param.findData(current)
            if index >= 0:
                self.param.setCurrentIndex(index)
        self.param.blockSignals(False)
        element = kind == "0"
        self.add_function.setVisible(element)
        self.add_argument.setVisible(element)
        self.add_alt_argument.setVisible(kind == "1")
        links, _ = primary_links(doc)
        for action, pid, marker, _power in links:
            if action != ident:
                continue
            p = params.get(pid)
            row = self.links.rowCount()
            self.links.insertRow(row)
            role = QTableWidgetItem(f"{marker}  {MARK_NAME.get(marker, '')}")
            role.setData(Qt.UserRole, (pid, marker))
            self.links.setItem(row, 0, role)
            self.links.setItem(row, 1, QTableWidgetItem(
                f"{p.get('sign', '')} · {parameter_code(p)} · {p.get('name', '')}" if p is not None else pid))

    def apply(self):
        doc = self.page.doc
        if doc is None or not self.ident:
            return
        name = self.name.toPlainText().strip()
        if not name:
            QMessageBox.warning(self, tr("Действие"), tr("Наименование не может быть пустым"))
            return
        ident = self.ident
        changes = dict(name=name, formalization=self.formal.currentData(), status=self.status.currentData(),
                       mark=self.mark.text())
        self.page._change(tr("Изменены свойства действия {code}").format(code=action_code(doc.action(ident))),
                          lambda d: d.update_action(ident, **changes))

    def link(self, marker):
        doc = self.page.doc
        pid = self.param.currentData()
        if doc is None or not self.ident or not pid:
            return
        ident = self.ident
        if marker == "?":
            import xml.etree.ElementTree as ET

            def edit(d):
                matrix = d.root.find("./models/primaryModel/matrix")
                if matrix is None:
                    return
                if any(c.get("e1") == ident and c.get("e2") == pid and c.get("char") == "63" for c in matrix):
                    return
                ET.SubElement(matrix, "AElement", {"e1": ident, "e3": "0", "e2": pid, "id": "0", "name": "",
                                                   "char": "63", "power": "1", "type": "4"})
        else:
            def edit(d):
                add_primary_link(d, ident, pid, marker)
        self.page._change(tr("Привязан параметр к действию"), edit)

    def unlink(self):
        doc = self.page.doc
        row = self.links.currentRow()
        if doc is None or not self.ident or row < 0:
            return
        pid, marker = self.links.item(row, 0).data(Qt.UserRole)
        ident = self.ident
        if marker == "?":
            def edit(d):
                matrix = d.root.find("./models/primaryModel/matrix")
                if matrix is None:
                    return
                for cell in list(matrix):
                    if cell.get("e1") == ident and cell.get("e2") == pid and cell.get("char") == "63":
                        matrix.remove(cell)
        else:
            def edit(d):
                remove_primary_link(d, ident, pid, marker)
        self.page._change(tr("Удалена привязка параметра"), edit)
