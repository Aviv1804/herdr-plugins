"""Forking Claude Code sessions."""
import os
from pathlib import Path

from .forkable import NoSession


class Claude:
    def __init__(self, session_id: str):
        """Hold a Claude Code session that can be forked.

        Args:
            session_id: The session ID herdr reports for the pane.

        Raises:
            NoSession: No transcript has that name.
        """
        root = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
        # Compare names instead of checking the ID's format, which is Claude's to change.
        if not any(t.stem == session_id for t in (root / "projects").glob("*/*.jsonl")):
            raise NoSession("This session has no transcript yet (send a message first).")
        self._session_id = session_id

    def fork(self) -> list[str]:
        """Build the command that starts a fork of the session.

        Returns:
            The command and its arguments.
        """
        return ["claude", "--resume", self._session_id, "--fork-session"]
