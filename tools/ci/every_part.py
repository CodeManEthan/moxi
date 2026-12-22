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
"""

from __future__ import annotations

import json
import os
import sys
import urllib.request
from collections.abc import Callable, Mapping, Sequence

#: Jobs asked for per page, GitHub's most.
PAGE_SIZE = 100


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
        with urllib.request.urlopen(request, timeout=60) as answer:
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
        jobs = every_job(_page_from_github(env))
    except (OSError, ValueError) as exc:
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
