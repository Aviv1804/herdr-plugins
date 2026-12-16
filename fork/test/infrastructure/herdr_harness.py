"""What a test can do in its own Herdr, with the real agent in its panes, talking to a fake model."""
import os
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any
from unittest import mock

import pytest
from infrastructure.agents.agent import Agent, FakeModel
from infrastructure.herdr_pane import AgentPane, HerdrPane
from infrastructure.herdr_server import PLUGIN_ID, WINDOWS, HerdrServer


class HerdrHarness:
    """What a test can do in its own Herdr, with an agent."""

    def __init__(self, agent: Agent, *, integration: bool):
        """Create a Herdr server and a fake model for an agent. Call stop even if start fails.

        Args:
            agent: The agent to run in the panes.
            integration: Whether to install Herdr's integration for the agent, so Herdr reports its session.
        """
        self.agent = agent
        self._integration = integration
        self._server = HerdrServer()
        self.home = self._server.home
        self.work = self._server.work
        self.model: FakeModel = agent.fake_model()

    @property
    def plugin_env(self) -> dict[str, str]:
        """The environment the plugin gets when this Herdr runs it."""
        return self._server.env | {"HERDR_BIN_PATH": self._server.herdr_program}

    def start(self):
        """Start Herdr with the agent and the plugin installed."""
        self._server.install_agent(self.agent, self.model.url, integration=self._integration)
        self._server.start()
        self._server.install_plugin()

    def stop(self):
        try:
            self.model.stop()
        finally:
            self._server.stop()

    def run_herdr_command(self, *args: str) -> dict[str, Any]:
        """Run a herdr command and return its result. If the command fails, so does the test."""
        return self._server.run_herdr_command(*args)

    def open_shell_pane(self) -> HerdrPane:
        """Open a focused pane with only a shell."""
        reply = self.run_herdr_command("workspace", "create", "--cwd", str(self.work), "--focus")
        return self.pane(reply["root_pane"]["pane_id"])

    def open_agent_pane(self, folder: str | None = None) -> AgentPane:
        """Open a focused pane running the agent, and wait until it is ready.

        Args:
            folder: A folder in work to run the agent in, while the shell stays in work.
        """
        pane_id = self.open_shell_pane().pane_id
        command = self.agent.program
        if folder:
            (self.work / folder).mkdir()
            command = (f'cmd /d /c "cd /d {folder} && {command}"' if WINDOWS else f"(cd {folder} && {command})")
        self.run_herdr_command("pane", "run", pane_id, command)
        self._wait_until_agent_ready(pane_id)
        return self.pane(pane_id)

    def pane(self, pane_id: str) -> HerdrPane:
        """Return a pane by its ID, as it is now: an AgentPane if Herdr sees the agent in it."""
        info = self.run_herdr_command("pane", "get", pane_id)["pane"]
        if info.get("agent") != self.agent.name:
            return HerdrPane(pane_id)
        session = info.get("agent_session")
        return AgentPane(pane_id, session_id=session["value"] if session else None,
                         agent_folder=self._find_agent_folder(info))

    def pane_ids(self) -> set[str]:
        """Return the IDs of all open panes."""
        return {pane["pane_id"] for pane in self.run_herdr_command("pane", "list")["panes"]}

    def send_message(self, pane: AgentPane, text: str) -> str:
        """Send a pane's agent a message, and return what the model was sent.

        Waits until the agent saved the answer and is ready for another message.
        """
        assert pane.session_id is not None, "without Herdr's integration there is no session to find the answer in"
        self.run_herdr_command("agent", "prompt", pane.pane_id, text)

        def answered() -> bool:
            return self.model.answer in self.agent.conversation(self.home, pane.session_id).partition(text)[2]

        self._server.wait_for(f"the agent to answer {text!r}", answered)
        self._wait_until_agent_ready(pane.pane_id)
        sent = self.model.conversation_with(text)
        assert sent is not None, f"the agent saved an answer to {text!r}, but the model was never sent it"
        return sent

    def wait_for_notification(self):
        """Wait until Herdr's log shows that it accepted a request for a notification. The log leaves out its text."""
        accepted = ('event="api.request.complete"', 'outcome="ok"', 'method="notification.show"')

        def logged() -> bool:
            # Its folder depends on the system.
            return any(all(part in line for part in accepted) for log in self._server.root.rglob("herdr-server.log")
                       for line in log.read_text(encoding="utf-8", errors="replace").splitlines())

        self._server.wait_for("Herdr to accept a notification", logged)

    def run_plugin_action(self, action: str) -> tuple[dict[str, Any], list[HerdrPane]]:
        """Run one of the plugin's actions, as its key does, and return Herdr's log of it and the panes it opened.

        Herdr reads the manifest, starts the plugin and says which pane is focused. Waits until the plugin ends, and
        the agent is ready in each pane it opened. A plugin that refuses opens none.
        """
        earlier = {log["log_id"] for log in self._plugin_logs()}
        panes_before = self.pane_ids()
        self.run_herdr_command("plugin", "action", "invoke", f"{PLUGIN_ID}.{action}")

        def finished() -> dict[str, Any] | None:
            # Herdr lists this run's log once it starts the plugin, and gives it an exit code once it ends.
            return next((log for log in self._plugin_logs()
                         if log["log_id"] not in earlier and "exit_code" in log), None)

        log = self._server.wait_for(f"{action} to finish", finished)
        opened = self.pane_ids() - panes_before
        for pane_id in opened:
            self._wait_until_agent_ready(pane_id)
        return log, [self.pane(pane_id) for pane_id in opened]

    def _find_agent_folder(self, info: dict[str, Any]) -> str | None:
        """Return the folder a pane's agent runs in, from what Herdr says of the pane.

        Herdr reports it as the pane's foreground folder, or on Windows only in its list of running programs.
        """
        if folder := info.get("foreground_cwd"):
            return folder
        programs = self.run_herdr_command("pane", "process-info", "--pane", info["pane_id"])["process_info"]
        return next((program["cwd"] for program in programs["foreground_processes"]
                     if program["pid"] != programs["shell_pid"] and program.get("cwd")), None)

    def _wait_until_agent_ready(self, pane_id: str):
        """Wait until a pane's agent can take a message, and Herdr has its session if it reports one."""

        def ready() -> bool:
            info = self.run_herdr_command("pane", "get", pane_id)["pane"]
            return (info.get("agent") == self.agent.name and info.get("agent_status") in ("idle", "done")
                    and (info.get("agent_session") is not None or not self._integration))
        try:
            self._server.wait_for(f"{self.agent.name} to be ready", ready)
        except AssertionError as e:
            screen = self._server.run("pane", "read", pane_id, "--source", "visible").stdout
            e.add_note(f"The pane shows:\n{screen}")
            raise

    def _plugin_logs(self) -> list[dict[str, Any]]:
        return self.run_herdr_command("plugin", "log", "list", "--plugin", PLUGIN_ID)["logs"]


@contextmanager
def running_herdr_harness(agent: Agent, *, integration: bool) -> Iterator[HerdrHarness]:
    """Start a Herdr with the agent, talking to a fake model, and point this test's process at it.

    The test process gets the environment that the plugin gets when this Herdr runs it, and none of yours: your
    Herdr, your home and your agent settings are out of its reach.
    """
    harness = HerdrHarness(agent, integration=integration)
    try:
        harness.start()
        with mock.patch.dict(os.environ, harness.plugin_env, clear=True):
            yield harness
    finally:
        harness.stop()


@pytest.fixture
def herdr_harness(agent: Agent) -> Iterator[HerdrHarness]:
    """A Herdr of this test's own, with the agent and its Herdr integration, talking to a fake model."""
    with running_herdr_harness(agent, integration=True) as harness:
        yield harness


@pytest.fixture
def herdr_harness_without_agents_integrations(agent: Agent) -> Iterator[HerdrHarness]:
    """A Herdr of this test's own, with the agent talking to a fake model, but without Herdr's integration for it.

    Herdr still sees the agent, but nothing reports its session.
    """
    with running_herdr_harness(agent, integration=False) as harness:
        yield harness
