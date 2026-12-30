"""A queue project's check in the cloud run in two parts (`settings.cloud_split`): the read
of each part's result and the judgment of the pair, which `cloud_check` records as the
one ordinary outcome of the request.

**The request** is a `check.split-requested` (`cloud_check.SPLIT_REQUESTED`): what a
`check.requested` holds, its `branch` the one an ordinary request would take, plus
`format` (1), the build's `pick`, a `deadline` and `parts`, a table each of the `part`
(`1/2`, `2/2`) and its own `branch`. Nothing is pushed to `branch`: each part's session
pushes to its part's branch, and the outcome names `branch`, so `cloud_check.result_of`
finds the end of a pair as it finds any other.

**A part's result** is the one file `PART_FILE` on top of the commit the sender pushed to
the part's branch, read as `cloud_check.read_branch` reads a result (one parent holding
the tip's tree, the file alone changed, `[skip ci]` in the message, a JSON object) and
each branch fetched by itself, its commit read by its id. The file holds `format` 1, the
request's line in the round's log (`request`), the `part`, the `receipt` that
`moxi-dev check --part K/2 --receipt PATH` wrote, and the evidence an ordinary result
holds (`exit`, `packages`, `failed_ids`, `flaky`, `environment_failures`, `notes`). A
file that names another request or part, or holds no receipt, is unusable.

**The pair** (`judge`), both branches read before anything is decided:

1. A part whose result is red by itself makes the pair red, whatever its peer holds, even
   missing or cut: its result names a failed test or a package not passed
   (`cloud_check.not_green` with `cloud_check.is_unfinished` false), or a common step of
   its receipt failed, which can be before any test was collected.
2. Else a part with no result yet is waited for until the request's `deadline`, and
   nothing is decided (`PENDING`); at the deadline the pair is unfinished.
3. Else a part that is unusable, or whose result says it didn't run to its end, makes
   the pair unfinished, with why.
4. Else both receipts must cover the check whole (`coverage`): parts 1/2 and 2/2, the same
   tip and base as the request, the same packages, those the request's pick holds, the
   same sessions in the same order, each with the same package, role, files, selector but
   its part, browser omission, collection, digest and omitted tests; each session's
   selected count the stride of its part over the collection, its ran count equal to it,
   the pair's ran counts summing to the collection, every session ended (pytest's 0, 1,
   or 5 with its empty half proved), every worker agreeing, and every common step of
   both passed. The receipt's `complete` is never read: it says only that a part was
   covered. Anything that differs makes the pair unfinished, the difference named.
5. Only then are the ordinary rules applied to the pair's evidence together
   (`aggregate`): green, red, or unfinished as `cloud_check` judges one result.

No part's result is ever an outcome: the pair writes one, and only once it is decided.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from . import check_line, cloud_check
from .cloud_check import GREEN, PENDING, RED, RESULT, UNFINISHED, UNUSABLE, Read

#: The file a part's session writes its result to, at the root of its part's branch.
PART_FILE = "CLOUD-CHECK-PART.json"
#: The format of a split request, of a part's file and of the receipt it holds.
FORMAT = 1
#: The parts of a pair, in order.
PARTS = ("1/2", "2/2")
#: What a part of the pair came to, as its outcome's `parts` names it: no result yet, a
#: result read, red by itself, unusable, or a result that didn't run to its end.
MISSING = "missing"
READ = "read"
#: The words of a receipt's common step that passed, or had nothing to do.
STEP_PASSED = ("pass", "none", "skipped")
#: pytest's exit codes of a session that ran to its end, and of one that ran no test.
SESSION_ENDED = (0, 1, 5)
NO_TESTS = 5
#: A session's fields that both parts' receipts must hold the same.
SAME_FIELDS = ("package", "role", "files", "browser", "collected", "digest", "omitted")


def parts_of(request: Mapping) -> list[dict]:
    """The parts of the split `request`, each `{"part", "branch"}`, in the order of
    `PARTS`; empty where it names them otherwise."""
    found = request.get("parts")
    if not isinstance(found, list):
        return []
    named = {one.get("part"): one for one in found if isinstance(one, dict)
             and isinstance(one.get("branch"), str) and one.get("branch")}
    if sorted(named) != list(PARTS) or len(found) != len(PARTS):
        return []
    return [{"part": part, "branch": str(named[part]["branch"])} for part in PARTS]


def read_part(cwd: Path, request: Mapping, part: Mapping, *, remote: str,
              within_s: float | None = None) -> Read:
    """What the branch of `part` of the split `request` holds (`cloud_check.read_branch`
    with `PART_FILE`), its file's own fields read too. Raises `cloud_check.ReadFailed`
    when git can't read the remote."""
    read = cloud_check.read_branch(cwd, remote=remote, branch=str(part["branch"]),
                                   tip=str(request["commit"]), file=PART_FILE,
                                   within_s=within_s)
    if read.data is None:
        return read
    why, data = list(read.why), read.data
    if data.get("format") != FORMAT:
        why.append(f"{PART_FILE} is of format {data.get('format')!r}, not {FORMAT}")
    if data.get("request") != request.get("n"):
        why.append(f"{PART_FILE} names request {data.get('request')!r}, not "
                   f"{request.get('n')}")
    if data.get("part") != part["part"]:
        why.append(f"{PART_FILE} names part {data.get('part')!r}, not {part['part']}")
    if not isinstance(data.get("receipt"), dict):
        why.append(f"{PART_FILE} holds no receipt")
    return Read(UNUSABLE if why else RESULT, read.head, tuple(why), data)


@dataclass(frozen=True)
class Pair:
    """What the pair of a split request came to (`judge`): its `state` (`GREEN`, `RED`,
    `UNFINISHED`, or `PENDING` while nothing is decided), why in lines, `parts` as the
    outcome names them, the pair's evidence taken together (`data`, None where it is
    not decided by it) and the commit of a part's result that is there (`result_commit`).
    `cause` is the cause a `check.unfinished` names."""

    state: str
    why: tuple[str, ...] = ()
    parts: tuple[dict, ...] = ()
    data: Mapping | None = None
    result_commit: str | None = None
    cause: str = UNFINISHED
    reads: Mapping[str, Read] = field(default_factory=dict)


def steps_failed(receipt: Mapping) -> list[str]:
    """The common steps of `receipt` that failed, each with what it says."""
    steps = receipt.get("steps")
    if not isinstance(steps, dict):
        return []
    return [f"{name} {value}" for name, value in steps.items()
            if isinstance(value, str) and value.startswith("fail")]


def steps_not_passed(receipt: Mapping) -> list[str]:
    """The common steps of `receipt` that neither passed nor had nothing to do."""
    steps = receipt.get("steps")
    if not isinstance(steps, dict) or not steps:
        return ["its receipt names no common step"]
    return [f"{name} {value!r}" for name, value in steps.items()
            if value not in STEP_PASSED]


def is_red(data: Mapping) -> bool:
    """Whether the part's result `data` is red by itself: a failed test named or a
    package not passed (the ordinary rules, not unfinished), or a common step of its
    receipt that failed."""
    receipt = data.get("receipt") if isinstance(data.get("receipt"), dict) else {}
    if steps_failed(receipt):
        return True
    return bool(cloud_check.not_green(data)) and not cloud_check.is_unfinished(data)


def why_red(data: Mapping) -> list[str]:
    receipt = data.get("receipt") if isinstance(data.get("receipt"), dict) else {}
    failed = steps_failed(receipt)
    return ([f"its step {one}" for one in failed]
            + [one for one in cloud_check.not_green(data)])


def _stride(collected: int, part: str) -> int:
    k, n = (int(one) for one in part.split("/"))
    return len(range(k - 1, collected, n))


def coverage(request: Mapping, first: Mapping, second: Mapping) -> list[str]:
    """What keeps the two parts' result files `first` (1/2) and `second` (2/2) of the
    split `request` from holding its check whole, a line each; empty when they do."""
    why: list[str] = []
    one, two = first.get("receipt") or {}, second.get("receipt") or {}
    for part, receipt in (("1/2", one), ("2/2", two)):
        if receipt.get("format") != FORMAT:
            why.append(f"the receipt of {part} is of format {receipt.get('format')!r}")
        if receipt.get("part") != part:
            why.append(f"the receipt of {part} names part {receipt.get('part')!r}")
        if receipt.get("tip") != request.get("commit"):
            why.append(f"the receipt of {part} names the tip "
                       f"{str(receipt.get('tip'))[:12]}, not "
                       f"{str(request.get('commit'))[:12]}")
        if receipt.get("base") != request.get("merge_base"):
            why.append(f"the receipt of {part} names the base "
                       f"{str(receipt.get('base'))[:12]}, not "
                       f"{str(request.get('merge_base'))[:12]}")
        not_passed = steps_not_passed(receipt)
        if not_passed:
            why.append(f"the common steps of {part} did not all pass: "
                       + ", ".join(not_passed))
    packages = [sorted(map(str, receipt.get("packages") or [])) for receipt in (one, two)]
    if packages[0] != packages[1]:
        why.append(f"the parts picked other packages: {', '.join(packages[0]) or 'none'} "
                   f"and {', '.join(packages[1]) or 'none'}")
    pick = request.get("pick")
    if isinstance(pick, list) and packages[0] != sorted(map(str, pick)):
        why.append(f"the parts picked {', '.join(packages[0]) or 'none'}, not the "
                   f"request's pick {', '.join(sorted(map(str, pick)))}")
    sessions = [receipt.get("sessions") for receipt in (one, two)]
    if not all(isinstance(found, list) for found in sessions):
        why.append("a receipt lists no sessions")
        return why
    if len(sessions[0]) != len(sessions[1]):
        why.append(f"the parts list {len(sessions[0])} and {len(sessions[1])} sessions")
        return why
    for at, (a, b) in enumerate(zip(*sessions, strict=True)):
        if not isinstance(a, dict) or not isinstance(b, dict):
            why.append(f"session {at + 1} is not a table in both receipts")
            continue
        name = f"session {at + 1} ({a.get('package')} {a.get('role')})"
        for key in SAME_FIELDS:
            if a.get(key) != b.get(key):
                why.append(f"{name} differs in {key}: {a.get(key)!r} and {b.get(key)!r}")
        selectors = [{key: value for key, value in (one.get("selector") or {}).items()
                      if key != "part"} for one in (a, b)]
        if selectors[0] != selectors[1]:
            why.append(f"{name} differs in its selector")
        collected = a.get("collected")
        if isinstance(collected, bool) or not isinstance(collected, int) \
                or a.get("digest") is None:
            why.append(f"{name} says nothing of what it collected")
            continue
        ran = []
        for part, entry in (("1/2", a), ("2/2", b)):
            if (entry.get("selector") or {}).get("part") != part:
                why.append(f"{name} of {part} ran under part "
                           f"{(entry.get('selector') or {}).get('part')!r}")
            if entry.get("agree") is not True:
                why.append(f"{name} of {part}: its workers collected differently")
            if entry.get("cut") or entry.get("exit") not in SESSION_ENDED:
                why.append(f"{name} of {part} did not run to its end (exit "
                           f"{entry.get('exit')!r})")
            elif entry.get("exit") == NO_TESTS and entry.get("empty") is not True:
                why.append(f"{name} of {part} ran no test and proves no empty half")
            if entry.get("selected") != _stride(collected, part):
                why.append(f"{name} of {part} selected {entry.get('selected')!r} of "
                           f"{collected}, not {_stride(collected, part)}")
            if entry.get("ran") != entry.get("selected"):
                why.append(f"{name} of {part} ran {entry.get('ran')!r} of "
                           f"{entry.get('selected')!r} selected")
            ran.append(entry.get("ran"))
        if all(isinstance(count, int) for count in ran) and sum(ran) != collected:
            why.append(f"{name} ran {ran[0]} and {ran[1]}, not the {collected} collected")
    return why


def aggregate(*found: Mapping) -> dict:
    """The evidence of the parts' results `found` taken together, as one ordinary result:
    each package passed only where every one says so, the failed, flaky and environment
    failures of each, and an exit of 0 where all are 0, 1 where all are 0 or 1, else the
    first that is neither."""
    first = found[0]
    exits = [data.get("exit") for data in found]
    if all(code == 0 and not isinstance(code, bool) for code in exits):
        code = 0
    elif all(code in cloud_check.GREEN_EXITS and not isinstance(code, bool)
             for code in exits):
        code = 1
    else:
        code = next(one for one in exits
                    if isinstance(one, bool) or one not in cloud_check.GREEN_EXITS)
    packages: dict = {}
    for data in found:
        named = data.get("packages")
        for name, value in (named.items() if isinstance(named, dict) else ()):
            packages[name] = (value if packages.get(name, cloud_check.PACKAGE_PASSED)
                              == cloud_check.PACKAGE_PASSED else packages[name])

    def joined(key: str) -> list | None:
        lists = [data.get(key) for data in found]
        if not all(isinstance(one, list) for one in lists):
            return None if key == "failed_ids" else []
        kept: list = []
        for one in lists:
            kept += [item for item in one if item not in kept]
        return kept

    return {"tip": first.get("tip"), "base": first.get("base"), "exit": code,
            "packages": packages, "failed_ids": joined("failed_ids"),
            "flaky": joined("flaky"), "environment_failures": joined("environment_failures")}


def judge(request: Mapping, reads: Mapping[str, Read], *, now_s: float) -> Pair:
    """What the pair of the split `request` comes to, by what its parts' branches hold
    (`reads`, by part, each read with `read_part`), as the module's docstring says;
    `now_s`, in seconds since the epoch, is weighed against the request's deadline."""
    named = parts_of(request)
    if not named:
        return Pair(UNFINISHED, ("the request names no two parts",))
    rows = {}
    for one in named:
        read = reads.get(one["part"])
        status = (MISSING if read is None or read.state == PENDING
                  else UNUSABLE if read.state == UNUSABLE
                  else RED if is_red(read.data or {})
                  else UNFINISHED if cloud_check.is_unfinished(read.data or {})
                  else READ)
        rows[one["part"]] = {"part": one["part"], "branch": one["branch"],
                             "result_commit": None if read is None else read.head,
                             "status": status, "reason": _reason(status, read)}
    available = next((row["result_commit"] for row in rows.values()
                      if row["status"] != MISSING and row["result_commit"]), None)

    def ended(state: str, why: list[str], *, data: Mapping | None = None,
              cause: str = UNFINISHED) -> Pair:
        return Pair(state, tuple(why), tuple(rows.values()), data, available, cause,
                    dict(reads))

    red = [row for row in rows.values() if row["status"] == RED]
    if red:
        why = [f"part {row['part']}: {row['reason']}" for row in red]
        data = aggregate(*(reads[part].data for part in PARTS
                           if rows[part]["status"] != MISSING
                           and reads[part].data is not None))
        return ended(RED, why, data=data)
    missing = [row for row in rows.values() if row["status"] == MISSING]
    unusable = [row for row in rows.values() if row["status"] in (UNUSABLE, UNFINISHED)]
    if unusable:
        return ended(UNFINISHED, [f"part {row['part']}: {row['reason']}" for row in unusable])
    if missing:
        deadline_s = check_line.seconds(request.get("deadline"))
        if deadline_s is None or now_s < deadline_s:
            return Pair(PENDING, tuple(f"part {row['part']} has no result yet on "
                                       f"{row['branch']}" for row in missing),
                        tuple(rows.values()), reads=dict(reads))
        for row in missing:
            row["reason"] = "no result by the deadline"
        return ended(UNFINISHED, [f"part {row['part']} gave no result by the deadline "
                                  f"{request.get('deadline')}" for row in missing],
                     cause=cloud_check.DEAD)
    first, second = (reads[part].data or {} for part in PARTS)
    differs = coverage(request, first, second)
    if differs:
        for row in rows.values():
            row["reason"] = "the pair does not cover the check whole"
        return ended(UNFINISHED, differs)
    data = aggregate(first, second)
    if cloud_check.is_unfinished(data):
        return ended(UNFINISHED, [cloud_check.why_unfinished(data)], data=data)
    not_green = cloud_check.not_green(data)
    return ended(RED if not_green else GREEN, not_green, data=data)


def _reason(status: str, read: Read | None) -> str | None:
    if status == MISSING:
        return "no result yet"
    if status == UNUSABLE:
        return "; ".join(read.why) or "its branch is not a result"
    data = read.data or {}
    if status == RED:
        return "; ".join(why_red(data))
    if status == UNFINISHED:
        return cloud_check.why_unfinished(data)
    return None


def part_branches(branch: str) -> list[dict]:
    """The parts a split request whose own branch is `branch` names, each `{"part",
    "branch"}`: the branch with `-p1` and `-p2` added."""
    return [{"part": part, "branch": f"{branch}-p{part[0]}"} for part in PARTS]


def as_part(request: Mapping, part: Mapping) -> dict:
    """The split `request` as the sender reads one `part` of it (`parts_of`): its `branch`
    the part's and `part` its name. Its sends are recorded by that branch, so the sends,
    the refusals and the state of each part are read as a request's are
    (`cloud_place.sends`, `cloud_place.standing`)."""
    return {**request, "branch": str(part["branch"]), "part": str(part["part"])}


def takes(split: Mapping | None, picked: object) -> bool:
    """Whether a check whose pick printed the packages `picked` (None where no pick ran)
    may be sent in two parts by the project's `split` table: every package its `with`
    names is in the pick."""
    named = None if not split else split.get("with")
    return (isinstance(named, list) and bool(named) and isinstance(picked, list | tuple)
            and set(named) <= {str(one) for one in picked})


def after_a_cut_pair(state, stage: str, request: Mapping) -> bool:
    """Whether the request at `request`'s tip just before it is a pair that ended
    unfinished: `request` then goes whole, as a cut check goes on to its next place."""
    earlier = [one for one in cloud_check.requests(state, stage)
               if one["n"] < request["n"] and one.get("commit") == request.get("commit")]
    if not earlier or not cloud_check.is_split(earlier[-1]):
        return False
    ended = cloud_check.result_of(state, stage, earlier[-1])
    return ended is not None and ended["type"] == cloud_check.UNFINISHED_EVENT


def read_pair(cwd: Path, request: Mapping, *, remote: str, now_s: float) -> Pair:
    """Read both parts' branches of the split `request` from `remote` into the repo at
    `cwd`, then judge the pair (`judge`). Raises `cloud_check.ReadFailed` when git can't
    read the remote: nothing is decided on one branch alone."""
    reads = {one["part"]: read_part(cwd, request, one, remote=remote)
             for one in parts_of(request)}
    return judge(request, reads, now_s=now_s)


def outcome_parts(pair: Pair, request: Mapping) -> list[dict]:
    """The `parts` an outcome of `pair` records: for each part its request's line, the
    part, its branch, its result commit or None, its status and its reason."""
    return [{"request": request.get("n"), "part": row["part"], "branch": row["branch"],
             "result_commit": (row["result_commit"] if row["status"] != MISSING
                               else None),
             "status": row["status"], "reason": row["reason"]} for row in pair.parts]


__all__ = ["FORMAT", "MISSING", "PARTS", "PART_FILE", "Pair", "READ", "SAME_FIELDS",
           "after_a_cut_pair", "aggregate", "as_part", "coverage", "is_red", "judge",
           "outcome_parts", "part_branches", "parts_of", "read_pair", "read_part",
           "steps_failed", "takes"]
