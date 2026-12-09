"""The processing loop: capture → change detection → OCR → grouping → translation.

Runs on a background thread and talks to the UI only through Qt signals.
"""
from __future__ import annotations

import itertools
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

import numpy as np
from PySide6.QtCore import QObject, Signal

from .capture import WindowSource
from .change import StabilityDetector
from .config import DetectionTiming, Region
from .filters import StaticTextFilter, compile_patterns, drop_ignored, drop_noise, is_similar
from .ocr import OcrEngine, TextBlock, drop_furigana, group_lines, is_translatable, joiner_for, reading_order
from .translate import TranslationCache, TranslationError, Translator, normalize, translate_many

log = logging.getLogger(__name__)

# Box/number colors. Deliberately avoids red/yellow/orange, which games use everywhere.
PALETTE = ["#00E5FF", "#FF4FD8", "#7CFF4F", "#9D7BFF", "#4FA3FF", "#4FFFC1", "#FF8FB1", "#E0E0E0"]


def color_for(num: int) -> str:
    return PALETTE[(num - 1) % len(PALETTE)]


@dataclass
class DetectedText:
    msg_id: int  # unique chat message id
    num: int  # number shown on the box and in the chat (1-based, per batch)
    rect: tuple[int, int, int, int]  # x, y, w, h in full-frame pixels
    text: str
    color: str
    new: bool = True  # False = already shown recently, box only, no new chat message
    batch: int = 0  # chat batch id, shared by every text read in the same frame (0 = nothing reached the chat)


class Pipeline(QObject):
    frame_ready = Signal(object)  # np.ndarray BGR
    boxes_ready = Signal(object, object)  # list[DetectedText], frozen frame (snapshot) or None
    message_added = Signal(object, bool)  # DetectedText, is_snapshot
    translation_ready = Signal(int, str, bool)  # msg_id, text, is_error
    status = Signal(str)

    def __init__(self, ocr: OcrEngine, translator: Translator, cache: TranslationCache):
        super().__init__()
        self.ocr = ocr
        self.translator = translator
        self.cache = cache
        self.source_lang = "ja"
        self.target_lang = "en"
        self.mode = "story"
        self.region: Region | None = None
        self.translating = False
        self.timing = DetectionTiming()
        self.reading_order = True  # number boxes top→bottom, left→right (otherwise OCR/grouping order)
        self.ignore_patterns: list = []  # compiled regexes from the profile (app-specific UI text)

        self._source: WindowSource | None = None
        self._snapshot = threading.Event()
        self._running = False
        self._thread: threading.Thread | None = None
        self._pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="translate")
        # OCR runs on its own thread so the capture loop keeps feeding the preview while a read is in progress.
        self._ocr_worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ocr")
        self._busy = False  # an OCR read is in progress (set/cleared only around _run_process)
        self.preview_fps = 15  # max preview frames per second sent to the UI
        self._ids = itertools.count(1)
        self._batches = itertools.count(1)  # one id per frame that adds something to the chat
        self._detector = self._make_detector()
        self._last_story_text = ""
        self._recent: dict[str, float] = {}  # normalized text -> last time shown (battle dedupe)
        self._static = StaticTextFilter()

    # ------------------------------------------------------------ control (UI thread)

    def set_source(self, source: WindowSource | None) -> None:
        old, self._source = self._source, source
        if old is not None:
            old.stop()
        self.reset()

    def set_mode(self, mode: str) -> None:
        self.mode = mode
        self.reset()

    def set_region(self, region: Region | None) -> None:
        self.region = region
        self.reset()

    def set_ignore_patterns(self, patterns: list[str]) -> None:
        self.ignore_patterns = compile_patterns(patterns)

    def reset(self) -> None:
        self._static.reset()
        self._detector = self._make_detector()
        self._last_story_text = ""
        self._recent.clear()

    def request_snapshot(self) -> None:
        self._snapshot.set()

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._loop, name="pipeline", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._running = False
        if self._thread:
            self._thread.join(timeout=3)
        self.set_source(None)
        self._ocr_worker.shutdown(wait=False, cancel_futures=True)
        self._pool.shutdown(wait=False, cancel_futures=True)

    # ------------------------------------------------------------ worker thread

    def _make_detector(self) -> StabilityDetector:
        t = self.timing
        if self.mode == "battle":
            return StabilityDetector(
                settle_s=t.battle_settle_ms / 1000,
                change_threshold=t.battle_threshold_pct / 100,
                max_wait_s=t.battle_max_wait_ms / 1000,
            )
        return StabilityDetector(settle_s=t.story_settle_ms / 1000, change_threshold=t.story_threshold_pct / 100)

    def set_timing(self, timing: DetectionTiming) -> None:
        """Apply new timing right away. Only the detector restarts: learned UI filters and dedupe stay."""
        self.timing = timing
        self._detector = self._make_detector()

    def _region_rect(self, frame: np.ndarray) -> tuple[int, int, int, int]:
        fh, fw = frame.shape[:2]
        if not self.region:
            return 0, 0, fw, fh
        rx, ry, rw, rh = self.region
        x, y = int(rx * fw), int(ry * fh)
        return x, y, max(1, min(fw - x, int(rw * fw))), max(1, min(fh - y, int(rh * fh)))

    def _loop(self) -> None:
        next_preview = 0.0  # deadline for the next preview frame (anchored, so the average rate is exact)
        last_preview = 0.0
        last_shown = None  # capture time of the frame last sent to the preview
        last_detect = 0.0
        while self._running:
            source = self._source
            frame, frame_time = source.latest() if source else (None, 0.0)
            if frame is None:
                if source is not None and source.closed:
                    self.status.emit("The captured window was closed." if not source.error else f"Capture error: {source.error}")
                    self._source = None
                time.sleep(0.05)
                continue
            now = time.monotonic()
            # New frames go out at up to preview_fps; an unchanged frame is re-sent twice a second at most
            # (e.g. so the live view comes back after "Resume live view" on a static screen).
            interval = 1.0 / max(1, self.preview_fps)
            if now >= next_preview and (frame_time != last_shown or now - last_preview >= 0.5):
                self.frame_ready.emit(frame)
                last_shown, last_preview = frame_time, now
                next_preview = max(next_preview + interval, now - interval)  # catch up a little, never burst
            # Change detection keeps its own ~30 Hz pace, independent of the preview rate, and waits
            # while a read is in progress (same behaviour as when OCR blocked this loop).
            if not self._busy and now - last_detect >= 0.03:
                last_detect = now
                try:
                    if self._snapshot.is_set():
                        self._snapshot.clear()
                        self._submit(frame, (0, 0, frame.shape[1], frame.shape[0]), snapshot=True)
                    elif self.translating:
                        x, y, w, h = self._region_rect(frame)
                        if self._detector.update(frame[y : y + h, x : x + w], now):
                            self._submit(frame, (x, y, w, h), snapshot=False)
                except Exception as ex:
                    log.exception("Change detection failed")
                    self.status.emit(f"Processing error: {ex}")
            time.sleep(min(0.01, interval / 4))  # cheap when idle: a lock and two comparisons

    def _submit(self, frame: np.ndarray, rect: tuple[int, int, int, int], snapshot: bool) -> None:
        self._busy = True
        try:
            self._ocr_worker.submit(self._run_process, frame, rect, snapshot)
        except RuntimeError:  # worker already shut down (pipeline stopping)
            self._busy = False

    def _run_process(self, frame: np.ndarray, rect: tuple[int, int, int, int], snapshot: bool) -> None:
        try:
            self._process(frame, rect, snapshot)
        except Exception as ex:
            log.exception("Processing failed")
            self.status.emit(f"Processing error: {ex}")
        finally:
            self._busy = False

    def _process(self, frame: np.ndarray, rect: tuple[int, int, int, int], snapshot: bool) -> None:
        x0, y0, w, h = rect
        t = time.perf_counter()
        lines = self.ocr.read(frame[y0 : y0 + h, x0 : x0 + w], thorough=snapshot)
        ocr_ms = (time.perf_counter() - t) * 1000
        min_score = 0.5 if (snapshot or self.mode == "story") else 0.65
        lines = drop_furigana([l for l in lines if l.score >= min_score])
        lines = drop_ignored(lines, self.ignore_patterns)
        if self.mode == "story" and not snapshot:
            lines = self._static.filter(lines)  # buttons/labels that never change between reads
        elif self.mode == "battle" and not snapshot:
            lines = drop_noise(lines)
        joiner = joiner_for(self.source_lang)

        if self.mode == "story" and not snapshot:
            blocks = [TextBlock(lines, joiner)] if lines else []
        else:
            blocks = group_lines(lines)
            for b in blocks:
                b.joiner = joiner
        blocks = [b for b in blocks if is_translatable(b.text, self.source_lang)]
        if self.reading_order:
            blocks = reading_order(blocks)

        self.status.emit(f"OCR {ocr_ms:.0f} ms — {len(blocks)} text block(s)")
        if not blocks:
            if self.mode == "story" and not snapshot:
                self._last_story_text = ""
            self.boxes_ready.emit([], frame if snapshot else None)
            return

        now = time.monotonic()
        self._recent = {k: v for k, v in self._recent.items() if now - v < 15}
        items: list[DetectedText] = []
        for num, block in enumerate(blocks, start=1):
            bx, by, bw, bh = block.rect
            key = normalize(block.text)
            if snapshot:
                new = True
            elif self.mode == "story":
                new = not is_similar(key, self._last_story_text)
                self._last_story_text = key
            else:
                new = not any(is_similar(key, k) for k in self._recent)
                self._recent[key] = now
            items.append(
                DetectedText(next(self._ids), num, (x0 + bx, y0 + by, bw, bh), block.text, color_for(num), new)
            )

        if snapshot or any(it.new for it in items):
            batch = next(self._batches)
            for it in items:
                it.batch = batch

        self.boxes_ready.emit(items, frame if snapshot else None)
        src, dst = self.source_lang, self.target_lang
        pending: list[DetectedText] = []
        for item in items:
            if not item.new:
                continue
            self.message_added.emit(item, snapshot)
            cached = self.cache.get(item.text, src, dst)
            if cached is not None:
                self.translation_ready.emit(item.msg_id, cached, False)
            else:
                pending.append(item)
        if pending:
            self._pool.submit(self._translate, pending, src, dst)

    def _translate(self, items: list[DetectedText], source: str, target: str) -> None:
        """Translate all new texts of one frame in a single request."""
        try:
            results = translate_many(self.translator, [i.text for i in items], source, target)
        except TranslationError as ex:
            for item in items:
                self.translation_ready.emit(item.msg_id, f"Translation failed: {ex}", True)
            return
        for item, result in zip(items, results):
            self.cache.put(item.text, source, target, result)
            self.translation_ready.emit(item.msg_id, result, False)
