"""A local stand-in for ssh used by remote's near-side tests.

It logs ssh's words, drops its options and host, then runs the fixed far command with the
same standard streams. No network is opened.
"""

from __future__ import annotations

import json
import subprocess
import sys


def main(argv: list[str]) -> int:
    log, words = argv[0], list(argv[1:])
    with open(log, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(words) + "\n")
    rest = list(words)
    while rest and rest[0].startswith("-"):
        option = rest.pop(0)
        if option == "-o":
            rest.pop(0)
    if len(rest) != 2:
        return 255
    _, command = rest
    child = subprocess.Popen(command, shell=True)
    return child.wait()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
