#!/usr/bin/env python3
"""Stub herdr: records argv (one call per line) to $STUB_LOG, returns canned JSON."""
import os
import sys

args = sys.argv[1:]
with open(os.environ["STUB_LOG"], "a", encoding="utf-8") as log:
    log.write(" ".join(args) + "\n")

if os.environ.get("STUB_MODE") == "fail":
    sys.exit(1)
if os.environ.get("STUB_MODE") == "empty":
    print('{"result":{}}')
    sys.exit(0)
if os.environ.get("STUB_MODE") == "garbage":
    print("not json")
    sys.exit(0)

key = " ".join(args[:2])
if key in os.environ.get("STUB_FAIL", "").split(","):
    sys.stderr.write(os.environ.get("STUB_STDERR", ""))
    sys.exit(1)
if key == "pane current":
    sys.stdout.write(open(os.environ["STUB_CURRENT"], encoding="utf-8").read())
elif key == "pane split":
    print('{"result":{"pane":{"pane_id":"w1:p9"},"type":"pane_split"}}')
elif key == "tab create":
    print('{"result":{"tab":{"tab_id":"w1:t9"},"root_pane":{"pane_id":"w1:p9"}}}')
elif key == "workspace create":
    print('{"result":{"workspace":{"workspace_id":"w9"},"root_pane":{"pane_id":"w9:p1"}}}')
