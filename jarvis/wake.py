"""Hands-free global hotkey on Windows (no extra dependencies)."""

from __future__ import annotations

import ctypes
import ctypes.wintypes
import sys
import threading
from typing import Callable

WM_HOTKEY = 0x0312
WM_QUIT = 0x0012
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

_SPECIAL_VK = {
    "space": 0x20, "enter": 0x0D, "tab": 0x09, "esc": 0x1B,
    "f1": 0x70, "f2": 0x71, "f3": 0x72, "f4": 0x73,
    "f5": 0x74, "f6": 0x75, "f7": 0x76, "f8": 0x77,
    "f9": 0x78, "f10": 0x79, "f11": 0x7A, "f12": 0x7B,
}


def parse_hotkey(combo: str) -> tuple[int, int]:
    parts = [p.strip().lower() for p in combo.split("+") if p.strip()]
    mods, key = 0, ""
    for part in parts:
        if part in ("ctrl", "control"):
            mods |= MOD_CONTROL
        elif part == "alt":
            mods |= MOD_ALT
        elif part == "shift":
            mods |= MOD_SHIFT
        elif part in ("win", "super", "meta"):
            mods |= MOD_WIN
        else:
            key = part
    if not key:
        raise ValueError(f"Hotkey needs a non-modifier key: {combo!r}")
    vk = _SPECIAL_VK.get(key, ord(key.upper()) if len(key) == 1 else 0)
    if not vk:
        raise ValueError(f"Unsupported hotkey key: {key!r}")
    return mods | MOD_NOREPEAT, vk


class GlobalHotkey:
    """Registers a Win32 global hotkey on a dedicated message-loop thread."""

    def __init__(self, combo: str, callback: Callable[[], None]) -> None:
        self.combo = combo
        self.callback = callback
        self._thread: threading.Thread | None = None
        self._tid: int | None = None

    def start(self) -> bool:
        if sys.platform != "win32":
            print(f"[hotkey] global hotkeys require Windows ({self.combo} disabled)")
            return False
        mods, vk = parse_hotkey(self.combo)
        ready = threading.Event()

        def run() -> None:
            user32 = ctypes.windll.user32
            self._tid = kernel32.GetCurrentThreadId()
            if not user32.RegisterHotKey(None, 1, mods, vk):
                print(f"[hotkey] failed to register {self.combo}")
                ready.set()
                return
            ready.set()
            msg = ctypes.wintypes.MSG()
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == WM_HOTKEY and msg.wParam == 1:
                    threading.Thread(target=self.callback, daemon=True).start()
            user32.UnregisterHotKey(None, 1)

        kernel32 = ctypes.windll.kernel32
        self._thread = threading.Thread(target=run, daemon=True, name="jarvis-hotkey")
        self._thread.start()
        ready.wait(timeout=3)
        print(f"[hotkey] {self.combo} active")
        return self._tid is not None

    def stop(self) -> None:
        if self._tid and sys.platform == "win32":
            ctypes.windll.user32.PostThreadMessageW(self._tid, WM_QUIT, 0, 0)
