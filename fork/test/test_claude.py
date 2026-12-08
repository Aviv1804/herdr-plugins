"""Tests for forking a Claude Code session."""
import os
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from fork_commands import NotForkableError, claude  # noqa: E402
from herdr_client import AgentInfo, AgentSession  # noqa: E402

ID = "0f8fad5b-d9cb-469f-a165-70867728950e"


def agent(value=ID, kind="id"):
    session = None if value is None else AgentSession(agent="claude", kind=kind, value=value, source="herdr:claude")
    return AgentInfo(agent="claude", status="idle", session=session)


class ClaudeTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.projects = self.home / ".claude" / "projects"
        (self.projects / "-work").mkdir(parents=True)
        self.save(ID)
        env = mock.patch.dict(os.environ, CLAUDE_CONFIG_DIR=str(self.home / ".claude"))
        env.start()
        self.addCleanup(env.stop)

    def save(self, session_id, project="-work"):
        (self.projects / project).mkdir(exist_ok=True)
        (self.projects / project / f"{session_id}.jsonl").write_text("{}\n")

    def test_fork_command(self):
        self.assertEqual(claude.fork_command(agent()), f"claude --resume {ID} --fork-session")

    def test_an_upper_case_uuid_is_accepted(self):
        self.save(ID.upper())
        self.assertEqual(claude.fork_command(agent(ID.upper())), f"claude --resume {ID.upper()} --fork-session")

    def test_a_session_id_is_needed(self):
        for value, kind in ((None, "id"), ("/s/1.jsonl", "path")):
            with self.subTest(value=value, kind=kind):
                with self.assertRaisesRegex(NotForkableError, "No Claude session ID"):
                    claude.fork_command(agent(value, kind))

    def test_a_session_with_missing_fields_or_of_another_agent_is_refused(self):
        full = AgentSession(agent="claude", kind="id", value=ID, source="herdr:claude")
        for session in (replace(full, value=None), replace(full, kind=None), replace(full, agent=None),
                        replace(full, agent="codex")):
            with self.subTest(session=session):
                with self.assertRaisesRegex(NotForkableError, "No Claude session ID"):
                    claude.fork_command(AgentInfo(agent="claude", status="idle", session=session))

    def test_a_session_without_a_source_is_forked(self):
        session = AgentSession(agent="claude", kind="id", value=ID, source=None)
        self.assertEqual(claude.fork_command(AgentInfo(agent="claude", status=None, session=session)),
                         f"claude --resume {ID} --fork-session")

    def test_a_session_id_that_is_not_a_uuid_is_refused(self):
        # The ID is typed into the shell unquoted, so nothing else may get through.
        for value in ("x; rm -rf ~", "a&calc", "$(id)", "%PATH%", "a b", "a'b", 'a"b', "--help", "", "*",
                      "sess-123", ID + "\n", ID + ";id", "\n" + ID, ID[:-1] + "g", "{" + ID + "}"):
            with self.subTest(value=value):
                with self.assertRaisesRegex(NotForkableError, "not a UUID"):
                    claude.fork_command(agent(value))

    def test_a_session_without_messages_is_refused(self):
        # Claude saves the transcript at the first message, and cannot resume a session before it.
        with self.assertRaisesRegex(NotForkableError, "no messages yet"):
            claude.fork_command(agent("11111111-2222-3333-4444-555555555555"))

    def test_the_transcript_is_found_in_any_project_folder(self):
        moved = "11111111-2222-3333-4444-555555555555"
        self.save(moved, "-elsewhere")
        self.assertEqual(claude.fork_command(agent(moved)), f"claude --resume {moved} --fork-session")

    def test_without_a_projects_folder_the_fork_is_not_refused(self):
        # Claude may keep its sessions somewhere the plugin cannot see; then claude reports it.
        new = "11111111-2222-3333-4444-555555555555"
        with mock.patch.dict(os.environ, CLAUDE_CONFIG_DIR=str(self.home / "nowhere")):
            self.assertEqual(claude.fork_command(agent(new)), f"claude --resume {new} --fork-session")

    def test_without_claude_config_dir_the_home_folder_is_used(self):
        with mock.patch.dict(os.environ, CLAUDE_CONFIG_DIR=""), \
                mock.patch.object(Path, "home", return_value=self.home):
            with self.assertRaisesRegex(NotForkableError, "no messages yet"):
                claude.fork_command(agent("11111111-2222-3333-4444-555555555555"))
            self.assertEqual(claude.fork_command(agent()), f"claude --resume {ID} --fork-session")


if __name__ == "__main__":
    unittest.main()
