"""The agents the plugin can fork, as the tests run them."""
import pytest
from infrastructure.agents.agent import Agent
from infrastructure.agents.claude.agent import ClaudeAgent

AGENTS: list[Agent] = [ClaudeAgent()]


@pytest.fixture(params=AGENTS, ids=lambda agent: agent.name)
def agent(request: pytest.FixtureRequest) -> Agent:
    """Run the test once for each agent."""
    return request.param
