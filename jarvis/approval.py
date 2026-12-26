"""Desktop approval prompt for actions that are not on the auto-run allowlist."""

from __future__ import annotations

import ctypes
import json
import sys
import threading
from typing import Any

_TITLE = "Jarvis - Approve action"
_MB_YESNO = 0x00000004
_MB_ICONQUESTION = 0x00000020
_MB_SETFOREGROUND = 0x00010000
_MB_TOPMOST = 0x00040000
_WM_CLOSE = 0x0010
_IDYES = 6


class Approver:
    """Presents exact tool arguments to the user; defaults to deny on timeout."""

    def approve(self, tool_name: str, args: dict[str, Any], reason: str,
                cfg: dict[str, Any]) -> bool:
        settings = cfg.get("approval", {})
        timeout = float(settings.get("timeout_seconds", 45))
        default_deny = str(settings.get("default_on_timeout", "deny")).lower() != "allow"
        pretty_args = json.dumps(args, ensure_ascii=False, indent=2)
        if len(pretty_args) > 900:
            pretty_args = pretty_args[:900] + "\n... (truncated)"
        message = (
            f"Jarvis wants to run: {tool_name}\n\n"
            f"Reason: {reason}\n\n"
            f"Arguments:\n{pretty_args}\n\n"
            "Approve this exact action? (No / timeout = Deny)"
        )

        if sys.platform != "win32":
            try:
                return input(f"{message}\n[y/N] > ").strip().lower() in ("y", "yes")
            except (EOFError, KeyboardInterrupt):
                return False

        return self._win32_dialog(message, _TITLE, timeout, default_deny)

    @staticmethod
    def _win32_dialog(message: str, title: str, timeout: float, default_deny: bool) -> bool:
        user32 = ctypes.windll.user32
        result: dict[str, int] = {}

        def show() -> None:
            try:
                result["answer"] = user32.MessageBoxW(
                    0, message, title,
                    _MB_YESNO | _MB_ICONQUESTION | _MB_SETFOREGROUND | _MB_TOPMOST,
                )
            except Exception:
                result["answer"] = 0
            finally:
                done.set()

        done = threading.Event()
        threading.Thread(target=show, daemon=True).start()
        if done.wait(timeout=timeout):
            return result.get("answer") == _IDYES
        # Time out: close the dialog if it is still open, and deny by default.
        hwnd = user32.FindWindowW(None, title)
        if hwnd:
            user32.PostMessageW(hwnd, _WM_CLOSE, 0, 0)
        return not default_deny
