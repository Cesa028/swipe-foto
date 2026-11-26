"""SwipeFoto - avvio. Uso: python swipefoto.py [cartella o foto ...]"""
from __future__ import annotations

import ctypes
import os
import sys

from PySide6.QtCore import QLibraryInfo, QTimer, QTranslator
from PySide6.QtWidgets import QApplication, QMessageBox

from common import APP_AUTHOR, APP_NAME, DATA_DIR, log, setup_logging


def main():
    setup_logging()
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(f"{APP_AUTHOR}.{APP_NAME}")
    except (AttributeError, OSError):
        pass
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setStyle("Fusion")
    translator = QTranslator(app)  # pulsanti delle finestre Qt in italiano
    if translator.load("qtbase_it", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
        app.installTranslator(translator)

    def crash(kind, value, tb):
        log.error("Errore non gestito", exc_info=(kind, value, tb))
        QMessageBox.warning(None, APP_NAME, "Qualcosa è andato storto. Le tue scelte sono salvate.\n"
                            f"I dettagli sono in {DATA_DIR / 'log.txt'}")

    sys.excepthook = crash
    from ui import MainWindow
    window = MainWindow(app)
    window.show()
    paths = [p for p in app.arguments()[1:] if os.path.exists(p)]
    if paths:
        QTimer.singleShot(0, lambda: window.open_sources(paths))
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
