"""The child process `refresh_usage` runs usage's index pass in, so nothing of a pass's
working set stays in the connector's process:

    python -I -m moxi_usage.connector.child <seconds left>

It runs `index.pass_` with the environment it was started with, `wait=0` (another
process holding the index's lock is not waited for) and `workers=1` (no pool of worker
processes), and with a `cancel` that turns true `<seconds left>` seconds after it starts,
at once for 0 or less. It prints one line, its outcome: `ran` when the pass finished, `cut`
when its `cancel` stopped it, `busy` when another process holds the index's lock, and
`failed` when the pass raised anything else, after writing the traceback to standard
error. A first argument that is not a number ends it with status 2 and no line.
`answer.run_pass` starts it and judges it by that line.
"""

from __future__ import annotations

import math
import os
import sys
import time
import traceback

from moxi.files import LockTimeout

from .. import index
from .answer import PASS_BUSY, PASS_CUT, PASS_FAILED, PASS_RAN


def main(argv: list[str] | None = None) -> int:
    """Run the pass and print its outcome; the exit status is 0, 1 for `failed`, or 2
    for an argument that is not a number of seconds."""
    args = sys.argv[1:] if argv is None else argv
    try:
        left_s = float(args[0])
    except (IndexError, ValueError):
        print("usage: python -m moxi_usage.connector.child <seconds left>", file=sys.stderr)
        return 2
    if math.isnan(left_s):
        print("the seconds left are not a number", file=sys.stderr)
        return 2
    deadline = time.monotonic() + max(left_s, 0.0)

    def cancel() -> bool:
        return time.monotonic() >= deadline

    try:
        found = index.pass_(env=dict(os.environ), wait=0, workers=1, cancel=cancel)
    except LockTimeout:
        print(PASS_BUSY, flush=True)
        return 0
    except Exception:  # noqa: BLE001 - the traceback goes to standard error, the line says failed
        traceback.print_exc()
        print(PASS_FAILED, flush=True)
        return 1
    print(PASS_CUT if found.cancelled else PASS_RAN, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
