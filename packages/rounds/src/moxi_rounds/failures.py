"""The failures of a red CI run, and which of a candidate's the target's own run has.

A failure is `{"job": <name>, "test": <id or None>}`: one for each test a failed job's
log names in pytest's `FAILED <id>` lines (`FAILED_LINE`), or the job alone when its log
names none (`of_run`); a job that stands for another job of the target's full run (a
`ci.workflows` entry's `stands_for`, whose key is the job's name or a matrix pattern it
matches, `ci.stood_for`) also holds that job's name as `stands_for`. A job
failed when it completed with a conclusion of
`FAILED_CONCLUSIONS`; a job cancelled beside a failing one is not counted.

`tests_of_job_log` reads those lines from one job's own log, every step's lines each
after its time stamp; `tests_of_log` reads them from the text `gh run view --log-failed`
prints for a whole run, each line `<job>\\t<step>\\t<line>`. Colour codes are left out.

**The target's own** (`new` gives the rest). A candidate's failure is compared with the
job of the target's run it stands for, its `stands_for`, else the job of its own name.
A failed test is the target's own only when the target's run has that same test
failing, in any job; tests are compared by id across jobs, so a candidate's scoped job
is compared test by test with the target's full one, and a job of the target's that
failed with no test named excuses no test. A failure whose log names no test (a
whole-tree step, a setup step, a timeout) is the target's own only when the target's
run has that job failing with no test named either, so a red target never excuses a
candidate's whole-tree failure for a test it fails.

**Halving** (`split`). A red group that no failure pins on one member is split in two:
in merge order (`halves`) when no member is implicated, else with the implicated members
(`implicated`) dealt across the two halves and the others the other way round, so each
half holds about half the suspects. Each half keeps merge order, and their sizes differ by
at most one.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Iterable, Mapping, Sequence

from . import ci

#: A pytest line naming a failed test: `FAILED <path>::<test>`.
FAILED_LINE = re.compile(r"(?:^|\s)FAILED (\S+::\S+)")
#: The conclusions of a job that failed.
FAILED_CONCLUSIONS = ("failure", "timed_out", "startup_failure")
_COLOUR = re.compile(r"\x1b\[[0-9;]*m")


def tests_of_log(text: str) -> dict[str, list[str]]:
    """The tests each job's log names as failed, by job, in the order first named."""
    found: dict[str, list[str]] = {}
    for line in text.splitlines():
        parts = _COLOUR.sub("", line).split("\t", 2)
        if len(parts) < 3:
            continue
        for match in FAILED_LINE.finditer(parts[2]):
            tests = found.setdefault(parts[0], [])
            if match.group(1) not in tests:
                tests.append(match.group(1))
    return found


def tests_of_job_log(text: str) -> list[str]:
    """The tests one job's log names as failed, in any of its steps, in the order first
    named."""
    found: list[str] = []
    for line in text.splitlines():
        for match in FAILED_LINE.finditer(_COLOUR.sub("", line)):
            if match.group(1) not in found:
                found.append(match.group(1))
    return found


def failed_of(jobs: Iterable[Mapping], names: Sequence[str] | None = None) -> list[Mapping]:
    """The jobs that failed, of `names` only when given."""
    return [one for one in jobs
            if one.get("status") == "completed"
            and one.get("conclusion") in FAILED_CONCLUSIONS
            and (names is None or one.get("name") in names)]


def failed_jobs(jobs: Iterable[Mapping], names: Sequence[str] | None = None) -> list[str]:
    """The names of the jobs that failed, of `names` only when given."""
    return [str(one.get("name")) for one in failed_of(jobs, names)]


def of_run(jobs: Sequence[str], tests: Mapping[str, Sequence[str]],
           stands_for: Mapping[str, str] | None = None) -> list[dict]:
    """A run's failures from its failed `jobs` and the `tests` their logs name, each of
    a job `stands_for` maps, by its name or a pattern it matches (`ci.stood_for`),
    holding the job it stands for."""
    found = []
    for job in jobs:
        named = tests.get(job) or ()
        each = [{"job": job, "test": test} for test in named] or [{"job": job,
                                                                   "test": None}]
        stood = ci.stood_for(stands_for, job) if stands_for else None
        if stood is not None:
            for one in each:
                one["stands_for"] = stood
        found.extend(each)
    return found


def is_own(failure: Mapping, target: Sequence[Mapping]) -> bool:
    """Whether the target's failures `target` have `failure`, compared with the job it
    stands for."""
    test = failure.get("test")
    if test is not None:
        return any(one.get("test") == test for one in target)
    job = failure.get("stands_for") or failure.get("job")
    return any(one.get("test") is None and one.get("job") == job for one in target)


def new(candidate: Sequence[Mapping], target: Sequence[Mapping]) -> list[dict]:
    """The candidate's failures that are not the target's own."""
    return [dict(one) for one in candidate if not is_own(one, target)]


def resolved_path(failure: Mapping, tracked: Sequence[str],
                  workflows: Sequence[Mapping]) -> tuple[str | None, str]:
    """Resolve a failed test's path in ``tracked``.

    The id's path stands directly when tracked, or by one unique suffix.  Where a
    suffix has several matches, a configured matrix job may narrow it only when one
    captured field is one recorded picked unit and exactly one matching path contains
    that unit as a component.  The second value records how the answer was reached, or
    why there is none.
    """
    test = failure.get("test")
    if not isinstance(test, str) or not test:
        return None, "the failure names no test"
    raw = test.split("::", 1)[0]
    paths = list(dict.fromkeys(str(one) for one in tracked))
    if raw in paths:
        return raw, "the id is a tracked path"
    matches = [one for one in paths if one.endswith("/" + raw)]
    if len(matches) == 1:
        return matches[0], "one tracked path has the id as its suffix"
    if not matches:
        return None, "no tracked path has the id as its suffix"
    job = str(failure.get("job") or "")
    picked: list[str] = []
    patterns: list[str] = []
    for flow in workflows:
        units = [str(one) for one in flow.get("picked") or ()]
        for entry in flow.get("jobs") or ():
            pattern = entry.get("matrix")
            if isinstance(pattern, str) and _matrix_fields(pattern, job) is not None:
                fields = _matrix_fields(pattern, job) or ()
                exact = [field for field in fields if field in units]
                if len(exact) == 1:
                    picked.extend(exact)
                    patterns.append(pattern)
    units = list(dict.fromkeys(picked))
    if len(units) != 1:
        return None, "several tracked paths match and no matrix names one picked unit"
    narrowed = [one for one in matches if units[0] in one.split("/")]
    if len(narrowed) != 1:
        return None, "the matrix unit does not name one matching tracked path"
    return narrowed[0], f"matrix {patterns[0]} names picked unit {units[0]}"


def unit_of(path: str | None, picked: Sequence[str]) -> str | None:
    """The one picked unit that is a component of ``path``, else None."""
    if path is None:
        return None
    components = set(path.split("/"))
    found = list(dict.fromkeys(str(one) for one in picked if str(one) in components))
    return found[0] if len(found) == 1 else None


def fixed_unit(failure: Mapping, workflows: Sequence[Mapping]) -> str | None:
    """The one picked unit of the fixed job that recorded ``failure``, else None."""
    job = str(failure.get("job") or "")
    found: list[str] = []
    for flow in workflows:
        jobs = flow.get("jobs") or ()
        if any(one.get("name") == job and not one.get("matrix") for one in jobs):
            picked = [str(one) for one in flow.get("picked") or ()]
            if len(picked) == 1:
                found.extend(picked)
    units = list(dict.fromkeys(found))
    return units[0] if len(units) == 1 else None


def evidence(failures: Sequence[Mapping], tracked: Sequence[str],
             workflows: Sequence[Mapping], members: Sequence[Mapping]) -> dict:
    """Rank ``failures`` against members' exact paths and reached units.

    Each member mapping names ``key``, ``paths`` and ``reach`` (None when unavailable).
    The returned record is fit for the append-only queue log and has ``rank`` of
    ``unique``, ``none`` or ``several`` plus ``suspect`` where unique.
    """
    picked = [str(unit) for flow in workflows for unit in flow.get("picked") or ()]
    details = []
    named: list[object] = []
    for failure in failures:
        path, resolution = resolved_path(failure, tracked, workflows)
        unit = unit_of(path, picked) or fixed_unit(failure, workflows)
        exact = [one.get("key") for one in members if path in set(one.get("paths") or ())]
        candidates = exact or ([one.get("key") for one in members
                                if unit is not None and unit in set(one.get("reach") or ())])
        candidates = [one for index, one in enumerate(candidates)
                      if one is not None and one not in candidates[:index]]
        named.extend(candidates)
        details.append({"failure": dict(failure), "path": path,
                        "resolution": resolution, "unit": unit,
                        "candidates": candidates})
    union = [one for index, one in enumerate(named) if one not in named[:index]]
    rank = "unique" if len(union) == 1 else "none" if not union else "several"
    return {"rank": rank, "suspect": union[0] if len(union) == 1 else None,
            "picked": list(dict.fromkeys(picked)), "failures": details,
            "members": [dict(one) for one in members]}


def implicated(record: Mapping) -> list:
    """The members an evidence `record`'s failures name as candidates, in the order
    first named."""
    named = [one for failure in record.get("failures") or ()
             for one in failure.get("candidates") or ()]
    return [one for index, one in enumerate(named) if one not in named[:index]]


def halves(members: Sequence) -> tuple[list, list]:
    """`members` split in two in their order, the first half the larger."""
    middle = (len(members) + 1) // 2
    return list(members[:middle]), list(members[middle:])


def split(members: Sequence, implicated: Collection) -> tuple[list, list]:
    """`members` split in two, each half in their order: `halves(members)` when none is
    in `implicated`, else the implicated ones' first half with the others' second half,
    and the implicated ones' second half with the others' first."""
    named = [index for index, one in enumerate(members) if one in implicated]
    if not named:
        return halves(members)
    others = [index for index in range(len(members)) if index not in named]
    named_first, named_second = halves(named)
    others_first, others_second = halves(others)
    return ([members[index] for index in sorted(named_first + others_second)],
            [members[index] for index in sorted(named_second + others_first)])


def comparison(candidate: Sequence[Mapping], target_event: Mapping,
               target_failures: Sequence[Mapping]) -> list[dict]:
    """Classify each candidate failure as target-own, new, or not compared."""
    result = []
    for failure in candidate:
        if is_own(failure, target_failures):
            word = "target-own"
        elif _reached(failure, target_event, target_failures):
            word = "new"
        else:
            word = "not compared"
        result.append({"failure": dict(failure), "result": word})
    return result


def _reached(failure: Mapping, target_event: Mapping,
             target_failures: Sequence[Mapping]) -> bool:
    """Whether the target run reached the job ``failure`` is compared with."""
    if target_event.get("event") == "green":
        return True
    job = str(failure.get("stands_for") or failure.get("job") or "")
    if job == "local" and target_event.get("local_reached"):
        return True
    if any(one.get("job") == job and one.get("test") is not None
           for one in target_failures):
        return True
    return any(one.get("name") == job and one.get("reading") in ("green", "red")
               for flow in target_event.get("workflows") or ()
               for one in flow.get("jobs") or ())


def _matrix_fields(pattern: str, name: str) -> tuple[str, ...] | None:
    """The fields matched by ``*`` in a configured matrix pattern."""
    parts = pattern.split("*")
    expression = "^" + "(.*?)".join(map(re.escape, parts)) + "$"
    match = re.fullmatch(expression, name)
    return None if match is None else tuple(match.groups())


def said(failures: Sequence[Mapping]) -> str:
    """The failures in words: `job` or `job: test`, comma-separated."""
    return ", ".join(str(one.get("job")) if one.get("test") is None
                     else f"{one.get('job')}: {one.get('test')}" for one in failures)


__all__ = [
    "FAILED_CONCLUSIONS",
    "FAILED_LINE",
    "comparison",
    "evidence",
    "failed_jobs",
    "failed_of",
    "fixed_unit",
    "halves",
    "implicated",
    "is_own",
    "new",
    "of_run",
    "resolved_path",
    "said",
    "split",
    "tests_of_job_log",
    "tests_of_log",
    "unit_of",
]
