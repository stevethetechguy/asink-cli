"""Packages from a link: running the git you have, to read one from a repository. git runs in an empty repository in a temporary folder, never in your
project, and apart from your terminal. It can't ask you anything, and asink stops it and all it started at a limit, at Ctrl+C or when the terminal closes.
Only asink add and asink update load this module: sync, check, watch and the hooks never use the network."""

from __future__ import annotations

import os
import shutil
import signal
import subprocess
import tempfile
import time
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from functools import partial

from .hooks import _project_code

try:
    import resource
except ImportError:  # on Windows, where links don't work yet
    resource = None

# The limits, for each package. A server chooses how much it sends, and how slowly.
MOST_SECONDS = 60
MOST_MEMORY = 300 * 1024  # KB, for git and all it started. macOS has no limit of its own that works, so asink looks every LOOK seconds.
LOOK = 0.2
PS_SECONDS = 5  # that ps itself can take, which is usually 20 ms
MOST_FILE = 20 * 1024 * 1024  # bytes in any file they write, their messages too. They inherit this one, so it holds even if asink is gone.

NEEDS_PS = "links need ps, to limit how much memory git uses. Install it first: the package is often called procps."
KEPT = ("GIT_SSH_VARIANT", "GIT_SSL_CAINFO", "GIT_SSL_CAPATH")  # of git's own variables. An inherited GIT_DIR points git at another repository.
VARIABLES = {
    "GIT_ALLOW_PROTOCOL": "https:ssh",  # no other kind of address, wherever it comes from
    "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "0",  # no question about a login. The settings below have the rest of it.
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
}


class GitFailed(ValueError):
    """git ended with an error. said is all that it printed about it, which can have a server's words, or a login."""

    def __init__(self, said: str) -> None:
        super().__init__("git ended with an error")
        self.said = said


class _Stopped(KeyboardInterrupt):
    """Ctrl+C, a closed terminal or SIGTERM, while git ran."""


# Finding git.


def _path() -> str:
    """PATH for git, and for the ssh and login helpers that it starts: its full paths only, without the folders of the project you're in, of the virtual
    environment that's active, and the one you're in. So none of these programs can come from a cloned project."""
    folders = [folder for folder in os.environ.get("PATH", "").split(os.pathsep) if os.path.isabs(folder) and os.path.isdir(folder)]
    return os.pathsep.join(folder for folder in folders if not os.path.samefile(folder, os.curdir) and not _project_code(os.path.join(folder, "git")))


# Running it.


@contextmanager
def _held() -> Iterator[list[int]]:
    """Hold back Ctrl+C, a closed terminal and SIGTERM until git is stopped and its folder is gone. Then each does what it does without asink. Gives the
    list of those that came. Ctrl+Z does nothing meanwhile, since it would pause asink and its limits, but not git."""
    came: list[int] = []
    before = {}
    for number in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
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
        path = _path()
        git, ps = shutil.which("git", path=path), shutil.which("ps", path=path)
        if not git:
            raise ValueError("links need git, and it isn't installed. See https://git-scm.com.")
        if not ps:
            raise ValueError(NEEDS_PS)
        self.git, self.ps, self.kind = git, ps, "sha1"
        kept = {name: value for name, value in os.environ.items() if name in KEPT or not name.startswith("GIT_")}
        self.env = kept | VARIABLES | {"PATH": path}
        self.env.pop("LANGUAGE", None)  # which git would tell the server, whatever LC_ALL says
        self._memory(0)  # before git starts, that ps works

    def start(self, commit: str = "") -> None:
        """Make the empty repository, for commits with ids as long as this one: git can't fetch from one kind of repository into the other."""
        self.env["GIT_DEFAULT_HASH"] = self.kind = "sha256" if len(commit) == 64 else "sha1"
        self.run("init", "--quiet", "--bare", "--template=")

    def run(self, *args: str, fine: tuple[int, ...] = (0,)) -> bytes:
        """What git prints. An error if it ends with one, or goes over a limit. Either way, nothing it started in its group is left running. It prints to
        files, not pipes, so a process that did leave can't keep asink waiting."""
        settings = [part for name, value in SETTINGS.items() for part in ("-c", f"{name}={value}")]
        command = [self.git, f"--git-dir={os.path.join(self.folder, self.kind)}", *settings, *args]
        with tempfile.TemporaryFile(dir=self.folder) as out, tempfile.TemporaryFile(dir=self.folder) as err:
            process = subprocess.Popen(  # in a session of its own, which has no terminal
                command, cwd=self.folder, env=self.env, stdin=subprocess.DEVNULL, stdout=out, stderr=err, start_new_session=True,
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
            raise GitFailed(err.read().decode("utf-8", "replace"))

    def _watch(self, process: subprocess.Popen) -> None:
        """Wait for git to end, and see that it stays in its limits."""
        look = 0.0
        while True:
            try:
                process.wait(0.05)
                return
            except subprocess.TimeoutExpired:
                now = time.monotonic()
            if self.came:
                raise _Stopped
            if now > self.until:
                raise ValueError(f"reading {self.address} took over {MOST_SECONDS} seconds, so asink stopped it")
            if now > look:
                if self._memory(process.pid) > MOST_MEMORY:
                    raise ValueError(f"reading {self.address} took git over {MOST_MEMORY // 1024} MB of memory, so asink stopped it")
                look = time.monotonic() + LOOK

    def _memory(self, group: int) -> int:
        """The memory that git and all it started use now, in KB. An error if ps doesn't say it for asink itself, since it then can't for git."""
        used: Counter[int] = Counter()
        try:
            done = subprocess.run(  # also apart from the terminal, so Ctrl+C doesn't end it
                [self.ps, "-A", "-o", "pgid=", "-o", "rss="], env=self.env, stdin=subprocess.DEVNULL, capture_output=True, timeout=PS_SECONDS, start_new_session=True, check=True)
            for line in done.stdout.splitlines():
                one, memory = map(int, line.split())
                used[one] += memory
        except (OSError, ValueError, subprocess.SubprocessError):
            used.clear()
        if not used[os.getpgrp()]:
            raise ValueError(NEEDS_PS)
        return used[group]

    def _biggest(self) -> int:
        """The size of the biggest file git left. The system stops whatever would write one over MOST_FILE right there, and git doesn't take it away."""
        return max((os.lstat(os.path.join(place, name)).st_size for place, _, names in os.walk(self.folder) for name in names), default=0)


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
