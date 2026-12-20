"""The formatter (`moxi.times`): the case table both formatters are held to, each route
to the fields, a zone that changes under a running process, the run zone, the settings,
and what importing and calling it loads."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest

from moxi import _machine, config, times

CASES = json.loads((Path(__file__).parent / "time_cases.json").read_text("utf-8"))
FORMS = {"clock": times.clock, "near": times.near, "moment": times.moment,
         "day": times.day, "date": times.date}


def _case_id(case):
    return "-".join(str(case.get(k, "")) for k in ("form", "at", "now", "zone", "clock")) \
        + "-" + "-".join(sorted(case.get("options", {})))


def shown_in(monkeypatch, zone, clock):
    """Make every call resolve to `zone` and `clock`, through the `zoneinfo` route."""
    def resolve():
        shown = times._named(zone)
        shown.clock = clock
        return shown

    monkeypatch.setattr(times, "_resolve", resolve)


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    """Each test starts with no run zone, no loaded marker and the platform's readers."""
    monkeypatch.setattr(times, "_run", {"zone": None, "ignored": None})
    monkeypatch.setattr(times, "_loaded", [None, False])
    monkeypatch.setattr(_machine, "_readers", [])


# -- the case table ---------------------------------------------------------------------

def test_the_table_covers_every_form_zone_clock_and_option():
    cases = CASES["cases"]
    assert {c["form"] for c in cases} == set(FORMS)
    assert {c["zone"] for c in cases} == {"UTC", "America/Chicago", "Asia/Kolkata"}
    assert {c["clock"] for c in cases} == set(times.CLOCKS)
    options = {k for c in cases for k in c.get("options", {})}
    assert options == {"show_seconds", "say_today", "words"}
    assert {c["form"] for c in cases if c.get("options", {}).get("words")} == {"near", "date"}


@pytest.mark.parametrize("case", CASES["cases"], ids=_case_id)
def test_case(monkeypatch, case):
    shown_in(monkeypatch, case["zone"], case["clock"])
    kwargs = dict(case.get("options", {}))
    if "now" in case:
        kwargs["now"] = case["now"]
    assert FORMS[case["form"]](case["at"], **kwargs) == case["text"]


@pytest.mark.parametrize("case", CASES["times_of_day"],
                         ids=lambda c: f"{c['form']}-{c['input']!r}-{c.get('clock')}")
def test_time_of_day_case(monkeypatch, case):
    if case["form"] == "time_of_day":
        shown_in(monkeypatch, "UTC", case["clock"])
        assert times.time_of_day(case["input"]) == case["text"]
    elif case.get("error"):
        with pytest.raises(ValueError):
            times.parse_time_of_day(case["input"])
    else:
        assert times.parse_time_of_day(case["input"]) == case["text"]


# -- the two routes to the fields -------------------------------------------------------

class FakeZoneReader:
    def __init__(self, name, mark=1, offsets=(0, False)):
        self.name, self.mark, self.reads = name, mark, 0
        self.offs = offsets

    def marker(self):
        return self.mark

    def offsets(self):
        return self.offs

    def read(self):
        self.reads += 1
        return _machine.Answer(self.name, "a fake source")


class FakeClockReader:
    def __init__(self, clock="24-hour"):
        self.clock = clock

    def marker(self):
        return None

    def read(self):
        return _machine.Answer(self.clock, "a fake locale")


def fake_machine(monkeypatch, zone="UTC", clock="24-hour"):
    """The machine's zone and clock as `zone` and `clock`, its C library in `zone` too."""
    from datetime import datetime
    from zoneinfo import ZoneInfo

    readers = [FakeZoneReader(zone), FakeClockReader(clock)]
    monkeypatch.setattr(_machine, "_readers", readers)
    monkeypatch.setattr(times, "_localtime",
                        lambda at: datetime.fromtimestamp(at, ZoneInfo(zone)).timetuple())
    monkeypatch.setattr(times, "_tzset", lambda: None)
    return readers


def test_the_localtime_route_takes_its_fields_from_the_c_library(monkeypatch):
    fake_machine(monkeypatch, "Asia/Kolkata", "12-hour")
    fixed = time.struct_time((2026, 11, 8, 19, 12, 30, 6, 312, 0))
    monkeypatch.setattr(times, "_localtime", lambda at: fixed)
    monkeypatch.setattr(times, "_tzset", lambda: None)
    assert times.zone() is None
    assert times.clock(0) == "7:12 PM"
    assert times.moment(0, show_seconds=True) == "2026-11-08 7:12:30 PM"


def test_both_routes_give_the_same_fields():
    if hasattr(time, "tzset"):
        time.tzset()
    name = _machine.readers()[0].read().value
    named = times._named(name)
    for at in (0, 1_794_172_350, time.time(), 1_772_960_400):
        assert times._local_fields(at) == named.fields(at)


def test_a_zone_change_on_posix_runs_tzset_again(monkeypatch):
    zone_reader, _ = fake_machine(monkeypatch)
    calls = []
    monkeypatch.setattr(times, "_tzset", lambda: calls.append(1))
    times.clock(0)
    assert len(calls) == 1
    times.clock(0)
    assert len(calls) == 1  # the marker is unchanged: no source read again
    assert zone_reader.reads == 0
    zone_reader.mark = 2
    times.clock(0)
    assert len(calls) == 2


def test_a_zone_change_on_windows_moves_to_the_named_zone(monkeypatch):
    zone_reader, _ = fake_machine(monkeypatch, "UTC")
    monkeypatch.setattr(times, "_tzset", None)
    monkeypatch.setattr(times, "_library_offsets", lambda: (0, False))
    monkeypatch.setattr(times, "_localtime",
                        lambda at: time.struct_time((2026, 11, 8, 1, 2, 0, 6, 312, 0)))
    assert times.clock(0) == "01:02"
    zone_reader.name, zone_reader.mark = "Asia/Kolkata", 2
    assert times.clock(0) == "05:30"  # 1970-01-01T00:00Z in Kolkata, by name
    assert times.zone() is not None


def test_a_zone_changed_on_windows_before_the_first_call_is_followed(monkeypatch):
    zone_reader, _ = fake_machine(monkeypatch, "Asia/Kolkata")
    zone_reader.offs = (19800, False)
    monkeypatch.setattr(times, "_tzset", None)
    monkeypatch.setattr(times, "_library_offsets", lambda: (-21600, True))  # loaded at start
    monkeypatch.setattr(times, "_localtime", lambda at: pytest.fail("localtime used"))
    assert times.clock(0) == "05:30"
    zone_reader.offs = (-21600, True)
    assert times.clock(0) == "05:30"  # the named route holds for the process's life


def test_tz_in_the_process_env_takes_the_named_route(monkeypatch):
    fake_machine(monkeypatch, "Asia/Kolkata")
    monkeypatch.setattr(times, "_localtime", lambda at: pytest.fail("localtime used"))
    monkeypatch.setenv("TZ", "America/Chicago")
    assert times.clock(0) == "05:30"


def test_an_empty_tz_takes_the_named_route_the_doctor_names(monkeypatch):
    fake_machine(monkeypatch, "Asia/Kolkata")
    monkeypatch.setattr(times, "_localtime", lambda at: pytest.fail("localtime used"))
    monkeypatch.setenv("TZ", "")
    assert times.clock(0) == "05:30"
    assert times.read().zone_name == "Asia/Kolkata"


# -- the run zone -----------------------------------------------------------------------

def test_the_run_zone_wins_over_the_setting_and_the_machine(monkeypatch):
    fake_machine(monkeypatch, "Asia/Kolkata")
    config.set_value("moxi", "time.zone", "America/Chicago", by="test")
    times.use_run_zone("UTC")
    assert times.clock(0) == "00:00"
    settings = times.read()
    assert (settings.zone_name, settings.zone_source) == ("UTC", times.RUN)
    times.use_run_zone(":Asia/Kolkata")
    assert times.clock(0) == "05:30"


@pytest.mark.parametrize("value", ["CST6CDT,M3.2.0,M11.1.0", "/usr/share/zoneinfo/UTC",
                                   "Mars/Base"])
def test_a_run_zone_that_does_not_load_is_ignored(monkeypatch, value):
    fake_machine(monkeypatch, "Asia/Kolkata")
    times.use_run_zone(value)
    settings = times.read()
    assert (settings.zone_name, settings.zone_source) == ("Asia/Kolkata", "machine")
    assert settings.ignored_tz == value


def test_an_empty_run_zone_is_none(monkeypatch):
    fake_machine(monkeypatch, "Asia/Kolkata")
    times.use_run_zone("")
    assert times.read().ignored_tz is None
    assert times.read().zone_source == "machine"


# -- the settings -----------------------------------------------------------------------

def test_unset_reads_the_machine(monkeypatch):
    fake_machine(monkeypatch, "Asia/Kolkata", "12-hour")
    settings = times.read()
    assert (settings.zone_name, settings.clock) == ("Asia/Kolkata", "12-hour")
    assert (settings.zone_source, settings.clock_source) == ("machine", "machine")
    assert settings.zone_note == "a fake source"


def test_a_set_zone_and_clock_are_shown_in(monkeypatch):
    fake_machine(monkeypatch, "Asia/Kolkata", "12-hour")
    config.set_value("moxi", "time.zone", "America/Chicago", by="test")
    config.set_value("moxi", "time.clock", "24-hour", by="test")
    assert times.moment("2026-11-09T01:12:00Z") == "2026-11-08 19:12"
    settings = times.read()
    assert (settings.zone_source, settings.clock_source) == ("setting", "setting")
    config.unset("moxi", "time.zone", by="test")
    assert times.moment("2026-11-09T01:12:00Z") == "2026-11-09 06:42"


def test_a_hand_edited_bad_zone_falls_back_to_the_machine_without_raising(monkeypatch):
    fake_machine(monkeypatch, "Asia/Kolkata")
    path = config._config_file("moxi")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('[time]\nzone = "Mars/Base"\n')
    assert times.moment("2026-11-08T19:12:00Z") == "2026-11-09 00:42"
    settings = times.read()
    assert settings.zone_name == "Asia/Kolkata"
    assert "Mars/Base" in settings.problem and "time.zone" in settings.problem


def test_an_unreadable_config_falls_back_to_the_machine(monkeypatch):
    fake_machine(monkeypatch, "Asia/Kolkata", "12-hour")
    path = config._config_file("moxi")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("[time\n")
    assert times.clock("2026-11-08T19:12:00Z") == "12:42 AM"
    assert "can't be read" in times.read().problem


def test_a_bad_key_elsewhere_leaves_the_time_settings_in_use(monkeypatch):
    fake_machine(monkeypatch, "UTC", "24-hour")
    path = config._config_file("moxi")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('[skills]\nform = "nonsense"\n\n[time]\nzone = "Asia/Kolkata"\n'
                    'clock = "12-hour"\n')
    with pytest.raises(config.ConfigError):
        config.load("moxi", config._core_schema())
    assert times.moment("2026-11-08T19:12:00Z") == "2026-11-09 12:42 AM"
    settings = times.read()
    assert (settings.zone_name, settings.zone_source) == ("Asia/Kolkata", times.SETTING)
    assert (settings.clock, settings.problem) == ("12-hour", None)


def test_a_bad_time_key_falls_back_alone_and_is_named(monkeypatch):
    fake_machine(monkeypatch, "UTC", "24-hour")
    path = config._config_file("moxi")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('[time]\nzone = "Asia/Kolkata"\nclock = "13-hour"\n')
    assert times.moment("2026-11-08T19:12:00Z") == "2026-11-09 00:42"
    settings = times.read()
    assert (settings.zone_name, settings.clock_source) == ("Asia/Kolkata", "machine")
    assert "time.clock" in settings.problem and "13-hour" in settings.problem


def test_check_config_refuses_an_unknown_zone():
    times.check_config('[time]\nzone = "America/Chicago"\n')
    times.check_config('[time]\nzone = "machine"\n')
    with pytest.raises(config.ConfigError) as caught:
        times.check_config('[time]\nzone = "Mars/Base"\n')
    assert caught.value.key == "time.zone"
    assert "America/Chicago" in caught.value.fix


# -- what importing and calling loads ---------------------------------------------------

def _loaded_by(code: str) -> set:
    """The modules `code` adds to a fresh interpreter's, after the lines before it."""
    script = textwrap.dedent("""
        import sys, time
        import moxi.config
        moxi.config.load("moxi", moxi.config._core_schema())
        before = set(sys.modules)
        {code}
        print("\\n".join(sorted(set(sys.modules) - before)))
    """).format(code=code)
    out = subprocess.run([sys.executable, "-I", "-c", script], capture_output=True,
                         text=True, env=os.environ, check=True)
    return set(out.stdout.split())


def test_importing_the_formatter_loads_only_itself():
    assert _loaded_by("import moxi.times") == {"moxi.times"}


def test_a_machine_clock_loads_no_zone_database():
    added = _loaded_by("import moxi.times; moxi.times.clock(time.time())")
    assert "zoneinfo" not in added
    assert "datetime" not in added
    assert added <= {"moxi.times", "moxi._machine", "moxi._cldr"}


def test_a_named_zone_loads_zoneinfo():
    config.set_value("moxi", "time.zone", "Asia/Kolkata", by="test")
    added = _loaded_by("import moxi.times; moxi.times.clock(time.time())")
    assert "zoneinfo" in added


# -- what is typed back -----------------------------------------------------------------

def _shown_seconds(case) -> float:
    """The case's moment cut to what its text shows: the second or the minute."""
    at = times._epoch(case["at"])
    step = 1 if case.get("options", {}).get("show_seconds") else 60
    return float(int(at // step) * step)


READ_BACK = [c for c in CASES["cases"]
             if c["text"] != str(c["at"]) and not c.get("repeated")]


def _bare_weekday(text) -> bool:
    """Whether `words` gave a weekday with no date (`Wed`, `Wed 23:58`)."""
    return text.split(" ", 1)[0] in times.WEEKDAYS and not any(
        month in text for month in times.MONTHS)


@pytest.mark.parametrize("case", READ_BACK, ids=_case_id)
def test_every_printed_text_reads_back(monkeypatch, case):
    shown_in(monkeypatch, case["zone"], case["clock"])
    if _bare_weekday(case["text"]):
        read = times.read_day if case["form"] == "date" else times.read_local
        with pytest.raises(ValueError, match="give the date"):
            read(case["text"], now=case.get("now"))
    elif case["form"] in ("day", "date"):
        expected = case["at"] if times._day_parts(case["at"]) else times.day(case["at"])
        assert times.read_day(case["text"], now=case.get("now")) == expected
    else:
        now = case.get("now", case["at"])
        assert times.read_local(case["text"], now=now) == _shown_seconds(case)


@pytest.mark.parametrize("case", CASES["reads"],
                         ids=lambda c: f"{c['read']}-{c['text']!r}-{c['zone']}")
def test_read_case(monkeypatch, case):
    shown_in(monkeypatch, case["zone"], "24-hour")
    read = times.read_local if case["read"] == "local" else times.read_day
    if case.get("error"):
        with pytest.raises(ValueError):
            read(case["text"], now=case.get("now"))
    elif case["read"] == "local":
        assert read(case["text"], now=case.get("now")) == times._epoch(case["at"])
    else:
        assert read(case["text"], now=case.get("now")) == case["day"]


def test_a_bare_weekday_names_its_fix(monkeypatch):
    shown_in(monkeypatch, "UTC", "12-hour")
    with pytest.raises(ValueError, match="give the date, such as 2026-11-08 7:12 PM"):
        times.read_local("Wed 23:58")


def test_a_bare_weekday_day_names_a_day_in_its_fix(monkeypatch):
    shown_in(monkeypatch, "UTC", "12-hour")
    with pytest.raises(ValueError, match="give the date, such as 2026-11-08 or Nov 5"):
        times.read_day("Wed")


def test_a_day_word_with_no_time_is_refused_by_read_local(monkeypatch):
    shown_in(monkeypatch, "UTC", "24-hour")
    with pytest.raises(ValueError, match="no time"):
        times.read_local("yesterday", now="2026-11-08T20:00:00Z")


def test_reading_back_on_the_localtime_route(monkeypatch):
    fake_machine(monkeypatch, "America/Chicago")
    assert times.zone() is None
    assert times.read_local("2026-11-01 1:30 AM") == times._epoch("2026-11-01T06:30:00Z")
    assert times.read_local("2026-03-08 2:30 AM") == times._epoch("2026-03-08T08:30:00Z")


# -- durations --------------------------------------------------------------------------

@pytest.mark.parametrize("case", CASES["durations"],
                         ids=lambda c: f"{c.get('length_s')}-{c.get('start')}-{c.get('end')}")
@pytest.mark.parametrize(("zone", "clock"), [("Asia/Kolkata", "12-hour"), ("UTC", "24-hour")])
def test_duration_case(monkeypatch, case, zone, clock):
    shown_in(monkeypatch, zone, clock)
    if "length_s" in case:
        assert times.duration(case["length_s"]) == case["text"]
    else:
        assert times.duration(start=case["start"], end=case["end"]) == case["text"]


@pytest.mark.parametrize("length_s", [float("nan"), float("inf"), float("-inf")])
def test_a_duration_that_is_no_number_is_no_length(length_s):
    assert times.duration(length_s) == "0m"
    assert times.duration(start=0, end=length_s) == "0m"
