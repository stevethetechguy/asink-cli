# Links on Windows

`asink add <address>` works on macOS and Linux. On Windows it's off until six tests pass there, on a real machine. Nothing below has run on Windows yet. How links work is in [ARCHITECTURE.md](ARCHITECTURE.md#packages-from-a-link).

**Until then,** `LINKS_WORK` in `packages.py` is false on Windows:
- `asink add` says to clone the repository with git, then add its folder.
- `asink update` leaves a package from a link as it is, says to update it on a Mac or Linux, goes on with the others and exits with 1.
- `sync` and `check` work as always, since the agents' text is in the project.

## What it needs

- **A Job Object, not `taskkill`.** It's a Windows feature that holds git and everything it starts. It stops them all at once, also if asink or the window is closed, and it limits their memory. git starts suspended, and runs only once it's in the job. `taskkill` misses a process whose parent has ended, which is usual with Git for Windows, and it can't limit memory. Cost: about 45 lines that call Windows directly.
- **A check of the temporary folder's size.** The limit on a file that git writes doesn't exist there.
- **Git for Windows 2.53.0(2) or newer.** An older one ignores `http.allowNTLMAuth` without a word, and a server could then get a form of your password that can be cracked (CVE-2025-66413). asink refuses it, and names the version to install.
- **For Git Credential Manager:** `GCM_ALLOW_WINDOWSAUTH=0`, and `GCM_AUTODETECT_TIMEOUT=0` if saved logins still work with it. Otherwise it may visit the server a second time by itself.
- **A temporary folder that can be deleted.** git's files there are read-only.
- **Your home folder without `USERPROFILE`,** for the record of hosts. Hooks on Windows need the same: [T17](more-hooks.md#tests-that-are-still-open).

About 100 lines of code and 150 of tests.

## The six tests

On a real Windows machine:
1. A server that asks for NTLM, then Negotiate, then both, with and without Credential Manager. On the network: no sign-in is sent, and no window opens.
2. The same, with `GCM_INTERACTIVE=1` already set.
3. A redirect, and a server that offers a bundle on a network path. Nothing else is contacted, and nothing goes to port 445.
4. An `ssh` server it doesn't know, with Git's own `ssh`, Windows' `ssh` and PuTTY. It stops at once, and offers no key.
5. A `taskkill.exe`, `git.exe` and `ssh.exe` in the project's folder. None runs.
6. A slow, a huge and an endless answer, Ctrl+C, and a closed window. Nothing is left running, and the temporary folder is gone.

**Start with 1 and 2.** If a sign-in leaves the computer, the rest doesn't matter. They watch the network, so a hosted CI machine isn't enough for them.
