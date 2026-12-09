"""Twitch-style chat panel: one message per detected text, tagged with its box number."""
from __future__ import annotations

import html
import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QScrollArea, QSizePolicy, QVBoxLayout, QWidget

from . import effects, theme

MAX_MESSAGES = 400


class _Message(QFrame):
    def __init__(self, num: int, color: str, original: str, pinned: bool, show_original: bool = True):
        super().__init__()
        self.setObjectName("msg")
        tint = theme.MAGENTA if pinned else color  # snapshots get a magenta wash, like the SNAPSHOT tag
        self.setStyleSheet(
            f"#msg {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {theme.rgba(tint, 34)},"
            f" stop:0.35 {theme.SURFACE_2}, stop:1 {theme.SURFACE_2});"
            f" border: 1px solid {theme.BORDER}; border-left: 3px solid {color}; border-radius: 8px; }}"
        )
        row = QHBoxLayout(self)
        row.setContentsMargins(10, 7, 10, 7)
        row.setSpacing(10)

        badge = QLabel(str(num))
        badge.setFixedSize(22, 22)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badge.setStyleSheet(
            f"background: {color}; color: {theme.BG}; border-radius: 11px; font-weight: bold;"
            f" font-family: '{theme.HEADING_FONT}'; font-size: 10pt; border: none;"
        )
        row.addWidget(badge, 0, Qt.AlignmentFlag.AlignTop)

        col = QVBoxLayout()
        col.setSpacing(2)
        self.translation = QLabel("…")
        self.translation.setWordWrap(True)
        self.translation.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.translation.setStyleSheet(f"color: {theme.TEXT}; font-size: 10.5pt; background: transparent; border: none;")
        self.original = QLabel(original)
        self.original.setWordWrap(True)
        self.original.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.original.setStyleSheet(f"color: {theme.TEXT_MUTED}; font-size: 8.5pt; background: transparent; border: none;")
        col.addWidget(self.translation)
        col.addWidget(self.original)
        row.addLayout(col, 1)
        self.set_show_original(show_original)

    def set_show_original(self, show: bool) -> None:
        """Hidden, the original text is still one hover away (tooltip on the translation)."""
        self.original.setVisible(show)
        self.translation.setToolTip("" if show else self.original.text())

    def set_translation(self, text: str, error: bool) -> None:
        self.translation.setText(text)
        if error:
            self.translation.setStyleSheet(
                f"color: {theme.RED}; font-size: 9pt; font-style: italic; background: transparent; border: none;"
            )


class NoticeBoard(QWidget):
    """Short-lived status notes pinned above the chat (startup progress, GPU fallbacks...).

    Each note removes itself after `timeout_s`; the board hides when it is empty so it takes no space.
    """

    COLORS = theme.LEVEL_COLORS

    def __init__(self, parent=None):
        super().__init__(parent)
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(6, 4, 6, 0)
        self._layout.setSpacing(2)
        self.hide()

    def add(self, text: str, level: str = "info", timeout_s: float = 60) -> None:
        lbl = QLabel(text)
        lbl.setWordWrap(True)
        c = self.COLORS.get(level, self.COLORS["info"])
        lbl.setStyleSheet(
            f"color: {c}; font-size: 8.5pt; padding: 5px 8px; background: {theme.rgba(c, 18)};"
            f" border: 1px solid {theme.rgba(c, 60)}; border-radius: 6px;"
        )
        self._layout.addWidget(lbl)
        effects.fade_in(lbl)
        self.show()
        timer = QTimer(lbl)  # parented to the label: deleting the label cancels the timer
        timer.setSingleShot(True)
        timer.timeout.connect(lambda: self._remove(lbl))
        timer.start(int(timeout_s * 1000))

    def _remove(self, lbl: QLabel) -> None:
        self._layout.removeWidget(lbl)
        lbl.deleteLater()
        if self._layout.count() == 0:
            self.hide()

    def clear(self) -> None:
        while self._layout.count():
            w = self._layout.takeAt(0).widget()
            if w is not None:
                w.deleteLater()
        self.hide()


class ChatPanel(QScrollArea):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setObjectName("chat")
        self.setStyleSheet(f"#chat {{ background: {theme.SURFACE}; border: 1px solid {theme.BORDER}; border-radius: 10px; }}")
        inner = QWidget()
        inner.setObjectName("chatInner")
        inner.setStyleSheet(f"#chatInner {{ background: {theme.SURFACE}; border-radius: 10px; }}")
        self._layout = QVBoxLayout(inner)
        self._layout.setContentsMargins(8, 8, 8, 8)
        self._layout.setSpacing(6)
        self._layout.addStretch(1)
        self.setWidget(inner)
        self._messages: dict[int, _Message] = {}
        self.show_original = True
        self._widgets: list[QWidget] = []
        self.verticalScrollBar().rangeChanged.connect(self._on_range_changed)
        self._stick_to_bottom = True
        self.verticalScrollBar().valueChanged.connect(self._on_scrolled)

    def _on_scrolled(self, value: int) -> None:
        bar = self.verticalScrollBar()
        self._stick_to_bottom = value >= bar.maximum() - 30

    def _on_range_changed(self, _min: int, maximum: int) -> None:
        if self._stick_to_bottom:
            self.verticalScrollBar().setValue(maximum)

    def _append(self, w: QWidget) -> None:
        w.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        self._layout.addWidget(w)
        self._widgets.append(w)
        while len(self._widgets) > MAX_MESSAGES:
            old = self._widgets.pop(0)
            self._messages = {k: v for k, v in self._messages.items() if v is not old}
            old.deleteLater()
        if self._stick_to_bottom:
            QTimer.singleShot(0, lambda: self.verticalScrollBar().setValue(self.verticalScrollBar().maximum()))

    def add_message(self, msg_id: int, num: int, color: str, original: str, pinned: bool = False) -> None:
        m = _Message(num, color, original, pinned, self.show_original)
        self._messages[msg_id] = m
        self._append(m)
        effects.fade_in(m)

    def set_show_original(self, show: bool) -> None:
        """Show/hide the original (source) text under every translation, existing messages included."""
        self.show_original = show
        for m in self._messages.values():
            m.set_show_original(show)

    def set_translation(self, msg_id: int, text: str, error: bool = False) -> None:
        m = self._messages.get(msg_id)
        if m is not None:
            m.set_translation(text, error)

    def add_separator(self, text: str) -> None:
        lbl = QLabel(
            f"{html.escape(text).upper()}  <span style='color:{theme.TEXT_DIM}'>{time.strftime('%H:%M:%S')}</span>"
        )
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl.setStyleSheet(
            f"color: {theme.CYAN}; font-family: '{theme.HEADING_FONT}'; font-size: 9pt; font-weight: 600;"
            f" letter-spacing: 1px; padding: 5px; margin-top: 6px; background: {theme.rgba(theme.CYAN, 14)};"
            f" border-top: 1px solid {theme.rgba(theme.CYAN, 90)}; border-bottom: 1px solid {theme.rgba(theme.CYAN, 90)};"
        )
        self._append(lbl)

    def add_batch_marker(self, batch: int) -> None:
        """Thin numbered divider before the first message of a frame, so groups 1…n are easy to tell apart."""
        lbl = QLabel(
            f"<span style='color:{theme.MAGENTA}'>◆</span>  BATCH {batch}  "
            f"<span style='color:{theme.TEXT_DIM}'>{time.strftime('%H:%M:%S')}</span>"
        )
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl.setStyleSheet(
            f"color: {theme.TEXT_MUTED}; font-family: '{theme.HEADING_FONT}'; font-size: 8pt; letter-spacing: 1px;"
            " padding: 6px 0 0 0;"
        )
        self._append(lbl)

    def add_system(self, text: str, level: str = "info") -> None:
        color = theme.LEVEL_COLORS.get(level, theme.TEXT_MUTED)
        lbl = QLabel(text)
        lbl.setWordWrap(True)
        lbl.setStyleSheet(
            f"color: {color}; font-size: 8.5pt; padding: 5px 8px; background: {theme.rgba(color, 14)};"
            f" border-left: 2px solid {color}; border-radius: 4px;"
        )
        self._append(lbl)
        effects.fade_in(lbl)

    def clear(self) -> None:
        for w in self._widgets:
            w.deleteLater()
        self._widgets.clear()
        self._messages.clear()
