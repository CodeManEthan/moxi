"""Automatic polling through the stand-in lane transport, including freed lanes,
no-wait sequencing, fairness, output allocation and away-record readers."""

from __future__ import annotations

import json
import shlex
import time
from pathlib import Path

import pytest
from moxi_dev.testing import PROC_WAIT_S
from test_check import PY, ROUND, build, ran, repo  # noqa: F401 -- fixtures
from test_lane_check import Lanes, lanes  # noqa: F401 -- fixture
from test_lane_send import Lane, lane, work  # noqa: F401 -- fixtures

from moxi_rounds import check_line, checking, doctor, frames, sending, serving, write
from moxi_rounds.errors import Refused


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


def machine_table(lane: Lane, host: str) -> str:
    return (f"host = {json.dumps(host)}\n"
            f"ssh = {json.dumps(lane.table['ssh'])}\n")


def two_lane_config(write_config, lanes: Lanes, second: Lane, *, first_preflight=""):
    command = shlex.join([*lanes.words, "lane", "{root}", "{tip}"])
    preflight = ("" if not first_preflight else
                 f"preflight = [{json.dumps(first_preflight)}]\n")
    write_config(
        f"[lanes.first]\n{machine_table(lanes.lane, 'first-test')}"
        f"[lanes.second]\n{machine_table(second, 'second-test')}"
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


def test_competing_placements_send_one_bundle(
        build, write_config, tmp_path, fenced, holder):
    path, _tree, _made = build
    lanes = Lanes(write_config, tmp_path)
    second = Lane(tmp_path / "second", grace_s=checking.GRACE_S)
    two_lane_config(write_config, lanes, second)
    local = holder(checking.lock_file())

    done = checking.check(ROUND, "B1", by="coder")
    local.stdin.close()

    assert done.lane in {"first", "second"}
    records = [*lanes.lane.relayed(), *second.relayed()]
    assert len(records) == 2
    sizes = sorted(one["bytes"] for one in records)
    assert sizes[1] > sizes[0]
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


def test_poll_and_reconnect_constants_are_internal_and_distinct():
    assert checking.LANE_POLL_S == 5.0
    assert checking.LANE_RECONNECT_S == 30.0
    assert check_line.LINE_POLL_S < checking.LANE_POLL_S < checking.LANE_RECONNECT_S


def test_only_polling_uses_request_version_two():
    assert serving._version_words({"version": frames.VERSION}) is None
    assert serving._version_words({"version": frames.POLL_VERSION, "poll": True}) is None
    assert "ordinary traffic" in serving._version_words({"version": frames.POLL_VERSION})
    assert "polling" in serving._version_words({"version": frames.VERSION, "poll": True})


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
