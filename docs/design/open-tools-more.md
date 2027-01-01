# MCP servers, permissions and hooks in the seven open-source tools

A plan. Steps 1 to 3 are built: Qwen Code, and MCP servers in all but Hermes. Checked on 2027-01-01 with asink 1.5.0, on macOS only. **(T)** is tested in the real tool with stand-ins for the model, the MCP servers and `asink hook`, **(S)** read in the source, **(D)** from the docs.

| Tool | Tested here | asink 1.5.0 was tested on |
|---|---|---|
| OpenCode | 1.19.6 and **2.7.0** | 1.19.6 and 2.6.7 |
| Qwen Code | **0.36.0** | 0.33.1 |
| Kilo Code | 7.11.3 | the same |
| Pi, with `pi-subagents` 0.91.0 | 1.12.0 | the same |
| oh-my-pi | **19.9.1** | 19.8.15 |
| Goose | 1.64.0 | the same |
| Hermes | 1.1.2 | the same |

**No break found in the three that are newer.** asink's real copies still ran as subagents in OpenCode 2.7.0, Qwen Code 0.36.0 and oh-my-pi 19.9.1, with their own instructions. In Qwen Code a limited agent got only its three reading tools, and the sync hook ran (T). Run with `-p`, Qwen Code ran a project's hook that nobody had approved (T).

Everything here is for your home folder only, as now. asink's rules stay: names of variables and never values, only its own entries change, and a limit that a tool can't keep is an error.

## The result

| Tool | MCP servers | `ask` and `deny` | Hooks before a shell command |
|---|---|---|---|
| Qwen Code | Build | Build. `--yolo` skips `ask`. | Build |
| OpenCode 1 and 2 | Build | Build with a gap: a project can loosen it | Build, with a plugin |
| Kilo Code | Build | Build with a gap: the same | Build, with the same plugin |
| oh-my-pi | Build | Build with a gap: `eval` | Build with a gap: `eval`, and 25 seconds |
| Goose | Build for a local program. Leave out a remote one: its plugins take none. | Leave out: its rules are for whole tools, not commands | Build |
| Hermes | Build, with its own command | Build `deny`. Leave out `ask`: it has none for a command. | Build with a gap: scripts, and 25 seconds |
| Pi | Build | Leave out: it has no rules | Build last, with a gap: subagents |

- **Left out means what it means now:** an error for `ask`, `deny` or a hook, and a `note` for an MCP server.
- **`allow` only in Qwen Code.** Elsewhere it stays a `note`. OpenCode and oh-my-pi allow commands by default, and in a list where the order counts, an `allow` could undo a rule of yours.
- **Every rule has the gaps of today's tools.** `git -C . push` got past a rule for `git push` in all five that have rules (T). Only Kilo Code still asked, as it does by default.

## MCP servers

| Tool | File at home | A local program | A remote server | A variable | If it's unset |
|---|---|---|---|---|---|
| Qwen Code | `.qwen/settings.json`, `mcpServers` | `command`, `args`, `env` | **`httpUrl`**, `headers`. `url` means the older SSE (D). | `${NAME}` | Sent as that text (T) |
| OpenCode | `.config/opencode/opencode.jsonc` or `opencode.json`, `mcp` | `type: local`, `command` as one list, `environment` | `type: remote`, `url`, `headers` | `{env:NAME}` | Empty (T) |
| Kilo Code | `.config/kilo/kilo.jsonc`, `kilo.json`, `opencode.jsonc` or `opencode.json`, `mcp` | The same | The same | The same | The same (T) |
| oh-my-pi | `.omp/agent/mcp.json`, `mcpServers` | `command`, `args`, `env` | `type: http`, `url`, `headers` | `${NAME}` | Sent as that text (T) |
| Pi | `.pi/agent/mcp.json`, `mcpServers` | `command`, `args`, `env` | `url`, `headers` | `${NAME}` | That server fails, and Pi says why (T) |
| Goose | `.agents/plugins/asink/.mcp.json`, a file of asink's own | `command`, `args` | None (S, T) | None | |
| Hermes | `.hermes/config.yaml`, `mcp_servers` | `command`, `args`, `env` | `url`, `headers` | `${NAME}` | In a header, the server fails (T). In `env`, it's left out (D). |

Each row's form connected, and its bearer variable arrived with its value (T).

- **A malformed entry:** OpenCode 1 and Kilo Code don't start (T). oh-my-pi drops every server in the file (T). Qwen Code, OpenCode 2 and Pi drop only that one (T). An unknown field did nothing in any of them (T). So asink checks what it writes before it saves.
- **OpenCode 1's form works in 2 as well** (T), so there's one form for both.
- **Goose gives a server all of its own variables** (T), and reads none in the file (T). So `env` is left out with a `note`, as in Antigravity. One server with `url` stops every server in the file (T), so a remote one is never written. The plugin needs no manifest, and its server is `asink:files` there (T).
- **A variable's value goes into the text** in OpenCode and Kilo Code, before it's read. With a `"` in it, OpenCode 1 and Kilo Code don't start (T), and print the whole file with every value (T in OpenCode 1, S in Kilo Code). OpenCode 2 takes that (T). A `\` arrives changed in all three (T).
- **Names.** In OpenCode and Kilo Code, `servers` and `timeout` are settings in version 2, so they're an error. OpenCode 2.7.0 does take a server of that name in version 1's form (S), and Kilo Code listed one (T), so this is stricter than it has to be. Kilo Code refuses four variables of its own, such as `KILO_SERVER_PASSWORD`, in any case, and doesn't start (T). Pi takes `a-b` and `a_b` as one server (T), and oh-my-pi those and `A-b` (T). It's an error, since one of the two would be lost.
- **oh-my-pi leaves out servers that do what it does itself,** and doesn't say so: `playwright` and `exa` (T), and others by name or program (S). The docs say so. asink can't see whether that's switched on.
- **The sign-in:** a remote server with a token connected in OpenCode 1 and 2 and Kilo Code without `"oauth": false` (T), so asink doesn't write it.
- **Folders you don't trust.** Qwen Code starts no servers there (D).

### Changing each file

- **JSON with comments** (OpenCode, Kilo Code, Qwen Code). asink finds the place of one member in the text, changes only that, reads the result again, and goes on until the file says what it should, or nothing is written. That's what it does for Codex's TOML (M5). OpenCode and Kilo Code also take a comma at the end. Qwen Code takes comments but no such comma: it then doesn't start (T).
- **Which file,** if there are several: the one that has asink's servers, or else the first of them in the order above, which is the one the tool itself changes (S). That isn't always the last one read: Kilo Code reads `opencode.jsonc` after `kilo.jsonc`. But both tools mix servers of one name from all their files (S), so the same name in another file is an error, and the order doesn't matter. The older `config.json` isn't looked at.
- **Plain JSON** (oh-my-pi, Pi). As for Gemini CLI now. Neither loads a file with comments (T).
- **Goose: no YAML at all.** Its `config.yaml` isn't touched. Goose itself took a comment out of it (T).
- **Hermes: its own command,** as for Claude Code: `hermes config set mcp_servers.<name> '<JSON>'` and `hermes config unset`. Comments stay (T). Not `hermes mcp add`, which connects and asks questions (S). `hermes config get` prints the values of variables (T), so asink never runs it for servers. To see a change by hand, it compares the server's lines in the file with a fingerprint in its record, and a form it can't find is an error.
- **oh-my-pi's rules: its own command** too, below.

## Permissions

| | Qwen Code | OpenCode, Kilo Code | oh-my-pi | Hermes |
|---|---|---|---|---|
| Where | `permissions.ask`, `.deny` | `permission.bash`, and in OpenCode `policies` | `bash.patterns` in `config.yml` | `approvals.deny` in `config.yaml` |
| `git push` is written | `Bash(git push *)` | `"git push *"` | `git push` and `git push *` | `git push` and `git push *` |
| Also covers `git push` alone | Yes (T) | Yes (T) | Only with both (T) | Only with both (D) |
| `git status; git push x` | Denied (T) | Denied (T) | Denied (T) | Denied (T) |
| `A=1 git push x` | Denied (T) | **Runs in OpenCode** (T). Kilo Code asks by default (T). | Denied (T) | Denied (T) |
| Which rule wins | The strictest (T) | **The last** (T) | `deny`, then the first (D) | `deny` (D) |
| In asink's agent, as a subagent | Holds (T) | Holds (T) | Holds (T) | Holds (T) |
| A project can loosen it | No (T) | **Yes, without a question** (T) | No, for both kinds (T) | No way found |
| A mode that asks nothing | `--yolo` skips `ask`, not `deny` (T) | `--auto`: the same (T) | `yolo` skips neither (T) | `--yolo` doesn't skip `deny` (D) |

- **A `deny` in OpenCode 2 can't be loosened** if it's also in `policies`, as `{"action": "tool.use", "resource": "shell:git push *", "effect": "deny"}` (T). OpenCode 1 ignores that list (T). So asink writes `deny` in both. It never writes version 2's `permissions`, which stops version 1 (S).
- **`partial` for the gap.** OpenCode and Kilo Code join `GAPS`, so an `ask` or `deny` needs `partial = ["opencode"]`, and the error says what it means: "a project's own settings can loosen it".
- **The order in OpenCode and Kilo Code.** asink's `deny` goes last. Its `ask` goes after each `allow` of yours that could match the same command, and before each such `deny`, or it would turn your `deny` into a question. If there's no such place, it's an error that names your two rules. So is a `permission` in two files at home, or a `"*"` after `bash`. A text such as `"bash": "ask"` becomes `"bash": {"*": "ask", ...}`, which means the same.
- **oh-my-pi:** asink's rules go first, with `omp config get bash.patterns --json` and `omp config set bash.patterns '<JSON>'`, which keep your comments and your other rules (T). First is safe there, since any `deny` wins, wherever it is (D).
- **Hermes:** `hermes config get approvals.deny --json` and `hermes config set`, in the same way (T).
- **If the tool's own program isn't found,** it's an error, as for Claude Code.

## Hooks

| | How asink's hook gets in | Blocks on exit 2 | On a crash, or if asink can't start | On a timeout | A project can switch it off |
|---|---|---|---|---|---|
| Qwen Code | `PreToolUse` in `settings.json`, `"onFailure": "block"` | Yes (T) | Blocks (T) | Blocks (T) | `disableAllHooks` (T) |
| Goose | `hooks/hooks.json` in asink's own plugin, `"on_failure": "block"` | Yes (T) | Blocks (T: a crash) | Blocks (T) | `disabledPlugins`, or a plugin of its own named `asink` (T) |
| OpenCode | A plugin in `plugins/asink.js` | Yes (T) | Blocks (T: a crash) | The plugin sets it | 2: `"plugins": ["-asink"]` (T). 1: that did nothing (T). |
| Kilo Code | The same | Yes (T) | Blocks (T: a crash) | The plugin sets it | No way found, but hardly looked |
| oh-my-pi | An extension in `extensions/asink.js` | Yes (T) | Blocks (T: a crash) | Blocks at 30 seconds (T) | `disabledExtensions` (T) |
| Pi | The same | Yes (T) | Blocks (T: a crash) | The plugin sets it | Four ways tried, none did (T) |
| Hermes | asink's plugin there, which gets a second part | Yes (T) | Blocks (T: a crash) | Blocks at 30 seconds (T) | No way found |

In asink's own agent as a subagent, the hook held in all but Pi (T).

- **The shell's names:** `run_shell_command` and `monitor` in Qwen Code, `shell` in Goose and OpenCode 2, `bash` in OpenCode 1, oh-my-pi and Pi, `terminal` in Hermes. In Kilo Code `bash` **and `background_process`**, which got past a hook for `bash` alone (T). Its permission rules do cover it (T).
- **Qwen Code takes the answer asink gives Claude Code** (T). The docs of 0.30.0 have `onFailure`. An older version may let a command through, so `check` has a note, as for Claude Code. A timeout of 1000 or more counts as milliseconds (D), and asink's 600 is below that.

### The small plugin

For OpenCode, Kilo Code, oh-my-pi and Pi, asink writes one file of JavaScript, about 30 lines. For each shell command, it starts asink, gives it the command, and blocks on any answer but exit 0. It decides nothing itself.

- **One file for OpenCode 1 and 2, and Kilo Code.** It exports `id`, `server` for version 1 and `setup` for version 2. Each ran the hook once (T). oh-my-pi and Pi share another (T).
- **It's asink's file,** with its usual comment and fingerprint. A file of yours with that name is an error.
- **It names asink's Python in full,** so nothing in a project's `PATH` takes its place.
- **If the plugin itself doesn't load, commands run.** OpenCode and Hermes said nothing. oh-my-pi prints an error and goes on. Pi doesn't start (T). `asink check` can see a changed or missing file, and not more.

**Against leaving hooks out:** then a hook stays an error in four of the seven, and a person who has a hook for all tools can't add one of these without writing `tools = [...]`.

**Time.** oh-my-pi and Hermes give a hook 30 seconds. After one that's late, Hermes also blocked every other tool call for a while (T). So the plugin stops at 25 seconds and blocks, with that reason. It's the strict way, so longer timeouts get a `note`, not an error.

**What no hook sees:** a script in oh-my-pi's `eval` ran a command that the hook blocks (T), and `bash.patterns` doesn't see it either (D). Hermes's `execute_code` is the same by its design, but refused to run without a person there (T). Both go in `GATE_NOTES`.

**Hermes's plugin may be old.** A person installs it, so one from 1.5.0 has no hook in it. asink reads the plugin's `plugin.yaml` for a line that says it has, and `plugins.enabled`. Without both, the hook is an error, with the command that updates it. Hermes's own `hooks:` setting lost: it skips a hook you haven't approved there, and only logs it (D).

**Pi's subagents.** With `pi-subagents`, a subagent that runs in the foreground loads no extensions, and the hook didn't run (T). In the background, the default, it does (D). The extension can ask `pi-subagents` to load it in every one, and its docs show how. `@tintinweb/pi-subagents` wasn't tried. So Pi is last, and stays an error until both are tested.

## The order of work

Lines are estimates, without tests and docs.

| Release | What | Lines |
|---|---|---|
| 1, built | **Qwen Code, all three.** Its forms are nearly Claude Code's, so it's mostly rows in tables. | 70 |
| 2, built | **MCP servers in oh-my-pi, Pi and Goose.** Files in plain JSON. | 80 |
| 3, built | **MCP servers in OpenCode and Kilo Code,** with the editor for JSON with comments, which Qwen Code then uses too | 150 |
| 4 | **Hooks in Goose, OpenCode, Kilo Code and oh-my-pi,** with the plugin | 130 |
| 5 | **Permissions in OpenCode, Kilo Code and oh-my-pi** | 140 |
| 6 | **Hermes:** servers, `deny`, and the hook in its plugin | 120 |
| 7 | **Hooks in Pi,** if its subagents can be held | 40 |

Each can be released by itself.

## What changes in the code

| File | Change |
|---|---|
| `mcp.py` | Still to do: Hermes's command beside `_run_claude`. |
| `permissions.py` | Rows in `SETTINGS` and `GAPS`. The place in a list where the last rule wins. Two lists that go through a tool's own command. |
| `hooks.py` | Rows in `GATES`, `SHELL_TOOLS` and `GATE_NOTES`. An answer that's only exit 2 and a reason. |
| `entries.py` | asink's own files: the plugin, and Goose's three. Each new switch in `switched_off`. |
| `hermes-plugin/` | The hook, a line in `plugin.yaml`, and its version |

## Tests to write

1. Each tool's server, local and remote, whole. No value of a variable is ever in a file, a record or a message.
2. `jsonc.py`: comments before, inside and after a member, `//` in a text, a comma at the end, Windows line ends, a key twice, an empty file, and a file it can't read. What isn't asink's stays the same byte for byte.
3. A second sync changes nothing, and taking a server, rule or hook out leaves the file as it was.
4. The order of rules: yours before, after and around asink's, each with a command that matches both. asink never makes an answer less strict.
5. OpenCode without `partial` is an error, and with it, `deny` is in both lists.
6. The plugin, run with Node: exit 0, exit 2, a crash, no program, no answer, and a command with quotes and line ends. Kilo Code's `background_process`.
7. A changed plugin file, one of yours, and an old plugin in Hermes are errors.
8. Each switch in a project gives the note.
9. A tool's own command that's missing, slow or fails, and a sync that stops halfway.
10. A home folder without these tools doesn't change.

**Before each release,** the trials here again, on asink's real output and on Linux, and once with a real model.

## For the maintainer to decide

| # | Decision, or new risk | Recommendation | What it costs |
|---|---|---|---|
| OM1 | A project can loosen an `ask` or `deny` in OpenCode 1 and Kilo Code, and an `ask` in OpenCode 2, without a question | Build it, and ask for `partial`. Or accept the risk, as for Gemini CLI, where the project has to be trusted first. | One more word to write |
| OM2 | asink writes JavaScript that runs inside four tools, and a change in a tool can stop it without a word | Yes. It's short, and `check` looks at the file. | Code to test in each new version of four tools |
| OM3 | `--yolo` in Qwen Code, and `--auto` in OpenCode and Kilo Code, skip `ask` | Accept it, and say so in the docs. The person chose that mode, and `deny` holds. | An `ask` isn't always asked |
| OM4 | A project can switch hooks off in Qwen Code, Goose, OpenCode 2 and oh-my-pi | Accept it, as for Claude Code and Codex, with the same note | The same as there |
| OM5 | `eval` in oh-my-pi and `execute_code` in Hermes get past hooks and rules | Accept it, with a note in `check` | A limit that holds only for the shell |
| OM6 | asink runs `omp` and `hermes` to change their settings | Yes. The other way is to read YAML, which Python can't. | Both programs have to be there, and keep those commands |

## Not tested

- Windows and Linux, a real model, and the tools' own screens: every run was without a person, so no question was ever answered.
- The desktop apps and editor extensions of OpenCode, Kilo Code, Goose and Hermes.
- asink's own code for steps 4 to 7, which doesn't exist yet. The hook was a script that gives asink's answers. Steps 1 to 3 were tried with asink's real output.
- A missing program from the plugin and from Goose. In Qwen Code it blocks (T). A slow hook in OpenCode and Kilo Code. A plugin that doesn't load in Kilo Code.
- A malformed server in Hermes.
- "Always" answers in OpenCode 1, which may beat a `deny` (S). `monitor` in Qwen Code.
- In the three newer tools: agents with a model, copies at home in OpenCode and oh-my-pi, skills, and Qwen Code's sync after an edit.
- In Pi, Goose and Hermes, the agent was written by hand in asink's form.
