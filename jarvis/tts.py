"""Local text-to-speech: Piper if configured, otherwise Windows SAPI via PowerShell."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any


class Speaker:
    def __init__(self, cfg: dict[str, Any]) -> None:
        self.cfg = cfg.get("tts", {})
        self.enabled = bool(cfg.get("audio", {}).get("speak_responses", True))

    def speak(self, text: str) -> None:
        if not self.enabled or not text.strip():
            return
        snippet = text[:600].replace("\r", " ").replace("\n", " ")
        engine = str(self.cfg.get("engine", "auto")).lower()
        if engine == "none":
            return
        if engine in ("auto", "piper") and self._try_piper(snippet):
            return
        if sys.platform == "win32" and engine in ("auto", "sapi"):
            self._sapi(snippet)
        elif engine == "piper":
            print("[tts] Piper not configured; falling back to SAPI on Windows")

    @staticmethod
    def _chunk_text(text: str, limit: int = 240) -> list[str]:
        words, chunks, current = text.split(), [], ""
        for word in words:
            if len(current) + len(word) + 1 > limit and current:
                chunks.append(current)
                current = word
            else:
                current = f"{current} {word}".strip()
        if current:
            chunks.append(current)
        return chunks

    def _try_piper(self, text: str) -> bool:
        exe = os.path.expandvars(str(self.cfg.get("piper_exe", "")))
        model = os.path.expandvars(str(self.cfg.get("piper_model", "")))
        if not exe or not model or not Path(exe).is_file() or not Path(model).is_file():
            return False
        import winsound
        try:
            with tempfile.TemporaryDirectory() as tmp:
                wav = str(Path(tmp) / "jarvis.wav")
                for chunk in self._chunk_text(text):
                    subprocess.run([exe, "--model", model, "--output_file", wav],
                                   input=chunk, text=True, capture_output=True,
                                   timeout=60, shell=False, check=True)
                    winsound.PlaySound(wav, winsound.SND_FILENAME)
            return True
        except Exception as exc:
            print(f"[tts] Piper failed: {exc}")
            return False

    def _sapi(self, text: str) -> None:
        voice = str(self.cfg.get("sapi_voice", ""))
        script = (
            "Add-Type -AssemblyName System.speech; "
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            "if ($env:JARVIS_VOICE -ne '') { $s.SelectVoice($env:JARVIS_VOICE) }; "
            "$s.Speak($env:JARVIS_SPEECH); $s.Dispose()"
        )
        env = {**os.environ, "JARVIS_SPEECH": text, "JARVIS_VOICE": voice}
        try:
            subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                           env=env, capture_output=True, timeout=90, shell=False, check=True)
        except Exception as exc:
            print(f"[tts] SAPI failed: {exc}")
