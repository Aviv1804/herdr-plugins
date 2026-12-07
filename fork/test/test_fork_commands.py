"""Tests for building the fork command of the agent in a pane."""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import fork_commands  # noqa: E402
from fork_commands import ForkError, get_fork_command  # noqa: E402
from herdr_client import AgentSession, Pane  # noqa: E402


def pane(agent, value="sess-123", kind="id"):
    session = None if value is None else AgentSession(kind=kind, value=value)
    return Pane(pane_id="w1:p2", tab_id="w1:t1", workspace_id="w1", cwd="/work", agent=agent, agent_session=session)


class ForkCommandTest(unittest.TestCase):
    def test_claude(self):
        self.assertEqual(get_fork_command(pane("claude")), "claude --resume sess-123 --fork-session")

    def test_agents_without_a_fork_command_are_refused(self):
        for agent in (None, "some-other-agent"):
            with self.subTest(agent=agent):
                with self.assertRaisesRegex(ForkError, "forkable"):
                    get_fork_command(pane(agent))

    def test_an_agent_builds_its_command_from_the_pane(self):
        with mock.patch.dict(fork_commands.FORK_COMMANDS, {"other": lambda p: f"other fork {p.cwd} {p.pane_id}"}):
            self.assertEqual(get_fork_command(pane("other", None)), "other fork /work w1:p2")

    def test_claude_needs_a_session_id(self):
        for value, kind in ((None, "id"), ("/s/1.json", "path")):
            with self.subTest(value=value, kind=kind):
                with self.assertRaisesRegex(ForkError, "Claude session ID"):
                    get_fork_command(pane("claude", value, kind))

    def test_a_session_id_that_a_shell_could_read_as_more_than_a_word_is_refused(self):
        # No quoting works in sh, PowerShell and cmd alike, so only plain IDs are typed.
        for value in ("x; rm -rf ~", "a&calc", "a|b", "$(id)", "%PATH%", "a b", "a'b", 'a"b', "a\nb", "abc\n",
                      "--help", ""):
            with self.subTest(value=value):
                with self.assertRaisesRegex(ForkError, "unexpected characters"):
                    get_fork_command(pane("claude", value))

    def test_a_uuid_session_id_is_typed_as_is(self):
        value = "29e1d215-efe0-42f2-90bc-96d0450c24da"
        self.assertEqual(get_fork_command(pane("claude", value)), f"claude --resume {value} --fork-session")


if __name__ == "__main__":
    unittest.main()
