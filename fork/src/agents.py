"""The agents this plugin can fork, and the command that forks each one.

To add an agent, write a function that builds its command from the pane and list
it in FORK_COMMANDS under the agent name herdr reports. The command is typed into
a shell, so quote it (shlex.join).
"""
import shlex
from collections.abc import Callable

from herdr_client.client import Pane


class ForkError(Exception):
    """The pane cannot be forked; the message is shown to the user."""


class UnsupportedAgent(ForkError):
    """The pane runs no agent, or one without a fork command."""


class MissingValue(ForkError):
    """herdr did not report a usable value that the fork command needs."""


def session_id(pane: Pane) -> str:
    """Get the ID of the agent session in a pane.

    Args:
        pane: The pane.

    Returns:
        The session ID.

    Raises:
        MissingValue: herdr reports no session ID, or one with control characters.
    """
    session = pane.agent_session
    # Quoting cannot contain control characters in a command typed into a shell.
    if not session or session.kind != "id" or not session.value or not session.value.isprintable():
        raise MissingValue(f"No usable session ID for this pane. Is the herdr {pane.agent} integration installed?")
    return session.value


def claude(pane: Pane) -> str:
    """Build the command that forks a Claude Code session.

    Args:
        pane: The pane running Claude Code.

    Returns:
        The shell command.

    Raises:
        MissingValue: The pane has no usable session ID.
    """
    return shlex.join(["claude", "--resume", session_id(pane), "--fork-session"])


FORK_COMMANDS: dict[str, Callable[[Pane], str]] = {
    "claude": claude,
}


def fork_command(pane: Pane) -> str:
    """Build the command that forks the agent session in a pane.

    Args:
        pane: The pane to fork.

    Returns:
        The shell command.

    Raises:
        UnsupportedAgent: The pane runs no agent, or one without a fork command.
        MissingValue: herdr did not report a value the command needs.
    """
    build = FORK_COMMANDS.get(pane.agent)
    if build is None:
        raise UnsupportedAgent("This pane is not running a forkable agent.")
    return build(pane)
