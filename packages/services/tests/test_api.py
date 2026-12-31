"""`moxi_services.api` at interface 1: `service(name)` for each kind of row, and None for
one that is missing, being removed or a package's own unit."""

from __future__ import annotations

import shlex
import sys
from pathlib import Path

import moxi.modules
from moxi_services import acts, api, approvals, store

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


def fake_cwd() -> Path:
    return Path(__file__).parent
