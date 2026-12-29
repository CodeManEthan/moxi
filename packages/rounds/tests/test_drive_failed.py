"""The driver and a round it can't drive: the line each error leaves, the count in the
due file's `failed`, the tell to the round's lead at the third call in a row, the order
that keeps a broken round from holding up the others, the put-backs that neither count
nor clear, and a due file an older rounds reads and writes."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from moxi_rounds import (doctor, driving, finishing, log, notice_timer, opening,
                         pass_record, starting)
from moxi_rounds import settings as own
from moxi_rounds.errors import Refused, Unmet

GOOD = "proj-a/good"
BAD = "proj-a/bad"
LEADS = {GOOD: "lead-a", BAD: "lead-b"}
WORDS = "the disk said no"
LINE = f"{BAD}: its drive failed (OSError: {WORDS})"


class Comms:
    """comms' teller as the driver uses it: each `tell` recorded."""

    def __init__(self):
        self.told: list[SimpleNamespace] = []

    def tell(self, module, name, key, to, text, **options):
        sent = SimpleNamespace(key=tuple(key), to=list(to), text=text, options=options,
                               state="told")
        self.told.append(sent)
        return sent

    def queue_owner(self):
        return ""

    def retry_told(self, _module, *, prefix):
        return ()

    def told_records(self, _module, *, prefix):
        return ()


@pytest.fixture
def comms():
    return Comms()


@pytest.fixture
def due(add_project, write_config, tmp_path, monkeypatch):
    """`proj-a` with the driver on and no sweep; `due.outcome[name]` is what a drive of
    that round does: a `Driven`, an exception to raise, or None for a plain `Driven`.
    `due.seed(*names)` puts rounds in the due set; `due.driven` lists each drive."""
    add_project("proj-a", notes_root=tmp_path / "notes")
    write_config("[defaults]\ndrive = true\n[drive]\nsweep_minutes = 0\nper_tick = 4\n")
    world = SimpleNamespace(outcome={}, driven=[])

    def drive(name, **_kwargs):
        world.driven.append(name)
        found = world.outcome.get(name)
        if isinstance(found, BaseException):
            raise found
        return found if isinstance(found, driving.Driven) else driving.Driven(name)

    def seed(*names, at=None):
        def add(found):
            for name in names:
                found["rounds"].setdefault(name, 0.0 if at is None else at)
            return found

        driving._update_due(add)

    monkeypatch.setattr(driving, "drive", drive)
    monkeypatch.setattr(driving, "lead_of", lambda name, *, settings: LEADS.get(name),
                        raising=False)
    world.seed = seed
    return world


def due_file() -> dict:
    return json.loads(driving.due_file().read_text(encoding="utf-8"))


def failed(name=BAD) -> dict | None:
    return driving.failed_rounds().get(name)


def told(comms) -> list[SimpleNamespace]:
    return [one for one in comms.told if one.key[0] == driving.FAILED_KEY]


def test_a_round_whose_drive_raises_is_said_counted_and_told_once_at_the_third(
        due, comms, capsys):
    due.outcome[BAD] = OSError(WORDS)
    for count in (1, 2):
        due.seed(GOOD, BAD)
        answers = driving.drive_due((), comms=comms)
        assert answers == [] and failed()["count"] == count
        assert LINE in capsys.readouterr().err
    assert told(comms) == []

    due.seed(GOOD, BAD)
    driving.drive_due((), comms=comms)
    [sent] = told(comms)
    entry = failed()
    assert sent.key == (driving.FAILED_KEY, BAD, entry["since"], entry["id"])
    assert sent.to == ["lead-b"]
    assert WORDS in sent.text and "3 times in a row" in sent.text
    assert failed()["told"] == ["lead-b"]
    capsys.readouterr()

    due.seed(GOOD, BAD)
    driving.drive_due((), comms=comms)
    assert failed()["count"] == 4 and len(told(comms)) == 1
    assert LINE in capsys.readouterr().err

    due.outcome[BAD] = None
    due.seed(GOOD, BAD)
    driving.drive_due((), comms=comms)
    assert failed() is None and BAD not in due_file()["rounds"]
    assert LINE not in capsys.readouterr().err

    due.outcome[BAD] = OSError(WORDS)
    for _ in range(3):
        due.seed(GOOD, BAD)
        driving.drive_due((), comms=comms)
    first, second = told(comms)
    assert second.key != first.key and second.key[:2] == (driving.FAILED_KEY, BAD)
    assert all(isinstance(at, (int, float)) for at in due_file()["rounds"].values())


def test_broken_rounds_past_per_tick_go_behind_the_ones_that_wait(due, comms, write_config):
    write_config("[defaults]\ndrive = true\n[drive]\nsweep_minutes = 0\nper_tick = 2\n")
    broken = ["proj-a/b-1", "proj-a/b-2", "proj-a/b-3"]
    for name in broken:
        due.outcome[name] = OSError(WORDS)
    due.seed(*broken, GOOD)

    driving.drive_due((), comms=comms)
    assert due.driven == ["proj-a/b-1", "proj-a/b-2"]
    driving.drive_due((), comms=comms)

    assert due.driven[2:] == ["proj-a/b-3", GOOD]
    rounds = due_file()["rounds"]
    assert GOOD not in rounds and set(rounds) == set(broken)
    assert rounds["proj-a/b-3"] > rounds["proj-a/b-1"]


def test_a_full_call_a_lock_and_a_refusal_neither_count_nor_clear(due, comms, write_config):
    due.outcome[BAD] = OSError(WORDS)
    due.seed(GOOD, BAD)
    driving.drive_due((), comms=comms)
    assert failed()["count"] == 1

    write_config("[defaults]\ndrive = true\n[drive]\nsweep_minutes = 0\nper_tick = 1\n")
    due.seed("proj-a/first", at=-1.0)
    kept = due_file()["rounds"][BAD]
    driving.drive_due((), comms=comms)
    assert failed()["count"] == 1 and due_file()["rounds"][BAD] == kept

    write_config("[defaults]\ndrive = true\n[drive]\nsweep_minutes = 0\nper_tick = 4\n")
    due.outcome[BAD] = driving.Driven(BAD, put_back=driving.LOCK)
    due.seed(GOOD)
    driving.drive_due((), comms=comms)
    assert failed()["count"] == 1 and due_file()["rounds"][BAD] == kept

    refused = driving.Decision("B1", "verify-build", 3, driving.REFUSED, "a gate refused",
                               code="gate")
    due.outcome[BAD] = driving.Driven(BAD, decisions=(refused,))
    due.seed(GOOD)
    driving.drive_due((), comms=comms)
    assert failed()["count"] == 1 and BAD not in due_file()["rounds"]

    due.outcome[BAD] = Refused([Unmet("a gate refused", "mend it")])
    due.seed(GOOD, BAD)
    driving.drive_due((), comms=comms)
    assert failed()["count"] == 1

    due.outcome[BAD] = OSError(WORDS)
    due.seed(GOOD, BAD)
    driving.drive_due((), comms=comms)
    assert failed()["count"] == 2 and told(comms) == []


def test_a_round_no_other_drive_went_through_beside_is_the_calls_fault(due, comms, capsys):
    due.outcome[BAD] = OSError(WORDS)
    due.seed(BAD)

    answers, _driven, fault = driving._drive_due(
        (), settings=own.load(), comms=comms, start=False)

    assert answers == [] and fault == f"{BAD}: {WORDS}" and failed() is None
    assert LINE in capsys.readouterr().err
    assert BAD in due_file()["rounds"]
    steps = driving.notices_pass(by="rounds", settings=own.load(), comms=comms,
                                 say=lambda _line: None)
    assert dict(steps)[driving.SWEEP_STEP] == f"{BAD}: {WORDS}"

    due.seed(GOOD)
    driving.drive_due((), comms=comms)
    assert failed()["count"] == 1
    _answers, _driven, fault = driving._drive_due(
        (), settings=own.load(), comms=comms, start=False)
    assert fault is None and failed()["count"] == 2


def test_an_end_that_cant_be_recorded_counts_and_its_answer_is_as_before(
        due, comms, monkeypatch, capsys):
    def broken(one, *, settings):
        raise OSError(WORDS)

    monkeypatch.setattr(driving, "record_ended", broken)
    due.seed(GOOD)
    ended = {"round": BAD, "stage": "B1", "step": "build", "job": "b-1", "run": 1,
             "state": "done"}

    answers = driving.drive_due([ended], comms=comms)

    assert answers == [{"job": "b-1", "run": 1, "round": BAD, "answer": driving.PUT_BACK,
                        "reason": WORDS}]
    assert failed()["count"] == 1 and failed()["words"] == WORDS
    assert f"{BAD}: the end of job b-1 can't be recorded or handed in" in (
        capsys.readouterr().err)


def test_an_older_rounds_that_reads_and_writes_the_due_file_breaks_nothing(due, comms):
    due.outcome[BAD] = OSError(WORDS)
    due.seed(GOOD, BAD)
    driving.drive_due((), comms=comms)
    data = due_file()
    assert set(data) == {"rounds", "sweep_at", driving.FAILED, driving.THROUGH_AT}
    assert all(isinstance(at, (int, float)) for at in data["rounds"].values())

    rounds = data["rounds"]
    older = {"rounds": dict(rounds), "sweep_at": data["sweep_at"]}
    driving.due_file().write_text(json.dumps(older, sort_keys=True), encoding="utf-8")
    assert failed() is None
    due.seed(GOOD)
    driving.drive_due((), comms=comms)
    assert failed()["count"] == 1

    driving.due_file().write_text('{"rounds": {"proj-a/x": 5}, "failed": {"proj-a/x": '
                                  '{"count": "many"}, "proj-a/y": 7}}', encoding="utf-8")
    assert driving.failed_rounds() == {}
    driving.due_file().write_text("{not json", encoding="utf-8")
    assert driving.failed_rounds() == {}


def test_a_failed_tell_is_said_and_told_at_the_next_call(due, comms, capsys):
    due.outcome[BAD] = OSError(WORDS)
    raising = Comms()
    raising.tell = lambda *_args, **_kwargs: (_ for _ in ()).throw(OSError("comms is gone"))
    for _ in range(3):
        due.seed(GOOD, BAD)
        driving.drive_due((), comms=raising)
    assert failed()["told"] is None
    assert "lead-b can't be told yet that the driver can't drive it" in capsys.readouterr().err

    due.seed(GOOD, BAD)
    driving.drive_due((), comms=comms)
    assert [one.to for one in told(comms)] == [["lead-b"]]


# -- the lines of the errors the driver stands --------------------------------------------

def test_a_wake_after_a_verb_says_its_error_on_stderr_as_the_driver(due, monkeypatch, capsys):
    due.outcome[BAD] = OSError(WORDS)
    written = [SimpleNamespace(where=SimpleNamespace(project="proj-a", slug="bad"))]

    driving.after_writes(written, comms=None)
    monkeypatch.setattr(starting, "after_finish", lambda *_args, **_kwargs: [])
    assert driving.after_finish(BAD, "B1", by="coder", comms=None) == []

    said = capsys.readouterr()
    assert said.out == ""
    assert said.err.splitlines() == [
        f"rounds driver: {BAD}: it can't be driven now ({WORDS}); the sweep takes it up"] * 2


def test_the_finish_s_driver_run_says_what_it_stood(monkeypatch, capsys):
    def broken(*_args, **_kwargs):
        raise RuntimeError("the driver broke")

    monkeypatch.setattr(driving, "after_finish", broken)
    written = SimpleNamespace(events=[{"type": "finish.done"}])

    assert finishing._start_next(BAD, "B1", written, by="lead", settings={}, env=None) == ()

    said = capsys.readouterr()
    assert said.out == ""
    assert said.err.startswith(f"rounds driver: {BAD} B1: the driver did not run after "
                               "the finish (RuntimeError: the driver broke)")


def test_a_lead_comms_could_not_be_told_is_said():
    lines: list[str] = []

    def raising(*_args, **_kwargs):
        raise OSError("comms is gone")

    ctx = SimpleNamespace(name=BAD, say=None, lead="lead-b", say_fault=lines.append,
                          api=SimpleNamespace(tell=raising))
    driving._tell(ctx, (BAD, "B1", "fix", "slices"), "a line for the lead")

    assert lines == [f"{BAD}: lead-b can't be told yet (comms is gone): a line for the lead"]


def test_the_sweep_says_a_round_it_cant_read_and_takes_the_others(
        add_project, write_config, tmp_path, capsys):
    add_project("proj-a", notes_root=tmp_path / "notes")
    write_config("[defaults]\ndrive = true\n")
    for name in (GOOD, BAD):
        opening.open_round(name, description="a placeholder round", by="planner",
                           flow="fix", lead=LEADS[name])
    log_file = log.round_log(tmp_path / "notes" / "rounds" / "bad")
    assert log_file.exists()
    log_file.write_text("{not json\n", encoding="utf-8")
    lines: list[str] = []
    seen: dict = {}

    found = driving.open_rounds(own.load(), say=lines.append, leads_seen=seen)

    assert found == [GOOD] and seen == {GOOD: "lead-a"}
    [line] = lines
    assert line.startswith(f"{BAD}: the sweep passes over it, as it can't be read")
    capsys.readouterr()


def test_the_timers_sweep_keeps_the_count_of_a_round_only_the_self_start_drives(
        due, comms, add_project, write_config, tmp_path, monkeypatch):
    """The timer's sweep drives no round of a project with only `start_when_ready` on, so
    it clears no count there: the round's lead hears once, however many timer passes come
    between the calls. With the switch off too, the count goes."""
    alone = "proj-b/bad"
    add_project("proj-b", notes_root=tmp_path / "notes-b")
    switches = ("[drive]\nsweep_minutes = 1\nper_tick = 4\n[projects.proj-a]\ndrive = true\n"
                "[projects.proj-b]\nstart_when_ready = {}\n")
    write_config(switches.format("true"))
    clock = [1_800_000_000.0]
    monkeypatch.setattr(driving.time, "time", lambda: clock[0])
    monkeypatch.setattr(driving, "open_rounds",
                        lambda settings=None, *, start=True, **_options:
                        [GOOD, alone] if start else [GOOD])
    monkeypatch.setattr(driving, "lead_of", lambda name, *, settings: "lead-b")
    due.outcome[alone] = OSError(WORDS)

    def call(*, start: bool) -> None:
        clock[0] += 61
        driving._drive_due((), settings=own.load(), comms=comms, start=start)

    for _ in range(3):
        for start in (True, True, False):
            call(start=start)
    assert failed(alone)["count"] == 6 and len(told(comms)) == 1

    write_config(switches.format("false"))
    call(start=False)
    assert failed(alone) is None


def test_a_round_that_breaks_alone_is_named_by_the_timers_record_its_stop_and_the_doctor(
        due, comms, write_config, monkeypatch):
    """With no other round driven beside it, the fault is the timer's pass's, at its step
    sweep: the record's words, the stop told at the third pass and the doctor's row each
    name the round."""
    write_config("[defaults]\ndrive = true\n[notices]\ntimer = true\n"
                 "[drive]\nsweep_minutes = 0\nper_tick = 4\n")
    monkeypatch.setattr(notice_timer, "_comms", lambda api, interface: (api, interface))
    due.outcome[BAD] = OSError(WORDS)
    due.seed(BAD)

    for at in (0, 900, 1800):
        notice_timer.scan(settings=own.load(), comms=comms, clock=lambda at=at: at)

    assert failed() is None
    [stop] = [one for one in comms.told if one.key[0] == pass_record.FAILS_KEY]
    assert f"{BAD}: {WORDS}" in stop.text and stop.to == ["lead-b"]
    [row] = doctor._notice_timer()
    assert row.state == "warn" and "the step sweep" in row.detail
    assert f"{BAD}: {WORDS}" in row.detail
    assert (row.problem, row.fix_words, row.fix_command) == (
        "The notice timer has failed",
        "Read the notice timer log and fix the reported error. The timer tries again every 15 minutes",
        None)


def test_a_sweep_keeps_the_count_of_a_round_still_due_it_cant_list(
        due, comms, write_config, monkeypatch):
    """A round the sweep passes over (a log it can't read) stays due and is driven at each
    call, so its count runs on and its lead hears once; once it is no longer due, a sweep
    that doesn't list it takes its count."""
    write_config("[defaults]\ndrive = true\n[drive]\nsweep_minutes = 1\nper_tick = 4\n")
    clock = [1_800_000_000.0]
    monkeypatch.setattr(driving.time, "time", lambda: clock[0])
    monkeypatch.setattr(driving, "open_rounds",
                        lambda settings=None, *, start=True, **_options: [GOOD])
    due.outcome[BAD] = OSError(WORDS)
    due.seed(BAD)

    for _ in range(16):
        clock[0] += 16
        driving.drive_due((), comms=comms)
    assert failed()["count"] == 16 and len(told(comms)) == 1

    refused = driving.Decision("B1", "verify-build", 3, driving.REFUSED, "a gate refused",
                               code="gate")
    due.outcome[BAD] = driving.Driven(BAD, decisions=(refused,))
    clock[0] += 16
    driving.drive_due((), comms=comms)
    assert failed()["count"] == 16 and BAD not in due_file()["rounds"]
    clock[0] += 61
    driving.drive_due((), comms=comms)
    assert failed() is None


def test_with_one_drive_a_call_a_round_is_counted_once_another_went_through_since(
        due, comms, write_config, capsys):
    """With `drive.per_tick = 1` no other drive runs in a broken round's call; a drive that
    went through in a call since the round was last put back blames it all the same."""
    write_config("[defaults]\ndrive = true\n[drive]\nsweep_minutes = 0\nper_tick = 1\n")
    due.outcome[BAD] = OSError(WORDS)
    due.seed(GOOD, at=-1.0)
    due.seed(BAD)
    _answers, _driven, fault = driving._drive_due(
        (), settings=own.load(), comms=comms, start=False)
    assert due.driven == [GOOD] and fault is None and failed() is None

    faults = []
    for _ in range(3):
        faults.append(driving._drive_due(
            (), settings=own.load(), comms=comms, start=False)[2])
    assert due.driven == [GOOD, BAD, BAD, BAD] and faults == [None] * 3
    assert failed()["count"] == 3 and [one.to for one in told(comms)] == [["lead-b"]]
    capsys.readouterr()
