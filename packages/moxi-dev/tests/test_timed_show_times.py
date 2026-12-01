"""`moxi-dev timed show`'s two times follow the time settings: a machine's newest tick
and the run a result came from, each checked by exact text in a zone and clock away
from the process's own."""

from __future__ import annotations

import pytest

from moxi_dev import tick, timed_show
from moxi_dev.testing import assert_no_raw_times, time_settings

SHA = "0123456789abcdef0123"


def report() -> dict:
    row = {"test": "t", "outcome": "passed", "reading": 1.0, "budget": 2.0, "unit": "ms",
           "commit": SHA, "run": "2026-11-08T19:12:30.250000Z", "slack": 1.0}
    return {"machine": "host-b", "set_factor": 1.0, "newest_commit": SHA, "behind": 0,
            "tick": {"started": "2026-11-08T20:05:00Z", "exit": 0,
                     "tick_version": tick.TICK_VERSION},
            "complete": True, "tests": [row], "unreadable": [], "verdict": 0}


@pytest.mark.parametrize("clock, run, ticked", [
    ("12-hour", "2026-11-09 12:42 AM", "2026-11-09 1:35 AM"),
    ("24-hour", "2026-11-09 00:42", "2026-11-09 01:35")])
def test_the_newest_tick_and_a_results_run_show_in_the_setting(clock, run, ticked):
    time_settings("Asia/Kolkata", clock)
    lines = timed_show.render([report()], "main", SHA, 7, "alpha", machine="host-b")
    assert f"  passed: t, 1 of 2 ms, at {SHA[:12]} {run}" in lines
    assert any(line.startswith(f"  newest tick {ticked}: exit 0;") for line in lines)
    assert_no_raw_times("\n".join(lines), clock)
