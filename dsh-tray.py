#!/usr/bin/env python3
"""DSH Tray - Windows system-tray helper for DSH running inside WSL2.

Features
--------
* Auto-start DSH in WSL when launched (if not already running).
* Open the current tokenized DSH URL in the default browser.
* Restart / Stop DSH from the tray menu.
* Open the DSH log in Notepad++ (falls back to Notepad).
* Exit the tray helper without stopping DSH.

Design notes
------------
DSH is managed by a **systemd user service** inside WSL, not by a background
shell process.  A process spawned from ``wsl.exe`` dies with the WSL session,
so the service is the only reliable way to keep DSH alive.  This helper only
issues ``systemctl --user`` commands.

The token URL is read from ``~/dsh-logs/dsh-url.txt``, which is written by the
service wrapper on every start.  It is never truncated on a failed start, so
a bad launch cannot destroy the last known-good URL.

Portability
-----------
Nothing about a particular machine is hardcoded.  The WSL user and home
directory are detected at runtime via ``wsl.exe -e bash -lc``.  Override them
with environment variables ``DSH_WSL_USER`` / ``DSH_WSL_HOME``, or with an
optional ``config.json`` placed next to this script (or next to the .exe).

The whole thing is packed into a single .exe with PyInstaller (see build.bat).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

from PIL import Image
import pystray
from pystray import MenuItem as Item

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

def resource_path(relative: str) -> str:
    """Resolve a bundled resource, both in source and in a frozen exe."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return os.path.join(sys._MEIPASS, relative)
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), relative)


def _load_config() -> dict:
    """Optional config.json: {"wsl_distro": ..., "wsl_user": ..., ...}."""
    path = Path(resource_path("config.json"))
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


CFG = _load_config()

# Environment variables win over config.json, which wins over auto-detection.
WSL_DISTRO = os.environ.get("WSL_DISTRO") or CFG.get("wsl_distro") or ""
DSH_SERVICE = os.environ.get("DSH_SERVICE") or CFG.get("service") or "dsh.service"
DSH_PORT = int(os.environ.get("DSH_PORT") or CFG.get("port") or 3080)
TOKEN_RE = re.compile(r"(https?://[^\s]+?token=[A-Za-z0-9_-]+)")
ICON_FILE = resource_path("icon.png")

_WSL_CTX: tuple[str, str] | None = None


# Windows: suppress the console window that would otherwise flash for every
# wsl.exe invocation.  CREATE_NO_WINDOW works even for a --noconsole exe.
_NO_WINDOW = 0
if os.name == "nt":
    _NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)


def wsl_bash(script: str, timeout: int = 60) -> subprocess.CompletedProcess:
    """Run a bash snippet inside a WSL distro, non-interactively."""
    cmd = ["wsl.exe"]
    if WSL_DISTRO:
        cmd += ["-d", WSL_DISTRO]
    cmd += ["-e", "bash", "-lc", script]
    kwargs = dict(
        capture_output=True,
        text=True,
        timeout=timeout,
        encoding="utf-8",
        errors="replace",
    )
    if os.name == "nt":
        kwargs["creationflags"] = _NO_WINDOW
    try:
        return subprocess.run(cmd, **kwargs)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(cmd, -1, "", "timeout")
    except FileNotFoundError:
        return subprocess.CompletedProcess(cmd, -1, "", "wsl.exe not found")


def wsl_ctx() -> tuple[str, str]:
    """Return (user, home) of the target WSL distro; detected once."""
    global _WSL_CTX
    if _WSL_CTX is None:
        r = wsl_bash('printf "%s\\n%s" "$(whoami)" "$HOME"')
        lines = [ln.strip() for ln in r.stdout.splitlines() if ln.strip()]
        user = os.environ.get("DSH_WSL_USER") or CFG.get("wsl_user")
        home = os.environ.get("DSH_WSL_HOME") or CFG.get("wsl_home")
        if not user:
            user = lines[0] if lines else "root"
        if not home:
            home = lines[1] if len(lines) > 1 else (
                "/root" if user == "root" else f"/home/{user}"
            )
        _WSL_CTX = (user, home.rstrip("/"))
    return _WSL_CTX


def dsh_log() -> str:
    return f"{wsl_ctx()[1]}/dsh-logs/web.log"


def dsh_url_file() -> str:
    return f"{wsl_ctx()[1]}/dsh-logs/dsh-url.txt"


# ---------------------------------------------------------------------------
# DSH control
# ---------------------------------------------------------------------------

def dsh_is_running() -> bool:
    """Check whether the DSH systemd user service is active."""
    r = wsl_bash(f"systemctl --user is-active {DSH_SERVICE} 2>/dev/null")
    return r.stdout.strip() == "active"


def get_token_url() -> str | None:
    """Read the current tokenized URL: prefer dsh-url.txt, fall back to log."""
    r = wsl_bash(f"cat {dsh_url_file()} 2>/dev/null | tail -n 1")
    url = r.stdout.strip()
    if url and TOKEN_RE.search(url):
        return url
    r = wsl_bash(f"tail -n 200 {dsh_log()} 2>/dev/null")
    matches = TOKEN_RE.findall(r.stdout)
    return matches[-1] if matches else None


def get_url_file_mtime() -> str:
    """mtime of dsh-url.txt, used to detect that a fresh token was written."""
    r = wsl_bash(f"stat -c %Y {dsh_url_file()} 2>/dev/null || echo 0")
    return r.stdout.strip()


def _wait_for_fresh_token(before: str, timeout: int = 45) -> str | None:
    """Wait (inside a single WSL call) until dsh-url.txt is refreshed.

    Doing the polling in bash rather than in Python means exactly one wsl.exe
    process is spawned for the whole wait, instead of one per second.
    """
    url_file = dsh_url_file()
    script = (
        f'for i in $(seq 1 {timeout}); do '
        f'  now=$(stat -c %Y "{url_file}" 2>/dev/null || echo 0); '
        f'  if [ "$now" != "{before}" ] && [ "$now" != "0" ]; then '
        f'    cat "{url_file}"; exit 0; '
        f'  fi; '
        f'  sleep 1; '
        f'done; '
        f'cat "{url_file}" 2>/dev/null'
    )
    # Allow a little more than the in-loop timeout for WSL cold start.
    r = wsl_bash(script, timeout=timeout + 90)
    url = r.stdout.strip().splitlines()[-1].strip() if r.stdout.strip() else ""
    if url and TOKEN_RE.search(url):
        return url
    return get_token_url()


def _ensure_wsl_up() -> None:
    """Warm up WSL if the VM is stopped, so later calls are fast.

    Booting the distro takes several seconds; doing it once up-front (with a
    generous timeout) avoids every subsequent call timing out.
    """
    wsl_bash("true", timeout=120)


def start_dsh() -> str | None:
    """Start the DSH systemd user service and wait for a fresh token URL."""
    _ensure_wsl_up()
    before = get_url_file_mtime()
    wsl_bash(f"systemctl --user start {DSH_SERVICE} 2>/dev/null || true", timeout=120)
    return _wait_for_fresh_token(before)


def stop_dsh() -> None:
    """Stop the DSH systemd user service (clean, no stray processes)."""
    wsl_bash(f"systemctl --user stop {DSH_SERVICE} 2>/dev/null || true")


def restart_dsh() -> str | None:
    """Restart via systemd; wait for the new token and return it."""
    _ensure_wsl_up()
    before = get_url_file_mtime()
    wsl_bash(f"systemctl --user restart {DSH_SERVICE} 2>/dev/null || true", timeout=120)
    return _wait_for_fresh_token(before)


def open_browser(url: str | None = None) -> bool:
    url = url or get_token_url()
    if not url:
        return False
    webbrowser.open(url, new=2)
    return True


def find_notepadpp() -> str | None:
    found = shutil.which("notepad++.exe")
    if found:
        return found
    candidates = [
        Path(os.environ.get("ProgramFiles", "")) / "Notepad++" / "notepad++.exe",
        Path(os.environ.get("ProgramFiles(x86)", "")) / "Notepad++" / "notepad++.exe",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Notepad++" / "notepad++.exe",
        Path("C:/Program Files/Notepad++/notepad++.exe"),
        Path("C:/Program Files (x86)/Notepad++/notepad++.exe"),
    ]
    for p in candidates:
        if p.exists():
            return str(p)
    return None


def open_log() -> None:
    # Ask WSL for a Windows-visible path via wslpath.
    r = wsl_bash(f"wslpath -w {dsh_log()} 2>/dev/null || echo ''")
    lines = [ln.strip() for ln in r.stdout.splitlines() if ln.strip()]
    win_path = lines[-1] if lines else ""
    if not win_path or not os.path.exists(win_path):
        return
    editor = find_notepadpp() or "notepad.exe"
    subprocess.Popen([editor, win_path])


# ---------------------------------------------------------------------------
# Tray application
# ---------------------------------------------------------------------------

class DshTray:
    def __init__(self) -> None:
        self.icon = None
        image = Image.open(ICON_FILE).convert("RGBA")
        self.image = image.resize((64, 64), Image.LANCZOS)

    def _tooltip(self) -> str:
        state = "运行中" if dsh_is_running() else "已停止"
        return f"DSH Tray ({state}) - 端口 {DSH_PORT}"

    def _update_icon(self) -> None:
        if self.icon:
            self.icon.title = self._tooltip()

    def _show_error(self, msg: str) -> None:
        try:
            self.icon.notify(msg, "DSH Tray")
        except Exception:
            pass

    # -- menu actions -------------------------------------------------------
    def on_open(self, icon=None, item=None) -> None:
        threading.Thread(target=self._open_worker, daemon=True).start()

    def _open_worker(self) -> None:
        url = get_token_url()
        if not url:
            if dsh_is_running():
                self._show_error("未找到 token URL，尝试重启 DSH")
                url = restart_dsh()
            else:
                url = start_dsh()
        if url and not open_browser(url):
            self._show_error("无法打开浏览器")
        self._update_icon()

    def on_restart(self, icon=None, item=None) -> None:
        threading.Thread(target=self._restart_worker, daemon=True).start()

    def _restart_worker(self) -> None:
        url = restart_dsh()
        if url:
            open_browser(url)
        else:
            self._show_error("重启超时，请检查 WSL 日志")
        self._update_icon()

    def on_stop(self, icon=None, item=None) -> None:
        threading.Thread(target=self._stop_worker, daemon=True).start()

    def _stop_worker(self) -> None:
        stop_dsh()
        self._show_error("DSH 已停止")
        self._update_icon()

    def on_log(self, icon=None, item=None) -> None:
        threading.Thread(target=open_log, daemon=True).start()

    def on_exit(self, icon=None, item=None) -> None:
        # Exit only the tray helper; DSH keeps running in WSL.
        if self.icon:
            self.icon.stop()

    def run(self) -> None:
        menu = pystray.Menu(
            Item("打开 DSH", self.on_open),
            Item("重启 DSH", self.on_restart),
            Item("停止 DSH", self.on_stop),
            Item("打开日志文件", self.on_log),
            pystray.Menu.SEPARATOR,
            Item("退出（保持 DSH 运行）", self.on_exit),
        )
        self.icon = pystray.Icon("dsh-tray", self.image, self._tooltip(), menu)
        self.icon.run()


def main() -> None:
    tray = DshTray()

    def bootstrap() -> None:
        if not dsh_is_running():
            url = start_dsh()
        else:
            url = get_token_url()
        if url:
            open_browser(url)
        tray._update_icon()

    threading.Thread(target=bootstrap, daemon=True).start()
    tray.run()


if __name__ == "__main__":
    main()
