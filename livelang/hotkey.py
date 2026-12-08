"""System-wide hotkey (works while the game window has focus) via RegisterHotKey."""
from __future__ import annotations

import ctypes
import logging
import threading
from ctypes import wintypes
from typing import Callable

import win32con

log = logging.getLogger(__name__)
user32 = ctypes.windll.user32

_MODS = {"ctrl": win32con.MOD_CONTROL, "alt": win32con.MOD_ALT, "shift": win32con.MOD_SHIFT, "win": win32con.MOD_WIN}
_MOD_NOREPEAT = 0x4000


def parse(spec: str) -> tuple[int, int]:
    """'Ctrl+Shift+T' / 'F9' -> (modifiers, virtual key)."""
    mods, vk = 0, None
    for part in (p.strip().lower() for p in spec.split("+")):
        if part in _MODS:
            mods |= _MODS[part]
        elif len(part) == 1 and part.isalnum():
            vk = ord(part.upper())
        elif part.startswith("f") and part[1:].isdigit() and 1 <= int(part[1:]) <= 24:
            vk = win32con.VK_F1 + int(part[1:]) - 1
        else:
            raise ValueError(f"Unknown key: {part!r}")
    if vk is None:
        raise ValueError("Hotkey needs a non-modifier key")
    return mods, vk


class GlobalHotkey:
    def __init__(self, spec: str, callback: Callable[[], None]):
        self.spec = spec
        self.callback = callback
        self.ok = False
        self._thread_id = 0
        self._ready = threading.Event()
        self._thread = threading.Thread(target=self._run, name="hotkey", daemon=True)
        self._thread.start()
        self._ready.wait(2)

    def _run(self) -> None:
        self._thread_id = ctypes.windll.kernel32.GetCurrentThreadId()
        try:
            mods, vk = parse(self.spec)
            self.ok = bool(user32.RegisterHotKey(None, 1, mods | _MOD_NOREPEAT, vk))
        except ValueError as ex:
            log.error("Bad hotkey %s: %s", self.spec, ex)
        self._ready.set()
        if not self.ok:
            return
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == win32con.WM_HOTKEY:
                try:
                    self.callback()
                except Exception:
                    log.exception("Hotkey callback failed")
        user32.UnregisterHotKey(None, 1)

    def close(self) -> None:
        if self._thread_id:
            user32.PostThreadMessageW(self._thread_id, win32con.WM_QUIT, 0, 0)
