"""Read a push's whole changed blobs, commit messages and new names for a caller's scan."""

from __future__ import annotations

import subprocess
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from enum import StrEnum
from functools import partial
from typing import Literal

from moxi_repo.added import NO_REPLACE, ReadError, read_added
from moxi_repo.outgoing import in_parts

READ_TIMEOUT_S = 30.0


class BlobReadError(ReadError):
    """A read of blob sizes or contents failed."""


def _batch(git, option: str, ids: list[str]) -> bytes:
    try:
        done = git(
            NO_REPLACE, "cat-file", option,
            stdin_data=("\n".join(ids) + "\n").encode("ascii"),
            timeout_s=READ_TIMEOUT_S, binary=True,
        )
    except subprocess.TimeoutExpired:
        raise BlobReadError(f"git cat-file ran past {int(READ_TIMEOUT_S)} s") from None
    except OSError as exc:
        raise BlobReadError(f"git cat-file could not start ({exc})") from None
    if done.returncode != 0:
        lines = (done.stderr or "").strip().splitlines()
        raise BlobReadError(f"git cat-file exited {done.returncode}"
                            + (f": {lines[-1]}" if lines else ""))
    return done.stdout or b""


def _size(raw: str) -> int:
    if raw.isascii() and raw.isdecimal():
        return int(raw)
    raise BlobReadError("git cat-file returned a non-numeric object size")


def blob_sizes(git, ids: Iterable[str]) -> dict[str, int]:
    """The size in bytes of each blob by id. Other object types are left out."""
    ids = list(dict.fromkeys(ids))
    if not ids:
        return {}
    data = _batch(git, "--batch-check=%(objectname) %(objecttype) %(objectsize)", ids)
    lines = data.decode("ascii", "replace").splitlines()
    if len(lines) != len(ids):
        raise BlobReadError("git cat-file gave fewer or more sizes than requested")
    out = {}
    for line in lines:
        parts = line.split()
        if len(parts) == 2 and parts[1] == "missing":
            raise BlobReadError(f"git has no object {parts[0]}")
        if len(parts) != 3:
            raise BlobReadError("git cat-file gave a line that can't be read")
        if parts[1] == "blob":
            out[parts[0]] = _size(parts[2])
    return out


def _contents(git, ids: Iterable[str], *, blobs_only: bool) -> dict[str, bytes]:
    ids = list(dict.fromkeys(ids))
    if not ids:
        return {}
    data = _batch(git, "--batch", ids)
    out = {}
    position = 0
    for _ in ids:
        end = data.find(b"\n", position)
        if end < 0:
            raise BlobReadError("git cat-file --batch ended early")
        parts = data[position:end].decode("ascii", "replace").split()
        if len(parts) != 3:
            raise BlobReadError(f"git cat-file --batch: {' '.join(parts) or 'an empty line'}")
        oid, kind, raw_size = parts
        position = end + 1
        end = position + _size(raw_size)
        if end >= len(data):
            raise BlobReadError("git cat-file --batch ended early")
        if data[end:end + 1] != b"\n":
            raise BlobReadError("git cat-file --batch did not end an object")
        if not blobs_only or kind == "blob":
            out[oid] = data[position:end]
        position = end + 1
    return out


def blob_contents(git, ids: Iterable[str]) -> dict[str, bytes]:
    """Whole object contents by id, from one batch read."""
    return _contents(git, ids, blobs_only=False)


def read_blobs(
    git, ids: Iterable[str], *, max_bytes: int | None = None
) -> tuple[dict[str, bytes], dict[str, int]]:
    """Contents by id and sizes by id of blobs over the cap. Other object types are left out."""
    if max_bytes is None:
        return _contents(git, ids, blobs_only=True), {}
    sizes = blob_sizes(git, ids)
    oversized = {oid: size for oid, size in sizes.items() if size > max_bytes}
    return blob_contents(git, (oid for oid in sizes if oid not in oversized)), oversized


class ScanPlace(StrEnum):
    """Places that can be distinguished from files named `@message` or `@path`."""

    MESSAGE = "@message"
    NAME = "@path"


@dataclass(frozen=True)
class ScanMatch[Hit]:
    """The caller's hit, its 1-based line and the matched text kept in memory."""

    hit: Hit
    line: int | None
    matched: str = field(default="", repr=False, compare=False)


type Scan[Hit] = Callable[[str, str], tuple[Iterable[ScanMatch[Hit]], bool]]


@dataclass(frozen=True)
class PushFinding[Hit]:
    """A hit in a pushed commit. `place` can be printed. `path` is the raw file name."""

    commit: str
    kind: Literal["file", "message", "name"]
    place: str
    hit: Hit
    path: str | None = field(default=None, repr=False)
    matched: str = field(default="", repr=False, compare=False)


@dataclass(frozen=True)
class OversizedBlob:
    """One changed blob over the cap and where it was found."""

    commit: str
    place: str
    size_bytes: int
    path: str = field(repr=False)


@dataclass(frozen=True)
class PushScan[Hit]:
    findings: tuple[PushFinding[Hit], ...]
    oversized: tuple[OversizedBlob, ...]
    incomplete: bool


def _additions(git, part: tuple[str, ...]):
    try:
        return read_added(
            partial(git, timeout_s=READ_TIMEOUT_S),
            commits=part, want=("files", "message", "paths"),
        )
    except subprocess.TimeoutExpired:
        raise ReadError(f"a git read ran past {int(READ_TIMEOUT_S)} s") from None
    except OSError as exc:
        raise ReadError(f"git could not start ({exc})") from None


def scan_push[Hit](
    git, commits: Iterable[str], address: str, scan: Scan[Hit], *,
    max_bytes: int | None = None,
) -> PushScan[Hit]:
    """Scan what the ordered commit ids add, 200 commits at a time.

    `scan(text, place)` returns hits and whether the scan was incomplete. The place is a
    file's path, `ScanPlace.MESSAGE` or `ScanPlace.NAME`. The caller supplies hit objects
    safe to print. Each pair of file path and blob id is judged once, at its first commit.
    A name with a hit is printed by number wherever that path occurs in the results.
    Git failures raise `ReadError`. Progress lines name the address.
    """
    findings: list[PushFinding[Hit]] = []
    oversized = []
    incomplete = False
    judged: set[tuple[str, str]] = set()
    shown: dict[str, str] = {}
    for part in in_parts(commits, address):
        batches = _additions(git, part)
        pairs = {}
        for commit, batch in zip(part, batches, strict=True):
            for pair in batch.files:
                if pair not in judged:
                    pairs.setdefault(pair, commit)
        judged.update(pairs)
        contents, sizes = read_blobs(git, (oid for _, oid in pairs), max_bytes=max_bytes)
        for (path, oid), commit in pairs.items():
            if oid in sizes:
                oversized.append(OversizedBlob(commit, path, sizes[oid], path))
            if oid in contents:
                hits, unfinished = scan(contents[oid].decode("utf-8", "surrogateescape"), path)
                incomplete |= unfinished
                findings.extend(PushFinding(commit, "file", path, match.hit,
                                            path=path, matched=match.matched)
                                for match in hits)
        for commit, batch in zip(part, batches, strict=True):
            short = commit[:12]
            hits, unfinished = scan(batch.message.rstrip("\n"), ScanPlace.MESSAGE)
            incomplete |= unfinished
            findings.extend(PushFinding(commit, "message", f"message line {match.line} of {short}",
                                        match.hit, matched=match.matched)
                            for match in hits)
            for number, path in batch.paths:
                hits, unfinished = scan(path, ScanPlace.NAME)
                incomplete |= unfinished
                place = f"path {number} of {short}"
                for match in hits:
                    findings.append(PushFinding(commit, "name", place, match.hit,
                                                path=path, matched=match.matched))
                    shown.setdefault(path, place)
    return PushScan(
        tuple(replace(item, place=shown[item.path])
              if item.kind == "file" and item.path in shown else item for item in findings),
        tuple(replace(item, place=shown[item.path]) if item.path in shown else item
              for item in oversized),
        incomplete=incomplete,
    )
