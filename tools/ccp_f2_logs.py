"""Print every log and event record the probe's test runs left under pytest's temp root."""

import glob
import os
import tempfile

root = tempfile.gettempdir()
for path in sorted(glob.glob(os.path.join(root, "pytest-of-*", "**", "*"), recursive=True)):
    if os.path.isfile(path) and path.endswith((".log", "events.jsonl", ".out", ".txt")):
        print(f"==== {path} ({os.path.getsize(path)} bytes)")
        with open(path, errors="replace") as fh:
            print("".join(fh.readlines()[-60:]))
