import tempfile
import tomllib
import unittest
from pathlib import Path

from team import SMOKE, SOL, command, configure, files


class Team(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / ".git").mkdir()
        self.folder = self.root / ".codex/agents"

    def test_config(self):
        roles = [tomllib.loads(text) for _, text in files()]
        self.assertEqual({r["model"] for r in roles}, {SOL, "gpt-6-luna", "gpt-6.3-astra"})

    def test_preserve(self):
        self.folder.mkdir(parents=True)
        other = self.folder / "existing_mapper.toml"
        other.write_text("original")
        self.assertEqual(configure(self.root, True), 3)
        self.assertEqual(configure(self.root, True), 0)
        self.assertEqual(configure(self.root), 0)
        self.assertEqual(other.read_text(), "original")

    def test_conflict(self):
        self.folder.mkdir(parents=True)
        (self.folder / "lab_review.toml").write_text("original")
        with self.assertRaises(ValueError):
            configure(self.root, True)
        self.assertEqual(len(list(self.folder.iterdir())), 1)

    def test_check_no_writes(self):
        with self.assertRaises(ValueError):
            configure(self.root)
        self.assertFalse(self.folder.exists())

    def test_smoke(self):
        args = command("smoke")
        self.assertEqual(args[:3], ["codex", "-m", SOL])
        self.assertIn("read-only", args)
        self.assertNotIn("read-only", command("start"))
        cfg = tomllib.loads(args[4])["mcp_servers"]["agent_lab"]
        self.assertEqual(cfg["args"][-1], "serve")
        self.assertEqual(cfg["tool_timeout_sec"], 1020)

    def test_hybrid_executor_for_start_and_smoke(self):
        start = command("start")[-1]
        smoke = command("smoke")[-1]
        for instructions in (start, SMOKE):
            self.assertIn("python_engineer qwen36 off", instructions)
            self.assertNotIn("python_engineer qwen off", instructions)
        self.assertEqual(smoke.count("python_engineer qwen36 off"), 2)
        self.assertIn("oss low", start)
        self.assertIn("duas propostas locais", start)
        self.assertIn("retry_on_length=false", start)
