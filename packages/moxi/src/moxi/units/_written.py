"""The last text Moxi wrote for each module daemon and timer.

`STATE/moxi/unit-writes.json` holds `{"version": 1, "units": {"<module>/<name>": row}}`.
A row holds every file Moxi wrote for the unit, a systemd daemon's socket files with it.
A missing file is an empty record. On Windows a read refused while another process
replaces the file is tried again for a moment (`moxi.files.windows_retry`). A file that
can't be read after that, isn't this shape, or carries a newer version raises
`WriteRecordError` to every reader and writer, so nothing writes over a record it could
not read.

A row may carry three more keys, for the core alone:

    printed      the task's XML as Task Scheduler printed it right after Moxi registered
                 it (Windows), a string; kept while the row's text stays the same
    load_again   the mark that launchd may still run what it loaded before a put-back
                 wrote the plist: {"id", "at", "boot", "asid"}, `boot` the machine's
                 boot session and `asid` the login's audit session as read when it was
                 set, each None when it could not be read
    load_tried   how the last detached restart went: {"id", "mark", "at", "ok",
                 "answer", "boot", "asid"}, `mark` the id of the mark it read at its start

Every write of a row keeps `load_again` and `load_tried`; only a `bootstrap` that loaded
the plist takes them off (`take_load_again`, `end_load_again`).
"""

from __future__ import annotations

import json
import shutil
import time
from collections.abc import Callable
from pathlib import Path

from ._types import UnitChange, Written

FILE = "unit-writes.json"
VERSION = 1


class WriteRecordError(Exception):
    """`unit-writes.json` can't be read or was written by a newer Moxi; nothing writes it."""

    def __init__(self, where: Path, why: str):
        self.path = where
        super().__init__(f"{where} {why}; it is left as it is")


def path() -> Path:
    from .. import paths

    return paths.core().state_dir() / FILE


def read(module: str, name: str) -> Written | None:
    """The last complete write record for ``module/name``, or None."""
    entry = _read().get(f"{module}/{name}")
    if not isinstance(entry, dict):
        return None
    text = entry.get("text")
    digest = entry.get("digest")
    kind = entry.get("kind")
    program = entry.get("program")
    at = entry.get("at")
    files = entry.get("files")
    if (kind not in ("daemon", "timer") or not isinstance(text, str)
            or not isinstance(digest, str)
            or not isinstance(program, list) or not all(isinstance(v, str) for v in program)
            or not isinstance(at, str) or not isinstance(files, list)):
        return None
    sockets = entry.get("sockets", [])
    if not isinstance(sockets, list):
        return None
    saved: list[tuple[Path, str]] = []
    for item in [*files, *sockets]:
        if (not isinstance(item, dict) or not isinstance(item.get("path"), str)
                or not isinstance(item.get("text"), str)):
            return None
        saved.append((Path(item["path"]), item["text"]))
    text += "".join(item["text"] for item in sockets)
    return Written(module, name, kind, text, digest, tuple(program), at,
                   person=entry.get("person") is True, files=tuple(saved))


def record(change: UnitChange) -> None:
    """Record a daemon or timer after all of its files were written.

    A systemd daemon's `socket` change joins the daemon's row as its socket files; a
    later daemon write keeps them. Raises `WriteRecordError` for a record it can't read.
    """
    if change.kind == "socket":
        _sockets(change.module, change.name, [
            {"path": str(file), "text": text}
            for file, text in zip(change.paths, change.texts)])
        return
    if change.kind not in ("daemon", "timer"):
        return
    from ._declare import digest

    stamp = digest(change.entry)
    at = time.strftime(  # noqa: MX7 -- a stored UTC stamp
        "%Y-%m-%dT%H:%M:%SZ", time.gmtime())

    def write(data: dict) -> None:
        key = f"{change.module}/{change.name}"
        old = data.get(key)
        person = (isinstance(old, dict) and old.get("digest") == stamp
                  and old.get("person") is True)
        entry = {
            "at": at,
            "digest": stamp,
            "files": [{"path": str(file), "text": text}
                      for file, text in zip(change.paths, change.texts)],
            "kind": change.kind,
            "program": list(change.program),
            "text": change.text or "",
        }
        if person:
            entry["person"] = True
        if change.kind == "daemon" and isinstance(old, dict) and "sockets" in old:
            entry["sockets"] = old["sockets"]
        if isinstance(old, dict):
            _keep_core_keys(old, entry)
            if "printed" in old and old.get("text") == entry["text"]:
                entry["printed"] = old["printed"]
        data[key] = entry

    _change(write)


def unrecord(change: UnitChange) -> None:
    """Drop a deleted `socket` change's files from its daemon's row."""
    if change.kind == "socket":
        _sockets(change.module, change.name, None)


def _sockets(module: str, name: str, items: list[dict] | None) -> None:
    def edit(data: dict) -> None:
        key = f"{module}/{name}"
        entry = data.get(key)
        if items is None:
            if isinstance(entry, dict):
                entry.pop("sockets", None)
            return
        if not isinstance(entry, dict):
            entry = {}
            data[key] = entry
        entry["sockets"] = items

    _change(edit)


def mark_person(module: str, name: str, digest: str) -> None:
    """Record that a person answered yes for this exact declaration digest.

    The partial row is joined with the unit's write later. A later write of another
    digest replaces it without the mark. Raises `WriteRecordError` for a record it can't
    read.
    """
    def mark(data: dict) -> None:
        key = f"{module}/{name}"
        entry = data.get(key)
        if not isinstance(entry, dict) or entry.get("digest") != digest:
            old = entry if isinstance(entry, dict) else {}
            entry = {"digest": digest}
            if old.get("sockets") is not None:
                entry["sockets"] = old["sockets"]
            _keep_core_keys(old, entry)
            data[key] = entry
        entry["person"] = True

    _change(mark)


#: The keys of a row every write keeps (see the module docstring).
_KEPT = ("load_again", "load_tried")


def _keep_core_keys(old: dict, entry: dict) -> None:
    for name in _KEPT:
        if name in old:
            entry[name] = old[name]


def row(module: str, name: str) -> dict:
    """The raw row of ``module/name``, an empty dict for none; `WriteRecordError` for a
    record it can't read. Changes nothing."""
    entry = _read().get(f"{module}/{name}")
    return entry if isinstance(entry, dict) else {}


def keep_printed(module: str, name: str, text: str | None) -> None:
    """Keep ``text``, what Task Scheduler printed of the task right after it was
    registered, in the unit's row; None drops what was kept. A unit with no row is left
    without one."""
    def keep(data: dict) -> None:
        entry = data.get(f"{module}/{name}")
        if not isinstance(entry, dict):
            return
        if text is None:
            entry.pop("printed", None)
        else:
            entry["printed"] = text

    if text is None and "printed" not in row(module, name):
        return
    _change(keep)


def set_load_again(module: str, name: str, mark: dict) -> None:
    """Put the mark ``mark`` (`{"id", "at", "boot", "asid"}`) on the unit's row, in place
    of any earlier one. A unit with no row is left without one."""
    def put(data: dict) -> None:
        entry = data.get(f"{module}/{name}")
        if isinstance(entry, dict):
            entry["load_again"] = dict(mark)

    _change(put)


def take_load_again(module: str, name: str) -> bool:
    """Take the mark and how its last restart went off the unit's row, after a
    `bootstrap` that loaded the plist; True when there was a mark. Reads first and
    writes only when there is one."""
    if "load_again" not in row(module, name):
        return False

    def take(data: dict) -> None:
        entry = data.get(f"{module}/{name}")
        if isinstance(entry, dict):
            entry.pop("load_again", None)
            entry.pop("load_tried", None)

    _change(take)
    return True


def end_load_again(where: Path, module: str, name: str, tried: dict) -> None:
    """How a detached restart went, written to the record at ``where`` under the file's
    own lock. When its `bootstrap` loaded the plist (``tried["ok"]``) and the row still
    carries the mark the restart read at its start (``tried["mark"]``), the mark and
    `load_tried` are taken off; otherwise ``tried`` becomes the row's `load_tried`, and a
    mark a later put-back set stays."""
    def end(data: dict) -> None:
        entry = data.get(f"{module}/{name}")
        if not isinstance(entry, dict):
            return
        mark = entry.get("load_again")
        if tried.get("ok") is True and isinstance(mark, dict) and (
                mark.get("id") == tried.get("mark")):
            entry.pop("load_again", None)
            entry.pop("load_tried", None)
            return
        entry["load_tried"] = dict(tried)

    _change(end, where)


def for_ref(impl, ref: str) -> Written | None:
    """The complete write record whose backend ids include ``ref``, or None."""
    for key in _read():
        module, sep, name = key.partition("/")
        if not sep:
            continue
        record = read(module, name)
        if record is not None and ref in impl.ids(module, name, record.kind):
            return record
    return None


def past_gate(argv: tuple[str, ...], recorded: tuple[str, ...] | None) -> tuple[str, ...]:
    """Read past Moxi's recorded run gate when ``argv`` still uses that exact gate.

    A gate is `moxi run ...`, `python -P -m moxi run ...`, or `python -m moxi run ...`
    as a Windows task written by an earlier version has it."""
    if not recorded:
        return argv
    try:
        divider = recorded.index("--")
    except ValueError:
        return argv
    direct = len(recorded) > 1 and recorded[1] == "run"
    module = recorded[1:5] == ("-P", "-m", "moxi", "run")
    earlier = recorded[1:4] == ("-m", "moxi", "run")  # noqa: MX8 -- reads a gate, starts nothing
    if not (direct or module or earlier) or argv[:divider + 1] != recorded[:divider + 1]:
        return argv
    return argv[divider + 1:]


def copy_before(sources: tuple[tuple[Path, bytes | None], ...], keep: Path
                ) -> tuple[tuple[Path, ...], str | None]:
    """Copy every source into ``keep`` before a caller changes any of them.

    ``None`` data copies the source file whole with metadata. Bytes are an exported
    supervisor definition and are written as the copy. ``keep`` may not be a source's own
    folder, where the supervisor would read a copy as a unit. Partial copies may remain
    after a failure, but callers make no unit change when ``problem`` is not None.
    """
    copies: list[Path] = []
    for source, _ in sources:
        if _same(keep, source.parent):
            return (), (f"{keep} is the folder {source.name} is in, where a copy would be "
                        f"read as a unit; give a folder of its own")
    try:
        keep.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return (), f"could not make {keep} for the copies: {exc}"
    for source, data in sources:
        try:
            copy = keep / source.name
            if copy in copies or copy.exists():
                place = 2
                while (keep / f"{place}-{source.name}").exists():
                    place += 1
                copy = keep / f"{place}-{source.name}"
            if data is None:
                shutil.copy2(source, copy)
            else:
                from .. import files

                files.atomic_write(copy, data, mode=0o600)
        except OSError as exc:
            return tuple(copies), f"could not copy {source} before changing it: {exc}"
        copies.append(copy)
    return tuple(copies), None


def restore(changes: list[tuple[Path, bytes | None]], *, mode: int
            ) -> tuple[tuple[Path, ...], tuple[Path, ...], str | None]:
    """Write each path's bytes, or delete it for None, in order, stopping at a failure.

    Gives the paths changed, the paths left unchanged (the failed one and every one after
    it) and the failure.
    """
    from .. import files

    done: list[Path] = []
    for place, (target, data) in enumerate(changes):
        try:
            if data is None:
                target.unlink(missing_ok=True)
            else:
                files.atomic_write(target, data, mode=mode)
        except OSError as exc:
            return (tuple(done), tuple(path for path, _ in changes[place:]),
                    f"could not restore {target}: {exc}")
        done.append(target)
    return tuple(done), (), None


def _same(one: Path, other: Path) -> bool:
    try:
        return one.resolve() == other.resolve()
    except (OSError, RuntimeError):
        return one.absolute() == other.absolute()


def forget(module: str) -> None:
    """Drop every write record for ``module``; `WriteRecordError` for an unreadable one."""
    prefix = f"{module}/"
    if not path().exists():
        return

    def drop(data: dict) -> None:
        for key in [key for key in data if key.startswith(prefix)]:
            del data[key]

    _change(drop)


def _read(where: Path | None = None) -> dict[str, dict]:
    """The rows of the record at ``where`` (the record's own path by default). On Windows a
    read refused while another process replaces the file is tried again for a moment
    (`moxi.files.windows_retry`); a missing file is an empty record at once."""
    from .. import files

    where = path() if where is None else where
    try:
        raw = files.windows_retry(where.read_bytes)
    except FileNotFoundError:
        return {}
    except OSError as exc:
        raise WriteRecordError(where, f"could not be read: {exc}") from exc
    return _rows(raw, where)


def _rows(raw: bytes | None, where: Path | None = None) -> dict[str, dict]:
    """The rows of the file's bytes; `WriteRecordError` unless it is this version's shape."""
    if raw is None:
        return {}
    where = path() if where is None else where
    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise WriteRecordError(where, f"is not JSON ({exc})") from exc
    version = data.get("version") if isinstance(data, dict) else None
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        raise WriteRecordError(where, "has no schema version Moxi reads")
    if version > VERSION:
        raise WriteRecordError(where, f"is at schema version {version}, newer than the "
                                      f"{VERSION} this Moxi knows; upgrade moxi")
    rows = data.get("units")
    if not isinstance(rows, dict):
        raise WriteRecordError(where, "has no table of units")
    return rows


def _change(fn: Callable[[dict], None], where: Path | None = None) -> None:
    from .. import files

    where = path() if where is None else where

    def edit(old: bytes | None) -> bytes:
        rows = _rows(old, where)
        fn(rows)
        data = {"units": rows, "version": VERSION}
        return (json.dumps(data, indent=2, sort_keys=True) + "\n").encode("utf-8")

    files.update(where, edit)
