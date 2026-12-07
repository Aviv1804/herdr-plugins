"""The agents this plugin can fork, and the command that forks each one."""
import re
from collections.abc import Callable

from herdr_client import Pane


BuildForkCommand = Callable[[Pane], str]

PLAIN_WORD = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_-]*")


class ForkError(Exception):
    """The pane cannot be forked; the message is shown to the user."""


def build_claude_fork_command(pane: Pane) -> str:
    """Build the command that forks a Claude Code session.

    Args:
        pane: The pane running Claude Code.

    Returns:
        The shell command.

    Raises:
        ForkError: The pane has no usable Claude session ID.
    """
    session = pane.agent_session
    if session is None or session.kind != "id":
        raise ForkError("No Claude session ID for this pane. Is the herdr integration installed?")
    if not PLAIN_WORD.fullmatch(session.value):
        raise ForkError("This pane's Claude session ID has unexpected characters.")
    return f"claude --resume {session.value} --fork-session"


FORK_COMMANDS: dict[str, BuildForkCommand] = {
    "claude": build_claude_fork_command,
}


def get_fork_command(pane: Pane) -> str:
    """Build the command that forks the agent session in a pane.

    Args:
        pane: The pane to fork.

    Returns:
        The shell command.

    Raises:
        ForkError: The agent cannot be forked, or its command cannot be built.
    """
    build = FORK_COMMANDS.get(pane.agent)
    if build is None:
        raise ForkError("This pane is not running a forkable agent.")
    return build(pane)
