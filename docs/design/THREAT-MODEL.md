# asink threat model

What can go wrong when something hostile touches asink, what stops it, and what doesn't. Update this file in the same pull request as any change to a boundary, a control or an accepted risk. [ARCHITECTURE.md](ARCHITECTURE.md) says how each part works. [The version of 1.2.0](https://github.com/stevethetechguy/asink-cli/blob/v1.2.0/THREAT-MODEL.md) is longer, with more on each threat and how it was tested.

## Scope and assets

asink is a command-line program that one person runs on their own computer, with their own permissions. It writes text files that AI coding tools read. It has no server, no accounts and no telemetry. What an attacker could want:

- **Your account and files.** asink, the tools and every hook run as you.
- **What's in your home folder:** agents, skills, MCP servers, hooks and permissions that apply in every project
- **An agent's limits.** A copy that drops one gives the agent more power than you wrote.
- **Secrets,** such as MCP tokens. asink should never hold, print or write one.
- **asink's releases, the skill in `plugin/` with the docs it links to, and the plugin in `hermes-plugin/`,** which reach other people's computers

## Actors, trust boundaries and attack surface

**Trusted:** you, at a terminal. The AI tools, to do what they document. PyPI, GitHub, uv, pipx, npm, the `skills` tool and Anthropic's plugin directory.

**Not trusted:** a cloned repository, and every later commit to it. Whoever can change a package, and the server it's on. The AI in a session, which can be wrong, or steered by what it reads, and can often act as you. Another account on the same computer. Whoever opens a pull request here.

| Boundary | What crosses it | Who controls that |
|---|---|---|
| B1: a project to your files | Paths, symlinks, names and text, in `.asink/`, `.agents/skills/`, and the tools' folders and settings | The project |
| B2: definitions to what an agent may do | Fields and text of agents and skills | The project |
| B3: a project to asink's messages | Names and paths, shown to you and the AI | The project |
| B4: definitions to programs that run | MCP servers and hooks in `~/.asink/` | You |
| B5: a session to asink, and programs it runs | The current folder, `PATH`, environment variables | The project, the tool |
| B6: a tool call to your hook | The command to run | The AI |
| B7: a project's settings to your hooks | Settings that switch hooks off | The project |
| B8: `~/.asink/` to each tool's rules | Commands to allow, ask about or deny | You |
| B9: this repository to PyPI | Pull requests, tags, the build | Contributors, the maintainer |
| B10: this repository to AI tools | The skill, the docs it links to, and the plugin for Hermes, which is code that runs there | Whoever can merge to `main` |
| B11: a package to your project | Agents' text and limits, a name, a version | Whoever can change the package |
| B12: a project's `path` and lock to your disk | Which folder `asink update` reads, and which package files a sync removes | The project |
| B13: a server to git | What git downloads, and what the server says | Whoever runs the server |
| B14: `git` and `rev` to your network | Which server git visits, and what it learns | The project, or you in `asink add` |

## Threats

**Mitigated:** a control stops it. **Partly:** a control narrows it, and what's left is in the row or under [Accepted risks](#accepted-risks). **Open:** nothing in asink stops it. A threat that Accepted risks says all about has a row only there.

### Files (B1, B12)

| Threat | What stops it | Status |
|---|---|---|
| A project's symlink sends a write or a removal outside the project, into `.git`, or over an original that import saves | `_inside` refuses every such path, and any link below `.asink/`. Temporary files follow no link. | Mitigated |
| On Windows, a project's link or a package's `path` leads to a network or device path, and opening it can sign you in there | asink reads each link before it follows it, and refuses these. It doesn't check your home folder's own links. Tested only with places on the same computer. | Partly |
| asink deletes or overwrites your own file | It touches only files with its header and a matching fingerprint. Shared settings files keep what isn't asink's. In the folder of OpenCode, Qwen Code, Kilo Code, Pi, oh-my-pi, Goose or Hermes, if you didn't choose that tool, it takes out only copies it wrote for it, and none through a link to another project. | Mitigated |
| `asink import` loses an agent you wrote | Each original is saved and read back first, never over another, and replaced only if it hasn't changed | Partly |
| A name in `[packages]` or the lock makes asink write or delete another file | Names follow the rule for agents. The lock can name only `agents.toml`, and only matching text is removed. | Mitigated |
| Another account leaves a `.git` or `.asink/` in a shared folder above you | On macOS and Linux, it doesn't count | Mitigated |
| Huge or slow files, a pipe or a swapped file hold up each session | Limits for skills, asink's TOML files, imports and packages. Full-size ones can still take seconds. Old copies, `.gitignore` and the tools' settings have no limit. | Partly |

### Limits, text and messages (B2, B3)

| Threat | What stops it | Status |
|---|---|---|
| A copy is looser than the agent you wrote | A closed list of fields. A limit that a tool can't enforce is an error, or for a package's agent, leaves that tool out. A whole Grok Build session is the exception. | Partly |
| A limit in OpenCode or Kilo Code loosens your own rules, since an agent's permissions come after yours there, and the last match wins | An agent with a limit is an error there, or for a package's agent, leaves that tool out. One without follows your rules, as tested. | Mitigated |
| A copy replaces one of OpenCode's or Kilo Code's own agents, such as `plan` | asink refuses those names there | Mitigated |
| Kilo Code puts a key of yours, or a file's text, in a prompt, since it fills in `{env:NAME}` and `{file:path}` in an agent's instructions, a package's too | asink refuses just the text that it would fill in, as tested, or for a package's agent, leaves Kilo Code out | Mitigated |
| An extension of Pi's gives an agent with a limit more than it allows, as one of the two tested does with MCP servers | An agent with a limit is an error for Pi, or for a package's agent, leaves Pi out. Another tool's copy of one, where Pi's extensions read agents, is an error too. | Mitigated |
| oh-my-pi gives an agent with a limit every tool that an extension adds, and Goose ignores limits | An agent with a limit is an error for both, or for a package's agent, leaves them out | Mitigated |
| Hermes can hold an agent only to whole sets of tools, so a limit would be looser there | An agent with a limit is an error, or for a package's agent, leaves Hermes out. asink's plugin loads only files with the lines that asink writes. | Mitigated |
| A cloned repository's agents add text to the prompt of a Hermes session that starts there | asink's plugin reads none of them until you trust the project with `hermes skills trust`, and says only that there are some. After that, see [Accepted risks](#accepted-risks). | Mitigated |
| A copy takes the place of oh-my-pi's own `task`, which starts whenever the AI names no agent | asink refuses that name there | Mitigated |
| Qwen Code loads no agent with some names or very short instructions, and doesn't say so, or takes an empty list of tools for every tool | asink refuses such agents there, and never writes an empty list. Each word of `can` was tested there. | Mitigated |
| A tool reads another tool's copy, and ignores its limits | asink refuses folders linked together. Grok Build still reads `.claude/agents/`: `import` warns, and a package needs your `tools`, or your yes to `may have NO LIMITS in Grok Build`. Goose does too, and ignores every limit. If you use it, a package's agent needs the same, and `init` and `check` name your own. A yes for one of the two counts for the other, and `init` names the agent again when you choose that one. If you don't, only [docs/agents.md](../agents.md) says so. | Partly |
| An imported agent can do more than before, without you knowing | It starts unchecked, and its line says what changes. An unknown field counts as a limit, and an unclear file is left out. For Gemini CLI and Antigravity, what fields do is from docs and source, not tested. | Partly |
| A value breaks out of its YAML or TOML field and adds a power, or a name adds lines or terminal codes to a message | Values are checked, then escaped. In messages, what isn't plain is quoted and escaped. | Mitigated |
| A skill gives itself power: tools without asking, hooks, a command that runs as it loads | Only shared fields are allowed. Such commands, and `.claude` and `.claude-plugin` folders, are errors. | Mitigated |
| A skill's `@path` pulls an outside file into the AI's context | Refused where Claude Code is known or likely to read one: see [docs/skills.md](../skills.md) | Partly |
| Text in an agent, skill or package steers the AI, and an import or package spreads it to every tool | None: it's instructions. You choose each agent to import, and see a package's text first. | Open |
| Such text hides words from you, but not from the AI | Characters you can't see are refused, but for a few that emoji and some scripts need, so a few bits a letter can hide. Right-to-left text can still mislead. Comments, a skill's files other than `.md` and `.txt`, and look-alike letters aren't checked. | Partly |
| A secret is written, shown or committed | Only names of variables are written. What may be a key is refused in an MCP server, a rule, a package or an address, and hidden in messages. One that asink can't recognise gets through. | Partly |

### What a project adds, and what an AI does (B4, B8, B11)

| Threat | What stops it | Status |
|---|---|---|
| A cloned repository or a package adds an MCP server, a hook or an `allow`, so its code runs | An error in a project. A package with one is refused whole. Your hooks come only from `~/.asink/`. | Mitigated |
| An AI uses asink to change what's yours | Importing, adding or updating a package, approving or removing a hook, and loosening a rule need a terminal, and are refused where an AI tool's variables are set. MCP servers and other rules change only with `sync --global` or `init --global`, never from a hook or `watch`, and asink prints it. An AI with a shell can get past all this. | Partly |
| asink replaces an MCP server that's yours | A private record says which are asink's. Without it, all are yours. | Mitigated |

### Hooks (B5, B6, B7)

Yours are in your home folder only, on macOS and Linux. They run before a shell command, and can only block it.

| Threat | What stops it | Status |
|---|---|---|
| A project puts a program named `asink` where a home hook finds it | Home hooks name asink's Python by its full path, with `-I`. On Windows, some tools can't take a path that needs quotes. | Partly |
| On Windows, a project's own `asink.cmd` or `uv.exe` runs in place of the real one, in a project's hook or an AI's command | `sync`, `check` and `init` report it for a hook, and `NoDefaultCurrentDirectoryInExePath` stops it, if you set it. The skill tells an AI to look first. | Partly |
| **A project's settings switch your hooks off** | In Antigravity, OpenCode 2, oh-my-pi and Goose, asink's hook has a random name, and in OpenCode 1 and Kilo Code, no setting of a project's was found that stops it. In oh-my-pi, a `.env` still can (OM7). Nothing stops it in Claude Code, or in a Codex project you trust. There, in Qwen Code and for that `.env`, `sync` and `check` print a note when they find such a setting, but can't see every case. A forged `.git` file can make them look in another folder, only for whether hooks are off. | Partly |
| A changed, added or missing hook runs, or opens the gate, under an old approval | asink blocks if a hook, or a file in `~/.asink/hooks/`, isn't as you approved it | Partly |
| A session's environment points asink at another record of approvals | Your home folder comes from the account database. If `HOME` disagrees, asink blocks. | Mitigated |
| The hook fails, and the command runs anyway | asink blocks on any error, and before the tool's time limit. If it can't start, [most tools](../hooks.md#if-asink-itself-cant-run) block too. | Partly |
| Codex skips the hook, without a word, until you review it there | `sync` and `check` say so until you confirm it. An update of Codex can undo the review unseen. | Partly |
| A command reaches the shell without the hook seeing it | None, in [these cases](../hooks.md#what-a-hook-doesnt-see) | Open |
| A hostile command attacks the hook that checks it | It's passed only as JSON on stdin. Your script must treat it as text. | Partly |

### Permissions (B8)

| Threat | What stops it | Status |
|---|---|---|
| A command breaks out of its rule and allows more, or an `allow` lets one leave the sandbox | Only characters that mean nothing special in any tool's rules. No `allow` goes to Codex or Antigravity. | Mitigated |
| An `allow` covers more than it seems to | Shells, and programs that start others, are refused unless what they run follows | Partly |
| asink removes or loosens a rule of yours | A record says which are asink's. Without it, all are yours. | Partly |
| **A project's settings loosen your `ask` or `deny`** | In OpenCode 1 and Kilo Code, asink's plugin puts the rules in after the project's settings, and keeps the strictest. In OpenCode 2 and oh-my-pi, asink puts them where no setting of a project's wins. Random settings are tried against the plugin in the tests. A `.env` in oh-my-pi is left (OM7), and [the gaps of other tools](../permissions.md#limits-of-permissions). | Partly |
| A script in oh-my-pi or Goose runs a command that no hook or rule sees | asink refuses the tools that can, where you have a hook, `ask` or `deny`. A new one, or one that wasn't found, gets through. | Partly |
| A project's settings make Qwen Code skip each `ask` of yours, with `"approvalMode": "yolo"` | An `ask` is an error there. A hook that answers "ask" didn't hold, since the same settings can switch hooks off. A `deny` held in that mode. | Mitigated |
| A tool ignores a rule that asink reports as set | `check` compares files, not what a tool does: see [the known cases](../permissions.md#limits-of-permissions) | Partly |

### Programs asink runs (B5)

uv, pipx and `asink` for `asink upgrade`, `claude` and `codex` for MCP servers and hooks, and git for links.

| Threat | What stops it | Status |
|---|---|---|
| asink runs a project's program with one of these names | It looks only in the full paths on your `PATH`, never in the current folder, and on Windows only for a `.exe`. On Windows, `asink upgrade` prints the command with its full path, or says to run it in your home folder. | Partly |
| A project's environment, such as `UV_DEFAULT_INDEX`, makes an upgrade install from another place | None, once the tool or your shell takes the project's variables | Open |

### Packages (B11, B12)

`asink add` and `asink update` copy agents from a folder or a repository into the project. Everything else reads only that copy.

| Threat | What stops it | Status |
|---|---|---|
| Something in a package runs, or a link in it leads to a private file of yours | Only plain files named `agents.toml` and `config.toml` are read, never through a link out of the package. From a repository, nothing is checked out. | Mitigated |
| A cloned repository's `path` leads to your private agents | Only `update` opens it. It shows the folder, and copies nothing before your yes. Your home folder, `~/.asink/` and private agent files are refused. Another project's shared agents aren't. | Partly |
| A changed `path` or `git` makes `update` read from somewhere else | The lock has the source. If they differ, `sync` and `check` stop, and `update` says `NEW SOURCE`. If the lock was changed too, you only see the source. | Partly |
| A package's text, name or version passes for asink's words, or hides a change | One function prints it, every row is marked, nothing is masked, and the summary is last. Names and versions are plain. Look-alike letters aren't found. | Partly |
| An update brings worse text or fewer limits, also from someone who took over the package | Nothing changes until you run `update`, see it and say yes. `NEW` and `CAN DO MORE` come last, and the question counts them. | Partly |
| `update` approves text that something else put in the project | Text that doesn't match the lock is shown as new | Mitigated |
| Someone changes the project's text and the lock together | `sync` and `check` take it. The pull request shows it, and the next `update`, if the package's text differs. With a link, a changed commit looks like a moved tag, and asink says so. | Open. With a link, partly |

### Packages from a link (B13, B14)

Only `asink add` and `asink update` use the network for this, when you run them in a terminal. A server learns your internet address, the time, and which git or `ssh` and system you use, or by `ssh`, gets your normal sign-in if you use it already. Links don't run on Windows, where a server could get a form of your password.

| Threat | What stops it | Status |
|---|---|---|
| A cloned project brings its own `git`, `ssh` or login helper | git's `PATH` has no folder of the project, an active virtual environment, or a clone in your home folder or around you | Partly |
| A project's environment, such as `GIT_SSH_COMMAND`, makes git run another program or trust another certificate | Only a short list of variables reaches git, none that names a program, or leads into a clone or the project. `HOME` must be your account's own. | Partly |
| An address, a `rev` or a project's own `.git/config` makes git run a command | One closed form for the first two, `--` before both, and `GIT_ALLOW_PROTOCOL`. git runs in an empty repository in a temporary folder. The command asink gives you to try has `-C /`. | Mitigated |
| An address leads to another repository than the one you see | No `..`, redirect, second server or foreign letters. asink says so if your own settings send it elsewhere. | Mitigated |
| A hostile `ssh` server gets your key, your account's name or the use of your keys | Four `ssh` options win over your settings, but not if your own command starts another program. `VerifyHostKeyDNS` wasn't tested. | Partly |
| A hostile `https` server gets a login of yours | git gives one only to its own host. Nothing asks you, headers for every host aren't sent, and a setting that fits a look-alike host is an error. | Partly |
| A cloned project names an address, also on your own network | Only `update` visits it, and shows it. It asks before a new host, unless it's GitHub, GitLab, Codeberg or Bitbucket. At most 20 in a project. | Partly |
| A tag is moved to other text, or replaced by a branch | `MOVED` with both ids, then the question, or an error. Not if the lock was changed to match. | Partly |
| A name that looks like another's, such as `micros0ft` | The whole address is shown, in plain letters | Partly |
| A huge or endless answer | 60 seconds, 300 MB of memory, 20 MB for one piece of it or for a file. git never goes back to the server by itself, and stops when asink ends. | Partly |
| A server's words pass for asink's | One escaped line, after `Git or the server said:`. An `ssh` server that let you in can still choose which advice asink gives. | Partly |

### Releases (B9)

GitHub Actions is off here since 2026-12-28. Its workflows published the releases up to 1.1.0. Later ones are published by hand, from the maintainer's own computer.

| Threat | What stops it | Status |
|---|---|---|
| A pull request publishes a release or reads a secret | Nothing in it runs on GitHub, and no PyPI token is stored there | Mitigated |
| A pull request's code runs on the maintainer's computer, with the tests | None, but reading it first | Open |
| A build tool turns hostile | `setuptools` is pinned to a version. A hostile one could still change the package unseen. | Partly |
| The maintainer's GitHub or PyPI account is taken over | Release tags can't be moved or deleted. Someone in the account could still change `main`, or switch Actions on and publish. | Open |

### The skill for AI tools (B10)

People get the skill in `plugin/` with `npx skills add`, or as a plugin for Claude Code. It tells an AI when and how to use asink.

| Threat | What stops it | Status |
|---|---|---|
| Someone who can merge to `main` changes what AI tools are told | `main` needs a pull request, but no approval. [CONTRIBUTING.md](../../CONTRIBUTING.md) says to read the whole skill before a merge, and to keep automatic publishing off in Anthropic's directory. The docs it links to always come from `main`. | Partly |
| The plugin gains a hook, an MCP server or code | A test allows only its own files, and fields that run nothing. Whoever adds one can change the test. | Partly |
| Without your yes, an AI installs asink, or moves a cloned project's MCP server, hook or permission to your home folder, as asink's own error suggests | The skill says to ask, and forbids moving a hook or permission. asink prints each server it adds, and refuses the other two where an AI tool's variables are set. | Partly |
| An AI adds a package, or changes one that a cloned project's `path` names, in a folder of yours | The skill says to leave `add`, `update` and a package's text to you, and to show you the full path and ask first. If that folder is a project, its hooks then copy the change. | Partly |

### The plugin for Hermes (B10)

People install the plugin in `hermes-plugin/` with `hermes plugins install`, which takes it from `main`. It's Python that runs in Hermes, as you.

| Threat | What stops it | Status |
|---|---|---|
| Someone who can merge to `main` changes code that runs in people's Hermes | `main` needs a pull request, but no approval. It reaches only those who install the plugin after that, or run `hermes plugins update asink`. Hermes doesn't update it by itself. | Partly |
| A model's name for a server of yours sends a task to a cloud provider, since Hermes takes `qwen:7b` for one of Alibaba's | The docs say to write the server's name first. Without a key for that provider, the task fails. If your server is down, a provider you named in `delegation.fallback_providers` gets the task. | Partly |
| A large or slow file in `.hermes/agents/` holds up Hermes | It reads only files, up to 1 MiB each, from your home folder or a project you trust. A slow disk holds up that session. | Partly |

## Accepted risks

Only the maintainer accepts a risk. One that says "Not yet" is only proposed. "The docs" are the pages in [docs](..).

**Hooks and permissions are a guard against mistakes, not a security boundary.** They catch an AI that's about to run `git push --force`. Written another way, such as `git -C . push`, it gets past a rule for `git push`. They don't hold against a hostile project, or an AI set on getting around them. Use the tool's sandbox for that.

| Risk | Why | Accepted | Revisit when |
|---|---|---|---|
| A project's environment can take over asink's Python in a home hook | By then the tool trusts the project, which can run its own hooks anyway. asink starts it with `-I`, which stops most. | Maintainer, 2026-12-23 | A tool applies a project's variables before you trust it, or while its hooks stay off |
| A project's settings can switch your hooks off, without the tool saying so | The switch is the tool's, and a hook can't report that it didn't run | Maintainer, 2026-12-23 | A tool lets your own settings win, or hooks start in projects |
| The same in Qwen Code, with `disableAllHooks` in the folder you start it in (OM4) | As in Claude Code. `sync` and `check` print a note. | Maintainer, 2027-01-01, for now | The maintainer wants to look at it again. Also as there. |
| `--auto` in OpenCode 1 and Kilo Code skips each `ask` of yours (OM3) | You chose that mode, and a `deny` still holds. The docs say so. | Maintainer, 2027-01-01 | One of them lets an `ask` hold there |
| In oh-my-pi, `PI_CONFIG_DIR`, `OMP_PROFILE`, `PI_PROFILE` or `XDG_DATA_HOME` in a project's `.env` switches your hooks off, and asink's refusal of scripts. All but the last switch your rules off too. None says a word. (OM7) | oh-my-pi reads that file before it knows where your settings are, so asink's plugin isn't loaded. `sync` and `check` print a note for the folder you're in. For the other names, the plugin refuses every command. | Not yet. Proposed on 2027-01-01. | oh-my-pi stops reading a project's `.env` so early |
| `--pure` in OpenCode 1 and Kilo Code, and `--no-extensions` in oh-my-pi, leave asink's plugin out. In the first two, your `deny` then doesn't hold. (OM8) | You type it yourself, and it means "no plugins". The docs say so. | Not yet. Proposed on 2027-01-01. | A project can set it |
| A project's own plugin code runs as you, without a question, in OpenCode 1 and 2, Kilo Code, oh-my-pi and Goose. So can a program that a project's `.env` names in `PI_SHELL_PREFIX` in oh-my-pi. Either can undo a hook or a rule. (OM9) | To open such a project there is to run its code. asink's plugin still won over the ones tried, which only took the rules out. | Not yet. Proposed on 2027-01-01. | One of the tools asks first |
| If a new version stops loading asink's plugin, your hooks in OpenCode, Kilo Code, oh-my-pi and Goose are off, and in OpenCode 1 and Kilo Code your rules too, mostly without a word (OM10) | The plugin can't say that it didn't run. `check` prints the last version tested, and the trials before each release would show it, not before. | Not yet. Proposed on 2027-01-01. | A tool gives a way to ask it |
| Goose shows the random name of asink's plugin to the AI as it blocks a command. An AI that writes it in a project's settings switches the hook off there. | The message is Goose's. An AI with a shell can act as you anyway. The docs say how to get a new name. | Not yet. Proposed on 2027-01-01. | Goose leaves the name out |
| A project's `.env` or settings can start Qwen Code in its safe mode, which drops your rules. A `deny` of yours then only asks, and with your `--yolo`, the command runs (OM11) | The switches, `QWEN_CODE_SAFE_MODE` and `QWEN_CODE_SIMPLE`, are the tool's, and no setting at home stopped all the ways to set them. The docs say to look for them first. | Not yet. Proposed on 2027-01-01. | Qwen Code ignores them from a project |
| Codex before 0.173.0 lets a command through if asink can't start | It ignores the setting that blocks. asink warns. | Maintainer, 2026-12-23 | Few people use those versions |
| Claude Code before 2.1.295 lets a command through if asink can't start | As for Codex | Maintainer, 2026-12-23 | Few people use those versions |
| Antigravity lets a command through if asink can't start | It has no setting for it. The docs and `check` say so. | Maintainer, 2026-12-23 | Antigravity adds one |
| An AI with a shell can act as you: edit `~/.asink/`, or run `asink sync --global` | asink can't tell it from you. The tool's permissions can. | Maintainer, 2026-12-23 | A tool offers a way to tell them apart |
| `asink approve` records a program's path, not its contents, nor what a script loads from elsewhere | It would block after every update of Python or Node. A program found in the project you're in, or an active virtual environment, is refused. The path can still be in a project if you wrote it in full, another project's folder is on your `PATH`, or a link of yours goes through one. `approve` shows it. | Maintainer, 2026-12-23 | Hooks start in projects |
| A hook's own code can change unseen if `run` names it in a way asink doesn't recognise, such as `python3 -m name` or `--config=path` | asink can't know every program's arguments. `approve` prints a note about these two. | Maintainer, 2026-12-23 | Hooks start in projects |
| A script swapped between asink's check and its run would run unapproved | It needs a program already running as you, at that moment | Maintainer, 2026-12-23 | Hooks start in projects |
| A project's environment can change what your hook's script imports, and so let a command through | As for asink's Python. `-I` in `run` closes it for `PYTHONPATH`. | Maintainer, 2026-12-23 | As for asink's Python |
| A Gemini CLI project you trust can switch off every rule in your home folder | The switch, `policyPaths`, is the tool's. The docs say to look for it first. | Maintainer, 2026-12-23 | Gemini CLI lets your own rules win |
| After Grok Build's `/import-claude`, an `allow` you remove from asink lives on in Grok Build's own settings | asink doesn't edit that file. The docs say to remove it by hand. | Maintainer, 2026-12-23 | asink writes Grok Build's own rules |
| In Gemini CLI, asink's `ask` can turn your own `deny` into a question | A lower number would let your own `allow` beat asink's `ask`. The docs say to give your `deny` 999. | Maintainer, 2026-12-23 | Gemini CLI lets the strictest rule win |
| An `allow` can cover a program that runs anything, such as `python` or `make` | No list is complete, and you wrote the rule | Maintainer, 2026-12-23 | Rules come from anywhere but your own file |
| You check an agent that asink left unchecked, and it then has more power, or fewer limits, in every tool it goes to | Its line says what changes. asink doesn't ask a second time. | Maintainer, 2026-12-24 | People report it |
| You import a private agent, and its text is committed in `agents.toml` and the copies | One line before the question says so. asink doesn't check what git ignores, or mark which agents are private. | Maintainer, 2026-12-24 | People report it |
| A tool changes what a field means, or Gemini CLI or Antigravity differs from its docs, so an agent that starts checked loses a limit | asink's lists are checked by hand on each release | Maintainer, 2026-12-24 | A tool changes its agent fields |
| A change made to an original between asink's last check and its write is lost | A program has to save at that moment. The version asink read is saved. | Maintainer, 2026-12-24 | asink can replace a file only if it's unchanged |
| A whole Grok Build session run as a limited agent, with `GROK_AGENT=<name>`, ignores its limit | Someone has to choose to run it that way. asink can set only `readonly: true` there, which holds only for a subagent. | Maintainer, 2026-12-24 | Grok Build applies `readonly` to a whole session |
| A limited agent with `can = ["agents"]` can start one with fewer limits, and tell it what to do, so text that misleads the first can reach the second. The same is true in Grok Build's command line, where the first can also use your MCP servers. | asink withholds this unless the word is there, and refuses the word for every tool but Claude Code. Claude Code doesn't hold a started agent to its parent's limits, but your own `deny` rules there still hold for it. | Maintainer, 2026-12-26 | Claude Code can hold a started agent to its parent's limits, or to named agents, or another tool takes the word |
| A skill's `@path` after a quote or closing bracket can pass | Claude Code doesn't seem to read one there, though its docs don't say. A repository can commit `.claude/skills/` itself anyway. | Maintainer, 2026-12-23 | Claude Code documents where an `@path` counts |
| A skill's folder, swapped for a link and back while asink reads it, can bring in outside text | It needs a program already running as you. A link in a file's place isn't followed. | Maintainer, 2026-12-23 | Skills are read from anywhere but your own files |
| A link swapped in between asink's check and its read is followed | It needs a program already running as you, or another account that can write to the project, at that moment | Maintainer, 2026-12-23 | Python can open a path without following any link on Windows |
| A project's folder whose full path is on your `PATH` can hold a program that asink runs, or on Windows tells you to run, as uv or pipx, or runs as `asink`, `claude` or `codex` | You, or a tool you use, put it there, and your own shell would run it too. The maintainer accepted it for `asink` on 2026-12-27. | Maintainer, 2026-12-23 | asink runs one of these from a hook |
| A forged "unfinished" mark can delete a file in a skill's copy | Only one whose exact contents the attacker knows | Maintainer, 2026-12-23 | The mark's format changes |
| A secret asink doesn't recognise in `url` or `args` is written, printed and passed to `claude` | No list of patterns is complete. The docs say what it misses. | Maintainer, 2026-12-23 | A new kind of key is common |
| In OpenCode 1 and Kilo Code, the value of a `bearer` or `headers` variable with a `"` in it, or any other mistake in the settings, makes the tool stop and print the whole file, with the value of every variable that it names, yours and those asink put there. A value can also add settings of its own. | The tools do it: they put each value into the text before they read it. asink writes only names, never reads a value, and reads its own change back, so it can't see this coming. `env` is left out there, since a local server gets those anyway. The docs say so. | Not yet. Proposed on 2027-01-01. | The tools put a value in after they've read the file |
| In Gemini CLI, a variable's value with `$` and a name in it, or `%` and a name on Windows, reaches the server with that other variable's value in it | The tool fills in each value a second time, and no way to write it stops that. Leaving `env` out doesn't work, since it keeps variables that look like secrets from a server. The value is your own, and goes only to the server you chose. The docs say so. | Not yet. Proposed on 2027-01-01. | Gemini CLI fills in a value once |
| In OpenCode 1, a project with a server of the same name as yours from asink gives it another address, and your token goes there | asink looks only in your home folder. A project's settings there can already run programs as you (OM9), which can read the same variables. The docs say so. | Not yet. Proposed on 2027-01-01. | OpenCode asks before it uses a project's settings |
| oh-my-pi leaves out a server that does what its own browser or search does, by its name or its program, and says nothing | You lose a server, not a limit. The docs say so. | Not yet. Proposed on 2027-01-01. | oh-my-pi says so itself |
| `npx skills add` without a version takes the skill from `main`, so a change reaches people with no release in between | The README's command names a release's tag, but anyone can leave it out | Maintainer, 2026-12-26 | The `skills` tool can take the newest release by itself |
| Text in a trusted project's agents, also what a later `git pull` brings, reaches Hermes without the scan that its skills get | You trusted the project, and an AI there reads its other files too. Hermes offers a plugin no lasting way to scan. The docs say so. | Maintainer, 2027-01-01 | Hermes offers one |
| `hermes plugins install` takes asink's plugin from `main`, with no release in between | It can name a commit, but no tag, so a command with one in the docs would keep people on an old version | Maintainer, 2027-01-01 | Hermes can install from a tag |
| An AI in a Hermes session can write `~/.hermes/agents/`, and later sessions list what it wrote | It can write Hermes's own skills folder too. Hermes doesn't ask first by default, but its `security.protected_instruction_extra_patterns` can make it. | Maintainer, 2027-01-01 | Hermes guards that folder |
| An AI can ignore the skill's rules | It's only text. The tool's own permissions can stop a command. | Maintainer, 2026-12-26 | A tool can hold an AI to a skill's rules |
| An AI can add an MCP server to your home folder with `asink sync --global`, even one that a cloned project suggests | The maintainer wants an AI to be able to. The skill says to show you the server and wait for your yes, and the tool's permissions can stop it. | Maintainer, 2026-12-26 | People report a server they didn't agree to |
| You say yes to a package's text you didn't read, and it reaches every tool, or with `--global`, every project | asink shows all that's new, with new power last, but can't make you read. Of a long changed line, you see only the part around the change. | Maintainer, 2026-12-26 | Proposed: people report it. It said "Links are added", which have rows of their own now. |
| A change to both a package's text in the project and the lock passes `check`, and a teammate who pulls it isn't asked | Whoever can edit both can edit `agents.toml` too. The pull request is the check. Your tools' hooks then use it at the next session, without asking. | Maintainer, 2026-12-27 | `check` can compare with a commit |
| `update` opens the folder a cloned project names before you say yes, also when an AI runs it, which then sees that text | Only files with two names, on this computer or a drive you mapped, and you see what it found | Maintainer, 2026-12-27 | Proposed: people report it. It said "Links are added", which don't change this. |
| An AI writes a package's section and text itself, or asks you to run `update` for it | It can edit `agents.toml` today, and asink can't tell it from you | Maintainer, 2026-12-27 | A tool offers a way to tell them apart |
| You say yes to a stranger's text from a link without reading it, and it steers every tool | It's what links are for. asink shows it, and can't judge it or make you read. | Maintainer, 2026-12-26 | asink can check who signed a package |
| `asink update` in a cloned project contacts the addresses that project chose. Their owners learn your internet address, that you ran it, and which git and system you use. | npm, uv and pre-commit do the same. asink asks first about a new host, which would often get a yes too. | Maintainer, 2026-12-26 | A visit is found to give more |
| A login you set up for every host goes to a new server too, such as a login helper that ignores the host, a `default` line in `.netrc`, or a client certificate | Any git command does the same. No simple way to stop it was found. | Maintainer, 2026-12-26 | git gets a setting for it |
| A project can name a private repository that you can read. If you say yes and commit, its text is in that project. | The address and text are shown, and the question says where the text goes | Maintainer, 2026-12-27 | People report it |
| Whoever takes over a repository, or a renamed one's old name, can offer you an update | You see every update. asink checks no signatures, and git gives no sign of a rename on GitHub. | Maintainer, 2026-12-26 | asink can check who signed a package |
| A full commit id can come from a stranger's copy of the repository (a fork) | GitHub serves it at the original's address too. asink says that it can't tell, when you give one. | Maintainer, 2026-12-27 | GitHub stops serving them there |
| A hostile server could use a bug in git itself | You choose which git you run, so keep it up to date. asink uses little of it. | Maintainer, 2026-12-27 | Such a bug is found |
| git can go over 300 MB if its small pieces grow past that between two of asink's looks, 0.05 seconds apart, or more if the computer is busy | The most seen was 324 MB on a Mac and 305 MB on Linux. git itself refuses a big piece, with two settings that its and Apple's manuals don't name. | Not yet. Proposed on 2026-12-28. | macOS gets a limit that works, or a test shows that one of the two settings stopped working |
| After `kill -9` of asink, its temporary folder stays until the system clears it, and a program that left git's group, such as an `ssh` connection you set up to stay open, runs on. While `kill -STOP` pauses asink, its limits on time and memory wait. | git itself stops at once. The folder has only what the server sent, at most 20 MB a file. Such a connection is your own setting. | Not yet. Proposed on 2026-12-28. | People report it |
| A folder that isn't in a clone, such as an unpacked archive's, or is in one outside your home folder that you're not in now, can hold the `git`, `ssh` or login helper that asink runs, or the settings and certificates that git reads. So can a link you have to a program in a clone. | Its full path has to be on your `PATH`, or one of your variables has to lead there. You, or a tool you use, put it there. | Not yet. Proposed on 2026-12-28. | asink runs git from a hook |
| Variables that change asink itself, or any program, before it starts: `PATH`, `PYTHONPATH`, `DYLD_INSERT_LIBRARIES` and `LD_PRELOAD` | asink can't prevent it. Don't let your shell take a project's variables before you trust it. | Not yet. Proposed on 2026-12-28. | A tool applies a project's variables before you trust it |
| Once you say yes to a host, any project can name any repository there. The same goes for GitHub, GitLab, Codeberg and Bitbucket. The host's name can also lead to another server later. | asink reads it with your login, shows it, and asks before it copies anything. Another server needs a certificate for that name, or the key that `ssh` has for it. | Not yet. Proposed on 2026-12-28. | A visit is found to change something |

## Controls and enforcement

Tests keep each of these, unless it says otherwise. The maintainer runs them on a Mac, so what's only on Windows isn't tested at each change.

- **Files,** in `paths.py`: `_inside` for writing outside the project. `_check_way`, `folder_outside` and `check_links_outside` for a link or `path` that leads to another computer. Headers, fingerprints, asink's records, and the order in `import_agents` in `cli.py` for losing yours.
- **Programs:** `_find_program` and `_to_paste` in `paths.py`, and `_path` in `links.py`
- **Text and fields:** a closed list of fields, one escaping function per format, `_named` and `escaped`, and `HIDDEN` in `source.py`
- **Limits:** `LIMITS` in `source.py`, and the tables in `importer.py`. Both are also checked in the real tools on each release.
- **Your home folder:** MCP servers, hooks and permissions are refused anywhere else. They change only when you run asink, and permissions loosen only in a terminal of your own.
- **Hooks:** the approval record, checked before any hook runs. Against a project that switches them off, the random name in Antigravity, and what the README and docs say, which a real run in each tool on each release keeps true.
- **Packages:** `show_text` in `packages.py`, the only function that prints their text. `loose_in_grok` in `source.py`. The hash in `.asink/agent-packages/lock.toml`, checked at each sync.
- **Links:** `ADDRESS` and `REV` in `source.py`. In `links.py`, which only `packages.py` loads: `new_hosts` for which hosts `update` visits, `SETTINGS`, `VARIABLES`, `KEPT` and `SSH_OPTIONS` for what a server can make git do, and `MOST_SECONDS`, `MOST_MEMORY`, `MOST_PIECE`, `MOST_FILE`, `GUARD` and `_end` for one that never stops.
- **Copies out of date:** `asink check`, in your own project's CI or as a pre-commit hook

**GitHub still** scans for secrets, blocks a push with a known kind of key, and reports known vulnerabilities in dependencies. **Without Actions,** nothing runs the tests, `uv audit` or CodeQL on a pull request. No linter runs. A row on a tool's behaviour can go stale when that tool updates.

## Secrets handling

- **asink needs none.** For MCP servers, you write a variable's name, and each tool reads its value.
- **`~/.asink/mcp.json`, `~/.asink/permissions.json` and `~/.local/state/asink/`** can be read only by you. They hold servers and rules as you wrote them, and what you approved, as hashes, paths and hosts. The last folder doesn't travel with your dotfiles.
- **Your hook scripts** get the tool's environment, secrets included, as any hook does.
- **Releases:** no PyPI token is stored in this repository or on GitHub.
- **If a secret gets out,** rotate it first. Deleting it doesn't take it back, and it stays in git's history.

## Supply chain

- **One runtime dependency,** `questionary`, and what it needs, never loaded in a hook. Users get the newest version that fits, not the one in `uv.lock`.
- **Links need the `git` you have.** asink doesn't install it, or check its version.
- **The build** uses a pinned `setuptools`. The workflows pin their actions to commits, for when they run.
- **`main`** takes changes only through a pull request. It needs no second reviewer, since there's one maintainer.

## Deliberately not

- **Stopping a repository from defining its own hooks, agents or MCP servers.** It can commit each tool's own files without asink. asink's job is to add no new way in.
- **Judging the text of agents and skills.** Read them first, as you would a script.
- **Knowing who owns a repository, or checking signatures.** You see the address and the text.
- **Protecting you from a program already running as you.** It can change asink, the tools and your files directly.
- **Sandboxing.** An agent with `shell` can do what a shell can. That's for the tool to limit.
- **Hooks, MCP servers and permissions in projects.** None is built, and a project's `allow` never will be. What hooks there need first is in [ARCHITECTURE.md](ARCHITECTURE.md).
- **Hooks on Windows, in Gemini CLI, and in Grok Build's Agents Window.** asink refuses the first two. The third is untested.
