"""Hover hints of the Qt interface, and the switch that turns them off («Вид → Подсказки при наведении»).

A button gets its hint here by its visible text, so a new button needs only a line in HINTS. A button that
already has its own tooltip (setToolTip) keeps it. When hints are off, the tooltips of buttons, tabs and
check boxes are not shown; the tooltips of blocks on a diagram (code and full name) stay, they are content.
"""
from __future__ import annotations

import re

from PySide6.QtCore import QEvent, QObject
from PySide6.QtWidgets import QAbstractButton, QApplication, QComboBox, QTabBar, QToolTip

from ..i18n import tr

# visible text (as written in the code, before tr) -> hint
HINTS = {
    # pages
    "Формирование СПД": "Схема действий проекта: добавление, перенос и свойства блоков. Листы как в ИС-2.",
    "Декомпозиция": "Листы декомпозиции как в ИС-2: только просмотр и экспорт в SVG.",
    "Параметры": "Все параметры проекта: знак, код (например A5.1), группа и объект.",
    "Спецификации": "Формы A, B, C, D, D1, D2 для отчёта, собранные из проекта.",
    "Матричная диаграмма": "Какой блок какой параметр находит (*) и использует (+, ?).",
    "Объекты": "Узел, сборочная единица и деталь, к которым относятся параметры.",
    "Всё дерево": "Весь проект на одном холсте, без ограничения 6×6: масштаб колесом, прокрутка перетаскиванием.",
    "Полная диаграмма": "Вся декомпозиция одной схемой.",
    # top bar
    "Меню": "Файл, последние проекты, проверка, экспорт, вид, модули.",
    # SPD
    "Дерево действий": "Показать или скрыть дерево всех блоков слева от схемы.",
    "+ Корневое": "Новый блок верхнего уровня (вне всех остальных).",
    "+ Дочернее": "Новый блок внутри выбранного. Элемент при этом станет последовательностью.",
    "Вставить до": "Новый блок перед выбранным, на том же уровне.",
    "Вставить после": "Новый блок после выбранного, на том же уровне.",
    "Условия ветвей…": "Тексты двух ветвей выбранной альтернативы («При наличии…», «При отсутствии…»).",
    "↑": "Поднять выбранный блок среди соседей.",
    "↓": "Опустить выбранный блок среди соседей.",
    "Удалить": "Удалить выбранное. Правки проекта отменяются Ctrl+Z.",
    "Изменить конструкцию": "Сделать выбранный блок элементом, последовательностью или альтернативой.",
    "Перенумеровать z…": "Заново раздать коды z11, z21, z3.10… по положению блоков в дереве.",
    "Вписать": "Масштаб, при котором вся схема помещается в окно (Ctrl+0).",
    "Сохранить свойства действия": "Записать имя, степень формализации и Примечание в проект.",
    "+ Функция (*)": "Выбранный параметр находится этим блоком (у блока одна функция).",
    "+ Аргумент (+)": "Выбранный параметр используется этим блоком. В ветвях альтернативы не ставится.",
    "+ Аргумент (?)": "Параметр альтернативы: условие выбора ветви и всё, что используют её ветви.",
    "Убрать выбранную связь": "Снять выделенную в списке функцию или аргумент.",
    "+ Новый параметр…": "Создать параметр и сразу связать его с выбранным блоком.",
    # decomposition
    "Коды": "Показывать коды блоков (z11, z32…).",
    "Структурные символы": "Показывать значки *, +, ? и ! у блоков, как в ИС-2.",
    "Сохранить лист SVG…": "Сохранить открытый лист картинкой SVG.",
    "Все листы SVG…": "Сохранить все листы в папку, по файлу на лист.",
    # tables
    "+ Параметр": "Новый параметр: знак, наименование, группа, объект.",
    "Изменить…": "Изменить выбранный параметр (или двойной щелчок по строке).",
    "+ Объект": "Новый объект. Обычно их ровно три: узел, сборочная единица, деталь.",
    "Переименовать…": "Изменить название выбранного объекта.",
    "Сохранить HTML…": "Сохранить формы в HTML, чтобы вставить в отчёт.",
    "CSV…": "Сохранить матрицу в CSV для Excel.",
    "−": "Мельче.",
    "+": "Крупнее.",
    # dialogs
    "Применить": "Применить изменения (отменяются Ctrl+Z).",
    "Отмена": "Закрыть без изменений.",
    "Закрыть": "Закрыть окно.",
    "Создать копию сейчас": "Сохранить резервную копию проекта в его текущем виде.",
    "Восстановить выбранную": "Открыть проект из выбранной копии. Текущий файл не перезаписывается.",
    "Установить": "Скачать и включить выбранный модуль.",
    "Обновить": "Скачать новую версию выбранного модуля.",
    "Выключить": "Отключить модуль, не удаляя его.",
    "Включить": "Снова включить модуль.",
    "Установить из файла…": "Установить модуль из архива .zip.",
    "Обновить список": "Заново загрузить каталог модулей.",
}

# module panels (they do not use tr)
HINTS_PLAIN = {
    "Проверить": "Проверить проект по правилам ИС-2 и курсовой.",
    "Сразу после правок": "Перепроверять проект после каждой правки.",
    "Перенести аргументы ветвей на альтернативы":
        "Снять «+» с блоков внутри ветвей и поставить «?» на альтернативу. С предпросмотром, отменяется Ctrl+Z.",
}

_CODE = re.compile(r"^z\d+(\.\d+)?$")
_lookup: dict[str, str] | None = None
_language = None


def _table():
    global _lookup, _language
    from ..i18n import get_language
    language = get_language()
    if _lookup is None or language != _language:
        _lookup = {tr(text): tr(hint) for text, hint in HINTS.items()}
        _lookup.update(HINTS_PLAIN)
        _language = language
    return _lookup


def _clean(text: str) -> str:
    text = text.replace("&", "").strip()
    text = re.sub(r"^[☰✓↶↷⚙]\s*", "", text)          # icons before the words
    return re.sub(r"\s*▾$", "", text).strip()


def hint_for(text: str) -> str:
    """Hint for a visible button or tab text ('' if there is none)."""
    clean = _clean(text)
    table = _table()
    if clean in table:
        return table[clean]
    if clean.startswith(tr("Колесо мыши — масштаб схемы")):
        return tr("Колесо мыши масштабирует схему; выключите, чтобы колесо прокручивало, а масштаб был на Ctrl.")
    if clean.startswith(tr("Подсказки при наведении")):
        return tr("Пояснения к кнопкам и вкладкам при наведении мыши.")
    return ""


class HintFilter(QObject):
    """Installed on the application: shows the hints and hides them when they are switched off."""

    def __init__(self, enabled=True, parent=None):
        super().__init__(parent)
        self.enabled = enabled

    def eventFilter(self, obj, event):
        if event.type() != QEvent.ToolTip or not isinstance(obj, (QAbstractButton, QTabBar, QComboBox)):
            return False
        if not self.enabled:
            QToolTip.hideText()
            event.ignore()
            return True
        if isinstance(obj, QAbstractButton) and not obj.toolTip():
            text = hint_for(obj.text())
            if text:
                QToolTip.showText(event.globalPos(), text, obj)
                return True
        if isinstance(obj, QTabBar):
            index = obj.tabAt(event.pos())
            if index >= 0 and not obj.tabToolTip(index):
                label = obj.tabText(index)
                text = hint_for(label) or (tr("Лист {code}").format(code=label) if _CODE.match(label) else "")
                if text:
                    QToolTip.showText(event.globalPos(), text, obj)
                    return True
        return False


_filter: HintFilter | None = None


def install(enabled: bool) -> HintFilter:
    global _filter
    app = QApplication.instance()
    if _filter is None:
        _filter = HintFilter(enabled, app)
        app.installEventFilter(_filter)
    _filter.enabled = enabled
    return _filter


def enabled() -> bool:
    return _filter is None or _filter.enabled
