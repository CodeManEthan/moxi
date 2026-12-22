"""The program of the `browser (every part)` job, `tools/ci/every_part.py`: its count of a
run's browser jobs against the pick's rows, over made-up job lists, and the program run
against a stand-in of GitHub's jobs list.

The program is the repository's, not the package's; an sdist has no `tools/`.
"""

from __future__ import annotations

import http.server
import importlib.util
import json
import os
import re
import subprocess
import sys
import threading
import urllib.parse
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
TOOLS = REPO / "tools" / "ci"

pytestmark = pytest.mark.skipif(not (TOOLS / "every_part.py").is_file(),
                                reason="not run from the repository (an sdist has no tools/)")


def load(name: str, module: str):
    spec = importlib.util.spec_from_file_location(module, TOOLS / name)
    found = importlib.util.module_from_spec(spec)
    sys.modules.setdefault(module, found)
    spec.loader.exec_module(found)
    return found


PICK = load("pick.py", "moxi_ci_pick") if (TOOLS / "pick.py").is_file() else None
EVERY = load("every_part.py", "moxi_ci_every_part") \
    if (TOOLS / "every_part.py").is_file() else None


def names_of(picked: list[str]) -> list[str]:
    return EVERY.expected(PICK.rows(picked)["browser"])


def ran(names: list[str], conclusion: str = "success") -> list[dict[str, object]]:
    return [{"name": name, "status": "completed", "conclusion": conclusion}
            for name in names]


def test_every_part_there_and_green_passes_and_each_is_named():
    names = names_of(["launcher", "ui"])
    lines, faults = EVERY.count(names, ran(names))
    assert faults == []
    assert lines == [f"counted {name}: success" for name in names]


def test_a_part_that_failed_is_counted_and_passes():
    names = names_of(["launcher"])
    jobs = ran(names)
    jobs[2]["conclusion"] = "failure"
    lines, faults = EVERY.count(names, jobs)
    assert faults == []
    assert "counted browser (launcher, firefox, 1 of 3): failure" in lines


def test_a_missing_part_fails():
    names = names_of(["launcher"])
    jobs = [job for job in ran(names) if job["name"] != "browser (launcher, firefox, 2 of 3)"]
    _lines, faults = EVERY.count(names, jobs)
    assert faults == ["browser (launcher, firefox, 2 of 3): not in the run"]


def test_a_skipped_part_fails():
    names = names_of(["launcher"])
    jobs = ran(names)
    jobs[-1]["conclusion"] = "skipped"
    _lines, faults = EVERY.count(names, jobs)
    assert faults == ["browser (launcher, firefox, 3 of 3): skipped"]


def test_a_part_listed_twice_fails():
    names = names_of(["launcher"])
    jobs = [*ran(names), *ran(["browser (launcher, chromium, 1 of 2)"])]
    _lines, faults = EVERY.count(names, jobs)
    assert faults == ["browser (launcher, chromium, 1 of 2): 2 jobs have this name"]


def test_the_whole_browser_job_skipped_fails_for_every_row():
    # GitHub lists a skipped matrix once, under a name that is none of the rows'.
    names = names_of(["cache"])
    _lines, faults = EVERY.count(names, ran(["browser"], "skipped"))
    assert faults == [f"{name}: not in the run" for name in names]


def test_a_package_in_one_part_alone_is_counted_and_other_jobs_are_passed_over():
    names = names_of(["cache"])
    assert names == ["browser (cache, chromium)", "browser (cache, firefox)"]
    jobs = [*ran(["pick", "linux", PICK.EVERY_PART], "in_progress"), *ran(names)]
    lines, faults = EVERY.count(names, jobs)
    assert faults == [] and len(lines) == 2


def test_every_page_of_the_list_is_read():
    every = [{"name": f"job {number}", "conclusion": "success"} for number in range(230)]
    asked: list[int] = []

    def page(number: int):
        asked.append(number)
        start = (number - 1) * EVERY.PAGE_SIZE
        return {"total_count": len(every), "jobs": every[start:start + EVERY.PAGE_SIZE]}

    assert EVERY.every_job(page) == every
    assert asked == [1, 2, 3]


def test_a_full_last_page_ends_at_the_total_or_an_empty_page():
    every = [{"name": f"job {number}"} for number in range(EVERY.PAGE_SIZE)]
    asked: list[int] = []

    def page(number: int):
        asked.append(number)
        return {"total_count": len(every), "jobs": every if number == 1 else []}

    assert EVERY.every_job(page) == every and asked == [1]
    asked.clear()
    assert EVERY.every_job(lambda number: {"jobs": every if number == 1 else []}) == every


def test_both_workflows_run_it_with_the_pick_s_browser_rows():
    for name in ("ci.yml", "queue.yml"):
        text = (REPO / ".github" / "workflows" / name).read_text(encoding="utf-8")
        block = text[text.index("\n  browser-every-part:\n"):]
        block = block[:re.search(r"\n  [\w-]+:\n", block[1:]).start() + 1]
        assert "ROWS: ${{ needs.pick.outputs.browser }}" in block, name
        assert "python tools/ci/every_part.py" in block, name
    # The rows the pick writes to that output give the names it prints for browser (*).
    every = PICK.workspace(REPO)
    assert [*EVERY.expected(PICK.rows(every)["browser"]), PICK.EVERY_PART] == \
        PICK.picked_for(every)["browser (*)"]


class _Jobs(http.server.BaseHTTPRequestHandler):
    """GitHub's jobs list of one run, 2 jobs a page."""

    jobs: list[dict[str, object]] = []
    asked: list[str] = []

    def do_GET(self):  # noqa: N802 -- the name http.server calls
        type(self).asked.append(f"{self.path} {self.headers.get('Authorization')}")
        query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        number = int(query["page"][0])
        body = json.dumps({"total_count": len(self.jobs),
                           "jobs": self.jobs[(number - 1) * 2:number * 2]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.mark.parametrize(("skip", "status"), [(None, 0), ("browser (ui, chromium)", 1)])
def test_the_program_reads_the_run_s_latest_jobs_with_its_token(monkeypatch, skip, status):
    rows = PICK.rows(["ui"])["browser"]
    jobs = ran(EVERY.expected(rows))
    for job in jobs:
        if job["name"] == skip:
            job["conclusion"] = "skipped"
    monkeypatch.setattr(EVERY, "PAGE_SIZE", 2)
    # The stand-in is on this machine: no proxy of the environment's stands between.
    for name in ("NO_PROXY", "no_proxy"):
        monkeypatch.setenv(name, "127.0.0.1")
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Jobs)
    _Jobs.jobs, _Jobs.asked = jobs, []
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        env = {"ROWS": json.dumps(rows), "GITHUB_TOKEN": "a-token",
               "GITHUB_API_URL": f"http://127.0.0.1:{server.server_address[1]}",
               "GITHUB_REPOSITORY": "owner/repo", "GITHUB_RUN_ID": "7"}
        assert EVERY.main(env) == status
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=10)
    assert _Jobs.asked == [
        f"/repos/owner/repo/actions/runs/7/jobs?filter=latest&per_page=2&page={number} "
        f"Bearer a-token" for number in (1, 2)]


@pytest.mark.parametrize("rows", ["", "[]", '[{"package": "ui"}]'])
def test_the_program_refuses_rows_that_give_no_job(rows):
    env = {**os.environ, "ROWS": rows}
    done = subprocess.run([sys.executable, str(TOOLS / "every_part.py")], env=env,
                          capture_output=True, text=True, timeout=60, check=False)
    assert done.returncode == 1 and "every part:" in done.stderr
