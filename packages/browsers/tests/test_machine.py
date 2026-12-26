"""This computer's id, read from the system and matched to a profile's machines."""

from __future__ import annotations

import pytest

from moxi_browsers import machine, settings

LINUX_ID = "0123456789abcdef0123456789abcdef"
GUID = "01234567-89ab-cdef-0123-456789abcdef"


@pytest.mark.parametrize("system, text, expected", [
    ("linux", LINUX_ID + "\n", LINUX_ID),
    ("mac", GUID.upper(), GUID),
    ("windows", GUID, GUID),
    ("linux", "", ""),
    ("linux", "not-an-id", ""),
    ("windows", LINUX_ID, ""),
])
def test_an_id_is_taken_only_in_the_form_the_system_gives(system, text, expected):
    found = machine.parse(text, system)
    assert found.id == expected
    assert found.known == bool(expected)
    assert found.problem or expected


def test_linux_falls_back_to_the_dbus_file(tmp_path):
    first, second = tmp_path / "machine-id", tmp_path / "dbus-machine-id"
    first.write_text("\n", encoding="utf-8")
    second.write_text(LINUX_ID, encoding="utf-8")
    assert machine._linux((str(first), str(second))).id == LINUX_ID
    missing = machine._linux((str(tmp_path / "none"),))
    assert not missing.known and "can't be read" in missing.problem


def test_this_systems_id_reads_without_error():
    found = machine.read()
    assert found.known or found.problem


def test_a_grant_matches_by_id_alone_never_by_name():
    profile = settings.Profile(
        name="work", engine="chrome", store_dir="/s", brand="", sites=("a.test",),
        agents=(), machines=(settings.Machine(name="desk", machine_id=LINUX_ID.upper()),),
        networks=(), password_store="", extra_args=(), note="", min_gap_s=0,
        navigations_max=0, retired=False)
    assert machine.granted(profile, machine.MachineId(LINUX_ID))
    assert not machine.granted(profile, machine.MachineId("f" * 32))
    assert not machine.granted(profile, machine.MachineId("", "no id"))
