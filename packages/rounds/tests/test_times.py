"""Rounds' reader-facing times follow the core zone and clock settings.

Stored records and structured data keep their UTC ISO values; these checks cover the
shared display paths used by show, list, queue, connector prose and refusals.
"""

from __future__ import annotations

import pytest
from moxi_dev.testing import assert_no_raw_times, time_settings

from moxi_rounds import connector, finish_lock, listing, numbers, queue_view, showing, waits

AT = "2026-11-08T19:12:30Z"
KOLKATA = {"12-hour": ("2026-11-09 12:42 AM", "2026-11-09 12:42:30 AM"),
           "24-hour": ("2026-11-09 00:42", "2026-11-09 00:42:30")}


@pytest.mark.parametrize("clock", ["12-hour", "24-hour"])
def test_reader_times_follow_the_time_settings(clock):
    time_settings("Asia/Kolkata", clock)
    minute, second = KOLKATA[clock]
    held = finish_lock.holder("builder", "proj-a/a-round", "B10", at=AT,
                              pid=4321, host="box-1")
    receipt = {"repeat": True, "state": "sent", "to": "lead",
               "message": {"at": AT}}

    lines = [
        showing._history_lines([
            {"n": 1, "at": AT, "actor": "planner", "type": "round.opened"},
        ])[1],
        listing.waiting_as_text(listing.Waiting(
            computed=AT, project=None, found=tuple((kind.key, ())
                                                   for kind in listing.WAITING),
        )).splitlines()[0],
        numbers._clock_lines({
            "longest_gap": {"since": AT, "until": AT, "due": []},
        })[0],
        queue_view._running({"running": [17], "at": AT}),
        waits.origin_line({"report": "report.md", "by": "critic", "at": AT}),
        held.shown,
        connector._source_time(AT),
        connector.Questions._recorded_line(
            connector.Questions.__new__(connector.Questions),
            "proj-a/a-round", "Q1", "answer", receipt),
    ]

    assert lines == [
        f"  1  {second}  planner  round.opened",
        f"waiting on the operator, computed {minute}",
        f"longest stretch with nothing logged: 0s, since {minute}, "
        "while no step was due",
        f"run 17, since {minute}",
        f"from: report.md   by: critic   at: {minute}",
        f"builder pid=4321 host=box-1 {minute} proj-a/a-round B10",
        minute,
        f"proj-a/a-round Q1: already sent to lead by an earlier identical call at "
        f"{minute}; nothing sent again and nothing recorded",
    ]
    assert_no_raw_times("\n".join(lines), clock)
    assert AT in held.line
