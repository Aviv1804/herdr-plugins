"""Talk to herdr through its CLI, which is the plugin API."""
import json
import os
import subprocess
from dataclasses import dataclass
from enum import StrEnum
from typing import Any


class HerdrClientError(Exception):
    """A herdr call failed or its reply was unreadable."""


class Placement(StrEnum):
    """Where a new pane opens."""

    RIGHT = "right"
    DOWN = "down"
    TAB = "tab"
    WORKSPACE = "workspace"


@dataclass(frozen=True)
class AgentSession:
    """AgentSessionInfo in herdr's API schema."""

    agent: str | None
    kind: str | None
    value: str | None
    source: str | None

    @classmethod
    def from_json(cls, session: Any) -> "AgentSession | None":
        """Read an AgentSessionInfo object as it is, or None if it is not an object.

        Args:
            session: The agent_session value of a PaneInfo reply.
        """
        if not isinstance(session, dict):
            return None
        return cls(agent=session.get("agent"), kind=session.get("kind"), value=session.get("value"),
                   source=session.get("source"))


@dataclass(frozen=True)
class AgentInfo:
    """The agent fields of PaneInfo in herdr's API schema."""

    agent: str
    status: str | None
    session: AgentSession | None
    display_agent: str | None = None

    @classmethod
    def from_pane_json(cls, pane: dict[str, Any]) -> "AgentInfo | None":
        """Read the agent fields of a PaneInfo reply as they are, or None if there is no agent.

        Whether they allow a fork is for the caller to decide, so nothing here fails.

        Args:
            pane: The PaneInfo object.
        """
        agent = pane.get("agent")
        if not isinstance(agent, str) or not agent:
            return None
        return cls(
            agent=agent,
            status=pane.get("agent_status"),
            session=AgentSession.from_json(pane.get("agent_session")),
            display_agent=pane.get("display_agent"),
        )


@dataclass(frozen=True)
class Pane:
    """PaneInfo in herdr's API schema, limited to what the plugin reads."""

    pane_id: str
    tab_id: str
    workspace_id: str
    cwd: str
    agent: AgentInfo | None
    """None when herdr reports no agent in the pane."""
    label: str | None = None
    foreground_cwd: str | None = None


class HerdrClient:
    def __init__(self, binary: str | None = None):
        """Create a client for the herdr command line.

        Args:
            binary: The herdr executable. Defaults to the one that runs the plugin.
        """
        self._binary = binary or os.environ.get("HERDR_BIN_PATH") or "herdr"

    def current_pane(self) -> Pane:
        """Get the focused pane.

        Returns:
            The pane.

        Raises:
            HerdrClientError: The call failed, or the pane has no directory.
        """
        response = self._run_herdr("pane", "current")
        try:
            pane = response["result"]["pane"]
            if not pane.get("cwd"):
                raise HerdrClientError("herdr did not report this pane's directory")
            return Pane(
                pane_id=pane["pane_id"],
                tab_id=pane["tab_id"],
                workspace_id=pane["workspace_id"],
                cwd=pane["cwd"],
                agent=AgentInfo.from_pane_json(pane),
                label=pane.get("label"),
                foreground_cwd=pane.get("foreground_cwd"),
            )
        except (KeyError, TypeError, AttributeError) as e:
            raise HerdrClientError(f"unexpected reply from herdr pane current: {e!r}") from e

    def create_pane(self, source: Pane, placement: Placement, new_title: str, launch_command: str) -> str:
        """Create a focused, titled pane where the source pane's agent is, and run a command in it.

        Args:
            source: The pane to split, and whose agent's directory to use.
            placement: Where the pane opens.
            new_title: The new pane's title.
            launch_command: The shell command to type into it, already quoted.

        Returns:
            The new pane's ID.

        Raises:
            HerdrClientError: No pane was created, or the command could not be run in it.
        """
        if placement in (Placement.RIGHT, Placement.DOWN):
            command = ["pane", "split", "--pane", source.pane_id, "--direction", placement]
            pane_field = "pane"
        else:
            command = [placement, "create"]
            if placement is Placement.TAB:  # otherwise herdr uses the focused workspace
                command += ["--workspace", source.workspace_id]
            pane_field = "root_pane"
        response = self._run_herdr(*command, "--cwd", self._agent_cwd(source), "--focus")

        try:
            new_pane_id = response["result"][pane_field]["pane_id"]
        except (KeyError, TypeError) as e:
            raise HerdrClientError("herdr did not report the new pane") from e

        try:
            self._run_herdr("pane", "rename", new_pane_id, new_title)
            self._run_herdr("pane", "run", new_pane_id, launch_command)
        except HerdrClientError:
            self._close_pane(new_pane_id)
            raise
        return new_pane_id

    def notify(self, title: str, body: str) -> None:
        """Show a notification.

        Args:
            title: The headline.
            body: The details.

        Raises:
            HerdrClientError: The call failed.
        """
        self._run_herdr("notification", "show", title, "--body", body)

    def _agent_cwd(self, pane: Pane) -> str:
        """Get the directory the pane's agent is running in, falling back to the pane's.

        herdr on Windows reports no foreground_cwd, so ask for the agent process there.
        """
        if pane.foreground_cwd:
            return pane.foreground_cwd
        response = self._run_herdr("pane", "process-info", "--pane", pane.pane_id)
        try:
            info = response["result"]["process_info"]
            for process in info["foreground_processes"]:
                # The shell's own process directory can be stale, as in PowerShell after cd.
                if process["pid"] != info["shell_pid"] and process.get("cwd"):
                    return process["cwd"]
        except (KeyError, TypeError, AttributeError) as e:
            raise HerdrClientError("unexpected reply from herdr pane process-info") from e
        return pane.cwd

    def _close_pane(self, pane_id: str) -> None:
        """Close a pane."""
        self._run_herdr("pane", "close", pane_id)

    def _run_herdr(self, *args: str) -> dict[str, Any]:
        """Run a herdr command and parse its response, which some commands leave empty."""
        name = f"herdr {' '.join(args[:1])}"
        try:
            output = subprocess.run([self._binary, *args], capture_output=True, encoding="utf-8", check=True).stdout
            return json.loads(output) if output.strip() else {}
        except (OSError, subprocess.CalledProcessError) as e:
            raise HerdrClientError(f"{name} failed: {e}") from e
        except ValueError as e:
            raise HerdrClientError(f"unreadable response from {name}") from e
