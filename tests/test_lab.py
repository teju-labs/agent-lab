import json
import sys
import tempfile
import unittest
from contextlib import nullcontext, redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

import httpx
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

import lab
import routing
from lab import (
    MODELS,
    EmptyResponse,
    GenerationTruncated,
    IncompleteResponse,
    Lab,
    exclusive,
    extract,
)
from metrics import logfile
from models import ModelRegistry, ModelSpec
from routing import budget


class Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        env = patch.dict(
            "os.environ",
            HOME=self.temp.name,
            XDG_STATE_HOME=self.temp.name,
            AGENT_LAB_GPU_MONITOR="0",
        )
        env.start()
        self.addCleanup(env.stop)
        self.rows = []
        self.size = 100
        self.vram = 100
        self.observed_context = 16384
        self.post_chat_vram = None
        self.tags = ["qwen3.5:9b-q4_K_M", "gpt-oss:20b", "qwen3.6:27b-q4_K_M"]
        self.oss_think = "medium"
        self.calls = []
        self.timeouts = []
        self.chats = []
        self.reason = "stop"
        self.preload_timeout = False
        self.limits = []
        with lab.client() as configured:
            conn = httpx.Client(
                base_url=configured.base_url,
                timeout=configured.timeout,
                transport=httpx.MockTransport(self.reply),
            )
        self.addCleanup(conn.close)
        self.lab = Lab(conn)

    def reply(self, req):
        route = req.url.path
        self.calls.append(route)
        self.timeouts.append((route, req.extensions["timeout"]))
        body = json.loads(req.content or b"{}")
        if route == "/api/tags":
            data = {"models": [{"name": model} for model in self.tags]}
        elif route == "/api/ps":
            data = {"models": self.rows}
        elif route == "/api/generate":
            self.rows = (
                []
                if body["keep_alive"] == 0
                else [
                    {
                        "name": body["model"],
                        "size": self.size,
                        "size_vram": self.vram,
                        "context_length": (
                            body["options"]["num_ctx"]
                            if self.observed_context is None
                            else self.observed_context
                        ),
                    }
                ]
            )
            if self.preload_timeout and body["keep_alive"]:
                raise httpx.ReadTimeout("simulated", request=req)
            data = {}
        elif route == "/api/chat":
            self.chats.append(body)
            self.limits.append(body["options"]["num_predict"])
            if body["model"] == "qwen3.6:27b-q4_K_M":
                self.assertIs(type(body["think"]), bool)
            elif body["model"] == "qwen3.5:9b-q4_K_M":
                self.assertIs(body["think"], False)
            else:
                self.assertEqual(body["model"], "gpt-oss:20b")
                self.assertEqual(body["think"], self.oss_think)
            if self.post_chat_vram is not None:
                self.rows[0]["size_vram"] = self.post_chat_vram
            data = {
                "model": body["model"],
                "done": True,
                "message": {"content": "oito", "thinking": "interno"},
                "eval_duration": 2000000000,
                "eval_count": 20,
                "done_reason": next(self.reason)
                if not isinstance(self.reason, str)
                else self.reason,
            }
        else:
            raise AssertionError(route)
        return httpx.Response(200, json=data)

    def test_routing(self):
        for role, key in [("automation_engineer", "qwen"), ("sql_engineer", "oss")]:
            result = self.lab.run(role, "teste", 16384)
            self.assertEqual(result["model"], MODELS[key])
            self.assertEqual(result["tokens_s"], 10)
            self.assertNotIn("interno", str(result))
            self.assertFalse(self.rows)

    def test_cli_python_engineer_without_qwen36(self):
        self.tags.remove("qwen3.6:27b-q4_K_M")
        self.oss_think = "low"
        self.observed_context = 32768
        args = ["lab.py", "ask", "--role", "python_engineer"]
        with patch.object(lab, "client", return_value=nullcontext(self.lab.client)):
            for flags, model, think, limit in (
                ([], "gpt-oss:20b", "low", 4096),
                (["--model", "qwen"], "qwen3.5:9b-q4_K_M", False, 3072),
            ):
                with (
                    self.subTest(model=model),
                    patch.object(sys, "argv", args + flags),
                    patch.object(sys, "stdin", StringIO("synthetic")),
                    redirect_stdout(StringIO()) as out,
                ):
                    lab.main()
                    result = json.loads(out.getvalue())
                    self.assertIs(result["ok"], True)
                    self.assertEqual(result["model"], model)
                    self.assertEqual(result["think"], think)
                    self.assertEqual(result["max_tokens"], limit)
                    self.assertEqual(self.chats[-1]["model"], model)
                    self.assertEqual(self.chats[-1]["think"], think)
                    self.assertIs(type(self.chats[-1]["think"]), type(think))
                    self.assertEqual(self.chats[-1]["options"]["num_predict"], limit)

            self.calls.clear()
            with (
                patch.object(sys, "argv", args + ["--model", "qwen36"]),
                patch.object(sys, "stdin", StringIO("synthetic")),
                redirect_stdout(StringIO()) as out,
                redirect_stderr(StringIO()) as err,
                self.assertRaises(SystemExit) as exc,
            ):
                lab.main()
            self.assertEqual(exc.exception.code, 1)
            self.assertEqual(out.getvalue(), "")
            self.assertIn("Modelo ausente.", err.getvalue())
            self.assertIn("qwen3.6:27b-q4_K_M", err.getvalue())
            self.assertEqual(self.calls, ["/api/tags", "/api/ps"])
            self.assertEqual(len(self.chats), 2)
            self.calls.clear()
            with (
                patch.object(sys, "argv", args + ["--model", "coder"]),
                redirect_stderr(StringIO()) as err,
                self.assertRaises(SystemExit) as exc,
            ):
                lab.main()
            self.assertEqual(exc.exception.code, 2)
            self.assertIn("invalid choice: 'coder'", err.getvalue())
            self.assertEqual(self.calls, [])

    def test_bench_continues_after_missing_candidate(self):
        for missing in (("qwen3.5:9b-q4_K_M",), ("qwen3.5:9b-q4_K_M", "gpt-oss:20b")):
            with self.subTest(missing=missing):
                self.tags = [tag for tag in MODELS.values() if tag not in missing]
                self.observed_context = None
                self.chats.clear()
                with (
                    patch.object(lab, "client", return_value=nullcontext(self.lab.client)),
                    patch.object(sys, "argv", ["lab.py", "bench"]),
                    redirect_stdout(StringIO()),
                    redirect_stderr(StringIO()) as err,
                    self.assertRaises(SystemExit) as exc,
                ):
                    lab.main()
                self.assertEqual(exc.exception.code, 1)
                for tag in missing:
                    self.assertIn(tag, err.getvalue())
                self.assertEqual([chat["model"] for chat in self.chats], self.tags)

    def test_partial(self):
        self.vram = 90
        for backend in ("qwen", "oss"):
            with self.subTest(backend=backend), self.assertRaisesRegex(RuntimeError, "GPU"):
                self.lab.run("debugger", "teste", 16384, backend)
            self.assertFalse(self.rows)
        self.assertNotIn("/api/chat", self.calls)

    def test_busy(self):
        self.rows.append({"name": "outro"})
        for backend in (None, "qwen36"):
            with self.subTest(backend=backend), self.assertRaisesRegex(RuntimeError, "ocupado"):
                self.lab.run("debugger", "teste", 16384, backend)
        self.assertNotIn("/api/generate", self.calls)

    def test_context(self):
        with self.assertRaisesRegex(RuntimeError, "Contexto"):
            self.lab.run("debugger", "teste", 32768)
        self.assertNotIn("/api/chat", self.calls)

    def test_truncated(self):
        self.reason = "length"
        with self.assertRaisesRegex(RuntimeError, "truncada"):
            self.lab.run("debugger", "teste", 16384)
        self.assertFalse(self.rows)

    def test_generation_budgets(self):
        for key, level, expected in [
            ("oss", "low", 4096),
            ("oss", "medium", 6144),
            ("oss", "high", 8192),
            ("qwen", True, 6144),
            ("qwen", False, 3072),
            ("qwen36", True, 8192),
            ("qwen36", False, 4096),
        ]:
            self.assertEqual(budget(MODELS[key], level, 32768, "t"), expected)

    def test_invalid_budget(self):
        for limit in (0, -1, 8193, True, 2.5, 8192):
            with self.assertRaises(ValueError):
                self.lab.run("debugger", "teste", 8192, max_tokens=limit)
        self.assertFalse(self.calls)

    def test_empty_incomplete_and_truncated(self):
        for done, reason, expected in [
            (True, "stop", EmptyResponse),
            (False, None, IncompleteResponse),
            (True, "length", GenerationTruncated),
        ]:
            with self.assertRaises(expected):
                extract({"done": done, "done_reason": reason, "message": {}}, {"max_tokens": 20})

    def test_no_false_truncation(self):
        info = {"max_tokens": 20}
        self.assertEqual(
            extract(
                {
                    "done": True,
                    "done_reason": "stop",
                    "eval_count": 20,
                    "message": {"content": "ok"},
                },
                info,
            ),
            "ok",
        )
        self.assertIsNone(info["thinking_tokens"])

    def test_single_attempt_default(self):
        self.reason = "length"
        with self.assertRaises(GenerationTruncated) as caught:
            self.lab.run("python_engineer", "segredo", 16384, "oss", "medium")
        self.assertEqual(self.limits, [6144])
        event = json.loads(logfile().read_text())
        self.assertEqual(event, caught.exception.metrics)
        self.assertTrue(event["thinking_present"])
        for private in ("interno", "segredo", "oito"):
            self.assertNotIn(private, str(event))

    def test_retry_recovers(self):
        self.reason = iter(["length", "stop"])
        result = self.lab.run("debugger", "teste", 16384, retry_on_length=True)
        self.assertEqual(self.limits, [6144, 8192])
        first, second = map(json.loads, logfile().read_text().splitlines())
        self.assertEqual(result["retry_of"], first["id"])
        self.assertTrue(second["ok"])
        self.assertFalse(first["ok"])
        self.assertFalse(self.rows)

    def test_retry_stops(self):
        self.reason = "length"
        with self.assertRaises(GenerationTruncated) as caught:
            self.lab.run("debugger", "teste", 16384, max_tokens=1024, retry_on_length=True)
        self.assertEqual(self.limits, [1024, 2048])
        self.assertFalse(caught.exception.metrics["retryable"])
        self.assertFalse(self.rows)

    def test_no_retry_at_cap(self):
        self.reason = "length"
        with self.assertRaises(GenerationTruncated):
            self.lab.run("debugger", "teste", 16384, max_tokens=8192, retry_on_length=True)
        self.assertEqual(self.limits, [8192])

    def test_lock(self):
        with exclusive():
            for backend in (None, "qwen36"):
                with (
                    self.subTest(backend=backend),
                    self.assertRaisesRegex(RuntimeError, "Agent Lab ocupado"),
                ):
                    self.lab.run("debugger", "teste", 16384, backend)
        self.assertEqual(self.calls, [])

    def test_limits(self):
        with self.assertRaises(ValueError):
            self.lab.run("debugger", "x" * 13000, 16384)
        self.assertFalse(self.calls)

    def test_retry_limited_by_context_in_utf8_bytes(self):
        self.reason = iter(["length", "stop"])
        accepted = "é" * 4679
        self.lab.run("debugger", accepted, 16384, max_tokens=6000, retry_on_length=True)
        self.assertEqual(self.limits, [6000, 6002])
        self.calls.clear()
        with self.assertRaisesRegex(ValueError, "Entrada extensa"):
            self.lab.run("debugger", accepted + "éé", 16384, max_tokens=6000)
        self.assertEqual(self.calls, [])

    def test_qwen36_contexts_and_default_payload(self):
        self.observed_context = None
        for ctx in (8192, 16384, 32768, 65536):
            with self.subTest(ctx=ctx):
                result = self.lab.run("python_engineer", "synthetic", ctx, "qwen36")
                self.assertEqual(result["max_tokens"], 4096)
                self.assertEqual(result["context"], ctx)
                self.assertEqual(self.chats[-1]["model"], "qwen3.6:27b-q4_K_M")
                self.assertIs(self.chats[-1]["think"], False)
                self.assertEqual(
                    self.chats[-1]["options"],
                    {"num_ctx": ctx, "num_predict": 4096, "temperature": 0, "seed": 42},
                )
                self.assertFalse(self.rows)

    def test_qwen36_rejects_invalid_options_before_http(self):
        for ctx, kwargs, error in (
            (12288, {}, "contexto"),
            (8192, {"max_tokens": 8192}, "Entrada extensa"),
            (8192, {"reasoning": "on"}, "Entrada extensa"),
            *(
                (32768, {"reasoning": level}, "Nível inválido")
                for level in ("low", "medium", "high", "", "unknown")
            ),
            *(
                (32768, {"max_tokens": limit}, "entre 1 e 8192")
                for limit in (0, -1, True, 2.5, 8193)
            ),
        ):
            with self.subTest(ctx=ctx, kwargs=kwargs), self.assertRaisesRegex(ValueError, error):
                self.lab.run("python_engineer", "synthetic", ctx, "qwen36", **kwargs)
        self.assertEqual(self.calls, [])
        self.assertFalse(logfile().exists())

    def test_qwen36_small_window_utf8_and_explicit_on_budget(self):
        self.observed_context = 8192
        self.lab.run("python_engineer", "é" * 1536, 8192, "qwen36", "off")
        self.calls.clear()
        with self.assertRaisesRegex(ValueError, "Entrada extensa"):
            self.lab.run("python_engineer", "é" * 1536 + "x", 8192, "qwen36", "off")
        self.assertEqual(self.calls, [])
        result = self.lab.run("python_engineer", "x", 8192, "qwen36", "on", 7167)
        self.assertIs(self.chats[-1]["think"], True)
        self.assertEqual(result["max_tokens"], 7167)

    def test_qwen36_accepts_budget_override_at_ceiling(self):
        self.reason = "length"
        with self.assertRaises(GenerationTruncated) as error:
            self.lab.run(
                "python_engineer",
                "synthetic",
                16384,
                "qwen36",
                max_tokens=8192,
                retry_on_length=True,
            )
        self.assertEqual(self.limits, [8192])
        self.assertFalse(error.exception.metrics["retryable"])

    def test_qwen36_input_byte_limit_at_largest_context(self):
        self.observed_context = 65536
        self.lab.run("python_engineer", "é" * 16000, 65536, "qwen36")
        self.calls.clear()
        with self.assertRaisesRegex(ValueError, "Entrada extensa"):
            self.lab.run("python_engineer", "é" * 16000 + "x", 65536, "qwen36")
        self.assertEqual(self.calls, [])

    def test_qwen36_retry_opt_in_and_metrics(self):
        self.reason = iter(("length", "length", "stop"))
        with self.assertRaises(GenerationTruncated) as error:
            self.lab.run("python_engineer", "synthetic", 16384, "qwen36")
        self.assertEqual(self.limits, [4096])
        result = self.lab.run("python_engineer", "synthetic", 16384, "qwen36", retry_on_length=True)
        default, first, second = map(json.loads, logfile().read_text().splitlines())
        self.assertEqual(self.limits, [4096, 4096, 8192])
        self.assertEqual(len({default["id"], first["id"], second["id"]}), 3)
        self.assertEqual(default["id"], error.exception.metrics["id"])
        for event in (default, first, second):
            self.assertIs(event["think"], False)
            self.assertEqual(event["model"], "qwen3.6:27b-q4_K_M")
            self.assertEqual(event["role"], "python_engineer")
            self.assertEqual(event["context"], 16384)
            self.assertEqual(event["tokens"], 20)
            self.assertEqual(event["tokens_s"], 10)
            self.assertGreaterEqual(event["seconds"], 0)
            self.assertTrue(event["done"])
        for event in (default, first):
            self.assertEqual(event["max_tokens"], 4096)
            self.assertEqual(event["done_reason"], "length")
            self.assertFalse(event["ok"])
            self.assertTrue(event["retryable"])
            self.assertEqual(event["attempt"], 1)
            self.assertIsNone(event["retry_of"])
        self.assertEqual(second["id"], result["id"])
        self.assertEqual(second["max_tokens"], 8192)
        self.assertEqual(second["done_reason"], "stop")
        self.assertTrue(second["ok"])
        self.assertFalse(second["retryable"])
        self.assertEqual(second["attempt"], 2)
        self.assertEqual(second["retry_of"], first["id"])
        self.assertFalse(self.rows)
        self.assertEqual(
            [timeout["read"] for route, timeout in self.timeouts if route == "/api/chat"],
            [480, 480, 900],
        )

    def test_read_timeout_by_reasoning_and_effective_budget(self):
        cases = (
            ("qwen", "off", None, 180, 3072, False),
            ("oss", "medium", None, 180, 6144, "medium"),
            ("qwen36", "off", None, 480, 4096, False),
            ("qwen36", "off", 4097, 900, 4097, False),
            ("qwen36", "on", None, 900, 8192, True),
            ("qwen36", "on", 4096, 900, 4096, True),
        )
        for model, level, limit, read, tokens, think in cases:
            with self.subTest(model=model, level=level, limit=limit):
                self.timeouts.clear()
                self.lab.run("python_engineer", "x", 16384, model, level, limit)
                chat = self.chats[-1]
                self.assertEqual(chat["think"], think)
                self.assertIs(type(chat["think"]), type(think))
                self.assertEqual(chat["options"]["num_predict"], tokens)
                self.assertFalse(chat["stream"])
                for route, timeout in self.timeouts:
                    self.assertEqual(
                        timeout,
                        {
                            "connect": 3,
                            "read": read if route == "/api/chat" else 180,
                            "write": 180,
                            "pool": 180,
                        },
                    )

    def test_preload_timeout_leaves_residency_unconfirmed(self):
        self.preload_timeout = True
        with self.assertRaisesRegex(RuntimeError, "timeout"):
            self.lab.run("python_engineer", "x", 16384, "qwen36", retry_on_length=True)
        self.assertEqual(self.calls, ["/api/tags", "/api/ps", "/api/generate"])
        self.assertEqual(self.rows[0]["name"], "qwen3.6:27b-q4_K_M")
        self.assertFalse(json.loads(logfile().read_text())["ok"])

    def test_qwen36_allows_hybrid_with_gpu_residency(self):
        self.size = 15000 * 2**20
        self.vram = 14619 * 2**20
        result = self.lab.run("python_engineer", "synthetic", 16384, "qwen36")
        self.assertEqual(result["vram_mib"], 14619)
        self.assertEqual(
            self.calls,
            [
                "/api/tags",
                "/api/ps",
                "/api/generate",
                "/api/ps",
                "/api/chat",
                "/api/ps",
                "/api/generate",
                "/api/ps",
            ],
        )
        self.assertFalse(self.rows)

    def test_qwen36_rejects_invalid_gpu_residency(self):
        for vram in (None, 0, -1, 101, "90", True):
            self.calls.clear()
            self.vram = vram
            with self.subTest(vram=vram), self.assertRaisesRegex(RuntimeError, "GPU"):
                self.lab.run("python_engineer", "synthetic", 16384, "qwen36")
            self.assertNotIn("/api/chat", self.calls)
            self.assertFalse(self.rows)

    def test_qwen36_checks_gpu_after_chat_and_unloads_on_failure(self):
        self.vram = 90
        self.post_chat_vram = 0
        with self.assertRaisesRegex(RuntimeError, "GPU"):
            self.lab.run("python_engineer", "synthetic", 16384, "qwen36")
        self.assertEqual(self.limits, [4096])
        self.assertFalse(self.rows)

    def test_qwen36_rejects_wrong_observed_context_and_unloads(self):
        self.vram = 90
        with self.assertRaisesRegex(RuntimeError, "Contexto"):
            self.lab.run("python_engineer", "synthetic", 32768, "qwen36")
        self.assertNotIn("/api/chat", self.calls)
        self.assertFalse(self.rows)


class RegistryTransport(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        patches = (
            patch.dict(
                "os.environ", HOME=temp.name, XDG_STATE_HOME=temp.name, AGENT_LAB_GPU_MONITOR="0"
            ),
            patch.object(
                routing,
                "REGISTRY",
                ModelRegistry(
                    (
                        *routing.REGISTRY.specs,
                        ModelSpec(
                            alias="synthetic",
                            tag="synthetic:plain",
                            max_output=5000,
                            contexts=(12288, 24576),
                            default_context=12288,
                            allows_hybrid=True,
                            base_budget=3000,
                        ),
                    )
                ),
            ),
        )
        for scoped in patches:
            scoped.start()
            self.addCleanup(scoped.stop)
        self.requests = []
        self.running = []
        self.reasons = iter(("stop",))
        conn = httpx.Client(
            base_url="http://127.0.0.1:11434/api/", transport=httpx.MockTransport(self.reply)
        )
        self.addCleanup(conn.close)
        self.lab = Lab(conn)

    def reply(self, req):
        route = req.url.path
        body = json.loads(req.content or b"{}")
        self.requests.append((route, body))
        if route == "/api/tags":
            data = {"models": [{"name": "synthetic:plain"}]}
        elif route == "/api/ps":
            data = {"models": self.running}
        elif route == "/api/generate":
            self.running = (
                []
                if body["keep_alive"] == 0
                else [
                    {
                        "name": body["model"],
                        "size": 2,
                        "size_vram": 1,
                        "context_length": body["options"]["num_ctx"],
                    }
                ]
            )
            data = {}
        elif route == "/api/chat":
            self.assertNotIn("think", body)
            self.assertEqual(body["model"], "synthetic:plain")
            data = {
                "model": body["model"],
                "done": True,
                "done_reason": next(self.reasons),
                "message": {"content": "synthetic proposal"},
            }
        else:
            raise AssertionError(route)
        return httpx.Response(200, json=data)

    def test_default_budget_and_payload(self):
        result = self.lab.run("python_engineer", "synthetic input", 24576, "synthetic")
        self.assertIsNone(result["think"])
        self.assertEqual(result["model"], "synthetic:plain")
        self.assertEqual(result["max_tokens"], 3000)
        [chat] = [body for route, body in self.requests if route == "/api/chat"]
        self.assertEqual(
            chat["options"], {"num_ctx": 24576, "num_predict": 3000, "temperature": 0, "seed": 42}
        )
        self.assertIsNone(json.loads(logfile().read_text())["think"])
        self.assertFalse(self.running)

    def test_historical_coder_metrics_are_printed(self):
        event = {"model": "qwen3-coder:30b", "think": None, "id": "historical"}
        path = logfile()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(event) + "\n", encoding="utf-8")
        with (
            patch.object(sys, "argv", ["lab.py", "stats"]),
            patch.object(lab, "client") as connect,
            redirect_stdout(StringIO()) as out,
        ):
            lab.main()
        connect.assert_not_called()
        self.assertEqual(json.loads(out.getvalue()), event)

    def test_retry_uses_synthetic_ceiling(self):
        self.reasons = iter(("length", "stop"))
        result = self.lab.run(
            "python_engineer", "synthetic input", 12288, "synthetic", retry_on_length=True
        )
        first, second = map(json.loads, logfile().read_text().splitlines())
        self.assertEqual(
            [
                body["options"]["num_predict"]
                for route, body in self.requests
                if route == "/api/chat"
            ],
            [3000, 5000],
        )
        self.assertEqual(result["attempt"], 2)
        self.assertEqual(result["retry_of"], first["id"])
        self.assertNotEqual(first["id"], second["id"])
        self.assertTrue(second["ok"])

    def test_invalid_options_rejected_before_http(self):
        for ctx, kwargs, error in (
            (32768, {}, "contexto"),
            (12288, {"reasoning": "off"}, "Nível inválido"),
            (12288, {"max_tokens": 5001}, "entre 1 e 5000"),
        ):
            with self.subTest(ctx=ctx, kwargs=kwargs), self.assertRaisesRegex(ValueError, error):
                self.lab.run("python_engineer", "synthetic input", ctx, "synthetic", **kwargs)
        self.assertEqual(self.requests, [])
        self.assertFalse(logfile().exists())


class Cli(unittest.TestCase):
    def test_help_preserves_public_order(self):
        out = StringIO()
        with (
            patch.object(sys, "argv", ["lab.py", "--help"]),
            redirect_stdout(out),
            self.assertRaises(SystemExit) as exc,
        ):
            lab.main()
        self.assertEqual(exc.exception.code, 0)
        self.assertIn("--model {qwen,oss,qwen36}", out.getvalue())
        self.assertIn("--reasoning {low,medium,high,off,on}", out.getvalue())
        self.assertIn("--ctx {8192,16384,32768,65536}", out.getvalue())

    def test_bench_order_and_defaults(self):
        with (
            patch.object(sys, "argv", ["lab.py", "bench"]),
            patch.object(lab, "client", return_value=nullcontext()),
            patch.object(Lab, "run", return_value={}) as run,
            redirect_stdout(StringIO()),
        ):
            lab.main()
        self.assertEqual(
            [call.args[2:] for call in run.call_args_list],
            [
                (32768, "qwen", None, None, False),
                (32768, "oss", None, None, False),
                (32768, "qwen36", None, None, False),
            ],
        )
        self.assertEqual([call.args[0] for call in run.call_args_list], ["test_engineer"] * 3)

    def test_explicit_qwen36_for_ask_and_bench(self):
        for action in ("ask", "bench"):
            with (
                self.subTest(action=action),
                patch.object(sys, "argv", ["lab.py", action, "--model", "qwen36"]),
                patch.object(sys, "stdin", StringIO("synthetic")),
                patch.object(lab, "client", return_value=nullcontext()),
                patch.object(Lab, "run", return_value={}) as run,
                redirect_stdout(StringIO()),
            ):
                lab.main()
                run.assert_called_once()
                self.assertEqual(run.call_args.args[2:], (32768, "qwen36", None, None, False))

    def test_bench_reasoning_requires_model(self):
        out = StringIO()
        with (
            patch.object(sys, "argv", ["lab.py", "bench", "--reasoning", "low"]),
            redirect_stderr(out),
            self.assertRaises(SystemExit) as exc,
        ):
            lab.main()
        self.assertEqual(exc.exception.code, 2)
        self.assertIn("--reasoning no bench requer --model", out.getvalue())


class Protocol(unittest.IsolatedAsyncioTestCase):
    async def test_stdio(self):
        params = StdioServerParameters(
            command=sys.executable, args=[str(Path("lab.py").resolve()), "serve"]
        )
        async with stdio_client(params) as streams, ClientSession(*streams) as session:
            await session.initialize()
            listed = await session.list_tools()
            self.assertEqual({t.name for t in listed.tools}, {"lab_status", "delegate"})
            bad = await session.call_tool("delegate", {"role": "invalid", "task": "test"})
            self.assertTrue(bad.isError)
