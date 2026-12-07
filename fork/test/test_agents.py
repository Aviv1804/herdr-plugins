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
    def test_claude(self):
        self.assertEqual(fork_command(pane("claude")), "claude --resume sess-123 --fork-session")

    def test_agents_without_a_fork_command_are_unsupported(self):
        for agent in (None, "some-other-agent"):
            with self.subTest(agent=agent):
                with self.assertRaises(UnsupportedAgent):
                    fork_command(pane(agent))

    def test_an_agent_builds_its_command_from_the_pane(self):
        with mock.patch.dict(agents.FORK_COMMANDS, {"other": lambda p: f"other fork {p.cwd} {p.id}"}):
            self.assertEqual(fork_command(pane("other", None)), "other fork /work w1:p2")

    def test_claude_needs_a_session_id(self):
        for value, kind in ((None, "id"), ("", "id"), ("/s/1.json", "path")):
            with self.subTest(value=value, kind=kind):
                with self.assertRaises(MissingValue):
                    fork_command(pane("claude", value, kind))

    def test_the_session_id_cannot_run_shell_commands(self):
        self.assertEqual(fork_command(pane("claude", "x; rm -rf ~")),
                         "claude --resume 'x; rm -rf ~' --fork-session")
        # Quoting cannot contain control characters in a command typed into a shell.
        for value in ("x\x03rm -rf ~", "x\nrm -rf ~"):
            with self.subTest(value=value):
                with self.assertRaises(MissingValue):
                    fork_command(pane("claude", value))


if __name__ == "__main__":
    unittest.main()
