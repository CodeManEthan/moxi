"""The command count's state test: a small queue walked breadth first through every state
it can reach, each write decided by `counting`'s own pure decisions, with the count's
rules asserted after every step and progress asserted from every state.

A state holds the three caps, each job's step, mark and counted-apart flag, which job
holds each local place, and the check line's order. A job is a check job, an ordinary
command job or a watcher. A check job's steps are rounds' order of calls: it tries a place
at once, else asks `leave_count` and waits in the line; first in the line with a place
free it takes the place and asks `rejoin_count(holding=True)` until it rejoins; a lane
may offer it a run, asked `rejoin_count(holding=False)`, after which the lane takes the
run or, with `place_away` None or `NotReady`, the run goes back to the line and asks
`leave_count` again. Other steps: the end of a run's work; the end of a wait without its
work (`end_count_wait`); a waiting process dying and the tick's sweep; a change of any
cap; a `leave_count` answering `busy` or `not-queued`, after which the job waits in the
line with no mark; a second asker in a marked job, another wait of the same job asking
`leave_count`, `rejoin_count` or `end_count_wait` from a process the mark doesn't name;
and a job's wall clock.

The rules asserted (`counting`'s module docstring words them): a count goes up only in a
write that read it below its cap (the command count also with no earlier job wanting in),
or by a wait ending without its work; only a holding run wants in; every check waiting in
the line in the count carries a mark, apart from one a `busy` or `not-queued` answer left
unmarked and one whose `leave_count` answered `off` (no cap and no mark standing); and a
job's mark is changed only by its own calls, the swap (which only puts a counted mark out
of the count) and the sweep, so a second asker's calls leave the state as it was.
`queue_store.update`'s keeping of the marks is
`test_counting.py`'s. Progress: from every state, every job can end through ordinary
steps alone; from a state a `busy` or `not-queued` answer led to, through its jobs' wall
clocks too.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, replace
from typing import Any

import pytest

from moxi_launcher import counting

CHECK, PLAIN, WATCHER = "check", "plain", "watcher"
#: The cap values the walk changes between: commands_max, run_waits_max, watchers_max.
CAP_VALUES = ((1, 2), (0, 1, 2), (0, 1))
#: Edges ordinary work takes; the rest are faults, a wait's end without its work, a wall
#: clock or a cap change.
NORMAL, FAULT, FORCED, WALL, CAP = "normal", "fault", "forced", "wall", "cap"


@dataclass(frozen=True)
class Job:
    kind: str
    step: str = "new"  # new, started, line, holding, work, wrapper, ended
    counted: bool | None = None  # the mark's counted flag; None for no mark
    since: int = 0
    wants: int | None = None
    alive: bool = True  # whether the process the mark names lives
    apart: bool = False
    unmarked: bool = False  # left waiting with no mark by a busy or not-queued answer
    off: bool = False  # its leave_count answered off
    where: str | None = None  # local or lane, while its work runs

    @property
    def running(self) -> bool:
        return self.step not in ("new", "ended")

    @property
    def live_mark(self) -> bool:
        return self.counted is not None and self.alive


@dataclass(frozen=True)
class State:
    caps: tuple[int, int, int]
    jobs: tuple[Job, ...]
    places: tuple[int | None, ...]
    line: tuple[int, ...]
    lane: bool

    @property
    def done(self) -> bool:
        return all(job.step == "ended" for job in self.jobs)


def stamp(n: int) -> str:
    return f"2026-01-01T00:{n // 60:02d}:{n % 60:02d}.000000Z"


def unstamp(text: str | None) -> int | None:
    if text is None:
        return None
    minutes, seconds = text[14:16], text[17:19]
    return int(minutes) * 60 + int(seconds)


def caps_of(state: State) -> counting.Caps:
    return counting.Caps(*state.caps)


def seat(i: int, job: Job) -> counting.Seat:
    mark = None
    if job.live_mark:
        mark = counting.Mark("the check lock", bool(job.counted), stamp(job.since), i + 1,
                             1.0, stamp(job.wants) if job.wants is not None else None)
    return counting.Seat(key=str(i), apart=job.apart, mark=mark, job_id=f"job{i}")


def seats(state: State, *, but: int | None = None) -> list[counting.Seat]:
    return [seat(i, job) for i, job in enumerate(state.jobs) if job.running and i != but]


def tally(state: State) -> counting.Counts:
    return counting.tally(seats(state), caps_of(state))


def now(state: State) -> str:
    marks = [n for job in state.jobs for n in (job.since, job.wants) if n is not None]
    return stamp(max(marks, default=0) + 1)


def normalized(state: State) -> State:
    """The state with its stamps renumbered from 0 in their order, so the walk ends."""
    used = sorted({n for job in state.jobs if job.counted is not None
                   for n in (job.since, job.wants) if n is not None})
    order = {n: k for k, n in enumerate(used)}
    jobs = tuple(replace(job, since=order.get(job.since, 0) if job.counted is not None
                         else 0,
                         wants=order[job.wants] if job.wants is not None else None)
                 for job in state.jobs)
    return replace(state, jobs=jobs)


def with_job(state: State, i: int, job: Job, **changes: Any) -> State:
    jobs = list(state.jobs)
    jobs[i] = job
    return replace(state, jobs=tuple(jobs), **changes)


def applied(state: State, i: int, decision: counting.Decision, **job_changes: Any) -> State:
    """`decision` written for job `i`, as `counting`'s writes write it."""
    job = state.jobs[i]
    if decision.mark is None:
        job = replace(job, counted=None, since=0, wants=None, alive=True)
    elif decision.mark is not counting._KEEP:
        job = replace(job, counted=decision.mark.counted, since=unstamp(decision.mark.since),
                      wants=unstamp(decision.mark.wants_in_since), alive=True)
    jobs = list(state.jobs)
    jobs[i] = replace(job, **job_changes)
    if decision.swap is not None:
        other = int(decision.swap)
        jobs[other] = replace(jobs[other], counted=False)
    return replace(state, jobs=tuple(jobs))


def leave(state: State, i: int) -> counting.Decision:
    return counting.decide_leave(seats(state), caps_of(state), str(i), pid=i + 1,
                                 created=1.0, waits_on="the check lock", at=now(state))


def rejoin(state: State, i: int, *, holding: bool) -> counting.Decision:
    return counting.decide_rejoin(seats(state), caps_of(state), str(i), pid=i + 1,
                                  created=1.0, holding=holding, at=now(state))


def end_wait(state: State, i: int) -> counting.Decision:
    return counting.decide_end(seats(state), str(i), pid=i + 1, created=1.0,
                               at=now(state))


#: The pid of a second asker in job i: another wait of the same job, not the mark's owner.
SECOND = 100


def second_asks(state: State, i: int) -> list[tuple[str, counting.Decision]]:
    """The three calls a second asker in job `i` can make, each with its decision."""
    found, caps, at, pid = seats(state), caps_of(state), now(state), SECOND + i
    return [("second-leave", counting.decide_leave(found, caps, str(i), pid=pid,
                                                   created=1.0, waits_on="the check lock",
                                                   at=at)),
            ("second-rejoin", counting.decide_rejoin(found, caps, str(i), pid=pid,
                                                     created=1.0, holding=True, at=at)),
            ("second-end", counting.decide_end(found, str(i), pid=pid, created=1.0,
                                               at=at))]


def freed(state: State, i: int) -> dict[str, Any]:
    """The places and line with job `i` gone from them."""
    return {"places": tuple(None if holder == i else holder for holder in state.places),
            "line": tuple(n for n in state.line if n != i)}


def free_place(state: State) -> int | None:
    return next((n for n, holder in enumerate(state.places) if holder is None), None)


def take_place(state: State, i: int) -> tuple[int | None, ...]:
    places = list(state.places)
    places[places.index(None)] = i
    return tuple(places)


def ended(job: Job) -> Job:
    """A job once its run has ended: no longer running, its mark read by nothing."""
    return replace(job, step="ended", where=None, counted=None, since=0, wants=None,
                   alive=True)


def steps(state: State):
    """Every step from `state`: (job or None, label, edge kind, next state)."""
    for i, job in enumerate(state.jobs):
        if job.step == "new":
            code, apart = counting.decide_admit(seats(state, but=i), caps_of(state),
                                                watcher=job.kind == WATCHER)
            if code is None:
                step = "started" if job.kind == CHECK else "work"
                yield i, "admit", NORMAL, with_job(state, i, replace(
                    job, step=step, apart=apart, counted=None, wants=None))
            continue
        if job.step == "ended":
            continue
        if job.step == "started":
            if free_place(state) is not None and not state.line:
                yield i, "place-at-once", NORMAL, with_job(
                    state, i, replace(job, step="work", where="local"),
                    places=take_place(state, i))
            else:
                decision = leave(state, i)
                yield i, "leave", NORMAL, replace(applied(
                    state, i, decision, step="line",
                    off=decision.outcome == counting.OFF), line=(*state.line, i))
                for answer in ("busy", "not-queued"):
                    yield i, answer, FAULT, with_job(
                        state, i, replace(job, step="line", unmarked=True),
                        line=(*state.line, i))
        if job.step == "line":
            if state.line[0] == i and free_place(state) is not None:
                yield i, "place", NORMAL, with_job(
                    state, i, replace(job, step="holding"),
                    places=take_place(state, i), line=state.line[1:])
            if state.lane:
                decision = rejoin(state, i, holding=False)
                if decision.outcome == counting.REJOINED:
                    yield i, "lane-run", NORMAL, replace(applied(
                        state, i, decision, step="work", where="lane"),
                        line=tuple(n for n in state.line if n != i))
                    back = applied(state, i, decision)
                    again = leave(back, i)
                    yield i, "lane-back", NORMAL, applied(
                        back, i, again, off=again.outcome == counting.OFF)
                else:
                    yield i, "lane-declined", NORMAL, applied(state, i, decision)
        if job.step == "holding":
            decision = rejoin(state, i, holding=True)
            if decision.outcome == counting.REJOINED:
                yield i, "rejoin", NORMAL, applied(state, i, decision, step="work",
                                                   where="local")
            else:
                yield i, "rejoin-refused", NORMAL, applied(state, i, decision)
        if job.step in ("line", "holding") and job.live_mark:
            for label, decision in second_asks(state, i):
                yield i, label, NORMAL, applied(state, i, decision)
        if job.step in ("line", "holding"):
            yield i, "wait-ended", FORCED, replace(applied(
                state, i, end_wait(state, i), step="ended"), **freed(state, i))
            if job.live_mark:
                yield i, "died", FAULT, replace(with_job(
                    state, i, replace(job, step="wrapper", alive=False)), **freed(state, i))
        if job.step in ("work", "wrapper"):
            yield i, "end", NORMAL, replace(with_job(state, i, ended(job)),
                                            **freed(state, i))
        if job.counted is not None and not job.alive:
            yield i, "sweep", NORMAL, with_job(state, i, replace(
                job, counted=None, since=0, wants=None, alive=True))
        yield i, "wall-clock", WALL, replace(with_job(state, i, ended(job)),
                                             **freed(state, i))
    for n, values in enumerate(CAP_VALUES):
        for value in values:
            if value != state.caps[n]:
                caps = list(state.caps)
                caps[n] = value
                yield None, "cap", CAP, replace(state, caps=tuple(caps))


def check_rules(before: State, i: int | None, label: str, kind: str, after: State) -> None:
    """The rules across one step; `after` is read before its stamps are renumbered."""
    was, now_ = tally(before), tally(after)
    if label.startswith("second-"):
        assert after == before, (label, before, after)
        return
    if kind not in (CAP, WALL, FORCED, FAULT) and now_.in_count > was.in_count:
        # A lane run back in the line went in by its granted rejoin, then asked again.
        assert label in ("admit", "rejoin", "lane-run", "lane-back"), label
        assert was.in_count < was.commands_max, (label, before)
        if label == "admit":
            assert not was.wanting_in, before
        else:
            mine = before.jobs[i].wants
            assert not any(
                other.live_mark and other.counted is False and other.wants is not None
                and (mine is None or other.wants < mine)
                for n, other in enumerate(before.jobs) if n != i), before
    if kind != CAP and now_.out > was.out:
        assert label in ("leave", "lane-back") and was.out < was.run_waits_max, (label,
                                                                                before)
    if kind != CAP and now_.watchers > was.watchers:
        assert label == "admit" and was.watchers < was.watchers_max, before
    for n, job in enumerate(after.jobs):
        if not job.running:
            continue
        if job.live_mark and job.wants is not None:
            assert job.step == "holding", after
        if job.step == "line" and not (job.unmarked or job.off):
            assert job.live_mark, (label, after)
        old = before.jobs[n]
        if n == i or (old.counted, old.since, old.wants) == (job.counted, job.since,
                                                             job.wants):
            continue
        swapped = label == "rejoin" or label == "lane-run"
        assert swapped and old.counted is True and job.counted is False \
            and old.since == job.since, (label, before, after)


def walk(start: State) -> tuple[set[State], dict[State, list[tuple[str, State]]]]:
    start = normalized(start)
    seen = {start}
    edges: dict[State, list[tuple[str, State]]] = {}
    todo = deque([start])
    while todo:
        state = todo.popleft()
        out = edges.setdefault(state, [])
        for i, label, kind, after in steps(state):
            check_rules(state, i, label, kind, after)
            after = normalized(after)
            out.append((kind, after))
            if after not in seen:
                seen.add(after)
                todo.append(after)
    return seen, edges


def can_end(edges: dict[State, list[tuple[str, State]]], kinds: set[str]) -> set[State]:
    """The states from which a state where every job has ended can be reached through
    edges of `kinds` alone."""
    back: dict[State, list[State]] = {}
    for state, out in edges.items():
        for kind, after in out:
            if kind in kinds:
                back.setdefault(after, []).append(state)
    good = {state for state in edges if state.done}
    todo = deque(good)
    while todo:
        for state in back.get(todo.popleft(), []):
            if state not in good:
                good.add(state)
                todo.append(state)
    return good


def assert_progress(start: State) -> int:
    seen, edges = walk(start)
    ordinary = can_end(edges, {NORMAL})
    with_walls = can_end(edges, {NORMAL, WALL})
    for state in seen:
        if any(job.unmarked for job in state.jobs):
            assert state in with_walls, state
        else:
            assert state in ordinary, state
    return len(seen)


def start(kinds: tuple[str, ...], *, places: int, lane: bool,
          caps: tuple[int, int, int]) -> State:
    return State(caps=caps, jobs=tuple(Job(kind) for kind in kinds),
                 places=(None,) * places, line=(), lane=lane)


STARTS = {
    "three-checks-one-place": start((CHECK, CHECK, CHECK), places=1, lane=False,
                                    caps=(1, 1, 0)),
    "checks-and-a-job-with-a-lane": start((CHECK, CHECK, PLAIN), places=1, lane=True,
                                          caps=(1, 1, 0)),
    "checks-and-a-watcher-two-places": start((CHECK, CHECK, WATCHER), places=2,
                                             lane=False, caps=(2, 2, 1)),
    "one-of-each-with-a-lane": start((CHECK, PLAIN, WATCHER), places=1, lane=True,
                                     caps=(1, 0, 1)),
}


@pytest.mark.parametrize("name", sorted(STARTS))
def test_every_reachable_state_keeps_the_rules_and_can_end(name):
    assert assert_progress(STARTS[name]) > 1


# -- fixed cases ---------------------------------------------------------------------------


def stepped(state: State, i: int | None, label: str) -> State:
    """The state after job `i`'s step `label`, its rules checked."""
    for job, found, kind, after in steps(state):
        if job == i and found == label:
            check_rules(state, i, label, kind, after)
            return normalized(after)
    raise AssertionError(f"no step {label} for job {i} from {state}")


def test_a_declined_lane_run_never_wants_in_while_holders_take_the_places():
    state = start((CHECK, CHECK, PLAIN), places=1, lane=True, caps=(2, 2, 0))
    state = stepped(state, 1, "admit")
    state = stepped(state, 1, "place-at-once")  # job 1 holds the only place
    state = stepped(state, 0, "admit")
    state = stepped(state, 0, "leave")          # job 0 out of the count, in the line
    state = stepped(state, 2, "admit")          # the plain job fills the count
    state = stepped(state, 0, "lane-declined")  # a lane offers job 0: declined
    assert state.jobs[0].wants is None and tally(state).wanting_in == 0
    state = stepped(state, 2, "end")
    state = stepped(state, 0, "lane-run")       # the lane asks again once there is room
    assert state.jobs[0].step == "work" and state.jobs[0].where == "lane"


def test_a_lane_run_back_in_the_line_after_a_granted_rejoin_carries_a_mark():
    state = start((CHECK, CHECK), places=1, lane=True, caps=(2, 2, 0))
    state = stepped(state, 0, "admit")
    state = stepped(state, 0, "place-at-once")
    state = stepped(state, 1, "admit")
    state = stepped(state, 1, "leave")
    assert state.jobs[1].counted is False
    state = stepped(state, 1, "lane-back")
    assert state.jobs[1].step == "line" and state.jobs[1].live_mark


def test_watchers_max_set_to_0_while_watchers_run_moves_none():
    state = start((WATCHER, WATCHER, PLAIN), places=1, lane=False, caps=(1, 0, 2))
    state = stepped(state, 0, "admit")
    state = stepped(state, 1, "admit")
    assert tally(state).watchers == 2 and tally(state).in_count == 0
    state = replace(state, caps=(1, 0, 0))
    assert tally(state).watchers == 2 and tally(state).in_count == 0
    state = stepped(state, 2, "admit")
    assert tally(state).in_count == 1
