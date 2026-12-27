import json
import os
import re
import shutil

import pytest
from test_asink import (  # noqa: F401, home is a fixture
    agent_with, calls_into, home, run_watch, set_tools, snapshot, symlink, write,
)

from asink import cli, hooks, paths, source
from asink.cli import check, sync
from asink.source import NEWER, Locked, parse_agents

LOCK = ".asink/packages.lock"
TEXT = ".asink/packages/my-agents/agents.toml"
# The package in ARCHITECTURE.md and docs/packages.md.
REVIEWER = """[agents.reviewer]
description = "Reviews code for bugs. Use after making changes."
readonly = true
instructions = '''
Review the changes for bugs and missing tests.
List the worst first.
'''
"""
TESTER = """[agents.tester]
description = "Writes and runs tests. Use when code has no tests."
can = ["read", "edit", "shell"]
instructions = '''
Write tests for the change, then run them.
'''
"""
PLANNER = """[agents.planner]
description = "Plans a change before it's made."
can = ["read"]
instructions = '''
Write the plan. Change nothing.
'''
"""
ABOUT = """tools = ["claude-code", "codex"]

[package]
name = "my-agents"
version = "1.0.0"
description = "The agents I use everywhere."
"""
OWN = agent_with("readonly = true", "mine")
SECTION = '[packages.my-agents]\npath = "../my-agents"\n'


@pytest.fixture
def dev(home, monkeypatch):
    """A folder with a package, my-agents, and a project beside it, shop, which you're in. No AI tool runs the commands."""
    folder = home / "dev"
    package(folder / "my-agents")
    make(folder / "shop")
    monkeypatch.chdir(folder / "shop")
    for mark in hooks.AI_MARKS:
        monkeypatch.delenv(mark, raising=False)
    return folder


def package(folder, *agents, about=ABOUT):
    write(folder / "agents.toml", "\n".join(agents or (REVIEWER, TESTER)))
    if about is not None:
        write(folder / "config.toml", about)
    return folder


def make(root, *tools, own=""):
    write(root / ".asink/agents.toml", own)
    set_tools(root, *(tools or ("claude-code", "gemini-cli")))
    return root


def add_to(path, text):
    write(path, path.read_text(encoding="utf-8") + text)


def swap(path, old, new):
    text = path.read_text(encoding="utf-8")
    assert old in text
    write(path, text.replace(old, new))


def copied(root, *agents, section=SECTION, path="../my-agents", version="1.0.0"):
    """The project as asink add leaves it, before a sync, for tests of what reads it."""
    agents = "\n".join(agents or (REVIEWER, TESTER))
    write(root / ".asink/agents.toml", f"{(root / '.asink/agents.toml').read_text(encoding='utf-8')}\n{section}")
    write(root / TEXT, agents)
    write(root / LOCK, source.lock_text({"my-agents": Locked(path, version, source.text_sum(agents))}))
    return root


def error_of(run, *args):
    with pytest.raises(ValueError) as error:
        run(*args)
    return "\n".join(source.problems_in(error.value))


# Where a package may be: paths.py.


NETWORK = [
    r"\\server\share", "//server/share", r"\/server/share", r"/\server\share", r"\\?\C:\x", r"\\.\pipe\x", "//?/C:/x", "//./pipe/x", r"\??\C:\x", "/??/C:/x", r"\\?\UNC\server\share",
    "C:name", "c:", "C:..\\x",
]


@pytest.mark.parametrize("windows", [False, True])
@pytest.mark.parametrize("path", NETWORK)
def test_a_network_path_is_refused_by_its_text_on_every_system(tmp_path, path, windows):
    # A project is shared, so what's refused on one system is refused on all. Only the text is looked at: S3.
    with calls_into(tmp_path) as opened:
        assert "is a network or device path" in error_of(paths.folder_outside, tmp_path / "project", path, windows)
    assert opened == []


@pytest.mark.parametrize("path", ["../one:x", "~/one:two/x", "../a/b:$DATA"])
def test_a_colon_in_a_name_is_refused_on_windows_which_can_read_the_name_without_it(tmp_path, path):
    assert "is a network or device path" in error_of(paths.folder_outside, tmp_path, path, True)
    assert paths.folder_outside(tmp_path, path, False).name == path.rpartition("/")[2]


def test_a_path_is_from_the_projects_folder_or_your_home_folder(home):
    root = home / "dev/shop"
    assert paths.folder_outside(root, "../my-agents") == home / "dev/my-agents"
    assert paths.folder_outside(root, "~/my-agents") == home / "my-agents"
    assert paths.folder_outside(root, "~") == home
    assert paths.folder_outside(root, str(home / "x")) == home / "x"


@pytest.mark.skipif(os.name != "nt", reason="needs Windows' own paths")
def test_a_drive_is_fine_on_windows(tmp_path):
    assert str(paths.folder_outside(tmp_path, r"D:\agents")) == r"D:\agents"
    assert str(paths.folder_outside(tmp_path, "D:/agents")) == r"D:\agents"


# What the project says of its packages: source.py. Nothing here opens the package's folder, which isn't there.


def test_a_project_with_no_packages_is_as_1_0_0_left_it(home, monkeypatch, capsys):
    # The commands' words, exit codes and files, as 1.0.0 gave them.
    root = home / "project"
    root.mkdir()
    monkeypatch.chdir(root)

    def run(*words):
        return cli.main([*words]), *capsys.readouterr()

    assert run("init", "--tools", "claude-code,gemini-cli") == (0, (
        "wrote .asink/config.toml\nwrote .claude/settings.json\nwrote .gemini/settings.json\nwrote .asink/agents.toml\nwrote .gitignore\n"
        "asink is set up in ~/project. Next, add an agent to .asink/agents.toml, then run asink sync.\n"), "")
    write(root / ".asink/agents.toml", OWN)
    write(root / ".asink/agents.local.toml", agent_with("", "notes"))
    assert run("sync") == (0, "wrote .claude/agents/mine.md\nwrote .gemini/agents/mine.md\nwrote .claude/agents/notes.local.md\nwrote .gemini/agents/notes.local.md\n", "")
    assert run("sync") == (0, "Already in sync: 2 agents.\n", "")
    assert run("check") == (0, (
        "ok     .asink/agents.toml: 1 agent\nok     .asink/agents.local.toml: 1 local agent\nok     .asink/config.toml: claude-code, gemini-cli\n"
        "ok     The copies in each tool's folder are up to date.\n"), "")
    assert {path.relative_to(root).as_posix() for path in root.rglob("*") if path.is_file()} == {
        ".gitignore", ".asink/agents.toml", ".asink/agents.local.toml", ".asink/config.toml", ".claude/settings.json", ".gemini/settings.json",
        *(f"{folder}/agents/{name}.md" for folder in (".claude", ".gemini") for name in ("mine", "notes.local"))}
    assert (root / ".claude/agents/mine.md").read_text() == (
        "---\n# Generated by asink from .asink/agents.toml. Edit that file instead. Fingerprint: fb0ac2cbf393\n"
        'name: mine\ndescription: "d"\ntools: Read, Grep, Glob\nmodel: inherit\n---\n\ni\n')


def test_a_packages_agents_are_synced_from_the_project_alone(dev, capsys):
    root = copied(make(dev / "shop", own=OWN))
    with calls_into(dev / "my-agents") as opened:
        assert cli.main(["sync"]) == 0
        assert cli.main(["check"]) == 0
        assert cli.main(["sync", "--hook", "SessionStart"]) == 0
        run_watch(root, lambda: None)
    assert opened == []
    assert capsys.readouterr().out.splitlines() == [
        *(f"wrote {folder}/agents/{name}.md" for name in ("mine", "reviewer", "tester") for folder in (".claude", ".gemini")),
        "ok     .asink/agents.toml: 1 agent", "ok     .asink/config.toml: claude-code, gemini-cli", f"ok     {TEXT}: 2 agents",
        "ok     The copies in each tool's folder are up to date.",
    ]
    shutil.rmtree(dev / "my-agents")  # as for a teammate, who has only the project
    assert sync(root) == []
    assert check(root) == []


def test_the_hash_is_the_same_with_the_line_ends_git_gives_on_windows(dev):
    root = copied(dev / "shop")
    sync(root)
    (root / TEXT).write_bytes((root / TEXT).read_bytes().replace(b"\n", b"\r\n"))
    assert sync(root) == []


@pytest.mark.parametrize("section, said", [
    ("[packages]\nmy-agents = 1", '[packages.my-agents]: needs path, the folder the package is in, such as path = "../my-agents"'),
    ("[packages.my-agents]\npath = ''", "[packages.my-agents]: needs path"),
    ("[packages.my-agents]\npath = 'a\\u202eb'".replace("'", '"'), "[packages.my-agents]: needs path"),
    ("[packages.my-agents]\npath = 'x'\nagents = []", "[packages.my-agents]: agents must be a list of names"),
    ("[packages.my-agents]\npath = 'x'\nagents = ['../x']", "[packages.my-agents]: agents must be a list of names"),
    ("[packages.my-agents]\npath = 'x'\nagents = 'reviewer'", "[packages.my-agents]: agents must be a list of names"),
    ("[packages.'../..']\npath = 'x'", '[packages."../.."]: a name is lowercase letters, digits and hyphens'.replace('"', "")),
    ("[packages.'a/b']\npath = 'x'", "[packages.a/b]: a name is lowercase letters, digits and hyphens"),
    ("[packages.nul]\npath = 'x'", "[packages.nul]: Windows keeps that name for a device"),
    ("packages = 1", "packages must be [packages.<name>] sections"),
    ("[agents.reviewer]\nfrom = 'gone'", "[agents.reviewer]: from names \"gone\", but there's no [packages.gone]. Delete this section, or add the package."),
    ("[agents.reviewer]\nfrom = 1", '[agents.reviewer]: from must be the name of a package, such as from = "my-agents"'),
])
def test_a_mistake_in_a_packages_section_is_an_error(dev, section, said):
    write(dev / "shop/.asink/agents.toml", section)
    before = snapshot(dev)
    assert f".asink/agents.toml: {said}" in error_of(sync, dev / "shop")
    assert snapshot(dev) == before


@pytest.mark.parametrize("rel, key", [(rel, key) for rel in (".asink/agents.toml", LOCK) for key in ("git", "rev", "commit", "builtin", "x")] + [(".asink/agents.toml", "version")])
def test_a_source_a_newer_asink_may_know_says_to_upgrade(dev, rel, key):
    # Beside path or in its place, and only the key is named, since a link can hold a token.
    root = copied(dev / "shop")
    good = (root / rel).read_text()
    for text in (good.replace("path = ", f"{key} = 'https://me:hunter2@example.com/x'\npath = "), re.sub("path = .*", f"{key} = 'https://me:hunter2@example.com/x'", good)):
        write(root / rel, text)
        said = error_of(sync, root)
        assert NEWER in said and "hunter2" not in said and "example.com" not in said
        assert rel == LOCK or f"[packages.my-agents]: unknown field '{key}'. The fields are path and agents. {NEWER}" in said


def test_a_link_as_path_isnt_repeated(dev):
    root = dev / "shop"
    for link in ("https://me:hunter2@example.com/x", "git@example.com:hunter2/x"):
        write(root / ".asink/agents.toml", f'[packages.my-agents]\npath = "{link}"')
        assert error_of(sync, root) == (
            ".asink/agents.toml: [packages.my-agents]: path is a link, and links aren't supported yet. Clone the repository next to this project with git, and write that folder's path.")


@pytest.mark.parametrize("old, new", [
    ("[packages.my-agents]", "[packages.'../../../victim']"), ("[packages.my-agents]", "[packages.'/victim']"), ("[packages.my-agents]", "[packages.nul]"), ("[packages.my-agents]", "[packages.x]\n[packages.my-agents]"),
    ('"agents.toml" =', '"../../../victim/agents.toml" ='), ('"agents.toml" =', "\"x\" = 'y', \"agents.toml\" ="), ("version = 1\n", "version = 2\n"), ("version = 1\n", ""), ("version = 1\n", "version = 1\nx = 1\n"),
    ('version = "1.0.0"', 'version = "1.0.0 run rm -rf"'), ('version = "1.0.0"', "version = 1"), ('path = "../my-agents"', "path = 1"),
])
def test_a_lock_that_asink_didnt_write_is_an_error_and_removes_nothing(dev, old, new):
    # The names in it become paths of files that a sync removes: S4.
    root = copied(dev / "shop")
    write(dev / "victim/agents.toml", (root / TEXT).read_text())
    swap(root / LOCK, old, new)
    for text in ((root / ".asink/agents.toml").read_text(), ""):  # with the package, and without, when a sync would remove its text
        write(root / ".asink/agents.toml", text)
        before = snapshot(dev)
        assert error_of(sync, root) == f"{LOCK} isn't as asink writes it. Put it back with git, or delete it and run asink update. {NEWER}"
        assert snapshot(dev) == before


@pytest.mark.parametrize("rel", [LOCK, TEXT])
def test_merge_conflicts_are_found(dev, rel):
    root = copied(dev / "shop")
    write(root / rel, f"<<<<<<< ours\n{(root / rel).read_text()}=======\n>>>>>>> theirs\n")
    said = error_of(sync, root)
    assert said == {
        LOCK: f"{LOCK}: has merge conflict markers. Take one side of it, and the same side of each package's text, then run asink update.",
        TEXT: f"{TEXT} isn't as asink copied it. Put it back with git, or run asink update, which shows all of it as new.",
    }[rel]


@pytest.mark.parametrize("edit, said", [
    (lambda root: add_to(root / TEXT, "# x\n"), f"{TEXT} isn't as asink copied it. Put it back with git, or run asink update, which shows all of it as new."),
    (lambda root: (root / TEXT).unlink(), f"{TEXT} isn't there. Put it back with git, or run asink update, which shows all of it as new."),
    (lambda root: (root / LOCK).unlink(), ".asink/agents.toml: [packages.my-agents]: its agents haven't been copied yet. Run asink update."),
    (lambda root: swap(root / ".asink/agents.toml", "../my-agents", "../other"), (
        ".asink/agents.toml: [packages.my-agents]: path is ../other here, but its agents were copied from ../my-agents. Run asink update, or put it back.")),
    (lambda root: add_to(root / ".asink/agents.toml", "agents = ['planner']\n"), (
        ".asink/agents.toml: [packages.my-agents]: planner isn't among those asink copied. Run asink update, or take it out of agents.")),
])
def test_text_that_isnt_as_asink_copied_it_stops_sync_and_check_but_not_the_tool(dev, capsys, edit, said):
    root = copied(dev / "shop")
    sync(root)
    edit(root)
    before = snapshot(dev)
    assert error_of(sync, root) == said
    capsys.readouterr()
    assert cli.main(["check"]) == 1
    assert f"error  {said}" in capsys.readouterr().out
    assert cli.main(["sync", "--hook", "SessionStart"]) == 0
    assert said in json.loads(capsys.readouterr().out)["systemMessage"]
    assert snapshot(dev) == before


def test_a_link_below_asinks_folder_is_never_followed(dev):
    for rel in (LOCK, TEXT, ".asink/packages/my-agents", ".asink/packages"):
        root = copied(make(dev / f"link{len(rel)}"))
        (root / "elsewhere").mkdir()
        shutil.move(root / rel, root / "elsewhere/it")
        symlink(root / rel, root / "elsewhere/it")
        for text in ((root / ".asink/agents.toml").read_text(), ""):
            write(root / ".asink/agents.toml", text)
            before = snapshot(root)
            assert "goes through a link, so asink won't touch it. Put the file itself there." in error_of(sync, root)
            assert snapshot(root) == before


def test_a_package_is_removed_with_its_section(dev):
    root = copied(make(dev / "shop", own=OWN))
    add_to(root / ".asink/agents.toml", "\n[agents.reviewer]\nfrom = 'my-agents'\nmodel = { claude-code = 'opus' }\n")
    sync(root)
    write(root / ".asink/agents.toml", OWN)
    assert sync(root) == [f"removed {TEXT}", f"removed {LOCK}", *(f"removed {folder}/agents/{name}.md" for folder in (".claude", ".gemini") for name in ("reviewer", "tester"))]
    assert not (root / ".asink/packages/my-agents").exists()
    assert sync(root) == []


def test_removing_a_package_keeps_text_you_changed_and_the_other_packages(dev):
    root = copied(dev / "shop")
    sync(root)
    kept, planner = Locked("../more", "", source.text_sum(PLANNER)), ".asink/packages/more/agents.toml"
    write(root / planner, PLANNER)
    mine = source.read_lock(root)["my-agents"]
    write(root / LOCK, source.lock_text({"more": kept, "my-agents": mine}))
    write(root / ".asink/agents.toml", '[packages.more]\npath = "../more"\n')
    add_to(root / TEXT, "# my work\n")
    before = snapshot(root)
    assert error_of(sync, root) == f"{TEXT} isn't as asink copied it, so asink won't remove it. Move it out or delete it, then run asink sync."
    assert snapshot(root) == before
    (root / TEXT).unlink()
    sync(root)
    assert source.read_lock(root) == {"more": kept} and (root / planner).exists() and (root / ".claude/agents/planner.md").exists()


def test_an_agent_taken_off_the_list_is_gone_at_the_next_sync(dev):
    root = copied(dev / "shop")
    sync(root)
    add_to(root / ".asink/agents.toml", "agents = ['tester']\n")
    assert sync(root) == ["removed .claude/agents/reviewer.md", "removed .gemini/agents/reviewer.md"]


def test_a_name_is_used_once(dev):
    root = copied(make(dev / "shop", own=agent_with("", "tester")))
    assert error_of(sync, root) == ".asink/agents.toml: [packages.my-agents]: tester is in your own agents too. List the agents you want from my-agents in its agents, without tester."
    write(root / ".asink/agents.toml", SECTION)
    write(root / ".asink/agents.local.toml", agent_with("", "tester") + agent_with("", "reviewer"))
    assert "[packages.my-agents]: reviewer and tester are in your own local agents too." in error_of(sync, root)
    (root / ".asink/agents.local.toml").unlink()
    write(root / ".asink/packages/more/agents.toml", TESTER)
    write(root / LOCK, source.lock_text(source.read_lock(root) | {"more": Locked("../more", "", source.text_sum(TESTER))}))
    add_to(root / ".asink/agents.toml", '[packages.more]\npath = "../more"\n')
    assert error_of(sync, root).endswith("[packages.more]: tester is in my-agents too. List the agents you want from more in its agents, without tester.")


def test_all_packages_text_together_has_a_limit(dev):
    # Each sync reads it.
    big = "\n".join(agent_with("", f"a{number}").replace("'i'", f"'{'i ' * 5000}'") for number in range(90))
    root = copied(dev / "shop", big)
    more = big.replace("[agents.a", "[agents.b")
    write(root / ".asink/packages/more/agents.toml", more)
    write(root / LOCK, source.lock_text(source.read_lock(root) | {"more": Locked("../more", "", source.text_sum(more))}))
    source.load_agents(root)
    add_to(root / ".asink/agents.toml", '[packages.more]\npath = "../more"\n')
    assert error_of(sync, root) == "the text in .asink/packages is over 1 MiB in all, more than asink reads. Choose fewer agents."


def test_watch_sees_a_packages_text_and_lock_change(dev, capsys):
    root = copied(dev / "shop")
    new = TESTER.replace("then run them", "then run them twice")
    run_watch(root, lambda: write(root / TEXT, new), lambda: write(root / LOCK, source.lock_text({"my-agents": Locked("../my-agents", "1.0.0", source.text_sum(new))})), lambda: None)
    out, err = capsys.readouterr()
    assert err.count("isn't as asink copied it") == 1
    assert "removed .claude/agents/reviewer.md" in out and "twice" in (root / ".claude/agents/tester.md").read_text()


# Your changes to a package's agents.


def changed(root, fields, *agents, name="x"):
    copied(root, *agents)
    add_to(root / ".asink/agents.toml", f"\n[agents.{name}]\nfrom = 'my-agents'\n{fields}\n")
    return root


@pytest.mark.parametrize("theirs, mine", [
    ("", "readonly = true"), ("", "can = ['shell']"), ("", "can = ['read']\nmcp = ['github']"), ("can = ['edit', 'shell']", "can = ['edit']"), ("can = ['edit', 'shell']", "can = ['shell', 'edit']"),
    ("can = ['web']", "readonly = true"), ("readonly = true", "readonly = true"), ("readonly = true", "can = []"), ("readonly = true\nmcp = ['a']", "mcp = []"), ("can = ['read']", "mcp = ['github']"),
])
def test_a_change_can_be_stricter(dev, theirs, mine):
    [agent] = source.load_agents(changed(dev / "shop", mine, agent_with(theirs)))
    [own] = parse_agents(agent_with(mine if "can" in mine or "readonly" in mine else f"{theirs.partition(chr(10))[0]}\n{mine}"))
    assert (agent.readonly, agent.can, agent.mcp) == (own.readonly, own.can, own.mcp if "mcp" in mine else agent.mcp)
    assert agent.package == "my-agents"


@pytest.mark.parametrize("theirs, mine, gain", [
    ("readonly = true", "can = ['shell']", "run commands"), ("readonly = true", "readonly = false", "do anything"), ("can = ['edit']", "can = ['edit', 'shell', 'web', 'agents']", "run commands, use the web and start other agents"),
    ("can = ['edit']", "readonly = false", "do anything"), ("can = ['read']", "readonly = true", "use the web"), ("readonly = true", "can = ['web']", "use the web"),
])
def test_a_change_cant_be_looser(dev, theirs, mine, gain):
    assert error_of(sync, changed(dev / "shop", mine, agent_with(theirs))) == (
        f".asink/agents.toml: [agents.x]: would let x {gain}, which my-agents doesn't. A change can only be stricter. To allow more, make it your own agent.")


@pytest.mark.parametrize("fields, said", [
    ("description = 'd'", "[agents.x]: description comes from the package. To write your own, make it your own agent, without from."),
    ("instructions = 'i'", "[agents.x]: instructions comes from the package."),
    ("prompt = 'x'", f"[agents.x]: unknown field 'prompt'. With from, the fields are readonly, can, mcp, model, tools. {NEWER}"),
    ("readonly = 1", "[agents.x]: readonly must be true or false"), ("can = ['fly']", "[agents.x]: "), ("tools = ['x']", "[agents.x]: "), ("model = 1", "[agents.x]: "),
    ("readonly = true\ncan = []", "[agents.x]: has both readonly and can."),
    ("mcp = ['github']", "[agents.x]: mcp needs can"),
])
def test_a_mistake_in_a_change_is_an_error(dev, fields, said):
    assert f".asink/agents.toml: {said}" in error_of(sync, changed(dev / "shop", fields, agent_with("")))


def test_a_change_is_for_an_agent_you_chose_from_that_package(dev):
    root = changed(dev / "shop", "readonly = true", REVIEWER, TESTER, name="planner")
    assert error_of(sync, root) == ".asink/agents.toml: [agents.planner]: my-agents's planner isn't among those asink copied. Run asink update, or delete this section."
    write(root / ".asink/agents.toml", f"{SECTION}agents = ['reviewer']\n[agents.tester]\nfrom = 'my-agents'\nreadonly = true\n")
    assert error_of(sync, root) == ".asink/agents.toml: [agents.tester]: my-agents's agents leave out tester. Add it there, or delete this section."


def test_packages_and_changes_to_them_arent_local(dev):
    root = copied(dev / "shop")
    write(root / ".asink/agents.local.toml", f"{SECTION}[agents.reviewer]\nfrom = 'my-agents'\n")
    assert error_of(sync, root).splitlines() == [
        ".asink/agents.local.toml: packages can't be local, since their agents are committed. Put them in .asink/agents.toml.",
        ".asink/agents.local.toml: [agents.reviewer]: from works only in .asink/agents.toml, since the copies of a package's agents are committed",
    ]


def test_your_changes_are_in_the_copies_and_check_notes_a_server_you_added(dev):
    root = changed(dev / "shop", "can = ['read']\nmcp = ['github']\nmodel = { claude-code = 'opus' }", TESTER, name="tester")
    sync(root)
    copy = (root / ".claude/agents/tester.md").read_text()
    assert 'model: "opus"' in copy and "Bash" not in copy and "mcp__github" in copy
    assert "note   tester can use github, since .asink/agents.toml says so. my-agents doesn't." in cli.report(root)[0]


def test_a_tool_that_cant_hold_a_packages_agent_is_left_out(dev):
    root = copied(make(dev / "shop", "claude-code", "codex", "antigravity"))
    sync(root)
    assert not (root / ".codex").exists() and not (root / ".agents/agents/reviewer.md").exists() and (root / ".claude/agents/reviewer.md").exists()
    lines, ok = cli.report(root)
    assert ok and [line for line in lines if line.startswith("note")] == [
        "note   reviewer isn't in Codex, which can't keep an agent from editing files",
        "note   reviewer and tester aren't in Antigravity, which can't keep an agent off your MCP servers",
        "note   tester isn't in Codex, which can't keep an agent off your MCP servers",
    ]
    # Your own tools can't put it there: then it's an error, as for an agent of yours.
    add_to(root / ".asink/agents.toml", "[agents.reviewer]\nfrom = 'my-agents'\ntools = ['claude-code', 'codex']\n")
    assert error_of(sync, root) == (
        ".asink/agents.toml: [agents.reviewer]: Codex can't keep an agent from editing files, so reviewer can't be readonly there. "
        "Leave it out with tools = [\"claude-code\"], or take reviewer out of [packages.my-agents]'s agents.")


@pytest.mark.parametrize("tools, limit", [("grok-build", "can = ['read']"), ("codex", "can = ['read', 'agents']"), ("gemini-cli", "can = ['agents']")])
def test_a_packages_limits_arent_yours_to_loosen_for_a_tool(dev, tools, limit):
    root = changed(make(dev / "shop", *cli.TOOLS), f"tools = ['{tools}']", agent_with(limit))
    assert error_of(sync, root).endswith(" there. Take x out of [packages.my-agents]'s agents.")


GROK_TOOLS = ("claude-code", "gemini-cli", "grok-build")
UNSETTLED = (
    ".asink/agents.toml: Grok Build would still read Claude Code's copy of tester, from my-agents, without all its limits. If that's fine, set "
    "tools = [\"claude-code\", \"gemini-cli\"] in [agents.tester], with from = \"my-agents\". If not, list the agents you want in [packages.my-agents]'s agents, without tester."
)


@pytest.mark.parametrize("theirs", ["", "tools = ['claude-code', 'gemini-cli']\n"])
def test_an_agent_grok_build_reads_without_its_limits_waits_for_your_own_tools(dev, theirs):
    # Also where the package's own tools leave Grok Build out, since its author can't choose this for you: S1.
    root = copied(make(dev / "shop", *GROK_TOOLS), TESTER.replace("can =", f"{theirs}can ="))
    assert error_of(sync, root) == UNSETTLED
    assert not (root / ".claude").exists()
    add_to(root / ".asink/agents.toml", '[agents.tester]\nfrom = "my-agents"\ntools = ["claude-code", "gemini-cli"]\n')
    assert sync(root) == ["wrote .claude/agents/tester.md", "wrote .gemini/agents/tester.md"]


@pytest.mark.parametrize("tools, fields", [
    (GROK_TOOLS, ""), (GROK_TOOLS, "readonly = true"), (GROK_TOOLS, "can = ['read', 'web']"), (("gemini-cli", "grok-build"), "can = ['read']"), (GROK_TOOLS, "can = ['read']\ntools = ['gemini-cli']"),
])
def test_other_agents_beside_grok_build_need_nothing(dev, tools, fields):
    # With no limits, with limits it can hold, or with no copy in Claude Code's folder.
    sync(copied(make(dev / "shop", *tools), agent_with(fields)))
