"""The panes of a test's Herdr, as plain data. HerdrHarness does everything with them."""
from dataclasses import dataclass


@dataclass(frozen=True)
class HerdrPane:
    """A pane in the test's Herdr, whatever runs in it."""

    pane_id: str


@dataclass(frozen=True)
class AgentPane(HerdrPane):
    """A pane running the agent, as it was when the harness returned it."""

    session_id: str | None
    """The agent's session, or None without Herdr's integration for the agent."""
    agent_folder: str | None
    """The folder the agent runs in, which can differ from its shell's."""
