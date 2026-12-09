"""A titled section whose body folds away with a short height animation."""
from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, Qt
from PySide6.QtWidgets import QSizePolicy, QToolButton, QVBoxLayout, QWidget

from . import effects, theme

_QWIDGETSIZE_MAX = 16777215


class CollapsibleSection(QWidget):
    """Clickable centered header (with a ▾/▸ chevron) above a body that expands/collapses.

    Starts expanded unless `expanded=False`. `body_layout` is where callers add their widgets.
    `sub=True` makes it a child of another section: smaller left-aligned header and an indented body with a
    guide line on its left, so it reads as part of the parent instead of a separate top-level block.
    """

    def __init__(self, title: str, parent: QWidget | None = None, duration_ms: int = theme.NORMAL_MS, expanded: bool = True,
                 sub: bool = False):
        super().__init__(parent)
        self._title = title
        self._expanded = expanded

        self.header = QToolButton()
        self.header.setCheckable(True)
        self.header.setChecked(expanded)
        self.header.setCursor(Qt.CursorShape.PointingHandCursor)
        self.header.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        if sub:
            self.header.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
            self.header.setStyleSheet(
                f"QToolButton {{ color: {theme.TEXT_MUTED}; font-family: '{theme.HEADING_FONT}'; font-weight: 600;"
                " letter-spacing: 2px; font-size: 8pt; padding: 3px 10px; border: none; border-radius: 5px;"
                " background: transparent; }"
                f"QToolButton:hover {{ color: {theme.CYAN}; background: {theme.rgba(theme.CYAN, 22)}; }}"
            )
        else:
            self.header.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            self.header.setStyleSheet(
                f"QToolButton {{ color: {theme.CYAN}; font-family: '{theme.HEADING_FONT}'; font-weight: 600;"
                " font-size: 11pt; letter-spacing: 3px; padding: 4px; border: none; border-radius: 6px;"
                " background: transparent; }"
                f"QToolButton:hover {{ background: {theme.rgba(theme.CYAN, 22)}; }}"
            )
            effects.text_glow(self.header)
        self.header.toggled.connect(self.set_expanded)

        self.body = QWidget()
        self.body_layout = QVBoxLayout(self.body)
        if sub:
            self.body.setObjectName("subSectionBody")
            self.body.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
            self.body.setStyleSheet(
                f"#subSectionBody {{ border-left: 2px solid {theme.rgba(theme.CYAN, 70)}; margin-left: 5px; }}"
            )
            self.body_layout.setContentsMargins(14, 6, 2, 10)
            self.body_layout.setSpacing(8)
        else:
            self.body_layout.setContentsMargins(8, 4, 8, 8)
            self.body_layout.setSpacing(12)  # room between the sub-sections

        if not expanded:
            self.body.hide()
        self._anim = QPropertyAnimation(self.body, b"maximumHeight", self)
        self._anim.setDuration(duration_ms)
        self._anim.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self._anim.finished.connect(self._on_anim_finished)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        if sub:
            lay.addWidget(self.header, 0, Qt.AlignmentFlag.AlignHCenter)
        else:
            lay.addWidget(self.header)
        lay.addWidget(self.body)
        self._refresh_header()

    @property
    def expanded(self) -> bool:
        return self._expanded

    def set_expanded(self, expanded: bool) -> None:
        if expanded == self._expanded and not self._anim.state():
            return
        self._expanded = expanded
        if self.header.isChecked() != expanded:
            self.header.blockSignals(True)
            self.header.setChecked(expanded)
            self.header.blockSignals(False)
        self._refresh_header()
        full = self.body.sizeHint().height()
        self._anim.stop()
        self._anim.setStartValue(self.body.height() if self.body.isVisible() else 0)
        self._anim.setEndValue(full if expanded else 0)
        if expanded:
            self.body.show()
        self._anim.start()

    def _on_anim_finished(self) -> None:
        if self._expanded:
            self.body.setMaximumHeight(_QWIDGETSIZE_MAX)  # let the body grow if options are added later
        else:
            self.body.hide()

    def _refresh_header(self) -> None:
        self.header.setText(f"{'▾' if self._expanded else '▸'}  {self._title}")
        self.header.setToolTip("Click to collapse" if self._expanded else "Click to expand")
