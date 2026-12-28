"""Silent one-click launcher for PoE 2 Command Center & Wraeclast Gothic Overlay.

Usage:
  pythonw launch_command_center.pyw                 # Backend + Web App + Gothic Overlay
  pythonw launch_command_center.pyw --overlay-only  # Backend + Gothic Overlay only
  pythonw launch_command_center.pyw --web-only      # Backend + Web App only
"""

from __future__ import annotations

import argparse
import ctypes
from pathlib import Path
import subprocess
import sys
import time
import urllib.request
import webbrowser

BASE_URL = "http://127.0.0.1:8000"
OVERLAY_TITLE = "PoE 2 Command Overlay"
CREATE_NO_WINDOW = 0x08000000


def is_backend_up(base_url: str = BASE_URL, timeout: float = 0.6) -> bool:
    """Return True when FastAPI responds HTTP 200 on /api/health."""
    try:
        with urllib.request.urlopen(f"{base_url.rstrip('/')}/api/health", timeout=timeout) as resp:
            return resp.status == 200
    except Exception:
        return False


def _pythonw_path(project_dir: Path) -> Path:
    cand = project_dir / ".venv" / "Scripts" / "pythonw.exe"
    if cand.is_file():
        return cand
    fallback = project_dir / ".venv" / "Scripts" / "python.exe"
    if fallback.is_file():
        return fallback
    return Path(sys.executable)


def ensure_backend_running(
    project_dir: Path,
    base_url: str = BASE_URL,
    wait_sec: float = 18.0,
) -> bool:
    """Start uvicorn silently if not already listening on port 8000."""
    if is_backend_up(base_url):
        return True

    log_dir = project_dir / "data"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / "server.log"
    exe = str(_pythonw_path(project_dir))
    flags = CREATE_NO_WINDOW if sys.platform == "win32" else 0

    with log_path.open("a", encoding="utf-8") as log_file:
        subprocess.Popen(
            [
                exe,
                "-m",
                "uvicorn",
                "backend.api:app",
                "--host",
                "127.0.0.1",
                "--port",
                "8000",
            ],
            cwd=str(project_dir),
            stdout=log_file,
            stderr=log_file,
            creationflags=flags,
            close_fds=True,
        )

    deadline = time.monotonic() + wait_sec
    while time.monotonic() < deadline:
        if is_backend_up(base_url):
            return True
        time.sleep(0.35)
    return is_backend_up(base_url)


def focus_existing_overlay() -> bool:
    """Bring existing overlay window to front if already running."""
    if sys.platform != "win32":
        return False
    try:
        user32 = ctypes.windll.user32
        hwnd = user32.FindWindowW(None, OVERLAY_TITLE)
        if hwnd:
            user32.ShowWindow(hwnd, 9)  # SW_RESTORE
            user32.SetForegroundWindow(hwnd)
            return True
    except Exception:
        pass
    return False


def launch_overlay(project_dir: Path) -> None:
    """Launch native Edge WebView2 Wraeclast Gothic Overlay unless already open."""
    if focus_existing_overlay():
        return
    exe = str(_pythonw_path(project_dir))
    flags = CREATE_NO_WINDOW if sys.platform == "win32" else 0
    subprocess.Popen(
        [exe, str(project_dir / "overlay_webview.py")],
        cwd=str(project_dir),
        creationflags=flags,
        close_fds=True,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="PoE 2 Command Center One-Click Launcher")
    parser.add_argument("--overlay-only", action="store_true", help="Launch only the Wraeclast Gothic Overlay")
    parser.add_argument("--web-only", action="store_true", help="Launch only the Web App")
    args = parser.parse_args(argv)

    project_dir = Path(__file__).resolve().parent
    ensure_backend_running(project_dir, BASE_URL)

    if args.overlay_only:
        launch_overlay(project_dir)
    elif args.web_only:
        webbrowser.open(f"{BASE_URL}/")
    else:
        webbrowser.open(f"{BASE_URL}/")
        launch_overlay(project_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
