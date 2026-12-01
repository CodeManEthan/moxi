"""`moxi doctor machines`' rows: the record, the ssh client here and the start line, with
the record and turns' settings in the test's config root. No row reaches a machine."""

from __future__ import annotations

import json
import sys
import types

from moxi import doctor as moxi_doctor
from moxi import modules, paths

from machines_kit import write_record
from moxi_machines import doctor, module

BOX = f'[machines.box-a]\nos = "linux"\nssh = {json.dumps([sys.executable])}\n'
OFFLINE = '[machines.lab-c]\nos = "macos"\nreach = "none"\n'


def by_name() -> dict[str, moxi_doctor.Row]:
    found = list(doctor.rows())
    assert all(isinstance(row, moxi_doctor.Row) for row in found)
    return {row.name: row for row in found}


def write_order(order) -> None:
    path = paths.Layout("turns").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"[start]\norder = {json.dumps(order)}\n", encoding="utf-8")


def test_the_announcement_names_the_rows():
    assert module.DOCTOR == "moxi_machines.doctor:rows"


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
    assert "moxi machines set win-b --ssh" in row.fix


def test_the_start_line_row_reads_turns_start_list():
    write_record(BOX)
    write_order(["machines", "comms"])
    row = by_name()["start line"]
    assert row.state == "ok", row.detail
    write_order(["comms"])
    row = by_name()["start line"]
    assert row.state == "warn"
    assert row.detail == ("machines is not on turns' start.order, so no session sees "
                          "your machines")
    assert row.fix == "moxi config set turns start.order --add machines"


def test_the_start_line_row_names_the_turns_doctor_when_turns_is_broken(monkeypatch):
    write_record(BOX)
    real = modules.load
    monkeypatch.setattr(modules, "load", lambda name, **kw: (
        types.SimpleNamespace(state=modules.BROKEN, reason="its entry does not load",
                              api=None)
        if name == "turns" else real(name, **kw)))
    row = by_name()["start line"]
    assert row.state == "warn" and "turns is broken" in row.detail
    assert row.fix == "moxi doctor turns"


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
