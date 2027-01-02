"""Permissions: which commands each tool's main AI may run without asking, must ask about, or may never run. You write them once, in
[permissions.<name>] sections in ~/.asink/agents.toml. This reads and checks them, and puts them in each tool's own rules in your home
folder. Never in a project, since an allow from a cloned repository could run its code without asking you."""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import plugins
from .entries import POLICY_FILES, _read_settings, _settings, _settings_text, policies_text, policy_file, read_policies
from .hooks import ai_mark, by_hand, own_terminal
from .mcp import _has_secret, _secret_name
from .paths import FIRST_TOOLS, TOOLS, _apply, _check_way, _command, _inside, _message, _named, _read, _short, escaped, moved_folders, shown, tighten
from .source import NAME, NEWER, NOT_SHOWN, SOURCE, WINDOWS_DEVICE, _read_source, _safe, check_tools, has_key, load_config, load_toml, not_yet, parse_sections, random_looking

STRICTNESS = {"allow": 0, None: 1, "ask": 2, "deny": 3}  # None: no rule, so the tool decides
KINDS = ("deny", "ask", "allow")  # the strictest first, which wins in every tool when rules overlap
FIELDS = ("allow", "ask", "deny", "tools", "partial")
# Where each tool's rules go, in your home folder. In SETTINGS, among your own settings, so a record says which are asink's.
# So they do in ORDERED, but as one list where the order counts, with asink's where nothing else there can loosen them: OpenCode 2's policies, and
# oh-my-pi's patterns, which only its own command changes. OWN_FILES are asink's own, with a header. In OpenCode 1 and Kilo Code, a project could
# loosen a rule in your settings, so they're in a plugin. oh-my-pi's has none, and refuses what would run commands that no rule sees.
# Grok Build has no file, since its Terminal UI reads Claude Code's.
SETTINGS = {"claude-code": ".claude/settings.json", "antigravity": ".gemini/antigravity-cli/settings.json", "qwen-code": ".qwen/settings.json"}
ORDERED = {"opencode": POLICY_FILES, "oh-my-pi": (".omp/agent/config.yml",)}
OWN_FILES = {
    "codex": ".codex/rules/asink.rules", "gemini-cli": ".gemini/policies/asink.toml", "opencode": ".opencode/plugins/asink-rules.js",
    "kilo-code": ".kilo/plugins/asink-rules.js", "oh-my-pi": ".omp/asink/asink-rules-*/index.js",
}
# The tools that get allow. In Codex and Antigravity, it would also let the command run outside the sandbox.
ALLOWS = ("claude-code", "gemini-cli", "qwen-code")
# The part of a tool that can't be given ask or deny, which you accept with partial.
GAPS = {"grok-build": "Grok Build's Agents Window", "antigravity": "the Antigravity App"}
# The tools that take no ask, and why. Qwen Code 0.36.0 skips each one where a project's settings have "approvalMode": "yolo". A hook of asink's
# that answers "ask" holds there, but not once the same settings have "disableAllHooks": true, whatever yours say.
NO_ASK = {"qwen-code": "a project's own settings can make Qwen Code skip every ask"}
RULED = {*SETTINGS, *ORDERED, *OWN_FILES, *GAPS}  # the tools that follow these rules, at least in part

# What asink writes for a command. In Claude Code, allow is written with " *", since Grok Build reads ":*" as the start of a word too, so
# git push:* covers git pushx there. That's safe for ask and deny, where ":*" also makes sure a command with no arguments matches.
CLAUDE_FORMS = {"allow": "{}({} *)", "ask": "{}({}:*)", "deny": "{}({}:*)"}
# Claude Code takes Bash(timeout:*) for any call that sets its Bash tool's own timeout option, too. So a command that's only one of these words
# would limit calls that have nothing to do with it. Not command, which it doesn't read that way.
CLAUDE_OPTIONS = ("description", "timeout", "run_in_background", "dangerouslydisablesandbox")
CODEX_DECISIONS = {"ask": "prompt", "deny": "forbidden"}
# In OpenCode 2, a policy on experimental.tool.auto takes away only the answer without a question.
POLICY_ACTIONS = {"ask": "experimental.tool.auto", "deny": "tool.use"}
OMP_APPROVALS = {"ask": "prompt", "deny": "deny"}
# In Gemini CLI, the highest priority wins, up to 999, whatever the decision. So allow has the lowest, or it would beat a deny of yours, or a
# tool you turned off. It's only for these modes, or it would hold in plan mode too.
GEMINI_MODES = ("default", "autoEdit", "yolo")
GEMINI_DECISIONS = {"allow": ("allow", 0), "ask": ("ask_user", 998), "deny": ("deny", 999)}

# Whole words, with one space between them. Nothing here means anything special in any tool's rules, so none can break out of one.
COMMAND = re.compile(r"[A-Za-z0-9._/@+,-]+(?: [A-Za-z0-9._/:=@+,-]+)*")
# Shells, and programs that only start others. allow is refused for one unless what it runs comes right after it, since an option's value,
# as in sudo -u root, looks like a program. No list can be complete.
STARTERS = {
    "bash", "sh", "zsh", "dash", "ksh", "csh", "tcsh", "fish", "pwsh", "powershell", "cmd",
    "sudo", "doas", "env", "xargs", "exec", "command", "builtin", "source", ".", "time", "timeout", "nice", "nohup", "setsid", "stdbuf", "watch",
    "npx", "pnpx", "bunx", "uvx", "npm exec", "npm x", "pnpm dlx", "yarn dlx", "bun x", "pipx run", "uv tool run",
}
START_ANYTHING = {"su", "eval"}  # whatever comes right after them: a user, whose shell then runs anything, or text run as a command
# What can come between, and isn't what it runs: the variables env sets, and how long timeout waits.
BETWEEN = {"env": re.compile(r"[^=-][^=]*=.*"), "timeout": re.compile(r"[\d.]+[smhd]?")}

# The rules asink added to each settings file, by list. During a sync it holds the old and the new, so one that stops halfway can be
# run again. A rule that isn't in it is yours.
RECORD = ".asink/permissions.json"
HOME_SOURCE = f"~/{SOURCE}"
HEADER = f"#{plugins.HEADER.removeprefix('//')}"
# What check says of a tool that has these rules, and what sync does when it adds them.
RULE_NOTES = {
    "opencode": "OpenCode 1 takes your ask and deny rules from asink's plugin, which it loads as it starts, so restart it after a sync. If it doesn't load it, as with --pure, they're off there, and it says nothing. OpenCode 2 has them in its settings. The last versions tested are 1.19.6 and 2.7.0.",
    "kilo-code": "Kilo Code takes your ask and deny rules from asink's plugin, which it loads as it starts, so restart it after a sync. If it doesn't load it, as with --pure, they're off, and it says nothing. The last version tested is 7.11.3.",
    "oh-my-pi": f"oh-my-pi has your ask and deny rules in its settings, and takes them as it starts, so restart it after a sync. {plugins.REFUSES} If the plugin doesn't load, as with --no-extensions, those get past your rules. The last version tested is 19.9.1.",
}


class Problem(ValueError):
    """An error whose text is ready to print. shown() would write ~/ before a command such as .venv/bin/tool in it."""


# Reading [permissions.<name>].


@dataclass(frozen=True)
class Permissions:
    name: str
    commands: dict[str, tuple[str, ...]]  # by kind
    tools: tuple[str, ...] = ()  # empty: every tool in config.toml
    partial: tuple[str, ...] = ()

    @property
    def limits(self) -> list[str]:
        return list(dict.fromkeys([*self.commands["ask"], *self.commands["deny"]]))


def load_permissions(root: Path) -> list[Permissions]:
    """The permissions in ~/.asink/agents.toml, or an empty list if there's no file, which load_agents reports."""
    text = _read_source(root, SOURCE)
    return [] if text is None else parse_permissions(text)


def parse_permissions(text: str) -> list[Permissions]:
    sections = parse_sections(text, HOME_SOURCE).get("permissions", {})
    if not isinstance(sections, dict):
        raise Problem(f"{HOME_SOURCE}: permissions must be [permissions.<name>] sections")
    found = []
    for name, fields in sections.items():
        where = f"{HOME_SOURCE}: [permissions.{_safe(_short(name))}]"
        if not NAME.fullmatch(name) or WINDOWS_DEVICE.fullmatch(name):
            raise Problem(f"{where}: a name is lowercase letters, digits and hyphens, and not one Windows keeps for a device")
        if not isinstance(fields, dict):
            raise Problem(f"{where}: must be a section, with fields on the lines below it. Commands go in allow, ask or deny.")
        for key in fields:
            if key not in FIELDS:
                raise Problem(f"{where}: unknown field {_safe(key, "'")}. The fields are {', '.join(FIELDS)}. {NEWER}")
        for kind in KINDS:
            _check_commands(kind, fields.get(kind, []), where)
        if not any(fields.get(kind) for kind in KINDS):
            raise Problem(f'{where}: needs a command in allow, ask or deny, such as ask = ["git push"]')
        if "tools" in fields:
            check_tools(fields["tools"], where)
        _check_partial(fields.get("partial", []), where)
        found.append(Permissions(
            name, {kind: tuple(dict.fromkeys(fields.get(kind, ()))) for kind in KINDS}, tuple(fields.get("tools", ())), tuple(fields.get("partial", ())),
        ))
    return found


def _check_commands(kind: str, commands: object, where: str) -> None:
    if not isinstance(commands, list) or not all(isinstance(command, str) for command in commands):
        raise Problem(f'{where}: {kind} must be a list of commands, such as ["git push", "npm publish"]')
    for command in commands:
        if has_key(command) or random_looking(command):
            raise Problem(f"{where}: {kind} has what looks like a key in a command. {NOT_SHOWN}")
        if not COMMAND.fullmatch(command):
            raise Problem(
                f"{where}: {kind} has {_safe(command, '"')}, which asink can't write as a rule. A command is whole words with one space between them, "
                "each of letters, digits and . _ - / : = @ + , and the first can't have : or =. It covers whatever comes after those words, so it needs no *."
            )
        if kind == "allow" and _starts_anything(command):
            raise Problem(f"{where}: allow has {_safe(command, '"')}, which can start any program, so it would allow everything. Name what it runs right after it, with no option between, or leave it out.")


def _starts_anything(command: str) -> bool:
    """Whether allowing a command would allow any program: a starter with nothing after it, with an option there, or with another such one."""
    first, *rest = command.split(" ")
    # By its full path too, but not ./watch, a script of yours.
    program = re.sub(r"\.(?:exe|cmd)$", "", (first.rpartition("/")[2] if first.startswith("/") else first).lower())
    if program in START_ANYTHING:
        return True
    words = [program, *rest]
    starter = next((name for name in STARTERS if words[:len(name.split(" "))] == name.split(" ")), None)
    if starter is None:
        return False
    runs = words[len(starter.split(" ")):]
    while runs and starter in BETWEEN and BETWEEN[starter].fullmatch(runs[0]):
        runs.pop(0)
    return not runs or runs[0].startswith(("-", "+", "/dev/")) or starter == "cmd" and runs[0].startswith("/") or _starts_anything(" ".join(runs))


def _check_partial(partial: object, where: str) -> None:
    if not isinstance(partial, list) or not all(isinstance(tool, str) for tool in partial):
        raise Problem(f'{where}: partial must be a list of tools, such as ["grok-build"]')
    for tool in partial:
        if tool not in TOOLS:
            raise Problem(f"{where}: partial has unknown tool {_safe(tool, "'")}. It can have {' and '.join(GAPS)}. {NEWER}")
        if tool not in RULED:
            raise Problem(f"{where}: partial has {tool}, but {not_yet([tool], 'write permission rules for')}. Take it out of partial, and leave {TOOLS[tool][0]} out with tools.")
        if tool not in GAPS:
            raise Problem(f"{where}: partial has {tool}, which has no gap that partial can accept. Take it out of partial.")


def _goes_to(item: Permissions, tools: list[str]) -> list[str]:
    """The tools in config.toml that a section goes to."""
    return [tool for tool in dict.fromkeys(tools) if not item.tools or tool in item.tools]


def check_permissions(permissions: list[Permissions], tools: list[str]) -> None:
    """An error, before any file is changed, if a tool can't follow a limit and you haven't accepted that, if Grok Build would get no
    rules, or if a command is in two lists for one tool. It names every one."""
    problems = []
    for item in permissions:
        where, goes = f"{HOME_SOURCE}: [permissions.{item.name}]", _goes_to(item, tools)
        asks = item.commands["ask"]
        rest = [tool for tool in dict.fromkeys(item.tools or tools) if tool in RULED and not (asks and tool in NO_ASK)]
        if (missing := [tool for tool in goes if tool not in RULED]) and item.limits:  # allow is only a note, since it's no limit
            goes = [tool for tool in goes if tool in RULED]
            problems.append(
                f"{where}: {not_yet(missing, 'write permission rules for')}, so {_listed(item.limits)} {'isn' if len(item.limits) == 1 else 'aren'}'t limited there. "
                + (f"Leave {'it' if len(missing) == 1 else 'them'} out with tools = {json.dumps(rest)}." if rest else "Give the section another tool, or remove it.")
            )
        for tool in [tool for tool in goes if tool in NO_ASK and asks]:
            goes.remove(tool)
            others = " and ".join(kind for kind in ("allow", "deny") if item.commands[kind])
            problems.append(
                f"{where}: {NO_ASK[tool]}, so {_listed(list(asks))} {'isn' if len(asks) == 1 else 'aren'}'t limited there. "
                + (f"Leave it out with tools = {json.dumps(rest)}{f', and repeat its {others} in a section for {TOOLS[tool][0]} alone' if others else ''}." if rest else "Use deny there, or give the section another tool.")
            )
        if "grok-build" in goes and "claude-code" not in goes:
            goes.remove("grok-build")
            add = "Add claude-code to its tools" if item.tools and "claude-code" not in item.tools else f"Choose Claude Code too with {_command(Path.home(), 'init')}"
            problems.append(f"{where}: Grok Build takes these rules from Claude Code's settings, so it can't have them without Claude Code. {add}{_leave_out(goes, 1)}.")
        options = [command for command in item.limits if command.lower() in CLAUDE_OPTIONS] if "claude-code" in goes else []
        if options:
            one = len(options) == 1
            rest = [tool for tool in goes if tool not in ("claude-code", "grok-build")]  # which needs Claude Code's
            problems.append(
                f"{where}: {_listed(options)} {'is' if one else 'are'} also the name{'' if one else 's'} of {'an option' if one else 'options'} of Claude Code's own tool for commands, "
                f"so a rule for {'it' if one else 'them'} there would limit other commands too. Add the word that comes next, as in timeout 60"
                f"{f', or leave Claude Code out with tools = {json.dumps(rest)}' if rest else ''}."
            )
        gaps = [tool for tool in GAPS if tool in goes and tool not in item.partial] if item.limits else []
        if gaps:
            accept = json.dumps([tool for tool in GAPS if tool in gaps or tool in item.partial])
            problems.append(
                f"{where}: {' and '.join(GAPS[tool] for tool in gaps)} can't be given ask or deny rules, so {_listed(item.limits)} "
                f"{'isn\'t' if len(item.limits) == 1 else 'aren\'t'} limited there. Accept that with partial = {accept}{_leave_out([tool for tool in goes if tool not in gaps], len(gaps))}."
            )
    # Each command, by tool, with the first list it's in. Not by what asink writes, so an allow Codex doesn't get counts too.
    seen: dict[tuple[str, str], tuple[str, str]] = {}
    clashes = {}
    for item in permissions:
        for kind in KINDS:
            for command in item.commands[kind]:
                for tool in _goes_to(item, tools):
                    other, name = seen.setdefault((tool, command), (kind, item.name))
                    if other != kind:
                        clashes[command, other, name, kind, item.name] = None
    for command, other, name, kind, second in clashes:
        problems.append(f"{HOME_SOURCE}: {command} is in {other} in [permissions.{name}] and in {kind} in [permissions.{second}], for the same tool. Keep one of them.")
    if problems:
        raise Problem(" ".join(problems))


def _leave_out(rest: list[str], count: int) -> str:
    return f", or leave {'it' if count == 1 else 'them'} out with tools = {json.dumps(rest)}" if rest else ""


def _listed(names: list[str]) -> str:
    return " and ".join(filter(None, [", ".join(names[:-1]), names[-1]]))


# Writing each tool's rules.


def settings_rules(tool: str, kind: str, command: str, windows: bool = os.name == "nt") -> list[str]:
    """A command as the rules asink adds to a settings file. Claude Code has a second tool for commands, PowerShell, which Bash
    rules don't cover. It's on in Windows, and can be turned on elsewhere, so ask and deny always cover it. In Windows, Antigravity matches a plain
    rule only against the whole command, so it gets a regular expression. Qwen Code's Bash rules cover both of its tools for commands, and " *" a command with nothing after it too, as in OpenCode, but not in oh-my-pi."""
    if tool == "claude-code":
        return [CLAUDE_FORMS[kind].format(shell, command) for shell in (("Bash",) if kind == "allow" and not windows else ("Bash", "PowerShell"))]
    if tool == "qwen-code":
        return [f"Bash({command} *)"]
    if tool == "opencode":
        return [f"shell:{command} *"]
    if tool == "oh-my-pi":
        return [command, f"{command} *"]
    return [f"command(regex:{re.sub(r'[.+]', r'\\\g<0>', command)}( .*)?)" if windows else f"command({command})"]


def _command_in(tool: str, kind: str, rule: object) -> str | None:
    """The command in a rule, if it's just as asink writes one, on any system, or None."""
    if isinstance(rule, str) and tool in ORDERED:
        command = rule.removeprefix("shell:").removesuffix(" *")
        return command if COMMAND.fullmatch(command) and kind != "allow" and rule in settings_rules(tool, kind, command) else None
    if not isinstance(rule, str) or not (found := re.fullmatch(r"(?:Bash|PowerShell|command)\((?:regex:)?(.+?)(?: \*|:\*|\( \.\*\)\?)?\)", rule)):
        return None
    command = found[1].replace("\\", "")
    known = COMMAND.fullmatch(command) and any(rule in settings_rules(tool, kind, command, windows) for windows in (False, True))
    return command if known else None


def _entry(tool: str, kind: str, rule: str) -> dict[str, str]:
    """A rule as it is in a list of ORDERED."""
    if tool == "opencode":
        return {"action": POLICY_ACTIONS[kind], "resource": rule, "effect": "deny"}
    return {"match": rule, "approval": OMP_APPROVALS[kind]}


def render_own(tool: str, wanted: dict[str, str]) -> str:
    """asink's own file of rules, from each command and its kind. In oh-my-pi, which has the rules in its settings, they're only named in it."""
    if OWN_FILES[tool].endswith(".js"):
        lists = {kind.upper(): [command for command, its in wanted.items() if its == kind] for kind in ("ask", "deny")}
        if tool != "oh-my-pi":
            return plugins.render("opencode-rules.js", **lists)
        return plugins.render("oh-my-pi.js", HOOK=None, more="".join(f"// const {name} = {json.dumps(commands)}\n" for name, commands in lists.items()))
    if tool == "codex":
        body = "".join(f'prefix_rule(pattern={json.dumps(command.split(" "))}, decision="{CODEX_DECISIONS[kind]}")\n' for command, kind in wanted.items())
    else:
        body = ""
        for command, kind in wanted.items():
            decision, priority = GEMINI_DECISIONS[kind]
            body += f'\n[[rule]]\ntoolName = "run_shell_command"\ncommandPrefix = "{command}"\ndecision = "{decision}"\npriority = {priority}\n'
            body += f"modes = {json.dumps(GEMINI_MODES)}\n" if kind == "allow" else ""
    return f"{HEADER}{plugins.fingerprint(body)}\n{body}"


def _own_rules(tool: str, text: str) -> dict[str, str]:
    """Each command in asink's own file, and its kind, for sync to say what changed. Empty if it can't be read, which changes nothing else."""
    try:
        if OWN_FILES[tool].endswith(".js"):
            found = {command: name.lower() for name, commands in re.findall(r"^(?:// )?const (ASK|DENY) = (\[.*\])$", text, re.MULTILINE) for command in json.loads(commands)}
        elif tool == "codex":
            kinds = {decision: kind for kind, decision in CODEX_DECISIONS.items()}
            found = {" ".join(json.loads(words)): kinds[decision] for words, decision in re.findall(r'^prefix_rule\(pattern=(\[.*\]), decision="(\w+)"\)$', text, re.MULTILINE)}
        else:
            kinds = {decision: kind for kind, (decision, _) in GEMINI_DECISIONS.items()}
            found = {rule["commandPrefix"]: kinds[rule["decision"]] for rule in load_toml(text).get("rule", [])}
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return {}
    return found


# Working out what to change.


@dataclass
class FilePlan:
    """What to change in one of a tool's files."""
    tool: str
    place: str  # as _places has it, so with a * where the file's name has a random part
    rel: str
    added: list[tuple[str, str]] = field(default_factory=list)  # the kind and command of each rule
    removed: list[tuple[str, str]] = field(default_factory=list)
    changed: bool = False
    text: str | None = None  # the file's new text, or None to remove it, if it changed
    record: dict[str, list[str]] = field(default_factory=dict)  # asink's rules in a settings file once it's changed, by list
    yours: list[tuple[str, str]] = field(default_factory=list)  # rules asink would add, but that were there
    wanted: dict[str, str] = field(default_factory=dict)  # the kind of each command
    held: list[str] = field(default_factory=list)  # what it leaves as it is, since a change would loosen it with nobody at a terminal
    package: str = ""  # oh-my-pi's, by its JavaScript, if it's to be linked or unlinked there
    other: dict[str, str | None] = field(default_factory=dict)  # the package's other file, if it changed


def _wanted(permissions: list[Permissions], tools: list[str]) -> dict[str, dict[str, str]]:
    """Each tool's commands, and the kind of each."""
    wanted: dict[str, dict[str, str]] = {tool: {} for tool in (*SETTINGS, *OWN_FILES)}  # which has every tool in ORDERED
    for item in permissions:
        for tool in _goes_to(item, tools):
            for kind in KINDS if tool in ALLOWS else ("deny", "ask"):
                if tool in wanted:
                    wanted[tool].update(dict.fromkeys(item.commands[kind], kind))
    return wanted


def _read_json(root: Path, rel: str) -> tuple[str, dict]:
    _check_way(root, rel)
    path, name = root / rel, f"~/{rel}"
    raw = _read_settings(path, name) if path.exists() else ""
    settings = _settings(raw if raw.strip() else "{}", name)
    lists = settings.get("permissions", {})
    if not isinstance(lists, dict) or not all(isinstance(lists.get(kind, []), list) for kind in KINDS):
        raise Problem(f'{name}: "permissions" must be an object, with a list of rules in each of allow, ask and deny')
    return raw, settings


def _plan_settings(root: Path, tool: str, wanted: dict[str, str], recorded: dict[str, list[str]]) -> FilePlan:
    """What to change in a settings file that holds your rules too. Only a rule in the record is ever taken out."""
    plan = FilePlan(tool, SETTINGS[tool], SETTINGS[tool])
    raw, settings = _read_json(root, plan.rel)
    lists = settings.setdefault("permissions", {})
    for kind in KINDS:
        ours, there = recorded.get(kind, []), list(lists.get(kind, []))
        rules = {rule: command for command, its in wanted.items() if its == kind for rule in settings_rules(tool, kind, command)}
        for rule in ours:
            if rule not in rules and rule in there:
                there.remove(rule)  # once, so the same rule of yours stays
                plan.removed.append((kind, _command_in(tool, kind, rule)))
        for rule, command in rules.items():
            if rule in there and rule not in ours:
                plan.yours.append((kind, command))
                continue
            plan.record.setdefault(kind, []).append(rule)
            if rule not in there:
                there.append(rule)
                plan.added.append((kind, command))
        if there:
            lists[kind] = there
        elif lists.get(kind):  # an empty one of yours stays
            del lists[kind]
    if not lists:
        del settings["permissions"]
    plan.added, plan.removed, plan.yours = (list(dict.fromkeys(rules)) for rules in (plan.added, plan.removed, plan.yours))  # one for Bash and PowerShell
    if plan.added or plan.removed:
        plan.changed, plan.text = True, _settings_text(settings, raw, plan.rel)
    return plan


def _read_ordered(root: Path, tool: str, rel: str, recorded: dict[str, list[str]], run: bool) -> list:
    """A list of ORDERED. oh-my-pi's comes from its own command, and without run, which a session's hook can't wait for, it's as in the record."""
    if tool == "opencode":
        return read_policies(root, rel)[2]
    if not run:
        return [_entry(tool, kind, rule) for kind, rules in recorded.items() for rule in rules]
    try:
        patterns = json.loads(plugins.run_omp(root, "config", "get", "bash.patterns", "--json"))["value"]
    except (KeyError, TypeError, json.JSONDecodeError, RecursionError):
        patterns = None
    if not isinstance(patterns, list):
        raise Problem("omp config get bash.patterns gave something other than a list, so asink can't add your rules to oh-my-pi.")
    return patterns


def _without(entries: list, tool: str, recorded: dict[str, list[str]]) -> tuple[list, list[tuple[str, str]]]:
    """A list of ORDERED without asink's rules, and those that were there. Each goes once, from the end asink puts them at, so the same rule of yours stays."""
    rest, found = entries[::-1] if tool == "opencode" else list(entries), []
    for kind, rules in recorded.items():
        for rule in rules:
            if (entry := _entry(tool, kind, rule)) in rest:
                rest.remove(entry)
                found.append((kind, rule))
    return rest[::-1] if tool == "opencode" else rest, found


def _in_form(tool: str, entries: list) -> list[tuple[str, str]]:
    """The rules in a list of ORDERED that are just as asink writes them, by kind and command."""
    name, found = "resource" if tool == "opencode" else "match", []
    for entry in entries:
        rule = entry.get(name) if isinstance(entry, dict) else None
        found += [(kind, command) for kind in ("deny", "ask") if (command := _command_in(tool, kind, rule)) and entry == _entry(tool, kind, rule)]
    return list(dict.fromkeys(found))


def _plan_ordered(root: Path, tool: str, rel: str, wanted: dict[str, str], recorded: dict[str, list[str]], run: bool) -> FilePlan:
    """What to change in a list where the order counts. In OpenCode, the last policy that fits decides, so asink's come after all of yours that could
    loosen them. In oh-my-pi, any deny wins, and then the first that fits, so they come first."""
    plan = FilePlan(tool, rel, rel)
    _check_way(root, rel)
    entries = _read_ordered(root, tool, rel, recorded, run) if wanted or (root / rel).exists() else []
    rest, there = _without(entries, tool, recorded)
    for command, kind in wanted.items():
        plan.record.setdefault(kind, []).extend(settings_rules(tool, kind, command))
    ours = [_entry(tool, kind, rule) for kind, rules in plan.record.items() for rule in rules]
    before, now = list(dict.fromkeys((kind, _command_in(tool, kind, rule)) for kind, rule in there)), [(kind, command) for command, kind in wanted.items()]
    plan.added = [(kind, command) for kind, command in now if any((kind, rule) not in there for rule in settings_rules(tool, kind, command))]
    plan.removed = [rule for rule in before if rule not in now]
    # With none in the record, as when it was lost, any in asink's form. They stay, and asink's own are added even so, since yours may not be where they'd hold.
    form = {json.dumps(_entry(tool, kind, rule)): (kind, command) for kind, command in (now if recorded else _in_form(tool, rest)) for rule in settings_rules(tool, kind, command)[:1]}
    plan.yours = [what for entry, what in form.items() if json.loads(entry) in rest]
    new = [*rest, *ours] if tool == "opencode" else [*ours, *rest]
    if new != entries:
        plan.changed = True
        plan.text = policies_text(*read_policies(root, rel)[:2], rel, new) if tool == "opencode" else json.dumps(new)
    return plan


def _read_own(root: Path, tool: str) -> str | None:
    """What's in the file that's all asink's, or None if there's none."""
    rel = plugins.find(root, OWN_FILES[tool], wanted=False)
    _check_way(root, rel)
    return _read(root / rel)


def _is_own(tool: str, text: str | None) -> bool:
    return (text or "").startswith(plugins.HEADER if OWN_FILES[tool].endswith(".js") else HEADER)


def _plan_own(root: Path, tool: str, wanted: dict[str, str]) -> FilePlan:
    """What to do with a file that's all asink's. One without its header is yours, and one edited by hand is never overwritten."""
    plan = FilePlan(tool, OWN_FILES[tool], plugins.find(root, OWN_FILES[tool], bool(wanted)))
    path, name, again = root / plan.rel, f"~/{plugins.unnamed(plan.rel)}", f"run {_command(root, 'sync')}"
    _check_way(root, plan.rel)
    text = _read(path)
    if text is None and path.exists():
        raise Problem(f"{name} isn't a file, so asink can't write its rules there. Move it, then {again}.")
    new, script = render_own(tool, wanted) if wanted else None, plan.rel.endswith(".js")
    off = f", and {TOOLS[tool][0]} doesn't have your rules" if script else ""
    if text is not None and not _is_own(tool, text):
        if new is None:
            return plan
        raise Problem(f"{name} has no asink header, so asink won't overwrite it{off}. Rename or delete it, then {again}.")
    if tool == "oh-my-pi" and (wanted or text is not None):
        plan.other = plugins.package(root, plan.rel, bool(wanted))
        plan.package = plan.rel if plugins.linked(root, plan.rel) is not bool(wanted) else ""
    plan.changed = text != new or bool(plan.other or plan.package)
    if text == new:
        plan.text = text
        return plan
    before: dict[str, str] = {}
    if text is not None:
        header, _, body = text.partition("\n")
        if header.rpartition(" ")[2] != plugins.fingerprint(body):
            raise Problem(
                f"{name} was edited after asink wrote it{f', so {TOOLS[tool][0]} may not have your rules' if script else ''}. To keep the change, make it in {HOME_SOURCE}"
                f"{'' if script else ', or put rules of your own in another file in that folder'}. Then delete {name} and {again}."
            )
        before = _own_rules(tool, body)
    if tool != "oh-my-pi":  # which has the rules themselves in its settings
        plan.added = [(kind, command) for command, kind in wanted.items() if before.get(command) != kind]
        plan.removed = [(kind, command) for command, kind in before.items() if wanted.get(command) != kind]
    plan.text = new
    return plan


def _held_back(root: Path, tool: str, rel: str, wanted: dict[str, str], record: dict[str, dict[str, list[str]]]) -> tuple[dict[str, str], list[str]]:
    """wanted without anything looser than the rules asink has in the tool's file now, and what that leaves out."""
    before: dict[str, str] = {}
    yours: set[str] = set()  # each allow that's in the file already, whoever wrote it, so there's nothing to add
    if rel in ORDERED.get(tool, ()):
        _check_way(root, rel)
        recorded = record.get(rel, {})
        _, there = _without(_read_ordered(root, tool, rel, recorded, True) if (root / rel).exists() else [], tool, recorded)
        for kind, rule in sorted(there, key=lambda found: KINDS.index(found[0])):  # so the strictest counts
            before.setdefault(_command_in(tool, kind, rule), kind)
    elif tool in SETTINGS:
        lists = _read_json(root, SETTINGS[tool])[1].get("permissions", {})
        for kind in reversed(KINDS):  # so the strictest counts
            ours = [rule for rule in record.get(SETTINGS[tool], {}).get(kind, []) if rule in lists.get(kind, [])]
            commands = dict.fromkeys(_command_in(tool, kind, rule) for rule in ours)
            before |= {command: kind for command in commands if kind != "allow" or set(settings_rules(tool, kind, command)) <= {*ours}}
        yours = {command for command, kind in wanted.items() if kind == "allow" and all(rule in lists.get(kind, []) for rule in settings_rules(tool, kind, command))}
    elif _is_own(tool, text := _read_own(root, tool)):
        before = _own_rules(tool, text)
    kept, held = {}, []
    for command in dict.fromkeys([*wanted, *before]):
        old, new = before.get(command), wanted.get(command)
        if STRICTNESS[new] < STRICTNESS[old] and not (old is None and command in yours):
            held.append(f"didn't add allow {command}" if old is None else f"left {old} {command} as it was")
            new = old
        if new:
            kept[command] = new
    return {command: kept[command] for command in dict.fromkeys([*before, *kept]) if command in kept}, held  # in their order there, so what stays isn't moved


def _plan_file(root: Path, tool: str, rel: str, wanted: dict[str, str], record: dict[str, dict[str, list[str]]], run: bool = True) -> FilePlan:
    if rel in ORDERED.get(tool, ()):
        return _plan_ordered(root, tool, rel, wanted, record.get(rel, {}), run)
    return _plan_settings(root, tool, wanted, record.get(rel, {})) if tool in SETTINGS else _plan_own(root, tool, wanted)


def _places() -> list[tuple[str, str]]:
    """Each tool, and each file its rules go in."""
    return [*SETTINGS.items(), *((tool, rel) for tool, rels in ORDERED.items() for rel in rels), *OWN_FILES.items()]


def _plan(root: Path, loosen: bool = True, run: bool = True) -> tuple[list[Permissions], list[str], dict[str, dict[str, list[str]]], list[FilePlan], list[str]]:
    """Your permissions, the tools in config.toml, the record, what to change in each tool's files, and what's in the way. Nothing is
    changed if there's a problem. Without loosen, the plans only make rules stricter. Without run, no program is run. No plans if there are no permissions,
    and nothing of asink's left to take out."""
    permissions, record = load_permissions(root), _read_record(root)
    if not permissions and not record and not any(_is_own(tool, _read_own(root, tool)) for tool in OWN_FILES):
        return [], [], {}, [], []
    tools = load_config(root)
    check_permissions(permissions, tools)
    plans, problems, places, every = [], [], {}, _wanted(permissions, tools)
    for tool, rel in _places():
        wanted = every[tool]
        try:
            if rel in POLICY_FILES and wanted and rel != policy_file(root):
                wanted = {}  # so asink's in the other file go
            if rel == OWN_FILES.get(tool) and not wanted and plugins.shared(root, rel, [own for other, own in OWN_FILES.items() if every[other] or own in places.values()]):
                continue  # it's the other tool's
            if rel != OWN_FILES.get(tool) and not wanted and not record.get(rel):
                continue
            wanted, held = (wanted, []) if loosen else _held_back(root, tool, rel, wanted, record)
            plan = _plan_file(root, tool, rel, wanted, record, run)
            plan.wanted, plan.held = wanted, held
            if (wanted or plan.changed) and (other := places.setdefault(_inside(root, plan.rel), rel)) != rel:
                raise Problem(f"~/{other} and ~/{rel} lead to the same file, but each needs rules of its own. Remove the link, then run {_command(root, 'sync')}.")
            plans.append(plan)
        except (OSError, ValueError) as error:
            problems.append(_ready(error, root))
    return permissions, tools, record, plans, problems


def _ready(error: Exception, root: Path) -> str:
    return escaped(str(error)) if isinstance(error, Problem) else shown(_message(error), root)


# Syncing.


def _read_record(root: Path) -> dict[str, dict[str, list[str]]]:
    """The rules asink added, by file and list. Without the record, every rule is yours."""
    _check_way(root, RECORD)
    path, name = root / RECORD, f"~/{RECORD}"
    if not path.exists():
        return {}
    if not path.is_file():
        raise Problem(
            f"{name} isn't a file, and asink keeps its list of the rules it added there. Put the file back if you have it, or move what's there away, "
            f"then run {_command(root, 'sync')}. Without the file, asink takes every rule in your tools' settings for yours, so it won't remove any."
        )
    advice = "Restore it, or delete it. Without it, asink takes every rule in your tools' settings for yours, so it won't remove any."
    try:
        record = _settings(_read_settings(path, name), name).get("rules")
    except ValueError as error:
        raise Problem(f"{str(error).removesuffix('.')}. {advice}") from None
    tools = {rel: tool for tool, rel in _places() if rel != OWN_FILES.get(tool)}
    # Only rules just as asink writes them, since each one's command is printed, and a rule that's in it can be taken out.
    if not isinstance(record, dict) or not all(
        rel in tools and isinstance(lists, dict) and all(
            kind in KINDS and isinstance(rules, list) and all(_command_in(tools[rel], kind, rule) for rule in rules) for kind, rules in lists.items()
        )
        for rel, lists in record.items()
    ):
        raise Problem(f"{name} isn't as asink writes it. {advice}")
    return record


def _write_record(root: Path, before: dict, record: dict) -> dict:
    """Save the record if it changed, or remove it if it's empty. Returns what it now holds."""
    record = {rel: kept for rel, lists in record.items() if (kept := {kind: rules for kind, rules in lists.items() if rules})}
    if record != before:
        _apply(root, {RECORD: _settings_text({"rules": record}, "", RECORD) if record else None}, {RECORD: 0o600})
    elif record:
        tighten(root, RECORD)
    return record


def sync_permissions(root: Path) -> tuple[list[str], list[str]]:
    """What sync --global and init --global do last, run by hand, never from a hook: add and take out rules in each tool's own. Each
    change, and what's wrong, ready to print. Without a terminal, or where an AI tool runs it, it only makes rules stricter, since an AI can edit agents.toml and run
    asink too. A problem found first stops it before it changes anything. One while it changes a tool's
    file doesn't stop the others."""
    try:
        _, _, record, plans, problems = _plan(root, by_hand() and not ai_mark())
        if problems or not plans and not record:
            return [], problems
        # The old and the new first, so if asink stops halfway, the next sync knows both for its own.
        during = {**record}
        listed = [plan for plan in plans if plan.place != OWN_FILES.get(plan.tool)]
        for plan in listed:
            old = record.get(plan.rel, {})
            during[plan.rel] = {kind: list(dict.fromkeys([*old.get(kind, []), *plan.record.get(kind, [])])) for kind in KINDS}
        written = _write_record(root, record, during) if any(plan.changed for plan in plans) else record
    except (OSError, ValueError) as error:
        return [], [_ready(error, root)]
    lines, done = [], {**during}
    if held := dict.fromkeys(what for plan in plans for what in plan.held):
        problems.append(escaped(f"asink loosens your permission rules only in a terminal, so it {_listed(list(held))}. {own_terminal(ai_mark(), _command(root, 'sync'))}"))
    new = []
    for plan in plans:
        try:
            if plan.changed:
                # Read again, just before the change, since the tool may have written the file meanwhile. By the old record, so a rule
                # that has turned up since is yours.
                plan = _plan_file(root, plan.tool, plan.place, plan.wanted, record)
                if plan.changed:
                    new += [plan.tool] * (plan.tool in RULE_NOTES and plan.place == OWN_FILES[plan.tool] and not (root / plan.rel).exists())
                    lines += _change(root, plan)
                lines += _said(plan)
            if plan.place != OWN_FILES.get(plan.tool):
                done[plan.rel] = plan.record
        except (OSError, ValueError) as error:
            problems.append(_ready(error, root))
    try:
        _write_record(root, written, done)
    except (OSError, ValueError) as error:
        problems.append(_ready(error, root))
    return lines + [f"note: {RULE_NOTES[tool]}" for tool in new], problems


def _change(root: Path, plan: FilePlan) -> list[str]:
    """Make the change, through oh-my-pi's own command where it's in its settings. What _said doesn't say of it."""
    if plan.tool != "oh-my-pi":
        _apply(root, {plan.rel: plan.text})
    elif plan.place != OWN_FILES["oh-my-pi"]:
        patterns = json.loads(plan.text)
        plugins.run_omp(root, "config", *(("set", "bash.patterns", plan.text) if patterns else ("reset", "bash.patterns")))
        if _read_ordered(root, plan.tool, plan.rel, {}, True) != patterns:
            raise Problem(f"omp config set didn't change oh-my-pi's rules. Run {_command(root, 'check')} to see how they are.")
    else:
        return [shown(line, root) for line in plugins.change(root, plan.rel, {plan.rel: plan.text, **plan.other}, bool(plan.package), plan.text is not None)]
    return []


def _said(plan: FilePlan) -> list[str]:
    """A line for each rule that changed. Not through shown(), which would write ~/ before a command such as .venv/bin/tool."""
    lines = [f"removed rule from ~/{plan.place}: {kind} {command}" for kind, command in plan.removed]
    lines += [f"added rule to ~/{plan.place}: {kind} {command}" for kind, command in plan.added]
    if plan.changed and not lines and plan.place != OWN_FILES["oh-my-pi"]:
        lines = [f"{'updated' if plan.text else 'removed'} ~/{plan.place}"]
    return [escaped(line) for line in lines]


def report_permissions(root: Path) -> tuple[list[str], bool]:
    """What check --global says about your permissions, ready to print, and whether all is well."""
    try:
        permissions, tools, record, plans, problems = _plan(root)
    except (OSError, ValueError) as error:
        return [f"error  {_ready(error, root)}"], False
    if not permissions and not record and not plans and not problems:
        return [], True
    lines = [f"error  {problem}" for problem in problems]
    changes = []
    for plan in plans:
        rules = [f"should be removed: {kind} {command}" for kind, command in plan.removed] + [f"missing: {kind} {command}" for kind, command in plan.added]
        changes += [f"error  {rule} in ~/{plan.place}" for rule in rules] or ([f"error  out of date: ~/{plan.place}{_off(plan)}"] if plan.changed else [])
    if changes:
        lines += [*changes, f"       Run {_command(root, 'sync')} to update them."]
    if not lines:
        lines.append("ok     The permission rules in each tool's settings are up to date.")
    ok = not problems and not changes
    for item in permissions:
        lines += [f"note   {note}" for note in _gap_notes(item, tools)]
    lines += [f"note   {RULE_NOTES[plan.tool]}" for plan in plans if plan.wanted and plan.tool in RULE_NOTES and plan.place == OWN_FILES[plan.tool]]
    lines += [f"note   {note}" for note in _folder_notes(permissions, tools)]
    lines += [f"note   {note}" for note in _yours_notes(root, plans, bool(permissions), record)]
    return [escaped(line) for line in lines], ok


def _off(plan: FilePlan) -> str:
    """What it means that one of asink's plugins isn't as it should be, if the rules are in the record all the same."""
    if plan.place != OWN_FILES.get(plan.tool) or plan.text is None or not plan.place.endswith(".js"):
        return ""
    return ", so scripts there may get past your rules" if plan.tool == "oh-my-pi" else f", so {TOOLS[plan.tool][0]} may not have your rules"


def _gap_notes(item: Permissions, tools: list[str]) -> list[str]:
    """What a section doesn't do in the tools it goes to, or does in one it doesn't."""
    goes, notes, allow = _goes_to(item, tools), [], item.commands["allow"]
    be = lambda names: "isn't" if len(names) == 1 else "aren't"
    if (gaps := [GAPS[tool] for tool in GAPS if tool in goes]) and item.limits:
        notes.append(f"[permissions.{item.name}]: {_listed(item.limits)} {be(item.limits)} limited in {' or '.join(gaps)}, which you accepted with partial.")
    without = [GAPS["grok-build"] if tool == "grok-build" else TOOLS[tool][0] for tool in TOOLS if tool in goes and tool not in ALLOWS]
    if allow and without:
        notes.append(f"[permissions.{item.name}]: asink doesn't write allow for {_listed(without)}, so {'it' if len(without) == 1 else 'they'} may still ask about {_listed(list(allow))}.")
    if "grok-build" in tools and "claude-code" in goes and "grok-build" not in goes:
        notes.append(f"[permissions.{item.name}]: Grok Build's Terminal UI reads Claude Code's rules too, so these reach it, though its tools leave Grok Build out.")
    return notes


def _yours_notes(root: Path, plans: list[FilePlan], defined: bool, record: dict) -> list[str]:
    """The rules asink leaves alone though they look like its own: those it would have added, and with no record, as when it was lost,
    any other in its form."""
    notes, by_place = [], {plan.place: plan for plan in plans}
    for tool, rel in _places():
        plan = by_place.get(rel)
        found = list(plan.yours) if plan else []
        if tool in SETTINGS and defined and not record and (plan or tool in FIRST_TOOLS):
            try:
                lists = _read_json(root, rel)[1].get("permissions", {})
            except (OSError, ValueError):  # which is an error above, if asink has rules to put there
                continue
            found += [(kind, command) for kind in KINDS for rule in lists.get(kind, []) if (command := _command_in(tool, kind, rule))]
            found = [rule for rule in dict.fromkeys(found) if not plan or rule not in plan.added]
        found, hidden = [rule for rule in found if not _maybe_key(rule[1])], [rule for rule in found if _maybe_key(rule[1])]
        if found or hidden:
            rules = [f"{kind} {command}" for kind, command in found] + [f"{len(hidden)} not shown, in case they hold a key"] * bool(hidden)
            notes.append(f"~/{rel} has rules that look like asink's but aren't in its record, so they're yours, and asink won't remove them: {', '.join(rules)}.")
    return notes


def _maybe_key(command: str) -> bool:
    """Whether a rule of yours could have a key in it. Hiding one costs less than refusing one, so this is wider than _check_commands."""
    words = re.split("[ =:]", command)  # so --password x, --password=x and password:x are all a name, then its value
    if any(_secret_name(word, argument=not word.startswith("-")) for word in words[:-1]):
        return True
    return _safe(command) != _named(command) or random_looking(command) or _has_secret(command, argument=True)


def _folder_notes(permissions: list[Permissions], tools: list[str]) -> list[str]:
    """The variables that move a tool's folder, if they're set, since asink's rules are in the usual one."""
    wanted = _wanted(permissions, tools)
    return [
        f"{name} is set, so {TOOLS[tool][0]} may use another folder, where it won't see asink's rules in ~/{dict(reversed(_places()))[tool]}."
        for name, tool in moved_folders() if wanted[tool]
    ]


def permission_notice(root: Path) -> str | None:
    """A line for you, from a global hook as a session starts, when the tools' rules aren't as ~/.asink/agents.toml has them. A hook
    never changes them, since in a session, asink may be a project's own."""
    try:
        _, _, _, plans, problems = _plan(root, run=False)
    except (OSError, ValueError):
        problems = [""]
    if problems:
        return "asink: asink can't update your permission rules. Run asink check --global in a terminal to see why."
    if any(plan.changed for plan in plans):
        return "asink: your permission rules are out of date. Run asink sync --global in a terminal to update them."
    return None
