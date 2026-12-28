"""Packages from a link: the address, what's written for it, running git, and reading a repository. Every server is on this computer, and nothing
reads your git settings or ~/.ssh."""
import json
import re

import pytest
from test_asink import QA, home, snapshot, write  # noqa: F401, home is a fixture
from test_packages import LOCK, REVIEWER, SECTION, TESTER, TEXT, add_to, copied, dev, error_of, make, swap  # noqa: F401, dev is a fixture

from asink import cli, source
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
