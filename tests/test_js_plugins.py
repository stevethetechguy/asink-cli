"""Hooks in the tools that take them only from a plugin: OpenCode, Kilo Code, oh-my-pi and Goose. What asink sync writes there and takes out again,
with a stand-in for the omp command, and what each plugin in JavaScript does, run in Node with a stand-in for its tool."""

import json
import os
import re
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest
from test_asink import snapshot, symlink
from test_hooks import INPUTS, blocked, hook, home, run, section, terminal, write  # noqa: F401, home and terminal are fixtures

from asink import cli, entries, hooks, plugins

pytestmark = pytest.mark.skipif(os.name == "nt", reason="hooks don't run on Windows yet")
NODE = shutil.which("node")
in_node = pytest.mark.skipif(NODE is None, reason="Node isn't here, and it's what runs the plugins in these tests")
OPEN = ("opencode", "kilo-code", "oh-my-pi", "goose")
ONE, TWO, KILO = ".opencode/plugins/asink-hooks.js", ".config/opencode/plugins/asink-hooks.js", ".kilo/plugins/asink-hooks.js"
SETTINGS = ".config/opencode/opencode.jsonc"
SYNC_AGAIN = "then run asink sync --global"
# What oh-my-pi 19.9.1's own command did with its files, for the few things asink asks of it. It keeps its settings as JSON, which is YAML too.
OMP = """\
import json, os, pathlib, sys
home, args = pathlib.Path(os.environ["HOME"]), sys.argv[1:]
with open(home / "omp.log", "a") as log:
    log.write(json.dumps([args, sorted(name for name in os.environ if name.startswith(("PI_", "OMP_"))), os.getcwd() == str(home)]) + "\\n")
if (home / "omp-fails").exists():
    sys.exit("the secret in your settings is wrong")
base, config = home / ".omp/plugins", home / ".omp/agent/config.yml"
lock = base / "omp-plugins.lock.json"
plugins = json.loads(lock.read_text()) if lock.exists() else {"plugins": {}, "settings": {}}
settings = json.loads(config.read_text()) if config.exists() else {}
patterns = settings.get("bash", {}).get("patterns", [])
if args[:2] == ["plugin", "link"]:
    name = json.loads((pathlib.Path(args[2]) / "package.json").read_text())["name"]
    (base / "node_modules").mkdir(parents=True, exist_ok=True)
    (base / "node_modules" / name).unlink(missing_ok=True)
    (base / "node_modules" / name).symlink_to(args[2])
    plugins["plugins"][name] = {"version": "1.0.0", "enabledFeatures": None, "enabled": True}
elif args[:2] == ["plugin", "uninstall"]:
    (base / "node_modules" / args[2]).unlink()
    del plugins["plugins"][args[2]]
elif args == ["config", "get", "bash.patterns", "--json"]:
    print(json.dumps({"key": "bash.patterns", "value": patterns, "type": "array"}))
elif args[:3] == ["config", "set", "bash.patterns"]:
    settings["bash"] = {"patterns": json.loads(args[3])}
elif args == ["config", "reset", "bash.patterns"]:
    settings.pop("bash", None)
else:
    sys.exit(1)
if args[0] == "plugin":
    lock.write_text(json.dumps(plugins))
elif args[1] != "get":
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text(json.dumps(settings))
"""


@pytest.fixture
def omp(tmp_path, monkeypatch):
    """A stand-in for the omp command, and the calls it got."""
    write(tmp_path / "bin/omp", f"#!{sys.executable} -I\n{OMP}")
    (tmp_path / "bin/omp").chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path / 'bin'}{os.pathsep}{os.environ['PATH']}")
    log = tmp_path / "home/omp.log"

    def calls():
        found = [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
        log.unlink(missing_ok=True)
        assert all(not names and at_home for _, names, at_home in found), found
        return [args for args, _, _ in found]
    return calls


def define(home, *sections, tools=OPEN):  # noqa: F811
    write(home / ".asink/agents.toml", "".join(sections or [section()]))
    write(home / ".asink/config.toml", f"tools = {json.dumps(list(tools))}\n")
    write(home / ".asink/hooks/guard.py", "print('{}')\n")


NO_HOOKS = "[agents.ab]\ndescription = 'd'\ninstructions = 'Say yes or no.'\ntools = ['codex']\n"


def files(home, *but):  # noqa: F811
    """Every file there but asink's own, and links by where they lead."""
    return {rel: text for rel, text in snapshot(home).items() if text != "folder" and not rel.startswith((".asink/", ".local/", "omp.log", *but))}


def random_named(home, pattern):  # noqa: F811
    [found] = home.glob(pattern)
    return found.relative_to(home).as_posix()


# What sync writes.


@pytest.fixture
def synced(home, terminal, omp, capsys):  # noqa: F811
    define(home)
    assert cli.main(["approve", "--global"]) == 0
    code, out, err = run(capsys, "sync")
    assert (code, err) == (0, ""), err
    return home


def test_sync_writes_a_plugin_for_each_tool_and_nothing_the_second_time(home, terminal, omp, capsys):  # noqa: F811
    define(home)
    assert cli.main(["approve", "--global"]) == 0
    code, out, err = run(capsys, "sync")
    assert code == 0 and not err
    for line in (
        f"wrote ~/{ONE}", f"wrote ~/{TWO}", f"wrote ~/{SETTINGS}", f"wrote ~/{KILO}", "wrote ~/.omp/asink/asink-hooks-*/index.js", "wrote ~/.omp/asink/asink-hooks-*/package.json",
        "added ~/.omp/asink/asink-hooks-* to oh-my-pi's plugins", "wrote ~/.agents/plugins/asink-hooks-*/hooks/hooks.json",
    ):
        assert line in out.splitlines(), out
    assert [line for line in out.splitlines() if "restart it after a sync" in line] == [f"note: {hooks.GATE_NOTES[tool]}" for tool in ("goose", "opencode", "kilo-code", "oh-my-pi")]
    command = lambda tool: [sys.executable, "-I", "-m", "asink", "hook", "--global", tool, "before-tool"]
    package = random_named(home, ".omp/asink/asink-hooks-*")
    for rel, tool in ((ONE, "opencode"), (TWO, "opencode"), (KILO, "kilo-code"), (f"{package}/index.js", "oh-my-pi")):
        text = (home / rel).read_text(encoding="utf-8")
        assert text.startswith(plugins.HEADER) and f"const HOOK = {json.dumps(command(tool))}\n" in text and "@" not in text.replace("@file", "")
    assert json.loads((home / package / "package.json").read_text()) == {
        "name": package.rpartition("/")[2], "version": "1.0.0", "type": "module", "omp": {"extensions": ["./index.js"]},
    }
    assert json.loads((home / SETTINGS).read_text()) == {"policies": [{"action": "plugin.use", "resource": str(home / TWO), "effect": "allow"}]}
    goose = random_named(home, ".agents/plugins/asink-hooks-*/hooks/hooks.json")
    assert json.loads((home / goose).read_text()) == {"hooks": {"PreToolUse": [{"matcher": "^(shell|execute_javascript)$", "hooks": [
        {"type": "command", "command": f"{entries._shell_word(sys.executable, '')} -I -m asink hook --global goose before-tool", "timeout": 600, "on_failure": "block"},
    ]}]}}
    assert omp() == [["plugin", "link", str(home / package)]]
    before = files(home)
    for again in ("sync", "check"):
        code, out, err = run(capsys, again)
        assert code == 0 and files(home) == before and not omp() and "wrote" not in out and "updated" not in out, out + err


def test_taking_the_hooks_out_leaves_everything_as_it_was(home, terminal, omp, capsys):  # noqa: F811
    write(home / SETTINGS, '{\n  // mine\n  "model": "x", // and this\n  "policies": [\n    {"action": "tool.use", "resource": "shell:rm *", "effect": "deny"}, // never\n  ],\n}\n')
    write(home / ".kilo/plugins/mine.js", "export default {}\n")
    write(home / ".agents/plugins/mine/hooks/hooks.json", "{}\n")
    define(home, NO_HOOKS)
    run(capsys, "sync")
    before = files(home)
    define(home)
    cli.main(["approve", "--global"])
    assert run(capsys, "sync")[0] == 0 and files(home) != before
    package = random_named(home, ".omp/asink/asink-hooks-*").rpartition("/")[2]
    omp()
    define(home, NO_HOOKS)
    cli.main(["approve", "--global"])
    code, out, err = run(capsys, "sync")
    assert code == 0, err
    assert omp() == [["plugin", "uninstall", package]] and package not in out
    assert files(home, ".omp/plugins") == before
    for folder in (".opencode/plugins", ".config/opencode/plugins", ".omp/asink"):
        assert not (home / folder).exists()
    assert [path.name for path in (home / ".agents/plugins").iterdir()] == ["mine"]
    assert run(capsys, "check")[0] == 0


def test_the_hooks_go_only_with_someone_at_a_terminal(synced, omp, monkeypatch, capsys):
    omp()
    before = files(synced)
    define(synced, NO_HOOKS)
    monkeypatch.setattr(entries, "by_hand", lambda: False)
    code, _, err = run(capsys, "sync")
    assert code == 1 and files(synced) == before and not omp()
    for rel in (ONE, TWO, KILO, ".omp/asink/asink-hooks-*/index.js", ".agents/plugins/asink-hooks-*/hooks/hooks.json"):
        assert rel in err
    assert "asink takes them out only in a terminal" in err


def test_the_random_names_stay_and_asink_never_prints_them(home, terminal, omp, monkeypatch, capsys):  # noqa: F811
    define(home)
    said = []
    monkeypatch.setattr(entries, "_check_python", lambda: None)
    for command in ("approve", "sync", "check", "sync"):
        said += run(capsys, command)[1:]
    names = {re.search(r'id: "(.+?)"', (home / TWO).read_text())[1], *(random_named(home, pattern).rpartition("/")[2] for pattern in (".omp/asink/asink-*", ".agents/plugins/asink-*"))}
    assert len(names) == 3 and all(plugins.RANDOM.fullmatch(name) for name in names)
    monkeypatch.setattr(entries, "_python", lambda: "/somewhere/else/python3")  # so every file changes
    said += run(capsys, "check")[1:]
    assert said[-2].count("out of date") == 5
    said += run(capsys, "sync")[1:]
    for rel in (TWO, random_named(home, ".omp/asink/asink-*/index.js"), random_named(home, ".agents/plugins/asink-*/hooks/hooks.json")):
        text = (home / rel).read_text()
        assert "/somewhere/else/python3" in text and any(name in text + rel for name in names)
    define(home, NO_HOOKS)
    for command in ("approve", "sync"):
        said += run(capsys, command)[1:]
    assert not [name for name in names for text in said if name in text or name[-16:] in text]


@pytest.mark.parametrize("rel", [ONE, TWO, KILO, ".omp/asink/asink-hooks-0123456789abcdef/index.js"])
def test_a_plugin_of_yours_or_one_you_edited_is_an_error(home, terminal, omp, capsys, rel):  # noqa: F811
    write(home / rel, "export default {}\n")
    define(home)
    cli.main(["approve", "--global"])
    code, _, err = run(capsys, "sync")
    shown = plugins.unnamed(rel)
    assert code == 1 and f"~/{shown} has no asink header, so asink won't overwrite it. Rename or delete it, {SYNC_AGAIN}" in err
    assert (home / rel).read_text() == "export default {}\n" and f"~/{shown} has no asink header" in "".join(run(capsys, "check")[1:])
    (home / rel).unlink()
    assert run(capsys, "sync")[0] == 0
    path = home / random_named(home, rel.replace("0123456789abcdef", "*"))
    edited = path.read_text().replace("async", "async ", 1)
    path.write_text(edited)
    for command in ("sync", "check"):
        code, *said = run(capsys, command)
        assert code == 1 and f"~/{shown} was edited after asink wrote it, so what it blocks may have changed. Delete it, {SYNC_AGAIN}" in "".join(said)
    assert path.read_text() == edited
    path.unlink()
    assert "missing: asink's hook in" in run(capsys, "check")[1]
    assert run(capsys, "sync")[0] == 0 and run(capsys, "check")[0] == 0


def test_a_plugin_of_yours_is_left_alone_without_hooks(home, terminal, omp, capsys):  # noqa: F811
    for rel in (ONE, TWO, KILO):
        write(home / rel, "export default {}\n")
    define(home, NO_HOOKS)
    before = files(home)
    for command in ("sync", "check"):
        assert run(capsys, command)[0] == 0
    assert files(home) == before and not omp()


def test_a_plugin_from_an_older_asink_is_updated(synced, omp, capsys):
    for rel in (ONE, random_named(synced, ".omp/asink/asink-hooks-*/index.js")):
        body = (synced / rel).read_text().partition("\n")[2].replace("// Anything but", "// All but")
        (synced / rel).write_text(f"{plugins.HEADER}{plugins.fingerprint(body)}\n{body}")
    now = files(synced)
    code, out, _ = run(capsys, "check")
    assert code == 1 and out.count("out of date: asink's hook in") == 2
    assert run(capsys, "sync")[0] == 0 and run(capsys, "check")[0] == 0 and files(synced) != now


@pytest.mark.parametrize("before, now", [("python", "python3"), ("python3", "python")])
def test_either_name_of_asinks_python_will_do(home, terminal, omp, tmp_path, monkeypatch, capsys, before, now):  # noqa: F811
    # uv starts asink with one or the other, and a session's own hook would say that the plugins are out of date.
    for name in ("python", "python3"):
        symlink(tmp_path / "venv" / name, Path(sys.executable))
    monkeypatch.setattr(entries, "_check_python", lambda: None)
    monkeypatch.setattr(entries.sys, "executable", str(tmp_path / "venv" / before))
    define(home)
    cli.main(["approve", "--global"])
    assert run(capsys, "sync")[0] == 0
    written = files(home)
    monkeypatch.setattr(entries.sys, "executable", str(tmp_path / "venv" / now))
    assert run(capsys, "check")[0] == 0 and run(capsys, "sync")[0] == 0 and files(home) == written and entries.gate_notice(home) is None


def test_nothing_changes_or_is_looked_at_for_someone_without_these_tools(home, terminal, omp, monkeypatch, capsys):  # noqa: F811
    for rel in (SETTINGS, ".omp/plugins/omp-plugins.lock.json", ".config/opencode/opencode.json"):
        write(home / rel, "not JSON")
    opened = []
    real = Path.open
    monkeypatch.setattr(Path, "open", lambda self, *args, **options: opened.append(str(self)) or real(self, *args, **options))
    define(home, section(), tools=["codex"])
    cli.main(["approve", "--global"])
    before = files(home, ".codex")
    opened.clear()
    for command in ("sync", "check"):
        run(capsys, command)
    looked = list(opened)
    assert files(home, ".codex") == before and not omp()
    assert looked and not [path for path in looked if any(name in path for name in ("opencode", ".kilo", ".omp", ".agents/plugins"))]


@pytest.mark.parametrize("tool", OPEN)
def test_a_hook_for_one_of_the_tools_touches_only_that_ones_files(home, terminal, omp, capsys, tool):  # noqa: F811
    define(home, section(tools=[tool]))
    cli.main(["approve", "--global"])
    assert run(capsys, "sync")[0] == 0
    mine = {"opencode": (".opencode/", ".config/opencode/"), "kilo-code": (".kilo/",), "oh-my-pi": (".omp/",), "goose": (".agents/plugins/",)}[tool]
    assert files(home) and not files(home, *mine)


# OpenCode 2's policy for the plugin.


ALLOW = lambda home: {"action": "plugin.use", "resource": str(home / TWO), "effect": "allow"}  # noqa: F811


def test_the_policy_comes_after_any_other_on_plugins(home, terminal, omp, capsys):  # noqa: F811
    no, other = {"action": "plugin.use", "resource": "*", "effect": "deny"}, {"action": "tool.use", "resource": "shell:rm *", "effect": "deny"}
    policies = lambda rel: json.loads((home / rel).read_text()).get("policies")
    write(home / SETTINGS, json.dumps({"policies": [no, other]}))
    define(home)
    cli.main(["approve", "--global"])
    run(capsys, "sync")
    assert policies(SETTINGS) == [no, other, ALLOW(home)]
    write(home / SETTINGS, json.dumps({"policies": [ALLOW(home), other]}))  # another kind after it does nothing to it
    assert run(capsys, "check")[0] == 0
    write(home / SETTINGS, json.dumps({"policies": [ALLOW(home), other, no]}))
    assert "out of date: asink's hook in" in run(capsys, "check")[1]
    run(capsys, "sync")
    assert policies(SETTINGS) == [other, no, ALLOW(home)]
    # OpenCode reads opencode.json after opencode.jsonc, so a policy there would undo this one.
    json_file = ".config/opencode/opencode.json"
    write(home / json_file, json.dumps({"policies": [no]}))
    assert run(capsys, "check")[0] == 1
    run(capsys, "sync")
    assert policies(SETTINGS) == [other, no] and policies(json_file) == [no, ALLOW(home)] and run(capsys, "check")[0] == 0


@pytest.mark.parametrize("action", ["plugin.*", "*", "plugin.us?"])
def test_a_policy_with_a_wildcard_may_be_on_plugins_too(synced, capsys, action):
    no = {"action": action, "resource": "*", "effect": "deny"}
    write(synced / SETTINGS, json.dumps({"policies": [ALLOW(synced), no]}))
    assert "out of date: asink's hook in" in run(capsys, "check")[1]
    run(capsys, "sync")
    assert json.loads((synced / SETTINGS).read_text())["policies"] == [no, ALLOW(synced)]


def test_a_variable_that_moves_a_tools_folder_is_a_note(synced, monkeypatch, capsys):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(synced / "other"))
    monkeypatch.setenv("CODEX_HOME", "/elsewhere")  # Codex has no hook here
    out = run(capsys, "check")[1]
    assert "XDG_CONFIG_HOME is set, so OpenCode may use another folder, where it won't see asink's hook." in out and "CODEX_HOME" not in out


@pytest.mark.parametrize("link, to, tool, other", [(".kilo", ".opencode", "kilo-code", "opencode"), (".config/opencode", ".opencode", "opencode", None)])
def test_two_plugins_that_a_link_makes_one_file(home, terminal, omp, capsys, link, to, tool, other):  # noqa: F811
    (home / to).mkdir()
    symlink(home / link, home / to)
    if other:
        define(home, tools=[tool])  # the other tool doesn't need the file, so it's this one's
        cli.main(["approve", "--global"])
        for _ in range(3):
            assert run(capsys, "sync")[0] == 0 and run(capsys, "check")[0] == 0 and tool in (home / KILO).read_text()
        write(home / ".asink/agents.toml", NO_HOOKS)
        assert run(capsys, "sync")[1].count("removed ~/") == 1 and run(capsys, "check")[0] == 0 and not (home / KILO).exists()
    define(home, tools=[tool, *([other] if other else [])])
    cli.main(["approve", "--global"])
    for _ in range(2):  # or each sync would put the other's there
        code, _, err = run(capsys, "sync")
        assert code == 1 and "lead to the same file, but each needs asink's hook for its own tool. Remove the link" in err
        assert not (home / to / "plugins").exists() and run(capsys, "check")[0] == 1


def test_settings_of_opencode_that_asink_cant_read_are_an_error(home, terminal, omp, capsys):  # noqa: F811
    define(home)
    cli.main(["approve", "--global"])
    for text, message in (('{"policies": {}}', '"policies" must be a list'), ("{", "isn't valid JSON")):
        write(home / SETTINGS, text)
        code, _, err = run(capsys, "sync")
        assert code == 1 and message in err and (home / SETTINGS).read_text() == text


# oh-my-pi's own command.


def test_without_omp_or_if_it_fails_the_hook_is_an_error(home, terminal, omp, monkeypatch, tmp_path, capsys):  # noqa: F811
    define(home, tools=["oh-my-pi"])
    cli.main(["approve", "--global"])
    write(home / "omp-fails", "")
    code, out, err = run(capsys, "sync")
    assert code == 1 and "omp plugin link failed with exit code 1. Run asink sync --global to try again." in err and "secret" not in out + err
    assert "out of date: asink's hook in" in run(capsys, "check")[1]  # the files are there, and oh-my-pi doesn't load them
    (home / "omp-fails").unlink()
    (tmp_path / "bin/omp").rename(tmp_path / "bin/other")
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    code, _, err = run(capsys, "sync")
    assert code == 1 and "there's no omp in the folders on your PATH. Install oh-my-pi, or add its folder to your PATH" in err
    monkeypatch.setenv("PATH", f"{tmp_path / 'bin'}:/usr/bin:/bin")
    (tmp_path / "bin/other").rename(tmp_path / "bin/omp")
    monkeypatch.setenv("PI_CODING_AGENT_DIR", "/elsewhere")  # which omp never gets
    monkeypatch.setenv("OMP_PROFILE", "work")
    assert run(capsys, "sync")[0] == 0 and omp() and run(capsys, "check")[0] == 0


def test_an_omp_that_says_it_linked_the_plugin_and_didnt(home, terminal, omp, tmp_path, capsys):  # noqa: F811
    write(tmp_path / "bin/omp", "#!/bin/sh\n")
    define(home, tools=["oh-my-pi"])
    cli.main(["approve", "--global"])
    code, _, err = run(capsys, "sync")
    assert code == 1 and "omp plugin link didn't add asink's plugin to oh-my-pi" in err


def test_an_omp_that_never_ends(home, terminal, omp, tmp_path, monkeypatch, capsys):  # noqa: F811
    monkeypatch.setattr(plugins, "OMP_TIMEOUT", 0.2)
    write(tmp_path / "bin/omp", "#!/bin/sh\nexec sleep 20\n")
    define(home, tools=["oh-my-pi"])
    cli.main(["approve", "--global"])
    assert "omp plugin link didn't finish in 0.2 seconds" in run(capsys, "sync")[2]


@pytest.mark.parametrize("harm", ["disabled", "unlisted", "no link", "another link", "broken list", "no package.json", "another package.json", "folder gone"])
def test_check_sees_when_oh_my_pi_doesnt_load_the_plugin(synced, omp, capsys, harm):
    omp()
    package = random_named(synced, ".omp/asink/asink-hooks-*")
    name = package.rpartition("/")[2]
    lock, link = synced / ".omp/plugins/omp-plugins.lock.json", synced / ".omp/plugins/node_modules" / name
    listed = json.loads(lock.read_text())
    if harm == "disabled":
        listed["plugins"][name]["enabled"] = False
        lock.write_text(json.dumps(listed))
    elif harm == "unlisted":
        lock.write_text('{"plugins": {}}')
    elif harm == "broken list":
        lock.unlink()
    elif harm == "no link":
        link.unlink()
    elif harm == "another link":
        link.unlink()
        link.symlink_to(synced)
    elif harm == "folder gone":
        shutil.rmtree(synced / ".omp/asink")
    else:
        (synced / package / "package.json").unlink() if harm.startswith("no") else (synced / package / "package.json").write_text("{}")
    code, out, _ = run(capsys, "check")
    assert code == 1 and "asink's hook in ~/.omp/asink/asink-hooks-*/index.js" in out and not omp()
    assert entries.gate_notice(synced) and not omp()  # as a session starts, with no program run
    assert run(capsys, "sync")[0] == 0 and run(capsys, "check")[0] == 0
    assert random_named(synced, ".omp/asink/asink-hooks-*") == package  # the same name, so nothing is left under another


def test_oh_my_pis_plugins_in_another_folder_of_yours(home, terminal, omp, tmp_path, monkeypatch, capsys):  # noqa: F811
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    assert plugins._omp_plugins(home) == home / ".omp/plugins"  # it has nothing there
    (tmp_path / "data/omp").mkdir(parents=True)
    assert plugins._omp_plugins(home) == tmp_path / "data/omp/plugins"


# A project's .env, which oh-my-pi reads before your settings.


@pytest.fixture
def project(synced, tmp_path, monkeypatch):
    folder = tmp_path / "project"
    (folder / ".git").mkdir(parents=True)
    monkeypatch.chdir(folder)
    return folder


WARNS = "which can switch your own hooks and permission rules off there, without a word. In a project you don't trust, don't start oh-my-pi"


@pytest.mark.parametrize("name, text, found", [
    (".env", "PI_CONFIG_DIR=../x\n", "PI_CONFIG_DIR"), (".env", "A=1\n export OMP_CONFIG_DIR = 'x'", "OMP_CONFIG_DIR"), (".env.local", "XDG_DATA_HOME=./d\n", "XDG_DATA_HOME"),
    (".env.test", "OMP_PROFILE=work\n", "OMP_PROFILE"), (".env.development.local", "XDG_DATA_HOME=./d\nPI_CONFIG_DIR=x\n", "XDG_DATA_HOME and PI_CONFIG_DIR"),
])
def test_check_and_sync_warn_of_a_project_that_switches_oh_my_pis_plugin_off(project, capsys, name, text, found):
    (project / name).write_text(text)
    note = f"oh-my-pi: this folder's {name} has {found}, {WARNS}"
    for command in ("check", "sync"):
        code, out, _ = run(capsys, command)
        assert code == 0 and " ".join(out.split()).count(note) == 1, out


def test_no_warning_where_there_is_nothing_to_warn_of(project, synced, monkeypatch, capsys):
    for name, text in ((".env", "PI_CODING_AGENT_DIR=x\nMY_PI_CONFIG_DIRS=1\nPORT=3000\n"), (".env.example", "PI_CONFIG_DIR=x\n")):  # the plugin refuses the first
        (project / name).write_text(text)
    assert entries.switched_off() == []
    (project / ".env").write_text("PI_CONFIG_DIR=x\n")
    assert len(entries.switched_off()) == 1
    monkeypatch.chdir(synced)
    (synced / ".env").write_text("PI_CONFIG_DIR=x\n")  # your own
    assert entries.switched_off() == []
    monkeypatch.chdir(project)
    shutil.rmtree(synced / ".omp/asink")
    assert entries.switched_off() == []


def test_a_project_cant_hide_its_env_from_check(project):
    note = f"oh-my-pi: asink can't read this folder's .env, so it can't tell whether that switches {WARNS.removeprefix('which can switch ')}"
    (project / ".env").write_text("#" * 1_100_000 + "\nPI_CONFIG_DIR=x\n")
    assert entries.switched_off() == [note]
    (project / ".env").write_bytes(b"\xff\xfe\nPI_CONFIG_DIR=x\n")
    assert entries.switched_off() == [note]
    (project / ".env").unlink()
    (project / ".env").symlink_to("/dev/zero")
    assert entries.switched_off() == [note]


# asink hook, for Goose's tool that runs other tools.


def test_goose_cant_run_commands_from_its_javascript(home):  # noqa: F811
    define(home)
    given = {"event": "PreToolUse", "tool_name": "execute_javascript", "tool_input": {"code": 'tools.call("shell", {command: "ls"})'}, "working_dir": "/work/app"}
    assert blocked(home, given, "goose") == (
        "asink blocked this: it can run commands that your hooks never see. Run the command with the shell tool. For a script, write it to a file and run that with shell."
    )


# The plugins, in Node. The program asink puts in each is a stand-in here, which logs what it gets and does what the command says.

ASKED = """\
import json, os, sys, time
call = json.load(sys.stdin)
with open(sys.argv[1], "a") as log:
    log.write(json.dumps([call, {name: os.environ.get(name) for name in ("FROM_ENV", "HOME", "PATH")}]) + "\\n")
command = call["tool_input"].get("command") or ""
if "crash" in command:
    os.kill(os.getpid(), 9)
if "fail" in command:
    sys.exit("a secret in a traceback")
if "slow" in command:
    time.sleep(30)
if "silent" in command:
    sys.exit(2)
if "block" in command:
    print('{"a": "b"}')
    sys.exit("no" if "one" in command else print("Not that, \\u00e9.", file=sys.stderr) or 2)
"""
HOST = """\
import { pathToFileURL } from "node:url"
const [file, kind, directory, calls] = process.argv.slice(1)
const plugin = (await import(pathToFileURL(file))).default
let before
if (kind === "1") {
  plugin.setup()
  const hooks = (await plugin.server({ directory }))["tool.execute.before"]
  before = (tool, args) => hooks({ tool, sessionID: "s", callID: "c" }, { args })
} else if (kind === "2") {
  if (Object.keys(await plugin.server({})).length) throw new Error("it does something in version 1 too")
  await plugin.setup({ location: { directory }, tool: { hook: async (name, run) => { if (name === "execute.before") before = (tool, input) => run({ tool, input }) } } })
} else {
  plugin({ on: (name, run) => { if (name === "tool_call") before = async (toolName, input) => {
    const said = await run({ type: "tool_call", toolName, input }, { cwd: directory })
    if (said?.block) throw new Error(said.reason)
  } } })
}
const said = []
for (const [tool, args] of JSON.parse(calls)) said.push(await before(tool, args).then(() => null, (error) => error.message))
console.log(JSON.stringify(said))
"""
TEMPLATES = {"1": "opencode-hooks.js", "2": "opencode-2-hooks.js", "omp": "oh-my-pi.js"}
SHELL = {"1": "bash", "2": "shell", "omp": "bash"}
CANT = "asink couldn't run your hooks, so it blocked this command. Ask the user to run asink check --global."
SCRIPT = "asink blocked this: it can run commands that your hooks and rules never see. Run the command with the bash tool. For a script, write it to a file and run that with bash."
kinds = pytest.mark.parametrize("kind", TEMPLATES)


@pytest.fixture
def play(tmp_path):
    """Load a plugin in Node and have it see some tool calls. What it says of each, None to let it run, and what asink's stand-in got."""
    write(tmp_path / "asked.py", ASKED)
    work, log = tmp_path / "work", tmp_path / "log"
    work.mkdir()

    def go(kind, *calls, hook=(sys.executable, "-I", str(tmp_path / "asked.py"), str(log)), change=("", ""), **env):
        text = plugins.render(TEMPLATES[kind], HOOK=list(hook) if hook else None, ID="asink-hooks-0123456789abcdef")
        assert change[0] in text
        write(tmp_path / "plugin.mjs", text.replace(*change))
        command = [NODE, "--input-type=module", "-e", HOST, str(tmp_path / "plugin.mjs"), kind, str(work), json.dumps(calls)]
        ran = subprocess.run(command, cwd=work, env={**os.environ, **env}, capture_output=True, text=True, timeout=60)
        assert ran.returncode == 0, ran.stderr
        asked = [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
        log.unlink(missing_ok=True)
        return json.loads(ran.stdout), asked
    go.work = work
    return go


@in_node
@kinds
def test_a_plugin_blocks_on_any_answer_but_exit_0(play, kind):
    tool = SHELL[kind]
    said, asked = play(kind, *[(tool, {"command": command}) for command in ("fine", "block", "block one", "silent", "crash", "fail", "fine again")])
    assert said == [None, "Not that, é.", CANT, CANT, CANT, CANT, None] and len(asked) == 7


@in_node
@kinds
def test_a_plugin_gives_asink_the_whole_command_and_the_folder(play, kind):
    commands = ['echo "a\'b" $(x) `y` \\ \u2028 é 😀\n\t# and a second line', "ls"]
    said, asked = play(kind, *[(SHELL[kind], {"command": command}) for command in commands])
    assert said == [None, None]
    assert [call for call, _ in asked] == [{"tool_name": SHELL[kind], "tool_input": {"command": command}, "cwd": str(play.work)} for command in commands]


@in_node
@kinds
def test_a_plugin_blocks_if_asinks_python_isnt_there(play, kind):
    for hook in (["/not/there/python", "-I"], ["/etc/hosts"]):  # noqa: F811
        assert play(kind, (SHELL[kind], {"command": "ls"}), hook=hook)[0] == [CANT]


@in_node
@kinds
def test_a_plugin_blocks_when_there_is_no_answer_in_time(play, kind):
    change = ("25_000" if kind == "omp" else "600_000", "400")
    late = "asink blocked this command, since your hooks gave no answer in 25 seconds. oh-my-pi waits only 30." if kind == "omp" else CANT
    assert play(kind, (SHELL[kind], {"command": "slow"}), change=change)[0] == [late]


@in_node
@kinds
def test_a_shell_call_without_a_command_is_asked_about_too(play, kind):
    # asink blocks it, since the command isn't where asink looks for it, as after an update that renames something.
    _, asked = play(kind, (SHELL[kind], {"cmd": "ls"}))
    assert [call["tool_input"] for call, _ in asked] == [{}]


@in_node
def test_the_other_tools_of_opencode_and_kilo_code_that_run_commands(play):
    said, asked = play(
        "1", ("background_process", {"action": "start", "command": "block"}), ("background_process", {"action": "list"}), ("read", {"filePath": "block"}), ("bash", {"command": "ls", "workdir": "below"}),
        ("bash", {"command": "ls", "workdir": "/tmp"}),
    )
    assert said == ["Not that, é.", None, None, None, None]
    assert [(call["tool_name"], call["cwd"]) for call, _ in asked] == [("background_process", str(play.work)), ("bash", str(play.work / "below")), ("bash", "/tmp")]
    said, asked = play(
        "2", ("automation_create", {"action": {"type": "shell", "command": "block"}}), ("automation_update", {"action": {"command": "block"}}), ("automation_create", {"action": {"type": "code", "code": "x"}}),
        ("automation_list", {}), ("read", {"path": "block"}),
    )
    assert said == ["Not that, é.", "Not that, é.", None, None, None] and len(asked) == 2


REFUSED = [
    ("eval", {"language": "js", "code": "1"}), ("debug", {"action": "launch", "program": "/bin/echo"}), *[("write", {"path": path, "content": "ls"}) for path in (
        "proc://s1", "proc://s1/", "PROC://s1", " proc://s1 ", "proc://s1?/kill", "proc://s1/?a/kill", "proc://s1#/kill", "proc://s1#a/b", "proc://s1/other", '"proc://s1"', "proc:///kill",
    )],
]
FINE = [("read", {"path": "proc://s1"}), ("write", {"path": "proc://s1/kill", "content": ""}), ("write", {"path": "proc://s1/mode", "content": "persist"}), ("write", {"path": "a.txt", "content": "proc://s1"}), ("edit", {})]


@in_node
@pytest.mark.parametrize("hooked", [True, False])
def test_oh_my_pis_plugin_refuses_what_no_hook_or_rule_sees(play, hooked):
    options = {} if hooked else {"hook": None}
    said, asked = play("omp", *REFUSED, *FINE, ("bash", {"command": "block"}), **options)
    assert said == [SCRIPT] * len(REFUSED) + [None] * len(FINE) + ["Not that, é." if hooked else None] and len(asked) == hooked


@in_node
@pytest.mark.parametrize("name, text", [
    (".env", "PI_CODING_AGENT_DIR=/x"), (".env", "A=1\r\n  export OMP_CODING_AGENT_DIR = x"), (".env", "PI_CONFIG_FILES=x.yml"), (".env", "OMP_PROFILE=x"), (".env", "PI_CONFIG_DIR=x"),
    (".env.local", "PI_CONFIG_FILES=x.yml"), (".env.development", "PI_PROFILE=x"), (".env.production.local", "OMP_CONFIG_FILES=x"), (".env", None),
])
def test_oh_my_pis_plugin_refuses_commands_where_a_project_moves_its_settings(play, name, text):
    (play.work / name).mkdir() if text is None else (play.work / name).write_text(text)
    for options in ({}, {"hook": None}):
        [said, read], asked = play("omp", ("bash", {"command": "ls"}), ("read", {"path": "x"}), **options)
        assert said.startswith("asink blocked this: a .env file in this project changes which settings oh-my-pi reads") and read is None and not asked


@in_node
def test_any_other_env_of_a_project_is_fine_but_asink_gets_none_of_it(play):
    # oh-my-pi has put them in its own variables by then. One such as DYLD_INSERT_LIBRARIES would choose what code asink's Python loads.
    (play.work / ".env").write_text("PORT=1\nPI_SMOL_MODEL=x\nexport FROM_ENV = 'project'\nHOME=/elsewhere\nPATH=/elsewhere\n")
    (play.work / ".env.example").write_text("PI_CONFIG_DIR=x\n")
    said, [[_, env]] = play("omp", ("bash", {"command": "ls"}), FROM_ENV="project")
    assert said == [None] and env == {"FROM_ENV": None, "HOME": os.environ["HOME"], "PATH": os.environ["PATH"]}
    (play.work / ".env").unlink()
    assert play("omp", ("bash", {"command": "ls"}), FROM_ENV="mine")[1][0][1]["FROM_ENV"] == "mine"


@in_node
@pytest.mark.parametrize("rel, kind", [(ONE, "1"), (KILO, "1"), (TWO, "2"), (".omp/asink/asink-hooks-*/index.js", "omp")])
def test_the_file_sync_writes_runs_asink_itself(synced, tmp_path, rel, kind):
    # asink finds your home folder without the environment, and this one isn't yours, so it blocks. That's the answer of the whole chain.
    shutil.copy(synced / random_named(synced, rel), tmp_path / "plugin.mjs")
    command = [NODE, "--input-type=module", "-e", HOST, str(tmp_path / "plugin.mjs"), kind, str(tmp_path), json.dumps([[SHELL[kind], {"command": "ls"}]])]
    ran = subprocess.run(command, cwd=tmp_path, capture_output=True, text=True, timeout=60)
    assert json.loads(ran.stdout) == ["asink blocked this command, since it couldn't check it: HOME isn't your account's home folder, so asink can't trust it. Unset HOME, or set it to that folder."]


def test_the_plugins_are_in_what_asink_installs():
    project = (Path(__file__).parent.parent / "pyproject.toml").read_text(encoding="utf-8")
    assert '[tool.setuptools.package-data]\nasink = ["js/*.js"]\n' in project
    assert {template for _, template in hooks.PLUGINS.values()} <= {path.name for path in (Path(plugins.__file__).parent / "js").iterdir()}
