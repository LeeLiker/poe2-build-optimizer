"""Tests for Phase 1 Overlay Inventory, PoB2 XML Auto-Watch, Sync Gear & Loot Tray."""

from __future__ import annotations

from pathlib import Path
import time

from fastapi.testclient import TestClient
import pytest

from backend.live_economy import EconomyIndex, load_economy_cache
from backend.live_session import LiveSessionManager
from backend.overlay_inventory import build_overlay_inventory

ROOT = Path(__file__).resolve().parent.parent

_SAMPLE_RING = """Item Class: Rings
Rarity: Rare
Entropy Spiral
Sapphire Ring
--------
Item Level: 82
--------
+28% to Cold Resistance (implicit)
--------
+82 to maximum Life
+148 to maximum Mana
+39% to Lightning Resistance
+24% to Chaos Resistance
"""

_SAMPLE_RING_2 = """Item Class: Rings
Rarity: Rare
Vortex Band
Ruby Ring
--------
Item Level: 81
--------
+24% to Fire Resistance (implicit)
--------
+74 to maximum Life
+35% to Cold Resistance
+30% to Lightning Resistance
"""

_SAMPLE_HELM = """Item Class: Helmets
Rarity: Rare
Crown of Stars
Ancestral Tiara
--------
Item Level: 82
--------
+110 to maximum Energy Shield
92% increased Energy Shield
+38% to Fire Resistance
"""


@pytest.fixture(scope="session")
def economy_index():
    p = ROOT / "data" / "economy_cache.json"
    if not p.exists():
        pytest.skip("economy_cache.json missing")
    return EconomyIndex(load_economy_cache(str(p)))


def test_pob_xml_auto_reload_on_mtime_change(tmp_path):
    xml1 = '<PathOfBuilding2><Build level="55" className="Sorceress" ascendClassName="Stormweaver"/><Items><Item id="1">Rarity: RARE\nOld Wand\nDueling Wand\nItem Level: 70\n+20% increased Spell Damage</Item><Slot name="Weapon 1" itemId="1"/></Items></PathOfBuilding2>'
    xml2 = '<PathOfBuilding2><Build level="60" className="Sorceress" ascendClassName="Stormweaver"/><Items><Item id="1">Rarity: RARE\nNew Wand\nDueling Wand\nItem Level: 82\n+90% increased Spell Damage</Item><Slot name="Weapon 1" itemId="1"/></Items></PathOfBuilding2>'
    p = tmp_path / "test_build.xml"
    p.write_text(xml1, encoding="utf-8")

    mgr = LiveSessionManager(session_path=tmp_path / "sess.json")
    mgr.load_local_pob_file(str(p))
    assert "Old Wand" in (mgr.get_active_build_input() or "")

    # Ensure strictly greater mtime
    time.sleep(0.05)
    p.write_text(xml2, encoding="utf-8")
    import os
    now = time.time() + 2.0
    os.utime(p, (now, now))
    assert "New Wand" in (mgr.get_active_build_input() or "")


def test_build_overlay_inventory_and_loot_tray(tmp_path, economy_index):
    xml = '<PathOfBuilding2><Build level="80" className="Sorceress" ascendClassName="Stormweaver"/><Items activeItemSet="1"><Item id="1">Rarity: RARE\nTorment Chant\nDueling Wand\nItem Level: 75\nSockets: S\n+4 to Level of all Fire Spell Skills\n23% increased Cast Speed</Item><Item id="2">Rarity: RARE\nPain Call\nChiming Staff\nItem Level: 80\n49% more Spell Damage</Item><ItemSet id="1"><Slot name="Weapon 1" itemId="1"/><Slot name="Weapon 1 Swap" itemId="2"/></ItemSet></Items></PathOfBuilding2>'
    p = tmp_path / "build.xml"
    p.write_text(xml, encoding="utf-8")

    mgr = LiveSessionManager(session_path=tmp_path / "sess.json")
    mgr.load_local_pob_file(str(p))
    mgr.equip_item_in_active_build("Helmet", _SAMPLE_HELM)
    mgr.add_to_loot_tray({"name": "Entropy Spiral", "slot": "Ring 1", "rarity": "Rare", "item_text": _SAMPLE_RING})

    inv = build_overlay_inventory(mgr, economy_index, source="build")
    assert inv["slots"]["Weapon 1"]["name"] == "Torment Chant"
    assert inv["slots"]["Weapon 1 Swap"]["name"] == "Pain Call"
    assert inv["character"]["has_weapon_swap"] is True
    inv_live = build_overlay_inventory(mgr, economy_index, source="live")
    assert inv_live["slots"]["Helmet"]["is_override"] is True
    assert inv_live["slots"]["Helmet"]["name"] == "Crown of Stars"
    assert len(inv["weakest_slots"]) == 3
    assert len(inv["loot_tray"]) == 1
    assert len(inv["currency_strip"]) >= 2


def test_overlay_inventory_api_endpoints():
    from backend.api import create_app

    app = create_app(enable_pob_engine=False)
    client = TestClient(app)

    r_inv = client.get("/api/overlay/inventory")
    assert r_inv.status_code == 200
    body = r_inv.json()
    assert "slots" in body and "weakest_slots" in body and "loot_tray" in body

    # Sync Ring 1 then Ring 2 automatically
    r1 = client.post("/api/overlay/sync-slot", json={"item_text": _SAMPLE_RING})
    assert r1.status_code == 200
    slot1 = r1.json()["slot"]
    assert slot1 in ("Ring 1", "Ring 2")

    r2 = client.post("/api/overlay/sync-slot", json={"item_text": _SAMPLE_RING_2, "prefer_ring2": True})
    assert r2.status_code == 200
    assert r2.json()["slot"] == "Ring 2"

    # Clean up overrides
    client.delete("/api/overlay/override/Ring%201")
    client.delete("/api/overlay/override/Ring%202")

    # Overlay analyze auto-adds to loot tray
    r_eval = client.post("/api/gear/overlay-analyze", json={"item_text": _SAMPLE_HELM})
    assert r_eval.status_code == 200
    r_inv2 = client.get("/api/overlay/inventory")
    tray = r_inv2.json()["loot_tray"]
    assert any(x.get("name") == "Crown of Stars" for x in tray)
    target_id = next(x["id"] for x in tray if x.get("name") == "Crown of Stars")

    r_del = client.delete(f"/api/overlay/loot-tray/{target_id}")
    assert r_del.status_code == 200
    assert r_del.json()["ok"] is True


def test_live_char_does_not_mix_endgame_reference_build(tmp_path, economy_index):
    # Reference PoB2 build is Lv 98 Sorceress wearing Mageblood + Honour Shroud
    xml = '<PathOfBuilding2><Build level="98" className="Sorceress" ascendClassName="Chronomancer"/><Items activeItemSet="1"><Item id="1">Rarity: UNIQUE\nMageblood\nUtility Belt\nItem Level: 82</Item><Item id="2">Rarity: RARE\nHonour Shroud\nVile Robe\nItem Level: 81\n+96 to maximum Energy Shield</Item><ItemSet id="1"><Slot name="Belt" itemId="1"/><Slot name="Body Armour" itemId="2"/></ItemSet></Items></PathOfBuilding2>'
    p = tmp_path / "ref_lv98.xml"
    p.write_text(xml, encoding="utf-8")

    # Fake Client.txt for Act 1 Lv 4 Sorceress "dibular"
    ctxt = tmp_path / "Client.txt"
    ctxt.write_text("2026/12/28 20:00:00 100 [INFO Client 1] : dibular (Sorceress) is now level 4\n", encoding="utf-8")

    mgr = LiveSessionManager(session_path=tmp_path / "sess.json")
    mgr.set_client_txt_path(str(ctxt))
    mgr.load_local_pob_file(str(p))

    # In Live Char mode, Lv 98 Mageblood & Honour Shroud MUST NOT leak into dibular's slots!
    live_inv = build_overlay_inventory(mgr, economy_index, source="live")
    assert live_inv["pob_matches_live"] is False
    assert live_inv["build_mismatch"]["is_mismatch"] is True
    assert live_inv["slots"]["Belt"] is None
    assert live_inv["slots"]["Body Armour"] is None
    assert live_inv["reference_targets"]["Belt"]["name"] == "Mageblood"

    # In Ref Build mode, Lv 98 items appear cleanly
    ref_inv = build_overlay_inventory(mgr, economy_index, source="build")
    assert ref_inv["slots"]["Belt"]["name"] == "Mageblood"
    assert ref_inv["slots"]["Body Armour"]["name"] == "Honour Shroud"

    # Per-character gear isolation: syncing Ring 1 on dibular does NOT leak onto another character
    mgr.set_character_gear_slot("Ring 1", _SAMPLE_RING, character_name="dibular")
    mgr.pin_character("dibular")
    assert build_overlay_inventory(mgr, economy_index, source="live")["slots"]["Ring 1"]["name"] == "Entropy Spiral"
    mgr.pin_character("charliekirkicular")
    assert build_overlay_inventory(mgr, economy_index, source="live")["slots"]["Ring 1"] is None
