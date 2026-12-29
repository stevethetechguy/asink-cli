# Using open models

[README](../README.md) · [Install](install.md) · [Agents](agents.md) · [Import](import.md) · [Packages](packages.md) · **Open models** · [Every project](global.md) · [Skills](skills.md) · [MCP servers](mcp-servers.md) · [Hooks](hooks.md) · [Permissions](permissions.md) · [Files](files.md) · [Commands](commands.md) · [Stability](stability.md)

You can run asink's agents on a model on your own computer, with a server such as [Ollama](https://ollama.com). You set this up in each AI tool, not in asink.

| Tool | Works with Ollama |
|---|---|
| Claude Code, Codex, Grok Build, OpenCode, Qwen Code, Kilo Code, Pi, oh-my-pi, Goose, Hermes | Yes, as below |
| Gemini CLI, Antigravity | Their docs show no setting for it. Both can use another address, but only for a server that speaks Gemini's API, which Ollama doesn't. |

## Before you start

1. Install Ollama, and download a model that can use tools.
2. Give it a context of at least 64,000 tokens, as Ollama advises for coding. The default can be as low as 4,000. More context needs more memory. [Ollama's guide](https://docs.ollama.com/context-length) shows how.

In the examples, replace the model's name with one that `ollama list` shows. If you already have the settings file, add these lines to it. If the server is on another computer, use `https`, since your code and prompts go to it.

This changes the model only. The tool may still contact its maker.

## Claude Code

In `~/.claude/settings.json`:

```json
{
  "model": "qwen3-coder",
  "env": {
    "ANTHROPIC_BASE_URL": "http://localhost:11434",
    "ANTHROPIC_AUTH_TOKEN": "ollama",
    "ANTHROPIC_API_KEY": "",
    "CLAUDE_CODE_MAX_CONTEXT_TOKENS": "65536",
    "ANTHROPIC_DEFAULT_OPUS_MODEL": "qwen3-coder",
    "ANTHROPIC_DEFAULT_SONNET_MODEL": "qwen3-coder",
    "ANTHROPIC_DEFAULT_HAIKU_MODEL": "qwen3-coder"
  }
}
```

The token can be any word, but Claude Code won't start without one. Don't use a real key. The last three lines are for agents that ask for `opus`, `sonnet` or `haiku`.

This changes every project. To go back, remove these lines.

## Codex

In `~/.codex/config.toml`, above any `[section]`:

```toml
model = "gpt-oss:20b"
model_provider = "ollama"
model_context_window = 65536
```

Codex may warn that it doesn't know the model. It still runs. It needs no key.

## Grok Build

In `~/.grok/config.toml`:

```toml
[models]
default = "local"

[model.local]
model = "qwen3-coder"
base_url = "http://localhost:11434/v1"
api_backend = "chat_completions"
context_window = 65536
```

It needs no key.

## OpenCode

In `~/.config/opencode/opencode.json`:

```json
{
  "model": "ollama/qwen3-coder",
  "provider": {
    "ollama": {
      "npm": "@ai-sdk/openai-compatible",
      "name": "Ollama",
      "options": { "baseURL": "http://localhost:11434/v1" },
      "models": { "qwen3-coder": {}, "gpt-oss:20b": {} }
    }
  }
}
```

It needs no key. To give one agent its own model, name it as OpenCode does, with the provider first:

```toml
[agents.helper]
description = "Does small jobs"
model = { opencode = "ollama/gpt-oss:20b" }
instructions = "..."
```

For a model that someone else runs, type `/connect` in OpenCode, choose the provider, then name the model the same way, such as `nvidia/z-ai/glm-5.3-flash`. Your code and prompts go to that provider.

## Qwen Code

Set these three variables, then start it in the same terminal:

```sh
export OPENAI_BASE_URL=http://localhost:11434/v1
export OPENAI_API_KEY=none
export OPENAI_MODEL=qwen3-coder
```

It won't start without a key, but any word will do. An agent's own model is one from the same server, such as `model = { qwen-code = "qwen3-coder:30b" }`.

## Kilo Code

It takes the same settings as [OpenCode](#opencode), in `~/.config/kilo/kilo.json`. An agent's own model has the provider first too, as in `model = { kilo-code = "ollama/gpt-oss:20b" }`.

## Pi

In `~/.pi/agent/models.json`:

```json
{
  "providers": {
    "ollama": {
      "baseUrl": "http://localhost:11434/v1",
      "api": "openai-completions",
      "apiKey": "ollama",
      "models": [{ "id": "qwen3-coder" }, { "id": "gpt-oss:20b" }]
    }
  }
}
```

Then choose the model with `/model`. The key can be any word. An agent's own model has the provider first, as in `model = { pi = "ollama/gpt-oss:20b" }`.

## oh-my-pi

In `~/.omp/agent/models.yml`:

```yaml
providers:
  ollama:
    baseUrl: http://localhost:11434/v1
    api: openai-completions
    auth: none
    models:
      - id: qwen3-coder
      - id: gpt-oss:20b
```

Then choose the model with `/model`. An agent's own model has the provider first, as in `model = { oh-my-pi = "ollama/gpt-oss:20b" }`.

## Goose

In `~/.config/goose/config.yaml`:

```yaml
GOOSE_PROVIDER: ollama
GOOSE_MODEL: qwen3-coder
```

An agent's own model is one from the same server, with no provider in front, such as `model = { goose = "gpt-oss:20b" }`.

## Hermes

In `~/.hermes/config.yaml`:

```yaml
model:
  provider: custom:ollama
  default: qwen3-coder
  context_length: 64000
providers:
  ollama:
    api: http://localhost:11434/v1
```

An agent's own model starts with the server's name, as in `model = { hermes = "custom:ollama:gpt-oss:20b" }`. Don't leave that out: Hermes takes `qwen:7b` alone for a model of Alibaba's, and with a key for it set, your code and prompts would go there. They also go to another provider if you name one in `delegation.fallback_providers` and your server doesn't answer.

## Your agents

Run `asink sync` as usual. An agent with no `model` uses the model you set above. To give one agent its own:

```toml
[agents.helper]
description = "Does small jobs"
model = { claude-code = "qwen3-coder", codex = "gpt-oss:20b" }
instructions = "..."
```

asink doesn't check that the model exists. If it doesn't, the tool says so when the agent starts.

An agent's limits stay the same, because the tool enforces them, not the model. A small model may follow instructions less well, and be easier to mislead.

---

Connection settings checked on 2026-12-25 with Claude Code 2.1.358, Codex 0.180.0 and Grok 2.0.25, and on 2026-12-28 with OpenCode 1.19.6 and 2.6.7, Qwen Code 0.33.1, Kilo Code 7.11.3, Pi 1.12.0, oh-my-pi 19.8.15 and Goose 1.64.0, and on 2026-12-29 with Hermes 1.1.2, against a stand-in for Ollama's API. No model was run in Ollama itself.

On 2026-12-28, agents that asink wrote also ran on two real open models that OpenCode hosts, and read a file there: DeepSeek V4.1 Flash in both versions, and NVIDIA's Nemotron 3.5 Lightning in 2.6.7, with DeepSeek as the main AI. As the main AI, Nemotron often did the work itself instead of asking the agent.
