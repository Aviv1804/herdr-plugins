"""A real Herdr that belongs to one test, with a fake claude that records how it was started, or the real one."""
import atexit
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

PLUGIN = Path(__file__).resolve().parent.parent
FORK = PLUGIN / "src" / "fork.py"
SESSION_ID = "0f8fad5b-d9cb-469f-a165-70867728950e"
WINDOWS = os.name == "nt"
WAIT_SECONDS = 30.0
COMMAND_SECONDS = 30.0
API_KEY = "sk-ant-not-a-real-key-for-the-fake-api"

# Each fake writes its directory and arguments, one per line, to ../records, then stays open as claude does.
# The record is renamed into place, so a test never reads half of it.
FAKE_CLAUDE_SH = """#!/bin/sh
record="$(dirname "$0")/../records/$$"
{ pwd; for arg in "$@"; do printf '%s\\n' "$arg"; done; } > "$record.tmp"
mv "$record.tmp" "$record.txt"
sleep 60
"""
# Herdr on Windows finds an agent by its .exe, so there the fake is compiled.
FAKE_CLAUDE_CS = r"""
using System; using System.Diagnostics; using System.IO; using System.Threading;
class Claude {
    static void Main(string[] args) {
        string records = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, @"..\records");
        string record = Path.Combine(records, Process.GetCurrentProcess().Id.ToString());
        string lines = string.Concat(Array.ConvertAll(args, arg => arg + "\n"));
        File.WriteAllText(record + ".tmp", Environment.CurrentDirectory + "\n" + lines);
        File.Move(record + ".tmp", record + ".txt");
        // Closing a pane does not end it on Windows, so it also ends when the sandbox says so.
        for (int i = 0; i < 600 && !File.Exists(Path.Combine(records, "stop")); i++) Thread.Sleep(100);
    }
}
"""


@dataclass(frozen=True)
class Launch:
    """One start of the fake claude."""

    cwd: str
    args: list[str]


def wait_for(what: str, check: Callable[[], Any]) -> Any:  # noqa: ANN401
    """Return the first truthy result of check, or fail the test if there is none in time."""
    deadline = time.monotonic() + WAIT_SECONDS
    while time.monotonic() < deadline:
        if result := check():
            return result
        time.sleep(0.05)
    message = f"Waited {WAIT_SECONDS:g} seconds for {what}"
    raise AssertionError(message)


class Sandbox:
    """A Herdr server with its own home, config and socket. It cannot reach the Herdr you are using."""

    def __init__(self, herdr: str):
        self._herdr = herdr
        # A socket path must be short, and macOS's own temporary folder is long.
        self.root = Path(tempfile.mkdtemp(prefix="hz-", dir=None if WINDOWS else "/tmp")).resolve()  # noqa: S108
        for name in ("home", "bin", "records", "work", "appdata", "localappdata"):
            (self.root / name).mkdir()
        self.work = self.root / "work"
        self.env = self._environment()
        self._write_config()
        self._server: subprocess.Popen[bytes] | None = None

    def use_fake_claude(self):
        """Put a claude in the panes that only records how it was started."""
        if WINDOWS:
            shutil.copy(_compiled_fake_claude(), self.root / "bin" / "claude.exe")
            return
        claude = self.root / "bin" / "claude"
        claude.write_text(FAKE_CLAUDE_SH)
        claude.chmod(0o755)

    def use_real_claude(self, claude: str, api_url: str):
        """Put the real claude in the panes, with Herdr's integration, talking to the API at a URL."""
        program = Path(claude).resolve()
        if WINDOWS:
            shutil.copy(program, self.root / "bin" / "claude.exe")
        else:
            (self.root / "bin" / "claude").symlink_to(program)
        self.env |= {
            "ANTHROPIC_BASE_URL": api_url,
            "ANTHROPIC_API_KEY": API_KEY,
            "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
            "DISABLE_AUTOUPDATER": "1",
        }
        # What Claude saves once its first questions are answered: theme, API key and trusting the folder.
        home = self.root / "home"
        trust = {"hasTrustDialogAccepted": True, "hasCompletedProjectOnboarding": True}
        (home / ".claude").mkdir()
        (home / ".claude.json").write_text(json.dumps({
            "hasCompletedOnboarding": True,
            "theme": "dark",
            "customApiKeyResponses": {"approved": [API_KEY[-20:]], "rejected": []},
            "projects": {str(self.work): trust, self.work.as_posix(): trust},
        }), encoding="utf-8")
        done = self._run("integration", "install", "claude")
        assert done.returncode == 0, done.stdout + done.stderr

    def start(self):
        with (self.root / "server.log").open("wb") as log:
            self._server = subprocess.Popen(  # noqa: S603
                [self._herdr, "server"], env=self.env, cwd=self.root, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
            )
        wait_for("the Herdr server to start", lambda: self._run("workspace", "list").returncode == 0)

    def stop(self):
        if self._server is not None:
            self._run("server", "stop")
            try:
                self._server.wait(10)
            except subprocess.TimeoutExpired:
                self._server.kill()
                self._server.wait(10)
        (self.root / "records" / "stop").touch()
        _remove(self.root)

    def herdr(self, *args: str) -> dict[str, Any]:
        """Run a herdr command that must work, and return its result."""
        done = self._run(*args)
        assert done.returncode == 0, f"herdr {args}: {done.stdout}{done.stderr}"
        return json.loads(done.stdout)["result"] if done.stdout.strip() else {}

    def open_shell_pane(self) -> str:
        """Open a focused pane with only a shell, and return its ID."""
        return self.herdr("workspace", "create", "--cwd", str(self.work), "--focus")["root_pane"]["pane_id"]

    def open_claude_pane(self, session_id: str | None = SESSION_ID, agent_folder: str | None = None) -> str:
        """Open a focused pane running the fake claude, and return its ID.

        Args:
            session_id: The session to report for it, as Herdr's Claude integration does. None reports nothing.
            agent_folder: A folder in work to run claude in, while the shell stays in work.
        """
        pane = self.open_shell_pane()
        command = "claude"
        if agent_folder:
            (self.work / agent_folder).mkdir()
            command = (f'cmd /d /c "cd /d {agent_folder} && claude"' if WINDOWS
                       else f"(cd {agent_folder} && claude)")
        self.herdr("pane", "run", pane, command)
        # If this fails, the pane may have started another claude, such as your own.
        wait_for("the fake claude to start", self.launches)
        wait_for("Herdr to notice claude", lambda: self.pane(pane).get("agent") == "claude")
        if session_id is not None:
            self.herdr("pane", "report-agent-session", pane, "--source", "herdr:claude", "--agent", "claude",
                       "--agent-session-id", session_id)
        return pane

    def run_action(self, action: str):
        """Run an action as a key does: Herdr reads the manifest, starts the plugin and says which pane is focused."""
        self.herdr("plugin", "link", str(PLUGIN))
        self.herdr("plugin", "action", "invoke", f"hazan.fork.{action}")

        def finished() -> dict[str, Any] | None:
            log = self.herdr("plugin", "log", "list", "--plugin", "hazan.fork")["logs"][0]
            return None if log["status"] == "running" else log

        log = wait_for(f"{action} to finish", finished)
        assert log["exit_code"] == 0, log

    def transcript(self, session_id: str) -> str:
        """Return what Claude has saved of a session, or nothing if it has not saved it yet."""
        files = (self.root / "home" / ".claude" / "projects").glob(f"*/{session_id}.jsonl")
        return "".join(file.read_text(encoding="utf-8") for file in files)

    def screen(self, pane_id: str) -> str:
        """Return the text a pane shows."""
        return self._run("pane", "read", pane_id, "--source", "visible").stdout

    def save_transcript(self):
        """Save the session's transcript where Claude Code does, as it does at the first message."""
        folder = self.root / "home" / ".claude" / "projects" / "-work"
        folder.mkdir(parents=True)
        (folder / f"{SESSION_ID}.jsonl").write_text("{}\n")

    def pane(self, pane_id: str) -> dict[str, Any]:
        return self.herdr("pane", "get", pane_id)["pane"]

    def panes(self) -> dict[str, dict[str, Any]]:
        """Return every pane by its ID."""
        return {pane["pane_id"]: pane for pane in self.herdr("pane", "list")["panes"]}

    def launches(self) -> list[Launch]:
        """Return the starts of the fake claude, oldest first."""
        records = sorted((self.root / "records").glob("*.txt"), key=lambda path: path.stat().st_mtime_ns)
        lines = [record.read_text(encoding="utf-8").splitlines() for record in records]
        return [Launch(cwd=cwd, args=args) for cwd, *args in lines]

    def _run(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run([self._herdr, *args], env=self.env, capture_output=True, encoding="utf-8",  # noqa: S603
                              errors="replace", timeout=COMMAND_SECONDS, check=False)

    def _environment(self) -> dict[str, str]:
        outside = {name: value for name, value in os.environ.items()
                   if not name.upper().startswith(("HERDR", "CLAUDE", "ANTHROPIC"))}
        home = str(self.root / "home")
        # The Python running the tests also runs the plugin's actions.
        system = os.environ["PATH"] if WINDOWS else "/usr/bin:/bin"
        path = os.pathsep.join([str(self.root / "bin"), str(Path(sys.executable).parent), system])
        return outside | {
            "HOME": home,
            "USERPROFILE": home,
            "APPDATA": str(self.root / "appdata"),
            "LOCALAPPDATA": str(self.root / "localappdata"),
            "XDG_CONFIG_HOME": str(self.root / "home" / ".config"),
            "XDG_STATE_HOME": str(self.root / "home" / ".local" / "state"),
            "XDG_DATA_HOME": str(self.root / "home" / ".local" / "share"),
            "PATH": path,
            "PYTHONDONTWRITEBYTECODE": "1",
            "HERDR_CONFIG_PATH": str(self.root / "config.toml"),
            "HERDR_SOCKET_PATH": str(self.root / "h.sock"),
        }

    def _write_config(self):
        """Give panes a plain shell, so your own shell settings cannot change the result, and stay offline."""
        shell = "/bin/sh"
        if WINDOWS:
            # Herdr gives a Windows pane the PATH in the registry, so the shell itself puts our claude first.
            script = self.root / "bin" / "shell.cmd"
            script.write_text(f'@set "PATH={self.root / "bin"};%PATH%"\n@cmd.exe /d /q /k\n', encoding="utf-8")
            shell = str(script)
        (self.root / "config.toml").write_text(
            f"[terminal]\ndefault_shell = '{shell}'\nshell_mode = 'non_login'\n"
            "[update]\nversion_check = false\nmanifest_check = false\n", encoding="utf-8")


def _remove(folder: Path):
    """Delete a folder. On Windows a program that is still closing holds its folder for a moment."""
    def removed() -> bool:
        shutil.rmtree(folder, ignore_errors=True)
        return not folder.exists()
    wait_for(f"{folder} to be deleted", removed)


@cache
def _compiled_fake_claude() -> Path:
    """Compile the fake claude once, with the C# compiler that is part of Windows."""
    folder = Path(tempfile.mkdtemp(prefix="hz-claude-"))
    atexit.register(_remove, folder)
    source = folder / "claude.cs"
    source.write_text(FAKE_CLAUDE_CS, encoding="utf-8")
    compiler = Path(os.environ["WINDIR"]) / "Microsoft.NET" / "Framework64" / "v4.0.30319" / "csc.exe"
    program = folder / "claude.exe"
    subprocess.run([str(compiler), "/nologo", f"/out:{program}", str(source)], check=True)  # noqa: S603
    return program
