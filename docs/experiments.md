# Agent Lab experiment log

[Back to Agent Lab](../README.md) · [Offline contract checker](check_recurrence.py)

**Question.** Can a remote coordinator delegate a small Python task to a local model and tell whether the result is usable?

We tracked three outcomes separately. Did the call return an answer? Could Python import the original code? Did the function satisfy a contract defined before review? A missing answer has no functional score. A corrected candidate is a separate result.

## E01 and E02

Version 0.1.0 · two sequential MCP calls per run · 32,768-token context.

| Trial | Author → reviewer | Combined MCP time | Finding by inspection |
|---|---|---:|---|
| E01 | Qwen → GPT-OSS | 35.16 s | The reviewer reported missing handling of `None` even though the implementation covered it. |
| E02 | GPT-OSS → Qwen | 43.26 s | The reviewer suggested two incorrect expected results. |

The task concerned IDs repeated across pages. We changed review instructions as well as roles, and each reviewer saw a different implementation. These trials motivated a separate answer key. They cannot establish which reviewer is more accurate.

## E03 and E03b

Version 0.2.0 · same role, `python_engineer` · Qwen off and GPT-OSS medium.

A record is a mapping with an optional `id`. Return IDs seen on at least two distinct pages. Ignore missing and null IDs. Preserve zero, the empty string and the distinction between `1` and `"1"`. Both levels of iteration may be single-pass.

```python
pages = [[{"id": 7}, {"id": 7}, {"id": 0}], [{"id": 0}, {}]]
expected = {0}
```

| Trial | Model | Generated tokens | Wall time | Sampled peak MiB | Predicted cases by inspection |
|---|---|---:|---:|---:|---|
| E03 | GPT-OSS | 1,345 | 17.886 s | 13,207 | 0/9 |
| E03 | Qwen | 567 | 11.094 s | 7,485 | 1/9 |
| E03b | GPT-OSS | 3,072 | 36.530 s | 13,209 | No answer available |
| E03b | Qwen | 808 | 14.497 s | 7,487 | 9/9 |

Both initial proposals misread the input shape. E03b added an explicit nested signature and a structural example. Qwen handled the cases but annotated the result as `Set[Any]`. GPT-OSS reached its cap. Version 0.2.0 recorded a generic error, so the stop reason remains unknown.

## E03c and E03d

Version 0.2.1 · GPT-OSS 20B · 32,768 context · 6,144 generation cap · 401 input tokens · temperature 0 · seed 42 · one attempt.

| Trial | Transport | Effort | Tokens | Wall time | Peak MiB | Outcome |
|---|---|---|---:|---:|---:|---|
| E03c | MCP | medium | 6,144 | 69.385 s | 13,209 | `length`, reasoning present, no answer |
| E03d | CLI | low | 956 | 14.087 s | 13,209 | `stop`, answer present, import failed |

E03c confirmed truncation for that run. The backend supplied no separate reasoning token count. E03d returned `from typing import set as _set`, which raises `ImportError`. A manual repair removed that import and used `set[str | int]`. Keep the original failure in the scorecard.

### Replay

The recorded runs above used 0.2.1. The replay script expects a 0.3.1 server. In a separate shell, start from the current repository root, create a worktree at `v0.3.1`, and use the lockfile from that tag. The replay keeps its own environment and metrics.

```bash
git worktree add --detach ../agent-lab-replay v0.3.1
cd ../agent-lab-replay
export UV_PROJECT_ENVIRONMENT=.venv
export XDG_STATE_HOME="$(mktemp -d)"
uv sync --locked
```

Install `gpt-oss:20b` and start with an empty `ollama ps`. Run each trial separately from the replay worktree. Record any truncation reported as an error. These commands print proposals without running them.

The historical MCP subprocess needs the replay metrics directory passed explicitly. This wrapper changes only the process environment for this invocation. Compare the event ID printed by E03c with the ID from `stats` before attributing a result.

```bash
uv run --locked python - <<'PYTHON'
import asyncio, os
from functools import partial
import e03c

e03c.StdioServerParameters = partial(
    e03c.StdioServerParameters, env={"XDG_STATE_HOME": os.environ["XDG_STATE_HOME"]}
)
raise SystemExit(asyncio.run(e03c.main()))
PYTHON
uv run --locked python lab.py stats | tail -n 1
```

```bash
uv run --locked python -c 'import sys; from e03c import TASK; sys.stdout.write(TASK)' |
  uv run --locked python lab.py ask --role python_engineer --model oss \
    --reasoning low --ctx 32768 --max-tokens 6144
uv run --locked python lab.py stats | tail -n 1
```

The [task](../e03c.py) reconstructs E03b. Matching token counts cannot establish byte identity. E03c and E03d also changed transport. Repeat both efforts through the same interface before attributing the difference to reasoning alone.

### Check a reviewed implementation

The original Qwen E03b function and the **repaired** E03d function each passed 159,014 bounded checks in a follow-up evaluation. The checker below reconstructs that design. Historical model outputs are not bundled. To evaluate your own trusted function, import `check` from `docs.check_recurrence` and call `check(ids_in_multiple_pages)`. Inspect code before importing it.

Six possible records produce 43 pages of length zero through two. For each of 43³ ordered triples the oracle takes the union of pairwise ID intersections. It checks both mutable lists and one-shot iterators over read-only mappings. This covers a finite input domain. It cannot verify annotations, asymptotic cost or arbitrary page counts.

## E04

Version 0.3.0 · [hybrid smoke procedure](../README.md#connect-codex).

Sol coordinated a one-pass sum of even integers. The session reported triage, one local Qwen proposal and a separate review. The profiles requested Luna for triage and Sol for review. The individual remote model identities were not independently verified. Astra was outside the exercise.

Qwen generated 246 tokens in a call lasting 6.839 s, with a sampled peak of 7,485 MiB. The whole session took about 96 s. Inspection supported the expected behavior for empty input, negative evens and generators. Ruff reported UP035 and I001, and formatting needed work. The proposed function was never executed. This validates the handoff only.

## A05

These results were supplied by the user from a bounded data integrity task with ten independent synthetic scenarios. Agent Lab did not independently reproduce the evaluation.

The environment used an Intel Core i7-14700, an NVIDIA RTX 5060 Ti 16 GB, 64 GB DDR5, EndeavourOS and Ollama. All runs used a 32,768-token context, temperature 0, seed 42 and retries disabled. Generation budgets were 4,096 tokens for GPT-OSS Low, 6,144 for GPT-OSS Medium, 8,192 for GPT-OSS High and 4,096 for all other candidates.

| Model | Profile | tok/s | Correct flow | Full contract |
|---|---|---:|---:|---:|
| GPT-OSS Low | A | 95.91 | 9/10 | 4/10 |
| GPT-OSS Low | C | 95.93 | 7/10 | 2/10 |
| GPT-OSS Medium | A | 93.99 | 9/10 | 4/10 |
| GPT-OSS Medium | C | 93.43 | 1/10 | 1/10 |
| Qwen3-Coder 30B | A | 71.24 | 6/10 | 4/10 |
| Qwen3-Coder 30B | C | 69.80 | 4/10 | 2/10 |
| Devstral Q8 | A | 4.59 | 7/10 | 6/10 |
| Devstral Q8 | C | 4.65 | 6/10 | 3/10 |
| Qwen2.5 32B Q6 | A | 3.60 | 1/10 | 1/10 |
| Qwen2.5 32B Q6 | C | 3.56 | 1/10 | 1/10 |

Operational inference success means returning a final response. Import success is a separate check, followed by correct control flow and fulfillment of the full evaluated contract. The table reports generation speed and the two functional scores separately.

GPT-OSS High exhausted its 8,192-token budget in both profiles and returned no final response. These truncated runs have no functional score. The original Devstral Q8 proposal for profile A failed to import and is graded as a failure. The functional scores in that row were obtained after an intervention in the evaluation environment made `DJENClient` available.

The ten synthetic scenarios cover a single task. They do not represent the consumer project's full test suite. The results do not establish performance in other specialties or isolate the effects of architecture, quantization or parameter count. Remote token savings were not measured.

The resulting policy selects GPT-OSS Low for supervised, low-complexity Python work with independently verifiable results. No local model was approved for autonomous implementation of data-integrity-critical tasks.

## Measurement notes

- Linux, NVIDIA RTX 5060 Ti 16 GB, Ollama, `qwen3.5:9b-q4_K_M` and `gpt-oss:20b`. Each row describes one observation. Hardware, model builds and runtime versions can change results.
- `wall_s` includes checks, loading and unloading, excluding MCP transport. Earlier combined MCP times use a different boundary. `tokens_s` measures generation only.
- `gpu0_peak_mib` samples the whole device about twice per second. It may miss spikes. `vram_mib` is Ollama's reported allocation.
- No quota savings, production reliability or general model ranking can be inferred. A stronger comparison would fix the prompt and transport, repeat runs in randomized order and report import success, contract pass rate and end-to-end latency.
