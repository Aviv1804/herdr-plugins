"""Fork: fork the focused pane's agent session into a new pane."""
import argparse
import sys
from pathlib import Path

from fork_commands import NotForkableError, get_fork_command
from fork_commands.exceptions import AgentFolderDeletedError, NoAgentError
from herdr_client import HerdrClient, HerdrClientError, Pane, Placement


def parse_placement(args: list[str]) -> Placement:
    """Read the placement from the command line.

    Args:
        args: The command line arguments.

    Returns:
        Where the fork should open.

    Raises:
        SystemExit: The arguments are invalid, or help was asked for.
    """
    parser = argparse.ArgumentParser(description="Fork the focused pane's agent session into a new pane.")
    parser.add_argument("placement", type=Placement, choices=list(Placement), help="where the fork opens")
    return parser.parse_args(args).placement


def fork(herdr_client: HerdrClient, source: Pane, placement: Placement):
    """Fork the agent session of a pane into a new pane.

    Args:
        herdr_client: The herdr client.
        source: The pane to fork.
        placement: Where the fork opens.

    Raises:
        NotForkableError: The pane cannot be forked; nothing was created.
        HerdrClientError: Herdr client failure.
    """
    if source.agent is None:
        raise NoAgentError
    fork_command = get_fork_command(source.agent)
    new_title = f"⑂ {source.label or ''}".strip()
    cwd = herdr_client.get_foreground_cwd(source)
    if not Path(cwd).is_dir():
        raise AgentFolderDeletedError
    herdr_client.create_pane(source, placement, cwd=cwd, new_title=new_title, launch_command=fork_command)


def main(args: list[str]) -> int:
    """Fork the focused pane, showing a notification if that fails.

    Args:
        args: The command line arguments.

    Returns:
        The exit status.
    """
    placement = parse_placement(args)
    herdr_client = HerdrClient()

    try:
        fork(herdr_client, herdr_client.get_current_pane(), placement)
    except (NotForkableError, HerdrClientError) as e:
        sys.stderr.write(f"fork.py: {e}\n")
        herdr_client.notify("Fork not started", str(e))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
