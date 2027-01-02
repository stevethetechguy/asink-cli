# Hooks

[README](../README.md) · [Install](install.md) · [Agents](agents.md) · [Import](import.md) · [Packages](packages.md) · [Open models](open-models.md) · [Every project](global.md) · [Skills](skills.md) · [MCP servers](mcp-servers.md) · **Hooks** · [Permissions](permissions.md) · [Files](files.md) · [Commands](commands.md) · [Stability](stability.md)

A hook is a script of yours that runs before the AI's shell commands, and can block one. Write it once, and asink runs it in Claude Code, Codex, Grok Build, Antigravity, OpenCode, Qwen Code, Kilo Code, oh-my-pi and Goose, in every project. It needs macOS or Linux. On Windows, a `[hooks.<name>]` section is an error for now, and everything else asink does there still works.

A hook catches mistakes, such as an AI running `git push --force`. It isn't a security boundary. A project's own settings can switch your hooks off in Claude Code, Codex, Antigravity and Qwen Code, and its `.env` file in oh-my-pi, and the tool may not tell you. The AI can also get around a hook. In a project you don't trust, use the tool's own permissions and sandbox.

If a project switches hooks off, run `asink sync --global` yourself after a change.

When you run `asink sync` or `asink check` yourself, asink looks at the folder you're in, with `--global` too, and prints a note if a settings file there switches off your own hooks in Claude Code, Codex or Qwen Code:

```text
note   Claude Code: this project's .claude/settings.json switches your own hooks off
```

It does the same for a `.env` file that can switch them off in oh-my-pi, [below](#opencode-kilo-code-oh-my-pi-and-goose).

The exit code stays the same. You get it only for a tool that has asink's hooks in your home folder. **No note doesn't mean your hooks are on.** asink doesn't see a setting given for one run, one an administrator makes, or every other case, and says nothing about a file it can't read safely, unless it's a `.env`. A note can be wrong too: Claude Code ignores a settings file with some other mistakes in it, which asink doesn't look for.

Hooks need `asink init --global` first, as in [Agents for every project](global.md). Then define one in `~/.asink/agents.toml`. In a project, `[hooks.<name>]` is an error, so a cloned project can't bring its own through asink.

```toml
[hooks.no-force-push]
event = "before-tool"
actions = ["shell"]
run = ["python3", "-I", "-B", ".asink/hooks/no_force_push.py"]
timeout = 5
```

Put the script in `~/.asink/hooks/no_force_push.py`:

```python
import json, re, sys

call = json.load(sys.stdin)
if re.search(r"\bpush\b[^;&|]*\s(-f|--force)(?![\w-])", call["command"]):
    print(json.dumps({"block": "Don't force-push. Ask the user first."}))
else:
    print("{}")
```

It blocks `git push -f` and `git push --force`, and lets `git push --force-with-lease` through, since that refuses to overwrite commits you haven't fetched.

**Always give Python `-I`.** Without it, Python also loads code from the folders in `PYTHONPATH`, which a project can set, so a file there named `json.py` could switch your hook off. With `-I`, a script can't import the files beside it, so keep each hook in one file.

Then run these in a terminal:

```sh
asink approve            # shows what will run, and asks you
asink sync --global      # adds an entry to each tool's settings
```

**If you use Codex,** open `/hooks` there and review the new entry, then run `asink approve` again, which asks whether you have. Until you review it, Codex skips it without a word. `sync` and `check` say so until you tell `approve` that you have.

| Field | | |
|---|---|---|
| `event` | required | `before-tool`, the only one so far. |
| `actions` | required | `["shell"]`, the only one so far. |
| `run` | required | The program, then its arguments, as a list. There's no shell, so put a pipe or `&&` in a script. It runs in your home folder. |
| `timeout` | optional | Seconds, from 1 to 590. Without it, 30. All the hooks for one tool can add up to 590. In oh-my-pi, they get 25 in all, whatever you write. |
| `tools` | optional | The tools that get the hook. Without it, every tool in `~/.asink/config.toml`. asink doesn't add hooks to Gemini CLI, Pi or Hermes yet, so any of them is an error. If you use one, list the others here. |

## What a script gets, and what it can answer

It gets one JSON object on stdin, the same in every tool:

```json
{"version": 1, "event": "before-tool", "hook": "no-force-push", "tool": "codex", "action": "shell", "command": "git push --force", "cwd": "/Users/sam/code/app"}
```

- **The AI chose `command`,** so treat it as text, and never hand it to a shell.
- **`cwd` is the folder the tool names,** which isn't always where the command will run. It's left out if the tool names none. If your hook needs `cwd`, block the command when it's missing.
- **To say nothing,** print `{}`, as the script's last step, or nothing at all, and exit with 0. The tool's own rules and questions then decide. asink never approves a command.
- **To block the command,** print `{"block": "why"}`, or exit with 2 and the reason on stderr. The AI gets the reason.
- **Anything else blocks it too:** another exit code, any other output, or no answer in time.
- **With more than one hook,** they run in order, and the first block wins.

## Approving

asink runs only what you approved. If a hook changes, or a file in `~/.asink/hooks/`, or either one is added or deleted, asink blocks every shell command in the tools that have its entry until you run `asink approve` again, after `asink sync --global` if you took a hook out. That includes deleting `~/.asink/` or a hook's section, so a missing hook never reads as "nothing to say".

- **It asks you, not the AI.** It needs a terminal, and refuses if it finds a variable that an AI tool sets, such as `CLAUDECODE`. `asink sync` never approves.
- **It's for one machine.** The approval is in `~/.local/state/asink/`. That folder holds only hashes, the path of each hook's program, where asink's entry is in Codex's file, and the hosts you said yes to for [packages](packages.md). Don't sync that folder with your dotfiles: asink refuses it if it's a link.
- **A program's path is settled as you approve,** from the full paths on your PATH. A name found inside the project you're in, or in a virtual environment that's active, is an error: deactivate the environment and run `asink approve` again, or write the full path in `run`. If the program goes, asink blocks until you approve again.
- **Keep a Python hook in one file in `~/.asink/hooks/`,** and import only the standard library. asink can't tell when anything else changes, such as a package or the program itself. It doesn't recognize code named with `-m` or `--option=path` either, so `approve` prints a note about those. A script or other file that `run` names elsewhere in your home folder is an error, and one outside it gets a note.
- **Start a script with `python3` in `run`,** not by its own path. A script that starts with `#!/usr/bin/env python3` finds Python on the PATH of the tool's session, not the one you approved.
- **That folder can have up to 1,000 files and folders, and 16 MiB,** with no symlinks and no compiled Python. `-B` keeps Python from leaving any.
- **`HOME` must be your account's own home folder,** or asink blocks.

## If asink itself can't run

| Tool | Entry in | If asink can't run |
|---|---|---|
| Claude Code | `~/.claude/settings.json` | The command is blocked from 2.1.295, by its docs. Before that, it goes ahead |
| Codex | `~/.codex/hooks.json` | The command is blocked from 0.173.0. Before that, it may go ahead |
| Grok Build | `~/.grok/hooks/asink.json` and `~/.cursor/hooks.json` | The command is blocked |
| Antigravity | `~/.gemini/config/hooks.json`, in a group of its own | The command goes ahead, and nothing says so |
| Qwen Code | `~/.qwen/settings.json` | The command is blocked from 0.30.0, by its docs. Before that, it may go ahead |
| OpenCode | `~/.opencode/plugins/asink-hooks.js` and `~/.config/opencode/plugins/asink-hooks.js` | The command is blocked |
| Kilo Code | `~/.kilo/plugins/asink-hooks.js` | The command is blocked |
| oh-my-pi | `~/.omp/asink/asink-hooks-*/index.js` | The command is blocked |
| Goose | `~/.agents/plugins/asink-hooks-*/hooks/hooks.json` | The command is blocked |

- **Codex relies on a setting its docs don't describe,** `onFailure`. It was last tested in Codex 0.180.0.
- **Codex trusts a hook by its place in the file.** If you add one before asink's, or remove one, `sync` and `check` say so until you open `/hooks`, review asink's, and run `asink approve`.
- **After you update Codex, open `/hooks`.** It can skip a hook you reviewed before, without telling you. `sync` and `check` warn you if your Codex is older than 0.173.0, your Claude Code older than 2.1.295, or your Qwen Code older than 0.30.0.
- **Grok Build's Agents Window hasn't been tested.** Its Terminal UI has. Without `grok-build` in `~/.asink/config.toml`, asink's hooks don't run in Grok Build, though it reads Claude Code's settings.

## OpenCode, Kilo Code, oh-my-pi and Goose

These four run hooks only from a plugin, so asink writes one in your home folder. Each is a small file of asink's own, which starts asink before each shell command and blocks it unless asink says it may go on. They were tested in OpenCode 1.19.6 and 2.7.0, Kilo Code 7.11.3, oh-my-pi 19.9.1 and Goose 1.64.0, on macOS, and OpenCode 1.19.6 and Kilo Code on Linux too.

- **Restart the tool after `asink sync --global`.** It loads plugins as it starts.
- **If the tool doesn't load the plugin, every command goes through,** and OpenCode, Kilo Code and Goose say nothing. `--pure` does that in OpenCode 1 and Kilo Code, and `--no-extensions` in oh-my-pi. `asink check --global` finds a plugin that's missing, changed, or no longer on oh-my-pi's list, and can't see more.
- **OpenCode has two files,** one for each of its versions. For version 2, asink also adds a policy to your `~/.config/opencode/opencode.json` or `opencode.jsonc`, so no project can keep the plugin from loading.
- **The first start of OpenCode 1 after that can take a minute or more.** Once there's a plugin, it installs a package of its own in its folders first. Kilo Code does too, and was quicker.
- **In oh-my-pi and Goose, the plugin has a random name,** shown as `*` here, since a project can switch off one whose name it knows. asink never prints it. Goose does, to the AI, when it blocks a command. If that name gets out, delete `~/.agents/plugins/asink-hooks-*/` and run `asink sync --global`, which makes up a new one.
- **asink uses oh-my-pi's own command, `omp`,** to add its plugin and take it out. So it has to be on your PATH.
- **oh-my-pi waits 30 seconds for a hook,** so asink blocks after 25.

**What you lose in oh-my-pi, with a hook or an `ask` or `deny` rule there:** asink's plugin refuses `eval` and `debug`, and text that's typed into a program that's running, since those run commands that no hook or rule sees. With `eval` go its quick Python and JavaScript, and its browser, desktop and image helpers. The AI is told to write a script to a file and run it with the shell instead. In Goose, asink refuses only `execute_javascript`, part of its Code Mode. Without a hook or rule, nothing is refused.

**A `.env` file in a project can switch everything of asink's off in oh-my-pi,** which reads it before your own settings. asink's plugin refuses every command where such a file moves your settings, and says which lines to take out. But with `PI_CONFIG_DIR`, `OMP_PROFILE` or `XDG_DATA_HOME` in it, oh-my-pi may not load the plugin at all, and says nothing. `asink sync` and `asink check` print a note if they see one in the folder you're in. In a project you don't trust, don't start oh-my-pi.

**A project's own plugins run as you,** without a question, in all four. In a project you don't trust, they can do anything, so also switch a hook off.

## What a hook doesn't see

- **Text sent to a shell that's already running,** in Codex, and in Antigravity by its docs (`manage_task` with `send_input`).
- **A skill's `!` commands in Claude Code,** by its docs.
- **Commands of Claude Code's Monitor tool before 2.1.314,** by its docs.
- **The command that decides if a scheduled task runs in Qwen Code,** its `gate`, by its source.
- **What Goose's AI does on your screen,** if you turn on its Computer Controller, which could type in a terminal window.

## Removing a hook

Delete its section, then run `asink sync --global` and `asink approve` in a terminal. `sync` takes an entry out only in a terminal, and not where it finds a variable that an AI tool sets, so an AI doesn't do it by accident. Restart the sessions you have open, since they may keep the old entry.

If asink is gone or broken and every command is blocked, take the entries out by hand: in each file in the table above, delete the `PreToolUse` or `preToolUse` entry whose command ends in `asink hook --global <tool> before-tool`. In OpenCode, Kilo Code and Goose, delete asink's file instead. In oh-my-pi, run `omp plugin list`, then `omp plugin uninstall` with the name that starts with `asink-hooks-`.
