"""What the tests need to know about an agent the plugin can fork."""
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Protocol


class FakeModel(Protocol):
    """A fake of an agent's model API that always answers the same."""

    url: str
    answer: str

    def conversation_with(self, text: str) -> str | None:
        """Return the messages of the first request that contains a text."""

    def stop(self): ...


class Agent(ABC):
    """Everything the tests need to know about one real agent."""

    name: str
    program: str
    install_hint: str
    hidden_variables: tuple[str, ...] = ()

    @abstractmethod
    def fake_model(self) -> FakeModel:
        """Start a fake of the model API that the agent talks to."""

    @abstractmethod
    def set_up(self, home: Path, work: Path, model_url: str) -> dict[str, str]:
        """Prepare a new home so that the agent starts there without asking anything.

        Args:
            home: The home folder the agent will run with.
            work: The folder it will be started in.
            model_url: The fake model to talk to.

        Returns:
            The environment variables the agent needs.
        """

    @abstractmethod
    def conversation(self, home: Path, session_id: str) -> str:
        """Return what the agent saved of a session, or nothing if it has not saved it yet."""
