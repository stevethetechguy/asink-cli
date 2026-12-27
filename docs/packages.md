# Packages

[README](../README.md) · [Install](install.md) · [Agents](agents.md) · [Import](import.md) · **Packages** · [Open models](open-models.md) · [Every project](global.md) · [Skills](skills.md) · [MCP servers](mcp-servers.md) · [Hooks](hooks.md) · [Permissions](permissions.md) · [Files](files.md) · [Commands](commands.md) · [Stability](stability.md)

A package is a folder of agents that you use in more than one project. You keep the agents there, and add them to each project. When you change one, each project gets the change once you've seen it and said yes.

It needs asink 1.1.0 or newer. So does everyone who works in the project, since an older asink stops at a section it doesn't know.

## Make one

Make a folder next to your projects, such as `my-agents`, with an `agents.toml` in it. It has [the format you know](agents.md#asinkagentstoml):

```toml
[agents.reviewer]
description = "Reviews code for bugs. Use after making changes."
readonly = true
instructions = '''
Review the changes for bugs and missing tests.
List the worst first.
'''

[agents.tester]
description = "Writes and runs tests. Use when code has no tests."
can = ["read", "edit", "shell"]
instructions = '''
Write tests for the change, then run them.
'''
```

You can also give it a name, a version and a description, in a `config.toml` beside it. Without a name, asink uses the folder's.

```toml
[package]
name = "my-agents"
version = "1.0.0"
description = "The agents I use everywhere."
```

A project that uses asink is a package as it is: `asink add ../shop` offers the agents in `../shop/.asink/agents.toml`.

## Add it to a project

In a project where you've run `asink init`, give `asink add` the folder's path: `../my-agents` if it's next to the project, or `./my-agents` if it's inside it. One that starts with `~/`, `/` or a Windows drive works too. First you choose the agents:

```console
$ asink add ../my-agents
my-agents 1.0.0, from ~/dev/my-agents/agents.toml
It says: "The agents I use everywhere."
Grok Build also reads Claude Code's copies, and may ignore their limits. If nobody on this project uses it, take it out with asink init.
? Which agents do you want? (space to check, enter to confirm)
 » [x] reviewer  read-only
   [x] tester    can read, edit files and run commands; may have NO LIMITS in Grok Build
```

These screens are with all five tools, which `asink init` starts with. With fewer, you see fewer of the lines about them.

Then asink shows you the agents' text, and asks once more. Read it first: an agent's text tells an AI what to do.

```console
== reviewer
+description = "Reviews code for bugs. Use after making changes."
+readonly = true
+instructions = '''
+Review the changes for bugs and missing tests.
+List the worst first.
+'''
== tester
+description = "Writes and runs tests. Use when code has no tests."
+can = ["read", "edit", "shell"]
+instructions = '''
+Write tests for the change, then run them.
+'''
== Summary
reviewer isn't in Codex, which can't keep an agent from editing files.
reviewer isn't in Antigravity, which can't keep an agent off your MCP servers.
.asink/agents.toml will say that tester goes only to Claude Code and Gemini CLI.
NEW          reviewer  read-only
NEW          tester    can read, edit files and run commands; may have NO LIMITS in Grok Build
? 1 agent may have no limits in Grok Build. Copy 2 new agents into files you commit? (y/N) y
updated .asink/agents.toml
copied  .asink/agent-packages/my-agents/agents.toml
wrote .asink/agent-packages/lock.toml
wrote .claude/agents/reviewer.md
wrote .gemini/agents/reviewer.md
wrote .cursor/agents/reviewer.md
wrote .grok/agents/reviewer.md
wrote .claude/agents/tester.md
wrote .gemini/agents/tester.md
```

Commit all of these. Everyone in the project then has the agents, without having the folder: `asink sync`, `asink check` and the hooks read only what's in the project. They never look in the folder, or use the network.

For the agents in your home folder, which every project gets, use `asink add ~/my-agents --global`.

## Get its changes

Change an agent in `my-agents`, and nothing happens in your projects yet. As an example, make these changes there. In `agents.toml`:

- In `reviewer`, change the second line of the instructions to `List the worst first, each with its file and line.`
- In `tester`, let it use the web: `can = ["read", "edit", "shell", "web"]`
- At the end, add a planner:

  ```toml
  [agents.planner]
  description = "Plans a change before it's made."
  can = ["read"]
  instructions = '''
  Write the plan. Change nothing.
  '''
  ```

In `config.toml`, write `version = "1.1.0"`. Then run `asink update` in the project:

```console
$ asink update
my-agents 1.0.0 -> 1.1.0, from ~/dev/my-agents/agents.toml
== reviewer
 Review the changes for bugs and missing tests.
-List the worst first.
+List the worst first, each with its file and line.
 '''
== tester
 description = "Writes and runs tests. Use when code has no tests."
-can = ["read", "edit", "shell"]
+can = ["read", "edit", "shell", "web"]
 instructions = '''
== planner
+description = "Plans a change before it's made."
+can = ["read"]
+instructions = '''
+Write the plan. Change nothing.
+'''
== Summary
Grok Build may ignore some agents' limits. If nobody on this project uses it, take it out with asink init.
.asink/agents.toml will say that planner goes only to Claude Code and Gemini CLI.
CHANGED      reviewer  instructions
NEW          planner   can only read; may have NO LIMITS in Grok Build
CAN DO MORE  tester    can read, edit files and run commands -> can also use the web; may have NO LIMITS in Grok Build
? 2 agents may have no limits in Grok Build. Copy 1 new agent and 2 changed, 1 of which can do more, into files you commit? (y/N) y
```

Look at the summary's last rows most: they're the agents that can do more than before. Then commit what changed, as before.

If your folder is behind the project, the summary has a row such as `OLDER        my-agents  1.1.0 -> 1.0.0`. Then say no, and bring the folder up to date first.

**Only someone who has the folder can run `asink update`.** For everyone else, it says that the folder isn't on their computer, and leaves the agents as they are. They get the changes with the project, once you've committed them.

`asink update my-agents` updates only that package. Both commands need you, in a terminal. If an AI tool runs them, they show what they would do and change nothing. If there's something to change, they then exit with 1.

## Choose, change or remove its agents

`asink add` puts a section for the package at the end of `.asink/agents.toml`. It has an `agents` line only if you left some out:

```toml
[packages.my-agents]
path = "../my-agents"
agents = ["reviewer", "tester"]
```

For an agent that may have no limits in Grok Build, asink also adds a section with `from`. It keeps the agent out of the tools that can't hold it to its limits:

```toml
[agents.tester]
tools = ["claude-code", "gemini-cli"]
from = "my-agents"
```

**To choose other agents,** change the `agents` line, or add one. Then run `asink update`. Without the line, you get all of them, new ones too. If you leave out an agent that has a section with `from`, delete that section as well.

**To change an agent in this project only,** give it a section with `from`, or add a line to the one it has. Then run `asink sync`:

```toml
[agents.reviewer]
from = "my-agents"
model = { claude-code = "opus" }
```

It can set `model`, `tools`, `can`, `readonly` and `mcp`. It can only make the agent's limits stricter. `mcp` is the exception: it can name your own servers, and `asink check` then says so.

To change its text, or allow it more, [make it your own agent](#make-an-agent-your-own).

**If the folder moves,** change `path` in `.asink/agents.toml`, then run `asink update`. `asink sync` keeps working until you change `path`, and then stops until you update.

**To remove the package,** delete its `[packages.my-agents]` section, and each section with `from = "my-agents"`. Then run `asink sync`. It removes the package's files and the copies.

### Make an agent your own

This works for any change to a package's agent, such as `tester`. From then on, it no longer gets the package's changes.

1. Copy its whole section, from `[agents.tester]` to the end of its instructions, from `.asink/agent-packages/my-agents/agents.toml` into `.asink/agents.toml`. If that has an `[agents.tester]` already, put the copy in its place, but keep the lines you had there, apart from `from`: they may be limits you set. If the copy has the same line, delete the copy's. `readonly` and `can` count as the same line.
2. In `[packages.my-agents]`, list the other agents you want, such as `agents = ["reviewer", "planner"]`. If there are none, delete that section.
3. Make your change in `[agents.tester]`. If you made it in a copy before, such as `.claude/agents/tester.md`, delete that copy.
4. Run `asink sync`. If it says that some of your tools can't keep the agent's limits, add the `tools` line from that error to `[agents.tester]`, and run it again.

## If git finds a conflict

Don't edit the files in `.asink/agent-packages/`. If they aren't as asink wrote them, `asink sync` and `asink check` stop, and `asink update` shows you all of the text as new.

The exception is a merge conflict in `.asink/agent-packages/lock.toml`:

- **Each branch added a package:** keep both. Delete only the lines that git added, which start with `<<<<<<<`, `=======` and `>>>>>>>`. Do the same in `.asink/agents.toml`.
- **Both branches updated the same package:** choose one side. Take that side of the lock and of the package's own `agents.toml` in that folder. If git left a conflict in `.asink/agents.toml`, take that side there too. If `asink sync` then names an agent that side doesn't have, delete its section.

Then run `asink sync`, which also puts right the tools' copies. You don't need the package's folder for this.

## Good to know

- **A name is used once.** If you have an agent with the same name, `asink add` leaves the package's out and says so.
- **Some tools can't hold an agent to its limits.** asink leaves a package's agent out of those, and says so. If that's all of your tools, `asink add` doesn't offer it.
- **Grok Build is different.** It also reads Claude Code's copies, and may ignore their limits. So asink tells you which agents that's true for, before you say yes and in `asink check`. If nobody on the project uses Grok Build, run `asink init` and uncheck it.
- **A copy says which package it's from.** If you own the package, change the agent there. If not, [make the agent your own](#make-an-agent-your-own).
- **A package brings only agents.** asink leaves out its skills, and agents it has from another package. If it has MCP servers, hooks or permissions, asink takes nothing from it. It opens only the package's `agents.toml` and `config.toml`.
- **A package can't have what looks like a key,** in an agent or in what it says of itself. asink takes nothing from it until it's out. A short example, such as `ghp_...`, is fine.
- **Your home folder, `~/.asink/` and the project itself** can't be packages. Nor can a network folder, unless on Windows it has a drive letter.
- **A project can have 100 packages.** In a package, an agent's name and an MCP server's have at most 64 characters.
- **Links aren't supported yet.** For a package on GitHub, clone it next to your project with git, then add its folder.
- **asink doesn't judge the text.** Add only packages from people you trust, and read what `asink add` and `asink update` show.
