"""Fork a Claude Code session."""
import os
import re
from pathlib import Path

from herdr_client import AgentInfo

from .exceptions import NotForkableError

UUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")


def fork_command(agent: AgentInfo) -> str:
    """Build the command that forks a Claude Code session.

    Args:
        agent: The Claude Code agent in the pane.

    Returns:
        The shell command.

    Raises:
        NotForkableError: The pane has no usable session ID, or the session has no messages to fork.
    """
    session = agent.session
    # A session left by another agent, or reported without an ID, cannot be resumed by claude.
    if session is None or session.agent != "claude" or session.kind != "id" or session.value is None:
        raise NotForkableError("No Claude session ID for this pane. Is the herdr integration installed?")
    # A UUID is also one plain word in sh, PowerShell and cmd, so it is typed unquoted.
    if not UUID.fullmatch(session.value):
        raise NotForkableError("This pane's Claude session ID is not a UUID.")
    if not _has_transcript(session.value):
        raise NotForkableError("This Claude session has no messages yet. Send one, then fork.")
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
