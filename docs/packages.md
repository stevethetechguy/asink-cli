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

In a project where you've run `asink init`, give `asink add` the folder. Start it with `./`, `../`, `~/` or `/`, or on Windows with a drive. First you choose the agents:

```console
$ asink add ../my-agents
my-agents 1.0.0, from ~/dev/my-agents/agents.toml
It says: "The agents I use everywhere."
? Which agents do you want? (space to check, enter to confirm)
 » [x] reviewer  read-only
   [x] tester    can read, edit files and run commands
```

Then asink shows you their text, and asks once more. Read it first: an agent's text tells an AI what to do.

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
NEW          reviewer  read-only
NEW          tester    can read, edit files and run commands
? Copy 2 new agents into files you commit? (y/N) y
updated .asink/agents.toml
copied  .asink/agent-packages/my-agents/agents.toml
wrote .asink/agent-packages/lock.toml
wrote .claude/agents/reviewer.md
wrote .gemini/agents/reviewer.md
wrote .claude/agents/tester.md
wrote .gemini/agents/tester.md
```

Commit all of these. A teammate then has the agents without having the folder: `asink sync`, `asink check` and the hooks read only what's in the project. They never look in the folder, or use the network.

For the agents in your home folder, which every project gets, use `asink add ~/my-agents --global`.

## Get its changes

Change an agent in `my-agents`, and nothing happens in your projects yet. Say you change the reviewer's text, let the tester use the web, add a planner, and make it version 1.1.0. Then run `asink update` in a project:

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
CHANGED      reviewer  instructions
NEW          planner   can only read
CAN DO MORE  tester    can read, edit files and run commands -> can also use the web
? Copy 1 new agent and 2 changed, 1 of which can do more, into files you commit? (y/N) y
```

Look at the summary's last rows most: they're the agents that can do more than before. `asink update my-agents` updates only that package.

Both commands need you, in a terminal. If an AI tool runs them, they show what they would do, change nothing, and exit with 1.

## Choose, change or remove its agents

`asink add` puts this in `.asink/agents.toml`. The `agents` line is there only if you left some out:

```toml
[packages.my-agents]
path = "../my-agents"
agents = ["tester"]
```

- **To choose other agents,** change that line, then run `asink update`. Without the line, you get all of them, new ones too.
- **To change an agent in this project only,** add a section with `from`, then run `asink sync`:

  ```toml
  [agents.tester]
  from = "my-agents"
  model = { claude-code = "opus" }
  ```

  It can set `model`, `tools`, `can`, `readonly` and `mcp`. It can only make the agent's limits stricter. `mcp` is the exception: it can name your own servers, and `asink check` then says so.
- **To change its text, or allow it more,** make it your own agent: copy its section from `.asink/agent-packages/my-agents/agents.toml` into `.asink/agents.toml`, and take it out of the package's `agents`.
- **If the folder moves,** change `path`, then run `asink update`. Until then, `asink sync` stops.
- **To remove the package,** delete its section, and those with `from` for it. The next `asink sync` removes its files and the copies.

Don't edit the files in `.asink/agent-packages/`, or `.asink/agent-packages/lock.toml`, which says what they should be. If they differ, `asink sync` and `asink check` stop, and `asink update` shows you all of the text as new.

## Good to know

- **A name is used once.** If you have an agent with the same name, `asink add` leaves the package's out and says so.
- **Some tools can't hold an agent to its limits.** asink leaves a package's agent out of those, and says so. Grok Build also reads Claude Code's copies, without all their limits. So if you use both, such an agent starts unchecked in `asink add`. If you check it, asink adds a section with `tools` that says it's fine with you.
- **A package brings only agents.** asink leaves out its skills, and agents it has from another package. If it has MCP servers, hooks or permissions, asink takes nothing from it. It opens only the package's `agents.toml` and `config.toml`.
- **A package can't have what looks like a key,** in an agent or in its description. asink takes nothing from it until it's out. A short example, such as `ghp_...`, is fine.
- **Your home folder, `~/.asink/` and the project itself** can't be packages. Nor can a network folder, unless on Windows it has a drive letter.
- **Links aren't supported yet.** For a package on GitHub, clone it next to your project with git, then add its folder.
- **asink doesn't judge the text.** Add only packages from people you trust, and read what `asink add` and `asink update` show.
