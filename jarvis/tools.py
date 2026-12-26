"""Selective tool registry. The model can only call these functions, and every
call passes through allowlist validation + approval before execution."""

from __future__ import annotations

import csv
import ctypes
import io
import os
import re
import subprocess
import sys
import webbrowser
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, unquote, urlsplit

from .approval import Approver
from .audit import AuditLog
from .permissions import DeniedError, decide, validate_app, validate_command, validate_path, validate_url

MAX_OUTPUT = 6000
MAX_FILE_BYTES = 2 * 1024 * 1024


TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "list_directory",
            "description": "List files and folders inside an allowlisted folder.",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string", "description": "Absolute path inside an allowlisted folder"}},
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Read a text file from an allowlisted folder.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Absolute file path inside an allowlisted folder"},
                    "max_chars": {"type": "integer", "description": "Max characters to return (default 8000)"},
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "write_file",
            "description": "Create, overwrite, or append to a file inside an allowlisted folder. Requires approval.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Absolute file path inside an allowlisted folder"},
                    "content": {"type": "string", "description": "Text to write"},
                    "mode": {"type": "string", "enum": ["overwrite", "append"], "description": "Default overwrite"},
                },
                "required": ["path", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_apps",
            "description": "Show app aliases that Jarvis is allowed to launch or close.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "launch_app",
            "description": "Launch an app by its allowlisted alias.",
            "parameters": {
                "type": "object",
                "properties": {"name": {"type": "string", "description": "App alias, e.g. notepad, calculator, edge"}},
                "required": ["name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "close_app",
            "description": "Close running processes for an allowlisted app. Requires approval.",
            "parameters": {
                "type": "object",
                "properties": {"name": {"type": "string", "description": "Allowlisted app alias or executable name"}},
                "required": ["name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "audio_control",
            "description": "Adjust system volume: up, down, mute, or set an exact level (0-100).",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["up", "down", "mute", "set"]},
                    "level": {"type": "integer", "description": "0-100, required when action is 'set'"},
                },
                "required": ["action"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "display_control",
            "description": "Change display brightness (up/down) or lock/sleep the PC. lock and sleep require approval.",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["brightness_up", "brightness_down", "lock", "sleep"]},
                },
                "required": ["action"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "web_search",
            "description": "Search the web and return a short list of results (requires internet).",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string", "description": "Search query"}},
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "open_url",
            "description": "Open an http/https URL in the default browser.",
            "parameters": {
                "type": "object",
                "properties": {"url": {"type": "string", "description": "Full http or https URL"}},
                "required": ["url"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_command",
            "description": "Run a PowerShell command that is explicitly in the allowlist. Non-read-only commands require approval.",
            "parameters": {
                "type": "object",
                "properties": {"command": {"type": "string", "description": "Exact allowlisted PowerShell command"}},
                "required": ["command"],
            },
        },
    },
]


class _DDGParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.results: list[tuple[str, str]] = []
        self._in_title = False
        self._href = ""
        self._title = ""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr = dict(attrs)
        cls = attr.get("class") or ""
        if tag == "a" and "result__a" in cls:
            self._in_title = True
            self._href = attr.get("href") or ""
            self._title = ""

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self._title += data

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._in_title:
            self._in_title = False
            link = self._href
            if "uddg=" in link:
                link = unquote(parse_qs(urlsplit(link).query).get("uddg", [link])[0])
            if self._title.strip() and link.startswith("http"):
                self.results.append((self._title.strip(), link))


class ToolDispatcher:
    def __init__(self, cfg: dict[str, Any], approver: Approver, audit: AuditLog) -> None:
        self.cfg = cfg
        self.approver = approver
        self.audit = audit
        self.handlers: dict[str, Callable[[dict[str, Any]], str]] = {
            "list_directory": self._list_directory,
            "read_file": self._read_file,
            "write_file": self._write_file,
            "list_apps": self._list_apps,
            "launch_app": self._launch_app,
            "close_app": self._close_app,
            "audio_control": self._audio_control,
            "display_control": self._display_control,
            "web_search": self._web_search,
            "open_url": self._open_url,
            "run_command": self._run_command,
        }

    def execute(self, tool_name: str, args: dict[str, Any]) -> str:
        args = args or {}
        if tool_name not in self.handlers:
            self.audit.record(tool_name, args, "deny", "unknown tool", "denied")
            return f"DENIED: unknown tool {tool_name!r}"
        decision, reason = decide(tool_name, args, self.cfg)
        self.audit.record(tool_name, args, decision, reason)
        if decision == "deny":
            return f"DENIED: {reason}"
        if decision == "ask" and not self.approver.approve(tool_name, args, reason, self.cfg):
            self.audit.record(tool_name, args, "ask", reason, "user_denied")
            return "DENIED: user declined this action."
        try:
            result = self.handlers[tool_name](args)
        except DeniedError as exc:
            self.audit.record(tool_name, args, decision, reason, f"denied: {exc}")
            return f"DENIED: {exc}"
        except Exception as exc:
            self.audit.record(tool_name, args, decision, reason, f"error: {exc}")
            return f"TOOL ERROR: {type(exc).__name__}: {exc}"
        self.audit.record(tool_name, args, decision, reason, "ok")
        return str(result)[:MAX_OUTPUT]

    # ---- files ----
    def _list_directory(self, args: dict[str, Any]) -> str:
        roots = self.cfg.get("allowlists", {}).get("folders", [])
        default = roots[0] if roots else str(Path.home())
        path = validate_path(args.get("path", default), roots, allow_root=True)
        if not path.is_dir():
            return f"Not a directory: {path}"
        items = sorted(path.iterdir(), key=lambda p: p.name.casefold())[:100]
        lines = [f"{'DIR ' if p.is_dir() else 'FILE'} {p.name}" for p in items]
        return "\n".join(lines) or "(empty directory)"

    def _read_file(self, args: dict[str, Any]) -> str:
        path = validate_path(args.get("path", ""), self.cfg.get("allowlists", {}).get("folders", []))
        if not path.is_file():
            return f"File not found: {path}"
        if path.stat().st_size > MAX_FILE_BYTES:
            return "File exceeds the 2 MB read limit"
        max_chars = max(1, min(int(args.get("max_chars", 8000)), 20000))
        return path.read_text(encoding="utf-8", errors="replace")[:max_chars]

    def _write_file(self, args: dict[str, Any]) -> str:
        path = validate_path(args.get("path", ""), self.cfg.get("allowlists", {}).get("folders", []))
        content = str(args.get("content", ""))
        mode = str(args.get("mode", "overwrite")).lower()
        path.parent.mkdir(parents=True, exist_ok=True)
        if mode == "append":
            with path.open("a", encoding="utf-8") as fh:
                fh.write(content)
            return f"Appended {len(content)} characters to {path}"
        path.write_text(content, encoding="utf-8")
        return f"Wrote {len(content)} characters to {path}"

    # ---- apps ----
    def _list_apps(self, _args: dict[str, Any]) -> str:
        apps = self.cfg.get("allowlists", {}).get("apps", {})
        lines = [f"{alias} -> {exe}" for alias, exe in sorted(apps.items())]
        return "Allowlisted apps:\n" + "\n".join(lines)

    def _launch_app(self, args: dict[str, Any]) -> str:
        apps = self.cfg.get("allowlists", {}).get("apps", {})
        target = os.path.expandvars(validate_app(args.get("name", ""), apps))
        if target.lower().endswith(".exe"):
            subprocess.Popen([target], shell=False)
        else:
            os.startfile(target)  # type: ignore[attr-defined]
        return f"Launched {target}"

    @staticmethod
    def _running_processes() -> list[tuple[str, str]]:
        if sys.platform != "win32":
            return []
        out = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True,
                             text=True, timeout=15, shell=False).stdout
        rows = []
        for row in csv.reader(io.StringIO(out)):
            if len(row) >= 2:
                rows.append((row[0], row[1]))
        return rows

    def _close_app(self, args: dict[str, Any]) -> str:
        apps = self.cfg.get("allowlists", {}).get("apps", {})
        target = os.path.expandvars(validate_app(args.get("name", ""), apps))
        image = Path(target).name.casefold()
        pids = [pid for name, pid in self._running_processes() if name.casefold() == image]
        if not pids:
            return f"No running processes found for {image}"
        for pid in pids:
            subprocess.run(["taskkill", "/PID", pid, "/F"], capture_output=True,
                           text=True, timeout=15, shell=False)
        return f"Closed {len(pids)} process(es) for {image}"

    # ---- system controls ----
    def _audio_control(self, args: dict[str, Any]) -> str:
        if sys.platform != "win32":
            return "Audio control is Windows-only"
        action = str(args.get("action", "")).lower()
        user32 = ctypes.windll.user32
        hwnd_broadcast, wm_appcommand = 0xFFFF, 0x0319
        if action in ("up", "down", "mute"):
            cmd = {"up": 10, "down": 9, "mute": 8}[action]  # APPCOMMAND_VOLUME_*
            user32.SendMessageW(hwnd_broadcast, wm_appcommand, 0, cmd << 16)
            return f"Volume {action} applied"
        if action == "set":
            level = args.get("level")
            if level is None or not isinstance(level, int) or not 0 <= level <= 100:
                return "set requires an integer level between 0 and 100"
            try:
                from comtypes import CLSCTX_ALL
                from pycaw.pycaw import AudioUtilities, IEndpointVolume
                devices = AudioUtilities.GetSpeakers()
                interface = devices.Activate(IEndpointVolume._iid_, CLSCTX_ALL, None)
                volume = interface.QueryInterface(IEndpointVolume)
                volume.SetMasterVolumeLevelScalar(level / 100.0, None)
                return f"Volume set to {level}%"
            except ImportError:
                return "For exact volume levels, install pycaw (pip install pycaw); up/down/mute work without it"
        return "Unknown audio action"

    def _display_control(self, args: dict[str, Any]) -> str:
        if sys.platform != "win32":
            return "Display control is Windows-only"
        action = str(args.get("action", "")).lower()
        if action in ("brightness_up", "brightness_down"):
            try:
                import screen_brightness_control as sbc
                current = sbc.get_brightness(display=0)
                current = current[0] if isinstance(current, list) else current
                delta = 10 if action.endswith("up") else -10
                new = max(0, min(100, int(current) + delta))
                sbc.set_brightness(new, display=0)
                return f"Brightness set to {new}%"
            except ImportError:
                return "For brightness control, install screen_brightness_control (pip install screen-brightness-control)"
        if action == "lock":
            ctypes.windll.user32.LockWorkStation()
            return "Workstation locked"
        if action == "sleep":
            ctypes.windll.powrprof.SetSuspendState(0, 1, 0)
            return "Sleep requested"
        return "Unknown display action"

    # ---- web ----
    def _web_search(self, args: dict[str, Any]) -> str:
        query = str(args.get("query", "")).strip()
        if not query:
            return "Empty search query"
        try:
            import requests
            resp = requests.get(
                "https://html.duckduckgo.com/html/",
                params={"q": query},
                headers={"User-Agent": "Mozilla/5.0 (Jarvis local assistant)"},
                timeout=10,
            )
            resp.raise_for_status()
        except Exception as exc:
            return f"Web search failed (network or requests unavailable): {exc}"
        parser = _DDGParser()
        parser.feed(resp.text)
        if not parser.results:
            return "No search results returned"
        lines = [f"{i}. {title}\n   {url}" for i, (title, url) in enumerate(parser.results[:5], 1)]
        return "\n".join(lines)

    def _open_url(self, args: dict[str, Any]) -> str:
        url = validate_url(args.get("url", ""), self.cfg.get("allowlists", {}).get("urls", []))
        if sys.platform == "win32":
            os.startfile(url)  # type: ignore[attr-defined]
        else:
            webbrowser.open(url)
        return f"Opened {url}"

    # ---- allowlisted PowerShell ----
    def _run_command(self, args: dict[str, Any]) -> str:
        command = str(args.get("command", ""))
        validate_command(command, self.cfg.get("allowlists", {}).get("commands", []))
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", command],
            capture_output=True, text=True, timeout=30, shell=False,
            encoding="utf-8", errors="replace",
        )
        out = (proc.stdout or "").strip()
        err = (proc.stderr or "").strip()
        combined = out or err or "(no output)"
        if err and out:
            combined += f"\n[stderr] {err}"
        return f"[exit {proc.returncode}]\n{combined}"
