# OpenClaw

A design, and the answer is **not now**. Checked on 2026-12-28 in OpenClaw 2026.12.22. **(T)** is tested on macOS with a stand-in for a model, **(D)** from the docs.

OpenClaw is a personal assistant that runs all the time and answers in your chat apps. With 397,000 stars, it has the most of any tool in [tools.md](tools.md). asink could give it agents, and their limits would hold. But it would change how a person's own assistant is set up, for helpers that it mostly wouldn't use.

## Why not now

1. **Nothing for a project.** An agent is an entry in `~/.openclaw/openclaw.json`, with a folder of its own. We put agent files in eight places, in a project and at home, such as `.claude/agents/` and `.agents/agents/`. It read none (T).
2. **The main agent isn't told what a helper is for.** Its prompt doesn't name the helpers. The tool that starts one does, if the AI looks it up. Only another tool, `agents_list`, gives their descriptions (T). So "use after every change" does nothing, and you'd ask for each helper by name.
3. **It changes the person's own assistant.** By default there's one agent, `main`, which isn't in the file. For a second one, OpenClaw also writes down `main` with its folder, an owner for what comes in, and a routing rule for the chat app that's set up (T, with Telegram). Taking the helper out again doesn't undo that (T).
4. **A helper works in its own folder,** and sees your project only if the AI passes its path (T). Each is also an agent you can chat with, with about 1 MB of data once it has run (T).
5. **It's the most work of any tool:** about 260 lines, against 20 to 60 for each of the others. The settings are strict, so one unknown field keeps OpenClaw from starting. They also move: its docs already have a field, `sharedAgentsDir`, that this version refuses (T).

**What would change this:** OpenClaw reads agents from a folder, or tells its main agent what each helper is for. An open pull request, 233993, loads the agent files in Claude Code's plugins, but as skills (D).

## What a person gets today

Their skills, with no change (T):
- Those in `~/.agents/skills/`, in every agent. The main agent sees their names without asking.
- A project's `.agents/skills/`, in a helper that works in that project.

## What to do now

Built: asink says so when someone names it, in `--tools`, in `config.toml` or for an agent, in a project and at home, where it said `unknown tool 'openclaw'`, and to try an upgrade:

```text
asink: --tools: asink writes no agents for OpenClaw, since it reads no agent files. It already uses your skills in ~/.agents/skills/.
```

Nothing is written, as for any unknown tool. The checkboxes don't offer it. It's an entry in `NOT_TOOLS`, in `source.py`, so building OpenClaw takes it out again.

## How its agents work

**The least that works (T):** an entry, which can be empty, a folder with `AGENTS.md`, and the helper's name in the main agent's `subagents.allowAgents`. Without that last one, starting it is `forbidden`. The helper gets its `AGENTS.md`, its own model and its own tools, but not the main agent's instructions.

**The settings file:**
- OpenClaw rewrites it when you change a setting, and as it starts if something is out of date. Each time, comments go (T). A start with nothing to change leaves it alone (T).
- A running gateway takes a change within seconds. It skips a broken file and keeps the last good settings, but the commands stop working, and it doesn't start again until the file is mended (T).

**The agent's folder:** as a helper, OpenClaw wrote nothing in it but a `.openclaw/tmp/`, and that only for one with every tool. After the first direct chat, it had `SOUL.md`, `IDENTITY.md`, `USER.md` and `BOOTSTRAP.md`. `AGENTS.md` stayed as it was (T). Memory goes there too (D).

**Limits hold (T).** With `tools.allow: ["read"]`, a helper was refused each other tool it tried: a new file, an edit, a command, an MCP server's tool, and another agent. It was the same through `dispatch_action`, which calls a tool by name.

| | |
|---|---|
| `allow: ["read", "ls", "notes__*"]` | Those, and all of the MCP server `notes`, but no other server's |
| `allow: []` | Every tool |
| Only names it doesn't know | The helper doesn't run |
| `alsoAllow` for all agents, or `delegateToolsTo` in the main one | No wider |
| Code Mode, if you switch it on | The helper gets a tool that runs JavaScript. Files and commands weren't in reach in four tries, but the docs say it's no security boundary. `codeMode: false` in the helper's own entry takes it away. |

With Codex as its engine, a list like this also takes away Codex's own tools (D).

**Names:** `openclaw` and `crestodian` are its own. `agents add` refuses `openclaw`, but the file can have an entry with either (T). A name has up to 64 characters (T).

## If it's built anyway

Only with `--global`. asink writes its files, and OpenClaw changes its own settings, as Claude Code does for [MCP servers](ARCHITECTURE.md#mcp-servers).

**What asink writes:**
- `~/.openclaw/asink/<name>/AGENTS.md`, with the header as an HTML comment, which the AI sees too (T).
- `~/.asink/openclaw.json`, which says which entries are asink's. An entry has no room for a mark.
- One change, through `openclaw config patch --file`:

```json
{"agents": {"entries": {
  "main": {"subagents": {"allowAgents": ["reviewer"]}},
  "reviewer": {
    "description": "Reviews code changes",
    "workspace": "~/.openclaw/asink/reviewer",
    "model": "ollama/gpt-oss:20b",
    "tools": {"allow": ["read", "ls"], "codeMode": false}
  }
}}}
```

`main` stands for the person's own agent, which can have another name. OpenClaw then added the owner, `main`'s folder and the routing rule for Telegram by itself, and a running one used the helper at once (T). `allowAgents` is replaced whole (D), so asink sends yours too.

**What it refuses:**
- An agent with the name of one you have, or `main`, since the patch would change yours without a word (T).
- `openclaw`, `crestodian`, and names over 64 characters.
- Instructions over 20,000 characters, which it cuts (T).
- `can` with `agents`, at first.

| | |
|---|---|
| `init --global`, and `sync --global` by hand | Files first, then the patch, if something differs. It takes 5 to 9 seconds (T). |
| `sync` from a hook | Only the text. If an entry is out of date, it says to run `asink sync --global`. |
| `check --global` | Compares both, and changes nothing. |
| OpenClaw is dropped | First its entries go, and its names in `allowAgents`. Then each `AGENTS.md` that nobody changed. The agent's chats and notes stay, and so does the setup for several agents. asink says so. |
| `openclaw` in a project | An error that says to use `--global` |

**Hooks:** OpenClaw's run JavaScript or TypeScript in its own process, and no command (D). It can run a command on a schedule (D). Neither is needed: a changed `AGENTS.md` counts the next time the helper starts (T), and the other tools' hooks already run `asink sync --global`.

**Size:** 30 lines for a folder for each agent, 170 for a module that reads the settings, keeps the record and builds the patch, 30 for limits and names, 30 for messages. About 150 of tests.

## Other ways that lost

| Way | Why |
|---|---|
| asink edits the settings itself | Easy to get wrong. With only the helper's entry, the helper took the place of the person's own agent. With `main` as well but not its folder, `main` lost its instructions (T). Python can't keep the comments either. |
| One `$include` for all of asink's agents | OpenClaw reads it, but then refuses `agents add`, and any change to an agent, yours too (T) |
| One `$include` for each agent | OpenClaw's commands keep working (T). But each needs a line in your settings, and if the file is ever missing, OpenClaw doesn't start (T). |
| `openclaw agents add` and `delete` | `add` takes no description or limits, and adds four files to the folder. `delete` puts the whole folder in the Trash, with the agent's notes (T). |
| A Template | Adding it again makes a second agent, `helper-2`, and it writes to the model at once (T) |
| A skill for each agent | OpenClaw does this with the agents in Claude Code's plugins (D). But a skill has no model, no limits and no conversation of its own, so it isn't the agent you wrote. |

## Not known

- Whether a real model would look for helpers by itself.
- A real chat app. The routing rule was read in the settings, and no message was sent.
- Codex or Claude Code as its engine, its sandbox, its app, Windows and Linux.
