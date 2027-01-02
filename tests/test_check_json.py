"""asink check --json: what a script gets in place of the lines, and the codes that every later 1.x keeps."""

import ast
import json
import os
import re
from pathlib import Path

import pytest

from asink import cli
from asink.paths import Coded

REPO = Path(__file__).parent.parent
DOCS = (REPO / "docs/commands.md").read_text(encoding="utf-8").partition("## JSON for scripts")[2]
REVIEWER = "[agents.reviewer]\ndescription = 'Reviews code.'\ncan = ['read', 'shell']\nmodel = { claude-code = 'haiku' }\ninstructions = '''\nReview it.\n'''\n"
NOTES = "[agents.notes]\ndescription = 'Takes notes.'\ninstructions = 'Take notes.'\n"
SOURCE, LOCAL, CONFIG = ".asink/agents.toml", ".asink/agents.local.toml", ".asink/config.toml"


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text if isinstance(text, bytes) else text.encode())


@pytest.fixture
def home(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    return home


@pytest.fixture
def project(home, tmp_path, monkeypatch):
    """One with two agents, in sync."""
    project = tmp_path / "project"
    write(project / SOURCE, REVIEWER)
    write(project / LOCAL, NOTES)
    write(project / CONFIG, "tools = ['claude-code', 'gemini-cli']\n")
    (project / ".git").mkdir()
    monkeypatch.chdir(project)
    cli.sync(project)
    return project


def run(capsys, *options):
    """The JSON, once it's checked against the lines and the exit code that asink check gives without it."""
    capsys.readouterr()
    code = cli.main(["check", "--json", *options])
    out, err = capsys.readouterr()
    found = json.loads(out)
    assert not err and out.isascii() and [*found] == ["ok", "root", "problems", "agents"]
    assert cli.main(["check", *options]) == code == (0 if found["ok"] else 1) and found["ok"] is not bool(found["problems"])
    lines = capsys.readouterr().out.replace(f"\n {cli.OWN_AGENT}", f" {cli.OWN_AGENT}").splitlines()
    assert [*dict.fromkeys(line for line in lines if line.startswith("error"))] == [*dict.fromkeys(f"error  {problem['message']}" for problem in found["problems"])]
    return found


def problems(capsys, *options):
    return [(problem["code"], problem["file"], problem["agent"], problem["field"]) for problem in run(capsys, *options)["problems"]]


def test_a_project_in_sync_gives_its_agents_as_asink_read_them(project, capsys):
    plain = {"package": None, "readonly": False, "mcp": None, "tools": None}
    assert run(capsys) == {"ok": True, "root": project.as_posix(), "problems": [], "agents": [
        {"name": "reviewer", "description": "Reviews code.", "instructions": "Review it.\n", "local": False, "can": ["shell"], "model": {"claude-code": "haiku"}, **plain},
        {"name": "notes", "description": "Takes notes.", "instructions": "Take notes.\n", "local": True, "can": None, "model": {}, **plain},
    ]}


def test_it_works_from_a_folder_in_the_project_and_changes_nothing(project, capsys, monkeypatch):
    (project / "src").mkdir()
    (project / ".claude/agents/reviewer.md").unlink()
    monkeypatch.chdir(project / "src")
    found = run(capsys)
    assert found["root"] == project.as_posix() and not (project / ".claude/agents/reviewer.md").exists()
    assert [(problem["file"], problem["agent"]) for problem in found["problems"]] == [(".claude/agents/reviewer.md", "reviewer")]


@pytest.mark.parametrize("text, expected", [
    (REVIEWER.replace("reviewer", "Reviewer"), ("name-invalid", "Reviewer", None)),
    (REVIEWER.replace("reviewer", "'my reviewer'"), ("name-invalid", "my reviewer", None)),
    (REVIEWER.replace("description", "desciption"), ("field-unknown", "reviewer", "desciption")),
    (REVIEWER.replace("description", "other"), [("field-unknown", "reviewer", "other"), ("field-missing", "reviewer", "description")]),
    (REVIEWER.replace("'Reviews code.'", "1"), ("field-invalid", "reviewer", "description")),
    (REVIEWER.replace("code.'", "code\u200b.'"), ("hidden-character", "reviewer", "description")),
    (REVIEWER.replace("'shell'", "'shel'"), ("word-unknown", "reviewer", "can")),
    (REVIEWER.replace("can =", "readonly = true\ncan ="), ("fields-conflict", "reviewer", "readonly")),
    (REVIEWER.replace("can = ['read', 'shell']", "mcp = ['github']"), ("mcp-without-can", "reviewer", "mcp")),
    (REVIEWER.replace("can =", "mcp = ['" + "ghp_" + "a1B2c3D4e5F6g7H8i9J0']\ncan ="), ("secret-found", "reviewer", "mcp")),
    (REVIEWER.replace("can =", "tools = ['vim']\ncan ="), ("tool-unknown", "reviewer", "tools")),
    (REVIEWER.replace("claude-code", "vim"), ("tool-unknown", "reviewer", "model")),
    ("[agents]\nreviewer = 1\n", ("section-invalid", "reviewer", None)),
    ("[agent.reviewer]\n", ("section-unknown", None, None)),
    ("[mcp.github]\n", ("section-not-allowed", None, None)),
    ("[skills]\n", ("field-missing", None, "copy")),
    ("[packages.Mine]\npath = '../mine'\n", ("name-invalid", None, None)),
    ("[packages.mine]\n", ("field-missing", None, "path")),
    ("[agents.reviewer]\nfrom = 'mine'\n", ("package-unknown", "reviewer", "from")),
    ("[packages.mine]\npath = '../mine'\n", ("package-out-of-date", None, None)),
    ("[agents.reviewer\n", ("toml-invalid", None, None)),
    ("<<<<<<< HEAD\n" + REVIEWER, ("merge-conflict", None, None)),
    (b"# \xff\n", ("file-not-utf8", None, None)),
    (REVIEWER.replace("reviewer", "notes"), None),
])
def test_each_mistake_in_agents_toml_has_a_code_and_its_place(project, capsys, text, expected):
    write(project / SOURCE, text)
    if expected is None:  # the one in the local file is the one to rename
        assert problems(capsys) == [("agent-duplicate", LOCAL, "notes", None)]
        return
    assert problems(capsys) == [(code, SOURCE, agent, field) for code, agent, field in (expected if isinstance(expected, list) else [expected])]


def test_a_key_in_a_name_isnt_repeated(project, capsys):
    key = "ghp_" + "a1B2c3D4e5F6g7H8i9J0"
    write(project / SOURCE, REVIEWER.replace("reviewer", key).replace("model", key))
    assert [problem["code"] for problem in run(capsys)["problems"]] == ["name-invalid", "field-unknown"]
    cli.main(["check", "--json"])
    assert key not in capsys.readouterr().out


def test_too_many_problems_end_with_a_code_of_their_own(project, capsys):
    write(project / SOURCE, "".join(f"[agents.A{number}]\ndescription = 'x'\ninstructions = 'x'\n" for number in range(30)))
    found = problems(capsys)
    assert len(found) == 21 and found[-1] == ("more-problems", SOURCE, None, None)


def test_a_file_with_a_problem_hides_only_its_own_agents(project, capsys):
    write(project / LOCAL, "[agents.Notes]\n")
    write(project / CONFIG, "tools = ['vim']\n")
    found = run(capsys)
    assert [agent["name"] for agent in found["agents"]] == ["reviewer"]
    assert {(problem["code"], problem["file"]) for problem in found["problems"]} == {("name-invalid", LOCAL), ("field-missing", LOCAL), ("tool-unknown", CONFIG)}


def test_the_config_has_codes_too(project, capsys):
    for text, code, field in (("", "field-missing", "tools"), ("tool = []", "field-unknown", "tool"), ("tools = 1", "field-invalid", "tools")):
        write(project / CONFIG, text)
        assert problems(capsys) == [(code, CONFIG, None, field)]
    (project / CONFIG).unlink()
    assert problems(capsys) == [("file-missing", CONFIG, None, None)]


def test_copies_that_sync_would_change_are_named_with_their_agents(project, capsys):
    write(project / SOURCE, "")
    write(project / LOCAL, NOTES.replace("Take notes", "Take them"))
    assert sorted(problems(capsys)) == [
        ("out-of-date", ".claude/agents/notes.local.md", "notes", None), ("out-of-date", ".gemini/agents/notes.local.md", "notes", None),
        ("should-be-removed", ".claude/agents/reviewer.md", None, None), ("should-be-removed", ".gemini/agents/reviewer.md", None, None),
    ]


def test_a_problem_with_several_files_has_an_entry_for_each(project, capsys):
    for rel in (".claude/agents/reviewer.md", ".gemini/agents/reviewer.md"):
        write(project / rel, (project / rel).read_text().replace("Review it.", "Review all of it."))
    found = run(capsys)["problems"]
    assert sorted((problem["code"], problem["file"], problem["agent"]) for problem in found) == [
        ("edited-by-hand", ".claude/agents/reviewer.md", "reviewer"), ("edited-by-hand", ".gemini/agents/reviewer.md", "reviewer")]
    assert found[0]["message"] == found[1]["message"]


def test_what_stops_a_copy_has_a_code(project, capsys):
    write(project / CONFIG, "tools = ['claude-code', 'opencode']\n")
    assert problems(capsys) == [("limit-unenforced", SOURCE, "reviewer", "can")]
    write(project / CONFIG, "tools = ['claude-code']\n")
    write(project / ".claude/agents/reviewer.md", "mine")
    assert problems(capsys) == [("not-asinks", ".claude/agents/reviewer.md", "reviewer", None)]
    write(project / "asink.cmd", "")
    assert problems(capsys)[0] == ("stand-in-program", "asink.cmd", None, None)


@pytest.mark.skipif(os.name == "nt", reason="links need a right that few have on Windows")
def test_a_link_out_of_the_project_is_named_and_not_followed(project, capsys, tmp_path):
    write(tmp_path / "theirs.toml", REVIEWER)
    (project / SOURCE).unlink()
    (project / SOURCE).symlink_to(tmp_path / "theirs.toml")
    found = run(capsys)
    assert [(problem["code"], problem["file"]) for problem in found["problems"]] == [("path-unsafe", SOURCE)]
    assert [agent["name"] for agent in found["agents"]] == ["notes"]


@pytest.mark.skipif(os.name == "nt" or not hasattr(os, "geteuid") or os.geteuid() == 0, reason="needs a file this account can't read")
def test_a_file_the_system_wont_open_is_named_from_the_project(project, capsys):
    (project / SOURCE).chmod(0)
    assert problems(capsys) == [("file-unreadable", SOURCE, None, None)]


def test_a_system_error_has_its_file_from_the_project(project):
    def file_of(path):
        line = cli.error_line(cli._message(PermissionError(13, "Permission denied", str(path))), "other")
        return [(problem["code"], problem["file"]) for problem in json.loads(cli.as_json(project, [line], False))["problems"]]

    assert file_of(project / SOURCE) == [("file-unreadable", SOURCE)]
    assert file_of(Path.home() / ".claude.json") == [("file-unreadable", "~/.claude.json")]


def test_skills_have_codes(project, capsys):
    write(project / SOURCE, "[skills]\ncopy = true\n" + REVIEWER)
    write(project / ".agents/skills/tidy/SKILL.md", "---\nname: tidy\n---\nTidy up.\n")
    write(project / ".agents/skills/My Skill/SKILL.md", "")
    assert problems(capsys) == [("skill-invalid", ".agents/skills/My Skill", None, None), ("skill-invalid", ".agents/skills/tidy/SKILL.md", None, None)]


def test_without_asink_set_up_it_still_prints_json(home, tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    found = run(capsys)
    assert [problem["code"] for problem in found["problems"]] == ["not-set-up"] and not found["ok"] and found["agents"] == []


def test_an_error_before_the_report_is_json_too(project, monkeypatch, capsys):
    monkeypatch.delattr(os.path, "ALLOW_MISSING")
    assert cli.main(["check", "--json"]) == 1
    found = json.loads(capsys.readouterr().out)
    assert found["root"] is None and found["agents"] == [] and [problem["code"] for problem in found["problems"]] == ["python-unsuitable"]


def test_a_bug_prints_no_json(project, monkeypatch, capsys):
    monkeypatch.setattr(cli, "report", lambda root: 1 / 0)
    assert cli.main(["check", "--json"]) == cli.BUG
    out, err = capsys.readouterr()
    assert not out and "this is a bug in asink" in err


def test_your_home_folder_has_codes_for_what_only_it_has(home, tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    write(home / SOURCE, NOTES + "[mcp.search]\nurl = 'https://example.com/mcp'\n[permissions.push]\ndeny = ['npm publish']\n")
    write(home / CONFIG, "tools = ['codex']\n")
    found = run(capsys, "--global")
    assert found["root"] == "~" and [agent["name"] for agent in found["agents"]] == ["notes"]
    there = {(problem["code"], problem["file"]) for problem in found["problems"]}
    assert {("out-of-date", ".codex/agents/notes.toml"), ("missing", ".codex/config.toml"), ("missing", ".codex/rules/asink.rules")} <= there
    write(home / SOURCE, "[mcp.search]\nurl = 1\n[permissions.push]\ndeny = 1\n[hooks.guard]\nevent = 1\n")
    there = {(problem["code"], problem["file"]) for problem in run(capsys, "--global")["problems"]}
    assert {("mcp-server-invalid", SOURCE), ("permission-invalid", SOURCE), ("hook-invalid", SOURCE)} <= there
    write(home / SOURCE, "[mcp.search]\nurl = 'https://example.com/mcp'\n")
    write(home / ".codex/config.toml", "nope")
    assert ("settings-invalid", ".codex/config.toml") in {(problem["code"], problem["file"]) for problem in run(capsys, "--global")["problems"]}


def test_only_check_takes_it(project, capsys):
    with pytest.raises(SystemExit) as stopped:
        cli.main(["sync", "--json"])
    assert stopped.value.code == 2


def test_the_words_stay_words_wherever_text_goes():
    problem = Coded("it's wrong", "other", "a.toml", field="can")
    assert problem == "it's wrong" and type(f"{problem}") is str and json.dumps(problem) == '"it\'s wrong"'
    filled = problem.within("b.toml", "reviewer", "mcp")
    assert (filled.places, filled.field) == ((("a.toml", "reviewer"),), "can")  # only where it had none
    assert cli.escaped(problem.reworded("a\nb")).code == "other"


def test_the_docs_have_every_code_and_no_other():
    used = set()
    for path in (REPO / "src/asink").glob("*.py"):
        for call in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(call, ast.Call) and getattr(call.func, "id", "") in ("Coded", "error_line") and len(call.args) > 1:
                ways = [call.args[1]]
                while ways:  # a code, or one code or another
                    way = ways.pop()
                    ways += [way.body, way.orelse] if isinstance(way, ast.IfExp) else []
                    used |= {way.value} if isinstance(way, ast.Constant) else set()
    assert used == set(re.findall(r"^\| `([a-z0-9-]+)` \|", DOCS, re.M))


def test_the_example_in_the_docs_is_what_it_prints(home, monkeypatch, capsys):
    project = home / "code/shop"
    write(project / SOURCE, "[agents.Reviewer]\ndescription = 'Reviews code.'\ninstructions = 'Review it.'\n")
    write(project / LOCAL, "[agents.notes]\ndescription = 'Takes notes.'\ncan = ['read', 'edit']\nmodel = { claude-code = 'haiku' }\ninstructions = 'You take notes.'\n")
    write(project / CONFIG, "tools = ['claude-code']\n")
    (project / ".git").mkdir()
    monkeypatch.chdir(project)
    assert json.loads(DOCS.partition("$ asink check --json\n")[2].partition("```")[0]) == run(capsys)
