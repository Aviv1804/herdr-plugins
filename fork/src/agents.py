"""The agents this plugin can fork, and the command that forks each one."""
import string

from herdr_client.client import Pane

# Keyed by the agent name herdr reports. To add an agent, add a line. A command can use
# any of {session_id}, {session_path} and {cwd}; see _values.
FORK_COMMANDS = {
    "claude": ["claude", "--resume", "{session_id}", "--fork-session"],
}


class ForkError(Exception):
    """The pane cannot be forked; the message is shown to the user."""


class UnsupportedAgent(ForkError):
    """The pane runs no agent, or one without a fork command."""


class MissingValue(ForkError):
    """herdr did not report a usable value that the fork command needs."""


def fork_command(pane: Pane) -> list[str]:
    """Build the command that forks the agent session in a pane.

    Args:
        pane: The pane to fork.

    Returns:
        The command and its arguments.

    Raises:
        UnsupportedAgent: The pane runs no agent, or one without a fork command.
        MissingValue: A value the command needs was not reported, or is unusable.
    """
    template = FORK_COMMANDS.get(pane.agent)
    if template is None:
        raise UnsupportedAgent("This pane is not running a forkable agent.")
    values = _values(pane)
    for name in _names(template):
        # The command is typed into a shell, where quoting cannot contain control characters.
        value = values.get(name)
        if not value or not value.isprintable():
            raise MissingValue(
                f"No usable {name} for this {pane.agent} pane. Is the herdr integration for it installed?"
            )
    return [part.format_map(values) for part in template]


def _values(pane: Pane) -> dict[str, str]:
    """What a fork command can use, from what herdr reports about the pane."""
    values = {"cwd": pane.cwd}
    if pane.agent_session:
        values[f"session_{pane.agent_session.kind}"] = pane.agent_session.value  # session_id or session_path
    return values


def _names(template: list[str]) -> list[str]:
    """The {placeholders} in a command."""
    return [name for part in template for _, name, _, _ in string.Formatter().parse(part) if name]
