# Open models

The two models that OpenCode hosts for free are [tested](#results), and the others aren't. Checked on 2026-12-28. **(T)** is tested, **(S)** read in the source, **(D)** from the docs or the model's page.

A model runs inside a tool, so **asink needs no code for one.** `model = { opencode = "ollama/gpt-oss:20b" }` is enough, and OpenCode does the rest. People need an example to copy, and each model that asink names in public needs a real run first.

## What to add to the user page

[docs/open-models.md](../open-models.md) gets this section, and a row in its table for OpenCode, with OpenCode's release.

> ## OpenCode
>
> In `~/.config/opencode/opencode.json`:
>
> ```json
> {
>   "model": "ollama/qwen3-coder",
>   "provider": {
>     "ollama": {
>       "npm": "@ai-sdk/openai-compatible",
>       "name": "Ollama",
>       "options": { "baseURL": "http://localhost:11434/v1" },
>       "models": { "qwen3-coder": {}, "gpt-oss:20b": {} }
>     }
>   }
> }
> ```
>
> It needs no key. To give one agent its own model, name it as OpenCode does, with the provider first:
>
> ```toml
> [agents.helper]
> description = "Does small jobs"
> model = { opencode = "ollama/gpt-oss:20b" }
> instructions = "..."
> ```
>
> For a model that someone else runs, type `/connect` in OpenCode, choose the provider, then name the model the same way, such as `nvidia/z-ai/glm-5.3-flash`. Your code and prompts go to that provider.

**That example is tested** in OpenCode 1.19.6 and 2.6.7, with only the port changed: the session ran on the first model, and the agent on its own (T). OpenCode 2 also finds Ollama's models by itself (D), but this form works in both.

One test, `test_the_examples_for_open_models_can_be_read`, lists the page's examples, so it changes with the page.

For Qwen Code, the page has a shorter section, written for its release: `OPENAI_BASE_URL`, `OPENAI_API_KEY` and `OPENAI_MODEL` reached the stand-in (T). Kilo Code takes OpenCode's settings, in `kilo.json` (T). Pi's `models.json` reached the stand-in too (T).

## Which models to name

Six, with the cheapest real test of each. By OpenCode's list of models or Ollama's, all six can call tools (D). Sizes are Ollama's downloads.

| Model | Licence | Cheapest real test | Download | Account |
|---|---|---|---|---|
| **NVIDIA Nemotron** 3.5 Lightning, 30B | OpenMDW 1.1 | OpenCode's free `opencode/nemotron-3.5-lightning-free` | none | none (S) |
| **DeepSeek** V4.1 Flash | MIT | OpenCode's free `opencode/deepseek-v4.1-flash-free` | none | none (S) |
| **Qwen** 3.5, 9B | Apache-2.0 | Ollama, `qwen3.5:9b` | 6.6 GB | none |
| **gpt-oss**, 20B | Apache-2.0 | Ollama, `gpt-oss:20b` | 14 GB | none |
| **GLM** 5.3 Flash | MIT | NVIDIA's API, `z-ai/glm-5.3-flash` | none | free, at build.nvidia.com (D) |
| **Kimi** K3.1 Pro | Its own | NVIDIA's API, `moonshotai/kimi-k3.1-pro` | none | the same one |

- **The free models in OpenCode are "for a limited time"** (D). The free Nemotron is there to collect feedback and improve the model. So test in an empty folder, with nothing private.
- **DeepSeek and Kimi are hosted only,** in practice: DeepSeek V4.1 Flash is a 511 GB download, and Ollama has Kimi K3 only in its cloud.
- **Local, if someone asks:** Nemotron 3.5 Lightning is 19 GB, Qwen 3.8 27B is 18 GB, and GLM 4.7 Flash is 19 GB. For coding, plan for more memory than the download, since the context needs some too.
- **Kimi's licence has conditions** for large companies, so call these "open models", or "open-weight", not "open source". The tools are open source.
- **Smaller ones** such as Nemotron 3 Nano 4B, at 2.8 GB, are cheap to run, but may not call tools well enough to stand behind.

## The test for one model

The same for each, in a new, empty folder. It proves that asink's own copy runs, on that model, and can use a tool:

1. `asink init --tools opencode`, then add an agent `finder` with the model, and the instructions "Read the file you're asked about, and answer with its exact words." Run `asink sync`.
2. Put a random word in `word.txt`.
3. `opencode run "Ask the finder agent what word.txt says."`
4. **It passes if** the answer has the word, and OpenCode's record shows that `finder` read the file, on that model. Without that check, the main AI may have read it itself. The record is `opencode export <id>` in OpenCode 1, and `opencode session export` in 2, for the session and the one it started.
5. Three passes out of three. Fewer, and the model isn't named.

For DeepSeek and Nemotron, use the same model for the session, so nothing else is needed. Repeat one of them in the other version of OpenCode. When Qwen Code's release comes, repeat it there with Qwen.

**Order:** the two free ones first, then Qwen, then gpt-oss. GLM and Kimi only once there's an NVIDIA account.

## Results

On 2026-12-28, on macOS, with the copies that asink writes for 1.3.0. Each number is how many runs passed.

| Main AI | The agent's model | OpenCode 1.19.6 | OpenCode 2.6.7 |
|---|---|---|---|
| DeepSeek V4.1 Flash | The same | 3 of 3 | 3 of 3 |
| DeepSeek V4.1 Flash | Nemotron 3.5 Lightning | 2 of 3 | 3 of 3 |
| Nemotron 3.5 Lightning | The same | 0 of 3 | 2 of 3 |
| Nemotron 3.5 Lightning | The same, asked with `@finder` | 0 of 3 | 0 of 3 |

- **Nemotron as the main AI** mostly read the file itself, or asked OpenCode's own `explore`. The answer was right, but asink's agent had no part in it.
- **Two runs in OpenCode 1 never answered,** one in the second row and one in the third. The first start in a new home folder also got stuck more than once, on a very busy computer, so each run there was warmed up first.
- **GLM 5.3 Flash** is in OpenCode 1's list of free models too, but gave a server error three times out of three.

So DeepSeek can be named for both versions, and Nemotron only as an agent's model in OpenCode 2.

## What can be said, and when

| Say | Once |
|---|---|
| "asink now writes your agents for OpenCode" | It's released, and one model passed there |
| "asink now writes your agents for Qwen Code, with their limits" | The same, in Qwen Code, with a limited agent |
| "Tested with Nemotron, DeepSeek, Qwen and gpt-oss in OpenCode" | Each one named passed. Leave out the others. |
| "Runs on your own computer" | Qwen or gpt-oss passed locally |
| "Use any model your tool can use. asink doesn't choose it." | Now. It's how asink works. |

**Don't say:**
- "asink supports" or "runs" a model. The tool runs it, and asink writes the agent.
- "Works with every open model." Some can't call tools.
- "Limits work everywhere." OpenCode takes only agents without them at first.
- "Works with NVIDIA's agents", or NemoClaw. Only the model was tested.
- "Private" or "free", for a hosted model.

**Say the versions and the date** next to the claim, as asink's docs do.
