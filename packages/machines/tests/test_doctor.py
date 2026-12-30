"""`moxi doctor machines`' rows: the record, the ssh client here and the start line, with
the record and turns' settings in the test's config root, or a start plan the test
writes. No row reaches a machine."""

from __future__ import annotations

import json
import sys
import types

import pytest
from moxi import doctor as moxi_doctor
from moxi import modules, paths
from moxi.terminal import pasted_line

from machines_kit import write_record
from moxi_machines import doctor, module, probe

BOX = f'[machines.box-a]\nos = "linux"\nssh = {json.dumps([sys.executable])}\n'
OFFLINE = '[machines.lab-c]\nos = "macos"\nreach = "none"\n'


def by_name() -> dict[str, moxi_doctor.Row]:
    found = list(doctor.rows())
    assert all(isinstance(row, moxi_doctor.Row) for row in found)
    return {row.name: row for row in found}


def said(row) -> tuple:
    """A row's sentence, its words and its command as this system's shell line."""
    return row.problem, row.fix_words, row.fix_command


def write_order(order) -> None:
    path = paths.Layout("turns").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"[start]\norder = {json.dumps(order)}\n", encoding="utf-8")


def test_the_announcement_names_the_rows():
    assert module.DOCTOR == "moxi_machines.doctor:rows"


def test_the_announcement_gives_the_short_line_and_the_timers_words():
    from moxi import units

    assert module.SHORT_SUMMARY == "your machines and how to reach each over ssh"
    assert module.ANNOUNCES == 6
    timer = module.TIMERS["watch"]
    assert timer["title"] == "Machine watch"
    assert timer["purpose"] == (
        "Asks the machines with a watched role whether they answer, and with comms "
        "installed tells the queue owner when one stops answering and when it answers "
        "again.")
    assert "needed_by" not in timer
    assert modules.words_schema_problem("TIMERS['watch']", "timer", timer, 6) is None
    found = modules.load("machines")
    assert found.ok, found.reason
    # The words ride along: no unit file and no digest changes with them.
    bare = {k: v for k, v in timer.items() if k not in ("title", "purpose")}
    assert units.digest(timer) == units.digest(bare)


def test_a_check_that_raises_fails_its_own_row_with_a_sentence(monkeypatch):
    write_record(BOX)

    def broken(machines):
        raise RuntimeError("no plan today")

    monkeypatch.setattr(doctor, "_client", broken)
    rows = by_name()
    row = rows["ssh client"]
    assert (row.state, row.detail) == ("fail", "the check failed: no plan today")
    assert said(row) == ("This check of machines stopped with an error, so what it looks "
                         "at is not known", None, None)
    assert row.fix is None
    assert rows["record"].state == "ok"


def test_an_empty_record_is_off_on_every_row():
    rows = by_name()
    assert list(rows) == ["record", "ssh client", "start line"]
    assert all(row.state == "off" for row in rows.values())
    assert rows["record"].detail == "no machines recorded: moxi machines add NAME"


def test_an_unreadable_record_is_left_to_the_settings_row():
    write_record('[machines.box-a]\nos = "beos"\n')
    assert list(doctor.rows()) == []


def test_the_record_row_names_the_machines():
    write_record(BOX + OFFLINE)
    row = by_name()["record"]
    assert row.state == "ok" and row.detail == "2 machines: box-a, lab-c"


def test_the_ssh_client_row(tmp_path):
    write_record(OFFLINE)
    assert by_name()["ssh client"].state == "off"
    write_record(BOX + OFFLINE)
    row = by_name()["ssh client"]
    assert row.state == "ok" and sys.executable in row.detail
    gone = str(tmp_path / "no-such-ssh")
    write_record(BOX + f'[machines.win-b]\nos = "windows"\nssh = {json.dumps([gone])}\n')
    row = by_name()["ssh client"]
    assert row.state == "warn" and "win-b" in row.detail and "box-a" not in row.detail
    install = (doctor.INSTALL_WINDOWS if sys.platform == "win32"
               else doctor.INSTALL_ELSEWHERE)
    assert said(row) == (
        "The ssh client that a recorded machine is reached with is not found on this "
        "computer",
        f"{install}, or point the machine the detail names at a client that is here with "
        "moxi machines set NAME --ssh PATH", None)
    assert "win-b" not in row.problem + row.fix_words
    write_record(BOX + f'[machines.win-b]\nos = "windows"\nssh = {json.dumps([gone])}\n'
                 f'[machines.mac-d]\nos = "macos"\nssh = {json.dumps([gone + "-2"])}\n')
    row = by_name()["ssh client"]
    assert "win-b" in row.detail and "mac-d" in row.detail
    assert said(row) == (
        "The ssh clients that some recorded machines are reached with are not found on "
        "this computer",
        f"{install}, or point each machine the detail names at a client that is here with "
        "moxi machines set NAME --ssh PATH", None)


def test_several_machines_that_share_one_missing_client_name_one_client(tmp_path):
    gone = json.dumps([str(tmp_path / "no-such-ssh")])
    write_record(f'[machines.win-b]\nos = "windows"\nssh = {gone}\n'
                 f'[machines.mac-d]\nos = "macos"\nssh = {gone}\n')
    row = by_name()["ssh client"]
    assert row.state == "warn" and "win-b" in row.detail and "mac-d" in row.detail
    install = (doctor.INSTALL_WINDOWS if sys.platform == "win32"
               else doctor.INSTALL_ELSEWHERE)
    assert said(row) == (
        "The ssh client that some recorded machines are reached with is not found on "
        "this computer",
        f"{install}, or point each machine the detail names at a client that is here with "
        "moxi machines set NAME --ssh PATH", None)


@pytest.mark.parametrize("platform", ["win32", "linux", "darwin"])
def test_the_ssh_client_words_are_this_systems_as_moxi_machines_check_gives_them(
        monkeypatch, platform):
    monkeypatch.setattr(sys, "platform", platform)
    machine = types.SimpleNamespace(name="win-b")
    install = probe.client_fix(machine).split(", or moxi machines set")[0]
    words = doctor._client_words(several=False)
    assert words.startswith(install[0].upper() + install[1:] + ", or point the machine")
    assert words.startswith(doctor.INSTALL_WINDOWS if platform == "win32"
                            else doctor.INSTALL_ELSEWHERE)


def with_plan(monkeypatch, *, entries=(), skipped=(), interfaces=frozenset({20})) -> list[str]:
    """Stands a turns whose start plan holds `entries` and `skipped` in for the one
    installed, and gives the list of the harnesses the row asks it for."""
    asked: list[str] = []

    def start_plan(harness):
        asked.append(harness)
        return types.SimpleNamespace(
            entries=tuple(types.SimpleNamespace(name=name) for name in entries),
            skipped=tuple(skipped))

    real = modules.load
    monkeypatch.setattr(modules, "load", lambda name, **kw: (
        types.SimpleNamespace(state=modules.PRESENT, interfaces=interfaces,
                              api=types.SimpleNamespace(start_plan=start_plan))
        if name == "turns" else real(name, **kw)))
    return asked


SEEN = "every session's start names your machines"
OFF_LIST = (f"{SEEN}; machines is not on turns' start.order, which only sets the line's "
            "place")


def test_the_start_line_row_is_ok_on_turns_start_list():
    write_record(BOX)
    write_order(["machines", "comms"])
    row = by_name()["start line"]
    assert row.state == "ok", row.detail
    assert row.detail == SEEN and row.fix is None


def test_the_start_line_row_is_quiet_for_machines_off_the_list():
    write_record(BOX)
    write_order(["comms"])
    row = by_name()["start line"]
    assert row.state == "ok", row.detail
    assert row.detail in (SEEN, OFF_LIST)
    assert row.fix is None and "--add" not in row.detail


def test_the_start_line_row_is_quiet_where_the_plan_skips_machines_as_not_listed(
        monkeypatch):
    write_record(BOX)
    asked = with_plan(monkeypatch, entries=["comms"], skipped=[
        ("machines", "registers a start row but is not on start.order")])
    row = by_name()["start line"]
    assert asked == ["claude"]
    assert row.state == "ok" and row.detail == OFF_LIST and row.fix is None


@pytest.mark.parametrize("skipped", [
    (),
    (("machines", "registers a start row but is not on start.order"),),
])
def test_the_start_line_row_warns_for_unlisted_machines_on_older_turns(monkeypatch, skipped):
    write_record(BOX)
    with_plan(monkeypatch, entries=["comms"], skipped=skipped, interfaces=frozenset({19}))
    row = by_name()["start line"]
    assert row.state == "warn" and "machines is not on turns' start.order" in row.detail
    assert said(row) == (
        "Machines is not on turns' start list, so no session's start names your machines",
        "Add machines to turns' start list",
        pasted_line(["moxi", "config", "set", "turns", "start.order", "--add", "machines"]))


def test_the_start_line_row_is_quiet_where_the_plan_holds_unlisted_machines_as_an_entry(
        monkeypatch):
    write_record(BOX)
    with_plan(monkeypatch, entries=["comms", "machines"])
    row = by_name()["start line"]
    assert row.state == "ok" and row.detail == SEEN and row.fix is None


def test_the_start_line_row_is_quiet_where_the_plan_has_no_word_of_machines(monkeypatch):
    write_record(BOX)
    with_plan(monkeypatch, entries=["comms"], skipped=[("notes", "not installed")])
    row = by_name()["start line"]
    assert row.state == "ok" and row.detail == SEEN and row.fix is None


def test_the_start_line_row_warns_with_the_plans_reason_for_a_skip(monkeypatch):
    write_record(BOX)
    with_plan(monkeypatch, entries=["comms"], skipped=[
        ("machines", "named in a setting that silences it")])
    row = by_name()["start line"]
    assert row.state == "warn"
    assert row.detail == ("turns skips machines (named in a setting that silences it), so "
                          "no session's start names your machines")
    assert said(row) == ("Turns skips machines at the start, so no session's start names "
                         "your machines", None, None)
    assert row.fix is None


@pytest.mark.parametrize(("is_broken", "why"), [
    (True, "its listener registration does not load"),
    (False, "registers no start row"),
])
def test_the_start_line_row_names_the_install_for_a_registration_turns_cannot_use(
        monkeypatch, is_broken, why):
    write_record(BOX)
    write_order(["machines"])
    registration = types.SimpleNamespace(LISTENERS=None if is_broken else ())
    entry = types.SimpleNamespace(name="machines", load=lambda: registration)
    extensions = modules.extensions
    monkeypatch.setattr(modules, "extensions", lambda group, **kw: (
        [entry] if group == "moxi.turns.listeners" else extensions(group, **kw)))
    row = by_name()["start line"]
    assert row.state == "warn" and f"({why})" in row.detail
    assert said(row) == (
        "Turns finds no start line of machines, so no session's start names your machines",
        "Install machines again, which registers its start line with turns again",
        pasted_line(["moxi", "install", "machines"]))


def test_the_start_line_row_reads_past_a_not_listed_word_to_the_skip(monkeypatch):
    write_record(BOX)
    with_plan(monkeypatch, skipped=[
        ("machines", "registers a start row but is not on start.order"),
        ("machines", "off for this launch")])
    row = by_name()["start line"]
    assert row.state == "warn" and "(off for this launch)" in row.detail
    assert said(row) == ("Turns skips machines at the start, so no session's start names "
                         "your machines", None, None)
    assert "not on start.order" not in row.detail


def test_the_start_line_row_names_the_turns_doctor_when_turns_is_broken(monkeypatch):
    write_record(BOX)
    real = modules.load
    monkeypatch.setattr(modules, "load", lambda name, **kw: (
        types.SimpleNamespace(state=modules.BROKEN, reason="its entry does not load",
                              api=None)
        if name == "turns" else real(name, **kw)))
    row = by_name()["start line"]
    assert row.state == "warn" and "turns is broken" in row.detail
    assert said(row) == (
        "Turns cannot be loaded, so no session's start names your machines",
        "See what is wrong with turns", pasted_line(["moxi", "doctor", "turns"]))


def test_the_start_line_row_is_off_without_turns(monkeypatch):
    write_record(BOX)
    write_order(["comms"])
    real = modules.load
    monkeypatch.setattr(modules, "load", lambda name, **kw: (
        types.SimpleNamespace(state=modules.ABSENT, reason="not installed")
        if name == "turns" else real(name, **kw)))
    row = by_name()["start line"]
    assert row.state == "off" and row.needs == "turns"
    assert "turns is not installed" in row.detail
