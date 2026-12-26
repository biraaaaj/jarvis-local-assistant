"""Allowlist enforcement and risk decisions for every Jarvis tool call.

Nothing here trusts the model: all paths, commands, apps, and URLs are checked
against explicit user-owned allowlists before execution.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

DENY_METACHARS = re.compile(r"[;&|`$<>\r\n\x00]")
_ENCODED_FLAG = re.compile(r"(?i)(?:^|\s)-(?:e|enc|encodedcommand|encodedarguments)\b")


class DeniedError(Exception):
    """Raised when a requested action is outside the configured allowlists."""


def normalize_command(command: str) -> str:
    """Normalize a PowerShell command for exact allowlist matching."""
    return " ".join(command.strip().rstrip(";").split()).casefold()


def validate_command(command: str, allowed: list[str]) -> str:
    """Return the normalized command if it is explicitly allowlisted, else raise."""
    if not isinstance(command, str) or not command.strip():
        raise DeniedError("Empty command")
    if _ENCODED_FLAG.search(command) or DENY_METACHARS.search(command):
        raise DeniedError("Command contains shell-control characters or encoded-command flags")
    norm = normalize_command(command)
    allowed_norms = {normalize_command(c) for c in allowed}
    if norm not in allowed_norms:
        raise DeniedError(f"Command is not in the PowerShell allowlist: {command!r}")
    return norm


def validate_path(raw_path: str | Path, roots: list[str], *, allow_root: bool = False) -> Path:
    """Resolve a path and ensure it stays inside one of the allowlisted folders."""
    if not isinstance(raw_path, str) or not raw_path.strip() or "\x00" in raw_path:
        raise DeniedError("Invalid path")
    candidate = Path(raw_path).expanduser().resolve(strict=False)
    for root in roots:
        base = Path(root).expanduser().resolve(strict=False)
        try:
            rel = candidate.relative_to(base)
        except ValueError:
            continue
        if allow_root or str(rel) not in (".", ""):
            return candidate
    raise DeniedError(f"Path is outside allowlisted folders: {raw_path!r}")


def validate_app(name: str, apps: dict[str, str]) -> str:
    """Return the configured executable for an app alias or exe name, else raise."""
    key = name.strip().casefold()
    for alias, exe in apps.items():
        if alias.casefold() == key or Path(exe).name.casefold() == key or exe.casefold() == key:
            return exe
    raise DeniedError(f"App is not in the app allowlist: {name!r}")


def validate_url(url: str, allowed_urls: list[str]) -> str:
    """Allow http(s) URLs; optionally restrict to a URL prefix allowlist."""
    try:
        parts = urlsplit(url)
    except ValueError as exc:
        raise DeniedError("Invalid URL") from exc
    if parts.scheme not in ("http", "https") or not parts.netloc or parts.username or parts.password:
        raise DeniedError("Only plain http/https URLs are allowed")
    if allowed_urls and not any(url.startswith(prefix) for prefix in allowed_urls):
        raise DeniedError("URL is outside the configured URL allowlist")
    return url


def decide(tool_name: str, args: dict[str, Any], cfg: dict[str, Any]) -> tuple[str, str]:
    """Return (decision, reason) where decision is 'auto', 'ask', or 'deny'.

    First checks hard allowlists (deny), then maps the action to auto-run or
    confirmation according to the approval policy.
    """
    allow = cfg.get("allowlists", {})
    approval = cfg.get("approval", {})
    mode = approval.get("mode", "auto_safe_ask_rest")
    overrides = approval.get("tool_overrides", {})

    # Hard allowlist enforcement before any approval decision.
    try:
        if tool_name in ("read_file", "write_file"):
            validate_path(args.get("path", ""), allow.get("folders", []))
        elif tool_name == "list_directory":
            validate_path(args.get("path", allow.get("folders", ["."])[0]),
                          allow.get("folders", []), allow_root=True)
        elif tool_name in ("launch_app", "close_app"):
            validate_app(args.get("name", ""), allow.get("apps", {}))
        elif tool_name == "run_command":
            norm = validate_command(args.get("command", ""), allow.get("commands", []))
            if mode == "auto_safe_ask_rest" and norm in {
                normalize_command(c) for c in allow.get("auto_run_commands", [])
            }:
                return "auto", "read-only allowlisted command"
            return "ask", "PowerShell command requires approval"
        elif tool_name == "open_url":
            validate_url(args.get("url", ""), allow.get("urls", []))
    except DeniedError as exc:
        return "deny", str(exc)

    if mode == "ask_all":
        return "ask", "approval mode is ask_all"

    policy = overrides.get(tool_name, "ask")
    if policy == "auto":
        return "auto", "tool is configured for auto-run"
    if policy == "deny":
        return "deny", "tool is disabled in config"
    return "ask", "action changes state or executes a tool"
