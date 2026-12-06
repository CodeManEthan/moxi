"""The job timings of a queue project's CI runs, read from GitHub and kept in a cache.

Only GitHub holds when each job of a run was created, started and completed, and
`throughput`'s runner wait and run length are made from those times. `read(repo, runs,
...)` gives the timings of the runs named, each run as its attempts (`Attempt`), from the
cache where it holds them and else from GitHub, and the runs it could not read with why.

**The read** (`jobs_argv`, `fetch_jobs`) is `gh api --paginate
repos/{owner}/{repo}/actions/runs/<id>/jobs?filter=all&per_page=100`, run with no shell
in the lander's worktree, so gh fills `{owner}/{repo}` from its remote; where the repo's
`ci` commands name `--repo NAME` (`ci.gh_repo`), that name is used in their place. Each
read is bounded by `TIMEOUT_S`, `AT_ONCE` run at once, and a read that fails (`ci.ReadFailed`;
HTTP 502 is seen) writes nothing and is tried at the next read.

**An attempt** (`attempts_of`). GitHub lists every job of every attempt of a run, each with
its `run_attempt`, `created_at`, `started_at` and `completed_at`. A rerun copies each job it
did not run into the new attempt with its old times, so its `started_at` is before its
`created_at`: such a job is not the attempt's own and is left out. An attempt's `created`
is the earliest `created_at` of its own jobs; its `length_s` is its latest `completed_at`
less that `created`, once every own job has completed (None until then); its `waits_s` is each own job's `started_at` less its `created_at`,
for the jobs that started. An attempt with no job of its own is left out.

**The cache** is the store `ci_times`, one file per repo, `ci-times/<repo>.jsonl` in rounds'
cache directory, one line per run: `{"run": ID, "read_at": ISO, "attempts": [{"attempt":
n, "created": ISO, "length_s": x | null, "waits_s": [..]}]}`. A line is written only once
every job of every attempt has completed, so a run still going is read again next time,
and a run the lander reran after its line was written (a `rerun` event naming it, at or
after the line's `read_at`; `stale_runs`) is read again and its new line read in place
of the old. When the file passes `ROLL_MIB`, the writer rewrites it keeping the runs
created in the last `KEEP_DAYS` days. Deleting the file costs only a fresh read.
"""

from __future__ import annotations

import json
import subprocess
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

from moxi import files, proc

from . import ci, gitreads, paths

#: The folder of the cache in rounds' cache directory, one file per repo in it.
CACHE_DIR = "ci-times"
#: How long one read of a run's jobs may run, in seconds.
TIMEOUT_S = 60.0
#: How many reads run at once.
AT_ONCE = 8
#: The size past which the cache file is rewritten with its recent runs only.
ROLL_MIB = 1
#: How many days of runs a rewrite keeps.
KEEP_DAYS = 30
#: The read of a run's jobs, `{run}` filled with its id and `{slug}` with the repository.
JOBS_ARGV = ("gh", "api", "--paginate",
             "repos/{slug}/actions/runs/{run}/jobs?filter=all&per_page=100")
#: The slug gh fills from the remote of the folder it runs in.
OWN_SLUG = "{owner}/{repo}"


@dataclass(frozen=True)
class Attempt:
    """One attempt of a run: its number, when its first own job was created, how long
    it ran from then to its last job's end (None until every job of its own ended), and
    each own job's wait for a runner, in seconds."""

    run: str
    attempt: int
    created: datetime
    length_s: float | None
    waits_s: tuple[float, ...]


@dataclass
class Timings:
    """What `read` found: each run read, by id, as its attempts; and each run that could
    not be read, by id, with why."""

    attempts: dict[str, list[Attempt]] = field(default_factory=dict)
    unread: dict[str, str] = field(default_factory=dict)

    def every_attempt(self) -> list[Attempt]:
        return [one for found in self.attempts.values() for one in found]


def cache_file(repo: str, env=None) -> Path:
    """The cache file of `repo`."""
    return paths.cache_dir(env) / CACHE_DIR / f"{repo}.jsonl"


def when(text: str) -> datetime:
    """An ISO time as GitHub and rounds write it, `Z` or an offset, as an aware time."""
    found = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    return found if found.tzinfo else found.replace(tzinfo=timezone.utc)


def iso(at: datetime) -> str:
    """`at` as a stored UTC stamp, `2026-12-03T05:30:00Z`."""
    return at.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")  # noqa: MX7 -- a stored UTC stamp


def is_complete(jobs: Sequence[Mapping]) -> bool:
    """Whether every job of every attempt has completed."""
    return bool(jobs) and all(one.get("status") == "completed" and one.get("completed_at")
                              for one in jobs)


def attempts_of(run: str, jobs: Sequence[Mapping]) -> list[Attempt]:
    """The attempts of the run `run` from its jobs as GitHub lists them, oldest first."""
    own: dict[int, list[tuple[datetime, datetime | None, datetime | None]]] = {}
    for one in jobs:
        if not one.get("created_at"):
            continue
        created = when(one["created_at"])
        started = when(one["started_at"]) if one.get("started_at") else None
        if started is not None and started < created:
            continue
        ended = when(one["completed_at"]) if one.get("completed_at") else None
        own.setdefault(int(one.get("run_attempt") or 1), []).append((created, started, ended))
    found = []
    for number in sorted(own):
        each = own[number]
        created = min(one[0] for one in each)
        ends = [one[2] for one in each]
        whole = all(end is not None for end in ends)
        found.append(Attempt(
            run=str(run), attempt=number, created=created,
            length_s=(max(ends) - created).total_seconds() if whole else None,
            waits_s=tuple((started - made).total_seconds()
                          for made, started, _ended in each if started is not None)))
    return found


def jobs_argv(run: str, slug: str | None = None) -> list[str]:
    """The argv that reads the jobs of `run`; `slug` is `owner/name`, or None for the
    repository of the folder gh runs in."""
    return [word.replace("{slug}", slug or OWN_SLUG).replace("{run}", str(run))
            for word in JOBS_ARGV]


def parse_pages(text: str) -> list[dict]:
    """The jobs of every page `gh api --paginate` printed: one JSON object per page, one
    after another, each with its `jobs`."""
    decoder = json.JSONDecoder()
    jobs: list[dict] = []
    position = 0
    text = text.strip()
    while position < len(text):
        page, position = decoder.raw_decode(text, position)
        while position < len(text) and text[position].isspace():
            position += 1
        if not isinstance(page, dict) or not isinstance(page.get("jobs"), list):
            raise ValueError("a page with no list of jobs")
        jobs += [one for one in page["jobs"] if isinstance(one, dict)]
    return jobs


def fetch_jobs(run: str, *, cwd, slug: str | None) -> list[dict]:
    """Every job of every attempt of `run`, from GitHub. Raises `ci.ReadFailed`."""
    argv = jobs_argv(run, slug)
    try:
        done = proc.run(argv, timeout_s=TIMEOUT_S, env=gitreads.git_env(), cwd=cwd)
    except subprocess.TimeoutExpired:
        raise ci.ReadFailed(argv, f"ran past its limit of {TIMEOUT_S:g} s") from None
    except OSError as exc:
        raise ci.ReadFailed(argv, f"could not be started: {exc}") from None
    if done.returncode != 0:
        said = (done.stderr or b"").decode(errors="replace").strip().splitlines()
        raise ci.ReadFailed(argv, f"exited {done.returncode}"
                                  + (f": {said[-1]}" if said else ""))
    try:
        return parse_pages((done.stdout or b"").decode(errors="replace"))
    except ValueError:
        raise ci.ReadFailed(argv, "printed something that is not pages of jobs") from None


def slug_of(settings, repo: str) -> str | None:
    """The repository the repo's `ci` commands name with `--repo`, None when they name
    none."""
    found = ci.declared(settings, repo)
    named = () if found is None else ci.gh_repo(found)
    return named[1] if named else None


def cached(repo: str, env=None) -> dict[str, dict]:
    """The cache's line of each run, by id; the newest line where a run has several. A
    line that can't be read is passed over."""
    try:
        text = cache_file(repo, env).read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    found: dict[str, dict] = {}
    for raw in text.splitlines():
        try:
            line = json.loads(raw)
        except ValueError:
            continue
        if isinstance(line, dict) and line.get("run") is not None:
            found[str(line["run"])] = line
    return found


def _attempts_of_line(line: Mapping) -> list[Attempt]:
    return [Attempt(run=str(line["run"]), attempt=int(one["attempt"]),
                    created=when(one["created"]), length_s=one.get("length_s"),
                    waits_s=tuple(one.get("waits_s") or ()))
            for one in line.get("attempts") or ()]


def _line_of(run: str, found: Sequence[Attempt], read_at: datetime) -> dict:
    return {"run": str(run), "read_at": iso(read_at),
            "attempts": [{"attempt": one.attempt, "created": iso(one.created),
                          "length_s": one.length_s, "waits_s": list(one.waits_s)}
                         for one in found]}


def stale_runs(events: Iterable[Mapping], lines: Mapping[str, Mapping]) -> set[str]:
    """The runs whose cached line a `rerun` event of the queue file, at or after the
    line's `read_at`, makes out of date."""
    found: set[str] = set()
    for event in events:
        if event.get("event") != "run" or event.get("kind") != "rerun":
            continue
        for run in event.get("runs") or ():
            line = lines.get(str(run))
            if line is not None and str(event.get("at") or "") >= str(line.get("read_at") or ""):
                found.add(str(run))
    return found


def write(repo: str, lines: Sequence[dict], *, now: datetime, env=None) -> None:
    """Append the lines of runs read whole to the cache, under its lock; past `ROLL_MIB`
    the file is rewritten with the runs created in the last `KEEP_DAYS` days."""
    if not lines:
        return
    path = cache_file(repo, env)
    path.parent.mkdir(parents=True, exist_ok=True)
    with files.lock(path.with_name(path.name + ".lock"), timeout_s=60):
        for line in lines:
            files.append_record(path, line, max_bytes=None)
        if path.stat().st_size <= ROLL_MIB * 1024 * 1024:
            return
        since = now - timedelta(days=KEEP_DAYS)
        kept = [line for line in cached(repo, env).values()
                if any(when(one["created"]) >= since for one in line.get("attempts") or ())]
        files.atomic_write(path, "".join(json.dumps(line) + "\n" for line in kept))


def read(repo: str, runs: Iterable[str], *, cwd, slug: str | None = None,
         events: Sequence[Mapping] = (), most: int | None = None, env=None,
         fetch: Callable[..., list[dict]] | None = None,
         clock: Callable[[], float] = time.time,
         on_reading: Callable[[int], None] | None = None) -> Timings:
    """The timings of `runs`: from the cache where it holds a run whose line no `rerun`
    of `events` (the queue file's) made out of date, else read from GitHub in `cwd` and
    cached once complete. `most` caps how many are read from GitHub, newest-named first
    being the caller's order; the rest are counted unread for now. `fetch(run, cwd=,
    slug=)` stands in for `fetch_jobs`, and `on_reading(n)` is called before `n` reads
    start."""
    fetch = fetch_jobs if fetch is None else fetch
    lines = cached(repo, env)
    stale = stale_runs(events, lines)
    found = Timings()
    wanted: list[str] = []
    for run in dict.fromkeys(str(one) for one in runs):
        if run in lines and run not in stale:
            found.attempts[run] = _attempts_of_line(lines[run])
        else:
            wanted.append(run)
    if most is not None and len(wanted) > most:
        for run in wanted[most:]:
            found.unread[run] = "not read yet"
        wanted = wanted[:most]
    if not wanted:
        return found
    if on_reading is not None:
        on_reading(len(wanted))

    def one(run: str):
        try:
            return run, fetch(run, cwd=cwd, slug=slug), None
        except ci.ReadFailed as exc:
            return run, None, exc.why
        except OSError as exc:
            return run, None, str(exc)

    with ThreadPoolExecutor(AT_ONCE) as pool:
        done = list(pool.map(one, wanted))
    read_at = datetime.fromtimestamp(clock(), timezone.utc)
    whole = []
    for run, jobs, why in done:
        if jobs is None:
            found.unread[run] = why or "the read failed"
            continue
        found.attempts[run] = attempts_of(run, jobs)
        if is_complete(jobs):
            whole.append(_line_of(run, found.attempts[run], read_at))
    write(repo, whole, now=read_at, env=env)
    return found


__all__ = ["CACHE_DIR", "TIMEOUT_S", "AT_ONCE", "ROLL_MIB", "KEEP_DAYS", "JOBS_ARGV",
           "OWN_SLUG", "Attempt", "Timings", "cache_file", "when", "iso", "is_complete",
           "attempts_of", "jobs_argv", "parse_pages", "fetch_jobs", "slug_of", "cached",
           "stale_runs", "write", "read"]
