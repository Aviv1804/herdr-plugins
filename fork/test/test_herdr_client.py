"""Tests for the Herdr client against a stub herdr binary."""
import json
import os
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))

from herdr_client import AgentInfo, AgentSession, HerdrClient, HerdrClientError, Pane, Placement  # noqa: E402

STUB = str(HERE / ("stub_herdr.cmd" if os.name == "nt" else "stub_herdr.py"))
SESSION = AgentSession(agent="claude", kind="id", value="0f8fad5b-d9cb-469f-a165-70867728950e", source="herdr:claude")
SOURCE = Pane(pane_id="w1:p2", tab_id="w1:t1", workspace_id="w1", cwd="/work",
              agent=AgentInfo(agent="claude", status="working", session=SESSION, display_agent="Claude Code"))
CURRENT = ('{"result":{"pane":{"pane_id":"w1:p2","tab_id":"w1:t1","workspace_id":"w1","cwd":"/work",'
           '"agent":"claude","agent_status":"working","display_agent":"Claude Code",'
           '"agent_session":{"agent":"claude","kind":"id","value":"0f8fad5b-d9cb-469f-a165-70867728950e","source":"herdr:claude"}}}}')


class ClientTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.log = Path(tmp.name) / "log"
        self.log.write_text("")
        current = self.current = Path(tmp.name) / "current.json"
        current.write_text(CURRENT)
        # If the stub were bypassed, a real herdr must not reach a running server.
        env = mock.patch.dict(os.environ, HERDR_SOCKET_PATH=str(Path(tmp.name) / "no-server.sock"), STUB_LOG=str(self.log), STUB_CURRENT=str(current), STUB_MODE="", STUB_FAIL="", STUB_PROCESS_INFO="")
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
                    "pane process-info --pane w1:p2",
                    call,
                    f"pane rename {pane_id} ⑂ my tab",
                    f"pane run {pane_id} echo 'a b'",
                ])

    def test_a_pane_without_an_agent_is_read(self):
        self.current.write_text(CURRENT.replace('"agent":"claude","agent_status"', '"agent":null,"agent_status"'))
        self.assertIsNone(self.herdr_client.current_pane().agent)

    def test_an_agent_without_a_session_is_read(self):
        session = '{"agent":"claude","kind":"id","value":"%s","source":"herdr:claude"}' % SESSION.value
        self.assertIn(session, CURRENT)
        self.current.write_text(CURRENT.replace(session, "null"))
        self.assertEqual(self.herdr_client.current_pane().agent,
                         AgentInfo(agent="claude", status="working", session=None, display_agent="Claude Code"))

    def test_missing_or_odd_agent_fields_do_not_fail(self):
        # Whether the agent can be forked is decided by the caller, not while reading the pane.
        cases = {
            "no agent fields": (CURRENT[:CURRENT.index(',"agent":"claude"')] + "}}}",
                                None),
            "an agent that is not a name": (CURRENT.replace('"agent":"claude","agent_status"', '"agent":7,"agent_status"'),
                                            None),
            "session without source": (CURRENT.replace(',"source":"herdr:claude"', ""),
                                       replace(SOURCE.agent, session=replace(SESSION, source=None))),
            "session that is not an object": (CURRENT.replace(
                '"agent_session":{"agent":"claude","kind":"id","value":"%s","source":"herdr:claude"}' % SESSION.value,
                '"agent_session":["x"]'), replace(SOURCE.agent, session=None)),
        }
        for name, (reply, agent) in cases.items():
            with self.subTest(name):
                self.current.write_text(reply)
                self.assertEqual(self.herdr_client.current_pane().agent, agent)

    def test_pane_without_a_directory_raises(self):
        self.current.write_text(CURRENT.replace('"cwd":"/work"', '"cwd":null'))
        with self.assertRaises(HerdrClientError):
            self.herdr_client.current_pane()

    def test_create_pane_without_a_new_pane_in_the_reply_raises(self):
        os.environ["STUB_MODE"] = "empty"
        for placement in Placement:
            with self.subTest(placement=placement):
                with self.assertRaisesRegex(HerdrClientError, "new pane"):
                    self.herdr_client.create_pane(replace(SOURCE, foreground_cwd="/work"), placement,
                                                  "title", "command")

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

    def process_info(self, *processes):
        os.environ["STUB_PROCESS_INFO"] = json.dumps(
            {"result": {"process_info": {"shell_pid": 1, "foreground_processes": list(processes)}}})

    def split_call(self):
        self.herdr_client.create_pane(SOURCE, Placement.RIGHT, "title", "command")
        return next(c for c in self.calls() if c.startswith("pane split"))

    def test_without_foreground_cwd_the_agent_process_gives_the_directory(self):
        # herdr on Windows never reports foreground_cwd.
        self.process_info({"pid": 2, "cwd": "/work/tree"})
        self.assertIn("--cwd /work/tree --focus", self.split_call())

    def test_the_shell_process_does_not_give_the_directory(self):
        # PowerShell's process directory does not follow cd, so the pane's cwd is better.
        for processes in ([{"pid": 1, "cwd": "/stale"}], [{"pid": 2}], []):
            with self.subTest(processes=processes):
                self.log.write_text("")
                self.process_info(*processes)
                self.assertIn("--cwd /work --focus", self.split_call())

    def test_foreground_cwd_needs_no_process_info(self):
        self.herdr_client.create_pane(replace(SOURCE, foreground_cwd="/fg"), Placement.RIGHT, "title", "command")
        self.assertNotIn("pane process-info --pane w1:p2", self.calls())

    def test_an_unexpected_process_info_reply_raises_before_creating_anything(self):
        os.environ["STUB_PROCESS_INFO"] = '{"result":{}}'
        with self.assertRaisesRegex(HerdrClientError, "process-info"):
            self.herdr_client.create_pane(SOURCE, Placement.RIGHT, "title", "command")
        self.assertEqual(self.calls(), ["pane process-info --pane w1:p2"])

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
