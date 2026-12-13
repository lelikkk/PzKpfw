"""Colours and the Qt style sheet of PzKpfw (the same palettes as the classic UI)."""
from __future__ import annotations

from ..ui_theme import PALETTES

# Diagram colours (the classic interface uses the same).
DIAGRAM = {
    "dark": {"bg": "#1b1b29", "grid": "#262636", "node": "#282836", "node_border": "#72758d",
             "alt_border": "#70cfcb", "shadow": "#12121d", "ink": "#f3f3f8", "muted": "#aaaabd",
             "edge": "#737d9a", "seq": "#70cfcb", "selected_fill": "#30365f", "selected": "#5766f3",
             "hover": "#3a3d5c"},
    "light": {"bg": "#ffffff", "grid": "#eef2f7", "node": "#ffffff", "node_border": "#526c88",
              "alt_border": "#207a75", "shadow": "#e8edf5", "ink": "#222338", "muted": "#65697d",
              "edge": "#8ba0b8", "seq": "#4874ad", "selected_fill": "#e8eaff", "selected": "#5766f3",
              "hover": "#f0f2ff"},
}


def palette(name: str) -> dict:
    return PALETTES.get(name, PALETTES["dark"])


def style_sheet(name: str) -> str:
    p = palette(name)
    return f"""
* {{ font-family: "Segoe UI", "Inter", "Noto Sans", Arial, sans-serif; font-size: 10pt; }}
QMainWindow, QWidget#Page, QDialog {{ background: {p['bg']}; color: {p['ink']}; }}
QWidget {{ color: {p['ink']}; }}
QLabel[muted="true"] {{ color: {p['muted']}; }}
QLabel[heading="true"] {{ font-size: 12pt; font-weight: 600; }}
QToolTip {{ background: {p['surface']}; color: {p['ink']}; border: 1px solid {p['border']}; padding: 4px 6px; }}

QPushButton, QToolButton {{
    background: {p['button']}; color: {p['ink']}; border: 1px solid {p['border']};
    border-radius: 2px; padding: 0 14px; min-height: 32px; max-height: 32px;
}}
QPushButton:hover, QToolButton:hover {{ border-color: {p['accent']}; background: {p['selected']}; }}
QPushButton:pressed, QToolButton:pressed {{ background: {p['tab']}; }}
QPushButton:disabled, QToolButton:disabled {{ color: {p['muted']}; background: {p['disabled']}; border-color: {p['border']}; }}
QPushButton:checked, QToolButton:checked {{ background: {p['primary']}; border-color: {p['primary']}; color: #ffffff; }}
QPushButton[primary="true"] {{ background: {p['primary']}; border-color: {p['primary']}; color: #ffffff; }}
QPushButton[primary="true"]:hover {{ background: {p['hover']}; }}
QPushButton[danger="true"] {{ color: #ff6b61; }}
QPushButton[flat="true"], QToolButton[flat="true"] {{ background: transparent; border-color: transparent; }}
QPushButton[flat="true"]:hover, QToolButton[flat="true"]:hover {{ background: {p['selected']}; }}
QToolButton::menu-indicator {{ image: none; width: 0; }}

QPushButton[nav="true"] {{ background: {p['tab']}; border: 1px solid {p['tab_border']}; border-radius: 2px; padding: 0 14px; }}
QPushButton[nav="true"]:checked {{ background: {p['primary']}; border-color: {p['primary']}; color: #ffffff; }}

QLineEdit, QPlainTextEdit, QTextEdit, QComboBox, QSpinBox {{
    background: {p['field']}; color: {p['ink']}; border: 1px solid {p['border']}; border-radius: 2px;
    padding: 5px 6px; selection-background-color: {p['primary']}; selection-color: #ffffff;
}}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QComboBox:focus, QSpinBox:focus {{ border-color: {p['primary']}; }}
QComboBox::drop-down {{ border: none; width: 18px; }}
QComboBox QAbstractItemView {{ background: {p['surface']}; color: {p['ink']}; border: 1px solid {p['border']};
    selection-background-color: {p['primary']}; selection-color: #ffffff; }}

QTabBar::tab {{ background: {p['tab']}; color: {p['ink']}; border: 1px solid {p['border']}; border-radius: 2px;
    padding: 4px 11px; margin-right: 2px; font-size: 9.5pt; }}
QTabBar::tab:selected {{ background: {p['primary']}; border-color: {p['primary']}; color: #ffffff; }}
QTabBar::tab:hover:!selected {{ border-color: {p['accent']}; }}
QTabBar QToolButton {{ padding: 0 4px; border-radius: 2px; }}

QTableView, QTreeView, QListView {{
    background: {p['field']}; alternate-background-color: {p['surface']}; color: {p['ink']};
    border: 1px solid {p['border']}; border-radius: 2px; gridline-color: {p['border']};
    selection-background-color: {p['primary']}; selection-color: #ffffff;
}}
QHeaderView::section {{ background: {p['surface']}; color: {p['muted']}; border: none;
    border-right: 1px solid {p['border']}; border-bottom: 1px solid {p['border']}; padding: 5px 6px; font-weight: 600; }}
QTableCornerButton::section {{ background: {p['surface']}; border: none; }}

QScrollBar:vertical {{ background: transparent; width: 11px; margin: 2px; }}
QScrollBar:horizontal {{ background: transparent; height: 11px; margin: 2px; }}
QScrollBar::handle {{ background: {p['border']}; border-radius: 4px; min-height: 30px; min-width: 30px; }}
QScrollBar::handle:hover {{ background: {p['button_border']}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QScrollArea QScrollBar:vertical {{ width: 7px; margin: 1px; }}
QScrollArea QScrollBar::handle {{ background: transparent; border-radius: 3px; }}
QScrollArea QScrollBar::handle:hover {{ background: {p['muted']}; }}
QSplitter::handle:horizontal {{ width: 2px; }}
QSplitter::handle:vertical {{ height: 2px; }}

QScrollArea, QScrollArea > QWidget > QWidget#ScrollBody {{ background: transparent; border: none; }}
QGraphicsView {{ border: none; }}
QSplitter::handle {{ background: transparent; }}
QSplitter::handle:hover {{ background: {p['border']}; }}
QStatusBar {{ background: {p['bg']}; color: {p['muted']}; }}
QStatusBar QLabel {{ color: {p['muted']}; font-size: 11pt; }}
QLabel[hint="true"] {{ font-size: 10.5pt; }}
QMessageBox QLabel#qt_msgbox_label {{ min-width: 340px; }}
QMessageBox QPushButton {{ min-width: 96px; }}
QMenuBar {{ background: {p['bg']}; color: {p['ink']}; }}
QMenuBar::item:selected {{ background: {p['selected']}; }}
QMenu {{ background: {p['surface']}; color: {p['ink']}; border: 1px solid {p['border']}; padding: 4px; }}
QMenu::item {{ padding: 5px 22px 5px 14px; border-radius: 2px; }}
QMenu::item:selected {{ background: {p['primary']}; color: #ffffff; }}
QMenu::item:disabled {{ color: {p['muted']}; }}
QMenu::separator {{ height: 1px; background: {p['border']}; margin: 4px 6px; }}
QCheckBox::indicator {{ width: 15px; height: 15px; border: 1px solid {p['button_border']}; border-radius: 3px; background: {p['field']}; }}
QCheckBox::indicator:checked {{ background: {p['primary']}; border-color: {p['primary']}; }}

QFrame#Card, QWidget#Card {{ background: {p['surface']}; border: 1px solid {p['border']}; border-radius: 3px; }}
QFrame#SideMenu {{ background: {p['surface']}; border-right: 1px solid {p['border']}; }}
QFrame#Dock {{ background: {p['bg']}; border-left: 1px solid {p['border']}; }}
QPushButton[menuItem="true"] {{ text-align: left; background: transparent; border: none; padding: 0 12px; min-height: 32px; max-height: 32px; border-radius: 2px; }}
QPushButton[menuItem="true"]:hover {{ background: {p['selected']}; }}
QPushButton[menuItem="true"][subItem="true"] {{ padding-left: 28px; }}
QLabel[menuHeading="true"] {{ color: {p['accent']}; font-size: 8.5pt; font-weight: 700; padding: 6px 12px 3px 12px; }}
QFrame[menuRule="true"] {{ background: {p['border']}; border: none; min-height: 1px; max-height: 1px; margin: 8px 6px 2px 6px; }}
QPushButton[history="true"] {{ font-weight: 600; padding: 0 12px; }}
QPushButton[history="true"]:enabled {{ border-color: {p['button_border']}; }}
QPlainTextEdit#InlineEditor {{ border: 2px solid {p['primary']}; border-radius: 2px; padding: 2px 4px; }}
"""
