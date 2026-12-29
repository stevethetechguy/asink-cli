"""Packages: agents from a folder outside the project, or from a git repository. asink add and asink update read it, show you the text and what changed, and
copy it into .asink/agent-packages/ once you say yes. Everything else in asink reads only that copy, through source.py. cli.py gives plan(), and the
checkboxes, and links.py reads a repository."""

from __future__ import annotations

import difflib
import json
import os
import re
import shutil
import sys
import unicodedata
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from itertools import zip_longest
from operator import attrgetter
from pathlib import Path
from typing import TextIO

from .hooks import ai_mark, by_hand, own_terminal
from .importer import _may, _section, with_sections
from .paths import (
    PACKAGES, READS_CLAUDE, TOOLS, _command, _contents, _from_home, _inside, _named, _real, _same, _short, _whole, _write, check_links_outside, escaped, folder_outside, is_home,
    shown,
)
from .skills import make_changes
from .source import (
    COMMIT, CONFIG, DOES, FILES, HAS_LOGIN, LOCAL_SOURCE, LOCK, MOST_NAME, MOST_PROBLEMS, MOST_REV, MOST_SOURCE, NEWER, NOT_SHOWN, OWN_AGENT, REV, SOURCE, Agent, Locked, Origin, Package, Problems, _and,
    _count, _either, _safe, _string, _unmet, changed_agents, check_tools, decoded, gains, goes_to, has_key, is_address, left_out, load_agents, load_config, lock_text, loose_in, own_agents,
    package_name_problem, package_rel, package_text, parse_agents, parse_config, parse_sections, problems_in, read_address, read_lock, read_packages,
    refusal, refuse, text_sum, unless_used, unsettled,
)

LONG, AROUND = 300, 60  # characters in a line that's shown only where it changed, and how many are shown on each side of that
MOST_COMPARED = 500_000  # each agent's old lines times its new, added up over a package, since one made to be slow to compare could take hours
MOST_ROWS = 20  # in the summary
# Each field of an agent, as the summary calls it.
FIELD_NAMES = {"instructions": "instructions", "description": "description", "model": "model", "tools": "tools", "mcp": "MCP servers", "readonly": "limits", "can": "limits"}
LIMITS = attrgetter("readonly", "can", "mcp", "tools")  # what decides which tools an agent goes to
NO_LIMITS = "NO LIMITS"
NOWHERE = "; in none of your tools"  # how a row can end, as _loose does
HAS_KEY = "has what may be a key, which asink won't show or copy. Take it out."  # so all that's copied is on the screen
KINDS = ("CHANGED", "GONE", "NEW", "CAN DO MORE")  # the summary's rows for agents, in this order, so what matters most is last
TO_PASTE = re.compile(r"[A-Za-z0-9_./~:-]+")  # a folder that every shell takes as it is
LINKS_WORK = os.name != "nt"  # not on Windows yet: docs/design/windows-links.md says what's missing there
ANY_COPY = "asink can't tell whether that commit is in this repository or in someone's copy of it. Use it only if its author gave you that id."  # GitHub gives both


class NotHere(ValueError):
    """A package's folder that isn't on this computer, or its repository, if git can't read it. rows are what more to say of that, and command is what you
    can try yourself, or "". moved is whether the server sent git to another address."""

    def __init__(self, said: str, rows: Iterable[str] = (), command: str = "", moved: bool = False) -> None:
        super().__init__(said)
        self.rows, self.command, self.moved = [*rows], command, moved


class InTerminal(ValueError):
    """What asink add and asink update say where they can't ask you. command is what to run there, or "" if its folder isn't one to paste. It's kept
    apart from the text, since it gets a row of its own."""

    def __init__(self, name: str, mark: str | None, command: str) -> None:
        do = own_terminal(mark, "this" if command else "it again") if mark or command else "Run it again in a terminal."
        super().__init__(f"nothing changed, since asink {name} asks you first, in a terminal. {f'{do[:-1]}:' if command else do}")
        self.command = command


class Unchanged(Problems):
    """What stopped asink before it wrote anything. asink update then says so, since you may have read other packages' changes first."""


@dataclass(frozen=True)
class Offer:
    """A package as its folder or its repository has it now."""
    where: str  # its agents.toml, as shown
    name: str
    version: str
    about: str
    agents: list[Agent]
    left: list[str]  # what asink leaves out of it, a line for each
    commit: str = ""  # the one it's in, and git's full name for the rev you gave, if it's from a repository
    rev: str = ""


@dataclass(frozen=True)
class Row:
    """A row of the summary."""
    kind: str
    name: str  # the agent's, or for one that isn't in KINDS, the package's
    says: str = ""
    free: bool = False  # whether the agent has no limits now
    loose: Collection[str] = ()  # the tools where it may have none


@dataclass
class Update:
    """What asink update has so far, from the packages it has read."""
    before: dict[str, bytes | None]  # each file it may change, as it was
    lock: dict[str, Locked]
    tools: list[str]
    waiting: set[str]  # not read yet, or with a problem
    visits: bool  # whether a person runs it, at a terminal. If not, no repository is visited.
    unread: set[str] = field(default_factory=set)  # the packages left as they are for that reason
    refused: set[str] = field(default_factory=set)  # the addresses on a server that you said no to
    files: dict[str, str | None] = field(default_factory=dict)  # to write, once you say yes
    rows: list[Row] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    said: set[str] = field(default_factory=set)  # each problem, since one in a file that they share comes up for every package
    blocked: bool = False  # whether the last one isn't here or has a problem, and can't stay as it is
    code: int = 0


# Reading a package.


def read_origin(root: Path, origin: Origin, locked: str = "", name: str = "") -> Offer:
    """What a package has now. locked is the lock's full name for its rev, if that's still the one in agents.toml. name is the package's, for an error about
    its repository alone."""
    if not origin.git:
        return read_package(*read_files(root, origin.path), is_home(root))
    from . import links  # only here, so nothing but asink add and asink update can start git

    try:
        found = links.read(origin.git, origin.rev, locked, _say)
    except links.CantRead as error:
        raise NotHere(str(error), error.rows, error.command, error.moved) from None
    except ValueError as error:
        if not name or isinstance(error, links.NoLinks):
            raise
        raise ValueError(f"{name}: {error}") from None
    except KeyboardInterrupt:
        print("\nCancelled. Nothing changed.")
        raise
    return replace(read_package(found.place, found.files, found.name, is_home(root)), commit=found.commit, rev=found.rev)


def _before_visits(root: Path, addresses: list[str]) -> None:
    """Say once, for all of these, which variables of yours asink doesn't use."""
    from . import links

    for line in links.unused(addresses):
        _say(shown(line, root))


def _ask_about_hosts(root: Path, addresses: list[str]) -> set[str]:
    """Ask once about all servers that are new on this computer, before the first visit, and give the addresses that you said no to."""
    from . import links

    if not (new := links.new_hosts(addresses)):
        return set()
    names = [*dict.fromkeys(host.partition("://")[2] for host in new)]  # one can be there for both https and ssh
    what, visit = ("a host that's", "Visit it, if you know whose it is?") if len(names) == 1 else ("hosts that are", "Visit them, if you know whose they are?")
    if not _yes(shown(f"{SOURCE} names {what} new on this computer: {', '.join(names)}. {visit}", root)):
        return {address for address in addresses if links.host_of(address) in new}
    _keep_yes(root, addresses)
    return set()


def _keep_yes(root: Path, addresses: list[str]) -> None:
    """Keep your yes to the servers of these addresses, for asink update on this computer."""
    from . import links

    if new := links.new_hosts(addresses):
        try:
            links.keep(new)
        except (OSError, ValueError) as error:
            _say(shown(f"asink can't keep your yes, so it will ask again: {problems_in(error)[0]}", root))


def read_files(root: Path, path: str) -> tuple[str, dict[str, bytes], str]:
    """A package's folder, as shown, what's in those of FILES it has, and the folder's name. Nothing is opened, or looked for, before the path and every link on the way
    are known to stay on this computer. A config.toml counts only beside an agents.toml, as other programs have one too."""
    folder = folder_outside(root, path)
    for rel in FILES:
        check_links_outside(folder / rel)
    real, home = _real(folder), Path.home()
    private = [home / ".asink", root / ".asink"]
    if _same(real, home) or _same(real, root) or any(_same(above, place) for above in (real, *real.parents) for place in private):
        why = "it's your home folder, or this project, or among asink's own files in either"
        raise ValueError(f"{_named(_from_home(real))} can't be a package: {why}. Put the agents to share in a folder of their own.")
    if folder.is_file():
        raise ValueError(f"{_named(path)} is a file. Give its folder: {_named(Path(path).parent.as_posix())}")
    if not folder.is_dir():
        raise NotHere(f"{_named(path)} isn't on this computer")
    files = {}
    for rel in FILES:
        if not os.path.lexists(folder / rel) or rel.replace("config", "agents") not in (rel, *files):
            continue
        try:
            place = _inside(folder, rel)
        except ValueError:
            place = None
        if place is None or not place.is_file():
            raise ValueError(f"{_named(_from_home(real / rel))} isn't a file in the package's folder, or is a link out of it, so asink won't open it.")
        if any(_same(place, own / name) for own in private for name in ("agents.toml", "config.toml", Path(LOCAL_SOURCE).name)):
            raise ValueError(f"{_named(_from_home(real / rel))} is one of asink's own files, in your home folder or this project, so it can't be a package's.")
        files[rel] = _contents(place, MOST_SOURCE)[0]
    return _from_home(real), files, folder.name


class NotUsable(ValueError):
    """What's wrong with a file in a repository, as one error: many have an agents.toml that's another tool's, and it's rarely yours to fix. rows has the
    first of its problems."""

    def __init__(self, where: str, problems: list[str]) -> None:
        super().__init__(f"{where} isn't one that asink can use. It may be another tool's, or need a newer asink.")
        first, count = problems[0].removeprefix(f"{where}: "), len(problems)
        if first.endswith(NEWER):  # said already, and what's before it lists all that asink knows
            first = re.sub(r"(.*)(?: The | With from, | Agents go in ).*", r"\1", first)
        which = "The problem" if count == 1 else f"The first of {f'over {MOST_PROBLEMS}' if count > MOST_PROBLEMS else f'its {count}'} problems"
        self.rows = [f"{which}: {first}"]


@contextmanager
def _as_one(link: bool, where: str) -> Iterator[None]:
    """All that's wrong with a file as one error, if it's from a link. For a folder, each problem has its own, since the file is probably yours. So does what
    may be a key, from either."""
    try:
        yield
    except ValueError as error:
        if not link:
            raise
        refuse(problem for problem in problems_in(error) if problem.endswith(NOT_SHOWN))
        raise NotUsable(where, problems_in(error)) from None


def read_package(place: str, files: dict[str, bytes], name: str, home: bool = False) -> Offer:
    """What a package's files say, or an error. place is where they're from, as shown, and name is the package's if it gives none itself."""
    found, link = [above for above in ("", ".asink/") if f"{above}agents.toml" in files], is_address(place)
    if not found:
        raise ValueError(f"{place if link else _named(place)} has no agents.toml, and no .asink/agents.toml, so it isn't a package, or a project that uses asink.")
    if len(found) > 1 and link:
        raise ValueError(f"{place} has both agents.toml and .asink/agents.toml, and a link can't say which one you mean. Clone the repository, and add the folder you want.")
    if len(found) > 1:
        second = _named(f"{place}/.asink")
        raise ValueError(f"{_named(place)} has both agents.toml and .asink/agents.toml. Which one do you mean? For the second, name {second}. For the first, move the second away.")
    where, config = (f"{found[0]}{name} in {place}" if link else _named(f"{place}/{found[0]}{name}") for name in ("agents.toml", "config.toml"))
    with _as_one(link, where):
        text = decoded(files[f"{found[0]}agents.toml"], where)
        data = parse_sections(text, where, "Resolve the conflict there first.")
    if refused := [f"[{kind}]" for kind in ("mcp", "hooks", "permissions") if kind in data]:
        raise ValueError(f"{where}: has {_and(refused)}. A package can't bring MCP servers, hooks or permissions. Take {'it' if len(refused) == 1 else 'them'} out first.")
    with _as_one(link, where):
        agents = [replace(agent, home=home) for agent in parse_agents(text, where)]
    if not agents:
        raise ValueError(f"{where}: has no agents of its own.")
    with _as_one(link, where):
        refuse(f"{where}: [agents.{_short(agent.name)}]: its name has over {MOST_NAME} characters. Shorten it." for agent in agents if len(agent.name) > MOST_NAME)
        long = [agent.name for agent in agents if any(len(server) > MOST_NAME for server in agent.mcp or ())]
        refuse(f"{where}: [agents.{name}]: mcp has a name of over {MOST_NAME} characters. Shorten it." for name in long)
    refuse(f"{where}: [agents.{agent.name}]: {HAS_KEY}" for agent in agents if any(map(has_key, _lines(agent))))
    borrowed = [name for name, fields in data["agents"].items() if "from" in fields]
    left = []
    if "skills" in data:
        left.append("[skills], since a package brings only agents")
    if "packages" in data:
        left.append(f"{_and(['[packages]', *borrowed])}, since a package's own packages aren't its to pass on")
    with _as_one(link, config):
        settings = parse_config(decoded(files.get(f"{found[0]}config.toml", b""), config), config)
        if "tools" in settings:  # asink uses only the project's, but a mistake here is still an error
            check_tools(settings["tools"], config)
    about = settings.get("package", {})
    refuse(f"{config}: [package]: {key} {HAS_KEY}" for key, value in about.items() if has_key(value))
    return Offer(where, about.get("name", name), about.get("version", ""), about.get("description", ""), agents, left)


def _text(agents: list[Agent]) -> str:
    return "\n".join(map(_section, agents))


def _lines(agent: Agent | None) -> list[str]:
    """An agent's text as it's copied, but for its [header], which is shown as its name."""
    return _section(agent).split("\n")[1:-1] if agent else []


# Showing a package's text. Each row of it starts with a +, a - or a space, and asink's own rows never do, so it can't pass for asink's words.


def show_text(name: str, old: Agent | None, new: Agent | None, compare: bool = True) -> None:
    """Print what changed in an agent's text, or all of it if it's new. Without compare, all the old text is shown, then all the new."""
    print(f"== {name}")
    for sign, line in _changes(_lines(old), _lines(new), compare):
        print(*_rows(sign, line) if sign else [line], sep="\n")


def _say(line: str, file: TextIO | None = None, command: str = "", rows: Iterable[str] = ()) -> None:
    """Print a line of asink's own that has some of a package's words in it, or a path. Each row after its first starts with a space, so it
    can't pass for one of asink's. asink's own link gets a row of its own, and so does a command to run, so that each is in one piece to click or copy.
    rows are what more there is to say of it, each on a new row, and those are set apart by one more space."""
    text, *link = _own_rows(line)
    more = ["\n".join(_rows("  ", row))[1:] for row in rows]
    print("\n".join(_rows(" ", text))[1:], *link, *more, *([f" {command}" if more else command] if command else []), sep="\n ", file=file)


def _own_rows(line: str) -> list[str]:
    """A line, and asink's own link apart from it, if it ends with that. A name or a path is in quotes if it has a space in it, so none can end a line with it."""
    return [line.removesuffix(f" {OWN_AGENT}"), OWN_AGENT] if line.endswith(f" {OWN_AGENT}") else [line]


def _changes(old: list[str], new: list[str], compare: bool) -> Iterator[tuple[str, str]]:
    """Each line to show, and its sign, or none for a row that's asink's own."""
    if not old or not new or not compare:
        yield from (("-", line) for line in old)
        yield from (("+", line) for line in new)
        return
    for number, group in enumerate(difflib.SequenceMatcher(None, old, new, autojunk=False).get_grouped_opcodes(1)):
        if number:
            yield "", "..."
        for kind, start, end, first, last in group:
            before, after = old[start:end], new[first:last]
            if kind == "equal":
                yield from ((" ", line) for line in before)
                continue
            pairs = min(len(before), len(after)) if max(map(len, [*before, *after])) > LONG else 0
            for one, other in zip(before[:pairs], after[:pairs]):
                yield from _changed_part(one, other) if max(len(one), len(other)) > LONG else [("-", one), ("+", other)]
            yield from (("-", line) for line in before[pairs:])
            yield from (("+", line) for line in after[pairs:])


def _changed_part(old: str, new: str) -> Iterator[tuple[str, str]]:
    """Where a long line changed, with the words around it. All that changed is shown."""
    start = len(os.path.commonprefix([old, new]))
    same = len(os.path.commonprefix([old[start:][::-1], new[start:][::-1]]))
    begin = max(start - AROUND, 0)
    yield "", f"In the next line, which has {len(new):,} characters, only what changed is shown, from character {begin + 1:,}:"
    yield "-", old[begin:len(old) - max(same - AROUND, 0)]
    yield "+", new[begin:len(new) - max(same - AROUND, 0)]


def _rows(sign: str, line: str) -> Iterator[str]:
    """A line on as many rows as it needs, each with its sign, so that no terminal has to make a row of its own, without one."""
    row, width, columns = sign, len(sign), max(shutil.get_terminal_size().columns - 1, 20)
    for char in escaped(line):
        if width + _columns(char) > columns:
            cut = row.rfind(" ", len(row) // 2) + 1 or len(row)  # between words, if there's a space
            yield row[:cut]
            row = sign + row[cut:]
            width = sum(map(_columns, row))
        row += char
        width += _columns(char)
    yield row


def _columns(char: str) -> int:
    """How many columns a character takes, at most. Terminals differ on some, and those count as two."""
    return 2 if unicodedata.east_asian_width(char) in "WFA" or "\U0001f1e6" <= char <= "\U0001f1ff" else 1  # the last are the letters that make flags


# The summary, and the question.


def _limits(agent: Agent) -> str:
    """What an agent can do, in words."""
    servers = agent.mcp or ()
    if len(servers) > 10:
        servers = (*servers[:10], f"and {len(servers) - 10} more")
    return _may(replace(agent, mcp=servers)) if agent.limited else NO_LIMITS


def _row(old: Agent | None, new: Agent | None, was: Agent | None, now: Agent | None, tools: list[str]) -> Row:
    """An agent's row in the summary. old and new are as the package has it, and was and now as it is here, with your changes."""
    if not new:
        return Row("GONE", old.name)
    loose = loose_in(now, tools)
    end = _loose(loose) if loose else "" if any(goes_to(now, tool) for tool in tools) else NOWHERE
    if not old:
        return Row("NEW", new.name, f"{_limits(now)}{end}", not now.limited, loose)
    changed = [*dict.fromkeys(label for key, label in FIELD_NAMES.items() if getattr(old, key) != getattr(new, key))]
    more, less = gains(now, was), gains(was, now)
    if now.readonly and not ("grok-build" in tools and goes_to(now, "grok-build")):  # the only tool that leaves a read-only agent the web
        more = [gain for gain in more if gain != DOES["web"]]
    if was.limited and now.limited:  # or it had every server, or has every one now
        before, after = was.mcp or (), now.mcp or ()
        more += [f"use MCP: {_and(added)}"] if (added := [server for server in after if server not in before]) else []
        less += [server for server in before if server not in after]
    if not more and not (was.limited and {*loose} - {*loose_in(was, tools)}):
        return Row("CHANGED", new.name, f"{', '.join(changed)}{end}", not now.limited, loose)
    can = f"can also {_and(more)}" if more and now.limited and not less else _limits(now)
    rest = [label for label in changed if label not in ("limits", "MCP servers")]
    return Row("CAN DO MORE", new.name, f"{_limits(was)} -> {can}{f'; also changed: {', '.join(rest)}' if rest else ''}{end}", not now.limited, loose)


def _summary(rows: list[Row], notes: list[str]) -> None:
    """Print the summary, with what matters most at its end. Of the agents, it lists the last MOST_ROWS."""
    print("== Summary")
    for note in notes:
        _say(note)
    agents = sorted((row for row in rows if row.kind in KINDS), key=lambda row: (KINDS.index(row.kind), row.free or bool(row.loose)))
    more, rows = agents[:-MOST_ROWS], [row for row in rows if row.kind not in KINDS] + agents[-MOST_ROWS:]
    if more:
        print("1 more isn't listed. Its text is above." if len(more) == 1 else f"{len(more)} more aren't listed. Their text is above.")
    width = min(max((len(row.name) for row in rows), default=0), 30)
    for row in rows:
        _say(f"{row.kind:<12} {row.name:<{width}}  {row.says}".rstrip())


def _question(root: Path, rows: list[Row]) -> str:
    """What you say yes to, with the counts."""
    count = {kind: sum(row.kind == kind for row in rows) for kind in KINDS}
    free, more, changed = sum(row.kind == "NEW" and row.free for row in rows), count["CAN DO MORE"], count["CHANGED"] + count["CAN DO MORE"]
    loose = [row for row in rows if row.loose]
    first, copied = f"{_count(loose, 'agent')} may have no limits in {_either(_loose_tools(row.loose for row in loose))}. " if loose else "", []
    if count["NEW"]:
        copied.append(f"{_count(count['NEW'], 'new agent')}{_of_which(free, count['NEW'], 'has no limits', 'have no limits')}")
    if changed:
        copied.append(f"{f'{changed} changed' if copied else _count(changed, 'changed agent')}{_of_which(more, changed, 'can do more', 'can do more')}")
    where, gone = "every project" if is_home(root) else "files you commit", _count(count["GONE"], "agent")
    if copied:
        return f"{first}Copy {' and '.join(copied)} into {where}{f', and take out {gone}' if count['GONE'] else ''}?"
    return f"Take {gone} out of {where}?" if count["GONE"] else f"The agents are the same. Update {LOCK}?"


def _of_which(part: int, count: int, one: str, several: str) -> str:
    """How many of those just counted need a second look."""
    if not part:
        return ""
    return f", which {one}," if count == 1 else f", {part} of which {one if part == 1 else several},"


def _agreed(question: str) -> bool:
    answer = _yes(question)
    if not answer:
        print("Nothing changed.")
    return answer


def _yes(question: str) -> bool:
    import questionary  # only here, as it's slow to load

    try:
        answer = questionary.confirm(question, default=False).ask(kbi_msg="Cancelled. Nothing changed.")
    except EOFError:  # Ctrl+D
        answer = False
    if answer is None:  # Ctrl+C
        raise KeyboardInterrupt
    return answer


# asink add and asink update.


def typed_address(text: str) -> Origin:
    """The repository you typed, with the version after the first @ in its path, if there's one. What a browser adds is left out: all from a ? or # on, and
    a / at the end."""
    text = re.split("[?#]", text)[0]
    host = re.match(r"[^:/]*://[^/]*|[^:/]*@[^:/]*:|", text)[0]  # and what's before it, in either form
    path, at, rev = text[len(host):].partition("@") if host else (text, "", "")
    origin = Origin("", read_address(f"{host}{path}".removesuffix("/")), rev)
    if is_address(rev.rpartition("@")[2]) or has_key(rev):  # in the first case, what's before it is a login with a / in it
        raise ValueError(HAS_LOGIN)
    if at and not REV.fullmatch(rev):
        raise ValueError(f"after the @ goes a tag, a branch or a full commit id, such as @v1.0.0: up to {MOST_REV} plain characters, without refs/ in front")
    return origin


def _from(offer: Offer, origin: Origin, first: bool = True) -> str:
    """Where a package's text is from, for its title. At first, that says whether rev is a tag or a branch, since either can be called v1.0.0."""
    if not origin.git:
        return offer.where
    kind, _, name = offer.rev.removeprefix("refs/").partition("/")
    return f"{origin.git}{f', {dict(tags="tag", heads="branch")[kind]} {name}' if name and first else ''} at {offer.commit[:12]}"


def _check_name(name: str) -> None:
    if problem := package_name_problem(name):
        raise ValueError(f"the package's name can't be {_named(name, chr(34))}: {problem}. Give it one with --name.")


def _write_all(root: Path, before: dict[str, bytes | None], files: dict[str, str], plan: Callable) -> None:
    """Write what you said yes to: agents.toml, then the packages' text, then the lock, then the copies. Stopped before the end, asink update finishes."""
    if changed := [rel for rel, data in before.items() if _whole(root, rel) != data]:
        raise ValueError(f"{_and(changed)} changed while asink asked you, so asink changed nothing. Run it again.")
    written = False
    try:
        changes = plan(root, files=files)
        for rel in sorted(files, key=lambda rel: (rel != SOURCE, rel == LOCK)):
            _write(root, rel, changes.pop(rel), lasting=True)
            written = True
            did = "copied " if rel not in (SOURCE, LOCK) else "wrote" if before[rel] is None else "updated"
            print(shown(f"{did} {rel}", root))
        for change in make_changes(root, changes):
            print(shown(change, root))
    except BaseException as error:
        if written:
            print(f"Stopped before the end. Run {_command(root, 'update')} to finish, then {_command(root, 'sync')}.")
        elif isinstance(error, (OSError, ValueError)):
            raise Unchanged(problems_in(error)) from None
        raise


def typed_path(root: Path, folder: str) -> str:
    """The path to write in agents.toml for the folder you typed: from the project's folder, or if you typed it in full, or it's for every project, from ~/
    if it's in your home folder."""
    folder_outside(root, folder)  # an error for a network path, before anything else is asked of it
    starts = ("./", "../", "/", "~/") + ((".\\", "..\\", "~\\") if os.name == "nt" else ())
    if folder not in (".", "..", "~") and not folder.startswith(starts) and not os.path.isabs(folder):
        repository = " For a repository, give its whole address, such as https://github.com/you/my-agents." if re.fullmatch(r"[\w.-]+/[\w.-]+", folder) else ""
        raise ValueError(f"Give the folder's path: {_named(f'../{folder}')} if it's next to this project, {_named(f'./{folder}')} if it's inside it.{repository}")
    here = Path.cwd().resolve()  # as root is
    path = folder_outside(here, folder)
    if os.path.isabs(folder) or folder.startswith("~") or is_home(root):
        return _from_home(path)
    path = Path(os.path.relpath(path, root.resolve())).as_posix()
    return path if path in (".", "..") or path.startswith("../") else f"./{path}"  # so it can't be taken for a link


def add_package(root: Path, folder: str, given: str | None, plan: Callable, choose: Callable) -> None:
    """asink add: show the agents in a folder or a repository, ask which you want, show their text, ask once more, then copy them. given is the name to use
    here, in place of the package's own."""
    if is_address(folder) and not LINKS_WORK:
        raise ValueError(f"links don't work on Windows yet. Clone the repository with git, then add its folder: {_command(root, 'add')} ..\\my-agents")
    origin = typed_address(folder) if is_address(folder) else Origin(typed_path(root, folder))
    if given:
        _check_name(given)
    mark, again = ai_mark(), f"{_command(root, 'add')}{f' --name {given}' if given else ''} {origin if origin.git else folder}"
    if origin.git and (mark or not by_hand()):  # before anything is visited
        raise InTerminal("add", mark, again)
    before = {rel: _whole(root, rel) for rel in (SOURCE, CONFIG, LOCK)}  # which can't change while asink asks you
    taken, packages, lock, tools = {agent.name: agent for agent in load_agents(root)}, read_packages(root), read_lock(root), load_config(root)
    if origin.git:
        _before_visits(root, [origin.git])
    try:
        offer = read_origin(root, origin)
    except NotHere as error:
        if not origin.git:
            raise ValueError(f"{error}. Check the path.") from None
        if not error.moved or origin.git.endswith(".git"):
            raise
        origin = replace(origin, git=f"{origin.git}.git")  # where GitLab sends git
        offer = read_origin(root, origin)
    name = given or offer.name
    _check_name(name)
    if other := next((package for package in packages if package.name == name), None):
        update = _command(root, "update")
        version = f"For another version, change its rev in {SOURCE}, then run {update}. " if other.origin.git else ""
        raise ValueError(f"{SOURCE} has a package named {name} already, from {other.origin.short()}. For its changes, run {update}. {version}"
                         f"To choose other agents, change its agents line in {SOURCE}, then run {update}. To add this one too, give it a name with --name.")
    _say(shown(f"{_titled(name, offer.version)}, from {_from(offer, origin)}", root))
    if COMMIT.fullmatch(origin.rev):
        _say(ANY_COPY)
    if offer.about:
        _say(f"It says: {json.dumps(offer.about, ensure_ascii=False)}")
    for line in offer.left:
        _say(f"left out  {line}")
    for agent in offer.agents:
        if other := taken.get(agent.name):
            _say(f"left out  {agent.name}, since you have an agent with that name{f', from {other.package}' if other.package else ''}")
    offered = []
    for agent in changed_agents(Package(name, origin, None, {}), [agent for agent in offer.agents if agent.name not in taken], ""):
        if any(goes_to(agent, tool) for tool in tools):
            offered.append(agent)
        elif agent.tools and not {*agent.tools} & {*tools}:
            _say(f"left out  {agent.name}, which is only for {_names(agent.tools)}")
        elif refused := [f"{TOOLS[tool][0]} {why}" for tool in tools if (not agent.tools or tool in agent.tools) and not _unmet(tool, agent) and (why := refusal(tool, agent))]:
            _say(f"left out  {agent.name}, since {_and(refused)}")
        else:
            _say(f"left out  {agent.name}, since none of your tools can keep its limits")
    if not offered:
        raise ValueError("there's nothing to add: every agent is left out.")
    needs_yes = unsettled(offered, tools)
    if loose := _loose_tools(loose_in(agent, tools) for agent in offered):
        print(shown(f"{_names(loose)} also read{'s' if len(loose) == 1 else ''} Claude Code's copies, and may ignore their limits. {unless_used(root, loose)}", root))
    width = min(max(len(agent.name) for agent in offered), 30)
    choices = [(f"{agent.name:<{width}}  {_limits(agent)}{_loose(loose_in(agent, tools))}", agent, True) for agent in offered]
    if mark or not by_hand():
        for line, _, _ in choices:
            _say(f"[x] {line}")
        raise InTerminal("add", mark, again if TO_PASTE.fullmatch(folder) else "")
    names = {agent.name for agent in choose("Which agents do you want?", choices)}
    if not names:
        print("Nothing changed.")
        return
    theirs = [agent for agent in offer.agents if agent.name in names]
    changes = _settled(name, [agent.name for agent in theirs], needs_yes)
    package = Package(name, origin, None if len(theirs) == len(offer.agents) else tuple(agent.name for agent in theirs), changes)
    files = {SOURCE: _with_package((before[SOURCE] or b"").decode("utf-8", "surrogateescape"), package), package_rel(name): _text(theirs)}
    files[LOCK] = lock_text(lock | {name: Locked(replace(origin, rev=offer.rev), offer.version, text_sum(files[package_rel(name)]), offer.commit)})
    before[package_rel(name)] = _whole(root, package_rel(name))
    if (there := package_text(root, name)) is not None and (name not in lock or text_sum(there) != lock[name].sum):
        raise ValueError(f"{package_rel(name)} is there already, and isn't as asink copied it, so asink won't replace it. "
                         f"Move it out or delete it, then run {_command(root, 'add')} again.")
    plan(root, files=files)  # so what's wrong is said before you read it all
    agents = changed_agents(package, theirs, "")
    for agent in theirs:
        show_text(agent.name, None, agent)
    rows = [_row(None, new, None, now, tools) for new, now in zip(theirs, agents)]
    _summary(rows, [shown(f"{note}.", root) for note in [*left_out(agents, tools), *_will_say(changes)]])
    if _agreed(_question(root, rows)):
        if origin.git:  # you typed the address, and have seen what's there
            _keep_yes(root, [origin.git])
        _write_all(root, before, files, plan)


def _titled(name: str, version: str) -> str:
    return f"{name} {version}".strip()


def _names(tools: Iterable[str]) -> str:
    return _and([TOOLS[tool][0] for tool in tools])


def _loose(tools: Collection[str]) -> str:
    """How the row ends of an agent that these tools may ignore the limits of, if any do."""
    return f"; may have {NO_LIMITS} in {_either(tools)}" if tools else ""


def _loose_tools(several: Iterable[Collection[str]]) -> list[str]:
    """The tools that may ignore the limits of any of several agents, from those of each."""
    found = {tool for tools in several for tool in tools}
    return [tool for tool in READS_CLAUDE if tool in found]


def _settled(package: str, names: Iterable[str], needs_yes: dict[str, list[str]]) -> dict[str, dict]:
    """The section asink writes, once you say yes, for each of these agents that needs your own tools, from unsettled."""
    return {name: {"from": package, "tools": needs_yes[name]} for name in names if name in needs_yes}


def _will_say(changes: dict[str, dict]) -> list[str]:
    """What asink will write in agents.toml for those agents, a line for each list of tools."""
    lists: dict[str, list[str]] = {}
    for name, fields in changes.items():
        lists.setdefault(_names(fields["tools"]), []).append(name)
    return [f"{SOURCE} will say that {_and(names)} {'goes' if len(names) == 1 else 'go'} only to {tools}" for tools, names in lists.items()]


def _with_package(source: str, package: Package) -> str:
    """agents.toml with a package's section at its end, and those of _settled for its agents. Its source is the last line, for the reason in _with_changes."""
    origin, agents = package.origin, f"agents = {json.dumps(package.agents)}\n" if package.agents else ""
    rev = f"rev = {_string(origin.rev)}\n" if origin.rev else ""
    where = f"git = {_string(origin.git)}" if origin.git else f"path = {_string(origin.path)}"
    return _with_changes(source, package.changes, f"[packages.{package.name}]\n{agents}{rev}{where}\n")


def _with_changes(source: str, changes: dict[str, dict], *sections: str) -> str:
    """agents.toml with the sections given at its end, then those of _settled. from is the last line, as it differs between packages: of two sections
    that end with the same line, a merge in git keeps that line once."""
    text = with_sections(source, [*sections, *(f'[agents.{name}]\ntools = {json.dumps(fields["tools"])}\nfrom = "{fields["from"]}"\n' for name, fields in changes.items())])
    try:
        parse_sections(text.removeprefix("\ufeff"), SOURCE)
    except ValueError:
        raise ValueError(f"asink can't add a section to {SOURCE} as it's written. Write each agent and package in it as a section of its own, then run it again.") from None
    return text


def update_packages(root: Path, name: str | None, plan: Callable) -> int:
    """asink update: show what changed in the packages' folders and repositories, ask once, then copy it. Gives the exit code. A package with a problem is left as
    it is, and the others go on."""
    before = {rel: _whole(root, rel) for rel in (SOURCE, CONFIG, LOCK)}
    try:
        own_agents(root)  # so agents.toml is known to be right
        packages, lock, tools = read_packages(root), read_lock(root), load_config(root)
    except (OSError, ValueError) as error:
        raise Unchanged(problems_in(error)) from None
    if name and name not in [package.name for package in packages]:
        raise ValueError(f"{SOURCE} has no package named {_safe(name, chr(34))}. To upgrade asink itself, run asink upgrade.")
    if not packages:
        print(shown(f"There are no packages in {SOURCE}, so there's nothing to update. To upgrade asink itself, run asink upgrade.", root))
        return 0
    packages, mark = [package for package in packages if name in (None, package.name)], ai_mark()
    so_far = Update(before, lock, tools, waiting={package.name for package in packages}, visits=not mark and by_hand())
    if (addresses := [package.origin.git for package in packages if package.origin.git]) and so_far.visits and LINKS_WORK:
        _before_visits(root, addresses)
        so_far.refused = _ask_about_hosts(root, addresses)
    for package in packages:
        _update_one(root, package, so_far, plan)
        if so_far.blocked:  # nothing will be copied, so you don't read the others' text for nothing
            raise Unchanged([])
    if so_far.said and not so_far.files:
        raise Unchanged([])
    if not so_far.files and not so_far.unread:
        return so_far.code
    try:
        plan(root, files=so_far.files, skip=so_far.unread)  # with every other package, so a problem in one that was left as it is counts too
    except (OSError, ValueError) as error:
        raise Unchanged([problem for problem in problems_in(error) if problem not in so_far.said]) from None
    if loose := _loose_tools(row.loose for row in so_far.rows):
        so_far.notes.insert(0, f"{_names(loose)} may ignore some agents' limits. {unless_used(root, loose)}")  # short, since there's more on the screen than in add
    if so_far.rows or so_far.notes:
        _summary(so_far.rows, [shown(note, root) for note in so_far.notes])
    if not so_far.visits:
        raise InTerminal("update", mark, f"{_command(root, 'update')}{f' {name}' if name else ''}")
    if _agreed(shown(_question(root, so_far.rows), root)):
        _write_all(root, so_far.before, so_far.files, plan)
    return so_far.code


def _update_one(root: Path, package: Package, so_far: Update, plan: Callable) -> None:
    """Read one package, and show what changed in it. One with a problem is left as it is."""
    rel, entry = package_rel(package.name), so_far.lock.get(package.name)
    moved, offer, old = entry is not None and not package.origin.is_locked(entry.origin), None, None
    try:
        so_far.before[rel] = _whole(root, rel)
        text = package_text(root, package.name)
        old = [replace(agent, home=is_home(root)) for agent in parse_agents(text, rel)] if entry and text is not None and text_sum(text) == entry.sum else None
        if package.origin.git and LINKS_WORK and not so_far.visits:
            so_far.unread.add(package.name)
            _say(f"{package.name}: not read, since asink visits a repository only when you run it yourself, in a terminal.")
            return
        if moved:  # said before anything there is opened
            _say(shown(f"{package.name}: NEW SOURCE: {entry.origin} -> {package.origin}", root))
        if package.origin.git and not LINKS_WORK:
            raise NotHere("asink can't read links on Windows yet")
        if package.origin.git in so_far.refused:
            raise NotHere("you said no to its host")
        offer = read_origin(root, package.origin, entry.origin.rev if entry and not moved else "", package.name)
        here = changed_agents(package, offer.agents, "isn't in the package now, so")
        new = [agent for agent in offer.agents if package.agents is None or agent.name in package.agents]
        entries = so_far.lock | {package.name: Locked(replace(package.origin, rev=offer.rev), offer.version, text_sum(_text(new)), offer.commit)}
        planned = so_far.files | {LOCK: lock_text(entries)} | ({rel: _text(new)} if text != _text(new) else {})
        then = _by_name(old or [])
        changes = _settled(package.name, [agent.name for agent in new if agent.name not in package.changes and then.get(agent.name) != agent], unsettled(here, so_far.tools))
        if changes:
            planned[SOURCE] = _with_changes(so_far.files.get(SOURCE) or so_far.before[SOURCE].decode("utf-8", "surrogateescape"), changes)
            here = changed_agents(replace(package, changes=package.changes | changes), offer.agents, "")
        plan(root, files=planned, skip=so_far.waiting - {package.name})
    except NotHere as error:
        so_far.code, start, link = 1, f"{package.name}: {error}, so", bool(package.origin.git)
        gone = LOCK if not entry else rel  # with only one of the two, it was copied before
        then = "on a Mac or Linux" if not LINKS_WORK else "again, and say yes" if package.origin.git in so_far.refused else "again once asink can read it"
        do = f"run {_command(root, 'update')} {then}" if link else "put the folder there"
        if moved:
            field = "its source" if link or entry.origin.git else "path"
            line = f"{start} nothing was copied from it. {do[0].upper()}{do[1:]}, or put {field} back to {entry.origin}."
        elif not entry and text is None:
            line = (f"{start} nothing was copied from it. If it was copied before, put {PACKAGES}/ back with git. "
                    f"If not, {do}, or delete [packages.{package.name}] and each section with from for it.")
        elif old is None:
            line = f"{start} asink can't copy it again. Put {gone} back with git, or {do}."
        else:
            stays = "it stays as it is" if LINKS_WORK or not link else "update it on a Mac or Linux"
            line = f"{start} {stays}. The agents copied from it still work."
        _say_not_here(root, line, error)
        so_far.blocked = moved or old is None
        return
    except (OSError, ValueError) as error:
        problems = [problem for problem in problems_in(error) if problem not in so_far.said]
        so_far.said.update(problems)
        if problems and offer and entry and _older(offer.version, entry.version):  # the usual cause is a folder nobody brought up to date
            bring = "" if package.origin.git else "Bring that folder up to date, such as with git pull. "
            problems.insert(0, (
                f"{package.origin} has {_titled(package.name, offer.version)}, which is older than the {entry.version} here. {bring}"
                "If you do want the older one, here's what to fix first:"
            ))
        _say_problems(root, problems, getattr(error, "rows", ()))
        so_far.code, so_far.blocked = 1, moved or old is None
        return
    so_far.waiting.discard(package.name)
    same_version = entry is not None and entry.version == offer.version
    others = sorted({agent.name for agent in offer.agents} - {agent.name for agent in new})
    others = f"Not chosen here: {', '.join(others[:10])}{f' and {len(others) - 10} more' if len(others) > 10 else ''}" if others else ""
    known, rev = entry is not None and not moved, package.origin.rev
    tag_moved = known and offer.rev.startswith("refs/tags/") and offer.commit != entry.commit
    if tag_moved:
        _say(f"{package.name}: {rev} MOVED, or someone changed the lock here. A version isn't meant to change, so find out why before you say yes.",
             rows=[f"It was at {entry.commit}", f"Now it's at {offer.commit}"])
    elif old is not None and _by_name(old) == _by_name(new) and same_version and not moved:
        fixed = offer.rev and not offer.rev.startswith("refs/heads/")
        stays = f" It stays at {rev[:12] if COMMIT.fullmatch(rev) else rev}. For another version, change its rev in {SOURCE}, then run {_command(root, 'update')}." if fixed else ""
        _say(shown(f"{_titled(package.name, offer.version)}: nothing new.{stays}{f' {others}' if others else ''}", root))
        return
    theirs = _by_name(offer.agents)
    edited = entry is not None and offer.commit != "" and offer.commit == entry.commit and any(theirs.get(agent.name) != agent for agent in old or [])
    if edited:
        _say(f"{package.name}: still at {offer.commit[:12]}, but the text in this project isn't what's there. Someone changed it here.")
    so_far.lock, so_far.files = entries, planned
    title = _titled(package.name, offer.version)
    if entry and not same_version:
        title = f"{package.name} {entry.version or 'without a version'} -> {offer.version or 'without a version'}"
    _say(shown(f"{title}, from {_from(offer, package.origin, first=not known)}", root))
    if not known and COMMIT.fullmatch(rev):
        _say(ANY_COPY)
    if old is None:
        lost = f"{LOCK} {'is missing' if so_far.before[LOCK] is None else f'has no {package.name}'}" if not entry else f"{rel} isn't as asink copied it"
        print(shown(f"{rel} isn't there yet, so all of it is new." if text is None else f"{lost}, so all of it is shown as new.", root))
    changed = _show_changes(package, old or [], new, here, so_far.tools)
    goes = lambda agent: [tool for tool in so_far.tools if goes_to(agent, tool)]
    fresh = [now for agent, now in zip(new, here) if not (was := then.get(agent.name)) or LIMITS(was) != LIMITS(agent) or goes(_as_here(package, was)) != goes(now)]  # or you've seen the notes before
    so_far.rows += changed
    if tag_moved:
        so_far.rows.append(Row("MOVED", package.name, f"{rev}, or the lock was changed. Find out why first."))
    if offer.version and same_version and not edited and any(row.kind in ("CHANGED", "CAN DO MORE") for row in changed):  # not if you only chose others
        so_far.rows.append(Row("SAME VERSION", package.name, f"{offer.version}, though the text changed"))
    if entry and _older(offer.version, entry.version):
        so_far.rows.append(Row("OLDER", package.name, f"{entry.version} -> {offer.version}"))
    so_far.notes += [*([others] if others else []), *(f"{line}." for line in [*left_out(fresh, so_far.tools), *_will_say(changes)])]


def _older(version: str, other: str) -> bool:
    """Whether a version comes before the other, if both are only numbers with dots between them."""
    if not all(re.fullmatch(r"\d+(\.\d+)*", one) for one in (version, other)):
        return False
    return next((one < two for one, two in zip_longest(*(map(int, one.split(".")) for one in (version, other)), fillvalue=0) if one != two), False)


def _show_changes(package: Package, old: list[Agent], new: list[Agent], here: list[Agent], tools: list[str]) -> list[Row]:
    """Print what changed in a package's agents, and give their rows for the summary. here is new, with your changes, and those you're asked about."""
    was, rows = _by_name(old), []
    compare = sum(len(_lines(was.get(agent.name))) * len(_lines(agent)) for agent in new) <= MOST_COMPARED
    for agent, now in zip(new, here):
        then = was.pop(agent.name, None)
        if then != agent:
            show_text(agent.name, then, agent, compare)
            rows.append(_row(then, agent, then and _as_here(package, then), now, tools))
    for agent in was.values():
        show_text(agent.name, agent, None)
        rows.append(_row(agent, None, None, None, tools))
    return rows


def _by_name(agents: list[Agent]) -> dict[str, Agent]:
    return {agent.name: agent for agent in agents}


def _as_here(package: Package, agent: Agent) -> Agent:
    """An agent of a package with your changes, or without them if they only fit what's new in the package."""
    fields = package.changes.get(agent.name)
    try:
        return changed_agents(replace(package, agents=None, changes={agent.name: fields} if fields else {}), [agent], "")[0]
    except ValueError:
        return agent


def _say_not_here(root: Path, line: str, error: NotHere) -> None:
    """Say that a package isn't here. What git said about a repository goes with it, as an error."""
    if error.rows:
        _say(f"asink: {shown(line, root)}", sys.stderr, error.command, error.rows)
    else:
        _say(shown(line, root))


def _say_problems(root: Path, problems: list[str], rows: Iterable[str]) -> None:
    for problem in problems:
        _say(f"asink: {shown(problem, root)}", sys.stderr, rows=rows)
