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
    """Drops lines that keep showing up at the same position (buttons, HUD labels).

    A dialogue line changes between reads while a "skip" or "auto" button never does, even
    if OCR flickers on it ("SKIP" / "SKIPW"). A line becomes "static" once similar text was
    seen at the same spot in `after` reads; the streak survives `tolerance` missed reads and
    is reset when different text takes the spot (a new speaker name, a new sentence).
    """

    def __init__(self, after: int = 5, tolerance: int = 4, similarity: float = 0.5):
        self.after = after
        self.tolerance = tolerance
        self.similarity = similarity
        self._tracks: list[dict] = []

    def reset(self) -> None:
        self._tracks.clear()

    @staticmethod
    def _same_spot(t: dict, l: TextLine) -> bool:
        tol = max(10, 0.2 * l.h)
        return abs(t["x"] - l.x) <= tol and abs(t["y"] - l.y) <= tol and abs(t["w"] - l.w) <= max(20, 0.25 * l.w)

    def filter(self, lines: list[TextLine]) -> list[TextLine]:
        matched: set[int] = set()
        keep: list[TextLine] = []
        for l in lines:
            text = "".join(l.text.split())
            track = next(
                (
                    t
                    for t in self._tracks
                    if id(t) not in matched and self._same_spot(t, l) and is_similar(t["text"], text, self.similarity)
                ),
                None,
            )
            if track is None:
                track = {"count": 0}
                self._tracks.append(track)
            track.update(x=l.x, y=l.y, w=l.w, text=text, miss=0, count=track["count"] + 1)
            matched.add(id(track))
            if track["count"] < self.after:
                keep.append(l)
        for t in self._tracks:
            if id(t) not in matched:
                t["miss"] = t.get("miss", 0) + 1
        self._tracks = [t for t in self._tracks if t.get("miss", 0) <= self.tolerance]
        return keep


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
