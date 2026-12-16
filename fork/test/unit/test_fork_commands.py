"""Tests for choosing an agent's fork command."""

import pytest
from fork_commands import get_fork_command
from fork_commands.exceptions import UnsupportedAgentError
from herdr_client import AgentInfo


def test_an_agent_without_a_fork_command_is_refused():
    with pytest.raises(UnsupportedAgentError):
        get_fork_command(AgentInfo(agent="some-agent", agent_session=None))
