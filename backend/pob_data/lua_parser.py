"""Fast, stdlib-only recursive-descent parser for PoB2 Lua literal tables.

Handles multi-megabyte PoB2 data files (e.g. ``TreeData/1_0/tree.lua``) using
an index cursor instead of repeated string slicing.
"""

from __future__ import annotations

import re
from typing import Any

_NUMBER_RE = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
_INT_ONLY_RE = re.compile(r"[-+]?\d+")
_IDENT_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_ITEM_BASE_RE = re.compile(
    r"""itemBases\[\s*(?:"([^"\\]*)"|'([^'\\]*)')\s*\]\s*="""
)

_ESCAPES = {
    "a": "\a",
    "b": "\b",
    "f": "\f",
    "n": "\n",
    "r": "\r",
    "t": "\t",
    "v": "\v",
    "\\": "\\",
    '"': '"',
    "'": "'",
}

_HEX = frozenset("0123456789abcdefABCDEF")


class LuaSyntaxError(ValueError):
    """Raised on unexpected Lua syntax; carries line and position context."""


def _find_long_bracket_close(text: str, start: int, level: int) -> int:
    """Return index immediately after the matching closing ``]=*level]``."""
    closing = "]" + ("=" * level) + "]"
    idx = text.find(closing, start)
    if idx == -1:
        raise LuaSyntaxError("unterminated long bracket string or comment")
    return idx + len(closing)


class _Parser:
    """Cursor-based recursive-descent parser over Lua literal data."""

    __slots__ = ("text", "pos", "n")

    def __init__(self, text: str, pos: int = 0) -> None:
        self.text = text
        self.pos = pos
        self.n = len(text)

    def _error(self, msg: str) -> LuaSyntaxError:
        line = self.text.count("\n", 0, self.pos) + 1
        return LuaSyntaxError(f"{msg} at line {line}, pos {self.pos}")

    def _peek(self) -> str | None:
        return self.text[self.pos] if self.pos < self.n else None

    def _skip(self) -> None:
        """Skip whitespace, line comments (``--``), and block comments."""
        text, n = self.text, self.n
        pos = self.pos
        while pos < n:
            c = text[pos]
            if c in " \t\r\n\f\v":
                pos += 1
                continue
            if c == "-" and pos + 1 < n and text[pos + 1] == "-":
                j = pos + 2
                if j < n and text[j] == "[":
                    k = j + 1
                    while k < n and text[k] == "=":
                        k += 1
                    if k < n and text[k] == "[":
                        pos = _find_long_bracket_close(text, k + 1, k - (j + 1))
                        continue
                nl = text.find("\n", j)
                pos = n if nl == -1 else nl + 1
                continue
            break
        self.pos = pos

    def _parse_quoted(self) -> str:
        text, n = self.text, self.n
        quote = text[self.pos]
        self.pos += 1
        out: list[str] = []
        while True:
            if self.pos >= n:
                raise self._error("unterminated string")
            c = text[self.pos]
            if c == quote:
                self.pos += 1
                return "".join(out)
            if c == "\\":
                self.pos += 1
                if self.pos >= n:
                    raise self._error("unterminated escape sequence")
                e = text[self.pos]
                self.pos += 1
                if e == "\r":
                    if self.pos < n and text[self.pos] == "\n":
                        self.pos += 1
                    out.append("\n")
                    continue
                if e == "\n":
                    out.append("\n")
                    continue
                if e == "x" and self.pos + 1 < n and text[self.pos] in _HEX and text[self.pos + 1] in _HEX:
                    out.append(chr(int(text[self.pos : self.pos + 2], 16)))
                    self.pos += 2
                    continue
                if e == "u" and self.pos < n and text[self.pos] == "{":
                    close = text.find("}", self.pos + 1)
                    if close != -1:
                        hex_str = text[self.pos + 1 : close]
                        try:
                            out.append(chr(int(hex_str, 16)))
                        except ValueError:
                            pass
                        self.pos = close + 1
                        continue
                if e.isdigit():
                    digits = [e]
                    while len(digits) < 3 and self.pos < n and text[self.pos].isdigit():
                        digits.append(text[self.pos])
                        self.pos += 1
                    code = int("".join(digits))
                    out.append(chr(code) if 0 <= code <= 255 else "")
                    continue
                out.append(_ESCAPES.get(e, e))
                continue
            out.append(c)
            self.pos += 1

    def _parse_long_string(self) -> str:
        text, n = self.text, self.n
        start = self.pos
        self.pos += 1  # consume '['
        level = 0
        while self.pos < n and text[self.pos] == "=":
            level += 1
            self.pos += 1
        if self.pos >= n or text[self.pos] != "[":
            self.pos = start
            raise self._error("malformed long bracket string")
        self.pos += 1  # consume second '['
        end = _find_long_bracket_close(text, self.pos, level)
        closing_len = level + 2
        body = text[self.pos : end - closing_len]
        self.pos = end
        if body.startswith("\r\n"):
            return body[2:]
        if body.startswith("\n"):
            return body[1:]
        return body

    def _parse_number(self) -> int | float:
        m = _NUMBER_RE.match(self.text, self.pos)
        if m is None:
            raise self._error("invalid number")
        self.pos = m.end()
        token = m.group(0)
        if _INT_ONLY_RE.fullmatch(token):
            return int(token)
        return float(token)

    def _parse_table(self) -> list[Any] | dict[Any, Any]:
        if self._peek() != "{":
            raise self._error("expected '{'")
        self.pos += 1
        items: list[Any] = []
        mapping: dict[Any, Any] = {}
        has_explicit_key = False
        next_pos_idx = 1

        while True:
            self._skip()
            c = self._peek()
            if c is None:
                raise self._error("unterminated table")
            if c == "}":
                self.pos += 1
                break

            if c == "[":
                # Could be either `[key_expr] = val` or a long-bracket string positional element.
                if self.pos + 1 < self.n and self.text[self.pos + 1] in ("[", "="):
                    val = self._parse_long_string()
                    items.append(val)
                    mapping[next_pos_idx] = val
                    next_pos_idx += 1
                else:
                    self.pos += 1
                    key = self._parse_value()
                    self._skip()
                    if self._peek() != "]":
                        raise self._error("expected ']' after table key")
                    self.pos += 1
                    self._skip()
                    if self._peek() != "=":
                        raise self._error("expected '=' after table key")
                    self.pos += 1
                    val = self._parse_value()
                    mapping[key] = val
                    has_explicit_key = True
            else:
                m = _IDENT_RE.match(self.text, self.pos)
                if m is not None and m.group(0) not in ("true", "false", "nil"):
                    ident = m.group(0)
                    saved = self.pos
                    self.pos = m.end()
                    self._skip()
                    if self._peek() == "=":
                        self.pos += 1
                        val = self._parse_value()
                        mapping[ident] = val
                        has_explicit_key = True
                    else:
                        self.pos = saved
                        raise self._error(f"unexpected identifier '{ident}'")
                else:
                    val = self._parse_value()
                    items.append(val)
                    mapping[next_pos_idx] = val
                    next_pos_idx += 1

            self._skip()
            sep = self._peek()
            if sep in (",", ";"):
                self.pos += 1
                continue
            if sep == "}":
                continue
            raise self._error(f"expected ',', ';', or '}}' in table, got {sep!r}")

        if not has_explicit_key:
            return items if items else {}
        return mapping

    def _parse_value(self) -> Any:
        self._skip()
        c = self._peek()
        if c is None:
            raise self._error("unexpected end of input (expected value)")
        if c == "{":
            return self._parse_table()
        if c in ('"', "'"):
            return self._parse_quoted()
        if c == "[":
            return self._parse_long_string()
        if c.isdigit() or (
            c in "+-"
            and self.pos + 1 < self.n
            and (self.text[self.pos + 1].isdigit() or self.text[self.pos + 1] == ".")
        ):
            return self._parse_number()
        m = _IDENT_RE.match(self.text, self.pos)
        if m is not None:
            word = m.group(0)
            if word == "true":
                self.pos = m.end()
                return True
            if word == "false":
                self.pos = m.end()
                return False
            if word == "nil":
                self.pos = m.end()
                return None
            raise self._error(f"unexpected identifier '{word}'")
        raise self._error(f"unexpected character {c!r}")


def parse_lua_table(text: str) -> Any:
    """Parse a Lua literal value (with optional leading ``return``)."""
    parser = _Parser(text)
    parser._skip()
    if parser.text.startswith("return", parser.pos):
        end = parser.pos + 6
        if end >= parser.n or not (parser.text[end].isalnum() or parser.text[end] == "_"):
            parser.pos = end
    return parser._parse_value()


def parse_item_bases_lua(text: str) -> dict[str, dict[str, Any]]:
    """Parse PoB2 ``Data/Bases/*.lua`` ``itemBases["..."] = { ... }`` entries."""
    result: dict[str, dict[str, Any]] = {}
    pos = 0
    while True:
        m = _ITEM_BASE_RE.search(text, pos)
        if m is None:
            break
        key = m.group(1) if m.group(1) is not None else m.group(2)
        parser = _Parser(text, m.end())
        parser._skip()
        if parser._peek() == "{":
            value = parser._parse_table()
            if isinstance(value, dict):
                result[key] = value
            pos = parser.pos
        else:
            pos = m.end()
    return result
