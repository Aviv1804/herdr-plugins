"""Tests for forking a Claude Code session."""
import sys
from dataclasses import replace
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from fork_commands import claude
from fork_commands.exceptions import EmptySessionError, InvalidSessionIdError, NoSessionError
from herdr_client import AgentInfo, AgentSessionInfo, AgentSessionRefKind

ID = "0f8fad5b-d9cb-469f-a165-70867728950e"
OTHER_ID = "11111111-2222-3333-4444-555555555555"


def agent(value: str | None = ID, kind: AgentSessionRefKind = AgentSessionRefKind.ID) -> AgentInfo:
    session = None if value is None else AgentSessionInfo(agent="claude", kind=kind, source="herdr:claude",
                                                          value=value)
    return AgentInfo(agent="claude", agent_session=session)


def save(home: Path, session_id: str, project: str = "-work"):
    folder = home / ".claude" / "projects" / project
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{session_id}.jsonl").write_text("{}\n")


@pytest.fixture(autouse=True)
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Return a home folder where Claude has saved the session ID."""
    save(tmp_path, ID)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / ".claude"))
    return tmp_path


def test_fork_command():
    assert claude.fork_command(agent()) == f"claude --resume {ID} --fork-session"


def test_an_upper_case_uuid_is_accepted(home: Path):
    save(home, ID.upper())
    assert claude.fork_command(agent(ID.upper())) == f"claude --resume {ID.upper()} --fork-session"


@pytest.mark.parametrize(("value", "kind"), [
    (None, AgentSessionRefKind.ID),
    ("/s/1.jsonl", AgentSessionRefKind.PATH),
])
def test_a_session_id_is_needed(value: str | None, kind: AgentSessionRefKind):
    with pytest.raises(NoSessionError):
        claude.fork_command(agent(value, kind))


def test_a_session_of_another_agent_is_refused():
    # herdr can keep a session reported by an agent that ran earlier in the pane.
    session = replace(agent().agent_session, agent="codex")
    with pytest.raises(NoSessionError):
        claude.fork_command(replace(agent(), agent_session=session))


def test_a_session_reported_by_another_source_is_forked():
    session = replace(agent().agent_session, source="some-plugin")
    assert claude.fork_command(replace(agent(), agent_session=session)) == f"claude --resume {ID} --fork-session"


# The ID is typed into the shell unquoted, so nothing else may get through.
@pytest.mark.parametrize("value", [
    "x; rm -rf ~", "a&calc", "$(id)", "%PATH%", "a b", "a'b", 'a"b', "--help", "", "*",
    "sess-123", ID + "\n", ID + ";id", "\n" + ID, ID[:-1] + "g", "{" + ID + "}",
])
def test_a_session_id_that_is_not_a_uuid_is_refused(value: str):
    with pytest.raises(InvalidSessionIdError):
        claude.fork_command(agent(value))


def test_a_session_without_messages_is_refused():
    # Claude saves the transcript at the first message, and cannot resume a session before it.
    with pytest.raises(EmptySessionError):
        claude.fork_command(agent(OTHER_ID))


def test_the_transcript_is_found_in_any_project_folder(home: Path):
    save(home, OTHER_ID, "-elsewhere")
    assert claude.fork_command(agent(OTHER_ID)) == f"claude --resume {OTHER_ID} --fork-session"


def test_without_a_projects_folder_the_fork_is_not_refused(home: Path, monkeypatch: pytest.MonkeyPatch):
    # Claude may keep its sessions somewhere the plugin cannot see; then claude reports it.
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(home / "nowhere"))
    assert claude.fork_command(agent(OTHER_ID)) == f"claude --resume {OTHER_ID} --fork-session"


def test_without_claude_config_dir_the_home_folder_is_used(home: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", "")
    monkeypatch.setattr(Path, "home", lambda: home)
    with pytest.raises(EmptySessionError):
        claude.fork_command(agent(OTHER_ID))
    assert claude.fork_command(agent()) == f"claude --resume {ID} --fork-session"
