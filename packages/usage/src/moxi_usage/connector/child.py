"""The child process `refresh_usage` runs usage's index pass in, so nothing of a pass's
working set stays in the connector's process:

    python -I -m moxi_usage.connector.child <seconds left>

It runs `index.pass_` with the environment it was started with, `wait=0` (another
process holding the index's lock is not waited for) and `workers=1` (no pool of worker
processes), and with a `cancel` that turns true `<seconds left>` seconds after it starts,
at once for 0 or less. It prints one line on standard output, its outcome: `ran` when the
pass finished, `cut` when its `cancel` stopped it, `busy` when another process holds the
index's lock, and `failed` when the pass raised anything else, after writing the traceback
to standard error. As it reaches each step it writes a short line to standard error
(started, imports done, the pass begun, the pass ended), each flushed, each with its
seconds since `main` started and its wall-clock time in seconds from the epoch; the
package imports that `python -m` runs before `main` are at that same first moment, so
a child that wrote no step line never reached `main`.
A first argument that is not a number ends it with status 2 and no outcome line.
`answer.run_pass` starts it and judges it by its outcome line.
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
    began = time.monotonic()

    def step(name: str) -> None:
        print(f"index pass child: {name} at {time.monotonic() - began:.3f} s "
              f"wall {time.time():.3f}", file=sys.stderr, flush=True)

    step("started")
    step("imports done")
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

    step("pass begun")
    try:
        found = index.pass_(env=dict(os.environ), wait=0, workers=1, cancel=cancel)
    except LockTimeout:
        step("pass ended")
        print(PASS_BUSY, flush=True)
        return 0
    except Exception:  # noqa: BLE001 - the traceback goes to standard error, the line says failed
        step("pass ended")
        traceback.print_exc()
        print(PASS_FAILED, flush=True)
        return 1
    step("pass ended")
    print(PASS_CUT if found.cancelled else PASS_RAN, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
