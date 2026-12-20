"""Automatic polling through the stand-in lane transport, including freed lanes,
no-wait sequencing, fairness, output allocation and away-record readers."""

from __future__ import annotations

import json
import shlex
import subprocess
import threading
import time
from contextlib import ExitStack
from pathlib import Path

import pytest
from moxi import proc
from moxi_dev.testing import PROC_WAIT_S, wait_for
from test_check import PY, ROUND, build, ran, repo  # noqa: F401 -- fixtures
from test_lane_check import Lanes, lanes  # noqa: F401 -- fixture
from test_lane_send import Lane, lane, work  # noqa: F401 -- fixtures

from moxi_rounds import check_line, checking, doctor, frames, sending, serving, write
from moxi_rounds.errors import Refused, RoundsError


def request(work, argv) -> dict:
    return sending.request_of(
        name="proj-a/lane", stage="B1", step="check", repo="proj-a", branch="work",
        tip=work.rev("work"), into="main", into_head=work.rev("main"), argv=argv,
        timeout_s=60, memory_mib=None, preflight=[], wait=False, shared_lock=None,
        poll=True)


def read_answer(poll: sending.PollSession):
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        answer = poll.read(min(deadline, time.monotonic() + 0.2))
        if answer is not None:
            return answer
    raise AssertionError("the polling answer did not arrive")


def record(lane: Lane, name: str, host: str) -> None:
    """Record `lane`'s stand-in as the machine `name`, reached at `host`."""
    lane.name, lane.host = name, host
    assert lane.table["machine"].name == name


def two_lane_config(write_config, lanes: Lanes, second: Lane, *, first_preflight=""):
    command = shlex.join([*lanes.words, "lane", "{root}", "{tip}"])
    preflight = ("" if not first_preflight else
                 f"preflight = [{json.dumps(first_preflight)}]\n")
    record(lanes.lane, "first", "first-test")
    record(second, "second", "second-test")
    write_config(
        f"[projects.proj-a]\ncheck = {{ command = {json.dumps(command)} }}\n"
        f"[projects.proj-a.lanes.first]\ncommand = {json.dumps(command)}\n{preflight}"
        f"[projects.proj-a.lanes.second]\ncommand = {json.dumps(command)}\n")


def test_a_plain_wait_uses_a_lane_when_it_frees(
        build, write_config, tmp_path, fenced, holder, monkeypatch):
    path, _tree, _made = build
    lanes = Lanes(write_config, tmp_path)
    lanes.configure()
    here = holder(checking.lock_file())
    far = holder(lanes.lane.lock)
    monkeypatch.setattr(checking, "LANE_POLL_S", 0.1)

    import threading
    threading.Timer(0.5, far.stdin.close).start()
    done = checking.check(ROUND, "B1", by="coder")
    here.stdin.close()

    assert done.lane == "far"
    assert ran(path)[0]["lane"] == "far"


def test_one_polling_session_retries_without_a_far_ticket_or_early_output(
        lane, work, tmp_path, holder):
    held = holder(lane.lock)
    output = tmp_path / "check-1.log"
    poll = sending.PollSession("far", lane.table,
                               request(work, [PY, "-c", "print('ran')"]))
    try:
        poll.ask()
        assert read_answer(poll)[0] == "busy"
        assert check_line.tickets(lane.lock) == []
        assert not output.exists()

        held.stdin.close()
        held.wait(timeout=PROC_WAIT_S)
        poll.ask()
        assert read_answer(poll)[0] == "placed"
        done = poll.finish(worktree=work.root, output=output)
    finally:
        poll.close()

    assert done.exit_code == 0
    assert output.read_text().strip() == "ran"


def test_a_stale_holder_is_replaced_before_a_polling_place_is_answered(lane, work):
    lane.lock.parent.mkdir(parents=True, exist_ok=True)
    check_line.write_holder(lane.lock, {
        "pid": -1, "created": 1.0, write.ROUND: "stale/holder", "stage": "B1",
        "run_pid": -1, "run_started": 1.0})
    poll = sending.PollSession("far", lane.table,
                               request(work, [PY, "-c", "print('ran')"]))
    try:
        poll.ask()
        assert read_answer(poll)[0] == "placed"
        current = check_line.holder(lane.lock)
        assert current is not None and current[write.ROUND] == "proj-a/lane"
    finally:
        poll.close()


def far_settings(lane: Lane, text: str) -> None:
    """Write the far side's rounds config, `text`; its modification time moved on, so a
    file system whose clock is coarse still shows a rewrite."""
    import os

    path = Path(checking.paths.LAYOUT.config_file(lane.env))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    found = path.stat()
    os.utime(path, ns=(found.st_atime_ns, found.st_mtime_ns + 1_000_000_000))


def far_need(lane: Lane, need_mib: int) -> None:
    """Write the far side's rounds config: two places and `need_mib`."""
    far_settings(lane, f"[check_lock]\nat_once = 2\nneed_mib = {need_mib}\n")


def test_a_far_side_try_reads_a_need_lowered_since_the_session_began(
        lane, work, tmp_path, holder):
    far_need(lane, 1_000_000_000)
    held = holder(lane.lock)
    identity = proc.identity(held.pid)
    check_line.write_holder(lane.lock, {
        "pid": held.pid, "created": identity.started, write.ROUND: "p/held",
        "stage": "B1", "step": "check", "repo": "p", "check_lock": 1, "memory_mib": 64})
    output = tmp_path / "check-1.log"
    poll = sending.PollSession("far", lane.table,
                               {**request(work, [PY, "-c", "print('ran')"]),
                                "memory_mib": 64})
    try:
        poll.ask()
        kind, reason = read_answer(poll)
        assert kind == "busy" and reason.endswith("976562.5G needed")

        far_need(lane, 64)
        poll.ask()
        assert read_answer(poll)[0] == "placed"
        done = poll.finish(worktree=work.root, output=output)
    finally:
        poll.close()
        held.stdin.close()

    assert done.exit_code == 0 and done.check_lock == 2


#: A far run's command: prints, as JSON, the holder record of the far check lock's place
#: 2, which the run holds while place 1 is held.
HOLDER_TWO = (
    "import json, pathlib, sys\n"
    "from moxi_rounds import check_line\n"
    "print(json.dumps(check_line.holder(check_line.slot_path(pathlib.Path(sys.argv[1]), 2))))\n")

WHAT_IT_IS = {"pick": ["a", "b"], "pick_folder": "packages/{name}", "workers": 2}


def hold_first(lane: Lane, held, **record) -> None:
    """Write the holder record of the far place 1 that `held` holds."""
    identity = proc.identity(held.pid)
    check_line.write_holder(lane.lock, {
        "pid": held.pid, "created": identity.started, write.ROUND: "p/held",
        "stage": "B1", "step": "check", "repo": "p", "check_lock": 1, "memory_mib": 64,
        **record})


def test_a_far_side_holds_the_requests_pick_and_workers_and_admits_by_its_workers(
        lane, work, tmp_path, holder):
    far_settings(lane, "[check_lock]\nat_once = 2\nneed_mib = 64\nworkers_max = 4\n")
    held = holder(lane.lock)
    hold_first(lane, held, workers=3)
    output = tmp_path / "check-1.log"
    poll = sending.PollSession("far", lane.table, {
        **request(work, [PY, "-c", HOLDER_TWO, str(lane.lock)]), "memory_mib": 64,
        **WHAT_IT_IS})
    try:
        poll.ask()
        kind, reason = read_answer(poll)
        assert kind == "busy" and reason.endswith("test workers 3 of 4 in use, yours 2")

        hold_first(lane, held, workers=2)
        poll.ask()
        assert read_answer(poll)[0] == "placed"
        done = poll.finish(worktree=work.root, output=output)
    finally:
        poll.close()
        held.stdin.close()

    assert done.exit_code == 0 and done.check_lock == 2
    found = json.loads(output.read_text().strip().splitlines()[-1])
    assert {key: found[key] for key in WHAT_IT_IS} == WHAT_IT_IS
    assert Path(found["tree_dir"]).parent == lane.trees


def far_peaks(lane: Lane, parts: dict) -> None:
    """Write the far side's package peaks for proj-a's check."""
    path = check_line.package_peaks_file(lane.lock, check_line.system_measure())
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"proj-a": {"check": parts}}), encoding="utf-8")


def test_a_far_side_admits_by_the_estimate_of_the_requests_pick(
        lane, work, tmp_path, holder):
    far_settings(lane, "[check_lock]\nat_once = 2\nneed_mib = 64\nby_package = true\n"
                       "peak_min_runs = 1\n")
    far_peaks(lane, {"": [64], "a": [1_000_000_000], "b": [64]})
    held = holder(lane.lock)
    hold_first(lane, held)
    output = tmp_path / "check-1.log"
    poll = sending.PollSession("far", lane.table, {
        **request(work, [PY, "-c", "print('ran')"]), "memory_mib": 64, **WHAT_IT_IS})
    try:
        poll.ask()
        kind, reason = read_answer(poll)
        assert kind == "busy" and "its pick's estimate 976562.5G" in reason

        far_peaks(lane, {"": [64], "a": [64], "b": [64]})
        poll.ask()
        assert read_answer(poll)[0] == "placed"
        done = poll.finish(worktree=work.root, output=output)
    finally:
        poll.close()
        held.stdin.close()

    assert done.exit_code == 0 and done.check_lock == 2


def test_a_waiting_far_run_s_ticket_carries_the_requests_pick_and_workers(
        lane, work, tmp_path, holder):
    held = holder(lane.lock)
    tickets: list[dict] = []

    def say(line: str) -> None:
        if not tickets:
            tickets.extend(dict(one.fields) for one in check_line.tickets(lane.lock))
            held.stdin.close()

    done = sending.send("far", lane.table, {
        **request(work, [PY, "-c", "print('ran')"]), "version": frames.VERSION,
        "poll": False, "wait": True, **WHAT_IT_IS},
        worktree=work.root, output=tmp_path / "check-1.log", say=say)

    assert done.exit_code == 0
    [ticket] = tickets
    assert {key: ticket[key] for key in WHAT_IT_IS} == WHAT_IT_IS
    assert ticket["from_host"] == serving.host_name()


def test_a_polling_far_side_names_its_run_tree_as_the_root_of_its_place(
        lane, work, tmp_path):
    output = tmp_path / "check-1.log"
    poll = sending.PollSession("far", lane.table, request(work, [PY, "-c", "pass"]))
    try:
        poll.ask()
        assert read_answer(poll)[0] == "placed"
        placed = check_line.holder(check_line.slot_path(lane.lock, 1))
        done = poll.finish(worktree=work.root, output=output)
    finally:
        poll.close()

    assert done.exit_code == 0
    assert placed is not None and placed["cwd"] == placed["tree_dir"]
    assert Path(placed["cwd"]).parent == lane.trees


def test_a_waiting_far_run_names_its_run_tree_as_the_root_of_its_ticket(
        lane, work, tmp_path, holder):
    held = holder(lane.lock)
    tickets: list[dict] = []

    def say(line: str) -> None:
        if not tickets:
            tickets.extend(dict(one.fields) for one in check_line.tickets(lane.lock))
            held.stdin.close()

    done = sending.send("far", lane.table, {
        **request(work, [PY, "-c", "pass"]), "version": frames.VERSION,
        "poll": False, "wait": True},
        worktree=work.root, output=tmp_path / "check-1.log", say=say)

    assert done.exit_code == 0
    [ticket] = tickets
    assert ticket["cwd"] == ticket["tree_dir"]
    assert Path(ticket["cwd"]).parent == lane.trees


def test_polling_names_a_held_shared_lock_and_releases_the_check_place(
        lane, work, tmp_path, holder):
    shared = tmp_path / "scheduled.lock"
    holder(shared)
    machine = {**lane.table, "shared_lock": str(shared)}
    poll = sending.PollSession("far", machine,
                               {**request(work, [PY, "-c", "print('ran')"]),
                                "shared_lock": str(shared)})
    try:
        poll.ask()
        kind, reason = read_answer(poll)
    finally:
        poll.close()

    assert kind == "busy" and "shared lock" in reason
    wait_for(lambda: check_line.holder(lane.lock) is None, timeout=PROC_WAIT_S)


def test_an_ordinary_no_wait_send_allocates_no_output_while_busy(
        lane, work, tmp_path, holder):
    holder(lane.lock)
    output = tmp_path / "check-1.log"
    ordinary = {**request(work, [PY, "-c", "print('never')"]),
                "version": 1, "wait": False}
    ordinary.pop("poll")

    with pytest.raises(sending.Busy):
        sending.send("far", lane.table, ordinary, worktree=work.root, output=output)

    assert not output.exists()


def test_no_wait_does_not_bypass_an_earlier_eligible_ticket(
        build, lanes, holder):
    path, _tree, _made = build
    lanes.configure()
    local = holder(checking.lock_file())
    earlier = check_line.take(checking.lock_file(), {
        **check_line.me(), write.ROUND: "proj-a/earlier", "stage": "B1", "step": "check",
        "repo": "proj-a", "lanes": ["far"]})

    with pytest.raises(Refused) as caught:
        checking.check(ROUND, "B1", by="coder", wait=False)
    local.stdin.close()
    check_line.leave(checking.lock_file(), earlier)

    assert "earlier eligible check" in caught.value.unmet[0].reason
    assert ran(path) == []
    assert lanes.lane.relayed() == []


def test_no_wait_passes_not_ready_and_runs_on_the_second_lane(
        build, write_config, tmp_path, fenced, holder):
    path, _tree, _made = build
    lanes = Lanes(write_config, tmp_path)
    second = Lane(tmp_path / "second", grace_s=checking.GRACE_S)
    failed = shlex.join([PY, "-c", "print('not ready'); raise SystemExit(2)"])
    two_lane_config(write_config, lanes, second, first_preflight=failed)
    local = holder(checking.lock_file())

    done = checking.check(ROUND, "B1", by="coder", wait=False)
    local.stdin.close()

    [event] = ran(path)
    assert done.lane == "second" and event["lane"] == "second"
    logs = list(done.output.parent.glob("check-*.log"))
    assert logs == [done.output]


def test_a_plain_wait_restores_after_not_ready_and_keeps_trying_the_second_lane(
        build, write_config, tmp_path, fenced, holder, monkeypatch):
    path, _tree, _made = build
    lanes = Lanes(write_config, tmp_path)
    second = Lane(tmp_path / "second", grace_s=checking.GRACE_S)
    failed = shlex.join([PY, "-c", "print('not ready'); raise SystemExit(2)"])
    two_lane_config(write_config, lanes, second, first_preflight=failed)
    local = holder(checking.lock_file())
    second_busy = holder(second.lock)
    monkeypatch.setattr(checking, "LANE_POLL_S", 0.1)

    import threading
    threading.Timer(0.5, second_busy.stdin.close).start()
    done = checking.check(ROUND, "B1", by="coder")
    local.stdin.close()

    [event] = ran(path)
    assert done.lane == "second" and event["lane"] == "second"
    assert check_line.away_tickets(checking.lock_file()) == []
    assert list(done.output.parent.glob("check-*.log")) == [done.output]
    assert len(lanes.lane.relayed()) == 1 and len(second.relayed()) >= 1


def test_competing_placements_send_one_bundle(
        build, write_config, tmp_path, fenced, holder, monkeypatch):
    path, _tree, _made = build
    lanes = Lanes(write_config, tmp_path)
    second = Lane(tmp_path / "second", grace_s=checking.GRACE_S)
    two_lane_config(write_config, lanes, second)
    local = holder(checking.lock_file())
    opened = []
    finished = []
    poll_session = sending.PollSession

    class CountedPollSession(poll_session):
        def __init__(self, lane_name, *args, **kwargs):
            opened.append(lane_name)
            super().__init__(lane_name, *args, **kwargs)

        def finish(self, **kwargs):
            finished.append(self.name)
            return super().finish(**kwargs)

    monkeypatch.setattr(sending, "PollSession", CountedPollSession)

    done = checking.check(ROUND, "B1", by="coder")
    local.stdin.close()

    assert done.lane in {"first", "second"}
    assert opened == ["first", "second"]
    assert finished == [done.lane]
    assert len(ran(path)) == 1


def test_away_records_are_placed_not_waiting_to_each_reader(fenced):
    lock_path = checking.lock_file()
    path = check_line.take(lock_path, {
        **check_line.me(), write.ROUND: "p/r", "stage": "B1", "step": "check",
        "repo": "p", "lanes": ["far"]})
    assert check_line.own_lanes(lock_path, path) == ("far",)
    away = check_line.place_away(lock_path, path, "far")
    assert away is not None

    row = doctor._check_lock()
    probe = serving._lock_line(lock_path, 1)

    assert "0 waiting; 1 placed away: p/r B1 on far" in row.detail
    assert "stopped or suspended" not in (row.detail + (row.fix or ""))
    assert probe["waiting"] == 0
    assert probe["placed_away"][0]["accepted_lane"] == "far"


def test_memory_words_ignore_an_away_record(
        fenced, write_config, holder, monkeypatch):
    write_config("[check_lock]\nat_once = 2\nneed_mib = 2000\n")
    held = holder(checking.lock_file())
    identity = proc.identity(held.pid)
    check_line.write_holder(checking.lock_file(), {
        "pid": held.pid, "created": identity.started, write.ROUND: "p/held",
        "stage": "B1", "step": "check", "repo": "p", "check_lock": 1,
        "memory_mib": 1000})
    path = check_line.take(checking.lock_file(), {
        **check_line.me(), write.ROUND: "p/away", "stage": "B1", "step": "check",
        "repo": "p", "memory_mib": 9000, "lanes": ["far"]})
    assert check_line.own_lanes(checking.lock_file(), path) == ("far",)
    assert check_line.place_away(checking.lock_file(), path, "far") is not None
    monkeypatch.setattr(check_line, "available_mib", lambda: 100)

    assert "first in line waits for memory" not in doctor._check_lock().detail

    check_line.take(checking.lock_file(), {
        **check_line.me(), write.ROUND: "p/active", "stage": "B1", "step": "check",
        "repo": "p", "memory_mib": 1000})
    assert "the first in line waits for memory" in doctor._check_lock().detail


@pytest.mark.parametrize("failure", ["output", "request"])
def test_preparation_errors_after_placement_remove_the_away_record_and_close_the_lane(
        failure, build, lanes, holder, monkeypatch):
    lanes.configure()
    local = holder(checking.lock_file())
    if failure == "output":
        monkeypatch.setattr(checking, "_output_file", lambda *_args: (_ for _ in ()).throw(
            KeyboardInterrupt()))
    else:
        # The lane's words are filled once for the poll's request, then again once the
        # lane has placed the run.
        real_argv = checking._lane_argv
        calls = [0]

        def argv_again(*args, **kwargs):
            calls[0] += 1
            if calls[0] == 2:
                raise KeyboardInterrupt
            return real_argv(*args, **kwargs)

        monkeypatch.setattr(checking, "_lane_argv", argv_again)

    with pytest.raises(KeyboardInterrupt):
        checking.check(ROUND, "B1", by="coder")
    local.stdin.close()

    wait_for(lambda: check_line.holder(lanes.lane.lock) is None, timeout=PROC_WAIT_S)
    assert check_line.away_tickets(checking.lock_file()) == []
    assert check_line.tickets(checking.lock_file()) == []


def test_a_plain_coordinated_wait_says_memory_and_the_place_it_got(
        build, lanes, holder, monkeypatch):
    path, _tree, _made = build
    lanes.configure(check=", memory_mib = 1024")
    held = holder(checking.lock_file())
    identity = proc.identity(held.pid)
    check_line.write_holder(checking.lock_file(), {
        "pid": held.pid, "created": identity.started, write.ROUND: "p/held",
        "stage": "B1", "step": "check", "repo": "p", "check_lock": 1,
        "memory_mib": 1024})
    far = holder(lanes.lane.lock)
    available = [100]
    monkeypatch.setattr(check_line, "available_mib", lambda: available[0])
    settings = lanes.write_config
    settings(
        "[check_lock]\nat_once = 2\nneed_mib = 2048\n"
        + Path(checking.paths.LAYOUT.config_file()).read_text())
    said: list[str] = []

    def say(line: str) -> None:
        said.append(line)
        if "waiting for memory" in line:
            available[0] = 4096

    done = checking.check(ROUND, "B1", by="coder", say=say)
    held.stdin.close()
    far.stdin.close()

    assert done.lane is None and ran(path)[0]["check_lock"] == 2
    assert any("waiting for memory" in line for line in said)
    assert any(line.startswith("got check lock 2 of 2 after ") for line in said)


def test_a_coordinated_wait_says_its_line_again_when_its_estimate_changes(
        build, lanes, holder, monkeypatch):
    path, _tree, _made = build
    pick = shlex.join([PY, "-c", "print('{\"packages\": [\"a\"]}')"])
    lanes.configure(project='land = "queue"', scoped=True,
                    check=f", memory_mib = 1024, pick = {{ command = {json.dumps(pick)} }}")
    held = holder(checking.lock_file())
    identity = proc.identity(held.pid)
    check_line.write_holder(checking.lock_file(), {
        "pid": held.pid, "created": identity.started, write.ROUND: "p/held",
        "stage": "B1", "step": "check", "repo": "p", "check_lock": 1,
        "memory_mib": 1024})
    far = holder(lanes.lane.lock)
    peaks = check_line.package_peaks_file(checking.lock_file(), check_line.system_measure())

    def estimate(mib: int) -> None:
        peaks.write_text(json.dumps({"proj-a": {"check": {"": [64], "a": [mib]}}}),
                         encoding="utf-8")

    estimate(2048)
    available = [100]
    monkeypatch.setattr(check_line, "available_mib", lambda: available[0])
    monkeypatch.setattr(checking, "LANE_POLL_S", 0.1)
    lanes.write_config(
        "[check_lock]\nat_once = 2\nneed_mib = 2048\nby_package = true\n"
        "peak_min_runs = 1\n" + Path(checking.paths.LAYOUT.config_file()).read_text())
    said: list[str] = []

    def free() -> None:
        available[0] = 8192

    def say(line: str) -> None:
        said.append(line)
        if "its pick's estimate 2.0G" in line:
            estimate(3072)
            # Freed in any case, so a wait that never says its new estimate ends.
            threading.Timer(3.0, free).start()
        elif "its pick's estimate 3.0G" in line:
            free()

    done = checking.check(ROUND, "B1", by="coder", say=say)
    held.stdin.close()
    far.stdin.close()

    memory = [line for line in said if "waiting for memory" in line]
    assert [("2.0G" in line, "3.0G" in line) for line in memory] == [
        (True, False), (False, True)]
    assert done.lane is None and ran(path)[0]["check_lock"] == 2


def test_poll_and_reconnect_constants_are_internal_and_distinct():
    assert checking.LANE_POLL_S == 5.0
    assert checking.LANE_RECONNECT_S == 30.0
    assert check_line.LINE_POLL_S < checking.LANE_POLL_S < checking.LANE_RECONNECT_S


def coordinator_clock(monkeypatch, tmp_path, *, fail_first: bool) -> tuple[list, list]:
    """Run the plain coordinator against a fake monotonic clock until 30.5 seconds."""
    clock = [0.0]
    made: list[float] = []
    asked: list[float] = []

    class Poll:
        def __init__(self, _name, _machine, _request, *, say=None):
            self.number = len(made)
            made.append(clock[0])
            self.answer_by = None
            self.lane = {"host": "far-test"}

        def ask(self, now=None):
            asked.append(now)
            self.answer_by = now + 1.0

        def read(self, _until):
            self.answer_by = None
            if fail_first and self.number == 0:
                raise sending.Unreachable("far", "lane far ended", "fix it")
            return "busy", "held"

        def close(self):
            pass

    ticket = tmp_path / "ticket.json"
    stop_at = 30.5 if fail_first else 10.5
    result = (0, 0.0, tmp_path / "out", object())
    monkeypatch.setattr(checking, "_monotonic", lambda: clock[0])
    monkeypatch.setattr(checking, "_sleep", lambda wait_s: clock.__setitem__(
        0, clock[0] + wait_s))
    monkeypatch.setattr(sending, "PollSession", Poll)
    monkeypatch.setattr(checking, "_lane_request", lambda *_args, **_kwargs: (
        {}, [], {"host": "far-test", "connect_timeout_s": 1}))
    monkeypatch.setattr(checking, "_local_coordinated", lambda *_args, **_kwargs: (
        result if clock[0] >= stop_at else None))
    monkeypatch.setattr(check_line, "take", lambda *_args: ticket)
    monkeypatch.setattr(check_line, "own_lanes", lambda *_args, **_kwargs: ("far",))
    monkeypatch.setattr(check_line, "tickets", lambda *_args: [])
    monkeypatch.setattr(check_line, "lane_owners", lambda *_args: {})
    monkeypatch.setattr(check_line, "_shared_state", lambda *_args: ())
    monkeypatch.setattr(check_line, "ticket_at", lambda *_args: None)
    monkeypatch.setattr(check_line, "release_lanes", lambda *_args: True)
    monkeypatch.setattr(check_line, "leave", lambda *_args: None)
    found = checking._Look(unmet=[], worktree=tmp_path, scratch=tmp_path, argv=[],
                           timeout_s=1.0, lanes=("far",))
    held = checking._Held(name="p/r", step="check")

    with ExitStack() as keep:
        assert checking._coordinated_choose(
            found, "fix", held=held, keep=keep, settings={}, initial_why=[],
            one_cycle=False) == result
    return made, asked


def test_fake_time_sends_one_try_per_five_seconds_on_one_owned_session(
        monkeypatch, tmp_path):
    made, asked = coordinator_clock(monkeypatch, tmp_path, fail_first=False)

    assert made == [0.0]
    assert asked == [0.0, 5.0, 10.0]


def test_fake_time_reconnects_an_owned_lane_after_thirty_seconds(
        monkeypatch, tmp_path):
    made, asked = coordinator_clock(monkeypatch, tmp_path, fail_first=True)

    assert made == [0.0, 30.0]
    assert asked == [0.0, 30.0]


def test_a_plain_wait_gives_its_alert_each_unreachable_lane_at_each_poll(
        monkeypatch, tmp_path):
    """Only an unreachable lane is named; it drops out once it answers busy or placed."""
    clock = [0.0]
    reads = {"far": ["unreachable", "busy"],
             "near": ["not ready", "unreachable", "placed"]}

    class Poll:
        def __init__(self, name, _machine, _request, *, say=None):
            self.name = name
            self.answer_by = None
            self.lane = {"host": f"{name}-test"}

        def ask(self, now=None):
            self.answer_by = now + 1.0

        def read(self, _until):
            self.answer_by = None
            if not reads[self.name]:
                return None
            answer = reads[self.name].pop(0)
            if answer == "unreachable":
                raise sending.Unreachable(self.name, f"lane {self.name} ended", "fix")
            if answer == "not ready":
                raise sending.NotReady(self.name, f"lane {self.name} not ready", "fix")
            return answer, "held"

        def close(self):
            pass

    ticket = tmp_path / "ticket.json"
    result = (0, 0.0, tmp_path / "out", object())
    polled: list[tuple[float, Path, dict]] = []
    monkeypatch.setattr(checking, "_monotonic", lambda: clock[0])
    monkeypatch.setattr(checking, "_sleep", lambda wait_s: clock.__setitem__(
        0, clock[0] + wait_s))
    monkeypatch.setattr(sending, "PollSession", Poll)
    monkeypatch.setattr(checking, "_lane_request", lambda *_args, **_kwargs: (
        {}, [], {"host": "far-test", "connect_timeout_s": 1}))
    monkeypatch.setattr(checking, "_local_coordinated", lambda *_args, **_kwargs: (
        result if clock[0] >= 61.0 else None))
    monkeypatch.setattr(check_line, "take", lambda *_args: ticket)
    monkeypatch.setattr(check_line, "own_lanes",
                        lambda *_args, **_kwargs: ("far", "near"))
    monkeypatch.setattr(check_line, "place_away", lambda *_args: None)
    monkeypatch.setattr(check_line, "tickets", lambda *_args: [])
    monkeypatch.setattr(check_line, "lane_owners", lambda *_args: {})
    monkeypatch.setattr(check_line, "_shared_state", lambda *_args: ())
    monkeypatch.setattr(check_line, "ticket_at", lambda *_args: None)
    monkeypatch.setattr(check_line, "release_lanes", lambda *_args: True)
    monkeypatch.setattr(check_line, "leave", lambda *_args: None)
    found = checking._Look(unmet=[], worktree=tmp_path, scratch=tmp_path, argv=[],
                           timeout_s=1.0, lanes=("far", "near"))
    held = checking._Held(name="p/r", step="check", on_poll=lambda at, lanes: (
        polled.append((clock[0], at, dict(lanes)))))

    with ExitStack() as keep:
        assert checking._coordinated_choose(
            found, "fix", held=held, keep=keep, settings={}, initial_why=[],
            one_cycle=False) == result
    at = {when: lanes for when, _ticket, lanes in polled}
    assert {one for _when, one, _lanes in polled} == {ticket}
    assert [when for when, _ticket, _lanes in polled] == [n / 2 for n in range(122)]
    assert at[0.0] == at[29.5] == {"far": "lane far ended"}
    assert at[30.0] == at[59.5] == {"near": "lane near ended"}
    assert at[60.0] == at[60.5] == {}


def test_only_polling_uses_request_version_two():
    assert serving._version_words({"version": frames.VERSION}) is None
    assert serving._version_words({"version": frames.POLL_VERSION, "poll": True}) is None
    assert "ordinary traffic" in serving._version_words({"version": frames.POLL_VERSION})
    assert "polling" in serving._version_words({"version": frames.VERSION, "poll": True})


def test_an_old_far_side_refuses_the_version_two_polling_request():
    class OldSide:
        def next(self, _deadline):
            return frames.REFUSED, json.dumps({
                "reason": f"this side speaks version {frames.VERSION}"}).encode()

    poll = object.__new__(sending.PollSession)
    poll.name = "far"
    poll.lane = {"host": "old-test"}
    poll.answer_by = 100.0
    poll.placed = None
    poll.session = OldSide()

    with pytest.raises(sending.Unreachable, match="refused polling.*speaks version"):
        poll.read(100.0)


def test_an_unanswered_try_never_delays_the_local_tick(monkeypatch):
    class NoFrame:
        deadline = None

        def next(self, deadline, tick=None):
            self.deadline = deadline
            raise sending._Late()

    poll = object.__new__(sending.PollSession)
    poll.name = "far"
    poll.lane = {"host": "far-test"}
    poll.answer_by = 170.0
    poll.placed = None
    poll.session = NoFrame()
    monkeypatch.setattr(sending.time, "monotonic", lambda: 100.0)

    assert poll.read(100.5) is None
    assert poll.session.deadline == 100.5


def test_polling_session_close_only_closes_the_lifeline():
    calls = []

    class Session:
        def close_now(self):
            calls.append("close")

        def end(self, _wait_s):
            raise AssertionError("the coordinator waited for the lane")

    poll = object.__new__(sending.PollSession)
    poll._closed = False
    poll.session = Session()

    poll.close()
    poll.close()

    assert calls == ["close"]


def test_polling_session_diagnoses_an_ended_lane_after_a_short_exit_wait():
    class Popen:
        waits = []

        def wait(self, timeout):
            self.waits.append(timeout)
            raise subprocess.TimeoutExpired("ssh", timeout)

    class Session:
        popen = Popen()

        def close_stdin(self):
            pass

        def next(self, _deadline):
            return None

        def stderr_words(self):
            return ""

    poll = object.__new__(sending.PollSession)
    poll.name = "far"
    poll.lane = {"host": "far-test", "moxi": "moxi"}
    poll.answer_by = 100.0
    poll.placed = None
    poll.session = Session()

    with pytest.raises(sending.Unreachable, match="failed to start"):
        poll.read(100.0)

    assert poll.session.popen.waits == [sending._EXIT_WAIT_S]


def test_missing_refs_ends_lost_at_the_try_answer_deadline(tmp_path):
    class Session:
        deadlines = []

        def next(self, deadline, tick=None):
            self.deadlines.append(deadline)
            raise sending._Late()

        def end(self, _wait_s):
            return 0

        def left_output(self):
            return b""

    poll = object.__new__(sending.PollSession)
    poll.name = "far"
    poll.lane = {"host": "far-test"}
    poll.request = {"timeout_s": 60, "preflight": []}
    poll.answer_by = 321.0
    poll.placed = {"check_lock": 1}
    poll.say = lambda _line: None
    poll.session = Session()
    output = tmp_path / "check-1.log"

    with pytest.raises(sending.Lost, match="no refs came"):
        poll.finish(worktree=tmp_path, output=output)

    assert poll.session.deadlines == [321.0]
    assert not output.exists()


def test_a_failed_bundle_allocates_no_output(tmp_path, monkeypatch):
    class Session:
        def next(self, _deadline, tick=None):
            return frames.REFS, json.dumps({"refs": []}).encode()

        def end(self, _wait_s):
            return 0

        def left_output(self):
            return b""

    poll = object.__new__(sending.PollSession)
    poll.name = "far"
    poll.lane = {"host": "far-test"}
    poll.request = {"timeout_s": 60, "preflight": [], "branch": "work"}
    poll.answer_by = 321.0
    poll.placed = {"check_lock": 1}
    poll.say = lambda _line: None
    poll.session = Session()
    output = tmp_path / "check-1.log"
    monkeypatch.setattr(sending, "bundle_of", lambda *_args: (_ for _ in ()).throw(
        RoundsError("the bundle failed", "fix it")))

    with pytest.raises(RoundsError, match="bundle failed"):
        poll.finish(worktree=tmp_path, output=output)

    assert not output.exists()


def test_refused_after_started_does_not_become_a_no_run_answer(tmp_path):
    class Session:
        answers = iter((
            (frames.STARTED, json.dumps({"argv": ["check"]}).encode()),
            (frames.REFUSED, json.dumps({"reason": "the command could not start",
                                        "fix": "fix it"}).encode()),
        ))

        def next(self, _deadline, tick=None):
            return next(self.answers)

        def stderr_words(self):
            return ""

    exchange = sending._Exchange(
        Session(), "far", {"host": "far-test"}, {"timeout_s": 60},
        sending._Log(tmp_path / "check-1.log"), lambda _line: None)

    with pytest.raises(RoundsError, match="could not start") as caught:
        exchange.result(321.0)

    assert not isinstance(caught.value, sending.NotReady)


def test_a_malformed_frame_before_started_is_lost(tmp_path):
    class Session:
        def next(self, _deadline, tick=None):
            raise frames.FrameError("bad header")

        def stderr_words(self):
            return ""

    exchange = sending._Exchange(
        Session(), "far", {"host": "far-test"}, {"timeout_s": 60},
        sending._Log(tmp_path / "check-1.log"), lambda _line: None)

    with pytest.raises(sending.Lost, match="frames can't be read"):
        exchange.result(321.0)


def test_the_preparation_deadline_ends_lost(tmp_path):
    class NoFrame:
        deadline = None

        def next(self, deadline, tick=None):
            self.deadline = deadline
            raise sending._Late()

        def end(self, wait_s):
            return 0

        def stderr_words(self):
            return ""

    session = NoFrame()
    exchange = sending._Exchange(
        session, "far", {"host": "far-test"}, {"timeout_s": 60},
        sending._Log(tmp_path / "check-1.log"), lambda _line: None)

    with pytest.raises(sending.Lost, match="preparation bound"):
        exchange.result(321.0)

    assert session.deadline == 321.0
