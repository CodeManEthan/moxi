"""The automatic lane line: per-lane heads, stored ownership, away records and
restoration. Every file is in the test's fenced rounds state folder."""

from __future__ import annotations

import json
import os
import time
from contextlib import ExitStack
from pathlib import Path

import pytest
from moxi import files
from test_check import PY, ROUND, build, ran, repo  # noqa: F401 -- fixtures
from test_lane_check import Lanes, lanes, release_after_line  # noqa: F401 -- fixture

from moxi_rounds import check_line, check_wait, checking, doctor, sending, write
from moxi_rounds.errors import Refused, RoundsError, Unmet


def lock() -> Path:
    return checking.lock_file()


def fields(name: str, lanes=None) -> dict:
    return {**check_line.me(), write.ROUND: name, "stage": "B1", "step": "check",
            "repo": name.split("/", 1)[0], **({} if lanes is None else {"lanes": lanes})}


def ticket(path: Path) -> check_line.Ticket:
    found = check_line.ticket_at(path)
    assert found is not None
    return found


def away(path: Path, lane: str) -> Path:
    assert lane in check_line.own_lanes(lock(), path)
    found = check_line.place_away(lock(), path, lane)
    assert found is not None
    return found


def old_take(record: dict) -> Path:
    """The numbering rule of an older `take`: numeric JSON files alone."""
    with check_line.changing(lock()):
        n = max((one.n for one in check_line.tickets(lock())), default=0) + 1
        path = check_line.line_dir(lock()) / f"{n:012d}.json"
        files.atomic_write(path, json.dumps({**record, "since": "2026-12-01T00:00:00Z"}))
        return path


def old_prioritize(name: str, stage: str) -> Path:
    """The active-ticket-only write made by an older `prioritize`."""
    with check_line.changing(lock()):
        found = next(one for one in check_line.tickets(lock())
                     if one.fields.get(write.ROUND) == name
                     and one.fields.get("stage") == stage)
        fields = {**dict(found.fields), "priority": 1, "priority_by": "old"}
        files.atomic_write(found.path, json.dumps(fields))
        return found.path


def test_disjoint_lanes_have_independent_heads_and_old_tickets_never_head(fenced):
    old_take(fields("old/local"))
    mac = check_line.take(lock(), fields("a/mac", ["mac"]))
    spare = check_line.take(lock(), fields("b/spare", ["spare"]))

    heads = check_line.lane_heads(lock())

    assert heads["mac"].path == mac
    assert heads["spare"].path == spare
    assert set(check_line.own_lanes(lock(), mac)) == {"mac"}
    assert set(check_line.own_lanes(lock(), spare)) == {"spare"}


def test_coordinated_local_wait_words_count_the_tickets_ahead(fenced):
    old_take(fields("p/ahead"))
    mine = check_line.take(lock(), fields("p/mine", ["far"]))

    with pytest.raises(check_line.NotFree, match="1 ahead of you"):
        with check_line.coordinated_place(lock(), mine, fields("p/mine")):
            raise AssertionError("a later ticket took the local place")


def test_stored_owner_stays_head_until_prioritize_ends_ownership(fenced):
    first = check_line.take(lock(), fields("p/first", ["far"]))
    second = check_line.take(lock(), fields("p/second", ["far"]))
    assert check_line.own_lanes(lock(), first) == ("far",)

    changed = check_line.prioritize(lock(), "p/second", "B1", by="planner")

    assert changed.path == second
    assert check_line.lane_owners(lock()) == {}
    assert check_line.own_lanes(lock(), second) == ("far",)


def test_an_old_taker_may_reuse_the_away_number_without_harming_restore(fenced):
    first = check_line.take(lock(), fields("p/first", ["far"]))
    first_wait = ticket(first).fields["wait"]
    first_away = away(first, "far")
    reused = old_take(fields("p/old"))
    later = check_line.take(lock(), fields("p/later", ["far"]))

    restored = check_line.restore(lock(), first_away, "far")

    assert restored is not None
    records = check_line.records(lock())
    assert len(records) == 3
    assert len({one.fields.get("wait", one.path.name) for one in records}) == 3
    assert ticket(restored).fields["wait"] == first_wait
    assert [one.path for one in sorted(check_line.tickets(lock()), key=check_line.order)] \
        == [reused, restored, later]


def test_three_restores_do_not_displace_the_live_owner(fenced):
    a = check_line.take(lock(), fields("p/a", ["far"]))
    b = check_line.take(lock(), fields("p/b", ["far"]))
    d = check_line.take(lock(), fields("p/d", ["far"]))
    a_away = away(a, "far")
    b_away = away(b, "far")
    d_away = away(d, "far")
    owner = check_line.take(lock(), fields("p/owner", ["far"]))
    assert check_line.own_lanes(lock(), owner) == ("far",)

    restored = [check_line.restore(lock(), path, "elsewhere")
                for path in (a_away, b_away, d_away)]

    assert all(restored)
    assert check_line.lane_heads(lock())["far"].path == owner
    check_line.release_lanes(lock(), ticket(owner))
    check_line.leave(lock(), owner)
    assert check_line.own_lanes(lock(), restored[0]) == ("far",)
    assert check_line.lane_heads(lock())["far"].path == restored[0]


def test_a_no_run_restore_keeps_a_successor_owned_on_another_lane(fenced):
    first = check_line.take(lock(), fields("p/first", ["failed", "other"]))
    assert set(check_line.own_lanes(lock(), first)) == {"failed", "other"}
    gone = away(first, "failed")
    successor = check_line.take(lock(), fields("p/successor", ["other"]))
    assert check_line.own_lanes(lock(), successor) == ("other",)

    restored = check_line.restore(lock(), gone, "failed")

    assert restored is not None
    assert check_line.own_lanes(lock(), restored) == ()
    assert check_line.lane_heads(lock())["other"].path == successor


def test_restore_rewrites_an_old_away_record_fresh(fenced):
    path = check_line.take(lock(), fields("p/long", ["far", "other"]))
    gone = away(path, "far")
    old_s = time.time() - check_line.TICKET_STALE_S * 2
    os.utime(gone, (old_s, old_s))

    restored = check_line.restore(lock(), gone, "far")

    assert restored is not None
    found = ticket(restored)
    assert not found.stale(time.time())
    assert check_line.lane_heads(lock())["other"].path == restored


def test_a_restored_ticket_keeps_no_waiting_reason(fenced):
    old_take(fields("p/ahead"))
    path = check_line.take(lock(), fields("p/long", ["far", "other"]))
    with pytest.raises(check_line.NotFree):
        with check_line.coordinated_place(lock(), path, fields("p/long")):
            raise AssertionError("a later ticket took the local place")
    assert ticket(path).fields[check_line.WAITING_ON] == "order"
    assert check_line.WAITING_SINCE in ticket(path).fields

    gone = away(path, "far")
    assert check_line.WAITING_ON not in ticket(gone).fields
    with check_line.changing(lock()):
        record = json.loads(gone.read_text(encoding="utf-8"))
        files.atomic_write(gone, json.dumps({**record, check_line.WAITING_ON: "memory",
                                             check_line.WAITING_SINCE: "2026-12-01T00:00:00Z"}))
    restored = check_line.restore(lock(), gone, "far")
    assert restored is not None
    assert not {check_line.WAITING_ON, check_line.WAITING_SINCE} & set(ticket(restored).fields)


@pytest.mark.parametrize("ahead_lanes", [["far"], None])
def test_a_check_with_lanes_passes_and_is_passed_for_this_machines_place(
        fenced, holder, ahead_lanes):
    from test_check_slots import hold

    hold(holder, 1, memory_mib=1000)
    ahead = check_line.take(lock(), {**fields("p/big", ahead_lanes), "memory_mib": 8000})
    mine = check_line.take(lock(), {**fields("p/small", ["far"]), "memory_mib": 500})
    if ahead_lanes:
        assert check_line.own_lanes(lock(), ahead) == ("far",)
    on = check_line.Limits(at_once=3, need_mib=0)

    def place():
        return check_line.coordinated_place(lock(), mine, fields("p/small"), memory_mib=500,
                                            limits=lambda: on, available=lambda: 2000)
    with pytest.raises(check_line.NotFree, match="1 ahead of you"), place():
        raise AssertionError("it passed a ticket that wrote no reason")
    assert ticket(mine).fields[check_line.WAITING_ON] == "order"
    with check_line.changing(lock()):
        check_line._note_waiting(ahead, "memory")
    owners = check_line.lane_owners(lock())
    heads = {lane: one.path for lane, one in check_line.lane_heads(lock()).items()}

    with place() as taken:
        assert taken.k == 2
        assert check_line.ticket_at(ahead) is not None
        assert check_line.lane_owners(lock()) == owners
        assert {lane: one.path for lane, one in check_line.lane_heads(lock()).items()} \
            == {lane: path for lane, path in heads.items() if path != mine}


def test_a_refused_placement_rename_keeps_the_ticket_active(
        fenced, monkeypatch):
    path = check_line.take(lock(), fields("p/refused", ["far"]))
    assert check_line.own_lanes(lock(), path) == ("far",)
    real_rename = Path.rename

    def refuse(self, target):
        if self == path:
            raise PermissionError("open by doctor")
        return real_rename(self, target)

    monkeypatch.setattr(check_line, "REMOVE_RETRY_S", 0.0)
    monkeypatch.setattr(Path, "rename", refuse)

    assert check_line.place_away(lock(), path, "far") is None
    assert path.exists()
    assert check_line.away_tickets(lock()) == []


def test_a_refused_owner_write_claims_nothing(fenced, monkeypatch):
    path = check_line.take(lock(), fields("p/refused", ["far"]))
    real_write = files.atomic_write

    def refuse(where, data, *args, **kwargs):
        if Path(where).name == check_line.LANE_OWNERS_FILE:
            raise PermissionError("open by doctor")
        return real_write(where, data, *args, **kwargs)

    monkeypatch.setattr(check_line, "REMOVE_RETRY_S", 0.0)
    monkeypatch.setattr(files, "atomic_write", refuse)

    assert check_line.own_lanes(lock(), path) == ()
    assert check_line.lane_owners(lock()) == {}


def test_a_refused_restore_rename_retries_the_same_turn(fenced, monkeypatch):
    path = check_line.take(lock(), fields("p/refused", ["far", "other"]))
    gone = away(path, "far")
    real_rename = Path.rename
    refused = True

    def refuse_once(self, target):
        nonlocal refused
        if self == gone and refused:
            refused = False
            raise PermissionError("open by doctor")
        return real_rename(self, target)

    monkeypatch.setattr(check_line, "REMOVE_RETRY_S", 0.0)
    monkeypatch.setattr(Path, "rename", refuse_once)

    assert check_line.restore(lock(), gone, "far") is None
    restored = check_line.restore(lock(), gone, "far")

    assert restored is not None
    assert ticket(restored).fields["turn"] == 2
    assert ticket(restored).fields["lanes"] == ["other"]


def test_a_restore_refused_for_one_stale_interval_ends_and_removes_the_away_record(
        fenced, monkeypatch):
    path = check_line.take(lock(), fields("p/refused", ["far"]))
    gone = away(path, "far")
    clock = [10.0, 10.5, 11.0]
    monkeypatch.setattr(checking, "_monotonic",
                        lambda: clock.pop(0) if clock else 11.0)
    monkeypatch.setattr(checking, "_sleep", lambda _wait_s: None)
    monkeypatch.setattr(check_line, "TICKET_STALE_S", 1.0)
    monkeypatch.setattr(check_line, "restore", lambda *_args: None)

    with pytest.raises(Refused, match="could not be restored after 1 s"):
        checking._restore_ticket(lock(), gone, "far", again="run again")

    assert not gone.exists()


def test_a_refused_removal_is_left_for_the_next_line_scan(fenced, monkeypatch):
    path = check_line.take(lock(), fields("p/refused"))
    real_unlink = Path.unlink

    def refuse(self, *args, **kwargs):
        if self == path:
            raise PermissionError("open by doctor")
        return real_unlink(self, *args, **kwargs)

    clock = iter((20.0, 21.0))
    monkeypatch.setattr(check_line, "_monotonic", lambda: next(clock))
    monkeypatch.setattr(check_line, "_sleep", lambda _wait_s: None)
    monkeypatch.setattr(check_line, "REMOVE_RETRY_S", 1.0)
    monkeypatch.setattr(Path, "unlink", refuse)

    assert not check_line.remove(path)
    assert path.exists()


def test_old_prioritize_leaves_lane_ownership_and_away_records_alone(fenced):
    active = check_line.take(lock(), fields("p/active", ["far"]))
    gone = check_line.take(lock(), fields("p/away", ["other"]))
    assert check_line.own_lanes(lock(), active) == ("far",)
    gone = away(gone, "other")
    owners = check_line.lane_owners(lock())

    assert old_prioritize("p/active", "B1") == active

    assert check_line.lane_owners(lock()) == owners
    assert gone.exists()
    with pytest.raises(StopIteration):
        old_prioritize("p/away", "B1")


def test_dead_away_records_are_removed_but_live_ones_are_not(fenced):
    live = check_line.take(lock(), fields("p/live", ["far"]))
    live_away = away(live, "far")
    dead = check_line.take(lock(), {**fields("p/dead", ["far"]), "pid": -1})
    dead_record = ticket(dead)
    dead_away = check_line.line_dir(lock()) / f"{dead_record.fields['wait']}.away"
    dead.rename(dead_away)

    check_line.remove_dead(lock())

    assert live_away.exists()
    assert not dead_away.exists()


def test_a_busy_far_side_is_passed_over_as_before_when_the_request_carries_a_pick(
        build, lanes, holder, monkeypatch):
    import shlex

    path, _tree, _made = build
    pick = shlex.join([PY, "-c", "print('{\"packages\": [\"a\"]}')"])
    lanes.configure(project='land = "queue"', scoped=True, lane="workers = 2",
                    check=f", pick = {{ command = {json.dumps(pick)} }}")
    original = sending.request_of
    sent: list[dict] = []

    def request_of(**given):
        sent.append(original(**given))
        return sent[-1]

    monkeypatch.setattr(sending, "request_of", request_of)
    monkeypatch.setattr(checking, "LANE_POLL_S", 0.1)
    held = holder(checking.lock_file())
    holder(lanes.lane.lock)
    said: list[str] = []
    say = release_after_line(held, said, "lane far (far-test) is busy")

    done = checking.check(ROUND, "B1", by="coder", say=say)

    assert sent and all((one["pick"], one["pick_folder"], one["workers"]) == (["a"], "{name}", 2)
                        for one in sent)
    assert any("lane far (far-test) is busy" in line for line in said)
    [event] = ran(path)
    assert done.passed and done.lane is None and "lane" not in event
    assert event["check_lock"] == 1 and event["pick"] == ["a"]


# -- a lane whole check in the window after a whole check ---------------------------------

WINDOW = check_line.Limits(at_once=2, need_mib=0, between_checks_s=600)


def window_ended() -> bool:
    path = check_line.window_file(lock())
    return "ended_at_s" in json.loads(path.read_text(encoding="utf-8"))


class Busy:
    """A lane that answers each read with what `answers` gives: `busy`, `placed` (its
    run then lost before the bundle) or None, moving the clock on as `step` says."""

    def __init__(self, clock: list[float], answers, step):
        self.clock, self.answers, self.step = clock, answers, step

    def __call__(self, _name, _machine, _request, *, say=None):
        lane = self

        class Poll:
            answer_by = None
            lane = {"host": "far-test"}

            def ask(self, now=None):
                self.answer_by = None

            def read(self, until):
                lane.clock[0] = lane.step(lane.clock[0], until)
                found = next(lane.answers, "busy")
                return None if found is None else (found, "held")

            def close(self):
                pass
        return Poll()


def coordinate(monkeypatch, tmp_path, *, answers, step, one_cycle: bool = False):
    """Run `_coordinated_choose` for a lane whole check against the real line, a fake
    lane and one fake clock: each try here as `(clock, the window ended, taken)`."""
    clock = [0.0]
    tries: list[tuple[float, bool, bool]] = []
    real = checking._local_coordinated

    def local(*args, **how):
        found = real(*args, **how)
        tries.append((clock[0], window_ended(), found is not None))
        return found

    for module in (checking, check_line):
        monkeypatch.setattr(module, "_monotonic", lambda: clock[0])
        monkeypatch.setattr(module, "_sleep", lambda wait_s: clock.__setitem__(
            0, clock[0] + wait_s))
    monkeypatch.setattr(sending, "PollSession", Busy(clock, iter(answers), step))
    monkeypatch.setattr(checking, "_lane_request", lambda *_args, **_kwargs: (
        {}, [], {"host": "far-test", "connect_timeout_s": 1}))
    monkeypatch.setattr(check_line, "place_away", lambda *_args: None)
    monkeypatch.setattr(checking, "_local_coordinated", local)
    monkeypatch.setattr(checking, "run_held", lambda *_args, **_kwargs: (0, 0.0))
    found = checking._Look(unmet=[], worktree=tmp_path, scratch=tmp_path, argv=["true"],
                           timeout_s=1.0, lanes=("far",), memory_mib=100, workers=2,
                           alone=True)
    held = checking._Held(name="p/lane", step="check", limits=lambda: WINDOW)
    with ExitStack() as keep:
        checking._coordinated_choose(found, "fix", held=held, keep=keep, settings={},
                                     initial_why=[], one_cycle=one_cycle)
    return tries


def window_open() -> None:
    lock().parent.mkdir(parents=True, exist_ok=True)
    check_line.window_file(lock()).write_text(json.dumps({"at_s": time.time()}),
                                              encoding="utf-8")


def to_tick(_now: float, until: float) -> float:
    return until


def test_a_lane_whole_check_ends_an_idle_window_once_two_tries_are_a_poll_apart(
        fenced, monkeypatch, tmp_path):
    window_open()
    tries = coordinate(monkeypatch, tmp_path, answers=[], step=to_tick)
    assert tries == [(0.0, False, False), (0.5, True, False), (1.0, True, True)]


def test_tries_a_moment_apart_end_no_window_until_a_poll_has_passed(
        fenced, monkeypatch, tmp_path):
    """A lane that placed the check and lost it is tried again at once, twice a pass."""
    window_open()
    tries = coordinate(monkeypatch, tmp_path, answers=["placed"] * 400,
                       step=lambda now, _until: round(now + 0.002, 3))
    ended = [at for at, over, _taken in tries if over]
    assert len(tries) > 200 and tries[0] == (0.0, False, False)
    assert ended[0] >= check_line.LINE_POLL_S
    assert all(not over for at, over, _taken in tries if at < check_line.LINE_POLL_S)
    assert tries[-1][2]


def test_a_part_that_takes_its_ticket_between_two_tries_keeps_the_window(
        fenced, monkeypatch, tmp_path):
    """The part waits from the first pass to the fourth; the window ends a poll after."""
    window_open()
    passes = iter(range(100))
    taken: list[Path] = []

    def step(_now, until):
        at = next(passes)
        if at == 0:
            taken.append(check_line.take(lock(), {**fields("p/part"), "step": "precheck"}))
        elif at == 4:
            check_line.leave(lock(), taken[0])
        return until
    tries = coordinate(monkeypatch, tmp_path, answers=[], step=step)
    assert tries == [(0.0, False, False), (0.5, False, False), (1.0, False, False),
                     (1.5, False, False), (2.0, False, False), (2.5, False, False),
                     (3.0, True, False), (3.5, True, True)]


def test_a_lane_whole_checks_ticket_declares_what_it_runs_with(fenced, monkeypatch, tmp_path):
    window_open()
    seen: list[dict] = []
    real = check_line.coordinated_place

    def place(lock_path, own, *args, **how):
        seen.append(dict(ticket(own).fields))
        return real(lock_path, own, *args, **how)
    monkeypatch.setattr(check_line, "coordinated_place", place)
    coordinate(monkeypatch, tmp_path, answers=[], step=to_tick)
    assert {key: seen[0][key] for key in ("memory_mib", "workers", "alone", "cwd")} == {
        "memory_mib": 100, "workers": 2, "alone": True, "cwd": str(tmp_path)}


def test_a_no_wait_cycle_keeps_the_line_it_read_between_its_own_tries(
        fenced, monkeypatch, tmp_path):
    window_open()
    tries = coordinate(monkeypatch, tmp_path, answers=[None, None], step=to_tick,
                       one_cycle=True)
    assert tries == [(0.0, False, False), (0.5, True, False), (1.0, True, True)]


# -- a check's own ticket -----------------------------------------------------------------

ALONE = check_line.Limits(at_once=1, need_mib=0)


class Ended(Exception):
    """How a test ends a run or a wait it no longer needs."""


def later_ticket(kind: str) -> Path:
    """A later check's ticket: a coordinated check's, a plain one, or one written by an
    older rounds, with no field a newer one adds."""
    if kind == "coordinated":
        return check_line.take(lock(), fields("p/later", ["far"]))
    if kind == "plain":
        return check_line.take(lock(), fields("p/later"))
    return old_take(fields("p/later"))


def run_here(monkeypatch, tmp_path, *, lanes: tuple[str, ...], ends: str,
             during) -> None:
    """Run `_coordinated_choose` for a check alone in the line, which takes its place
    here at its first try and runs no far machine. `during` is called once the place is
    held: while the check runs, or, where it `ends` "refused", as the place is taken and
    the run is refused before it starts. Else it `ends` with an exit of 0 or 1 ("passes",
    "fails"), an error ("raises") or a signal ("signal")."""
    monkeypatch.setattr(checking, "_sleep", lambda _wait_s: pytest.fail("it waited"))

    def run(*_args, **_kwargs):
        during()
        if ends == "raises":
            raise RoundsError("the run could not go on", "run it again")
        if ends == "signal":
            raise KeyboardInterrupt
        return (1 if ends == "fails" else 0), 0.0

    def refuse() -> None:
        during()
        raise Refused([Unmet("refused before it ran", "run it again")])
    monkeypatch.setattr(checking, "run_held", run)
    found = checking._Look(unmet=[], worktree=tmp_path, scratch=tmp_path, argv=["true"],
                           timeout_s=1.0, lanes=lanes)
    held = checking._Held(name="p/lane", step="check", limits=lambda: ALONE,
                          on_held=refuse if ends == "refused" else None)
    with ExitStack() as keep:
        checking._coordinated_choose(found, "fix", held=held, keep=keep, settings={},
                                     initial_why=[], one_cycle=False)


@pytest.mark.parametrize("ends", ["passes", "fails", "raises", "signal", "refused"])
@pytest.mark.parametrize("later", ["coordinated", "plain", "older"])
@pytest.mark.parametrize("lanes", [("far",), ()], ids=["with lanes", "with none"])
def test_a_check_that_ends_leaves_a_ticket_taken_at_its_number_alone(
        fenced, monkeypatch, tmp_path, lanes, later, ends):
    joined: list[Path] = []

    def during() -> None:
        assert check_line.tickets(lock()) == []
        joined.append(later_ticket(later))
    raised = {"raises": RoundsError, "signal": KeyboardInterrupt,
              "refused": Refused}.get(ends)
    if raised is None:
        run_here(monkeypatch, tmp_path, lanes=lanes, ends=ends, during=during)
    else:
        with pytest.raises(raised):
            run_here(monkeypatch, tmp_path, lanes=lanes, ends=ends, during=during)

    [ticket_b] = joined
    assert ticket_b.name == f"{1:012d}.json"
    assert check_line.ticket_at(ticket_b) is not None
    assert [one.path for one in check_line.remove_dead(lock())] == [ticket_b]
    assert check_line.holder(lock()) is None


@pytest.mark.parametrize("taken_again", [False, True],
                         ids=["its number free", "its number taken"])
def test_a_coordinated_waiter_whose_ticket_is_gone_takes_one_where_it_stood(
        fenced, monkeypatch, tmp_path, taken_again):
    """It stands where it stood, ahead of a check that came after it, with the level and
    rank it waits at and the priority raised by hand while it waited; a ticket another
    check took at its number stays as it is."""
    clock = [0.0]
    said: list[str] = []
    level = {"level_order": -1, "rank": 2}
    first = check_line.take(lock(), {**fields("p/first"), "level_order": -2})
    seen: dict = {}
    passes = iter(range(100))

    def mine() -> list[check_line.Ticket]:
        return [one for one in check_line.tickets(lock())
                if one.fields[write.ROUND] == "p/lane"]

    def step(_now: float, until: float) -> float:
        at = next(passes)
        if at == 0:
            with check_line.changing(lock()):
                [raised] = mine()
                files.atomic_write(raised.path, json.dumps(
                    {**raised.fields, "priority": 1, "priority_by": "planner"}))
        elif at == 1:
            later = {**fields("p/later", ["far"]), **level, "priority": 1}
            if not taken_again:
                seen["later"] = check_line.take(lock(), later)
            [seen["old"]] = mine()
            check_line.remove(seen["old"].path)
            if taken_again:
                seen["other"] = check_line.take(lock(), {**fields("p/other"), **level,
                                                         "priority": 1})
                seen["other_fields"] = ticket(seen["other"]).fields
                seen["later"] = check_line.take(lock(), later)
        elif at == 3:
            seen["line"] = [one.path for one in
                            sorted(check_line.tickets(lock()), key=check_line.order)]
            [seen["new"]] = mine()
            raise Ended
        return until

    for module in (checking, check_line):
        monkeypatch.setattr(module, "_monotonic", lambda: clock[0])
        monkeypatch.setattr(module, "_sleep", lambda wait_s: clock.__setitem__(
            0, clock[0] + wait_s))
    monkeypatch.setattr(sending, "PollSession", Busy(clock, iter([]), step))
    monkeypatch.setattr(checking, "_lane_request", lambda *_args, **_kwargs: (
        {}, [], {"host": "far-test", "connect_timeout_s": 1}))
    found = checking._Look(unmet=[], worktree=tmp_path, scratch=tmp_path, argv=["true"],
                           timeout_s=1.0, lanes=("far",))
    held = checking._Held(name="p/lane", step="check", limits=lambda: ALONE,
                          standing=level, say=said.append)
    with pytest.raises(Ended), ExitStack() as keep:
        checking._coordinated_choose(found, "fix", held=held, keep=keep, settings={},
                                     initial_why=[], one_cycle=False)

    old, new = seen["old"], seen["new"]
    if taken_again:
        assert seen["other"] == old.path
        assert seen["line"] == [first, old.path, new.path, seen["later"]]
        assert ticket(old.path).fields == seen["other_fields"]
    else:
        assert seen["line"] == [first, new.path, seen["later"]]
        assert check_line.ticket_at(old.path) is None
    assert new.path != old.path
    assert {key: new.fields.get(key) for key in (
        "level_order", "rank", "priority", "priority_by", "line_n", "wait",
        check_line.TICKET_TAG)} == {
        "level_order": -1, "rank": 2, "priority": 1, "priority_by": "planner",
        "line_n": old.n, "wait": old.fields["wait"],
        check_line.TICKET_TAG: old.fields[check_line.TICKET_TAG]}
    assert said.count(check_line.lost_words(old.path)) == 1
    assert check_line.ticket_at(new.path) is None
    assert check_line.ticket_at(seen["later"]) is not None


# --- the places a ticket takes ----------------------------------------------------------

PART = {"step": check_line.PRECHECK_STEP, "part": "lint"}
HELD = {"step": check_line.HOLD_STEP, "name": "suite"}


def takes(name: str, places: list[str], *, lanes=("far",), **more) -> Path:
    """A coordinated check's ticket that takes `places` now."""
    return check_line.take(lock(), {**fields(name, list(lanes)),
                                    check_line.TAKES: places, **more})


def starts_at_once(more: dict, *, first: bool = False) -> bool:
    """Whether a run that waits in this machine's line gets its place at its first poll,
    and one that doesn't wait gets it too."""
    record = {**fields("p/behind"), **more}

    def waited(_path):
        raise AssertionError("it waited behind a ticket that doesn't take this machine")

    with check_line.slot(lock(), record, first=first, on_poll=waited):
        pass
    with check_line.slot(lock(), record, first=first, wait=False) as taken:
        return taken.path == lock()


@pytest.mark.parametrize("more, first", [
    ({}, False), (PART, False), (HELD, False), ({"step": "land"}, True)],
    ids=["check", "part", "held", "lander"])
def test_nothing_waits_behind_a_ticket_that_does_not_take_this_machine(fenced, more, first):
    """Raised, and a lander's too: neither puts it ahead of anybody here."""
    takes("p/raised", ["far"], priority=9)
    takes("p/none", [], first=True)
    assert starts_at_once(more, first=first)


@pytest.mark.parametrize("more, first", [
    ({}, False), (PART, False), (HELD, False), ({"step": "land"}, True)],
    ids=["check", "part", "held", "lander"])
def test_a_ticket_that_takes_this_machine_is_still_ahead(fenced, more, first):
    takes("p/ahead", ["far", check_line.TAKES_HERE], **({"first": True} if first else {}))
    with pytest.raises(check_line.NotFree):
        with check_line.slot(lock(), {**fields("p/behind"), **more}, first=first, wait=False):
            raise AssertionError("it passed a ticket ahead of it")


def test_a_ticket_without_the_field_takes_this_machine_and_its_lanes(fenced):
    old = ticket(check_line.take(lock(), fields("p/old", ["far", "near"])))
    assert check_line.takes_here(old)
    assert check_line.lane_names(old) == ("far", "near")


@pytest.mark.parametrize("unreadable", ["here", [1], None])
def test_a_field_that_cannot_be_read_counts_as_missing(unreadable):
    record = {"lanes": ["far"], check_line.TAKES: unreadable}
    assert check_line.takes_here(record)
    assert check_line.lane_names(record) == ("far",)


def test_a_lanes_line_is_the_tickets_that_take_it_in_ticket_order(fenced):
    not_far = takes("p/one", ["near"], lanes=("far", "near"))
    second = takes("p/two", ["far"], lanes=("far", "near"))
    third = takes("p/three", ["far", "near"], lanes=("far", "near"))

    assert check_line.own_lanes(lock(), third) == ()
    assert check_line.own_lanes(lock(), second) == ("far",)
    assert check_line.own_lanes(lock(), not_far) == ("near",)


def test_a_rewrite_keeps_the_number_and_gives_a_lane_left_out_to_the_next(fenced):
    first = takes("p/one", ["far"])
    second = takes("p/two", ["far"])
    assert check_line.own_lanes(lock(), first) == ("far",)
    before = ticket(first)

    assert check_line.rewrite_takes(lock(), first, [check_line.TAKES_HERE])

    after = ticket(first)
    assert after.n == before.n
    assert {**after.fields, check_line.TAKES: ["far"]} == before.fields
    assert check_line.own_lanes(lock(), second) == ("far",)
    assert check_line.own_lanes(lock(), first) == ()
    with pytest.raises(check_line.NotFree):
        with check_line.slot(lock(), fields("p/behind"), wait=False):
            raise AssertionError("it passed the ticket that takes this machine now")


def test_a_rewrite_of_a_ticket_that_is_gone_says_so_and_writes_none(fenced):
    gone = takes("p/one", ["far"])
    check_line.leave(lock(), gone)
    assert check_line.rewrite_takes(lock(), gone, ["far"]) is False
    assert check_line.tickets(lock()) == []


def test_a_ticket_placed_away_and_restored_keeps_what_it_takes_less_the_failed_lane(fenced):
    mine = takes("p/one", ["far", "near"], lanes=("far", "near", "off"))
    placed = away(mine, "far")
    assert ticket(placed).fields[check_line.TAKES] == ["far", "near"]

    restored = ticket(check_line.restore(lock(), placed, "far"))

    assert restored.fields[check_line.TAKES] == ["near"]
    assert restored.fields["lanes"] == ["near", "off"]
    assert not check_line.takes_here(restored)


def test_no_run_is_moved_behind_a_whole_check_that_does_not_take_this_machine(fenced):
    """A later ticket of a run stands behind the whole checks waiting here alone."""
    for name in ("p/a", "p/b", "p/c"):
        takes(name, ["far"])
    kept = ticket(check_line.take(lock(), {**fields("p/part"), **PART, "line_n": 1}))
    assert kept.fields["line_n"] == 1
    here = takes("p/d", [check_line.TAKES_HERE])
    moved = ticket(check_line.take(lock(), {**fields("p/part"), **PART, "line_n": 1}))
    assert moved.fields["line_n"] == ticket(here).n


@pytest.mark.parametrize("places, opens", [(["far"], False), (["far", "here"], True)])
def test_only_a_waiting_check_for_this_machine_opens_the_window(fenced, places, opens):
    takes("p/waits", places)
    limits = check_line.Limits(at_once=2, need_mib=0, between_checks_s=600)
    check_line.write_holder(lock(), fields("p/ran"))
    check_line.remove_holder(lock(), between_checks_s=limits.between_checks_s)
    assert (check_line.window_now(lock(), 600) is not None) is opens


def test_a_long_wait_for_a_lane_opens_no_load_gate_here(fenced):
    mine = takes("p/waits", ["far"])
    record = {**ticket(mine).fields, "since": "2020-01-01T00:00:00Z"}
    files.atomic_write(mine, json.dumps(record))
    assert check_line._waited_out(lock(), 60) is False
    files.atomic_write(mine, json.dumps({**record, check_line.TAKES: ["here"]}))
    assert check_line._waited_out(lock(), 60) is True


def test_the_first_in_line_here_is_a_ticket_that_takes_this_machine(fenced):
    takes("p/lane", ["far"], priority=5)
    assert check_line.front(lock(), [], check_line.Limits(1, 0)).ticket is None
    here = check_line.take(lock(), fields("p/here"))
    assert check_line.front(lock(), [], check_line.Limits(1, 0)).ticket.path == here


def test_the_count_ahead_is_of_tickets_in_a_line_it_stands_in_too(fenced):
    takes("p/far", ["far"])
    takes("p/here", ["here"])
    lane_only = takes("p/mine", ["far"])
    here_only = check_line.take(lock(), fields("p/local"))
    assert check_wait._ahead(lock(), lane_only) == 1
    assert check_wait._ahead(lock(), here_only) == 1


def test_the_doctor_says_which_waiters_are_not_for_this_machine(fenced):
    lane_only, nowhere = takes("p/one", ["far"]), takes("p/two", [])
    here = takes("p/three", ["far", "here"])
    assert doctor._waiter(ticket(lane_only)).endswith(", not for this machine (lanes far now)")
    assert doctor._waiter(ticket(nowhere)).endswith(", not for this machine (no place now)")
    assert "not for" not in doctor._waiter(ticket(here))


# --- the order after a cloud that took nothing ------------------------------------------

def for_cloud(name: str, places: list[str] = (), **more) -> Path:
    """The ticket of a check that takes the machines `places` while it waits for its
    project's cloud to come back."""
    return takes(name, list(places), **{check_line.FOR_CLOUD: True, **more})


def test_a_check_that_waits_for_the_cloud_is_ahead_of_each_later_one(fenced):
    first = for_cloud("p/one", ["far"])
    second = for_cloud("p/two")
    assert check_line.ahead_for_cloud(lock(), "p", first) is None
    assert check_line.ahead_for_cloud(lock(), "p", second).path == first
    assert check_line.ahead_for_cloud(lock(), "p").path == first
    check_line.leave(lock(), first)
    assert check_line.ahead_for_cloud(lock(), "p", second) is None
    assert check_line.ahead_for_cloud(lock(), "p").path == second


def test_only_a_live_ticket_of_the_project_that_says_so_is_ahead_for_the_cloud(fenced):
    takes("p/machines-only", ["far"])
    for_cloud("q/other-project")
    for_cloud("p/left-it", **{check_line.FOR_CLOUD: False})
    for_cloud("p/dead", pid=2 ** 22 + 1, created=1.0)
    stopped = for_cloud("p/stopped")
    long_ago = time.time() - check_line.TICKET_STALE_S - 1
    os.utime(stopped, (long_ago, long_ago))
    assert check_line.ahead_for_cloud(lock(), "p") is None
    assert check_line.ahead_for_cloud(lock(), "q") is not None


def test_a_raised_check_goes_to_the_cloud_ahead_of_an_older_one(fenced):
    older = for_cloud("p/older")
    raised = for_cloud("p/raised", priority=1)
    assert check_line.ahead_for_cloud(lock(), "p", raised) is None
    assert check_line.ahead_for_cloud(lock(), "p", older).path == raised
    assert check_line.ahead_for_cloud(lock(), "p", standing={"priority": 2}) is None
    assert check_line.ahead_for_cloud(lock(), "p", standing={"priority": 1}).path == raised


def test_checks_go_back_to_the_cloud_by_level_and_rank_before_priority(fenced):
    plain = for_cloud("p/plain", priority=5)
    higher = for_cloud("p/higher", **check_line.ticket_level(-1, 0))
    first = for_cloud("p/first", **check_line.ticket_level(-1, 2))
    assert check_line.ahead_for_cloud(lock(), "p", plain).path == first
    assert check_line.ahead_for_cloud(lock(), "p", higher).path == first
    assert check_line.ahead_for_cloud(lock(), "p", first) is None
    for level, rank, ahead in ((-1, 3, None), (-1, 2, first), (-2, 0, None), (1, 0, first)):
        found = check_line.ahead_for_cloud(lock(), "p",
                                           standing=check_line.ticket_level(level, rank))
        assert (found and found.path) == ahead


def test_a_ticket_keeps_its_place_for_the_cloud_through_a_try_and_a_lane_that_ran_nothing(
        fenced):
    first = for_cloud("p/one", ["far", "near"], lanes=("far", "near"))
    second = for_cloud("p/two", ["far"])
    before = ticket(first)
    # It tries the cloud, and then waits for its machines again.
    assert check_line.rewrite_takes(lock(), first, [])
    assert ticket(first).fields == {**before.fields, check_line.TAKES: []}
    assert check_line.ahead_for_cloud(lock(), "p", second).path == first
    assert check_line.rewrite_takes(lock(), first, ["far", "near"])
    assert ticket(first).fields == before.fields

    restored = check_line.restore(lock(), away(first, "far"), "far")

    assert ticket(restored).n > ticket(second).n
    assert check_line.ahead_for_cloud(lock(), "p", second).path == restored
    assert check_line.ahead_for_cloud(lock(), "p", restored) is None


def test_a_check_on_a_lane_waits_for_the_cloud_no_more(fenced):
    away(for_cloud("p/one", ["far"]), "far")
    assert check_line.ahead_for_cloud(lock(), "p") is None


def test_a_ticket_says_that_it_waits_for_the_cloud_without_a_change_of_its_machines(fenced):
    mine = takes("p/one", ["far"])
    before = ticket(mine)
    assert check_line.rewrite_takes(lock(), mine, ["far"], for_cloud=True)
    after = ticket(mine)
    assert after.n == before.n
    assert after.fields == {**before.fields, check_line.FOR_CLOUD: True}
    assert check_line.own_lanes(lock(), mine) == ("far",)
    assert check_line.rewrite_takes(lock(), mine, ["far"], for_cloud=False)
    assert check_line.ahead_for_cloud(lock(), "p") is None


@pytest.mark.parametrize("more, first", [
    ({}, False), (PART, False), (HELD, False), ({"step": "land"}, True)],
    ids=["check", "part", "held", "lander"])
def test_nothing_here_waits_behind_a_check_that_has_the_cloud_alone(fenced, more, first):
    for_cloud("p/cloud-only", lanes=())
    for_cloud("p/raised", lanes=(), priority=9)
    assert starts_at_once(more, first=first)
    limits = check_line.Limits(at_once=2, need_mib=0, between_checks_s=600)
    check_line.write_holder(lock(), fields("p/ran"))
    check_line.remove_holder(lock(), between_checks_s=limits.between_checks_s)
    assert check_line.window_now(lock(), 600) is None


def test_the_doctor_says_which_waiters_wait_for_the_cloud(fenced):
    assert doctor._waiter(ticket(for_cloud("p/one"))).endswith(
        ", not for this machine (no place now), waits for a place in its project's cloud")
