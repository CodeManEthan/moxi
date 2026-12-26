"""`moxi usage prices update`: a new snapshot layer from LiteLLM's current price file.

Opt in: nothing else in usage fetches from the web (with turns, `limits` may ask Codex's
app-server for a reading, which is turns' call, not a fetch). `update` fetches the file from config
`prices.url`, runs the converter (`moxi_usage.convert`) with the shipped supplement,
refuses a result with fewer than half the shipped table's rows, works out which models
the change adds and reprices in the table in effect, which models LiteLLM no longer lists
(against the snapshot it replaces, or the shipped table when there is none), and which
of the models the token index has seen it reprices, prices for the first time or leaves
unpriced, and writes `DATA/usage/models-snapshot.json` with `moxi.files.atomic_write`
unless it is a dry run.
`revert` removes the snapshot, so the shipped table rules again.

`fetch_unknown_prices(models)` is the same update for models the table in effect can't
price, as the launcher's watch asks for it, with config `prices.fetch_unknown` on (it
ships off). Under a lock it reads the tries kept in `STATE/usage/price-fetches.json`, and
writes the try of each model not tried in the last day before it fetches, so two callers
or a crash never try a model twice in a day; one fetch counts for every model asked about.
The download and the conversion run in a thread of their own and end after
`FETCH_TIMEOUT` in all: past it nothing is written. It leaves out what the update does to
the token index's models (`in_index`). A failed or refused fetch changes nothing, and the
next try comes a day after this one.

The fetch is a parameter (`fetch(url) -> bytes`), so a test hands in the bytes and never
touches the network.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import threading
import time
import tomllib
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from . import convert, models
from .settings import PRICE_FIELDS

SUPPLEMENT = Path(__file__).resolve().parent / "data" / "supplement.toml"
#: How long a fetch may take, in seconds.
FETCH_TIMEOUT = 60.0
#: The tries of `fetch_unknown_prices`, and the lock they are read and written under,
#: in usage's state directory.
FETCHES_FILE = "price-fetches.json"
FETCHES_LOCK = "price-fetches.lock"
#: How long after its try a model is tried again, in seconds: a day.
RETRY_S = 86400.0
#: How long a try is kept, in seconds; an older one is dropped at the next write.
KEEP_S = 8 * RETRY_S
#: How long `fetch_unknown_prices` waits for another caller's hold of the lock, in seconds.
LOCK_WAIT_S = 5.0
#: What `fetch_unknown_prices` did (`PriceFetch.state`).
OFF, NOTHING, NOT_DUE, BUSY, FETCHED, FAILED, REFUSED = (
    "off", "nothing", "not-due", "busy", "fetched", "failed", "refused")
#: A snapshot is refused when it holds fewer rows than this share of the shipped table.
MIN_SHARE = 0.5

Fetch = Callable[[str], bytes]


class FetchError(Exception):
    """The fetch failed; trying again later may work (exit 75)."""


class Refused(Exception):
    """The fetched file converted to a table usage will not use (exit 3)."""


def fetch(url: str, *, timeout: float = FETCH_TIMEOUT) -> bytes:
    """The bytes at `url`. Raises `FetchError`."""
    import urllib.error
    import urllib.request

    request = urllib.request.Request(url, headers={"User-Agent": "moxi-usage"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.read()
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise FetchError(f"fetching {url} failed: {exc}") from exc


@dataclass(frozen=True)
class Update:
    """What an update did, or would do on a dry run."""

    url: str
    path: Path
    snapshot: Mapping[str, Any]
    rows: int
    shipped_rows: int
    added: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    repriced: list[str] = field(default_factory=list)
    #: Supplement rows left out because their model is no longer in LiteLLM and they give
    #: no input or output price, so the table below keeps that model's price.
    dropped: list[str] = field(default_factory=list)
    written: bool = False
    #: What the change does to the models the token index has seen (`InIndex`), or None
    #: when there is no index to read.
    in_index: InIndex | None = None

    def as_dict(self) -> dict[str, Any]:
        return {"url": self.url, "path": str(self.path), "snapshot": dict(self.snapshot),
                "rows": self.rows, "shipped_rows": self.shipped_rows,
                "added": self.added, "removed": self.removed, "repriced": self.repriced,
                "dropped": self.dropped, "written": self.written,
                "in_index": None if self.in_index is None else self.in_index.as_dict()}


@dataclass(frozen=True)
class InIndex:
    """The models the token index's claimed requests name, and what a new snapshot does
    to their prices as a report would look them up now: `repriced` (a price changed),
    `priced` (unpriced before, priced after) and `unpriced` (unpriced after)."""

    models: int
    repriced: list[str] = field(default_factory=list)
    priced: list[str] = field(default_factory=list)
    unpriced: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {"models": self.models, "repriced": self.repriced, "priced": self.priced,
                "unpriced": self.unpriced}


def supplement() -> Mapping[str, Any]:
    """The shipped supplement, parsed."""
    return tomllib.loads(SUPPLEMENT.read_text(encoding="utf-8"))


def update(*, fetcher: Fetch | None = None, now: float | None = None,
           dry_run: bool = False, env: Mapping[str, str] | None = None) -> Update:
    """Fetch, convert, compare and (unless `dry_run`) write the snapshot layer.

    Raises `FetchError` when the fetch fails or returns no JSON document, `Refused` when
    the converter refuses the file or the result is too small, and
    `moxi.config.ConfigError` when usage's config cannot be read.
    """
    from moxi.files import atomic_write

    from . import settings

    url = settings.current(env)["prices.url"]
    get = fetcher or fetch
    found, doc = _converted(url, get(url), now=now, env=env, index=True)
    if not dry_run:
        atomic_write(found.path, convert.dumps(doc))
    return replace(found, written=not dry_run)


def _converted(url: str, raw: bytes, *, now: float | None,
               env: Mapping[str, str] | None, index: bool) -> tuple[Update, Any]:
    """The update the bytes `raw` fetched from `url` make, not yet written, and the
    snapshot document to write; `in_index` is None unless `index`. Raises as `update`."""
    try:
        litellm = json.loads(raw)
    except (ValueError, UnicodeDecodeError) as exc:
        raise FetchError(f"{url} did not return a JSON document ({exc})") from exc
    when = time.time() if now is None else now
    date = datetime.datetime.fromtimestamp(when, datetime.timezone.utc).date().isoformat()
    dropped: list[str] = []
    try:
        doc = convert.convert(litellm, supplement(), date=date,
                              sha256=hashlib.sha256(raw).hexdigest(), url=url,
                              dropped=dropped)
    except convert.ConvertError as exc:
        raise Refused(str(exc)) from exc
    shipped = models.shipped()
    shipped_rows = len(shipped["models"])
    rows = len(doc["models"])
    if rows < shipped_rows * MIN_SHARE:
        raise Refused(f"the converted table has {rows} rows, under half the shipped "
                      f"table's {shipped_rows}; it is not used")
    before = models.table(env)
    after = models.Table(shipped, doc)
    added, _, repriced = _changes(before.rows, after.rows)
    removed = _gone(before.snapshot or shipped, doc)
    in_index = _in_index(before, models.Table(shipped, doc, before.overrides),
                         index_models(env), at=when) if index else None
    found = Update(url=url, path=models.snapshot_path(env), snapshot=doc["snapshot"],
                   rows=rows, shipped_rows=shipped_rows, added=added, removed=removed,
                   repriced=repriced, dropped=sorted(dropped), in_index=in_index)
    return found, doc


@dataclass(frozen=True)
class PriceFetch:
    """What `fetch_unknown_prices` did: `state` (`off`, the setting is off; `nothing`, no
    model asked about is one the table can't price; `not-due`, each was tried in the last
    day; `busy`, another caller held the tries' lock; `fetched`; `failed`, the fetch or
    usage's config failed; `refused`, the fetched table is not used), the models asked
    about that the table can't price (`asked`), those this call fetched for (`tried`), of
    those the ones the table in effect prices after it (`priced`) and the ones it still
    lacks (`lacking`), why it failed or was refused (`reason`) and the update it wrote
    (`update`)."""

    state: str
    asked: list[str] = field(default_factory=list)
    tried: list[str] = field(default_factory=list)
    priced: list[str] = field(default_factory=list)
    lacking: list[str] = field(default_factory=list)
    reason: str | None = None
    update: Update | None = None

    def as_dict(self) -> dict[str, Any]:
        return {"state": self.state, "asked": self.asked, "tried": self.tried,
                "priced": self.priced, "lacking": self.lacking, "reason": self.reason,
                "update": None if self.update is None else self.update.as_dict()}

    def text(self) -> str:
        """The fetch in one line."""
        names = ", ".join(self.tried or self.asked)
        if self.state == OFF:
            return "prices.fetch_unknown is off: nothing fetched"
        if self.state == NOTHING:
            return "no model the price table lacks: nothing fetched"
        if self.state == NOT_DUE:
            return f"the price table was fetched for {names} in the last day: not again yet"
        if self.state == BUSY:
            return f"another fetch holds the price fetches' lock: {names} not fetched"
        if self.state == FETCHED:
            said = f"fetched the price table for {names}"
            if self.priced:
                said += f"; it prices {', '.join(self.priced)}"
            if self.lacking:
                said += f"; it still lacks {', '.join(self.lacking)}"
            return said
        return (f"the price table for {names} was not fetched ({self.reason}); the next "
                "try is in a day")


def fetches_path(env: Mapping[str, str] | None = None) -> Path:
    """The record of `fetch_unknown_prices`'s tries."""
    from moxi.paths import Layout

    return Layout("usage").state_dir(env) / FETCHES_FILE


def fetches_lock_path(env: Mapping[str, str] | None = None) -> Path:
    """The lock the tries are read and written under."""
    from moxi.paths import Layout

    return Layout("usage").state_dir(env) / FETCHES_LOCK


def read_fetches(env: Mapping[str, str] | None = None) -> dict[str, float]:
    """Each model's last try, in epoch seconds; none when the record is missing or can't
    be read."""
    try:
        doc = json.loads(fetches_path(env).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    tries = doc.get("tries") if isinstance(doc, dict) else None
    if not isinstance(tries, dict):
        return {}
    return {str(model): float(at) for model, at in tries.items()
            if isinstance(at, (int, float)) and not isinstance(at, bool)}


def _lacked(names: list[str], table: models.Table, at: float) -> list[str]:
    from .thresholds import unpriced

    return [name for name in names if unpriced(table.lookup(name, at=at))]


def _recent(at: float | None, now: float) -> bool:
    """Whether a try at `at` was in the day before `now`."""
    return at is not None and 0 <= now - at < RETRY_S


def fetch_unknown_prices(model_ids: Iterable[str], *, fetcher: Fetch | None = None,
                         now: float | None = None,
                         env: Mapping[str, str] | None = None) -> PriceFetch:
    """Fetch the price table, as `update` does, for the models in `model_ids` the table
    in effect can't price and that were not tried in the last day, with config
    `prices.fetch_unknown` on (see the module's words). Never raises for a failed fetch
    or an unreadable config: the answer's `state` says it."""
    from moxi import files
    from moxi.config import ConfigError

    from . import settings

    when = time.time() if now is None else now
    try:
        current = settings.current(env)
        if not current["prices.fetch_unknown"]:
            return PriceFetch(OFF)
        table = models.table(env)
    except ConfigError as exc:
        return PriceFetch(FAILED, reason=f"usage's config can't be read: {exc}")
    names = [name for name in dict.fromkeys(str(m) for m in model_ids) if name]
    asked = _lacked(names, table, when)
    if not asked:
        return PriceFetch(NOTHING)
    try:
        with files.lock(fetches_lock_path(env), timeout_s=LOCK_WAIT_S):
            tries = read_fetches(env)
            due = [name for name in asked if not _recent(tries.get(name), when)]
            if not due:
                return PriceFetch(NOT_DUE, asked=asked)
            kept = {name: at for name, at in tries.items() if when - at < KEEP_S}
            kept.update(dict.fromkeys(due, when))
            files.atomic_write(fetches_path(env), json.dumps(
                {"version": 1, "tries": kept}, indent=2, sort_keys=True) + "\n")
    except files.LockTimeout:
        return PriceFetch(BUSY, asked=asked)
    url = current["prices.url"]
    try:
        found, doc = _bounded(url, fetcher or fetch, now=when, env=env)
    except FetchError as exc:
        return PriceFetch(FAILED, asked=asked, tried=due, reason=str(exc))
    except Refused as exc:
        return PriceFetch(REFUSED, asked=asked, tried=due, reason=str(exc))
    files.atomic_write(found.path, convert.dumps(doc))
    after = models.Table(models.shipped(), doc, table.overrides)
    lacking = _lacked(due, after, when)
    return PriceFetch(FETCHED, asked=asked, tried=due,
                      priced=[name for name in due if name not in lacking],
                      lacking=lacking, update=replace(found, written=True))


def _bounded(url: str, get: Fetch, *, now: float,
             env: Mapping[str, str] | None) -> tuple[Update, Any]:
    """`_converted` of what `get(url)` fetches, in a thread of its own, given
    `FETCH_TIMEOUT` seconds in all. Raises `FetchError` when it takes longer (the thread
    is left to end by itself and writes nothing), and what the fetch or the conversion
    raised."""
    out: list[Any] = []

    def work() -> None:
        try:
            out.append(_converted(url, get(url), now=now, env=env, index=False))
        except BaseException as exc:  # noqa: BLE001 -- handed to the caller
            out.append(exc)

    worker = threading.Thread(target=work, name="moxi-usage-price-fetch", daemon=True)
    worker.start()
    worker.join(FETCH_TIMEOUT)
    if not out:
        raise FetchError(f"fetching and converting {url} took over {FETCH_TIMEOUT:.0f} s")
    if isinstance(out[0], BaseException):
        raise out[0]
    return out[0]


def index_models(env: Mapping[str, str] | None = None) -> list[tuple[Any, Any]] | None:
    """Each `(model, provider)` the token index's claimed requests name, or None when
    there is no index, or none this usage can read. The index is only read."""
    import sqlite3

    from moxi.store import StoreError

    from . import store

    if not store.index_path(env).exists():
        return None
    try:
        conn = store.connect(env=env, create=False)
    except (StoreError, sqlite3.Error):
        return None
    try:
        return [(row[0], row[1]) for row in conn.execute(
            "SELECT DISTINCT COALESCE(model, response_model), provider FROM requests "
            "WHERE won = 1")]
    except sqlite3.Error:
        return None
    finally:
        conn.close()


def _price_key(facts: models.ModelFacts) -> tuple:
    def plain(value: Any) -> Any:
        return None if value is models.UNKNOWN else value

    tiers = facts.tiers if isinstance(facts.tiers, Mapping) else {}
    return (*(plain(getattr(facts, name)) for name in PRICE_FIELDS),
            json.dumps(tiers, sort_keys=True))


def _in_index(before: models.Table, after: models.Table,
              seen: list[tuple[Any, Any]] | None, *, at: float) -> InIndex | None:
    if seen is None:
        return None
    names: set[str] = set()
    repriced: set[str] = set()
    priced: set[str] = set()
    unpriced: set[str] = set()
    for model, provider in seen:
        name = model if isinstance(model, str) and model else "(no model)"
        names.add(name)
        old = before.lookup(model, provider=provider, at=at)
        new = after.lookup(model, provider=provider, at=at)
        if not new.priced:
            unpriced.add(name)
        elif not old.priced:
            priced.add(name)
        elif _price_key(old) != _price_key(new):
            repriced.add(name)
    return InIndex(models=len(names), repriced=sorted(repriced), priced=sorted(priced),
                   unpriced=sorted(unpriced))


def revert(*, dry_run: bool = False, env: Mapping[str, str] | None = None) -> Path | None:
    """Remove the snapshot layer. Returns its path when there was one, else None."""
    path = models.snapshot_path(env)
    if not path.exists():
        return None
    if not dry_run:
        os.remove(path)
    return path


def _prices(row: Mapping[str, Any]) -> dict[str, Any]:
    return {name: row.get(name) for name in (*PRICE_FIELDS, "tiers")}


def _gone(previous: Mapping[str, Any], doc: Mapping[str, Any]) -> list[str]:
    """The LiteLLM models of `previous` (the snapshot layer this update replaces, or the
    shipped table when there is none) that the new snapshot `doc` no longer holds. The
    table in effect may still price them from a lower layer; LiteLLM no longer lists
    them."""
    new = doc.get("models", {})
    return sorted(key for key, row in previous.get("models", {}).items()
                  if row.get("provenance", {}).get("source") == "litellm"
                  and key not in new)


def _changes(before: Mapping[str, Mapping[str, Any]],
             after: Mapping[str, Mapping[str, Any]]) -> tuple[list[str], list[str], list[str]]:
    added = sorted(set(after) - set(before))
    removed = sorted(set(before) - set(after))
    repriced = sorted(key for key in set(before) & set(after)
                      if _prices(before[key]) != _prices(after[key]))
    return added, removed, repriced
