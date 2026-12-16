"""End-to-end tests: Herdr runs the plugin as a key press does, with the real agent, talking to a fake model."""
import shutil
from pathlib import Path

import pytest
from herdr_client import Placement
from infrastructure.fork_action import QUESTION, detect_fork_placement, press_fork
from infrastructure.herdr_harness import HerdrHarness
from infrastructure.herdr_pane import AgentPane
from infrastructure.herdr_server import WINDOWS


class TestForkAction:
    """Pressing a fork key forks the focused agent or says why not."""

    @pytest.mark.parametrize("placement", list(Placement))
    def test_fork_sanity(
        self, herdr_harness: HerdrHarness, forkable_pane: AgentPane, placement: Placement,
    ):
        fork = press_fork(herdr_harness, placement)

        assert fork.pane_id != forkable_pane.pane_id
        assert fork.session_id != forkable_pane.session_id
        assert Path(fork.agent_folder).samefile(forkable_pane.agent_folder)

        assert herdr_harness.run_herdr_command("pane", "get", fork.pane_id)["pane"]["focused"]
        assert detect_fork_placement(herdr_harness, source=forkable_pane, fork=fork) is placement

    def test_the_fork_continues_the_conversation_without_changing_the_source(
        self, herdr_harness: HerdrHarness, forkable_pane: AgentPane,
    ):
        fork_question = "Hello from the fork."
        agent, home = herdr_harness.agent, herdr_harness.home
        fork = press_fork(herdr_harness, Placement.RIGHT)

        sent = herdr_harness.send_message(fork, fork_question)
        assert QUESTION in sent
        assert herdr_harness.model.answer in sent

        assert QUESTION in agent.conversation(home, fork.session_id)
        assert herdr_harness.pane(forkable_pane.pane_id).session_id == forkable_pane.session_id
        assert fork_question not in agent.conversation(home, forkable_pane.session_id)

    @pytest.mark.parametrize(("source_name", "expected_fork_name"), [
        pytest.param(None, "⑂", id="an unnamed pane is the marker"),
        pytest.param("⑂ api work", "⑂ ⑂ api work", id="forking a fork adds another marker"),
    ])
    def test_the_fork_is_named_after_the_source_pane(
        self, herdr_harness: HerdrHarness, forkable_pane: AgentPane,
        source_name: str | None, expected_fork_name: str,
    ):
        if source_name:
            herdr_harness.run_herdr_command("pane", "rename", forkable_pane.pane_id, source_name)

        fork = press_fork(herdr_harness, Placement.RIGHT)
        fork_info = herdr_harness.run_herdr_command("pane", "get", fork.pane_id)["pane"]
        assert fork_info["label"] == expected_fork_name

    def test_a_shell_is_not_forked(self, herdr_harness: HerdrHarness):
        pane = herdr_harness.open_shell_pane()

        log, opened = herdr_harness.run_plugin_action(f"fork-{Placement.RIGHT}")

        assert log["exit_code"] == 1
        assert log["stderr"].rstrip() == "fork.py: This pane is not running an agent."
        herdr_harness.wait_for_notification()
        assert opened == []
        assert herdr_harness.pane_ids() == {pane.pane_id}

    @pytest.mark.skipif(WINDOWS, reason="Windows does not delete a folder that a program runs in")
    def test_an_agent_whose_folder_was_deleted_is_not_forked(
        self, herdr_harness: HerdrHarness, forkable_pane: AgentPane,
    ):
        panes_before = herdr_harness.pane_ids()
        shutil.rmtree(forkable_pane.agent_folder)

        log, opened = herdr_harness.run_plugin_action(f"fork-{Placement.RIGHT}")

        assert log["exit_code"] == 1
        assert log["stderr"].rstrip() == "fork.py: This agent's folder no longer exists."
        herdr_harness.wait_for_notification()
        assert opened == []
        assert herdr_harness.pane_ids() == panes_before
