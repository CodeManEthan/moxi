"""The module contract check over this package: imports, dependencies, extras, names."""

from pathlib import Path

from moxi_dev.contract import check

ROOT = Path(__file__).resolve().parents[1]


def test_the_package_keeps_the_module_contract():
    assert [str(finding) for finding in check(ROOT)] == []


def test_the_alert_pass_is_announced_and_loads(fake):
    """The doctor's rows read services' `units` through the fake: on Windows the timer
    inventory is a `schtasks` call, which the test fence refuses."""
    from importlib import import_module
    from importlib.metadata import entry_points

    from moxi import modules, units
    from moxi.units import switch_problem

    from moxi_services import module, state

    assert switch_problem(state.schema(), "alerts.enabled") is None
    found = units.declarations("services")
    assert found.timers["alerts"]["command"] == "moxi-services-alerts"
    assert found.timers["alerts"]["every"] == "15m"
    assert units.switched_timers("services", "alerts.enabled") == ["alerts"]
    assert module.RESERVED_NAMES == ["services"]
    assert module.STORES["alerts"]["path"] == "alerts.json"
    assert module.STORES["alerts"]["rebuildable"] is True
    assert "comms" in module.OPTIONAL
    assert modules.load("services").ok
    scripts = {entry.name: entry.value for entry in entry_points(group="console_scripts")}
    assert scripts["moxi-services-alerts"] == "moxi_services.alerts:main"
    target, _, name = module.DOCTOR.partition(":")
    assert "alerts" in [row.name for row in getattr(import_module(target), name)()]
