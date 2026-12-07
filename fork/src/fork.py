#!/usr/bin/env python3
"""hazan.fork: fork the focused pane's agent session into a new pane."""
import argparse
import sys

from fork_commands import ForkError, get_fork_command
from herdr_client import HerdrClient, HerdrClientError, Pane, Placement


def parse_placement(args: list[str]) -> Placement:
    """Read the placement from the command line.

    Args:
        args: The command line arguments, without the script name.

    Returns:
        Where the fork should open.

    Raises:
        SystemExit: The arguments are invalid, or help was asked for.
    """
    parser = argparse.ArgumentParser(description="Fork the focused pane's agent session into a new pane.")
    parser.add_argument("placement", type=Placement, choices=list(Placement), help="where the fork opens")
    return parser.parse_args(args).placement


def fork(herdr_client: HerdrClient, source: Pane, placement: Placement) -> None:
    """Fork the agent session of a pane into a new pane.

    Args:
        herdr_client: The herdr client.
        source: The pane to fork.
        placement: Where the fork opens.

    Raises:
        ForkError: The pane cannot be forked; nothing was created.
        HerdrClientError: A herdr call failed.
    """
    command = get_fork_command(source)  # every check passes before anything is created
    title = f"⑂ {source.label or ''}".strip()
    herdr_client.create_pane(source, placement, new_title=title, launch_command=command)


def main(args: list[str]) -> int:
    """Fork the focused pane, showing a notification if that fails.

    Args:
        args: The command line arguments, without the script name.

    Returns:
        The exit status.

    Raises:
        SystemExit: The arguments are invalid, or help was asked for.
    """
    placement = parse_placement(args)
    herdr_client = HerdrClient()
    try:
        fork(herdr_client, herdr_client.current_pane(), placement)
    except (ForkError, HerdrClientError) as e:
        print(f"fork.py: {e}", file=sys.stderr)
        herdr_client.notify("Fork not started", str(e))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
