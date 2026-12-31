"""Métricas locais sem conteúdo da tarefa."""

import json
import os
import subprocess
import threading
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from time import monotonic
from uuid import uuid4

VERSION = "0.3.2"
FIELDS = (
    "max_tokens",
    "budget_utilization",
    "done",
    "done_reason",
    "answer_present",
    "thinking_present",
    "thinking_tokens",
    "retryable",
    "attempt",
    "retry_of",
    "model",
    "role",
    "context",
    "think",
    "vram_mib",
    "seconds",
    "tokens",
    "tokens_s",
    "prompt_tokens",
    "preload_s",
    "unload_s",
    "temperature",
    "seed",
)


def logfile():
    base = os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state"
    return Path(base) / "agent-lab" / "metrics.jsonl"


def write(event):
    dest = logfile()
    dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "a", encoding="utf-8") as stream:
        stream.write(json.dumps(event) + "\n")


def sample(stop, readings):
    while not stop.is_set():
        try:
            result = subprocess.run(
                [
                    "nvidia-smi",
                    "-i",
                    "0",
                    "--query-gpu=memory.used",
                    "--format=csv,noheader,nounits",
                ],
                timeout=2,
                capture_output=True,
                text=True,
                check=True,
            )
            readings.append(int(result.stdout.strip()))
        except (OSError, subprocess.SubprocessError, ValueError):
            return
        stop.wait(0.5)


@contextmanager
def measure(result):
    start = monotonic()
    event = {
        "id": uuid4().hex,
        "utc": datetime.now(UTC).isoformat(),
        "version": VERSION,
        "ok": False,
    }
    readings = []
    stop = threading.Event()
    worker = threading.Thread(target=sample, args=(stop, readings), daemon=True)
    if os.getenv("AGENT_LAB_GPU_MONITOR", "1") != "0":
        worker.start()
    try:
        yield
        event["ok"] = True
    except Exception as exc:
        event["error"] = type(exc).__name__
        exc.metrics = event
        raise
    finally:
        stop.set()
        if worker.is_alive():
            worker.join(timeout=2.2)
        event.update({key: result[key] for key in FIELDS if key in result})
        event.update(
            wall_s=round(monotonic() - start, 3),
            gpu_samples=len(readings),
            gpu0_peak_mib=max(readings, default=None),
        )
        result.update(event)
        try:
            write(event)
        except OSError:
            result["metrics_warning"] = "Falha ao gravar métricas locais."
