"""Tests for choosing an agent's fork command."""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import fork_commands  # noqa: E402
from fork_commands import NotForkableError, claude, get_fork_command  # noqa: E402
from herdr_client import AgentInfo  # noqa: E402


class GetForkCommandTest(unittest.TestCase):
    def test_an_agent_without_a_fork_command_is_refused(self):
        for display_agent, name in ((None, "some-agent"), ("Some Agent", "Some Agent")):
            with self.subTest(display_agent=display_agent):
                with self.assertRaisesRegex(NotForkableError, f"Forking {name} is not supported"):
                    get_fork_command(AgentInfo(agent="some-agent", status="idle", session=None,
                                                    display_agent=display_agent))

    def test_an_agent_builds_its_command_from_its_info(self):
        agent = AgentInfo(agent="other", status="blocked", session=None)
        with mock.patch.dict(fork_commands.FORK_COMMANDS, {"other": lambda a: f"other fork {a.agent} {a.status}"}):
            self.assertEqual(get_fork_command(agent), "other fork other blocked")

    def test_claude_is_forkable(self):
        self.assertIs(fork_commands.FORK_COMMANDS["claude"], claude.fork_command)


if __name__ == "__main__":
    unittest.main()
