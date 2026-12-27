"""Configuration loading and environment substitution."""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from typing import Any

DEFAULT_CONFIG_NAME = "jarvis.config.json"
_ENV_RE = re.compile(r"\{env:([A-Za-z_][A-Za-z0-9_]*)\}")


class ConfigError(Exception):
    pass


def _expand_env(value: Any) -> Any:
    if isinstance(value, str):
        return _ENV_RE.sub(lambda m: os.environ.get(m.group(1), ""), value)
    if isinstance(value, list):
        return [_expand_env(v) for v in value]
    if isinstance(value, dict):
        return {k: _expand_env(v) for k, v in value.items()}
    return value


def base_dir() -> Path:
    # When frozen by PyInstaller, use the exe's directory; else repo root.
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[1]


def load_config(path: str | Path | None = None) -> dict[str, Any]:
    base = base_dir()
    cfg_path = Path(path) if path else base / DEFAULT_CONFIG_NAME
    if not cfg_path.is_file():
        example = base / "jarvis.config.example.json"
        if example.is_file():
            cfg_path = example
        else:
            raise ConfigError(f"Config not found: {cfg_path}. Run with --setup to create one.")
    try:
        raw = json.loads(cfg_path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        raise ConfigError(f"Invalid JSON in {cfg_path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise ConfigError("Config root must be a JSON object")
    cfg = _expand_env(raw)
    cfg["_config_path"] = str(cfg_path.resolve())
    cfg["_base_dir"] = str(base)
    cfg.setdefault("allowlists", {})
    cfg.setdefault("approval", {})
    cfg.setdefault("model", {})
    cfg.setdefault("wake", {})
    cfg.setdefault("audio", {})
    cfg.setdefault("logging", {})
    cfg.setdefault("tts", {})
    cfg.setdefault("stt", {})
    return cfg


def create_default_config(path: str | Path | None = None) -> Path:
    """Write a starter config with tight, machine-specific allowlists."""
    base = base_dir()
    target = Path(path) if path else base / DEFAULT_CONFIG_NAME
    if target.exists():
        raise ConfigError(f"Refusing to overwrite existing config: {target}")

    home = Path.home()
    starter = {
        "$comment": "Jarvis local configuration. Allowlists define the ONLY things Jarvis can touch.",
        "model": {
            "base_url": "http://127.0.0.1:1234/v1",
            "default": "llama-3.2-3b-instruct",
            "fast": "llama-3.2-3b-instruct",
            "context_limit": 4096,
            "max_tokens": 400,
            "max_history_messages": 12,
            "reasoning_effort": "low",
            "enable_thinking": False,
            "send_qwen_params": False,
            "temperature": 0.4,
            "api_key": "{env:LMSTUDIO_API_KEY}",
            "request_timeout": 180,
            "max_tool_steps": 6,
        },
        "wake": {
            "mode": "both",
            "hotkey": "ctrl+alt+j",
            "wake_word": "hey_jarvis",
            "threshold": 0.5,
            "phrase_timeout": 8.0,
            "silence_timeout": 1.2,
        },
        "stt": {"model": "base.en", "device": "cpu", "compute_type": "int8", "language": "en"},
        "tts": {"engine": "auto", "piper_exe": "", "piper_model": "", "sapi_voice": "", "rate": 1},
        "allowlists": {
            "folders": [str(home / "Documents" / "Experimental Projects"), str(home / "Desktop")],
            "apps": {
                "notepad": "notepad.exe",
                "calculator": "calc.exe",
                "edge": "msedge.exe",
                "chrome": "chrome.exe",
                "explorer": "explorer.exe",
                "terminal": "wt.exe",
                "vscode": "code",
                "lm studio": str(home / "AppData" / "Local" / "Programs" / "LM Studio" / "LM Studio.exe"),
            },
            "commands": ["Get-Date", "Get-Process", "Get-Volume", "whoami", "git status", "Get-ChildItem"],
            "auto_run_commands": ["Get-Date", "Get-Process", "Get-Volume", "whoami", "git status", "Get-ChildItem"],
            "urls": [],
        },
        "approval": {
            "mode": "auto_safe_ask_rest",
            "timeout_seconds": 45,
            "default_on_timeout": "deny",
            "tool_overrides": {
                "write_file": "ask",
                "close_app": "ask",
                "run_command": "ask",
                "display_control": "ask",
            },
        },
        "audio": {"device": None, "sample_rate": 16000, "speak_responses": True, "voice_threshold": 0.012},
        "logging": {"audit_file": "jarvis_audit.jsonl", "log_file": "jarvis.log"},
    }
    target.write_text(json.dumps(starter, indent=2) + "\n", encoding="utf-8")
    return target
