"""Why an agent cannot be forked. Each message is shown to the user."""


class NotForkableError(Exception):
    """The pane's agent cannot be forked now. Each subclass says why."""


class NoAgentError(NotForkableError):
    """The pane runs no agent."""

    def __init__(self):
        super().__init__("This pane is not running an agent.")


class AgentFolderDeletedError(NotForkableError):
    """The folder the agent runs in no longer exists, so the fork cannot start there."""

    def __init__(self):
        super().__init__("This agent's folder no longer exists.")


class UnsupportedAgentError(NotForkableError):
    """The agent has no fork command."""

    def __init__(self, agent: str):
        self.agent = agent
        super().__init__(f"Forking {agent} is not supported.")


class NoSessionError(NotForkableError):
    """herdr reports no usable session for the agent."""

    def __init__(self, agent: str):
        self.agent = agent
        super().__init__(f"No {agent} session ID for this pane. Is its herdr integration installed?")


class InvalidSessionIdError(NotForkableError):
    """The session ID does not have the form the agent uses."""

    def __init__(self, agent: str, session_id: str, expected: str):
        self.agent = agent
        self.session_id = session_id
        super().__init__(f"This pane's {agent} session ID is not {expected}.")


class EmptySessionError(NotForkableError):
    """The session has no messages yet, so there is nothing to fork."""

    def __init__(self, agent: str, session_id: str):
        self.agent = agent
        self.session_id = session_id
        super().__init__(f"This {agent} session has no messages yet. Send one, then fork.")
