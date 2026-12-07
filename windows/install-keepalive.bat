@echo off
REM Install the Windows-side WSL keep-alive helper.
REM
REM WHY THIS IS NEEDED
REM   WSL2 is a real (lightweight) VM. Once no WSL process remains, Windows
REM   shuts the VM down after a short idle period -- taking systemd and DSH
REM   with it. That is why "close every terminal -> DSH goes offline" happens
REM   by default. Keeping one process attached to the VM prevents the
REM   auto-shutdown, so DSH stays online.
REM
REM HOW IT WORKS
REM   A VBS launcher in the user's Startup folder runs
REM       wsl.exe -d <distro> --exec /bin/sleep infinity
REM   with window mode 0 (hidden) and no wait.
REM
REM   The important detail is `--exec` rather than `-e bash -lc ...`:
REM   with `--exec`, wsl.exe itself stays resident and keeps holding the VM
REM   open. With `-e bash -lc`, wsl.exe exits as soon as the shell finishes,
REM   Windows sees no WSL process, and the VM gets reclaimed anyway.
REM
REM No administrator rights are required.

setlocal
set "DISTRO=%~1"
if "%DISTRO%"=="" set "DISTRO=Ubuntu"

set "VBS=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\DSH-WSL-KeepAlive.vbs"

echo [1/2] Writing keep-alive launcher for distro "%DISTRO%":
echo       %VBS%
> "%VBS%" echo ' DSH WSL KeepAlive
>> "%VBS%" echo ' Keeps a wsl.exe process permanently attached so the WSL2 VM
>> "%VBS%" echo ' is not auto-shut-down, which would stop DSH running inside it.
>> "%VBS%" echo ' --exec (not -e bash -lc) is required: wsl.exe must stay resident.
>> "%VBS%" echo Set ws = CreateObject("WScript.Shell")
>> "%VBS%" echo ws.Run "wsl.exe -d %DISTRO% --exec /bin/sleep infinity", 0, False

echo [2/2] Starting it now (hidden window)...
wscript.exe "%VBS%"

echo.
echo [OK] Keep-alive installed and started for "%DISTRO%".
echo      It starts automatically at every Windows logon.
echo      To remove: delete the .vbs file shown above.
echo.
echo      Usage: install-keepalive.bat [DistroName]   (default: Ubuntu)
endlocal
