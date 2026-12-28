# asink threat model

What can go wrong when something hostile touches asink, what stops it, and what doesn't. [ARCHITECTURE.md](ARCHITECTURE.md) says how each part works.

It covers agents, importing them, packages from a folder or a link, MCP servers, skills, hooks and permissions, and the skill for AI tools in `plugin/`, as they are on `main`. Update this file in the same pull request as any change to a boundary, a control or an accepted risk.

## Scope and assets

asink is a command-line program that one person runs on their own computer, with their own permissions. It has no server, no accounts and no telemetry. It writes text files that AI coding tools read.

| Asset | Why an attacker wants it |
|---|---|
| Your account on this computer | asink, the tools and every hook run with your permissions |
| Your files outside the project | asink writes files, so it could be steered into writing or deleting the wrong ones |
| Your home folder's agents, skills, MCP servers, hooks and permissions | They apply in every project you open |
| An agent's limits (`readonly`, `can`, `mcp`) | A copy that drops one gives the agent more power than you wrote |
| Secrets, such as MCP tokens | asink should never hold, print or write one |
| asink's releases on PyPI | A bad one runs on every user's computer |
| The skill in `plugin/`, and the docs it links to | AI tools load it by themselves and do what it says, on other people's computers |

## Actors and trust boundaries

| Actor | Trusted? |
|---|---|
| You, at a terminal | Yes |
| A cloned repository, or a later commit to one you already use | **No.** It controls every file in the project, symlinks included. |
| Whoever can change a package's folder | **No.** You read what they wrote before asink copies it. |
| A git server that a package comes from, and whoever can change that repository | **No.** asink shows you the address, then the text. |
| The AI in a session | **No.** It can be wrong, or steered by text it reads. It often can edit files and run commands as you. |
| The AI tools | Yes, to do what they document. Their own trust step decides when a project's hooks run. |
| Another account on the same computer | **No** |
| PyPI, GitHub, uv, pipx, npm, the `skills` tool that `npx` runs, and Anthropic's plugin directory | Yes |
| Someone who opens a pull request here | **No** |

| Boundary | What crosses it |
|---|---|
| B1: project files to asink's file changes | Paths, symlinks, file names, the text of copies |
| B2: definitions to what an agent may do | Agent fields, a skill's fields and text |
| B3: project text to messages | Names and paths, shown to you and to the AI |
| B4: definitions to programs that run | MCP servers and hooks, in your home folder only |
| B5: the session asink starts in to asink's own program, and to those it runs | The current folder, `PATH` and environment variables |
| B6: a tool call to your hook | The command the AI wants to run, from any project |
| B7: a project's settings to your own hooks | Settings that switch hooks off |
| B8: `~/.asink/agents.toml` to each tool's own rules | Commands to allow, ask about or deny |
| B9: this repository to PyPI | Pull requests, Actions, the build |
| B10: this repository to people's AI tools | The skill in `plugin/`, and the docs it links to |
| B11: a package's files to your project | Agents' text and limits, a name, a version |
| B12: a project's `path` to your disk | Which folder `asink update` reads |
| B13: a server to git on your computer | What git downloads, and what the server says |
| B14: a project's `git` and `rev` to your network | Which server `asink update` visits, and what it learns |

## Attack surface

| Entry point | Who controls it | What it reaches |
|---|---|---|
| `.asink/agents.toml`, `agents.local.toml`, `config.toml` | The project | Copies in the project, and what asink prints |
| `.agents/skills/` | The project | Copies in `.claude/skills/` |
| The tools' folders and settings in a project | The project | What asink reads, updates or removes there. With `asink import`, also `agents.toml`. |
| `~/.asink/` | You, and any program running as you | Everything in your home folder that asink writes |
| `asink sync --hook`, run by a tool | The tool's session | A sync, at session start and after an edit |
| `asink hook --global` | The tool's session | Your own hook scripts |
| A package's `agents.toml` and `config.toml` | Whoever can change its folder | What `asink add` and `asink update` print, and once you say yes, `.asink/` and the copies |
| `path` in `[packages.<name>]`, and `.asink/agent-packages/lock.toml` | The project | Which folder `asink update` reads, and which files in `.asink/agent-packages/` a sync removes |
| The address you give `asink add`, and `git` and `rev` in `[packages.<name>]` | You, or the project | Which server git visits |
| What a git server sends and says | Whoever runs it, or can change the repository | git, in a temporary folder and under limits. Then as for a package's files, and one line of an error. |
| `asink upgrade` | You, or an AI that reads asink's hint | uv or pipx, by its full path, which installs from PyPI, then `asink --version` from this asink and the one on your `PATH`. On Windows, it only prints the command that upgrades. |
| Pull requests, tags | Contributors, the maintainer | The tests, a release |
| `plugin/skills/asink/SKILL.md`, and the docs it links to | Anyone who can merge to `main` | An AI that can run commands as you |

## Threats

**Mitigated:** a control stops it. **Partly:** a control narrows it, and the rest is under [Accepted risks](#accepted-risks). **Open:** nothing in asink stops it. **Open, accepted:** the same, and it's under Accepted risks.

### Files (B1)

| Threat | Mitigation | Status |
|---|---|---|
| A project's symlink sends a write or a removal outside the project, or into `.git` | In a project, every path goes through `_inside`, which refuses it. Temporary files never follow a planted link. | Mitigated |
| On Windows, a project's link leads to a network or device path, and just opening it makes the computer connect there, maybe signing in as you | From 0.17.0, asink reads where each link on the way leads, without following it, and refuses one that leads to such a path. In tests on Windows, it refused both kinds of link, a file's and a folder's, in every place they try, and none was seen to be opened first. Those links lead to places on the same computer, not to another one. It doesn't check links in your home folder, which are yours. A link swapped in between the check and the read is followed. | Partly |
| asink deletes or overwrites your own file | It touches only files with its header and a matching fingerprint. A copy edited by hand is an error. A shared settings file keeps everything that isn't asink's. | Mitigated |
| A forged "unfinished" mark in a skill's copy makes asink delete a file of yours | The mark lists sums of path and contents, so it can only name a file whose exact contents the attacker already knows | Partly |
| A folder is swapped for a link while asink reads a skill | Each file is opened once, without following a link in its place. A folder swapped and put back in that moment isn't seen. | Partly |
| `asink import` loses an agent you wrote | The one command that replaces your files, and only those you choose. Each original is saved in `.asink/imported/`, byte for byte, and read back. It's replaced only if it's still as asink first read it. A saved file is never written over. A stop at any point leaves the original in its place or saved. Something that changes a file in the moment between the last check and the write can still lose that change. | Partly |
| A project's link makes the place where import saves an original the original itself, or another file of yours | `save_place` refuses any link below `.asink/`, and a saved file that is the original | Mitigated |
| Another account leaves a `.git` or `.asink/` in a shared folder above you | On macOS and Linux, one that another account owns doesn't count | Mitigated |
| A huge project makes every session slow | Skills are limited to 1,000 files and folders, and 16 MiB. The search for stray copies stops at 10,000. asink's own TOML files stop at 1 MiB, and a key or `[header]` in one at 50 parts, since Python's TOML reader takes far longer over a long one. The time asink takes grows about in step with a file's size: a few seconds for a full-size TOML file made to be slow, and up to about 15 to read 16 MiB of such skills, which `check` does twice. Your agents' old copies, `.gitignore` and the tools' settings have no size limit. `asink import` reads at most 1,000 files in each tool's folder, 1 MiB from each, and 16 MiB in all. | Partly |

### Limits and messages (B2, B3)

| Threat | Mitigation | Status |
|---|---|---|
| A copy is looser than the agent you wrote | A closed list of fields. A limit a tool can't enforce is an error, not a weaker copy. Grok Build is an exception: see the next row. | Partly |
| A whole Grok Build session run as a limited agent, with `GROK_AGENT=<name>`, ignores its limit | None. asink writes `readonly: true`, the only limit it can set there, and Grok 2.0.25 applies it only to a subagent. In our test, the session kept every tool and ran a command. This covers every agent asink limits in Grok Build, those with `can = ["web"]` too. The docs say so. | Open, accepted |
| An imported agent can do more than before, or loses a limit, without you knowing | It then starts unchecked, and its line says what changes, before anything a file's name or fields could push it off with. An agent with no limits starts checked, since it has none to lose. A field asink doesn't know counts as a limit. A file asink can't read for sure is left out: it reads only the plainest YAML. What it knows of each tool's fields was tested in Claude Code, Codex and Grok Build, and is from the docs and source for Gemini CLI and Antigravity. A tool can change what a field means. | Partly |
| Something in a session imports a project's agents | `asink import` asks you in a terminal, and refuses where an AI tool's variables are set. An AI can get past both, or edit `agents.toml` itself. `--global` reads only your home folder. | Partly |
| Injected text in one tool's agent spreads to every tool through an import | None, as for any agent. You choose each one by its name and path, and the docs say to read it first. | Open |
| A private agent is committed after an import | A line before the question says that `agents.toml` is committed. asink doesn't look at what git ignores. The saved originals have a `.gitignore` of their own. | Partly |
| A value breaks out of its YAML or TOML field and adds a power | Values are checked, then written as escaped strings | Mitigated |
| A limited agent starts one with fewer limits, and so gets done what it can't do itself | asink withholds this from every limited agent unless `can` has `"agents"`, and refuses the word for every tool but Claude Code. A started agent has its own limits, not its parent's: in our test in Claude Code 2.1.358, one held to reading started one that ran commands and wrote files. Grok Build's command line reads Claude Code's copy, so the word works there too: in our test in 2.0.25, such an agent started one that ran a command and wrote a file, and could use an MCP server itself. In Claude Code, your own `deny` rules held for the agents it started. | Partly |
| A tool reads another tool's copy and ignores its limits | asink follows links in the tools' folders and refuses what it finds. Grok Build still reads `.claude/agents/`, and other tools may. Goose does, and ignores every limit there: in our test in Goose 1.64.0, an agent that's read-only in Claude Code ran a command and wrote a file. Only [docs/agents.md](docs/agents.md) says so, since asink can't know who runs Goose. `asink import` says so for Grok Build, and an agent that would be new to it there starts unchecked. | Partly |
| A skill gives itself power: tools without asking, hooks, a command that runs as it loads | Only shared fields are allowed. Commands Claude Code runs on loading, and `.claude` and `.claude-plugin` folders, are errors. | Mitigated |
| A skill pulls a file from outside itself into the AI's context with `@path` | Refused where Claude Code is known or likely to read one. The rest is in [docs/skills.md](docs/skills.md). | Partly |
| Text in an agent or skill steers the AI | None. It's instructions, and asink copies it as written. | Open |
| Text in an agent or skill hides words from whoever reviews it, but not from the AI | Characters you can't see are refused in an agent's text, and in a skill's `.md` and `.txt` files: controls, those that change the text's direction, Unicode's tags, and others with no width. So is a carriage return on its own in those files, which makes a terminal hide what comes before it. Those that emoji and some scripts need are allowed one at a time, where they belong, and so is one soft hyphen or left-to-right mark anywhere, and one right-to-left mark on a line with Hebrew, Arabic or other right-to-left letters. So a few bits a letter can still hide in the text, and on such a line, the marks and the letters themselves can still change the order the words show in. asink checks what a TOML string says, not how its line looks in `agents.toml`, so a right-to-left letter that's written as an escape, or that a `\` at a line's end joins on, counts too. It doesn't check comments. asink doesn't look in a skill's other files, or for letters that look alike. | Partly |
| A name or path adds lines or terminal codes to asink's messages | Anything that isn't plain is quoted and escaped | Mitigated |

### MCP servers (B4)

| Threat | Mitigation | Status |
|---|---|---|
| A cloned repository adds a server, which starts a program | `[mcp.<name>]` in a project is an error | Mitigated |
| Something in a session changes your servers through asink | Only `sync --global` and `init --global` change them, never a hook or `watch`. The AI can run those commands if it can run a shell. | Partly |
| asink replaces a server that's yours | A private record says which are asink's. Without it, every server counts as yours. | Mitigated |
| A secret ends up in a settings file, a message or a command line | Only names of variables are written. Known kinds of keys are refused, and never repeated. One asink can't recognise gets through. | Partly |

### Hooks (B5, B6, B7)

Your own hooks are in your home folder only. They run before a shell command, and their one answer is to block. They work in Claude Code, Codex, Grok Build and Antigravity, on macOS and Linux.

| Threat | Mitigation | Status |
|---|---|---|
| A project puts a program named `asink` where a home hook finds it | Home hooks name asink's Python by its full path, with `-I`. On Windows, a path that needs quotes can't be written that way for some tools. An entry with another name of that Python counts as asink's only in the same folder and if it's the same file, since another virtualenv's Python can link to that file too. | Partly |
| The same, for a hook in a project, on Windows | `sync`, `check` and `init` report one. `NoDefaultCurrentDirectoryInExePath` stops it, if you set it. | Partly |
| A project's environment variables make asink's Python, or your script's, run other code | For asink's own, `-I` stops most. Your script gets the environment as it is, so `PYTHONPATH` can replace what it imports, unless its `run` has `-I` too, as [docs/hooks.md](docs/hooks.md) says to. A script started by its own path can also get another Python from the session's `PATH`. All of this works only once the tool treats the project as trusted. | Partly |
| A cloned repository adds or changes one of your hooks | Hooks come only from `~/.asink/`, and the command names no project | Mitigated |
| **A project's settings switch your hooks off** | In Antigravity, asink's hook gets a group of its own, with a random name (tested on 1.6.3). A project that learns the name can still switch it off. Nothing stops it in Claude Code, or in a Codex project you trust. For these two, `sync` and `check` run by hand print a note when they find such a setting. They don't see one for a single run, an administrator's, or every other case, so no note proves nothing. They read those files, also in folders above and a worktree's main checkout, through the same link checks as the rest, up to 1 MiB each. On macOS and Linux, a forged `.git` file can make asink look in a folder it names, but asink reads only whether hooks are off there, and uses that only if git's own file in it names the project back. On Windows it never looks there. | Partly |
| A changed, added or missing hook runs, or opens the gate, under an old approval | asink compares every hook, and every file in `~/.asink/hooks/`, with what you approved, and blocks on any difference. It doesn't see changes to code kept elsewhere, though `approve` prints a note about `-m` and `--option=path`, or to a file swapped between the check and the run. | Partly |
| A session's environment points asink at another record of approvals | Your home folder comes from the system's account database. If `HOME` disagrees, asink blocks. | Mitigated |
| The AI approves its own hook | `asink approve` needs a terminal, and refuses where an AI tool's variables are set. An AI that acts as you can get past both. | Partly |
| An AI takes asink's hooks out through asink | `sync` and `init` take an entry out only in a terminal, and not where an AI tool's variables are set. An AI can get past both, or edit the settings itself. | Partly |
| The hook fails, and the command runs anyway | asink blocks on any error, before the tool's time limit, and if the tool stops it. If asink can't start at all, Claude Code from 2.1.295 (by its docs), Codex from 0.173.0 and Grok Build's Terminal UI block too. Antigravity doesn't. | Partly |
| Codex skips the hook, without a word, until you review it there | `sync` and `check` say so until you tell `asink approve` that you have. An update of Codex can undo the review, and asink can't see that. | Partly |
| A command reaches the shell without the hook seeing it | None. Codex runs no hook for text sent to a shell that's already open, and by their docs, asink's hook doesn't see that in Antigravity either, nor the commands Claude Code runs as it loads a skill, or those of its Monitor tool before 2.1.314. | Open |
| A hostile command attacks the hook that checks it | asink passes it only as JSON on stdin. Your script must still treat it as text, never as code. | Partly |

### Programs asink runs (B5)

`asink upgrade` runs uv or pipx, then the `asink` on your `PATH` for its version, except on Windows, where it prints the command for you to run. For MCP servers and hooks in your home folder, asink also runs `claude` and `codex`. For packages from a link, `asink add` and `asink update` also run `git`: see [that part](#packages-from-a-link-b13-b14).

| Threat | Mitigation | Status |
|---|---|---|
| A project holds a program with the name of one of these, and asink runs it instead | From 0.17.0, asink looks only in the full paths on your `PATH`, never in the current folder, and on Windows takes only a `.exe`. Another folder of the project still counts if its full path is on your `PATH`. The command `asink upgrade` prints on Windows has the program's full path too, since cmd looks in the current folder first. If asink can't find the program, there's no way to write its path that works in both cmd and PowerShell, or the program is pipx and its path needs quotes, asink gives only its name, and says to run it in your home folder. | Partly |
| A project's environment, such as `UV_DEFAULT_INDEX`, makes `asink upgrade`, or the command it prints on Windows, install from another place | None in asink. It works only once the tool or your shell takes the project's variables. | Open |

### Permissions (B8)

`allow`, `ask` and `deny` for shell commands, in your home folder only.

| Threat | Mitigation | Status |
|---|---|---|
| A cloned repository adds an `allow`, so its code runs without a question | `[permissions.<name>]` in a project is an error | Mitigated |
| Something in a session changes your rules through asink | Only `sync --global` and `init --global` change them, and they print each change. Without a terminal, or where an AI tool's variables are set, they never add an `allow`, or remove or weaken an `ask` or `deny`. An AI can get past both, or edit the tools' files itself. | Partly |
| A command breaks out of its rule and allows more | Commands hold only characters that mean nothing special in any tool's rules | Mitigated |
| An `allow` covers more than it seems to | A shell, or a program that starts others, is refused unless what it runs comes right after it. No list is complete. | Partly |
| An `allow` lets a command leave the sandbox | asink writes no `allow` for Codex or Antigravity | Mitigated |
| asink removes or loosens a rule of yours | A record says which rules are asink's, and without it, every rule is yours. In Gemini CLI, where the highest number wins, `allow` has the lowest and stays out of plan mode. `ask` can still turn a `deny` of yours with a lower number into a question. | Partly |
| A tool ignores a rule that asink reports as set | `check` compares files, not what a tool does with them. It names the parts of Grok Build and Antigravity that take no limits. A Gemini CLI project you trust can replace all your rules, and rules don't follow `CLAUDE_CONFIG_DIR` or `CODEX_HOME`, though `check` says if one is set. Antigravity may drop asink's rules when it saves a setting, which `check` then reports. | Partly |
| `check` repeats a secret from a rule of yours | It lists your rules that look like asink's, but hides those that seem to hold a key. One it can't recognise is shown. | Partly |

### Packages (B11, B12)

Agents from a folder on your computer, or a git repository, which `asink add` and `asink update` copy into the project. Everything else in asink reads only that copy.

| Threat | Mitigation | Status |
|---|---|---|
| A link in a package leads out of it, so your private file is copied and committed | `_inside`, with the package's folder as the root, and only files named `agents.toml` and `config.toml` are opened | Mitigated |
| A cloned repository's `path` leads to your private agents | Only `update` opens it, and it copies nothing until you say yes in a terminal. Your home folder and `~/.asink/` are refused, and so is a file that's one of your own private agent files, whatever links lead there. The whole folder is shown, and the question says the text goes into files you commit. Another project's shared agents can still be named. | Partly |
| On Windows, `path`, or a link on its way, leads to a network path, and opening it signs you in there | The path's text, then each link, is checked before anything is opened, with `--global` too. A link swapped in between is followed. | Partly |
| A name in `[packages]` or the lock makes asink write or delete another file | Names follow the rule for agents, and the lock can name only `agents.toml`. Text is removed only if it matches the lock. Links below `.asink/` are refused. | Mitigated |
| A package's text, name or version passes for asink's own words, or hides a change | One function prints all of it, every row is marked, nothing is masked, and the summary comes last. A version and name can hold only plain characters. Letters that look alike aren't found. | Partly |
| An update gives an agent more, or adds one | `NEW` and `CAN DO MORE` come last, by the limits the agent has here, with those without limits at the end of each. An agent's limits name its MCP servers, and the question counts the agents. You can still say yes without reading. | Partly |
| A tool reads a package's agent without its limits | That tool is left out, and asink says so. For Grok Build beside Claude Code, it's an error until your own `tools` settles it. `add` and `update` write that once you've seen `may have NO LIMITS in Grok Build` and said yes, and `check` notes it. Then Grok Build still reads that copy. | Partly |
| `update` approves text that something else put in the project | Text that doesn't match the lock is shown as new. What's written is what was shown. | Mitigated |
| Someone changes the project's text and the lock together | None in asink: `sync` and `check` take it. The pull request shows it, and so does the next `update` if the package's text differs. For a link, see [the next part](#packages-from-a-link-b13-b14). | Open |
| A changed `path` makes the next `update` read from somewhere else | The lock records the source. If the two differ, `sync` and `check` stop, and `update` says `NEW SOURCE` before it opens it. Not if the lock was changed too, but the folder is always shown. | Partly |
| Whoever takes over a package changes its agents | Nothing changes until you run `update`, see it and say yes. asink doesn't judge the text. | Partly |
| A package brings MCP servers, hooks or permissions | The whole package is refused, with `--global` too | Mitigated |
| Huge or slow files, a pipe, a swapped file | As for import. All packages' text together stays under 1 MiB, since every sync reads it. A project has at most 100 packages, and comparing two versions has a limit. A full-size file can still take seconds. | Partly |
| A package holds a secret | A package with what may be a key is refused, so it's neither shown nor copied. One that asink can't recognise is. | Partly |
| An AI adds or updates a package | The terminal and variable checks. An AI with a shell can get past both, or edit the files itself, as it can today. The skill tells an AI to leave both commands to you, and never to write a package's section or text. It shows in git. | Partly |
| Injected text in a package steers the AI | None, as for any agent. You see it before you say yes. | Open |

### Packages from a link (B13, B14)

Only `asink add` and `asink update` use the network for this, and only when you run them yourself in a terminal. They run the git you have, with your git settings. asink can't read links on Windows yet. By `https`, a server learns your internet address, the time, and which git and system you use. By `ssh`, one your computer doesn't know learns your address and which `ssh` you use, and one you already use gets your normal sign-in.

| Threat | Mitigation | Status |
|---|---|---|
| A cloned project brings its own `git`, `ssh` or login helper | These aren't on the `PATH` that finds git, or on git's own: any folder of a clone in your home folder or around the folder you're in, the project's, and the active virtual environment's. Your home folder comes from the system's account database, not from `HOME`. | Partly |
| An address or `rev` makes git run a command | One closed form for each, `--` before both, and `GIT_ALLOW_PROTOCOL` | Mitigated |
| A project's own `.git/config`, as in a downloaded archive, runs a program | git runs in an empty repository in a temporary folder, never in the project. The command asink gives you to try has `-C /`, so it doesn't read it either. | Mitigated |
| Something in the package runs, or a link in it leads to your files | Nothing is checked out, and only plain files are read | Mitigated |
| An address leads to another repository than the one you see | No `..` in it, a lowercase host, no redirect, no second server, and no letters from other alphabets. If your own settings send it elsewhere, asink says so. | Mitigated |
| A hostile `ssh` server gets your key, your account's name or the use of your keys | Four `ssh` options that win over your settings. `VerifyHostKeyDNS` wasn't tested. They're not added if your own command starts another program, such as PuTTY's, or `ssh` through one, as in `env ssh`. | Partly |
| A hostile `https` server gets a login of yours | git gives one only to the host it's for, no redirect is followed, nothing asks you, and headers set for every host aren't sent. A setting that would add a login to a look-alike host is an error. A login you set up for every host in another way still goes there. | Partly |
| On Windows, a server gets a form of your password | Links don't run there | Mitigated |
| A login is written to a file or shown | An address with one, or with what may be a key, is refused and not printed. Git's words aren't shown if they have what may be a key. One asink can't recognise gets through. | Partly |
| A cloned project names an address, also one on your own network | Only `update` visits it, in your terminal, and shows it first. It asks before a host that you haven't said yes to on this computer, wherever its name leads, unless it's GitHub, GitLab, Codeberg or Bitbucket. At most 20 in a project. It can also name a private repository that you can read: then the question says that the text goes into files you commit. | Partly |
| A project's environment, such as `GIT_SSH_COMMAND`, makes git run another program or trust another certificate | Only a short list of variables reaches git, and none of them names a program. One that leads to settings, logins or certificates isn't used if it's in a clone or the project. `HOME` has to be your account's home folder, or links are an error. asink can't stop those that change asink itself, before it starts. | Partly |
| Someone changes the project's text and the lock together | The next `update` compares the text with the package's, whatever the lock says. If the lock's commit was changed too, asink can't tell that from a tag that moved, and says so. Until then, only the pull request shows it. | Partly |
| A tag is moved to other text, or replaced by a branch | `MOVED` with both full ids, then the question, also if the text is the same. Or an error that the tag is gone. Not if the lock was changed to match. | Partly |
| A name that looks like another's, such as `micros0ft` | The whole address is shown, in plain letters. asink doesn't know who owns it. | Partly |
| Someone takes over a repository, or its old name | Nothing changes until you see it and say yes. asink checks no signatures. | Partly |
| A commit id that's only in a stranger's copy (a fork) | GitHub serves it at the original's address too. asink says that it can't tell, when you first give a commit id or change to one. | Partly |
| A huge or endless answer | 60 seconds, 300 MB of memory, 20 MB a file, 1 MiB a package file. asink looks at the memory every 0.05 seconds. git itself refuses any single piece over 20 MB, a list of names too. It works on one thread, keeps no big pieces for later, and on a Mac gives back what it lets go. The package's files go to a repository of their own, so git never holds one object twice. It never goes back to the server by itself. git stops when asink ends, however that is. | Partly |
| A bug in git itself, met by a hostile server | Only a small part of git is used, and nothing is checked out. Keep git up to date. | Partly |
| A server's words pass for asink's | One line, escaped, up to 200 characters, after `Git or the server said:`. asink picks its own advice from git's words, not the server's, but an `ssh` server that let you in can still mix the two. | Partly |

### Releases (B9)

| Threat | Mitigation | Status |
|---|---|---|
| A pull request publishes a release or reads a secret | Tests get read access only, and there's no stored PyPI token. Publishing needs a `v*` tag on `main`, and the maintainer's approval. | Mitigated |
| An action or build tool turns hostile | Actions are pinned to commits and `setuptools` to a version, and the jobs that run the tests and the build can't publish. A hostile build tool could still change the package, and approving a release wouldn't show that. | Partly |
| The maintainer's GitHub or PyPI account is taken over | Release tags can't be moved or deleted, and each release waits for the maintainer's approval. Someone in the maintainer's account could give it. | Open |

### The skill for AI tools (B10)

`plugin/` holds a skill that tells an AI tool when to use asink, and how. People get it with `npx skills add`, or as a plugin for Claude Code.

| Threat | Mitigation | Status |
|---|---|---|
| Someone who can merge to `main` changes what AI tools are told to do | `main` needs a pull request and passing tests, but no approval. [CONTRIBUTING.md](CONTRIBUTING.md) says to read the whole skill before a merge, and to keep automatic publishing off in Anthropic's plugin directory. The docs the skill links to always come from `main`, whatever version people name. | Partly |
| The plugin gains a hook, an MCP server or code | A test allows only its own files, and fields in its manifest that run nothing. Whoever adds one can change the test too. | Partly |
| An AI installs asink, or changes settings, without a yes from you | The skill says to ask first, and what counts as a yes. It's text, so an AI can ignore it. | Partly |
| An AI adds a cloned project's MCP server to your home folder, as asink's own error suggests, and it then works in every project | asink lets an AI add one. The skill says to show you where it came from and what it runs or connects to, and to wait for your yes, but an AI can ignore that. The tool's own permissions can stop the command. asink prints each server it adds, and a hook or `asink watch` never adds one. | Partly |
| An AI moves a cloned project's hook or permission to your home folder, as asink's own error suggests | The skill forbids it. Where an AI tool's variables are set, asink refuses to approve a hook or add an `allow`. An AI can get past both. | Partly |
| A cloned project's `path` names a folder of yours, such as another project, and an AI changes an agent there | The skill says to show you the folder's full path, and to ask whether the package is yours, before any change. An AI can ignore that. If the folder is a project, its hooks copy the change at the next session. | Partly |
| On Windows, a project's `asink.cmd` or `uv.exe` runs in place of the real one | The skill says to look for one before any command | Partly |

## Accepted risks

Only the maintainer accepts a risk. One that says "Not yet" is only proposed.

**Hooks and permissions are a guard against mistakes, not a security boundary.** They catch an AI that's about to run `git push --force`. A command written another way, such as `git -C . push`, gets past a rule for `git push`. They don't hold against a hostile project, or an AI set on getting around them. Use the tool's sandbox for that.

| Risk | Why | Accepted | Revisit when |
|---|---|---|---|
| A project's environment can take over asink's Python in a home hook | By then the tool trusts the project, which can run its own hooks anyway | Maintainer, 2026-12-23 | A tool applies a project's variables before you trust it, or while its hooks stay off |
| A project's settings can switch your hooks off, without the tool saying so | The switch is the tool's, and asink's hook can't report that it didn't run | Maintainer, 2026-12-23 | A tool lets your own settings win, or hooks start in projects |
| Codex before 0.173.0 lets a command through if asink can't start | It ignores the setting that blocks. asink warns, and still adds the hook, which works as long as asink starts. | Maintainer, 2026-12-23 | Few people use those versions |
| Claude Code before 2.1.295 lets a command through if asink can't start | As for Codex: asink warns, and the hook works as long as asink starts | Maintainer, 2026-12-23 | Few people use those versions |
| Antigravity lets a command through if asink can't start | It has no setting for it. [docs/hooks.md](docs/hooks.md) and `check` say so. | Maintainer, 2026-12-23 | Antigravity adds one |
| An AI with a shell can act as you: edit `~/.asink/`, or run `asink sync --global` | asink can't tell it from you. The tool's permissions can. | Maintainer, 2026-12-23 | A tool offers a way to tell them apart |
| `asink approve` records a program's path, not its contents, nor what a script loads from elsewhere | It would block after every update of Python or Node. A program found inside the project you're in, or in an active virtual environment, is refused. The path can still be in a project, if you wrote it in full, another project's folder is on your `PATH`, or a link of yours goes through one. `approve` shows the path. | Maintainer, 2026-12-23 | Hooks start in projects |
| A hook's own code can change unseen if `run` names it in a way asink doesn't recognise, such as `python3 -m name` or `--config=path` | asink can't know what every program does with its arguments. [docs/hooks.md](docs/hooks.md) says to keep a hook's code in `~/.asink/hooks/`, and `approve` prints a note about these two forms. | Maintainer, 2026-12-23 | Hooks start in projects |
| A script swapped between asink's check and its run would run unapproved | It needs a program already running as you, at that moment | Maintainer, 2026-12-23 | Hooks start in projects |
| A project's environment can change what your hook's script imports, and so let a command through | As for asink's Python: by then the tool trusts the project. `-I` in `run` closes it for `PYTHONPATH`. | Maintainer, 2026-12-23 | As for asink's Python |
| A Gemini CLI project you trust can switch off every rule in your home folder | The switch, `policyPaths`, is the tool's. [docs/permissions.md](docs/permissions.md) says to look for it before you trust a project. | Maintainer, 2026-12-23 | Gemini CLI lets your own rules win |
| After Grok Build's `/import-claude`, an `allow` you remove from asink lives on in Grok Build's own settings | asink doesn't edit that file. [docs/permissions.md](docs/permissions.md) says to remove it by hand. | Maintainer, 2026-12-23 | asink writes Grok Build's own rules |
| In Gemini CLI, asink's `ask` can turn your own `deny` into a question | A lower number would let your own `allow` beat asink's `ask`. [docs/permissions.md](docs/permissions.md) says to give your `deny` 999. | Maintainer, 2026-12-23 | Gemini CLI lets the strictest rule win |
| An `allow` can cover a program that runs anything, such as `python` or `make` | No list is complete, and you wrote the rule. [docs/permissions.md](docs/permissions.md) says so. | Maintainer, 2026-12-23 | Rules come from anywhere but your own file |
| You check an agent that asink left unchecked, and it then has more power, or fewer limits, in every tool it goes to | Its line says what changes, and nothing happens until you press enter. asink doesn't ask a second time. | Maintainer, 2026-12-24 | People report it |
| You import a private agent, and its text is committed in `agents.toml` and the copies | One line before the question says so. asink doesn't check what git ignores, or mark which agents are private. | Maintainer, 2026-12-24 | People report it |
| A tool changes what a field means, or Gemini CLI or Antigravity differs from its docs, so an agent that starts checked loses a limit | asink's lists are checked by hand on each release | Maintainer, 2026-12-24 | A tool changes its agent fields |
| A change made to an original between asink's last check and its write is lost | It needs an editor or program to save at that moment. The version asink read is saved. | Maintainer, 2026-12-24 | asink can replace a file only if it's unchanged |
| A whole Grok Build session run as a limited agent, with `GROK_AGENT=<name>`, ignores its limit | Someone has to choose to run a session that way. asink can't set any other limit there, and [docs/agents.md](docs/agents.md) says so. | Maintainer, 2026-12-24 | Grok Build applies `readonly` to a whole session |
| A limited agent with `can = ["agents"]` can start one with fewer limits, and tell it what to do. Text that misleads the first can reach the second. Grok Build's command line reads Claude Code's copy, so the same is true there, and the first can also use your MCP servers. | asink withholds this from every limited agent unless the word is there. Claude Code doesn't hold a started agent to its parent's limits. Your own `deny` rules in Claude Code still hold for the agents it starts there. [docs/agents.md](docs/agents.md) says so. | Maintainer, 2026-12-26 | Claude Code can hold a started agent to its parent's limits, or to named agents, or another tool takes the word |
| A skill's `@path` after a quote or closing bracket can pass | Claude Code doesn't seem to read one there, though its docs don't say. A repository can commit `.claude/skills/` itself anyway. | Maintainer, 2026-12-23 | Claude Code documents where an `@path` counts |
| A skill's folder, swapped for a link and back while asink reads it, can bring in outside text | It needs a program already running as you | Maintainer, 2026-12-23 | Skills are read from anywhere but your own files |
| A link swapped in between asink's check and its read is followed | It needs a program already running as you, or another account that can write to the project, at that moment | Maintainer, 2026-12-23 | Python can open a path without following any link on Windows |
| A project's folder whose full path is on your `PATH` can hold a program that asink runs, or on Windows tells you to run, as uv or pipx, or runs as `asink`, `claude` or `codex` | You, or a tool you use, put it there, and your own shell would run that program too. The maintainer accepted it for `asink` on 2026-12-27. | Maintainer, 2026-12-23 | asink runs one of these from a hook |
| A forged mark can delete a file in a skill's copy | Only one whose exact contents the attacker knows | Maintainer, 2026-12-23 | The mark's format changes |
| A secret asink doesn't recognise in `url` or `args` is written, printed and passed to `claude` | No list of patterns is complete. [docs/mcp-servers.md](docs/mcp-servers.md) says what it misses. | Maintainer, 2026-12-23 | A new kind of key is common |
| `npx skills add` without a version takes the skill from `main`, so a change reaches people with no release in between | From 1.1.0, the README's command names the release's tag, but anyone can leave it out. | Maintainer, 2026-12-26 | The `skills` tool can take the newest release by itself |
| An AI can ignore the skill's rules | A skill is only text. The tool's own permissions can stop a command. | Maintainer, 2026-12-26 | A tool can hold an AI to a skill's rules |
| An AI can add an MCP server to your home folder with `asink sync --global`, even one that a cloned project suggests | The maintainer wants an AI to be able to add one, so asink doesn't refuse, as it does for an `allow`. The skill says to show you the server and wait for your yes, and the tool's own permissions can stop the command. | Maintainer, 2026-12-26 | People report a server they didn't agree to |
| You say yes to a package's text you didn't read, and it reaches every tool, or with `--global`, every project | asink shows all that's new, and puts new power last. Of a long changed line, you see only the part around the change. It can't make you read. | Maintainer, 2026-12-26 | Proposed: people report it. It said "Links are added", and they have a row of their own now. |
| A change to both a package's text in the project and the lock passes `check`, and a teammate who pulls it isn't asked | Whoever can edit both can edit `agents.toml` too. The pull request is the check. Your tools' hooks then use it at the next session, without asking. | Maintainer, 2026-12-27 | `check` can compare with a commit |
| `update` opens the folder a cloned project names before you say yes, also when an AI runs it, which then sees that text | Only files with two names, on this computer or a drive you mapped, and you see what it found | Maintainer, 2026-12-27 | Proposed: people report it. It said "Links are added", and they don't change this. |
| An AI writes a package's section and text itself, or asks you to run `update` for it | It can edit `agents.toml` today, and asink can't tell it from you | Maintainer, 2026-12-27 | A tool offers a way to tell them apart |
| You say yes to a stranger's text from a link without reading it, and it steers every tool | It's what links are for. asink shows it, and can't judge it or make you read. | Maintainer, 2026-12-26 | asink can check who signed a package |
| `asink update` in a cloned project contacts the addresses that project chose. Their owners learn your internet address, that you ran it, and which git and system you use. | npm, uv and pre-commit do the same. asink now asks first about a host that's new on this computer, which would often get a yes too. | Maintainer, 2026-12-26 | A visit is found to give more |
| A login you set up for every host goes to a new server too, such as a login helper that ignores the host, a `default` line in `.netrc`, or a client certificate | Any git command does the same with such a setup. No simple way to stop it was found. | Maintainer, 2026-12-26 | git gets a setting for it |
| A project can name a private repository that you can read. If you say yes and commit, its text is in that project. | The address and the text are shown, and the question says where the text goes | Maintainer, 2026-12-27 | People report it |
| Whoever takes over a repository, or a renamed one's old name, can offer you an update | You see every update. asink checks no signatures, and git gives no sign of a rename on GitHub. | Maintainer, 2026-12-26 | asink can check who signed a package |
| A full commit id can come from a stranger's copy of the repository | asink says so when you give one | Maintainer, 2026-12-27 | GitHub stops serving them there |
| A hostile server could use a bug in git itself | You choose which git you run. asink uses little of it. | Maintainer, 2026-12-27 | Such a bug is found |
| git can go over 300 MB if its small pieces grow past that between two of asink's looks, 0.05 seconds apart, or more if the computer is busy | The most seen in tests was 324 MB on a Mac and 305 MB on Linux. git itself refuses a big piece. That needs two settings that git's and Apple's manuals don't name. | Not yet. Proposed on 2026-12-28. | macOS gets a limit that works, or a test shows that one of the two settings stopped working |
| After `kill -9` of asink, git is stopped at once, but its temporary folder stays until the system clears it. A program that left git's group, such as an `ssh` connection you set up to stay open, runs on. While asink is paused by `kill -STOP`, its limits on time and memory wait. | The folder has only what the server sent, at most 20 MB a file. Such a connection is your own setting, and stays after any git command. | Not yet. Proposed on 2026-12-28. | People report it |
| A folder that isn't in a clone, such as an unpacked archive's, or is in one outside your home folder that you're not in now, can hold the `git`, `ssh` or login helper that asink runs, or the settings and certificates that git reads. So can a link you have to a program in a clone. | It has to be on your `PATH` by its full path, or one of your variables has to lead there. As for `asink`, `claude` and `codex` above, you, or a tool you use, put it there. | Not yet. Proposed on 2026-12-28. | asink runs git from a hook |
| Variables that change asink itself, or any program, before it starts: `PATH`, `PYTHONPATH`, `DYLD_INSERT_LIBRARIES` and `LD_PRELOAD` | asink can't prevent it. Don't let your shell take a project's variables before you trust it. | Not yet. Proposed on 2026-12-28. | A tool applies a project's variables before you trust it |
| Once you say yes to a host, any project can name any repository there. The same goes for GitHub, GitLab, Codeberg and Bitbucket. The host's name can also lead to another server later. | asink reads it with your login, shows it, and asks before it copies anything. Another server needs a certificate for that name, or the key that `ssh` has for it. | Not yet. Proposed on 2026-12-28. | A visit is found to change something |

## Controls and enforcement

| Class | Control | What keeps it |
|---|---|---|
| Writing outside the project | `_inside` in `paths.py` | Tests with planted links |
| Opening a link that leads to another computer | `_check_way` in `paths.py`, called before a project's file is opened | Tests that plant a link in each place asink opens. On Windows, a named pipe would show a file's link being opened, and a record of Python's own calls a folder's. With the check switched off, both do. |
| Opening a network path that a package's `path` names, or a link on its way leads to | `folder_outside` and `check_links_outside` in `paths.py`, called before a package's folder is opened | Tests with every form of such a path, and with links that a named pipe on Windows would show being opened |
| A package's words taken for asink's | `show_text` in `packages.py`, the only function that prints its text | Tests that a package's rows are never asink's, also where a line wraps, and that all copied text is on the screen |
| A package's agent that may have no limits in Grok Build | `loose_in_grok` in `source.py`, for the row, the question, the error and `check`'s note | Tests of each, with the package's own `tools` too |
| Text nobody approved | The hash in `.asink/agent-packages/lock.toml`, checked at each sync | Tests that edit the text, the lock and `path` |
| What a git server can make git do | `SETTINGS`, `VARIABLES` and `SSH_OPTIONS` in `links.py`, and an empty repository in a temporary folder | Tests with a local `https` server and `sshd`: redirects, logins, unknown keys, hostile settings |
| A server that never stops | `MOST_SECONDS`, `MOST_MEMORY`, `MOST_PIECE`, `MOST_FILE` and `_end` in `links.py` | Tests with a slow, endless, big and compressed answer, and one that grows in memory, each with nothing left running |
| Addresses | `ADDRESS` and `REV` in `source.py`, for what you type, `agents.toml` and the lock | A test for each form that's refused |
| Using the network | Only `read_origin` in `packages.py` loads `links.py` | A test that every other command loads it never, and starts no git |
| Running a project's program by name | `_find_program` in `paths.py`, and `_to_paste` for the command `asink upgrade` gives on Windows | Tests with a program of the same name in the current folder, one of them pasting that command into cmd and PowerShell on Windows |
| Losing your files | Headers, fingerprints, the records of MCP servers and permissions, and the order in which `import_agents` in `cli.py` saves and replaces | Tests that edit, add and interrupt, and one that stops an import at each step |
| Injected fields and text | A closed list of fields, one escaping function per format, `_named` and `escaped` | Tests with hostile values |
| Hidden text | `HIDDEN` in `source.py` | Tests that each kind is refused, and that ordinary text in several scripts is copied |
| Limits an import would lose | The tables at the top of `importer.py`, of what each tool's fields do | A test for each field and name. Checked in the real tools on each release. |
| Limits a tool can't enforce | The `LIMITS` table in `source.py` | A test for each row. Checked in the real tools on each release. |
| Power from a project | MCP servers, hooks and permissions are refused outside your home folder | Tests |
| Home settings changed behind your back | MCP servers, hook entries and permissions change only when you run asink, and permissions loosen only in a terminal of your own | Tests that a hook changes none of them, and of each way to loosen a rule |
| Unapproved hooks | The approval record, checked before any hook runs | A test for each kind of edit and deletion |
| Hooks switched off by a project | The random group name in Antigravity, and the wording in the README and [docs/hooks.md](docs/hooks.md) | A real run in each tool on each release |
| Copies out of date | `asink check` in CI, or as a pre-commit hook | Your own project's setup |

Not automated: no linter runs in CI. On pull requests, `uv audit` checks the packages in `uv.lock` for known vulnerabilities, and blocks a merge if it finds one. GitHub scans the repository for secrets, its Python and workflows for known kinds of mistakes (CodeQL), and its dependencies for known vulnerabilities (Dependabot alerts). CodeQL and Dependabot only report: neither blocks a merge. Every row that depends on a tool's behaviour can go stale when that tool updates.

## Secrets handling

- **asink needs none.** For MCP servers, you write a variable's name, and each tool reads its value.
- **`~/.asink/mcp.json`** holds each `url` and `args` as you wrote them, so only you can read it (mode 0600).
- **`~/.asink/permissions.json`** holds the rules asink added, also mode 0600. Commands that look like they hold a key are refused.
- **The approval record** is in `~/.local/state/asink/`, also private. It holds hashes, program paths and where asink's entry is in Codex's file, not scripts. It's outside `~/.asink/` so it doesn't travel with your dotfiles. The hosts you let `asink update` visit are there too, under the same rules, since their names can be your company's.
- **Your hook scripts** get the tool's environment, secrets included, as any hook does.
- **Releases** use PyPI's trusted publishing, so no token is stored or rotated.
- **This repository** has GitHub's secret scanning and push protection on. They catch known kinds of keys only.
- **If a secret gets out,** rotate it first. Deleting it from a file doesn't take it back, and it stays in git's history.

## Supply chain

- **One runtime dependency,** `questionary`, and what it needs. It loads only for the questions in `init`, `import`, `add` and `update`, never in a hook. Users get the newest version that fits, not the one in `uv.lock`.
- **Links need the `git` you have.** asink doesn't install it, or check its version.
- **Actions** are pinned to commits. Dependabot proposes updates weekly, a week after each comes out.
- **CI permissions** start from none. Each job lists what it needs. Only the PyPI job can ask for a publishing identity, and only the GitHub Release job can write to the repository.
- **Releases** run every test first, on macOS, Linux and Windows, then build without a cache, and wait for the maintainer's approval before publishing.
- **`main`** takes changes only through a pull request whose tests pass. It needs no second reviewer, since there's one maintainer.

## Deliberately not

- **Stopping a repository from defining its own hooks, agents or MCP servers.** It can commit each tool's own files without asink. asink's job is to add no new way in.
- **Judging the text of agents and skills.** Read them before you use them, as you would a script.
- **Knowing who owns a repository, or checking signatures.** You see the address and the text.
- **Protecting you from a program already running as you.** It can change asink, the tools and your files directly.
- **Sandboxing.** An agent with `shell` can do what a shell can. That's for the tool to limit.
- **Hooks, MCP servers and permissions in projects.** None is built, and a project's `allow` never will be. Hooks in projects need the open points in [Approving hooks](ARCHITECTURE.md#approving-hooks-h1) settled first.
- **Hooks on Windows, in Gemini CLI, and in Grok Build's Agents Window.** asink refuses the first two, and says that the third is untested.
