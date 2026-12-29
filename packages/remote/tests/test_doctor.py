"""The remote doctor row reads the timer switch, targets and last recorded pass."""

from __future__ import annotations

import json
import sys

import pytest
from moxi import paths
from moxi_remote import doctor, sweep


def write(module: str, text: str) -> None:
    path = paths.Layout(module).config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def enable(*, machine: bool = True) -> None:
    write("remote", "[sweep]\nenabled = true\n")
    if machine:
        ssh = json.dumps([sys.executable])
        write("machines", f'[machines.box]\nos = "linux"\nssh = {ssh}\n'
              'roles = ["test"]\n')


def row():
    [found] = list(doctor.rows())
    return found


SET_UP = "moxi install remote"
SWEEP = "moxi remote sweep"


def remedy(found, words: str, command: str | None) -> None:
    """The row's remedy in parts, and the whole `fix` written from them."""
    assert found.fix_words == words
    assert found.fix_command == command
    assert found.fix == (f"{words}. Run: {command}" if command else words)


def test_the_row_is_off_until_the_timer_is_enabled():
    found = row()
    assert found.state == "off"
    assert found.fix == "moxi config set remote sweep.enabled true"
    assert found.problem is None


def test_the_off_row_says_when_only_a_hand_sweep_clears_uvs_cache():
    write("remote", "[sweep]\nprune_uv_cache = true\n")
    found = row()
    assert found.state == "off"
    assert found.detail == ("sweep.enabled is off, so no hourly sweep runs; "
                            "sweep.prune_uv_cache is on, so only a sweep by hand clears "
                            "uv's cache")


@pytest.mark.parametrize("machine_config", [
    pytest.param(None, id="no-machines-recorded"),
    pytest.param('reach = "none"\nroles = ["test"]\n', id="no-ssh-machine"),
    pytest.param(f'ssh = {json.dumps([sys.executable])}\nroles = ["other"]\n',
                 id="no-matching-role"),
])
def test_the_enabled_timer_warns_when_no_machine_holds_a_sweep_role(machine_config):
    enable(machine=False)
    if machine_config is not None:
        write("machines", f'[machines.box]\nos = "linux"\n{machine_config}')
    found = row()
    assert found.state == "warn"
    assert "no machine reached by ssh holds a role of sweep.roles (test)" in found.detail
    assert found.problem == ("The hourly sweep is on, but no recorded machine it reaches "
                             "over ssh holds one of its roles")
    remedy(found, "Record a machine reached by ssh with one of the roles in sweep.roles, "
           "or give one of yours such a role, or change sweep.roles", None)


def test_the_enabled_timer_with_no_roles_says_it_has_none_to_reach():
    enable()
    write("remote", "[sweep]\nenabled = true\nroles = []\n")
    found = row()
    assert found.state == "warn"
    assert found.detail.endswith("holds a role of sweep.roles (none)")
    assert found.problem == ("The hourly sweep is on, but no machine role is set for it "
                             "to reach")
    remedy(found, "Name the roles of the machines to sweep in sweep.roles", None)


def test_a_machine_record_that_cannot_be_read_fails_with_the_settings_fix():
    write("remote", "[sweep]\nenabled = true\n")
    write("machines", "[machines.box]\nos = 7\n")
    found = row()
    assert found.state == "fail"
    assert found.detail.startswith("the sweep targets can't be read: ")
    assert found.problem == ("The hourly sweep can't tell which machines to reach, since "
                             "a settings file here can't be read")
    # The settings error's own fix reaches the row whole.
    assert found.fix and found.fix_words is None and found.fix_command is None


def test_the_enabled_timer_warns_before_its_first_recorded_pass():
    enable()
    found = row()
    assert found.state == "warn" and "no timed sweep has finished yet" in found.detail
    assert found.problem == "The hourly sweep is on, but no pass of it has finished yet"
    remedy(found, "Set up the hourly sweep's timer again if it was turned on over an "
           "hour ago", SET_UP)


def test_a_fresh_complete_pass_is_ok(monkeypatch):
    enable()
    sweep.write_timed(sweep.TimedRun(9_000, (
        sweep.TimedMachine(name="box", swept=True, line="box: removed old-job"),
    )))
    monkeypatch.setattr(doctor.time, "time", lambda: 10_000)
    found = row()
    assert found.state == "ok" and "box: removed old-job" in found.detail
    assert found.problem is None and found.fix is None


def test_a_pass_over_two_hours_old_warns(monkeypatch):
    enable()
    sweep.write_timed(sweep.TimedRun(1_000, (
        sweep.TimedMachine(name="box", swept=True, line="box: nothing in ~/moxi-work"),
    )))
    monkeypatch.setattr(doctor.time, "time", lambda: 10_000)
    found = row()
    assert found.state == "warn" and "past 2h" in found.detail
    assert found.problem == ("The hourly sweep on this machine has not finished a pass in "
                             "over 2 hours")
    remedy(found, "Set up the hourly sweep's timer again", SET_UP)


def test_a_pass_that_could_not_sweep_a_machine_names_it(monkeypatch):
    enable()
    sweep.write_timed(sweep.TimedRun(9_000, (
        sweep.TimedMachine(name="box", swept=False,
                           line="box: not swept: ssh did not answer"),
    )))
    monkeypatch.setattr(doctor.time, "time", lambda: 10_000)
    found = row()
    assert found.state == "warn"
    assert "could not sweep box" in found.detail
    assert "ssh did not answer" in found.detail
    assert "past 2h" not in found.detail
    assert found.problem == "The last hourly sweep failed on one recorded machine"
    remedy(found, "Run the sweep by hand to see what it runs into on the machine", SWEEP)


def test_a_pass_that_could_not_sweep_two_machines_counts_them(monkeypatch):
    enable()
    sweep.write_timed(sweep.TimedRun(9_000, (
        sweep.TimedMachine(name="box", swept=False,
                           line="box: not swept: ssh did not answer"),
        sweep.TimedMachine(name="cube", swept=True, line="cube: removed old-job"),
        sweep.TimedMachine(name="tower", swept=False,
                           line="tower: not swept: the far sweep failed"),
    )))
    monkeypatch.setattr(doctor.time, "time", lambda: 10_000)
    found = row()
    assert found.state == "warn" and "could not sweep box, tower" in found.detail
    assert "cube" not in found.detail
    assert found.problem == "The last hourly sweep failed on 2 recorded machines"
    remedy(found, "Run the sweep by hand to see what it runs into on each machine", SWEEP)


def test_a_pass_that_did_not_run_names_its_problem(monkeypatch):
    enable()
    sweep.write_timed(sweep.TimedRun(9_000, problem="sweep.roles can't be read"))
    monkeypatch.setattr(doctor.time, "time", lambda: 10_000)
    found = row()
    assert found.state == "warn"
    assert "did not run: sweep.roles can't be read" in found.detail
    assert found.problem == ("The last hourly sweep stopped here before it reached any "
                             "machine")
    remedy(found, "Run the sweep by hand to see what stops it", SWEEP)


@pytest.mark.parametrize(("last", "problem", "look"), [
    (sweep.TimedRun(1_000, (sweep.TimedMachine(
        name="box", swept=False, line="box: not swept: ssh did not answer"),)),
     "The last hourly sweep failed on one recorded machine, over 2 hours ago",
     "see what it runs into on the machine"),
    (sweep.TimedRun(1_000, problem="sweep.roles can't be read"),
     "The last hourly sweep stopped here before it reached any machine, over 2 hours ago",
     "see what stops it"),
])
def test_an_old_pass_that_failed_says_its_age_too(monkeypatch, last, problem, look):
    """A timer that stopped after a failed pass is two problems: the row tells both."""
    enable()
    sweep.write_timed(last)
    monkeypatch.setattr(doctor.time, "time", lambda: 10_000)
    found = row()
    assert found.state == "warn" and "past 2h" in found.detail
    assert "could not sweep box" in found.detail or "did not run" in found.detail
    assert found.problem == problem
    remedy(found, f"Set up the hourly sweep's timer again, then run the sweep by hand to "
           f"{look}", SET_UP)


def test_a_record_that_cannot_be_read_fails_with_a_command_to_run():
    enable()
    path = sweep.result_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("[]", encoding="utf-8")
    found = row()
    assert found.state == "fail" and "can't be read" in found.detail
    assert "the next hourly pass replaces it" in found.detail
    assert found.problem == "This machine's record of the last hourly sweep can't be read"
    remedy(found, "Set up the hourly sweep's timer again, and its next pass writes a new "
           "record", SET_UP)
