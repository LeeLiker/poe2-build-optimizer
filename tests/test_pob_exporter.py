"""Tests for backend.planner.pob_exporter."""

from __future__ import annotations

import base64
import json
import zlib
from pathlib import Path

import pytest

from backend.planner.pob_exporter import (
    build_pob2_xml,
    encode_pob2_code,
    generate_full_plan,
    select_best_supports,
    build_gear_blueprint,
    _compute_synergy_score,
    _resolve_class_ids,
    _safe_float,
    _safe_int,
    _escape_attr,
    _build_attr,
    _build_attrs,
    _try_trade_url,
    _BASE_WEAPON_MAP,
    _META_TOKENS,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def compiled():
    """Load compiled data; skip tests that require it if files are missing."""
    from backend.pob_data.compiler import load_compiled_data
    return load_compiled_data()


@pytest.fixture
def catalog():
    """Load skill catalog; skip if missing."""
    catalog_path = Path("data/compiled/skill_catalog.json")
    if not catalog_path.exists():
        pytest.skip("data/compiled/skill_catalog.json not found")
    with open(catalog_path, encoding="utf-8") as f:
        return json.load(f)


@pytest.fixture
def tree_data():
    """Load tree data; skip if missing."""
    tree_path = Path("data/compiled/tree_1_0.json")
    if not tree_path.exists():
        pytest.skip("data/compiled/tree_1_0.json not found")
    with open(tree_path, encoding="utf-8") as f:
        return json.load(f)


# ---------------------------------------------------------------------------
# test_encode_pob2_code_decodes
# ---------------------------------------------------------------------------

class TestEncodePob2CodeDecodes:
    """Unit test that encode_pob2_code round-trips cleanly."""

    def test_encode_pob2_code_decodes(self):
        original = "<PathOfBuilding2/>"
        code = encode_pob2_code(original)
        assert isinstance(code, str)
        assert len(code) > 0

        # Decode back
        decompressed = zlib.decompress(base64.urlsafe_b64decode(code))
        assert decompressed.decode("utf-8") == original

    def test_encode_pob2_code_complex_xml(self):
        original = '<PathOfBuilding2><Build className="Warrior" level="95"/></PathOfBuilding2>'
        code = encode_pob2_code(original)
        decompressed = zlib.decompress(base64.urlsafe_b64decode(code))
        assert decompressed.decode("utf-8") == original

    def test_encode_pob2_code_unicode(self):
        original = "<PathOfBuilding2>café</PathOfBuilding2>"
        code = encode_pob2_code(original)
        decompressed = zlib.decompress(base64.urlsafe_b64decode(code))
        assert decompressed.decode("utf-8") == original

    def test_encode_pob2_code_empty_string(self):
        original = ""
        code = encode_pob2_code(original)
        decompressed = zlib.decompress(base64.urlsafe_b64decode(code))
        assert decompressed.decode("utf-8") == original


# ---------------------------------------------------------------------------
# test_encode_and_roundtrip_pob2_xml
# ---------------------------------------------------------------------------

class TestEncodeAndRoundtripPob2Xml:
    """Integration test: generate_full_plan produces valid export code."""

    def test_encode_and_roundtrip_pob2_xml(self, catalog, compiled):
        from backend.pob_parser import parse_build

        plan = generate_full_plan(
            "Flameblast",
            ["Archmage"],
            catalog,
            compiled,
            use_pob_engine=False,
        )

        # export_code is a non-empty string
        assert isinstance(plan["export_code"], str)
        assert len(plan["export_code"]) > 0

        # parse_build succeeds
        parsed = parse_build(plan["export_code"])
        assert parsed is not None

        # class_name matches
        assert parsed["class_name"] == plan["route"]["class_name"]

        # ascendancy matches
        assert parsed["ascendancy"] == plan["route"]["ascendancy"]

        # flameblast in main skill
        assert "flameblast" in str(parsed["skills"]["main_skill"]).lower()

        # allocated nodes >= 30
        assert len(parsed["tree"]["allocated_nodes"]) >= 30

        # supports >= 3
        assert len(plan["supports"]) >= 3

        # gear blueprint slots >= 8
        assert len(plan["gear_blueprint"]["slots"]) >= 8

        # synergistic uniques >= 1
        assert len(plan["gear_blueprint"]["synergistic_uniques"]) >= 1


# ---------------------------------------------------------------------------
# test_attack_starter_weapon_xml
# ---------------------------------------------------------------------------

class TestAttackStarterWeaponXml:
    """Verify that attack skills get a starter weapon in the XML."""

    def test_attack_starter_weapon_xml(self, catalog, compiled):
        plan = generate_full_plan(
            "Leap Slam",
            [],
            catalog,
            compiled,
            class_name="Warrior",
            use_pob_engine=False,
        )

        code = plan["export_code"]
        xml_str = zlib.decompress(base64.urlsafe_b64decode(code)).decode("utf-8")

        # Should contain Wooden Club or Item id="1"
        assert "Wooden Club" in xml_str or 'Item id="1"' in xml_str

    def test_attack_starter_weapon_xml_bow(self, catalog, compiled):
        plan = generate_full_plan(
            "Lightning Arrow",
            [],
            catalog,
            compiled,
            class_name="Ranger",
            use_pob_engine=False,
        )

        code = plan["export_code"]
        xml_str = zlib.decompress(base64.urlsafe_b64decode(code)).decode("utf-8")

        # Should contain some item reference
        assert 'Item id="1"' in xml_str or "Shortbow" in xml_str


# ---------------------------------------------------------------------------
# Additional unit tests for helper functions
# ---------------------------------------------------------------------------

class TestSafeFloat:
    def test_valid_float(self):
        assert _safe_float(3.14) == 3.14

    def test_valid_int(self):
        assert _safe_float(5) == 5.0

    def test_valid_string(self):
        assert _safe_float("2.5") == 2.5

    def test_none(self):
        assert _safe_float(None) == 0.0

    def test_invalid_string(self):
        assert _safe_float("not_a_number") == 0.0

    def test_custom_default(self):
        assert _safe_float(None, default=1.0) == 1.0


class TestSafeInt:
    def test_valid_int(self):
        assert _safe_int(42) == 42

    def test_valid_string(self):
        assert _safe_int("10") == 10

    def test_none(self):
        assert _safe_int(None) == 0

    def test_invalid(self):
        assert _safe_int("abc") == 0

    def test_custom_default(self):
        assert _safe_int(None, default=5) == 5


class TestEscapeAttr:
    def test_simple(self):
        result = _escape_attr("hello")
        assert result.startswith('"') or result.startswith("'")

    def test_special_chars(self):
        result = _escape_attr('he said "hi"')
        assert isinstance(result, str)
        assert len(result) > 0


class TestBuildAttr:
    def test_basic(self):
        result = _build_attr("name", "value")
        assert "name=" in result
        assert "value" in result


class TestBuildAttrs:
    def test_multiple_pairs(self):
        result = _build_attrs([("a", "1"), ("b", "2")])
        assert "a=" in result
        assert "b=" in result

    def test_empty(self):
        result = _build_attrs([])
        assert result == ""


class TestResolveClassIds:
    def test_found(self):
        tree_data = {
            "classes": [
                {"name": "Warrior", "integerId": 6, "ascendancies": [{"name": "Berserker", "internalId": "Warrior1"}, {"name": "Chieftain", "internalId": "Warrior2"}]},
                {"name": "Ranger", "integerId": 2, "ascendancies": [{"name": "Deceiver", "internalId": "Ranger1"}]},
            ]
        }
        class_id, class_internal, ascend_id, asc_internal = _resolve_class_ids("Warrior", "Berserker", tree_data)
        assert class_id == 1
        assert class_internal == "6"
        assert ascend_id == 1
        assert asc_internal == "Warrior1"

    def test_not_found(self):
        tree_data = {"classes": []}
        class_id, class_internal, ascend_id, asc_internal = _resolve_class_ids("Unknown", "None", tree_data)
        assert class_id == 0
        assert class_internal == ""
        assert ascend_id == 0
        assert asc_internal == ""

    def test_case_insensitive(self):
        tree_data = {
            "classes": [
                {"name": "Warrior", "integerId": 6, "ascendancies": [{"name": "Berserker"}]},
            ]
        }
        class_id, class_internal, ascend_id, asc_internal = _resolve_class_ids("warrior", "berserker", tree_data)
        assert class_id == 1
        assert class_internal == "6"
        assert ascend_id == 1


class TestComputeSynergyScore:
    def test_exclude_skill_types(self):
        support = {"exclude_skill_types": ["spell"], "name": "test", "description": ""}
        dna = {"skill_types": ["spell"]}
        score = _compute_synergy_score(support, dna)
        assert score == -999.0

    def test_require_skill_types_not_met(self):
        support = {"require_skill_types": ["bow"], "name": "test", "description": ""}
        dna = {"skill_types": ["spell"]}
        score = _compute_synergy_score(support, dna)
        assert score == -999.0

    def test_require_skill_types_met(self):
        support = {"require_skill_types": ["spell"], "name": "more spell damage", "description": "more damage"}
        dna = {"skill_types": ["spell"]}
        score = _compute_synergy_score(support, dna)
        assert score > 0

    def test_meta_tokens_ignored(self):
        support = {"require_skill_types": ["AND", "OR"], "name": "test", "description": ""}
        dna = {"skill_types": ["spell"]}
        score = _compute_synergy_score(support, dna)
        # Should not be -999 because meta tokens are ignored
        assert score != -999.0


class TestSelectBestSupports:
    def test_basic_selection(self):
        main_skill_entry = {"skill_types": ["spell", "fire"]}
        dna_result = {"dna": {"skill_types": ["spell"], "mechanics": [], "damage_types": ["fire"], "delivery": "spell"}}
        catalog = {
            "supports": [
                {"name": "More Damage", "description": "more spell damage", "gem_family": ["more"], "tier": 1, "exclude_skill_types": [], "require_skill_types": []},
                {"name": "Fire Pen", "description": "more fire damage penetration", "gem_family": ["fire_pen"], "tier": 2, "exclude_skill_types": [], "require_skill_types": []},
                {"name": "Cast Speed", "description": "more cast speed", "gem_family": ["cast_speed"], "tier": 1, "exclude_skill_types": [], "require_skill_types": []},
            ]
        }
        results = select_best_supports(main_skill_entry, dna_result, catalog, top_n=5)
        assert isinstance(results, list)
        assert len(results) >= 1
        for r in results:
            assert "name" in r
            assert "synergy_score" in r


class TestBuildGearBlueprint:
    def test_basic_blueprint(self):
        dna_result = {"dna": {"delivery": "spell", "damage_types": ["fire"], "defense_archetype": "es", "stat_weights": {}}}
        compiled_data = {
            "uniques": [
                {"name": "Test Unique", "implicits": ["+10% fire"], "explicits": []},
            ],
            "tree": {"nodes": []},
            "runes": [],
        }
        result = build_gear_blueprint(dna_result, compiled_data)
        assert "slots" in result
        assert "synergistic_uniques" in result
        assert "recommended_anoints" in result
        assert "recommended_runes" in result
        assert len(result["slots"]) >= 8


class TestTryTradeUrl:
    def test_fallback_url(self):
        url = _try_trade_url("Standard", "Helmet", [])
        assert "pathofexile.com" in url
        assert "Standard" in url


class TestBuildPob2Xml:
    def test_basic_xml_generation(self):
        tree_data = {
            "classes": [{"name": "Warrior", "ascendancies": [{"name": "Berserker"}]}],
            "tree_version": "1_0",
        }
        main_skill_entry = {
            "gem_id": "gem1",
            "variant_id": "var1",
            "granted_effect_id": "eff1",
            "name": "Flameblast",
            "weapon_requirements": ["wand"],
        }
        route = {
            "allocated_nodes": [1, 2, 3],
            "ascendancy_nodes": [10],
            "attribute_overrides": {"str": [1], "dex": [], "int": []},
        }
        xml_str = build_pob2_xml(
            class_name="Warrior",
            ascendancy="Berserker",
            level=95,
            main_skill_entry=main_skill_entry,
            support_entries=[],
            secondary_entries=[],
            route=route,
            tree_data=tree_data,
        )
        assert "<PathOfBuilding2>" in xml_str
        assert "Warrior" in xml_str
        assert "Flameblast" in xml_str

    def test_xml_with_supports(self):
        tree_data = {
            "classes": [{"name": "Ranger", "ascendancies": []}],
        }
        main_skill_entry = {
            "gem_id": "g1",
            "variant_id": "v1",
            "granted_effect_id": "e1",
            "name": "Power Siphon",
            "weapon_requirements": ["bow"],
        }
        supports = [
            {"gem_id": "s1", "variant_id": "v2", "granted_effect_id": "e2", "name": "Support A"},
        ]
        route = {"allocated_nodes": [1], "ascendancy_nodes": [], "attribute_overrides": {}}
        xml_str = build_pob2_xml(
            class_name="Ranger",
            ascendancy="",
            level=90,
            main_skill_entry=main_skill_entry,
            support_entries=supports,
            secondary_entries=[],
            route=route,
            tree_data=tree_data,
        )
        assert "Support A" in xml_str
        assert "Power Siphon" in xml_str


class TestBaseWeaponMap:
    def test_known_weapons(self):
        assert _BASE_WEAPON_MAP["bow"] == "Shortbow"
        assert _BASE_WEAPON_MAP["wand"] == "Withered Wand"
        assert _BASE_WEAPON_MAP["axe"] == "Rusted Axe"

    def test_all_entries_are_strings(self):
        for key, value in _BASE_WEAPON_MAP.items():
            assert isinstance(key, str)
            assert isinstance(value, str)


class TestMetaTokens:
    def test_meta_tokens_content(self):
        assert "AND" in _META_TOKENS
        assert "OR" in _META_TOKENS
        assert "NOT" in _META_TOKENS


def test_dna_accurate_gear_blueprint_and_weighted_trade_urls():
    import json
    from pathlib import Path
    from backend.pob_data.affix_compiler import load_trade_stats
    from backend.pob_data.compiler import load_compiled_data
    from backend.planner.pob_exporter import generate_full_plan

    root = Path(__file__).resolve().parents[1]
    cat_path = root / "data" / "compiled" / "skill_catalog.json"
    ts_path = root / "data" / "compiled" / "trade_stats.json"
    if not cat_path.is_file() or not ts_path.is_file():
        import pytest
        pytest.skip("compiled data missing")

    catalog = json.loads(cat_path.read_text(encoding="utf-8"))
    compiled = load_compiled_data(root / "data" / "compiled")
    trade_stats = load_trade_stats(ts_path)
    plan = generate_full_plan(
        "Flameblast", ["Archmage", "Blink"], catalog, compiled,
        defense_pref="es_ci", playstyle="hit_crit",
        use_pob_engine=False, trade_stats=trade_stats,
    )
    by_slot = {s["slot"]: s for s in plan["gear_blueprint"]["slots"]}
    w1_stats = " ".join(by_slot["Weapon 1"]["priority_stats"]).lower()
    body_stats = " ".join(by_slot["Body Armour"]["priority_stats"]).lower()
    assert "physical" not in w1_stats
    assert "spell" in w1_stats
    assert "life" not in body_stats
    assert "energy shield" in body_stats
    assert "?q=" in by_slot["Weapon 1"]["trade_url"]
    assert by_slot["Weapon 1"]["matched_filter_count"] >= 2
    assert len(plan["secondary_links"]) == 2
