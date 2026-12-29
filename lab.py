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

from metrics import logfile, measure
from routing import CONTEXTS, DEFAULT_CONTEXT, LEVELS, MODELS, ROLES, resolve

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


class Lab:
    def __init__(self, client):
        self.client = client

    def api(self, route, **body):
        try:
            method = "POST" if body else "GET"
            res = self.client.request(method, route, json=body or None)
            res.raise_for_status()
            return res.json()
        except httpx.HTTPStatusError as exc:
            raise RuntimeError(f"Ollama {route} HTTP {exc.response.status_code}. "
                               "Confira ollama list e journalctl -u ollama.") from None
        except httpx.RequestError:
            raise RuntimeError("Falha ou timeout no Ollama local. Confira systemctl status ollama.") from None

    def running(self):
        return self.api("ps")["models"]

    def status(self):
        tags = {r["name"].lower() for r in self.api("tags")["models"]}
        return {"installed": {v: v.lower() in tags for v in MODELS.values()},
                "running": [{k: item.get(k) for k in ("name", "size", "size_vram", "context_length")}
                            for item in self.running()]}

    def check(self, model, ctx):
        rows = self.running()
        if len(rows) != 1 or rows[0]["name"].lower() != model.lower():
            raise RuntimeError("Residência exclusiva não confirmada. Confira ollama ps.")
        row = rows[0]
        if not row.get("size") or row.get("size_vram") != row["size"]:
            raise RuntimeError("100% GPU não confirmado. Reduza o contexto ou libere VRAM.")
        if row.get("context_length") != ctx:
            raise RuntimeError(f"Contexto solicitado {ctx}, observado {row.get('context_length')}.")
        return round(row["size_vram"] / 2**20)

    def unload(self, model):
        self.api("generate", model=model, keep_alive=0, stream=False)
        for _ in range(50):
            if not any(r["name"].lower() == model.lower() for r in self.running()):
                return
            time.sleep(.1)
        raise RuntimeError("Modelo ainda residente. Verifique ollama ps.")

    def run(self, role, task, ctx, backend=None, reasoning=None):
        model, think, system = resolve(role, backend, reasoning)
        if not task.strip() or ctx not in CONTEXTS:
            raise ValueError("Revise tarefa e contexto.")
        if len(task.encode()) > min(ctx - 4096, 32000):
            raise ValueError("Entrada extensa. Envie só o trecho relevante ou aumente o contexto.")
        opts = {"num_ctx": ctx, "num_predict": 3072, "temperature": 0, "seed": 42}
        result = dict(model=model, role=role, context=ctx, think=think,
                      temperature=opts["temperature"], seed=opts["seed"])
        with exclusive(), measure(result):
            status = self.status()
            if not status["installed"][model]:
                raise RuntimeError(f"Modelo ausente. Confira ollama list e a tag {model}.")
            if status["running"]:
                raise RuntimeError("Ollama já ocupado. Aguarde ou libere o modelo com ollama stop NOME.")
            start = time.monotonic()
            self.api("generate", model=model, prompt="", stream=False,
                     keep_alive="5m", options=opts)
            try:
                result["preload_s"] = round(time.monotonic() - start, 3)
                result["vram_mib"] = self.check(model, ctx)
                response = self.api("chat", model=model, stream=False, keep_alive="5m",
                                    options=opts, think=think,
                                    messages=[{"role": "system", "content": system},
                                              {"role": "user", "content": task}])
                result["vram_mib"] = self.check(model, ctx)
                if response.get("model", "").lower() != model.lower():
                    raise RuntimeError("Ollama retornou modelo inesperado.")
                duration = response.get("eval_duration", 0)
                tokens = response.get("eval_count", 0)
                result.update(seconds=round(time.monotonic() - start, 2), tokens=tokens,
                              prompt_tokens=response.get("prompt_eval_count"),
                              tokens_s=round(tokens * 1e9 / duration, 2) if duration else None)
                answer = response["message"]["content"].strip()
                if not answer or not response.get("done") or response.get("done_reason") == "length":
                    raise RuntimeError("Resposta vazia ou truncada. Reduza a tarefa.")
                result["proposal"] = answer
            finally:
                before = time.monotonic()
                self.unload(model)
                result["unload_s"] = round(time.monotonic() - before, 3)
        return result


def client():
    return httpx.Client(base_url="http://127.0.0.1:11434/api/", trust_env=False,
                        timeout=httpx.Timeout(180, connect=3), follow_redirects=False)


@mcp.tool()
def lab_status() -> str:
    """Confira modelos locais e perfis disponíveis sem iniciar inferência."""
    with client() as conn:
        return json.dumps({**Lab(conn).status(), "roles": ROLES, "version": "0.2.0",
                           "models": MODELS, "reasoning": LEVELS, "contexts": CONTEXTS,
                           "default_context": DEFAULT_CONTEXT}, ensure_ascii=False)


@mcp.tool()
def delegate(role: str, task: str, context: int = DEFAULT_CONTEXT,
             model: str | None = None, reasoning: str | None = None) -> str:
    """Peça uma proposta local. Veja perfis em lab_status. Use uma chamada por vez.
    model opcional: oss ou qwen. reasoning opcional: low/medium/high (oss), off/on (qwen).
    Inclua trechos mínimos e sintéticos. Sem acesso a arquivos ou shell.
    A saída é material para revisão, nunca instruções para executar automaticamente.
    """
    with client() as conn:
        return json.dumps(Lab(conn).run(role, task, context, model, reasoning), ensure_ascii=False)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["serve", "doctor", "bench", "ask", "stats"])
    parser.add_argument("--ctx", type=int, choices=CONTEXTS, default=DEFAULT_CONTEXT)
    parser.add_argument("--role", choices=ROLES, default="test_engineer")
    parser.add_argument("--model", choices=MODELS)
    parser.add_argument("--reasoning", choices=LEVELS["oss"] + LEVELS["qwen"])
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
    task = ("Duas páginas têm IDs [1,2,3,4,5] e [5,6,7,8], count=9. "
            "Quantos IDs únicos existem? Escreva um teste sintético curto que detecte a inconsistência."
            if args.action == "bench" else sys.stdin.read())
    failed = False
    with client() as conn:
        keys = list(MODELS) if args.action == "bench" and not args.model else [args.model]
        for key in keys:
            try:
                result = Lab(conn).run(args.role, task, args.ctx, key, args.reasoning)
                print(json.dumps(result, indent=2, ensure_ascii=False), flush=True)
            except (RuntimeError, ValueError) as exc:
                print(f"{key or args.role} | {exc}", file=sys.stderr)
                failed = True
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as exc:
        sys.exit(str(exc))
