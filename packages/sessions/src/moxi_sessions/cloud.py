"""sessions' list of cloud Claude Code sessions, and where their pulled copies live.

**Forms.** A cloud session is named `session_<suffix>`, `cse_<suffix>` or by its
`https://claude.ai/code/session_<suffix>` link with any query. `parse` checks the form
only (`FORM_RE`), keeps `session_<suffix>` as the session's key and the form as given,
and raises `Refused` for anything else, a share link included.

**The store.** Each session's merged copy is `<sessions data dir>/cloud/claude/sessions/
<store id>.jsonl`. `store_root()` is the folder laid out as Claude Code's projects root,
with the one project folder `sessions` (`STORE_PROJECT`), which `store_dir()` makes. The
store id (`store_id(key)`) is `uuid.uuid5` of `claude:<key>` under `NAMESPACE`: the same
for every form, every pull and every machine. `link(key)` is the session's claude.ai/code
link.

**The pull folder.** Pulls run in `<sessions state dir>/cloud-pull` (`pull_dir()`). A
transcript whose head names that folder as its `cwd` is a pull's copy, never a session:
`is_pull_copy(path)` says so, comparing resolved, case-folded paths, and every reader of a
Claude Code folder skips one. Claude Code writes a pull's copy into a project folder named
from the pull folder's path, so only a folder `may_hold_pull_copies(name)` can hold one.

**The list.** `<sessions state dir>/cloud.json` (`list_path()`), changed only under its
own lock through `moxi.files.update`, which is never held while a `claude` process runs.
`cloud_add(session, source=...)` records a session or adds a source to it, `entries()`
reads the list, `entry_for(session)` one session's entry, `by_store_id()` the entries by
store id, and `forget(key)` removes one entry. Each entry holds the session's key, the
form it was given, its sources, when it was recorded, its store id, its last pull and that
pull's answer and first error line, when a pull last brought a new line, its newest stored
line's time, its interval, its state (`STATES`), its counts of misses and failures in a
row, its gaps, how many lines are stored, and `repo`, the repository's name Claude Code
asked a checkout of. The list's `leftover` names a pull's copy the last pull couldn't
remove.

**The folder.** Once its copy is placed, an entry also holds `folder`, the folder its
repository is checked out in on this machine, which every stored line names as its `cwd`
(`""` when a look found none), and `folder_looked_at`, when its repository was last looked
for (`now_stamp`; `moxi_sessions.cloudpull.place_copies`). An entry without `folder` was
never placed: `new_entry` leaves it out, and the next look places it. The stop that holds every pull is no part of the list (`moxi_sessions.cloudstop`).
While `cloud.enabled` is off, `cloud_add` records nothing for a source no person types
(`UNTYPED_SOURCES`) and returns None.

**Hand-overs.** A session the connector's `startup` handed over also holds `handover_at`,
when `startup` last handed it over, and, once a newer session's hand-over made it the
previous one, `next_handover_at`, that hand-over's time (`HANDOVER_KEYS`; an entry without
them reads as none), and `identity` (`IDENTITY`), the identifier the call that gave its
newest hand-over named, the agent's name. `identity` is no key of `new_entry`: an entry
without it (one added by hand, by the cloud module, or written by an older sessions)
reads as no name, and nothing rewrites the list to add one.
`record_handover(session, at=..., identity=...)` records the id (source `startup`), its
hand-over and its name under one write of the list, and names the session that became the
previous one, which the caller pulls, and whether the entry's name changed.

"The previous one" is per identifier: a hand-over is compared only with the entries that
hold the same identifier. The previous session is the newest one before this hand-over
when it is the newest one, or this session itself when a newer hand-over is already
recorded (two hand-overs recorded out of order). The same session handed over again under
the same name moves only its own time; a previous session handed over again is no longer
previous. A session handed over under another identifier takes the newer one, and has a
new place among that identifier's sessions: the one before it there becomes previous,
also when it was the newest under its old identifier, whose entries are left as they are.
An entry without a name is nobody's previous session and has none itself: its hand-over
time is recorded, and nothing is pulled for it. A hand-over without a name leaves a stored
name as it is, and one at or before the entry's own hand-over (recorded late) changes
nothing, its name included.

**The account.** An entry a pull copied where the core's `accounts` setting has several
rows for Claude Code also holds `account` (`ACCOUNT`), the id of the account that held the
session, which later pulls ask alone (`moxi_sessions.cloudpull.pull_locked`). It is no key
of `new_entry`: an entry without it reads as no account, and its pull asks each account in
turn. Such a pull has one answer, and `after_pull` counts it once.

**Gaps.** A gap is turns no pull brought: `since` and `until`, the times of the lines on
either side of it (`since` None for a session whose start was never pulled), and
`found_at`. `lacks(entry)` says in words what a stored copy doesn't hold.

**Due.** `is_due(entry, now=...)` says whether the timer pulls a session now: a `new`,
`live` or `failing` one whose interval has passed since its last pull. `is_settled(entry,
now=..., settle_days=...)` says whether a session whose newest line is older than
`cloud.settle_days` turns `settled`; one not pulled since it was recorded or `revive`d
never does, so an id that reaches Moxi again is pulled at least once. `after_pull(entry,
answer, ...)` changes an entry for a
pull's answer: the interval starts at `INTERVAL_MIN_S`, doubles after each pull that
brought no new line up to `INTERVAL_MAX_S`, and goes back after one that did. Refusals in
a row (`MISSES`) set a session aside as `unpullable`, and each doubles the interval:
`IN_A_ROW` of one whose words name the session or the empty repository, `REFUSED_IN_A_ROW`
of any other, which a machine that is offline may give for hours. Three failures in a row
make a session `failing`, and an `ok` pull makes it `live`.
"""

from __future__ import annotations

import json
import os
import re
import uuid
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from pathlib import Path

from moxi import files, times
from moxi.paths import Layout

#: The namespace of every store id. Fixed: a store id must be the same on every machine.
NAMESPACE = uuid.UUID("6f3b5f63-8a43-5d0e-9b1c-2f4a7e1c0d55")
#: The forms Moxi can pull: a `session_` or `cse_` id.
FORM_RE = re.compile(r"^(session|cse)_([0-9A-Za-z]{16,64})$")
_LINK_RE = re.compile(r"^https://claude\.ai/code/(session_[0-9A-Za-z]{16,64})(?:[?#].*)?$")
LINK_PREFIX = "https://claude.ai/code/"
#: The harness whose cloud sessions are pulled, the list's one key.
HARNESS = "claude"
#: The store's one project folder, under `store_root()`.
STORE_PROJECT = "sessions"
LIST_NAME = "cloud.json"
LIST_FORMAT = 1
PULL_DIR_NAME = "cloud-pull"
PULL_LOCK_NAME = "cloud-pull.lock"
#: The core's folder of a module's logs, under its state dir, and the cloud copies' log.
LOGS_DIR_NAME = "logs"
LOG_NAME = "cloud.log"
#: The pull folder's name as Claude Code keeps it in the name of the project folder it
#: writes a pull's copy into. Claude Code makes that name from the folder's path, each
#: character but a letter or a digit turned to `-`, and shortens one longer than
#: `_PROJECT_NAME_CHARS` characters.
_PULL_PROJECT_PART = PULL_DIR_NAME.casefold()
_PROJECT_NAME_CHARS = 200

#: A session's states.
NEW = "new"
LIVE = "live"
SETTLED = "settled"
UNPULLABLE = "unpullable"
FAILING = "failing"
STATES = (NEW, LIVE, SETTLED, UNPULLABLE, FAILING)

#: A pull's answers (`moxi_sessions.cloudpull`).
OK = "ok"
NOT_FOUND = "not-found"
NO_HISTORY = "no-history"
NO_CHECKOUT = "no-checkout"
REFUSED = "refused"
FAILED = "failed"
#: Claude Code's refusals: no answer, no transcript, nothing run.
MISSES = (NOT_FOUND, NO_HISTORY, NO_CHECKOUT, REFUSED)

#: Where a session's id came from.
SOURCES = ("hand", "startup", "cloud-cli")
#: The sources no person types: `cloud_add` records them only while `cloud.enabled` is on.
UNTYPED_SOURCES = ("startup", "cloud-cli")
#: A session's hand-over keys: when `startup` last handed it over, and the time of the
#: newer session's hand-over that made it the previous one.
HANDOVER_AT = "handover_at"
NEXT_HANDOVER_AT = "next_handover_at"
HANDOVER_KEYS = (HANDOVER_AT, NEXT_HANDOVER_AT)
#: The key of the identifier the newest hand-over gave (the agent's name), when one did.
IDENTITY = "identity"
#: The key of the id of the account a pull found the session under, when it had several.
ACCOUNT = "account"

INTERVAL_MIN_S = 5 * 60
INTERVAL_MAX_S = 2 * 60 * 60
#: Refusals or failures in a row before a session turns `unpullable` or `failing`.
IN_A_ROW = 3
#: The same for a refusal whose words say nothing of the session: at doubling intervals,
#: about 15 hours.
REFUSED_IN_A_ROW = 12
#: How much of a head the pull-folder test reads before it gives up finding a `cwd`.
_HEAD_LINES = 40
_HEAD_BYTES = 256 * 1024

_LAYOUT = Layout("sessions")


class Refused(ValueError):  # noqa: N818 -- the package names its refusals by what they are
    """Not a cloud session id Moxi can pull."""

    def __init__(self, given: str):
        super().__init__(f"{given!r} is not a cloud session id Moxi can pull")
        self.given = given


#: The API's name for `Refused`.
CloudRefused = Refused


# --- forms and ids -------------------------------------------------------------------

def parse(session: str) -> tuple[str, str]:
    """The session's key (`session_<suffix>`) and the form it was given (`session`,
    `cse` or `link`). Raises `Refused` for any other form."""
    given = session.strip()
    hit = _LINK_RE.match(given)
    if hit:
        return hit.group(1), "link"
    hit = FORM_RE.match(given)
    if not hit:
        raise Refused(session)
    return f"session_{hit.group(2)}", hit.group(1)


def store_id(key: str) -> str:
    """The store id of the session `key`: a name-based UUID, the same on every machine."""
    return str(uuid.uuid5(NAMESPACE, f"{HARNESS}:{key}"))


def link(key: str) -> str:
    """The session's claude.ai/code link."""
    return LINK_PREFIX + key


# --- places --------------------------------------------------------------------------

def state_dir(env: Mapping[str, str] | None = None) -> Path:
    return _LAYOUT.state_dir(env)


def list_path(env: Mapping[str, str] | None = None) -> Path:
    """The list of cloud sessions, `<sessions state dir>/cloud.json`."""
    return state_dir(env) / LIST_NAME


def pull_dir(env: Mapping[str, str] | None = None) -> Path:
    """The folder every pull runs in."""
    return state_dir(env) / PULL_DIR_NAME


def pull_lock_path(env: Mapping[str, str] | None = None) -> Path:
    """The pull lock: one pull runs at a time."""
    return state_dir(env) / PULL_LOCK_NAME


def log_path(env: Mapping[str, str] | None = None) -> Path:
    """sessions' log of its cloud copies, `<sessions state dir>/logs/cloud.log`, the file
    a hand-over's child writes to; on macOS and Windows the `cloud` timer's log too."""
    return state_dir(env) / LOGS_DIR_NAME / LOG_NAME


def store_root(env: Mapping[str, str] | None = None) -> Path:
    """The store, laid out as Claude Code's projects root: `<data dir>/cloud/claude`."""
    return _LAYOUT.data_dir(env) / "cloud" / HARNESS


def store_dir(env: Mapping[str, str] | None = None, *, make: bool = False) -> Path:
    """The store's one project folder, made (private) when `make` is true."""
    path = store_root(env) / STORE_PROJECT
    if make:
        files.private_dir(path)
    return path


def store_path(sid: str, env: Mapping[str, str] | None = None) -> Path:
    """The stored copy of the session whose store id is `sid`."""
    return store_root(env) / STORE_PROJECT / f"{sid}.jsonl"


def _same_place(a: str | os.PathLike, b: str | os.PathLike) -> bool:
    try:
        left = os.path.normcase(os.path.realpath(a))
        right = os.path.normcase(os.path.realpath(b))
    except (OSError, ValueError):
        return False
    return left == right


def head_cwd(path: str | os.PathLike) -> str | None:
    """The `cwd` of the first line near a transcript's head that has one, or None."""
    try:
        with open(path, "rb") as fh:
            read = 0
            for count, raw in enumerate(fh):
                read += len(raw)
                if count >= _HEAD_LINES or read > _HEAD_BYTES:
                    return None
                try:
                    line = json.loads(raw)
                except ValueError:
                    continue
                if isinstance(line, dict) and isinstance(line.get("cwd"), str):
                    return line["cwd"]
    except OSError:
        return None
    return None


def is_pull_copy(path: str | os.PathLike, env: Mapping[str, str] | None = None) -> bool:
    """True when the transcript at `path` is a pull's copy: its head names the pull folder
    as its `cwd`, compared resolved and, where the system folds case, case-folded."""
    cwd = head_cwd(path)
    return cwd is not None and is_pull_cwd(cwd, env)


def may_hold_pull_copies(project_name: str) -> bool:
    """Whether a Claude Code project folder of this name can hold a pull's copy: its name
    holds the pull folder's, without regard to case, or is long enough to be shortened."""
    return (_PULL_PROJECT_PART in project_name.casefold()
            or len(project_name) > _PROJECT_NAME_CHARS)


def may_be_pull_project(project_name: str) -> bool:
    """Whether a project folder of this name may be the pull folder's own: its name holds
    the pull folder's, or it was shortened and the pull folder's path is long enough for
    that. It tells for a transcript whose head names no folder."""
    if _PULL_PROJECT_PART in project_name.casefold():
        return True
    return (len(project_name) > _PROJECT_NAME_CHARS
            and max(len(str(pull_dir())), len(os.path.realpath(pull_dir())))
            > _PROJECT_NAME_CHARS)


def is_pull_cwd(cwd: str, env: Mapping[str, str] | None = None) -> bool:
    """True when the folder `cwd` is the pull folder."""
    return _same_place(cwd, pull_dir(env))


# --- the list ------------------------------------------------------------------------

def now_stamp(now: float) -> str:
    """A stored machine stamp for `now`, epoch seconds."""
    return datetime.fromtimestamp(now, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")  # noqa: MX7 -- a stored machine stamp


def stamp_seconds(stamp: str | None) -> float | None:
    """Epoch seconds of a stored stamp, or None."""
    if not stamp:
        return None
    try:
        return datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def handover_stamp(at: datetime) -> str:
    """A stored hand-over stamp for `at`: UTC, to the microsecond, so two hand-overs in one
    second keep their order."""
    return at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")  # noqa: MX7 -- a stored machine stamp


def handover_moment(stamp: object) -> datetime | None:
    """The moment of a stored or given hand-over stamp, aware and in UTC, or None for
    anything that isn't one."""
    if not isinstance(stamp, str) or not stamp:
        return None
    try:
        at = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except ValueError:
        return None
    return at.astimezone(UTC) if at.tzinfo is not None else None


def _empty() -> dict:
    return {"format": LIST_FORMAT, "sessions": {HARNESS: {}}, "leftover": None}


def _load(data: bytes | None) -> dict:
    if not data:
        return _empty()
    try:
        doc = json.loads(data)
    except ValueError:
        return _empty()
    if not isinstance(doc, dict) or not isinstance(doc.get("sessions"), dict):
        return _empty()
    doc.setdefault("format", LIST_FORMAT)
    doc["sessions"].setdefault(HARNESS, {})
    doc.setdefault("leftover", None)
    return doc


def _dump(doc: dict) -> bytes:
    return (json.dumps(doc, indent=1, sort_keys=True) + "\n").encode()


def read_list(env: Mapping[str, str] | None = None) -> dict:
    """The whole list as stored (an empty one when there is none)."""
    try:
        return _load(list_path(env).read_bytes())
    except OSError:
        return _empty()


def entries(env: Mapping[str, str] | None = None) -> list[dict]:
    """Every session's entry, oldest recorded first."""
    rows = list(read_list(env)["sessions"][HARNESS].values())
    return sorted(rows, key=lambda e: (e.get("recorded_at") or "", e["key"]))


def cloud_sessions(env: Mapping[str, str] | None = None) -> list[dict]:
    """Every cloud session's entry: the API's name for `entries`."""
    return entries(env)


def entry_for(session: str, env: Mapping[str, str] | None = None) -> dict | None:
    """The entry of `session` in any form, or None. Raises `Refused` for a bad form."""
    key, _ = parse(session)
    return read_list(env)["sessions"][HARNESS].get(key)


def by_store_id(env: Mapping[str, str] | None = None) -> dict[str, dict]:
    """Every entry by its store id."""
    return {e["store_id"]: e for e in read_list(env)["sessions"][HARNESS].values()}


def change(fn: Callable[[dict], object], env: Mapping[str, str] | None = None) -> object:
    """Run `fn` on the list under the list lock and write what it leaves; returns what `fn`
    returned. Never call it while a `claude` process runs."""
    path = list_path(env)
    files.private_dir(path.parent)
    out: list[object] = []

    def apply(data: bytes | None) -> bytes:
        doc = _load(data)
        out.append(fn(doc))
        return _dump(doc)

    files.update(path, apply)
    return out[0]


def new_entry(key: str, form: str, source: str, now: float) -> dict:
    return {
        "key": key, "form": form, "sources": [source], "recorded_at": now_stamp(now),
        "store_id": store_id(key), "last_pull_at": None, "last_answer": None,
        "last_answer_line": None, "new_line_at": None, "newest_line_at": None,
        "interval_s": INTERVAL_MIN_S, "state": NEW, "misses": 0, "failures": 0,
        "gaps": [], "lines_stored": 0, "repo": None,
    }


def is_switched_off(source: str) -> bool:
    """True when `source` is one no person types (`UNTYPED_SOURCES`) and `cloud.enabled`
    is off. Raises `moxi.config.ConfigError` when the config can't be read."""
    if source not in UNTYPED_SOURCES:
        return False
    from . import settings

    return not settings.cloud_enabled()


def _added(doc: dict, key: str, form: str, source: str, when: float) -> dict:
    """The entry of `key` in `doc`, made when it isn't there, with `source` among its
    sources; a `settled` or `unpullable` one turns `live` again."""
    rows = doc["sessions"][HARNESS]
    entry = rows.get(key)
    if entry is None:
        entry = rows[key] = new_entry(key, form, source, when)
        return entry
    if source not in entry["sources"]:
        entry["sources"].append(source)
    if entry["state"] in (SETTLED, UNPULLABLE):
        revive(entry)
    return entry


def cloud_add(session: str, *, source: str, now: float | None = None,
              env: Mapping[str, str] | None = None) -> dict | None:
    """Record the cloud session `session` (an id in either form, or its link) as come from
    `source`, and return its entry. A session already listed gains the source; one that
    was `settled` or `unpullable` turns `live` again, since its id reached Moxi again.
    While `cloud.enabled` is off, a source no person types (`startup`, `cloud-cli`)
    records nothing, whatever its form, and the answer is None; `hand` records all the
    same. Raises `Refused` for a bad form, and keeps nothing then, and
    `moxi.config.ConfigError` when the switch can't be read for a source it covers."""
    if source not in SOURCES:
        raise ValueError(f"unknown source {source!r}")
    if is_switched_off(source):
        return None
    key, form = parse(session)
    when = datetime.now(UTC).timestamp() if now is None else now
    return change(lambda doc: dict(_added(doc, key, form, source, when)), env)


def identity_of(entry: Mapping) -> str | None:
    """The identifier `entry` holds (`IDENTITY`), or None for an entry without one."""
    name = entry.get(IDENTITY)
    return name if isinstance(name, str) and name.strip() else None


def record_handover(session: str, *, at: datetime, identity: str | None = None,
                    now: float | None = None, env: Mapping[str, str] | None = None
                    ) -> tuple[dict, str | None, bool] | None:
    """Record `session` as `startup` handed it over at `at` (source `startup`) for the
    identifier `identity` (None or blank for none), with its hand-over and its name, under
    one write of the list. Returns its entry, the key of the session this hand-over made
    the previous one, which the caller pulls, or None for none, and whether the entry's
    name changed (see the module's docs). While `cloud.enabled` is off it records nothing
    and returns None. Raises `Refused` for a bad form, and `moxi.config.ConfigError` when
    the switch can't be read."""
    if is_switched_off("startup"):
        return None
    key, form = parse(session)
    when = datetime.now(UTC).timestamp() if now is None else now
    moment = at.astimezone(UTC)
    name = identity if isinstance(identity, str) and identity.strip() else None

    def apply(doc: dict) -> tuple[dict, str | None, bool]:
        entry = _added(doc, key, form, "startup", when)
        previous, is_renamed = _hand_over(doc["sessions"][HARNESS], entry, moment, name)
        return dict(entry), previous, is_renamed

    return change(apply, env)


def _hand_over(rows: Mapping[str, dict], entry: dict, at: datetime,
               identity: str | None) -> tuple[str | None, bool]:
    """Set `entry`'s hand-over to `at`, and its name to `identity` when that is given,
    among `rows`; return the key of the session it made the previous one, or None, and
    whether the entry's name changed."""
    own = handover_moment(entry.get(HANDOVER_AT))
    if own is not None and own >= at:
        return None, False
    was = identity_of(entry)
    name = identity or was
    is_renamed = name != was
    if is_renamed:
        entry[IDENTITY] = name
    entry[HANDOVER_AT] = handover_stamp(at)
    if name is None:
        # Nobody's previous session, and none of its own.
        return None, False
    others = [(moment, other) for other in rows.values()
              if other is not entry and identity_of(other) == name
              if (moment := handover_moment(other.get(HANDOVER_AT))) is not None]
    if own is not None and not is_renamed and all(moment <= own for moment, _ in others):
        # It was its identifier's newest hand-over already: only its own time moves.
        entry.pop(NEXT_HANDOVER_AT, None)
        return None, False
    newer = [moment for moment, _ in others if moment > at]
    older = [(moment, other) for moment, other in others if moment <= at]
    if not newer:
        entry.pop(NEXT_HANDOVER_AT, None)
        if not older:
            return None, is_renamed
        _, previous = max(older, key=lambda pair: pair[0])
        previous[NEXT_HANDOVER_AT] = handover_stamp(at)
        return previous["key"], is_renamed
    entry[NEXT_HANDOVER_AT] = handover_stamp(min(newer))
    if older:
        # The session handed over just before this one now leads to this hand-over.
        _, before = max(older, key=lambda pair: pair[0])
        its_next = handover_moment(before.get(NEXT_HANDOVER_AT))
        if its_next is None or its_next > at:
            before[NEXT_HANDOVER_AT] = handover_stamp(at)
    return entry["key"], is_renamed


def revive(entry: dict) -> None:
    """Make a `settled` or `unpullable` session one the timer pulls again."""
    entry["state"] = LIVE if entry.get("lines_stored") else NEW
    entry["misses"] = 0
    entry["interval_s"] = INTERVAL_MIN_S
    entry["last_pull_at"] = None


def forget(key: str, env: Mapping[str, str] | None = None) -> dict | None:
    """Remove the entry `key` from the list; returns it, or None when it wasn't there."""
    return change(lambda doc: doc["sessions"][HARNESS].pop(key, None), env)


# --- due and states ------------------------------------------------------------------

def is_due(entry: Mapping, *, now: float) -> bool:
    """True when the timer pulls `entry` now."""
    if entry["state"] in (SETTLED, UNPULLABLE):
        return False
    last = stamp_seconds(entry.get("last_pull_at"))
    return last is None or now - last >= entry.get("interval_s", INTERVAL_MIN_S)


def is_settled(entry: Mapping, *, now: float, settle_days: int) -> bool:
    """True when `entry`'s newest stored line is older than `settle_days` and it has been
    pulled since it was recorded or made live again (`revive`), so a session whose id
    reached Moxi again is pulled once before it can settle."""
    if entry.get("last_pull_at") is None:
        return False
    newest = stamp_seconds(entry.get("newest_line_at"))
    return newest is not None and now - newest > settle_days * 86400


def after_pull(entry: dict, answer: str, *, now: float, line: str | None = None,
               new_lines: int = 0, newest_line_at: str | None = None,
               lines_stored: int | None = None, gap: dict | None = None,
               repo: str | None = None) -> None:
    """Change `entry` for a pull's `answer`: its last pull, interval, state and counts."""
    entry["last_pull_at"] = now_stamp(now)
    entry["last_answer"] = answer
    entry["last_answer_line"] = line
    if repo is not None:
        entry["repo"] = repo
    if gap is not None:
        entry["gaps"].append(gap)
    if answer == OK:
        entry["misses"] = entry["failures"] = 0
        entry["state"] = LIVE
        if lines_stored is not None:
            entry["lines_stored"] = lines_stored
        if newest_line_at:
            entry["newest_line_at"] = newest_line_at
        if new_lines:
            entry["new_line_at"] = now_stamp(now)
            entry["interval_s"] = INTERVAL_MIN_S
        else:
            entry["interval_s"] = min(entry["interval_s"] * 2, INTERVAL_MAX_S)
        return
    if answer in MISSES:
        entry["failures"] = 0
        entry["misses"] += 1
        entry["interval_s"] = min(entry["interval_s"] * 2, INTERVAL_MAX_S)
        if entry["misses"] >= (REFUSED_IN_A_ROW if answer == REFUSED else IN_A_ROW):
            entry["state"] = UNPULLABLE
        return
    entry["misses"] = 0
    entry["failures"] += 1
    if entry["failures"] >= IN_A_ROW:
        entry["state"] = FAILING
        entry["interval_s"] = INTERVAL_MAX_S


# --- what a copy lacks ---------------------------------------------------------------

NO_SUBAGENTS = ("A cloud copy never holds a subagent's own turns, only the call that "
                "started it and its report.")


def gaps_of(entry: Mapping) -> tuple[dict, ...]:
    """The gaps of `entry` as a row shows them: each one's `since`, `until` and
    `found_at`."""
    return tuple({name: gap.get(name) if isinstance(gap.get(name), str) else None
                  for name in ("since", "until", "found_at")}
                 for gap in entry.get("gaps") or () if isinstance(gap, dict))


def lacks(entry: Mapping) -> list[str]:
    """What the stored copy of `entry` doesn't hold, a sentence or two a line: its gaps,
    one line for them all, then the subagents' turns no copy holds."""
    gaps = gaps_of(entry)
    if not gaps:
        return [NO_SUBAGENTS]
    whole = f"The whole session is at {link(entry['key'])}."

    def shown(stamp) -> str:
        seconds = stamp_seconds(stamp)
        return "an unknown time" if seconds is None else times.moment(seconds)

    first = gaps[0]
    if first.get("since") is None:
        said = ("Copied from the cloud without its start: Claude Code had compacted this "
                f"session before Moxi first copied it, at {shown(first.get('found_at'))}. "
                "What it kept is a summary.")
    else:
        said = (f"Turns between {shown(first['since'])} and {shown(first.get('until'))} are "
                "missing: Claude Code compacted this session before Moxi copied them.")
    if len(gaps) > 1:
        said += f" There are {len(gaps)} such gaps in all."
    return [f"{said} {whole}", NO_SUBAGENTS]


def lacks_of(sid: str, env: Mapping[str, str] | None = None) -> list[str]:
    """`lacks` for the stored copy whose store id is `sid`; empty for any other session."""
    entry = by_store_id(env).get(sid)
    return [] if entry is None else lacks(entry)


__all__ = ["ACCOUNT", "CloudRefused", "FAILED", "FAILING", "FORM_RE", "HANDOVER_AT", "HANDOVER_KEYS",
           "HARNESS", "IDENTITY", "INTERVAL_MAX_S", "INTERVAL_MIN_S",
           "IN_A_ROW", "NO_CHECKOUT", "NO_SUBAGENTS", "REFUSED_IN_A_ROW", "LINK_PREFIX", "LIVE", "MISSES", "NAMESPACE", "NEW",
           "NEXT_HANDOVER_AT", "NOT_FOUND",
           "NO_HISTORY", "OK", "REFUSED", "Refused", "SETTLED", "SOURCES", "STATES",
           "STORE_PROJECT", "UNPULLABLE", "UNTYPED_SOURCES", "after_pull", "by_store_id", "change",
           "cloud_add", "cloud_sessions", "entries", "entry_for", "forget", "gaps_of",
           "handover_moment", "handover_stamp", "head_cwd", "identity_of", "is_due",
           "is_pull_copy", "is_pull_cwd", "is_settled", "is_switched_off", "lacks", "lacks_of",
           "link", "list_path", "log_path",
           "may_be_pull_project", "may_hold_pull_copies", "new_entry",
           "now_stamp", "parse", "pull_dir", "pull_lock_path", "read_list", "record_handover",
           "revive",
           "stamp_seconds", "state_dir", "store_dir", "store_id", "store_path",
           "store_root"]
