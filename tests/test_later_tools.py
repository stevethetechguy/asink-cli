"""A tool that asink learned after the first five. It's looked at only once you choose it, so an upgrade changes nothing for a project that doesn't use it."""

import os
import re
import tomllib

import pytest
from test_asink import (  # noqa: F401, away and home are fixtures
    BUILDER, LEADS_AWAY, QA, agent_with, away, home, link_away, make_project, opens_of, set_tools, snapshot, symlink, write,
)

from asink import cli, hooks, importer, mcp, paths, permissions, source

LATER = "later"
FOLDER = ".later/agents"
IGNORED = f"/{FOLDER}/*.local.md"
FIRST = ("claude-code", "codex", "gemini-cli", "grok-build", "antigravity")


@pytest.fixture(autouse=True)
def later(monkeypatch):
    """A stand-in for such a tool, as there's none yet."""
    form = paths.Format(FOLDER, home=".config/later/agents", fields=("mode: helper",), model=None)
    for table, entry in (
        (paths.FORMATS, form), (paths.MARKDOWN_FOLDERS, form.folder), (paths.TOOLS, ("Later", [LATER], [])), (source.LIMITS, ()), (importer.HARMLESS, set()),
    ):
        monkeypatch.setitem(table, LATER, entry)
    monkeypatch.setitem(paths.HOME_PATHS, form.folder, form.home)


def upgraded(tmp_path, *agents):
    """A project from before the tool, with the first five."""
    root = make_project(tmp_path / "project", *agents)
    set_tools(root, *FIRST)
    cli.init(root)
    return root


def test_a_first_init_that_cant_ask_chooses_the_first_five(tmp_path, monkeypatch):
    assert paths.FIRST_TOOLS == FIRST
    cli.init(tmp_path)
    assert tomllib.loads((tmp_path / ".asink/config.toml").read_text(encoding="utf-8")) == {"tools": list(FIRST)}
    asked = []
    monkeypatch.setattr(cli, "_checkboxes", lambda question, choices, needs: asked.extend(choices))
    cli.ask_tools(cli.load_config(tmp_path / "new", missing_ok=True))  # and in a terminal, it starts unchecked
    assert {tool: checked for _, tool, checked in asked} == {tool: tool != LATER for tool in cli.TOOLS}


def test_a_later_tool_gets_its_gitignore_line_only_once_you_choose_it(tmp_path):
    root = upgraded(tmp_path, QA)
    write(root / ".asink/agents.local.toml", BUILDER)
    cli.sync(root)
    before = snapshot(root)
    assert cli.sync(root) == cli.check(root) == [] and snapshot(root) == before and IGNORED not in (root / ".gitignore").read_text()
    set_tools(root, *FIRST, LATER)  # by hand, so sync adds the line, before the copy it's for
    said = cli.sync(root)
    assert said.index("updated .gitignore") < said.index(f"wrote {FOLDER}/demo-builder.local.md")
    assert (root / ".gitignore").read_text().splitlines()[-1] == IGNORED
    other = tmp_path / "other"
    cli.init(other, [LATER])
    assert {f"/{folder}/*.local.md" for folder in paths.MARKDOWN_FOLDERS.values()} <= {*(other / ".gitignore").read_text().splitlines()}


@pytest.mark.parametrize("place", [".later", FOLDER, f"{FOLDER}/mine.md", f"{FOLDER}/demo-qa.md"])
def test_a_link_to_a_network_in_a_later_tools_folder_matters_only_once_you_choose_it(tmp_path, monkeypatch, capsys, away, place):  # noqa: F811
    root = upgraded(tmp_path, QA)
    link_away(root, place, "itself", away)
    monkeypatch.chdir(root)
    with opens_of(away) as opened:
        assert cli.sync(root) == cli.check(root) == cli.init(root) == [] and cli.main(["import"]) == 0
        set_tools(root, *FIRST, LATER)
        for run in (cli.sync, cli.check, cli.init):
            with pytest.raises(ValueError) as error:
                run(root)
            assert re.search(LEADS_AWAY, str(error.value)).group(1) == place, run
        assert cli.main(["import"]) == (0 if place.endswith(".md") else 1)  # which only leaves out a file that's a link
    assert opened == []


def test_a_link_out_of_the_project_is_none_of_asinks_business_until_you_choose_the_tool(tmp_path):
    # As one that a tool you never told asink about reads its agents through, from another project that has asink.
    root = upgraded(tmp_path, QA)
    other = make_project(tmp_path / "other", BUILDER)
    cli.sync(other)
    (root / ".later").mkdir()
    symlink(root / FOLDER, other / FOLDER)
    before = snapshot(other)
    assert before[os.path.join(".later", "agents", "demo-builder.md")]
    assert cli.sync(root) == cli.check(root) == [] and snapshot(other) == before
    set_tools(root, *FIRST, LATER)
    with pytest.raises(ValueError, match="out of the project, through a symlink"):
        cli.sync(root)


def test_dropping_a_later_tool_removes_its_copies_and_only_those(tmp_path):
    root = upgraded(tmp_path, QA, BUILDER)
    before = snapshot(root)
    cli.init(root, [*FIRST, LATER])
    write(root / FOLDER / "mine.md", "---\nname: mine\ndescription: d\n---\nMine.\n")
    said = cli.init(root, [*FIRST])
    assert sorted(said) == [f"removed {FOLDER}/demo-builder.md", f"removed {FOLDER}/demo-qa.md", "updated .asink/config.toml"]
    after = snapshot(root)
    assert after.pop(os.path.join(".later", "agents", "mine.md")) and {path for path in after if path not in before} == {".later", os.path.join(".later", "agents")}


def test_a_later_tools_folder_in_your_home_folder(home):  # noqa: F811
    write(home / ".asink/agents.toml", QA)
    set_tools(home, LATER)
    assert cli.sync(home) == ["wrote .config/later/agents/demo-qa.md"]
    set_tools(home, "codex")
    assert sorted(cli.sync(home)) == ["removed .config/later/agents/demo-qa.md", "wrote .codex/agents/demo-qa.toml"]


# What asink doesn't do in such a tool yet: an error where it's a limit, and a note where it isn't.


def test_a_hook_that_would_reach_a_later_tool_is_an_error():
    hook = hooks.parse_hooks('[hooks.guard]\nevent = "before-tool"\nactions = ["shell"]\nrun = ["true"]\n')
    start = ".asink/agents.toml: [hooks.guard]: asink doesn't add hooks to "
    for tools, message in [
        (["codex", LATER], 'Later yet, since they haven\'t been tested there. Leave it out with tools = ["codex"].'),
        (["codex", "gemini-cli", LATER], 'Gemini CLI or Later yet, since they haven\'t been tested there. Leave them out with tools = ["codex"].'),
        ([LATER], "Later yet, since they haven't been tested there. Give the hook another tool, or remove it."),
    ]:
        with pytest.raises(ValueError) as error:
            hooks.check_hooks(hook, tools)
        assert str(error.value) == start + message


@pytest.mark.parametrize("fields, tools, message", [
    ('deny = ["git push"]', ["codex", LATER], 'git push isn\'t limited there. Leave it out with tools = ["codex"].'),
    ('ask = ["git push"]\ndeny = ["npm publish"]', [LATER], "git push and npm publish aren't limited there. Give the section another tool, or remove it."),
    (f'deny = ["git push"]\ntools = ["codex", "{LATER}"]', [LATER], 'git push isn\'t limited there. Leave it out with tools = ["codex"].'),
])
def test_a_limit_on_commands_that_would_reach_a_later_tool_is_an_error(fields, tools, message):
    rules = permissions.parse_permissions(f"[permissions.x]\n{fields}\n")
    with pytest.raises(ValueError) as error:
        permissions.check_permissions(rules, tools)
    assert str(error.value) == f"~/.asink/agents.toml: [permissions.x]: asink doesn't write permission rules for Later yet, so {message}"


def test_partial_cant_accept_a_later_tool():
    with pytest.raises(ValueError, match="partial has later, but asink doesn't write permission rules for Later yet. Take it out of partial, and leave Later out with tools."):
        permissions.parse_permissions(f'[permissions.x]\ndeny = ["git push"]\npartial = ["{LATER}"]\n')


def test_an_allow_and_an_mcp_server_that_would_reach_a_later_tool_are_notes(home, monkeypatch, capsys):  # noqa: F811
    monkeypatch.setattr(permissions, "by_hand", lambda: True)
    for mark in hooks.AI_MARKS:  # the tests may be run by an AI tool
        monkeypatch.delenv(mark, raising=False)

    def run(*command):
        capsys.readouterr()
        code = cli.main([*command, "--global"])
        said = capsys.readouterr()
        assert (code, said.err) == (0, "")
        return said.out

    allow, one, two = '[permissions.x]\nallow = ["git status"]\n', "[mcp.one]\ncommand = '/bin/one'\n", "[mcp.two]\ncommand = '/bin/two'\n"
    write(home / ".asink/agents.toml", allow + one)
    note = "asink doesn't add MCP servers to Later yet, so one isn't there. If you want it there, add it in Later's own settings.\n"
    assert note not in run("init", "--tools", "codex")
    assert f"note: {note}" in run("init", "--tools", f"codex,{LATER}")  # though no server changed
    assert not (home / ".config").exists() and "note" not in run("sync")  # said once
    write(home / ".asink/agents.toml", allow + one + two)
    assert f"note: {note.replace('one', 'two')}" in run("sync")
    said = run("check")
    assert "note   asink doesn't add MCP servers to Later yet, so one and two aren't there. If you want them there, add them in Later's own settings.\n" in said
    assert "note   [permissions.x]: asink doesn't write allow for Codex and Later, so they may still ask about git status.\n" in said


def test_a_server_that_a_tool_cant_take_is_never_told_to_go_to_a_later_one(home):  # noqa: F811
    write(home / ".asink/agents.toml", "[mcp.x]\nurl = 'https://example.com'\nbearer = 'TOKEN'\n")
    set_tools(home, "codex", "antigravity", LATER)
    assert mcp.sync_servers(home)[1][0].endswith('Leave it out with tools = ["codex"].')


def test_a_later_tool_with_a_limited_agent_elsewhere(tmp_path):
    # What the row says of subfolders is what _check_reach goes by.
    root = upgraded(tmp_path, agent_with("can = ['read']\ntools = ['claude-code']"))
    set_tools(root, "claude-code", LATER)
    (root / FOLDER).mkdir(parents=True)
    symlink(root / FOLDER / "more", root / ".claude/agents")
    with pytest.raises(ValueError, match=r"Later would read Claude Code's copy of x, \.claude/agents/x\.md, as \.later/agents/more/x\.md"):
        cli.sync(root)
    set_tools(root, "claude-code")
    assert cli.check(root) == []
