"""Entry point: python -m livelang"""
from __future__ import annotations

import logging
import sys
from pathlib import Path

from PySide6.QtGui import QIcon, QPalette
from PySide6.QtWidgets import QApplication

from .config import Settings
from .ui import effects, theme
from .ui.main_window import MainWindow


def _dark_palette() -> QPalette:
    """Kept for tools/: the theme's palette."""
    return theme.palette()


ICON_PATH = Path(__file__).resolve().parent / "assets" / "icon.ico"


def _set_app_user_model_id() -> None:
    """Own taskbar identity: without it, running from source groups the window under python.exe's icon."""
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("LiveLang.App")
    except Exception:  # not Windows / very old Windows: the window icon still works
        pass


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    _set_app_user_model_id()
    app = QApplication(sys.argv)
    app.setApplicationName("LiveLang")
    if ICON_PATH.exists():
        app.setWindowIcon(QIcon(str(ICON_PATH)))  # title bar, taskbar, Alt+Tab and every dialog
    theme.apply(app)  # neon theme: palette + global stylesheet (livelang/ui/theme.py)
    effects.install(app)  # animated tooltips
    win = MainWindow(Settings.load())
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
