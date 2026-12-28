"""Packages from a link: reading one from a git repository, with the git you have. Nothing is checked out, so nothing in it can run. git runs in an empty repository in a temporary folder, never in your
project, and apart from your terminal. It can't ask you anything, and asink stops it and all it started at a limit, at Ctrl+C or when the terminal closes.
Only asink add and asink update load this module: sync, check, watch and the hooks never use the network."""

from __future__ import annotations

import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from functools import partial
from pathlib import Path

from .hooks import _own_record, _project_code, _record_place, _write_record, account_home, accounts_folder
from .paths import _contents, _from_home, _named, _same, _short, escaped
from .source import ADDRESS, COMMIT, FILES, MOST_SOURCE, has_key

try:
    import resource
except ImportError:  # on Windows, where links don't work yet
    resource = None
if sys.platform == "darwin":
    import ctypes

    _LIB = ctypes.CDLL("/usr/lib/libproc.dylib")

# The limits, for each package. A server chooses how much it sends, and how slowly.
MOST_SECONDS = 60
MOST_MEMORY = 300 * 1024 ** 2  # bytes, for git and all it started. macOS has no limit of its own that works, so asink looks every LOOK seconds.
LOOK = 0.05
MOST_PIECE = 20  # MB, for any one piece of memory. git itself refuses a bigger one, also for a server's list of names, since asink's look could come too late.
MOST_FILE = 20 * 1024 * 1024  # bytes in any file they write, their messages too. They inherit this one, so it holds even if asink is gone.

MOST_WORDS = 200  # characters of what git or the server said

CANT_COUNT = "asink can't tell how much memory a program uses on this system, so it can't limit git, and won't read links here."
# The only variables of yours that reach git. Many others name a program: SHELL and SSH_ASKPASS for ssh, DEVELOPER_DIR for Apple's git, BASH_ENV for a login
# helper. An inherited GIT_DIR points git at another repository.
KEPT = (
    "HOME", "USER", "LOGNAME", "TMPDIR", "XDG_CONFIG_HOME", "XDG_RUNTIME_DIR", "SSH_AUTH_SOCK", "GH_CONFIG_DIR", "GH_TOKEN", "GITHUB_TOKEN",
    "https_proxy", "HTTPS_PROXY", "all_proxy", "ALL_PROXY", "no_proxy", "NO_PROXY",
    "GIT_SSL_CAINFO", "GIT_SSL_CAPATH", "SSL_CERT_FILE", "SSL_CERT_DIR", "NIX_SSL_CERT_FILE",
)
# Those that lead to settings, logins or certificates, which can't be a project's.
PLACES = ("HOME", "XDG_CONFIG_HOME", "GH_CONFIG_DIR", "GIT_SSL_CAINFO", "GIT_SSL_CAPATH", "SSL_CERT_FILE", "SSL_CERT_DIR", "NIX_SSL_CERT_FILE")
VARIABLES = {
    "GIT_ALLOW_PROTOCOL": "https:ssh",  # no other kind of address, wherever it comes from
    "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "0",  # no question about a login. The settings below have the rest of it.
    "GIT_NO_LAZY_FETCH": "1",  # git doesn't go back to the server by itself for what it misses
    "GIT_ALLOC_LIMIT": f"{MOST_PIECE}m", "MallocLargeCache": "0",  # the second is macOS's own. Otherwise it keeps much of what git has let go.
    "LC_ALL": "C",
}
SETTINGS = {
    "http.followRedirects": "false",  # only the address you see
    "transfer.bundleURI": "false", "fetch.uriProtocols": "", "promisor.acceptFromServer": "none",  # and no download from a second one
    "core.askPass": "", "credential.interactive": "false",
    "http.extraHeader": "",  # not a header you set for every host, which may hold a login. One for a single host is still sent.
    "http.emptyAuth": "false", "http.allowNTLMAuth": "false",  # on Windows, a server could get a form of your password
    "http.sslVerify": "true",
    "core.hooksPath": os.devnull, "maintenance.auto": "false", "gc.auto": "0",  # nothing else runs, or is left running
    "fetch.unpackLimit": "1",  # each fetch in one file, for MOST_FILE
    "pack.threads": "1",  # or each thread has pieces of memory of its own
    "core.deltaBaseCacheLimit": "1m",  # nor are big pieces kept for later
}
# The servers you said yes to, on this computer only, as RECORD in hooks.py is. asink never asks about the four that many packages are on.
HOSTS = ".local/state/asink/hosts.json"
KNOWN = ("github.com", "gitlab.com", "codeberg.org", "bitbucket.org")
USUAL_PORTS = {"https": "443", "ssh": "22"}
# What starts git, so that git and all it started stop when asink ends, however that is, also by kill -9. Its stdin is a pipe that only asink holds open, so
# that closes then. kill -9 0 is its own group, which git is in too, so it can't be a stranger's.
GUARD = """exec 3<&0 </dev/null
"$@" 3<&- &
git=$!
exec 2>/dev/null
(read -r _ <&3; kill -9 0) &
wait $git
code=$?
kill -9 $!
wait
exit $code"""
# No question from ssh, and no key of yours for a server it doesn't know. ssh takes the first value it's given, so these win over your settings.
SSH_OPTIONS = "-o BatchMode=yes -o StrictHostKeyChecking=yes -o VerifyHostKeyDNS=no -o ForwardAgent=no"
_WORD = r"""(?:\\.|"(?:\\.|[^"\\])*"|'[^']*'|[^\s"'\\;&|<>()`])+"""  # in a shell's command
SSH_PROGRAM = re.compile(rf"\s*(?:[A-Za-z_]\w*=(?:{_WORD})?\s+)*({_WORD})(?=\s|\Z)", re.DOTALL)
FETCH = ("fetch", "--depth=1", "--no-tags", "--no-recurse-submodules", "--no-write-fetch-head")
WITHOUT_CONTENTS = "--filter=blob:none"
NOT_LISTED = "does not allow request for unadvertised object"  # git's words for a server that gives only what a branch or tag leads to
PROGRESS = re.compile(r"^(?:[A-Z][a-z]+ [a-z]+: +\d+% \(\d+/\d+\)[^\r\n]*\r)+", re.MULTILINE)  # git's own, on the same row as an error after it
KINDS = {"120000": "a link", "040000": "a folder", "160000": "another repository"}  # what isn't a file, by git's number for it


@dataclass(frozen=True)
class Found:
    """What's in a repository. The first three are as read_files gives them: where it is, as shown, the bytes of those of FILES it has, and its name. Then
    the commit they're from, and git's full name for rev, or the commit's id if that's what you gave, or "" if you gave none."""
    place: str
    files: dict[str, bytes]
    name: str
    commit: str
    rev: str


class NoLinks(ValueError):
    """No link can be read here, whatever it is."""


class GitFailed(ValueError):
    """git ended with an error. said is all that it printed about it, which can have a server's words, or a login."""

    def __init__(self, said: str) -> None:
        super().__init__(f"git ended with an error. {_last_words(said)}")
        self.said = said


class CantRead(ValueError):
    """git couldn't read a repository. rows are what to say of it after this, and command is what you can try yourself, or "". Each needs a row of its own.
    moved is whether the server sent git to another address, where asink doesn't go."""

    def __init__(self, address: str, said: str) -> None:
        super().__init__(f"can't read {address}")
        self.command = f"git -C / ls-remote {address}"  # as asink does, without the settings of the project you're in, which can name a program
        own, fatal = _own_words(said)
        if said.count("fatal: ") > 1:  # only a server's error in the middle of a fetch has lines without remote:, and git's own error comes after it
            own = fatal = ""
        elif fatal != "fatal: Could not read from remote repository.":  # which is what git says after an error of ssh's
            own = ""
        self.moved = bool(re.fullmatch(r"fatal: unable to access '.*': The requested URL returned error: 30[12378]", fatal))
        why = "You may be offline, or the repository is gone, renamed or private. asink can read it once this works without asking you anything:"
        if self.moved:
            maybe = "Open it" if address.endswith(".git") else f"That may be {address}.git, or open it"  # as at GitLab
            why, self.command = f"It leads to another address, and asink visits only the one you give. {maybe} in a browser to see where it is now, and use that address instead.", ""
        elif "HOST IDENTIFICATION HAS CHANGED" in own:
            why, self.command = "The server's key isn't the one that ssh has for it. Find out why before you connect to it.", ""
        elif "Host key verification failed." in own:
            why, self.command = "ssh doesn't know this server yet, so it wasn't offered a key of yours. Use the https address, or connect to it once with ssh if you know whose server it is.", ""
        elif "Permission denied (" in own:
            why = f"If your ssh key has a passphrase, run ssh-add first. {why}"
        self.rows = [_last_words(said), why]


# What git says.


def _without_login(text: str) -> str:
    return re.sub(r"(?<=://)[^/\s]*@", "", text)


def _own_words(said: str) -> tuple[str, str]:
    """What git and ssh said themselves, up to git's first fatal error, and that error. asink's advice goes by these alone, since the rest can be the
    server's words: git puts remote: before them, or they're in or after an error."""
    before, fatal, rest = f"\n{PROGRESS.sub('', said)}".partition("\nfatal: ")
    return "\n".join(line for line in before.split("\n") if not line.startswith("remote: ")), f"{fatal}{rest}".strip("\n").partition("\n")[0]


def _last_words(said: str) -> str:
    """The line that says what went wrong, which can be the server's: git's last one, or the one before what git says after any error of ssh's."""
    lines = [line.strip() for line in said.splitlines() if line.strip()]
    ending = "fatal: Could not read from remote repository."
    lines = lines[:lines.index(ending)] or [ending] if ending in lines else lines or ["nothing"]
    words = _without_login(lines[-1].removeprefix("fatal: "))
    if has_key(words):
        return "What git or the server said isn't shown, in case it has a key."
    return f"Git or the server said: {escaped(words)[:MOST_WORDS]}"


# Which servers asink may visit. A project you cloned can name any, also one on your own network.


def host_of(address: str) -> str:
    """The server that an address names, as asink keeps your yes to it: its kind, host and port, such as https://git.example.com:8443. Not what the name leads
    to, which changes with your network, and which git looks up itself. A port of its own counts, since something else on that computer can be behind it."""
    whole, kind = ADDRESS.fullmatch(address), "https" if address.startswith("https://") else "ssh"
    port = re.match(":([0-9]+)/", whole["after"] or "")  # what's after the : in git@github.com:you/my-agents is a path
    return f"{kind}://{whole['host'] or whole['name']}{f':{port[1]}' if port and port[1] != USUAL_PORTS[kind] else ''}"


def new_hosts(addresses: Iterable[str]) -> list[str]:
    """The servers of these addresses that asink asks about first, since you haven't said yes to them on this computer."""
    hosts = [host for host in dict.fromkeys(map(host_of, addresses)) if host.partition("://")[2] not in KNOWN]
    yes = _said_yes() if hosts else []
    return [host for host in hosts if host not in yes]


def _said_yes() -> list[str]:
    """The servers in the record, or none if asink can't be sure that only you wrote it. Then it asks again."""
    try:
        record = _own_record(_record_place(account_home(), HOSTS), HOSTS)
    except (OSError, ValueError):
        return []
    hosts = record.get("hosts") if isinstance(record, dict) and record.get("version") == 1 else None
    return hosts if isinstance(hosts, list) and all(isinstance(host, str) for host in hosts) else []


def keep(hosts: Iterable[str]) -> None:
    """Keep your yes to these servers."""
    _write_record(account_home(), HOSTS, {"version": 1, "hosts": sorted({*_said_yes(), *hosts})})


# Finding git.


def _in_a_clone(path: str, home: Path) -> Path | None:
    """The clone that a path is in, as it's written or by its links, if it's in your home folder, or if you're in it too. Not your home folder itself,
    which can have your dotfiles, and not Homebrew's in /opt."""
    here = Path(os.path.realpath(os.curdir))
    for place in (Path(os.path.abspath(path)), Path(os.path.realpath(path))):
        for one in (place, *place.parents):
            if not os.path.lexists(one / ".git") or _same(one, home):
                continue
            if any(_same(above, home) for above in one.parents) or any(_same(above, one) for above in (here, *here.parents)):
                return one
    return None


def _from_a_project(path: str, home: Path) -> str:
    """Where a path is, if a cloned project could have brought what's there, or "" if not."""
    if clone := _in_a_clone(path, home):
        return f"{_named(_from_home(clone))}, a clone"
    return _project_code(path) or ""


def _path(home: Path) -> tuple[str, str]:
    """PATH for git, and for the ssh and login helpers that it starts: its full paths only, without the folders of any clone in your home folder or around
    you, of the project you're in, of the virtual environment that's active, and the one you're in. So none of these programs can come from a cloned
    project. Then where the first git is that this left out, or ""."""
    kept, without = [], ""
    for folder in os.environ.get("PATH", "").split(os.pathsep):
        if os.path.isabs(folder) and os.path.isdir(folder):
            where = "the folder you're in" if os.path.samefile(folder, os.curdir) else _from_a_project(os.path.join(folder, "git"), home)
            if not where:
                kept.append(folder)
            elif not without and shutil.which("git", path=folder):
                without = where
    return os.pathsep.join(kept), without


def _home() -> Path:
    try:
        return accounts_folder()
    except ValueError as error:
        raise NoLinks(str(error)) from None


def _unfit(name: str, home: Path) -> str:
    """Why one of PLACES doesn't reach git, or "" if it does."""
    value = os.environ.get(name, "")
    for path in value.split(os.pathsep) if name == "SSL_CERT_DIR" else [value]:  # which can be a list, as PATH is
        if not os.path.isabs(path):
            return "it isn't a full path"
        if where := _from_a_project(os.path.join(path, "x"), home):  # so a folder counts as in itself
            return f"it's in {where}"
    return ""


def _home_is_a_projects(home: Path) -> bool:
    """Whether HOME could be a project's. asink takes the folder that it names for your home folder, and so for no project, whatever it has. So it can't be
    around you either, unless it's your account's."""
    named = os.environ.get("HOME")
    if named is None or os.path.isabs(named) and _same(Path(named), home):
        return False
    here = Path(os.path.realpath(os.curdir))
    return bool(_unfit("HOME", home)) or any(_same(Path(named), above) for above in (here, *here.parents))


def unused(addresses: Iterable[str]) -> list[str]:
    """A line for each variable of yours that would change how git reads these addresses, but that asink doesn't use."""
    try:
        home = _home()
    except NoLinks:  # which reading one then says
        return []
    lines = [f"asink doesn't use {name}, since {why}." for name in PLACES[1:] if os.environ.get(name) and (why := _unfit(name, home))]
    if any(not address.startswith("https://") for address in addresses):
        lines += [f"asink doesn't use {name}. Put it in core.sshCommand in your git settings." for name in ("GIT_SSH_COMMAND", "GIT_SSH") if os.environ.get(name)]
    return lines


# Running it.


@contextmanager
def _held() -> Iterator[list[int]]:
    """Hold back Ctrl+C, Ctrl+\\, a closed terminal and SIGTERM until git is stopped and its folder is gone. Then each does what it does without asink. Gives
    the list of those that came. Ctrl+Z does nothing meanwhile, since it would pause asink and its limits, but not git."""
    came: list[int] = []
    before = {}
    for number in (signal.SIGINT, signal.SIGQUIT, signal.SIGTERM, signal.SIGHUP):
        if signal.getsignal(number) is not signal.SIG_IGN:  # as nohup leaves it
            before[number] = signal.signal(number, lambda number, _: came.append(number))
    before[signal.SIGTSTP] = signal.signal(signal.SIGTSTP, signal.SIG_IGN)
    try:
        yield came
    finally:
        for number, handler in reversed(before.items()):  # Ctrl+C last, since it can be an error at once
            signal.signal(number, signal.SIG_DFL if handler is None else handler)
        if came:
            os.kill(os.getpid(), came[0])


@contextmanager
def _pipe() -> Iterator[int]:
    """The reading end of a pipe, for GUARD. Its other end is open for as long as this runs, and no program that asink starts gets it."""
    ours, its = os.pipe()
    try:
        yield ours
    finally:
        os.close(ours)
        os.close(its)


@contextmanager
def _git(address: str) -> Iterator[Git]:
    """git for one package, in a temporary folder that's gone afterwards, however this ends."""
    with _held() as came, tempfile.TemporaryDirectory(prefix="asink-") as folder:
        yield Git(address, folder, came)


class Git:
    """git, for reading one package: the program, what asink sets for it, its empty repository, and its limits. folder is a temporary one, and came is
    _held's list."""

    def __init__(self, address: str, folder: str, came: list[int]) -> None:
        self.address, self.folder, self.came = address, folder, came
        self.until = time.monotonic() + MOST_SECONDS
        home = _home()
        if _home_is_a_projects(home):
            raise NoLinks("HOME isn't your account's home folder, and leads to where a project's files can be, so git would use its settings. Unset HOME, or set it to your home folder.")
        path, without = _path(home)
        git = shutil.which("git", path=path)
        if not git and without:
            raise NoLinks(f"links need git, and the one on your PATH is in {without}, so asink doesn't run it. Put another git on your PATH, such as your system's.")
        if not git:
            raise NoLinks("links need git, and it isn't installed. See https://git-scm.com.")
        if not _memory(os.getpgrp()):  # asink's own
            raise NoLinks(CANT_COUNT)
        self.git, self.name = git, "sha1"
        kept = {name: os.environ[name] for name in KEPT if name in os.environ and (name not in PLACES[1:] or not _unfit(name, home))}
        self.env = kept | VARIABLES | {"PATH": path, "SHELL": "/bin/sh"}  # or ssh would take the one your account has

    def start(self, commit: str = "", name: str = "") -> None:
        """Make the empty repository, for commits with ids as long as this one: git can't fetch from one kind of repository into the other. With a name, it's
        another one."""
        self.env["GIT_DEFAULT_HASH"] = kind = "sha256" if len(commit) == 64 else "sha1"
        self.name = name or kind
        self.run("init", "--quiet", "--bare", "--template=")

    def run(self, *args: str, fine: tuple[int, ...] = (0,)) -> bytes:
        """What git prints. An error if it ends with one, or goes over a limit. Either way, nothing it started in its group is left running. It prints to
        files, not pipes, so a process that did leave can't keep asink waiting."""
        settings = [part for name, value in SETTINGS.items() for part in ("-c", f"{name}={value}")]
        command = [self.git, f"--git-dir={os.path.join(self.folder, self.name)}", *settings, *args]
        with tempfile.TemporaryFile(dir=self.folder) as out, tempfile.TemporaryFile(dir=self.folder) as err, _pipe() as stdin:
            process = subprocess.Popen(  # in a session of its own, which has no terminal
                ["/bin/sh", "-c", GUARD, "sh", *command], cwd=self.folder, env=self.env, stdin=stdin, stdout=out, stderr=err, start_new_session=True,
                preexec_fn=partial(_limit_files, MOST_FILE))
            try:
                self._watch(process)
            finally:
                _end(process)
            printed = os.fstat(err.fileno()).st_size
            if process.returncode in fine:
                out.seek(0)
                return out.read()
            if max(printed, os.fstat(out.fileno()).st_size, self._biggest()) >= MOST_FILE:
                raise ValueError(f"reading {self.address} took a file of over {MOST_FILE // 1024 ** 2} MB, so asink stopped it")
            err.seek(max(printed - 100_000, 0))
            said = err.read().decode("utf-8", "replace")
            if re.search(r"^(?:error|fatal): attempting to allocate ", "\n".join(_own_words(said)), re.MULTILINE):
                raise ValueError(f"reading {self.address} took git over {MOST_PIECE} MB of memory at once, so asink stopped it")
            raise GitFailed(said)

    def _watch(self, process: subprocess.Popen) -> None:
        """Wait for git to end, and see that it stays in its limits."""
        while True:
            try:
                process.wait(LOOK)
                return
            except subprocess.TimeoutExpired:
                pass
            if self.came:
                raise KeyboardInterrupt
            if time.monotonic() > self.until:
                raise ValueError(f"reading {self.address} took over {MOST_SECONDS} seconds, so asink stopped it")
            if _memory(process.pid) > MOST_MEMORY:
                raise ValueError(f"reading {self.address} took git over {MOST_MEMORY // 1024 ** 2} MB of memory, so asink stopped it")

    def _biggest(self) -> int:
        """The size of the biggest file git left. The system stops whatever would write one over MOST_FILE right there, and git doesn't take it away."""
        return max((os.lstat(os.path.join(place, name)).st_size for place, _, names in os.walk(self.folder) for name in names), default=0)


if sys.platform == "darwin":

    def _memory(group: int) -> int:
        """The memory that a group of processes uses now, in bytes. This is what the system counts for each, with what it compressed, which ps leaves out."""
        ids, used = (ctypes.c_int * 1024)(), 0
        for one in ids[:max(_LIB.proc_listpgrppids(group, ids, ctypes.sizeof(ids)), 0)]:
            about = (ctypes.c_uint64 * 64)()  # rusage_info_v0 is 12 of them. The 10th is ri_phys_footprint.
            if _LIB.proc_pid_rusage(one, 0, about) == 0:  # or it has just ended
                used += about[9]
        return used

else:

    def _memory(group: int) -> int:
        """The memory that a group of processes uses now, in bytes. 0 on a system that isn't Linux, which has no /proc like this."""
        used = 0
        for one in filter(str.isdigit, os.listdir("/proc") if os.path.isdir("/proc") else ()):
            try:
                about = _contents(Path(f"/proc/{one}/stat"), 10_000)[0].rpartition(b")")[2].split()  # from the 3rd field on, as a program's name can have anything in it
            except OSError:  # it has just ended
                continue
            if int(about[2]) == group:
                used += int(about[21]) * os.sysconf("SC_PAGE_SIZE")
        return used


def _limit_files(most: int) -> None:
    """In git's own process, before it starts. A lower limit of yours stays."""
    yours = resource.getrlimit(resource.RLIMIT_FSIZE)[1]
    most = most if yours == resource.RLIM_INFINITY else min(most, yours)
    resource.setrlimit(resource.RLIMIT_FSIZE, (most, most))


def _end(process: subprocess.Popen) -> None:
    """Stop git, if it's still running, and whatever it left running, and wait for them, since one that's ending can still write a file. Not for long: in a
    container, nothing may take away those that have ended."""
    until = time.monotonic() + 2
    while time.monotonic() < until:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except OSError:  # none is left
            break
        process.poll()
        time.sleep(0.01)
    process.wait()


# Reading a repository.


def read(address: str, rev: str = "", locked: str = "", say: Callable[[str], None] = print) -> Found:
    """Read a package from a repository: at rev, a tag, a branch or a full commit id, or at the newest commit of its default branch. address and rev are as
    read_address and REV take them. locked is the lock's full name for this same rev, if it has one: only that counts then, so that a branch can't take a
    tag's place. say gets a line about the visit, before it."""
    with _git(address) as git:
        given = rev if COMMIT.fullmatch(rev) else ""
        try:
            git.start(given)
            _use_your_settings(git)
        except GitFailed as error:  # also when git can't read your settings, which is never taken for none to stop at
            raise ValueError(f"git ended with an error before it visited {address}. {_last_words(error.said)}") from None
        real = _visit(git, "ls-remote", "--get-url", "--", address).decode("utf-8", "replace").removesuffix("\n")  # which visits nobody
        elsewhere = _without_login(real) != _without_login(address)
        say(f"Reading {address}" + (f" (your git settings: {_shown(real)})" if elsewhere else ""))
        commit, listed, name = (given, given, given) if given else _find(git, rev, locked)
        if len(commit) == 64 and not given:
            git.start(commit)
        try:
            _visit(git, *FETCH, WITHOUT_CONTENTS, "--", address, listed)
        except CantRead as error:
            if given and "not our ref" in error.rows[0]:
                raise ValueError(f"{address} has no commit {rev}.") from None
            if given and NOT_LISTED in error.rows[0]:
                raise ValueError(f"{address} only gives the newest commit of a branch or tag. Give a tag or branch instead, or clone the repository and add its folder.") from None
            raise
        if _visit(git, "cat-file", "-t", commit) != b"commit\n":
            raise ValueError(f"{rev} isn't a commit in {address}, and doesn't lead to one.")
        return Found(address, _files(git, commit, listed), re.split("[/:]", address)[-1].removesuffix(".git"), commit, name)


def _visit(git: Git, *args: str) -> bytes:
    try:
        return git.run(*args)
    except GitFailed as error:
        raise CantRead(git.address, error.said) from None


def _shown(address: str) -> str:
    """An address from your git settings, which can be anything, without a login in it."""
    address = _without_login(address)
    return "an address that isn't shown, in case it has a key" if has_key(address) else _short(escaped(address))


def _use_your_settings(git: Git) -> None:
    """Use your own ssh command, and stop at a setting that could send a login of yours to this address by mistake. git itself reads all the others."""
    listed = git.run("config", "-z", "--get-regexp", r"^(url\..*\.insteadof|core\.sshcommand)$", fine=(0, 1))  # 1 is none
    whole = ADDRESS.fullmatch(git.address)
    before, host = whole["before"] or whole["user"], whole["host"] or whole["name"]
    yours = ""
    for entry in listed.decode("utf-8", "surrogateescape").split("\0")[:-1]:
        name, _, value = entry.partition("\n")
        if name == "core.sshcommand":
            yours = value  # the last one counts
        elif git.address.startswith(value) and len(before) < len(value) < len(before + host):  # it ends inside the host's name
            raise ValueError(
                f"git would treat {host} as {value[len(before):]}, and could send it your login. In your git settings, add a {'/' if '://' in before else ':'} "
                f"to the end of insteadOf = {value}")
    git.env["GIT_SSH_COMMAND"] = _safe_ssh(yours or "ssh")


def _safe_ssh(command: str) -> str:
    """An ssh command with asink's options right after the program. One that runs another program, such as PuTTY's, stays as it is."""
    found = SSH_PROGRAM.match(command)
    if not found or os.path.basename(re.sub(r"[\"'\\]", "", found[1])) != "ssh":
        return command
    return f"{command[:found.end()]} {SSH_OPTIONS}{command[found.end():]}"


def _find(git: Git, rev: str, locked: str) -> tuple[str, str, str]:
    """The commit that rev leads to, the id to ask the server for, and git's full name for rev. A tag comes before a branch, as in git. The id is an annotated
    tag's own, if it's one, since a plain ssh server gives only what it lists by name."""
    names = [locked] if locked else [f"refs/tags/{rev}", f"refs/heads/{rev}"] if rev else ["HEAD"]
    asked = [name for each in names for name in ((f"{each}^{{}}", each) if each.startswith("refs/tags/") else (each,))]  # ^{} is what a tag leads to
    listed = _visit(git, "ls-remote", "--", git.address, *asked).decode("utf-8", "replace")
    there = {name: commit for commit, _, name in (line.partition("\t") for line in listed.split("\n")) if COMMIT.fullmatch(commit)}
    for name in asked:  # exactly these: git also lists each that ends like one
        if name in there:
            whole = name.removesuffix("^{}")
            return there[name], there.get(whole, there[name]), "" if name == "HEAD" else whole
    if locked:
        kind = "tag" if locked.startswith("refs/tags/") else "branch"
        raise ValueError(f"{rev} isn't a {kind} there any more. Set rev to another version, then run asink update.")
    if rev:
        whole = " If it's a commit, give its full id." if re.fullmatch("[0-9a-f]{4,64}", rev) else ""
        raise ValueError(f"{git.address} has no tag or branch {rev}.{whole}")
    raise ValueError(f"{git.address} has no commits on its default branch.")


def _files(git: Git, commit: str, listed: str) -> dict[str, bytes]:
    """The bytes of those of FILES that a commit has. A config.toml counts only beside an agents.toml, as in read_files. listed is as _find gives it."""
    there = {}
    for entry in _visit(git, "ls-tree", "-z", commit, *FILES).decode("utf-8", "replace").split("\0")[:-1]:
        about, _, name = entry.partition("\t")
        there[name] = about.split()
    ids = {}
    for name in FILES:
        if name in there and name.replace("config", "agents") in there:
            number, _, ids[name] = there[name]
            if not number.startswith("100"):
                raise ValueError(f"{name} in {git.address} is {KINDS.get(number, 'something else')}, not a file, so asink won't read it.")
    # A server that can't leave contents out has sent them already, and may refuse to send a file on its own. This only looks: it downloads nothing.
    looked = _visit(git, "rev-list", "--objects", "--missing=print", commit, "--", *ids).decode() if ids else ""
    if {line[1:] for line in looked.splitlines() if line.startswith("?")} & set(ids.values()):
        try:
            git.start(commit, "files")  # another repository. Otherwise git holds an object that comes again beside the one it has, up to five pieces of memory at once.
            _visit(git, *FETCH, WITHOUT_CONTENTS, "--", git.address, *sorted(set(ids.values())))
        except CantRead as error:
            if NOT_LISTED not in error.rows[0]:
                raise
            git.start(commit, "whole")  # it left them out, and won't give them one by one either. So once more, with everything in that commit.
            _visit(git, *FETCH, "--", git.address, listed)
    for name, one in ids.items():
        if int(_visit(git, "cat-file", "-s", one)) > MOST_SOURCE:
            raise ValueError(f"{name} in {git.address} is over 1 MiB, more than asink reads.")
    return {name: _visit(git, "cat-file", "blob", one) for name, one in ids.items()}
