"""Behavior tests for fork.py against a stub herdr. No real herdr or claude needed."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
FORK = HERE.parent / "src" / "fork.py"
STUB = HERE / ("stub_herdr.cmd" if os.name == "nt" else "stub_herdr.py")


class ForkTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.log = self.tmp / "log"
        self.log.write_text("")
        (self.tmp / "claude" / "projects" / "-work").mkdir(parents=True)
        (self.tmp / "claude" / "projects" / "-work" / "0f8fad5b-d9cb-469f-a165-70867728950e.jsonl").write_text("{}\n")

    def fork(self, fixture, *args):
        env = dict(
            os.environ,
            HERDR_BIN_PATH=str(STUB),
            # If the stub were bypassed, a real herdr must not reach a running server.
            HERDR_SOCKET_PATH=str(self.tmp / "no-server.sock"),
            CLAUDE_CONFIG_DIR=str(self.tmp / "claude"),
            STUB_LOG=str(self.log),
            STUB_MODE=getattr(self, "mode", ""),
            STUB_CURRENT=str(getattr(self, "current", None) or HERE / "fixtures" / f"{fixture}.json"),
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
        self.assertCalled("pane run w1:p9 claude --resume 0f8fad5b-d9cb-469f-a165-70867728950e --fork-session")
        self.assertCalled("pane rename w1:p9 ⑂")

    def test_down(self):
        self.fork("claude-pane", "down")
        self.assertCalled("pane split --pane w1:p2 --direction down --cwd /work --focus")
        self.assertCalled("pane run w1:p9 claude --resume 0f8fad5b-d9cb-469f-a165-70867728950e --fork-session")
        self.assertCalled("pane rename w1:p9 ⑂")

    def test_tab(self):
        self.fork("claude-pane", "tab")
        self.assertCalled("tab create --workspace w1 --cwd /work --focus")
        self.assertCalled("pane run w1:p9 claude --resume 0f8fad5b-d9cb-469f-a165-70867728950e --fork-session")
        self.assertCalled("pane rename w1:p9 ⑂")

    def test_workspace(self):
        self.fork("claude-pane", "workspace")
        self.assertCalled("workspace create --cwd /work --focus")
        self.assertCalled("pane run w9:p1 claude --resume 0f8fad5b-d9cb-469f-a165-70867728950e --fork-session")
        self.assertCalled("pane rename w9:p1 ⑂")

    # --- the new pane is named after the source pane
    def title_of_fork(self, **pane_fields):
        reply = json.loads((HERE / "fixtures" / "claude-pane.json").read_text(encoding="utf-8"))
        reply["result"]["pane"].update(pane_fields)
        self.current = self.tmp / "current.json"
        self.current.write_text(json.dumps(reply), encoding="utf-8")
        self.log.write_text("")
        self.fork("claude-pane", "right")
        return [c.removeprefix("pane rename w1:p9 ") for c in self.calls() if c.startswith("pane rename")]

    def test_title_is_the_marker_and_the_pane_name(self):
        self.assertEqual(self.title_of_fork(label="api work"), ["\u2442 api work"])

    def test_title_of_an_unnamed_pane_is_the_marker(self):
        self.assertEqual(self.title_of_fork(label=None, terminal_title_stripped="fix-login"), ["\u2442"])

    def test_forking_a_fork_adds_another_marker(self):
        # By design: the markers show how many forks deep a pane is.
        self.assertEqual(self.title_of_fork(label="\u2442 api work"), ["\u2442 \u2442 api work"])

    def test_a_failure_is_written_to_stderr(self):
        self.mode = "garbage"
        self.assertIn("fork.py: unreadable response", self.fork("claude-pane", "right").stderr)

    # --- refusals: notify, exit non-zero, create nothing
    def assertRefused(self, r):
        self.assertNotEqual(r.returncode, 0)
        self.assertTrue(any(c.startswith("notification show Fork not started --body ") for c in self.calls()),
                        self.calls())
        self.assertNothingCreated()

    def test_the_notification_gives_the_reason(self):
        self.fork("shell-pane", "right")
        self.assertCalled("notification show Fork not started --body This pane is not running an agent.")

    def test_refuses_a_session_without_messages(self):
        (self.tmp / "claude" / "projects" / "-work" / "0f8fad5b-d9cb-469f-a165-70867728950e.jsonl").unlink()
        self.assertRefused(self.fork("claude-pane", "right"))
        self.assertTrue(any("no messages yet" in c for c in self.calls()))

    def test_refuses_unsupported_pane(self):
        self.assertRefused(self.fork("shell-pane", "right"))

    def test_refuses_a_session_id_that_a_shell_could_run(self):
        self.assertRefused(self.fork("bad-session", "right"))

    def test_refuses_missing_session_id(self):
        self.assertRefused(self.fork("no-session", "right"))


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
