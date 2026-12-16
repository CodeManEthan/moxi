"""Map Antigravity's transcript records into sessions' shared shape.

A planner response maps to a request with its model and tokens. Every other record is
kept as an `unmapped` record (`shape.Unmapped`) that shows no content, tool input or tool
output:

* `raw_kind` is the record's `type`.
* `keys` are its top-level key names, and an object's key names one level down as
  `key.name`, at most `TOP_KEYS_MAX` for the record and `KEYS_MAX` for an
  object in it. A key name that isn't a plain field
  name (a path) is left out, and an object holding a key that isn't a field name
  starting with a lowercase letter (a path, an environment variable's name) is taken for
  a map and gives no names below it.
* `meta` holds the value of each top-level metadata key: `status`, `step_index`, `id`, a
  key ending in `_at`, `_id` or `Id`, or one holding `conversation` (case-blind), when
  the value is a number, a boolean, null or one word of at most `WORD_MAX_CHARS`
  characters. Any other key gives its name alone, and no value below the top level
  shows: `names` lists a nested object's key names only, and `metadata` gives no
  nested value, so a nested link such as metadata.parentConversationId shows as
  that key name in `keys` and gives no entry in `meta`.

On a whole forward read (the mapper is handed the transcript's `path`), `finish` also
reads the conversation's subagent tracking files: the `.jsonl` files in the
conversation's own folder (`brain/<id>`) or one folder below it whose name holds
`subagent` (case-blind), the transcript aside, never through a symlink. At most
`TRACKING_FILES_MAX` files and `TRACKING_MAX_MIB` MiB in all are read, in order of their
path; each line of one is an `unmapped` record by the same rule, its `linked` naming the
file relative to the folder, and a line that isn't a JSON object gives one with no type
and no keys. A record of type `TRACKING_SKIPPED` counts the files left out (`meta`
`files`), and when there is none at all a record of type `TRACKING_NONE` says so.
"""

from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any

from .claude import parse_timestamp
from .shape import (BAD_STRUCTURE, NOT_OBJECT, UNDECODABLE, UNKNOWN, Malformed, Request,
                    Unmapped)

#: The most key names a record gives, and an object in it.
TOP_KEYS_MAX = 64
KEYS_MAX = 20
#: The longest one-word value a metadata key shows.
WORD_MAX_CHARS = 64
#: The most subagent tracking files a read takes, and the most bytes in all.
TRACKING_FILES_MAX = 64
TRACKING_MAX_MIB = 8
#: The record types `finish` gives for the tracking files it found none of, or left out.
TRACKING_NONE = "subagent_tracking_none"
TRACKING_SKIPPED = "subagent_tracking_skipped"

_FIELD_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,63}")
_INNER_NAME = re.compile(r"[a-z][A-Za-z0-9_]{0,63}")
_META_NAMES = frozenset({"status", "step_index", "id"})


class Mapper:
    """Map one Antigravity transcript record at a time. With `path`, the transcript's
    own, `finish` reads the conversation's subagent tracking files."""

    def __init__(self, *, session_id: str | None, agent_id: str | None = None,
                 keep_raw: bool = False, path: str | Path | None = None, **_: Any):
        self.session_id = session_id
        self.agent_id = agent_id
        self.keep_raw = keep_raw
        self.path = path
        self.closed: tuple[str, ...] = ()

    @property
    def held(self) -> bool:
        return False

    def feed(self, data: bytes, *, line: int, offset: int,
             unterminated: bool = False) -> list[Any]:
        return self.feed_line(data, line, offset, unterminated)

    def feed_line(self, data: bytes, line: int, offset: int,
                  unterminated: bool) -> list[Any]:  # noqa: FBT001 -- reader line state
        at = {"line": line, "offset": offset}
        try:
            entry = json.loads(data)
        except (UnicodeDecodeError, json.JSONDecodeError):
            return [Malformed(harness="antigravity", session_id=self.session_id,
                              agent_id=self.agent_id, at=at, raw=data,
                              unterminated=unterminated, why=UNDECODABLE)]
        if not isinstance(entry, dict):
            return [Malformed(harness="antigravity", session_id=self.session_id,
                              agent_id=self.agent_id, at=at, raw=data,
                              unterminated=unterminated, why=NOT_OBJECT)]
        kind = entry.get("type")
        if not isinstance(kind, str):
            return [Malformed(harness="antigravity", session_id=self.session_id,
                              agent_id=self.agent_id, at=at,
                              raw=entry if self.keep_raw else data,
                              unterminated=unterminated, why=BAD_STRUCTURE)]
        common = dict(harness="antigravity", session_id=self.session_id,
                      agent_id=self.agent_id, at=at,
                      time=parse_timestamp(entry.get("created_at")) or UNKNOWN,
                      turn_id=entry.get("step_index", UNKNOWN), raw_kind=kind,
                      raw=entry if self.keep_raw else None)
        if kind != "PLANNER_RESPONSE":
            return [Unmapped(**common, keys=names(entry), meta=metadata(entry))]
        model = entry.get("model")
        fresh = entry.get("input_tokens")
        cache_read = (entry["cache_read_tokens"]
                      if "cache_read_tokens" in entry else UNKNOWN)
        if (not isinstance(model, str) or not _count(fresh)
                or (cache_read is not UNKNOWN and not _count(cache_read))):
            return [Malformed(harness="antigravity", session_id=self.session_id,
                              agent_id=self.agent_id, at=at,
                              raw=entry if self.keep_raw else data,
                              unterminated=unterminated, why=BAD_STRUCTURE)]
        output = entry.get("output_tokens", UNKNOWN)
        request_id = f"planner:{entry.get('step_index', line)}:{line}"
        return [Request(**common, request_id=request_id, model=model, response_model=model,
                        provider="google", input_tokens=(fresh + cache_read
                                                         if cache_read is not UNKNOWN
                                                         else fresh),
                        cache_read_input_tokens=cache_read,
                        cache_creation_input_tokens=UNKNOWN, output_tokens=output,
                        reasoning_output_tokens=UNKNOWN)]

    def finish(self) -> list[Any]:
        if self.path is None:
            return []
        session_dir = conversation_dir(Path(self.path))
        if session_dir is None:
            return []
        found = tracking_files(session_dir)
        out: list[Any] = []
        for rel in found.files:
            out.extend(self._tracking_records(session_dir, rel))
        if found.skipped:
            out.append(self._note(TRACKING_SKIPPED, {"files": found.skipped}))
        if not found.files and not found.skipped:
            out.append(self._note(TRACKING_NONE, {}))
        return out

    def _note(self, kind: str, meta: dict[str, Any]) -> Unmapped:
        return Unmapped(harness="antigravity", session_id=self.session_id,
                        agent_id=self.agent_id, raw_kind=kind, meta=meta)

    def _tracking_records(self, session_dir: Path, rel: str) -> list[Unmapped]:
        try:
            data = (session_dir / rel).read_bytes()
        except OSError:
            return [Unmapped(harness="antigravity", session_id=self.session_id,
                             agent_id=self.agent_id, linked=rel)]
        out: list[Unmapped] = []
        offset = 0
        for number, line in enumerate(data.splitlines(keepends=True), start=1):
            start, offset = offset, offset + len(line)
            if not line.strip():
                continue
            at = {"line": number, "offset": start}
            try:
                entry = json.loads(line)
            except (UnicodeDecodeError, json.JSONDecodeError):
                entry = None
            if not isinstance(entry, dict):
                out.append(Unmapped(harness="antigravity", session_id=self.session_id,
                                    agent_id=self.agent_id, at=at, linked=rel))
                continue
            kind = entry.get("type")
            out.append(Unmapped(
                harness="antigravity", session_id=self.session_id,
                agent_id=self.agent_id, at=at,
                time=parse_timestamp(entry.get("created_at")) or UNKNOWN,
                turn_id=entry.get("step_index", UNKNOWN),
                raw_kind=kind if isinstance(kind, str) else "",
                raw=entry if self.keep_raw else None,
                keys=names(entry), meta=metadata(entry), linked=rel))
        return out


class Tracking:
    """The subagent tracking files of one conversation folder: `files`, relative to it in
    `/` form and in order, and how many more were `skipped` for the caps."""

    def __init__(self, files: list[str], skipped: int):
        self.files = files
        self.skipped = skipped


def conversation_dir(transcript: Path) -> Path | None:
    """The conversation's own folder (`brain/<id>`) from its transcript's path
    (`brain/<id>/.system_generated/logs/transcript.jsonl`), None for a path not laid out
    so."""
    parts = transcript.parts
    if len(parts) < 5 or parts[-3:-1] != (".system_generated", "logs"):
        return None
    return transcript.parents[2]


def tracking_files(session_dir: Path) -> Tracking:
    """The subagent tracking files under `session_dir`, by the rule the module docstring
    gives; a folder that can't be listed has none."""
    candidates: list[tuple[str, int]] = []
    for here, prefix in _search_dirs(session_dir):
        try:
            entries = sorted(here.iterdir(), key=lambda item: item.name)
        except OSError:
            continue
        for item in entries:
            if (item.is_symlink() or item.suffix.lower() != ".jsonl"
                    or "subagent" not in item.name.lower()):
                continue
            try:
                st = item.lstat()
            except OSError:
                continue
            if not item.is_file():
                continue
            candidates.append((prefix + item.name, st.st_size))
    candidates.sort()
    files: list[str] = []
    skipped = 0
    budget = TRACKING_MAX_MIB * 1024 * 1024
    taken = 0
    for rel, size in candidates:
        if len(files) >= TRACKING_FILES_MAX or taken + size > budget:
            skipped += 1
            continue
        files.append(rel)
        taken += size
    return Tracking(files, skipped)


def _search_dirs(session_dir: Path) -> list[tuple[Path, str]]:
    out = [(session_dir, "")]
    try:
        below = sorted(session_dir.iterdir(), key=lambda item: item.name)
    except OSError:
        return out
    out.extend((item, item.name + "/") for item in below
               if not item.is_symlink() and item.is_dir())
    return out


def names(entry: dict[str, Any]) -> tuple[str, ...]:
    """A record's key names and its objects' key names one level down, names only, by
    the rule the module docstring gives."""
    out: list[str] = []
    for key, value in list(entry.items())[:TOP_KEYS_MAX]:
        if not _field_name(key):
            continue
        out.append(key)
        if isinstance(value, dict) and value and all(_inner_name(k) for k in value):
            out.extend(f"{key}.{name}" for name in list(value)[:KEYS_MAX])
    return tuple(out)


def metadata(entry: dict[str, Any]) -> dict[str, Any]:
    """The values of a record's top-level metadata keys that are one word or less;
    no nested value shows."""
    out: dict[str, Any] = {}
    for key, value in entry.items():
        if _field_name(key) and _meta_key(key) and _shown(value):
            out[key] = value
    return out


def _field_name(key: Any) -> bool:
    return isinstance(key, str) and _FIELD_NAME.fullmatch(key) is not None


def _inner_name(key: Any) -> bool:
    return isinstance(key, str) and _INNER_NAME.fullmatch(key) is not None


def _meta_key(key: str) -> bool:
    low = key.lower()
    return (low in _META_NAMES or low.endswith(("_at", "_id")) or key.endswith("Id")
            or "conversation" in low)


def _shown(value: Any) -> bool:
    if value is None or isinstance(value, (bool, int)):
        return True
    if isinstance(value, float):
        return math.isfinite(value)
    return (isinstance(value, str) and 0 < len(value) <= WORD_MAX_CHARS
            and not any(char.isspace() for char in value))


def _count(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


__all__ = ["KEYS_MAX", "TOP_KEYS_MAX", "TRACKING_FILES_MAX", "TRACKING_MAX_MIB",
           "TRACKING_NONE", "TRACKING_SKIPPED", "WORD_MAX_CHARS", "Mapper", "Tracking", "conversation_dir",
           "metadata", "names", "tracking_files"]
