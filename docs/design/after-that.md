# After the new tools

Four features that are approved in outline, then some ideas. For each: what's settled, what the owner still decides, and what to try first. How asink works today is in [ARCHITECTURE.md](ARCHITECTURE.md). Two of the four have a page with their design: [more hooks](more-hooks.md) and [links on Windows](windows-links.md).

**Suggested order:** starter agents, then hooks in projects, then permissions in projects, which needs them. Links on Windows whenever there's a Windows machine.

## Starter agents

**Settled (PK10):** a small package inside asink. A person adds it with one command, which writes `builtin = "starter"` in place of `path`. It uses what packages have: the preview, the question, the lock and `asink update`. `asink init` prints a note that names the command, and asks nothing. About 15 lines of code.

**The owner decides:**
- **Which agents.** Recommended: three. `reviewer` finds bugs in a change, `tester` runs the tests and reports, and `explainer` answers questions about the code. They're useful in any project, and few enough to look after.
- **Whether they have limits.** Recommended: yes for `reviewer` and `explainer`, with `can = ["read", "web"]`, which Grok Build can keep too. It shows what asink is for. Cost: Codex, Antigravity and OpenCode can't keep it, so they get only `tester`, and asink says so.

**Try first:** each agent on the same three small tasks in every tool that asink writes for. The text is the work, not the code. Then keep it: someone has to repeat that when an agent changes.

## Hooks in projects

**Settled:** `before-tool` hooks for shell commands work at home. The next steps are more actions (`edit`, `mcp`), more events (`after-tool`, `turn-end`, `session-start`), then projects. A project's hook runs only after you approve it on your machine with `asink approve`, and again whenever it changes (H1).

**Three things to settle first,** from [the design](more-hooks.md#hooks-in-a-project):
- **A script could change between asink's check and its run.** Recommended: asink runs its own private copy of the script it checked.
- **`CLAUDE_PROJECT_DIR` mustn't choose the project.** Recommended: use the hook's own folder, and block if that isn't in a project.
- **A planted `asink` on Windows.** Recommended: not on Windows at first, as at home.

**The owner decides:**
- **The order.** Recommended: projects right after `edit`, with `mcp` and the three events later. A team's guards, such as "don't edit generated files", need only commands and edits. Cost: a hook at the end of a turn, such as one that runs the tests, comes later.
- **CI, where nobody can approve.** Recommended: hooks block there, and the message says so. Cost: an AI that runs in CI can't use a project with hooks. The other way is a variable that approves everything, and a project could set that too.

**Try first:** T13, one real run in Gemini CLI. T9 and T10 in Grok Build's Agents Window. A hook in a subfolder of a project, in each tool. A new clone, not yet approved: it must block. [All the open tests](more-hooks.md#tests-that-are-still-open) are in the design.

## Permissions in projects

**Settled:** `ask` and `deny` only, never `allow`, so a cloned project can't give itself rights (P3). Where a tool has no rule for `deny`, a hook does it. A tool that can't follow a rule is an error, unless you accept the gap by name with `partial` (P4). Rules for files, such as `.env`, come later (P7).

**It waits for hooks in projects,** since Gemini CLI, Antigravity and the Agents Window need a hook for `deny`:

| Tool | Rules in a project | Before you trust the folder |
|---|---|---|
| Claude Code | `.claude/settings.json` | `deny` and `ask` apply, `allow` waits |
| Codex | `.codex/rules/*.rules` | None apply |
| Gemini CLI | None: `.gemini/policies/` is switched off (0.71.1) | |
| Grok Build, Terminal UI | `.grok/config.toml`, and `.claude/settings.json` | They wait |
| Grok Build, Agents Window | `.cursor/permissions.json`, `allow` only | Trust is off by default |
| Antigravity | None in the repository | |

This is from the tools' docs of 2026-12-23. A hook can deny a command, but it can't ask, and it's the weaker gate: it gets the command as one text, where a tool takes it apart as a shell would. So asink uses a tool's own rule first.

**Why not `.env` yet:** one line would mean five things. Claude Code covers its file tools and commands such as `cat`, but not a script. Codex has it only in a profile that replaces your sandbox settings. Gemini CLI covers its file tools, and not `cat`. Grok Build's Terminal UI covers both, and its Agents Window has `.cursorignore`. Antigravity takes a folder's path, and no pattern.

**The owner decides:** whether to ship before that, for the tools with rules of their own. Recommended: no. The same line would then hold in one teammate's tool and not in another's.

**Try first:** PT5, whether the Agents Window reads a rule in `.claude/settings.json`. If it does, one gap closes. PT6, which file holds the Antigravity App's rules, which one its Shared scope, and whether the CLI keeps asink's rules when it saves a setting. PT7, every tool on Windows. Then, for each tool: does a project's `deny` win over your own `allow`?

## Links on Windows

**Settled:** they stay off until six tests pass there. [The page](windows-links.md) has the tests and what else Windows needs: about 100 lines, and 150 of tests. Until then, a Windows user clones the repository and adds its folder, which works.

**The owner decides:** who has a real Windows machine for the tests. Recommended: wait until someone on Windows asks for links, and ask them to run the six tests with us. The tests watch network sign-ins, so a hosted CI machine isn't enough for the first two.

**Try first:** [tests 1 and 2](windows-links.md#the-six-tests): no sign-in leaves the computer. If they fail, the rest doesn't matter.

## An idea: `asink run`

`asink run reviewer "Check my last commit"` would start one agent in whichever tool you have. Not decided.

- **Few tools can.** Claude Code has `claude -p --agent <name>` (from its docs). OpenCode 2 ran one with `opencode run --agent <name>` (tested). For the others of the ten, no such option turned up in their docs, so asink could only ask the main AI to start the agent.
- **The biggest risk: it runs without its limits, and looks fine.** OpenCode 1 answers `--agent` for an asink agent with a warning, then runs its own full agent instead (tested).
- **So, if it's built:** only for tools that start the agent itself, an error for the others, and never a fallback.
- **Recommended:** not now. It's a second product to keep up with ten tools, and the tools' own commands are short.

## An idea: packages from a website

A place where people share agents, beside folders and git. It isn't designed, and the owner wants its architecture first. These keep its place free, so don't use them up:
- A package's section and its lock entry have exactly one source key. This would be a third, beside `path` and `git`.
- `version` isn't a key of `[packages.<name>]`.
- `owner/name` in `asink add` means nothing, and never a folder or GitHub.
- Everything after "here are the bytes" is shared: the checks, the text, the question, the copies and the hashes.

**To answer first:** who owns a name, and what happens when it changes hands? Can a published version change? What does asink check besides your yes? What does a project learn when an agent it has is taken down? `sync` should stay off the network.

## If people ask

Small things that were left out, with room for each:
- **Agents:** a `skills` list for each. Naming the agents one may start, such as `starts = ["worker"]` (AG4). Claude Code ignores the names in an agent's file. Kimi Code, OpenCode and Kilo Code could do it.
- **Import:** agents in subfolders, YAML text over several lines, choosing between two versions, and skills, servers, hooks or permissions. Also a line in `check` when a file of yours has the `name` of an asink agent under another file name: the tool then loads only one of the two.
- **Packages:** `asink remove`, a one-time import, another name for one agent, skills, one file for each agent, and several packages in one repository.
- **Links:** a folder inside a repository, a hint that a newer tag exists or that a repository was renamed, signatures, and a CI job that opens a pull request.
- **MCP servers:** fixed `env` values, a working folder, timeouts, a list of tools, and OAuth settings.
