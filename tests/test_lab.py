import json
import sys
import unittest
import tempfile
from unittest.mock import patch
from pathlib import Path

import httpx
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from lab import Lab, MODELS, exclusive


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
            self.assertEqual(body["think"], "medium" if body["model"] == MODELS["oss"] else False)
            data = dict(model=body["model"], done=True, message=dict(content="oito", thinking="interno"),
                        eval_duration=2000000000, eval_count=20, done_reason=self.reason)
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

    def test_lock(self):
        with exclusive(), self.assertRaises(RuntimeError):
            self.lab.run("debugger", "teste", 16384)

    def test_limits(self):
        with self.assertRaises(ValueError):
            self.lab.run("debugger", "x"*13000, 16384)
        self.assertFalse(self.calls)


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
