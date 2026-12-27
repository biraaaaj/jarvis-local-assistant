# Installs Jarvis locally (Windows). Creates venv, installs deps, creates shortcuts.
# Run: powershell -ExecutionPolicy Bypass -File .\install_windows.ps1
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

Write-Host "== Jarvis local install ==" -ForegroundColor Cyan
$py = (Get-Command python -ErrorAction SilentlyContinue).Source
if (-not $py) { throw "Python 3.11+ not found on PATH. Install Python first." }
Write-Host "Using Python: $py"

if (-not (Test-Path ".venv")) {
  Write-Host "Creating virtual environment..."
  & $py -m venv .venv
}
$venvPy = Join-Path $root ".venv\Scripts\python.exe"
& $venvPy -m pip install --upgrade pip
& $venvPy -m pip install -r requirements.txt

$voice = Read-Host "Install voice dependencies (mic + wake word + local STT)? [y/N]"
if ($voice -match '^(y|yes)$') {
  & $venvPy -m pip install -r requirements-voice.txt
}

if (-not (Test-Path "jarvis.config.json")) {
  Copy-Item "jarvis.config.example.json" "jarvis.config.json"
  Write-Host "Created jarvis.config.json - edit allowlists for your machine."
}

# Shortcuts
$wsh = New-Object -ComObject WScript.Shell
$desktop = [Environment]::GetFolderPath("Desktop")
$startMenu = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs"
function Make-Shortcut($path, $target, $args, $workdir, $desc) {
  $s = $wsh.CreateShortcut($path)
  $s.TargetPath = $target
  $s.Arguments = $args
  $s.WorkingDirectory = $workdir
  $s.Description = $desc
  $s.IconLocation = "$env:SystemRoot\System32\SHELL32.dll,167"
  $s.Save()
}
Make-Shortcut (Join-Path $desktop "Jarvis.lnk") $venvPy "`"$root\main.py`" --ui" $root "Jarvis local assistant (UI)"
Make-Shortcut (Join-Path $startMenu "Jarvis.lnk") $venvPy "`"$root\main.py`" --ui" $root "Jarvis local assistant (UI)"
Make-Shortcut (Join-Path $startMenu "Jarvis (Voice).lnk") $venvPy "`"$root\main.py`" --voice" $root "Jarvis voice mode"

$startup = Read-Host "Start Jarvis at Windows sign-in (hotkey mode)? [y/N]"
if ($startup -match '^(y|yes)$') {
  $runKey = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run"
  Set-ItemProperty -Path $runKey -Name "Jarvis" -Value "`"$venvPy`" `"$root\main.py`" --hotkey"
  Write-Host "Startup entry added. Remove via Task Manager > Startup or the Run registry key."
}

Write-Host ""
Write-Host "Install complete." -ForegroundColor Green
Write-Host "Next: start LM Studio and load model 'llama-3.2-3b-instruct', then launch Jarvis from Desktop/Start Menu."
Write-Host "Test: .\.venv\Scripts\python.exe main.py --check"
