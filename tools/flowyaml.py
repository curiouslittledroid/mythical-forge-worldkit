#!/usr/bin/env python3
"""A reader for the YAML subset the engine blocks use.

    import flowyaml
    block = flowyaml.load(text)                 # -> dict / list / scalar
    block = flowyaml.load("engine block text")  # path is a label in every error message

Why not the kit's `yaml_subset`? Because it refuses flow mappings by design: `world.config.yaml`
is written to avoid them. Engine blocks are full YAML and use them everywhere:

    when: { flag_set: { flag: lin_armed } }
    then:
      - { set_flag: { flag: tl_a1_done } }
    unlocks:
      mod_tl_chancellors_table:
        any:
          - all:
              - { flag_set: { flag: tl_named_hand } }

So this reader adds two things to the subset grammar -- **flow mappings** and **flow lists
nested to any depth** -- and nothing else. It is deliberately not a YAML implementation:

| Supported | Not supported (and not needed: no engine block uses them) |
|---|---|
| block mappings, block sequences, both nested | block scalars (`|`, `>`), anchors, aliases, tags, directives |
| quoted and bare scalars, ints, floats, `true`/`false`/`null` | multiple documents, merge keys, complex keys, tabs |
| flow mappings and flow lists, nested | non-ASCII escaping rules beyond the basic quotes |
| `# comments` outside quotes and flow *text* | multi-line flow collections spanning lines |

The last row is the one real constraint: a flow collection must fit on its line. Every block in
the vault does, and `tools/test_flowyaml.py` fails if one stops.

Stdlib only.
"""
from __future__ import annotations

import re

__all__ = ["YamlError", "load", "load_file"]

NUMBER_RE = re.compile(r"^-?(?:0|[1-9]\d*)(?:\.\d+)?$")


class YamlError(Exception):
    """A block that this reader cannot read. The message carries the line number."""


# --- Lexing ----------------------------------------------------------------------------------


def strip_comment(line: str) -> str:
    """Drop a trailing `# ...` comment: a `#` at line start, or preceded by whitespace and
    outside quotes. (A `#` inside a quoted scalar is data; inside a flow collection it is still
    treated as data, because no block needs a comment there.)"""
    quote = None
    for i, ch in enumerate(line):
        if quote:
            if ch == quote:
                quote = None
            continue
        if ch in "\"'":
            quote = ch
        elif ch == "#" and (i == 0 or line[i - 1] in " \t"):
            return line[:i]
    return line


def _significant(text: str, path: str) -> list[tuple[int, int, str]]:
    """(lineno, indent, stripped text) for every line that carries content."""
    out = []
    for lineno, raw in enumerate(text.split("\n"), 1):
        if "\t" in raw:
            raise YamlError(f"{path}:{lineno}: tab character (indent with spaces)")
        line = strip_comment(raw).rstrip()
        if not line.strip():
            continue
        out.append((lineno, len(line) - len(line.lstrip(" ")), line.strip()))
    return out


# --- Flow collections ------------------------------------------------------------------------


def _flow(text: str, i: int, path: str, lineno: int):
    """Parse one flow value starting at `i`. Returns (value, next index)."""
    s = text
    n = len(s)
    while i < n and s[i] in " \t":
        i += 1
    if i >= n:
        raise YamlError(f"{path}:{lineno}: flow value ended early")
    ch = s[i]
    if ch == "{":
        out: dict = {}
        i += 1
        while True:
            while i < n and s[i] in " \t,":
                i += 1
            if i >= n:
                raise YamlError(f"{path}:{lineno}: unclosed '{{'")
            if s[i] == "}":
                return out, i + 1
            key, i, _quoted = _flow_scalar(s, i, path, lineno, stop=":")
            if i >= n or s[i] != ":":
                raise YamlError(f"{path}:{lineno}: expected ':' after key {key!r} in a flow mapping")
            i += 1
            value, i = _flow(s, i, path, lineno)
            out[key] = value
    if ch == "[":
        out_list: list = []
        i += 1
        while True:
            while i < n and s[i] in " \t,":
                i += 1
            if i >= n:
                raise YamlError(f"{path}:{lineno}: unclosed '['")
            if s[i] == "]":
                return out_list, i + 1
            value, i = _flow(s, i, path, lineno)
            out_list.append(value)
    raw, i, quoted = _flow_scalar(s, i, path, lineno, stop=",}]")
    # A quoted scalar is data (`"1"` stays a string); a bare one gets the subset's scalar rules
    # (`count: 1` is an int, `flag: x` a string, `true` a bool).
    return (raw, i) if quoted else (scalar(raw, path, lineno), i)


def _flow_scalar(text: str, i: int, path: str, lineno: int, stop: str):
    """Read a scalar inside a flow collection, up to any character in `stop` at depth 0.

    Returns (text, next index, was quoted)."""
    s = text
    n = len(s)
    while i < n and s[i] in " \t":
        i += 1
    if i < n and s[i] in "\"'":
        quote = s[i]
        i += 1
        buf = []
        while i < n:
            if s[i] == quote:
                if quote == "'" and i + 1 < n and s[i + 1] == "'":
                    buf.append("'")
                    i += 2
                    continue
                i += 1
                break
            if quote == '"' and s[i] == "\\" and i + 1 < n:
                buf.append(s[i + 1])
                i += 2
                continue
            buf.append(s[i])
            i += 1
        return "".join(buf), i, True
    start = i
    depth = 0
    while i < n:
        ch = s[i]
        if ch in "{[":
            depth += 1
        elif ch in "}]":
            if depth == 0:
                break
            depth -= 1
        elif ch in stop and depth == 0:
            break
        i += 1
    return s[start:i].strip(), i, False


def parse_flow(text: str, path: str = "<text>", lineno: int = 0):
    """Parse a whole flow value (`{...}`, `[...]`, or a scalar) from a string."""
    value, i = _flow(text.strip(), 0, path, lineno)
    if text[i:].strip().strip(","):
        raise YamlError(f"{path}:{lineno}: trailing text after a flow value: {text[i:]!r}")
    return value


# --- Scalars ----------------------------------------------------------------------------------


def scalar(raw: str, path: str = "<text>", lineno: int = 0):
    """A bare or quoted scalar, in the subset's own vocabulary."""
    v = raw.strip()
    if v == "":
        return None
    if v.startswith('"') and v.endswith('"') and len(v) >= 2:
        return v[1:-1].replace('\\"', '"')
    if v.startswith("'") and v.endswith("'") and len(v) >= 2:
        return v[1:-1].replace("''", "'")
    if v == "null" or v == "~":
        return None
    if v == "true":
        return True
    if v == "false":
        return False
    if NUMBER_RE.match(v):
        return int(v) if "." not in v else float(v)
    return v


# --- Blocks -----------------------------------------------------------------------------------


def _split_key(text: str, path: str, lineno: int):
    """Split `key: rest` at the first `:` outside quotes and flow collections."""
    quote = None
    depth = 0
    for i, ch in enumerate(text):
        if quote:
            if ch == quote:
                quote = None
            continue
        if ch in "\"'":
            quote = ch
        elif ch in "{[":
            depth += 1
        elif ch in "}]":
            depth -= 1
        elif ch == ":" and depth == 0:
            key = text[:i].strip()
            if not key:
                raise YamlError(f"{path}:{lineno}: empty key")
            return key.strip("\"'"), text[i + 1 :].strip()
    return None, None


def _is_key_line(text: str) -> bool:
    if text.startswith(("{", "[")):
        return False
    quote = None
    for i, ch in enumerate(text):
        if quote:
            if ch == quote:
                quote = None
            continue
        if ch in "\"'":
            quote = ch
        elif ch == ":" and (i + 1 == len(text) or text[i + 1] in " \t"):
            return True
    return False


def _value(text: str, path: str, lineno: int):
    if text.startswith(("{", "[")):
        return parse_flow(text, path, lineno)
    return scalar(text, path, lineno)


def _block(lines, i: int, indent: int, path: str):
    if i >= len(lines):
        return None, i
    lineno, ind, text = lines[i]
    if ind < indent:
        return None, i
    if text == "-" or text.startswith("- "):
        return _sequence(lines, i, ind, path)
    return _mapping(lines, i, ind, path)


def _mapping(lines, i: int, indent: int, path: str):
    out: dict = {}
    while i < len(lines):
        lineno, ind, text = lines[i]
        if ind < indent:
            break
        if ind > indent:
            raise YamlError(f"{path}:{lineno}: unexpected indent (expected {indent}, got {ind})")
        if text == "-" or text.startswith("- "):
            break
        key, rest = _split_key(text, path, lineno)
        if key is None:
            raise YamlError(f"{path}:{lineno}: expected 'key: value', got {text!r}")
        if rest:
            out[key] = _value(rest, path, lineno)
            i += 1
            continue
        if i + 1 < len(lines) and lines[i + 1][1] > indent:
            out[key], i = _block(lines, i + 1, lines[i + 1][1], path)
        else:
            out[key] = None
            i += 1
    return out, i


def _sequence(lines, i: int, indent: int, path: str):
    out: list = []
    while i < len(lines):
        lineno, ind, text = lines[i]
        if ind != indent or not (text == "-" or text.startswith("- ")):
            break
        body = text[1:].strip()
        if not body:
            if i + 1 < len(lines) and lines[i + 1][1] > indent:
                value, i = _block(lines, i + 1, lines[i + 1][1], path)
            else:
                value, i = None, i + 1
            out.append(value)
            continue
        if _is_key_line(body):
            item: dict = {}
            key, rest = _split_key(body, path, lineno)
            if rest:
                item[key] = _value(rest, path, lineno)
                i += 1
            elif i + 1 < len(lines) and lines[i + 1][1] > indent:
                item[key], i = _block(lines, i + 1, lines[i + 1][1], path)
            else:
                item[key] = None
                i += 1
            # sibling keys of the same item sit deeper than the dash
            if i < len(lines) and lines[i][1] > indent and not lines[i][2].startswith("- "):
                more, i = _mapping(lines, i, lines[i][1], path)
                item.update(more)
            out.append(item)
            continue
        out.append(_value(body, path, lineno))
        i += 1
    return out, i


# --- Entry points -----------------------------------------------------------------------------


def load(text: str, path: str = "<text>"):
    """Parse YAML in the engine's subset. Returns a dict, a list or a scalar."""
    lines = _significant(text, path)
    if not lines:
        return {}
    first = lines[0]
    if first[2] in ("[]", "{}"):
        return _value(first[2], path, first[0])
    value, i = _block(lines, 0, first[1], path)
    if i < len(lines):
        lineno = lines[i][0]
        raise YamlError(f"{path}:{lineno}: unread line: {lines[i][2]!r}")
    return value


def load_file(path) -> object:
    with open(path, encoding="utf-8") as fh:
        return load(fh.read(), str(path))
