"""The alert pass: episodes (confirmed on two passes in a row, told once, reminded daily,
cleared on two clear passes) and their record."""

from __future__ import annotations

import contextlib
import json
import subprocess
import sys
from types import SimpleNamespace

import pytest

import moxi.config
import moxi.doctor
import moxi.files
import moxi.units

from moxi_services import alerts, silence
from moxi_services.alerts import Episode, Failing, Record

MINUTE = 60.0
DAY = 24 * 3600.0
T0 = 1_796_000_000.0  # a fixed clock


def failing(name="notes snapshot", detail="origin did not answer", module="notes"):
    return Failing(module, name, detail, fix="moxi notes push")


def run(episodes, rows, now, gap_s, *, told=True):
    """One pass's fold; with `told`, the owed lines are marked told as a send took them."""
    after, owed = alerts.fold(episodes, rows, now=now, gap_s=gap_s)
    if told:
        after = alerts.mark_told(after, owed, now=now)
    return after, owed


# --- episodes ----------------------------------------------------------------------------

def test_a_row_is_told_on_its_second_failing_pass_and_then_not_again():
    episodes, owed = run({}, [failing()], T0, None)
    assert owed == []
    episodes, owed = run(episodes, [failing()], T0 + 15 * MINUTE, 15 * MINUTE)
    assert [(o.section, o.row, o.detail, o.fix) for o in owed] == [
        ("new", ("notes", "notes snapshot"), "origin did not answer", "moxi notes push")]
    assert episodes[("notes", "notes snapshot")].told == alerts.iso(T0 + 15 * MINUTE)
    episodes, owed = run(episodes, [failing(detail="other words")], T0 + 30 * MINUTE,
                         15 * MINUTE)
    assert owed == []


def test_two_failing_passes_across_a_sleep_are_no_confirmation():
    episodes, _ = run({}, [failing()], T0, None)
    episodes, owed = run(episodes, [failing()], T0 + 45 * MINUTE, 45 * MINUTE)
    assert owed == []
    assert episodes[("notes", "notes snapshot")].since == alerts.iso(T0 + 45 * MINUTE)
    _, owed = run(episodes, [failing()], T0 + 60 * MINUTE, 15 * MINUTE)
    assert [o.section for o in owed] == ["new"]


def test_a_row_seen_as_a_fact_is_told_on_sight():
    _, owed = run({}, [Failing("services", "alerts pass", "exit 1", on_sight=True)], T0,
                  None)
    assert [(o.section, o.row) for o in owed] == [("new", ("services", "alerts pass"))]


def test_a_told_row_still_failing_is_reminded_once_a_day_in_one_message():
    rows = [failing(), failing("loadout hook", module="loadout")]
    episodes, _ = run({}, rows, T0, None)
    episodes, owed = run(episodes, rows, T0 + 15 * MINUTE, 15 * MINUTE)
    assert len(owed) == 2
    now = T0 + 15 * MINUTE
    for _ in range(95):
        now += 15 * MINUTE
        episodes, owed = run(episodes, rows, now, 15 * MINUTE)
        assert owed == []
    now += 15 * MINUTE
    episodes, owed = run(episodes, rows, now, 15 * MINUTE)
    assert [(o.section, o.due) for o in owed] == [("reminder", 1), ("reminder", 1)]
    _, owed = run(episodes, rows, now + DAY, 15 * MINUTE)
    assert [(o.section, o.due) for o in owed] == [("reminder", 2), ("reminder", 2)]


def test_a_told_row_clear_in_two_passes_gets_one_cleared_line():
    episodes, _ = run({}, [failing()], T0, None)
    episodes, _ = run(episodes, [failing()], T0 + 15 * MINUTE, 15 * MINUTE)
    episodes, owed = run(episodes, [], T0 + 30 * MINUTE, 15 * MINUTE)
    assert owed == []
    episodes, owed = run(episodes, [], T0 + 45 * MINUTE, 15 * MINUTE)
    assert [(o.section, o.row) for o in owed] == [("cleared", ("notes", "notes snapshot"))]
    assert episodes == {}
    _, owed = run(episodes, [], T0 + 60 * MINUTE, 15 * MINUTE)
    assert owed == []


def test_a_flapping_told_row_stays_in_one_episode_with_no_line():
    episodes, _ = run({}, [failing()], T0, None)
    episodes, _ = run(episodes, [failing()], T0 + 15 * MINUTE, 15 * MINUTE)
    since = episodes[("notes", "notes snapshot")].since
    now = T0 + 15 * MINUTE
    for rows in ([], [failing()], [], [failing()]):
        now += 15 * MINUTE
        episodes, owed = run(episodes, rows, now, 15 * MINUTE)
        assert owed == []
    assert episodes[("notes", "notes snapshot")].since == since


def test_a_row_that_stops_failing_before_it_was_told_is_dropped_with_no_line():
    episodes, _ = run({}, [failing()], T0, None)
    episodes, owed = run(episodes, [], T0 + 15 * MINUTE, 15 * MINUTE)
    assert owed == [] and episodes == {}


def test_lines_not_marked_told_are_owed_again_with_the_same_entries():
    episodes, _ = run({}, [failing()], T0, None)
    episodes, first = run(episodes, [failing()], T0 + 15 * MINUTE, 15 * MINUTE, told=False)
    _, again = run(episodes, [failing()], T0 + 30 * MINUTE, 15 * MINUTE, told=False)
    assert [o.entry for o in again] == [o.entry for o in first]


# --- the record --------------------------------------------------------------------------

def test_the_record_round_trips_and_a_missing_one_is_empty():
    assert alerts.read_record() == Record()
    episode = Episode("notes", "notes snapshot", since=alerts.iso(T0), streak=3,
                      told=alerts.iso(T0 + 900), reminded=1, detail="d", fix="f")
    record = Record(at=alerts.iso(T0 + 1800), episodes={episode.row: episode},
                    silent={"notes/snapshot": silence.Count("2026-12-08T10:00:00Z", 60.0)},
                    alerts={})
    alerts.write_record(record)
    assert alerts.read_record() == record
    assert alerts.gap_s(record, T0 + 2700) == 900


@pytest.mark.parametrize("body", ["[]", '{"v": 99, "episodes": []}', "not json",
                                  '{"v": 1, "episodes": [{"module": "m"}]}'])
def test_a_record_that_does_not_read_raises(body):
    alerts.path().parent.mkdir(parents=True, exist_ok=True)
    alerts.path().write_text(body, encoding="utf-8")
    with pytest.raises((ValueError, KeyError, TypeError)):
        alerts.read_record()


def test_the_record_is_alerts_json_beside_its_lock():
    assert alerts.path().name == "alerts.json"
    assert alerts.lock_path().parent == alerts.path().parent
    alerts.write_record(Record(at=alerts.iso(T0)))
    assert json.loads(alerts.path().read_text(encoding="utf-8"))["v"] == alerts.VERSION


# --- the failing set ---------------------------------------------------------------------

def done(code=1, stdout="[]", stderr=""):
    def run(argv, *, timeout_s, end_tree):
        return subprocess.CompletedProcess(argv, code, stdout, stderr)
    return run


ROWS = [{"module": "notes", "name": "snapshot push", "state": "fail",
         "detail": "origin did not answer within 120 s", "fix": "moxi notes push"},
        {"module": "loadout", "name": "hook", "state": "warn", "detail": "d", "fix": None},
        {"module": "cache", "name": "watch", "state": "off", "detail": "d", "fix": None},
        {"module": "moxi", "name": "units", "state": "ok", "detail": "d", "fix": None}]


def test_the_doctor_child_runs_with_the_pass_interpreter_under_the_bound():
    seen = {}

    def run(argv, *, timeout_s, end_tree):
        seen.update(argv=argv, timeout_s=timeout_s, end_tree=end_tree)
        return subprocess.CompletedProcess(argv, 1, json.dumps(ROWS), "")

    rows, failed = alerts.doctor_rows(run=run)
    assert failed is None and rows == ROWS
    assert seen["argv"][1:] == ["-I", "-m", "moxi", "doctor", "--json"]
    assert seen["timeout_s"] == 300 and seen["end_tree"] is True


def test_only_fail_rows_are_failing():
    assert [(f.row, f.detail, f.fix) for f in alerts.failing_rows(ROWS)] == [
        (("notes", "snapshot push"), "origin did not answer within 120 s",
         "moxi notes push")]


def test_a_child_that_exits_2_overruns_or_prints_junk_is_the_doctor_run_row():
    _, failed = alerts.doctor_rows(run=done(2, "", "Traceback\nKeyError: 'x'\n"))
    assert failed.row == ("moxi", "doctor run")
    assert failed.detail == "exit 2: KeyError: 'x'"
    assert failed.fix == "run moxi doctor by hand to see it"

    def sleeps(argv, *, timeout_s, end_tree):
        raise subprocess.TimeoutExpired(argv, timeout_s, stderr=b"slow\n")

    _, failed = alerts.doctor_rows(run=sleeps)
    assert failed.detail == "no answer in 300 s: slow"
    for junk in ("not json", '{"rows": []}', '[{"module": "m"}]'):
        rows, failed = alerts.doctor_rows(run=done(1, junk))
        assert rows == [] and failed.row == ("moxi", "doctor run")


def test_a_real_sleeping_child_is_ended_at_the_bound():
    argv = [sys.executable, "-c", "import time; time.sleep(30)"]
    rows, failed = alerts.doctor_rows(argv=argv, timeout_s=0.5)
    assert rows == [] and failed.detail.startswith("no answer in 0.5 s")


def test_pythonw_runs_the_child_with_the_console_python_beside_it(tmp_path):
    (tmp_path / "python.exe").write_text("", encoding="utf-8")
    assert alerts.interpreter(str(tmp_path / "pythonw.exe")) == str(tmp_path / "python.exe")
    assert alerts.interpreter("/usr/bin/python3") == "/usr/bin/python3"


def view(row_id, cause, reason="last run failed (exit 1)", fix="journalctl --user -u x"):
    verdict = SimpleNamespace(cause=cause, reason=reason, fix=fix)
    return SimpleNamespace(row=SimpleNamespace(id=row_id), verdict=verdict)


def test_a_timer_whose_last_run_failed_is_its_own_row_and_a_fail_view_is_not_doubled():
    views = [view("moxi-dev/timed", "last-run"), view("phone", "not-running"),
             view("notes/snapshot", "armed")]
    doctor = [{"module": "services", "name": "phone", "state": "fail",
               "detail": "not running", "fix": "moxi services start phone"}]
    found = alerts.failing_set(doctor, None, views, [])
    assert [(f.row, f.detail) for f in found] == [
        (("services", "moxi-dev/timed last run"), "last run failed (exit 1)"),
        (("services", "phone"), "not running")]


def test_a_previous_pass_that_did_not_complete_is_told_on_sight():
    at = "2026-12-08T10:00:00Z"
    for line in ({"result": "ran", "exit": 1, "at": at}, {"result": "not-started"},
                 {"result": "unreadable", "exit": 3}):
        found = alerts.pass_failed([line])
        assert found.row == ("services", "alerts pass") and found.on_sight
    for line in ({"result": "ran", "exit": 0}, {"result": "off", "exit": 0}):
        assert alerts.pass_failed([line]) is None
    assert alerts.pass_failed([]) is None
    _, owed = alerts.fold({}, [alerts.pass_failed([{"result": "ran", "exit": 1}])],
                          now=T0, gap_s=None)
    assert [o.row for o in owed] == [("services", "alerts pass")]


def test_the_pass_reads_services_own_timer_and_tells_its_crash_once(fake, monkeypatch):
    from fake_units import Unit
    from services_kit import add, written

    failed = {"at": "2026-12-08T10:00:00Z", "result": "ran", "exit": 1, "seconds": 1.0}
    add(**written("nightly", kind="timer", every="15m", enabled=True))
    # Its switch on, so its view's cause is its failed last run, not its switch.
    moxi.config.set_value("services", "alerts.enabled", value=True, by="test")
    # The core's read of services gives its own timer beside the written rows.
    fake.written["alerts"] = Unit("timer", enabled=True, runs=[failed])
    fake.written["nightly"] = Unit("timer", enabled=True, runs=[dict(failed, exit=2)])
    monkeypatch.setattr(moxi.units, "last_runs", fake.last_runs)
    monkeypatch.setattr(moxi.doctor, "record", lambda *a, **k: None)
    monkeypatch.setattr(moxi.doctor, "clear", lambda *a: None)
    assert "services/alerts" in [row.id for row in alerts._all_rows()]
    for step in range(5):
        passed = alerts.run(now=T0 + step * 15 * MINUTE, comms=FakeComms(), host="box-1",
                            doctor=lambda: ([], None), say=lambda text: None,
                            identity=lambda: "claude-app", sleep=lambda s: None)
    assert [f.row for f in passed.failing] == [
        ("services", "alerts pass"), ("services", "services/nightly last run")]
    # Its silence is counted like any timer's.
    assert passed.record.silent["services/alerts"].silent
    assert passed.record.silent["services/nightly"].silent


# --- the message, the key and the tell ---------------------------------------------------

class FakeComms:
    """comms' teller and ring, faked: each key's record by key; `answer` gives a new
    owner key's state and `copy_answer` a new copy's; `rings` answers each `ring_chat` in
    turn (then `rung`)."""

    def __init__(self, owner="fleet-helper", answer="sent", delivery="live",
                 copy_answer="sent", rings=()):
        self.owner, self.answer, self.delivery = owner, answer, delivery
        self.copy_answer, self.ring_answers = copy_answer, list(rings)
        self.records, self.calls = {}, []

    def queue_owner(self):
        return self.owner

    def retry_told(self, module, *, prefix=None):
        self.calls.append(("retry_told", module, prefix))
        return ()

    def told_records(self, module, *, key=None, prefix=None):
        if prefix is not None:
            return tuple(told for found, told in self.records.items()
                         if found[:len(prefix)] == tuple(prefix))
        found = self.records.get(tuple(key))
        return (found,) if found else ()

    def ring_chat(self, *, by, what):
        self.calls.append(("ring", by, what))
        if self.ring_answers:
            return self.ring_answers.pop(0)
        return SimpleNamespace(state="rung", wait_s=None, why=None)

    def tell(self, module, name, *, key, to, text, heads_up=None, dry_run=False):
        key = tuple(key)
        self.calls.append(("tell", module, name, key, tuple(to), heads_up))
        if key in self.records:
            return self.records[key]
        answer = self.copy_answer if key[-1] == "awake" else self.answer
        to = tuple(to)
        if dry_run:
            # comms' dry run: the check of each send, no post, so no delivery word.
            state = "would-send" if answer == "sent" else answer
            return SimpleNamespace(key=key, state="would-send", text=text, lines=lambda: (),
                                   sends=(SimpleNamespace(state=state, deliveries={}),))
        sends = (SimpleNamespace(state=answer, deliveries={to[0]: self.delivery}),)
        state = {"refused": "incomplete", "unknown": "trying"}.get(answer, answer)
        told = SimpleNamespace(key=key, state=state, sends=sends, text=text,
                               lines=lambda: ())
        self.records[key] = told
        return told

    def end(self, key, state="incomplete"):
        self.records[tuple(key)].state = state

    def tells(self):
        """The tells to the owner."""
        return [call for call in self.calls if call[0] == "tell" and call[3][-1] != "awake"]

    def copies(self):
        """The copies told to the connector identity."""
        return [call for call in self.calls if call[0] == "tell" and call[3][-1] == "awake"]

    def rings(self):
        return [call[2] for call in self.calls if call[0] == "ring"]


class BadConfig(FakeComms):
    """comms whose config doesn't read, so its queue owner can't be read."""

    def queue_owner(self):
        raise moxi.config.ConfigError("comms.toml", "policy.queue_owner",
                                      "the file is malformed", "fix comms.toml")


class Pass:
    """Passes 15 minutes apart against a fake doctor, a fake comms and no unit rows."""

    def __init__(self, comms, now=T0):
        self.comms, self.now, self.rows, self.records = comms, now, [], []
        self.slept = []

    def __call__(self, rows=None, *, step=15 * MINUTE, dry_run=False):
        if rows is not None:
            self.rows = rows
        self.now += step
        return alerts.run(now=self.now, comms=self.comms, host="box-1",
                          doctor=lambda: (list(self.rows), None), listed=list,
                          dry_run=dry_run, say=lambda text: None,
                          identity=lambda: "claude-app", sleep=self.slept.append)


FAIL = [{"module": "notes", "name": "snapshot push", "state": "fail", "detail": "d",
         "fix": "moxi notes push"}]


@pytest.fixture
def quiet(monkeypatch):
    calls = []
    monkeypatch.setattr(moxi.doctor, "record", lambda *a, **k: calls.append(("record", a, k)))
    monkeypatch.setattr(moxi.doctor, "clear", lambda *a: calls.append(("clear", a)))
    monkeypatch.setattr(moxi.units, "last_runs", lambda module, timer, n=1: [])
    return calls


def test_the_message_names_the_host_and_caps_each_section():
    owed = [alerts.Owed("new", "m", f"row {i:02}", "s", 0, "broke", "fix it")
            for i in range(14)]
    text = alerts.message(owed, "box-1")
    assert text.splitlines()[0] == "doctor on box-1: 14 rows"
    assert "  m  row 00: broke  fix: fix it" in text
    assert text.splitlines()[-1] == "  and 2 more; moxi doctor shows them"
    assert alerts.heads_up(owed, "box-1") == "doctor on box-1: 14 rows"


def test_the_same_failing_set_gives_the_same_key_and_is_told_once(quiet):
    comms = FakeComms()
    one = Pass(comms)
    one(FAIL)
    one()
    one()
    tells = comms.tells()
    assert len(tells) == 1
    _, module, name, key, to, subject = tells[0]
    assert (module, name, to) == ("services", "services", ("fleet-helper",))
    assert key[:2] == ("doctor", "box-1") and key[3] == "try-1"
    assert subject == "doctor on box-1: 1 row"
    assert comms.calls[0] == ("retry_told", "services", ("doctor",))


def test_a_pass_that_died_after_its_tell_sends_nothing_the_next(quiet):
    comms = FakeComms()
    one = Pass(comms)
    one(FAIL)
    before = alerts.path().read_text(encoding="utf-8")
    one()
    alerts.path().write_text(before, encoding="utf-8")  # the record write never happened
    one()
    assert len(comms.tells()) == 1


def test_each_days_reminder_has_a_new_key_and_is_sent(quiet):
    comms = FakeComms()
    one = Pass(comms)
    one(FAIL)
    one()
    one(step=alerts.REMIND_S)
    one(step=alerts.REMIND_S)
    keys = [call[3] for call in comms.tells()]
    assert len(keys) == 3 and len({key[2] for key in keys}) == 3


def test_an_unknown_send_is_not_re_keyed_and_its_rows_are_marked_told(quiet):
    comms = FakeComms(answer="unknown")
    one = Pass(comms)
    one(FAIL)
    passed = one()
    comms.end(passed.told[0][1].key, "incomplete")
    one()
    assert len(comms.tells()) == 1
    assert passed.record.episodes[("notes", "snapshot push")].told is not None


def test_a_refused_send_is_re_keyed_up_to_try_3_then_undelivered(quiet):
    comms = FakeComms(answer="refused")
    one = Pass(comms)
    one(FAIL)
    passed = one()
    assert passed.record.episodes[("notes", "snapshot push")].told is None
    one()
    one()
    assert [call[3][3] for call in comms.tells()] == ["try-1", "try-2", "try-3"]
    passed = one()
    assert len(comms.tells()) == 3
    episode = passed.record.episodes[("notes", "snapshot push")]
    assert episode.told is not None and episode.undelivered
    assert [c[1][1] if c[0] == "clear" else c[2]["key"] for c in quiet] == [
        "alerts undelivered"]
    comms.answer = "sent"
    one(step=alerts.REMIND_S)
    assert comms.tells()[-1][3][3] == "try-1"
    assert quiet[-1] == ("clear", ("services", "alerts undelivered"))


def test_without_comms_or_an_owner_the_message_is_printed_and_the_record_kept(quiet):
    said = []
    for comms in (False, FakeComms(owner="")):
        said.clear()
        alerts.path().unlink(missing_ok=True)
        for step in (0, 15 * MINUTE):
            passed = alerts.run(now=T0 + step, comms=comms or None,
                                host="box-1", doctor=lambda: (FAIL, None), listed=list,
                                say=said.append)
        assert any("would tell the queue owner" in text for text in said)
        assert alerts.read_record().episodes[("notes", "snapshot push")].told
        assert passed.told and passed.told[0][1] is None
    assert quiet == []


def test_a_comms_config_that_does_not_read_tells_no_one_says_why_and_keeps_the_record(
        quiet):
    comms, said = BadConfig(), []
    for step in (0, 15 * MINUTE):
        passed = alerts.run(now=T0 + step, comms=comms, host="box-1",
                            doctor=lambda: (FAIL, None), listed=list, say=said.append,
                            identity=lambda: "claude-app", sleep=lambda s: None)
    assert comms.tells() == [] and comms.copies() == [] and comms.rings() == []
    assert passed.told and passed.told[0][1] is None
    assert any("comms' config can't be read: the file is malformed" in text
               for text in said)
    assert alerts.read_record().episodes[("notes", "snapshot push")].told
    assert quiet == []


def test_a_dry_run_writes_and_sends_nothing(quiet):
    comms = FakeComms()
    one = Pass(comms)
    one(FAIL, dry_run=True)
    one(dry_run=True)
    assert not alerts.path().exists() and comms.records == {}


def test_a_busy_lock_refuses_a_second_pass(quiet, monkeypatch):
    @contextlib.contextmanager
    def held(path, *, timeout_s):
        assert path == alerts.lock_path() and timeout_s == 0
        raise moxi.files.LockTimeout(path, 4242)
        yield

    monkeypatch.setattr(moxi.files, "lock", held)
    comms = FakeComms()
    with pytest.raises(alerts.AlertsBusy, match="another pass is running"):
        Pass(comms)(FAIL)
    assert comms.calls == []


# --- by hand and by the timer -------------------------------------------------------------

def test_the_verb_and_the_timer_script_exit_0_on_a_busy_lock_and_tell_nothing(
        quiet, monkeypatch, capsys):
    from moxi_services import cli

    @contextlib.contextmanager
    def held(path, *, timeout_s):
        raise moxi.files.LockTimeout(path, 4242)
        yield

    comms = FakeComms()
    monkeypatch.setattr(alerts, "comms_api", lambda: comms)
    monkeypatch.setattr(moxi.files, "lock", held)
    assert cli.main(["alerts"]) == 0
    assert capsys.readouterr().out == (
        "moxi services alerts: another pass is running (pid 4242)\n")
    assert alerts.main([]) == 0
    assert "another pass is running" in capsys.readouterr().out
    assert cli.main(["alerts", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == {"busy": True, "holder": 4242}
    assert comms.calls == []


def test_the_verb_prints_the_pass_and_its_json_names_each_key_and_reader(
        quiet, monkeypatch, capsys):
    from moxi_services import cli

    comms, real = FakeComms(), alerts.run

    def run(**options):
        return real(comms=comms, doctor=lambda: (FAIL, None), listed=list, host="box-1",
                    identity=lambda: "claude-app", **options)

    monkeypatch.setattr(alerts, "run", run)
    assert cli.main(["alerts", "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "failing: notes snapshot push: d" in out
    assert not alerts.path().exists() and comms.records == {}
    assert cli.main(["alerts"]) == 0
    capsys.readouterr()
    assert cli.main(["alerts", "--json"]) == 0
    found = json.loads(capsys.readouterr().out)
    assert found["dry_run"] is False
    assert [(one["module"], one["name"]) for one in found["failing"]] == [
        ("notes", "snapshot push")]
    (told,) = found["told"]
    assert told["key"][0] == "doctor" and told["state"] == "sent"
    (reader,) = found["readers"]
    assert (reader["key"], reader["reader"]) == (told["key"], "owner")


# --- sources a pass could not read ---------------------------------------------------------

DOCTOR_DOWN = ([], Failing(*alerts.DOCTOR_ROW, "no answer in 300 s", alerts.DOCTOR_FIX,
                           sources=()))
NOTES = ("notes", "snapshot push")
NIGHTLY = ("services", "services/nightly last run")


def sections(passes, row) -> list[str]:
    """Every line owed to `row` over `passes`, in order."""
    return [line.section for passed in passes for line in passed.owed if line.row == row]


class Doctor:
    """A doctor child that answers `rows`, or fails while `down`."""

    def __init__(self, rows):
        self.rows, self.down = rows, False

    def __call__(self):
        return DOCTOR_DOWN if self.down else (list(self.rows), None)


def passes(doctor, *, listed=list, comms=None, start=T0):
    """A pass every 15 minutes from `start`; each call gives the next pass's result."""
    comms = FakeComms() if comms is None else comms
    clock = [start]

    def one():
        clock[0] += 15 * MINUTE
        return alerts.run(now=clock[0], comms=comms, host="box-1", doctor=doctor,
                          listed=listed, say=lambda text: None,
                          identity=lambda: "claude-app", sleep=lambda s: None)
    return one


def test_a_told_row_outlives_passes_whose_doctor_failed(quiet):
    doctor = Doctor(FAIL)
    step = passes(doctor)
    seen = [step(), step()]
    assert sections(seen, NOTES) == ["new"]
    doctor.down = True
    seen += [step(), step(), step()]
    doctor.down = False
    seen += [step()]
    assert sections(seen, NOTES) == ["new"]
    episode = seen[-1].record.episodes[NOTES]
    assert episode.told is not None and episode.clear_streak == 0
    # The doctor run's own row is told as before: new after two failed runs, and cleared
    # once the doctor answers twice.
    seen += [step()]
    assert sections(seen, alerts.DOCTOR_ROW) == ["new", "cleared"]


def test_a_row_that_really_clears_still_gets_its_line(quiet):
    doctor = Doctor(FAIL)
    step = passes(doctor)
    seen = [step(), step()]
    doctor.down = True
    seen += [step()]
    doctor.down, doctor.rows = False, []
    seen += [step(), step()]
    assert sections(seen, NOTES) == ["new", "cleared"]
    assert NOTES not in seen[-1].record.episodes


def test_a_doctor_row_counted_once_is_confirmed_over_an_unread_pass():
    episodes, owed = run({}, [failing()], T0, None)
    episodes, owed = alerts.fold(episodes, [], now=T0 + 15 * MINUTE, gap_s=15 * MINUTE,
                                 read={alerts.STORE_SOURCE, alerts.SUPERVISOR_SOURCE})
    assert owed == [] and episodes[("notes", "notes snapshot")].streak == 1
    _, owed = run(episodes, [failing()], T0 + 30 * MINUTE, 15 * MINUTE)
    assert [o.section for o in owed] == ["new"]


def test_a_count_kept_over_an_unread_pass_ends_past_the_gap():
    episodes, _ = run({}, [failing()], T0, None)
    episodes, _ = alerts.fold(episodes, [], now=T0 + 20 * MINUTE, gap_s=20 * MINUTE,
                              read=())
    episodes, owed = run(episodes, [failing()], T0 + 40 * MINUTE, 20 * MINUTE)
    assert owed == []
    assert episodes[("notes", "notes snapshot")].since == alerts.iso(T0 + 40 * MINUTE)


def test_an_unread_pass_owes_no_reminder_and_keeps_the_episode():
    told = Episode("notes", "notes snapshot", since=alerts.iso(T0), streak=5,
                   told=alerts.iso(T0), clear_streak=1)
    after, owed = alerts.fold({told.row: told}, [], now=T0 + 2 * DAY, gap_s=15 * MINUTE,
                              read={alerts.SUPERVISOR_SOURCE})
    assert owed == [] and after == {told.row: told}


@pytest.fixture
def nightly(fake, monkeypatch):
    """A written timer whose last run failed, read through the fake supervisor."""
    from fake_units import Unit
    from services_kit import add, written

    failed = {"at": "2026-12-08T10:00:00Z", "result": "ran", "exit": 2, "seconds": 1.0}
    add(**written("nightly", kind="timer", every="15m", enabled=True))
    fake.written["alerts"] = Unit("timer", enabled=True)
    fake.written["nightly"] = Unit("timer", enabled=True, runs=[failed])
    monkeypatch.setattr(moxi.units, "last_runs", lambda module, timer, n=1: [])
    monkeypatch.setattr(moxi.doctor, "record", lambda *a, **k: None)
    monkeypatch.setattr(moxi.doctor, "clear", lambda *a: None)
    return fake


def test_a_told_timer_row_outlives_passes_whose_supervisor_did_not_answer(nightly):
    step = passes(lambda: ([], None), listed=alerts._all_rows)
    seen = [step(), step()]
    assert sections(seen, NIGHTLY) == ["new"]
    nightly.unknown = True
    seen += [step(), step(), step()]
    nightly.unknown = False
    seen += [step()]
    assert sections(seen, NIGHTLY) == ["new"]
    assert seen[-1].record.episodes[NIGHTLY].told is not None


def test_a_told_timer_row_outlives_passes_whose_store_did_not_read(nightly, monkeypatch):
    from moxi_services import store
    from moxi_services.errors import Unreadable

    step = passes(lambda: ([], None), listed=alerts._all_rows)
    seen = [step(), step()]
    assert sections(seen, NIGHTLY) == ["new"]
    real = store.read_rows

    def unreadable(*args, strict=False, **kwargs):
        # The list's read fails; the fake supervisor's own read of what services
        # declares still answers.
        if strict:
            return real(*args, strict=strict, **kwargs)
        raise Unreadable("services.db is not a database", "moxi services list")

    monkeypatch.setattr(store, "read_rows", unreadable)
    seen += [step(), step(), step()]
    unread = alerts._all_rows()
    monkeypatch.setattr(store, "read_rows", real)
    seen += [step()]
    assert sections(seen, NIGHTLY) == ["new"]
    assert unread.store_unread == "services.db is not a database"


def test_a_timer_row_that_runs_again_clears_with_its_line(nightly):
    step = passes(lambda: ([], None), listed=alerts._all_rows)
    seen = [step(), step()]
    nightly.written["nightly"].runs = [{"at": "2026-12-08T11:00:00Z", "result": "ran",
                                        "exit": 0, "seconds": 1.0}]
    seen += [step(), step()]
    assert sections(seen, NIGHTLY) == ["new", "cleared"]


def test_the_sources_of_each_row_and_the_ones_a_pass_read(nightly):
    assert [f.sources for f in alerts.failing_set(FAIL, None, [], [])] == [("doctor",)]
    views = [v for v in alerts.verdict.views(alerts._all_rows())
             if v.verdict.cause == "last-run"]
    assert [f.sources for f in alerts.failing_views(views)] == [("store", "supervisor")]
    assert DOCTOR_DOWN[1].sources == ()
    reading = alerts.verdict.read(alerts._all_rows())
    assert alerts.read_sources(None, reading, []) == set(alerts.SOURCES)
    assert alerts.read_sources(DOCTOR_DOWN[1], reading, []) == {"store", "supervisor"}
    nightly.unknown = True
    reading = alerts.verdict.read(alerts._all_rows())
    assert alerts.read_sources(None, reading, []) == {"doctor", "store"}


@pytest.mark.parametrize(("row", "sources"), [
    (("notes", "snapshot push"), ("doctor",)),
    (alerts.DOCTOR_ROW, ()),
    (alerts.PASS_ROW, ()),
    (("services", "cache/clean last run"), ("supervisor",)),
    (("services", "services/nightly last run"), ("store", "supervisor")),
    # The core doctor's rows of a services timer and a wrap: the doctor's.
    (("services", "timer alerts last run"), ("doctor",)),
    (("services", "wrap backup/nightly.timer last run"), ("doctor",)),
    (("services", "store"), ("doctor",)),
    (("cache", "cache/clean last run"), ("doctor",)),
])
def test_an_episode_whose_record_keeps_no_sources_works_them_out(row, sources):
    assert alerts.sources_of(row) == sources


def test_a_record_written_without_sources_reads_and_clears_nothing_on_an_unread_pass(
        quiet):
    # alerts.json as services wrote it before episodes kept their sources.
    told = alerts.iso(T0)
    record = {"v": 1, "at": alerts.iso(T0 + 15 * MINUTE), "silent": {}, "alerts": {},
              "readers": [], "ring": None, "episodes": [
                  {"module": "notes", "name": "snapshot push", "since": told,
                   "streak": 2, "told": told, "reminded": 0, "clear_streak": 0,
                   "detail": "d", "fix": "moxi notes push", "undelivered": False},
                  {"module": "services", "name": "services/nightly last run",
                   "since": told, "streak": 2, "told": told, "reminded": 0,
                   "clear_streak": 1, "detail": "exit 2", "fix": None,
                   "undelivered": False}]}
    alerts.path().parent.mkdir(parents=True, exist_ok=True)
    alerts.path().write_text(json.dumps(record), encoding="utf-8")
    found = alerts.read_record().episodes
    assert found[NOTES].sources == ("doctor",)
    assert found[NIGHTLY].sources == ("store", "supervisor")
    doctor = Doctor(FAIL)
    doctor.down = True
    step = passes(doctor, start=T0 + 15 * MINUTE)
    seen = [step(), step()]
    assert sections(seen, NOTES) == [] and sections(seen, NIGHTLY) == ["cleared"]
    doctor.down = False
    seen += [step()]
    assert sections(seen, NOTES) == []
    assert "sources" in json.loads(alerts.path().read_text(encoding="utf-8"))["episodes"][0]
