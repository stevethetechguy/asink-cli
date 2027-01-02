"""JSON with comments: reading it, and changing it without touching anything else. test_mcp.py and test_qwen_code.py try it in the tools' settings."""

import copy
import json

import pytest

from asink import jsonc

# Each with an object at m, or none, and a list at l, or none.
TEXTS = [
    "{}", "{}\n", '{"a": 1}', '{"a":1,"m":{"x":1}}', '{ "a": 1 }', '{\n "a":1}', '{"a": 1 // c\n}', '{"a": 1, "m": {} /* c */}', "// c\n{\n  // c\n}\n",
    '{\n  "a": 1 // c\n}\n', '{\n  "m": {"x": 1}, // c\n  "l": [1, 2] // c\n}', '{\n    "m": {}\n}',
    '{\r\n\t// c\r\n\t"a": "//", /* "m": { */\r\n\t"m": {\r\n\t\t"x": {"c": "/* \\" // */"} // c\r\n\t}\r\n\t// c\r\n}\r\n',
    '{\n  "l": [\n    "q", // c\n    // c\n    "r" /* c */\n    // c\n  ]\n}\n', '{\n  /* a\n       b */\n  "m": {\n    "x": 1\n    /* c */\n  }\n}\n', '{"l": [], "m": {"x": [1]}}',
]
WITH_COMMA = ['{"a": 1,}', '{\n  "a": 1, // c\n}\n', '{\n  "m": {\n    "x": 1, // c\n    // c\n  }, // c\n}', '{\n  "l": [\n    1, // c\n  ],\n}', '{"l": [1,], "m": {"x": 1 /* c */ , /* c */}}']
NEW = {"command": ["é", "// no comment"], "env": {}}
CASES = [(text, trailing) for texts, kinds in ((TEXTS, (False, True)), (WITH_COMMA, (True,))) for text in texts for trailing in kinds]


@pytest.mark.parametrize("text, trailing", CASES)
@pytest.mark.parametrize("places", [["new"], ["m"], ["l"], ["new", "m", "l"]])
def test_what_is_added_says_what_it_should_and_taking_it_out_leaves_the_text_as_it_was(text, trailing, places):
    before = jsonc.parse(text, trailing)
    wanted = copy.deepcopy(before)
    if "new" in places:
        wanted["new"] = NEW
    if "m" in places:
        wanted.setdefault("m", {}).update({"new": NEW, "two": None})
    if "l" in places:
        wanted.setdefault("l", []).extend([NEW, True])
    changed = jsonc.edit(text, wanted, trailing)
    assert jsonc.parse(changed, trailing) == wanted
    assert changed.count("c\n") == text.count("c\n") and changed.count("\n") - changed.count("\r\n") == (0 if "\r\n" in text else changed.count("\n"))
    assert jsonc.edit(changed, before, trailing) == text
    assert jsonc.edit(changed, wanted, trailing) == changed


@pytest.mark.parametrize("text, wanted, changed", [
    # A comment before a member, inside it and after it: only what's inside goes with it.
    ('{\n  // before\n  "x": { // inside\n    "a": 1\n  }, // after\n  "y": 2\n}\n', {"y": 2}, '{\n  // before\n  // after\n  "y": 2\n}\n'),
    ('{\n  "y": 2, // y\n  // before\n  "x": 1 // after\n}\n', {"y": 2}, '{\n  "y": 2 // y\n  // before\n  // after\n}\n'),
    ('{\n  "x": 1 /* x */, // after\n  "y": 2\n}', {"y": 2}, '{\n   /* x */// after\n  "y": 2\n}'),
    ('{"x": 1, "y": 2, "z": 3}', {"x": 1, "z": 3}, '{"x": 1, "z": 3}'), ('{"x": 1, "y": 2}', {"y": 2}, '{"y": 2}'),
    ('{\n  "x": 1, // x\n  "y": 2, "z": 3}', {"x": 1, "z": 3}, '{\n  "x": 1, // x\n  "z": 3}'), ('{"x": 1, // x\n"y": 2}', {"x": 1}, '{"x": 1 // x\n}'),
    ('[ // c\n  1 /* one */,\n  2 ]', [2], '[ // c\n   /* one */\n  2 ]'), ('{ "x": 1, "y": 2 }', {"x": 1}, '{ "x": 1 }'),
    # A value that changes: only it, and a new kind of value in its place.
    ('{"a": {"b": [1, /* c */ 2]}}', {"a": {"b": [1, 3]}}, '{"a": {"b": [1, /* c */ 3]}}'), ('{\n  "a": 1 // c\n}', {"a": {"b": True}}, '{\n  "a": {\n    "b": true\n  } // c\n}'),
    ('{"a": 1}', {"a": True}, '{"a": true}'), ('{"a": 1.0, "b": 1e400, "c": 9007199254740993}', {"a": 1.0, "b": float("inf"), "c": 1}, '{"a": 1.0, "b": 1e400, "c": 1}'),
    # A new one, with the indent of the names, not of a comment's lines.
    ('/* a\n   b */\n{\n    "a": 1\n}', {"a": 1, "b": {"c": 2}}, '/* a\n   b */\n{\n    "a": 1,\n    "b": {\n        "c": 2\n    }\n}'),
    # A list: the first, the middle and the last item.
    ('["x"]', ["y"], '["y"]'), ("[1, 2, 3]", [2, 3], "[2, 3]"), ("[1, 2, 3]", [1, 3], "[1, 3]"), ("[1, 2, 3]", [1, 2], "[1, 2]"), ("[2]", [1, 2], "[1, 2]"),
    ("[\n  1, // one\n  3\n]", [1, 2, 3], "[\n  1, // one\n  2,\n  3\n]"),
    ("", {"a": "\ud800"}, '{\n  "a": "\\ud800"\n}\n'), (" \n", {}, "{}\n"),  # an empty file, and half a pair, which UTF-8 can't hold
])
def test_an_edit_changes_only_what_differs(text, wanted, changed):
    assert jsonc.edit(text, wanted, False) == changed


@pytest.mark.parametrize("text, wanted, changed", [
    ('{"mcp": {"x": {"a": 1}}, "b": 1}', {"b": 1}, '{"b": 1}'),
    ('{"mcp": {"x": {"a": 1 /* in x */}}}', {}, "{}"),  # inside a server of asink's, it goes with the server
    ('{\n  "mcpServers": {\n    // mine\n    "x": {"a": 1}\n  }\n}\n', {}, '{\n  "mcpServers": {\n    // mine\n  }\n}\n'),
    ('{"mcpServers": {"x": {"a": 1}, /* mine */ "y": {}}}', {}, '{"mcpServers": {/* mine */}}'),
    ('{"permissions": {"allow": ["a"], "deny": ["b" /* mine */]}}', {}, '{"permissions": {"deny": [/* mine */]}}'),
    ('{"permissions": {"allow": ["a"], "deny": ["b" /* mine */]}}', {"permissions": {"allow": ["a"]}}, '{"permissions": {"allow": ["a"], "deny": [/* mine */]}}'),
    ('{"permissions": { /* mine */ "deny": ["b"]}}', {}, '{"permissions": { /* mine */}}'),
    ('{\n  "hooks": {\n    "Stop": [\n      // mine\n      {"hooks": [/* in it */]}\n    ],\n    "End": [1]\n  }\n}\n', {}, '{\n  "hooks": {\n    "Stop": [\n      // mine\n    ]\n  }\n}\n'),
    ('{"policies": [/* mine */ {"a": 1}], "b": 1}', {"b": 1}, '{"policies": [/* mine */], "b": 1}'),
    ('{"other": {"x": 1 /* c */}}', {}, "{}"), ('{"permissions": "/"}', {}, "{}"),  # not what asink empties
])
def test_what_asink_emptied_stays_if_a_comment_of_yours_is_in_it(text, wanted, changed):
    assert jsonc.edit(text, wanted, False) == changed
    assert jsonc.edit(changed, jsonc.parse(changed, False), False) == changed


@pytest.mark.parametrize("text, line, column", [
    ("", 1, 1), ("// only\n", 2, 1), ("{", 1, 2), ('{"a": 1', 1, 8), ('{"a" 1}', 1, 6), ("{a: 1}", 1, 2), ("{'a': 1}", 1, 2), ('{"a": 1 "b": 2}', 1, 9), ("{1: 2}", 1, 2), ("[1 2]", 1, 4), ("[,]", 1, 2),
    ('{"a": 1} x', 1, 10), ("{} {}", 1, 4), ('{\n  "a": 01}', 2, 8), ('{"a": NaN}', 1, 7), ('{"a": "\n"}', 1, 7), (r'{"a": "\x"}', 1, 7), ("{} /* open", 1, 4), ("# no\n{}", 1, 1), ("\ufeff{}", 1, 1), ("[1, 2}", 1, 6),
    ('{\n  "a": 1, // c\n}', 3, 1), ("[1,]", 1, 4),  # only if a comma can't be there
    # A lone \r ends such a comment in OpenCode, but not in Qwen Code, which would take in what's after it.
    ('{\n  "a": 1 // c\r, "b": 2\n}', 2, 10), ("{} // c\r", 1, 4), ("// c\r\r\n{}", 1, 1),
])
def test_text_it_cant_read_is_an_error_that_says_where(text, line, column):
    with pytest.raises(ValueError, match=f"^it goes wrong at line {line}, column {column}$"):
        jsonc.parse(text, False)


def test_a_name_twice_counts_as_the_last_and_stops_only_an_edit_of_that_object():
    text = '{"a": 1, "a": 2, "m": {"x": 1}}'
    assert jsonc.parse(text, False) == json.loads(text) == {"a": 2, "m": {"x": 1}}
    with pytest.raises(ValueError, match='^it has "a" twice in one place, so asink can\'t tell which one counts. Remove one$'):
        jsonc.edit(text, {"m": {"x": 1}}, False)


def test_only_the_settings_of_tools_that_take_comments_can_have_them():
    assert [jsonc.commas(rel) for rel in (".qwen/settings.json", "~/.qwen/settings.json", ".config/opencode/opencode.json", ".config/kilo/kilo.jsonc", "~/opencode.json")] == [False, False, True, True, True]
    assert all(jsonc.commas(rel) is None for rel in (".claude/settings.json", ".gemini/settings.json", ".asink/mcp.json", ".cursor/mcp.json", "settings.json", ".claude.json"))
