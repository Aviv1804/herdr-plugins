"""What it means for an agent to be forkable."""
from typing import Protocol


class ForkError(Exception):
    """The pane cannot be forked; the message is shown to the user."""


class UnsupportedAgent(ForkError):
    """The pane runs no agent, or one this plugin cannot fork."""


class NoSession(ForkError):
    """The agent is supported, but there is no session to fork."""


class Forkable(Protocol):
    def fork(self) -> list[str]:
        """Build the command that starts a fork of the session.

        Returns:
            The command and its arguments.
        """
