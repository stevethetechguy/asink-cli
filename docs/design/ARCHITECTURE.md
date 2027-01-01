# asink architecture

How asink 1.5.0 is put together, and why, for someone about to change its code. How to use asink is in [docs/](../agents.md), what can go wrong is in the [threat model](THREAT-MODEL.md), and the plans are in [Next](#next). When the structure changes, change this page.

This is the short version. The long one, with how each decision was reached, the options that lost and the tests in the real tools, is [ARCHITECTURE.md at v1.2.0](https://github.com/stevethetechguy/asink-cli/blob/v1.2.0/ARCHITECTURE.md).

## Overview

You write your agents once, in `.asink/agents.toml`. asink writes a copy of each into the folder and format of every coding tool you use: Claude Code, Codex, Gemini CLI, Grok Build, Antigravity, OpenCode, Qwen Code, Kilo Code, Pi, oh-my-pi, Goose and Hermes. A hook in each of the first five, and in Qwen Code, runs `asink sync` when a session starts and after the AI edits a file. You commit the copies, so a fresh clone works with no asink installed.

In your home folder, `~/.asink/` does the same for every project. MCP servers, hooks and permissions can be defined only there.

asink is a small command-line program. It runs once per command, with no background process, and every command has one shape:
1. Read asink's files.
2. Work out every change, and check them all (`plan()`).
3. Make the changes (`_apply()`), or make none and say why.

**What it's built for** is an assumption, not a measurement: tens of agents, one person or a small team, one project per run. A sync runs at every session start and after every edit by an AI, so it should stay well under 100 ms. `asink hook` runs before every shell command, and adds about 29 ms to a script's own time.

**What lost:** a watcher that's always on. It has to be installed and supervised on three systems, and it can't tell the AI about an error, which a hook can. A plugin for each tool lost too: it's 12 programs for one change of format. Hermes is the exception, since it reads no files that define agents: a small plugin in `hermes-plugin/` does it there (OS15).

| Diagram | Shows |
|---|---|
| [`01-context.puml`](diagrams/01-context.puml) | asink, and the people, tools and servers around it |
| [`02-components.puml`](diagrams/02-components.puml) | The modules, and which imports which |
| [`03-data-model.puml`](diagrams/03-data-model.puml) | asink's files, and what each holds |
| [`04-sync-sequence.puml`](diagrams/04-sync-sequence.puml) | A sync from a tool's hook, with its errors |
| [`04-hook-sequence.puml`](diagrams/04-hook-sequence.puml) | A hook of yours that can block a command |
| [`05-mcp-sequence.puml`](diagrams/05-mcp-sequence.puml) | MCP servers, in a sync at home |
| [`06-import-sequence.puml`](diagrams/06-import-sequence.puml) | The order in which an import writes |
| [`07-packages-sequence.puml`](diagrams/07-packages-sequence.puml) | Adding and updating a package |
| [`08-links-sequence.puml`](diagrams/08-links-sequence.puml) | How git reads a package from a link |

They're PlantUML. Render them with `plantuml docs/design/diagrams/*.puml`.

## The modules

They're in `src/asink/`. Each imports only from those above it, so no import goes in a circle.

| Module | What it does | If it fails |
|---|---|---|
| `paths.py` | Knows where asink's files and each tool's are, and reads, writes and names them safely. It finds the project, and keeps every change inside it. | An error, before anything is opened or changed |
| `source.py` | Reads and checks `agents.toml`, `config.toml` and the packages' text. It holds the tables of what each tool can grant and limit (`GRANTS`, `LIMITS`). | Every problem, in one error |
| `hooks.py` | Checks, approves and runs the hooks you write, and writes the sync hook's reply. | It blocks the command |
| `skills.py` | Checks your skills, and works out Claude Code's copies. | One problem for each skill |
| `jsonc.py` | Changes settings with comments as text, and reads each change back. No other module knows about comments. | That file stays as it was |
| `entries.py` | Puts asink's entries in each tool's settings, takes them out, and builds the command they run. | That file stays as it was |
| `plugins.py` | Writes asink's own plugins, for the tools that take a hook or a rule only from one, and runs `omp`. | That plugin stays as it was |
| `importer.py` | Reads agents in the tools' own formats, and works out what each would gain or lose. | That agent is left out, and named |
| `mcp.py` | Checks MCP servers, and changes each tool's settings for them. | No server changes, but the agents are synced |
| `permissions.py` | Checks permission rules, and puts them in each tool's own rules. | No rule changes, but the rest is synced |
| `links.py` | Reads a package from a git repository, under limits. | Nothing changed, and nothing left running |
| `packages.py` | Shows a package's text and changes, asks, and writes them. | Stopped halfway, `asink update` finishes |
| `cli.py` | Has the commands, `plan()`, the text of each copy, and the checks of limits and links. | One line for each problem, exit 1 |

- **`packages.py` imports `links.py` only once it has a link to read,** so `sync`, `check`, `watch` and the hooks can't start git.
- **`__main__.py` runs `asink hook` before it imports `cli.py`.** That path loads neither questionary nor `urllib`. If asink's own code can't load, it still blocks.
- **Tables hold what each tool does,** so a change in a tool is a change in a row: `TOOLS`, `FORMATS` (each form of a copy) and `HOOK_FILES` in `paths.py`, `GRANTS` and `LIMITS` in `source.py`, `GATES`, `PLUGINS`, `SHELL_TOOLS` and `SCRIPT_TOOLS` in `hooks.py`, `SERVER_FILES` and `VARIABLES` in `mcp.py`, `SETTINGS`, `ORDERED` and `OWN_FILES` in `permissions.py`. Each row has a test.
- **A tool added after the first five** (`FIRST_TOOLS`) is looked at only once you choose it, so an upgrade changes nothing in other projects.
- **Standard library plus questionary.** Python 3.12.11 or later, but not 3.13.0 to 3.13.3, which lack `os.path.ALLOW_MISSING`.

## Files and data

| File | Holds | Committed |
|---|---|---|
| `.asink/agents.toml` | `[agents.<name>]`, `[skills]` and `[packages.<name>]`. At home, `[mcp.<name>]`, `[hooks.<name>]` and `[permissions.<name>]` too. | yes |
| `.asink/agents.local.toml` | Agents for your machine only. Their copies have `.local` in the name. In a project only. | no: asink adds `.gitignore` lines |
| `.asink/config.toml` | `tools`, and `[package]` if the project is one | yes |
| `.asink/agent-packages/` | Each package's text, and `lock.toml` | yes |
| `.asink/imported/` | The originals that an import replaced | no: it has its own `.gitignore` |
| `~/.asink/hooks/` | The scripts your hooks run | |
| `~/.asink/mcp.json`, `~/.asink/permissions.json` | Which servers and rules in the tools' settings are asink's | |
| `~/.local/state/asink/` | `home-hooks.json`, the hooks you approved. `codex-place.json`, the entry you reviewed in Codex. `hosts.json`, the hosts you said yes to. | never: they're for one machine |

- **An agent** has the fields in `FIELDS` in `source.py`, and [docs/agents.md](../agents.md) explains them. `readonly` is the older way to write a limit. It still works, and the docs teach only `can`.
- **An unknown field or section is an error,** so an older asink stops at what it doesn't know, and never writes a weaker copy. There's no version number for the format. The error says that a newer asink may know the name (`NEWER`).
- **A copy is a pure function** of the agents files, `config.toml`, the packages' text and whether the root is your home folder.
- **A copy path is unique whatever its case,** since macOS and Windows see `Reviewer.md` and `reviewer.md` as one file.
- **A copy lives as long as its agent and tool do.** Take out either, and the next sync removes it. In the folder of a tool after the first five, that's only an unchanged copy with exactly the lines that this tool's copies have, by `fields` in `FORMATS`: OpenCode's have `mode: subagent`, Qwen Code's `# For Qwen Code`, Kilo Code's `mode: subagent` and `# For Kilo Code`, Pi's `# For Pi`, oh-my-pi's `# For oh-my-pi`, Goose's `# For Goose`, and Hermes's `# For Hermes`. Files that you put there yourself stay. asink's hooks go from such a tool's settings only if they run after that tool's own edits, by its matcher in `HOOK_FILES`.
- **Everything asink reads has a limit:** 1 MiB for an agents file, 50 parts in a TOML key, 1,000 files and 16 MiB for skills or hook scripts. `load_toml` is the only caller of `tomllib`, whose time grows with the square of a key's parts.

## Rules that every change keeps

| # | Rule |
|---|---|
| I1 | There's one source, and nobody edits a copy. |
| I2 | asink changes and removes only what it wrote. Yours stays, even with the same name. It knows its files by their header, its hook entries by their command, and its servers and rules by a record. The exception is `asink import`, which saves the files you choose, then replaces them. |
| I3 | Everything is checked first. An error writes nothing. |
| I4 | A setting means the same in every tool, or it's an error that says how to fix it. Only permissions can accept a gap, by name. |
| I5 | Nothing looks stricter than it is. |
| I6 | A project's file never gives power. |
| I7 | What runs a program or skips a question in every project changes only when a person runs asink by hand. |
| I8 | No secret is written, only names of variables. |
| I9 | A fresh clone works without asink. |
| I10 | `sync` prints each change, `check` finds what's out of date, and a second sync changes nothing. |
| I11 | A project's sync never writes outside the project. |
| I12 | A file that the tools already share is left alone, such as `AGENTS.md` and `.agents/skills/` itself. |

- **Files.** Every read of `.asink/` and every change goes through `_inside`, which refuses a symlink out of the project or into `.git`. At home, links are fine, since people link their dotfiles.
- **A new path in a project** goes in `PROJECT_PATHS` in `cli.py`. `_check_ways` then reads each link on the way before anything is opened, since on Windows, opening a network path can sign you in to another computer.
- **Writing.** `_apply` writes each file whole, through a temporary one, and removes files first. It isn't atomic across files, but the next sync puts the rest right.
- **Messages.** A name or path from a file goes through `_named`, and a printed line through `shown`, so a hostile file can't add lines or terminal codes. A key pasted where a name belongs isn't repeated (`_safe`).
- **Text in an agent, a skill or a package** can't have characters that an AI reads and you can't see (`HIDDEN`).
- **The network** is used only by `asink upgrade`, and by `add` and `update` for a link.

## Contracts

What users can count on until 2.0.0 is in [docs/stability.md](../stability.md): the formats, the commands, the exit codes and the folders, but not the exact text of a copy. Approved by the owner on 2026-12-26.

### Commands

What each command does is in [docs/commands.md](../commands.md).

| Exit code | Means |
|---|---|
| 0 | All is well. `sync --hook` always gives this, whatever is wrong in your files. |
| 1 | Something needs you, and asink says what |
| 2 | asink doesn't know the command or option, or you gave none. For `asink hook`, the command is blocked. |
| 70 | A bug in asink, with a traceback (`BUG`) |
| 130 | Ctrl+C |

- **An option needs its whole name** (`allow_abbrev=False`), so a new option can't change what a short one meant.
- **`find_root`** gives the nearest folder above with a `.git` or `.asink/` that you own. That's never your home folder, unless you're in it.
- **Only a person in a terminal** can run `import`, `add`, `update` and `approve` to the end, take out a hook entry or loosen a permission. `by_hand()` looks for a terminal, and `ai_mark()` for variables that AI tools set. An AI that sets out to get past both can.
- **`asink upgrade` changes nothing on Windows,** since a running asink can't be replaced there. It prints the command.

### Copies

Where each goes is in [docs/files.md](../files.md).

- **The header** says which file the copy comes from, and has a fingerprint: the first 12 hex digits of the copy's SHA-256, taken with that place left blank. Without a header, the file is yours. With one that doesn't match, someone edited it, and both are errors.
- **Values are JSON strings,** which YAML and TOML read back exactly. So no library is needed, and no value can add a field.
- **The instructions** get `\n` line ends, and lose spaces at line ends, since whitespace fixers would take those out of a copy.
- **A model** goes in as you wrote it. A tool with none gets `model: inherit`, or no line in Codex, OpenCode, Kilo Code, Pi, oh-my-pi, Goose and Hermes. Claude Code's `inherit` stays, though Goose takes it for a model's name, and the agent fails there: without it, a limited agent would run in Goose, with no limits.

### Limits

An agent's `can`, `mcp` and `readonly` become settings that the tool enforces. If a tool can't enforce one, it's an error before any file changes. [docs/agents.md](../agents.md#what-each-tool-can-enforce) has the table users see, and `LIMITS` is the one that counts.

- **An exact list of what's allowed,** never of what's denied. A tool that a later release adds is then withheld.
- **MCP servers are withheld too,** but for those that `mcp` names. Codex and Antigravity can't do that, so they take no agent with a limit.
- **Grok Build has one limit, `readonly: true`.** It refuses edits, commands, MCP servers and starting agents together, and leaves the web on. So it takes `readonly` and `can = ["web"]`, and no more.
- **OpenCode takes no agent with a limit** (OS3). An agent's own permissions come after yours there, and the last match wins, so a limit would loosen your own rules. A name of one of its own agents (`own_names`) is an error too, since a copy would replace it. Kilo Code, which is made from OpenCode, is the same in both.
- **Kilo Code fills in `{env:NAME}` and `{file:path}`** in an agent's instructions, or doesn't load the agent. So such text is an error there (`fills` in `FORMATS`), and no other (OS11).
- **Pi takes no agent with a limit** (OS12). An extension runs its agents, and asink can't see which one. One of the two tested keeps an exact list of tools, and the other adds every MCP server's.
- **oh-my-pi and Goose take no agent with a limit either** (OS13). In oh-my-pi, every tool that an extension adds stays on. Goose ignores every limit.
- **Hermes takes none either** (OS15). It can narrow an agent only to whole sets of tools, and the one that reads files also writes them.
- **Grok Build and Goose read Claude Code's copies too** (`READS_CLAUDE`), so an agent that goes to Claude Code and not to them turns up there without all its limits (`loose_in`). A package's agent needs your yes, or your `tools`, for that. It counts for both, since `tools` says where a copy goes and not who else reads it, so `init` names the agent when you choose either one, and `check` always does. For your own, a note names them if you use Goose. For Grok Build alone, only the docs say it.
- **Qwen Code keeps an exact list, but takes no `mcp` with it** (OS8). It gives an agent a server's tool only by its full name, which asink can't know. A name or instructions it loads no agent with (`refuses` and `shortest` in `FORMATS`) are an error, since it says nothing itself.
- **An empty list is never written,** since in Qwen Code and Grok Build it means every tool.
- **`can = ["agents"]`** lets an agent start others, in Claude Code and Qwen Code only. A started agent has its own limits, not its parent's. The docs and the threat model say so.
- **Order in `LIMITS`:** an error gives a tool's first gap, so those that no change to `can` would fix come first.
- **A wrong row is the worst mistake here.** It writes a copy that looks limited and isn't, into every project that upgrades.

**A link can lead one tool to another's copies,** and it may ignore their limits. So before any change, asink stops in three cases (`_check_links`, `_check_reach`):
- Two copies that differ would be one file.
- A tool would read another tool's copy of a limited agent.
- A tool would read an old copy of a limited agent in a subfolder, or in an older folder that it still reads, such as OpenCode's `.opencode/agent/` (`older` and `tops` in `FORMATS`), or anywhere that Pi's extensions look in `.agents/` (`others`, `_passed_over`), or in Goose's other folders. Claude Code's own copies are no error for Grok Build and Goose, which read them anyway: that's what the note and the yes are for.

It follows every link in the tools' folders of agents, up to 10,000 files and folders each. Gemini CLI's, Qwen Code's, oh-my-pi's, Goose's and Hermes's subfolders are left out, since they don't read them. An agent in an older folder with a copy's name is an error too (`_check_older`), since OpenCode 1 takes either one, by chance, and Kilo Code may take that one, or mix the two. For Pi it's one only at home, for a file in `~/.agents/`, since in a project the copy wins. In Goose it always does.

### Sync hooks

`asink init` adds an entry to each tool's settings, from `HOOK_FILES`. It runs `asink sync --hook <event>`. OpenCode, Kilo Code, Pi, oh-my-pi, Goose and Hermes get none (OS4, OS13, OS15), and `init` says so. It also says that Pi needs an extension for agents, and Hermes asink's plugin. In a project, `init` also says that Qwen Code asks you to approve the hook (OS9).

- **Only `init` adds or removes these entries.** `asink sync --global`, run by hand, rewrites those that are out of date. A hook never changes an entry, since the asink in a session could be a project's own.
- **In a file, only entries with asink's exact command are asink's.** In one of those, asink owns the command and the matcher, and a field you add stays.
- **The hook never fails.** It exits 0, and prints nothing, or the problem as JSON in the tool's form (`hook_reply`). It passes on at most three problems.
- **At the start of a session,** a global hook also says that something at home is out of date. That goes to you, and not to the AI.

**The global command** is `<python> -I -m asink sync --global --hook <event>`, with the full path of asink's Python. A bare `asink` could be a program in a project's folder.
- **`-I`** ignores `PYTHONPATH`, the current folder and your user packages. So an asink from `pip install --user` can't be used there.
- **On Windows,** each tool runs hooks in another shell (`HOOK_SHELLS`), and no quoting is right in all of them. A path with a space goes through cmd.exe for Codex, and becomes `asink` by name where only PowerShell or Git Bash run it, since neither looks in the current folder. For Qwen Code, which may use any of the three, it's an error (OS10).
- **Before it writes one,** asink checks that the command prints this version, and that asink isn't in uv's or pipx's cache or in the project.
- **`python` and `python3` in one folder count as the same** (`_kept`), since uv switches between them on an upgrade, and Codex skips an entry that changed.

### Hooks

What a script gets, and what it can answer, is in [docs/hooks.md](../hooks.md). There's one kind: at home, before a shell command, block or say nothing. It works in Claude Code, Codex, Grok Build's Terminal UI, Antigravity, OpenCode, Qwen Code, Kilo Code, oh-my-pi and Goose, on macOS and Linux. Gemini CLI is an error until a real run there (H4), and so are Pi and Hermes, which are designed in [open-tools-more.md](open-tools-more.md). The rest is in [more-hooks.md](more-hooks.md).

A hook catches mistakes, such as an AI running `git push --force`. It isn't a security boundary. A project's own settings can switch your hooks off in Claude Code, Codex, Antigravity and Qwen Code, and its `.env` file in oh-my-pi, and the tool may not tell you. The AI can also get around a hook. In a project you don't trust, use the tool's own permissions and sandbox.

[`04-hook-sequence.puml`](diagrams/04-hook-sequence.puml) shows a run. The tool starts `asink hook --global <tool> before-tool`. asink checks the approval, reads the tool's input, runs each hook that matches, and answers in the tool's own form.

**It fails closed for as long as it runs:**
- **Anything unexpected blocks:** a script that crashes, is slow or gives an odd answer, a tool name asink can't place, an input it can't read, a bug in asink. One catch-all covers `BaseException`.
- **A deadline covers the whole run:** 3 seconds for asink, plus the scripts' own timeouts, up to 590 in all. The entry's timeout is always 600 seconds, since a tool that gives up first lets the command through.
- **One writer, under a lock.** Two answers would read as none.
- **asink never approves a command.** "Nothing to say" leaves the tool's own rules in charge.
- **If asink can't start,** the tool decides: see [How the tools differ](#how-the-tools-differ).

**How a script runs:**
- **No shell.** `run` is a list, and the tool's input goes only to stdin. It's text that an AI chose.
- **Its program** is found when you approve the hook, in full paths on your PATH only, never in the current folder. That path is recorded and used.
- **In a group of processes of its own,** with files for its input and output, so one it leaves behind can't keep asink waiting.
- **`cwd` in its input** is the folder the tool names, never asink's own, since Antigravity runs a global hook in `~/.gemini/config`.

**The entries** come from `GATES` in `hooks.py`:
- **All of such an entry is asink's.** `sync --global` takes out a field you add, since one such as `async` would let commands through.
- **In Antigravity's file, it has a group of its own** with a random name, since a project can switch a group off by its name. asink never prints it.

**asink's own plugins** (`PLUGINS`, and `plugins.py`) do it in the tools that take no such entry. In OpenCode, Kilo Code and oh-my-pi they're small files in JavaScript, from the templates in `js/`. In Goose it's an entry from `GATES`, in a plugin of asink's own.
- **Each starts asink's Python by its full path,** gives it the command as JSON, and blocks on anything but exit 0. A value goes into a template as JSON, so nothing in it can end a string.
- **They have a header and a fingerprint,** as the copies do. A file of yours with that name is an error, and so is one that changed.
- **A random name** in OpenCode 2, oh-my-pi and Goose, since a project can switch off a plugin whose name it knows. asink reads it back from its own file, and prints `*` for it. OpenCode 2 also gets a policy that lets it load that file, after any of yours on plugins.
- **oh-my-pi's is a package,** linked with `omp plugin link`. asink reads oh-my-pi's list to see whether it's still linked, and runs `omp` only to change that, in your home folder, without the variables that would have it change other settings.
- **What would run commands that no hook sees is refused:** `eval`, `debug` and text for a running program in oh-my-pi's plugin, and the tools in `SCRIPT_TOOLS` by `asink hook`.

**Grok Build runs Claude Code's entry too.** So there, that entry stands aside, on two marks that only Grok Build sends: a text `cursor_version` or `hookEventName` at the top level of the input. Nothing an AI writes can set those. If in doubt, it runs the hooks: twice in Grok Build is a nuisance, and none in Claude Code is a hole.

#### Approving hooks (H1)

A changed hook must not run under an old approval. The command in each entry stays the same, since Codex skips one that changed. asink keeps a hash of what you approved, and blocks if the hooks aren't that.

1. **A missing hook blocks.** asink compares the whole set, every hook and every file in `~/.asink/hooks/`, and only then picks those that apply. No record, no `agents.toml` or no `.asink/` blocks too.
2. **The environment doesn't choose the record.** Your home folder comes from the system's account database. If `HOME` says otherwise, asink blocks.
3. **Only `asink approve` approves,** in a terminal, with no variable of an AI tool. It shows what each hook runs and which files changed, and records the hash of exactly that.
4. **The record** holds hashes and program paths, for one machine. It's outside `~/.asink/`, which people sync with their dotfiles. A link on the way to it is refused.
5. **A bad record blocks, and says why.** `approve` works without reading it.
6. **Codex trusts an entry by its place and its exact text.** So asink adds its own at the end, never changes its `statusMessage`, and warns until you say you've reviewed it in `/hooks`.

The fingerprint is a SHA-256 over the hooks as JSON and the raw bytes of every file. Symlinks and compiled Python in `~/.asink/hooks/` are refused, since either could run in place of a script. It doesn't cover what a script loads from elsewhere, or the program itself.

Before hooks can work in a project, [three points](more-hooks.md#hooks-in-a-project) are open.

### MCP servers

What you write, and where each server goes, is in [docs/mcp-servers.md](../mcp-servers.md). [`05-mcp-sequence.puml`](diagrams/05-mcp-sequence.puml) shows a sync with its errors.

- **Home only.** A definition starts a program, so one in a project or a package is an error (M1).
- **Names of variables, never values** (M2). `VARIABLES` in `mcp.py` has how each tool writes one. Antigravity reads none: it would send `${KEY}` as that text. So `bearer` and `headers` are an error there, and `env` is left out with a `note`, since a local server gets what Antigravity was started with (M7). Goose is the same for `env`, as are the others in `PASSES_ALL`, which would run or misread some values. A header for oh-my-pi starts with a space, or it would run a value that starts with `!`. Goose's plugins take no remote server at all (`LOCAL_ONLY`), so one is a `note`.
- **The record, `~/.asink/mcp.json`** (mode 0600), says which servers are asink's, by file and name. Without it, every server is yours. It's written first with the old and new values, and tidied last, so a sync that stops halfway can be run again.
- **What counts as a change by hand:** only the fields in `CODEX_FIELDS` and `JSON_FIELDS`. Any other setting on asink's server is yours or the tool's, and stays.
- **Names:** two that a tool takes for one (`NAMED_AS`), one it keeps (`NOT_SERVERS`), or one that's also in another of OpenCode's or Kilo Code's files (`OTHER_FILES`, and `READ_TOO`, which asink only reads), which the tool would mix, are an error.
- **Text that a tool would fill in** in `command`, `args` or `url` is an error: `$` in any, and by tool what's in `FILLED_IN`.

| File | How it's changed | Why |
|---|---|---|
| Claude Code's | `claude mcp add-json` and `remove`, with `--scope user` | The file also holds your sign-in, and Claude Code rewrites it as it runs (M6) |
| Codex's | As text: a whole `[mcp_servers.<name>]` table is added, replaced or removed, sub-tables too | Python can't write TOML and keep your comments (M5) |
| Qwen Code's, OpenCode's and Kilo Code's | As text, through `jsonc.py`: only the members and items that differ. Hooks and rules in Qwen Code's too. | They can have your comments |
| Goose's | As JSON, in a plugin of asink's own, `~/.agents/plugins/asink/`, removed when it's empty | Python can't read its `config.yaml` |
| The others | As JSON, through `entries.py`. An empty file counts as `{}`. | As for the sync hooks |

- **Claude Code:** `remove` also deletes the server's OAuth sign-in, and `add-json` doesn't bring it back. So asink does both only when the definition changed, puts back the settings that aren't its own, and says to sign in again.
- **Codex:** the new text is parsed before it's written, and must equal the old settings plus asink's change. A table is found by its header, since `codex mcp add` moves comments. A sub-table left alone, such as Codex's own approvals, keeps Codex from starting.
- **OpenCode and Kilo Code read several files.** asink changes the one that has its servers, or else the first that's there, in the order in which the tool itself picks one to change. The record always has the name in `SERVER_FILES`, so a server stays asink's if you rename the file. One it added that's now in another file is an error that names that file, or the record would lose it.
- **JSON with comments:** `jsonc.edit` takes the settings as they should be, makes one change to the text, reads it back, and goes on until the text says just that. A name twice in an object that it has to change is an error. What asink emptied goes, unless a comment of yours is in it (`HOLDERS`).
- **Grok Build's Terminal UI also reads `~/.claude.json`,** so a server that goes only to Claude Code turns up there. `check --global` has a `note`.

### Permissions

What you write, where it goes and the gaps are in [docs/permissions.md](../permissions.md). They're rules for the commands a tool's main AI runs.

- **A command is whole words from the start,** the one meaning every tool can take. No `*`, quote or `&&` can be in it, so it can't break out of a rule in any tool's file.
- **Only `ask` and `deny` are limits.** One that a tool can't follow is an error, unless `partial` names the tool (P4). `partial` is only for the gaps in `GAPS`, not for an `ask` in Qwen Code (`NO_ASK`), which a project's settings can skip. A missing `allow` is a `note`, since the tool then asks more often.
- **`allow` never comes from a project or a package** (P3). For a shell, or a program that starts others, it's refused (`STARTERS`, `START_ANYTHING`). That list can't be complete.
- **asink writes rules only.** Never a permission mode, a sandbox setting or a folder's trust.

| Tool | How asink writes `git push` | Why that form |
|---|---|---|
| Claude Code | `Bash(git push:*)` and the same for `PowerShell`, in `ask` or `deny`. For `allow`, `Bash(git push *)`. | Grok Build reads this file too, and takes `:*` as a prefix with no word end, which would allow `git pushx` |
| Codex | `prefix_rule(pattern=["git", "push"], decision="prompt")` or `"forbidden"`, in a file of asink's own | No `allow`: there it also leaves the sandbox (P6) |
| Gemini CLI | `commandPrefix`, with priority 999 for `deny`, 998 for `ask` and 0 for `allow`, in a file of asink's own | The highest number wins there, whatever the decision. `allow` has only the modes `default`, `autoEdit` and `yolo`, so it never beats plan mode or a `deny` of yours. |
| Grok Build | Nothing: its Terminal UI reads Claude Code's file | Its own `config.toml` can't be written back with your comments. asink never writes `~/.cursor/permissions.json`, since a list there hides the one you made in the app. |
| Antigravity | `command(git push)`. On Windows, a `regex:` form that hasn't been run. | No `allow`, as in Codex |
| Qwen Code | `Bash(git push *)`, in `allow` or `deny` | It covers both of its tools for commands, and `git push` with nothing after it. No `ask`: a project's `approvalMode` skips it. |
| OpenCode 1, Kilo Code | In a plugin of asink's own, which puts `git push *` last, under the key `bas?`, for each agent, and keeps whatever was stricter | In your settings, a project could loosen it. `bas?` matches `bash`, and as a key that isn't there yet, it comes after all the others. If it's there, the plugin adds a `*`. |
| OpenCode 2 | A policy that denies `tool.use`, or `experimental.tool.auto` for `ask`, on `shell:git push *`, after yours | A policy at home wins over a project's, and the last that fits decides |
| oh-my-pi | `git push` and `git push *` in `bash.patterns`, before yours, with `omp config set`. And a plugin with no rule in it, which refuses scripts. | The first that fits decides, and a `deny` wins anywhere. Python can't change its YAML and keep your comments. |

- **Which rules are asink's:** its own files have a header and fingerprint. In Claude Code's, Antigravity's, Qwen Code's, OpenCode's and oh-my-pi's settings, a rule has no room for a mark, so `~/.asink/permissions.json` records each one asink added (P5). It's written before the settings: a recorded rule that isn't there does no harm.
- **Only a person can loosen a rule.** With no terminal, or with a variable that an AI tool sets, `sync` and `init` add no `allow`, and take out or weaken no `ask` or `deny`. They make the stricter changes, say what's left, and exit 1.
- **A one-word rule named like an option of Claude Code's Bash tool,** such as `timeout`, is an error (`CLAUDE_OPTIONS`). `Bash(timeout:*)` also matches every call that sets the option.

### Skills

What a skill may hold is in [docs/skills.md](../skills.md). All 12 tools read one format. Only Claude Code doesn't read `.agents/skills/`, so asink copies each skill to `.claude/skills/<name>/`, once `[skills]` has `copy = true` (S1, S3).

- **The copy is the whole folder.** The header goes inside the `---` block of its `SKILL.md`, and the fingerprint covers every file.
- **Only `name`, `description`, `license`, `compatibility` and `metadata`,** each on a plain line (S2). `allowed-tools`, `hooks` and a line that Claude Code would run are errors, since a project's file never gives power. So is `.claude-plugin`, which makes Claude Code load the folder as a plugin.
- **No `tools` for a skill.** The others read the source itself, so asink can't keep one from them.
- **No links** in a skill, for one, or where its copy goes. Git on Windows often checks a link out as a small text file.
- **There's nothing to sync for slash commands, ignore files or project instructions** (S4, S5). A skill is already a command. Only some of the tools have an ignore file. Every tool can read one `AGENTS.md`, Gemini CLI with its `context.fileName` setting.

### Import

What you see and choose is in [docs/import.md](../import.md). [`06-import-sequence.puml`](diagrams/06-import-sequence.puml) shows the order.

- **A tool list becomes `can`, never `readonly`,** since `readonly` leaves the web on in Grok Build. A word is given if the list has any of its tools, and what's new because of that is named.
- **A box starts checked only if the agent could do no more than before.** `HARMLESS` lists, for each tool, the fields that take nothing away. A field that isn't in it counts as a limit, so one a tool adds later is never lost in silence.
- **What the tools really do** is in `IGNORED`, `ENOUGH`, `LOOSE_SANDBOXES` and `EVERY`, from checks in the real tools:
  - **IT1, Codex:** `sandbox_mode`, `mcp_servers`, `approval_policy` and `web_search` in an agent's file do nothing. `features.*` and `skills.*` do.
  - **IT2, Claude Code:** an empty `tools` means no tools, and none at all, or `"*"`, means all. What's in brackets is ignored: `Bash(git *)` gives all of Bash.
  - **IT3, Grok Build's Terminal UI:** `tools`, `readonly: true`, `hooks` and `isolation` are limits. An empty `tools` is none.
- **Only plain YAML is read,** `name: value` on a line, with the skills code's patterns (IM6). Anything else leaves the agent out with its line number. A guess could miss a limit.
- **Order of writing,** so that stopping anywhere loses nothing: work it all out and run `plan()`, save the originals in `.asink/imported/`, write `agents.toml`, then replace each original after reading it once more. Running `asink import` again finishes.
- **The saved files** keep their path, bytes and mode, are on the disk (`fsync`) and read back before anything is replaced, and are never overwritten or deleted by asink. The folder has a `.gitignore` with `*`.
- **New sections go at the end of `agents.toml`,** and no byte above them changes. The new file is parsed first: it must give your old agents plus exactly the new ones.
- **`plan()` takes the originals as an argument.** A wrong entry there would overwrite a file of yours, so only import passes it, with files it has saved.

### Packages

What a package is and how people use one is in [docs/packages.md](../packages.md). [`07-packages-sequence.puml`](diagrams/07-packages-sequence.puml) shows the commands.

`asink add` and `asink update` write three things, and you commit them with the copies:

| File | Holds |
|---|---|
| `.asink/agents.toml` | `[packages.<name>]` with one source, `path` or `git` with an optional `rev`, and `agents` if you left some out |
| `.asink/agent-packages/<name>/agents.toml` | The text of the agents you chose, in asink's own format |
| `.asink/agent-packages/lock.toml` | The source as it was read, `rev`'s full name and `commit` for a link, `version`, and the text's SHA-256 with `\n` line ends |

**Everything else reads only these three.** `sync`, `check`, `watch` and the hooks never open a package's folder or use the network. So a fresh clone needs nothing more.

**In a package,** asink opens only `agents.toml` and `config.toml`, in its folder or in its `.asink/`. A project works as a package as it is (PK1). Packages don't nest.

**Rules that hold everywhere.** The tests name them by these numbers:

| # | Rule |
|---|---|
| S1 | In Grok Build and Goose, which read Claude Code's copy too, a limited agent may have no limits. So one from a package is an error with either until your own `tools` settles it, for both. `add` and `update` write that line once you've said yes. The package's own `tools` doesn't count. |
| S2 | One function shows all of a package's text. Every row of it starts with `+`, `-` or a space, and nothing is masked. A package with what may be a key is refused whole, so what's copied is what you saw. |
| S3 | A network path is refused before anything opens it: first the text of `path`, then each link on the way. On Windows, opening one can sign you in to another computer. |
| S4 | A project chooses the names in `[packages]` and the lock, so each is checked before it becomes a path. A package's text is removed only if it matches the lock. |
| S5 | Your home folder, `~/.asink/` and the project itself can't be a package, and nor can a file that's one of your own private agent files, whatever links lead there. |
| S6 | The summary comes last, right above the question, with what matters most at its end: `CHANGED`, `GONE`, `NEW`, `CAN DO MORE`. Limits are those the agent has here, with your changes. |
| S7 | The package is read once, and that's what's written. Just before that, `agents.toml`, `config.toml`, the lock and the text must be as they were. Text that doesn't match the lock is shown whole, as new. |
| S8 | A source in `agents.toml` that isn't the lock's is an error in `sync` and `check`. `update` says `NEW SOURCE` before it opens it. |

- **A change to a package's agent can only be stricter** (PK6), in `[agents.<name>]` with `from`. The exception is `mcp`, which can name your servers, with a `note` in `check`.
- **A tool that can't hold a limit is left out** for a package's agent, and asink says so (PK7). For your own agent, it's an error.
- **Reading is apart from checking.** One function gets the bytes of up to four files from a place, and a second checks them. A new source only adds a way to read.
- **`agents.toml` is written first,** so `asink update` can finish what stopped halfway.
- **asink writes `tools` before `from`, and `rev` before `git`.** Git keeps a last line that two merged sections share only once, so the last line has to be the one that names the package.
- **When one package has a problem,** `update` goes on with the others, unless `sync` would stop at it too. Then nothing changes, since a half-updated project is harder to understand than one error.
- **A copy's header names the package,** and so does the error after a hand edit, since the text isn't in `agents.toml`.
- **`owner/name` in `asink add` means nothing,** so a later source can have it. A folder starts with `./`, `../`, `/`, `~/` or a drive.

### Packages from a link

`links.py` runs the git you have. [`08-links-sequence.puml`](diagrams/08-links-sequence.puml) shows each step and error. It works on macOS and Linux. `LINKS_WORK` in `packages.py` keeps it off on Windows: what's missing there is in [windows-links.md](windows-links.md).

1. **Find git** on a PATH without folders of the project, of the active virtual environment or of any clone in your home folder or around you. git gets the same PATH, so its `ssh` and login helpers can't come from a cloned project either.
2. **Work in an empty repository** in a temporary folder, never in your project, whose `.git/config` can name a program to run.
3. **Check your git settings** for an `insteadOf` that ends inside the host's name, which could send a login to a look-alike host.
4. **Find the commit** with `git ls-remote`, **fetch it without contents,** and list the four names a package can have. Each must be a plain file.
5. **Fetch those files alone** into a second empty repository, and ask for each one's size before reading it.
6. **Delete the folder,** also after an error, Ctrl+C or a closed terminal.

Nothing is ever checked out, so no hook, filter, submodule or link in the package runs.

- **The address has a closed form** (`ADDRESS`, `REV` in `source.py`), checked before git sees it or a message repeats it: `https` or `ssh`, no login, no `..`, plain letters only, a lowercase host.
- **Only the variables in `KEPT` reach git.** Too many others can name a program to run, so asink lists what git needs. None may lead into a project or a clone. `VARIABLES`, `SETTINGS` and `SSH_OPTIONS` say what asink sets, and why.
- **git can't ask you anything** (LK2). A login it already has works. `HOME` for git is your account's home folder, whatever the variable says.
- **`update` reads the commit again even if it's the locked one,** and compares the text. That finds text that someone changed together with the lock.
- **A moved tag says `MOVED`** with both full ids, and always asks (LK6).
- **A host that's new on this computer gets a question first,** but for GitHub, GitLab, Codeberg and Bitbucket. A project can name a server on your own network. The answer is kept in `~/.local/state/asink/hosts.json`.
- **Outside a terminal, or run by an AI,** nothing is contacted.
- **git's own words choose asink's advice,** only up to the first error, since a server can put any words after that. They're shown escaped, in one line of up to 200 characters.

| Limit for each package | How it's kept |
|---|---|
| 60 seconds | asink stops git and everything it started |
| 300 MB of memory | asink adds it up every 0.05 seconds: a Mac has no limit that works |
| 20 MB for one piece of memory | git refuses it (`GIT_ALLOC_LIMIT`), since a few KB on the way can become hundreds of MB between two looks |
| 20 MB for a file git writes | A limit that git inherits, so it holds even if asink is gone |
| 1 MiB for each of the package's files | Its size is asked first |

git and what it starts are one group of processes, apart from your terminal. A small `sh` in that group waits on a pipe that only asink holds open, and stops the group when the pipe closes, also after `kill -9`. `GIT_ALLOC_LIMIT` and `MallocLargeCache` aren't documented by git and Apple, so a test fails if either stops working.

### Errors

- **One line for each problem:** `asink: <where>: <what's wrong>. <the fix>.` It's a `ValueError` or an `OSError`. Anything else is a bug, with exit code 70.
- **`Problems`** holds all of a file's problems at once. At most 20 are shown, with 2,000 characters each, so a hostile project can't flood you or the AI.
- **The problems that `asink sync` finds in servers, hooks and permissions** stop only that part. The agents are still synced, and the exit code is 1.

## How the tools differ

Where asink has to care. As of December 2026, in Claude Code 2.1.357, Codex 0.180.0, Gemini CLI 0.71.1, Grok Build 2.0.25, Antigravity CLI 1.6.3, OpenCode 1.19.6 and 2.6.7, Qwen Code 0.33.1, Kilo Code CLI 7.11.3, Pi 1.12.0 with `pi-subagents` 0.91.0 and `@tintinweb/pi-subagents` 0.27.0, oh-my-pi 19.8.15, Goose 1.64.0, and Hermes 1.1.2. Most of it was tested there, and Qwen Code's servers, rules and hooks before a command in 0.36.0. Hooks before a command, and rules, were tested in OpenCode 1.19.6 and 2.7.0, Kilo Code CLI 7.11.3 and oh-my-pi 19.9.1, and hooks in Goose 1.64.0. MCP servers were tested in OpenCode 1.19.6 and 2.7.0, Kilo Code CLI 7.11.3, Pi 1.12.0, oh-my-pi 19.9.1 and Goose 1.64.0. Gemini CLI's column is mostly from its source, and the row on Windows from docs and source.

| | Claude Code | Codex | Gemini CLI | Grok Build | Antigravity | OpenCode | Qwen Code | Kilo Code | Pi | oh-my-pi | Goose | Hermes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Limits on an agent | An exact list of tools | None that asink can use | An exact list. It reads `mcp_a_b_*` as the server `a`, so no `_` in a server's name. | `readonly` | Its `tools` doesn't withhold MCP servers | None that asink can use: they override your own rules | An exact list. A server's tool only by its full name. An empty list means every tool. | As OpenCode | None that asink can use: they're up to the extension | None that asink can use: every tool that an extension adds stays on | None: it ignores them all | None that asink can use: only whole sets of tools |
| Folders of agents it reads | Its own, subfolders too | Its own | Its own, the top only | Its own two, and `.claude/agents/` | Its own. At home, `~/.gemini/config/agents/`. | Its own, subfolders too, and the older `.opencode/agent/`. At home, `~/.config/opencode/agents/`. | Its own, the top only | Its own, subfolders too, and `agent/`, `modes/` and `mode/` beside it, and all four in `.kilocode/`. At home, `~/.config/kilo/agents/`, and the same in `~/.kilo/` and `~/.kilocode/`. | With an extension: its own, subfolders too in `pi-subagents`, and `.agents/agents/`. `pi-subagents` reads the rest of `.agents/` too, but for the skills. At home, `~/.pi/agent/agents/` and `~/.agents/`. | Its own, the top only. At home, `~/.omp/agent/agents/`. | Its own, `.claude/agents/`, `.agents/agents/` and, at home, `~/.config/goose/agents/`, the top only. Its own wins. | None. With asink's plugin, its own, the top only. |
| A project's hooks run | Once you trust the folder. `claude -p` trusts every folder. | Once you trust the project and review each hook | Once you trust the folder | Once you trust them. In the Agents Window, trust is off by default (from its code). | Once you trust the folder | No hooks that run a command | Once you approve them, which it asks at the next start, or trust the folder | No hooks that run a command | No hooks that run a command | No hooks that run a command | Always: it never asks. asink adds none. | Not used: only its settings at home have hooks |
| Your home hooks run | In every session, unless the project sets `disableAllHooks` | Also in projects you don't trust | Only in folders you trust | In every session | In every session | From asink's plugin. `--pure` leaves it out in 1. | In every session | From asink's plugin, but not with `--pure` | None | From asink's plugin, unless a project's `.env` moves your folder | In every session, unless a project names the plugin in `disabledPlugins` | Not used yet |
| If a hook can't run | Blocked with `onFailure`, by its docs from 2.1.295 | Blocked with `onFailure`, from 0.173.0. Its docs don't describe it. An unknown value drops every hook in the file. | No setting for it | Blocked with `failClosed` | The command goes ahead, silently | Blocked by asink's plugin | Blocked with `onFailure`, by its docs from 0.30.0 | Blocked by asink's plugin | None | Blocked by asink's plugin, after 25 seconds at most | Blocked with `on_failure`. Exit 0 with `{}` counts as a failure too. | Not used yet |
| How a hook blocks | Exit 2, or JSON | Exit 2, if stderr isn't empty | Not used yet | Exit 2, or JSON | JSON and exit 0. Exit 2 lets it through. | The plugin throws an error | Exit 2, or JSON | The plugin throws an error | None | The plugin returns `block` | Exit 2, or JSON | Not used yet |
| Windows runs hooks in | Git Bash, or PowerShell | PowerShell, or cmd.exe | PowerShell | PowerShell. The Terminal UI goes by `GROK_SHELL`. | cmd.exe | None | The shell it was started from: cmd.exe, PowerShell or Git Bash | None | None | None | Not used yet | Not used yet |

- **Grok Build is two programs.** The Terminal UI reads `.grok/` and `.cursor/hooks.json`, and runs a command it finds in both once. The Agents Window reads `.cursor/`, and hasn't been tested with hooks.
- **Text sent to a shell that's already running** fires no hook in Codex, nor in Antigravity by its docs.
- **Two gaps in Grok Build:** a read-only agent can send a message to one without limits, and an agent that goes only to Claude Code is loaded from there without all its limits. With a copy of its own, that copy's limits apply.
- **Goose reads `.claude/agents/` and ignores every limit there** (tested in 1.64.0). Most of asink's agents fail there, since it has no model named `inherit`, but one with a model that Goose has does run. asink can't stop that, so `init` and `check` name the agents if you use Goose.

## Decisions

Those that still hold. The tests and the other pages here use these numbers. The owner decided F1 and those with D, H, P, M, S, IM, PK and LK. The coordinator decided Q3 and those with AG and OS, under the owner's rule of 2026-12-25: choose what's intuitive and least confusing. The coordinator also decided those with a star, which came up while packages were built. A new decision of this kind is the owner's.

| # | Decided | Why |
|---|---|---|
| | **The shape** | |
| | A few modules that import one way, and questionary as the only dependency | Installs stay fast, and there's little to trust |
| | The tools' own hooks start a sync, and `asink watch` can | No service to install. An error reaches the AI, which can fix it. |
| | Copies are committed | A fresh clone works without asink |
| | A header with a fingerprint marks asink's files | The copy carries its own proof, with no second file to lose |
| | A sync hook that finds a problem still exits 0 | It never blocks your work |
| | No `config.toml` is an error | asink never guesses which tools you use |
| F1 | A project's `PYTHONEXECUTABLE`, `__PYVENV_LAUNCHER__` or `OPENSSL_CONF` can make asink's Python run other code, `-I` or not. That's accepted. | No tool was found to pass them on before you trust the project, and then it can run its own hooks anyway |
| | **Agents** | |
| | `can` is a short, closed list of words | Only then can asink check that no copy is weaker than you wrote |
| | A limit that a tool can't enforce is an error, not a warning | Loud, and `agents.toml` says where each agent goes |
| | `readonly` and `can` cover MCP servers too | One line means the same in every tool |
| | `readonly` is each tool's own read-only mode, so the web may stay on | It keeps Grok Build in, and old files working |
| | `mcp` without a limit is an error | Such an agent already has every server |
| | Models are a table in each agent, with one value for both of Grok Build's forms | Each tool's value is in plain sight |
| Q3 | An agent's list of tools keeps the name `tools` | `tools = ["Read"]` gets an error that names `can` |
| AG1 | The word for starting agents is `"agents"` | A plain noun, in the same list as the others |
| AG2 | A tool that can't let a limited agent start others is an error | A coordinator that can't start agents is useless |
| AG3 | A started agent may have fewer limits. The docs say so. The owner accepted that risk. | asink can't close it: Claude Code doesn't hold it to its parent's limits |
| AG4 | Naming which agents it may start comes later, as a field of its own | Claude Code ignores the names in an agent's file |
| | **Hooks** | |
| D1 | Hooks go in `agents.toml` | One file with one strict reader. An older asink stops at the section. |
| D2 | What runs in every project changes only through `sync --global` or `init --global`, by hand | The asink in a session could be a project's own |
| D3 | A hook can go to a tool that lets a command through if asink can't start, with a `note`. In Codex on Windows, block with exit 0 and JSON. | Refusing would push people to a direct hook, which lets more through |
| D4 | Hooks for one agent come later | Only some of the tools can have them |
| D5 | A `turn-end` hook runs at most once in a row | No hook can keep an AI working forever |
| D7 | `run` is a list, with no shell | It's the same on every system, and an input can't add a command |
| H1 | The command stays the same, and a private record holds what you approved | An edit doesn't open Codex's gate, and no changed hook runs unseen |
| H2 | Codex's `onFailure` is used, on `before-tool` only, though its docs don't describe it | It blocked in every failure tested |
| H3 | Hooks start in your home folder | No cloned project can add one |
| H4 | Gemini CLI is an error until a real run. The Agents Window gets a `note`. | A guard that may not work is worse than none |
| H5 | The first release only blocks shell commands | Something that works soon, to learn from |
| | **Permissions** | |
| P1, P7 | Rules for commands first. Rules for files, such as `.env`, later. | Commands are what the tools share. One line for `.env` would mean five things. |
| P2, P3 | Only in your home folder at first, and never an `allow` from a project or a package | A clone could otherwise let its own code run |
| P4 | A gap can be accepted by name, with `partial` | Nothing is silent, and guards that work stay |
| P5 | A record says which rules are asink's | A rule has no room for a mark, and yours is never deleted |
| P6 | No `allow` in Codex and Antigravity | There it also lets the command leave the sandbox |
| | Only a person can loosen a rule | An AI could edit `agents.toml` and run `sync` |
| | **MCP servers** | |
| M1 | Defined only in your home folder | A definition starts a program |
| M2, M3 | A secret is only ever a variable's name. A value that looks like a key is an error. | It works in every tool that takes variables, and no key gets into a file unseen |
| M4 | Your own server with the same name is an error | asink never changes what you wrote |
| M5 | Codex's file is changed as text, and checked first | Your comments stay, with no new dependency |
| M6 | Claude Code's file is changed with `claude mcp`, only for a real change | It holds your sign-in |
| M7 | Antigravity: no `bearer` or `headers`, and a `note` for `env` | It reads no variables there |
| | **Skills** | |
| S1 | Written in `.agents/skills/`, copied for Claude Code | The other four read that folder |
| S2 | A field that gives power, or that only some tools follow, is an error | A project's file never gives power |
| S3 | Off until you add `copy = true` | An upgrade never breaks a sync that works |
| S4, S5 | No slash commands or ignore files. Personal instructions later. | A skill is a command already, and most people have those files |
| | **Import** | |
| IM1 | The originals are saved, then replaced | Left in place, they'd stop every sync |
| IM2 | An agent that would gain something starts unchecked | Each one is your choice |
| IM3 | If tools differ, the first one's is taken, and the others stay | Nothing is overwritten |
| IM4, IM5 | `init` only prints a note, and there's no `--yes` | It replaces files you wrote |
| IM6 | Only plain YAML is read | No new dependency, and no guess at a limit |
| IM8 | A line before the question says that the agents go in a file you commit. asink doesn't look at what git ignores. | You know which are private |
| IM9 | Codex's `sandbox_mode`: only `read-only`, or a value asink doesn't know, starts unchecked | The field does nothing there, and only `read-only` was plainly meant as a limit |
| | **Packages** | |
| PK1, PK2 | A folder with an `agents.toml`, or any project. `config.toml` is optional. | One file is enough |
| PK3, PK9 | `add` and `update`. To remove one, delete its section. | `import` makes agents yours, and `add` keeps a link |
| PK4, PK6 | A change goes in `[agents.<name>]` with `from`, and can only be stricter | An update can't turn an old change into a hole |
| PK5 | Two agents with one name are an error | Nothing is replaced or renamed unseen |
| PK7 | A tool that can't hold a limit is left out. Grok Build beside Claude Code is an error (package rule S1). | Most packages would fail otherwise |
| PK8 | The text is in the project | Teammates and CI need nothing else, and the pull request shows it |
| PK10 | Starter agents come next, as a package inside asink | [Planned](after-that.md#starter-agents) |
| PK12 | `add` shows the text, then asks | You approve what you saw |
| * | Text and lock are in `.asink/agent-packages/` | Common `.gitignore` files leave out `packages/` and `*.lock` |
| * | What may be a key means the whole package is refused | All that's copied is shown |
| * | A source that isn't the lock's is an error | `ok` never means "changed, but not fetched" |
| LK1 | With no version, a link gives the newest of the default branch | Nothing changes without your yes |
| LK2 | git never asks for a login | A cloned project could bring up a question for its own server |
| LK3 | `update` shows an address and goes, but asks once about a new host | A project can name a server on your own network |
| LK4 | Whole addresses only | The short form stays free |
| LK5 | One package in a repository | Nothing to explain |
| LK6 | A moved tag says `MOVED`, shows the change and asks | Authors do fix tags |
| LK7 | macOS and Linux first | [Windows needs six tests](windows-links.md#the-six-tests) |
| | **Other tools** | |
| OS1 | [OpenCode](opencode.md) is the first new tool, then [Qwen Code](qwen-code.md), then [Kilo Code](kilo-code.md), then [Pi](pi.md), then [oh-my-pi and Goose](omp-goose-mecatl.md) | The most people reached for the least work |
| OS2 | New tools come one in each release | A tool only adds |
| OS3 | OpenCode and Kilo Code take no agent with limits | asink shouldn't loosen a rule you set |
| OS4 | OpenCode, Kilo Code and Pi get no sync hook, and `init` says so | It would be a plugin in JavaScript or TypeScript, in every project. Your own hooks need one only at home (OM2). |
| OS5 | A first `init` with no terminal takes the first five (`FIRST_TOOLS`) | Nobody gets a folder for a tool they never heard of |
| OS6 | The docs say that Goose drops limits, and `init` and `check` do if you use it | asink can't know who else runs it |
| OS7 | Open models get a page, and no code | Which server a model's name leads to is the tool's own setting |
| OS8 | Qwen Code takes agents with limits, but not with `mcp` | Its lists hold, but a server's name in one gives nothing |
| OS9 | Qwen Code's hook waits for your yes there, and `init` says so | It asks by itself, once |
| OS10 | At home on Windows, a path to asink's Python that cmd.exe, PowerShell and Git Bash don't all run is an error for Qwen Code | Its entries can ask for PowerShell, but it starts that by name, and a project could hold a `powershell.exe` |
| OS11 | For Kilo Code, only the text that it would fill in is an error, so `${env:NAME}` is one at home and not in a project | A key could end up in a prompt. But an error for text that's left as it is would stop someone who did nothing wrong. |
| OS12 | Pi takes no agent with limits | An extension runs its agents, and asink can't see which one. One of the two tested gives a limited agent every MCP server. |
| OS13 | [oh-my-pi and Goose](omp-goose-mecatl.md) take no agent with limits, and get no sync hook. In Goose, your own agents that lose their limits through Claude Code's copy get a note, and a package's needs your yes. | Limits don't hold in either. As an error, it would keep Goose from everyone with a read-only agent in Claude Code. |
| OS14 | `mecatl` and `openclaw` aren't tools, but asink says why (`NOT_TOOLS`) | [Mecatl](omp-goose-mecatl.md#mecatl) uses Claude Code's copies, and [OpenClaw](openclaw.md) reads no agent files. "Unknown tool" would send you to an upgrade. |
| OS15 | [Hermes](hermes.md) gets its agents through a plugin of asink's own, takes none with limits, and loads a project's only once you trust the project there | It reads no files that define agents. Its sets of tools are too coarse for a limit. A cloned project shouldn't add text to a session's prompt. |

## Known limits

- **asink's tables can fall behind the tools.** Twelve tools ship often, and this breaks first. A release can change a tool's name, a hook's form or what a limit means, with no error. That's what [the checks below](#on-each-release) are for.
- **The first thing to get slow is `plan()`,** which reads every file in all the copies' folders at each sync, yours too.
- **An error in a hook reaches only those the tool shows it to.** `asink check` in CI finds the rest. asink has no log and no telemetry.
- **Teammates with an older asink** stop at a field they don't know, and nothing is written. An asink without `asink hook` blocks every command in most tools.
- **On Windows,** hooks and links are off, and no permission rule or MCP server has been run in a tool there. In a project, a planted `asink.cmd` can run in cmd.exe: asink reports one, and [docs/files.md](../files.md#windows) has the setting that stops it.
- **Two writers at once.** If a tool writes a settings file at the same moment, one change can be lost. The next sync puts asink's back.
- **Not tested:** Grok Build's Agents Window with hooks, permissions, MCP variables or a skill in both folders, its cloud view, and the Antigravity App.

## On each release

asink depends on how each tool behaves today. Run these again in the tools' current versions, with a throwaway folder. Don't start a tool signed out or with an empty home folder, since it may open a sign-in page.

| Tool | Check |
|---|---|
| All | Each row in the tables of `paths.py`, `source.py`, `hooks.py`, `mcp.py` and `importer.py`. A new field for agents may need a place in `HARMLESS`. |
| All | A real agent with limits: is it refused an edit, a command, the web and an MCP server? |
| Claude Code | Does it send neither of Grok Build's two marks to a hook? Do `Bash(git push:*)` and `Bash(git status *)` match as before? |
| Codex | Does `onFailure` block, at home, for all kinds of failure? Then update the version in `GATE_NOTES`. Does `sandbox_mode` in an agent's file still do nothing (IT1)? |
| Gemini CLI | Does it still read only the top of its folder of agents? Does asink's `allow` lose to your own `deny`, a `tools.exclude` and plan mode? |
| Grok Build | Does `readonly` refuse an MCP tool marked `readOnlyHint`? Can such an agent still use `SendToAgent`? With two copies, whose limits apply? What does each word of `can` do in Claude Code's copy? |
| Antigravity | Does an agent with `tools` still get every MCP server? If not, it can take limits. |
| OpenCode, Kilo Code | Do they still put a variable's value in the settings' text as it is, and read the same files in the same order, those in `READ_TOO` too? Do they still give a local server all their variables? Does Kilo Code still refuse only the variables in `KILO_REFUSES`? |
| Pi, oh-my-pi | Do they still take the names in `NAMED_AS` for one? Does oh-my-pi still run a header's value that starts with `!`, not with a space first, and give a local server all its variables? |
| OpenCode, Kilo Code, oh-my-pi, Goose | Does asink's plugin still load, and block, in the main agent and a subagent? Do the [hostile projects](open-tools-more.md#what-each-hostile-project-did) still fail? One of these can stop working without a word. Is there a new tool that runs commands, for `SHELL_TOOLS`, `SCRIPT_TOOLS` or oh-my-pi's plugin? Then update the versions in `GATE_NOTES` and `RULE_NOTES`. |
| Gemini CLI | Does it still fill in `$NAME` inside a variable's value? |
| Goose | Does one server with `url` still stop every server in a plugin's file? If not, take it out of `LOCAL_ONLY`. |
| OpenCode | Do an agent's own permissions still come after yours? If not, it can take limits. Are its own agents still those in `own_names`? Does it still read `.opencode/agent/`? |
| Qwen Code | Does `mcp__github__*` in an agent's list give that server's tools now? Then it can take `mcp`. Does it load the names and instructions it didn't? Does it still ignore a comment, and an unknown tool, in an agent's file? Does a project's `approvalMode` still skip an `ask`, with `disableAllHooks` beside it? If not, take it out of `NO_ASK`. |
| Kilo Code | The questions for OpenCode. Which folders does it read? Does it still ignore a comment in an agent's file? What does it fill in, in a project and at home? Does it still stop at the name `constructor`? |
| Pi | In its most used extensions: do they still read `.pi/agents/` alike, and which other folders? Does each still ignore a comment? Does a limited agent get an MCP server's tools? If none gives it any, Pi can take limits. |
| oh-my-pi | Does an agent with `tools` still get an extension's tools? If not, it can take limits. Does it still keep `main` and `sub`, and start `task` when the AI names none? Does it still ignore a comment, and read only its own folder? |
| Goose | Does it still ignore `tools` in an agent's file, and take `inherit` for a model's name? Which folders does it read, and does its own still win? Does it still ignore a comment? |
| Hermes | Does the plugin still load, in both kinds of `plugins.isolation`? Do an agent's instructions and model reach the subagent? Does an untrusted project's agent stay off? Is there a set of tools that only reads yet? |
| Mecatl | Does it still read Claude Code's copies, and keep their limits? If not, `NOT_TOOLS` and the docs are wrong. |
| Any | Does it now pass a project's variables to hooks before you trust the project? Then F1 has to be looked at again. |

Some questions were never answered, and nothing waits for them:
- **MT2, MT5, MT6:** in the Agents Window, does `${env:VAR}` work, and does one server show up once? Which variables does an app get from the Dock? Does the sign-in work with only `url`, in all five?
- **MT4:** does Codex's desktop app keep asink's table when it saves its settings?
- **ST2, ST3, ST4:** does the Agents Window list a skill once? Do Gemini CLI, and Grok Build in a trusted folder, read `.agents/skills/` and `AGENTS.md`?
- **PT5, PT6, PT7:** see [permissions in projects](after-that.md#permissions-in-projects).

## Next

| Plan | Page |
|---|---|
| Other tools | [tools.md](tools.md), [openclaw.md](openclaw.md) |
| MCP servers, permissions and hooks in the seven open-source tools | [open-tools-more.md](open-tools-more.md) |
| Open models | [open-models.md](open-models.md) |
| Starter agents, permissions in projects, other ideas | [after-that.md](after-that.md) |
| More kinds of hooks, and hooks in projects | [more-hooks.md](more-hooks.md) |
| Links on Windows | [windows-links.md](windows-links.md) |
