"""Talk to herdr through its CLI, which is the plugin API."""
import json
import os
import shlex
import subprocess
from dataclasses import dataclass
from enum import StrEnum

from .agents import FORKABLE_AGENTS, Forkable


class HerdrError(Exception):
    """A herdr call failed or its reply was unreadable."""


class Target(StrEnum):
    """Where a new pane opens."""

    RIGHT = "right"
    DOWN = "down"
    TAB = "tab"
    WORKSPACE = "workspace"


@dataclass(frozen=True)
class Pane:
    id: str
    tab_id: str
    cwd: str
    agent: str | None
    session_id: str | None

    @property
    def forkable(self) -> Forkable | None:
        """How to fork this pane's agent, or None if that agent can't be forked."""
        agent = FORKABLE_AGENTS.get(self.agent)
        return agent(self.session_id) if agent else None


class Herdr:
    def __init__(self, binary: str | None = None):
        self._binary = binary or os.environ.get("HERDR_BIN_PATH") or "herdr"

    def current_pane(self) -> Pane:
        reply = self._json("pane", "current")
        try:
            pane = reply["result"]["pane"]
            return Pane(
                id=pane["pane_id"],
                tab_id=pane["tab_id"],
                cwd=pane["cwd"],
                agent=pane.get("agent"),
                session_id=(pane.get("agent_session") or {}).get("value"),
            )
        except (KeyError, TypeError, AttributeError) as e:
            raise HerdrError(f"unexpected reply from herdr pane current: {e!r}") from e

    def open_pane(self, target: Target, source: Pane) -> str:
        """Open a focused pane in the source's directory and return its id."""
        if target in (Target.RIGHT, Target.DOWN):
            command = ["pane", "split", "--pane", source.id, "--direction", target]
        else:
            command = [target, "create"]
        reply = self._json(*command, "--cwd", source.cwd, "--focus")
        new = next((p for p in self._pane_ids(reply) if p != source.id), None)
        if not new:
            raise HerdrError("herdr did not report the new pane")
        return new

    def tab_label(self, tab_id: str) -> str:
        reply = self._json("tab", "get", tab_id)
        try:
            return reply["result"]["tab"].get("label") or ""
        except (KeyError, TypeError, AttributeError) as e:
            raise HerdrError(f"unexpected reply from herdr tab get: {e!r}") from e

    def run(self, pane_id: str, argv: list[str]) -> None:
        """Type a command into the pane's shell."""
        self._call("pane", "run", pane_id, shlex.join(argv))

    def rename_pane(self, pane_id: str, label: str) -> None:
        self._call("pane", "rename", pane_id, label)

    def notify(self, title: str, body: str) -> None:
        """Show a notification. Never raises: it is how failures get reported."""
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
