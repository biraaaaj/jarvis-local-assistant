# Jarvis â€” local assistant with selective controls

A locally running, voice-first assistant powered by **Qwen4-35B-A3B** through LM Studio's OpenAI-compatible API. It has **no unrestricted agent privileges**: every tool call is validated against allowlists in `jarvis.config.json`, safe actions run automatically, and anything that changes state asks for approval with the exact arguments.

## Architecture

| Stage | Implementation | Dependencies |
|---|---|---|
| Wake | Local wake word (`hey_jarvis`) + global hotkey `Ctrl+Alt+J` | `openwakeword` (wake word), Win32 API (hotkey) |
| Speech â†’ text | Energy VAD + `faster-whisper` on CPU | `requirements-voice.txt` |
| Brain | Qwen4-35B-A3B via LM Studio `http://127.0.0.1:1234/v1` | `requests` |
| Controls | `jarvis/tools.py` â€” 11 allowlisted tools | stdlib |
| Approvals | Windows popup showing tool + exact arguments | stdlib (`ctypes`) |
| Text â†’ speech | Piper (optional) or Windows SAPI | stdlib / PowerShell |
| Audit | Every tool attempt logged to `jarvis_audit.jsonl` | stdlib |

## Setup

### 0. Local config
```powershell
Copy-Item jarvis.config.example.json jarvis.config.json
```
Edit the `allowlists` in `jarvis.config.json` for your own machine. This file is gitignored so personal paths never end up in the repository.

### 1. LM Studio (the brain)
1. Finish downloading `lmstudio-community/Qwen4-35B-A3B-GGUF` (`Q4_K_M`) â€” or the smaller `qwen/qwen4-35b-a3b` catalog bundle.
2. Load the model with these settings (important for 48 GB RAM + Radeon 780M):
   - **Keep Model in Memory: OFF**
   - **Try mmap(): ON**
   - **Context Length: 8192â€“16384**
   - **Flash Attention: ON**, **K/V cache: Q8_0**
   - **Reasoning Effort: Low** (or Enable Thinking: OFF)
   - Enable tool/function calling support if prompted.
3. Start the API server:
   ```powershell
   & "$env:USERPROFILE\.lmstudio\bin\lms.exe" server start
   ```
4. Find the exact model ID exposed by LM Studio:
   ```powershell
   Invoke-RestMethod http://127.0.0.1:1234/api/v1/models | ConvertTo-Json -Depth 4
   ```
   Set `model.default` in `jarvis.config.json` to that ID.

### 2. Jarvis
```powershell
pip install -r requirements.txt
# For voice input (wake word + mic transcription):
pip install -r requirements-voice.txt
# Optional, for exact volume percentage and display brightness:
pip install -r requirements-extras.txt
```

Check the connection and allowlists:
```powershell
python main.py --check
```

Try a text command (no mic needed):
```powershell
python main.py --text "list the files on my desktop"
```

Hands-free modes:
```powershell
python main.py --hotkey   # Ctrl+Alt+J anywhere, then speak (or type if voice deps missing)
python main.py --voice    # same + always-listening "hey_jarvis" wake word
```

## Safety model

- **Hard allowlists** (`allowlists` in `jarvis.config.json`):
  - `folders` â€” file reads/writes cannot escape these directories (resolved paths checked).
  - `apps` â€” only these app aliases can be launched or closed.
  - `commands` â€” PowerShell commands must match an allowlisted command *exactly*; shell metacharacters (`;`, `|`, `&`, backticks, `$`, encoded-command flags) are rejected. Executed with `shell=False`.
  - `urls` â€” optional URL-prefix restriction; otherwise plain http/https only.
- **Approval policy** (`approval`): `auto_safe_ask_rest` by default.
  - Auto-run: read files, list folders/apps, volume up/down/mute, web search, open URL, launch apps, read-only allowlisted commands.
  - Ask first (popup with exact arguments): write files, close apps, lock/sleep, other allowlisted commands. Timeout = **deny**.
  - Per-tool overrides available in `approval.tool_overrides` (`auto`, `ask`, `deny`).
- Every attempt is appended to `jarvis_audit.jsonl`.

## Customize

- `wake.hotkey` â€” change from `ctrl+alt+j`.
- `wake.wake_word` / `wake.threshold` â€” tune wake-word sensitivity.
- `model.fast` â€” set a snappier model ID (e.g. Muse-Glimmer) for everyday voice commands; switch in conversation with `/model <id>`.
- `tts.engine` â€” `auto` (Piper if configured, else SAPI), `piper`, `sapi`, or `none`.
- `tts.piper_exe` / `tts.piper_model` â€” paths to Piper binary and `.onnx` voice model.

## Run at Windows startup

Put a shortcut in `%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup` pointing to:

```powershell
pythonw.exe "C:\Users\Biraj\Documents\Experimental Projects\Jarvis\main.py" --voice
```

(Use `python.exe` instead if you want a console window for diagnostics.)

## Notes

- Everything except `web_search` / `open_url` runs fully offline; no prompts leave your machine.
- Qwen4-35B-A3B on the Radeon 780M iGPU will generate only a few tokens/sec. Keep context short, use low/off thinking, and consider Muse-Glimmer as the default voice model while reserving Qwen4 for harder requests.
- If the approval popup does not appear, check `jarvis_audit.jsonl` and `jarvis.log`.



