"""A local stand-in for ssh used by remote's near-side tests.

It logs ssh's words, drops its options and host, then runs the fixed far command with the
same standard streams. No network is opened. Leading `--fake-*` words, before the log path,
change it: `--fake-collapse` returns 1 for any failing far command, as a Windows
PowerShell 5.1 login shell does, and `--fake-drop-call=N` ends the Nth session at once
with 255 and runs nothing.
"""

from __future__ import annotations

import json
import subprocess
import sys


def main(argv: list[str]) -> int:
    modes = []
    while argv and argv[0].startswith("--fake-"):
        modes.append(argv.pop(0))
    log, words = argv[0], list(argv[1:])
    with open(log, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(words) + "\n")
    with open(log, encoding="utf-8") as fh:
        calls = len(fh.read().splitlines())
    if f"--fake-drop-call={calls}" in modes:
        return 255
    rest = list(words)
    while rest and rest[0].startswith("-"):
        option = rest.pop(0)
        if option == "-o":
            rest.pop(0)
    if len(rest) != 2:
        return 255
    _, command = rest
    child = subprocess.Popen(command, shell=True)
    code = child.wait()
    if "--fake-collapse" in modes and code:
        return 1
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
