"""The last text Moxi wrote for each module daemon and timer."""

from __future__ import annotations

import json
import shutil
import time
from collections.abc import Callable
from pathlib import Path

from ._types import UnitChange, Written

FILE = "unit-writes.json"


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
    saved: list[tuple[Path, str]] = []
    for item in files:
        if (not isinstance(item, dict) or not isinstance(item.get("path"), str)
                or not isinstance(item.get("text"), str)):
            return None
        saved.append((Path(item["path"]), item["text"]))
    return Written(module, name, kind, text, digest, tuple(program), at,
                   person=entry.get("person") is True, files=tuple(saved))


def record(change: UnitChange) -> None:
    """Record a daemon or timer after all of its files were written."""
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
        data[key] = entry

    _change(write)


def mark_person(module: str, name: str, digest: str) -> None:
    """Record that a person answered yes for this exact declaration digest.

    The partial row is joined with the unit's write later. A later write of another
    digest replaces it without the mark.
    """
    def mark(data: dict) -> None:
        key = f"{module}/{name}"
        entry = data.get(key)
        if not isinstance(entry, dict) or entry.get("digest") != digest:
            entry = {"digest": digest}
            data[key] = entry
        entry["person"] = True

    _change(mark)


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
    """Read past Moxi's recorded run gate when ``argv`` still uses that exact gate."""
    if not recorded:
        return argv
    try:
        divider = recorded.index("--")
    except ValueError:
        return argv
    direct = len(recorded) > 1 and recorded[1] == "run"
    module = len(recorded) > 3 and recorded[1:4] == ("-m", "moxi", "run")
    if not (direct or module) or argv[:divider + 1] != recorded[:divider + 1]:
        return argv
    return argv[divider + 1:]


def copy_before(sources: tuple[tuple[Path, bytes | None], ...], keep: Path
                ) -> tuple[tuple[Path, ...], str | None]:
    """Copy every source into ``keep`` before a caller changes any of them.

    ``None`` data copies the source file whole with metadata. Bytes are an exported
    supervisor definition and are written as the copy. Partial copies may remain after a
    failure, but callers make no unit change when ``problem`` is not None.
    """
    copies: list[Path] = []
    try:
        keep.mkdir(parents=True, exist_ok=True)
        for source, data in sources:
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
            copies.append(copy)
    except OSError as exc:
        return tuple(copies), f"could not copy {source} before changing it: {exc}"
    return tuple(copies), None


def forget(module: str) -> None:
    """Drop every write record for ``module``."""
    prefix = f"{module}/"
    if not path().exists():
        return

    def drop(data: dict) -> None:
        for key in [key for key in data if key.startswith(prefix)]:
            del data[key]

    _change(drop)


def _read() -> dict[str, dict]:
    try:
        data = json.loads(path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _change(fn: Callable[[dict], None]) -> None:
    from .. import files

    def edit(old: bytes | None) -> bytes:
        try:
            data = json.loads(old) if old else {}
        except ValueError:
            data = {}
        if not isinstance(data, dict):
            data = {}
        fn(data)
        return (json.dumps(data, indent=2, sort_keys=True) + "\n").encode("utf-8")

    files.update(path(), edit)
