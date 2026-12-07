"""Tests for the Herdr client against a stub herdr binary."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))

from herdr_client.client import Herdr, HerdrError, Pane, Target  # noqa: E402

STUB = str(HERE / "stub_herdr.py")
SOURCE = Pane(id="w1:p2", tab_id="w1:t1", cwd="/work", agent="claude", session_id="sess-123")
CURRENT = ('{"result":{"pane":{"pane_id":"w1:p2","tab_id":"w1:t1","cwd":"/work",'
           '"agent":"claude","agent_session":{"value":"sess-123"}}}}')


class ClientTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.log = Path(tmp.name) / "log"
        self.log.write_text("")
        current = Path(tmp.name) / "current.json"
        current.write_text(CURRENT)
        env = mock.patch.dict(os.environ, STUB_LOG=str(self.log), STUB_CURRENT=str(current), STUB_MODE="")
        env.start()
        self.addCleanup(env.stop)
        self.herdr = Herdr(STUB)

    def calls(self):
        return self.log.read_text(encoding="utf-8").splitlines()

    def test_current_pane(self):
        self.assertEqual(self.herdr.current_pane(), SOURCE)

    def test_open_pane_for_every_target(self):
        expected = {
            Target.RIGHT: ("w1:p9", "pane split --pane w1:p2 --direction right --cwd /work --focus"),
            Target.DOWN: ("w1:p9", "pane split --pane w1:p2 --direction down --cwd /work --focus"),
            Target.TAB: ("w1:p9", "tab create --cwd /work --focus"),
            Target.WORKSPACE: ("w9:p1", "workspace create --cwd /work --focus"),
        }
        for target, (pane_id, call) in expected.items():
            with self.subTest(target=target):
                self.assertEqual(self.herdr.open_pane(target, SOURCE), pane_id)
                self.assertIn(call, self.calls())

    def test_tab_label(self):
        self.assertEqual(self.herdr.tab_label("w1:t1"), "my tab")

    def test_run_shell_quotes_arguments(self):
        self.herdr.run("w1:p9", ["echo", "a b; rm -rf /"])
        self.assertIn("pane run w1:p9 echo 'a b; rm -rf /'", self.calls())

    def test_failing_command_raises(self):
        os.environ["STUB_MODE"] = "fail"
        with self.assertRaises(HerdrError):
            self.herdr.current_pane()

    def test_unreadable_reply_raises(self):
        os.environ["STUB_MODE"] = "garbage"
        with self.assertRaises(HerdrError):
            self.herdr.current_pane()

    def test_notify_never_raises(self):
        Herdr("/nonexistent/herdr").notify("title", "body")


if __name__ == "__main__":
    unittest.main()
