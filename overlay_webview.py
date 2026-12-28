"""overlay_webview.py — Native Windows Edge WebView2 PoE 2 Inventory & Craft Overlay.

Renders the Obsidian Gold × Apple Liquid Glass React overlay (`/?overlay=1`) inside a
frameless always-on-top pywebview window using Windows 11's built-in WebView2 runtime.
Reuses the proven 64-bit Win32 F9 / Ctrl+Alt+C global hotkeys from companion_hud.py.
"""

from __future__ import annotations

import ctypes
import json
import queue
import socket
import sys
import threading
import time
from typing import Any
import urllib.request
import webbrowser

from companion_hud import _start_hotkey_thread, stop_hotkey_thread

BASE_API_URL = "http://127.0.0.1:8000"
VITE_OVERLAY_URL = "http://127.0.0.1:5173/?overlay=1"
STATIC_OVERLAY_URL = f"{BASE_API_URL}/?overlay=1"

FULL_W, FULL_H = 510, 860
COMPACT_W, COMPACT_H = 510, 110
MINI_W, MINI_H = 310, 40


def is_poe2_item_text(text: str) -> bool:
    """Return True if clipboard text looks like a copied PoE 2 item."""
    if not text or len(text) < 20:
        return False
    return ("Item Class:" in text and "Rarity:" in text) or ("Rarity:" in text and "--------" in text)


def _read_win32_clipboard() -> str:
    """Read Unicode text from Windows clipboard safely via stdlib ctypes."""
    if sys.platform != "win32":
        return ""
    CF_UNICODETEXT = 13
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    user32.OpenClipboard.argtypes = [ctypes.c_void_p]
    user32.OpenClipboard.restype = ctypes.c_bool
    user32.GetClipboardData.argtypes = [ctypes.c_uint]
    user32.GetClipboardData.restype = ctypes.c_void_p
    user32.CloseClipboard.restype = ctypes.c_bool
    kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalUnlock.restype = ctypes.c_bool

    if not user32.OpenClipboard(None):
        return ""
    try:
        handle = user32.GetClipboardData(CF_UNICODETEXT)
        if not handle:
            return ""
        ptr = kernel32.GlobalLock(handle)
        if not ptr:
            return ""
        try:
            return ctypes.wstring_at(ptr)
        finally:
            kernel32.GlobalUnlock(handle)
    except Exception:
        return ""
    finally:
        user32.CloseClipboard()


def _port_open(host: str, port: int, timeout: float = 0.35) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _http_ok(url: str, timeout: float = 0.5) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            return resp.status == 200
    except Exception:
        return False


def resolve_overlay_url() -> str:
    """Prefer FastAPI production single-port server (:8000/?overlay=1); fallback to Vite :5173."""
    if "--dev" in sys.argv and _port_open("127.0.0.1", 5173):
        return VITE_OVERLAY_URL
    if _http_ok(f"{BASE_API_URL}/api/health") and _http_ok(STATIC_OVERLAY_URL):
        return STATIC_OVERLAY_URL
    if _port_open("127.0.0.1", 5173):
        return VITE_OVERLAY_URL
    return STATIC_OVERLAY_URL


def _post_json(url: str, payload: dict[str, Any], timeout: float = 5.0) -> dict[str, Any] | None:
    try:
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception:
        return None


class OverlayBridge:
    """JS-callable native window & clipboard bridge exposed as `window.pywebview.api`."""

    def __init__(self, base_url: str = BASE_API_URL) -> None:
        self.base_url = base_url
        self._window: Any = None
        self._visible = True
        self._minimized = False
        self._compact = False
        self._sync_armed = False
        self._last_clip = ""
        self._stop_event = threading.Event()
        self._hotkey_queue: queue.Queue = queue.Queue()
        self._hotkey_thread: Any = None

    def attach_window(self, window: Any) -> None:
        self._window = window

    def _emit_js(self, event_type: str, payload: Any = None) -> None:
        if self._window is None:
            return
        try:
            js_payload = json.dumps(payload)
            js_type = json.dumps(event_type)
            self._window.evaluate_js(
                f"window.__poe2OverlayEvent && window.__poe2OverlayEvent({js_type}, {js_payload});"
            )
        except Exception:
            pass

    def _resize(self, w: int, h: int) -> None:
        if self._window is not None:
            try:
                self._window.resize(w, h)
            except Exception:
                pass

    def toggle_minimize(self) -> dict[str, Any]:
        """Toggle sleek 310x40 mini-pill vs full overlay (NEVER withdraws window)."""
        self._minimized = not self._minimized
        if self._minimized:
            self._compact = False
            self._resize(MINI_W, MINI_H)
        else:
            self._resize(FULL_W, FULL_H)
        self._emit_js("mode_changed", {"minimized": self._minimized, "compact": self._compact})
        return {"minimized": self._minimized, "compact": self._compact}

    def toggle_compact(self) -> dict[str, Any]:
        """Toggle 480x110 compact strip vs full overlay."""
        if self._minimized:
            self._minimized = False
            self._compact = True
        else:
            self._compact = not self._compact
        if self._compact:
            self._resize(COMPACT_W, COMPACT_H)
        else:
            self._resize(FULL_W, FULL_H)
        self._emit_js("mode_changed", {"minimized": self._minimized, "compact": self._compact})
        return {"minimized": self._minimized, "compact": self._compact}

    def set_sync_gear_mode(self, enabled: bool) -> dict[str, Any]:
        self._sync_armed = bool(enabled)
        if self._sync_armed:
            self._last_clip = _read_win32_clipboard()
        return {"sync_armed": self._sync_armed}

    def read_clipboard(self) -> str:
        return _read_win32_clipboard()

    def open_external(self, url: str) -> dict[str, bool]:
        if url and url.startswith(("http://", "https://")):
            webbrowser.open(url)
            return {"ok": True}
        return {"ok": False}

    def close(self) -> None:
        self._stop_event.set()
        stop_hotkey_thread(self._hotkey_thread)
        if self._window is not None:
            try:
                self._window.destroy()
            except Exception:
                pass

    def _hotkey_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                msg = self._hotkey_queue.get(timeout=0.15)
            except queue.Empty:
                continue
            mtype = msg.get("type")
            if mtype == "toggle" and self._window is not None:
                try:
                    if self._visible:
                        self._window.hide()
                        self._visible = False
                    else:
                        self._window.show()
                        self._visible = True
                except Exception:
                    pass
            elif mtype == "eval_clip":
                if not self._visible and self._window is not None:
                    try:
                        self._window.show()
                        self._visible = True
                    except Exception:
                        pass
                if self._minimized:
                    self.toggle_minimize()
                if self._compact:
                    self.toggle_compact()
                txt = _read_win32_clipboard()
                if txt.strip():
                    self._emit_js("eval_clip", txt)

    def _sync_clipboard_loop(self) -> None:
        while not self._stop_event.is_set():
            if self._sync_armed:
                txt = _read_win32_clipboard()
                if txt and txt != self._last_clip and is_poe2_item_text(txt):
                    self._last_clip = txt
                    res = _post_json(f"{self.base_url}/api/overlay/sync-slot", {"item_text": txt})
                    if res and res.get("ok"):
                        slot = res.get("slot", "")
                        nm = ((res.get("inventory") or {}).get("slots") or {}).get(slot, {})
                        self._emit_js("gear_synced", {"slot": slot, "name": (nm or {}).get("name", "")})
            time.sleep(0.35)

    def start_background_workers(self) -> None:
        self._hotkey_thread = _start_hotkey_thread(self._hotkey_queue, self._stop_event)
        threading.Thread(target=self._hotkey_loop, daemon=True, name="WebViewHotkeyLoop").start()
        threading.Thread(target=self._sync_clipboard_loop, daemon=True, name="WebViewSyncGear").start()


def main() -> None:
    import webview

    url = resolve_overlay_url()
    bridge = OverlayBridge()
    win = webview.create_window(
        "PoE 2 Command Overlay",
        url,
        js_api=bridge,
        width=FULL_W,
        height=FULL_H,
        x=40,
        y=40,
        frameless=True,
        easy_drag=False,
        on_top=True,
        background_color="#090b10",
    )
    bridge.attach_window(win)

    def _on_loaded() -> None:
        bridge.start_background_workers()

    win.events.loaded += _on_loaded
    webview.start(gui="edgechromium")
    bridge._stop_event.set()
    stop_hotkey_thread(bridge._hotkey_thread)


if __name__ == "__main__":
    main()
