"""Tests for choosing an agent's fork command."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import fork_commands
from fork_commands import claude, get_fork_command
from fork_commands.exceptions import (
    EmptySessionError,
    InvalidSessionIdError,
    NoAgentError,
    NoSessionError,
    NotForkableError,
    UnsupportedAgentError,
)
from herdr_client import AgentInfo, AgentSessionInfo, AgentSessionRefKind

SESSION = AgentSessionInfo(agent="other", kind=AgentSessionRefKind.ID, source="herdr:other", value="s1")


def test_an_agent_without_a_fork_command_is_refused():
    with pytest.raises(UnsupportedAgentError, match=r"^Forking some-agent is not supported\.$"):
        get_fork_command(AgentInfo(agent="some-agent", agent_session=None))


def test_an_agent_builds_its_command_from_its_info(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setitem(fork_commands.FORK_COMMANDS, "other",
                        lambda a: f"other fork {a.agent} {a.agent_session.value}")
    agent = AgentInfo(agent="other", agent_session=SESSION)
    assert get_fork_command(agent) == f"other fork other {SESSION.value}"


def test_claude_is_forkable():
    assert fork_commands.FORK_COMMANDS["claude"] is claude.fork_command


@pytest.mark.parametrize(("error", "message", "fields"), [
    (NoAgentError(), "This pane is not running an agent.", {}),
    (UnsupportedAgentError("Codex"), "Forking Codex is not supported.", {"agent": "Codex"}),
    (NoSessionError("Claude"), "No Claude session ID for this pane. Is its herdr integration installed?",
     {"agent": "Claude"}),
    (InvalidSessionIdError("Claude", "x;y", expected="a UUID"), "This pane's Claude session ID is not a UUID.",
     {"agent": "Claude", "session_id": "x;y"}),
    (EmptySessionError("Claude", "abc"), "This Claude session has no messages yet. Send one, then fork.",
     {"agent": "Claude", "session_id": "abc"}),
], ids=lambda value: type(value).__name__ if isinstance(value, Exception) else "")
def test_each_refusal_says_why_and_keeps_its_details(error: Exception, message: str, fields: dict[str, str]):
    assert isinstance(error, NotForkableError)
    assert str(error) == message
    assert {name: getattr(error, name) for name in fields} == fields
