"""Real PoB2 LuaJIT benchmark regression suite across real 1.0 Mobalytics meta builds
derived from C:\\Users\\karad\\Desktop\\example_builds.txt, including native Duelist & Shadow
classes on PoB2 0.28.1.
"""

from __future__ import annotations

import json
from pathlib import Path
import re

from fastapi.testclient import TestClient
import pytest

from backend.api import create_app
from backend.planner.pob_exporter import _resolve_class_ids
from backend.pob_parser import decode_pob_code

MOBALYTICS_BUILDS: list[tuple[str, list[str], str, str]] = [
    ("Spark", ["Comet"], "Sorceress", "Stormweaver"),
    ("Exsanguinate", ["Bone Cage"], "Witch", "Blood Mage"),
    ("Essence Drain", ["Contagion", "Dark Effigy"], "Witch", "Infernalist"),
    ("Cyclone", [], "Duelist", "Master at Arms"),
    ("Eviscerate", [], "Duelist", "Master at Arms"),
    ("Cyclone", [], "Warrior", "Smith of Kitava"),
    ("Sunder", [], "Warrior", "Titan"),
    ("Acidic Concoction", [], "Ranger", "Pathfinder"),
    ("Ice Shot", [], "Ranger", "Deadeye"),
    ("Gas Arrow", [], "Shadow", "Assassin"),
    ("Eclipse", [], "Shadow", "Assassin"),
    ("Incinerate", ["Oil Grenade"], "Sorceress", "Chronomancer"),
    ("Tempest Bell", [], "Monk", "Martial Artist"),
    ("Eclipse", [], "Monk", "Acolyte of Chayula"),
]


def test_compiled_pob2_028_has_duelist_and_shadow_and_webp_sprites() -> None:
    compiled_dir = Path("data/compiled")
    tree = json.loads((compiled_dir / "tree_1_0.json").read_text(encoding="utf-8"))
    classes = tree.get("classes") or []
    cls_names = [c.get("name") for c in classes]
    assert len(classes) == 10, f"Expected 10 classes in tree_1_0.json, got {len(classes)}: {cls_names}"
    assert "Duelist" in cls_names
    assert "Shadow" in cls_names
    total_ascs = sum(len(c.get("ascendancies") or []) for c in classes)
    assert total_ascs == 27, f"Expected 27 ascendancies (incl. Duelist, Shadow, Abyssal Lich), got {total_ascs}"
    assert len(tree.get("nodes") or {}) >= 5450

    # Verify _resolve_class_ids outputs exact PoB2 integerId & internalId
    _, d_int, d_aid, d_aint = _resolve_class_ids("Duelist", "Master at Arms", tree)
    assert d_int == "3" and d_aid == 1 and d_aint == "Duelist1"
    _, s_int, s_aid, s_aint = _resolve_class_ids("Shadow", "Assassin", tree)
    assert s_int == "4" and s_aid == 1 and s_aint == "Shadow1"
    _, r_int, r_aid, r_aint = _resolve_class_ids("Ranger", "Pathfinder", tree)
    assert r_int == "2" and r_aid == 2 and r_aint == "Ranger3"

    # Verify tree_visuals_1_0.json keeps .webp sprite coords including Duelist & Shadow
    vis = json.loads((compiled_dir / "tree_visuals_1_0.json").read_text(encoding="utf-8"))
    vis_classes = [c.get("name") for c in (vis.get("classes") or [])]
    assert len(vis_classes) == 10
    assert "Duelist" in vis_classes and "Shadow" in vis_classes
    sc = vis.get("sprite_coords") or {}
    assert "background-duelist.webp" in sc
    assert "background-shadow.webp" in sc
    assert "skills.webp" in sc
    skills_keys = set(sc["skills.webp"].keys())
    icons_total = sum(1 for n in vis.get("nodes", []) if n.get("icon"))
    icons_matched = sum(1 for n in vis.get("nodes", []) if n.get("icon") in skills_keys)
    assert icons_total > 0 and (icons_matched / icons_total) >= 0.90, (
        f"Low skills.webp icon match rate: {icons_matched}/{icons_total}"
    )


@pytest.mark.parametrize("skill,secs,cls,asc", MOBALYTICS_BUILDS)
def test_mobalytics_1_0_meta_build_integrity(skill: str, secs: list[str], cls: str, asc: str) -> None:
    client = TestClient(create_app(enable_pob_engine=True))
    rp = client.post(
        "/api/planner/plan",
        json={
            "main_skill": skill,
            "secondary_skills": secs,
            "class_name": cls,
            "ascendancy": asc,
            "target_level": 95,
            "use_pob_engine": True,
        },
    )
    assert rp.status_code == 200, f"{skill}/{asc} failed: {rp.text[:300]}"
    plan = rp.json()
    base = plan.get("pob_baseline") or {}
    supps = [str(s.get("name") or "") for s in (plan.get("supports") or [])]
    sec_names = [str(s.get("skill_name") or "") for s in (plan.get("secondary_links") or [])]
    xml = decode_pob_code(plan["export_code"])
    m_slot = re.search(r'<Slot itemId="(\d+)" name="Weapon 1"/>', xml)
    w1_id = m_slot.group(1) if m_slot else "0"
    if w1_id == "0":
        w1_base = "UNARMED"
    else:
        m_w1 = re.search(rf'<Item id="{w1_id}">(.*?)</Item>', xml, re.S)
        w1_base = m_w1.group(1).splitlines()[2] if (m_w1 and len(m_w1.group(1).splitlines()) > 2) else "UNARMED"

    print(
        f"\n[META] {skill} · {cls}/{asc}: DPS={base.get('dps')} EHP={base.get('ehp')} "
        f"ES={base.get('es')} Life={base.get('life')} W1={w1_base} "
        f"Res=({base.get('fire_res')}/{base.get('cold_res')}/{base.get('lightning_res')}/{base.get('chaos_res')})"
    )
    print(f"  Supports: {supps} | Secondary: {sec_names}")

    # 1. Zero alphabetical 0% garbage supports
    assert "Abiding Hex" not in supps, f"{skill}/{asc} returned alphabetical garbage support Abiding Hex!"
    assert "Abundant Remnants I" not in supps

    # 2. Capped/near-capped resists & healthy EHP
    assert float(base.get("fire_res") or 0) >= 65
    assert float(base.get("cold_res") or 0) >= 65
    assert float(base.get("lightning_res") or 0) >= 65
    assert float(base.get("ehp") or 0) >= 4500

    # 3. Specific meta-build correctness invariants
    if skill == "Cyclone":
        assert "sword" in w1_base.lower() or "blade" in w1_base.lower(), f"Cyclone must equip a sword, got {w1_base!r}"
        assert float(base.get("dps") or 0) >= 4000, f"Cyclone DPS too low: {base.get('dps')}"
        assert "Discipline" not in sec_names
        if cls == "Duelist":
            assert 'classInternalId="3"' in xml
            assert 'ascendancyInternalId="Duelist1"' in xml
            assert float(base.get("dps") or 0) >= 8000, f"Duelist Cyclone DPS too low: {base.get('dps')}"
            assert len(plan["route"].get("ascendancy_nodes") or []) >= 2
    if skill == "Eviscerate" and cls == "Duelist":
        assert 'classInternalId="3"' in xml
        assert 'ascendancyInternalId="Duelist1"' in xml
        assert float(base.get("dps") or 0) > 0, f"Eviscerate DPS should be > 0, got {base.get('dps')}"
    if skill == "Gas Arrow" and cls == "Shadow":
        assert 'classInternalId="4"' in xml
        assert 'ascendancyInternalId="Shadow1"' in xml
        assert "bow" in w1_base.lower(), f"Gas Arrow must equip a bow, got {w1_base!r}"
        assert float(base.get("dps") or 0) > 0, f"Gas Arrow DPS should be > 0, got {base.get('dps')}"
        assert "Discipline" not in sec_names
        assert len(plan["route"].get("ascendancy_nodes") or []) >= 2
    if skill == "Eclipse" and cls == "Shadow":
        assert 'classInternalId="4"' in xml
        assert 'ascendancyInternalId="Shadow1"' in xml
        assert len(plan["route"].get("ascendancy_nodes") or []) >= 2
    if skill == "Sunder":
        assert "Discipline" not in sec_names
    if skill == "Acidic Concoction":
        assert w1_base == "UNARMED", f"Acidic Concoction should be unarmed, got {w1_base!r}"
        assert not any("Brutality" in s for s in supps), f"Brutality destroys Poison on Acidic Concoction: {supps}"
        assert "Discipline" not in sec_names
    if skill == "Ice Shot":
        assert "Discipline" not in sec_names
    if skill == "Exsanguinate" and asc == "Blood Mage":
        assert float(base.get("life") or 0) >= 2000, f"Blood Mage should scale Life, got {base.get('life')}"

    # 4. No mismatched Quarterstaff Speed nodes on non-Quarterstaff builds
    if skill != "Tempest Bell":
        ms_names = {str(m.get("name") or "") for m in (plan["route"].get("milestones") or [])}
        assert "Quarterstaff Speed" not in ms_names, f"Off-weapon Quarterstaff Speed leaked into {skill}!"

    # 5. Round-trip into Optimizer (/api/analyze)
    ra = client.post("/api/analyze", json={"build_input": plan["export_code"], "mode": "balanced", "use_pob_engine": True})
    assert ra.status_code == 200
    assert ra.json().get("pob_baseline") is not None
