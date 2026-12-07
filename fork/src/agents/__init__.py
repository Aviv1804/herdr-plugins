"""The agents this plugin can fork.

To add one, write a class that takes a session ID and implements Forkable, then
list it in FORKABLE_AGENTS under the agent name herdr reports.
"""
from herdr_client.client import Pane

from .claude import Claude
from .forkable import Forkable, NoSession, UnsupportedAgent

FORKABLE_AGENTS = {"claude": Claude}


def get_forkable(pane: Pane) -> Forkable:
    """Get the way to fork the agent running in a pane.

    Args:
        pane: The pane to fork.

    Returns:
        The forkable session.

    Raises:
        UnsupportedAgent: The pane runs no agent, or one that cannot be forked.
        NoSession: The agent reports no session ID, or the session cannot be found.
    """
    agent = FORKABLE_AGENTS.get(pane.agent)
    if agent is None:
        raise UnsupportedAgent("This pane is not running a forkable agent.")
    if pane.agent_session is None or pane.agent_session.kind != "id":
        raise NoSession("No session ID for this pane. Is the herdr integration for this agent installed?")
    return agent(pane.agent_session.value)
