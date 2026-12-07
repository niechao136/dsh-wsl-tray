@echo off
REM Install the Windows-side WSL keep-alive helper.
REM
REM WHY: WSL2 is a real VM. When no WSL process is running, Windows shuts the VM
REM down after a short idle period -- which kills DSH running inside it. Keeping
REM one long-lived process alive inside WSL prevents that auto-shutdown, so DSH
REM stays online even after you close every terminal window.
REM
REM This creates a VBS launcher in the user's Startup folder. It runs
REM `wsl -e bash -lc "exec sleep infinity"` with window mode 0 (hidden), so there
REM is no console window flash and no admin rights are required.

setlocal
set "VBS=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\DSH-WSL-KeepAlive.vbs"

echo [1/2] Writing keep-alive launcher:
echo       %VBS%
> "%VBS%" echo ' DSH WSL KeepAlive
>> "%VBS%" echo ' Starts a long-running WSL process with a hidden window (0 = hidden, False = don't wait).
>> "%VBS%" echo ' While any WSL process runs, Windows will not auto-shut-down the WSL2 VM,
>> "%VBS%" echo ' so DSH inside WSL stays online even after all terminals are closed.
>> "%VBS%" echo Set ws = CreateObject("WScript.Shell")
>> "%VBS%" echo ws.Run "wsl.exe -e bash -lc ""exec sleep infinity""", 0, False

echo [2/2] Starting it now...
wscript.exe "%VBS%"

echo.
echo [OK] Keep-alive installed and started.
echo      It will start automatically at every Windows logon.
echo      To remove: delete the .vbs file above.
endlocal
