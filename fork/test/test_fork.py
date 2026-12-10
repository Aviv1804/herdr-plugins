"""Behavior tests for fork.py against a stub herdr. No real herdr or claude needed."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
FORK = HERE.parent / "src" / "fork.py"
STUB = HERE / ("stub_herdr.cmd" if os.name == "nt" else "stub_herdr.py")
SESSION_ID = "0f8fad5b-d9cb-469f-a165-70867728950e"
USAGE_ERROR = 2


class ForkRunner:
    """Runs fork.py against the stub herdr and reads back the calls it made."""

    def __init__(self, tmp: Path):
        self.tmp = tmp
        self.mode = ""
        self.log = tmp / "log"
        self.log.write_text("")
        self.transcript = tmp / "claude" / "projects" / "-work" / f"{SESSION_ID}.jsonl"
        self.transcript.parent.mkdir(parents=True)
        self.transcript.write_text("{}\n")

    def fork(self, fixture: str, *args: str) -> subprocess.CompletedProcess[str]:
        return self._run(HERE / "fixtures" / f"{fixture}.json", *args)

    def fork_claude_pane_with(self, *args: str, **pane_fields: object) -> subprocess.CompletedProcess[str]:
        """Fork the claude-pane fixture with some of its pane fields changed."""
        reply = json.loads((HERE / "fixtures" / "claude-pane.json").read_text(encoding="utf-8"))
        reply["result"]["pane"].update(pane_fields)
        current = self.tmp / "current.json"
        current.write_text(json.dumps(reply), encoding="utf-8")
        return self._run(current, *args)

    def calls(self) -> list[str]:
        return self.log.read_text(encoding="utf-8").splitlines()

    def _run(self, current: Path, *args: str) -> subprocess.CompletedProcess[str]:
        env = dict(
            os.environ,
            HERDR_BIN_PATH=str(STUB),
            # If the stub were bypassed, a real herdr must not reach a running server.
            HERDR_SOCKET_PATH=str(self.tmp / "no-server.sock"),
            CLAUDE_CONFIG_DIR=str(self.tmp / "claude"),
            STUB_LOG=str(self.log),
            STUB_MODE=self.mode,
            STUB_CURRENT=str(current),
        )
        # This Python running fork.py, with an argument list and no shell.
        return subprocess.run(  # noqa: S603
            [sys.executable, str(FORK), *args], env=env, capture_output=True, text=True, check=False,
        )


@pytest.fixture
def runner(tmp_path: Path) -> ForkRunner:
    return ForkRunner(tmp_path)


# --- successful forks
@pytest.mark.parametrize(("placement", "create", "pane_id"), [
    ("right", "pane split --pane w1:p2 --direction right --cwd /work --focus", "w1:p9"),
    ("down", "pane split --pane w1:p2 --direction down --cwd /work --focus", "w1:p9"),
    ("tab", "tab create --workspace w1 --cwd /work --focus", "w1:p9"),
    ("workspace", "workspace create --cwd /work --focus", "w9:p1"),
], ids=["right", "down", "tab", "workspace"])
def test_fork(runner: ForkRunner, placement: str, create: str, pane_id: str):
    r = runner.fork("claude-pane", placement)
    assert r.returncode == 0, r.stderr
    calls = runner.calls()
    assert create in calls
    assert f"pane run {pane_id} claude --resume {SESSION_ID} --fork-session" in calls
    assert f"pane rename {pane_id} ⑂" in calls


# --- the new pane is named after the source pane
@pytest.mark.parametrize(("pane_fields", "title"), [
    pytest.param({"label": "api work"}, "⑂ api work", id="the marker and the pane name"),
    pytest.param({"label": None, "terminal_title_stripped": "fix-login"}, "⑂", id="an unnamed pane is the marker"),
    # By design: the markers show how many forks deep a pane is.
    pytest.param({"label": "⑂ api work"}, "⑂ ⑂ api work", id="forking a fork adds another marker"),
])
def test_title(runner: ForkRunner, pane_fields: dict[str, object], title: str):
    runner.fork_claude_pane_with("right", **pane_fields)
    assert [c for c in runner.calls() if c.startswith("pane rename")] == [f"pane rename w1:p9 {title}"]


def test_the_fork_starts_where_the_agent_runs(runner: ForkRunner):
    # The agent can run elsewhere than the shell, as in a git worktree.
    runner.fork_claude_pane_with("tab", foreground_cwd="/work/tree")
    assert "tab create --workspace w1 --cwd /work/tree --focus" in runner.calls()


def test_a_failure_is_written_to_stderr(runner: ForkRunner):
    runner.mode = "garbage"
    r = runner.fork("claude-pane", "right")
    assert "fork.py: Unexpected reply from herdr pane current: not JSON" in r.stderr


# --- refusals: notify, exit non-zero, create nothing
def assert_refused(runner: ForkRunner, r: subprocess.CompletedProcess[str]):
    calls = runner.calls()
    assert r.returncode != 0
    assert any(c.startswith("notification show Fork not started --body ") for c in calls), calls
    created = [c for c in calls if c.startswith(("pane split", "tab create", "workspace create", "pane run"))]
    assert created == []


def test_the_notification_gives_the_reason(runner: ForkRunner):
    runner.fork("shell-pane", "right")
    assert "notification show Fork not started --body This pane is not running an agent." in runner.calls()


def test_refuses_a_session_without_messages(runner: ForkRunner):
    runner.transcript.unlink()
    assert_refused(runner, runner.fork("claude-pane", "right"))
    assert any("no messages yet" in c for c in runner.calls())


@pytest.mark.parametrize("fixture", [
    pytest.param("shell-pane", id="unsupported pane"),
    pytest.param("bad-session", id="a session ID that a shell could run"),
    pytest.param("no-session", id="missing session ID"),
])
def test_refuses(runner: ForkRunner, fixture: str):
    assert_refused(runner, runner.fork(fixture, "right"))


@pytest.mark.parametrize("args", [["sideways"], []], ids=["unknown", "missing"])
def test_bad_target_is_a_usage_error(runner: ForkRunner, args: list[str]):
    assert runner.fork("claude-pane", *args).returncode == USAGE_ERROR
    assert runner.calls() == []


def test_unreadable_herdr_reply_is_reported(runner: ForkRunner):
    runner.mode = "garbage"
    assert_refused(runner, runner.fork("claude-pane", "right"))
