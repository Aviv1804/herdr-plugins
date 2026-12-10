"""Tests for the Herdr client against a stub herdr binary."""
import json
import os
import sys
from dataclasses import replace
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))

from herdr_client import (  # noqa: E402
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

STUB = str(HERE / ("stub_herdr.cmd" if os.name == "nt" else "stub_herdr.py"))
SESSION = AgentSessionInfo(agent="claude", kind=AgentSessionRefKind.ID, source="herdr:claude",
                           value="0f8fad5b-d9cb-469f-a165-70867728950e")
SOURCE = Pane(pane_id="w1:p2", tab_id="w1:t1", workspace_id="w1", cwd="/work",
              agent=AgentInfo(agent="claude", agent_session=SESSION))
CURRENT = ('{"result":{"pane":{"pane_id":"w1:p2","tab_id":"w1:t1","workspace_id":"w1","cwd":"/work",'
           '"agent":"claude","agent_status":"working","display_agent":"Claude Code",'
           '"agent_session":{"agent":"claude","kind":"id","value":"0f8fad5b-d9cb-469f-a165-70867728950e","source":"herdr:claude"}}}}')
NO_SESSION = replace(SOURCE.agent, agent_session=None)


@pytest.fixture(autouse=True)
def log(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point the stub at a fresh folder and return the log of its calls."""
    log = tmp_path / "log"
    log.write_text("")
    (tmp_path / "current.json").write_text(CURRENT)
    # If the stub were bypassed, a real herdr must not reach a running server.
    monkeypatch.setenv("HERDR_SOCKET_PATH", str(tmp_path / "no-server.sock"))
    monkeypatch.setenv("STUB_LOG", str(log))
    monkeypatch.setenv("STUB_CURRENT", str(tmp_path / "current.json"))
    for name in ("STUB_MODE", "STUB_FAIL", "STUB_PROCESS_INFO"):
        monkeypatch.setenv(name, "")
    return log


@pytest.fixture
def current(tmp_path: Path) -> Path:
    """Return the file holding the stub's reply to pane current."""
    return tmp_path / "current.json"


@pytest.fixture
def herdr_client() -> HerdrClient:
    return HerdrClient(STUB)


def calls(log: Path) -> list[str]:
    return log.read_text(encoding="utf-8").splitlines()


def test_get_current_pane(herdr_client: HerdrClient):
    assert herdr_client.get_current_pane() == SOURCE


@pytest.mark.parametrize(("placement", "pane_id", "call"), [
    (Placement.RIGHT, "w1:p9", "pane split --pane w1:p2 --direction right --cwd /work --focus"),
    (Placement.DOWN, "w1:p9", "pane split --pane w1:p2 --direction down --cwd /work --focus"),
    (Placement.TAB, "w1:p9", "tab create --workspace w1 --cwd /work --focus"),
    (Placement.WORKSPACE, "w9:p1", "workspace create --cwd /work --focus"),
], ids=["right", "down", "tab", "workspace"])
def test_create_pane(herdr_client: HerdrClient, log: Path, placement: Placement, pane_id: str, call: str):
    assert herdr_client.create_pane(SOURCE, placement, "/work", "⑂ my tab", "echo 'a b'") == pane_id
    assert calls(log) == [
        call,
        f"pane rename {pane_id} ⑂ my tab",
        f"pane run {pane_id} echo 'a b'",
    ]


def test_a_pane_without_an_agent_is_read(herdr_client: HerdrClient, current: Path):
    current.write_text(CURRENT.replace('"agent":"claude","agent_status"', '"agent":null,"agent_status"'))
    assert herdr_client.get_current_pane().agent is None


def test_an_agent_without_a_session_is_read(herdr_client: HerdrClient, current: Path):
    session = f'{{"agent":"claude","kind":"id","value":"{SESSION.value}","source":"herdr:claude"}}'
    assert session in CURRENT
    current.write_text(CURRENT.replace(session, "null"))
    assert herdr_client.get_current_pane().agent == NO_SESSION


# Whether the agent can be forked is decided by the caller, not while reading the pane.
@pytest.mark.parametrize(("reply", "agent"), [
    pytest.param(CURRENT[:CURRENT.index(',"agent":"claude"')] + "}}}", None, id="no agent fields"),
    pytest.param(CURRENT.replace('"agent":"claude","agent_status"', '"agent":7,"agent_status"'), None,
                 id="an agent that is not a name"),
    # A session that does not match the schema is no session.
    pytest.param(CURRENT.replace(',"source":"herdr:claude"', ""), NO_SESSION, id="session without source"),
    pytest.param(CURRENT.replace('"kind":"id"', '"kind":"url"'), NO_SESSION, id="session of an unknown kind"),
    pytest.param(CURRENT.replace(f'"value":"{SESSION.value}"', '"value":5'), NO_SESSION,
                 id="session value that is not text"),
    pytest.param(CURRENT.replace(
        f'"agent_session":{{"agent":"claude","kind":"id","value":"{SESSION.value}","source":"herdr:claude"}}',
        '"agent_session":["x"]'), NO_SESSION, id="session that is not an object"),
])
def test_missing_or_odd_agent_fields_do_not_fail(
    herdr_client: HerdrClient, current: Path, reply: str, agent: AgentInfo | None,
):
    current.write_text(reply)
    assert herdr_client.get_current_pane().agent == agent


def test_pane_without_a_directory_raises(herdr_client: HerdrClient, current: Path):
    current.write_text(CURRENT.replace('"cwd":"/work"', '"cwd":null'))
    with pytest.raises(HerdrResponseError, match="no directory"):
        herdr_client.get_current_pane()


@pytest.mark.parametrize("placement", Placement)
def test_create_pane_without_a_new_pane_in_the_reply_raises(
    herdr_client: HerdrClient, monkeypatch: pytest.MonkeyPatch, placement: Placement,
):
    monkeypatch.setenv("STUB_MODE", "empty")
    with pytest.raises(HerdrResponseError, match="no new pane"):
        herdr_client.create_pane(SOURCE, placement, "/work", "title", "command")


@pytest.mark.parametrize("failing", ["pane rename", "pane run"])
@pytest.mark.parametrize(("placement", "pane_id"), [
    (Placement.RIGHT, "w1:p9"),
    (Placement.TAB, "w1:p9"),
    (Placement.WORKSPACE, "w9:p1"),
])
def test_a_failed_rename_or_run_closes_the_new_pane(
    log: Path, monkeypatch: pytest.MonkeyPatch, failing: str, placement: Placement, pane_id: str,
):
    monkeypatch.setenv("STUB_FAIL", failing)
    with pytest.raises(HerdrClientError):
        HerdrClient(STUB).create_pane(SOURCE, placement, "/work", "title", "command")
    *_, failed, last = calls(log)
    assert failed.startswith(failing)
    assert last == f"pane close {pane_id}"


def test_a_failed_close_raises(herdr_client: HerdrClient, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("STUB_FAIL", "pane run,pane close")
    with pytest.raises(HerdrCommandError) as caught:
        herdr_client.create_pane(SOURCE, Placement.RIGHT, "/work", "title", "command")
    assert caught.value.command[:2] == ["pane", "close"]


@pytest.mark.parametrize("placement", Placement)
def test_the_new_pane_opens_in_the_given_directory(herdr_client: HerdrClient, log: Path, placement: Placement):
    herdr_client.create_pane(SOURCE, placement, "/work/tree", "title", "command")
    assert "--cwd /work/tree --focus" in calls(log)[0]


# --- get_foreground_cwd, for any pane on any OS
def process_info(*processes: dict[str, object]) -> str:
    return json.dumps({"result": {"process_info": {"shell_pid": 1, "foreground_processes": list(processes)}}})


def test_foreground_cwd_is_used_when_herdr_reports_it(herdr_client: HerdrClient, log: Path):
    # Linux and macOS, for a shell, a program or an agent alike.
    assert herdr_client.get_foreground_cwd(replace(SOURCE, foreground_cwd="/fg")) == "/fg"
    assert calls(log) == []


def test_without_foreground_cwd_a_listed_program_gives_the_directory(
    herdr_client: HerdrClient, log: Path, monkeypatch: pytest.MonkeyPatch,
):
    # herdr on Windows reports no foreground_cwd, but lists some programs, such as an agent.
    monkeypatch.setenv("STUB_PROCESS_INFO",
                       process_info({"pid": 1, "cwd": "/shell"}, {"pid": 2, "cwd": "/work/tree"}))
    assert herdr_client.get_foreground_cwd(SOURCE) == "/work/tree"
    assert calls(log) == ["pane process-info --pane w1:p2"]


@pytest.mark.parametrize("processes", [
    pytest.param([{"pid": 1, "cwd": "/stale"}], id="only the shell"),
    pytest.param([{"pid": 2}], id="a program without a directory"),
    pytest.param([{"pid": 2, "cwd": ""}], id="a program with an empty directory"),
    pytest.param([], id="nothing listed"),
])
def test_without_a_listed_program_the_pane_directory_is_used(
    herdr_client: HerdrClient, monkeypatch: pytest.MonkeyPatch, processes: list[dict[str, object]],
):
    monkeypatch.setenv("STUB_PROCESS_INFO", process_info(*processes))
    assert herdr_client.get_foreground_cwd(SOURCE) == "/work"


@pytest.mark.parametrize("reply", [
    pytest.param('{"result":{}}', id="no process info"),
    pytest.param('{"result":{"process_info":{"shell_pid":1,"foreground_processes":[7]}}}', id="an odd process"),
])
def test_an_unexpected_process_info_reply_raises(
    herdr_client: HerdrClient, monkeypatch: pytest.MonkeyPatch, reply: str,
):
    monkeypatch.setenv("STUB_PROCESS_INFO", reply)
    with pytest.raises(HerdrResponseError, match="process-info"):
        herdr_client.get_foreground_cwd(SOURCE)


# --- errors
def test_a_herdr_error_gives_its_code_and_message(herdr_client: HerdrClient, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("STUB_MODE", "error")
    with pytest.raises(HerdrCommandError) as caught:
        herdr_client.get_current_pane()
    e = caught.value
    assert (e.command, e.returncode, e.code, e.message) == (
        ["pane", "current"], 1, "pane_not_found", "pane w1:p2 not found")
    assert str(e) == "herdr pane current failed: pane w1:p2 not found"


def test_a_herdr_error_in_plain_text_is_the_message(herdr_client: HerdrClient, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("STUB_MODE", "usage")
    with pytest.raises(HerdrCommandError) as caught:
        herdr_client.get_current_pane()
    assert (caught.value.returncode, caught.value.code) == (2, None)
    assert caught.value.message.startswith("herdr pane commands:")


def test_a_herdr_error_without_a_reason_gives_the_exit_status(
    herdr_client: HerdrClient, monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setenv("STUB_MODE", "fail")
    with pytest.raises(HerdrCommandError) as caught:
        herdr_client.get_current_pane()
    assert (caught.value.code, caught.value.message) == (None, None)
    assert str(caught.value) == "herdr pane current failed: exit status 1"


def test_a_slow_herdr_times_out(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("STUB_MODE", "slow")
    with pytest.raises(HerdrTimeoutError) as caught:
        HerdrClient(STUB, timeout=0.5).get_current_pane()
    assert (caught.value.command, caught.value.timeout) == (["pane", "current"], 0.5)
    assert str(caught.value) == "herdr pane current did not answer within 0.5 seconds"


def test_unreadable_reply_raises(herdr_client: HerdrClient, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("STUB_MODE", "garbage")
    with pytest.raises(HerdrResponseError, match="not JSON"):
        herdr_client.get_current_pane()


def test_a_missing_herdr_raises():
    with pytest.raises(HerdrNotFoundError) as caught:
        HerdrClient("/nonexistent/herdr").notify("title", "body")
    assert caught.value.binary == "/nonexistent/herdr"


@pytest.mark.parametrize("error", [HerdrNotFoundError, HerdrTimeoutError, HerdrCommandError, HerdrResponseError])
def test_every_error_is_a_herdr_client_error(error: type[Exception]):
    assert issubclass(error, HerdrClientError)
