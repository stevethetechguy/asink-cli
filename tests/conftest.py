"""For every test: git, if asink add or asink update starts it, can't reach a real host, whatever address a test gives them, and starts no ssh, which would
read your real ~/.ssh. test_links.py has servers on this computer, and the one ssh that its sshd tests may use."""
import os

import pytest

NOWHERE = "http://127.0.0.1:1"  # a proxy that isn't there


@pytest.fixture(scope="session")
def no_ssh(tmp_path_factory):
    """A folder for PATH with an ssh that only says so."""
    folder = tmp_path_factory.mktemp("no-ssh")
    (folder / "ssh").write_text("#!/bin/sh\necho a test would have started ssh >&2\nexit 255\n")
    (folder / "ssh").chmod(0o755)
    return folder


@pytest.fixture(autouse=True)
def no_real_host(monkeypatch, tmp_path, no_ssh):
    for name in ("https_proxy", "HTTPS_PROXY", "all_proxy", "ALL_PROXY"):
        monkeypatch.setenv(name, NOWHERE)
    for name in ("no_proxy", "NO_PROXY"):
        monkeypatch.setenv(name, "localhost,127.0.0.1")
    monkeypatch.setenv("PATH", f"{no_ssh}{os.pathsep}{os.environ.get('PATH', '')}")
    for name in ("account_home", "accounts_folder"):  # where the home fixtures have it, whether or not a test has one
        monkeypatch.setattr(f"asink.links.{name}", lambda: tmp_path / "home")
