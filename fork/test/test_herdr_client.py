"""Tests of the Herdr client, against a real Herdr wherever one can produce the case."""
import json
from dataclasses import replace
from typing import Any

import pytest
from conftest import HerdrProxy, Reply
from herdr_client import (
    AgentInfo,
    AgentSessionInfo,
    AgentSessionRefKind,
    HerdrClient,
    HerdrClientError,
    HerdrCommandError,
    HerdrNotFoundError,
    HerdrResponseError,
    HerdrTimeoutError,
    Pane,
    Placement,
)
from sandbox import SESSION_ID, Sandbox

SESSION = AgentSessionInfo(agent="claude", kind=AgentSessionRefKind.ID, source="herdr:claude", value=SESSION_ID)
NO_SESSION = AgentInfo(agent="claude", agent_session=None)
SOURCE = Pane(pane_id="w1:p2", tab_id="w1:t1", workspace_id="w1", cwd="/work",
              agent=AgentInfo(agent="claude", agent_session=SESSION))
SESSION_JSON = {"agent": "claude", "kind": "id", "value": SESSION_ID, "source": "herdr:claude"}


@pytest.fixture
def herdr_client(proxy: HerdrProxy) -> HerdrClient:
    return HerdrClient(str(proxy.program))


def read(sandbox: Sandbox, pane_id: str, monkeypatch: pytest.MonkeyPatch, herdr_client: HerdrClient) -> Pane:
    """Read a pane as the current one, checking what the client says of it against herdr itself."""
    monkeypatch.setenv("HERDR_PANE_ID", pane_id)
    pane, expected = herdr_client.get_current_pane(), sandbox.pane(pane_id)
    for field in ("pane_id", "tab_id", "workspace_id", "cwd", "label", "foreground_cwd"):
        assert getattr(pane, field) == expected.get(field), field
    return pane


# --- get_current_pane
def test_a_claude_pane_is_read(sandbox: Sandbox, herdr_client: HerdrClient, monkeypatch: pytest.MonkeyPatch):
    pane_id = sandbox.open_claude_pane()
    sandbox.herdr("pane", "rename", pane_id, "⑂ api work")
    pane = read(sandbox, pane_id, monkeypatch, herdr_client)
    assert pane.agent == AgentInfo(agent="claude", agent_session=SESSION)
    assert pane.label == "⑂ api work"


def test_a_claude_without_a_session_is_read(
    sandbox: Sandbox, herdr_client: HerdrClient, monkeypatch: pytest.MonkeyPatch,
):
    assert read(sandbox, sandbox.open_claude_pane(session_id=None), monkeypatch, herdr_client).agent == NO_SESSION


def test_a_shell_pane_has_no_agent(sandbox: Sandbox, herdr_client: HerdrClient, monkeypatch: pytest.MonkeyPatch):
    assert read(sandbox, sandbox.open_shell_pane(), monkeypatch, herdr_client).agent is None


# A real herdr keeps to its schema, so replies that do not are made up.
def current_pane(**fields: object) -> Reply:
    """Make a reply to pane current: a claude pane with some fields changed."""
    pane = {"pane_id": "w1:p2", "tab_id": "w1:t1", "workspace_id": "w1", "cwd": "/work", "agent": "claude",
            "agent_session": SESSION_JSON}
    return Reply(stdout=json.dumps({"result": {"pane": pane | fields}}))


# Whether the agent can be forked is decided by the caller, not while reading the pane.
@pytest.mark.parametrize(("fields", "agent"), [
    pytest.param({"agent": 7}, None, id="an agent that is not a name"),
    # A session that does not match the schema is no session.
    pytest.param({"agent_session": SESSION_JSON | {"source": None}}, NO_SESSION, id="session without source"),
    pytest.param({"agent_session": SESSION_JSON | {"kind": "url"}}, NO_SESSION, id="session of an unknown kind"),
    pytest.param({"agent_session": SESSION_JSON | {"value": 5}}, NO_SESSION, id="session value that is not text"),
    pytest.param({"agent_session": ["x"]}, NO_SESSION, id="session that is not an object"),
])
def test_odd_agent_fields_do_not_fail(
    proxy: HerdrProxy, herdr_client: HerdrClient, fields: dict[str, object], agent: AgentInfo | None,
):
    proxy.replace("pane current", current_pane(**fields))
    assert herdr_client.get_current_pane().agent == agent


def test_pane_without_a_directory_raises(proxy: HerdrProxy, herdr_client: HerdrClient):
    proxy.replace("pane current", current_pane(cwd=None))
    with pytest.raises(HerdrResponseError, match="no directory"):
        herdr_client.get_current_pane()


# --- create_pane. Each placement is tested in test_fork.py, through the plugin's actions.
def test_create_pane_returns_the_new_pane(
    sandbox: Sandbox, herdr_client: HerdrClient, monkeypatch: pytest.MonkeyPatch,
):
    source_id = sandbox.open_shell_pane()
    source = read(sandbox, source_id, monkeypatch, herdr_client)
    new_id = herdr_client.create_pane(source, Placement.RIGHT, source.cwd, "my title", "echo hello")
    assert sandbox.panes().keys() == {source_id, new_id}
    assert sandbox.pane(new_id)["label"] == "my title"


@pytest.mark.parametrize("failing", ["pane rename", "pane run"])
@pytest.mark.parametrize("placement", [Placement.RIGHT, Placement.TAB, Placement.WORKSPACE])
def test_a_failed_rename_or_run_closes_the_new_pane(  # noqa: PLR0913, PLR0917
    sandbox: Sandbox, proxy: HerdrProxy, herdr_client: HerdrClient, monkeypatch: pytest.MonkeyPatch,
    failing: str, placement: Placement,
):
    source_id = sandbox.open_shell_pane()
    source = read(sandbox, source_id, monkeypatch, herdr_client)
    proxy.replace(failing, Reply(status=1))
    with pytest.raises(HerdrCommandError, match=f"herdr {failing} failed"):
        herdr_client.create_pane(source, placement, source.cwd, "title", "echo hello")
    *_, failed, closed = proxy.calls()
    assert failed.args[:2] == failing.split()
    assert closed.args[:2] == ["pane", "close"]
    assert sandbox.panes().keys() == {source_id}


def test_a_failed_close_raises(
    sandbox: Sandbox, proxy: HerdrProxy, herdr_client: HerdrClient, monkeypatch: pytest.MonkeyPatch,
):
    source = read(sandbox, sandbox.open_shell_pane(), monkeypatch, herdr_client)
    proxy.replace("pane run", Reply(status=1))
    proxy.replace("pane close", Reply(status=1))
    with pytest.raises(HerdrCommandError) as caught:
        herdr_client.create_pane(source, Placement.RIGHT, source.cwd, "title", "echo hello")
    assert caught.value.command[:2] == ["pane", "close"]


@pytest.mark.parametrize(("placement", "command"), [
    (Placement.RIGHT, "pane split"),
    (Placement.DOWN, "pane split"),
    (Placement.TAB, "tab create"),
    (Placement.WORKSPACE, "workspace create"),
])
def test_create_pane_without_a_new_pane_in_the_reply_raises(
    proxy: HerdrProxy, herdr_client: HerdrClient, placement: Placement, command: str,
):
    proxy.replace(command, Reply(stdout='{"result":{}}'))
    with pytest.raises(HerdrResponseError, match="no new pane"):
        herdr_client.create_pane(SOURCE, placement, "/work", "title", "command")


# --- get_foreground_cwd. test_fork.py tests it with a real agent that runs elsewhere than its shell.
def test_foreground_cwd_is_used_when_herdr_reports_it(proxy: HerdrProxy, herdr_client: HerdrClient):
    # Linux and macOS, for a shell, a program or an agent alike.
    assert herdr_client.get_foreground_cwd(replace(SOURCE, foreground_cwd="/fg")) == "/fg"
    assert proxy.calls() == []


# Herdr on Windows reports no foreground_cwd, but lists some programs. Made up, so that every OS tests it.
def process_info(*processes: Any) -> Reply:  # noqa: ANN401
    info = {"shell_pid": 1, "foreground_processes": list(processes)}
    return Reply(stdout=json.dumps({"result": {"process_info": info}}))


def test_without_foreground_cwd_a_listed_program_gives_the_directory(proxy: HerdrProxy, herdr_client: HerdrClient):
    proxy.replace("pane process-info", process_info({"pid": 1, "cwd": "/shell"}, {"pid": 2, "cwd": "/work/tree"}))
    assert herdr_client.get_foreground_cwd(SOURCE) == "/work/tree"
    assert [call.args for call in proxy.calls()] == [["pane", "process-info", "--pane", "w1:p2"]]


@pytest.mark.parametrize("processes", [
    pytest.param([{"pid": 1, "cwd": "/stale"}], id="only the shell"),
    pytest.param([{"pid": 2}], id="a program without a directory"),
    pytest.param([{"pid": 2, "cwd": ""}], id="a program with an empty directory"),
    pytest.param([], id="nothing listed"),
])
def test_without_a_listed_program_the_pane_directory_is_used(
    proxy: HerdrProxy, herdr_client: HerdrClient, processes: list[dict[str, object]],
):
    proxy.replace("pane process-info", process_info(*processes))
    assert herdr_client.get_foreground_cwd(SOURCE) == "/work"


@pytest.mark.parametrize("reply", [
    pytest.param(Reply(stdout='{"result":{}}'), id="no process info"),
    pytest.param(process_info(7), id="an odd process"),
])
def test_an_unexpected_process_info_reply_raises(proxy: HerdrProxy, herdr_client: HerdrClient, reply: Reply):
    proxy.replace("pane process-info", reply)
    with pytest.raises(HerdrResponseError, match="process-info"):
        herdr_client.get_foreground_cwd(SOURCE)


# --- errors
@pytest.mark.usefixtures("sandbox")
def test_a_herdr_error_gives_its_code_and_message(herdr_client: HerdrClient, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("HERDR_PANE_ID", "w9:p9")
    with pytest.raises(HerdrCommandError) as caught:
        herdr_client.get_current_pane()
    e = caught.value
    assert (e.command, e.returncode, e.code, e.message) == (["pane", "current"], 1, "pane_not_found", "pane not found")
    assert str(e) == "herdr pane current failed: pane not found"


@pytest.mark.usefixtures("empty_sandbox")
def test_without_a_herdr_server_the_error_says_so(herdr_client: HerdrClient):
    with pytest.raises(HerdrCommandError, match="no herdr server is running") as caught:
        herdr_client.get_current_pane()
    assert caught.value.code == "server_not_running"


def test_a_herdr_error_in_plain_text_is_the_message(proxy: HerdrProxy, herdr_client: HerdrClient):
    # As herdr reports a usage mistake.
    proxy.replace("pane current", Reply(stderr="herdr pane commands:\n  herdr pane list\n", status=2))
    with pytest.raises(HerdrCommandError) as caught:
        herdr_client.get_current_pane()
    assert (caught.value.returncode, caught.value.code) == (2, None)
    assert caught.value.message.startswith("herdr pane commands:")


def test_a_herdr_error_without_a_reason_gives_the_exit_status(proxy: HerdrProxy, herdr_client: HerdrClient):
    proxy.replace("pane current", Reply(status=1))
    with pytest.raises(HerdrCommandError) as caught:
        herdr_client.get_current_pane()
    assert (caught.value.code, caught.value.message) == (None, None)
    assert str(caught.value) == "herdr pane current failed: exit status 1"


def test_a_slow_herdr_times_out(proxy: HerdrProxy):
    proxy.replace("pane current", Reply(delay=3))
    with pytest.raises(HerdrTimeoutError) as caught:
        HerdrClient(str(proxy.program), timeout=0.5).get_current_pane()
    assert (caught.value.command, caught.value.timeout) == (["pane", "current"], 0.5)
    assert str(caught.value) == "herdr pane current did not answer within 0.5 seconds"


def test_unreadable_reply_raises(proxy: HerdrProxy, herdr_client: HerdrClient):
    proxy.replace("pane current", Reply(stdout="not json\n"))
    with pytest.raises(HerdrResponseError, match="not JSON"):
        herdr_client.get_current_pane()


def test_a_missing_herdr_raises():
    with pytest.raises(HerdrNotFoundError) as caught:
        HerdrClient("/nonexistent/herdr").notify("title", "body")
    assert caught.value.binary == "/nonexistent/herdr"


@pytest.mark.parametrize("error", [HerdrNotFoundError, HerdrTimeoutError, HerdrCommandError, HerdrResponseError])
def test_every_error_is_a_herdr_client_error(error: type[Exception]):
    assert issubclass(error, HerdrClientError)
