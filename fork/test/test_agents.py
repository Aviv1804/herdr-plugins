"""Tests for choosing how to fork the agent in a pane."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from agents import get_forkable  # noqa: E402
from agents.forkable import NoSession, UnsupportedAgent  # noqa: E402
from herdr_client.client import AgentSession, Pane  # noqa: E402


def pane(agent, value="sess-123", kind="id"):
    session = None if value is None else AgentSession(kind=kind, value=value)
    return Pane(id="w1:p2", tab_id="w1:t1", cwd="/work", agent=agent, agent_session=session)


class GetForkableTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        project = Path(tmp.name) / "projects" / "-work"
        project.mkdir(parents=True)
        (project / "sess-123.jsonl").write_text("")
        (project / "Any Future.Format.jsonl").write_text("")
        env = mock.patch.dict(os.environ, CLAUDE_CONFIG_DIR=tmp.name)
        env.start()
        self.addCleanup(env.stop)

    def test_claude_pane_gives_the_fork_command(self):
        self.assertEqual(get_forkable(pane("claude")).fork(), ["claude", "--resume", "sess-123", "--fork-session"])

    def test_the_format_of_the_id_does_not_matter(self):
        self.assertIn("Any Future.Format", get_forkable(pane("claude", "Any Future.Format")).fork())

    def test_other_agents_are_unsupported(self):
        for agent in (None, "some-other-agent"):
            with self.subTest(agent=agent):
                with self.assertRaises(UnsupportedAgent):
                    get_forkable(pane(agent))

    def test_no_usable_session(self):
        for value, kind in ((None, "id"), ("sess-123", "path"), ("no-transcript", "id"), ("*", "id"),
                            ("../-work/sess-123", "id")):
            with self.subTest(value=value, kind=kind):
                with self.assertRaises(NoSession):
                    get_forkable(pane("claude", value, kind))


if __name__ == "__main__":
    unittest.main()
