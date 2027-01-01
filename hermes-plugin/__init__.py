"""Hermes can start subagents, but reads no files that define them. This gives it the ones that asink writes, in a project's .hermes/agents/ and in ~/.hermes/agents/.

It adds a way to delegate, "asink", with one more field in delegate_task: `agent`. Which agents there are goes in each new session's prompt, and not in that
field, since Hermes builds its tools once for all sessions, so one project's agents would show up in another.
"""

import json
import logging
import re
from pathlib import Path

from agent.delegation_provider import DelegationProvider, DelegationRouteError
from agent.skill_utils import find_project_root, is_project_root_trusted
from hermes_cli.config import load_config
from hermes_cli.models import parse_model_input

FOLDER = ".hermes/agents"
# The only lines that asink writes at the top of a file, but for comments. Another one, such as tools, may ask for a limit, which nothing here would keep. So this
# reads no YAML, and a file with a line of any other form is left out.
FIELDS = ("name", "description", "model")
UNSEEN = re.compile("[\x00-\x09\x0b-\x1f\x7f-\x9f\u2028\u2029]")  # some end a line in YAML, so another field could follow. asink writes each as an escape
NAME = re.compile(r"[a-z0-9][a-z0-9-]*")
MOST = 1024 * 1024  # bytes in a file. asink reads no more than that itself
OF_A_ROUTE = {"provider", "base_url", "api_key", "api_mode", "request_overrides"}  # what goes with a provider in your delegation settings, and not with another one
logger = logging.getLogger(__name__)


def read_agent(data):
    """The agent that a file's bytes define. An error says why it isn't one that can run just as it's written."""
    if len(data) > MOST:
        raise ValueError("it's over 1 MiB")
    parts = re.split(r"(?m)^---\n", re.sub(r"\r\n?", "\n", data.decode()), maxsplit=2)  # only a line that is just ---, since a value can end in it too
    if len(parts) < 3 or parts[0]:
        raise ValueError("it doesn't start with fields between two lines of ---")
    if UNSEEN.search(parts[1]):
        raise ValueError("its fields have a character you can't see, which may hide a limit")
    agent = {"instructions": parts[2].strip()}
    for line in parts[1].split("\n"):
        if not line or line.startswith("#"):
            continue
        key, _, value = line.partition(": ")
        plain = re.match(r"\w", value) and not (": " in value or " #" in value or value.endswith((":", " ")))
        if key not in FIELDS or key in agent or not (plain or value.startswith('"')):
            raise ValueError(f"asink doesn't write the line {line[:60]!r}, which may be a limit")
        agent[key] = value if plain else json.loads(value)
    if not {"name", "description"} <= agent.keys() or not all(value.strip() for value in agent.values()) or not NAME.fullmatch(agent["name"]):
        raise ValueError("it needs a description, instructions, and a name of lowercase letters, digits and hyphens")
    "".join(agent.values()).encode()  # half a character, such as "\\ud800", would stop a session as it's saved
    return agent


def read_folder(folder):
    """The agents in a folder, by name, and why each other one is left out, by the names it may have."""
    agents, out = {}, {}
    for path in sorted(folder.glob("*.md")):
        names = {path.name.partition(".")[0].lower()}
        try:
            if not path.is_file():  # a pipe would never end
                raise ValueError("it isn't a file")
            with path.open("rb") as file:
                data = file.read(MOST + 1)
            top = data.decode(errors="replace").lstrip("\ufeff\r\n\t ").partition("\n---")[0]
            names.update(re.findall(r"""\bname["']?\s*:\s*["']?([\w-]+)""", top.lower()))  # in any form of YAML that's likely
            agent = read_agent(data)
            if agent["name"] in agents.keys() | out.keys():
                raise ValueError(f"another file there is named {agent['name']} too")
        except Exception as error:  # whatever is wrong with one, the others still work
            logger.warning("asink: left out %s: %s", path, error)
            for name in names:
                agents.pop(name, None)
                out[name] = f"{path.name} is left out: {error}"
        else:
            agents[agent["name"]] = agent
    return agents, out


def agents_for(cwd):
    """The agents for a session in this folder, by name, why others are left out, and whether its project has some that you haven't trusted. A project's win over
    yours, also one that's left out. Hermes uses the skills in a project only once you've run `hermes skills trust` there, and the same goes for its agents."""
    (agents, out), waiting = read_folder(Path.home() / FOLDER), False
    looks = (load_config().get("skills") or {}).get("project_discovery") is not False
    if looks and cwd and (root := find_project_root(cwd)):  # with no folder, Hermes would look in one of its own
        cwd = Path(cwd).resolve()
        nearest = next((folder / FOLDER for folder in (cwd, *cwd.parents) if folder.is_relative_to(root) and (folder / FOLDER).is_dir()), None)
        if nearest and is_project_root_trusted(root):
            theirs, left = read_folder(nearest)
            agents, out = {name: agent for name, agent in agents.items() if name not in left} | theirs, out | left
        else:
            waiting = nearest is not None and any(nearest.glob("*.md"))
    return agents, out, waiting


def prompt(session):
    """The list of agents, for a new session's prompt."""
    if str((load_config().get("delegation") or {}).get("backend")).strip().lower() != Agents.name:  # as Hermes reads it
        return "The user's asink agents are off, so leave out `agent` in `delegate_task`. If they ask for one, tell them to run `hermes config set delegation.backend asink`, and to start a new session."
    agents, out, waiting = agents_for(session["cwd"])
    lines = ["Some subagents here have instructions of their own. To give one a task, set `agent` to its name in that task of `delegate_task`:"] if agents else []
    lines += [f"- {name}: {' '.join(agent['description'].split())}" for name, agent in sorted(agents.items())]
    if off := sorted(name for name in out.keys() - agents.keys() if NAME.fullmatch(name)):
        lines.append(f"These subagents are off, since their files can't be used as they are: {', '.join(off)}. If the user asks for one, set `agent` to its name in `delegate_task` "
                     "all the same, and tell them the error, which says why. Don't give its task to another subagent.")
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
        agents, out, waiting = agents_for(self.session_cwd())
        if not (agent := agents.get(name)):
            why = f" {out[name]}." if name in out else ""
            there = f" There are: {', '.join(sorted(agents))}." if agents else " There are none here."
            trust = " This project has agents that the user hasn't trusted yet. They can run `hermes skills trust` in it." if waiting else ""
            raise DelegationRouteError(f"There's no agent named {name!r}.{why}{there}{trust}")
        if route.get("profile"):  # Hermes then uses that profile's instructions and model, and not the agent's
            raise DelegationRouteError("The user's delegation settings name a profile, which would take the place of the agent's instructions. They can run `hermes config unset delegation.profile`.")
        if "model" in agent:
            provider, model = parse_model_input(agent["model"], "")  # what /model reads a name with, so openrouter:x/y works here too
            route["model"] = model
            if provider:
                route = {key: value for key, value in route.items() if key not in OF_A_ROUTE} | {"provider": provider}
        return route | {"instructions": agent["instructions"], "label": name}


def register(ctx):
    ctx.register_delegation_provider(Agents(ctx.session_cwd))
    ctx.register_system_prompt_section("asink.agents", prompt)
