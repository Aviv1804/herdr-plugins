"""Fixtures shared by the tests."""
import json
import os
import re
import shutil
import subprocess
import sys
import tomllib
from collections.abc import Iterator
from dataclasses import asdict, dataclass
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))

from fake_anthropic import FakeAnthropic  # noqa: E402
from sandbox import PLUGIN, WINDOWS, Sandbox  # noqa: E402


@dataclass(frozen=True)
class Call:
    """A herdr command the plugin ran."""

    args: list[str]
    status: int


@dataclass(frozen=True)
class Reply:
    """What a command replies instead of reaching herdr."""

    stdout: str = ""
    stderr: str = ""
    status: int = 0
    delay: float = 0


class HerdrProxy:
    """A herdr program that records its calls and passes them on to the real herdr."""

    def __init__(self, folder: Path, herdr: str):
        self._folder = folder
        self._herdr = herdr
        self._replies: dict[str, Reply] = {}
        self._save()
        command = f'"{sys.executable}" "{HERE / "proxy_herdr.py"}" "{folder}"'
        self.program = folder / ("herdr.cmd" if WINDOWS else "herdr")
        self.program.write_text(f"@{command} %*\n" if WINDOWS else f'#!/bin/sh\nexec {command} "$@"\n')
        self.program.chmod(0o755)

    def replace(self, command: str, reply: Reply):
        """Give this reply to a command, such as "pane rename", instead of running it."""
        self._replies[command] = reply
        self._save()

    def calls(self) -> list[Call]:
        path = self._folder / "calls.jsonl"
        if not path.exists():
            return []
        return [Call(**json.loads(line)) for line in path.read_text(encoding="utf-8").splitlines()]

    def _save(self):
        replies = {command: asdict(reply) for command, reply in self._replies.items()}
        setup = {"herdr": self._herdr, "replies": replies}
        (self._folder / "setup.json").write_text(json.dumps(setup), encoding="utf-8")


@pytest.fixture(autouse=True)
def _outside_any_herdr(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Keep the tests away from the Herdr they may be running in."""
    for name in os.environ:
        if name.startswith("HERDR"):
            monkeypatch.delenv(name)
    monkeypatch.setenv("HERDR_SOCKET_PATH", str(tmp_path / "no-server.sock"))


@pytest.fixture(scope="session")
def herdr() -> str:
    """Return the installed herdr. The tests need it, so without it they fail."""
    minimum = tomllib.loads((PLUGIN / "herdr-plugin.toml").read_text(encoding="utf-8"))["min_herdr_version"]
    program = shutil.which("herdr")
    if program is None:
        pytest.fail(f"These tests need Herdr {minimum} or newer on PATH. Install it from https://herdr.dev",
                    pytrace=False)
    reply = subprocess.run([program, "--version"], capture_output=True, text=True, check=True).stdout  # noqa: S603
    version = re.search(r"\d+\.\d+\.\d+", reply)
    assert version, f"herdr --version replied {reply!r}"
    if [int(part) for part in version[0].split(".")] < [int(part) for part in minimum.split(".")]:
        pytest.fail(f"These tests need Herdr {minimum} or newer, but {program} is {version[0]}", pytrace=False)
    return program


@pytest.fixture
def proxy(tmp_path: Path, herdr: str) -> HerdrProxy:
    folder = tmp_path / "proxy"
    folder.mkdir()
    return HerdrProxy(folder, herdr)


@pytest.fixture
def empty_sandbox(herdr: str, monkeypatch: pytest.MonkeyPatch) -> Iterator[Sandbox]:
    """Prepare a Herdr for this test alone, and point this process at it. It has no claude and is not started."""
    sandbox = Sandbox(herdr)
    monkeypatch.setenv("HERDR_SOCKET_PATH", sandbox.env["HERDR_SOCKET_PATH"])
    try:
        yield sandbox
    finally:
        sandbox.stop()


@pytest.fixture
def sandbox(empty_sandbox: Sandbox) -> Sandbox:
    """Start a Herdr with the fake claude."""
    empty_sandbox.use_fake_claude()
    empty_sandbox.start()
    return empty_sandbox


@pytest.fixture
def anthropic() -> Iterator[FakeAnthropic]:
    server = FakeAnthropic()
    yield server
    server.stop()


@pytest.fixture
def real_claude_sandbox(empty_sandbox: Sandbox, anthropic: FakeAnthropic) -> Sandbox:
    """Start a Herdr with the installed Claude Code. The test needs it, so without it the test fails."""
    claude = shutil.which("claude")
    if claude is None:
        pytest.fail("This test needs Claude Code on PATH. Install it from https://claude.com/claude-code",
                    pytrace=False)
    empty_sandbox.use_real_claude(claude, anthropic.url)
    empty_sandbox.start()
    return empty_sandbox
