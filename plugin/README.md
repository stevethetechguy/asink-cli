# asink

A skill that tells your AI tool when [asink](https://github.com/stevethetechguy/asink-cli) can help, and how to set it up. asink keeps a project's agents in one file, and writes the copies for Claude Code, Codex, Gemini CLI, Grok Build, Antigravity, OpenCode, Qwen Code, Kilo Code, Pi, oh-my-pi, Goose and Hermes.

Ask for what you want, such as:

- "Use the same subagents in Claude Code and Codex."
- "Convert my `.claude/agents` files so Gemini CLI has them too."
- "Our agents have drifted apart between tools. Keep them in sync."

## What it does

It's one file of instructions, [SKILL.md](https://github.com/stevethetechguy/asink-cli/blob/main/plugin/skills/asink/SKILL.md). It has no hooks, no MCP servers and no code. It collects nothing and sends nothing.

By its instructions, your AI tool asks you before it:

- installs or upgrades asink from PyPI, with uv or pipx
- runs `asink init`, which adds a hook that runs `asink sync` to each tool's settings in the project, but not to those of OpenCode, Kilo Code, Pi, oh-my-pi, Goose and Hermes
- changes anything for every project, such as adding an MCP server
- changes an agent in a package's folder, which can be another project of yours

Some things it leaves to you: importing agents you already have, adding and updating packages, approving hooks, and trusting a project or its hooks in a tool.

## If something's wrong

Run `asink check` in the project. It changes nothing, and says what's wrong and what to do. The rest is in [asink's docs](https://github.com/stevethetechguy/asink-cli#docs). Report a problem in [its issues](https://github.com/stevethetechguy/asink-cli/issues), or a security problem [privately](https://github.com/stevethetechguy/asink-cli/blob/main/SECURITY.md).

## License

The plugin is [MIT](https://github.com/stevethetechguy/asink-cli/blob/main/LICENSE), but the asink name and logo, including the plugin's icon, aren't covered by it.
