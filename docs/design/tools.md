# The next five tools

A design. [OpenCode](opencode.md), [Qwen Code](qwen-code.md), [Kilo Code](kilo-code.md), [Pi](pi.md) and [oh-my-pi](omp-goose-mecatl.md#oh-my-pi) are built, with what to change first. So are [Goose](omp-goose-mecatl.md#goose) and [Hermes](hermes.md), which weren't among the five. Checked on 2026-12-28. **(T)** is tested, **(S)** read in the source, **(D)** from the docs.

asink writes agents for five tools today. These are the next five: the most used open-source ones that read agent files.

| Order | Tool, licence | Use | Agent files | Limits | Sync hook | Size, in lines of code |
|---|---|---|---|---|---|---|
| 1 | **OpenCode**, MIT | npm 19.4 million a month, 237,000 stars, 39,000 agent files | `.opencode/agents/` | Not at first: they would override your own rules (T) | No | 40, after the 80 below |
| 2 | **Qwen Code**, Apache-2.0 | npm 1.5 million, 32,000 stars, 1,360 agent files | `.qwen/agents/` | Yes, exact (T) | Yes (T) | 60 |
| 3 | **Kilo Code**, MIT | VS Code 1.9 million installs, npm 260,000, 28,000 stars, 1,280 agent files | `.kilo/agents/` | Not at first, as in OpenCode (T) | No | 20 |
| 4 | **Pi**, MIT | npm 39.7 million, 130,000 stars, 3,140 agent files | `.pi/agents/`, with an extension only (T) | No: it depends on the extension (T) | No | 25 |
| 5 | **oh-my-pi**, MIT | npm 1.9 million, 42,000 stars, 980 agent files | `.omp/agents/` | No: tools from extensions stay on (T) | No | 20 |

All five read `.agents/skills/` (D), so skills need no code. Sizes are estimates, without tests.

**How sure the numbers are.** npm counts the 30 days to 2026-12-27, and includes CI and programs that embed the tool. That may be why Pi's is so high. VS Code counts every install ever. The agent files are those GitHub's search finds in public repositories. It misses many, but it's the only count of people who share agents.

**Why this order.** Use chose the five. Reach against work put them in order. Kilo Code comes before Pi because its files have OpenCode's form, and it needs no extension.

## Left out

| Tool | Why |
|---|---|
| OpenClaw | The most starred of all, 397,000. It reads no agent files, but it has agents, as entries in its settings at home, each with a folder for its instructions. asink could write those, and limits would hold (T). But it would change how a person's own assistant is set up, its main agent isn't told what a helper is for, and a project can't have any (T). So not now, and `--tools openclaw` says why: see [openclaw.md](openclaw.md). |
| Hermes | Built after the five. It reads no agent files, but a plugin can give its subagents their instructions and model, so asink has one (T). See [hermes.md](hermes.md). |
| DeepSeek Harness | Among the most used, but it reads no agent files. It has presets in a plugin's settings, and is a preview. (D, S) |
| Crush, Aider, Zed | No agent files (D) |
| Goose | Built after the five. It reads `.claude/agents/`, but most of asink's agents fail there, since Goose takes `inherit` and `sonnet` for a model's name. Those that run have no limits (T). See [omp-goose-mecatl.md](omp-goose-mecatl.md#goose). |
| Mecatl | It needs no entry: it reads Claude Code's copies, and keeps their limits (T). `--tools mecatl` says so. See [omp-goose-mecatl.md](omp-goose-mecatl.md#mecatl). |
| OpenHands | It already gets copies: it reads `.agents/agents/` (D). |
| Kimi Code | The sixth. It already reads `.agents/agents/`, Antigravity's copies, and could keep limits exactly (D). |
| Cline | 6.4 million installs, but its VS Code extension doesn't use agent files (D), and GitHub's search finds 10. |
| Deep Agents Code (`dcode`) | It has agent files, in `.deepagents/agents/<name>/AGENTS.md`, with no limits (D). But PyPI shows 24,000 downloads a month. |

NVIDIA's NemoClaw installs OpenClaw, Hermes or Deep Agents Code (D), so asink writes nothing for it.

GitHub Copilot isn't open source, so it's a candidate for later. Its CLI already reads `.claude/agents/` (D), so it gets Claude Code's copies today.

## Change this first

Today, what's special about a tool is in `if` lines in `paths.py`, `cli.py`, `source.py` and `importer.py`. Five tools would each repeat the same work. So make it the first commit of OpenCode's release, with no change in what asink writes:

1. **One row for each form of a copy** in `paths.py`, `FORMATS`, with its folder, folder at home, extra lines, what `model` says when you give none, whether the tool reads subfolders, and names it can't take. `TOOLS` stays as it is: a tool's name, its forms, since Grok Build has two, and its settings files.
2. **`FIRST_TOOLS`,** today's five. A first `asink init` with no terminal chooses these. Later tools start unchecked.
3. **A later tool is looked at only if you chose it.** That's for its `.gitignore` line and its check for network links. If you drop it, asink still removes its old copies, but skips a folder that leads to a network, or to another project with asink. It must know them from another tool's copies, which people may have put there themselves. OpenCode's have the line `mode: subagent`. Qwen Code's have the comment `# For Qwen Code`. Kilo Code's have OpenCode's line and `# For Kilo Code`, and Pi's have `# For Pi`, so asink goes by exactly the lines that a tool's copies have. **Each later tool needs such a line too:** oh-my-pi's have `# For oh-my-pi`, Goose's `# For Goose`, and Hermes's `# For Hermes`. A comment does where a tool ignores one. A test asks for the line, and another for a matcher of its own in each later settings file, which is how asink knows its hooks there.
4. **One answer for "not in this tool yet".** A hook, or an `ask` or `deny` rule, that would reach a later tool is an error that names the tool, since both are limits. An `allow` rule or an MCP server is a `note`.

**Size:** about 80 lines, and 40 of tests. The present tests should pass unchanged.

**It pays off for five:** about 260 lines in all, against about 350 without it. Go no further: no plugin system, and no file for each tool.

## Kilo Code

Built, and tested in 7.11.3: see [kilo-code.md](kilo-code.md), which corrects this plan in a few places.

**What asink writes:** OpenCode's copy with one more line, in `.kilo/agents/<name>.md`, or `~/.config/kilo/agents/` at home (T). The VS Code extension reads the same files (D).

**What it can't keep:**
- **Limits.** An agent's `permission` comes after your own rules, and the last one wins (T). So an agent with limits is an error, as in OpenCode.
- **Text such as `{env:NAME}` and `{file:path}`.** Kilo Code fills these in, in an agent's text, or with `{env:NAME}` in a project, doesn't load the agent (T). At home, a secret could end up in a prompt. asink refuses an agent with either for Kilo Code.
- **Some names:** `code`, `build`, `plan`, `debug`, `ask`, `orchestrator`, `general`, `explore`, `compaction`, `title` and `summary` are its own, and it stops with an error at `constructor` (T).

## Pi

Built, and tested in 1.12.0 with three extensions: see [pi.md](pi.md), which corrects this plan in a few places.

**What asink writes:** `.pi/agents/<name>.md` with `name`, `description`, `model` and the line `# For Pi`, or `~/.pi/agent/agents/` at home (T).

**What it can't keep:**
- **Pi has no agents of its own.** An extension adds them. The most used one, `pi-subagents`, has 860,000 downloads a month. That one, `@tintinweb/pi-subagents` and Pi's own example all read this folder (T). `asink init` says that Pi needs an extension.
- **Limits.** `pi-subagents` keeps an exact list of tools, and `@tintinweb/pi-subagents` adds every MCP server's (T). asink can't see which one you have. So an agent with limits is an error.

## oh-my-pi

Built, and tested in 19.8.15: see [omp-goose-mecatl.md](omp-goose-mecatl.md#oh-my-pi).

**What asink writes:** `.omp/agents/<name>.md`, or `~/.omp/agent/agents/` at home, with `name`, `description`, `model` and the line `# For oh-my-pi` (T).

**What it can't keep:**
- **Limits.** Its lists of tools and MCP servers are exact, but every tool from an extension stays on (T). So an agent with limits is an error, as in Pi.
- **Three names:** it doesn't load `main` or `sub`, and `task` would take over each job for which the AI names no agent (T). An agent named `scout`, `reviewer`, `security-reviewer` or `sonic` replaces its own (T), which it's made for (D).
