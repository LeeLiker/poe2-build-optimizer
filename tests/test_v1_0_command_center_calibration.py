"""Comprehensive PoE 2 1.0 (Conquerors of Wraeclast) calibration tests across all 4
Command Center modules: Craft Scanner/Craft-vs-Buy, Item Craft Coach, Atlas Profit,
and Accessory Audit (real PoB2 0.28.1 Jewel delta evaluation + duplicate charm checks).
"""

from __future__ import annotations

from fastapi.testclient import TestClient
import pytest

from backend.api import create_app
from backend.economy_studio.craft_ev import estimate_rare_craft_vs_buy
from backend.economy_studio.item_craft_coach import (
    analyze_item_craft,
    get_craft_coach_samples,
    parse_clipboard_item,
    recommend_target_affixes,
)
from backend.economy_studio.market_service import (
    compute_atlas_profit,
    scan_profitable_crafts,
)
from backend.live_economy import EconomyIndex, load_economy_cache
from backend.optimizer.accessory_audit import audit_jewels_flasks_charms
from backend.pob_data.affix_compiler import load_item_affixes
from backend.pob_data.compiler import load_compiled_data
from backend.pob_engine import PoB2Engine
from backend.pob_parser import parse_build


def _live_econ() -> EconomyIndex:
    snap = load_economy_cache("data/economy_cache.json") or {}
    return EconomyIndex(snap)


def test_craft_scanner_v1_0_recipes_and_craft_vs_buy() -> None:
    econ = _live_econ()
    routes = scan_profitable_crafts(econ)
    by_id = {r["id"]: r for r in routes}

    expected_ids = {
        "omen_crystallisation_perfect_essence",
        "well_of_souls_desecration_craft",
        "meta_2h_sword_craft",
        "meta_dagger_phys_craft",
        "meta_talisman_shapeshift_craft",
    }
    for rid in expected_ids:
        assert rid in by_id, f"Missing 1.0 craft recipe: {rid}"
        r = by_id[rid]
        assert float(r.get("total_cost_ex") or 0) > 0, f"{rid} has zero cost"
        assert float(r.get("expected_value_ex") or 0) > 0, f"{rid} has zero EV"
        prob_sum = sum(float(o.get("prob") or 0) for o in (r.get("outcomes") or []))
        assert abs(prob_sum - 1.0) <= 0.01, f"{rid} outcome probs sum to {prob_sum}"

    # Craft-vs-Buy should use 1.0 Perfect Essence / Crystallisation for mid & endgame
    cvb_mid = estimate_rare_craft_vs_buy("Weapon 1", ["+Physical Damage", "Attack Speed"], "mid", econ)
    mat_names_mid = " ".join(m["name"] for m in cvb_mid["materials"])
    assert "Perfect Essence" in mat_names_mid or "Crystallisation" in mat_names_mid
    assert any("1-Essence" in s for s in cvb_mid["steps"])

    cvb_end = estimate_rare_craft_vs_buy("Weapon 1", ["+Physical Damage", "Attack Speed", "Crit"], "endgame", econ)
    mat_names_end = " ".join(m["name"] for m in cvb_end["materials"])
    assert "Perfect Essence" in mat_names_end or "Crystallisation" in mat_names_end
    assert any("Well of Souls" in s for s in cvb_end["steps"])


def test_craft_coach_v1_0_bases_crystallisation_and_samples() -> None:
    econ = _live_econ()
    affixes = load_item_affixes("data/compiled/item_affixes.json")

    cases = [
        ("Item Class: Two Hand Swords\nRarity: Rare\nTest\nBalanced Longsword\nItem Level: 82\n160% increased Physical Damage\n", "Weapon 1", "melee_life", "Balanced Longsword"),
        ("Item Class: Daggers\nRarity: Rare\nTest\nCrescent Dagger\nItem Level: 82\n140% increased Physical Damage\n", "Weapon 1", "melee_life", "Crescent Dagger"),
        ("Item Class: Talismans\nRarity: Rare\nTest\nMaji Talisman\nItem Level: 81\n130% increased Physical Damage\n", "Weapon 1", "melee_life", "Maji Talisman"),
        ("Item Class: Traps\nRarity: Rare\nTest\nMechanised Trap\nItem Level: 82\n130% increased Physical Damage\n", "Weapon 1", "attack_bow", "Mechanised Trap"),
        ("Item Class: Targes\nRarity: Rare\nTest\nGolden Targe\nItem Level: 81\n+80 to maximum Life\n", "Weapon 2", "attack_bow", "Golden Targe"),
    ]
    for raw, exp_slot, exp_arch, exp_rec_base in cases:
        parsed = parse_clipboard_item(raw, affixes)
        assert parsed["slot"] == exp_slot, f"Bad slot for {exp_rec_base}: {parsed['slot']}"
        tgt = recommend_target_affixes(parsed["slot"], "auto", parsed["base_type"], affixes)
        assert tgt["archetype"] == exp_arch, f"Bad arch for {exp_rec_base}: {tgt['archetype']}"
        assert tgt["recommended_base"] == exp_rec_base, f"Bad rec base: {tgt['recommended_base']}"

    # 1-dead-suffix rare with 2+ good prefixes should recommend 1.0 Crystallisation + Perfect Essence
    sword_text = (
        "Item Class: Two Hand Swords\n"
        "Rarity: Rare\n"
        "Vengeance Edge\n"
        "Runeforged Balanced Longsword\n"
        "--------\n"
        "Item Level: 82\n"
        "--------\n"
        "165% increased Physical Damage\n"
        "Adds 42 to 81 Physical Damage\n"
        "+11 to Light Radius\n"
    )
    res = analyze_item_craft(sword_text, econ, affixes)
    step_titles = [s["action_title"] for s in res["steps"]]
    assert any("Crystallisation" in t for t in step_titles), f"Expected Crystallisation step in {step_titles}"
    assert any("Necromancy" in t for t in step_titles), f"Expected Well of Souls Desecration step in {step_titles}"
    assert any("Verisium" in w for w in res["warnings"]), f"Expected Verisium note in {res['warnings']}"
    assert "crystallisation_option" in res["advanced_options"]
    assert "desecration_option" in res["advanced_options"]

    sample_ids = {s["id"] for s in get_craft_coach_samples()}
    assert {
        "rare_ilvl82_balanced_longsword",
        "rare_ilvl82_crescent_dagger",
        "rare_ilvl81_maji_talisman",
    }.issubset(sample_ids)


def test_atlas_profit_v1_0_strategies_and_live_drops() -> None:
    econ = _live_econ()
    atlas = compute_atlas_profit(econ, maps_per_hour=12.0, tablet_tier="mid")
    strats = atlas["strategies"]
    by_id = {s["id"]: s for s in strats}
    assert len(strats) == 9
    assert "conquerors_castle_rush" in by_id
    assert "city_expedition_grand" in by_id
    for sid in ("conquerors_castle_rush", "city_expedition_grand"):
        st = by_id[sid]
        assert st["div_per_hour"] > 0, f"{sid} has non-positive div/hr: {st['div_per_hour']}"
        assert len(st["atlas_tree_order"]) >= 4
        assert st["craft_synergy"].get("label")

    breach_drops = {d["name"] for d in by_id["breach_juicing"]["drop_breakdown"]}
    assert "Breachlord's Rift" in breach_drops
    deli_drops = {d["name"] for d in by_id["delirium_emotions"]["drop_breakdown"]}
    assert "Simulacrum Splinter" in deli_drops
    ritual_drops = {d["name"] for d in by_id["ritual_omens"]["drop_breakdown"]}
    assert "Omen of Sinistral Erasure" in ritual_drops


def test_accessory_audit_batched_pob2_jewels_and_duplicate_charm_warning() -> None:
    compiled = load_compiled_data("data/compiled")
    tree = compiled["tree"]

    # Offline deterministic test for duplicate charm warning + batched eval_items contract
    mock_calls: list[list[dict[str, str]]] = []

    class _MockEngine:
        available = True

        def eval_items(self, raw_xml: str, items: list[dict[str, str]]) -> dict:
            mock_calls.append(items)
            return {
                "ok": True,
                "results": {
                    it["key"]: {"dps_pct": -18.5, "ehp_pct": -4.2, "dps_delta": -50000.0, "ehp_delta": -400.0}
                    for it in items
                },
            }

    parsed_offline = {
        "player_stats": {"Life": 1500, "EnergyShield": 0},
        "raw_xml": "<PathOfBuilding2/>",
        "tree": {"allocated_nodes": [13511, 17788], "socketed_jewels": {"13511": 1, "17788": 2}},
        "all_items": {
            "1": {"id": 1, "name": "Prism of Belief", "base_type": "Diamond", "rarity": "UNIQUE", "implicits": [], "explicits": []},
            "2": {"id": 2, "name": "Controlled Metamorphosis", "base_type": "Diamond", "rarity": "UNIQUE", "implicits": [], "explicits": []},
        },
        "equipped_items": {
            "Charm 1": {"name": "Stone Charm", "base_type": "Stone Charm", "implicits": [], "explicits": []},
            "Charm 2": {"name": "Stone Charm of the Distiller", "base_type": "Stone Charm", "implicits": [], "explicits": []},
            "Charm 3": {"name": "Thawing Charm", "base_type": "Thawing Charm", "implicits": [], "explicits": []},
        },
    }
    res_off = audit_jewels_flasks_charms(parsed_offline, tree, _MockEngine())
    assert len(mock_calls) == 1 and len(mock_calls[0]) == 2, "Expected 1 batched eval_items call for 2 jewels"
    assert all(j["dps_pct"] == 18.5 and j["ehp_pct"] == 4.2 and j["pob_verified"] for j in res_off["jewels"])
    assert "stun" in res_off["summary"]["duplicate_charm_protections"]
    assert any("Duplicate stun charm" in w for w in res_off["summary"]["warnings"])
    assert any(j["radius"] == 1200 for j in res_off["jewels"])

    # Live real PoB2 0.28.1 check on Lv 95 Comet Infernalist (skip cleanly only if pobb.in unreachable)
    try:
        pb_live = parse_build("https://pobb.in/OfGhc6YfAgd6")
    except Exception as exc:
        pytest.skip(f"pobb.in unreachable: {exc}")
    eng = PoB2Engine()
    try:
        res_live = audit_jewels_flasks_charms(pb_live, tree, eng)
    finally:
        eng.close()
    assert res_live["summary"]["total_jewels"] >= 4
    assert any(abs(float(j["dps_pct"])) > 10.0 for j in res_live["jewels"]), (
        f"Expected at least one jewel with >10% real PoB2 DPS impact, got {[(j['name'], j['dps_pct']) for j in res_live['jewels']]}"
    )
    assert "stun" in res_live["summary"]["duplicate_charm_protections"]
