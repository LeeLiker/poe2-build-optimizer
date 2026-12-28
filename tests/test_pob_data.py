"""Unit tests for backend.pob_data.compiler using a synthetic mini PoB2 dir."""

import json
import math
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from backend.pob_data.compiler import compile_pob2_data, load_compiled_data


def _make_mini_pob(tmp_path: Path) -> Path:
    (tmp_path / "TreeData" / "1_0").mkdir(parents=True)
    (tmp_path / "TreeData" / "0_5").mkdir(parents=True)
    (tmp_path / "Data" / "Uniques").mkdir(parents=True)
    (tmp_path / "Data" / "Bases").mkdir(parents=True)

    (tmp_path / "TreeData" / "1_0" / "tree.lua").write_text(
        """
        return {
            constants = {
                orbitRadii = { [1] = 0, [2] = 100 },
                orbitAnglesByOrbit = {
                    [1] = { [1] = 0 },
                    [2] = { [1] = 0, [2] = 1.5707963267948966 },
                },
            },
            groups = {
                [1] = { x = 1000, y = 2000 },
            },
            nodes = {
                root = { name = "root" },
                [54447] = {
                    name = "WITCH",
                    group = 1, orbit = 0, orbitIndex = 0,
                    classesStart = { "Witch", "Sorceress" },
                    connections = { { id = 116, orbit = 0 } },
                    stats = {},
                },
                [116] = {
                    name = "Insightfulness",
                    group = 1, orbit = 1, orbitIndex = 1,
                    isNotable = true,
                    connections = {},
                    stats = { "20% increased Spell Damage" },
                },
            },
        }
        """,
        encoding="utf-8",
    )

    (tmp_path / "TreeData" / "0_5" / "tree.json").write_text(
        json.dumps({
            "classes": [{"name": "Sorceress", "integerId": 7, "base_str": 7, "base_dex": 7, "base_int": 15}],
            "nodes": {
                "116": {"name": "Insightfulness", "recipe": ["Guilt", "Disgust", "Fear"]},
            },
        }),
        encoding="utf-8",
    )

    (tmp_path / "Data" / "ModRunes.lua").write_text(
        """
        return {
            ["Greater Iron Rune"] = {
                ["body armour"] = {
                    type = "Rune",
                    limit = 0,
                    localMod = true,
                    levelReq = 32,
                    "18% increased Armour, Evasion and Energy Shield",
                },
            },
        }
        """,
        encoding="utf-8",
    )

    (tmp_path / "Data" / "LiquidEmotions.lua").write_text(
        """
        return {
            ["Metadata/Items/Currency/DistilledEmotion2"] = {
                name = "Diluted Liquid Guilt",
                tierLevel = 1,
                radiusJewel = false,
                mods = { Ruby = { Prefix = "JewelFireDamage" } },
            },
        }
        """,
        encoding="utf-8",
    )

    (tmp_path / "Data" / "Uniques" / "belt.lua").write_text(
        """
        return {
        [[
        Byrnabas
        Wide Belt
        Variant: Pre 0.1.1
        Variant: Current
        Implicits: 1
        Has (1-3) Charm Slot
        {variant:1}+(20-30)% to Lightning Resistance
        {variant:2}+(30-40)% to Lightning Resistance
        Cannot be Shocked
        ]],
        }
        """,
        encoding="utf-8",
    )

    (tmp_path / "Data" / "Bases" / "ring.lua").write_text(
        """
        return function(itemBases)
        itemBases["Metadata/Items/Rings/Ruby"] = {
            name = "Ruby Ring",
            type = "Ring",
            tags = { default = true, ring = true },
            implicit = "+(20-30)% to Fire Resistance",
            req = { level = 8 },
        }
        """,
        encoding="utf-8",
    )
    return tmp_path


def test_compile_and_load_pob2_data(tmp_path: Path):
    pob_dir = _make_mini_pob(tmp_path / "pob")
    out_dir = tmp_path / "compiled"
    counts = compile_pob2_data(pob_dir, out_dir)

    assert counts == {
        "tree_1_0.json": 2,
        "runes.json": 1,
        "liquid_emotions.json": 1,
        "uniques.json": 1,
        "bases.json": 1,
    }

    loaded = load_compiled_data(out_dir)
    nodes = loaded["tree"]["nodes"]
    assert loaded["tree"]["version"] == "1_0"
    assert loaded["tree"]["class_starts"]["Sorceress"] == 54447

    # Bidirectional edge check
    assert 116 in nodes["54447"]["connections"]
    assert 54447 in nodes["116"]["connections"]

    # Exact orbit coordinate check (r=100, angle=pi/2 -> x=1100, y=2000)
    assert nodes["116"]["x"] == pytest.approx(1000.0 + 100.0 * math.sin(math.pi / 2), abs=0.05)
    assert nodes["116"]["y"] == pytest.approx(2000.0 - 100.0 * math.cos(math.pi / 2), abs=0.05)

    # Anoint recipe merged from 0_5/tree.json
    assert nodes["116"]["recipe"] == ["Guilt", "Disgust", "Fear"]

    # Runes, emotions, uniques, bases
    assert loaded["runes"][0]["name"] == "Greater Iron Rune"
    assert loaded["runes"][0]["slot"] == "body armour"
    assert loaded["liquid_emotions"][0]["name"] == "Diluted Liquid Guilt"
    uniq = loaded["uniques"][0]
    assert uniq["name"] == "Byrnabas"
    assert uniq["explicits"] == ["+(30-40)% to Lightning Resistance", "Cannot be Shocked"]
    assert loaded["bases"][0]["name"] == "Ruby Ring"
