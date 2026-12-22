"""The lander's critical hold, as read from a repo's queue file: where the hold stands
(`newest`, `open_hold`), the decision on each batch built of others that ran when it
started (`decide`, recorded as a `held` run), and the estimate of a batch's CI time left
it rests on (`estimate_s`, `elapsed_s`).

Whether the hold is on is `queue_file.Queue.critical_hold`'s to say. A `critical hold`
event keeps each hold's place: its `on` event's line in the file names the hold, so that
a batch is decided once per hold and a new hold decides it anew.

**The decision** (`decide`). A batch built and not pushed is ended. So is one whose
`ci.local` is declared and has no passing run on record, and one with no read of its CI
that worked. One whose newest read is green lands (`land`). One whose run is pending with
no red, cancelled or absent read yet, or whose one red rerun runs, is let finish
(`finish`) while the estimate of its CI left is under `let_finish_s`; every other one is
ended (`end`): no estimate, one at or over the threshold, red past its rerun, or waiting
on anything else. A batch stacked on one ended for the hold is ended too.

**The estimate** (`estimate_s`). A batch's run time runs from its newest `pushed_s`
before its first green read to that read's `at_s`; only batches that read green with no
rerun and carry both times count. The estimate is the median over the newest
`ESTIMATE_OF` of them; with none there is none. A batch's elapsed time runs from its
newest `pushed_s`, or from its red rerun's `at_s` while that runs (`elapsed_s`). Its
time left is the estimate less that, at least 0.

Everything here reads; nothing is written.
"""

from __future__ import annotations

import statistics

from . import queue_file

#: The kind of the `run` event that records the hold's decision on a batch.
DECIDED = "held"
#: The decisions: let the batch finish, land it as it stands, or end it at once.
FINISH, LAND, END = "finish", "land", "end"
#: The `critical hold` event's states.
ON, OFF = "on", "off"
#: How many of the newest batches that read green with no rerun the estimate reads.
ESTIMATE_OF = 5
#: The kinds of a batch's `run` events read here, as the lander writes them.
PUSHED, LOCAL, READ, RERUN, MOVE_RERUN = (
    "pushed", "local", queue_file.READ_KIND, "rerun", "move rerun")
#: The readings read here, as the lander records them.
GREEN, PENDING, RED, CANCELLED, ABSENT = "green", "pending", "red", "cancelled", "absent"
#: Why the red rerun of a batch was made, as its `rerun` event names it.
RED_WHY = "red"


def newest(queue: queue_file.Queue) -> tuple[int, dict] | None:
    """The newest `critical hold` event and its line in the file (from 1); None when
    the file holds none."""
    for line in range(len(queue.events), 0, -1):
        event = queue.events[line - 1]
        if event.get("event") == queue_file.CRITICAL_HOLD:
            return line, event
    return None


def open_hold(queue: queue_file.Queue) -> int | None:
    """The line of the `on` event of the hold the file leaves open: its newest `critical
    hold` event, when that is `on`. None otherwise."""
    found = newest(queue)
    if found is None or found[1].get("state") != ON:
        return None
    return found[0]


def decision(batch: queue_file.Batch, hold: int | None) -> dict | None:
    """The `held` record of `batch` for the hold whose `on` event is at line `hold`;
    None when it has none."""
    if hold is None:
        return None
    return next((one for one in reversed(batch.runs)
                 if one.get("kind") == DECIDED and one.get("hold") == hold), None)


def _number(value) -> float | None:
    """`value` as a number of seconds, None when it is none."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def run_time_s(batch: queue_file.Batch) -> float | None:
    """The time from the batch's push to its first green read, in seconds; None for a
    batch with a rerun, with no green read, or whose events don't carry both times."""
    if any(one.get("kind") in (RERUN, MOVE_RERUN) for one in batch.runs):
        return None
    pushed_s = None
    for one in batch.runs:
        if one.get("kind") == PUSHED:
            pushed_s = _number(one.get("pushed_s"))
        elif one.get("kind") == READ and one.get("reading") == GREEN:
            at_s = _number(one.get("at_s"))
            if pushed_s is None or at_s is None:
                return None
            return max(0.0, at_s - pushed_s)
    return None


def estimate_s(queue: queue_file.Queue) -> float | None:
    """The median run time of the newest `ESTIMATE_OF` batches of the queue that have
    one (`run_time_s`); None when none has."""
    times = [found for found in (run_time_s(one) for one in queue.batches)
             if found is not None]
    if not times:
        return None
    return float(statistics.median(times[-ESTIMATE_OF:]))


def _reads(batch: queue_file.Batch) -> list[dict]:
    return [one for one in batch.runs if one.get("kind") == READ]


def _running_rerun(batch: queue_file.Batch) -> dict | None:
    """The batch's red rerun while it runs: asked and not refused, with no red,
    cancelled or absent read after it."""
    rerun = next((one for one in reversed(batch.runs) if one.get("kind") == RERUN
                  and one.get("why") == RED_WHY), None)
    if rerun is None or rerun.get("code") not in (None, 0):
        return None
    after = batch.runs[next(index for index, one in enumerate(batch.runs)
                            if one is rerun) + 1:]
    if any(one.get("kind") == READ and one.get("reading") in (RED, CANCELLED, ABSENT)
           for one in after):
        return None
    return rerun


def elapsed_s(batch: queue_file.Batch, now_s: float) -> float | None:
    """How long the batch's CI has run at `now_s`: since its red rerun while that runs,
    else since its newest push. None when the event it is read from carries no time."""
    rerun = _running_rerun(batch)
    if rerun is not None:
        since = _number(rerun.get("at_s"))
    else:
        pushed = next((one for one in reversed(batch.runs)
                       if one.get("kind") == PUSHED), None)
        since = None if pushed is None else _number(pushed.get("pushed_s"))
    return None if since is None else now_s - since


def _may_finish(batch: queue_file.Batch, *, has_local: bool) -> bool:
    """Whether the batch is in one of the states a batch is let finish from: its
    candidate's run pending with no red, cancelled or absent read yet, or its one red
    rerun running. True for one whose newest read is green; False for the rest."""
    if not any(one.get("kind") == PUSHED for one in batch.runs):
        return False
    if has_local:
        local = next((one for one in reversed(batch.runs) if one.get("kind") == LOCAL),
                     None)
        if local is None or local.get("exit_code") != 0:
            return False
    reads = _reads(batch)
    if not reads:
        return False
    word = reads[-1].get("reading")
    if word == GREEN:
        return True
    if word != PENDING:
        return False
    if _running_rerun(batch) is not None:
        return True
    return not any(one.get("kind") == RERUN for one in batch.runs) and not any(
        one.get("reading") in (RED, CANCELLED, ABSENT) for one in reads)


def decide(queue: queue_file.Queue, batch: queue_file.Batch, *, now_s: float,
           let_finish_s: float, has_local: bool, ended: set[str]) -> dict:
    """The fields of the `held` record of `batch` at `now_s`: its `decision`, `left_s`
    where there is an estimate, and `until`, `now_s` plus `let_finish_s`, for a batch
    that is not ended at once. `ended` names the batches this hold ended, so one stacked
    on such a batch is ended with it."""
    until = now_s + let_finish_s
    if batch.on is not None and batch.on in ended:
        return {"decision": END}
    may = _may_finish(batch, has_local=has_local)
    if may is False:
        return {"decision": END}
    reads = _reads(batch)
    if reads[-1].get("reading") == GREEN:
        return {"decision": LAND, "left_s": 0.0, "until": until}
    estimate = estimate_s(queue)
    elapsed = elapsed_s(batch, now_s)
    if estimate is None or elapsed is None:
        return {"decision": END}
    left = max(0.0, estimate - elapsed)
    if left < let_finish_s:
        return {"decision": FINISH, "left_s": left, "until": until}
    return {"decision": END, "left_s": left}


__all__ = ["ABSENT", "CANCELLED", "DECIDED", "END", "ESTIMATE_OF", "FINISH", "GREEN",
           "LAND", "LOCAL", "MOVE_RERUN", "OFF", "ON", "PENDING", "PUSHED", "READ",
           "RED", "RED_WHY", "RERUN", "decide", "decision", "elapsed_s", "estimate_s",
           "newest", "open_hold", "run_time_s"]
