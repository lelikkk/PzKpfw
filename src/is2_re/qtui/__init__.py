"""PzKpfw interface on Qt (PySide6), the main interface since 1.2.0.

The classic Tk interface (is2_re.gui) remains available: «Меню → Вид →
Классический интерфейс» or ``python -m is2_re.app --classic``.
"""
from __future__ import annotations

import sys
from pathlib import Path

ASSETS = Path(__file__).resolve().parent.parent / "assets"
APP_USER_MODEL_ID = "PzKpfw.Editor"      # same ID as the installer shortcuts


def app_icon():
    """The PzKpfw icon: .ico on Windows (several sizes for the title bar and the taskbar), .png elsewhere."""
    from PySide6.QtGui import QIcon
    icon = QIcon()
    for name in (("pzkpfw.ico", "pzkpfw.png") if sys.platform == "win32" else ("pzkpfw.png", "pzkpfw.ico")):
        path = ASSETS / name
        if path.is_file():
            icon.addFile(str(path))
            if not icon.isNull():
                break
    return icon


def _windows_taskbar_id():
    """Without an explicit AppUserModelID Windows groups the window under python.exe and shows the
    Python icon in the taskbar (this happens when PzKpfw is started from the source folder)."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
    except Exception:
        pass


def install_qt_translations(app):
    """Qt's own strings (Yes / No / OK / Cancel of message boxes, Copy / Paste in text fields) in the language of
    PzKpfw. PySide6 ships qtbase_*.qm for ru, uk, de, fr, es, he; the pre-1918 pack uses the Russian one."""
    from PySide6.QtCore import QLibraryInfo, QTranslator
    from ..i18n import get_language
    language = {"ru_pre1918": "ru"}.get(get_language(), get_language())
    translator = QTranslator(app)
    if translator.load("qtbase_" + language, QLibraryInfo.path(QLibraryInfo.TranslationsPath)):
        app.installTranslator(translator)
    elif language in STANDARD_BUTTONS:
        translator = _ButtonsTranslator(STANDARD_BUTTONS[language], app)
        app.installTranslator(translator)
    app._pz_qt_translator = translator          # keep a reference
    return translator


# Standard buttons for languages PySide6 has no qtbase_*.qm for.
STANDARD_BUTTONS = {
    "el": {"OK": "OK", "Cancel": "Ακύρωση", "Yes": "Ναι", "No": "Όχι", "Save": "Αποθήκευση", "Discard": "Απόρριψη",
           "Close": "Κλείσιμο", "Apply": "Εφαρμογή", "Open": "Άνοιγμα", "Abort": "Διακοπή", "Retry": "Επανάληψη",
           "Ignore": "Παράβλεψη", "Help": "Βοήθεια", "Reset": "Επαναφορά", "Yes to All": "Ναι σε όλα",
           "No to All": "Όχι σε όλα", "Save All": "Αποθήκευση όλων", "Restore Defaults": "Επαναφορά προεπιλογών",
           "Show Details...": "Εμφάνιση λεπτομερειών...", "Hide Details...": "Απόκρυψη λεπτομερειών..."},
}


def _buttons_translator_class():
    from PySide6.QtCore import QTranslator

    class ButtonsTranslator(QTranslator):
        def __init__(self, table, parent=None):
            super().__init__(parent)
            self.table = table

        def isEmpty(self):
            return False

        def translate(self, context, source, disambiguation=None, n=-1):
            if context in ("QPlatformTheme", "QDialogButtonBox", "QMessageBox", "QGnomeTheme"):
                text = self.table.get((source or "").replace("&", ""))
                if text is not None:
                    return text
            return ""          # not ours: Qt keeps the source text

    return ButtonsTranslator


def _ButtonsTranslator(table, parent):
    return _buttons_translator_class()(table, parent)


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtWidgets import QApplication
    # Crisp on 125 % / 150 % screens: Qt is DPI aware; fractional factors pass through unrounded.
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    _windows_taskbar_id()
    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setApplicationName("PzKpfw")
    app.setWindowIcon(app_icon())        # every window and dialog, the title bar and the taskbar
    install_qt_translations(app)
    app.setOrganizationName("PzKpfw")
    app.setStyle("Fusion")
    from .main_window import MainWindow
    window = MainWindow()
    window.setWindowIcon(app.windowIcon())
    window.show()
    if argv and not argv[0].startswith("-"):
        window.open_file(argv[0])
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
