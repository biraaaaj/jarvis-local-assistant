"""UI sound cues for Jarvis (generated locally, no external assets)."""

from __future__ import annotations

import math
import os
import struct
import tempfile
import threading
import wave
from pathlib import Path

_CACHE: dict[str, str] = {}


def _synth(freqs: list[float], duration: float = 0.18, volume: float = 0.35, rate: int = 22050) -> str:
    key = f"{freqs}-{duration}-{volume}-{rate}"
    if key in _CACHE and Path(_CACHE[key]).exists():
        return _CACHE[key]
    fd, name = tempfile.mkstemp(prefix="jarvis_", suffix=".wav")
    os.close(fd)
    n = int(rate * duration)
    with wave.open(name, "w") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        for i in range(n):
            t = i / rate
            # quick attack, gentle decay
            env = min(1.0, i / max(1, int(rate * 0.01))) * max(0.0, 1.0 - (i / n) * 0.8)
            sample = sum(math.sin(2 * math.pi * f * t) for f in freqs) / max(1, len(freqs))
            val = int(max(-1.0, min(1.0, sample * env * volume)) * 32767)
            wf.writeframes(struct.pack("<h", val))
    _CACHE[key] = name
    return name


def _play(path: str) -> None:
    try:
        import winsound
        winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC)
    except Exception:
        pass


def play(name: str) -> None:
    """Play a named Jarvis UI sound asynchronously."""
    presets = {
        "wake": ([520.0, 780.0], 0.16, 0.32),
        "ack": ([660.0, 990.0], 0.12, 0.25),
        "ready": ([440.0, 660.0, 880.0], 0.22, 0.28),
        "error": ([220.0, 180.0], 0.25, 0.30),
        "done": ([700.0, 900.0], 0.10, 0.20),
        "listening": ([880.0, 1100.0], 0.10, 0.18),
    }
    if name not in presets:
        return
    freqs, dur, vol = presets[name]
    path = _synth(freqs, dur, vol)
    threading.Thread(target=_play, args=(path,), daemon=True).start()
