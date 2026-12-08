"""Entry point: python -m livelang"""
from __future__ import annotations

import logging
import sys

from PySide6.QtGui import QColor, QPalette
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


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    app = QApplication(sys.argv)
    app.setApplicationName("LiveLang")
    app.setStyle("Fusion")
    app.setPalette(_dark_palette())
    win = MainWindow(Settings.load())
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
