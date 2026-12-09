"""Twitch-style chat panel: one message per detected text, tagged with its box number."""
from __future__ import annotations

import html
import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QScrollArea, QSizePolicy, QVBoxLayout, QWidget

MAX_MESSAGES = 400


class _Message(QFrame):
    def __init__(self, num: int, color: str, original: str, pinned: bool, show_original: bool = True):
        super().__init__()
        self.setObjectName("msg")
        bg = "#1f1f2b" if pinned else "#18181b"
        self.setStyleSheet(f"#msg {{ background: {bg}; border-left: 3px solid {color}; border-radius: 4px; }}")
        row = QHBoxLayout(self)
        row.setContentsMargins(8, 6, 8, 6)
        row.setSpacing(8)

        badge = QLabel(str(num))
        badge.setFixedSize(22, 22)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badge.setStyleSheet(f"background: {color}; color: #000; border-radius: 11px; font-weight: bold;")
        row.addWidget(badge, 0, Qt.AlignmentFlag.AlignTop)

        col = QVBoxLayout()
        col.setSpacing(2)
        self.translation = QLabel("…")
        self.translation.setWordWrap(True)
        self.translation.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.translation.setStyleSheet(f"color: {color}; font-size: 14px;")
        self.original = QLabel(original)
        self.original.setWordWrap(True)
        self.original.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.original.setStyleSheet("color: #8a8a8f; font-size: 11px;")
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
            self.translation.setStyleSheet("color: #ff6b6b; font-size: 12px; font-style: italic;")


class NoticeBoard(QWidget):
    """Short-lived status notes pinned above the chat (startup progress, GPU fallbacks...).

    Each note removes itself after `timeout_s`; the board hides when it is empty so it takes no space.
    """

    COLORS = {"info": "#adadb8", "warn": "#ffb86b", "ok": "#7CFF4F"}

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet("background: #0e0e10;")
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(6, 4, 6, 0)
        self._layout.setSpacing(2)
        self.hide()

    def add(self, text: str, level: str = "info", timeout_s: float = 60) -> None:
        lbl = QLabel(text)
        lbl.setWordWrap(True)
        lbl.setStyleSheet(
            f"color: {self.COLORS.get(level, self.COLORS['info'])}; font-size: 11px; font-style: italic; padding: 2px 4px;"
        )
        self._layout.addWidget(lbl)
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
        self.setStyleSheet("QScrollArea { background: #0e0e10; border: none; }")
        inner = QWidget()
        inner.setStyleSheet("background: #0e0e10;")
        self._layout = QVBoxLayout(inner)
        self._layout.setContentsMargins(6, 6, 6, 6)
        self._layout.setSpacing(4)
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
        lbl = QLabel(f"── {html.escape(text)} ──  <span style='color:#5a5a60'>{time.strftime('%H:%M:%S')}</span>")
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl.setStyleSheet("color: #bf94ff; font-size: 11px; font-weight: bold; padding: 6px 0 2px 0;")
        self._append(lbl)

    def add_batch_marker(self, batch: int) -> None:
        """Thin numbered divider before the first message of a frame, so groups 1…n are easy to tell apart."""
        lbl = QLabel(f"── Batch {batch} ──  <span style='color:#45454b'>{time.strftime('%H:%M:%S')}</span>")
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl.setStyleSheet("color: #6c6c73; font-size: 10px; padding: 6px 0 0 0;")
        self._append(lbl)

    def add_system(self, text: str, level: str = "info") -> None:
        color = {"info": "#adadb8", "warn": "#ffb86b", "ok": "#7CFF4F"}.get(level, "#adadb8")
        lbl = QLabel(text)
        lbl.setWordWrap(True)
        lbl.setStyleSheet(f"color: {color}; font-size: 11px; font-style: italic; padding: 2px 4px;")
        self._append(lbl)

    def clear(self) -> None:
        for w in self._widgets:
            w.deleteLater()
        self._widgets.clear()
        self._messages.clear()
