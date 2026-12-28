"""Multi-dimensional stress, fuzz, boundary & concurrency test suite for PoE 2 Command Center & Hub.

Tests all 49 API routes, live Client.txt rotation/large-file parsing, Craft Coach/Simulator/Recombinator
edge cases, Economy/Atlas math corners, OverlayBridge rapid cycling, static asset integrity, and
12-worker concurrent load — using isolated temp state so real user data/ files are never mutated.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import math
from pathlib import Path
import shutil
import statistics
import time
from typing import Any

from fastapi.testclient import TestClient
import pytest

from backend.api import create_app
from backend.live_session import LiveSessionManager, parse_client_log_lines
from overlay_webview import (
    COMPACT_H,
    COMPACT_W,
    FULL_H,
    FULL_W,
    MINI_H,
    MINI_W,
    OverlayBridge,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
REAL_CACHE = REPO_ROOT / "data" / "economy_cache.json"

SYNTHETIC_RARE_ITEMS: dict[str, str] = {
    "white_0mod": (
        "Item Class: Body Armours\nRarity: Normal\nVile Robe\n--------\nItem Level: 82\n"
    ),
    "magic_2mod": (
        "Item Class: Wands\nRarity: Magic\nDueling Wand\n--------\nItem Level: 80\n"
        "--------\n+72% increased Spell Damage\n+18% increased Cast Speed\n"
    ),
    "rare_3mod": (
        "Item Class: Gloves\nRarity: Rare\nDoom Grip\nSirenscale Gloves\n--------\nItem Level: 82\n"
        "--------\n+65 to maximum Energy Shield\n+34% to Fire Resistance\n+11 to Strength\n"
    ),
    "rare_4mod": (
        "Item Class: Body Armours\nRarity: Rare\nSoul Mantle\nVile Robe\n--------\nItem Level: 82\n"
        "--------\n+92 to maximum Energy Shield\n+42% increased Energy Shield\n"
        "+38% to Cold Resistance\n+15 to Light Radius\n"
    ),
    "rare_6mod_full": (
        "Item Class: Body Armours\nRarity: Rare\nHonour Shroud\nVile Robe\n--------\nItem Level: 82\n"
        "--------\n+96 to maximum Energy Shield\n+41% increased Energy Shield\n+48 to maximum Life\n"
        "+56 to Spirit\n+34% to Fire Resistance\n+34% to Cold Resistance\n"
    ),
    "rare_corrupted": (
        "Item Class: Body Armours\nRarity: Rare\nGrim Shell\nVile Robe\n--------\nItem Level: 82\n"
        "--------\n+88 to maximum Energy Shield\n+32% to Lightning Resistance\n--------\nCorrupted\n"
    ),
    "rare_fractured": (
        "Item Class: Wands\nRarity: Rare\nMind Spire\nDueling Wand\n--------\nItem Level: 82\n"
        "--------\n+4 to Level of all Spell Skills (fractured)\n+15 to Light Radius\n"
        "+22% increased Cast Speed\n+18% to Fire Resistance\n"
    ),
    "unique_item": (
        "Item Class: Belts\nRarity: Unique\nMageblood\nHeavy Belt\n--------\nItem Level: 84\n"
        "--------\n+25 to Strength\n"
    ),
    "low_ilvl_10": (
        "Item Class: Wands\nRarity: Magic\nApprentice Wand\n--------\nItem Level: 10\n"
        "--------\n+12% increased Spell Damage\n"
    ),
    "garbage_text": "!!!@@@ ### $$$ not an item\nrandom line 2\nSELECT * FROM users;--\n",
}


def _assert_no_nan_inf(obj: Any, path: str = "$") -> None:
    if isinstance(obj, float):
        assert math.isfinite(obj), f"Non-finite float {obj!r} at {path}"
    elif isinstance(obj, dict):
        for k, v in obj.items():
            _assert_no_nan_inf(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            _assert_no_nan_inf(v, f"{path}[{i}]")


def _make_isolated_app_client(tmp_path: Path) -> TestClient:
    cache_dst = tmp_path / "economy_cache.json"
    if REAL_CACHE.is_file():
        shutil.copy2(REAL_CACHE, cache_dst)
    else:
        cache_dst.write_text(
            json.dumps({
                "schema": "poe2_build_economy_v1",
                "league": "Conquerors of Wraeclast",
                "fetched_at": 1700000000,
                "rates": {"ex_per_div": 350.0, "chaos_per_div": 12.0, "ex_per_chaos": 29.0},
                "currency_prices": {
                    "Divine Orb": {"price_ex": 350.0, "price_div": 1.0, "category": "Currency"},
                    "Exalted Orb": {"price_ex": 1.0, "price_div": 1 / 350, "category": "Currency"},
                    "Chaos Orb": {"price_ex": 20.0, "price_div": 20 / 350, "category": "Currency"},
                    "Omen of Whittling": {"price_ex": 1800.0, "price_div": 1800 / 350, "category": "Ritual"},
                },
                "unique_prices": [
                    {
                        "name": "Mageblood",
                        "base_type": "Heavy Belt",
                        "category": "UniqueAccessories",
                        "price_ex": 35000.0,
                        "price_div": 100.0,
                        "listing_count": 30,
                        "change_pct": 2.1,
                    }
                ],
            }),
            encoding="utf-8",
        )
    app = create_app(economy_cache_path=cache_dst, enable_pob_engine=False)
    return TestClient(app)


# ---------------------------------------------------------------------------
# 1. Optimizer & Gear Fuzz / Boundary Stress
# ---------------------------------------------------------------------------

def test_stress_optimizer_and_gear_malformed_inputs(tmp_path: Path) -> None:
    client = _make_isolated_app_client(tmp_path)
    adversarial = [
        "",
        "   ",
        "not_a_url_or_code",
        "<PathOfBuilding><Broken",
        "A" * 200_000,
        "'; DROP TABLE builds;-- <script>alert(1)</script>",
    ]
    for bad in adversarial:
        for ep, payload in [
            ("/api/analyze", {"build_input": bad, "mode": "balanced", "use_pob_engine": False}),
            ("/api/gear/audit", {"build_input": bad, "mode": "balanced"}),
            ("/api/gear/synthesize", {"build_input": bad, "slot": "Body Armour", "mode": "balanced"}),
            ("/api/gear/compare", {"build_input": bad, "slot": "Ring 1", "item_text": SYNTHETIC_RARE_ITEMS["rare_3mod"]}),
            ("/api/gear/accessories", {"build_input": bad}),
            ("/api/build/diff", {"build_a_input": bad, "build_b_input": bad, "use_pob_engine": False}),
        ]:
            r = client.post(ep, json=payload)
            assert r.status_code in (400, 422, 503), f"{ep} returned {r.status_code} for {bad[:40]!r}: {r.text[:200]}"

    for slot in ("Weapon 1", "Body Armour", "Helmet", "Gloves", "Boots", "Belt", "Amulet", "Ring 1", "InvalidSlot999"):
        r = client.get(f"/api/gear/bases/{slot}")
        assert r.status_code in (200, 400, 404), f"bases/{slot} -> {r.status_code}"

    for q in ("Divine Orb", "Soul Mantle", "Örnek Türkçe ✨", "", "x" * 300):
        r = client.get("/api/poe2db/link", params={"name": q})
        assert r.status_code in (200, 400, 422), f"poe2db/link -> {r.status_code} for {q[:30]!r}"


# ---------------------------------------------------------------------------
# 2. Skill Planner Multi-Skill & Edge-Node Stress
# ---------------------------------------------------------------------------

def test_stress_skill_planner_matrix(tmp_path: Path) -> None:
    client = _make_isolated_app_client(tmp_path)
    for params in [
        {},
        {"q": "[.*+?^$()", "category": "active", "limit": 50},
        {"q": "🔥", "category": "unknown_cat", "limit": 20},
        {"q": "ice", "category": "spell", "limit": 100},
    ]:
        r = client.get("/api/planner/skills", params=params)
        assert r.status_code in (200, 422), f"planner/skills -> {r.status_code} for {params}"

    skills = ["Ice Nova", "Lightning Arrow", "Spark", "Rolling Slam", "Bonestorm", "Gas Arrow"]
    for sk in skills:
        rk = client.post(
            "/api/planner/analyze-kit",
            json={"main_skill": sk, "secondary_skills": [], "defense_pref": "auto", "playstyle": "auto"},
        )
        assert rk.status_code == 200, f"analyze-kit failed for {sk}: {rk.text[:200]}"
        rp = client.post(
            "/api/planner/plan",
            json={
                "main_skill": sk,
                "secondary_skills": [],
                "defense_pref": "auto",
                "playstyle": "auto",
                "pinned_nodes": [-1, 999999999],
                "excluded_nodes": [-1, 999999999],
                "target_level": 95,
                "use_pob_engine": False,
            },
        )
        assert rp.status_code == 200, f"plan failed for {sk}: {rp.text[:200]}"
        body = rp.json()
        stages = body["route"]["stages"]
        for st_key in ("lv25", "lv50", "lv75", "lv95"):
            assert st_key in stages, f"Missing stage {st_key} for {sk}"
        assert body.get("export_code"), f"Empty export_code for {sk}"
        _assert_no_nan_inf(body)


# ---------------------------------------------------------------------------
# 3. Economy Studio, Craft Scanner, Custom Crafts & Quick Price Check Stress
# ---------------------------------------------------------------------------

def test_stress_economy_studio_and_custom_crafts(tmp_path: Path) -> None:
    client = _make_isolated_app_client(tmp_path)
    assert client.get("/api/studio/overview").status_code == 200

    for sort_by in ("price_desc", "price_asc", "name", "volume_desc"):
        r = client.get("/api/studio/materials", params={"sort_by": sort_by, "limit": 300, "q": ""})
        assert r.status_code == 200
        _assert_no_nan_inf(r.json())

    for sort_by in ("price_desc", "price_asc", "listings_desc", "change_desc"):
        for min_div in (0, 99999):
            r = client.get("/api/studio/uniques", params={"sort_by": sort_by, "min_div": min_div, "limit": 300})
            assert r.status_code == 200
            _assert_no_nan_inf(r.json())

    for fee in (0.0, 0.02, 0.5):
        for spread in (0.0, 0.3):
            for batch in (1, 50, 500):
                for budget in (0.0, 0.01, 5000.0):
                    r = client.get(
                        "/api/studio/crafts",
                        params={
                            "fee_rate": fee,
                            "spread_rate": spread,
                            "batch_size": batch,
                            "budget_div": budget,
                            "sort_by": "div_hr_desc",
                        },
                    )
                    assert r.status_code == 200, f"crafts failed: {r.text[:200]}"
                    _assert_no_nan_inf(r.json())

    # Custom craft CRUD + Watchlist stress
    created_ids: list[str] = []
    for i in range(8):
        rc = client.post(
            "/api/studio/crafts/custom",
            json={
                "name": f"Stress Craft #{i}",
                "category": "Custom",
                "inputs": [{"name": "Exalted Orb", "qty": i + 1, "price_ex": 1.0}],
                "outcomes": [{"name": "Finished Item", "prob": 1.0, "value_ex": (i + 2) * 10.0}],
                "cycle_sec": 15.0,
            },
        )
        assert rc.status_code == 200, rc.text
        created_ids.append(rc.json()["recipe"]["id"])

    listed = client.get("/api/studio/crafts/custom").json().get("items", [])
    assert len(listed) >= 8
    assert listed[0]["inputs"][0]["price_ex"] == 1.0
    rw = client.post("/api/studio/crafts/watchlist", json={"route_id": created_ids[0], "min_roi_pct": 5.0, "watch": True})
    assert rw.status_code == 200
    rw2 = client.post("/api/studio/crafts/watchlist", json={"route_id": created_ids[0], "watch": False})
    assert rw2.status_code == 200

    for cid in created_ids:
        assert client.delete(f"/api/studio/crafts/custom/{cid}").status_code == 200
    assert client.delete("/api/studio/crafts/custom/does_not_exist_999").status_code in (200, 404)

    # Quick price check fuzz
    for text in (
        "Divine Orb",
        "orb",
        SYNTHETIC_RARE_ITEMS["unique_item"],
        SYNTHETIC_RARE_ITEMS["rare_4mod"],
        SYNTHETIC_RARE_ITEMS["magic_2mod"],
        SYNTHETIC_RARE_ITEMS["rare_corrupted"],
        "Z" * 50_000,
        "Türkçe karakter ✨",
    ):
        rq = client.post("/api/studio/quick-price-check", json={"text": text})
        assert rq.status_code == 200, f"quick-price-check failed -> {rq.status_code}: {rq.text[:200]}"
        _assert_no_nan_inf(rq.json())


# ---------------------------------------------------------------------------
# 4. Craft Coach, Simulator & Recombinator Edge-Item Matrix
# ---------------------------------------------------------------------------

def test_stress_craft_coach_simulator_and_recombinator(tmp_path: Path) -> None:
    client = _make_isolated_app_client(tmp_path)
    for goal in ("quick_upgrade", "endgame_bis", "profit_flip"):
        for item_key, item_text in SYNTHETIC_RARE_ITEMS.items():
            r = client.post(
                "/api/studio/item-craft-coach",
                json={"item_text": item_text, "craft_goal": goal, "archetype": "auto", "budget_tier": "mid"},
            )
            assert r.status_code == 200, f"coach failed ({goal}/{item_key}): {r.text[:200]}"
            body = r.json()
            assert "guided" in body and "next_move" in body["guided"]
            _assert_no_nan_inf(body)

    sim_actions = ("exalt", "sinistral_exalt", "dextral_exalt", "whittling", "fracture", "annul", "vaal")
    for item_key in ("rare_4mod", "rare_6mod_full", "rare_corrupted"):
        for act in sim_actions:
            rs = client.post(
                "/api/studio/item-craft-coach/simulate",
                json={"item_text": SYNTHETIC_RARE_ITEMS[item_key], "action": act, "trials": 20, "seed": 42},
            )
            assert rs.status_code in (200, 400), f"simulate {item_key}/{act} -> {rs.status_code}: {rs.text[:200]}"
            if rs.status_code == 200:
                _assert_no_nan_inf(rs.json())

    r_bad = client.post(
        "/api/studio/item-craft-coach/simulate",
        json={"item_text": SYNTHETIC_RARE_ITEMS["rare_4mod"], "action": "bogus_orb", "trials": 10},
    )
    assert r_bad.status_code == 400

    for left_k, right_k in [
        ("rare_4mod", "rare_6mod_full"),
        ("rare_3mod", "magic_2mod"),  # incompatible slots
        ("rare_corrupted", "rare_4mod"),
        ("garbage_text", "rare_4mod"),
    ]:
        rr = client.post(
            "/api/studio/item-craft-coach/recombine",
            json={"left_item_text": SYNTHETIC_RARE_ITEMS[left_k], "right_item_text": SYNTHETIC_RARE_ITEMS[right_k]},
        )
        assert rr.status_code == 200, f"recombine {left_k}+{right_k} -> {rr.status_code}: {rr.text[:200]}"
        _assert_no_nan_inf(rr.json())


# ---------------------------------------------------------------------------
# 5. Atlas Profit, Hybrid Builder & Farm Session Lifecycle Stress
# ---------------------------------------------------------------------------

def test_stress_atlas_profit_and_farm_session(tmp_path: Path) -> None:
    client = _make_isolated_app_client(tmp_path)
    for tier in ("alch_go", "mid", "juiced"):
        for mph in (4, 12, 30):
            for comp in (50, 100):
                r = client.get(
                    "/api/studio/atlas-profit",
                    params={"maps_per_hour": mph, "tablet_tier": tier, "completion_rate": comp, "budget_div": 5},
                )
                assert r.status_code == 200
                _assert_no_nan_inf(r.json())

    for towers in (1, 2, 3, 4):
        for mechs in (["breach"], ["breach", "delirium", "ritual", "expedition", "boss_irradiated"], ["unknown_mech"]):
            rh = client.post(
                "/api/studio/atlas-profit/hybrid",
                json={"mechanics": mechs, "tower_overlaps": towers, "maps_per_hour": 14, "completion_rate": 95},
            )
            assert rh.status_code in (200, 400, 422), rh.text[:200]
            if rh.status_code == 200:
                _assert_no_nan_inf(rh.json())

    # Rapid session cycle + idempotent stop
    assert client.post(
        "/api/studio/atlas-session/start",
        json={"strategy_id": "breach_delirium", "strategy_name": "Breach + Delirium", "expected_div_hr": 8.5},
    ).status_code == 200
    for i in range(15):
        assert client.post("/api/studio/atlas-session/drop", json={"name": "Exalted Orb", "qty": 3.0}).status_code == 200
    for _ in range(10):
        assert client.post("/api/studio/atlas-session/map", json={"count": 1}).status_code == 200
    gs = client.get("/api/studio/atlas-session")
    assert gs.status_code == 200
    _assert_no_nan_inf(gs.json())
    assert client.post("/api/studio/atlas-session/stop").status_code == 200
    assert client.post("/api/studio/atlas-session/stop").status_code == 200


# ---------------------------------------------------------------------------
# 6. Large Client.txt Stress, Rotation, Overlay Sync & 12-Worker Concurrency
# ---------------------------------------------------------------------------

def test_stress_large_client_log_rotation_and_overlay(tmp_path: Path) -> None:
    lines: list[str] = []
    # 5 own characters, 10 party members, rapid switches, unicode chat
    for idx in range(5):
        lv = 10 + idx * 15
        lines.append(f'2026/12/0{idx+1} 10:00:00 1 1 [INFO Client 1] : Hero{idx} (Sorceress) is now level {lv}')
        lines.append(f'2026/12/0{idx+1} 10:01:00 1 1 [DEBUG Client 1] Generating level {max(1, lv - 2)} area "G2_3" with seed {idx}')
    for p in range(10):
        lines.append(f'2026/12/10 10:00:00 2 1 [INFO Client 1] : PartyDude{p} has joined the area.')
        lines.append(f'2026/12/10 10:01:00 2 1 [INFO Client 1] : PartyDude{p} (Warrior) is now level 99')
        lines.append(f'2026/12/10 10:02:00 2 1 [INFO Client 1] : PartyDude{p} has left the area.')
    for i in range(5000):
        lines.append(f'2026/12/20 12:00:{i % 60:02d} 3 1 [INFO Client 1] #Chat{i}: Selam dünya ⚔ #{i}')
    lines.append('2026/12/28 22:00:00 4 1 [INFO Client 2] [SCENE] Set Source [(unknown)]')
    lines.append('2026/12/28 22:00:10 5 1 [DEBUG Client 2] Generating level 68 area "MapOasis" with seed 777')

    t0 = time.perf_counter()
    st = parse_client_log_lines(lines)
    elapsed = time.perf_counter() - t0
    print(f"\n[STRESS] 5,040-line Client.txt parsed in {elapsed*1000:.1f}ms -> active={st['active_character']}")
    assert elapsed < 1.5
    assert st["active_character"] == "Hero4"
    for p in range(10):
        assert f"PartyDude{p}" not in st["seen_characters"]

    # File truncation/rotation recovery test
    log_path = tmp_path / "Client.txt"
    log_path.write_text("\n".join(lines), encoding="utf-8")
    mgr = LiveSessionManager(session_path=tmp_path / "live_session.json")
    mgr.set_client_txt_path(str(log_path))
    assert mgr.get_status()["character_name"] == "Hero4"
    # Truncate & write brand-new character
    log_path.write_text(
        '2026/12/29 00:01:00 1 1 [INFO Client 9] : FreshStart (Monk) is now level 2\n',
        encoding="utf-8",
    )
    assert mgr.get_status()["character_name"] == "FreshStart"

    # Overlay sync + Loot Tray cap (12) stress
    client = _make_isolated_app_client(tmp_path)
    for i in range(20):
        item_txt = (
            f"Item Class: Rings\nRarity: Rare\nStress Ring {i}\nAmethyst Ring\n"
            f"--------\nItem Level: 82\n--------\n+{10+i} to maximum Energy Shield\n"
        )
        r = client.post("/api/overlay/sync-slot", json={"item_text": item_txt})
        assert r.status_code == 200
    inv = client.get("/api/overlay/inventory", params={"source": "live"}).json()
    assert len(inv["loot_tray"]) <= 12
    assert client.get("/api/overlay/inventory", params={"source": "build"}).status_code == 200
    assert client.delete("/api/overlay/override/NonexistentSlot").status_code == 200
    assert client.delete("/api/overlay/loot-tray/nonexistent_id").status_code == 200
    assert client.post("/api/overlay/clear-char-gear").status_code == 200
    assert client.post("/api/overlay/loot-tray/clear").status_code == 200


def test_stress_concurrency_12_workers_96_requests(tmp_path: Path) -> None:
    client = _make_isolated_app_client(tmp_path)
    jobs: list[tuple[str, str, dict[str, Any] | None]] = [
        ("GET", "/api/health", None),
        ("GET", "/api/live/status", None),
        ("GET", "/api/overlay/inventory?source=live", None),
        ("GET", "/api/studio/crafts?sort_by=profit_desc", None),
        ("GET", "/api/studio/atlas-profit?maps_per_hour=12", None),
        ("POST", "/api/studio/quick-price-check", {"text": "Divine Orb"}),
        ("POST", "/api/studio/item-craft-coach", {"item_text": SYNTHETIC_RARE_ITEMS["rare_4mod"], "craft_goal": "endgame_bis"}),
        ("GET", "/api/planner/skills?q=ice&limit=10", None),
    ] * 12  # 96 requests total

    latencies_ms: list[float] = []
    errors: list[str] = []

    def _run(job: tuple[str, str, dict[str, Any] | None]) -> None:
        method, url, body = job
        t0 = time.perf_counter()
        resp = client.get(url) if method == "GET" else client.post(url, json=body)
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)
        if resp.status_code >= 500 or resp.status_code not in (200,):
            errors.append(f"{method} {url} -> {resp.status_code}: {resp.text[:120]}")

    with ThreadPoolExecutor(max_workers=12) as pool:
        futs = [pool.submit(_run, j) for j in jobs]
        for f in as_completed(futs):
            f.result()

    latencies_ms.sort()
    p50 = statistics.median(latencies_ms)
    p95 = latencies_ms[int(len(latencies_ms) * 0.95) - 1]
    mx = latencies_ms[-1]
    print(f"\n[CONCURRENCY] 96 reqs (12 workers): errors={len(errors)}, p50={p50:.1f}ms, p95={p95:.1f}ms, max={mx:.1f}ms")
    assert not errors, f"Concurrent errors: {errors[:5]}"


# ---------------------------------------------------------------------------
# 7. Hub / Launcher / Static / OverlayBridge Rapid Cycle Stress
# ---------------------------------------------------------------------------

def test_stress_overlay_bridge_and_static_hub(tmp_path: Path) -> None:
    class _Win:
        def __init__(self) -> None:
            self.last_size: tuple[int, int] = (0, 0)
        def resize(self, w: int, h: int) -> None:
            self.last_size = (w, h)
        def evaluate_js(self, code: str) -> None:
            pass
        def destroy(self) -> None:
            pass

    win = _Win()
    br = OverlayBridge()
    br.attach_window(win)
    for _ in range(50):
        assert br.toggle_minimize()["minimized"] is True
        assert win.last_size == (MINI_W, MINI_H)
        assert br.toggle_compact()["compact"] is True
        assert win.last_size == (COMPACT_W, COMPACT_H)
        assert br.toggle_compact()["compact"] is False
        assert win.last_size == (FULL_W, FULL_H)
        assert br.set_sync_gear_mode(True)["sync_armed"] is True
        assert br.set_sync_gear_mode(False)["sync_armed"] is False

    client = _make_isolated_app_client(tmp_path)
    assert client.get("/").status_code == 200
    assert client.get("/overlay-app", follow_redirects=False).status_code in (302, 307)
    gothic_dir = REPO_ROOT / "frontend" / "public" / "ui-gothic"
    pngs = sorted(gothic_dir.glob("*.png"))
    assert len(pngs) == 9, f"Expected 9 gothic PNGs, found {len(pngs)}"
    for p in pngs:
        assert client.get(f"/ui-gothic/{p.name}").status_code == 200
    assert client.get("/api/pob-assets/icon_helmet.png").status_code == 200
    assert client.get("/api/tree/visual").status_code == 200
    assert (REPO_ROOT / "poe2_gothic.ico").is_file()
    assert (REPO_ROOT / "launch_command_center.pyw").is_file()
