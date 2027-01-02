# Contributing

## Development

```sh
git clone https://github.com/stevethetechguy/asink-cli.git
cd asink-cli
uv sync
uv run pytest
```

The code is in `src/asink/`. Each of these modules imports only from those above it, so no import goes in a circle:

- `paths.py`: finding the project's folder, reading and writing files without following a symlink out of it, showing names and paths in messages, and the tables of tools, their folders and their hooks.
- `source.py`: reading and checking `agents.toml`, `agents.local.toml` and `config.toml`, the packages' text and lock in `.asink/`, and the tables of what each tool can enforce.
- `skills.py`: checking the skills in `.agents/skills/`, and working out Claude Code's copies in `.claude/skills/`.
- `importer.py`: for `asink import`, reading the agents in each tool's folder, and working out what each becomes and what it would gain or lose. The tables of what each tool's fields do are at its top: check them in the real tools before a release. Its tests are in `tests/test_import.py`. Never try it against your real home folder.
- `plugins.py`: asink's own plugins for the tools that take a hook, or a rule, only from one: writing each from its template in `js/`, keeping its random name, and running `omp`. Its tests are in `tests/test_js_plugins.py`, with a fake `omp`. They run the plugins in Node, and skip that where Node is missing. Node isn't needed for anything else.
- `hooks.py`: the hooks in `~/.asink/agents.toml`: reading and checking them, `asink approve`, and `asink hook`, which runs them. `asink hook` runs before every shell command, so it loads only this module and those above it but `skills.py` and `importer.py`. Its tests are in `tests/test_hooks.py`. Never try it against your real home folder.
- `jsonc.py`: reading and changing JSON with comments, as in Qwen Code's, OpenCode's and Kilo Code's settings, so that everything but asink's own entries stays as it was. Its tests are in `tests/test_jsonc.py`.
- `entries.py`: asink's entries in each tool's settings, for its sync hooks and for your hooks, the command the global ones run, and the note when a project switches your hooks off.
- `mcp.py`: the MCP servers in `~/.asink/agents.toml`: reading and checking them, and adding them to each tool's settings. Its tests, in `tests/test_mcp.py`, use a fake `claude`. Never try it against your real home folder: set `HOME` to an empty one.
- `permissions.py`: the permissions in `~/.asink/agents.toml`: reading and checking them, and putting them in each tool's own rules. Its tests are in `tests/test_permissions.py`, and for OpenCode, Kilo Code and oh-my-pi in `tests/test_js_rules.py`. Never try it against your real home folder.
- `links.py`: for a package from a link, running your git under limits, and reading the package's files without checking anything out. Only `asink add` and `asink update` load it. Its tests are in `tests/test_links.py`. They need git, `openssl` and `sshd`, use only servers on your computer, and never your real git settings or `~/.ssh`.
- `packages.py`: for `asink add` and `asink update`, reading a package's folder or its repository, showing its text and what changed, and copying it once you agree. Its tests, and those of what `source.py` does with packages, are in `tests/test_packages.py`.
- `cli.py`: the commands, and working out and checking each tool's copies.

It uses only the Python standard library and questionary, for the questions in `asink init`, `asink import`, `asink add` and `asink update`. Please don't add other dependencies. It also runs programs you may have: git for a package from a link, uv or pipx for `asink upgrade`, and the tools themselves for MCP servers, hooks and oh-my-pi's permissions.

No test may reach the internet: `tests/conftest.py` stops git and `ssh` from doing so, whatever address a test uses.

How asink is put together, and why, is in [docs/design/ARCHITECTURE.md](docs/design/ARCHITECTURE.md), with diagrams and the plans for what's next in the same folder. Update it when you change the structure.

`plugin/` is a Claude Code plugin that holds only a skill, `plugin/skills/asink/SKILL.md`. It tells an AI tool when to use asink, and how. `npx skills add stevethetechguy/asink-cli` installs the same file from `main`, so a change to it reaches people as soon as it's merged. Make one only in a release pull request, and read the whole file before you merge. In Anthropic's plugin directory, keep automatic publishing off, and publish each version by hand. Keep it the only `SKILL.md` in the repository, since `npx skills add` offers every one it finds. The package on PyPI doesn't include `plugin/`. Its tests are in `tests/test_plugin.py`, and `claude plugin validate plugin --strict` checks the plugin itself.

Work on a branch, and open a pull request against `main`. GitHub Actions is switched off here, so nothing runs on GitHub. Run the tests yourself, on macOS and on Linux, with the oldest and the newest Python that asink supports. Say in the pull request what you ran, and what you couldn't, such as Windows.

Before a release, `uv audit --locked` must find no known vulnerability in `uv.lock`. If it names a package, run `uv lock --upgrade-package <package>`, and open a separate pull request with the new `uv.lock`.

## Releasing

1. In the pull request, set the new `version` in `pyproject.toml` and `plugin/.claude-plugin/plugin.json`, and update the version in the pre-commit example in [docs/commands.md](docs/commands.md). In the README, have the `npx skills add` command name this release's tag, as in `npx skills add stevethetechguy/asink-cli#v1.2.3`. The tests fail if these disagree.
2. Merge the pull request.
3. Tag `main` and push the tag:

   ```sh
   git checkout main && git pull
   git tag v1.2.3
   git push origin v1.2.3
   ```
4. Once the plugin is in Anthropic's directory, publish the new version in its [developer portal](https://claude.ai/directory/manage).

Up to 1.1.0, a workflow then ran the tests, built the package and published it. With GitHub Actions off, a tag publishes nothing.

Versions follow [Semantic Versioning](https://semver.org). [docs/stability.md](docs/stability.md) says what every 1.x keeps, and what may change in any release.
