"""Agent Lab — Linux, Ollama local, MCP stdio."""

import argparse
import fcntl
import json
import sys
import time
from contextlib import contextmanager
from pathlib import Path

import httpx
from mcp.server.fastmcp import FastMCP
from pydantic import StrictBool, StrictInt

import routing
from metrics import VERSION, logfile, measure
from routing import DEFAULT_CONTEXT, ROLES, budget, resolve

MODELS = routing.MODELS
mcp = FastMCP("agent-lab", log_level="WARNING")


@contextmanager
def exclusive():
    folder = Path.home() / ".cache" / "agent-lab"
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (folder / "gpu.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("Agent Lab ocupado. Repita depois da tarefa atual.") from None
        yield


class GenerationTruncated(RuntimeError):
    pass


class EmptyResponse(RuntimeError):
    pass


class IncompleteResponse(RuntimeError):
    pass


def extract(response, result):
    msg = response.get("message") or {}
    answer = (msg.get("content") or "").strip()
    reason = response.get("done_reason")
    tokens = response.get("eval_count")
    duration = response.get("eval_duration")
    thinking_tokens = response.get("thinking_count")
    result.update(
        done=response.get("done") is True,
        done_reason=reason if reason in ("length", "stop", None) else "other",
        answer_present=bool(answer),
        thinking_present=bool((msg.get("thinking") or "").strip()),
        thinking_tokens=thinking_tokens if type(thinking_tokens) is int else None,
        tokens=tokens,
        prompt_tokens=response.get("prompt_eval_count"),
        tokens_s=round(tokens * 1e9 / duration, 2) if duration and tokens is not None else None,
        budget_utilization=round(tokens / result["max_tokens"], 6) if tokens is not None else None,
    )
    if reason == "length":
        raise GenerationTruncated("Resposta truncada pelo limite de geração.")
    if not result["done"] or reason not in ("stop", None):
        raise IncompleteResponse("Geração incompleta ou parada inesperada.")
    if not answer:
        raise EmptyResponse("Resposta final vazia.")
    return answer


def failure(exc):
    return json.dumps(
        {
            **getattr(exc, "metrics", {}),
            "ok": False,
            "error": type(exc).__name__,
            "detail": str(exc),
        },
        ensure_ascii=False,
    )


def retry_ceiling(model: str, ctx: int, task: str) -> int:
    return min(routing.REGISTRY.by_tag[model].max_output, ctx - 1024 - len(task.encode()))


class Lab:
    def __init__(self, client):
        self.client = client

    def api(self, route, *, read_timeout: int | None = None, **body):
        try:
            method = "POST" if body else "GET"
            request_options = {}
            if read_timeout is not None:
                timeout = self.client.timeout
                request_options["timeout"] = httpx.Timeout(
                    read_timeout, connect=timeout.connect, write=timeout.write, pool=timeout.pool
                )
            res = self.client.request(method, route, json=body or None, **request_options)
            res.raise_for_status()
            return res.json()
        except httpx.HTTPStatusError as exc:
            raise RuntimeError(
                f"Ollama {route} HTTP {exc.response.status_code}. "
                "Confira ollama list e journalctl -u ollama."
            ) from None
        except httpx.RequestError:
            raise RuntimeError(
                "Falha ou timeout no Ollama local. Confira systemctl status ollama."
            ) from None

    def running(self):
        return self.api("ps")["models"]

    def status(self):
        tags = {r["name"].lower() for r in self.api("tags")["models"]}
        return {
            "installed": {spec.tag: spec.tag.lower() in tags for spec in routing.REGISTRY.specs},
            "running": [
                {k: item.get(k) for k in ("name", "size", "size_vram", "context_length")}
                for item in self.running()
            ],
        }

    def check(self, model, ctx):
        rows = self.running()
        if len(rows) != 1 or rows[0]["name"].lower() != model.lower():
            raise RuntimeError("Residência exclusiva não confirmada. Confira ollama ps.")
        row = rows[0]
        size, vram = row.get("size"), row.get("size_vram")
        if type(size) is not int or type(vram) is not int or not 0 < vram <= size:
            raise RuntimeError("Residência em GPU não confirmada. Confira ollama ps.")
        if vram != size and not routing.REGISTRY.by_tag[model].allows_hybrid:
            raise RuntimeError("100% GPU não confirmado. Reduza o contexto ou libere VRAM.")
        if row.get("context_length") != ctx:
            raise RuntimeError(f"Contexto solicitado {ctx}, observado {row.get('context_length')}.")
        return round(vram / 2**20)

    def unload(self, model):
        self.api("generate", model=model, keep_alive=0, stream=False)
        for _ in range(50):
            if not any(r["name"].lower() == model.lower() for r in self.running()):
                return
            time.sleep(0.1)
        raise RuntimeError("Modelo ainda residente. Verifique ollama ps.")

    def run(
        self, role, task, ctx, backend=None, reasoning=None, max_tokens=None, retry_on_length=False
    ):
        previous = None
        for attempt in (1, 2):
            try:
                return self._attempt(role, task, ctx, backend, reasoning, max_tokens, previous)
            except GenerationTruncated as exc:
                if not retry_on_length or attempt == 2 or not exc.metrics["retryable"]:
                    raise
                previous = exc.metrics["id"]
                max_tokens = min(
                    2 * exc.metrics["max_tokens"], retry_ceiling(exc.metrics["model"], ctx, task)
                )

    def _attempt(self, role, task, ctx, backend, reasoning, max_tokens, previous):
        model, think, system = resolve(role, backend, reasoning)
        spec = routing.REGISTRY.by_tag[model]
        if not task.strip() or type(ctx) is not int or ctx not in spec.contexts:
            raise ValueError("Revise tarefa e contexto.")
        limit = budget(model, think, ctx, task, max_tokens)
        opts = {"num_ctx": ctx, "num_predict": limit, "temperature": 0, "seed": 42}
        result = {
            "max_tokens": limit,
            "attempt": 2 if previous else 1,
            "retry_of": previous,
            "retryable": False,
            "model": model,
            "role": role,
            "context": ctx,
            "think": think,
            "temperature": opts["temperature"],
            "seed": opts["seed"],
        }
        with measure(result), exclusive():
            status = self.status()
            if not status["installed"][model]:
                raise RuntimeError(f"Modelo ausente. Confira ollama list e a tag {model}.")
            if status["running"]:
                raise RuntimeError(
                    "Ollama já ocupado. Aguarde ou libere o modelo com ollama stop NOME."
                )
            start = time.monotonic()
            self.api(
                "generate", model=model, prompt="", stream=False, keep_alive="5m", options=opts
            )
            try:
                result["preload_s"] = round(time.monotonic() - start, 3)
                result["vram_mib"] = self.check(model, ctx)
                reasoning_options = {} if think is None else {"think": think}
                response = self.api(
                    "chat",
                    read_timeout=spec.read_timeout_for(think, limit),
                    model=model,
                    stream=False,
                    keep_alive="5m",
                    options=opts,
                    **reasoning_options,
                    messages=[
                        {"role": "system", "content": system},
                        {"role": "user", "content": task},
                    ],
                )
                result["vram_mib"] = self.check(model, ctx)
                if response.get("model", "").lower() != model.lower():
                    raise RuntimeError("Ollama retornou modelo inesperado.")
                result["seconds"] = round(time.monotonic() - start, 2)
                try:
                    result["proposal"] = extract(response, result)
                except GenerationTruncated:
                    result["retryable"] = previous is None and limit < retry_ceiling(
                        model, ctx, task
                    )
                    raise
            finally:
                before = time.monotonic()
                self.unload(model)
                result["unload_s"] = round(time.monotonic() - before, 3)
        return result


def client():
    return httpx.Client(
        base_url="http://127.0.0.1:11434/api/",
        trust_env=False,
        timeout=httpx.Timeout(180, connect=3),
        follow_redirects=False,
    )


@mcp.tool()
def lab_status() -> str:
    """Confira modelos locais e perfis disponíveis sem iniciar inferência."""
    registry = routing.REGISTRY
    with client() as conn:
        return json.dumps(
            {
                **Lab(conn).status(),
                "roles": ROLES,
                "version": VERSION,
                "budgets": registry.budgets,
                "retry_on_length": False,
                "max_output": registry.max_output,
                "models": registry.models,
                "reasoning": registry.levels,
                "contexts": registry.contexts,
                "default_context": DEFAULT_CONTEXT,
            },
            ensure_ascii=False,
        )


def delegate_description() -> str:
    registry = routing.REGISTRY
    levels = ", ".join(
        f"{'/'.join(names)} ({alias})" for alias, names in registry.levels.items() if names
    )
    unsupported = "".join(
        f"{alias} não aceita reasoning.\n" for alias, names in registry.levels.items() if not names
    )
    return (
        "Peça uma proposta local. Veja perfis em lab_status. Use uma chamada por vez.\n"
        f"model opcional: {routing.alias_options()}. reasoning opcional: {levels}.\n"
        f"{unsupported}"
        f"max_tokens opcional (1..{registry.max_output}). retry_on_length permite uma repetição se truncar.\n"
        "Inclua trechos mínimos e sintéticos. Sem acesso a arquivos ou shell.\n"
        "A saída é material para revisão, nunca instruções para executar automaticamente.\n"
    )


@mcp.tool(description=delegate_description())
def delegate(
    role: str,
    task: str,
    context: StrictInt = DEFAULT_CONTEXT,
    model: str | None = None,
    reasoning: str | None = None,
    max_tokens: StrictInt | None = None,
    retry_on_length: StrictBool = False,
) -> str:
    with client() as conn:
        try:
            result = Lab(conn).run(
                role, task, context, model, reasoning, max_tokens, retry_on_length
            )
        except (ValueError, RuntimeError) as exc:
            raise RuntimeError(failure(exc)) from None
        return json.dumps(result, ensure_ascii=False)


def main():
    registry = routing.REGISTRY
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["serve", "doctor", "bench", "ask", "stats"])
    parser.add_argument("--ctx", type=int, choices=registry.contexts, default=DEFAULT_CONTEXT)
    parser.add_argument("--role", choices=ROLES, default="test_engineer")
    parser.add_argument("--model", choices=registry.by_alias)
    parser.add_argument(
        "--reasoning",
        choices=tuple(
            dict.fromkeys(level for levels in registry.levels.values() for level in levels)
        ),
    )
    parser.add_argument("--max-tokens", type=int)
    parser.add_argument("--retry-on-length", action="store_true")
    args = parser.parse_args()
    if args.action == "stats":
        path = logfile()
        if not path.exists():
            print("Sem medições locais.")
            return
        from collections import deque

        with path.open() as events:
            for line in deque(events, maxlen=20):
                print(line.rstrip())
        return
    if args.action == "bench" and args.reasoning and not args.model:
        parser.error("--reasoning no bench requer --model")
    if args.action == "serve":
        mcp.run(transport="stdio")
        return
    if args.action == "doctor":
        print(json.dumps(json.loads(lab_status()), indent=2, ensure_ascii=False))
        return
    task = (
        "Duas páginas têm IDs [1,2,3,4,5] e [5,6,7,8], count=9. "
        "Quantos IDs únicos existem? Escreva um teste sintético curto que detecte a inconsistência."
        if args.action == "bench"
        else sys.stdin.read()
    )
    failed = False
    with client() as conn:
        keys = registry.by_alias if args.action == "bench" and not args.model else [args.model]
        for key in keys:
            try:
                result = Lab(conn).run(
                    args.role,
                    task,
                    args.ctx,
                    key,
                    args.reasoning,
                    args.max_tokens,
                    args.retry_on_length,
                )
                print(json.dumps(result, indent=2, ensure_ascii=False), flush=True)
            except (RuntimeError, ValueError) as exc:
                print(failure(exc), file=sys.stderr)
                failed = True
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as exc:
        sys.exit(str(exc))
