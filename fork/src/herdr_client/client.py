"""Talk to herdr through its CLI, which is the plugin API."""
import json
import os
import shlex
import subprocess
from dataclasses import dataclass
from enum import StrEnum


class HerdrError(Exception):
    """A herdr call failed or its reply was unreadable."""


class Placement(StrEnum):
    """Where a new pane opens."""

    RIGHT = "right"
    DOWN = "down"
    TAB = "tab"
    WORKSPACE = "workspace"


@dataclass(frozen=True)
class AgentSession:
    kind: str  # "id" or "path"
    value: str


@dataclass(frozen=True)
class Pane:
    id: str
    tab_id: str
    cwd: str
    agent: str | None
    agent_session: AgentSession | None


class Herdr:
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
            HerdrError: The call failed, or the pane has no directory.
        """
        reply = self._json("pane", "current")
        try:
            pane = reply["result"]["pane"]
            session = pane.get("agent_session")
            if not pane.get("cwd"):
                raise HerdrError("herdr did not report this pane's directory")
            return Pane(
                id=pane["pane_id"],
                tab_id=pane["tab_id"],
                cwd=pane["cwd"],
                agent=pane.get("agent"),
                agent_session=AgentSession(session["kind"], session["value"]) if session else None,
            )
        except (KeyError, TypeError, AttributeError) as e:
            raise HerdrError(f"unexpected reply from herdr pane current: {e!r}") from e

    def create_pane(self, placement: Placement, source: Pane) -> str:
        """Create a focused pane in the source pane's directory.

        Args:
            placement: Where the pane opens.
            source: The pane to split, and whose directory to use.

        Returns:
            The new pane's ID.

        Raises:
            HerdrError: The call failed, or no new pane was reported.
        """
        if placement in (Placement.RIGHT, Placement.DOWN):
            command = ["pane", "split", "--pane", source.id, "--direction", placement]
        else:
            command = [placement, "create"]
        reply = self._json(*command, "--cwd", source.cwd, "--focus")
        new = next((p for p in self._pane_ids(reply) if p != source.id), None)
        if not new:
            raise HerdrError("herdr did not report the new pane")
        return new

    def tab_label(self, tab_id: str) -> str:
        """Get a tab's title.

        Args:
            tab_id: The tab.

        Returns:
            The title, or an empty string if it has none.

        Raises:
            HerdrError: The call failed.
        """
        reply = self._json("tab", "get", tab_id)
        try:
            return reply["result"]["tab"].get("label") or ""
        except (KeyError, TypeError, AttributeError) as e:
            raise HerdrError(f"unexpected reply from herdr tab get: {e!r}") from e

    def run(self, pane_id: str, argv: list[str]) -> None:
        """Type a command into the pane's shell.

        Args:
            pane_id: The pane.
            argv: The command and its arguments.

        Raises:
            HerdrError: The call failed.
        """
        self._call("pane", "run", pane_id, shlex.join(argv))

    def rename_pane(self, pane_id: str, label: str) -> None:
        """Set a pane's title.

        Args:
            pane_id: The pane.
            label: The new title.

        Raises:
            HerdrError: The call failed.
        """
        self._call("pane", "rename", pane_id, label)

    def notify(self, title: str, body: str) -> None:
        """Show a notification.

        Args:
            title: The headline.
            body: The details.

        Raises:
            Nothing: this is how failures get reported, so its own are ignored.
        """
        try:
            self._call("notification", "show", title, "--body", body)
        except HerdrError:
            pass

    def _call(self, *args: str) -> str:
        try:
            return subprocess.run([self._binary, *args], capture_output=True, encoding="utf-8", check=True).stdout
        except (OSError, subprocess.CalledProcessError) as e:
            raise HerdrError(f"herdr {' '.join(args[:2])} failed: {e}") from e

    def _json(self, *args: str):
        try:
            return json.loads(self._call(*args))
        except ValueError as e:
            raise HerdrError(f"unreadable reply from herdr {' '.join(args[:2])}") from e

    @staticmethod
    def _pane_ids(node):
        """Every pane_id in a reply; create commands nest it differently."""
        if isinstance(node, dict):
            if isinstance(node.get("pane_id"), str):
                yield node["pane_id"]
            node = list(node.values())
        if isinstance(node, list):
            for child in node:
                yield from Herdr._pane_ids(child)
