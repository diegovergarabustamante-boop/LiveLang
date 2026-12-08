"""Window enumeration and capture through Windows Graphics Capture (works for covered windows)."""
from __future__ import annotations

import ctypes
import logging
import os
import threading
import time
from dataclasses import dataclass
from ctypes import wintypes

import numpy as np
import win32api
import win32con
import win32gui
import win32process

log = logging.getLogger(__name__)

_DWMWA_CLOAKED = 14


@dataclass
class WindowInfo:
    hwnd: int
    title: str
    process: str

    def label(self) -> str:
        return f"{self.title}  —  {self.process}" if self.process else self.title


def _is_cloaked(hwnd: int) -> bool:
    cloaked = wintypes.DWORD()
    res = ctypes.windll.dwmapi.DwmGetWindowAttribute(
        wintypes.HWND(hwnd), _DWMWA_CLOAKED, ctypes.byref(cloaked), ctypes.sizeof(cloaked)
    )
    return res == 0 and cloaked.value != 0


def _process_name(hwnd: int) -> str:
    try:
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        h = win32api.OpenProcess(win32con.PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        try:
            return os.path.basename(win32process.GetModuleFileNameEx(h, None))
        finally:
            win32api.CloseHandle(h)
    except Exception:
        return ""


def list_windows(exclude_pid: int | None = None) -> list[WindowInfo]:
    """Top-level, visible, titled windows that the user could want to capture."""
    out: list[WindowInfo] = []

    def cb(hwnd, _):
        if not win32gui.IsWindowVisible(hwnd) or win32gui.GetWindow(hwnd, win32con.GW_OWNER):
            return True
        title = win32gui.GetWindowText(hwnd).strip()
        if not title or _is_cloaked(hwnd):
            return True
        if win32gui.GetWindowLong(hwnd, win32con.GWL_EXSTYLE) & win32con.WS_EX_TOOLWINDOW:
            return True
        if exclude_pid is not None and win32process.GetWindowThreadProcessId(hwnd)[1] == exclude_pid:
            return True
        out.append(WindowInfo(hwnd, title, _process_name(hwnd)))
        return True

    win32gui.EnumWindows(cb, None)
    return sorted(out, key=lambda w: w.title.lower())


_DWMWA_EXTENDED_FRAME_BOUNDS = 9


def _client_crop(hwnd: int, frame_w: int, frame_h: int) -> tuple[int, int, int, int] | None:
    """Where the client area (no title bar / borders) sits inside a captured window frame."""
    try:
        rect = wintypes.RECT()
        if ctypes.windll.dwmapi.DwmGetWindowAttribute(
            wintypes.HWND(hwnd), _DWMWA_EXTENDED_FRAME_BOUNDS, ctypes.byref(rect), ctypes.sizeof(rect)
        ):
            return None
        if (rect.right - rect.left, rect.bottom - rect.top) != (frame_w, frame_h):
            return None  # frame is scaled or in another coordinate space: don't guess
        cx, cy = win32gui.ClientToScreen(hwnd, (0, 0))
        _, _, cw, ch = win32gui.GetClientRect(hwnd)
        x, y = cx - rect.left, cy - rect.top
        if cw <= 0 or ch <= 0 or x < 0 or y < 0 or x + cw > frame_w or y + ch > frame_h:
            return None
        return x, y, cw, ch
    except Exception:
        return None


class WindowSource:
    """Captures one window in a background thread; `latest()` returns the newest BGR frame."""

    def __init__(self, hwnd: int, max_fps: int = 15):
        from windows_capture import WindowsCapture

        self.hwnd = hwnd
        self._lock = threading.Lock()
        self._frame: np.ndarray | None = None
        self._frame_time = 0.0
        self.closed = False
        self.error: str | None = None

        cap = WindowsCapture(
            cursor_capture=False,
            draw_border=False,
            minimum_update_interval=max(1, 1000 // max_fps),
            window_hwnd=hwnd,
        )

        @cap.event
        def on_frame_arrived(frame, control):
            buf = frame.frame_buffer
            crop = _client_crop(hwnd, buf.shape[1], buf.shape[0])
            if crop is not None:
                x, y, w, h = crop
                buf = buf[y : y + h, x : x + w]
            bgr = np.ascontiguousarray(buf[:, :, :3])  # copy: native buffer is reused
            with self._lock:
                self._frame = bgr
                self._frame_time = time.monotonic()

        @cap.event
        def on_closed():
            self.closed = True

        try:
            self._control = cap.start_free_threaded()
        except Exception as ex:
            self._control = None
            self.closed = True
            self.error = str(ex)
            log.error("Capture failed to start: %s", ex)

    def latest(self) -> tuple[np.ndarray | None, float]:
        with self._lock:
            return self._frame, self._frame_time

    def stop(self) -> None:
        if self._control is not None:
            try:
                self._control.stop()
            except Exception:
                pass
            self._control = None
        self.closed = True
