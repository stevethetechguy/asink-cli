# MCP servers

[README](../README.md) · [Install](install.md) · [Agents](agents.md) · [Import](import.md) · [Packages](packages.md) · [Open models](open-models.md) · [Every project](global.md) · [Skills](skills.md) · **MCP servers** · [Hooks](hooks.md) · [Permissions](permissions.md) · [Files](files.md) · [Commands](commands.md) · [Stability](stability.md)

Define an MCP server once, in `~/.asink/agents.toml`, and asink adds it to every tool:

```toml
[mcp.github]
url = "https://api.githubcopilot.com/mcp/"
bearer = "GITHUB_TOKEN"
tools = ["claude-code", "codex", "gemini-cli", "grok-build"]

[mcp.files]
command = "/usr/local/bin/mcp-server-filesystem"
args = ["/srv/docs"]
env = ["FILES_TOKEN"]
```

For `command`, install the program and give its full path. With `npx -y <package>`, a project's `node_modules` or `.npmrc` can decide what runs, if a tool starts the server in that project's folder.

Then run this in a terminal:

```sh
asink sync --global
```

It prints each server it adds, updates or removes, with what it runs. `asink init --global` does the same. `asink check --global` says what's out of date, and changes nothing.

| Field | | |
|---|---|---|
| `command` | this or `url` | A program on your machine. |
| `args` | optional, with `command` | The program's arguments, as a list. |
| `env` | optional, with `command` | The **names** of the variables the program needs. |
| `url` | this or `command` | A remote server's address, over Streamable HTTP. It starts with `https://`, or `http://` for your own machine. |
| `bearer` | optional, with `url` | The **name** of the variable that holds the token. It's sent as `Authorization: Bearer <value>`. |
| `headers` | optional, with `url` | Other headers, each with the **name** of the variable that holds its value, such as `{ X-Api-Key = "SEARCH_KEY" }`. |
| `tools` | optional | The tools that get the server. Without it, every tool in `~/.asink/config.toml`. |

A server's name is letters, digits, hyphens and single underscores between them, and starts with a letter. Gemini CLI misreads a name with `_`, so that's an error there. So are `servers` and `timeout` in OpenCode and Kilo Code, which keep both names for settings of their own, and two names that Pi or oh-my-pi would take for one, such as `my-files` and `my_files`, or in oh-my-pi also `My-files`. A server that signs you in with OAuth needs only `url`: sign in once in each tool.

## Where each server goes

| Tool | File | How asink changes it |
|---|---|---|
| Claude Code | `~/.claude.json` | With `claude mcp`, so `claude` must be on your PATH |
| Codex | `~/.codex/config.toml` | As text, so the rest stays as it is, your comments too. A comment on one of asink's own lines is lost when asink changes or removes that line. |
| Gemini CLI | `~/.gemini/settings.json` | As JSON |
| Grok Build | `~/.cursor/mcp.json` | As JSON |
| Antigravity | `~/.gemini/config/mcp_config.json` | As JSON |
| OpenCode | `~/.config/opencode/opencode.jsonc`, or `opencode.json` if that's the one you have | As text, so the rest stays as it is, your comments too |
| Qwen Code | `~/.qwen/settings.json` | The same |
| Kilo Code | `~/.config/kilo/kilo.jsonc`, or the one you have of `kilo.json`, `opencode.jsonc` and `opencode.json` there | The same |
| Pi | `~/.pi/agent/mcp.json` | As JSON |
| oh-my-pi | `~/.omp/agent/mcp.json` | As JSON |
| Goose | `~/.agents/plugins/asink/.mcp.json`, a plugin of asink's own | As JSON. asink never touches Goose's `config.yaml`, where Goose itself lists the plugin. |
| Hermes | None yet | It doesn't, and prints a note that says so. Add the server with `hermes mcp add`. |

These are always the files in your home folder. asink doesn't follow `CLAUDE_CONFIG_DIR`, `CODEX_HOME`, `QWEN_HOME`, `PI_CODING_AGENT_DIR` or `XDG_CONFIG_HOME`.

**If you already have `[mcp.<name>]` sections** and use OpenCode, Kilo Code, Pi, oh-my-pi or Goose, the next `asink sync --global` after you update asink adds the servers there too, and prints each one. To keep one out, list the tools that should get it in `tools`.

## Secrets

Write the name of a variable, never the secret itself. asink writes only that name into each tool's settings.

- **A pasted key is an error.** asink looks for known kinds of keys, for passwords in an address, for values given to names such as `token` or `--api-key`, and in a `url`, for long random-looking parts. The error doesn't repeat what you pasted.
- **It can't recognise every secret,** so check `url` and `args` yourself. It misses a UUID, a short key and one with no digits, unless something else gives them away, and now and then another random key. In `args`, it accepts what follows `--key` and `--auth`, which is often a plain word, and doesn't look for random-looking text, or inside JSON. It also misses a header such as `Api-Key:<value>`, with no space and no `--header` or `-H`, since ordinary arguments look the same. A secret it misses is written to every tool's settings, printed by `asink sync`, and given to `claude` on its command line.
- **`$` in `command`, `args` or `url` is an error,** since the tools read it differently. So are `{env:` and `{file:` for OpenCode and Kilo Code, which would put a variable's value or a file there, and a `~` at the start of `command` or an argument for Pi, which would put your home folder there. Write the whole path, or leave the tool out with `tools`.
- **List every variable a server needs in `env`.** Codex passes on no others. Nor does Grok Build, in a session run with `grok -p`. There, `grok mcp doctor` and `grok mcp list-tools` pass on all your variables, so they can work where a session fails. Grok Build's interactive screen wasn't tested.
- **Set the variable where you start the tool.** An app you open from the Dock may not have your shell's variables. A confusing 401 usually means the variable isn't set there. Claude Code, Grok Build, Qwen Code and oh-my-pi then send its name, as in `${GITHUB_TOKEN}`. OpenCode and Kilo Code send nothing in its place, and Pi doesn't start the server, and says why. Codex leaves out the variable or header, and doesn't start a server whose `bearer` variable isn't set.
- **Antigravity can't read variables from its settings.** `bearer` and `headers` are an error there, so leave Antigravity out with `tools`. `env` works only for variables that are set where you start Antigravity, and asink prints a note that says so.
- **Goose can't either,** so it's the same for `env` there. It gives every local server all the variables it was started with.
- **OpenCode, Kilo Code and oh-my-pi also give a local server all their variables,** so asink leaves `env` out there too, with the same note. In their settings, some values would go wrong, and oh-my-pi would run one that starts with `!` as a command. In a header for oh-my-pi, asink writes a space first, which stops that and isn't sent.
- **In OpenCode and Kilo Code, a value with `"` or `\` in it doesn't work in `bearer` or `headers`.** They put each value into the settings as it is, before they read them. With a `"`, OpenCode 1 and Kilo Code don't start, and **their error shows the whole file, with the values of all its variables.** A `\` arrives changed, in OpenCode 2 too. If you have such a value, leave them out with `tools`.
- **A new Kilo Code keeps asking before each command.** It stops asking if it finds anything in its settings at its first start, such as asink's server. So asink then also writes `"permission": {"bash": "ask"}` there, says so, and leaves it when the server goes.
- **Kilo Code keeps four variables for itself,** such as `KILO_SERVER_PASSWORD`. It gives them to no server, and doesn't start if its settings name one, so that's an error.
- **In Gemini CLI, a value with `$` and a name in it arrives changed,** such as `a$HOME`: it puts that variable's value there too. On Windows, `%HOME%` in a value does the same. asink can't stop it, or see it, since it never reads a value. If you have such a value, leave Gemini CLI out with `tools`.
- **Claude Code sends some variables as empty** to remote servers, such as `ANTHROPIC_API_KEY` and `NPM_TOKEN`. Use another name for those.

## Limits

- **Only in your home folder.** `[mcp.<name>]` in a project is an error, since a definition starts a program, and a cloned repository could bring one.
- **Only by hand.** A hook, or `asink watch`, never changes servers. If they're out of date as a session starts, a hook tells you, in the tools that can show you a line.
- **Your own servers stay yours.** If you already have a server with the same name, asink stops with an error. If it's identical, asink leaves it alone.
- **A server changed by hand is an error,** as for an agent's copy. Settings you or the tool add, such as `enabled` in Codex, stay.
- **In OpenCode's, Kilo Code's and Qwen Code's settings,** asink changes only its own entries, and your comments stay where they are. A comment you put inside one of asink's servers goes when that server does. One beside them stays, and so does the `mcp` or `mcpServers` it's in, even with no server left. Qwen Code doesn't start with a comma after the last setting, so for asink that's an error there too.
- **Changing a server from `command` to `url`, or back, takes out added settings that may not fit,** such as `env` in Codex, which wouldn't start with it. Codex's approvals go too, since it's really a new server. asink prints the names of what it takes out.
- **OpenCode and Kilo Code read several files,** and mix servers of the same name, or use only one of them. OpenCode 1 can send asink's token to the other one's address. So if yours is in another of their files in your home folder, or in the list `mcp.servers` of OpenCode 2, that's an error too. asink also looks in `config.json` beside the file above, in `~/.opencode/`, `~/.kilo/` and `~/.kilocode/`, and for `~/opencode.json` and the like, and changes none of those. It doesn't look in projects: one you open can do the same, and can run programs as you anyway.
- **A server of asink's that you moved to another of those files is an error,** once you take it out of `~/.asink/agents.toml`. The error names the file, so you can remove it there.
- **Goose takes only servers with `command` from a plugin.** One with `url` is a note: add it in Goose's own settings.
- **oh-my-pi leaves out servers that do what it does itself,** and doesn't tell you: while its own browser is on, as it is by default, those named `playwright`, `puppeteer` or `browser-use`, for example, or that run such a program, and while its Exa search is on, `exa`. That's its choice, and asink can't see it.
- **Codex merges its settings files.** If a project's `.codex/config.toml`, or a profile, has a server with the same name but of the other kind, `command` or `url`, Codex doesn't start there. asink doesn't look at those files, so rename one of the two.
- **Any of these problems stops the servers in every tool** before one is changed. Your agents are still synced. If something fails later, such as `claude`, the other tools are still updated. Run `asink sync --global` again to finish.
- **Updating a server in Claude Code removes it and adds it back.** You may have to sign in to it again, and restart open sessions. asink does this only when the server changed.
- **On Windows, asink needs `claude.exe`.** It can't use `claude.cmd`, since cmd.exe would misread what it's given.
- **Grok Build's Terminal UI also reads Claude Code's servers,** so one that goes only to Claude Code turns up there too.
- **No fixed `env` values, working folder, timeouts or OAuth settings yet,** and not the older SSE servers.

## Removing a server

Delete its section and run `asink sync --global`. asink removes it from every tool. Taking a tool out of the server's `tools`, or out of `~/.asink/config.toml`, removes it from that tool.

asink keeps a list of what it added in `~/.asink/mcp.json`. It names variables, never their values, but it holds each `url` and `args` as you wrote them, so only you can read the file. Don't delete it: without it, asink takes every server for yours, and never removes one.
