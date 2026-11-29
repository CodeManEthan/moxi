"""The machine's own zone and clock (`moxi._machine`): each reader fed fake sources, on
every platform, and the real readers of the platform the test runs on."""

from __future__ import annotations

import os
import plistlib
import sys
import time
import zoneinfo

import pytest

from moxi import _cldr, _machine


# -- the zone on Linux and macOS ------------------------------------------------------

def _zone_files(root, names_bytes):
    for name, data in names_bytes.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


@pytest.mark.parametrize(("target", "name"), [
    ("/usr/share/zoneinfo/America/Chicago", "America/Chicago"),
    ("../usr/share/zoneinfo/posix/Asia/Kolkata", "Asia/Kolkata"),
    ("/usr/share/zoneinfo/right/Europe/Paris", "Europe/Paris"),
    ("/var/db/timezone/zoneinfo/America/St_Johns", "America/St_Johns"),
])
def test_a_link_names_its_zone(tmp_path, needs_symlinks, target, name):
    localtime = tmp_path / "localtime"
    os.symlink(target, localtime)
    answer = _machine.PosixZone(str(localtime), str(tmp_path / "timezone"),
                                zone_dirs=[]).read()
    assert (answer.value, answer.fell_back) == (name, False)
    assert "links to it" in answer.note


def test_no_localtime_reads_utc(tmp_path):
    (tmp_path / "timezone").write_text("Asia/Kolkata\n")
    answer = _machine.PosixZone(str(tmp_path / "localtime"),
                                str(tmp_path / "timezone")).read()
    assert (answer.value, answer.fell_back) == ("UTC", False)


def test_a_copied_file_reads_etc_timezone(tmp_path):
    (tmp_path / "localtime").write_bytes(b"TZif copied")
    (tmp_path / "timezone").write_text("America/Chicago\n")
    answer = _machine.PosixZone(str(tmp_path / "localtime"), str(tmp_path / "timezone"),
                                zone_dirs=[]).read()
    assert answer.value == "America/Chicago"


def test_a_copied_file_matches_a_zone_file_by_bytes(tmp_path):
    db = tmp_path / "zoneinfo"
    _zone_files(db, {"US/Central": b"central", "CST6CDT": b"central",
                     "America/Chicago": b"central", "posix/America/Aaa": b"central",
                     "Asia/Kolkata": b"kolkata", "Europe/Paris": b"centrak"})
    (tmp_path / "localtime").write_bytes(b"central")
    kept = tmp_path / "run"
    reader = _machine.PosixZone(str(tmp_path / "localtime"), None, zone_dirs=[db],
                                kept_dir=kept)
    answer = reader.read()
    assert (answer.value, answer.fell_back) == ("America/Chicago", False)
    # The next process takes the match from the kept file, reading no zone file.
    again = _machine.PosixZone(str(tmp_path / "localtime"), None, zone_dirs=[],
                               kept_dir=kept).read()
    assert again.value == "America/Chicago"


def test_a_copied_file_nothing_matches_falls_back_to_a_fixed_offset(tmp_path):
    (tmp_path / "localtime").write_bytes(b"nothing like it")
    db = tmp_path / "zoneinfo"
    _zone_files(db, {"America/Chicago": b"central"})
    reader = _machine.PosixZone(str(tmp_path / "localtime"), None, zone_dirs=[db],
                                offset_s=lambda: -6 * 3600)
    answer = reader.read()
    assert (answer.value, answer.fell_back) == ("Etc/GMT+6", True)
    assert "no daylight saving" in answer.note
    half = _machine.PosixZone(str(tmp_path / "localtime"), None, zone_dirs=[],
                              offset_s=lambda: 19800).read()
    assert (half.value, half.fell_back) == ("UTC", True)


def test_a_copied_file_never_reads_as_a_root_entry_that_is_no_zone(tmp_path):
    # Debian-family tzdata links zoneinfo/localtime to /etc/localtime, so that entry
    # always has the copy's bytes; posixrules and Factory are no zone either.
    db = tmp_path / "zoneinfo"
    _zone_files(db, {"localtime": b"copied", "posixrules": b"copied",
                     "Factory": b"copied", "America/Chicago": b"central"})
    (tmp_path / "localtime").write_bytes(b"copied")
    assert _machine.match_bytes(b"copied", [db]) is None
    answer = _machine.PosixZone(str(tmp_path / "localtime"), None, zone_dirs=[db],
                                offset_s=lambda: -6 * 3600).read()
    assert (answer.value, answer.fell_back) == ("Etc/GMT+6", True)
    # A database whose only match is no zone doesn't stop the search of the next one.
    packaged = tmp_path / "tzdata"
    _zone_files(packaged, {"Asia/Kolkata": b"copied"})
    assert _machine.match_bytes(b"copied", [db, packaged]) == "Asia/Kolkata"


def test_a_zone_name_at_the_root_is_a_zone_and_an_area_city_twin_wins(tmp_path):
    db = tmp_path / "zoneinfo"
    _zone_files(db, {"localtime": b"central", "CST6CDT": b"central",
                     "Japan": b"tokyo", "Asia/Tokyo": b"tokyo",
                     "UTC": b"utc", "Factory": b"utc", "__init__.py": b"",
                     "Asia/__init__.py": b""})
    assert _machine.match_bytes(b"central", [db]) == "CST6CDT"
    assert _machine.match_bytes(b"tokyo", [db]) == "Asia/Tokyo"
    assert _machine.match_bytes(b"utc", [db]) == "UTC"
    assert _machine.match_bytes(b"", [db]) is None


def _real_zone_file(name):
    for root in _machine.default_zone_dirs():
        path = os.path.join(root, name)
        if os.path.isfile(path):
            return path
    pytest.skip(f"this system's zone databases have no {name}")


@pytest.mark.parametrize("name", ["CST6CDT", "EST5EDT", "MST7MDT", "PST8PDT"])
def test_a_copied_legacy_zone_reads_back_with_its_daylight_saving(tmp_path, name):
    from datetime import datetime

    localtime = tmp_path / "localtime"
    with open(_real_zone_file(name), "rb") as fh:
        localtime.write_bytes(fh.read())
    answer = _machine.PosixZone(str(localtime), None).read()
    assert not answer.fell_back
    assert "has its bytes" in answer.note
    read, own = zoneinfo.ZoneInfo(answer.value), zoneinfo.ZoneInfo(name)
    for month in (1, 7):
        at = datetime(2026, month, 15, 12)
        assert at.replace(tzinfo=read).utcoffset() == at.replace(tzinfo=own).utcoffset()
    winter, summer = (datetime(2026, m, 15, 12, tzinfo=read).utcoffset() for m in (1, 7))
    assert winter != summer


def test_a_kept_name_that_is_no_zone_is_matched_again(tmp_path, monkeypatch):
    import json

    # Where tzdata has a zoneinfo/localtime, zoneinfo loads the name `localtime`.
    monkeypatch.setattr(_machine, "loads", lambda name: True)

    localtime = tmp_path / "localtime"
    localtime.write_bytes(b"copied")
    st = os.stat(localtime)
    kept = tmp_path / "run"
    kept.mkdir()
    (kept / _machine.ZONE_FILE).write_text(json.dumps(
        {"size": st.st_size, "mtime_ns": st.st_mtime_ns, "name": "localtime"}))
    db = tmp_path / "zoneinfo"
    _zone_files(db, {"localtime": b"copied", "Asia/Kolkata": b"copied"})
    answer = _machine.PosixZone(str(localtime), None, zone_dirs=[db],
                                kept_dir=kept).read()
    assert (answer.value, answer.fell_back) == ("Asia/Kolkata", False)


def test_the_zone_is_read_again_only_when_its_marker_changes(tmp_path, monkeypatch):
    localtime = tmp_path / "localtime"
    localtime.write_bytes(b"x")
    (tmp_path / "timezone").write_text("America/Chicago\n")
    reader = _machine.PosixZone(str(localtime), str(tmp_path / "timezone"), zone_dirs=[])
    reads = []
    real = reader._read
    monkeypatch.setattr(reader, "_read", lambda marker: reads.append(1) or real(marker))
    assert reader.read().value == "America/Chicago"
    assert reader.read().value == "America/Chicago"
    assert len(reads) == 1
    (tmp_path / "timezone").write_text("Asia/Kolkata\n")
    os.utime(tmp_path / "timezone", ns=(1, 1))
    assert reader.read().value == "Asia/Kolkata"
    assert len(reads) == 2


@pytest.mark.parametrize(("offset_s", "name"), [
    (0, "UTC"), (-6 * 3600, "Etc/GMT+6"), (9 * 3600, "Etc/GMT-9"), (19800, None)])
def test_fixed_zone(offset_s, name):
    assert _machine.fixed_zone(offset_s) == name
    if name is not None:
        assert zoneinfo.ZoneInfo(name)


# -- the zone on Windows ----------------------------------------------------------------

class FakeRegistry:
    """A stand-in for `winreg`: each key path's values and last-write time."""

    HKEY_LOCAL_MACHINE = "HKLM"
    HKEY_CURRENT_USER = "HKCU"

    def __init__(self, keys):
        self.keys = keys
        self.opened = 0

    def OpenKey(self, root, path):  # noqa: N802 -- winreg's name
        if (root, path) not in self.keys:
            raise FileNotFoundError(path)
        self.opened += 1
        return (root, path)

    def QueryInfoKey(self, key):  # noqa: N802 -- winreg's name
        return (0, len(self.keys[key][0]), self.keys[key][1])

    def QueryValueEx(self, key, name):  # noqa: N802 -- winreg's name
        values = self.keys[key][0]
        if name not in values:
            raise FileNotFoundError(name)
        return values[name], 1


ZONE = ("HKLM", _machine.WINDOWS_ZONE_KEY)
CLOCK = ("HKCU", _machine.WINDOWS_CLOCK_KEY)


def test_windows_zone_maps_the_registry_name():
    registry = FakeRegistry({ZONE: ({"TimeZoneKeyName": "Central Standard Time"}, 1)})
    reader = _machine.WindowsZone(registry)
    answer = reader.read()
    assert (answer.value, answer.fell_back) == ("America/Chicago", False)
    registry.keys[ZONE] = ({"TimeZoneKeyName": "India Standard Time"}, 1)
    assert reader.read().value == "America/Chicago"  # the marker is unchanged
    registry.keys[ZONE] = ({"TimeZoneKeyName": "India Standard Time"}, 2)
    assert reader.read().value == "Asia/Kolkata"
    assert registry.opened == 1  # the key stays open


def test_windows_zone_with_no_iana_name_falls_back():
    registry = FakeRegistry({ZONE: ({"TimeZoneKeyName": "Mars Standard Time"}, 1)})
    answer = _machine.WindowsZone(registry, offset_s=lambda: 3600).read()
    assert (answer.value, answer.fell_back) == ("Etc/GMT-1", True)
    missing = _machine.WindowsZone(FakeRegistry({}), offset_s=lambda: 0).read()
    assert (missing.value, missing.fell_back) == ("UTC", True)


def _systemtime(month):
    return (0).to_bytes(2, "little") + month.to_bytes(2, "little") + bytes(12)


def _dword(value):
    return value & 0xFFFFFFFF


@pytest.mark.parametrize(("values", "offsets"), [
    ({"Bias": _dword(-330), "StandardBias": 0, "DaylightBias": 0,
      "StandardStart": _systemtime(0), "DaylightStart": _systemtime(0)}, (19800, False)),
    ({"Bias": 360, "StandardBias": 0, "DaylightBias": _dword(-60),
      "StandardStart": _systemtime(11), "DaylightStart": _systemtime(3)}, (-21600, True)),
    ({"Bias": 360, "StandardBias": 0, "DaylightBias": _dword(-60),
      "StandardStart": _systemtime(11), "DaylightStart": _systemtime(3),
      "DynamicDaylightTimeDisabled": 1}, (-21600, False)),
    ({"Bias": 360}, None),
    ({"Bias": 360, "StandardBias": 0, "DaylightBias": 0, "StandardStart": b"",
      "DaylightStart": b""}, None),
])
def test_windows_zone_offsets_are_the_c_runtimes(values, offsets):
    registry = FakeRegistry({ZONE: (values, 1)})
    assert _machine.WindowsZone(registry).offsets() == offsets
    assert _machine.WindowsZone(FakeRegistry({})).offsets() is None


def test_every_windows_zone_maps_to_a_zone_that_loads():
    assert len(_cldr.WINDOWS_ZONES) > 100
    assert [windows_name for windows_name in _cldr.WINDOWS_ZONES
            if not any(_machine.loads(name)
                       for name in _machine.windows_zone_names(windows_name))] == []


#: Old names IANA keeps only as links in its `backward` file, which a tz database may
#: leave out, among them each old name CLDR gives a Windows zone.
IANA_LINKS = frozenset({
    "America/Buenos_Aires", "America/Godthab", "America/Indianapolis", "Asia/Calcutta",
    "Asia/Katmandu", "Asia/Rangoon", "Asia/Saigon", "Atlantic/Reykjavik", "Europe/Kiev",
    "Asia/Ulan_Bator", "Pacific/Truk", "US/Eastern"})
#: IANA's own names for those renamed zones, which a tz database older than the rename
#: lacks.
RENAMED = frozenset({
    "America/Argentina/Buenos_Aires", "America/Nuuk", "America/Indiana/Indianapolis",
    "Asia/Kolkata", "Asia/Kathmandu", "Asia/Yangon", "Europe/Kyiv"})


def test_windows_zones_map_to_iana_names_not_links():
    # Atlantic/Reykjavik is a zone of its own in CLDR and a link in IANA; its reader
    # tries the zone the link names next.
    assert set(_cldr.WINDOWS_ZONES.values()) & IANA_LINKS <= {"Atlantic/Reykjavik"}
    assert _machine.windows_zone_names("Greenwich Standard Time") == (
        "Atlantic/Reykjavik", "Africa/Abidjan")
    assert _machine.windows_zone_names("Mars Standard Time") == ()


@pytest.mark.parametrize(("missing", "india", "greenwich"), [
    (IANA_LINKS, "Asia/Kolkata", "Africa/Abidjan"),  # a tz database without the links
    (RENAMED, "Asia/Calcutta", "Atlantic/Reykjavik"),  # one older than the renames
])
def test_windows_zone_reads_where_some_names_are_missing(monkeypatch, missing, india,
                                                         greenwich):
    monkeypatch.setattr(_machine, "loads", lambda name: name not in missing)

    def read(windows_name):
        registry = FakeRegistry({ZONE: ({"TimeZoneKeyName": windows_name}, 1)})
        return _machine.WindowsZone(registry, offset_s=lambda: 0).read()

    assert read("India Standard Time").value == india
    assert read("Greenwich Standard Time").value == greenwich
    assert [name for name in _cldr.WINDOWS_ZONES if read(name).fell_back] == []


# -- the clock --------------------------------------------------------------------------

@pytest.mark.parametrize(("locale", "clock"), [
    ("en_US.UTF-8", "12-hour"), ("en_GB.UTF-8", "24-hour"), ("en_IN", "12-hour"),
    ("de_DE.UTF-8@euro", "24-hour"), ("fr_CA.UTF-8", "24-hour"), ("en_CA.UTF-8", "12-hour"),
    ("C", None), ("POSIX", None), ("C.UTF-8", None)])
def test_clock_of_locale(locale, clock):
    assert _machine.clock_of_locale(locale) == clock


def _locale_files(tmp_path, *texts):
    paths = []
    for number, text in enumerate(texts):
        path = tmp_path / f"locale{number}"
        if text is not None:
            path.write_text(text)
        paths.append(str(path))
    return paths


def test_locale_clock_reads_lc_time_before_lang_and_the_first_file_that_sets_one(tmp_path):
    files = _locale_files(tmp_path, None, 'LANG="en_GB.UTF-8"\nLC_TIME=en_US.UTF-8\n',
                          "LANG=de_DE.UTF-8\n")
    answer = _machine.LocaleClock(files).read()
    assert (answer.value, answer.fell_back) == ("12-hour", False)
    assert answer.note == f"the locale en_US.UTF-8 in {files[1]}"


def test_locale_clock_with_no_region_or_no_file_reads_24_hour(tmp_path):
    files = _locale_files(tmp_path, "# comment\nexport LANG=C\n")
    answer = _machine.LocaleClock(files).read()
    assert (answer.value, answer.fell_back) == ("24-hour", False)
    (tmp_path / "other").mkdir()
    nothing = _machine.LocaleClock(_locale_files(tmp_path / "other", None, "")).read()
    assert (nothing.value, nothing.fell_back) == ("24-hour", True)


def test_locale_clock_follows_a_change(tmp_path):
    files = _locale_files(tmp_path, "LANG=en_GB.UTF-8\n")
    reader = _machine.LocaleClock(files)
    assert reader.read().value == "24-hour"
    (tmp_path / "locale0").write_text("LANG=en_US.UTF-8\n")
    os.utime(tmp_path / "locale0", ns=(1, 1))
    assert reader.read().value == "12-hour"


@pytest.mark.parametrize(("locale", "found"), [
    ("en_US", ("en", "US")), ("en_US@rg=gbzzzz", ("en", "GB")),
    ("zh-Hans_CN", ("zh", "CN")), ("en", None), ("en_US@calendar=gregorian", ("en", "US"))])
def test_region_of_apple_locale(locale, found):
    assert _machine.region_of_apple_locale(locale) == found


def _plist(path, **prefs):
    with open(path, "wb") as fh:
        plistlib.dump(prefs, fh, fmt=plistlib.FMT_BINARY)
    return path


@pytest.mark.parametrize(("prefs", "clock", "forced"), [
    ({"AppleLocale": "en_US"}, "12-hour", None),
    ({"AppleLocale": "en_US@rg=gbzzzz"}, "24-hour", None),
    ({"AppleLocale": "zh-Hans_CN"}, "24-hour", None),
    ({"AppleLocale": "en_US", "AppleICUForce24HourTime": True}, "24-hour",
     ("24-hour", "12-hour")),
    ({"AppleLocale": "en_GB", "AppleICUForce12HourTime": True}, "12-hour",
     ("12-hour", "24-hour")),
    ({"AppleLocale": "en_GB", "AppleICUForce24HourTime": True}, "24-hour", None),
])
def test_mac_clock(tmp_path, prefs, clock, forced):
    path = _plist(tmp_path / "prefs.plist", **prefs)
    answer = _machine.MacClock(path).read()
    assert (answer.value, answer.forced, answer.fell_back) == (clock, forced, False)


def test_mac_clock_reads_the_accounts_own_preferences_file(tmp_path):
    from datetime import datetime

    from moxi import paths

    path = paths.home().joinpath(*_machine.GLOBAL_PREFERENCES)
    path.parent.mkdir(parents=True, exist_ok=True)
    _plist(path, AppleLanguages=["en-US", "fr-FR"], AppleLocale="en_US",
           AppleICUForce24HourTime=True, AppleMeasurementUnits="Inches",
           AppleMetricUnits=False, AppleAntiAliasingThreshold=4,
           NSUserDictionaryReplacementItems=[{"on": 1, "replace": "omw",
                                              "with": "On my way!"}],
           NSPreferredWebServices={"NSWebServicesProviderWebSearch": {
               "NSDefaultDisplayName": "Google", "NSProviderIdentifier": "com.google.www"}},
           com_apple_sound_beep_volume=0.7788, AKLastIDMSEnvironment=b"\x00\x01",
           LastUpdate=datetime(2026, 11, 2, 9, 30))
    answer = _machine.MacClock(kept_dir=tmp_path).read()
    assert (answer.value, answer.forced) == ("24-hour", ("24-hour", "12-hour"))
    assert answer.note == f"AppleICUForce24HourTime in {path}"


def test_mac_clock_is_kept_for_the_next_process(tmp_path, monkeypatch):
    path = _plist(tmp_path / "prefs.plist", AppleLocale="en_US")
    kept = tmp_path / "run"
    assert _machine.MacClock(path, kept_dir=kept).read().value == "12-hour"
    assert (kept / _machine.CLOCK_FILE).exists()
    reader = _machine.MacClock(path, kept_dir=kept)
    monkeypatch.setattr(reader, "_parse", lambda path: pytest.fail("parsed again"))
    assert reader.read().value == "12-hour"


def test_mac_clock_unreadable_falls_back(tmp_path):
    (tmp_path / "prefs.plist").write_bytes(b"not a plist")
    answer = _machine.MacClock(tmp_path / "prefs.plist").read()
    assert (answer.value, answer.fell_back) == ("24-hour", True)
    missing = _machine.MacClock(tmp_path / "none.plist").read()
    assert (missing.value, missing.fell_back) == ("24-hour", True)


@pytest.mark.parametrize(("pattern", "clock"), [
    ("h:mm tt", "12-hour"), ("HH:mm", "24-hour"), ("H:mm", "24-hour"),
    ("tt hh:mm", "12-hour")])
def test_windows_clock(pattern, clock):
    registry = FakeRegistry({CLOCK: ({"sShortTime": pattern}, 1)})
    assert _machine.WindowsClock(registry).read().value == clock


def test_windows_clock_missing_falls_back():
    answer = _machine.WindowsClock(FakeRegistry({})).read()
    assert (answer.value, answer.fell_back) == ("24-hour", True)


# -- the platform's own readers ---------------------------------------------------------

def test_this_platforms_readers_give_a_zone_that_matches_the_c_library():
    if hasattr(time, "tzset"):
        time.tzset()  # the fence took TZ away; the C library reads the machine's zone
    zone_reader, clock_reader = _machine.readers()
    name = zone_reader.read().value
    now = time.time()
    from datetime import datetime

    offset = datetime.fromtimestamp(now, zoneinfo.ZoneInfo(name)).utcoffset()
    assert offset.total_seconds() == time.localtime(now).tm_gmtoff
    assert clock_reader.read().value in ("12-hour", "24-hour")


# -- a process with no home folder ------------------------------------------------------

@pytest.fixture
def no_home(default_home, tmp_path, monkeypatch):
    """A process nothing places a home folder for (a service, a container): no home
    variable and no home of the account's own, working in an empty directory of its own,
    the core's roots left to their defaults."""
    from moxi import _win, paths

    for name in ("HOME", "USERPROFILE", "HOMEDRIVE", "HOMEPATH", "XDG_RUNTIME_DIR",
                 "XDG_STATE_HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(paths, "_account_home", lambda: None)

    def no_profile(kind):
        raise OSError(f"no {kind} folder")

    monkeypatch.setattr(_win, "known_folder", no_profile)
    work_dir = tmp_path / "work"
    work_dir.mkdir()
    monkeypatch.chdir(work_dir)
    with pytest.raises(LookupError):
        paths.home()
    return work_dir


def test_a_process_with_no_home_reads_the_time_without_one(no_home, tmp_path,
                                                            monkeypatch):
    from moxi import times

    assert _machine.LocaleClock().files() == list(_machine.LOCALE_FILES)
    clock = _machine.MacClock(kept_dir=_machine._runtime_kept_dir).read()
    assert (clock.value, clock.fell_back) == ("24-hour", True)
    assert "no home folder" in clock.note
    if sys.platform != "win32":
        # The runtime root would be a `~` path under the working directory.
        assert _machine._runtime_kept_dir() is None
    db = tmp_path / "zoneinfo"
    _zone_files(db, {"Asia/Kolkata": b"copied"})
    (tmp_path / "localtime").write_bytes(b"copied")
    zone = _machine.PosixZone(str(tmp_path / "localtime"), None, zone_dirs=[db],
                              kept_dir=_machine._runtime_kept_dir).read()
    assert zone.value == "Asia/Kolkata"
    # A format call, through this platform's own readers.
    monkeypatch.setattr(times, "_run", {"zone": None, "ignored": None})
    monkeypatch.setattr(times, "_loaded", [None, False])
    monkeypatch.setattr(_machine, "_readers", [])
    assert times.moment(0)
    assert times.read().clock in ("12-hour", "24-hour")
    assert list(no_home.iterdir()) == []
