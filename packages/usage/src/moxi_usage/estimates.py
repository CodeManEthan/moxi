"""Estimated marks for a model the table can't price, and the words that say so.

A reader's mark needs its own S, P and g, which come from its calls, and two price ratios
of its model: r (cache read over input) and w (cache write over input). For a model the
table can't price (`moxi_usage.thresholds.unpriced`), `apply` takes the ratios, as a pair,
from the first of these that gives them:

1. the model's own row looked up with the request's provider too (`Table.lookup` with
   `provider`): an exact mark, no estimate and no words;
2. the row of the model's previous version in the table (`previous`), by
   `thresholds.read_multiplier` and `thresholds.write_multiplier`, the latter with the
   reader's own 1-hour share;
3. the standing ratios, `thresholds.ESTIMATED_READ_RATIO` and
   `thresholds.ESTIMATED_WRITE_RATIO`.

**The window** of an estimated mark is the one the harness reported, else the model's own
row's, else the previous version's, else `thresholds.ASSUMED_WINDOW_TOKENS`. The first
three cap every mark at `moxi_usage.mark.WINDOW_SHARE` of it, the stop included; the
assumed one caps every mark but the stop's (`hard_mark`), since a refusal shouldn't rest
on a guessed size. A mark from the model's own row keeps the window rule of a priced
model. Where the ratios give no restart point (a reader that doesn't grow), nothing is
estimated.

A percent mark `<n>%` rests on no ratios, and `apply` skips it. Its window is the one the
harness reported, else the model's own row's (`moxi_usage.mark.bound_thresholds` looks
both up); when neither gives one, `percent_window` gives the previous version's
(`previous`), else `thresholds.ASSUMED_WINDOW_TOKENS`, and the words that say the percent
is an estimate.

**The previous version** (`previous`) is read from the id, and any doubt means nothing is
borrowed. A bracket suffix and a date are taken off (`thresholds.base_model`), on the
table's ids as on the one asked for. Everything up to the last `/` is the prefix: a bare
id looks among the bare rows, then under its provider and `models.PROVIDER_PREFIXES`; a
prefixed id only under its own prefix. The rest is split at `-`, and the version is the
first run of plain numbers (one or two digits, with or without a dot and one digit after
it: `6.2` alone is both numbers), at most two numbers in all, a missing second one 0,
with a word before it. Every other word holds no digit and stands the same, in the same
place, in the row borrowed from. The row is the highest version below the one asked for;
of two rows with that version, the first in the lookup's order, and within one prefix
the one without a date. It must give an r above 0 from its own prices, else nothing is
borrowed. Prefix rows are never borrowed from; a user's exact `[[model]]` rows are.

**Cost.** What `previous` finds is kept per table in effect, model and provider, and the
`[[model]]` rows in effect at the time when any is dated; a new table drops it. The index
of the table's ids is built once per table.

**The words** (`words`): `estimated from claude-opus-5-5; for the real numbers run moxi
usage prices update`, or `estimated from standing ratios; ...`. A percent mark on a
borrowed window says the first, and on the assumed one `estimated from an assumed
200,000-token window; ...` (`percent_window`), never the standing ratios. The second half is
`remedy`'s: when the snapshot layer in effect is dated today or yesterday (UTC), it names
the `[[model]]` row to add to usage's config instead, and for more than one model, a row
for each. With config `prices.fetch_unknown` on and the launcher, whose watch does that
fetch, installed, it adds `; Moxi also fetches the price table once a day` (`DAILY`). A stop's latch and a scope's marker keep `record`, from which a later refusal
says the same (`sentence_of`), without the second half once the table prices the model.

**The line** (`line`, `line_of`): the listener tells a session once per model, at the
first call that finds its marks estimated (`moxi_usage.mark`), in one line built on the
words, with the window the marks are capped to: `context marks for claude-opus-5-6 are
estimated from claude-opus-5-5; for the real numbers run moxi usage prices update. They
are capped at 90% of its 1,000,000-token window.` With the assumed window it says `an
assumed 200,000-token window, the stop mark aside`. `apply` keeps that window, and whether
it is the assumed one, on the point's `thresholds.Estimate`.

**What a session was told** (`session_estimates`): the models the session's marks file
records as told, oldest first, each a `SessionEstimate` with the words as they stand now;
a model the table in effect prices now is left out.
"""

from __future__ import annotations

import math
import re
import time
from collections.abc import Mapping
from typing import Any

#: What the words name when the standing ratios stand in.
STANDING = "standing ratios"
#: The command that brings the real prices.
UPDATE_COMMAND = "moxi usage prices update"
#: The fields a `[[model]]` row needs for a mark.
ROW_FIELDS = "id, input, output, cache_read and window"
#: What the words add when the launcher's watch fetches the price table itself.
DAILY = "Moxi also fetches the price table once a day"
#: How `remedy`'s words start when they name the config row.
_LACKS = "the price table of "
#: How many days old the snapshot layer may be for the words to name the config row instead
#: of the update command: today and yesterday.
FRESH_DAYS = 1
#: Where the ratios of a mark came from.
OWN, BORROWED, NONE = "own", "borrowed", "none"

#: One plain number: one or two digits, and maybe a dot and one digit after it.
_NUMBER = re.compile(r"\d{1,2}(?:\.\d)?")
#: A digit: the first word with one starts the version, and no other word may hold one.
_DIGITS = re.compile(r"\d")


# --- the id rule ------------------------------------------------------------------------

def parse(model: Any) -> tuple[str, tuple[str, ...], tuple[str, ...], tuple[int, int]] | None:
    """`(prefix, words before, words after, version)` of a model id, or None when its id
    gives no version: `claude-opus-5-6` is `("", ("claude", "opus"), (), (5, 6))`, and
    `xai/grok-4.7-fast` `("xai", ("grok",), ("fast",), (4, 7))`."""
    from .thresholds import base_model

    base = base_model(model)
    if base is None:
        return None
    prefix, _slash, rest = base.rpartition("/")
    parts = rest.split("-")
    start = next((n for n, part in enumerate(parts) if _DIGITS.search(part)), None)
    if start is None or start == 0:
        return None
    end = start
    while end < len(parts) and _NUMBER.fullmatch(parts[end]):
        end += 1
    numbers: list[int] = []
    for part in parts[start:end]:
        whole, dot, tenth = part.partition(".")
        numbers += [int(whole), int(tenth)] if dot else [int(whole)]
    if not numbers or len(numbers) > 2:
        return None
    before, after = tuple(parts[:start]), tuple(parts[end:])
    if any(not word or _DIGITS.search(word) for word in before + after):
        return None
    return prefix, before, after, (numbers[0], numbers[1] if len(numbers) > 1 else 0)


def _order(prefix: str, provider: Any) -> tuple[str, ...]:
    """The prefixes a search looks under, in the lookup's order."""
    if prefix:
        return (prefix,)
    from .models import PROVIDER_PREFIXES

    named = provider if isinstance(provider, str) and provider else None
    return tuple(dict.fromkeys(("", *(p for p in (named, *PROVIDER_PREFIXES) if p))))


class _Index:
    """One table's ids by their words: `(prefix, before, after)` to `(version, dated, id)`
    entries, built once per table."""

    __slots__ = ("table", "rows")

    def __init__(self, table: Any):
        self.table = table
        self.rows: dict[tuple, list[tuple[tuple[int, int], bool, str]]] = {}
        from .thresholds import base_model

        ids = set(table.rows) | {row.id for row in table.overrides if row.match == "exact"}
        for row_id in sorted(ids):
            found = parse(row_id)
            if found is None:
                continue
            prefix, before, after, version = found
            dated = base_model(row_id) != row_id
            self.rows.setdefault((prefix, before, after), []).append(
                (version, dated, row_id))


def previous(model: Any, *, table: Any, provider: Any = None,
             at: float | None = None) -> str | None:
    """The id of the row `model`'s previous version has in `table` (see the module's
    words), or None when there is none to borrow from. `at` picks the `[[model]]` rows in
    effect, now when None."""
    from .thresholds import read_multiplier

    asked = parse(model)
    if asked is None:
        return None
    prefix, before, after, version = asked
    when = time.time() if at is None else at
    index = _index(table)
    live = {row.id for row in table.overrides if row.match == "exact" and row.covers(when)}
    best: tuple | None = None
    for place, under in enumerate(_order(prefix, provider)):
        for found, dated, row_id in index.rows.get((under, before, after), ()):
            if found >= version or (row_id not in table.rows and row_id not in live):
                continue
            rank = (found, -place, not dated, row_id)
            if best is None or rank[:3] > best[:3]:
                best = rank
    if best is None:
        return None
    r, _why = read_multiplier(best[3], table=table)
    return best[3] if r is not None and r > 0 else None


# --- what is kept per table -------------------------------------------------------------

_held: list = [None, None, {}]          # [table, its index, {key: (kind, row)}]


def _index(table: Any) -> _Index:
    held = _held
    if held[0] is not table or held[1] is None:
        held[:] = [table, _Index(table), {}]
    return held[1]


def _key(table: Any, model: str, provider: Any, when: float) -> tuple:
    dated = tuple(row.number for row in table.overrides if row.dated and row.covers(when))
    return (model, provider if isinstance(provider, str) and provider else None, dated)


def choice(model: str, *, table: Any, provider: Any = None,
           at: float | None = None) -> tuple[str, str | None]:
    """Where the ratios of `model`'s mark come from: `(OWN, None)` when its own row,
    looked up with `provider`, prices it; `(NONE, None)` when that row is priced but gives
    no ratios to estimate from (an input price of 0, a cache-read price of 0); else
    `(BORROWED, row id)` or `(BORROWED, None)` for the standing ratios. Kept per table,
    model, provider and dated `[[model]]` rows in effect."""
    from .thresholds import unpriced

    when = time.time() if at is None else at
    _index(table)
    key = _key(table, model, provider, when)
    found = _held[2].get(key)
    if found is not None and _held[0] is table:
        return found
    own = table.lookup(model, provider=provider, at=when)
    if not unpriced(own):
        found = (OWN, None) if own.input > 0 and _own_read(own) > 0 else (NONE, None)
    else:
        found = (BORROWED, previous(model, table=table, provider=provider, at=when))
    if _held[0] is table and len(_held[2]) < 4096:
        _held[2][key] = found
    return found


def _own_read(facts: Any) -> float:
    """r from the own prices of an answer that prices its model with an input price above
    0."""
    return float(facts.cache_read) / float(facts.input)


def reset() -> None:
    """Forget what was kept (tests)."""
    _held[:] = [None, None, {}]


# --- the estimate -----------------------------------------------------------------------

def apply(point: Any, *, hard_mark: str | None, reported_window: int | None,
          provider: Any = None, env: Mapping[str, str] | None = None) -> bool:
    """Work out `point`'s marks for a model the table can't price, from its `estimate`
    and the table the point read, and cap them (see the module's words). True when it
    did; False to leave the point to the window bound alone, as for a priced model.
    `env` places usage's config file the words may name."""
    from moxi_sessions.api import UNKNOWN

    from . import thresholds
    from .mark import WINDOW_SHARE

    held = point.estimate
    model = point.model
    if held is None or not model:
        return False
    table = held.table
    now = time.time()
    kind, row = choice(model, table=table, provider=provider, at=now)
    own = table.lookup(model, provider=provider, at=now)
    if kind == NONE:
        return False
    if kind == OWN:
        r = _own_read(own)
        w, _why = thresholds.write_multiplier(own, held.share_1h)
    elif row is not None:
        facts = table.lookup(row, at=now)
        r, _why = thresholds.read_multiplier(row, table=table)
        w, _why = thresholds.write_multiplier(facts, held.share_1h)
    else:
        r, w = thresholds.ESTIMATED_READ_RATIO, thresholds.ESTIMATED_WRITE_RATIO
    if r is None or w is None:
        return False
    s, p, g = held.s, held.p, held.g
    restart = thresholds.restart_cost(s, p, w, r)
    if g <= 0 or r <= 0 or restart <= 0:
        return False
    window, assumed = _window(own, row, reported_window, table, now, kind=kind)
    if window is UNKNOWN:
        bound = None
    else:
        bound = int(window * WINDOW_SHARE)
    for name, found in point.marks.items():
        if thresholds.multiple(name) is None:
            continue
        exact = thresholds.mark_exact(s, p, g, w, r, name)
        tokens = math.ceil(exact)
        if bound is not None and tokens > bound and not (assumed and name == hard_mark):
            tokens, exact = bound, float(bound)
        found.tokens, found.exact, found.reason = tokens, exact, None
    if kind != OWN:
        held.row = row
        held.words = words(model, row, table=table, env=env, now=now)
        held.window, held.assumed = window, assumed
    return True


def _window(own: Any, row: str | None, reported: Any, table: Any, now: float, *,
            kind: str) -> tuple[Any, bool]:
    """The window an estimated mark is capped by, and whether it is the assumed one."""
    from moxi_sessions.api import UNKNOWN

    from .thresholds import ASSUMED_WINDOW_TOKENS

    for value in (reported, own.window,
                  table.lookup(row, at=now).window if row is not None else None):
        if (isinstance(value, (int, float)) and not isinstance(value, bool)
                and value is not UNKNOWN and value > 0):
            return int(value), False
    if kind == OWN:
        return UNKNOWN, False
    return ASSUMED_WINDOW_TOKENS, True


def percent_window(model: Any, *, table: Any, provider: Any = None,
                   env: Mapping[str, str] | None = None) -> tuple[int, str]:
    """The window a percent mark is measured against when neither the harness nor
    `model`'s own row gives one, and the words that say it is an estimate: the window of
    the row of its previous version (`previous`) with `words` for that row, else
    `thresholds.ASSUMED_WINDOW_TOKENS` with `estimated from an assumed <n>-token window;`
    and `remedy`. `model` may be None, for a call that names none."""
    from moxi_sessions.api import UNKNOWN

    from .thresholds import ASSUMED_WINDOW_TOKENS

    now = time.time()
    row = previous(model, table=table, provider=provider, at=now)
    if row is not None:
        window = table.lookup(row, at=now).window
        if (isinstance(window, (int, float)) and not isinstance(window, bool)
                and window is not UNKNOWN and window > 0):
            return int(window), words(model, row, table=table, env=env, now=now)
    said = (f"estimated from an assumed {ASSUMED_WINDOW_TOKENS:,}-token window; "
            f"{remedy(table, env=env, now=now)}")
    return ASSUMED_WINDOW_TOKENS, said


# --- the words --------------------------------------------------------------------------

def words(model: str, row: str | None, *, table: Any = None,
          env: Mapping[str, str] | None = None, now: float | None = None,
          basis_only: bool = False) -> str:
    """`estimated from <row>; <how the real numbers get in>`, `<row>` the row borrowed
    from or `standing ratios`. With `basis_only`, the first half alone."""
    said = f"estimated from {row if row is not None else STANDING}"
    if basis_only:
        return said
    return f"{said}; {remedy(table, env=env, now=now)}"


def remedy(table: Any, *, env: Mapping[str, str] | None = None, now: float | None = None,
           count: int = 1) -> str:
    """How the real numbers get in for `count` models the table can't price: the update
    command, or, when the snapshot layer in effect is dated today or yesterday (UTC) and
    so lacks them too, the config row to add for each. `names_config(said)` tells the
    two apart. With config `prices.fetch_unknown` on and the launcher installed, both end
    with `; ` and `DAILY`."""
    daily = f"; {DAILY}" if fetches_daily(env) else ""
    return _remedy(table, env=env, now=now, count=count) + daily


def _remedy(table: Any, *, env: Mapping[str, str] | None, now: float | None,
            count: int) -> str:
    import datetime

    from .models import SNAPSHOT_LAYER

    date = table.dates.get(SNAPSHOT_LAYER) if table is not None else None
    if isinstance(date, str):
        try:
            taken = datetime.date.fromisoformat(date)
        except ValueError:
            taken = None
        when = time.time() if now is None else now
        today = datetime.datetime.fromtimestamp(when, datetime.timezone.utc).date()
        if taken is not None and 0 <= (today - taken).days <= FRESH_DAYS:
            from moxi.paths import Layout

            config = Layout("usage").config_file(env)
            if count > 1:
                return (f"{_LACKS}{date} lacks them too: add a [[model]] row "
                        f"for each to {config} with {ROW_FIELDS}")
            return (f"{_LACKS}{date} lacks it too: add a [[model]] row to "
                    f"{config} with {ROW_FIELDS}")
    return f"for the real numbers run {UPDATE_COMMAND}"


def fetches_daily(env: Mapping[str, str] | None = None) -> bool:
    """Whether the launcher's watch fetches the price table for a model the table lacks:
    config `prices.fetch_unknown` is on and the launcher is installed. A config that
    can't be read is off."""
    from moxi import modules
    from moxi.config import ConfigError

    from . import settings

    try:
        on = bool(settings.current(env)["prices.fetch_unknown"])
    except ConfigError:
        return False
    return on and modules.available("launcher")


def names_config(said: str) -> bool:
    """Whether `remedy`'s words `said` name the config row rather than the update
    command."""
    return said.startswith(_LACKS)


def line(model: str, said: str, *, window: int, assumed: bool) -> str:
    """The one line that tells a session its context marks for `model` are estimates:
    `said` is `words` for them, then the window, in tokens, they are capped to, and
    whether it is the assumed one, which never caps the stop mark."""
    from .mark import WINDOW_SHARE

    capped = (f"an assumed {window:,}-token window, the stop mark aside" if assumed
              else f"its {window:,}-token window")
    return (f"context marks for {model} are {said}. They are capped at "
            f"{WINDOW_SHARE:.0%} of {capped}.")


def line_of(point: Any) -> str | None:
    """`line` for a point whose marks `apply` estimated; None for one it didn't."""
    held = getattr(point, "estimate", None)
    if held is None or held.words is None or held.window is None or not point.model:
        return None
    return line(point.model, held.words, window=held.window, assumed=held.assumed)


def sentence(model: Any, said: str) -> str:
    """The words as a sentence of their own: `The mark for <model> is <words>.`"""
    return f"The mark for {model or 'an unnamed model'} is {said}."


def record(point: Any, provider: Any = None) -> dict[str, Any] | None:
    """What an estimated mark rested on, as a latch or a marker keeps it: `{model, from}`
    (`from` None for the standing ratios), and `provider` when known. None for a mark
    that is no estimate."""
    held = getattr(point, "estimate", None)
    if held is None or held.words is None:
        return None
    out: dict[str, Any] = {"model": point.model, "from": held.row}
    if isinstance(provider, str) and provider:
        out["provider"] = provider
    return out


def sentence_of(kept: Any, *, env: Mapping[str, str] | None = None) -> str | None:
    """The sentence for a kept `record`, or None for one that can't be read. Once the
    table in effect prices the model, it says only what the mark rested on."""
    if not isinstance(kept, Mapping):
        return None
    model, row, provider = kept.get("model"), kept.get("from"), kept.get("provider")
    if not isinstance(model, str) or not model or not (row is None or isinstance(row, str)):
        return None
    table = None
    priced = False
    try:
        from .models import table as current
        from .thresholds import unpriced

        table = current(env)
        priced = not unpriced(table.lookup(model, provider=provider))
    except Exception as exc:                 # a config that cannot be read
        from moxi.config import ConfigError

        if not isinstance(exc, ConfigError):
            raise
    return sentence(model, words(model, row, table=table, env=env, basis_only=priced))


class SessionEstimate:
    """One model a session was told has estimated marks: `model` (its base id), `row`,
    the row its marks went by (None for the standing ratios), `provider` (None when not
    known), `at`, when it was told (epoch seconds), and `words`, `words` for it as they
    stand now."""

    __slots__ = ("model", "row", "provider", "at", "words")

    def __init__(self, model: str, row: str | None, provider: str | None, at: float,
                 words: str):
        self.model = model
        self.row = row
        self.provider = provider
        self.at = at
        self.words = words

    def as_dict(self) -> dict[str, Any]:
        """`{model, row, provider, at, words}`; `row` and `provider` may be null."""
        return {name: getattr(self, name) for name in self.__slots__}

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, SessionEstimate):
            return NotImplemented
        return self.as_dict() == other.as_dict()

    def __repr__(self) -> str:
        return "SessionEstimate(" + ", ".join(
            f"{name}={value!r}" for name, value in self.as_dict().items()) + ")"


def session_estimates(session_id: str, *, harness: str | None = None,
                      env: Mapping[str, str] | None = None) -> list[SessionEstimate]:
    """The models the session was told have estimated marks, oldest first, from its marks
    file (`moxi_usage.mark`), found as `moxi_usage.marks.mark` finds it: under `harness`,
    else under each harness usage reads. A model the table in effect prices now is left
    out. No file, no such key or an unreadable file is an empty list. Creates and changes
    nothing."""
    from .mark import TOLD_KEY, told_record
    from .marks import _record

    doc, _path, _harness = _record(session_id, harness, env)
    told = doc.get(TOLD_KEY) if isinstance(doc, dict) else None
    if not isinstance(told, list):
        return []
    table = None
    try:
        from .models import table as current

        table = current(env)
    except Exception as exc:                 # a config that cannot be read
        from moxi.config import ConfigError

        if not isinstance(exc, ConfigError):
            raise
    from .thresholds import unpriced

    out: list[SessionEstimate] = []
    seen: set[str] = set()
    for rec in told:
        kept = told_record(rec)
        if kept is None or kept["model"] in seen:
            continue
        model, row, provider = kept["model"], kept["from"], kept.get("provider")
        seen.add(model)
        if table is not None and not unpriced(table.lookup(model, provider=provider)):
            continue
        out.append(SessionEstimate(model, row, provider, kept["at"],
                                   words(model, row, table=table, env=env)))
    return out


__all__ = [
    "BORROWED",
    "DAILY",
    "FRESH_DAYS",
    "NONE",
    "OWN",
    "ROW_FIELDS",
    "STANDING",
    "SessionEstimate",
    "UPDATE_COMMAND",
    "apply",
    "choice",
    "fetches_daily",
    "line",
    "line_of",
    "names_config",
    "parse",
    "percent_window",
    "previous",
    "record",
    "remedy",
    "reset",
    "sentence",
    "sentence_of",
    "session_estimates",
    "words",
]
