"""Fork a Claude Code session."""
import os
import re
from pathlib import Path

from herdr_client import AgentInfo, AgentSessionRefKind

from .exceptions import EmptySessionError, InvalidSessionIdError, NoSessionError

AGENT = "Claude"
UUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")


def fork_command(agent: AgentInfo) -> str:
    """Build the command that forks a Claude Code session.

    Args:
        agent: The Claude Code agent in the pane.

    Returns:
        The shell command.

    Raises:
        NoSessionError: herdr reports no Claude session ID.
        InvalidSessionIdError: The session ID is not a UUID.
        EmptySessionError: The session has no messages to fork.
    """
    session = agent.agent_session
    if session is None or session.agent != "claude" or session.kind is not AgentSessionRefKind.ID:
        raise NoSessionError(AGENT)
    if not UUID.fullmatch(session.value):
        raise InvalidSessionIdError(AGENT, session.value, expected="a UUID")
    if not _has_transcript(session.value):
        raise EmptySessionError(AGENT, session.value)
    return f"claude --resume {session.value} --fork-session"


def _has_transcript(session_id: str) -> bool:
    """Check whether Claude Code has saved a session, which it does at the first message.

    Args:
        session_id: The session ID, already checked to be a UUID.

    Returns:
        Whether the transcript exists. True when Claude's projects folder is missing, as
        Claude may keep it elsewhere and claude itself will report a missing session.
    """
    projects = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects"
    if not projects.is_dir():
        return True
    return any(projects.glob(f"*/{session_id}.jsonl"))
