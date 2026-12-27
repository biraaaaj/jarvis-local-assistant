"""Jarvis entrypoint: local, selectively-controlled assistant.

Examples:
  python main.py --setup
  python main.py --check
  python main.py --text "what is in my desktop folder"
  python main.py --hotkey
  python main.py --voice
  python main.py --ui
"""

from __future__ import annotations

import argparse
import queue
import sys
import threading
from pathlib import Path

from jarvis.approval import Approver
from jarvis.audit import AuditLog
from jarvis.brain import Brain
from jarvis.config import ConfigError, create_default_config, load_config
from jarvis import sounds
from jarvis.tools import ToolDispatcher
from jarvis.tts import Speaker
from jarvis.voice import VoiceInput, WakeWordListener
from jarvis.wake import GlobalHotkey


def build(cfg: dict):
    base = Path(cfg.get("_base_dir") or Path(__file__).resolve().parent)
    audit = AuditLog(base / cfg.get("logging", {}).get("audit_file", "jarvis_audit.jsonl"))
    tools = ToolDispatcher(cfg, Approver(), audit)
    brain = Brain(cfg, tools)
    speaker = Speaker(cfg)
    voice = VoiceInput(cfg)
    return brain, speaker, voice, audit


def handle_utterance(text: str, brain: Brain, speaker: Speaker, *, speak: bool = True) -> str:
    text = text.strip()
    if not text:
        return ""
    if text.lower().startswith("/model "):
        name = text.split(None, 1)[1].strip()
        brain.use_model(name)
        msg = f"Model switched to: {name}"
        print(msg)
        return msg
    print(f"\nYou: {text}")
    print("Jarvis: ", end="", flush=True)
    try:
        reply = brain.turn(text, on_text=lambda chunk: print(chunk, end="", flush=True))
    except Exception as exc:
        reply = f"Sorry, I couldn't reach the local model: {exc}"
        print(reply, end="")
        sounds.play("error")
    if not reply:
        reply = "(no response)"
    if not reply.endswith("\n"):
        print()
    if speak:
        speaker.speak(reply)
    return reply


def cmd_check(cfg: dict) -> int:
    brain, _speaker, voice, _audit = build(cfg)
    print(f"Config: {cfg.get('_config_path')}")
    print(f"LM Studio base URL: {brain.cfg.get('base_url')}")
    try:
        models = brain.check_connection()
        print(f"Connected. Models exposed by LM Studio ({len(models)}):")
        for mid in models:
            print(f"  - {mid}")
        default = brain.model
        print(f"Configured default '{default}': "
              f"{'PRESENT' if any(default.lower() in m.lower() for m in models) else 'NOT LOADED / NOT DOWNLOADED'}")
    except Exception as exc:
        print(f"Could not reach LM Studio: {exc}")
        print("Start LM Studio and run: lms server start")
    print(f"Voice dependencies: {'installed' if voice.available() else 'not installed'}")
    print(f"Allowlisted folders: {cfg.get('allowlists', {}).get('folders')}")
    print(f"Allowlisted commands: {len(cfg.get('allowlists', {}).get('commands', []))}")
    return 0


def run_foreground_loop(cfg: dict, *, use_wake_word: bool) -> int:
    brain, speaker, voice, _audit = build(cfg)
    wake = cfg.get("wake", {})
    busy = threading.Lock()

    def trigger() -> None:
        if not busy.acquire(blocking=False):
            print("[jarvis] already busy, ignoring trigger")
            return
        try:
            if voice.available():
                print("\n[jarvis] listening...", flush=True)
                text = voice.listen_once()
                print(f"[jarvis] heard: {text!r}")
            else:
                text = input("\nCommand> ")
            handle_utterance(text, brain, speaker)
        except Exception as exc:
            print(f"[jarvis] error: {exc}")
        finally:
            busy.release()

    hotkey = GlobalHotkey(wake.get("hotkey", "ctrl+alt+j"), trigger)
    hotkey.start()
    listener = None
    if use_wake_word and str(wake.get("mode", "both")).lower() in ("both", "wakeword"):
        listener = WakeWordListener(cfg, trigger)
        listener.start()
        print(f"[wakeword] listening for '{wake.get('wake_word', 'hey_jarvis')}'")

    print("Jarvis is active. Press Ctrl+C to quit.")
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        print("\n[jarvis] shutting down")
    finally:
        hotkey.stop()
        if listener:
            listener.stop()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Jarvis local assistant")
    parser.add_argument("--config", help="Path to jarvis.config.json")
    parser.add_argument("--setup", action="store_true", help="Create a starter config")
    parser.add_argument("--check", action="store_true", help="Verify config and LM Studio connection")
    parser.add_argument("--text", help="Send one text utterance and exit")
    parser.add_argument("--hotkey", action="store_true", help="Wait for global hotkey (hands-free trigger)")
    parser.add_argument("--voice", action="store_true", help="Wake word + hotkey + mic input")
    parser.add_argument("--ui", action="store_true", help="Launch desktop UI (best everyday mode)")
    parser.add_argument("--model", help="Override model ID for this run")
    parser.add_argument("--no-speak", action="store_true", help="Disable spoken replies")
    args = parser.parse_args(argv)

    if args.setup:
        try:
            path = create_default_config(args.config)
            print(f"Created {path}")
        except ConfigError as exc:
            print(exc)
            return 1
        return 0

    try:
        cfg = load_config(args.config)
    except ConfigError as exc:
        print(exc)
        return 1
    if args.no_speak:
        cfg.setdefault("audio", {})["speak_responses"] = False

    if args.check:
        return cmd_check(cfg)
    if args.text:
        brain, speaker, _voice, _audit = build(cfg)
        if args.model:
            brain.use_model(args.model)
        handle_utterance(args.text, brain, speaker)
        return 0
    if args.ui:
        from jarvis.ui import JarvisUI
        brain, speaker, voice, _audit = build(cfg)
        if args.model:
            brain.use_model(args.model)
        ui = JarvisUI(cfg, brain, speaker, voice)
        # global hotkey triggers listen in UI
        wake = cfg.get("wake", {})
        hk = GlobalHotkey(wake.get("hotkey", "ctrl+alt+j"), ui.trigger_hotkey)
        hk.start()
        try:
            ui.run()
        finally:
            hk.stop()
        return 0
    if args.voice or args.hotkey:
        return run_foreground_loop(cfg, use_wake_word=args.voice)

    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
