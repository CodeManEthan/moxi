"""The `skills` report: how often each skill was loaded in the last 30 days, by whom, and
whether the count read every transcript in the window.

**The window.** The last `WINDOW_DAYS` days, today included, cut in the report's zone:
from the start of the day `WINDOW_DAYS - 1` days before today to the end of today.

**One load per skill per turn per agent.** The count reads the loads that hold their
key's claim (`loads.won`), whose outcome is not a failure (`ok` not 0), that are not
`unsure`, in files not left out as imported. It keeps one load per key `(harness, main
session, agent, turn, name)`: a load with no turn is a key of its own. Of the rows of one
key, the first by time, then by id, is the load: its time gives the day and the newest
time, its `via` the row it is counted under, and its folder the folder, or where it gave
none the first folder another row of the key gave. A key counts in the window when its
first load falls in it.

**The main session** a load counts toward is its file's: a Claude Code subagent's or
workflow agent's file carries its main session's id; any other file's `parent_session` is
followed while a file in the index holds that session, and the climb ends at the last
session found. A file that names no session counts as a session of its own, served as
`file:` and a digest of its lane, path and part, so the id stays the same when the index
is built again.

**Folders** are served spelled one way (`spell_dir`): `\\` read as `/`, a trailing `/`
dropped, and a path that starts with a drive letter lower-cased, so a page compares two
folders as written, without case on Windows.

**What was not read** (`missing`), each entry a code with its harness and a count or a
date, `complete` only when no code but `unsure` holds:

* `index`: no index yet, or one at another version (`read` gives it, with usage's note).
* `root`: a live lane not listed whole at the last pass: not `online`, or its listing
  named a folder it could not read (`count`, how many).
* `held`: rows of a live lane held for a reason other than a compressed replacement,
  whose file changed in the window (`count`).
* `unread`: no pass has run to its end, or the last pass started has not (it runs now,
  or stopped short), with no harness; or rows
  whose file changed in the window with `loads_read` below the version sessions serves
  (`count`).
* `old`: the last pass that ran to its end ended more than `OLD_AFTER_S` ago, or none has.
* `compressed`: Codex rollouts changed in the window that are compressed and whose
  session the index holds no row for (`count`).
* `kept`: Claude Code keeps fewer days than the window (`count`, its days, and `date`, the
  day the count runs from), or how long it keeps them can't be read (both null).
* `archived`: Codex rollouts in Codex's archive folder changed in the window (`count`).
* `unsure`: the records the count left out because it could not tell them, one entry
  per harness, name and folder (`count`): the records sessions hands as `unsure`, and the
  loads with no time, which no day can hold. It withholds a zero only from what it
  names.

A harness whose live lane is `absent` (no root on the machine, nothing held) has no
transcripts, so no code names it.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
from collections.abc import Iterable, Mapping
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import sqlite3

#: The days the count covers, today included.
WINDOW_DAYS = 30
#: How old the last pass may be before the count is `old`: the age at which usage's page
#: asks for a pass itself.
OLD_AFTER_S = 600
#: The days Claude Code keeps transcripts when `cleanupPeriodDays` is unset.
CLAUDE_UNSET_DAYS = 30
#: The harnesses whose skill loads the count reads, each from its live lane, in lane order.
#: Another harness may have a lane for its requests and no loads read from it.
LIVE = ("claude", "codex", "opencode")
#: The codes of `missing`, in the order they are listed.
CODES = ("index", "root", "held", "unread", "old", "compressed", "kept", "archived",
         "unsure")
#: The one code that leaves `complete` true.
UNSURE = "unsure"

_DRIVE = re.compile(r"^[A-Za-z]:(/|$)")


def spell_dir(path: str | None) -> str | None:
    """A folder spelled the one way a load's folder is served: `\\` as `/`, a trailing
    `/` dropped (not from `/` or `C:/` itself), and the whole path lower-cased when it
    starts with a drive letter. None stays None."""
    if not path:
        return None
    text = path.replace("\\", "/")
    while len(text) > 1 and text.endswith("/") and not re.fullmatch(r"[A-Za-z]:/", text):
        text = text[:-1]
    if _DRIVE.match(text):
        text = text.lower()
    return text


def window(zone: Any, now: float) -> tuple[list[dt.date], float, float]:
    """The window's days, oldest first, and its start and end in epoch seconds."""
    today = dt.datetime.fromtimestamp(now, zone.tzinfo).date() if zone.tzinfo is not None \
        else dt.datetime.fromtimestamp(now).date()  # noqa: MX7 -- the report window's machine-zone fallback
    days = [today - dt.timedelta(days=n) for n in range(WINDOW_DAYS - 1, -1, -1)]
    return days, zone.start_of(days[0]), zone.start_of(today + dt.timedelta(days=1))


# --- the count --------------------------------------------------------------------------

_LOADS_SQL = (
    "SELECT l.key, l.id, l.harness, l.name, l.dir, l.via, l.turn, l.agent, l.at,"
    " f.lane, f.path, f.part, f.kind, f.session_id, f.parent_session"
    " FROM loads l JOIN files f ON f.id = l.file_id"
    " WHERE l.won = 1 AND f.excluded IS NULL AND (l.ok IS NULL OR l.ok != 0)"
    " AND l.via != 'unsure' AND l.at IS NOT NULL AND l.at < :hi"
    " AND (l.at >= :lo OR l.turn IN ("
    "  SELECT turn FROM loads WHERE won = 1 AND turn IS NOT NULL"
    "  AND at >= :lo AND at < :hi))")


def _file_session(lane: str, path: str, part: str) -> str:
    """The session a file that names none counts as: `file:` and 16 hex digits of
    BLAKE2b over its lane, path and part, joined with NUL."""
    text = "\0".join((lane, path, part))
    return "file:" + hashlib.blake2b(text.encode("utf-8"), digest_size=8).hexdigest()


class _Sessions:
    """Each file's main session, from the files table."""

    def __init__(self, conn: sqlite3.Connection):
        self.held: set[tuple[str, str]] = set()
        self.parents: dict[tuple[str, str], str] = {}
        for harness, session_id, parent in conn.execute(
                "SELECT harness, session_id, parent_session FROM files"
                " WHERE session_id IS NOT NULL"):
            self.held.add((harness, session_id))
            if parent:
                self.parents.setdefault((harness, session_id), parent)

    def main(self, harness: str, row: Mapping[str, Any]) -> str:
        session = row["session_id"]
        if session is None:
            return _file_session(row["lane"], row["path"], row["part"])
        if harness == "claude" and row["kind"] in ("subagent", "workflow"):
            return session
        seen = {session}
        parent = row["parent_session"]
        while parent and (harness, parent) in self.held and parent not in seen:
            session = parent
            seen.add(session)
            parent = self.parents.get((harness, session))
        return session


def count(conn: sqlite3.Connection, zone: Any, *, now: float,
          ) -> tuple[list[dt.date], list[dict[str, Any]], list[dict[str, Any]]]:
    """The window's days, its rows and its main sessions (see the module's text).

    A row is `{harness, name, dir, via, counts, loads, last_at, in}`: one per harness,
    name, folder and `via` of the loads kept, `counts` one integer per day, `in` the
    indexes into the sessions of the main sessions that loaded it. Rows come most loads
    first; sessions as `{harness, session}`, sorted."""
    days, lo, hi = window(zone, now)
    sessions = _Sessions(conn)
    keys: dict[tuple, list[Mapping[str, Any]]] = {}
    mains: dict[tuple, str] = {}
    for row in conn.execute(_LOADS_SQL, {"lo": lo, "hi": hi}):
        harness = row["harness"]
        main = sessions.main(harness, row)
        key = ((harness, main, row["agent"], row["turn"], row["name"])
               if row["turn"] is not None else ("alone", row["key"]))
        keys.setdefault(key, []).append(row)
        mains[key] = main
    index = {day: n for n, day in enumerate(days)}
    grouped: dict[tuple, dict[str, Any]] = {}
    for key, found in keys.items():
        found.sort(key=lambda r: (r["at"], r["id"]))
        first = found[0]
        if first["at"] < lo:
            continue
        skill_dir = first["dir"] or next((r["dir"] for r in found[1:] if r["dir"]), None)
        spelled = spell_dir(skill_dir)
        group = grouped.setdefault(
            (first["harness"], first["name"], spelled, first["via"]),
            {"harness": first["harness"], "name": first["name"], "dir": spelled,
             "via": first["via"], "counts": [0] * len(days), "loads": 0, "last_at": None,
             "sessions": set()})
        day = _day(first["at"], zone)
        if day in index:
            group["counts"][index[day]] += 1
        group["loads"] += 1
        if group["last_at"] is None or first["at"] > group["last_at"]:
            group["last_at"] = first["at"]
        group["sessions"].add((first["harness"], mains[key]))
    every = sorted({pair for group in grouped.values() for pair in group["sessions"]})
    place = {pair: n for n, pair in enumerate(every)}
    rows = []
    for group in grouped.values():
        pairs = group.pop("sessions")
        group["in"] = sorted(place[pair] for pair in pairs)
        rows.append(group)
    rows.sort(key=lambda r: (-r["loads"], r["harness"], r["name"] or "", r["dir"] or "",
                             r["via"]))
    return days, rows, [{"harness": h, "session": s} for h, s in every]


def _day(at: float, zone: Any) -> dt.date:
    if zone.tzinfo is None:
        return dt.datetime.fromtimestamp(at).date()  # noqa: MX7 -- the report grouping's machine-zone fallback
    return dt.datetime.fromtimestamp(at, zone.tzinfo).date()


# --- what was not read ------------------------------------------------------------------

def entry(code: str, *, harness: str | None = None, count: int | None = None,
          date: str | None = None, note: str | None = None, name: str | None = None,
          skill_dir: str | None = None) -> dict[str, Any]:
    """One `missing` entry, every field present."""
    return {"code": code, "harness": harness, "count": count, "date": date, "note": note,
            "name": name, "dir": skill_dir}


def missing(conn: sqlite3.Connection, zone: Any, *, now: float, last_pass: float | None,
            loads_version: int, env: Mapping[str, str] | None = None,
            retention: Any = None) -> list[dict[str, Any]]:
    """Every `missing` entry but `index` (see the module's text), in `CODES` order.
    `retention` is sessions' `retention(env)` answer, asked when None."""
    from . import store
    from .index import REPLACED_BY

    _days, lo, hi = window(zone, now)
    lanes = _lanes(store.get_meta(conn, store.META_LANES))
    present = [h for h in LIVE if (lanes.get(h) or {}).get("state") != "absent"]
    found: list[dict[str, Any]] = []
    for harness in present:
        learnt = lanes.get(harness)
        if learnt is None:
            continue
        unreadable = learnt.get("unreadable") or []
        if learnt.get("state") != "online" or unreadable:
            found.append(entry("root", harness=harness, count=len(unreadable)))
    lo_ns = int(lo * 1e9)
    for harness, held in conn.execute(
            "SELECT harness, count(*) FROM files WHERE held IS NOT NULL AND lane IN"
            f" ({','.join('?' * len(LIVE))}) AND substr(held, 1, ?) != ? AND " + _CHANGED
            + " GROUP BY harness ORDER BY harness",
            (*LIVE, len(REPLACED_BY), REPLACED_BY, lo_ns, lo)):
        if harness in present:
            found.append(entry("held", harness=harness, count=held))
    started = store.get_meta(conn, store.META_PASS_STARTED)
    if last_pass is None or (started is not None and float(started) > last_pass):
        found.append(entry("unread"))
    for harness, behind in conn.execute(
            "SELECT harness, count(*) FROM files WHERE excluded IS NULL AND loads_read < ?"
            " AND " + _CHANGED + " GROUP BY harness ORDER BY harness",
            (loads_version, lo_ns, lo)):
        if harness in present:
            found.append(entry("unread", harness=harness, count=behind))
    if last_pass is None or now - last_pass > OLD_AFTER_S:
        found.append(entry("old"))
    if "codex" in present:
        times = (lanes.get("codex") or {}).get("compressed_unread") or []
        compressed = sum(1 for at in times if at is None or at >= lo)
        if compressed:
            found.append(entry("compressed", harness="codex", count=compressed))
    held_retention = None
    if "claude" in present or "codex" in present:
        if retention is None:
            from moxi_sessions import api as sessions

            retention = sessions.retention(env)
        # A harness with several accounts has an answer each, the environment's first, and
        # the live lanes read the environment's folder.
        held_retention = {}
        for item in retention:
            held_retention.setdefault(item.harness, item)
    if "claude" in present and held_retention is not None:
        kept = _kept(held_retention.get("claude"), zone, now)
        if kept is not None:
            found.append(kept)
    if "codex" in present and held_retention is not None:
        archive = getattr(held_retention.get("codex"), "archive", None)
        archived = _archived(archive, lo) if archive else 0
        if archived:
            found.append(entry("archived", harness="codex", count=archived))
    found.extend(unsure(conn, lo=lo, hi=hi))
    return found


#: A file changed in the window: its change time, else (an OpenCode session) its last
#: request, at or after the window's start; a row that knows neither may have.
_CHANGED = ("(CASE WHEN mtime_ns IS NOT NULL THEN mtime_ns >= ?"
            " ELSE (last_ts IS NULL OR last_ts >= ?) END)")


def _lanes(raw: str | None) -> dict[str, dict[str, Any]]:
    try:
        known = json.loads(raw) if raw else {}
    except ValueError:
        return {}
    if not isinstance(known, dict):
        return {}
    return {lane: value for lane, value in known.items() if isinstance(value, dict)}


def _kept(item: Any, zone: Any, now: float) -> dict[str, Any] | None:
    """`kept` for Claude Code, or None when it keeps the whole window. Unset is 30 days;
    a value that is not a whole number of days, 1 or more, or a file that can't be read,
    gives an entry with no count and no date."""
    if item is None:
        return None
    value = item.value
    if item.reason is None and value is None:
        value = CLAUDE_UNSET_DAYS
    if item.reason is not None or isinstance(value, bool) or not isinstance(value, int) \
            or value < 1:
        return entry("kept", harness="claude")
    if value >= WINDOW_DAYS:
        return None
    since = _day(now - value * 86_400, zone)
    return entry("kept", harness="claude", count=value, date=since.isoformat())


def _archived(archive_dir: str, lo: float) -> int:
    """How many rollouts under Codex's archive folder changed at or after `lo`, by one
    listing of names and times. A folder that can't be listed counts none."""
    count = 0
    try:
        for root, _dirs, names in os.walk(archive_dir):
            for name in names:
                if not name.startswith("rollout-"):
                    continue
                try:
                    if os.stat(os.path.join(root, name)).st_mtime >= lo:
                        count += 1
                except OSError:
                    continue
    except OSError:
        return 0
    return count


def unsure(conn: sqlite3.Connection, *, lo: float, hi: float) -> list[dict[str, Any]]:
    """The `unsure` entries: per harness, name and folder (spelled as served), how many
    records the count could not tell: `unsure` records whose time falls in the window or
    is not known, and loads (not failed) with no time."""
    counted: dict[tuple, int] = {}
    for harness, name, skill_dir in conn.execute(
            "SELECT l.harness, l.name, l.dir FROM loads l JOIN files f ON f.id = l.file_id"
            " WHERE l.won = 1 AND f.excluded IS NULL AND ("
            " (l.via = 'unsure' AND (l.at IS NULL OR (l.at >= ? AND l.at < ?)))"
            " OR (l.via != 'unsure' AND l.at IS NULL AND (l.ok IS NULL OR l.ok != 0)))",
            (lo, hi)):
        key = (harness, name, spell_dir(skill_dir))
        counted[key] = counted.get(key, 0) + 1
    return [entry(UNSURE, harness=h, name=n, skill_dir=d, count=c)
            for (h, n, d), c in sorted(counted.items(),
                                       key=lambda kv: (kv[0][0], kv[0][1] or "",
                                                       kv[0][2] or ""))]


def complete(found: Iterable[Mapping[str, Any]]) -> bool:
    """Whether the count read every transcript in the window: no code but `unsure`."""
    return all(item["code"] == UNSURE for item in found)


__all__ = ["WINDOW_DAYS", "OLD_AFTER_S", "CODES", "spell_dir", "window", "count",
           "missing", "unsure", "entry", "complete"]
