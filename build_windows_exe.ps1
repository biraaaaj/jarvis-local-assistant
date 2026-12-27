# Builds a standalone Jarvis.exe (Windows) using PyInstaller.
# Run: powershell -ExecutionPolicy Bypass -File .\build_windows_exe.ps1
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

$py = (Get-Command python -ErrorAction SilentlyContinue).Source
if (-not $py) { throw "Python not found on PATH." }

if (-not (Test-Path ".venv")) { & $py -m venv .venv }
$venvPy = Join-Path $root ".venv\Scripts\python.exe"
& $venvPy -m pip install --upgrade pip
& $venvPy -m pip install -r requirements.txt pyinstaller

# --noconsole gives a clean app-like feel (no terminal window). Use --console for debugging.
& $venvPy -m PyInstaller --noconfirm --clean --noconsole --onefile --name Jarvis `
  --add-data "jarvis.config.example.json;." `
  main.py

# Place a portable bundle next to the exe
$dist = Join-Path $root "dist"
Copy-Item (Join-Path $root "jarvis.config.example.json") (Join-Path $dist "jarvis.config.example.json") -Force
if (Test-Path (Join-Path $root "jarvis.config.json")) {
  Copy-Item (Join-Path $root "jarvis.config.json") (Join-Path $dist "jarvis.config.json") -Force
}
@"
Jarvis portable folder
======================
1. Start LM Studio and load model: llama-3.2-3b-instruct (or change jarvis.config.json).
2. Run Jarvis.exe --ui   (or double-click a shortcut you create to: Jarvis.exe --ui)
   Other modes: Jarvis.exe --voice | --hotkey | --text "hello"
3. Edit jarvis.config.json to set your allowlisted folders/apps/commands.
4. jarvis_audit.jsonl will be created next to the exe for audit logging.

Voice note: the .exe built with core deps supports text + hotkey + TTS (SAPI/Piper).
For mic/wake-word STT in the EXE, build on a machine with voice deps installed, or run from source (install_windows.ps1).
"@ | Set-Content (Join-Path $dist "README_PORTABLE.txt") -Encoding UTF8

Write-Host "Built: $dist\Jarvis.exe" -ForegroundColor Green
