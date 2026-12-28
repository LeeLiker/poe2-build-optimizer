"""Tests for backend.planner.skill_dna.analyze_skill_kit."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from backend.planner.skill_dna import analyze_skill_kit


def test_unknown_skill_raises():
    with pytest.raises(ValueError):
        analyze_skill_kit(
            "Does Not Exist Skill",
            [],
            {"by_name": {}},
            {"classes": [], "nodes": {}},
        )


@pytest.fixture()
def real_data():
    """Load real catalog and tree data, or skip if files are missing."""
    catalog_path = Path("data/compiled/skill_catalog.json")
    tree_path = Path("data/compiled/tree_1_0.json")
    if not catalog_path.exists() or not tree_path.exists():
        pytest.skip("Required data files not available")
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    tree = json.loads(tree_path.read_text(encoding="utf-8"))
    return catalog, tree


def test_flameblast_kit_real_data(real_data):
    catalog, tree = real_data
    res = analyze_skill_kit("Flameblast", ["Archmage"], catalog, tree)

    assert res["dna"]["delivery"] == "spell"
    assert "fire" in res["dna"]["damage_types"]
    assert res["dna"]["dominant_attribute"] == "int"
    assert res["dna"]["defense_archetype"] == "es_ci"
    assert len(res["missing_links"]) >= 1
    assert len(res["recommended_ascendancies"]) == 3
    assert any(
        a["class_name"] in ("Sorceress", "Witch", "Druid")
        for a in res["recommended_ascendancies"]
    )
    keystone_names = [k["name"] for k in res["recommended_keystones"]]
    assert "Blood Magic" not in keystone_names


def test_weapon_swap_warning():
    catalog = {
        "by_name": {
            "skill a": {
                "name": "Skill A",
                "icon": None,
                "color": 1,
                "gem_type": "attack",
                "tags": ["melee", "strike"],
                "weapon_requirements": ["One Hand Mace"],
                "spirit_cost": 0,
                "is_spirit": False,
                "description": "A melee strike skill.",
                "req_str": 50,
                "req_dex": 0,
                "req_int": 0,
            },
            "skill b": {
                "name": "Skill B",
                "icon": None,
                "color": 2,
                "gem_type": "attack",
                "tags": ["bow", "projectile"],
                "weapon_requirements": ["Bow"],
                "spirit_cost": 0,
                "is_spirit": False,
                "description": "A bow attack skill.",
                "req_str": 0,
                "req_dex": 50,
                "req_int": 0,
            },
        }
    }
    tree_data = {"classes": [], "nodes": {}}
    res = analyze_skill_kit("Skill A", ["Skill B"], catalog, tree_data)

    assert res["weapon_compatibility"]["weapon_swap_needed"] is True
    assert res["weapon_compatibility"]["warning"]


def test_spirit_deficit_warning():
    catalog = {
        "by_name": {
            "spirit skill one": {
                "name": "Spirit Skill One",
                "icon": None,
                "color": 3,
                "gem_type": "spell",
                "tags": ["spell", "curse"],
                "weapon_requirements": [],
                "spirit_cost": 60,
                "is_spirit": True,
                "description": "A spirit skill.",
                "req_str": 0,
                "req_dex": 0,
                "req_int": 50,
            },
            "spirit skill two": {
                "name": "Spirit Skill Two",
                "icon": None,
                "color": 3,
                "gem_type": "spell",
                "tags": ["spell", "aura"],
                "weapon_requirements": [],
                "spirit_cost": 60,
                "is_spirit": True,
                "description": "Another spirit skill.",
                "req_str": 0,
                "req_dex": 0,
                "req_int": 50,
            },
        }
    }
    tree_data = {"classes": [], "nodes": {}}
    res = analyze_skill_kit(
        "Spirit Skill One", ["Spirit Skill Two"], catalog, tree_data
    )

    assert res["spirit_budget"]["total_reserved"] == 120
    assert res["spirit_budget"]["deficit"] == 20
    assert res["spirit_budget"]["warning"]


def test_defense_pref_override():
    catalog = {
        "by_name": {
            "fire spell": {
                "name": "Fire Spell",
                "icon": None,
                "color": 3,
                "gem_type": "spell",
                "tags": ["spell", "fire", "area"],
                "weapon_requirements": [],
                "spirit_cost": 0,
                "is_spirit": False,
                "description": "A fire spell dealing area damage.",
                "req_str": 0,
                "req_dex": 0,
                "req_int": 80,
            },
        }
    }
    tree_data = {
        "classes": [
            {
                "name": "Witch",
                "ascendancies": [
                    {"name": "Infernalist"},
                ],
            }
        ],
        "nodes": {
            "n1": {
                "id": "n1",
                "name": "Chaos Inoculation",
                "is_keystone": True,
                "is_notable": False,
                "ascendancy": None,
                "stats": ["Chaos damage is taken from Energy Shield"],
            },
            "n2": {
                "id": "n2",
                "name": "Iron Reflexes",
                "is_keystone": True,
                "is_notable": False,
                "ascendancy": None,
                "stats": ["Dexterity provides Armour"],
            },
        },
    }
    res = analyze_skill_kit(
        "Fire Spell", [], catalog, tree_data, defense_pref="life_armour"
    )

    assert res["dna"]["defense_archetype"] == "life_armour"
    keystone_names = [k["name"] for k in res["recommended_keystones"]]
    assert "Chaos Inoculation" not in keystone_names


def test_flameblast_excludes_melee_ascendancies(real_data):
    """Spell delivery should not recommend attack-only ascendancies."""
    catalog, tree = real_data
    res = analyze_skill_kit("Flameblast", ["Archmage"], catalog, tree)

    melee_only = {"Smith of Kitava", "Titan", "Warbringer", "Deadeye", "Amazon"}
    recommended_names = {a["ascendancy"] for a in res["recommended_ascendancies"]}
    assert recommended_names.isdisjoint(melee_only), (
        f"Melee ascendancies found in recommendations: {recommended_names & melee_only}"
    )


def test_playstyle_shifts_stat_weights(real_data):
    """Different playstyles should shift stat weights accordingly."""
    catalog, tree = real_data

    res_hit = analyze_skill_kit("Flameblast", ["Archmage"], catalog, tree, playstyle="hit_crit")
    res_dot = analyze_skill_kit("Flameblast", ["Archmage"], catalog, tree, playstyle="dot_ailment")
    res_mana = analyze_skill_kit("Flameblast", ["Archmage"], catalog, tree, playstyle="mana_stack")

    # hit_crit has higher crit_multi than dot_ailment
    assert res_hit["dna"]["stat_weights"]["crit_multi"] > res_dot["dna"]["stat_weights"]["crit_multi"]

    # dot_ailment has higher dot_damage than hit_crit
    assert res_dot["dna"]["stat_weights"]["dot_damage"] > res_hit["dna"]["stat_weights"]["dot_damage"]

    # mana_stack has higher mana than hit_crit
    assert res_mana["dna"]["stat_weights"]["mana"] > res_hit["dna"]["stat_weights"]["mana"]

    # dna["playstyle"] matches the requested playstyle
    assert res_hit["dna"]["playstyle"] == "hit_crit"
    assert res_dot["dna"]["playstyle"] == "dot_ailment"
    assert res_mana["dna"]["playstyle"] == "mana_stack"


def test_all_classes_roster(real_data):
    """The all_classes roster should contain 10 classes with expected ascendancies."""
    catalog, tree = real_data
    res = analyze_skill_kit("Flameblast", ["Archmage"], catalog, tree)

    assert len(res["all_classes"]) == 10
    cls_names = {c["class_name"] for c in res["all_classes"]}
    assert "Duelist" in cls_names and "Shadow" in cls_names

    sorceress_entry = next(
        (c for c in res["all_classes"] if c["class_name"] == "Sorceress"), None
    )
    assert sorceress_entry is not None, "Sorceress class not found in all_classes"
    assert "Chronomancer" in sorceress_entry["ascendancies"]
    assert "Stormweaver" in sorceress_entry["ascendancies"]
