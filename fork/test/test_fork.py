"""Behavior tests for fork.py against a stub herdr. No real herdr or claude needed."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
FORK = HERE.parent / "src" / "fork.py"
STUB = HERE / "stub_herdr.py"


class ForkTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.log = self.tmp / "log"
        self.log.write_text("")
        projects = self.tmp / "claude" / "projects" / "-work"
        projects.mkdir(parents=True)
        (projects / "sess-123.jsonl").write_text("")

    def fork(self, fixture, *args):
        env = dict(
            os.environ,
            HERDR_BIN_PATH=str(STUB),
            STUB_LOG=str(self.log),
            STUB_MODE=getattr(self, "mode", ""),
            STUB_CURRENT=str(HERE / "fixtures" / f"{fixture}.json"),
            CLAUDE_CONFIG_DIR=str(self.tmp / "claude"),
        )
        return subprocess.run(
            [sys.executable, str(FORK), *args], env=env, capture_output=True, text=True
        )

    def calls(self):
        return self.log.read_text(encoding="utf-8").splitlines()

    def assertCalled(self, call):
        self.assertIn(call, self.calls())

    def assertNothingCreated(self):
        for line in self.calls():
            for forbidden in ("pane split", "tab create", "workspace create", "pane run"):
                self.assertFalse(line.startswith(forbidden), line)

    # --- successful forks
    def test_right(self):
        r = self.fork("claude-pane", "right")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertCalled("pane split --pane w1:p2 --direction right --cwd /work --focus")
        self.assertCalled("pane run w1:p9 claude --resume sess-123 --fork-session")
        self.assertCalled("pane rename w1:p9 ⑂ my tab")

    def test_down(self):
        self.fork("claude-pane", "down")
        self.assertCalled("pane split --pane w1:p2 --direction down --cwd /work --focus")
        self.assertCalled("pane run w1:p9 claude --resume sess-123 --fork-session")
        self.assertCalled("pane rename w1:p9 ⑂ my tab")

    def test_tab(self):
        self.fork("claude-pane", "tab")
        self.assertCalled("tab create --cwd /work --focus")
        self.assertCalled("pane run w1:p9 claude --resume sess-123 --fork-session")
        self.assertCalled("pane rename w1:p9 ⑂ my tab")

    def test_workspace(self):
        self.fork("claude-pane", "workspace")
        self.assertCalled("workspace create --cwd /work --focus")
        self.assertCalled("pane run w9:p1 claude --resume sess-123 --fork-session")
        self.assertCalled("pane rename w9:p1 ⑂ my tab")

    # --- refusals: notify, exit non-zero, create nothing
    def assertRefused(self, r):
        self.assertNotEqual(r.returncode, 0)
        self.assertTrue(any(c.startswith("notification show") for c in self.calls()))
        self.assertNothingCreated()

    def test_refuses_non_claude_pane(self):
        self.assertRefused(self.fork("shell-pane", "right"))

    def test_refuses_missing_session_id(self):
        self.assertRefused(self.fork("no-session", "right"))

    def test_refuses_missing_transcript(self):
        self.assertRefused(self.fork("no-transcript", "right"))

    def test_refuses_unsafe_session_id(self):
        self.assertRefused(self.fork("bad-session", "right"))

    def test_bad_target_is_a_usage_error(self):
        for args in (["sideways"], []):
            with self.subTest(args=args):
                self.assertEqual(self.fork("claude-pane", *args).returncode, 2)
                self.assertEqual(self.calls(), [])

    def test_unreadable_herdr_reply_is_reported(self):
        self.mode = "garbage"
        self.assertRefused(self.fork("claude-pane", "right"))


if __name__ == "__main__":
    unittest.main()
