"""Entry point: python -m livelang"""
from __future__ import annotations

import logging
import sys
from pathlib import Path

from PySide6.QtGui import QColor, QIcon, QPalette
from PySide6.QtWidgets import QApplication

from .config import Settings
from .ui.main_window import MainWindow


def _dark_palette() -> QPalette:
    p = QPalette()
    roles = {
        QPalette.ColorRole.Window: "#18181b",
        QPalette.ColorRole.WindowText: "#efeff1",
        QPalette.ColorRole.Base: "#0e0e10",
        QPalette.ColorRole.AlternateBase: "#1f1f23",
        QPalette.ColorRole.Text: "#efeff1",
        QPalette.ColorRole.Button: "#26262c",
        QPalette.ColorRole.ButtonText: "#efeff1",
        QPalette.ColorRole.Highlight: "#9147ff",
        QPalette.ColorRole.HighlightedText: "#ffffff",
        QPalette.ColorRole.ToolTipBase: "#26262c",
        QPalette.ColorRole.ToolTipText: "#efeff1",
    }
    for role, color in roles.items():
        p.setColor(role, QColor(color))
    p.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, QColor("#6a6a70"))
    p.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText, QColor("#6a6a70"))
    return p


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
    app.setStyle("Fusion")
    app.setPalette(_dark_palette())
    win = MainWindow(Settings.load())
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
