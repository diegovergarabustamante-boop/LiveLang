"""Dialog to download / select / delete offline translation models."""
from __future__ import annotations

import threading

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .. import cuda, models
from ..config import Settings
from ..models import ModelSpec
from ..translate import LANGUAGES, TranslationError
from . import theme
from .help import with_help

_INTRO = (
    "Offline models translate on your PC: no internet, no rate limits (the free online services block "
    "heavy real-time use), and your screen text never leaves the computer. The trade-off is quality: "
    "they are usually more literal than Google. Download one and select it; LiveLang uses it as the "
    "automatic backup when an online service fails, or first if you tick the option below."
)

# Pages of the dialog, in order: (page id from ModelSpec.page, tab title, one-line description).
_PAGES = (
    ("ja", "Japanese", "Models made for Japanese text."),
    ("ko", "Korean", "Models made for Korean text."),
    ("zh", "Chinese", "Models made for Chinese text (simplified and traditional)."),
    ("multi", "Multilingual", "One model for many languages: translate directly between any of the app's "
     "languages, e.g. Japanese → Spanish or Korean → Spanish, without going through English."),
    ("custom", "Custom", "Any other model you want to try: add a CTranslate2 model from Hugging Face, or one "
     "you converted yourself in a folder on this PC. LiveLang checks it with a test line once it is ready."),
)


class _Signals(QObject):
    progress = Signal(str, float)
    finished = Signal(str, str)  # model id, error ("" = ok)
    tuned = Signal(str, str, object)  # model id, best device, {device: ms/line}
    cuda_line = Signal(str)
    cuda_done = Signal(str)  # error ("" = ok)
    tested = Signal(str, str, str)  # model name, test input, output or error
    inspected = Signal(object, str)  # Inspection | None, error


class _Card(QFrame):
    def __init__(self, spec: ModelSpec, dialog: "ModelsDialog"):
        super().__init__()
        self.spec, self.dialog = spec, dialog
        self.setObjectName("modelCard")
        self.setStyleSheet(
            f"#modelCard {{ background: {theme.SURFACE}; border: 1px solid {theme.BORDER}; border-radius: 10px; }}"
            f"#modelCard:hover {{ border-color: {theme.BORDER_HI}; }}"
        )
        lay = QVBoxLayout(self)
        title = QLabel(spec.name)
        title.setStyleSheet(
            f"color: {theme.CYAN}; font-family: '{theme.HEADING_FONT}'; font-size: 12pt; font-weight: 600;"
            " letter-spacing: 1px;"
        )
        head = QHBoxLayout()
        head.addWidget(title, 1)
        if spec.recommended:
            badge = QLabel("RECOMMENDED")
            badge.setStyleSheet(
                f"color: {theme.MAGENTA}; border: 1px solid {theme.rgba(theme.MAGENTA, 140)}; border-radius: 5px;"
                f" padding: 1px 6px; font-family: '{theme.HEADING_FONT}'; font-size: 7.5pt; letter-spacing: 1px;"
            )
            head.addWidget(badge, 0, Qt.AlignmentFlag.AlignTop)
        size = f"{spec.size_mb / 1000:.1f} GB" if spec.size_mb >= 1000 else f"{spec.size_mb} MB"
        ram = f" · needs ~{spec.min_ram_gb} GB free RAM" if spec.min_ram_gb else ""
        meta = QLabel(f"{size}{ram} · {spec.languages} · {spec.license}")
        meta.setStyleSheet(f"color: {theme.TEXT_MUTED}; font-size: 8.5pt;")
        meta.setWordWrap(True)
        summary = QLabel(spec.summary)
        summary.setWordWrap(True)
        pros = QLabel("".join(f"<div style='color:{theme.LIME}'>＋ {p}</div>" for p in spec.pros))
        cons = QLabel("".join(f"<div style='color:{theme.AMBER}'>－ {c}</div>" for c in spec.cons))
        for w in (pros, cons):
            w.setWordWrap(True)
            w.setTextFormat(Qt.TextFormat.RichText)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.hide()
        self.status = QLabel("")
        self.status.setStyleSheet(f"color: {theme.TEXT_MUTED}; font-size: 8.5pt;")
        self.action = QPushButton()
        self.action.setProperty("variant", "accent")
        self.action.clicked.connect(self._on_action)
        self.delete_btn = QPushButton("Remove" if spec.custom else "Delete")
        self.delete_btn.setProperty("variant", "danger")
        self.delete_btn.clicked.connect(self._on_delete)
        row = QHBoxLayout()
        row.addWidget(self.status, 1)
        row.addWidget(self.delete_btn)
        row.addWidget(self.action)
        lay.addLayout(head)
        for w in (meta, summary, pros, cons, self.bar):
            lay.addWidget(w)
        lay.addLayout(row)
        self.refresh()

    def refresh(self) -> None:
        installed = models.is_installed(self.spec)
        downloading = self.spec.id in self.dialog.downloads
        selected = self.dialog.settings.offline_model == self.spec.id
        self.bar.setVisible(downloading)
        self.delete_btn.setVisible((installed or self.spec.custom) and not downloading)
        if downloading:
            self.action.setText("Cancel")
            self.status.setText("Downloading…")
        elif installed:
            self.action.setText("✓ In use" if selected else "Use this model")
            self.action.setEnabled(not selected)
            text = "Installed" + (" — selected" if selected else "")
            dev = self.dialog.settings.offline_device.get(self.spec.id)
            t = self.dialog.settings.offline_timings.get(self.spec.id)
            if self.spec.id in self.dialog.tuning:
                text += " · measuring CPU vs GPU speed…"
            elif dev == "cuda" and not self.dialog.settings.use_cuda:
                text += " · runs on CPU (GPU turned off in Options)"
            elif dev and t:
                text += f" · runs on {'GPU' if dev == 'cuda' else 'CPU'}: " + ", ".join(
                    f"{'GPU' if d == 'cuda' else 'CPU'} {ms:.0f} ms/line" for d, ms in t.items()
                )
            self.status.setText(text)
        elif self.spec.local_path:  # the user's folder was moved or deleted: nothing to download
            self.action.setText("Folder missing")
            self.action.setEnabled(False)
            self.status.setText(f"Not found: {self.spec.local_path}")
        else:
            self.action.setText(f"Download ({self.spec.size_mb / 1000:.1f} GB)" if self.spec.size_mb >= 1000 else f"Download ({self.spec.size_mb} MB)")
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
        if self.spec.custom:
            models.remove_custom(self.spec)  # files too, unless it lives in the user's own folder
        else:
            models.delete(self.spec)
        if self.dialog.settings.offline_model == self.spec.id:
            self.dialog.settings.offline_model = ""
            self.dialog.settings.save()
        if self.spec.custom:
            self.dialog.rebuild_custom_page()
        self.dialog.refresh_all()


class ModelsDialog(QDialog):
    def __init__(self, settings: Settings, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Translation models")
        self.resize(640, 740)
        self.settings = settings
        self.downloads: dict[str, threading.Event] = {}
        self.tuning: set[str] = set()
        self._cuda_cancel: threading.Event | None = None
        self._sig = _Signals()
        self._sig.progress.connect(self._on_progress)
        self._sig.finished.connect(self._on_finished)
        self._sig.tuned.connect(self._on_tuned)
        self._sig.cuda_line.connect(lambda l: self.gpu_detail.setText(l[:110]))
        self._sig.cuda_done.connect(self._on_cuda_done)
        self._sig.tested.connect(self._on_tested)

        outer = QVBoxLayout(self)
        intro = QLabel(_INTRO)
        intro.setWordWrap(True)
        outer.addWidget(intro)
        self.gpu_box = QFrame()
        self.gpu_box.setObjectName("gpuBox")
        self.gpu_box.setStyleSheet(
            f"#gpuBox {{ background: {theme.SURFACE}; border: 1px solid {theme.rgba(theme.LIME, 90)};"
            " border-radius: 10px; }"
        )
        gl = QHBoxLayout(self.gpu_box)
        col_t = QVBoxLayout()
        self.gpu_title = QLabel()
        self.gpu_title.setWordWrap(True)
        self.gpu_detail = QLabel()
        self.gpu_detail.setStyleSheet(f"color: {theme.TEXT_MUTED}; font-size: 8.5pt;")
        self.gpu_detail.setWordWrap(True)
        col_t.addWidget(self.gpu_title)
        col_t.addWidget(self.gpu_detail)
        gl.addLayout(col_t, 1)
        self.gpu_btn = QPushButton()
        self.gpu_btn.clicked.connect(self._on_gpu_button)
        gl.addWidget(self.gpu_btn)
        outer.addWidget(self.gpu_box)

        self.tabs = QTabWidget()
        self.cards: list[_Card] = []
        self._page_index: dict[str, int] = {}
        for page, title, about in _PAGES:
            specs = [s for s in models.all_specs() if s.page == page]
            if not specs and page != "custom":
                continue
            inner = QWidget()
            col = QVBoxLayout(inner)
            note = QLabel(about)
            note.setWordWrap(True)
            note.setStyleSheet(f"color: {theme.TEXT_MUTED};")
            col.addWidget(note)
            if page == "custom":
                add = QPushButton("＋ Add a model…")
                add.setProperty("variant", "primary")
                add.clicked.connect(self._on_add_custom)
                col.addWidget(add, 0, Qt.AlignmentFlag.AlignLeft)
                self._custom_col = col
                self._custom_empty = QLabel("No custom models yet.")
                self._custom_empty.setStyleSheet(f"color: {theme.TEXT_DIM}; padding: 12px;")
                col.addWidget(self._custom_empty)
            for spec in specs:
                card = _Card(spec, self)
                self.cards.append(card)
                col.addWidget(card)
            col.addStretch(1)
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setWidget(inner)
            self._page_index[page] = self.tabs.addTab(scroll, title)
        src = settings.source_lang
        start = "zh" if src.startswith("zh") else src
        self.tabs.setCurrentIndex(self._page_index.get(start, self._page_index.get("multi", 0)))
        outer.addWidget(self.tabs, 1)
        self.message = QLabel("")
        self.message.setWordWrap(True)
        outer.addWidget(self.message)
        self._cuda = cuda.status()
        self._refresh_gpu_box()
        self.refresh_all()
        for c in self.cards:  # models installed earlier but never measured
            if models.is_installed(c.spec) and c.spec.id not in self.settings.offline_device:
                self.start_tune(c.spec)

    def refresh_all(self) -> None:
        for c in self.cards:
            c.refresh()
        self._custom_empty.setVisible(not any(c.spec.custom for c in self.cards))
        for page, title, _about in _PAGES:  # tab title shows what is installed / in use on each page
            if page not in self._page_index:
                continue
            specs = [c.spec for c in self.cards if c.spec.page == page]
            n = sum(models.is_installed(s) for s in specs)
            in_use = any(s.id == self.settings.offline_model for s in specs)
            self.tabs.setTabText(
                self._page_index[page], ("● " if in_use else "") + title + (f" ({n} installed)" if n else "")
            )

    # ------------------------------------------------------------ custom models

    def rebuild_custom_page(self) -> None:
        """Re-create the cards of the Custom page after a model was added or removed."""
        for c in [c for c in self.cards if c.spec.custom]:
            self.cards.remove(c)
            c.setParent(None)
            c.deleteLater()
        stretch_at = self._custom_col.count() - 1  # cards go before the final stretch
        for i, spec in enumerate(models.custom_specs()):
            card = _Card(spec, self)
            self.cards.append(card)
            self._custom_col.insertWidget(stretch_at + i, card)
        self.refresh_all()

    def _on_add_custom(self) -> None:
        dlg = AddModelDialog(self.settings, self)
        if dlg.exec() != QDialog.DialogCode.Accepted or dlg.spec is None:
            return
        spec = dlg.spec
        self.rebuild_custom_page()
        self.tabs.setCurrentIndex(self._page_index["custom"])
        if spec.local_path:
            self.start_test(spec)  # already on disk: check it right away
        else:
            self.start_download(spec)

    def start_test(self, spec: ModelSpec) -> None:
        self.message.setText(f"Testing {spec.name}…")
        src, dst = self.settings.source_lang, self.settings.target_lang

        def run() -> None:
            try:
                line, out = models.test_model(spec, src, dst)
            except Exception as ex:
                line, out = "", str(ex)
            self._sig.tested.emit(spec.name, line, out)

        threading.Thread(target=run, daemon=True, name=f"test-{spec.id}").start()

    def _on_tested(self, name: str, line: str, out: str) -> None:
        if line:
            self.message.setText(
                f"<span style='color:{theme.LIME}'>✓ {name} works.</span> Test: {line} → <b>{out}</b>"
            )
        else:
            self.message.setText(
                f"<span style='color:{theme.RED}'>✗ {name} doesn't work: {out}</span> "
                "Check the model type (Remove it and add it again with another type)."
            )

    # ------------------------------------------------------------ GPU (CUDA)

    def _refresh_gpu_box(self) -> None:
        st = self._cuda
        self.gpu_title.setText(f"<b>GPU acceleration:</b> {st.message}")
        self.gpu_detail.setText(
            "Offline models can run much faster on an NVIDIA GPU (several times on most models). "
            "LiveLang measures CPU vs GPU for each model and uses whichever is faster."
            if st.state in ("needs_libs", "ready")
            else ""
        )
        if not self.settings.use_cuda:
            self.gpu_detail.setText("GPU use is turned off in Options, so offline models run on the CPU.")
        installing = self._cuda_cancel is not None
        self.gpu_btn.setVisible(st.can_install or installing)
        self.gpu_btn.setText("Cancel" if installing else f"Install CUDA libraries (~{cuda.DOWNLOAD_MB} MB)")

    def _on_gpu_button(self) -> None:
        if self._cuda_cancel is not None:
            self._cuda_cancel.set()
            return
        cancel = self._cuda_cancel = threading.Event()
        self.gpu_title.setText("<b>GPU acceleration:</b> downloading NVIDIA CUDA libraries…")
        self._refresh_gpu_box()

        def run() -> None:
            err = ""
            try:
                cuda.install(self._sig.cuda_line.emit, cancel)
            except RuntimeError as ex:
                err = str(ex)
            self._sig.cuda_done.emit(err)

        threading.Thread(target=run, daemon=True, name="cuda-install").start()

    def _on_cuda_done(self, error: str) -> None:
        self._cuda_cancel = None
        self._cuda = cuda.status()
        self._refresh_gpu_box()
        if error:
            self.message.setText(f"<span style='color:{theme.RED}'>{error}</span>")
        elif self._cuda.ready:
            for c in self.cards:  # re-measure every installed model now that the GPU is usable
                if models.is_installed(c.spec):
                    self.start_tune(c.spec)

    def start_tune(self, spec: ModelSpec) -> None:
        if spec.id in self.tuning or not self.settings.use_cuda:
            return  # with the GPU turned off in Options, don't load it behind the user's back
        self.tuning.add(spec.id)

        def run() -> None:
            try:
                best, timings = models.tune_device(spec)
            except Exception:
                best, timings = "cpu", {}
            self._sig.tuned.emit(spec.id, best, timings)

        threading.Thread(target=run, daemon=True, name=f"tune-{spec.id}").start()
        self.refresh_all()

    def _on_tuned(self, model_id: str, device: str, timings: dict) -> None:
        self.tuning.discard(model_id)
        self.settings.offline_device[model_id] = device
        self.settings.offline_timings[model_id] = timings
        self.settings.save()
        self.refresh_all()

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
            self.message.setText(f"<span style='color:{theme.RED}'>{error}</span>")
        else:
            if not self.settings.offline_model:  # first model installed: select it automatically
                self.settings.offline_model = model_id
                self.settings.save()
            spec = models.spec_by_id(model_id)
            if spec:
                if spec.custom:
                    self.start_test(spec)
                self.start_tune(spec)
        self.refresh_all()

    def reject(self) -> None:
        for ev in self.downloads.values():
            ev.set()
        if self._cuda_cancel is not None:
            self._cuda_cancel.set()
        super().reject()


class AddModelDialog(QDialog):
    """Form to add any CTranslate2 model: Hugging Face repo or local folder → detected type → languages."""

    def __init__(self, settings: Settings, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Add a translation model")
        self.resize(560, 0)
        self.settings = settings
        self.spec: ModelSpec | None = None
        self._insp: models.Inspection | None = None
        self._sig = _Signals()
        self._sig.inspected.connect(self._on_inspected)

        lay = QVBoxLayout(self)
        intro = QLabel(
            "LiveLang runs <b>CTranslate2</b> models. On Hugging Face, search for a model's name plus "
            "<i>ctranslate2</i> or <i>ct2</i> (e.g. <i>opus-mt-ja-es ctranslate2</i>) and paste its name or link."
        )
        intro.setWordWrap(True)
        lay.addWidget(intro)

        self.where = QComboBox()
        self.where.addItem("Hugging Face", False)
        self.where.addItem("Folder on this PC", True)
        self.where.currentIndexChanged.connect(self._on_where)
        self.source = QLineEdit()
        self.source.returnPressed.connect(self._on_check)
        self.browse = QPushButton("Browse…")
        self.browse.setProperty("variant", "ghost")
        self.browse.clicked.connect(self._on_browse)
        self.check = QPushButton("Check")
        self.check.setProperty("variant", "accent")
        self.check.clicked.connect(self._on_check)
        row = QHBoxLayout()
        row.addWidget(self.where)
        row.addWidget(self.source, 1)
        row.addWidget(self.browse)
        row.addWidget(self.check)
        lay.addLayout(row)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        lay.addWidget(self.status)

        # Filled in after "Check".
        self.form = QWidget()
        fl = QVBoxLayout(self.form)
        fl.setContentsMargins(0, 0, 0, 0)
        self.name = QLineEdit()
        self.family = QComboBox()
        for fam, label in models.FAMILIES.items():
            self.family.addItem(label, fam)
        self.family.currentIndexChanged.connect(self._update_form)
        self.src = QComboBox()
        self.dst = QComboBox()
        for code, label in LANGUAGES.items():
            if code != "auto":
                self.src.addItem(label, code)
                self.dst.addItem(label, code)
        self.pair_row = QWidget()
        pr = QHBoxLayout(self.pair_row)
        pr.setContentsMargins(0, 0, 0, 0)
        pr.addWidget(QLabel("Translates"))
        pr.addWidget(self.src, 1)
        pr.addWidget(QLabel("→"))
        pr.addWidget(self.dst, 1)
        self.detail = QLabel("")
        self.detail.setWordWrap(True)
        self.detail.setStyleSheet(f"color: {theme.TEXT_MUTED}; font-size: 8.5pt;")
        fl.addWidget(QLabel("Name"))
        fl.addWidget(self.name)
        fl.addWidget(with_help(QLabel("Model type"),
            "Detected from the model's files and name. Change it if the test translation comes out wrong.\n"
            "• OPUS-MT / Marian: one language pair (e.g. opus-mt-ja-es). Models that need a >>xxx<< target "
            "token (several targets in one model) are not supported.\n"
            "• NLLB-200, M2M100, MADLAD-400: one model for many languages.\n"
            "• Sugoi: Japanese → English only."))
        fl.addWidget(self.family)
        fl.addWidget(self.pair_row)
        fl.addWidget(self.detail)
        self.form.hide()
        lay.addWidget(self.form)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = QPushButton("Cancel")
        cancel.setProperty("variant", "ghost")
        cancel.clicked.connect(self.reject)
        self.add = QPushButton("Add")
        self.add.setProperty("variant", "primary")
        self.add.setEnabled(False)
        self.add.clicked.connect(self._on_add)
        buttons.addWidget(cancel)
        buttons.addWidget(self.add)
        lay.addLayout(buttons)
        self._on_where()

    def _local(self) -> bool:
        return bool(self.where.currentData())

    def _on_where(self) -> None:
        local = self._local()
        self.browse.setVisible(local)
        self.source.setPlaceholderText(
            "Folder with model.bin, config.json, vocabulary…" if local
            else "owner/name  or  https://huggingface.co/owner/name"
        )
        self._reset()

    def _reset(self) -> None:
        self._insp = None
        self.form.hide()
        self.add.setEnabled(False)
        self.status.setText("")
        self.adjustSize()

    def _on_browse(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Folder of a CTranslate2 model")
        if folder:
            self.source.setText(folder)
            self._on_check()

    def _on_check(self) -> None:
        text, local = self.source.text().strip(), self._local()
        if not text:
            return
        self._reset()
        self.check.setEnabled(False)
        self.status.setText("Looking at the model…")

        def run() -> None:
            try:
                self._sig.inspected.emit(models.inspect_source(text, local), "")
            except TranslationError as ex:
                self._sig.inspected.emit(None, str(ex))
            except Exception as ex:
                self._sig.inspected.emit(None, f"Unexpected error: {ex}")

        threading.Thread(target=run, daemon=True, name="inspect-model").start()

    def _on_inspected(self, insp, error: str) -> None:
        self.check.setEnabled(True)
        if insp is None:
            self.status.setText(f"<span style='color:{theme.RED}'>{error}</span>")
            return
        self._insp = insp
        self.status.setText(f"<span style='color:{theme.LIME}'>✓ CTranslate2 model found.</span>")
        self.name.setText(insp.name)
        self.family.setCurrentIndex(max(0, self.family.findData(insp.family)))
        src, dst = insp.pair or (self.settings.source_lang, self.settings.target_lang)
        self.src.setCurrentIndex(max(0, self.src.findData(src)))
        self.dst.setCurrentIndex(max(0, self.dst.findData(dst)))
        self.form.show()
        self._update_form()
        self.adjustSize()

    def _update_form(self) -> None:
        insp, fam = self._insp, self.family.currentData()
        if insp is None:
            return
        self.pair_row.setVisible(fam in models.PAIR_FAMILIES)
        if fam == "sugoi":
            self.src.setCurrentIndex(self.src.findData("ja"))
            self.dst.setCurrentIndex(self.dst.findData("en"))
        missing = insp.missing_for(fam)
        size = insp.size_mb(fam)
        where = "Uses the folder as it is (nothing is copied)." if insp.local else (
            f"Download: {size / 1000:.1f} GB." if size >= 1000 else f"Download: {size} MB.")
        if missing:
            self.detail.setText(
                f"<span style='color:{theme.AMBER}'>Missing for this type: {', '.join(missing)}.</span>"
                " Pick another type, or another model."
            )
        else:
            self.detail.setText(f"{where} Files: {', '.join(insp.files_for(fam))}.")
        self.add.setEnabled(not missing)

    def _on_add(self) -> None:
        fam = self.family.currentData()
        pair = (self.src.currentData(), self.dst.currentData()) if fam in models.PAIR_FAMILIES else None
        if pair and pair[0] == pair[1]:
            self.status.setText(f"<span style='color:{theme.RED}'>Source and target language must differ.</span>")
            return
        try:
            self.spec = models.add_custom(self._insp, fam, self.name.text(), pair)
        except TranslationError as ex:
            self.status.setText(f"<span style='color:{theme.RED}'>{ex}</span>")
            return
        self.accept()
