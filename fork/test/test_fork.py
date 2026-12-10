"""Tests of the whole plugin, in a real Herdr with a fake claude."""
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from conftest import HerdrProxy, Reply
from sandbox import FORK, SESSION_ID, Sandbox, wait_for

USAGE_ERROR = 2
FORK_ARGS = ["--resume", SESSION_ID, "--fork-session"]


def run_fork(sandbox: Sandbox, proxy: HerdrProxy, pane: str, *args: str) -> subprocess.CompletedProcess[str]:
    """Run fork.py on a pane directly, recording the herdr commands it runs."""
    env = sandbox.env | {"HERDR_BIN_PATH": str(proxy.program), "HERDR_PANE_ID": pane}
    return subprocess.run([sys.executable, str(FORK), *args], env=env, capture_output=True, text=True,  # noqa: S603
                          check=False)


def new_pane(sandbox: Sandbox, before: dict[str, Any]) -> dict[str, Any]:
    """Return the only pane that was not there before."""
    [pane] = [pane for pane_id, pane in sandbox.panes().items() if pane_id not in before]
    return pane


# --- forking with each action
@pytest.mark.parametrize("placement", ["right", "down", "tab", "workspace"])
def test_an_action_forks_the_focused_claude(sandbox: Sandbox, placement: str):
    # The agent can run elsewhere than its shell, as in a git worktree. The fork starts where the agent runs.
    source_id = sandbox.open_claude_pane(agent_folder="tree")
    sandbox.save_transcript()
    sandbox.herdr("pane", "rename", source_id, "api work")
    before = sandbox.panes()

    sandbox.run_action(f"fork-{placement}")

    wait_for("the fork to start", lambda: len(sandbox.launches()) > 1)
    [_, fork] = sandbox.launches()
    assert fork.args == FORK_ARGS
    assert Path(fork.cwd).samefile(sandbox.work / "tree")

    source, pane = before[source_id], new_pane(sandbox, before)
    assert pane["label"] == "⑂ api work"
    assert pane["focused"]
    assert (pane["workspace_id"] == source["workspace_id"]) == (placement != "workspace")
    assert (pane["tab_id"] == source["tab_id"]) == (placement in {"right", "down"})
    if placement in {"right", "down"}:
        panes = sandbox.herdr("pane", "layout", "--pane", source_id)["layout"]["panes"]
        rects = {p["pane_id"]: p["rect"] for p in panes}
        moved = {axis for axis in ("x", "y") if rects[pane["pane_id"]][axis] > rects[source_id][axis]}
        assert moved == ({"x"} if placement == "right" else {"y"})


# --- the new pane is named after the source pane
@pytest.mark.parametrize(("label", "title"), [
    pytest.param(None, "⑂", id="an unnamed pane is the marker"),
    # By design: the markers show how many forks deep a pane is.
    pytest.param("⑂ api work", "⑂ ⑂ api work", id="forking a fork adds another marker"),
])
def test_title(sandbox: Sandbox, proxy: HerdrProxy, label: str | None, title: str):
    source_id = sandbox.open_claude_pane()
    sandbox.save_transcript()
    if label:
        sandbox.herdr("pane", "rename", source_id, label)
    before = sandbox.panes()
    done = run_fork(sandbox, proxy, source_id, "right")
    assert done.returncode == 0, done.stderr
    assert new_pane(sandbox, before)["label"] == title


# --- refusals: notify, exit non-zero, create nothing
def assert_refused(sandbox: Sandbox, proxy: HerdrProxy, pane: str, reason: str):
    before, launches = sandbox.panes(), sandbox.launches()
    done = run_fork(sandbox, proxy, pane, "right")
    assert done.returncode == 1
    assert done.stderr == f"fork.py: {reason}\n"
    last = proxy.calls()[-1]
    assert last.args == ["notification", "show", "Fork not started", "--body", reason]
    assert last.status == 0, "Herdr did not accept the notification"
    assert sandbox.panes().keys() == before.keys()
    assert sandbox.launches() == launches


def test_refuses_a_shell(sandbox: Sandbox, proxy: HerdrProxy):
    assert_refused(sandbox, proxy, sandbox.open_shell_pane(), "This pane is not running an agent.")


def test_refuses_a_claude_without_a_session_id(sandbox: Sandbox, proxy: HerdrProxy):
    assert_refused(sandbox, proxy, sandbox.open_claude_pane(session_id=None),
                   "No Claude session ID for this pane. Is its herdr integration installed?")


def test_refuses_a_session_id_that_a_shell_could_run(sandbox: Sandbox, proxy: HerdrProxy):
    assert_refused(sandbox, proxy, sandbox.open_claude_pane(session_id="x; echo unsafe"),
                   "This pane's Claude session ID is not a UUID.")


def test_refuses_a_session_without_messages(sandbox: Sandbox, proxy: HerdrProxy):
    pane = sandbox.open_claude_pane()
    (sandbox.root / "home" / ".claude" / "projects").mkdir(parents=True)
    assert_refused(sandbox, proxy, pane, "This Claude session has no messages yet. Send one, then fork.")


def test_an_unreadable_herdr_reply_is_reported(sandbox: Sandbox, proxy: HerdrProxy):
    pane = sandbox.open_shell_pane()
    proxy.replace("pane current", Reply(stdout="not json\n"))
    assert_refused(sandbox, proxy, pane, "Unexpected reply from herdr pane current: not JSON")


@pytest.mark.parametrize("args", [["sideways"], []], ids=["unknown", "missing"])
def test_bad_target_is_a_usage_error(proxy: HerdrProxy, monkeypatch: pytest.MonkeyPatch, args: list[str]):
    monkeypatch.setenv("HERDR_BIN_PATH", str(proxy.program))
    done = subprocess.run([sys.executable, str(FORK), *args], capture_output=True, check=False)  # noqa: S603
    assert done.returncode == USAGE_ERROR
    assert proxy.calls() == []
