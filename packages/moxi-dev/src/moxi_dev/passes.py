"""Join pre-check parts handed to moxi-dev by its caller.

This module keeps no record.  It parses JSON objects from a stream, selects the newest
object for each part at one commit and base, and answers whether lint and test shards
cover a package.  The durable record belongs to the caller.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from typing import Any, TextIO


class PartsError(ValueError):
    """A handed part cannot be read; the message says why."""


def read(fh: TextIO) -> list[dict[str, Any]]:
    """Read one JSON object per non-empty line from `fh`."""
    found: list[dict[str, Any]] = []
    for number, line in enumerate(fh, 1):
        if not line.strip():
            continue
        try:
            entry = json.loads(line)
        except json.JSONDecodeError as exc:
            raise PartsError(f"part line {number} is not JSON ({exc.msg})") from exc
        if not isinstance(entry, dict):
            raise PartsError(f"part line {number} is not an object")
        found.append(entry)
    return found


def at(entries: Iterable[Mapping[str, Any]], commit: str, base: str
       ) -> list[dict[str, Any]]:
    """The latest handed entry for each part at `commit` under `base`.

    Later objects supersede earlier ones with the same part key. Objects for another
    commit or base do not describe this pass and are ignored.
    """
    latest: dict[str, dict[str, Any]] = {}
    for raw in entries:
        if raw.get("commit") != commit or raw.get("base") != base:
            continue
        part = raw.get("part")
        entry = raw.get("entry", raw)
        if not isinstance(entry, Mapping):
            raise PartsError("a handed part's entry is not an object")
        if not isinstance(part, str):
            part = part_id(entry)
        if not part:
            raise PartsError("a handed part names no part")
        latest[part] = dict(entry)
    return list(latest.values())


def part_id(entry: Mapping[str, Any]) -> str | None:
    """The stable part id described by `entry`, or None when it describes none."""
    kind = entry.get("kind")
    if kind == "static" and isinstance(entry.get("step"), str):
        return f"static:{entry['step']}"
    if kind == "stamps":
        return "stamps"
    if kind == "lint":
        return "lint"
    if kind == "tests" and isinstance(entry.get("package"), str) \
            and isinstance(entry.get("shard"), str):
        return f"tests:{entry['package']}:{entry['shard']}"
    return None


def passed(entries: Iterable[Mapping[str, Any]], part: str) -> bool:
    """Whether the latest entry for `part` is an uncut pass."""
    latest = None
    for entry in entries:
        if part_id(entry) == part:
            latest = entry
    return bool(latest and latest.get("ok") is True and latest.get("cut") is not True)


def lint_passed(entries: Iterable[Mapping[str, Any]], packages: Sequence[str]) -> bool:
    """Whether one lint entry passed every package in `packages`."""
    latest: Mapping[str, Any] | None = None
    for entry in entries:
        if part_id(entry) == "lint":
            latest = entry
    if latest is None or latest.get("ok") is not True or latest.get("cut") is True:
        return False
    rows = latest.get("packages")
    if not isinstance(rows, list):
        return False
    by_name = {row.get("package"): row for row in rows if isinstance(row, Mapping)}
    return all(name in by_name and by_name[name].get("ok") is True for name in packages)


def tests_passed(entries: Iterable[Mapping[str, Any]], package: str, base: str) -> bool:
    """Whether passing shards cover every residue for `package` under `base`.

    Coverage is judged at the largest denominator seen. A coarser passing shard covers
    each finer residue congruent to it. Every covering shard must name how many tests it
    selected (possibly zero for a shard a split left empty) and must have run the
    package's browser tests, or state that it has none. At least one passing shard must
    have selected a test, unless a passing whole-package shard selected none because
    every test was held. Empty split shards can cover residues left empty by a split,
    but cannot make a package with tests outside those shards pass.
    """
    rows = [entry for entry in entries
            if entry.get("kind") == "tests" and entry.get("package") == package
            and entry.get("base") == base]
    if not rows:
        return False
    shards: list[tuple[int, int, Mapping[str, Any]]] = []
    for entry in rows:
        parsed = shard(entry.get("shard"))
        if parsed is not None:
            shards.append((*parsed, entry))
    if not shards:
        return False
    largest = max(n for _, n, _ in shards)
    for residue in range(largest):
        covering = [entry for k, n, entry in shards if residue % n == k - 1]
        if not any(_test_passed(entry) for entry in covering):
            return False
    return any(_test_passed(entry)
               and (entry["selected"] > 0 or (k, n) == (1, 1))
               for k, n, entry in shards)


def shard(value: object) -> tuple[int, int] | None:
    """A valid one-based power-of-two `k/n`, or None."""
    if not isinstance(value, str):
        return None
    try:
        k_text, n_text = value.split("/", 1)
        k, n = int(k_text), int(n_text)
    except ValueError:
        return None
    return (k, n) if n >= 1 and not n & (n - 1) and 1 <= k <= n else None


def _test_passed(entry: Mapping[str, Any]) -> bool:
    selected = entry.get("selected")
    return (entry.get("ok") is True and entry.get("cut") is not True
            and isinstance(selected, int) and not isinstance(selected, bool)
            and selected >= 0 and entry.get("browser") in ("ran", "none"))


__all__ = ["PartsError", "at", "lint_passed", "part_id", "passed", "read", "shard",
           "tests_passed"]
