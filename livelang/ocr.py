"""Text detection + recognition, and grouping of detected lines into text blocks."""
from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass
from typing import Protocol

import cv2
import numpy as np

log = logging.getLogger(__name__)


@dataclass
class TextLine:
    x: int
    y: int
    w: int
    h: int
    text: str
    score: float

    @property
    def x2(self) -> int:
        return self.x + self.w

    @property
    def y2(self) -> int:
        return self.y + self.h


@dataclass
class TextBlock:
    """One or more lines that belong together (a paragraph, a label...)."""
    lines: list[TextLine]
    joiner: str = ""

    @property
    def rect(self) -> tuple[int, int, int, int]:
        x = min(l.x for l in self.lines)
        y = min(l.y for l in self.lines)
        return x, y, max(l.x2 for l in self.lines) - x, max(l.y2 for l in self.lines) - y

    def ordered(self) -> list[TextLine]:
        """Reading order: cluster lines into rows by vertical center, then left→right."""
        rows: list[list[TextLine]] = []
        for l in sorted(self.lines, key=lambda l: l.y + l.h / 2):
            c = l.y + l.h / 2
            if rows:
                r = rows[-1]
                rc = sum(x.y + x.h / 2 for x in r) / len(r)
                if abs(c - rc) < min(l.h, min(x.h for x in r)) * 0.5:
                    r.append(l)
                    continue
            rows.append([l])
        return [l for r in rows for l in sorted(r, key=lambda l: l.x)]

    @property
    def text(self) -> str:
        out = ""
        for l in self.ordered():
            if out:
                # Never glue two Latin words together, even when the language joins lines without spaces.
                latin = out[-1].isascii() and out[-1].isalnum() and l.text[0].isascii() and l.text[0].isalnum()
                out += " " if latin else self.joiner
            out += l.text
        return out


class OcrEngine(Protocol):
    def read(self, img_bgr: np.ndarray, thorough: bool = False) -> list[TextLine]: ...


_REC_WIDTH_BUCKET = 160


def _patch_rec_width_buckets() -> None:
    """Round the recognizer's input width up to fixed buckets.

    GPU runtimes (DirectML especially) re-optimize the graph for every new input shape,
    which costs ~1 s each time. Text crops have arbitrary widths, so without buckets
    almost every frame would hit a new shape. With buckets the set of shapes is small
    and each is compiled once.
    """
    from rapidocr.ch_ppocr_rec.main import TextRecognizer

    if getattr(TextRecognizer, "_livelang_bucketed", False):
        return
    original = TextRecognizer.resize_norm_img

    def resize_norm_img(self, img, max_wh_ratio):
        h = self.rec_image_shape[1]
        width = -(-int(h * max_wh_ratio) // _REC_WIDTH_BUCKET) * _REC_WIDTH_BUCKET
        return original(self, img, width / h)

    TextRecognizer.resize_norm_img = resize_norm_img
    TextRecognizer._livelang_bucketed = True


class RapidOcrEngine:
    """PaddleOCR models through RapidOCR / ONNX Runtime.

    The default Chinese PP-OCR model also reads Japanese kana/kanji and Latin text well,
    so it is used for ja/zh/en alike.
    """

    def __init__(self, provider: str = "CPUExecutionProvider"):
        self.provider = provider
        self._fast = self._build(thorough=False)
        self._thorough = None

    def _build(self, thorough: bool):
        from rapidocr import RapidOCR

        _patch_rec_width_buckets()
        params = {
            "Global.log_level": "error",
            "EngineConfig.onnxruntime.use_dml": self.provider == "DmlExecutionProvider",
            "EngineConfig.onnxruntime.use_cuda": self.provider == "CUDAExecutionProvider",
            # Fast pass: never upscale big frames. Thorough pass: upscale so small text is readable.
            "Det.limit_type": "min" if thorough else "max",
            "Det.limit_side_len": 1080 if thorough else 1280,
        }
        return RapidOCR(params=params)

    def read(self, img_bgr: np.ndarray, thorough: bool = False) -> list[TextLine]:
        if img_bgr.size == 0 or min(img_bgr.shape[:2]) < 8:
            return []
        if thorough and self._thorough is None:
            self._thorough = self._build(thorough=True)
        engine = self._thorough if thorough else self._fast
        res = engine(img_bgr)
        if res.boxes is None or res.txts is None:
            return []
        lines = []
        for poly, txt, score in zip(res.boxes, res.txts, res.scores):
            xs, ys = poly[:, 0], poly[:, 1]
            x, y = int(xs.min()), int(ys.min())
            lines.append(TextLine(x, y, int(xs.max()) - x, int(ys.max()) - y, txt.strip(), float(score)))
        return [l for l in lines if l.text]


def benchmark_providers(providers: list[str]) -> dict[str, float]:
    """Time each provider on synthetic text images. Returns ms per run (inf if it failed).

    Text lengths vary between images (like real frames do), so a runtime that is only fast
    for a repeated identical input doesn't win unfairly.
    """
    words = "the quick brown fox jumps over lazy dog LiveLang 12345 translate".split()
    images = []
    for k in range(8):
        img = np.full((360, 960, 3), 255, np.uint8)
        for i in range(4):
            s = " ".join(words[(k + i + j) % len(words)] for j in range(1 + (k * 3 + i * 5) % 6))
            cv2.putText(img, s, (20, 60 + i * 80), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (0, 0, 0), 2)
        images.append(img)
    out = {}
    for p in providers:
        try:
            eng = RapidOcrEngine(p)
            for img in images[:3]:  # warm-up (session init, kernel compilation)
                eng.read(img)
            t = time.perf_counter()
            for img in images[3:]:
                eng.read(img)
            out[p] = (time.perf_counter() - t) / len(images[3:]) * 1000
        except Exception as ex:  # a broken GPU runtime must never stop the app
            log.warning("OCR provider %s failed: %s", p, ex)
            out[p] = float("inf")
    return out


# ---------------------------------------------------------------- post-processing

_KANA_ONLY = re.compile(r"^[぀-ヿー・]+$")
_HAS_WORD = re.compile(r"[A-Za-z぀-ヿ㐀-鿿가-힯À-ɏЀ-ӿ]")


def drop_furigana(lines: list[TextLine]) -> list[TextLine]:
    """Drop small kana-only lines sitting right above a clearly bigger line (ruby text)."""
    keep = []
    for a in lines:
        is_ruby = False
        if _KANA_ONLY.match(a.text):
            for b in lines:
                if b is a or b.h < a.h * 1.6:
                    continue
                overlap = min(a.x2, b.x2) - max(a.x, b.x)
                gap = b.y - a.y2
                if overlap > a.w * 0.5 and -a.h * 0.5 <= gap <= b.h * 0.4:
                    is_ruby = True
                    break
        if not is_ruby:
            keep.append(a)
    return keep


def group_lines(lines: list[TextLine]) -> list[TextBlock]:
    """Merge lines that form a paragraph: similar height, overlapping horizontally, small vertical gap."""
    n = len(lines)
    parent = list(range(n))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i in range(n):
        for j in range(i + 1, n):
            a, b = lines[i], lines[j]
            if max(a.h, b.h) > 1.5 * min(a.h, b.h):
                continue
            h = (a.h + b.h) / 2
            top, bottom = (a, b) if a.y <= b.y else (b, a)
            gap = bottom.y - top.y2
            if gap > h * 0.6 or gap < -h * 0.5:
                continue
            # Only a long line wraps into a next one; short stacked labels (HUD) stay separate.
            if top.w < h * 5:
                continue
            # Paragraph lines share a left edge or overlap substantially.
            overlap = min(a.x2, b.x2) - max(a.x, b.x)
            if abs(a.x - b.x) < h * 1.5 or overlap > 0.5 * min(a.w, b.w):
                parent[find(i)] = find(j)

    groups: dict[int, list[TextLine]] = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(lines[i])
    blocks = [TextBlock(g) for g in groups.values()]
    blocks.sort(key=lambda b: (b.rect[1] // 20, b.rect[0]))  # reading order: top→bottom, left→right
    return blocks


def reading_order(blocks: list[TextBlock]) -> list[TextBlock]:
    """Sort blocks by height first (top row = first), then left→right within a row.

    Blocks belong to the same row when they overlap vertically by at least half of the
    smaller one's height, measured against the topmost block of that row (so a long chain
    of slightly staggered blocks can't merge two distinct rows).
    """
    rows: list[list[TextBlock]] = []
    for b in sorted(blocks, key=lambda b: (b.rect[1], b.rect[0])):
        _, y, _, h = b.rect
        if rows:
            _, ry, _, rh = rows[-1][0].rect
            overlap = min(y + h, ry + rh) - max(y, ry)
            if overlap >= 0.5 * min(h, rh):
                rows[-1].append(b)
                continue
        rows.append([b])
    return [b for r in rows for b in sorted(r, key=lambda b: (b.rect[0], b.rect[1]))]


_SCRIPT = {
    "ja": re.compile(r"[぀-ヿ㐀-鿿]"),
    "zh-CN": re.compile(r"[㐀-鿿]"),
    "zh-TW": re.compile(r"[㐀-鿿]"),
    "ko": re.compile(r"[가-힯]"),
    "ru": re.compile(r"[Ѐ-ӿ]"),
}


def is_translatable(text: str, source_lang: str = "auto") -> bool:
    """Skip pure numbers / symbols ("3,600,806", "70%", "1/1").

    When the source language has its own script (Japanese, Chinese, Korean...), text without
    any character of that script ("HP", "BATTLE", "Lv.120") is UI in another language: skip it.
    """
    script = _SCRIPT.get(source_lang)
    if script is not None:
        return bool(script.search(text))
    return bool(_HAS_WORD.search(text))


def joiner_for(lang: str) -> str:
    return "" if lang in ("ja", "zh", "zh-CN", "zh-TW") else " "
