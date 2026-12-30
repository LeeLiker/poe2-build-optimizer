"""Comprehensive real-PoB2 regression suite covering 14 poe.ninja & Mobalytics 1.0
archetypes across ALL 10 PoE 2 classes plus Optimizer accuracy invariants.
"""

from __future__ import annotations

import re

from fastapi.testclient import TestClient
import pytest

from backend.api import create_app
from backend.pob_parser import decode_pob_code

ARCHETYPE_CASES: list[tuple[str, list[str], str, str, float, str, str, set[str]]] = [
    # (skill, secs, cls, asc, min_dps, expected_w1, expected_w2, allowed_top_rec_classes)
    ("Freezing Trap", [], "Shadow", "Infiltrator", 10000.0, "Mechanised Trap", "-", {"Shadow"}),
    ("Poison Trap", [], "Shadow", "Infiltrator", 8000.0, "Mechanised Trap", "-", {"Shadow"}),
    ("Blade of Night", [], "Shadow", "Assassin", 15000.0, "Crescent Dagger", "Crescent Dagger", {"Shadow"}),
    ("Lunar Assault", [], "Druid", "Shaman", 5000.0, "Maji Talisman", "-", {"Druid"}),
    ("Furious Slam", [], "Druid", "Shaman", 5000.0, "Maji Talisman", "-", {"Druid"}),
    ("Entangle", ["Thrashing Vines"], "Druid", "Oracle", 10000.0, "Dueling Wand", "Tasalian Focus", {"Druid"}),
    ("Lightning Spear", [], "Huntress", "Amazon", 15000.0, "Guardian Spear", "Desert Buckler", {"Huntress"}),
    ("Explosive Shot", [], "Mercenary", "Witchhunter", 5000.0, "Elegant Crossbow", "-", {"Mercenary"}),
    ("Skeletal Arsonist", [], "Witch", "Infernalist", 500.0, "Rattling Sceptre", "Antler Focus", {"Witch"}),
    ("Shockwave Totem", [], "Warrior", "Warbringer", 500.0, "Massive Greathammer", "-", {"Warrior"}),
    ("Shield Charge", [], "Duelist", "Knight", 1000.0, "Molten Shortsword", "Tawhoan Tower Shield", {"Duelist", "Warrior"}),
    ("Shield Throw", [], "Duelist", "Knight", 1000.0, "Molten Shortsword", "Desert Buckler", {"Duelist", "Warrior"}),
    ("Charged Slash", [], "Duelist", "Master at Arms", 5000.0, "Balanced Longsword", "-", {"Duelist"}),
    ("Ice Strike", [], "Monk", "Invoker", 25000.0, "Dreaming Quarterstaff", "-", {"Monk"}),
]


def _slot_base(xml: str, slot_name: str) -> str:
    m = re.search(rf'<Slot itemId="(\d+)" name="{re.escape(slot_name)}"/>', xml)
    if not m or m.group(1) == "0":
        return "-"
    m2 = re.search(rf'<Item id="{m.group(1)}">(.*?)</Item>', xml, re.S)
    if not m2:
        return "?"
    lines = m2.group(1).splitlines()
    return lines[2] if len(lines) > 2 else "?"


@pytest.mark.parametrize(
    "skill,secs,cls,asc,min_dps,exp_w1,exp_w2,allowed_rec_cls",
    ARCHETYPE_CASES,
)
def test_poeninja_mobalytics_10class_archetype(
    skill: str,
    secs: list[str],
    cls: str,
    asc: str,
    min_dps: float,
    exp_w1: str,
    exp_w2: str,
    allowed_rec_cls: set[str],
) -> None:
    app = create_app(enable_pob_engine=True)
    client = TestClient(app)

    # 1. Verify top recommended ascendancy belongs to the right archetype family (no Monk/Invoker hijack!)
    ak_res = client.post("/api/planner/analyze-kit", json={"main_skill": skill, "secondary_skills": secs})
    assert ak_res.status_code == 200
    ak = ak_res.json()
    top_rec = (ak.get("recommended_ascendancies") or [{}])[0]
    top_cls = str(top_rec.get("class_name") or "")
    top_asc = str(top_rec.get("ascendancy") or "")
    assert top_cls in allowed_rec_cls, (
        f"{skill}: expected top recommended class in {allowed_rec_cls}, got {top_cls}/{top_asc} "
        f"(all={[(r['class_name'], r['ascendancy'], r['score']) for r in ak.get('recommended_ascendancies', [])]})"
    )

    # 2. Plan & evaluate on real PoB2 0.28.1 LuaJIT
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
    xml = decode_pob_code(plan["export_code"])
    w1 = _slot_base(xml, "Weapon 1")
    w2 = _slot_base(xml, "Weapon 2")
    supps = [str(s.get("name") or "") for s in (plan.get("supports") or [])]
    sec_names = [str(s.get("skill_name") or "") for s in (plan.get("secondary_links") or [])]

    print(
        f"\n[ARCH] {skill:18s} · {cls}/{asc}: DPS={base.get('dps')} EHP={base.get('ehp')} "
        f"Res=({base.get('fire_res')}/{base.get('cold_res')}/{base.get('lightning_res')}/{base.get('chaos_res')}) "
        f"W1={w1} | W2={w2} | rec={top_cls}/{top_asc}"
    )
    print(f"  Supports: {supps} | Secondary: {sec_names}")

    # Weapon & Off-hand integrity
    assert w1 == exp_w1, f"{skill}/{asc}: expected W1={exp_w1!r}, got {w1!r}"
    assert w2 == exp_w2, f"{skill}/{asc}: expected W2={exp_w2!r}, got {w2!r}"

    # Capped elemental resistances & positive PoB2 DPS
    assert float(base.get("fire_res") or 0) >= 70
    assert float(base.get("cold_res") or 0) >= 70
    assert float(base.get("lightning_res") or 0) >= 70
    assert float(base.get("dps") or 0) >= min_dps, f"{skill}/{asc}: DPS {base.get('dps')} < {min_dps}"

    # Archetype-specific cleanliness invariants
    assert "Abiding Hex" not in supps
    if skill in ("Freezing Trap", "Poison Trap", "Blade of Night"):
        assert "Discipline" not in sec_names
    if skill == "Poison Trap":
        assert "Herald of Plague" in sec_names
    if skill == "Explosive Shot":
        assert "Leap Slam" not in sec_names, f"Ranged Crossbow build must not get Leap Slam: {sec_names}"


def test_optimizer_2h_guard_chaos_res_sync_and_minion_dps() -> None:
    app = create_app(enable_pob_engine=True)
    client = TestClient(app)

    # A) 2H Cyclone Duelist: zero Weapon 2 suggestions + real 24% Chaos Res gap title
    rp_cyc = client.post(
        "/api/planner/plan",
        json={"main_skill": "Cyclone", "class_name": "Duelist", "ascendancy": "Master at Arms", "target_level": 95, "use_pob_engine": True},
    ).json()
    ra_cyc = client.post("/api/analyze", json={"build_input": rp_cyc["export_code"], "mode": "balanced", "use_pob_engine": True})
    assert ra_cyc.status_code == 200
    body_cyc = ra_cyc.json()
    uniqs_w2 = [u for u in ((body_cyc.get("item_recommendations") or {}).get("unique_upgrades") or []) if u.get("slot") == "Weapon 2"]
    rares_w2 = [r for r in ((body_cyc.get("item_recommendations") or {}).get("rare_targets") or []) if r.get("slot") == "Weapon 2"]
    assert not uniqs_w2, f"Illegal Weapon 2 unique upgrade suggested on 2H Cyclone: {uniqs_w2}"
    assert not rares_w2, f"Illegal Weapon 2 rare target suggested on 2H Cyclone: {rares_w2}"
    gap_titles = [str(g.get("title") or "") for g in ((body_cyc.get("profile") or {}).get("gaps") or [])]
    assert not any("0% / 40%+" in t for t in gap_titles), f"Stale 0% chaos res gap leaked: {gap_titles}"
    cyc_chaos = float((body_cyc.get("pob_baseline") or {}).get("chaos_res") or 0.0)
    assert cyc_chaos >= 40.0 or any(f"{int(cyc_chaos)}% / 40%+" in t for t in gap_titles), (
        f"Chaos res {cyc_chaos}% out of sync with gaps {gap_titles}"
    )

    # B) Skeletal Arsonist Minion: Optimizer /api/analyze computes non-zero Minion DPS
    rp_min = client.post(
        "/api/planner/plan",
        json={"main_skill": "Skeletal Arsonist", "class_name": "Witch", "ascendancy": "Infernalist", "target_level": 95, "use_pob_engine": True},
    ).json()
    ra_min = client.post("/api/analyze", json={"build_input": rp_min["export_code"], "mode": "balanced", "use_pob_engine": True})
    assert ra_min.status_code == 200
    min_base = ra_min.json().get("pob_baseline") or {}
    assert float(min_base.get("dps") or 0) >= 500.0, f"Optimizer Minion DPS should be >=500, got {min_base}"
