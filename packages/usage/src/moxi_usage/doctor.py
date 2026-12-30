"""usage's doctor checks: `rows()`, which the announcement's `DOCTOR` names.

The core's own checks cover each declared store's existence, mode and size. These look
at what usage's answers rest on:

* `store`: the canonical usage state directory, and whether the launcher's last queue
  tick observed the same one. A disagreement warns; without launcher the row still
  names the directory.
* `accounts`: `ok` naming each configured account usage counts, and each usage row's
  `harness`, `home`, `default` or `name` that is ignored because the core list has a row
  of its harness, as removable; `warn` when the config can't be read, or when an
  account's folder is signed in to another account, or to the same account as another
  account's, with the ways out (`signin.fix`) as its fix.
* `models.snapshot`: `warn` when the model table in effect (the snapshot `moxi usage
  prices update` wrote, else the shipped table) is older than `prices.max_age_days`, or
  when a snapshot is on disk but cannot be read, so the shipped table rules.
* `models.unpriced`: `warn` naming each model the token index saw in the last 30 days,
  or among the newest `SEEN_MAX` requests when there are more, which the row then says,
  that the table gives no price, no cache-read price of its row's own or no window for,
  each with what its marks would be estimated from where they would be estimates
  (`moxi_usage.estimates`), what that does to its cost, and once for the row how the real
  numbers get in (`moxi_usage.estimates.remedy`). A model with an input price of 0 is
  priced, and left out.
* `index`: `ok` with the last pass and the index's counts, without the requests' and
  copies' when `INDEX_READ_S` is over before they are counted, which it then says;
  `warn` when an archive lane was offline on the last pass, when rows are held (naming
  each lane's reasons), or when the last pass is older than 7 days. No index yet is
  `ok`: the first pass builds it.
* `codex.imports`: `ok` when Codex's imports file is missing (nothing was imported);
  `warn` when the last pass could not read it, so a rollout imported from elsewhere may
  be counted twice, or when rollouts carrying only the desktop app's `originator` mark
  were counted, naming how many.
* `points`: how many accounts have complete plans and a usage reader, and how much
  account-attributed token and window evidence there is for each window's rate, the
  requests counted up to `ATTRIBUTED_MAX`, past which it says `over`. Missing
  evidence is collecting, not a fault.
* `marks`: deletes the warn-at mark's fired-mark files and the stop's latches older than
  `marks.max_age_days` and the worker ceiling's agent markers older than `ceiling.max_age_days`, and says how
  many it deleted and kept; `warn` when one could not be deleted, or when the worker
  ceiling runs (by `ceiling.enabled`, or by turns' `guards.run` as turns' guard loader reports
  it) while `ceiling.warn_tokens` or `ceiling.hard_tokens` is 0, so it allows every call.
* `turns`: `off` when turns is absent, listing features that need it, including Claude
  session limit reports. With turns installed it is `ok` and names usage's events and
  guards, the worker ceiling and the stop.
* `notices`: off; or warns when delivery is unavailable or unsafe, a send was refused,
  a firing has no outcome, a configured window is not among its reader's windows, or
  a notice asks to steer a live recipient that will read it at the turn's end.
* `windows`: each main window a reader gives, and whether the store has a report or
  a direct Claude answer for it within `limits.history_days`. `ok` whichever have been
  read, even before the first store exists. `warn` when the config or store cannot be
  read. It does not create the store.

Every other check only reads: the index is opened as it is, and no pass runs.
"""

from __future__ import annotations

import calendar
import datetime
import time
from collections.abc import Iterator, Mapping
from typing import TYPE_CHECKING, Any

from moxi.config import ConfigError
from moxi.doctor import Row

if TYPE_CHECKING:
    import sqlite3

MODULE = "usage"

#: How far back `models.unpriced` looks for models the index saw, in days.
SEEN_DAYS = 30
#: An index whose last pass is older than this many days is stale.
INDEX_STALE_DAYS = 7
#: The most held reasons the `index` row names per lane.
REASONS_SHOWN = 3
#: The most models `models.unpriced` names.
MODELS_SHOWN = 12
#: The most requests `models.unpriced` looks at, the newest first. Each one is read from
#: the table itself, so with the index not in memory a month of a busy machine's would
#: outlast the doctor.
SEEN_MAX = 100_000
#: How long the `index` row reads the index, in seconds. Its count of the requests comes
#: last and gets what is left, or `COUNT_MIN_S`, which is enough with the index in memory;
#: past that the row goes on without their number.
INDEX_READ_S = 2.0
COUNT_MIN_S = 0.25
#: Where the `points` row stops counting the attributed requests, for the same reason.
ATTRIBUTED_MAX = 100_000
#: How long each step of the notices' one comms read may wait, in seconds.
NOTICE_STEERING_READ_S = 0.25

#: The two usage commands a row's fix may name, which `_for_reader` words for a reader
#: that would be refused them, and their text.
_PRICES_COMMAND = ("moxi", "usage", "prices", "update")
_INDEX_COMMAND = ("moxi", "usage", "index")
_PRICES_UPDATE = " ".join(_PRICES_COMMAND)
_INDEX = " ".join(_INDEX_COMMAND)
#: The index row's words when there is no index yet.
_NO_INDEX = ("no token index yet: `moxi usage index` builds it, and each report builds it "
             "first")
_CONFIG = "moxi config usage"
#: The fix of a row whose config can't be read: usage's settings shown, with the fault.
_CONFIG_WORDS = "Show usage's settings to find what is wrong, then correct it"
_CONFIG_COMMAND = ["moxi", "config", "usage"]
#: The fix of a store written by a newer usage.
_UPGRADE_WORDS = "Upgrade moxi-usage to the version that wrote it"
#: The words of a fix that runs `moxi usage index`, and of one that runs `moxi usage prices
#: update`.
_INDEX_AGAIN = "Index the sessions again"
_PRICES_AGAIN = "Fetch the newest price table"
_DAY = 86400.0


def rows(*, now: float | None = None,
         env: Mapping[str, str] | None = None) -> Iterator[Row]:
    """Every check's row, in the order the module docstring gives, as its reader may act
    on it (`_for_reader`). `now` is epoch seconds (the clock when None); `env` the
    environment the roots are read from."""
    for row in _rows(now=now, env=env):
        yield _for_reader(row, env)


def _for_reader(row: Row, env: Mapping[str, str] | None) -> Row:
    """`row` as its reader may act on it: a `fix_command` that is a usage command, and the
    index row's words on building the index, name the user at their own terminal when the
    reader's process would be refused the command (`access.is_refused`). Such a row keeps
    its words, told who runs the command, and carries no `fix_command`."""
    from moxi.terminal import pasted_line

    from . import access

    for command in (_INDEX_COMMAND, _PRICES_COMMAND):
        if (row.fix_command is not None and row.fix_command == pasted_line(command)
                and access.is_refused(list(command), env)):
            row = row._replace(fix_words=f"{row.fix_words}: the user runs "
                                         f"{' '.join(command)} at their own terminal",
                               fix_command=None)
    if row.name == "index" and row.detail == _NO_INDEX and access.is_refused(_INDEX, env):
        row = row._replace(detail="no token index yet: the user builds it with moxi usage "
                                  "index at their own terminal, and each report builds it "
                                  "first")
    return row


def _rows(*, now: float | None = None,
          env: Mapping[str, str] | None = None) -> Iterator[Row]:
    when = time.time() if now is None else now
    yield store_row(env=env)
    yield accounts_row(env=env)
    found = open_index(env)
    try:
        yield from model_rows(found, now=when, env=env)
        yield index_row(found, now=when)
        yield imports_row(found)
        yield points_row(found, env=env)
    finally:
        found.close()
    yield marks_row(now=when, env=env)
    yield turns_row()
    yield notices_row(env=env)
    yield windows_row(now=when, env=env)


def store_row(*, env: Mapping[str, str] | None = None) -> Row:
    """The canonical usage store and whether launcher observed the same one."""
    from moxi import modules

    from .client import state_home

    current = state_home(env=env)
    found = modules.load("launcher", interface=5)
    if found.state != modules.PRESENT or found.api is None:
        return Row(MODULE, "store", "ok", current)
    observed = found.api.usage_state_home(env=env)
    if observed is not None and str(observed) != current:
        return Row(MODULE, "store", "warn",
                   f"usage resolves {current}, but launcher observed {observed}",
                   problem="Usage and the launcher's queue keep usage's records in "
                           "different folders",
                   fix_words="Remove MOXI_USAGE_STATE_HOME from the launcher service's "
                             "environment and from the relaunch environment")
    detail = (f"{current}; launcher has not recorded a queue tick yet"
              if observed is None else f"{current}; launcher agrees")
    return Row(MODULE, "store", "ok", detail)


def accounts_row(*, env: Mapping[str, str] | None = None) -> Row:
    """The accounts usage counts, and the usage row keys the core accounts list makes
    ignored."""
    from . import accounts, settings, signin

    try:
        current = settings.current(env)
        found = accounts.all_accounts(current, env=env)
        unused = accounts.ignored(current, env=env)
        statuses = signin.refresh_all(force=True, persist=False, env=env)
    except ConfigError as exc:
        return Row(MODULE, "accounts", "warn",
                   f"the accounts can't be read: {exc}",
                   problem="Usage's settings cannot be read, so the accounts it counts "
                           "are unknown",
                   fix_words=_CONFIG_WORDS, fix_command=_CONFIG_COMMAND)
    listed = ", ".join(f"{account.id} ({account.harness})" for account in found
                       if account.configured)
    detail = (f"configured: {listed}" if listed
              else "no configured accounts: each harness reads its own folder")
    by_id = {result.usage_account_id: result for result in statuses}
    signins = [signin.words(by_id[account.id], name=f"{account.name} ({account.id})",
                            with_fix=False, env=env)
               for account in found if account.id in by_id]
    if signins:
        detail += ". " + "; ".join(line.removesuffix(".") for line in signins)
    changed = [account for account in found if account.id in by_id
               and (by_id[account.id].changed_since is not None
                    or by_id[account.id].same_as is not None)]
    ways = " ".join((f"{account.name} ({account.id}): " if len(changed) > 1 else "")
                    + signin.fix(by_id[account.id], env=env) for account in changed)
    problem = _signin_problem([by_id[account.id] for account in changed])
    if not unused:
        if changed:
            return Row(MODULE, "accounts", "warn", detail, ways, problem=problem)
        return Row(MODULE, "accounts", "ok", detail)
    rows = "; ".join(f"row {number} ({ident}): {', '.join(keys)}"
                     for number, ident, keys in unused)
    remove = f"remove those keys from [[usage_account]] in {_CONFIG}"
    return Row(MODULE, "accounts", "warn" if changed else "ok",
               f"{detail}. Ignored, as the core accounts list gives them, and "
               f"removable: {rows}",
               f"{ways} Also {remove}" if changed else remove,
               problem=(f"{problem}, and some account settings are ignored"
                        if changed else None))


def _signin_problem(results: list[Any]) -> str:
    """What is wrong with the sign-ins `results`: folders now signed in to another
    account (`changed_since`), folders signed in to the same account as another
    account's (`same_as`), or both."""
    moved = sum(result.changed_since is not None for result in results)
    shared = sum(result.same_as is not None for result in results)
    if moved and shared:
        return "Some accounts' folders are not signed in to the accounts usage counts"
    if shared:
        return "Two of usage's accounts have their folders signed in to the same account"
    if moved > 1:
        return "Some accounts' folders are now signed in to other accounts"
    return "An account's folder is now signed in to another account"


# --- the model table --------------------------------------------------------------------

def model_rows(found: IndexOpen, *, now: float,
               env: Mapping[str, str] | None = None) -> list[Row]:
    """`models.snapshot` and `models.unpriced`, the second over the index in `found`."""
    from . import models, settings

    try:
        max_age = settings.current(env)["prices.max_age_days"]
        table = models.table(env)
    except ConfigError as exc:
        why = f"usage's config cannot be read, so the model table is unknown: {exc}"
        return [Row(MODULE, "models.snapshot", "warn", why,
                    problem="Usage's settings cannot be read, so how old the price table "
                            "is is unknown",
                    fix_words=_CONFIG_WORDS, fix_command=_CONFIG_COMMAND),
                Row(MODULE, "models.unpriced", "warn", why,
                    problem="Usage's settings cannot be read, so which models lack a "
                            "price is unknown",
                    fix_words=_CONFIG_WORDS, fix_command=_CONFIG_COMMAND)]
    return [snapshot_row(table, max_age, now=now),
            unpriced_row(table, found, now=now, env=env)]


def snapshot_row(table: Any, max_age_days: int, *, now: float) -> Row:
    """`warn` when the table in effect is older than `max_age_days`, or a snapshot on
    disk was skipped."""
    from .models import SNAPSHOT_LAYER

    if table.problems:
        return Row(MODULE, "models.snapshot", "warn", "; ".join(table.problems),
                   problem="The saved price table cannot be read, so the shipped one is "
                           "used",
                   fix_words="Fetch the price table again",
                   fix_command=list(_PRICES_COMMAND))
    layer = ("the snapshot `moxi usage prices update` wrote"
             if SNAPSHOT_LAYER in table.dates else "the shipped table")
    date = table.effective_date
    start = _date_epoch(date)
    if start is None:
        return Row(MODULE, "models.snapshot", "warn",
                   f"the model table in effect, {layer}, carries no date",
                   problem="The price table in use carries no date, so how old its "
                           "prices are is unknown",
                   fix_words=_PRICES_AGAIN, fix_command=list(_PRICES_COMMAND))
    days = int(max(now - start, 0) // _DAY)
    said = f"the model table in effect is {layer}, of {date}, {_days(days)} old"
    if days > max_age_days:
        return Row(MODULE, "models.snapshot", "warn",
                   f"{said}, past prices.max_age_days ({max_age_days}); prices may have "
                   "changed since",
                   problem="The price table in use is older than usage allows, so its "
                           "prices may be out of date",
                   fix_words=_PRICES_AGAIN, fix_command=list(_PRICES_COMMAND))
    return Row(MODULE, "models.snapshot", "ok",
               f"{said} (a warning past {max_age_days} days)")


def unpriced_row(table: Any, found: IndexOpen, *, now: float,
                 env: Mapping[str, str] | None = None) -> Row:
    """`warn` naming each model seen in the last `SEEN_DAYS` days, or among the newest
    `SEEN_MAX` requests when those days hold more (`_seen_words`), that has no price, no
    cache-read price of its row's own (`thresholds.unpriced` of a priced answer) or no
    window, each looked up with its request's provider at the time it was last seen. A
    model whose marks would be estimates says what they would go by
    (`estimates.choice`), and the row says once how the real numbers get in
    (`estimates.remedy`, whose config row, when it names one, is the row's `fix`). A
    model with an input price of 0 is left out. `env` places the config file the words
    may name."""
    from moxi_sessions.api import UNKNOWN

    from .thresholds import unpriced

    if found.conn is None:
        if found.problem is not None:
            return _unopened_row(found, "models.unpriced",
                                 f"the models in use cannot be read: {found.problem}",
                                 "which models lack a price is unknown")
        return Row(MODULE, "models.unpriced", "ok",
                   "no token index yet, so no model has been seen")
    import sqlite3

    try:
        seen = found.conn.execute(
            "SELECT COALESCE(model, response_model) AS name, provider, max(ts) AS last"
            " FROM (SELECT model, response_model, provider, synthetic, ts FROM requests"
            " WHERE won = 1 AND ts >= ? ORDER BY ts DESC LIMIT ?)"
            " WHERE synthetic = 0 AND COALESCE(model, response_model) IS NOT NULL"
            " GROUP BY name, provider ORDER BY name, provider",
            (now - SEEN_DAYS * _DAY, SEEN_MAX)).fetchall()
        span = _seen_words(found.conn, now=now)
    except sqlite3.Error as exc:
        return Row(MODULE, "models.unpriced", "warn",
                   f"the models in use cannot be read from the token index: {exc}",
                   problem="The token index cannot be read, so which models lack a "
                           "price is unknown",
                   fix_words=_INDEX_AGAIN, fix_command=list(_INDEX_COMMAND))
    lacking: dict[str, tuple[list[str], Any, Any]] = {}
    names = set()
    for name, provider, last in seen:
        names.add(name)
        facts = table.lookup(name, provider=provider, at=last)
        if facts.input is not UNKNOWN and not facts.input > 0:
            continue                         # an input price of 0 is a price
        missing = []
        if not facts.priced:
            missing.append(_NO_PRICE)
        elif unpriced(facts):
            missing.append(_NO_READ_FILLED if facts.cache_read is not UNKNOWN
                           else _NO_READ)
        if facts.window is UNKNOWN:
            missing.append("no window")
        if missing and name not in lacking:
            lacking[name] = (missing, facts, (provider, last))
    if not lacking:
        return Row(MODULE, "models.unpriced", "ok",
                   f"every model seen in {span} ({len(names)}) has a "
                   "price, a cache-read price and a window")
    from . import estimates

    shown = []
    for name, (missing, facts, (provider, last)) in sorted(lacking.items()):
        said = ", ".join(_READ_SHOWN if why in (_NO_READ, _NO_READ_FILLED) else why
                         for why in missing)
        if unpriced(facts):
            kind, row = estimates.choice(name, table=table, provider=provider, at=last)
            if kind == estimates.BORROWED:
                said += f"; marks {estimates.words(name, row, basis_only=True)}"
        shown.append(f"{name} ({said})")
    more = len(shown) - MODELS_SHOWN
    text = ", ".join(shown[:MODELS_SHOWN]) + (f" and {more} more" if more > 0 else "")
    every = [why for missing, _facts, _seen in lacking.values() for why in missing]
    costs = [said for why, said in ((_NO_PRICE, _NO_PRICE_COST),
                                    (_NO_READ_FILLED, _NO_READ_FILLED_COST),
                                    (_NO_READ, _NO_READ_COST)) if why in every]
    remedy = estimates.remedy(table, env=env, now=now, count=len(lacking))
    if estimates.names_config(remedy):
        words = ("Add a [[model]] row for it to usage's settings, since the price table "
                 "fetched lately lacks it too" if len(lacking) == 1 else
                 "Add a [[model]] row for each to usage's settings, since the price table "
                 "fetched lately lacks them too")
        command = _CONFIG_COMMAND
    else:
        words, command = _PRICES_AGAIN, list(_PRICES_COMMAND)
    return Row(MODULE, "models.unpriced", "warn",
               f"{len(lacking)} of the models seen in {span} lack a "
               f"fact: {text}." + "".join(f" {said}." for said in costs)
               + f" {remedy[:1].upper()}{remedy[1:]}.",
               problem=("A model in use lacks a fact in the price table, so some of its "
                        "figures are estimated or unknown" if len(lacking) == 1 else
                        "Some models in use lack a fact in the price table, so some "
                        "figures are estimated or unknown"),
               fix_words=words, fix_command=command)


def _seen_words(conn: sqlite3.Connection, *, now: float) -> str:
    """What `unpriced_row` looked at: the last `SEEN_DAYS` days, or the newest `SEEN_MAX`
    requests and since when, where those days hold more. Read from the time index."""
    boundary = conn.execute(
        "SELECT ts FROM requests WHERE won = 1 AND ts >= ? ORDER BY ts DESC"
        " LIMIT 2 OFFSET ?", (now - SEEN_DAYS * _DAY, SEEN_MAX - 1)).fetchall()
    if len(boundary) < 2:
        return f"the last {SEEN_DAYS} days"
    return f"the newest {SEEN_MAX:,} requests since {_moment(boundary[0][0])}"


#: What `unpriced_row` finds a model lacks: a price; a cache-read price of its row's own,
#: with or without one its provider's default gives; and how it shows the latter two.
_NO_PRICE = "no price"
_NO_READ = "no cache-read price at all"
_NO_READ_FILLED = "a cache-read price from its provider's default"
_READ_SHOWN = "no cache-read price"
#: What each does to a cost (`moxi_usage.cost`).
_NO_PRICE_COST = ("Those with no price have an unknown cost: their tokens are counted as "
                  "unpriced")
_NO_READ_FILLED_COST = ("Those whose cache-read price is their provider's default have "
                        "their cache reads priced at it")
_NO_READ_COST = ("Those with no cache-read price at all are counted as unpriced in any "
                 "cost that holds their cache reads")


# --- the token index --------------------------------------------------------------------

class IndexOpen:
    """The token index opened as it is, for reading: `conn` when it opened at this
    code's schema version, else None with `problem` and its `kind` (`_UNOPENED`, `_NEWER` or
    `_OLDER`) when it is there but cannot be read, or all None when there is no index
    yet."""

    def __init__(self, conn: sqlite3.Connection | None = None, problem: str | None = None,
                 kind: str | None = None):
        self.conn, self.problem, self.kind = conn, problem, kind
        #: The index's `status` report and why it could not be read, once worked out.
        self.status: tuple[Any, str | None] | None = None

    def close(self) -> None:
        if self.conn is not None:
            self.conn.close()
            self.conn = None


#: Why an index that is there could not be read (`IndexOpen.kind`): it can't be opened or
#: read, it is at a schema version newer than this usage's, or at an older one.
_UNOPENED, _NEWER, _OLDER = "unopened", "newer", "older"


def open_index(env: Mapping[str, str] | None = None) -> IndexOpen:
    """The token index as `IndexOpen`. Never creates or migrates it."""
    import sqlite3

    import moxi.store

    from . import store

    path = store.index_path(env)
    if not path.exists():
        return IndexOpen()
    try:
        conn = store.connect(env=env, create=False)
    except (moxi.store.StoreError, sqlite3.Error, OSError) as exc:
        return IndexOpen(problem=f"the token index {path} cannot be opened: {exc}",
                         kind=_UNOPENED)
    try:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
    except sqlite3.Error as exc:
        conn.close()
        return IndexOpen(problem=f"the token index {path} cannot be read: {exc}",
                         kind=_UNOPENED)
    if version > store.INDEX_VERSION:
        conn.close()
        return IndexOpen(problem=f"the token index {path} is at schema version {version}, "
                                 f"newer than this usage's {store.INDEX_VERSION}",
                         kind=_NEWER)
    if version < store.INDEX_VERSION:
        conn.close()
        return IndexOpen(problem=f"the token index {path} is at schema version {version}, "
                                 f"before this usage's {store.INDEX_VERSION}",
                         kind=_OLDER)
    return IndexOpen(conn)


def _unopened_row(found: IndexOpen, name: str, detail: str, unknown: str) -> Row:
    """Row `name` for an index `found` that is there but could not be read: what is wrong
    with the index by its `kind`, then what the row can't tell, `unknown`, and the fix of
    that kind. An index that can't be opened has no fix of its own: `detail` says why."""
    if found.kind == _NEWER:
        return Row(MODULE, name, "warn", detail,
                   problem=f"The token index was written by a newer usage, so {unknown}",
                   fix_words=_UPGRADE_WORDS)
    if found.kind == _OLDER:
        return Row(MODULE, name, "warn", detail,
                   problem=f"The token index is from an older usage, so {unknown}",
                   fix_words="Bring the token index up to this usage",
                   fix_command=list(_INDEX_COMMAND))
    return Row(MODULE, name, "warn", detail,
               problem=f"The token index cannot be opened, so {unknown}")


def _status(found: IndexOpen) -> tuple[Any, str | None]:
    """The index's brief `status` report, or None and why it could not be read. Worked out
    once per open index, so the rows that read it share one."""
    import sqlite3

    from . import reports

    if found.status is None:
        try:
            found.status = (reports.status(found.conn, brief=True), None)
        except sqlite3.Error as exc:
            found.status = (None, f"the token index cannot be read: {exc}")
    return found.status


def _requests_counted(conn: sqlite3.Connection, limit_s: float) -> tuple[int, int] | None:
    """How many requests the index holds, and how many of them are copies, each counted
    from a small index of the table; None when that takes longer than `limit_s`, as it
    may with the index not in memory.

    The store enforces the foreign key to files and cascades deletions, so counting
    requests alone covers the same rows as joining them to files.
    """
    import sqlite3
    import threading

    # SQLite counts an index in one step, which only an interrupt stops.
    stopped = threading.Event()

    def stop() -> None:
        stopped.set()
        conn.interrupt()

    limit = threading.Timer(limit_s, stop)
    limit.daemon = True
    limit.start()
    try:
        requests, copies = conn.execute(
            "SELECT (SELECT count(*) FROM requests),"
            " (SELECT count(*) FROM requests WHERE won = 0)").fetchone()
    except sqlite3.OperationalError:
        if stopped.is_set():
            return None
        raise
    finally:
        limit.cancel()
        limit.join()
    return requests, copies


def index_row(found: IndexOpen, *, now: float) -> Row:
    """`ok` with the last pass and the counts; `warn` for an offline archive lane, held
    rows or a stale index."""
    if found.conn is None:
        if found.problem is not None:
            return _unopened_row(found, "index", found.problem,
                                 "whether its counts are up to date is unknown")
        return Row(MODULE, "index", "ok", _NO_INDEX)
    begun = time.monotonic()
    status, problem = _status(found)
    if status is None:
        return Row(MODULE, "index", "warn", problem,
                   problem="The token index cannot be read, so whether its counts are up "
                           "to date is unknown",
                   fix_words=_INDEX_AGAIN, fix_command=list(_INDEX_COMMAND))
    left_s = max(INDEX_READ_S - (time.monotonic() - begun), COUNT_MIN_S)
    total = status.total
    problems = []
    kinds: list[str] = []
    for lane in status.rows:
        if lane["lane"].startswith("archive:") and lane.get("state") == "offline":
            kinds.append(_OFFLINE)
            why = lane.get("reason")
            problems.append(f"{lane['lane']} was offline on the last pass"
                            + (f" ({why})" if why else "")
                            + f"; its {lane['files']} files are kept")
    for lane in status.rows:
        if lane["held"]:
            reasons = sorted(lane["held_reasons"].items(), key=lambda kv: (-kv[1], kv[0]))
            said = "; ".join(f"{why} ({count})" for why, count in reasons[:REASONS_SHOWN])
            more = len(reasons) - REASONS_SHOWN
            if more > 0:
                said += f"; {more} more reason{'s' if more != 1 else ''}"
            kinds.append(_HELD)
            problems.append(f"{lane['lane']} holds {lane['held']} "
                            f"row{'s' if lane['held'] != 1 else ''}: {said}")
    last = total.get("last_pass")
    if last is None:
        problems.append("no pass has finished")
        kinds.append(_UNFINISHED)
        when = "no pass has finished"
    else:
        age = max(now - last, 0)
        when = f"last pass {_moment(last)} ({_ago(age)})"
        if age > INDEX_STALE_DAYS * _DAY:
            problems.append(f"the last pass is {_ago(age)}, past {INDEX_STALE_DAYS} days")
            kinds.append(_STALE)
    held = f"{_n(total['files'], 'file')} over {_n(total['lanes'], 'lane')}"
    left_out = f"{_n(total['excluded'], 'rollout')} left out as imported"
    counted = _requests_counted(found.conn, left_s)
    if counted is None:
        counts = (f"{held}, {left_out}; its requests were not counted, since reading the "
                  "index took too long this time")
    else:
        requests, copies = counted
        counts = (f"{_n(requests, 'request')} in {held}, {_n(copies, 'copy', 'copies')} "
                  f"counted once, {left_out}")
    if problems:
        problem, words = _index_problem(kinds)
        return Row(MODULE, "index", "warn", "; ".join(problems) + f". {when}: {counts}",
                   problem=problem, fix_words=words, fix_command=list(_INDEX_COMMAND))
    return Row(MODULE, "index", "ok", f"{when}: {counts}")


#: What the index row finds (`_index_problem`): an archive lane offline on the last pass,
#: rows held, no pass finished, and a last pass past `INDEX_STALE_DAYS`.
_OFFLINE, _HELD, _UNFINISHED, _STALE = "offline", "held", "unfinished", "stale"


def _index_problem(kinds: list[str]) -> tuple[str, str]:
    """The index row's sentence and the words of its fix, `moxi usage index`, for what it
    found, `kinds` (one entry per lane for the first two). One kind, or an offline lane
    with held rows, which is what the lane's rows then are, has a sentence of its own;
    more say the index may be incomplete or out of date. The words first ask for what
    an index pass can't do itself: each archive folder answering, each source readable."""
    found = set(kinds)
    first = []
    if _OFFLINE in found:
        first.append("make each archive folder answer, for example by connecting its drive")
    if _HELD in found:
        first.append("make each source the detail names readable")
    words = (f"{', and '.join(first)}, then index the sessions again"
             if first else _INDEX_AGAIN.lower())
    words = words[:1].upper() + words[1:]
    if found == {_OFFLINE} or found == {_OFFLINE, _HELD}:
        problem = ("An archive folder did not answer on the last pass, so its sessions' "
                   "counts are from before" if kinds.count(_OFFLINE) == 1 else
                   "Some archive folders did not answer on the last pass, so their "
                   "sessions' counts are from before")
    elif found == {_HELD}:
        problem = ("Some sessions could not be read on the last pass, so their counts are "
                   "from an earlier pass")
    elif found == {_UNFINISHED}:
        problem = "No pass over the sessions has finished, so the token counts may be short"
    elif found == {_STALE}:
        problem = ("The token index has not been brought up to date for over a week, so "
                   "recent tokens may be missing")
    else:
        problem = "The token index may be incomplete or out of date"
    return problem, words


def imports_row(found: IndexOpen) -> Row:
    """What the last pass learnt of Codex's imports file and import marks."""
    if found.conn is None:
        if found.problem is not None:
            return _unopened_row(found, "codex.imports", found.problem,
                                 "whether Codex rollouts are counted twice is unknown")
        return Row(MODULE, "codex.imports", "ok", "no pass has read Codex's rollouts yet")
    status, problem = _status(found)
    if status is None:
        return Row(MODULE, "codex.imports", "warn", problem,
                   problem="The token index cannot be read, so whether Codex rollouts are "
                           "counted twice is unknown",
                   fix_words=_INDEX_AGAIN, fix_command=list(_INDEX_COMMAND))
    lane = next((row for row in status.rows if row["lane"] == "codex"), None)
    if lane is None or lane.get("state") == "absent":
        return Row(MODULE, "codex.imports", "off", "no Codex rollouts here")
    reason = lane.get("imports_reason")
    path = lane.get("imports_path")
    where = f" ({path})" if path else ""
    imported = int(lane.get("imported") or 0)
    alone = int(lane.get("originator_only") or 0)
    problems = []
    unreadable = isinstance(reason, str) and reason.startswith("imports file unreadable")
    if unreadable:
        problems.append(f"the last pass could not read Codex's imports file{where}: "
                        f"{reason}; a rollout imported from elsewhere may be counted twice")
    if alone:
        problems.append(f"the last pass counted {alone} rollout{'s' if alone != 1 else ''} "
                        "whose only import mark is the desktop app's originator; any the "
                        "desktop app imported from elsewhere is counted twice")
    if problems:
        detail = "; ".join(problems)
        if unreadable and alone:
            return Row(MODULE, "codex.imports", "warn", detail,
                       problem="Some Codex rollouts may be counted twice, for the two "
                               "reasons the detail gives")
        if unreadable:
            return Row(MODULE, "codex.imports", "warn", detail,
                       problem="Codex's imports file could not be read, so an imported "
                               "rollout may be counted twice",
                       fix_words="Make Codex's imports file readable, then index the "
                                 "sessions again",
                       fix_command=list(_INDEX_COMMAND))
        return Row(MODULE, "codex.imports", "warn", detail,
                   problem=("A Codex rollout carries only the desktop app's import mark, "
                            "so it may be counted twice" if alone == 1 else
                            "Some Codex rollouts carry only the desktop app's import mark, "
                            "so they may be counted twice"))
    if reason == "imports file not found":
        return Row(MODULE, "codex.imports", "ok",
                   f"Codex has no imports file{where}: nothing was imported")
    return Row(MODULE, "codex.imports", "ok",
               f"{imported} rollout{'s' if imported != 1 else ''} left out as imported, "
               "by their turn ids or the imports file")


def points_row(found: IndexOpen, *, env: Mapping[str, str] | None = None) -> Row:
    """The accounts' plans and readers, and the evidence each window's rate has now."""
    import sqlite3

    import moxi.store

    from . import accounts, harnesses, points, readings, settings

    try:
        configured = accounts.all_accounts(settings.current(env), env=env)
    except ConfigError as exc:
        return Row(MODULE, "points", "warn",
                   f"usage's accounts cannot be read: {exc}",
                   problem="Usage's settings cannot be read, so the accounts' plans and "
                           "evidence are unknown",
                   fix_words=_CONFIG_WORDS, fix_command=_CONFIG_COMMAND)
    complete = sum(account.plan is not None and account.plan.complete
                   for account in configured)
    no_reader = sum(account.harness not in harnesses.LIMITS for account in configured)
    requests = 0
    if found.conn is not None:
        try:
            # The stored claims, not the `claimed` view, which numbers every request of
            # the index first. `+won` keeps SQLite on each file's primary key.
            requests = found.conn.execute(
                "SELECT count(*) FROM (SELECT 1 "
                "FROM files f CROSS JOIN requests r ON r.file_id = f.id "
                "WHERE f.usage_account_id IS NOT NULL AND +r.won = 1 LIMIT ?)",
                (ATTRIBUTED_MAX + 1,)).fetchone()[0]
        except sqlite3.Error as exc:
            return Row(MODULE, "points", "warn",
                       f"the account-attributed token evidence cannot be read: {exc}",
                       problem="The token index cannot be read, so how many tokens each "
                               "account's windows rest on is unknown",
                       fix_words=_INDEX_AGAIN, fix_command=list(_INDEX_COMMAND))
    windows = 0
    path = readings.path(env)
    if path.exists():
        try:
            conn = moxi.store.connect(path, create=False)
            try:
                version = conn.execute("PRAGMA user_version").fetchone()[0]
                if version > len(readings.STEPS):
                    return Row(
                        MODULE, "points", "warn",
                        f"the readings store is at schema version {version}, newer than "
                        f"this usage's {len(readings.STEPS)}",
                        problem="The readings store was written by a newer usage, so the "
                                "accounts' window readings are unknown",
                        fix_words=_UPGRADE_WORDS)
                windows = conn.execute(
                    "SELECT count(*) FROM readings WHERE usage_account_id IS NOT NULL "
                    "AND used_percent IS NOT NULL").fetchone()[0]
            finally:
                conn.close()
        except (moxi.store.StoreError, sqlite3.Error, OSError) as exc:
            return Row(MODULE, "points", "warn",
                       f"the passive calibration evidence cannot be read: {exc}",
                       problem="The readings store cannot be read, so the accounts' window "
                               "readings are unknown")
    counted = f"over {ATTRIBUTED_MAX:,}" if requests > ATTRIBUTED_MAX else requests
    return Row(
        MODULE, "points", "ok",
        f"{complete} of {len(configured)} accounts have complete plans, {no_reader} "
        f"{'has' if no_reader == 1 else 'have'} no usage reader; {counted} attributed "
        f"requests and {windows} attributed window readings (a window's rate collects "
        f"until {points.MIN_INTERVALS} complete intervals and {points.MIN_QUANTA:g} "
        "percentage points of movement)")


# --- marks ------------------------------------------------------------------------------

def marks_row(*, now: float, env: Mapping[str, str] | None = None) -> Row:
    """Sweep the marks files, the stop latches and the ceiling's markers past their ages,
    and count; of the kept marks files, count the sessions with a safety limit stamped,
    those whose size can't be read and those on an assumed window."""
    from . import marks
    from .settings import current

    try:
        settings = current(env)
        marks_days = float(settings["marks.max_age_days"])
        ceiling_days = float(settings["ceiling.max_age_days"])
    except ConfigError as exc:
        return Row(MODULE, "marks", "warn", f"usage's config cannot be read, so nothing "
                   f"was swept: {exc}",
                   problem="Usage's settings cannot be read, so no old marks were cleared",
                   fix_words=_CONFIG_WORDS, fix_command=_CONFIG_COMMAND)
    swept = marks.sweep(now=now, marks_days=marks_days, ceiling_days=ceiling_days, env=env)
    detail = (f"{_n(swept.kept, 'session')} with marks files kept; deleted "
              f"{_n(swept.marks, 'marks file')} and {_n(swept.stops, 'stop latch', 'stop latches')} "
              f"older than {_days(int(marks_days))} and the ceiling markers of {_n(swept.ceiling, 'agent')} older than "
              f"{_days(int(ceiling_days))}")
    from .safety import stamped_sessions

    stamped = stamped_sessions(env)
    if stamped.sessions:
        detail += (f"; {_n(stamped.sessions, 'session')} with a safety limit, "
                   f"{stamped.unreadable} whose size can't be read and "
                   f"{stamped.assumed} on an assumed window")
    if swept.problems:
        shown = "; ".join(swept.problems[:REASONS_SHOWN])
        return Row(MODULE, "marks", "warn", f"{detail}; could not delete: {shown}",
                   problem="Some old usage marks could not be deleted, so they are kept "
                           "for now")
    unset = ceiling_unset(settings, env=env)
    if unset is not None:
        return Row(MODULE, "marks", "warn", f"{detail}; {unset}",
                   problem="The worker ceiling is on, but a limit of 0 lets every call "
                           "through",
                   fix_words=f"Set both limits above 0: {CEILING_FIX}")
    return Row(MODULE, "marks", "ok", detail)


#: The two commands of the ceiling warning's fix, each with a number to fill in.
CEILING_FIX = ("moxi config set usage ceiling.warn_tokens <tokens> and "
               "moxi config set usage ceiling.hard_tokens <tokens>")


def ceiling_unset(settings: Any, *, env: Mapping[str, str] | None = None) -> str | None:
    """Why the worker ceiling runs with nothing to do, or None: it is on (by
    `ceiling.enabled`, or by turns' guard loader reporting `usage.ceiling` on) while
    `ceiling.warn_tokens` or `ceiling.hard_tokens` is 0, so it allows every call."""
    from .ceiling import GUARD_ID, SWITCH

    warn, hard = settings["ceiling.warn_tokens"], settings["ceiling.hard_tokens"]
    if warn > 0 and hard > 0:
        return None
    by = SWITCH if settings[SWITCH] else ceiling_on_in_turns(env)
    if by is None:
        return None
    zero = " and ".join(name for name, value in (("ceiling.warn_tokens", warn),
                                                 ("ceiling.hard_tokens", hard))
                        if value <= 0)
    return (f"the worker ceiling is on ({by}) but {zero} is 0, so it allows every "
            f"call; set both above 0, or turn {GUARD_ID} off")


def ceiling_on_in_turns(env: Mapping[str, str] | None = None) -> str | None:
    """What turned `usage.ceiling` on, as turns' guard loader reports it (`guards.run`,
    `ceiling.enabled` or both), or None when it is off, turns is absent or the loader can't
    be read.

    This reaches past turns' API: turns' public names (`moxi_turns`) offer no read of
    which guards are on, so it imports turns' guard loader, `moxi_turns.guards`, and
    reads `load(env=).get(id).by`. A failure there leaves `ceiling.enabled` as the only
    answer; the ceiling's tests run the real loader, so a rename fails them."""
    import importlib

    import moxi.modules

    from .ceiling import GUARD_ID, SWITCH

    if not moxi.modules.available("turns"):
        return None
    try:
        loader = importlib.import_module("moxi_turns.guards")
        found = loader.load(env=env).get(GUARD_ID)
    except Exception:  # noqa: BLE001 - a loader that can't be read leaves ceiling.enabled alone
        return None
    if found is None:
        return None
    said = {"list": "turns' guards.run", "switch": SWITCH}
    return " and ".join(said.get(b, b) for b in found.by)


# --- turns ------------------------------------------------------------------------------

#: What each event usage registers with turns is for.
TURNS_EVENTS = {
    "after-tool": "the warn-at mark, with its floor",
    "prompt": "the lines still waiting for the session",
    "turn": "a turn's end, for the crossing's reminder",
    "gone": "forgetting a session's fired marks",
    "usage": "Claude session limit reports",
    "codex_limits": "Codex limits from the app-server",
}


def turns_row() -> Row:
    """`off`, needing turns, when turns is not installed; else `ok`, naming what usage
    registers."""
    import moxi.modules

    if not moxi.modules.available("turns"):
        from .module import OPTIONAL

        return Row(MODULE, "turns", "off",
                   f"turns is not installed: {OPTIONAL['turns']} need turns", needs="turns")
    from .ceiling import GUARD_ID
    from .listeners import LISTENERS
    from .stop import GUARD_ID as STOP_ID

    said = []
    for row in LISTENERS:
        for event in row[0]:
            said.append(f"{event} ({TURNS_EVENTS.get(event, row[1])})")
    return Row(MODULE, "turns", "ok", "turns is installed; usage registers "
               + ", ".join(said) + f", and the guards {GUARD_ID} (the worker ceiling, "
               f"off until turned on) and {STOP_ID} (the stop, on in a session whose "
               "launch set a stop mark)")


# --- windows ----------------------------------------------------------------------------

def windows_row(*, now: float, env: Mapping[str, str] | None = None) -> Row:
    """Each main window a reader gives, and whether the store has read it.

    A window counts as read when the store holds a reading or a direct Claude answer
    for the harness's main limit and that duration inside `limits.history_days`. The
    detail names each unread window by harness. Missing and newer stores get a status
    message. An older store can be read when it has the columns a reading needs.
    """
    from . import readings

    try:
        days = readings.history_days(env)
    except ConfigError as exc:
        return Row(MODULE, "windows", "warn",
                   "usage's config cannot be read, so the windows cannot be "
                   f"checked: {exc}",
                   problem="Usage's settings cannot be read, so " + _WINDOWS_UNKNOWN,
                   fix_words=_CONFIG_WORDS, fix_command=_CONFIG_COMMAND)
    path = readings.path(env)
    if not path.exists():
        return Row(MODULE, "windows", "ok",
                   f"no readings store yet. {_windows_said(set(), days)}")
    found, problem = _windows_found(path, now=now, days=days)
    if problem is not None:
        return problem
    return Row(MODULE, "windows", "ok", _windows_said(found, days))


#: What the windows row can't tell when it can't read what it needs.
_WINDOWS_UNKNOWN = "which limit windows were read is unknown"


def _windows_found(path: Any, *, now: float,
                   days: float) -> tuple[set[tuple[str, str, int]], Row | None]:
    """Readings and direct answers for main windows inside the history cap, or a warn row."""
    import sqlite3

    import moxi.store

    from . import readings
    from .windows import CLAUDE, MAIN_LIMIT

    try:
        conn = moxi.store.connect(path, create=False)
    except (moxi.store.StoreError, sqlite3.Error, OSError) as exc:
        return set(), Row(MODULE, "windows", "warn",
                          f"the readings store {path} cannot be opened: {exc}",
                          problem="The readings store cannot be opened, so "
                                  + _WINDOWS_UNKNOWN)
    try:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        if version > len(readings.STEPS):
            return set(), Row(
                MODULE, "windows", "warn",
                f"the readings store {path} is at schema version {version}, newer "
                f"than this usage's {len(readings.STEPS)}, so which windows have "
                "been read cannot be said",
                problem="The readings store was written by a newer usage, so "
                        + _WINDOWS_UNKNOWN,
                fix_words=_UPGRADE_WORDS)
        names = {item[1] for item in conn.execute("PRAGMA table_info(readings)")}
        needed = {"harness", "limit_id", "window_minutes", "observed_at"}
        if not needed <= names:
            return set(), Row(
                MODULE, "windows", "warn",
                f"the readings store {path} is missing the columns a window reading "
                "needs, so which windows have been read cannot be said",
                problem="The readings store lacks what a window reading needs, so "
                        + _WINDOWS_UNKNOWN)
        oldest = readings.cutoff(now, days)
        rows = conn.execute(
            "SELECT DISTINCT harness, limit_id, window_minutes FROM readings "
            "WHERE observed_at >= ?", (oldest,)).fetchall()
        if conn.execute("PRAGMA table_info(claude_answers)").fetchone() is not None:
            rows.extend(conn.execute(
                "SELECT DISTINCT ?, ?, window_minutes FROM claude_answers "
                "WHERE fetched_at >= ?", (CLAUDE, MAIN_LIMIT[CLAUDE], oldest)))
    except sqlite3.Error as exc:
        return set(), Row(MODULE, "windows", "warn",
                          f"the readings store {path} cannot be read: {exc}",
                          problem="The readings store cannot be read, so "
                                  + _WINDOWS_UNKNOWN)
    finally:
        conn.close()
    read: set[tuple[str, str, int]] = set()
    for harness, limit_id, minutes in rows:
        if minutes is None:
            continue
        read.add((harness, limit_id, int(minutes)))
    return read, None


def _windows_said(read: set[tuple[str, str, int]], days: float) -> str:
    """The detail naming every main window and whether `read` holds it."""
    from .windows import FIVE_HOUR, MAIN_LIMIT, READERS, SEVEN_DAY

    minutes_of = {"5h": FIVE_HOUR, "7d": SEVEN_DAY}
    parts: list[str] = []
    for harness, keys in READERS.items():
        limit_id = MAIN_LIMIT[harness]
        for key in keys:
            if (harness, limit_id, minutes_of[key]) in read:
                parts.append(f"{harness} {key}: read")
            else:
                parts.append(f"{harness} {key}: not read in the last {days:g} days")
    return "; ".join(parts)


# --- notices ---------------------------------------------------------------------------

def notices_row(*, env: Mapping[str, str] | None = None) -> Row:
    """The notice timer's switch and every delivery state that needs attention."""
    from . import notices, settings

    try:
        current = settings.current(env)
        configured = settings.notices(current)
    except ConfigError as exc:
        return Row(MODULE, "notices", "warn",
                   f"usage's config cannot be read, so notices are unknown: {exc}",
                   problem="Usage's settings cannot be read, so whether limit notices are "
                           "sent is unknown",
                   fix_words=_CONFIG_WORDS, fix_command=_CONFIG_COMMAND)
    if not current["notices.enabled"]:
        return Row(MODULE, "notices", "off", "limit notices are off")
    comms, kind, why = _optional_module("comms", interface=4)
    if not comms:
        since = {_ABSENT: "comms is not installed", _OLD: "the installed comms is too old",
                 _BROKEN: "comms cannot be loaded"}[kind]
        return Row(MODULE, "notices", "warn",
                   f"notice firings are recorded but not sent: comms {why}",
                   problem=f"Limit notices are recorded but not sent, since {since}",
                   **_module_fix("comms", kind, ["moxi", "install", "usage", "--with",
                                                 "comms"]))
    cache, kind, why = _optional_module("cache", interface=1)
    if not cache:
        since = {_ABSENT: "cache is not installed", _OLD: "the installed cache is too old",
                 _BROKEN: "cache cannot be loaded"}[kind]
        return Row(MODULE, "notices", "warn",
                   f"comms has no cache check ({why}); a notice may wake a cold session",
                   problem=f"A notice may wake a session whose cache has gone cold, since "
                           f"{since}",
                   **_module_fix("cache", kind, ["moxi", "install", "cache"]))
    try:
        record = notices.read_record(env)
    except notices.NoticeRecordError as exc:
        return Row(MODULE, "notices", "warn", str(exc),
                   problem="Usage's record of limit notices cannot be read, so which were "
                           "sent is unknown")
    refused = _refused_firings(record)
    if refused:
        return Row(MODULE, "notices", "warn",
                   f"{_n(len(refused), 'notice send')} refused: "
                   + ", ".join(_firing_words(item) for item in refused[:REASONS_SHOWN]),
                   problem=("Comms refused a limit notice, so it did not reach its "
                            "recipient" if len(refused) == 1 else
                            "Comms refused some limit notices, so they did not reach "
                            "their recipients"),
                   fix_words=_COMMS_WORDS, fix_command=["moxi", "doctor", "comms"])
    unfinished = _unfinished_firings(record)
    if unfinished:
        named = ", ".join(
            _firing_words(item) + (f" ({why})" if (why := _unfinished_why(item)) else "")
            for item in unfinished[:REASONS_SHOWN])
        return Row(MODULE, "notices", "warn",
                   f"{_n(len(unfinished), 'notice firing')} has no outcome: " + named,
                   problem=("A limit notice has no outcome from comms, so whether it "
                            "arrived is unknown" if len(unfinished) == 1 else
                            "Some limit notices have no outcome from comms, so whether "
                            "they arrived is unknown"),
                   fix_words=_COMMS_WORDS, fix_command=["moxi", "doctor", "comms"])
    missing = [row for row in configured if not _reader_gives(row, env=env)]
    if missing:
        named = ", ".join(f"{row.harness} {row.window}" for row in missing[:REASONS_SHOWN])
        return Row(MODULE, "notices", "warn",
                   f"{named}: the configured window is not among the harness reader's "
                   "windows",
                   problem=("A notice row names a window its harness does not report, so "
                            "it never fires" if len(missing) == 1 else
                            "Some notice rows name windows their harness does not report, "
                            "so they never fire"),
                   fix_words="Correct the window of each notice row the detail names, in "
                             "usage's settings",
                   fix_command=_CONFIG_COMMAND)
    routes = [notices.tell_route(row) for row in configured if row.interrupt]
    check = getattr(comms, "check_tell_steering", None)
    if routes and callable(check):
        barred = [names for names in check(notices.MODULE, routes,
                                           timeout_s=NOTICE_STEERING_READ_S) if names]
        if barred:
            recipients = ", ".join(sorted({name for names in barred for name in names}))
            return Row(MODULE, "notices", "warn",
                       f"{_n(len(barred), 'notice row')} set to steer will wait "
                       f"for the turn to end for {recipients}",
                       problem="Some usage notices wait until the recipient's turn ends",
                       fix_words='Remove `interrupt` from the affected notice rows, or '
                                 'set `steered_by = "anyone"` for those agents whose '
                                 'sessions support mid-turn delivery')
    return Row(MODULE, "notices", "ok",
               f"notices are on with {_n(len(configured), 'row')} and "
               f"{_n(len(record['firings']), 'firing')} kept")


#: What `_optional_module` finds of a module usage's notices need, when they can't use it:
#: not installed, installed without the interface, or there but not loading.
_ABSENT, _OLD, _BROKEN = "absent", "old", "broken"
#: The words of a fix that shows comms' own doctor rows.
_COMMS_WORDS = "See what comms' own checks find"


def _optional_module(name: str, *, interface: int) -> tuple[Any, str | None, str]:
    """Module `name`'s API when it offers `interface`, else None with what is wrong with
    it (`_ABSENT`, `_OLD` or `_BROKEN`), and the words of the core's load either way. A
    module that is there and loads, but offers no `interface`, is `_OLD`."""
    from moxi import modules

    found = modules.load(name, interface=interface)
    if found.ok and found.api is not None:
        return found.api, None, "is available"
    base = modules.load(name)
    if base.state == modules.ABSENT:
        kind = _ABSENT
    elif base.ok and interface not in base.interfaces:
        kind = _OLD
    else:
        kind = _BROKEN
    return None, kind, found.reason or found.state


def _module_fix(name: str, kind: str, install: list[str]) -> dict[str, Any]:
    """The fix of a notices row whose module `name` is `kind`: installing it, `install`;
    upgrading it; or its own doctor rows."""
    if kind == _ABSENT:
        return {"fix_words": f"Install {name}", "fix_command": install}
    if kind == _OLD:
        return {"fix_words": f"Upgrade moxi-{name}"}
    return {"fix_words": f"See why {name} does not load", "fix_command": ["moxi", "doctor",
                                                                             name]}


def _reader_gives(row: Any, *, env: Mapping[str, str] | None) -> bool:
    """Whether the reader declares a main window or has reported another one."""
    from . import limits

    parsed = limits._window_limit(row.window)
    if parsed is None:
        return False
    minutes, limit_id = parsed
    if limit_id is None and row.window in ("5h", "7d"):
        return row.window in limits.windows(row.harness)
    if limit_id is None:
        limit_id = limits.MAIN_LIMIT.get(row.harness)
    if limit_id is None:
        return False
    return limits.window(row.harness, limit_id, minutes, env=env) is not None


def _deliveries(firing: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    return [value for name in ("delivery", "copy_delivery")
            if isinstance((value := firing.get(name)), Mapping)]


def _refused_firings(record: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    found = []
    for firing in record["firings"]:
        if any(send.get("state") == "refused"
               or any(word in ("refused", "blocked") for word in send.get("outcomes", []))
               for delivery in _deliveries(firing)
               for send in delivery.get("sends", [])):
            found.append(firing)
    return found


def _unfinished_firings(record: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    found = []
    for firing in record["firings"]:
        deliveries = _deliveries(firing)
        if not deliveries:
            found.append(firing)
            continue
        if any(not delivery.get("sends")
               and delivery.get("state") in ("trying", "sending", "incomplete")
               for delivery in deliveries):
            found.append(firing)
            continue
        if any(not send.get("outcomes") or send["outcomes"][0] is None
               for delivery in deliveries for send in delivery.get("sends", [])):
            found.append(firing)
    return found


def _unfinished_why(firing: Mapping[str, Any]) -> str:
    for delivery in _deliveries(firing):
        why = delivery.get("why")
        if why:
            return str(why)
    return ""


def _firing_words(firing: Mapping[str, Any]) -> str:
    return " ".join(str(firing.get(name, "?"))
                    for name in ("harness", "window", "kind"))


# --- text -------------------------------------------------------------------------------

def _date_epoch(date: Any) -> float | None:
    """A `YYYY-MM-DD` date's UTC midnight in epoch seconds, or None."""
    if not isinstance(date, str):
        return None
    try:
        day = datetime.date.fromisoformat(date)
    except ValueError:
        return None
    return float(calendar.timegm(day.timetuple()))


def _n(count: int, word: str, words: str | None = None) -> str:
    return f"{count} {word if count == 1 else (words or word + 's')}"


def _days(days: int) -> str:
    return _n(days, "day")


def _ago(seconds: float) -> str:
    if seconds < 3600:
        return f"{int(seconds // 60)}m ago"
    if seconds < _DAY:
        return f"{int(seconds // 3600)}h ago"
    return f"{_days(int(seconds // _DAY))} ago"


def _moment(epoch: float) -> str:
    from moxi import times

    return times.moment(epoch)


__all__ = ["rows", "model_rows", "snapshot_row", "unpriced_row", "index_row",
           "imports_row", "marks_row", "ceiling_unset",
           "ceiling_on_in_turns", "turns_row", "notices_row", "windows_row", "open_index", "IndexOpen",
           "MODULE"]
