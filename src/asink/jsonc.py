"""JSON with comments, as some tools' settings are: reading it, and changing it as text, so everything you wrote stays as it was. No other
file knows about comments."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher

# The folders, in your home folder or a project, and the files in your home folder itself, whose settings can have comments, and whether their tool also takes a comma after the last
# member. Qwen Code 0.36.0 doesn't start with one. OpenCode 1.19.6 and 2.7.0, and Kilo Code 7.11.3, do.
FOLDERS = {
    ".qwen": False, **dict.fromkeys((".config/opencode", ".config/kilo", ".opencode", ".kilo", ".kilocode"), True),
    **dict.fromkeys(("opencode.jsonc", "opencode.json", "kilo.jsonc", "kilo.json"), True),
}

# What asink puts its entries in, and how many levels of it: permissions, and deny in it. Once asink has emptied one, it goes, unless a comment
# of yours is in it.
HOLDERS = {"mcp": 1, "mcpServers": 1, "permissions": 2, "hooks": 2, "policies": 1}

SPACE = " \t\r\n"
# A // comment with a \r alone in it is an error: to Qwen Code it goes on after that, and to the others it ends there.
SKIPPED = re.compile(r"(?:[ \t\r\n]++|//[^\r\n]*+(?!\r(?!\n))|/\*(?s:.*?)\*/)*+")
TOKEN = re.compile(r'"(?:[^"\\\x00-\x1f]|\\.)*+"|-?\d[\d.eE+-]*+|true|false|null|[{\[]')
LAST_THERE = re.compile(r"[ \t]*(?=[\r\n}\]])")  # nothing more on the line, or in the object or list


@dataclass
class _Value:
    """A value, and where it is in the text."""
    start: int
    end: int
    value: object
    parts: list[_Part] = field(default_factory=list)  # an object's members, or a list's items


@dataclass
class _Part:
    start: int  # of the name, or of an item
    name: str | None
    value: _Value
    comma: int | None  # where the one after it is


def commas(rel: str) -> bool | None:
    """Whether a settings file can have a comma after the last member, or None if it can't have comments at all."""
    rel = rel.removeprefix("~/")
    return FOLDERS.get(rel.rpartition("/")[0] or rel)


def parse(text: str, trailing: bool) -> object:
    """What the text says, or an error that says where it goes wrong. trailing: whether a comma can go after the last member."""
    return _parse(text, trailing).value


def edit(text: str, wanted: dict, trailing: bool) -> str:
    """The text, changed to say what wanted does. Only the members and items that differ are touched. Each change is read back before the next,
    and the text is done once it says just that."""
    text = text if text.strip() else "{}\n"
    if isinstance(wanted, dict):
        wanted = _with_yours(text, _parse(text, trailing), wanted, HOLDERS)
    while (changed := _change(text, _parse(text, trailing), wanted)) is not None:
        text = changed
    return text


def _parse(text: str, trailing: bool) -> _Value:
    found = _read(text, 0, trailing)
    if (end := _skip(text, found.end)) < len(text):
        _fail(text, end)
    return found


def _skip(text: str, at: int) -> int:
    return SKIPPED.match(text, at).end()


def _fail(text: str, at: int) -> None:
    raise ValueError(f"it goes wrong at line {text.count('\n', 0, at) + 1}, column {at - text.rfind('\n', 0, at)}")


def _read(text: str, at: int, trailing: bool) -> _Value:
    at = _skip(text, at)
    token = TOKEN.match(text, at)
    if not token:
        _fail(text, at)
    if token[0] not in "{[":
        try:
            return _Value(at, token.end(), json.loads(token[0]))
        except ValueError:  # such as 01, or "\x"
            _fail(text, at)
    found, parts, close = _Value(at, 0, None), [], "}" if token[0] == "{" else "]"
    at = _skip(text, token.end())
    while text[at:at + 1] != close or parts and parts[-1].comma is not None and not trailing:
        start, name = at, None
        if parts and parts[-1].comma is None:
            _fail(text, at)
        if close == "}":
            key = _read(text, at, trailing) if text[at:at + 1] == '"' else _fail(text, at)
            name, at = key.value, _skip(text, key.end)
            if text[at:at + 1] != ":":
                _fail(text, at)
            at += 1
        value = _read(text, at, trailing)
        at = _skip(text, value.end)
        parts.append(_Part(start, name, value, at if text[at:at + 1] == "," else None))
        at = _skip(text, at + (parts[-1].comma is not None))
    found.end, found.parts = at + 1, parts
    found.value = {part.name: part.value.value for part in parts} if close == "}" else [part.value.value for part in parts]
    return found


def _with_yours(text: str, there: _Value, wanted: dict, levels: dict[str, int]) -> dict:
    """wanted, and each object or list it's without that a comment of yours is in, empty. levels: as HOLDERS, for the members of this object."""
    wanted = dict(wanted)
    for part in there.parts:
        level, value = levels.get(part.name, 0), part.value
        if not level or not isinstance(value.value, (dict, list)) or not isinstance(wanted.get(part.name, {}), dict):
            continue
        inside = wanted.get(part.name, {})
        if isinstance(value.value, dict):
            inside = _with_yours(text, value, inside, {member.name: level - 1 for member in value.parts})
        edges = [value.start, *(edge for inner in value.parts for edge in (inner.start, inner.value.end)), value.end]
        if part.name in wanted or inside or any("/" in text[start:end] for start, end in zip(edges[::2], edges[1::2])):
            wanted[part.name] = inside if isinstance(value.value, dict) else []
    return wanted


def _same(one: object, other: object) -> bool:
    return _plain(one) == _plain(other)  # not ==, which takes true for 1


def _plain(value: object) -> str:
    return json.dumps(value, sort_keys=True)


def _change(text: str, there: _Value, wanted: object) -> str | None:
    """The text with the first change that brings it nearer to wanted, or None if it says that already."""
    if _same(there.value, wanted):
        return None
    parts = there.parts
    if isinstance(there.value, dict) and isinstance(wanted, dict):
        if len(there.value) < len(parts):
            names = [part.name for part in parts]
            raise ValueError(f"it has {json.dumps(next(name for name in names if names.count(name) > 1))} twice in one place, so asink can't tell which one counts. Remove one")
        for index, part in enumerate(parts):
            if part.name not in wanted:
                return _without(text, there, index)
            if (changed := _change(text, part.value, wanted[part.name])) is not None:
                return changed
        return _with(text, there, len(parts), [(name, value) for name, value in wanted.items() if name not in there.value])
    if isinstance(there.value, list) and isinstance(wanted, list):
        for kind, start, end, first, last in SequenceMatcher(None, [*map(_plain, there.value)], [*map(_plain, wanted)], autojunk=False).get_opcodes():
            if kind == "replace":
                return _change(text, parts[start].value, wanted[first])
            if kind == "delete":
                return _without(text, there, start)
            if kind == "insert":
                return _with(text, there, start, [(None, value) for value in wanted[first:last]])
    return text[:there.start] + _written(text, wanted, _indent(text, there.start)) + text[there.end:]


def _without(text: str, there: _Value, index: int) -> str:
    """The text without a member or an item, its comma, and the line it leaves empty. A comment beside it is yours, and stays."""
    part, before = there.parts[index], there.parts[index - 1] if index else None
    cuts = [(part.start, part.value.end)]
    if part.comma is not None:
        cuts.append((part.comma, part.comma + 1))
    elif before and before.comma is not None:
        cuts.insert(0, (before.comma, before.comma + 1))
    end = cuts[-1][1]
    previous = before.comma + 1 if before else there.start + 1
    space = len(text[:part.start].rstrip(SPACE))
    last = LAST_THERE.match(text, end)
    # Not if a comment of yours with // comes before, and it would then take in what's left.
    if last and ("//" not in text[previous:part.start] or text[last.end()] in "\r\n" and not text[part.value.end:part.comma or end].strip()):
        cuts.append((space, part.start))
    else:
        cuts.append((end, end + len(text[end:]) - len(text[end:].lstrip(" \t"))))
    for start, stop in sorted(cuts, reverse=True):
        text = text[:start] + text[stop:]
    if len(there.parts) == 1:
        text = text[:there.start + 1] + re.sub(r"\A[ \t\r\n]+(?=[}\]])", "", text[there.start + 1:])
    return text


def _with(text: str, there: _Value, index: int, new: list[tuple[str | None, object]]) -> str:
    """The text with new members or items before the one at index, or after the last, on lines of their own if those there are."""
    parts, newline = there.parts, _newline(text)
    line = text[text.rfind("\n", 0, parts[0].start) + 1:parts[0].start] if parts else ""
    if parts and "\n" in text[there.start:parts[0].start] and not line.strip():
        between = newline + line
    elif parts or "\n" in text[:there.start].strip("\ufeff") or "\n" in text[there.start:].strip():
        between = " " if parts else newline + _indent(text, there.start) + _unit(text)
    else:
        between = newline + _unit(text) if text.strip() == "{}" else ""
    written = [
        (f"{json.dumps(name, ensure_ascii=False)}: " if name is not None else "") + _written(text, value, between.lstrip("\r\n") if "\n" in between else None)
        for name, value in new
    ]
    if index < len(parts):
        at = parts[index].start
        return text[:at] + "".join(f"{item},{between}" for item in written) + text[at:]
    last = parts[-1] if parts else None
    after = there.start + 1 if not last else last.comma + 1 if last.comma is not None else last.value.end
    at = len(text[:there.end - 1].rstrip(SPACE))
    if "//" in text[after:at] and "\n" not in between:  # or the comment would take it in
        between = newline + _indent(text, there.start) + _unit(text)
    added = between + f",{between or ' '}".join(written) + "," * bool(last and last.comma is not None)
    if not parts and "\n" in between and "\n" not in text[at:there.end]:
        added += newline + _indent(text, there.start)
    return text[:after] + "," * bool(last and last.comma is None) + text[after:at] + added + text[at:]


def _written(text: str, value: object, indent: str | None) -> str:
    """A value as JSON, over lines indented as the text's are, or on one line without an indent. With its characters as they are, but for half
    of a pair, from an escape such as \\ud800, which UTF-8 can't hold."""
    written = json.dumps(value, ensure_ascii=False, allow_nan=False, indent=None if indent is None else _unit(text)).replace("\n", f"{_newline(text)}{indent}")
    return re.sub("[\ud800-\udfff]", lambda found: f"\\u{ord(found.group()):04x}", written)


def _newline(text: str) -> str:
    return "\r\n" if "\r\n" in text else "\n"


def _unit(text: str) -> str:
    """One level of the text's own indent, from the first name on a line of its own, or 2 spaces."""
    found = re.search(r'\n([ \t]+)"', text)
    return found[1] if found else "  "


def _indent(text: str, at: int) -> str:
    """The indent of the line that a place is on."""
    return re.compile(r"[ \t]*").match(text, text.rfind("\n", 0, at) + 1)[0]
