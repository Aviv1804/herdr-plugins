"""Test that a fork continues the conversation, with the real Claude Code in a real Herdr. Only the model is fake."""
from typing import Any

from fake_anthropic import ANSWER, FakeAnthropic
from sandbox import Sandbox, wait_for

QUESTION = "The secret word is BANANA42."
FORK_QUESTION = "Hello from the fork."


def wait_until_ready(sandbox: Sandbox, pane_id: str) -> str:
    """Wait until claude accepts a message, and return the session ID that Herdr's own integration reported."""
    def ready() -> dict[str, Any] | None:
        pane = sandbox.pane(pane_id)
        return pane if pane.get("agent_session") and pane["agent_status"] == "idle" else None
    try:
        return wait_for("claude to be ready", ready)["agent_session"]["value"]
    except AssertionError as e:
        e.add_note(f"The pane shows:\n{sandbox.screen(pane_id)}")
        raise


def test_the_fork_continues_the_conversation(real_claude_sandbox: Sandbox, anthropic: FakeAnthropic):
    sandbox = real_claude_sandbox
    source_id = sandbox.open_shell_pane()
    sandbox.herdr("pane", "run", source_id, "claude")
    source_session = wait_until_ready(sandbox, source_id)

    sandbox.herdr("agent", "prompt", source_id, QUESTION)
    wait_for("claude to save the answer", lambda: ANSWER in sandbox.transcript(source_session))
    before = sandbox.panes()

    sandbox.run_action("fork-right")

    [fork_id] = sandbox.panes().keys() - before.keys()
    fork_session = wait_until_ready(sandbox, fork_id)
    assert fork_session != source_session

    sandbox.herdr("agent", "prompt", fork_id, FORK_QUESTION)
    conversation = wait_for("the fork to send its message", lambda: anthropic.conversation_with(FORK_QUESTION))
    assert QUESTION in conversation
    assert ANSWER in conversation

    # The fork goes its own way: the source conversation does not change.
    wait_for("claude to save the fork", lambda: FORK_QUESTION in sandbox.transcript(fork_session))
    assert FORK_QUESTION not in sandbox.transcript(source_session)
    assert sandbox.pane(source_id)["agent_session"]["value"] == source_session
