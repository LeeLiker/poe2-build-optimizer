"""Unit tests for backend.optimizer.profile."""

import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from backend.optimizer.profile import analyze_build_profile, score_stat_lines
from backend.pob_parser import parse_pob_xml

FIXTURES = _ROOT / "tests" / "fixtures"


def test_score_stat_lines_averages_ranges_and_strips_tags():
    weights = {"fire_damage": 2.0, "fire_res": 1.0}
    res = score_stat_lines(
        [
            "{desecrated}(10-20)% increased Fire Damage",
            "{enchant}{rune}+(20-30)% to Fire Resistance",
        ],
        weights,
    )
    assert res["offense"] == pytest.approx(30.0)
    assert res["defense"] == pytest.approx(25.0)
    assert res["total"] == pytest.approx(55.0)
    assert len(res["matched_reasons"]) == 2


def test_profile_real_flameblast_build_and_modes():
    xml_text = (FIXTURES / "sample_pob2.xml").read_text(encoding="utf-8")
    parsed = parse_pob_xml(xml_text)

    balanced = analyze_build_profile(parsed, mode="balanced")
    dps = analyze_build_profile(parsed, mode="dps")
    defense = analyze_build_profile(parsed, mode="defense")

    assert balanced["archetype"] == "spell_caster"
    assert "fire" in balanced["damage_types"]
    assert any(g["id"] == "missing_anoint" for g in balanced["gaps"])

    fire_gem_score = score_stat_lines(["+3 to Level of all Fire Spell Skills"], balanced["stat_weights"])["total"]
    bow_score = score_stat_lines(["30% increased Attack Damage"], balanced["stat_weights"])["total"]
    assert fire_gem_score > bow_score * 5

    dmg_line = ["40% increased Fire Damage"]
    es_line = ["+200 to maximum Energy Shield"]
    assert score_stat_lines(dmg_line, dps["stat_weights"])["offense"] > score_stat_lines(dmg_line, defense["stat_weights"])["offense"]
    assert score_stat_lines(es_line, defense["stat_weights"])["defense"] > score_stat_lines(es_line, dps["stat_weights"])["defense"]


def test_profile_synthetic_attack_build_detects_uncapped_res():
    build = {
        "level": 80,
        "class_name": "Ranger",
        "ascendancy": "Deadeye",
        "skills": {"main_skill": "Lightning Arrow", "main_supports": ["Crit Damage"], "groups": []},
        "player_stats": {
            "Life": 2200.0, "EnergyShield": 0.0, "Evasion": 5000.0,
            "FireResist": 50.0, "ColdResist": 75.0, "LightningResist": 75.0, "ChaosResist": -20.0,
            "CritChance": 35.0,
        },
        "equipped_items": {
            "Weapon 1": {"name": "Bow", "base_type": "Gemini Bow", "implicits": [], "explicits": [], "socket_count": 2, "socketed_runes": []},
        },
        "tree": {"allocated_nodes": []},
    }
    prof = analyze_build_profile(build)
    assert prof["archetype"] == "attack"
    assert "lightning" in prof["damage_types"]
    assert prof["is_crit"] is True
    gap_ids = {g["id"] for g in prof["gaps"]}
    assert "uncapped_fire_res" in gap_ids
    assert "negative_chaos_res" in gap_ids
    assert "low_pool_critical" in gap_ids
    assert "empty_socket_weapon_1" in gap_ids


def test_reduced_grenade_damage_is_negative():
    weights = {"weapon_damage": 2.4, "attack_damage": 2.6}
    assert score_stat_lines(["80% reduced Grenade Damage"], weights)["offense"] < 0.0
    assert score_stat_lines(["5% reduced Attack Speed with Crossbows"], {"attack_speed": 3.2})["offense"] < 0.0


def test_offerings_and_shades_life_ignored():
    weights = {"life": 0.34, "recoup": 0.40}
    assert score_stat_lines(
        ["Offerings have 30% increased Maximum Life", "Recover 3% of maximum Life when you create an Offering"],
        weights,
    )["defense"] == 0.0
    assert score_stat_lines(
        ["Shades have 25% increased maximum Life", "You Recoup 10% of damage taken by your Shades as Life"],
        weights,
    )["defense"] == 0.0


def test_armour_break_duration_not_armour_defense():
    weights = {"armour": 0.38, "global_defence": 0.65}
    assert score_stat_lines(["100% increased Armour Break Duration"], weights)["defense"] == 0.0


def test_new_armour_and_life_regen_patterns_score_positive():
    weights = {"armour": 0.38, "armour_ele": 0.70, "life_regen": 0.80}
    assert score_stat_lines(["+30% of Armour also applies to Fire Damage"], weights)["defense"] > 0.0
    assert score_stat_lines(["20% increased Life Regeneration rate"], weights)["defense"] > 0.0
    assert score_stat_lines(
        ["Gain Armour equal to 150% of total Strength Requirements of Equipped Boots, Gloves and Helmet"],
        weights,
    )["defense"] > 0.0
    assert score_stat_lines(["15% increased Life Recovery rate"], weights)["defense"] > 0.0
    assert score_stat_lines(["40% increased Flask Life Recovery rate"], weights)["defense"] > 0.0
    assert score_stat_lines(["Recover 3% of maximum Life on Kill"], weights)["defense"] > 0.0
    assert score_stat_lines(["20% reduced Life Regeneration Rate of targets per Impale"], weights)["defense"] == 0.0


def test_conditional_uptime_discounting():
    weights = {"attack_damage": 2.6}
    uncond = score_stat_lines(["25% increased Attack Damage"], weights)["offense"]
    low_life = score_stat_lines(["25% increased Attack Damage when on Low Life"], weights)["offense"]
    surrounded = score_stat_lines(["25% increased Attack Damage while Surrounded"], weights)["offense"]
    assert 0.0 < low_life < surrounded < uncond
