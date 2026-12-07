#!/usr/bin/env python3
"""hazan.fork: fork the focused pane's agent session into a new pane."""
import argparse
import sys

from herdr_client.agents import NotForkable
from herdr_client.client import Herdr, HerdrError, Pane, Target


def parse_target(args: list[str]) -> Target:
    parser = argparse.ArgumentParser(prog="fork.py", description="Fork the focused pane's agent session into a new pane.")
    parser.add_argument("target", choices=[t.value for t in Target], help="where the fork opens")
    return Target(parser.parse_args(args).target)


def open_fork(herdr: Herdr, source: Pane, target: Target) -> None:
    """Fork the source pane's agent into a new pane, or raise before creating anything."""
    if source.forkable is None:
        raise NotForkable("This pane is not running a forkable agent.")
    command = source.forkable.fork()
    new = herdr.open_pane(target, source)
    title = herdr.tab_label(source.tab_id)
    herdr.run(new, command)
    herdr.rename_pane(new, f"⑂ {title}")


def main(argv: list[str]) -> int:
    target = parse_target(argv[1:])
    herdr = Herdr()
    try:
        open_fork(herdr, herdr.current_pane(), target)
    except (NotForkable, HerdrError) as e:
        print(f"fork.py: {e}", file=sys.stderr)
        herdr.notify("Fork not started", str(e))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
