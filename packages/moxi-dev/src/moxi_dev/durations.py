"""The suites' durations, kept per commit and compared with the newest one on `main`.

Each suite `moxi-dev check` runs writes the kit's `durations.json` (`moxi_dev.testing`):
every test's seconds by phase. The check reads them back and keeps one record per
commit at `<git common dir>/moxi-dev/durations/<sha>.json`, inside git's own directory,
so it is never tracked and every worktree of the clone shares it. A record holds, for
each package whose suite passed, the tiers it ran and each test's seconds. The tiers are
`all` for `--full`, `plain` for a run that put no tier test back, and `plain+<tier>...`
for one whose changed paths put some back (`plain+slow`), from the tests the kit marks
`lifted`. A later run at the same commit replaces the packages it ran and keeps the rest.
A run on a tree with changes of its own, or one that ran a finding's tests only, keeps
no record: its times are not the commit's.

The records are bounded: each write keeps the newest `KEPT_RECORDS` by the time they were
last written, the one just written among them, and removes the rest. Both readers want a
newest record: the comparison (below) the newest one on `main` it can compare with, and
the pre-check's planning of shards the newest one on HEAD's line that holds a package
(`moxi_dev.precheck`). An older one only stands in for a newer one that is missing; a
reader that finds none compares nothing, and the pre-check plans one shard.

Two checks can keep the same commit's record at once, from two worktrees of one clone.
Each writes its own part file and replaces the record with it, and the read, merge and
write hold a lock on `.lock` beside the records (`fcntl.flock`, or on Windows
`msvcrt.locking` on its first byte), so neither drops the packages the other kept. On
Windows the lock also keeps the two from failing outright: a record another check has
open to read can't be replaced there.

The comparison is with the newest record for a commit on `main` that is an ancestor of
HEAD (the commits from the merge base back), HEAD itself left out, over the packages
both ran with the same tiers, so a tier test a change put back is not read as a
slowdown.
"""

from __future__ import annotations

import contextlib
import errno
import json
import math
import os
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator, Mapping

from . import gitcalls

try:
    import fcntl
except ImportError:                     # Windows: msvcrt's lock instead (module doc)
    fcntl = None
try:
    import msvcrt
except ImportError:
    msvcrt = None

FORMAT = 1
#: How many records a write keeps, newest first (module doc).
KEPT_RECORDS = 50
#: The share of tests, slowest first, whose part of the total the summary gives.
SLOWEST = 0.05
PHASES = ("setup", "call", "teardown")


@dataclass(frozen=True)
class PackageRun:
    """One package's suite in one run: whether every tier ran, and each test's phases."""

    tiers: str                          # "all" (--full), "plain" or "plain+<tier>..."
    tests: Mapping[str, Mapping[str, Any]]

    def seconds(self) -> float:
        return sum(test_seconds(entry) for entry in self.tests.values())


@dataclass(frozen=True)
class Summary:
    total: float                # every test's seconds, all phases, every package
    slowest_share: float        # the slowest 5 % of tests' part of the total, 0 to 1
    tests: int


@dataclass(frozen=True)
class Delta:
    seconds: float              # this run minus the record, over `packages`
    commit: str                 # the record's commit
    packages: tuple[str, ...]   # the packages compared
    whole: bool                 # every package this run kept was compared


def test_seconds(entry: Mapping[str, Any]) -> float:
    return sum(float(entry.get(phase) or 0.0) for phase in PHASES)


def tiers_of(tests: Mapping[str, Mapping[str, Any]], *, full: bool) -> str:
    """The tiers a run ran: `all` under `--full`, else `plain` and the tiers of every test
    the kit put back (module doc)."""
    if full:
        return "all"
    lifted = {tier for entry in tests.values() if isinstance(entry, Mapping)
              for tier in entry.get("lifted") or () if isinstance(tier, str)}
    return "+".join(["plain", *sorted(lifted)])


def load_run(path: Path) -> dict[str, dict[str, Any]] | None:
    """The tests of a `durations.json` the kit wrote, or None when there is none."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    tests = data.get("tests") if isinstance(data, dict) else None
    return tests if isinstance(tests, dict) else None


def load_held(path: Path) -> list[str]:
    """The `timed` tests a run held back (`MOXI_TEST_TIMED=hold`), as its `durations.json`
    names them; none when it names none or there is no file."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    held = data.get("held") if isinstance(data, dict) else None
    return [nodeid for nodeid in held if isinstance(nodeid, str)] \
        if isinstance(held, list) else []


def load_temp(path: Path) -> dict[str, Any] | None:
    """Where a run kept its temp, as its `durations.json` records the kit's choice
    (`moxi_dev.temp.Choice`); `None` when it records none or there is no file."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    chosen = data.get("temp") if isinstance(data, dict) else None
    return chosen if isinstance(chosen, dict) else None


#: The fields of a part's collection a `durations.json` holds under `MOXI_TEST_PART`, each
#: a count but `digest`, the SHA-256 of the ordered ids before the cut.
PART_COUNTS = ("collected", "selected", "ran")


def load_part(path: Path) -> dict[str, Any] | None:
    """What a run under `MOXI_TEST_PART` says of its collection, as its `durations.json`
    records it (`moxi_dev.testing`, Selection): `part`, the counts of `PART_COUNTS`
    (`ran` None until the run ends), `digest`, `omitted` and whether every xdist worker
    collected the same (`agree`); None when it records none or there is no file. A count
    that is not a whole number of 0 or more reads as None."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    found = data.get("part") if isinstance(data, dict) else None
    if not isinstance(found, dict):
        return None
    shown: dict[str, Any] = {
        name: value if isinstance(value, int) and not isinstance(value, bool)
        and value >= 0 else None
        for name in PART_COUNTS for value in [found.get(name)]}
    digest = found.get("digest")
    shown["digest"] = digest if isinstance(digest, str) else None
    part = found.get("part")
    shown["part"] = part if isinstance(part, str) else None
    omitted = found.get("omitted")
    shown["omitted"] = ({tier: count for tier, count in omitted.items()
                         if isinstance(tier, str) and isinstance(count, int)}
                        if isinstance(omitted, dict) else {})
    shown["agree"] = found.get("agree") is not False
    return shown


def summarize(runs: Mapping[str, PackageRun]) -> Summary:
    times = sorted((test_seconds(entry) for run in runs.values()
                    for entry in run.tests.values()), reverse=True)
    total = sum(times)
    if not times or total <= 0:
        return Summary(total=total, slowest_share=0.0, tests=len(times))
    top = max(1, math.ceil(len(times) * SLOWEST))
    return Summary(total=total, slowest_share=sum(times[:top]) / total, tests=len(times))


class DurationsError(Exception):
    """git didn't say where the records are or which commits they are of; the message says
    why."""


def _refusal(*args: str) -> gitcalls.Refusal:
    return lambda answer: DurationsError(f"git {' '.join(args)}: {gitcalls.words(answer)}")


def _git(root: Path, *args: str) -> str | None:
    """git's output without its line end, None where git said no; `DurationsError` where
    it gave no answer."""
    answer = gitcalls.answered(root, *args, refusal=_refusal(*args))
    return answer.line if answer.ok else None


def records_dir(root: Path) -> Path | None:
    """`<git common dir>/moxi-dev/durations` of the checkout at `root`, None outside git;
    `DurationsError` where git didn't say."""
    where = ("--path-format=absolute", "--git-common-dir")
    common = gitcalls.place(root, *where, refusal=_refusal("rev-parse", *where))
    return Path(common) / "moxi-dev" / "durations" if common else None


def read_record(path: Path) -> dict[str, PackageRun] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        packages = data["packages"]
        return {name: PackageRun(tiers=str(entry["tiers"]), tests=dict(entry["tests"]))
                for name, entry in packages.items()}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


#: How long the Windows lock waits between tries: `msvcrt` has no lock that waits for
#: as long as it takes.
LOCK_RETRY = 0.01


@contextlib.contextmanager
def locked(records_dir: Path) -> Iterator[None]:
    """Hold the records' lock (module doc); without `fcntl` or `msvcrt`, no lock."""
    if fcntl is None and msvcrt is None:
        yield
        return
    fd = os.open(records_dir / ".lock", os.O_RDWR | os.O_CREAT, 0o644)
    try:
        if fcntl is not None:
            fcntl.flock(fd, fcntl.LOCK_EX)
            yield                       # closing the descriptor releases the lock
            return
        _lock_first_byte(fd)
        try:
            yield
        finally:
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
    finally:
        os.close(fd)


def _lock_first_byte(fd: int) -> None:
    """Lock the first byte of `fd` on Windows, waiting while another handle holds it."""
    while True:
        os.lseek(fd, 0, os.SEEK_SET)
        try:
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            return
        except OSError as exc:
            if exc.errno not in (errno.EACCES, errno.EDEADLK):
                raise
        time.sleep(LOCK_RETRY)


def keep(records_dir: Path, commit: str, runs: Mapping[str, PackageRun]) -> Path:
    """Write the commit's record: these packages' runs over any it already holds. An
    `OSError` (a read-only or full disk) reaches the caller, and no part file is left."""
    path = records_dir / f"{commit}.json"
    records_dir.mkdir(parents=True, exist_ok=True)
    with locked(records_dir):
        packages = dict(read_record(path) or {})
        packages.update(runs)
        body = {"format": FORMAT, "commit": commit,
                "packages": {name: {"tiers": run.tiers, "tests": dict(run.tests)}
                             for name, run in sorted(packages.items())}}
        fd, part = tempfile.mkstemp(dir=records_dir, prefix=f"{commit}.", suffix=".part")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(json.dumps(body, indent=1, sort_keys=True) + "\n")
            os.replace(part, path)
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(part)
            raise
        remove_old(records_dir, path)
    return path


def remove_old(records_dir: Path, kept: Path) -> None:
    """Remove every record but the newest `KEPT_RECORDS` by their last write, `kept`
    always among them; a record that refuses its removal (on Windows, one another check
    has open) stays until a later write. The caller holds the lock."""
    found = []
    for record in records_dir.glob("*.json"):
        if record == kept:
            continue
        try:
            found.append((record.stat().st_mtime_ns, record.name, record))
        except OSError:
            continue
    found.sort(reverse=True)
    for _, _, record in found[KEPT_RECORDS - 1:]:
        with contextlib.suppress(OSError):
            record.unlink()


def compare(runs: Mapping[str, PackageRun], record: Mapping[str, PackageRun]
            ) -> tuple[float, tuple[str, ...]]:
    """This run minus the record over the packages both ran the same way, and those
    packages."""
    same = tuple(name for name, run in runs.items()
                 if name in record and record[name].tiers == run.tiers)
    return (sum(runs[name].seconds() - record[name].seconds() for name in same), same)


def against_main(root: Path, records_dir: Path, runs: Mapping[str, PackageRun],
                 base: str = "main") -> Delta | None:
    """The delta against the newest ancestor record on `base` that has a package this run
    can be compared on; None when there is none (or no merge base). `DurationsError` where
    git gave no answer."""
    if not runs or not records_dir.is_dir():
        return None
    kept = {path.stem for path in records_dir.glob("*.json")}
    if not kept:
        return None
    head = _git(root, "rev-parse", "HEAD")
    fork = _git(root, "merge-base", base, "HEAD")
    if not fork:
        return None
    for sha in (_git(root, "rev-list", fork) or "").split():
        if sha == head or sha not in kept:
            continue
        record = read_record(records_dir / f"{sha}.json")
        if not record:
            continue
        seconds, same = compare(runs, record)
        if same:
            return Delta(seconds=seconds, commit=sha, packages=same,
                         whole=len(same) == len(runs))
    return None
