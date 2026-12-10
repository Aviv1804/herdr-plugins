#!/usr/bin/env python3
"""Stub herdr: records argv (one call per line) to $STUB_LOG, returns canned JSON."""
import os
import sys
import time
from pathlib import Path

args = sys.argv[1:]
with Path(os.environ["STUB_LOG"]).open("a", encoding="utf-8") as log:
    log.write(" ".join(args) + "\n")

if os.environ.get("STUB_MODE") == "fail":
    sys.exit(1)
if os.environ.get("STUB_MODE") == "error":
    # As herdr reports an error: JSON on stderr, exit status 1.
    sys.stderr.write('{"error":{"code":"pane_not_found","message":"pane w1:p2 not found"},"id":"cli:pane"}')
    sys.exit(1)
if os.environ.get("STUB_MODE") == "usage":
    # As herdr reports a usage mistake: plain text on stderr, exit status 2.
    sys.stderr.write("herdr pane commands:\n  herdr pane list\n")
    sys.exit(2)
if os.environ.get("STUB_MODE") == "slow":
    time.sleep(3)
if os.environ.get("STUB_MODE") == "empty":
    sys.stdout.write('{"result":{}}\n')
    sys.exit(0)
if os.environ.get("STUB_MODE") == "garbage":
    sys.stdout.write("not json\n")
    sys.exit(0)

key = " ".join(args[:2])
if key in os.environ.get("STUB_FAIL", "").split(","):
    sys.exit(1)
if key == "pane current":
    sys.stdout.write(Path(os.environ["STUB_CURRENT"]).read_text(encoding="utf-8"))
elif key == "pane process-info":
    # By default only the shell is in the foreground.
    default = '{"result":{"process_info":{"shell_pid":1,"foreground_processes":[{"pid":1,"cwd":"/shell"}]}}}'
    sys.stdout.write((os.environ.get("STUB_PROCESS_INFO") or default) + "\n")
elif key == "pane split":
    sys.stdout.write('{"result":{"pane":{"pane_id":"w1:p9"},"type":"pane_split"}}\n')
elif key == "tab create":
    sys.stdout.write('{"result":{"tab":{"tab_id":"w1:t9"},"root_pane":{"pane_id":"w1:p9"}}}\n')
elif key == "workspace create":
    sys.stdout.write('{"result":{"workspace":{"workspace_id":"w9"},"root_pane":{"pane_id":"w9:p1"}}}\n')
