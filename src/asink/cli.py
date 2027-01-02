"""asink: write your AI coding agents once, in .asink/agents.toml, and copy them into the
format each coding tool reads."""

from __future__ import annotations

import argparse
import functools
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from dataclasses import replace
from pathlib import Path
from typing import Any, Callable, Collection, Iterable, Iterator

from . import __version__
from .entries import _check_hook_commands, _check_python, _hook_files, _hook_notice, _hook_problems, _python, _sync_hooks, _version_from, gate_notice, report_gates, review_codex, switched_off, sync_gates
from .hooks import ai_mark, approve, by_hand, hook_reply, own_terminal, run_hooks
from .importer import IMPORTED, Found, Original, added_text, check_same, find_agents, save_place, saved
from .mcp import report_servers, server_notice, sync_servers
from .packages import Unchanged, _own_rows, _say, add_package, update_packages
from .paths import (
    FORMATS, PACKAGES, READS_CLAUDE, SKILL_COPIES, TOOLS, Coded, _apply, _at, _check_way, _command, _contents, _copy_folders, _copy_path, _find_program,
    _from_home, _inside, _is_link, _message, _named, _read, _real, _short, _to_paste, _where, _whole, _windows_order, _write, check_version, error_line, escaped,
    find_root, formats_for, hook_files_for, is_home, leads_away, read_folders, shown,
)
from .permissions import permission_notice, report_permissions, sync_permissions
from .skills import SKILLS, make_changes, plan_skills, report_skills, watched_skills
from .source import (
    ASKS, CONFIG, DEFAULT, FILLS, FINGERPRINT_SLOT, GRANTS, LOCAL, LOCAL_SOURCE, LOCK, MARKER, MCP_ASKS, MOST_PROBLEMS, MOST_SAID, MOST_SOURCE, OWN_AGENT, OWN_NAME, SOURCE, Agent, Problems, Unenforced,
    _and, _block, _count, _header_in, _read_source, _string, _unmet, check_tools, generated, goes_to, left_out, load_about, load_agents,
    load_config, lock_text, loose_in, loose_lines, loose_problem, package_rel, package_text, parse_sections, problems_in, read_agents, read_lock, read_packages,
    refusal, refuse, text_sum, unless_used, unsettled, watched_packages,
)

GITIGNORE_HEADER = "# asink: local agents and their copies"
CONFIG_HEADER = """\
# asink settings. Run {init} to change them with checkboxes, or edit this file.
# tools: the tools that get a copy of each agent. Their names are in
# https://github.com/stevethetechguy/asink-cli/blob/main/docs/files.md
"""
STARTER = """\
# Your AI coding agents. asink copies each one into the format of each tool you
# chose. Add one like this, then run {sync}:
#
# [agents.reviewer]
# description = "Reviews code changes for bugs. Use after making edits."
# instructions = '''
# You review the current changes for bugs, missing tests and unclear names.
# Report what you find.
# '''
"""
# The most files and folders _check_reach looks at in each tool's folder of agents, since it runs in hooks.
MOST_ENTRIES = 10_000
PASSED_OVER = {".git", "node_modules", ".pi", "sync-backups"}  # the folders that pi-subagents looks for no agents in, by name
# A name YAML reads as text without quotes: not one that starts with a digit, as 123 or 2024-01-01 do,
# or a word YAML 1.1 or 1.2 reads as true, false or null.
PLAIN_NAME = re.compile(r"(?!(?:y|n|yes|no|on|off|true|false|null)\Z)[a-z][a-z0-9-]*")
# Programs that cmd.exe runs for the word asink: the extensions in Windows' PATHEXT, as it comes, .py and .pyw,
# which Python's installer can add to it, and .ps1. On Windows, those in your own PATHEXT too (_stand_ins).
STAND_INS = {
    f"asink{extension}"
    for extension in (".com", ".exe", ".bat", ".cmd", ".vbs", ".vbe", ".js", ".jse", ".wsf", ".wsh", ".msc", ".cpl", ".py", ".pyw", ".ps1")
}
MOST_TOLD = 3  # problems that a sync hook tells the AI about
# The exit code for a bug in asink, EX_SOFTWARE in sysexits.h. The others, which every 1.x keeps too: 0, all is well. 1, something needs you, and
# asink says what. 2, asink doesn't know the command or option, or you gave none. 130, Ctrl+C. No tool gets this one: asink sync --hook <event>
# exits with 0 whatever is wrong in your files, and asink hook with 0 or 2, in the form its tool reads.
BUG = 70
# Every file and folder asink may open in any project, but for the files in the copies' folders. _check_ways looks where each leads first. The
# folder and settings of a tool that's not among FIRST_TOOLS aren't here, since they're opened only if you chose the tool, and are checked just before.
PROJECT_PATHS = (
    SOURCE, LOCAL_SOURCE, CONFIG, IMPORTED, PACKAGES, LOCK, ".gitignore", ".agents", *(FORMATS[fmt].folder for fmt in formats_for(())), SKILLS, SKILL_COPIES, *hook_files_for(()),
)


# Writing each tool's format.


def _header(agent: Agent) -> str:
    source = f"the package {agent.package}. Edit it there or in {SOURCE}" if agent.package else f"{LOCAL_SOURCE if agent.local else SOURCE}. Edit that file"
    return f"# {MARKER} from {source} instead. Fingerprint: {FINGERPRINT_SLOT}"


def _fingerprinted(text: str) -> str:
    return text.replace(FINGERPRINT_SLOT, _fingerprint(text), 1)


def _fingerprint(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:12]


def edited_by_hand(text: str) -> bool:
    """Whether a copy no longer matches the fingerprint asink wrote into it, or has lost it. A
    copy with a merge conflict at its header doesn't count: nobody needs it kept, so it's rewritten."""
    found, conflict = _header_in(text)
    fingerprint = found["sum"]
    unsigned = text.replace(f"Fingerprint: {fingerprint}", f"Fingerprint: {FINGERPRINT_SLOT}", 1)
    return not conflict and _fingerprint(unsigned) != fingerprint


def render_markdown(fmt: str, agent: Agent) -> str:
    # A JSON string is also a valid YAML string, so quotes and colons are safe.
    name = agent.name if PLAIN_NAME.fullmatch(agent.name) else _string(agent.name)
    lines = ["---", _header(agent), f"name: {name}", f"description: {_string(agent.description)}", *FORMATS[fmt].fields]
    if agent.limited:
        lines += _limits(fmt, agent)
    given, model = agent.model.get(next(tool for tool, (_, formats, _) in TOOLS.items() if fmt in formats)), FORMATS[fmt].model
    if given is not None:
        model = given if fmt == "antigravity" else _string(given)  # Antigravity's models are plain words it reads as they are
    lines += [f"model: {model}"] if model is not None else []
    return "\n".join([*lines, "---"]) + "\n\n" + agent.instructions


def _limits(fmt: str, agent: Agent) -> list[str]:
    """The lines that hold an agent to its limits. plan() has checked the tool can enforce them."""
    if fmt in ("cursor", "grok"):
        return ["readonly: true"]
    grants = GRANTS[fmt]
    names = [name for word in ("read", *(agent.can or ())) for name in grants[word]]
    names += [grants["mcp"].format(server) for server in agent.mcp or ()]
    return [f"tools: {', '.join(names)}"] if fmt == "claude" else ["tools:", *(f"  - {name}" for name in names)]


def render_codex(agent: Agent) -> str:
    model = f"model = {_string(agent.model['codex'])}\n" if "codex" in agent.model else ""
    return (
        f"{_header(agent)}\n"
        f"name = {_string(agent.name)}\n"
        f"description = {_string(agent.description)}\n"
        f"{model}"
        f"developer_instructions = {_block(agent.instructions)}\n"
    )


# Syncing.


def _check_ways(root: Path) -> None:
    """_check_way for each of PROJECT_PATHS, before a command opens any."""
    for rel in PROJECT_PATHS:
        _check_way(root, rel)


def _check_set_up(root: Path) -> None:
    """An error before asink init, or in the wrong folder, for each command that needs it. With only one of these files gone, reading it says so."""
    _check_ways(root)
    if any(os.path.lexists(root / rel) for rel in (SOURCE, CONFIG)):
        return
    for rel in (SOURCE, CONFIG):
        _inside(root, rel)  # an error if a link or permissions hide it
    fix = "To set up every project at once, run asink init --global. For one project, run asink init in it." if is_home(root) else "Run asink init here, or go to the project where you did."
    raise ValueError(Coded(f"asink isn't set up in {_where(root)}. {fix}", "not-set-up"))


def plan(
    root: Path, tools: list[str] | None = None, files: dict[str, str | None] | None = None, agents: list[Agent] | None = None, originals: Collection[str] = (),
    skip: Collection[str] = (),
) -> dict[str, str | None]:
    """Every change to make, as each file's new text, or None to remove it: the files given, by init, or by
    asink add and update, then the .gitignore lines that keep local agents out of git, then the text of packages
    no longer in agents.toml, removed, then the copies, with the
    old ones removed, including those of tools no longer in config.toml, or in tools if given,
    or in an agent's tools. Only files asink generated are ever removed or overwritten, so agents
    you make in a tool's folder are left alone. A copy edited by hand is an error, never
    overwritten, and so is an agent's limit that a tool can't enforce, a symlink that gives two tools
    one file for different copies, and a change one takes out of the project, all before any is made.
    import gives the agents, before they're in agents.toml, and the originals, which are yours but can go, since it saves them first.
    update gives the packages to skip, whose agents and copies it hasn't come to yet."""
    _check_ways(root)
    _no_stand_ins(root)
    files = files or {}
    # next, so a project without asink's files hears about agents.toml, unless init is starting it
    agents = load_agents(root, files, skip) if agents is None else agents
    chosen, tools = tools is not None, load_config(root) if tools is None else tools
    refuse(_check_limits(root, agents, tools, chosen), Unenforced)
    home, wanted, limited, older = is_home(root), {}, {}, []  # the copies' text, the tool and agent of each one with limits, and where a tool may read another agent instead of which
    for agent in agents:
        for tool, fmt in [(tool, fmt) for tool in tools for fmt in TOOLS[tool][1]]:
            rel = _copy_path(root, fmt, agent.stem)
            # An agent's tools that aren't in config.toml are skipped, so dropping a tool removes all its copies.
            if goes_to(agent, tool):
                wanted[rel] = _fingerprinted(render_codex(agent) if fmt == "codex" else render_markdown(fmt, agent))
                if agent.limited:
                    limited[rel] = tool, agent.name
                older += [(tool, f"{folder}/{agent.name}.md", rel) for folder in read_folders(root, fmt)[1:] if folder not in FORMATS[fmt].others or home and FORMATS[fmt].others_win]
    current, used = {}, _copy_folders(root, tools)

    def skipped(folder: str, rel: str) -> bool:
        """Whether to skip rel, since it leads away in the folder of a tool you don't use. In the folder of a tool you do use, a link that leads out
        is an error, here or below."""
        if folder in used:
            _check_way(root, rel)
            return False
        return leads_away(root, rel)

    for folder in _copy_folders(root):
        if skipped(folder, folder):
            continue
        for path in sorted((root / folder).glob("[!.]*")):  # not names that start with a dot: no copy's does, and _write writes those first
            if not skipped(folder, rel := f"{folder}/{path.name}") and (folder in used or _old_copy(root, folder, path)):
                current[rel] = _read(path)
    writes = {rel: text for rel, text in wanted.items() if current.get(rel) != text}
    needed, folded = _check_links(root, wanted, agents), {rel.casefold(): rel for rel in wanted}

    def can_go(rel: str) -> bool:
        """Whether a file no longer wanted can go: not if a symlink makes it the only file of a copy that is
        wanted, unless it's that copy under a name that differs only in case, which is how it gets renamed."""
        if needed.isdisjoint(_hops(root / rel)[:1]):
            return True
        copy = root / folded.get(rel.casefold(), "")
        return copy != root and os.path.lexists(copy) and os.path.samestat(copy.lstat(), (root / rel).lstat())

    stale = [rel for rel, text in current.items() if rel not in wanted and (generated(text) and _header_in(text)[0]["package"] not in skip or rel in originals) and can_go(rel)]
    changes = dict(files)
    # The .gitignore lines go before the copies, so git never sees a local agent's. init adds them before there is one.
    if not home and (root / LOCAL_SOURCE).is_file() and (ignored := ignore_local(root, tools)):
        changes[".gitignore"] = ignored
    changes |= _old_packages(root, files) | writes | dict.fromkeys(stale) | plan_skills(root, tools)
    for rel in changes:
        _inside(root, rel)
    _check_reach(root, tools, limited, stale, [agent.name for agent in agents if agent.limited])
    # Names that differ only in case, such as Reviewer.md and reviewer.md, or Weiß.md and weiss.md, are one
    # file on macOS, which folds case as Unicode does, and the first two on Windows, so they count as one everywhere.
    # None: removed as it was read, as by a hook running at the same time, so not yours
    theirs = [rel for rel, text in current.items() if rel.casefold() in folded and text is not None and not generated(text) and rel not in originals]
    if theirs:  # such as your own agent with the same name, or a copy whose header was lost
        one = len(theirs) == 1
        packages = [f"{package} without {_and(names)}" for package, (_, names) in _by_package(agents, theirs).items() if package]
        raise ValueError(Coded(
            f"{', '.join(map(_named, theirs))} {'has' if one else 'have'} no asink header, so asink won't overwrite {'it' if one else 'them'}. "
            + (f"Move or delete {'it' if one else 'them'}, then run {_command(root, 'import')} again." if originals else  # the agent may not be in agents.toml yet
               f"Move {'the file' if one else 'those files'} out, or take {_and(packages)}." if packages else
               f"Rename the agent in {SOURCE}, take it out of there, or move {'the file' if one else 'those files'} out, then run {_command(root, 'sync')}."),
            "not-asinks", places=_places(agents, theirs),
        ))
    refuse(_check_older(root, older, wanted, needed, f"{_command(root, 'import')} again" if originals else _command(root, "sync")))
    edited = [rel for rel in [*writes, *stale] if generated(current.get(rel)) and edited_by_hand(current[rel])]
    if edited:
        raise Problems([*_say_edited(root, edited, agents, files)])
    return changes


def _old_copy(root: Path, folder: str, path: Path) -> bool:
    """Whether a file in the folder of a tool you don't use is a copy that asink wrote for that tool, and nobody changed. You may have put another
    tool's copy there yourself, before asink knew this one, and that's yours."""
    try:
        text = _read(path)
    except OSError:  # one you can't read stops nothing
        return False
    [fields] = [form.fields for form in FORMATS.values() if _at(root, form.folder) == folder]
    known = {line for form in FORMATS.values() for line in form.fields}  # all of them, since Kilo Code's copy has OpenCode's line too
    return generated(text) and not edited_by_hand(text) and {*fields} == known & {*text.partition("\n---\n")[0].split("\n")}


def _check_older(root: Path, older: list[tuple[str, str, str]], wanted: Collection[str], needed: set[tuple[int, int, str]], again: str) -> Iterator[str]:
    """What to do about each file that a tool may read in its older folder instead of asink's copy: one that's there, or that will be once
    asink has written the copy a link there leads to. Not if it's the same file as asink's copy, since a link makes the two folders one."""

    @functools.cache
    def absent(folder: str) -> bool:
        """Whether a folder isn't there, and won't be once asink has written: no link is on the way to it, and no copy goes there. So most need only one
        look, not one for each agent."""
        _check_way(root, folder)
        if os.path.lexists(root / folder) or any(_is_link(root / above) for above in Path(folder).parents):
            return False
        device, inode, rest = _place(root / folder)
        return not any(place[:2] == (device, inode) and place[2].startswith(f"{rest}/") for place in needed)  # through a link on the way to another tool's copies

    for tool, rel, copy in older:
        if absent(rel.rpartition("/")[0]):
            continue
        _check_way(root, rel)
        hops = _hops(root / rel)
        if hops[-1:] == _hops(root / copy)[-1:] or not os.path.lexists(root / rel) and needed.isdisjoint(hops):
            continue
        link = next((step for step in (rel.rpartition("/")[0], rel) if _is_link(root / step)), None)
        if not link and not needed.isdisjoint(hops[-1:]):  # another tool's copy, through a link above the folder, such as .kilocode to .claude
            theirs = next((other for other in wanted if _hops(root / other)[-1:] == hops[-1:]), rel)  # or a link in that tool's folder, such as .claude to .kilocode
            link = next((step for way in (rel, theirs) for step in reversed(_links_on(root, way)) if step not in _links_on(root, copy)), None)
        fix = f"Remove the link {_named(link)}" if link else "Move the file out"
        kind = "another folder of agents" if any(rel.rpartition("/")[0] in FORMATS[fmt].others for fmt in TOOLS[tool][1]) else "its older folder"
        yield Coded(f"{TOOLS[tool][0]} may read {_named(rel)}, in {kind}, instead of asink's copy of that agent. {fix}, then run {again}.", "file-hides-copy", rel, Path(rel).stem)


def _places(agents: list[Agent], rels: Iterable[str]) -> list[tuple[str, str | None]]:
    """Each of these copies, with the name of its agent, or None if that's gone."""
    known = {agent.stem: agent.name for agent in agents}
    return [(rel, known.get(Path(rel).stem.casefold())) for rel in rels]


def _by_package(agents: list[Agent], rels: list[str]) -> dict[str, tuple[list[str], list[str]]]:
    """These files, by the package that has the agent each is a copy of, or "" for your own, or one that's gone: the files, and the agents' names."""
    known, found = {agent.stem: agent for agent in agents}, {}
    for rel in rels:
        agent = known.get(Path(rel).stem.casefold())
        files, names = found.setdefault(agent.package if agent else "", ([], []))
        files.append(rel)
        names += [agent.name] if agent and agent.name not in names else []
    return found


def _say_edited(root: Path, edited: list[str], agents: list[Agent], new: dict[str, str | None]) -> Iterator[str]:
    """What to do about copies edited by hand: for those of your own agents, then for each package's."""
    origins = {package.name: package.origin for package in read_packages(root, new)}
    for package, (rels, names) in sorted(_by_package(agents, edited).items()):
        one = len(rels) == 1
        them, copies = ("it", "the copy") if one else ("them", "those copies")
        start = f"{', '.join(map(_named, rels))} {'was' if one else 'were'} edited after asink wrote {them}."
        keep = f"To keep the change{'' if one else 's'}, make {them} in"
        # The fingerprint doesn't say who edited it: you, a teammate, an AI or a formatter.
        if not package:
            sources = dict.fromkeys(LOCAL_SOURCE if Path(rel).stem.endswith(LOCAL) and not is_home(root) else SOURCE for rel in rels)
            yield Coded(f"{start} {keep} {' and '.join(sources)}. Then delete {copies} and run {_command(root, 'sync')}.", "edited-by-hand", places=_places(agents, rels))
            continue
        yield Coded(
            f"{start} {"It's" if one else "They're"} from the package {package}. {keep} {replace(origins[package], rev='').short()}, delete {copies} and run {_command(root, 'update')}. "
            f"If that package isn't yours, make {f'{names[0]} your own agent' if len(names) == 1 else 'them your own agents'}: {OWN_AGENT}",
            "edited-by-hand", places=_places(agents, rels),
        )


def _old_packages(root: Path, new: dict[str, str | None]) -> dict[str, str | None]:
    """The changes that take out the text of each package that's in the lock but not in agents.toml, and its entry there. An error if
    that text isn't as asink copied it, since it may be your work."""
    lock, packages = read_lock(root, new), {package.name for package in read_packages(root, new)}
    changes, old = {}, lock.keys() - packages
    for name in sorted(old):
        if (text := package_text(root, name)) is not None:
            if text_sum(text) != lock[name].sum:
                raise ValueError(Coded(f"{package_rel(name)} isn't as asink copied it, so asink won't remove it. Move it out or delete it, then run {_command(root, 'sync')}.", "edited-by-hand", package_rel(name)))
            changes[package_rel(name)] = None
    return changes | {LOCK: lock_text({name: entry for name, entry in lock.items() if name in packages})} if old else {}


def _check_limits(root: Path, agents: list[Agent], tools: list[str], chosen: bool) -> Iterator[str]:
    """A problem for each agent that goes to a tool that can't enforce its limits, since its copy there would look
    limited but not be, and for each tool that can't have it (refusal). It names every such tool, and how to fix it. chosen is
    whether asink init gave the tools."""
    needs_yes = unsettled(agents, tools)
    for agent in agents:
        if agent.name in needs_yes:
            yield loose_problem(root, agent, loose_in(agent, tools), needs_yes[agent.name], chosen)
            continue
        # Each tool in config.toml the agent goes to, with what it asks that the tool can't do.
        unmet = {tool: asks for tool in dict.fromkeys(tools) if goes_to(agent, tool) and (asks := _unmet(tool, agent))}
        rest = [tool for tool in dict.fromkeys(agent.tools or tools) if not _unmet(tool, agent) and not refusal(tool, agent)]
        yield from (_refused(agent, tool, why, rest) for tool in dict.fromkeys(tools) if goes_to(agent, tool) and (why := refusal(tool, agent)))
        if not unmet:
            continue
        reasons = [f"{TOOLS[tool][0]} can't {ASKS[asks[0]][1].format(one='one' if i else 'an agent')}" for i, (tool, asks) in enumerate(unmet.items())]
        reason = ", and ".join(filter(None, [", ".join(reasons[:-1]), reasons[-1]]))
        only_mcp = all(ask in MCP_ASKS for asks in unmet.values() for ask in asks)  # so its other limits can stay
        servers = f"mcp = {json.dumps(agent.mcp)}"
        if only_mcp:
            limit, drop = f"have {servers}", f"delete the mcp line, so {agent.name} can't use those servers in any tool"
        else:
            limit = "be readonly" if agent.readonly else f"be held to can = {json.dumps(agent.written)}"
            limit += f" with {servers}" if agent.mcp else ""
            line = "readonly" if agent.readonly else "can"
            lines = f"{line} line" if agent.mcp is None else f"{line} and mcp lines"  # mcp needs one of them
            drop = f"delete the {lines}, which removes all of {agent.name}'s limits"
        own = not agent.package  # or you can't loosen its limits, only choose where it goes
        if not own:
            drop = f"list the agents you want in [packages.{agent.package}]'s agents, without {agent.name}"
        fixes = [f"leave {'it' if len(unmet) == 1 else 'them'} out with tools = {json.dumps(rest)}"] if rest else []
        if own and unmet.get("grok-build") == ["no web"]:  # so with the web, it could enforce the rest
            fixes.append(f"to keep Grok Build, use can = {json.dumps([*agent.written, 'web'])}, which allows the web in every tool")
        if own and (only := [tool for tool, asks in unmet.items() if asks == ["agents"]]):  # so without it, these could enforce the rest
            keep = f"to keep {' and '.join(TOOLS[tool][0] for tool in only)}, " if len(only) < len(unmet) else ""
            fixes.append(f'{keep}take "agents" out of can')
        fix = ", or ".join([*fixes, drop]) if len(fixes) < 2 else f"{fixes[0]}. Or {fixes[1]}. Or {drop}"  # last, as it keeps no limit
        if (readers := [tool for tool in READS_CLAUDE if tool in unmet]) and "claude-code" in rest and "claude-code" in tools:
            without = "their own copies" if len(readers) > 1 else "its own copy"
            fix += f". Without {without}, {_and([TOOLS[tool][0] for tool in readers])} can still load {agent.name}'s Claude Code copy, without {'any of' if readers == ['goose'] else 'all'} its limits"
        yield Coded(f"{LOCAL_SOURCE if agent.local else SOURCE}: [agents.{agent.name}]: {reason}, so {agent.name} can't {limit} there. {fix[0].upper()}{fix[1:]}.", "limit-unenforced", LOCAL_SOURCE if agent.local else SOURCE, agent.name, "mcp" if only_mcp else "readonly" if agent.readonly else "can")


def _refused(agent: Agent, tool: str, why: str, rest: list[str]) -> str:
    """What's wrong with an agent that a tool can't have, from refusal, and how to fix it. rest is the tools that can have it."""
    name = TOOLS[tool][0]
    loads = f"get {agent.name}'s instructions as they are" if why == FILLS else f"load {agent.name}"
    problem = f"{agent.name} is the name of an agent of {name}'s own" if why == OWN_NAME else f"{name} {why}, so {'yours would take its place' if why == DEFAULT else f"it wouldn't {loads}"}"
    change = "write that with a space after the {, as in { env:NAME}" if why == FILLS else "give it longer instructions" if "instructions" in why else "rename it"
    fixes = [] if agent.package else [change]  # you can't change a package's, only choose where it goes
    fixes += [f"leave {name} out with tools = {json.dumps(rest)}"] if rest else []
    fix = ", or ".join(fixes) or f"list the agents you want in [packages.{agent.package}]'s agents, without {agent.name}"
    source = LOCAL_SOURCE if agent.local else SOURCE
    return Coded(f"{source}: [agents.{agent.name}]: {problem}. {fix[0].upper()}{fix[1:]}.", "agent-refused", source, agent.name)


def _check_links(root: Path, wanted: dict[str, str], agents: list[Agent]) -> set[tuple[int, int, str]]:
    """An error if symlinks lead two copies that differ to one file, where each would replace the other.
    Returns each place a wanted copy's path goes through (_hops), where nothing may be removed."""
    needed, found = set(), {}
    for rel, text in wanted.items():
        if not (hops := _hops(root / rel)):
            continue
        needed.update(hops)
        other = found.setdefault(_folded(hops[-1]), rel)
        if wanted[other] != text:
            raise ValueError(Coded(
                f"{_named(other)} and {_named(rel)} lead to the same file{_joined(root, rel, other)}, but each needs a copy of its own. "
                f"Remove the link, then run {_command(root, 'sync')}.",
                "file-shared", places=_places(agents, [other, rel]),
            ))
    return needed


def _check_reach(root: Path, tools: list[str], limited: dict[str, tuple[str, str]], stale: list[str], agents: list[str]) -> None:
    """An error if a tool would find another tool's copy of an agent with limits, since it may ignore them:
    if its folder of agents, or anywhere a symlink in that folder leads, is or holds where the copy goes.
    Links are followed as a tool would, each folder once, and one that leads nowhere yet counts too.
    Also if a tool would find an old copy of such an agent below its folder, as one a link put there leaves once
    the link is gone. Only one asink wrote, by its header, and won't remove now, as it does those in stale."""
    holds: dict[tuple[int, int, str], list[tuple[str, Path, Path]]] = {}  # the copies in each place, where each is, and that place's path
    place_of = functools.cache(lambda path: _folded(_place(path)))  # since most copies share their folders
    for rel in limited:
        try:
            copy = _real(root / rel)
        except OSError:  # a loop, which is no copy
            continue
        for above in (copy, *copy.parents):
            holds.setdefault(place_of(above), []).append((rel, copy, above))
    names = {f"{agent}{suffix}.md": agent for agent in agents for suffix in ("", LOCAL)}
    known = {*holds, *(_folded(hops[0]) for rel in stale if (hops := _hops(root / rel)))}
    formats = [(tool, fmt) for tool in dict.fromkeys(tools) for fmt in TOOLS[tool][1] if agents and fmt != "codex"]  # which reads only TOML
    for tool, fmt, folder in [(tool, fmt, Path(folder)) for tool, fmt in formats for folder in read_folders(root, fmt)]:
        written, deep = Path(_at(root, FORMATS[fmt].folder)), FORMATS[fmt].subfolders  # where asink's own copies are, which it keeps up to date
        seen, entries, todo = set(), 0, [folder]
        while todo:
            path = todo.pop()  # as the tool reaches it, from root
            try:
                if _passed_over(root, fmt, folder, path):
                    continue
                _check_way(root, path)
                real = _real(root / path)
                place = place_of(real)
                for rel, copy, above in holds.get(place, ()):
                    owner, agent = limited[rel]
                    found = path / copy.relative_to(above)
                    if owner == "claude-code" and tool in READS_CLAUDE and folder != written:  # which it reads anyway, as loose_in says
                        continue
                    if owner != tool and (deep or found.parent == folder) and not any(_passed_over(root, fmt, folder, step) for step in (found, *found.parents)):
                        found = found.as_posix()
                        raise ValueError(Coded(
                            f"{TOOLS[tool][0]} would read {TOOLS[owner][0]}'s copy of {agent}, {_named(rel)}, as {_named(found)}{_joined(root, found, rel)}, "
                            f"and may ignore its limits. Remove the link, then run {_command(root, 'sync')}.",
                            "limit-may-be-ignored", found, agent,
                        ))
                agent = names.get(real.name.casefold())
                if agent and path.parent != written and place not in known and generated(_read(real)):
                    # The first link below the tool's folder. Never one above it, such as ~/.claude to your dotfiles, which holds far more, unless
                    # it leads to another project, whose copy this is.
                    below = [step for step in (*reversed(path.parents), path) if step != written and step.is_relative_to(folder)]
                    link = next((step for step in below if (root / step).is_symlink() or (root / step).is_junction()), None)
                    if not link and leads_away(root, path.as_posix()):
                        link = next((Path(step) for step in _links_on(root, path.as_posix())), None)
                    # Through a link, it may be another project's, which still updates it, so it's not for you to delete.
                    origin = f"elsewhere, through the link {_named(link.as_posix())}" if link else "but no longer updates"
                    raise ValueError(Coded(
                        f"{TOOLS[tool][0]} would read {_named(path.as_posix())}, a copy of {agent} that asink wrote {origin}, "
                        f"which may not have its limits. {'Remove the link' if link else 'Delete it'}, then run {_command(root, 'sync')}.",
                        "limit-may-be-ignored", path.as_posix(), agent,
                    ))
                if place in seen or not real.is_dir() or not deep and path != folder:
                    continue
                seen.add(place)
                with os.scandir(real) as inside:
                    for entry in inside:
                        entries += 1
                        if entries > MOST_ENTRIES:
                            break
                        if entry.is_symlink() or entry.is_junction() or entry.is_dir() or entry.name.casefold() in names:
                            todo.append(path / entry.name)
            except OSError:  # a loop, or a folder you can't read, and nor can the tool
                continue
            if entries > MOST_ENTRIES:
                if all(owner == tool for owner, _ in limited.values()):  # no other tool's copy to find, so your own files never stop a sync
                    break
                raise ValueError(Coded(
                    f"{_named(folder.as_posix())} holds, or links to, more than {MOST_ENTRIES:,} files and folders, too many for asink to check that no link there "
                    f"leads to another tool's copy of an agent with limits. Move some of them out, or remove a link in it that leads to so many, then run {_command(root, 'sync')}.",
                    "too-many", folder.as_posix(),
                ))


def _passed_over(root: Path, fmt: str, folder: Path, path: Path) -> bool:
    """Whether path is a folder below folder where Pi's extensions look for no agents: .agents/skills/, one in PASSED_OVER, or a repository
    or project of its own. asink looks in none either, since the files there may be someone else's."""
    if not (FORMATS[fmt].others and FORMATS[fmt].subfolders) or path == folder or not path.is_relative_to(folder):
        return False
    if path.name in PASSED_OVER or path.as_posix().lower() == SKILLS:
        return True
    for name in (".git", ".pi", ".agents"):
        _check_way(root, path / name)
    return os.path.exists(root / path / ".git") or any(os.path.isdir(root / path / name) for name in (".pi", ".agents"))


def _place(path: Path) -> tuple[int, int, str]:
    """Where a path with no symlinks in it is: the nearest folder that exists, by its device and inode, and the rest of
    the path from there. Not a file's own inode, since hard links share one, and a copy is always written as a new file."""
    folder, rest = path, ""
    while not folder.is_dir():
        folder, rest = folder.parent, f"{folder.name}/{rest}" if rest else folder.name
    return folder.stat().st_dev, folder.stat().st_ino, rest


def _folded(place: tuple[int, int, str]) -> tuple[int, int, str]:
    """place, the same for names that differ only in case, which are one file on macOS and Windows."""
    return *place[:2], place[2].casefold()


def _hops(path: Path) -> list[tuple[int, int, str]]:
    """Each place (_place) path leads through: where it is, then where each symlink there leads, up to the file itself.
    Empty for links that can't be followed, such as a loop: plan() refuses to change a file there."""
    hops = []
    try:
        _real(path)  # first, so a loop is an error here, not below
        while True:
            hops.append(_place(_real(path.parent) / path.name))
            if not path.is_symlink():
                return hops
            path = _real(path.parent) / _windows_order(os.readlink(path))  # from where the link is, as its folder may be linked too
    except OSError:
        return []


def _joined(root: Path, one: str, other: str) -> str:
    """For an error: the link to remove, so that two paths no longer lead to one file. Never one both follow. The first at or
    below a tool's folder of agents, if there is one, since a link above it, such as ~/.claude to your dotfiles, holds all of a
    tool's settings. Or else the last on the path that follows more of them, which is the one that joins the two."""
    first, second = _links_on(root, one), _links_on(root, other)
    ends = [{link: inner for link, inner in links.items() if link not in others} for links, others in ((first, second), (second, first))]
    inner = [link for links in ends for link, inner in links.items() if inner]
    outer = [*max(ends, key=len)]
    return f", through the link {_named(inner[0] if inner else outer[-1])}" if inner or outer else ""


def _links_on(root: Path, rel: str) -> dict[str, bool]:
    """Each symlink, or on Windows, junction, followed on the way to rel, in order, as a path from root, and whether
    it's at or below the folder of agents rel is in, rather than on the way there."""
    above = next(len(Path(folder).parts) for fmt in FORMATS for folder in read_folders(root, fmt) if Path(rel).is_relative_to(folder)) - 1
    root, home = _real(root), is_home(root)
    place, links = root, {}
    parts = [*reversed([(part, index >= above) for index, part in enumerate(Path(rel).parts)])]
    while parts and len(links) < 100:
        part, inner = parts.pop()
        if part == "..":
            place = place.parent
            continue
        place /= part
        if place.is_symlink() or place.is_junction():
            link = place.relative_to(root).as_posix() if place.is_relative_to(root) else _from_home(place)
            if home and not link.startswith("."):  # shown() writes ~/ only before a path that starts with a dot
                link = _from_home(place)
            links.setdefault(link, inner)
            target = Path(_windows_order(os.readlink(place).removeprefix("\\\\?\\")))  # which Windows puts before a whole path
            place = Path(target.anchor) if target.is_absolute() else place.parent
            parts += [(part, inner) for part in reversed(target.parts[1:] if target.is_absolute() else target.parts)]
    return links


def _no_stand_ins(root: Path) -> None:
    """An error if the project's folder, its .asink/ or its .agents/ holds a program named asink, such
    as asink.cmd, which a cloned repo could leave there. On Windows, cmd.exe, which Antigravity runs hooks
    through, and Codex and Qwen Code may, runs one in the current folder before the asink on your PATH. Its name
    counts in any case, as Windows' does. This finds one, as in CI, but can't stop cmd.exe running it first."""
    if is_home(root):
        return
    found, names = [], _stand_ins()
    for folder in ("", ".asink/", ".agents/"):
        try:
            for name in sorted(path.name for path in (root / folder).iterdir() if path.name.casefold() in names):
                _check_way(root, f"{folder}{name}")
                found += [f"{folder}{name}"] if (root / folder / name).is_file() else []
        except OSError:  # no such folder
            pass
    if found:
        one = len(found) == 1
        raise ValueError(Coded(
            f"{', '.join(map(_named, found))} {'is' if one else 'are'} in the project. On Windows, cmd.exe, which Antigravity runs hooks through, and Codex and Qwen Code may, "
            f"runs a program named asink from the current folder before the asink on your PATH, so {'it' if one else 'they'} could run in asink's place. "
            f"Rename or delete {'it' if one else 'them'}, then run {_command(root, 'sync')}.",
            "stand-in-program", places=[(rel, None) for rel in found],
        ))


def _stand_ins(windows: bool = os.name == "nt") -> set[str]:
    """STAND_INS, and on Windows, asink with each extension in your PATHEXT, which cmd.exe reads."""
    extensions = os.environ.get("PATHEXT", "").split(";") if windows else []
    return STAND_INS | {f"asink{extension}".casefold() for extension in extensions if extension}


def sync(root: Path) -> list[str]:
    return make_changes(root, plan(root))


def check(root: Path) -> list[str]:
    changes = plan(root)
    copied = {_copy_path(root, fmt, agent.stem): agent.name for agent in load_agents(root) for fmt in FORMATS}
    return [
        Coded(f"should be removed: {_named(rel)}", "should-be-removed", rel, copied.get(rel)) if text is None else
        Coded(f"out of date: {_named(rel)}", "out-of-date", rel, copied.get(rel)) for rel, text in changes.items()
    ]


def _unused(root: Path) -> bool:
    """Whether there's nothing for asink to share yet: no agents, and no section for skills, MCP servers, hooks or permissions."""
    return not load_agents(root) and parse_sections(_read_source(root, SOURCE) or "", SOURCE).keys() <= {"agents"}


def in_sync(root: Path) -> str:
    """What asink sync says when it had nothing to change."""
    if _unused(root):
        return f"No agents yet. Add one to {SOURCE}, then run {_command(root, 'sync')}."
    agents = load_agents(root)
    return f"Already in sync{f': {_count(agents, 'agent')}' if agents else ''}."


def report(root: Path) -> tuple[list[str], bool]:
    """What asink check prints: a line for each of asink's files, then the copies, and whether
    all is well. Each file is checked on its own, so you see every problem at once."""
    def ready(lines: list[str]) -> list[str]:
        return [shown(line, root) for line in lines]

    def errors(error: Exception, file: str | None = None) -> list[str]:
        return [error_line(problem, "other", file) for problem in problems_in(error)]

    def status(file: str, describe: Callable[[], str]) -> list[str]:
        try:
            return [f"ok     {file}: {describe()}"]
        except (OSError, ValueError) as error:
            return errors(error, file)

    lines = []
    try:
        _check_set_up(root)
    except ValueError as error:
        return ready(errors(error)), False
    try:
        _no_stand_ins(root)  # whether or not asink's files are fine, since it's about what a hook runs
    except ValueError as error:
        lines += errors(error)
    lines += status(SOURCE, lambda: _count(read_agents(root), "agent"))
    if (root / LOCAL_SOURCE).is_file() and not is_home(root):
        lines += status(LOCAL_SOURCE, lambda: _count(read_agents(root, local=True), "local agent"))
    lines += status(CONFIG, lambda: ", ".join(load_config(root)))
    if not any(line.startswith("error") for line in lines):
        lines += report_skills(root, load_config(root))
    if any(line.startswith("error") for line in lines):
        return ready([*lines, "       The copies are checked once the errors above are fixed."]), False
    try:
        problems, every = check(root), load_agents(root)
    except (OSError, ValueError) as error:
        return ready([*lines, *errors(error)]), False
    agents = [agent for agent in every if agent.package]
    for name in dict.fromkeys(agent.package for agent in agents):
        lines.append(f"ok     {package_rel(name)}: {_count([agent for agent in agents if agent.package == name], 'agent')}")
    lines += [f"note   {line}" for line in left_out(agents, load_config(root))]
    lines += [f"note   {line} {unless_used(root, loose)}" for loose, line in loose_lines(every, load_config(root)).items()]
    lines += [f"note   {agent.name} can use {', '.join(agent.servers)}, since {SOURCE} says so. {agent.package} doesn't." for agent in agents if agent.servers]
    hooks = _hook_problems(root) if is_home(root) else []
    servers, servers_ok = report_servers(root) if is_home(root) else ([], True)
    gates, gates_ok = report_gates(root) if is_home(root) else ([], True)
    permissions, permissions_ok = report_permissions(root) if is_home(root) else ([], True)
    if problems:
        copies = [*(error_line(problem, "out-of-date") for problem in problems), f"       Run {_command(root, 'sync')} to update them."]
    else:
        copies = ["ok     The copies in each tool's folder are up to date."]
    return ready([*lines, *copies, *hooks]) + gates + ready(servers) + permissions, not problems and not hooks and gates_ok and servers_ok and permissions_ok


def _could_read(root: Path) -> list[Agent]:
    """The agents asink could read: all of them, or else your own in each file with nothing wrong in it. No agents if asink may not open the files."""
    try:
        _check_set_up(root)
    except (OSError, ValueError):
        return []
    try:
        return load_agents(root)
    except (OSError, ValueError):
        pass
    agents = []
    for local in (False,) if is_home(root) else (False, True):
        try:
            agents += read_agents(root, local)
        except (OSError, ValueError):
            continue
    return agents


def as_json(root: Path | None, lines: list[str], ok: bool) -> str:
    """What asink check --json prints, from the lines report() gives. root is None if asink couldn't tell which project it's in."""
    def placed(file: str | None) -> str | None:
        """A problem's file, from root if it's in there, as most are."""
        path = Path(file or "")
        if root and path.is_absolute():
            return path.relative_to(root).as_posix() if path.is_relative_to(root) else _from_home(path)
        return file.removeprefix("~/") if file and root and is_home(root) else file

    problems = [
        {"code": line.code, "file": placed(file), "agent": agent, "field": line.field, "message": line.removeprefix("error  ")}
        for line in lines if isinstance(line, Coded) for file, agent in line.places
    ]
    agents = [
        {
            "name": agent.name, "description": agent.description, "instructions": agent.instructions, "local": agent.local, "package": agent.package or None,
            "readonly": agent.readonly, "can": agent.can, "mcp": agent.mcp, "model": agent.model, "tools": agent.tools or None,
        }
        for agent in (_could_read(root) if root else [])
    ]
    return json.dumps({"ok": ok, "root": root and _from_home(root), "problems": problems, "agents": agents}, indent=2)  # in ASCII, so nothing in it reaches your terminal


def watch(root: Path, interval: float = 0.5, should_stop: Callable[[], bool] = lambda: False) -> None:
    """Sync whenever .asink/agents.toml, .asink/agents.local.toml, a package's text or, with [skills], a skill changes. Errors are printed, and the next save retries."""
    last = None
    while not should_stop():
        try:
            # Compare contents, not timestamps: Windows updates a file's timestamp only
            # every ~16 ms, so a second quick save can keep the same one.
            try:
                _check_ways(root)  # each time, as a git pull can add a link
                current = [_read(root / name) for name in (SOURCE, LOCAL_SOURCE)] + [watched_skills(root), watched_packages(root)]
            except ValueError as error:
                current = str(error)  # which sync gives below, once, not on every turn
            if current != last:
                last = current
                for change in sync(root):
                    print(f"{time.strftime('%H:%M:%S')} {shown(change, root)}", flush=True)
        except (OSError, ValueError) as error:
            for problem in problems_in(error):
                print(f"{time.strftime('%H:%M:%S')} asink: {shown(problem, root)}", file=sys.stderr, flush=True)
        time.sleep(interval)


def ignore_local(root: Path, tools: Collection[str]) -> str | None:
    """.gitignore with the lines that keep .asink/agents.local.toml and its copies out of git
    added, or None if none are missing. Everything else in it is kept as it is, byte for byte,
    and the lines end as yours do."""
    path = root / ".gitignore"
    # surrogateescape: bytes that aren't UTF-8 are written back as they were.
    text = path.read_bytes().decode("utf-8", "surrogateescape") if path.is_file() else ""
    newline = "\r\n" if "\r\n" in text else "\n"
    lines = [f"/{LOCAL_SOURCE}", *(f"/{FORMATS[fmt].folder}/*{LOCAL}{FORMATS[fmt].suffix}" for fmt in formats_for(tools))]
    missing = [line for line in lines if line not in text.splitlines()]
    if not missing:
        return None
    gap = "" if not text else newline if text.endswith("\n") else newline * 2
    return text + gap + newline.join([GITIGNORE_HEADER, *missing]) + newline


# Installing hooks.


def _checkboxes(question: str, choices: list[tuple[str, object, bool]], needs: str | None = None, one_by_one: bool = False) -> list:
    """The values you check, from the choices, each a line, its value and whether it starts checked. needs is what to say if you
    check none. one_by_one turns off questionary's keys that check every box, a, and swap them all, i."""
    import questionary  # only here, so sync and the hooks don't spend time loading it
    from questionary.prompts import common

    # questionary has no option for its marks, so draw [x] and [ ] instead of ● and ○.
    common.INDICATOR_SELECTED, common.INDICATOR_UNSELECTED = "[x]", "[ ]"
    asked = questionary.checkbox(
        question,
        choices=[questionary.Choice(line, value=value, checked=checked) for line, value, checked in choices],
        instruction="(space to check, enter to confirm)",
        validate=lambda chosen: bool(chosen) or needs or True,
        style=questionary.Style([("selected", "noreverse"), ("highlighted", "noreverse")]),  # only the mark changes
    )
    for key in "ai" if one_by_one else "":
        asked.application.key_bindings.remove(key)
    chosen = asked.ask(kbi_msg="Cancelled. Nothing changed.")  # both commands ask before they change anything
    if chosen is None:  # Ctrl+C
        raise KeyboardInterrupt
    return chosen


def _choose(question: str, choices: list[tuple[str, Any, bool]]) -> list:
    """The agents you check. The checkboxes cut a line at the terminal's edge, which could hide what an agent can do, so it's put on several."""
    columns = max(shutil.get_terminal_size().columns - 8, 20)
    return _checkboxes(question, [(_on_rows(line, columns), one, checked) for line, one, checked in choices], one_by_one=True)


def ask_tools(current: list[str]) -> list[str]:
    """Checkboxes for the tools, with the current ones checked."""
    return _checkboxes("Which tools do you use?", [(name, tool, tool in current) for tool, (name, _, _) in TOOLS.items()], "Choose at least one tool.")


def _chosen(root: Path) -> list[str]:
    """The tools in config.toml, or none if there's no such file yet, or it's broken and init --tools replaces it."""
    try:
        return load_config(root)
    except (OSError, ValueError):
        return []


def init(root: Path, tools: list[str] | None = None) -> list[str]:
    """Save the tools in config.toml, and add a sync hook to each one's settings, keeping
    everything else in them. A tool that was dropped loses asink's hook. Every file is worked out
    and checked before any is changed, so a broken one stops init with nothing half done."""
    tools = check_tools(tools, "--tools") if tools is not None else load_config(root, missing_ok=True)
    if is_home(root):
        _check_python()
        _check_hook_commands(root, tools)
    _check_ways(root)
    files: dict[str, str | None] = {}  # each file init changes, and its new text, or None to remove it
    config = CONFIG_HEADER.format(init=_command(root, "init")) + f"tools = [{', '.join(json.dumps(tool) for tool in tools)}]\n"
    if about := load_about(root):
        config += "\n[package]\n" + "".join(f"{key} = {_string(value)}\n" for key, value in about.items())
    if _read(root / CONFIG) != config:
        files[CONFIG] = config
    files |= {rel: text for rel, (text, _) in _hook_files(root, tools, _chosen(root)).items()}
    if not (root / SOURCE).exists():
        files[SOURCE] = STARTER.format(sync=_command(root, "sync"))  # which has no agents
    if not is_home(root) and (ignored := ignore_local(root, tools)):
        files[".gitignore"] = ignored
    # With the .gitignore lines and the copies, all checked, so a problem stops init before it changes any file.
    return make_changes(root, plan(root, tools, files))


def tool_notes(root: Path, before: list[str]) -> list[str]:
    """For each tool you've just chosen that can't run asink in a hook, when its copies update, for Pi and Hermes, what else they need, for Qwen Code in a
    project, that it asks you about the hook first, and for Grok Build and Goose, the agents whose limits they may ignore. before is the tools you had."""
    tools = load_config(root)
    others = "when another of your tools does, or " if any(TOOLS[tool][2] for tool in tools) else ""
    notes = [
        f"note: {TOOLS[tool][0]} can't run asink by itself. Its copies update {others}when you run {_command(root, 'sync')}. {_command(root, 'watch')} does it as you edit."
        for tool in tools if tool not in before and not TOOLS[tool][2]
    ]
    if "pi" in tools and "pi" not in before:
        notes.append("note: Pi has no agents of its own. It uses asink's copies only with an extension that adds agents, such as pi-subagents.")
    if "hermes" in tools and "hermes" not in before:
        trust = "" if is_home(root) else ", and hermes skills trust in this project"
        notes.append(f"note: Hermes uses asink's copies only with asink's plugin for it. Run hermes plugins install {HERMES_PLUGIN} --enable and hermes config set delegation.backend asink once{trust}.")
    if "qwen-code" in tools and "qwen-code" not in before and not is_home(root):
        notes.append("note: Qwen Code asks you to approve asink's hook the next time you start it in this project.")
    if {"claude-code", *READS_CLAUDE} & {*tools} - {*before}:
        notes += [f"note: {line}" for line in loose_lines(load_agents(root), tools).values()]
    return notes


# Importing the agents you already have.


def import_agents(root: Path) -> None:
    """Show the agents in the tools' folders that aren't asink's, ask which to take, and put those in agents.toml, with asink's copies in place of
    the originals. The order is what keeps your work: everything is checked, then each original is saved, then agents.toml has the agent, and only then is
    the original replaced, if it's still as it was. Stopped before all of them are, it finishes when it's run again. After that, only
    copies are missing, which sync writes."""
    _check_ways(root)
    tools, before = load_config(root), _whole(root, SOURCE) or b""
    found, left = find_agents(root, tools)
    more = [f"There are {len(left) - MOST_PROBLEMS} more that asink left out. Fix these to see the rest."] if len(left) > MOST_PROBLEMS else []
    for line in [*(_cut(f"left out  {line}") for line in left[:MOST_PROBLEMS]), *more]:
        print(shown(line, root))
    if not found:
        print("asink found no agents to import.")
        return
    width = min(max(len(one.agent.name) for one in found), 30)
    choices = [(shown(_cut(f"{one.agent.name:<{width}}  {one.line}"), root), one, one.checked) for one in found]
    mark = ai_mark()
    if mark or not by_hand():
        for line, _, checked in choices:
            print(f"[{'x' if checked else ' '}] {line}")
        command = _command(root, "import")
        raise ValueError(f"nothing changed, since asink import asks you first, in a terminal. {own_terminal(mark, command)}")
    if not is_home(root):
        print(f"The agents you choose go in {SOURCE}, which you commit. Leave out any you want to keep private.")
    unchecked = sum(not checked for _, _, checked in choices)  # said first, as a short window shows only some of the list
    look = "1 isn't checked, because importing it would change what it can do, or drop what may be a limit. Read its line first."
    if unchecked > 1:
        look = f"{unchecked} aren't checked, because importing them would change what they can do, or drop what may be a limit. Read their lines first."
    print(f"{_count(found, 'agent')}.{f' {look}' if unchecked else ''}")
    chosen: list[Found] = _choose("Which agents should asink take over?", choices)
    if not chosen:
        print("Nothing changed.")
        return
    originals = [original for one in chosen for original in one.files]
    new = [one.agent for one in chosen if one.new]
    text = added_text(root, before.decode("utf-8", "surrogateescape"), new)
    changes = plan(root, tools, agents=[*load_agents(root), *new], originals={original.rel for original in originals})
    places = {original.rel: save_place(root, original.rel) for original in originals}
    check_same(root, originals)  # you may have taken a while to answer
    try:
        _write(root, save_place(root, ".gitignore"), "*\n")  # first, so git never sees what's saved
        for original in originals:
            if saved(root, original.rel) is None:
                _write(root, places[original.rel], original.data.decode("utf-8", "surrogateescape"), original.mode, lasting=True)
                print(shown(f"saved   {_named(places[original.rel])}", root))
            if saved(root, original.rel) != original.data:
                raise ValueError(f"{_named(places[original.rel])} isn't the same as the original, so asink left that as it is. Move it out, then run asink import again.")
        if (_whole(root, SOURCE) or b"") != before:
            raise ValueError(f"{SOURCE} changed while asink import ran, so asink left it as it is.")
        if new:
            _write(root, SOURCE, text, lasting=True)
            print(shown(f"updated {SOURCE}", root))
        for original in originals:
            check_same(root, [original])
            if original.rel in changes:
                print(shown(*_apply(root, {original.rel: changes.pop(original.rel)}), root))
        for change in make_changes(root, changes):
            print(shown(change, root))
    except BaseException:
        finish = _command(root, "import" if any(_unreplaced(root, original) for original in originals) else "sync")  # import would find none of them then
        print(shown(f"Stopped before the end. Each original is in its place, or in {IMPORTED}/. Run {finish} to finish.", root))
        raise
    print(shown(f"Your originals are in {IMPORTED}/. Delete it once the new copies work for you.", root))


def _unreplaced(root: Path, original: Original) -> bool:
    """Whether a file of yours is still where this original was, or may be."""
    folder, _, name = original.rel.rpartition("/")
    try:
        return not generated(_contents(_inside(root, folder) / name, MOST_SOURCE)[0].decode("utf-8", "replace").replace("\r\n", "\n"))
    except FileNotFoundError:
        return False
    except (OSError, ValueError):
        return True


def _cut(line: str) -> str:
    return line if len(line) <= MOST_SAID else f"{line[:MOST_SAID]}... and more, not shown"


def _on_rows(line: str, columns: int) -> str:
    """line on as many lines as it needs, each this many columns wide at most, as a terminal counts them: a Chinese character, for one, takes two."""
    from prompt_toolkit.utils import get_cwidth  # which questionary draws with, and only here, as it's slow to load

    rows = [""]
    for word in re.findall(r" *[^ ]+", line):
        if get_cwidth(rows[-1] + word) <= columns:
            rows[-1] += word
            continue
        rows.append(" " * 9)
        for char in word.lstrip():
            if get_cwidth(rows[-1] + char) > columns:
                rows.append(" " * 9)
            rows[-1] += char
    return "\n".join(rows)


def next_step(root: Path) -> str:
    """What asink init says to do next: import the agents there are, or add the first. What import can't read is for asink import to say."""
    try:
        found = find_agents(root, load_config(root))[0]
    except (OSError, ValueError):
        found = []
    if found:
        return f"Found {_count(found, 'agent')} that asink didn't make. To bring {'it' if len(found) == 1 else 'them'} in, run {_command(root, 'import')}."
    return f"Next, add an agent to {SOURCE}, then run {_command(root, 'sync')}." if _unused(root) else ""


# Upgrading asink itself, with the tool that installed it, as uv self update does.
PYPI = "https://pypi.org/pypi/asink-cli/json"
ISSUES = "https://github.com/stevethetechguy/asink-cli/issues"
HERMES_PLUGIN = "stevethetechguy/asink-cli/hermes-plugin"  # as hermes plugins install takes it: a repository on GitHub, and a folder in it


def upgrade(version: str | None = None, windows: bool = os.name == "nt") -> int:
    """Install the newest asink, or the version named, and give the exit code. A version PyPI doesn't have is an
    error, and nothing changes. So is an upgrade after which asink is still the old one. On Windows, uv and pipx
    can't replace asink's Python while it runs, and leave asink broken, so there it only says what to run once
    asink has exited, and gives 1."""
    import urllib.request  # only here, since it takes longer to load than most of asink

    try:
        with urllib.request.urlopen(PYPI, timeout=30) as response:
            pypi = json.load(response)
    except OSError as error:
        raise OSError(f"couldn't reach PyPI for asink's versions: {getattr(error, 'reason', error)}") from None
    newest = pypi["info"]["version"]
    target = version.removeprefix("v") if version else newest
    if target not in pypi["releases"]:
        raise ValueError(f"version {target} doesn't exist, so nothing changed. The newest is {newest}.")
    if target == __version__ or (not version and _release(newest) < _release(__version__)):
        print(f"asink {__version__} is already installed.")  # plain upgrade never goes back
        return 0
    # uv and pipx each leave a file in the environment they install a tool into. The newest
    # goes in as @latest, which also drops a pin an earlier install left in uv's records, and
    # --refresh-package makes uv ask PyPI again, so a release from minutes ago isn't missed.
    if (Path(sys.prefix) / "uv-receipt.toml").exists():
        command = ["uv", "tool", "install", "--refresh-package", "asink-cli", f"asink-cli=={target}" if version else "asink-cli@latest"]
    elif (Path(sys.prefix) / "pipx_metadata.json").exists():
        command = ["pipx", "install", "--force", f"asink-cli=={target}"]
    else:
        raise ValueError(f"asink upgrades itself only when uv or pipx installed it. Run: pip install asink-cli=={target}")
    program = _find_program(command[0])  # by its full path, since Windows looks for a name in the current folder first
    if windows:
        if command[0] == "uv":  # so a second try works too, if a hook running just then broke the first, or uv could choose a Python too old for asink
            command[3:3] = ["--python", f"3.{max(14, sys.version_info.minor)}"]
        else:  # both keep asink's Python, where install --force can choose pipx's own, on Windows often 3.12.10, too old for asink
            command = ["pipx", "install", "--upgrade", f"asink-cli=={target}"] if version else ["pipx", "upgrade", "asink-cli"]
        pasted = program and _to_paste(program)  # the full path, since cmd looks in the current folder first too
        if pasted and command[0] == "pipx" and '"' in pasted:  # started so from cmd, pipx.exe takes part of its own path for an argument
            pasted = None
        where = "" if pasted else ", in your home folder"
        needs = " This needs pipx 1.16 or later." if "--upgrade" in command else ""  # an older one stops, and changes nothing
        print(
            f"asink: nothing changed, since Windows can't replace asink while it runs. To go from {__version__} to {target}, close your AI tools, whose hooks "
            f"run asink too, then run the command below in cmd or PowerShell{where}.{needs}\n\n{' '.join([pasted or command[0], *command[1:]])}", file=sys.stderr,
        )
        return 1
    print(f"asink {__version__} -> {target}: {' '.join(command)}", flush=True)
    if program is None or subprocess.run([program, *command[1:]]).returncode:
        behind = f" If {command[0]} didn't find {target}, PyPI may need a few minutes to offer it." if program else ""
        raise ValueError(f"the upgrade didn't finish.{behind} Run it yourself: {' '.join(command)}")
    # PyPI's list of files can be minutes behind its newest version, and uv then gives 0 with nothing upgraded. A real upgrade can
    # leave this asink as it was and put the new one in another folder, as when PIPX_HOME changed, so the one on PATH counts too.
    on_path = _find_program("asink")
    asinks = [[_python(), "-I", "-m", "asink"], *([[on_path]] if on_path else [])]
    if all(_version_from(asink) == f"asink {__version__}" for asink in asinks):
        raise ValueError(f"asink is still {__version__}. PyPI may need a few minutes to offer {target}. Run asink upgrade again soon.")
    return 0


def _release(version: str) -> tuple[tuple[int, ...], int]:
    """A version's numbers, then whether it's a pre-release or dev build, 0, the release, 1, or a
    post-release, 2, so 0.13.0rc1 and 0.13.0.dev0 come before 0.13.0, and 0.13.0.post1 after it."""
    numbers = re.match(r"\d+(?:\.\d+)*", version).group()
    rest = version[len(numbers):]
    return tuple(int(number) for number in numbers.split(".")), 1 if not rest else 2 if ".post" in rest else 0


# Command line.

DESCRIPTION = """\
Write AI coding agents once in .asink/agents.toml and copy them into the format
each coding tool reads.

Start here:
  init      choose your tools, add sync hooks to their settings, then sync
  import    choose agents from your tools' folders to put in .asink/agents.toml
  sync      copy the agents in .asink/agents.toml into each tool's folder

Also:
  check     report on asink's files and copies, and exit 1 if anything is wrong.
            With --json, as JSON for scripts
  watch     sync on every change to .asink/agents.toml, or to a skill it copies
  add       choose agents from a git repository or a folder, and copy them into
            .asink/. It asks before it changes anything
  update    show what changed in your packages, and copy it if you agree
  approve   approve the hooks in ~/.asink/agents.toml, after showing changes
  upgrade   upgrade asink to the newest version, or to the one you name.
            On Windows, give the command that does"""


def bug() -> int:
    """Say that asink itself failed, with the traceback, for the exception being handled."""
    import traceback  # only here, since asink rarely needs it

    lines = [*traceback.format_exc().splitlines(), f"asink: this is a bug in asink, not a problem in your files. Please report it: {ISSUES}"]
    print("\n".join(map(escaped, lines)), file=sys.stderr)
    return BUG


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["hook"]:  # run by the tools' entries, not by you, so it isn't in the help
        run_hooks(argv[1:])
    for stream in (sys.stdout, sys.stderr):  # a character the output can't hold is escaped
        if hasattr(stream, "reconfigure"):
            # A pipe or a file on Windows gets UTF-8, which Git Bash, CI and the AI tools read, and Python itself writes from 3.15, not cp1252.
            utf8 = os.name == "nt" and not stream.isatty() and not os.environ.get("PYTHONIOENCODING")
            stream.reconfigure(encoding="utf-8" if utf8 else None, errors="backslashreplace")
    # Or argparse takes --to for --tools, until a new option starts the same way.
    new_parser = functools.partial(argparse.ArgumentParser, allow_abbrev=False)
    # argparse lists commands in one group, so DESCRIPTION has them instead.
    parser = new_parser(
        prog="asink", usage="asink [-h] [-V] <command> ...", description=DESCRIPTION, formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("-V", "--version", action="version", version=f"asink {__version__}", help="show asink's version")
    commands = parser.add_subparsers(dest="command", metavar="<command>", prog="asink", help=argparse.SUPPRESS, parser_class=new_parser)
    home = new_parser(add_help=False)
    home.add_argument("--global", dest="home", action="store_true", help="for the agents in ~/.asink/agents.toml, which every project gets")
    init_command = commands.add_parser("init", parents=[home])
    init_command.add_argument("--tools", metavar="NAMES", help=f"comma-separated, instead of checkboxes: {','.join(TOOLS)}")
    sync_command = commands.add_parser("sync", parents=[home])
    sync_command.add_argument("--hook", metavar="EVENT", help="for the tools' hooks, with the tool's event or antigravity: print nothing, or a problem as JSON for the AI and you, and exit 0")
    check_command = commands.add_parser("check", parents=[home])
    check_command.add_argument("--json", action="store_true", help="print the result as JSON, for scripts: ok, the problems, each with a code, and the agents")
    for name in ("import", "watch", "approve", "help"):
        commands.add_parser(name, parents=[home] if name != "help" else [])
    add_command = commands.add_parser("add", parents=[home])
    add_command.add_argument("folder", metavar="LINK_OR_FOLDER", help="where the agents are: a git repository's address, such as https://github.com/you/my-agents, or a folder, such as ../my-agents")
    add_command.add_argument("--name", metavar="NAME", help="what to call the package here, if its own name is taken")
    update_command = commands.add_parser("update", parents=[home])
    update_command.add_argument("name", nargs="?", metavar="NAME", help="one package, instead of all of them")
    upgrade_command = commands.add_parser("upgrade")
    upgrade_command.add_argument("version", nargs="?", metavar="VERSION", help="such as 0.12.0")
    args = parser.parse_args(argv)
    if args.command in (None, "help"):  # plain asink shows the help too, as uv and ruff do
        parser.print_help()
        return 0 if args.command else 2

    def failed(error: Exception, command: str = "", rows: Iterable[str] = ()) -> int:
        """Say what's wrong: to a hook's tool as its reply, so the hook never fails, or else on stderr. command and rows are as _say takes them."""
        if getattr(args, "hook", None):
            print(hook_reply(args.hook, error))
            return 0
        if getattr(args, "json", False):  # before there's a report, so this is all of it
            print(as_json(root, [error_line(problem, "other") for problem in problems_in(error)], False))
            return 1
        if args.command in ("add", "update"):  # it can have a package's words in it
            _say(f"asink: {error}", sys.stderr, command, rows)
        else:
            print(*_own_rows(f"asink: {error}"), sep="\n ", file=sys.stderr)
        return 1

    root = None
    try:
        check_version()
    except ValueError as error:
        return failed(error)

    said = False  # whether anything has changed

    def say(line: str) -> None:
        nonlocal said
        said = True
        print(line)

    def add_rest(before: list[str]) -> int:
        """Update the entries that run your hooks, then your MCP servers, then your permission rules, in your home folder only, and say
        what changed, but for a file already said to be updated before. By hand only, never from a hook."""
        if not is_home(root):
            return 0
        lines, wrong = sync_gates(root)
        for line in lines:
            if not line.startswith("updated ") or not {line, line.replace("updated", "wrote", 1)} & set(before):
                say(shown(line, root))
        for problem in wrong:
            failed(ValueError(shown(problem, root)))
        changes, problems = sync_servers(root, True) if args.command == "init" else sync_servers(root)
        for change in changes:
            say(escaped(change))  # not shown(), which would write ~/ before an argument such as .config
        for problem in problems:
            failed(ValueError(shown(problem, root)))
        changes, refused = sync_permissions(root)
        for change in changes:
            say(change)
        for problem in refused:
            failed(ValueError(problem))
        return 1 if problems or wrong or refused else 0

    try:
        # approve is for the hooks in your home folder, the only place they can go for now, so it needs no --global.
        root = Path.home() if getattr(args, "home", False) or args.command == "approve" else find_root(Path.cwd())
        if args.command in ("import", "sync", "watch", "add", "update"):  # and check, in its report, but not approve, which lets commands through again once ~/.asink is gone
            _check_set_up(root)
        if args.command == "check":
            lines, ok = report(root)
            if args.json:
                print(as_json(root, lines, ok))
                return 0 if ok else 1
            print("\n".join("\n ".join(_own_rows(line)) for line in [*lines, *(f"note   {note}" for note in switched_off())]))  # which leaves ok as it is
            if not ok:
                return 1
        elif args.command == "approve":
            code = approve()
            if not code:
                review_codex(root)
            return code
        elif args.command == "watch":
            print(shown(f"Watching {SOURCE}. Press Ctrl+C to stop.", root), flush=True)
            watch(root)
        elif args.command == "upgrade":
            return upgrade(args.version)
        elif args.command == "init":
            if is_home(root) and not args.home:
                raise ValueError("this is your home folder. Go to your project and run asink init there. To set up every project at once, run asink init --global.")
            if args.tools is not None:
                tools = [tool.strip() for tool in args.tools.split(",") if tool.strip()]
            elif sys.stdin.isatty() and sys.stdout.isatty():
                tools = ask_tools(load_config(root, missing_ok=True))
            else:
                tools = None  # not in a terminal, as in CI: keep config.toml as it is
            before = _chosen(root)
            changes = init(root, tools)
            for change in [*changes, *tool_notes(root, before)]:
                print(shown(change, root))
            code = add_rest(changes)
            if not code:  # or what's wrong is what to do next
                print(shown(f"asink is set up in {_where(root)}. {next_step(root)}".rstrip(), root))
            return code
        elif args.command == "import":
            import_agents(root)
        elif args.command == "add":
            add_package(root, args.folder, args.name, plan, _choose)
        elif args.command == "update":
            return update_packages(root, args.name, plan)
        else:
            changes = sync(root)
            if not args.hook:  # a hook prints only JSON, which some tools insist on
                for change in changes:
                    say(shown(change, root))
                changes, problems = _sync_hooks(root) if is_home(root) else ([], [])  # by hand only, never from a hook
                for change in changes:
                    say(shown(change, root))
                for problem in problems:
                    failed(ValueError(shown(problem, root)))
                code = add_rest(changes) or (1 if problems else 0)
                if not said and not code:
                    print(shown(in_sync(root), root))
                for note in switched_off():
                    print(f"note: {note}")
                return code
            elif is_home(root) and args.hook in ("SessionStart", "sessionStart") and (notice := "\n".join(filter(None, [_hook_notice(root), gate_notice(root), server_notice(root), permission_notice(root)]))):
                # systemMessage, which these tools show you, not the AI. Antigravity has nothing like it, and the
                # Agents Window shows nothing at a session's start, so they say nothing. Qwen Code has it only in its debug log.
                print(json.dumps({"systemMessage": notice}))
    except KeyboardInterrupt:
        return 130
    except Exception as error:
        if not isinstance(error, (OSError, ValueError)):
            if not getattr(args, "hook", None):
                return bug()
            error = ValueError(f"{type(error).__name__}: {error}")  # which a hook still replies with, so it never fails
        problems = [shown(problem, root) if root else escaped(problem) for problem in problems_in(error)]  # no root: the folder you're in is gone
        if getattr(args, "hook", None):  # one reply, and a short one, since the AI reads it at every edit
            if len(problems) > MOST_TOLD:
                problems[MOST_TOLD:] = [f"There are more problems. Run {_command(root, 'check')} to see them."]
            return failed(ValueError("\n".join(problems)))
        if getattr(args, "json", False):
            return failed(Problems(problems))
        for problem in problems:
            failed(ValueError(problem), getattr(error, "command", ""), getattr(error, "rows", ()))
        if args.command == "init" and isinstance(error, Unenforced):  # which init finds before it changes any file
            command = _command(root, "init")
            print(f"{command} changed nothing. Fix the agents above, then run {command} again.", file=sys.stderr)
        elif args.command == "update" and isinstance(error, Unchanged):
            print(f"Nothing changed. Fix this, then run {_command(root, 'update')} again.", file=sys.stderr)
        return 1
    return 0
