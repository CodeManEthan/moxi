"""The round notice timer's own passes: each step guarded and counted in the timer's
record, the third failed pass told once and its end once, to the same names, the exit
code, and the look for a lander that is gone."""

from __future__ import annotations

import os
import subprocess
import sys
from types import SimpleNamespace

import pytest
from moxi_dev.testing import PROC_WAIT_S
from test_notice_timer import FakeComms, settings
from test_stall_scan import NAME, STEP, WAIT, World, check, commissioned, fold, opened, stage

from moxi_rounds import (app_holds, batching, driving, install_steps, lander, notice_timer,
                         pass_record, queue_file, small_fixes, starting)
from moxi_rounds import settings as own

#: The timer's loop and its steps, as its record and its words name them.
LOOP = "notices"
SELF_START, SWEEP, DRIVER = "self-start", "sweep", "driver"
SMALL_FIXES, INSTALL, LANDER_NOTICES = "small fixes", "install steps", "lander notices"
STALLS, LOOK, APP_HOLDS = "stalls", "lander look", "app holds"
REAL_CLOSE = notice_timer._close_installed
REAL_START = notice_timer._start_ready
REAL_TELL_FREE = notice_timer._tell_free
REAL_NOTICES_PASS = driving.notices_pass
#: Each step a test breaks, by the name the record gives it.
STEPS = (SELF_START, SWEEP, DRIVER, SMALL_FIXES, INSTALL, STALLS, LOOK, APP_HOLDS)


def stepped(monkeypatch, broken: dict[str, bool]) -> list[str]:
    """A world with one stall of `NAME` B1 coming due at `WAIT`, each step of the pass
    recording its name in the list returned, and raising while `broken[step]`."""
    world = World(monkeypatch)
    world.add(NAME, fold(opened(), stage(2), commissioned(3)), check("B1"))
    ran: list[str] = []

    def step(name, then=lambda *_args, **_kwargs: None):
        def run(*args, **kwargs):
            ran.append(name)
            if broken.get(name):
                raise RuntimeError(f"the {name} broke")
            return then(*args, **kwargs)

        return run

    monkeypatch.setattr(notice_timer, "_close_installed", REAL_CLOSE)
    monkeypatch.setattr(install_steps, "installed", step(
        INSTALL, lambda **_kwargs: install_steps.Close(marked=())))
    monkeypatch.setattr(notice_timer, "_lander_retries",
                        step(LANDER_NOTICES))
    monkeypatch.setattr(notice_timer, "_start_ready", REAL_START)
    monkeypatch.setattr(driving, "notices_pass",
                        step(DRIVER, REAL_NOTICES_PASS))
    monkeypatch.setattr(starting, "start_ready", step(SELF_START))
    monkeypatch.setattr(driving, "_drive_due", step(
        SWEEP, lambda *_args, **_kwargs: ([], [], None)))
    monkeypatch.setattr(small_fixes, "pass_due", step(
        SMALL_FIXES, lambda **_kwargs: []))
    monkeypatch.setattr(lander, "queue_repos", step(LOOK,
                                                    lambda _settings=None: []))
    monkeypatch.setattr(notice_timer, "_tell_free", step(STALLS,
                                                         REAL_TELL_FREE))
    monkeypatch.setattr(app_holds, "release", step(APP_HOLDS, lambda **_kwargs: []))
    return ran


def scan(at: int, comms) -> list[dict]:
    return notice_timer.scan(settings=settings(), comms=comms, clock=lambda: at)


def keyed(comms, first: str) -> list[tuple]:
    return [call for call in comms.calls if call[2][0] == first]


@pytest.mark.parametrize("broken", STEPS)
def test_a_broken_step_fails_the_pass_there_and_the_others_still_run(monkeypatch, broken):
    breaks = {broken: True}
    ran = stepped(monkeypatch, breaks)
    comms = FakeComms()
    every = {*STEPS, LANDER_NOTICES}
    skipped = {SELF_START, SWEEP} if (
        broken == DRIVER) else set()

    for count, at in enumerate(range(0, WAIT + 1, STEP), start=1):
        ran.clear()
        scan(at, comms)
        assert set(ran) == every - skipped, (count, ran)
        record = pass_record.read(LOOP)
        assert (record.failed, record.step) == (count, broken)
        assert len(keyed(comms, pass_record.FAILS_KEY)) == (0 if count < 3 else 1)

    [stop] = keyed(comms, pass_record.FAILS_KEY)
    assert stop[3] == ("owner-a",) and stop[5]["fields"]["step"] == broken
    assert f"the {broken} broke" in stop[4] and "every 15 minutes" in stop[4]
    stalls = [call for call in keyed(comms, "stalls") if f"{NAME} B1" in call[4]]
    assert bool(stalls) == (broken != STALLS)

    breaks[broken] = False
    scan(WAIT + STEP, comms)
    scan(WAIT + 2 * STEP, comms)
    [end] = keyed(comms, pass_record.RUNS_KEY)
    assert end[2][1:] == stop[2][1:] and "went through again" in end[4]
    assert len(keyed(comms, pass_record.FAILS_KEY)) == 1
    assert pass_record.read(LOOP).failed == 0


def test_a_pass_that_counted_its_fault_exits_0_and_one_whose_config_cant_be_read_exits_1(
        monkeypatch, write_config, capsys):
    write_config("[notices]\ntell_stalls = true\n")
    monkeypatch.setattr(notice_timer, "_comms", lambda comms, interface: (None, 0))

    def broken(*_args, **_kwargs):
        raise RuntimeError("the stall reading broke")

    monkeypatch.setattr(notice_timer, "_tell_free", broken)

    assert notice_timer.main([]) == 0
    assert ("round notices: the step stalls failed: RuntimeError: the stall reading "
            "broke; the pass goes on") in capsys.readouterr().err
    assert pass_record.read(LOOP).step == STALLS

    write_config("[notices\ntell_stalls = true\n")
    assert notice_timer.main([]) == 1
    assert pass_record.read(LOOP).failed == 1


class Owned:
    """comms' teller whose queue owner can change: each `tell` recorded with its names
    and whether it went to the queue owner."""

    def __init__(self, owner: str):
        self.owner = owner
        self.told: list[SimpleNamespace] = []

    def queue_owner(self):
        return self.owner

    def tell(self, module, name, key, to, text, **options):
        sent = SimpleNamespace(key=tuple(key), to=list(to), text=text,
                               owner=options.get("to_queue_owner") is True, state="told")
        self.told.append(sent)
        return sent

    def retry_told(self, _module, *, prefix):
        return ()

    def told_records(self, _module, *, prefix):
        return ()


def test_the_end_goes_to_the_names_the_stop_was_told_to_though_the_owner_changed(
        monkeypatch):
    breaks = {SMALL_FIXES: True}
    stepped(monkeypatch, breaks)
    comms = Owned("owner-a")
    for at in (0, STEP, 2 * STEP):
        scan(at, comms)
    [stop] = [one for one in comms.told if one.key[0] == pass_record.FAILS_KEY]
    assert (stop.to, stop.owner) == ([], True)
    assert pass_record.read(LOOP).told == ["owner-a"]

    comms.owner = "owner-b"
    breaks.clear()
    scan(3 * STEP, comms)
    [end] = [one for one in comms.told if one.key[0] == pass_record.RUNS_KEY]
    assert (end.to, end.owner) == (["owner-a"], False)


def test_with_no_owner_the_leads_of_the_rounds_due_hear_it_and_with_none_nobody(
        monkeypatch):
    breaks = {SMALL_FIXES: True}
    stepped(monkeypatch, breaks)
    monkeypatch.setattr(driving, "lead_of", lambda name, *, settings: {
        "proj-a/one": "lead-a", "proj-a/two": "lead-b", "proj-a/three": "lead-a"}[name])

    def seed(found):
        found["rounds"].update({"proj-a/one": 1.0, "proj-a/two": 2.0, "proj-a/three": 3.0})
        return found

    driving._update_due(seed)
    comms = Owned("")
    for at in (0, STEP, 2 * STEP):
        scan(at, comms)
    [stop] = [one for one in comms.told if one.key[0] == pass_record.FAILS_KEY]
    assert (stop.to, stop.owner) == (["lead-a", "lead-b"], False)

    pass_record.path(LOOP).unlink()
    driving.due_file().unlink()
    comms = Owned("")
    for at in (0, STEP, 2 * STEP):
        scan(at, comms)
    assert comms.told == [] and pass_record.read(LOOP).nobody is True


# -- the look for a lander that is gone ---------------------------------------------------

REPO = "proj-a"
CHECK = 'check = { command = "make check", scoped = "make check --base {base}" }\n'


def queue_project(key: str, director: str | None = None) -> str:
    return (f'[projects.{key}]\nland = "queue"\n{CHECK}'
            + (f'director = "{director}"\n' if director else ""))


def join(name="proj-a/r", stage_id="B1"):
    queue_file.append(REPO, {"event": queue_file.JOIN, "round": name, "stage": stage_id,
                             "tip": "a" * 40, "main": "b" * 40, "urgent": False,
                             "by": "coder"})


@pytest.fixture
def queued(add_project, write_config, tmp_path, monkeypatch):
    """`proj-a`, a queue project whose director is `director-a`; `queued.running` is
    whether a lander seems to run, and `queued.reads` each read of its queue file."""
    add_project(REPO, notes_root=tmp_path / "notes")
    write_config(queue_project(REPO, "director-a"))
    world = SimpleNamespace(running=False, reads=[])
    real = queue_file.read

    def read(repo, env=None):
        world.reads.append(repo)
        return real(repo, env)

    monkeypatch.setattr(lander, "seen_running", lambda repo, env=None: world.running)
    monkeypatch.setattr(queue_file, "read", read)
    return world


def look(comms) -> None:
    assert notice_timer._look_for_landers(settings=own.load(), env=None, comms=comms) is None


def told(comms, first: str) -> list[SimpleNamespace]:
    return [one for one in comms.told if one.key[0] == first]


def test_builds_waiting_with_no_lander_are_told_at_the_second_pass_once_and_its_end(
        queued):
    comms = Owned("owner-a")
    join()
    look(comms)
    assert comms.told == []
    look(comms)
    [stop] = told(comms, pass_record.FAILS_KEY)
    assert (stop.to, stop.owner) == (["director-a"], True)
    assert "moxi rounds queue --repo proj-a" in stop.text and "no lander runs" in stop.text
    look(comms)
    assert len(told(comms, pass_record.FAILS_KEY)) == 1
    assert stop.key[1] == pass_record.look_loop(REPO)

    comms.owner = "owner-b"
    queued.running = True
    reads = len(queued.reads)
    look(comms)
    look(comms)
    assert len(queued.reads) == reads
    [end] = told(comms, pass_record.RUNS_KEY)
    assert (end.to, end.owner) == (["owner-a", "director-a"], False)
    assert end.text == "the lander of proj-a runs again."


def test_nothing_waiting_any_more_is_told_once_to_the_same_names(queued):
    comms = Owned("owner-a")
    join()
    look(comms)
    look(comms)
    queue_file.append(REPO, {"event": queue_file.LANDED, "round": "proj-a/r", "stage": "B1",
                             "reason": "test"})
    look(comms)
    look(comms)
    [end] = told(comms, pass_record.RUNS_KEY)
    assert end.to == ["owner-a", "director-a"]
    assert end.text == "the lander of proj-a: nothing waits in its queue any more."


def test_a_paused_queue_members_put_aside_and_a_running_lander_are_never_told(queued):
    comms = Owned("owner-a")
    join()
    queued.reads.clear()
    queued.running = True
    for _ in range(3):
        look(comms)
    assert comms.told == [] and queued.reads == []

    queued.running = False
    queue_file.append(REPO, {"event": queue_file.PAUSED, "reason": "a scan refusal"})
    for _ in range(3):
        look(comms)
    assert comms.told == [] and pass_record.read(pass_record.look_loop(REPO)).failed == 0

    queue_file.append(REPO, {"event": queue_file.RESUMED, "by": "lead"})
    queue_file.append(REPO, {"event": queue_file.HOLD, "round": "proj-a/r", "stage": "B1",
                             "reason": "put aside"})
    assert queue_file.read(REPO).live() == []
    for _ in range(3):
        look(comms)
    assert comms.told == [] and pass_record.read(pass_record.look_loop(REPO)).failed == 0


def test_with_no_owner_and_no_director_the_leads_of_the_waiting_builds_hear_it(
        queued, write_config, monkeypatch):
    write_config(queue_project(REPO))
    monkeypatch.setattr(batching, "_round_lead", lambda name, *_args, **_kwargs: "lead-r")
    comms = Owned("")
    join()
    look(comms)
    look(comms)
    [stop] = told(comms, pass_record.FAILS_KEY)
    assert (stop.to, stop.owner) == (["lead-r"], False)


def test_one_project_s_fault_stops_no_other_and_all_failing_is_the_step_s(
        queued, add_project, write_config, tmp_path, monkeypatch, capsys):
    add_project("proj-b", notes_root=tmp_path / "notes-b")
    write_config(queue_project(REPO, "director-a") + queue_project("proj-b"))
    real = queue_file.read

    def read(repo, env=None):
        if repo == "proj-b":
            raise ValueError("line 2 of the queue file is not JSON")
        return real(repo, env)

    monkeypatch.setattr(queue_file, "read", read)
    comms = Owned("owner-a")
    join()
    look(comms)
    look(comms)
    assert len(told(comms, pass_record.FAILS_KEY)) == 1
    assert "proj-b: whether a lander runs or builds wait can't be read" in (
        capsys.readouterr().err)

    write_config(queue_project("proj-b"))
    fault = notice_timer._look_for_landers(settings=own.load(), env=None, comms=comms)
    assert fault == "proj-b: ValueError: line 2 of the queue file is not JSON"


def test_a_lander_process_seen_running_is_read_from_its_lock_file(queued, monkeypatch):
    """`lander.seen_running` as it is: a live process named `land`, one gone, and a pid
    that another program has taken over since."""
    monkeypatch.setattr(lander, "seen_running", REAL_SEEN_RUNNING)
    comms = Owned("owner-a")
    join()
    queued.reads.clear()
    path = lander.lock_file(REPO)
    path.parent.mkdir(parents=True, exist_ok=True)
    holder = subprocess.Popen(
        [sys.executable, "-c", "import sys\nprint('up', flush=True)\nsys.stdin.read()",
         "land"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        assert holder.stdout.readline().strip() == "up"
        path.write_text(f"{holder.pid}\n", encoding="utf-8")
        assert lander.seen_running(REPO) is True
        look(comms)
        look(comms)
        assert comms.told == [] and queued.reads == []
    finally:
        holder.communicate("", timeout=PROC_WAIT_S)
    assert lander.seen_running(REPO) is False
    look(comms)
    path.write_text(f"{os.getpid()}\n", encoding="utf-8")
    assert lander.seen_running(REPO) is False
    look(comms)
    assert len(told(comms, pass_record.FAILS_KEY)) == 1 and queued.reads == [REPO, REPO]


REAL_SEEN_RUNNING = lander.seen_running


# -- the faults a step stands, each said ---------------------------------------------------

def test_an_install_step_skipped_is_said_and_one_pending_stays_quiet(monkeypatch, capsys):
    answers = iter([install_steps.Close(marked=(), skipped=("proj-a/r: its log is held",)),
                    install_steps.Close(marked=(), pending="the record is not done yet")])
    monkeypatch.setattr(install_steps, "installed", lambda **_kwargs: next(answers))
    notice_timer._close_installed(settings={})
    assert capsys.readouterr().err == (
        "round notices: an install step was not closed: proj-a/r: its log is held\n")
    notice_timer._close_installed(settings={})
    assert capsys.readouterr().err == ""


def test_a_small_fixes_project_that_fails_is_said_and_stops_no_other(
        add_project, write_config, tmp_path, monkeypatch, capsys):
    import dataclasses

    from moxi_rounds import folders

    for key in ("proj-a", "proj-b"):
        add_project(key, notes_root=tmp_path / f"notes-{key}")
    write_config('[projects.proj-a]\nsmall_fixes = "grouped"\n'
                 '[projects.proj-b]\nsmall_fixes = "grouped"\n')
    homes, _unresolved = folders.homes(own.load())
    monkeypatch.setattr(folders, "homes", lambda _settings: (
        [dataclasses.replace(home, lead="lead-x") for home in homes], []))
    made: list[str] = []

    def make(project, **_kwargs):
        made.append(project)
        if project == "proj-a":
            raise OSError("the list can't be read")
        return SimpleNamespace(made=[])

    monkeypatch.setattr(small_fixes, "make", make)
    monkeypatch.setattr(small_fixes, "_takes_groups", lambda home, settings: True)
    monkeypatch.setattr(small_fixes, "_tell_whole", lambda *_args, **_kwargs: None)
    assert small_fixes.pass_due() == []
    assert made == ["proj-a", "proj-b"]
    assert ("rounds small fixes: proj-a: its small fixes are left to the next pass "
            "(OSError: the list can't be read)") in capsys.readouterr().err
