"""The shown-time test helpers: changed settings and a moved wall clock."""

from __future__ import annotations

import datetime as datetime_module
import time
import types
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from moxi import config, times
from moxi_dev.testing import (change_time_settings, far_zone, move_wall_clock,
                              time_settings)

MOVE_S = 31 * 60 * 60


def shown_offset(at: float):
    zone = times.zone()
    if zone is None:
        return datetime_module.datetime.fromtimestamp(at).astimezone().utcoffset()
    return datetime_module.datetime.fromtimestamp(at, zone).utcoffset()


@pytest.mark.parametrize("prior", [None, ("UTC", "12-hour")], ids=["unset", "set"])
def test_change_time_settings_chooses_other_values_and_restores_the_file(prior):
    config.unset("moxi", "time.zone", by="test")
    config.unset("moxi", "time.clock", by="test")
    if prior is not None:
        time_settings(*prior)

    schema = config._core_schema()
    before = config.load("moxi", schema)
    before_shown = times.read()
    at = time.time()
    blocked_offsets = {
        shown_offset(at),
        datetime_module.datetime.fromtimestamp(at, ZoneInfo(far_zone())).utcoffset(),
    }

    with change_time_settings():
        changed = config.load("moxi", schema)
        changed_shown = times.read()
        assert changed.source("time.zone") == config.FILE
        assert changed.source("time.clock") == config.FILE
        assert shown_offset(at) not in blocked_offsets
        assert changed_shown.clock == (
            "12-hour" if before_shown.clock == "24-hour" else "24-hour")

    after = config.load("moxi", schema)
    assert (after["time.zone"], after["time.clock"]) == (
        before["time.zone"], before["time.clock"])
    assert (after.source("time.zone"), after.source("time.clock")) == (
        before.source("time.zone"), before.source("time.clock"))


def test_move_wall_clock_moves_every_binding_and_restores_it():
    imported_modules = types.ModuleType("imported_modules")
    imported_modules.time = time
    imported_modules.datetime = datetime_module

    direct_bindings = types.ModuleType("direct_bindings")
    direct_bindings.wall_time = time.time
    direct_bindings.wall_time_ns = time.time_ns
    direct_bindings.local_time = time.localtime
    direct_bindings.utc_time = time.gmtime
    direct_bindings.format_time = time.strftime
    direct_bindings.wall_datetime = datetime_module.datetime
    direct_bindings.wall_date = datetime_module.date
    direct_bindings.monotonic = time.monotonic

    instance = SimpleNamespace(clock=time.time)
    before_imports = (imported_modules.time, imported_modules.datetime)
    before_direct = dict(vars(direct_bindings))
    before_times = (times.time, times._localtime, times._tzset)

    with move_wall_clock((imported_modules, direct_bindings), instances=(instance,)):
        real_now = time.time()
        assert imported_modules.time.monotonic is time.monotonic
        assert direct_bindings.monotonic is time.monotonic
        assert direct_bindings.wall_time() == pytest.approx(real_now + MOVE_S, abs=1)
        assert direct_bindings.wall_time_ns() == pytest.approx(
            time.time_ns() + MOVE_S * 1_000_000_000, abs=1_000_000_000)
        assert instance.clock() == pytest.approx(real_now + MOVE_S, abs=1)
        assert imported_modules.time.localtime(0) == time.localtime(0)
        assert imported_modules.time.gmtime(0) == time.gmtime(0)
        assert imported_modules.time.localtime().tm_yday == time.localtime(
            real_now + MOVE_S).tm_yday
        assert imported_modules.time.gmtime().tm_yday == time.gmtime(
            real_now + MOVE_S).tm_yday
        assert imported_modules.time.strftime("%Y-%m-%d %H") == time.strftime(
            "%Y-%m-%d %H", time.localtime(real_now + MOVE_S))

        moved_now = direct_bindings.wall_datetime.now()
        moved_utcnow = direct_bindings.wall_datetime.utcnow()
        expected_now = datetime_module.datetime.fromtimestamp(time.time() + MOVE_S)
        expected_utcnow = datetime_module.datetime.fromtimestamp(
            time.time() + MOVE_S, datetime_module.UTC).replace(tzinfo=None)
        assert abs((moved_now - expected_now).total_seconds()) < 1
        assert abs((moved_utcnow - expected_utcnow).total_seconds()) < 1
        expected_day = datetime_module.datetime.fromtimestamp(time.time() + MOVE_S).date()
        assert direct_bindings.wall_date.today() == expected_day
        assert imported_modules.datetime.datetime.now() == pytest.approx(
            moved_now, abs=datetime_module.timedelta(seconds=1))
        assert imported_modules.datetime.date.today() == expected_day
        assert times.time.time() == pytest.approx(real_now + MOVE_S, abs=1)
        assert times._localtime().tm_yday == time.localtime(real_now + MOVE_S).tm_yday
        assert times._tzset is before_times[2]

    assert (imported_modules.time, imported_modules.datetime) == before_imports
    assert all(getattr(direct_bindings, name) is value
               for name, value in before_direct.items() if not name.startswith("__"))
    assert instance.clock is time.time
    assert (times.time, times._localtime, times._tzset) == before_times
