"""Tests for the Herdr client against a stub herdr binary."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))

from herdr_client import AgentSession, HerdrClient, HerdrClientError, Pane, Placement  # noqa: E402

STUB = str(HERE / ("stub_herdr.cmd" if os.name == "nt" else "stub_herdr.py"))
SOURCE = Pane(pane_id="w1:p2", tab_id="w1:t1", workspace_id="w1", cwd="/work", agent="claude",
              agent_session=AgentSession(kind="id", value="sess-123"))
CURRENT = ('{"result":{"pane":{"pane_id":"w1:p2","tab_id":"w1:t1","workspace_id":"w1","cwd":"/work",'
           '"agent":"claude","agent_session":{"kind":"id","value":"sess-123"}}}}')


class ClientTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.log = Path(tmp.name) / "log"
        self.log.write_text("")
        current = self.current = Path(tmp.name) / "current.json"
        current.write_text(CURRENT)
        env = mock.patch.dict(os.environ, STUB_LOG=str(self.log), STUB_CURRENT=str(current), STUB_MODE="", STUB_FAIL="")
        env.start()
        self.addCleanup(env.stop)
        self.herdr_client = HerdrClient(STUB)

    def calls(self):
        return self.log.read_text(encoding="utf-8").splitlines()

    def test_current_pane(self):
        self.assertEqual(self.herdr_client.current_pane(), SOURCE)

    def test_create_pane_for_every_placement(self):
        expected = {
            Placement.RIGHT: ("w1:p9", "pane split --pane w1:p2 --direction right --cwd /work --focus"),
            Placement.DOWN: ("w1:p9", "pane split --pane w1:p2 --direction down --cwd /work --focus"),
            Placement.TAB: ("w1:p9", "tab create --workspace w1 --cwd /work --focus"),
            Placement.WORKSPACE: ("w9:p1", "workspace create --cwd /work --focus"),
        }
        for placement, (pane_id, call) in expected.items():
            with self.subTest(placement=placement):
                self.log.write_text("")
                self.assertEqual(self.herdr_client.create_pane(SOURCE, placement, "⑂ my tab", "echo 'a b'"), pane_id)
                self.assertEqual(self.calls(), [
                    call,
                    f"pane rename {pane_id} ⑂ my tab",
                    f"pane run {pane_id} echo 'a b'",
                ])

    def test_pane_without_a_directory_raises(self):
        self.current.write_text(CURRENT.replace('"cwd":"/work"', '"cwd":null'))
        with self.assertRaises(HerdrClientError):
            self.herdr_client.current_pane()

    def test_create_pane_without_a_new_pane_in_the_reply_raises(self):
        os.environ["STUB_MODE"] = "empty"
        for placement in Placement:
            with self.subTest(placement=placement):
                with self.assertRaisesRegex(HerdrClientError, "new pane"):
                    self.herdr_client.create_pane(SOURCE, placement, "title", "command")

    def test_a_failed_rename_or_run_closes_the_new_pane(self):
        for failing in ("pane rename", "pane run"):
            for placement, pane_id in ((Placement.RIGHT, "w1:p9"), (Placement.TAB, "w1:p9"),
                                       (Placement.WORKSPACE, "w9:p1")):
                with self.subTest(failing=failing, placement=placement):
                    os.environ["STUB_FAIL"] = failing
                    self.log.write_text("")
                    with self.assertRaises(HerdrClientError):
                        self.herdr_client.create_pane(SOURCE, placement, "title", "command")
                    self.assertTrue(self.calls()[-2].startswith(failing), self.calls())
                    self.assertEqual(self.calls()[-1], f"pane close {pane_id}")

    def test_a_failed_close_raises(self):
        os.environ["STUB_FAIL"] = "pane run,pane close"
        with self.assertRaisesRegex(HerdrClientError, "'close'"):
            self.herdr_client.create_pane(SOURCE, Placement.RIGHT, "title", "command")

    def test_the_new_pane_opens_where_the_agent_is_running(self):
        self.current.write_text(CURRENT.replace('"cwd":"/work"', '"cwd":"/work","foreground_cwd":"/work/tree"'))
        source = self.herdr_client.current_pane()
        for placement in Placement:
            with self.subTest(placement=placement):
                self.log.write_text("")
                self.herdr_client.create_pane(source, placement, "title", "command")
                self.assertIn("--cwd /work/tree --focus", self.calls()[0])

    def test_failing_command_raises(self):
        os.environ["STUB_MODE"] = "fail"
        with self.assertRaises(HerdrClientError):
            self.herdr_client.current_pane()

    def test_unreadable_reply_raises(self):
        os.environ["STUB_MODE"] = "garbage"
        with self.assertRaises(HerdrClientError):
            self.herdr_client.current_pane()

    def test_a_failed_notification_raises(self):
        with self.assertRaises(HerdrClientError):
            HerdrClient("/nonexistent/herdr").notify("title", "body")


if __name__ == "__main__":
    unittest.main()
