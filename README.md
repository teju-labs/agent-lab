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
        O --> C["Qwen3-Coder 30B"]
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

The new default applies to CLI `ask` and MCP `delegate` calls that select `python_engineer` without a model override. The hybrid launcher still explicitly requests Qwen off for bounded Python work. The historical E03c script explicitly selects GPT-OSS medium with a 6,144-token cap and retries disabled.

To replay E03c or E03d, use a separate worktree at `v0.3.1` with that tag's lockfile. The setup and commands are in the [replay procedure](docs/experiments.md#replay).

Qwen3-Coder 30B is optional for `ask` and `delegate`. Install it with `ollama pull qwen3-coder:30b` to select it explicitly with `--model coder` or MCP `model="coder"` in any profile. A missing selected model produces an error without fallback. Coder has no configurable reasoning. Omit `--reasoning` or the MCP `reasoning` argument. It supports contexts of 8,192, 16,384, 32,768 and 65,536 tokens, with a default generation budget of 4,096 and a ceiling of 8,192. Agent Lab uses temperature 0 and seed 42.

`lab.py bench` runs `qwen`, `oss` and `coder` in that order. Install all three tags for the full run (`qwen3.5:9b-q4_K_M`, `gpt-oss:20b`, `qwen3-coder:30b`). Use `lab.py bench --model coder` to run coder alone. Supplying `--reasoning` to `bench` requires `--model`.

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

**Resource limits.** Agent Lab checks exclusive model residency, reported GPU residency and context before submitting the task and again after generation. Qwen 3.5 and GPT-OSS require full GPU residency. Qwen3-Coder supports hybrid CPU/GPU execution with positive reported GPU residency. The Agent Lab per-user lock cannot control other Ollama clients. Sampled device peaks include other processes. See [measurement notes](docs/experiments.md#measurement-notes) for interpretation.

---

**Teju Labs · Built with science.**
