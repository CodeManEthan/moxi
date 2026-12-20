"""Pure parts of a red batch's focused retest and its rolling flake list.

``place`` resolves pytest ids to tracked paths and groups them by CI job and run
directory. ``read_report`` reads the JUnit file a retest command writes. ``classed``
turns the two runs at main and the run at the candidate into the comparison result the
red path already understands.

The queue's ``flaky`` events are also read here. ``flake_count`` counts one test's
excuses in the preceding seven days, and ``flake_list`` returns tests whose newest
unbroken run of excuses includes a listing event and is still less than seven days old.
"""

from __future__ import annotations

import datetime as dt
import xml.etree.ElementTree as ET
from collections.abc import Mapping, Sequence
from pathlib import Path

from . import ci
from . import failures as failing

WINDOW_S = 7 * 24 * 60 * 60
ARGV_CHARS = 30_000

PASSED = "passed"
FAILED = "failed"
SKIPPED = "skipped"

#: What `read_report` says of a report no run wrote.
MISSING = "missing"

FAILS_MAIN = "fails at main"
FLAKY_MAIN = "flaky at main"
PASSES_MAIN = "passes at main"
NOT_AT_MAIN = "not at main"
NOT_REPRODUCED = "not reproduced"


def place(failures: Sequence[Mapping], candidate_paths: Sequence[str],
          main_paths: Sequence[str], workflows: Sequence[Mapping],
          jobs: Sequence[str] = ()) -> tuple[list[dict], list[dict], str | None]:
    """Place ``failures`` in the worktree.

    The returned tests keep failure order. Each has its resolved tracked ``path`` and
    the relative ``dir`` to run from. Tests tracked only at the candidate are marked
    ``not_at_main`` and need no group. The groups are unique ``(job, dir)`` pairs in
    first-seen order. The last value says why no exact placement was possible.
    """
    tests: list[dict] = []
    groups: list[dict] = []
    main = set(main_paths)
    for failure in failures:
        job = str(failure.get("job") or "")
        if jobs and not any(ci.matches(pattern, job) for pattern in jobs):
            return [], [], "the job is outside the retest's jobs"
        path, _resolution = failing.resolved_path(failure, candidate_paths, workflows)
        if path is None:
            return [], [], "an id resolves to no one path"
        test = str(failure.get("test") or "")
        raw = test.split("::", 1)[0]
        suffix = path.removesuffix(raw).rstrip("/")
        run_dir = suffix or "."
        record = {**dict(failure), "path": path, "dir": run_dir,
                  "not_at_main": path not in main}
        tests.append(record)
        if record["not_at_main"]:
            continue
        group = next((one for one in groups
                      if one["job"] == job and one["dir"] == run_dir), None)
        if group is None:
            group = {"job": job, "dir": run_dir, "tests": []}
            groups.append(group)
        group["tests"].append(test)
    return tests, groups, None


def argv(command: Sequence[str], values: Mapping[str, object],
         tests: Sequence[str]) -> tuple[str, ...]:
    """Fill a retest command, expanding the standalone ``{tests}`` word."""
    words: list[str] = []
    for word in command:
        if word == "{tests}":
            words.extend(str(one) for one in tests)
            continue
        filled = str(word)
        for key, value in values.items():
            if key != "tests":
                filled = filled.replace("{" + key + "}", str(value))
        words.append(filled)
    return tuple(words)


def too_long(words: Sequence[str]) -> bool:
    """Whether ``words`` exceed the retest's conservative command-line bound."""
    return sum(len(str(word)) for word in words) + max(0, len(words) - 1) > ARGV_CHARS


def key_of(test: str) -> tuple[str, str]:
    """The JUnit ``(classname, name)`` pytest writes for a pytest test id."""
    address, bracket, parameters = test.partition("[")
    parts = address.split("::")
    module = parts[0].replace("\\", "/").replace("/", ".")
    if module.endswith(".py"):
        module = module[:-3]
    names = [module, *parts[1:]]
    name = names[-1] + (("[" + parameters) if bracket else "")
    return ".".join(names[:-1]), name


def read_report(path: Path, tests: Sequence[str]) -> tuple[dict[str, str | None], str]:
    """Read ``tests`` from a JUnit report.

    Each result is ``passed``, ``failed``, ``skipped`` or None. A missing report is
    ``missing``; XML that cannot be read is ``unreadable``; otherwise it is ``read``.
    Duplicate testcases leave that id without a result.
    """
    empty = {str(test): None for test in tests}
    try:
        root = ET.parse(path).getroot()
    except FileNotFoundError:
        return empty, MISSING
    except (OSError, ET.ParseError, ValueError):
        return empty, "unreadable"
    by_key: dict[tuple[str, str], list[str]] = {}
    for case in root.iter("testcase"):
        key = (str(case.get("classname") or ""), str(case.get("name") or ""))
        if any(child.tag in ("failure", "error") for child in case):
            result = FAILED
        elif any(child.tag == "skipped" for child in case):
            result = SKIPPED
        else:
            result = PASSED
        by_key.setdefault(key, []).append(result)
    found = {}
    for test in tests:
        matches = by_key.get(key_of(str(test))) or []
        found[str(test)] = matches[0] if len(matches) == 1 else None
    return found, "read"


def classed(main: Sequence[str | None], candidate: str | None, *,
            not_at_main: bool = False) -> tuple[str | None, str | None]:
    """The retest class and existing comparison result for one test."""
    if not_at_main:
        return NOT_AT_MAIN, "new"
    if len(main) != 2 or any(one not in (PASSED, FAILED) for one in main):
        return None, None
    if FAILED in main:
        return (FAILS_MAIN if main[0] == main[1] == FAILED else FLAKY_MAIN,
                "target-own")
    if candidate == FAILED:
        return PASSES_MAIN, "new"
    if candidate == PASSED:
        return NOT_REPRODUCED, None
    return None, None


def flake_key(test: Mapping) -> str:
    """The repo-wide key of a placed pytest id."""
    name = str(test.get("test") or "")
    tail = "::" + name.split("::", 1)[1] if "::" in name else ""
    return str(test.get("path") or "") + tail


def _at_s(event: Mapping) -> float | None:
    value = event.get("at")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    if not isinstance(value, str):
        return None
    try:
        return dt.datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def flake_count(events: Sequence[Mapping], key: str, now_s: float) -> int:
    """Count ``key``'s excuses under seven days before ``now_s``."""
    return sum(1 for event in events if event.get("event") == "flaky"
               and event.get("key") == key and (at_s := _at_s(event)) is not None
               and 0 <= now_s - at_s < WINDOW_S)


def flake_list(events: Sequence[Mapping], now_s: float) -> list[dict]:
    """The active flake list at ``now_s``, in first-listing order."""
    by_key: dict[str, list[tuple[float, Mapping]]] = {}
    for event in events:
        at_s = _at_s(event)
        key = event.get("key")
        if event.get("event") == "flaky" and isinstance(key, str) and at_s is not None \
                and at_s <= now_s:
            by_key.setdefault(key, []).append((at_s, event))
    listed: list[dict] = []
    for key, found in by_key.items():
        found.sort(key=lambda one: one[0])
        newest_s, newest = found[-1]
        if now_s - newest_s >= WINDOW_S:
            continue
        start = len(found) - 1
        while start and found[start][0] - found[start - 1][0] < WINDOW_S:
            start -= 1
        chain = found[start:]
        first_listed = next((one for one in chain if one[1].get("listed")), None)
        if first_listed is None:
            continue
        listed.append({"key": key, "test": newest.get("test"),
                       "path": newest.get("path"),
                       "count": flake_count(events, key, now_s),
                       "newest": newest.get("at"), "newest_s": newest_s,
                       "off_s": newest_s + WINDOW_S,
                       "batch": newest.get("batch"),
                       "batches": [one[1].get("batch") for one in chain],
                       "listed_at": first_listed[1].get("at")})
    return sorted(listed, key=lambda one: str(one["listed_at"]))


def said(tests: Sequence[Mapping]) -> str:
    """One retest's class counts and outcome for the lander's log."""
    classes = [one.get("class") for one in tests]
    return (f"{classes.count(FAILS_MAIN)} fail at main, "
            f"{classes.count(FLAKY_MAIN)} flaky, "
            f"{classes.count(PASSES_MAIN)} pass at main, "
            f"{classes.count(NOT_AT_MAIN)} not at main")


__all__ = [
    "ARGV_CHARS",
    "FAILED",
    "FAILS_MAIN",
    "FLAKY_MAIN",
    "MISSING",
    "NOT_AT_MAIN",
    "NOT_REPRODUCED",
    "PASSED",
    "PASSES_MAIN",
    "SKIPPED",
    "WINDOW_S",
    "argv",
    "classed",
    "flake_count",
    "flake_key",
    "flake_list",
    "key_of",
    "place",
    "read_report",
    "said",
    "too_long",
]
