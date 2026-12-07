@echo off
REM Build dsh-tray.exe (single file) from source.
REM Requires Python 3.10+ on PATH with pystray, Pillow, PyInstaller installed.
REM See README.md for setup instructions.

setlocal
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Python not found on PATH.
    exit /b 1
)

REM Create a virtual environment on first build, reuse afterwards.
if not exist ".venv\Scripts\python.exe" (
    echo [1/4] Creating virtual environment...
    python -m venv .venv
)

echo [2/4] Installing/updating build dependencies...
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q pystray Pillow pyinstaller
if errorlevel 1 exit /b 1

echo [3/4] Generating tray.ico from icon.png...
".venv\Scripts\python.exe" -c "from PIL import Image; im=Image.open('icon.png').convert('RGBA'); im.save('tray.ico', sizes=[(16,16),(32,32),(48,48),(64,64)])"
if errorlevel 1 exit /b 1

echo [4/4] Building single-file exe...
".venv\Scripts\python.exe" -m PyInstaller --onefile --noconsole --name dsh-tray ^
  --add-data "icon.png;." --icon "tray.ico" dsh-tray.py
if errorlevel 1 exit /b 1

echo.
echo [OK] Built: %~dp0dist\dsh-tray.exe
endlocal
