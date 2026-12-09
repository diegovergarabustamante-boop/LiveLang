"""Small "?" badge that explains the option next to it when hovered (or clicked)."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QToolTip, QWidget

_STYLE = (
    "QLabel { color: #adadb8; background: #2f2f36; border: 1px solid #4a4a52; border-radius: 8px;"
    " font-size: 10px; font-weight: bold; }"
    "QLabel:hover { color: #ffffff; background: #9147ff; border-color: #b184ff; }"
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

    def set_help(self, text: str) -> None:
        self.setToolTip(text)

    def _show(self) -> None:
        QToolTip.showText(self.mapToGlobal(self.rect().bottomRight()), self.toolTip(), self)

    def enterEvent(self, e) -> None:
        self._show()  # no hover delay: the user is pointing at it to read it
        super().enterEvent(e)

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
