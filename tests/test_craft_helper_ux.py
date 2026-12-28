"""Goal-verification tests for the intuitive guided Item Craft Coach UX payload."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from backend.economy_studio.item_craft_coach import (
    analyze_item_craft,
    get_craft_coach_samples,
)
from backend.live_economy import EconomyIndex, load_economy_cache

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="session")
def affix_data():
    p = ROOT / "data" / "compiled" / "item_affixes.json"
    if not p.exists():
        pytest.skip("item_affixes.json missing")
    return json.loads(p.read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def economy_index():
    p = ROOT / "data" / "economy_cache.json"
    if not p.exists():
        pytest.skip("economy_cache.json missing")
    return EconomyIndex(load_economy_cache(str(p)))


@pytest.fixture(scope="session")
def samples():
    return {s["id"]: s["item_text"] for s in get_craft_coach_samples()}


def test_stage_progress_across_item_lifecycle(affix_data, economy_index, samples):
    def _current(sid: str) -> str:
        res = analyze_item_craft(samples[sid], economy_index, affix_data)
        cur = [st["key"] for st in res["guided"]["stage_progress"] if st["status"] == "current"]
        assert len(cur) == 1
        return cur[0]

    assert _current("white_ilvl82_wand") == "base"
    assert _current("magic_ms_boots") == "essence"
    assert _current("rare_4mod_es_chest") == "omens"
    assert _current("corrupted_brick") == "finish"


def test_quick_upgrade_drops_expensive_omens(affix_data, economy_index, samples):
    bis = analyze_item_craft(samples["rare_5mod_whittling_ring"], economy_index, affix_data, craft_goal="endgame_bis")
    quick = analyze_item_craft(samples["rare_5mod_whittling_ring"], economy_index, affix_data, craft_goal="quick_upgrade")

    quick_currs = {c["name"] for s in quick["steps"] for c in s["currencies"]}
    assert "Omen of Whittling" not in quick_currs
    assert "Omen of Sinistral Exaltation" not in quick_currs
    assert "Omen of Dextral Exaltation" not in quick_currs
    assert quick["estimated_craft_cost_ex"] < bis["estimated_craft_cost_ex"]
    assert quick["craft_goal"] == "quick_upgrade"


def test_profit_flip_protects_low_margin_items(affix_data, economy_index, samples):
    res = analyze_item_craft(samples["rare_5mod_whittling_ring"], economy_index, affix_data, craft_goal="profit_flip")
    assert res["craft_goal"] == "profit_flip"
    assert "LOW MARGIN" in res["verdict"] or res["guided"]["craft_vs_buy"]["recommendation"] == "BUY"


def test_jargon_busters_and_tooltip_lines(affix_data, economy_index, samples):
    ring = analyze_item_craft(samples["rare_5mod_whittling_ring"], economy_index, affix_data, craft_goal="endgame_bis")
    tips = ring["guided"]["next_move"]["mechanic_tips"]
    assert any("Sinistral" in t or "Dextral" in t or "Whittling" in t or "Omen" in t for t in tips)

    acc_line = next(l for l in ring["guided"]["tooltip_lines"] if "Accuracy" in l["text"])
    assert acc_line["badge"] == "REMOVE THIS"
    assert acc_line["whittling_arrow"] is True

    chest = analyze_item_craft(samples["rare_4mod_es_chest"], economy_index, affix_data, craft_goal="endgame_bis")
    assert chest["guided"]["next_move"]["primary_action"] in ("sinistral_exalt", "dextral_exalt", "exalt")
    open_lines = [l for l in chest["guided"]["tooltip_lines"] if l.get("is_open")]
    assert len(open_lines) == 2
    assert all("hit_pct" in l for l in open_lines)


def test_api_accepts_craft_goal(samples):
    from backend.api import create_app

    app = create_app(enable_pob_engine=False)
    client = TestClient(app)

    r = client.post("/api/studio/item-craft-coach", json={
        "item_text": samples["rare_4mod_es_chest"],
        "craft_goal": "quick_upgrade",
    })
    assert r.status_code == 200
    body = r.json()
    assert body["craft_goal"] == "quick_upgrade"
    assert "guided" in body
    assert "next_move" in body["guided"]
    assert "tooltip_lines" in body["guided"]
