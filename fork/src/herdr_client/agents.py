"""What we know about the agents that run in panes.

To make another agent forkable, write a class with a fork() method and add it to
FORKABLE_AGENTS under the agent name herdr reports.
"""
import os
import re
from pathlib import Path
from typing import ClassVar, Protocol


class NotForkable(Exception):
    """The session cannot be forked; the message is shown to the user."""


class Forkable(Protocol):
    def fork(self) -> list[str]:
        """The command that starts a fork of the session, or raise NotForkable."""


class Claude:
    _SAFE_ID: ClassVar[re.Pattern[str]] = re.compile(r"^[A-Za-z0-9_-]+$")

    def __init__(self, session_id: str | None):
        self._session_id = session_id

    def fork(self) -> list[str]:
        session = self._session_id
        if not session:
            raise NotForkable("No session ID for this pane. Is the herdr Claude integration installed?")
        if not self._SAFE_ID.match(session):
            raise NotForkable("Session ID has unexpected characters.")
        root = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
        if not any((root / "projects").glob(f"*/{session}.jsonl")):
            raise NotForkable("This session has no transcript yet (send a message first).")
        return ["claude", "--resume", session, "--fork-session"]


FORKABLE_AGENTS: dict[str, type] = {"claude": Claude}
