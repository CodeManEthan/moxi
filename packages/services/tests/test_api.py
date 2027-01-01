"""`moxi_services.api` at interface 1: `service(name)` for each kind of row, and None for
one that is missing, being removed or a package's own unit."""

from __future__ import annotations

import json
import shlex
import sys
from datetime import datetime
from pathlib import Path

import pytest

import moxi.config
import moxi.modules
from moxi_services import acts, api, approvals, state, store

from fake_units import Unit
from services_kit import add, adopted, written

PY = sys.executable


def test_the_module_offers_interface_1():
    found = moxi.modules.load("services", interface=1)
    assert found.state == moxi.modules.PRESENT, found
    assert found.api.service is api.service


def test_a_written_service(fake):
    acts.add_written("web", [PY, "-m", "http.server", "8000"], cwd=str(fake_cwd()),
                     enable=True, caller=approvals.PERSON)
    got = api.service("web")
    row = store.get("web")
    assert got == api.Service(id="services/web", kind="daemon", is_on=True, is_here=True,
                              is_adopted=False, created=row.created,
                              runs=api.Runs(f"{shlex.quote(PY)} -m http.server 8000",
                                            str(fake_cwd())))
    assert api.service("services/web") == got


def test_a_written_service_that_is_off(fake):
    acts.add_written("web", [PY])
    got = api.service("web")
    assert got is not None and got.is_on is False and got.runs.cwd is None


def test_the_command_and_cwd_are_each_on_one_line(fake):
    add(**written("web", argv=[PY, "a\nb"], cwd=f"{fake_cwd()}\ty"))
    got = api.service("web")
    assert got.runs == api.Runs(f"{shlex.quote(PY)} 'a\\nb'", f"{fake_cwd()}\\ty")


def test_an_adopted_service(fake):
    fake.foreign["backup.timer"] = Unit("timer", enabled=True)
    add(**adopted("backup", enabled=True))
    # An adopted Linux timer's switch is its key, which an adopt sets with the flag.
    moxi.config.set_value("services", state.key("backup"), value=True, by="test")
    got = api.service("backup")
    assert (got.id, got.kind, got.is_on, got.is_here, got.is_adopted) == (
        "services/backup", "timer", True, True, True)
    assert got.runs.command == "{ path=/usr/bin/backup ; argv[]=/usr/bin/backup }"
    assert got.runs.cwd is None


def test_an_adopted_service_whose_unit_cant_be_read(fake):
    add(**adopted("backup"))
    assert api.service("backup").runs == api.Runs("?", None)


def test_a_service_of_another_system_is_given_as_not_here(fake):
    other = "linux" if sys.platform == "darwin" else "darwin"
    add(**adopted("backup", platform=other))
    got = api.service("backup")
    assert got is not None and got.is_here is False and got.runs.command == "?"
    assert "backup.timer" not in fake.defined


def test_a_missing_service_is_none(fake):
    assert api.service("web") is None
    assert api.service("") is None


def test_a_service_being_removed_is_none(fake):
    add(**written("web"))
    store.write(lambda conn: store.set_removing(conn, "web", by="test"))
    assert api.service("web") is None


def test_a_packages_unit_is_none(fake):
    # A stored row under the name of services' own timer is hidden from every read.
    add(**written("alerts"))
    assert api.service("alerts") is None
    assert api.service("services/alerts") is None
    assert api.service("ui/gateway") is None


def test_reading_takes_no_lock_and_calls_no_act(fake, monkeypatch):
    acts.add_written("web", [PY])
    fake.calls.clear()

    def no_lock():
        raise AssertionError("service() took the core lock")

    monkeypatch.setattr(acts, "_locked", no_lock)
    assert api.service("web") is not None
    assert fake.calls == []


def test_a_store_not_set_up_yet_is_unreadable_and_a_missing_one_gives_none(fake):
    assert api.service("web") is None  # no store yet
    where = Path(store.path())
    where.parent.mkdir(parents=True, exist_ok=True)
    where.write_bytes(b"")  # made by a first write that hasn't set it up yet
    with pytest.raises(api.Unreadable):
        api.service("web")


def test_a_service_added_again_under_its_name_has_another_created(fake, monkeypatch):
    # The clock stands still: the stamp must differ all the same.
    monkeypatch.setattr(store, "clock", lambda: 1_800_000_000.0)
    assert acts.add_written("web", [PY]).code == 0
    first = api.service("web").created
    assert acts.remove("web").code == 0
    assert acts.add_written("web", [PY]).code == 0
    second = api.service("web").created
    assert second != first and when(second) > when(first)
    assert first == "2027-01-15T08:00:00.000000Z"


def test_a_row_of_an_older_services_keeps_its_created_and_a_new_one_comes_after(fake):
    store.write(lambda c: c.execute(
        "INSERT INTO services (name, form, kind, argv, platform, created, changed, "
        "changed_by) VALUES ('old', 'written', 'daemon', ?, ?, '2099-01-01T00:00:00Z', "
        "'2099-01-01T00:00:00Z', 'test')", (json.dumps([PY]), sys.platform)))
    assert api.service("old").created == "2099-01-01T00:00:00Z"
    assert acts.add_written("web", [PY]).code == 0
    assert when(api.service("web").created) > when("2099-01-01T00:00:00Z")


@pytest.mark.skipif(sys.platform != "linux", reason="adopted timers are wrapped on Linux")
def test_an_adopted_linux_timer_is_on_by_its_key(fake, monkeypatch):
    fake.foreign["backup.timer"] = Unit("timer", enabled=True)
    add(**adopted("backup", enabled=True))
    moxi.config.set_value("services", state.key("backup"), value=False, by="test")
    assert api.service("backup").is_on is False
    moxi.config.set_value("services", state.key("backup"), value=True, by="test")
    assert api.service("backup").is_on is True

    def unreadable(name):
        raise moxi.config.ConfigError("services.toml", name, "it can't be read", "fix it")

    monkeypatch.setattr(state, "key_on", unreadable)
    with pytest.raises(api.Unreadable):
        api.service("backup")


def test_every_working_dir_of_an_adopted_definition_is_given(fake):
    fake.foreign["two.service"] = Unit("daemon", enabled=True)
    fake.definitions["two.service"] = (
        ("two.service", "ExecStart", "{ path=/usr/bin/a ; argv[]=/usr/bin/a }"),
        ("two.service", "WorkingDirectory", "/srv/a"),
        ("two.service", "WorkingDirectory", "/srv/b"))
    add(**adopted("two", kind="daemon", unit="two.service"))
    assert api.service("two").runs.cwd == "/srv/a; /srv/b"


TASK = """<?xml version="1.0"?>
<Task xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task"><Actions>
<Exec><Command>a.exe</Command><WorkingDirectory>C:\\one</WorkingDirectory></Exec>
<Exec><Command>b.exe</Command><Arguments>-x</Arguments></Exec>
<Exec><Command>c.exe</Command><WorkingDirectory>C:\\three</WorkingDirectory></Exec>
</Actions></Task>"""


def test_a_windows_task_gives_each_actions_working_dir_beside_its_command(fake):
    fake.supervisor = "schtasks"
    fake.foreign["T"] = Unit("daemon", enabled=True)
    fake.definitions["T"] = (("T", "xml", TASK),)
    add(**adopted("task", kind="daemon", unit="T"))
    got = api.service("task").runs
    assert got.command == "a.exe; b.exe -x; c.exe"
    assert got.cwd == "C:\\one; -; C:\\three"


def when(created: str) -> datetime:
    return datetime.fromisoformat(created.replace("Z", "+00:00"))


def fake_cwd() -> Path:
    return Path(__file__).parent
