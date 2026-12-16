"""Tests of the Herdr client against a real Herdr."""

import subprocess
from dataclasses import replace
from pathlib import Path
from unittest import mock

import pytest
from herdr_client import (
    AgentInfo,
    AgentSessionInfo,
    AgentSessionRefKind,
    HerdrClient,
    HerdrCommandError,
    HerdrTimeoutError,
    Pane,
    Placement,
)
from infrastructure.agents.agent import Agent
from infrastructure.herdr_harness import HerdrHarness
from infrastructure.herdr_pane import HerdrPane
from infrastructure.herdr_server import HerdrServer, find_herdr


@pytest.fixture
def herdr_client() -> HerdrClient:
    return HerdrClient(find_herdr())


def read_and_check(herdr_harness: HerdrHarness, herdr_pane: HerdrPane, herdr_client: HerdrClient) -> Pane:
    """Read a pane as the current one, checking what the client says of it against herdr itself."""
    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setenv("HERDR_PANE_ID", herdr_pane.pane_id)
        pane = herdr_client.get_current_pane()
    expected = herdr_harness.run_herdr_command("pane", "get", herdr_pane.pane_id)["pane"]
    for field in ("pane_id", "tab_id", "workspace_id", "cwd", "label", "foreground_cwd"):
        assert getattr(pane, field) == expected.get(field), field
    return pane


class TestGetCurrentPane:
    """Reading the pane the plugin was started from."""

    def test_an_agent_pane_is_read(
        self, herdr_harness: HerdrHarness, agent: Agent, herdr_client: HerdrClient,
    ):
        agent_pane = herdr_harness.open_agent_pane()
        herdr_harness.run_herdr_command("pane", "rename", agent_pane.pane_id, "⑂ api work")
        pane = read_and_check(herdr_harness, agent_pane, herdr_client)
        session = AgentSessionInfo(agent=agent.name, kind=AgentSessionRefKind.ID, source=f"herdr:{agent.name}",
                                   value=agent_pane.session_id)
        assert pane.agent == AgentInfo(agent=agent.name, agent_session=session)
        assert pane.label == "⑂ api work"

    def test_an_agent_without_a_session_is_read(
        self, herdr_harness_without_agents_integrations: HerdrHarness, agent: Agent, herdr_client: HerdrClient,
    ):
        herdr_harness = herdr_harness_without_agents_integrations
        pane = read_and_check(herdr_harness, herdr_harness.open_agent_pane(), herdr_client)
        assert pane.agent == AgentInfo(agent=agent.name, agent_session=None)

    def test_a_shell_pane_has_no_agent(
        self, herdr_harness: HerdrHarness, herdr_client: HerdrClient,
    ):
        assert read_and_check(herdr_harness, herdr_harness.open_shell_pane(), herdr_client).agent is None


class TestGetForegroundCwd:
    """Finding where the agent runs, which can differ from its shell."""

    def test_the_agent_folder_is_found(
        self, herdr_harness: HerdrHarness, herdr_client: HerdrClient,
    ):
        pane = read_and_check(herdr_harness, herdr_harness.open_agent_pane("tree"), herdr_client)
        assert Path(pane.cwd).samefile(herdr_harness.work)
        assert Path(herdr_client.get_foreground_cwd(pane)).samefile(herdr_harness.work / "tree")

    # Herdr on Windows reports no foreground folder, so the client looks in the pane's programs instead. Herdr lists
    # them on every system, so every system tests that way too.
    def test_without_a_foreground_folder_the_agent_is_found_among_the_programs(
        self, herdr_harness: HerdrHarness, herdr_client: HerdrClient,
    ):
        pane = read_and_check(herdr_harness, herdr_harness.open_agent_pane("tree"), herdr_client)
        folder = herdr_client.get_foreground_cwd(replace(pane, foreground_cwd=None))
        assert Path(folder).samefile(herdr_harness.work / "tree")

    def test_without_a_foreground_folder_a_shell_pane_gives_its_own_folder(
        self, herdr_harness: HerdrHarness, herdr_client: HerdrClient,
    ):
        pane = read_and_check(herdr_harness, herdr_harness.open_shell_pane(), herdr_client)
        folder = herdr_client.get_foreground_cwd(replace(pane, foreground_cwd=None))
        assert Path(folder).samefile(herdr_harness.work)


class TestCreatePane:
    """Opening the new pane. test_fork.py tests each placement."""

    def test_create_pane_returns_the_new_pane(
        self, herdr_harness: HerdrHarness, herdr_client: HerdrClient,
    ):
        shell_pane = herdr_harness.open_shell_pane()
        source = read_and_check(herdr_harness, shell_pane, herdr_client)
        new_id = herdr_client.create_pane(source, Placement.RIGHT, source.cwd, "my title", "echo hello")
        assert herdr_harness.pane_ids() == {shell_pane.pane_id, new_id}
        assert herdr_harness.run_herdr_command("pane", "get", new_id)["pane"]["label"] == "my title"

    @pytest.mark.parametrize(("placement", "failing"), [
        (Placement.RIGHT, "pane rename"),
        (Placement.RIGHT, "pane run"),
        (Placement.WORKSPACE, "pane run"),
    ])
    def test_a_failed_rename_or_run_closes_the_new_pane(
        self, herdr_harness: HerdrHarness, herdr_client: HerdrClient,
        placement: Placement, failing: str,
    ):
        shell_pane = herdr_harness.open_shell_pane()
        source = read_and_check(herdr_harness, shell_pane, herdr_client)
        real_run = subprocess.run

        def fail(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
            if " ".join(command[1:3]) == failing:
                return subprocess.CompletedProcess(command, 1, "", "")
            return real_run(command, **kwargs)

        with (mock.patch.object(subprocess, "run", side_effect=fail) as run,
              pytest.raises(HerdrCommandError, match=f"herdr {failing} failed: exit status 1")):
            herdr_client.create_pane(source, placement, source.cwd, "title", "echo hello")
        *_, failed, closed = [call.args[0][1:3] for call in run.call_args_list]
        assert failed == failing.split()
        assert closed == ["pane", "close"]
        assert herdr_harness.pane_ids() == {shell_pane.pane_id}

    def test_a_failed_close_raises(
        self, herdr_harness: HerdrHarness, herdr_client: HerdrClient,
    ):
        source = read_and_check(herdr_harness, herdr_harness.open_shell_pane(), herdr_client)
        real_run = subprocess.run

        def fail(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
            if command[1:3] in (["pane", "run"], ["pane", "close"]):
                return subprocess.CompletedProcess(command, 1, "", "")
            return real_run(command, **kwargs)

        with (mock.patch.object(subprocess, "run", side_effect=fail),
              pytest.raises(HerdrCommandError) as caught):
            herdr_client.create_pane(source, Placement.RIGHT, source.cwd, "title", "echo hello")
        assert caught.value.command[:2] == ["pane", "close"]


class TestErrors:
    """What the client raises when any herdr command fails."""

    @pytest.mark.usefixtures("herdr_harness")
    def test_a_herdr_error_gives_its_code_and_message(self, herdr_client: HerdrClient):
        with pytest.MonkeyPatch.context() as monkeypatch:
            monkeypatch.setenv("HERDR_PANE_ID", "w9:p9")
            with pytest.raises(HerdrCommandError) as caught:
                herdr_client.get_current_pane()
        e = caught.value
        assert (e.command, e.returncode) == (["pane", "current"], 1)
        assert (e.code, e.message) == ("pane_not_found", "pane not found")
        assert str(e) == "herdr pane current failed: pane not found"

    def test_without_a_server_herdr_says_so(self, herdr_client: HerdrClient):
        server = HerdrServer()  # Never started, so nothing answers on its socket.
        try:
            with pytest.MonkeyPatch.context() as monkeypatch:
                for name, value in server.env.items():
                    monkeypatch.setenv(name, value)
                monkeypatch.setenv("HERDR_PANE_ID", "w1:p1")
                with pytest.raises(HerdrCommandError) as caught:
                    herdr_client.get_current_pane()
        finally:
            server.stop()
        assert caught.value.code == "server_not_running"
        assert str(caught.value).startswith("herdr pane current failed: no herdr server is running")

    def test_a_slow_herdr_times_out(self, herdr_harness: HerdrHarness):
        pane = herdr_harness.open_shell_pane()
        with pytest.MonkeyPatch.context() as monkeypatch:
            monkeypatch.setenv("HERDR_PANE_ID", pane.pane_id)
            # No herdr can start and answer in a tenth of a millisecond.
            with pytest.raises(HerdrTimeoutError) as caught:
                HerdrClient(find_herdr(), timeout=0.0001).get_current_pane()
        assert str(caught.value) == "herdr pane current did not answer within 0.0001 seconds"
