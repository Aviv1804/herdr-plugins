"""Tests for forking a Claude Code session."""
import shutil
from dataclasses import replace

import pytest
from fork_commands import claude
from fork_commands.exceptions import EmptySessionError, InvalidSessionIdError, NoSessionError
from herdr_client import AgentInfo, AgentSessionInfo, AgentSessionRefKind
from infrastructure.agents.claude.folder import ClaudeFolder

SESSION_ID = "0f8fad5b-d9cb-469f-a165-70867728950e"
OTHER_SESSION_ID = "11111111-2222-3333-4444-555555555555"
FORK = f"claude --resume {SESSION_ID} --fork-session"


@pytest.fixture
def claude_agent(claude_folder: ClaudeFolder) -> AgentInfo:
    """Claude as Herdr reports it, with a valid session ID whose conversation Claude has saved."""
    claude_folder.save_conversation(SESSION_ID)
    session = AgentSessionInfo(agent="claude", kind=AgentSessionRefKind.ID, source="herdr:claude", value=SESSION_ID)
    return AgentInfo(agent="claude", agent_session=session)


def with_session(info: AgentInfo, **changes: object) -> AgentInfo:
    """Return the agent with some fields of its session changed."""
    return replace(info, agent_session=replace(info.agent_session, **changes))


class TestClaudeForkCommand:
    """When a Claude session can be forked, and with which command."""

    def test_fork_command_sanity(self, claude_agent: AgentInfo):
        assert claude.fork_command(claude_agent) == FORK

    def test_an_upper_case_uuid_is_accepted(self, claude_agent: AgentInfo, claude_folder: ClaudeFolder):
        claude_folder.save_conversation(SESSION_ID.upper())
        fork = claude.fork_command(with_session(claude_agent, value=SESSION_ID.upper()))
        assert fork == f"claude --resume {SESSION_ID.upper()} --fork-session"

    def test_the_conversation_is_searched_in_every_project(self, claude_agent: AgentInfo, claude_folder: ClaudeFolder):
        claude_folder.save_conversation(OTHER_SESSION_ID, project="-other-project")
        assert SESSION_ID in claude.fork_command(claude_agent)
        assert OTHER_SESSION_ID in claude.fork_command(with_session(claude_agent, value=OTHER_SESSION_ID))

    def test_without_a_projects_folder_the_fork_is_allowed(self, claude_agent: AgentInfo, claude_folder: ClaudeFolder):
        shutil.rmtree(claude_folder.projects)
        assert claude.fork_command(claude_agent) == FORK

    def test_claude_without_a_session_is_refused(self, claude_agent: AgentInfo):
        with pytest.raises(NoSessionError):
            claude.fork_command(replace(claude_agent, agent_session=None))

    def test_a_session_given_as_a_path_is_refused(self, claude_agent: AgentInfo):
        with pytest.raises(NoSessionError):
            claude.fork_command(with_session(claude_agent, kind=AgentSessionRefKind.PATH, value="/s/1.jsonl"))

    @pytest.mark.parametrize("session_id", [
        pytest.param(f"rm -rf ~; {SESSION_ID}", id="text before the UUID"),
        pytest.param(f"{SESSION_ID}\n", id="text after the UUID, even a new line"),
        pytest.param(f"{SESSION_ID[:-1]}g", id="a letter that is not hex"),
    ])
    def test_a_session_id_that_is_not_a_uuid_is_refused(self, claude_agent: AgentInfo, session_id: str):
        with pytest.raises(InvalidSessionIdError):
            claude.fork_command(with_session(claude_agent, value=session_id))

    def test_a_session_without_messages_is_refused(self, claude_agent: AgentInfo):
        with pytest.raises(EmptySessionError):
            claude.fork_command(with_session(claude_agent, value=OTHER_SESSION_ID))
