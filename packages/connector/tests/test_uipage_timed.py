"""The page's reads of the call log against their limits, each from a new page server.

- the first read of 30 days at 2,000 rows a day, and of one 64 MiB day, each within 5 s;
- a refresh after 100 new rows within 0.2 s;
- the page server's resident memory after that, as ui's list of page servers samples it,
  within ui's page-server budget, 120 MiB.

A read is the page's round of reads: the Door, today's calls and today's refusals. Each
test runs `RUNS` page servers one after another, each a process of its own
(`uipage_timed_child.py`) that starts with no digest, and the slowest counts. Each time
limit is held times the run's `timed_slack()`. The test prints every figure it measures.
Run it alone with `pytest packages/connector/tests/test_uipage_timed.py -m "slow"`.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
from moxi_dev.testing import timed_slack
from uipage_kit import call_row, seed_grants

from moxi_connector import calllog

pytestmark = [
    pytest.mark.slow,
    pytest.mark.timed,
]

RUNS = 5
DAYS = calllog.RETAIN_DAYS
PER_DAY = 2000
BIG_DAY_BYTES = 64 * 1024 * 1024
FIRST_S = 5.0
REFRESH_S = 0.2
APPENDED = 100
RSS_BUDGET = 120 * 1024 * 1024
CHILD = Path(__file__).with_name("uipage_timed_child.py")
#: How long one child may take before the test gives up on it.
CHILD_WAIT_S = 120


def _stranger(t: float, n: int) -> dict:
    route, status, why = (("mcp", 401, None), ("mcp", 401, "expired"), ("token", 400, None),
                          ("register", 400, None), ("prm", 200, None))[n % 5]
    row = {"at": t, "kind": "request", "request": f"s{n}", "method": "POST", "route": route,
           "rpc": None, "tool": None, "provider": None, "status": status, "ms": 0.4,
           "grant": None, "client": None, "user_agent": "Mozilla/5.0 (a scanner of the open "
           "internet, its name cut to sixty-four)"}
    if why:
        row["refused_why"] = why
    return row


def _rows_of(day: dt.date, count: int, now: float) -> list[dict]:
    start = dt.datetime(day.year, day.month, day.day, tzinfo=dt.UTC).timestamp()
    span = min(86_400.0, max(now - 60 - start, 60.0))
    rows = []
    for n in range(count):
        t = start + span * n / count
        if n % 4 == 3:
            rows.append(_stranger(t, n))
        elif n % 50 == 1:
            rows.append({"at": t, "kind": "tool-error", "request": f"c{n - 1}",
                         "tool": "check_messages", "provider": "comms", "error": "Boom",
                         "grant": "0a0b0c0d"})
        else:
            rows.append(call_row(t, f"c{n}"))
    return rows


def _write(rows: list[dict]) -> int:
    """Write `rows` to the call log, each in its day file; the bytes written."""
    log_dir = calllog.calls_dir()
    log_dir.mkdir(parents=True, exist_ok=True)
    by: dict[str, list[bytes]] = {}
    for row in rows:
        by.setdefault(calllog.day(row["at"]), []).append(
            (json.dumps({**row, "at": calllog.stamp(row["at"])}) + "\n").encode())
    total = 0
    for name, lines in by.items():
        with (log_dir / f"{name}.jsonl").open("ab") as fh:
            data = b"".join(lines)
            fh.write(data)
            total += len(data)
    return total


def _seed_thirty_days(now: float) -> None:
    today = dt.date.fromisoformat(calllog.day(now))
    rows: list[dict] = []
    for back in range(DAYS):
        rows += _rows_of(today - dt.timedelta(days=back), PER_DAY, now)
    _write(rows)


def _seed_a_big_day(now: float) -> int:
    today = dt.date.fromisoformat(calllog.day(now))
    sample = json.dumps({**_stranger(now, 0), "at": calllog.stamp(now)}).encode()
    count = BIG_DAY_BYTES // (len(sample) + 1) + 1
    total = _write(_rows_of(today, PER_DAY, now))
    start = dt.datetime(today.year, today.month, today.day, tzinfo=dt.UTC).timestamp()
    span = max(now - 60 - start, 60.0)
    batch: list[dict] = []
    for n in range(count):
        batch.append(_stranger(start + span * n / count, n))
        if len(batch) == 20_000:
            total += _write(batch)
            batch = []
    total += _write(batch)
    return total


def _runs() -> list[dict]:
    out = []
    for _ in range(RUNS):
        done = subprocess.run([sys.executable, str(CHILD), "--append", str(APPENDED)],
                              capture_output=True, text=True, timeout=CHILD_WAIT_S,
                              env=dict(os.environ), check=False)
        assert done.returncode == 0, done.stderr[-2000:]
        out.append(json.loads(done.stdout.strip().splitlines()[-1]))
    print("runs:", json.dumps(out))
    return out


@pytest.fixture
def thirty_days(config_file):
    config_file('public_url = "https://door.example.com"\n')
    seed_grants()
    _seed_thirty_days(time.time())


def test_the_first_read_of_thirty_days_is_in_time(thirty_days, timed_reading):
    runs = _runs()
    slowest = max(r["first_s"] for r in runs)
    timed_reading(slowest, FIRST_S, "s")
    assert all(r["first_calls"] > 0 for r in runs)
    assert slowest < FIRST_S * timed_slack(), runs


def test_a_refresh_after_a_hundred_rows_is_in_time_and_within_the_memory_budget(
        thirty_days, timed_reading):
    runs = _runs()
    slowest = max(r["refresh_s"] for r in runs)
    timed_reading(slowest, REFRESH_S, "s")
    assert all(r["refresh_calls"] == r["first_calls"] + APPENDED for r in runs), runs
    assert all(r["rss"] is not None and r["rss"] < RSS_BUDGET for r in runs), runs
    assert slowest < REFRESH_S * timed_slack(), runs


def test_the_first_read_of_a_64_mib_day_is_in_time(config_file, timed_reading):
    config_file('public_url = "https://door.example.com"\n')
    seed_grants()
    written = _seed_a_big_day(time.time())
    assert written >= BIG_DAY_BYTES
    runs = _runs()
    slowest = max(r["first_s"] for r in runs)
    timed_reading(slowest, FIRST_S, "s")
    print("rss after a 64 MiB day:", max(r["rss"] or 0 for r in runs))
    assert slowest < FIRST_S * timed_slack(), runs
