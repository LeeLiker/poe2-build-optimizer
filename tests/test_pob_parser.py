"""Unit tests for backend.pob_parser including real sample_pob2 fixture."""

import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from backend.pob_parser import decode_pob_code, parse_build, parse_pob_xml

FIXTURES = _ROOT / "tests" / "fixtures"


def test_decode_raw_xml_and_base64():
    xml_text = (FIXTURES / "sample_pob2.xml").read_text(encoding="utf-8")
    code_text = (FIXTURES / "sample_pob2_code.txt").read_text(encoding="utf-8")

    assert decode_pob_code(xml_text) == xml_text.strip()
    decoded = decode_pob_code(code_text)
    assert "<PathOfBuilding2>" in decoded


def test_decode_pobbin_url_uses_raw_endpoint():
    code_text = (FIXTURES / "sample_pob2_code.txt").read_text(encoding="utf-8")
    calls: list[str] = []

    def fake_get(url: str) -> str:
        calls.append(url)
        return code_text

    xml = decode_pob_code("https://pobb.in/qlXUlx_6e6T6", http_get=fake_get)
    assert calls == ["https://pobb.in/qlXUlx_6e6T6/raw"]
    assert "<PathOfBuilding2>" in xml


def test_decode_invalid_inputs_raise():
    with pytest.raises(ValueError):
        decode_pob_code("")
    with pytest.raises(ValueError):
        decode_pob_code("not-valid-base64!!!")
    with pytest.raises(ValueError):
        decode_pob_code("<OtherRoot/>")


def test_parse_real_sample_pob2_xml():
    xml_text = (FIXTURES / "sample_pob2.xml").read_text(encoding="utf-8")
    build = parse_pob_xml(xml_text)

    assert build["class_name"] == "Sorceress"
    assert build["ascendancy"] == "Chronomancer"
    assert build["level"] == 98
    assert build["player_stats"]["TotalDPS"] > 0

    nodes = build["tree"]["allocated_nodes"]
    assert len(nodes) > 100
    assert 116 in nodes
    assert 54447 in nodes

    body = build["equipped_items"]["Body Armour"]
    assert body["socket_count"] == 3
    assert body["socketed_runes"] == ["Greater Iron Rune"] * 3

    wep = build["equipped_items"]["Weapon 1"]
    assert "Hedgewitch Assandra's Rune of Wisdom" in wep["socketed_runes"]

    amulet = build["equipped_items"]["Amulet"]
    assert amulet["corrupted"] is True
    assert amulet["anoint"] is None

    assert build["skills"]["main_skill"] == "Flameblast"
    assert len(build["skills"]["main_supports"]) >= 1


def test_parse_build_roundtrip_code():
    code_text = (FIXTURES / "sample_pob2_code.txt").read_text(encoding="utf-8")
    build = parse_build(code_text)
    assert build["ascendancy"] == "Chronomancer"
    assert build["skills"]["main_skill"] == "Flameblast"
