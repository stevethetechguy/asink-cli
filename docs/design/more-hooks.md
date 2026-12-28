# More hooks

What's designed for hooks and not built. asink 1.2.0 has the first step: in your home folder, on macOS and Linux, a `before-tool` hook for `shell` that can block a command. How that works is in [ARCHITECTURE.md](ARCHITECTURE.md#hooks), and all of its rules hold for the rest.

| Step | What | What it needs |
|---|---|---|
| 2 | The actions `edit` and `mcp` | More rows in the tables, and an entry of its own for each action, so Codex's review of the `shell` entry stays |
| 3 | The events `after-tool`, `turn-end` and `session-start` | Three more kinds of answer, and the rules for subagents and turns that end twice |
| 4 | Hooks in a project | [Three open points](#hooks-in-a-project), and the table of folders below |

The tool facts below are from 2026-12-21 to 2026-12-23: Claude Code 2.1.357, Codex 0.180.0, Gemini CLI 0.71.1 (only its docs and source), Grok Build's Terminal UI 2.0.25 and Antigravity CLI 1.6.3. The Agents Window is from its docs. Check them again before you build.

## Events and answers

| `event` | When | A script can answer |
|---|---|---|
| `session-start` | A session starts or resumes | Nothing. Only a failure is reported. |
| `before-tool` | Before a shell command, an edit or an MCP call | `{"block": "<reason>"}` |
| `after-tool` | After one | `{"context": "<text>"}`, for the AI |
| `turn-end` | The AI finishes its reply | `{"block": "<reason>"}`: it keeps working, with the reason as its next instruction |

- Exit 2 with text on stderr means `block`, or `context` after a tool.
- **`turn-end` runs at most once in a row** (D5). The input's `continued` is always `false` until that limit is lifted.
- **After a tool, every hook runs,** and their texts are joined, each after its hook's name. Before a tool and at a turn's end, the first block wins.
- **A failed hook** blocks before a tool. After one, at a session's start and at a turn's end, the AI and you are told, and the work goes on.
- **A turn can end twice** in Claude Code and Antigravity: once while a background subagent works, and again when it's done. So a `turn-end` hook must be safe to run twice.
- **For a subagent in Antigravity,** `Stop` and `SessionStart` fire too. asink runs neither: its `conversationId` isn't its `rootConversationId`.

## The entries

| Settings file | `session-start` | `after-tool` | `turn-end` |
|---|---|---|---|
| `.claude/settings.json`, `.codex/hooks.json` | `SessionStart` | `PostToolUse` | `Stop` |
| `.gemini/settings.json` | `SessionStart` | `AfterTool` | `AfterAgent` |
| `.grok/hooks/asink.json`, `.cursor/hooks.json` | `sessionStart` | `postToolUse` | `stop` |
| `.agents/hooks.json` | `SessionStart`, a flat list | `PostToolUse` | `Stop`, a flat list |

For Gemini CLI, `before-tool` is `BeforeTool`. It has no setting that blocks when asink can't run, and its timeouts are in milliseconds.

| Matcher | `edit` | `mcp` |
|---|---|---|
| Claude Code | `Edit`, `Write`, `NotebookEdit` | `mcp__.*` |
| Codex | `apply_patch`, `Edit`, `Write` | `mcp__.*` |
| Gemini CLI, whose `shell` is `run_shell_command` | `write_file`, `replace` | `mcp_.*` |
| Grok Build, both files | `Write`, `Edit`, `search_replace`, `write`, `hashline_edit` | `MCP:.*`, `mcp__.*`, `.+__.+` |
| Antigravity | `write_file`, `edit_file` | `call_mcp_tool`, `mcp_.*` |

At first, a hook for `edit` can't see the path, and one for `mcp` can't see the server. Codex has the path only inside the patch's text, Grok Build doesn't document its key, and the Agents Window gives the server's name only in another event.

## Reading and answering

| | A turn already continued | Text after a tool | Keep working at a turn's end |
|---|---|---|---|
| Claude Code, Codex | `stop_hook_active` | `hookSpecificOutput.additionalContext` | `{"decision": "block", "reason": "..."}` |
| Gemini CLI | `stop_hook_active` | The same. Never exit 2, which hides the tool's result. | `{"decision": "deny", "reason": "..."}` |
| Grok Build | `stopHookActive`, `stop_hook_active`, or `loop_count` above 0 | `additional_context`, and Claude Code's form | `{"decision": "block", "reason": "...", "followup_message": "..."}` |
| Antigravity | `continuationActive` | `overwriteResult`: the tool's output, then the text | `{"decision": "continue", "reason": "..."}` |

- **Before a tool, Gemini CLI** blocks on exit 2 with the reason on stderr, and `{"decision": "deny", "reason": "..."}`.
- **In Grok Build's Terminal UI,** `Stop` fires once more as a session ends. Turn-end hooks run only when `reason` is missing or `end_turn`.
- **Codex on Windows:** answer with exit 0 and a JSON deny. PowerShell can turn exit 2 into 1, which lets the call through. This is from Codex's source (T12).

## Hooks in a project

**Three points to settle first:**
1. **The gap between checking a script and running it.** Either asink runs a private copy that it checked, or it's shown that the AI's sandbox can't write there.
2. **CI,** where nobody can approve.
3. **`CLAUDE_PROJECT_DIR`.** It's a variable, and the environment mustn't choose which approval counts.

| Tool | Where asink would look for the project | The input's `cwd` |
|---|---|---|
| Claude Code | `CLAUDE_PROJECT_DIR`, which stayed the project's root after a `cd`. Without it, the hook's own folder. | The session's current folder, which follows `cd` |
| Codex | The hook's own folder: always the session's | The call's folder, which the AI can choose |
| Gemini CLI | The hook's own folder | The same folder |
| Grok Build's Terminal UI | The hook's own folder: the project's root | The project's root, also after a `cd` |
| Agents Window | The hook's own folder. Not tested. | `workspace_roots`, if it lists one folder |
| Antigravity | The hook's own folder: `<project>/.agents` | The project |

- **From there, the nearest folder with an `.asink/` that you own,** below your home folder. Never from the input's `cwd`. A hostile clone inside your project has no approval on your machine, so its hooks block.
- **The command** is `asink hook <tool> <event>`. It's committed, so it can't name a path on one machine. On Windows, cmd.exe looks in the current folder first, so a planted `asink.cmd` has to be ruled out.
- **A sync hook never adds an entry,** or trusting a folder for its sync hook would let it install code. It says that one is missing.
- **`.asink/hooks/** -text`** goes in `.gitattributes`, since the fingerprint is over raw bytes.
- **Not in `agents.local.toml`,** since the entries land in settings that are committed.
- **No hooks from packages** at first. Later only with an opt-in by package and hook in your own file, the lock pinning each file by hash, and none for `--global`.

## What each tool has besides

| Moment | Status |
|---|---|
| Block a prompt; before a subagent starts; a tool's result or failure; only some session starts | Possible everywhere, with a workaround in at least one tool |
| Text for the AI at a session's start, or with a prompt | Not in Grok Build's Terminal UI |
| A session's end; before compaction | Not in Antigravity |
| Before a file is read, or the web is used | Not in Codex |
| A subagent's start or stop; a turn that's interrupted | Not in Gemini CLI |
| A turn that ends on an API error | Not in Codex or Gemini CLI |
| After compaction; notifications; permission questions; each model call | Missing in several |
| Hooks for one agent (D4) | Only Claude Code and Grok Build's Terminal UI take them in an agent's file |

## Tests that are still open

| # | What to find out | Before |
|---|---|---|
| T9 | The Agents Window: does each hook run once, and which mark does Claude Code's entry get there? What does a broken pipe on stdin do? | The `note` for Grok Build goes |
| T10 | The Agents Window: do the entries match, block with the reason, and block on failure with `failClosed`? What's the maximum timeout? | The same |
| T11 | Claude Code: a version before 2.1.295 with `onFailure`, a settings `env` that reaches hooks, and `disableAllHooks` | Step 4 |
| T12 | Codex on Windows: which shell runs hooks, does exit 0 with a JSON deny block, and does a planted `asink.cmd` run? | Windows |
| T13 | Gemini CLI, where nothing has been run: the four events, a subagent's calls, the warning for a changed command, the maximum timeout, `PYTHONPATH` from a project's `.env`. In its source, a missing program blocks and a crash goes ahead. | Gemini CLI gets hooks (H4) |
| T14 | Antigravity: `edit_file`, whether `{}` skips a question, the maximum timeout, a broken pipe, the App | Step 2 |
| T15 | Does the Agents Window run a project's hooks before the workspace is trusted? In the app's code, with workspace trust off, the default, every workspace counts as trusted. | Step 4 |
| T17 | Windows: your home folder without reading `USERPROFILE`, and a private folder for the record. Also `.cmd` programs in `run`. | Hooks on Windows |
