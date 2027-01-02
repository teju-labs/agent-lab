# Agent Lab

**Hybrid LLM orchestration for one GPU.** Codex coordinates the work. A Python MCP server routes bounded tasks to local Ollama models and records what happened on each attempt.

[Português](README.pt-BR.md) · [Experiment log](docs/experiments.md) · [CI runs](https://github.com/teju-labs/agent-lab/actions/workflows/ci.yml) · [Apache 2.0](LICENSE)

In one coding trial, GPT-OSS used all 6,144 generation tokens without returning an answer. With lower reasoning effort it finished in 14 seconds. The code failed on import.

That failure shaped the workflow. Measure completion, check that the proposed code loads, then test its behavior against an independently defined contract. [See the paired runs and their limitations](docs/experiments.md#e03c-and-e03d).

## Architecture

```mermaid
flowchart TD
    H["Developer · scope and acceptance"] --> S
    subgraph remote["Codex CLI · remote models"]
        S["Sol · coordinator"] <-->|Contract| T["Luna · triage"]
        S <-->|Escalation| A["Astra · architecture"]
        S <-->|Separate review| R["Sol · reviewer"]
    end
    S <-->|MCP over stdio| M
    subgraph local["Local machine"]
        M["lab_status · delegate"] --> P["Role, budget and GPU checks"]
        P --> O["Ollama · one model at a time"]
        O --> Q["Qwen 3.5 9B"]
        O --> G["GPT-OSS 20B"]
        O --> C["Qwen3.6 27B"]
        M -.-> L["Local JSONL metrics"]
    end
    S --> V["Review proposal and run authorized checks"]
    V --> H
    classDef lead fill:#124631,color:#FFF8E7,stroke:#24CE79
    classDef worker fill:#0B100E,color:#FFF8E7,stroke:#24CE79
    classDef human fill:#FFBA32,color:#0B100E,stroke:#0B100E
    class S,M lead
    class Q,G,C worker
    class H human
```

The diagram shows the intended [team protocol](team.py). Routing between Codex agents depends on instructions and account access. A separate reviewer can still share the coordinator's blind spots. The MCP server gives local specialists text only. They have no repository or shell tools. Generated code requires review before execution.

## Try it without a GPU

Linux, Python 3.11+ and [uv](https://docs.astral.sh/uv/) are enough to run the offline suite. The first sync downloads dependencies. Tests use simulated inference and exercise the MCP stdio transport.

```bash
git clone https://github.com/teju-labs/agent-lab.git
cd agent-lab
uv sync --locked
uv run --locked python -m unittest discover -s tests -v
```

## Static quality checks

```bash
uv sync --locked
uv run --locked ruff check .
uv run --locked ruff format --check .
```

## Run a local task

Start [Ollama](https://ollama.com/) on `127.0.0.1:11434`. Pull the model you plan to use. Check `ollama ps` for other workloads before starting.

```bash
ollama pull gpt-oss:20b
uv run --locked python lab.py doctor
echo 'Write sum_even(xs: Iterable[int]) -> int in one pass. Include negative even numbers.' |
  uv run --locked python lab.py ask --role python_engineer
uv run --locked python lab.py stats
```

Read `proposal` in the command output. Match its `id` to the metrics record. An `ok` result means a response arrived. Correctness needs a separate check.

| Defaults in [profiles.toml](profiles.toml) | Local model | Reasoning | Token cap |
|---|---|---|---:|
| Python | GPT-OSS 20B | low | 4,096 |
| Automation, code review | Qwen 3.5 9B | off | 3,072 |
| SQL, testing, debugging, research, data science | GPT-OSS 20B | medium | 6,144 |
| Statistics | GPT-OSS 20B | high | 8,192 |

Use the `python_engineer` default for supervised, low-complexity Python tasks with independently verifiable results. No local model was approved for autonomous implementation of data-integrity-critical tasks. The statistics and data science roles still need domain evaluations. [See the A05 evidence and its limits](docs/experiments.md#a05). To override the Python route, use `--model qwen`, for example. The default context is 32,768 tokens. Reasoning counts toward the generation cap. Retries are off by default. `--retry-on-length` permits one larger attempt when the budget allows it.

CLI `ask` and MCP `delegate` with `python_engineer` use GPT-OSS Low when the caller omits a model. The hybrid launcher and its smoke task explicitly select `python_engineer qwen36 off` with a 4,096-token default. The launcher permits up to two local proposals per task, one at a time, with retries disabled. A second supervised proposal can use `oss low`. Sol coordinates review and validation, and the developer authorizes integration.

| Alias | Ollama tag | Reasoning and default budgets by level |
|---|---|---|
| `qwen` | `qwen3.5:9b-q4_K_M` | `off` 3,072, `on` 6,144 |
| `oss` | `gpt-oss:20b` | `low` 4,096, `medium` 6,144, `high` 8,192 |
| `qwen36` | `qwen3.6:27b-q4_K_M` | `off` 4,096, `on` 8,192 |

Use `--model qwen36 --reasoning off` with `ask` or `model="qwen36", reasoning="off"` with `delegate`. All profiles default to OFF when explicitly selecting `qwen36` without a level. OFF and ON send the booleans `think=false` and `think=true`. An explicit alias and reasoning level override the profile. Agent Lab reports an invalid alias or a missing installed model and does not substitute another model. MCP callers must send integers for `context` and `max_tokens` and a boolean for `retry_on_length`. Omit `max_tokens` or send `null` to use the default budget. Clients that relied on automatic coercion must send the corresponding JSON types.

Contexts are 8,192, 16,384, 32,768 and 65,536 tokens. Generation accepts an explicit budget from 1 to 8,192 tokens subject to the task limit of `min(context - max_tokens - 1024, 32000)` UTF-8 bytes. Qwen3.6 ON with its default budget cannot fit in an 8,192-token context. Select a larger context or an explicit compatible generation budget. Temperature is 0 and seed is 42.

`lab.py bench` runs `qwen`, `oss` and `qwen36` in that order. Install all three tags for a complete run. The bench reports missing candidates, runs the available candidates and exits with status 1 if any candidate fails. `lab.py bench --model qwen36 --reasoning off` selects just that model. Supplying `--reasoning` to `bench` requires `--model`.

Qwen3.6 OFF is a provisional operational choice informed by E04 on one ARGOS task family under specific protocols. Those results establish neither general superiority nor calibrated competence. AL08, AL09 and AL10 will revisit the choice. ON remains an explicit option given the truncations observed in E04.

The `coder` alias has been retired. `stats` still displays historical `qwen3-coder:30b` records. To reproduce an experiment that depends on `coder`, use its matching historical source, lockfile and local artifacts in an isolated checkout. The pre-refresh PR #9 merge `292fefe7b05764816ef71ce71993b9687e002e7d` still contains the old registry. Match the base to the recorded experiment before replay. E03c and E03d use the separate `v0.3.1` worktree and its lockfile as described in the [replay procedure](docs/experiments.md#replay).

## Connect Codex

For the MCP tools alone, run `bash codex-lab` after syncing. For the team workflow, authenticate Codex CLI, check the model IDs in [team.py](team.py) and choose a Git repository you control. Run these commands from Agent Lab.

```bash
project="$(mktemp -d)"
git init -q "$project"
uv run --locked python team.py install "$project"
uv run --locked python team.py check "$project"
uv run --locked python team.py smoke "$project"
```

`install` writes three profiles under `.codex/agents/` in the target project. It preserves unrelated profiles and refuses conflicting files. `check` verifies local files. `smoke` opens a read-only Codex session with a synthetic task. Verify the actual delegations in Codex and correlate the local call ID with `stats`. Use `team.py start` for a regular session.

**Privacy and cost.** Hybrid sessions send proposals back to the remote coordinator and consume Codex quota. Keep sensitive inputs out of the workflow. For local-only inference use `lab.py ask` directly. The metrics log excludes prompts, responses and reasoning text. It retains metadata under `$XDG_STATE_HOME/agent-lab/metrics.jsonl` (default `~/.local/state/agent-lab/metrics.jsonl`) without automatic rotation.

**Resource limits.** Agent Lab checks exclusive model residency, reported GPU residency and context before submitting the task and again after generation. Qwen 3.5 and GPT-OSS require full GPU residency. Qwen3.6 supports hybrid CPU/GPU execution with positive reported GPU residency. The Agent Lab per-user lock cannot control other Ollama clients. Sampled device peaks include other processes. See [measurement notes](docs/experiments.md#measurement-notes) for interpretation.

**Timeouts.** The Ollama client allows 3 s to connect. The normal HTTP read timeout is 180 s, including status, preload and unload and Qwen3.5 or GPT-OSS chat. Qwen3.6 chat uses 480 s in OFF up to 4,096 generation tokens and 900 s in ON or when an override or retry raises OFF above 4,096. Chat uses `stream=false`, so prompt processing and generation can both contribute to the wait for the response. The Codex launchers configure a 1,020 s external timeout for the whole MCP tool call. Preload, checks, unload and any retry all consume that time. Two full 900 s attempts cannot fit. An accumulated execution budget is future work.

A failure in the preload request can leave model residency uncertain. Automatic recovery for that failure is deferred to AL06/AL07. After confirmed preload, the existing execution path attempts to unload its own model on success or failure.

---

**Teju Labs · Built with science.**
