"""Standalone pytest audit suite for Crafting Helper snapshots, rules, Lv20/Lv80 profiles, and PoB2 eval."""

from __future__ import annotations

import json
from pathlib import Path
import sys

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.economy_studio.craft_simulator import simulate_craft_action
from backend.economy_studio.item_craft_coach import analyze_item_craft, parse_clipboard_item
from backend.live_economy import EconomyIndex
from backend.pob_data.affix_compiler import load_item_affixes


def _latest_run_dir() -> Path:
    bench_root = REPO_ROOT / "data" / "isolated_benchmarks"
    if not bench_root.is_dir():
        pytest.skip("No isolated_benchmarks directory present")
    candidates = sorted(
        (
            d
            for d in bench_root.glob("craft_helper_*")
            if d.is_dir()
            and list(d.glob("poe2db_mods_snapshot_*.json"))
            and list(d.glob("poeninja_prices_snapshot_*.json"))
            and list(d.glob("craft_helper_simulation_report_*.json"))
        ),
        key=lambda p: p.name,
        reverse=True,
    )
    if not candidates:
        pytest.skip("No craft_helper_* benchmark run folder found")
    return candidates[0]


def _load_bundle() -> tuple[dict, dict, dict]:
    run_dir = _latest_run_dir()
    poe2db = json.loads(next(run_dir.glob("poe2db_mods_snapshot_*.json")).read_text(encoding="utf-8"))
    poeninja = json.loads(next(run_dir.glob("poeninja_prices_snapshot_*.json")).read_text(encoding="utf-8"))
    report = json.loads(next(run_dir.glob("craft_helper_simulation_report_*.json")).read_text(encoding="utf-8"))
    return poe2db, poeninja, report


def _econ_from_snapshot(poeninja: dict) -> EconomyIndex:
    currency_prices: dict[str, dict] = {}
    for bucket, mapping in (poeninja.get("prices") or {}).items():
        for name, val in (mapping or {}).items():
            currency_prices[name] = {
                "price_ex": val.get("price_ex"),
                "price_div": val.get("price_div"),
                "category": bucket,
            }
    return EconomyIndex({
        "schema": "poe2_build_economy_v1",
        "league": poeninja.get("league") or "Conquerors of Wraeclast",
        "rates": dict(poeninja.get("rates") or {"ex_per_div": 352.3}),
        "currency_prices": currency_prices,
        "unique_prices": [],
    })


def test_poe2db_snapshot_schema_and_live_weights():
    poe2db, _, _ = _load_bundle()
    assert poe2db.get("generated_at_utc")
    assert poe2db.get("generated_at_local")
    assert poe2db.get("patch_version")
    assert int(poe2db.get("categories_count") or 0) >= 10
    assert int(poe2db.get("total_mods_count") or 0) > 1000
    checked = 0
    for cat in (poe2db.get("categories") or {}).values():
        for mod in (cat.get("mods") or [])[:5]:
            assert mod.get("side") in ("Prefix", "Suffix")
            assert int(mod.get("weight", -1)) >= 0
            assert int(mod.get("level", 0)) >= 1
            assert isinstance(mod.get("families"), list)
            assert isinstance(mod.get("tags"), list)
            checked += 1
    assert checked >= 50


def test_poeninja_snapshot_schema_and_live_prices():
    _, poeninja, _ = _load_bundle()
    assert poeninja.get("generated_at_utc")
    assert poeninja.get("generated_at_local")
    assert poeninja.get("league")
    assert float((poeninja.get("rates") or {}).get("ex_per_div") or 0.0) > 0.0
    prices = poeninja.get("prices") or {}
    assert len(prices.get("currencies") or {}) > 0
    assert len(prices.get("omens") or {}) > 0
    assert len(prices.get("essences") or {}) > 0


def test_simulation_report_covers_10_diverse_scenarios():
    _, _, report = _load_bundle()
    scenarios = report.get("scenarios") or []
    assert len(scenarios) == 10
    tiers = {s.get("profile_tier") for s in scenarios}
    assert {"lv20", "lv80"}.issubset(tiers)
    rarities = {s.get("rarity") for s in scenarios}
    assert {"Normal", "Magic", "Rare"}.issubset(rarities)
    assert any(bool(s.get("corrupted")) for s in scenarios)
    assert any(bool(s.get("fractured")) for s in scenarios)
    ps_pairs = {(int(s.get("prefix_count") or 0), int(s.get("suffix_count") or 0)) for s in scenarios}
    assert (0, 0) in ps_pairs
    assert (3, 3) in ps_pairs
    assert (report.get("steam_reference") or {}).get("read_only") is True


def test_pob2_dps_ehp_evaluated_for_all_scenarios():
    _, _, report = _load_bundle()
    scenarios = report.get("scenarios") or []
    assert len(scenarios) == 10
    for s in scenarios:
        imp = s.get("pob2_impact") or {}
        assert imp.get("ok") is True, f"PoB2 eval failed for {s.get('id')}"
        for field in ("dps_before", "dps_after", "ehp_before", "ehp_after"):
            assert isinstance(imp.get(field), (int, float))
    s10 = next(s for s in scenarios if s.get("id") == "S10")
    assert s10["pob2_impact"]["dps_delta_pct"] == 0.0
    assert s10["pob2_impact"]["ehp_delta_pct"] == 0.0


def test_direct_slot_limit_guard_on_full_3p3s():
    _, poeninja, _ = _load_bundle()
    affix_data = load_item_affixes(REPO_ROOT / "data" / "compiled" / "item_affixes.json")
    econ = _econ_from_snapshot(poeninja)
    mace = (
        "Item Class: Two Hand Maces\n"
        "Rarity: Rare\n"
        "Titan Crusher\n"
        "Forge Maul\n"
        "--------\n"
        "Item Level: 82\n"
        "--------\n"
        "140% increased Physical Damage\n"
        "Adds 32 to 58 Physical Damage\n"
        "+110 to maximum Life\n"
        "16% increased Attack Speed\n"
        "+28 to Strength\n"
        "+10 to Light Radius\n"
    )
    sim = simulate_craft_action(mace, "exalt", econ, affix_data=affix_data, archetype="attack_armour", trials=20, seed=42)
    parsed_after = parse_clipboard_item(sim["new_item_text"], affix_data)
    assert len(parsed_after["analyzed_mods"]) <= 6


def test_direct_corrupted_item_blocked():
    _, poeninja, _ = _load_bundle()
    affix_data = load_item_affixes(REPO_ROOT / "data" / "compiled" / "item_affixes.json")
    econ = _econ_from_snapshot(poeninja)
    belt = (
        "Item Class: Belts\n"
        "Rarity: Rare\n"
        "Iron Girdle\n"
        "Heavy Belt\n"
        "--------\n"
        "Item Level: 82\n"
        "--------\n"
        "+28 to Strength (implicit)\n"
        "--------\n"
        "+115 to maximum Life\n"
        "+140 to Armour\n"
        "+42 to maximum Mana\n"
        "+32% to Cold Resistance\n"
        "+30% to Lightning Resistance\n"
        "--------\n"
        "Corrupted\n"
    )
    coach = analyze_item_craft(belt, econ, affix_data=affix_data, archetype="attack_armour")
    assert "CORRUPTED" in str(coach.get("verdict") or "").upper()
    assert float(coach.get("estimated_cost_ex") or coach.get("est_cost_ex") or 0.0) == 0.0
    before_cnt = len(parse_clipboard_item(belt, affix_data)["analyzed_mods"])
    sim = simulate_craft_action(belt, "chaos", econ, affix_data=affix_data, archetype="attack_armour", trials=20, seed=9)
    after_cnt = len(parse_clipboard_item(sim["new_item_text"], affix_data)["analyzed_mods"])
    assert after_cnt == before_cnt


def test_direct_fractured_mod_immutable():
    _, poeninja, _ = _load_bundle()
    affix_data = load_item_affixes(REPO_ROOT / "data" / "compiled" / "item_affixes.json")
    econ = _econ_from_snapshot(poeninja)
    amulet = (
        "Item Class: Amulets\n"
        "Rarity: Rare\n"
        "Astral Locket\n"
        "Solar Amulet\n"
        "--------\n"
        "Item Level: 81\n"
        "--------\n"
        "+15 to Spirit (implicit)\n"
        "--------\n"
        "+3 to Level of all Spell Skills (fractured)\n"
        "+95 to maximum Energy Shield\n"
        "+22% to Fire Resistance\n"
        "+12 to Light Radius\n"
    )
    for act in ("dextral_annul", "chaos"):
        sim = simulate_craft_action(amulet, act, econ, affix_data=affix_data, archetype="spell_es", trials=50, seed=7)
        assert "+3 to level of all spell skills" in sim["new_item_text"].lower()


def test_lv20_vs_lv80_profile_differentiation():
    _, _, report = _load_bundle()
    profiles = report.get("profiles") or {}
    lv20_dps = [float(p["baseline_dps"]) for p in profiles.values() if p.get("tier") == "lv20"]
    lv80_dps = [float(p["baseline_dps"]) for p in profiles.values() if p.get("tier") == "lv80"]
    assert lv20_dps and lv80_dps
    assert max(lv80_dps) > max(lv20_dps)
    scenarios = report.get("scenarios") or []
    lv20_locked = [len((s.get("ilvl_breakpoints") or {}).get("locked_t1_mods") or []) for s in scenarios if s.get("profile_tier") == "lv20"]
    lv80_locked = [len((s.get("ilvl_breakpoints") or {}).get("locked_t1_mods") or []) for s in scenarios if s.get("profile_tier") == "lv80"]
    assert all(c > 0 for c in lv20_locked)
    assert min(lv80_locked) < min(lv20_locked)


def test_direct_mirrored_item_blocked():
    _, poeninja, _ = _load_bundle()
    affix_data = load_item_affixes(REPO_ROOT / "data" / "compiled" / "item_affixes.json")
    econ = _econ_from_snapshot(poeninja)
    staff = (
        "Item Class: Quarterstaves\n"
        "Rarity: Rare\n"
        "Tempest Pillar\n"
        "Bolting Quarterstaff\n"
        "--------\n"
        "Item Level: 84\n"
        "--------\n"
        "169% increased Physical Damage\n"
        "Adds 32 to 54 Physical Damage\n"
        "22% increased Attack Speed\n"
        "--------\n"
        "Mirrored\n"
    )
    coach = analyze_item_craft(staff, econ, affix_data=affix_data, archetype="attack_crit")
    assert "MIRRORED" in str(coach.get("verdict") or "").upper()
    assert float(coach.get("estimated_craft_cost_ex") or 0.0) == 0.0
    before_cnt = len(parse_clipboard_item(staff, affix_data)["analyzed_mods"])
    sim = simulate_craft_action(staff, "exalt", econ, affix_data=affix_data, archetype="attack_crit", trials=20, seed=7)
    after_cnt = len(parse_clipboard_item(sim["new_item_text"], affix_data)["analyzed_mods"])
    assert after_cnt == before_cnt


def test_direct_unique_item_not_mutated_by_simulator():
    _, poeninja, _ = _load_bundle()
    affix_data = load_item_affixes(REPO_ROOT / "data" / "compiled" / "item_affixes.json")
    econ = _econ_from_snapshot(poeninja)
    wand = (
        "Item Class: Wands\n"
        "Rarity: Unique\n"
        "Lifesprig\n"
        "Attuned Wand\n"
        "--------\n"
        "Item Level: 18\n"
        "--------\n"
        "+15 to maximum Mana\n"
        "15% increased Cast Speed\n"
        "+2 to Level of all Spell Skills\n"
    )
    before_cnt = len(parse_clipboard_item(wand, affix_data)["analyzed_mods"])
    sim = simulate_craft_action(wand, "exalt", econ, affix_data=affix_data, archetype="spell_es", trials=20, seed=11)
    after_cnt = len(parse_clipboard_item(sim["new_item_text"], affix_data)["analyzed_mods"])
    assert after_cnt == before_cnt


def test_single_line_mod_prefers_non_hybrid_group():
    affix_data = load_item_affixes(REPO_ROOT / "data" / "compiled" / "item_affixes.json")
    plate = (
        "Item Class: Body Armours\n"
        "Rarity: Rare\n"
        "Iron Shell\n"
        "Juggernaut Plate\n"
        "--------\n"
        "Item Level: 46\n"
        "--------\n"
        "20% increased Armour\n"
        "+6% to Chaos Resistance\n"
        "+9% to Fire Resistance\n"
    )
    parsed = parse_clipboard_item(plate, affix_data)
    arm_mod = parsed["analyzed_mods"][0]
    assert arm_mod["group"] == "LocalPhysicalDamageReductionRatingPercent"
