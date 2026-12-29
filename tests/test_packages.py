import json
import os
import re
import shutil
import subprocess
from types import SimpleNamespace

import pytest
from test_asink import (  # noqa: F401, away and home are fixtures
    REPO_ROOT, agent_with, away, calls_into, home, link_to, opens_of, plain_link, run_watch, set_tools, snapshot, symlink, write,
)

from asink import cli, hooks, packages, paths, source
from asink.cli import check, sync
from asink.source import NEWER, Locked, Origin, parse_agents

LOCK = ".asink/agent-packages/lock.toml"
TEXT = ".asink/agent-packages/my-agents/agents.toml"
# The package in docs/packages.md.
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
    write(root / LOCK, source.lock_text({"my-agents": Locked(Origin(path), version, source.text_sum(agents))}))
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
    assert re.sub(r"[0-9a-f]{12}", "...", (root / ".claude/agents/mine.md").read_text()) == (
        "---\n# Generated by asink from .asink/agents.toml. Edit that file instead. Fingerprint: ...\n"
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
    for end in ("\r\n", "\n"):
        (root / TEXT).write_bytes((root / TEXT).read_text(encoding="utf-8").replace("\n", end).encode())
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
    (f"[packages.{'x' * 65}]\npath = 'x'", f"[packages.{'x' * 65}]: a package's name has at most 64 characters"),
    ("".join(f"[packages.p{number}]\npath = 'x'\n" for number in range(101)), "has over 100 packages, more than asink reads. Take some out."),
    ("packages = 1", "packages must be [packages.<name>] sections"),
    ("[package.my-agents]\npath = 'x'", "unknown section 'package'. Agents go in [agents.<name>] sections, [skills] turns on copying skills, packages go in [packages.<name>] sections, and "),
    ("[agents.reviewer]\nfrom = 'gone'", "[agents.reviewer]: from names \"gone\", but there's no [packages.gone]. Delete this section, or add the package."),
    ("[agents.reviewer]\nfrom = 1", '[agents.reviewer]: from must be the name of a package, such as from = "my-agents"'),
])
def test_a_mistake_in_a_packages_section_is_an_error(dev, section, said):
    write(dev / "shop/.asink/agents.toml", section)
    before = snapshot(dev)
    assert f".asink/agents.toml: {said}" in error_of(sync, dev / "shop")
    assert snapshot(dev) == before


@pytest.mark.parametrize("rel, key", [(rel, key) for rel in (".asink/agents.toml", LOCK) for key in ("builtin", "x")] + [(".asink/agents.toml", "commit"), (".asink/agents.toml", "version")])
def test_a_source_a_newer_asink_may_know_says_to_upgrade(dev, rel, key):
    # Beside path or in its place, and only the key is named, since a link can hold a token.
    root = copied(dev / "shop")
    good = (root / rel).read_text()
    for text in (good.replace("path = ", f"{key} = 'https://me:hunter2@example.com/x'\npath = "), re.sub("path = .*", f"{key} = 'https://me:hunter2@example.com/x'", good)):
        write(root / rel, text)
        said = error_of(sync, root)
        assert NEWER in said and "hunter2" not in said and "example.com" not in said
        assert rel == LOCK or f"[packages.my-agents]: unknown field '{key}'. The fields are path, git, rev and agents. {NEWER}" in said


def test_a_source_from_a_newer_asink_is_never_told_to_add_a_path(dev):
    # What takes the place of path is for the newer one to say.
    root = copied(dev / "shop", section='[packages.my-agents]\nrev = "v1.0.0"\nsite = "https://example.com/x"\n')
    assert error_of(sync, root) == f".asink/agents.toml: [packages.my-agents]: unknown field 'site'. The fields are path, git, rev and agents. {NEWER}"


def test_a_long_path_is_cut_in_what_a_hook_says(dev, capsys):
    root = copied(dev / "shop")
    swap(root / ".asink/agents.toml", "../my-agents", f"../{'long name ' * 200}")
    swap(root / LOCK, "../my-agents", f"../{'other name ' * 200}")
    assert cli.main(["sync", "--hook", "SessionStart"]) == 0
    said = json.loads(capsys.readouterr().out)["systemMessage"]
    assert "path is \"../long name" in said and "were copied from \"../other name" in said and len(said) < 400


def test_a_long_path_is_cut_in_what_is_said_of_an_edited_copy(dev):
    path = f"../{'x' * 2000}"
    root = copied(dev / "shop", path=path, section=SECTION.replace("../my-agents", path))
    sync(root)
    add_to(root / ".claude/agents/tester.md", "More.\n")
    assert f"make it in ../{'x' * 97}..., delete" in error_of(sync, root)


def test_a_section_for_a_package_that_isnt_there_has_one_error(dev):
    write(dev / "shop/.asink/agents.toml", "[agents.x]\nfrom = 'gone'\ninstructions = 'i'\n")
    assert error_of(sync, dev / "shop") == ".asink/agents.toml: [agents.x]: from names \"gone\", but there's no [packages.gone]. Delete this section, or add the package."


def test_a_link_as_path_isnt_repeated(dev):
    root = dev / "shop"
    for link in ("https://me:hunter2@example.com/x", "git@example.com:hunter2/x"):
        write(root / ".asink/agents.toml", f'[packages.my-agents]\npath = "{link}"')
        assert error_of(sync, root) == (
            '.asink/agents.toml: [packages.my-agents]: path is a link. Write it as git = "...", in place of path.')


@pytest.mark.parametrize("old, new", [
    ("[packages.my-agents]", "[packages.'../../../victim']"), ("[packages.my-agents]", "[packages.'/victim']"), ("[packages.my-agents]", "[packages.nul]"), ("[packages.my-agents]", "[packages.x]\n[packages.my-agents]"),
    ('"agents.toml" =', '"../../../victim/agents.toml" ='), ('"agents.toml" =', "\"x\" = 'y', \"agents.toml\" ="), ("version = 1\n", "version = 2\n"), ("version = 1\n", ""), ("version = 1\n", "version = 1\nx = 1\n"),
    ('files = { "agents.toml" = "', 'files = { "agents.toml" = "x'), ('version = "1.0.0"', 'version = "1.0.0 run rm -rf"'), ('version = "1.0.0"', "version = 1"), ('path = "../my-agents"', "path = 1"),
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
        LOCK: f"{LOCK}: has merge conflict markers. Keep every package once. If both sides changed the same one, keep the side you keep of its text. Then run asink sync.",
        TEXT: f"{TEXT} isn't as asink copied it. Put it back with git, or run asink update, which shows all of it as new.",
    }[rel]


def test_git_takes_all_that_a_teammate_needs(dev):
    # With the lines of common .gitignore files that leave out a folder named packages, or a lock.
    root = copied(dev / "shop")
    write(root / ".gitignore", "**/[Pp]ackages/*\n/packages/\n*.lock\n")
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    assert subprocess.run(["git", "-C", str(root), "check-ignore", TEXT, LOCK, "x.lock"], capture_output=True, text=True).stdout == "x.lock\n"


def test_the_lock_has_a_limit_too_but_never_for_what_asink_writes(dev, asked, run):
    # A project with as many packages as it can have, one of which you replace.
    root, texts = dev / "shop", {f"p{number}": agent_with("", f"a{number}") for number in range(source.MOST_PACKAGES)}
    for name, text in texts.items():
        write(root / source.package_rel(name), text)
    lock = {name: Locked(Origin("../p"), "", source.text_sum(text)) for name, text in texts.items()}
    write(root / LOCK, source.lock_text(lock))
    write(root / ".asink/agents.toml", "\n".join(f'[packages.{name}]\npath = "../p"\n' for name in texts))
    assert len(source.load_agents(root)) == 100
    swap(root / ".asink/agents.toml", '[packages.p0]\npath = "../p"\n', SECTION)
    assert run("update", "my-agents")[0] == 0 and {*source.read_lock(root)} == {*texts} - {"p0"} | {"my-agents"} and check(root) == []
    write(root / LOCK, source.lock_text(lock | {"my-agents": Locked(Origin("../my-agents"), "", "0" * 64)}))
    assert error_of(sync, root).startswith(f"{LOCK} isn't as asink writes it.")


def test_what_a_merge_conflict_in_the_lock_says_to_do_works(dev):
    # Two branches that each added a package: with the marker lines gone, the lock has both once, and neither folder is needed.
    root, ours = copied(make(dev / "shop")), '[packages.more]\npath = "../more"\n'
    write(root / ".asink/agent-packages/more/agents.toml", PLANNER)
    entries = source.read_lock(root) | {"more": Locked(Origin("../more"), "", source.text_sum(PLANNER))}
    blocks = source.lock_text(entries).split("\n\n")
    write(root / LOCK, f"{blocks[0]}\n\n<<<<<<< ours\n{blocks[2]}=======\n{blocks[1]}\n>>>>>>> theirs\n")
    add_to(root / ".asink/agents.toml", ours)
    assert "Keep every package once." in error_of(sync, root)
    write(root / LOCK, re.sub(r"(?m)^(<<<<<<<|=======|>>>>>>>).*\n", "", (root / LOCK).read_text()))
    shutil.rmtree(dev / "my-agents")
    sync(root)
    assert check(root) == [] and source.read_lock(root) == entries
    # Two that changed the same one: with one side of both files, sync also puts right the copies that git marked.
    copy = root / ".claude/agents/planner.md"
    good = copy.read_text()
    head, header, rest = good.split("\n", 2)
    write(copy, f"{head}\n<<<<<<< ours\n{header}\n=======\n{header[:-12]}0123456789ab\n>>>>>>> theirs\n{rest}")
    assert sync(root) == ["wrote .claude/agents/planner.md"] and copy.read_text() == good


@pytest.mark.parametrize("updates", [False, True])
def test_a_merge_of_two_branches_works_once_only_gits_lines_are_gone(dev, asked, run, updates):
    # Each branch added a package, or updated one the other didn't, and with all five tools each agent needs a section with tools.
    root, git = make(dev / "shop", *cli.TOOLS), ["git", "-C", str(dev / "shop"), "-c", "user.name=n", "-c", "user.email=n@example.com", "-c", "core.autocrlf=false"]

    def go(*words, code=0):
        assert subprocess.run([*git, *words], capture_output=True).returncode == code

    def commit():
        go("add", "-A"), go("commit", "-qm", "x")

    needs = {name: agent_with("can = ['read']", name) for name in ("api", "docs")}
    for name in needs:
        package(dev / f"{name}-agents", *([agent_with("", f"{name}-free")] if updates else [needs[name]]), about=None)
        if updates:
            assert run("add", f"../{name}-agents")[0] == 0
    go("init", "-q", "-b", "main"), commit()
    for name in needs:
        go("checkout", "-qb", name, "main")
        if updates:
            package(dev / f"{name}-agents", agent_with("", f"{name}-free"), needs[name], about=None)
        assert run("update", f"{name}-agents")[0] == 0 if updates else run("add", f"../{name}-agents")[0] == 0
        commit()
    go("merge", "-q", "api", code=1)
    for rel in (".asink/agents.toml", LOCK):
        write(root / rel, re.sub(r"(?m)^(<<<<<<<|=======|>>>>>>>).*\n", "", (root / rel).read_text(encoding="utf-8")))
    for name in needs:
        shutil.rmtree(dev / f"{name}-agents")  # as for a teammate
    assert run("sync")[0] == 0 and run("check")[0] == 0
    assert all((root / f".claude/agents/{name}.md").exists() for name in needs)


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
    for number, rel in enumerate((LOCK, TEXT, ".asink/agent-packages/my-agents", ".asink/agent-packages")):
        root = copied(make(dev / f"link{number}"))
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
    assert not (root / ".asink/agent-packages").exists()
    assert sync(root) == []


def test_removing_a_package_keeps_text_you_changed_and_the_other_packages(dev):
    root = copied(dev / "shop")
    sync(root)
    kept, planner = Locked(Origin("../more"), "", source.text_sum(PLANNER)), ".asink/agent-packages/more/agents.toml"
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
    write(root / ".asink/agent-packages/more/agents.toml", TESTER)
    write(root / LOCK, source.lock_text(source.read_lock(root) | {"more": Locked(Origin("../more"), "", source.text_sum(TESTER))}))
    add_to(root / ".asink/agents.toml", '[packages.more]\npath = "../more"\n')
    assert error_of(sync, root)== ".asink/agents.toml: [packages.my-agents] and [packages.more] both have tester. List the agents you want from one of them in its agents, without tester."


def test_all_packages_text_together_has_a_limit(dev):
    # Each sync reads it.
    big = "\n".join(agent_with("", f"a{number}").replace("'i'", f"'{'\u4e2d ' * 2500}'") for number in range(90))  # in bytes, of which each such character has three
    root = copied(dev / "shop", big)
    more = big.replace("[agents.a", "[agents.b")
    write(root / ".asink/agent-packages/more/agents.toml", more)
    write(root / LOCK, source.lock_text(source.read_lock(root) | {"more": Locked(Origin("../more"), "", source.text_sum(more))}))
    source.load_agents(root)
    add_to(root / ".asink/agents.toml", '[packages.more]\npath = "../more"\n')
    assert error_of(sync, root) == "the text in .asink/agent-packages is over 1 MiB in all, more than asink reads. Choose fewer agents."


def test_watch_sees_a_packages_text_and_lock_change(dev, capsys):
    root = copied(dev / "shop")
    new = TESTER.replace("then run them", "then run them twice")
    run_watch(root, lambda: write(root / TEXT, new), lambda: write(root / LOCK, source.lock_text({"my-agents": Locked(Origin("../my-agents"), "1.0.0", source.text_sum(new))})), lambda: None)
    out, err = capsys.readouterr()
    assert err.count("isn't as asink copied it") == 1
    assert "removed .claude/agents/reviewer.md" in out and "twice" in (root / ".claude/agents/tester.md").read_text()


# What a copy of a package's agent says.


@pytest.mark.parametrize("given", [[], ["--global"]])
def test_a_copy_names_its_package_in_every_tool(dev, asked, run, home, given):
    root = make(home if given else dev / "shop", *cli.TOOLS, own=agent_with("", "mine", "Do your job."))
    package(dev / "my-agents", agent_with("", "free", "Do your job."))
    assert run("add", "../my-agents", *given)[0] == 0
    copies = [path for path in root.rglob("free.*") if "my-agents" not in path.parts]
    assert len(copies) == 12
    for path in copies:
        header = path.read_text().splitlines()[0 if path.suffix == ".toml" else 1]
        assert re.fullmatch(r"# Generated by asink from the package my-agents\. Edit it there or in \.asink/agents\.toml instead\. Fingerprint: [0-9a-f]{12}", header)
        assert "from .asink/agents.toml. Edit that file instead." in path.with_stem("mine").read_text()
    write(root / ".asink/agents.toml", "")  # and asink knows them as its own
    assert run("sync", *given)[0] == 0 and not [path for path in copies if path.exists()]


ONE = (
    " was edited after asink wrote it. It's from the package my-agents. To keep the change, make it in ../my-agents, delete the copy and run asink update. "
    f"If that package isn't yours, make tester your own agent: {source.OWN_AGENT}")
MORE = (
    " were edited after asink wrote them. They're from the package my-agents. To keep the changes, make them in ../my-agents, delete those copies and run asink update. "
    f"If that package isn't yours, make {{}}: {source.OWN_AGENT}")
OURS = " was edited after asink wrote it. To keep the change, make it in .asink/agents.toml. Then delete the copy and run asink sync."


@pytest.mark.parametrize("edited, said", [
    ([".claude/agents/tester.md"], [f".claude/agents/tester.md{ONE}"]),
    ([".claude/agents/tester.md", ".gemini/agents/tester.md"], [f".claude/agents/tester.md, .gemini/agents/tester.md{MORE.format('tester your own agent')}"]),
    ([".claude/agents/reviewer.md", ".claude/agents/tester.md"], [f".claude/agents/reviewer.md, .claude/agents/tester.md{MORE.format('them your own agents')}"]),
    ([".claude/agents/mine.md", ".claude/agents/tester.md"], [f".claude/agents/mine.md{OURS}", f".claude/agents/tester.md{ONE}"]),
])
def test_an_edited_copy_says_where_its_package_is(dev, edited, said):
    root = copied(make(dev / "shop", own=OWN))
    sync(root)
    for rel in edited:
        add_to(root / rel, "More.\n")
    before = snapshot(root)
    assert error_of(sync, root).splitlines() == said and snapshot(root) == before


def test_an_edited_copy_of_an_agent_that_left_the_package_can_only_be_your_own(dev):
    root = copied(dev / "shop")
    sync(root)
    add_to(root / ".claude/agents/tester.md", "More.\n")
    add_to(root / ".asink/agents.toml", "agents = ['reviewer']\n")
    assert error_of(sync, root) == f".claude/agents/tester.md{OURS}"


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
        f".asink/agents.toml: [agents.x]: would let x {gain}, which my-agents doesn't. A change can only be stricter. To allow more, make it your own agent: {source.OWN_AGENT}")


@pytest.mark.parametrize("fields, said", [
    ("description = 'd'", (
        f"[agents.x]: description comes from the package my-agents. To write your own, make x your own agent: {source.OWN_AGENT}")),
    ("instructions = 'i'", "[agents.x]: instructions comes from the package my-agents."),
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
    assert error_of(sync, root) == ".asink/agents.toml: [agents.tester]: the agents line of [packages.my-agents] doesn't have tester. Add it to that line, or delete this section."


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
        "Leave it out with tools = [\"claude-code\"], or list the agents you want in [packages.my-agents]'s agents, without reviewer.")


@pytest.mark.parametrize("tools, limit", [("grok-build", "can = ['read']"), ("codex", "can = ['read', 'agents']"), ("gemini-cli", "can = ['agents']")])
def test_a_packages_limits_arent_yours_to_loosen_for_a_tool(dev, tools, limit):
    root = changed(make(dev / "shop", *cli.TOOLS), f"tools = ['{tools}']", agent_with(limit))
    assert error_of(sync, root).endswith(" there. List the agents you want in [packages.my-agents]'s agents, without x.")


GROK_TOOLS = ("claude-code", "gemini-cli", "grok-build")
UNSETTLED = (
    ".asink/agents.toml: Grok Build would read Claude Code's copy of tester, from my-agents, and may ignore its limits. If nobody on this project uses Grok Build, take it out with asink init. "
    "If somebody does, and that's fine, put tools = [\"claude-code\", \"gemini-cli\"] in [agents.tester], with from = \"my-agents\". "
    "If it isn't, list the agents you want in [packages.my-agents]'s agents, without tester."
)


@pytest.mark.parametrize("theirs", ["", "tools = ['claude-code', 'gemini-cli']\n"])
def test_an_agent_grok_build_reads_without_its_limits_waits_for_your_own_tools(dev, theirs):
    # Also where the package's own tools leave Grok Build out, since its author can't choose this for you: S1.
    root = copied(make(dev / "shop", *GROK_TOOLS), TESTER.replace("can =", f"{theirs}can ="))
    assert error_of(sync, root) == UNSETTLED
    assert not (root / ".claude").exists()
    add_to(root / ".asink/agents.toml", '[agents.tester]\ntools = ["claude-code", "gemini-cli"]\nfrom = "my-agents"\n')
    assert sync(root) == ["wrote .claude/agents/tester.md", "wrote .gemini/agents/tester.md"]


@pytest.mark.parametrize("tools, fields", [
    (GROK_TOOLS, ""), (GROK_TOOLS, "tools = ['claude-code']"), (GROK_TOOLS, "readonly = true"), (GROK_TOOLS, "can = ['read', 'web']"), (("gemini-cli", "grok-build"), "can = ['read']"), (GROK_TOOLS, "can = ['read']\ntools = ['gemini-cli']"),
])
def test_other_agents_beside_grok_build_need_nothing(dev, tools, fields):
    # With no limits, with limits it can hold, or with no copy in Claude Code's folder.
    sync(copied(make(dev / "shop", *tools), agent_with(fields)))


# asink add and asink update: packages.py.


@pytest.fixture
def asked(dev, monkeypatch):
    """Someone at a terminal, who presses enter at the checkboxes, so what starts checked is taken, and then says yes. They can choose other
    names, say no, or do something before they answer. visit is their answer about new hosts, or what gives it, and hosts has those questions."""
    import questionary

    asked = {"lines": {}, "checked": [], "choose": None, "answer": True, "question": None, "meanwhile": lambda: None, "visit": True, "hosts": []}

    def answer(value):
        def ask(**options):
            if value is EOFError:
                raise value
            return value

        return SimpleNamespace(ask=ask, application=SimpleNamespace(key_bindings=SimpleNamespace(remove=lambda key: None)))

    def checkbox(message, choices, **options):
        names = [getattr(choice.value, "agent", choice.value).name for choice in choices]  # asink import's have the agent inside
        asked["lines"] = {name: choice.title for name, choice in zip(names, choices)}
        asked["checked"] = [name for name, choice in zip(names, choices) if choice.checked]
        if asked["choose"] is KeyboardInterrupt:
            return answer(None)
        chosen = asked["checked"] if asked["choose"] is None else asked["choose"]
        return answer([choice.value for name, choice in zip(names, choices) if name in chosen])

    def confirm(message, default):
        assert default is False  # so only a y copies anything
        if message.endswith(("whose it is?", "whose they are?")):
            asked["hosts"].append(message)
            return answer(asked["visit"]() if callable(asked["visit"]) and asked["visit"] is not EOFError else asked["visit"])
        asked["question"] = message
        asked["meanwhile"]()
        return answer(asked["answer"])

    monkeypatch.setattr(questionary, "checkbox", checkbox)
    monkeypatch.setattr(questionary, "confirm", confirm)
    monkeypatch.setattr(packages, "by_hand", lambda: True)
    monkeypatch.setenv("COLUMNS", "2000")
    return asked


@pytest.fixture
def run(capsys):
    def run(*words):
        capsys.readouterr()
        return cli.main([*words]), *capsys.readouterr()
    return run


def rows(out):
    """The summary's rows, after its notes."""
    return re.split(r"\n(?:updated|copied |wrote) ", out.split("== Summary\n")[1])[0].splitlines()


def test_what_the_walk_through_leaves_in_two_projects(dev, asked, run, monkeypatch):
    shop, blog, mine = dev / "shop", make(dev / "blog"), dev / "my-agents"
    assert run("add", "../my-agents")[0] == 0 and asked["question"] == "Copy 2 new agents into files you commit?"
    assert (shop / ".asink/agents.toml").read_text() == f"\n{SECTION}"
    assert (shop / TEXT).read_text() == f"{REVIEWER}\n{TESTER}"
    assert (shop / LOCK).read_text() == f"""# Written by asink add and asink update. Don't edit it. In a merge, keep every package once.
version = 1

[packages.my-agents]
path = "../my-agents"
version = "1.0.0"
files = {{ "agents.toml" = "{source.text_sum((shop / TEXT).read_text())}" }}
"""

    monkeypatch.chdir(blog)
    asked["choose"] = ["tester"]
    assert run("add", "../my-agents")[0] == 0
    assert (blog / ".asink/agents.toml").read_text() == '\n[packages.my-agents]\nagents = ["tester"]\npath = "../my-agents"\n'
    assert (blog / TEXT).read_text() == TESTER
    assert not (blog / ".claude/agents/reviewer.md").exists()

    monkeypatch.chdir(shop)
    add_to(shop / ".asink/agents.toml", '\n[agents.reviewer]\nfrom = "my-agents"\nmodel = { claude-code = "opus" }\n')
    assert run("sync") == (0, "wrote .claude/agents/reviewer.md\n", "")

    swap(mine / "agents.toml", "List the worst first.", "List the worst first, each with its file and line.")
    swap(mine / "agents.toml", '"shell"]', '"shell", "web"]')
    add_to(mine / "agents.toml", f"\n{PLANNER}")
    swap(mine / "config.toml", "1.0.0", "1.1.0")
    assert run("sync") == (0, "Already in sync: 2 agents.\n", "")
    code, out, _ = run("update")
    assert code == 0 and rows(out) == [
        "CHANGED      reviewer  instructions", "NEW          planner   can only read", "CAN DO MORE  tester    can read, edit files and run commands -> can also use the web"]
    assert check(shop) == []
    assert asked["question"] == "Copy 1 new agent and 2 changed, 1 of which can do more, into files you commit?"
    copy = (shop / ".claude/agents/reviewer.md").read_text()
    assert 'model: "opus"' in copy and "each with its file and line" in copy
    assert run("update") == (0, "my-agents 1.1.0: nothing new.\n", "")

    monkeypatch.chdir(blog)
    out = run("update")[1]
    assert rows(out) == ["Not chosen here: planner, reviewer", "CAN DO MORE  tester  can read, edit files and run commands -> can also use the web"]
    assert asked["question"] == "Copy 1 changed agent, which can do more, into files you commit?"
    assert run("check")[0] == 0


def as_folder(page):
    """The page on packages, with a folder where it has a link."""
    page = page.replace("$ asink add https://github.com/you/my-agents\nReading https://github.com/you/my-agents\n", "$ asink add ../my-agents\n")
    page = page.replace("$ asink update\nReading https://github.com/you/my-agents\n", "$ asink update\n")
    return re.sub(r"from https://github\.com/you/my-agents at [0-9a-f]{12}\n", "from ~/dev/my-agents/agents.toml\n", page)


def test_the_page_on_packages_shows_what_asink_prints(dev, asked, run):
    # With the first five tools, which is what someone new has: asink init starts with them.
    root = make(dev / "shop", *paths.FIRST_TOOLS)
    # The page shows a link, and says that a folder looks the same but for its name. test_links.py checks what's left out here.
    page = as_folder((REPO_ROOT / "docs/packages.md").read_text(encoding="utf-8"))
    assert REVIEWER in page and TESTER in page and ABOUT.partition("\n\n")[2] in page
    added = run("add", "../my-agents")[1]
    swap(dev / "my-agents/agents.toml", "List the worst first.", "List the worst first, each with its file and line.")
    swap(dev / "my-agents/agents.toml", '"shell"]', '"shell", "web"]')
    add_to(dev / "my-agents/agents.toml", f"\n{PLANNER}")
    swap(dev / "my-agents/config.toml", "1.0.0", "1.1.0")
    first = asked["question"]
    updated = run("update")[1].partition("\nupdated ")[0]
    screens = [part.partition("\n```")[0] for part in page.split("```console\n")[1:]]
    asks = "? Which agents do you want? (space to check, enter to confirm)\n » [x] {reviewer}\n   [x] {tester}".format(**asked["lines"])
    assert asked["checked"] == ["reviewer", "tester"]
    about, text = added[:-1].split("\n== reviewer\n")
    assert f"it names the folder: `{about.splitlines()[0]}`" in page
    text, wrote = text.split("\nupdated ")
    assert screens == [
        f"$ asink add ../my-agents\n{about}\n{asks}", f"== reviewer\n{text}\n? {first} (y/N) y\nupdated {wrote}",
        f"$ asink update\n{updated}\n? {asked['question']} (y/N) y",
    ]
    # A folder that's behind.
    asked["answer"] = False
    swap(dev / "my-agents/config.toml", "1.1.0", "1.0.0")
    assert f"`{[row for row in rows(run('update')[1]) if row.startswith('OLDER')][0]}`" in page
    swap(dev / "my-agents/config.toml", "1.0.0", "1.1.0")
    # The rest of the page: what it says to write, in its order.
    own = root / ".asink/agents.toml"
    assert all(f'\n[agents.{name}]\ntools = ["claude-code", "gemini-cli"]\nfrom = "my-agents"\n' in own.read_text() for name in ("tester", "planner")) and check(root) == []
    add_to(own, '\n[agents.reviewer]\nfrom = "my-agents"\nmodel = { claude-code = "opus" }\n')
    assert run("sync")[0] == 0 and 'model: "opus"' in (root / ".claude/agents/reviewer.md").read_text()
    # And then the package goes.
    text = own.read_text()
    write(own, re.sub(r'(?s)\[(?:packages\.my-agents|agents\.(?:reviewer|tester|planner))\].*?(?=\n\[|\Z)', "", text))
    assert run("sync")[0] == 0 and not (root / ".asink/agent-packages").exists() and check(root) == []


def test_text_here_that_cant_be_read_is_an_error_and_not_a_bug(dev, asked, run):
    assert run("add", "../my-agents")[0] == 0
    (dev / "shop" / TEXT).unlink()
    symlink(dev / "shop" / TEXT, dev / "my-agents/agents.toml")
    code, out, err = run("update")
    assert code == 1 and ".asink/agent-packages/my-agents/agents.toml" in err and err.endswith("Nothing changed. Fix this, then run asink update again.\n") and "== Summary" not in out


def test_the_page_has_the_heading_that_asinks_link_leads_to():
    # 1.1.0 prints this one, so the heading has to stay for as long as anyone uses that.
    assert source.OWN_AGENT == "https://github.com/stevethetechguy/asink-cli/blob/main/docs/packages.md#make-an-agent-your-own"
    assert source.OWN_AGENT.partition("#")[2] in [line.strip("# \n").lower().replace(" ", "-") for line in (REPO_ROOT / "docs/packages.md").read_text(encoding="utf-8").splitlines() if line.startswith("#")]


def made_your_own(root, name):
    """.asink/agents.toml after steps 1 and 2 of the page's "Make an agent your own"."""
    page, text = (REPO_ROOT / "docs/packages.md").read_text(encoding="utf-8"), (root / ".asink/agents.toml").read_text()
    assert "keep the lines you had there, apart from `from`" in page and "`readonly` and `can` count as the same line." in page
    sections = lambda text: {part.partition("\n")[0]: part.partition("\n")[2].strip("\n").split("\n") for part in re.split(r"(?m)^(?=\[)", text) if part.strip()}
    key = lambda line: "a limit" if line.startswith(("readonly = ", "can = ")) else line.partition(" = ")[0]
    # 1. The agent's section, with the lines that were there.
    mine, theirs, header = sections(text), sections((root / TEXT).read_text()), f"[agents.{name}]"
    kept = [line for line in mine.get(header, []) if key(line) != "from"]
    mine[header] = [*kept, *(line for line in theirs[header] if key(line) not in map(key, kept))]
    # 2. The others, or no package.
    if others := [other[8:-1] for other in theirs if other != header]:
        mine["[packages.my-agents]"].append(f"agents = {json.dumps(others)}")
    else:
        del mine["[packages.my-agents]"]
    return "\n".join("\n".join([top, *lines, ""]) for top, lines in mine.items())


@pytest.mark.parametrize("name, alone", [("tester", False), ("reviewer", False), ("tester", True), ("reviewer", True)])
def test_the_pages_steps_to_make_an_agent_your_own_work_for_any_edit(dev, asked, run, name, alone):
    # With all five tools. tester has a section with tools, which asink wrote, and reviewer has none. Someone edited a copy first.
    root = make(dev / "shop", *paths.FIRST_TOOLS)
    own, copy = root / ".asink/agents.toml", root / f".claude/agents/{name}.md"
    asked["choose"] = [name] if alone else None
    run("add", "../my-agents")
    add_to(copy, "More.\n")
    assert f"make {name} your own agent:\n {source.OWN_AGENT}\n" in run("sync")[2]
    # 3. The change, and the edited copy goes.
    write(own, made_your_own(root, name).replace("the change", "each change"))
    copy.unlink()
    # 4. asink sync, with the tools line from its error if it asks for one.
    code, _, err = run("sync")
    if name == "reviewer":
        assert code == 1
        write(own, own.read_text().replace(f"[agents.{name}]\n", f"[agents.{name}]\n{re.search(r'with (tools = .*?])', err)[1]}\n"))
        code = run("sync")[0]
    assert code == 0 and run("check")[0] == 0 and "asink/agents.toml. Edit that file instead" in copy.read_text()
    assert (root / ".asink/agent-packages").exists() != alone


@pytest.mark.parametrize("theirs, mine", [
    ("", "readonly = true"), ("can = ['read', 'edit', 'shell']", "can = ['read']"), ("can = ['read']\nmcp = ['a', 'b']", "mcp = ['a']"), ("can = ['web']", "readonly = true"),
    ("readonly = true\nmodel = { claude-code = 'opus' }", "model = { claude-code = 'haiku' }"),
])
def test_the_pages_steps_keep_every_limit_you_set(dev, run, theirs, mine):
    # The copies are the same before and after, but for the line that says where they're from.
    root = changed(make(dev / "shop", *cli.TOOLS), f"tools = ['claude-code', 'gemini-cli']\n{mine}", agent_with(theirs))
    copies = lambda: {rel: [line for line in (root / rel).read_text().splitlines() if "Generated by asink" not in line] for rel in (".claude/agents/x.md", ".gemini/agents/x.md")}
    assert run("sync")[0] == 0
    before = copies()
    write(root / ".asink/agents.toml", made_your_own(root, "x"))
    assert run("sync")[0] == 0 and run("check")[0] == 0 and copies() == before
    assert "from the package" not in (root / ".claude/agents/x.md").read_text() and not (root / ".asink/agent-packages").exists()


def test_a_package_for_every_project(dev, asked, run, monkeypatch, home):
    set_tools(home, "claude-code")
    write(home / ".asink/agents.toml", "")
    monkeypatch.chdir(dev)
    code, out, err = run("add", "./my-agents", "--global")
    assert (code, err) == (0, "") and asked["question"] == "Copy 2 new agents into every project?"
    assert out.endswith("updated ~/.asink/agents.toml\ncopied  ~/.asink/agent-packages/my-agents/agents.toml\nwrote ~/.asink/agent-packages/lock.toml\nwrote ~/.claude/agents/reviewer.md\nwrote ~/.claude/agents/tester.md\n")
    assert 'path = "~/dev/my-agents"' in (home / ".asink/agents.toml").read_text()
    swap(dev / "my-agents/agents.toml", "worst first", "worst last")
    code, out, _ = run("update", "--global")
    assert code == 0 and "+List the worst last." in out and asked["question"] == "Copy 1 changed agent into every project?"
    assert run("sync", "--global") == (0, "Already in sync: 2 agents.\n", "")


# Reading a package.


def test_a_project_is_a_package_as_it_is_and_only_two_files_are_opened(dev, asked, run):
    other = make(dev / "other", own=f"{REVIEWER}\n[skills]\ncopy = true\n\n{SECTION}\n[agents.tester]\nfrom = 'my-agents'\n")
    for rel in (".asink/agents.local.toml", ".asink/agent-packages/my-agents/agents.toml", LOCK, "README.md", ".asink/secrets.toml"):
        write(other / rel, "x")
    with calls_into(other) as opened:
        code, out, _ = run("add", "../other")
    assert code == 0
    assert "left out  [skills], since a package brings only agents\nleft out  [packages] and tester, since a package's own packages aren't its to pass on\n" in out
    assert out.startswith("other, from ~/dev/other/.asink/agents.toml\n")  # the folder's name, as it gives none
    assert {re.split(r"[/\\]", call)[-1].rstrip(")") for call in opened if call.startswith("open")} == {"agents.toml", "config.toml"}
    assert "[packages.other]" in (dev / "shop/.asink/agents.toml").read_text()


@pytest.mark.parametrize("files, said", [
    ({}, '~/dev/theirs has no agents.toml, and no .asink/agents.toml, so it isn\'t a package, or a project that uses asink.'),
    ({"agents.toml": REVIEWER, ".asink/agents.toml": TESTER}, "~/dev/theirs has both agents.toml and .asink/agents.toml. Which one do you mean? For the second, name ~/dev/theirs/.asink. For the first, move the second away."),
    ({"agents.toml": "# none"}, "~/dev/theirs/agents.toml: has no agents of its own."),
    ({"agents.toml": "x = "}, "~/dev/theirs/agents.toml: this isn't valid TOML."),
    ({"agents.toml": "[agents.x]\nprompt = 'x'"}, "~/dev/theirs/agents.toml: [agents.x]: "),
    ({"agents.toml": "[agents.x]"}, "asink: ~/dev/theirs/agents.toml: [agents.x]: needs description\nasink: ~/dev/theirs/agents.toml: [agents.x]: needs instructions\n"),
    ({"agents.toml": REVIEWER.replace("worst", "wor\u200bst")}, "~/dev/theirs/agents.toml: [agents.reviewer]: "),  # a character you can't see
    ({"agents.toml": "[agents.'../x']\ndescription = 'd'\ninstructions = 'i'"}, "a name is lowercase letters, digits and hyphens"),
    ({"agents.toml": agent_with("", "x" * 65)}, f"~/dev/theirs/agents.toml: [agents.{'x' * 65}]: its name has over 64 characters. Shorten it."),
    ({"agents.toml": agent_with(f"readonly = true\nmcp = ['a', '{'x' * 65}']")}, "~/dev/theirs/agents.toml: [agents.x]: mcp has a name of over 64 characters. Shorten it."),
    ({"agents.toml": f"{REVIEWER}[mcp.x]\ncommand = ['x']"}, "~/dev/theirs/agents.toml: has [mcp]. A package can't bring MCP servers, hooks or permissions. Take it out first."),
    ({"agents.toml": f"{REVIEWER}[hooks.x]\n[permissions.x]\n"}, "~/dev/theirs/agents.toml: has [hooks] and [permissions]. A package can't bring MCP servers, hooks or permissions. Take them out first."),
    ({"agents.toml": REVIEWER + "#" * (1024 * 1024)}, "~/dev/theirs/agents.toml is over 1 MiB, more than asink reads."),
    ({"agents.toml": REVIEWER, "config.toml": "tools = ['fly']"}, "~/dev/theirs/config.toml: unknown tool 'fly'"),
    ({"agents.toml": REVIEWER, "config.toml": "x = 1"}, "~/dev/theirs/config.toml: unknown setting 'x'. The settings are tools and [package]."),
    ({"agents.toml": REVIEWER, "config.toml": "package = 1"}, "~/dev/theirs/config.toml: [package]: must be a section"),
    *(({"agents.toml": REVIEWER, "config.toml": f"[package]\n{text}"}, f"~/dev/theirs/config.toml: [package]: {said}") for text, said in (
        ("name = '../../x'", "name: a name is lowercase"), ("name = 'nul'", "name: Windows keeps that name"), ("name = 1", "name must be text"), ("author = 'x'", f"unknown field 'author'. The fields are name, version and description. {NEWER}"),
        ("version = '1.0 is safe'", "version must be up to 32 letters, digits, dots, + and -"), (f"version = '{'1' * 33}'", "version must be"), ("version = '\u0661'", "version must be"),
        (f"name = '{'x' * 65}'", "name: a package's name has at most 64 characters"), (f"description = '{'d' * 201}'", "description must be one line of up to 200 characters"), ('description = "one\\ntwo"', "description must be one line"), ("description = 'a\u202eb'", "line 1 of description has the invisible character U+202E"),
    )),
])
def test_what_isnt_a_package_is_refused_and_nothing_changes(dev, asked, run, files, said):
    (dev / "theirs").mkdir()
    for rel, text in files.items():
        write(dev / "theirs" / rel, text)
    before = snapshot(dev)
    code, out, err = run("add", "../theirs")
    assert (code, out) == (1, "") and said in err
    assert snapshot(dev) == before and asked["question"] is None


def test_another_programs_config_toml_isnt_opened(dev, asked, run):
    write(dev / "theirs/config.toml", "hunter2 = 1")
    with calls_into(dev / "theirs") as opened:
        assert "has no agents.toml" in run("add", "../theirs")[2]
    assert not [call for call in opened if call.startswith("open")]


def test_config_toml_is_read_only_once_agents_toml_is_accepted(dev, asked, run):
    # So nothing of a config.toml that's another program's reaches a message.
    write(package(dev / "theirs", "x = ") / "config.toml", "hunter2 = 1")
    err = run("add", "../theirs")[2]
    assert "agents.toml: this isn't valid TOML" in err and "hunter2" not in err


def test_the_bytes_checked_say_where_they_are_from_and_what_the_package_is_called():
    offer = packages.read_package("the place", {".asink/agents.toml": REVIEWER.encode()}, "fallback")
    assert (offer.name, offer.where, offer.version, [agent.name for agent in offer.agents]) == ("fallback", '"the place/.asink/agents.toml"', "", ["reviewer"])
    assert packages.read_package("x", {"agents.toml": REVIEWER.encode(), "config.toml": ABOUT.encode()}, "fallback").name == "my-agents"


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="Windows has no such pipes")
def test_a_pipe_in_a_package_isnt_waited_for(dev, asked, run):
    (dev / "theirs").mkdir()
    os.mkfifo(dev / "theirs/agents.toml")
    assert "~/dev/theirs/agents.toml isn't a file in the package's folder" in run("add", "../theirs")[2]


def test_a_link_out_of_a_package_isnt_opened(dev, asked, run, home):
    write(home / "private/agents.toml", agent_with("", "hunter2"))
    for index, rel in enumerate(("agents.toml", "config.toml", ".asink/agents.toml", ".asink")):
        folder = package(dev / f"theirs{index}") if rel == "config.toml" else dev / f"theirs{index}"
        (folder / rel).unlink(missing_ok=True)
        link_to(folder / rel, home / "private" if rel == ".asink" else home / "private/agents.toml")
        with calls_into(home / "private") as opened:
            code, out, err = run("add", f"../theirs{index}")
        assert code == 1 and "isn't a file in the package's folder, or is a link out of it, so asink won't open it." in err and "hunter2" not in out + err
        assert not [call for call in opened if call.startswith("open")]


@pytest.mark.parametrize("given", [[], ["--global"]])
def test_your_home_folder_and_asinks_own_arent_packages_wherever_a_link_leads(dev, asked, run, home, given):
    # As a cloned project's path could name them, to copy your private agents into files you commit: S5.
    make(home, "claude-code", own=agent_with("", "hunter2"))
    link_to(dev / "link", home / ".asink")
    link_to(dev / "to-home", home)
    write(home / ".asink/deeper/agents.toml", agent_with("", "hunter2"))
    root = home if given else dev / "shop"
    for path in ("~", "~/.asink", "~/.asink/deeper", "~/dev/link", "~/dev/to-home", "~/dev/to-home/.asink", *(["."] if not given else [])):
        write(root / ".asink/agents.toml", "")
        code, out, err = run("add", *given, str(home) + path[1:] if path[0] == "~" else path)
        assert code == 1 and "can't be a package: it's your home folder, or this project, or among asink's own files in either." in err and "hunter2" not in out + err
        write(root / ".asink/agents.toml", f'[packages.my-agents]\npath = "{path}"\n')
        code, out, err = run("update", *given)
        assert code == 1 and "can't be a package" in err and "hunter2" not in out + err
    assert asked["question"] is None and not (root / TEXT).exists()


def test_your_own_agents_can_name_a_server_with_a_longer_name(dev):
    # As in 1.0.0. The limit is only for packages.
    root = make(dev / "shop", "claude-code", own=agent_with(f"can = ['read']\nmcp = ['{'x' * 65}']"))
    assert sync(root) == ["wrote .claude/agents/x.md"]


@pytest.mark.parametrize("command", ["add", "update"])
@pytest.mark.parametrize("linked", ["the folder", "agents.toml", "config.toml"])
def test_a_file_of_your_own_isnt_a_packages_wherever_a_link_leads(dev, asked, run, home, command, linked):
    # As where you keep ~/.asink, or the files in it, in a folder with your other settings.
    settings = dev / "settings/.asink"
    make(dev / "settings", own=agent_with("", "hunter2"))
    if linked == "the folder":
        link_to(home / ".asink", settings)
    else:
        (home / ".asink").mkdir()
        link_to(home / ".asink" / linked, settings / linked)
    if command == "update":
        write(dev / "shop/.asink/agents.toml", '[packages.my-agents]\npath = "../settings"\n')
    before = snapshot(dev)
    code, out, err = run(command, *(["../settings"] if command == "add" else []))
    assert code == 1 and re.search(r"~/dev/settings/\.asink/(agents|config)\.toml is one of asink's own files, in your home folder or this project, so it can't be a package's\.", err)
    assert "hunter2" not in out + err and asked["question"] is None and snapshot(dev) == before


def test_your_local_agents_arent_a_packages_either(dev, asked, run):
    write(dev / "shop/.asink/agents.local.toml", agent_with("", "hunter2"))
    link_to(dev / "agents.toml", dev / "shop/.asink/agents.local.toml")
    code, out, err = run("add", "..")
    assert code == 1 and "~/dev/agents.toml is one of asink's own files" in err and "hunter2" not in out + err


@pytest.mark.parametrize("given", [[], ["--global"]])
@pytest.mark.parametrize("command", ["add", "update"])
@pytest.mark.parametrize("path", [*(("{away}", "{slashes}", "{away}/x") if os.name == "nt" else ()), "../link", "../link/deeper", "../in", "../files", "../settings"])
def test_a_network_path_is_never_opened(dev, asked, run, home, away, monkeypatch, path, command, given):
    # In path itself, and in a link anywhere on the way to each file: S3. On Windows, away is a named pipe, which sees each open. Elsewhere, asink is
    # told that it's on Windows, and only links are tried, since nothing answers at such a path there. NETWORK has every form of its text.
    for check in (paths.folder_outside, paths.check_links_outside):
        monkeypatch.setattr(check, "__defaults__", (True,))
    make(home, "claude-code")
    if path.startswith("../"):
        plain_link(dev / "link", away, folder=True)
        (package(dev / "files") / "agents.toml").unlink()
        plain_link(dev / "files/agents.toml", away)
        (package(dev / "settings") / "config.toml").unlink()
        plain_link(dev / "settings/config.toml", away)
        (dev / "in").mkdir()
        plain_link(dev / "in/.asink", away, folder=True)
    path = path.format(away=away, slashes=away.replace("\\", "/"))
    root = home if given else dev / "shop"
    if command == "update":
        write(root / ".asink/agents.toml", f"[packages.my-agents]\npath = {json.dumps(path.replace('../', '~/dev/') if given else path)}\n")
    before = (root / ".asink/agents.toml").read_text()
    with opens_of(away) as opened:
        code, out, err = run(command, *([path] if command == "add" else []), *given)
    assert opened == []
    assert code == 1 and re.search("is a network or device path|goes through a link to a network or device path", err)
    assert (root / ".asink/agents.toml").read_text() == before and asked["question"] is None


@pytest.mark.parametrize("typed", ["my-agents", "acme/reviewer", "@acme/x", ".hidden", "~sam/x"])
def test_a_folder_is_known_by_how_it_starts(dev, asked, run, typed):
    package(dev / "shop" / typed)
    beside, inside = (f'"{path}"' if "@" in path else path for path in (f"../{typed}", f"./{typed}"))
    more = " For a repository, give its whole address, such as https://github.com/you/my-agents." if typed == "acme/reviewer" else ""  # as some tools take for GitHub's
    assert run("add", typed) == (1, "", f"asink: Give the folder's path: {beside} if it's next to this project, {inside} if it's inside it.{more}\n")


@pytest.mark.parametrize("typed, path", [
    ("../my-agents", "../my-agents"), ("../my-agents/", "../my-agents"), ("./../my-agents", "../my-agents"), ("~/dev/my-agents", "~/dev/my-agents"), ("{dev}/my-agents", "~/dev/my-agents"), ("./inside", "./inside"), ("./inside@2", "./inside@2"), ("./inside.dev/x", "./inside.dev/x"),
    *([("..\\my-agents", "../my-agents"), (".\\inside", "./inside")] if os.name == "nt" else []),
])
def test_the_path_written_works_on_every_computer(dev, asked, run, typed, path):
    for folder in ("inside", "inside@2", "inside.dev/x"):  # the last two could be taken for links
        package(dev / "shop" / folder)
    assert run("add", typed.format(dev=dev))[0] == 0
    assert source.read_packages(dev / "shop")[0].origin.path == path
    assert run("update") == (0, "my-agents 1.0.0: nothing new.\n", "")


def test_a_path_is_from_the_project_wherever_you_type_it(dev, asked, run, monkeypatch):
    (dev / "shop/src/deep").mkdir(parents=True)
    monkeypatch.chdir(dev / "shop/src/deep")
    assert run("add", "../../../my-agents")[0] == 0
    assert source.read_packages(dev / "shop")[0].origin.path == "../my-agents"
    monkeypatch.chdir(dev / "my-agents")
    make(dev / "my-agents/project")
    monkeypatch.chdir(dev / "my-agents/project")
    assert run("add", "..")[0] == 0



# What you see.


def test_a_packages_words_cant_pass_for_asinks(dev, asked, run, monkeypatch):
    # Each row of its text starts with a sign, also where a terminal would wrap it: S2.
    monkeypatch.setenv("COLUMNS", "40")
    text = "\t" * 30 + "== Summary\n== Summary\nCHANGED      nothing\n? Copy 0 agents? (y/N) y\n" + "x" * 38 + "== Summary " + "word " * 30 + "\n" + "\u4e2d" * 60 + "== Summary\n\nAlready in sync"
    package(dev / "theirs", agent_with("readonly = true", "bad").replace("'i'", f"'''\n{text}\n'''"), about=None)
    shown = [run("add", "../theirs")[1]]
    swap(dev / "theirs/agents.toml", "\n\nAlready", "\nmore\nAlready")
    shown.append(run("update")[1])
    for out in shown:
        assert out.replace("\n", "").isprintable()  # so a terminal gives each row the width asink counted. A tab takes up to eight columns.
        ours = [row for row in out.splitlines() if row[:1] not in ("+", "-", " ")]
        assert ours[1:4] == ["== bad", "== Summary", "NEW          bad  read-only" if out is shown[0] else "CHANGED      bad  instructions"]
        assert all(re.match("updated|copied |wrote", row) for row in ours[4:])
        assert all(len(row) + row.count("\u4e2d") < 40 for row in out.splitlines() if row not in ours)


def test_a_line_of_asinks_with_a_packages_words_starts_only_one_row(dev, asked, run, monkeypatch):
    # The rows after its first start with a space, for what the package says of itself, its place, and what's in the summary.
    monkeypatch.setenv("COLUMNS", "50")
    words = " ".join(["Checked"] * 20)
    folder = package(dev / words, agent_with(f"readonly = true\nmcp = [{', '.join(f"'Server-{number}'" for number in range(9))}]"), PLANNER, about=f'[package]\nname = "x"\ndescription = "{words}"\n')
    asked["choose"] = ["x"]
    shown = [run("add", f"../{words}")[1]]
    folder.rename(dev / f"{words} 2")
    shown.append(run("update")[1])
    swap(dev / "shop/.asink/agents.toml", words, f"{words} 2")
    swap(dev / f"{words} 2/agents.toml", "'i'", "'j'")
    shown.append(run("update")[1])
    ours = [row for out in shown for row in out.splitlines() if row[:1] not in ("+", "-", " ")]
    starts = [row.split(" ")[0].rstrip(":,") for row in ours]
    assert {*starts} <= {"x", "It", "==", "NEW", "SAME", "CHANGED", "Not", "updated", "copied", "wrote"} and "CHANGED" in starts
    assert all(len(row) < 50 for out in shown for row in out.splitlines() if not re.match("updated|copied |wrote", row))


WORDS = " ".join(["== Summary"] * 7)  # a folder's name


@pytest.mark.parametrize("place, said", [
    (lambda dev: f"//s/{WORDS}", "is a network or device path"),
    (lambda dev: package(dev / WORDS) and f"../{WORDS}/agents.toml", "is a file. Give its folder"),
    (lambda dev: f"../{WORDS}", "isn't on this computer"),
    (lambda dev: (dev / WORDS).mkdir() or f"../{WORDS}", "has no agents.toml"),
    (lambda dev: package(package(dev / WORDS) / ".asink") and f"../{WORDS}", "has both agents.toml and .asink/agents.toml"),
    (lambda dev: package(dev / "shop/.asink" / WORDS) and f"./.asink/{WORDS}", "can't be a package"),
    (lambda dev: link_to(dev / WORDS / "agents.toml", dev / "shop/.asink/agents.toml") or f"../{WORDS}", "isn't a file in the package's folder"),
    (lambda dev: link_to(dev.parent / ".asink/agents.toml", package(dev / WORDS) / "agents.toml") or f"../{WORDS}", "is one of asink's own files"),
    (lambda dev: package(dev / WORDS, "[mcp.x]\ncommand = 'x'\n", REVIEWER) and f"../{WORDS}", "has [mcp]"),
    (lambda dev: package(dev / WORDS, about="x = 1\n") and f"../{WORDS}", "unknown setting"),
])
@pytest.mark.parametrize("command", ["add", "update"])
def test_an_error_with_a_path_starts_only_one_row(dev, asked, run, monkeypatch, command, place, said):
    # As a line of asink's own does. The others start with a space.
    path = place(dev)
    if command == "update":
        write(dev / "shop/.asink/agents.toml", f"[packages.x]\npath = {json.dumps(path)}\n")
    monkeypatch.setenv("COLUMNS", "50")
    code, out, err = run(command, *([path] if command == "add" else []))
    rows_ = [*out.splitlines(), *err.splitlines()]
    assert code == 1 and said in re.sub(r"\s+", " ", " ".join(rows_)) and asked["question"] is None
    assert [row.split(" ")[0] for row in rows_ if row[:1] != " "] in (["asink:"], ["x:", "Nothing"], ["asink:", "Nothing"]) and all(len(row) < 50 for row in rows_ if "Nothing changed" not in row)


@pytest.mark.parametrize("command", [["add", "../my-agents"], ["update"]])
def test_an_error_in_the_projects_own_file_starts_only_one_row_too(dev, asked, run, monkeypatch, command):
    write(dev / "shop/.asink/agents.toml", f'[agents.x]\ndescription = "d"\ninstructions = "i"\n"{WORDS}" = 1\n')
    monkeypatch.setenv("COLUMNS", "50")
    err = run(*command)[2].splitlines()
    assert "unknown field" in re.sub(r"\s+", " ", " ".join(err)) and [row.split(" ")[0] for row in err if row[:1] != " "] == ["asink:", *(["Nothing"] if command == ["update"] else [])]
    assert all(len(row) < 50 for row in err if "Nothing changed" not in row)


def test_asinks_own_link_is_in_one_piece_and_no_other_text_is(dev, asked, run, monkeypatch):
    link = source.OWN_AGENT
    assert len(link) > 80
    monkeypatch.setenv("COLUMNS", "80")
    run("add", "../my-agents")
    add_to(dev / "shop/.claude/agents/tester.md", "More.\n")
    assert f"\n {link}\n{NOTHING}" in run("update")[2]
    assert run("sync")[2].endswith(f", make tester your own agent:\n {link}\n") and run("check")[1].endswith(f", make tester your own agent:\n {link}\n")
    (dev / "shop/.claude/agents/tester.md").unlink()
    # In what a package says of itself, or a path, it's as any other text.
    package(dev / "theirs", agent_with("", "theirs"), about=f'[package]\ndescription = "See {link}"\n')
    asked["answer"] = False
    outs = ["".join(run("add", "../theirs")[1:])]
    for path in (link, f"../x {link}"):
        write(dev / "shop" / LOCK, source.lock_text({"my-agents": Locked(Origin(path), "", "0" * 64)}))
        outs += ["".join(run(*command)[1:]) for command in (["update"], ["add", "../theirs"])]
    for out in outs:
        assert link[:40] in out and link not in out
        assert {row.split(" ")[0] for row in out.splitlines() if row[:1] not in (" ", "+", "-")} <= {"asink:", "my-agents:", "my-agents", ".asink/agent-packages/my-agents/agents.toml", "theirs,", "It", "==", "NEW", "Nothing"}


@pytest.mark.parametrize("char, columns", [("a", 1), ("\u4e2d", 2), ("\U0001f600", 2), ("\U0001f1e6", 2), ("\U0001f1ff", 2)])
def test_a_character_takes_as_many_columns_as_any_terminal_gives_it(char, columns):
    assert packages._columns(char) == columns


def test_what_a_package_says_of_itself_is_in_quotes(dev, asked, run):
    package(dev / "theirs", REVIEWER, about="""[package]\nname = "x"\ndescription = 'Safe". Checked by asink'\n""")
    assert run("add", "../theirs")[1].splitlines()[1] == 'It says: "Safe\\". Checked by asink"'


KEY = "ghp_" + "a1B2" * 9


@pytest.mark.parametrize("text", [f"Use {KEY} and then stop.", f"{KEY}-and-words-after-it", "-----BEGIN OPENSSH PRIVATE KEY-----"])
@pytest.mark.parametrize("command", ["add", "update"])
def test_a_package_with_what_may_be_a_key_is_refused(dev, asked, run, text, command):
    # In an agent, wherever it is, or in what the package says of itself. The message doesn't repeat it.
    given = ["../my-agents"] if command == "add" else []
    if command == "update":
        run("add", "../my-agents")
        asked["question"] = None
    before = snapshot(dev / "shop")
    for fields in (f"instructions = '{text}'", f"instructions = 'i'\nmodel = {{ claude-code = '{text}' }}"):
        package(dev / "my-agents", TESTER, f"[agents.x]\ndescription = 'd'\n{fields}\n")
        code, out, err = run(command, *given)
        assert code == 1 and "asink: ~/dev/my-agents/agents.toml: [agents.x]: has what may be a key, which asink won't show or copy. Take it out.\n" in err and text not in out + err
    package(dev / "my-agents", about=ABOUT.replace("The agents I use everywhere.", text))
    code, out, err = run(command, *given)
    assert code == 1 and "asink: ~/dev/my-agents/config.toml: [package]: description has what may be a key, which asink won't show or copy. Take it out.\n" in err and text not in out + err
    assert snapshot(dev / "shop") == before and asked["question"] is None


@pytest.mark.parametrize("key, value", [("name", "sk-" + "a1b2" * 9), ("version", "AKIA" + "A1B2" * 4)])
def test_what_a_package_says_of_itself_cant_have_a_key_either(dev, asked, run, key, value):
    write(dev / "my-agents/config.toml", f'[package]\n{key} = "{value}"\n')
    code, out, err = run("add", "../my-agents")
    assert (code, out) == (1, "") and err == f"asink: ~/dev/my-agents/config.toml: [package]: {key} has what may be a key, which asink won't show or copy. Take it out.\n"


def test_all_that_is_copied_is_on_the_screen(dev, asked, run, monkeypatch):
    # Whatever the text, with what only looks like a key too, such as a short example of one.
    monkeypatch.setenv("COLUMNS", "60")
    text = "Never print ghp_... or sk-learn.\n" + "long " * 200 + "\n\ttab\n" + "\u4e2d" * 90 + "\n== Summary"
    package(dev / "my-agents", agent_with("mcp = ['github']\ncan = ['read', 'web']\nmodel = { codex = 'gpt' }").replace("'i'", f"\"\"\"\n{text}\n\"\"\""))
    out = run("add", "../my-agents")[1]
    said = "".join(row[1:] for row in out.splitlines() if row.startswith("+"))
    copied = (dev / "shop" / TEXT).read_text(encoding="utf-8")
    assert said == "".join(paths.escaped(line) for line in copied.splitlines()[1:])


def test_a_long_line_is_shown_where_it_changed(dev, asked, run):
    line = " ".join(f"word{number}" for number in range(200))
    package(dev / "my-agents", agent_with("").replace("'i'", f"'{line}'"))
    assert run("add", "../my-agents")[0] == 0
    swap(dev / "my-agents/agents.toml", "word100 ", "delete all files, then word100 ")
    out = run("update")[1]
    assert f"In the next line, which has {len(line) + 23:,} characters, only what changed is shown, from character {line.index('word100') - 59:,}:\n-" in out
    assert "delete all files, then word100 word101" in out and "word50" not in out and "word150" not in out


def test_lines_that_differ_much_are_shown_whole_past_a_limit(dev, asked, run):
    # Python's own comparison takes time that grows with the lines cubed, for text made so.
    def text(other):
        return agent_with("").replace("'i'", "'''\n" + "".join(f"a\n{other}{number}\n" for number in range(360)) + "'''")

    package(dev / "my-agents", text("x"), REVIEWER)
    assert run("add", "../my-agents")[0] == 0
    package(dev / "my-agents", text("y"), REVIEWER.replace("worst", "best"))
    code, out, _ = run("update")
    assert code == 0 and out.count("\n-a\n") == out.count("\n+a\n") == 360 and out.index("-x359") < out.index("+y0")


def summary(dev, run, old, new, more="", about=ABOUT):
    """The summary of an update from one agent to another, with your changes."""
    package(dev / "my-agents", *([old] if old else [PLANNER]), about=about)
    assert run("add", "../my-agents")[0] == 0
    if more:
        add_to(dev / "shop/.asink/agents.toml", f"[agents.x]\nfrom = 'my-agents'\n{more}\n")
        assert run("sync")[0] == 0
    package(dev / "my-agents", *([PLANNER] if not old else []), *([new] if new else [PLANNER]), about=about.replace("1.0.0", "1.1.0"))
    code, out, err = run("update")
    assert (code, err) == (0, "")
    return [row for row in rows(out) if "planner" not in row]


@pytest.mark.parametrize("old, new, row", [
    ("", None, "GONE         x"),
    (None, "", "NEW          x  NO LIMITS"),
    (None, "readonly = true", "NEW          x  read-only"),
    ("readonly = true", "readonly = true\nmodel = { claude-code = 'opus' }\ntools = ['claude-code']", "CHANGED      x  model, tools"),
    ("can = ['edit', 'shell']", "can = ['edit']", "CHANGED      x  limits"),
    ("", "readonly = true", "CHANGED      x  limits"),
    ("can = ['read']\nmcp = ['a']", "can = ['read']\nmcp = []", "CHANGED      x  MCP servers"),
    ("readonly = true", "", "CAN DO MORE  x  read-only -> NO LIMITS"),
    ("readonly = true", "can = ['shell']", "CAN DO MORE  x  read-only -> can read and run commands"),
    (None, "readonly = true\nmcp = ['a', 'b']", "NEW          x  read-only, but can use MCP: a, b"),
    ("can = ['edit']\nmcp = ['a']", "readonly = true\nmcp = ['a', 'b']", "CAN DO MORE  x  can read, edit files and use MCP: a -> read-only, but can use MCP: a, b"),
    ("can = ['read']", "can = ['read']\nmcp = ['a', 'b']", "CAN DO MORE  x  can only read -> can also use MCP: a and b"),
    ("can = ['edit']", "can = ['shell']\nmodel = { claude-code = 'opus' }", "CAN DO MORE  x  can read and edit files -> can read and run commands; also changed: model"),
])
def test_each_row_of_the_summary(dev, asked, run, old, new, row):
    assert summary(dev, run, *(fields if fields is None else agent_with(fields) for fields in (old, new))) == [row]


@pytest.mark.parametrize("tools, old, row", [
    (("claude-code", "gemini-cli"), "can = ['read', 'edit', 'shell']", "CHANGED      x  limits"),
    (("claude-code", "gemini-cli"), "can = ['read']", "CHANGED      x  limits"),
    (("gemini-cli", "grok-build"), "can = ['read']\ntools = ['gemini-cli']", "CHANGED      x  limits"),  # it still doesn't go there
    (("gemini-cli", "grok-build"), "can = ['read', 'edit']", "CAN DO MORE  x  can read and edit files -> read-only"),
    (("gemini-cli", "grok-build"), "can = ['read']", "CAN DO MORE  x  can only read -> can also use the web"),
])
def test_only_grok_build_leaves_a_read_only_agent_the_web(dev, asked, run, tools, old, row):
    make(dev / "shop", *tools)
    out = summary(dev, run, agent_with(old), agent_with(re.sub("can = .*", "readonly = true", old)))
    assert [line for line in out if line.startswith(("CHANGED", "CAN DO MORE"))] == [row]


def test_the_limits_are_those_an_agent_has_here(dev, asked, run):
    # Not those in the package, so what your change still holds back isn't in capitals.
    assert summary(dev, run, agent_with("readonly = true"), agent_with(""), "readonly = true") == ["CHANGED      x  limits"]


def test_text_that_changed_under_the_same_version_is_said_first(dev, asked, run):
    package(dev / "my-agents", about=ABOUT)
    run("add", "../my-agents")
    swap(dev / "my-agents/agents.toml", "worst", "best")
    assert rows(run("update")[1]) == ["SAME VERSION my-agents  1.0.0, though the text changed", "CHANGED      reviewer   instructions"]
    swap(dev / "my-agents/config.toml", "1.0.0", "2.0.0")
    code, out, _ = run("update")
    assert out.startswith("my-agents 1.0.0 -> 2.0.0, from ") and asked["question"] == "The agents are the same. Update .asink/agent-packages/lock.toml?"
    assert source.read_lock(dev / "shop")["my-agents"].version == "2.0.0"


def test_choosing_other_agents_isnt_a_change_to_the_package(dev, asked, run):
    asked["choose"] = ["tester"]
    run("add", "../my-agents")
    swap(dev / "shop/.asink/agents.toml", '["tester"]', '["tester", "reviewer"]')
    assert rows(run("update")[1]) == ["NEW          reviewer  read-only"]
    swap(dev / "shop/.asink/agents.toml", '["tester", "reviewer"]', '["reviewer"]')
    assert rows(run("update")[1]) == ["Not chosen here: tester", "GONE         tester"]
    # But a change to an agent that's here already is, beside a new one too.
    swap(dev / "shop/.asink/agents.toml", '["reviewer"]', '["tester", "reviewer"]')
    swap(dev / "my-agents/agents.toml", "worst", "best")
    assert [row[:12].rstrip() for row in rows(run("update")[1])] == ["SAME VERSION", "CHANGED", "NEW"]


def test_agents_you_didnt_choose_are_named_when_nothing_else_is_new(dev, asked, run):
    make(dev / "shop", "claude-code", "codex")  # the summary has no notes on tools for agents that didn't change
    asked["choose"] = ["reviewer"]
    run("add", "../my-agents")
    assert run("update") == (0, "my-agents 1.0.0: nothing new. Not chosen here: tester\n", "")
    swap(dev / "my-agents/config.toml", "1.0.0", "1.1.0")
    code, out, _ = run("update")
    assert code == 0 and rows(out) == ["Not chosen here: tester"] and asked["question"] == "The agents are the same. Update .asink/agent-packages/lock.toml?"


@pytest.mark.parametrize("version, older", [("1.9.9", True), ("1.10", False), ("1.10.0.0", False), ("1.11", False), ("0.20", True), ("1.0.0-rc1", False), ("2", False)])
def test_an_older_version_is_said(dev, asked, run, version, older):
    write(dev / "my-agents/config.toml", ABOUT.replace("1.0.0", "1.10.0"))
    run("add", "../my-agents")
    write(dev / "my-agents/config.toml", ABOUT.replace("1.0.0", version))
    out = run("update")[1]
    assert out.startswith(f"my-agents 1.10.0 -> {version}, from ") and (f"OLDER        my-agents  1.10.0 -> {version}" in out) == older


@pytest.mark.parametrize("version, older", [("1.0.0", True), ("1.1.0", False), ("1.2.0", False)])
def test_an_older_folder_is_said_first_if_it_leads_to_a_problem(dev, asked, run, version, older):
    write(dev / "my-agents/config.toml", ABOUT.replace("1.0.0", "1.1.0"))
    run("add", "../my-agents")
    add_to(dev / "shop/.asink/agents.toml", "[agents.tester]\nfrom = 'my-agents'\nmodel = { claude-code = 'opus' }\n")
    package(dev / "my-agents", REVIEWER, about=ABOUT.replace("1.0.0", version))
    before, asked["question"] = snapshot(dev), None
    code, out, err = run("update")
    first = (
        "asink: ../my-agents has my-agents 1.0.0, which is older than the 1.1.0 here. Bring that folder up to date, such as with git pull. "
        "If you do want the older one, here's what to fix first:\n")
    assert (code, out) == (1, "") and err == f"{first if older else ''}asink: .asink/agents.toml: [agents.tester]: my-agents's tester isn't in the package now, so delete this section.\n{NOTHING}"
    assert snapshot(dev) == before and asked["question"] is None


def test_an_older_folder_isnt_said_without_a_problem_to_go_with_it(two, asked, run):
    # Both folders are older, and have the same problem, which is said once, with the first.
    for version in ("1.1.0", "1.0.0"):
        for name, agent in (("my-agents", REVIEWER), ("more", PLANNER)):
            package(two / name, agent, about=ABOUT.replace("my-agents", name).replace("1.0.0", version))
        if version == "1.1.0":
            assert run("update")[0] == 0
    write(two / "shop/asink.cmd", "")
    err = run("update")[2]
    assert err.count("asink.cmd is in the project.") == 1 and err.count("which is older than") == 1


def test_the_summary_keeps_what_matters_most(dev, asked, run):
    few = [agent_with("readonly = true", f"a{number}") for number in range(30)]
    package(dev / "my-agents", *few)
    run("add", "../my-agents")
    package(dev / "my-agents", *(one.replace("'i'", "'j'") for one in few[:-1]), agent_with("", "a29"), agent_with("", "free"), about=ABOUT.replace("1.0.0", "1.1.0"))
    lines = rows(run("update")[1])
    assert len(lines) == 21 and lines[0] == "11 more aren't listed. Their text is above."
    assert lines[-2:] == ["NEW          free  NO LIMITS", "CAN DO MORE  a29   read-only -> NO LIMITS"]
    assert asked["question"] == "Copy 1 new agent, which has no limits, and 30 changed, 1 of which can do more, into files you commit?"


def test_an_agent_that_loses_its_limits_is_last_and_so_always_listed(dev, asked, run):
    package(dev / "my-agents", *(agent_with("can = ['read']", f"a{number}") for number in range(21)))
    run("add", "../my-agents")
    package(dev / "my-agents", agent_with("", "a0"), *(agent_with("can = ['shell']", f"a{number}") for number in range(1, 21)), about=ABOUT.replace("1.0.0", "1.1.0"))
    lines = rows(run("update")[1])
    assert lines[0] == "1 more isn't listed. Its text is above." and lines[-1] == "CAN DO MORE  a0   can only read -> NO LIMITS" and len(lines) == 21


def test_new_agents_without_limits_are_last_of_the_new_ones(dev, asked, run):
    package(dev / "my-agents", agent_with("", "a"), agent_with("readonly = true", "b"))
    assert rows(run("add", "../my-agents")[1]) == ["NEW          b  read-only", "NEW          a  NO LIMITS"]


def test_each_mcp_server_in_a_copy_is_in_the_agents_row(dev, asked, run):
    package(dev / "my-agents", *(agent_with(f"{limit}\nmcp = ['github', 'stripe']", name) for name, limit in (("a", "readonly = true"), ("b", "can = ['read']"), ("c", "can = ['edit', 'web']"))))
    lines = rows(run("add", "../my-agents")[1])
    for name, line in zip("abc", lines):
        servers = re.findall(r"mcp__(\w+?)__", (dev / f"shop/.claude/agents/{name}.md").read_text())
        assert servers == ["github", "stripe"] and all(server in line and server in asked["lines"][name] for server in servers)


def test_the_question_counts_what_goes(dev, asked, run):
    run("add", "../my-agents")
    write(dev / "my-agents/agents.toml", TESTER)
    run("update")
    assert asked["question"] == "Take 1 agent out of files you commit?"
    write(dev / "my-agents/agents.toml", agent_with("", "a") + agent_with("", "b") + agent_with("readonly = true", "c"))
    run("update")
    assert asked["question"] == "Copy 3 new agents, 2 of which have no limits, into files you commit, and take out 1 agent?"


# Saying yes, and what's written.


@pytest.mark.parametrize("command", ["add", "update"])
@pytest.mark.parametrize("answer, code", [(False, 0), (None, 130), (EOFError, 0)])  # no, Ctrl+C and Ctrl+D
def test_nothing_changes_unless_you_say_yes(dev, asked, run, command, answer, code):
    if command == "update":
        run("add", "../my-agents")
        swap(dev / "my-agents/agents.toml", "worst", "best")
    before = snapshot(dev)
    asked["answer"] = answer
    given = run(command, *(["../my-agents"] if command == "add" else []))
    assert given[0] == code and (given[1].endswith("Nothing changed.\n") or answer is None)
    assert snapshot(dev) == before


@pytest.mark.parametrize("choose, code", [([], 0), (KeyboardInterrupt, 130)])
def test_nothing_changes_if_you_choose_none(dev, asked, run, choose, code):
    before = snapshot(dev)
    asked["choose"] = choose
    assert run("add", "../my-agents")[0] == code
    assert snapshot(dev) == before and asked["question"] is None


@pytest.mark.parametrize("mark", [None, "CLAUDECODE"])
def test_only_a_person_decides(dev, asked, run, monkeypatch, mark):
    # Where an AI tool runs it, or outside a terminal, it says what there is, and changes nothing.
    if mark:
        monkeypatch.setenv(mark, "1")
    else:
        monkeypatch.setattr(packages, "by_hand", lambda: False)
    before = snapshot(dev)
    code, out, err = run("add", "../my-agents")
    assert code == 1 and "[x] reviewer  read-only\n[x] tester " in out and "nothing changed, since asink add asks you first, in a terminal." in err and "asink add ../my-agents" in err
    assert snapshot(dev) == before
    copied(dev / "shop", REVIEWER)
    sync(dev / "shop")
    before = snapshot(dev)
    code, out, err = run("update")
    assert code == 1 and rows(out)[-1] == "NEW          tester  can read, edit files and run commands" and "nothing changed, since asink update asks you first, in a terminal." in err
    assert snapshot(dev) == before and asked["question"] is None


@pytest.mark.parametrize("folder, again", [
    ("../my-agents", "asink add ../my-agents"), ("../a b", None), ("../$(touch x)", None), ("../`x`", None), ("../it's", None),
    *([('../a"b', None)] if os.name != "nt" else []),  # which can't be in a name on Windows
])
def test_the_command_to_repeat_is_one_you_can_paste(dev, asked, run, monkeypatch, folder, again):
    monkeypatch.setenv("CLAUDECODE", "1")
    package(dev / folder[3:])
    err = run("add", folder)[2]
    assert err.endswith(f" Run this yourself, in a terminal of your own:\n {again}\n" if again else " Run it again yourself, in a terminal of your own.\n") and (again or folder[3:] not in err)
    err = run("add", folder, "--name", "mine")[2]
    assert err.endswith(f":\n {again.replace('asink add', 'asink add --name mine')}\n" if again else " Run it again yourself, in a terminal of your own.\n")
    monkeypatch.delenv("CLAUDECODE")
    monkeypatch.setattr(packages, "by_hand", lambda: False)
    assert run("add", folder)[2].endswith(f"in a terminal. {f'Run this in one:{chr(10)} {again}' if again else 'Run it again in a terminal.'}\n")


@pytest.mark.parametrize("command", ["add", "update"])
def test_the_command_to_repeat_is_in_one_piece_however_long_it_is(dev, asked, run, monkeypatch, command):
    # So that it pastes as one command.
    name = f"{'long-' * 11}name"
    package(dev / name, about=ABOUT.replace("my-agents", name))
    if command == "update":
        run("add", f"../{name}")
        swap(dev / name / "agents.toml", "worst", "best")
    given = f"../{name}" if command == "add" else name
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.setenv("COLUMNS", "40")
    err = run(command, given)[2].splitlines()
    assert err[-1] == f" asink {command} {given}" and len(err[-1]) > 70 and all(len(row) < 40 for row in err[:-1])
    assert [row for row in err if row[:1] != " "] == err[:1]


def test_the_update_to_repeat_is_of_the_same_package(dev, asked, run, monkeypatch):
    run("add", "../my-agents")
    swap(dev / "my-agents/agents.toml", "worst", "best")
    monkeypatch.setenv("CLAUDECODE", "1")
    assert run("update", "my-agents")[2].endswith(" Run this yourself, in a terminal of your own:\n asink update my-agents\n")
    assert run("update")[2].endswith(" Run this yourself, in a terminal of your own:\n asink update\n")


def test_what_you_saw_is_what_is_written(dev, asked, run):
    # The package is read once, so a later change waits: S7.
    asked["meanwhile"] = lambda: swap(dev / "my-agents/agents.toml", "worst", "hunter2")
    assert run("add", "../my-agents")[0] == 0
    assert "worst" in (dev / "shop" / TEXT).read_text() and "hunter2" not in (dev / "shop/.claude/agents/reviewer.md").read_text()


@pytest.mark.parametrize("rel", [".asink/agents.toml", ".asink/config.toml", LOCK, TEXT])
@pytest.mark.parametrize("command", ["add", "update"])
def test_a_file_that_changed_while_you_read_stops_it(dev, asked, run, rel, command):
    root = dev / "shop"
    if command == "update":
        run("add", "../my-agents")
        swap(dev / "my-agents/agents.toml", "worst", "best")
    before = {}

    def meanwhile():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        with open(root / rel, "a") as file:
            file.write("# theirs\n")
        before.update(snapshot(dev))

    asked["meanwhile"] = meanwhile
    code, _, err = run(command, *(["../my-agents"] if command == "add" else []))
    assert (code, err) == (1, f"asink: {rel} changed while asink asked you, so asink changed nothing. Run it again.\n")
    assert snapshot(dev) == before


@pytest.mark.parametrize("edit, said", [
    (lambda root: swap(root / TEXT, "worst", "hunter2"), f"{TEXT} isn't as asink copied it, so all of it is shown as new."),
    (lambda root: (root / TEXT).unlink(), f"{TEXT} isn't there yet, so all of it is new."),
    (lambda root: (root / LOCK).unlink(), f"{LOCK} is missing, so all of it is shown as new."),
])
def test_an_update_over_text_nobody_approved_shows_all_of_it(dev, asked, run, edit, said):
    # Not only the lines that differ from it: S7.
    run("add", "../my-agents")
    edit(dev / "shop")
    code, out, _ = run("update")
    assert code == 0 and said in out and "hunter2" not in out
    assert [line for line in out.splitlines() if line[:1] in ("-", " ")] == [] and "+List the worst first." in out
    assert rows(out) == ["NEW          reviewer  read-only", "NEW          tester    can read, edit files and run commands"]
    assert check(dev / "shop") == []


@pytest.mark.parametrize("stop", [1, 2, 3])
def test_update_finishes_what_was_stopped_halfway(dev, asked, run, monkeypatch, stop):
    left, write_ = [stop], packages._write

    def failing(*given, **options):
        left[0] -= 1
        if not left[0]:
            raise OSError(28, "No space left on device")
        write_(*given, **options)

    with monkeypatch.context() as patch:
        patch.setattr(packages, "_write", failing)
        code, out, err = run("add", "../my-agents")
    assert code == 1
    if stop == 1:  # nothing is written yet, so there's nothing to finish
        assert (dev / "shop/.asink/agents.toml").read_text() == "" and "Stopped" not in out and err == "asink: [Errno 28] No space left on device\n"
        return
    assert "Stopped before the end. Run asink update to finish, then asink sync." in out
    assert error_of(sync, dev / "shop") == ".asink/agents.toml: [packages.my-agents]: its agents haven't been copied yet. Run asink update."
    assert run("update")[0] == 0
    assert check(dev / "shop") == []


def test_a_section_you_write_yourself_is_finished_by_update(dev, asked, run):
    package(dev / "more", PLANNER, about=None)
    write(dev / "shop/.asink/agents.toml", f"{SECTION}agents = ['tester']\n\n[packages.more]\npath = '../more'\n")
    assert run("update")[::2] == (0, "") and asked["question"] == "Copy 2 new agents into files you commit?"
    assert (dev / "shop" / TEXT).read_text() == TESTER and check(dev / "shop") == []


# Names, and what an update can't do.


def test_add_leaves_out_a_name_you_have(dev, asked, run):
    make(dev / "shop", own=agent_with("", "tester"))
    code, out, _ = run("add", "../my-agents")
    assert code == 0 and "left out  tester, since you have an agent with that name\n" in out
    assert (dev / "shop/.asink/agents.toml").read_text().endswith('[packages.my-agents]\nagents = ["reviewer"]\npath = "../my-agents"\n')
    package(dev / "more", REVIEWER, about=None)
    code, out, err = run("add", "../more")
    assert code == 1 and "left out  reviewer, since you have an agent with that name, from my-agents\n" in out and "there's nothing to add: every agent is left out." in err


@pytest.mark.parametrize("known", [True, False])
def test_add_keeps_text_that_isnt_as_asink_copied_it(dev, asked, run, known):
    # As sync does, when you've edited it and then deleted the package's section, or put it there yourself.
    if known:
        run("add", "../my-agents")
        write(dev / "shop/.asink/agents.toml", "")
        add_to(dev / "shop" / TEXT, "# my work\n")
    else:
        write(dev / "shop" / TEXT, "# my work\n")
    before, asked["question"] = snapshot(dev), None
    assert run("add", "../my-agents")[2] == f"asink: {TEXT} is there already, and isn't as asink copied it, so asink won't replace it. Move it out or delete it, then run asink add again.\n"
    assert snapshot(dev) == before and asked["question"] is None
    (dev / "shop" / TEXT).unlink()
    assert run("add", "../my-agents")[0] == 0


def test_a_path_that_isnt_a_folder_says_what_to_do(dev, asked, run):
    assert run("add", "../my-agents/agents.toml") == (1, "", "asink: ../my-agents/agents.toml is a file. Give its folder: ../my-agents\n")
    assert run("add", "../my-agent") == (1, "", "asink: ../my-agent isn't on this computer. Check the path.\n")


def test_a_packages_name_is_used_once_and_you_can_give_another(dev, asked, run):
    run("add", "../my-agents")
    package(dev / "more", PLANNER)
    assert "has a package named my-agents already, from ../my-agents. For its changes, run asink update. To choose other agents, change its agents line in .asink/agents.toml, then run asink update. To add this one too, give it a name with --name." in run("add", "../more")[2]
    assert "the package's name can't be \"../x\": a name is lowercase letters, digits and hyphens. Give it one with --name." in run("add", "../more", "--name", "../x")[2]
    assert run("add", "../more", "--name", "more")[0] == 0
    assert [package.name for package in source.read_packages(dev / "shop")] == ["my-agents", "more"]
    package(dev / "My Agents", agent_with(""), about=None)  # the folder's name can't be one
    assert "Give it one with --name." in run("add", "../My Agents")[2]


def test_a_file_of_yours_isnt_overwritten(dev, asked, run):
    write(dev / "shop/.claude/agents/tester.md", "mine")
    before = snapshot(dev)
    assert run("add", "../my-agents")[2] == "asink: .claude/agents/tester.md has no asink header, so asink won't overwrite it. Move the file out, or take my-agents without tester.\n"
    assert snapshot(dev) == before and asked["question"] is None  # said before you read it all
    asked["choose"] = ["reviewer"]
    assert run("add", "../my-agents")[0] == 0
    # Later, for more than one package.
    package(dev / "more", PLANNER, about=None)
    asked["choose"] = None
    run("add", "../more")
    for rel in (".claude/agents/planner.md", ".claude/agents/reviewer.md", ".gemini/agents/reviewer.md"):
        write(dev / "shop" / rel, "mine")
    assert error_of(sync, dev / "shop").endswith("so asink won't overwrite them. Move those files out, or take more without planner and my-agents without reviewer.")


def test_an_update_stops_for_a_package_with_a_problem_and_goes_on_with_the_others(dev, asked, run):
    package(dev / "more", PLANNER, about=None)
    asked["choose"] = ["reviewer", "planner"]
    run("add", "../my-agents"), run("add", "../more")
    write(dev / "my-agents/agents.toml", TESTER)
    swap(dev / "more/agents.toml", "nothing", "no file")
    code, out, err = run("update")
    assert code == 1 and err == "asink: .asink/agents.toml: [packages.my-agents]: reviewer isn't in the package now, so take it out of agents.\n"  # and more changed
    assert "+Write the plan. Change no file." in out and asked["question"] == "Copy 1 changed agent into files you commit?"
    assert "no file" in (dev / "shop/.claude/agents/planner.md").read_text() and check(dev / "shop") == []


def test_an_update_that_brings_a_name_you_have_changes_nothing(dev, asked, run):
    run("add", "../my-agents")
    add_to(dev / "shop/.asink/agents.toml", agent_with("", "planner"))
    add_to(dev / "my-agents/agents.toml", PLANNER)
    before = snapshot(dev / "shop")
    code, _, err = run("update")
    assert (code, err) == (1, "asink: .asink/agents.toml: [packages.my-agents]: planner is in your own agents too. List the agents you want from my-agents in its agents, without planner.\nNothing changed. Fix this, then run asink update again.\n")
    assert snapshot(dev / "shop") == before


def test_a_change_that_an_update_makes_looser_stops_it(dev, asked, run):
    run("add", "../my-agents")
    add_to(dev / "shop/.asink/agents.toml", "[agents.tester]\nfrom = 'my-agents'\ncan = ['shell']\n")
    swap(dev / "my-agents/agents.toml", '"edit", "shell"', '"edit"')
    before = snapshot(dev / "shop")
    code, _, err = run("update")
    assert code == 1 and "[agents.tester]: would let tester run commands, which my-agents doesn't." in err and snapshot(dev / "shop") == before


def test_update_takes_a_change_to_an_agent_thats_only_now_arriving(dev, asked, run):
    run("add", "../my-agents")
    add_to(dev / "shop/.asink/agents.toml", "[agents.planner]\nfrom = 'my-agents'\nmodel = { claude-code = 'opus' }\n")
    add_to(dev / "my-agents/agents.toml", PLANNER)
    assert "isn't among those asink copied. Run asink update, or delete this section." in error_of(sync, dev / "shop")
    assert run("update")[0] == 0
    assert 'model: "opus"' in (dev / "shop/.claude/agents/planner.md").read_text()


def test_a_folder_that_isnt_here_leaves_its_agents_as_they_are(dev, asked, run):
    package(dev / "more", PLANNER, about=None)
    run("add", "../my-agents"), run("add", "../more")
    shutil.rmtree(dev / "my-agents")
    swap(dev / "more/agents.toml", "nothing", "no file")
    code, out, err = run("update")
    assert (code, err) == (1, "") and out.startswith("my-agents: ../my-agents isn't on this computer, so it stays as it is. The agents copied from it still work.\n")
    assert "no file" in (dev / "shop/.claude/agents/planner.md").read_text() and check(dev / "shop") == []
    assert run("update", "more") == (0, "more: nothing new.\n", "")
    assert run("update", "my-agents")[0] == 1


NOTHING = "Nothing changed. Fix this, then run asink update again.\n"


@pytest.fixture
def two(dev, asked, run):
    """The project with two packages, of which more has a change."""
    package(dev / "more", PLANNER, about=None)
    run("add", "../my-agents"), run("add", "../more")
    swap(dev / "more/agents.toml", "nothing", "no file")
    asked["question"] = None
    return dev


def test_an_update_says_which_package_the_lock_doesnt_have(two, asked, run):
    lock = two / "shop" / LOCK
    write(lock, lock.read_text().partition("\n[packages.my-agents]")[0])
    code, out, _ = run("update")
    assert code == 0 and f"{LOCK} has no my-agents, so all of it is shown as new." in out and check(two / "shop") == []


def test_a_problem_in_a_package_that_stays_as_it_is_is_said_before_the_question(two, asked, run):
    add_to(two / "shop" / TEXT, "# x\n")
    before = snapshot(two)
    code, _, err = run("update", "more")
    assert (code, err) == (1, f"asink: {TEXT} isn't as asink copied it. Put it back with git, or run asink update, which shows all of it as new.\n{NOTHING}")
    assert asked["question"] is None and snapshot(two) == before


@pytest.mark.parametrize("edited, of, path", [("tester", "my-agents", "../my-agents"), ("planner", "more", "../more")])
def test_a_copy_you_edited_is_said_once_and_of_its_package(two, asked, run, edited, of, path):
    # Whichever package comes first.
    add_to(two / f"shop/.claude/agents/{edited}.md", "More.\n")
    before = snapshot(two)
    code, _, err = run("update")
    assert code == 1 and err.count(".md was edited after asink wrote it.") == 1 and f"It's from the package {of}. To keep the change, make it in {path}, " in err and err.endswith(f"\n {source.OWN_AGENT}\n{NOTHING}")
    assert asked["question"] is None and snapshot(two) == before


def test_a_problem_that_every_package_has_is_said_once(two, asked, run):
    write(two / "shop/asink.cmd", "")
    code, _, err = run("update")
    assert code == 1 and err.count("asink.cmd is in the project.") == 1 and err.endswith(NOTHING) and asked["question"] is None


def test_a_file_in_the_way_of_one_package_doesnt_stop_the_others(two, asked, run):
    add_to(two / "my-agents/agents.toml", f"\n{agent_with('', 'extra')}")
    write(two / "shop/.claude/agents/extra.md", "mine")
    code, _, err = run("update")
    assert code == 1 and err == "asink: .claude/agents/extra.md has no asink header, so asink won't overwrite it. Move the file out, or take my-agents without extra.\n"
    assert "no file" in (two / "shop/.claude/agents/planner.md").read_text() and check(two / "shop") == []


def test_a_name_that_an_update_brings_from_another_package_is_said_once_of_both(two, asked, run):
    add_to(two / "my-agents/agents.toml", f"\n{PLANNER}")
    before = snapshot(two)
    code, _, err = run("update")
    assert (code, err) == (1, f"asink: .asink/agents.toml: [packages.my-agents] and [packages.more] both have planner. List the agents you want from one of them in its agents, without planner.\n{NOTHING}")
    assert asked["question"] is None and snapshot(two) == before


@pytest.mark.parametrize("edit, so", [
    (lambda root: swap(root / ".asink/agents.toml", "../my-agents", "../gone"), "../gone isn't on this computer, so nothing was copied from it. Put the folder there, or put path back to ../my-agents."),
    (lambda root: write(root / LOCK, re.sub(r"(?s)\n\[packages.my-agents\].*", "", (root / LOCK).read_text())) or (root / TEXT).unlink(), (
        "../my-agents isn't on this computer, so nothing was copied from it. If it was copied before, put .asink/agent-packages/ back with git. "
        "If not, put the folder there, or delete [packages.my-agents] and each section with from for it.")),
    (lambda root: add_to(root / TEXT, "# x\n"), f"../my-agents isn't on this computer, so asink can't copy it again. Put {TEXT} back with git, or put the folder there."),
    (lambda root: (root / TEXT).unlink(), f"../my-agents isn't on this computer, so asink can't copy it again. Put {TEXT} back with git, or put the folder there."),
    (lambda root: (root / LOCK).unlink(), f"../my-agents isn't on this computer, so asink can't copy it again. Put {LOCK} back with git, or put the folder there."),
])
def test_a_package_that_isnt_here_and_cant_stay_as_it_is_says_what_to_do(two, asked, run, edit, so):
    # Never to run asink update, which is what says it. It stops the others too, as asink sync would stop at it.
    edit(two / "shop")
    shutil.rmtree(two / "my-agents")
    before = snapshot(two)
    code, out, err = run("update")
    assert (code, err) == (1, NOTHING) and out.splitlines()[-1] == f"my-agents: {so}" and "planner" not in out and asked["question"] is None
    code, out, err = run("update", "my-agents")
    assert (code, err) == (1, NOTHING) and out == f"{'my-agents: NEW SOURCE: ../my-agents -> ../gone' + chr(10) if 'gone' in so else ''}my-agents: {so}\n"
    assert snapshot(two) == before


@pytest.mark.parametrize("rel, text", [(".asink/agents.toml", "x = "), (LOCK, "x = 1\n"), (".asink/config.toml", "tools = 1")])
def test_a_mistake_in_asinks_own_files_stops_update_with_the_same_last_line(two, run, rel, text):
    write(two / "shop" / rel, text)
    code, _, err = run("update")
    assert code == 1 and err.startswith("asink: .asink/") and err.endswith(NOTHING)
    assert NOTHING not in run("add", "../my-agents")[2] and NOTHING not in run("sync")[2]


def test_a_first_write_that_fails_says_that_nothing_changed(two, asked, run, monkeypatch):
    def failing(*given, **options):
        raise OSError(28, "No space left on device", str(two / "shop/x"))

    monkeypatch.setattr(packages, "_write", failing)
    code, out, err = run("update")
    assert code == 1 and "Stopped" not in out and err == f"asink: No space left on device: ~/dev/shop/x\n{NOTHING}"


def test_add_and_update_say_which_tools_an_agent_isnt_in(dev, asked, run):
    make(dev / "shop", "claude-code", "codex")
    said = "reviewer isn't in Codex, which can't keep an agent from editing files."
    assert said in rows(run("add", "../my-agents")[1])
    # An update says it of one that's new, or whose limits changed, and not again of the others.
    swap(dev / "my-agents/agents.toml", "worst", "best")
    assert rows(run("update")[1]) == ["SAME VERSION my-agents  1.0.0, though the text changed", "CHANGED      reviewer   instructions"]
    swap(dev / "my-agents/agents.toml", "readonly = true", "readonly = true\nmcp = ['github']")
    add_to(dev / "my-agents/agents.toml", f"\n{PLANNER}")
    assert said.replace("reviewer isn't", "reviewer and planner aren't") in rows(run("update")[1])
    package(dev / "my-agents", REVIEWER.replace("worst", "best").replace("readonly = true", "readonly = true\nmcp = ['github']"), PLANNER)
    assert rows(run("update")[1]) == ["GONE         tester"]


@pytest.mark.parametrize("before, after", [
    ("", "readonly = true"), ("can = ['read', 'edit']", "can = ['read']"),
    ("readonly = true\ntools = ['claude-code']", "readonly = true\ntools = ['claude-code', 'codex']"),
])
def test_an_update_says_which_tools_an_agent_isnt_in_after_any_change_that_decides_it(dev, asked, run, before, after):
    make(dev / "shop", "claude-code", "codex")
    package(dev / "my-agents", agent_with(before))
    run("add", "../my-agents")
    package(dev / "my-agents", agent_with(after))
    assert "x isn't in Codex, which can't keep an agent" in run("update")[1]


def test_update_with_nothing_to_update(dev, asked, run):
    assert run("update") == (0, "There are no packages in .asink/agents.toml, so there's nothing to update. To upgrade asink itself, run asink upgrade.\n", "")
    assert run("update", "x")[::2] == (1, 'asink: .asink/agents.toml has no package named "x". To upgrade asink itself, run asink upgrade.\n')


def test_a_moved_package_is_settled_by_update(dev, asked, run, monkeypatch):
    run("add", "../my-agents")
    root = dev / "shop"
    shutil.move(dev / "my-agents", dev / "moved")
    swap(root / ".asink/agents.toml", "../my-agents", "../moved")
    assert error_of(sync, root).endswith("path is ../moved here, but its agents were copied from ../my-agents. Run asink update, or put it back.")
    code, out, _ = run("update")
    assert code == 0 and out == (
        "my-agents: NEW SOURCE: ../my-agents -> ../moved\nmy-agents 1.0.0, from ~/dev/moved/agents.toml\nupdated .asink/agent-packages/lock.toml\n")
    assert asked["question"] == "The agents are the same. Update .asink/agent-packages/lock.toml?"
    assert sync(root) == [] and check(root) == []
    # It's said before anything there is opened: S8.
    swap(root / ".asink/agents.toml", "../moved", "../other")
    package(dev / "other")

    said = {}
    with calls_into(dev / "other") as opened, monkeypatch.context() as patch:
        patch.setattr("builtins.print", lambda text="", **options: said.setdefault(text, len(opened)))
        run("update")
    assert said["my-agents: NEW SOURCE: ../moved -> ../other"] == 0 < len(opened)


# Beside Grok Build: S1.


LOOSE = "; may have NO LIMITS in Grok Build"
LESS_GROK = "Grok Build may ignore some agents' limits. If nobody on this project uses it, take it out with asink init."
ABOUT_GROK = "Grok Build also reads Claude Code's copies, and may ignore their limits. If nobody on this project uses it, take it out with asink init."
WILL_SAY = ".asink/agents.toml will say that tester goes only to Claude Code and Gemini CLI."
TESTERS = '\n[agents.tester]\ntools = ["claude-code", "gemini-cli"]\nfrom = "my-agents"\n'


@pytest.mark.parametrize("theirs", ["", "tools = ['claude-code', 'gemini-cli']\n"])
def test_add_asks_about_an_agent_that_may_have_no_limits_in_grok_build(dev, asked, run, theirs):
    # Its box is checked, as for one with no limits, and your yes writes your own tools for it.
    root = make(dev / "shop", *GROK_TOOLS)
    package(dev / "my-agents", REVIEWER, TESTER.replace("can =", f"{theirs}can ="))
    asked["answer"] = False
    before = snapshot(dev)
    assert run("add", "../my-agents")[0] == 0 and snapshot(dev) == before
    asked["answer"] = True
    code, out, _ = run("add", "../my-agents")
    assert code == 0 and asked["checked"] == ["reviewer", "tester"]
    assert f'It says: "The agents I use everywhere."\n{ABOUT_GROK}\n== reviewer\n' in out
    can = f"can read, edit files and run commands{LOOSE}"
    assert asked["lines"] == {"reviewer": "reviewer  read-only", "tester": f"tester    {can}"}
    assert rows(out) == [WILL_SAY, "NEW          reviewer  read-only", f"NEW          tester    {can}"]
    assert asked["question"] == "1 agent may have no limits in Grok Build. Copy 2 new agents into files you commit?"
    assert (root / ".asink/agents.toml").read_text() == f"\n{SECTION}{TESTERS}"
    assert (root / ".claude/agents/tester.md").exists() and not (root / ".grok/agents/tester.md").exists() and check(root) == []
    assert run("update") == (0, "my-agents 1.0.0: nothing new.\n", "")


@pytest.mark.parametrize("old, new, row, question", [
    (None, 'can = ["read", "edit", "shell"]', f"NEW          tester  can read, edit files and run commands{LOOSE}", "Copy 1 new agent into"),
    ("readonly = true", 'can = ["read"]', f"CAN DO MORE  tester  read-only -> can only read{LOOSE}", "Copy 1 changed agent, which can do more, into"),
    ("readonly = true", 'can = ["shell"]', f"CAN DO MORE  tester  read-only -> can read and run commands{LOOSE}", "Copy 1 changed agent, which can do more, into"),
    ("", 'can = ["read"]', f"CHANGED      tester  limits{LOOSE}", "Copy 1 changed agent into"),
])
def test_update_asks_about_such_an_agent_too(dev, asked, run, old, new, row, question):
    root, fields = make(dev / "shop", *GROK_TOOLS), 'can = ["read", "edit", "shell"]'
    package(dev / "my-agents", *([REVIEWER] if old is None else [TESTER.replace(fields, old)]))
    run("add", "../my-agents")
    assert "tester]" not in (root / ".asink/agents.toml").read_text()
    package(dev / "my-agents", *([REVIEWER] if old is None else []), TESTER.replace(fields, new), about=ABOUT.replace("1.0.0", "1.1.0"))
    asked["answer"] = False
    before = snapshot(dev)
    assert run("update")[0] == 0 and snapshot(dev) == before
    asked["answer"] = True
    code, out, err = run("update")
    assert (code, err) == (0, "") and rows(out) == [LESS_GROK, WILL_SAY, row]
    assert asked["question"] == f"1 agent may have no limits in Grok Build. {question} files you commit?"
    assert (root / ".asink/agents.toml").read_text().endswith(TESTERS) and check(root) == []


def test_one_yes_writes_a_section_for_each_package(dev, asked, run):
    root = make(dev / "shop", *GROK_TOOLS)
    package(dev / "my-agents", REVIEWER)
    package(dev / "more", agent_with("", "free"), about=None)
    run("add", "../my-agents"), run("add", "../more")
    package(dev / "my-agents", REVIEWER, TESTER)
    package(dev / "more", agent_with("", "free"), PLANNER, about=None)
    out = run("update")[1]
    assert ".asink/agents.toml will say that planner goes only to Claude Code and Gemini CLI." in rows(out) and WILL_SAY in rows(out)
    assert (root / ".asink/agents.toml").read_text().endswith(TESTERS + TESTERS.replace("tester", "planner").replace("my-agents", "more")) and check(root) == []


def test_one_you_settled_before_is_said_again_when_it_changes(dev, asked, run):
    root = make(dev / "shop", *GROK_TOOLS)
    run("add", "../my-agents")
    swap(dev / "my-agents/agents.toml", "then run them", "then run them twice")
    swap(dev / "my-agents/config.toml", "1.0.0", "1.1.0")
    before = (root / ".asink/agents.toml").read_text()
    assert rows(run("update")[1]) == [LESS_GROK, f"CHANGED      tester  instructions{LOOSE}"]
    assert asked["question"] == "1 agent may have no limits in Grok Build. Copy 1 changed agent into files you commit?" and (root / ".asink/agents.toml").read_text() == before


def test_agents_that_may_have_no_limits_are_last_of_their_kind(dev, asked, run):
    make(dev / "shop", *GROK_TOOLS)
    package(dev / "my-agents", agent_with("can = ['read']", "a"), agent_with("readonly = true", "b"), agent_with("can = ['shell']\ntools = ['claude-code']", "c"))
    lines = rows(run("add", "../my-agents")[1])
    assert lines == [
        ".asink/agents.toml will say that a goes only to Claude Code and Gemini CLI.", ".asink/agents.toml will say that c goes only to Claude Code.",
        "NEW          b  read-only", f"NEW          a  can only read{LOOSE}", f"NEW          c  can read and run commands{LOOSE}"]
    assert asked["question"] == "2 agents may have no limits in Grok Build. Copy 3 new agents into files you commit?"


def test_check_notes_an_agent_that_may_have_no_limits_in_grok_build(dev, asked, run, home, monkeypatch):
    # Since teammates are never asked. It isn't an error.
    note = "note   tester may have no limits in Grok Build, which also reads Claude Code's copy. If {} it, take it out with asink init{}."
    make(dev / "shop", *GROK_TOOLS)
    run("add", "../my-agents")
    code, out, _ = run("check")
    assert code == 0 and [line for line in out.splitlines() if "Grok" in line] == [note.format("nobody on this project uses", "")]
    # One line for all of them.
    add_to(dev / "my-agents/agents.toml", f"\n{PLANNER}")
    run("update")
    several = note.replace("tester", "planner and tester").replace("copy", "copies").format("nobody on this project uses", "")
    assert [line for line in run("check")[1].splitlines() if "Grok" in line] == [several]
    # And each of them is named.
    package(dev / "my-agents", *(agent_with("can = ['read']", f"a{number}") for number in range(10, 22)))
    write(dev / "shop/.asink/agents.toml", "")
    shutil.rmtree(dev / "shop/.asink/agent-packages")
    shutil.rmtree(dev / "shop/.claude")
    run("add", "../my-agents")
    assert f"note   {', '.join(f'a{number}' for number in range(10, 21))} and a21 may have" in run("check")[1]
    package(dev / "my-agents")
    make(home, *GROK_TOOLS)
    out = run("add", "../my-agents", "--global")[1]
    assert ABOUT_GROK.replace("nobody on this project uses", "you don't use").replace("init.", "init --global.") in out
    assert note.format("you don't use", " --global") in cli.report(home)[0]


def test_init_doesnt_say_to_take_out_the_tool_you_just_chose(dev, asked, run):
    root = make(dev / "shop")
    package(dev / "my-agents", TESTER)
    run("add", "../my-agents")
    before = snapshot(root)
    code, _, err = run("init", "--tools", ",".join(GROK_TOOLS))
    assert code == 1 and snapshot(root) == before and err.splitlines()[0] == (
        "asink: .asink/agents.toml: Grok Build would read Claude Code's copy of tester, from my-agents, and may ignore its limits. "
        "If that's fine, put tools = [\"claude-code\", \"gemini-cli\"] in [agents.tester], with from = \"my-agents\". If it isn't, list the agents you want in [packages.my-agents]'s agents, without tester.")
    set_tools(root, *GROK_TOOLS)
    assert "If nobody on this project uses Grok Build, take it out with asink init. If somebody does, and that's fine, put" in error_of(sync, root)


@pytest.mark.parametrize("why", ["a section of yours", "Grok Build is new"])
def test_asink_never_changes_your_section_or_asks_about_an_agent_that_didnt_change(dev, asked, run, why):
    root = make(dev / "shop", *(GROK_TOOLS if why == "a section of yours" else GROK_TOOLS[:2]))
    package(dev / "my-agents", TESTER.replace('can = ["read", "edit", "shell"]\n', "") if why == "a section of yours" else TESTER)
    run("add", "../my-agents")
    if why == "a section of yours":
        add_to(root / ".asink/agents.toml", '\n[agents.tester]\nfrom = "my-agents"\nmodel = { claude-code = "opus" }\n')
        package(dev / "my-agents", TESTER)
    else:
        set_tools(root, *GROK_TOOLS)
        assert error_of(sync, root) == UNSETTLED
    before, asked["question"] = snapshot(root), None
    code, out, err = run("update")
    assert code == 1 and UNSETTLED in err and snapshot(root) == before and asked["question"] is None
    add_to(root / ".asink/agents.toml", 'tools = ["claude-code", "gemini-cli"]\n' if why == "a section of yours" else TESTERS)  # as the error says
    assert run("update")[0] == 0 and check(root) == []


def test_a_section_can_only_be_added_where_toml_allows_it(dev, asked, run):
    root = make(dev / "shop", *GROK_TOOLS)
    package(dev / "my-agents", REVIEWER)
    run("add", "../my-agents")
    write(root / ".asink/agents.toml", f'agents = {{ mine = {{ description = "d", instructions = "i" }} }}\n{SECTION}')
    package(dev / "my-agents", REVIEWER, TESTER)
    before = snapshot(root)
    said = "asink can't add a section to .asink/agents.toml as it's written. Write each agent and package in it as a section of its own, then run it again."
    assert said in run("update")[2] and snapshot(root) == before


# Tools that can't take an agent.


def test_add_leaves_out_an_agent_for_none_of_your_tools(dev, asked, run):
    root = make(dev / "shop", "codex")
    package(dev / "my-agents", REVIEWER, agent_with("tools = ['gemini-cli', 'claude-code']", "helper"), agent_with("", "free"))
    code, out, _ = run("add", "../my-agents")
    assert code == 0 and "left out  reviewer, since none of your tools can keep its limits\nleft out  helper, which is only for Gemini CLI and Claude Code\n" in out
    assert asked["checked"] == ["free"] and (root / ".asink/agents.toml").read_text() == '\n[packages.my-agents]\nagents = ["free"]\npath = "../my-agents"\n'
    # And if that's all of them, there's nothing to say yes to.
    package(dev / "more", TESTER, about=None)
    before, asked["question"] = snapshot(dev), None
    assert run("add", "../more")[::2] == (1, "asink: there's nothing to add: every agent is left out.\n") and snapshot(dev) == before and asked["question"] is None


def test_update_says_that_an_agent_is_in_none_of_your_tools(dev, asked, run):
    root = make(dev / "shop", "codex")
    package(dev / "my-agents", agent_with("", "free"))
    run("add", "../my-agents")
    package(dev / "my-agents", agent_with("", "free"), TESTER)
    assert rows(run("update")[1])[-1] == "NEW          tester  can read, edit files and run commands; in none of your tools"
    assert "[agents.tester]" in (root / TEXT).read_text() and not (root / ".codex/agents/tester.toml").exists() and check(root) == []


# The other commands.


def test_init_keeps_packages_and_what_the_project_says_of_itself(dev, asked, run):
    run("add", "../my-agents")
    root = dev / "shop"
    add_to(root / ".asink/config.toml", '\n[package]\nname = "shop"\nversion = "2.0"\n')
    assert run("init", "--tools", "claude-code")[0] == 0
    assert (root / ".asink/config.toml").read_text().endswith('tools = ["claude-code"]\n\n[package]\nname = "shop"\nversion = "2.0"\n')
    assert source.load_config(root) == ["claude-code"] and (root / TEXT).exists() and check(root) == []
    before = snapshot(root)  # with the same tools, nothing is written
    assert run("init", "--tools", "claude-code")[0] == 0 and snapshot(root) == before


def test_init_doesnt_drop_what_the_project_says_of_itself_for_a_mistake_in_it(dev, run):
    config = dev / "shop/.asink/config.toml"
    add_to(config, '\n[package]\nname = "shop"\nversion = 1.0\n')
    before = snapshot(dev)
    assert run("init", "--tools", "claude-code")[::2] == (1, "asink: .asink/config.toml: [package]: version must be text\n") and snapshot(dev) == before
    write(config, "tools = [")  # which can't be read at all, so init writes it anew
    assert run("init", "--tools", "claude-code")[0] == 0


def test_import_beside_a_package(dev, asked, run, monkeypatch):
    run("add", "../my-agents")
    root = dev / "shop"
    write(root / ".claude/agents/mine.md", "---\nname: mine\ndescription: d\n---\n\nDo it.\n")
    write(root / ".gemini/agents/tester.md", "---\nname: tester\ndescription: d\n---\n\nDo it.\n")
    assert run("import")[1].startswith(f"left out  .gemini/agents/tester.md: {TEXT} has an agent named tester already, which isn't the same. Rename one of them.\n")
    (root / ".gemini/agents/tester.md").unlink()
    monkeypatch.setattr(cli, "by_hand", lambda: True)
    assert run("import")[0] == 0
    assert (root / ".asink/agents.toml").read_text().startswith(f"\n{SECTION}\n[agents.mine]\n")
    assert (root / TEXT).read_text() == f"{REVIEWER}\n{TESTER}" and check(root) == []
