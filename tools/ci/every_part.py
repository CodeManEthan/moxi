"""The `browser (every part)` job of ci.yml and queue.yml: whether the run holds every
Linux browser job the pick gave rows for, each once and none skipped.

A reader of the run that matches the browser jobs by the pattern `browser (*)` reads
what it finds, and can't tell that a job the pick gave is missing. This job can: it reads
the jobs of the run's latest attempt from GitHub, every page of the list, compares their
names with the rows' (`pick.py`'s `browser` output), and fails when a name is missing,
listed twice, or concluded `skipped`. A job that ran and failed is counted: it is red by
itself. The log names each job counted with its conclusion.

It uses only the standard library and reads `ROWS` (the pick's browser rows, as JSON),
`GITHUB_TOKEN`, `GITHUB_API_URL`, `GITHUB_REPOSITORY` and `GITHUB_RUN_ID`.

A page that fails with a server error (HTTP 500 to 599), a connection that can't be made
or drops, a time-out, or an answer cut short is asked for again, up to `TRIES` times in
all, with a pause of `FIRST_PAUSE_S` before the second try that doubles before each
next; each failed try says so on standard error. Any other HTTP error fails at once.
"""

from __future__ import annotations

import http.client
import json
import os
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping, Sequence

#: Jobs asked for per page. Not GitHub's most, 100: GitHub can fail every request for a
#: big run's jobs at 100 a page with HTTP 502, where 50 a page answers.
PAGE_SIZE = 50
#: Requests of one page before the read fails, the first included.
TRIES = 3
#: How long one request may take, in seconds.
REQUEST_TIMEOUT_S = 30
#: The pause before a page's second try, in seconds; it doubles before each try after.
FIRST_PAUSE_S = 5
#: The pause between tries, `time.sleep`; a test replaces it.
pause = time.sleep


def expected(rows: Sequence[Mapping[str, object]]) -> list[str]:
    """The job names the pick's browser rows give, in their order."""
    return [str(row["name"]) for row in rows]


def every_job(page: Callable[[int], Mapping[str, object]]) -> list[Mapping[str, object]]:
    """Every job of the list `page` gives, page by page from 1, until a page comes back
    short or the list's `total_count` is reached."""
    found: list[Mapping[str, object]] = []
    number = 1
    while True:
        body = page(number)
        jobs = list(body.get("jobs") or [])
        found += jobs
        total = body.get("total_count")
        if len(jobs) < PAGE_SIZE or (isinstance(total, int) and len(found) >= total):
            return found
        number += 1


def count(names: Sequence[str],
          jobs: Sequence[Mapping[str, object]]) -> tuple[list[str], list[str]]:
    """The log's lines and the faults found, for the job names `names` against the run's
    `jobs`: a name no job has, a name two jobs have, a job concluded `skipped`. A job
    named in none of `names` is passed over."""
    lines: list[str] = []
    faults: list[str] = []
    for name in names:
        held = [job for job in jobs if job.get("name") == name]
        if not held:
            faults.append(f"{name}: not in the run")
            continue
        if len(held) > 1:
            faults.append(f"{name}: {len(held)} jobs have this name")
            continue
        conclusion = held[0].get("conclusion") or held[0].get("status") or "unknown"
        lines.append(f"counted {name}: {conclusion}")
        if conclusion == "skipped":
            faults.append(f"{name}: skipped")
    return lines, faults


def _asks_again(exc: Exception) -> bool:
    """Whether a page that failed with `exc` is asked for again: a server error, a
    connection that failed or dropped, a time-out, or an answer that isn't JSON."""
    if isinstance(exc, urllib.error.HTTPError):
        return 500 <= exc.code <= 599
    return isinstance(exc, (OSError, http.client.HTTPException, ValueError))


def tried(page: Callable[[int], Mapping[str, object]],
          ) -> Callable[[int], Mapping[str, object]]:
    """`page`, each page asked for again after a failure `_asks_again` takes, up to
    `TRIES` requests, with a pause before each next; the last failure is raised."""

    def again(number: int) -> Mapping[str, object]:
        wait_s = FIRST_PAUSE_S
        for _ in range(TRIES - 1):
            try:
                return page(number)
            except (OSError, http.client.HTTPException, ValueError) as exc:
                if not _asks_again(exc):
                    raise
                print(f"every part: page {number} of the run's jobs failed ({exc}); "
                      f"asking again in {wait_s} s", file=sys.stderr, flush=True)
            pause(wait_s)
            wait_s *= 2
        return page(number)

    return again


def _page_from_github(env: Mapping[str, str]) -> Callable[[int], Mapping[str, object]]:
    api = env.get("GITHUB_API_URL", "https://api.github.com").rstrip("/")
    url = (f"{api}/repos/{env['GITHUB_REPOSITORY']}/actions/runs/{env['GITHUB_RUN_ID']}"
           f"/jobs?filter=latest&per_page={PAGE_SIZE}")

    def page(number: int) -> Mapping[str, object]:
        request = urllib.request.Request(
            f"{url}&page={number}",
            headers={"Authorization": f"Bearer {env['GITHUB_TOKEN']}",
                     "Accept": "application/vnd.github+json",
                     "X-GitHub-Api-Version": "2022-11-28"})
        with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT_S) as answer:
            return json.loads(answer.read().decode("utf-8"))

    return page


def main(env: Mapping[str, str] | None = None) -> int:
    env = os.environ if env is None else env
    try:
        rows = json.loads(env.get("ROWS", ""))
        names = expected(rows)
    except (ValueError, TypeError, KeyError) as exc:
        print(f"every part: ROWS holds no browser rows ({exc})", file=sys.stderr)
        return 1
    if not names:
        print("every part: the pick gave no browser rows", file=sys.stderr)
        return 1
    missing = [name for name in ("GITHUB_TOKEN", "GITHUB_REPOSITORY", "GITHUB_RUN_ID")
               if not env.get(name)]
    if missing:
        print(f"every part: {', '.join(missing)} must be set", file=sys.stderr)
        return 1
    try:
        jobs = every_job(tried(_page_from_github(env)))
    except (OSError, http.client.HTTPException, ValueError) as exc:
        print(f"every part: can't read the run's jobs ({exc})", file=sys.stderr)
        return 1
    lines, faults = count(names, jobs)
    for line in lines:
        print(line, flush=True)
    for fault in faults:
        print(f"every part: {fault}", file=sys.stderr, flush=True)
    print(f"every part: {len(lines)} of {len(names)} browser jobs counted", flush=True)
    return 1 if faults else 0


if __name__ == "__main__":
    sys.exit(main())
