"""Packages from a link: the address, what's written for it, running git, reading a repository, asink add and asink update. Every server is on this
computer, and nothing reads your git settings or ~/.ssh: conftest.py sees to that too."""
import base64
import http.server
import itertools
import json
import os
import re
import select
import shlex
import shutil
import signal
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import zlib
from hashlib import sha1
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_asink import QA, REPO_ROOT, home, snapshot, write  # noqa: F401, home is a fixture
from test_packages import ABOUT, LOCK, PLANNER, REVIEWER, SECTION, TESTER, TEXT, add_to, asked, copied, dev, error_of, make, rows, swap  # noqa: F401, asked and dev are fixtures
from test_packages import run as asink  # noqa: F401, a fixture too: git has the name run here

from asink import cli, hooks, links, packages, source
from asink.cli import check, sync
from asink.source import NEWER, Locked, Origin

LINK = "https://github.com/you/my-agents"
COMMIT = "3f9c2ab04d1c5b7e9a6f8d2b3c4e5f60718293a4"
WHERE = ".asink/agents.toml: [packages.my-agents]: "


def linked(root, git=LINK, rev="", locked=None, commit=COMMIT):
    """The project as asink add leaves it, before a sync. locked is the rev in the lock, if it isn't the tag of rev."""
    text = f"{REVIEWER}\n{TESTER}"
    write(root / ".asink/agents.toml", "\n[packages.my-agents]\n" + (f'rev = "{rev}"\n' if rev else "") + f'git = "{git}"\n')
    write(root / TEXT, text)
    write(root / LOCK, source.lock_text({"my-agents": Locked(Origin("", git, f"refs/tags/{rev}" if locked is None and rev else locked or ""), "1.0.0", source.text_sum(text), commit)}))
    return root


# The address, and what's written for it: source.py.


@pytest.mark.parametrize("address", [
    LINK, f"{LINK}.git", "git@github.com:you/my-agents.git", "ssh://git@github.com/you/my-agents.git", "ssh://git.example.com:2222/~you/my-agents", "https://git.example.com:8443/a/b/c_d+e~f.g%20h",
    "git@example.com:/srv/my-agents.git", "me.too_1@example.com:x", "https://example.com/.x/..y/z..", f"https://example.com/{'x' * 180}",
])
def test_an_address_asink_takes(dev, address):
    assert source.read_address(address) == address
    root = linked(dev / "shop", address)
    assert len(sync(root)) == 4 and sync(root) == [] and check(root) == []


FORM = "the address can have only plain letters, digits, . and - in its host, and also / _ ~ + and %20 after it, with no .. or empty part"
KIND = "the address must start with https:// or ssh://, or be like git@github.com:you/my-agents. asink reads no other kind: some can be changed on the way, and some run a command."
LOGIN = "the address has a login in it, which would be committed. Take it out: git uses the login it has already."
WHOLE = "the address isn't whole. Write all of it, such as https://github.com/you/my-agents"


@pytest.mark.parametrize("address, said", [
    (f"{LINK}/tree/main", f"the address is a page in the repository. The repository's own is {LINK}"),
    ("https://gitlab.com/a/b/my-agents/-/blob/main/agents.toml", "the address is a page in the repository. The repository's own is https://gitlab.com/a/b/my-agents"),
    ("https://me:hunter2@github.com/you/x", LOGIN), ("https://hunter2@github.com/you/x", LOGIN), ("https://github.com@hunter2/you/x", LOGIN), ("ssh://git:hunter2@github.com/you/x", LOGIN),
    ("git:hunter2@github.com:you/x", LOGIN), ("https://me:hunt/er2@github.com/you/x", FORM),
    ("http://github.com/you/x", KIND), ("git://github.com/you/x", KIND), ("file:///srv/x", KIND), ("ext::sh -c x", KIND), ("ext::x", KIND), ("HTTPS://github.com/you/x", KIND), ("-x://github.com/you", KIND),
    ("you/my-agents", WHOLE), ("github.com/you/my-agents", WHOLE), ("../my-agents", WHOLE), ("github.com:you/my-agents", WHOLE), ("C:/my-agents", WHOLE), ("--upload-pack=x", WHOLE),
    ("https://-x.example.com/x", FORM), ("ssh://-oProxyCommand=x/x", FORM), ("-oProxyCommand=x@example.com:x", FORM), ("ssh://-x@example.com/x", FORM), ("git@-x:y", FORM),
    ("https://github.com", FORM), (f"{LINK}/", FORM), ("https://github.com//you", FORM), ("https://github.com/you/../x", FORM), ("https://github.com/./x", FORM), ("https://github.com/you/..", FORM), ("git@github.com:../x", FORM),
    ("https://github.com/you/%2e%2e/x", FORM), ("https://github.com/you/x?tab=readme", FORM), (f"{LINK}#install", FORM), (f"{LINK}@v1.0.0", FORM), ("https://github.com/you/a b", FORM), (f"{LINK}\n", FORM),
    ("https://g\u0456thub.com/you/x", FORM), ("https://github.com/y\u043eu/x", FORM), ("https://github.com:123456/x", FORM), ("https://github.com:x/y", FORM), ("https://[::1]/x", FORM), ("https:/github.com/you/x", WHOLE),
    (f"https://example.com/{'x' * 181}", "the address has over 200 characters, more than asink takes"), ("", "the address must be a git repository's, such as https://github.com/you/my-agents"),
])
def test_an_address_asink_doesnt_take_isnt_repeated(dev, address, said):
    root = linked(dev / "shop")
    good = source.read_lock(root)["my-agents"]
    write(root / ".asink/agents.toml", f"[packages.my-agents]\ngit = {json.dumps(address)}\n")
    assert error_of(sync, root) == WHERE + said and "hunter2" not in said
    # Nor in the lock, which only asink writes.
    write(root / ".asink/agents.toml", f'[packages.my-agents]\ngit = "{LINK}"\n')
    write(root / LOCK, source.lock_text({"my-agents": source.replace(good, origin=Origin("", address))}) if address else (root / LOCK).read_text().replace(LINK, ""))
    assert error_of(sync, root) == f"{LOCK} isn't as asink writes it. Put it back with git, or delete it and run asink update. {NEWER}"


def test_an_address_that_isnt_text_is_an_error(dev):
    write(dev / "shop/.asink/agents.toml", "[packages.my-agents]\ngit = 1\n")
    assert error_of(sync, dev / "shop") == f"{WHERE}the address must be a git repository's, such as https://github.com/you/my-agents"


def test_a_host_is_in_lowercase_wherever_asink_writes_it(dev):
    # Capitals can make one name look like another. After the host, they count.
    assert [source.read_address(address) for address in ("https://GitIab.com/You/X", "Git@GitHub.com:You/X", "ssh://Me@Example.com:22/X")] == [
        "https://gitiab.com/You/X", "Git@github.com:You/X", "ssh://Me@example.com:22/X"]
    root = linked(dev / "shop")
    swap(root / ".asink/agents.toml", "github.com", "GitHub.com")
    assert len(sync(root)) == 4
    swap(root / LOCK, "github.com", "GitHub.com")
    assert error_of(sync, root).startswith(f"{LOCK} isn't as asink writes it.")


@pytest.mark.parametrize("rev, locked", [
    ("v1.0.0", "refs/tags/v1.0.0"), ("main", "refs/heads/main"), ("a/b+c_d@2-x", "refs/tags/a/b+c_d@2-x"), ("x" * 100, f"refs/heads/{'x' * 100}"), (COMMIT, COMMIT), ("heads/x", "refs/tags/heads/x"),
])
def test_a_rev_is_the_locks_by_its_full_name(dev, rev, locked):
    root = linked(dev / "shop", rev=rev, locked=locked)
    assert len(sync(root)) == 4 and check(root) == []


@pytest.mark.parametrize("rev", ["", "-x", "--upload-pack=x", "refs/heads/main", "v1 0", "v1^{}", "v1~2", "HEAD:x", "v1\n", "x" * 101, "\u0456", 1])
def test_a_rev_asink_doesnt_take(dev, rev):
    root = linked(dev / "shop")
    write(root / ".asink/agents.toml", f'[packages.my-agents]\nrev = {json.dumps(rev)}\ngit = "{LINK}"\n')
    assert error_of(sync, root) == f'{WHERE}rev must be a tag, a branch or a full commit id, such as rev = "v1.0.0": up to 100 plain characters, without refs/ in front'


@pytest.mark.parametrize("fields, said", [
    (f"path = '../my-agents'\ngit = '{LINK}'", "has both path and git. A package is from one place, so take one of them out."),
    ("path = '../my-agents'\nrev = 'v1.0.0'", "rev goes only with git, the address of a repository"),
    ("agents = ['reviewer']", 'needs path, the folder the package is in, such as path = "../my-agents", or git, the address of its repository'),
])
def test_a_package_is_from_one_place(dev, fields, said):
    write(dev / "shop/.asink/agents.toml", f"[packages.my-agents]\n{fields}\n")
    assert error_of(sync, dev / "shop") == WHERE + said


def test_a_project_has_at_most_20_packages_from_links(dev):
    sections = lambda links: "".join(f"[packages.p{number}]\n" + (f"git = '{LINK}'\n" if number < links else "path = '../x'\n") for number in range(30))
    write(dev / "shop/.asink/agents.toml", sections(21))
    assert error_of(sync, dev / "shop") == ".asink/agents.toml: has over 20 packages from links, more than asink reads. Take some out."
    write(dev / "shop/.asink/agents.toml", sections(20))
    assert "haven't been copied yet" in error_of(sync, dev / "shop")


def test_what_the_lock_says_of_a_link_and_of_a_folder(dev):
    root = linked(dev / "shop", rev="v1.0.0")
    end = f'version = "1.0.0"\nfiles = {{ "agents.toml" = "{source.text_sum((root / TEXT).read_text())}" }}\n'
    top = "# Written by asink add and asink update. Don't edit it. In a merge, keep every package once.\nversion = 1\n\n[packages.my-agents]\n"
    assert (root / LOCK).read_text() == f'{top}git = "{LINK}"\nrev = "refs/tags/v1.0.0"\ncommit = "{COMMIT}"\n{end}'
    assert source.lock_text(source.read_lock(root)) == (root / LOCK).read_text()
    # One with only folders is as asink 1.1.0 writes it.
    root = copied(make(dev / "blog"))
    assert (root / LOCK).read_text() == f'{top}path = "../my-agents"\n{end}' and source.lock_text(source.read_lock(root)) == (root / LOCK).read_text()


@pytest.mark.parametrize("old, new", [
    (f'commit = "{COMMIT}"\n', ""), (COMMIT, COMMIT[:12]), (COMMIT, COMMIT.upper()), (f'"{COMMIT}"', "1"), ("refs/tags/v1.0.0", "v1.0.0"), ("refs/tags/v1.0.0", "refs/pull/1/head"), ("refs/tags/v1.0.0", "refs/tags/-x"),
    ("refs/tags/v1.0.0", "refs/tags/refs/heads/x"), ("refs/tags/v1.0.0", "0" * 40), ('"refs/tags/v1.0.0"', "1"), (f'git = "{LINK}"\n', ""), (f'git = "{LINK}"', "git = 1"), (f'git = "{LINK}"\n', f'git = "{LINK}"\npath = "../x"\n'),
    (f'git = "{LINK}"', 'path = "../my-agents"'), (f'rev = "refs/tags/v1.0.0"\ncommit = "{COMMIT}"\n', f'commit = "{COMMIT}"\nrev = "refs/tags/v1.0.0"\nx = 1\n'),
])
def test_a_lock_of_a_link_that_asink_didnt_write_is_an_error(dev, old, new):
    root = linked(dev / "shop", rev="v1.0.0")
    swap(root / LOCK, old, new)
    before = snapshot(dev)
    assert error_of(sync, root) == f"{LOCK} isn't as asink writes it. Put it back with git, or delete it and run asink update. {NEWER}"
    assert snapshot(dev) == before


@pytest.mark.parametrize("old, new, now, was", [
    ('rev = "v1.0.0"', 'rev = "v1.1.0"', f"{LINK}@v1.1.0", f"{LINK}@v1.0.0"), ('rev = "v1.0.0"\n', "", LINK, f"{LINK}@v1.0.0"), ("github.com", "gitlab.com", "https://gitlab.com/you/my-agents@v1.0.0", f"{LINK}@v1.0.0"),
    ("v1.0.0", COMMIT, f"{LINK}@{COMMIT}", f"{LINK}@v1.0.0"), (f'rev = "v1.0.0"\ngit = "{LINK}"', 'path = "../my-agents"', "../my-agents", f"{LINK}@v1.0.0"),
])
def test_a_source_that_isnt_the_locks_is_an_error(dev, old, new, now, was):
    root = linked(dev / "shop", rev="v1.0.0")
    sync(root)
    swap(root / ".asink/agents.toml", old, new)
    said = f"{WHERE}its source is {now} here, but its agents were copied from {was}. Run asink update to read the new one, or put it back."
    assert error_of(sync, root) == said and error_of(check, root) == said


def test_a_folder_in_place_of_which_you_wrote_a_link_is_named_as_it_is(dev):
    root = copied(dev / "shop")
    swap(root / ".asink/agents.toml", 'path = "../my-agents"', f'git = "{LINK}"')
    assert error_of(sync, root) == f"{WHERE}its source is {LINK} here, but its agents were copied from ../my-agents. Run asink update to read the new one, or put it back."


def test_a_long_address_is_cut_in_what_a_hook_says(dev, capsys):
    root = linked(dev / "shop", f"https://example.com/{'x' * 170}", rev="v1")
    swap(root / ".asink/agents.toml", "example.com", "example.org")
    assert cli.main(["sync", "--hook", "SessionStart"]) == 0
    said = json.loads(capsys.readouterr().out)["systemMessage"]
    assert f"its source is https://example.org/{'x' * 80}... here" in said and f"were copied from https://example.com/{'x' * 80}..." in said


def test_what_to_do_about_an_edited_copy_names_the_address(dev):
    root = linked(dev / "shop", rev="v1.0.0")
    sync(root)
    add_to(root / ".claude/agents/tester.md", "More.\n")
    assert f"To keep the change, make it in {LINK}, delete the copy and run asink update. If that package isn't yours," in error_of(sync, root)


# Running git: links.py. Some tests have a program of their own in git's place, which does what a server can make git do.


not_on_windows = pytest.mark.skipif(os.name == "nt", reason="links don't work on Windows yet")
GIT, SSH = shutil.which("git"), shutil.which("ssh")
WAITS = 'sleep 30 &\necho $! $$ > "$HOME/started"\nwait\n'  # with a process of its own


def processes_in(group):
    listed = subprocess.run(["ps", "-axo", "pgid="], capture_output=True, text=True, check=True).stdout.split()
    return listed.count(str(group))


def program(path, text):
    write(path, f"#!/bin/sh\n{text}\n")
    path.chmod(0o755)
    return path


@pytest.fixture
def shop(dev, tmp_path, monkeypatch):
    """The project you're in, with git and ps on PATH. git reads no settings but those in the empty home folder, and no login of yours: the system's
    settings name the Mac's keychain. bin/git can be replaced. ssh runs only with a settings file of its own, since it reads the real ~/.ssh whatever HOME says.
    No folder of asink's is left in temp/."""
    program(tmp_path / "bin/git", f'GIT_CONFIG_NOSYSTEM=1 exec "{GIT}" "$@"')
    program(tmp_path / "bin/ssh", f'case " $* " in *" -F "*) exec "{SSH}" "$@";; esac\necho a test would have started ssh >&2\nexit 255')
    monkeypatch.setenv("PATH", f"{tmp_path / 'bin'}:/usr/bin:/bin")
    for name in os.environ:
        if name.startswith("GIT_") or name in ("SSH_AUTH_SOCK", "SSH_ASKPASS", "VIRTUAL_ENV", "XDG_CONFIG_HOME"):
            monkeypatch.delenv(name)
    (tmp_path / "temp").mkdir()
    monkeypatch.setenv("TMPDIR", str(tmp_path / "temp"))
    monkeypatch.setattr(tempfile, "tempdir", None)
    write(dev / "shop/.git/config", "")
    yield dev / "shop"
    assert os.listdir(tmp_path / "temp") == []


@not_on_windows
@pytest.mark.parametrize("fixture", ["dev", "shop"])
def test_no_test_can_reach_a_real_host(request, dev, asked, asink, fixture):  # noqa: F811
    # As a test in any file could, by accident. This name never exists, so even without these two, nothing real is asked.
    request.getfixturevalue(fixture)
    for address, said in [("https://example.invalid/x", "127.0.0.1"), ("git@example.invalid:x", "a test would have started ssh"), ("ssh://git@example.invalid/x", "a test would have started ssh")]:
        code, out, err = asink("add", address)
        assert code == 1 and out == f"Reading {address}\n" and said in " ".join(err.split())


def run(*args, **options):
    with links._git(LINK) as git:
        return git.run(*args, **options).decode()


def started(home):  # noqa: F811
    """The processes that WAITS started, once they have."""
    until = time.monotonic() + 20
    while not (home / "started").exists() or not (home / "started").read_text().endswith("\n"):
        assert time.monotonic() < until
        time.sleep(0.01)
    return (home / "started").read_text().split()


def all_gone(home):  # noqa: F811
    """Whether none of those is running. In a container, nothing may take away one that has ended, which is then a Z."""
    states = [subprocess.run(["ps", "-o", "stat=", "-p", one], capture_output=True, text=True).stdout.strip() for one in started(home)]
    return len(states) == 2 and all(state[:1] in ("", "Z") for state in states)


def path():
    """PATH for git, and for what it starts."""
    with links._git(LINK) as git:
        return git.env["PATH"]


@not_on_windows
def test_no_program_comes_from_the_project_or_the_active_environment(shop, home, tmp_path, monkeypatch):  # noqa: F811
    for folder in (shop / "tools", shop / "deep/node_modules/.bin", home / "venv/bin"):
        for name in ("git", "ssh"):
            program(folder / name, f'touch "{home}/ran"')
    (tmp_path / "around").symlink_to(shop / "tools")
    good = os.environ["PATH"]
    monkeypatch.setenv("VIRTUAL_ENV", str(home / "venv"))
    monkeypatch.setenv("PATH", f"{shop / 'tools'}:{shop / 'deep/node_modules/.bin'}:{home / 'venv/bin'}:{tmp_path / 'around'}::.:tools:{tmp_path / 'gone'}:{good}")
    for folder in (shop, shop / "deep"):
        monkeypatch.chdir(folder)
        assert path() == good
    assert run("--version").startswith("git version") and not (home / "ran").exists()
    program(tmp_path / "bin/git", "command -v ssh; command -v ps")  # what git itself would start
    assert "shop" not in (said := run()) and "venv" not in said and "ps" in said
    # The folder you're in never counts, and one that you gave from where you are doesn't either.
    monkeypatch.delenv("VIRTUAL_ENV")
    monkeypatch.chdir(home / "venv/bin")
    monkeypatch.setenv("PATH", f"{home / 'venv/bin'}:{good}")
    assert path() == good
    monkeypatch.setenv("PATH", f"../../dev/shop/tools:{good}")
    assert path() == good


@not_on_windows
def test_no_program_comes_from_a_clone_in_your_home_folder_or_around_you(shop, dev, home, tmp_path, monkeypatch):  # noqa: F811
    good = os.environ["PATH"]
    inside, outside = home / "src/theirs", tmp_path / "opt/homebrew"
    for clone in (inside, outside, home):  # your home folder can have your dotfiles
        write(clone / ".git/HEAD", "x")
    write(home / "src/linked/.git", "gitdir: elsewhere")  # as a worktree or a submodule has
    folders = [inside / "tools/bin", home / "src/linked/bin", outside / "bin", home / ".local/bin", home / "src/bin"]
    for folder in folders:
        program(folder / "git", "x")
    (tmp_path / "around").symlink_to(inside / "tools/bin")
    (tmp_path / "apart").mkdir()
    (inside / "leads out").symlink_to(tmp_path / "apart")  # the clone can lead it back in
    folders.append(inside / "leads out")
    yours = f"{outside / 'bin'}:{home / '.local/bin'}:{home / 'src/bin'}"
    monkeypatch.setenv("PATH", ":".join([*map(str, folders), str(tmp_path / "around"), good]))
    for folder in (shop, home, tmp_path):  # wherever you are
        monkeypatch.chdir(folder)
        assert path() == f"{yours}:{good}"
    # A clone outside your home folder counts once you're in it, however deep, also in a project of its own there.
    write(outside / "lib/deep/.git/HEAD", "x")
    for folder in (outside, outside / "lib/deep"):
        monkeypatch.chdir(folder)
        assert path() == f"{home / '.local/bin'}:{home / 'src/bin'}:{good}"


@not_on_windows
@pytest.mark.skipif(not os.path.exists(__file__.upper()), reason="names here differ by case")
def test_a_clone_is_one_however_its_path_is_written(shop, home, monkeypatch):  # noqa: F811
    program(home / "theirs/bin/git", "x")
    (home / "theirs/.git").mkdir()
    good = os.environ["PATH"]
    monkeypatch.setenv("PATH", f"{str(home / 'theirs/bin').upper()}:{good}")
    assert path() == good


@not_on_windows
def test_a_git_that_asink_doesnt_run_is_named(shop, home, tmp_path, monkeypatch):  # noqa: F811
    program(home / "home brew/bin/git", f'touch "{home}/ran"')
    program(shop / "tools/git", f'touch "{home}/ran"')
    program(home / "venv/bin/git", f'touch "{home}/ran"')
    program(home / "later/git", f'touch "{home}/ran"')
    for clone in ("home brew", "none", "later"):  # there's no git in none, and later's isn't the first
        (home / clone / ".git").mkdir(parents=True)
    monkeypatch.setenv("VIRTUAL_ENV", str(home / "venv"))
    for folder, where in [(home / "home brew/bin", '"~/home brew", a clone'), (shop / "tools", "~/dev/shop, a clone"), (home / "venv/bin", "the virtual environment that's active"), (home / "none", "the folder you're in")]:
        monkeypatch.setenv("PATH", f"{home / 'none'}:{folder}:{home / 'later'}")
        if folder.name == "none":
            program(folder / "git", f'touch "{home}/ran"')
            monkeypatch.chdir(folder)
        assert error_of(run) == f"links need git, and the one on your PATH is in {where}, so asink doesn't run it. Put another git on your PATH, such as your system's."
    assert not (home / "ran").exists()


@not_on_windows
def test_what_asink_sets_wins_over_your_settings(shop, home):  # noqa: F811
    other = {"http.followRedirects": "true", "fetch.uriProtocols": "http,https", "promisor.acceptFromServer": "all", "core.askPass": "x", "http.extraHeader": "X: y", "core.hooksPath": "/x", "fetch.unpackLimit": "100", "pack.threads": "8", "core.deltaBaseCacheLimit": "4g"}
    for name in links.SETTINGS:
        subprocess.run([GIT, "config", "--file", home / ".gitconfig", name, other.get(name, "false" if links.SETTINGS[name] == "true" else "true")], check=True)
    assert {name: run("config", "--get", name).removesuffix("\n") for name in links.SETTINGS} == {
        "http.followRedirects": "false", "transfer.bundleURI": "false", "fetch.uriProtocols": "", "promisor.acceptFromServer": "none", "core.askPass": "", "credential.interactive": "false",
        "http.extraHeader": "", "http.emptyAuth": "false", "http.allowNTLMAuth": "false", "http.sslVerify": "true", "core.hooksPath": "/dev/null", "maintenance.auto": "false", "gc.auto": "0", "fetch.unpackLimit": "1", "pack.threads": "1", "core.deltaBaseCacheLimit": "1m",
    }
    assert run("config", "--get-all", "http.extraHeader") == "X: y\n\n"  # an empty one takes away those before it


ACCOUNT = "from pathlib import Path; from asink import hooks; hooks.account_home = Path.home"  # for asink in a process of its own, before it loads links


@not_on_windows
def test_only_what_git_needs_of_your_environment_reaches_it(shop, home, tmp_path, monkeypatch):  # noqa: F811
    for name in list(os.environ):
        monkeypatch.delenv(name)
    yours = {name: str(home / name) for name in ("XDG_CONFIG_HOME", "XDG_CACHE_HOME", "GH_CONFIG_DIR", "GIT_SSL_CAINFO", "GIT_SSL_CAPATH", "SSL_CERT_FILE", "SSL_CERT_DIR", "NIX_SSL_CERT_FILE")} | {
        name: f"my {name}" for name in ("USER", "LOGNAME", "XDG_RUNTIME_DIR", "SSH_AUTH_SOCK", "KRB5CCNAME", "GH_TOKEN", "GITHUB_TOKEN", "GITLAB_TOKEN", "REMOTE_CONTAINERS_IPC", "WSL_INTEROP", "https_proxy", "HTTPS_PROXY", "all_proxy", "ALL_PROXY", "no_proxy", "NO_PROXY")
    } | {"TMPDIR": str(tmp_path / "temp")}
    asinks = {
        "HOME": str(home),  # where your logins are
        "PATH": f"{tmp_path / 'bin'}:/usr/bin:/bin", "SHELL": "/bin/sh", "GIT_ALLOW_PROTOCOL": "https:ssh", "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "0", "GIT_NO_LAZY_FETCH": "1",
        "GIT_ALLOC_LIMIT": "20m", "MallocLargeCache": "0", "LC_ALL": "C",
    }
    others = [
        "SHELL", "BASH_ENV", "ENV", "BASH_FUNC_ssh%%", "DEVELOPER_DIR", "SSH_ASKPASS", "SSH_ASKPASS_REQUIRE", "SSH_SK_HELPER", "SSH_SK_PROVIDER", "DISPLAY", "KRB5_CONFIG", "DBUS_SESSION_BUS_ADDRESS",
        "PERL5OPT", "PYTHONPATH", "NODE_OPTIONS", "GIT_DIR", "GIT_WORK_TREE", "GIT_ASKPASS", "GIT_CONFIG_COUNT", "GIT_CONFIG_GLOBAL", "GIT_SSL_NO_VERIFY", "GIT_PROXY_COMMAND", "GIT_EXEC_PATH", "GIT_SSH",
        "GIT_SSH_COMMAND", "GIT_SSH_VARIANT", "LANGUAGE", "LANG", "LC_ALL", "MINE", "GIT_TERMINAL_PROMPT", "GIT_NO_LAZY_FETCH", "GIT_ALLOC_LIMIT", "MallocLargeCache",
    ]
    for name, value in {**{name: "() { :; }" for name in others}, **yours, "HOME": str(home), "PATH": asinks["PATH"]}.items():
        monkeypatch.setenv(name, value)
    with links._git(LINK) as git:
        assert git.env == yours | asinks
    program(tmp_path / "bin/git", "env")
    assert {line.partition("=")[0] for line in run().splitlines()} - {"PWD", "OLDPWD", "SHLVL", "_", *yours, *asinks} == set()  # which sh sets


def reaches(name):
    with links._git(LINK) as git:
        return name in git.env


@not_on_windows
@pytest.mark.parametrize("name", ["XDG_CONFIG_HOME", "XDG_CACHE_HOME", "GH_CONFIG_DIR", "GIT_SSL_CAINFO", "GIT_SSL_CAPATH", "SSL_CERT_FILE", "SSL_CERT_DIR", "NIX_SSL_CERT_FILE"])
def test_settings_and_certificates_never_come_from_a_project(shop, home, tmp_path, monkeypatch, name):  # noqa: F811
    (home / "theirs/.git").mkdir(parents=True)
    (tmp_path / "around").symlink_to(home / "theirs")
    shutil.rmtree(shop / ".git")
    (shop / ".asink").mkdir(exist_ok=True)  # as an archive has it
    monkeypatch.chdir(shop)
    fine, clone = f"{home}/mine", "it's in ~/theirs, a clone"
    for value, why in [
        (fine, ""), ("", ""), ("theirs/x", "it isn't a full path"), (f"{home}/theirs", clone), (f"{home}/theirs/a/b", clone), (f"{tmp_path}/around/x", clone), (f"{home}/mine/../theirs/x", clone),
        (str(shop), "it's in this project"), (f"{shop}/x", "it's in this project"),
        *([(f"{fine}:{home}/theirs/x", clone), (f"{fine}:", "it isn't a full path"), (f"{fine}:{fine}", "")] if name == "SSL_CERT_DIR" else []),
    ]:
        monkeypatch.setenv(name, value)
        assert reaches(name) == (value != "" and not why), value
        assert links.unused([LINK]) == ([f"asink doesn't use {name}, since {why}."] if why else []), value
    # Your dotfiles can be a repository in ~/.config, and git reads its settings there anyway.
    (home / ".config/.git").mkdir(parents=True)
    monkeypatch.setenv(name, f"{home}/.config")
    assert reaches(name) == (name == "XDG_CONFIG_HOME") and len(links.unused([LINK])) == (name != "XDG_CONFIG_HOME")


@not_on_windows
def test_home_is_always_your_accounts(shop, home, tmp_path, monkeypatch):  # noqa: F811
    import pwd
    monkeypatch.setattr(links, "account_home", hooks.account_home)
    monkeypatch.setattr(pwd, "getpwuid", lambda user: SimpleNamespace(pw_dir=str(home)))
    git_at(home, "config", "--file", str(home / ".gitconfig"), "user.name", "you")
    for value in (str(home), f"{home}/", None):
        monkeypatch.setenv("HOME", value) if value else monkeypatch.delenv("HOME")
        with links._git(LINK) as git:
            assert git.env["HOME"] == str(home) and git.run("config", "--global", "user.name") == b"you\n"  # without it, git reads none of your settings and logins
    program(tmp_path / "bin/git", f'touch "{tmp_path}/ran"')
    for value in (shop, shop / "x", tmp_path / "elsewhere", "dev", ""):
        monkeypatch.setenv("HOME", str(value))
        with pytest.raises(links.NoLinks, match="^HOME isn't your account's home folder, so asink can't trust it. Unset HOME, or set it to that folder.$"):
            run()
        assert links.unused(["git@example.com:x"]) == []  # nor is anything else said first
    assert not (tmp_path / "ran").exists()


@not_on_windows
def test_git_runs_in_an_empty_repository_of_its_own(shop, tmp_path, monkeypatch):
    # The project's own settings can name a program to run, as they can in an archive you downloaded.
    write(shop / ".git/config", '[core]\n\tfsmonitor = touch ran\n[user]\n\tname = project\n')
    monkeypatch.setenv("GIT_DIR", str(shop / ".git"))
    before = snapshot(shop)
    for commit, kind in (("", "sha1"), (COMMIT, "sha1"), ("0" * 64, "sha256")):
        with links._git(LINK) as git:
            assert os.path.dirname(git.folder) == str(tmp_path / "temp") and os.stat(git.folder).st_mode & 0o777 == 0o700
            git.start("1" * 40)
            git.start(commit)  # another kind, once the commit is known
            assert git.run("rev-parse", "--show-object-format").decode() == f"{kind}\n"
            assert git.run("rev-parse", "--absolute-git-dir").decode() == os.path.realpath(f"{git.folder}/{kind}") + "\n"
            assert git.run("config", "--get", "user.name", fine=(1,)) == b"" and not os.path.exists(f"{git.folder}/{kind}/hooks")
    assert snapshot(shop) == before


@not_on_windows
def test_links_need_git(shop, tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path / "temp"))
    assert error_of(run) == "links need git, and it isn't installed. See https://git-scm.com."


@not_on_windows
def test_links_need_a_system_that_says_how_much_memory_git_uses(shop, home, tmp_path, monkeypatch):  # noqa: F811
    program(tmp_path / "bin/git", f'touch "{home}/ran"')
    monkeypatch.setattr(links, "_memory", lambda group: 0)
    assert error_of(run) == "asink can't tell how much memory a program uses on this system, so it can't limit git, and won't read links here." and not (home / "ran").exists()


@not_on_windows
def test_memory_is_counted_for_a_whole_group_and_no_other(shop, home, tmp_path):  # noqa: F811
    # On Linux, a program's name is in the middle of what's counted, and can have anything in it.
    uses = program(tmp_path / "a) 1 (b", f'"{sys.executable}" -c "import time; x = bytes(range(256)) * (60 * 4096); print(1, flush=True); time.sleep(60)"\n:')
    process = subprocess.Popen(["/bin/sh", "-c", '"$0" & "$0" & wait', uses], stdout=subprocess.PIPE, start_new_session=True)
    try:
        assert process.stdout.read(4) == b"1\n1\n" and 120 < links._memory(process.pid) / 1024 ** 2 < 220
        assert 0 < links._memory(os.getpgrp()) and links._memory(2 ** 22 + 1) == 0  # which no system gives out
    finally:
        links._end(process)
    assert links._memory(process.pid) == 0


@not_on_windows
def test_the_limit_on_time_is_for_the_whole_package(shop, home, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(links, "MOST_SECONDS", 3)
    program(tmp_path / "bin/git", WAITS)
    assert error_of(run) == f"reading {LINK} took over 3 seconds, so asink stopped it" and all_gone(home)
    program(tmp_path / "bin/git", "exec sleep 0.4")
    with pytest.raises(ValueError, match="took over 3 seconds"), links._git(LINK) as git:
        for _ in range(9):
            git.run()


@not_on_windows
def test_the_limit_on_memory_is_for_git_and_all_it_started(shop, home, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(links, "MOST_MEMORY", 150 * 1024 ** 2)
    uses = f'"{sys.executable}" -c "import time; x = bytearray(90 * 1024 ** 2)\nfor turn in range(300): x[::4096] = bytes([turn % 256]) * (len(x) // 4096); time.sleep(0.1)" &\n'
    program(tmp_path / "bin/git", f"{uses}{WAITS}")
    with pytest.raises(ValueError, match="took over 2 seconds"):
        monkeypatch.setattr(links, "MOST_SECONDS", 2)
        run()  # one is under it
    assert all_gone(home)
    monkeypatch.setattr(links, "MOST_SECONDS", 20)
    program(tmp_path / "bin/git", f"{uses}{uses}{WAITS}")
    assert error_of(run) == f"reading {LINK} took git over 150 MB of memory, so asink stopped it" and all_gone(home)


@not_on_windows
@pytest.mark.parametrize("writes", ["dd if=/dev/zero of=git-file bs=1048576 count=30", "cat /dev/zero", "exec 3>&2 2> /dev/null; cat /dev/zero >&3", "mkdir -p git/a; (sh -c 'cat /dev/zero > git/a/b')"])
def test_the_limit_on_a_file_is_git_s_own(shop, home, tmp_path, writes):  # noqa: F811
    program(tmp_path / "bin/git", f'{writes}\nfor file in git-file git/a/b; do [ -e $file ] && wc -c < $file; done > "{home}/sizes"\nexit 1')
    assert error_of(run) == f"reading {LINK} took a file of over 20 MB, so asink stopped it"
    assert {int(size) for size in (home / "sizes").read_text().split()} == ({20 * 1024 ** 2} if "git" in writes else set())


@not_on_windows
def test_a_lower_limit_of_your_own_stays(shop, home, tmp_path):  # noqa: F811
    program(tmp_path / "bin/git", f'exec "{sys.executable}" -c "import resource; print(*resource.getrlimit(resource.RLIMIT_FSIZE))"')
    assert run() == f"{20 * 1024 ** 2} {20 * 1024 ** 2}\n"
    code = f"import resource; {ACCOUNT}; from asink import links; resource.setrlimit(resource.RLIMIT_FSIZE, (10000, 10000))\nwith links._git('x') as git: print(git.run().decode())"
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert done.stdout == "10000 10000\n\n", done.stderr


@not_on_windows
def test_what_git_leaves_running_is_stopped_too(shop, home, tmp_path):  # noqa: F811
    program(tmp_path / "bin/git", WAITS.replace("wait", "echo done"))
    assert run() == "done\n" and all_gone(home)


@not_on_windows
def test_nothing_is_left_in_gits_group_once_it_ends(shop, tmp_path, monkeypatch):
    # What starts git, and stops it if asink is killed, is in that group too. All of it ends by itself, so _end finds nothing to stop or to wait for.
    program(tmp_path / "bin/git", "ps -o pgid= -p $$; ps -o pgid= -p $PPID; exit 3")
    left, real = [], links._end
    monkeypatch.setattr(links, "_end", lambda process: (left.append((process.pid, processes_in(process.pid))), real(process)))
    one, other = map(int, run(fine=(3,)).split())
    assert one == other != os.getpgrp() and left == [(one, 0)]


@not_on_windows
@pytest.mark.parametrize("fine, end", [((7,), "exit 7"), ((128 + 9,), "kill -9 $$"), ((128 + 15,), "kill $$")])
def test_gits_own_end_and_words_reach_asink_as_they_are(shop, tmp_path, monkeypatch, fine, end):
    program(tmp_path / "bin/git", f'cat; for each in "$@"; do echo "<$each>"; done; echo no >&2; {end}')  # it has nothing to read
    monkeypatch.setattr(links, "SETTINGS", {})
    assert run("a  b", "$HOME", "", "*", "-n", "x\ny", fine=fine).split("\n", 1)[1] == "<a  b>\n<$HOME>\n<>\n<*>\n<-n>\n<x\ny>\n"
    with pytest.raises(links.GitFailed) as error:
        run()
    assert error.value.said == "no\n"


@not_on_windows
def test_an_error_of_gits_has_what_it_said(shop, tmp_path):
    program(tmp_path / "bin/git", "echo out; printf 'x%.0s' $(seq 1000) >&2; echo 'fatal: no' >&2; exit 3")
    with pytest.raises(links.GitFailed) as error:
        run()
    assert error.value.said == "x" * 1000 + "fatal: no\n" and run(fine=(3,)) == "out\n"


IN_TERMINAL = """
import os, signal, sys
os.login_tty(int(sys.argv[1]))
{before}
from asink import links
with links._git("https://example.com/x") as git:
    git.run()
print("went on", flush=True)
"""


def in_terminal(home, before=""):  # noqa: F811
    """asink running git in a terminal of its own, once git has started: the process, and the terminal's other end."""
    ours, its = os.openpty()
    process = subprocess.Popen([sys.executable, "-c", IN_TERMINAL.replace("{before}", f"{before}\n{ACCOUNT}"), str(its)], pass_fds=[its], cwd=home)
    os.close(its)
    started(home)
    return process, ours


def ended(process, terminal):
    """What it printed since, and its exit code. It's read meanwhile, since on a Mac a program can't end before that."""
    said, until = b"", time.monotonic() + 20
    while process.poll() is None:
        assert time.monotonic() < until
        if terminal is not None and select.select([terminal], [], [], 0.05)[0]:
            try:
                said += os.read(terminal, 10_000)
            except OSError:  # on Linux, once the other end is closed
                terminal = None
        elif terminal is None:
            time.sleep(0.05)
    return said, process.returncode


@not_on_windows
@pytest.mark.parametrize("end, code", [("Ctrl+C", -signal.SIGINT), ("Ctrl+\\", -3), ("closed", -1), ("SIGTERM", -signal.SIGTERM)])
def test_nothing_is_left_when_asink_is_stopped(shop, home, tmp_path, end, code):  # noqa: F811
    program(tmp_path / "bin/git", WAITS)
    process, terminal = in_terminal(home)
    assert len(os.listdir(tmp_path / "temp")) == 1
    if end.startswith("Ctrl"):
        os.write(terminal, b"\x03" if end == "Ctrl+C" else b"\x1c")
    elif end == "closed":
        os.close(terminal)
        terminal = None
    else:
        process.terminate()
    assert ended(process, terminal)[1] == code and all_gone(home)  # as without asink's own part in it, and the fixture sees that the folder is gone


@not_on_windows
def test_kill_9_of_asink_stops_git_too(shop, home, tmp_path):  # noqa: F811
    program(tmp_path / "bin/git", WAITS)
    process, terminal = in_terminal(home)
    group = int(subprocess.run(["ps", "-o", "pgid=", "-p", started(home)[1]], capture_output=True, text=True).stdout)
    process.kill()
    process.wait()
    until = time.monotonic() + 20
    while not all_gone(home) or links._memory(group):
        assert time.monotonic() < until
        time.sleep(0.01)
    os.close(terminal)
    [left] = (tmp_path / "temp").iterdir()  # nothing can take the folder away
    shutil.rmtree(left)


@not_on_windows
@pytest.mark.parametrize("key, before", [(None, "signal.signal(signal.SIGHUP, signal.SIG_IGN)"), (b"\x03", "signal.signal(signal.SIGINT, signal.SIG_IGN)")])
def test_a_signal_you_had_turned_off_changes_nothing(shop, home, tmp_path, key, before):  # noqa: F811
    program(tmp_path / "bin/git", f'{WAITS.replace("wait", "")}while [ ! -e "$HOME/go" ]; do sleep 0.05; done')
    process, terminal = in_terminal(home, before)
    if key:
        os.write(terminal, key)
    else:
        os.close(terminal)
        terminal = None
    time.sleep(0.5)
    assert process.poll() is None and not all_gone(home)
    write(home / "go", "")
    said, code = ended(process, terminal)
    assert all_gone(home) and (not key or code == 0 and b"went on" in said)


@not_on_windows
def test_signals_are_as_they_were_afterwards(shop, tmp_path):
    numbers = (signal.SIGINT, signal.SIGQUIT, signal.SIGTERM, signal.SIGHUP, signal.SIGTSTP)
    before = [signal.getsignal(number) for number in numbers]
    run("--version")
    assert [signal.getsignal(number) for number in numbers] == before
    program(tmp_path / "bin/git", f"kill -INT {os.getpid()}; sleep 30")
    with pytest.raises(KeyboardInterrupt):
        run()
    assert [signal.getsignal(number) for number in numbers] == before


@not_on_windows
def test_ctrl_c_while_asink_stops_git_changes_nothing(shop, home, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(links, "MOST_SECONDS", 3)
    end = links._end
    monkeypatch.setattr(links, "_end", lambda process: (os.kill(os.getpid(), signal.SIGINT), end(process)))
    program(tmp_path / "bin/git", WAITS)
    with pytest.raises(KeyboardInterrupt):
        run()
    assert all_gone(home)


@not_on_windows
def test_ctrl_z_does_nothing_while_git_runs(shop, tmp_path):
    program(tmp_path / "bin/git", "kill -TSTP $(ps -o ppid= -p $PPID); sleep 0.2; echo went on")  # asink itself, which started what started git
    code = f"{ACCOUNT}; from asink import links\nwith links._git('x') as git: print(git.run().decode())"
    # In a group of its own, since the system lets nothing stop a process that no other could wake.
    process = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, process_group=0)
    try:
        assert process.communicate(timeout=20)[0] == b"went on\n\n"
    finally:
        process.kill()


@not_on_windows
def test_git_has_no_terminal_to_ask_you_in(shop, home, tmp_path):  # noqa: F811
    program(tmp_path / "bin/git", f"(: < /dev/tty) 2> /dev/null && touch ~/terminal\n{WAITS.replace('wait', 'ls')}")
    process, terminal = in_terminal(home, "links = os.system('(: < /dev/tty) && touch asink-has-one')")
    assert ended(process, terminal)[1] == 0 and (home / "asink-has-one").exists() and not (home / "terminal").exists()


# Reading a repository: links.py. A server on this computer answers, by https with git's own http-backend, and by ssh with a real sshd.


AGENTS = f"{REVIEWER}\n{TESTER}".encode()


class Answer(http.server.BaseHTTPRequestHandler):
    """What the server says: the repository in the folder that the address names, or what a test put in server.answers for its first part."""

    def do_GET(self):  # and POST
        self.server.seen.append((self.path, self.headers))
        name = self.path.split("/")[1]
        if self.server.login and self.headers["Authorization"] != self.server.login:
            self.reply(401, b"", ("WWW-Authenticate", 'Basic realm="x"'), ("Content-Length", 0))
        elif name in self.server.answers:
            self.server.answers[name](self)
        else:
            path, _, query = self.path.partition("?")
            sent = self.rfile.read(int(self.headers["Content-Length"] or 0))
            env = {
                "PATH": "/usr/bin:/bin", "GIT_CONFIG_NOSYSTEM": "1", "HOME": str(self.server.root), "GIT_PROJECT_ROOT": str(self.server.root), "GIT_HTTP_EXPORT_ALL": "1", "PATH_INFO": path, "QUERY_STRING": query,
                "REQUEST_METHOD": self.command, "CONTENT_TYPE": self.headers["Content-Type"] or "", "CONTENT_LENGTH": str(len(sent)), "HTTP_CONTENT_ENCODING": self.headers["Content-Encoding"] or "",
                "GIT_PROTOCOL": self.headers["Git-Protocol"] or "",
            }
            head, _, body = subprocess.run([GIT, "http-backend"], input=sent, env=env, capture_output=True).stdout.partition(b"\r\n\r\n")
            headers = [tuple(line.split(": ", 1)) for line in head.decode().split("\r\n")]
            self.reply(int(dict(headers).get("Status", "200")[:3]), body, *headers, ("Content-Length", len(body)))

    do_POST = do_GET

    def reply(self, code, body, *headers):
        self.server.sent += len(body)
        self.send_response(code)
        for header in headers:
            self.send_header(*header)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, root, certificate):
        super().__init__(("127.0.0.1", 0), Answer)
        self.root, self.seen, self.answers, self.sent, self.login = root, [], {}, 0, ""
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.load_cert_chain(certificate)
        self.socket = context.wrap_socket(self.socket, server_side=True, do_handshake_on_connect=False)
        self.address = f"https://localhost:{self.server_port}/my-agents"

    def handle_error(self, *_):  # git went away, or was stopped
        pass


@pytest.fixture(scope="module")
def certificate(tmp_path_factory):
    path = tmp_path_factory.mktemp("certificate") / "both.pem"
    write(path.parent / "settings", "[req]\ndistinguished_name = name\nx509_extensions = more\n[name]\n[more]\nsubjectAltName = DNS:localhost, IP:127.0.0.1\n")
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-subj", "/CN=localhost", "-config", path.parent / "settings", "-keyout", path, "-out", path.parent / "cert"], check=True, capture_output=True)
    write(path, path.read_text() + (path.parent / "cert").read_text())
    return path


@pytest.fixture
def server(shop, tmp_path, monkeypatch, certificate):
    """With one repository, my-agents, whose newest commit is server.commit."""
    server = Server(tmp_path / "repos", certificate)
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
    monkeypatch.setenv("GIT_SSL_CAINFO", str(certificate))
    server.commit = commit(server.root / "my-agents", {"agents.toml": AGENTS})
    links.keep([links.host_of(server.address)])  # so asink update asks nothing about it
    yield server
    server.shutdown()
    server.server_close()


def git_at(folder, *args, sent=None):
    """git as the author of a repository runs it, with none of your settings either."""
    who = {f"GIT_{who}_{what}": "a@example.com" for who in ("AUTHOR", "COMMITTER") for what in ("NAME", "EMAIL")}
    env = {"PATH": "/usr/bin:/bin", "HOME": str(folder), "GIT_CONFIG_NOSYSTEM": "1", "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""), **who}
    return subprocess.run([GIT, "-C", folder, *args], env=env, input=sent, check=True, capture_output=True).stdout.decode().strip()


def commit(folder, files, kind="sha1"):
    """Commit these files, and no others, in a repository, and its id. An item can also be git's number for something else, and what it leads to."""
    if not folder.exists():
        folder.mkdir(parents=True)
        git_at(folder, "init", "--quiet", "--initial-branch=main", f"--object-format={kind}")
        git_at(folder, "config", "uploadpack.allowFilter", "true")
    git_at(folder, "read-tree", "--empty")
    for name, what in files.items():
        number, one = what if isinstance(what, tuple) else ("100644", git_at(folder, "hash-object", "-w", "--stdin", sent=what))
        git_at(folder, "update-index", "--add", "--cacheinfo", f"{number},{one},{name}")
    git_at(folder, "commit", "--quiet", "--allow-empty", "-m", "x")
    return git_at(folder, "rev-parse", "HEAD")


def read(address, rev="", locked=""):
    """What a read gives, and what it says."""
    said = []
    return links.read(address, rev, locked, said.append), said


def refused(address, rev="", locked=""):
    """The error, and what more there is to say of it."""
    with pytest.raises(ValueError) as error:
        links.read(address, rev, locked, lambda line: None)
    return "\n".join([str(error.value), *getattr(error.value, "rows", []), *filter(None, [getattr(error.value, "command", "")])])


OFFLINE = "You may be offline, or the repository is gone, renamed or private. asink can read it once this works without asking you anything:"


@not_on_windows
@pytest.mark.parametrize("kind", ["sha1", "sha256"])
@pytest.mark.parametrize("filters", [True, False])
def test_a_repository_is_read_at_what_you_name(server, kind, filters):
    folder, address = server.root / "team/of.mine", server.address.replace("my-agents", "team/of.mine")
    first = commit(folder, {"agents.toml": b"old", "other": os.urandom(300_000)}, kind)
    git_at(folder, "tag", "v1.0.0")
    git_at(folder, "tag", "--annotate", "-m", "x", "v1.0.1")
    git_at(folder, "tag", "both")
    git_at(folder, "update-ref", "refs/x/HEAD", first)  # which git lists too, asked for HEAD
    git_at(folder, "update-ref", "refs/x/refs/tags/main", first)
    if not filters:
        git_at(folder, "config", "uploadpack.allowFilter", "false")
    files = {"agents.toml": AGENTS, "config.toml": b"tools = []\r\n"}
    second = commit(folder, {**files, "README.md": b"x", "sub/agents.toml": b"x", "agents.toml.bak": b"x"}, kind)
    git_at(folder, "branch", "both")
    git_at(folder, "branch", "a/b", first)
    assert len(second) == (40 if kind == "sha1" else 64)
    for rev, one, name in [
        ("", second, ""), ("main", second, "refs/heads/main"), ("a/b", first, "refs/heads/a/b"), ("v1.0.0", first, "refs/tags/v1.0.0"), ("v1.0.1", first, "refs/tags/v1.0.1"),
        ("both", first, "refs/tags/both"), (first, first, first), (second, second, second),
    ][:None if filters else 5]:
        server.sent = 0
        found, said = read(address, rev)
        assert found == links.Found(address, files if one == second else {"agents.toml": b"old"}, "of.mine", one, name) and said == [f"Reading {address}"]
        # Nothing but the package's own files, if the server can leave the others out, and never what's only in an older commit.
        assert server.sent < 20_000 or not filters and one == first


@not_on_windows
def test_how_git_is_asked(server, home, tmp_path):  # noqa: F811
    program(tmp_path / "bin/git", f'(shift {2 * len(links.SETTINGS) + 1}; echo "$*" >> "{home}/asked")\npwd >> "{home}/places"\nGIT_CONFIG_NOSYSTEM=1 exec "{GIT}" "$@"')
    folder, address = server.root / "my-agents.git", f"{server.address}.git"
    (server.root / "my-agents").rename(folder)
    git_at(folder, "tag", "v1")
    assert read(address, "v1")[0].name == "my-agents"
    one = git_at(folder, "rev-parse", "HEAD:agents.toml")
    fetch = "fetch --depth=1 --no-tags --no-recurse-submodules --no-write-fetch-head --filter=blob:none"
    assert {os.path.dirname(place) for place in (home / "places").read_text().splitlines()} == {str(tmp_path / "temp")}
    # The address is after a --, so it can never be an option.
    assert (home / "asked").read_text().splitlines() == [
        "init --quiet --bare --template=", r"config -z --get-regexp ^(url\..*\.insteadof|core\.sshcommand|core\.hookspath)$", f"ls-remote --get-url -- {address}",
        f"ls-remote -- {address} refs/tags/v1^{{}} refs/tags/v1 refs/heads/v1", f"{fetch} -- {address} {server.commit}", f"cat-file -t {server.commit}", f"ls-tree -z {server.commit} {' '.join(links.FILES)}",
        f"rev-list --objects --missing=print {server.commit} -- agents.toml", "init --quiet --bare --template=", f"{fetch} -- {address} {one}", f"cat-file -s {one}", f"cat-file blob {one}",
    ]


@not_on_windows
def test_a_project_that_uses_asink_is_a_package_too(server):
    one = {".asink/agents.toml": AGENTS, ".asink/config.toml": b"x = 1", ".asink/hooks/x": b"x"}
    commit(server.root / "my-agents", {**one, "config.toml": b"another program's"})
    assert read(server.address)[0].files == {".asink/agents.toml": AGENTS, ".asink/config.toml": b"x = 1"}
    commit(server.root / "my-agents", {**one, "agents.toml": b"both", "config.toml": ("120000", git_at(server.root / "my-agents", "hash-object", "-w", "--stdin", sent=b"/etc/passwd"))})
    assert refused(server.address) == f"config.toml in {server.address} is a link, not a file, so asink won't read it."
    commit(server.root / "my-agents", {"README.md": b"x", ".asink": ("120000", git_at(server.root / "my-agents", "hash-object", "-w", "--stdin", sent=b"/etc"))})
    assert read(server.address)[0].files == {}


@not_on_windows
@pytest.mark.parametrize("name", links.FILES)
def test_only_plain_files_are_read(server, name):
    folder = server.root / "my-agents"
    beside = {name.replace("config", "agents"): AGENTS}
    link = git_at(folder, "hash-object", "-w", "--stdin", sent=b"../../../../etc/passwd")
    for what, kind in [({name: ("120000", link)}, "a link"), ({f"{name}/x": b"x"}, "a folder"), ({name: ("160000", "1" * 40)}, "another repository")]:
        commit(folder, {other: text for other, text in beside.items() if other != name} | what)
        assert refused(server.address) == f"{name} in {server.address} is {kind}, not a file, so asink won't read it."
    commit(folder, beside | {name: ("100755", git_at(folder, "hash-object", "-w", "--stdin", sent=b"x = 1"))})  # one you can run is still a file
    assert read(server.address)[0].files[name] == b"x = 1"


@not_on_windows
def test_a_tag_or_branch_that_isnt_there(server):
    folder, address = server.root / "my-agents", server.address
    assert refused(address, "v9") == f"{address} has no tag or branch v9."
    assert refused(address, server.commit[:12]) == f"{address} has no tag or branch {server.commit[:12]}. If it's a commit, give its full id."
    assert refused(address, "1" * 40) == f"{address} has no commit {'1' * 40}."
    # What the lock names, and nothing else: a branch can't take a tag's place, or a tag a branch's.
    git_at(folder, "branch", "v1.0.0")
    git_at(folder, "tag", "stable")
    gone = "isn't a {} there any more. Set rev to another version, then run asink update."
    assert refused(address, "v1.0.0", "refs/tags/v1.0.0") == f"v1.0.0 {gone.format('tag')}"
    assert refused(address, "stable", "refs/heads/stable") == f"stable {gone.format('branch')}"
    old = commit(folder, {"agents.toml": b"new"})
    git_at(folder, "tag", "v1.0.0", old)
    assert read(address, "v1.0.0", "refs/heads/v1.0.0")[0].commit == server.commit
    # A tag that moved is for asink update to say, since it has the lock's commit.
    found = read(address, "v1.0.0", "refs/tags/v1.0.0")[0]
    assert (found.commit, found.files, found.rev) == (old, {"agents.toml": b"new"}, "refs/tags/v1.0.0")


@not_on_windows
def test_what_isnt_a_commit(server):
    folder = server.root / "my-agents"
    git_at(folder, "tag", "tree", "HEAD^{tree}")
    git_at(folder, "tag", "--annotate", "-m", "x", "note")
    for rev in ("tree", git_at(folder, "rev-parse", "note"), git_at(folder, "rev-parse", "HEAD:agents.toml")):
        assert refused(server.address, rev) == f"{rev} isn't a commit in {server.address}, and doesn't lead to one."
    (server.root / "empty").mkdir()
    git_at(server.root / "empty", "init", "--quiet")
    address = server.address.replace("my-agents", "empty")
    assert refused(address) == f"{address} has no commits on its default branch."


@not_on_windows
def test_a_file_is_read_only_up_to_1_mib(server, monkeypatch):
    folder = server.root / "my-agents"
    commit(folder, {"agents.toml": b"#" * source.MOST_SOURCE})
    assert len(read(server.address)[0].files["agents.toml"]) == source.MOST_SOURCE
    commit(folder, {"agents.toml": AGENTS, "config.toml": b"#" * (source.MOST_SOURCE + 1)})  # a few KB on the way
    ran = []
    run = links.Git.run
    monkeypatch.setattr(links.Git, "run", lambda self, *args, **options: ran.append(args) or run(self, *args, **options))
    assert refused(server.address) == f"config.toml in {server.address} is over 1 MiB, more than asink reads."
    assert not [args for args in ran if args[:2] == ("cat-file", "blob")]


@not_on_windows
def test_only_the_address_you_see_is_visited(server):
    server.answers["moved"] = lambda answer: answer.reply(301, b"", ("Location", answer.path.replace("moved", "my-agents")), ("Content-Length", 0))
    address = server.address.replace("my-agents", "moved")
    with pytest.raises(links.CantRead) as error:
        read(address)
    assert refused(address) == (
        f"can't read {address}\nGit or the server said: unable to access '{address}/': The requested URL returned error: 301\n"
        f"It leads to another address, and asink visits only the one you give. That may be {address}.git, or open it in a browser to see where it is now, and use that address instead.")
    assert error.value.moved and {path.split("/")[1] for path, _ in server.seen} == {"moved"}


@not_on_windows
def test_a_server_that_asks_for_a_login(server, shop, home, tmp_path, monkeypatch):  # noqa: F811
    server.login = "Basic " + base64.b64encode(b"me:hunter2").decode()
    asks = program(tmp_path / "asks", f'touch "{home}/asked"\necho x')
    for name in ("GIT_ASKPASS", "SSH_ASKPASS"):
        monkeypatch.setenv(name, str(asks))
    monkeypatch.setenv("DISPLAY", ":0")
    write(home / ".gitconfig", f'[core]\n\taskPass = "{asks}"\n')
    helper = "!f() {{ [ $1 = get ] && printf \"username=me\\\\npassword={}\\\\n\"; touch {}; }}; f"
    write(shop / ".git/config", f"[credential]\n\thelper = {json.dumps(helper.format('hunter2', home / 'asked')).replace(chr(92) * 4, chr(92) * 2)}\n")
    assert refused(server.address) == f"can't read {server.address}\nGit or the server said: unable to get password from user\n{OFFLINE}\ngit -C / ls-remote {server.address}"
    assert not (home / "asked").exists() and not [headers for _, headers in server.seen if headers["Authorization"]]
    # One that git has already works, and asink doesn't see it.
    keeps = program(tmp_path / "keeps", f'[ "$1" = get ] && printf "username=me\\npassword=hunter2\\n"\ntouch "{home}/helped"')
    write(home / ".gitconfig", f'[credential "https://localhost:{server.server_port}"]\n\thelper = "{keeps}"\n')
    assert read(server.address)[0].files == {"agents.toml": AGENTS} and (home / "helped").exists() and not (home / "asked").exists()


@not_on_windows
def test_a_header_for_every_host_isnt_sent(server, home):  # noqa: F811
    for section, given in [("http", None), (f'http "https://localhost:{server.server_port}/"', "secret")]:  # but one for a single host still is
        write(home / ".gitconfig", f"[{section}]\n\textraHeader = X-Mine: secret\n")
        server.seen.clear()
        read(server.address)
        assert {headers["X-Mine"] for _, headers in server.seen} == {given}


@not_on_windows
def test_the_server_isnt_told_your_language(server, monkeypatch):
    monkeypatch.setenv("LANGUAGE", "nl")
    monkeypatch.setenv("LANG", "nl_NL.UTF-8")
    read(server.address)
    assert {headers["Accept-Language"] for _, headers in server.seen} == {None}


@not_on_windows
@pytest.mark.parametrize("address, setting, said", [
    ("https://github.com.evil.example/x", "https://github.com", "git would treat github.com.evil.example as github.com, and could send it your login. In your git settings, add a / to the end of insteadOf = https://github.com"),
    ("https://github.com/x", "https://git", "git would treat github.com as git, and could send it your login. In your git settings, add a / to the end of insteadOf = https://git"),
    ("ssh://git@github.com.evil.example:22/x", "ssh://git@github.com", "git would treat github.com.evil.example as github.com, and could send it your login. In your git settings, add a / to the end of insteadOf = ssh://git@github.com"),
    ("git@github.com.evil.example:x", "git@github.com", "git would treat github.com.evil.example as github.com, and could send it your login. In your git settings, add a : to the end of insteadOf = git@github.com"),
])
def test_a_setting_that_could_send_your_login_to_a_host_that_looks_alike(shop, home, tmp_path, address, setting, said):  # noqa: F811
    program(tmp_path / "bin/git", f'case "$*" in *" ls-remote "*|*" fetch "*) touch "{home}/visited"; exit 1;; esac\nGIT_CONFIG_NOSYSTEM=1 exec "{GIT}" "$@"')
    write(home / ".gitconfig", f'[url "https://me:hunter2@github.com"]\n\tinsteadOf = https://gitlab.com/\n\tinsteadOf = {setting}\n')
    assert refused(address) == said and "hunter2" not in said and not (home / "visited").exists()
    write(home / ".gitconfig", f'[url "https://me:hunter2@github.com/"]\n\tinsteadOf = {setting}{":" if "://" not in setting else "/"}\n')
    assert "would treat" not in refused(address) and (home / "visited").exists()


@not_on_windows
def test_where_your_settings_send_an_address_is_said_without_a_login(server, home):  # noqa: F811
    real = server.address.replace("localhost", "127.0.0.1")
    port = server.server_port
    for base, prefix, shown in [
        (f"https://127.0.0.1:{port}/", f"https://localhost:{port}/", real), (f"https://me:hunter2@127.0.0.1:{port}/", f"https://localhost:{port}/", real), ("https://ghp_abcdefgh1234@127.0.0.1", "https://localhost", real),
        ("https://me:hunter2@", "https://", None),  # it only adds a login, for every host, as you set it up
    ]:
        write(home / ".gitconfig", f'[url "{base}"]\n\tinsteadOf = {prefix}\n')
        found, said = read(server.address)
        assert said == [f"Reading {server.address}" + (f" (your git settings: {shown})" if shown else "")] and found == links.Found(server.address, {"agents.toml": AGENTS}, "my-agents", server.commit, "")
    write(home / ".gitconfig", '[url "https://127.0.0.1:1/ghp_abcdefgh1234"]\n\tinsteadOf = https://localhost\n')
    said = []
    with pytest.raises(links.CantRead):
        links.read(server.address, say=said.append)
    assert said == [f"Reading {server.address} (your git settings: an address that isn't shown, in case it has a key)"]
    write(home / ".gitconfig", '[url "http://127.0.0.1:1/"]\n\tinsteadOf = https://localhost/\n')
    assert "transport 'http' not allowed" in refused("https://localhost/x")


@not_on_windows
def test_settings_git_cant_read_are_never_taken_for_none(server, home, tmp_path):  # noqa: F811
    write(home / ".gitconfig", '[url "x')
    before = f"git ended with an error before it visited {server.address}. Git or the server said: "
    assert refused(server.address) == f"{before}bad config line 1 in file {home}/.gitconfig"
    (home / ".gitconfig").unlink()
    program(tmp_path / "bin/git", f'case "$*" in *get-regexp*) echo no >&2; exit 3;; esac\nGIT_CONFIG_NOSYSTEM=1 exec "{GIT}" "$@"')
    assert refused(server.address) == f"{before}no" and server.seen == []


@not_on_windows
def test_a_projects_own_git_settings_arent_used(server, shop, home):  # noqa: F811
    write(shop / ".git/HEAD", "ref: refs/heads/main\n")
    for folder in ("objects", "refs"):
        (shop / ".git" / folder).mkdir()
    write(shop / ".git/config", f'[core]\n\trepositoryformatversion = 0\n\tsshCommand = touch "{home}/ran"\n[url "https://127.0.0.1:1/"]\n\tinsteadOf = https://localhost\n[http]\n\tproxy = http://127.0.0.1:1\n')
    assert git_at(shop, "config", "--get", "http.proxy")  # git would use it there
    before = snapshot(shop)
    assert read(server.address) == (links.Found(server.address, {"agents.toml": AGENTS}, "my-agents", server.commit, ""), [f"Reading {server.address}"])
    refused("git@localhost:x")
    assert snapshot(shop) == before and not (home / "ran").exists()


def words(text):
    """An answer to git that's an error in the server's own words."""
    lines = b"".join(b"%04x%s" % (len(line) + 4, line) for line in (b"# service=git-upload-pack\n", b"", b"ERR " + text.encode())).replace(b"0004", b"0000")
    return lambda answer: answer.reply(200, lines, ("Content-Type", "application/x-git-upload-pack-advertisement"), ("Content-Length", len(lines)))


@not_on_windows
@pytest.mark.parametrize("text, shown", [
    ("go away", "Git or the server said: remote error: go away"), ("go away\n\nRun this: x\n", "Git or the server said: Run this: x"), ("\x1b[31mred \u202e", "Git or the server said: remote error: ?[31mred \\u202e"),
    ("x" * 300, f"Git or the server said: remote error: {'x' * 186}"), ("it's at https://me:hunter2@example.com/x", "Git or the server said: remote error: it's at https://example.com/x"),
    ("no ghp_abcdefgh1234", "What git or the server said isn't shown, in case it has a key."), (f"{'x' * 300} ghp_abcdefgh1234", "What git or the server said isn't shown, in case it has a key."),
])
def test_a_servers_words_are_one_row_and_never_a_key(server, text, shown):
    server.answers["my-agents"] = words(text)
    assert refused(server.address) == f"can't read {server.address}\n{shown}\n{OFFLINE}\ngit -C / ls-remote {server.address}"


@not_on_windows
@pytest.mark.parametrize("text", [
    "Host key verification failed.", "@    WARNING: REMOTE HOST IDENTIFICATION HAS CHANGED!     @", "me@example.com: Permission denied (publickey).", "fatal: unable to access 'https://x/': The requested URL returned error: 301",
    "fatal: attempting to allocate 9 over limit 1",
])
def test_a_server_cant_choose_what_asink_says_next(server, text):
    for said in (text, f"x\n{text}\nx", f"x\r{text}"):
        for answer in (words(said), lambda answer: answer.reply(403, said.encode(), ("Content-Type", "text/plain"), ("Content-Length", len(said)))):
            server.answers["my-agents"] = answer
            with pytest.raises(links.CantRead) as error:
                read(server.address)
            assert error.value.rows[1:] == [OFFLINE] and error.value.command == f"git -C / ls-remote {server.address}" and not error.value.moved


@not_on_windows
@pytest.mark.parametrize("text", [
    "Host key verification failed.", "@    WARNING: REMOTE HOST IDENTIFICATION HAS CHANGED!     @", "me@example.com: Permission denied (publickey).", "fatal: unable to access 'https://x/': The requested URL returned error: 301",
])
def test_a_server_cant_choose_it_in_the_middle_of_a_fetch_either(server, text):
    # git puts remote: only before the first line of a server's error there (3), and before every line of its other words (2). asink reads the last 100 KB.
    ending = "fatal: Could not read from remote repository.\n\nPlease make sure you have the correct access rights\nand the repository exists."
    for band, said in ((3, f"x\n{text}\nx"), (3, f"x\n{text}\n{ending}"), (2, f"{text} " * 3000)):
        sent = b"".join(b"%04x%c%s" % (len(part) + 5, band, part) for part in (said[at:at + 60_000].encode() for at in range(0, len(said), 60_000)))
        server.answers["my-agents"] = gives({"HEAD": server.commit}, sent + b"0000", "side-band-64k")
        with pytest.raises(links.CantRead) as error:
            read(server.address)
        assert error.value.rows[1:] == [OFFLINE] and error.value.command == f"git -C / ls-remote {server.address}" and not error.value.moved


@not_on_windows
def test_what_asink_tells_you_to_run_doesnt_use_the_projects_settings(server, shop, home, tmp_path):  # noqa: F811
    server.login = "x"
    program(tmp_path / "bin/ssh", "exit 1")
    git_at(shop, "init", "--quiet")
    write(shop / ".git/config", f'[core]\n\trepositoryformatversion = 0\n\tsshCommand = touch "{home}/ran"; false\n[credential]\n\thelper = "!touch {home}/ran; false"\n')
    for address in (server.address, "git@localhost:x"):
        with pytest.raises(links.CantRead) as error:
            read(address)
        command = error.value.command
        env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_ASKPASS": "false"}
        assert subprocess.run(command, shell=True, env=env, capture_output=True).returncode and not (home / "ran").exists()
        assert subprocess.run(command.replace("-C / ", ""), shell=True, env=env, capture_output=True).returncode and (home / "ran").exists()  # as git does there
        (home / "ran").unlink()


@not_on_windows
def test_a_repository_that_cant_be_read(server, tmp_path):
    address = server.address.replace("my-agents", "gone")
    assert refused(address) == f"can't read {address}\nGit or the server said: repository '{address}/' not found\n{OFFLINE}\ngit -C / ls-remote {address}"
    with socket.socket() as other:
        other.bind(("127.0.0.1", 0))
        address = f"https://127.0.0.1:{other.getsockname()[1]}/x"
    said = refused(address)  # nothing answers there now
    assert said.startswith(f"can't read {address}\nGit or the server said: unable to access '{address}/': Failed to connect to 127.0.0.1")


@not_on_windows
def test_a_certificate_is_always_checked(server, home, monkeypatch):  # noqa: F811
    monkeypatch.delenv("GIT_SSL_CAINFO")
    monkeypatch.setenv("GIT_SSL_NO_VERIFY", "1")
    write(home / ".gitconfig", "[http]\n\tsslVerify = false\n")
    assert "certificate" in refused(server.address).lower() and server.seen == []


# The limits, with the real git.


def slow(answer):
    time.sleep(5)


def endless(answer):
    answer.reply(200, b"001e# service=git-upload-pack\n0000", ("Content-Type", "application/x-git-upload-pack-advertisement"))
    for number in itertools.count():
        answer.wfile.write(b"".join(b"003f%040x refs/heads/%06x\n" % (each + 1, each) for each in range(number * 1000, number * 1000 + 1000)))


def gives(refs, pack, also=""):
    """An answer to git that lists these names, each with its id, and sends this pack, whatever it's asked for. also is what else the server says it can do."""
    line, about = lambda text: b"%04x%s" % (len(text) + 4, text), "application/x-git-upload-pack-"
    first = [f"{one} {name}\n" for name, one in refs.items()]
    first[0] = first[0].replace("\n", f"\0shallow filter allow-tip-sha1-in-want allow-reachable-sha1-in-want {also}\n")

    def answer(request):
        if request.command == "GET":
            body, kind = line(b"# service=git-upload-pack\n") + b"0000" + b"".join(line(each.encode()) for each in first) + b"0000", "advertisement"
        else:
            asked = request.rfile.read(int(request.headers["Content-Length"]))
            body, kind = line(f"shallow {next(iter(refs.values()))}".encode()) + b"0000" + (line(b"NAK\n") + pack if b"done" in asked else b""), "result"
        request.reply(200, body, ("Content-Type", about + kind), ("Content-Length", len(body)))

    return answer


def packed(*objects):
    """A pack of git's, of objects that are each a kind and its bytes. Kind 6 is one made from another, whose place in the pack comes third."""
    data, starts = b"PACK" + (2).to_bytes(4, "big") + len(objects).to_bytes(4, "big"), []
    for kind, content, *other in objects:
        start, size = len(data), len(content)
        starts.append(start)
        head = [kind << 4 | size & 15]
        size >>= 4
        while size:
            head[-1] |= 128
            head.append(size & 127)
            size >>= 7
        if kind == 6:  # then how far back that is
            back = start - starts[other[0]]
            far = [back & 127]
            while back := back >> 7:
                back -= 1
                far.append(back & 127 | 128)
            head += reversed(far)
        data += bytes(head) + zlib.compress(content)
    return data + sha1(data).digest()


def times(number, size=1, other=0):
    """An object of so many MB: the first MB of another one, which has this size in MB, again and again. That takes 2 bytes for each."""
    def length(value):
        said = [value & 127]
        while value := value >> 7:
            said[-1] |= 128
            said.append(value & 127)
        return bytes(said)

    return 6, length(size * 1024 ** 2) + length(number * 1024 ** 2) + b"\xc0\x10" * number, other


def left_running(server):
    return [line for line in subprocess.run(["ps", "-A", "-o", "command="], capture_output=True, text=True).stdout.splitlines() if server.address in line]


@not_on_windows
def test_a_slow_answer_and_an_endless_one(server, monkeypatch):
    monkeypatch.setattr(links, "MOST_SECONDS", 1)
    server.answers["my-agents"] = slow
    assert refused(server.address) == f"reading {server.address} took over 1 seconds, so asink stopped it" and left_running(server) == []
    monkeypatch.setattr(links, "MOST_SECONDS", 30)
    monkeypatch.setattr(links, "MOST_MEMORY", 50 * 1024 ** 2)
    monkeypatch.setitem(links.VARIABLES, "GIT_ALLOC_LIMIT", "2g")  # or a fast computer's git can reach that limit before asink looks
    server.answers["my-agents"] = endless
    assert refused(server.address) == f"reading {server.address} took git over 50 MB of memory, so asink stopped it" and left_running(server) == []


@not_on_windows
def test_a_big_answer_and_a_compressed_one(server, monkeypatch):
    folder = server.root / "my-agents"
    git_at(folder, "config", "uploadpack.allowFilter", "false")
    commit(folder, {"agents.toml": AGENTS, "long": bytes(120 * 1024 ** 2)} | {f"big{number}": os.urandom(7 * 1024 ** 2) for number in range(3)})  # which git writes as one file
    assert refused(server.address) == f"reading {server.address} took a file of over 20 MB, so asink stopped it" and left_running(server) == []
    git_at(folder, "config", "uploadpack.allowFilter", "true")
    assert read(server.address)[0].files == {"agents.toml": AGENTS}  # since the rest is never asked for
    commit(folder, {"agents.toml": bytes(120 * 1024 ** 2)})  # 120 KB on the way
    assert refused(server.address) == f"reading {server.address} took git over 20 MB of memory at once, so asink stopped it" and left_running(server) == []


MOST_USED = f"""
import resource, sys
{ACCOUNT}
from asink import links
try:
    if sys.argv[1].startswith("https:"):
        links.read(sys.argv[1], say=lambda line: None)
    with links._git("https://example.com/x") as git:
        git.start()
        git.run("index-pack", "-o", "x.idx", sys.argv[1])
except ValueError as error:
    print(error)
print(resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss // (1024 ** 2 if sys.platform == "darwin" else 1024))
"""


def most_used(what):
    """What asink says of a pack or an address, and the most memory that git had for it, in MB, by the system's own count of its biggest process."""
    *said, most = subprocess.run([sys.executable, "-c", MOST_USED, what], capture_output=True, text=True, check=True).stdout.splitlines()
    return "\n".join(said), int(most)


@not_on_windows
def test_a_small_pack_never_takes_git_much_memory(server, tmp_path, monkeypatch):
    # A few KB on the way can be hundreds of MB in memory. These objects are just under git's limit, and it has up to three at a time.
    first, top = [(3, os.urandom(1024 ** 2)) for _ in range(8)], links.MOST_PIECE - 1
    each_from_the_last = [first[0], times(top - 7), *(times(top - 6 + number, top - 7 + number, 1 + number) for number in range(7))]
    for name, objects in {
        "each bigger than the last": [first[0], *map(times, range(top - 7, top + 1))],  # a Mac would keep what git lets go of
        "each made from another": [*first, *(times(top, other=number) for number in range(8))],  # which git would do at the same time
        "each made from the last": each_from_the_last,  # which git would keep for later
    }.items():
        (tmp_path / "pack").write_bytes(packed(*objects))
        said, most = most_used(tmp_path / "pack")
        assert said == "" and most < 80, (name, most)
    (tmp_path / "pack").write_bytes(packed(first[0], *map(times, range(400, 404))))
    said, most = most_used(tmp_path / "pack")
    assert most < 80 and said == "reading https://example.com/x took git over 20 MB of memory at once, so asink stopped it"
    # The same objects in both fetches. In one repository, git would hold each beside the one it has.
    tree = b"100644 agents.toml\0" + b"5" * 20
    objects = [(2, tree), (1, f"tree {sha1(b'tree %d\0' % len(tree) + tree).hexdigest()}\nauthor x <x@example.com> 1 +0000\ncommitter x <x@example.com> 1 +0000\n\nx\n".encode())]
    head = sha1(b"commit %d\0" % len(objects[1][1]) + objects[1][1]).hexdigest()
    server.answers["my-agents"] = gives({"HEAD": head}, packed(*each_from_the_last, *objects))
    said, _ = most_used(server.address)
    assert said == f"can't read {server.address}"
    before, real = [], links.Git.run

    def run(git, *args, **options):
        if args[0] == "fetch":
            before.append(os.listdir(f"{git.folder}/{git.name}/objects/pack"))
        return real(git, *args, **options)

    monkeypatch.setattr(links.Git, "run", run)
    assert refused(server.address).startswith(f"can't read {server.address}") and before == [[], []]


@not_on_windows
def test_a_long_list_of_names_is_one_piece_of_memory(server):
    # Otherwise it takes git three times as much, beside what it needs for the pack.
    server.answers["my-agents"] = gives({"HEAD": server.commit} | {f"refs/heads/{number:06x}": f"{number:040x}" for number in range(300_000)}, b"")
    said, most = most_used(server.address)
    assert said == f"reading {server.address} took git over 20 MB of memory at once, so asink stopped it" and most < 50


@not_on_windows
def test_git_never_goes_back_to_the_server_by_itself(server):
    # The tag is there, but the server doesn't send the commit it leads to.
    text = f"object {'1' * 40}\ntype commit\ntag v1\ntagger x <x@example.com> 1 +0000\n\nx\n".encode()
    tag = sha1(b"tag %d\0" % len(text) + text).hexdigest()
    server.answers["my-agents"] = gives({"refs/tags/v1": tag, "refs/tags/v1^{}": "1" * 40}, packed((4, text)))
    assert refused(server.address, "v1").startswith(f"can't read {server.address}\nGit or the server said: git cat-file: could not get object info\n")
    assert len([path for path, _ in server.seen if path.endswith("/git-upload-pack")]) == 2  # git's two requests for one fetch


@not_on_windows
def test_ctrl_c_during_a_visit(server, home):  # noqa: F811
    over = threading.Event()

    def answer(_):
        write(home / "started", "1\n")
        over.wait(40)  # longer than ended() waits

    server.answers["my-agents"] = answer
    ours, its = os.openpty()
    code = f"import os; os.login_tty({its}); {ACCOUNT}; from asink import links; links.read({server.address!r})"
    process = subprocess.Popen([sys.executable, "-c", code], pass_fds=[its])
    os.close(its)
    started(home)
    assert left_running(server)
    os.write(ours, b"\x03")
    try:
        said, code = ended(process, ours)
    finally:
        over.set()
    assert code == -signal.SIGINT and b"KeyboardInterrupt" in said and left_running(server) == []


# ssh.


OPTIONS = "-o BatchMode=yes -o StrictHostKeyChecking=yes -o VerifyHostKeyDNS=no -o ForwardAgent=no"


@not_on_windows
@pytest.mark.parametrize("env, setting, given", [
    ({}, "", "ssh OPTIONS"), ({}, "ssh -i ~/.ssh/work", "ssh OPTIONS -i ~/.ssh/work"), ({"GIT_SSH_COMMAND": "ssh -v"}, "ssh -i x", "ssh OPTIONS -i x"), ({"GIT_SSH_COMMAND": "x", "GIT_SSH": "x"}, "", "ssh OPTIONS"),
    ({}, "SSH_AUTH_SOCK=/a/ssh 'ssh' -v", "SSH_AUTH_SOCK=/a/ssh 'ssh' OPTIONS -v"), ({}, r'"/a b/"c\ d/ssh -v', r'"/a b/"c\ d/ssh OPTIONS -v'), ({}, "$HOME/bin/ssh", "$HOME/bin/ssh OPTIONS"),
    ({}, "plink -batch", "plink -batch"), ({}, "/a/ssh/tool ssh", "/a/ssh/tool ssh"), ({}, "ssh;x", "ssh;x"),
])
def test_your_own_ssh_command_stays_with_asinks_options_first(shop, home, monkeypatch, env, setting, given):  # noqa: F811
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    if setting:
        for one in ("ssh -i first", setting):  # the last one counts, as for git
            git_at(home, "config", "--file", str(home / ".gitconfig"), "--add", "core.sshCommand", one)
    with links._git("git@example.com:x") as git:
        git.start()
        links._use_your_settings(git)
        assert git.env["GIT_SSH_COMMAND"] == given.replace("OPTIONS", OPTIONS) and "GIT_SSH" not in git.env


@not_on_windows
@pytest.mark.parametrize("code", [1, 2, 128])
def test_an_error_is_never_taken_for_no_settings_of_yours(shop, home, monkeypatch, code):  # noqa: F811
    # git config ends with 1 if there are none, and so can the sh that starts it, once it can't do its own work.
    with links._git(LINK) as git:
        git.start()
        links._use_your_settings(git)  # with none, it's fine
        monkeypatch.setattr(links, "GUARD", f"exit {code}")
        with pytest.raises(links.GitFailed):
            links._use_your_settings(git)


@pytest.fixture
def sshd(server, home, tmp_path, request):  # noqa: F811
    """A real sshd, which lets in tmp/key, and a function for asink's ssh command, since ssh reads the real ~/.ssh whatever HOME says. Gives the address too.
    A test can add a line to its settings."""
    found = shutil.which("sshd", path="/usr/sbin:/usr/local/sbin:/opt/homebrew/sbin")
    if not found:
        pytest.skip("no sshd here")
    for name in ("key", "locked", "host", "other"):
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "a phrase" if name == "locked" else "", "-f", tmp_path / name], check=True)
    write(tmp_path / "allowed", (tmp_path / "key.pub").read_text() + (tmp_path / "locked.pub").read_text())
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    write(tmp_path / "sshd_config", (
        f"Port {port}\nListenAddress 127.0.0.1\nHostKey {tmp_path}/host\nAuthorizedKeysFile {tmp_path}/allowed\nStrictModes no\nUsePAM no\nPidFile none\nLogLevel DEBUG\nPermitRootLogin yes\n"
        f"PasswordAuthentication no\nKbdInteractiveAuthentication no\nAllowAgentForwarding no\nPermitUserRC no\nSetEnv HOME={tmp_path}/repos ZDOTDIR={tmp_path}/repos GIT_CONFIG_NOSYSTEM=1\n{getattr(request, 'param', '')}\n"))
    # It never uses your real ~/.ssh: with forwarding on, it would make a socket there.
    log = tmp_path / "sshd.log"
    with open(log, "wb") as file:
        process = subprocess.Popen([found, "-D", "-e", "-f", tmp_path / "sshd_config"], stderr=file)
    until = time.monotonic() + 10
    while "listening on" not in log.read_text().lower():
        assert process.poll() is None and time.monotonic() < until, log.read_text()
        time.sleep(0.02)
    whoami = subprocess.run(["id", "-un"], capture_output=True, text=True).stdout.strip()

    def use(key="key", known="host", more="", options=""):
        write(tmp_path / "known", f"[127.0.0.1]:{port} {(tmp_path / f'{known}.pub').read_text()}" if known else "")
        write(tmp_path / "ssh_config", f"{more}\nIdentityFile {tmp_path / key}\nIdentitiesOnly yes\nIdentityAgent none\nUserKnownHostsFile {tmp_path}/known\nGlobalKnownHostsFile /dev/null\n")
        git_at(home, "config", "--file", str(home / ".gitconfig"), "core.sshCommand", f"ssh {options} -F {shlex.quote(str(tmp_path / 'ssh_config'))}")

    yield f"ssh://{whoami}@127.0.0.1:{port}{server.root}/my-agents", use, log
    process.terminate()
    process.wait()


@pytest.fixture
def agent():
    """An ssh-agent with no keys. Its path has to be short, which tmp_path isn't."""
    with tempfile.TemporaryDirectory(dir="/tmp") as folder:
        process = subprocess.Popen(["ssh-agent", "-D", "-a", f"{folder}/agent"], stdout=subprocess.DEVNULL)
        until = time.monotonic() + 10
        while not os.path.exists(f"{folder}/agent"):
            assert process.poll() is None and time.monotonic() < until
            time.sleep(0.02)
        yield f"{folder}/agent"
        process.terminate()
        process.wait()


@not_on_windows
@pytest.mark.parametrize("sshd, filters", [("AcceptEnv GIT_PROTOCOL", "true"), ("", "false")], indirect=["sshd"], ids=["as GitHub's", "as it comes"])
def test_a_repository_is_read_by_ssh(server, sshd, filters, agent):
    # As it comes, sshd keeps git from its newer protocol. Then it sends all the files, and refuses to send one alone.
    address, use, log = sshd
    use(more=f"ForwardAgent yes\nIdentityAgent {agent}")
    git_at(server.root / "my-agents", "config", "uploadpack.allowFilter", filters)
    git_at(server.root / "my-agents", "tag", "v1")
    assert read(address, "v1") == (links.Found(address, {"agents.toml": AGENTS}, "my-agents", server.commit, "refs/tags/v1"), [f"Reading {address}"])
    assert "Accepted publickey" in log.read_text() and "agent-req" not in log.read_text()  # the use of your keys isn't offered


@not_on_windows
@pytest.mark.parametrize("filters", ["false", "true"])
@pytest.mark.parametrize("kind", ["sha1", "sha256"])
def test_a_plain_ssh_server_gives_what_a_branch_or_tag_names(server, sshd, monkeypatch, kind, filters):
    # sshd as it comes keeps git from its newer protocol, so git gives only what it lists. If it can also leave contents out, it won't give them alone after that.
    use, folder, address = sshd[1], server.root / "mine", sshd[0].removesuffix("my-agents") + "mine"
    use()
    old, noted, tagged, newest = (commit(folder, {"agents.toml": text, "other": text * 9}, kind) for text in (b"old", b"noted", b"tagged", b"newest"))
    git_at(folder, "config", "uploadpack.allowFilter", filters)
    git_at(folder, "tag", "--annotate", "-m", "x", "v1", noted)
    git_at(folder, "tag", "--annotate", "-m", "x", "v1-again", "v1")  # a tag of a tag
    git_at(folder, "tag", "v2", tagged)
    for rev, one, text, name in [
        ("", newest, b"newest", ""), ("main", newest, b"newest", "refs/heads/main"), (newest, newest, b"newest", newest), ("v2", tagged, b"tagged", "refs/tags/v2"),
        ("v1", noted, b"noted", "refs/tags/v1"), ("v1-again", noted, b"noted", "refs/tags/v1-again"),
    ]:
        assert read(address, rev)[0] == links.Found(address, {"agents.toml": text}, "mine", one, name)
    for one in (old, noted):
        assert refused(address, one) == f"{address} only gives the newest commit of a branch or tag. Give a tag or branch instead, or clone the repository and add its folder."
    monkeypatch.setattr(links, "MOST_FILE", 1024 ** 2)
    commit(folder, {"agents.toml": b"x", "other": os.urandom(1_200_000)})
    assert refused(address) == f"reading {address} took a file of over 1 MB, so asink stopped it"


@not_on_windows
def test_a_server_ssh_doesnt_know_gets_no_key(sshd, tmp_path):
    address, use, log = sshd
    unknown = "ssh doesn't know this server yet, so it wasn't offered a key of yours. Use the https address, or connect to it once with ssh if you know whose server it is."
    for more, options in [("", ""), ("StrictHostKeyChecking accept-new", ""), ("StrictHostKeyChecking no", ""), ("", "-o StrictHostKeyChecking=accept-new -o BatchMode=no")]:
        use(known="", more=more, options=options)
        assert refused(address) == f"can't read {address}\nGit or the server said: Host key verification failed.\n{unknown}"
        assert (tmp_path / "known").read_text() == "" and "userauth" not in log.read_text()
    use(known="other")
    assert refused(address) == (
        f"can't read {address}\nGit or the server said: Host key verification failed.\nThe server's key isn't the one that ssh has for it. Find out why before you connect to it.")
    assert "userauth" not in log.read_text()


@not_on_windows
def test_a_key_with_a_passphrase_isnt_asked_for(sshd, home, tmp_path, monkeypatch):  # noqa: F811
    address, use, _ = sshd
    monkeypatch.setenv("SSH_ASKPASS", str(program(tmp_path / "asks", f'touch "{home}/asked"\necho a phrase')))
    monkeypatch.setenv("SSH_ASKPASS_REQUIRE", "force")
    monkeypatch.setenv("DISPLAY", ":0")
    use(key="locked")
    said = refused(address)
    assert "Permission denied (publickey)" in said and said.endswith(f"If your ssh key has a passphrase, run ssh-add first. {OFFLINE}\ngit -C / ls-remote {address}") and not (home / "asked").exists()


# asink add: packages.py.


def shared(server, *agents, about=ABOUT, name="my-agents"):
    """Commit a package in the server's repository, and give its id."""
    return commit(server.root / name, {"agents.toml": "\n".join(agents or (REVIEWER, TESTER)).encode()} | ({"config.toml": about.encode()} if about else {}))


@not_on_windows
def test_add_copies_the_agents_from_a_repository(server, dev, asked, asink):  # noqa: F811
    one, root, address = shared(server), dev / "shop", server.address
    code, out, err = asink("add", address)
    assert (code, err) == (0, "") and out.startswith(
        f'Reading {address}\nmy-agents 1.0.0, from {address} at {one[:12]}\nIt says: "The agents I use everywhere."\n== reviewer\n+description = "Reviews code for bugs. Use after making changes."\n')
    assert rows(out) == ["NEW          reviewer  read-only", "NEW          tester    can read, edit files and run commands"] and asked["question"] == "Copy 2 new agents into files you commit?"
    assert out.endswith("updated .asink/agents.toml\ncopied  .asink/agent-packages/my-agents/agents.toml\nwrote .asink/agent-packages/lock.toml\n" + "".join(
        f"wrote {folder}/agents/{name}.md\n" for name in ("reviewer", "tester") for folder in (".claude", ".gemini")))
    assert (root / ".asink/agents.toml").read_text() == f'\n[packages.my-agents]\ngit = "{address}"\n'
    assert source.read_lock(root) == {"my-agents": Locked(Origin("", address), "1.0.0", source.text_sum(f"{REVIEWER}\n{TESTER}"), one)}
    # A teammate needs nothing but the project.
    visits = len(server.seen)
    shutil.rmtree(root / ".claude")
    assert asink("sync")[:2] == (0, "wrote .claude/agents/reviewer.md\nwrote .claude/agents/tester.md\n") and check(root) == [] and len(server.seen) == visits
    assert asink("add", address)[::2] == (1, (
        f"asink: .asink/agents.toml has a package named my-agents already, from {address}. For its changes, run asink update. For another version, change its rev in .asink/agents.toml, then run asink update. To choose other agents, change its agents line in "
        ".asink/agents.toml, then run asink update. To add this one too, give it a name with --name.\n"))


@not_on_windows
@pytest.mark.parametrize("typed, rev, named", [
    ("{address}?tab=readme-ov-file", "", ""), ("{address}#install", "", ""), ("{address}/", "", ""), ("{address}/?a=1#b", "", ""), ("{address}@v1.0.0", "v1.0.0", ", tag v1.0.0"), ("{address}/@v1.0.0#x", "v1.0.0", ", tag v1.0.0"),
    ("{address}@main", "main", ", branch main"), ("{address}@a@b/c", "a@b/c", ", branch a@b/c"), ("{address}@{commit}", "{commit}", ""),
])
def test_what_you_can_paste_after_asink_add(server, dev, asked, asink, typed, rev, named):  # noqa: F811
    one, root = shared(server, REVIEWER), dev / "shop"
    git_at(server.root / "my-agents", "tag", "v1.0.0")
    git_at(server.root / "my-agents", "branch", "a@b/c")
    typed, rev = typed.format(address=server.address, commit=one), rev.format(commit=one)
    code, out, _ = asink("add", typed)
    fork = "asink can't tell whether that commit is in this repository or in someone's copy of it. Use it only if its author gave you that id.\n" if rev == one else ""  # GitHub gives both
    assert code == 0 and out.startswith(f"Reading {server.address}\nmy-agents 1.0.0, from {server.address}{named} at {one[:12]}\n{fork}It says: ")
    assert (root / ".asink/agents.toml").read_text() == "\n[packages.my-agents]\n" + (f'rev = "{rev}"\n' if rev else "") + f'git = "{server.address}"\n'
    assert source.read_lock(root)["my-agents"].origin.rev == {"": "", "v1.0.0": "refs/tags/v1.0.0", one: one}.get(rev, f"refs/heads/{rev}") and sync(root) == [] and check(root) == []


AFTER = "after the @ goes a tag, a branch or a full commit id, such as @v1.0.0: up to 100 plain characters, without refs/ in front"


@not_on_windows
@pytest.mark.parametrize("typed, said", [
    *((f"https://github.com/you/x/{page}", "the address is a page in the repository. The repository's own is https://github.com/you/x") for page in ("tree/main", "releases/tag/v1.0.0", "commit/1234567")), ("https://github.com/you/x/tree/main@v1", "the address is a page in the repository. The repository's own is https://github.com/you/x"),
    ("https://me:hunter2@example.com/x", LOGIN), ("https://hunter2@example.com/x@v1", LOGIN), ("ssh://me:hunter2@example.com/x", LOGIN), ("me:hunter2@example.com/x", LOGIN), ("https://me:hunt/er2@github.com/x", FORM), ("https://hunt/er2@github.com/x", LOGIN),
    ("http://example.com/hunter2", KIND), ("file:///hunter2", KIND), ("github.com/hunter2/x", WHOLE), ("gitlab.example.com/hunter2@v1", WHOLE), ("https://github.com", FORM), ("https://github.com/a/../x", FORM), ("https://-x/y", FORM),
    ("https://example.com/ghp_hunter21234/x", LOGIN), ("ssh://ghp_hunter21234@example.com/x", LOGIN), ("ghp_hunter21234@example.com:x", LOGIN), ("https://example.com/x@ghp_hunter21234", LOGIN),
    ("https://github.com/you/x@", AFTER), ("https://github.com/you/x@-hunter2", AFTER), ("https://github.com/you/x@refs/heads/main", AFTER), ("git@github.com:you/x@v1^{}", AFTER), (f"https://github.com/you/x@{'x' * 101}", AFTER),
])
def test_an_address_add_doesnt_take_is_neither_visited_nor_repeated(shop, home, tmp_path, asked, asink, typed, said):  # noqa: F811
    program(tmp_path / "bin/git", f'touch "{home}/ran"')
    before = snapshot(shop)
    assert asink("add", typed) == (1, "", f"asink: {said}\n") and "hunter2" not in said and not (home / "ran").exists() and snapshot(shop) == before


@not_on_windows
@pytest.mark.parametrize("mark", [None, "CLAUDECODE"])
def test_add_contacts_nothing_unless_a_person_runs_it(shop, home, tmp_path, asked, asink, monkeypatch, mark):  # noqa: F811
    program(tmp_path / "bin/git", f'touch "{home}/ran"')
    if mark:
        monkeypatch.setenv(mark, "1")
    else:
        monkeypatch.setattr(packages, "by_hand", lambda: False)
    do = "CLAUDECODE is set here, as an AI tool sets it for the commands it runs. Run this yourself, in a terminal of your own" if mark else "Run this in one"
    before = snapshot(shop)
    for typed, again in [
        ([LINK], LINK), ([f"{LINK}@v1.0.0", "--name", "mine"], f"--name mine {LINK}@v1.0.0"), (["git@GitHub.com:you/a+b%20c.git@x@y"], "git@github.com:you/a+b%20c.git@x@y"), ([f"{LINK}?tab=$(x)"], LINK),
    ]:
        assert asink("add", *typed) == (1, "", f"asink: nothing changed, since asink add asks you first, in a terminal. {do}:\n asink add {again}\n")
    assert asink("add", LINK, "--name", "x;y")[2] == "asink: the package's name can't be \"x;y\": a name is lowercase letters, digits and hyphens. Give it one with --name.\n"
    assert not (home / "ran").exists() and snapshot(shop) == before


def test_links_dont_work_on_windows_yet(shop, home, tmp_path, asked, asink, monkeypatch):  # noqa: F811
    program(tmp_path / "bin/git", f'touch "{home}/ran"')
    monkeypatch.setattr(packages, "LINKS_WORK", False)
    for words, command in [(["add", LINK], "asink add"), (["add", "https://me:hunter2@example.com/x"], "asink add"), (["add", "--global", LINK], "asink add --global")]:
        make(home)
        assert asink(*words) == (1, "", f"asink: links don't work on Windows yet. Clone the repository with git, then add its folder: {command} ..\\my-agents\n")
    assert not (home / "ran").exists()


@not_on_windows
def test_add_tries_once_more_with_git_at_the_end(server, dev, asked, asink):  # noqa: F811
    # As GitLab sends an address without it to the one with it.
    server.answers["mine"] = server.answers["gone"] = lambda answer: answer.reply(301, b"", ("Location", answer.path.replace("mine", "mine.git")), ("Content-Length", 0))
    shared(server, about="", name="mine.git")
    address = server.address.replace("my-agents", "mine")
    code, out, _ = asink("add", f"{address}@main")
    assert code == 0 and out.startswith(f"Reading {address}\nReading {address}.git\nmine, from {address}.git, branch main at ")
    assert (dev / "shop/.asink/agents.toml").read_text() == f'\n[packages.mine]\nrev = "main"\ngit = "{address}.git"\n' and check(dev / "shop") == []
    before = snapshot(dev)
    address = server.address.replace("my-agents", "gone")
    assert asink("add", address) == (1, f"Reading {address}\nReading {address}.git\n", (
        f"asink: can't read {address}.git\n  Git or the server said: repository '{address}.git/' not found\n  {OFFLINE}\n  git -C / ls-remote {address}.git\n"))
    server.seen.clear()
    server.answers["mine.git"] = server.answers["mine"]  # one that already has it isn't tried again
    assert asink("add", server.address.replace("my-agents", "mine.git"))[0] == 1 and len(server.seen) == 1 and snapshot(dev) == before


@not_on_windows
def test_add_says_why_it_cant_read_a_repository(server, shop, asked, asink, monkeypatch):  # noqa: F811
    monkeypatch.setenv("COLUMNS", "60")
    server.login = "x"
    before = snapshot(shop)
    code, out, err = asink("add", server.address)
    assert (code, out) == (1, f"Reading {server.address}\n") and snapshot(shop) == before
    # Each row starts with spaces, so it can't pass for a line of asink's, and the command is in one piece.
    assert err.startswith(f"asink: can't read {server.address}\n  Git or the server said: ") and err.endswith(f"\n  git -C / ls-remote {server.address}\n") and len(err.splitlines()) > 5
    assert all(row.startswith("  ") and len(row) < 60 for row in err.splitlines()[1:-1])
    assert [len(row) for row in packages._rows("  ", "x" * 60)] == [59, 5]


@not_on_windows
@pytest.mark.parametrize("files, said", [
    ({"README.md": b"x"}, "{address} has no agents.toml, and no .asink/agents.toml, so it isn't a package, or a project that uses asink."),
    ({"agents.toml": AGENTS, ".asink/agents.toml": AGENTS}, "{address} has both agents.toml and .asink/agents.toml, and a link can't say which one you mean. Clone the repository, and add the folder you want."),
    ({"agents.toml": b"[mcp.x]\ncommand = 'x'\n"}, "agents.toml in {address}: has [mcp]. A package can't bring MCP servers, hooks or permissions. Take it out first."),
    ({"agents.toml": b""}, "agents.toml in {address}: has no agents of its own."),
    ({"agents.toml": b"[agents.x]\nmcp = ['ghp_abcdefgh1234']\n"}, "agents.toml in {address}: [agents.x]: mcp has what looks like a key where a server's name goes."),
    ({"agents.toml": AGENTS, "config.toml": b"[package]\ndescription = 'ghp_abcdefgh1234'\n"}, "config.toml in {address}: [package]: description has what may be a key, which asink won't show or copy. Take it out."),
    ({"agents.toml": AGENTS.replace(b"Write tests", b"Use ghp_abcdefgh1234")}, "agents.toml in {address}: [agents.tester]: has what may be a key, which asink won't show or copy. Take it out."),
])
def test_a_repository_that_isnt_a_package(server, shop, asked, asink, files, said):  # noqa: F811
    commit(server.root / "my-agents", files)
    before = snapshot(shop)
    code, _, err = asink("add", server.address)
    assert code == 1 and err.splitlines()[0].startswith(f"asink: {said.format(address=server.address)}") and "ghp_" not in err and snapshot(shop) == before


@not_on_windows
@pytest.mark.parametrize("name, text, row", [
    ("agents.toml", "[agents.claude]\ncmd = 'claude'\n", "The first of its 3 problems: [agents.claude]: unknown field 'cmd'."),
    ("agents.toml", "".join(f"[agents.a{number}]\ncmd = 'x'\n" for number in range(7)), "The first of over 20 problems: [agents.a0]: unknown field 'cmd'."),
    ("agents.toml", "".join(f"[agents.a{number}]\ndescription = 'x'\n" for number in range(20)), "The first of its 20 problems: [agents.a0]: needs instructions"),
    (".asink/agents.toml", "[agents.x]\ndescription = 'x'\n", "The problem: [agents.x]: needs instructions"),
    ("agents.toml", REVIEWER.replace("description", "desciption"), "The problem: [agents.reviewer]: unknown field 'desciption'. Did you mean description?"),
    ("agents.toml", REVIEWER.replace("readonly = true", 'can = ["bash"]'), 'The problem: [agents.reviewer]: can has "bash".'),
    ("agents.toml", "[[servers]]\nname = 'x'\n", "The problem: unknown section 'servers'."),
    ("agents.toml", "agents:\n  - x\n", "The problem: line 1 isn't valid TOML. Check its quotes and brackets. Expected '=' after a key in a key/value pair (at line 1, column 7)"),
    ("agents.toml", f"{REVIEWER}'x\\nasink: The words. The fields are' = 1\n", 'The problem: [agents.reviewer]: unknown field "x\\\\nasink: The words. The fields are".'),
    ("agents.toml", REVIEWER.replace("reviewer", "x" * 65), f"The problem: [agents.{'x' * 65}]: its name has over 64 characters. Shorten it."),
    ("config.toml", "[package]\nname = 1\n", "The problem: [package]: name must be text"),
    ("config.toml", "model = 'x'\n", "The problem: unknown setting 'model'."),
])
def test_a_file_that_asink_cant_use_is_one_error(server, shop, asked, asink, name, text, row):  # noqa: F811
    # It's often another tool's, and seldom yours, so you don't get a list of what to fix in it.
    commit(server.root / "my-agents", {"agents.toml": AGENTS} | {name: text.encode()} if name != ".asink/agents.toml" else {name: text.encode()})
    said = f"asink: {name} in {server.address} isn't one that asink can use. It may be another tool's, or need a newer asink.\n  {row}\n"
    assert asink("add", server.address) == (1, f"Reading {server.address}\n", said)
    linked(shop, server.address)
    assert asink("update") == (1, f"Reading {server.address}\n", said + NOTHING)


@not_on_windows
def test_a_package_from_a_link_is_named_by_itself_or_its_address(server, dev, asked, asink):  # noqa: F811
    shared(server, REVIEWER, about="", name="Mine.git")
    address = server.address.replace("my-agents", "Mine.git")
    assert "the package's name can't be \"Mine\"" in asink("add", address)[2]
    assert asink("add", address, "--name", "mine")[0] == 0 and [*source.read_lock(dev / "shop")] == ["mine"]


@not_on_windows
def test_links_that_two_branches_added_are_both_there_after_a_merge(server, dev, asked, asink):  # noqa: F811
    # With the same version and the same choice of agents, only the address differs, so it's the last line of each section.
    root = dev / "shop"
    for name, agent in (("api", REVIEWER), ("docs", TESTER)):
        shared(server, agent.replace("[agents.", f"[agents.{name}-"), PLANNER, about="", name=name)
        git_at(server.root / name, "tag", "v1.0.0")
    git_at(root, "init", "-q", "-b", "main"), git_at(root, "add", "-A"), git_at(root, "commit", "-qm", "x")
    asked["choose"] = ["api-reviewer", "docs-tester"]
    for name in ("api", "docs"):
        git_at(root, "checkout", "-qb", name, "main")
        assert asink("add", server.address.replace("my-agents", name) + "@v1.0.0")[0] == 0
        git_at(root, "add", "-A"), git_at(root, "commit", "-qm", "x")
    with pytest.raises(subprocess.CalledProcessError):
        git_at(root, "merge", "-q", "api")
    for rel in (".asink/agents.toml", LOCK):
        write(root / rel, re.sub(r"(?m)^(<<<<<<<|=======|>>>>>>>).*\n", "", (root / rel).read_text()))
    assert asink("sync")[0] == 0 and check(root) == [] and [package.origin.rev for package in source.read_packages(root)] == ["v1.0.0"] * 2


@pytest.mark.parametrize("kinds", [("folder", "folder"), *(pytest.param(kinds, marks=not_on_windows) for kinds in [("folder", "link"), ("link", "folder"), ("link", "link")])], ids="-".join)
def test_the_same_choice_in_two_branches_is_there_twice_after_a_merge(request, dev, asked, asink, kinds):  # noqa: F811
    # Of two sections that end with the same line, git keeps it once. Without it, one package would count as if you had chosen all of its agents.
    root, typed = dev / "shop", {}
    git_at(root, "init", "-q", "-b", "main"), git_at(root, "add", "-A"), git_at(root, "commit", "-qm", "x")
    asked["choose"] = ["reviewer"]
    for name, kind in zip(("api", "docs"), kinds):
        agents = [REVIEWER.replace("Reviews code", f"Reviews the {name}"), TESTER]
        if kind == "link":
            server = request.getfixturevalue("server")
            shared(server, *agents, about="", name=name)
            git_at(server.root / name, "tag", "v1.0.0")
            typed[name] = f"{server.address.replace('my-agents', name)}@v1.0.0"
        else:
            write(dev / name / "agents.toml", "\n".join(agents))
            typed[name] = f"../{name}"
        git_at(root, "checkout", "-qb", name, "main")
        assert asink("add", typed[name])[0] == 0
        git_at(root, "add", "-A"), git_at(root, "commit", "-qm", "x")
    with pytest.raises(subprocess.CalledProcessError):
        git_at(root, "merge", "-q", "api")
    write(root / ".asink/agents.toml", re.sub(r"(?m)^(<<<<<<<|=======|>>>>>>>).*\n", "", (root / ".asink/agents.toml").read_text()))
    assert {package.name: (str(package.origin), package.agents) for package in source.read_packages(root)} == {name: (origin, ("reviewer",)) for name, origin in typed.items()}


# asink update: packages.py.


BETTER = REVIEWER.replace("List the worst first.", "List the worst first, each with its file and line.")
NOTHING = "Nothing changed. Fix this, then run asink update again.\n"


def from_link(server, root, rev="", locked=None, git=""):
    """The project with the package as it is now in the server's repository, synced, and its commit."""
    one = shared(server)
    linked(root, git or server.address, rev, locked, commit=one)
    sync(root)
    return one


@not_on_windows
def test_update_brings_what_is_new_in_a_repository(server, shop, asked, asink):  # noqa: F811
    address = server.address
    old = from_link(server, shop)
    assert asink("update") == (0, f"Reading {address}\nmy-agents 1.0.0: nothing new.\n", "") and asked["question"] is None
    new = shared(server, BETTER, TESTER, about=ABOUT.replace("1.0.0", "1.1.0"))
    code, out, err = asink("update")
    assert (code, err) == (0, "") and out == f"""Reading {address}
my-agents 1.0.0 -> 1.1.0, from {address} at {new[:12]}
== reviewer
 Review the changes for bugs and missing tests.
-List the worst first.
+List the worst first, each with its file and line.
 \'\'\'
== Summary
CHANGED      reviewer  instructions
copied  {TEXT}
updated {LOCK}
wrote .claude/agents/reviewer.md
wrote .gemini/agents/reviewer.md
"""
    assert asked["question"] == "Copy 1 changed agent into files you commit?" and check(shop) == []
    assert source.read_lock(shop)["my-agents"] == Locked(Origin("", address), "1.1.0", source.text_sum(f"{BETTER}\n{TESTER}"), new) and old != new
    # A commit that changes nothing in the package's agents isn't worth a question. The lock keeps the one the text came from.
    commit(server.root / "my-agents", {"agents.toml": f"{BETTER}\n{TESTER}".encode(), "config.toml": ABOUT.replace("1.0.0", "1.1.0").encode(), "README.md": b"x"})
    before = snapshot(shop)
    assert asink("update", "my-agents") == (0, f"Reading {address}\nmy-agents 1.1.0: nothing new.\n", "") and snapshot(shop) == before


@not_on_windows
def test_update_stays_at_a_tag_and_a_commit_but_not_at_a_branch(server, shop, asked, asink):  # noqa: F811
    one = shared(server)
    git_at(server.root / "my-agents", "tag", "--annotate", "-m", "x", "v1.0.0")
    git_at(server.root / "my-agents", "branch", "v1")
    git_at(server.root / "my-agents", "checkout", "-q", "--detach")
    shared(server, BETTER, TESTER)
    for rev, locked, stays in [
        ("v1.0.0", "refs/tags/v1.0.0", " It stays at v1.0.0. For another version, change its rev in .asink/agents.toml, then run asink update."),
        (one, one, f" It stays at {one[:12]}. For another version, change its rev in .asink/agents.toml, then run asink update."), ("v1", "refs/heads/v1", ""),
    ]:
        linked(shop, server.address, rev, locked, commit=one)
        assert asink("update") == (0, f"Reading {server.address}\nmy-agents 1.0.0: nothing new.{stays}\n", "")


@not_on_windows
def test_update_goes_to_another_version_once_you_change_rev(server, shop, asked, asink):  # noqa: F811
    from_link(server, shop, "v1.0.0")
    git_at(server.root / "my-agents", "tag", "v1.0.0")
    new = shared(server, BETTER, TESTER, about=ABOUT.replace("1.0.0", "1.1.0"))
    git_at(server.root / "my-agents", "tag", "v1.1.0")
    swap(shop / ".asink/agents.toml", "v1.0.0", "v1.1.0")
    code, out, _ = asink("update")
    assert code == 0 and "MOVED" not in out and out.startswith(
        f"my-agents: NEW SOURCE: {server.address}@v1.0.0 -> {server.address}@v1.1.0\nReading {server.address}\nmy-agents 1.0.0 -> 1.1.0, from {server.address}, tag v1.1.0 at {new[:12]}\n== reviewer\n")
    entry = source.read_lock(shop)["my-agents"]
    assert (entry.origin.rev, entry.commit, entry.version) == ("refs/tags/v1.1.0", new, "1.1.0") and check(shop) == []


@not_on_windows
def test_a_tag_that_moved_is_said_first_and_last(server, shop, asked, asink):  # noqa: F811
    old = from_link(server, shop, "v1.0.0")
    git_at(server.root / "my-agents", "tag", "v1.0.0")
    new = shared(server, BETTER, TESTER)
    git_at(server.root / "my-agents", "tag", "--force", "v1.0.0")
    asked["answer"] = False
    code, out, _ = asink("update")
    assert code == 0 and out.startswith(f"""Reading {server.address}
my-agents: v1.0.0 MOVED, or someone changed the lock here. A version isn't meant to change, so find out why before you say yes.
  It was at {old}
  Now it's at {new}
my-agents 1.0.0, from {server.address} at {new[:12]}
== reviewer
""")
    assert rows(out)[0] == "MOVED        my-agents  v1.0.0, or the lock was changed. Find out why first."
    assert rows(out)[1].startswith("SAME VERSION my-agents  1.0.0") and asked["question"] == "Copy 1 changed agent into files you commit?" and check(shop) == []
    asked["answer"] = True
    assert asink("update")[0] == 0 and source.read_lock(shop)["my-agents"].commit == new and "MOVED" not in asink("update")[1]


@not_on_windows
def test_a_lock_with_another_commit_isnt_only_a_tag_that_moved(server, shop, asked, asink):  # noqa: F811
    # The text, its hash and the commit were all changed here. asink can't tell that from a tag that moved, so it names both.
    one = from_link(server, shop, "v1.0.0")
    git_at(server.root / "my-agents", "tag", "v1.0.0")
    text = f"{BETTER}\n{TESTER}"
    write(shop / TEXT, text)
    write(shop / LOCK, source.lock_text({"my-agents": source.replace(source.read_lock(shop)["my-agents"], sum=source.text_sum(text), commit="1" * 40)}))
    sync(shop)
    code, out, _ = asink("update")
    assert code == 0 and f"my-agents: v1.0.0 MOVED, or someone changed the lock here. A version isn't meant to change, so find out why before you say yes.\n  It was at {'1' * 40}\n  Now it's at {one}\n" in out
    assert (shop / TEXT).read_text() == f"{REVIEWER}\n{TESTER}"


@not_on_windows
def test_a_tag_that_moved_with_the_same_agents_can_be_settled(server, shop, asked, asink):  # noqa: F811
    old = from_link(server, shop, "v1.0.0")
    git_at(server.root / "my-agents", "commit", "--quiet", "--allow-empty", "-m", "y")
    git_at(server.root / "my-agents", "tag", "--annotate", "-m", "x", "v1.0.0")
    before, new = snapshot(shop), git_at(server.root / "my-agents", "rev-parse", "HEAD")
    said = f"""Reading {server.address}
my-agents: v1.0.0 MOVED, or someone changed the lock here. A version isn't meant to change, so find out why before you say yes.
  It was at {old}
  Now it's at {new}
my-agents 1.0.0, from {server.address} at {new[:12]}
== Summary
MOVED        my-agents  v1.0.0, or the lock was changed. Find out why first.
"""
    asked["answer"] = False
    assert asink("update") == (0, f"{said}Nothing changed.\n", "") and asked["question"] == f"The agents are the same. Update {LOCK}?" and snapshot(shop) == before
    asked["answer"] = True
    assert asink("update") == (0, f"{said}updated {LOCK}\n", "") and check(shop) == []
    assert asink("update") == (0, f"Reading {server.address}\nmy-agents 1.0.0: nothing new. It stays at v1.0.0. For another version, change its rev in .asink/agents.toml, then run asink update.\n", "")


@not_on_windows
def test_a_tag_that_is_a_branch_now_is_gone(server, shop, asked, asink):  # noqa: F811
    from_link(server, shop, "v1.0.0")
    git_at(server.root / "my-agents", "branch", "v1.0.0")
    before = snapshot(shop)
    assert asink("update") == (1, f"Reading {server.address}\n", f"asink: my-agents: v1.0.0 isn't a tag there any more. Set rev to another version, then run asink update.\n{NOTHING}")
    assert snapshot(shop) == before and check(shop) == []


@not_on_windows
def test_text_and_lock_that_were_changed_together_are_found(server, shop, asked, asink):  # noqa: F811
    one = from_link(server, shop)
    entry = source.read_lock(shop)["my-agents"]
    for text in (f"{BETTER}\n{TESTER}", f"{REVIEWER}\n{TESTER}\n{PLANNER}"):  # one that isn't there at all, too
        write(shop / TEXT, text)
        write(shop / LOCK, source.lock_text({"my-agents": source.replace(entry, sum=source.text_sum(text))}))
        sync(shop)
        assert check(shop) == []
        code, out, _ = asink("update")
        assert code == 0 and out.startswith(
            f"Reading {server.address}\nmy-agents: still at {one[:12]}, but the text in this project isn't what's there. Someone changed it here.\nmy-agents 1.0.0, from {server.address} at {one[:12]}\n== ")
        assert "SAME VERSION" not in out and rows(out) == ["CHANGED      reviewer  instructions" if text.startswith(BETTER) else "GONE         planner"]
        assert (shop / TEXT).read_text() == f"{REVIEWER}\n{TESTER}" and check(shop) == []
    # Also if the version you want was changed with them, to one that's the same commit.
    git_at(server.root / "my-agents", "tag", "v1.0.0")
    write(shop / TEXT, text)
    write(shop / LOCK, source.lock_text({"my-agents": source.replace(entry, sum=source.text_sum(text))}))
    swap(shop / ".asink/agents.toml", "git =", 'rev = "v1.0.0"\ngit =')
    assert f"\nmy-agents: still at {one[:12]}, but the text in this project isn't what's there. Someone changed it here.\nmy-agents 1.0.0, from {server.address}, tag v1.0.0 at " in asink("update")[1]


@not_on_windows
def test_choosing_other_agents_from_a_link_isnt_a_change_by_someone(server, shop, asked, asink):  # noqa: F811
    one = from_link(server, shop)
    swap(shop / ".asink/agents.toml", "git =", 'agents = ["tester"]\ngit =')
    code, out, _ = asink("update")
    assert code == 0 and "Someone changed it" not in out and rows(out) == ["Not chosen here: reviewer", "GONE         reviewer"] and source.read_lock(shop)["my-agents"].commit == one
    swap(shop / ".asink/agents.toml", '["tester"]', '["reviewer"]')
    code, out, _ = asink("update")
    assert code == 0 and "Someone changed it" not in out and "SAME VERSION" not in out and [row.split()[0] for row in rows(out)] == ["Not", "GONE", "NEW"] and check(shop) == []


@not_on_windows
def test_one_repository_that_cant_be_read_doesnt_stop_the_others(server, dev, shop, asked, asink):  # noqa: F811
    gone, more = (server.address.replace("my-agents", name) for name in ("gone", "more"))
    linked(shop, gone)
    shared(server, PLANNER, about="", name="more")
    add_to(shop / ".asink/agents.toml", f'\n[packages.more]\ngit = "{more}"\n\n[packages.near]\npath = "../near"\n')
    write(dev / "near/agents.toml", QA)
    code, out, err = asink("update")
    assert code == 1 and err == (
        f"asink: my-agents: can't read {gone}, so it stays as it is. The agents copied from it still work.\n  Git or the server said: repository '{gone}/' not found\n  {OFFLINE}\n  git -C / ls-remote {gone}\n")
    assert [line for line in out.splitlines() if line.startswith("Reading")] == [f"Reading {gone}", f"Reading {more}"] and [row.split()[:2] for row in rows(out)] == [["NEW", "planner"], ["NEW", "demo-qa"]]
    assert check(shop) == [] and {*source.read_lock(shop)} == {"my-agents", "more", "near"}
    # With nothing else to change, that's all.
    code, out, err = asink("update")
    assert code == 1 and out.endswith("more: nothing new.\nnear: nothing new.\n") and err.count("\n") == 4


@not_on_windows
@pytest.mark.parametrize("rev, edit", [("v9", lambda root: None), ("", lambda root: (root / TEXT).unlink())])
def test_a_package_that_has_to_change_but_cant_stops_update_right_there(server, dev, shop, asked, asink, rev, edit):  # noqa: F811
    # Otherwise the last error would tell you to run what just failed.
    from_link(server, shop)
    edit(shop)
    commit(server.root / "my-agents", {"agents.toml": AGENTS if rev else b"[agents.x]\n"})
    write(shop / ".asink/agents.toml", f'[packages.my-agents]\n{f"""rev = "{rev}"\n""" if rev else ""}git = "{server.address}"\n\n[packages.near]\npath = "../near"\n')
    write(dev / "near/agents.toml", PLANNER)
    before = snapshot(shop)
    code, out, err = asink("update")
    said = f"my-agents: {server.address} has no tag or branch v9." if rev else (
        f"agents.toml in {server.address} isn't one that asink can use. It may be another tool's, or need a newer asink.\n  The first of its 2 problems: [agents.x]: needs description")
    assert (code, err) == (1, f"asink: {said}\n{NOTHING}") and "near" not in out and "==" not in out  # nor is the other one's text shown
    assert asked["question"] is None and snapshot(shop) == before


@not_on_windows
@pytest.mark.parametrize("edit, so", [
    (lambda root: swap(root / ".asink/agents.toml", 'git = "https', 'rev = "v2"\ngit = "https'), "nothing was copied from it. Run asink update again once asink can read it, or put its source back to {address}."),
    (lambda root: (root / LOCK).unlink() or (root / TEXT).unlink(), (
        "nothing was copied from it. If it was copied before, put .asink/agent-packages/ back with git. "
        "If not, run asink update again once asink can read it, or delete [packages.my-agents] and each section with from for it.")),
    (lambda root: (root / TEXT).unlink(), f"asink can't copy it again. Put {TEXT} back with git, or run asink update again once asink can read it."),
    (lambda root: (root / LOCK).unlink(), f"asink can't copy it again. Put {LOCK} back with git, or run asink update again once asink can read it."),
])
def test_a_repository_that_cant_be_read_when_it_has_to_be(server, shop, asked, asink, edit, so):  # noqa: F811
    address = server.address.replace("my-agents", "gone")
    linked(shop, address)
    edit(shop)
    before = snapshot(shop)
    code, out, err = asink("update")
    assert code == 1 and err == (
        f"asink: my-agents: can't read {address}, so {so.format(address=address)}\n  Git or the server said: repository '{address}/' not found\n  {OFFLINE}\n  git -C / ls-remote {address}\n{NOTHING}")
    assert out == ("" if "its source" not in so else f"my-agents: NEW SOURCE: {address} -> {address}@v2\n") + f"Reading {address}\n" and snapshot(shop) == before


@not_on_windows
def test_update_goes_from_a_folder_to_a_link_and_back(server, dev, shop, asked, asink):  # noqa: F811
    one, address = shared(server), server.address
    git_at(server.root / "my-agents", "branch", "v1.0.0")
    copied(shop)
    sync(shop)
    origins, fork = ["../my-agents", address, f"{address}@v1.0.0", f"{address}@{one}", "../my-agents"], "asink can't tell whether that commit is in this repository or in someone's copy of it. Use it only if its author gave you that id.\n"
    lines = ['path = "../my-agents"\n', f'git = "{address}"\n', f'rev = "v1.0.0"\ngit = "{address}"\n', f'rev = "{one}"\ngit = "{address}"\n', 'path = "../my-agents"\n']
    titles = [f"{address} at {one[:12]}\n", f"{address}, branch v1.0.0 at {one[:12]}\n", f"{address} at {one[:12]}\n{fork}", "~/dev/my-agents/agents.toml\n"]
    for number, title in enumerate(titles):
        swap(shop / ".asink/agents.toml", lines[number], lines[number + 1])
        assert "its agents were copied from" in error_of(sync, shop)
        reading = "" if number == 3 else f"Reading {address}\n"
        assert asink("update") == (0, f"my-agents: NEW SOURCE: {origins[number]} -> {origins[number + 1]}\n{reading}my-agents 1.0.0, from {title}updated {LOCK}\n", "")
        assert asked["question"] == f"The agents are the same. Update {LOCK}?" and sync(shop) == [] and check(shop) == []
    assert (shop / LOCK).read_text() == source.lock_text({"my-agents": Locked(Origin("../my-agents"), "1.0.0", source.text_sum((shop / TEXT).read_text()))})
    shutil.rmtree(dev / "my-agents")
    write(shop / LOCK, source.lock_text({"my-agents": source.replace(source.read_lock(shop)["my-agents"], origin=Origin("", address), commit=one)}))
    assert asink("update")[1].endswith(f"\nmy-agents: ../my-agents isn't on this computer, so nothing was copied from it. Put the folder there, or put its source back to {address}.\n")


@not_on_windows
def test_a_section_with_a_link_that_you_write_yourself_is_finished_by_update(server, shop, asked, asink):  # noqa: F811
    one = shared(server)
    write(shop / ".asink/agents.toml", f'[packages.mine]\ngit = "{server.address}"\nrev = "main"\n')
    assert "haven't been copied yet. Run asink update." in error_of(sync, shop)
    code, out, _ = asink("update")
    assert code == 0 and out.startswith(f"Reading {server.address}\nmine 1.0.0, from {server.address}, branch main at {one[:12]}\n.asink/agent-packages/mine/agents.toml isn't there yet, so all of it is new.\n")
    assert check(shop) == [] and source.read_lock(shop)["mine"].origin.rev == "refs/heads/main"


@not_on_windows
@pytest.mark.parametrize("mark", [None, "CLAUDECODE"])
def test_update_contacts_nothing_unless_a_person_runs_it(dev, shop, home, tmp_path, asked, asink, monkeypatch, mark):  # noqa: F811
    program(tmp_path / "bin/git", f'touch "{home}/ran"')
    if mark:
        monkeypatch.setenv(mark, "1")
    else:
        monkeypatch.setattr(packages, "by_hand", lambda: False)
    linked(shop, "https://git.example.com/x", rev="v1.0.0")  # which is new on this computer
    swap(shop / ".asink/agents.toml", "v1.0.0", "v2.0.0")
    unread = "my-agents: not read, since asink visits a repository only when you run it yourself, in a terminal.\n"
    before = snapshot(shop)
    code, out, err = asink("update")
    assert (code, out) == (1, unread) and err.startswith("asink: nothing changed, since asink update asks you first, in a terminal.") and err.endswith(":\n asink update\n") and asked["hosts"] == []
    # It still shows what changed in folders.
    write(dev / "near/agents.toml", PLANNER)
    add_to(shop / ".asink/agents.toml", '\n[packages.near]\npath = "../near"\n')
    before = snapshot(shop)
    code, out, err = asink("update")
    assert code == 1 and out.startswith(f"{unread}near, from ~/dev/near/agents.toml\n") and rows(out) == ["NEW          planner  can only read"] and err.endswith(":\n asink update\n")
    assert not (home / "ran").exists() and snapshot(shop) == before


def test_update_leaves_links_as_they_are_on_windows(dev, shop, home, tmp_path, asked, asink, monkeypatch):  # noqa: F811
    program(tmp_path / "bin/git", f'touch "{home}/ran"')
    monkeypatch.setattr(packages, "LINKS_WORK", False)
    address = "https://git.example.com/x"  # which is new on this computer
    linked(shop, address)
    write(dev / "near/agents.toml", PLANNER)
    add_to(shop / ".asink/agents.toml", '\n[packages.near]\npath = "../near"\n')
    said = "my-agents: asink can't read links on Windows yet, so update it on a Mac or Linux. The agents copied from it still work.\n"
    code, out, err = asink("update")
    assert (code, err) == (1, "") and out.startswith(said) and rows(out) == ["NEW          planner  can only read"] and check(shop) == []
    swap(shop / ".asink/agents.toml", "git =", 'rev = "v2"\ngit =')
    assert asink("update") == (1, (
        f"my-agents: NEW SOURCE: {address} -> {address}@v2\nmy-agents: asink can't read links on Windows yet, so nothing was copied from it. "
        f"Run asink update on a Mac or Linux, or put its source back to {address}.\n"), NOTHING)
    assert not (home / "ran").exists() and asked["hosts"] == []


@not_on_windows
def test_what_every_link_needs_is_said_once(server, shop, asked, asink, monkeypatch, tmp_path):  # noqa: F811
    linked(shop, server.address)
    add_to(shop / ".asink/agents.toml", f'\n[packages.more]\ngit = "{server.address}"\n')
    path = os.environ["PATH"]
    monkeypatch.setenv("PATH", str(tmp_path / "temp"))
    assert asink("update") == (1, "", f"asink: links need git, and it isn't installed. See https://git-scm.com.\n{NOTHING}")
    monkeypatch.setenv("PATH", path)
    monkeypatch.setattr(links, "MOST_SECONDS", 0)  # but this is each one's own
    program(tmp_path / "bin/git", "exec sleep 5")
    err = asink("update")[2]
    assert err == "".join(f"asink: {name}: reading {server.address} took over 0 seconds, so asink stopped it\n" for name in ("my-agents", "more")) + NOTHING


@not_on_windows
def test_your_own_variables_that_asink_doesnt_use_are_said_once(shop, home, asked, asink, monkeypatch):  # noqa: F811
    address, line = "git@example.com:my-agents.git", "asink doesn't use GIT_SSH_COMMAND. If you set it yourself, put its value in core.sshCommand in your git settings.\n"
    monkeypatch.setenv("GIT_SSH_COMMAND", f'touch "{home}/ran"; ssh')
    assert asink("add", address)[1] == f"{line}Reading {address}\n"
    monkeypatch.setenv("GIT_SSH", "x")
    assert asink("add", address)[1] == f"{line}{line.replace('_COMMAND', '')}Reading {address}\n"
    monkeypatch.delenv("GIT_SSH")
    linked(shop, address)
    more = f'\n[packages.more]\ngit = "{address}"\n'
    add_to(shop / ".asink/agents.toml", more)
    out = asink("update")[1]
    assert out.startswith(f"{line}Reading {address}\n") and out.count("asink doesn't use") == 1 and out.count("Reading ") == 2
    # Not for an https address, nor for a package from a folder, which starts no git.
    swap(shop / ".asink/agents.toml", more, "")
    swap(shop / ".asink/agents.toml", address, "https://localhost:1/my-agents")
    assert "asink doesn't use" not in asink("update")[1]
    swap(shop / ".asink/agents.toml", 'git = "https://localhost:1/my-agents"', 'path = "../near"')
    monkeypatch.setenv("XDG_CONFIG_HOME", "x")
    assert "asink doesn't use" not in asink("update")[1] and not (home / "ran").exists()


@not_on_windows
def test_a_certificate_in_the_project_vouches_for_nobody(server, shop, asked, asink, monkeypatch, certificate):  # noqa: F811
    from_link(server, shop)
    shutil.copy(certificate, shop / "certificate.pem")
    monkeypatch.setenv("GIT_SSL_CAINFO", str(shop / "certificate.pem"))
    code, out, err = asink("update")
    assert code == 1 and out == f"asink doesn't use GIT_SSL_CAINFO, since it's in ~/dev/shop, a clone.\nReading {server.address}\n" and "certificate" in err and server.seen == []


@not_on_windows
def test_an_older_version_in_a_repository_isnt_for_you_to_bring_up_to_date(server, shop, asked, asink):  # noqa: F811
    from_link(server, shop)
    swap(shop / LOCK, 'version = "1.0.0"', 'version = "1.1.0"')
    write(shop / ".asink/agents.toml", (shop / ".asink/agents.toml").read_text().replace("git =", 'agents = ["reviewer", "planner"]\ngit ='))
    assert f"asink: {server.address} has my-agents 1.0.0, which is older than the 1.1.0 here. If you do want the older one, here's what to fix first:\n" in asink("update")[2]


@not_on_windows
@pytest.mark.parametrize("words", [["update"], ["add", "{address}"]])
def test_ctrl_c_during_a_visit_stops_the_whole_command(server, shop, home, words):  # noqa: F811
    over = threading.Event()

    def answer(_):
        write(home / "started", "1\n")
        over.wait(40)

    server.answers["my-agents"] = answer
    if words == ["update"]:
        linked(shop, server.address)
        add_to(shop / ".asink/agents.toml", f'\n[packages.more]\ngit = "{server.address}"\n')
    before = snapshot(shop)
    ours, its = os.openpty()
    program = [sys.executable, "-c", f"import sys; {ACCOUNT}; from asink import cli; sys.exit(cli.main())", *(word.format(address=server.address) for word in words)]
    process = subprocess.Popen([sys.executable, "-c", f"import os; os.login_tty({its}); os.execv({sys.executable!r}, {program!r})"], pass_fds=[its])
    os.close(its)
    started(home)
    first = os.read(ours, 10_000)  # or the key throws it away
    os.write(ours, b"\x03")
    try:
        said, code = ended(process, ours)
    finally:
        over.set()
    assert code == 130 and (first + said).replace(b"\r", b"").decode().replace("^C", "") == f"Reading {server.address}\n\nCancelled. Nothing changed.\n"  # after what the terminal shows for the key
    assert len(server.seen) == 1 and left_running(server) == [] and snapshot(shop) == before


# Which servers asink visits.


@pytest.mark.parametrize("address, host", [
    (LINK, "https://github.com"), ("https://github.com:443/a/b", "https://github.com"), ("https://github.com:8443/a/b", "https://github.com:8443"), ("https://github.com:22/a/b", "https://github.com:22"),
    ("git@github.com:you/x", "ssh://github.com"), ("git@github.com:2222/x", "ssh://github.com"), ("ssh://git@github.com:22/a/b", "ssh://github.com"), ("ssh://github.com:2222/a/b", "ssh://github.com:2222"),
    ("ssh://me@192.168.1.20/80/b", "ssh://192.168.1.20"), ("https://GIT.Example.com/a", "https://git.example.com"),
])
def test_the_host_of_an_address(address, host):
    assert links.host_of(source.read_address(address)) == host


@not_on_windows
def test_asink_asks_about_each_new_host_once(shop, home):  # noqa: F811
    ours = [f"{start}{name}{end}" for name in ("github.com", "gitlab.com", "codeberg.org", "bitbucket.org") for start, end in (("https://", "/a/b"), ("https://", ":443/a/b"), ("git@", ":a/b"), ("ssh://git@", ":22/a/b"))]
    assert links.new_hosts(ours) == [] and not (home / ".local").exists()
    others = ["https://github.com:8443/a", "https://git.example.com/a", "https://git.example.com/b", "git@git.example.com:a", "https://git.example.com:8443/a", "https://github.com.example.com/a"]
    new = ["https://github.com:8443", "https://git.example.com", "ssh://git.example.com", "https://git.example.com:8443", "https://github.com.example.com"]
    assert links.new_hosts(ours + others) == new
    for number, host in enumerate(new):  # a yes is for one kind and one port
        links.keep([host])
        assert links.new_hosts(others) == new[number + 1:]
    record = home / ".local/state/asink/hosts.json"
    assert json.loads(record.read_text()) == {"version": 1, "hosts": sorted(new)} and record.stat().st_mode & 0o777 == 0o600 and record.parent.stat().st_mode & 0o777 == 0o700


@not_on_windows
def test_a_record_of_hosts_that_isnt_only_yours_counts_for_nothing(shop, home, tmp_path, monkeypatch):  # noqa: F811
    record, address, host = home / ".local/state/asink/hosts.json", "https://git.example.com/a", "https://git.example.com"
    links.keep([host])
    text = record.read_text()
    assert links.new_hosts([address]) == []
    for wrong in ("", "{", "[]", text.replace("1", "2"), text.replace('"hosts"', '"host"'), '{"version": 1, "hosts": "https://git.example.com"}', '{"version": 1, "hosts": ["https://git.example.com", 1]}', "[" * 100_000):
        record.write_text(wrong)
        assert links.new_hosts([address]) == [host], wrong[:80]
    record.write_text(text)
    for place in (record, record.parent):
        mode = place.stat().st_mode
        place.chmod(mode | 0o020)
        assert links.new_hosts([address]) == [host]
        place.chmod(mode)
    assert links.new_hosts([address]) == []
    # A link could lead to your dotfiles, which other people and other computers have.
    record.rename(tmp_path / "hosts.json")
    record.symlink_to(tmp_path / "hosts.json")
    assert links.new_hosts([address]) == [host]
    links.keep([host])
    assert links.new_hosts([address]) == [] and not record.is_symlink() and (tmp_path / "hosts.json").read_text() == text
    for folder in (record.parent, record.parent.parent):
        folder.rename(tmp_path / "elsewhere")
        folder.symlink_to(tmp_path / "elsewhere")
        assert links.new_hosts([address]) == [host]
        with pytest.raises(ValueError, match="is a link, or is in one"):
            links.keep([host])
        folder.unlink()
        (tmp_path / "elsewhere").rename(folder)
    assert links.new_hosts([address]) == []
    # Nor does one where HOME says your home folder is, if it isn't your account's.
    import pwd
    monkeypatch.setattr(links, "account_home", hooks.account_home)
    monkeypatch.setattr(pwd, "getpwuid", lambda user: SimpleNamespace(pw_dir=str(tmp_path)))
    assert links.new_hosts([address]) == [host]


def with_more(server, shop, kind="https", name="more"):
    """Another package in the project, on a host that's new on this computer."""
    text = PLANNER.replace("[agents.planner]", f"[agents.{name}]")
    shared(server, text, about="", name=name)
    address = f"https://127.0.0.1:{server.server_port}/{name}" if kind == "https" else f"git@git.example.com:{name}"
    section = f'\n[packages.{name}]\ngit = "{address}"\n'
    add_to(shop / ".asink/agents.toml", section)
    write(shop / f".asink/agent-packages/{name}/agents.toml", text)
    lock = source.read_lock(shop) | {name: Locked(Origin("", address), "", source.text_sum(text), COMMIT)}
    write(shop / LOCK, source.lock_text(lock))
    sync(shop)


@not_on_windows
def test_update_asks_before_it_visits_a_new_host(server, shop, home, asked, asink):  # noqa: F811
    record = home / ".local/state/asink/hosts.json"
    from_link(server, shop)
    with_more(server, shop)
    with_more(server, shop, "ssh", "third")
    known, port = record.read_text(), server.server_port
    shared(server, BETTER, TESTER)
    # A no visits none of the new ones. The rest goes on: here a host with a yes.
    asked["visit"] = lambda: bool(server.seen)
    code, out, err = asink("update")
    assert asked["hosts"] == [f".asink/agents.toml names hosts that are new on this computer: 127.0.0.1:{port}, git.example.com. Visit them, if you know whose they are?"]
    assert (code, err) == (1, "") and out.startswith(f"Reading {server.address}\nmy-agents 1.0.0, from") and "copied " in out and "Nothing changed" not in out
    for name in ("more", "third"):
        assert f"{name}: you said no to its host, so it stays as it is. The agents copied from it still work.\n" in out
    assert {path.split("/")[1] for path, _ in server.seen} == {"my-agents"} and record.read_text() == known and check(shop) == []
    # Ctrl+D is a no too, and Ctrl+C stops before any visit.
    seen, asked["visit"] = len(server.seen), EOFError
    assert asink("update", "more") == (1, "more: you said no to its host, so it stays as it is. The agents copied from it still work.\n", "") and len(asked["hosts"]) == 2
    asked["visit"] = None
    assert asink("update")[:2] == (130, "")
    assert len(server.seen) == seen and record.read_text() == known
    # A yes is kept, for this package's host only.
    asked["visit"] = True
    code, out, err = asink("update", "more")
    assert (code, err) == (0, "") and out.startswith(f"Reading https://127.0.0.1:{port}/more\n")
    assert asked["hosts"][-1] == f".asink/agents.toml names a host that's new on this computer: 127.0.0.1:{port}. Visit it, if you know whose it is?"
    assert json.loads(record.read_text())["hosts"] == sorted([links.host_of(server.address), f"https://127.0.0.1:{port}"])
    count = len(asked["hosts"])
    asink("update", "more")
    asink("update", "my-agents")
    assert len(asked["hosts"]) == count


@not_on_windows
def test_a_host_for_both_https_and_ssh_is_named_once(shop, home, asked):  # noqa: F811
    asked["visit"], both = False, ["https://git.example.com/a", "git@git.example.com:b"]
    assert packages._ask_about_hosts(shop, both) == set(both)
    assert asked["hosts"] == [".asink/agents.toml names a host that's new on this computer: git.example.com. Visit it, if you know whose it is?"]


@not_on_windows
def test_a_no_to_the_host_of_a_package_that_has_to_change_stops_update(server, shop, asked, asink):  # noqa: F811
    from_link(server, shop)
    new = f"https://127.0.0.1:{server.server_port}/my-agents"
    swap(shop / ".asink/agents.toml", server.address, new)
    asked["visit"], before = False, snapshot(shop)
    assert asink("update") == (1, (
        f"my-agents: NEW SOURCE: {server.address} -> {new}\nmy-agents: you said no to its host, so nothing was copied from it. "
        f"Run asink update again, and say yes, or put its source back to {server.address}.\n"), NOTHING)
    assert server.seen == [] and snapshot(shop) == before


@not_on_windows
def test_a_yes_that_cant_be_kept_is_for_this_time(server, shop, home, asked, asink):  # noqa: F811
    from_link(server, shop)
    with_more(server, shop)
    folder = home / ".local/state/asink"
    shutil.rmtree(folder)
    folder.symlink_to(home)
    out = asink("update", "my-agents")[1]
    assert out == "asink can't keep your yes, so it will ask again: ~/.local/state/asink is a link, or is in one, so asink won't keep your approval there. Make it a folder of its own.\n" \
                  f"Reading {server.address}\nmy-agents 1.0.0: nothing new.\n"
    assert not (home / "hosts.json").exists()


@not_on_windows
def test_add_asks_nothing_about_a_host_and_keeps_your_yes(server, shop, home, asked, asink):  # noqa: F811
    shared(server)
    record = home / ".local/state/asink/hosts.json"
    record.unlink()
    asked["answer"] = False
    assert asink("add", server.address)[1].endswith("Nothing changed.\n") and server.seen != [] and not record.exists()
    asked["answer"] = True
    assert asink("add", server.address)[0] == 0 and asink("update")[0] == 0 and asked["hosts"] == []
    assert json.loads(record.read_text()) == {"version": 1, "hosts": [links.host_of(server.address)]}


# Everything else in asink.


ONLY_ADD_AND_UPDATE = """
import sys
used = open(sys.argv.pop(1), "w", buffering=1)  # each line at once, since asink hook ends without a last one
sys.addaudithook(lambda event, given: event == "subprocess.Popen" and print("ran", given[0], file=used) or event == "import" and given[0].endswith("links") and print("loaded", given[0], file=used))
from asink import cli
print("started", file=used)
if sys.argv[1] == "links":
    {account}
    from asink import links
    with links._git("x") as git:
        git.run("--version")
elif sys.argv[1] == "watch":
    from test_asink import run_watch
    from pathlib import Path
    run_watch(Path.cwd(), lambda: Path(".asink/agents.toml").write_text(Path(".asink/agents.toml").read_text() + "\\n"))
else:
    try:
        cli.main(sys.argv[1:])
    except SystemExit:
        pass
"""


@pytest.mark.parametrize("words", [["sync"], ["check"], ["watch"], ["sync", "--hook", "SessionStart"], ["sync", "--hook", "PostToolUse"], ["init", "--tools", "claude-code"], ["hook", "--global", "claude-code", "before-tool"], ["update"], ["add", LINK], pytest.param(["links"], marks=not_on_windows)])
@pytest.mark.parametrize("edit", ["", "v1.1.0"])
def test_nothing_else_loads_links_or_starts_git(shop, tmp_path, words, edit):
    # Nor do add and update, if nobody is at a terminal. edit is a rev that isn't the lock's, which only update can put right.
    linked(shop, rev="v1.0.0")
    sync(shop)
    if edit:
        swap(shop / ".asink/agents.toml", "v1.0.0", edit)
    if words != ["links"]:
        program(tmp_path / "bin/git", "exit 1")  # so no real host is asked, if this ever fails
    path = os.pathsep.join([str(Path(links.__file__).parents[1]), str(Path(__file__).parent)])
    subprocess.run([sys.executable, "-c", ONLY_ADD_AND_UPDATE.replace("{account}", ACCOUNT), tmp_path / "used", *words], env={**os.environ, "PYTHONPATH": path}, stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
    said = (tmp_path / "used").read_text()
    assert ("loaded asink.links\nran " in said) if words == ["links"] else said == "started\n"


# What docs/packages.md says of links. test_packages.py compares the rest of its screens.


@not_on_windows
def test_the_page_on_packages_shows_what_asink_prints_for_a_link(server, shop, asked, asink):  # noqa: F811
    page, repo = (REPO_ROOT / "docs/packages.md").read_text(encoding="utf-8"), server.root / "my-agents"
    first = shared(server)

    def shown(text, *commits):
        """What asink printed, with the page's address and ids in place of these."""
        for one, its in zip(commits, ("3f9c2ab04d1c5b7e9a6f8d2b3c4e5f60718293a4", "81d0e4c2b7f3a9d6581e0c4f7b2a8d3e96f1c5b0")):
            text = text.replace(one, its).replace(one[:12], its[:12])
        return text.replace(server.address, "https://github.com/you/my-agents")

    out = asink("add", server.address)[1]
    assert "$ asink add https://github.com/you/my-agents\n" + "\n".join(shown(out, first).splitlines()[:3]) in page
    assert shown((shop / ".asink/agents.toml").read_text()).strip() == '[packages.my-agents]\ngit = "https://github.com/you/my-agents"'
    second = shared(server, BETTER, TESTER, about=ABOUT.replace("1.0.0", "1.1.0"))
    out = asink("update")[1]
    assert "$ asink update\n" + "\n".join(shown(out, first, second).splitlines()[:2]) in page
    assert f"`{asink('update')[1].splitlines()[1]}`" in page
    # One version: the section it has, then another version, then a tag that moved.
    git_at(repo, "tag", "v1.0.0", first)
    git_at(repo, "tag", "v1.1.0", second)
    section = page.split("**To go to another version,**")[1].split("```toml\n")[1].split("```")[0]
    write(shop / ".asink/agents.toml", section.replace("v1.1.0", "v1.0.0").replace("https://github.com/you/my-agents", server.address))
    assert asink("update")[0] == 0 and source.read_lock(shop)["my-agents"].commit == first
    git_at(repo, "tag", "--force", "v1.0.0", second)
    moved = page.split("```text\n")[1].split("```")[0]
    assert moved.startswith("my-agents: v1.0.0 MOVED") and moved in shown(asink("update")[1], first, second)
    # Adding one at a version writes the section that the page shows.
    write(shop / ".asink/agents.toml", "")
    sync(shop)
    assert asink("add", f"{server.address}@v1.1.0")[0] == 0 and shown((shop / ".asink/agents.toml").read_text()).strip() == section.strip()


def test_the_page_on_packages_has_asinks_own_words_for_each_error():
    page = (REPO_ROOT / "docs/packages.md").read_text(encoding="utf-8")
    code = "".join((REPO_ROOT / "src/asink" / name).read_text(encoding="utf-8") for name in ("links.py", "packages.py", "source.py"))
    _, _, *lines = page.split("## When a link doesn't work")[1].split("\n\n|")[1].split("\n\n")[0].splitlines()
    said = [words for line in lines for words in re.findall(r"`([^`]+)`", line.split(" | ")[0])]
    assert len(said) > 6
    code = re.sub(r'"\n\s*f?"', "", code).replace("{kind}", "tag")
    for words in said:
        for part in re.split(r"\.\.\.|https://|v1\.0\.0", words):  # what differs each time
            assert part.strip(" ,") in code, words
    assert f"{links.MOST_SECONDS} seconds, {links.MOST_FILE // 1024 ** 2} MB a file and {links.MOST_MEMORY // 1024 ** 2} MB of memory, with no single piece over {links.MOST_PIECE} MB" in page
    assert f"{source.MOST_LINKS} of them from links" in page
