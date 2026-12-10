"""The fork command of each agent that can be forked. Each agent's module has a fork_command(agent) function."""
from collections.abc import Callable

from herdr_client import AgentInfo

from . import claude
from .exceptions import NotForkableError, UnsupportedAgentError

__all__ = ["FORK_COMMANDS", "NotForkableError", "get_fork_command"]

FORK_COMMANDS: dict[str, Callable[[AgentInfo], str]] = {
    "claude": claude.fork_command,
}


def get_fork_command(agent: AgentInfo) -> str:
    """Build the command that forks an agent's session.

    Args:
        agent: The agent in the pane to fork.

    Returns:
        The shell command.

    Raises:
        UnsupportedAgentError: The agent has no fork command.
        NotForkableError: The agent's own checks refuse the fork.
    """
    build = FORK_COMMANDS.get(agent.agent)
    if build is None:
        raise UnsupportedAgentError(agent.agent)
    return build(agent)
