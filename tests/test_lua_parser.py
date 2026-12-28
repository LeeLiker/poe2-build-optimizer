"""Unit tests for backend.pob_data.lua_parser."""

import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from backend.pob_data.lua_parser import (
    LuaSyntaxError,
    parse_item_bases_lua,
    parse_lua_table,
)


def test_comments_and_scalars():
    src = """
    -- leading line comment
    --[[ block comment ]]
    --[=[ nested [[comment]] ]=]
    return {
        a = true,
        b = false,
        c = nil,
        i = -42,
        f = 3.14,
        sci = 1.5e-3;
    }
    """
    data = parse_lua_table(src)
    assert data == {
        "a": True,
        "b": False,
        "c": None,
        "i": -42,
        "f": 3.14,
        "sci": 1.5e-3,
    }


def test_strings_and_long_brackets():
    src = r'''
    return {
        q = "hello\n\"world\"\t\\!",
        sq = 'it\'s ok',
        lb = [[
line one
line two]],
        lbeq = [=[has ]] inside]=],
    }
    '''
    data = parse_lua_table(src)
    assert data["q"] == 'hello\n"world"\t\\!'
    assert data["sq"] == "it's ok"
    assert data["lb"] == "line one\nline two"
    assert data["lbeq"] == "has ]] inside"


def test_arrays_dicts_and_int_keys():
    src = """
    return {
        arr = { "x", "y", "z", },
        int_map = {
            [10] = { name = "Node A", vals = { 1, 2 } },
            [20] = "Node B",
        },
        long_arr = { [[first]], [[second]] },
        empty = {},
    }
    """
    data = parse_lua_table(src)
    assert data["arr"] == ["x", "y", "z"]
    assert data["int_map"][10] == {"name": "Node A", "vals": [1, 2]}
    assert data["int_map"][20] == "Node B"
    assert data["long_arr"] == ["first", "second"]
    assert data["empty"] == {}


def test_syntax_error_raises():
    with pytest.raises(LuaSyntaxError):
        parse_lua_table("return { a = 1")
    with pytest.raises(LuaSyntaxError):
        parse_lua_table('return { a = "unterminated }')


def test_parse_item_bases_lua():
    src = """
    return function(itemBases)
    itemBases["Metadata/Items/Rings/FourRing1"] = {
        name = "Iron Ring",
        type = "Ring",
        tags = { default = true, ring = true, },
        implicit = "Adds 1 to 4 Physical Damage to Attacks",
        req = { level = 8, },
    }
    itemBases['Metadata/Items/Belts/Belt1'] = {
        name = "Heavy Belt",
        type = "Belt",
        tags = { belt = true },
        req = { },
    }
    """
    bases = parse_item_bases_lua(src)
    assert set(bases) == {
        "Metadata/Items/Rings/FourRing1",
        "Metadata/Items/Belts/Belt1",
    }
    assert bases["Metadata/Items/Rings/FourRing1"]["name"] == "Iron Ring"
    assert bases["Metadata/Items/Rings/FourRing1"]["req"]["level"] == 8
    assert bases["Metadata/Items/Belts/Belt1"]["tags"] == {"belt": True}
