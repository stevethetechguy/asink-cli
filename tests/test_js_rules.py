"""ask and deny in OpenCode, Kilo Code and oh-my-pi: in asink's own plugin, or a list where the order counts. What asink sync writes there and takes
out again, and what the plugin makes of a project's settings, run in Node. The plugins' own tests are in test_js_plugins.py."""

import json
import os
import shutil
import subprocess
import sys

import pytest
from test_asink import symlink
from test_hooks import home, run, terminal, write  # noqa: F401, home and terminal are fixtures
from test_js_plugins import NODE, NO_HOOKS, TWO, files, in_node, omp, random_named  # noqa: F401, omp is a fixture

from asink import cli, entries, hooks, jsonc, permissions, plugins

pytestmark = pytest.mark.skipif(os.name == "nt", reason="the stand-in for omp is a script that Windows can't start")
IN_JS = ("opencode", "kilo-code", "oh-my-pi")
RULES = '[permissions.mine]\nask = ["git push"]\ndeny = ["npm publish", "git push --force"]\n'
ONE, KILO = ".opencode/plugins/asink-rules.js", ".kilo/plugins/asink-rules.js"
JSONC, JSON = ".config/opencode/opencode.jsonc", ".config/opencode/opencode.json"
OMP_SETTINGS, PACKAGE, RECORD = ".omp/agent/config.yml", ".omp/asink/asink-rules-*", ".asink/permissions.json"
POLICY = {"ask": "experimental.tool.auto", "deny": "tool.use"}


def policy(kind, command):
    return {"action": POLICY[kind], "resource": f"shell:{command} *", "effect": "deny"}


def pattern(kind, command):
    return [{"match": rule, "approval": {"ask": "prompt", "deny": "deny"}[kind]} for rule in (command, f"{command} *")]


POLICIES = [policy("deny", "npm publish"), policy("deny", "git push --force"), policy("ask", "git push")]
PATTERNS = [*pattern("deny", "npm publish"), *pattern("deny", "git push --force"), *pattern("ask", "git push")]


def define(home, *sections, tools=IN_JS):  # noqa: F811
    write(home / ".asink/agents.toml", "".join(sections or [RULES]))
    write(home / ".asink/config.toml", f"tools = {json.dumps(list(tools))}\n")


def policies(home, rel=JSONC):  # noqa: F811
    return json.loads((home / rel).read_text()).get("policies") if (home / rel).exists() else None


def policies_with_comments(home):  # noqa: F811
    return jsonc.parse((home / JSONC).read_text(), True)["policies"]


def patterns(home):  # noqa: F811
    return json.loads((home / OMP_SETTINGS).read_text()).get("bash", {}).get("patterns") if (home / OMP_SETTINGS).exists() else None


def recorded(home):  # noqa: F811
    return json.loads((home / RECORD).read_text())["rules"] if (home / RECORD).exists() else {}


def rules_in(home, rel):  # noqa: F811
    return permissions._own_rules("kilo-code", (home / rel).read_text(encoding="utf-8"))


@pytest.fixture
def rules(home, terminal, omp, monkeypatch):  # noqa: F811
    """A home folder with no rules yet, at a terminal."""
    monkeypatch.setattr(permissions, "by_hand", lambda: True)
    monkeypatch.setattr(permissions, "ai_mark", lambda: None)
    for name in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "PI_CODING_AGENT_DIR", "PI_CONFIG_DIR", "PI_PROFILE", "OMP_CODING_AGENT_DIR", "OMP_CONFIG_DIR", "OMP_PROFILE"):
        monkeypatch.delenv(name, raising=False)
    define(home)
    return home


@pytest.fixture
def synced(rules, omp, capsys):  # noqa: F811
    code, _, err = run(capsys, "sync")
    assert (code, err) == (0, ""), err
    omp()
    return rules


# What sync writes.


def test_each_tool_gets_the_rules_it_takes_and_nothing_the_second_time(rules, omp, capsys):  # noqa: F811
    code, out, err = run(capsys, "sync")
    assert (code, err) == (0, "")
    said = ["ask git push", "deny npm publish", "deny git push --force"]
    assert sorted(line for line in out.splitlines() if line.startswith("added rule")) == sorted(f"added rule to ~/{rel}: {rule}" for rel in (ONE, JSONC, KILO, OMP_SETTINGS) for rule in said)
    assert {f"wrote ~/{PACKAGE}/index.js", f"wrote ~/{PACKAGE}/package.json", f"added ~/{PACKAGE} to oh-my-pi's plugins"} <= {*out.splitlines()}
    assert all(out.count(f"note: {note}") == 1 for note in permissions.RULE_NOTES.values()) and "eval and debug" in out
    both = {"npm publish": "deny", "git push --force": "deny", "git push": "ask"}
    assert rules_in(rules, ONE) == rules_in(rules, KILO) == both
    assert policies(rules) == POLICIES and patterns(rules) == PATTERNS
    package = random_named(rules, PACKAGE)
    text = (rules / package / "index.js").read_text()
    assert "const HOOK = null\n" in text and permissions._own_rules("oh-my-pi", text) == both
    assert recorded(rules) == {
        JSONC: {"deny": ["shell:npm publish *", "shell:git push --force *"], "ask": ["shell:git push *"]},
        OMP_SETTINGS: {"deny": ["npm publish", "npm publish *", "git push --force", "git push --force *"], "ask": ["git push", "git push *"]},
    }
    assert [call for call in omp() if call[1] != "get"] == [["config", "set", "bash.patterns", json.dumps(PATTERNS)], ["plugin", "link", str(rules / package)]]
    before = files(rules)
    for again in ("sync", "check"):
        code, out, _ = run(capsys, again)
        assert files(rules) == before and all(call[1] == "get" for call in omp()) and "added" not in out and "updated" not in out
    assert "ok     The permission rules in each tool's settings are up to date." in out and all(f"note   {note}" in out for note in permissions.RULE_NOTES.values())
    assert package.rpartition("-")[2] not in out


def test_taking_the_rules_out_leaves_everything_as_it_was(rules, omp, capsys):  # noqa: F811
    write(rules / JSONC, '{\n  // mine\n  "model": "x", // and this\n  "policies": [\n    {"action": "tool.use", "resource": "shell:rm *", "effect": "deny"}, // never\n  ],\n}\n')
    write(rules / OMP_SETTINGS, json.dumps({"model": "y", "bash": {"patterns": [{"match": "ls", "approval": "allow"}]}}))
    write(rules / ".kilo/plugins/mine.js", "export default {}\n")
    before = files(rules)
    assert run(capsys, "sync")[0] == 0
    assert patterns(rules) == [*PATTERNS, {"match": "ls", "approval": "allow"}]  # asink's first: the first that fits decides
    name = random_named(rules, PACKAGE).rpartition("/")[2]
    define(rules, NO_HOOKS)
    omp()
    code, out, err = run(capsys, "sync")
    assert (code, err) == (0, "") and files(rules, ".omp/plugins") == before and recorded(rules) == {}
    assert ["plugin", "uninstall", name] in omp() and name not in out
    assert not (rules / ".opencode/plugins").exists() and not (rules / ".omp/asink").exists()
    assert run(capsys, "sync")[1].startswith("Already in sync") and not omp()


def test_with_nothing_of_yours_there_nothing_is_left(synced, omp, capsys):  # noqa: F811
    define(synced, NO_HOOKS)
    assert run(capsys, "sync")[0] == 0
    assert patterns(synced) is None and ["config", "reset", "bash.patterns"] in omp()
    assert set(files(synced, ".omp/plugins")) == {OMP_SETTINGS}  # oh-my-pi's own, which it made


def test_a_changed_kind_and_a_dropped_tool(synced, capsys):
    define(synced, RULES.replace("git push --force", "ls").replace('ask = ["git push"]', 'ask = ["npm ci"]'), tools=["kilo-code", "oh-my-pi"])
    code, out, _ = run(capsys, "sync")
    assert code == 0 and not (synced / ONE).exists() and not (synced / JSONC).exists()
    assert rules_in(synced, KILO) == {"npm publish": "deny", "ls": "deny", "npm ci": "ask"}
    assert patterns(synced) == [*pattern("deny", "npm publish"), *pattern("deny", "ls"), *pattern("ask", "npm ci")]
    assert f"removed rule from ~/{ONE}: ask git push" in out and f"added rule to ~/{OMP_SETTINGS}: ask npm ci" in out


def test_rules_and_hooks_each_have_their_own_plugin(rules, terminal, omp, capsys):  # noqa: F811
    hook = '[hooks.guard]\nevent = "before-tool"\nactions = ["shell"]\nrun = ["python3", ".asink/hooks/guard.py"]\n'  # noqa: F811
    write(rules / ".asink/hooks/guard.py", "print('{}')\n")
    define(rules, hook + RULES)
    assert cli.main(["approve", "--global"]) == 0
    for _ in range(2):
        code, out, err = run(capsys, "sync")
        assert (code, err) == (0, "")
        # Neither list of policies moves the other, or each sync would.
        assert policies(rules) == [{"action": "plugin.use", "resource": str(rules / TWO), "effect": "allow"}, *POLICIES] and run(capsys, "check")[0] == 0
    assert "Already in sync" in out
    assert len(list((rules / ".omp/asink").iterdir())) == len(list((rules / ".omp/plugins/node_modules").iterdir())) == 2
    define(rules, hook)
    assert run(capsys, "sync")[0] == 0 and run(capsys, "check")[0] == 0
    assert policies(rules) == [{"action": "plugin.use", "resource": str(rules / TWO), "effect": "allow"}] and not (rules / ONE).exists()
    assert [path.name.startswith("asink-hooks-") for path in (rules / ".omp/asink").iterdir()] == [True]


def test_hooks_added_after_the_rules_settle_in_one_sync(synced, terminal, capsys):
    write(synced / ".asink/hooks/guard.py", "print('{}')\n")
    define(synced, '[hooks.guard]\nevent = "before-tool"\nactions = ["shell"]\nrun = ["python3", ".asink/hooks/guard.py"]\n' + RULES)
    cli.main(["approve", "--global"])
    assert run(capsys, "sync")[0] == 0 and run(capsys, "check")[0] == 0
    assert policies(synced) == [{"action": "plugin.use", "resource": str(synced / TWO), "effect": "allow"}, *POLICIES]


def test_two_tools_whose_folders_are_one(rules, capsys):
    (rules / ".opencode").mkdir()
    symlink(rules / ".kilo", rules / ".opencode")
    define(rules, RULES, tools=["kilo-code"])  # OpenCode has no rules to put there, so the file is Kilo Code's
    for _ in range(2):
        assert run(capsys, "sync")[0] == 0 and run(capsys, "check")[0] == 0 and (rules / KILO).exists()
    define(rules, NO_HOOKS, tools=["kilo-code"])
    assert run(capsys, "sync")[0] == 0 and run(capsys, "check")[0] == 0 and not (rules / KILO).exists()
    define(rules, RULES, tools=["kilo-code", "opencode"])
    code, _, err = run(capsys, "sync")
    assert code == 1 and "lead to the same file, but each needs rules of its own" in err


# Loosening.


def test_only_someone_at_a_terminal_loosens_a_rule(synced, omp, monkeypatch, capsys):  # noqa: F811
    before = files(synced)
    for no_one in ("by_hand", "ai_mark"):
        with monkeypatch.context() as patch:
            patch.setattr(permissions, no_one, {"by_hand": lambda: False, "ai_mark": lambda: "CLAUDECODE"}[no_one])
            for section, kept in (
                (NO_HOOKS, "left ask git push as it was"), (RULES.replace("deny", "x", 1).replace("x =", "ask =").replace('ask = ["git push"]\n', "", 1), "left deny npm publish as it was"),
            ):
                define(synced, section)
                code, _, err = run(capsys, "sync")
                assert code == 1 and "asink loosens your permission rules only in a terminal" in err and kept in err
                assert files(synced) == before and not [call for call in omp() if call[1] != "get"]
            define(synced, tools=["codex"])
            assert run(capsys, "sync")[0] == 1 and files(synced, ".codex") == before
            define(synced, RULES + '[permissions.more]\ndeny = ["rm"]\n', tools=[*IN_JS, "codex"])  # stricter
            assert run(capsys, "sync")[0] == 0 and rules_in(synced, KILO)["rm"] == "deny" and policy("deny", "rm") in policies(synced) and pattern("deny", "rm")[0] in patterns(synced)
        define(synced)
        assert run(capsys, "sync")[0] == 0 and omp()
        before = files(synced)


# OpenCode 2's policies, where the last that fits decides.


def test_asinks_policies_come_after_yours(rules, omp, capsys):  # noqa: F811
    yours = {"action": "tool.*", "resource": "*", "effect": "allow"}
    write(rules / JSONC, json.dumps({"policies": [yours]}))
    assert run(capsys, "sync")[0] == 0 and policies(rules) == [yours, *POLICIES]
    write(rules / JSONC, json.dumps({"policies": [*POLICIES, yours]}))
    assert f"out of date: ~/{JSONC}" in run(capsys, "check")[1]
    assert run(capsys, "sync")[0] == 0 and policies(rules) == [yours, *POLICIES]
    # OpenCode reads opencode.json after it, so they move there.
    write(rules / JSON, json.dumps({"policies": [yours]}))
    assert run(capsys, "sync")[0] == 0 and policies(rules) == [yours] and policies(rules, JSON) == [yours, *POLICIES]
    assert set(recorded(rules)) == {JSON, OMP_SETTINGS} and run(capsys, "check")[1].count("up to date") and run(capsys, "sync")[1].startswith("Already in sync")


def test_the_same_rule_of_yours_stays_and_asinks_is_added_where_it_holds(rules, omp, capsys):  # noqa: F811
    loose = {"action": "tool.use", "resource": "*", "effect": "allow"}
    write(rules / JSONC, json.dumps({"policies": [POLICIES[0], loose]}))
    write(rules / OMP_SETTINGS, json.dumps({"bash": {"patterns": [{"match": "*", "approval": "allow"}, *PATTERNS[:2]]}}))
    before = files(rules)
    assert run(capsys, "sync")[0] == 0
    assert policies(rules) == [POLICIES[0], loose, *POLICIES] and patterns(rules) == [*PATTERNS, {"match": "*", "approval": "allow"}, *PATTERNS[:2]]
    assert f"~/{JSONC} has rules that look like asink's but aren't in its record, so they're yours, and asink won't remove them: deny npm publish." in run(capsys, "check")[1]
    define(rules, NO_HOOKS)
    assert run(capsys, "sync")[0] == 0
    assert files(rules, ".omp/plugins") == {rel: text if rel != JSONC else files(rules)[JSONC] for rel, text in before.items()} and policies(rules) == [POLICIES[0], loose]


def test_with_the_record_lost_every_rule_is_yours(synced, capsys):
    (synced / RECORD).unlink()
    define(synced, '[permissions.mine]\ndeny = ["npm publish"]\n')
    out = run(capsys, "check")[1]
    for rel in (JSONC, OMP_SETTINGS):
        assert f"~/{rel} has rules that look like asink's but aren't in its record, so they're yours, and asink won't remove them: deny npm publish, deny git push --force, ask git push." in out


def test_a_comment_of_yours_among_the_policies_stays(rules, capsys):
    write(rules / JSONC, '{\n  "policies": [\n    // mine\n  ]\n}\n')
    define(rules)
    assert run(capsys, "sync")[0] == 0 and policies_with_comments(rules) == POLICIES
    define(rules, "")
    assert run(capsys, "sync")[0] == 0 and "// mine" in (rules / JSONC).read_text() and policies_with_comments(rules) == []


@pytest.mark.parametrize("rules_there", [{OMP_SETTINGS: {"ask": ["git push *; x"]}}, {JSONC: {"allow": ["shell:ls *"]}}, {JSONC: {"ask": ["git push *"]}}, {ONE: {"ask": ["git push"]}}])
def test_a_record_that_isnt_as_asink_writes_it_is_an_error(rules, capsys, rules_there):
    write(rules / RECORD, json.dumps({"rules": rules_there}))
    code, _, err = run(capsys, "sync")
    assert code == 1 and "isn't as asink writes it" in err and not (rules / ONE).exists()


# When a plugin isn't as it should be.


@pytest.mark.parametrize("rel, off", [(ONE, "OpenCode"), (KILO, "Kilo Code")])
def test_check_says_that_the_rules_are_off_too(synced, capsys, rel, off):
    path, good = synced / rel, (synced / rel).read_text()
    path.unlink()
    assert f"error  missing: deny npm publish in ~/{rel}" in run(capsys, "check")[1]
    assert permissions.permission_notice(synced).startswith("asink: your permission rules are out of date")
    path.write_text("export default {}\n")
    for command in ("check", "sync"):
        code, *said = run(capsys, command)
        assert code == 1 and f"~/{rel} has no asink header, so asink won't overwrite it, and {off} doesn't have your rules. Rename or delete it" in "".join(said)
    path.write_text(good.replace('"npm publish", ', ""))
    for command in ("check", "sync"):
        code, *said = run(capsys, command)
        assert code == 1 and f"~/{rel} was edited after asink wrote it, so {off} may not have your rules." in "".join(said)
    body = good.partition("\n")[2].replace("// As the tools", "// As those tools")  # from an older asink
    path.write_text(f"{plugins.HEADER}{plugins.fingerprint(body)}\n{body}")
    assert f"error  out of date: ~/{rel}, so {off} may not have your rules" in run(capsys, "check")[1]
    assert run(capsys, "sync")[0] == 0 and path.read_text() == good


def test_check_says_when_scripts_in_oh_my_pi_get_past_the_rules(synced, omp, capsys):  # noqa: F811
    name = random_named(synced, PACKAGE).rpartition("/")[2]
    for harm in (lambda: (synced / ".omp/plugins/node_modules" / name).unlink(), lambda: shutil.rmtree(synced / ".omp/asink"), lambda: (synced / ".omp/plugins/omp-plugins.lock.json").unlink()):
        harm()
        code, out, _ = run(capsys, "check")
        assert code == 1 and f"out of date: ~/{PACKAGE}/index.js, so scripts there may get past your rules" in out and name not in out
        omp()
        assert permissions.permission_notice(synced).startswith("asink: your permission rules are out of date") and not omp()  # as a session starts, with no program run
        assert run(capsys, "sync")[0] == 0 and run(capsys, "sync")[1].startswith("Already in sync") and random_named(synced, PACKAGE).endswith(name)


def test_a_rule_someone_took_out_of_oh_my_pi_comes_back(synced, capsys):
    write(synced / OMP_SETTINGS, json.dumps({"bash": {"patterns": [{"match": "*", "approval": "allow"}, *PATTERNS[2:]]}}))
    assert f"missing: deny npm publish in ~/{OMP_SETTINGS}" in run(capsys, "check")[1]
    assert run(capsys, "sync")[0] == 0 and patterns(synced) == [*PATTERNS, {"match": "*", "approval": "allow"}]


# oh-my-pi's own command.


def test_without_omp_or_if_it_fails_its_an_error_and_the_next_sync_ends_it(rules, omp, monkeypatch, tmp_path, capsys):  # noqa: F811
    write(rules / "omp-fails", "")
    code, out, err = run(capsys, "sync")
    assert code == 1 and "omp config get failed with exit code 1" in err and "secret" not in out + err and not (rules / ONE).exists()  # found before anything is written
    (rules / "omp-fails").unlink()
    path = os.environ["PATH"]
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    assert "there's no omp in the folders on your PATH" in run(capsys, "sync")[2] and "there's no omp" in run(capsys, "check")[1]
    monkeypatch.setenv("PATH", path)
    good = (tmp_path / "bin/omp").read_text()
    (tmp_path / "bin/omp").write_text(good.replace('settings["bash"] = ', "other = "))
    code, _, err = run(capsys, "sync")
    assert code == 1 and "omp config set didn't change oh-my-pi's rules" in err and rules_in(rules, KILO)  # the others are done
    (tmp_path / "bin/omp").write_text(good.replace('"value": patterns', '"value": "x"'))
    assert "omp config get bash.patterns gave something other than a list" in run(capsys, "sync")[2]
    (tmp_path / "bin/omp").write_text(good)
    assert run(capsys, "sync")[0] == 0 and patterns(rules) == PATTERNS


@pytest.mark.parametrize("step", range(1, 12))
def test_a_sync_that_stops_anywhere_is_finished_by_the_next(rules, omp, monkeypatch, capsys, step):  # noqa: F811
    for section in (RULES, NO_HOOKS):
        define(rules, section)
        done = []

        def stops(real):
            def once(*args, **options):
                done.append(1)
                if len(done) == step:
                    raise KeyboardInterrupt
                return real(*args, **options)
            return once
        with monkeypatch.context() as patch:
            for module, name in ((permissions, "_apply"), (plugins, "_apply"), (plugins, "run_omp")):
                patch.setattr(module, name, stops(getattr(module, name)))
            try:
                cli.main(["sync", "--global"])
            except KeyboardInterrupt:
                pass
        assert run(capsys, "sync")[0] == 0
        assert (policies(rules), patterns(rules)) == ((POLICIES, PATTERNS) if section == RULES else (None, None))
        assert (rules / KILO).exists() == (rules / ONE).exists() == (rules / ".omp/asink").exists() == (section == RULES)


# Someone without these tools, and a folder that's moved.


def test_nothing_changes_or_is_looked_at_for_someone_without_these_tools(rules, omp, monkeypatch, capsys):  # noqa: F811
    for rel in (JSONC, JSON, OMP_SETTINGS, ".omp/plugins/omp-plugins.lock.json"):
        write(rules / rel, "not JSON")
    (rules / ".kilo").symlink_to(rules.parent)  # which asink wouldn't follow
    define(rules, tools=["codex"])
    opened, real = [], os.open
    monkeypatch.setattr(os, "open", lambda path, *args, **options: opened.append(str(path)) or real(path, *args, **options))
    before = files(rules, ".codex")
    assert run(capsys, "sync")[::2] == (0, "") and run(capsys, "check")[2] == ""
    assert files(rules, ".codex") == before and not omp() and not [path for path in opened if any(name in path for name in ("opencode", ".kilo", ".omp"))]


def test_a_variable_that_moves_a_tools_folder_is_a_note(synced, monkeypatch, capsys):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(synced / ".config"))  # the usual one
    assert "is set, so" not in run(capsys, "check")[1]
    monkeypatch.setenv("XDG_CONFIG_HOME", str(synced / "other"))
    monkeypatch.setenv("PI_CODING_AGENT_DIR", "/elsewhere")
    out = run(capsys, "check")[1]
    assert "XDG_CONFIG_HOME is set, so OpenCode may use another folder, where it won't see asink's rules in ~/" in out
    assert "PI_CODING_AGENT_DIR is set, so oh-my-pi may use another folder, where it won't see asink's rules in ~/" in out


@pytest.mark.parametrize("tool", IN_JS)
def test_partial_cant_accept_a_gap_in_these_tools(tool):
    with pytest.raises(ValueError, match="has no gap that partial can accept"):
        permissions.parse_permissions(f'[permissions.x]\ndeny = ["git push"]\npartial = ["{tool}"]\n')


def test_an_allow_is_a_note(rules, capsys):
    define(rules, '[permissions.x]\nallow = ["git status"]\n')
    assert run(capsys, "sync")[0] == 0 and not files(rules)
    assert "asink doesn't write allow for OpenCode, Kilo Code and oh-my-pi, so they may still ask about git status." in run(capsys, "check")[1]


# The plugin of OpenCode 1 and Kilo Code, in Node. `wild` and `answer` are how OpenCode 1.19.6 and Kilo Code 7.11.3 match and decide, copied from them.

TRY = """\
import { pathToFileURL } from "node:url"
const { default: plugin } = await import(pathToFileURL(process.argv[1]))
const [asks, denies, given] = process.argv.slice(2).map((text) => JSON.parse(text))
const wild = (str, pattern) => {
  str = str.replaceAll("\\\\", "/")
  let e = pattern.replaceAll("\\\\", "/").replace(/[.+^${}()|[\\]\\\\]/g, "\\\\$&").replace(/\\*/g, ".*").replace(/\\?/g, ".")
  if (e.endsWith(" .*")) e = e.slice(0, -3) + "( .*)?"
  return new RegExp("^" + e + "$", "s").test(str)
}
const flat = (p) => Object.entries(typeof p === "string" ? { "*": p } : p ?? {}).flatMap(([k, v]) => typeof v === "string" ? [[k, "*", v]] : Object.entries(v).map(([a, b]) => [k, a, b]))
const answer = (sets, command) => sets.flatMap(flat).findLast(([k, p]) => wild("bash", k) && wild(command, p))?.[2] ?? "ask"
const S = { allow: 0, ask: 1, deny: 2 }, hooks = await plugin.server({})
const own = (c) => denies.some((r) => wild(c, `${r} *`)) ? 2 : asks.some((r) => wild(c, `${r} *`)) ? 1 : 0
const check = async (config, commands) => {
  const was = structuredClone(config), looser = []
  await hooks.config(config)
  for (const c of commands) for (const agent of [undefined, ...Object.keys(was.agent ?? {})]) {
    const sets = (from) => [from.permission, ...(agent ? [from.agent[agent].permission] : [])]
    const want = Math.max(S[answer(sets(was), c)], own(c)), got = S[answer(sets(config), c)]
    if (got < want) looser.push([c, agent, want, got, was])
  }
  return looser
}
"""
RANDOM = TRY + """\
let seed = given
const random = () => (seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648
const pick = (a) => a[Math.floor(random() * a.length)], acts = ["allow", "ask", "deny"]
const pats = ["*", "git *", "git push *", "git push --force *", "git push origin *", "git status *", "* --force", "npm *", "npm publish *", "g?t *", "git push", "ls *", "git p*", "*push*", "git\\\\push *"]
const cmds = ["git", "git push", "git push origin x", "git push --force", "git push a --force", "git status", "gitx", "git pushx", "npm publish", "npm publish y", "npm run x", "npm run xy", "ls", "ls a", "rm a --force", "git push\\nx"]
const rules = () => {
  if (random() < 0.15) return pick([undefined, ...acts])
  const out = {}
  for (const k of ["bas?", "*", "bash", "b*", "bas?*", "edit"]) if (random() < 0.4) out[k] = random() < 0.3 ? pick(acts) : Object.fromEntries(Array.from({ length: 4 }, () => [pick(pats), pick(acts)]))
  return Object.fromEntries(Object.entries(out).sort(() => random() - 0.5))
}
const looser = []
for (let i = 0; i < 4000; i++) looser.push(...await check({ permission: rules(), agent: { a: { permission: rules() }, b: {} } }, cmds))
console.log(JSON.stringify(looser.slice(0, 3)))
"""


def in_js(tmp_path, script, given, asks=("git push", "git", "npm run x"), denies=("git push --force", "npm publish")):
    write(tmp_path / "rules.mjs", plugins.render("opencode-rules.js", ASK=list(asks), DENY=list(denies)))
    command = [NODE, "--input-type=module", "-e", script, str(tmp_path / "rules.mjs"), *map(json.dumps, (asks, denies, given))]
    ran = subprocess.run(command, capture_output=True, text=True, timeout=60)
    assert ran.returncode == 0, ran.stderr
    return json.loads(ran.stdout)


@in_node
@pytest.mark.parametrize("seed", [1, 2, 3])
def test_no_settings_make_a_rule_looser(tmp_path, seed):
    assert in_js(tmp_path, RANDOM, seed) == []


@in_node
@pytest.mark.parametrize("config", [
    {}, {"permission": "allow"}, {"permission": {"bash": "allow"}}, {"permission": {"bash": {"git push --force *": "allow", "*": "allow"}}},
    # A key that asink's own would otherwise take, and then keep its place before what comes after it.
    {"permission": {"bas?": "allow", "bash": "allow"}}, {"permission": {"bas?": "allow", "bas?*": "allow", "*": "allow"}},
    {"agent": {"build": {"permission": {"bas?": {"x": "allow"}, "bash": "allow"}}, "general": {"permission": "allow"}, "mine": {}}},
])
def test_settings_a_project_could_have(tmp_path, config):
    assert in_js(tmp_path, TRY + 'console.log(JSON.stringify(await check(given, ["git push", "git push x", "git push --force", "npm publish", "ls"])))', config) == []


@in_node
def test_what_no_rule_covers_is_as_it_was(tmp_path):
    script = TRY + 'await hooks.config(given); console.log(JSON.stringify(["ls", "rm x", "gitx", "npm"].map((c) => answer([given.permission], c))))'
    assert in_js(tmp_path, script, {"permission": {"bash": {"*": "allow", "rm *": "deny"}}}) == ["allow", "deny", "allow", "allow"]


@in_node
def test_always_means_once_for_a_command_a_rule_covers(tmp_path):
    script = TRY + """
const said = []
for (const [type, permission, always] of given) {
  const event = { type, properties: { permission, always } }
  await hooks.event({ event })
  said.push(always.length)
}
console.log(JSON.stringify(said))"""
    asked = "permission.asked"
    assert in_js(tmp_path, script, [
        [asked, "bash", ["git push *"]], [asked, "bash", ["ls *", "git *"]], [asked, "bash", ["npm *"]], [asked, "bash", ["ls *"]], [asked, "edit", ["*"]],
        [asked, "bash", ["git push origin *"]],  # part of what the rule covers
    ], asks=["git push"]) == [0, 0, 0, 1, 1, 0]


@in_node
def test_the_plugin_does_nothing_in_opencode_2(tmp_path):
    assert in_js(tmp_path, TRY + "console.log(JSON.stringify([plugin.id, plugin.setup({}) ?? null]))", 0) == ["asink-rules", None]


@in_node
def test_a_file_with_the_rules_holds_just_those_check_reads_in_it(tmp_path):
    rules = {"git push": "ask", "npm run test:unit": "deny", "./a/b.sh --x=y": "deny"}  # noqa: F811
    text = permissions.render_own("opencode", rules)
    assert permissions._own_rules("opencode", text) == rules
    write(tmp_path / "text.mjs", text.replace("export default", "export { ASK, DENY }\nexport default"))
    ran = subprocess.run([NODE, "--input-type=module", "-e", "const m = await import(process.argv[1]); console.log(JSON.stringify([m.ASK, m.DENY]))", (tmp_path / "text.mjs").as_uri()], capture_output=True, text=True)
    assert json.loads(ran.stdout) == [["git push"], ["npm run test:unit", "./a/b.sh --x=y"]]
