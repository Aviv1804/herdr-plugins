"""Why an agent's fork command cannot be built."""


class NotForkableError(Exception):
    """The pane's agent cannot be forked now; the message says why and is shown to the user."""
