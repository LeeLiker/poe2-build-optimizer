"""Unit tests for backend.optimizer.recommender."""

import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from backend.live_economy import EconomyIndex
from backend.optimizer.recommender import recommend_upgrades


def _synthetic_data():
    compiled = {
        "tree": {
            "version": "1_0",
            "class_starts": {"Sorceress": 1},
            "nodes": {
                "1": {"id": 1, "name": "START", "x": 0, "y": 0, "stats": [], "connections": [2, 3], "is_notable": False, "is_keystone": False, "is_jewel_socket": False, "is_attribute": False, "ascendancy": None, "classes_start": ["Sorceress"], "recipe": []},
                "2": {"id": 2, "name": "Bridge Node", "x": 10, "y": 0, "stats": ["+5 to Strength"], "connections": [1, 4], "is_notable": False, "is_keystone": False, "is_jewel_socket": False, "is_attribute": False, "ascendancy": None, "classes_start": [], "recipe": []},
                "3": {"id": 3, "name": "Weak Leaf", "x": -10, "y": 0, "stats": ["+5 to Strength"], "connections": [1], "is_notable": False, "is_keystone": False, "is_jewel_socket": False, "is_attribute": False, "ascendancy": None, "classes_start": [], "recipe": []},
                "4": {"id": 4, "name": "Travel Int", "x": 20, "y": 0, "stats": ["+5 to Intelligence"], "connections": [2, 5, 6], "is_notable": False, "is_keystone": False, "is_jewel_socket": False, "is_attribute": False, "ascendancy": None, "classes_start": [], "recipe": []},
                "5": {"id": 5, "name": "Small Fire Step", "x": 30, "y": 0, "stats": ["10% increased Fire Damage"], "connections": [4, 7], "is_notable": False, "is_keystone": False, "is_jewel_socket": False, "is_attribute": False, "ascendancy": None, "classes_start": [], "recipe": []},
                "6": {"id": 6, "name": "Leaf Anchor", "x": 20, "y": 10, "stats": ["30% increased Spell Damage"], "connections": [4], "is_notable": True, "is_keystone": False, "is_jewel_socket": False, "is_attribute": False, "ascendancy": None, "classes_start": [], "recipe": []},
                "7": {"id": 7, "name": "Pyromancer Core", "x": 40, "y": 0, "stats": ["45% increased Fire Damage", "10% increased Cast Speed"], "connections": [5], "is_notable": True, "is_keystone": False, "is_jewel_socket": False, "is_attribute": False, "ascendancy": None, "classes_start": [], "recipe": []},
                "99": {"id": 99, "name": "Cheap Anoint", "x": 500, "y": 500, "stats": ["35% increased Fire Damage"], "connections": [], "is_notable": True, "is_keystone": False, "is_jewel_socket": False, "is_attribute": False, "ascendancy": None, "classes_start": [], "recipe": ["Ire", "Guilt", "Greed"]},
                "100": {"id": 100, "name": "Expensive Anoint", "x": 600, "y": 600, "stats": ["80% increased Fire Damage"], "connections": [], "is_notable": True, "is_keystone": False, "is_jewel_socket": False, "is_attribute": False, "ascendancy": None, "classes_start": [], "recipe": ["Isolation", "Isolation", "Isolation"]},
            },
        },
        "liquid_emotions": [
            {"id": "DistilledEmotion1", "name": "Diluted Liquid Ire", "tier_level": 1, "radius_jewel": False},
            {"id": "DistilledEmotion2", "name": "Diluted Liquid Guilt", "tier_level": 1, "radius_jewel": False},
            {"id": "DistilledEmotion3", "name": "Diluted Liquid Greed", "tier_level": 1, "radius_jewel": False},
            {"id": "DistilledEmotion10", "name": "Concentrated Liquid Isolation", "tier_level": 77, "radius_jewel": False},
        ],
        "runes": [
            {"name": "Storm Rune", "slot": "wand", "type": "Rune", "limit": 0, "level_req": 1, "stats": ["15% increased Fire Damage"], "local_mod": False},
            {"name": "Mirror Rune", "slot": "wand", "type": "Rune", "limit": 0, "level_req": 1, "stats": ["+2 to Level of all Spell Skills"], "local_mod": False},
            {"name": "Iron Rune", "slot": "body armour", "type": "Rune", "limit": 0, "level_req": 1, "stats": ["18% increased Armour, Evasion and Energy Shield"], "local_mod": True},
        ],
        "uniques": [
            {"name": "Cheap Wand", "base_type": "Dueling Wand", "category": "wand", "implicits": [], "explicits": ["+3 to Level of all Fire Spell Skills", "25% increased Cast Speed"]},
            {"name": "Mirror Wand", "base_type": "Dueling Wand", "category": "wand", "implicits": [], "explicits": ["+8 to Level of all Fire Spell Skills"]},
            {"name": "Mega Bow", "base_type": "Shortbow", "category": "bow", "implicits": [], "explicits": ["+8 to Level of all Fire Spell Skills"]},
        ],
        "bases": [],
    }
    economy = EconomyIndex({
        "schema": "poe2_build_economy_v1",
        "league": "Conquerors of Wraeclast",
        "rates": {"ex_per_div": 100.0},
        "currency_prices": {
            "Diluted Liquid Ire": {"price_ex": 1.0, "price_div": 0.01},
            "Diluted Liquid Guilt": {"price_ex": 1.0, "price_div": 0.01},
            "Diluted Liquid Greed": {"price_ex": 2.0, "price_div": 0.02},
            "Concentrated Liquid Isolation": {"price_ex": 1000.0, "price_div": 10.0},
            "Storm Rune": {"price_ex": 5.0, "price_div": 0.05},
            "Mirror Rune": {"price_ex": 5000.0, "price_div": 50.0},
            "Iron Rune": {"price_ex": 2.0, "price_div": 0.02},
            "Sibilant Catalyst": {"price_ex": 40.0, "price_div": 0.4},
        },
        "unique_prices": [
            {"name": "Cheap Wand", "base_type": "Dueling Wand", "category": "UniqueWeapons", "price_ex": 200.0, "price_div": 2.0, "listing_count": 50, "corrupted": False},
            {"name": "Mirror Wand", "base_type": "Dueling Wand", "category": "UniqueWeapons", "price_ex": 5000.0, "price_div": 50.0, "listing_count": 5, "corrupted": False},
            {"name": "Mega Bow", "base_type": "Shortbow", "category": "UniqueWeapons", "price_ex": 100.0, "price_div": 1.0, "listing_count": 50, "corrupted": False},
        ],
    })
    build = {
        "class_name": "Sorceress",
        "ascendancy": "Chronomancer",
        "level": 90,
        "player_stats": {"TotalDPS": 10000.0, "Life": 1500.0, "EnergyShield": 3000.0, "FireResist": 75.0, "ColdResist": 75.0, "LightningResist": 75.0, "ChaosResist": 40.0},
        "tree": {"allocated_nodes": [1, 2, 3, 4, 6]},
        "equipped_items": {
            "Weapon 1": {"name": "Starter Wand", "base_type": "Dueling Wand", "rarity": "RARE", "implicits": [], "explicits": ["10% increased Fire Damage"], "socket_count": 1, "socketed_runes": [], "corrupted": False},
            "Amulet": {"name": "Plain Amulet", "base_type": "Amber Amulet", "rarity": "RARE", "implicits": [], "explicits": ["+20 to maximum Energy Shield"], "socket_count": 0, "socketed_runes": [], "anoint": None, "corrupted": False},
        },
    }
    return build, compiled, economy


def test_recommender_respects_graph_connectivity_and_budget():
    build, compiled, economy = _synthetic_data()
    res = recommend_upgrades(build, compiled, economy, mode="balanced", max_budget_div=5.0, max_hops=3)

    # Passive addition finds Pyromancer Core 2 hops away through node 5.
    assert res["passive_additions"][0]["node_id"] == 7
    assert res["passive_additions"][0]["path_node_ids"] == [5, 7]
    assert res["passive_additions"][0]["points_needed"] == 2

    # Connectivity guard: Bridge Node 2 must NEVER be suggested for removal!
    drop_ids = {r["node_id"] for r in res["passive_removals"]}
    assert 2 not in drop_ids
    assert 3 in drop_ids  # Weak Leaf is safe to drop

    # Anoint respects 5 div budget (excludes 30 div Isolation anoint).
    anoint_names = [a["name"] for a in res["anoint_recommendations"]]
    assert "Cheap Anoint" in anoint_names
    assert "Expensive Anoint" not in anoint_names

    # Rune fills empty Weapon 1 socket and excludes 50 div Mirror Rune.
    rune_names = [c["suggested_component"] for c in res["component_recommendations"]]
    assert "Storm Rune" in rune_names
    assert "Mirror Rune" not in rune_names

    # Unique excludes Bow (wrong weapon class) and Mirror Wand (over 5 div budget).
    uniq_names = [u["suggested_unique"] for u in res["item_recommendations"]["unique_upgrades"]]
    assert "Cheap Wand" in uniq_names
    assert "Mirror Wand" not in uniq_names
    assert "Mega Bow" not in uniq_names

    # tree_graph tags nodes cleanly.
    status_by_id = {n["id"]: n["status"] for n in res["tree_graph"]["nodes"]}
    assert status_by_id[7] == "recommended_add"
    assert status_by_id[3] == "recommended_drop"
    assert status_by_id[1] == "allocated"
