"""One page server's reads of the call log, timed: run by `test_uipage_timed.py` as a
process of its own, so each run starts with no digest, as a new page server does.

It serves the connector's page in process, through loopback's strict app as the runner
serves it, in the environment it was given (the test's fence). It reads the Door, today's
calls and today's refusals once, appends `--append` granted calls to today's file, reads
the three again, and prints one JSON line: `first_s` and `refresh_s`, the wall time of each
round of reads, the number of calls each saw, and `rss`, its resident memory as ui's own
list of page servers samples it.
"""

from __future__ import annotations

import argparse
import asyncio
import importlib
import json
import os
import time

import uipage_kit


async def _round(app) -> tuple[float, int]:
    start = time.perf_counter()
    seen = 0
    for path in ("/api/door", "/api/calls", "/api/refused"):
        status, body = await uipage_kit._get(app, path, b"")
        assert status == 200, (path, status, body[:200])
        got = json.loads(body)
        assert got["state"] == "up", (path, got.get("detail"))
        if path == "/api/calls":
            seen = len(got["calls"])
    return time.perf_counter() - start, seen


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--append", type=int, default=100)
    args = parser.parse_args()
    app = uipage_kit.served()
    first_s, first_calls = asyncio.run(_round(app))
    now = time.time()
    uipage_kit.log_rows(*(uipage_kit.call_row(now - 1 + i / 1000, f"new-{i}")
                          for i in range(args.append)))
    refresh_s, refresh_calls = asyncio.run(_round(app))
    sample = importlib.import_module("moxi_ui.starter").sample(os.getpid())
    print(json.dumps({"first_s": first_s, "refresh_s": refresh_s, "first_calls": first_calls,
                      "refresh_calls": refresh_calls,
                      "rss": sample["rss"] if sample else None}))


if __name__ == "__main__":
    main()
