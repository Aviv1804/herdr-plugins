"""The agents this plugin can fork, and the command that forks each one.

To add an agent, write a function that builds its command from the pane and list
it in FORK_COMMANDS under the agent name herdr reports. The command is typed into
a shell, so quote it (shlex.join).
"""
import shlex
from collections.abc import Callable

from herdr_client import Pane


BuildForkCommand = Callable[[Pane], str]


class ForkError(Exception):
    """The pane cannot be forked; the message is shown to the user."""


FORK_COMMANDS: dict[str, BuildForkCommand] = {
    "claude": lambda pane: build_claude_fork_command(pane),
}


def build_claude_fork_command(pane: Pane) -> str:
    """Build the command that forks a Claude Code session.

    Args:
        pane: The pane running Claude Code.

    Returns:
        The shell command.

    Raises:
        ForkError: The pane has no Claude session ID.
    """
    session = pane.agent_session
    if session is None or session.kind != "id":
        raise ForkError("No Claude session ID for this pane. Is the herdr integration installed?")
    return shlex.join(["claude", "--resume", session.value, "--fork-session"])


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
