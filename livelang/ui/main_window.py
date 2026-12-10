"""Main window: toolbar, live preview (left) and translation chat (right)."""
from __future__ import annotations

import os
import threading

from PySide6.QtCore import QByteArray, QEvent, QObject, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QSizePolicy,
    QSplitter,
    QStatusBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .. import __version__, cuda, gpu, models, updater
from ..capture import WindowInfo, WindowSource, list_windows
from ..config import CACHE_PATH, PREVIEW_FPS, PREVIEW_SHARPEN, DetectionTiming, Settings
from ..hotkey import GlobalHotkey
from ..ocr import RapidOcrEngine, benchmark_providers
from ..pipeline import Pipeline
from ..translate import LANGUAGES, TranslationCache, build_translator
from .chat import ChatPanel, NoticeBoard
from .collapsible import CollapsibleSection
from . import effects, theme
from .flags import flag_icon
from .help import with_help
from .icons import icon as line_icon
from .icons import pixmap as line_pixmap
from .models_dialog import ModelsDialog
from .preview import PreviewWidget

MODES = {"story": "Story (dialogue box)", "battle": "Battle (full screen)"}
MODE_BUTTONS = {  # key -> (button label, tooltip)
    "story": ("Story", "Dialogue box: watches a fixed region and translates once the text stops changing."),
    "battle": ("Battle", "Full screen: detects text anywhere in the capture region (stylized text, lower accuracy)."),
}


class _SnapshotButton(QPushButton):
    """"Translate this moment": viewfinder icon, label and the hotkey drawn as a keycap."""

    def __init__(self, hotkey: str):
        super().__init__()
        self.setProperty("variant", "snapshot")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        row = QHBoxLayout(self)
        row.setContentsMargins(12, 5, 8, 5)
        row.setSpacing(8)
        self._icon = QLabel()
        self.text_label = QLabel("TRANSLATE THIS MOMENT")
        self.text_label.setObjectName("snapText")
        self.keycap = QLabel(hotkey)
        self.keycap.setObjectName("keycap")
        for w in (self._icon, self.text_label, self.keycap):
            w.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            row.addWidget(w)
        self._refresh_icon()
        self.setMinimumSize(row.sizeHint())

    def sizeHint(self):
        return self.layout().sizeHint()

    def _refresh_icon(self) -> None:
        self._icon.setPixmap(line_pixmap("snapshot", theme.CYAN if self.isEnabled() else theme.TEXT_DIM))

    def changeEvent(self, e) -> None:
        if e.type() == QEvent.Type.EnabledChange:
            self._refresh_icon()
        super().changeEvent(e)


class _Bridge(QObject):
    """Delivers results from plain Python threads to the UI thread."""
    ocr_ready = Signal(object, str, str)  # engine, status message, level
    hotkey = Signal()
    notice = Signal(str)  # translator backend events (rate limits, fallbacks)
    cuda_checked = Signal(object)  # cuda.CudaStatus
    update_checked = Signal(object, str, bool)  # Release | None, error message, user-initiated
    update_progress = Signal(int, int)  # downloaded, total bytes
    update_downloaded = Signal(object, str)  # installer Path | None, error message


class MainWindow(QMainWindow):
    def __init__(self, settings: Settings):
        super().__init__()
        self.settings = settings
        self.setWindowTitle("LiveLang")
        # Qt only shows tooltips on the *active* window. LiveLang sits next to the game, which usually has the
        # focus, so without this the option/button tooltips would never appear while hovering.
        self.setAttribute(Qt.WidgetAttribute.WA_AlwaysShowToolTips, True)
        self.resize(1400, 820)
        self.pipeline: Pipeline | None = None
        self.cache = TranslationCache(CACHE_PATH)
        self.windows: list[WindowInfo] = []
        self.current: WindowInfo | None = None
        self._bridge = _Bridge()
        self._bridge.ocr_ready.connect(self._on_ocr_ready)
        self._bridge.hotkey.connect(self.take_snapshot)
        self._bridge.notice.connect(lambda m: self.chat.add_system(m, "warn"))
        self._bridge.cuda_checked.connect(self._on_cuda_checked)
        self._bridge.update_checked.connect(self._on_update_checked)
        self._bridge.update_progress.connect(self._on_update_progress)
        self._bridge.update_downloaded.connect(self._on_update_downloaded)
        self._update_busy = False
        self._last_batch: int | None = None  # batch whose divider is already in the chat

        self._build_ui()
        self._restore_layout()
        self.refresh_windows(select_title=settings.last_window_title)

        self.hotkey = GlobalHotkey(settings.snapshot_hotkey, self._bridge.hotkey.emit)
        if not self.hotkey.ok:
            self.chat.add_system(
                f"Could not register the global hotkey {settings.snapshot_hotkey} "
                "(another app may be using it). The Snapshot button still works.",
                "warn",
            )

        self._save_timer = QTimer(self, interval=30_000, timeout=self.cache.save)
        self._save_timer.start()

        self.notices.add("Preparing OCR engine and checking for a GPU…")
        threading.Thread(target=self._init_ocr, name="ocr-init", daemon=True).start()
        threading.Thread(target=lambda: self._bridge.cuda_checked.emit(cuda.status()), name="cuda-check", daemon=True).start()
        QTimer.singleShot(3000, lambda: self.check_for_updates(user_initiated=False))  # once per launch

    # ------------------------------------------------------------ UI

    def _build_ui(self) -> None:
        # Controls that live in the OPTIONS panel (created here, laid out below).
        self.window_combo = QComboBox()
        self.window_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.window_combo.setMinimumContentsLength(12)
        self.window_combo.activated.connect(self._on_window_chosen)
        self.refresh_btn = QToolButton(text="⟳", toolTip="Refresh window list")
        self.refresh_btn.clicked.connect(
            lambda: self.refresh_windows(select_hwnd=self.current.hwnd if self.current else None)
        )
        self.region_btn = QPushButton("Select region")
        self.region_btn.clicked.connect(self._start_region_select)
        self.clear_region_btn = QToolButton(text="✕", toolTip="Clear region (use the whole window)")
        self.clear_region_btn.clicked.connect(lambda: self._apply_region(None))
        self.src_combo, self.dst_combo = QComboBox(), QComboBox()
        for code, name in LANGUAGES.items():
            self.src_combo.addItem(flag_icon(code), name, code)
            if code != "auto":
                self.dst_combo.addItem(flag_icon(code), name, code)
        for combo in (self.src_combo, self.dst_combo):
            combo.setIconSize(QSize(22, 15))
        self.src_combo.setCurrentIndex(max(0, self.src_combo.findData(self.settings.source_lang)))
        self.dst_combo.setCurrentIndex(max(0, self.dst_combo.findData(self.settings.target_lang)))
        self.src_combo.currentIndexChanged.connect(self._on_langs_changed)
        self.dst_combo.currentIndexChanged.connect(self._on_langs_changed)
        self.models_btn = QPushButton("Translation models…")
        self.models_btn.clicked.connect(self._open_models_dialog)

        # Action bar above the game preview: modes on the left, Start centered over the game area,
        # "Translate this moment" on the right. Equal stretch on both outer columns keeps Start centered.
        bar = QGridLayout()
        bar.setContentsMargins(0, 0, 0, 0)
        bar.setColumnStretch(0, 1)
        bar.setColumnStretch(2, 1)
        seg = QFrame()
        seg.setObjectName("segmented")  # Story | Battle as one segmented control
        modes = QHBoxLayout(seg)
        modes.setContentsMargins(3, 3, 3, 3)
        modes.setSpacing(2)
        self.mode_group = QButtonGroup(self)
        self.mode_group.setExclusive(True)
        self.mode_buttons: dict[str, QPushButton] = {}
        current_mode = self.settings.mode if self.settings.mode in MODE_BUTTONS else "story"
        for key, (label, tip) in MODE_BUTTONS.items():
            btn = QPushButton(" " + label.upper())  # leading space: air between the icon and the label
            btn.setIcon(line_icon(key))
            btn.setIconSize(QSize(16, 16))
            btn.setCheckable(True)
            btn.setChecked(key == current_mode)
            btn.setToolTip(tip)
            btn.setProperty("variant", "segment")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self.mode_group.addButton(btn)
            self.mode_buttons[key] = btn
            modes.addWidget(btn)
        self.mode_group.buttonClicked.connect(lambda _b: self._on_mode_changed())
        effects.glow_on_hover(seg, theme.CYAN, 14)
        bar.addWidget(seg, 0, 0, Qt.AlignmentFlag.AlignLeft)
        self.start_btn = QPushButton("▶ Start")
        self.start_btn.setCheckable(True)
        self.start_btn.setMinimumWidth(130)
        self.start_btn.setProperty("variant", "primary")
        self.start_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.start_pulse = effects.Pulse(self.start_btn, theme.MAGENTA)  # breathes while translating
        self.start_btn.toggled.connect(self._on_start_toggled)
        bar.addWidget(self.start_btn, 0, 1)
        self.snapshot_btn = _SnapshotButton(self.settings.snapshot_hotkey)
        self.snapshot_btn.clicked.connect(self.take_snapshot)
        self.snapshot_btn.setToolTip(
            "Freeze the current frame and run the most thorough reading on it. "
            "Handy for text that flashes by in battles. Works with the global hotkey, even while the game has focus."
        )
        effects.glow_on_hover(self.snapshot_btn, theme.CYAN, 18)
        bar.addWidget(self.snapshot_btn, 0, 2, Qt.AlignmentFlag.AlignRight)
        bar.setContentsMargins(0, 0, 4, 0)  # a little air between the snapshot button and the splitter

        self.preview = PreviewWidget()
        self.preview.set_quality(self.settings.preview_quality)
        self.preview.set_sharpen(PREVIEW_SHARPEN[self.settings.preview_sharpen])
        self.preview.region_selected.connect(self._apply_region)
        self.resume_btn = QPushButton("Resume live view")
        self.resume_btn.setProperty("variant", "accent")
        self.resume_btn.hide()
        self.resume_btn.clicked.connect(self._resume_live)
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.addLayout(bar)
        lv.addWidget(self.preview, 1)
        lv.addWidget(self.resume_btn)

        self.chat = ChatPanel()
        self.chat.show_original = self.settings.chat_show_original
        self.notices = NoticeBoard()  # startup notes pinned above the chat, self-expiring
        chat_box = QWidget()
        cv = QVBoxLayout(chat_box)
        cv.setContentsMargins(0, 0, 0, 0)
        self.options = CollapsibleSection("OPTIONS")

        def labelled_grid() -> QGridLayout:
            g = QGridLayout()
            g.setHorizontalSpacing(10)
            g.setVerticalSpacing(10)
            g.setColumnMinimumWidth(0, 72)  # same label column in every section, so the fields line up
            g.setColumnStretch(1, 1)
            return g

        # CAPTURE: what to read
        capture = CollapsibleSection("CAPTURE", sub=True)
        grid = labelled_grid()
        grid.addWidget(with_help(QLabel("Window"), "The game or app window to capture.\n"
                                 "It keeps working when the window is partly covered. ⟳ refreshes the list."), 0, 0)
        row = QHBoxLayout()
        row.addWidget(self.window_combo, 1)
        row.addWidget(self.refresh_btn)
        grid.addLayout(row, 0, 1)
        grid.addWidget(with_help(QLabel("Region"), "Drag a rectangle on the preview to read only that part of the "
                                 "window (for example the dialogue box).\nSaved per window and per mode. "
                                 "✕ clears it, so the whole window is read."), 1, 0)
        row = QHBoxLayout()
        row.addWidget(self.region_btn, 1)
        row.addWidget(self.clear_region_btn)
        grid.addLayout(row, 1, 1)
        capture.body_layout.addLayout(grid)
        self.options.body_layout.addWidget(capture)

        # TRANSLATION: languages and engines
        translation = CollapsibleSection("TRANSLATION", sub=True)
        grid = labelled_grid()
        grid.addWidget(with_help(QLabel("Languages"), "Language of the text on screen → language to translate into.\n"
                                 "Auto-detect works for most games."), 0, 0)
        row = QHBoxLayout()
        row.addWidget(self.src_combo, 1)
        row.addWidget(QLabel("→"))
        row.addWidget(self.dst_combo, 1)
        grid.addLayout(row, 0, 1)
        grid.addWidget(with_help(self.models_btn, "Download offline translation models: they run on your PC, "
                                 "with no internet and no rate limits,\nand you choose which one to use. "
                                 "Without one, LiveLang uses free online services.", stretch=False), 1, 0, 1, 2)
        translation.body_layout.addLayout(grid)
        self.prefer_offline_box = QCheckBox("Prefer the offline model over online services")
        self.prefer_offline_box.setChecked(self.settings.prefer_offline)
        self.prefer_offline_box.toggled.connect(self._on_prefer_offline_toggled)
        translation.body_layout.addWidget(with_help(self.prefer_offline_box, (
            "On: the offline model you selected in Translation models… translates first; the free online services\n"
            "(Google, MyMemory) are only used if it fails. Faster and never rate-limited, but usually more literal.\n"
            "Off: online services first, the offline model is the automatic backup when they fail or block us.\n"
            "Needs an offline model selected in Translation models… (greyed out until then)."
        )))
        self.offline_pair_note = QLabel()
        self.offline_pair_note.setWordWrap(True)
        self.offline_pair_note.setStyleSheet(
            f"color: {theme.AMBER}; font-size: 8.5pt; padding: 6px 8px; background: {theme.rgba(theme.AMBER, 16)};"
            f" border: 1px solid {theme.rgba(theme.AMBER, 70)}; border-radius: 6px;"
        )
        self.offline_pair_note.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        self.offline_pair_note.hide()
        translation.body_layout.addWidget(self.offline_pair_note)
        self._sync_prefer_offline()
        self.cuda_box = QCheckBox("Use GPU (CUDA) for offline translation")
        self.cuda_box.setChecked(self.settings.use_cuda)
        cuda_tip = (
            "Runs offline translation models on your NVIDIA GPU when that is faster (needs the CUDA libraries "
            "from Translation models…).\nTurn it off if your PC lags while playing: models then run on the CPU, "
            "which is slower but leaves the GPU to the game. Applies immediately.\n"
            "Text recognition (OCR) is not affected by this option."
        )
        self.cuda_box.toggled.connect(self._on_cuda_toggled)
        cuda_row = with_help(self.cuda_box, cuda_tip)
        self.cuda_help = cuda_row.help_icon
        translation.body_layout.addWidget(cuda_row)
        self.show_original_box = QCheckBox("Show the original text under each translation")
        self.show_original_box.setChecked(self.settings.chat_show_original)
        show_original_tip = (
            "Shows the text that was read from the game (small, grey) under each translation in the chat.\n"
            "Turn it off for a cleaner chat: you can still see the original by hovering over a translation.\n"
            "Applies to the messages already in the chat too."
        )
        self.show_original_box.toggled.connect(self._on_show_original_toggled)
        translation.body_layout.addWidget(with_help(self.show_original_box, show_original_tip))
        translation.body_layout.addWidget(self._reset_button(
            "Restore the default languages (Japanese → English), online services first, the GPU (CUDA) option\n"
            "on and the original text shown in the chat.\n"
            "Downloaded models and the model chosen in Translation models… are kept.",
            self._reset_translation,
        ))
        self.options.body_layout.addWidget(translation)

        # PREVIEW: how the game view and its numbered boxes look
        self.reading_order_box = QCheckBox("Number boxes in reading order")
        self.reading_order_box.setChecked(self.settings.reading_order_numbers)
        reading_order_tip = (
            "Numbers the detected texts by position: the topmost text is 1, then the ones on the same "
            "line from left to right, then the next line down.\nOff: numbers follow detection order, "
            "which can jump around the screen."
        )
        self.reading_order_box.toggled.connect(self._on_reading_order_toggled)
        preview = self._build_preview_section()
        preview.body_layout.addWidget(with_help(self.reading_order_box, reading_order_tip))
        preview.body_layout.addWidget(self._reset_button(
            "Restore the default preview: 30 fps, High quality, Medium sharpening, numbers in reading order.",
            self._reset_preview,
        ))
        self.options.body_layout.addWidget(preview)

        # DETECTION TIMING: when to read
        self.options.body_layout.addWidget(self._build_timing_section())
        cv.addWidget(self.options)

        # Centered title; the Clear button shares the same grid cell, pinned to the right.
        header = QGridLayout()
        header.setContentsMargins(0, 4, 0, 0)
        title = QLabel("TRANSLATIONS")
        title.setObjectName("panelTitle")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        effects.text_glow(title)
        header.addWidget(title, 0, 0)
        clear = QToolButton(text="Clear")
        clear.setProperty("variant", "ghost")
        clear.setCursor(Qt.CursorShape.PointingHandCursor)
        clear.clicked.connect(self.chat.clear)
        clear.clicked.connect(self.notices.clear)
        clear.clicked.connect(lambda: setattr(self, "_last_batch", None))
        header.addWidget(clear, 0, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        cv.addLayout(header)
        cv.addWidget(self.notices)
        cv.addWidget(self.chat, 1)

        split = self.splitter = QSplitter(Qt.Orientation.Horizontal)
        split.addWidget(left)
        split.addWidget(chat_box)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 1)
        split.setSizes([1000, 400])

        root = QWidget()
        rv = QVBoxLayout(root)
        rv.setContentsMargins(8, 8, 8, 4)
        rv.addWidget(split, 1)
        self.setCentralWidget(root)

        self.status = QStatusBar()
        self.gpu_label = QLabel("Detecting GPU…")
        self.status.addPermanentWidget(self.gpu_label)
        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.VLine)
        sep.setFixedWidth(1)
        sep.setStyleSheet(f"background: {theme.BORDER_HI}; border: none; margin: 4px 2px;")
        self.status.addPermanentWidget(sep)
        self.version_label = QLabel(f"v{__version__}")
        self.version_label.setToolTip("Installed LiveLang version")
        self.status.addPermanentWidget(self.version_label)
        self.update_btn = QPushButton("Check for updates")
        self.update_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.update_btn.setProperty("variant", "ghost")
        self.update_btn.clicked.connect(lambda: self.check_for_updates(user_initiated=True))
        self.status.addPermanentWidget(self.update_btn)
        self.setStatusBar(self.status)

        esc = QAction(self, shortcut=QKeySequence(Qt.Key.Key_Escape), triggered=self._resume_live)
        self.addAction(esc)
        self._set_ready(False)

    _PREVIEW_QUALITY = {  # key -> (label, explanation)
        "fast": ("Fast", "nearest pixel: lightest on the CPU, but fine details shimmer and text looks jagged"),
        "balanced": ("Balanced", "smooth (bilinear) filtering: good for most screens"),
        "high": ("High quality", "area averaging (+ optional sharpening): the most faithful image, no shimmering; "
                 "about 3 ms of CPU per frame"),
    }

    def _build_preview_section(self) -> CollapsibleSection:
        """How the live view of the game looks: frame rate and scaling quality."""
        sec = CollapsibleSection("PREVIEW", sub=True)
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(10)
        grid.setColumnStretch(0, 1)

        fps_tip = (
            "How many times per second the game view is refreshed.\n"
            "Higher = smoother, but it can't go above the game's own frame rate (many games and emulators run at "
            "30), and it costs more: each frame is copied from the GPU and converted (about 7 ms of one CPU core "
            "per frame at 1858×934, so ~20 % of a core at 30 fps and ~40 % at 60).\n"
            "Lower it if your PC lags. It only affects the preview: translations are not faster or slower.\n"
            "Default: 30 fps."
        )
        self.fps_combo = QComboBox()
        for fps in PREVIEW_FPS:
            self.fps_combo.addItem(f"{fps} fps", fps)
        self.fps_combo.setCurrentIndex(max(0, self.fps_combo.findData(self.settings.preview_fps)))
        self.fps_combo.currentIndexChanged.connect(self._on_preview_fps_changed)
        grid.addWidget(with_help(QLabel("Frame rate"), fps_tip), 0, 0)
        grid.addWidget(self.fps_combo, 0, 1)

        q_tip = (
            "How the game image is shrunk to fit the preview:\n"
            + "\n".join(f"• {label}: {text}." for label, text in self._PREVIEW_QUALITY.values())
            + "\nOnly the preview changes; the text recognition always reads the full-resolution frame.\n"
            "Default: High quality."
        )
        self.quality_combo = QComboBox()
        for key, (label, _text) in self._PREVIEW_QUALITY.items():
            self.quality_combo.addItem(label, key)
        self.quality_combo.setCurrentIndex(max(0, self.quality_combo.findData(self.settings.preview_quality)))
        self.quality_combo.currentIndexChanged.connect(self._on_preview_quality_changed)
        grid.addWidget(with_help(QLabel("Image quality"), q_tip), 1, 0)
        grid.addWidget(self.quality_combo, 1, 1)

        sh_tip = (
            "Shrinking the game to fit the preview always softens small text a little (fewer pixels to draw it).\n"
            "Sharpening brings the edges back so text reads closer to the original.\n"
            "• Off: plain scaled image.\n• Low / Medium: crisper text with no visible side effects.\n"
            "• High: crispest, but you may notice thin light halos around edges.\n"
            "Costs about 2 ms of CPU per frame. Only used with Image quality = High quality; the preview only.\n"
            "Default: Medium."
        )
        self.sharpen_combo = QComboBox()
        for key in PREVIEW_SHARPEN:
            self.sharpen_combo.addItem(key.capitalize(), key)
        self.sharpen_combo.setCurrentIndex(max(0, self.sharpen_combo.findData(self.settings.preview_sharpen)))
        self.sharpen_combo.currentIndexChanged.connect(self._on_preview_sharpen_changed)
        self.sharpen_lbl = QLabel("Sharpening")
        grid.addWidget(with_help(self.sharpen_lbl, sh_tip), 2, 0)
        grid.addWidget(self.sharpen_combo, 2, 1)
        self._sync_sharpen_enabled()
        sec.body_layout.addLayout(grid)
        return sec

    def _on_preview_fps_changed(self) -> None:
        self.settings.preview_fps = self.fps_combo.currentData()
        self.settings.save()
        if self.pipeline:
            self.pipeline.preview_fps = self.settings.preview_fps
            if self.current is not None:  # the capture rate is fixed when capture starts: restart it
                self.pipeline.set_source(WindowSource(self.current.hwnd, max_fps=self.settings.preview_fps))

    def _on_preview_quality_changed(self) -> None:
        self.settings.preview_quality = self.quality_combo.currentData()
        self.settings.save()
        self.preview.set_quality(self.settings.preview_quality)
        self._sync_sharpen_enabled()

    def _on_preview_sharpen_changed(self) -> None:
        self.settings.preview_sharpen = self.sharpen_combo.currentData()
        self.settings.save()
        self.preview.set_sharpen(PREVIEW_SHARPEN[self.settings.preview_sharpen])

    def _sync_sharpen_enabled(self) -> None:
        """Sharpening only exists in the High quality path: grey it out otherwise (keeping the user's choice)."""
        on = self.settings.preview_quality == "high"
        self.sharpen_combo.setEnabled(on)
        self.sharpen_lbl.setEnabled(on)

    # (field, label, suffix, tooltip) per mode; the defaults quoted in the tooltips are DetectionTiming's
    _TIMING_ROWS = {
        "Story": [
            ("story_settle_ms", "Wait before translating", " ms",
             "How long the dialogue must stay unchanged before it is read.\n"
             "Lower = faster, but half-typed sentences may get translated (text appears letter by letter and "
             "pauses at punctuation).\nHigher = waits for the whole sentence. Default: 550 ms."),
            ("story_threshold_pct", "Sensitivity", " %",
             "How much of the image must change to count as \"something changed\" (percent of pixels, compared "
             "on a small grayscale copy).\nLower = reacts to tiny changes (more reads, can be triggered by "
             "animated backgrounds). Higher = ignores small changes. Default: 0.4 %."),
        ],
        "Battle": [
            ("battle_settle_ms", "Wait before translating", " ms",
             "How long the screen must stay still before a full-screen read.\n"
             "Lower = reacts faster but may read mid-animation. Higher = waits for the screen to calm down. "
             "Default: 150 ms."),
            ("battle_threshold_pct", "Sensitivity", " %",
             "How much of the screen must change to count as \"something changed\".\n"
             "Lower = more reads (heavier, more translations). Higher = ignores small movements. Default: 1 %."),
            ("battle_max_wait_ms", "Force a read every", " ms",
             "Battle scenes rarely stand still, so a read is forced at least this often while the screen keeps "
             "changing.\nLower = more frequent updates but more work for your PC. Higher = fewer, calmer updates. "
             "Default: 1000 ms."),
        ],
    }

    def _build_timing_section(self) -> CollapsibleSection:
        """Detection timing: open by default (the user can fold it), one spin box per value, with a reset."""
        sec = CollapsibleSection("DETECTION TIMING", sub=True)
        self.timing_boxes: dict[str, QSpinBox | QDoubleSpinBox] = {}
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(10)
        grid.setColumnStretch(0, 1)
        row = 0
        for mode, fields in self._TIMING_ROWS.items():
            head = QLabel(mode.upper())
            head.setObjectName("groupTitle")
            grid.addWidget(head, row, 0, 1, 2)
            row += 1
            for name, label, suffix, tip in fields:
                value = getattr(self.settings.timing, name)
                lo, hi = DetectionTiming.LIMITS[name]
                if isinstance(value, float):
                    box = QDoubleSpinBox()
                    box.setDecimals(2)
                    box.setSingleStep(0.1)
                else:
                    box = QSpinBox()
                    box.setSingleStep(50)
                box.setRange(lo, hi)
                box.setSuffix(suffix)
                box.setValue(value)
                box.setKeyboardTracking(False)  # apply on Enter/focus-out/arrows, not on every typed digit
                box.setMinimumWidth(96)
                box.valueChanged.connect(lambda _v, n=name: self._on_timing_changed(n))
                self.timing_boxes[name] = box
                grid.addWidget(with_help(QLabel(label), tip), row, 0)
                grid.addWidget(box, row, 1)
                row += 1
        sec.body_layout.addLayout(grid)
        sec.body_layout.addWidget(self._reset_button(
            "Restore the original timing values (the ones LiveLang was tuned with).", self._reset_timing
        ))
        return sec

    def _on_timing_changed(self, name: str) -> None:
        setattr(self.settings.timing, name, self.timing_boxes[name].value())
        self.settings.save()
        if self.pipeline:
            self.pipeline.set_timing(self.settings.timing)

    @staticmethod
    def _reset_button(help_text: str, slot) -> QWidget:
        """The same "Reset to defaults" button (with its "?") at the bottom of every Options section."""
        btn = QPushButton("Reset to defaults")
        btn.setProperty("variant", "ghost")
        btn.clicked.connect(slot)
        return with_help(btn, help_text, stretch=False)

    def _reset_translation(self) -> None:
        d = Settings()
        # Each control's change handler saves and applies the new value, as if the user had picked it.
        self.src_combo.setCurrentIndex(max(0, self.src_combo.findData(d.source_lang)))
        self.dst_combo.setCurrentIndex(max(0, self.dst_combo.findData(d.target_lang)))
        self.cuda_box.setChecked(d.use_cuda)
        self.show_original_box.setChecked(d.chat_show_original)
        self.prefer_offline_box.setChecked(d.prefer_offline)

    def _open_models_dialog(self) -> None:
        ModelsDialog(self.settings, self).exec()
        self._sync_prefer_offline()  # a model may have been selected or deleted

    def _sync_prefer_offline(self) -> None:
        self.prefer_offline_box.setEnabled(bool(self.settings.offline_model))
        note = self._offline_pair_problem()
        self.offline_pair_note.setText(note)
        self.offline_pair_note.setVisible(bool(note))

    def _offline_pair_problem(self) -> str:
        """Explains why the selected offline model won't be used for the current languages ("" = it will)."""
        spec = models.spec_by_id(self.settings.offline_model)
        if spec is None or not models.is_installed(spec):
            return ""
        src, dst = self.settings.source_lang, self.settings.target_lang
        if src == "auto":
            return (f"⚠ Offline models need a source language: {spec.name} is not used while the source is "
                    "Auto-detect. Pick the game's language instead.")
        if spec.supports(src, dst):
            return ""
        pair = f"{LANGUAGES.get(src, src)} → {LANGUAGES.get(dst, dst)}"
        fits = [s.name for s in models.all_specs() if s.supports(src, dst)]
        hint = f" Models that can: {', '.join(fits)}." if fits else " No offline model covers it yet."
        return f"⚠ {spec.name} can't do {pair}: online services are used instead (they may block heavy use).{hint}"

    def _on_prefer_offline_toggled(self, on: bool) -> None:
        self.settings.prefer_offline = on
        self.settings.save()  # the translator reads it on every request

    def _on_show_original_toggled(self, on: bool) -> None:
        self.settings.chat_show_original = on
        self.settings.save()
        self.chat.set_show_original(on)

    def _reset_preview(self) -> None:
        d = Settings()
        self.fps_combo.setCurrentIndex(max(0, self.fps_combo.findData(d.preview_fps)))
        self.quality_combo.setCurrentIndex(max(0, self.quality_combo.findData(d.preview_quality)))
        self.sharpen_combo.setCurrentIndex(max(0, self.sharpen_combo.findData(d.preview_sharpen)))
        self.reading_order_box.setChecked(d.reading_order_numbers)

    def _reset_timing(self) -> None:
        defaults = DetectionTiming()
        for name, box in self.timing_boxes.items():
            box.setValue(getattr(defaults, name))  # each change saves and re-applies through _on_timing_changed

    def _offline_device(self, model_id: str) -> str:
        """Device for an offline model: the benchmark's pick, unless the user turned the GPU off."""
        if self.settings.use_cuda and self.settings.offline_device.get(model_id) == "cuda":
            return "cuda"
        return "cpu"

    def _on_cuda_checked(self, st) -> None:
        """No usable NVIDIA GPU: the option can't do anything, so say so instead of offering it."""
        if st.state in ("no_gpu", "old_driver", "no_ct2"):
            self.cuda_box.setEnabled(False)
            self.cuda_box.setText("Use GPU (CUDA) for offline translation — unavailable")
            self.cuda_help.set_help(st.message)

    def _on_cuda_toggled(self, on: bool) -> None:
        self.settings.use_cuda = on
        self.settings.save()  # the offline translator re-reads the device on its next translation and reloads

    def _on_reading_order_toggled(self, on: bool) -> None:
        self.settings.reading_order_numbers = on
        self.settings.save()
        if self.pipeline:
            self.pipeline.reading_order = on
            self.pipeline.reset()  # re-read the screen so the new numbering shows up right away

    def _set_ready(self, ready: bool) -> None:
        self.start_btn.setEnabled(ready)
        self.snapshot_btn.setEnabled(ready)
        if not ready:
            self.start_btn.setText("Loading OCR…")

    # ------------------------------------------------------------ OCR / GPU init (background)

    def _init_ocr(self) -> None:
        info = gpu.detect()
        cpu = "CPUExecutionProvider"
        provider = cpu
        if not info.has_gpu:
            msg, level = "No dedicated GPU detected — running on CPU (translations will be a bit slower).", "warn"
        elif not info.providers:
            msg, level = f"GPU detected: {info.adapters[0]}, but no GPU runtime is installed — running on CPU.", "warn"
        else:
            if self.settings.ocr_provider and self.settings.ocr_provider_key == info.fingerprint:
                provider, timings = self.settings.ocr_provider, None
            else:
                timings = benchmark_providers(info.providers + [cpu])
                provider = min(timings, key=timings.get)
                self.settings.ocr_provider, self.settings.ocr_provider_key = provider, info.fingerprint
            label = gpu.PROVIDER_LABELS.get(provider, provider)
            if provider != cpu:
                msg, level = f"GPU detected: {info.adapters[0]} — using GPU acceleration ({label}).", "ok"
            else:
                detail = ""
                if timings:
                    detail = " (" + ", ".join(
                        f"{gpu.PROVIDER_LABELS.get(p, p)} {t:.0f} ms" for p, t in sorted(timings.items(), key=lambda kv: kv[1])
                    ) + ")"
                msg = (
                    f"GPU detected: {info.adapters[0]} — but the CPU was faster for this OCR model{detail}, "
                    "so the CPU is used."
                )
                level = "info"
        try:
            engine = RapidOcrEngine(provider)
        except Exception as ex:
            if provider == cpu:
                self._bridge.ocr_ready.emit(None, f"OCR engine failed to load: {ex}", "warn")
                return
            engine = RapidOcrEngine(cpu)
            msg, level = f"GPU acceleration failed ({ex}) — running on CPU.", "warn"
        self._bridge.ocr_ready.emit(engine, msg, level)

    def _on_ocr_ready(self, engine, msg: str, level: str) -> None:
        # The status bar always shows the GPU state; the chat only repeats it when there is something
        # to explain (fallback to CPU, benchmark result), so the happy path isn't announced twice.
        if level != "ok":
            self.notices.add(msg, level)
        self.gpu_label.setText(msg.split(" — ")[0] if " — " in msg else msg[:60])
        self.gpu_label.setToolTip(msg)
        if engine is None:
            self.start_btn.setText("OCR unavailable")
            return
        self.settings.save()
        self.pipeline = Pipeline(engine, build_translator(
            self._bridge.notice.emit, lambda: self.settings.offline_model, lambda: self.settings.prefer_offline,
            self._offline_device,
        ), self.cache)
        self.pipeline.frame_ready.connect(self.preview.set_frame)
        self.pipeline.boxes_ready.connect(self._on_boxes)
        self.pipeline.message_added.connect(self._on_message)
        self.pipeline.translation_ready.connect(self.chat.set_translation)
        self.pipeline.status.connect(lambda s: self.status.showMessage(s, 5000))
        self._on_langs_changed()
        self.pipeline.reading_order = self.settings.reading_order_numbers
        self.pipeline.timing = self.settings.timing
        self.pipeline.preview_fps = self.settings.preview_fps
        self.pipeline.set_mode(self._mode())
        self.pipeline.start()
        if self.current:
            self._open_window(self.current)
        self.start_btn.setText("▶ Start")
        self._set_ready(True)
        self.notices.add(
            "Ready. Pick the game window, choose a mode, select the region to watch and press Start. "
            f"Press {self.settings.snapshot_hotkey} at any time to translate the whole screen at that moment."
        )

    # ------------------------------------------------------------ windows

    def refresh_windows(self, select_title: str = "", select_hwnd: int | None = None) -> None:
        self.windows = list_windows(exclude_pid=os.getpid())
        self.window_combo.clear()
        self.window_combo.addItem("— choose a window —", None)
        for w in self.windows:
            self.window_combo.addItem(w.label(), w.hwnd)
        idx = 0
        for i, w in enumerate(self.windows, start=1):
            if (select_hwnd and w.hwnd == select_hwnd) or (select_title and w.title == select_title):
                idx = i
                break
        self.window_combo.setCurrentIndex(idx)
        if idx and (self.current is None or self.current.hwnd != self.windows[idx - 1].hwnd):
            self._open_window(self.windows[idx - 1])

    def _on_window_chosen(self, index: int) -> None:
        hwnd = self.window_combo.itemData(index)
        win = next((w for w in self.windows if w.hwnd == hwnd), None)
        if win is None:
            self.current = None
            if self.pipeline:
                self.pipeline.set_source(None)
            self.preview.clear_frame("Pick a window to capture")
            return
        self._open_window(win)

    def _open_window(self, win: WindowInfo) -> None:
        self.current = win
        self.settings.last_window_title = win.title
        self.settings.save()
        self.preview.unfreeze()
        self.resume_btn.hide()
        self._load_region()
        if self.pipeline is None:
            self.preview.clear_frame(f"Waiting for the OCR engine… ({win.title})")
            return
        self.preview.clear_frame(
            f"Capturing “{win.title}”…\n\nIf nothing shows up, make sure the window is not minimized."
        )
        self.pipeline.set_source(WindowSource(win.hwnd, max_fps=self.settings.preview_fps))
        self.status.showMessage(f"Capturing: {win.title}", 4000)

    # ------------------------------------------------------------ mode / region / languages

    def _mode(self) -> str:
        return next((k for k, b in self.mode_buttons.items() if b.isChecked()), "story")

    def _on_mode_changed(self) -> None:
        self.settings.mode = self._mode()
        self.settings.save()
        if self.pipeline:
            self.pipeline.set_mode(self._mode())
        self._load_region()

    def _load_region(self) -> None:
        region = None
        if self.current:
            prof = self.settings.profile(self.current.title)
            region = prof.story_region if self._mode() == "story" else prof.battle_region
        self.preview.set_region(region)
        if self.pipeline:
            self.pipeline.set_region(region)
            patterns = self.settings.profile(self.current.title).ignore_patterns if self.current else []
            self.pipeline.set_ignore_patterns(patterns)
        self.clear_region_btn.setEnabled(region is not None)

    def _start_region_select(self) -> None:
        if self.current is None:
            self.status.showMessage("Pick a window first.", 4000)
            return
        self.preview.setFocus()
        self.preview.start_selecting()

    def _apply_region(self, region) -> None:
        if self.current is None:
            return
        if region is None and self.sender() is self.preview:
            return  # selection cancelled: keep the old region
        prof = self.settings.profile(self.current.title)
        if self._mode() == "story":
            prof.story_region = region
        else:
            prof.battle_region = region
        self.settings.save()
        self._load_region()

    def _on_langs_changed(self) -> None:
        self.settings.source_lang = self.src_combo.currentData()
        self.settings.target_lang = self.dst_combo.currentData()
        self.settings.save()
        self._sync_prefer_offline()
        if self.pipeline:
            self.pipeline.source_lang = self.settings.source_lang
            self.pipeline.target_lang = self.settings.target_lang
            self.pipeline.reset()

    # ------------------------------------------------------------ run / results

    def _on_start_toggled(self, on: bool) -> None:
        if self.pipeline is None:
            return
        if on and self.current is None:
            self.start_btn.setChecked(False)
            self.status.showMessage("Pick a window first.", 4000)
            return
        if on and self._mode() == "story" and self.preview_region() is None:
            self.chat.add_system(
                "Tip: in Story mode, select just the dialogue box with “Select region” — "
                "it is faster and much more accurate than the whole window.",
                "warn",
            )
        self.pipeline.reset()
        self.pipeline.translating = on
        self.start_btn.setText("■ Stop" if on else "▶ Start")
        if on:
            self.start_pulse.start()
        else:
            self.start_pulse.stop()
        if on:
            self.chat.add_separator(f"{MODES[self._mode()]} · {self.current.title}")

    def preview_region(self):
        return self.pipeline.region if self.pipeline else None

    def take_snapshot(self) -> None:
        if self.pipeline is None or self.current is None:
            return
        self.status.showMessage("Snapshot: reading the whole window…", 4000)
        self.pipeline.request_snapshot()

    def _on_boxes(self, items, frozen_frame) -> None:
        if frozen_frame is not None:
            tag = f" · batch {items[0].batch}" if items else ""
            self.chat.add_separator(f"📸 Snapshot{tag} — {len(items)} text(s)")
            self.preview.freeze(frozen_frame, items)
            self.resume_btn.setText("Resume live view (Esc)")
            self.resume_btn.show()
        elif not self.preview.frozen:
            self.preview.set_boxes(items)

    def _on_message(self, item, pinned: bool) -> None:
        if item.batch != self._last_batch:
            self._last_batch = item.batch
            if not pinned:  # snapshots already get their own (numbered) separator
                self.chat.add_batch_marker(item.batch)
        self.chat.add_message(item.msg_id, item.num, item.color, item.text, pinned)

    def _resume_live(self) -> None:
        if self.preview.frozen:
            self.preview.unfreeze()
            self.resume_btn.hide()

    # ------------------------------------------------------------ updates
    def check_for_updates(self, user_initiated: bool) -> None:
        if self._update_busy:
            return
        self._update_busy = True
        self.update_btn.setEnabled(False)
        if user_initiated:
            self.status.showMessage("Checking for updates…", 4000)

        def run() -> None:
            try:
                rel, err = updater.fetch_latest(), ""
            except RuntimeError as ex:
                rel, err = None, str(ex)
            self._bridge.update_checked.emit(rel, err, user_initiated)

        threading.Thread(target=run, name="update-check", daemon=True).start()

    def _on_update_checked(self, rel, err: str, user_initiated: bool) -> None:
        self._update_busy = False
        self.update_btn.setEnabled(True)
        if rel is None:
            if user_initiated:
                QMessageBox.warning(self, "Check for updates", err)
            return  # the automatic check at startup stays silent
        if not updater.is_newer(rel.version):
            if user_initiated:
                QMessageBox.information(self, "Check for updates", f"You're up to date (LiveLang {__version__}).")
            return
        self.update_btn.setText(f"Update available: v{rel.version}")
        self.update_btn.setProperty("updateAvailable", True)
        theme.repolish(self.update_btn)  # re-evaluate the stylesheet
        notes = rel.notes.strip()[:600]
        box = QMessageBox(self)
        box.setWindowTitle("Update available")
        box.setText(f"LiveLang v{rel.version} is available (you have v{__version__}).")
        box.setInformativeText(notes or "")
        if updater.is_frozen() and rel.asset_url:
            install = box.addButton("Download and install", QMessageBox.ButtonRole.AcceptRole)
        else:
            install = box.addButton("Open release page", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("Later", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is not install:
            return
        if not (updater.is_frozen() and rel.asset_url):
            from PySide6.QtCore import QUrl
            from PySide6.QtGui import QDesktopServices

            QDesktopServices.openUrl(QUrl(rel.page_url))
            return
        self._update_busy = True
        self.update_btn.setEnabled(False)

        def run() -> None:
            try:
                path = updater.download(rel, self._bridge.update_progress.emit, threading.Event())
                self._bridge.update_downloaded.emit(path, "")
            except RuntimeError as ex:
                self._bridge.update_downloaded.emit(None, str(ex))

        threading.Thread(target=run, name="update-download", daemon=True).start()

    def _on_update_progress(self, done: int, total: int) -> None:
        mb = f"{done >> 20} / {total >> 20} MB" if total else f"{done >> 20} MB"
        self.status.showMessage(f"Downloading update… {mb}")

    def _on_update_downloaded(self, path, err: str) -> None:
        self._update_busy = False
        self.update_btn.setEnabled(True)
        if path is None:
            QMessageBox.warning(self, "Update failed", err)
            return
        self.status.showMessage("Installing update…")
        updater.launch_installer(path)
        self.close()  # runs closeEvent (saves settings + cache); QApplication.quit() would skip it

    def _restore_layout(self) -> None:
        """Window size/position/maximized state and the preview/chat split from the last session."""
        if self.settings.window_geometry:
            self.restoreGeometry(QByteArray.fromBase64(self.settings.window_geometry.encode()))
        if self.settings.splitter_state:
            self.splitter.restoreState(QByteArray.fromBase64(self.settings.splitter_state.encode()))

    def _remember_layout(self) -> None:
        self.settings.window_geometry = bytes(self.saveGeometry().toBase64()).decode()
        self.settings.splitter_state = bytes(self.splitter.saveState().toBase64()).decode()

    def closeEvent(self, e) -> None:
        # Save first: if stopping the capture/OCR threads fails or hangs, the user's choices are already on disk.
        self._remember_layout()
        self.settings.save()
        self.cache.save()
        self.hotkey.close()
        if self.pipeline:
            self.pipeline.stop()
        super().closeEvent(e)
