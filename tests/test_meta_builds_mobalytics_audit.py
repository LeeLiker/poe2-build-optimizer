"""Real PoB2 LuaJIT benchmark regression suite across 10 real 1.0 Mobalytics meta builds
derived from C:\\Users\\karad\\Desktop\\example_builds.txt.
"""

from __future__ import annotations

import re

from fastapi.testclient import TestClient
import pytest

from backend.api import create_app
from backend.pob_parser import decode_pob_code

MOBALYTICS_BUILDS: list[tuple[str, list[str], str, str]] = [
    ("Spark", ["Comet"], "Sorceress", "Stormweaver"),
    ("Exsanguinate", ["Bone Cage"], "Witch", "Blood Mage"),
    ("Essence Drain", ["Contagion", "Dark Effigy"], "Witch", "Infernalist"),
    ("Cyclone", [], "Warrior", "Smith of Kitava"),
    ("Sunder", [], "Warrior", "Titan"),
    ("Acidic Concoction", [], "Ranger", "Pathfinder"),
    ("Ice Shot", [], "Ranger", "Deadeye"),
    ("Incinerate", ["Oil Grenade"], "Sorceress", "Chronomancer"),
    ("Tempest Bell", [], "Monk", "Martial Artist"),
    ("Eclipse", [], "Monk", "Acolyte of Chayula"),
]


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
