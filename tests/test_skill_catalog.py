"""Tests for backend.pob_data.skill_catalog."""
from __future__ import annotations

from pathlib import Path

import pytest

from backend.pob_data.skill_catalog import (
    POE2DB_IMAGE_BASE,
    compile_skill_catalog,
    load_skill_catalog,
    search_skills,
)

REAL_POB_DIR = Path(r"C:\Users\karad\Desktop\PoB2")

GEMS_LUA = """return {
\t["Metadata/Items/Gems/SkillGemFlameblast"] = {
\t\tname = "Flameblast",
\t\tbaseTypeName = "Flameblast",
\t\tgameId = "Metadata/Items/Gems/SkillGemFlameblast",
\t\tvariantId = "Flameblast",
\t\tgrantedEffectId = "FlameblastPlayer",
\t\tgemType = "Spell",
\t\ttagString = "Fire, Spell",
\t\tweaponRequirements = "One Hand Mace, Focus",
\t\treqStr = 0,
\t\treqDex = 0,
\t\treqInt = 30,
\t\tTier = 1,
\t\tnaturalMaxLevel = 20,
\t\ttags = {
\t\t\tspell = true,
\t\t\tfire = true,
\t\t\tchannelling = true,
\t\t},
\t},
\t["Metadata/Items/Gems/SkillGemBlasphemy"] = {
\t\tname = "Blasphemy",
\t\tbaseTypeName = "Blasphemy",
\t\tgameId = "Metadata/Items/Gems/SkillGemBlasphemy",
\t\tvariantId = "Blasphemy",
\t\tgrantedEffectId = "BlasphemyPlayer",
\t\tgemType = "Support",
\t\ttagString = "Curse",
\t\treqStr = 0,
\t\treqDex = 0,
\t\treqInt = 0,
\t\tTier = 1,
\t\tnaturalMaxLevel = 20,
\t\ttags = {
\t\t\tsupport = true,
\t\t\tcurse = true,
\t\t},
\t},
}
"""

SKILLS_LUA = """\t\t\treturn function(skills, mod, flag, skill)
skills["FlameblastPlayer"] = {
\tname = "Flameblast",
\ticon = "/Art/2DArt/SkillIcons/Flameblast.dds",
\tcolor = 200,
\tdescription = "Blasts surrounding enemies with fire.",
\trequireSkillTypes = { [SkillType.Spell] = true, },
\tgemFamily = { "Fire", "Spell" },
\tlevels = {
\t\t[1] = { levelRequirement = 1, spiritReservationFlat = 15, critChance = 1.05, },
\t},
}
skills["BlasphemyPlayer"] = {
\tname = "Blasphemy",
\ticon = "/Art/2DArt/SkillIcons/Blasphemy.dds",
\tcolor = 100,
\tdescription = "Curses nearby enemies.",
\tsupport = true,
\tlevels = {
\t\t[1] = { levelRequirement = 1, },
\t},
}
"""


@pytest.fixture()
def synthetic_pob(tmp_path: Path) -> Path:
    (tmp_path / "Data" / "Skills").mkdir(parents=True)
    (tmp_path / "Data" / "Gems.lua").write_text(GEMS_LUA, encoding="utf-8")
    (tmp_path / "Data" / "Skills" / "act_test.lua").write_text(SKILLS_LUA, encoding="utf-8")
    return tmp_path


def test_synthetic_compile(synthetic_pob: Path, tmp_path: Path) -> None:
    out = tmp_path / "catalog.json"
    catalog = compile_skill_catalog(synthetic_pob, out)
    assert out.exists() and not (tmp_path / "catalog.json.tmp").exists()
    fb = catalog["by_name"]["flameblast"]
    assert fb["icon"] == POE2DB_IMAGE_BASE + "Art/2DArt/SkillIcons/Flameblast.webp"
    assert fb["weapon_requirements"] == ["One Hand Mace", "Focus"]
    assert fb["spirit_cost"] == 15
    assert fb["base_crit"] == 1.05
    assert fb["require_skill_types"] == ["Spell"]
    assert fb["is_spirit"] is True
    assert fb["is_support"] is False
    blas = catalog["by_name"]["blasphemy"]
    assert blas["is_support"] is True
    assert blas["is_spirit"] is False
    assert blas["spirit_cost"] == 60  # blasphemy fallback
    assert [e["name"] for e in catalog["skills"]] == ["Flameblast"]
    assert [e["name"] for e in catalog["supports"]] == ["Blasphemy"]


def test_synthetic_search(synthetic_pob: Path, tmp_path: Path) -> None:
    catalog = compile_skill_catalog(synthetic_pob, tmp_path / "c.json")
    assert search_skills(catalog, "flameblast")[0]["name"] == "Flameblast"
    assert search_skills(catalog, "flame")[0]["name"] == "Flameblast"
    assert search_skills(catalog, "fire")[0]["name"] == "Flameblast"
    assert all(e["name"] == "Blasphemy" for e in search_skills(catalog, category="support"))
    assert all(e["name"] == "Blasphemy" for e in search_skills(catalog, category="curse"))
    assert search_skills(catalog, category="spell")[0]["name"] == "Flameblast"
    assert search_skills(catalog, "zzz-no-match") == []
    assert len(search_skills(catalog, limit=0)) == 1  # limit clamped to >= 1


def test_load_skill_catalog_missing_dir(tmp_path: Path) -> None:
    catalog = load_skill_catalog(tmp_path / "none.json", tmp_path / "missing")
    assert catalog == {"skills": [], "supports": [], "by_name": {}}


@pytest.mark.skipif(not REAL_POB_DIR.exists(), reason="Real PoB2 data not available")
def test_real_pob2_catalog() -> None:
    catalog = load_skill_catalog(REAL_POB_DIR / "data_compiled_test.json", REAL_POB_DIR)
    assert len(catalog["skills"]) > 200
    assert len(catalog["supports"]) > 200
    fb = catalog["by_name"]["flameblast"]
    assert {"fire", "spell", "area", "channelling"} <= set(fb["tags"])
    assert fb["icon"].endswith(".webp")
    arch = catalog["by_name"]["archmage"]
    assert arch["is_spirit"] is True
    assert arch["spirit_cost"] == 100
    leap = catalog["by_name"]["leap slam"]
    assert "One Hand Mace" in leap["weapon_requirements"]