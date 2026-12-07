"""Tests for what a pane says about forking its agent."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from herdr_client.agents import NotForkable  # noqa: E402
from herdr_client.client import Pane  # noqa: E402


def pane(agent, session_id="sess-123"):
    return Pane(id="w1:p2", tab_id="w1:t1", cwd="/work", agent=agent, session_id=session_id)


class ForkableTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        project = Path(tmp.name) / "projects" / "-work"
        project.mkdir(parents=True)
        (project / "sess-123.jsonl").write_text("")
        env = mock.patch.dict(os.environ, CLAUDE_CONFIG_DIR=tmp.name)
        env.start()
        self.addCleanup(env.stop)

    def test_claude_pane_gives_the_fork_command(self):
        self.assertEqual(pane("claude").forkable.fork(), ["claude", "--resume", "sess-123", "--fork-session"])

    def test_other_panes_are_not_forkable(self):
        for agent in (None, "some-other-agent"):
            with self.subTest(agent=agent):
                self.assertIsNone(pane(agent).forkable)

    def test_claude_session_that_cannot_be_forked_raises(self):
        for session_id in (None, "x; rm -rf ~", "no-transcript"):
            with self.subTest(session_id=session_id):
                with self.assertRaises(NotForkable):
                    pane("claude", session_id).forkable.fork()


if __name__ == "__main__":
    unittest.main()
