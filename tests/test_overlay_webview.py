"""Tests for Phase 3 WebView2 Overlay Launcher & JS Bridge."""

from __future__ import annotations

from overlay_webview import (
    COMPACT_H,
    COMPACT_W,
    FULL_H,
    FULL_W,
    MINI_H,
    MINI_W,
    OverlayBridge,
    is_poe2_item_text,
)


class _FakeWindow:
    def __init__(self) -> None:
        self.sizes: list[tuple[int, int]] = []
        self.js_calls: list[str] = []
        self.destroyed = False

    def resize(self, w: int, h: int) -> None:
        self.sizes.append((w, h))

    def evaluate_js(self, code: str) -> None:
        self.js_calls.append(code)

    def destroy(self) -> None:
        self.destroyed = True


def test_is_poe2_item_text():
    valid = "Item Class: Wands\nRarity: Rare\nStorm Bite\nDueling Wand\n--------\nItem Level: 82"
    assert is_poe2_item_text(valid) is True
    assert is_poe2_item_text("hello world") is False
    assert is_poe2_item_text("") is False


def test_overlay_bridge_minimize_compact_and_restore():
    win = _FakeWindow()
    br = OverlayBridge()
    br.attach_window(win)

    st = br.toggle_minimize()
    assert st == {"minimized": True, "compact": False}
    assert win.sizes[-1] == (MINI_W, MINI_H)

    # Minimized -> compact transitions cleanly
    st2 = br.toggle_compact()
    assert st2 == {"minimized": False, "compact": True}
    assert win.sizes[-1] == (COMPACT_W, COMPACT_H)

    # Compact -> full
    st3 = br.toggle_compact()
    assert st3 == {"minimized": False, "compact": False}
    assert win.sizes[-1] == (FULL_W, FULL_H)

    # Sync gear mode toggle
    assert br.set_sync_gear_mode(True)["sync_armed"] is True
    assert br.set_sync_gear_mode(False)["sync_armed"] is False

    br.close()
    assert win.destroyed is True


def test_pywebview_importable():
    import webview
    assert hasattr(webview, "create_window")
