import json
import os
import re
import stat
import subprocess
import sys
import unicodedata
from types import SimpleNamespace

import pytest
from test_asink import home, set_tools, symlink, write  # noqa: F401, home is a fixture

from asink import cli, hooks, importer, paths
from asink.cli import check, init, sync
from asink.importer import find_agents
from asink.source import parse_agents

ALL = tuple(cli.TOOLS)
SAVED = ".asink/imported"
CLAUDE, GEMINI, CURSOR, GROK, ANTIGRAVITY, OPENCODE, QWEN, KILO, PI, OMP, GOOSE = (
    f".{folder}/agents/reviewer.md" for folder in ("claude", "gemini", "cursor", "grok", "agents", "opencode", "qwen", "kilo", "pi", "omp", "goose")
)


def md(name="reviewer", fields="", text="Review it.\n", description="Reviews."):
    return f"---\nname: {name}\ndescription: {description}\n{fields and fields + chr(10)}---\n\n{text}"


def codex(name="reviewer", fields="", text="Review it.\n"):
    return f'name = "{name}"\ndescription = "Reviews."\ndeveloper_instructions = """\n{text}"""\n{fields}\n'


def project(tmp_path, files, tools=("claude-code", "codex", "gemini-cli"), source=""):
    write(tmp_path / ".asink/agents.toml", source)
    set_tools(tmp_path, *tools)
    for rel, text in files.items():
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_bytes(text.encode() if isinstance(text, str) else text)
    return tmp_path


def everything(folder):
    return {path.relative_to(folder).as_posix(): path.read_bytes() for path in sorted(folder.rglob("*")) if path.is_file() and not path.is_symlink()}


@pytest.fixture
def asked(monkeypatch):
    """Someone at a terminal, who presses enter, so what starts checked is taken. They can answer with other names, or do something first. What
    they saw is in asked["lines"], by name."""
    import questionary

    asked = {"lines": {}, "checked": [], "answer": None, "meanwhile": lambda: None}

    class Answer:
        def __init__(self, value):
            self.value, self.application = value, SimpleNamespace(key_bindings=SimpleNamespace(remove=lambda key: None))

        def ask(self, **options):
            return self.value

    def checkbox(message, choices, **options):
        asked["lines"] = {choice.value.agent.name: choice.title for choice in choices}
        asked["checked"] = [choice.value.agent.name for choice in choices if choice.checked]
        asked["meanwhile"]()
        if asked["answer"] is KeyboardInterrupt:
            return Answer(None)
        names = asked["checked"] if asked["answer"] is None else asked["answer"]
        return Answer([choice.value for choice in choices if choice.value.agent.name in names])

    monkeypatch.setattr(questionary, "checkbox", checkbox)
    monkeypatch.setattr(cli, "by_hand", lambda: True)
    monkeypatch.setenv("COLUMNS", "9999")  # so each line is whole
    for mark in hooks.AI_MARKS:
        monkeypatch.delenv(mark, raising=False)
    return asked


def one(tmp_path, rel, text, tools=ALL):
    """What becomes of one file: the agent, whether it starts checked, and its line, or None and why it's left out."""
    found, left = find_agents(project(tmp_path, {rel: text}, tools), list(tools))
    if not found:
        return None, False, left[0]
    assert left == []
    return found[0].agent, found[0].checked, found[0].line


# The whole of it.


def test_agents_are_imported_and_a_sync_then_changes_nothing(tmp_path, monkeypatch, capsys, asked):
    files = {
        ".claude/agents/implementer.md": md("implementer", "model: opus\ncolor: red"),
        ".codex/agents/implementer.toml": codex("implementer", 'model = "gpt-6-luna"'),
        ".claude/agents/code_review.md": md("reviewer", "tools: Read, Grep, Bash"),  # under another file name
        ".claude/agents/researcher.md": md("researcher", "tools: Read, WebSearch"),
        ".codex/agents/pr_explorer.toml": codex("pr_explorer"),
    }
    root = project(tmp_path, files, source="# mine\r\n[agents.old]\r\ndescription = 'd'\r\ninstructions = 'i'\r\n".replace("\r\n", "\n"))
    before = (root / ".asink/agents.toml").read_bytes()
    monkeypatch.chdir(root)
    assert cli.main(["import"]) == 0
    out = capsys.readouterr().out
    assert out.startswith(
        "left out  .codex/agents/pr_explorer.toml: a name is lowercase letters, digits and hyphens. Change its name to pr-explorer there, then run asink import.\n"
        "The agents you choose go in .asink/agents.toml, which you commit. Leave out any you want to keep private.\n"
        "3 agents. 1 isn't checked, because importing it would change what it can do, or drop what may be a limit. Read its line first.\n"
    )
    assert asked["checked"] == ["reviewer", "implementer"]
    assert asked["lines"] == {
        "reviewer": 'reviewer     can read and run commands, so not in Codex; from .claude/agents/code_review.md',
        "implementer": "implementer  without color; from .claude/agents/implementer.md, .codex/agents/implementer.toml",
        "researcher": 'researcher   would also get WebFetch; can read and use the web, so not in Codex; from .claude/agents/researcher.md',
    }
    assert out.endswith("Your originals are in .asink/imported/. Delete it once the new copies work for you.\n")
    # Each original is saved as it was, and is gone from the tool's folder if its copy has another name.
    now = everything(root)
    for rel in [*files][:3]:
        assert now[f"{SAVED}/{rel}"] == files[rel].encode()
        assert f"saved   {SAVED}/{rel}\n" in out
    assert now[f"{SAVED}/.gitignore"] == b"*\n"
    assert ".claude/agents/code_review.md" not in now and "removed .claude/agents/code_review.md\n" in out
    assert [now[rel] for rel in [*files][3:]] == [files[rel].encode() for rel in [*files][3:]]  # not chosen, and left out
    # agents.toml keeps every byte it had, and the copies are up to date.
    assert now[".asink/agents.toml"].startswith(before)
    old, reviewer, implementer = parse_agents(now[".asink/agents.toml"].decode())
    assert (reviewer.can, reviewer.tools, reviewer.instructions) == (("shell",), ("claude-code", "gemini-cli"), "Review it.\n")
    assert (implementer.model, implementer.tools, implementer.limited) == ({"claude-code": "opus", "codex": "gpt-6-luna"}, (), False)
    assert sync(root) == check(root) == []


def test_home_agents_are_imported_with_global_and_no_line_about_committing(home, tmp_path, monkeypatch, capsys, asked):
    project(home, {".gemini/config/agents/reviewer.md": md()}, ("claude-code", "antigravity"), "[mcp.docs]\nurl = 'https://example.com'\n")
    here = project(tmp_path / "here", {".claude/agents/other.md": md("other")})
    monkeypatch.chdir(here)
    before = everything(here)
    assert cli.main(["import", "--global"]) == 0
    out = capsys.readouterr().out
    assert "saved   ~/.asink/imported/.gemini/config/agents/reviewer.md\n" in out and "commit" not in out
    assert "Your originals are in ~/.asink/imported/." in out
    assert everything(here) == before and [*asked["lines"]] == ["reviewer"]
    assert (home / ".claude/agents/reviewer.md").exists() and check(home) == []


def test_nothing_to_import(tmp_path, monkeypatch, capsys, asked):
    root = project(tmp_path, {}, source="[agents.a]\ndescription = 'd'\ninstructions = 'i'\n")
    sync(root)
    monkeypatch.chdir(root)
    assert cli.main(["import"]) == 0
    assert capsys.readouterr().out == "asink found no agents to import.\n"


@pytest.mark.parametrize("answer, code", [([], 0), (KeyboardInterrupt, 130)])
def test_nothing_changes_unless_you_choose(tmp_path, monkeypatch, asked, answer, code):
    root = project(tmp_path, {".claude/agents/a.md": md("a")})
    before = everything(root)
    asked["answer"] = answer
    monkeypatch.chdir(root)
    assert cli.main(["import"]) == code
    assert everything(root) == before


@pytest.mark.parametrize("mark", [None, *hooks.AI_MARKS])
def test_only_a_person_can_import(tmp_path, monkeypatch, capsys, asked, mark):
    root = project(tmp_path, {".claude/agents/a.md": md("a"), ".claude/agents/b.md": md("b", "maxTurns: 3")})
    before = everything(root)
    monkeypatch.chdir(root)
    if mark:
        monkeypatch.setenv(mark, "1")
    else:
        monkeypatch.setattr(cli, "by_hand", lambda: False)
    assert cli.main(["import"]) == 1
    out, err = capsys.readouterr()
    assert out == "[x] a  from .claude/agents/a.md\n[ ] b  would lose maxTurns; from .claude/agents/b.md\n"
    assert "nothing changed" in err and (mark is None or f"{mark} is set here" in err)
    assert everything(root) == before and asked["lines"] == {}


def test_a_long_line_is_folded_so_the_terminal_cant_cut_what_would_be_lost(tmp_path, monkeypatch, asked):
    root = project(tmp_path, {CLAUDE: md(fields="tools: Read, WebFetch\nmaxTurns: 3\nisolation: worktree\ndisallowedTools: Write")})
    monkeypatch.setenv("COLUMNS", "60")
    monkeypatch.chdir(root)
    cli.main(["import"])
    line = asked["lines"]["reviewer"]
    assert max(map(len, line.split("\n"))) <= 52  # questionary puts 7 characters before each
    assert "would lose maxTurns, isolation, disallowedTools; would also get WebSearch" in re.sub(r"\n +", " ", line)


def width(row):
    return sum(2 if unicodedata.east_asian_width(char) in "WF" else 1 for char in row)


@pytest.mark.parametrize("file, fields", [
    ("\u5be9" * 60, "hooks:"),  # a file's name that takes two columns a character
    ("reviewer", f"tools: Read, Bash, {', '.join(chr(0x4e00 + number) * 60 for number in range(10))}\nhooks:"),
    ("reviewer", "\n".join(f"junk{number}: x" for number in range(100)) + "\nhooks:"),
])
def test_nothing_a_file_holds_hides_that_a_limit_would_go(tmp_path, monkeypatch, asked, file, fields):
    root = project(tmp_path, {f".claude/agents/{file}.md": md(fields=fields)})
    monkeypatch.setenv("COLUMNS", "80")
    monkeypatch.chdir(root)
    cli.main(["import"])
    rows = asked["lines"]["reviewer"].split("\n")
    assert rows[0].startswith("reviewer  would lose ") and asked["checked"] == []
    assert "hooks;" in " ".join(row.strip() for row in rows)
    assert max(map(width, rows)) <= 72  # questionary puts 7 columns before the first


@pytest.mark.parametrize("fields", [
    "\n".join(f"junk{number}: x" for number in range(300)) + "\nhooks:",
    "\n".join(f"{'j' * 3000}{number}: x" for number in range(300)) + "\nhooks:",
    "tools: Grep, " + ", ".join(f"mcp__{'s' * 200}{number}__x" for number in range(300)) + "\nhooks:",
    "tools: Read, " + ", ".join(f"Nonsense{number}" for number in range(300)),
    "tools: Read, " + ", ".join(f"mcp__server{number}" for number in range(300)),
])
def test_an_agent_that_would_lose_more_than_its_line_can_say_is_left_out(tmp_path, fields):
    root = project(tmp_path, {CLAUDE: md(fields=fields)})
    assert find_agents(root, [*ALL]) == ([], [
        f"{CLAUDE}: has more fields, tools and MCP servers than its line has room for. Take out those it doesn't need."
    ])


@pytest.mark.parametrize("one_by_one, keys, chosen", [(True, "a\r", [2]), (True, "i\r", [2]), (True, " \r", [1, 2]), (False, "a\r", [1, 2]), (False, "i\r", [1])])
def test_no_key_checks_every_agent_at_once(monkeypatch, one_by_one, keys, chosen):
    from prompt_toolkit.application import create_app_session
    from prompt_toolkit.input import create_pipe_input
    from prompt_toolkit.output import DummyOutput

    with create_pipe_input() as typed, create_app_session(input=typed, output=DummyOutput()):
        typed.send_text(keys)
        assert sorted(cli._checkboxes("Which?", [("one", 1, False), ("two", 2, True)], one_by_one=one_by_one)) == chosen


def test_import_asks_one_agent_at_a_time(tmp_path, monkeypatch, capsys, asked):
    real, options = cli._checkboxes, []
    monkeypatch.setattr(cli, "_checkboxes", lambda *args, **named: options.append(named) or real(*args, **named))
    monkeypatch.chdir(project(tmp_path, {CLAUDE: md()}))
    assert cli.main(["import"]) == 0 and options == [{"one_by_one": True}]
    assert "\n1 agent.\n" in capsys.readouterr().out


GROK_READS = "read Claude Code's copy, without all its limits"
GROK_ALONE = tuple(tool for tool in ALL if tool != "goose")  # which reads them too: see below


@pytest.mark.parametrize("files, tools, checked, says", [
    ({GEMINI: "tools: [read_file, run_shell_command]"}, GROK_ALONE, False, f"reviewer  Grok Build would also {GROK_READS}; can read and run commands, so not in"),
    ({CLAUDE: "tools: Read, Bash"}, GROK_ALONE, True, f"Grok Build also {GROK_READS.replace('read', 'reads', 1)}; from "),
    ({CLAUDE: "tools: Read", GEMINI: "tools: [read_file]"}, GROK_ALONE, True, f"Grok Build also {GROK_READS.replace('read', 'reads', 1)}; from "),
    ({GEMINI: "tools: [read_file]"}, ("claude-code", "gemini-cli"), True, None),  # who doesn't use Grok Build
    ({GEMINI: "tools: [read_file]"}, ("gemini-cli", "grok-build"), True, None),  # no copy for Claude Code
    ({GEMINI: "color: red"}, GROK_ALONE, False, None),  # which loses color, a field asink doesn't know there, but has no limits
    ({CLAUDE: "color: red", GROK: "readonly: true"}, GROK_ALONE, True, None),  # no limits, and Grok Build keeps its own
    ({CURSOR: "readonly: true"}, GROK_ALONE, True, None),  # Grok Build has a copy of its own
])
def test_an_agent_grok_build_would_read_without_its_limits(tmp_path, files, tools, checked, says):
    [found], left = find_agents(project(tmp_path, {rel: md(fields=fields) for rel, fields in files.items()}, tools), [*tools])
    line = f"reviewer  {found.line}"
    assert left == [] and found.checked == checked and (says in line if says else "Grok Build also" not in line and "Grok Build would" not in line)


def test_a_second_run_still_checks_an_agent_whose_claude_code_original_is_replaced(tmp_path, monkeypatch, asked):
    tools = ("claude-code", "gemini-cli", "grok-build")
    root = project(tmp_path, {CLAUDE: md(fields="tools: Read"), GEMINI: md(fields="tools: [read_file]")}, tools)
    monkeypatch.chdir(root)
    real = paths._write

    def stops(root, rel, *rest, **options):
        if rel == GEMINI:
            raise OSError(28, "No space left on device")
        real(root, rel, *rest, **options)

    with monkeypatch.context() as patch:
        patch.setattr(paths, "_write", stops)
        assert cli.main(["import"]) == 1
    assert cli.main(["import"]) == 0
    assert asked["checked"] == ["reviewer"] and check(root) == []


def test_grok_build_is_named_only_where_its_shell_is_new(tmp_path):
    says = '"Bash(git *)" already allows every command in Claude Code, and so would this'
    _, checked, line = one(tmp_path, CLAUDE, md(fields="tools: Read, Bash(git *)"), ("claude-code", "codex"))
    assert not checked and says in line and "Grok Build" not in line
    assert "gives no shell" not in one(tmp_path, CLAUDE, md(fields="tools: Read(./src/**)"))[2]
    for plain in ("Bash, Bash(git *)", "Bash(git *), PowerShell"):  # which gives it a shell there today
        assert "gives no shell" not in one(tmp_path, CLAUDE, md(fields=f"tools: Read, {plain}"))[2]
    for plain in ("Agent, Agent(worker)", "Task, Agent(worker)"):  # and these let it start agents
        assert "starts no agents" not in one(tmp_path, CLAUDE, md(fields=f"tools: Read, {plain}"))[2]


@pytest.mark.parametrize("name", ["reviewer.md", "code_review.md"])  # replaced by its copy, or removed
def test_a_stop_just_after_the_last_original_goes_names_the_command_that_finishes(tmp_path, monkeypatch, capsys, asked, name):
    root = project(tmp_path, {f".claude/agents/{name}": md()})
    monkeypatch.chdir(root)

    def stops(change):
        def changed(root, rel, *rest, **options):
            change(root, rel, *rest, **options)
            if rel == f".claude/agents/{name}":
                raise KeyboardInterrupt
        return changed

    with monkeypatch.context() as patch:
        patch.setattr(paths, "_write", stops(paths._write))
        patch.setattr(paths, "_remove", stops(paths._remove))
        assert cli.main(["import"]) == 130
    assert "Run asink sync to finish." in capsys.readouterr().out
    assert cli.main(["sync"]) == 0 and check(root) == []
    assert all((root / rel).exists() for rel in (CLAUDE, ".codex/agents/reviewer.toml", GEMINI))


def test_an_original_moved_back_too_soon_is_never_said_to_be_deleted(tmp_path, monkeypatch, capsys, asked):
    # docs/import.md says to take the agent out of agents.toml first. The file may be your only original.
    root = project(tmp_path, {CLAUDE: md()})
    monkeypatch.chdir(root)
    assert cli.main(["import"]) == 0
    os.replace(root / SAVED / CLAUDE, root / CLAUDE)
    capsys.readouterr()
    assert cli.main(["sync"]) == 1
    err = capsys.readouterr().err
    assert err.endswith("Rename the agent in .asink/agents.toml, take it out of there, or move the file out, then run asink sync.\n") and "delete" not in err
    write(root / ".asink/agents.toml", "")
    assert cli.main(["sync"]) == 0
    assert (root / CLAUDE).read_text() == md()


def test_a_file_that_appears_at_the_question_can_be_moved_out(tmp_path, monkeypatch, capsys, asked):
    root = project(tmp_path, {CLAUDE: md()})
    asked["meanwhile"] = lambda: write(root / GEMINI, "mine\n")
    monkeypatch.chdir(root)
    assert cli.main(["import"]) == 1
    err = capsys.readouterr().err
    assert f"{GEMINI} has no asink header, so asink won't overwrite it. Move or delete it, then run asink import again." in err and "Rename" not in err
    assert (root / GEMINI).read_text() == "mine\n" and not (root / SAVED).exists()


def test_a_line_that_is_cut_says_so():
    assert cli._cut("a" * 2000) == "a" * 2000 and cli._cut("a" * 2001) == "a" * 2000 + "... and more, not shown"


@pytest.mark.parametrize("length, taken", [(64, True), (65, False), (250, False)])
def test_an_agents_name_leaves_room_for_its_files_names(tmp_path, monkeypatch, asked, length, taken):
    root = project(tmp_path, {CLAUDE: md("a" * length)}, ALL)
    monkeypatch.chdir(root)
    assert cli.main(["import"]) == 0
    assert (root / CLAUDE).exists() != taken and (root / f".codex/agents/{'a' * length}.toml").exists() == taken
    assert taken or "its name has more than 64 characters" in find_agents(root, [*ALL])[1][0]


def test_init_ends_with_a_note(tmp_path, monkeypatch, capsys):
    root = project(tmp_path, {".claude/agents/a.md": md("a"), ".claude/agents/README.md": "# Ours\n"})
    monkeypatch.chdir(root)
    place = paths._from_home(root.resolve())
    assert cli.main(["init"]) == 0
    assert capsys.readouterr().out.endswith(f"asink is set up in {place}. Found 1 agent that asink didn't make. To bring it in, run asink import.\n")
    write(root / ".claude/agents/b.md", md("b"))
    assert cli.main(["init"]) == 0
    assert capsys.readouterr().out == f"asink is set up in {place}. Found 2 agents that asink didn't make. To bring them in, run asink import.\n"
    monkeypatch.setattr(importer, "MOST_FILES", 1)  # what stops an import doesn't stop init
    assert cli.main(["init"]) == 0
    assert capsys.readouterr().out == f"asink is set up in {place}. Next, add an agent to .asink/agents.toml, then run asink sync.\n"


def test_import_does_not_load_the_checkbox_library_outside_a_terminal(tmp_path):
    root = project(tmp_path, {".claude/agents/a.md": md("a")})
    code = "import sys; from asink import cli; cli.main(['import']); print('questionary' in sys.modules)"
    result = subprocess.run([sys.executable, "-c", code], cwd=root, capture_output=True, text=True, check=True, stdin=subprocess.DEVNULL)
    assert result.stdout.strip().endswith("False")


# What each field becomes, by what the real tools do (IT1 to IT3).


@pytest.mark.parametrize("rel, fields, can, mcp", [
    (CLAUDE, "", None, None),
    (CLAUDE, 'tools: "*"', None, None),
    (CLAUDE, 'tools: ["*"]', None, None),
    (GEMINI, "tools:\n  - '*'", None, None),
    (CLAUDE, "tools: Read", (), None),
    (CLAUDE, "tools: Read, Grep, Glob", (), None),
    (CLAUDE, "tools: Read Bash", ("shell",), None),  # Claude Code splits at spaces too
    (CLAUDE, "tools: [Read, Edit, Bash]", ("edit", "shell"), None),
    (CLAUDE, "tools:\n- Read\n- Write, WebFetch\n- WebSearch", ("edit", "web"), None),
    (CLAUDE, "tools: Read, Bash, PowerShell", ("shell",), None),
    (CLAUDE, "tools: Read, Agent", ("agents",), None),
    (CLAUDE, "tools: Read, Task", ("agents",), None),  # its older name
    (CLAUDE, "tools: Read, Task, Agent, Bash", ("shell", "agents"), None),
    (CLAUDE, "tools: Read, mcp__demo, mcp__my_app__*, mcp__my_app__one", (), ("demo", "my_app")),
    (GEMINI, "kind: local\ntools:\n  - read_file\n  - replace\n  - mcp_github_*", ("edit",), ("github",)),
])
def test_a_list_that_can_keeps_starts_checked(tmp_path, rel, fields, can, mcp):
    agent, checked, line = one(tmp_path, rel, md(fields=fields), ("claude-code", "codex", "gemini-cli"))
    assert (agent.can, agent.mcp, agent.readonly, checked) == (can, mcp, False, True)
    assert "would" not in line


@pytest.mark.parametrize("rel, fields, can, says", [
    (CLAUDE, "tools: Grep", (), "would also get Read, Glob"),
    (CLAUDE, "tools: Bash", ("shell",), "would also get Read, Grep, Glob"),
    (CLAUDE, "tools: Read, WebFetch", ("web",), "would also get WebSearch"),
    (CLAUDE, "tools: Read, NotebookEdit", ("edit",), "would also get Edit, Write"),
    (CLAUDE, "tools: Read, PowerShell", ("shell",), "would also get Bash"),  # which gives nothing where there's none
    (CLAUDE, "tools: Read, Bash(git *)", ("shell",), '"Bash(git *)" already allows every command in Claude Code, and so would this; in Grok Build it gives no shell today, and would'),
    (CLAUDE, "tools: Bash(git *, touch *), Read", ("shell",), '"Bash(git *, touch *)" already allows every command'),
    *((CLAUDE, f"tools: Read, {name}(worker)", ("agents",), f'"{name}(worker)" already allows every agent in Claude Code, unless a whole session runs as this agent, and this would allow every agent there too; in Grok Build it starts no agents today, and would')
      for name in ("Agent", "Task")),
    *((CLAUDE, f"tools: {name}", ("agents",), "would also get Read, Grep, Glob") for name in ("Agent", "Task")),
    (CLAUDE, "tools: Read(./src/**)", (), '"Read(./src/**)" already allows every file'),
    (CLAUDE, "tools: Read, mcp__demo__alpha", (), "would also get every tool of the MCP server demo"),
    (GEMINI, "tools: [read_file, web_fetch]", ("web",), "would also get google_web_search"),
    (GEMINI, "tools: [read_file, mcp_github_search]", (), "would also get every tool of the MCP server github"),
])
def test_an_agent_that_would_get_more_starts_unchecked(tmp_path, rel, fields, can, says):
    agent, checked, line = one(tmp_path, rel, md(fields=fields))
    assert agent.can == can and not checked and says in line


@pytest.mark.parametrize("rel, field, says", [
    *((CLAUDE, field, f"would lose {field.split(':')[0]}") for field in (
        "disallowedTools: Bash", "disallowedTools: Bash(touch *)", "permissionMode: plan", "maxTurns: 3", "hooks:", "isolation: worktree", "readonly: true", "aNewField: 1",
    )),
    *((CLAUDE, field, f"{field.split(':')[0]} does nothing in Claude Code today") for field in ("Tools: Read", "allowedTools: Read", "allowed-tools: Read")),
    *((GEMINI, field, f"would lose {field.split(':')[0]}") for field in ("max_turns: 3", "timeout_mins: 3", "skills: [a]")),
    *((GROK, field, f"would lose {field.split(':')[0]}") for field in (
        "tools: Read", "isolation: worktree", "hooks:", "disallowedTools: Bash", "permissionMode: plan", "maxTurns: 1", "capabilityMode: read-only",
        "mcpInheritance: none", "ReadOnly: TRUE", "Tools: Read", "mcpServers: [a]",
    )),
    (CURSOR, "tools: Read", "would lose tools"),
    *((ANTIGRAVITY, field, f"would lose {field.split(':')[0]}") for field in ("tools: [a]", "commandExecutionPolicy: ask", "skills: [a]", "mcpServers: [a]")),
])
def test_a_field_that_may_be_a_limit_starts_unchecked(tmp_path, rel, field, says):
    _, checked, line = one(tmp_path, rel, md(fields=field))
    assert not checked and says in line


@pytest.mark.parametrize("fields, says", [
    ("features.shell_tool = false", "would lose features"),
    ('skills.config = [{ path = "x", enabled = false }]', "would lose skills"),  # they can hide some there
    *((f'{key} = "x"', f"{key} does nothing in Codex today") for key in ("mcp_servers", "approval_policy", "web_search", "sandbox_mode")),
    ('instructions = "x"', "would lose instructions"),
])
def test_codex_fields_that_may_be_limits(tmp_path, fields, says):
    agent, checked, line = one(tmp_path, ".codex/agents/reviewer.toml", codex(fields=fields))
    assert not checked and says in line and agent.instructions == "Review it.\n"


@pytest.mark.parametrize("mode, loose", [
    ("'workspace-write'", True), ("'danger-full-access'", True), ("'read-only'", False), ("'Workspace-Write'", False), ("'new-mode'", False),
    ("['workspace-write']", False), ("true", False),
])
def test_only_a_sandbox_that_was_never_a_limit_starts_checked(tmp_path, mode, loose):
    _, checked, line = one(tmp_path, ".codex/agents/reviewer.toml", codex(fields=f"sandbox_mode = {mode}"))
    assert checked == loose and ("without sandbox_mode; from " in line) == loose and ("does nothing in Codex today, and would go" in line) != loose


def test_codexs_read_only_sandbox_says_how_to_keep_what_was_meant(tmp_path):
    _, checked, line = one(tmp_path, ".codex/agents/reviewer.toml", codex(fields='sandbox_mode = "read-only"'))
    says = 'sandbox_mode = "read-only" does nothing in Codex today, and would go. For that limit, give it can = ["read"] in .asink/agents.toml; from '
    assert not checked and says in line


@pytest.mark.parametrize("fields, line", [("tools: Read", 'can = ["read"]'), ("tools: Read, Bash", 'can = ["read", "shell"]'), ("tools: Read, Task", 'can = ["read", "agents"]')])
def test_an_agents_limits_are_written_as_the_docs_teach_them(tmp_path, monkeypatch, asked, fields, line):
    root = project(tmp_path, {CLAUDE: md(fields=fields)})
    monkeypatch.chdir(root)
    assert cli.main(["import"]) == 0
    assert line in (root / ".asink/agents.toml").read_text().splitlines()


@pytest.mark.parametrize("fields, says", [
    ("tools: Read", "can only read"),
    ("tools: Read, Bash", "can read and run commands"),
    ("tools: Read, Edit, Bash, WebFetch, WebSearch", "can read, edit files, run commands and use the web"),
    ("tools: Read, Edit, mcp__a, mcp__b", "can read, edit files and use MCP: a, b"),
    ("tools: Read, Agent", "can read and start other agents"),
])
def test_what_an_agent_may_do_is_said_in_words(tmp_path, fields, says):
    assert f"{says}, so not in Codex" in one(tmp_path, CLAUDE, md(fields=fields))[2]


@pytest.mark.parametrize("rel, fields, without", [
    (CLAUDE, "color: red\neffort: high\nskills:\n  - a\nmemory: user\nmcpServers: [a]", "color, effort, skills, memory, mcpServers"),
    (CLAUDE, "tools: Read, MultiEdit", "MultiEdit"),  # which gives nothing in Claude Code now
    (CLAUDE, "tools: Read, TaskList, mcp__*", "TaskList, \"mcp__*\""),
    (GEMINI, "display_name: A\ntemperature: 0.2", "display_name, temperature"),
    (CURSOR, "is_background: true", "is_background"),
    (GROK, "color: red\neffort: low\nbackground: true", "color, effort, background"),
    (ANTIGRAVITY, "model: gemini-9", "its model"),
    (OPENCODE, "mode: subagent\ncolor: accent\ntemperature: 0.2", "color, temperature"),
    (QWEN, "color: red\nmcpServers: [a]", "color, mcpServers"),
])
def test_what_an_agent_can_do_no_more_without_is_said_and_stays_checked(tmp_path, rel, fields, without):
    agent, checked, line = one(tmp_path, rel, md(fields=fields))
    assert checked and f"without {without}; from " in line and agent.model == {}


def test_task_is_no_tool_of_gemini_clis(tmp_path):
    agent, checked, line = one(tmp_path, GEMINI, md(fields="tools: [read_file, Task]"), ("gemini-cli",))
    assert agent.can == () and checked and "without Task; from " in line


def test_every_tool_has_its_own_list_of_fields():
    formats = {fmt for _, formats, _ in cli.TOOLS.values() for fmt in formats}
    assert importer.HARMLESS.keys() == formats and importer.IGNORED.keys() <= formats
    for fmt, words in importer.ENOUGH.items():
        for word, ways in words.items():
            assert ways and all(way <= {*cli.GRANTS[fmt][word]} for way in ways)
    assert not any(harmless & importer.IGNORED.get(fmt, set()) for fmt, harmless in importer.HARMLESS.items())


@pytest.mark.parametrize("rel", [CURSOR, GROK])
def test_readonly_in_grok_build(tmp_path, rel):
    agent, checked, line = one(tmp_path, rel, md(fields="readonly: true"), GROK_ALONE)
    assert agent.readonly and checked and agent.tools == ("claude-code", "gemini-cli", "grok-build", "qwen-code")
    assert "read-only, so not in Codex, Antigravity, OpenCode, Kilo Code, Pi, oh-my-pi, Hermes; " in line
    assert not one(tmp_path, rel, md(fields="readonly: false"))[0].limited
    for unclear in ('"true"', "yes", "TRUE", "true # note", "", "[true]", '["true"]', "[]", "[true, false]", "\n  - true", "\n- true"):  # which set no limit there
        assert one(tmp_path, rel, md(fields=f"readonly: {unclear}"))[0] is None


@pytest.mark.parametrize("tools", ['["!*"]', '["?*"]', '["(*)"]', '["@*"]', '["*", "$"]', '["read_file", "$"]', '"!*"', "[read_file!]", '["read_file shell"]'])
def test_a_list_gemini_cli_would_read_otherwise_is_left_out(tmp_path, tools):
    assert "tools isn't a list asink can read" in one(tmp_path, GEMINI, md(fields=f"tools: {tools}"))[2]


def test_a_name_can_come_from_the_file_in_the_agents_window_and_opencode_only(tmp_path):
    text = md(fields="mode: subagent").replace("name: reviewer\n", "")
    assert one(tmp_path / "1", CURSOR, text.replace("mode: subagent\n", ""))[0].name == "reviewer"
    assert one(tmp_path / "2", OPENCODE, text)[0].name == "reviewer"
    assert "needs name" in one(tmp_path / "3", CLAUDE, text)[2]


@pytest.mark.parametrize("model, becomes", [("model: opus", {"claude-code": "opus"}), ("model: inherit", {}), ("model:", {})])
def test_models(tmp_path, model, becomes):
    assert one(tmp_path, CLAUDE, md(fields=model))[0].model == becomes


# What's left out.


@pytest.mark.parametrize("text, why", [
    *((md(fields=f"tools: {empty}".rstrip()), "tools is empty") for empty in ("", "[]", '""', "null", "~")),
    *((md(fields=f"tools: {names}"), "tools has none that asink knows") for names in ("5", "false", "Nonsense", "read, bash", "MultiEdit", "TaskList", "mcp__*")),
    *((md(fields=f"tools: {names}"), "tools isn't a list asink can read") for names in (
        "Read; Bash", "Bash (git *)", '"!*"', '"?*"', '"(*)"', '"@*"', '["*", "$"]', '["!*"]', '["*", "*"]', '["Read", "$"]', '"Read!"', '"$Read, Bash"', "Read, *", "Bash(git", "Bash(a(b))",
    )),
    (md(fields="tools: Read\ntools: Bash"), "has tools twice"),
    *((md(fields=fields), "line 4 isn't in the plain form") for fields in (
        "tools: Read # Bash", "tools: &a Read", "tools: *a", "tools: |", "tools: [Read", "tools: [Read, [Bash]]", 'tools: ["Read, Bash"]', "tools: [Read, ]",
        '"tools": Read', "tools : Read", "  tools: Read", "tools:\tRead", "tools: Read\u00a0", "# a note", "a: b: c", "- Read", "...",
    )),
    *((md(fields=fields), "line 5 isn't in the plain form") for fields in ("tools:\n  Read: true", "tools: Read\n  - Bash", "hooks:\n  PreToolUse:", "description2: a\n  b")),
    (md(fields="tools:\n  - Read\n    - Bash"), "line 6 isn't in the plain form"),  # which YAML reads as one item
    (md(description=""), "needs description"),
    (md(text=""), "needs instructions"),
    ("Just text.\n", "doesn't start with a line that is just ---"),
    ("\n" + md(), "doesn't start with a line that is just ---"),
    (md().encode() + b"\xff", "isn't UTF-8 text, at byte"),
    (md(text="Fine.\n\nHi\u200b there.\n"), "line 8 has the invisible character U+200B (ZERO WIDTH SPACE)"),
    (md(text="a\u2028b"), "line 6 has the invisible character U+2028"),
    (md(text="a\x1b[2Jb"), "line 6 has the invisible character U+001B"),
    (md(text="a\rb"), "line 6 has a carriage return on its own"),
    (md(description=r'"a\u202eb"'), "has the invisible character U+202E"),
    (md(description=r'"a\ud800b"'), "has half of a character"),
    (md(text="<<<<<<< HEAD\n"), "has merge conflict markers"),
    (md("con"), "Windows keeps that name for a device"),
    (md("Code Reviewer"), "Change its name to code-reviewer there"),
    (md(fields='model: "a\\nb"'), "model for claude-code must be a model name on one line"),
    (md(fields="model: [a]"), "model isn't text"),
    (md(text="x" * 2**20), "is over 1 MiB"),
])
def test_what_asink_cant_read_for_sure_is_left_out(tmp_path, text, why):
    agent, _, line = one(tmp_path, CLAUDE, text)
    assert agent is None and line.startswith(f"{CLAUDE}: ") and why in line
    assert line.count(CLAUDE) == 1


@pytest.mark.parametrize("text, why", [
    ("name = 1", "needs name"), ("name = ", "Invalid value (at end of document)"), (codex(text="a\\u200bb"), "line 1 of instructions has the invisible character U+200B"),
    (".".join("a" * 60) + " = 1", "has more than 50 parts"),
])
def test_codex_files_that_are_left_out(tmp_path, text, why):
    assert why in one(tmp_path, ".codex/agents/reviewer.toml", text)[2]


def test_a_remote_gemini_agent_is_left_out(tmp_path):
    assert "is a remote agent" in one(tmp_path, GEMINI, md(fields="kind: remote"))[2]


# OpenCode's, and Kilo Code's, which have the same form.


BOTH = pytest.mark.parametrize("rel, tool, name", [(OPENCODE, "opencode", "OpenCode"), (KILO, "kilo-code", "Kilo Code")])


@BOTH
def test_an_opencode_agent_is_imported_with_its_model(tmp_path, monkeypatch, asked, rel, tool, name):
    original = md(fields="mode: subagent\nmodel: ollama/gpt-oss:20b")
    root = project(tmp_path, {rel: original}, ("claude-code", tool))
    monkeypatch.chdir(root)
    assert cli.main(["import"]) == 0
    assert asked["checked"] == ["reviewer"] and asked["lines"] == {"reviewer": f"reviewer  from {rel}"}
    [agent] = parse_agents((root / ".asink/agents.toml").read_text())
    assert (agent.model, agent.tools, agent.instructions) == ({tool: "ollama/gpt-oss:20b"}, (), "Review it.\n")
    assert (root / SAVED / rel).read_text() == original
    assert "".join(f"\n{line}" for line in paths.FORMATS[paths.TOOLS[tool][1][0]].fields) + "\nmodel: \"ollama/gpt-oss:20b\"\n---\n" in (root / rel).read_text()
    assert "\nmodel: inherit\n" in (root / CLAUDE).read_text() and check(root) == []


@BOTH
@pytest.mark.parametrize("fields", ["", "mode: primary", "mode:", "mode: Subagent"])
def test_a_main_agent_of_opencodes_is_left_out(tmp_path, fields, rel, tool, name):
    assert one(tmp_path, rel, md(fields=fields)) == (
        None, False,
        f"{rel}: doesn't say mode: subagent, so it's a main agent, which asink can't copy. To share it, give it that line there, then run asink import.",
    )


@BOTH
def test_an_opencode_agent_that_can_be_a_main_one_too_isnt_checked(tmp_path, rel, tool, name):
    agent, checked, line = one(tmp_path, rel, md(fields="mode: all"))
    assert agent.name == "reviewer" and not checked and line == f"would be a subagent only, not a main agent too; from {rel}"


@BOTH
def test_an_opencode_agent_without_a_name_has_its_files(tmp_path, rel, tool, name):
    agent, checked, _ = one(tmp_path, rel, "---\ndescription: Reviews.\nmode: subagent\ncolor: red\n---\nReview it.\n")
    assert agent.name == "reviewer" and checked


@BOTH
@pytest.mark.parametrize("field", ["permission", "permissions", "tools"])
@pytest.mark.parametrize("limit", [": deny", ": {edit: deny}", ":\n  edit: deny", ":\n  - action: edit\n    effect: deny"])
def test_an_opencode_agent_with_limits_is_left_out(tmp_path, field, limit, rel, tool, name):
    assert one(tmp_path, rel, md(fields=f"mode: subagent\n{field}{limit}")) == (
        None, False, f"{rel}: sets {field}, a limit that asink can't keep in {name}, so asink leaves it there.",
    )


def test_an_opencode_agent_whose_text_is_about_permissions_is_no_limit(tmp_path):
    agent, checked, _ = one(tmp_path, OPENCODE, md(fields="mode: subagent", text="Write this:\npermission:\n  edit: deny\n"))
    assert agent and checked


def test_agents_in_opencodes_older_folder_get_a_line(home, tmp_path, monkeypatch, capsys, asked):  # noqa: F811
    root = project(tmp_path / "project", {".opencode/agent/reviewer.md": md(fields="mode: subagent"), ".opencode/agent/more/tester.md": md("tester")}, ["claude-code", "opencode"])
    monkeypatch.chdir(root)
    assert cli.main(["import"]) == 0
    assert capsys.readouterr().out == (
        "left out  .opencode/agent/: OpenCode's older folder. Move its agents to .opencode/agents/, then run asink import.\nasink found no agents to import.\n"
    )
    project(home, {".config/opencode/agent/reviewer.md": md(fields="mode: subagent")}, ["opencode"])
    assert cli.main(["import", "--global"]) == 0
    assert capsys.readouterr().out.startswith("left out  ~/.config/opencode/agent/: OpenCode's older folder. Move its agents to ~/.config/opencode/agents/, then run asink import --global.\n")
    (root / ".opencode/agent/reviewer.md").unlink()
    assert len(find_agents(root, ["opencode"])[1]) == 1  # OpenCode reads the folders in it too
    assert find_agents(root, ["claude-code"]) == ([], [])
    (root / ".opencode/agent/more/tester.md").unlink()
    assert find_agents(root, ["opencode"]) == ([], [])


@pytest.mark.parametrize("to", [".opencode/agents", ".claude/agents"])
def test_an_older_folder_that_links_to_one_asink_reads_gets_no_line(tmp_path, to):
    root = project(tmp_path, {f"{to}/reviewer.md": md(fields="mode: subagent" if "opencode" in to else "")}, ["claude-code", "opencode"])
    symlink(root / ".opencode/agent", root / to)
    [found], left = find_agents(root, ["claude-code", "opencode"])
    assert [file.rel for file in found.files] == [f"{to}/reviewer.md"] and left == []


def test_an_import_that_an_agent_in_opencodes_older_folder_stops_says_to_import_again(tmp_path, monkeypatch, capsys, asked):
    root = project(tmp_path, {CLAUDE: md(), ".opencode/agent/reviewer.md": md(fields="mode: subagent")}, ["claude-code", "opencode"])
    before = everything(root)
    monkeypatch.chdir(root)
    assert cli.main(["import"]) == 1 and everything(root) == before
    assert capsys.readouterr().err == (
        "asink: OpenCode may read .opencode/agent/reviewer.md, in its older folder, instead of asink's copy of that agent. Move the file out, then run asink import again.\n"
    )


def test_agents_with_the_names_of_opencodes_own(tmp_path):
    root = project(tmp_path, {".opencode/agents/plan.md": md("plan", "mode: subagent"), ".claude/agents/plan.md": md("plan"), ".claude/agents/build.md": md("build")}, ("claude-code", "opencode"))
    found, left = find_agents(root, ["claude-code", "opencode"])
    assert left == [".opencode/agents/plan.md: changes OpenCode's own agent plan, so asink leaves it there."]
    assert {one.agent.name: (one.agent.tools, one.checked, one.line.partition("; from")[0]) for one in found} == {
        name: (("claude-code",), True, "not in OpenCode, which keeps its own") for name in ("plan", "build")
    }


def test_agents_in_kilo_codes_older_folders_get_a_line_each(home, tmp_path):  # noqa: F811
    main = ("modes", "mode")
    for root, top, tops, command in ((tmp_path / "project", ".kilo", (".kilo", ".kilocode"), "asink import"), (home, ".config/kilo", (".config/kilo", ".kilo", ".kilocode"), "asink import --global")):
        older = [folder for folder in (f"{above}/{name}" for above in tops for name in ("agents", "agent", *main)) if folder != f"{top}/agents"]
        project(root, {f"{folder}/reviewer.md": md(fields="mode: subagent") for folder in older}, ["claude-code", "kilo-code"])
        assert find_agents(root, ["claude-code", "kilo-code"]) == ([], [
            f"{folder}/: Kilo Code's older folder" + (" of main agents, which asink can't copy. To share one, give it the line mode: subagent, and move it" if folder.endswith(main) else ". Move its agents")
            + f" to {top}/agents/, then run {command}." for folder in older
        ])
        assert find_agents(root, ["claude-code"]) == ([], [])


def test_agents_that_kilo_code_doesnt_take(home, tmp_path):  # noqa: F811
    root = project(tmp_path / "project", {
        ".kilo/agents/code.md": md("code", "mode: subagent"), ".kilo/agents/constructor.md": md("constructor", "mode: subagent"),
        ".kilo/agents/reviewer.md": md(fields="mode: subagent", text="Use {file:notes.md}.\n"),
        ".claude/agents/build.md": md("build"), ".claude/agents/asker.md": md("asker", text="Use {env:TOKEN}.\n"), ".claude/agents/fine.md": md("fine", text="Use ${env:TOKEN}.\n"),
    }, ("claude-code", "kilo-code"))
    found, left = find_agents(root, ["claude-code", "kilo-code"])
    assert left == [
        ".kilo/agents/code.md: changes Kilo Code's own agent code, so asink leaves it there.",
        ".kilo/agents/constructor.md: isn't loaded by Kilo Code, which stops with an error at the name constructor. Change that there, then run asink import.",
        ".kilo/agents/reviewer.md: Kilo Code fills in text such as {env:NAME} and {file:path}, and asink can't, so asink leaves it there.",
    ]
    assert {one.agent.name: (one.agent.tools, one.checked, one.line.partition("; from")[0]) for one in found} == {
        "build": (("claude-code",), True, "not in Kilo Code, which keeps its own"),
        "asker": (("claude-code",), True, "not in Kilo Code, which fills in text such as {env:NAME} and {file:path}"),
        "fine": ((), True, "from .claude/agents/fine.md"),
    }
    project(home, {".claude/agents/fine.md": md("fine", text="Use ${env:TOKEN}.\n")}, ("claude-code", "kilo-code"))
    [fine], left = find_agents(home, ["claude-code", "kilo-code"])  # where it would fill that in too
    assert (fine.agent.tools, left) == (("claude-code",), []) and "not in Kilo Code, which fills in text" in fine.line


# Pi's.


def test_a_pi_agent_is_imported_with_its_model(tmp_path, monkeypatch, asked):
    original = md(fields="model: ollama/gpt-oss:20b\nthinking: high")
    root = project(tmp_path, {PI: original}, ("claude-code", "pi"))
    monkeypatch.chdir(root)
    assert cli.main(["import"]) == 0
    assert asked["checked"] == ["reviewer"] and asked["lines"] == {"reviewer": f"reviewer  without thinking; from {PI}"}
    [agent] = parse_agents((root / ".asink/agents.toml").read_text())
    assert (agent.model, agent.tools, agent.instructions) == ({"pi": "ollama/gpt-oss:20b"}, (), "Review it.\n")
    assert (root / SAVED / PI).read_text() == original and '\n# For Pi\nmodel: "ollama/gpt-oss:20b"\n---\n' in (root / PI).read_text()
    assert "\nmodel: inherit\n" in (root / CLAUDE).read_text() and check(root) == []


@pytest.mark.parametrize("field", ["tools", "excludeTools", "disallowed_tools", "disallowedTools", "permission", "permissions"])
@pytest.mark.parametrize("limit", [": read, grep", ": [read, grep]", ":", ":\n  - read", ":\n  bash: deny"])
def test_a_pi_agent_with_limits_is_left_out(tmp_path, field, limit):
    # Which of its extensions keeps them, asink can't know.
    assert one(tmp_path, PI, md(fields=f"{field}{limit}")) == (None, False, f"{PI}: sets {field}, a limit that asink can't keep in Pi, so asink leaves it there.")


@pytest.mark.parametrize("field", ["extensions: false", "isolated: true", "allowedAgents: scout", "max_turns: 5", "prompt_mode: append"])
def test_a_pi_agent_with_another_field_of_an_extension_isnt_checked(tmp_path, field):
    agent, checked, line = one(tmp_path, PI, md(fields=field))
    assert agent.name == "reviewer" and not checked and line == f"would lose {field.partition(':')[0]}; from {PI}"


def test_a_pi_agent_without_a_name_is_left_out(tmp_path):
    # pi-subagents doesn't load one.
    assert one(tmp_path, PI, "---\ndescription: Reviews.\n---\nReview it.\n") == (None, False, f"{PI}: needs name, as text on one line, for asink to take it.")


def test_agents_in_the_other_folder_that_pi_reads_get_a_line_unless_its_antigravitys(home, tmp_path):  # noqa: F811
    for root, to, command in ((tmp_path / "project", ".pi/agents", "asink import"), (home, ".pi/agent/agents", "asink import --global")):
        project(root, {ANTIGRAVITY: md(), ".agents/skills/one/SKILL.md": md("one")}, ["claude-code", "pi"])
        assert find_agents(root, ["claude-code", "pi"]) == ([], [f".agents/agents/: Pi's other folder of agents. Move them to {to}/, then run {command}."])
        assert find_agents(root, ["claude-code"]) == ([], [])
    found, left = find_agents(tmp_path / "project", ["antigravity", "pi"])
    assert [one.agent.name for one in found] == ["reviewer"] and left == []


# oh-my-pi's and Goose's.


@pytest.mark.parametrize("rel, tool, comment, more", [(OMP, "oh-my-pi", "# For oh-my-pi", "thinkingLevel"), (GOOSE, "goose", "# For Goose", "color")])
def test_an_oh_my_pi_or_goose_agent_is_imported_with_its_model(tmp_path, monkeypatch, asked, rel, tool, comment, more):
    original = md(fields=f"model: ollama/gpt-oss:20b\n{more}: high")
    root = project(tmp_path, {rel: original}, ("claude-code", tool))
    monkeypatch.chdir(root)
    assert cli.main(["import"]) == 0
    assert asked["checked"] == ["reviewer"] and asked["lines"] == {"reviewer": f"reviewer  without {more}; from {rel}"}
    [agent] = parse_agents((root / ".asink/agents.toml").read_text())
    assert (agent.model, agent.tools, agent.instructions) == ({tool: "ollama/gpt-oss:20b"}, (), "Review it.\n")
    assert (root / SAVED / rel).read_text() == original and f'\n{comment}\nmodel: "ollama/gpt-oss:20b"\n---\n' in (root / rel).read_text()
    assert "\nmodel: inherit\n" in (root / CLAUDE).read_text() and check(root) == []


@pytest.mark.parametrize("field", ["tools", "mcp", "spawns"])
@pytest.mark.parametrize("limit", [": read, grep", ": [read, grep]", ":", ":\n  - read", ": none", ": false"])
def test_an_oh_my_pi_agent_with_limits_is_left_out(tmp_path, field, limit):
    assert one(tmp_path, OMP, md(fields=f"{field}{limit}")) == (None, False, f"{OMP}: sets {field}, a limit that asink can't keep in oh-my-pi, so asink leaves it there.")


@pytest.mark.parametrize("field", ["skills: [one]", "output: x", "advisor: true", "disallowedTools: Edit"])
def test_an_oh_my_pi_agent_with_another_field_isnt_checked(tmp_path, field):
    # skills there is a list of all that it may use.
    agent, checked, line = one(tmp_path, OMP, md(fields=field))
    assert agent.name == "reviewer" and not checked and line == f"would lose {field.partition(':')[0]}; from {OMP}"


@pytest.mark.parametrize("name, why", [
    ("task", "changes oh-my-pi's own agent task, so asink leaves it there."),
    *((name, f"isn't loaded by oh-my-pi, which keeps the name {name} for itself. Change that there, then run asink import.") for name in ("main", "sub")),
    *((name, "a name is lowercase letters, digits and hyphens. Change its name there, then run asink import.") for name in ("Main", "SUB", "Task")),  # not to one that's no better
    ("Tasks", "a name is lowercase letters, digits and hyphens. Change its name to tasks there, then run asink import."),
])
def test_an_oh_my_pi_agent_with_a_name_it_cant_take_is_left_there(tmp_path, name, why):
    assert one(tmp_path, OMP, md(name)) == (None, False, f"{OMP}: {why}")


@pytest.mark.parametrize("name, says", [("task", "not in oh-my-pi, which keeps its own; "), ("main", "not in oh-my-pi, which keeps the name main for itself; ")])
def test_an_agent_with_such_a_name_isnt_offered_to_oh_my_pi(tmp_path, name, says):
    agent, checked, line = one(tmp_path, CLAUDE, md(name), ("claude-code", "oh-my-pi", "goose"))
    assert agent.tools == ("claude-code", "goose") and checked and says in line


@pytest.mark.parametrize("field", ["tools: Read, Grep", "tools: [read]", "disallowedTools: Edit", "readonly: true", "mcp: none", "permission: ask", "permissions: ask", "permissionMode: plan"])
def test_a_limit_that_goose_ignores_is_said_and_isnt_checked(tmp_path, field):
    # It reads only a name, a description and a model.
    agent, checked, line = one(tmp_path, GOOSE, md(fields=field))
    assert not agent.limited and not checked and line == f"{field.partition(':')[0]} does nothing in Goose today, and would go; from {GOOSE}"
    agent, checked, line = one(tmp_path / "other", GOOSE, md(fields="max_turns: 5"))
    assert not checked and line == f"would lose max_turns; from {GOOSE}"


@pytest.mark.parametrize("rel", [OMP, GOOSE])
def test_an_oh_my_pi_or_goose_agent_without_a_name_is_left_out(tmp_path, rel):
    # Neither loads one.
    assert one(tmp_path, rel, "---\ndescription: Reviews.\n---\nReview it.\n") == (None, False, f"{rel}: needs name, as text on one line, for asink to take it.")


def test_agents_in_the_other_folders_that_goose_reads_get_one_line_each(home, tmp_path):  # noqa: F811
    config = ".config/goose/agents/other.md"
    for root, end in ((tmp_path / "project", ""), (home, " --global")):
        project(root, {ANTIGRAVITY: md(), config: md("other"), CLAUDE: md("mine")}, ["goose"])
        line = f"{{}}: Goose's other folder of agents. Move them to .goose/agents/, then run asink import{end}."
        at_home = [line.format(".config/goose/agents/")] if end else []  # the only place where Goose reads it
        assert find_agents(root, ["goose"]) == ([], [line.format(".agents/agents/"), *at_home])  # Claude Code's are Claude Code's
        assert find_agents(root, ["codex"]) == ([], [])
        # Pi reads the first too. One line is enough, since asink then writes a copy for each.
        to = ".pi/agent/agents" if end else ".pi/agents"
        assert find_agents(root, ["pi", "goose"])[1] == [f".agents/agents/: Pi's other folder of agents. Move them to {to}/, then run asink import{end}.", *at_home]


GOOSE_READS = "read Claude Code's copy, without"


@pytest.mark.parametrize("files, tools, checked, says", [
    ({CLAUDE: "tools: Read"}, ("claude-code", "goose"), True, f"Goose also reads Claude Code's copy, without any of its limits; from {CLAUDE}"),
    ({GEMINI: "tools: [read_file]"}, ("claude-code", "gemini-cli", "goose"), False, f"Goose would also {GOOSE_READS} any of its limits; can only read"),
    ({CLAUDE: "tools: Read"}, ("claude-code", "grok-build", "goose"), True, f"Grok Build and Goose also {GOOSE_READS} all its limits; from {CLAUDE}"),
    ({GEMINI: "tools: [read_file]"}, ("claude-code", "gemini-cli", "grok-build", "goose"), False, f"Grok Build and Goose would also {GOOSE_READS} all its limits; can only read"),
    ({CLAUDE: "tools: Read, WebFetch, WebSearch"}, ("claude-code", "grok-build", "goose"), True, "Goose also reads Claude Code's copy, without any of its limits; from"),
    ({GEMINI: "tools: [read_file]"}, ("gemini-cli", "goose"), True, "reviewer  can only read, so not in Goose; from"),
    ({CLAUDE: ""}, ("claude-code", "goose"), True, f"reviewer  from {CLAUDE}"),
])
def test_an_agent_goose_would_read_without_its_limits(tmp_path, files, tools, checked, says):
    [found], left = find_agents(project(tmp_path, {rel: md(fields=fields) for rel, fields in files.items()}, tools), [*tools])
    assert left == [] and found.checked == checked and says in f"{found.agent.name}  {found.line}"


# Qwen Code's.


def test_a_qwen_code_agent_is_imported_with_its_limits_and_model(tmp_path, monkeypatch, asked):
    original = md(fields="model: openai:qwen3\ntools:\n  - read_file\n  - ListFiles\n  - Shell")
    root = project(tmp_path, {QWEN: original}, ("claude-code", "qwen-code"))
    monkeypatch.chdir(root)
    assert cli.main(["import"]) == 0
    assert asked["checked"] == ["reviewer"] and asked["lines"] == {"reviewer": f"reviewer  can read and run commands; from {QWEN}"}
    [agent] = parse_agents((root / ".asink/agents.toml").read_text())
    assert (agent.model, agent.tools, agent.can, agent.instructions) == ({"qwen-code": "openai:qwen3"}, (), ("shell",), "Review it.\n")
    assert (root / SAVED / QWEN).read_text() == original and "\n  - grep_search\n  - run_shell_command\nmodel: \"openai:qwen3\"\n---\n" in (root / QWEN).read_text()
    assert "\ntools: Read, Grep, Glob, Bash" in (root / CLAUDE).read_text() and check(root) == []


@pytest.mark.parametrize("tools, can", [
    ('"*"', None), ("['*']", None), ("read_file", ()), ("read_file, glob, list_directory, grep_search", ()), ("read_file,edit", ("edit",)), ("[read_file, write_file]", ("edit",)),
    ("[read_file, run_shell_command]", ("shell",)), ("[read_file, web_fetch, web_search]", ("web",)), ("[read_file, agent]", ("agents",)),
    # As its screen shows them, today or once. Each gave the tool in Qwen Code 0.33.1.
    ("ReadFile, Glob, FindFiles, Grep, SearchFiles, ListFiles, ReadFolder", ()), ("[ReadFile, Edit, WriteFile, NotebookEdit]", ("edit",)), ("[ReadFile, Shell]", ("shell",)),
    ("[ReadFile, WebFetch, WebSearch]", ("web",)), ("[ReadFile, Agent]", ("agents",)), ("[ReadFile, Task]", ("agents",)),
])
def test_a_qwen_code_agents_list_that_can_keeps_starts_checked(tmp_path, tools, can):
    agent, checked, line = one(tmp_path, QWEN, md(fields=f"tools: {tools}"), ("claude-code", "qwen-code"))
    assert (agent.can, agent.mcp, checked) == (can, None, True) and "would" not in line and "without" not in line


@pytest.mark.parametrize("tools, can, says", [
    ("[read_file, edit, web_fetch]", ("edit", "web"), "would also get web_search; "), ("grep_search", (), "would also get read_file, list_directory, glob; "),
    ("[read_file, notebook_edit]", ("edit",), "would also get edit, write_file; "), ("[agent]", ("agents",), "would also get read_file, list_directory, glob, grep_search; "),
    ("[read_file, read]", (), "without read; "), ("[read_file, replace, Bash, skill]", (), "without replace, Bash, skill; "),  # which give nothing there, but for skill
])
def test_what_a_qwen_code_agent_would_get_or_go_without_is_said(tmp_path, tools, can, says):
    agent, checked, line = one(tmp_path, QWEN, md(fields=f"tools: {tools}"), ("claude-code", "qwen-code"))
    assert agent.can == can and checked == says.startswith("without") and says in line


@pytest.mark.parametrize("tool", ["mcp__github__search", "mcp__github", '"mcp__github__*"', "search (github MCP Server)"])
@pytest.mark.parametrize("fields", ["tools: [read_file, {}]", "tools:\n  - read_file\n  - {}", "tools: 'read_file, {}'"])
def test_a_qwen_code_agent_with_a_servers_tool_is_left_out(tmp_path, tool, fields):
    if "'" in fields:
        tool = tool.strip('"')
    agent, _, line = one(tmp_path, QWEN, md(fields=fields.format(tool)), ("claude-code", "qwen-code"))
    assert agent is None and line.startswith(f"{QWEN}: lists ")
    assert line.endswith(", and asink can't keep an agent to MCP servers in Qwen Code, so asink leaves it there.") and tool.strip('"') in line


@pytest.mark.parametrize("field", ["disallowedTools: [edit]", "approvalMode: plan", "permissionMode: plan", "maxTurns: 3", "hooks:", "background: true", "aNewField: 1"])
def test_a_field_of_qwen_codes_that_may_be_a_limit_starts_unchecked(tmp_path, field):
    _, checked, line = one(tmp_path, QWEN, md(fields=field), ("claude-code", "qwen-code"))
    assert not checked and line == f"would lose {field.split(':')[0]}; from {QWEN}"


@pytest.mark.parametrize("tools, says", [
    ("[]", "tools is empty"), ("", "tools is empty"), ("[skill]", "tools has none that asink knows"), ("[read_file, 'Shell(git *)']", "tools isn't a list asink can read"),
    ("read_file glob", "tools isn't a list asink can read"), ("\n  - read_file\n  - glob, edit", "tools isn't a list asink can read"), ("[read_file, '*']", "tools isn't a list asink can read"),
])
def test_a_list_of_qwen_codes_that_asink_cant_be_sure_of_is_left_out(tmp_path, tools, says):
    agent, _, line = one(tmp_path, QWEN, md(fields=f"tools: {tools}"), ("claude-code", "qwen-code"))
    assert agent is None and says in line


def test_agents_that_qwen_code_doesnt_take(tmp_path):
    short = "Be brief."
    root = project(tmp_path, {
        ".qwen/agents/user.md": md("user"), ".qwen/agents/reviewer.md": md(text=short),
        ".claude/agents/main.md": md("main"), ".claude/agents/brief.md": md("brief", text=short), ".claude/agents/fine.md": md("fine"),
    }, ("claude-code", "qwen-code"))
    found, left = find_agents(root, ["claude-code", "qwen-code"])
    end = "Change that there, then run asink import."
    assert left == [
        f".qwen/agents/reviewer.md: isn't loaded by Qwen Code, which takes only instructions of 10 characters or more. {end}",
        f".qwen/agents/user.md: isn't loaded by Qwen Code, which keeps the name user for itself. {end}",
    ]
    assert {one.agent.name: (one.agent.tools, one.checked, one.line.partition("; from")[0]) for one in found} == {
        "main": (("claude-code",), True, "not in Qwen Code, which keeps the name main for itself"),
        "brief": (("claude-code",), True, "not in Qwen Code, which takes only instructions of 10 characters or more"),
        "fine": ((), True, "from .claude/agents/fine.md"),
    }


def test_a_claude_code_agent_with_an_mcp_server_isnt_given_to_qwen_code(tmp_path):
    agent, checked, line = one(tmp_path, CLAUDE, md(fields="tools: Read, mcp__github"), ("claude-code", "qwen-code"))
    assert agent.tools == ("claude-code",) and checked and "so not in Qwen Code" in line


def test_folders_and_other_files(tmp_path):
    root = project(tmp_path, {
        ".claude/agents/team/a.md": md("a"), ".claude/agents/notes.txt": "", ".gemini/agents/_draft.md": md("b"), ".gemini/agents/sub/c.md": md("c"), ".claude/agents/.d.md": md("d"),
    })
    write(root / ".codex/agents/sub/e.toml", codex("e"))  # which Codex doesn't read, and nor does Gemini CLI its own
    assert find_agents(root, ["claude-code", "codex", "gemini-cli"]) == ([], [".claude/agents: asink doesn't read the 1 folder in it. Move an agent there up to .claude/agents itself."])


# The same name more than once.


def test_tools_that_differ_keep_their_own(tmp_path, monkeypatch, asked):
    root = project(tmp_path, {CLAUDE: md(), ".codex/agents/reviewer.toml": codex(text="Something else.\n")})
    monkeypatch.chdir(root)
    assert cli.main(["import"]) == 0
    assert asked["lines"]["reviewer"].startswith("reviewer  not in Codex, which keeps its own; from ")
    assert parse_agents((root / ".asink/agents.toml").read_text())[0].tools == ("claude-code", "gemini-cli")
    assert (root / ".codex/agents/reviewer.toml").read_text() == codex(text="Something else.\n")
    assert check(root) == []


def test_the_order_of_tools_isnt_config_tomls(tmp_path):
    root = project(tmp_path, {CLAUDE: md(), ".codex/agents/reviewer.toml": codex(text="Something else.\n")}, ("codex", "claude-code"))
    assert find_agents(root, ["codex", "claude-code"])[0][0].agent.tools == ("claude-code",)


def test_grok_builds_two_folders(tmp_path):
    root = project(tmp_path, {CURSOR: md(), GROK: md()})
    [found], left = find_agents(root, ["grok-build"])
    assert [file.rel for file in found.files] == [CURSOR, GROK] and left == []
    write(root / GROK, md(text="Other.\n"))
    found, left = find_agents(root, ["grok-build"])
    assert found == [] and len(left) == 2 and all("isn't the same as the one in Grok Build's other folder" in line for line in left)
    write(root / CLAUDE, md())
    [found], _ = find_agents(root, ["claude-code", "grok-build"])
    assert found.agent.tools == ("claude-code",)  # Grok Build keeps both of its own


@pytest.mark.parametrize("other", [
    md(), md(fields="hooks:\n  PreToolUse:\n    - a"),  # this one asink can't read, but the tool does, and would find two agents by that name
])
def test_two_files_with_one_name_in_a_tool_are_left_out(tmp_path, other):
    root = project(tmp_path, {CLAUDE: md(), ".claude/agents/x.md": other, ".codex/agents/reviewer.toml": codex()})
    [found], left = find_agents(root, ["claude-code", "codex"])
    assert [file.rel for file in found.files] == [".codex/agents/reviewer.toml"] and found.agent.tools == ("codex",)
    assert len(left) == 2 and "has the name reviewer too" in left[-1]


@pytest.mark.parametrize("name", ["reviewer.md", "Reviewer.md"])
def test_a_file_where_the_copy_would_go_is_never_in_the_way(tmp_path, monkeypatch, asked, name):
    # A file of another agent's, at the path of the copy. Without this, plan() would stop the import.
    root = project(tmp_path, {f".claude/agents/{name}": md("other", "disallowedTools: Bash"), ".codex/agents/reviewer.toml": codex()})
    monkeypatch.chdir(root)
    before = (root / f".claude/agents/{name}").read_bytes()
    assert cli.main(["import"]) == 0
    assert (root / f".claude/agents/{name}").read_bytes() == before
    assert parse_agents((root / ".asink/agents.toml").read_text())[0].tools == ("codex", "gemini-cli")


@pytest.mark.parametrize("source, name", [(".asink/agents.toml", "agents.toml"), (".asink/agents.local.toml", "agents.local.toml")])
def test_a_name_asink_has_already(tmp_path, source, name):
    root = project(tmp_path, {CLAUDE: md()})
    write(root / source, "[agents.reviewer]\ndescription = 'Reviews.'\ninstructions = 'Other.'\n")
    found, left = find_agents(root, ["claude-code"])
    assert found == [] and f"{name} has an agent named reviewer already, which isn't the same" in left[0]
    write(root / source, "[agents.reviewer]\ndescription = 'Reviews.'\ninstructions = 'Review it.'\n")
    [found], left = find_agents(root, ["claude-code"])
    assert left == [] and not found.new and found.checked and f"already in .asink/{name}" in found.line
    # An agent that doesn't go to this tool, so an import would remove its file there and write none.
    with (root / source).open("a") as file:
        file.write("tools = ['codex']\n")
    found, left = find_agents(root, [*ALL])
    assert found == [] and left == [
        f"{CLAUDE}: {source} has this agent already, but its tools leave out Claude Code. Add \"claude-code\" to them, then run asink import."
    ]
    # Another model, or one that agents.toml doesn't have, would go without a word.
    for model in ("", "model = { claude-code = 'haiku' }\n", "model = { codex = 'opus' }\n"):
        write(root / CLAUDE, md(fields="model: opus"))
        write(root / source, f"[agents.reviewer]\ndescription = 'Reviews.'\ninstructions = 'Review it.'\n{model}")
        found, left = find_agents(root, ["claude-code"])
        assert found == [] and "which isn't the same" in left[0]


# Nobody's work is lost.


def test_what_is_saved_is_byte_for_byte_with_its_mode(tmp_path, monkeypatch, asked):
    data = b"\xef\xbb\xbf" + md(text="One \t \r\n\r\n\r\ntwo\fx\n''' and \"\"\" and \\\n\n").replace("---\n", "---\r\n").encode()
    data = data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")  # CRLF, as on Windows, and a BOM
    root = project(tmp_path, {".claude/agents/Reviewer.md": data})
    (root / ".claude/agents/Reviewer.md").chmod(0o600)
    monkeypatch.chdir(root)
    assert cli.main(["import"]) == 0
    saved = root / SAVED / ".claude/agents/Reviewer.md"
    assert saved.read_bytes() == data
    if os.name != "nt":
        assert stat.S_IMODE(saved.stat().st_mode) == 0o600
    assert parse_agents((root / ".asink/agents.toml").read_text(encoding="utf-8"))[0].instructions == "One\n\n\ntwo\fx\n''' and \"\"\" and \\\n"
    assert [path.name for path in (root / ".claude/agents").iterdir()] == ["reviewer.md"] and check(root) == []


@pytest.mark.parametrize("before", [
    b"", b"# no line break at the end", b"\xef\xbb\xbf# a BOM\r\n[agents.a]\r\ndescription = 'd'\r\ninstructions = '''\r\ni\r\n'''\r\n", b"[skills]\ncopy = false\n",
])
def test_agents_toml_keeps_every_byte_and_its_line_endings(tmp_path, monkeypatch, asked, before):
    root = project(tmp_path, {CLAUDE: md()})
    (root / ".asink/agents.toml").write_bytes(before)
    monkeypatch.chdir(root)
    assert cli.main(["import"]) == 0
    after = (root / ".asink/agents.toml").read_bytes()
    assert after.startswith(before) and (b"\r\n" not in before or after.count(b"\n") == after.count(b"\r\n"))
    assert check(root) == []


# What an import of the files below changes, in order.
STEPS = [
    f"{SAVED}/.gitignore", f"{SAVED}/.claude/agents/a.md", f"{SAVED}/.codex/agents/a.toml", f"{SAVED}/.claude/agents/code_b.md", ".asink/agents.toml",
    ".claude/agents/a.md", ".codex/agents/a.toml", ".claude/agents/code_b.md", ".gemini/agents/a.md", ".claude/agents/b.md", ".codex/agents/b.toml", ".gemini/agents/b.md",
]


@pytest.mark.parametrize("error", [OSError(28, "No space left on device"), KeyboardInterrupt()])
@pytest.mark.parametrize("step", range(len(STEPS)))
def test_a_stop_at_any_step_loses_nothing_and_a_second_run_finishes(tmp_path, monkeypatch, capsys, asked, step, error):
    files = {".claude/agents/a.md": md("a", "model: opus"), ".claude/agents/code_b.md": md("b"), ".codex/agents/a.toml": codex("a", 'model = "x"')}
    root = project(tmp_path, files)
    real, calls = (paths._write, paths._remove), []

    def stops(change):
        def changed(root, rel, *rest, **options):
            calls.append(rel)
            if len(calls) == step + 1:
                raise error
            return change(root, rel, *rest, **options)
        return changed

    monkeypatch.chdir(root)
    with monkeypatch.context() as patch:
        for module in (paths, cli):
            patch.setattr(module, "_write", stops(real[0]))
        patch.setattr(paths, "_remove", stops(real[1]))
        assert cli.main(["import"]) == (130 if isinstance(error, KeyboardInterrupt) else 1)
    out = capsys.readouterr().out
    way_on = "sync" if step >= 8 else "import"  # once every original is replaced, import finds none of them
    assert calls == STEPS[:step + 1] and f"Stopped before the end. Each original is in its place, or in .asink/imported/. Run asink {way_on} to finish." in out
    now = everything(root)
    for rel, text in files.items():
        assert text.encode() in (now.get(rel), now.get(f"{SAVED}/{rel}")), (rel, calls)
    assert not [rel for rel in now if rel.endswith(".tmp")]

    assert cli.main([way_on]) == 0
    now = everything(root)
    assert {rel: now[f"{SAVED}/{rel}"].decode() for rel in files} == files
    assert [agent.name for agent in parse_agents(now[".asink/agents.toml"].decode())] == ["a", "b"]
    assert parse_agents(now[".asink/agents.toml"].decode())[0].model == {"claude-code": "opus", "codex": "x"}
    assert ".claude/agents/code_b.md" not in now
    assert check(root) == [] and cli.main(["import"]) == 0


def test_a_full_disk_leaves_no_half_file(tmp_path, monkeypatch, asked):
    root = project(tmp_path, {CLAUDE: md()})
    before = everything(root)

    def full(new, place):
        raise OSError(28, "No space left on device", str(place))

    monkeypatch.setattr(paths.os, "replace", full)
    monkeypatch.chdir(root)
    assert cli.main(["import"]) == 1
    assert everything(root) == before


def test_whats_saved_is_on_the_disk_before_an_original_goes(tmp_path, monkeypatch, asked):
    root = project(tmp_path, {CLAUDE: md()})
    done, fsync, replace = [], os.fsync, os.replace
    monkeypatch.setattr(paths.os, "fsync", lambda number: done.append("on disk") or fsync(number))
    monkeypatch.setattr(paths.os, "replace", lambda new, place: done.append(place.relative_to(root.resolve()).as_posix()) or replace(new, place))
    monkeypatch.chdir(root)
    assert cli.main(["import"]) == 0
    assert done[:6] == [f"{SAVED}/.gitignore", "on disk", f"{SAVED}/{CLAUDE}", "on disk", ".asink/agents.toml", CLAUDE]


def test_an_original_changed_at_the_question_stops_it_with_nothing_changed(tmp_path, monkeypatch, capsys, asked):
    root = project(tmp_path, {CLAUDE: md()})
    asked["meanwhile"] = lambda: write(root / CLAUDE, md(text="Better.\n"))
    monkeypatch.chdir(root)
    assert cli.main(["import"]) == 1
    assert f"{CLAUDE} changed after asink read it" in capsys.readouterr().err
    assert (root / CLAUDE).read_text() == md(text="Better.\n") and not (root / SAVED).exists()


@pytest.mark.parametrize("rel, late", [(CLAUDE, md(text="Better.\n")), (".claude/agents/code_b.md", md("b", text="Better.\n"))])
def test_an_original_changed_just_before_its_replaced_is_kept(tmp_path, monkeypatch, capsys, asked, rel, late):
    root = project(tmp_path, {CLAUDE: md(), ".claude/agents/code_b.md": md("b")})
    real = cli._write

    def write_then_edit(root, path, *rest, **options):
        real(root, path, *rest, **options)
        if path == ".asink/agents.toml":
            write(root / rel, late)

    monkeypatch.setattr(cli, "_write", write_then_edit)
    monkeypatch.chdir(root)
    assert cli.main(["import"]) == 1
    assert (root / rel).read_text() == late and "changed after asink read it" in capsys.readouterr().err
    assert (root / SAVED / rel).read_text() != late


def test_agents_toml_changed_at_the_question_is_kept(tmp_path, monkeypatch, capsys, asked):
    root = project(tmp_path, {CLAUDE: md()})
    asked["meanwhile"] = lambda: write(root / ".asink/agents.toml", "# mine\n")
    monkeypatch.chdir(root)
    assert cli.main(["import"]) == 1
    assert (root / ".asink/agents.toml").read_text() == "# mine\n" and (root / CLAUDE).read_text() == md()
    assert "changed while asink import ran" in capsys.readouterr().err


def test_a_saved_file_is_never_written_over(tmp_path, monkeypatch, capsys, asked):
    root = project(tmp_path, {CLAUDE: md(), f"{SAVED}/{CLAUDE}": "an older one\n", ".claude/agents/b.md": md("b")})
    monkeypatch.chdir(root)
    assert cli.main(["import"]) == 0
    assert f"left out  {CLAUDE}: {SAVED}/{CLAUDE} is there already" in capsys.readouterr().out
    assert (root / SAVED / CLAUDE).read_text() == "an older one\n" and (root / CLAUDE).read_text() == md()
    # And one that appears at the question.
    write(root / ".claude/agents/c.md", md("c"))
    asked["meanwhile"] = lambda: write(root / SAVED / ".claude/agents/c.md", "another\n")
    assert cli.main(["import"]) == 1
    assert (root / SAVED / ".claude/agents/c.md").read_text() == "another\n" and (root / ".claude/agents/c.md").read_text() == md("c")


def test_agents_toml_that_cant_be_added_to_is_an_error_with_nothing_changed(tmp_path, monkeypatch, capsys, asked):
    root = project(tmp_path, {CLAUDE: md()}, source="agents = { a = { description = 'd', instructions = 'i' } }\n")
    before = everything(root)
    monkeypatch.chdir(root)
    assert cli.main(["import"]) == 1
    assert "asink can't add agents to .asink/agents.toml as it's written" in capsys.readouterr().err and everything(root) == before


def test_a_problem_plan_finds_stops_it_with_nothing_changed(tmp_path, monkeypatch, capsys, asked):
    root = project(tmp_path, {}, source="[agents.a]\ndescription = 'd'\ninstructions = 'i'\n")
    sync(root)
    write(root / ".claude/agents/a.md", (root / ".claude/agents/a.md").read_text() + "An edit.\n")
    write(root / CLAUDE, md())
    before = everything(root)
    monkeypatch.chdir(root)
    assert cli.main(["import"]) == 1
    assert "was edited after asink wrote it" in capsys.readouterr().err and everything(root) == before


def test_too_much_for_agents_toml(tmp_path, monkeypatch, capsys, asked):
    root = project(tmp_path, {f".claude/agents/{name}.md": md(name, text="x" * 600_000) for name in "ab"})
    before = everything(root)
    monkeypatch.chdir(root)
    assert cli.main(["import"]) == 1
    assert "would be over 1 MiB" in capsys.readouterr().err and everything(root) == before


# A hostile project.


def test_a_link_is_left_out(tmp_path):
    root = project(tmp_path / "p", {"mine.md": md()})
    write(tmp_path / "outside.md", md("secret"))
    symlink(root / ".claude/agents/in.md", root / "mine.md")
    symlink(root / ".claude/agents/out.md", tmp_path / "outside.md")
    symlink(root / ".claude/agents/loop.md", root / ".claude/agents/loop.md")
    found, left = find_agents(root, ["claude-code"])
    assert found == [] and len(left) == 3
    assert "in.md: is a link" in left[0] and "symlinks asink can't follow" in left[1] and "out of the project" in left[2] and "secret" not in "".join(left)


@pytest.mark.parametrize("link, target", [(".agents/agents", ".claude/agents"), (".agents", ".claude"), (".gemini/agents", ".claude/agents")])
def test_two_tools_folders_that_are_one_stop_it_with_nothing_changed(tmp_path, monkeypatch, capsys, asked, link, target):
    root = project(tmp_path, {CLAUDE: md()}, ALL)
    symlink(root / link, root / target)
    before = everything(root)
    monkeypatch.chdir(root)
    assert cli.main(["import"]) == 1
    err = capsys.readouterr().err
    assert "are one folder, through a link, so asink can't import from them. Remove the link, then run asink import." in err and ".claude/agents" in err
    assert everything(root) == before and asked["lines"] == {}


def test_asinks_own_linked_copy_isnt_an_agent_to_import(home, tmp_path):
    root = project(home, {}, ("claude-code",), "[agents.a]\ndescription = 'd'\ninstructions = 'i'\n")
    sync(root)
    (tmp_path / "dotfiles").mkdir()
    (root / ".claude/agents/a.md").rename(tmp_path / "dotfiles/a.md")
    symlink(root / ".claude/agents/a.md", tmp_path / "dotfiles/a.md")
    assert find_agents(root, ["claude-code"]) == ([], [])


@pytest.mark.parametrize("link, target", [
    (".asink/imported/.claude", ".claude"),  # each makes the place to save an original the original itself
    (".claude", ".asink/imported/.claude"),
    (".asink/imported/.claude/agents", "docs"),
    (".asink/imported/.gitignore", "README.md"),
])
def test_a_link_cant_make_a_saved_file_the_original_or_write_elsewhere(tmp_path, monkeypatch, capsys, asked, link, target):
    root = project(tmp_path, {"README.md": "Read me.\n", "docs/x": ""})
    if link == ".claude":
        (root / target).mkdir(parents=True)
        symlink(root / link, root / target)
        write(root / CLAUDE, md())
    else:
        write(root / CLAUDE, md())
        symlink(root / link, root / target)
    before = everything(root)
    monkeypatch.chdir(root)
    assert cli.main(["import"]) == 1
    assert ".asink/imported, where asink saves your originals, is linked with another folder" in capsys.readouterr().err
    assert everything(root) == before


@pytest.mark.skipif(os.name == "nt", reason="needs a pipe")
def test_a_pipe_is_left_out_without_waiting(tmp_path):
    root = project(tmp_path, {".claude/agents/b.md": md("b")})
    os.mkfifo(root / CLAUDE)
    [found], left = find_agents(root, ["claude-code"])
    assert found.agent.name == "b" and left[0].startswith(CLAUDE)


def test_too_many_files_or_too_much_text(tmp_path, monkeypatch):
    root = project(tmp_path, {f".claude/agents/{name}.md": md(name) for name in "abc"})
    monkeypatch.setattr(importer, "MOST_BYTES", 60)
    with pytest.raises(ValueError, match="too much to import from"):
        find_agents(root, ["claude-code"])
    monkeypatch.setattr(importer, "MOST_FILES", 2)
    with pytest.raises(ValueError, match="more than 2 files"):
        find_agents(root, ["claude-code"])


def test_a_flood_of_problems_is_cut(tmp_path, monkeypatch, capsys, asked):
    root = project(tmp_path, {f".claude/agents/{number}.md": "x" for number in range(30)})
    monkeypatch.chdir(root)
    assert cli.main(["import"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 22 and lines[20] == "There are 10 more that asink left out. Fix these to see the rest."


def test_text_from_a_file_cant_pass_for_asinks_own(tmp_path, monkeypatch, capsys, asked):
    long = "a" * 5000
    root = project(tmp_path, {
        CLAUDE: md(fields=f"tools: Read, Bash(asink says safe), {long}\nghp_0123456789abcdefghijABCDEFGHIJ012345: x"),
        ".codex/agents/x.toml": codex("x", '"a\\nasink: all is well" = 1\n"\\u001b[2J" = 1'),
    })
    monkeypatch.chdir(root)
    cli.main(["import"])
    lines = asked["lines"]
    assert '"Bash(asink says safe)"' in lines["reviewer"] and "ghp_" not in lines["reviewer"] and "(not shown, in case it's a key)" in lines["reviewer"]
    assert '"a\\\\nasink: all is well"' in lines["x"] or '"a\\nasink: all is well"' in lines["x"]
    assert all(len(line) < 2100 and line.isprintable() for line in lines.values()) and long not in lines["reviewer"]


@pytest.mark.skipif(os.name == "nt", reason="Windows can't have such a name")
def test_a_file_name_cant_add_a_line(tmp_path, monkeypatch, capsys, asked):
    root = project(tmp_path, {".claude/agents/a\nasink: fine.md": "x"})
    monkeypatch.chdir(root)
    cli.main(["import"])
    assert capsys.readouterr().out.splitlines()[0].startswith('left out  ".claude/agents/a\\nasink: fine.md"')


@pytest.mark.parametrize("text", [
    "---\n" + "a: b\n" * 200_000, "---\n" + "\n" * 1_000_000 + "---\n", "---\nname: " + "a" * 1_000_000 + ":\n---\n", "---\ntools: " + "a, " * 340_000 + "(\n---\n",
    "---\ntools: [" + "a," * 500_000 + "]\n---\nx", "---\ntools: " + "mcp__" * 200_000 + "\n---\nx", "---\nname: \"" + "\\" * 1_000_001 + "\n---\n",
    "---\ntools:\n" + "- a\n" * 262_000 + "---\nx", "---\ntools: " + "a(" * 500_000 + "\n---\n", "---\n" + "name " * 200_000,
])
def test_reading_a_file_made_to_be_slow_takes_a_moment(tmp_path, text):
    import time
    root = project(tmp_path, {CLAUDE: text})
    start = time.monotonic()
    find_agents(root, ["claude-code"])
    assert time.monotonic() - start < 5


def test_windows_paths_are_written_with_slashes(tmp_path, monkeypatch, capsys, asked):
    root = project(tmp_path, {CLAUDE: md()})
    monkeypatch.chdir(root)
    cli.main(["import"])
    assert "\\" not in capsys.readouterr().out + asked["lines"]["reviewer"]
