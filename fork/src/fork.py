#!/usr/bin/env python3
"""hazan.fork: fork the focused pane's agent session into a new pane."""
import argparse
import sys

from fork_commands import ForkError, fork_command
from herdr_client import Herdr, HerdrError, Pane, Placement


def parse_placement(args: list[str]) -> Placement:
    """Read the placement from the command line.

    Args:
        args: The arguments after the script name.

    Returns:
        Where the fork should open.

    Raises:
        SystemExit: The arguments are invalid, or help was asked for.
    """
    parser = argparse.ArgumentParser(prog="fork.py", description="Fork the focused pane's agent session into a new pane.")
    parser.add_argument("placement", choices=[p.value for p in Placement], help="where the fork opens")
    return Placement(parser.parse_args(args).placement)


def fork(herdr: Herdr, source: Pane, placement: Placement) -> None:
    """Fork the agent session of a pane into a new pane.

    Args:
        herdr: The herdr client.
        source: The pane to fork.
        placement: Where the fork opens.

    Raises:
        ForkError: The pane cannot be forked; nothing was created.
        HerdrError: A herdr call failed.
    """
    command = fork_command(source)  # every check passes before anything is created
    name = source.label or source.terminal_title_stripped or herdr.tab_label(source.tab_id)
    title = f"⑂ {name.removeprefix('⑂ ')}"  # a fork of a fork keeps one marker
    herdr.create_pane(source, placement, new_title=title, launch_command=command)


def main(argv: list[str]) -> int:
    """Fork the focused pane, showing a notification if that fails.

    Args:
        argv: The command line, including the script name.

    Returns:
        The exit status.

    Raises:
        SystemExit: The arguments are invalid, or help was asked for.
    """
    placement = parse_placement(argv[1:])
    herdr = Herdr()
    try:
        fork(herdr, herdr.current_pane(), placement)
    except (ForkError, HerdrError) as e:
        print(f"fork.py: {e}", file=sys.stderr)
        herdr.notify("Fork not started", str(e))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
