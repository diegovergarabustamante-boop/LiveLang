"""Dialog to download / select / delete offline translation models."""
from __future__ import annotations

import threading

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .. import models
from ..config import Settings
from ..models import ModelSpec
from ..translate import TranslationError

_INTRO = (
    "Offline models translate on your PC: no internet, no rate limits (the free online services block "
    "heavy real-time use), and your screen text never leaves the computer. The trade-off is quality: "
    "they are usually more literal than Google. Download one and select it; LiveLang uses it as the "
    "automatic backup when an online service fails, or first if you tick the option below."
)


class _Signals(QObject):
    progress = Signal(str, float)
    finished = Signal(str, str)  # model id, error ("" = ok)


class _Card(QFrame):
    def __init__(self, spec: ModelSpec, dialog: "ModelsDialog"):
        super().__init__()
        self.spec, self.dialog = spec, dialog
        self.setStyleSheet("_Card { background: #1b1b1f; border: 1px solid #2c2c32; border-radius: 8px; }")
        lay = QVBoxLayout(self)
        title = QLabel(f"<b style='font-size:14px'>{spec.name}</b>")
        meta = QLabel(f"{spec.size_mb} MB · {spec.languages} · {spec.license}")
        meta.setStyleSheet("color: #8a8a8f; font-size: 11px;")
        meta.setWordWrap(True)
        summary = QLabel(spec.summary)
        summary.setWordWrap(True)
        pros = QLabel("".join(f"<div style='color:#7CFF4F'>＋ {p}</div>" for p in spec.pros))
        cons = QLabel("".join(f"<div style='color:#ff9d6b'>－ {c}</div>" for c in spec.cons))
        for w in (pros, cons):
            w.setWordWrap(True)
            w.setTextFormat(Qt.TextFormat.RichText)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.hide()
        self.status = QLabel("")
        self.status.setStyleSheet("color: #8a8a8f; font-size: 11px;")
        self.action = QPushButton()
        self.action.clicked.connect(self._on_action)
        self.delete_btn = QPushButton("Delete")
        self.delete_btn.clicked.connect(self._on_delete)
        row = QHBoxLayout()
        row.addWidget(self.status, 1)
        row.addWidget(self.delete_btn)
        row.addWidget(self.action)
        for w in (title, meta, summary, pros, cons, self.bar):
            lay.addWidget(w)
        lay.addLayout(row)
        self.refresh()

    def refresh(self) -> None:
        installed = models.is_installed(self.spec)
        downloading = self.spec.id in self.dialog.downloads
        selected = self.dialog.settings.offline_model == self.spec.id
        self.bar.setVisible(downloading)
        self.delete_btn.setVisible(installed and not downloading)
        if downloading:
            self.action.setText("Cancel")
            self.status.setText("Downloading…")
        elif installed:
            self.action.setText("✓ In use" if selected else "Use this model")
            self.action.setEnabled(not selected)
            self.status.setText("Installed" + (" — selected" if selected else ""))
        else:
            self.action.setText(f"Download ({self.spec.size_mb} MB)")
            self.action.setEnabled(True)
            self.status.setText("")

    def _on_action(self) -> None:
        if self.spec.id in self.dialog.downloads:
            self.dialog.downloads[self.spec.id].set()  # cancel
        elif models.is_installed(self.spec):
            self.dialog.settings.offline_model = self.spec.id
            self.dialog.settings.save()
            self.dialog.refresh_all()
        else:
            self.dialog.start_download(self.spec)

    def _on_delete(self) -> None:
        models.delete(self.spec)
        if self.dialog.settings.offline_model == self.spec.id:
            self.dialog.settings.offline_model = ""
            self.dialog.settings.save()
        self.dialog.refresh_all()


class ModelsDialog(QDialog):
    def __init__(self, settings: Settings, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Translation models")
        self.resize(620, 680)
        self.settings = settings
        self.downloads: dict[str, threading.Event] = {}
        self._sig = _Signals()
        self._sig.progress.connect(self._on_progress)
        self._sig.finished.connect(self._on_finished)

        outer = QVBoxLayout(self)
        intro = QLabel(_INTRO)
        intro.setWordWrap(True)
        outer.addWidget(intro)
        self.prefer = QCheckBox("Prefer the offline model over online services (faster and unlimited, lower quality)")
        self.prefer.setChecked(settings.prefer_offline)
        self.prefer.toggled.connect(self._on_prefer)
        outer.addWidget(self.prefer)

        inner = QWidget()
        col = QVBoxLayout(inner)
        self.cards = [_Card(spec, self) for spec in models.CATALOG]
        for c in self.cards:
            col.addWidget(c)
        col.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(inner)
        outer.addWidget(scroll, 1)
        self.message = QLabel("")
        self.message.setWordWrap(True)
        outer.addWidget(self.message)

    def refresh_all(self) -> None:
        for c in self.cards:
            c.refresh()

    def _on_prefer(self, on: bool) -> None:
        self.settings.prefer_offline = on
        self.settings.save()

    def start_download(self, spec: ModelSpec) -> None:
        cancel = threading.Event()
        self.downloads[spec.id] = cancel
        self.message.setText("")

        def run() -> None:
            err = ""
            try:
                models.download(spec, lambda f: self._sig.progress.emit(spec.id, f), cancel)
            except TranslationError as ex:
                err = str(ex)
            self._sig.finished.emit(spec.id, err)

        threading.Thread(target=run, daemon=True, name=f"download-{spec.id}").start()
        self.refresh_all()

    def _on_progress(self, model_id: str, fraction: float) -> None:
        for c in self.cards:
            if c.spec.id == model_id:
                c.bar.setValue(int(fraction * 1000))
                c.status.setText(f"Downloading… {fraction * 100:.0f}%")

    def _on_finished(self, model_id: str, error: str) -> None:
        self.downloads.pop(model_id, None)
        if error:
            self.message.setText(f"<span style='color:#ff6b6b'>{error}</span>")
        elif not self.settings.offline_model:  # first model installed: select it automatically
            self.settings.offline_model = model_id
            self.settings.save()
        self.refresh_all()

    def reject(self) -> None:
        for ev in self.downloads.values():
            ev.set()
        super().reject()
