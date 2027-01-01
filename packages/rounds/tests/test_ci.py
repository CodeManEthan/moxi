"""CI in place of the full check: the `ci` setting, the reading of a commit's runs by
workflow path, a failed read, `check` in a repo that declares `ci`, CI's form of the
check gate, and the doctor's row."""

from __future__ import annotations

import dataclasses
import json
import os
import shlex
import stat
import subprocess
import sys
import textwrap
from datetime import datetime, timezone
from pathlib import Path

import pytest
from moxi import proc, terminal
from moxi.cli import main as moxi_main
from moxi.config import ConfigError
from moxi.doctor import Row
from moxi_dev.testing import PROC_WAIT_S, console_script, wait_for

from moxi_rounds import (checking, ci, ci_times, commissioning, doctor, lander, log, opening,
                         paths, places, queue_ci, quiet, settings, showing, steps, system_check)
from moxi_rounds import state as states
from moxi_rounds.cli import main
from moxi_rounds.errors import Refused

ROUND = "proj-a/a-round"
PY = sys.executable
FLOW = ".github/workflows/ci.yml"
OTHER = ".github/workflows/lint.yml"

STUB = """
import json, sys
from pathlib import Path
here = Path(sys.argv[1])
kind = sys.argv[2]
code = here / f"{kind}.exit"
if code.exists():
    sys.exit(int(code.read_text()))
print((here / f"{kind}.json").read_text())
"""


def test_run_packages_generalises_reach_without_changing_its_result(tmp_path):
    command = shlex.join([PY, "-c", 'import json; print(json.dumps({"packages": '
                            '["a", "b"]}))', "{base}"])
    words, timeout_s = ci.packages_command({"command": command})
    assert timeout_s == 300
    assert ci.run_packages(words, timeout_s, cwd=tmp_path, base="base-sha") == (
        ["a", "b"], None)

    declared = ci.Declared(workflows=(), local=None, local_timeout_s=None, remote=None,
                           status=(), ids=(), status_timeout_s=1, reach=words,
                           reach_timeout_s=timeout_s)
    assert ci.run_reach(declared, cwd=tmp_path, base="base-sha") == ci.Reach(
        ["a", "b"], None, ())


#: A reach command that prints its own words as its packages; with `refuse` first, it
#: exits 2 when handed `--ignore`, as a command from before `--ignore` does.
ARGV_REACH = ("import json, sys; args = sys.argv[1:]\n"
              "if args[:1] == ['refuse'] and '--ignore' in args: sys.exit(2)\n"
              "print(json.dumps({'packages': args}))")


def reach_declared(*words: str) -> ci.Declared:
    return ci.Declared(workflows=(), local=None, local_timeout_s=None, remote=None,
                       status=(), ids=(), status_timeout_s=1,
                       reach=(PY, "-c", ARGV_REACH, *words), reach_timeout_s=30)


def test_the_ignore_word_becomes_one_option_per_path_or_nothing():
    words = ("pick", "--base", "{base}", "{ignore}", "--json")
    assert ci.ignore_words(words, ["b.md", "a.md"]) == (
        "pick", "--base", "{base}", "--ignore", "b.md", "--ignore", "a.md", "--json")
    assert ci.ignore_words(words, []) == ("pick", "--base", "{base}", "--json")


def test_a_reach_is_handed_its_ignored_paths_sorted_and_records_them(tmp_path):
    declared = reach_declared("--base", "{base}", "{ignore}")
    reached = ci.run_reach(declared, cwd=tmp_path, base="m",
                           ignore=["uv.lock", "README.md", "uv.lock"])
    assert reached == ci.Reach(["--base", "m", "--ignore", "README.md", "--ignore",
                                "uv.lock"], None, ("README.md", "uv.lock"))
    assert ci.run_reach(declared, cwd=tmp_path, base="m") == ci.Reach(
        ["--base", "m"], None, ())


def test_a_reach_with_no_ignore_word_is_handed_no_paths(tmp_path):
    declared = reach_declared("--base", "{base}")
    assert ci.reach_ignores(declared, ["uv.lock"]) == ()
    assert ci.run_reach(declared, cwd=tmp_path, base="m", ignore=["uv.lock"]) == ci.Reach(
        ["--base", "m"], None, ())


def test_a_reach_that_exits_non_zero_with_paths_runs_once_more_without_them(tmp_path):
    declared = reach_declared("refuse", "{ignore}")
    assert ci.run_reach(declared, cwd=tmp_path, base="m", ignore=["uv.lock"]) == ci.Reach(
        ["refuse"], None, ())


def test_a_reach_that_fails_with_no_paths_passed_is_not_run_again(tmp_path):
    marks = tmp_path / "runs"
    script = ("import sys; open(sys.argv[1], 'a').write('x'); sys.exit(3)")
    declared = ci.Declared(workflows=(), local=None, local_timeout_s=None, remote=None,
                           status=(), ids=(), status_timeout_s=1,
                           reach=(PY, "-c", script, str(marks), "{ignore}"),
                           reach_timeout_s=30)
    assert ci.run_reach(declared, cwd=tmp_path, base="m") == ci.Reach(None, "exited 3", ())
    assert marks.read_text() == "x"
    assert ci.run_reach(declared, cwd=tmp_path, base="m", ignore=["a"]) == ci.Reach(
        None, "exited 3", ())
    assert marks.read_text() == "xxx"


@pytest.mark.parametrize(("workers", "local", "local_workers"), [
    (", workers = 4", ("run-local", "-n", "4", "{memory_mib}"), 4),
    ("", ("run-local", "-n", "{workers}", "{memory_mib}"), None),
], ids=["declared", "undeclared"])
def test_ci_local_s_workers_fills_its_command_through_declared(
        workers, local, local_workers, write_config):
    write_config('[projects.proj-a]\ncheck = { command = "make -n {workers}" }\n'
                 'ci = { workflows = ["a.yml"], local = { command = '
                 f'"run-local -n {{workers}} {{memory_mib}}"{workers} }} }}\n')
    found = ci.declared(settings.load(), "proj-a")
    assert (found.local, found.local_workers) == (local, local_workers)


def run(**fields) -> dict:
    found = {"databaseId": 1, "workflowDatabaseId": 11, "headSha": "a" * 40,
             "status": "completed", "conclusion": "success",
             "createdAt": "2026-11-01T10:00:00Z", "url": "https://example.test/run/1"}
    found.update(fields)
    return found


# -- the reading -------------------------------------------------------------------------

TIP = "a" * 40
IDS = {FLOW: 11, OTHER: 12}


@pytest.mark.parametrize("fields, word", [
    ({}, ci.GREEN),
    ({"status": "in_progress", "conclusion": ""}, ci.PENDING),
    ({"conclusion": "failure"}, ci.RED),
    ({"conclusion": "cancelled"}, ci.CANCELLED),
    ({"conclusion": "skipped"}, ci.RED),
    ({"headSha": "b" * 40}, ci.ABSENT),
])
def test_one_workflow_reads_from_its_run_at_the_tip(fields, word):
    each, whole = ci.reading([FLOW], IDS, [run(**fields)], TIP)

    assert (each[0]["reading"], whole) == (word, word)


def test_the_newest_run_at_the_tip_decides_and_the_first_listed_wins_a_tie():
    older = run(conclusion="failure", createdAt="2026-11-01T09:00:00Z")
    newer = run(createdAt="2026-11-01T11:00:00Z", url="https://example.test/run/2")
    assert ci.reading([FLOW], IDS, [older, newer], TIP)[0][0]["url"] == (
        "https://example.test/run/2")

    first, second = run(conclusion="failure"), run()
    assert ci.reading([FLOW], IDS, [first, second], TIP)[1] == ci.RED


@pytest.mark.parametrize("words, whole", [
    ((ci.GREEN, ci.GREEN), ci.GREEN),
    ((ci.CANCELLED, ci.RED), ci.CANCELLED),
    ((ci.PENDING, ci.RED), ci.RED),
    ((ci.PENDING, ci.ABSENT), ci.ABSENT),
    ((ci.GREEN, ci.PENDING), ci.PENDING),
])
def test_the_whole_is_green_only_when_every_workflow_is(words, whole):
    shapes = {ci.GREEN: {}, ci.PENDING: {"status": "queued"},
              ci.RED: {"conclusion": "failure"},
              ci.CANCELLED: {"conclusion": "cancelled"}}
    runs = [run(workflowDatabaseId=wid, **shapes[word])
            for wid, word in zip((11, 12), words) if word != ci.ABSENT]

    assert ci.reading([FLOW, OTHER], IDS, runs, TIP)[1] == whole


def test_two_workflow_files_that_share_a_name_are_read_by_path():
    runs = [run(workflowDatabaseId=11, conclusion="failure"), run(workflowDatabaseId=12)]

    each, whole = ci.reading([FLOW, OTHER], IDS, runs, TIP)

    assert [(one["path"], one["reading"]) for one in each] == [(FLOW, ci.RED),
                                                               (OTHER, ci.GREEN)]
    assert whole == ci.RED


def test_a_path_the_ids_do_not_name_reads_absent():
    each, whole = ci.reading([".github/workflows/gone.yml"], IDS, [run()], TIP)

    assert (each[0]["id"], each[0]["reading"], whole) == (None, ci.ABSENT, ci.ABSENT)


def job(name: str, **fields) -> dict:
    found = {"name": name, "status": "completed", "conclusion": "success",
             "url": f"https://example.test/job/{name}"}
    found.update(fields)
    return found


def by_jobs(names, jobs, **fields):
    asked = []

    def jobs_of(one):
        asked.append(one["databaseId"])
        return jobs

    each, whole = ci.reading([ci.Workflow(FLOW, tuple(names))], IDS, [run(**fields)], TIP,
                             jobs_of=jobs_of)
    return each[0], whole, asked


def test_a_workflow_read_by_its_jobs_reads_only_the_jobs_it_names():
    jobs = [job("linux"), job("browser (ui, chromium)", conclusion="failure")]

    flow, whole, asked = by_jobs(["linux"], jobs, conclusion="failure")

    assert (flow["reading"], whole, asked) == (ci.GREEN, ci.GREEN, [1])
    assert flow["jobs"] == [{"name": "linux", "reading": ci.GREEN,
                             "url": "https://example.test/job/linux"}]
    assert by_jobs(["linux", "browser (ui, chromium)"], jobs)[1] == ci.RED


@pytest.mark.parametrize("fields, run_fields, word", [
    ({"status": "in_progress", "conclusion": ""}, {}, ci.PENDING),
    ({"conclusion": "cancelled"}, {}, ci.CANCELLED),
    ({"conclusion": "skipped"}, {}, ci.RED),
    (None, {"status": "in_progress", "conclusion": ""}, ci.PENDING),
    (None, {}, ci.ABSENT),
])
def test_a_named_job_reads_from_the_first_job_of_that_name(fields, run_fields, word):
    jobs = [job("linux (x)"), job("other")]
    if fields is not None:
        jobs += [job("linux", **fields), job("linux")]

    flow, whole, _asked = by_jobs(["linux"], jobs, **run_fields)

    assert (flow["jobs"][0]["reading"], flow["reading"], whole) == (word, word, word)


def test_a_workflow_read_by_its_jobs_with_no_run_at_the_tip_reads_absent_unasked():
    flow, whole, asked = by_jobs(["linux"], [job("linux")], headSha="b" * 40)

    assert (flow["reading"], whole, asked) == (ci.ABSENT, ci.ABSENT, [])
    assert flow["jobs"] == [{"name": "linux", "reading": ci.ABSENT, "url": None}]


# -- a scoped run: the pick job, a matrix by name pattern, skipped jobs --------------------

QUEUE = ci.Workflow(FLOW, ("pick", "scoped", "web (ubuntu-latest)"), ("browser (*)",),
                    "pick", reads_candidates=True)


def scoped(jobs, picked=("ui",), flow=QUEUE, picked_for=None, **fields):
    asked = []

    def picked_of(one):
        asked.append(one["name"])
        return {None: list(picked), **(picked_for or {})}

    each, whole = ci.reading([flow], IDS, [run(**fields)], TIP, jobs_of=lambda one: jobs,
                             picked_of=picked_of)
    return each[0], whole, asked


def readings(flow) -> list[tuple[str, str]]:
    return [(one["name"], one["reading"]) for one in flow["jobs"]]


FIXED = [job("pick"), job("scoped"), job("web (ubuntu-latest)")]


def test_a_matrix_is_read_by_its_pattern_and_the_picked_packages_recorded():
    jobs = [*FIXED, job("browser (ui, chromium)"), job("browser (ui, firefox)"),
            job("browserish")]

    flow, whole, asked = scoped(jobs)

    assert (flow["reading"], whole, asked) == (ci.GREEN, ci.GREEN, ["pick"])
    assert readings(flow)[3:] == [("browser (ui, chromium)", ci.GREEN),
                                  ("browser (ui, firefox)", ci.GREEN)]
    assert flow["jobs"][3]["matrix"] == "browser (*)"
    assert (flow["picked"], flow["pick"], flow["matrix"]) == (["ui"], "pick",
                                                               ["browser (*)"])
    # What the record names is what the setting names, so CI's form of the gate agrees.
    assert ci._named(flow) == QUEUE.named
    jobs[4] = job("browser (ui, firefox)", conclusion="failure")
    assert scoped(jobs)[1] == ci.RED


def test_a_matrix_job_the_pick_did_not_run_reads_skipped_and_counts_green():
    skipped = job("browser", conclusion="skipped")

    flow, whole, _asked = scoped([*FIXED, skipped], picked=())

    assert whole == ci.GREEN and flow["picked"] == []
    assert readings(flow)[3] == ("browser (*)", ci.SKIPPED)
    flow, whole, _asked = scoped([*FIXED, job("browser (, )", conclusion="skipped")])
    assert (readings(flow)[3], whole) == (("browser (, )", ci.SKIPPED), ci.GREEN)


@pytest.mark.parametrize("picked, picked_for, reading", [
    ((), None, ci.SKIPPED),
    (("ui",), None, ci.ABSENT),
    (("repo",), {"browser (*)": []}, ci.SKIPPED),
    ((), {"browser (*)": ["ui"]}, ci.ABSENT),
])
def test_an_unmatched_pattern_reads_skipped_only_where_the_pick_picked_nothing_for_it(
        picked, picked_for, reading):
    flow, whole, _asked = scoped(FIXED, picked=picked, picked_for=picked_for)

    assert readings(flow)[3] == ("browser (*)", reading)
    assert whole == (ci.GREEN if reading == ci.SKIPPED else ci.ABSENT)


def test_a_pattern_with_no_match_in_a_failed_run_reads_absent():
    # A matrix that failed to expand: GitHub names its one failed job `browser`.
    jobs = [*FIXED, job("browser", conclusion="failure")]

    flow, whole, _asked = scoped(jobs, conclusion="failure",
                                 picked_for={"browser (*)": ["ui"]})

    assert (readings(flow)[3], whole) == (("browser (*)", ci.ABSENT), ci.ABSENT)


@pytest.mark.parametrize("name", ["scoped", "web (ubuntu-latest)"])
def test_a_job_the_entry_names_as_itself_concluded_skipped_reads_red(name):
    jobs = [job(name, conclusion="skipped") if one["name"] == name else one
            for one in FIXED]

    flow, whole, _asked = scoped([*jobs, job("browser (ui, chromium)")])

    assert (dict(readings(flow))[name], flow["reading"], whole) == (ci.RED, ci.RED,
                                                                     ci.RED)


def test_a_job_the_pick_ran_that_is_missing_reads_absent():
    flow, whole, _asked = scoped([job("pick"), job("web (ubuntu-latest)")])

    assert (readings(flow)[1], whole) == (("scoped", ci.ABSENT), ci.ABSENT)


@pytest.mark.parametrize("pick", [{"conclusion": "failure"}, {"conclusion": "skipped"}])
def test_with_the_pick_not_green_nothing_reads_skipped_and_nothing_is_picked(pick):
    jobs = [job("pick", **pick), job("scoped", conclusion="skipped"),
            job("web (ubuntu-latest)")]

    flow, whole, asked = scoped(jobs)

    assert whole == ci.RED and asked == [] and "picked" not in flow
    assert readings(flow)[1] == ("scoped", ci.RED)
    assert readings(flow)[3] == ("browser (*)", ci.ABSENT)


def test_with_no_pick_a_skipped_job_reads_red_and_an_unmatched_pattern_absent():
    flow = ci.Workflow(FLOW, ("web",), ("browser (*)",))

    found, whole, asked = scoped([job("web", conclusion="skipped")], flow=flow)

    assert readings(found) == [("web", ci.RED), ("browser (*)", ci.ABSENT)]
    assert (whole, asked) == (ci.RED, [])


def test_while_the_run_goes_a_completed_pick_can_mark_an_unmatched_pattern_skipped():
    flow, whole, asked = scoped(FIXED, picked=(), status="in_progress", conclusion="")

    assert (readings(flow)[3], whole, asked) == (("browser (*)", ci.SKIPPED),
                                                 ci.GREEN, ["pick"])


@pytest.mark.parametrize("pattern, name, matched", [
    ("browser (*)", "browser (ui, chromium)", True),
    ("browser (*)", "browser (launcher, firefox, 1 of 3)", True),
    ("browser (*)", "browser (every part)", True),
    ("browser (*)", "browser-other (ui, macos-latest, webkit)", False),
    ("browser (*)", "browser", False),
    ("browser (*, firefox)", "browser (ui, chromium)", False),
    ("a.b", "axb", False),
    ("*", "anything", True),
])
def test_a_pattern_s_star_stands_for_any_text_and_the_rest_for_itself(pattern, name,
                                                                       matched):
    assert ci.matches(pattern, name) is matched


# The queue workflow's scoped job before and after its split into a tree job and a
# matrix job per package, and the entries that read them: today's, the transitional one
# that reads both shapes, and the final one.
_BROWSERS = [job("browser (ui, chromium)"), job("browser (ui, firefox)")]
OLD_SHAPE = [job("pick"), job("scoped"), job("web (ubuntu-latest)"), *_BROWSERS]
NEW_SHAPE = [job("pick"), job("scoped-tree"), job("scoped (rounds)"), job("scoped (comms)"),
             job("web (ubuntu-latest)"), *_BROWSERS]
NEW_NONE_PICKED = [job("pick"), job("scoped-tree"), job("scoped", conclusion="skipped"),
                   job("web (ubuntu-latest)"), job("browser", conclusion="skipped")]
NEW_RED = [job("pick"), job("scoped-tree"), job("scoped (rounds)", conclusion="failure"),
           job("web (ubuntu-latest)"), *_BROWSERS]
NEW_TREE_SKIPPED = [job("pick"), job("scoped-tree", conclusion="skipped"),
                    job("scoped (rounds)"), job("web (ubuntu-latest)"), *_BROWSERS]
NEW_RUNNING = [job("pick"), job("scoped-tree"),
               job("scoped (rounds)", status="in_progress", conclusion=""),
               job("web (ubuntu-latest)"), *_BROWSERS]
BEFORE = ci.Workflow(FLOW, ("pick", "scoped", "web (ubuntu-latest)"), ("browser (*)",),
                     "pick", reads_candidates=True, stands_for=(("scoped", "linux"),))
BOTH = ci.Workflow(FLOW, ("pick", "web (ubuntu-latest)"), ("browser (*)", "scoped*"),
                   "pick", reads_candidates=True,
                   stands_for=(("scoped", "linux"), ("scoped-tree", "linux"),
                               ("scoped (*)", "linux")))
AFTER = ci.Workflow(FLOW, ("pick", "scoped-tree", "web (ubuntu-latest)"),
                    ("browser (*)", "scoped (*)"), "pick", reads_candidates=True,
                    stands_for=(("scoped-tree", "linux"), ("scoped (*)", "linux")))


@pytest.mark.parametrize("flow, jobs, picked, fields, whole", [
    (BEFORE, OLD_SHAPE, ("rounds", "comms"), {}, ci.GREEN),
    # Today's entry can't read the split: its `scoped` is missing.
    (BEFORE, NEW_SHAPE, ("rounds", "comms"), {}, ci.ABSENT),
    (BOTH, OLD_SHAPE, ("rounds", "comms"), {}, ci.GREEN),
    (BOTH, NEW_SHAPE, ("rounds", "comms"), {}, ci.GREEN),
    # Nothing picked: GitHub shows one skipped job under the matrix's id.
    (BOTH, NEW_NONE_PICKED, (), {}, ci.GREEN),
    (BOTH, NEW_RED, ("rounds",), {}, ci.RED),
    # Under a pattern a skipped tree job reads skipped.
    (BOTH, NEW_TREE_SKIPPED, ("rounds",), {}, ci.GREEN),
    (BOTH, NEW_RUNNING, ("rounds",), {"status": "in_progress", "conclusion": ""},
     ci.PENDING),
    (AFTER, NEW_SHAPE, ("rounds", "comms"), {}, ci.GREEN),
    (AFTER, NEW_NONE_PICKED, (), {}, ci.GREEN),
    # A job named in `jobs` never reads skipped.
    (AFTER, NEW_TREE_SKIPPED, ("rounds",), {}, ci.RED),
    # The final entry can't read the old shape.
    (AFTER, OLD_SHAPE, ("rounds", "comms"), {}, ci.ABSENT),
], ids=["before-old", "before-new", "both-old", "both-new", "both-none-picked",
        "both-red", "both-tree-skipped", "both-running", "after-new", "after-none-picked",
        "after-tree-skipped", "after-old"])
def test_the_scoped_split_is_read_by_the_entries_on_either_side_of_it(
        flow, jobs, picked, fields, whole):
    browsers = ["ui"] if picked else []
    _each, got = ci.reading([flow], IDS, [run(**fields)], TIP, jobs_of=lambda one: jobs,
                            picked_of=lambda one: {None: list(picked),
                                                   "browser (*)": browsers})
    assert got == whole


# Browser jobs a package's tests run in parts, each a job of its own, beside one that
# counts the parts the pick gave (`browser (every part)`), and the full run's entry that
# reads them by pattern, before and after the names change.
_LAUNCHER_FIREFOX = [f"browser (launcher, firefox, {k} of 3)" for k in (1, 2, 3)]
OLD_FULL = ["linux", "web (ubuntu-latest)", "browser (ui, chromium)",
            "browser (ui, firefox)", "browser (launcher, chromium)",
            "browser (launcher, firefox)", "browser (cache, chromium)",
            "browser (cache, firefox)", "browser-other (ui, macos-latest, webkit)"]
NEW_FULL = ["linux", "web (ubuntu-latest)", "browser (ui, chromium)",
            "browser (ui, firefox, 1 of 2)", "browser (ui, firefox, 2 of 2)",
            "browser (launcher, chromium, 1 of 3)",
            "browser (launcher, chromium, 2 of 3)",
            "browser (launcher, chromium, 3 of 3)",
            *_LAUNCHER_FIREFOX, "browser (cache, chromium)", "browser (cache, firefox)",
            "browser (every part)", "browser-other (ui, macos-latest, webkit)"]
#: The full run's entry that reads the browser jobs by pattern, with no pick.
FULL_BY_PATTERN = ci.Workflow(FLOW, ("linux", "web (ubuntu-latest)"), ("browser (*)",))
#: The same with its pick job named, which lets a skipped browser job read skipped.
FULL_WITH_PICK = ci.Workflow(FLOW, ("pick", "linux", "web (ubuntu-latest)"),
                             ("browser (*)",), "pick")
#: The full run's entry that names each browser job exactly, by the old names.
FULL_BY_NAME = ci.Workflow(FLOW, ("linux", "web (ubuntu-latest)",
                                  *(name for name in OLD_FULL if name.startswith("browser ("))))


def full_read(flow, names, changed=None):
    """The whole reading of a full run whose jobs are `names`, each green unless
    `changed` gives its fields, one missing where they are None."""
    jobs = [job(name, **(changed or {}).get(name, {}))
            for name in ["pick", *names] if (changed or {}).get(name, {}) is not None]
    _each, whole = ci.reading([flow], IDS, [run()], TIP, jobs_of=lambda one: jobs,
                              picked_of=lambda one: {None: ["ui", "launcher", "cache"]})
    return whole


def test_a_part_of_a_split_package_is_read_by_the_browser_pattern():
    jobs = [*FIXED, *(job(name) for name in _LAUNCHER_FIREFOX)]

    flow, whole, _asked = scoped(jobs, picked=("launcher",))

    assert whole == ci.GREEN
    assert readings(flow)[3:] == [(name, ci.GREEN) for name in _LAUNCHER_FIREFOX]
    assert all(one["matrix"] == "browser (*)" for one in flow["jobs"][3:])


def test_two_parts_of_three_read_green_alone_and_red_beside_a_red_count_of_the_parts():
    two = [job(name) for name in _LAUNCHER_FIREFOX[:2]]

    # A pattern that matches a job can't see another one missing.
    assert scoped([*FIXED, *two], picked=("launcher",))[1] == ci.GREEN
    flow, whole, _asked = scoped(
        [*FIXED, *two, job("browser (every part)", conclusion="failure")],
        picked=("launcher",))
    assert whole == ci.RED
    assert readings(flow)[-1] == ("browser (every part)", ci.RED)


@pytest.mark.parametrize("parts", [2, 3], ids=["two-parts", "three-parts"])
def test_a_candidate_reads_its_own_launcher_chromium_split(parts):
    chromium = [f"browser (launcher, chromium, {part} of {parts})"
                for part in range(1, parts + 1)]
    count = "browser (every part)"
    picks = {None: ["launcher"], "scoped (*)": ["launcher"],
             "browser (*)": [*chromium, *_LAUNCHER_FIREFOX, count]}
    fixed = [*(job(name) for name in AFTER.jobs), job("scoped (launcher)"),
             *(job(name) for name in _LAUNCHER_FIREFOX)]

    for seen, conclusion, expected in [
        (chromium, "success", ci.GREEN),
        (chromium[:-1], "failure", ci.RED),
    ]:
        jobs = [*fixed, *(job(name) for name in seen), job(count, conclusion=conclusion)]
        (flow,), whole = ci.reading([AFTER], IDS, [run()], TIP, jobs_of=lambda one: jobs,
                                    picked_of=lambda one: picks)
        each = dict(readings(flow))
        assert whole == expected
        assert each[count] == expected
        assert {name for name in each if name.startswith("browser (launcher, chromium, ")} \
            == set(seen)


def test_a_skipped_part_reads_skipped_and_the_red_count_of_the_parts_reads_red():
    jobs = [*FIXED, job(_LAUNCHER_FIREFOX[0]), job(_LAUNCHER_FIREFOX[1]),
            job(_LAUNCHER_FIREFOX[2], conclusion="skipped"),
            job("browser (every part)", conclusion="failure")]

    flow, whole, _asked = scoped(jobs, picked=("launcher",))

    assert dict(readings(flow))[_LAUNCHER_FIREFOX[2]] == ci.SKIPPED
    assert whole == ci.RED


@pytest.mark.parametrize("names", [OLD_FULL, NEW_FULL], ids=["old-names", "new-names"])
@pytest.mark.parametrize("flow", [FULL_BY_PATTERN, FULL_WITH_PICK],
                         ids=["no-pick", "pick"])
def test_the_full_run_s_entry_by_pattern_reads_the_old_names_and_the_new(flow, names):
    assert full_read(flow, names) == ci.GREEN
    red = next(name for name in names if name.startswith("browser ("))
    assert full_read(flow, names, {red: {"conclusion": "failure"}}) == ci.RED
    assert full_read(flow, names, {red: {"conclusion": "cancelled"}}) == ci.CANCELLED


def test_the_full_run_s_entry_by_name_reads_the_new_names_absent():
    assert full_read(FULL_BY_NAME, OLD_FULL) == ci.GREEN
    assert full_read(FULL_BY_NAME, NEW_FULL) == ci.ABSENT


@pytest.mark.parametrize("flow, whole", [(FULL_BY_PATTERN, ci.RED),
                                         (FULL_WITH_PICK, ci.GREEN)],
                         ids=["no-pick", "pick"])
def test_a_skipped_part_of_the_full_run_reads_red_only_without_the_pick(flow, whole):
    # Without the count of the parts beside it, as before that job ran.
    names = [name for name in NEW_FULL if name != "browser (every part)"]
    assert full_read(flow, names, {_LAUNCHER_FIREFOX[1]: {"conclusion": "skipped"}}) == whole
    # With it, red either way: it fails on a skipped part.
    assert full_read(flow, NEW_FULL, {_LAUNCHER_FIREFOX[1]: {"conclusion": "skipped"},
                                      "browser (every part)": {"conclusion": "failure"}}) \
        == ci.RED


@pytest.mark.parametrize("flow", [FULL_BY_PATTERN, FULL_WITH_PICK], ids=["no-pick", "pick"])
def test_a_missing_part_of_the_full_run_reads_red_by_the_count_of_the_parts(flow):
    missing = {_LAUNCHER_FIREFOX[2]: None}
    # The pattern alone can't see it.
    assert full_read(flow, NEW_FULL, missing) == ci.GREEN
    assert full_read(flow, NEW_FULL, {**missing,
                                      "browser (every part)": {"conclusion": "failure"}}) \
        == ci.RED
    # The count itself skipped: red only where the entry names no pick.
    assert full_read(flow, NEW_FULL, {**missing,
                                      "browser (every part)": {"conclusion": "skipped"}}) \
        == (ci.RED if flow.pick is None else ci.GREEN)


@pytest.mark.parametrize("entry", [
    '{ path = ".github/workflows/ci.yml", jobs = ["linux", "web (ubuntu-latest)"], '
    'matrix = ["browser (*)"] }',
    '{ path = ".github/workflows/ci.yml", pick = "pick", '
    'jobs = ["pick", "linux", "web (ubuntu-latest)"], matrix = ["browser (*)"] }',
], ids=["no-pick", "pick"])
def test_the_config_check_accepts_the_full_run_s_entry_by_pattern(entry):
    settings.check_text(f'[projects.proj-a]\n{CHECK}ci = {{ workflows = [{entry}, '
                        f'{{ path = "q.yml", jobs = ["pick"], matrix = ["browser (*)"], '
                        f'pick = "pick", reads_candidates = true }}], local = "none" }}\n')


def test_stood_for_takes_the_exact_key_then_the_first_matching_pattern():
    table = {"scoped (*)": "linux", "scoped (rounds)": "rounds-job", "scoped*": "other",
             "web": "web"}
    assert ci.stood_for(table, "scoped (rounds)") == "rounds-job"
    assert ci.stood_for(table, "scoped (comms)") == "linux"
    assert ci.stood_for(table, "scoped-tree") == "other"
    assert ci.stood_for(table, "web") == "web"
    assert ci.stood_for(table, "webby") is None
    assert ci.stood_for({}, "scoped") is None


@pytest.mark.parametrize("stands_for", [
    'stands_for = { scoped = "linux", "scoped-tree" = "linux", "scoped (*)" = "linux" }',
    'stands_for = { "scoped-tree" = "linux", "scoped (*)" = "linux" }',
])
def test_the_config_check_accepts_stands_for_keys_that_are_patterns(stands_for):
    settings.check_text(f'[projects.proj-a]\n{CHECK}ci = {{ workflows = ["a.yml", '
                        f'{{ path = "q.yml", jobs = ["pick"], matrix = ["scoped*"], '
                        f'pick = "pick", reads_candidates = true, {stands_for} }}], '
                        f'local = "none" }}\n')


def test_the_picks_are_the_last_picked_lines_of_the_log():
    log = "\n".join([
        'pick\tthe packages\t2026-11-23T10:00:00Z echo "picked: $picked"',
        'pick\tthe packages\t2026-11-23T10:00:00Z echo "picked for browser (*): $b"',
        'pick\tthe packages\t2026-11-23T10:00:01Z picked: ["moxi"]',
        'pick\tthe packages\t2026-11-23T10:00:02Z picked: ["moxi", "rounds"]',
        'pick\tthe packages\t2026-11-23T10:00:02Z picked for browser (*): ["ui"]',
        'pick\tthe packages\t2026-11-23T10:00:02Z picked for browser (*): ["rounds"]',
        "pick\tthe packages\t2026-11-23T10:00:03Z picked: [not json]"])

    assert ci.picks_in(("gh",), log) == {None: ["moxi", "rounds"],
                                         "browser (*)": ["rounds"]}
    with pytest.raises(ci.ReadFailed) as caught:
        ci.picks_in(("gh", "run"), "pick\tstep\tnothing here")
    assert "printed no line picked:" in str(caught.value)
    with pytest.raises(ci.ReadFailed):
        ci.picks_in(("gh", "run"), 'pick\tstep\tpicked for browser (*): []')


def printing(data) -> list[str]:
    return [PY, "-c", f"print({json.dumps(json.dumps(data))})"]


def test_a_candidate_is_read_by_its_workflows_and_a_full_run_by_the_rest(monkeypatch):
    full = ci.Workflow(OTHER, ("linux",))
    queue = ci.Workflow(FLOW, ("pick", "scoped"), ("browser (*)",), "pick",
                        reads_candidates=True, stands_for=(("scoped", "linux"),))
    jobs = [{**job("pick"), "databaseId": 5}, job("scoped"), job("linux"),
            job("browser (rounds, chromium)")]
    found = ci.Declared(
        workflows=(full, queue), local=None, local_timeout_s=None, remote=None,
        status=tuple(printing([run(), run(workflowDatabaseId=12, url="u2")])),
        ids=tuple(printing([{"id": 11, "path": FLOW}, {"id": 12, "path": OTHER}])),
        jobs=tuple(printing(jobs)), status_timeout_s=30)
    monkeypatch.setattr(ci, "PICK_LOG", (PY, "-c", "import sys; print(sys.argv[1:])",
                                         ci.JOB))
    with pytest.raises(ci.ReadFailed) as caught:
        ci.read_runs(found, values={"tip": TIP}, cwd=None, is_candidate=True)
    assert caught.value.command[-1] == "5"
    assert "printed no line picked:" in str(caught.value)
    monkeypatch.setattr(ci, "PICK_LOG", (PY, "-c", "print('x\\tpicked: [\"rounds\"]')"))

    candidate, _runs = ci.read_runs(found, values={"tip": TIP}, cwd=None, is_candidate=True)
    whole, _runs = ci.read_runs(found, values={"tip": TIP}, cwd=None)

    assert [one["path"] for one in candidate.workflows] == [FLOW]
    assert candidate.workflows[0]["picked"] == ["rounds"]
    assert candidate.workflows[0]["stands_for"] == {"scoped": "linux"}
    assert [one["path"] for one in whole.workflows] == [OTHER]
    assert ci.now_of(found, {}).workflows == (full,)
    # With no workflow marked, a candidate is read as a full run is.
    plain = ci.Declared(**{**found.__dict__, "workflows": (full,)})
    assert plain.candidate_workflows == plain.full_workflows == (full,)


def test_a_completed_pick_log_is_read_by_job_while_its_run_goes(
        tmp_path, monkeypatch):
    stub = Stub(tmp_path / "stub")
    stub.runs([run(status="in_progress", conclusion="")])
    stub.jobs([{**job("pick"), "databaseId": 5}, job("scoped"),
               job("web (ubuntu-latest)")])
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    expected = ["api", "--allow-escape-sequences",
                "repos/owner/name/actions/jobs/5/logs"]
    source = ("import sys\n"
              f"assert sys.argv[1:] == {expected!r}\n"
              "print('pick\\tstep\\tpicked: []')\n")
    console_script(bin_dir, "gh", source)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    found = ci.Declared(
        workflows=(QUEUE,), local=None, local_timeout_s=None, remote=None,
        status=(*stub.argv("status"), "--repo", "owner/name"),
        ids=tuple(stub.argv("ids")), jobs=tuple(stub.argv("jobs")),
        status_timeout_s=30)

    reading, _runs = ci.read_runs(found, values={"tip": TIP}, cwd=tmp_path,
                                  is_candidate=True)

    assert reading.whole == ci.GREEN
    assert readings(reading.workflows[0])[-1] == ("browser (*)", ci.SKIPPED)

    monkeypatch.setattr(ci, "PICK_LOG",
                        ("gh", "api", "repos/{slug}/actions/jobs/{job}/logs"))
    with pytest.raises(ci.ReadFailed) as caught:
        ci.read_runs(found, values={"tip": TIP}, cwd=tmp_path, is_candidate=True)
    assert "exited 1" in str(caught.value)


def whole_runs(*runs: dict) -> ci.Declared:
    """A setting reading `FLOW` and `OTHER` whole, its `status` printing `runs`."""
    return ci.Declared(
        workflows=(ci.Workflow(FLOW), ci.Workflow(OTHER)), local=None,
        local_timeout_s=None, remote=None, status=tuple(printing(list(runs))),
        ids=tuple(printing([{"id": 11, "path": FLOW}, {"id": 12, "path": OTHER}])),
        status_timeout_s=30)


def test_read_runs_names_runs_with_no_url():
    found = whole_runs({**run(databaseId=7), "url": None},
                       {key: value for key, value in run(databaseId=8,
                                                          workflowDatabaseId=12).items()
                        if key != "url"})
    _reading, runs = ci.read_runs(found, values={"tip": TIP}, cwd=None)
    assert [one["databaseId"] for one in runs] == [7, 8]


def test_a_batch_reads_its_own_push_even_when_the_same_commit_has_newer_runs():
    ref = "ci/queue-abcd-1"
    found = whole_runs(
        run(databaseId=9, headBranch="ci/queue-abcd-2", event="push"),
        run(databaseId=8, headBranch=ref, event="workflow_dispatch"),
        run(databaseId=7, headBranch="ci/main", event="push"),
        run(databaseId=6, headBranch=ref, event="push",
            status="in_progress", conclusion=""),
    )
    checked = queue_ci.QueueCi(found, local_log=Path("local.log"))

    batch = checked.read_batch(None, TIP, ref)
    assert batch.runs == batch.going == ("6",)
    assert "6" not in checked.read_full(None, TIP).runs


def test_a_custom_status_command_can_leave_the_run_source_to_github(monkeypatch):
    ref = "ci/queue-abcd-1"
    found = whole_runs(run(databaseId=7), run(databaseId=6))
    output = ci._output

    def answer(argv, **options):
        if argv[:3] != ("gh", "run", "view"):
            return output(argv, **options)
        branch = "ci/main" if argv[3] == "7" else ref
        return json.dumps({"headBranch": branch, "event": "push"}).encode()

    monkeypatch.setattr(ci, "_output", answer)

    batch = queue_ci.QueueCi(found, local_log=Path("local.log")).read_batch(None, TIP, ref)
    assert batch.runs == ("6",)


@pytest.mark.parametrize("second", [
    {"conclusion": "cancelled"},
    {"conclusion": "failure"},
], ids=["cancelled", "red"])
def test_a_queue_read_is_pending_while_any_run_it_names_has_not_completed(second):
    going = run(databaseId=7, status="in_progress", conclusion="")
    found = whole_runs(going, run(databaseId=8, workflowDatabaseId=12, **second))
    read = queue_ci.QueueCi(found, local_log=Path("local.log")).read_full(None, TIP)
    assert (read.word, read.runs, read.running) == (ci.PENDING, ("7", "8"), ("7",))


def test_a_queue_read_absent_while_a_run_it_names_goes_is_pending():
    # The other workflow's run may start later, so it is not absent yet.
    going = run(databaseId=7, status="in_progress", conclusion="")
    read = queue_ci.QueueCi(whole_runs(going), local_log=Path("local.log")).read_full(
        None, TIP)
    assert (read.word, read.runs, read.running) == (ci.PENDING, ("7",), ("7",))


def test_failures_refuses_a_running_read(monkeypatch):
    ran = []
    monkeypatch.setattr(ci, "run_jobs", lambda *args, **kwargs: ran.append(args))
    monkeypatch.setattr(queue_ci, "_said", lambda *args, **kwargs: ran.append(args))
    read = queue_ci.Read(ci.RED, ("7",), running=("7",))
    with pytest.raises(ci.ReadFailed) as caught:
        queue_ci.QueueCi(whole_runs(), local_log=Path("local.log")).failures(
            None, TIP, read)
    assert "7 has not completed" in str(caught.value) and ran == []


def test_the_setting_reads_a_scoped_entry(write_config):
    write_config(
        '[projects.proj-a]\ncheck = { command = "make" }\nci = { workflows = ['
        '".github/workflows/ci.yml", { path = ".github/workflows/queue.yml", '
        'jobs = ["pick", "scoped"], matrix = ["browser (*)"], pick = "pick", '
        'reads_candidates = true, stands_for = { scoped = "linux" } }, '
        '{ path = "b.yml", matrix = ["x (*)"] }], local = "none" }\n')
    declared = ci.declared(settings.load(), "proj-a")

    assert declared.candidate_workflows == (ci.Workflow(
        ".github/workflows/queue.yml", ("pick", "scoped"), ("browser (*)",), "pick",
        reads_candidates=True, stands_for=(("scoped", "linux"),)),)
    assert declared.full_workflows == (ci.Workflow(".github/workflows/ci.yml"),
                                       ci.Workflow("b.yml", (), ("x (*)",)))


@pytest.mark.parametrize("entry, key, said", [
    ('{ path = "q.yml", jobs = ["a"], pick = "b" }', "ci.workflows.pick",
     "which jobs does not name"),
    ('{ path = "q.yml", matrix = ["x"], pick = "x" }', "ci.workflows.pick",
     "which jobs does not name"),
    ('{ path = "q.yml", matrix = [] }', "ci.workflows.matrix",
     "is not a list of name patterns"),
    ('{ path = "q.yml", matrix = ["x", "x"] }', "ci.workflows.matrix", "names a job twice"),
    ('{ path = "q.yml", jobs = ["a"], reads_candidates = "yes" }',
     "ci.workflows.reads_candidates", "not true or false"),
    ('{ path = "q.yml", jobs = ["a"], stands_for = "linux" }',
     "ci.workflows.stands_for", "not a table of job names"),
    ('{ path = "q.yml", jobs = ["a"], stands_for = { a = 1 } }',
     "ci.workflows.stands_for", "not a table of job names"),
    ('{ path = "q.yml", jobs = ["a"], stands_for = { a = "" } }',
     "ci.workflows.stands_for", "not a table of job names"),
])
def test_the_config_check_refuses_a_scoped_entry_it_can_t_read(entry, key, said):
    with pytest.raises(ConfigError) as caught:
        settings.check_text(f'[projects.proj-a]\n{CHECK}ci = {{ workflows = ["a.yml", '
                            f'{entry}], local = "none" }}\n')

    assert key in str(caught.value) and said in str(caught.value)


def test_the_config_check_refuses_workflows_that_all_read_candidates():
    with pytest.raises(ConfigError) as caught:
        settings.check_text(f'[projects.proj-a]\n{CHECK}ci = {{ workflows = [{{ path = '
                            f'"q.yml", jobs = ["a"], reads_candidates = true }}], '
                            f'local = "none" }}\n')

    assert "none reads a full run" in str(caught.value)


# -- the setting -------------------------------------------------------------------------

CHECK = 'check = { command = "make check" }\n'


@pytest.mark.parametrize("table, key, said", [
    ('ci = { workflows = ["a.yml"], local = "none" }\n', "projects.proj-a.ci",
     "declares no check"),
    (CHECK + 'ci = { local = "none" }\n', "ci.workflows", "is missing"),
    (CHECK + 'ci = { workflows = [], local = "none" }\n', "ci.workflows",
     "names no workflow"),
    (CHECK + 'ci = { workflows = ["a.yml"], local = "none", '
     'cancel_landed_runs = true }\n', "ci.cancel_landed_runs",
     "needs a workflow marked reads_candidates"),
    (CHECK + 'ci = { workflows = ["a.yml"], local = "none", '
     'cancel_landed_runs = "true" }\n', "ci.cancel_landed_runs", "not a boolean"),
    (CHECK + 'ci = { workflows = ["/abs/ci.yml"], local = "none" }\n', "ci.workflows",
     "not a path inside the repo"),
    (CHECK + 'ci = { workflows = ["../ci.yml"], local = "none" }\n', "ci.workflows",
     "not a path inside the repo"),
    (CHECK + 'ci = { workflows = ["a.yml"] }\n', "ci.local", "is missing"),
    (CHECK + 'ci = { workflows = ["a.yml"], local = "all" }\n', "ci.local",
     "neither a command table"),
    (CHECK + 'ci = { workflows = ["a.yml"], local = { command = "a \'b" } }\n',
     "ci.local.command", "does not split"),
    (CHECK + 'ci = { workflows = ["a.yml"], local = "none", status = [] }\n',
     "ci.status", "is not a command"),
    (CHECK + 'ci = { workflows = ["a.yml"], local = "none", ids = [] }\n', "ci.ids",
     "is not a command"),
    (CHECK + 'ci = { workflows = ["a.yml"], local = "none", jobs = [] }\n', "ci.jobs",
     "is not a command"),
    (CHECK + 'ci = { workflows = ["a.yml"], local = "none", builds = [] }\n',
     "ci.builds", "is not a key of ci"),
    (CHECK + 'ci = { workflows = [{ path = "a.yml" }], local = "none" }\n',
     "ci.workflows.jobs", "is missing"),
    (CHECK + 'ci = { workflows = [{ path = "a.yml", jobs = [] }], local = "none" }\n',
     "ci.workflows.jobs", "is not a list of job names"),
    (CHECK + 'ci = { workflows = [{ path = "a.yml", jobs = ["x", ""] }], local = "none" }\n',
     "ci.workflows.jobs", "is not a list of job names"),
    (CHECK + 'ci = { workflows = [{ path = "a.yml", jobs = ["x", "x"] }], local = "none" }\n',
     "ci.workflows.jobs", "names a job twice"),
    (CHECK + 'ci = { workflows = [{ path = "a.yml", jobs = ["x"], all = true }], '
     'local = "none" }\n', "ci.workflows.all", "is not a key of a workflow entry"),
    (CHECK + 'ci = { workflows = [{ path = "../a.yml", jobs = ["x"] }], local = "none" }\n',
     "ci.workflows", "not a path inside the repo"),
    (CHECK + 'ci = { workflows = [{ jobs = ["x"] }], local = "none" }\n',
     "ci.workflows", "not a path inside the repo"),
    (CHECK + 'ci = { workflows = ["a.yml"], local = "none", ref = "ci/{branch}" }\n',
     "ci.ref", "no remote"),
])
def test_the_config_check_refuses_a_ci_it_can_t_read(table, key, said):
    with pytest.raises(ConfigError) as caught:
        settings.check_text(f"[projects.proj-a]\n{table}")

    assert key in str(caught.value) and said in str(caught.value)


@pytest.mark.parametrize("remote, problem", [('""', "is empty"),
                                             ("3", "is an int, not a name")])
def test_a_ci_remote_that_is_not_a_name_is_refused_in_words_that_agree(remote, problem):
    with pytest.raises(ConfigError) as caught:
        settings.check_text(f'[projects.proj-a]\n{CHECK}ci = {{ workflows = ["a.yml"], '
                            f'local = "none", remote = {remote} }}\n')

    assert caught.value.key == "projects.proj-a.ci.remote"
    assert caught.value.problem == problem
    assert caught.value.fix == "give a remote's name, or leave the key out"


@pytest.mark.parametrize("ref", [
    "{branch}", "ci{branch}", "/{branch}", "ci/{branch}/x", "ci/{branch}{branch}",
    "ci/{tip}/{branch}", "refs/heads/ci/{branch}", "a..b/{branch}", "ci x/{branch}",
    "ci//{branch}", ".ci/{branch}", "ci.lock/{branch}", "-ci/{branch}", "ci/", ""])
def test_the_config_check_refuses_a_ref_that_is_not_a_prefix_then_the_branch(ref):
    with pytest.raises(ConfigError) as caught:
        settings.check_text(f'[projects.proj-a]\n{CHECK}ci = {{ workflows = ["a.yml"], '
                            f'local = "none", remote = "origin", ref = "{ref}" }}\n')

    assert caught.value.key == "projects.proj-a.ci.ref"


@pytest.mark.parametrize("ref", ["ci/{branch}", "ci-full/{branch}", "a/b/{branch}"])
def test_a_ref_of_a_prefix_then_the_branch_is_taken(ref):
    settings.check_text(f'[projects.proj-a]\n{CHECK}ci = {{ workflows = ["a.yml"], '
                        f'local = "none", remote = "origin", ref = "{ref}" }}\n')

    assert ci.ref_for(ref, "a/b") == ref.replace("{branch}", "a/b")


FULL_BESIDE = 'local = "none", remote = "origin", ref = "ci/{{branch}}", full_ref = "{}"'


@pytest.mark.parametrize("full_ref", [
    "{branch}", "ci-full{branch}", "ci-full/{branch}/x", "ci-full/{tip}/{branch}",
    "refs/heads/ci-full/{branch}", "ci full/{branch}", ".ci-full/{branch}", "ci-full/"])
def test_the_config_check_refuses_a_full_ref_that_is_not_a_prefix_then_the_branch(full_ref):
    with pytest.raises(ConfigError) as caught:
        settings.check_text(f'[projects.proj-a]\n{CHECK}ci = {{ workflows = ["a.yml"], '
                            + FULL_BESIDE.format(full_ref) + " }\n")

    assert caught.value.key == "projects.proj-a.ci.full_ref"
    assert 'full_ref = "ci-full/{branch}"' in caught.value.fix


@pytest.mark.parametrize("full_ref", ["ci/{branch}", "ci/full/{branch}", "ci/ci-full/{branch}"])
def test_the_config_check_refuses_a_full_ref_whose_prefix_and_ref_s_start_alike(full_ref):
    with pytest.raises(ConfigError) as caught:
        settings.check_text(f'[projects.proj-a]\n{CHECK}ci = {{ workflows = ["a.yml"], '
                            + FULL_BESIDE.format(full_ref) + " }\n")

    assert caught.value.key == "projects.proj-a.ci.full_ref"
    assert "one starts with the other" in caught.value.problem


def test_the_config_check_refuses_a_ref_that_starts_with_full_ref_s_prefix():
    with pytest.raises(ConfigError) as caught:
        settings.check_text(f'[projects.proj-a]\n{CHECK}ci = {{ workflows = ["a.yml"], '
                            'local = "none", remote = "origin", ref = "ci/full/{branch}", '
                            'full_ref = "ci/{branch}" }\n')

    assert caught.value.key == "projects.proj-a.ci.full_ref"
    assert "one starts with the other" in caught.value.problem


def test_the_config_check_refuses_a_full_ref_with_no_ref():
    with pytest.raises(ConfigError) as caught:
        settings.check_text(f'[projects.proj-a]\n{CHECK}ci = {{ workflows = ["a.yml"], '
                            'local = "none", remote = "origin", '
                            'full_ref = "ci-full/{branch}" }\n')

    assert caught.value.key == "projects.proj-a.ci.full_ref"
    assert caught.value.problem == "is set with no ref beside it"


@pytest.mark.parametrize("full_ref", ["ci-full/{branch}", "full/{branch}", "cix/{branch}"])
def test_a_full_ref_beside_a_ref_of_another_prefix_is_taken(full_ref):
    settings.check_text(f'[projects.proj-a]\n{CHECK}ci = {{ workflows = ["a.yml"], '
                        + FULL_BESIDE.format(full_ref) + " }\n")


def test_the_setting_gives_both_templates_ref_s_first(write_config):
    write_config(f'[projects.proj-a]\n{CHECK}ci = {{ workflows = ["a.yml"], '
                 + FULL_BESIDE.format("ci-full/{branch}") + " }\n")

    found = ci.declared(settings.load(), "proj-a")

    assert (found.ref, found.full_ref) == ("ci/{branch}", "ci-full/{branch}")
    assert found.templates == ("ci/{branch}", "ci-full/{branch}")


def test_a_setting_that_reads_named_jobs_and_pushes_to_a_ci_ref_is_taken():
    settings.check_text(
        f'[projects.proj-a]\n{CHECK}ci = {{ remote = "origin", ref = "ci/{{branch}}", '
        'local = "none", jobs = ["gh", "run", "view", "{run}", "--json", "jobs"], '
        f'workflows = [{{ path = "{FLOW}", jobs = [\n  "linux",\n  "web (ubuntu-latest)"] }},'
        f'\n  "{OTHER}"] }}\n')


def test_a_ci_with_the_defaults_uses_the_builtin_jobs_read(write_config):
    write_config(f'[projects.proj-a]\n{CHECK}ci = {{ workflows = ['
                 f'{{ path = "{FLOW}", jobs = ["linux"] }}], local = "none" }}\n')

    assert ci.declared(settings.load(), "proj-a").jobs is None


# -- the build ---------------------------------------------------------------------------

@pytest.fixture
def repo(git_repo, tmp_path):
    from moxi import cli

    assert cli.main(["projects", "add", "proj-a", "--root", str(git_repo.root)]) == 0
    assert cli.main(["projects", "set", "proj-a", "--notes-root",
                     str(tmp_path / "notes")]) == 0
    return git_repo


class Stub:
    """The status and ids commands, printing what the test sets."""

    def __init__(self, stub_dir: Path):
        self.stub_dir = stub_dir
        stub_dir.mkdir()
        self.script = stub_dir / "stub.py"
        self.script.write_text(STUB, encoding="utf-8")
        self.ids({FLOW: 11})
        self.runs([])
        self.jobs([])

    def argv(self, kind: str, *more: str) -> list[str]:
        return [PY, str(self.script), str(self.stub_dir), kind, *more]

    def ids(self, by_path: dict) -> None:
        self._write("ids", [{"id": wid, "path": path} for path, wid in by_path.items()])

    def runs(self, found: list) -> None:
        self._write("status", found)

    def jobs(self, found: list) -> None:
        self._write("jobs", found)

    def _write(self, kind: str, data) -> None:
        (self.stub_dir / f"{kind}.json").write_text(json.dumps(data), encoding="utf-8")
        (self.stub_dir / f"{kind}.exit").unlink(missing_ok=True)

    def exits(self, kind: str, code: int) -> None:
        (self.stub_dir / f"{kind}.exit").write_text(str(code))


def api_job(name: str, number: int) -> dict:
    """One job as GitHub's REST API prints it."""
    return {"id": number, "name": name, "status": "completed",
            "conclusion": "success", "html_url": f"https://ci.example/jobs/{number}",
            "created_at": "2026-12-11T00:59:00Z", "labels": ["hosted"],
            "runner_name": "runner-1", "started_at": "2026-12-11T01:00:00Z"}


def default_jobs_read(tmp_path, monkeypatch, pages: str, *, code: int = 0,
                      said: str = "", slug: str | None = "owner/name"):
    """Run the built-in jobs read against a stand-in for gh."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    repo = slug or ci.OWN_SLUG
    hostname = []
    if slug is not None and slug.count("/") == 2:
        host, owner, name = slug.split("/")
        hostname = ["--hostname", host]
        repo = f"{owner}/{name}"
    endpoint = (f"repos/{repo}/actions/runs/77/jobs?"
                "filter=latest&per_page=50")
    source = ("import sys\n"
              f"assert sys.argv[1:] == {['api', *hostname, '--paginate', endpoint]!r}\n"
              f"sys.stdout.write({pages!r})\n"
              f"sys.stderr.write({said!r})\n"
              f"raise SystemExit({code})\n")
    console_script(bin_dir, "gh", source)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    status = ("status",) if slug is None else ("status", "--repo", slug)
    found = ci.Declared(workflows=(), local=None, local_timeout_s=None, remote=None,
                        status=status, ids=(), status_timeout_s=30)
    return ci.run_jobs(found, "77", values={"tip": "a" * 40}, cwd=tmp_path)


@pytest.mark.parametrize(("pages", "names"), [
    (json.dumps({"total_count": 83,
                 "jobs": [api_job(f"job {number}", number) for number in range(1, 51)]})
     + json.dumps({"total_count": 83,
                   "jobs": [api_job(f"job {number}", number)
                            for number in range(51, 84)]}),
     [f"job {number}" for number in range(1, 84)]),
    (json.dumps({"total_count": 1, "jobs": [api_job("one", 1)]}), ["one"]),
    (json.dumps({"total_count": 0, "jobs": []}), []),
])
def test_the_builtin_jobs_read_joins_every_page_and_maps_the_fields(
        tmp_path, monkeypatch, pages, names):
    argv, jobs = default_jobs_read(tmp_path, monkeypatch, pages)

    assert argv[-1] == (
        "repos/owner/name/actions/runs/77/jobs?filter=latest&per_page=50")
    assert [one["name"] for one in jobs] == names
    assert all(set(one) == {"name", "status", "conclusion", "createdAt", "databaseId",
                            "labels", "runner", "startedAt", "url"}
               for one in jobs)
    if jobs:
        assert jobs[0]["createdAt"] == "2026-12-11T00:59:00Z"
        assert jobs[0]["databaseId"] == 1
        assert jobs[0]["labels"] == ["hosted"]
        assert jobs[0]["runner"] == "runner-1"
        assert jobs[0]["startedAt"] == "2026-12-11T01:00:00Z"
        assert jobs[0]["url"] == "https://ci.example/jobs/1"


def test_the_builtin_jobs_read_lets_gh_get_the_repo_from_the_remote(tmp_path,
                                                                    monkeypatch):
    pages = json.dumps({"total_count": 0, "jobs": []})
    argv, jobs = default_jobs_read(tmp_path, monkeypatch, pages, slug=None)

    assert argv[-1] == (
        "repos/{owner}/{repo}/actions/runs/77/jobs?filter=latest&per_page=50")
    assert jobs == []


def test_the_builtin_jobs_read_passes_an_enterprise_hostname_to_gh(tmp_path,
                                                                   monkeypatch):
    pages = json.dumps({"total_count": 0, "jobs": []})

    argv, jobs = default_jobs_read(tmp_path, monkeypatch, pages,
                                  slug="ghe.example.com/owner/name")

    assert argv == (
        "gh", "api", "--hostname", "ghe.example.com", "--paginate",
        "repos/owner/name/actions/runs/77/jobs?filter=latest&per_page=50")
    assert jobs == []


def test_a_failed_later_page_fails_the_whole_builtin_jobs_read(tmp_path, monkeypatch):
    first = json.dumps({"total_count": 83, "jobs": [api_job("one", 1)]})

    with pytest.raises(ci.ReadFailed) as caught:
        default_jobs_read(tmp_path, monkeypatch, first, code=1,
                          said="gh: HTTP 502 while reading the next page\n")

    assert caught.value.is_server_error
    assert caught.value.why == "exited 1: gh: HTTP 502 while reading the next page"


def move_declared() -> ci.Declared:
    """A CI declaration whose old mac jobs may move to another runner label."""
    return ci.Declared(
        workflows=(), local=None, local_timeout_s=None, remote=None,
        status=("status",), ids=("ids",), status_timeout_s=30,
        move=ci.Move(("mac *",), "hosted", 5, 1200, "other",
                     ("route",), ("unroute",)))


def move_job(number: int, name: str = "mac tests", *, status: str = "queued",
             conclusion=None, label: str = "hosted", runner=None,
             created_at: str = "2026-12-11T00:00:00Z") -> dict:
    """One raw jobs-command row with every field a configured move needs."""
    return {
        "name": name, "status": status, "conclusion": conclusion,
        "createdAt": created_at, "databaseId": number, "labels": [label],
        "runner": runner, "startedAt": None, "url": f"https://ci.example/{number}",
    }


def move_host(monkeypatch, candidate: list[dict], active: list[dict], *,
              runners: list[dict] | None = None, refuse_runners: bool = False):
    """Give `QueueCi.move_check` stand-ins for jobs, active runs and runners."""
    calls: list[tuple[str, str]] = []

    def run_jobs(_found, run, *, values, cwd):
        del cwd
        calls.append((str(run), str(values["tip"])))
        jobs = candidate if str(run) == "101" else active
        return ("jobs", str(run)), [dict(one) for one in jobs]

    def output(argv, *, cwd, timeout_s):
        del cwd, timeout_s
        command = " ".join(argv)
        if "actions/runs?status=queued" in command:
            return json.dumps({"workflow_runs": []}).encode()
        if "actions/runs?status=in_progress" in command:
            return json.dumps({"workflow_runs": [
                {"id": 201, "head_sha": "b" * 40},
            ]}).encode()
        if refuse_runners:
            raise ci.ReadFailed(argv, "exited 1: runners refused")
        return json.dumps({"runners": runners or []}).encode()

    monkeypatch.setattr(ci, "run_jobs", run_jobs)
    monkeypatch.setattr(ci, "_output", output)
    return calls


def test_a_move_waits_for_the_whole_age_then_counts_only_its_label_and_free_runner(
        tmp_path, monkeypatch):
    active = [move_job(number, name=f"hosted {number}", status="in_progress")
              for number in range(1, 6)]
    active += [move_job(number, name=f"linux {number}", status="in_progress",
                        label="linux") for number in range(6, 21)]
    calls = move_host(
        monkeypatch, [move_job(101)], active,
        runners=[{"status": "online", "busy": False,
                  "labels": [{"name": "other"}]}])
    queue = queue_ci.QueueCi(move_declared(), local_log=tmp_path / "local.log")
    read = queue_ci.Read(ci.PENDING, ("101",), ())
    created_s = datetime(2026, 12, 11, tzinfo=timezone.utc).timestamp()

    assert queue.move_check(tmp_path, "a" * 40, read, created_s + 1199) == \
        queue_ci.MoveCheck()
    assert calls == [("101", "a" * 40)]

    checked = queue.move_check(tmp_path, "a" * 40, read, created_s + 1200)
    assert checked == queue_ci.MoveCheck(
        (queue_ci.MoveJob("101", "mac tests", 1200),), 5, to_free=True)
    assert ("201", "b" * 40) in calls


def test_twenty_active_jobs_with_the_source_label_one_under_full_are_owed(
        tmp_path, monkeypatch):
    active = [move_job(number, status="in_progress") for number in range(1, 5)]
    active += [move_job(number, status="in_progress", label="windows")
               for number in range(5, 21)]
    move_host(monkeypatch, [move_job(101)], active)
    queue = queue_ci.QueueCi(move_declared(), local_log=tmp_path / "local.log")
    now_s = datetime(2026, 12, 11, 0, 21, tzinfo=timezone.utc).timestamp()

    assert queue.move_check(tmp_path, "a" * 40,
                            queue_ci.Read(ci.PENDING, ("101",), ()), now_s) == \
        queue_ci.MoveCheck(
            label_count=4,
            missed=(queue_ci.MoveJob("101", "mac tests", 1260),))


@pytest.mark.parametrize("candidate", [
    [move_job(101), move_job(102, name="linux", status="in_progress")],
    [move_job(101), move_job(102, name="linux", status="completed",
                            conclusion="failure")],
], ids=["another-job-in-progress", "a-job-failed"])
def test_a_run_with_work_in_progress_or_failed_is_not_moved(
        tmp_path, monkeypatch, candidate):
    move_host(monkeypatch, candidate, [move_job(number, status="in_progress")
                                      for number in range(1, 6)])
    queue = queue_ci.QueueCi(move_declared(), local_log=tmp_path / "local.log")
    now_s = datetime(2026, 12, 11, 0, 21, tzinfo=timezone.utc).timestamp()

    assert queue.move_check(tmp_path, "a" * 40,
                            queue_ci.Read(ci.PENDING, ("101",), ()), now_s) == \
        queue_ci.MoveCheck(blocked=True)


@pytest.mark.parametrize("candidate", [
    [move_job(101, status="waiting")],
    [move_job(101, runner="hosted runner 1")],
], ids=["waiting-on-needs", "already-has-runner"])
def test_a_job_not_queued_for_a_runner_is_not_counted(
        tmp_path, monkeypatch, candidate):
    calls = move_host(monkeypatch, candidate, [])
    queue = queue_ci.QueueCi(move_declared(), local_log=tmp_path / "local.log")
    now_s = datetime(2026, 12, 11, 0, 21, tzinfo=timezone.utc).timestamp()

    assert queue.move_check(tmp_path, "a" * 40,
                            queue_ci.Read(ci.PENDING, ("101",), ()), now_s) == \
        queue_ci.MoveCheck()
    assert calls == [("101", "a" * 40)]


@pytest.mark.parametrize("missing", ["createdAt", "labels", "runner"])
def test_a_jobs_row_without_a_move_field_is_refused_only_by_the_move_read(
        tmp_path, monkeypatch, missing):
    job = move_job(101)
    del job[missing]
    move_host(monkeypatch, [job], [])
    queue = queue_ci.QueueCi(move_declared(), local_log=tmp_path / "local.log")

    assert len(queue.latest_jobs(tmp_path, "a" * 40, ("101",))) == 1
    with pytest.raises(ci.ReadFailed, match="createdAt, labels and runner"):
        queue.move_check(tmp_path, "a" * 40,
                         queue_ci.Read(ci.PENDING, ("101",), ()), 1.0)


def test_a_move_source_job_carries_only_the_source_label(tmp_path, monkeypatch):
    candidate = move_job(101)
    candidate["labels"] = ["hosted", "self-hosted"]
    calls = move_host(monkeypatch, [candidate], [])
    queue = queue_ci.QueueCi(move_declared(), local_log=tmp_path / "local.log")
    now_s = datetime(2026, 12, 11, 0, 21, tzinfo=timezone.utc).timestamp()

    assert queue.move_check(tmp_path, "a" * 40,
                            queue_ci.Read(ci.PENDING, ("101",), ()), now_s) == \
        queue_ci.MoveCheck()
    assert calls == [("101", "a" * 40)]


def test_a_multi_label_active_job_does_not_fill_the_source_label(
        tmp_path, monkeypatch):
    active = [move_job(number, status="in_progress") for number in range(1, 6)]
    active[-1]["labels"] = ["hosted", "self-hosted"]
    move_host(monkeypatch, [move_job(101)], active)
    queue = queue_ci.QueueCi(move_declared(), local_log=tmp_path / "local.log")
    now_s = datetime(2026, 12, 11, 0, 21, tzinfo=timezone.utc).timestamp()

    assert queue.move_check(tmp_path, "a" * 40,
                            queue_ci.Read(ci.PENDING, ("101",), ()), now_s) == \
        queue_ci.MoveCheck(
            label_count=4,
            missed=(queue_ci.MoveJob("101", "mac tests", 1260),))


def test_an_invalid_creation_time_is_a_failed_move_read(tmp_path, monkeypatch):
    move_host(monkeypatch, [move_job(101, created_at="not a time")], [])
    queue = queue_ci.QueueCi(move_declared(), local_log=tmp_path / "local.log")

    with pytest.raises(ci.ReadFailed, match="invalid createdAt"):
        queue.move_check(tmp_path, "a" * 40,
                         queue_ci.Read(ci.PENDING, ("101",), ()), 1.0)


def test_a_ci_declaration_without_a_move_makes_no_move_host_call(tmp_path, monkeypatch):
    declared = dataclasses.replace(move_declared(), move=None)
    monkeypatch.setattr(ci, "run_jobs", lambda *_args, **_kwargs: pytest.fail(
        "the jobs host was called"))
    queue = queue_ci.QueueCi(declared, local_log=tmp_path / "local.log")

    assert queue.move_check(tmp_path, "a" * 40,
                            queue_ci.Read(ci.PENDING, ("101",), ()), 1.0) == \
        queue_ci.MoveCheck()


@pytest.fixture
def stub(tmp_path):
    return Stub(tmp_path / "stub")


@pytest.fixture
def setup(repo, stub, write_config, tmp_path, capsys):
    """`setup(local=..., remote=None, workflows=(FLOW,), extra="")`: write the config
    with a full check, `ci` reading the stub, and a local run (a Python line, or
    "none"); open the round with B1 commissioned and one commit on it. Returns
    `(round log, worktree repo, the commission)`."""
    done: list = []

    def configure(local: str = "print('local ran')", *, remote: str | None = None,
                  workflows=(FLOW,), status=None, ref: str | None = None,
                  full_ref: str | None = None, extra: str = "",
                  pick: str | None = None, local_fields: str = ""):
        full = shlex.join([PY, "-c", "print('full ran')"])
        if local == ci.NONE:
            local_toml = '"none"'
        else:
            local_toml = (f"{{ command = {json.dumps(shlex.join([PY, '-c', local]))}"
                          f"{local_fields} }}")
        status = stub.argv("status", "{tip}") if status is None else status
        flows = ", ".join(
            json.dumps(one) if isinstance(one, str)
            else f"{{ path = {json.dumps(one[0])}, jobs = {json.dumps(list(one[1]))} }}"
            for one in workflows)
        table = (f"workflows = [{flows}], local = {local_toml}, "
                 f"status = {json.dumps(status)}, ids = {json.dumps(stub.argv('ids'))}, "
                 f"jobs = {json.dumps(stub.argv('jobs', '{run}'))}")
        if remote is not None:
            table += f", remote = {json.dumps(remote)}"
        if ref is not None:
            table += f", ref = {json.dumps(ref)}"
        if full_ref is not None:
            table += f", full_ref = {json.dumps(full_ref)}"
        pick_text = "" if pick is None else f", pick = {pick}"
        write_config(f"[projects.proj-a]\ncheck = {{ command = {json.dumps(full)}"
                     f"{pick_text} }}\n"
                     f"{extra}ci = {{ {table} }}\n")
        if done:
            return done[0]
        opening.open_round(ROUND, description="a placeholder round", by="planner",
                           flow="fix")
        path = log.round_log(tmp_path / "notes" / "rounds" / "a-round")
        log.append(path, "stage.declared",
                   {"id": "B1", "repo": "proj-a", "branch": "work", "after": []},
                   by="planner")
        made = commissioning.commission(ROUND, "B1", builder="coder", by="planner")
        tree = type(repo)(made.worktree)
        tree.commit("work.txt", "the work")
        capsys.readouterr()
        done.append((path, tree, made))
        return done[0]

    return configure


def events(path: Path, kind: str) -> list[dict]:
    return [one for one in log.read(path) if one["type"] == kind]


def placed(event: dict, key: str) -> Path:
    """The place `event` records under `key`, read as rounds reads it: a record holds a
    place under the home folder from `~` (on Windows rounds' own folders are under it)."""
    return Path(places.expand_home(event[key]))


def green_at(stub: Stub, tip: str, **fields) -> None:
    stub.runs([run(**{"headSha": tip, **fields})])


def check_step(path: Path) -> steps.Step:
    state = states.fold(log.read_round(path))
    return steps.one(state, "check", "B1", name=ROUND,
                     seen=checking.seen_of(state, ROUND, settings=settings.load()))


# -- check by CI -------------------------------------------------------------------------

def test_a_check_by_ci_runs_the_local_part_and_records_the_read(setup, stub, repo):
    path, tree, _made = setup()
    green_at(stub, tree.rev())

    done = checking.check(ROUND, "B1", by="coder")

    [local] = events(path, "check.ran")
    [read] = events(path, ci.READ)
    assert (local["step"], local["commit"], local["exit_code"]) == (
        ci.LOCAL, tree.rev(), 0)
    assert placed(local, "output").read_text().strip() == "local ran"
    assert (read["commit"], read["merge_base"], read["reading"]) == (
        tree.rev(), repo.rev("main"), ci.GREEN)
    assert read["status_argv"] == stub.argv("status", tree.rev())
    assert read["workflows"] == [{"path": FLOW, "id": 11, "reading": ci.GREEN,
                                  "url": "https://example.test/run/1"}]
    assert done.passed
    assert check_step(path).state == steps.DONE


def test_one_ticket_stands_from_the_local_part_to_the_record_of_both(
        setup, stub, monkeypatch):
    path, tree, _made = setup()
    green_at(stub, tree.rev())
    seen: list[tuple[str, int]] = []
    run_held, read, remove = checking.run_held, ci.read, quiet.remove

    def noted(word, call):
        def act(*args, **options):
            seen.append((word, len(quiet.live_tickets())))
            return call(*args, **options)
        return act

    monkeypatch.setattr(checking, "run_held", noted("local", run_held))
    monkeypatch.setattr(ci, "read", noted("read", read))
    monkeypatch.setattr(quiet, "remove", lambda at: (
        seen.append(("on record", len(events(path, "check.ran")) + len(events(path, ci.READ)))),
        remove(at)))
    checking.check(ROUND, "B1", by="coder")
    assert seen == [("local", 1), ("read", 1), ("on record", 2)]
    assert quiet.live_tickets() == []


def test_ci_local_s_workers_is_recorded_with_its_run(setup, stub):
    path, tree, _made = setup(local_fields=", workers = 3")
    green_at(stub, tree.rev())

    checking.check(ROUND, "B1", by="coder")

    [event] = events(path, "check.ran")
    assert (event["step"], event["workers"]) == (ci.LOCAL, 3)
    assert event["place"] == "here" and "declared" not in event


@pytest.mark.parametrize("alone", [True, False])
def test_ci_local_s_alone_and_the_worktree_go_into_its_ticket_and_holder_record(
        setup, stub, monkeypatch, alone):
    from test_queue_local import recorded

    path, tree, made = setup(local_fields=f", alone = {json.dumps(alone)}")
    green_at(stub, tree.rev())
    tickets, holders = recorded(monkeypatch)

    checking.check(ROUND, "B1", by="coder")

    [event] = events(path, "check.ran")
    assert event["step"] == ci.LOCAL and event["exit_code"] == 0
    for one in [*tickets, *holders]:
        assert one.get("alone", False) is alone
        assert Path(one["cwd"]) == Path(made.worktree)
    assert holders


def test_ci_local_does_not_run_a_configured_check_pick(setup, stub, tmp_path):
    marker = tmp_path / "picked"
    command = shlex.join([PY, "-c", f"from pathlib import Path; "
                            f"Path({str(marker)!r}).write_text('ran')"])
    path, tree, _made = setup(pick=f"{{ command = {json.dumps(command)} }}")
    green_at(stub, tree.rev())

    checking.check(ROUND, "B1", by="coder")

    assert not marker.exists()
    [event] = events(path, "check.ran")
    assert event["step"] == ci.LOCAL and "pick" not in event


def test_a_rerun_after_pending_reads_again_and_does_not_run_the_local_part_again(
        setup, stub, capsys):
    path, tree, _made = setup()
    green_at(stub, tree.rev(), status="in_progress", conclusion="")

    assert main(["check", ROUND, "B1"]) == 1
    assert "once CI ends" in capsys.readouterr().out
    assert check_step(path).state == steps.READY

    green_at(stub, tree.rev())
    assert main(["check", ROUND, "B1"]) == 0

    assert [one["step"] for one in events(path, "check.ran")] == [ci.LOCAL]
    assert [one["reading"] for one in events(path, ci.READ)] == [ci.PENDING, ci.GREEN]
    assert check_step(path).state == steps.DONE


def test_a_failed_local_part_stops_the_check_before_ci_is_read(setup, stub):
    path, tree, _made = setup("raise SystemExit(3)")
    green_at(stub, tree.rev())

    done = checking.check(ROUND, "B1", by="coder")

    assert [one["exit_code"] for one in events(path, "check.ran")] == [3]
    assert events(path, ci.READ) == [] and not done.passed


@pytest.mark.parametrize("how", ["exit", "bad-json", "missing-field", "two-ids",
                                 "not-on-path", "timeout"])
def test_a_failed_read_records_nothing_and_names_the_full_check(setup, stub, how,
                                                                tmp_path):
    status = None
    if how == "not-on-path":
        status = [str(tmp_path / "no-such-command")]
    elif how == "timeout":
        status = [PY, "-c", "import time; time.sleep(30)"]
    path, tree, _made = setup(ci.NONE, status=status)
    green_at(stub, tree.rev())
    if how == "exit":
        stub.exits("status", 4)
    elif how == "bad-json":
        (stub.stub_dir / "ids.json").write_text("not json")
    elif how == "missing-field":
        stub.runs([{"headSha": tree.rev()}])
    elif how == "two-ids":
        (stub.stub_dir / "ids.json").write_text(json.dumps(
            [{"id": 1, "path": FLOW}, {"id": 2, "path": FLOW}]))
    if how == "timeout":
        config = paths.LAYOUT.config_file()
        config.write_text(config.read_text().replace("ci = { ",
                                                     "ci = { status_timeout_s = 1, "))
    before = path.read_bytes()

    with pytest.raises(Refused) as caught:
        checking.check(ROUND, "B1", by="coder")

    assert "CI could not be read" in str(caught.value)
    assert f"moxi rounds check {ROUND} B1 --full" in str(caught.value)
    assert path.read_bytes() == before


def test_full_runs_the_declared_check_and_meets_the_gate_whatever_ci_reads(setup, stub):
    path, tree, _made = setup()
    green_at(stub, tree.rev(), conclusion="failure")
    checking.check(ROUND, "B1", by="coder")
    assert check_step(path).state == steps.READY

    done = checking.check(ROUND, "B1", by="coder", full=True)

    assert (done.step, done.passed) == ("check", True)
    assert check_step(path).state == steps.DONE


def test_with_local_none_a_green_reading_alone_meets_the_gate(setup, stub):
    path, tree, _made = setup(ci.NONE)
    green_at(stub, tree.rev())

    checking.check(ROUND, "B1", by="coder")

    assert events(path, "check.ran") == []
    assert check_step(path).state == steps.DONE


@pytest.mark.parametrize("fields", [{"conclusion": "failure"},
                                    {"status": "queued", "conclusion": ""},
                                    {"headSha": "b" * 40}])
def test_red_pending_and_absent_do_not_meet_the_gate(setup, stub, fields):
    path, tree, _made = setup()
    green_at(stub, tree.rev(), **fields)

    checking.check(ROUND, "B1", by="coder")

    found = check_step(path)
    assert found.state == steps.READY
    assert found.owes[0].startswith("by the full check: check has no run on record")
    assert found.owes[1].startswith("by CI: CI reads ")


def test_a_reading_at_an_older_tip_does_not_meet_the_gate(setup, stub):
    path, tree, _made = setup()
    green_at(stub, tree.rev())
    checking.check(ROUND, "B1", by="coder")

    tree.commit("more.txt")

    assert check_step(path).owes[1] == (f"by CI: CI has no reading on record for B1 at "
                                        f"{tree.rev()[:12]}")


def test_a_workflow_list_or_a_local_command_changed_since_does_not_meet_the_gate(
        setup, stub):
    path, tree, _made = setup()
    green_at(stub, tree.rev())
    checking.check(ROUND, "B1", by="coder")

    setup(workflows=(FLOW, OTHER))
    assert "the workflows named now are" in check_step(path).owes[1]

    setup("print('another local')")
    assert "the command is now" in check_step(path).owes[1]


def test_the_check_pushes_to_the_remote_first_and_the_pre_push_hook_runs(
        setup, stub, repo, tmp_path):
    bare = tmp_path / "remote.git"
    repo.git("init", "-q", "--bare", str(bare))
    repo.git("remote", "add", "origin", str(bare))
    hook = Path(repo.git("rev-parse", "--git-common-dir"))
    hook = (hook if hook.is_absolute() else repo.root / hook) / "hooks" / "pre-push"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text(f"#!/bin/sh\necho pushed >> {sh_path(tmp_path / 'hook-ran')}\n")
    hook.chmod(hook.stat().st_mode | stat.S_IXUSR)
    _path, tree, _made = setup(remote="origin")
    green_at(stub, tree.rev())

    done = checking.check(ROUND, "B1", by="coder")

    assert done.pushed == "origin"
    assert repo.git("--git-dir", str(bare), "rev-parse", "refs/heads/work") == tree.rev()
    assert (tmp_path / "hook-ran").read_text() == "pushed\n"


def test_a_check_reads_the_jobs_named_and_records_each(setup, stub):
    path, tree, _made = setup(ci.NONE, workflows=[(FLOW, ("linux", "web (ubuntu-latest)"))])
    green_at(stub, tree.rev(), databaseId=77, conclusion="failure")
    stub.jobs([job("linux"), job("web (ubuntu-latest)"),
               job("browser (ui, chromium)", conclusion="failure")])

    done = checking.check(ROUND, "B1", by="coder")

    [read] = events(path, ci.READ)
    assert done.passed and read["reading"] == ci.GREEN
    assert read["jobs_argvs"] == [stub.argv("jobs", "77")]
    assert [(one["name"], one["reading"]) for one in read["workflows"][0]["jobs"]] == [
        ("linux", ci.GREEN), ("web (ubuntu-latest)", ci.GREEN)]
    assert check_step(path).state == steps.DONE

    setup(ci.NONE, workflows=[(FLOW, ("linux",))])
    owes = check_step(path).owes[1]
    assert f"for {FLOW} (jobs linux, web (ubuntu-latest))" in owes
    assert f"named now are {FLOW} (jobs linux)" in owes
    setup(ci.NONE, workflows=[FLOW])
    assert "the workflows named now are" in check_step(path).owes[1]


def test_a_check_by_ci_asks_no_place_of_a_project_that_names_them(setup, stub):
    """It runs here, though no place of the list can be used; the full check reads it."""
    path, tree, _made = setup(extra='check_places = ["far"]\nlanes = { far = {} }\n')
    green_at(stub, tree.rev())
    said: list[str] = []

    assert checking.check(ROUND, "B1", by="coder", say=said.append).passed

    assert not any("place" in line for line in said)
    [local] = events(path, "check.ran")
    assert "passed_over" not in local
    checking.check(ROUND, "B1", by="coder", full=True, say=said.append)
    assert any(line.startswith("passed over lane far: ") for line in said)
    assert [one["place"] for one in events(path, "check.ran")[1]["passed_over"]] == ["far"]


def test_with_no_run_at_the_tip_a_workflow_read_by_its_jobs_owes_ci_reading_absent(
        setup, stub):
    path, tree, _made = setup(ci.NONE, workflows=[(FLOW, ("linux", "web (ubuntu-latest)"))])
    stub.runs([])

    checking.check(ROUND, "B1", by="coder")

    [read] = events(path, ci.READ)
    assert [(one["name"], one["reading"]) for one in read["workflows"][0]["jobs"]] == [
        ("linux", ci.ABSENT), ("web (ubuntu-latest)", ci.ABSENT)]
    assert check_step(path).owes[1] == f"by CI: CI reads absent at {tree.rev()[:12]}"


def test_a_failed_job_read_records_nothing(setup, stub):
    path, tree, _made = setup(ci.NONE, workflows=[(FLOW, ("linux",))])
    green_at(stub, tree.rev())
    stub.jobs([{"name": "linux"}])
    before = path.read_bytes()

    with pytest.raises(Refused) as caught:
        checking.check(ROUND, "B1", by="coder")

    assert "printed a job with no status, conclusion" in str(caught.value)
    assert path.read_bytes() == before


def sh_path(path: Path) -> str:
    """`path` as a hook's shell reads it, quoted: git runs a hook with its own sh on every
    system, which on Windows takes a backslash as an escape and `/` as a separator."""
    return shlex.quote(path.as_posix())


def bare_remote(repo, tmp_path, hook: str = "") -> Path:
    bare = tmp_path / "remote.git"
    repo.git("init", "-q", "--bare", str(bare))
    repo.git("remote", "add", "origin", str(bare))
    if hook:
        hooks = Path(repo.git("rev-parse", "--git-common-dir"))
        hooks = (hooks if hooks.is_absolute() else repo.root / hooks) / "hooks"
        hooks.mkdir(exist_ok=True)
        (hooks / "pre-push").write_text(hook)
        (hooks / "pre-push").chmod(0o755)
    return bare


def test_with_a_ref_the_tip_is_forced_to_ci_s_own_branch_and_recorded(
        setup, stub, repo, tmp_path, capsys):
    bare = bare_remote(repo, tmp_path,
                       f"#!/bin/sh\ncat >> {sh_path(tmp_path / 'hook-read')}\n")
    path, tree, _made = setup(remote="origin", ref="ci/{branch}")
    green_at(stub, tree.rev())

    assert main(["check", ROUND, "B1"]) == 0

    assert "pushed: origin ci/work, forced" in capsys.readouterr().out
    assert repo.git("--git-dir", str(bare), "rev-parse", "refs/heads/ci/work") == tree.rev()
    assert repo.git("--git-dir", str(bare), "branch", "--list", "work") == ""
    [local] = events(path, "check.ran")
    [read] = events(path, ci.READ)
    assert local["pushed"] == read["pushed"] == {"remote": "origin", "ref": "ci/work"}

    tree.git("commit", "-q", "--amend", "-m", "the work, reworded")
    green_at(stub, tree.rev())
    assert checking.check(ROUND, "B1", by="coder").ref == "ci/work"
    assert repo.git("--git-dir", str(bare), "rev-parse", "refs/heads/ci/work") == tree.rev()
    assert f"{tree.rev()} {tree.rev()} refs/heads/ci/work" in (tmp_path / "hook-read").read_text()


def test_the_check_never_pushes_the_name_full_ref_gives(setup, stub, repo, tmp_path,
                                                        capsys):
    bare = bare_remote(repo, tmp_path,
                       f"#!/bin/sh\ncat >> {sh_path(tmp_path / 'hook-read')}\n")
    path, tree, _made = setup(remote="origin", ref="ci/{branch}",
                              full_ref="ci-full/{branch}")
    green_at(stub, tree.rev())

    assert main(["check", ROUND, "B1"]) == 0

    assert "pushed: origin ci/work, forced" in capsys.readouterr().out
    pushed = repo.git("--git-dir", str(bare), "for-each-ref", "--format=%(refname)")
    assert pushed.split() == ["refs/heads/ci/work"]
    assert "ci-full" not in (tmp_path / "hook-read").read_text()
    [local] = events(path, "check.ran")
    [read] = events(path, ci.READ)
    assert local["pushed"] == read["pushed"] == {"remote": "origin", "ref": "ci/work"}


#: A pre-push hook that, like a push guard, refuses a push with no ref lines, and keeps
#: each line it reads.
NEEDS_A_LINE = ("#!/bin/sh\nread line || {{ echo 'no ref lines' >&2; exit 1; }}\n"
                "echo \"$line\" >> {}\n")


def test_a_check_again_at_a_tip_the_ref_already_holds_pushes_nothing_and_reads_ci(
        setup, stub, repo, tmp_path, capsys):
    read = tmp_path / "hook-read"
    bare = bare_remote(repo, tmp_path, NEEDS_A_LINE.format(sh_path(read)))
    path, tree, _made = setup(remote="origin", ref="ci/{branch}")
    green_at(stub, tree.rev())
    assert main(["check", ROUND, "B1"]) == 0
    capsys.readouterr()

    assert main(["check", ROUND, "B1"]) == 0

    said = capsys.readouterr().out
    assert "pushed: nothing, origin ci/work is already at the tip" in said
    assert len(read.read_text().splitlines()) == 1
    assert repo.git("--git-dir", str(bare), "rev-parse", "refs/heads/ci/work") == tree.rev()
    reads = events(path, ci.READ)
    assert len(reads) == 2
    assert reads[-1]["pushed"] == {"remote": "origin", "ref": "ci/work"}


def test_a_ref_at_another_commit_is_pushed_again(setup, stub, repo, tmp_path):
    read = tmp_path / "hook-read"
    bare = bare_remote(repo, tmp_path, NEEDS_A_LINE.format(sh_path(read)))
    _path, tree, _made = setup(remote="origin", ref="ci/{branch}")
    repo.git("push", "-q", "--no-verify", "origin", "main:refs/heads/ci/work")
    green_at(stub, tree.rev())

    assert checking.check(ROUND, "B1", by="coder").already is False

    assert repo.git("--git-dir", str(bare), "rev-parse", "refs/heads/ci/work") == tree.rev()
    assert len(read.read_text().splitlines()) == 1


def test_a_branch_ls_remote_lists_by_its_tail_alone_is_not_taken_for_the_ref(
        setup, stub, repo, tmp_path):
    bare = bare_remote(repo, tmp_path)
    _path, tree, _made = setup(remote="origin", ref="ci/{branch}")
    repo.git("push", "-q", "origin", f"{tree.rev()}:refs/heads/x/refs/heads/ci/work")
    green_at(stub, tree.rev())

    assert checking.check(ROUND, "B1", by="coder").already is False

    assert repo.git("--git-dir", str(bare), "rev-parse", "refs/heads/ci/work") == tree.rev()


def test_without_a_ref_a_branch_already_at_the_tip_is_not_pushed_again(
        setup, stub, repo, tmp_path):
    read = tmp_path / "hook-read"
    bare_remote(repo, tmp_path, NEEDS_A_LINE.format(sh_path(read)))
    _path, tree, _made = setup(remote="origin")
    green_at(stub, tree.rev())
    assert checking.check(ROUND, "B1", by="coder").already is False

    assert checking.check(ROUND, "B1", by="coder").already is True

    assert len(read.read_text().splitlines()) == 1


def test_a_push_url_apart_from_the_fetch_url_is_pushed_though_the_fetch_url_is_at_the_tip(
        setup, stub, repo, tmp_path):
    bare_remote(repo, tmp_path)
    _path, tree, _made = setup(remote="origin", ref="ci/{branch}")
    repo.git("push", "-q", "--no-verify", "origin", f"{tree.rev()}:refs/heads/ci/work")
    pushed_to = tmp_path / "push-only.git"
    repo.git("init", "-q", "--bare", str(pushed_to))
    repo.git("remote", "set-url", "--push", "origin", str(pushed_to))
    green_at(stub, tree.rev())

    assert checking.check(ROUND, "B1", by="coder").already is False

    assert repo.git("--git-dir", str(pushed_to), "rev-parse", "refs/heads/ci/work") == tree.rev()


def test_a_push_is_skipped_only_when_every_push_url_is_at_the_tip(
        setup, stub, repo, tmp_path):
    read = tmp_path / "hook-read"
    bare = bare_remote(repo, tmp_path, f"#!/bin/sh\ncat >> {sh_path(read)}\n")
    _path, tree, _made = setup(remote="origin", ref="ci/{branch}")
    second = tmp_path / "second.git"
    repo.git("init", "-q", "--bare", str(second))
    repo.git("remote", "set-url", "--add", "--push", "origin", str(bare))
    repo.git("remote", "set-url", "--add", "--push", "origin", str(second))
    repo.git("push", "-q", "--no-verify", str(bare), f"{tree.rev()}:refs/heads/ci/work")
    green_at(stub, tree.rev())

    assert checking.check(ROUND, "B1", by="coder").already is False
    assert repo.git("--git-dir", str(second), "rev-parse", "refs/heads/ci/work") == tree.rev()
    assert len(read.read_text().splitlines()) == 1

    assert checking.check(ROUND, "B1", by="coder").already is True
    assert len(read.read_text().splitlines()) == 1


def test_without_a_ref_the_push_goes_to_the_branch_name_and_records_no_ref(
        setup, stub, repo, tmp_path):
    bare = bare_remote(repo, tmp_path)
    path, tree, _made = setup(remote="origin")
    green_at(stub, tree.rev())

    assert checking.check(ROUND, "B1", by="coder").ref is None

    assert repo.git("--git-dir", str(bare), "rev-parse", "refs/heads/work") == tree.rev()
    assert all("pushed" not in one for one in events(path, ci.READ))


def test_a_push_to_ci_s_ref_a_guard_refuses_records_nothing_and_names_the_way_on(
        setup, stub, repo, tmp_path):
    bare_remote(repo, tmp_path, "#!/bin/sh\necho 'a secret in abc123' >&2\nexit 1\n")
    path, tree, _made = setup(remote="origin", ref="ci/{branch}")
    green_at(stub, tree.rev())
    before = path.read_bytes()

    with pytest.raises(Refused) as caught:
        checking.check(ROUND, "B1", by="coder")

    said = str(caught.value)
    assert "a secret in abc123" in said and "was refused, so nothing is recorded" in said
    assert "give this text to your lead" in said and "--no-verify" in said
    assert path.read_bytes() == before


def test_a_push_past_its_limit_gives_the_command(setup, stub, repo, tmp_path, monkeypatch):
    slow = tmp_path / "slow"
    slow.touch()
    bare = bare_remote(repo, tmp_path, f"#!/bin/sh\n[ -f {sh_path(slow)} ] && sleep 30\nexit 0\n")
    path, tree, _made = setup(remote="origin", ref="ci/{branch}")
    green_at(stub, tree.rev())
    before = path.read_bytes()
    monkeypatch.setattr(checking, "PUSH_TIMEOUT_S", 2)

    with pytest.raises(Refused) as caught:
        checking.check(ROUND, "B1", by="coder")

    [unmet] = caught.value.unmet
    assert "ran past 2 s, so CI was not read and nothing is recorded" in unmet.reason
    lead, _, command = unmet.fix.partition(": ")
    command, _, then = command.partition("; then ")
    assert lead == "push it once by hand, which has no time limit"
    assert command == (f"git -C {checking._pasted(str(tree.root))} push origin "
                       f"+{tree.rev()}:refs/heads/ci/work")
    assert then.startswith("moxi rounds check ")
    assert path.read_bytes() == before
    slow.unlink()
    assert subprocess.run(command, shell=True, check=False).returncode == 0
    assert repo.git("--git-dir", str(bare), "rev-parse", "refs/heads/ci/work") == tree.rev()


def test_a_build_on_the_target_is_refused_before_any_push(setup, stub, repo, tmp_path):
    bare = bare_remote(repo, tmp_path)
    path, tree, _made = setup(remote="origin", ref="ci/{branch}")
    setup(remote="origin", ref="ci/{branch}", extra='into = "work"\n')
    green_at(stub, tree.rev())
    before = path.read_bytes()

    with pytest.raises(Refused) as caught:
        checking.check(ROUND, "B1", by="coder")

    assert "ci/work is the lead's to push" in str(caught.value)
    assert repo.git("--git-dir", str(bare), "for-each-ref") == ""
    assert path.read_bytes() == before


def test_a_refused_push_records_nothing(setup, stub, repo, tmp_path):
    path, tree, _made = setup(remote="nowhere")
    green_at(stub, tree.rev())
    before = path.read_bytes()

    with pytest.raises(Refused) as caught:
        checking.check(ROUND, "B1", by="coder")

    assert "was refused, so nothing is recorded" in str(caught.value)
    assert path.read_bytes() == before


def test_a_repo_with_no_ci_is_checked_by_the_full_check(repo, write_config, tmp_path):
    full = shlex.join([PY, "-c", "print('full ran')"])
    write_config(f"[projects.proj-a]\ncheck = {{ command = {json.dumps(full)} }}\n")
    opening.open_round(ROUND, description="a placeholder round", by="planner",
                       flow="fix")
    path = log.round_log(tmp_path / "notes" / "rounds" / "a-round")
    log.append(path, "stage.declared",
               {"id": "B1", "repo": "proj-a", "branch": "work", "after": []},
               by="planner")
    made = commissioning.commission(ROUND, "B1", builder="coder", by="planner")
    type(repo)(made.worktree).commit("work.txt")

    done = checking.check(ROUND, "B1", by="coder")

    assert isinstance(done, checking.Ran) and done.step == "check"
    assert events(path, ci.READ) == []


# -- where a reading is shown ------------------------------------------------------------

def test_next_and_show_give_the_newest_reading_and_what_the_gate_owes(setup, stub,
                                                                      capsys):
    _path, tree, _made = setup()
    green_at(stub, tree.rev(), conclusion="failure")
    checking.check(ROUND, "B1", by="coder")

    assert main(["next", ROUND]) == 0
    printed = capsys.readouterr().out
    assert f"ci:    ci red at {tree.rev()[:7]}" in printed
    assert f"{FLOW}: red   https://example.test/run/1" in printed
    assert "owes:  by CI: CI reads red" in printed

    [row] = json.loads(showing.as_json(showing.show(ROUND)))["builds"]
    assert (row["ci"]["reading"], [one["step"] for one in row["step_runs"]]) == (
        ci.RED, [ci.LOCAL])
    assert f"ci red at {tree.rev()[:7]}" in showing.as_text(showing.show(ROUND))


# -- the doctor --------------------------------------------------------------------------

def ci_rows() -> list:
    return [row for row in doctor.rows() if row.name.startswith("ci ")]


def gh_on_path(tmp_path, monkeypatch, auth_exit: int) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    console_script(bin_dir, "gh", f"raise SystemExit({auth_exit})\n")
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")


def default_ci(write_config, local: str = '"none"') -> None:
    write_config(textwrap.dedent(f"""
        [projects.proj-a]
        check = {{ command = "make check" }}
        ci = {{ workflows = ["{FLOW}"], local = {local} }}
    """))


def test_the_doctor_warns_when_gh_is_not_on_path(repo, write_config, monkeypatch,
                                                  tmp_path):
    default_ci(write_config)
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))

    [row] = ci_rows()

    assert (row.name, row.state) == ("ci proj-a", "warn")
    assert "gh is not on PATH" in row.detail
    assert row.problem == "Moxi cannot read CI because it cannot find a command it needs"
    assert "moxi rounds check ROUND B<n> --full" in row.fix_words
    assert row.fix_command is None


def test_the_doctor_requires_gh_for_the_builtin_jobs_read_with_other_commands(
        repo, write_config, monkeypatch, tmp_path):
    command = json.dumps([PY, "-c", "print('[]')"])
    write_config(f'[projects.proj-a]\ncheck = {{ command = "make check" }}\n'
                 f'ci = {{ workflows = [{{ path = "{FLOW}", jobs = ["linux"] }}], '
                 f'local = "none", status = {command}, ids = {command} }}\n')
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))

    [row] = ci_rows()

    assert row.state == "warn" and "gh is not on PATH" in row.detail
    assert row.problem == "Moxi cannot read CI because it cannot find a command it needs"
    assert row.fix_command is None


@pytest.mark.parametrize("fields", ["--json databaseId,headSha,status",
                                    "--json=databaseId,headSha,status"])
def test_the_doctor_names_a_ci_status_that_prints_no_attempt_with_the_word_to_add(
        repo, write_config, monkeypatch, tmp_path, fields):
    gh_on_path(tmp_path, monkeypatch, 0)
    status = json.dumps(["gh", "run", "list", "--commit", "{tip}", *fields.split(" ")])
    write_config(f'[projects.proj-a]\ncheck = {{ command = "make check" }}\n'
                 f'ci = {{ workflows = ["{FLOW}"], local = "none", status = {status} }}\n')

    [row] = ci_rows()

    assert (row.name, row.state) == ("ci proj-a", "warn")
    assert "prints no attempt" in row.detail
    assert "add attempt to its --json fields" in row.detail
    assert row.fix_words == "Add attempt to the --json fields of the project's ci.status command"


@pytest.mark.parametrize("status", [
    None, ["gh", "run", "list", "--json", "attempt,databaseId"], [PY, "-c", "print('[]')"]])
def test_the_doctor_reads_a_ci_status_that_prints_an_attempt_or_names_no_fields_as_ok(
        repo, write_config, monkeypatch, tmp_path, status):
    gh_on_path(tmp_path, monkeypatch, 0)
    given = "" if status is None else f", status = {json.dumps(status)}"
    write_config(f'[projects.proj-a]\ncheck = {{ command = "make check" }}\n'
                 f'ci = {{ workflows = ["{FLOW}"], local = "none"{given} }}\n')

    [row] = ci_rows()

    assert (row.name, row.state) == ("ci proj-a", "ok")
    assert "attempt" not in row.detail


def test_the_doctor_warns_when_gh_is_not_logged_in(repo, write_config, monkeypatch,
                                                   tmp_path):
    default_ci(write_config)
    gh_on_path(tmp_path, monkeypatch, 1)

    [row] = ci_rows()

    assert row.state == "warn" and "gh auth status --active does not exit 0" in row.detail
    assert row.problem == "Moxi could not verify your GitHub CLI login to read CI"
    assert "moxi rounds check ROUND B<n> --full" in row.fix_words
    assert row.fix_command == "gh auth login"


def gh_accounts(tmp_path, monkeypatch, *, active_ok: bool, other_ok: bool,
                knows_active: bool = True) -> Path:
    """A gh that answers `auth status` for an active account and a second one, and
    writes each argv it was given to the file it returns."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    asked = tmp_path / "asked.jsonl"
    console_script(bin_dir, "gh", textwrap.dedent(f"""\
        import json, sys
        with open({str(asked)!r}, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(sys.argv[1:]) + "\\n")
        active = "--active" in sys.argv
        if active and not {knows_active!r}:
            sys.stderr.write("unknown flag: --active\\n")
            raise SystemExit(1)
        ok = {active_ok!r} if active else {active_ok!r} and {other_ok!r}
        raise SystemExit(0 if ok else 1)
        """))
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    return asked


def asked_of(asked: Path) -> list[list[str]]:
    return [json.loads(line) for line in asked.read_text(encoding="utf-8").splitlines()]


def test_the_doctor_reads_ci_when_only_a_second_gh_account_is_invalid(
        repo, write_config, monkeypatch, tmp_path):
    default_ci(write_config)
    monkeypatch.delenv("GH_HOST", raising=False)
    asked = gh_accounts(tmp_path, monkeypatch, active_ok=True, other_ok=False)

    [row] = ci_rows()

    assert (row.name, row.state) == ("ci proj-a", "ok")
    assert asked_of(asked) == [["auth", "status", "--active"]]


def test_the_doctor_warns_when_the_active_gh_account_is_invalid(
        repo, write_config, monkeypatch, tmp_path):
    default_ci(write_config)
    monkeypatch.setenv("GH_HOST", "git.example")
    asked = gh_accounts(tmp_path, monkeypatch, active_ok=False, other_ok=True)

    [row] = ci_rows()

    assert row.state == "warn"
    assert ("gh auth status --active --hostname git.example does not exit 0"
            in row.detail)
    assert row.fix_command == "gh auth login"
    assert asked_of(asked) == [["auth", "status", "--active", "--hostname", "git.example"]]


@pytest.mark.parametrize("logged_in", [True, False])
def test_the_doctor_reads_a_gh_without_active_as_before(
        repo, write_config, monkeypatch, tmp_path, logged_in):
    default_ci(write_config)
    monkeypatch.delenv("GH_HOST", raising=False)
    asked = gh_accounts(tmp_path, monkeypatch, active_ok=logged_in, other_ok=True,
                        knows_active=False)

    [row] = ci_rows()

    assert row.state == ("ok" if logged_in else "warn")
    if not logged_in:
        assert "gh auth status does not exit 0" in row.detail
    assert asked_of(asked) == [["auth", "status", "--active"], ["auth", "status"]]


def test_the_doctor_names_the_unlock_even_with_an_env_token(
        repo, write_config, monkeypatch, tmp_path):
    default_ci(write_config)
    gh_on_path(tmp_path, monkeypatch, 0)
    monkeypatch.setenv("GH_TOKEN", "test-token")
    monkeypatch.setenv("GH_CONFIG_DIR", str(tmp_path / "empty"))
    probes = []

    def probe(*, timeout_s):
        probes.append(timeout_s)
        return True

    def no_command(*_args, **_kwargs):
        pytest.fail("gh auth status touched the locked keyring")

    monkeypatch.setattr(terminal, "desktop_keyring_locked", probe)
    monkeypatch.setattr(proc, "run", no_command)
    [row] = list(doctor._ci(doctor._CiAuth()))
    assert row.state == "warn"
    assert "desktop keyring is locked" in row.detail
    assert row.problem == "The desktop keyring is locked, so Moxi cannot read GitHub CI"
    assert row.fix_words == "Unlock the desktop keyring to resume GitHub CI"
    assert row.fix_command is None
    assert row.fix == row.fix_words
    assert probes == [2.0]


@pytest.mark.parametrize(("argv", "config", "overrides", "blocked"), [
    (["other-command", "status"], "", {}, False),
    (["gh", "run", "list", "-R", "owner/repo"], "github.com: {oauth_token: file}", {}, False),
    (["gh", "auth", "status"], "github.com: {oauth_token: file}", {}, False),
    (["gh", "auth", "status"], "github.com: {oauth_token: file, users: {other: {}}}", {}, True),
    (["gh", "auth", "status", "--active"],
     "github.com: {oauth_token: file, users: {other: {}}}", {}, False),
    (["gh", "auth", "status", "--active"], "github.com: {users: {me: {oauth_token: x}}}",
     {}, True),
    (["gh", "auth", "status", "--active", "--hostname", "git.example"],
     "github.com: {users: {}}\ngit.example: {oauth_token: file, users: {other: {}}}", {},
     False),
    (["gh", "api", "--hostname", "git.example", "user"],
     "github.com: {oauth_token: file}", {"GH_TOKEN": "test-token"}, True),
    (["gh", "api", "--hostname=git.example", "user"],
     "git.example: {oauth_token: file}", {}, False),
    (["gh", "api", "--hostname", "git.example", "user"],
     "", {"GH_ENTERPRISE_TOKEN": "test-token"}, False),
])
def test_only_a_matching_token_bypasses_a_locked_keyring(
        argv, config, overrides, blocked, monkeypatch, tmp_path):
    def probe(*, timeout_s):
        asked.append(timeout_s)
        return True

    asked = []
    monkeypatch.setattr(terminal, "desktop_keyring_locked", probe)
    (tmp_path / "hosts.yml").write_text(config, encoding="utf-8")
    env = {"GH_CONFIG_DIR": str(tmp_path), **overrides}
    if blocked:
        with pytest.raises(ci.KeyringLocked, match="Unlock the desktop keyring"):
            ci.require_auth(argv, env=env, cwd=tmp_path)
        assert asked == [2.0]
    else:
        ci.require_auth(argv, env=env, cwd=tmp_path)
        assert not asked


def test_timing_and_system_reads_stop_before_starting_gh(monkeypatch, tmp_path):
    probes = []

    def probe(*, timeout_s):
        probes.append(timeout_s)
        return True

    def no_command(*_args, **_kwargs):
        pytest.fail("gh touched the locked keyring")

    monkeypatch.setenv("GH_CONFIG_DIR", str(tmp_path))
    for name in ("GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN", "GITHUB_ENTERPRISE_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(terminal, "desktop_keyring_locked", probe)
    monkeypatch.setattr(proc, "run", no_command)
    timings = ci_times.read("proj-a", ["11", "12", "13"], cwd=tmp_path, slug="owner/repo")
    assert list(timings.unread) == ["11", "12", "13"]
    assert all("Unlock the desktop keyring" in reason for reason in timings.unread.values())
    assert probes == [2.0]
    with pytest.raises(ci.KeyringLocked, match="Unlock the desktop keyring"):
        system_check.read_systems(dataclasses.replace(whole_runs(), ids=ci.IDS),
                                  ["linux"], tip=TIP, cwd=tmp_path,
                                  values={"tip": TIP})
    assert probes == [2.0, 2.0]


def test_github_cli_uses_its_default_config_dir_from_the_command_env(monkeypatch, tmp_path):
    def no_probe(**_kwargs):
        pytest.fail("a token in the default config directory needs no keyring probe")

    monkeypatch.setattr(terminal, "desktop_keyring_locked", no_probe)
    config_dir = tmp_path / ".config" / "gh"
    config_dir.mkdir(parents=True)
    (config_dir / "hosts.yml").write_text("github.com: {oauth_token: file}", encoding="utf-8")
    ci.require_auth(["gh", "run", "list"], env={"HOME": str(tmp_path),
                                               "USERPROFILE": str(tmp_path)}, cwd=tmp_path)


def test_the_core_doctor_keeps_rounds_rows_when_gh_hangs(
        repo, write_config, monkeypatch, tmp_path, capsys):
    default_ci(write_config)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    hang, ready, release = (tmp_path / name for name in ("hang", "ready", "release"))
    console_script(bin_dir, "gh", textwrap.dedent(f"""\
        import os, sys, time
        from pathlib import Path
        assert sys.argv[1:3] == ["auth", "status"]
        if Path({str(hang)!r}).exists():
            ready = Path({str(ready)!r})
            staging = ready.with_suffix(".tmp")
            staging.write_text(str(os.getpid()), encoding="utf-8")
            staging.replace(ready)
            until = time.monotonic() + 50
            while not Path({str(release)!r}).exists() and time.monotonic() < until:
                time.sleep(0.01)
        """))
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setattr(lander, "queue_repos", lambda: ["proj-a"])
    lane = Row("rounds", "lane test", "ok", "the lane answered")
    monkeypatch.setattr(doctor, "_ask_lanes", lambda: [doctor._Asked(lane.name, lambda: lane)])
    real_index = doctor._index
    children = []

    def index_after_gh_starts(homes):
        wait_for(ready.exists, timeout=PROC_WAIT_S)
        child = proc.identity(int(ready.read_text(encoding="utf-8")))
        assert child is not None and proc.alive(child)
        children.append(child)
        return real_index(homes)

    def rows():
        capsys.readouterr()
        moxi_main(["doctor", "rounds", "--json"])
        return [one for one in json.loads(capsys.readouterr().out) if one["module"] == "rounds"]

    baseline = [one["name"] for one in rows()]
    assert {"ci proj-a", "queue proj-a", "check lock", "lane test", "leftovers"} <= set(baseline)
    baseline.remove("ci proj-a")
    hang.touch()
    monkeypatch.setattr(doctor, "_index", index_after_gh_starts)
    monkeypatch.setattr(doctor, "AUTH_TIMEOUT_S", PROC_WAIT_S * 2)
    monkeypatch.setattr(doctor, "LANES_DEADLINE_S", 0.0)
    try:
        *other, late = rows()
        assert [one["name"] for one in other] == baseline
        assert (late["name"], late["state"]) == ("ci", "warn")
        assert late["problem"] and "gh auth status" in late["fix_words"]
        assert late["fix_command"] == "moxi doctor rounds"
        [child] = children
        wait_for(lambda: not proc.alive(child), timeout=PROC_WAIT_S)
    finally:
        release.touch()
        for child in children:
            wait_for(lambda: not proc.alive(child), timeout=PROC_WAIT_S)


def test_the_doctor_names_a_repo_that_meets_the_gate_on_ci_alone(repo, write_config,
                                                                 monkeypatch, tmp_path):
    default_ci(write_config)
    gh_on_path(tmp_path, monkeypatch, 0)
    [alone] = ci_rows()

    default_ci(write_config, '{ command = "make quick" }')
    [with_local] = ci_rows()

    assert alone.state == "ok" and "on CI alone" in alone.detail
    assert with_local.state == "ok" and "on CI alone" not in with_local.detail


@pytest.mark.parametrize("gh", ["missing", "logged out"])
def test_the_doctor_names_a_repo_on_ci_alone_in_a_row_that_warns(
        repo, write_config, monkeypatch, tmp_path, gh):
    if gh == "missing":
        monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    else:
        gh_on_path(tmp_path, monkeypatch, 1)
    default_ci(write_config)
    [alone] = ci_rows()

    default_ci(write_config, '{ command = "make quick" }')
    [with_local] = ci_rows()

    assert alone.state == "warn" and "on CI alone" in alone.detail
    assert with_local.state == "warn" and "on CI alone" not in with_local.detail
    if gh == "missing":
        problem = "Moxi cannot read CI because it cannot find a command it needs"
        command = None
    else:
        problem = "Moxi could not verify your GitHub CLI login to read CI"
        command = "gh auth login"
    assert (alone.problem, alone.fix_command) == (problem, command)
    assert (with_local.problem, with_local.fix_command) == (problem, command)


def test_the_doctor_asks_gh_with_no_git_variable_of_the_caller(repo, write_config,
                                                               monkeypatch, tmp_path):
    default_ci(write_config)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    console_script(bin_dir, "gh",
                   "import os\nraise SystemExit(1 if os.environ.get('GIT_DIR') else 0)\n")
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("GIT_DIR", str(tmp_path / "elsewhere"))

    [row] = ci_rows()

    assert row.state == "ok"


@pytest.mark.parametrize(("said", "is_server"), [
    ("HTTP 502: Server Error (https://ci.example/runs/7/jobs)", True),
    ("gh: HTTP 503 Service Unavailable", True),
    ("error: 504 Gateway Timeout", True),
    ("Bad Gateway", True),
    ("HTTP 404: Not Found (https://ci.example/runs/7)", False),
    ("check your internet connection or the host's status page", False),
    ("exit code 502 from a script", False),
])
def test_a_failed_read_is_a_server_error_where_its_command_said_one(said, is_server):
    argv = [PY, "-c", f"import sys; sys.stderr.write({said!r} + '\\nmore after it\\n'); "
            "sys.exit(1)"]
    with pytest.raises(ci.ReadFailed) as caught:
        ci.read_runs(ci.Declared(workflows=(ci.Workflow(FLOW),), local=None,
                                 local_timeout_s=None, remote=None, status=tuple(argv),
                                 ids=tuple(argv), jobs=tuple(argv), status_timeout_s=30),
                     values={"tip": TIP}, cwd=None, is_candidate=False)
    assert caught.value.is_server_error is is_server
    assert caught.value.why == "exited 1: more after it"
