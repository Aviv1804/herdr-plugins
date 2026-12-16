"""Tests of Claude's fork command against what the real Claude saves, in a real Herdr."""
import pytest
from fork_commands import get_fork_command
from fork_commands.exceptions import EmptySessionError
from herdr_client import AgentInfo, HerdrClient
from infrastructure.agents.claude.agent import ClaudeAgent
from infrastructure.herdr_harness import HerdrHarness
from infrastructure.herdr_pane import AgentPane
from infrastructure.herdr_server import find_herdr


def read_agent_info(pane: AgentPane) -> AgentInfo | None:
    """Read a pane's agent as the plugin does, through Herdr."""
    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setenv("HERDR_PANE_ID", pane.pane_id)
        return HerdrClient(find_herdr()).get_current_pane().agent


class TestClaudeSavedConversation:
    """A Claude session can be forked once it has a message."""

    @pytest.fixture(params=[
        pytest.param(ClaudeAgent(), id="default folder"),
        pytest.param(ClaudeAgent(config_dir="claude-config"), id="CLAUDE_CONFIG_DIR"),
    ])
    def agent(self, request: pytest.FixtureRequest) -> ClaudeAgent:
        """Replaces the shared agent fixture: Claude with each folder it can use."""
        return request.param

    def test_a_session_is_refused_without_a_message_and_forked_with_one(
        self, herdr_harness: HerdrHarness, forkable_pane: AgentPane,
    ):
        empty_pane = herdr_harness.open_agent_pane()

        with pytest.raises(EmptySessionError):
            get_fork_command(read_agent_info(empty_pane))

        assert forkable_pane.session_id in get_fork_command(read_agent_info(forkable_pane))
