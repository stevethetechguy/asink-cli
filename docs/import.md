# Importing agents

[README](../README.md) · [Install](install.md) · [Agents](agents.md) · **Import** · [Packages](packages.md) · [Open models](open-models.md) · [Every project](global.md) · [Skills](skills.md) · [MCP servers](mcp-servers.md) · [Hooks](hooks.md) · [Permissions](permissions.md) · [Files](files.md) · [Commands](commands.md) · [Stability](stability.md)

If you already have agents in your tools' folders, such as `.claude/agents/`, `asink import` puts them in `.asink/agents.toml`, so you don't retype them. Run `asink init` first, then:

```console
$ asink import
left out  .codex/agents/pr_explorer.toml: a name is lowercase letters, digits and hyphens. Change its name to pr-explorer there, then run asink import.
The agents you choose go in .asink/agents.toml, which you commit. Leave out any you want to keep private.
3 agents. 1 isn't checked, because importing it would change what it can do, or drop what may be a limit. Read its line first.
? Which agents should asink take over? (space to check, enter to confirm)
   [x] implementer  from .claude/agents/implementer.md, .codex/agents/implementer.toml
   [ ] researcher   would also get WebFetch; can read and use the web, so not in Codex; from .claude/agents/researcher.md
   [x] reviewer     can read and run commands, so not in Codex; from .claude/agents/reviewer.md
saved   .asink/imported/.claude/agents/implementer.md
saved   .asink/imported/.codex/agents/implementer.toml
saved   .asink/imported/.claude/agents/reviewer.md
updated .asink/agents.toml
wrote .claude/agents/implementer.md
wrote .codex/agents/implementer.toml
wrote .claude/agents/reviewer.md
wrote .gemini/agents/implementer.md
wrote .gemini/agents/reviewer.md
Your originals are in .asink/imported/. Delete it once the new copies work for you.
```

- **Nothing changes until you press enter.** To only look, press Ctrl+C.
- **An agent you don't check stays as it is,** and keeps working in its own tool.
- **Commit** `.asink/agents.toml` and the copies.
- **Delete `.asink/imported/`** once the new copies work for you.

asink reads the folders of the tools in `.asink/config.toml`. For OpenCode that's `.opencode/agents/`, so first move any agents in its older folder, `.opencode/agent/`, there. For Kilo Code it's `.kilo/agents/`, and it has [more older folders](files.md). For Pi it's `.pi/agents/`. Its extensions also read `.agents/agents/`, so unless you use Antigravity too, move agents from there. The import says so if it finds any there or in those older folders. `pi-subagents` reads the rest of `.agents/` too, but the import doesn't, and says nothing about agents there. For oh-my-pi it's `.omp/agents/`, for Goose `.goose/agents/`, and for Hermes `.hermes/agents/`. Goose also reads `.agents/agents/` and, in your home folder, `~/.config/goose/agents/`, so the same goes for those. `asink import --global` does the same for your home folder. An import never takes agents from one to the other.

If a project isn't yours, read an agent before you import it. Its text then goes to every tool you use.

## Which boxes are checked

An agent is checked already if it would keep every limit it has. Read the line of one that isn't before you check it. What it would lose or gain comes first on the line, and its files last:

| The line says | Meaning |
|---|---|
| `would also get WebFetch` | The agent could use a tool it can't use now. asink's `web` gives both searching and fetching, for example. |
| `would lose maxTurns` | asink can't write that field, and it may be a limit. This includes any field asink doesn't know. |
| `"Bash(git *)" already allows every command in Claude Code, and so would this` | You may have meant a limit, but Claude Code ignores what's in the brackets there. |
| `"Agent(worker)" already allows every agent in Claude Code, unless a whole session runs as this agent, and this would allow every agent there too` | The names limit it only in a session run with `claude --agent`. asink's copy would drop that limit. |
| `in Grok Build it gives no shell today, and would` | The `grok` command line reads `.claude/agents/` too, and there `Bash(git *)` gives no commands at all. asink writes `Bash`, which gives all of them. |
| `in Grok Build it starts no agents today, and would` | The `grok` command line lets an agent with `Agent(worker)` start none. asink writes `Agent`, which lets it start any. |
| `sandbox_mode = "read-only" does nothing in Codex today, and would go` | The same, in Codex. The line says how to get that limit from asink. |
| `tools does nothing in Goose today, and would go` | The same, in Goose, which ignores every limit in an agent's file. |
| `Grok Build would also read Claude Code's copy, without all its limits` | Grok Build reads `.claude/agents/` too, and this agent wasn't there before. Goose does too, and gets a line like this one: `Goose would also read Claude Code's copy, without any of its limits`. |
| `would be a subagent only, not a main agent too` | In OpenCode and Kilo Code, `mode: all` lets you pick the agent for a whole session too. asink writes only subagents. |

Other notes don't uncheck a box:

| The line says | Meaning |
|---|---|
| `can read and run commands, so not in Codex` | What the agent may do, as [a limit](agents.md#limiting-an-agent), and which of your tools can't enforce it. The agent doesn't go to those. |
| `Grok Build also reads Claude Code's copy, without all its limits` | It reads your original there today, so this alone is nothing new. The same goes for Goose. |
| `not in Codex, which keeps its own` | Codex has another agent with that name, or a file where the copy would go. asink leaves that file alone. |
| `not in Qwen Code, which takes only instructions of 10 characters or more` | Qwen Code wouldn't load the agent, because of its name or its instructions, and wouldn't tell you. The line says why, and the agent doesn't go there. |
| `without color` | asink can't write that field, and the agent can do no more without it. In Codex, this includes a `sandbox_mode` of `workspace-write` or `danger-full-access`, which does nothing there. |
| `already in .asink/agents.toml` | An earlier import stopped before its end. This one finishes it. |

If the same agent is in several tools, asink makes one agent of them, with each tool's model. If they differ, it takes the first, in the order Claude Code, Codex, Gemini CLI, Grok Build, Antigravity, OpenCode, Qwen Code, Kilo Code, Pi, oh-my-pi, Goose, Hermes, and the other tools keep theirs. To join them later, delete the other file and edit the agent's `tools`.

## Agents that are left out

asink leaves out an agent it can't read for sure, rather than guess and miss a limit. Its line says why and what to change. Common reasons:

- **Its name** has a capital letter, a space or an underscore, or more than 64 characters. asink doesn't rename it, since other agents may mention it.
- **Its fields** aren't each on one line, as `name: value`. Put a value with a colon or another symbol in `"double quotes"`. Lists are fine.
- **Its `tools` is empty,** which means no tools in Claude Code and every tool in Grok Build and Qwen Code.
- **It's a main agent in OpenCode or Kilo Code,** which is any without `mode: subagent` or `mode: all`, or it changes one of the tool's own, such as `plan`.
- **It sets a limit in OpenCode or Kilo Code,** with `permission`, `permissions` or `tools`. asink can't keep limits there.
- **It sets a limit in Pi,** with one of those, `excludeTools`, `disallowed_tools` or `disallowedTools`. asink can't be sure that your extension keeps it.
- **It sets a limit in oh-my-pi,** with `tools`, `mcp` or `spawns`. An extension's tools get past it.
- **It has a name that oh-my-pi keeps:** `main`, `sub` or `task`.
- **It lists an MCP server's tools in Qwen Code.** asink can't keep an agent to those there.
- **Qwen Code doesn't load it,** for its name, or for instructions that are too short: see [Agents](agents.md#asinkagentstoml).
- **Kilo Code fills in some of its text,** such as `{env:NAME}` or `{file:path}`. asink can't, so the agent works only there.
- **It's a link,** or in a folder below the tool's folder of agents.
- **Its name is taken** by an agent in `.asink/agents.toml` that isn't the same, or whose `tools` leave this tool out.
- **It has too many fields, tools or MCP servers** for its line to say what would become of each.
- **It has a character you can't see,** as [Agents](agents.md#asinkagentstoml) explains.

## Your originals

asink saves each original in `.asink/imported/`, byte for byte, before it replaces anything. It never writes over a saved file, and stops if an original changed since it was read. If an import stops partway, it says which command finishes it: `asink import`, or `asink sync` once all your originals are replaced. An agent whose box wasn't checked at the start isn't checked then either, so check it again.

If a link makes two tools' folders one, such as `.agents/agents` to `.claude/agents`, asink stops before it changes anything. Remove the link first.

To go back, do this **in this order**, so your original is never in the way of asink's copy:

1. Take the agent out of `.asink/agents.toml`.
2. Run `asink sync`, which removes the copies.
3. Move its file back from `.asink/imported/`.

If you moved it back first, `asink sync` stops and says that the file has no asink header. Don't delete the file: it's your only original. Do step 1, then run `asink sync`.

`.asink/imported/` has a `.gitignore` of its own, so git ignores all of it. `git clean -x` deletes it, so it isn't a lasting backup.

## Private agents

`.asink/agents.toml` is committed, so an agent you import is shared with everyone who has the project. asink doesn't look at what git ignores. To keep an agent private, leave its box unchecked. To share it only between your own tools, write it in [`.asink/agents.local.toml`](agents.md#local-agents) by hand.

## In scripts, and for AI tools

Only a person can import, since it replaces files you wrote. Outside a terminal, or when an AI tool runs it, `asink import` prints the list, changes nothing, and exits with 1 if there's something to import.
