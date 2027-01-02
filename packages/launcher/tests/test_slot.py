"""The slot target and the startup screens: a slot launch through a fake slots, with a slot
named and with none, every refusal before and after the row, the first turn sent before the
launch returns, the screens loop's outcomes, and the install questions."""

from __future__ import annotations

import dataclasses
import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import config, modules
from moxi import exit as exits
from moxi.paths import Layout

import launcher_starts as starts
import launcher_fake_slots as fake
import launcher_fake_turns as fake_turns
from launcher_fake_harness import Harness
from moxi_launcher import (api, catalog, compose, first, module, seed, slots, startup,
                           store, targets, waiter)
from moxi_launcher.api import LaunchRequest

TESTS = Path(__file__).resolve().parent
SID = "5f0c3a1e-7f43-4c8e-9e0a-1d2b3c4d5e6f"
BRIEF = "Read the design and start the build."

pytestmark = pytest.mark.slot_target


@pytest.fixture(autouse=True)
def no_turns(monkeypatch):
    """The installed turns hidden in every test here: a test that wants turns fakes it on
    the launcher's seam."""
    fake_turns.hide(monkeypatch)


@pytest.fixture
def harness(tmp_path, monkeypatch) -> Harness:
    return Harness.on_path(tmp_path, monkeypatch)


@pytest.fixture
def work(tmp_path) -> Path:
    path = tmp_path / "work"
    path.mkdir()
    return path


@pytest.fixture
def rig(tmp_path, monkeypatch):
    """The fake slots behind the launcher's seam; `rig.plan(...)` scripts it."""
    slots_dir = tmp_path / "fake-slots"
    slots_dir.mkdir()
    monkeypatch.setenv(slots.SLOTS_ENV, "launcher_fake_slots")
    monkeypatch.setenv(fake.DIR, str(slots_dir))
    monkeypatch.syspath_prepend(str(TESTS))
    fake.reset()
    script = slots_dir / "script.json"

    def plan(**keys):
        now = json.loads(script.read_text()) if script.exists() else {}
        script.write_text(json.dumps({**now, **keys}))

    return SimpleNamespace(dir=slots_dir, plan=plan,
                           calls=lambda name=None: fake.calls(slots_dir, name))


@pytest.fixture
def turns(tmp_path, monkeypatch):
    turns_dir = tmp_path / "fake-turns"
    turns_dir.mkdir()
    monkeypatch.setenv(first.TURNS_ENV, "launcher_fake_turns")
    monkeypatch.setenv(fake_turns.DIR, str(turns_dir))
    monkeypatch.syspath_prepend(str(TESTS))
    script = turns_dir / "script.json"
    return SimpleNamespace(
        dir=turns_dir, plan=lambda **keys: script.write_text(json.dumps(keys)),
        calls=lambda name=None: [c for c in fake_turns.calls(turns_dir)
                                 if name is None or c["call"] == name])


@pytest.fixture
def no_slots(monkeypatch):
    """slots not installed, whatever this environment holds."""
    monkeypatch.delenv(slots.SLOTS_ENV, raising=False)
    real = modules.available
    monkeypatch.setattr(modules, "available", lambda name: name != "slots" and real(name))


def settings_file(text: str) -> None:
    path = Layout("launcher").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def screens_on(wait_s: int = 2, *, trust: bool = True, dev: bool = False) -> None:
    settings_file(f"[startup]\nwait_s = {wait_s}\ntrust_dialog = {str(trust).lower()}\n"
                  f"dev_channels_dialog = {str(dev).lower()}\n")


def request(work: Path, *, rid: str = "r1", sid: str | None = SID,
            **typed) -> LaunchRequest:
    return LaunchRequest(typed={"target": "slot", **typed}, cwd=str(work), request_id=rid,
                         session_id=sid, actor="ann")


def row(rid: str = "r1") -> store.LaunchRow | None:
    if not store.path().exists():
        return None
    conn = store.connect(create=False)
    try:
        return store.get(conn, rid)
    finally:
        conn.close()


def events(rid: str = "r1", kind: str | None = None) -> list:
    conn = store.connect(create=False)
    try:
        return [e for e in store.events(conn, rid) if kind is None or e.kind == kind]
    finally:
        conn.close()


def nothing_written(rid: str = "r1") -> bool:
    return row(rid) is None and not targets.runs_dir().exists()


# -- a slot launch ----------------------------------------------------------------------


def test_a_launch_naming_no_slot_takes_the_lowest_free_one(work, harness, rig,
                                                           monkeypatch):
    rig.plan(placed=4, pane_pid=5151)
    at_start = []
    real = fake.start

    def start(*args, **kwargs):
        at_start.append(row())
        return real(*args, **kwargs)

    monkeypatch.setattr(fake, "start", start)
    got = api.launch(request(work, model="opus"))
    [call] = rig.calls("start")
    # No slot named: slots takes the lowest launchable one, or makes the next.
    assert call["slot"] is None and call["create"] is True
    assert call["label"] == "launcher:r1"
    assert call["meta"] == {"request_id": "r1", "session_id": SID, "chain": "r1"}
    assert call["hold"] is None
    assert call["cwd"] == str(work)
    # The whole child environment goes to slots, scrubbed and stamped.
    assert call["env"]["MOXI_LAUNCHER_REQUEST"] == "r1"
    assert call["env"]["PATH"].startswith(str(harness.bin))
    # The argv slots runs is preview's.
    assert call["argv"] == list(api.preview(request(work, model="opus")).argv)
    assert call["argv"][0] == "claude"
    # The row was in before the start, with no slot yet; then it records where it went.
    [before] = at_start
    assert (before.state, before.slot, before.target) == ("spawning", None, "slot")
    after = row()
    assert (after.state, after.slot, after.pane_id, after.pid) == ("started", "4", "%7",
                                                                  5151)
    assert (got.state, got.exit_code, got.slot, got.target) == ("started", 0, "4", "slot")
    assert "slot 4" in got.line
    # A launch that names no slot reads none with show before it starts.
    assert [c["slot"] for c in rig.calls("show")] == [4]


def test_a_launch_slots_made_a_new_slot_for_says_so_and_records_it(work, harness, rig):
    rig.plan(placed=3, made_new=True)
    got = api.launch(request(work))
    assert (got.state, got.slot, got.slot_made) == ("started", "3", True)
    assert got.line.startswith("launch r1 started in slot 3; made slot 3: no slot was free")
    [made] = events(kind=targets.SLOT_MADE)
    assert made.detail == {"slot": 3}
    # The stored outcome of the same request made nothing.
    again = api.launch(request(work))
    assert again.duplicate and again.slot_made is False


def test_a_launch_into_a_registered_slot_made_none(work, harness, rig):
    rig.plan(placed=2)
    got = api.launch(request(work))
    assert (got.slot, got.slot_made) == ("2", False)
    assert "made slot" not in got.line
    assert events(kind=targets.SLOT_MADE) == []


def test_slots_refusal_at_its_cap_ends_the_row_with_its_words(work, harness, rig):
    words = ("no slot is free and there are 2 slots, the most max_slots allows; free a "
             "slot, or raise it with: moxi config set slots max_slots 3")
    rig.plan(start="refused", refused={"reason": "no-free-slot", "words": words})
    got = api.launch(request(work))
    assert (got.state, got.reason, got.exit_code) == ("failed", "no-free-slot",
                                                      exits.REFUSED)
    assert words in got.line and got.slot_made is False


@pytest.mark.parametrize("given, asked", [("3", 3), ("review", "review")])
def test_a_launch_naming_a_slot_goes_only_there(work, harness, rig, given, asked):
    rig.plan(slots={str(asked): {"state": "free", "launchable": True}})
    got = api.launch(request(work, slot=given))
    [call] = rig.calls("start")
    assert call["slot"] == asked and call["create"] is False
    # check read the slot before anything was written.
    assert rig.calls("show")[0]["slot"] == asked
    assert row().slot == str(asked) and got.slot == str(asked)
    assert got.state == "started" and got.exit_code == 0


@pytest.mark.parametrize("target, extra", [("terminal", {}),
                                           ("headless", {"brief": BRIEF})])
def test_a_slot_named_for_another_target_is_refused_as_a_usage_error(work, harness, rig,
                                                                     target, extra,
                                                                     monkeypatch):
    execs = []
    starts.stand_in(monkeypatch, lambda *a: execs.append(a))
    monkeypatch.setattr(targets, "_spawn", lambda *a, **kw: execs.append(a) or 99)
    rig.plan(slots={"3": {"state": "free", "launchable": True}})
    asked = request(work, slot="3", target=target, **extra)
    [refused] = api.check(asked)
    assert isinstance(refused, catalog.BadValue) and refused.row == "slot"
    assert api.exit_code(refused) == exits.USAGE
    assert f"target is {target}" in refused.problem and "--target slot" in refused.hint
    with pytest.raises(catalog.BadValue):
        api.launch(asked)
    assert nothing_written() and execs == []


def test_run_with_a_slot_and_no_slot_target_exits_2(work, harness, rig, monkeypatch,
                                                    capsys):
    from moxi_launcher import cli

    execs = []
    starts.stand_in(monkeypatch, lambda *a: execs.append(a))
    monkeypatch.chdir(work)
    assert cli.main(["run", "--slot", "3"]) == exits.USAGE
    assert "[bad-value]" in capsys.readouterr().err
    assert execs == [] and rig.calls("start") == []


def test_a_retried_launch_into_the_slot_its_first_run_took_gets_the_stored_outcome(
        work, harness, rig):
    rig.plan(slots={"3": {"state": "free", "launchable": True}})
    first_ = api.launch(request(work, slot="3"))
    calls = len(rig.calls())
    # The first run's session now occupies the slot the retry names.
    rig.plan(slots={"3": OCCUPIED})
    again = api.launch(request(work, slot="3"))
    assert not first_.duplicate and again.duplicate
    assert (again.state, again.exit_code, again.slot) == ("started", 0, "3")
    # slots is not asked again, and nothing more is started.
    assert len(rig.calls()) == calls and len(rig.calls("start")) == 1


def test_the_named_slot_is_on_the_row_from_its_insert(work, harness, rig, monkeypatch):
    rig.plan(slots={"3": {"state": "ended", "launchable": True}})
    seen = []
    real = fake.start
    monkeypatch.setattr(fake, "start", lambda *a, **kw: (seen.append(row().slot),
                                                         real(*a, **kw))[1])
    api.launch(request(work, slot="3"))
    assert seen == ["3"]


def test_the_harness_runs_in_the_slot_with_the_launch_env(work, harness, rig):
    rig.plan(run=True)
    got = api.launch(request(work))
    run = harness.one()
    assert run["cwd"] == str(work)
    assert [Path(run["argv"][0]).name, *run["argv"][1:]] == list(
        api.preview(request(work)).argv)
    assert run["env"]["MOXI_LAUNCHER_REQUEST"] == "r1"
    assert got.pid == run["pid"] == row().pid
    assert row().pid_started is not None


def test_a_slot_launch_records_the_process_that_runs_claude(work, harness, rig):
    # A held claim moves only to an endpoint whose parent is the row's pid and
    # pid_started. In a slot the pane's process is the harness (slots' trampoline execs
    # it), and the launcher records that pane's pid with its start time.
    rig.plan(run=True)
    api.launch(request(work))
    run = harness.one()
    assert Path(run["argv"][0]).name == "claude"
    got = row()
    assert got.pid == run["pid"]
    assert run["started"] is not None and got.pid_started is not None
    assert abs(got.pid_started - run["started"]) < 1.0


def test_an_unconfirmed_start_is_started_and_says_so(work, harness, rig):
    rig.plan(exec="unconfirmed", exec_line="taken")
    got = api.launch(request(work))
    assert (got.state, got.exit_code, got.reason) == ("started", 0, targets.UNCONFIRMED)
    assert "could not confirm" in got.line and "taken" in got.line
    assert (row().state, row().reason) == ("started", targets.UNCONFIRMED)
    assert events(kind="start-failed") == []


def test_an_unconfirmed_start_waits_for_ready_and_sends_the_first_turn(work, harness, rig,
                                                                      turns):
    """`unconfirmed` is never `spawn-failed`: the ready wait decides, as for `started`."""
    rig.plan(exec="unconfirmed", exec_line="taken")
    got = api.launch(request(work, brief=BRIEF))
    # Asked by the startup watch, then again by the sender.
    assert [c["session_id"] for c in turns.calls("wait_ready")] == [SID, SID]
    assert len(turns.calls("deliver")) == 1
    assert (got.state, got.exit_code) == ("first-sent", 0)
    assert "could not confirm" in got.line


def test_an_unconfirmed_start_whose_session_never_gets_ready_ends_no_ready(work, harness,
                                                                          rig, turns):
    rig.plan(exec="unconfirmed", exec_line="taken")
    turns.plan(ready="timeout")
    got = api.launch(request(work, brief=BRIEF))
    assert (got.state, got.reason) == ("failed", first.NO_READY)


def test_a_scratch_launch_gives_slots_an_absolute_cwd(harness, rig, tmp_path,
                                                      monkeypatch):
    monkeypatch.chdir(tmp_path)
    got = api.launch(LaunchRequest(typed={"target": "slot", "scratch": True},
                                   request_id="r1", session_id=SID, actor="ann"))
    [call] = rig.calls("start")
    assert os.path.isabs(call["cwd"])
    assert call["cwd"] == str(compose.common.scratch_dir(row("r1").values["name"]))
    assert got.state == "started"


def test_a_command_that_did_not_start_fails_the_row_with_slots_exec_line(work, harness,
                                                                         rig):
    rig.plan(exec="failed", exec_line="failed: execve: permission denied", dead_status=127)
    got = api.launch(request(work))
    assert (got.state, got.reason, got.exit_code) == ("failed", targets.SPAWN_FAILED,
                                                      exits.ERROR)
    assert "permission denied" in got.line and "127" in got.line
    stored = row()
    assert (stored.state, stored.slot, stored.pane_id) == ("failed", "1", "%7")
    [failed] = events(kind="start-failed")
    assert "execve" in failed.detail["why"]


def test_a_launch_that_fails_in_a_slot_made_for_it_still_says_the_slot_was_made(work,
                                                                                harness,
                                                                                rig):
    rig.plan(placed=5, made_new=True, exec="failed", exec_line="failed: execve: no such file",
             dead_status=127)
    got = api.launch(request(work))
    assert (got.state, got.reason, got.slot_made) == ("failed", targets.SPAWN_FAILED, True)
    assert got.line.endswith("; made slot 5: no slot was free")
    assert got.line.count("made slot") == 1
    [made] = events(kind=targets.SLOT_MADE)
    assert made.detail == {"slot": 5}


# -- refusals before the row ------------------------------------------------------------


def test_without_slots_a_slot_launch_is_refused_naming_the_other_targets(work, harness,
                                                                          no_slots):
    with pytest.raises(targets.NoSlots) as raised:
        api.launch(request(work, brief=BRIEF))
    refused = raised.value
    assert api.exit_code(refused) == exits.REFUSED and refused.code == "no-slots"
    assert "terminal" in refused.hint and "headless" in refused.hint
    assert nothing_written() and harness.runs() == []
    [listed] = api.check(request(work))
    assert type(listed) is targets.NoSlots and nothing_written()


@pytest.mark.on_windows
def test_on_native_windows_a_slot_launch_delegates_to_slots_supported(work, harness, rig,
                                                                      monkeypatch):
    monkeypatch.setattr(targets, "WINDOWS", True)
    rig.plan(supported={"ok": False, "why": "wezterm is not set up; run moxi install slots"})
    with pytest.raises(targets.SlotsUnsupported) as raised:
        api.launch(request(work))
    assert api.exit_code(raised.value) == exits.REFUSED
    assert "wezterm is not set up" in raised.value.problem
    assert "terminal" in raised.value.hint and "headless" in raised.value.hint
    assert nothing_written() and rig.calls("start") == []

    # When slots.supported() is ok on native Windows, the slot launch proceeds.
    rig.plan(supported={"ok": True, "why": ""}, placed=2, pane_pid=6161)
    got = api.launch(request(work))
    assert (got.state, got.exit_code, got.slot) == ("started", 0, "2")


def test_where_slots_is_not_supported_a_slot_launch_is_refused(work, harness, rig):
    rig.plan(supported={"ok": False, "why": "tmux 3.0 is older than 3.2"})
    with pytest.raises(targets.SlotsUnsupported) as raised:
        api.launch(request(work))
    assert api.exit_code(raised.value) == exits.REFUSED
    assert "tmux 3.0" in raised.value.problem
    assert "terminal" in raised.value.hint and "headless" in raised.value.hint
    assert nothing_written()


HELD = {"state": "free", "launchable": False,
        "hold": {"holder": "relaunch-77", "until": 1900000000}}
OCCUPIED = {"state": "occupied", "launchable": False, "label": "launcher:r0",
            "last": {"at": 1890000000.0, "label": "launcher:r0",
                     "meta": {"request_id": "r0", "session_id": "s-0"}}}
OCCUPIED_AND_HELD = {**OCCUPIED, "hold": {"holder": "relaunch-77", "until": 1900000000}}


@pytest.mark.parametrize("entry, words", [
    (HELD, ["slot 3 is held by relaunch-77 until"]),
    (OCCUPIED, ["slot 3 is occupied by launcher:r0", "request_id r0", "session_id s-0"]),
    # As slots' own refusal at start: occupied wins, naming the last launch, not the hold.
    (OCCUPIED_AND_HELD, ["slot 3 is occupied by launcher:r0", "request_id r0"]),
])
def test_a_named_slot_that_is_not_launchable_is_refused_naming_its_holder(
        work, harness, rig, entry, words):
    rig.plan(slots={"3": entry} if entry else {})
    with pytest.raises(targets.SlotTaken) as raised:
        api.launch(request(work, slot="3"))
    refused = raised.value
    assert api.exit_code(refused) == exits.REFUSED
    for word in words:
        assert word in refused.problem
    if entry is OCCUPIED_AND_HELD:
        assert "relaunch-77" not in refused.problem
    assert refused.hint
    assert nothing_written() and rig.calls("start") == []
    [listed] = api.check(request(work, slot="3"))
    assert type(listed) is targets.SlotTaken


def test_a_named_missing_slot_with_no_hold_is_made_again_and_launched(work, harness, rig):
    rig.plan(slots={"3": {"state": "missing", "launchable": False}})
    assert api.check(request(work, slot="3")) == []
    got = api.launch(request(work, slot="3"))
    assert got.state != "failed"
    assert [c["numbers"] for c in rig.calls("create")] == [[3]]
    assert [c["slot"] for c in rig.calls("start")] == [3]


def test_a_named_missing_slot_a_park_reserves_is_refused_held(work, harness, rig):
    rig.plan(slots={"3": {"state": "missing", "launchable": False,
                          "hold": {"holder": "park-p1", "until": None}}})
    with pytest.raises(targets.SlotTaken) as raised:
        api.launch(request(work, slot="3"))
    assert raised.value.problem == "slot 3 is held by park-p1"
    assert "moxi launcher restore 3" in raised.value.hint
    assert rig.calls("create") == [] and rig.calls("start") == []


@pytest.mark.parametrize("entry, words, hint", [
    (None, "there is no slot 3", "moxi slots create"),
    # A live session named like the slot but with no registry row: slots reads it not
    # launchable, whatever its state, and its start refuses it no-slot. Not taken.
    ({"state": "free", "launchable": False, "created": None},
     "there is no slot 3 (a session of that name runs with no registry row)",
     "moxi slots create 3 makes it"),
    ({"state": "occupied", "launchable": False, "created": None, "label": "vim"},
     "there is no slot 3 (a session of that name runs with no registry row)",
     "moxi slots create 3 makes it"),
])
def test_a_named_slot_slots_has_no_slot_for_is_refused_as_missing(work, harness, rig,
                                                                   entry, words, hint):
    rig.plan(slots={"3": entry} if entry else {})
    with pytest.raises(targets.SlotMissing) as raised:
        api.launch(request(work, slot="3"))
    refused = raised.value
    assert refused.code == "slot-missing" and api.exit_code(refused) == exits.REFUSED
    assert words in refused.problem and hint in refused.hint
    assert "taken" not in refused.problem and "occupied" not in refused.problem
    assert nothing_written() and rig.calls("start") == []
    [listed] = api.check(request(work, slot="3"))
    assert type(listed) is targets.SlotMissing


@pytest.mark.parametrize("how, kind, code, words", [
    ("try-again", targets.SlotsBusy, exits.TEMPFAIL, "not answering"),
    ("error", targets.SlotsFailed, exits.ERROR, "TmuxError: tmux list-panes failed"),
    ("registry", targets.SlotsFailed, exits.ERROR, "RegistryError: the slots registry"),
    ("usage", catalog.BadValue, exits.USAGE, "lower-case letters")])
def test_slots_that_cant_show_the_named_slot_refuse_the_launch(work, harness, rig, how,
                                                               kind, code, words):
    rig.plan(show=how)
    with pytest.raises(kind) as raised:
        api.launch(request(work, slot="3"))
    assert api.exit_code(raised.value) == code and nothing_written()
    assert words in raised.value.problem
    [listed] = api.check(request(work, slot="3"))
    assert type(listed) is kind


def test_a_harness_missing_from_path_is_refused_before_the_row(work, rig, monkeypatch):
    monkeypatch.setenv("PATH", str(work))
    with pytest.raises(targets.NoCommand):
        api.launch(request(work))
    assert nothing_written() and rig.calls("start") == []


# -- refusals at the start, after the row -------------------------------------------------


def test_a_slot_taken_since_check_ends_the_row_failed_naming_the_holder(work, harness,
                                                                        rig):
    rig.plan(start="refused", refused={
        "reason": "occupied", "words": "slot 1 is occupied",
        "holder": {"label": "launcher:r0", "meta": {"request_id": "r0"}}})
    got = api.launch(request(work))
    assert (got.state, got.reason, got.exit_code) == ("failed", "occupied", exits.REFUSED)
    assert "launcher:r0" in got.line and "request_id r0" in got.line
    assert (row().state, row().reason) == ("failed", "occupied")
    # The same request again starts nothing and gives the stored outcome.
    again = api.launch(request(work))
    assert again.duplicate and again.exit_code == exits.REFUSED
    assert len(rig.calls("start")) == 1


def test_an_occupied_slot_that_is_also_held_names_the_last_launch(work, harness, rig):
    """slots refuses it `occupied`, and its holder is the last launch's label and meta."""
    rig.plan(start="refused", refused={
        "reason": "occupied", "words": "slot 1 runs a launch (launcher:r0); it ends "
                                       "through its own session",
        "holder": {"label": "launcher:r0", "meta": {"request_id": "r0",
                                                    "session_id": "s-0"}}})
    got = api.launch(request(work))
    assert (got.reason, got.exit_code) == ("occupied", exits.REFUSED)
    assert "slot 1 runs a launch" in got.line
    assert "(occupied by launcher:r0 (request_id r0, session_id s-0))" in got.line


def test_a_held_slot_at_start_names_the_hold(work, harness, rig):
    rig.plan(start="refused", refused={
        "reason": "held", "words": "slot 1 is held",
        "holder": {"holder": "relaunch-77", "until": 1900000000}})
    got = api.launch(request(work))
    assert (got.reason, got.exit_code) == ("held", exits.REFUSED)
    assert "relaunch-77" in got.line


def test_a_refusal_naming_nobody_gives_slots_words(work, harness, rig):
    rig.plan(start="refused", refused={"reason": "no-free-slot",
                                       "words": "every slot is taken"})
    got = api.launch(request(work))
    assert (got.state, got.reason, got.exit_code) == ("failed", "no-free-slot",
                                                      exits.REFUSED)
    assert "every slot is taken" in got.line and " by " not in got.line


def test_slots_lock_held_too_long_ends_the_row_try_again(work, harness, rig):
    rig.plan(start="try-again")
    got = api.launch(request(work))
    assert (got.state, got.reason, got.exit_code) == ("failed", targets.TRY_AGAIN,
                                                      exits.TEMPFAIL)
    assert targets.exit_of(row()) == exits.TEMPFAIL
    assert len(rig.calls("start")) == 1  # nothing retries


@pytest.mark.parametrize("how, words", [
    ("error", "TmuxError: tmux new-window failed"),
    ("registry", "RegistryError: the slots registry can't be read")])
def test_a_slots_failure_at_start_ends_the_row_spawn_failed_with_slots_words(
        work, harness, rig, how, words):
    rig.plan(start=how)
    got = api.launch(request(work))
    assert (got.state, got.reason, got.exit_code) == ("failed", targets.SPAWN_FAILED,
                                                      exits.ERROR)
    assert words in got.line
    [failed] = events(kind="start-failed")
    assert words in failed.detail["why"]
    assert (row().state, row().reason) == ("failed", targets.SPAWN_FAILED)


# -- the first turn -----------------------------------------------------------------------


def test_a_slot_launch_sends_the_first_turn_before_it_returns(work, harness, rig, turns):
    got = api.launch(request(work, brief=BRIEF))
    assert [c["session_id"] for c in turns.calls("wait_ready")] == [SID, SID]
    [given] = turns.calls("deliver")
    assert given["ref"] == "launcher:r1" and BRIEF in given["text"]
    # The brief is the first turn, not on the slot's argv.
    [call] = rig.calls("start")
    assert not any(BRIEF in word for word in call["argv"])
    assert (got.state, got.exit_code) == ("first-sent", 0)
    assert got.outcome is not None and got.outcome.outcome == "sent"
    assert "slot 1" in got.line and "delivered" in got.line
    assert row().state == "first-sent"


def test_a_slot_launch_that_never_gets_ready_ends_no_ready(work, harness, rig, turns):
    turns.plan(ready="timeout")
    got = api.launch(request(work, brief=BRIEF))
    assert (got.state, got.reason, got.exit_code) == ("failed", first.NO_READY,
                                                      exits.ERROR)
    assert turns.calls("deliver") == []


def test_without_turns_the_brief_is_on_the_slots_argv(work, harness, rig):
    got = api.launch(request(work, brief=BRIEF))
    [call] = rig.calls("start")
    assert call["argv"][1].startswith("Brief from launcher, launched by ann")
    assert got.outcome is None and got.state == "started"


def test_a_codex_slot_launch_answers_no_screen_and_names_the_slot_when_not_ready(
        work, rig, monkeypatch):
    """No Codex screen is declared: a Codex slot launch reads no screen, even with the
    startup settings on, and one whose session never got ready names its slot. Its folder's
    trust is settled on its argv, so the line no longer points at Codex's trust prompt."""
    screens_on()
    rig.plan(frames=[{"screen": "CLAUDE_TRUST_DIR"}])
    conn = store.connect()
    store.insert(conn, request_id="r1", by="ann", harness="codex", target="slot",
                 cwd=str(work), values={}, argv=["moxi-turns-codex-host"], env={},
                 posture="", brief=BRIEF)
    sent = []

    def send(conn, rid, *, pid=None, turns=None):
        sent.append(pid)
        return first.Outcome(rid, "no-ready", "failed", first.NO_READY, "not ready")

    composition = compose.Composition(
        harness="codex", mode="host", target="slot", argv=("moxi-turns-codex-host",),
        env={}, values={"cwd": str(work)}, first=BRIEF)
    launch = targets.Launch(conn=conn, request_id="r1", composition=composition,
                            argv=composition.argv, command="moxi-turns-codex-host",
                            env={}, cwd=str(work))
    monkeypatch.setattr(first, "send", send)
    try:
        started = targets.Slot().start(launch)
    finally:
        conn.close()
    assert rig.calls("read_screen") == [] and rig.calls("answer_screen") == []
    assert sent == [4343]  # the pane's pid finds Codex's host
    assert started.exit_code == exits.ERROR
    assert "folder-trust prompt" not in started.line and "slot 1" in started.line
    assert startup.listed("codex", fake, {"startup.trust_dialog": True,
                                          "startup.dev_channels_dialog": True,
                                          "startup.bypass_warning": True}) == []


# -- startup screens, through a launch ------------------------------------------------------


ALL = ["CLAUDE_TRUST_DIR", "CLAUDE_ADD_DIR", "CLAUDE_DEV_CHANNELS", "CLAUDE_BYPASS_WARNING",
       "CLAUDE_THEME_PICKER", "CLAUDE_WELCOME", "CLAUDE_CHROME_DIALOG"]


def test_with_the_settings_off_every_screen_on_the_list_is_still_read(work, harness, rig):
    got = api.launch(request(work))
    reads = rig.calls("read_screen")
    assert reads and all(r["screens"] == ALL for r in reads)
    assert rig.calls("answer_screen") == []
    assert (got.state, got.exit_code) == ("started", 0)


def test_a_trust_screen_that_shows_is_answered_and_recorded(work, harness, rig):
    screens_on(2)
    rig.plan(frames=[{"screen": "CLAUDE_TRUST_DIR"}, {"screen": None}],
             answers=[{"outcome": "gone"}])
    got = api.launch(request(work))
    reads = rig.calls("read_screen")
    assert reads[0]["screens"] == ALL and reads[0]["slot"] == 1
    [answer] = rig.calls("answer_screen")
    assert answer["screen"] == "CLAUDE_TRUST_DIR"
    # The answer is bounded by what remains of startup.wait_s, never more than 5 s.
    assert 1 <= answer["wait"] <= 2
    [seen] = events(kind=startup.EVENT)
    assert (seen.detail["screen"], seen.detail["outcome"]) == ("CLAUDE_TRUST_DIR",
                                                              "gone")
    # Without turns the loop runs to its bound, and the launch goes on.
    assert len(reads) > 2
    assert (got.state, got.exit_code) == ("started", 0)


def test_every_screen_is_watched_whatever_the_settings(work, harness, rig):
    screens_on(1, dev=True)
    api.launch(request(work))
    assert rig.calls("read_screen")[0]["screens"] == ALL


def test_a_screen_slots_cant_answer_that_still_shows_fails_screen_mismatch(
        work, harness, rig, turns):
    screens_on(3)
    turns.plan(ready="timeout")
    rig.plan(frames=[{"screen": "CLAUDE_TRUST_DIR"}],
             answers=[{"outcome": "mismatch", "why": "the option row is missing",
                       "capture": "/state/slots/mismatches/1.txt"}])
    got = api.launch(request(work, brief=BRIEF))
    assert (got.state, got.reason, got.exit_code) == ("failed", startup.SCREEN_MISMATCH,
                                                      exits.ERROR)
    assert "/state/slots/mismatches/1.txt" in got.line
    assert "the option row is missing" in got.line
    [failed] = events(kind="start-failed")
    assert failed.detail["capture"] == "/state/slots/mismatches/1.txt"
    # Asked once, read once more to see it still showing, and nothing more: no further
    # answer or read, no first turn.
    assert len(rig.calls("answer_screen")) == 1 and len(rig.calls("read_screen")) == 2
    [seen] = events(kind=startup.EVENT)
    assert seen.detail["outcome"] == "mismatch"
    assert turns.calls("deliver") == []
    assert targets.exit_of(row()) == exits.ERROR


def test_a_screen_slots_cant_answer_that_left_lets_the_launch_go_on(work, harness, rig,
                                                                   turns):
    """slots says `mismatch` when the screen left between the loop's read and its answer:
    a person attached and answered it. The launch goes on and sends its first turn."""
    screens_on(3)
    rig.plan(frames=[{"screen": "CLAUDE_TRUST_DIR"}, {"screen": None}],
             answers=[{"outcome": "mismatch",
                       "why": "the screen did not settle within 2 s"}])
    got = api.launch(request(work, brief=BRIEF))
    assert (got.state, got.reason) != ("failed", startup.SCREEN_MISMATCH)
    assert got.state == "first-sent" and got.exit_code == exits.OK
    assert events(kind="start-failed") == []
    assert len(rig.calls("answer_screen")) == 1
    assert [e.detail["outcome"] for e in events(kind=startup.EVENT)] == ["mismatch"]
    assert len(turns.calls("deliver")) == 1


def test_a_screen_not_settled_until_the_bound_runs_out_lets_the_launch_go_on(
        work, harness, rig):
    screens_on(2)
    rig.plan(frames=[{"screen": "CLAUDE_TRUST_DIR"}],
             answers=[{"outcome": "mismatch", "why": "not-settled: the marker moved",
                       "capture": "/state/slots/mismatches/2.txt"}])
    got = api.launch(request(work))
    # The watch ends at its bound with not-settled recorded, and the launch goes on,
    # with nothing to say the session is ready.
    assert (got.state, got.exit_code, got.reason) == ("started", 0,
                                                      targets.READY_UNKNOWN)
    assert len(rig.calls("answer_screen")) > 1
    seen = events(kind=startup.EVENT)
    assert {e.detail["outcome"] for e in seen} == {startup.NOT_SETTLED}
    assert {e.detail["answer"] for e in seen} == {"mismatch"}
    assert events(kind="start-failed") == []


def test_a_screen_not_settled_whose_screen_left_is_not_a_failure(work, harness, rig):
    screens_on(2)
    rig.plan(frames=[{"screen": "CLAUDE_TRUST_DIR"}, {"screen": None}],
             answers=[{"outcome": "mismatch", "why": "not-settled"}])
    got = api.launch(request(work))
    assert got.state == "started"
    [seen] = events(kind=startup.EVENT)
    assert seen.detail["outcome"] == startup.NOT_SETTLED
    assert len(rig.calls("answer_screen")) == 1


def test_a_screen_not_settled_then_answered_lets_the_launch_go_on(work, harness, rig):
    screens_on(3)
    rig.plan(frames=[{"screen": "CLAUDE_TRUST_DIR"}, {"screen": "CLAUDE_TRUST_DIR"},
                     {"screen": None}],
             answers=[{"outcome": "mismatch",
                       "why": "not-settled: the marker stayed on No, exit for 2 s"},
                      {"outcome": "gone"}])
    got = api.launch(request(work))
    assert got.state == "started" and got.exit_code == 0
    first_answer, second = events(kind=startup.EVENT)
    assert first_answer.detail["outcome"] == startup.NOT_SETTLED
    assert "stayed on" in first_answer.detail["why"]
    assert second.detail["outcome"] == "gone"
    assert row().reason == targets.READY_UNKNOWN


def test_a_screen_not_settled_then_an_ended_pane_fails_exited(work, harness, rig, turns):
    screens_on(3)
    turns.plan(ready="timeout")
    rig.plan(frames=[{"screen": "CLAUDE_TRUST_DIR"}], dead_status=1,
             answers=[{"outcome": "mismatch", "why": "not-settled: x"},
                      {"outcome": "ended"}])
    got = api.launch(request(work, brief=BRIEF))
    assert (got.state, got.reason) == ("failed", startup.EXITED)
    assert "pane status 1" in got.line
    assert [e.detail["outcome"] for e in events(kind=startup.EVENT)] == [
        startup.NOT_SETTLED, "ended"]
    assert turns.calls("deliver") == []


@pytest.mark.parametrize("why", ["the screen was still there 5 s after Enter",
                                 "not-settled: the marker did not move"])
def test_a_mismatch_whose_pane_died_fails_exited(work, harness, rig, turns, why):
    """A session that died after Enter on the trust screen comes back `mismatch` with
    the last read dead: it exited, it did not show another screen."""
    screens_on(3)
    turns.plan(ready="timeout")
    rig.plan(frames=[{"screen": "CLAUDE_TRUST_DIR"}], dead_status=1,
             answers=[{"outcome": "mismatch", "why": why, "dead": True,
                       "keys": ["Down", "Enter"]}])
    got = api.launch(request(work, brief=BRIEF))
    assert (got.state, got.reason, got.exit_code) == ("failed", startup.EXITED,
                                                      exits.ERROR)
    assert "pane status 1" in got.line
    assert len(rig.calls("answer_screen")) == 1
    [seen] = events(kind=startup.EVENT)
    assert seen.detail["keys"] == ["Down", "Enter"]
    assert turns.calls("deliver") == []


def test_a_pane_that_died_at_startup_fails_exited(work, harness, rig, turns):
    screens_on(2)
    turns.plan(ready="timeout")
    rig.plan(frames=[{"screen": None, "dead": True}], dead_status=1)
    got = api.launch(request(work, brief=BRIEF))
    assert (got.state, got.reason, got.exit_code) == ("failed", startup.EXITED,
                                                      exits.ERROR)
    assert "pane status 1" in got.line
    assert turns.calls("deliver") == []


def test_with_turns_the_loop_ends_when_the_session_is_ready(work, harness, rig, turns):
    screens_on(20)
    rig.plan(frames=[{"screen": "CLAUDE_TRUST_DIR"}, {"screen": None}])
    got = api.launch(request(work, brief=BRIEF))
    assert len(rig.calls("read_screen")) == 2
    assert got.state == "first-sent"
    # Asked by the minted id, then again by the sender.
    assert [c["session_id"] for c in turns.calls("wait_ready")] == [SID, SID]


# -- a launch the run queue made ----------------------------------------------------------


@pytest.fixture
def pane(rig):
    """A process of this test's own behind the slot's pane, and a slots that reads the slot
    ended once it has ended."""
    process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"],
                               start_new_session=os.name != "nt")
    rig.plan(pane_pid=process.pid, pane_ends=True)
    yield process
    if process.poll() is None:
        process.kill()
    process.wait()


def claude_trusts(*trusted_dirs: object, text: str | None = None) -> Path:
    path = Path(os.environ["CLAUDE_CONFIG_DIR"]) / ".claude.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text if text is not None else json.dumps(
        {"projects": {str(trusted_dir): {"hasTrustDialogAccepted": True}
                      for trusted_dir in trusted_dirs}}), encoding="utf-8")
    return path


def queued(work: Path, **typed) -> LaunchRequest:
    return dataclasses.replace(request(work, **typed), queued=True)


def queued_direct(work: Path, *, harness_name: str = "claude", first_turn: str | None = None,
                  relaunch_of: str | None = None) -> targets.Started:
    """A queued slot launch started on the target itself."""
    command = "agy" if harness_name == "antigravity" else harness_name
    conn = store.connect()
    try:
        if relaunch_of:
            store.insert(conn, request_id=relaunch_of, by="ann", harness=harness_name,
                         target="slot", cwd=str(work), values={}, argv=[command], env={},
                         posture="", session_id="0b0c3a1e-7f43-4c8e-9e0a-1d2b3c4d5e60")
        store.insert(conn, request_id="r1", by="ann", harness=harness_name, target="slot",
                     cwd=str(work), values={}, argv=[command], env={}, posture="",
                     session_id=SID, brief=first_turn, relaunch_of=relaunch_of)
        composition = compose.Composition(
            harness=harness_name, mode="interactive", target="slot", argv=(command,),
            env={}, values={"cwd": str(work)}, first=first_turn)
        return targets.Slot().start(targets.Launch(
            conn=conn, request_id="r1", composition=composition, argv=composition.argv,
            command=command, env=dict(os.environ), cwd=str(work), queued=True))
    finally:
        conn.close()


def exit_rows() -> list:
    conn = store.connect(create=False)
    try:
        return store.exits_log(conn)
    finally:
        conn.close()


def ended_at(pane, screen: str, reason: str) -> None:
    """The session behind `pane` was ended at `screen`, its row left failed `reason`."""
    assert pane.wait(timeout=10) is not None
    assert (row().state, row().reason) == ("failed", reason)
    [logged] = exit_rows()
    assert (logged.request_id, logged.verdict, logged.slot) == ("r1", "exited", "1")
    [event] = events(kind=targets.SCREEN_ENDED)
    assert event.detail == {"screen": screen, "reason": reason, "outcome": "exited",
                            "outcome_why": "its session was ended, so slot 1 is free",
                            "queued": True}
    # The failure was stored before the end, and does not say what came of it.
    [failed] = events(kind="start-failed")
    assert failed.id < event.id and "ended" not in failed.detail["why"]
    assert (fake.show(1).state, fake.show(1).launchable) == ("ended", True)


def test_queued_untrusted_refused_before_slot(work, harness, rig):
    path = claude_trusts("/elsewhere")
    got = api.launch(queued(work))
    assert (got.state, got.reason, got.exit_code) == (
        "failed", targets.NOT_TRUSTED, exits.REFUSED)
    assert rig.calls("start") == [] and rig.calls("respawn") == []
    assert (row().state, row().reason, row().slot) == ("failed", targets.NOT_TRUSTED,
                                                       None)
    assert str(work) in got.line and str(path) in got.line
    assert "moxi config set launcher startup.trust_dialog true; or trust the folder once " \
           "in a terminal session" in got.line
    [check] = events(kind=seed.CHECK_EVENT)
    assert check.detail == {"folder": str(work), "file": str(path), "verdict": "untrusted",
                            "why": "no entry trusts it", "queued": True}


def test_queued_trusted_starts(work, harness, rig):
    claude_trusts(work)
    screens_on(1, trust=False)
    assert api.launch(queued(work)).state == "started"
    [check] = events(kind=seed.CHECK_EVENT)
    assert check.detail["verdict"] == "trusted" and len(rig.calls("start")) == 1


def test_a_queued_slot_launch_records_the_queues_mark_and_one_by_hand_does_not(
        work, harness, rig):
    claude_trusts(work)
    screens_on(1, trust=False)
    assert api.launch(queued(work)).state == "started"
    assert row().values[waiter.QUEUED] is True
    assert api.launch(request(work, rid="r2", sid=None)).state == "started"
    assert row("r2").values[waiter.QUEUED] is False


def test_queued_unknown_starts(work, harness, rig):
    claude_trusts(text="{not json")
    screens_on(1, trust=False)
    assert api.launch(queued(work)).state == "started"
    [check] = events(kind=seed.CHECK_EVENT)
    assert check.detail["verdict"] == "unknown" and len(rig.calls("start")) == 1


def test_queued_trust_dialog_on_seeds_no_check(work, harness, rig):
    path = claude_trusts()
    screens_on(1)
    assert api.launch(queued(work)).state == "started"
    assert events(kind=seed.CHECK_EVENT) == []
    [seeded] = events(kind=seed.EVENT)
    assert seeded.detail["outcome"] == seed.SEEDED and str(work) in path.read_text()


def test_unqueued_untrusted_fails_at_screen_and_stays(work, harness, rig, pane):
    claude_trusts()
    rig.plan(frames=[{"screen": "CLAUDE_TRUST_DIR"}])
    got = api.launch(request(work))
    assert (got.state, got.reason) == ("failed", startup.SCREEN_NOT_ANSWERED)
    assert "waits in slot 1 for a person" in got.line
    assert events(kind=seed.CHECK_EVENT) == [] and events(kind=targets.SCREEN_ENDED) == []
    assert exit_rows() == [] and pane.poll() is None
    assert fake.show(1).state == "occupied"


def test_queued_screen_not_answered_ends_session(work, harness, rig, pane):
    claude_trusts(work)
    rig.plan(frames=[{"screen": "CLAUDE_DEV_CHANNELS"}], made_new=True)
    got = api.launch(queued(work))
    assert (got.state, got.reason, got.exit_code) == (
        "failed", startup.SCREEN_NOT_ANSWERED, exits.ERROR)
    assert "startup.dev_channels_dialog is off" in got.line
    assert "its session was ended, so slot 1 is free" in got.line
    assert "for a person" not in got.line and "made slot 1" in got.line
    ended_at(pane, "CLAUDE_DEV_CHANNELS", startup.SCREEN_NOT_ANSWERED)
    assert rig.calls("answer_screen") == []


def test_queued_screen_mismatch_ends_session(work, harness, rig, pane):
    screens_on(3)
    claude_trusts()
    rig.plan(frames=[{"screen": "CLAUDE_TRUST_DIR"}],
             answers=[{"outcome": "mismatch", "why": "the option row is missing",
                       "capture": "/state/slots/mismatches/1.txt"}])
    got = api.launch(queued(work))
    assert got.reason == startup.SCREEN_MISMATCH
    assert "/state/slots/mismatches/1.txt" in got.line and "slot 1 is free" in got.line
    ended_at(pane, "CLAUDE_TRUST_DIR", startup.SCREEN_MISMATCH)


def test_queued_agy_trust_screen_ends_session(work, rig, pane):
    rig.plan(frames=[{"screen": "AGY_TRUST_DIR"}])
    started = queued_direct(work, harness_name="antigravity")
    assert startup.AGY_TRUST_HINT in started.line
    assert "attach" not in started.line and "exit-session" not in started.line
    assert events(kind=seed.CHECK_EVENT) == []
    ended_at(pane, "AGY_TRUST_DIR", startup.SCREEN_NOT_ANSWERED)


def test_queued_no_ready_without_listed_screen_keeps_session(work, harness, rig, turns,
                                                             pane):
    claude_trusts(work)
    screens_on(1, trust=False)
    turns.plan(ready="timeout")
    got = api.launch(queued(work, brief=BRIEF))
    assert (got.state, got.reason) == ("failed", first.NO_READY)
    assert "attach to slot 1" in got.line
    assert exit_rows() == [] and events(kind=targets.SCREEN_ENDED) == []
    assert pane.poll() is None and fake.show(1).state == "occupied"


def test_queued_bound_at_screen_no_ready_ends_session(work, harness, rig, turns, pane):
    """The trust setting is on, but the watch ran out of time to answer the screen."""
    claude_trusts()
    screens_on(1)
    turns.plan(ready="timeout")
    rig.plan(frames=[{"screen": "CLAUDE_TRUST_DIR", "rows": ["Accessing workspace:"]}],
             answers=[{"outcome": "mismatch", "why": "not-settled"}])
    got = api.launch(queued(work, brief=BRIEF))
    assert (got.state, got.reason, got.exit_code) == ("failed", first.NO_READY, exits.ERROR)
    assert "CLAUDE_TRUST_DIR screen still showed in slot 1" in got.line
    assert "is off" not in got.line and "startup.wait_s" in got.line
    [failed] = events(kind="start-failed")
    assert (failed.detail["screen"], failed.detail["rows"]) == ("CLAUDE_TRUST_DIR",
                                                                ["Accessing workspace:"])
    ended_at(pane, "CLAUDE_TRUST_DIR", first.NO_READY)
    assert turns.calls("deliver") == []


def test_queued_screen_drawn_after_the_watch_names_its_setting(work, harness, rig, turns,
                                                               pane, monkeypatch):
    claude_trusts(work)
    turns.plan(ready="timeout")
    rig.plan(frames=[{"screen": "CLAUDE_DEV_CHANNELS"}])
    monkeypatch.setattr(startup, "watch", lambda *a, **kw: startup.Watched("bound"))
    got = api.launch(queued(work, brief=BRIEF))
    assert got.reason == first.NO_READY
    assert "startup.dev_channels_dialog is off" in got.line
    ended_at(pane, "CLAUDE_DEV_CHANNELS", first.NO_READY)


def test_queued_first_turn_unsendable_at_screen_ends_session(work, rig, pane, monkeypatch):
    """With no turns there is no ready wait, so the pane is read when the send fails."""
    claude_trusts(work)
    rig.plan(frames=[{"screen": "CLAUDE_DEV_CHANNELS"}])
    monkeypatch.setattr(startup, "watch", lambda *a, **kw: startup.Watched("bound"))
    started = queued_direct(work, first_turn=BRIEF)
    assert (started.state, started.reason) == ("failed", first.NO_TURNS)
    assert "slot 1 is free" in started.line
    assert pane.wait(timeout=10) is not None
    [event] = events(kind=targets.SCREEN_ENDED)
    assert (event.detail["reason"], event.detail["outcome"]) == (first.NO_TURNS, "exited")


def test_queued_exited_ends_nothing(work, harness, rig, turns):
    claude_trusts(work)
    rig.plan(frames=[{"screen": None, "dead": True}], dead_status=1, pane_pid=0)
    got = api.launch(queued(work))
    assert got.reason == startup.EXITED
    assert exit_rows() == [] and events(kind=targets.SCREEN_ENDED) == []


def test_queued_end_not_live_recorded(work, harness, rig, pane, monkeypatch):
    claude_trusts(work)
    rig.plan(frames=[{"screen": "CLAUDE_WELCOME"}])
    real = fake.read_screen

    def read_screen(*args, **kwargs):
        seen = real(*args, **kwargs)
        pane.kill()
        pane.wait()
        return seen

    monkeypatch.setattr(fake, "read_screen", read_screen)
    got = api.launch(queued(work))
    assert got.reason == startup.SCREEN_NOT_ANSWERED
    assert "could not be ended (launch r1 is not live); moxi slots list shows slot 1" \
        in got.line and "is free" not in got.line
    [logged] = exit_rows()
    assert (logged.verdict, logged.word) == ("refused", "not-live")
    [event] = events(kind=targets.SCREEN_ENDED)
    assert event.detail["outcome"] == "not-live"


def test_queued_end_no_process_recorded(work, harness, rig):
    claude_trusts(work)
    rig.plan(frames=[{"screen": "CLAUDE_WELCOME"}], pane_pid=0)
    got = api.launch(queued(work))
    assert "moxi slots list shows slot 1" in got.line and "is free" not in got.line
    [logged] = exit_rows()
    assert (logged.verdict, logged.word) == ("refused", "no-process")
    [event] = events(kind=targets.SCREEN_ENDED)
    assert event.detail["outcome"] == "no-process"


def test_queued_end_that_fails_says_so(work, harness, rig, pane, monkeypatch):
    from moxi import proc

    claude_trusts(work)
    rig.plan(frames=[{"screen": "CLAUDE_WELCOME"}])

    def end_tree(root, **kw):
        raise OSError("not permitted")

    monkeypatch.setattr(proc, "end_tree", end_tree)
    got = api.launch(queued(work))
    assert got.reason == startup.SCREEN_NOT_ANSWERED and "is free" not in got.line
    assert "not permitted" in got.line and "moxi slots list shows slot 1" in got.line
    [event] = events(kind=targets.SCREEN_ENDED)
    assert event.detail["outcome"] == "not-exited" and pane.poll() is None


def test_queued_relaunch_ended_not_flagged(work, rig, pane):
    claude_trusts(work)
    rig.plan(frames=[{"screen": "CLAUDE_DEV_CHANNELS"}])
    started = queued_direct(work, relaunch_of="r0")
    assert (started.state, started.finding) == ("failed", None)
    assert events(kind=targets.FLAGGED) == []
    ended_at(pane, "CLAUDE_DEV_CHANNELS", startup.SCREEN_NOT_ANSWERED)


# -- the loop itself, on a clock of its own -------------------------------------------------


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


def loop_api(clock: Clock, frames: list, answers: list, *, answer_takes: float = 0.0,
             fail_read: Exception | None = None, status: int | None = None,
             overrun: float = 0.0):
    """slots' screen calls on `clock`: each read gives the next of `frames` (`screen`, a
    screen constant's name or None, and `dead`), each answer the next of `answers`, and
    `show` the pane's exit `status`. An answer takes `answer_takes` seconds, at most its
    `wait`, plus `overrun` (slots' wait for a screen to leave after Enter)."""
    seen = SimpleNamespace(reads=[], answers=[])

    def read_screen(slot, screens):
        if fail_read is not None:
            raise fail_read
        seen.reads.append(clock.now)
        frame = frames[min(len(seen.reads) - 1, len(frames) - 1)]
        name = frame.get("screen")
        return fake.Seen(fake.SCREENS[name] if name else None, full=True, why="",
                         dead=frame.get("dead", False), pane_id="%7")

    def answer_screen(slot, screen, wait_s=5):
        seen.answers.append(wait_s)
        answer = answers[min(len(seen.answers) - 1, len(answers) - 1)]
        clock.now += min(answer_takes, wait_s) + overrun
        last = fake.Seen(screen, full=False, why=answer.get("why", ""),
                         dead=answer.get("dead", False), pane_id="%7")
        return fake.Answer(answer["outcome"], screen, answer.get("why", ""), last,
                           answer.get("capture"), tuple(answer.get("keys", ())))

    def show(slot):
        return fake.make_slot(slot, "occupied", dead_status=status)

    seen.api = SimpleNamespace(
        read_screen=read_screen, answer_screen=answer_screen, show=show,
        SlotsError=fake.SlotsError, Refused=fake.Refused, TryAgain=fake.TryAgain,
        TmuxError=fake.TmuxError, RegistryError=fake.RegistryError,
        UsageError=fake.UsageError)
    return seen


@pytest.fixture
def conn():
    conn = store.connect()
    store.insert(conn, request_id="r1", by="ann", harness="claude",
                 target="slot", cwd="/w", values={}, argv=["claude"], env={}, posture="",
                 session_id=SID)
    yield conn
    conn.close()


TRUST = [startup.Listed("CLAUDE_TRUST_DIR", fake.CLAUDE_TRUST_DIR, "startup.trust_dialog",
                        answer=True)]
SHOWING = {"screen": "CLAUDE_TRUST_DIR"}
NONE = {"screen": None}


def watch(conn, clock, seen, **kw):
    return startup.watch(conn, "r1", 1, TRUST, api=seen.api, clock=clock,
                         sleep=clock.sleep, **kw)


def test_a_screen_that_never_shows_runs_the_loop_to_its_bound(conn):
    clock = Clock()
    seen = loop_api(clock, [NONE], [])
    got = watch(conn, clock, seen, wait_s=20)
    assert got.ended == "bound" and not got.failed
    # Every 250 ms, sending nothing.
    assert len(seen.reads) == 80 and seen.answers == []
    assert seen.reads[1] - seen.reads[0] == pytest.approx(0.25)


def test_the_loop_ends_once_the_session_is_ready(conn):
    clock = Clock()
    seen = loop_api(clock, [NONE], [])
    asked = []

    def ready(timeout):
        asked.append(timeout)
        clock.now += timeout
        if len(asked) < 3:
            raise TimeoutError("not yet")
        return SimpleNamespace(session_id=SID)

    got = watch(conn, clock, seen, wait_s=20, ready=ready)
    assert got.ended == "ready" and len(seen.reads) == 3
    assert asked == [0.25, 0.25, 0.25]


def test_each_answer_gets_what_remains_of_the_bound_at_most_5_s(conn):
    clock = Clock()
    seen = loop_api(clock, [SHOWING], [{"outcome": "gone"}], answer_takes=4.0)
    got = watch(conn, clock, seen, wait_s=12)
    # 12 s: answers at 0 (wait 5), 4 (5), 8 (4); at 12 the bound is spent.
    assert seen.answers == [5.0, 5.0, 4.0]
    assert got.ended == "bound"
    assert [a for _, a in got.answered] == ["gone", "gone", "gone"]


def test_an_answer_that_runs_past_its_wait_is_measured_on_the_clock(conn):
    clock = Clock()
    seen = loop_api(clock, [SHOWING], [{"outcome": "gone"}], answer_takes=5.0,
                    overrun=5.0)
    got = watch(conn, clock, seen, wait_s=12)
    # Asked at 0 (wait 5), back at 10 with 2 s left: asked again (wait 2), back at 17,
    # 5 s past the bound, and nothing more is asked.
    assert seen.answers == [5.0, 2.0] and got.ended == "bound"
    assert clock.now == pytest.approx(17.0)


def test_no_answer_is_started_with_less_than_a_second_left(conn):
    clock = Clock()
    seen = loop_api(clock, [NONE, SHOWING], [{"outcome": "gone"}])
    got = watch(conn, clock, seen, wait_s=1, interval=0.25)
    # The screen shows at 0.25 s, with 0.75 s left: too little to answer, and since slots
    # never said it could not answer it, the loop just ends at its bound.
    assert seen.answers == [] and got.ended == "bound" and not got.failed


NOT_SETTLED = {"outcome": "mismatch", "why": "not-settled: two rows marked",
               "capture": "/c"}


def test_a_screen_not_settled_is_asked_again_until_the_bound_runs_out(conn):
    clock = Clock()
    seen = loop_api(clock, [SHOWING], [NOT_SETTLED], answer_takes=2.0)
    got = watch(conn, clock, seen, wait_s=6)
    # Asked at 0 (wait 5), at 2.25 (3.75) and at 4.5 (1.5), one interval after each
    # answer; at 6 the bound is spent. The watch ends there, not failed: the ready wait
    # decides.
    assert seen.answers == [5.0, 3.75, 1.5]
    assert (got.ended, got.reason, got.capture) == ("bound", None, None)
    assert [a for _, a in got.answered] == [startup.NOT_SETTLED] * 3
    detail = [e.detail for e in store.events(conn, "r1")]
    assert [d["outcome"] for d in detail] == [startup.NOT_SETTLED] * 3
    assert {d["answer"] for d in detail} == {"mismatch"}
    assert {d["capture"] for d in detail} == {"/c"}


def test_a_screen_not_settled_with_under_a_second_left_is_not_asked_again(conn):
    clock = Clock()
    seen = loop_api(clock, [SHOWING], [NOT_SETTLED], answer_takes=2.5)
    got = watch(conn, clock, seen, wait_s=3)
    # Asked at 0 (wait 3); at 2.75 only 0.25 s is left, and the screen still shows.
    assert seen.answers == [3.0]
    assert got.ended == "bound" and not got.failed


def test_a_screen_not_settled_then_answered_goes_on(conn):
    clock = Clock()
    seen = loop_api(clock, [SHOWING, SHOWING, NONE],
                    [{"outcome": "mismatch", "why": "not-settled: the marker did not move"},
                     {"outcome": "gone"}], answer_takes=2.0)
    got = watch(conn, clock, seen, wait_s=6)
    assert got.ended == "bound" and not got.failed
    assert got.answered == (("CLAUDE_TRUST_DIR", startup.NOT_SETTLED),
                            ("CLAUDE_TRUST_DIR", "gone"))
    detail = [e.detail for e in store.events(conn, "r1")]
    assert [d["outcome"] for d in detail] == [startup.NOT_SETTLED, "gone"]
    assert detail[0]["why"] == "not-settled: the marker did not move"


def test_a_screen_not_settled_whose_screen_left_ends_at_the_bound(conn):
    clock = Clock()
    seen = loop_api(clock, [SHOWING, NONE], [NOT_SETTLED], answer_takes=1.0)
    got = watch(conn, clock, seen, wait_s=3)
    assert seen.answers == [3.0]
    assert got.ended == "bound" and not got.failed and got.capture is None


def test_a_screen_not_settled_then_an_ended_pane_fails_exited_with_its_status(conn):
    clock = Clock()
    seen = loop_api(clock, [SHOWING], [NOT_SETTLED, {"outcome": "ended"}],
                    answer_takes=1.0, status=0)
    got = watch(conn, clock, seen, wait_s=10)
    assert (got.ended, got.reason) == ("failed", startup.EXITED)
    assert "pane status 0" in got.why and len(seen.answers) == 2
    assert [a for _, a in got.answered] == [startup.NOT_SETTLED, "ended"]


@pytest.mark.parametrize("why", [
    "the option row is missing",
    "",
    "the screen was not-settled",  # the word must lead
    "not-settledness",             # and be the whole word
    "Not-settled: two rows",
])
def test_any_other_mismatch_whose_screen_still_shows_fails_screen_mismatch(conn, why):
    clock = Clock()
    seen = loop_api(clock, [SHOWING], [{"outcome": "mismatch", "why": why,
                                        "capture": "/c"}], answer_takes=1.0)
    got = watch(conn, clock, seen, wait_s=20)
    # One read, one answer, one read straight after that still shows the screen, then
    # nothing more: no pause, no further read, no second answer.
    assert seen.answers == [5.0] and seen.reads == [0.0, 1.0]
    assert (got.ended, got.reason, got.capture) == ("failed", startup.SCREEN_MISMATCH,
                                                     "/c")
    assert "CLAUDE_TRUST_DIR" in got.why and why in got.why
    assert got.answered == (("CLAUDE_TRUST_DIR", "mismatch"),)
    [event] = store.events(conn, "r1")
    assert event.detail["outcome"] == "mismatch" and "answer" not in event.detail


def test_a_mismatch_whose_screen_left_goes_on_watching(conn):
    clock = Clock()
    seen = loop_api(clock, [SHOWING, NONE], [{"outcome": "mismatch",
                                              "why": "the screen did not settle within 2 s",
                                              "capture": "/c"}])
    got = watch(conn, clock, seen, wait_s=2)
    assert got.ended == "bound" and not got.failed and seen.answers == [2.0]
    assert got.answered == (("CLAUDE_TRUST_DIR", "mismatch"),)
    assert len(seen.reads) > 2


def test_a_mismatch_whose_screen_left_then_came_back_is_answered_again(conn):
    clock = Clock()
    seen = loop_api(clock, [SHOWING, NONE, SHOWING, NONE],
                    [{"outcome": "mismatch", "why": "the screen did not settle"},
                     {"outcome": "gone"}])
    got = watch(conn, clock, seen, wait_s=2)
    assert not got.failed
    assert got.answered == (("CLAUDE_TRUST_DIR", "mismatch"),
                            ("CLAUDE_TRUST_DIR", "gone"))


def test_a_mismatch_whose_pane_died_by_the_read_after_fails_exited(conn):
    clock = Clock()
    seen = loop_api(clock, [SHOWING, {"screen": None, "dead": True}],
                    [{"outcome": "mismatch", "why": "the option row is missing"}],
                    status=1)
    got = watch(conn, clock, seen, wait_s=20)
    assert (got.ended, got.reason) == ("failed", startup.EXITED)
    assert "pane status 1" in got.why


def test_a_mismatch_whose_read_after_fails_stops_the_watch(conn):
    clock = Clock()
    seen = loop_api(clock, [SHOWING], [{"outcome": "mismatch", "why": "x"}])
    reads = []
    real = seen.api.read_screen

    def read_screen(slot, screens):
        reads.append(slot)
        if len(reads) > 1:
            raise fake.TmuxError("tmux capture-pane failed")
        return real(slot, screens)

    seen.api.read_screen = read_screen
    got = watch(conn, clock, seen, wait_s=20)
    assert got.ended == "stopped" and not got.failed and "capture-pane" in got.why


@pytest.mark.parametrize("why", ["not-settled", "not-settled: two rows marked",
                                 "not-settled (2 s)", "not-settled. the marker moved"])
def test_a_why_led_by_the_word_not_settled_is_not_settled(conn, why):
    clock = Clock()
    seen = loop_api(clock, [SHOWING, NONE], [{"outcome": "mismatch", "why": why}])
    got = watch(conn, clock, seen, wait_s=2)
    assert got.ended == "bound" and not got.failed
    assert got.answered == (("CLAUDE_TRUST_DIR", startup.NOT_SETTLED),)


def test_not_ended_goes_on_watching(conn):
    clock = Clock()
    seen = loop_api(clock, [SHOWING, NONE], [{"outcome": "not-ended"}])
    got = watch(conn, clock, seen, wait_s=2)
    assert got.ended == "bound" and not got.failed
    assert got.answered == (("CLAUDE_TRUST_DIR", "not-ended"),)


def test_an_answer_word_the_loop_does_not_know_stops_the_watch(conn):
    clock = Clock()
    seen = loop_api(clock, [SHOWING], [{"outcome": "sideways"}])
    got = watch(conn, clock, seen, wait_s=20)
    assert got.ended == "stopped" and not got.failed and "sideways" in got.why


@pytest.mark.parametrize("frames, answers, status, why", [
    ([{"screen": None, "dead": True}], [], None, "exited before it was ready"),
    ([{"screen": None, "dead": True}], [], 137, "pane status 137"),
    ([{"screen": None, "dead": True}], [], 0, "pane status 0"),
    ([SHOWING], [{"outcome": "ended"}], 1, "pane status 1"),
    ([SHOWING], [{"outcome": "ended-without-screen"}], 1, "pane status 1"),
    ([SHOWING], [{"outcome": "no-pane"}], None, "exited before it was ready"),
    ([SHOWING, {"screen": None, "dead": True}], [NOT_SETTLED], 0, "pane status 0"),
    ([SHOWING], [{"outcome": "mismatch", "why": "the screen was still there", "dead": True}],
     1, "pane status 1"),
    ([SHOWING], [{**NOT_SETTLED, "dead": True}], None, "exited before it was ready"),
])
def test_a_dead_or_gone_pane_fails_exited(conn, frames, answers, status, why):
    clock = Clock()
    seen = loop_api(clock, frames, answers, status=status)
    got = watch(conn, clock, seen, wait_s=20)
    assert (got.ended, got.reason) == ("failed", startup.EXITED) and why in got.why


def test_a_pane_that_is_alive_is_not_dead_whatever_its_last_status(conn):
    clock = Clock()
    seen = loop_api(clock, [{"screen": None, "dead": False}], [], status=0)
    assert watch(conn, clock, seen, wait_s=1).ended == "bound"


def test_a_read_matches_the_screen_object_slots_gives(conn):
    clock = Clock()
    seen = loop_api(clock, [SHOWING, NONE], [{"outcome": "gone"}])
    got = watch(conn, clock, seen, wait_s=2)
    assert got.answered == (("CLAUDE_TRUST_DIR", "gone"),)
    # Another screen than the ones enabled is not answered.
    clock = Clock()
    other = loop_api(clock, [{"screen": "CLAUDE_EXIT_DIALOG"}], [{"outcome": "gone"}])
    assert watch(conn, clock, other, wait_s=1).ended == "bound"
    assert other.answers == []


@pytest.mark.parametrize("error", [fake.TmuxError("tmux capture-pane failed"),
                                   fake.TryAgain("the server is not answering yet"),
                                   fake.RegistryError("the slots registry can't be read"),
                                   fake.Refused("no-slot", "there is no slot 1")])
def test_slots_that_cant_be_read_stop_the_loop_without_failing(conn, error):
    clock = Clock()
    seen = loop_api(clock, [], [], fail_read=error)
    got = watch(conn, clock, seen, wait_s=20)
    assert got.ended == "stopped" and not got.failed and str(error) in got.why
    [event] = store.events(conn, "r1")
    assert event.kind == startup.EVENT and event.detail["outcome"] == "stopped"


@pytest.mark.parametrize("error", [fake.TmuxError("tmux send-keys failed"),
                                   fake.RegistryError("the slots registry can't be read")])
def test_slots_that_cant_answer_stop_the_loop_without_failing(conn, error):
    clock = Clock()
    seen = loop_api(clock, [SHOWING], [])

    def answer_screen(slot, screen, wait_s=5):
        raise error

    seen.api.answer_screen = answer_screen
    got = watch(conn, clock, seen, wait_s=20)
    assert got.ended == "stopped" and not got.failed and str(error) in got.why


def test_the_keys_slots_sent_are_recorded(conn):
    clock = Clock()
    seen = loop_api(clock, [SHOWING, NONE], [{"outcome": "gone", "keys": ["Down", "Enter"]}])
    watch(conn, clock, seen, wait_s=2)
    [event] = store.events(conn, "r1")
    assert event.detail["keys"] == ["Down", "Enter"]


def settings_of(*, trust=False, dev=False, bypass=False) -> dict:
    return {"startup.trust_dialog": trust, "startup.dev_channels_dialog": dev,
            "startup.bypass_warning": bypass}


def test_the_startup_list_holds_every_screen_with_its_setting():
    got = startup.listed("claude", fake, settings_of(trust=True))
    assert [(e.name, e.screen, e.setting, e.answer) for e in got] == [
        ("CLAUDE_TRUST_DIR", fake.CLAUDE_TRUST_DIR, "startup.trust_dialog", True),
        ("CLAUDE_ADD_DIR", fake.CLAUDE_ADD_DIR, None, False),
        ("CLAUDE_DEV_CHANNELS", fake.CLAUDE_DEV_CHANNELS, "startup.dev_channels_dialog",
         False),
        ("CLAUDE_BYPASS_WARNING", fake.CLAUDE_BYPASS_WARNING, "startup.bypass_warning",
         False),
        ("CLAUDE_THEME_PICKER", fake.CLAUDE_THEME_PICKER, None, False),
        ("CLAUDE_WELCOME", fake.CLAUDE_WELCOME, None, False),
        ("CLAUDE_CHROME_DIALOG", fake.CLAUDE_CHROME_DIALOG, None, False)]
    off = startup.listed("claude", fake, settings_of())
    assert len(off) == 7 and not any(e.answer for e in off)
    on = startup.listed("claude", fake, settings_of(trust=True, dev=True, bypass=True))
    # A screen with no setting is never answered, whatever the settings say.
    assert [e.answer for e in on] == [True, False, True, True, False, False, False]


def test_slots_exit_dialog_is_never_on_the_startup_list():
    names = [name for _, name in startup.SCREENS["claude"]]
    assert "CLAUDE_EXIT_DIALOG" not in names
    all_names = {name for entries in startup.SCREENS.values() for _, name in entries}
    assert set(startup.HINTS) == all_names | {"AGY_FILE_ACCESS"}


def test_an_older_slots_without_the_add_dir_screen_is_watched_for_the_others():
    older = SimpleNamespace(**{name: screen for name, screen in fake.SCREENS.items()
                               if name != startup.ADD_DIR_SCREEN})
    got = startup.listed("claude", older, settings_of(), scratch_dir="/cache/launch-r1")
    assert [e.name for e in got] == [name for name in ALL if name != startup.ADD_DIR_SCREEN]


def test_an_older_slots_skips_only_an_undeclared_screen_with_no_setting():
    older = SimpleNamespace()
    assert startup.listed("antigravity", older) == []
    with pytest.raises(AttributeError):
        startup.listed("claude", older, settings_of())


def test_the_screens_are_read_from_slots_api_module_only():
    elsewhere = SimpleNamespace(screens=SimpleNamespace(
        CLAUDE_TRUST_DIR=fake.CLAUDE_TRUST_DIR,
        CLAUDE_DEV_CHANNELS=fake.CLAUDE_DEV_CHANNELS,
        CLAUDE_BYPASS_WARNING=fake.CLAUDE_BYPASS_WARNING))
    with pytest.raises(AttributeError):
        startup.listed("claude", elsewhere, settings_of(trust=True, dev=True, bypass=True))


# -- the install questions ------------------------------------------------------------------


KEYS = ("startup.trust_dialog", "startup.dev_channels_dialog", "startup.bypass_warning")


def shown(capsys) -> dict:
    """`moxi config launcher show --json`, by key."""
    from moxi import cli

    capsys.readouterr()
    assert cli.main(["config", "launcher", "show", "--json"]) == 0
    return {item["name"]: item for item in json.loads(capsys.readouterr().out)}


def test_the_startup_switches_are_the_core_install_questions_suggested_off():
    """Declared as `QUESTIONS`, so `moxi install` asks them under the core's rules (once,
    only with slots, and nothing asked or recorded with no one at the keyboard, an
    agent's terminal included; the core's own tests hold the asking), and the launcher
    has no setup of its own that could ask them another way."""
    from moxi.units import switch_problem

    found = modules.load("launcher")
    assert found.state == modules.PRESENT, found.reason
    assert tuple(found.questions) == KEYS and dict(found.questions) == module.QUESTIONS
    assert found.questions_yes == () and found.setup is None
    schema = config.schema_for(found)
    for key in KEYS:
        assert switch_problem(schema, key) is None
        assert schema.keys[key].default is False and schema.keys[key].needs == "slots"


def test_the_install_questions_are_noun_phrases_that_say_what_each_answer_writes():
    for key, text in module.QUESTIONS.items():
        assert text == text.strip() and "\n" not in text
        assert text[0].islower() and not text.endswith((".", "?", "!"))
        assert f"launcher: {text}? [y/N] ".count("?") == 1
    trust = module.QUESTIONS["startup.trust_dialog"]
    assert "git root" in trust and "~/.claude.json" in trust
    assert "answer the screen if it still shows" in trust
    assert "development-channels" in module.QUESTIONS["startup.dev_channels_dialog"]
    bypass = module.QUESTIONS["startup.bypass_warning"]
    assert "Yes, I accept" in bypass and "~/.claude/settings.json" in bypass
    assert "skipDangerousModePermissionPrompt" in bypass


def test_show_json_marks_each_unanswered_and_suggested_off(capsys):
    items = shown(capsys)
    for key in KEYS:
        assert items[key]["install"] == {"question": module.QUESTIONS[key],
                                         "answered": False, "suggested": False,
                                         "settled": False}
    assert items["startup.wait_s"]["install"] is None


def test_an_answer_an_earlier_install_wrote_carries_over(capsys):
    """A machine whose earlier install wrote a startup key into the config file: the key
    counts as answered, with its value, so install won't ask it and the page shows no
    suggestion for it."""
    config.set_value("launcher", "startup.trust_dialog", value=True, by="moxi install")
    config.set_value("launcher", "startup.bypass_warning", value=False, by="moxi install")
    items = shown(capsys)
    assert items["startup.trust_dialog"]["install"]["answered"] is True
    assert items["startup.trust_dialog"]["value"] is True
    assert items["startup.bypass_warning"]["install"]["answered"] is True
    assert items["startup.bypass_warning"]["value"] is False
    assert items["startup.dev_channels_dialog"]["install"]["answered"] is False


def test_config_answer_answers_a_startup_choice(capsys):
    from moxi import cli

    capsys.readouterr()
    assert cli.main(["config", "answer", "launcher", "startup.bypass_warning", "on",
                     "--by", "ui"]) == 0
    assert config.history("launcher", "startup.bypass_warning")[-1]["by"] == "ui"
    items = shown(capsys)
    assert items["startup.bypass_warning"]["install"]["answered"] is True
    assert items["startup.bypass_warning"]["value"] is True
    assert items["startup.trust_dialog"]["install"]["answered"] is False
    # startup.wait_s is no install question.
    assert cli.main(["config", "answer", "launcher", "startup.wait_s", "on"]) == 3


# -- the fake's listing ---------------------------------------------------------------------


def test_the_fake_lists_the_scripts_slots_in_number_order(rig):
    assert fake.list_slots() == fake.Listing(ok=True)
    rig.plan(slots={"10": {"state": "free", "launchable": True},
                    "2": {"state": "occupied", "launchable": False,
                          "hold": {"holder": "planner", "until": 5.0},
                          "last": {"at": 2.0, "label": "x", "meta": {"request_id": "r"}}},
                    "7": {"state": "occupied", "launchable": False, "created": None}})
    listing = fake.list_slots()
    assert listing.ok and listing.why == ""
    assert [(s.number, s.state, s.launchable) for s in listing.slots] == [
        (2, "occupied", False), (10, "free", True)]
    assert listing.slots[0].hold == fake.Hold("planner", 5.0)
    assert listing.slots[0].last == fake.Last(2.0, "x", {"request_id": "r"})
    assert [s.number for s in listing.unregistered] == [7]
    assert listing.slots[0] == fake.show(2)


def test_the_fake_says_when_the_slots_cannot_be_read(rig):
    rig.plan(list="error", slots={"1": {"state": "free", "launchable": True}})
    listing = fake.list_slots()
    assert not listing.ok and listing.why and listing.slots == ()


def test_a_start_records_the_slot_it_placed_in_the_script(rig, tmp_path):
    rig.plan(placed=4, slots={"1": {"state": "free", "launchable": True}})
    meta = {"request_id": "r1"}
    fake.start(None, ["true"], env={}, cwd=str(tmp_path), label="launcher:r1", meta=meta,
               create=True)
    fake.start(1, ["true"], env={}, cwd=str(tmp_path), label="launcher:r2",
               meta={"request_id": "r2"})
    written = json.loads((rig.dir / "script.json").read_text())
    assert written["placed"] == 4
    assert written["slots"] == {
        "1": {"state": "occupied", "launchable": False, "label": "launcher:r2",
              "meta": {"request_id": "r2"}},
        "4": {"state": "occupied", "launchable": False, "label": "launcher:r1",
              "meta": meta}}


def test_a_start_told_to_wait_places_nothing_until_it_has(rig, tmp_path, monkeypatch):
    waited = []

    def wait(seconds):
        waited.append(seconds)
        assert "slots" not in json.loads((rig.dir / "script.json").read_text())

    monkeypatch.setattr(fake.time, "sleep", wait)
    rig.plan(start_wait_s=7)
    fake.start(None, ["true"], env={}, cwd=str(tmp_path), label="launcher:r1",
               meta={"request_id": "r1"}, create=True)
    assert waited == [7]
    assert "1" in json.loads((rig.dir / "script.json").read_text())["slots"]


def test_a_slot_one_process_started_in_reads_taken_in_another(rig, tmp_path):
    fake.start(3, ["true"], env={}, cwd=str(tmp_path), label="launcher:r1",
               meta={"request_id": "r1"})
    mine = fake.show(3)
    assert (mine.state, mine.pane_id, mine.pane_pid) == ("occupied", "%7", 4343)
    code = ("import json, launcher_fake_slots as fake\n"
            "print(json.dumps([[s.number, s.state, s.launchable, s.label, s.last.meta, "
            "s.pane_id] for s in fake.list_slots().slots]))")
    ran = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                         env={**os.environ, "PYTHONPATH": str(TESTS)}, check=True)
    assert json.loads(ran.stdout) == [
        [3, "occupied", False, "launcher:r1", {"request_id": "r1"}, None]]


# -- the fake against slots as built ----------------------------------------------------------

#: Every name the launcher reads from slots' API module.
USED = ("supported", "list_slots", "show", "create", "start", "read_screen", "answer_screen",
        "SlotsError", "Refused", "TryAgain", "TmuxError", "RegistryError", "UsageError",
        "AGY_CARD", "AGY_FILE_ACCESS", "AGY_QUOTA", "AGY_TRUST_DIR", "CLAUDE_TRUST_DIR",
        "CLAUDE_ADD_DIR", "CLAUDE_DEV_CHANNELS", "CLAUDE_BYPASS_WARNING",
        "CLAUDE_THEME_PICKER", "CLAUDE_WELCOME", "CLAUDE_CHROME_DIALOG")
#: The shapes the launcher reads, as the fake gives them.
SHAPES = ("Support", "Hold", "RunEnd", "Last", "Slot", "Listing", "Placed", "Screen", "Seen",
          "Answer")


@pytest.fixture
def real_slots(monkeypatch):
    """slots' own API module; skips when slots is not installed."""
    monkeypatch.delenv(slots.SLOTS_ENV, raising=False)
    if not modules.available("slots"):
        pytest.skip("slots is not installed")
    found = slots.api()
    assert found is not None, "slots is installed but its API did not load"
    return found


def _model(api_module):
    """The module slots' API takes its shapes and words from, reached through the API,
    since the launcher reads slots only through its API module."""
    return sys.modules[api_module.Answer.__module__]


def _fields(cls) -> list[tuple[str, object]]:
    import dataclasses

    return [(f.name, f.default) for f in dataclasses.fields(cls)]


def test_the_launcher_reads_only_names_slots_api_has(real_slots):
    assert real_slots.__name__ == "moxi_slots.api"
    missing = [name for name in USED if not hasattr(real_slots, name)]
    assert missing == []
    got = startup.listed("claude", real_slots, settings_of(trust=True, dev=True, bypass=True))
    assert [(e.name, e.screen) for e in got] == [
        ("CLAUDE_TRUST_DIR", real_slots.CLAUDE_TRUST_DIR),
        ("CLAUDE_ADD_DIR", real_slots.CLAUDE_ADD_DIR),
        ("CLAUDE_DEV_CHANNELS", real_slots.CLAUDE_DEV_CHANNELS),
        ("CLAUDE_BYPASS_WARNING", real_slots.CLAUDE_BYPASS_WARNING),
        ("CLAUDE_THEME_PICKER", real_slots.CLAUDE_THEME_PICKER),
        ("CLAUDE_WELCOME", real_slots.CLAUDE_WELCOME),
        ("CLAUDE_CHROME_DIALOG", real_slots.CLAUDE_CHROME_DIALOG)]
    assert startup.listed("antigravity", real_slots) == [
        startup.Listed("AGY_TRUST_DIR", real_slots.AGY_TRUST_DIR, None, answer=False)]


def test_the_fakes_shapes_are_slots_own(real_slots):
    for name in SHAPES:
        assert _fields(getattr(fake, name)) == _fields(getattr(real_slots, name)), name
    assert _fields(fake.Items) == _fields(type(real_slots.CLAUDE_EXIT_DIALOG.items))
    assert _fields(fake.NamedDir) == _fields(type(real_slots.CLAUDE_ADD_DIR.named_dir))
    assert fake.REASONS == real_slots.REASONS


def test_the_fakes_errors_are_slots_own(real_slots):
    for name in ("Refused", "TryAgain", "TmuxError", "RegistryError", "UsageError"):
        assert issubclass(getattr(real_slots, name), real_slots.SlotsError), name
        assert issubclass(getattr(fake, name), fake.SlotsError), name
    assert issubclass(real_slots.UsageError, ValueError)
    assert issubclass(fake.UsageError, ValueError)
    refused = real_slots.Refused("held", "slot 2 is held", {"holder": "x", "until": 1.0})
    assert (refused.reason, refused.words, refused.holder) == (
        "held", "slot 2 is held", {"holder": "x", "until": 1.0})


def test_the_fakes_calls_take_slots_own_arguments(real_slots):
    import inspect

    for name in ("supported", "list_slots", "show", "create", "start", "respawn", "hold",
                 "release", "settle", "read_screen", "answer_screen"):
        mine = inspect.signature(getattr(fake, name)).parameters
        theirs = inspect.signature(getattr(real_slots, name)).parameters
        assert [(p.name, p.kind, p.default) for p in mine.values()] == [
            (p.name, p.kind, p.default) for p in theirs.values()], name


def test_the_fakes_screens_are_slots_own(real_slots):
    for name in fake.SCREENS:
        mine, theirs = getattr(fake, name), getattr(real_slots, name)
        assert mine.name == theirs.name == name
        assert (mine.phrases, mine.option, mine.move, mine.then, mine.marker) == (
            theirs.phrases, theirs.option, theirs.move, theirs.then, theirs.marker)
        assert (mine.ruled, mine.answerable, mine.card, mine.foot) == \
            (theirs.ruled, theirs.answerable, theirs.card, theirs.foot)
        assert mine.other_phrases == theirs.other_phrases
        assert (mine.named_dir is None) == (theirs.named_dir is None)
        if mine.named_dir is not None:
            assert (mine.named_dir.after, mine.named_dir.before) == (
                theirs.named_dir.after, theirs.named_dir.before)
            assert mine.for_dir("/a", "/b").own_dirs == theirs.for_dir("/a", "/b").own_dirs
        assert (mine.items is None) == (theirs.items is None)
        if mine.items is not None:
            assert (mine.items.after, mine.items.kinds) == (theirs.items.after,
                                                            theirs.items.kinds)


def test_not_settled_is_slots_word(real_slots):
    model = _model(real_slots)
    assert model.NOT_SETTLED == startup.NOT_SETTLED
    assert not hasattr(real_slots, "NOT_SETTLED") or (
        real_slots.NOT_SETTLED == startup.NOT_SETTLED)
    assert startup.GO_ON | startup.PANE_ENDED | {startup.MISMATCH} == set(
        model.ANSWER_OUTCOMES)
    assert {targets.STARTED, targets.UNCONFIRMED} < set(model.EXEC_OUTCOMES)


def test_respawn_records_new_pane_id_when_slots_returns_different_pane(work, harness, rig):
    rig.plan(placed=3, pane_pid=5151)
    first_launch = api.launch(request(work, rid="r-first"))
    assert first_launch.state == "started" and first_launch.slot == "3"
    first_row = row("r-first")
    assert first_row is not None and first_row.pane_id == "%7"

    rig.plan(
        slots={"3": {"state": "ended", "launchable": True, "pane_id": "%7"}},
        respawn_pane_id="42",
        pane_pid=7272,
    )
    got = api.launch(api.ReplayRequest(
        row=first_row, request_id="r-respawn",
        session_id="6a7b8c9d-0e1f-4a2b-9c3d-4e5f6a7b8c9d", actor="ann",
        relaunch_of="r-first", respawn=True,
    ))
    assert got.state == "started" and got.exit_code == 0 and got.slot == "3"
    saved = row("r-respawn")
    assert saved is not None and saved.pane_id == "42" and saved.pid == 7272
    assert len(rig.calls("respawn")) == 1


def test_slots_batch_argv_refusal_reports_batch_argv(work, harness, rig):
    words = "tool.cmd can't take these words through a batch file safely"
    rig.plan(start="refused", refused={"reason": "batch-argv", "words": words})
    got = api.launch(request(work, rid="r-batch"))
    assert (got.state, got.reason, got.exit_code) == ("failed", "batch-argv", exits.REFUSED)
    assert words in got.line


def test_batch_constants_match_slots(real_slots):
    import importlib

    from moxi_launcher import tick

    worker = importlib.import_module("moxi_slots.worker")
    assert targets.BATCH_ENDINGS == worker.BATCH_ENDINGS
    assert tick.BATCH_ARGV_SPECIAL == worker.BATCH_ARGV_SPECIAL
