import json
import sys
import unittest
import tempfile
from contextlib import nullcontext, redirect_stderr, redirect_stdout
from io import StringIO
from unittest.mock import patch
from pathlib import Path

import httpx
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

import lab
import routing
from lab import Lab, MODELS, exclusive, extract, EmptyResponse, GenerationTruncated, IncompleteResponse
from models import ModelRegistry, ModelSpec
from routing import budget
from metrics import logfile


class Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        env = patch.dict("os.environ", HOME=self.temp.name, XDG_STATE_HOME=self.temp.name, AGENT_LAB_GPU_MONITOR="0")
        env.start()
        self.addCleanup(env.stop)
        self.rows = []
        self.vram = 100
        self.calls = []
        self.reason = "stop"
        self.limits = []
        conn = httpx.Client(base_url="http://127.0.0.1:11434/api/",
                            transport=httpx.MockTransport(self.reply))
        self.addCleanup(conn.close)
        self.lab = Lab(conn)

    def reply(self, req):
        route = req.url.path
        self.calls.append(route)
        body = json.loads(req.content or b"{}")
        if route == "/api/tags":
            data = {"models": [{"name": m} for m in MODELS.values()]}
        elif route == "/api/ps":
            data = {"models": self.rows}
        elif route == "/api/generate":
            self.rows = [] if body["keep_alive"] == 0 else [
                dict(name=body["model"], size=100, size_vram=self.vram, context_length=16384)]
            data = {}
        elif route == "/api/chat":
            self.limits.append(body["options"]["num_predict"])
            self.assertEqual(body["think"], "medium" if body["model"] == MODELS["oss"] else False)
            if body["model"] == "qwen3.5:9b-q4_K_M":
                self.assertIs(body["think"], False)
            data = dict(model=body["model"], done=True, message=dict(content="oito", thinking="interno"),
                        eval_duration=2000000000, eval_count=20, done_reason=next(self.reason) if not isinstance(self.reason, str) else self.reason)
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

    def test_partial(self):
        self.vram = 90
        with self.assertRaisesRegex(RuntimeError, "GPU"):
            self.lab.run("debugger", "teste", 16384)
        self.assertNotIn("/api/chat", self.calls)
        self.assertFalse(self.rows)

    def test_busy(self):
        self.rows.append({"name": "outro"})
        with self.assertRaisesRegex(RuntimeError, "ocupado"):
            self.lab.run("debugger", "teste", 16384)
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
        for key, level, expected in [("oss", "low", 4096), ("oss", "medium", 6144),
                                     ("oss", "high", 8192), ("qwen", True, 6144),
                                     ("qwen", False, 3072)]:
            self.assertEqual(budget(MODELS[key], level, 32768, "t"), expected)

    def test_invalid_budget(self):
        for limit in (0, -1, 8193, True, 2.5, 8192):
            with self.assertRaises(ValueError):
                self.lab.run("debugger", "teste", 8192, max_tokens=limit)
        self.assertFalse(self.calls)

    def test_empty_incomplete_and_truncated(self):
        for done, reason, expected in [(True, "stop", EmptyResponse),
                                      (False, None, IncompleteResponse),
                                      (True, "length", GenerationTruncated)]:
            with self.assertRaises(expected):
                extract(dict(done=done, done_reason=reason, message={}), {"max_tokens": 20})

    def test_no_false_truncation(self):
        info = {"max_tokens": 20}
        self.assertEqual(extract(dict(done=True, done_reason="stop", eval_count=20,
                                     message={"content":"ok"}), info), "ok")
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
        with exclusive(), self.assertRaises(RuntimeError):
            self.lab.run("debugger", "teste", 16384)

    def test_limits(self):
        with self.assertRaises(ValueError):
            self.lab.run("debugger", "x"*13000, 16384)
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


class RegistryTransport(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        patches = (
            patch.dict("os.environ", HOME=temp.name, XDG_STATE_HOME=temp.name, AGENT_LAB_GPU_MONITOR="0"),
            patch.object(routing, "REGISTRY", ModelRegistry((*routing.REGISTRY.specs, ModelSpec(
                alias="synthetic", tag="synthetic:plain", max_output=5000,
                contexts=(12288, 24576), default_context=12288, base_budget=3000,
            )))),
        )
        for scoped in patches:
            scoped.start()
            self.addCleanup(scoped.stop)
        self.requests = []
        self.running = []
        self.reasons = iter(("stop",))
        conn = httpx.Client(base_url="http://127.0.0.1:11434/api/",
                            transport=httpx.MockTransport(self.reply))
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
            self.running = [] if body["keep_alive"] == 0 else [
                dict(name=body["model"], size=1, size_vram=1, context_length=body["options"]["num_ctx"])]
            data = {}
        elif route == "/api/chat":
            self.assertNotIn("think", body)
            self.assertEqual(body["model"], "synthetic:plain")
            data = dict(model=body["model"], done=True, done_reason=next(self.reasons),
                        message={"content": "synthetic proposal"})
        else:
            raise AssertionError(route)
        return httpx.Response(200, json=data)

    def test_default_budget_and_payload(self):
        result = self.lab.run("python_engineer", "synthetic input", 24576, "synthetic")
        self.assertIsNone(result["think"])
        self.assertEqual(result["model"], "synthetic:plain")
        self.assertEqual(result["max_tokens"], 3000)
        [chat] = [body for route, body in self.requests if route == "/api/chat"]
        self.assertEqual(chat["options"], dict(num_ctx=24576, num_predict=3000, temperature=0, seed=42))
        self.assertIsNone(json.loads(logfile().read_text())["think"])
        self.assertFalse(self.running)

    def test_retry_uses_synthetic_ceiling(self):
        self.reasons = iter(("length", "stop"))
        result = self.lab.run("python_engineer", "synthetic input", 12288, "synthetic", retry_on_length=True)
        first, second = map(json.loads, logfile().read_text().splitlines())
        self.assertEqual([body["options"]["num_predict"] for route, body in self.requests
                          if route == "/api/chat"], [3000, 5000])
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
        with patch.object(sys, "argv", ["lab.py", "--help"]), redirect_stdout(out), self.assertRaises(SystemExit) as exc:
            lab.main()
        self.assertEqual(exc.exception.code, 0)
        self.assertIn("--model {qwen,oss}", out.getvalue())
        self.assertIn("--reasoning {low,medium,high,off,on}", out.getvalue())
        self.assertIn("--ctx {8192,16384,32768,65536}", out.getvalue())

    def test_bench_order_and_defaults(self):
        with patch.object(sys, "argv", ["lab.py", "bench"]), patch.object(lab, "client", return_value=nullcontext()), \
                patch.object(Lab, "run", return_value={}) as run, redirect_stdout(StringIO()):
            lab.main()
        self.assertEqual([call.args[2:] for call in run.call_args_list],
                         [(32768, "qwen", None, None, False), (32768, "oss", None, None, False)])
        self.assertEqual([call.args[0] for call in run.call_args_list], ["test_engineer", "test_engineer"])

    def test_bench_reasoning_requires_model(self):
        out = StringIO()
        with patch.object(sys, "argv", ["lab.py", "bench", "--reasoning", "low"]), redirect_stderr(out), \
                self.assertRaises(SystemExit) as exc:
            lab.main()
        self.assertEqual(exc.exception.code, 2)
        self.assertIn("--reasoning no bench requer --model", out.getvalue())


class Protocol(unittest.IsolatedAsyncioTestCase):
    async def test_stdio(self):
        params = StdioServerParameters(command=sys.executable,
                                       args=[str(Path("lab.py").resolve()), "serve"])
        async with stdio_client(params) as streams:
            async with ClientSession(*streams) as session:
                await session.initialize()
                listed = await session.list_tools()
                self.assertEqual({t.name for t in listed.tools}, {"lab_status", "delegate"})
                bad = await session.call_tool("delegate", {"role": "invalid", "task": "test"})
                self.assertTrue(bad.isError)
