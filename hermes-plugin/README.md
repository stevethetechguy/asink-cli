# asink's agents in Hermes

[Hermes](https://github.com/NousResearch/hermes-agent) can hand a task to a subagent, but it reads no files that say who that subagent is. This plugin adds that: the agents that [asink](https://github.com/stevethetechguy/asink-cli) writes, each with its own instructions and model.

It needs Hermes 1.1.2 or later, and asink 1.5.0 or later.

## Set it up

1. Install the plugin, and choose it for subagents:

   ```sh
   hermes plugins install stevethetechguy/asink-cli/hermes-plugin --enable
   hermes config set delegation.backend asink
   ```

   Hermes warns that the plugin isn't in its catalog, and so nobody there has reviewed it. It's one short file, [`__init__.py`](__init__.py), so read it first.

2. In your project, choose Hermes in `asink init`, and run `asink sync`.

3. Trust the project, in its folder:

   ```sh
   hermes skills trust
   ```

   Until then, its agents stay off, since anyone could have written them. This turns on the project's skills too, and lasts, so read what a later `git pull` brings. Hermes checks a project's skills for text that tries to mislead an AI. It doesn't check these agents. Your own agents, from `asink sync --global`, need no trust.

4. Start a new session, and ask it to use one of your agents, such as the reviewer.

After a change, start a new session to see a new agent. A changed one works at once.

## What it does

- **It reads** `.hermes/agents/` in your project, or the nearest one above the folder you're in, and `~/.hermes/agents/`. If both have an agent with the same name, the project's wins.
- **It lists the agents** in each new session's prompt, by name and description, and adds a field named `agent` to Hermes's `delegate_task` tool.
- **An agent's instructions** are added to Hermes's own for the subagent. Its model is the one in `agents.toml`, or the one in your delegation settings. For a model on your own computer, [give the server's name too](../docs/open-models.md#hermes).
- **It loads only files as asink writes them.** One with anything else at the top, such as `tools`, is left out, since that may be a limit, and the plugin can't keep one. Hermes says why when you ask for that agent, and in its log.
- **It changes no files,** and adds no commands or hooks.

Hermes uses one such plugin at a time. So with asink's, another one that chooses models for subagents is off. If you choose another one, turn asink's off with `hermes plugins disable asink`.

With `skills.project_discovery: false` in Hermes's settings, a project's agents are off, as its skills are.

If you use several Hermes profiles, set the plugin up in each. They all share `~/.hermes/agents/`.

## Update or remove it

```sh
hermes plugins update asink
```

Give its name: a plain `hermes plugins update` skips it. An update takes what's on asink's `main` branch, with no release in between.

To remove it, run both, or Hermes starts no subagents:

```sh
hermes config unset delegation.backend
hermes plugins remove asink
```
