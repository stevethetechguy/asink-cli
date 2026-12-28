"""For every test: git, if asink add or asink update starts it, can't reach a real host, whatever address a test gives them, and starts no ssh, which would
read your real ~/.ssh. test_links.py has servers on this computer, and the one ssh that its sshd tests may use."""
import pytest

NOWHERE = "http://127.0.0.1:1"  # a proxy that isn't there


@pytest.fixture(autouse=True)
def no_real_host(monkeypatch, tmp_path):
    for name in ("https_proxy", "HTTPS_PROXY", "all_proxy", "ALL_PROXY"):
        monkeypatch.setenv(name, NOWHERE)
    for name in ("no_proxy", "NO_PROXY"):
        monkeypatch.setenv(name, "localhost,127.0.0.1")
    monkeypatch.setenv("GIT_SSH_COMMAND", "echo a test would have started ssh >&2; false")
    monkeypatch.setattr("asink.links.accounts_folder", lambda: tmp_path / "home")  # where the home fixtures have it, whether or not a test has one
