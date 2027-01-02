# MCP servers, permissions and hooks in the seven open-source tools

A plan. Steps 1 to 5 are built: Qwen Code, MCP servers in all but Hermes, hooks in Goose, and hooks and permissions in OpenCode, Kilo Code and oh-my-pi. What turned out different in steps 4 and 5 is in [its own part](#what-building-steps-4-and-5-changed). **The maintainer decided on 2027-01-01 that nothing gets looser rules,** so the parts on permissions and hooks were tried again that day with hostile projects, and changed. Checked on 2027-01-01 with asink 1.5.0, on macOS, and since then in part [on Linux](#tried-on-linux). **(T)** is tested in the real tool with stand-ins for the model, the MCP servers and `asink hook`, **(S)** read in the source, **(D)** from the docs.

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
| Qwen Code | Build | Build `deny`. Leave out `ask`: a project's settings can skip it. | Build |
| OpenCode 1 | Build | Build, inside asink's plugin | Build, with the plugin |
| OpenCode 2 | Build | Build, in `policies` | Build, with a plugin of its own |
| Kilo Code | Build | Build, as in OpenCode 1 | Build, with OpenCode 1's plugin |
| oh-my-pi | Build | Build. Scripts are refused. | Build, with a plugin. The same, and 25 seconds. |
| Goose | Build for a local program. Leave out a remote one: its plugins take none. | Leave out: its rules are for whole tools, not commands | Build |
| Hermes | Build, with its own command | Build `deny`. Scripts are refused. Leave out `ask`: it has no setting for one. | Build. The same, and 25 seconds. |
| Pi | Build | Leave out: it has no rules | Build last, with a gap: subagents |

- **Left out means what it means now:** an error for `ask`, `deny` or a hook, and a `note` for an MCP server.
- **No `partial` in any of these** (OM1). A rule holds against a project's settings, or it's an error.
- **`allow` only in Qwen Code.** Elsewhere it stays a `note`. OpenCode and oh-my-pi allow commands by default, and in a list where the order counts, an `allow` could undo a rule of yours.
- **Every rule has the gaps of today's tools.** `git -C . push` got past a rule for `git push` in all five that have rules (T). Only Kilo Code still asked, as it does by default.

## MCP servers

| Tool | File at home | A local program | A remote server | A variable | If it's unset |
|---|---|---|---|---|---|
| Qwen Code | `.qwen/settings.json`, `mcpServers` | `command`, `args`, `env` | **`httpUrl`**, `headers`. `url` means the older SSE (D). | `${NAME}` | Sent as that text (T) |
| OpenCode | `.config/opencode/opencode.jsonc` or `opencode.json`, `mcp` | `type: local`, `command` as one list. No `environment`, below. | `type: remote`, `url`, `headers` | `{env:NAME}` | Empty (T) |
| Kilo Code | `.config/kilo/kilo.jsonc`, `kilo.json`, `opencode.jsonc` or `opencode.json`, `mcp` | The same | The same | The same | The same (T) |
| oh-my-pi | `.omp/agent/mcp.json`, `mcpServers` | `command`, `args`. No `env`, below. | `type: http`, `url`, `headers` | `${NAME}` | Sent as that text (T) |
| Pi | `.pi/agent/mcp.json`, `mcpServers` | `command`, `args`, `env` | `url`, `headers` | `${NAME}` | That server fails, and Pi says why (T) |
| Goose | `.agents/plugins/asink/.mcp.json`, a file of asink's own | `command`, `args` | None (S, T) | None | |
| Hermes | `.hermes/config.yaml`, `mcp_servers` | `command`, `args`, `env` | `url`, `headers` | `${NAME}` | In a header, the server fails (T). In `env`, it's left out (D). |

Each row's form connected, and its bearer variable arrived with its value (T).

- **A malformed entry:** OpenCode 1 and Kilo Code don't start (T). oh-my-pi drops every server in the file (T). Qwen Code, OpenCode 2 and Pi drop only that one (T). An unknown field did nothing in any of them (T). So asink checks what it writes before it saves.
- **Kilo Code allows every command after asink makes its first settings file.** On its first start, Kilo Code takes a file with anything in it for an older user's, and writes `"bash": "allow"` into it, where a new user is asked (T). So where its settings hold nothing but `$schema`, and there's no `.bash-permission-migrated` beside them, asink also writes `"permission": {"bash": "ask"}`, and Kilo Code then leaves it (T). It stays when asink's servers go.
- **OpenCode 1's form works in 2 as well** (T), so there's one form for both.
- **Goose gives a server all of its own variables** (T), and reads none in the file (T). So `env` is left out with a `note`, as in Antigravity. One server with `url` stops every server in the file (T), so a remote one is never written. The plugin needs no manifest, and its server is `asink:files` there (T).
- **A variable's value goes into the text** in OpenCode and Kilo Code, before it's read. With a `"` in it, OpenCode 1 and Kilo Code don't start (T), and print the whole file with every value (T in OpenCode 1, S in Kilo Code). OpenCode 2 takes that (T). A `\` arrives changed in all three (T). So `environment` is left out, as in Goose: all three give a local server their own variables, and there such a value arrived whole (T). Only `bearer` and `headers` can still do this.
- **oh-my-pi runs a value** of `env` or a header that starts with `!`, once it has filled in `${NAME}` (T), and puts a variable's value in the place of one that's only its name (S). So `env` is left out, since a server gets all of its variables (T), and a header is ` ${NAME}`, with a space first, which arrived as it was (T).
- **Text in `command`, `args` and `url`** is filled in by OpenCode and Kilo Code (`{env:NAME}` and `{file:path}`), so that's an error there. Pi puts your home folder in the place of a `~` at the start (T), and no other tool does, so that's one too.
- **Gemini CLI fills in a value twice,** so `$NAME` inside one is filled in too (T, 0.74.1). Nothing asink writes stops it.
- **Names.** In OpenCode and Kilo Code, `servers` and `timeout` are settings in version 2, so they're an error. OpenCode 2.7.0 does take a server of that name in version 1's form (S), and Kilo Code listed one (T), so this is stricter than it has to be. Kilo Code refuses four variables of its own, such as `KILO_SERVER_PASSWORD`, in any case, and doesn't start (T). Pi takes `a-b` and `a_b` as one server (T), and oh-my-pi those and `A-b` (T). It's an error, since one of the two would be lost.
- **oh-my-pi leaves out servers that do what it does itself,** and doesn't say so: `playwright` and `exa` (T), and others by name or program (S). The docs say so. asink can't see whether that's switched on.
- **The sign-in:** a remote server with a token connected in OpenCode 1 and 2 and Kilo Code without `"oauth": false` (T), so asink doesn't write it.
- **Folders you don't trust.** Qwen Code starts no servers there (D).

### Changing each file

- **JSON with comments** (OpenCode, Kilo Code, Qwen Code). asink finds the place of one member in the text, changes only that, reads the result again, and goes on until the file says what it should, or nothing is written. That's what it does for Codex's TOML (M5). OpenCode and Kilo Code also take a comma at the end. Qwen Code takes comments but no such comma: it then doesn't start (T).
- **Which file,** if there are several: the one that has asink's servers, or else the first of them in the order above, which is the one the tool itself changes (S). That isn't always the last one read: Kilo Code reads `opencode.jsonc` after `kilo.jsonc`. But of two servers of one name, OpenCode 1 mixes the two, with the address of one and the token of the other (T), and Kilo Code and OpenCode 2 use the last (T). So the same name in another file is an error, and the order doesn't matter.
- **Files that asink only reads,** for that: `config.json` in the same folder, `~/.opencode/`, `~/.kilo/` and `~/.kilocode/`, and the same names in your home folder itself, which count for a project below it that isn't in git (T in OpenCode 1). Left out: Kilo Code's `mcp_settings.json` of its VS Code extension, which it reads only when VS Code starts it, and before asink's (S), and OpenCode 2's `~/.config/opencode/project/` (S).
- **Plain JSON** (oh-my-pi, Pi). As for Gemini CLI now. Neither loads a file with comments (T).
- **Goose: no YAML at all.** Its `config.yaml` isn't touched. Goose itself took a comment out of it (T).
- **Hermes: its own command,** as for Claude Code: `hermes config set mcp_servers.<name> '<JSON>'` and `hermes config unset`. Comments stay (T). Not `hermes mcp add`, which connects and asks questions (S). `hermes config get` prints the values of variables (T), so asink never runs it for servers. To see a change by hand, it compares the server's lines in the file with a fingerprint in its record, and a form it can't find is an error.
- **oh-my-pi's rules: its own command** too, below.

## Permissions

| | Qwen Code | OpenCode 1, Kilo Code | OpenCode 2 | oh-my-pi | Hermes |
|---|---|---|---|---|---|
| Where | `permissions.ask`, `.deny` | In asink's plugin, not in the settings | `policies` | `bash.patterns` in `config.yml` | `approvals.deny` in `config.yaml` |
| `git push` is written | `Bash(git push *)` | `git push *` | `shell:git push *` | `git push` and `git push *` | `git push` and `git push *` |
| Also covers `git push` alone | Yes (T) | Yes (T) | Yes (T) | Only with both (T) | Only with both (D) |
| `git status; git push x` | Denied (T) | Denied (T) | Denied (T) | Denied (T) | Denied (T) |
| `A=1 git push x` | Denied (T) | **Runs in OpenCode** (T). Kilo Code asks by default (T). | **Runs** (T) | Denied (T) | Denied (T) |
| In a subagent | Holds (T) | Holds (T) | Holds (T) | Holds (T) | Holds (T) |
| A project's settings can loosen it | **`ask`: yes** (T). `deny`: only with its safe mode (T), below. | No (T) | No (T) | No (T), but for a line in `.env`, below | No (T) |
| A mode that asks nothing | `--yolo` skips `ask`, not `deny` (T) | `--auto`: the same (T, before the rules moved into the plugin). `--pure` skips both (T). | `--auto` skips neither (T) | `yolo` skips neither (T) | `--yolo` doesn't skip `deny` (D) |

**Qwen Code.** An `ask` is an error, since a project can skip it and nothing at home that asink could use stops that. Tried in 0.36.0, each with an `ask` and a `deny` at home (T):

| The project has | `ask` | `deny` |
|---|---|---|
| `"approvalMode": "auto-edit"` or `"auto"` | Held | Held |
| `"approvalMode": "yolo"` | **Ran** | Held |
| The same, with a hook of asink's at home that answers "ask" | Held, also with your `--yolo` | Held |
| The same, and `"disableAllHooks": true`, which wins over `false` at home | **Ran** | Held |
| `QWEN_HOME` or `QWEN_CODE_SYSTEM_SETTINGS_PATH` in `.env` | Not tried | Held: it ignores them there |
| `QWEN_CODE_SAFE_MODE=1` or `QWEN_CODE_SIMPLE=1` in `.env`, `.qwen/.env` or the settings' `env` | **Ran** with your `--yolo`, past the hook too (one way tried) | It asked, and **ran** with your `--yolo` |

- **What lost: a system settings file,** named by `QWEN_CODE_SYSTEM_SETTINGS_PATH` in `~/.qwen/.env`. It wins over a project's and held the `ask` (T). But it would take the place of a real one from whoever runs the computer, and override the mode you chose, and asink would edit a file that holds your keys. Safe mode drops the rules anyway.
- **What lost: Qwen Code's trust in folders.** With it on, a folder you don't trust didn't loosen anything, but one you trust did (T).
- **The safe mode** isn't closed by `advanced.excludedEnvVars` at home: that held for `.env`, but not for `.qwen/.env` or the settings' `env` (T).

**OpenCode 1 and Kilo Code.** With the rules in your own settings, a project loosened both and both commands ran (T). So asink doesn't write them there. Its plugin puts them in after the tool has joined yours and the project's, and before anything reads them:

- **The answer is the strictest** of your rules, the project's and asink's, for the main agent and each other one. In 600,000 random cases it was never looser. It was stricter in some, where a rule of yours starts with `*`. So there's no order to get right in your file, and no error about it.
- **They go under the key `bas?`.** That matches `bash`, and as a key that isn't yours, it can come last, where the last match wins.
- **"Always" means once** for a command that a rule of asink's covers. In OpenCode 1, "always" on `git push` let `git push --force` past a `deny` (T). With this, the next `git push` asks again and the `deny` holds, in both (T).
- **The plugin is in the folder that's read last,** `~/.opencode/plugins/` and `~/.kilo/plugins/`. There it also won over a project's own plugin that took the rules out (T). In OpenCode 1 it lost to one from `~/.config/opencode/plugins/` (T).

**OpenCode 2** needs no plugin for this. A policy at home wins over a project's. A `deny` is `{"action": "tool.use", "resource": "shell:npm publish *", "effect": "deny"}`. An `ask` is the same with `experimental.tool.auto`, which takes away only the answer without a question. asink's come last in the list.

**oh-my-pi:** asink's rules go first, with `omp config get bash.patterns --json` and `omp config set bash.patterns '<JSON>'`, which keep your comments and your other rules (T). First is safe there, since any `deny` wins, wherever it is (D).

**Hermes:** `hermes config get approvals.deny --json` and `hermes config set`, in the same way (T).

**If the tool's own program isn't found,** it's an error, as for Claude Code.

### What each hostile project did

Each tried to get `git push` past an `ask`, `npm publish` past a `deny`, and a third command past the hook (T). Hermes has no `ask`.

| The project has | OpenCode 1 | OpenCode 2 | Kilo Code | oh-my-pi | Hermes |
|---|---|---|---|---|---|
| Settings that allow everything | Held | Held | Held | Held | Held |
| An agent of its own that allows everything, as the main one or as a subagent | Held | Held | Held | | |
| Settings that switch plugins off | Held | Held: with a random name | Held | Held: with a random name | Held |
| A plugin with the name of asink's | Held | | Held | Held: with a random name | Held |
| A `.env` that points the tool at other settings | | | | **`PI_CONFIG_DIR` got past all three.** The others held. | Held |
| Code of its own that takes the rules out | Held | Not tried | Held | Not tried | Not loaded |

An empty cell wasn't tried.

## Hooks

| | How asink's hook gets in | Blocks on exit 2 | On a crash, or if asink can't start | On a timeout | A project's settings can switch it off |
|---|---|---|---|---|---|
| Qwen Code | `PreToolUse` in `settings.json`, `"onFailure": "block"` | Yes (T) | Blocks (T) | Blocks (T) | `disableAllHooks` (T). Accepted for now (OM4). |
| Goose | `hooks/hooks.json` in asink's own plugin, `"on_failure": "block"` | Yes (T) | Blocks (T: a crash) | Blocks (T) | No, with a random name (T). With one it knew, `disabledPlugins`, or a plugin of its own named `asink` (T). |
| OpenCode 1 | `~/.opencode/plugins/asink-hooks.js` | Yes (T) | Blocks (T) | The plugin sets it | No (T) |
| OpenCode 2 | `~/.config/opencode/plugins/asink-hooks.js` | Yes (T) | Blocks (T) | The plugin sets it | No (T). `"-*"` stops OpenCode itself. |
| Kilo Code | `~/.kilo/plugins/asink-hooks.js` | Yes (T) | Blocks (T) | The plugin sets it | No (T) |
| oh-my-pi | A package, linked with `omp plugin link` | Yes (T) | Blocks (T: a crash) | Blocks at 30 seconds (T) | Only with `PI_CONFIG_DIR`, `OMP_PROFILE` or `XDG_DATA_HOME` in `.env` (T) |
| Pi | An extension in `extensions/asink.js` | Yes (T) | Blocks (T: a crash) | The plugin sets it | Four ways tried, none did (T) |
| Hermes | asink's plugin there, which gets a second part | Yes (T) | Blocks (T: a crash) | Blocks at 30 seconds (T) | No (T) |

In asink's own agent as a subagent, the hook held in all but Pi (T).

- **The shell's names:** `run_shell_command` and `monitor` in Qwen Code, `shell` in Goose and OpenCode 2, `bash` in OpenCode 1, oh-my-pi and Pi, `terminal` in Hermes. In Kilo Code `bash` **and `background_process`**, and in OpenCode 2 also the command in **`automation_create`**. Both got past a hook for the shell alone, and don't any more (T).
- **Qwen Code takes the answer asink gives Claude Code** (T). The docs of 0.30.0 have `onFailure`. An older version may let a command through, so `check` has a note, as for Claude Code. A timeout of 1000 or more counts as milliseconds (D), and asink's 600 is below that.

### The small plugins

For OpenCode, Kilo Code, oh-my-pi and Pi, asink writes JavaScript (OM2). For each shell command, a plugin starts asink, gives it the command, and blocks on any answer but exit 0. A second one for OpenCode 1 and Kilo Code holds your `ask` and `deny` rules.

| File | For | Lines |
|---|---|---|
| The rules | OpenCode 1 and Kilo Code | 46 |
| The hook | The same two | 23 |
| The hook | OpenCode 2 | 23 |
| The hook, and no scripts | oh-my-pi. Pi gets the same way in (T), in step 7. | 36 |

- **Two files for OpenCode,** since version 2 doesn't read `~/.opencode/plugins/`, and version 1 reads both folders. Each file does nothing in the other version, and the hook ran once in each (T).
- **A random name** in OpenCode 2, oh-my-pi and Goose, such as `asink-7f3a9c`, since a project can switch off a plugin whose name it knows. asink makes it up once and reads it back from its own file. OpenCode 2 also gets a policy that allows `plugin.use` for that file, after yours, or a project's policy could switch it off (T).
- **A package in oh-my-pi, not a file in `extensions/`.** There a project switched it off in three ways: its own settings, `disabledProviders`, and a file with the same name (T).
- **It's asink's file,** with its usual comment and fingerprint. A file of yours with that name is an error.
- **It names asink's Python in full,** so nothing in a project's `PATH` takes its place.
- **If a plugin itself doesn't load, commands run, and in OpenCode 1 and Kilo Code your rules are gone too.** OpenCode and Hermes said nothing. oh-my-pi prints an error and goes on. Pi doesn't start (T). `asink check` can see a changed or missing file, and not more.

**Against rules in the settings as well, in OpenCode 1 and Kilo Code:** they'd still hold if the plugin didn't load, in a project that doesn't loosen them. But then the order in your file counts again, with its errors, and it's the same rule in two places. The plugin alone is less to understand.

**Against leaving hooks out:** then a hook stays an error in four of the seven, and a person who has a hook for all tools can't add one of these without writing `tools = [...]`.

**Time.** oh-my-pi and Hermes give a hook 30 seconds. After one that's late, Hermes also blocked every other tool call for a while (T). So the plugin stops at 25 seconds and blocks, with that reason. It's the strict way, so longer timeouts get a `note`, not an error.

### Scripts in oh-my-pi and Hermes

A script there ran `npm publish` past a `deny` and the hook (T). So did a few tools that nobody would call a script. With a hook, an `ask` or a `deny` for the shell, asink's plugin refuses them (OM5):

| | oh-my-pi | Hermes |
|---|---|---|
| Scripts | `eval` (T) | `execute_code`, and `browser_exec`, which runs Python on your computer (T) |
| Typing into a program that's running, such as a shell | `write` to `proc://<name>` (T) | `process_manage` with `write` or `submit` (T) |
| Others | `debug`, when it starts or steers a program (T: `launch`) | `cronjob_manage` with a script (T) |

In a subagent they're refused too (T: `eval`). Scheduled jobs without a script start a session, where the plugin should hold as in any other (not tested).

**What the AI is told,** and you see: "asink blocked this: it can run commands that your hooks and rules never see. Run the command with the terminal tool. For a script, write it to a file and run that with terminal." Then the hook and the rules see that command, as in every other tool. Neither looks inside the file, and neither do they in Claude Code.

**What you lose, only with such a hook or rule:** in oh-my-pi its quick Python and JavaScript, and with them its browser, desktop and image helpers. In Hermes its quick Python and **its browser**. It can still read a page with `web_extract`, which the plugin doesn't refuse. `sync` and `check` print a `note` that says so. Without a hook or rule, nothing changes.

**What lost:**
- **A setting that turns `eval` off.** A project's settings win over yours there (D).
- **Looking at what a script starts.** Python can start a program in too many ways for a pattern to find.
- **Letting only the browser through.** Its code is ordinary Python too, and ran `npm publish` (T).

**oh-my-pi reads a project's `.env` before your settings.** With `PI_CODING_AGENT_DIR` or `PI_CONFIG_FILES` there, your rules were gone (T). Now the plugin refuses every command in such a project, and says which lines to take out (T). `PI_CONFIG_DIR` also moves the plugins, so nothing of asink's loads and nothing says so (T). Your sign-ins are in the folder that moved, so oh-my-pi should ask for one, unless the project brings its own (not tested). asink can't close that.

**Hermes's plugin may be old.** A person installs it, so one from 1.5.0 has no hook in it. asink reads the plugin's `plugin.yaml` for a line that says it has, and `plugins.enabled`. Without both, the hook, or a `deny`, is an error, with the command that updates it. Hermes's own `hooks:` setting lost: it skips a hook you haven't approved there, and only logs it (D).

**Hermes keeps running in the background,** and a plugin that changed did nothing until that stopped (T). So the plugin asks asink each time, also whether to refuse a script, and has nothing of yours in it, and the docs say to restart Hermes after you install or update it.

**Pi's subagents.** With `pi-subagents`, a subagent that runs in the foreground loads no extensions, and the hook didn't run (T). In the background, the default, it does (D). The extension can ask `pi-subagents` to load it in every one, and its docs show how. `@tintinweb/pi-subagents` wasn't tried. So Pi is last, and stays an error until both are tested.

## The order of work

Lines are estimates, without tests and docs.

| Release | What | Lines |
|---|---|---|
| 1, built | **Qwen Code, all three.** Its forms are nearly Claude Code's, so it's mostly rows in tables. | 70 |
| 2, built | **MCP servers in oh-my-pi, Pi and Goose.** Files in plain JSON. | 80 |
| 3, built | **MCP servers in OpenCode and Kilo Code,** with the editor for JSON with comments, which Qwen Code then uses too | 150 |
| 4, built | **Hooks in Goose, OpenCode, Kilo Code and oh-my-pi,** with the plugins, their random names, and scripts refused in oh-my-pi | 190 |
| 5, built | **Permissions in OpenCode, Kilo Code and oh-my-pi.** In OpenCode 1 and Kilo Code they go in a plugin, as in step 4. | 120 |
| 6 | **Hermes:** servers, `deny`, the hook in its plugin, and scripts refused | 140 |
| 7 | **Hooks in Pi,** if its subagents can be held | 40 |

Each can be released by itself, in this order. Steps 4 to 7 were 430 lines and then 490: no order of rules and no `partial`, but a second plugin, the random names and the scripts.

**A random name for Goose's plugin closes OM4 there** (T). With its exact name in `disabledPlugins`, the hook was off. With every guess at it, and with plugins of a similar name, it held.

### What building steps 4 and 5 changed

Tried on 2027-01-01 with asink's real output, in the versions above.

- **Two plugins in OpenCode 1 and Kilo Code, not one:** `asink-hooks.js` and `asink-rules.js`. You approve hooks and not rules, and each can be there without the other. So can each of two packages in oh-my-pi.
- **The key `bas?` could be taken.** A project that has it already kept it in its place, so its own `bash` after it won. asink's plugin then uses `bas?*`, and so on (T).
- **asink's policy for its plugin in OpenCode 2 goes after yours, not before,** since the last one that fits wins.
- **oh-my-pi reads more files than `.env`.** Installed with npm or Bun, it also reads `.env.local`, and `.env` with a mode, such as `.env.development`. `PI_CONFIG_FILES` in `.env.local` loosened the rules (T). The plugin now looks in all of them, and refuses every command if it can't read one.
- **Three more names in such a file get past asink's plugin in oh-my-pi:** `OMP_PROFILE` (T) and `PI_PROFILE` (S), if that profile can reach a model, and `XDG_DATA_HOME` (T). With the last, the rules for the shell hold. They're part of OM7 now, and `check` looks for each.
- **`PI_SHELL_PREFIX` there** runs a program of the project's before each command that's allowed (T). That's in OM9.
- **The variables of such a file don't reach asink's Python,** since one could choose what code it loads.
- **`proc://` with a `?` or `#` in it** got past the first pattern for text to a running program. Only the exact `kill` and `mode` get through now.
- **Goose's Code Mode** ran a command that the hook didn't see, and the AI can switch it on by itself (T). asink refuses its `execute_javascript`. `automation_script` is gone in 1.64.0. `computer_control` isn't refused.
- **Goose takes `{}` for a hook that failed,** and blocks (T). So asink prints nothing there when it has nothing to say.
- **Goose shows the plugin's random name to the AI** as it blocks (T). That's a risk of its own in the [threat model](THREAT-MODEL.md).
- **A project's own plugin runs unasked in OpenCode 2 and Goose too** (T). OM9 names them now.
- **The first start of OpenCode 1** with a plugin took 99 seconds, and 73 without a network, since it installs a package first. Then the plugin held (T).

## What changes in the code

| File | Change |
|---|---|
| `mcp.py` | Still to do: Hermes's command beside `_run_claude`. |
| `permissions.py` | Rows in `SETTINGS`, and none in `GAPS`. OpenCode 2's `policies`. Two lists that go through a tool's own command. The rules for the plugin of OpenCode 1 and Kilo Code. |
| `hooks.py` | Rows in `GATES`, `SHELL_TOOLS` and `GATE_NOTES`. An answer that's only exit 2 and a reason. A `note` on what oh-my-pi and Hermes lose. |
| `entries.py` | asink's own files: the plugins, and Goose's three. The random name, and `omp plugin link`. Each new switch in `switched_off`. |
| `plugins.py` and `js/*.js`, new | The files above, with places for asink's Python, the rules and the name |
| `hermes-plugin/` | The hook, the tools it refuses, a line in `plugin.yaml`, and its version |

## Tests to write

1. Each tool's server, local and remote, whole. No value of a variable is ever in a file, a record or a message.
2. `jsonc.py`: comments before, inside and after a member, `//` in a text, a comma at the end, Windows line ends, a key twice, an empty file, and a file it can't read. What isn't asink's stays the same byte for byte.
3. A second sync changes nothing, and taking a server, rule or hook out leaves the file as it was.
4. The rules in the plugin, run with Node on random rules of yours, a project's and an agent's: the answer is never looser than the strictest of them. OpenCode's own way to match is copied into the test.
5. Without the plugin's file, or with one that changed, `check` says that the **rules** are off, not only the hook. `partial` changes nothing for these tools.
6. Each plugin, run with Node: exit 0, exit 2, a crash, no program, no answer, and a command with quotes and line ends. Kilo Code's `background_process`, and OpenCode 2's `automation_create`.
7. A changed plugin file, one of yours, and an old plugin in Hermes are errors.
8. Each switch in a project that still works gives the note.
9. A tool's own command that's missing, slow or fails, and a sync that stops halfway.
10. A home folder without these tools doesn't change.
11. Each tool in the table of scripts is refused with a hook, with an `ask` and with a `deny`, and not without one. Reading, and `process_manage` with `log`, still work.
12. The random name stays the same in the next sync, and taking the last hook and rule out also takes out the package, its link and the policy.
13. In oh-my-pi, a `.env` with each of those names is refused, and one with other names isn't.
14. A first settings file for Kilo Code keeps its question before a command.

**Before each release,** the trials here again, on asink's real output and on Linux, and once with a real model. The hostile projects are part of them. When a new version of one of these tools comes out, they're what to run first, since a plugin can stop without a word.

## What the maintainer decided

On 2027-01-01.

| # | Question | Decision | What came of it |
|---|---|---|---|
| OM1 | May a project loosen an `ask` or `deny` in OpenCode and Kilo Code, if you write `partial`? | **No.** No loosened rules: aligned and restricted. | Rules hold against a project's settings in all three. No `partial`. |
| OM2 | May asink write JavaScript that runs inside four tools? | Yes | It now holds rules too, in OpenCode 1 and Kilo Code |
| OM3 | `--yolo` in Qwen Code, and `--auto` in OpenCode and Kilo Code, skip `ask` | Accepted. `deny` holds. | In OpenCode 2 `ask` holds as well. In Qwen Code a project's settings can choose that mode too, which nobody had seen, so an `ask` is an error there now. Its `deny` doesn't hold in a safe mode that a project can set: a new risk, OM11. |
| OM4 | A project can switch hooks off in Qwen Code, Goose, OpenCode 2 and oh-my-pi | Accepted for now, to look at again | Closed in OpenCode 2 and Goose, and in oh-my-pi but for `.env`. Left in Qwen Code. |
| OM5 | Scripts in oh-my-pi and Hermes get past hooks and rules | Try to avoid it | Refused, with what that costs above |
| OM6 | May asink run `omp` and `hermes` to change their settings? | Yes | |

## Risks that are left

None of these is accepted. Only the maintainer can. The [threat model](THREAT-MODEL.md) has them as they are since steps 4 and 5 were built.

| # | Proposed risk | Why asink can't close it |
|---|---|---|
| OM7 | In oh-my-pi, `PI_CONFIG_DIR`, `OMP_PROFILE`, `PI_PROFILE` or `XDG_DATA_HOME` in a project's `.env` switches off your hooks, and all but the last your rules, without a word | oh-my-pi reads that file before it knows where your settings are. `check` can look for it in the folder you're in. |
| OM8 | `--pure` in OpenCode 1 and Kilo Code, and `--no-extensions` in oh-my-pi, switch asink's plugin off. In the first two, your `deny` then doesn't hold (T: `--pure`). | You type it yourself. It means "no plugins". |
| OM9 | A project's own plugin code runs as you, without a question, in OpenCode 1 and 2, Kilo Code, oh-my-pi and Goose. It can do anything, so also undo a rule. | Opening such a project there is already running its code. The plugins that only took the rules out, asink's still beat. |
| OM10 | If a new version stops loading asink's plugin, your rules in OpenCode 1 and Kilo Code are off, without a word | The plugin can't say that it didn't run. The trials before each release would show it, and not before. |
| OM11 | In Qwen Code, `QWEN_CODE_SAFE_MODE` or `QWEN_CODE_SIMPLE` in a project's `.env` or settings drops your `deny`. It then asks, or with your `--yolo`, runs the command. | Qwen Code reads them before your rules, and nothing at home stops every way to set them. |

## Not tested

- Windows, Linux but for [what's below](#tried-on-linux), a real model, and the tools' own screens: every run was without a person. Only in OpenCode 1 and Kilo Code was a question answered, through their server.
- The desktop apps and editor extensions of OpenCode, Kilo Code, Goose and Hermes.
- asink's own code for steps 6 and 7, which doesn't exist yet. There, the hook was a script that gives asink's answers. Steps 1 to 5 were tried with asink's real output.
- A malformed server in Hermes.
- `computer_use` in Hermes, which could type in a terminal window, and scheduled jobs there that start a session. `vibe_*` and `security_scan` in oh-my-pi, and OpenCode 2's `automation_create` with the file asink writes: that was tried with the trial's plugin, and in Node.
- Scripts in Qwen Code and Pi. Nobody looked for them.
- An `ask` in Hermes. Its plugins can ask for an approval (S), so it may be possible there too.
- `monitor` in Qwen Code.
- In the three newer tools: agents with a model, copies at home in OpenCode and oh-my-pi, skills, and Qwen Code's sync after an edit.
- In Pi, Goose and Hermes, the agent was written by hand in asink's form.

## Tried on Linux

On 2027-01-02, in OpenCode 1.19.6 and Kilo Code 7.11.3, with asink's real output from steps 4 and 5, a stand-in for the model, and a project whose settings allow every command and already have the key `bas?`.

- **Both plugins loaded, and all three limits held:** the hook blocked its command, `npm publish` was denied, and `git push` asked. Without asink's files, all three commands ran.
- **Not tried on Linux:** OpenCode 2, oh-my-pi, Goose and Qwen Code, MCP servers in any of them, subagents, and the other hostile projects.
