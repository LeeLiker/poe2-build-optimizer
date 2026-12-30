"""Real PoB2 LuaJIT integrity tests for Skill Planner & PoB2 XML Export.

Guards against:
  - Solo-only / conflicting support gems (e.g. Uhtred's Exodus 0% DPS inside a 6-link)
  - Lineage boss-unique gems & ES life-sacrifice traps (Extraction) in default 6-link
  - Empty gear slots causing negative resistances & broken helmet/focus notables
  - Missing secondary skill groups in exported PoB2 XML
  - Garbage / off-archetype dead notables & starved Str/Dex attribute overrides
"""

from __future__ import annotations

import re
from typing import Any

from fastapi.testclient import TestClient
import pytest

from backend.api import create_app
from backend.pob_data.skill_catalog import load_skill_catalog
from backend.pob_engine import PoB2Engine
from backend.pob_parser import decode_pob_code, parse_build

ARCHETYPES: list[tuple[str, str, str]] = [
    ("Ice Nova", "Sorceress", "Chronomancer"),
    ("Ice Nova", "Sorceress", "Stormweaver"),
    ("Lightning Arrow", "Ranger", "Deadeye"),
    ("Rolling Slam", "Warrior", "Titan"),
]


@pytest.mark.parametrize("skill_name,cls_name,asc_name", ARCHETYPES)
def test_planner_real_pob_6link_gear_secondary_and_optimizer_integrity(
    skill_name: str,
    cls_name: str,
    asc_name: str,
) -> None:
    app = create_app(enable_pob_engine=True)
    client = TestClient(app)
    eng = PoB2Engine()
    assert eng.available, "Real PoB2 LuaJIT engine required"

    cat = load_skill_catalog("data/compiled/skill_catalog.json")
    sup_meta = {s["name"].strip().lower(): s for s in (cat.get("supports") or [])}

    rp = client.post(
        "/api/planner/plan",
        json={
            "main_skill": skill_name,
            "secondary_skills": [],
            "class_name": cls_name,
            "ascendancy": asc_name,
            "target_level": 95,
            "use_pob_engine": True,
        },
    )
    assert rp.status_code == 200, f"{skill_name}/{asc_name} plan failed: {rp.text[:400]}"
    plan = rp.json()

    export_code = str(plan.get("export_code") or "")
    assert export_code
    xml = decode_pob_code(export_code)
    parsed = parse_build(xml)
    ev = eng.evaluate(xml, {})
    assert ev and ev.get("ok"), f"PoB2 eval failed for {skill_name}/{asc_name}"
    base: dict[str, Any] = ev["baseline"]

    # 1. Verify full gear export (8-10 real equipped items, capped/positive resistances)
    item_count = len(re.findall(r'<Item id="\d+">', xml))
    assert item_count >= 8, f"{skill_name}/{asc_name} only exported {item_count} items!"
    assert float(base["fire_res"]) >= 50.0, f"{skill_name}/{asc_name} fire_res={base['fire_res']}"
    assert float(base["cold_res"]) >= 50.0, f"{skill_name}/{asc_name} cold_res={base['cold_res']}"
    assert float(base["lightning_res"]) >= 50.0, f"{skill_name}/{asc_name} light_res={base['lightning_res']}"
    assert float(base["ehp"]) >= 4000.0, f"{skill_name}/{asc_name} ehp={base['ehp']}"
    assert float(base["dps"]) > 3000.0, f"{skill_name}/{asc_name} dps={base['dps']}"

    # 2. Verify <Spec classInternalId> is numeric and matches PoB2's true integerId
    expected_internal_ids = {
        "Witch": "1",
        "Ranger": "2",
        "Duelist": "3",
        "Shadow": "4",
        "Warrior": "6",
        "Sorceress": "7",
        "Huntress": "8",
        "Mercenary": "9",
        "Monk": "10",
        "Druid": "11",
    }
    m_spec = re.search(r'classId="(\d+)"\s+classInternalId="([^"]+)"', xml)
    assert m_spec and m_spec.group(2).isdigit(), f"Bad classInternalId in {skill_name}/{asc_name}: {m_spec}"
    assert m_spec.group(2) == expected_internal_ids[cls_name], (
        f"Expected classInternalId={expected_internal_ids[cls_name]} for {cls_name}, got {m_spec.group(2)}"
    )

    # 3. Verify 6-link supports: NO Uhtred's Exodus, NO Lineage, NO Extraction on ES casters,
    #    and EVERY support strictly contributes > 0.5% DPS when present inside the REAL 6-link!
    supports = plan.get("supports") or []
    assert len(supports) >= 4, f"Too few supports for {skill_name}/{asc_name}: {supports}"
    supp_names = [str(s.get("name") or "") for s in supports]
    print(f"\n[PLANNER] {skill_name} · {cls_name}/{asc_name}: DPS={base['dps']} EHP={base['ehp']} ES={base['es']} Life={base['life']} Res=({base['fire_res']}/{base['cold_res']}/{base['lightning_res']}/{base['chaos_res']}) Attrs=({base['str']}/{base['dex']}/{base['int']}) Items={item_count}")
    print(f"  Supports: {[(s['name'], s['dps_pct']) for s in supports]}")
    print(f"  Secondary: {[sl['skill_name'] for sl in (plan.get('secondary_links') or [])]}")

    full_dps = float(base["dps"])
    # Isolate first <Skill> group (main skill 6-link)
    m_main_skill = re.search(r'<Skill [^>]*>(.*?)</Skill>', xml, re.S)
    assert m_main_skill is not None
    main_block = m_main_skill.group(1)
    for sname in supp_names:
        low = sname.strip().lower()
        assert "uhtred's exodus" not in low, f"Solo-only Uhtred's Exodus leaked into {skill_name}/{asc_name}!"
        meta = sup_meta.get(low) or {}
        tags = {str(t).lower() for t in (meta.get("tags") or [])}
        assert "lineage" not in tags, f"Lineage boss gem {sname!r} leaked into default 6-link for {skill_name}/{asc_name}!"
        if cls_name == "Sorceress":
            assert low != "extraction", f"ES life-sacrifice trap Extraction leaked into {skill_name}/{asc_name}!"

        # Real PoB2 marginal 6-link test!
        new_block = re.sub(rf'<Gem [^>]*nameSpec="{re.escape(sname)}"[^>]*/>', "", main_block)
        xml_wo = xml[: m_main_skill.start(1)] + new_block + xml[m_main_skill.end(1) :]
        wo_dps = float(eng.evaluate(xml_wo, {})["baseline"]["dps"])
        marg_pct = ((full_dps - wo_dps) / wo_dps * 100.0) if wo_dps > 0 else 0.0
        print(f"    remove {sname:24s} -> dps={wo_dps:9.1f} (marginal {marg_pct:+.2f}%)")
        assert marg_pct > 0.5, f"Support {sname!r} contributes only {marg_pct:+.2f}% in REAL 6-link for {skill_name}/{asc_name}!"

    # 4. Verify secondary skills exported
    sec_links = plan.get("secondary_links") or []
    skill_groups = re.findall(r'<Skill [^>]*>', xml)
    assert len(sec_links) >= 2, f"Expected >=2 secondary links for {skill_name}/{asc_name}, got {sec_links}"
    assert len(skill_groups) >= 3, f"Expected >=3 <Skill> groups in XML, got {len(skill_groups)}"

    # 5. Verify balanced attributes & no known garbage dead notables on Ice Nova Chronomancer
    assert int(float(base["str"])) >= 30 and int(float(base["dex"])) >= 30, (
        f"Attributes starved for {skill_name}/{asc_name}: str={base['str']}, dex={base['dex']}, int={base['int']}"
    )
    if skill_name == "Ice Nova" and asc_name == "Chronomancer":
        milestones = plan["route"].get("milestones") or []
        ms_names = {str(m.get("name") or "") for m in milestones}
        for m in milestones:
            if not m.get("is_notable"):
                continue
            stats_l = " ".join(str(s).lower() for s in (m.get("stats") or []))
            if "armour" in stats_l and "energy shield" not in stats_l and "movement speed" not in stats_l:
                raise AssertionError(f"Armour-only notable {m.get('name')!r} leaked into ES Chronomancer: {stats_l}")
        assert "Affliction Enforcer" not in ms_names, "Fire/Flammability notable Affliction Enforcer leaked into Cold Ice Nova!"

    # 6. Verify Optimizer (/api/analyze) round-trip
    ra = client.post("/api/analyze", json={"build_input": export_code, "mode": "balanced", "use_pob_engine": True})
    assert ra.status_code == 200
    a_body = ra.json()
    assert a_body.get("pob_baseline") and float(a_body["pob_baseline"]["dps"]) > 3000.0
    assert len(a_body["build"]["equipped_items"]) >= 8


def _strip_anoint_from_xml(xml_text: str) -> str:
    """Remove {enchant}Allocates ... line from Amulet and decrement Implicits count."""
    def _fix_item(m: re.Match[str]) -> str:
        header, body = m.group(1), m.group(2)
        if "{enchant}Allocates " not in body:
            return m.group(0)
        lines = body.splitlines()
        new_lines = []
        removed = 0
        for ln in lines:
            if "{enchant}Allocates " in ln:
                removed += 1
                continue
            new_lines.append(ln)
        if removed:
            for i, ln in enumerate(new_lines):
                im = re.match(r"^Implicits:\s*(\d+)$", ln.strip())
                if im:
                    new_lines[i] = f"Implicits: {max(0, int(im.group(1)) - removed)}"
                    break
        return f"{header}" + "\n".join(new_lines) + "\n</Item>"

    return re.sub(r'(<Item id="\d+">)(.*?)</Item>', _fix_item, xml_text, flags=re.S)


def test_comet_chronomancer_anoint_pob_verified_not_weapon_mismatched() -> None:
    """Comet/Chronomancer must never get Power Shots or a suboptimal/weapon-mismatched anoint."""
    from backend.optimizer.recommender import recommend_upgrades
    from backend.planner.tree_router import _node_mismatched_weapon
    from backend.pob_data.compiler import load_compiled_data
    from backend.pob_engine import enrich_with_pob_deltas

    app = create_app(enable_pob_engine=True)
    client = TestClient(app)
    compiled = load_compiled_data("data/compiled")
    nodes_map = compiled["tree"]["nodes"]
    eng = PoB2Engine()
    assert eng.available, "Real PoB2 LuaJIT engine required"
    try:
        rp = client.post(
            "/api/planner/plan",
            json={
                "main_skill": "Comet",
                "secondary_skills": ["Ice Nova", "Frost Wall", "Blink", "Archmage", "Elemental Weakness"],
                "class_name": "Sorceress",
                "ascendancy": "Chronomancer",
                "target_level": 95,
                "defense_pref": "es_ci",
                "use_pob_engine": True,
            },
        )
        assert rp.status_code == 200, rp.text[:400]
        xml = decode_pob_code(str(rp.json()["export_code"]))
        m_an = re.search(r"\{enchant\}Allocates\s+([^\r\n<]+)", xml)
        assert m_an is not None, "Expected Amulet anoint in exported XML"
        anoint = m_an.group(1).strip()
        assert anoint and anoint.lower() != "power shots", f"Invalid anoint exported: {anoint!r}"

        an_node = next(
            (nd for nd in nodes_map.values() if str(nd.get("name") or "").strip().lower() == anoint.lower() and nd.get("recipe")),
            None,
        )
        assert an_node is not None, f"Anoint node {anoint!r} not found with recipe in tree"
        stats_l = " ".join(str(s) for s in (an_node.get("stats") or [])).lower()
        assert not _node_mismatched_weapon(anoint.lower(), stats_l, "spell", [], mechanics=set())

        xml_no_an = _strip_anoint_from_xml(xml)
        b_full = (eng.evaluate(xml, {}) or {}).get("baseline") or {}
        b_empty = (eng.evaluate(xml_no_an, {}) or {}).get("baseline") or {}
        dps_gain = ((float(b_full["dps"]) - float(b_empty["dps"])) / float(b_empty["dps"])) * 100.0
        ehp_gain = ((float(b_full["ehp"]) - float(b_empty["ehp"])) / float(b_empty["ehp"])) * 100.0
        assert dps_gain > 0.0 or ehp_gain > 0.0, f"Anoint {anoint!r} gave 0 gain ({dps_gain:.2f}% / {ehp_gain:.2f}%)"
        cur_comp = dps_gain + 0.8 * ehp_gain

        opt = recommend_upgrades(parse_build(xml), compiled, None, mode="balanced", max_budget_div=None, max_hops=3)
        enrich_with_pob_deltas(xml, opt, compiled, "balanced", eng)
        cands = [
            {"key": str(i), "node_id": int(a["node_id"]), "name": str(a.get("name") or "")}
            for i, a in enumerate(
                [x for x in (opt.get("anoint_recommendations") or []) if x.get("pob_verified") and str(x.get("name") or "").lower() != anoint.lower()][:10]
            )
            if a.get("node_id") is not None
        ]
        if cands:
            ev_alt = eng.evaluate(xml_no_an, {"anoints": [{"key": c["key"], "node_id": c["node_id"]} for c in cands]}) or {}
            an_res = (ev_alt.get("results") or {}).get("anoints") or {}
            for c in cands:
                r = an_res.get(c["key"]) or {}
                alt_comp = float(r.get("dps_pct") or 0.0) + 0.8 * float(r.get("ehp_pct") or 0.0)
                assert alt_comp - cur_comp <= 2.5, (
                    f"Alt anoint {c['name']!r} ({alt_comp:.2f}%) beats {anoint!r} ({cur_comp:.2f}%) by > 2.5%"
                )
    finally:
        eng.close()


@pytest.mark.parametrize(
    "main_skill,sec_skills,cls_name,asc_name,level,def_pref",
    [
        ("Comet", ["Ice Nova", "Frost Wall", "Blink", "Archmage", "Elemental Weakness"], "Sorceress", "Chronomancer", 95, "es_ci"),
        ("Lightning Arrow", ["Lightning Rod", "Herald of Thunder", "Barrage", "Wind Dancer"], "Ranger", "Deadeye", 93, "life_evasion"),
    ],
)
def test_planner_exports_zero_empty_rune_sockets(
    main_skill: str,
    sec_skills: list[str],
    cls_name: str,
    asc_name: str,
    level: int,
    def_pref: str,
) -> None:
    """Every socketable equipped gear slot exported by Skill Planner must have its runes filled."""
    app = create_app(enable_pob_engine=True)
    client = TestClient(app)
    rp = client.post(
        "/api/planner/plan",
        json={
            "main_skill": main_skill,
            "secondary_skills": sec_skills,
            "class_name": cls_name,
            "ascendancy": asc_name,
            "target_level": level,
            "defense_pref": def_pref,
            "use_pob_engine": True,
        },
    )
    assert rp.status_code == 200, rp.text[:400]
    xml = decode_pob_code(str(rp.json()["export_code"]))
    item_raw = {m.group(1): m.group(2) for m in re.finditer(r'<Item id="(\d+)">(.*?)</Item>', xml, re.S)}
    slot_map = {m.group(2): m.group(1) for m in re.finditer(r'<Slot itemId="(\d+)" name="([^"]+)"\s*/>', xml)}
    for slot in ("Weapon 1", "Weapon 2", "Helmet", "Body Armour", "Gloves", "Boots"):
        iid = slot_map.get(slot, "0")
        if not iid or iid == "0" or iid not in item_raw:
            continue
        raw = item_raw[iid].replace("&quot;", '"')
        sock_m = re.search(r"^Sockets:\s*(.+)$", raw, re.M)
        n_sock = len(re.findall(r"\bS\b", sock_m.group(1))) if sock_m else 0
        n_filled = len(re.findall(r"^Rune:\s*\S", raw, re.M))
        assert n_filled >= n_sock, f"{main_skill}/{asc_name} {slot} has empty rune sockets ({n_filled}/{n_sock})"


def test_planner_post_optimizer_tree_tightness() -> None:
    """Post-planner Optimizer pass on Comet/Chronomancer leaves no big swap >1.5% and <=1 dead notable."""
    from backend.optimizer.recommender import recommend_upgrades
    from backend.pob_data.compiler import load_compiled_data
    from backend.pob_engine import enrich_with_pob_deltas

    app = create_app(enable_pob_engine=True)
    client = TestClient(app)
    compiled = load_compiled_data("data/compiled")
    nodes_map = compiled["tree"]["nodes"]
    eng = PoB2Engine()
    assert eng.available, "Real PoB2 LuaJIT engine required"
    try:
        rp = client.post(
            "/api/planner/plan",
            json={
                "main_skill": "Comet",
                "secondary_skills": ["Ice Nova", "Frost Wall", "Blink", "Archmage", "Elemental Weakness"],
                "class_name": "Sorceress",
                "ascendancy": "Chronomancer",
                "target_level": 95,
                "defense_pref": "es_ci",
                "use_pob_engine": True,
            },
        )
        assert rp.status_code == 200, rp.text[:400]
        xml = decode_pob_code(str(rp.json()["export_code"]))
        opt = recommend_upgrades(parse_build(xml), compiled, None, mode="balanced", max_budget_div=None, max_hops=3)
        enrich_with_pob_deltas(xml, opt, compiled, "balanced", eng)

        for sw in (opt.get("passive_swaps") or []):
            dps_pct = float(sw.get("dps_pct") or 0.0)
            ehp_pct = float(sw.get("ehp_pct") or 0.0)
            comp = dps_pct + 0.8 * ehp_pct
            assert not (comp > 1.5 and ehp_pct >= -0.5), f"Missed swap >1.5%: {sw}"

        dead_notables = []
        for rem in (opt.get("passive_removals") or []):
            if not rem.get("pob_verified"):
                continue
            rid = int(rem.get("node_id") or rem.get("id") or 0)
            rnd = nodes_map.get(str(rid)) or {}
            if rnd.get("is_notable") and not rnd.get("ascendancy"):
                if abs(float(rem.get("dps_pct") or 0.0)) < 0.05 and abs(float(rem.get("ehp_pct") or 0.0)) < 0.05:
                    dead_notables.append(rnd.get("name"))
        assert len(dead_notables) <= 1, f"Too many dead notables left: {dead_notables}"
    finally:
        eng.close()
