"""Simple Jarvis desktop UI (Tkinter, no extra deps)."""

from __future__ import annotations

import queue
import threading
import tkinter as tk
from tkinter import ttk
from typing import Any

from . import sounds
from .brain import Brain
from .tts import Speaker
from jarvis.voice import VoiceInput


class JarvisUI:
    def __init__(self, cfg: dict[str, Any], brain: Brain, speaker: Speaker, voice: VoiceInput) -> None:
        self.cfg = cfg
        self.brain = brain
        self.speaker = speaker
        self.voice = voice
        self.events: queue.Queue[tuple[str, Any]] = queue.Queue()
        self.busy = False
        self.listening = False

        self.root = tk.Tk()
        self.root.title("J.A.R.V.I.S.")
        self.root.geometry("760x520")
        self.root.minsize(640, 420)
        self.root.configure(bg="#07131a")
        self._build()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.root.after(100, self._poll)

    def _build(self) -> None:
        bg = "#07131a"
        panel = "#0d2430"
        accent = "#53d6ff"
        text = "#d7f6ff"
        muted = "#8fb6c4"

        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure("TFrame", background=bg)
        style.configure("Panel.TFrame", background=panel)
        style.configure("TLabel", background=bg, foreground=text)
        style.configure("Panel.TLabel", background=panel, foreground=text)
        style.configure("Muted.TLabel", background=bg, foreground=muted)
        style.configure("TButton", padding=8)
        style.configure("Accent.TButton", padding=8)

        header = ttk.Frame(self.root, style="TFrame", padding=16)
        header.pack(fill="x")
        ttk.Label(header, text="J.A.R.V.I.S.", font=("Segoe UI Semibold", 24), foreground=accent, background=bg).pack(anchor="w")
        self.status_var = tk.StringVar(value="Online. Ready for command.")
        ttk.Label(header, textvariable=self.status_var, style="Muted.TLabel", font=("Segoe UI", 10)).pack(anchor="w", pady=(4, 0))

        body = ttk.Frame(self.root, style="TFrame", padding=(16, 0, 16, 16))
        body.pack(fill="both", expand=True)

        self.log = tk.Text(body, wrap="word", bg=panel, fg=text, insertbackground=accent,
                           relief="flat", padx=14, pady=14, font=("Consolas", 10))
        self.log.pack(fill="both", expand=True)
        self.log.insert("end", "Jarvis: Systems online. Press Listen, type a command, or use Ctrl+Alt+J.\n")
        self.log.configure(state="disabled")

        controls = ttk.Frame(self.root, style="TFrame", padding=(16, 0, 16, 16))
        controls.pack(fill="x")

        self.entry = tk.Entry(controls, bg=panel, fg=text, insertbackground=accent, relief="flat", font=("Segoe UI", 11))
        self.entry.pack(side="left", fill="x", expand=True, ipady=8, padx=(0, 8))
        self.entry.bind("<Return>", lambda _e: self.on_send())

        self.listen_btn = ttk.Button(controls, text="Listen", command=self.on_listen)
        self.listen_btn.pack(side="left", padx=(0, 8))
        ttk.Button(controls, text="Send", command=self.on_send).pack(side="left")

        footer = ttk.Frame(self.root, style="TFrame", padding=(16, 0, 16, 16))
        footer.pack(fill="x")
        self.speak_var = tk.BooleanVar(value=bool(self.cfg.get("audio", {}).get("speak_responses", True)))
        ttk.Checkbutton(footer, text="Speak replies", variable=self.speak_var, command=self._toggle_speak).pack(side="left")
        ttk.Label(footer, text=f"Model: {self.brain.model}", style="Muted.TLabel").pack(side="right")

    def _toggle_speak(self) -> None:
        self.cfg.setdefault("audio", {})["speak_responses"] = bool(self.speak_var.get())
        self.speaker.enabled = self.speak_var.get()

    def log_line(self, text: str) -> None:
        self.log.configure(state="normal")
        self.log.insert("end", text + ("\n" if not text.endswith("\n") else ""))
        self.log.see("end")
        self.log.configure(state="disabled")

    def set_status(self, text: str) -> None:
        self.status_var.set(text)

    def on_send(self) -> None:
        text = self.entry.get().strip()
        if not text or self.busy:
            return
        self.entry.delete(0, "end")
        self.submit_text(text)

    def on_listen(self) -> None:
        if self.busy:
            return
        if not self.voice.available():
            self.log_line("[voice] Voice dependencies not installed. Run: pip install -r requirements-voice.txt")
            self.set_status("Voice dependencies missing.")
            sounds.play("error")
            return
        self.busy = True
        self.set_status("Listening...")
        self.log_line("[jarvis] Listening...")
        sounds.play("listening")
        threading.Thread(target=self._listen_worker, daemon=True).start()

    def submit_text(self, text: str) -> None:
        if self.busy:
            return
        self.busy = True
        self.log_line(f"You: {text}")
        self.set_status("Processing...")
        threading.Thread(target=self._brain_worker, args=(text,), daemon=True).start()

    def trigger_hotkey(self) -> None:
        # Called from hotkey thread.
        self.events.put(("hotkey", None))

    def _listen_worker(self) -> None:
        try:
            text = self.voice.listen_once()
            self.events.put(("heard", text))
        except Exception as exc:
            self.events.put(("error", str(exc)))

    def _brain_worker(self, text: str) -> None:
        try:
            if text.lower().startswith("/model "):
                name = text.split(None, 1)[1].strip()
                self.brain.use_model(name)
                self.events.put(("reply", f"Model switched to: {name}"))
                return
            sounds.play("ack")
            reply = self.brain.turn(text)
            self.events.put(("reply", reply))
        except Exception as exc:
            self.events.put(("error", f"Model error: {exc}"))

    def _poll(self) -> None:
        try:
            while True:
                kind, payload = self.events.get_nowait()
                if kind == "hotkey":
                    if not self.busy:
                        self.on_listen()
                elif kind == "heard":
                    text = (payload or "").strip()
                    if not text:
                        self.busy = False
                        self.set_status("No speech detected.")
                        self.log_line("[jarvis] No speech detected.")
                        continue
                    self.log_line(f"You: {text}")
                    self.set_status("Processing...")
                    threading.Thread(target=self._brain_worker, args=(text,), daemon=True).start()
                elif kind == "reply":
                    reply = str(payload or "(no response)")
                    self.log_line(f"Jarvis: {reply}")
                    self.set_status("Ready.")
                    self.busy = False
                    if self.speak_var.get():
                        threading.Thread(target=self._speak, args=(reply,), daemon=True).start()
                    else:
                        sounds.play("done")
                elif kind == "error":
                    self.log_line(f"[error] {payload}")
                    self.set_status("Error.")
                    self.busy = False
                    sounds.play("error")
        except queue.Empty:
            pass
        self.root.after(100, self._poll)

    def _speak(self, text: str) -> None:
        try:
            self.speaker.speak(text)
            sounds.play("done")
        except Exception:
            pass

    def on_close(self) -> None:
        self.root.destroy()

    def run(self) -> None:
        sounds.play("ready")
        self.root.mainloop()
