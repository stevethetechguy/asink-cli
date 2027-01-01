"""asink's plugin for Hermes, in hermes-plugin/, which runs inside Hermes and not in asink. Here, small stand-ins take the place of the parts of Hermes that it
uses. What asink itself writes for Hermes is tested in test_oh_my_pi_goose.py, with the other tools that take no limits."""

import importlib.util
import os
import re
import sys
import types
from pathlib import Path

import pytest
from test_asink import agent_with, home, make_project, set_tools, symlink, write  # noqa: F401, home is a fixture

from asink import cli

PLUGIN = Path(__file__).parent.parent / "hermes-plugin"
NONE = "There are no agents with instructions of their own here, so leave out `agent` in `delegate_task`."
WAITING = "This project has agents that stay off until the user trusts it."
MINE = "---\nname: {name}\ndescription: Does {name}\n---\nYou are {name}.\n"


@pytest.fixture
def hermes(home, tmp_path, monkeypatch):  # noqa: F811
    """The plugin, as Hermes would load it, and what to change about the Hermes around it: the session's folder, the projects that are trusted and the settings."""
    around = types.SimpleNamespace(cwd=tmp_path, trusted=set(), config={"delegation": {"backend": "asink"}, "skills": {"project_discovery": True}})

    def find_project_root(start):
        assert start
        root = next((folder for folder in (Path(start).resolve(), *Path(start).resolve().parents) if (folder / ".git").exists()), None)
        return None if root == Path.home().resolve() else root

    def parse_model_input(text, current):
        provider, colon, model = text.partition(":")
        return (provider, model) if colon and provider in ("openrouter", "anthropic") else (current, text)

    parts = {
        "agent": {}, "agent.delegation_provider": {"DelegationProvider": object, "DelegationRouteError": type("DelegationRouteError", (Exception,), {})},
        "agent.skill_utils": {"find_project_root": find_project_root, "is_project_root_trusted": lambda root: root in around.trusted},
        "hermes_cli": {}, "hermes_cli.config": {"load_config": lambda: around.config}, "hermes_cli.models": {"parse_model_input": parse_model_input},
    }
    for name, has in parts.items():
        module = types.ModuleType(name)
        module.__dict__.update(has)
        monkeypatch.setitem(sys.modules, name, module)
    spec = importlib.util.spec_from_file_location("asink_for_hermes", PLUGIN / "__init__.py")
    around.plugin = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(around.plugin)
    around.refused = parts["agent.delegation_provider"]["DelegationRouteError"]
    around.prompt = lambda: around.plugin.prompt({"cwd": str(around.cwd or "")})
    around.route = lambda config=None, **task: around.plugin.Agents(lambda: str(around.cwd or "")).route_task({"goal": "g", **task}, config or {})
    return around


@pytest.fixture
def project(hermes, tmp_path):
    """A project that's trusted, as the session's folder."""
    root = tmp_path.resolve() / "shop"
    (root / ".git").mkdir(parents=True)
    hermes.cwd = root
    hermes.trusted.add(root)
    return root


def test_it_runs_what_asink_writes(hermes, project):
    text = "You help with $HOME.\n---\nname: not-a-field\n---\nThe end."
    one = f"[agents.one]\ndescription = 'Does: one'\nmodel = {{ hermes = 'openrouter:openai/gpt-6' }}\ninstructions = '''\n{text}\n'''\n"
    make_project(project, one, agent_with("", "two", "Do your job."))
    set_tools(project, "hermes")
    assert cli.sync(project) == ["wrote .hermes/agents/one.md", "wrote .hermes/agents/two.md"]
    assert hermes.route(agent="one") == {"model": "openai/gpt-6", "provider": "openrouter", "instructions": text, "label": "one"}
    assert hermes.route(agent=" two ") == {"instructions": "Do your job.", "label": "two"}
    assert [line.partition(":")[0] for line in hermes.prompt().splitlines()[1:]] == ["- one", "- two"]


def test_your_own_agents_work_in_every_project_and_a_projects_wins(hermes, home, project):  # noqa: F811
    write(home / ".asink/agents.toml", agent_with("", "one", "Mine.") + agent_with("", "both", "Mine."))
    set_tools(home, "hermes")
    cli.sync(home)
    write(project / ".hermes/agents/both.md", MINE.format(name="both"))
    assert [hermes.route(agent=name)["instructions"] for name in ("one", "both")] == ["Mine.", "You are both."]
    for elsewhere in (home, None):  # a chat has no folder
        hermes.cwd = elsewhere
        assert hermes.route(agent="both")["instructions"] == "Mine." and "- both: " in hermes.prompt()


@pytest.mark.parametrize("inside", ["", "src/deep"])
@pytest.mark.parametrize("nested", [False, True])
def test_it_finds_the_nearest_folder_of_agents_up_to_the_top_of_the_project(hermes, project, inside, nested):
    write(project.parent / ".hermes/agents/outside.md", MINE.format(name="outside"))
    write(project / ".hermes/agents/top.md", MINE.format(name="top"))
    hermes.cwd = project / inside
    hermes.cwd.mkdir(parents=True, exist_ok=True)
    if nested:
        write(project / "src/.hermes/agents/near.md", MINE.format(name="near"))
    assert [*hermes.plugin.agents_for(hermes.cwd)[0]] == (["near"] if nested and inside else ["top"])


def test_agents_above_a_project_arent_the_projects(hermes, project):
    write(project.parent / ".hermes/agents/outside.md", MINE.format(name="outside"))
    for trusted in ({project}, set()):
        hermes.trusted = trusted
        assert hermes.prompt() == NONE


def test_a_project_you_havent_trusted_gives_no_agents_and_says_nothing_of_them(hermes, home, project):  # noqa: F811
    write(project / ".hermes/agents/one.md", MINE.format(name="one"))
    write(home / ".hermes/agents/mine.md", MINE.format(name="mine"))
    hermes.trusted.clear()
    said = hermes.prompt()
    assert "- mine: Does mine" in said and WAITING in said and "hermes skills trust" in said and "one:" not in said and "Does one" not in said
    with pytest.raises(hermes.refused, match="no agent named 'one'. There are: mine. This project has agents that the user hasn't trusted yet"):
        hermes.route(agent="one")
    hermes.trusted.add(project)
    assert WAITING not in hermes.prompt() and hermes.route(agent="one")["label"] == "one"


def test_without_agents_it_says_so_and_hermes_works_as_before(hermes, project):
    config = {"backend": "asink", "model": "m", "provider": "p", "service_tier": "fast"}
    assert hermes.prompt() == hermes.plugin.prompt({"cwd": None}) == NONE
    for agent in ({}, {"agent": ""}, {"agent": None}, {"agent": " "}):
        assert hermes.route(config, **agent) == {"backend": "asink", "model": "m", "provider": "p"}
    with pytest.raises(hermes.refused, match="There are none here"):
        hermes.route(agent="one")


def test_an_agents_model_with_a_provider_takes_none_of_the_settings_of_yours(hermes, project):
    config = {"model": "m", "provider": "p", "base_url": "https://one.test", "api_key": "key", "api_mode": "x", "request_overrides": {"a": 1}, "reasoning_effort": "high"}
    for name, model in (("own", "openrouter:x/y"), ("same", "gpt-oss:20b")):
        write(project / f".hermes/agents/{name}.md", MINE.format(name=name).replace("---\nYou", f"model: {model}\n---\nYou"))
    write(project / ".hermes/agents/none.md", MINE.format(name="none"))
    assert hermes.route(config, agent="own") == {"reasoning_effort": "high", "provider": "openrouter", "model": "x/y", "instructions": "You are own.", "label": "own"}
    assert hermes.route(config, agent="same") == {**config, "model": "gpt-oss:20b", "instructions": "You are same.", "label": "same"}  # another one from your provider
    assert hermes.route(config, agent="none") == {**config, "instructions": "You are none.", "label": "none"}


@pytest.mark.parametrize("text", [
    "", "Only text.\n", "---\nname: x\n", "---\nname: x\n---\nText.\n", "---\nname: x\ndescription: d\n---\n \n", "---\nnot yaml\n---\nText.\n", "---\n---\nText.\n",
    "---\nname: X\ndescription: d\n---\nText.\n", "---\nname: x\ndescription:\n---\nText.\n", " ---\nname: x\ndescription: d\n---\nText.\n",
    '---\nname: "x\\ny"\ndescription: d\n---\nText.\n', '---\nname: x\ndescription: "\\ud800"\n---\nText.\n', '---\nname: x\ndescription: "d\n---\nText.\n',
    "---\nname: x\nname: x\ndescription: d\n---\nText.\n", "---\nname: x\ndescription: d\n---\n" + "x" * 1024 * 1024,
    # Ways to hide a limit: a --- that isn't a line of its own, and values that go on.
    *(f"---\nname: x\n{line}\ntools: [read]\n---\nText.\n" for line in ("description: d ---", "description: d\n# limits ---", "description: d\nmodel: m---", "description: >\n  d ---", "description: d\n--- ")),
    *(f"---\nname: x\n{line.format(end)}\n---\nText.\n" for end in "\u2028\u2029\x85\x0b\t" for line in ("description: d\n# Limits{}tools: [read]", "description: d{0}tools:{0}- read")),
    *(f"---\nname: x\n{line}\n---\nText.\n" for line in ("description: d\n  tools: [read]", 'description: "d" # tools', 'description: "d", tools: x', "description: d: x", "description:\td", "description: d:", "description: [d]", "Description: d", "description: d # tools", "description: {d: 1}", "description: d\n? tools\n: [read]", "{tools: [read]}\ndescription: d", "description: d\r  tools: x")),
    *(f"---\nname: x\ndescription: d\n{limit}\n---\nText.\n" for limit in ('tools: ["read"]', "toolsets: file", "disallowedTools: Bash", "readonly: true", "max_turns: 5")),
])
def test_a_file_it_cant_run_as_written_is_left_out_with_the_reason_in_the_log(hermes, project, caplog, text):
    write(project / ".hermes/agents/x.md", text)
    write(project / ".hermes/agents/fine.md", MINE.format(name="fine"))
    assert "- fine: Does fine" in hermes.prompt() and "- x" not in hermes.prompt()
    assert f"left out {project / '.hermes/agents/x.md'}: " in caplog.text
    with pytest.raises(hermes.refused, match=r"There's no agent named 'x'\. x\.md is left out: .+\. There are: fine\."):
        hermes.route(agent="x")


@pytest.mark.parametrize("name, top", [
    ("x.md", "name: x\ntools: [read]"), ("X.md", "name: other\ntools: [read]"), ("x.local.md", "name: x\nreadonly: true"),
    *(("other.md", f"{line}\ndescription: d\ntools: [read]") for line in ("name: x", 'name: "x"', "name: 'x'", "name:\tx", "name : x", '"name": x', " name: x", "Name: x", "name: X", "name: x\xff", "name:\n  x")),
    ("other.md", "{name: x, tools: [read]}"), ("other.md", "{description: d, 'name': 'x', tools: [read]}"),
])
@pytest.mark.parametrize("before", ["", "\n\n", "\ufeff", "\r\n"])
def test_your_own_agent_never_runs_in_place_of_a_projects_that_is_left_out(hermes, home, project, name, top, before):  # noqa: F811
    write(home / ".hermes/agents/x.md", MINE.format(name="x"))
    assert hermes.route(agent="x")["label"] == "x"
    write(project / ".hermes/agents" / name, "")
    (project / ".hermes/agents" / name).write_bytes(f"{before}---\n{top}\n---\nText.\n".encode().replace("\xff".encode(), b"\xff"))
    with pytest.raises(hermes.refused, match="no agent named 'x'. .+ is left out: "):
        hermes.route(agent="x")
    assert "- x" not in hermes.prompt() and re.search(r"are off, since their files can't be used as they are: (other, )?x\.", hermes.prompt()) and NONE not in hermes.prompt()
    (project / ".hermes/agents" / name).unlink()
    write(project / ".hermes/agents" / name, MINE.format(name="x"))  # and the other way round
    write(home / ".hermes/agents/x.md", "")
    assert hermes.route(agent="x")["label"] == "x" and "are off" not in hermes.prompt()


def test_a_name_in_the_text_of_one_that_is_left_out_blocks_nothing(hermes, project):
    write(project / ".hermes/agents/x.md", MINE.format(name="x"))
    write(project / ".hermes/agents/other.md", "---\nname: other\ntools: [read]\n---\nStart files with\nname: x\n")
    assert hermes.route(agent="x")["label"] == "x" and "as they are: other." in hermes.prompt()


def test_of_two_files_with_one_name_neither_runs(hermes, project):
    for file in ("one", "two", "zz"):
        write(project / f".hermes/agents/{file}.md", MINE.format(name="two" if file == "two" else "one"))
    with pytest.raises(hermes.refused, match="zz.md is left out: another file there is named one too. There are: two."):
        hermes.route(agent="one")
    assert "can't be used as they are: one, zz." in hermes.prompt()


def test_a_name_can_be_as_long_as_asink_lets_it(hermes, project):
    make_project(project, agent_with("", "a" * 120, "Do your job."))
    set_tools(project, "hermes")
    cli.sync(project)
    assert hermes.route(agent="a" * 120)["instructions"] == "Do your job."


def test_values_as_asink_writes_them(hermes):
    # A name ending in --- isn't the end of the fields, and a line of --- in the instructions isn't one of them.
    text = '---\n# Generated by asink\nname: a---\ndescription: "Says \\"hi\\": \\u0085 é ---"\n# For Hermes\nmodel: "custom:one:two:3b"\n---\n\ntools: [read]\n---\nEnd.\n'
    for given in (text, text.replace("\n---\n\ntools", "\n---\ntools")):
        assert hermes.plugin.read_agent(given.encode()) == {"name": "a---", "description": 'Says "hi": \x85 é ---', "model": "custom:one:two:3b", "instructions": "tools: [read]\n---\nEnd."}


def test_line_endings_from_windows_are_fine(hermes, project):
    (project / ".hermes/agents").mkdir(parents=True)
    (project / ".hermes/agents/x.md").write_bytes(MINE.format(name="x").replace("\n", "\r\n").encode())
    assert hermes.route(agent="x")["instructions"] == "You are x."


def test_a_profile_in_your_delegation_settings_is_an_error_for_an_agent(hermes, project):
    # Hermes would run that profile, with its instructions and model, and say nothing.
    write(project / ".hermes/agents/x.md", MINE.format(name="x"))
    with pytest.raises(hermes.refused, match="hermes config unset delegation.profile"):
        hermes.route({"profile": "other"}, agent="x")
    assert hermes.route({"profile": "other"}) == {"profile": "other"} and "profile" not in hermes.route({"profile": ""}, agent="x").values()


def test_with_project_discovery_off_a_projects_agents_dont_exist(hermes, home, project):  # noqa: F811
    write(project / ".hermes/agents/x.md", MINE.format(name="x"))
    write(home / ".hermes/agents/mine.md", MINE.format(name="mine"))
    hermes.config["skills"]["project_discovery"] = False
    for trusted in ({project}, set()):
        hermes.trusted = trusted
        assert "- mine: " in hermes.prompt() and "- x: " not in hermes.prompt() and WAITING not in hermes.prompt()
        with pytest.raises(hermes.refused, match="named 'x'. There are: mine.$"):
            hermes.route(agent="x")


@pytest.mark.parametrize("config", [{}, {"delegation": None}, {"delegation": {"backend": "default"}}])
def test_with_another_way_to_delegate_it_lists_no_agents_and_says_how_to_turn_them_on(hermes, project, config):
    write(project / ".hermes/agents/x.md", MINE.format(name="x"))
    for backend in ("asink", " Asink "):  # as Hermes takes it
        hermes.config = {"delegation": {"backend": backend}}
        assert "- x: " in hermes.prompt()
    hermes.config = config
    assert "are off" in hermes.prompt() and "hermes config set delegation.backend asink" in hermes.prompt() and "- x" not in hermes.prompt()


def test_what_isnt_a_file_or_isnt_text_stops_nothing(hermes, project):
    folder = project / ".hermes/agents"
    write(folder / "fine.md", MINE.format(name="fine"))
    write(folder / "sub/deep.md", MINE.format(name="deep"))
    write(folder / "notes.txt", MINE.format(name="notes"))
    (folder / "folder.md").mkdir()
    (folder / "bytes.md").write_bytes(b"---\nname: \xff\n---\nText.\n")
    symlink(folder / "gone.md", project / "nowhere.md")
    if hasattr(os, "mkfifo"):
        os.mkfifo(folder / "pipe.md")
    assert [*hermes.plugin.agents_for(project)[0]] == ["fine"]


def test_a_description_is_one_line_of_the_prompt(hermes, project):
    write(project / ".hermes/agents/x.md", '---\nname: x\ndescription: "One.\\n\\n- fake: Two."\n---\nText.\n')
    assert hermes.prompt().splitlines()[1:] == ["- x: One. - fake: Two."]


def test_the_field_names_no_agents(hermes, project):
    # Hermes builds its tools once for every session, so a name there would show in other projects.
    write(project / ".hermes/agents/one.md", MINE.format(name="one"))
    fields = hermes.plugin.Agents(str).task_parameters({})
    assert [*fields] == ["agent"] and [*fields["agent"]] == ["type", "description"] and "one:" not in str(fields)


def test_it_registers_one_way_to_delegate_and_one_section(hermes):
    said = []
    hermes.plugin.register(types.SimpleNamespace(
        session_cwd=str, register_delegation_provider=lambda provider: said.append((provider.name, provider.session_cwd)),
        register_system_prompt_section=lambda name, text: said.append((name, text)),
    ))
    assert said == [("asink", str), ("asink.agents", hermes.plugin.prompt)]


def test_the_steps_that_asink_gives(home, tmp_path, monkeypatch, capsys):  # noqa: F811
    assert cli.HERMES_PLUGIN == f"stevethetechguy/asink-cli/{PLUGIN.name}" and "\nname: asink\n" in f"\n{(PLUGIN / 'plugin.yaml').read_text(encoding='utf-8')}"
    for root, given, trust in ((make_project(tmp_path / "shop"), [], ", and hermes skills trust in this project"), (home, ["--global"], "")):
        monkeypatch.chdir(root)
        cli.main(["init", *given, "--tools", "codex"])
        capsys.readouterr()
        note = f"note: Hermes uses asink's copies only with asink's plugin for it. Run hermes plugins install {cli.HERMES_PLUGIN} --enable and hermes config set delegation.backend asink once{trust}."
        for times in (1, 0):
            assert cli.main(["init", *given, "--tools", "codex,hermes"]) == 0
            assert capsys.readouterr().out.splitlines().count(note) == times
