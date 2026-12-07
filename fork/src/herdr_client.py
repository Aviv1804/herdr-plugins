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

    kind: str
    value: str


@dataclass(frozen=True)
class Pane:
    """PaneInfo in herdr's API schema, limited to what the plugin reads."""

    pane_id: str
    tab_id: str
    workspace_id: str
    cwd: str
    agent: str | None
    agent_session: AgentSession | None
    label: str | None = None
    foreground_cwd: str | None = None


def _error_reason(stderr: str) -> str:
    """Get the message from herdr's JSON error, or all of stderr if it is something else."""
    try:
        return str(json.loads(stderr)["error"]["message"])
    except (ValueError, KeyError, TypeError):
        return stderr.strip()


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
            session = pane.get("agent_session")
            if not pane.get("cwd"):
                raise HerdrClientError("herdr did not report this pane's directory")
            return Pane(
                pane_id=pane["pane_id"],
                tab_id=pane["tab_id"],
                workspace_id=pane["workspace_id"],
                cwd=pane["cwd"],
                agent=pane.get("agent"),
                agent_session=AgentSession(session["kind"], session["value"]) if session else None,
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
        # A split reports the new pane as "pane"; a new tab or workspace as "root_pane".
        if placement in (Placement.RIGHT, Placement.DOWN):
            command = ["pane", "split", "--pane", source.pane_id, "--direction", placement]
            pane_field = "pane"
        else:
            command = [placement, "create"]
            if placement is Placement.TAB:  # otherwise herdr uses the focused workspace
                command += ["--workspace", source.workspace_id]
            pane_field = "root_pane"
        # The agent may have moved away from the shell's directory, for example into a git worktree.
        response = self._run_herdr(*command, "--cwd", source.foreground_cwd or source.cwd, "--focus")
        try:
            new_pane_id = response["result"][pane_field]["pane_id"]
        except (KeyError, TypeError) as e:
            raise HerdrClientError("herdr did not report the new pane") from e
        try:
            self._run_herdr("pane", "rename", new_pane_id, new_title)
        except HerdrClientError:
            pass  # the title is cosmetic
        try:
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
            Nothing: this is how failures get reported, so its own are ignored.
        """
        try:
            self._run_herdr("notification", "show", title, "--body", body)
        except HerdrClientError:
            pass

    def _close_pane(self, pane_id: str) -> None:
        """Close a pane, ignoring failure so that the error which led here is the one reported."""
        try:
            self._run_herdr("pane", "close", pane_id)
        except HerdrClientError:
            pass

    def _run_herdr(self, *args: str) -> dict[str, Any]:
        """Run a herdr command and parse its response, which some commands leave empty."""
        name = f"herdr {' '.join(args[:2])}"
        try:
            output = subprocess.run([self._binary, *args], capture_output=True, encoding="utf-8", check=True).stdout
            return json.loads(output) if output.strip() else {}
        except subprocess.CalledProcessError as e:
            raise HerdrClientError(f"{name} failed: {_error_reason(e.stderr) or e}") from e
        except OSError as e:
            raise HerdrClientError(f"{name} failed: {e}") from e
        except ValueError as e:
            raise HerdrClientError(f"unreadable response from {name}") from e
