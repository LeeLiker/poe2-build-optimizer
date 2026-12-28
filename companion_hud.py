"""
companion_hud.py — Live In-Game PoE 2 Ctrl+C Companion HUD
Talks to local FastAPI Command Center at http://127.0.0.1:8000
"""

import json
import re
import sys
import threading
import queue
import ctypes
import ctypes.wintypes
import tkinter as tk
import urllib.request
import urllib.parse
import urllib.error
import webbrowser
from typing import Any

# ---------------------------------------------------------------------------
# Pure-Python helpers (testable without GUI / Windows)
# ---------------------------------------------------------------------------

WEAPON_TYPES = {
    "wand", "staff", "sceptre", "sceptre", "bow", "crossbow",
    "mace", "spear", "quarterstaff", "sword", "axe", "dagger",
    "claw", "flail",
}

OFFHAND_TYPES = {"shield", "focus", "foci", "quiver", "buckler"}

SLOT_MAP = {
    "wand": "Weapon 1",
    "quarterstaff": "Weapon 1",
    "quarterstaves": "Weapon 1",
    "staff": "Weapon 1",
    "staves": "Weapon 1",
    "sceptre": "Weapon 1",
    "crossbow": "Weapon 1",
    "bow": "Weapon 1",
    "mace": "Weapon 1",
    "spear": "Weapon 1",
    "sword": "Weapon 1",
    "axe": "Weapon 1",
    "dagger": "Weapon 1",
    "claw": "Weapon 1",
    "flail": "Weapon 1",
    "shield": "Weapon 2",
    "focus": "Weapon 2",
    "foci": "Weapon 2",
    "quiver": "Weapon 2",
    "buckler": "Weapon 2",
    "helmet": "Helmet",
    "helm": "Helmet",
    "body armour": "Body Armour",
    "gloves": "Gloves",
    "boots": "Boots",
    "amulet": "Amulet",
    "ring": "Ring 1",
    "belt": "Belt",
}


def detect_item_slot(item_text: str) -> str:
    """Parse PoE 2 clipboard item text and map to PoB2 slot name."""
    if not item_text or not item_text.strip():
        return ""

    # Try to find "Item Class:" line first
    class_match = re.search(r"Item Class:\s*(.+)", item_text, re.IGNORECASE)
    if class_match:
        class_line = class_match.group(1).strip().lower()
        # Check for exact slot mappings
        for keyword, slot in SLOT_MAP.items():
            if keyword in class_line:
                return slot

    # Fallback: scan all lines for known keywords
    lower_text = item_text.lower()
    for keyword, slot in SLOT_MAP.items():
        if keyword in lower_text:
            return slot

    return "Weapon 1"


def extract_item_name(item_text: str) -> tuple[str, str]:
    """
    Extract (name, rarity) from PoE 2 clipboard item text.
    Strips Item Class: and Rarity: lines, reads next non-empty line(s).
    """
    if not item_text or not item_text.strip():
        return ("", "")

    lines = item_text.strip().splitlines()
    rarity = ""
    name = ""

    for i, line in enumerate(lines):
        stripped = line.strip()
        if not stripped:
            continue

        # Check for Rarity line
        rarity_match = re.match(r"Rarity:\s*(.+)", stripped, re.IGNORECASE)
        if rarity_match:
            rarity = rarity_match.group(1).strip()
            continue

        # Skip Item Class line
        if re.match(r"Item Class:", stripped, re.IGNORECASE):
            continue

        # Skip other metadata lines (Quality, Sockets, Links, etc.)
        if re.match(r"(Quality|Sockets|Links|Level|Requirements|Notes|Corrupted|Mirrored|Influence|Elder|Shaper|Warlord|Huntress|Hunter|Crusader|Redeemer|Templar|Fractured|Synthesised|Fossilised|Tainted)", stripped, re.IGNORECASE):
            continue

        # First non-metadata line is likely the item name
        if not name:
            name = stripped
            break

    return (name, rarity)


def compute_hud_verdict(
    dps_pct: float,
    ehp_pct: float,
    price_div: float | None = None,
    req_met: bool = True,
) -> dict[str, Any]:
    """Compute verdict dict from DPS/EHP deltas."""
    score = float(dps_pct) + 0.8 * float(ehp_pct)

    if not req_met:
        return {
            "verdict": "SKIP / SELL",
            "color": "#f87171",
            "reason": "Attribute requirements not met",
            "score": round(score, 2),
        }

    if score >= 1.5 or dps_pct >= 2.0 or ehp_pct >= 2.5:
        reason_parts = [f"Upgrade ({score:+.1f}%)"]
        if price_div is not None:
            reason_parts.append(f"— worth ~{price_div:.2f} div")
        return {
            "verdict": "EQUIP",
            "color": "#34d399",
            "reason": " ".join(reason_parts),
            "score": round(score, 2),
        }

    if score >= -1.0:
        return {
            "verdict": "SIDEGRADE",
            "color": "#fbbf24",
            "reason": f"Sidegrade ({score:+.1f}%)",
            "score": round(score, 2),
        }

    # Downgrade
    if price_div is not None and price_div >= 0.5:
        return {
            "verdict": "SKIP / SELL",
            "color": "#f87171",
            "reason": f"Downgrade ({score:+.1f}%) — worth ~{price_div:.2f} div",
            "score": round(score, 2),
        }
    return {
        "verdict": "SKIP / SELL",
        "color": "#f87171",
        "reason": f"Downgrade ({score:+.1f}%)",
        "score": round(score, 2),
    }


def evaluate_item_against_api(
    item_text: str,
    build_input: str,
    base_url: str = "http://127.0.0.1:8000",
) -> dict[str, Any]:
    """
    POST item to /api/gear/compare, optionally fetch unique price, compute verdict.
    Returns structured result dict.
    """
    result: dict[str, Any] = {
        "ok": False,
        "slot": "",
        "name": "",
        "rarity": "",
        "delta": {},
        "price_div": None,
        "price_ex": None,
        "listing_count": None,
        "verdict": None,
        "error": None,
    }

    if not item_text or not item_text.strip():
        result["error"] = "Empty item text"
        return result

    slot = detect_item_slot(item_text)
    name, rarity = extract_item_name(item_text)
    result["slot"] = slot
    result["name"] = name
    result["rarity"] = rarity

    # POST to gear compare endpoint
    payload = json.dumps({
        "build_input": build_input,
        "slot": slot,
        "item_text": item_text,
    }).encode("utf-8")

    try:
        req = urllib.request.Request(
            f"{base_url}/api/gear/compare",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=15.0) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        result["delta"] = data
        result["ok"] = True
    except urllib.error.URLError as e:
        result["error"] = f"API connection error: {e}"
        return result
    except Exception as e:
        result["error"] = f"API error: {e}"
        return result

    # Fetch unique price if applicable
    price_div = None
    price_ex = None
    listing_count = None

    if rarity.upper() == "UNIQUE" and name:
        try:
            encoded_name = urllib.parse.quote(name)
            url = f"{base_url}/api/studio/uniques?q={encoded_name}&limit=1"
            req2 = urllib.request.Request(url, method="GET")
            with urllib.request.urlopen(req2, timeout=15.0) as resp2:
                unique_data = json.loads(resp2.read().decode("utf-8"))
            if isinstance(unique_data, list) and len(unique_data) > 0:
                entry = unique_data[0]
                price_div = entry.get("price_div")
                price_ex = entry.get("price_ex")
                listing_count = entry.get("listing_count")
            elif isinstance(unique_data, dict):
                price_div = unique_data.get("price_div")
                price_ex = unique_data.get("price_ex")
                listing_count = unique_data.get("listing_count")
        except Exception:
            pass  # Price fetch is best-effort

    result["price_div"] = price_div
    result["price_ex"] = price_ex
    result["listing_count"] = listing_count

    # Compute verdict
    dps_pct = data.get("dps_pct", 0.0)
    ehp_pct = data.get("ehp_pct", 0.0)
    req_met = data.get("req_met", True)

    verdict = compute_hud_verdict(dps_pct, ehp_pct, price_div, req_met)
    result["verdict"] = verdict

    return result


def analyze_overlay_item(
    item_text: str,
    build_input: str = "",
    base_url: str = "http://127.0.0.1:8000",
    archetype: str = "auto",
    previous_item_text: str | None = None,
) -> dict[str, Any]:
    """
    POST item to unified /api/gear/overlay-analyze returning BOTH:
    - Equipped vs Target Upgrade comparison (PoB2 DPS/EHP + Trade2 URL)
    - Interactive Craft Coach verdict, 3P/3S slots, odds, diff, funding & steps
    """
    if not item_text or not item_text.strip():
        return {"ok": False, "error": "Empty item text"}

    payload_dict: dict[str, Any] = {
        "item_text": item_text,
        "build_input": build_input.strip() or None,
        "archetype": archetype,
        "budget_tier": "mid",
    }
    if previous_item_text and previous_item_text.strip():
        payload_dict["previous_item_text"] = previous_item_text
    payload = json.dumps(payload_dict).encode("utf-8")

    try:
        req = urllib.request.Request(
            f"{base_url}/api/gear/overlay-analyze",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=20.0) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        delta = data.get("delta") or {}
        if delta:
            verdict = compute_hud_verdict(
                float(delta.get("dps_pct") or 0.0),
                float(delta.get("ehp_pct") or 0.0),
                data.get("price_div"),
                bool(delta.get("req_met", True)),
            )
            data["verdict"] = verdict
        else:
            data["verdict"] = None
        return data
    except Exception as exc:
        if build_input.strip():
            fallback = evaluate_item_against_api(item_text, build_input, base_url=base_url)
            if fallback.get("ok"):
                fallback["craft_coach"] = None
                return fallback
        return {"ok": False, "error": f"API error: {exc}"}


# ---------------------------------------------------------------------------
# Win32 Hotkey Thread (64-bit safe)
# ---------------------------------------------------------------------------

def _start_hotkey_thread(queue_out: queue.Queue, stop_event: threading.Event):
    """
    Start a background thread that registers global hotkeys via Win32 API.
    Returns the thread or None if not on Windows.
    """
    if sys.platform != "win32":
        return None

    def _thread_func():
        try:
            user32 = ctypes.windll.user32

            # Define types for 64-bit safety
            WPARAM = ctypes.c_ulonglong
            LPARAM = ctypes.c_longlong

            # RegisterHotKey argtypes
            user32.RegisterHotKey.argtypes = [
                ctypes.wintypes.HWND,  # hWnd
                ctypes.c_int,           # id
                ctypes.c_uint,          # mod
                ctypes.c_uint,          # vk
            ]
            user32.RegisterHotKey.restype = ctypes.c_bool

            user32.UnregisterHotKey.argtypes = [
                ctypes.wintypes.HWND,
                ctypes.c_int,
            ]
            user32.UnregisterHotKey.restype = ctypes.c_bool

            user32.GetMessageW.argtypes = [
                ctypes.POINTER(ctypes.wintypes.MSG),
                ctypes.wintypes.HWND,
                ctypes.c_uint,
                ctypes.c_uint,
            ]
            user32.GetMessageW.restype = ctypes.c_int

            user32.PeekMessageW.argtypes = [
                ctypes.POINTER(ctypes.wintypes.MSG),
                ctypes.wintypes.HWND,
                ctypes.c_uint,
                ctypes.c_uint,
                ctypes.c_uint,
            ]
            user32.PeekMessageW.restype = ctypes.c_bool

            user32.PostThreadMessageW.argtypes = [
                ctypes.wintypes.DWORD,
                ctypes.c_uint,
                WPARAM,
                LPARAM,
            ]
            user32.PostThreadMessageW.restype = ctypes.c_bool

            user32.GetCurrentThreadId.argtypes = []
            user32.GetCurrentThreadId.restype = ctypes.wintypes.DWORD

            # Store thread_id for external stop() calls
            _thread_func.thread_id = user32.GetCurrentThreadId()

            # Constants
            MOD_NOREPEAT = 0x4000
            MOD_CONTROL = 0x0002
            MOD_ALT = 0x0001
            VK_F9 = 0x78
            WM_HOTKEY = 0x0312
            WM_QUIT = 0x0012

            # Register hotkeys (hwnd=0 for thread-based messages)
            id_toggle = 1
            id_eval = 2

            ok1 = user32.RegisterHotKey(0, id_toggle, MOD_NOREPEAT, VK_F9)
            ok2 = user32.RegisterHotKey(0, id_eval, MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, 0x43)  # 'C'

            if not ok1 and not ok2:
                queue_out.put({"type": "hotkey_error", "msg": "Failed to register hotkeys"})
                return

            hotkey_status = []
            if ok1:
                hotkey_status.append("F9 Toggle")
            if ok2:
                hotkey_status.append("Ctrl+Alt+C Eval")

            queue_out.put({"type": "hotkey_ready", "status": " · ".join(hotkey_status)})

            # Message loop
            msg = ctypes.wintypes.MSG()
            while not stop_event.is_set():
                # Use PeekMessageW with short sleep for clean shutdown
                ret = user32.PeekMessageW(ctypes.byref(msg), 0, 0, 0, 1)  # PM_REMOVE=1
                if ret:
                    if msg.message == WM_HOTKEY:
                        hotkey_id = msg.wParam & 0xFFFFFFFF
                        if hotkey_id == id_toggle:
                            queue_out.put({"type": "toggle"})
                        elif hotkey_id == id_eval:
                            queue_out.put({"type": "eval_clip"})
                    elif msg.message == WM_QUIT:
                        break
                else:
                    # Small sleep to avoid busy-waiting
                    import time
                    time.sleep(0.05)

        except Exception as e:
            queue_out.put({"type": "hotkey_error", "msg": str(e)})
        finally:
            # Cleanup
            try:
                user32.UnregisterHotKey(0, id_toggle)
                user32.UnregisterHotKey(0, id_eval)
            except Exception:
                pass
            queue_out.put({"type": "hotkey_stopped"})

    t = threading.Thread(target=_thread_func, daemon=True, name="HotkeyListener")
    t.start()
    return t


def stop_hotkey_thread(thread: threading.Thread | None):
    """Safely stop the hotkey thread by posting WM_QUIT."""
    if thread is None or sys.platform != "win32":
        return
    try:
        thread_id = getattr(thread, "thread_id", None)
        if thread_id:
            user32 = ctypes.windll.user32
            user32.PostThreadMessageW(
                thread_id,
                0x0012,  # WM_QUIT
                ctypes.c_ulonglong(0),
                ctypes.c_longlong(0),
            )
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Tkinter GUI — Apple Liquid Glass Variant A Command HUD
# ---------------------------------------------------------------------------

def _fetch_live_status(base_url: str = "http://127.0.0.1:8000") -> dict[str, Any] | None:
    try:
        req = urllib.request.Request(f"{base_url}/api/live/status", method="GET")
        with urllib.request.urlopen(req, timeout=3.0) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception:
        return None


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


class CompanionHUD:
    """Apple Liquid Glass always-on-top PoE 2 Command HUD with live Steam context."""

    # Palette matched to frontend/src/styles/glass.css (Variant A)
    BG = "#0b0e14"
    SURFACE = "#111622"
    WELL = "#161c2b"
    WELL_HOVER = "#1d2538"
    BORDER = "#263046"
    TEXT = "#f3f4f6"
    SECONDARY = "#cbd5e1"
    MUTED = "#7b879c"

    EMERALD = "#34d399"
    EMERALD_BG = "#102b24"
    SKY = "#38bdf8"
    SKY_BG = "#102436"
    AMBER = "#fbbf24"
    AMBER_BG = "#2d2312"
    CORAL = "#fb7185"
    CORAL_BG = "#2e1420"
    GOLD = "#e5b567"

    BASE_URL = "http://127.0.0.1:8000"

    def __init__(self):
        self.root = tk.Tk()
        self.root.title("PoE 2 Command HUD")
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        try:
            self.root.attributes("-alpha", 0.94)
        except tk.TclError:
            pass
        self.root.configure(bg=self.BG, highlightbackground=self.BORDER, highlightthickness=1)
        self.root.geometry("448x610+44+44")

        # State
        self._visible = True
        self._compact = False
        self._minimized = False
        self._settings_open = False
        self._stop_event = threading.Event()
        self._queue: queue.Queue = queue.Queue()
        self._hotkey_thread = None
        self._hotkey_status = "F9 Hide/Show · Ctrl+Alt+C Eval"
        self._evaluating = False
        self._active_tab = "eval"
        self._trade_url = ""
        self._last_item_text = ""
        self._last_slot = ""
        self._prev_item_by_slot: dict[str, str] = {}
        self._last_result: dict[str, Any] | None = None
        self._live_status: dict[str, Any] = {}
        self._manual_build_override = ""

        # Build UI
        self._build_ui()

        # Start hotkey listener
        self._hotkey_thread = _start_hotkey_thread(self._queue, self._stop_event)
        if self._hotkey_thread is None:
            self._hotkey_status = "Hotkeys unavailable (non-Windows)"

        # Key bindings
        self.root.bind("<Escape>", self._on_escape)

        # Start live Client.txt poller thread
        threading.Thread(target=self._live_poll_loop, daemon=True, name="LiveStatusPoller").start()

        # Start UI queue poller
        self._poll_queue()

    # ------------------------------------------------------------------
    # UI Construction
    # ------------------------------------------------------------------

    def _build_ui(self):
        root = self.root

        # --- Top Glass Bar (always visible in both Full & Compact modes) ---
        self._title_frame = tk.Frame(root, bg=self.SURFACE, height=34, highlightbackground=self.BORDER, highlightthickness=1)
        self._title_frame.pack(fill=tk.X, side=tk.TOP)
        self._title_frame.pack_propagate(False)

        self._title_lbl = tk.Label(
            self._title_frame, text="✦  PoE 2 Command HUD", bg=self.SURFACE, fg=self.GOLD,
            font=("Segoe UI", 9, "bold"), anchor=tk.W, padx=10, cursor="fleur",
        )
        self._title_lbl.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self._title_lbl.bind("<Button-1>", self._start_drag)
        self._title_lbl.bind("<B1-Motion>", self._on_drag)
        self._title_lbl.bind("<Double-Button-1>", lambda e: self._toggle_minimize())

        close_btn = tk.Label(
            self._title_frame, text="×", bg=self.SURFACE, fg=self.CORAL,
            font=("Segoe UI", 12, "bold"), padx=9, cursor="hand2",
        )
        close_btn.pack(side=tk.RIGHT)
        close_btn.bind("<Button-1>", lambda e: self._close())

        self._min_btn = tk.Label(
            self._title_frame, text="—", bg=self.SURFACE, fg=self.MUTED,
            font=("Segoe UI", 10, "bold"), padx=7, cursor="hand2",
        )
        self._min_btn.pack(side=tk.RIGHT)
        self._min_btn.bind("<Button-1>", lambda e: self._toggle_minimize())

        self._compact_btn = tk.Label(
            self._title_frame, text="◱", bg=self.SURFACE, fg=self.SKY,
            font=("Segoe UI", 10), padx=7, cursor="hand2",
        )
        self._compact_btn.pack(side=tk.RIGHT)
        self._compact_btn.bind("<Button-1>", lambda e: self._toggle_compact())

        self._gear_btn = tk.Label(
            self._title_frame, text="⚙", bg=self.SURFACE, fg=self.MUTED,
            font=("Segoe UI", 10), padx=7, cursor="hand2",
        )
        self._gear_btn.pack(side=tk.RIGHT)
        self._gear_btn.bind("<Button-1>", lambda e: self._toggle_settings())

        # --- Live Context Strip (visible in both Full & Compact) ---
        self._ctx_card = tk.Frame(root, bg=self.SURFACE, padx=10, pady=6)
        self._ctx_card.pack(fill=tk.X, padx=8, pady=(6, 4))
        self._ctx_card.configure(highlightbackground=self.BORDER, highlightthickness=1)

        ctx_top = tk.Frame(self._ctx_card, bg=self.SURFACE)
        ctx_top.pack(fill=tk.X)

        self._dot_lbl = tk.Label(ctx_top, text="●", bg=self.SURFACE, fg=self.MUTED, font=("Segoe UI", 9))
        self._dot_lbl.pack(side=tk.LEFT, padx=(0, 5))

        self._char_lbl = tk.Label(
            ctx_top, text="Waiting for Steam Client.txt…", bg=self.SURFACE, fg=self.TEXT,
            font=("Segoe UI", 9, "bold"), anchor=tk.W,
        )
        self._char_lbl.pack(side=tk.LEFT, fill=tk.X, expand=True)

        self._mode_badge = tk.Label(
            ctx_top, text="STANDBY", bg=self.WELL, fg=self.MUTED,
            font=("Segoe UI", 7, "bold"), padx=7, pady=2,
        )
        self._mode_badge.pack(side=tk.RIGHT)

        self._zone_lbl = tk.Label(
            self._ctx_card, text="Open PoE 2 or pick a build in ⚙", bg=self.SURFACE, fg=self.MUTED,
            font=("Segoe UI", 8), anchor=tk.W,
        )
        self._zone_lbl.pack(fill=tk.X, pady=(2, 0))

        # --- Collapsible Profile & Build Drawer (hidden by default!) ---
        self._settings_frame = tk.Frame(root, bg=self.WELL, padx=10, pady=8)
        self._settings_frame.configure(highlightbackground=self.BORDER, highlightthickness=1)

        tk.Label(
            self._settings_frame, text="ACTIVE CHARACTER & BUILD SYNC", bg=self.WELL, fg=self.GOLD,
            font=("Segoe UI", 7, "bold"), anchor=tk.W,
        ).pack(fill=tk.X, pady=(0, 4))

        self._char_btns_frame = tk.Frame(self._settings_frame, bg=self.WELL)
        self._char_btns_frame.pack(fill=tk.X, pady=(0, 4))

        self._pob_btns_frame = tk.Frame(self._settings_frame, bg=self.WELL)
        self._pob_btns_frame.pack(fill=tk.X, pady=(0, 6))

        tk.Label(
            self._settings_frame, text="Optional manual pobb.in override:", bg=self.WELL, fg=self.MUTED,
            font=("Segoe UI", 7), anchor=tk.W,
        ).pack(fill=tk.X)
        self._build_var = tk.StringVar(value="")
        tk.Entry(
            self._settings_frame, textvariable=self._build_var,
            bg=self.BG, fg=self.TEXT, insertbackground=self.TEXT,
            font=("Segoe UI", 8), relief=tk.FLAT,
            highlightbackground=self.BORDER, highlightthickness=1,
        ).pack(fill=tk.X, pady=(2, 0))

        # --- Full Body Container (hidden in Compact Mode) ---
        self._full_body = tk.Frame(root, bg=self.BG)
        self._full_body.pack(fill=tk.BOTH, expand=True)

        # Hotkey micro-bar + Eval Button
        action_row = tk.Frame(self._full_body, bg=self.BG, padx=8)
        action_row.pack(fill=tk.X, pady=(0, 5))

        self._status_var = tk.StringVar(value=self._hotkey_status)
        tk.Label(
            action_row, textvariable=self._status_var, bg=self.BG, fg=self.MUTED,
            font=("Segoe UI", 7), anchor=tk.W,
        ).pack(fill=tk.X, pady=(0, 3))

        self._eval_btn = tk.Button(
            action_row, text="Evaluate Clipboard  (Ctrl+C Item → Ctrl+Alt+C)",
            command=self._evaluate_clipboard,
            bg=self.EMERALD_BG, fg=self.EMERALD, activebackground="#173e34",
            activeforeground=self.EMERALD, font=("Segoe UI", 9, "bold"),
            relief=tk.FLAT, cursor="hand2", pady=6,
            highlightbackground="#1e5144", highlightthickness=1,
        )
        self._eval_btn.pack(fill=tk.X)

        # Apple-style Segmented Tab Strip
        tab_outer = tk.Frame(self._full_body, bg=self.SURFACE, padx=3, pady=3)
        tab_outer.pack(fill=tk.X, padx=8, pady=(0, 6))
        tab_outer.configure(highlightbackground=self.BORDER, highlightthickness=1)

        self._tab_btns: dict[str, tk.Button] = {}
        for key, label in (
            ("eval", "Eval & Target"),
            ("coach", "Craft Coach"),
            ("nodes", "Next Nodes"),
            ("paste", "Paste"),
        ):
            btn = tk.Button(
                tab_outer, text=label, command=lambda k=key: self._switch_tab(k),
                bg=self.WELL_HOVER if key == "eval" else self.SURFACE,
                fg=self.TEXT if key == "eval" else self.MUTED,
                activebackground=self.WELL_HOVER, activeforeground=self.TEXT,
                font=("Segoe UI", 8, "bold"), relief=tk.FLAT, cursor="hand2", pady=4,
            )
            btn.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=1)
            self._tab_btns[key] = btn

        # Tab Container
        self._body = tk.Frame(self._full_body, bg=self.BG, padx=8)
        self._body.pack(fill=tk.BOTH, expand=True, pady=(0, 8))

        # --- Tab 1: Eval & Target ---
        self._tab_eval = tk.Frame(self._body, bg=self.BG)
        self._verdict_frame = tk.Frame(self._tab_eval, bg=self.SURFACE, padx=12, pady=10)
        self._verdict_frame.pack(fill=tk.X, pady=(0, 6))
        self._verdict_frame.configure(highlightbackground=self.BORDER, highlightthickness=1)

        verdict_top = tk.Frame(self._verdict_frame, bg=self.SURFACE)
        verdict_top.pack(fill=tk.X)
        self._verdict_badge = tk.Label(
            verdict_top, text="READY", bg=self.WELL, fg=self.MUTED,
            font=("Segoe UI", 11, "bold"), padx=10, pady=3,
        )
        self._verdict_badge.pack(side=tk.LEFT)

        self._equip_btn = tk.Button(
            verdict_top, text="✓ Mark Equipped", command=self._mark_equipped,
            bg=self.EMERALD_BG, fg=self.EMERALD, relief=tk.FLAT, cursor="hand2",
            font=("Segoe UI", 8, "bold"), padx=8, pady=3, state=tk.DISABLED,
        )
        self._equip_btn.pack(side=tk.RIGHT)

        self._item_info_lbl = tk.Label(
            self._verdict_frame, text="Hover any item in PoE 2, press Ctrl+C, then Ctrl+Alt+C.",
            bg=self.SURFACE, fg=self.TEXT, font=("Segoe UI", 9, "bold"),
            anchor=tk.W, justify=tk.LEFT, wraplength=400,
        )
        self._item_info_lbl.pack(anchor=tk.W, pady=(6, 0))

        self._stats_lbl = tk.Label(
            self._verdict_frame, text="", bg=self.SURFACE, fg=self.SECONDARY,
            font=("Consolas", 8), anchor=tk.W, justify=tk.LEFT, wraplength=400,
        )
        self._stats_lbl.pack(anchor=tk.W, pady=(4, 0))

        self._reason_lbl = tk.Label(
            self._verdict_frame, text="", bg=self.SURFACE, fg=self.MUTED,
            font=("Segoe UI", 8, "italic"), anchor=tk.W, justify=tk.LEFT, wraplength=400,
        )
        self._reason_lbl.pack(anchor=tk.W, pady=(2, 0))

        self._target_frame = tk.Frame(self._tab_eval, bg=self.SURFACE, padx=12, pady=10)
        self._target_frame.pack(fill=tk.BOTH, expand=True)
        self._target_frame.configure(highlightbackground=self.BORDER, highlightthickness=1)

        tk.Label(
            self._target_frame, text="WHAT YOU SHOULD HAVE  (TARGET UPGRADE)", bg=self.SURFACE, fg=self.GOLD,
            font=("Segoe UI", 7, "bold"), anchor=tk.W,
        ).pack(anchor=tk.W)

        self._target_text = tk.Text(
            self._target_frame, bg=self.SURFACE, fg=self.SECONDARY, relief=tk.FLAT,
            font=("Segoe UI", 8), wrap=tk.WORD, state=tk.DISABLED,
        )
        self._target_text.pack(fill=tk.BOTH, expand=True, pady=(4, 6))

        self._trade_btn = tk.Button(
            self._target_frame, text="Open Target on Trade2 ↗", command=self._open_trade,
            bg=self.SKY_BG, fg=self.SKY, relief=tk.FLAT, cursor="hand2",
            font=("Segoe UI", 8, "bold"), pady=5, state=tk.DISABLED,
        )
        self._trade_btn.pack(fill=tk.X)

        # --- Tab 2: Craft Coach ---
        self._tab_coach = tk.Frame(self._body, bg=self.BG)
        self._coach_header = tk.Frame(self._tab_coach, bg=self.SURFACE, padx=12, pady=9)
        self._coach_header.pack(fill=tk.X, pady=(0, 6))
        self._coach_header.configure(highlightbackground=self.BORDER, highlightthickness=1)

        self._coach_verdict_lbl = tk.Label(
            self._coach_header, text="NO ITEM ANALYZED", bg=self.WELL, fg=self.MUTED,
            font=("Segoe UI", 10, "bold"), padx=10, pady=3, anchor=tk.W,
        )
        self._coach_verdict_lbl.pack(anchor=tk.W)

        self._coach_meta_lbl = tk.Label(
            self._coach_header, text="Copy an item in PoE 2 to get Prefix/Suffix & live Omen guidance.",
            bg=self.SURFACE, fg=self.SECONDARY, font=("Segoe UI", 8),
            anchor=tk.W, justify=tk.LEFT, wraplength=400,
        )
        self._coach_meta_lbl.pack(anchor=tk.W, pady=(5, 0))

        coach_box = tk.Frame(self._tab_coach, bg=self.SURFACE, highlightbackground=self.BORDER, highlightthickness=1)
        coach_box.pack(fill=tk.BOTH, expand=True)
        self._coach_text = tk.Text(
            coach_box, bg=self.SURFACE, fg=self.TEXT, relief=tk.FLAT,
            font=("Consolas", 8), wrap=tk.WORD, padx=10, pady=8, state=tk.DISABLED,
        )
        self._coach_text.pack(fill=tk.BOTH, expand=True)

        # --- Tab 3: Next Nodes & Live Session ---
        self._tab_nodes = tk.Frame(self._body, bg=self.BG)
        nodes_card = tk.Frame(self._tab_nodes, bg=self.SURFACE, padx=12, pady=10)
        nodes_card.pack(fill=tk.BOTH, expand=True)
        nodes_card.configure(highlightbackground=self.BORDER, highlightthickness=1)

        tk.Label(
            nodes_card, text="NEXT PASSIVES & ASCENDANCY TRIAL", bg=self.SURFACE, fg=self.GOLD,
            font=("Segoe UI", 7, "bold"), anchor=tk.W,
        ).pack(anchor=tk.W, pady=(0, 4))

        self._nodes_text = tk.Text(
            nodes_card, bg=self.SURFACE, fg=self.SECONDARY, relief=tk.FLAT,
            font=("Segoe UI", 8), wrap=tk.WORD, state=tk.DISABLED,
        )
        self._nodes_text.pack(fill=tk.BOTH, expand=True)

        # --- Tab 4: Direct Paste ---
        self._tab_paste = tk.Frame(self._body, bg=self.BG)
        tk.Label(
            self._tab_paste, text="Paste raw PoE 2 Ctrl+C item text below:",
            bg=self.BG, fg=self.MUTED, font=("Segoe UI", 8), anchor=tk.W,
        ).pack(fill=tk.X, pady=(0, 4))
        self._paste_box = tk.Text(
            self._tab_paste, bg=self.SURFACE, fg=self.TEXT, insertbackground=self.TEXT,
            relief=tk.FLAT, font=("Consolas", 8), wrap=tk.WORD, padx=8, pady=8,
            highlightbackground=self.BORDER, highlightthickness=1,
        )
        self._paste_box.pack(fill=tk.BOTH, expand=True, pady=(0, 6))
        tk.Button(
            self._tab_paste, text="Analyze Pasted Item  (Target + Craft Coach)",
            command=self._evaluate_pasted_box,
            bg=self.SKY_BG, fg=self.SKY, relief=tk.FLAT, cursor="hand2",
            font=("Segoe UI", 9, "bold"), pady=6,
            highlightbackground="#1e496b", highlightthickness=1,
        ).pack(fill=tk.X)

        self._switch_tab("eval")

    # ------------------------------------------------------------------
    # Window / Mode Controls
    # ------------------------------------------------------------------

    def _switch_tab(self, key: str):
        self._active_tab = key
        for frame in (self._tab_eval, self._tab_coach, self._tab_nodes, self._tab_paste):
            frame.pack_forget()
        target_map = {
            "eval": self._tab_eval,
            "coach": self._tab_coach,
            "nodes": self._tab_nodes,
            "paste": self._tab_paste,
        }
        target_map[key].pack(fill=tk.BOTH, expand=True)
        for k, btn in self._tab_btns.items():
            btn.config(
                bg=self.WELL_HOVER if k == key else self.SURFACE,
                fg=self.TEXT if k == key else self.MUTED,
            )

    def _refresh_title_bar(self):
        if self._minimized:
            found = bool(self._live_status.get("client_txt_found"))
            cname = self._live_status.get("character_name") or ""
            lvl = int(self._live_status.get("level") or 0)
            if found and cname:
                self._title_lbl.config(text=f"✦  {cname} · Lv {lvl}")
            else:
                self._title_lbl.config(text="✦  PoE 2 HUD")
        else:
            self._title_lbl.config(text="✦  PoE 2 Command HUD")

    def _toggle_minimize(self):
        self._minimized = not self._minimized
        self.root.update_idletasks()
        x = self.root.winfo_x()
        y = self.root.winfo_y()
        if x < -500 or y < -500:
            x, y = 44, 44
        if self._minimized:
            if self._settings_open:
                self._settings_frame.pack_forget()
                self._settings_open = False
            if self._compact:
                self._compact = False
                self._compact_btn.config(text="◱")
            self._ctx_card.pack_forget()
            self._full_body.pack_forget()
            self._min_btn.config(text="□", fg=self.EMERALD)
            self._refresh_title_bar()
            self.root.minsize(280, 34)
            self.root.geometry(f"310x34+{x}+{y}")
        else:
            self._ctx_card.pack(fill=tk.X, padx=8, pady=(6, 4))
            self._full_body.pack(fill=tk.BOTH, expand=True)
            self._min_btn.config(text="—", fg=self.MUTED)
            self._refresh_title_bar()
            self.root.minsize(448, 610)
            self.root.geometry(f"448x610+{x}+{y}")
        self.root.update_idletasks()

    def _toggle_compact(self):
        if self._minimized:
            self._minimized = False
            self._min_btn.config(text="—", fg=self.MUTED)
            self._refresh_title_bar()
            self._ctx_card.pack(fill=tk.X, padx=8, pady=(6, 4))
            self._compact = False
        self._compact = not self._compact
        self.root.update_idletasks()
        x = self.root.winfo_x()
        y = self.root.winfo_y()
        if x < -500 or y < -500:
            x, y = 44, 44
        if self._compact:
            if self._settings_open:
                self._settings_frame.pack_forget()
                self._settings_open = False
            self._full_body.pack_forget()
            self._compact_btn.config(text="◳")
            self.root.minsize(448, 92)
            self.root.geometry(f"448x92+{x}+{y}")
        else:
            self._full_body.pack(fill=tk.BOTH, expand=True)
            self._compact_btn.config(text="◱")
            self.root.minsize(448, 610)
            self.root.geometry(f"448x610+{x}+{y}")
        self.root.update_idletasks()

    def _toggle_settings(self):
        if self._minimized:
            self._toggle_minimize()
        if self._compact:
            self._toggle_compact()
        self._settings_open = not self._settings_open
        if self._settings_open:
            self._settings_frame.pack(fill=tk.X, padx=8, pady=(0, 5), before=self._full_body)
            self._render_settings_buttons()
        else:
            self._settings_frame.pack_forget()

    def _render_settings_buttons(self):
        for w in self._char_btns_frame.winfo_children():
            w.destroy()
        for w in self._pob_btns_frame.winfo_children():
            w.destroy()

        chars = self._live_status.get("seen_characters") or []
        active_char = self._live_status.get("character_name") or ""
        if chars:
            for ch in chars[:4]:
                nm = ch.get("name", "")
                lvl = ch.get("level", 0)
                is_act = nm == active_char
                b = tk.Button(
                    self._char_btns_frame, text=f"{nm} Lv {lvl}",
                    command=lambda n=nm: self._select_live_async({"character_name": n}),
                    bg=self.EMERALD_BG if is_act else self.SURFACE,
                    fg=self.EMERALD if is_act else self.SECONDARY,
                    font=("Segoe UI", 7, "bold"), relief=tk.FLAT, cursor="hand2", padx=7, pady=2,
                )
                b.pack(side=tk.LEFT, padx=(0, 4))

        pobs = self._live_status.get("local_pob_builds") or []
        act_lbl = self._live_status.get("active_build_label") or ""
        for pb in pobs[:3]:
            bname = pb.get("name", "")
            bpath = pb.get("path", "")
            is_act = bname == act_lbl
            b = tk.Button(
                self._pob_btns_frame, text=f"PoB: {bname}",
                command=lambda p=bpath: self._select_live_async({"pob_file_path": p}),
                bg=self.SKY_BG if is_act else self.SURFACE,
                fg=self.SKY if is_act else self.SECONDARY,
                font=("Segoe UI", 7, "bold"), relief=tk.FLAT, cursor="hand2", padx=7, pady=2,
            )
            b.pack(side=tk.LEFT, padx=(0, 4))

    def _select_live_async(self, payload: dict[str, Any]):
        def _run():
            res = _post_json(f"{self.BASE_URL}/api/live/select-character", payload)
            if res:
                self._queue.put({"type": "live_status", "data": res})
        threading.Thread(target=_run, daemon=True).start()

    def _open_trade(self):
        if self._trade_url:
            webbrowser.open(self._trade_url)

    def _mark_equipped(self):
        if not self._last_item_text or not self._last_slot:
            return
        slot, text = self._last_slot, self._last_item_text
        self._equip_btn.config(text="Saving…", state=tk.DISABLED)

        def _run():
            res = _post_json(f"{self.BASE_URL}/api/session/equip-item", {"slot": slot, "item_text": text})
            self._queue.put({"type": "equipped_done", "ok": bool(res and res.get("ok")), "slot": slot})
            if res and res.get("live_status"):
                self._queue.put({"type": "live_status", "data": res["live_status"]})
        threading.Thread(target=_run, daemon=True).start()

    def _set_text(self, widget: tk.Text, content: str):
        widget.config(state=tk.NORMAL)
        widget.delete("1.0", tk.END)
        widget.insert("1.0", content)
        widget.config(state=tk.DISABLED)

    # --- Drag support ---
    def _start_drag(self, event):
        self._drag_x = event.x_root - self.root.winfo_x()
        self._drag_y = event.y_root - self.root.winfo_y()

    def _on_drag(self, event):
        x = event.x_root - self._drag_x
        y = event.y_root - self._drag_y
        self.root.geometry(f"+{x}+{y}")

    def _hide(self):
        self.root.withdraw()
        self._visible = False

    def _show(self):
        self.root.deiconify()
        self.root.lift()
        self.root.attributes("-topmost", True)
        self._visible = True

    def _close(self):
        self._stop_event.set()
        stop_hotkey_thread(self._hotkey_thread)
        self.root.destroy()

    def _on_escape(self, event):
        if not self._visible:
            self._show()
        elif self._minimized:
            self._toggle_minimize()
        elif self._compact:
            self._toggle_compact()
        else:
            self._verdict_badge.config(text="READY", bg=self.WELL, fg=self.MUTED)
            self._item_info_lbl.config(text="Cleared. Press Ctrl+C on an item, then Ctrl+Alt+C.")
            self._stats_lbl.config(text="")
            self._reason_lbl.config(text="")

    # ------------------------------------------------------------------
    # Live Polling & Evaluation Workers
    # ------------------------------------------------------------------

    def _live_poll_loop(self):
        import time
        while not self._stop_event.is_set():
            st = _fetch_live_status(self.BASE_URL)
            if st is not None:
                self._queue.put({"type": "live_status", "data": st})
            time.sleep(2.5)

    def _evaluate_clipboard(self):
        if not self._visible:
            self._show()
        if self._minimized:
            self._toggle_minimize()
        if self._compact:
            self._toggle_compact()
        item_text = self._read_clipboard()
        self._start_analysis(item_text)

    def _evaluate_pasted_box(self):
        item_text = self._paste_box.get("1.0", tk.END).strip()
        self._start_analysis(item_text)

    def _start_analysis(self, item_text: str):
        if self._evaluating:
            return
        if not item_text or not item_text.strip():
            self._display_result({"error": "Clipboard/paste box empty or not item text"})
            return
        self._evaluating = True
        self._last_item_text = item_text
        slot_guess = detect_item_slot(item_text)
        prev_for_slot = self._prev_item_by_slot.get(slot_guess)
        if prev_for_slot and prev_for_slot.strip() == item_text.strip():
            prev_for_slot = None
        self._verdict_badge.config(text="ANALYZING…", bg=self.WELL, fg=self.SKY)
        self._coach_verdict_lbl.config(text="ANALYZING…", bg=self.WELL, fg=self.SKY)
        manual_override = self._build_var.get().strip()

        def _worker():
            try:
                result = analyze_overlay_item(
                    item_text,
                    manual_override,
                    base_url=self.BASE_URL,
                    previous_item_text=prev_for_slot,
                )
                self._queue.put({"type": "result", "data": result})
            except Exception as e:
                self._queue.put({"type": "result", "data": {"error": str(e)}})
            finally:
                self._evaluating = False

        threading.Thread(target=_worker, daemon=True).start()

    def _read_clipboard(self) -> str:
        try:
            return self.root.clipboard_get()
        except tk.TclError:
            return ""

    # ------------------------------------------------------------------
    # Queue Dispatcher
    # ------------------------------------------------------------------

    def _poll_queue(self):
        try:
            while True:
                msg = self._queue.get_nowait()
                self._handle_queue_msg(msg)
        except Exception:
            pass
        self.root.after(120, self._poll_queue)

    def _handle_queue_msg(self, msg: dict):
        mtype = msg.get("type")
        if mtype == "toggle":
            self._hide() if self._visible else self._show()
        elif mtype == "eval_clip":
            self._evaluate_clipboard()
        elif mtype == "hotkey_ready":
            self._hotkey_status = f"Hotkeys: {msg.get('status', '')}"
            self._status_var.set(self._hotkey_status)
        elif mtype == "hotkey_error":
            self._status_var.set(f"⚠ {msg.get('msg', 'Hotkey error')}")
        elif mtype == "live_status":
            self._update_live_ui(msg.get("data") or {})
        elif mtype == "equipped_done":
            if msg.get("ok"):
                self._equip_btn.config(text=f"✓ Saved ({msg.get('slot')})", state=tk.DISABLED)
            else:
                self._equip_btn.config(text="✓ Mark Equipped", state=tk.NORMAL)
        elif mtype == "result":
            self._display_result(msg.get("data") or {})

    def _update_live_ui(self, st: dict[str, Any]):
        self._live_status = st
        found = bool(st.get("client_txt_found"))
        cname = st.get("character_name") or "Unknown"
        cclass = st.get("class_name") or ""
        lvl = int(st.get("level") or 0)
        zname = st.get("zone_name") or "—"
        area_lvl = int(st.get("area_level") or 0)
        mode = st.get("context_mode") or "town_hideout"
        act = st.get("act_label") or ""
        blabel = st.get("active_build_label") or "No active build"
        mph = float(st.get("live_maps_per_hour") or 0.0)

        self._dot_lbl.config(fg=self.EMERALD if found else self.MUTED)
        cls_txt = f" ({cclass})" if cclass else ""
        self._char_lbl.config(text=f"{cname}{cls_txt}  ·  Lv {lvl}" if found else "PoE 2 Client.txt not found")
        self._refresh_title_bar()

        mode_styles = {
            "town_hideout": ("TOWN · CRAFT", self.SKY_BG, self.SKY),
            "leveling": ("LEVELING", self.EMERALD_BG, self.EMERALD),
            "endgame_map": ("ENDGAME MAP", self.AMBER_BG, self.GOLD),
            "trial": ("TRIAL", self.AMBER_BG, self.AMBER),
        }
        mtext, mbg, mfg = mode_styles.get(mode, ("LIVE", self.WELL, self.SECONDARY))
        self._mode_badge.config(text=mtext, bg=mbg, fg=mfg)

        parts = [f"{zname}" + (f" (Area {area_lvl})" if area_lvl else "")]
        if act:
            parts.append(act)
        parts.append(f"Build: {blabel}")
        if mph > 0:
            parts.append(f"{mph:.1f} m/hr")
        self._zone_lbl.config(text="  ·  ".join(parts))

        if self._settings_open:
            self._render_settings_buttons()

        # Populate Next Nodes & Session tab
        nlines: list[str] = [
            f"Character: {cname}{cls_txt} · Level {lvl}",
            f"Deaths this session: {int(st.get('deaths') or 0)}",
            f"Active Build: {blabel} ({st.get('active_build_source') or '—'})",
            f"Current Zone: {zname} · {act}" + (f" · {mph:.1f} maps/hr" if mph > 0 else ""),
            "",
        ]
        ut = st.get("upcoming_trial")
        if ut:
            nlines.append(f"UPCOMING ASCENDANCY TRIAL:")
            nlines.append(f"  ★ Trial {ut.get('trial')} ({ut.get('points')} pts): {ut.get('name')}  [{ut.get('stage')}]")
            nlines.append("")
        nps = st.get("next_passives") or []
        if nps:
            nlines.append("NEXT PASSIVE MILESTONES:")
            for np in nps:
                stat0 = (np.get("stats") or [""])[0]
                nlines.append(f"  • [{np.get('stage', '').replace('lv', 'Lv ')}] {np.get('name')} ({np.get('kind')})")
                if stat0:
                    nlines.append(f"    {stat0}")
        else:
            nlines.append("Open Skill Planner in the Web App to auto-sync your Next Passive Milestones & Ascendancy Trial here.")
        overrides = st.get("equipped_overrides") or []
        if overrides:
            nlines.append(f"\nMarked Equipped Overrides: {', '.join(overrides)}")
        fs = st.get("active_farm_session") or {}
        if fs.get("active"):
            nlines.append("\nACTIVE FARM SESSION:")
            nlines.append(
                f"  • {fs.get('strategy_name', 'Farm')} · {fs.get('maps_run', 0)} runs · "
                f"{fs.get('elapsed_min', 0):.1f} min"
            )
            nlines.append(
                f"  • Actual {fs.get('actual_div_per_hour', 0):.2f} div/hr vs "
                f"Expected {fs.get('expected_div_per_hour', 0):.2f} div/hr"
            )
        calerts = st.get("craft_alerts") or []
        if calerts:
            nlines.append("\n★ CRAFT SCANNER ALERTS:")
            for al in calerts[:3]:
                nlines.append(
                    f"  • {al.get('name', 'Route')}: +{float(al.get('roi_pct') or 0):.1f}% ROI "
                    f"({float(al.get('div_per_hour') or 0):.1f} div/hr)"
                )
        self._set_text(self._nodes_text, "\n".join(nlines))

    def _display_result(self, data: dict):
        if data.get("error"):
            self._verdict_badge.config(text="ERROR", bg=self.CORAL_BG, fg=self.CORAL)
            self._item_info_lbl.config(text=str(data["error"]))
            self._stats_lbl.config(text="")
            self._reason_lbl.config(text="")
            self._coach_verdict_lbl.config(text="ERROR", bg=self.CORAL_BG, fg=self.CORAL)
            self._equip_btn.config(state=tk.DISABLED)
            return

        self._last_result = data
        self._last_slot = str(data.get("slot") or "")
        if self._last_slot and self._last_item_text:
            self._prev_item_by_slot[self._last_slot] = self._last_item_text
        verdict = data.get("verdict")
        name = data.get("name", "")
        rarity = data.get("rarity", "")
        slot = self._last_slot
        self._item_info_lbl.config(text=f"{name or 'Unknown'} ({rarity})  →  {slot}")

        if verdict:
            vc = verdict.get("color", self.MUTED)
            vbg = self.EMERALD_BG if vc == "#34d399" else self.AMBER_BG if vc == "#fbbf24" else self.CORAL_BG
            self._verdict_badge.config(text=verdict.get("verdict", "—"), bg=vbg, fg=vc)
            self._reason_lbl.config(text=verdict.get("reason", ""))
        else:
            self._verdict_badge.config(text="CRAFT READY", bg=self.SKY_BG, fg=self.SKY)
            self._reason_lbl.config(text="Evaluated with live context — check Craft Coach tab.")

        self._equip_btn.config(text="✓ Mark Equipped", state=tk.NORMAL if self._last_item_text else tk.DISABLED)

        delta = data.get("delta") or {}
        parts = []
        if delta:
            parts.append(f"DPS {delta.get('dps_pct', 0):+.1f}%")
            parts.append(f"EHP {delta.get('ehp_pct', 0):+.1f}%")
            if delta.get("es_delta"):
                parts.append(f"ES {delta['es_delta']:+d}")
        if data.get("price_div") is not None:
            parts.append(f"Price {data['price_div']:.2f} div")
        self._stats_lbl.config(text="  |  ".join(parts))

        coach = data.get("craft_coach") or {}
        tu = coach.get("target_upgrade") or {}
        bt = tu.get("build_target") or {}
        self._trade_url = str(bt.get("trade_url") or coach.get("similar_trade_url") or "")
        self._trade_btn.config(state=tk.NORMAL if self._trade_url else tk.DISABLED)

        tlines = []
        if tu.get("recommended_base"):
            tlines.append(f"Ideal Base: {tu['recommended_base']} (ilvl 81+)")
        missing = tu.get("missing_key_stats") or []
        if missing:
            tlines.append(f"Missing Stats: {', '.join(missing)}")
        if tu.get("target_prefixes"):
            tlines.append("\nIdeal 3 Prefixes:")
            for p in tu["target_prefixes"]:
                tlines.append(f"  • {p.get('stat')} (ilvl {p.get('min_ilvl')}+)")
        if tu.get("target_suffixes"):
            tlines.append("\nIdeal 3 Suffixes:")
            for s in tu["target_suffixes"]:
                tlines.append(f"  • {s.get('stat')} (ilvl {s.get('min_ilvl')}+)")
        fin = tu.get("finisher") or {}
        if fin.get("title"):
            tlines.append(f"\nFinisher: {fin['title']}\n  {fin.get('detail', '')}")
        self._set_text(self._target_text, "\n".join(tlines) or "No target data available.")

        if coach:
            tone_styles = {
                "emerald": (self.EMERALD_BG, self.EMERALD),
                "sky": (self.SKY_BG, self.SKY),
                "amber": (self.AMBER_BG, self.AMBER),
                "coral": (self.CORAL_BG, self.CORAL),
            }
            cbg, cfg = tone_styles.get(coach.get("verdict_tone", ""), (self.WELL, self.TEXT))
            parsed = coach.get("parsed") or {}
            self._coach_verdict_lbl.config(text=coach.get("verdict", "—"), bg=cbg, fg=cfg)
            self._coach_meta_lbl.config(
                text=(
                    f"ilvl {parsed.get('item_level', 0)} · "
                    f"{parsed.get('prefix_count', 0)}/3P {parsed.get('suffix_count', 0)}/3S · "
                    f"Cost {coach.get('estimated_craft_cost_ex', 0):.0f} ex → "
                    f"Val ~{coach.get('estimated_finished_value_ex', 0):.0f} ex\n"
                    f"{coach.get('summary_reason', '')}"
                )
            )
            clines: list[str] = []
            sdiff = coach.get("step_diff")
            if sdiff:
                clines.append(f"DIFF: {sdiff.get('summary', '')}")
                clines.append("")
            podds = coach.get("pool_odds") or {}
            if podds:
                clines.append(
                    f"ODDS: Prefix Hit {podds.get('open_prefix_hit_pct', 0):.1f}% · "
                    f"Suffix Hit {podds.get('open_suffix_hit_pct', 0):.1f}% · "
                    f"EV Cost ~{podds.get('expected_ev_cost_div', 0):.2f} div"
                )
                bp = podds.get("ilvl_breakpoints") or {}
                locked = bp.get("locked_t1_mods") or []
                if locked:
                    clines.append(f"⚠ ilvl {bp.get('item_level', 0)} locks {len(locked)} T1 mod(s) (needs ilvl {locked[0].get('required_ilvl', 82)}+)")
            fbridge = coach.get("funding_bridge") or {}
            fs_top = fbridge.get("fastest_strategy") or {}
            if fs_top.get("name"):
                clines.append(
                    f"FUNDING: ~{fs_top.get('minutes_needed', 0):.0f} min in {fs_top.get('name')} ({fs_top.get('div_per_hour', 0):.1f} div/hr)"
                )
            adv_frac = ((coach.get("advanced_options") or {}).get("fracture_ev") or {})
            if adv_frac.get("available"):
                clines.append(
                    f"FRACTURE: {adv_frac.get('verdict')} ({adv_frac.get('hit_chance_pct', 0):.1f}% hit · {adv_frac.get('orb_cost_div', 0):.2f} div)"
                )
            if clines:
                clines.append("")
            clines.append("PREFIXES:")
            for sl in coach.get("prefix_slots") or []:
                tag = "[✓]" if sl["status"] == "keeper" else "[~]" if sl["status"] == "useful" else "[✗]" if sl["status"] == "dead" else "[○]"
                wt = " ★WHITTLING" if sl.get("whittling_target") else ""
                clines.append(f"  {tag} {sl.get('current_mod') or ('OPEN → ' + sl.get('target_hint', ''))}{wt}")
            clines.append("SUFFIXES:")
            for sl in coach.get("suffix_slots") or []:
                tag = "[✓]" if sl["status"] == "keeper" else "[~]" if sl["status"] == "useful" else "[✗]" if sl["status"] == "dead" else "[○]"
                wt = " ★WHITTLING" if sl.get("whittling_target") else ""
                clines.append(f"  {tag} {sl.get('current_mod') or ('OPEN → ' + sl.get('target_hint', ''))}{wt}")
            clines.append("\nCRAFT STEPS:")
            for st in coach.get("steps") or []:
                curr_str = ", ".join(f"{c['qty']}×{c['name']}({c['total_ex']:.0f}ex)" for c in (st.get("currencies") or []))
                clines.append(f"  {st['step_num']}. [{st['phase']}] {st['action_title']}")
                if curr_str:
                    clines.append(f"     {curr_str}")
                clines.append(f"     {st['instruction']}")
                if st.get("stop_rule"):
                    clines.append(f"     STOP: {st['stop_rule']}")
            for w in coach.get("warnings") or []:
                clines.append(f"\n⚠ {w}")
            self._set_text(self._coach_text, "\n".join(clines))

        # Smart context auto-switch (Town -> Craft Coach, Map/Trial -> Eval & Target)
        lctx = data.get("live_context") or {}
        rec_tab = lctx.get("recommended_tab")
        if self._active_tab == "paste" or (rec_tab in ("coach", "eval") and not self._compact):
            if rec_tab == "coach" and (not delta or self._active_tab == "paste"):
                self._switch_tab("coach")
            elif rec_tab == "eval":
                self._switch_tab("eval")


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    app = CompanionHUD()
    app.root.mainloop()
