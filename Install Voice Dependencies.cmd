@echo off
cd /d "%~dp0"
echo Installing Jarvis voice dependencies...
python -m pip install -r requirements.txt
python -m pip install -r requirements-voice.txt
echo.
echo Done. You can now use "Jarvis (Voice)" from the Desktop/Start Menu.
pause
