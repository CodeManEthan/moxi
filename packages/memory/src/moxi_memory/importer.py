"""`moxi memory import DIR`: build the index from a project's export instead of from
transcripts, for a machine (a cloud session) that has the export and not the transcripts.

It reads `export.json` and refuses an export whose format (`export.FORMAT`) it doesn't
read, or whose rows were stored or redacted under a secrets `redact` newer than the
installed one. Then, under the writer lock, holding the rebuild lock as a rebuild does, it
builds a new index generation from every `sessions/*.jsonl` file and switches to it.
A line that isn't a row it can read stops the import before the switch, naming the file
and line; the index is left as it was, and the half-built generation is removed by the
next writer's tidy. The session table gets a settled row for each imported session that
has none, with its label and the time of its newest row, so the start lists show them.

Last, it sets memory's config `import.from` to the export folder. While that is set the
ingest child does nothing, whatever started it (a turn, the timer, `moxi memory ingest`
or `reindex`), so no walk of this machine's transcripts mixes into the imported index or
replaces it. Unsetting `import.from` (`moxi config unset memory import.from`) turns
ingest back on; the next `moxi memory reindex` then builds the index from transcripts.
"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from . import export, index, rows, settings, state, table

#: The config key that names the export the index came from.
FROM_KEY = "import.from"
#: How long an import waits for an ingest child to free the writer lock, in seconds.
WRITER_WAIT_S = 60.0
#: The `meta` keys an imported generation records: the export folder, and the root
#: folder's name the export gives.
IMPORTED_KEY = "imported_from"
IMPORTED_ROOT_KEY = "imported_root"

_ROW_FIELDS = {"key": str, "harness": str, "session_id": str, "kind": str, "text": str}
_TAIL_FIELDS = {"key": str, "harness": str, "session_id": str, "text": str}
_OPTIONAL_TEXT = ("agent_id", "label", "turn_id", "writer")


class Refused(Exception):
    """An import that can't run; the message is the line to show."""


@dataclass(frozen=True)
class Imported:
    """One import's outcome: `ok`, the export folder, the root folder's name the export
    gives, the sessions, rows and tails imported, the refusal when refused, and every
    line to show."""

    ok: bool
    source: str | None = None
    root_name: str | None = None
    sessions: int = 0
    rows: int = 0
    tails: int = 0
    refused: str | None = None
    lines: tuple[str, ...] = field(default=())

    @property
    def code(self) -> int:
        return 0 if self.ok else 1


def imported_from(config) -> str | None:
    """The export folder the index came from (config `import.from`), or None."""
    try:
        value = config[FROM_KEY]
    except KeyError:
        return None
    return os.fspath(value) if value else None


def read_manifest(export_dir: str | os.PathLike) -> dict:
    """An export folder's `export.json`, checked. Raises `Refused`."""
    path = Path(export_dir) / export.MANIFEST
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise Refused(f"{export_dir} holds no {export.MANIFEST}; is it a memory export?") from None
    except (OSError, ValueError) as exc:
        raise Refused(f"{path} can't be read: {exc}") from None
    if not isinstance(manifest, dict):
        raise Refused(f"{path} is not a memory export's description")
    version = manifest.get("format")
    if version != export.FORMAT:
        raise Refused(f"{path} is export format {version!r}; this memory reads format "
                      f"{export.FORMAT}, so update memory or export again")
    installed = rows.redact_version()
    for key in ("redact_version", "export_redact_version"):
        value = manifest.get(key)
        if not isinstance(value, int) or isinstance(value, bool) or value < 1:
            raise Refused(f"{path} gives no {key} this memory can read")
        if value > installed:
            raise Refused(f"{path} was redacted under secrets' redact version {value}, "
                          f"newer than the installed {installed}; update secrets")
    return manifest


def import_export(export_dir: str | os.PathLike, *,
                  env: Mapping[str, str] | None = None) -> Imported:
    """Build the index from the export in `export_dir` and switch to it (see the module's
    text). Never raises for a case it refuses: the refusal is in the result."""
    from moxi import config as moxi_config
    from moxi.config import ConfigError

    source = os.path.realpath(os.path.expanduser(os.fspath(export_dir)))
    try:
        if not os.path.isdir(source):
            raise Refused(f"{export_dir} is not a folder")
        manifest = read_manifest(source)
        done = _build(source, manifest, env)
    except Refused as exc:
        return _refused(str(exc))
    except index.WriterBusy:
        return _refused(f"an ingest held the writer lock for {WRITER_WAIT_S:g} s; try again")
    except index.IndexUnreadable as exc:
        return _refused(f"the index in use can't be read ({exc})")
    try:
        moxi_config.set_value(settings.MODULE, FROM_KEY, source, by="moxi memory import")
    except ConfigError as exc:
        line = (f"memory import: the index is built, but config {FROM_KEY} can't be set, "
                f"so ingest stays on: {exc}")
        return Imported(ok=False, **_counts(done), refused=line,
                        lines=(*done.lines, line))
    return done


def _refused(text: str) -> Imported:
    return Imported(ok=False, refused=text, lines=(f"memory import: refused: {text}",))


def _counts(done: Imported) -> dict:
    return {"source": done.source, "root_name": done.root_name, "sessions": done.sessions,
            "rows": done.rows, "tails": done.tails}


def _build(source: str, manifest: dict, env) -> Imported:
    from moxi import store

    root_name = manifest.get("root_name") if isinstance(manifest.get("root_name"),
                                                        str) else None
    sessions_dir = Path(source) / export.SESSIONS_DIR
    paths = sorted(sessions_dir.glob("*.jsonl")) if sessions_dir.is_dir() else []
    newest: dict[tuple[str, str], tuple[float, str | None]] = {}
    counts = {"rows": 0, "tails": 0}
    with index.writer(env, wait=WRITER_WAIT_S) as w, w.rebuilding():
        n, conn = w.new_generation()
        try:
            for path in paths:
                with store.transaction(conn):
                    for number, line in _lines(path):
                        _insert(conn, line, path, number, counts, newest)
            index.meta_set(conn, index.REDACT_VERSION_KEY, manifest["redact_version"])
            index.meta_set(conn, IMPORTED_KEY, source)
            index.meta_set(conn, IMPORTED_ROOT_KEY, root_name or "")
            index.meta_set(conn, "first_read", 1)
            conn.commit()
        finally:
            conn.close()
        w.switch(n)
        sc = state.connect(env)
        try:
            with store.transaction(sc):
                for (harness, session_id), (when, label) in newest.items():
                    table.write_read(sc, harness, session_id, newest=when, label=label,
                                     settled=True)
            # The index it was asked of is replaced, and this one is as its export was.
            was_removal_asked = state.read_removal(sc) is not None
            state.clear_removal(sc)
        finally:
            sc.close()
    sessions = len(newest)
    line = (f"memory import: {sessions} session{'s' if sessions != 1 else ''}, "
            f"{counts['rows']} rows and {counts['tails']} tails from {source}"
            + (f" (the export of {root_name})" if root_name else "")
            + f"; ingest stays off while config {FROM_KEY} is set")
    lines = (line, *_still_old(env)) if was_removal_asked else (line,)
    return Imported(ok=True, source=source, root_name=root_name, sessions=sessions,
                    rows=counts["rows"], tails=counts["tails"], lines=lines)


def _still_old(env) -> list[str]:
    """What an import says of the old sessions in it where they were to be taken out."""
    from . import clock, old_sessions

    moment = old_sessions.read_moment(env)
    n = 0 if moment is None else old_sessions.count_kept(moment, env)
    if n == 0:
        return []
    return [f"memory import: {n} session{'' if n == 1 else 's'} in it "
            f"{'has' if n == 1 else 'have'} lines from before {clock.show(moment)}, and "
            "taking old sessions out is no longer asked for"]


def _lines(path: Path):
    try:
        with path.open(encoding="utf-8") as fh:
            for number, text in enumerate(fh, 1):
                if not text.strip():
                    continue
                try:
                    yield number, json.loads(text)
                except ValueError as exc:
                    raise Refused(f"{path} line {number} is not JSON: {exc}") from None
    except OSError as exc:
        raise Refused(f"{path} can't be read: {exc}") from None


def _insert(conn, line, path, number, counts, newest) -> None:
    def bad(why: str) -> Refused:
        return Refused(f"{path} line {number} is no row this memory can read: {why}")

    if not isinstance(line, dict):
        raise bad("not an object")
    tier = line.get("tier")
    fields = _ROW_FIELDS if tier == 1 else _TAIL_FIELDS if tier == 2 else None
    if fields is None:
        raise bad(f"tier {tier!r}")
    for name, kind in fields.items():
        if not isinstance(line.get(name), kind) or not line[name]:
            raise bad(f"no {name}")
    for name in _OPTIONAL_TEXT:
        if line.get(name) is not None and not isinstance(line[name], str):
            raise bad(f"{name} is not text")
    when = line.get("time")
    if when is not None and (isinstance(when, bool) or not isinstance(when, (int, float))):
        raise bad("time is not a number")
    common = (line["key"], line["harness"], line["session_id"])
    if tier == 1:
        # An upsert, not a replace: SQLite runs no delete trigger for a row a replace
        # takes out, so `rows_fts` and `typed` would keep the first line's text.
        conn.execute(
            "INSERT INTO rows (key, harness, session_id, agent_id, label, time, "
            "turn_id, kind, text, writer) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT (key) DO UPDATE SET harness = excluded.harness, "
            "session_id = excluded.session_id, agent_id = excluded.agent_id, "
            "label = excluded.label, time = excluded.time, turn_id = excluded.turn_id, "
            "kind = excluded.kind, text = excluded.text, writer = excluded.writer",
            (*common, line.get("agent_id"), line.get("label"), when, line.get("turn_id"),
             line["kind"], line["text"], line.get("writer")))
        counts["rows"] += 1
    else:
        conn.execute(
            "INSERT OR REPLACE INTO tails (key, harness, session_id, label, time, turn_id, "
            "failed, text) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (*common, line.get("label"), when, line.get("turn_id"),
             1 if line.get("failed") else 0, line["text"]))
        counts["tails"] += 1
    session = (line["harness"], line["session_id"])
    if line.get("agent_id") is None:
        seen, label = newest.get(session, (0.0, None))
        newest[session] = (max(seen, float(when or 0.0)), label or line.get("label"))


__all__ = ["FROM_KEY", "IMPORTED_KEY", "IMPORTED_ROOT_KEY", "Refused", "Imported",
           "imported_from", "read_manifest", "import_export"]
