# Packages

[README](../README.md) · [Install](install.md) · [Agents](agents.md) · [Import](import.md) · **Packages** · [Open models](open-models.md) · [Every project](global.md) · [Skills](skills.md) · [MCP servers](mcp-servers.md) · [Hooks](hooks.md) · [Permissions](permissions.md) · [Files](files.md) · [Commands](commands.md) · [Stability](stability.md)

A package is a set of agents that you use in more than one project. You keep it in one place, and add it to each project. When it changes, each project gets the change once you've seen it and said yes. It can be your own, or someone else's.

| Where it's kept | What it needs |
|---|---|
| In a git repository, such as one on GitHub. You give asink its link. | asink 1.2.0 or newer, and git. On Windows, [use a folder](#from-a-folder) for now. |
| In a folder on your computer | asink 1.1.0 or newer |

Everyone who works in the project needs that version of asink, since an older one stops with an error. They need nothing else, on Windows too: the agents are in the project.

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

You can also give it a name, a version and a description, in a `config.toml` beside it. Without a name, asink uses the folder's, or the last part of the link.

```toml
[package]
name = "my-agents"
version = "1.0.0"
description = "The agents I use everywhere."
```

Then put the folder in a git repository, with those files at its top, and push it, as you would any project. There's nothing to publish and no account to make. If the agents are only for you, on one computer, you can skip this and [add the folder](#from-a-folder).

A project that uses asink is a package as it is: asink then offers the agents in its `.asink/agents.toml`.

## Add it to a project

In a project where you've run `asink init`, give `asink add` the link: the repository's whole address, as your browser shows it. First you choose the agents:

```console
$ asink add https://github.com/you/my-agents
Reading https://github.com/you/my-agents
my-agents 1.0.0, from https://github.com/you/my-agents at 3f9c2ab04d1c
It says: "The agents I use everywhere."
Grok Build also reads Claude Code's copies, and may ignore their limits. If nobody on this project uses it, take it out with asink init.
? Which agents do you want? (space to check, enter to confirm)
 » [x] reviewer  read-only
   [x] tester    can read, edit files and run commands; may have NO LIMITS in Grok Build
```

These screens are with the five tools that `asink init` starts with: Claude Code, Codex, Gemini CLI, Grok Build and Antigravity. With fewer, you see fewer of the lines about them.

`3f9c2ab04d1c` is the start of the commit's id, git's name for exactly this text.

Then asink shows you the agents' text, and asks once more. Read it first, most of all if it isn't yours: an agent's text tells an AI what to do.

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

Commit all of these. Everyone in the project then has the agents, and does nothing else: `asink sync`, `asink check` and the hooks read only what's in the project. They never go to the package, or use the network.

For the agents in your home folder, which every project gets, add `--global`.

### From a folder

Give `asink add` the folder's path: `../my-agents` if it's next to the project, or `./my-agents` if it's inside it. One that starts with `~/`, `/` or a Windows drive works too.

```sh
asink add ../my-agents
```

What you see is the same, but it names the folder: `my-agents 1.0.0, from ~/dev/my-agents/agents.toml`. The rest of this page works for a folder too, apart from [versions](#stay-on-one-version) and [logins](#private-repositories).

**On Windows, asink can't read links yet.** Clone the repository next to your project with git, then add its folder. To get changes, run `git pull` there first, then `asink update`.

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

In `config.toml`, write `version = "1.1.0"`. Commit and push, unless it's only a folder. Then run `asink update` in the project:

```console
$ asink update
Reading https://github.com/you/my-agents
my-agents 1.0.0 -> 1.1.0, from https://github.com/you/my-agents at 81d0e4c2b7f3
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

If there's nothing new, it says so: `my-agents 1.1.0: nothing new.`

If the summary has a row such as `OLDER        my-agents  1.1.0 -> 1.0.0`, the package is behind the project. Say no, unless you chose an older version yourself. If it's a folder, bring it up to date first.

**One person updates, and everyone gets it** with the project, once that's committed. `asink update` works only for someone who can read the repository, or has the folder. For anyone else, it says so and leaves the agents as they are.

`asink update my-agents` updates only that package. Both commands need you, in a terminal. If an AI tool runs them, they change nothing and visit no repository. For a folder, they show what they would do. If there's something to change, or a repository to visit, they then exit with 1.

## Stay on one version

`asink update` brings the newest from the repository. To stay on one version, put it after an `@`:

```sh
asink add https://github.com/you/my-agents@v1.0.0
```

| After the `@` | What `asink update` does |
|---|---|
| A tag, such as `v1.0.0` | Stays there |
| A full commit id, usually 40 characters | Stays there, and nobody can change what it means. Use one only if the package's author gave it to you: GitHub also shows commits from other people's copies under the same address. |
| A branch, such as `main` | Brings the newest from that branch |

**To go to another version,** change `rev` in the package's section in `.asink/agents.toml`. If there's no `rev` line yet, add one. Then run `asink update`:

```toml
[packages.my-agents]
rev = "v1.1.0"
git = "https://github.com/you/my-agents"
```

To get the newest again, take the `rev` line out, and run `asink update`.

**If it says `MOVED`,** the tag leads to another commit than when you copied the agents, or someone changed the commit in `.asink/agent-packages/lock.toml`:

```text
my-agents: v1.0.0 MOVED, or someone changed the lock here. A version isn't meant to change, so find out why before you say yes.
  It was at 3f9c2ab04d1c5b7e9a6f8d2b3c4e5f60718293a4
  Now it's at 81d0e4c2b7f3a9d6581e0c4f7b2a8d3e96f1c5b0
```

Say no for now. Look in your project's git history for a change to that file, and ask the package's author if they moved the tag. If there's a good reason, run `asink update` again and say yes.

## Private repositories

If git can already read the repository, so can asink. It uses the login you have, such as one from `gh`, your Mac's keychain or an `ssh` key. asink never sees it, asks for it or keeps it.

To find out, run this. It has to work without asking you anything:

```sh
git -C / ls-remote https://github.com/you/my-agents
```

If it asks, or says there's no login, sign in to git first, but only if you know whose server it is: a project you cloned can name any address. For GitHub, `gh auth login` does that. For `ssh`, use the address that starts with `git@`, such as `git@github.com:you/my-agents.git`. If your key has a passphrase, run `ssh-add` first. If you need another `ssh` command, set `core.sshCommand` in your git settings: asink doesn't use `GIT_SSH_COMMAND`.

If the command works and asink still can't read it, your login needs a variable that asink doesn't give git, such as `AWS_PROFILE` or `GNUPGHOME`. Put what it says in the settings of git, `ssh` or your login helper. Or clone the repository, and [add its folder](#from-a-folder).

**Agents from a private repository become public if your project is,** since you commit their text.

## Choose, change or remove its agents

`asink add` puts a section for the package at the end of `.asink/agents.toml`. It has an `agents` line only if you left some out:

```toml
[packages.my-agents]
agents = ["reviewer", "tester"]
git = "https://github.com/you/my-agents"
```

For a folder, the last line is its path: `path = "../my-agents"`.

For an agent that may have no limits in Grok Build or Goose, asink also adds a section with `from`. It keeps the agent out of the tools that can't hold it to its limits:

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

**If the package moves,** change `git` or `path` in `.asink/agents.toml`, then run `asink update`. To go from a folder to a link, put a `git` line in place of `path`. `asink sync` keeps working until you change the line, and then stops until you update.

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

Then run `asink sync`, which also puts right the tools' copies. You don't need the package itself for this.

## When a link doesn't work

The agents you copied before still work, whatever happens to the repository. `asink update` goes on with the other packages, unless this one's `git` or `rev` changed, it was never copied, or someone changed or deleted its files in `.asink/agent-packages/`. asink says what to do about each problem. A few need more than that:

| asink says | What to do |
|---|---|
| `can't read https://...` | Open the address in your browser. If it's there, run the command asink gives you, and see [Private repositories](#private-repositories). |
| `has no tag or branch v1.0.0`, or `isn't a tag there any more` | Look up the versions on the repository's page. Put one of them after the `@`, or in `rev`. |
| `new on this computer` | Say yes if you know whose servers they are. If not, say no, and ask whoever added the package. asink then leaves its agents as they are. To say yes to only one, run `asink update <name>`. |
| `It leads to another address` | The repository was renamed or moved. If your browser ends up at one that still belongs to the same owner, use that address. |
| `ssh doesn't know this server yet` | Use the `https` address. Or, if you know whose server it is, connect to it once with `ssh`, and say yes only if the key it shows is the one its owner gives. |
| `The server's key isn't the one that ssh has for it` | Don't connect. Ask whoever runs the server if its key changed. |
| `asink stopped it` | The repository is too big, or the server too slow. asink allows 60 seconds, 20 MB a file and 300 MB of memory, with no single piece over 20 MB. If you know whose it is, clone it with git, and [add its folder](#from-a-folder). If you don't, leave it: git has no such limits of its own. |

## Good to know

- **A name is used once.** If you have an agent with the same name, `asink add` leaves the package's out and says so.
- **Some tools can't hold an agent to its limits.** asink leaves a package's agent out of those, and says so. If that's all of your tools, `asink add` doesn't offer it.
- **Grok Build is different.** It also reads Claude Code's copies, and may ignore their limits. So asink tells you which agents that's true for, before you say yes and in `asink check`. The same goes for Goose, if you use it. If nobody on the project uses Grok Build, run `asink init` and uncheck it.
- **A copy says which package it's from.** If you own the package, change the agent there. If not, [make the agent your own](#make-an-agent-your-own).
- **A package brings only agents.** asink leaves out its skills, and agents it has from another package. If it has MCP servers, hooks or permissions, asink takes nothing from it.
- **A package can't have what looks like a key,** in an agent or in what it says of itself. asink takes nothing from it until it's out. A short example, such as `ghp_...`, is fine.
- **Your home folder, `~/.asink/` and the project itself** can't be packages. Nor can a network folder, unless on Windows it has a drive letter.
- **A project can have 100 packages,** 20 of them from links. In a package, an agent's name and an MCP server's have at most 64 characters.
- **asink visits only the address you see,** and only for `asink add` and `asink update`. The server learns what it does from any git command: your internet address, and which git and system you use. In a project you cloned, `asink update` visits the addresses that its `agents.toml` names. It asks you once before it visits a host that's new on this computer, unless it's GitHub, GitLab, Codeberg or Bitbucket.
- **Nothing in a package runs.** asink reads only its `agents.toml` and `config.toml`.
- **asink doesn't judge the text.** Add only packages from people you trust, and read what `asink add` and `asink update` show.
