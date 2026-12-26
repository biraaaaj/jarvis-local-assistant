"""Configuration loading and environment substitution."""

from __future__ import annotations

import json
import os
import re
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


def load_config(path: str | Path | None = None) -> dict[str, Any]:
    cfg_path = Path(path) if path else Path.cwd() / DEFAULT_CONFIG_NAME
    if not cfg_path.is_file():
        raise ConfigError(f"Config not found: {cfg_path}. Run with --setup to create one.")
    try:
        raw = json.loads(cfg_path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        raise ConfigError(f"Invalid JSON in {cfg_path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise ConfigError("Config root must be a JSON object")
    cfg = _expand_env(raw)
    cfg["_config_path"] = str(cfg_path.resolve())
    return cfg


def create_default_config(path: str | Path | None = None) -> Path:
    """Write a starter config with tight, machine-specific allowlists."""
    target = Path(path) if path else Path.cwd() / DEFAULT_CONFIG_NAME
    if target.exists():
        raise ConfigError(f"Refusing to overwrite existing config: {target}")

    home = Path.home()
    starter = {
        "$comment": "Jarvis local configuration. Allowlists define the ONLY things Jarvis can touch.",
        "model": {
            "base_url": "http://127.0.0.1:1234/v1",
            "default": "qwen4-35b-a3b",
            "fast": "",
            "context_limit": 8192,
            "max_tokens": 512,
            "max_history_messages": 12,
            "reasoning_effort": "low",
            "enable_thinking": False,
            "send_qwen_params": True,
            "temperature": 0.7,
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
        "tts": {"engine": "auto", "piper_exe": "", "piper_model": "", "sapi_voice": ""},
        "allowlists": {
            "folders": [str(home / "Documents" / "Default Project"), str(home / "Desktop")],
            "apps": {
                "notepad": "notepad.exe",
                "calculator": "calc.exe",
                "edge": "msedge.exe",
                "explorer": "explorer.exe",
                "terminal": "wt.exe",
            },
            "commands": ["Get-Date", "Get-Process", "whoami", "git status"],
            "auto_run_commands": ["Get-Date", "whoami"],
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
        "audio": {"device": None, "sample_rate": 16000, "speak_responses": True},
        "logging": {"audit_file": "jarvis_audit.jsonl", "log_file": "jarvis.log"},
    }
    target.write_text(json.dumps(starter, indent=2) + "\n", encoding="utf-8")
    return target
