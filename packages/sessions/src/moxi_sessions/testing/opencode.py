"""`OpenCodeDb` and `OpenCode2Db`: an `opencode.db` with OpenCode 1.18.34's or 2.7.0's
tables, written fast.

    db = OpenCodeDb(data_root)
    s = db.session(title="fix the tests")
    s.user("run the tests")
    a = s.assistant(model=("opencode", "big-pickle"))
    a.step_start()
    a.reasoning("which suite?")
    a.tool("bash", {"command": "pytest -q"}, output="3 passed")
    a.step_finish(input_tokens=900, output=40, cache_read=1200)
    a.complete()
    path = db.write()

Rows are held until `write`, which writes every row added or changed since the last
write, and every delete, in one transaction with `synchronous=OFF`, so a test's database
costs no fsync per statement. A database built in several writes is how a test shows a
reader rows arriving: each `write` is one commit, as OpenCode's own writes are. Each
write that holds a row or a delete leaves the database and its `-wal` file a modification
time later than the write before it gave them, so a reader that compares sizes and times sees every write: a
filesystem's clock moves in steps (about 15 ms on Windows), and two writes inside one
step that leave the sizes alike would read as no change.

Every row gets the next time on the builder's clock (`start`, then `step` seconds apart),
in milliseconds as OpenCode writes them; `at=` (epoch seconds) sets a row's time instead.
Message and part ids grow with every row added, whatever its time, as OpenCode's do;
session ids shrink, as OpenCode's do. An assistant message's token and cost totals and its
session's totals are kept up to date as steps finish, the way OpenCode keeps them.

The database also holds an `account` and a `credential` table, as OpenCode's does, so a
test can show that a reader never reads them. Nothing is read from the environment.

`OpenCode2Db` writes OpenCode 2.7.0's store (`SCHEMA_2`: its `session_v2`,
`session_message`, `session_part` and `session_inbox` tables, column for column, with
their indexes), the same way:

    db = OpenCode2Db(data_root)
    s = db.session(title="fix the tests")
    s.user("run the tests")
    a = s.assistant()
    a.reasoning("which suite?")
    a.tool("shell", {"command": "pytest -q"}, output="3 passed")
    a.text("All green.")
    a.complete(input_tokens=900, output=40, cache_read=1200)
    s.idle()
    path = db.write()

Each message has its session's next `seq`, as OpenCode's do, and each part its message's
next `ordinal`. An assistant or compaction message's tokens and cost are added to its
session's totals, the way OpenCode keeps them. Given the path of a database `OpenCodeDb`
wrote, it adds its tables beside the 1.x ones, as a home where OpenCode 1 ran first has
both.
"""

from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path
from typing import Any

#: 2026-10-30T10:00:00Z, the default start of a builder's clock.
START = 1793354400.0

#: The OpenCode version a builder's sessions name when none is given.
VERSION = "1.18.34"

#: The provider and model a builder's messages name when none is given.
MODEL = ("opencode", "big-pickle")

#: OpenCode 1.18.34's `session`, `message` and `part` tables with their indexes, and two
#: tables standing for what a reader must never read.
SCHEMA = """
CREATE TABLE `session` (
  `id` text PRIMARY KEY, `project_id` text NOT NULL, `workspace_id` text, `parent_id` text,
  `slug` text NOT NULL, `directory` text NOT NULL, `path` text, `title` text NOT NULL,
  `version` text NOT NULL, `share_url` text, `summary_additions` integer,
  `summary_deletions` integer, `summary_files` integer, `summary_diffs` text,
  `metadata` text, `cost` real DEFAULT 0 NOT NULL,
  `tokens_input` integer DEFAULT 0 NOT NULL, `tokens_output` integer DEFAULT 0 NOT NULL,
  `tokens_reasoning` integer DEFAULT 0 NOT NULL,
  `tokens_cache_read` integer DEFAULT 0 NOT NULL,
  `tokens_cache_write` integer DEFAULT 0 NOT NULL, `revert` text, `permission` text,
  `agent` text, `model` text, `time_created` integer NOT NULL,
  `time_updated` integer NOT NULL, `time_compacting` integer, `time_archived` integer);
CREATE TABLE `message` (
  `id` text PRIMARY KEY, `session_id` text NOT NULL, `time_created` integer NOT NULL,
  `time_updated` integer NOT NULL, `data` text NOT NULL,
  CONSTRAINT `fk_message_session_id_session_id_fk` FOREIGN KEY (`session_id`)
    REFERENCES `session`(`id`) ON DELETE CASCADE);
CREATE TABLE `part` (
  `id` text PRIMARY KEY, `message_id` text NOT NULL, `session_id` text NOT NULL,
  `time_created` integer NOT NULL, `time_updated` integer NOT NULL, `data` text NOT NULL,
  CONSTRAINT `fk_part_message_id_message_id_fk` FOREIGN KEY (`message_id`)
    REFERENCES `message`(`id`) ON DELETE CASCADE);
CREATE INDEX `message_session_time_created_id_idx` ON `message`
  (`session_id`,`time_created`,`id`);
CREATE INDEX `part_message_id_id_idx` ON `part` (`message_id`,`id`);
CREATE INDEX `part_session_idx` ON `part` (`session_id`);
CREATE INDEX `session_parent_idx` ON `session` (`parent_id`);
CREATE TABLE `account` (`id` text PRIMARY KEY, `email` text);
CREATE TABLE `credential` (`id` text PRIMARY KEY, `secret` text);
INSERT INTO `account` VALUES ('acc_test', 'someone@example.invalid');
INSERT INTO `credential` VALUES ('cred_test', 'NOT-A-REAL-SECRET');
"""

_COLUMNS = {
    "session": ("id", "project_id", "parent_id", "slug", "directory", "title", "version",
                "cost", "tokens_input", "tokens_output", "tokens_reasoning",
                "tokens_cache_read", "tokens_cache_write", "revert", "agent", "model",
                "time_created", "time_updated", "time_compacting"),
    "message": ("id", "session_id", "time_created", "time_updated", "data"),
    "part": ("id", "message_id", "session_id", "time_created", "time_updated", "data"),
}

_TOTALS = {"tokens_input": "input", "tokens_output": "output",
           "tokens_reasoning": "reasoning"}


def tokens(*, input_tokens: int = 0, output: int = 0, reasoning: int = 0, cache_read: int = 0,
           cache_write: int = 0) -> dict:
    """A `tokens` object as OpenCode writes one: the five classes apart, and `total`
    adding all five."""
    return {"total": input_tokens + output + reasoning + cache_read + cache_write,
            "input": input_tokens, "output": output, "reasoning": reasoning,
            "cache": {"write": cache_write, "read": cache_read}}


class OpenCodeDb:
    """`<root>/<name>`, an OpenCode database. Nothing touches the disk until `write`."""

    def __init__(self, root: str | Path, *, name: str = "opencode.db",
                 start: float = START, step: float = 1.0, wal: bool = True):
        self.path = Path(root) / name
        self.clock = int(start * 1000)
        self.step = int(step * 1000)
        self.wal = wal
        self.rows: dict[str, dict[str, dict[str, Any]]] = {t: {} for t in _COLUMNS}
        self._dirty: dict[tuple[str, str], None] = {}
        self._deleted: list[tuple[str, str]] = []
        self._serial = 0
        self._newest = self.clock
        self._unsummed: set[str] = set()
        self.sessions: dict[str, OpenCodeSession] = {}
        self._mtimes: dict[Path, int] = {}

    # -- the clock and ids -----------------------------------------------------------

    def tick(self, at: float | None = None) -> int:
        """The next time on the clock in milliseconds, or `at` (epoch seconds)."""
        if at is not None:
            return round(at * 1000)
        now = self.clock
        self.clock += self.step
        return now

    def mint(self, prefix: str, ms: int) -> str:
        """A new id: growing for messages and parts, shrinking for sessions."""
        self._serial += 1
        self._newest = max(self._newest, ms)
        stamp = (2 ** 48 - 1 - self._newest) if prefix == "ses" else self._newest
        return f"{prefix}_{stamp:012x}{self._serial:014d}"

    # -- rows ------------------------------------------------------------------------

    def put(self, table: str, row: dict[str, Any]) -> None:
        """Add or replace a row as given, to be written by the next `write`."""
        self.rows[table][row["id"]] = row
        self._dirty[(table, row["id"])] = None

    def session(self, *, title: str = "a session", work_dir: str = "/work/project",
                parent: str | None = None, agent: str | None = "build",
                model: tuple[str, str] | None = MODEL, raw_model: Any = ...,
                version: str = VERSION, revert: str | None = None,
                totals: dict[str, Any] | None = None,
                at: float | None = None) -> OpenCodeSession:
        """A session row. `model` is written as OpenCode writes it; `raw_model` writes the
        column's text as given (None for a null). `totals` fixes the token and cost
        columns (keys as in the table, such as `tokens_input` and `cost`) instead of
        adding them up from the messages."""
        ms = self.tick(at)
        sid = self.mint("ses", ms)
        if raw_model is ...:
            raw_model = None if model is None else json.dumps(
                {"id": model[1], "providerID": model[0], "variant": "default"},
                separators=(",", ":"))
        row = {"id": sid, "project_id": "global", "parent_id": parent, "slug": "a-session",
               "directory": work_dir, "title": title, "version": version, "cost": 0,
               "tokens_input": 0, "tokens_output": 0, "tokens_reasoning": 0,
               "tokens_cache_read": 0, "tokens_cache_write": 0, "revert": revert,
               "agent": agent, "model": raw_model, "time_created": ms, "time_updated": ms,
               "time_compacting": None}
        self.put("session", row)
        handle = OpenCodeSession(self, sid, fixed=totals)
        self.sessions[sid] = handle
        handle.sum()
        return handle

    def delete(self, message_id: str) -> None:
        """Delete a message and its parts at the next `write`, as a revert does."""
        message = self.rows["message"].pop(message_id)
        for pid in [pid for pid, part in self.rows["part"].items()
                    if part["message_id"] == message_id]:
            del self.rows["part"][pid]
            self._dirty.pop(("part", pid), None)
        self._dirty.pop(("message", message_id), None)
        self._deleted.append(("message", message_id))
        self.sessions[message["session_id"]].sum()

    def delete_session(self, session_id: str) -> None:
        """Delete a session, its messages and their parts at the next `write`."""
        for mid in [mid for mid, m in self.rows["message"].items()
                    if m["session_id"] == session_id]:
            self.delete(mid)
        self.rows["session"].pop(session_id)
        self._dirty.pop(("session", session_id), None)
        self._deleted.append(("session", session_id))

    # -- writing ---------------------------------------------------------------------

    def write(self) -> Path:
        """Write every row added or changed since the last write, and every delete, in
        one transaction. Creates the database on the first write. Returns its path."""
        for sid in sorted(self._unsummed):
            if sid in self.sessions and sid in self.rows["session"]:
                self.sessions[sid].sum_now()
        self._unsummed.clear()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        new = not self.path.exists()
        wrote = bool(self._dirty or self._deleted)
        conn = sqlite3.connect(self.path, isolation_level=None)
        try:
            conn.execute("PRAGMA synchronous=OFF")
            if new and self.wal:
                conn.execute("PRAGMA journal_mode=WAL")
            self._schema(conn, new=new)
            conn.execute("BEGIN")
            self._rows(conn)
            conn.execute("COMMIT")
        finally:
            conn.close()
        self._dirty.clear()
        self._deleted.clear()
        if wrote:
            self._later()
        return self.path

    def _schema(self, conn: sqlite3.Connection, *, new: bool) -> None:
        """Create the tables in a new database."""
        if new:
            conn.executescript(SCHEMA)

    def _rows(self, conn: sqlite3.Connection) -> None:
        """Every delete, then every row added or changed."""
        for table, rid in self._deleted:
            if table == "message":
                conn.execute("DELETE FROM part WHERE message_id = ?", (rid,))
            conn.execute(f"DELETE FROM {table} WHERE id = ?", (rid,))
        for table, rid in self._dirty:
            cols = _COLUMNS[table]
            row = self.rows[table][rid]
            sets = ", ".join(f"{c} = excluded.{c}" for c in cols if c != "id")
            conn.execute(
                f"INSERT INTO {table} ({', '.join(cols)}) VALUES "
                f"({', '.join('?' * len(cols))}) ON CONFLICT(id) DO UPDATE SET {sets}",
                tuple(row[c] for c in cols))

    def _later(self) -> None:
        """Give the database and its log a modification time past the last write's
        where the filesystem's clock didn't move one."""
        for path in (self.path, self.path.with_name(self.path.name + "-wal")):
            try:
                st = os.stat(path)
            except FileNotFoundError:
                continue
            last = self._mtimes.get(path)
            mtime_ns = st.st_mtime_ns
            if last is not None and mtime_ns <= last:
                mtime_ns = last + 1_000_000
                os.utime(path, ns=(st.st_atime_ns, mtime_ns))
            self._mtimes[path] = mtime_ns


class OpenCodeSession:
    """One session's rows. Methods that add a message return its handle."""

    def __init__(self, db: OpenCodeDb, session_id: str, *, fixed: dict | None = None):
        self.db = db
        self.id = session_id
        self.fixed = fixed
        self.last_user: str | None = None

    @property
    def row(self) -> dict[str, Any]:
        return self.db.rows["session"][self.id]

    def update(self, *, at: float | None = None, **columns: Any) -> None:
        """Set columns of the session row (`revert`, `title`, ...) and stamp it."""
        row = dict(self.row)
        row.update(columns)
        row["time_updated"] = self.db.tick(at)
        self.db.put("session", row)

    def sum(self) -> None:
        """Mark the session's totals to be added up again at the next write."""
        self.db._unsummed.add(self.id)

    def sum_now(self) -> None:
        """Add the session's totals up from its assistant messages, as OpenCode does."""
        row = dict(self.row)
        if self.fixed is not None:
            row.update(self.fixed)
        else:
            for column in ("cost", *_TOTALS, "tokens_cache_read", "tokens_cache_write"):
                row[column] = 0
            for message in self.db.rows["message"].values():
                if message["session_id"] != self.id:
                    continue
                data = json.loads(message["data"]) if _is_json(message["data"]) else None
                if not isinstance(data, dict) or data.get("role") != "assistant":
                    continue
                t = data.get("tokens") or {}
                for column, key in _TOTALS.items():
                    row[column] += t.get(key, 0)
                row["tokens_cache_read"] += (t.get("cache") or {}).get("read", 0)
                row["tokens_cache_write"] += (t.get("cache") or {}).get("write", 0)
                row["cost"] += data.get("cost", 0)
        if row != self.row:
            self.db.put("session", row)

    def child(self, **kw: Any) -> OpenCodeSession:
        """A child session of this one, as a subagent's task makes."""
        kw.setdefault("agent", "general")
        return self.db.session(parent=self.id, **kw)

    def message(self, data: dict | str, *, at: float | None = None,
                cls: type[OpenCodeMessage] | None = None) -> OpenCodeMessage:
        """A message row holding `data` as given: a dict is written as JSON, a string as
        it is (a row that will not decode, say)."""
        ms = self.db.tick(at)
        mid = self.db.mint("msg", ms)
        if isinstance(data, dict):
            data = {**data}
            data.setdefault("time", {"created": ms})
        self.db.put("message", {"id": mid, "session_id": self.id, "time_created": ms,
                                "time_updated": ms, "data": _dump(data)})
        return (cls or OpenCodeMessage)(self, mid)

    def user(self, text: str | None = "Hello.", *, model: tuple[str, str] | None = MODEL,
             raw_model: Any = ..., agent: str = "build",
             at: float | None = None) -> OpenCodeMessage:
        """A user message with one text part (none for `text=None`), the part at the
        message's time when `at` is given. `model` is the pair it asks for; `raw_model`
        writes the `model` key as given."""
        data: dict[str, Any] = {"role": "user", "agent": agent}
        if raw_model is not ...:
            data["model"] = raw_model
        elif model is not None:
            data["model"] = {"providerID": model[0], "modelID": model[1]}
        data["summary"] = {"diffs": []}
        message = self.message(data, at=at)
        self.last_user = message.id
        if text is not None:
            message.text(text, at=at)
        return message

    def assistant(self, *, model: tuple[str, str] = MODEL, agent: str = "build",
                  mode: str | None = None, parent: str | None = None,
                  summary: bool | None = None, error: dict | None = None,
                  at: float | None = None) -> OpenCodeAssistant:
        """An assistant message answering `parent` (default: the last user message),
        with no steps yet and not completed."""
        data: dict[str, Any] = {
            "parentID": parent if parent is not None else self.last_user,
            "role": "assistant", "mode": mode or agent, "agent": agent,
            "path": {"cwd": self.row["directory"], "root": "/"},
            "cost": 0, "tokens": tokens(), "modelID": model[1], "providerID": model[0]}
        if summary is not None:
            data["summary"] = summary
        if error is not None:
            data["error"] = error
        message = self.message(data, at=at, cls=OpenCodeAssistant)
        return message  # type: ignore[return-value]


class OpenCodeMessage:
    """One message's row and its parts. Methods that add a part return its id."""

    def __init__(self, session: OpenCodeSession, message_id: str):
        self.session = session
        self.db = session.db
        self.id = message_id

    @property
    def row(self) -> dict[str, Any]:
        return self.db.rows["message"][self.id]

    @property
    def data(self) -> dict[str, Any]:
        return json.loads(self.row["data"])

    def update(self, changes: dict[str, Any] | None = None, *,
               at: float | None = None) -> int:
        """Merge `changes` into the message's data and stamp the row. Returns the
        stamp."""
        return self._update(changes, self.db.tick(at))

    def _update(self, changes: dict[str, Any] | None, ms: int) -> int:
        row = dict(self.row)
        if changes:
            row["data"] = _dump({**json.loads(row["data"]), **changes})
        row["time_updated"] = ms
        self.db.put("message", row)
        self.session.sum()
        return row["time_updated"]

    def part(self, data: dict | str, *, at: float | None = None) -> str:
        """A part row holding `data` as given (a string is written as it is)."""
        return self._part(data, self.db.tick(at))

    def _part(self, data: dict | str, ms: int) -> str:
        pid = self.db.mint("prt", ms)
        self.db.put("part", {"id": pid, "message_id": self.id,
                             "session_id": self.session.id, "time_created": ms,
                             "time_updated": ms, "data": _dump(data)})
        return pid

    def update_part(self, part_id: str, changes: dict[str, Any] | None = None, *,
                    at: float | None = None) -> int:
        """Merge `changes` into a part's data and stamp the row. Returns the stamp."""
        row = dict(self.db.rows["part"][part_id])
        if changes:
            row["data"] = _dump({**json.loads(row["data"]), **changes})
        row["time_updated"] = self.db.tick(at)
        self.db.put("part", row)
        return row["time_updated"]

    def text(self, text: str = "Done.", *, synthetic: bool | None = None,
             at: float | None = None) -> str:
        """A text part. `synthetic` sets OpenCode's mark for a part it added itself; None
        leaves the key out, as OpenCode does for text the person or the model wrote."""
        ms = self.db.tick(at)
        data: dict[str, Any] = {"type": "text", "text": text,
                                "time": {"start": ms, "end": ms}}
        if synthetic is not None:
            data["synthetic"] = synthetic
        return self._part(data, ms)


class OpenCodeAssistant(OpenCodeMessage):
    """An assistant message: its steps, thoughts, tool calls and completion."""

    def step_start(self, *, at: float | None = None) -> str:
        return self.part({"type": "step-start"}, at=at)

    def step_finish(self, *, input_tokens: int = 0, output: int = 0, reasoning: int = 0,
                    cache_read: int = 0, cache_write: int = 0, cost: float = 0,
                    reason: str = "stop", at: float | None = None) -> str:
        """Finish the open step with its tokens and cost, and add them to the message's
        and the session's totals, as OpenCode does when a step ends."""
        used = tokens(input_tokens=input_tokens, output=output, reasoning=reasoning,
                      cache_read=cache_read, cache_write=cache_write)
        pid = self.part({"reason": reason, "type": "step-finish", "tokens": used,
                         "cost": cost}, at=at)
        data = self.data
        total = data.get("tokens") or tokens()
        merged = tokens(input_tokens=total["input"] + input_tokens, output=total["output"] + output,
                        reasoning=total["reasoning"] + reasoning,
                        cache_read=total["cache"]["read"] + cache_read,
                        cache_write=total["cache"]["write"] + cache_write)
        self._update({"tokens": merged, "cost": data.get("cost", 0) + cost},
                     self.db.rows["part"][pid]["time_created"])
        return pid

    def step(self, *, text: str | None = None, **used: Any) -> tuple[str, str]:
        """One whole step: its start, a text part when given, its finish. Returns the
        start and finish part ids."""
        start = self.step_start()
        if text is not None:
            self.text(text)
        return start, self.step_finish(**used)

    def reasoning(self, text: str = "Thinking it over.", *,
                  at: float | None = None) -> str:
        ms = self.db.tick(at)
        return self._part({"type": "reasoning", "text": text,
                           "time": {"start": ms, "end": ms}}, ms)

    def tool(self, name: str = "bash", tool_input: dict | None = None, *,
             output: str | None = "", status: str = "completed", error: str | None = None,
             metadata: dict | None = None, call_id: str | None = None,
             at: float | None = None) -> str:
        """A tool part. `status` is OpenCode's (`pending`, `running`, `completed`,
        `error`); `output` is written only for `completed`, `error` only for `error`."""
        ms = self.db.tick(at)
        state: dict[str, Any] = {"status": status,
                                 "input": tool_input if tool_input is not None else {}}
        if status == "completed":
            state.update(output=output if output is not None else "",
                         metadata=metadata if metadata is not None else {},
                         title=name, time={"start": ms, "end": ms})
        elif status == "error":
            state.update(error=error or "failed", time={"start": ms, "end": ms})
            if metadata is not None:
                state["metadata"] = metadata
        elif status == "running":
            state.update(time={"start": ms})
            if metadata is not None:
                state["metadata"] = metadata
        self.db._serial += 1
        return self._part({"type": "tool", "tool": name,
                           "callID": call_id or f"call_{self.db._serial:024d}",
                           "state": state}, ms)

    def complete(self, finish: str = "stop", *, at: float | None = None) -> int:
        """Mark the message completed (`time.completed`, `finish`) and stamp it."""
        ms = self.db.tick(at)
        data = self.data
        return self._update({"time": {**data.get("time", {}), "completed": ms},
                             "finish": finish}, ms)


def _dump(data: Any) -> str:
    return data if isinstance(data, str) else json.dumps(data, separators=(",", ":"))


def _is_json(text: str) -> bool:
    try:
        json.loads(text)
    except ValueError:
        return False
    return True


# --- OpenCode 2 -------------------------------------------------------------------------

#: The OpenCode version a 2.x builder's sessions name when none is given.
VERSION_2 = "2.7.0"

#: OpenCode 2.7.0's `session_v2`, `session_message`, `session_part` and `session_inbox`
#: tables with their indexes, as a fresh 2.7.0 store has them, and the two tables standing
#: for what a reader must never read.
SCHEMA_2 = """
CREATE TABLE `session_v2` (
  `id` text PRIMARY KEY, `project_id` text NOT NULL, `workspace_id` text,
  `parent_id` text, `fork_session_id` text, `fork_boundary` text, `slug` text NOT NULL,
  `directory` text NOT NULL, `path` text, `title` text, `version` text NOT NULL,
  `share_url` text, `summary_additions` integer, `summary_deletions` integer,
  `summary_files` integer, `summary_diffs` text, `metadata` text,
  `cost` real DEFAULT 0 NOT NULL, `tokens_input` integer DEFAULT 0 NOT NULL,
  `tokens_output` integer DEFAULT 0 NOT NULL, `tokens_reasoning` integer DEFAULT 0 NOT NULL,
  `tokens_cache_read` integer DEFAULT 0 NOT NULL,
  `tokens_cache_write` integer DEFAULT 0 NOT NULL, `revert` text, `permission` text,
  `agent` text, `model` text, `time_created` integer NOT NULL,
  `time_updated` integer NOT NULL, `time_busy` integer, `time_idle` integer,
  `time_viewed` integer, `idle_outcome` text, `time_compacting` integer,
  `time_archived` integer, `time_suspended` integer,
  `resume_attempts` integer DEFAULT 0 NOT NULL, `doorbell` integer DEFAULT false NOT NULL,
  CONSTRAINT `fk_session_v2_project_id_project_id_fk` FOREIGN KEY (`project_id`)
    REFERENCES `project`(`id`) ON DELETE CASCADE);
CREATE INDEX `session_v2_project_idx` ON `session_v2` (`project_id`);
CREATE INDEX `session_v2_workspace_idx` ON `session_v2` (`workspace_id`);
CREATE INDEX `session_v2_parent_time_updated_idx` ON `session_v2`
  (`parent_id`,`time_updated`);
CREATE INDEX `session_v2_time_suspended_idx` ON `session_v2` (`time_suspended`)
  WHERE "session_v2"."time_suspended" is not null;
CREATE INDEX `session_v2_doorbell_idx` ON `session_v2` (`id`)
  WHERE "session_v2"."doorbell" = 1;
CREATE TABLE `session_message` (
  `id` text PRIMARY KEY, `session_id` text NOT NULL, `type` text NOT NULL,
  `seq` integer NOT NULL, `time_created` integer NOT NULL, `time_updated` integer NOT NULL,
  `data` text NOT NULL,
  CONSTRAINT `fk_session_message_session_id_session_v2_id_fk` FOREIGN KEY (`session_id`)
    REFERENCES `session_v2`(`id`) ON DELETE CASCADE);
CREATE UNIQUE INDEX `session_message_session_seq_idx` ON `session_message`
  (`session_id`,`seq`);
CREATE INDEX `session_message_session_type_seq_idx` ON `session_message`
  (`session_id`,`type`,`seq`);
CREATE INDEX `session_message_session_time_created_id_idx` ON `session_message`
  (`session_id`,`time_created`,`id`);
CREATE INDEX `session_message_time_created_idx` ON `session_message` (`time_created`);
CREATE TABLE `session_part` (
  `message_id` text NOT NULL, `session_id` text NOT NULL, `ordinal` integer NOT NULL,
  `type` text NOT NULL, `call_id` text, `time_created` integer NOT NULL,
  `time_updated` integer NOT NULL, `data` text NOT NULL,
  CONSTRAINT `session_part_pk` PRIMARY KEY(`message_id`, `ordinal`),
  CONSTRAINT `fk_session_part_message_id_session_message_id_fk` FOREIGN KEY (`message_id`)
    REFERENCES `session_message`(`id`) ON DELETE CASCADE,
  CONSTRAINT `fk_session_part_session_id_session_v2_id_fk` FOREIGN KEY (`session_id`)
    REFERENCES `session_v2`(`id`) ON DELETE CASCADE);
CREATE INDEX `session_part_session_message_idx` ON `session_part`
  (`session_id`,`message_id`,`ordinal`);
CREATE TABLE `session_inbox` (
  `id` text PRIMARY KEY, `session_id` text NOT NULL, `type` text NOT NULL,
  `payload` text NOT NULL, `delivery` text NOT NULL,
  `wake_on_restart` integer DEFAULT false NOT NULL, `enqueued_seq` integer NOT NULL,
  `time_created` integer NOT NULL,
  CONSTRAINT `fk_session_inbox_session_id_session_v2_id_fk` FOREIGN KEY (`session_id`)
    REFERENCES `session_v2`(`id`) ON DELETE CASCADE);
CREATE INDEX `session_inbox_session_delivery_seq_idx` ON `session_inbox`
  (`session_id`,`delivery`,`enqueued_seq`);
CREATE UNIQUE INDEX `session_inbox_session_enqueued_seq_idx` ON `session_inbox`
  (`session_id`,`enqueued_seq`);
CREATE TABLE IF NOT EXISTS `account` (`id` text PRIMARY KEY, `email` text);
CREATE TABLE IF NOT EXISTS `credential` (`id` text PRIMARY KEY, `secret` text);
INSERT OR IGNORE INTO `account` VALUES ('acc_test', 'someone@example.invalid');
INSERT OR IGNORE INTO `credential` VALUES ('cred_test', 'NOT-A-REAL-SECRET');
"""

_COLUMNS_2 = {
    "session_v2": ("id", "project_id", "parent_id", "fork_session_id", "fork_boundary",
                   "slug", "directory", "path", "title", "version", "cost", "tokens_input",
                   "tokens_output", "tokens_reasoning", "tokens_cache_read",
                   "tokens_cache_write", "revert", "agent", "model", "time_created",
                   "time_updated", "time_busy", "time_idle", "idle_outcome",
                   "time_compacting"),
    "session_message": ("id", "session_id", "type", "seq", "time_created", "time_updated",
                        "data"),
    "session_part": ("message_id", "session_id", "ordinal", "type", "call_id",
                     "time_created", "time_updated", "data"),
    "session_inbox": ("id", "session_id", "type", "payload", "delivery", "enqueued_seq",
                      "time_created"),
}

#: Each 2.x table's key columns.
_KEYS_2 = {"session_v2": ("id",), "session_message": ("id",),
           "session_part": ("message_id", "ordinal"), "session_inbox": ("id",)}

_TOTALS_2 = {"tokens_input": ("input",), "tokens_output": ("output",),
             "tokens_reasoning": ("reasoning",), "tokens_cache_read": ("cache", "read"),
             "tokens_cache_write": ("cache", "write")}


def tokens_2(*, input_tokens: int = 0, output: int = 0, reasoning: int = 0,
             cache_read: int = 0, cache_write: int = 0) -> dict:
    """A `tokens` object as OpenCode 2 writes one: the five classes apart, no total."""
    return {"input": input_tokens, "output": output, "reasoning": reasoning,
            "cache": {"read": cache_read, "write": cache_write}}


def _item_2(part: dict[str, Any]) -> dict[str, Any] | None:
    """A 1.x part as OpenCode 2.7.0 copies it into a message's `data.content`, or None
    for the parts it leaves out (a step's start and finish)."""
    if part.get("type") == "text":
        return {"type": "text", "text": part.get("text", "")}
    if part.get("type") == "reasoning":
        item = {"type": "reasoning", "text": part.get("text", "")}
        if isinstance(part.get("time"), dict):
            item["time"] = {"created": part["time"].get("start"),
                            "completed": part["time"].get("end")}
        return item
    if part.get("type") == "tool":
        state = dict(part.get("state", {}))
        timing = state.pop("time", {})
        output = state.pop("output", None)
        state.pop("title", None)
        if output is not None:
            state["content"] = [{"type": "text", "text": output}]
        return {"type": "tool", "id": part.get("callID"), "name": part.get("tool"),
                "state": state,
                "time": {"created": timing.get("start"), "completed": timing.get("end")}}
    return None


class OpenCode2Db(OpenCodeDb):
    """`<root>/<name>`, an OpenCode 2 store. Nothing touches the disk until `write`, which
    writes as `OpenCodeDb.write` does and creates the 2.x tables, beside 1.x ones where
    the database has them, on the first write."""

    def __init__(self, root: str | Path, *, name: str = "opencode.db",
                 start: float = START, step: float = 1.0, wal: bool = True):
        super().__init__(root, name=name, start=start, step=step, wal=wal)
        self.rows = {t: {} for t in _COLUMNS_2}
        self.sessions2: dict[str, OpenCode2Session] = {}

    def put(self, table: str, row: dict[str, Any]) -> None:
        key = tuple(row[c] for c in _KEYS_2[table])
        self.rows[table][key] = row
        self._dirty[(table, key)] = None

    def session(self, *, title: str | None = "a session", work_dir: str = "/work/project",
                parent: str | None = None, fork_of: str | None = None,
                agent: str | None = None, model: tuple[str, str] | None = MODEL,
                raw_model: Any = ..., version: str = VERSION_2, revert: str | None = None,
                at: float | None = None) -> OpenCode2Session:
        """A `session_v2` row. `parent` makes a subagent's session; `fork_of` names the
        session a fork was made from, which is not a parent. `model` is written as
        OpenCode 2 writes it; `raw_model` writes the column's text as given."""
        ms = self.tick(at)
        sid = self.mint("ses", ms)
        if raw_model is ...:
            raw_model = None if model is None else json.dumps(
                {"id": model[1], "providerID": model[0]}, separators=(",", ":"))
        row = {"id": sid, "project_id": "global", "parent_id": parent,
               "fork_session_id": fork_of, "fork_boundary": None if fork_of is None
               else json.dumps({"type": "through", "messageID": None}),
               "slug": "a-session", "directory": work_dir, "path": "", "title": title,
               "version": version, "cost": 0, "tokens_input": 0, "tokens_output": 0,
               "tokens_reasoning": 0, "tokens_cache_read": 0, "tokens_cache_write": 0,
               "revert": revert, "agent": agent, "model": raw_model, "time_created": ms,
               "time_updated": ms, "time_busy": None, "time_idle": None,
               "idle_outcome": None, "time_compacting": None}
        self.put("session_v2", row)
        handle = OpenCode2Session(self, sid)
        self.sessions2[sid] = handle
        return handle

    def delete(self, message_id: str) -> None:
        """Delete a message and its parts at the next `write`, as a revert does."""
        message = self.rows["session_message"].pop((message_id,))
        self._dirty.pop(("session_message", (message_id,)), None)
        for key in [k for k in self.rows["session_part"] if k[0] == message_id]:
            del self.rows["session_part"][key]
            self._dirty.pop(("session_part", key), None)
        self._deleted.append(("session_message", message_id))
        self.sessions2[message["session_id"]].sum_now()

    def copy_of(self, first: OpenCodeDb, session_id: str) -> OpenCode2Session:
        """Copy a session of OpenCode 1's store into this one, as OpenCode 2.7.0 does at
        its first start: the same session id and message ids, `seq` from 0, the times
        the 1.x rows carry, no `session_part` rows, and an assistant message's content
        in its own `data.content` (its text, thoughts and tool calls, in order), with the
        tokens and cost of its steps added up."""
        old = first.rows["session"][session_id]
        totals = {column: old[column] for column in ("cost", *_TOTALS_2)}
        self.put("session_v2", {
            **{column: None for column in _COLUMNS_2["session_v2"]},
            **{column: old[column] for column in _COLUMNS["session"]
               if column in _COLUMNS_2["session_v2"]},
            **totals, "path": "", "fork_session_id": None, "fork_boundary": None})
        handle = OpenCode2Session(self, session_id)
        self.sessions2[session_id] = handle
        handle.seq = -1
        messages = sorted((m for m in first.rows["message"].values()
                           if m["session_id"] == session_id),
                          key=lambda m: (m["time_created"], m["id"]))
        for message in messages:
            data = json.loads(message["data"])
            parts = [json.loads(p["data"]) for p in sorted(
                (p for p in first.rows["part"].values()
                 if p["message_id"] == message["id"]), key=lambda p: p["id"])]
            handle.seq += 1
            when = data.get("time", {})
            if data.get("role") == "user":
                mtype = "user"
                copied: dict[str, Any] = {
                    "text": "".join(p.get("text", "") for p in parts
                                    if p.get("type") == "text"),
                    "time": {"created": when.get("created", message["time_created"])}}
            else:
                mtype = "assistant"
                used = tokens_2()
                for part in parts:
                    if part.get("type") == "step-finish":
                        step = part.get("tokens", {})
                        used = tokens_2(
                            input_tokens=used["input"] + step.get("input", 0),
                            output=used["output"] + step.get("output", 0),
                            reasoning=used["reasoning"] + step.get("reasoning", 0),
                            cache_read=used["cache"]["read"]
                            + step.get("cache", {}).get("read", 0),
                            cache_write=used["cache"]["write"]
                            + step.get("cache", {}).get("write", 0))
                copied = {"agent": data.get("agent"),
                          "model": {"providerID": data.get("providerID"),
                                    "id": data.get("modelID"), "variant": "default"},
                          "content": [item for item in map(_item_2, parts) if item],
                          "finish": data.get("finish"), "cost": data.get("cost", 0),
                          "tokens": used, "time": when}
            self.put("session_message", {
                "id": message["id"], "session_id": session_id, "type": mtype,
                "seq": handle.seq, "time_created": message["time_created"],
                "time_updated": message["time_updated"], "data": _dump(copied)})
        return handle

    def _schema(self, conn: sqlite3.Connection, *, new: bool) -> None:
        """Create the 2.x tables where the database has none yet."""
        if not conn.execute("SELECT name FROM sqlite_master WHERE name = "
                            "'session_v2'").fetchall():
            conn.executescript(SCHEMA_2)

    def _rows(self, conn: sqlite3.Connection) -> None:
        for table, rid in self._deleted:
            if table == "session_message":
                conn.execute("DELETE FROM session_part WHERE message_id = ?", (rid,))
            conn.execute(f"DELETE FROM {table} WHERE id = ?", (rid,))
        for table, key in self._dirty:
            cols = _COLUMNS_2[table]
            keys = _KEYS_2[table]
            row = self.rows[table][key]
            sets = ", ".join(f"{c} = excluded.{c}" for c in cols if c not in keys)
            conn.execute(
                f"INSERT INTO {table} ({', '.join(cols)}) VALUES "
                f"({', '.join('?' * len(cols))}) ON CONFLICT({', '.join(keys)}) "
                f"DO UPDATE SET {sets}", tuple(row[c] for c in cols))


class OpenCode2Session:
    """One 2.x session's rows. Methods that add a message return its handle."""

    def __init__(self, db: OpenCode2Db, session_id: str):
        self.db = db
        self.id = session_id
        self.seq = 3

    @property
    def row(self) -> dict[str, Any]:
        return self.db.rows["session_v2"][(self.id,)]

    def update(self, *, at: float | None = None, **columns: Any) -> None:
        """Set columns of the session row (`revert`, `title`, ...) and stamp it."""
        row = dict(self.row)
        row.update(columns)
        row["time_updated"] = self.db.tick(at)
        self.db.put("session_v2", row)

    def sum_now(self) -> None:
        """Add the session's totals up from its assistant and compaction messages, as
        OpenCode 2 does."""
        row = dict(self.row)
        for column in ("cost", *_TOTALS_2):
            row[column] = 0
        for message in self.db.rows["session_message"].values():
            if message["session_id"] != self.id or not _is_json(message["data"]):
                continue
            data = json.loads(message["data"])
            if not isinstance(data, dict) or not isinstance(data.get("tokens"), dict):
                continue
            for column, path in _TOTALS_2.items():
                value: Any = data["tokens"]
                for key in path:
                    value = value.get(key, 0) if isinstance(value, dict) else 0
                row[column] += value
            row["cost"] += data.get("cost", 0)
        if row != self.row:
            self.db.put("session_v2", row)

    def child(self, **kw: Any) -> OpenCode2Session:
        """A child session of this one, as a subagent's call makes."""
        kw.setdefault("agent", "general")
        return self.db.session(parent=self.id, **kw)

    def message(self, mtype: str, data: dict | str, *, at: float | None = None,
                seq: int | None = None, message_id: str | None = None,
                cls: type[OpenCode2Message] | None = None) -> OpenCode2Message:
        """A `session_message` row of `mtype` holding `data` as given: a dict is written
        as JSON with its `time.created`, a string as it is (a row that will not decode,
        say)."""
        ms = self.db.tick(at)
        mid = message_id or self.db.mint("msg", ms)
        if seq is None:
            self.seq += 1
            seq = self.seq
        if isinstance(data, dict):
            data = {"time": {"created": ms}, **data}
        self.db.put("session_message", {"id": mid, "session_id": self.id, "type": mtype,
                                        "seq": seq, "time_created": ms,
                                        "time_updated": ms, "data": _dump(data)})
        self.update(at=ms / 1000)
        return (cls or OpenCode2Message)(self, mid)

    def user(self, text: str = "Hello.", *, at: float | None = None) -> OpenCode2Message:
        return self.message("user", {"text": text}, at=at)

    def synthetic(self, text: str = "A note.", *, metadata: dict | None = None,
                  at: float | None = None) -> OpenCode2Message:
        """Text OpenCode or a host put in: a subagent's result, a fork's notice."""
        data: dict[str, Any] = {"text": text}
        if metadata is not None:
            data["metadata"] = metadata
        return self.message("synthetic", data, at=at)

    def idle(self, outcome: str = "succeeded", *, at: float | None = None) -> OpenCode2Message:
        """The row OpenCode writes when an execution ends."""
        return self.message("idle", {"outcome": outcome}, at=at)

    def assistant(self, *, model: tuple[str, str] = MODEL, agent: str = "build",
                  at: float | None = None) -> OpenCode2Assistant:
        """An assistant message, one model step, not completed yet."""
        data = {"agent": agent, "model": {"id": model[1], "providerID": model[0],
                                          "variant": "default"}, "content": []}
        message = self.message("assistant", data, at=at, cls=OpenCode2Assistant)
        return message  # type: ignore[return-value]

    def compaction(self, *, status: str = "completed", reason: str = "manual",
                   summary: str = "What happened so far.", used: dict | None = None,
                   cost: float = 0, at: float | None = None) -> OpenCode2Message:
        """A compaction row: `running` holds its summary so far, `completed` the summary
        and its tokens, `failed` an error and its tokens."""
        data: dict[str, Any] = {"status": status, "reason": reason}
        if status in ("running", "completed"):
            data["summary"] = summary
        if status == "failed":
            data["error"] = {"type": "compaction.failed", "message": "It failed."}
        if status != "running":
            data.update(cost=cost, tokens=used if used is not None else tokens_2())
        message = self.message("compaction", data, at=at)
        self.sum_now()
        return message


class OpenCode2Message:
    """One 2.x message's row and its parts. Methods that add a part return its key."""

    def __init__(self, session: OpenCode2Session, message_id: str):
        self.session = session
        self.db = session.db
        self.id = message_id
        self.ordinal = -1

    @property
    def row(self) -> dict[str, Any]:
        return self.db.rows["session_message"][(self.id,)]

    @property
    def data(self) -> dict[str, Any]:
        return json.loads(self.row["data"])

    def update(self, changes: dict[str, Any] | None = None, *,
               at: float | None = None) -> int:
        """Merge `changes` into the message's data and stamp the row. Returns the stamp."""
        row = dict(self.row)
        if changes:
            row["data"] = _dump({**json.loads(row["data"]), **changes})
        row["time_updated"] = self.db.tick(at)
        self.db.put("session_message", row)
        self.session.sum_now()
        return row["time_updated"]

    def part(self, ptype: str, data: dict | str, *, call_id: str | None = None,
             at: float | None = None) -> tuple[str, int]:
        """A `session_part` row of `ptype` holding `data` as given (a string is written as
        it is). Returns its key, `(message id, ordinal)`."""
        ms = self.db.tick(at)
        self.ordinal += 1
        self.db.put("session_part", {"message_id": self.id, "session_id": self.session.id,
                                     "ordinal": self.ordinal, "type": ptype,
                                     "call_id": call_id, "time_created": ms,
                                     "time_updated": ms, "data": _dump(data)})
        return self.id, self.ordinal

    def update_part(self, key: tuple[str, int], changes: dict[str, Any] | None = None, *,
                    at: float | None = None) -> int:
        """Merge `changes` into a part's data and stamp the row. Returns the stamp."""
        row = dict(self.db.rows["session_part"][key])
        if changes:
            row["data"] = _dump({**json.loads(row["data"]), **changes})
        row["time_updated"] = self.db.tick(at)
        self.db.put("session_part", row)
        return row["time_updated"]


class OpenCode2Assistant(OpenCode2Message):
    """A 2.x assistant message: its thoughts, text, tool calls and completion."""

    def text(self, text: str = "Done.", *, at: float | None = None) -> tuple[str, int]:
        return self.part("text", {"type": "text", "text": text}, at=at)

    def reasoning(self, text: str = "Thinking it over.", *,
                  at: float | None = None) -> tuple[str, int]:
        ms = self.db.tick(at)
        return self.part("reasoning", {"type": "reasoning", "text": text,
                                       "time": {"created": ms, "completed": ms}},
                         at=ms / 1000)

    def tool(self, name: str = "shell", tool_input: dict | None = None, *,
             output: str | None = "", status: str = "completed", error: str | None = None,
             metadata: dict | None = None, call_id: str | None = None,
             at: float | None = None) -> tuple[str, int]:
        """A tool part. `status` is OpenCode 2's (`streaming`, `running`, `completed`,
        `error`); `output` is written as the text content of a `completed` one, `error`
        as an `error`'s message."""
        ms = self.db.tick(at)
        state: dict[str, Any] = {"status": status,
                                 "input": tool_input if tool_input is not None else {}}
        if status == "completed":
            state["content"] = [{"type": "text", "text": output or ""}]
            state["metadata"] = metadata if metadata is not None else {}
        elif status == "error":
            state["error"] = {"type": "tool.execution", "message": error or "failed"}
        elif status == "running":
            state["metadata"] = metadata if metadata is not None else {}
        self.db._serial += 1
        cid = call_id or f"call_{self.db._serial:024d}"
        timing = {"created": ms, "ran": ms}
        if status in ("completed", "error"):
            timing["completed"] = ms
        return self.part("tool", {"type": "tool", "id": cid, "name": name,
                                  "executed": False, "state": state, "time": timing},
                         call_id=cid, at=ms / 1000)

    def complete(self, *, input_tokens: int = 0, output: int = 0, reasoning: int = 0,
                 cache_read: int = 0, cache_write: int = 0, cost: float = 0,
                 finish: str = "stop", at: float | None = None) -> int:
        """End the step: `time.completed`, `finish`, its tokens and cost, added to the
        session's totals as OpenCode 2 does."""
        ms = self.db.tick(at)
        data = self.data
        return self.update({"time": {**data.get("time", {}), "completed": ms},
                            "finish": finish, "rawFinish": finish, "cost": cost,
                            "tokens": tokens_2(input_tokens=input_tokens, output=output,
                                               reasoning=reasoning, cache_read=cache_read,
                                               cache_write=cache_write)}, at=ms / 1000)


__all__ = ["OpenCodeDb", "OpenCodeSession", "OpenCodeMessage", "OpenCodeAssistant",
           "OpenCode2Db", "OpenCode2Session", "OpenCode2Message", "OpenCode2Assistant",
           "tokens", "tokens_2", "SCHEMA", "SCHEMA_2", "VERSION", "VERSION_2"]
