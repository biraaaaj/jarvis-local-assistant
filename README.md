# Jarvis - local Windows assistant (selective controls)

A local, voice-capable Jarvis-style assistant for Windows. It runs on your machine, uses a local LLM through LM Studio, and can only perform **allowlisted** actions (with approval prompts for risky ones).

## What you get
- **Desktop UI** (`--ui`) with Listen/Send, status, and local UI sounds.
- **Hands-free**: global hotkey `Ctrl+Alt+J` (`--hotkey`) and optional wake word `hey_jarvis` (`--voice`).
- **Voice input** (optional): local mic + VAD + `faster-whisper` STT.
- **Jarvis-like voice output**: Windows SAPI auto-selects a British/male voice when available (e.g. George/Ryan/en-GB), with tuned rate. Piper neural TTS is supported if you provide a Piper `.onnx` voice.
- **Local brain**: LM Studio OpenAI-compatible API (`http://127.0.0.1:1234/v1`).
- **Selective controls only** (no unrestricted agent): files/folders, apps, system volume/lock/sleep, web search/open URL, allowlisted PowerShell commands.
- **Safety**: hard allowlists + deny-by-default on risky actions + Windows approval popup + `jarvis_audit.jsonl` audit log.

> Note on "exactly like Jarvis": this app uses a Jarvis-style persona, UI sounds, and a British/male system voice when available. It does **not** clone or ship copyrighted movie voices.

## Recommended model (fast, selected)
For your 48GB RAM + Radeon 780M iGPU, use a small tool-capable model by default:
- **Default (fast):** `llama-3.2-3b-instruct` (GGUF Q4_K_M) - download/load in LM Studio.
- **Heavy tasks only:** `qwen/qwen4-35b-a3b` or `meta/muse-glimmer-1.5` (slower on 780M). Switch in-app with `/model <id>`.

LM Studio load settings (fast): context 2048-4096, Flash Attention ON, K/V Q8_0, mmap ON, reasoning/thinking OFF.

## Quick install (Windows, recommended)
```powershell
powershell -ExecutionPolicy Bypass -File .\install_windows.ps1
```
This creates `.venv`, installs deps, optionally installs voice deps, creates Desktop/Start Menu shortcuts, and can add startup.

Then start LM Studio, load `llama-3.2-3b-instruct`, and launch **Jarvis** from Desktop/Start Menu.

## Manual setup
```powershell
Copy-Item jarvis.config.example.json jarvis.config.json   # then edit allowlists
pip install -r requirements.txt
pip install -r requirements-voice.txt   # optional: mic + wake word + STT
python main.py --check
python main.py --ui
```

## Run modes
```powershell
python main.py --ui      # desktop UI (recommended)
python main.py --hotkey  # global Ctrl+Alt+J trigger
python main.py --voice   # wake word + hotkey + mic
python main.py --text "what time is it" --no-speak
python main.py --check
```

## Windows installable / portable exe
Build a local `.exe` (no installer required; portable is safer/simple):
```powershell
powershell -ExecutionPolicy Bypass -File .\build_windows_exe.ps1
```
Output: `dist/Jarvis.exe` + config. Run `dist\Jarvis.exe --ui`.

For a true installer, you can wrap `dist/` with Inno Setup (optional). Portable exe is the default.

## Voice / "Jarvis sound" tuning
- `tts.engine`: `auto` | `piper` | `sapi` | `none`
- `tts.sapi_voice`: leave empty for auto (British/male preferred) or set an exact Windows voice name.
- `tts.rate`: SAPI rate (`-10`..`10`, default `1`).
- For higher quality local neural voice: install Piper and set `tts.piper_exe` + `tts.piper_model` to a British male `.onnx` voice.
- Voice input deps: `pip install -r requirements-voice.txt` (uses `faster-whisper`, `openwakeword`, `sounddevice`).

## Safety model
- **Hard allowlists** in `jarvis.config.json`: folders, apps, commands, URLs.
- **Path safety**: resolved real paths must stay inside allowlisted folders.
- **Command safety**: exact allowlist match only; shell metacharacters / encoded-command flags denied; runs with `shell=False`.
- **Approvals**: `auto_safe_ask_rest` (default). Risky actions show a Windows approval popup with exact args; timeout = deny.
- **Audit**: every tool attempt logged to `jarvis_audit.jsonl`.

## Config
- `jarvis.config.json` is machine-specific (gitignored). Copy from `jarvis.config.example.json`.
- Change model: `model.default` / `model.fast` or `/model <id>` during chat.
- Change wake hotkey/word: `wake.hotkey`, `wake.wake_word`.

## Project layout
`main.py`, `jarvis/` (brain/tools/permissions/voice/tts/ui/sounds), `tests/`, `install_windows.ps1`, `build_windows_exe.ps1`, `Run Jarvis (*.cmd)`.
