"""The hourly sweep's announcement, console script, switch and state store."""

from importlib.metadata import entry_points

from moxi import units
from moxi_remote import module, settings


def test_the_hourly_timer_and_its_switch_are_read_by_the_core():
    found = units.declarations("remote")
    assert found.timers["sweep"] == {
        "command": "moxi-remote-sweep",
        "args": (),
        "every": "1h",
        "switch": "sweep.enabled",
        "doc": "remove stale marked work directories on recorded machines",
    }
    assert units.switched_timers("remote", "sweep.enabled") == ["sweep"]
    assert settings.sweep_enabled() is False


def test_the_module_declares_the_doctor_store_and_timer_script():
    assert module.DOCTOR == "moxi_remote.doctor:rows"
    assert module.STORES["sweep"] == {
        "root": "state",
        "path": "sweep.json",
        "kind": "file",
        "private": True,
        "retention": "keep",
        "rebuildable": True,
        "lazy": True,
    }
    scripts = {entry.name: entry.value for entry in entry_points(group="console_scripts")}
    assert scripts["moxi-remote-sweep"] == "moxi_remote.sweep:main"
