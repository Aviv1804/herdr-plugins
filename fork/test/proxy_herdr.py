"""Stands between the plugin and the real herdr: records each call, then passes it on.

A test can make a command fail or reply oddly instead, for what a real herdr does not do on demand.
Run as: proxy_herdr.py <folder> <herdr arguments>. The HerdrProxy class in conftest.py writes the folder.
"""
import json
import subprocess
import sys
import time
from pathlib import Path

folder, args = Path(sys.argv[1]), sys.argv[2:]
setup = json.loads((folder / "setup.json").read_text(encoding="utf-8"))
reply = setup["replies"].get(" ".join(args[:2]))

if reply is None:
    status = subprocess.run([setup["herdr"], *args], check=False).returncode  # noqa: S603
else:
    time.sleep(reply["delay"])
    sys.stdout.buffer.write(reply["stdout"].encode())
    sys.stderr.buffer.write(reply["stderr"].encode())
    status = reply["status"]

with (folder / "calls.jsonl").open("a", encoding="utf-8") as calls:
    calls.write(json.dumps({"args": args, "status": status}) + "\n")
sys.exit(status)
