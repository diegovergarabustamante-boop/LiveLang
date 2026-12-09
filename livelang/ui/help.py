"""Small "?" badge that explains the option next to it when hovered (or clicked)."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QWidget

from . import effects, theme

_STYLE = (
    f"QLabel {{ color: {theme.TEXT_MUTED}; background: {theme.SURFACE_2}; border: 1px solid {theme.BORDER_HI};"
    " border-radius: 8px; font-size: 10px; font-weight: bold; }"
    f"QLabel:hover {{ color: {theme.BG}; background: {theme.CYAN}; border-color: {theme.CYAN}; }}"
)


class HelpIcon(QLabel):
    """A round "?" whose tooltip is the explanation. Shows it right away on hover, and on click."""

    def __init__(self, text: str, parent: QWidget | None = None):
        super().__init__("?", parent)
        self.setFixedSize(16, 16)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setStyleSheet(_STYLE)
        self.setCursor(Qt.CursorShape.WhatsThisCursor)
        self.set_help(text)
        effects.glow_on_hover(self, theme.CYAN, 12)

    def set_help(self, text: str) -> None:
        self.setToolTip(text)

    def _show(self) -> None:
        effects.NeonToolTip.instance().show_for(self, self.toolTip(), self.mapToGlobal(self.rect().bottomRight()))

    def enterEvent(self, e) -> None:
        self._show()  # no hover delay: the user is pointing at it to read it
        super().enterEvent(e)

    def leaveEvent(self, e) -> None:
        effects.NeonToolTip.instance().hide_for(self)
        super().leaveEvent(e)

    def mousePressEvent(self, e) -> None:
        self._show()
        super().mousePressEvent(e)


def with_help(widget: QWidget, text: str, stretch: bool = True) -> QWidget:
    """`widget` followed by a "?" icon. stretch=True keeps both packed to the left (labels, checkboxes);
    False lets the widget take the row's width (buttons)."""
    box = QWidget()
    row = QHBoxLayout(box)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(5)
    row.addWidget(widget, 0 if stretch else 1)
    icon = HelpIcon(text)
    row.addWidget(icon, 0, Qt.AlignmentFlag.AlignVCenter)
    if stretch:
        row.addStretch(1)
    box.help_icon = icon  # so callers can change the text later
    return box
