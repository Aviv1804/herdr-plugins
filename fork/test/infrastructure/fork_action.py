"""Forking as a user does: the pane a fork starts from, the fork key, and where the fork opened."""
import pytest
from herdr_client import Placement
from infrastructure.herdr_harness import HerdrHarness
from infrastructure.herdr_pane import AgentPane

QUESTION = "The secret word is BANANA42."
"""The first message a forkable pane's agent answered."""


@pytest.fixture
def forkable_pane(herdr_harness: HerdrHarness) -> AgentPane:
    """An agent pane that already answered QUESTION, with its agent running in a folder of its own."""
    pane = herdr_harness.open_agent_pane("tree")
    herdr_harness.send_message(pane, QUESTION)
    return pane


def press_fork(herdr_harness: HerdrHarness, placement: Placement) -> AgentPane:
    """Press the fork key for a placement, as a user does, and return the fork's pane once its agent is ready.

    The plugin must succeed and open exactly one pane.
    """
    log, opened = herdr_harness.run_plugin_action(f"fork-{placement}")
    assert log["exit_code"] == 0, log
    [fork] = opened
    assert isinstance(fork, AgentPane), "the fork runs no agent"
    return fork


def detect_fork_placement(herdr_harness: HerdrHarness, source: AgentPane, fork: AgentPane) -> Placement | None:
    """Detect where a fork really opened, by comparing its pane with its source's in Herdr.

    Returns:
        The placement, or None if the fork is in the source's tab but neither directly right of it nor below it.
    """
    source_info = herdr_harness.run_herdr_command("pane", "get", source.pane_id)["pane"]
    fork_info = herdr_harness.run_herdr_command("pane", "get", fork.pane_id)["pane"]
    if fork_info["workspace_id"] != source_info["workspace_id"]:
        return Placement.WORKSPACE
    if fork_info["tab_id"] != source_info["tab_id"]:
        return Placement.TAB

    layout = herdr_harness.run_herdr_command("pane", "layout", "--pane", source.pane_id)["layout"]
    position = {pane["pane_id"]: pane["rect"] for pane in layout["panes"]}
    is_right = position[fork.pane_id]["x"] > position[source.pane_id]["x"]
    is_below = position[fork.pane_id]["y"] > position[source.pane_id]["y"]
    if is_right and not is_below:
        return Placement.RIGHT
    if is_below and not is_right:
        return Placement.DOWN
    return None
