"""Optional local voice input: wake word, energy VAD, and faster-whisper STT.

Voice dependencies are intentionally optional so the core assistant works
without them. Install `pip install -r requirements-voice.txt` for mic support.
"""

from __future__ import annotations

import queue
import threading
import time
from typing import Any, Callable

INSTALL_HINT = "Install voice dependencies with: pip install -r requirements-voice.txt"


class VoiceDependencyError(RuntimeError):
    pass


def _require(module: str):
    try:
        return __import__(module)
    except ImportError as exc:
        raise VoiceDependencyError(f"Missing {module!r}. {INSTALL_HINT}") from exc


class VoiceInput:
    """Records speech with simple energy-based VAD and transcribes locally."""

    def __init__(self, cfg: dict[str, Any]) -> None:
        self.cfg = cfg
        self._model = None

    @staticmethod
    def available() -> bool:
        try:
            _require("sounddevice")
            _require("faster_whisper")
            return True
        except VoiceDependencyError:
            return False

    @property
    def sample_rate(self) -> int:
        return int(self.cfg.get("audio", {}).get("sample_rate", 16000))

    @property
    def device(self) -> Any:
        return self.cfg.get("audio", {}).get("device")

    def _transcriber(self):
        if self._model is None:
            WhisperModel = _require("faster_whisper").WhisperModel
            stt = self.cfg.get("stt", {})
            self._model = WhisperModel(
                stt.get("model", "base.en"),
                device=stt.get("device", "cpu"),
                compute_type=stt.get("compute_type", "int8"),
            )
        return self._model

    def record_utterance(self, *, max_seconds: float | None = None):
        """Wait for speech, then capture until silence_timeout of quiet."""
        np = _require("numpy")
        sd = _require("sounddevice")
        audio_cfg = self.cfg.get("audio", {})
        wake_cfg = self.cfg.get("wake", {})
        rate = self.sample_rate
        block = int(rate * 0.1)  # 100 ms
        silence_limit = float(wake_cfg.get("silence_timeout", 1.2))
        phrase_limit = max_seconds or float(wake_cfg.get("phrase_timeout", 8.0))
        threshold = float(audio_cfg.get("voice_threshold", 0.012))
        q: queue.Queue[np.ndarray] = queue.Queue()

        def callback(indata, _frames, _time_info, _status):
            q.put(np.array(indata, dtype=np.float32, copy=True).reshape(-1))

        chunks: list[np.ndarray] = []
        started = False
        quiet_time = 0.0
        start = time.monotonic()
        with sd.InputStream(samplerate=rate, channels=1, dtype="float32",
                            blocksize=block, device=self.device, callback=callback):
            while time.monotonic() - start < (phrase_limit + 3.0 if not started else phrase_limit):
                try:
                    data = q.get(timeout=0.5)
                except queue.Empty:
                    continue
                rms = float(np.sqrt(np.mean(data * data))) if data.size else 0.0
                if not started:
                    if rms >= threshold:
                        started = True
                        chunks.append(data)
                        start = time.monotonic()
                    continue
                chunks.append(data)
                quiet_time = 0.0 if rms >= threshold * 0.6 else quiet_time + block / rate
                if quiet_time >= silence_limit or time.monotonic() - start >= phrase_limit:
                    break
        return np.concatenate(chunks) if chunks else np.empty(0, dtype=np.float32)

    def transcribe(self, audio) -> str:
        if audio.size == 0:
            return ""
        model = self._transcriber()
        stt = self.cfg.get("stt", {})
        segments, _info = model.transcribe(
            audio, language=stt.get("language", "en"), beam_size=2
        )
        return " ".join(seg.text.strip() for seg in segments).strip()

    def listen_once(self) -> str:
        return self.transcribe(self.record_utterance())


class WakeWordListener:
    """Continuously watches the mic for a local openWakeWord phrase."""

    def __init__(self, cfg: dict[str, Any], on_wake: Callable[[], None]) -> None:
        self.cfg = cfg
        self.on_wake = on_wake
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.cooldown = 3.0

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, daemon=True, name="jarvis-wakeword")
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        try:
            np = _require("numpy")
            sd = _require("sounddevice")
            oww = _require("openwakeword")
        except VoiceDependencyError as exc:
            print(f"[wakeword] disabled: {exc}")
            return
        wake = self.cfg.get("wake", {})
        phrase = wake.get("wake_word", "hey_jarvis")
        threshold = float(wake.get("threshold", 0.5))
        model = oww.Model()
        try:
            model.get_models()
        except Exception:
            pass
        q: queue.Queue[np.ndarray] = queue.Queue()

        def callback(indata, _frames, _time_info, _status):
            q.put(np.array(indata, dtype=np.int16, copy=True).reshape(-1))

        last_trigger = 0.0
        try:
            with sd.InputStream(samplerate=16000, channels=1, dtype="int16",
                                blocksize=1280, device=self.cfg.get("audio", {}).get("device"),
                                callback=callback):
                while not self._stop.is_set():
                    try:
                        samples = q.get(timeout=0.5)
                    except queue.Empty:
                        continue
                    scores = model.predict(samples)
                    if scores.get(phrase, 0.0) >= threshold and time.monotonic() - last_trigger > self.cooldown:
                        last_trigger = time.monotonic()
                        print(f"[wakeword] detected '{phrase}'")
                        threading.Thread(target=self.on_wake, daemon=True).start()
        except Exception as exc:
            print(f"[wakeword] stopped: {exc}")
