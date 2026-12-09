"""Generic, app-agnostic filters for OCR output.

Nothing here knows about any particular game: static interface chrome is detected by
*behaviour* (same text at the same place across many consecutive reads while the rest of the
screen changes), and anything app-specific comes from the profile's `ignore_patterns`.
"""
from __future__ import annotations

import re
from difflib import SequenceMatcher

from .ocr import TextLine


class StaticTextFilter:
    """Drops lines that keep showing up unchanged at the same position (buttons, HUD labels).

    A dialogue line changes between reads while "SKIP", "AUTO" or a menu button never does.
    A line becomes "static" once it was seen at the same spot in `after` consecutive reads;
    it is released as soon as it disappears or changes.
    """

    def __init__(self, after: int = 6, grid: int = 12):
        self.after = after
        self.grid = grid
        self._seen: dict[tuple[str, int, int], int] = {}

    def reset(self) -> None:
        self._seen.clear()

    def _key(self, l: TextLine) -> tuple[str, int, int]:
        return "".join(l.text.split()), round(l.x / self.grid), round(l.y / self.grid)

    def filter(self, lines: list[TextLine]) -> list[TextLine]:
        keys = [self._key(l) for l in lines]
        counts = {k: self._seen.get(k, 0) + 1 for k in keys}
        self._seen = counts  # anything not present this time is forgotten
        return [l for l, k in zip(lines, keys) if counts[k] < self.after]


def drop_ignored(lines: list[TextLine], patterns: list[re.Pattern]) -> list[TextLine]:
    """Remove lines matching any of the profile's ignore patterns (regex, searched in the line)."""
    if not patterns:
        return lines
    return [l for l in lines if not any(p.search(l.text) for p in patterns)]


def compile_patterns(patterns: list[str]) -> list[re.Pattern]:
    out = []
    for p in patterns:
        try:
            out.append(re.compile(p))
        except re.error:
            pass  # a bad user pattern must never break the pipeline
    return out


def drop_noise(lines: list[TextLine], min_score_single: float = 0.9) -> list[TextLine]:
    """Isolated single glyphs are almost always icons misread as text; keep only confident ones."""
    return [l for l in lines if len(l.text.strip()) > 1 or l.score >= min_score_single]


def is_similar(a: str, b: str, threshold: float = 0.85) -> bool:
    """Fuzzy equality, so OCR flicker ("チャージ" vs "チャ-ジ") doesn't create new chat messages."""
    if a == b:
        return True
    if abs(len(a) - len(b)) > max(2, 0.2 * max(len(a), len(b))):
        return False
    return SequenceMatcher(None, a, b).ratio() >= threshold
