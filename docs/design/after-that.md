# After the new tools

Four features that are approved in outline, and one idea. For each: what's settled, what the owner still decides, and what to try first. The designs are in [ARCHITECTURE.md](../../ARCHITECTURE.md). This page only says what's left.

**Suggested order:** starter agents, then hooks in projects, then permissions in projects, which needs them. Links on Windows whenever there's a Windows machine.

## Starter agents

**Settled (PK10):** a small package inside asink. A person adds it with one command, which writes `builtin = "starter"` in place of `path`. It uses what packages have: the preview, the question, the lock and `asink update`. `asink init` prints a note that names the command, and asks nothing. About 15 lines of code.

**The owner decides:**
- **Which agents.** Recommended: three. `reviewer` finds bugs in a change, `tester` runs the tests and reports, and `explainer` answers questions about the code. They're useful in any project, and few enough to look after.
- **Whether they have limits.** Recommended: yes for `reviewer` and `explainer`, with `can = ["read", "web"]`, which Grok Build can keep too. It shows what asink is for. Cost: Codex, Antigravity and OpenCode can't keep it, so they get only `tester`, and asink says so.

**Try first:** each agent on the same three small tasks in every tool that asink writes for. The text is the work, not the code. Then keep it: someone has to repeat that when an agent changes.

## Hooks in projects

**Settled:** `before-tool` hooks for shell commands work at home. The next steps are more actions (`edit`, `mcp`), more events (`after-tool`, `turn-end`, `session-start`), then projects. A project's hook runs only after you approve it on your machine with `asink approve`, and again whenever it changes (H1).

**Three things to settle first,** all in [Approving hooks](../../ARCHITECTURE.md#approving-hooks-h1):
- **A script could change between asink's check and its run.** Recommended: asink runs its own private copy of the script it checked.
- **`CLAUDE_PROJECT_DIR` mustn't choose the project.** Recommended: use the hook's own folder, and block if that isn't in a project.
- **A planted `asink` on Windows.** Recommended: not on Windows at first, as at home.

**The owner decides:**
- **The order.** Recommended: projects right after `edit`, with `mcp` and the three events later. A team's guards, such as "don't edit generated files", need only commands and edits. Cost: a hook at the end of a turn, such as one that runs the tests, comes later.
- **CI, where nobody can approve.** Recommended: hooks block there, and the message says so. Cost: an AI that runs in CI can't use a project with hooks. The other way is a variable that approves everything, and a project could set that too.

**Try first:** T13, one real run in Gemini CLI. T9 and T10 in Grok Build's Agents Window. A hook in a subfolder of a project, in each tool. A new clone, not yet approved: it must block.

## Permissions in projects

**Settled:** `ask` and `deny` only, never `allow`, so a cloned project can't give itself rights (P3). Where a tool has no rule for `deny`, a hook does it. A tool that can't follow a rule is an error, unless you accept the gap by name with `partial` (P4). Rules for files, such as `.env`, come later (P7).

**It waits for hooks in projects,** since Gemini CLI, Antigravity and the Agents Window need a hook for `deny`.

**The owner decides:** whether to ship before that, for the tools with rules of their own. Recommended: no. The same line would then hold in one teammate's tool and not in another's.

**Try first:** PT5, whether the Agents Window reads a rule in `.claude/settings.json`. If it does, one gap closes. PT6, which file holds the Antigravity App's rules. PT7, Windows. Then, for each tool: does a project's `deny` win over your own `allow`?

## Links on Windows

**Settled:** `asink add <address>` stays off on Windows until six tests pass there. It also needs a Job Object, which stops git and all it started, a check on the temporary folder's size, Git for Windows 2.53.0(2) or newer, and two settings for Git Credential Manager. About 100 lines, and 150 of tests. Until then, a Windows user clones the repository and adds its folder, which works.

**The owner decides:** who has a real Windows machine for the tests. Recommended: wait until someone on Windows asks for links, and ask them to run the six tests with us. The tests watch network sign-ins, so a hosted CI machine isn't enough for the first two.

**Try first:** tests 1 and 2, in [Links on Windows](../../ARCHITECTURE.md#links-on-windows): no sign-in leaves the computer. If they fail, the rest doesn't matter.

## An idea: `asink run`

`asink run reviewer "Check my last commit"` would start one agent in whichever tool you have. Not decided.

- **Few tools can.** Claude Code has `claude -p --agent <name>` (from its docs). OpenCode 2 ran one with `opencode run --agent <name>` (tested). For the others of the ten, no such option turned up in their docs, so asink could only ask the main AI to start the agent.
- **The biggest risk: it runs without its limits, and looks fine.** OpenCode 1 answers `--agent` for an asink agent with a warning, then runs its own full agent instead (tested).
- **So, if it's built:** only for tools that start the agent itself, an error for the others, and never a fallback.
- **Recommended:** not now. It's a second product to keep up with ten tools, and the tools' own commands are short.
