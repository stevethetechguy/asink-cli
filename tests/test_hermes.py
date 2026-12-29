"""asink's plugin for Hermes, in hermes-plugin/, which runs inside Hermes and not in asink. Here, small stand-ins take the place of the parts of Hermes that it
uses. What asink itself writes for Hermes is tested in test_oh_my_pi_goose.py, with the other tools that take no limits."""

import importlib.util
import json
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


def safe_load(text):
    """As much YAML as the tests' files have: a line for each field, with text, a list or a number."""
    fields = {}
    for line in text.splitlines():
        if line and not line.startswith("#"):
            key, colon, value = line.partition(":")
            if not colon:
                raise ValueError("not YAML")
            fields[key] = json.loads(value) if re.match(r' *["\[\d]', value) else value.strip() or None
    return fields or None


@pytest.fixture
def hermes(home, tmp_path, monkeypatch):  # noqa: F811
    """The plugin, as Hermes would load it, and what to change about the Hermes around it: the session's folder and the projects that are trusted."""
    around = types.SimpleNamespace(cwd=tmp_path, trusted=set())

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
        "hermes_yaml": {"safe_load": safe_load}, "hermes_cli": {}, "hermes_cli.models": {"parse_model_input": parse_model_input},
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


def test_an_agents_model_takes_none_of_the_settings_of_yours(hermes, project):
    config = {"model": "m", "provider": "p", "base_url": "https://one.test", "api_key": "key", "api_mode": "x", "request_overrides": {"a": 1}, "reasoning_effort": "high"}
    write(project / ".hermes/agents/own.md", MINE.format(name="own").replace("---\nYou", "model: gpt-oss:20b\n---\nYou"))
    write(project / ".hermes/agents/none.md", MINE.format(name="none"))
    assert hermes.route(config, agent="own") == {"reasoning_effort": "high", "model": "gpt-oss:20b", "instructions": "You are own.", "label": "own"}
    assert hermes.route(config, agent="none") == {**config, "instructions": "You are none.", "label": "none"}


@pytest.mark.parametrize("text", [
    "", "Only text.\n", "---\nname: x\n", "---\nname: x\n---\nText.\n", "---\nname: x\ndescription: d\n---\n \n", "---\nnot yaml\n---\nText.\n", "---\n---\nText.\n",
    "---\nname: 5\ndescription: d\n---\nText.\n", "---\nname: x\ndescription:\n---\nText.\n", " ---\nname: x\ndescription: d\n---\nText.\n",
    *(f"---\nname: x\ndescription: d\n{limit}\n---\nText.\n" for limit in ('tools: ["read"]', "toolsets: file", "disallowedTools: Bash", "readonly: true", "max_turns: 5")),
])
def test_a_file_it_cant_run_as_written_is_left_out_with_the_reason_in_the_log(hermes, project, caplog, text):
    write(project / ".hermes/agents/x.md", text)
    write(project / ".hermes/agents/fine.md", MINE.format(name="fine"))
    assert "- fine: Does fine" in hermes.prompt() and "- x" not in hermes.prompt()
    assert f"left out {project / '.hermes/agents/x.md'}: " in caplog.text
    with pytest.raises(hermes.refused, match="There are: fine"):
        hermes.route(agent="x")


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
