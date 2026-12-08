"""This computer's own time zone and clock, read from the machine's settings.

`machine` in the core's `time.zone` and `time.clock` means these. They come from the
machine's own sources, never from the process's environment (`TZ`, `LANG`, `LC_*`), so a
shell, a daemon, a page server and a hook read the same answer:

    zone                                           clock
    Linux    /etc/localtime's link target after   LC_TIME, else LANG, from
             zoneinfo/ (a leading posix/ or       ~/.config/locale.conf, then
             right/ taken off); a copied file:    /etc/locale.conf, then
             /etc/timezone, else the zone file    /etc/default/locale; the locale's
             with the same bytes; no file: UTC    region in the CLDR table (no region,
                                                  as in C or POSIX: 24-hour)
    macOS    /etc/localtime's link target         ~/Library/Preferences/.GlobalPreferences
                                                  .plist: AppleICUForce24HourTime or
                                                  AppleICUForce12HourTime, else
                                                  AppleLocale's region in the table
    Windows  the registry's TimeZoneKeyName,      the registry's sShortTime: an h is
             mapped to IANA by CLDR's table       12-hour, an H 24-hour

The Windows zone table holds IANA's own name for each zone (`Asia/Kolkata`, not CLDR's
`Asia/Calcutta`, a link some tz databases leave out), and the zone's other names, tried in
turn when it doesn't load (`windows_zone_names`).

A zone no source names falls back to a fixed offset (`Etc/GMT+6` for UTC-6), with no
daylight saving; a clock that can't be read falls back to 24-hour. Each answer says where
it came from and whether it fell back.

Each reader keeps its last answer with its source's change marker (a file's `lstat` or
size and time; a registry key's last-write time, the key kept open) and reads the source
again only when the marker changes. A copied `/etc/localtime` matched by bytes, and the
macOS clock (`plistlib` is slow to import), are also kept in the core's runtime
directory, keyed on their file's size and time, so the next process skips the work.

The Windows zone reader also gives the registry's zone as the C runtime loads it, its
standard offset and whether it has daylight saving (`WindowsZone.offsets`), so a process
can tell whether the zone its C runtime loaded at start is still the machine's.

A process nothing places a home folder for (a service or a container with no home
variable and no home of its own) reads no account file: its clock comes from the system's
files or falls back, as for a missing file, and nothing is kept outside an absolute runtime
directory.

Every path and the registry are parameters, so a test feeds fake sources on any system.
"""

from __future__ import annotations

import os

from . import _cldr

LOCALTIME = "/etc/localtime"
TIMEZONE_FILE = "/etc/timezone"
#: The system locale files, after the account's own `~/.config/locale.conf`.
LOCALE_FILES = ("/etc/locale.conf", "/etc/default/locale")
#: The macOS preferences file, under the account's home.
GLOBAL_PREFERENCES = ("Library", "Preferences", ".GlobalPreferences.plist")
WINDOWS_ZONE_KEY = r"SYSTEM\CurrentControlSet\Control\TimeZoneInformation"
WINDOWS_CLOCK_KEY = r"Control Panel\International"
#: The files in the core's runtime directory that keep a slow answer.
ZONE_FILE = "time-machine-zone"
CLOCK_FILE = "time-machine-clock"

TWELVE = "12-hour"
TWENTY_FOUR = "24-hour"

_LINK = 0o120000
_KIND = 0o170000


class Answer:
    """One reader's answer: `value` (a zone name or a clock), `note` (where it came from,
    for the doctor's row) and `fell_back` (no source named it). `forced` is a macOS
    clock forced against its locale's, as `(forced, locale's)`; else None."""

    __slots__ = ("value", "note", "fell_back", "forced")

    def __init__(self, value, note, *, fell_back=False, forced=None):
        self.value = value
        self.note = note
        self.fell_back = fell_back
        self.forced = forced

    def __repr__(self) -> str:
        return f"Answer({self.value!r}, {self.note!r}, fell_back={self.fell_back})"


def loads(name: str) -> bool:
    """Whether `zoneinfo` loads zone `name`."""
    if not name or not isinstance(name, str):
        return False
    try:
        import zoneinfo

        zoneinfo.ZoneInfo(name)
    except Exception:  # noqa: BLE001 - any refusal means the name can't be used
        return False
    return True


def windows_zone_names(windows_name: str) -> tuple:
    """The IANA names of Windows zone `windows_name`, in the order a reader tries them:
    IANA's own name, then the zone's other names (CLDR's id, the zone a link names); none
    for a name CLDR doesn't map."""
    iana = _cldr.WINDOWS_ZONES.get(windows_name)
    if iana is None:
        return ()
    return (iana, *_cldr.ZONE_OTHER_NAMES.get(iana, ()))


def fixed_zone(offset_s: int) -> str | None:
    """The `Etc` name of a whole-hour UTC offset (`Etc/GMT+6` for UTC-6), `UTC` for none,
    or None for an offset that isn't whole hours."""
    if offset_s == 0:
        return "UTC"
    if offset_s % 3600:
        return None
    hours = -offset_s // 3600
    return f"Etc/GMT{hours:+d}"


def _fallback(offset_s: int, why: str) -> Answer:
    name = fixed_zone(offset_s)
    if name is None:
        return Answer("UTC", f"{why}, and its offset is not whole hours, so UTC",
                      fell_back=True)
    return Answer(name, f"{why}, so the fixed offset {name}, with no daylight saving",
                  fell_back=True)


def _file_marker(path) -> tuple | None:
    if path is None:
        return None
    try:
        st = os.stat(path)
    except OSError:
        return None
    return (st.st_size, st.st_mtime_ns)


# -- the zone on Linux and macOS -------------------------------------------------------

class PosixZone:
    """The zone `/etc/localtime` names. `zone_dirs` are the zone databases a copied file
    is matched against (`zoneinfo.TZPATH` and the `tzdata` package's, without them);
    `kept_dir` is where a match is kept for the next process (None: nowhere);
    `offset_s` gives the C library's offset now, for the fallback."""

    def __init__(self, localtime=LOCALTIME, timezone=TIMEZONE_FILE, *, zone_dirs=None,
                 kept_dir=None, offset_s=None):
        self.localtime = localtime
        self.timezone = timezone
        self.zone_dirs = zone_dirs
        self.kept_dir = kept_dir
        self.offset_s = offset_s
        self._kept = None

    def marker(self) -> tuple:
        """What changes when the machine's zone does: `/etc/localtime`'s inode, size,
        time and link target, and `/etc/timezone`'s size and time."""
        try:
            st = os.lstat(self.localtime)
        except OSError:
            own = None
        else:
            target = os.readlink(self.localtime) if st.st_mode & _KIND == _LINK else None
            own = (st.st_ino, st.st_size, st.st_mtime_ns, target)
        return (own, _file_marker(self.timezone))

    def read(self) -> Answer:
        marker = self.marker()
        kept = self._kept
        if kept is not None and kept[0] == marker:
            return kept[1]
        answer = self._read(marker)
        self._kept = (marker, answer)
        return answer

    def _read(self, marker) -> Answer:
        own = marker[0]
        if own is None:
            return Answer("UTC", f"no {self.localtime}, so UTC")
        target = own[3]
        if target is not None:
            name = zone_of_link(target)
            if name is not None and loads(name):
                return Answer(name, f"{self.localtime} links to it")
        name = _first_line(self.timezone)
        if name and loads(name):
            return Answer(name, f"named in {self.timezone}")
        name = self._matched(own)
        if name is not None:
            return Answer(name, f"{self.localtime} has its bytes")
        return _fallback(self._offset(), f"nothing names the zone in {self.localtime}")

    def _offset(self) -> int:
        if self.offset_s is not None:
            return self.offset_s()
        import time

        return time.localtime().tm_gmtoff  # noqa: MX7 -- reads the machine zone for the shared formatter

    def _matched(self, own) -> str | None:
        """The zone whose file has `/etc/localtime`'s bytes, kept by size and time."""
        key = {"size": own[1], "mtime_ns": own[2]}
        kept = _read_kept(self.kept_dir, ZONE_FILE)
        if kept is not None and all(kept.get(k) == v for k, v in key.items()):
            name = kept.get("name")
            if name is None or (isinstance(name, str) and is_zone_name(name)
                                and loads(name)):
                return name
        try:
            with open(self.localtime, "rb") as fh:
                data = fh.read()
        except OSError:
            return None
        name = match_bytes(data, self._zone_dirs())
        _write_kept(self.kept_dir, ZONE_FILE, {**key, "name": name})
        return name

    def _zone_dirs(self) -> list:
        if self.zone_dirs is not None:
            return list(self.zone_dirs)
        return default_zone_dirs()


def zone_of_link(target: str) -> str | None:
    """The zone a link to a zone file names: the part after `zoneinfo/`, with a leading
    `posix/` or `right/` taken off."""
    target = target.replace("\\", "/")
    _, found, name = target.rpartition("zoneinfo/")
    if not found or not name:
        return None
    for prefix in ("posix/", "right/"):
        name = name.removeprefix(prefix)
    return name or None


def default_zone_dirs() -> list:
    """The zone databases on this system: `zoneinfo.TZPATH`, then the `tzdata`
    package's when it is installed."""
    import zoneinfo

    dirs = [d for d in zoneinfo.TZPATH if os.path.isdir(d)]
    try:
        import tzdata.zoneinfo as packaged
    except ImportError:
        return dirs
    dirs.append(os.path.dirname(packaged.__file__))
    return dirs


#: The files a zone database ships that are no zone. `localtime` (Debian-family tzdata
#: links it to `/etc/localtime`, so it has a copy's bytes), `posixrules` (a copy of a
#: zone the database's tools read) and `Factory` (no zone's rules, `-00`) are zone files
#: that name no zone; the rest are the database's tables and notes.
NON_ZONES = frozenset({
    "localtime", "posixrules", "Factory", "zone.tab", "zone1970.tab", "zonenow.tab",
    "iso3166.tab", "tzdata.zi", "leapseconds", "leap-seconds.list", "SECURITY",
    "+VERSION"})


def is_zone_name(name: str) -> bool:
    """Whether a zone database's file `name` may be named as the machine's zone: every
    name but the `NON_ZONES` and the `tzdata` package's Python files (`__init__.py`,
    `__pycache__/`), whose parts start with `_` as no zone's do."""
    return name not in NON_ZONES and not any(part.startswith("_")
                                             for part in name.split("/"))


def match_bytes(data: bytes, zone_dirs) -> str | None:
    """The name of the zone file with exactly `data`'s bytes, or None. A `NON_ZONES` name
    is never returned (`is_zone_name`), and a database whose only match is one doesn't
    stop the search of the next; on equal bytes the first `Area/City` name in sorted order
    wins (`Asia/Tokyo` over `Japan`), then the first other name (`CST6CDT`)."""
    found = []
    for root in zone_dirs:
        for current, subdirs, files in os.walk(root):
            rel = os.path.relpath(current, root).replace("\\", "/")
            subdirs[:] = [d for d in subdirs if not d.startswith("_")]
            if rel == ".":
                subdirs[:] = [d for d in subdirs if d not in ("posix", "right")]
                rel = ""
            for file in files:
                name = f"{rel}/{file}" if rel else file
                if not is_zone_name(name):
                    continue
                path = os.path.join(current, file)
                try:
                    if os.path.getsize(path) != len(data):
                        continue
                    with open(path, "rb") as fh:
                        if fh.read() != data:
                            continue
                except OSError:
                    continue
                found.append(name)
        if found:
            break
    if not found:
        return None
    found.sort(key=lambda name: ("/" not in name, name))
    return found[0]


# -- the zone on Windows ----------------------------------------------------------------

class WindowsZone:
    """The zone the registry's `TimeZoneKeyName` names, mapped to IANA. `registry` is
    `winreg` or a stand-in with its `OpenKey`, `QueryValueEx`, `QueryInfoKey` and
    `HKEY_LOCAL_MACHINE`."""

    def __init__(self, registry=None, *, offset_s=None):
        self.registry = registry
        self.offset_s = offset_s
        self._key = None
        self._kept = None

    def _reg(self):
        if self.registry is None:
            import winreg

            self.registry = winreg
        return self.registry

    def marker(self):
        """The key's last-write time, the key opened once and kept open."""
        reg = self._reg()
        try:
            if self._key is None:
                self._key = reg.OpenKey(reg.HKEY_LOCAL_MACHINE, WINDOWS_ZONE_KEY)
            return reg.QueryInfoKey(self._key)[2]
        except OSError:
            self._key = None
            return None

    def read(self) -> Answer:
        marker = self.marker()
        kept = self._kept
        if kept is not None and kept[0] == marker:
            return kept[1]
        answer = self._read()
        self._kept = (marker, answer)
        return answer

    def _read(self) -> Answer:
        reg = self._reg()
        name = None
        if self._key is not None:
            try:
                name = reg.QueryValueEx(self._key, "TimeZoneKeyName")[0]
            except OSError:
                name = None
        if not name:
            return _fallback(self._offset(), "the registry names no time zone")
        for iana in windows_zone_names(str(name).rstrip("\0")):
            if loads(iana):
                return Answer(iana, f"the registry's zone {name!r}")
        return _fallback(self._offset(), f"the registry's zone {name!r} has no IANA name")

    def _offset(self) -> int:
        if self.offset_s is not None:
            return self.offset_s()
        import time

        return time.localtime().tm_gmtoff  # noqa: MX7 -- reads the machine zone for the shared formatter

    def offsets(self) -> tuple | None:
        """The registry's zone as the C runtime loads it: `(standard offset east of UTC in
        seconds, whether it has daylight saving)`, the shape of `time.timezone` and
        `time.daylight`; None when a value can't be read."""
        reg = self._reg()
        if self._key is None:
            self.marker()
        if self._key is None:
            return None
        try:
            values = {name: reg.QueryValueEx(self._key, name)[0] for name in (
                "Bias", "StandardBias", "DaylightBias", "StandardStart", "DaylightStart")}
        except OSError:
            return None
        try:
            disabled = reg.QueryValueEx(self._key, "DynamicDaylightTimeDisabled")[0]
        except OSError:
            disabled = 0
        try:
            bias, standard_bias, daylight_bias = (
                _signed(values[name]) for name in ("Bias", "StandardBias", "DaylightBias"))
            standard_month = _month(values["StandardStart"])
            daylight_month = 0 if disabled else _month(values["DaylightStart"])
        except (TypeError, ValueError):
            return None
        if standard_month:
            bias += standard_bias
        return -bias * 60, bool(daylight_month and daylight_bias)


def _signed(dword) -> int:
    """A registry DWORD read as the signed 32-bit number it holds."""
    value = int(dword)
    return value - (1 << 32) if value >= 1 << 31 else value


def _month(systemtime) -> int:
    """The month of a registry `SYSTEMTIME` (16 bytes, little-endian words); 0 is none."""
    if not isinstance(systemtime, (bytes, bytearray)) or len(systemtime) < 4:
        raise ValueError("not a SYSTEMTIME")
    return int.from_bytes(systemtime[2:4], "little")


# -- the clock --------------------------------------------------------------------------

def clock_of_locale(locale: str) -> str | None:
    """The clock a POSIX locale name's region prefers (`en_US.UTF-8` gives 12-hour), or
    None when it names no region (`C`, `POSIX`)."""
    base = locale.split(".", 1)[0].split("@", 1)[0]
    language, sep, region = base.partition("_")
    if not sep or not region:
        return None
    return clock_of(language, region)


def clock_of(language: str, region: str) -> str:
    """The clock CLDR prefers for `language` in `region`."""
    region = region.upper()
    own = _cldr.LOCALE_HOURS.get(f"{language.lower()}-{region}")
    if own is not None:
        return own
    return TWELVE if region in _cldr.TWELVE_HOUR_REGIONS else TWENTY_FOUR


def region_of_apple_locale(locale: str) -> tuple[str, str] | None:
    """The language and region of a macOS `AppleLocale`: a `@rg=` override's first two
    letters win (`en_US@rg=gbzzzz` gives GB), else the last _XX part after any script
    tag (`zh-Hans_CN` gives CN). None when it names no region."""
    base, _, extra = locale.partition("@")
    language = base.replace("-", "_").split("_", 1)[0]
    for part in extra.split(";"):
        key, _, value = part.partition("=")
        if key.strip() == "rg" and len(value.strip()) >= 2:
            return language, value.strip()[:2].upper()
    parts = base.replace("-", "_").split("_")
    if len(parts) < 2 or len(parts[-1]) != 2 or not parts[-1].isalpha():
        return None
    return language, parts[-1].upper()


class LocaleClock:
    """The clock the locale files name (Linux). `files` are read in order; the first that
    sets `LC_TIME` or `LANG` wins, `LC_TIME` before `LANG`."""

    def __init__(self, files=None):
        self._files = files
        self._kept = None

    def files(self) -> list:
        """The files read, in order; with no home folder, only the system's."""
        if self._files is not None:
            return list(self._files)
        home = _home()
        own = [] if home is None else [str(home / ".config" / "locale.conf")]
        return [*own, *LOCALE_FILES]

    def marker(self) -> tuple:
        return tuple((path, _file_marker(path)) for path in self.files())

    def read(self) -> Answer:
        marker = self.marker()
        kept = self._kept
        if kept is not None and kept[0] == marker:
            return kept[1]
        answer = self._read([path for path, _ in marker])
        self._kept = (marker, answer)
        return answer

    def _read(self, files) -> Answer:
        for path in files:
            values = _shell_values(path)
            if values is None:
                continue
            for name in ("LC_TIME", "LANG"):
                locale = values.get(name)
                if locale:
                    clock = clock_of_locale(locale)
                    if clock is None:
                        return Answer(TWENTY_FOUR, f"the locale {locale} in {path}, which "
                                      "names no region")
                    return Answer(clock, f"the locale {locale} in {path}")
        return Answer(TWENTY_FOUR, "no locale file sets LC_TIME or LANG", fell_back=True)


def _shell_values(path) -> dict | None:
    """The `NAME=value` lines of a locale file, quotes taken off; None when unreadable."""
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            text = fh.read()
    except OSError:
        return None
    values = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        line = line.removeprefix("export ").strip()
        name, sep, value = line.partition("=")
        if sep:
            values[name.strip()] = value.strip().strip("\"'")
    return values


class MacClock:
    """The clock macOS's global preferences give. `plist` is the file's path (the
    account's own without one); `kept_dir` keeps the answer for the next process. With no
    home folder there is no file to read, and the clock falls back as for a missing one."""

    def __init__(self, plist=None, *, kept_dir=None):
        self._plist = plist
        self.kept_dir = kept_dir
        self._kept = None

    def plist(self) -> str | None:
        """The preferences file's path, or None when no home folder places it."""
        if self._plist is not None:
            return str(self._plist)
        home = _home()
        return None if home is None else str(home.joinpath(*GLOBAL_PREFERENCES))

    def marker(self):
        return _file_marker(self.plist())

    def read(self) -> Answer:
        marker = self.marker()
        kept = self._kept
        if kept is not None and kept[0] == marker:
            return kept[1]
        answer = self._read(marker)
        self._kept = (marker, answer)
        return answer

    def _read(self, marker) -> Answer:
        path = self.plist()
        if path is None:
            return Answer(TWENTY_FOUR, "no home folder, so no preferences file",
                          fell_back=True)
        if marker is None:
            return Answer(TWENTY_FOUR, f"no {path}", fell_back=True)
        key = {"size": marker[0], "mtime_ns": marker[1]}
        kept = _read_kept(self.kept_dir, CLOCK_FILE)
        if (kept is not None and all(kept.get(k) == v for k, v in key.items())
                and kept.get("clock") in (TWELVE, TWENTY_FOUR)):
            forced = kept.get("forced")
            return Answer(kept["clock"], str(kept.get("note", path)),
                          fell_back=bool(kept.get("fell_back")),
                          forced=tuple(forced) if forced else None)
        answer = self._parse(path)
        _write_kept(self.kept_dir, CLOCK_FILE,
                    {**key, "clock": answer.value, "note": answer.note,
                     "fell_back": answer.fell_back,
                     "forced": list(answer.forced) if answer.forced else None})
        return answer

    def _parse(self, path) -> Answer:
        import plistlib

        try:
            with open(path, "rb") as fh:
                prefs = plistlib.load(fh)
        except Exception:  # noqa: BLE001 - an unreadable file falls back
            return Answer(TWENTY_FOUR, f"{path} can't be read", fell_back=True)
        locale = prefs.get("AppleLocale") if isinstance(prefs, dict) else None
        of_locale = None
        if isinstance(locale, str):
            found = region_of_apple_locale(locale)
            if found is not None:
                of_locale = clock_of(*found)
        forced = None
        if prefs.get("AppleICUForce24HourTime") is True:
            forced = TWENTY_FOUR
        elif prefs.get("AppleICUForce12HourTime") is True:
            forced = TWELVE
        if forced is not None:
            disagrees = (forced, of_locale) if of_locale and of_locale != forced else None
            word = "AppleICUForce24HourTime" if forced == TWENTY_FOUR else (
                "AppleICUForce12HourTime")
            return Answer(forced, f"{word} in {path}", forced=disagrees)
        if of_locale is not None:
            return Answer(of_locale, f"the locale {locale} in {path}")
        return Answer(TWENTY_FOUR, f"{path} names no region", fell_back=True)


class WindowsClock:
    """The clock the registry's `sShortTime` gives. `registry` as `WindowsZone`'s, with
    `HKEY_CURRENT_USER`."""

    def __init__(self, registry=None):
        self.registry = registry
        self._key = None
        self._kept = None

    def _reg(self):
        if self.registry is None:
            import winreg

            self.registry = winreg
        return self.registry

    def marker(self):
        reg = self._reg()
        try:
            if self._key is None:
                self._key = reg.OpenKey(reg.HKEY_CURRENT_USER, WINDOWS_CLOCK_KEY)
            return reg.QueryInfoKey(self._key)[2]
        except OSError:
            self._key = None
            return None

    def read(self) -> Answer:
        marker = self.marker()
        kept = self._kept
        if kept is not None and kept[0] == marker:
            return kept[1]
        answer = self._read()
        self._kept = (marker, answer)
        return answer

    def _read(self) -> Answer:
        reg = self._reg()
        pattern = None
        if self._key is not None:
            try:
                pattern = reg.QueryValueEx(self._key, "sShortTime")[0]
            except OSError:
                pattern = None
        if not isinstance(pattern, str) or not pattern:
            return Answer(TWENTY_FOUR, "the registry gives no short time format",
                          fell_back=True)
        where = f"the short time format {pattern!r}"
        if "H" in pattern:
            return Answer(TWENTY_FOUR, where)
        if "h" in pattern:
            return Answer(TWELVE, where)
        return Answer(TWENTY_FOUR, f"{where}, which names no hour", fell_back=True)


# -- the platform's readers -------------------------------------------------------------

def readers():
    """This platform's zone reader and clock reader, each kept per process."""
    if not _readers:
        import sys

        kept_dir = _runtime_kept_dir
        if sys.platform == "win32":
            _readers.extend((WindowsZone(), WindowsClock()))
        elif sys.platform == "darwin":
            _readers.extend((PosixZone(timezone=None, kept_dir=kept_dir),
                             MacClock(kept_dir=kept_dir)))
        else:
            _readers.extend((PosixZone(kept_dir=kept_dir), LocaleClock()))
    return _readers[0], _readers[1]


_readers: list = []


def _runtime_kept_dir():
    """The core's runtime directory, where a slow answer is kept for the next process; None
    when nothing places it as an absolute path (no home folder, and no variable that
    names a root), so nothing is kept in the working directory."""
    from . import paths

    try:
        root = paths.core().runtime_dir()
    except (LookupError, OSError):
        return None
    return root if root.is_absolute() else None


def _home():
    """The account's home folder, or None when nothing places one (a service or a
    container with no home variable and no home of its own)."""
    from . import paths

    try:
        return paths.home()
    except LookupError:
        return None


# -- the kept answers -------------------------------------------------------------------

def _first_line(path) -> str | None:
    if path is None:
        return None
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.readline().strip() or None
    except OSError:
        return None


def _kept_path(kept_dir, name):
    if kept_dir is None:
        return None
    root = kept_dir() if callable(kept_dir) else kept_dir
    return None if root is None else os.path.join(root, name)


def _read_kept(kept_dir, name) -> dict | None:
    try:
        path = _kept_path(kept_dir, name)
        if path is None:
            return None
        import json

        with open(path, encoding="utf-8") as fh:
            kept = json.load(fh)
    except (OSError, ValueError):
        return None
    return kept if isinstance(kept, dict) else None


def _write_kept(kept_dir, name, value: dict) -> None:
    """Keep `value` for the next process. A file that can't be written is no error."""
    try:
        path = _kept_path(kept_dir, name)
        if path is None:
            return
        import json

        from . import files

        os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
        files.atomic_write(path, json.dumps(value, sort_keys=True) + "\n", mode=0o600)
    except OSError:
        pass
