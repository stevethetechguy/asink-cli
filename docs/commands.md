# Commands

[README](../README.md) · [Install](install.md) · [Agents](agents.md) · [Import](import.md) · [Packages](packages.md) · [Open models](open-models.md) · [Every project](global.md) · [Skills](skills.md) · [MCP servers](mcp-servers.md) · [Hooks](hooks.md) · [Permissions](permissions.md) · [Files](files.md) · **Commands** · [Stability](stability.md)

Start here:

```text
asink init      choose your tools, add sync hooks to their settings, then sync
asink import    choose agents from your tools' folders to put in .asink/agents.toml
asink sync      copy the agents in .asink/agents.toml into each tool's folder
```

Also:

```text
asink check     report on asink's files and the copies, and exit 1 if anything is wrong. With --json, as JSON for scripts
asink watch     sync on every change to .asink/agents.toml, or to a skill it copies, until Ctrl+C
asink add       choose agents from a git repository, such as https://github.com/you/my-agents, or a folder, and copy them into .asink/. It asks before it changes anything
asink update    show what changed in your packages, and copy it if you agree. Name one to update only that
asink approve   approve the hooks in ~/.asink/agents.toml, after showing what changed
asink upgrade   upgrade asink to the newest version, or to the one you name. On Windows, give the command that does
```

Add `--global` to `init`, `import`, `sync`, `check`, `watch`, `add` or `update` for the agents in your home folder. `asink approve` is for the hooks in your home folder, the only place they can go for now, with or without `--global`. `asink help`, `asink --help` or `-h` lists the commands, and `asink --version` or `-V` shows the version. Run the commands anywhere in the project. asink works from the nearest folder above with a `.git` or `.asink/` of yours, usually the root of the git repository. That's never your home folder, unless you're in it, so a `.git` there for your dotfiles doesn't turn a project's commands into `--global` ones. On macOS and Linux, a `.git` or `.asink/` another account owns doesn't count, as with git's `safe.directory`, so another user can't leave one in a shared folder such as `/tmp` for you to work under. `sync` says so when everything is already in sync. The hooks then print nothing.

`asink add` and `asink update` are for [packages](packages.md): sets of agents in a git repository or a folder. They use the network only for a repository, and no other command does but `asink upgrade`. `asink add <link or folder> --name <name>` gives the package another name here, for when you have one with its name. `asink update` updates your agents, and `asink upgrade` upgrades asink itself. Without a terminal, or where an AI tool runs them, both say what they would do and change nothing, and exit with 1 if there's something to change. They also visit no repository then: `asink add` only says to run it yourself, and `asink update` looks only at folders, and exits with 1 if it left a repository out. `asink update` also exits with 1 if it can't read a package. It still updates the others, unless that package was never copied, its source changed, or asink's copy of its text or its entry in `lock.toml` is missing or was edited.

## When something's wrong

If asink can't sync, for example after a typo in `.asink/agents.toml` or a hand edit to a copy, the hook doesn't fail. It replies with the problem, which goes to the AI, so it can fix it, and to you:

```text
asink: .asink/agents.toml: [agents.reviewer]: unknown field 'desciption'. Did you mean description?
```

In messages, a name from asink's files, the name of a file in a tool's folder, or where a symlink leads, is in quotes unless it's plain, and any character that isn't printable, such as a line break of any kind or a control character, is escaped. So a cloned repository's files can't add lines of their own to a message or send escape codes to your terminal, and their words read as a name, not as asink's. A path in your home folder is shown from `~/`, so a message doesn't give the AI your user name.

Nothing is blocked, and each tool keeps the last good copies until the problem is fixed. Who sees the problem depends on what each tool lets a hook do:

| Tool | When a session starts | After the AI edits a file |
|---|---|---|
| Claude Code | The AI and you | The AI and you |
| Codex | The AI and you | The AI and you |
| Gemini CLI | The AI and you | The AI and you |
| Grok Build, Terminal UI | You | The AI and you |
| Grok Build, Agents Window | The AI | The AI |
| Antigravity | The AI | The AI |
| Qwen Code | The AI | The AI |

OpenCode, Kilo Code, Pi, oh-my-pi, Goose and Hermes have no hook that runs asink, so they show nothing. There, run `asink sync` or `asink check` yourself.

After an edit, Antigravity's AI sees the problem after the tool's own output, which Antigravity passes to hooks from App 2.38 and CLI 1.5.22. Before those versions, the next session reports it.

`codex exec` runs no session-start hooks, and Codex runs a project's hooks only after you trust them in `/hooks`. Qwen Code runs them only after you approve them, or trust the folder. To stop a broken file before it reaches anyone else, run `asink check` in CI.

## CI and pre-commit

`asink check` changes nothing. It reports on each of asink's files, then on everything `asink sync` would change, such as the copies. It shows every broken file at once, with up to 20 problems in each agents file, and the first problem in each of up to 20 skills:

```console
$ asink check
error  .asink/agents.toml: [agents.reviewer]: unknown field 'desciption'. Did you mean description?
ok     .asink/agents.local.toml: 1 local agent
error  no .asink/config.toml in /path/to/project. Run asink init to choose your tools.
       The copies are checked once the errors above are fixed.
```

It exits with 1 when anything is wrong, so it can fail a CI job. Any command run by hand exits with 70 if asink itself fails, which is a bug to [report](https://github.com/stevethetechguy/asink-cli/issues), not a problem in your files.

A script that needs to know what's wrong can use [`asink check --json`](#json-for-scripts).

With [pre-commit](https://pre-commit.com), add this to `.pre-commit-config.yaml`:

```yaml
repos:
  - repo: https://github.com/stevethetechguy/asink-cli
    rev: v1.5.0
    hooks:
      - id: asink-check
```

## JSON for scripts

`asink check --json` makes the same checks and has the same exit codes, and prints one JSON object in place of the lines:

```console
$ asink check --json
{
  "ok": false,
  "root": "~/code/shop",
  "problems": [
    {
      "code": "name-invalid",
      "file": ".asink/agents.toml",
      "agent": "Reviewer",
      "field": null,
      "message": ".asink/agents.toml: [agents.Reviewer]: a name is lowercase letters, digits and hyphens"
    }
  ],
  "agents": [
    {
      "name": "notes",
      "description": "Takes notes.",
      "instructions": "You take notes.\n",
      "local": true,
      "package": null,
      "readonly": false,
      "can": ["edit"],
      "mcp": null,
      "model": {"claude-code": "haiku"},
      "tools": null
    }
  ]
}
```

- `ok` is whether the check passed, so whether the exit code is 0.
- `root` is the folder asink worked from: the project's, or with `--global`, `~`. It's `null` if asink couldn't tell.
- `problems` has one entry for each `error` line, or for each file, if the line names several. Use `code`, not `message`, whose words can change in any release. `file` is from `root`, or from `~/` or whole if it's outside it, and can be a folder. `file`, `agent` and `field` are `null` where the problem isn't about one. As in the lines, the copies are checked only once nothing is wrong in asink's own files, and there are at most 20 problems from each agents file, then `more-problems`.
- `agents` has every agent, as asink read it: your own, your local ones, and those from packages, with your changes. `can`, `mcp` and `tools` are `null` if the agent doesn't have them. Without `tools`, it goes to every tool in `config.toml`. `can` leaves out `read`, which every agent can do, so an agent that can only read has an empty list. If a file has a problem, its agents are left out, and if anything stops asink reading the packages, so are theirs.

The agents' instructions are in it too, so mind where a log of it goes. The `note` lines aren't in it. If asink itself fails, with exit code 70, it prints no JSON.

| Code | What's wrong |
|---|---|
| `not-set-up` | asink isn't set up in this folder |
| `file-missing` | A file asink needs isn't there |
| `file-unreadable` | The system wouldn't let asink read a file or a folder |
| `file-not-utf8` | A file isn't UTF-8 text |
| `file-too-large` | A file is larger than asink reads |
| `toml-invalid` | One of asink's files isn't valid TOML |
| `merge-conflict` | One of asink's files has merge conflict markers |
| `path-unsafe` | A link, or something else in the way, means asink won't touch a path |
| `too-many` | There's more of something than asink reads, such as packages or files |
| `more-problems` | There are more problems than asink shows at once |
| `section-unknown` | A section has a name asink doesn't know |
| `section-not-allowed` | A section can't be in this file, such as `[mcp.<name>]` in a project |
| `section-invalid` | Something that must be a section isn't one |
| `name-invalid` | An agent or a package has a name asink can't use |
| `field-unknown` | A field has a name asink doesn't know |
| `field-missing` | A field that's needed isn't there, or is empty |
| `field-invalid` | A field has a value it can't have |
| `field-not-allowed` | A field can't be set here, such as `description` for a package's agent |
| `fields-conflict` | Two fields can't go together, such as `readonly` and `can` |
| `mcp-without-can` | An agent has `mcp`, but no `can` |
| `word-unknown` | `can` has a word asink doesn't know |
| `tool-unknown` | `tools` or `model` names a tool asink doesn't write for |
| `hidden-character` | A text has a character you can't see but an AI reads |
| `secret-found` | Something looks like a key or a secret where none belongs |
| `agent-duplicate` | Two agents have the same name |
| `package-unknown` | `from` names a package that isn't there |
| `package-out-of-date` | A package's agents aren't copied yet, or its source changed. Run `asink update` |
| `package-agent-missing` | A section or an `agents` line names an agent you don't get from the package |
| `limit-loosened` | A change to a package's agent would let it do more |
| `lock-invalid` | `lock.toml` isn't as asink writes it |
| `limit-unenforced` | A tool can't enforce an agent's limits |
| `limit-may-be-ignored` | A tool would read another copy of an agent, and may ignore its limits |
| `agent-refused` | A tool can't have an agent, because of its name or its instructions |
| `out-of-date` | A copy or a setting isn't there, or isn't as your files have it. Run `asink sync`, or what the message says |
| `missing` | An MCP server, a hook or a permission rule isn't in a tool's settings |
| `should-be-removed` | A copy or a setting of asink's should go |
| `edited-by-hand` | Something asink wrote was changed since |
| `not-asinks` | Something of yours is where asink's would go |
| `file-shared` | Two files that must differ lead to one |
| `file-hides-copy` | A tool may read another file instead of asink's copy |
| `stand-in-program` | A program named asink is in the project, where Windows could run it |
| `skill-invalid` | asink can't copy a skill |
| `mcp-server-invalid` | Something's wrong with an MCP server in `~/.asink/agents.toml` |
| `hook-invalid` | Something's wrong with a hook there, or its scripts |
| `hooks-not-approved` | Your hooks aren't approved as they are. Run `asink approve` |
| `permission-invalid` | Something's wrong with a permission there |
| `settings-invalid` | asink can't read or change a tool's settings as they're written |
| `record-invalid` | asink's record of what it wrote in your tools' settings is damaged |
| `program-missing` | A program asink needs isn't on your PATH |
| `python-unsuitable` | asink runs on a Python it can't use, or can't use for your global hooks |
| `other` | Anything else |

A later 1.x may add codes and fields, so let a script pass over those it doesn't know.
