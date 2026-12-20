"""The remote doctor row reads the timer switch, targets and last recorded pass."""

from __future__ import annotations

import json
import sys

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


def test_the_row_is_off_until_the_timer_is_enabled():
    found = row()
    assert found.state == "off"
    assert found.fix == "moxi config set remote sweep.enabled true"


def test_the_enabled_timer_warns_when_no_machine_holds_a_sweep_role():
    enable(machine=False)
    found = row()
    assert found.state == "warn"
    assert "no machine reached by ssh holds a role of sweep.roles (test)" in found.detail


def test_the_enabled_timer_warns_before_its_first_recorded_pass():
    enable()
    found = row()
    assert found.state == "warn" and "no timed sweep has finished yet" in found.detail
    assert found.fix == "moxi-remote-sweep"


def test_a_fresh_complete_pass_is_ok(monkeypatch):
    enable()
    sweep.write_timed(sweep.TimedRun(9_000, (
        sweep.TimedMachine(name="box", swept=True, line="box: removed old-job"),
    )))
    monkeypatch.setattr(doctor.time, "time", lambda: 10_000)
    found = row()
    assert found.state == "ok" and "box: removed old-job" in found.detail


def test_a_pass_over_two_hours_old_warns(monkeypatch):
    enable()
    sweep.write_timed(sweep.TimedRun(1_000, (
        sweep.TimedMachine(name="box", swept=True, line="box: nothing in ~/moxi-work"),
    )))
    monkeypatch.setattr(doctor.time, "time", lambda: 10_000)
    found = row()
    assert found.state == "warn" and "past 2h" in found.detail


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
