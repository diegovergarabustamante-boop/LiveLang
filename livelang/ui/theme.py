"""LiveLang's visual design in one place: "neon gamer" colours, fonts, sizes and the global Qt stylesheet.

Every widget takes its look from here, so restyling the app means editing this file only.
Rules (also in CLAUDE.md → Design):
- Near-black blue backgrounds; cyan is the primary accent, magenta the secondary; lime = ok, amber = warning,
  red = error. Neon colours mark what is interactive or important, never large flat areas.
- Headings use Bahnschrift (Windows' DIN-style font) in capitals with letter spacing; body text uses Segoe UI.
- Motion is subtle and quick (120-200 ms): fades and glows, nothing that bounces or distracts from the game.
- Variants are chosen with the `variant` property (primary, mode, accent, ghost, danger) instead of
  per-widget stylesheets.
"""
from __future__ import annotations

import tempfile
from pathlib import Path

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPalette, QPen
from PySide6.QtWidgets import QWidget

# ------------------------------------------------------------------ tokens
BG = "#05060d"          # window background
SURFACE = "#0b0e1c"     # panels, chat
SURFACE_2 = "#121633"   # inputs, buttons
RAISED = "#1b2150"      # hover / selected
BORDER = "#232a5c"
BORDER_HI = "#3a4594"
TEXT = "#e6ebff"
TEXT_MUTED = "#8b93c7"
TEXT_DIM = "#525a8c"

CYAN = "#00e5ff"        # primary accent
CYAN_DEEP = "#007f99"
MAGENTA = "#ff2bd6"     # secondary accent
VIOLET = "#8f5bff"      # ties in with the app icon
LIME = "#39ff88"
AMBER = "#ffb020"
RED = "#ff3b6b"

LEVEL_COLORS = {"info": TEXT_MUTED, "warn": AMBER, "ok": LIME, "error": RED}

HEADING_FONT = "Bahnschrift"
BODY_FONT = "Segoe UI"

RADIUS = 7
FAST_MS = 130   # hovers, tooltips
NORMAL_MS = 200  # panels, chat messages


def rgba(hex_color: str, alpha: int) -> str:
    c = QColor(hex_color)
    return f"rgba({c.red()}, {c.green()}, {c.blue()}, {alpha})"


def qcolor(hex_color: str, alpha: int = 255) -> QColor:
    c = QColor(hex_color)
    c.setAlpha(alpha)
    return c


# ------------------------------------------------------------------ small images the stylesheet needs
def _icons_dir() -> Path:
    d = Path(tempfile.gettempdir()) / "livelang-theme-v1"
    d.mkdir(exist_ok=True)
    return d


def _draw_icons() -> dict[str, str]:
    """Arrow and check-mark images for combo boxes, spin boxes and check boxes (QSS needs files)."""
    out = _icons_dir()
    paths: dict[str, str] = {}

    def save(name: str, w: int, h: int, paint) -> None:
        img = QImage(w * 2, h * 2, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(Qt.GlobalColor.transparent)
        p = QPainter(img)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.scale(2, 2)
        paint(p)
        p.end()
        path = out / f"{name}.png"
        img.save(str(path))
        paths[name] = path.as_posix()

    def chevron(color: str, up: bool):
        def paint(p: QPainter) -> None:
            p.setPen(QPen(QColor(color), 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            path = QPainterPath()
            if up:
                path.moveTo(2, 6); path.lineTo(5, 3); path.lineTo(8, 6)
            else:
                path.moveTo(2, 3.5); path.lineTo(5, 6.5); path.lineTo(8, 3.5)
            p.drawPath(path)
        return paint

    def check(p: QPainter) -> None:
        p.setPen(QPen(QColor(BG), 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.drawPolyline([QPointF(3.5, 8), QPointF(6.5, 11), QPointF(12.5, 4.5)])

    save("down", 10, 10, chevron(TEXT_MUTED, False))
    save("down_hi", 10, 10, chevron(CYAN, False))
    save("up", 10, 10, chevron(TEXT_MUTED, True))
    save("up_hi", 10, 10, chevron(CYAN, True))
    save("check", 16, 16, check)
    return paths


# ------------------------------------------------------------------ palette + stylesheet
def palette() -> QPalette:
    p = QPalette()
    roles = {
        QPalette.ColorRole.Window: BG,
        QPalette.ColorRole.WindowText: TEXT,
        QPalette.ColorRole.Base: SURFACE,
        QPalette.ColorRole.AlternateBase: SURFACE_2,
        QPalette.ColorRole.Text: TEXT,
        QPalette.ColorRole.Button: SURFACE_2,
        QPalette.ColorRole.ButtonText: TEXT,
        QPalette.ColorRole.Highlight: CYAN_DEEP,
        QPalette.ColorRole.HighlightedText: "#ffffff",
        QPalette.ColorRole.ToolTipBase: SURFACE_2,
        QPalette.ColorRole.ToolTipText: TEXT,
        QPalette.ColorRole.PlaceholderText: TEXT_DIM,
        QPalette.ColorRole.Link: CYAN,
    }
    for role, color in roles.items():
        p.setColor(role, QColor(color))
    for role in (QPalette.ColorRole.ButtonText, QPalette.ColorRole.WindowText, QPalette.ColorRole.Text):
        p.setColor(QPalette.ColorGroup.Disabled, role, QColor(TEXT_DIM))
    return p


def stylesheet() -> str:
    i = _draw_icons()
    return f"""
* {{ font-family: "{BODY_FONT}"; }}
QWidget {{ color: {TEXT}; font-size: 9pt; }}
QMainWindow, QDialog {{ background: {BG}; }}
QLabel {{ background: transparent; }}
QLabel:disabled {{ color: {TEXT_DIM}; }}

/* ---------- buttons ---------- */
QPushButton, QToolButton {{
    background: {SURFACE_2}; color: {TEXT}; border: 1px solid {BORDER};
    border-radius: {RADIUS}px; padding: 5px 12px;
}}
QPushButton:hover, QToolButton:hover {{ background: {RAISED}; border-color: {CYAN}; }}
QPushButton:pressed, QToolButton:pressed {{ background: {rgba(CYAN, 60)}; }}
QPushButton:disabled, QToolButton:disabled {{ color: {TEXT_DIM}; border-color: {SURFACE_2}; background: {SURFACE}; }}
QPushButton:focus {{ outline: none; }}

QPushButton[variant="primary"] {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {MAGENTA}, stop:1 {VIOLET});
    color: #ffffff; border: 1px solid {rgba(MAGENTA, 200)}; font-family: "{HEADING_FONT}"; font-weight: 600;
    font-size: 10pt; letter-spacing: 1px; padding: 6px 22px;
}}
QPushButton[variant="primary"]:hover {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #ff5ae0, stop:1 #a77bff); border-color: #ffffff;
}}
QPushButton[variant="primary"]:checked {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #ff3b6b, stop:1 #ff2bd6); border-color: #ffd0e0;
}}
QPushButton[variant="primary"]:disabled {{ background: {SURFACE_2}; color: {TEXT_DIM}; border-color: {BORDER}; }}

QPushButton[variant="mode"] {{
    font-family: "{HEADING_FONT}"; font-weight: 600; letter-spacing: 1px; min-width: 78px; color: {TEXT_MUTED};
}}
QPushButton[variant="mode"]:checked {{
    background: {rgba(CYAN, 38)}; color: {CYAN}; border: 1px solid {CYAN};
}}

/* Story | Battle: one segmented control */
QFrame#segmented {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 10px; }}
QPushButton[variant="segment"] {{
    background: transparent; border: none; border-radius: 7px; padding: 5px 14px 5px 10px; min-width: 76px;
    color: {TEXT_MUTED}; font-family: "{HEADING_FONT}"; font-weight: 600; letter-spacing: 2px;
}}
QPushButton[variant="segment"]:hover {{ color: {CYAN}; background: {rgba(CYAN, 18)}; }}
QPushButton[variant="segment"]:checked {{
    color: {BG}; background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {CYAN}, stop:1 #4f9dff);
}}

/* Translate this moment: icon + label + keycap */
QPushButton[variant="snapshot"] {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {rgba(CYAN, 26)}, stop:1 {rgba(MAGENTA, 26)});
    border: 1px solid {CYAN_DEEP}; border-radius: 9px; padding: 0;
}}
QPushButton[variant="snapshot"]:hover {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {rgba(CYAN, 55)}, stop:1 {rgba(MAGENTA, 55)});
    border-color: {CYAN};
}}
QPushButton[variant="snapshot"]:pressed {{ background: {rgba(CYAN, 80)}; }}
QPushButton[variant="snapshot"]:disabled {{ background: {SURFACE}; border-color: {BORDER}; }}
QPushButton[variant="snapshot"] QLabel {{ color: {CYAN}; background: transparent; border: none; }}
QPushButton[variant="snapshot"] QLabel:disabled {{ color: {TEXT_DIM}; }}
QLabel#snapText {{ font-family: "{HEADING_FONT}"; font-weight: 600; letter-spacing: 1px; font-size: 9pt; }}
QPushButton[variant="snapshot"] QLabel#keycap {{
    color: {TEXT}; background: {SURFACE_2}; border: 1px solid {BORDER_HI}; border-bottom: 2px solid {BORDER_HI};
    border-radius: 4px; padding: 0 5px; font-family: "{HEADING_FONT}"; font-weight: 600; font-size: 8pt;
}}
QPushButton[variant="snapshot"] QLabel#keycap:disabled {{ color: {TEXT_DIM}; border-color: {BORDER}; }}

QPushButton[variant="accent"] {{ border: 1px solid {CYAN_DEEP}; color: {CYAN}; background: {rgba(CYAN, 18)}; }}
QPushButton[variant="accent"]:hover {{ border-color: {CYAN}; background: {rgba(CYAN, 45)}; color: #ffffff; }}

QPushButton[variant="ghost"], QToolButton[variant="ghost"] {{
    background: transparent; border: 1px solid {BORDER}; color: {TEXT_MUTED}; padding: 3px 10px;
}}
QPushButton[variant="ghost"]:hover, QToolButton[variant="ghost"]:hover {{ color: {CYAN}; border-color: {CYAN}; }}
QPushButton[updateAvailable="true"] {{ background: {rgba(LIME, 40)}; color: {LIME}; border-color: {LIME}; font-weight: bold; }}

QPushButton[variant="danger"] {{ border-color: {rgba(RED, 160)}; color: {RED}; background: {rgba(RED, 20)}; }}
QPushButton[variant="danger"]:hover {{ border-color: {RED}; background: {rgba(RED, 50)}; color: #ffffff; }}

/* ---------- inputs ---------- */
QComboBox, QSpinBox, QDoubleSpinBox, QLineEdit {{
    background: {SURFACE_2}; border: 1px solid {BORDER}; border-radius: {RADIUS}px;
    padding: 4px 8px; selection-background-color: {CYAN_DEEP};
}}
QComboBox:hover, QSpinBox:hover, QDoubleSpinBox:hover, QLineEdit:hover {{ border-color: {BORDER_HI}; }}
QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QLineEdit:focus, QComboBox:on {{ border-color: {CYAN}; }}
QComboBox:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled {{ color: {TEXT_DIM}; background: {SURFACE}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox::down-arrow {{ image: url({i["down"]}); width: 10px; height: 10px; }}
QComboBox::down-arrow:hover, QComboBox::down-arrow:on {{ image: url({i["down_hi"]}); }}
QComboBox QAbstractItemView {{
    background: {SURFACE}; border: 1px solid {CYAN_DEEP}; border-radius: 6px; padding: 4px; outline: none;
    selection-background-color: {RAISED}; selection-color: {CYAN};
}}
QComboBox QAbstractItemView::item {{ min-height: 24px; padding: 0 6px; border-radius: 4px; }}
QComboBox QAbstractItemView::item:selected, QComboBox QAbstractItemView::item:hover {{
    background: {RAISED}; color: {CYAN};
}}
QSpinBox::up-button, QDoubleSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::down-button {{
    border: none; width: 18px; background: transparent;
}}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{ image: url({i["up"]}); width: 10px; height: 10px; }}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{ image: url({i["down"]}); width: 10px; height: 10px; }}
QSpinBox::up-arrow:hover, QDoubleSpinBox::up-arrow:hover {{ image: url({i["up_hi"]}); }}
QSpinBox::down-arrow:hover, QDoubleSpinBox::down-arrow:hover {{ image: url({i["down_hi"]}); }}

QCheckBox {{ spacing: 8px; background: transparent; }}
QCheckBox:disabled {{ color: {TEXT_DIM}; }}
QCheckBox::indicator {{
    width: 16px; height: 16px; border-radius: 5px; border: 1px solid {BORDER_HI}; background: {SURFACE_2};
}}
QCheckBox::indicator:hover {{ border-color: {CYAN}; }}
QCheckBox::indicator:checked {{ background: {CYAN}; border-color: {CYAN}; image: url({i["check"]}); }}
QCheckBox::indicator:disabled {{ background: {SURFACE}; border-color: {BORDER}; }}

/* ---------- containers ---------- */
QScrollArea {{ background: transparent; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 8px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {BORDER_HI}; border-radius: 3px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: {CYAN}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QScrollBar:horizontal {{ background: transparent; height: 8px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {BORDER_HI}; border-radius: 3px; min-width: 30px; }}

QTabWidget::pane {{ border: 1px solid {BORDER}; border-radius: 10px; background: {BG}; top: -1px; }}
QTabBar {{ qproperty-drawBase: 0; }}
QTabBar::tab {{
    background: {SURFACE}; color: {TEXT_MUTED}; border: 1px solid {BORDER}; border-bottom: none;
    border-top-left-radius: 7px; border-top-right-radius: 7px; padding: 6px 14px; margin-right: 3px;
    font-family: "{HEADING_FONT}"; letter-spacing: 1px;
}}
QTabBar::tab:hover {{ color: {TEXT}; border-color: {BORDER_HI}; }}
QTabBar::tab:selected {{ background: {SURFACE_2}; color: {CYAN}; border-color: {CYAN_DEEP}; }}

QSplitter::handle {{ background: {BORDER}; margin: 6px 2px; border-radius: 1px; }}
QSplitter::handle:horizontal {{ width: 3px; }}
QSplitter::handle:hover {{ background: {CYAN}; }}

QStatusBar {{ background: {SURFACE}; border-top: 1px solid {BORDER}; color: {TEXT_MUTED}; }}
QStatusBar::item {{ border: none; }}
QStatusBar QLabel {{ color: {TEXT_MUTED}; padding: 0 6px; }}

QProgressBar {{
    background: {SURFACE_2}; border: 1px solid {BORDER}; border-radius: 5px; text-align: center;
    color: {TEXT}; height: 14px;
}}
QProgressBar::chunk {{
    border-radius: 4px; background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {CYAN}, stop:1 {MAGENTA});
}}

QToolTip {{ background: {SURFACE_2}; color: {TEXT}; border: 1px solid {CYAN_DEEP}; padding: 6px; }}
QMessageBox QLabel {{ color: {TEXT}; }}

/* ---------- LiveLang pieces (by objectName) ---------- */
QLabel#panelTitle {{
    font-family: "{HEADING_FONT}"; font-weight: 600; font-size: 11pt; letter-spacing: 3px; color: {CYAN};
}}
QLabel#groupTitle {{
    font-family: "{HEADING_FONT}"; font-weight: 600; letter-spacing: 1px; color: {MAGENTA}; padding-top: 4px;
}}
QWidget#card {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 10px; }}
QLabel#muted {{ color: {TEXT_MUTED}; font-size: 8pt; }}
"""


def apply(app) -> None:
    """Fusion style + palette + global stylesheet."""
    app.setStyle("Fusion")
    app.setPalette(palette())
    app.setStyleSheet(stylesheet())


def repolish(w: QWidget) -> None:
    """Re-apply the stylesheet after changing a property used in a selector (e.g. updateAvailable)."""
    w.style().unpolish(w)
    w.style().polish(w)
    w.update()
