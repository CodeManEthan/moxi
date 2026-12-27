"""usage's config, read through `moxi.config` at each use.

The schema is `settings.toml` in this package; the file it governs is
`CONFIG/usage/config.toml`. Most keys are plain values the schema checks whole. The one it
cannot check whole is `model`, the `[[model]]` override rows over the model table: the
schema knows only that it is a list. `overrides(settings)` reads those rows and refuses a
bad one with `moxi.config.ConfigError`, and `check(text)` (the announcement's
`CONFIG_CHECK`) runs the schema and that reader over a config text, so `moxi config set`
never writes a file this module would then refuse.

A `[[model]]` row:

    id       the model id, or with match = "prefix" the start of the ids it covers
    match    "exact" (the default) or "prefix"; a prefix must carry a digit, so it never
             covers every future model
    input, output, cache_read, cache_write_5m, cache_write_1h
             prices in dollars per million tokens
    window, max_output
             token counts
    tiers    {name = {input = .., output = .., ..., above_tokens = .., service_tier = ..,
             speed = ..}}
    provider the provider whose default cache multipliers fill a cache price the row
             leaves out
    from, to a price period, matched on each request's own time: `from` inclusive, `to`
             exclusive; a date (UTC midnight) or a date and time; either may be left out
    note     text shown beside the row

A row must give at least one fact. A row that gives any price or tier replaces every price
and tier the table has for the model, so such a row must give `input` and `output` too; a
row that gives only `window`, `max_output` or `provider` changes only those.

The other keys the schema checks only as lists are `usage_account`, checked by
`accounts.configured`. Once the core accounts list has a row of the harness, such a row
adds only the account id and optional plan; its harness defaults to Claude. Before then,
the row also gives the display name, harness and home. `claude.archive_roots`, more Claude Code
trees for the token index to read: each a `[[claude.archive_roots]]` row with `path`, a
directory holding a `projects/` tree, and `id`, which names its lane (`archive:<id>`).
`archive_roots(settings)` reads them in config order; and `notice`, the limit notices the
timer reads. `notices(settings)` checks and fills those rows. `check` runs every reader.

`bounds(settings)`, which `check` runs first, refuses the whole-number values that would
destroy state or switch a feature off without a word: the day and minute keys below 1,
`limits.codex_pull_after_s`, `limits.muse_pull_after_s`,
`limits.antigravity_pull_after_s` and `limits.max_age_s` below 0,
`limits.claude_pull_after_s` below 60, a
`ceiling.warn_tokens` at or above a set `ceiling.hard_tokens`, and a
`marks.safety_limit_percent` outside 0 to 80 (`checked_safety_limit`).

The worker ceiling's roots must be absolute paths and each `ceiling.allow_commands` entry
a list of words; `moxi_usage.ceiling.rules_of` reads them, and `check` runs it too.
"""

from __future__ import annotations

import datetime
import math
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from moxi.config import ConfigError, Schema, Settings, check_text, load

MODULE = "usage"
SCHEMA_RESOURCE = "settings.toml"
KEY = "model"
NOTICE_KEY = "notice"
USAGE_ACCOUNT_KEY = "usage_account"

MARK_TEXT = "{harness} {window} usage is at {percent}% (resets {reset})."
RESET_TEXT = "{harness} {window} window has reset."
MARK_COPY_TEXT = MARK_TEXT + " Told {told}."
RESET_COPY_TEXT = RESET_TEXT + " Told {told}."
UNSCHEDULED_RESET = "unscheduled-reset"
UNSCHEDULED_RESET_TEXT = ("{harness} {account} {window} window reset early at {seen}, "
                          "from {percent}% used.")
UNSCHEDULED_RESET_COPY_TEXT = UNSCHEDULED_RESET_TEXT + " Told {told}."

PRICE_FIELDS = ("input", "output", "cache_read", "cache_write_5m", "cache_write_1h")
LIMIT_FIELDS = ("window", "max_output")
_TIER_FIELDS = frozenset({*PRICE_FIELDS, "above_tokens", "service_tier", "speed"})
_ROW_FIELDS = frozenset({"id", "match", "provider", "tiers", "from", "to", "note",
                         *PRICE_FIELDS, *LIMIT_FIELDS})
_DIGIT = re.compile(r"\d")

_schema: Schema | None = None


def schema() -> Schema:
    """The module's schema, parsed once per process."""
    global _schema
    if _schema is None:
        _schema = Schema.from_resource(__package__, SCHEMA_RESOURCE)
    return _schema


def current(env: Mapping[str, str] | None = None) -> Settings:
    """The settings now. Raises `moxi.config.ConfigError` on a file that cannot be read."""
    return load(MODULE, schema(), env=env)


@dataclass(frozen=True, slots=True)
class Override:
    """One `[[model]]` row, checked. `start` and `end` are epoch seconds, or None for an
    open end; `prices` holds only the prices the row gives."""

    id: str
    match: str = "exact"
    prices: Mapping[str, float] = field(default_factory=dict)
    limits: Mapping[str, int] = field(default_factory=dict)
    tiers: Mapping[str, Mapping[str, Any]] | None = None
    provider: str | None = None
    start: float | None = None
    end: float | None = None
    note: str | None = None
    #: The row's place in the file, from 1.
    number: int = 0

    @property
    def dated(self) -> bool:
        return self.start is not None or self.end is not None

    def covers(self, at: float) -> bool:
        """True when `at` (epoch seconds) falls in the row's period, or it has none."""
        return ((self.start is None or at >= self.start)
                and (self.end is None or at < self.end))

    def as_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"id": self.id, "match": self.match, **self.prices,
                               **self.limits}
        if self.tiers is not None:
            out["tiers"] = {name: dict(tier) for name, tier in self.tiers.items()}
        if self.provider is not None:
            out["provider"] = self.provider
        for name, bound in (("from", self.start), ("to", self.end)):
            if bound is not None:
                out[name] = _iso(bound)
        if self.note is not None:
            out["note"] = self.note
        return out


def overrides(settings: Settings, *, file: Any = None) -> list[Override]:
    """The `[[model]]` rows of `settings`, checked. Raises `ConfigError` naming the row."""
    rows = settings[KEY]
    where = file if file is not None else settings.file
    return [_override(row, n, where) for n, row in enumerate(rows, start=1)]


def check(text: str) -> None:
    """The announcement's `CONFIG_CHECK`: the whole of usage's config reader over a
    config text alone. Raises `ConfigError` when usage would refuse the text."""
    settings = check_text(MODULE, schema(), text)
    bounds(settings)
    overrides(settings)
    archive_roots(settings)
    from .accounts import configured

    configured(settings)
    notices(settings)
    from .ceiling import rules_of

    rules_of(settings)


# --- notices --------------------------------------------------------------------------

_NOTICE_FIELDS = frozenset({"harness", "window", "kind", "percent", "max_age_s",
                            "to", "tell_live_agents", "tell_directors", "tell_queue_owner",
                            "interrupt", "expires", "text", "copy_to", "copy_text",
                            "usage_account"})
_DURATION = re.compile(r"^(?:[1-9]\d*[smhd]|never)$", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class Notice:
    """One checked `[[notice]]` row, with its optional fields filled."""

    harness: str
    window: str
    kind: str
    percent: float | None = None
    max_age_s: int | None = None
    to: tuple[str, ...] = ()
    tell_live_agents: bool = False
    tell_directors: bool = False
    tell_queue_owner: bool = False
    interrupt: bool = False
    expires: str | None = None
    text: str = ""
    copy_to: tuple[str, ...] = ()
    copy_text: str = ""
    number: int = 0
    usage_account: str | None = None

    @property
    def identity(self) -> tuple[str, str, str, float | None, str | None]:
        """The fields that make a configured row unique."""
        return self.harness, self.window, self.kind, self.percent, self.usage_account


def notices(settings: Settings, *, file: Any = None) -> list[Notice]:
    """The checked `[[notice]]` rows, in config order, with their defaults filled.

    A row must name a window its harness's reader can give, at least one first-message
    recipient, and a unique `(harness, window, kind, percent, usage_account)` identity.
    An `unscheduled-reset` row tells each reset ahead of schedule of its window, of its
    `usage_account` or, without one, of every account of the harness.
    """
    where = file if file is not None else settings.file
    out: list[Notice] = []
    seen: set[tuple[str, str, str, float | None, str | None]] = set()
    for n, row in enumerate(settings[NOTICE_KEY], start=1):
        notice = _notice(row, n, where)
        if notice.identity in seen:
            raise _notice_refusal(where, n, "repeats another row's harness, window, kind, "
                                  "percent and usage account", "give every notice a "
                                  "different window, kind, percent or usage account")
        seen.add(notice.identity)
        out.append(notice)
    return out


def _notice_refusal(where: Any, n: int, problem: str, fix: str) -> ConfigError:
    return ConfigError(where, NOTICE_KEY, f"row {n} {problem}", fix)


def _notice(row: Any, n: int, where: Any) -> Notice:
    from .limits import check_rule

    if not isinstance(row, dict):
        raise _notice_refusal(where, n, "is not a table",
                              "write each row as a [[notice]] table")
    unknown = sorted(set(row) - _NOTICE_FIELDS)
    if unknown:
        raise _notice_refusal(where, n, f"has unknown keys: {', '.join(unknown)}",
                              f"use only {', '.join(sorted(_NOTICE_FIELDS))}")
    harness = _notice_text(row.get("harness"), "harness", n, where)
    window = _notice_text(row.get("window"), "window", n, where)
    kind = row.get("kind")
    if kind not in ("mark", "reset", UNSCHEDULED_RESET):
        raise _notice_refusal(where, n, f"has kind {kind!r}",
                              f'set kind to "mark", "reset" or "{UNSCHEDULED_RESET}"')
    usage_account = None
    if "usage_account" in row:
        if kind != UNSCHEDULED_RESET:
            raise _notice_refusal(where, n, f"is {_a(kind)} row with usage_account",
                                  "remove usage_account, which only an "
                                  f"{UNSCHEDULED_RESET} row takes")
        usage_account = _notice_text(row["usage_account"], "usage_account", n, where)
    percent = row.get("percent")
    if kind != "mark":
        if "percent" in row:
            raise _notice_refusal(where, n, f"is {_a(kind)} row with percent",
                                  f"remove percent from {_a(kind)} row")
        parsed_percent = None
    else:
        if (isinstance(percent, bool) or not isinstance(percent, (int, float))
                or not math.isfinite(percent) or not 0 <= percent <= 100):
            raise _notice_refusal(where, n, f"has percent {percent!r}",
                                  "set percent to a number from 0 to 100")
        parsed_percent = float(percent)
    problems = check_rule(harness, {"marks": [{"window": window,
                                                "percent": parsed_percent or 0}]})
    if problems:
        raise _notice_refusal(where, n, f"cannot use its window: {'; '.join(problems)}",
                              "give a window the harness's reader can read")
    max_age_s = row.get("max_age_s")
    if (max_age_s is not None
            and (isinstance(max_age_s, bool) or not isinstance(max_age_s, int)
                 or max_age_s < 0)):
        raise _notice_refusal(where, n, f"has max_age_s {max_age_s!r}",
                              "set max_age_s to a whole number of seconds, 0 or more")
    to = _notice_names(row.get("to", []), "to", n, where)
    copy_to = _notice_names(row.get("copy_to", []), "copy_to", n, where)
    live = _notice_bool(row.get("tell_live_agents", False), "tell_live_agents", n, where)
    directors = _notice_bool(row.get("tell_directors", False), "tell_directors", n, where)
    owner = _notice_bool(row.get("tell_queue_owner", False), "tell_queue_owner", n, where)
    interrupt = _notice_bool(row.get("interrupt", False), "interrupt", n, where)
    if not to and not live and not directors and not owner:
        raise _notice_refusal(where, n, "names no recipient",
                              "give to, tell_live_agents, tell_directors or "
                              "tell_queue_owner")
    expires = row.get("expires")
    if expires is not None and (not isinstance(expires, str)
                                or not _DURATION.fullmatch(expires.strip())):
        raise _notice_refusal(where, n, f"has expires {expires!r}",
                              "set expires to a whole number with s, m, h or d, or never")
    default_text, default_copy = {
        "mark": (MARK_TEXT, MARK_COPY_TEXT), "reset": (RESET_TEXT, RESET_COPY_TEXT),
        UNSCHEDULED_RESET: (UNSCHEDULED_RESET_TEXT, UNSCHEDULED_RESET_COPY_TEXT)}[kind]
    text = _notice_text(row.get("text", default_text), "text", n, where)
    copy_text = _notice_text(row.get("copy_text", default_copy), "copy_text", n, where)
    return Notice(harness=harness, window=window, kind=kind, percent=parsed_percent,
                  max_age_s=max_age_s, to=to, tell_live_agents=live,
                  tell_directors=directors, tell_queue_owner=owner,
                  interrupt=interrupt, expires=expires,
                  text=text, copy_to=copy_to, copy_text=copy_text, number=n,
                  usage_account=usage_account)


def _a(word: str) -> str:
    """``word`` after its article: `a reset`, `an unscheduled-reset`."""
    return f"{'an' if word[:1] in 'aeiou' else 'a'} {word}"


def _notice_text(value: Any, name: str, n: int, where: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise _notice_refusal(where, n, f"has no {name}", f"give {name} as text")
    return value.strip()


def _notice_names(value: Any, name: str, n: int, where: Any) -> tuple[str, ...]:
    if not isinstance(value, list) or any(not isinstance(item, str) or not item.strip()
                                          for item in value):
        raise _notice_refusal(where, n, f"has {name} that is not a list of names",
                              f"set {name} to a list of non-empty names")
    return tuple(item.strip() for item in value)


def _notice_bool(value: Any, name: str, n: int, where: Any) -> bool:
    if not isinstance(value, bool):
        raise _notice_refusal(where, n, f"has {name} {value!r}",
                              f"set {name} to true or false")
    return value


# --- bounds ---------------------------------------------------------------------------

#: Whole-number keys with their least value and why a smaller one is refused.
MINIMA: Mapping[str, tuple[int, str]] = {
    "limits.history_days": (1, "0 would delete every limits reading on the next prune, "
                            "and the readings cannot be rebuilt"),
    "points.history_days": (1, "0 would delete every ended job observation on the next "
                            "prune, and the observation cannot be rebuilt whole"),
    "points.burn_hours": (1, "0 hours cannot measure a burn rate"),
    "limits.projection_minutes": (1, "0 would turn the burn-rate projection off"),
    "limits.claude_pull_after_s": (60, "each read starts Claude Code, so wait at least "
                                  "a minute before starting it again"),
    "limits.codex_pull_after_s": (0, "a reading cannot be stale before it is taken"),
    "limits.grok_pull_after_s": (900, "each read starts Grok's whole dashboard, so it runs "
                                 "at most every 15 minutes"),
    "limits.max_age_s": (0, "a reading's age is never below 0"),
    "limits.muse_pull_after_s": (0, "a reading cannot be stale before it is taken"),
    "limits.antigravity_pull_after_s": (0, "a reading cannot be stale before it is taken"),
    "marks.max_age_days": (1, "0 would delete live sessions' fired marks, so they would be "
                           "said again"),
    "ceiling.max_age_days": (1, "0 would sweep every agent's ceiling markers, latched "
                             "ones included"),
}


def bounds(settings: Settings, *, file: Any = None) -> None:
    """Refuse a value the schema takes but that would destroy state or switch a feature
    off without saying so: a key of `MINIMA` below its least value, a safety limit outside
    0 to `SAFETY_MOST_PERCENT`, or a ceiling whose `warn_tokens` is not below its
    `hard_tokens` when both are set. Raises `ConfigError` naming the key and why."""
    where = file if file is not None else settings.file
    for key, (least, why) in MINIMA.items():
        value = settings[key]
        if value < least:
            raise ConfigError(where, key, f"is {value}: {why}",
                              f"set {key} to {least} or more")
    checked_safety_limit(settings, file=where)
    warn, hard = settings["ceiling.warn_tokens"], settings["ceiling.hard_tokens"]
    if warn > 0 and hard > 0 and warn >= hard:
        raise ConfigError(where, "ceiling.warn_tokens",
                          f"is {warn}, not below hard_tokens {hard}, so the warning "
                          "would never be said",
                          "set warn_tokens below hard_tokens, or either to 0 to turn the "
                          "ceiling off")


#: The safety limit's key, and the highest limit it takes: the lead is told 10 points
#: above it, and a percent mark stops at 90.
SAFETY_KEY = "marks.safety_limit_percent"
SAFETY_MOST_PERCENT = 80


def checked_safety_limit(settings: Settings, *, file: Any = None) -> int:
    """`marks.safety_limit_percent` of `settings`, a whole percent; raises `ConfigError`
    for one outside 0 to `SAFETY_MOST_PERCENT`, or that is no whole number."""
    value = settings[SAFETY_KEY]
    if isinstance(value, bool) or not isinstance(value, int) or not (
            0 <= value <= SAFETY_MOST_PERCENT):
        where = file if file is not None else settings.file
        raise ConfigError(where, SAFETY_KEY,
                          f"is {value!r}: a safety limit is a whole percent from 1 to "
                          f"{SAFETY_MOST_PERCENT}, its lead told 10 points later, or 0 for "
                          "no limit",
                          f"set {SAFETY_KEY} to a whole number from 0 to "
                          f"{SAFETY_MOST_PERCENT}")
    return value


# --- archive roots ----------------------------------------------------------------------

ARCHIVE_KEY = "claude.archive_roots"
_ARCHIVE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")


@dataclass(frozen=True, slots=True)
class ArchiveRoot:
    """One archive root: `id` names its lane (`archive:<id>`), `path` is the directory
    holding its `projects/` tree (`~` expanded), and `number` its place in the config,
    from 1."""

    id: str
    path: str
    number: int

    @property
    def lane(self) -> str:
        return f"archive:{self.id}"


def archive_roots(settings: Settings, *, file: Any = None) -> list[ArchiveRoot]:
    """The `[[claude.archive_roots]]` rows of `settings` in config order, checked. Raises
    `ConfigError` naming the row: a row that is not a table, has no `path` or `id`, has
    another key, or repeats an `id`."""
    where = file if file is not None else settings.file
    fix = 'write each as [[claude.archive_roots]] with path = "/a/dir" and id = "name"'
    out: list[ArchiveRoot] = []
    seen: set[str] = set()
    for n, row in enumerate(settings[ARCHIVE_KEY], start=1):
        if not isinstance(row, dict):
            raise ConfigError(where, ARCHIVE_KEY, f"row {n} is not a table", fix)
        extra = sorted(set(row) - {"path", "id"})
        if extra:
            raise ConfigError(where, ARCHIVE_KEY,
                              f"row {n} has unknown keys: {', '.join(extra)}",
                              "give each row only path and id")
        path, ident = row.get("path"), row.get("id")
        if not isinstance(path, str) or not path.strip():
            raise ConfigError(where, ARCHIVE_KEY, f"row {n} has no path", fix)
        if not isinstance(ident, str) or not _ARCHIVE_ID.match(ident):
            raise ConfigError(where, ARCHIVE_KEY, f"row {n} has id {ident!r}",
                              "give it an id of letters, digits, _ or -")
        if ident in seen:
            raise ConfigError(where, ARCHIVE_KEY, f"row {n} repeats the id {ident!r}",
                              "give every archive root its own id")
        seen.add(ident)
        expanded = os.path.expanduser(path.strip())
        if not os.path.isabs(expanded):
            raise ConfigError(where, ARCHIVE_KEY, f"row {n} ({ident}) has a relative path",
                              "give the archive root's absolute path")
        out.append(ArchiveRoot(ident, os.path.normpath(expanded), n))
    return out


# --- one row --------------------------------------------------------------------------

def _refuse(where: Any, n: int, problem: str, fix: str) -> ConfigError:
    return ConfigError(where, KEY, f"row {n} {problem}", fix)


def _number(value: Any) -> bool:
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value) and value >= 0)


def _tokens(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _override(row: Any, n: int, where: Any) -> Override:
    if not isinstance(row, dict):
        raise _refuse(where, n, "is not a table", "write each row as a [[model]] table")
    model = row.get("id")
    if not isinstance(model, str) or not model.strip():
        raise _refuse(where, n, "has no id", "give the row the model id it is for")
    unknown = sorted(set(row) - _ROW_FIELDS)
    if unknown:
        raise _refuse(where, n, f"({model}) has unknown keys: {', '.join(unknown)}",
                      f"use only {', '.join(sorted(_ROW_FIELDS))}")
    match = row.get("match", "exact")
    if match not in ("exact", "prefix"):
        raise _refuse(where, n, f"({model}) has match {match!r}",
                      'set match to "exact" or "prefix"')
    if match == "prefix" and not _DIGIT.search(model):
        raise _refuse(where, n, f"({model}) is a prefix with no digit in it, which could "
                      "cover every future model", "give a prefix with a version in it, "
                      'such as "claude-opus-6-"')
    prices: dict[str, float] = {}
    for name in PRICE_FIELDS:
        if name in row:
            if not _number(row[name]):
                raise _refuse(where, n, f"({model}) has {name} {row[name]!r}",
                              f"set {name} to a price in dollars per million tokens, 0 "
                              "or more")
            prices[name] = float(row[name])
    limits: dict[str, int] = {}
    for name in LIMIT_FIELDS:
        if name in row:
            if not _tokens(row[name]):
                raise _refuse(where, n, f"({model}) has {name} {row[name]!r}",
                              f"set {name} to a whole number of tokens above 0")
            limits[name] = row[name]
    tiers = None
    if "tiers" in row:
        tiers = _tiers(row["tiers"], n, model, where)
    provider = row.get("provider")
    if provider is not None and (not isinstance(provider, str) or not provider):
        raise _refuse(where, n, f"({model}) has provider {provider!r}",
                      "name the provider as a string, such as \"anthropic\"")
    note = row.get("note")
    if note is not None and not isinstance(note, str):
        raise _refuse(where, n, f"({model}) has a note that is not text",
                      "write the note as a string")
    start = _bound(row.get("from"), "from", n, model, where)
    end = _bound(row.get("to"), "to", n, model, where)
    if start is not None and end is not None and start >= end:
        raise _refuse(where, n, f"({model}) has from at or after to",
                      "make from earlier than to")
    if not prices and not limits and tiers is None and provider is None:
        raise _refuse(where, n, f"({model}) gives no fact",
                      "give a price, window, max_output, tiers or provider, or remove "
                      "the row")
    if (prices or tiers is not None) and not {"input", "output"} <= set(prices):
        lacking = " and ".join(name for name in ("input", "output") if name not in prices)
        raise _refuse(where, n, f"({model}) gives prices or tiers but no {lacking}; a "
                      "row that gives any price or tier replaces every price and tier "
                      "the table has for the model, so it would leave it unpriced",
                      "give input and output in the row too")
    return Override(id=model, match=match, prices=prices, limits=limits, tiers=tiers,
                    provider=provider, start=start, end=end, note=note, number=n)


def _tiers(value: Any, n: int, model: str, where: Any) -> dict[str, dict[str, Any]]:
    fix = ("write tiers as {name = {input = .., output = ..}}, with prices, above_tokens, "
           "service_tier or speed in each")
    if not isinstance(value, dict):
        raise _refuse(where, n, f"({model}) has tiers that are not a table", fix)
    out: dict[str, dict[str, Any]] = {}
    for name, tier in value.items():
        if not isinstance(tier, dict) or set(tier) - _TIER_FIELDS:
            raise _refuse(where, n, f"({model}) has a tier {name!r} it cannot read", fix)
        for key, item in tier.items():
            ok = (_number(item) if key in PRICE_FIELDS
                  else _tokens(item) if key == "above_tokens"
                  else isinstance(item, str) and bool(item))
            if not ok:
                raise _refuse(where, n, f"({model}) has tier {name!r} {key} {item!r}", fix)
        out[name] = {key: (float(item) if key in PRICE_FIELDS else item)
                     for key, item in tier.items()}
    return out


def _bound(value: Any, name: str, n: int, model: str, where: Any) -> float | None:
    """A period bound as epoch seconds: a date is UTC midnight, a date and time with no
    offset is UTC."""
    if value is None:
        return None
    moment: datetime.datetime | None = None
    if isinstance(value, datetime.datetime):
        moment = value
    elif isinstance(value, datetime.date):
        moment = datetime.datetime(value.year, value.month, value.day)
    elif isinstance(value, str):
        try:
            moment = datetime.datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except ValueError:
            moment = None
    if moment is None:
        raise _refuse(where, n, f"({model}) has {name} {value!r}",
                      f"set {name} to a date such as 2026-11-01, or a date and time")
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=datetime.timezone.utc)
    return moment.timestamp()


def _iso(seconds: float) -> str:
    moment = datetime.datetime.fromtimestamp(seconds, datetime.timezone.utc)
    if moment.time() == datetime.time(0):
        return moment.date().isoformat()
    return moment.isoformat().replace("+00:00", "Z")
