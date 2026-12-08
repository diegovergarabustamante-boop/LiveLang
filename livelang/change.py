"""Cheap change detection so OCR only runs when the watched area changed and settled."""
from __future__ import annotations

import time

import cv2
import numpy as np


def _thumb(img: np.ndarray) -> np.ndarray:
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    h, w = gray.shape
    scale = 160 / max(h, w)
    if scale < 1:
        gray = cv2.resize(gray, (max(1, int(w * scale)), max(1, int(h * scale))), interpolation=cv2.INTER_AREA)
    return gray.astype(np.int16)


def difference(a: np.ndarray, b: np.ndarray) -> float:
    """Fraction of thumbnail pixels that changed noticeably (0..1)."""
    if a.shape != b.shape:
        return 1.0
    return float(np.count_nonzero(np.abs(a - b) > 18)) / a.size


class StabilityDetector:
    """Fires once each time the image changes and then stays still for `settle_s`.

    That is the moment a typewriter animation has finished, so the text is complete.
    `max_wait_s` (optional) also fires while the image keeps changing — needed for
    scenes that never stand still, like battle animations.
    """

    def __init__(self, settle_s: float = 0.35, change_threshold: float = 0.004, max_wait_s: float | None = None):
        self.settle_s = settle_s
        self.change_threshold = change_threshold
        self.max_wait_s = max_wait_s
        self.reset()

    def reset(self) -> None:
        self._prev: np.ndarray | None = None
        self._last_change = 0.0
        self._pending_since: float | None = 0.0  # process the very first frame

    def update(self, img: np.ndarray, now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        thumb = _thumb(img)
        if self._prev is None or difference(self._prev, thumb) > self.change_threshold:
            self._last_change = now
            if self._pending_since is None:
                self._pending_since = now
        self._prev = thumb
        if self._pending_since is None:
            return False
        settled = now - self._last_change >= self.settle_s
        overdue = self.max_wait_s is not None and now - self._pending_since >= self.max_wait_s
        if settled or overdue:
            self._pending_since = None if settled else now
            return True
        return False
