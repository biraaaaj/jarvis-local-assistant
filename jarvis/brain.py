"""LM Studio (OpenAI-compatible) client with tool-calling and streaming replies."""

from __future__ import annotations

import json
import re
from typing import Any, Callable

import requests

from .tools import TOOL_SCHEMAS, ToolDispatcher

SYSTEM_PROMPT = (
    "You are Jarvis, a local voice assistant running on the user's own computer. "
    "You have ONLY the tools provided in this request. Never claim to have done "
    "something unless a tool returned a success message. "
    "Actions outside the allowlist are denied automatically; if the user asks for "
    "one, say plainly that it is not enabled. "
    "Keep replies short, plain, and natural to speak aloud. "
    "When a tool result begins with DENIED, explain briefly why instead of retrying."
)

_THINK_BLOCK = re.compile(r"<think\b[^>]*>.*?(?:</think>|\Z)", re.DOTALL | re.IGNORECASE)


def strip_thinking(text: str) -> str:
    return _THINK_BLOCK.sub("", text or "").strip()


class Brain:
    def __init__(self, cfg: dict[str, Any], tools: ToolDispatcher) -> None:
        self.cfg = cfg.get("model", {})
        self.tools = tools
        self.model = str(self.cfg.get("default", "qwen4-35b-a3b"))
        self.history: list[dict[str, Any]] = [
            {"role": "system", "content": SYSTEM_PROMPT}
        ]

    def use_model(self, name: str) -> None:
        self.model = name

    def check_connection(self) -> list[str]:
        base = self.cfg.get("base_url", "http://127.0.0.1:1234/v1").rstrip("/")
        resp = requests.get(f"{base}/models", timeout=8)
        resp.raise_for_status()
        return [m.get("id", "") for m in resp.json().get("data", [])]

    def turn(self, user_text: str,
             on_text: Callable[[str], None] | None = None,
             *, model: str | None = None) -> str:
        """Handle one user utterance, executing approved tools as needed."""
        self.history.append({"role": "user", "content": user_text})
        self._trim_history()
        max_steps = int(self.cfg.get("max_tool_steps", 6))
        final_text = ""

        for _ in range(max_steps):
            content, tool_calls = self._stream_completion(model=model, on_text=on_text)
            if tool_calls:
                self.history.append({
                    "role": "assistant",
                    "content": content or None,
                    "tool_calls": tool_calls,
                })
                for call in tool_calls:
                    name = call["function"]["name"]
                    raw_args = call["function"]["arguments"] or "{}"
                    try:
                        args = json.loads(raw_args)
                        if not isinstance(args, dict):
                            raise ValueError("arguments must be an object")
                    except (json.JSONDecodeError, ValueError) as exc:
                        args, result = {}, f"TOOL ERROR: invalid arguments ({exc})"
                    else:
                        result = self.tools.execute(name, args)
                    self.history.append({
                        "role": "tool",
                        "tool_call_id": call.get("id", ""),
                        "content": result[:6000],
                    })
                    if on_text:
                        # Tool activity is visible to the user without speaking raw JSON.
                        pass
                self._trim_history()
                continue

            final_text = strip_thinking(content)
            self.history.append({"role": "assistant", "content": final_text})
            return final_text

        return "I reached my step limit while working on that. Please try a smaller request."

    def _stream_completion(self, *, model: str | None,
                           on_text: Callable[[str], None] | None
                           ) -> tuple[str, list[dict[str, Any]]]:
        base = self.cfg.get("base_url", "http://127.0.0.1:1234/v1").rstrip("/")
        api_key = self.cfg.get("api_key", "")
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"

        body: dict[str, Any] = {
            "model": model or self.model,
            "messages": self.history,
            "tools": TOOL_SCHEMAS,
            "tool_choice": "auto",
            "stream": True,
            "max_tokens": int(self.cfg.get("max_tokens", 512)),
            "temperature": float(self.cfg.get("temperature", 0.7)),
        }
        # Qwen4 custom fields: pick one reasoning control, never both effort + budget.
        if self.cfg.get("send_qwen_params", True):
            if not bool(self.cfg.get("enable_thinking", False)):
                body["enable_thinking"] = False
            else:
                body["reasoning_effort"] = str(self.cfg.get("reasoning_effort", "low"))

        timeout = float(self.cfg.get("request_timeout", 180))
        resp = requests.post(f"{base}/chat/completions", json=body,
                             headers=headers, stream=True, timeout=(10, timeout))
        resp.raise_for_status()

        content_parts: list[str] = []
        tool_calls: dict[int, dict[str, Any]] = {}
        for line in resp.iter_lines(decode_unicode=True):
            if not line or not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            try:
                chunk = json.loads(data)
            except json.JSONDecodeError:
                continue
            choices = chunk.get("choices") or []
            if not choices:
                continue
            delta = choices[0].get("delta") or {}
            piece = delta.get("content")
            if piece and on_text:
                on_text(strip_thinking(piece))
            if isinstance(piece, str):
                content_parts.append(piece)
            for tc in delta.get("tool_calls") or []:
                idx = int(tc.get("index", 0))
                entry = tool_calls.setdefault(idx, {
                    "id": "", "type": "function",
                    "function": {"name": "", "arguments": ""},
                })
                if tc.get("id"):
                    entry["id"] = tc["id"]
                fn = tc.get("function") or {}
                if fn.get("name"):
                    entry["function"]["name"] += fn["name"]
                if fn.get("arguments"):
                    entry["function"]["arguments"] += fn["arguments"]

        content = "".join(content_parts)
        calls = [tool_calls[i] for i in sorted(tool_calls)]
        return content, calls

    def _trim_history(self) -> None:
        keep = max(2, int(self.cfg.get("max_history_messages", 12)))
        system = self.history[0]
        trimmed = [system]
        for msg in self.history[1:][-keep:]:
            if isinstance(msg.get("content"), str):
                msg = dict(msg)
                msg["content"] = msg["content"][:8000]
            trimmed.append(msg)
        self.history = trimmed
