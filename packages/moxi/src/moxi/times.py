"""Every time Moxi shows a person: the zone and clock it is shown in, and its forms.

Two core settings decide them, read and set as module `moxi`:

- `time.zone`: an IANA name (`America/Chicago`, `UTC`), or `machine`, this computer's own;
- `time.clock`: `12-hour`, `24-hour`, or `machine`, this computer's locale's.

`machine` is read from the machine's own settings (`moxi._machine`), not the process's
environment, so a shell, a daemon, a page and a hook show the same time. The one
exception is the `moxi` console script: a `TZ` in its own environment sets that run's zone
(`use_run_zone`). Both are resolved at each call, so a process that runs for days follows
a change of the settings or of the machine's zone or clock.

The forms, each built from one set of fields (year, month, day, weekday, hour, minute,
second) in the zone, with English month and weekday names and ISO dates in both clocks:

    form       24-hour                       12-hour
    clock      19:12, 08:52                  7:12 PM, 8:52 AM, 12:05 AM
    near       19:12 today; Fri Nov 13 09:00 in the next six days; Nov 4 19:12 another
               day this year; 2025-11-04 19:12 another year (the same with 7:12 PM);
               say_today gives today 19:12
    moment     2026-11-08 19:12              2026-11-08 7:12 PM
    day        2026-11-08
    date       Nov 5 this year; 2025-11-05 another year

`near` and `date` take `words`, for a page or a line that words a day: `yesterday 21:34`,
`tomorrow 00:10` and `Wed 23:58` for another day within six days either side (`today`,
`yesterday`, `tomorrow` and `Wed` from `date`), else the form as it is. A caller that
starts a sentence or a heading with one capitalises it itself.

A length of time has its own form, `duration`, which reads no zone or clock: `0m`,
`<1m`, `14m`, `3h 05m` (minutes kept below ten hours), `13h`, `2d 4h` (hours kept below
ten days), `12d`, each cut down to the unit shown.

`clock`, `near` and `moment` take `show_seconds`. `at` is epoch seconds or ISO 8601 text
with a zone (`2026-11-08T14:03:09Z`, or a space for the `T`, with a fraction or an
offset); other text, and a moment outside the years 0001 to 9999 in the zone, comes back
as given. `now` is the same, the time now without one. "Today", "the next six days" and
"this year" are judged in the zone. `time_of_day("17:30")` shows a schedule's time of day
in the clock, and `parse_time_of_day` reads one back as `HH:MM`.

What these print, a command takes back: `read_local` reads a `moment`, `near` or `clock`
text in either clock, ISO 8601 (a zone-less one in `zone()`) and epoch seconds;
`read_day` reads what `day` and `date` print. Both read `yesterday` and `tomorrow` as
`words` prints them; a bare weekday names no one day and is refused. A text with no year reads in now's year,
or the year before when now is in the year's first week and that names a nearer day; a
text with a weekday reads in the year, of now's and the one on either side, where the
date falls on that weekday within half a year of now. A wall time the zone skips reads
as the moment the zone's offset before the gap gives (2:30 in a spring-forward gap is
3:30 after it); one it repeats reads as its first.

`read()` says what is in use and where each came from, for the doctor. A setting that
can't be used (a hand-edited zone the zone database doesn't know, a file that can't be
read) falls back to the machine's and is named in `read().problem`: showing a time never
raises over a setting. `check_config` is the core's `CONFIG_CHECK`, which refuses such a
zone before it is written.

The fields come by one of two routes. With `time.zone = machine`, no run zone and no `TZ`
in the process (not even an empty one, which the C library reads as UTC), from
`time.localtime`, which imports nothing; on POSIX `time.tzset()` runs again whenever the
machine's zone file changes, since the C library loads its zone once.
On Windows, which has no `tzset`, the C library keeps the zone it loaded at the process's
start, so a change, or a zone at the first call whose offsets aren't the loaded one's,
sends the process to the other route for the rest of its life. While that C-library route
remains in use, a moment outside `time.localtime`'s Windows range (usually before 1970 or
after 3000) cannot be shown or read and is not retried through `zoneinfo`. Otherwise the
fields come from `zoneinfo`, in the setting's, the run's or the machine's named zone. This
module imports only `os` and `time` when it loads.
"""

from __future__ import annotations

import os
import time

ZONE_KEY = "time.zone"
CLOCK_KEY = "time.clock"
MACHINE = "machine"
TWELVE = "12-hour"
TWENTY_FOUR = "24-hour"
CLOCKS = (TWELVE, TWENTY_FOUR)
#: Where a zone or clock came from, in `TimeSettings`.
SETTING = "setting"
FALLBACK = "fallback"
RUN = "run"
ZONE_FIX = "give an IANA name such as America/Chicago, or machine"

MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov",
          "Dec")
WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
#: How many days after today `near` shows with their weekday.
WEEK_DAYS = 6
#: How far from now a date typed back with a weekday may fall.
HALF_YEAR_DAYS = 183

# The C library's calls, kept as names so a test can stand in for them.
_localtime = time.localtime
_tzset = getattr(time, "tzset", None)
#: The machine zone's marker the C library last loaded, and whether a Windows process has
#: seen it change (and so reads the machine's zone by name).
_loaded: list = [None, False]
#: The `moxi` console script's run zone, and a `TZ` value it ignored.
_run: dict = {"zone": None, "ignored": None}


class TimeSettings:
    """The zone and clock in use, and where each came from.

    `zone_name` is an IANA name; `clock` `12-hour` or `24-hour`. `zone_source` and
    `clock_source` are `setting`, `machine`, `fallback` (the machine named none, so a
    fixed offset or 24-hour) or, for the zone, `run` (`TZ` in a `moxi` command's
    environment). `zone_note` and `clock_note` say where the machine's answer came from
    (None for a setting). `problem` names a setting that can't be used, None when there is
    none, and `fix` the step that mends it; `ignored_tz` a `TZ` value the run couldn't use; `forced` a macOS clock forced
    against its locale's, as `(forced, locale's)`.
    """

    __slots__ = ("zone_name", "clock", "zone_source", "clock_source", "zone_note",
                 "clock_note", "problem", "fix", "ignored_tz", "forced")

    def __init__(self, zone_name, clock, zone_source, clock_source, *, zone_note=None,
                 clock_note=None, problem=None, fix=None, ignored_tz=None, forced=None):
        self.zone_name = zone_name
        self.clock = clock
        self.zone_source = zone_source
        self.clock_source = clock_source
        self.zone_note = zone_note
        self.clock_note = clock_note
        self.problem = problem
        self.fix = fix
        self.ignored_tz = ignored_tz
        self.forced = forced

    def __repr__(self) -> str:
        return (f"TimeSettings({self.zone_name!r}, {self.clock!r}, "
                f"{self.zone_source!r}, {self.clock_source!r})")


# -- resolving the zone and clock ------------------------------------------------------

class _Shown:
    """One call's zone and clock: `fields(at)`, `tz` (None on the `time.localtime`
    route) and `clock`."""

    __slots__ = ("fields", "tz", "clock")

    def __init__(self, fields, tz, clock):
        self.fields = fields
        self.tz = tz
        self.clock = clock


def _settings() -> tuple:
    """`(zone, clock, problem, fix)` as the core config sets them; `machine` for a key that
    can't be read, and for a zone the zone database doesn't know, with the problem and its
    fix. A bad key elsewhere in the file leaves the two time keys in use."""
    from . import config

    schema = config._core_schema()
    try:
        settings = config.load("moxi", schema)
    except config.ConfigError as exc:
        return _time_keys_alone(config, schema, exc)
    zone, clock = settings[ZONE_KEY], settings[CLOCK_KEY]
    return _zone_known(zone, clock, settings.file)


def _zone_known(zone, clock, file, problem=None, fix=None) -> tuple:
    if zone != MACHINE and not _loads(zone):
        return (MACHINE, clock, f"{ZONE_KEY} = {zone!r} in {file} is not a time zone "
                "the zone database knows", f"moxi config set moxi {ZONE_KEY} <name> "
                f"({ZONE_FIX})")
    return zone, clock, problem, fix


def _time_keys_alone(config, schema, exc) -> tuple:
    """The two time keys of a core config that doesn't load as a whole, each read and
    checked on its own: a key that can't be read is `machine`, with the problem."""
    unread = f"the core config can't be read ({exc})"
    path = config._config_file("moxi")
    try:
        data = config._parsed(path) or {}
    except config.ConfigError:
        return MACHINE, MACHINE, unread, "moxi config moxi check"
    table = data.get("time", {})
    if not isinstance(table, dict):
        return MACHINE, MACHINE, unread, "moxi config moxi check"
    values, problem, fix = {}, None, None
    for key in (ZONE_KEY, CLOCK_KEY):
        name = key.split(".", 1)[1]
        own = {"time": {name: table[name]}} if name in table else {}
        try:
            values[key] = config._settings("moxi", schema, path, own, config._NO_ENV)[key]
        except config.ConfigError as key_exc:
            values[key] = MACHINE
            if problem is None:
                problem = f"the core config can't be read ({key_exc})"
                fix = "moxi config moxi check"
    return _zone_known(values[ZONE_KEY], values[CLOCK_KEY], path, problem, fix)


def _loads(name) -> bool:
    from . import _machine

    return _machine.loads(name)


def _named(name: str) -> _Shown:
    import zoneinfo

    tz = zoneinfo.ZoneInfo(name)
    return _Shown(_zone_fields(tz), tz, None)


def _zone_fields(tz):
    def fields(at):
        from datetime import datetime, timedelta, timezone

        epoch = datetime(1970, 1, 1, tzinfo=timezone.utc)
        moment = (epoch + timedelta(seconds=at)).astimezone(tz)
        return (moment.year, moment.month, moment.day, moment.weekday(), moment.hour,
                moment.minute, moment.second)

    return fields


def _local_fields(at):
    t = _localtime(at)
    return (t.tm_year, t.tm_mon, t.tm_mday, t.tm_wday, t.tm_hour, t.tm_min, t.tm_sec)


def _library_offsets() -> tuple:
    """The zone the C library loaded when `time` did, as `(standard offset east of UTC in
    seconds, whether it has daylight saving)`; only `tzset` changes it."""
    return -time.timezone, bool(time.daylight)


def _machine_route(zone_reader) -> _Shown | None:
    """The `time.localtime` route while the C library holds the machine's zone, else
    None. On POSIX it runs `tzset` first, and again whenever the zone's marker changes.
    Without `tzset` (Windows) the library's zone is the one it loaded at the process's
    start: the first call keeps the marker only when the reader's `offsets()` agree with
    that zone's, and a disagreement then or a changed marker later is final."""
    marker = zone_reader.marker()
    if _tzset is None:
        if _loaded[1]:
            return None
        if _loaded[0] is None:
            if zone_reader.offsets() != _library_offsets():
                _loaded[1] = True
                return None
            _loaded[0] = (marker,)
        elif _loaded[0] != (marker,):
            _loaded[1] = True
            return None
    elif _loaded[0] != (marker,):
        _tzset()
        _loaded[0] = (marker,)
    return _Shown(_local_fields, None, None)


def _resolve() -> _Shown:
    """The zone and clock to show a time in now."""
    from . import _machine

    zone, clock, _, _ = _settings()
    zone_reader, clock_reader = _machine.readers()
    shown = None
    if _run["zone"] is not None:
        shown = _named(_run["zone"])
    elif zone != MACHINE:
        shown = _named(zone)
    elif "TZ" not in os.environ:
        shown = _machine_route(zone_reader)
    if shown is None:
        shown = _named(zone_reader.read().value)
    shown.clock = clock if clock in CLOCKS else clock_reader.read().value
    return shown


def read() -> TimeSettings:
    """The zone and clock in use now, and where each came from."""
    from . import _machine

    zone, clock, problem, fix = _settings()
    zone_reader, clock_reader = _machine.readers()
    zone_note = clock_note = forced = None
    if _run["zone"] is not None:
        zone_name, zone_source = _run["zone"], RUN
    elif zone != MACHINE:
        zone_name, zone_source = zone, SETTING
    else:
        answer = zone_reader.read()
        zone_name, zone_note = answer.value, answer.note
        zone_source = FALLBACK if answer.fell_back else MACHINE
    if clock in CLOCKS:
        clock_source = SETTING
    else:
        answer = clock_reader.read()
        clock, clock_note, forced = answer.value, answer.note, answer.forced
        clock_source = FALLBACK if answer.fell_back else MACHINE
    return TimeSettings(zone_name, clock, zone_source, clock_source, zone_note=zone_note,
                        clock_note=clock_note, problem=problem, fix=fix,
                        ignored_tz=_run["ignored"], forced=forced)


def in_machine_zone() -> bool:
    """Whether times are shown in the machine's own zone: false when the setting or the
    run names another, so a schedule kept in machine time says so."""
    shown = read()
    if shown.zone_source not in (SETTING, RUN):
        return True
    from . import _machine

    return shown.zone_name == _machine.readers()[0].read().value


def zone():
    """The zone to cut days in and read zone-less input in: a `tzinfo`, or None for the
    machine's own, through `time.localtime`."""
    return _resolve().tz


def use_run_zone(value) -> None:
    """Set this run's zone from the `moxi` console script's `TZ`: a value `zoneinfo`
    loads, a leading `:` taken off. An empty value is none; one that doesn't load is
    ignored, and `read().ignored_tz` names it. It wins over the setting and the machine
    for the rest of the run."""
    _run["zone"] = _run["ignored"] = None
    if not value:
        return
    name = value[1:] if value.startswith(":") else value
    if _loads(name):
        _run["zone"] = name
    else:
        _run["ignored"] = value


def check_config(text: str) -> None:
    """The core's `CONFIG_CHECK`: refuses a `time.zone` the zone database doesn't know."""
    from . import config

    settings = config.check_text("moxi", config._core_schema(), text)
    zone = settings[ZONE_KEY]
    if zone != MACHINE and not _loads(zone):
        raise config.ConfigError(None, ZONE_KEY, f"{zone!r} is not a time zone the zone "
                                 "database knows", ZONE_FIX)


# -- the forms --------------------------------------------------------------------------

#: The one shape `at` takes as text, in both formatters (ui's `times.ts` holds the same
#: pattern): ISO 8601 with a zone, its date, `T` or a space, hours and minutes, seconds
#: with a fraction if any, and `Z` or an offset. Any other text comes back as given.
_ISO = (r"(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})(?::(\d{2})(?:[.,](\d+))?)?"
        r"(Z|[+-]\d{2}(?::?\d{2}(?::?\d{2}(?:\.\d+)?)?)?)")
_iso: list = []

#: The years a moment is shown in, in the zone it is shown in: `YYYY` ones.
_YEARS = range(1, 10000)


def _epoch(at) -> float | None:
    """`at` as epoch seconds, or None when it is neither a number nor ISO 8601 text with
    a zone in `_ISO`'s shape, naming a real day of a year `_YEARS` holds and a real time
    of day (`00:00` to `23:59:59`), with an offset under a day."""
    if isinstance(at, bool):
        return None
    if isinstance(at, (int, float)):
        return float(at)
    if not isinstance(at, str):
        return None
    if not _iso:
        import re

        _iso.append(re.compile(_ISO, re.ASCII))
    found = _iso[0].fullmatch(at.strip())
    if found is None:
        return None
    year, month, day_of_month, hour, minute, second, fraction, zone = found.groups()
    year, month, day_of_month = int(year), int(month), int(day_of_month)
    hour, minute, second = int(hour), int(minute), int(second or 0)
    if (year not in _YEARS or not _valid(year, month, day_of_month) or hour > 23
            or minute > 59 or second > 59):
        return None
    offset = 0.0
    if zone != "Z":
        digits = zone[1:].replace(":", "")
        minutes, rest = int(digits[2:4] or 0), float(digits[4:] or 0)
        if minutes > 59 or rest >= 60:
            return None
        offset = int(digits[:2]) * 3600 + minutes * 60 + rest
        if offset >= 86400:
            return None
        if zone[0] == "-":
            offset = -offset
    return (_ordinal(year, month, day_of_month) * 86400 + hour * 3600 + minute * 60 + second
            + float(f"0.{fraction or 0}") - offset)


def _fields_at(shown, at):
    """`at`'s fields in the zone, or None when `at` doesn't read or its year there is
    outside `_YEARS` (the C library's route gives a year 0 or 10000 where `datetime`
    refuses one)."""
    seconds = _epoch(at)
    if seconds is None:
        return None
    try:
        f = shown.fields(seconds)
    except (OverflowError, OSError, ValueError):
        return None
    return f if f[0] in _YEARS else None


def _now_fields(shown, now):
    found = _fields_at(shown, time.time() if now is None else now)
    return found if found is not None else shown.fields(time.time())


def _clock_text(f, clock, *, show_seconds=False) -> str:
    hour, minute, second = f[4], f[5], f[6]
    tail = f":{second:02d}" if show_seconds else ""
    if clock == TWELVE:
        return f"{hour % 12 or 12}:{minute:02d}{tail} {'AM' if hour < 12 else 'PM'}"
    return f"{hour:02d}:{minute:02d}{tail}"


def _iso_day(f) -> str:
    return f"{f[0]:04d}-{f[1]:02d}-{f[2]:02d}"


def _ordinal(year, month, day) -> int:
    """Days from 1970-01-01 to the date (proleptic Gregorian)."""
    year -= month <= 2
    era = year // 400
    yoe = year - era * 400
    doy = (153 * (month + (-3 if month > 2 else 9)) + 2) // 5 + day - 1
    doe = yoe * 365 + yoe // 4 - yoe // 100 + doy
    return era * 146097 + doe - 719468


def clock(at, *, show_seconds=False) -> str:
    """`at`'s time of day: `19:12` or `7:12 PM`."""
    shown = _resolve()
    f = _fields_at(shown, at)
    return str(at) if f is None else _clock_text(f, shown.clock, show_seconds=show_seconds)


#: The day words `words` gives a day one before or after today.
_NEXT_DAYS = {-1: "yesterday", 1: "tomorrow"}


def _day_word(ahead, weekday) -> str | None:
    """`words`' word for a day `ahead` days after today (before it when negative), or
    None beyond six days either side."""
    if ahead in _NEXT_DAYS:
        return _NEXT_DAYS[ahead]
    if abs(ahead) <= WEEK_DAYS:
        return WEEKDAYS[weekday]
    return None


def _near_text(f, now_f, clock_name, *, show_seconds=False, say_today=False,
               words=False) -> str:
    text = _clock_text(f, clock_name, show_seconds=show_seconds)
    ahead = _ordinal(*f[:3]) - _ordinal(*now_f[:3])
    if ahead == 0:
        return f"today {text}" if say_today else text
    word = _day_word(ahead, f[3]) if words else None
    if word is not None:
        return f"{word} {text}"
    if 1 <= ahead <= WEEK_DAYS:
        return f"{WEEKDAYS[f[3]]} {MONTHS[f[1] - 1]} {f[2]} {text}"
    if f[0] == now_f[0]:
        return f"{MONTHS[f[1] - 1]} {f[2]} {text}"
    return f"{_iso_day(f)} {text}"


def near(at, *, now=None, show_seconds=False, say_today=False, words=False) -> str:
    """`at` for a time that may be today or not: its time of day today (`today 19:12`
    with `say_today`), with its weekday and date in the next six days, with its date
    another day this year, with its whole date in another year. With `words`, a day
    before or after today is `yesterday 21:34` or `tomorrow 00:10`, and another day
    within six days either side `Wed 23:58`."""
    shown = _resolve()
    f = _fields_at(shown, at)
    if f is None:
        return str(at)
    return _near_text(f, _now_fields(shown, now), shown.clock, show_seconds=show_seconds,
                      say_today=say_today, words=words)


def moment(at, *, show_seconds=False) -> str:
    """`at` in full: `2026-11-08 19:12` or `2026-11-08 7:12 PM`."""
    shown = _resolve()
    f = _fields_at(shown, at)
    if f is None:
        return str(at)
    return f"{_iso_day(f)} {_clock_text(f, shown.clock, show_seconds=show_seconds)}"


def day(at) -> str:
    """`at`'s day in the zone: `2026-11-08`."""
    f = _fields_at(_resolve(), at)
    return str(at) if f is None else _iso_day(f)


def _day_parts(text):
    """A `YYYY-MM-DD` day's year, month and day, or None."""
    if not isinstance(text, str) or len(text) != 10 or text[4] != "-" or text[7] != "-":
        return None
    digits = text[:4] + text[5:7] + text[8:]
    if not (digits.isascii() and digits.isdigit()):
        return None
    parts = int(text[:4]), int(text[5:7]), int(text[8:])
    return parts if _valid(*parts) else None


def _valid(year, month, day_of_month) -> bool:
    if not 1 <= month <= 12 or day_of_month < 1:
        return False
    following = _ordinal(year + (month == 12), month % 12 + 1, 1)
    return day_of_month <= following - _ordinal(year, month, 1)


def date(at, *, now=None, words=False) -> str:
    """A day with no time: `Nov 5` this year, `2025-11-05` another. `at` is a moment or
    a `YYYY-MM-DD` day. With `words`, today is `today`, the days either side `yesterday`
    and `tomorrow`, and another day within six days either side its weekday, `Wed`."""
    shown = _resolve()
    parts = _day_parts(at)
    if parts is None:
        f = _fields_at(shown, at)
        if f is None:
            return str(at)
        parts = f[:3]
    now_f = _now_fields(shown, now)
    if words:
        ordinal = _ordinal(*parts)
        ahead = ordinal - _ordinal(*now_f[:3])
        word = "today" if ahead == 0 else _day_word(ahead, (ordinal + 3) % 7)
        if word is not None:
            return word
    if parts[0] == now_f[0]:
        return f"{MONTHS[parts[1] - 1]} {parts[2]}"
    return f"{parts[0]:04d}-{parts[1]:02d}-{parts[2]:02d}"


def _hhmm(text):
    """A 24-hour `H:MM` or `HH:MM` text's hour and minute, or None."""
    if not isinstance(text, str):
        return None
    hour, sep, minute = text.strip().partition(":")
    if not sep or not hour.isdigit() or not minute.isdigit() or len(minute) != 2 \
            or not 1 <= len(hour) <= 2:
        return None
    hour, minute = int(hour), int(minute)
    return (hour, minute) if hour < 24 and minute < 60 else None


def time_of_day(text) -> str:
    """A schedule's `HH:MM` in the clock: `5:30 PM` or `17:30`. Text that isn't one
    comes back as given."""
    found = _hhmm(text)
    if found is None:
        return str(text)
    return _clock_text((0, 0, 0, 0, found[0], found[1], 0), _resolve().clock)


def parse_time_of_day(text) -> str:
    """`5:30 PM`, `5:30pm` or `17:30` as `17:30`. Raises `ValueError` otherwise."""
    hour, minute, second = _read_clock(text)
    if second is not None:
        raise ValueError(f"{text!r} has seconds; give a time of day such as 5:30 PM or "
                         "17:30")
    return f"{hour:02d}:{minute:02d}"


def _read_clock(text):
    """A clock text's hour, minute and second (None when it gives none), in either
    clock. Raises `ValueError`."""
    import re

    found = re.fullmatch(_CLOCK, text.strip(), re.IGNORECASE) if isinstance(text, str) \
        else None
    if found is None:
        raise ValueError(f"{text!r} is not a time of day; give one such as 5:30 PM or "
                         "17:30")
    return _clock_parts(found, text)


_CLOCK = r"(?P<h>\d{1,2}):(?P<mi>\d{2})(?::(?P<s>\d{2}))?(?:\s*(?P<ap>[ap]m))?"


def _clock_parts(found, text):
    hour, minute = int(found["h"]), int(found["mi"])
    second = None if found["s"] is None else int(found["s"])
    half = found["ap"]
    if half is not None:
        if not 1 <= hour <= 12:
            raise ValueError(f"{text!r}: a 12-hour time's hour is 1 to 12")
        hour = hour % 12 + (12 if half.lower() == "pm" else 0)
    if hour > 23 or minute > 59 or (second is not None and second > 59):
        raise ValueError(f"{text!r} is not a time of day")
    return hour, minute, second


def duration(length_s=None, *, start=None, end=None) -> str:
    """A length of time: `length_s` seconds, or from moment `start` to moment `end`
    (each as `at` takes it), cut down, never rounded up, to the unit shown. `0m` for zero
    or less; `<1m` under a minute; `14m` under an hour; `3h 05m`, or `3h` on an exact
    hour, under ten hours; `13h` under a day; `2d 4h`, or `2d` on an exact day, under ten
    days; `12d` beyond. A length that is no number (NaN, or infinite) is `0m`. It reads
    no zone or clock. A length that isn't an int or a float, or a moment that doesn't
    parse, comes back as given."""
    if length_s is None:
        first, last = _epoch(start), _epoch(end)
        if first is None:
            return str(start)
        if last is None:
            return str(end)
        length_s = last - first
    elif isinstance(length_s, bool) or not isinstance(length_s, (int, float)):
        return str(length_s)
    if length_s != length_s or abs(length_s) == float("inf") or length_s <= 0:
        return "0m"
    minutes = int(length_s // 60)
    if minutes < 1:
        return "<1m"
    if minutes < 60:
        return f"{minutes}m"
    hours, minutes = divmod(minutes, 60)
    if hours < 10:
        return f"{hours}h {minutes:02d}m" if minutes else f"{hours}h"
    if hours < 24:
        return f"{hours}h"
    days, hours = divmod(hours, 24)
    if days < 10:
        return f"{days}d {hours}h" if hours else f"{days}d"
    return f"{days}d"


# -- what is typed back -----------------------------------------------------------------

_MONTH = {name.lower(): number for number, name in enumerate(MONTHS, 1)}
_WEEKDAY = {name.lower(): number for number, name in enumerate(WEEKDAYS)}
_EXAMPLE = "give one such as 2026-11-08 7:12 PM or 2026-11-08 19:12"


def _civil(year, month, day_of_month, hour, minute, second) -> int:
    return _ordinal(year, month, day_of_month) * 86400 + hour * 3600 + minute * 60 + second


def _wall_epoch(shown, year, month, day_of_month, hour, minute, second) -> float:
    """The epoch seconds of a wall time in the zone: the first of a repeated wall time,
    and for one the zone skips, the moment the offset before the gap gives."""
    wall = _civil(year, month, day_of_month, hour, minute, second)

    def offset(at):
        """The zone's offset at `at`, or None past the years `datetime` holds (a probe a
        day either side of 0001-01-01 or 9999-12-31)."""
        try:
            f = shown.fields(at)
        except (OverflowError, OSError, ValueError):
            return None
        return _civil(f[0], f[1], f[2], f[4], f[5], f[6]) - at

    offsets = []
    for probe in (wall - 86400, wall, wall + 86400):
        found = offset(probe)
        if found is not None and found not in offsets:
            offsets.append(found)
    hits = sorted(wall - found for found in offsets if offset(wall - found) == found)
    if hits:
        return float(hits[0])
    before = offset(wall - 86400)
    if before is None:
        raise ValueError(f"{year:04d}-{month:02d}-{day_of_month:02d} is outside the years "
                         "0001 to 9999 in this zone")
    return float(wall - before)


def _now_of(shown, now):
    seconds = None if now is None else _epoch(now)
    return shown.fields(time.time() if seconds is None else seconds)


def _year_of(now_f, month, day_of_month, weekday, text) -> int:
    """The year a date with no year names: with a weekday, the one of now's year and the
    years on either side where the date falls on it within half a year of now; without,
    now's year, or the year before when now is in the year's first week and that names a
    nearer day."""
    now_day = _ordinal(*now_f[:3])
    year = now_f[0]
    if weekday is not None:
        years = [y for y in (year - 1, year, year + 1)
                 if _valid(y, month, day_of_month)
                 and (_ordinal(y, month, day_of_month) + 3) % 7 == weekday
                 and abs(_ordinal(y, month, day_of_month) - now_day) <= HALF_YEAR_DAYS]
        if not years:
            raise ValueError(f"{text!r}: {MONTHS[month - 1]} {day_of_month} is not a "
                             f"{WEEKDAYS[weekday]} near now; {_EXAMPLE}")
    else:
        years = [y for y in (year, year - 1) if _valid(y, month, day_of_month)]
        if now_day - _ordinal(year, 1, 1) >= 7:
            years = years[:1] if years and years[0] == year else []
        if not years:
            raise ValueError(f"{text!r} is not a date; {_EXAMPLE}")
    return min(years, key=lambda y: abs(_ordinal(y, month, day_of_month) - now_day))


def read_local(text, *, now=None) -> float:
    """A moment typed back, as epoch seconds. It reads what `moment`, `near` and `clock`
    print, in either clock, with or without seconds, `AM` or `PM` in any case; ISO 8601
    (one with no zone in `zone()`); and epoch seconds. A weekday with no date names no one
    moment and is refused. Raises `ValueError`."""
    import re

    if not isinstance(text, str) or not text.strip():
        raise ValueError(f"{text!r} is not a time; {_EXAMPLE}")
    plain = " ".join(text.split())
    shown = _resolve()
    flags = re.IGNORECASE
    found = re.fullmatch(rf"(?P<yr>\d{{4}})-(?P<mon>\d{{2}})-(?P<dd>\d{{2}}) {_CLOCK}", plain,
                         flags)
    if found is not None:
        year, month, day_of_month = int(found["yr"]), int(found["mon"]), int(found["dd"])
        if not _valid(year, month, day_of_month):
            raise ValueError(f"{text!r} is not a date; {_EXAMPLE}")
        return _wall_epoch(shown, year, month, day_of_month, *_seconds_of(found, text))
    found = re.fullmatch(rf"(?:(?P<wd>[a-z]{{3}}) )?(?P<mon>[a-z]{{3}}) (?P<dd>\d{{1,2}}) "
                         rf"{_CLOCK}", plain, flags)
    if found is not None and found["mon"].lower() in _MONTH and (
            found["wd"] is None or found["wd"].lower() in _WEEKDAY):
        month, day_of_month = _MONTH[found["mon"].lower()], int(found["dd"])
        weekday = None if found["wd"] is None else _WEEKDAY[found["wd"].lower()]
        year = _year_of(_now_of(shown, now), month, day_of_month, weekday, text)
        return _wall_epoch(shown, year, month, day_of_month, *_seconds_of(found, text))
    found = re.fullmatch(rf"(?:(?P<rel>today|yesterday|tomorrow) )?{_CLOCK}", plain, flags)
    if found is not None:
        day_of = _day_after(_now_of(shown, now), _AHEAD[(found["rel"] or "today").lower()])
        return _wall_epoch(shown, *day_of, *_seconds_of(found, text))
    found = re.fullmatch(rf"(?P<wd>[a-z]{{3}}) {_CLOCK}", plain, flags)
    if found is not None and found["wd"].lower() in _WEEKDAY:
        raise ValueError(f"{text!r} names a weekday with no date; give the date, such as "
                         "2026-11-08 7:12 PM")
    if plain.lower() in _AHEAD:
        raise ValueError(f"{text!r} names a day with no time; {_EXAMPLE}")
    if re.fullmatch(r"\d+(?:\.\d+)?", plain):
        return float(plain)
    return _iso_epoch(shown, text.strip())


#: The days `today`, `yesterday` and `tomorrow` name, as days after today.
_AHEAD = {"today": 0, "yesterday": -1, "tomorrow": 1}


def _day_after(now_f, ahead) -> tuple:
    """The year, month and day `ahead` days after now's day in the zone."""
    from datetime import date as civil_date

    found = civil_date.fromordinal(civil_date(*now_f[:3]).toordinal() + ahead)
    return found.year, found.month, found.day


def _seconds_of(found, text) -> tuple:
    hour, minute, second = _clock_parts(found, text)
    return hour, minute, second or 0


def _iso_epoch(shown, text) -> float:
    from datetime import datetime

    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        raise ValueError(f"{text!r} is not a time; {_EXAMPLE}") from None
    if moment.tzinfo is not None:
        return moment.timestamp()
    return _wall_epoch(shown, moment.year, moment.month, moment.day, moment.hour,
                       moment.minute, moment.second) + moment.microsecond / 1e6


def read_day(text, *, now=None) -> str:
    """A day typed back, as `YYYY-MM-DD`: what `day` and `date` print (`2026-11-08`,
    `Nov 5` in a year near now, `2025-11-05`), and `today`, `yesterday` and `tomorrow`
    in any case. A weekday names no one day and is refused. Raises `ValueError`."""
    import re

    plain = " ".join(text.split()) if isinstance(text, str) else ""
    if _day_parts(plain) is not None:
        return plain
    if plain.lower() in _AHEAD:
        found = _day_after(_now_of(_resolve(), now), _AHEAD[plain.lower()])
        return f"{found[0]:04d}-{found[1]:02d}-{found[2]:02d}"
    if plain.lower() in _WEEKDAY:
        raise ValueError(f"{text!r} names a weekday with no date; give the date, such as "
                         "2026-11-08 or Nov 5")
    found = re.fullmatch(r"(?P<mon>[a-z]{3}) (?P<dd>\d{1,2})", plain, re.IGNORECASE)
    if found is not None and found["mon"].lower() in _MONTH:
        month, day_of_month = _MONTH[found["mon"].lower()], int(found["dd"])
        year = _year_of(_now_of(_resolve(), now), month, day_of_month, None, text)
        return f"{year:04d}-{month:02d}-{day_of_month:02d}"
    raise ValueError(f"{text!r} is not a day; give one such as 2026-11-08, Nov 5 or today")
