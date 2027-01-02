"""asink's own files, .asink/agents.toml, .asink/agents.local.toml and .asink/config.toml: reading and checking them. Also the agents from packages,
whose text is in .asink/agent-packages/, checked against the lock there, with your changes to them."""

from __future__ import annotations

import hashlib
import json
import re
import tomllib
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping
from dataclasses import dataclass, field, replace
from itertools import islice
from pathlib import Path

from .paths import FIRST_TOOLS, FORMATS, PACKAGES, READS_CLAUDE, TOOLS, Coded, _command, _from_home, _inside, _message, _named, _reason, _short, _start, is_home, reworded

SOURCE = ".asink/agents.toml"
# Agents in .asink/agents.local.toml are synced like the others, with .local in each
# copy's name, so a few .gitignore lines keep the file and its copies out of git.
LOCAL_SOURCE = ".asink/agents.local.toml"
LOCAL = ".local"
CONFIG = ".asink/config.toml"
LOCK = f"{PACKAGES}/lock.toml"  # where each package's text came from, and its hash
FILES = ("agents.toml", "config.toml", ".asink/agents.toml", ".asink/config.toml")  # all that asink opens in a package
MOST_SOURCE = 1024 * 1024  # bytes in any of them, since asink hook reads agents.toml before every shell command
MOST_PARTS = 50  # in one TOML key or [header], with dots between them. Python's reader takes time that grows with their number squared.
MOST_PROBLEMS, MOST_SAID = 20, 2000  # reported at once, and characters in each, which only a name or list made to be long reaches
# TOML's strings and comments, whose dots aren't between the parts of a key. An unfinished string runs to the end of the text, where
# Python's reader stops too. Each ++ and *+ never goes back over what it matched, so this reads any text once.
TOML_TEXT = re.compile(
    r'''"{3}(?:[^"\\]++|\\.|"(?!""))*+(?:"{3,5}|.*)|'{3}(?:[^']++|'(?!''))*+(?:'{3,5}|.*)'''
    r'''|"(?:[^"\\\n]++|\\.)*+(?:"|.*)|'[^'\n]*+(?:'|.*)|#[^\n]*+''', re.DOTALL
)
# The fields an [agents.<name>] section can have, and their types.
FIELDS = {  # in the order an agent lists them
    "description": str, "readonly": bool, "can": list, "mcp": list, "model": dict, "tools": list, "instructions": str,
}
REQUIRED = ["description", "instructions"]
ONE_LIMIT = "has both readonly and can. Delete the readonly line: can already sets the limits."
NEEDS_CAN = "mcp needs can, such as can = [\"read\"]. Without it, the agent already has every MCP server you've set up."
CHANGES = ("readonly", "can", "mcp", "model", "tools")  # what a section with from can set for a package's agent, beside from itself
# What an agent can do beyond reading, as can lists it.
WORDS = ("edit", "shell", "web", "agents")
DOES = {"edit": "edit files", "shell": "run commands", "web": "use the web", "agents": "start other agents"}  # what each lets an agent do, in words
ANTIGRAVITY_MODELS = ("inherit", "flash", "pro")
NEWER = "If it's from a newer asink, run asink upgrade."  # ends an error for a name asink doesn't know, if it has no better hint
# What to say of a tool that asink has no entry for, and why it needs none.
NOT_TOOLS = {
    "mecatl": "asink writes no agents for Mecatl, since it reads Claude Code's copies, and keeps their limits. Choose claude-code instead.",
    "openclaw": "asink writes no agents for OpenClaw, since it reads no agent files. It already uses your skills in ~/.agents/skills/.",
}

NAME = re.compile(r"[a-z0-9][a-z0-9-]*")  # the whole name, with fullmatch: $ would let a final newline through
# Names Windows keeps for devices, with an extension after them too, so con.md is the console there, not a file.
WINDOWS_DEVICE = re.compile(r"con|prn|aux|nul|com[0-9]|lpt[0-9]")
VERSION = re.compile(r"[A-Za-z0-9.+-]{1,32}")  # a package's
MOST_ABOUT = 200  # characters in a package's description
MOST_NAME = 64  # in its name, and in those of its agents and the MCP servers they use
OWN_AGENT = "https://github.com/stevethetechguy/asink-cli/blob/main/docs/packages.md#make-an-agent-your-own"  # the steps, for any change to a package's agent
MOST_PACKAGES = 100  # in a project, since every sync reads each one's text
MOST_LINKS = 20  # of those, from a link, since asink update visits each one
MOST_ADDRESS, MOST_REV = 200, 100  # characters
# An address, in the only form that git is given and a message repeats: what comes before the host, the host, and what comes after it. So it has no
# login, no letters that look like others, and no .. that leads to another repository than the one you see.
_HOST, _USER, _PART = r"[A-Za-z0-9][A-Za-z0-9.-]*", r"[A-Za-z0-9._][A-Za-z0-9._-]*", r"(?!\.\.?(?:/|\Z))(?:[A-Za-z0-9._~+-]|%20)+"
ADDRESS = re.compile(
    rf"(?P<before>https://|ssh://(?:{_USER}@)?)(?P<host>{_HOST})(?P<after>(?::[0-9]{{1,5}})?(?:/{_PART})+)"
    rf"|(?P<user>{_USER}@)(?P<name>{_HOST})(?P<path>:/?{_PART}(?:/{_PART})*)"
)
REV = re.compile(rf"(?!-|refs/)[A-Za-z0-9._+/@-]{{1,{MOST_REV}}}")
HAS_LOGIN = "the address has a login in it, which would be committed. Take it out: git uses the login it has already."
COMMIT = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")  # a full id, in a repository with SHA-1 or SHA-256
# An MCP server's name. "__" ends the server's name in Claude Code's names for its tools, so a _ is only ever
# between other characters: github_ would give mcp__github___*, which could match the server github's too.
SERVER = re.compile(r"[A-Za-z0-9-]+(?:_[A-Za-z0-9-]+)*")
# Git's <<<<<<< and >>>>>>> lines. "=======" alone is left out: Markdown uses it under headings.
# Inside an instructions block, these lines would still be valid TOML, so they're checked first.
CONFLICT_MARKER = re.compile(r"^(<{7}|>{7})( |$)", re.MULTILINE)

# Characters a person can't see but an AI reads, which can hide words from whoever reviews an agent: controls but for tabs, line breaks and form feeds,
# those that change the text's direction, Unicode's tags, and others with no width, or blank. Some are part of ordinary text, so each of
# these is fine once: after a letter in a script from Arabic to Khmer and the like, or between ASCII and such a letter, one that shapes or
# splits words; between two emoji, the one that joins them; after a symbol, one that picks how it's drawn; and anywhere, a soft hyphen or a
# left-to-right mark. hidden_characters allows a right-to-left mark too, where it belongs. From U+40000 on, Unicode has only tags, variants
# of characters, and codes it gives no meaning.
_LETTERS = r"\u0620-\u109f\u1780-\u17b3\u17b6-\u17ff\u1820-\u18aa\u1900-\u1cff\ua800-\uabff\U00011000-\U00011fff"
_EMOJI = r"\u2190-\u21ff\u2300-\u23ff\u2460-\u27bf\u2900-\u2bff\U0001f000-\U0001faff"
HIDDEN = re.compile(
    r"[\x00-\x08\x0b\x0e-\x1f\x7f-\x9f\u00ad\u034f\u061c\u070f\u115f\u1160\u17b4\u17b5\u180b-\u180f\u200b-\u200f\u2028-\u202e\u2060-\u206f"
    r"\u3164\ufe00-\ufe0f\ufeff\uffa0\ufff0-\ufffb\U0001bca0-\U0001bca3\U0001d173-\U0001d17a\U00040000-\U0010ffff]"
    r"(?<!(?<![\u00ad\u200e\u200f])[\u00ad\u200e])"
    rf"(?<![{_LETTERS}][\u200b-\u200d\u180b-\u180f])(?<![!-~\u00bb][\u200b-\u200d](?=[{_LETTERS}]))"
    rf"(?<![{_EMOJI}\ufe0f]\u200d(?=[{_EMOJI}]))"
    rf"(?<![#*0-9\u00a9\u00ae\u203c\u2049\u2122\u2139\u3030\u303d\u3297\u3299{_EMOJI}][\ufe0e\ufe0f])"
)

RIGHT_TO_LEFT = re.compile(r"(?<![\u00ad\u200e\u200f])\u200f(?![\u00ad\u200e\u200f])")  # one mark, not beside another

# How keys that services give out start. No list can be complete.
KEY = re.compile(
    r"(?<![A-Za-z0-9])(?:gh[opusr]_[A-Za-z0-9]{8}|github_pat_\w{8}|glpat-[\w-]{8}|xox[a-z]-[\w-]{8}|shp(?:at|ca|pa|ss)_[A-Za-z0-9]{8}"
    r"|(?:AKIA|ASIA)(?=[A-Z]*\d)[A-Z0-9]{16}(?![A-Za-z0-9])|AIza[\w-]{8}|ya29\.[\w-]{8}|SG\.[\w-]{16,}\.[\w-]{16}|eyJ[\w-]{8})|-----BEGIN"
)
# Starts that are also how ordinary names begin, as in sk-learn and npm_config_registry, so what follows must look random too, or be about as
# long as a key with no break in it.
KEY_OR_WORD = re.compile(r"(?<![A-Za-z0-9])(?:sk|npm|hf|gsk|pypi|xai|xapp|tvly|figd|ntn|glsa|dop_v1|lin_api|whsec|[srp]k_(?:live|test))[_-]([\w-]+)")
_LONG = re.compile(r"(?=[A-Za-z]{0,23}\d)[A-Za-z0-9]{24}")
UUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", re.IGNORECASE)


# Keys pasted where a name belongs.

NOT_SHOWN = "What's there isn't shown, in case it's a secret."


def random_looking(text: str, least: int = 20) -> bool:
    """Whether text has a long run of letters and digits that switches between capitals, small letters and digits as often as
    a random key does: every 2 or 3 characters. In words, such as OAUTH2CLIENTCREDENTIALS, a run of one kind is longer."""
    runs = re.findall(rf"[A-Za-z0-9]{{{least},}}", text)
    return any(re.search(r"\d", run) and len(run) < 4 * len(re.findall(r"[A-Z]?[a-z]+|[A-Z]+|\d+", run)) for run in runs)


def has_key(text: str) -> bool:
    return bool(KEY.search(text)) or any(random_looking(rest, 16) or _LONG.search(rest) for rest in KEY_OR_WORD.findall(text))


def _safe(name: str, quote: str = "") -> str:
    """A name from asink's own files, for a message, as _named gives it, unless it could be a key. Hiding a name costs less than
    refusing one, so any long run of letters and digits counts."""
    hidden = has_key(name) or UUID.search(name) or re.search(r"(?=[A-Za-z]{0,15}\d)[A-Za-z0-9]{16}", name)
    return "(not shown, in case it's a key)" if hidden else _named(name, quote)


def told(name: str) -> str:
    """A name from asink's own files, for asink check --json: as it is, unless it's long or could be a key, and then as a message gives it."""
    return name if _safe(_short(name)) == _named(name) else _safe(_short(name))


def named_character(char: str) -> str:
    """A character you can't see, by its code and its name in Unicode, if it has one."""
    import unicodedata  # only here, since asink hook loads this module before every shell command

    name = unicodedata.name(char, "")
    return f"the invisible character U+{ord(char):04X}{f' ({name})' if name else ''}"


def _without_marks(found: re.Match[str]) -> str:
    """A line with a space for each right-to-left mark, if it has a right-to-left letter. On any other line a mark is left in, since there it
    only changes the order the words show in, so that "Do not run it" could be "run it Do not" to an AI."""
    import unicodedata

    line = found.group()
    if "\u200f" in line and any(char.isalpha() and unicodedata.bidirectional(char) in ("R", "AL") for char in line):
        return RIGHT_TO_LEFT.sub("\xa0", line)
    return line


def hidden_characters(text: str, where: str) -> Iterator[str]:
    """A problem for each line of text with HIDDEN characters in it. where is what the text is, for "line 2 of instructions"."""
    if "\u200f" in text:
        text = re.sub(r"[^\n\r\f]+", _without_marks, text)  # an agent's \r starts a line in its copies, and a terminal shows \f as one
    line, start, found = 1, 0, HIDDEN.search(text)
    while found:
        line += text.count("\n", start, found.start())
        start = text.find("\n", found.start())
        start = len(text) if start < 0 else start
        more = sum(1 for _ in HIDDEN.finditer(text, found.end(), start))
        others = f", and {more:,} more like it" if more else ""
        yield Coded(f"line {line}{where} has {named_character(found.group())}{others}, which an AI reads but you can't see. Take {'them' if more else 'it'} out.", "hidden-character")
        found = HIDDEN.search(text, start)


class NotTOML(ValueError):
    """What Python's reader says is wrong with TOML."""


def toml_reason(error: Exception) -> str:
    """What's wrong with TOML, which can name a key you wrote twice. If that looks like a secret, only where it is."""
    reason = _reason(error)
    if _safe(reason) == _named(reason):
        return reason
    where = re.search(r"\(at [^()]*\)$", reason)
    return f"a mistake {where.group() if where else 'in it'}, not shown, in case it's a key"


def load_toml(text: str, parse_float: Callable[[str], object] = float) -> dict:
    """What TOML says, or a ValueError that says what's wrong with it. asink reads all its TOML here, so a key of thousands of parts,
    as a cloned repository could commit, is refused before Python's reader, which would take minutes over it."""
    bare = TOML_TEXT.sub(lambda found: "\n" * found.group().count("\n"), text)  # so a line keeps its number
    for number, line in enumerate(bare.split("\n"), 1):
        if line.count(".") >= MOST_PARTS and any(key.count(".") >= MOST_PARTS for key in re.split(r"[=,\[\]{}]", line)):
            raise ValueError(f"a key or [header] has more than {MOST_PARTS} parts with dots between them (at line {number})")
    try:
        return tomllib.loads(text, parse_float=parse_float)
    except tomllib.TOMLDecodeError as error:
        raise NotTOML(toml_reason(error)) from None
    except RecursionError as error:
        raise ValueError(toml_reason(error)) from None
    except ValueError:  # Python's own, for a whole number of over 4,300 digits
        raise ValueError("a number is too long") from None


def load_own(text: str, filename: str) -> dict:
    """The TOML of one of asink's own files, or an error that names the file, and says which line is wrong before Python's reason."""
    try:
        return load_toml(text)
    except NotTOML as error:
        reason, line = str(error), re.search(r"\(at line (\d+)", str(error))
        bare = TOML_TEXT.sub("", text.split("\n")[int(line[1]) - 1]) if line else ""
        lower = ", and write true or false in lowercase" if re.search(r"\b(True|False)\b", bare) else ""
        hint = "" if reason.startswith(("Cannot", "Duplicate")) else f"Check its quotes and brackets{lower}. "  # those are for a name that's there twice
        raise ValueError(Coded(f"{filename}: {f'line {line[1]}' if line else 'this'} isn't valid TOML. {hint}{reason[0].upper()}{reason[1:]}", "toml-invalid", filename)) from None
    except ValueError as error:
        raise ValueError(Coded(f"{filename}: {error}", "toml-invalid", filename)) from None


# Problems, which are reported together.


class Problems(ValueError):
    """Several problems, each with a line of its own where there's room for one."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__(" ".join(problems))
        self.problems = problems


class Unenforced(Problems):
    """Agents with limits that a tool they go to can't enforce."""


def refuse(problems: Iterable[str], kind: type[Problems] = Problems) -> None:
    """An error if there are any problems, with the first MOST_PROBLEMS. It looks for no more, so a file full of them takes no longer."""
    found = list(islice(problems, MOST_PROBLEMS + 1))
    if len(found) > MOST_PROBLEMS:
        found[MOST_PROBLEMS:] = [Coded(f"There are more than {MOST_PROBLEMS} problems. Fix these to see the rest.", "more-problems")]
    if found:
        raise kind([problem if len(problem) <= MOST_SAID else reworded(problem, f"{problem[:MOST_SAID]}...") for problem in found])


def problems_in(error: Exception) -> list[str]:
    """Each problem an error has, as a message."""
    return error.problems if isinstance(error, Problems) else [_message(error)]


# Reading .asink/agents.toml.


@dataclass(frozen=True)
class Agent:
    name: str
    description: str
    readonly: bool
    instructions: str
    local: bool = False
    tools: tuple[str, ...] = ()  # empty: every tool in config.toml
    can: tuple[str, ...] | None = None  # the WORDS it lists, or None without can
    mcp: tuple[str, ...] | None = None  # MCP servers' names, or None without mcp
    model: dict[str, str] = field(default_factory=dict)  # by tool
    written: tuple[str, ...] = field(default=(), compare=False)  # can as you wrote it, for messages
    package: str = field(default="", compare=False)  # the package it's from, or "" for your own
    placed: bool = field(default=False, compare=False)  # for a package's, whether your own tools say where it goes
    servers: tuple[str, ...] = field(default=(), compare=False)  # for a package's, the MCP servers that only you let it use
    home: bool = field(default=False, compare=False)  # whether it's for your home folder, so for every project

    @property
    def limited(self) -> bool:
        return self.readonly or self.can is not None

    @property
    def stem(self) -> str:
        return f"{self.name}{LOCAL}" if self.local else self.name


def parse_sections(text: str, filename: str, fix: str = "Resolve the conflict, then run asink sync.") -> dict:
    """An agents file's TOML, or an error that says what's wrong with it. fix is what to do about a merge conflict."""
    text = text.replace("\r\n", "\n")
    if CONFLICT_MARKER.search(text):
        raise ValueError(Coded(f"{filename}: has merge conflict markers. {fix}", "merge-conflict", filename))
    return load_own(text, filename)


def _near(name: str, names: list[str]) -> str | None:
    """The one of names that this is probably a typo of."""
    import difflib  # only here, since asink hook loads this module before every shell command

    return next(iter(difflib.get_close_matches(_short(name).lower(), names, 1, 0.8)), None)


def parse_agents(text: str, filename: str = SOURCE, local: bool = False, home: bool = False) -> list[Agent]:
    """The agents in an agents file, or an error with every problem in it. Only the one in your home folder can have [mcp.<name>],
    [hooks.<name>] and [permissions.<name>] sections too, which mcp.py, hooks.py and permissions.py read."""
    data = parse_sections(text, filename)
    refuse(problem.within(filename) for problem in _problems(data, filename, local, home))
    agents = []
    for name, fields in data.get("agents", {}).items():
        if "from" in fields:  # it only changes a package's agent, which load_agents reads
            continue
        # \r\n and \r, as escapes can write them, become \n, as a copy is read back: by asink, which
        # would see a hand edit, and by Codex, whose TOML can't hold a lone \r.
        instructions = fields["instructions"].replace("\r\n", "\n").replace("\r", "\n")
        # Spaces at the ends of lines, and blank lines at the end, go: whitespace fixers such as pre-commit's
        # would take them out of the copies, which asink would then see as edited by hand.
        instructions = re.sub(r"(?<![ \t\v\f])[ \t\v\f]+$", "", instructions, flags=re.MULTILINE).rstrip("\n") + "\n"
        agents.append(Agent(name, fields["description"], instructions=instructions, local=local, **{"readonly": False, **_given(fields)}))
    return agents


def _given(fields: dict) -> dict:
    """Those of CHANGES that a section sets, as an Agent has them. readonly and can are one limit, so either replaces both."""
    given = {}
    if fields.keys() & {"readonly", "can"}:
        given["readonly"] = fields.get("readonly", False)
        given["can"] = tuple(word for word in WORDS if word in fields["can"]) if "can" in fields else None
        given["written"] = tuple(dict.fromkeys(fields.get("can", ())))
    if "mcp" in fields:
        given["mcp"] = tuple(dict.fromkeys(fields["mcp"]))
    if "model" in fields:
        given["model"] = fields["model"]
    if "tools" in fields:
        given["tools"] = tuple(fields["tools"])
    return given


def _problems(data: dict, filename: str, local: bool, home: bool) -> Iterator[str]:
    """Each problem in an agents file, in the order it's there, found as it's asked for."""
    for key in data:
        if key == "skills":
            yield from _check_skills(data[key], filename, local)
        elif key == "packages":
            yield from _check_packages(data[key], filename, local)
        elif key in ("mcp", "hooks", "permissions") and home:
            continue
        elif key == "mcp":
            yield Coded(
                f"{filename}: MCP servers can't be defined in a project, since a definition starts a program, and a cloned repository could "
                "bring one. Define them in [mcp.<name>] sections in ~/.asink/agents.toml, then run asink sync --global.",
                "section-not-allowed",
            )
        elif key == "hooks":
            yield Coded(
                f"{filename}: hooks can't be defined in a project yet. Define them in [hooks.<name>] sections in ~/.asink/agents.toml, "
                "then run asink sync --global.",
                "section-not-allowed",
            )
        elif key == "permissions":
            yield Coded(
                f"{filename}: permissions can't be set in a project, since a cloned repository could allow its own code to run without asking you. "
                "Set them in [permissions.<name>] sections in ~/.asink/agents.toml, then run asink sync --global.",
                "section-not-allowed",
            )
        elif key != "agents" and _near(key, ["agents"]):
            yield Coded(f"{filename}: unknown section {_safe(key, "'")}. An agent starts with [agents.<name>], such as [agents.reviewer].", "section-unknown")
        elif key != "agents" and _like_an_agent(key, data[key]):
            yield Coded(f"{filename}: unknown section {_safe(key, "'")}. For an agent, write [agents.{key.lower()}].", "section-unknown")
        elif key != "agents":
            yield Coded(
                f"{filename}: unknown section {_safe(key, "'")}. Agents go in [agents.<name>] sections, [skills] turns on copying skills, "
                f"packages go in [packages.<name>] sections, and MCP servers, hooks and permissions go in [mcp.<name>], [hooks.<name>] and [permissions.<name>] sections in ~/.asink/agents.toml. {NEWER}",
                "section-unknown",
            )
    sections = data.get("agents", {})
    if not isinstance(sections, dict):
        yield Coded(f"{filename}: agents must be [agents.<name>] sections", "section-invalid")
        return
    for name, fields in sections.items():
        where = f"{filename}: [agents.{_safe(_short(name))}]"
        yield from (problem.within(agent=told(name)) for problem in _check_agent(name, fields, where, data.get("packages"), local))


def _check_agent(name: str, fields: object, where: str, packages: object, local: bool) -> Iterator[Coded]:
    """Each problem in an agent's section."""
    if problem := name_problem(name):
        yield Coded(f"{where}: {problem}", "name-invalid")
    if not isinstance(fields, dict):
        yield Coded(f"{where}: must be a section, with fields on the lines below it", "section-invalid")
        return
    if "from" in fields:
        yield from _check_from(_safe(_short(name)), fields, where, packages, local)
        return
    missing, meant = [key for key in FIELDS if key not in fields], set()
    for key, value in fields.items():
        if key not in FIELDS and (near := _near(key, missing)):
            meant.add(near)
            yield Coded(f"{where}: unknown field {_safe(key, "'")}. Did you mean {near}?", "field-unknown", field=told(key))
        elif key not in FIELDS:
            yield Coded(f"{where}: unknown field {_safe(key, "'")}. The fields are {', '.join(FIELDS)}. {NEWER}", "field-unknown", field=told(key))
        elif key in FIELD_CHECKS:
            yield from (problem.within(field=key) for problem in FIELD_CHECKS[key](value, where))
        elif not isinstance(value, FIELDS[key]):
            yield Coded(f"{where}: {key} must be {'true or false' if FIELDS[key] is bool else 'text'}", "field-invalid", field=key)
        elif FIELDS[key] is str:
            yield from (problem.reworded(f"{where}: {problem}").within(field=key) for problem in hidden_characters(value, f" of {key}"))
    for key in REQUIRED:
        if key not in meant and isinstance(value := fields.get(key, ""), str) and not value.strip():
            yield Coded(f"{where}: needs {key}", "field-missing", field=key)
    if "readonly" in fields and "can" in fields:
        yield Coded(f"{where}: {ONE_LIMIT}", "fields-conflict", field="readonly")
    if "mcp" in fields and fields.get("readonly", False) is False and "can" not in fields and not meant & {"readonly", "can"}:
        yield Coded(f"{where}: {NEEDS_CAN}", "mcp-without-can", field="mcp")


def name_problem(name: str) -> str | None:
    """What's wrong with the name of an agent or a package, both of which become names of files."""
    if not NAME.fullmatch(name):
        return "a name is lowercase letters, digits and hyphens"
    return "Windows keeps that name for a device, so its copies can't be files there" if WINDOWS_DEVICE.fullmatch(name) else None


def package_name_problem(name: str) -> str | None:
    """What's wrong with a package's name, which also has a limit, since a folder has it."""
    return name_problem(name) or (f"a package's name has at most {MOST_NAME} characters" if len(name) > MOST_NAME else None)


def _check_from(agent: str, fields: dict, where: str, packages: object, local: bool) -> Iterator[str]:
    """What's wrong with a section that changes a package's agent, as far as it says itself. changed_agents checks it against the agent."""
    if local:
        yield Coded(f"{where}: from works only in {SOURCE}, since the copies of a package's agents are committed", "field-not-allowed", field="from")
        return
    name = fields["from"]
    known = isinstance(name, str) and isinstance(packages, dict) and name in packages
    if not isinstance(name, str):
        yield Coded(f'{where}: from must be the name of a package, such as from = "my-agents"', "field-invalid", field="from")
    elif not known:
        yield Coded(f"{where}: from names {_safe(name, '"')}, but there's no [packages.{_safe(_short(name))}]. Delete this section, or add the package.", "package-unknown", field="from")
    for key, value in fields.items():
        if key in FIELD_CHECKS:
            yield from (problem.within(field=key) for problem in FIELD_CHECKS[key](value, where))
        elif key == "readonly" and not isinstance(value, bool):
            yield Coded(f"{where}: readonly must be true or false", "field-invalid", field=key)
        elif key in REQUIRED and known:  # or there's no package to copy it from, which the error above says
            yield Coded(f"{where}: {key} comes from the package {_safe(_short(name))}. To write your own, make {agent} your own agent: {OWN_AGENT}", "field-not-allowed", field=key)
        elif key not in ("from", *CHANGES, *REQUIRED):
            yield Coded(f"{where}: unknown field {_safe(key, "'")}. With from, the fields are {', '.join(CHANGES)}. {NEWER}", "field-unknown", field=told(key))
    if "readonly" in fields and "can" in fields:
        yield Coded(f"{where}: {ONE_LIMIT}", "fields-conflict", field="readonly")


def _check_packages(packages: object, filename: str, local: bool) -> Iterator[str]:
    if local:
        yield Coded(f"{filename}: packages can't be local, since their agents are committed. Put them in {SOURCE}.", "section-not-allowed")
        return
    if not isinstance(packages, dict):
        yield Coded(f"{filename}: packages must be [packages.<name>] sections", "section-invalid")
        return
    if len(packages) > MOST_PACKAGES:
        yield Coded(f"{filename}: has over {MOST_PACKAGES} packages, more than asink reads. Take some out.", "too-many")
        return
    if sum(isinstance(fields, dict) and "git" in fields for fields in packages.values()) > MOST_LINKS:
        yield Coded(f"{filename}: has over {MOST_LINKS} packages from links, more than asink reads. Take some out.", "too-many")
        return
    for name, fields in packages.items():
        where = f"{filename}: [packages.{_safe(_short(name))}]"
        if problem := package_name_problem(name):
            yield Coded(f"{where}: {problem}", "name-invalid")
        fields = fields if isinstance(fields, dict) else {}
        unknown = fields.keys() - {"path", "git", "rev", "agents"}
        for key in unknown:
            yield Coded(f"{where}: unknown field {_safe(key, "'")}. The fields are path, git, rev and agents. {NEWER}", "field-unknown", field=told(key))
        yield from (problem.reworded(f"{where}: {problem}") for problem in _check_origin(fields, bool(unknown)))
        agents = fields.get("agents", ["all"])
        if not isinstance(agents, list) or not agents or not all(isinstance(agent, str) and NAME.fullmatch(agent) for agent in agents):
            yield Coded(f'{where}: agents must be a list of names of agents in the package, such as ["reviewer"]. Without it, you get all of them.', "field-invalid", field="agents")


def _check_origin(fields: dict, unknown: bool) -> Iterator[str]:
    """What's wrong with where a package's section says it's from. unknown is whether it has a field a newer asink may know, in place of path or git."""
    if "git" in fields:
        if "path" in fields:
            yield Coded("has both path and git. A package is from one place, so take one of them out.", "fields-conflict", field="git")
        try:
            read_address(fields["git"])
        except ValueError as error:
            yield Coded(str(error), "field-invalid", field="git")
    else:
        path = fields.get("path", "." if unknown else None)
        if not isinstance(path, str) or not path.strip() or not path.isprintable():  # no line break, or character you can't see, is printable
            yield Coded('needs path, the folder the package is in, such as path = "../my-agents", or git, the address of its repository', "field-invalid" if "path" in fields else "field-missing", field="path")
        elif is_address(path):
            yield Coded('path is a link. Write it as git = "...", in place of path.', "field-invalid", field="path")
    if "rev" in fields and "git" not in fields and not unknown:
        yield Coded("rev goes only with git, the address of a repository", "fields-conflict", field="rev")
    elif "rev" in fields and not (isinstance(fields["rev"], str) and REV.fullmatch(fields["rev"])):
        yield Coded(f'rev must be a tag, a branch or a full commit id, such as rev = "v1.0.0": up to {MOST_REV} plain characters, without refs/ in front', "field-invalid", field="rev")


def read_address(text: object) -> str:
    """The address of a repository, with its host in lowercase. An error if it isn't as ADDRESS says, which never repeats it, since it may have a login."""
    if not isinstance(text, str) or not text:
        raise ValueError("the address must be a git repository's, such as https://github.com/you/my-agents")
    if len(text) > MOST_ADDRESS:
        raise ValueError(f"the address has over {MOST_ADDRESS} characters, more than asink takes")
    if has_key(text):  # anywhere in it
        raise ValueError(HAS_LOGIN)
    if found := ADDRESS.fullmatch(text):
        if page := re.fullmatch(r"(https://[^/]+/.+?)(?:/-)?/(?:tree|blob|commit|releases/tag)/.+", text):
            raise ValueError(f"the address is a page in the repository. The repository's own is {read_address(page[1])}")
        before, host, after = (one or other for one, other in zip(found.group("before", "host", "after"), found.group("user", "name", "path")))
        return f"{before}{host.lower()}{after}"
    kind, there, rest = text.partition("://")
    if (there and kind not in ("https", "ssh")) or re.match(r"[\w+.-]+::", text):
        raise ValueError("the address must start with https:// or ssh://, or be like git@github.com:you/my-agents. asink reads no other kind: "
                         "some can be changed on the way, and some run a command.")
    login = (rest if there else text).partition("/")[0].rpartition("@")[0]
    if ":" in login or login and kind == "https":
        raise ValueError(HAS_LOGIN)
    if not there and not login:
        raise ValueError("the address isn't whole. Write all of it, such as https://github.com/you/my-agents")
    raise ValueError("the address can have only plain letters, digits, . and - in its host, and also / _ ~ + and %20 after it, with no .. or empty part")


def is_address(text: str) -> bool:
    """Whether text is a link, such as https://..., git@host:path or github.com/..., and not a folder. It can hold a token, so no message repeats it."""
    return "://" in text or bool(re.match(r"[^/\\]+@|[\w-]+(\.[\w-]+)*\.(com|org|net|io|dev)[:/]", text))


def _like_an_agent(name: str, section: object) -> bool:
    """Whether a section seems to be an agent's, without the agents. before its name: it's empty, or has a field only an agent does."""
    named = NAME.fullmatch(name.lower()) and _safe(_short(name)) == name
    return bool(named) and isinstance(section, dict) and (not section or bool(section.keys() & (FIELDS.keys() - {"mcp", "tools"})))


def _check_skills(skills: object, filename: str, local: bool) -> Iterator[str]:
    if local:
        yield Coded(f"{filename}: skills can't be local, since their copies are committed. Put [skills] in {SOURCE}.", "section-not-allowed")
        return
    for key in skills if isinstance(skills, dict) else ():
        if key != "copy":
            yield Coded(f"{filename}: [skills]: unknown field {_safe(key, "'")}. The only field is copy. {NEWER}", "field-unknown", field=told(key))
    if not isinstance(skills, dict) or not isinstance(skills.get("copy"), bool):
        yield Coded(f"{filename}: [skills]: needs copy = true, to copy the skills in .agents/skills to Claude Code, or copy = false.", "field-invalid" if isinstance(skills, dict) and "copy" in skills else "field-missing", field="copy")


def _check_can(can: object, where: str) -> Iterator[str]:
    if not isinstance(can, list) or not all(isinstance(word, str) for word in can):
        yield Coded(f'{where}: can must be a list of words, such as ["read", "shell"]', "field-invalid")
        return
    for word in dict.fromkeys(can):
        if word not in (*WORDS, "read"):  # read is what every agent can do, so listing it changes nothing
            yield Coded(f"{where}: can has {_safe(word, '"')}. The words are read, edit, shell, web and agents, and reading is always allowed. {NEWER}", "word-unknown")


def _check_mcp(mcp: object, where: str) -> Iterator[str]:
    if isinstance(mcp, dict) or isinstance(mcp, list) and any(isinstance(server, dict) for server in mcp):
        yield Coded(
            f"{where}: mcp has a server definition. Define the server in an [mcp.<name>] section in ~/.asink/agents.toml, "
            "or in each tool's own settings, then list its name here.",
            "field-invalid",
        )
        return
    if not isinstance(mcp, list) or not all(isinstance(server, str) for server in mcp):
        yield Coded(f'{where}: mcp must be a list of MCP server names, such as ["github"]', "field-invalid")
        return
    for server in dict.fromkeys(mcp):
        if has_key(server) or random_looking(server):
            yield Coded(f"{where}: mcp has what looks like a key where a server's name goes. {NOT_SHOWN}", "secret-found")
        elif not SERVER.fullmatch(server):
            yield Coded(f"{where}: {_safe(server, '"')} isn't an MCP server name asink can use. Names are letters, digits, hyphens and single underscores between them.", "field-invalid")


def _check_model(model: object, where: str) -> Iterator[str]:
    if not isinstance(model, dict):
        yield Coded(f'{where}: model must be a table of tools and models, such as model = {{ claude-code = "haiku", codex = "gpt-6-luna" }}', "field-invalid")
        return
    for tool, name in model.items():
        if tool not in TOOLS:
            yield Coded(f"{where}: {NOT_TOOLS.get(tool) or f"model has unknown tool {_safe(tool, "'")}. The tools are {', '.join(TOOLS)}. {NEWER}"}", "tool-unknown")
        elif tool == "antigravity":
            if name not in ANTIGRAVITY_MODELS:
                yield Coded(f"{where}: model for antigravity must be inherit, flash or pro", "field-invalid")
        elif not isinstance(name, str) or not name.strip() or not name.isprintable():  # no line break or control character is printable
            yield Coded(f"{where}: model for {tool} must be a model name on one line", "field-invalid")
        elif name != name.strip():
            yield Coded(f"{where}: model for {tool} can't start or end with a space", "field-invalid")


def _check_tools(tools: object, where: str) -> Iterator[str]:
    if not isinstance(tools, list) or not all(isinstance(tool, str) for tool in tools):
        yield Coded(f'{where}: tools must be a list of names, such as ["claude-code", "codex"]', "field-invalid", field="tools")
        return
    for tool in dict.fromkeys(tools):
        if tool not in TOOLS:
            yield Coded(f"{where}: {NOT_TOOLS.get(tool) or f"unknown tool {_safe(tool, "'")}. The tools are {', '.join(TOOLS)}. {NEWER}"}", "tool-unknown", field="tools")
    if not tools:
        yield Coded(f"{where}: choose at least one tool", "field-invalid", field="tools")


def _check_agents_tools(tools: object, where: str) -> Iterator[str]:
    """_check_tools, with one problem for all that belongs in can, such as Read and Bash."""
    if isinstance(tools, list) and all(isinstance(tool, str) for tool in tools):
        abilities = {name.casefold() for grants in GRANTS.values() for word in ("read", *WORDS) for name in (word, *grants[word])}
        rest = [tool for tool in tools if tool.partition("(")[0].casefold() not in abilities]  # Bash(git *) too
        if len(rest) < len(tools):
            yield Coded(f"{where}: tools lists coding tools, such as claude-code. For what the agent can do, use can.", "field-invalid")
            if not rest:
                return
        tools = rest
    yield from _check_tools(tools, where)


FIELD_CHECKS = {"can": _check_can, "mcp": _check_mcp, "model": _check_model, "tools": _check_agents_tools}


def read_agents(root: Path, local: bool = False, new: Mapping[str, str | None] = {}) -> list[Agent]:
    """Your own agents in agents.toml, or with local, in agents.local.toml, which can be left out. new has the text of files that asink is about
    to write, to read in place of what's there."""
    rel = LOCAL_SOURCE if local else SOURCE
    text = _read_source(root, rel, new)
    if text is None and local:
        return []
    if text is None:
        raise FileNotFoundError(Coded(f"no {SOURCE} in {_from_home(root)}. Run {_command(root, 'init')} first.", "file-missing", SOURCE))
    return parse_agents(text, rel, local, is_home(root))


def own_agents(root: Path, new: Mapping[str, str | None] = {}) -> list[Agent]:
    """Your own agents in both files, or an error with every problem in either."""
    agents, problems = [], []
    for local in (False,) if is_home(root) else (False, True):
        try:
            agents += read_agents(root, local, new)
        except ValueError as error:
            problems += problems_in(error)
    refuse(problems)
    shared = {agent.name for agent in agents if not agent.local}
    refuse(
        Coded(f"{LOCAL_SOURCE}: [agents.{agent.name}] is in {SOURCE} too. Rename one of them.", "agent-duplicate", LOCAL_SOURCE, agent.name)
        for agent in agents if agent.local and agent.name in shared
    )
    return agents


def load_agents(root: Path, new: Mapping[str, str | None] = {}, skip: Collection[str] = ()) -> list[Agent]:
    """Every agent: your own, then those from packages, but for the packages to skip, or an error with the problems in either."""
    agents, theirs, problems, size = own_agents(root, new), [], [], 0
    packages = [package for package in read_packages(root, new) if package.name not in skip]
    lock = read_lock(root, new) if packages else {}
    for package in packages:
        text = package_text(root, package.name, new)
        size += len((text or "").encode())
        if size > MOST_SOURCE:  # as every sync reads it
            raise ValueError(Coded(f"the text in {PACKAGES} is over 1 MiB in all, more than asink reads. Choose fewer agents.", "too-many", PACKAGES))
        try:
            theirs += _package_agents(root, package, lock.get(package.name), text)
        except ValueError as error:
            problems += problems_in(error)
    refuse(problems)
    refuse(_name_clashes([*agents, *theirs]))
    home = is_home(root)
    return [replace(agent, home=home) for agent in (*agents, *theirs)]


# Agents from packages. asink add and asink update, in packages.py, put these files here. Everything else reads only them, never a package's folder.


@dataclass(frozen=True)
class Origin:
    """Where a package is from: its folder's path, or its repository's address, and the rev you gave, if any. The lock has git's full name for that,
    such as refs/tags/v1.0.0, so that a branch can't take a tag's place."""
    path: str = ""
    git: str = ""
    rev: str = ""

    def __str__(self) -> str:
        """For a message. An address is as it is, since read_address lets nothing through that could pass for asink's words."""
        rev = re.sub(r"^refs/(tags|heads)/", "", self.rev)
        return _named(self.path) if not self.git else f"{self.git}@{rev}" if rev else self.git

    def short(self) -> str:
        """The same, but a long one is cut."""
        return _short(str(self)) if self.git else _named(_short(self.path))

    def is_locked(self, locked: Origin) -> bool:
        """Whether the lock's is the same, for one from agents.toml."""
        revs = [self.rev] if not self.rev or COMMIT.fullmatch(self.rev) else [f"refs/tags/{self.rev}", f"refs/heads/{self.rev}"]
        return (self.path, self.git) == (locked.path, locked.git) and locked.rev in revs


@dataclass(frozen=True)
class Package:
    """A [packages.<name>] section, and the sections that change its agents."""
    name: str
    origin: Origin
    agents: tuple[str, ...] | None  # those you chose, or None for all of them
    changes: dict[str, dict]  # by the agent's name


@dataclass(frozen=True)
class Locked:
    """What the lock says of a package's text here: where it's from, its version, if it has one, its hash, and the commit it was in, if it's from a link."""
    origin: Origin
    version: str
    sum: str
    commit: str = ""


def read_packages(root: Path, new: Mapping[str, str | None] = {}) -> list[Package]:
    """The packages in agents.toml, which read_agents has checked."""
    data = parse_sections(_read_source(root, SOURCE, new) or "", SOURCE)
    return [
        Package(
            name, Origin(fields.get("path", ""), read_address(fields["git"]) if "git" in fields else "", fields.get("rev", "")), tuple(fields["agents"]) if "agents" in fields else None,
            {agent: section for agent, section in data.get("agents", {}).items() if section.get("from") == name},
        )
        for name, fields in data.get("packages", {}).items()
    ]


def package_rel(name: str) -> str:
    return f"{PACKAGES}/{name}/agents.toml"


def text_sum(text: str) -> str:
    """The hash of a package's text, with the line ends git may change on Windows as they were."""
    return hashlib.sha256(text.replace("\r\n", "\n").encode()).hexdigest()


def _unlinked(root: Path, rel: str, new: Mapping[str, str | None] = {}) -> str | None:
    """The text of the lock, or a package's, or None if it isn't there. An error if a link below .asink/ leads it elsewhere, since asink also writes and removes them."""
    if _inside(root, rel) != _inside(root, ".asink").joinpath(*rel.split("/")[1:]):
        raise ValueError(Coded(f"{rel} goes through a link, so asink won't touch it. Put the file itself there.", "path-unsafe", rel))
    return _read_source(root, rel, new)


def package_text(root: Path, name: str, new: Mapping[str, str | None] = {}) -> str | None:
    return _unlinked(root, package_rel(name), new)


def read_lock(root: Path, new: Mapping[str, str | None] = {}) -> dict[str, Locked]:
    """The lock's entries, by package. An error if it says anything but what asink writes, such as a name that would lead to another file."""
    text = _unlinked(root, LOCK, new)
    if text is None:
        return {}
    data = parse_sections(text, LOCK, f"Keep every package once. If both sides changed the same one, keep the side you keep of its text. Then run {_command(root, 'sync')}.")
    try:
        lock = {
            name: Locked(
                Origin(*(entry.get(key, "") for key in ("path", "git", "rev"))), entry.get("version", ""), entry["files"]["agents.toml"], entry.get("commit", ""))
            for name, entry in data["packages"].items()
        }
        good = all(not name_problem(name) and _good_origin(entry) and VERSION.fullmatch(entry.version or "0") for name, entry in lock.items())
        good = good and all(re.fullmatch("[0-9a-f]{64}", entry.sum) for entry in lock.values()) and load_toml(lock_text(lock) or "") == data
        good = good and (len(lock) <= MOST_PACKAGES or LOCK in new)  # as asink is about to write, one can also have those it then takes out
    except (AttributeError, KeyError, TypeError):
        good = False
    if not good:
        raise ValueError(Coded(f"{LOCK} isn't as asink writes it. Put it back with git, or delete it and run {_command(root, 'update')}. {NEWER}", "lock-invalid", LOCK))
    return lock


def _good_origin(entry: Locked) -> bool:
    """Whether asink could have written where an entry of the lock is from. lock_text then leaves out what doesn't go with a folder, or a link."""
    origin, rev = entry.origin, re.sub(r"^refs/(tags|heads)/", "", entry.origin.rev)
    if not origin.git:
        return isinstance(origin.path, str)
    try:
        good = read_address(origin.git) == origin.git
    except ValueError:
        return False
    named = rev == origin.rev  # as it's no tag or branch: then it's the commit itself, or you gave none
    return good and bool(COMMIT.fullmatch(entry.commit)) and (rev in ("", entry.commit) if named else bool(REV.fullmatch(rev)))


def lock_text(lock: dict[str, Locked]) -> str | None:
    """What the lock says for these, or None for none, since it's then not needed."""
    lines = ["# Written by asink add and asink update. Don't edit it. In a merge, keep every package once.", "version = 1"]
    for name, entry in sorted(lock.items()):
        link = {"git": entry.origin.git, "rev": entry.origin.rev, "commit": entry.commit} if entry.origin.git else {"path": entry.origin.path}
        lines += ["", f"[packages.{name}]", *(f"{key} = {_string(value)}" for key, value in (link | {"version": entry.version}).items() if value or key == "path")]
        lines.append(f'files = {{ "agents.toml" = "{entry.sum}" }}')
    return "\n".join(lines) + "\n" if lock else None


def watched_packages(root: Path) -> list | str:
    """What asink watch compares: the lock and each package's text, or what's wrong with them, which sync reports once."""
    try:
        lock = read_lock(root)
        return [lock, *(package_text(root, name) for name in lock)]
    except (OSError, ValueError) as error:
        return _message(error)


def _package_agents(root: Path, package: Package, entry: Locked | None, text: str | None) -> list[Agent]:
    """The agents you chose from a package, with your changes, from its text in the project. An error if that isn't as asink copied it."""
    where, rel, update = f"{SOURCE}: [packages.{package.name}]", package_rel(package.name), _command(root, "update")
    if entry is None:
        raise ValueError(Coded(f"{where}: its agents haven't been copied yet. Run {update}.", "package-out-of-date", SOURCE))
    if not package.origin.is_locked(entry.origin):
        what, then = ("its source", f"{update} to read the new one") if package.origin.git or entry.origin.git else ("path", update)
        raise ValueError(Coded(f"{where}: {what} is {package.origin.short()} here, but its agents were copied from {entry.origin.short()}. Run {then}, or put it back.", "package-out-of-date", SOURCE))
    if text is None or text_sum(text) != entry.sum:
        raise ValueError(Coded(f"{rel} isn't {'there' if text is None else 'as asink copied it'}. Put it back with git, or run {update}, which shows all of it as new.", "file-missing" if text is None else "edited-by-hand", rel))
    return changed_agents(package, parse_agents(text, rel), f"isn't among those asink copied. Run {update}, or")


def changed_agents(package: Package, theirs: list[Agent], missing: str) -> list[Agent]:
    """Of a package's agents, those you chose, with your changes, which can only be stricter. missing starts what to say of one that isn't there."""
    there = {agent.name for agent in theirs}
    chosen, problems, agents = there if package.agents is None else dict.fromkeys(package.agents), [], []
    problems += [
        Coded(f"{SOURCE}: [packages.{package.name}]: {name} {missing} take it out of agents.", "package-agent-missing", SOURCE, name) for name in chosen if name not in there
    ]
    for name in package.changes:
        if name not in chosen and name in there:
            problems.append(Coded(
                f"{SOURCE}: [agents.{name}]: the agents line of [packages.{package.name}] doesn't have {name}. Add it to that line, or delete this section.",
                "package-agent-missing", SOURCE, name,
            ))
        elif name not in chosen:
            problems.append(Coded(f"{SOURCE}: [agents.{name}]: {package.name}'s {name} {missing} delete this section.", "package-agent-missing", SOURCE, name))
    for agent in theirs:
        if agent.name not in chosen:
            continue
        fields, where = package.changes.get(agent.name, {}), f"{SOURCE}: [agents.{agent.name}]"
        servers = tuple(server for server in fields.get("mcp", ()) if agent.limited and server not in (agent.mcp or ()))
        mine = replace(agent, **_given(fields), package=package.name, placed="tools" in fields, servers=servers)
        if more := gains(mine, agent):
            problems.append(Coded(
                f"{where}: would let {agent.name} {_and(more)}, which {package.name} doesn't. A change can only be stricter. To allow more, make it your own agent: {OWN_AGENT}",
                "limit-loosened", SOURCE, agent.name,
            ))
        elif "mcp" in fields and not mine.limited:
            problems.append(Coded(f"{where}: {NEEDS_CAN}", "mcp-without-can", SOURCE, agent.name, "mcp"))
        agents.append(mine)
    refuse(problems)
    return agents


def gains(new: Agent, old: Agent) -> list[str]:
    """What an agent could do that it couldn't before, in words, but for the MCP servers it names."""
    if not old.limited or not new.limited:
        return ["do anything"] if old.limited else []
    words = {*(new.can or ())} - {*(old.can or ())}
    if new.readonly and old.can is not None and "web" not in old.can:  # Grok Build leaves the web on for a read-only agent
        words.add("web")
    return [DOES[word] for word in WORDS if word in words]


def _count(things: int | Collection, what: str) -> str:
    """How many there are, such as 1 agent, or 2 agents."""
    count = things if isinstance(things, int) else len(things)
    return f"{count} {what}{'' if count == 1 else 's'}"


def _and(parts: Collection[str], most: int = 10) -> str:
    """These in a sentence, or the first of them, and how many more there are."""
    parts = [*parts]
    parts[most:] = [f"{len(parts) - most} more"] if len(parts) > most else []
    return " and ".join(filter(None, [", ".join(parts[:-1]), parts[-1]]))


def _name_clashes(agents: list[Agent]) -> Iterator[str]:
    """A problem for each package that has an agent with the name of another: yours, or one from a package above it."""
    taken: dict[str, Agent] = {}
    clashes: dict[tuple[str, str], list[str]] = {}
    for agent in agents:
        if (other := taken.setdefault(agent.name, agent)) is not agent:
            clashes.setdefault((agent.package, other.package or f"your own {'local ' if other.local else ''}agents"), []).append(agent.name)
    for (package, other), names in clashes.items():
        them = names[0] if len(names) == 1 else "them"
        if taken[names[0]].package:  # either can be the one that's new
            yield Coded(f"{SOURCE}: [packages.{other}] and [packages.{package}] both have {_and(names)}. List the agents you want from one of them in its agents, without {them}.", "agent-duplicate", places=[(SOURCE, name) for name in names])
        else:
            yield Coded(f"{SOURCE}: [packages.{package}]: {_and(names)} {'is' if len(names) == 1 else 'are'} in {other} too. List the agents you want from {package} in its agents, without {them}.", "agent-duplicate", places=[(SOURCE, name) for name in names])


def goes_to(agent: Agent, tool: str) -> bool:
    """Whether an agent goes to a tool in config.toml. A package's agent doesn't go to one that can't hold it to its limits, or has its name for an
    agent of its own, or wouldn't load it, unless your own tools name it, which is then an error, as for your own agents."""
    return (not agent.tools or tool in agent.tools) and not (agent.package and not agent.placed and (_unmet(tool, agent) or refusal(tool, agent)))


OWN_NAME, SHORT = "has an agent of its own with that name", "takes only instructions of {} characters or more"
DEFAULT = "starts its own agent of that name when the AI names none"
FILLS = "fills in text such as {env:NAME} and {file:path}"


def refusal(tool: str, agent: Agent) -> str:
    """Why a tool can't have an agent, whatever its limits, in words that go after the tool's name: a copy would replace the tool's own (OWN_NAME
    or DEFAULT), or the tool wouldn't load it, and wouldn't say so, or would change what it says (FILLS). Empty if it can."""
    for form in (FORMATS[fmt] for fmt in TOOLS[tool][1]):
        if agent.name in form.own_names:
            return DEFAULT if agent.name == form.default else OWN_NAME
        if why := next((why for names, why in form.refuses if re.fullmatch(names, agent.name)), ""):
            return why.format(agent.name)
        if len(agent.instructions.strip().encode("utf-16-le")) < 2 * form.shortest:
            return SHORT.format(form.shortest)
        if form.fills and _filled_in(agent):
            return FILLS
    return ""


def _filled_in(agent: Agent) -> bool:
    """Whether Kilo Code would fill in some of an agent's instructions. In a project, it leaves ${env:NAME} as it is, and anywhere, a line that starts
    with //. Only the start of each is looked for, since looking on for its } each time could take minutes for a text made to be slow."""
    dollar = "" if agent.home else r"(?<!\$)"
    return bool(re.search(rf"^(?![ \t]*//).*{dollar}\{{(?:env|file):[^}}]", agent.instructions.rpartition("}")[0], re.MULTILINE))


def left_out(agents: list[Agent], tools: list[str]) -> list[str]:
    """A line for each tool that asink leaves a package's agents out of, since it can't hold them to their limits, or can't have them (refusal)."""
    out: dict[tuple[str, str], list[str]] = {}
    for agent in agents:
        for tool in tools:
            if agent.package and (not agent.tools or tool in agent.tools) and not goes_to(agent, tool):
                asks = _unmet(tool, agent)
                out.setdefault((tool, f"can't {ASKS[asks[0]][1].format(one='an agent')}" if asks else refusal(tool, agent)), []).append(agent.name)
    return [
        f"{_and(names)} {'isn' if len(names) == 1 else 'aren'}'t in {TOOLS[tool][0]}, which "
        + ("has agents of its own with those names" if why == OWN_NAME and len(names) > 1 else why)
        for (tool, why), names in out.items()
    ]


def not_yet(tools: Collection[str], what: str) -> str:
    """The start of an error or a note, for tools that asink doesn't do something in so far, such as "add hooks to"."""
    return f"asink doesn't {what} {_either(tools)} yet"


def _either(tools: Collection[str]) -> str:
    """The names of these tools, such as Grok Build or Goose."""
    return " or ".join(TOOLS[tool][0] for tool in tools)


def loose_in(agent: Agent, tools: list[str]) -> list[str]:
    """Those of READS_CLAUDE that may ignore an agent's limits: it has no copy of its own there, but they read Claude Code's."""
    if not agent.limited or "claude-code" not in tools or not goes_to(agent, "claude-code"):
        return []
    return [tool for tool in READS_CLAUDE if tool in tools and not goes_to(agent, tool)]


def unsettled(agents: list[Agent], tools: list[str]) -> dict[str, list[str]]:
    """The packages' agents that are loose_in a tool only because of the package, or asink. Only you can say that's fine, with the tools given here
    in a section of your own."""
    return {agent.name: [tool for tool in tools if goes_to(agent, tool)] for agent in agents if agent.package and not agent.placed and loose_in(agent, tools)}


def loose_lines(agents: list[Agent], tools: list[str]) -> dict[tuple[str, ...], str]:
    """A line for the agents that may have no limits in the same tools (loose_in), by those tools. Of your own, only those that Goose reads."""
    found: dict[tuple[str, ...], list[str]] = {}
    for agent in sorted(agents, key=lambda agent: agent.name):
        if (loose := loose_in(agent, tools)) and (agent.package or "goose" in loose):
            found.setdefault(tuple(loose), []).append(agent.name)
    return {
        loose: f"{_and(names, len(names))} may have no limits in {_either(loose)}, which also read{'s' if len(loose) == 1 else ''} Claude Code's {'copy' if len(names) == 1 else 'copies'}."
        for loose, names in found.items()
    }


def unless_used(root: Path, loose: Collection[str], named: bool = False) -> str:
    """What to do about these tools, if one is only there because asink init starts with it. named is for a sentence that names none yet."""
    unused = "you don't use" if is_home(root) else "nobody on this project uses"
    which = f"there's one that {unused}" if len(loose) > 1 else f"{unused} {_either(loose) if named else 'it'}"
    return f"If {which}, take it out with {_command(root, 'init')}."


def loose_problem(root: Path, agent: Agent, loose: list[str], tools: list[str], chosen: bool) -> str:
    """What to do about an agent that unsettled gives. chosen is for asink init, where you've just chosen the tools."""
    fine = "If that's fine" if chosen else f"{unless_used(root, loose, named=True)} If somebody does, and that's fine"
    return Coded(
        f"{SOURCE}: {_and([TOOLS[tool][0] for tool in loose])} would read Claude Code's copy of {agent.name}, from {agent.package}, and may ignore its limits. {fine}, put tools = {json.dumps(tools)} in [agents.{agent.name}], with from = \"{agent.package}\". "
        f"If it isn't, list the agents you want in [packages.{agent.package}]'s agents, without {agent.name}.",
        "limit-may-be-ignored", SOURCE, agent.name,
    )


def load_config(root: Path, missing_ok: bool = False) -> list[str]:
    """The tools in .asink/config.toml. Without the file, an error, or with missing_ok, as for
    a first asink init, FIRST_TOOLS."""
    text = _read_source(root, CONFIG)
    if text is None:
        if missing_ok:
            return list(FIRST_TOOLS)
        raise ValueError(Coded(f"no {CONFIG} in {_from_home(root)}. Run {_command(root, 'init')} to choose your tools.", "file-missing", CONFIG))
    settings = parse_config(text, CONFIG)
    if "tools" not in settings:
        raise ValueError(Coded(f'{CONFIG}: needs tools, such as tools = ["claude-code", "codex"]', "field-missing", CONFIG, field="tools"))
    return list(dict.fromkeys(check_tools(settings["tools"], CONFIG)))  # each once, since every agent goes to each


def parse_config(text: str, filename: str) -> dict:
    """What a config.toml says, a project's or a package's, but for its tools, which aren't checked yet."""
    settings = load_own(text.replace("\r\n", "\n"), filename)
    for key in settings:
        if key not in ("tools", "package"):
            raise ValueError(Coded(f"{filename}: unknown setting {_safe(key, "'")}. The settings are tools and [package]. {NEWER}", "field-unknown", filename, field=told(key)))
    refuse(_check_about(settings.get("package", {}), f"{filename}: [package]"))
    return settings


def load_about(root: Path) -> dict[str, str]:
    """What a project's config.toml says of it as a package, for asink init to keep, or an error if that has a mistake. Nothing if the file can't be
    read, since init then writes it anew."""
    try:
        about = load_own((_read_source(root, CONFIG) or "").replace("\r\n", "\n"), CONFIG).get("package", {})
    except ValueError:
        return {}
    refuse(_check_about(about, f"{CONFIG}: [package]"))
    return about


def _check_about(about: object, where: str) -> Iterator[str]:
    """What's wrong with what a package says of itself."""
    if not isinstance(about, dict):
        yield f"{where}: must be a section, with fields on the lines below it"
        return
    for key, value in about.items():
        if key not in ("name", "version", "description"):
            yield Coded(f"{where}: unknown field {_safe(key, "'")}. The fields are name, version and description. {NEWER}", "field-unknown", field=told(key))
        elif not isinstance(value, str):
            yield Coded(f"{where}: {key} must be text", "field-invalid", field=key)
        elif key == "name" and (problem := package_name_problem(value)):
            yield Coded(f"{where}: name: {problem}", "name-invalid", field=key)
        elif key == "version" and not VERSION.fullmatch(value):
            yield Coded(f"{where}: version must be up to 32 letters, digits, dots, + and -", "field-invalid", field=key)
        elif key == "description" and (len(value) > MOST_ABOUT or re.search(r"[\t\n\f\r]", value)):
            yield Coded(f"{where}: description must be one line of up to {MOST_ABOUT} characters", "field-invalid", field=key)
        elif key == "description":
            yield from (problem.reworded(f"{where}: {problem}").within(field=key) for problem in hidden_characters(value, " of description"))


def check_tools(tools: object, where: str) -> list[str]:
    refuse(_check_tools(tools, where))
    return tools


def _read_source(root: Path, rel: str, new: Mapping[str, str | None] = {}) -> str | None:
    """One of asink's TOML files, or None if it's missing. In a project, never one a symlink leads
    to out of it, such as your global agents.toml."""
    path = _inside(root, rel)
    if rel in new:
        return new[rel] and new[rel].removeprefix("\ufeff")
    return decoded(_start(path, MOST_SOURCE + 1), rel) if path.is_file() else None


def decoded(data: bytes, filename: str) -> str:
    """A TOML file's text. Text that isn't UTF-8 is an error, not characters lost, and a BOM at the start, as Notepad and
    PowerShell can write, is left out."""
    if len(data) > MOST_SOURCE:
        raise ValueError(Coded(f"{filename} is over 1 MiB, more than asink reads.", "file-too-large", filename))
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise ValueError(Coded(f"{filename} isn't UTF-8 text, at byte {error.start}. Save it as UTF-8.", "file-not-utf8", filename)) from None


# What a copy says, for whoever writes one, and importer.py, which reads what's in the tools' folders.

MARKER = "Generated by asink"
# The header _header writes: line 1 of a Codex copy, and line 2 of a Markdown one, after "---".
# Only a file with it there is asink's. It ends with a fingerprint of the copy, so a hand edit can be spotted.
FINGERPRINT_SLOT = "<fingerprint>"
HEADER = re.compile(
    rf"# {MARKER} from (?:\.asink/agents(?:\.local)?\.toml\. Edit that file|the package (?P<package>[a-z0-9-]+)\. Edit it there or in \.asink/agents\.toml) instead\. Fingerprint: (?P<sum>.*)"
)
TOML_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
# What JSON leaves as it is but YAML can't hold: DEL, C1 controls, U+FFFE and U+FFFF, and a BOM past
# a file's start. NEL, U+2028 and U+2029 too, which YAML reads as line breaks.
YAML_UNSAFE = re.compile(r"[\x7f-\x9f\u2028\u2029\ufeff\ufffe\uffff]")
# Each format's own names for the tools that read, those each word adds, and every tool of an MCP server.
# An agent with limits gets exactly these, so a tool a later release adds is withheld, not granted.
GRANTS = {
    "claude": {
        "read": ["Read", "Grep", "Glob"],
        "edit": ["Edit", "Write", "NotebookEdit"],
        "shell": ["Bash", "PowerShell"],
        "web": ["WebFetch", "WebSearch"],
        "agents": ["Agent"],
        "mcp": "mcp__{}__*",
    },
    "gemini": {
        "read": ["read_file", "read_many_files", "list_directory", "glob", "grep_search"],
        "edit": ["write_file", "replace"],
        "shell": ["run_shell_command"],
        "web": ["google_web_search", "web_fetch"],
        "agents": [],  # it lets no agent start another
        "mcp": "mcp_{}_*",
    },
    "qwen": {  # with no name for a server's tools, which it takes only one by one, so LIMITS lets no agent with mcp get here
        "read": ["read_file", "list_directory", "glob", "grep_search"],
        "edit": ["edit", "write_file", "notebook_edit"],
        "shell": ["run_shell_command"],
        "web": ["web_fetch", "web_search"],
        "agents": ["agent"],
    },
}
# What an agent's limits can ask of a tool: whether this agent's do, and how an error says a tool can't.
# "one" stands for the agent. Those in MCP_ASKS come from mcp, and the others from readonly or can.
ASKS: dict[str, tuple[Callable[[Agent], bool], str]] = {
    "no edits": (lambda agent: agent.readonly or agent.can is not None and "edit" not in agent.can, "keep {one} from editing files"),
    "edits or commands, but no MCP": (
        lambda agent: bool({"edit", "shell"} & set(agent.can or ())), "let {one} edit files or run commands and still keep it off your MCP servers"
    ),
    "no web": (lambda agent: agent.can is not None and "web" not in agent.can, "keep {one} off the web"),  # readonly leaves the web to each tool
    "no MCP": (lambda agent: agent.limited, "keep {one} off your MCP servers"),
    "some MCP": (lambda agent: bool(agent.mcp), "keep {one} to the MCP servers it names"),
    "MCP with _": (lambda agent: any("_" in server for server in agent.mcp or ()), "keep {one} to an MCP server with _ in its name"),
    "agents": (lambda agent: "agents" in (agent.can or ()), "let {one} with limits start other agents"),
    "your rules": (lambda agent: agent.limited, "limit {one} without overriding your own permission rules"),
    "any limit": (lambda agent: agent.limited, "be sure to keep {one} to its limits, since that's up to the extension that runs it"),
    "no extensions": (lambda agent: agent.limited, "keep {one} off the tools that extensions add"),
    "no limits": (lambda agent: agent.limited, "keep {one} to any limits"),
    "sets of tools": (lambda agent: agent.limited, "keep {one} to exact limits, since its tools for files read and write"),
}
MCP_ASKS = ("some MCP", "MCP with _")
# What each tool can't enforce, so an agent that asks it is an error there. A wrong gap here writes a copy that
# looks limited but isn't, so each tool has a test. Checked by _check_limits before any copy is written. An error
# gives a tool's first gap, so those that no change to can would fix come first, and "agents", which taking it out fixes, last.
LIMITS = {
    "claude-code": (),
    # It can't withhold the web either, but no agent with limits gets past MCP servers.
    "codex": ("no edits", "no MCP"),
    # It reads mcp_github_x_* as the server github, so it can't be given a server named github_x.
    "gemini-cli": ("MCP with _", "agents"),
    # Its one limit, readonly, refuses edits, commands, MCP servers and starting agents together, and leaves the web on.
    "grok-build": ("some MCP", "edits or commands, but no MCP", "no web", "agents"),
    # With any MCP server set up, it gives every agent every server, whatever the agent's tools say.
    "antigravity": ("no MCP",),
    # An agent's own permissions come after yours there, and the last match wins. So one limited to reading reads a file that you deny.
    "opencode": ("your rules",),
    # mcp__github__* and mcp__github in an agent's list give it nothing, and asink doesn't know the names of a server's tools.
    "qwen-code": ("some MCP",),
    # As in OpenCode, which it's made from.
    "kilo-code": ("your rules",),
    # asink can't see which extension you have. pi-subagents keeps an exact list of tools, but @tintinweb/pi-subagents gives such an agent every MCP server too.
    "pi": ("any limit",),
    # Its lists are exact but for the tools that extensions add, and its read opens web addresses.
    "oh-my-pi": ("no extensions",),
    # It reads only a name, a description and a model.
    "goose": ("no limits",),
    # It can narrow an agent only by whole sets of tools: the one that reads files writes them too, and your MCP servers stay on.
    "hermes": ("sets of tools",),
}


def _unmet(tool: str, agent: Agent) -> list[str]:
    """The agent's ASKS that a tool can't meet, the one an error gives first."""
    return [ask for ask in LIMITS[tool] if ASKS[ask][0](agent)]


def _header_in(text: str | None) -> tuple[re.Match[str] | None, bool]:
    """asink's header in a file, if it's where asink puts it, and whether git left a merge
    conflict there. Two branches that change a copy both change its fingerprint, so git's
    conflict in a copy starts at the header."""
    lines = (text or "").split("\n", 3)[:3] + ["", ""]  # padded, for a file of fewer lines
    if lines[0] == "---":  # a Markdown copy, with the header in its frontmatter
        del lines[0]
    conflict = lines[0].startswith("<<<<<<< ")
    return HEADER.fullmatch(lines[1] if conflict else lines[0]), conflict


def generated(text: str | None) -> bool:
    """Whether a file is a copy that asink wrote."""
    return _header_in(text)[0] is not None


def _string(value: str) -> str:
    """value as a JSON string, which TOML and YAML both read back exactly."""
    return YAML_UNSAFE.sub(lambda m: f"\\u{ord(m.group()):04x}", json.dumps(value, ensure_ascii=False))


def _block(text: str) -> str:
    """text as a TOML string over several lines, with what one can't hold escaped."""
    text = text.replace("\\", "\\\\").replace('"""', '""\\"')
    return f'"""\n{TOML_CONTROL.sub(lambda m: f"\\u{ord(m.group()):04x}", text)}"""'
