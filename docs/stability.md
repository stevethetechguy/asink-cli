# What asink 1.0.0 promises

[README](../README.md) · [Install](install.md) · [Agents](agents.md) · [Import](import.md) · [Packages](packages.md) · [Open models](open-models.md) · [Every project](global.md) · [Skills](skills.md) · [MCP servers](mcp-servers.md) · [Hooks](hooks.md) · [Permissions](permissions.md) · [Files](files.md) · [Commands](commands.md) · **Stability**

## What won't break before 2.0.0

- **Your files.** An `agents.toml` or `config.toml` that works in any 1.x works in every later one, and means the same.
- **Commands.** Every command and option keeps its name and what it does.
- **Exit codes.** 0: all is well. 1: something needs you, and asink says what. 2: asink doesn't know the command or option, or you gave none. 70: a bug in asink. 130: Ctrl+C. Run by a tool, `asink sync --hook <event>` exits with 0 whatever is wrong in your files, and `asink hook` answers in the form that tool reads.
- **The JSON of `asink check --json`.** Each field and each code keeps its name and what it means. The words of a `message` can change.
- **Where copies go.** Each tool's copies stay in the folder they're in.

## What may change in any release

- What asink prints, but for `asink check --json`. In scripts, use that, or the exit code.
- The exact text of the copies. A sync may rewrite them after an upgrade.
- The files asink keeps for itself, and which Python versions it runs on.
- What follows from a change in a coding tool. If a tool moves its folder, the copies move too. If it stops enforcing a limit, asink gives an error there, and never drops the limit.
- What a security fix needs. The release notes will say so.

## What a later 1.x may add

- Commands, options, sections, fields, words for `can`, tools, and fields and codes in `asink check --json`. You get a new tool only if you choose it.
- An older asink doesn't skip what it doesn't know: it gives an error. In a project, it then changes nothing. In your home folder, it may still update the parts it does know. So upgrade everyone on a project before you use something new.
