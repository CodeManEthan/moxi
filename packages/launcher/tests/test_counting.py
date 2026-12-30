"""The queue's command count (`counting`): its counts, the three writes of interface 8
and their answers, the swap, the asking process's descent from its run's root, the
tick's sweep of dead marks, the marks kept through whole-settings writes, the races
between writes that raise a count, and the words `queue list` and `queue show` print."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import textwrap
import time
import uuid

import pytest
from moxi import exit as codes
from moxi import proc
from moxi_dev.testing import PROC_WAIT_S

from moxi_launcher import counting, queue, queue_store, store, tick
from moxi_launcher.queue_store import COUNT_APART, COUNT_WAIT

#: How many times each race runs.
RACE_REPEATS = 200


def caps_of(commands: int = 1, run_waits: int = 0, watchers: int = 0) -> dict:
    return {"queue.enabled": True, "queue.commands_max": commands,
            "queue.run_waits_max": run_waits, "queue.watchers_max": watchers}


def me() -> tuple[int, float]:
    found = proc.identity(os.getpid())
    assert found is not None
    return found.pid, found.started


@pytest.fixture
def conn():
    queue_conn = store.connect()
    try:
        yield queue_conn
    finally:
        queue_conn.close()


@pytest.fixture
def sleeper():
    """A live process that is no ancestor of this one, ended at the test's end."""
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
    try:
        found = None
        deadline = time.monotonic() + PROC_WAIT_S
        while found is None and time.monotonic() < deadline:
            found = proc.identity(child.pid)
        assert found is not None
        yield found
    finally:
        child.kill()
        child.wait(timeout=PROC_WAIT_S)


def mark(owner: tuple[int, float], *, counted: bool = False, since: str | None = None,
         wants_in_since: str | None = None) -> dict:
    found = {"waits_on": "the check lock", "counted": counted,
             "since": since or store.now(), "pid": owner[0], "created": owner[1]}
    if wants_in_since:
        found["wants_in_since"] = wants_in_since
    return found


def waiting_job(conn, name: str, *, watcher: bool = False, one_per: str | None = "repo",
                cwd: str = "/work/here") -> queue_store.Job:
    settings: dict = {"command": True, "argv": ["sleep", "60"], "harness": ["command"],
                      "target": "headless", "cwd": cwd}
    if one_per:
        settings["one_per"] = one_per
    if watcher:
        settings[counting.WATCHER] = True
    return queue_store.add(conn, job_id=name, by="test", work="command",
                           harness="command", chain=name, notify=None, cwd=cwd,
                           brief="", settings=settings)


def running_job(conn, name: str, *, root: tuple[int, float] | None = None,
                watcher: bool = False, apart: bool = False,
                count_wait: dict | None = None) -> queue_store.Job:
    """A command job running, its launch row's process `root` (this one by default)."""
    job = waiting_job(conn, name, watcher=watcher)
    request_id = str(uuid.uuid4())
    root_pid, root_started = root or me()
    store.insert(conn, request_id=request_id, by="test", harness="command",
                 target="headless", cwd=job.cwd, values={}, argv=["sleep", "60"], env={},
                 posture="")
    store.set_facts(conn, request_id, pid=root_pid, pid_started=root_started)
    found = queue_store.update(
        conn, job.seq, state="running", request_id=request_id, entry="command",
        runs=[{"n": 1, "request_id": request_id, "entry": "command",
               "harness": "command"}],
        counting={COUNT_APART: apart, COUNT_WAIT: count_wait})
    assert found is not None
    return found


def reread(conn, job: queue_store.Job) -> queue_store.Job:
    found = queue_store.get(conn, job.seq)
    assert found is not None
    return found


def kinds(conn, job: queue_store.Job) -> list[str]:
    return [event.kind for event in queue_store.events(conn, job.seq)]


def leave(job, settings, owner=None, waits_on="the check lock"):
    pid, created = owner or me()
    return counting.leave_count(job.request_id, pid=pid, created=created,
                                waits_on=waits_on, settings=settings)


def rejoin(job, settings, owner=None, *, holding=True):
    pid, created = owner or me()
    return counting.rejoin_count(job.request_id, pid=pid, created=created, holding=holding,
                                 settings=settings)


def end(job, settings, owner=None):
    pid, created = owner or me()
    return counting.end_count_wait(job.request_id, pid=pid, created=created,
                                   settings=settings)


def found_counts(conn, settings) -> counting.Counts:
    return counting.counts(conn, counting.caps(settings))


# -- the count -----------------------------------------------------------------------------


def test_the_counts_and_their_json(conn, sleeper):
    gone = subprocess.Popen([sys.executable, "-c", "pass"])
    gone_id = proc.identity(gone.pid)
    gone.wait(timeout=PROC_WAIT_S)
    owner = (sleeper.pid, sleeper.started)
    running_job(conn, "plain")
    running_job(conn, "out", count_wait=mark(owner))
    running_job(conn, "wants", count_wait=mark(owner, wants_in_since=store.now()))
    running_job(conn, "counted", count_wait=mark(owner, counted=True))
    running_job(conn, "apart", watcher=True, apart=True)
    running_job(conn, "dead", count_wait=mark((gone.pid, gone_id.started if gone_id
                                                else 1.0)))
    found = found_counts(conn, caps_of(commands=8, run_waits=4, watchers=2))
    assert found.as_json() == {"in_count": 3, "commands_max": 8, "counted_waiting": 1,
                               "out": 2, "run_waits_max": 4, "wanting_in": 1,
                               "watchers": 1, "watchers_max": 2}
    assert counting.header(found) == ("3 of 8 in the command count (1 waiting), 2 of 4 "
                                      "waiting runs outside it, 1 of 2 watchers")


def test_with_both_caps_at_0_the_writes_write_nothing_and_say_nothing(conn):
    job = running_job(conn, "check")
    settings = caps_of(commands=4)
    before = reread(conn, job)
    events = kinds(conn, job)
    assert leave(job, settings).outcome == counting.OFF
    assert leave(job, settings).words == ""
    answer = rejoin(job, settings)
    assert (answer.outcome, answer.words) == (counting.REJOINED, "")
    answer = end(job, settings)
    assert (answer.outcome, answer.words) == (counting.ENDED, "")
    after = reread(conn, job)
    assert after.settings == before.settings and after.updated_at == before.updated_at
    assert kinds(conn, job) == events


def test_leave_count_goes_out_below_the_cap_and_stays_counted_at_it(conn):
    settings = caps_of(commands=4, run_waits=1)
    first, second = running_job(conn, "first"), running_job(conn, "second")
    answer = leave(first, settings)
    assert answer.outcome == counting.OUT
    assert answer.words == ("waits for the check lock outside the queue's command count "
                            "(1 of 1 waiting runs)")
    assert kinds(conn, first)[-1] == "left-count"
    assert leave(first, settings).outcome == counting.OUT  # its own mark: as it stands
    answer = leave(second, settings)
    assert answer.outcome == counting.COUNTED
    assert "full (1 of 1)" in answer.words
    assert reread(conn, second).settings[COUNT_WAIT]["counted"] is True
    assert kinds(conn, second)[-1] == "stayed-counted"
    assert answer.counts is not None and answer.counts.counted_waiting == 1


def test_a_watcher_counted_apart_answers_watcher_and_rejoins_with_no_words(conn):
    settings = caps_of(commands=1, run_waits=1, watchers=1)
    job = running_job(conn, "watch", watcher=True, apart=True)
    assert leave(job, settings).outcome == counting.WATCHER_OUTCOME
    assert (rejoin(job, settings).outcome, rejoin(job, settings).words) == (
        counting.REJOINED, "")
    assert COUNT_WAIT not in reread(conn, job).settings


def test_a_rejoin_below_the_cap_removes_the_mark(conn):
    settings = caps_of(commands=2, run_waits=1)
    job = running_job(conn, "check")
    leave(job, settings)
    answer = rejoin(job, settings)
    assert answer.outcome == counting.REJOINED
    assert answer.words.startswith("rejoined the queue's command count after ")
    assert COUNT_WAIT not in reread(conn, job).settings
    assert kinds(conn, job)[-1] == "rejoined-count"


def test_a_counted_mark_rejoins_at_once(conn):
    settings = caps_of(commands=1, run_waits=1)
    running_job(conn, "other", count_wait=mark(me()))
    job = running_job(conn, "check")
    assert leave(job, settings).outcome == counting.COUNTED
    answer = rejoin(job, settings)
    assert answer.outcome == counting.REJOINED and "throughout" in answer.words
    assert COUNT_WAIT not in reread(conn, job).settings


def test_the_swap_breaks_the_deadlock_of_a_holder_and_a_counted_wait(conn, sleeper):
    # at_once 1, commands_max 1, run_waits_max 1: A is out of the count and holds the
    # place; B is counted waiting behind it in the line and holds the count.
    settings = caps_of(commands=1, run_waits=1)
    holder = running_job(conn, "a", count_wait=mark(me()))
    behind = running_job(conn, "b", count_wait=mark((sleeper.pid, sleeper.started),
                                                     counted=True))
    before = found_counts(conn, settings)
    assert (before.in_count, before.out, before.full) == (1, 1, True)
    answer = rejoin(holder, settings)
    assert answer.outcome == counting.REJOINED and "in place of b" in answer.words
    assert COUNT_WAIT not in reread(conn, holder).settings
    assert reread(conn, behind).settings[COUNT_WAIT]["counted"] is False
    events = queue_store.events(conn, behind.seq)
    assert events[-1].kind == "left-count" and events[-1].detail["swapped_with"] == "a"
    after = found_counts(conn, settings)
    assert (after.in_count, after.out) == (before.in_count, before.out)


def test_a_holder_refused_wants_in_and_new_starts_wait_behind_it(conn):
    settings = caps_of(commands=1, run_waits=1)
    running_job(conn, "busy")
    holder = running_job(conn, "check", count_wait=mark(me()))
    answer = rejoin(holder, settings)
    assert answer.outcome == counting.WAIT
    assert answer.words == ("has its place; waits to rejoin the queue's command count "
                            "(1 of 1 running)")
    assert reread(conn, holder).settings[COUNT_WAIT]["wants_in_since"]
    assert counting.decide_admit(counting.seats(conn), counting.caps(caps_of(
        commands=4, run_waits=1)), watcher=False) == (counting.COMMANDS_FULL, False)


def test_a_refused_lane_rejoin_writes_no_wants_in_and_removes_one(conn):
    settings = caps_of(commands=1, run_waits=1)
    running_job(conn, "busy")
    lane = running_job(conn, "lane", count_wait=mark(me()))
    assert rejoin(lane, settings, holding=False).outcome == counting.WAIT
    assert "wants_in_since" not in reread(conn, lane).settings[COUNT_WAIT]
    rejoin(lane, settings, holding=True)
    assert "wants_in_since" in reread(conn, lane).settings[COUNT_WAIT]
    assert rejoin(lane, settings, holding=False).outcome == counting.WAIT
    assert "wants_in_since" not in reread(conn, lane).settings[COUNT_WAIT]
    rejoin(lane, settings, holding=True)
    assert leave(lane, settings).outcome == counting.OUT  # back in the line: holds nothing
    assert "wants_in_since" not in reread(conn, lane).settings[COUNT_WAIT]


def test_a_second_asker_leaves_the_owners_mark_as_it_was(conn, sleeper):
    settings = caps_of(commands=4, run_waits=2)
    owner = (sleeper.pid, sleeper.started)
    job = running_job(conn, "two-checks", count_wait=mark(owner))
    before = reread(conn, job).settings[COUNT_WAIT]
    answer = leave(job, settings)
    assert answer.outcome == counting.COUNTED
    assert "another wait in this job holds the job's mark" in answer.words
    assert rejoin(job, settings).outcome == counting.REJOINED
    assert end(job, settings).outcome == counting.ENDED
    assert reread(conn, job).settings[COUNT_WAIT] == before


def test_end_count_wait_puts_a_job_back_past_the_count(conn):
    settings = caps_of(commands=1, run_waits=1)
    running_job(conn, "busy")
    job = running_job(conn, "check", count_wait=mark(me()))
    assert end(job, settings).outcome == counting.ENDED
    assert queue_store.events(conn, job.seq)[-1].detail["forced"] is True
    found = found_counts(conn, settings)
    assert (found.in_count, found.out) == (2, 0)
    assert counting.decide_admit(counting.seats(conn), counting.caps(settings),
                                 watcher=False)[0] == counting.COMMANDS_FULL


# -- the asking process --------------------------------------------------------------------


def test_a_grandchild_through_a_real_parent_is_taken(conn, tmp_path):
    job = running_job(conn, "check")
    asker = textwrap.dedent(f"""
        import json, os
        from moxi import proc
        from moxi_launcher import counting
        me = proc.identity(os.getpid())
        answer = counting.leave_count({job.request_id!r}, pid=me.pid, created=me.started,
                                      waits_on="the check lock",
                                      settings={caps_of(commands=4, run_waits=1)!r})
        print(json.dumps(answer.as_json()))
    """)
    middle = ("import subprocess, sys; "
              "sys.exit(subprocess.run([sys.executable, '-c', sys.argv[1]]).returncode)")
    done = subprocess.run([sys.executable, "-c", middle, asker], capture_output=True,
                          text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout)["outcome"] == counting.OUT


def test_an_unrelated_process_is_refused_not_queued(conn, sleeper):
    job = running_job(conn, "check", root=(sleeper.pid, sleeper.started))
    assert leave(job, caps_of(commands=4, run_waits=1)).outcome == counting.NOT_QUEUED
    assert COUNT_WAIT not in reread(conn, job).settings


def test_a_parent_read_as_started_after_its_child_is_refused(conn, monkeypatch):
    parent_pid = os.getppid()
    parent = proc.identity(parent_pid)
    assert parent is not None
    job = running_job(conn, "check", root=(parent.pid, parent.started))
    settings = caps_of(commands=4, run_waits=1)
    real = proc.identity
    mine = me()

    def later(pid: int):
        if pid == parent_pid:
            return proc.ProcId(pid, mine[1] + 3600.0)
        return real(pid)

    monkeypatch.setattr(proc, "identity", later)
    assert leave(job, settings).outcome == counting.NOT_QUEUED
    monkeypatch.setattr(proc, "identity", real)
    assert leave(job, settings).outcome == counting.OUT


def test_a_request_id_not_a_running_command_job_is_not_queued(conn):
    answer = counting.leave_count("no-such-request", pid=me()[0], created=me()[1],
                                  waits_on="x", settings=caps_of(run_waits=1))
    assert answer.outcome == counting.NOT_QUEUED


# -- dead marks and the sweep --------------------------------------------------------------


def test_a_mark_whose_process_ended_counts_as_none_and_the_sweep_removes_it(conn):
    gone = subprocess.Popen([sys.executable, "-c", "pass"])
    found = proc.identity(gone.pid)
    gone.wait(timeout=PROC_WAIT_S)
    job = running_job(conn, "check",
                      count_wait=mark((gone.pid, found.started if found else 1.0)))
    settings = caps_of(commands=4, run_waits=1)
    assert found_counts(conn, settings).out == 0
    lines = counting.sweep_marks(conn)
    assert lines == ["check: its waiting process ended; back in the command count"]
    assert COUNT_WAIT not in reread(conn, job).settings
    event = queue_store.events(conn, job.seq)[-1]
    assert event.kind == "rejoined-count"
    assert event.detail["why"] == "its waiting process ended"
    assert counting.sweep_marks(conn) == []


# -- whole-settings writes -----------------------------------------------------------------


def test_an_update_from_an_older_copy_keeps_the_mark_and_brings_none_back(conn):
    job = running_job(conn, "check")
    stale = reread(conn, job)
    leave(job, caps_of(commands=4, run_waits=1))
    queue_store.update(conn, job.seq, settings={**stale.settings, "note": 1})
    assert reread(conn, job).settings[COUNT_WAIT]["counted"] is False
    held = reread(conn, job)
    rejoin(job, caps_of(commands=4, run_waits=1))
    queue_store.update(conn, job.seq, settings={**held.settings, "note": 2})
    assert COUNT_WAIT not in reread(conn, job).settings
    assert reread(conn, job).settings[COUNT_APART] is False


def test_a_first_write_drops_a_stale_mark_and_sets_count_apart(conn):
    job = waiting_job(conn, "next")
    queue_store.update(conn, job.seq, counting={COUNT_WAIT: mark(me())})
    started = queue_store.update(
        conn, job.seq, expect=queue_store.PICKABLE, state="launching",
        request_id=str(uuid.uuid4()), entry="command", settings=job.settings,
        admit=counting.admit(counting.caps(caps_of(commands=4)), watcher=False))
    assert started is not None
    assert COUNT_WAIT not in started.settings and started.settings[COUNT_APART] is False


def test_again_copies_neither_mark(tmp_path, monkeypatch):
    monkeypatch.setattr(queue, "_comms_installed", lambda comms: False)
    assert {COUNT_APART, COUNT_WAIT} <= set(queue.NOT_COPIED)
    said = queue.add(queue.Asked(command=True, watcher=True, argv=("sleep", "1"),
                                 job_id="watch", cwd=str(tmp_path),
                                 caller_cwd=str(tmp_path), notify="lead"))
    conn = store.connect()
    try:
        job = queue_store.find(conn, "watch")
        queue_store.update(conn, job.seq, state="done",
                           counting={COUNT_APART: True, COUNT_WAIT: mark(me())})
    finally:
        conn.close()
    again = queue.add(queue.Asked(again="watch", job_id="watch-2",
                                  caller_cwd=str(tmp_path), notify="lead"))
    settings = again.data["job"]["settings"]
    assert settings[counting.WATCHER] is True
    assert COUNT_APART not in settings and COUNT_WAIT not in settings
    assert "one_per" not in said.data["job"]["settings"]


def test_watcher_without_command_is_refused(tmp_path, monkeypatch):
    brief = tmp_path / "brief.md"
    brief.write_text("do it\n", encoding="utf-8")
    with pytest.raises(queue.QueueRefused) as refused:
        queue.add(queue.Asked(brief_file=str(brief), watcher=True, job_id="w",
                              caller_cwd=str(tmp_path), notify="lead"))
    assert refused.value.code == "watcher-needs-command"
    assert refused.value.exit_code == codes.USAGE
    conn = store.connect()
    try:
        assert queue_store.find(conn, "w") is None
    finally:
        conn.close()


# -- watchers ------------------------------------------------------------------------------


def test_a_watcher_at_its_cap_waits_watchers_full_and_a_cap_change_moves_none(conn):
    running_job(conn, "watching", watcher=True, apart=True)
    running_job(conn, "plain-watcher", watcher=True, apart=False)
    on = counting.caps(caps_of(commands=1, watchers=1))
    assert counting.decide_admit(counting.seats(conn), on, watcher=True) == (
        counting.WATCHERS_FULL, True)
    found = counting.counts(conn, on)
    assert (found.watchers, found.in_count) == (1, 1)
    off = counting.counts(conn, counting.caps(caps_of(commands=1, watchers=0)))
    assert (off.watchers, off.in_count) == (1, 1)
    assert counting.decide_admit(counting.seats(conn), counting.caps(caps_of(
        commands=2, watchers=0)), watcher=True) == (None, False)


def test_a_watcher_with_no_one_per_holds_no_place(conn):
    watcher = waiting_job(conn, "watch", watcher=True, one_per=None)
    plain = waiting_job(conn, "plain")
    assert not tick.holds_place(watcher) and tick.job_place(watcher) is None
    assert tick.holds_place(plain) and tick.job_place(plain) is not None
    held = waiting_job(conn, "held-watch", watcher=True, one_per=queue.ONE_PER[1])
    assert tick.holds_place(held)


# -- the words -----------------------------------------------------------------------------


def test_the_words_of_each_kind_of_running_command_job(conn, sleeper):
    owner = (sleeper.pid, sleeper.started)
    words = {name: counting.words(running_job(conn, name, **kw)) for name, kw in (
        ("plain", {}),
        ("out", {"count_wait": mark(owner)}),
        ("counted", {"count_wait": mark(owner, counted=True)}),
        ("wants", {"count_wait": mark(owner, wants_in_since=store.now())}),
        ("apart", {"watcher": True, "apart": True}),
        ("counted-watcher", {"watcher": True}))}
    assert words["plain"] == counting.IN_COUNT
    assert words["out"].startswith("outside the command count: waits for the check lock "
                                   "since ") and words["out"].endswith(f"(pid {owner[0]})")
    assert words["counted"].startswith("in the command count: waits for the check lock")
    assert words["counted"].endswith("; waiting runs were full")
    assert words["wants"].startswith("outside the command count: holds its place, waits "
                                     "to rejoin since ")
    assert words["apart"] == "a watcher, counted apart (queue.watchers_max)"
    assert words["counted-watcher"] == ("a watcher, counted as a command "
                                        "(queue.watchers_max was 0 when it started)")


def test_queue_list_with_both_caps_at_0_adds_only_the_header_count(conn, monkeypatch):
    monkeypatch.setattr(tick, "_settings", lambda: caps_of(commands=4))
    running_job(conn, "plain")
    said = tick.listing(room_api=None)
    running_at = said.lines.index("running: 1 of 4 in the command count")
    row = said.lines[running_at + 1]
    assert row.startswith("  plain  on command, command sleep 60, folder ")
    assert ";" not in row
    assert said.data["counts"]["in_count"] == 1
    assert said.data["running"][0]["count"] == counting.IN_COUNT


def test_queue_list_and_show_say_a_job_is_outside_the_count(conn, monkeypatch, sleeper):
    monkeypatch.setattr(tick, "_settings", lambda: caps_of(commands=4, run_waits=2))
    job = running_job(conn, "check", count_wait=mark((sleeper.pid, sleeper.started)))
    said = tick.listing(room_api=None)
    assert "running: 0 of 4 in the command count, 1 of 2 waiting runs outside it" \
        in said.lines
    assert any(line.startswith("  check  ") and "; outside the command count: waits for "
               "the check lock since " in line for line in said.lines)
    shown = queue.show("check")
    assert any(line.startswith("  count: outside the command count: waits for the check "
                               "lock") for line in shown.lines)
    settings_lines = [line for line in shown.lines if line.startswith("  settings:")]
    assert all("count_wait" not in line and "count_apart" not in line
               for line in settings_lines)
    assert job.request_id


# -- races ---------------------------------------------------------------------------------


WORKER = textwrap.dedent("""
    import json, os, sys, time, uuid
    from moxi import proc
    from moxi_launcher import counting, queue_store, store
    settings = json.loads(sys.argv[1])
    found_caps = counting.caps(settings)
    me = proc.identity(os.getpid())
    print(json.dumps([me.pid, me.started]), flush=True)
    for line in sys.stdin:
        op, arg, at = line.split()
        while time.time() < float(at):
            pass
        if op == "leave":
            out = counting.leave_count(arg, pid=me.pid, created=me.started,
                                       waits_on="the lock", settings=settings).outcome
        elif op == "rejoin":
            out = counting.rejoin_count(arg, pid=me.pid, created=me.started,
                                        holding=True, settings=settings).outcome
        else:
            conn = store.connect()
            try:
                job = queue_store.get(conn, int(arg))
                try:
                    started = queue_store.update(
                        conn, job.seq, expect=queue_store.PICKABLE, state="running",
                        request_id=str(uuid.uuid4()), entry="command",
                        settings=job.settings,
                        admit=counting.admit(found_caps,
                                             watcher=job.settings.get("watcher") is True))
                    out = "started" if started is not None else "gone"
                except counting.NotAdmitted as exc:
                    out = exc.code
            finally:
                conn.close()
        print(out, flush=True)
""")


class Workers:
    """Two processes that each run one write at the same instant, as told."""

    def __init__(self, settings: dict) -> None:
        self.procs = [subprocess.Popen(
            [sys.executable, "-c", WORKER, json.dumps(settings)], stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, text=True) for _ in range(2)]
        self.ids = [tuple(json.loads(one.stdout.readline())) for one in self.procs]

    def run(self, first: tuple[str, str], second: tuple[str, str]) -> list[str]:
        at = time.time() + 0.05
        for one, (op, arg) in zip(self.procs, (first, second)):
            one.stdin.write(f"{op} {arg} {at}\n")
            one.stdin.flush()
        return [one.stdout.readline().strip() for one in self.procs]

    def close(self) -> None:
        for one in self.procs:
            one.stdin.close()
            one.wait(timeout=PROC_WAIT_S)


@pytest.fixture
def workers():
    made: list[Workers] = []

    def start(settings: dict) -> Workers:
        made.append(Workers(settings))
        return made[-1]

    try:
        yield start
    finally:
        for one in made:
            one.close()


def end_all(conn) -> None:
    for job in queue_store.jobs(conn, ("waiting", "launching", "running")):
        queue_store.update(conn, job.seq, state="done")


def assert_within(conn, settings) -> counting.Counts:
    found = found_counts(conn, settings)
    assert found.in_count <= found.commands_max
    assert found.out <= found.run_waits_max
    assert found.watchers <= max(found.watchers_max, 0) or found.watchers_max == 0
    return found


@pytest.mark.parametrize("race", ["rejoin-first-write", "rejoin-rejoin", "swap-first-write",
                                  "leave-leave", "watcher-watcher"])
def test_no_two_writes_together_pass_a_cap(conn, workers, race):
    settings = caps_of(commands=1, run_waits=1, watchers=1 if race == "watcher-watcher"
                       else 0)
    pair = workers(settings)
    one, two = pair.ids
    for n in range(RACE_REPEATS):
        end_all(conn)
        if race == "rejoin-first-write":
            holder = running_job(conn, f"a{n}", count_wait=mark(one))
            fresh = waiting_job(conn, f"b{n}")
            pair.run(("rejoin", holder.request_id), ("admit", str(fresh.seq)))
        elif race == "rejoin-rejoin":
            first = running_job(conn, f"a{n}", count_wait=mark(one))
            second = running_job(conn, f"b{n}", count_wait=mark(two))
            pair.run(("rejoin", first.request_id), ("rejoin", second.request_id))
        elif race == "swap-first-write":
            holder = running_job(conn, f"a{n}", count_wait=mark(one))
            running_job(conn, f"c{n}", count_wait=mark(me(), counted=True))
            fresh = waiting_job(conn, f"b{n}")
            pair.run(("rejoin", holder.request_id), ("admit", str(fresh.seq)))
        elif race == "leave-leave":
            first = running_job(conn, f"a{n}")
            second = running_job(conn, f"b{n}")
            pair.run(("leave", first.request_id), ("leave", second.request_id))
        else:
            first = waiting_job(conn, f"a{n}", watcher=True, one_per=None)
            second = waiting_job(conn, f"b{n}", watcher=True, one_per=None)
            pair.run(("admit", str(first.seq)), ("admit", str(second.seq)))
        found = assert_within(conn, settings)
        if race == "watcher-watcher":
            assert found.watchers == 1
        if race == "leave-leave":
            assert found.out == 1


def test_a_command_childs_stamp_replaces_any_inherited_one_and_drops_tracker_access():
    env = counting.run_env("req-1", {"MOXI_LAUNCHER_QUEUE_RUN": "old",
                                     "MOXI_TRACKER_ACCESS": "on", "KEEP": "1"})
    assert env == {"MOXI_LAUNCHER_QUEUE_RUN": "req-1", "KEEP": "1"}


def test_commands_max_keeps_64_and_reads_65_as_64():
    assert counting.caps({"queue.commands_max": 64}).commands_max == 64
    assert counting.caps({"queue.commands_max": 65}).commands_max == 64
    assert counting.caps({}) == counting.Caps(commands_max=4, run_waits_max=0,
                                              watchers_max=0)
