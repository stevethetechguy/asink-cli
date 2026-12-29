"""Hermes can start subagents, but reads no files that define them. This gives it the ones that asink writes, in a project's .hermes/agents/ and in ~/.hermes/agents/.

It adds a way to delegate, "asink", with one more field in delegate_task: `agent`. Which agents there are goes in each new session's prompt, and not in that
field, since Hermes builds its tools once for all sessions, so one project's agents would show up in another.
"""

import logging
from pathlib import Path

from agent.delegation_provider import DelegationProvider, DelegationRouteError
from agent.skill_utils import find_project_root, is_project_root_trusted
from hermes_yaml import safe_load

FOLDER = ".hermes/agents"
FIELDS = {"name", "description", "model"}  # all that asink writes. Another one, such as tools, may ask for a limit, which nothing here would keep
OF_A_ROUTE = {"provider", "base_url", "api_key", "api_mode", "request_overrides"}  # what goes with the model in your delegation settings, and not with an agent's own
logger = logging.getLogger(__name__)


def read_agent(path):
    """What a file says, or None if it isn't an agent that can run just as it's written."""
    try:
        if not path.is_file():  # a pipe would never end
            return None
        start, head, text = path.read_text(encoding="utf-8").split("---\n", 2)
        fields = safe_load(head)
        if start or not text.strip() or not {"name", "description"} <= fields.keys() <= FIELDS or not all(isinstance(value, str) and value.strip() for value in fields.values()):
            raise ValueError("it needs a name, a description and instructions, and can have a model, but no other field")
    except Exception as error:  # whatever is wrong with one, the others still work
        logger.warning("asink: left out %s: %s", path, error)
        return None
    return {**fields, "instructions": text.strip()}


def agents_for(cwd):
    """The agents for a session in this folder, by name, and whether its project has some that you haven't trusted. A project's win over yours. Hermes uses the
    skills in a project only once you've run `hermes skills trust` there, and the same goes for its agents."""
    folders, waiting = [Path.home() / FOLDER], False
    if cwd and (root := find_project_root(cwd)):  # with no folder, Hermes would look in one of its own
        cwd = Path(cwd).resolve()
        nearest = next((folder / FOLDER for folder in (cwd, *cwd.parents) if folder.is_relative_to(root) and (folder / FOLDER).is_dir()), None)
        if nearest and is_project_root_trusted(root):
            folders.append(nearest)
        else:
            waiting = nearest is not None and any(nearest.glob("*.md"))
    read = [read_agent(path) for folder in folders for path in sorted(folder.glob("*.md"))]
    return {agent["name"]: agent for agent in read if agent}, waiting


def prompt(session):
    """The list of agents, for a new session's prompt."""
    agents, waiting = agents_for(session["cwd"])
    lines = ["Some subagents here have instructions of their own. To give one a task, set `agent` to its name in that task of `delegate_task`:"] if agents else []
    lines += [f"- {name}: {' '.join(agent['description'].split())}" for name, agent in sorted(agents.items())]
    if waiting:
        lines.append("This project has agents that stay off until the user trusts it. If they ask for one, tell them to run `hermes skills trust` in the project, and to start a new session.")
    return "\n".join(lines) or "There are no agents with instructions of their own here, so leave out `agent` in `delegate_task`."


class Agents(DelegationProvider):
    name = "asink"
    display_name = "Your agents"
    summary = "Subagents can be the agents that asink writes, each with its own instructions and model."

    def __init__(self, session_cwd):
        self.session_cwd = session_cwd

    def task_parameters(self, config):
        return {"agent": {"type": "string", "description": "The name of a subagent that has instructions of its own, if your instructions list any. Leave it out for a general one."}}

    def route_task(self, task, config):
        route = {key: value for key, value in config.items() if key not in ("service_tier", "instructions", "toolsets")}  # your delegation settings, as Hermes itself reads them
        if not (name := (task.get("agent") or "").strip()):
            return route
        agents, waiting = agents_for(self.session_cwd())
        if not (agent := agents.get(name)):
            there = f"There are: {', '.join(sorted(agents))}." if agents else "There are none here."
            trust = " This project has agents that the user hasn't trusted yet. They can run `hermes skills trust` in it." if waiting else ""
            raise DelegationRouteError(f"There's no agent named {name!r}. {there}{trust}")
        if "model" in agent:
            from hermes_cli.models import parse_model_input  # what /model reads a name with, so openrouter:x/y works here too

            provider, model = parse_model_input(agent["model"], "")
            route = {key: value for key, value in route.items() if key not in OF_A_ROUTE} | {"model": model} | ({"provider": provider} if provider else {})
        return route | {"instructions": agent["instructions"], "label": name}


def register(ctx):
    ctx.register_delegation_provider(Agents(ctx.session_cwd))
    ctx.register_system_prompt_section("asink.agents", prompt)
