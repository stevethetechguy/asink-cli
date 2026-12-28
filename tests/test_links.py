"""Packages from a link: the address, what's written for it, running git, and reading a repository. Every server is on this computer, and nothing
reads your git settings or ~/.ssh."""
import json
import os
import re
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import time

import pytest
from test_asink import QA, home, snapshot, write  # noqa: F401, home is a fixture
from test_packages import LOCK, REVIEWER, SECTION, TESTER, TEXT, add_to, copied, dev, error_of, make, swap  # noqa: F401, dev is a fixture

from asink import cli, links, source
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
GIT = shutil.which("git")
WAITS = 'sleep 30 &\necho $! $$ > "$HOME/started"\nwait\n'  # with a process of its own


def program(path, text):
    write(path, f"#!/bin/sh\n{text}\n")
    path.chmod(0o755)
    return path


@pytest.fixture
def shop(dev, tmp_path, monkeypatch):
    """The project you're in, with git and ps on PATH. git reads no settings but those in the empty home folder, and no login of yours: the system's
    settings name the Mac's keychain. bin/git can be replaced. No folder of asink's is left in temp/."""
    program(tmp_path / "bin/git", f'GIT_CONFIG_NOSYSTEM=1 exec "{GIT}" "$@"')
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


@not_on_windows
def test_no_program_comes_from_the_project_or_the_active_environment(shop, home, tmp_path, monkeypatch):  # noqa: F811
    for folder in (shop / "tools", shop / "deep/node_modules/.bin", home / "venv/bin"):
        for name in ("git", "ps", "ssh"):
            program(folder / name, f'touch "{home}/ran"')
    (tmp_path / "around").symlink_to(shop / "tools")
    good = os.environ["PATH"]
    monkeypatch.setenv("VIRTUAL_ENV", str(home / "venv"))
    monkeypatch.setenv("PATH", f"{shop / 'tools'}:{shop / 'deep/node_modules/.bin'}:{home / 'venv/bin'}:{tmp_path / 'around'}::.:tools:{tmp_path / 'gone'}:{good}")
    for folder in (shop, shop / "deep"):
        monkeypatch.chdir(folder)
        assert links._path() == good
    assert run("--version").startswith("git version") and not (home / "ran").exists()
    program(tmp_path / "bin/git", "command -v ssh; command -v ps")  # what git itself would start
    assert "shop" not in (said := run()) and "venv" not in said and "ps" in said
    # Your home folder is no project, whatever is in it. The folder you're in never counts.
    (home / ".git").mkdir()
    monkeypatch.setenv("PATH", f"{home / 'venv/bin'}:{shop / 'tools'}:{good}")
    monkeypatch.delenv("VIRTUAL_ENV")
    monkeypatch.chdir(home)
    assert links._path() == os.environ["PATH"]
    monkeypatch.chdir(home / "venv/bin")
    assert links._path() == f"{shop / 'tools'}:{good}"
    monkeypatch.setenv("PATH", f"../../dev/shop/tools:{good}")
    assert links._path() == good


@not_on_windows
def test_what_asink_sets_wins_over_your_settings(shop, home):  # noqa: F811
    other = {"http.followRedirects": "true", "fetch.uriProtocols": "http,https", "promisor.acceptFromServer": "all", "core.askPass": "x", "http.extraHeader": "X: y", "core.hooksPath": "/x", "fetch.unpackLimit": "100"}
    for name in links.SETTINGS:
        subprocess.run([GIT, "config", "--file", home / ".gitconfig", name, other.get(name, "false" if links.SETTINGS[name] == "true" else "true")], check=True)
    assert {name: run("config", "--get", name).removesuffix("\n") for name in links.SETTINGS} == {
        "http.followRedirects": "false", "transfer.bundleURI": "false", "fetch.uriProtocols": "", "promisor.acceptFromServer": "none", "core.askPass": "", "credential.interactive": "false",
        "http.extraHeader": "", "http.emptyAuth": "false", "http.allowNTLMAuth": "false", "http.sslVerify": "true", "core.hooksPath": "/dev/null", "maintenance.auto": "false", "gc.auto": "0", "fetch.unpackLimit": "1",
    }
    assert run("config", "--get-all", "http.extraHeader") == "X: y\n\n"  # an empty one takes away those before it


@not_on_windows
def test_only_some_of_gits_variables_reach_it(shop, home, tmp_path, monkeypatch):  # noqa: F811
    for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_ASKPASS", "GIT_CONFIG_COUNT", "GIT_SSL_NO_VERIFY", "GIT_PROXY_COMMAND", "GIT_EXEC_PATH", "GIT_SSH_VARIANT", "GIT_SSL_CAINFO", "GIT_SSL_CAPATH", "LANGUAGE", "LC_ALL", "MINE"):
        monkeypatch.setenv(name, "x")
    monkeypatch.setenv("GIT_TERMINAL_PROMPT", "1")
    program(tmp_path / "bin/git", "env")
    given = dict(line.split("=", 1) for line in run().splitlines() if "=" in line)
    assert {name: value for name, value in given.items() if name.startswith(("GIT_", "GCM_", "LANGUAGE", "LC_ALL", "MINE"))} == {
        "GIT_ALLOW_PROTOCOL": "https:ssh", "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "0", "LC_ALL": "C", "GIT_SSH_VARIANT": "x", "GIT_SSL_CAINFO": "x", "GIT_SSL_CAPATH": "x", "MINE": "x",
    }
    assert given["HOME"] == str(home)  # where your logins are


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
@pytest.mark.parametrize("ps", [None, "exit 1", "true", "echo x y", "echo 1 2 3", "echo 999999 5", "echo $PPID", 'sleep 3; exec /bin/ps "$@"'])
def test_links_need_a_ps_that_says_how_much_memory_git_uses(shop, home, tmp_path, monkeypatch, ps):  # noqa: F811
    monkeypatch.setattr(links, "PS_SECONDS", 1)
    program(tmp_path / "bin/git", f'touch "{home}/ran"')
    if ps:
        program(tmp_path / "bin/ps", ps)
    else:
        monkeypatch.setenv("PATH", str(tmp_path / "bin"))
    assert error_of(run) == "links need ps, to limit how much memory git uses. Install it first: the package is often called procps."
    assert not (home / "ran").exists()


@not_on_windows
def test_a_ps_that_fails_later_stops_git(shop, home, tmp_path):  # noqa: F811
    program(tmp_path / "bin/git", WAITS)
    program(tmp_path / "bin/ps", f'[ -e "{home}/started" ] || exec /bin/ps "$@"\nexit 1')
    assert error_of(run) == links.NEEDS_PS and all_gone(home)


@not_on_windows
def test_the_limit_on_time_is_for_the_whole_package(shop, home, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(links, "MOST_SECONDS", 1)
    program(tmp_path / "bin/git", WAITS)
    assert error_of(run) == f"reading {LINK} took over 1 seconds, so asink stopped it" and all_gone(home)
    program(tmp_path / "bin/git", "exec sleep 0.4")
    start = time.monotonic()
    with pytest.raises(ValueError, match="took over 1 seconds"), links._git(LINK) as git:
        for _ in range(9):
            git.run()
    assert time.monotonic() - start < 2


@not_on_windows
def test_the_limit_on_memory_is_for_git_and_all_it_started(shop, home, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(links, "MOST_MEMORY", 150 * 1024)
    uses = f'"{sys.executable}" -c "import time; x = b\'x\' * 90 * 1024 ** 2; time.sleep(30)" &\n'
    program(tmp_path / "bin/git", f"{uses}{WAITS}")
    with pytest.raises(ValueError, match="took"):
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
    code = "import resource; from asink import links; resource.setrlimit(resource.RLIMIT_FSIZE, (10000, 10000))\nwith links._git('x') as git: print(git.run().decode())"
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert done.stdout == "10000 10000\n\n", done.stderr


@not_on_windows
def test_what_git_leaves_running_is_stopped_too(shop, home, tmp_path):  # noqa: F811
    program(tmp_path / "bin/git", WAITS.replace("wait", "echo done"))
    start = time.monotonic()
    assert run() == "done\n" and all_gone(home) and time.monotonic() - start < 5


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
    process = subprocess.Popen([sys.executable, "-c", IN_TERMINAL.replace("{before}", before), str(its)], pass_fds=[its], cwd=home)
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
@pytest.mark.parametrize("end, code", [("Ctrl+C", -signal.SIGINT), ("closed", -1), ("SIGTERM", -signal.SIGTERM)])
def test_nothing_is_left_when_asink_is_stopped(shop, home, tmp_path, end, code):  # noqa: F811
    program(tmp_path / "bin/git", WAITS)
    process, terminal = in_terminal(home)
    assert len(os.listdir(tmp_path / "temp")) == 1
    if end == "Ctrl+C":
        os.write(terminal, b"\x03")
    elif end == "closed":
        os.close(terminal)
        terminal = None
    else:
        process.terminate()
    assert ended(process, terminal)[1] == code and all_gone(home)  # as without asink's own part in it, and the fixture sees that the folder is gone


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
    numbers = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP, signal.SIGTSTP)
    before = [signal.getsignal(number) for number in numbers]
    run("--version")
    assert [signal.getsignal(number) for number in numbers] == before
    program(tmp_path / "bin/git", "kill -INT $PPID; sleep 30")
    with pytest.raises(KeyboardInterrupt):
        run()
    assert [signal.getsignal(number) for number in numbers] == before


@not_on_windows
def test_ctrl_c_while_asink_stops_git_changes_nothing(shop, home, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(links, "MOST_SECONDS", 1)
    end = links._end
    monkeypatch.setattr(links, "_end", lambda process: (os.kill(os.getpid(), signal.SIGINT), end(process)))
    program(tmp_path / "bin/git", WAITS)
    with pytest.raises(KeyboardInterrupt):
        run()
    assert all_gone(home)


@not_on_windows
def test_ctrl_z_does_nothing_while_git_runs(shop, tmp_path):
    program(tmp_path / "bin/git", "kill -TSTP $PPID; sleep 0.2; echo went on")
    code = "from asink import links\nwith links._git('x') as git: print(git.run().decode())"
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
