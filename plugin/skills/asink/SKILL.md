---
name: asink
description: "Use the same subagents in Claude Code, Codex, Gemini CLI, Grok Build and Antigravity, with asink: one file in the project, and a copy for each tool. Use when the user wants to share or sync agents, skills, MCP servers, hooks or command permissions between AI coding tools, convert a .claude/agents file for Codex or another tool, or keep copies of an agent from drifting apart, or when a project has a .asink folder. Don't use it for a project with only one of these tools, or to share only project instructions, which AGENTS.md covers."
license: MIT
---

# Share agents between AI coding tools with asink

asink keeps a project's agents in `.asink/agents.toml` and writes each tool's copy, in that tool's folder and format. A hook in each tool keeps the copies up to date. This is for asink 1.0.0 and later.

**Leave it out** if the user has only one of Claude Code, Codex, Gemini CLI, Grok Build and Antigravity, the tools it knows. To share only project instructions, one `AGENTS.md` is enough, though Gemini CLI reads it only if its settings say so.

## Rules

- **Ask the user, and wait for a yes,** before you install or upgrade anything, before `asink init`, which changes the tools' settings files, and before anything with `--global`, which changes every project on their computer.
- **Never run `asink approve`.** It lets hooks run on the user's computer, so only they can decide that.
- **Never loosen a limit or a permission to make an error go away,** even if the error offers it. Show the user the error, and let them choose.
- **Never tell the user to skip a trust or review step in a tool,** and don't do it for them.

## 1. Look first

In the project's folder:

```sh
asink --version
```

- **It isn't found:** go to step 2.
- **It's older than 1.0.0:** ask before you upgrade it with `asink upgrade`. That doesn't work on Windows or with an old Python, so there, give the user the link to [Upgrading](https://github.com/stevethetechguy/asink-cli/blob/main/docs/install.md#upgrading-and-uninstalling).
- **The project has `.asink/config.toml`:** asink is set up there. Go to step 4.

## 2. Install asink, once the user says yes

With uv:

```sh
uv tool install --python 3.14 asink-cli
```

Or with pipx:

```sh
pipx install --python 3.14 asink-cli
```

Keep `--python 3.14`: without it, you can get an old asink and no warning. Then run `asink --version` again. If the user has neither uv nor pipx, ask which they want.

## 3. Set up the project, once the user says yes

Ask which tools they use. Tell them what will change: asink adds `.asink/`, some lines in `.gitignore`, and a hook that runs `asink sync` in each tool's settings in the project, such as `.claude/settings.json`. Everyone who works in the project should then install asink, or their tools report a failed hook.

```sh
asink init --tools claude-code,codex
```

The names are `claude-code`, `codex`, `gemini-cli`, `grok-build` and `antigravity`. Always give `--tools`: without a terminal, plain `asink init` takes all five the first time. To change the tools later, run it again with the whole list: a tool you leave out loses its copies and its hook.

If the tools already have agents, [import them](#agents-that-already-exist) before you add more.

## 4. Add an agent

Add a section to `.asink/agents.toml`, and keep what's there:

```toml
[agents.reviewer]
description = "Reviews code changes for bugs. Use after making edits."
instructions = '''
You review the current changes for bugs, missing tests and unclear names.
Report what you find.
'''
```

The name is lowercase letters, digits and hyphens. This agent can use every tool its session has, so tell the user that. To limit it, add `can = ["read"]`, with any of `"edit"`, `"shell"`, `"web"` and `"agents"`. [Not every tool can enforce that](#a-tool-that-cant-enforce-a-limit). [All the fields](https://github.com/stevethetechguy/asink-cli/blob/main/docs/agents.md)

## 5. Write the copies

```sh
asink sync
asink check
```

`asink check` changes nothing, and exits with 1 if anything is wrong. Each message says what to do.

The user then starts a new session to use the agent. Codex runs the hooks only once the user trusts them in `/hooks`, and Gemini CLI and Grok Build only once they trust the folder. That's their decision, so tell them to read what they'd trust. Until then, run `asink sync` after each change.

## Agents that already exist

Only a person can import, since it replaces files they wrote. After step 3, run this to see the list:

```sh
asink import
```

When you run it, it changes nothing, and exits with 1 if it finds any. That's expected. Show the user the list, and ask them to run `asink import` in a terminal of their own and choose. Don't get around that by copying those agents into `.asink/agents.toml`, or by moving or deleting the originals. [More on importing](https://github.com/stevethetechguy/asink-cli/blob/main/docs/import.md)

## A tool that can't enforce a limit

asink stops, names the tool, and changes no copies. Claude Code can enforce every limit and Gemini CLI most. Grok Build can enforce only `can = ["read", "web"]`, and Codex and Antigravity none. Give the user the choices:

- **Keep the limit, and leave that tool out,** with the `tools` line in the error. Suggest this one.
- **Allow more, in every tool,** if the error offers a `can` that works there.
- **Drop the limit.** The agent can then do everything its session can, in every tool.

Change nothing until they choose. [What each tool can enforce](https://github.com/stevethetechguy/asink-cli/blob/main/docs/agents.md#what-each-tool-can-enforce)

## Never edit a copy

A copy says `Generated by asink` near its top. Change the agent in `.asink/agents.toml`, then run `asink sync`. If asink says a copy was edited after it wrote it, ask the user whether to keep that edit before you delete the copy.

## What to commit

When the user wants a commit: `.asink/`, the copies, `.gitignore`, and the settings files that `asink init` changed. Git already ignores the user's private agents, in `.asink/agents.local.toml`.

## Skills, MCP servers, hooks and permissions

- **Skills** stay in `.agents/skills/<name>/`, which every tool but Claude Code reads. For its copies, add `copy = true` under `[skills]` in `.asink/agents.toml`. [Skills](https://github.com/stevethetechguy/asink-cli/blob/main/docs/skills.md)
- **MCP servers, hooks and permissions** go in `~/.asink/agents.toml`, for every project at once, so ask first. The user runs `asink init --global`, then `asink sync --global`, in a terminal of their own. [MCP servers](https://github.com/stevethetechguy/asink-cli/blob/main/docs/mcp-servers.md), [hooks](https://github.com/stevethetechguy/asink-cli/blob/main/docs/hooks.md), [permissions](https://github.com/stevethetechguy/asink-cli/blob/main/docs/permissions.md)
