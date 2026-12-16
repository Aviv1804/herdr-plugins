"""Where pytest looks for shared fixtures. Each one is written in infrastructure/, next to what it provides."""
import sys
from pathlib import Path

# The plugin's code is not a package, so the tests import it from its folder. The fixtures below use it too.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from infrastructure.agents.claude.folder import claude_folder
from infrastructure.agents.supported import agent
from infrastructure.fork_action import forkable_pane
from infrastructure.herdr_harness import herdr_harness, herdr_harness_without_agents_integrations

__all__ = [
    "agent", "claude_folder", "forkable_pane", "herdr_harness", "herdr_harness_without_agents_integrations",
]
