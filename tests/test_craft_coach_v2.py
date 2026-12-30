"""Comprehensive tests for Item Craft Coach v2 (pool odds, simulator, diff, recombinator)."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient
import pytest

ROOT = Path(__file__).resolve().parent.parent

from backend.economy_studio.craft_simulator import (
    compute_advanced_options,
    compute_item_diff,
    compute_pool_odds,
    evaluate_recombinator,
    simulate_craft_action,
)
from backend.economy_studio.item_craft_coach import (
    analyze_item_craft,
    parse_clipboard_item,
    recommend_target_affixes,
)
from backend.live_economy import EconomyIndex, load_economy_cache

_WAND_ILVL79 = """Item Class: Wands
Rarity: Rare
Storm Bite
Dueling Wand
--------
Item Level: 79
--------
+62% increased Spell Damage
+18% increased Cast Speed
"""

_WAND_ILVL82 = """Item Class: Wands
Rarity: Rare
Storm Bite
Dueling Wand
--------
Item Level: 82
--------
+62% increased Spell Damage
+18% increased Cast Speed
"""

_CHEST_4MOD = """Item Class: Body Armours
Rarity: Rare
Soul Mantle
Vile Robe
--------
Quality: +20%
Sockets: S S
--------
Item Level: 82
--------
+118 to maximum Energy Shield
94% increased Energy Shield
+41% to Fire Resistance
+38% to Cold Resistance
"""

_RING_5MOD = """Item Class: Rings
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
+11 to Accuracy Rating
"""

_CORRUPTED = """Item Class: Wands
Rarity: Rare
Blight Fang
Dueling Wand
--------
Item Level: 75
--------
+18% increased Spell Damage
+14 to Light Radius
+11% to Fire Resistance
--------
Corrupted
"""


@pytest.fixture(scope="session")
def affix_data():
    path = ROOT / "data" / "compiled" / "item_affixes.json"
    if not path.exists():
        pytest.skip("Affix data missing")
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def economy_index():
    path = ROOT / "data" / "economy_cache.json"
    if not path.exists():
        pytest.skip("Economy cache missing")
    return EconomyIndex(load_economy_cache(str(path)))


def test_pool_odds_and_ilvl_breakpoints(affix_data, economy_index):
    p79 = parse_clipboard_item(_WAND_ILVL79, affix_data)
    t79 = recommend_target_affixes(p79["slot"], "spell_es", p79["base_type"], affix_data)
    odds79 = compute_pool_odds(p79, t79, affix_data, economy_index)

    assert odds79["prefix_pool_count"] > 0
    assert odds79["suffix_pool_count"] > 0
    assert odds79["open_prefix_hit_pct"] >= 0.0
    assert odds79["expected_ev_cost_ex"] >= 0.0
    assert "ilvl_breakpoints" in odds79
    locked79 = odds79["ilvl_breakpoints"]["locked_t1_mods"]
    assert isinstance(locked79, list) and len(locked79) >= 1
    assert all(m["required_ilvl"] > 79 for m in locked79)

    p82 = parse_clipboard_item(_WAND_ILVL82, affix_data)
    t82 = recommend_target_affixes(p82["slot"], "spell_es", p82["base_type"], affix_data)
    odds82 = compute_pool_odds(p82, t82, affix_data, economy_index)
    assert len(odds82["ilvl_breakpoints"]["locked_t1_mods"]) < len(locked79)


def test_advanced_options_fracture_and_annul(affix_data, economy_index):
    parsed_4 = parse_clipboard_item(_CHEST_4MOD, affix_data)
    t4 = recommend_target_affixes(parsed_4["slot"], "spell_es", parsed_4["base_type"], affix_data)
    for m in parsed_4["analyzed_mods"]:
        m["quality"] = "keeper"
    adv = compute_advanced_options(parsed_4, economy_index)
    assert adv["fracture_ev"]["available"] is True
    assert adv["fracture_ev"]["hit_chance_pct"] == 100.0
    assert adv["fracture_ev"]["verdict"] == "CONSIDER FRACTURING"
    assert len(adv["annul_options"]) >= 2

    parsed_c = parse_clipboard_item(_CORRUPTED, affix_data)
    adv_c = compute_advanced_options(parsed_c, economy_index)
    assert adv_c["fracture_ev"]["available"] is False


def test_simulate_craft_action_seeded_determinism(affix_data, economy_index):
    r1 = simulate_craft_action(_CHEST_4MOD, "sinistral_exalt", economy_index, affix_data, seed=42, trials=40)
    r2 = simulate_craft_action(_CHEST_4MOD, "sinistral_exalt", economy_index, affix_data, seed=42, trials=40)
    assert r1["ok"] is True
    assert r1["new_item_text"] == r2["new_item_text"]
    assert r1["monte_carlo"]["trials"] == 40
    assert 0.0 <= r1["monte_carlo"]["keeper_hit_pct"] <= 100.0
    assert r1["diff"]["decision"] in ("STOP & KEEP / SELL", "KEEP GOING", "BRICKED — ABORT")

    rf = simulate_craft_action(_CHEST_4MOD, "fracture", economy_index, affix_data, seed=7, trials=20)
    assert "(fractured)" in rf["new_item_text"]

    rw = simulate_craft_action(_RING_5MOD, "whittling", economy_index, affix_data, seed=9, trials=20)
    assert rw["action"] == "whittling"

    rv = simulate_craft_action(_CHEST_4MOD, "vaal", economy_index, affix_data, seed=11, trials=20)
    assert "Corrupted" in rv["new_item_text"]


def test_item_diff_detects_added_and_removed(affix_data):
    upgraded = _WAND_ILVL82 + "+32% to Fire Resistance\n"
    diff = compute_item_diff(_WAND_ILVL82, upgraded, affix_data)
    assert len(diff["added_mods"]) == 1
    assert "Fire Resistance" in diff["added_mods"][0]["text"]
    assert diff["removed_mods"] == []
    assert diff["decision"] in ("KEEP GOING", "STOP & KEEP / SELL", "BRICKED — ABORT")


def test_evaluate_recombinator_compatible_and_incompatible(affix_data, economy_index):
    ok_res = evaluate_recombinator(_WAND_ILVL79, _WAND_ILVL82, economy_index, affix_data)
    assert ok_res["compatible"] is True
    assert 0.0 < ok_res["success_chance_pct"] <= 78.0
    assert len(ok_res["combined_targets"]) >= 1

    bad_res = evaluate_recombinator(_WAND_ILVL82, _CHEST_4MOD, economy_index, affix_data)
    assert bad_res["compatible"] is False
    assert bad_res["verdict"] == "INCOMPATIBLE"


def test_analyze_item_coach_v2_fields(affix_data, economy_index):
    res = analyze_item_craft(
        item_text=_RING_5MOD,
        economy_index=economy_index,
        affix_data=affix_data,
        previous_item_text=_WAND_ILVL82,
        build_personalization={"active_build_label": "Test", "priority_stats": ["lightning resistance"]},
    )
    assert "pool_odds" in res
    assert "advanced_options" in res
    assert res["step_diff"] is not None
    assert res["funding_bridge"] is not None
    assert res["funding_bridge"]["fastest_strategy"]["div_per_hour"] > 0


def test_craft_coach_v2_api_endpoints():
    from backend.api import create_app

    app = create_app(enable_pob_engine=False)
    client = TestClient(app)

    r_coach = client.post("/api/studio/item-craft-coach", json={
        "item_text": _CHEST_4MOD,
        "archetype": "spell_es",
        "budget_tier": "mid",
    })
    assert r_coach.status_code == 200
    body = r_coach.json()
    assert "pool_odds" in body
    assert "advanced_options" in body
    assert "funding_bridge" in body
    assert body.get("similar_trade_url") is not None

    r_sim = client.post("/api/studio/item-craft-coach/simulate", json={
        "item_text": _CHEST_4MOD,
        "action": "sinistral_exalt",
        "trials": 30,
        "seed": 123,
    })
    assert r_sim.status_code == 200
    assert r_sim.json()["ok"] is True

    r_rec = client.post("/api/studio/item-craft-coach/recombine", json={
        "left_item_text": _WAND_ILVL79,
        "right_item_text": _WAND_ILVL82,
    })
    assert r_rec.status_code == 200
    assert r_rec.json()["compatible"] is True


def test_normal_and_magic_exalt_blocked_in_simulator(affix_data, economy_index):
    normal_wand = "Item Class: Wands\nRarity: Normal\nWithered Wand\n--------\nItem Level: 22\n"
    magic_ring = (
        "Item Class: Rings\nRarity: Magic\nSapphire Ring\n--------\nItem Level: 24\n"
        "--------\n+24% to Cold Resistance (implicit)\n--------\n+28 to maximum Life\n+19% to Fire Resistance\n"
    )
    sn = simulate_craft_action(normal_wand, "exalt", economy_index, affix_data=affix_data, archetype="spell_es", trials=50, seed=1)
    assert len(parse_clipboard_item(sn["new_item_text"], affix_data)["analyzed_mods"]) == 0
    sm = simulate_craft_action(magic_ring, "exalt", economy_index, affix_data=affix_data, archetype="spell_es", trials=50, seed=2)
    assert len(parse_clipboard_item(sm["new_item_text"], affix_data)["analyzed_mods"]) == 2


def test_base_legal_ilvl_parsing_on_lv20_helmet(affix_data):
    helm = (
        "Item Class: Helmets\nRarity: Rare\nDusk Crest\nTwig Circlet\n--------\nItem Level: 26\n"
        "--------\n+18 to maximum Energy Shield\n+22 to maximum Mana\n+14% to Lightning Resistance\n"
    )
    parsed = parse_clipboard_item(helm, affix_data)
    assert all(int(m["ilvl_req"]) <= 26 for m in parsed["analyzed_mods"])


def test_whittling_maul_no_duplicate_attack_speed(affix_data, economy_index):
    maul = (
        "Item Class: Two Hand Maces\nRarity: Rare\nTitan Crusher\nForge Maul\n--------\nItem Level: 82\n"
        "--------\n140% increased Physical Damage\nAdds 32 to 58 Physical Damage\n+110 to maximum Life\n"
        "16% increased Attack Speed\n+28 to Strength\n+10 to Light Radius\n"
    )
    for seed in range(10, 20):
        sim = simulate_craft_action(maul, "whittling", economy_index, affix_data=affix_data, archetype="attack_armour", trials=20, seed=seed)
        parsed_after = parse_clipboard_item(sim["new_item_text"], affix_data)
        as_lines = [m["text"] for m in parsed_after["analyzed_mods"] if "increased attack speed" in m["text"].lower()]
        assert len(as_lines) <= 1


def test_pool_odds_and_mc_parity_on_lv20_and_endgame(affix_data, economy_index):
    from backend.economy_studio.item_craft_coach import recommend_target_affixes

    helm = (
        "Item Class: Helmets\nRarity: Rare\nDusk Crest\nTwig Circlet\n--------\nItem Level: 26\n"
        "--------\n+18 to maximum Energy Shield\n+22 to maximum Mana\n+14% to Lightning Resistance\n"
    )
    parsed = parse_clipboard_item(helm, affix_data)
    t_info = recommend_target_affixes("Helmet", "spell_es", parsed["base_type"], affix_data)
    odds = compute_pool_odds(parsed, t_info, affix_data, economy_index)
    p_an = (odds["open_prefix_hit_pct"] + odds["open_suffix_hit_pct"]) / 2.0
    sim = simulate_craft_action(helm, "exalt", economy_index, affix_data=affix_data, archetype="spell_es", trials=200, seed=42)
    p_mc = sim["monte_carlo"]["keeper_hit_pct"]
    assert p_an > 0.0
    assert abs(p_mc - p_an) <= 10.0

