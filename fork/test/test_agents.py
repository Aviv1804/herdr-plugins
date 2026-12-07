"""Tests for building the fork command of the agent in a pane."""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import agents  # noqa: E402
from agents import MissingValue, UnsupportedAgent, fork_command  # noqa: E402
from herdr_client.client import AgentSession, Pane  # noqa: E402


def pane(agent, value="sess-123", kind="id"):
    session = None if value is None else AgentSession(kind=kind, value=value)
    return Pane(id="w1:p2", tab_id="w1:t1", cwd="/work", agent=agent, agent_session=session)


class ForkCommandTest(unittest.TestCase):
    def register(self, template):
        patch = mock.patch.dict(agents.FORK_COMMANDS, {"other": template})
        patch.start()
        self.addCleanup(patch.stop)

    def test_claude(self):
        self.assertEqual(fork_command(pane("claude")), ["claude", "--resume", "sess-123", "--fork-session"])

    def test_agents_without_a_fork_command_are_unsupported(self):
        for agent in (None, "some-other-agent"):
            with self.subTest(agent=agent):
                with self.assertRaises(UnsupportedAgent):
                    fork_command(pane(agent))

    def test_an_agent_can_use_a_different_value(self):
        self.register(["other", "fork", "{session_path}"])
        self.assertEqual(fork_command(pane("other", "/s/1.json", "path")), ["other", "fork", "/s/1.json"])

    def test_an_agent_can_use_several_values(self):
        self.register(["other", "--from={session_id}", "--dir", "{cwd}"])
        self.assertEqual(fork_command(pane("other")), ["other", "--from=sess-123", "--dir", "/work"])

    def test_an_agent_that_needs_no_session(self):
        self.register(["other", "--fork-last"])
        self.assertEqual(fork_command(pane("other", None)), ["other", "--fork-last"])

    def test_a_missing_value_is_named(self):
        for value, kind in ((None, "id"), ("", "id"), ("/s/1.json", "path")):
            with self.subTest(value=value, kind=kind):
                with self.assertRaisesRegex(MissingValue, "session_id"):
                    fork_command(pane("claude", value, kind))

    def test_values_with_control_characters_are_refused(self):
        # The command is typed into a shell, where quoting cannot contain these.
        for value in ("x\x03rm -rf ~", "x\nrm -rf ~"):
            with self.subTest(value=value):
                with self.assertRaises(MissingValue):
                    fork_command(pane("claude", value))


if __name__ == "__main__":
    unittest.main()
