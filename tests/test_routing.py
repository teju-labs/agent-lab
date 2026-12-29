import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from metrics import logfile, measure
from routing import MODELS, ROLES, resolve


class Routing(unittest.TestCase):
    def test_every_pair(self):
        self.assertEqual(len(ROLES), 9)
        for role in ROLES:
            oss = resolve(role, "oss")
            qwen = resolve(role, "qwen")
            self.assertEqual(oss[2], qwen[2])
            self.assertEqual(oss[0], MODELS["oss"])
            self.assertEqual(qwen[0], MODELS["qwen"])
            self.assertFalse(qwen[1])

    def test_defaults(self):
        self.assertEqual(resolve("statistician")[1], "high")
        self.assertEqual(resolve("python_engineer")[:2], (MODELS["oss"], "medium"))
        self.assertEqual(resolve("code_reviewer")[:2], (MODELS["qwen"], False))

    def test_reject_invalid(self):
        for model, value in [("external", None), ("qwen", "high"), ("oss", "on")]:
            with self.assertRaises(ValueError):
                resolve("debugger", model, value)

    def test_metrics(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(
            os.environ, XDG_STATE_HOME=tmp, AGENT_LAB_GPU_MONITOR="0"
        ):
            with self.assertRaises(ValueError), measure(dict(task="private", proposal="private")):
                raise ValueError("private")
            self.assertNotIn("private", logfile().read_text())
            self.assertFalse(json.loads(logfile().read_text())["ok"])
            self.assertEqual(logfile().stat().st_mode & 0o777, 0o600)

    def test_sampling(self):
        result = {}
        with patch.dict(os.environ, AGENT_LAB_GPU_MONITOR="1"), patch("metrics.write"), \
                patch("metrics.sample", side_effect=lambda stop, items: items.extend([9, 123, 75])):
            with measure(result):
                pass
        self.assertEqual(result["gpu0_peak_mib"], 123)

    def test_unwritable(self):
        with patch("metrics.write", side_effect=OSError), patch("metrics.sample"):
            result = {}
            with measure(result):
                pass
            self.assertIn("metrics_warning", result)


class Delegations(unittest.IsolatedAsyncioTestCase):
    async def test_two_models_via_stdio(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(__file__).resolve().parents[1]
            script = """
import sys
sys.path.insert(0, sys.argv[1])
import lab
from unittest.mock import patch
import httpx, json
rows = []
def fake(req):
    b = json.loads(req.content or b"{}")
    route = req.url.path
    if route == "/api/tags":
        return httpx.Response(200,json={"models":[{"name":m} for m in lab.MODELS.values()]})
    if route == "/api/ps":
        return httpx.Response(200,json={"models":rows})
    if route == "/api/generate":
        rows.clear()
        if b["keep_alive"]:
            rows.append(dict(name=b["model"],size=1,size_vram=1,context_length=b["options"]["num_ctx"]))
        return httpx.Response(200,json={})
    assert route == "/api/chat"
    assert b["think"] == ("high" if b["model"] == lab.MODELS["oss"] else True)
    if b["options"]["num_predict"] == 3072:
        return httpx.Response(200,json=dict(model=b["model"],done=True,done_reason="length",
                                            message={"content":"synthetic-partial"},eval_count=3072))
    return httpx.Response(200,json=dict(model=b["model"],done=True,message={"content":"synthetic-output"},
                                        prompt_eval_count=17,eval_count=11,eval_duration=1000000000))
def mock_client():
    return httpx.Client(base_url='http://127.0.0.1:11434/api/',transport=httpx.MockTransport(fake))
with patch.object(lab,"client",mock_client):
    lab.mcp.run(transport="stdio")
"""
            params = StdioServerParameters(command=sys.executable, args=["-c",script,str(root)],
                                           env=dict(HOME=tmp, XDG_STATE_HOME=tmp, AGENT_LAB_GPU_MONITOR="0"))
            async with stdio_client(params) as streams:
                async with ClientSession(*streams) as session:
                    await session.initialize()
                    status = await session.call_tool("lab_status", {})
                    self.assertEqual(json.loads(status.content[0].text)["version"], "0.2.1")
                    for model, level in [("qwen", "on"), ("oss", "high")]:
                        result = await session.call_tool("delegate", dict(
                            role="python_engineer", task="synthetic-input", model=model, reasoning=level))
                        self.assertFalse(result.isError, result.content)
                        payload = json.loads(result.content[0].text)
                        self.assertEqual(payload["model"], MODELS[model])
                        self.assertEqual(payload["prompt_tokens"], 17)
                        self.assertEqual(payload["context"], 32768)
                    bad = await session.call_tool("delegate", dict(
                        role="python_engineer", task="synthetic-input", model="oss",
                        reasoning="high", max_tokens=3072))
                    self.assertTrue(bad.isError)
                    self.assertIn("GenerationTruncated", bad.content[0].text)
                    self.assertNotIn("synthetic-partial", bad.content[0].text)
            log = (Path(tmp) / "agent-lab/metrics.jsonl").read_text()
            self.assertEqual(len(log.splitlines()), 3)
            self.assertNotIn("synthetic", log)
            last = json.loads(log.splitlines()[-1])
            self.assertIn(last["id"], bad.content[0].text)
            self.assertEqual(last["budget_utilization"], 1)
            self.assertTrue(last["answer_present"])


class Experiment(unittest.IsolatedAsyncioTestCase):
    async def test_e03c(self):
        from types import SimpleNamespace
        from unittest.mock import AsyncMock
        import e03c

        def response(**kwargs):
            return SimpleNamespace(isError=False, content=[SimpleNamespace(text=json.dumps(kwargs))])

        session = AsyncMock()
        session.call_tool.side_effect = [
            response(version="0.2.1", installed={e03c.MODEL: True}, running=[]),
            response(ok=True, version="0.2.1", model=e03c.MODEL, role="python_engineer", think="medium",
                     context=32768, max_tokens=6144, temperature=0, seed=42, attempt=1,
                     proposal="synthetic", prompt_tokens=401)]
        result = await e03c.experiment(session)
        self.assertEqual(result["proposal"], "synthetic")
        self.assertEqual(session.call_tool.await_count, 2)
        session.call_tool.assert_awaited_with("delegate", dict(
            role="python_engineer", task=e03c.TASK, context=32768, model="oss", reasoning="medium",
            max_tokens=6144, retry_on_length=False))
