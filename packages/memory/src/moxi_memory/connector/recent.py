"""The `Recent sessions` section memory's provider gives the connector's `startup`.

A chat that calls `startup` with an identifier gets the list an agent on this machine
gets from memory's start lists: its own recent sessions, then its project's. It is read
from memory's session table alone (`table.agent_sessions`, `table.project_sessions`), so
a session the table holds is listed whatever harness ran it and wherever its transcript
came from.

* **Its own:** the rows whose identity is the identifier, from any project, newest first.
* **Its project's:** the project the projects list gives for the identifier, reached only
  through `moxi.modules.load("projects")` (memory's `projects` extra): the project of
  that key, else the only project that names the identifier as its lead or an associated
  agent. Its rows are those labelled with the root's label (`labels.project_label`),
  without the identifier's own: the project query asks for `table.MAX_ROWS` and drops
  every row whose identity is the identifier. With no such project, more than one that names the
  identifier, or no projects module, this half is left out.
* At most `SHOWN` lines: `HALF` of each, and what one half lacks goes to the other. Each
  line says whose it is and gives the id `read_session` opens: `yours: <id>, <time>`,
  with `, <line>` after it where sessions keeps a line for that session
  (`listing.read_descriptions`), or `<project>: <id>, <time>, <agent or harness>`. Times
  go through `moxi.times`.
* Every line passes the provider's chat redaction, removing the characters the
  connector's scrub removes between its two passes, a session's kept line within its own
  row's line. An own row with its kept line that comes back unscanned is redacted again
  without it, and shown so when that passes; a line that comes back unscanned is dropped
  and counted.
* The state store is opened read-only, and every step has the start listener's cap
  (`listener.ROW_WAIT` to open, `listener.QUERY_WAIT` for each query and for the projects
  lookup). That is five waits of 0.25 seconds, 1.25 seconds at worst. The kept lines are
  waited for `DESCRIPTIONS_WAIT_S` at most, and never past `DESCRIPTIONS_END_S` from the
  call's first line, under the 1.5 that `startup` waits; past those, `startup` shows the
  section as late. A line that is missing or late is left out of its row.
* The reading is `off`, showing nothing, before the provider has started, while the
  redaction can't run, with no store, with a store another version of memory wrote, with
  a store that didn't answer in time, and with no rows to show.

A chat has no session of its own here, so the lists leave none out (`NOBODY`). A chat that
calls `startup` again after its first session was stored sees that session in its list,
and the time shows it.
"""

from __future__ import annotations

import threading
import time
import unicodedata
from collections.abc import Callable, Mapping
from typing import Any

from .redaction import UNSCANNED, Gate, Off

#: The section's kind and title. The kind isn't one of the connector's `SECTION_KINDS`,
#: so `startup` shows it after every other section and cuts it first.
KIND = "sessions"
TITLE = "Recent sessions"
#: The most lines the section shows, and each half's share before the other fills up.
SHOWN = 4
HALF = 2
#: The most the section waits for the kept lines of the chat's own sessions, and the time
#: from the call's first line past which it doesn't wait for them, in seconds.
DESCRIPTIONS_WAIT_S = 0.2
DESCRIPTIONS_END_S = 1.4
#: The key the lists leave out: a chat has no session in the table, and no row has an
#: empty harness and id, so this one matches none.
NOBODY = ("", "")
#: Why a reading is off: fixed text, no data.
WHY_NOT_STARTED = "memory's provider hasn't started"
WHY_REDACTION = "secrets can't be checked"
WHY_NO_STORE = "memory has no session table yet"
WHY_OTHER_VERSION = "memory's session table was written by another version of memory"
WHY_LATE = "memory's session table didn't answer in time"
WHY_NO_ROWS = "no recent sessions"


def _visible(text: str) -> str:
    """`text` without the characters the connector's scrub removes: C0 controls but
    newline and tab, DEL, the C1 range and every format character."""
    return "".join(ch for ch in text
                   if not ((ord(ch) < 32 and ch not in "\n\t") or 127 <= ord(ch) < 160
                           or unicodedata.category(ch) == "Cf"))


def _bounded_call(fn: Callable[[], Any], seconds: float) -> tuple[bool, Any]:
    """`fn()` in a daemon thread, waited on at most `seconds`: (True, its answer), or
    (False, None) when it raised or ran longer. A call that runs longer finishes alone."""
    out: list[Any] = []

    def run() -> None:
        try:
            out.append(fn())
        except Exception:  # noqa: BLE001 - a lookup that fails costs only its half
            pass

    worker = threading.Thread(target=run, name="memory-recent-projects", daemon=True)
    worker.start()
    worker.join(max(0.0, seconds))
    return (True, out[0]) if out else (False, None)


def project_label(identifier: str) -> str | None:
    """The label of the one project the projects list gives for `identifier`: the
    project of that key, else the only one that names it as its lead or an associated
    agent; None for none, for more than one, or without the projects module."""
    from .. import labels, links

    link = links.projects()
    if not link.ready:
        return None
    api = link.api
    try:
        project = api.get(identifier)
    except api.NotFound:
        named = [p for p in api.list_projects() if identifier in p.agents]
        if len(named) != 1:
            return None
        project = named[0]
    return labels.project_label(project.root)


class Recent:
    """The section's read. `reading` is the connector's `Reading`, `env` gives the
    provider's environment (None before it starts), `gate` its redaction, and
    `projects` the lookup of an identifier's project label (a test hands in its own)."""

    def __init__(self, reading: Any, env: Callable[[], Mapping[str, str] | None],
                 gate: Gate, *, projects: Callable[[str], str | None] = project_label):
        self.reading = reading
        self.env = env
        self.gate = gate
        self.projects = projects

    def __call__(self, identifier: str) -> Any:
        started = time.monotonic()
        env = self.env()
        if env is None:
            return self.reading(state="off", why=WHY_NOT_STARTED)
        try:
            redact = self.gate.open()
        except Off:
            return self.reading(state="off", why=WHY_REDACTION)
        found = self._rows(identifier, env)
        if isinstance(found, str):
            return self.reading(state="off", why=found)
        own, label, theirs = found
        own_n = min(len(own), max(HALF, SHOWN - len(theirs)))
        theirs_n = min(len(theirs), SHOWN - own_n)
        if not own_n and not theirs_n:
            return self.reading(state="off", why=WHY_NO_ROWS)
        from .. import listing
        from ..clock import show

        descriptions: Mapping[tuple[str, str], str] = {}
        wait_s = min(DESCRIPTIONS_WAIT_S, started + DESCRIPTIONS_END_S - time.monotonic())
        if own_n and wait_s > 0:
            descriptions = listing.read_descriptions(
                [(r.harness, r.session_id) for r in own[:own_n]], timeout_s=wait_s)
        # Each line, and for an own row with a kept line the line without it.
        texts: list[tuple[str, str | None]] = []
        for r in own[:own_n]:
            bare = f"yours: {r.session_id}, {show(r.newest)}"
            line = descriptions.get((r.harness, r.session_id))
            texts.append((f"{bare}, {line}", bare) if line else (bare, None))
        texts += [(f"{label}: {r.session_id}, {show(r.newest)}, {r.identity or r.harness}",
                   None) for r in theirs[:theirs_n]]
        try:
            shown = []
            for text, bare in texts:
                got = redact(text, between=_visible)
                if got == UNSCANNED and bare is not None:
                    got = redact(bare, between=_visible)
                shown.append(got)
        except Exception:  # noqa: BLE001 - a redaction that fails shows nothing
            return self.reading(state="off", why=WHY_REDACTION)
        kept = tuple(line for line in shown if line != UNSCANNED)
        return self.reading(lines=kept, counts={"own": own_n, "project": theirs_n},
                            unscanned=len(shown) - len(kept))

    def _rows(self, identifier: str, env: Mapping[str, str]):
        """`(own, label, theirs)`, or the why of an off reading. A project query that
        doesn't answer in time leaves its half out and keeps the first."""
        import sqlite3

        from moxi import store

        from .. import listener, state, table

        late = (sqlite3.Error, state.Late)
        try:
            conn = store.connect_read_only(state.path(env), timeout_s=listener.ROW_WAIT)
        except store.StoreError:
            return WHY_NO_STORE
        except sqlite3.Error:
            return WHY_LATE
        try:
            try:
                with state.bounded(conn, listener.ROW_WAIT):
                    version = int(conn.execute("PRAGMA user_version").fetchone()[0])
            except late:
                return WHY_LATE
            if version != len(state.SCHEMA):
                return WHY_OTHER_VERSION
            try:
                with state.bounded(conn, listener.QUERY_WAIT):
                    own = table.agent_sessions(conn, identifier, NOBODY, limit=SHOWN)
            except late:
                return WHY_LATE
            ok, label = _bounded_call(lambda: self.projects(identifier),
                                      listener.QUERY_WAIT)
            theirs: list = []
            if ok and label:
                try:
                    with state.bounded(conn, listener.QUERY_WAIT):
                        found = table.project_sessions(
                            conn, label, NOBODY,
                            leave_out=[(r.harness, r.session_id) for r in own],
                            limit=table.MAX_ROWS)
                except late:
                    found = []
                theirs = [r for r in found if r.identity != identifier][:SHOWN]
            return own, label, theirs
        finally:
            conn.close()


__all__ = ["DESCRIPTIONS_END_S", "DESCRIPTIONS_WAIT_S", "HALF", "KIND", "NOBODY", "Recent",
           "SHOWN", "TITLE", "WHY_LATE",
           "WHY_NOT_STARTED", "WHY_NO_ROWS", "WHY_NO_STORE", "WHY_OTHER_VERSION",
           "WHY_REDACTION", "project_label"]
