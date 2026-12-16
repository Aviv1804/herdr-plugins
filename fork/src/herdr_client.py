"""Talk to herdr through its CLI, which is the plugin API."""
import json
import os
import subprocess
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

DEFAULT_TIMEOUT = 10.0


class HerdrClientError(Exception):
    """A herdr call failed. Each subclass says how."""


class HerdrNotFoundError(HerdrClientError):
    """The herdr program could not be started."""

    def __init__(self, binary: str, reason: OSError):
        self.binary = binary
        super().__init__(f"Cannot run herdr ({binary}): {reason.strerror or reason}")


class HerdrTimeoutError(HerdrClientError):
    """A herdr command did not finish in time."""

    def __init__(self, command: list[str], timeout: float):
        self.command = command
        self.timeout = timeout
        super().__init__(f"herdr {' '.join(command[:2])} did not answer within {timeout:g} seconds")


class HerdrCommandError(HerdrClientError):
    """A herdr command ran and failed. herdr's error code and message say why, when it gave them."""

    def __init__(self, command: list[str], returncode: int, code: str | None, message: str | None):
        self.command = command
        self.returncode = returncode
        self.code = code
        """herdr's error code, as "pane_not_found" or "server_not_running"."""
        self.message = message
        reason = message or f"exit status {returncode}"
        super().__init__(f"herdr {' '.join(command[:2])} failed: {reason}")

    @classmethod
    def from_stderr(cls, command: list[str], returncode: int, stderr: str) -> "HerdrCommandError":
        """Read the error herdr wrote, as {"error": {"code": ..., "message": ...}} or as plain text."""
        try:
            error = json.loads(stderr)["error"]
            code, message = error.get("code"), error.get("message")
            if isinstance(code, str) and isinstance(message, str):
                return cls(command, returncode, code, message)
        except (ValueError, KeyError, TypeError, AttributeError):
            pass
        return cls(command, returncode, None, stderr.strip() or None)


class HerdrResponseError(HerdrClientError):
    """A herdr command succeeded, but its reply was unreadable or not what the plugin expects."""

    def __init__(self, command: list[str], reason: str):
        self.command = command
        self.reason = reason
        super().__init__(f"Unexpected reply from herdr {' '.join(command[:2])}: {reason}")


class Placement(StrEnum):
    """Where a new pane opens."""

    RIGHT = "right"
    DOWN = "down"
    TAB = "tab"
    WORKSPACE = "workspace"


class AgentSessionRefKind(StrEnum):
    """AgentSessionRefKind in herdr's API schema: what an AgentSessionInfo's value is."""

    ID = "id"
    PATH = "path"


@dataclass(frozen=True)
class AgentSessionInfo:
    """AgentSessionInfo in herdr's API schema."""

    agent: str
    kind: AgentSessionRefKind
    source: str
    value: str

    @classmethod
    def from_json(cls, session: object) -> "AgentSessionInfo | None":
        """Read an AgentSessionInfo object, or None if it does not match the schema.

        Args:
            session: The agent_session value of a PaneInfo reply.
        """
        if not isinstance(session, dict):
            return None
        fields = {name: session.get(name) for name in ("agent", "source", "value")}
        if not all(isinstance(value, str) for value in fields.values()):
            return None
        try:
            kind = AgentSessionRefKind(session.get("kind"))
        except ValueError:
            return None
        return cls(kind=kind, **fields)


@dataclass(frozen=True)
class AgentInfo:
    """The agent fields of PaneInfo in herdr's API schema."""

    agent: str
    agent_session: AgentSessionInfo | None

    @classmethod
    def from_pane_json(cls, pane: dict[str, Any]) -> "AgentInfo | None":
        """Read the agent fields of a PaneInfo reply, or None if there is no agent.

        Whether they allow a fork is for the caller to decide, so nothing here fails.

        Args:
            pane: The PaneInfo object.
        """
        agent = pane.get("agent")
        if not isinstance(agent, str) or not agent:
            return None
        return cls(
            agent=agent,
            agent_session=AgentSessionInfo.from_json(pane.get("agent_session")),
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
    def __init__(self, binary: str | None = None, timeout: float = DEFAULT_TIMEOUT):
        """Create a client for the herdr command line.

        Args:
            binary: The herdr executable. Defaults to the one that runs the plugin.
            timeout: Seconds each herdr command may take.
        """
        self._binary = binary or os.environ.get("HERDR_BIN_PATH") or "herdr"
        self._timeout = timeout

    def get_current_pane(self) -> Pane:
        """Get the focused pane.

        Returns:
            The pane.

        Raises:
            HerdrClientError: The call failed. HerdrResponseError if the pane has no directory.
        """
        response = self._run_herdr("pane", "current")
        try:
            pane = response["result"]["pane"]
            if not pane.get("cwd"):
                raise HerdrResponseError(["pane", "current"], "no directory for the pane")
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
            raise HerdrResponseError(["pane", "current"], f"missing or wrong field {e}") from e

    def get_foreground_cwd(self, pane: Pane) -> str:
        """Get the directory of the program in a pane's foreground, or the shell's if there is none.

        Works for any pane: a shell only, a running program, or an agent.

        Args:
            pane: The pane.

        Returns:
            The directory.

        Raises:
            HerdrClientError: herdr had to be asked, and the call failed.
        """
        if pane.foreground_cwd:
            return pane.foreground_cwd

        command = ["pane", "process-info", "--pane", pane.pane_id]
        response = self._run_herdr(*command)
        try:
            info = response["result"]["process_info"]
            for process in info["foreground_processes"]:
                if process["pid"] != info["shell_pid"] and process.get("cwd"):
                    return process["cwd"]
        except (KeyError, TypeError, AttributeError) as e:
            raise HerdrResponseError(command, f"missing or wrong field {e}") from e
        return pane.cwd

    def create_pane(self, source: Pane, placement: Placement, cwd: str, new_title: str, launch_command: str) -> str:
        """Create a focused, titled pane beside a pane, and run a command in it.

        Args:
            source: The pane to split, or whose workspace gets the new tab.
            placement: Where the pane opens.
            cwd: The new pane's directory.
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
            if placement is Placement.TAB:
                command += ["--workspace", source.workspace_id]
            pane_field = "root_pane"
        response = self._run_herdr(*command, "--cwd", cwd, "--focus")

        try:
            new_pane_id = response["result"][pane_field]["pane_id"]
        except (KeyError, TypeError) as e:
            raise HerdrResponseError(command, "no new pane") from e

        try:
            self._run_herdr("pane", "rename", new_pane_id, new_title)
            self._run_herdr("pane", "run", new_pane_id, launch_command)
        except HerdrClientError:
            self._close_pane(new_pane_id)
            raise
        return new_pane_id

    def notify(self, title: str, body: str):
        """Show a notification.

        Args:
            title: The headline.
            body: The details.

        Raises:
            HerdrClientError: The call failed.
        """
        self._run_herdr("notification", "show", title, "--body", body)

    def _close_pane(self, pane_id: str):
        """Close a pane."""
        self._run_herdr("pane", "close", pane_id)

    def _run_herdr(self, *args: str) -> dict[str, Any]:
        """Run a herdr command and parse its response, which some commands leave empty.

        Raises:
            HerdrNotFoundError: herdr could not be started.
            HerdrTimeoutError: herdr did not finish in time.
            HerdrCommandError: herdr reported an error.
            HerdrResponseError: herdr's reply is not JSON.
        """
        command = list(args)
        try:
            result = subprocess.run([self._binary, *command], capture_output=True, encoding="utf-8",  # noqa: S603
                                    errors="replace", timeout=self._timeout, check=False)
        except subprocess.TimeoutExpired as e:
            raise HerdrTimeoutError(command, self._timeout) from e
        except OSError as e:
            raise HerdrNotFoundError(self._binary, e) from e
        if result.returncode != 0:
            raise HerdrCommandError.from_stderr(command, result.returncode, result.stderr)
        try:
            return json.loads(result.stdout) if result.stdout.strip() else {}
        except ValueError as e:
            raise HerdrResponseError(command, "not JSON") from e
