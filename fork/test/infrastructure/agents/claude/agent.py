"""Claude Code, as the tests run it."""
import json
from pathlib import Path

from infrastructure.agents.agent import Agent
from infrastructure.agents.claude.fake_anthropic import FakeAnthropic
from infrastructure.agents.claude.folder import ClaudeFolder

API_KEY = "sk-ant-not-a-real-key-for-the-fake-api"


class ClaudeAgent(Agent):
    """The real Claude Code, set up to talk to FakeAnthropic."""

    name = "claude"
    program = "claude"
    install_hint = "Install Claude Code from https://claude.com/claude-code"
    hidden_variables = ("CLAUDE", "ANTHROPIC")

    def __init__(self, config_dir: str | None = None):
        """Describe Claude Code.

        Args:
            config_dir: A folder in the home for Claude's settings and conversations, named by CLAUDE_CONFIG_DIR.
                Without it, Claude uses ~/.claude.
        """
        self.config_dir = config_dir

    def fake_model(self) -> FakeAnthropic:
        return FakeAnthropic()

    def set_up(self, home: Path, work: Path, model_url: str) -> dict[str, str]:
        trust = {"hasTrustDialogAccepted": True, "hasCompletedProjectOnboarding": True}
        folder = self.folder(home).path
        folder.mkdir(exist_ok=True)
        settings = folder if self.config_dir else home
        (settings / ".claude.json").write_text(json.dumps({
            "hasCompletedOnboarding": True,
            "theme": "dark",
            "customApiKeyResponses": {"approved": [API_KEY[-20:]], "rejected": []},
            "projects": {str(work): trust, work.as_posix(): trust},
        }), encoding="utf-8")
        environment = {
            "ANTHROPIC_BASE_URL": model_url,
            "ANTHROPIC_API_KEY": API_KEY,
            "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
            "DISABLE_AUTOUPDATER": "1",
        }
        if self.config_dir:
            environment["CLAUDE_CONFIG_DIR"] = str(folder)
        return environment

    def conversation(self, home: Path, session_id: str) -> str:
        return self.folder(home).conversation(session_id)

    def folder(self, home: Path) -> ClaudeFolder:
        """Return Claude's own folder in a home."""
        return ClaudeFolder(home / (self.config_dir or ".claude"))
