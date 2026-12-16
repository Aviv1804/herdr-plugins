"""Claude Code's own folder, as far as the plugin looks into it."""
from pathlib import Path

import pytest


class ClaudeFolder:
    """Claude Code's settings and conversations folder, ~/.claude by default."""

    def __init__(self, path: Path):
        self.path = path
        self.projects = path / "projects"

    def save_conversation(self, session_id: str, project: str = "-work"):
        """Save a conversation where Claude does at its first message: projects/<project>/<session ID>.jsonl.

        The plugin only checks that the file exists, so its content does not matter.

        Args:
            session_id: The conversation's session ID.
            project: The folder Claude names after the directory it ran in, /work here.
        """
        folder = self.projects / project
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{session_id}.jsonl").write_text("{}\n", encoding="utf-8")

    def conversation(self, session_id: str) -> str:
        """Return what Claude has saved of a conversation, or nothing if it has not saved it yet."""
        return "".join(file.read_text(encoding="utf-8") for file in self.projects.glob(f"*/{session_id}.jsonl"))


@pytest.fixture
def claude_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ClaudeFolder:
    """Give the plugin an empty Claude folder in place of yours, through CLAUDE_CONFIG_DIR.

    Claude has not saved any conversation in it yet, so it has no projects folder.
    """
    folder = ClaudeFolder(tmp_path / "home" / ".claude")
    folder.path.mkdir(parents=True)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(folder.path))
    return folder
