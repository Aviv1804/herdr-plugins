"""The fork command of each agent that can be forked. Each agent's module has a fork_command(agent) function."""
from collections.abc import Callable

from herdr_client import AgentInfo

from . import claude
from .exceptions import NotForkableError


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
        NotForkableError: The agent cannot be forked, or its command cannot be built.
    """
    build = FORK_COMMANDS.get(agent.agent)
    if build is None:
        raise NotForkableError(f"Forking {agent.display_agent or agent.agent} is not supported.")
    return build(agent)
