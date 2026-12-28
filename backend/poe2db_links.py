"""Generate poe2db.tw URLs for items and passive trees."""

import re
import urllib.parse


def poe2db_url(name: str, kind: str = "item") -> str:
    """Return the poe2db.tw URL for the given name/kind."""
    if kind == "passive_tree":
        return "https://poe2db.tw/us/Passive_Skill_Tree"

    cleaned = re.sub(r"\s*\(Level\s+\d+\)\s*$", "", name, flags=re.I)
    cleaned = cleaned.strip()
    slug = re.sub(r"\s+", "_", cleaned)
    slug_enc = urllib.parse.quote(slug, safe="_-'")

    if not slug_enc:
        return "https://poe2db.tw/us/"

    return f"https://poe2db.tw/us/{slug_enc}"


def build_poe2db_payload(name: str, kind: str = "item") -> dict[str, str]:
    """Return a dict with name, kind, and url for poe2db lookup."""
    return {
        "name": name.strip(),
        "kind": kind,
        "url": poe2db_url(name, kind),
    }
