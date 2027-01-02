"""Where asink's files and each tool's are, and reading, writing and naming them safely: the project's folder, the
tools and their folders, the guard against symlinks out of the project, and paths and names in messages."""

from __future__ import annotations

import contextlib
import errno
import json
import ntpath
import os
import re
import shutil
import stat
import sys
import time
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from pathlib import Path, PurePath, PureWindowsPath


@dataclass(frozen=True)
class Format:
    """A form that a tool reads agents in: where, and what's special about a copy there. What it can enforce is in source.py's LIMITS."""
    folder: str
    home: str = ""  # the folder in your home folder, if it's another one there
    suffix: str = ".md"
    fields: tuple[str, ...] = ()  # lines every copy has, below its name and description
    model: str | None = "inherit"  # what a copy says if you give no model, or None for no such line
    subfolders: bool = True  # whether the tool finds agents in folders below this one too
    own_names: tuple[str, ...] = ()  # agents of the tool's own, which one of yours with the name would replace
    default: str = ""  # which of those it starts if the AI names none
    older: tuple[str, ...] = ()  # older names of the folder, which the tool still reads too, and may take an agent there over a copy
    tops: tuple[str, ...] = ()  # the same for the folder that one is in
    others: tuple[str, ...] = ()  # folders of another name that it reads agents in too. A copy wins over an agent there in a project
    others_win: bool = False  # whether an agent there wins over a copy in your home folder
    refuses: tuple[tuple[str, str], ...] = ()  # the names it loads no agent with, and doesn't say so: a pattern for the whole name, and why, after the tool's name
    shortest: int = 0  # the fewest characters of instructions it loads an agent with, as JavaScript counts them. It doesn't say so either
    fills: bool = False  # whether it puts something else in the place of {env:NAME} and {file:path} in an agent's instructions


FORMATS = {
    "claude": Format(".claude/agents"),
    "cursor": Format(".cursor/agents"),
    "grok": Format(".grok/agents"),
    "gemini": Format(".gemini/agents", fields=("kind: local",), subfolders=False),
    "antigravity": Format(".agents/agents", home=".gemini/config/agents"),
    "codex": Format(".codex/agents", suffix=".toml", model=None, subfolders=False),
    # Without a mode, it's a main agent there too. A name of its own changes how each session starts, or replaces one of its agents.
    "opencode": Format(
        ".opencode/agents", home=".config/opencode/agents", fields=("mode: subagent",), model=None,
        own_names=("build", "plan", "general", "explore", "compaction", "title", "summary"), older=("agent",),
    ),
    # Its form is Gemini CLI's without kind, which leaves no field that only it has. So the line is a comment, for asink to know its copies by.
    "qwen": Format(
        ".qwen/agents", fields=("# For Qwen Code",), subfolders=False, shortest=10, refuses=(
            ("self|system|user|model|tool|config|default|main", "keeps the name {} for itself"),
            (".|.{51,}", "takes only names of 2 to 50 characters"),
            (".*-", "takes no name that ends in a hyphen"),
        ),
    ),
    # Made from OpenCode, so its form is the same, and the comment tells the two tools' copies apart. It takes build as code, its main agent.
    "kilo": Format(
        ".kilo/agents", home=".config/kilo/agents", fields=("mode: subagent", "# For Kilo Code"), model=None,
        own_names=("code", "build", "plan", "debug", "ask", "orchestrator", "general", "explore", "compaction", "title", "summary"),
        older=("agent", "modes", "mode"), tops=(".kilo", ".kilocode"), refuses=(("constructor", "stops with an error at the name {}"),), fills=True,
    ),
    # Pi has no agents of its own, so this is what the extensions that add them read alike. One takes inherit for a model's name. pi-subagents reads all of
    # .agents/ but its skills, and in your home folder it takes an agent there over a copy.
    "pi": Format(".pi/agents", home=".pi/agent/agents", fields=("# For Pi",), model=None, others=(".agents/agents", ".agents"), others_win=True),
    # Made from Pi, with agents of its own. It says only in its log that it doesn't load main or sub.
    "omp": Format(
        ".omp/agents", home=".omp/agent/agents", fields=("# For oh-my-pi",), model=None, subfolders=False,
        own_names=("task",), default="task", refuses=(("main|sub", "keeps the name {} for itself"),),
    ),
    # It takes inherit for a model's name.
    "goose": Format(
        ".goose/agents", fields=("# For Goose",), model=None, subfolders=False, others=(".claude/agents", ".agents/agents", ".config/goose/agents"),
    ),
    # Hermes reads no files of agents, so this is what asink's plugin for it reads, in hermes-plugin/. It loads no file with any other field.
    "hermes": Format(".hermes/agents", fields=("# For Hermes",), model=None, subfolders=False),
}
SKILL_COPIES = ".claude/skills"  # each a folder, where the other tools read .agents/skills/ itself
# The text of each package's agents, in a folder with its name, and their lock. Not packages/, or a name that ends in .lock, which common .gitignore
# files leave out, so that git takes all of it.
PACKAGES = ".asink/agent-packages"
# Each tool, as named in config.toml: its name on screen, the formats it reads agents in
# (keys of FORMATS), and the settings files that hold its hooks. Grok Build
# comes as a Terminal UI, which reads .grok/, and an Agents Window, the former Cursor, which reads .cursor/.
TOOLS = {
    "claude-code": ("Claude Code", ["claude"], [".claude/settings.json"]),
    "codex": ("Codex", ["codex"], [".codex/hooks.json"]),
    "gemini-cli": ("Gemini CLI", ["gemini"], [".gemini/settings.json"]),
    "grok-build": ("Grok Build", ["cursor", "grok"], [".grok/hooks/asink.json", ".cursor/hooks.json"]),
    "antigravity": ("Antigravity", ["antigravity"], [".agents/hooks.json"]),
    "opencode": ("OpenCode", ["opencode"], []),  # it runs only plugins, in JavaScript, so no command of asink's
    "qwen-code": ("Qwen Code", ["qwen"], [".qwen/settings.json"]),
    "kilo-code": ("Kilo Code", ["kilo"], []),  # as OpenCode
    "pi": ("Pi", ["pi"], []),  # it runs only extensions, in TypeScript
    "oh-my-pi": ("oh-my-pi", ["omp"], []),  # as Pi
    "goose": ("Goose", ["goose"], []),  # it runs commands, from .agents/plugins/, where asink writes nothing yet
    "hermes": ("Hermes", ["hermes"], []),  # it runs commands, from its own settings at home, where asink writes nothing yet
}
READS_CLAUDE = ("grok-build", "goose")  # the tools that read Claude Code's copies too, and may ignore their limits
# Those a first asink init chooses if it can't ask, and that every project has the .gitignore lines of. A tool added since is looked at only once
# you choose it, so an upgrade changes nothing for a project that doesn't use it. Each of its forms needs lines in fields that together no other form
# has, and its settings file in HOOK_FILES a matcher that no other has, since you may have put another tool's copies or hooks there yourself, and
# asink takes out only its own.
FIRST_TOOLS = ("claude-code", "codex", "gemini-cli", "grok-build", "antigravity")
# What a tool reads from another place in your home folder. Antigravity's hooks are in ~/.gemini/config/ there too, not ~/.agents/.
HOME_PATHS = {form.folder: form.home for form in FORMATS.values() if form.home} | {".agents/hooks.json": ".gemini/config/hooks.json"}

# The hooks init adds: each tool's settings file, the events that run a sync, and
# the tool calls each event matches (None matches all).
HOOK_FILES = {
    ".claude/settings.json": {"SessionStart": None, "PostToolUse": "Write|Edit"},
    ".codex/hooks.json": {"SessionStart": None, "PostToolUse": "apply_patch|Edit|Write"},
    ".gemini/settings.json": {"SessionStart": None, "AfterTool": "write_file|replace"},
    # Grok Build's Terminal UI reads .cursor/hooks.json too, and runs a hook it finds in both files
    # once, since the event, command and matcher are the same. Both take the Agents Window's camelCase.
    ".grok/hooks/asink.json": {"sessionStart": None, "postToolUse": "Write|Edit"},
    ".cursor/hooks.json": {"sessionStart": None, "postToolUse": "Write|Edit"},
    ".agents/hooks.json": {"SessionStart": None, "PostToolUse": "write_file|edit_file"},
    ".qwen/settings.json": {"SessionStart": None, "PostToolUse": "write_file|edit"},
}
# Antigravity's hooks file holds named groups of hooks, and asink's group is this one.
GROUPED_HOOK_FILE, HOOK_GROUP = ".agents/hooks.json", "asink"
# The Agents Window's file has a version, and one command in each entry, with no "hooks" list around it.
FLAT_HOOK_FILE = ".cursor/hooks.json"
# How os.readlink on Windows starts a full path on this computer, or on a drive you mapped.
LOCAL_TARGET = re.compile(r"\\\\\?\\([A-Za-z]:|Volume\{[0-9A-Fa-f-]+\})(\\|\Z)")


def check_version() -> None:
    """An error on a Python without os.path.ALLOW_MISSING, which every command follows symlinks with. uv, which reads only the lowest
    version in requires-python, installs asink on Python 3.13.0 to 3.13.3 too, which lack it. Every 3.14 has it, and uv downloads one
    if you have none, where "--python 3.13" would take a 3.13.3 already there."""
    if not hasattr(os.path, "ALLOW_MISSING"):
        raise ValueError(Coded(
            f"this is Python {'.'.join(map(str, sys.version_info[:3]))}, and asink needs 3.12.11 or later, but not 3.13.0 to 3.13.3. "
            "Reinstall asink on a newer Python: uv tool install --python 3.14 --reinstall asink-cli, or pipx reinstall --python 3.14 asink-cli.",
            "python-unsuitable",
        ))


def find_root(start: Path) -> Path:
    """The project around start, so asink works from any subfolder: the nearest folder with a .git or
    .asink/ of yours, below your home folder. Its .asink/ holds the agents for every project, and its
    .git may hold your dotfiles, so your home folder is the project only when you're in it."""
    start, home = start.resolve(), Path.home().resolve()
    for folder in (start, *start.parents):
        if folder == home:
            return start
        if _is_project(folder):
            return folder
    return start


def _same(one: Path, other: Path) -> bool:
    """Whether two paths lead to one place. By what's on disk, since macOS takes /users for /Users."""
    return one.exists() and other.exists() and one.samefile(other)


def project_here() -> Path | None:
    """The project you're in, whose code mustn't run in every other one, or None outside a project, as in your home folder."""
    project = find_root(Path.cwd())
    return project if _is_project(project) and not is_home(project) else None


def _is_project(folder: Path) -> bool:
    """Whether folder holds a .git, or an .asink/, of yours. On Windows, also if either is a link _check_way
    refuses, without opening it: the command then stops with that error, where main can show it."""
    try:
        for name in (".git", ".asink"):
            _check_way(folder, name)
    except ValueError:
        return True
    return _yours(folder / ".git") or ((folder / ".asink").is_dir() and _yours(folder / ".asink"))


def _yours(path: Path) -> bool:
    """Whether path is there, and on macOS and Linux, owned by you, as git's safe.directory asks, so
    another account can't make a shared folder such as /tmp your project by leaving a .git or .asink/ there."""
    try:
        owner = path.stat().st_uid
    except OSError:  # not there
        return False
    return os.name == "nt" or owner == os.getuid()  # Windows gives files no owner id


def is_home(root: Path) -> bool:
    """Whether root is your home folder, which holds the agents for every project: asink
    init --global, or any other command run there. It has no agents.local.toml, since nothing
    there is committed, and its hooks run asink sync --global, so they work in any project."""
    return root.resolve() == Path.home().resolve()


def _at(root: Path, rel: str) -> str:
    """Where a tool reads rel: the same place in a project and in your home folder, except
    for the few HOME_PATHS."""
    return HOME_PATHS.get(rel, rel) if is_home(root) else rel


def _command(root: Path, name: str) -> str:
    return f"asink {name} --global" if is_home(root) else f"asink {name}"


class Coded(str):
    """What's wrong, in words, with what asink check --json says of it beside them: a code from the table in docs/commands.md, which
    every later 1.x keeps, the field of an agent or a file that it's about, and its places, each a file and an agent, either of which can be
    None. It's the words wherever text goes. A file is from the project's folder, or your home folder, or whole."""
    code: str
    field: str | None
    places: tuple[tuple[str | None, str | None], ...]

    def __new__(
        cls, words: str, code: str, file: str | None = None, agent: str | None = None, field: str | None = None,
        places: Iterable[tuple[str | None, str | None]] = (),
    ) -> Coded:
        made = super().__new__(cls, words)
        made.code, made.field, made.places = code, field, tuple(places) or ((file, agent),)
        return made

    def reworded(self, words: str) -> Coded:
        return Coded(words, self.code, field=self.field, places=self.places)

    def within(self, file: str | None = None, agent: str | None = None, field: str | None = None) -> Coded:
        """The same, with these where it has none of its own, from whoever knows where the words came from."""
        return Coded(self, self.code, field=self.field or field, places=[(its or file, whose or agent) for its, whose in self.places])


def reworded(text: str, words: str) -> str:
    """words in the place of text, with what text has beside its own, if it's Coded."""
    return text.reworded(words) if isinstance(text, Coded) else words


def error_line(problem: str, code: str, file: str | None = None) -> Coded:
    """A line of asink check's for a problem. code and file are for one that doesn't have its own."""
    problem = (problem if isinstance(problem, Coded) else Coded(problem, code)).within(file)
    return problem.reworded(f"error  {problem}")


def escaped(text: str) -> str:
    """text on one line. Characters that aren't printable, such as control characters and every kind of
    line break, are escaped, so a file name can't add a line or send your terminal escape codes."""
    return reworded(text, "".join(char if char.isprintable() else ascii(char)[1:-1] for char in text))


def shown(text: str, root: Path) -> str:
    """A line of text for you or the AI, escaped. Paths in your home folder are written from ~/, so neither
    you nor the AI takes ~/.asink/agents.toml for a project's .asink/agents.toml."""
    text = escaped(text)
    return reworded(text, re.sub(r"(?<![\w/\\~])\.(?=[a-z])", "~/.", text)) if is_home(root) else text  # not in C:\Users\sam\.claude


def formats_for(tools: Collection[str]) -> list[str]:
    """The formats of FIRST_TOOLS, chosen or not, and of each tool added since that's among these."""
    used = {fmt for tool, (_, formats, _) in TOOLS.items() if tool in FIRST_TOOLS or tool in tools for fmt in formats}
    return [fmt for fmt in FORMATS if fmt in used]


def hook_files_for(tools: Collection[str]) -> list[str]:
    """Those of HOOK_FILES that are of FIRST_TOOLS, chosen or not, and of each tool added since that's among these."""
    used = {setting for tool, (_, _, settings) in TOOLS.items() if tool in FIRST_TOOLS or tool in tools for setting in settings}
    return [setting for setting in HOOK_FILES if setting in used]


def _copy_folders(root: Path, tools: Collection[str] | None = None) -> tuple[str, ...]:
    """Where each tool reads its agents. Given the tools in config.toml, only the folders of formats_for."""
    return tuple(_at(root, FORMATS[fmt].folder) for fmt in formats_for(TOOLS if tools is None else tools))


def read_folders(root: Path, fmt: str) -> list[str]:
    """Where a tool reads its agents in a format: the folder of its copies, then its older names, if the tool still reads those, then any others."""
    form, (top, _, name) = FORMATS[fmt], _at(root, FORMATS[fmt].folder).rpartition("/")
    others = [folder for folder in form.others if is_home(root) or not folder.startswith(".config/")]  # which it reads only in your home folder
    return [*dict.fromkeys(f"{above}/{folder}" for above in (top, *form.tops) for folder in (name, *form.older)), *others]


def _copy_path(root: Path, fmt: str, stem: str) -> str:
    """Where an agent's copy goes in a format."""
    return f"{_at(root, FORMATS[fmt].folder)}/{stem}{FORMATS[fmt].suffix}"


def _apply(root: Path, changes: dict[str, str | None], modes: dict[str, int] | None = None, later: Collection[str] = ()) -> list[str]:
    """Make the changes plan() checked, and say what they were. Old files go first, so removing
    Reviewer.md can't take the reviewer.md written in its place. A copy is written whole, and a
    file of yours, such as .gitignore, updated. modes has the mode of each file that must
    have one, such as a skill's own or 0o600 for one only you may read, and later those the caller makes itself, once these are done."""
    copies, modes = _copy_folders(root), modes or {}
    said = [
        f"{'removed' if text is None else 'updated' if rel.rpartition('/')[0] not in copies and not rel.startswith(f'{SKILL_COPIES}/') and (root / rel).exists() else 'wrote'} {_named(rel)}"
        for rel, text in changes.items()
    ]
    for rel in [rel for rel, text in changes.items() if text is None and rel not in later]:
        _remove(root, rel)
    for rel, text in changes.items():
        if text is not None and rel not in later:
            _write(root, rel, text, modes.get(rel))
    return said


def _named(value: str, quote: str = "") -> str:
    """A name or path from a file, for a message: as it is, in the quotes given, if it's plain, or
    else in JSON's, so a newline, or words a cloned repo chose, can't pass for asink's own. In quotes
    it's a value, not a path you need whole, so a very long one is cut short."""
    value = _short(value) if quote else value
    return f"{quote}{value}{quote}" if re.fullmatch(r"[A-Za-z0-9_./~-]+", value) else json.dumps(value, ensure_ascii=False)


def _short(value: str) -> str:
    return value if len(value) <= 100 else f"{value[:100]}..."


def _from_home(path: Path) -> str:
    """path, from ~/ if it's in your home folder, so a message doesn't tell the AI your user name."""
    for home in (Path.home(), Path.home().resolve()):
        if path.is_relative_to(home):
            return Path("~", path.relative_to(home)).as_posix()  # ~ for your home folder itself
    return path.as_posix()


def _where(root: Path) -> str:
    """root, for a message."""
    return "your home folder" if is_home(root) else _from_home(root)


def _message(error: Exception) -> str:
    """An error's text. One from the system, which names the files it was given with the whole path,
    names them from ~/ instead, if they're in your home folder."""
    if isinstance(error, OSError) and error.strerror and error.filename is not None:
        paths = [_named(_from_home(Path(str(path)))) for path in (error.filename, error.filename2) if path is not None]
        return Coded(f"{error.strerror}: {' -> '.join(paths)}", "file-unreadable", str(error.filename))
    return error.args[0] if error.args and isinstance(error.args[0], Coded) else str(error)


def _reason(error: Exception) -> str:
    """What a reader found wrong. Text nested deeper than Python's stack goes is an error too, not a traceback."""
    return "nested too deeply to read" if isinstance(error, RecursionError) else str(error)


def _find_program(name: str, windows: bool = os.name == "nt") -> str | None:
    """The full path of a program such as uv, from the full paths on PATH only, and never the current folder, where a
    project could hold one of the same name. On Windows, only a .exe. None if there's none."""
    program = f"{name}.exe" if windows else name
    for entry in os.environ.get("PATH", "").split(os.pathsep):
        folder = Path(entry.strip('"') if windows else entry)
        # os.path's, since Path's raise an error for a folder you can't open on Python 3.12 and 3.13.
        if folder.is_absolute() and os.path.isdir(folder) and not folder.samefile(Path.cwd()):  # before anything in it is opened
            path = folder / program
            if os.path.isfile(path) and os.access(path, os.X_OK):
                return str(path)
    return None


def _to_paste(path: str) -> str | None:
    """A program's full path on Windows, as you'd paste it into cmd or PowerShell, or None if no way to write it works in both.
    PowerShell takes a path that starts with a quote for text, not a program, so the quotes start after the drive."""
    if not path.isprintable() or re.search(r"[\[\]]", path):  # which could hide something, or PowerShell can read as a wildcard
        return None
    if re.fullmatch(r"[A-Za-z]:\\[A-Za-z0-9_.~\\-]+", path):
        return path
    return f'{path[:3]}"{path[3:]}"' if re.fullmatch(r'[A-Za-z]:\\[^"“”„%$`]+', path) else None


def _read(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8", errors="replace") if path.is_file() else None
    except FileNotFoundError:  # a hook running at the same time has just removed it
        return None


def _contents(path: Path, most: int) -> tuple[bytes, int]:
    """What's in a file, up to one byte more than most, and its mode. It's opened once, never through a symlink in its place,
    and only what was there just before counts, so another file can't be swapped in between a check and the read."""
    flags = getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)  # which Windows lacks. Without the second, a pipe would wait.
    for _ in range(3):  # an editor may have just replaced it
        seen = os.lstat(path)
        if not stat.S_ISREG(seen.st_mode):
            break
        with open(path, "rb", opener=lambda name, given: os.open(name, given | flags)) as file:
            opened = os.fstat(file.fileno())
            if os.path.samestat(seen, opened):
                return file.read(most + 1), opened.st_mode
    raise OSError(errno.EBUSY, "This changed while asink read it", str(path))


def _whole(root: Path, rel: str) -> bytes | None:
    """One of asink's files as it is, or None if it isn't there, to add to it, or to tell whether it changed while you were reading."""
    path = _inside(root, rel)
    return path.read_bytes() if path.is_file() else None


def _start(path: Path | str, most: int) -> bytes:
    """The start of a file, up to most bytes, wherever a link leads."""
    with open(path, "rb") as file:
        return file.read(most)


def _real(path: Path) -> Path:
    """path with every symlink in it followed, or an error where one can't be, as for a loop, or a
    chain of them too long for the system to look up, where Python's lenient realpath would guess.
    Only the part that doesn't exist yet, as for a file asink is about to write, is taken as it is."""
    try:
        if os.name == "nt":  # where realpath, for a link to nothing yet, can leave links in the path it gives
            try:
                return Path(os.path.realpath(path, strict=True))
            except FileNotFoundError:
                if path == path.parent:  # a drive that isn't there
                    return path
            # So the folder is followed first, then the link in it, if it's one, a step at a time.
            path = _real(path.parent) / path.name
            target = _link_target(path)
            return path if target is None else _real(Path(os.path.normpath(path.parent / target)))
        return Path(os.path.realpath(path, strict=os.path.ALLOW_MISSING))  # from Python 3.12.11 and 3.13.4
    except RecursionError:  # Python 3.12's follows each link one call deeper, so 1,100 in a chain run out of stack
        raise OSError(errno.ELOOP, os.strerror(errno.ELOOP), str(path)) from None


def _is_link(path: Path | os.DirEntry[str]) -> bool:
    """Whether path is a symlink, or on Windows, a junction, without following it."""
    return path.is_symlink() or path.is_junction()


def _link_target(path: Path) -> str | None:
    """Where the link at path leads, or None if there's no link."""
    try:
        target = os.readlink(path)
    except OSError as error:
        # 4390: Windows' error for a file that isn't a link, as one a hook running at the same time has just written
        if isinstance(error, FileNotFoundError) or getattr(error, "winerror", None) == 4390:
            return None
        raise
    # Windows gives a full path as \\?\C:\... or \\?\UNC\server\..., and _inside compares it with the project's, C:\...
    if target.startswith("\\\\?\\UNC\\"):
        return "\\\\" + target.removeprefix("\\\\?\\UNC\\")
    return target.removeprefix("\\\\?\\") if re.match(r"\\\\\?\\[A-Za-z]:", target) else target


def _windows_order(target: str) -> str:
    """A link's target with each .. worked out in its text, before any link in it is followed, as Windows does.
    macOS and Linux follow the links first, so there it's as it is."""
    return os.path.normpath(target) if os.name == "nt" else target


def _check_way(root: Path, rel: str | Path, windows: bool = os.name == "nt") -> None:
    """On Windows, in a project, an error if a link on the way to rel leads to a network or device path. It
    looks only at the links themselves, never at what they lead to, so call it before anything opens rel.
    Whether rel is inside the project is for _inside to say."""
    if not windows or is_home(root):
        return
    project, names, links = root.resolve(), Path(rel).parts, []
    ways = [(project, project)]
    for index, name in enumerate(names):
        try:
            ways = [end for place, opened in ways for end in _step(place, opened, name, links)]
        except (OSError, RecursionError, ValueError) as error:
            reason = str(error) if isinstance(error, ValueError) else "leads through symlinks asink can't follow, so asink won't touch it."
            raise ValueError(Coded(f"{_named('/'.join(names[:index + 1]))} {reason}", "path-unsafe", "/".join(names[:index + 1]))) from None


def _step(place: PurePath, opened: PurePath, name: str, links: list[PurePath], above: tuple = ()) -> list[tuple[PurePath, PurePath]]:
    """Where name in a folder leads, for _check_way, with every link on the way followed: nowhere, if it isn't there.
    The folder is given twice, as Windows takes a link's .. from either: place, with no links in it, and
    opened, which still has the junctions it was reached through. links gets each link followed, and above has
    those that lead to this one."""
    ends = []
    for name in dict.fromkeys((name, name.rstrip(". ") or name)):  # Windows may leave out dots and spaces at a name's end
        here, said = place / name, opened / name
        try:
            info = os.lstat(_exactly(here))
        except FileNotFoundError:
            continue
        except OSError:  # as for a folder you can't look in
            ends.append((here, said))
            continue
        junction = getattr(info, "st_reparse_tag", 0) == 0xA0000003  # stat.IO_REPARSE_TAG_MOUNT_POINT, which only Windows has
        if not junction and not stat.S_ISLNK(info.st_mode):
            ends.append((here, said))
            continue
        links.append(here)
        if len(links) > 1000:
            raise ValueError("leads through more symlinks than asink can follow, so asink won't touch it.")
        target = os.readlink(_exactly(here))
        if _leads_off(target):
            raise ValueError("is a link, or goes through one, to a network or device path, so asink won't open it. Remove the link, then run asink sync.")
        if (here, said) in above or len(above) == 100:  # a loop, or more links than the 63 Windows follows, so it opens nothing
            continue
        target = PureWindowsPath(ntpath.normpath(re.sub(r"^\\\\\?\\([A-Za-z]:)", r"\1\\", target)))  # Windows works out .. in the text first
        if target.is_absolute():
            starts = [(type(here)(target.anchor), target.parts[1:])]  # from its drive, for the links on that way too
        else:
            down = [part for part in target.parts if part != ".."]
            base, other = here.parent, said.parent
            for _ in range(len(target.parts) - len(down)):  # each .. is at the start now
                base, other = base.parent, other.parent
            starts = [(base, down)] + ([(type(here)(other.anchor), [*other.parts[1:], *down])] if other != base else [])
        for start, names in starts:
            ways = [(start, start)]
            for part in names:
                ways = [end for way in ways for end in _step(*way, part, links, (*above, (here, said)))]
            ends += [(end, said if junction else as_opened) for end, as_opened in ways]
    return ends


def _exactly(path: PurePath) -> str:
    """path for Windows to take as it is, at any length, rather than with a name's last dots left out. No other path changes."""
    text = str(path)
    if re.match(r"[A-Za-z]:\\", text):
        return f"\\\\?\\{text}"
    return f"\\\\?\\UNC\\{text[2:]}" if re.match(r"\\\\[^\\?.]", text) else text


def _leads_off(target: str) -> bool:
    """Whether a link's target, as Windows gives it, may be a network or device path: any that starts with a
    slash, unless it's a drive's or a volume's, and one on a drive with no slash after it, such as C:name. Also
    one with a colon in a name, as in one:x, which no file's name can hold, and Windows may read as one."""
    if local := LOCAL_TARGET.match(target):
        return ":" in target[local.end():]
    path = PureWindowsPath(target)
    return target[:1] in ("\\", "/") or bool(path.drive) and not path.is_absolute() or ":" in target[len(path.drive):]


def folder_outside(root: Path, path: str, windows: bool = os.name == "nt") -> Path:
    """The folder that a path in agents.toml names, from the project's, or from ~/. An error if Windows takes its text for a network or device
    path, since just opening one can sign you in to another computer. That's so on every system, as the path is committed for all of them.
    It opens nothing. The links on the way are for check_links_outside, so call that too before anything opens the folder, or asks if it's there."""
    text = f"{Path.home()}{path[1:]}" if path == "~" or path.startswith(("~/", "~\\")) else path
    plain = text.replace("/", "\\")
    rest = plain[2:] if re.match(r"[A-Za-z]:\\", plain) else plain
    # No name on Windows has a colon in it, but Windows can read one:x as one, and so follow a link named one.
    if plain.startswith(("\\\\", "\\??\\")) or (":" in rest if windows else re.match(r"[A-Za-z]:", rest)):
        raise ValueError(f"{_named(path)} is a network or device path, or a drive with no slash after it, so asink won't open it. Use a folder on this computer.")
    return Path(os.path.normpath(root / text))


def check_links_outside(path: Path, windows: bool = os.name == "nt") -> None:
    """On Windows, an error if a link on the way to path, from its drive down, leads to a network or device path. For a file outside
    the project, since _check_way starts from a project's folder, and leaves out your home folder."""
    if not windows:
        return
    drive, links = type(path)(path.anchor), []
    ways = [(drive, drive)]
    try:
        for name in path.parts[1:]:
            ways = [end for way in ways for end in _step(*way, name, links)]
    except (OSError, RecursionError, ValueError):
        raise ValueError(f"{_named(_from_home(path))} goes through a link to a network or device path, or one asink can't follow, so asink won't open it.") from None


def _inside(root: Path, rel: str) -> Path:
    """Where root / rel really is, for asink to read or change it there and nowhere else. In a
    project, an error if a symlink takes it out of the project, as one a cloned repo commits could,
    or into git's own files in .git."""
    _check_way(root, rel)
    try:
        place, project = _real(root / rel), _real(root)
    except OSError as error:
        raise ValueError(Coded(f"{_named(rel)} leads through symlinks asink can't follow ({error.strerror}), so asink won't touch it.", "path-unsafe", rel)) from None
    if is_home(root):
        return place
    if not place.is_relative_to(project):
        raise ValueError(Coded(f"{_named(rel)} leads to {_named(_from_home(place))}, out of the project, through a symlink, so asink won't touch it.", "path-unsafe", rel))
    if ".git" in (part.casefold() for part in place.relative_to(project).parts):  # .GIT too, where it's the same folder
        raise ValueError(Coded(f"{_named(rel)} leads to {_named(place.relative_to(project).as_posix())}, among git's own files, through a symlink, so asink won't touch it.", "path-unsafe", rel))
    return place


def in_another_project(root: Path, place: Path) -> bool:
    """Whether a place that links lead to from root is in another project with an .asink/, whose own asink looks after the copies there."""
    top, own = _real(root), _real(root / ".asink").parent  # which may be your dotfiles
    return any(os.path.lexists(above / ".asink") for above in place.parents if above != own and not top.is_relative_to(above))


def leads_away(root: Path, rel: str) -> bool:
    """Whether a link takes rel out of the project, or into another one, for a file or folder of a tool you don't use. asink takes what it once wrote
    out of there, but such a link is none of its business, so it isn't opened, nor an error."""
    try:
        return in_another_project(root, _inside(root, rel))
    except ValueError:
        return True


def _write(root: Path, rel: str, text: str, mode: int | None = None, lasting: bool = False) -> None:
    """Write a new file beside the old one, then move it into place, so asink running in another
    hook never reads half a file. A symlink is followed, and stays one, as dotfiles need.
    The file gets the mode given, or else keeps its own. With lasting, it's on the disk before it's in place, so a power cut can't leave it empty.
    An error names your file, not the new one."""
    place = _inside(root, rel)
    new = place.with_name(f".{place.name}.{os.urandom(4).hex()}.tmp")  # starts with a dot, so plan() skips it
    given, mode = mode, mode if mode is not None else place.stat().st_mode & 0o777 if place.exists() else 0o666  # yours, so a file you keep private stays so
    try:
        place.parent.mkdir(parents=True, exist_ok=True)
        # "x" never opens a symlink left there. surrogateescape writes back bytes that weren't UTF-8.
        made = lambda path, flags: os.open(path, flags, mode)  # private from the start, before it holds any text
        with open(new, "x", encoding="utf-8", errors="surrogateescape", newline="\n", opener=made) as file:
            file.write(text)
            if lasting:
                file.flush()
                os.fsync(file.fileno())
        if given is not None:
            os.chmod(new, given)
        elif place.exists():
            shutil.copymode(place, new)  # exactly, as your umask may have left out some of it
        for wait in (0.05, 0.1, 0.2, 0.4):  # Windows can't replace a file another hook has open, so wait a moment
            try:
                return os.replace(new, place)
            except PermissionError:
                time.sleep(wait)
        os.replace(new, place)
    except OSError as error:
        # Windows says only that there's no such file. 259 characters is the most it takes, unless you've turned long paths on.
        too_long = os.name == "nt" and isinstance(error, FileNotFoundError) and len(str(new)) > 259
        named = place if too_long or error.filename is None or str(error.filename) == str(new) else error.filename  # such as a folder it can't make
        raise OSError(error.errno, "This path is too long for Windows" if too_long else error.strerror, str(named)) from None
    finally:
        if os.name == "nt":  # which won't remove a read-only file, as the new one is if yours is
            with contextlib.suppress(FileNotFoundError):
                os.chmod(new, 0o600)
        new.unlink(missing_ok=True)


def tighten(root: Path, rel: str) -> None:
    """Let only you read a file, if others can. Windows has no such modes, and your home folder is yours there."""
    place = _inside(root, rel)
    if os.name != "nt" and place.stat().st_mode & 0o077:
        place.chmod(0o600)


def _remove(root: Path, rel: str) -> None:
    """Remove a file from the folder it's really in, and if it's a symlink, the link itself, not
    the file it leads to, which would leave a link to nothing in the way of a new copy. A skill's copy is
    a folder, as is a package's text, so its folders go too, once they're empty."""
    folder, _, name = rel.rpartition("/")
    (_inside(root, folder) / name).unlink(missing_ok=True)  # missing_ok: a hook running at the same time may have removed it
    while folder.startswith((f"{SKILL_COPIES}/", PACKAGES)):
        try:
            _inside(root, folder).rmdir()
        except OSError:  # not empty, or a hook running at the same time has removed it
            break
        folder = folder.rpartition("/")[0]
