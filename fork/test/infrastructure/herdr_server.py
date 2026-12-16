"""A real Herdr server that belongs to one test: its folders, environment, config, start and stop."""
import functools
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from infrastructure.agents.agent import Agent

PLUGIN = Path(__file__).resolve().parents[2]
MANIFEST = tomllib.loads((PLUGIN / "herdr-plugin.toml").read_text(encoding="utf-8"))
PLUGIN_ID = MANIFEST["id"]
WINDOWS = os.name == "nt"
COMMAND_SECONDS = 30.0
WAIT_SECONDS = 60.0

logger = logging.getLogger(__name__)
# pytest shows a failing test's log, but only at the level its loggers let through.
logger.setLevel(logging.INFO)


@functools.cache
def find_herdr() -> str:
    """Return the installed herdr. The tests need it, so without it they fail."""
    minimum = MANIFEST["min_herdr_version"]
    program = shutil.which("herdr")
    if program is None:
        pytest.fail(f"These tests need Herdr {minimum} or newer on PATH. Install it from https://herdr.dev",
                    pytrace=False)
    reply = subprocess.run([program, "--version"], capture_output=True, text=True, check=True).stdout  # noqa: S603
    logger.info("herdr --version -> 0 %s", reply.strip())
    version = re.search(r"\d+\.\d+\.\d+", reply)
    assert version, f"herdr --version replied {reply!r}"
    if [int(part) for part in version[0].split(".")] < [int(part) for part in minimum.split(".")]:
        pytest.fail(f"These tests need Herdr {minimum} or newer, but {program} is {version[0]}", pytrace=False)
    return program


class HerdrServer:
    """A real Herdr server for one test, isolated from your own Herdr."""

    def __init__(self):
        self.herdr_program = find_herdr()
        self.root = Path(tempfile.mkdtemp(prefix="hz-", dir=None if WINDOWS else "/tmp")).resolve()  # noqa: S108
        for name in ("home", "bin", "work", "appdata", "localappdata"):
            (self.root / name).mkdir()
        self.home = self.root / "home"
        self.work = self.root / "work"
        self.env = self._environment()
        self._write_config()
        self._process: subprocess.Popen[bytes] | None = None
        self._replies_while_waiting: dict[tuple[str, ...], tuple[int, str]] | None = None
        """While a wait polls, the last reply to each Herdr command, so it is logged only when its reply changes."""

    def install_agent(self, agent: Agent, model_url: str, *, integration: bool):
        """Make an agent available to the panes, talking to a fake model.

        Args:
            agent: The agent.
            model_url: The fake model it talks to.
            integration: Whether to install Herdr's integration for it, which reports its session.
        """
        program = shutil.which(agent.program)
        if program is None:
            pytest.fail(f"These tests need {agent.program} on PATH. {agent.install_hint}", pytrace=False)
        self._add_program(Path(program).resolve(), agent.program)
        self.env = {name: value for name, value in self.env.items()
                    if not name.upper().startswith(agent.hidden_variables)}
        self.env |= agent.set_up(self.home, self.work, model_url)
        if integration:
            done = self.run("integration", "install", agent.name)
            assert done.returncode == 0, done.stdout + done.stderr

    def start(self):
        logger.info("herdr server, its output in %s", self.root / "server.log")
        with (self.root / "server.log").open("wb") as log:
            self._process = subprocess.Popen(  # noqa: S603
                [self.herdr_program, "server"], env=self.env, cwd=self.root, stdin=subprocess.DEVNULL,
                stdout=log, stderr=log,
            )
        self.wait_for("the Herdr server to start", lambda: self.run("workspace", "list").returncode == 0)

    def install_plugin(self):
        """Make the plugin's actions available, from its folder in this repo. The server must be running."""
        self.run_herdr_command("plugin", "link", str(PLUGIN))

    def stop(self):
        if self._process is not None:
            try:
                if WINDOWS:
                    # A pane closed while its shell starts can leave the shell running in Herdr 0.9.5. It would outlive
                    # the server and hold its folder, so end the server with everything it started.
                    subprocess.run(["taskkill", "/T", "/F", "/PID", str(self._process.pid)],  # noqa: S603, S607
                                   capture_output=True, timeout=COMMAND_SECONDS, check=False)
                else:
                    self.run("server", "stop")
                self._process.wait(10)
            except subprocess.TimeoutExpired:
                logger.info("herdr server did not stop, so it is killed")
                self._process.kill()
                self._process.wait(10)
        self._remove_root()

    def run(self, *args: str) -> subprocess.CompletedProcess[str]:
        """Run a herdr command against this server and log it, whether it works or not."""
        done = subprocess.run([self.herdr_program, *args], env=self.env, capture_output=True,  # noqa: S603
                              encoding="utf-8", errors="replace", timeout=COMMAND_SECONDS, check=False)
        reply = (done.stdout + done.stderr).strip().replace("\n", " ")
        replies = self._replies_while_waiting
        if replies is None or replies.get(args) != (done.returncode, reply):
            logger.info("herdr %s -> %d %s", " ".join(args), done.returncode, reply[:200])
        if replies is not None:
            replies[args] = (done.returncode, reply)
        return done

    def run_herdr_command(self, *args: str) -> dict[str, Any]:
        """Run a herdr command and return its result. If the command fails, so does the test."""
        done = self.run(*args)
        assert done.returncode == 0, f"herdr {args}: {done.stdout}{done.stderr}"
        return json.loads(done.stdout)["result"] if done.stdout.strip() else {}

    def wait_for(self, what: str, check: Callable[[], Any]) -> Any:  # noqa: ANN401
        """Return the first truthy result of check, or fail the test if there is none in time."""
        logger.info("waiting for %s", what)
        started = time.monotonic()
        self._replies_while_waiting = {}
        try:
            while time.monotonic() < started + WAIT_SECONDS:
                if result := check():
                    logger.info("waited %.1f seconds for %s", time.monotonic() - started, what)
                    return result
                time.sleep(0.05)
        finally:
            self._replies_while_waiting = None
        message = f"Waited {WAIT_SECONDS:g} seconds for {what}"
        raise AssertionError(message)

    def _remove_root(self):
        """Delete the server's folder. On Windows a program that is still closing holds it for a moment."""
        def removed() -> bool:
            shutil.rmtree(self.root, ignore_errors=True)
            return not self.root.exists()
        self.wait_for(f"{self.root} to be deleted", removed)

    def _add_program(self, program: Path, name: str):
        """Make a program available to the panes under a name."""
        if WINDOWS:
            shutil.copy(program, self.root / "bin" / f"{name}.exe")
        else:
            (self.root / "bin" / name).symlink_to(program)

    def _environment(self) -> dict[str, str]:
        outside = {name: value for name, value in os.environ.items()
                   if not name.upper().startswith("HERDR")}
        home = str(self.home)
        # The Python running the tests also runs the plugin's actions.
        system = os.environ["PATH"] if WINDOWS else "/usr/bin:/bin"
        path = os.pathsep.join([str(self.root / "bin"), str(Path(sys.executable).parent), system])
        return outside | {
            "HOME": home,
            "USERPROFILE": home,
            "APPDATA": str(self.root / "appdata"),
            "LOCALAPPDATA": str(self.root / "localappdata"),
            "XDG_CONFIG_HOME": str(self.home / ".config"),
            "XDG_STATE_HOME": str(self.home / ".local" / "state"),
            "XDG_DATA_HOME": str(self.home / ".local" / "share"),
            "PATH": path,
            "PYTHONDONTWRITEBYTECODE": "1",
            "HERDR_CONFIG_PATH": str(self.root / "config.toml"),
            "HERDR_SOCKET_PATH": str(self.root / "h.sock"),
        }

    def _write_config(self):
        """Give panes a plain shell, so your own shell settings cannot change the result, and stay offline."""
        shell = "/bin/sh"
        if WINDOWS:
            # Herdr gives a Windows pane the PATH in the registry, so the shell itself puts our programs first.
            script = self.root / "bin" / "shell.cmd"
            script.write_text(f'@set "PATH={self.root / "bin"};%PATH%"\n@cmd.exe /d /q /k\n', encoding="utf-8")
            shell = str(script)
        (self.root / "config.toml").write_text(
            f"[terminal]\ndefault_shell = '{shell}'\nshell_mode = 'non_login'\n"
            "[update]\nversion_check = false\nmanifest_check = false\n", encoding="utf-8")
