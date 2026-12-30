"""`queue replace`: a queued job given a new brief or argv and new settings in its own
row, its place, urgency, rank, runs, state and waiters kept; its refusals, which write
nothing; its event; and the runs the tick launches from it afterwards."""

from __future__ import annotations

import json
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from moxi import exit as codes
from test_round_step import Rounds, row_for
from test_tick import Launcher, Usage, end_row, held_lock, run_tick, write_rotation

from moxi_launcher import (cli, counting, forkbase, presets, queue, queue_store, round_step,
                           store, tick)

PRESETS = """\
[project.plain]
harness = "claude"

[rotation.claude]
harness = "claude"
accepts = ["build", "check"]

[rotation.codex]
harness = "codex"
accepts = ["build", "check"]
"""


@pytest.fixture(autouse=True)
def quiet(monkeypatch):
    """comms is not installed; the queue's switch is on for the tick tests."""
    monkeypatch.setattr(queue, "_comms_installed", lambda comms: False)
    monkeypatch.setattr(tick, "_settings", lambda: {"queue.enabled": True})
    monkeypatch.setattr(tick, "claude_stable_prefix_supported", lambda: True)


@pytest.fixture(autouse=True)
def entries():
    write_presets()


@pytest.fixture
def brief(tmp_path):
    path = tmp_path / "job.md"
    path.write_text("Do the work.\n")
    return path


@pytest.fixture
def new_brief(tmp_path):
    path = tmp_path / "new.md"
    path.write_text("Do the other work.\n")
    return path


def write_presets(text: str = PRESETS) -> None:
    file = presets.path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text)


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def rounds_brief(tmp_path: Path, name: str, *, round_name: str = "moxi/site",
                 stage: str = "B2", role: str = "fix") -> Path:
    """A brief with rounds' fixed line."""
    return write(tmp_path / f"{name}.md",
                 f"Brief for round {round_name}, stage {stage}, role {role}; lead "
                 f"site-lead; round folder {tmp_path / 'round'}.\n\nDo {name}.\n")


def run(*argv: str) -> int:
    return cli.main(["queue", *argv])


def added(capsys, *argv: str) -> dict:
    assert run("add", "--json", *argv) == codes.OK, capsys.readouterr().err
    return json.loads(capsys.readouterr().out)["job"]


def replaced(capsys, *argv: str) -> dict:
    code = run("replace", "--json", *argv)
    seen = capsys.readouterr()
    assert code == codes.OK, seen.err
    return json.loads(seen.out)


def changed(data: dict) -> list[str]:
    """The settings a replace's JSON says it changed."""
    return data["changed"]


def find(job_id: str) -> queue_store.Job:
    conn = store.connect()
    try:
        return queue_store.find(conn, job_id)
    finally:
        conn.close()


def events(job_id: str) -> list[queue_store.QueueEvent]:
    conn = store.connect()
    try:
        return queue_store.events(conn, queue_store.find(conn, job_id).seq)
    finally:
        conn.close()


def change(job_id: str, **changes) -> queue_store.Job:
    """Write `changes` to a job's row, settings merged over its own."""
    conn = store.connect()
    try:
        job = queue_store.find(conn, job_id)
        if "settings" in changes:
            changes["settings"] = {**job.settings, **changes["settings"]}
        return queue_store.update(conn, job.seq, **changes)
    finally:
        conn.close()


def snapshot(job_id: str) -> tuple[dict, list[dict], int]:
    """A job's row, its events and how many jobs the store holds."""
    conn = store.connect()
    try:
        job = queue_store.find(conn, job_id)
        found = (job.as_json() if job else None,
                 [e.as_json() for e in queue_store.events(conn, job.seq)] if job else [],
                 len(queue_store.jobs(conn)))
    finally:
        conn.close()
    return found


def refused(capsys, job_id: str, *argv: str, code: str,
            exit_code: int = codes.REFUSED) -> str:
    """`queue replace` refused with `code` and `exit_code`, the job, its events and the
    store as they were."""
    before = snapshot(job_id)
    assert cli.main(["queue", "replace", *argv]) == exit_code
    err = capsys.readouterr().err
    assert f"[{code}]" in err, err
    assert snapshot(job_id) == before
    return err


def listing(capsys) -> str:
    assert run("list") == codes.OK
    out = capsys.readouterr().out
    return out.split("waiting:\n", 1)[1].split("\nended:", 1)[0]


def five_and_a_waiter(brief, capsys) -> None:
    """j1 to j5 waiting, j2 urgent and j4 moved first, and w waiting after j3."""
    for job_id in ("j1", "j2", "j3", "j4", "j5"):
        added(capsys, "--brief-file", str(brief), "--id", job_id,
              *(("--urgent",) if job_id == "j2" else ()))
    added(capsys, "--brief-file", str(brief), "--id", "w", "--after", "j3")
    assert run("first", "j4") == codes.OK
    capsys.readouterr()


KEPT_COLUMNS = ("seq", "job_id", "chain", "state", "created_at", "runs", "request_id",
                "place", "actor", "entry")


def kept(job: queue_store.Job) -> dict:
    return {**{name: job.as_json()[name] for name in KEPT_COLUMNS},
            "first_rank": job.first_rank, "urgent": job.urgent,
            "held_from": job.settings.get("held_from")}


# -- what is kept ------------------------------------------------------------------------


def test_replace_keeps_the_jobs_place_urgency_rank_and_waiters(brief, new_brief, capsys):
    five_and_a_waiter(brief, capsys)
    before_list = listing(capsys)
    was, waiter = find("j3"), find("w")
    data = replaced(capsys, "j3", "--brief-file", str(new_brief), "--notify", "lead",
                    "--wall-clock-s", "900", "--one-per", queue.ONE_PER[1], "--keep-open")
    now = find("j3")
    assert listing(capsys) == before_list
    assert kept(now) == kept(was)
    assert now.brief == "Do the other work.\n"
    assert (now.notify, now.settings["wall_clock_s"], now.settings["one_per"],
            now.settings["keep_open"]) == ("lead", 900, queue.ONE_PER[1], True)
    assert find("w").settings["after"] == waiter.settings["after"]
    assert find("w").settings["after"][0]["seq"] == was.seq
    assert (data["position"], data["waiting_after"]) == (4, ["w"])
    assert changed(data) == ["keep_open", "notify_given", "one_per", "wall_clock_s",
                             "notify"]


@pytest.mark.parametrize("job_id", ["j2", "j4"], ids=["urgent", "moved-first"])
def test_an_urgent_job_and_a_job_moved_first_keep_their_place(brief, new_brief, capsys,
                                                               job_id):
    five_and_a_waiter(brief, capsys)
    before_list, was = listing(capsys), find(job_id)
    data = replaced(capsys, job_id, "--brief-file", str(new_brief), "--notify", "lead")
    assert listing(capsys) == before_list
    assert kept(find(job_id)) == kept(was)
    assert data["position"] == {"j2": 1, "j4": 2}[job_id]


def test_a_held_job_stays_held_and_goes_back_on_release(brief, new_brief, capsys):
    five_and_a_waiter(brief, capsys)
    before_list = listing(capsys)
    assert run("hold", "j3") == codes.OK
    capsys.readouterr()
    was = find("j3")
    assert run("replace", "j3", "--brief-file", str(new_brief)) == codes.OK
    assert capsys.readouterr().out == (
        "replaced j3: held, no place, chain j3, 1 job(s) waiting after it\n")
    assert kept(find("j3")) == kept(was)
    assert (find("j3").state, find("j3").reason) == ("held", "held by hand")
    assert run("release", "j3") == codes.OK
    capsys.readouterr()
    assert listing(capsys) == before_list
    assert find("j3").state == "waiting"


def test_a_continuing_job_stays_continuing_in_its_place(brief, new_brief, capsys):
    five_and_a_waiter(brief, capsys)
    change("j1", state="continuing")
    change("j5", state="continuing")
    before_list, was = listing(capsys), find("j5")
    data = replaced(capsys, "j5", "--brief-file", str(new_brief))
    assert listing(capsys) == before_list
    assert kept(find("j5")) == kept(was)
    assert (find("j5").state, data["position"]) == ("continuing", 2)


# -- each setting --------------------------------------------------------------------------


def _dir(tmp_path: Path, name: str) -> str:
    made = tmp_path / name
    made.mkdir(exist_ok=True)
    return str(made)


#: For each settings flag: the words given, the settings keys and columns that change.
SAMPLES = {
    "--harness": (lambda t: ["claude,codex"], {"harness"}, {"harness": "claude,codex"}),
    "--model": (lambda t: ["sonnet"], {"model"}, {}),
    "--effort": (lambda t: ["high"], {"effort"}, {}),
    "--cwd": (lambda t: [_dir(t, "there")], {"cwd"}, {"cwd": "there"}),
    "--add-dir": (lambda t: [_dir(t, "more")], {"add_dir"}, {}),
    "--target": (lambda t: ["slot"], {"target"}, {}),
    "--work": (lambda t: ["check"], set(), {"work": "check"}),
    "--after": (lambda t: ["other"], {"after"}, {}),
    "--pre-merge": (lambda t: ["main"], {"pre_merge"}, {}),
    "--one-per": (lambda t: [queue.ONE_PER[1]], {"one_per"}, {}),
    "--notify": (lambda t: ["lead"], {queue.NOTIFY_GIVEN}, {"notify": "lead"}),
    "--notify-on": (lambda t: ["failed"], {"notify_on"}, {}),
    "--preset": (lambda t: ["project.plain"], {"preset"}, {}),
    "--run-limit-s": (lambda t: ["600"], {"run_limit_s"}, {}),
    "--run-limit-calls": (lambda t: ["50"], {"run_limit_calls"}, {}),
    "--max-budget-usd": (lambda t: ["2.5"], {"max_budget_usd"}, {}),
    "--hand-in-root": (lambda t: [_dir(t, "notes")], {"hand_in_root"}, {}),
    "--stop-at-commit": (lambda t: [], {"stop_at_commit"}, {}),
    "--keep-open": (lambda t: [], {"keep_open"}, {}),
    "--wall-clock-s": (lambda t: ["900"], {"wall_clock_s"}, {}),
    "--counts-for": (lambda t: ["p/r:B1"], {round_step.COUNTS_FOR}, {}),
    "--no-reuse": (lambda t: [], {"reuse"}, {}),
    "--watcher": (lambda t: [], {counting.WATCHER}, {}),
    "--base": (lambda t: [str(write(t / "base.md", "Read the repository first.\n"))],
               {forkbase.BASE_BRIEF_FILE}, {}),
}
COLUMNS = ("harness", "work", "notify", "cwd")


@pytest.mark.parametrize("flag", [one.flag for one in cli.setting_flags()])
def test_each_settings_flag_alone_changes_its_setting_and_nothing_else(
        flag, tmp_path, capsys):
    words, keys, columns = SAMPLES[flag]
    command = flag == "--watcher"
    # a job a rounds line ties takes no --counts-for
    build = (write(tmp_path / "plain.md", "Do the work.\n") if flag == "--counts-for"
             else rounds_brief(tmp_path, "build", role="build"))
    if command:
        added(capsys, "--command", "--id", "j", "--", "echo", "hi")
    else:
        added(capsys, "--brief-file", str(build), "--id", "j", "--harness", "claude")
    change("j", settings={"level": "high", "requeue_at": "2026-12-22T00:00:00Z"})
    was = find("j")
    given = [flag, *words(tmp_path)]
    if command:
        data = replaced(capsys, "j", *given, "--command", "--", "echo", "there")
    else:
        data = replaced(capsys, "j", "--brief-file", str(build), *given)
    now = find("j")
    differ = {k for k in {*was.settings, *now.settings}
              if was.settings.get(k) != now.settings.get(k)}
    assert differ == keys | ({"argv"} if command else set())
    moved = {c: getattr(now, c) for c in COLUMNS if getattr(now, c) != getattr(was, c)}
    if "cwd" in moved:
        moved["cwd"] = Path(moved["cwd"]).name
    assert moved == columns
    assert kept(now) == kept(was)
    assert (now.settings["level"], now.settings["requeue_at"]) == (
        "high", "2026-12-22T00:00:00Z")
    assert set(changed(data)) == differ | set(columns)


def test_a_replace_with_no_settings_flag_keeps_every_setting(brief, new_brief, tmp_path,
                                                             capsys):
    added(capsys, "--brief-file", str(brief), "--id", "j", "--harness", "claude",
          "--model", "opus", "--cwd", _dir(tmp_path, "w"), "--after", "x",
          "--keep-open", "--no-reuse", "--notify", "lead")
    change("j", settings={"level": "low", "requeue_at": "2026-12-23T00:00:00Z",
                          "rank": 3})
    was = find("j")
    data = replaced(capsys, "j", "--brief-file", str(new_brief))
    now = find("j")
    assert now.settings == was.settings
    assert [getattr(now, c) for c in COLUMNS] == [getattr(was, c) for c in COLUMNS]
    assert changed(data) == []


def test_base_and_no_reuse_drop_each_other(brief, new_brief, tmp_path, capsys):
    base = write(tmp_path / "base.md", "Read the repository first.\n")
    added(capsys, "--brief-file", str(brief), "--id", "j", "--no-reuse")
    replaced(capsys, "j", "--brief-file", str(new_brief), "--base", str(base))
    assert "reuse" not in find("j").settings
    assert find("j").settings[forkbase.BASE_BRIEF_FILE] == str(base)
    replaced(capsys, "j", "--brief-file", str(new_brief), "--no-reuse")
    assert find("j").settings["reuse"] is False
    assert forkbase.BASE_BRIEF_FILE not in find("j").settings


# -- refusals ------------------------------------------------------------------------------


@pytest.mark.parametrize("state", ["launching", "running"])
def test_a_job_whose_run_is_going_is_refused(brief, new_brief, capsys, state):
    added(capsys, "--brief-file", str(brief), "--id", "j")
    change("j", state=state)
    err = refused(capsys, "j", "j", "--brief-file", str(new_brief), code="job-running")
    assert "queue remove --end j" in err


def test_an_ended_job_and_an_unknown_one_are_refused(brief, new_brief, capsys):
    added(capsys, "--brief-file", str(brief), "--id", "j")
    change("j", state="done")
    err = refused(capsys, "j", "j", "--brief-file", str(new_brief), code="job-ended")
    assert "queue add --again j" in err
    err = refused(capsys, "j", "nobody", "--brief-file", str(new_brief), code="no-job")
    assert "no queued job has the id nobody" in err


def test_the_wrong_kind_of_new_brief_is_refused(brief, new_brief, capsys):
    added(capsys, "--brief-file", str(brief), "--id", "j")
    added(capsys, "--command", "--id", "c", "--", "echo", "hi")
    refused(capsys, "c", "c", "--brief-file", str(new_brief), code="replace-kind",
            exit_code=codes.USAGE)
    refused(capsys, "j", "j", "--command", "--", "echo", "hi", code="replace-kind",
            exit_code=codes.USAGE)
    change("j", settings={"base": {"id": 1, "entry": "claude"}})
    err = refused(capsys, "j", "j", "--brief-file", str(new_brief), code="replace-kind",
                  exit_code=codes.USAGE)
    assert "builds a fork base" in err


@pytest.fixture
def worktree(tmp_path):
    path = tmp_path / "worktree"
    path.mkdir()
    return path


@pytest.fixture
def rounds(monkeypatch, worktree):
    found = Rounds(worktree)
    monkeypatch.setattr(round_step, "rounds_api", lambda: found)
    return found


def step_job(capsys, brief, *argv: str) -> None:
    added(capsys, "--brief-file", str(brief), "--id", "s", "--round", "p/r", "--stage",
          "B2", "--step", "build", "--harness", "claude", *argv)


@pytest.mark.parametrize(("flag", "value"), [("--round", "p/x"), ("--stage", "B3"),
                                             ("--step", "check")])
def test_a_round_flag_that_names_another_build_is_refused(rounds, brief, new_brief,
                                                          capsys, flag, value):
    step_job(capsys, brief)
    added(capsys, "--brief-file", str(brief), "--id", "plain")
    refused(capsys, "s", "s", "--brief-file", str(new_brief), flag, value,
            code="replace-tie")
    err = refused(capsys, "plain", "plain", "--brief-file", str(new_brief), flag, value,
                  code="replace-tie")
    assert "tied to no round step" in err


def test_round_flags_equal_to_the_jobs_own_change_nothing(rounds, brief, new_brief,
                                                          capsys):
    step_job(capsys, brief)
    was = find("s")
    data = replaced(capsys, "s", "--brief-file", str(new_brief), "--round", "p/r",
                    "--stage", "B2", "--step", "build")
    assert find("s").settings == was.settings and changed(data) == []
    assert rounds.asked == [("p/r", "build", "B2")]


def test_a_new_brief_that_names_another_build_is_refused(rounds, brief, tmp_path, capsys):
    step_job(capsys, brief)
    other = rounds_brief(tmp_path, "other", round_name="p/r", stage="B3", role="build")
    err = refused(capsys, "s", "s", "--brief-file", str(other), code="replace-tie")
    assert "p/r B2 step build" in err
    added(capsys, "--brief-file", str(rounds_brief(tmp_path, "fix-b2")), "--id", "f")
    other = rounds_brief(tmp_path, "fix-b3", stage="B3")
    err = refused(capsys, "f", "f", "--brief-file", str(other), code="replace-tie")
    assert "moxi/site B2" in err


def test_a_round_steps_job_takes_no_cwd_and_its_kept_tier_is_judged(
        rounds, brief, new_brief, tmp_path, capsys):
    rounds.models = {"claude": "opus"}
    step_job(capsys, brief)
    refused(capsys, "s", "s", "--brief-file", str(new_brief), "--cwd", str(tmp_path),
            code="round-cwd", exit_code=codes.USAGE)
    err = refused(capsys, "s", "s", "--brief-file", str(new_brief), "--harness", "codex",
                  code="no-tier-model")
    assert "tier second of p/r has no model for codex" in err
    assert rounds.asked == [("p/r", "build", "B2")]


@pytest.mark.parametrize("words", [
    ("--id", "k"), ("--again", "x"), ("--handoff-of", "x"), ("--chain", "c"),
    ("--declaration", "d"), ("--urgent",), ("--level", "high"), ("--rank", "2")])
def test_the_flags_replace_takes_not_are_refused_naming_what_does_it(
        brief, new_brief, capsys, words):
    added(capsys, "--brief-file", str(brief), "--id", "j")
    err = refused(capsys, "j", "j", "--brief-file", str(new_brief), *words,
                  code=f"replace-takes-no-{words[0][2:]}", exit_code=codes.USAGE)
    hint = err.split("hint: ", 1)[1]
    expected = {"--id": "--id", "--again": "queue add --again",
                "--handoff-of": "queue add --handoff-of", "--chain": "--chain",
                "--declaration": "declares each run", "--urgent": "queue first JOB",
                "--level": "moxi rounds mark ROUND B<n> --level LEVEL --reason TEXT",
                "--rank": "moxi rounds mark ROUND B<n> --rank N --reason TEXT"}[words[0]]
    assert expected in hint
    if words[0] in ("--level", "--rank"):
        assert "this install lacks" not in hint
        assert "in a rounds that offers it (an older one lacks it)" in hint
        again = "--level LEVEL" if words[0] == "--level" else "--level LEVEL --rank N"
        assert (f"a job tied to no build takes its {words[0][2:]} at add: moxi launcher "
                f"queue remove JOB, then add it again with {again}") in hint


def test_an_after_that_names_the_job_itself_is_refused(brief, new_brief, capsys):
    added(capsys, "--brief-file", str(brief), "--id", "Job-1")
    err = refused(capsys, "Job-1", "Job-1", "--brief-file", str(new_brief), "--after",
                  "job-1", code="after-its-own")
    assert "--after job-1 names job Job-1 itself" in err


@pytest.mark.parametrize("ring", [["k"], ["k", "l", "m"]], ids=["one", "three"])
def test_an_after_that_leads_back_round_is_refused(brief, new_brief, capsys, ring):
    added(capsys, "--brief-file", str(brief), "--id", "j")
    before = "j"
    for job_id in ring:
        added(capsys, "--brief-file", str(brief), "--id", job_id, "--after", before)
        before = job_id
    err = refused(capsys, "j", "j", "--brief-file", str(new_brief), "--after", ring[-1],
                  code="after-cycle")
    way = " -> ".join(["j", *reversed(ring), "j"])
    assert way in err


def test_an_after_cycle_through_a_binding_not_yet_bound_is_refused(brief, new_brief,
                                                                   capsys):
    added(capsys, "--brief-file", str(brief), "--id", "k", "--after", "j")
    assert find("k").settings["after"] == [{"id": "j", "seq": None, "end": None}]
    added(capsys, "--brief-file", str(brief), "--id", "j")
    err = refused(capsys, "j", "j", "--brief-file", str(new_brief), "--after", "k",
                  code="after-cycle")
    assert "j -> k -> j" in err


def test_a_wait_that_goes_round_among_other_jobs_does_not_hang_the_check(
        brief, new_brief, capsys):
    added(capsys, "--brief-file", str(brief), "--id", "a")
    added(capsys, "--brief-file", str(brief), "--id", "b", "--after", "a")
    change("a", settings={"after": [{"id": "b", "seq": find("b").seq, "end": None}]})
    added(capsys, "--brief-file", str(brief), "--id", "j")
    replaced(capsys, "j", "--brief-file", str(new_brief), "--after", "a")
    assert find("j").settings["after"][0]["seq"] == find("a").seq


@pytest.mark.parametrize(("words", "code", "exit_code"), [
    (("--work", "nobody-takes"), "no-entry-accepts", codes.REFUSED),
    (("--wall-clock-s", "600", "--run-limit-s", "3600"), "wall-clock-under-run-limit",
     codes.USAGE),
    (("--one-per", "lane"), "bad-value", codes.USAGE),
    (("--harness", "nosuch"), "bad-value", codes.USAGE),
    (("--model", "opus"), "needs-one-harness", codes.USAGE),
    (("--cwd", "no-such-folder"), "no-cwd", codes.REFUSED),
    (("--hand-in-root", "."), "not-a-build-job", codes.REFUSED),
], ids=["no-entry-accepts", "wall-clock", "one-per", "harness", "model", "cwd",
        "build-row"])
def test_a_setting_add_refuses_is_refused_with_adds_code(brief, new_brief, capsys,
                                                         words, code, exit_code):
    added(capsys, "--brief-file", str(brief), "--id", "j")
    refused(capsys, "j", "j", "--brief-file", str(new_brief), *words, code=code,
            exit_code=exit_code)


def test_no_brief_no_argv_and_a_brief_past_the_cap_are_refused(brief, tmp_path, capsys):
    added(capsys, "--brief-file", str(brief), "--id", "j")
    added(capsys, "--command", "--id", "c", "--", "echo", "hi")
    refused(capsys, "j", "j", "--notify", "lead", code="no-brief", exit_code=codes.USAGE)
    refused(capsys, "c", "c", "--command", code="no-argv", exit_code=codes.USAGE)
    refused(capsys, "c", "c", "--command", "--", "echo", "", code="no-argv",
            exit_code=codes.USAGE)
    big = write(tmp_path / "big.md", "x" * (store.CAP + 1))
    refused(capsys, "j", "j", "--brief-file", str(big), code="too-large")


def test_a_second_fix_job_of_a_build_is_refused(tmp_path, capsys):
    added(capsys, "--brief-file", str(rounds_brief(tmp_path, "fix-one")), "--id", "f")
    added(capsys, "--brief-file", str(write(tmp_path / "plain.md", "Plain work.\n")),
          "--id", "j")
    err = refused(capsys, "j", "j", "--brief-file", str(rounds_brief(tmp_path, "fix-two")),
                  code="fixer-in-queue")
    assert "moxi/site B2 already has a fix job not yet ended: f (waiting)" in err
    data = replaced(capsys, "f", "--brief-file", str(rounds_brief(tmp_path, "fix-three")))
    assert data["job"]["brief"].endswith("Do fix-three.\n")


# -- a command job, and the words around JOB ---------------------------------------------


def test_a_command_jobs_new_argv_arrives_untouched_and_its_settings_stay(tmp_path, capsys):
    work_dir = _dir(tmp_path, "c-dir")
    added(capsys, "--command", "--watcher", "--id", "c", "--cwd", work_dir,
          "--wall-clock-s", "600", "--", "echo", "hi")
    added(capsys, "--command", "--id", "w", "--after", "c", "--", "echo", "after")
    was = find("c")
    argv = ["prog", "--json", "--brief-file", "f", "--", "--urgent", "x"]
    data = replaced(capsys, "c", "--command", "--", *argv)
    now = find("c")
    assert now.command == argv
    assert (now.cwd, now.settings["cwd"], now.settings[counting.WATCHER],
            now.settings["wall_clock_s"]) == (work_dir, work_dir, True, 600)
    assert {k for k in now.settings if now.settings[k] != was.settings.get(k)} == {"argv"}
    assert data["waiting_after"] == ["w"] and changed(data) == ["argv"]
    assert events("c")[-1].detail["brief_was"] == "echo hi"


@pytest.mark.parametrize("order", ["before", "after"])
def test_flags_go_before_and_after_job(brief, new_brief, capsys, order):
    added(capsys, "--brief-file", str(brief), "--id", "j")
    added(capsys, "--command", "--id", "c", "--", "echo", "hi")
    if order == "before":
        agent = ["--notify", "lead", "--brief-file", str(new_brief), "j"]
        command = ["--wall-clock-s", "700", "--command", "c", "--", "echo", "new"]
    else:
        agent = ["j", "--brief-file", str(new_brief), "--notify", "lead"]
        command = ["c", "--command", "--wall-clock-s", "700", "--", "echo", "new"]
    assert run("replace", *agent) == codes.OK
    assert run("replace", *command) == codes.OK
    capsys.readouterr()
    assert (find("j").notify, find("j").brief) == ("lead", "Do the other work.\n")
    assert (find("c").command, find("c").settings["wall_clock_s"]) == (["echo", "new"], 700)


# -- the event, the output and the warnings ------------------------------------------------


def test_the_replaced_event_is_shown_and_no_one_is_told(brief, new_brief, capsys,
                                                        monkeypatch):
    def no_tell(*args, **kwargs):
        raise AssertionError("a replace tells no one")

    monkeypatch.setattr(tick, "tell_notices", no_tell)
    added(capsys, "--brief-file", str(brief), "--id", "j", "--notify", "lead")
    replaced(capsys, "j", "--brief-file", str(new_brief), "--effort", "high", "--fresh")
    [event] = [e for e in events("j") if e.kind == "replaced"]
    assert event.detail == {"by": event.detail["by"], "brief_was": "Do the work.",
                            "settings_changed": ["effort", queue.FRESH], "fresh": True}
    assert event.detail["by"]
    assert not [e for e in events("j") if e.kind == "notice"]
    line = queue_store.event_line(event)
    assert run("show", "j") == codes.OK
    assert "    " + line in capsys.readouterr().out.splitlines()
    assert cli.main(["log", "--table", "queue"]) == codes.OK
    out = capsys.readouterr().out
    assert any(row.endswith(line.split("  ", 1)[1]) for row in out.splitlines()), out
    assert "j  replaced  by " in line and "brief_was Do the work." in line


def test_the_printed_line_and_the_json(brief, new_brief, capsys):
    added(capsys, "--brief-file", str(brief), "--id", "a")
    added(capsys, "--brief-file", str(brief), "--id", "j", "--chain", "ch")
    added(capsys, "--brief-file", str(brief), "--id", "w1", "--after", "j")
    added(capsys, "--brief-file", str(brief), "--id", "w2", "--after", "j")
    assert run("replace", "j", "--brief-file", str(new_brief)) == codes.OK
    assert capsys.readouterr().out == (
        "replaced j: kept place 2, chain ch, 2 job(s) waiting after it\n")
    data = replaced(capsys, "j", "--brief-file", str(new_brief), "--notify", "x")
    assert set(data) == {"outcome", "job", "position", "waiting_after", "changed",
                         "warnings"}
    assert (data["outcome"], data["position"], data["waiting_after"], changed(data),
            data["warnings"]) == ("replaced", 2, ["w1", "w2"], ["notify_given", "notify"], [])
    assert data["job"]["job_id"] == "j" and data["job"]["notify"] == "x"
    assert run("hold", "j") == codes.OK
    capsys.readouterr()
    data = replaced(capsys, "j", "--brief-file", str(new_brief))
    assert (data["position"], data["job"]["state"]) == (None, "held")


def test_each_warning_is_printed_and_listed(brief, tmp_path, capsys):
    added(capsys, "--brief-file", str(rounds_brief(tmp_path, "b", role="build")),
          "--id", "j")
    change("j", runs=[{"n": 1, "end": {"outcome": "left"}}], state="continuing")
    plain = write(tmp_path / "plain.md", "Plain work.\n")
    assert run("replace", "j", "--brief-file", str(plain), "--pre-merge", "main") \
        == codes.OK
    out = capsys.readouterr().out.splitlines()
    assert out[1:] == [
        "warning: the new brief has no rounds line: j is no longer read as a job of "
        "moxi/site B2",
        "warning: --pre-merge is kept, but refs are merged only before a job's first "
        "run, and j has run"]
    assert find("j").settings["pre_merge"] == ["main"]
    write_presets(PRESETS.replace("accepts", "in_rotation = false\naccepts"))
    data = replaced(capsys, "j", "--brief-file", str(plain), "--harness", "codex,claude",
                    "--effort", "max")
    assert [w["code"] for w in data["warnings"]] == ["harness-setting-skip",
                                                     "only-out-of-rotation"]


# -- the store write and the lock --------------------------------------------------------


@pytest.fixture
def short_wait(monkeypatch):
    monkeypatch.setattr(tick, "SETTLE_WAIT_S", 0.3)


def test_while_another_process_holds_the_lock_replace_is_busy(brief, new_brief, capsys,
                                                              short_wait):
    added(capsys, "--brief-file", str(brief), "--id", "j")
    before = snapshot("j")
    with held_lock():
        assert run("replace", "j", "--brief-file", str(new_brief)) == codes.TEMPFAIL
    err = capsys.readouterr().err
    assert "[busy]" in err and "left as it was" in err
    assert snapshot("j") == before


def test_a_job_launched_while_replace_waits_for_the_lock_is_refused(
        brief, new_brief, capsys, monkeypatch):
    monkeypatch.setattr(tick, "SETTLE_WAIT_S", 30.0)
    added(capsys, "--brief-file", str(brief), "--id", "j")
    found: dict = {}

    def replace() -> None:
        try:
            queue.replace("j", queue.Asked(brief_file=str(new_brief)))
        except queue.QueueRefused as exc:
            found["code"] = exc.code

    holder = subprocess.Popen(
        [sys.executable, "-c", "import sys; from moxi import files\n"
         "with files.lock(sys.argv[1], timeout_s=0):\n"
         "    print('held', flush=True); sys.stdin.read()", str(tick.lock_path())],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        assert holder.stdout.readline().strip() == "held"
        waiting = threading.Thread(target=replace)
        waiting.start()
        time.sleep(0.2)
        change("j", state="launching", request_id="rid-1")
    finally:
        holder.stdin.close()
        holder.wait(timeout=30)
    waiting.join(timeout=60)
    assert found == {"code": "job-running"}
    assert find("j").brief == "Do the work.\n"


def hooked(monkeypatch, act) -> None:
    """Run `act` between replace's checks and its store write."""
    real = queue_store.replace

    def write_after(*args, **kwargs):
        act()
        return real(*args, **kwargs)

    monkeypatch.setattr(queue_store, "replace", write_after)


def test_a_rank_given_between_the_checks_and_the_write_is_kept(brief, new_brief, capsys,
                                                               monkeypatch):
    added(capsys, "--brief-file", str(brief), "--id", "a")
    added(capsys, "--brief-file", str(brief), "--id", "j")
    hooked(monkeypatch, lambda: queue.move_first(["j"]))
    data = replaced(capsys, "j", "--brief-file", str(new_brief), "--notify", "lead")
    assert find("j").first_rank is not None and find("j").notify == "lead"
    assert data["position"] == 1


def test_a_hold_between_the_checks_and_the_write_leaves_the_row_unwritten(
        brief, new_brief, capsys, monkeypatch):
    added(capsys, "--brief-file", str(brief), "--id", "j")
    hooked(monkeypatch, lambda: queue.hold("j", teller=None))
    assert run("replace", "j", "--brief-file", str(new_brief)) == codes.TEMPFAIL
    assert "[busy]" in capsys.readouterr().err
    assert (find("j").state, find("j").brief) == ("held", "Do the work.\n")
    assert not [e for e in events("j") if e.kind == "replaced"]


@pytest.mark.parametrize("verb, state", [("hold", "held"), ("release", "waiting")])
def test_a_replace_between_a_holds_or_releases_read_and_its_write_is_kept(
        brief, new_brief, capsys, monkeypatch, verb, state):
    added(capsys, "--brief-file", str(brief), "--id", "j", "--effort", "low")
    if verb == "release":
        queue.hold("j", teller=None)
    real = queue_store.update

    def update_after_a_replace(*args, **kwargs):
        monkeypatch.setattr(queue_store, "update", real)
        queue.replace("j", queue.Asked(brief_file=str(new_brief), effort="high"))
        return real(*args, **kwargs)

    monkeypatch.setattr(queue_store, "update", update_after_a_replace)
    queue.hold("j", teller=None) if verb == "hold" else queue.release("j")
    job = find("j")
    assert (job.state, job.brief) == (state, "Do the other work.\n")
    assert job.settings["effort"] == "high"
    assert ("held_from" in job.settings) is (verb == "hold")


def test_a_fix_job_added_between_the_checks_and_the_write_refuses_it(
        brief, tmp_path, capsys, monkeypatch):
    added(capsys, "--brief-file", str(brief), "--id", "j")
    other = rounds_brief(tmp_path, "fix-other")
    hooked(monkeypatch, lambda: queue.add(queue.Asked(brief_file=str(other), job_id="f")))
    assert run("replace", "j", "--brief-file", str(rounds_brief(tmp_path, "fix-mine"))) \
        == codes.REFUSED
    assert "[fixer-in-queue]" in capsys.readouterr().err
    assert find("j").brief == "Do the work.\n" and find("f").state == "waiting"


# -- the runs the tick launches afterwards --------------------------------------------------


def tick_add(tmp_path, capsys, *argv: str) -> queue_store.Job:
    write_rotation(("a1", "claude", 1))
    added(capsys, "--brief-file", str(write(tmp_path / "job.md", "Do the work.\n")),
          "--id", "j", "--cwd", _dir(tmp_path, "work"), *argv)
    return find("j")


def settled_continuing(usage, monkeypatch, *, handoff: bool = True) -> queue_store.Job:
    """Run j to its end with a `state: left` hand-off, settled with the switch off, so it
    waits continuing."""
    job = find("j")
    if handoff:
        write(tick.handoff_path(job, job.last_run), "state: left\n\nGo on.\n")
    end_row(job.request_id, 0)
    monkeypatch.setattr(tick, "_settings", lambda: {"queue.enabled": False})
    run_tick(usage)
    monkeypatch.setattr(tick, "_settings", lambda: {"queue.enabled": True})
    job = find("j")
    assert job.state == "continuing", job.reason
    # A run with a known commit, so that runs that hand off in a row are no loop.
    runs = [*job.runs[:-1], {**job.last_run, "commits": ["c"]}]
    return change("j", runs=runs)


def test_the_next_run_of_a_replaced_job_gets_the_new_brief_and_settings(
        tmp_path, new_brief, capsys):
    usage = Usage()
    tick_add(tmp_path, capsys)
    replaced(capsys, "j", "--brief-file", str(new_brief), "--effort", "high",
             "--harness", "claude")
    launcher = Launcher()
    run_tick(usage, launcher)
    [request] = launcher.requests
    assert request.typed["brief"] == "Do the other work.\n"
    assert request.typed["effort"] == "high" and "handoff" not in request.typed


def test_a_continuing_job_reads_its_last_hand_off_beside_the_new_brief(
        tmp_path, new_brief, capsys, monkeypatch):
    usage = Usage()
    tick_add(tmp_path, capsys)
    run_tick(usage)
    job = settled_continuing(usage, monkeypatch)
    replaced(capsys, "j", "--brief-file", str(new_brief))
    launcher = Launcher()
    run_tick(usage, launcher)
    [request] = launcher.requests
    assert request.typed["brief"] == "Do the other work.\n"
    assert request.typed["handoff"] == str(tick.handoff_path(job, job.runs[0]))


class NoRowOnce(Launcher):
    """The launcher's `launch` that, the first time, writes no launch row, as when the
    process making it died: the job is left `launching` with its row missing, and the
    next tick launches it again with its request id."""

    def __init__(self) -> None:
        super().__init__()
        self.skipped = False

    def __call__(self, request, *, env=None):
        if not self.skipped:
            self.skipped = True
            self.requests.append(request)
            raise KeyboardInterrupt
        return super().__call__(request, env=env)


def test_fresh_starts_the_next_run_from_the_brief_alone_and_the_one_after_reads_hand_offs(
        tmp_path, new_brief, capsys, monkeypatch):
    usage = Usage()
    tick_add(tmp_path, capsys)
    run_tick(usage)
    settled_continuing(usage, monkeypatch)
    replaced(capsys, "j", "--brief-file", str(new_brief), "--fresh")
    assert find("j").settings[queue.FRESH] == 1
    launcher = NoRowOnce()
    with pytest.raises(KeyboardInterrupt):
        run_tick(usage, launcher)
    assert find("j").state == "launching"
    run_tick(usage, launcher)
    first, again = launcher.requests
    assert first.request_id == again.request_id
    assert "handoff" not in first.typed and "handoff" not in again.typed
    assert find("j").state == "running" and len(find("j").runs) == 2
    job = settled_continuing(usage, monkeypatch)
    launcher = Launcher()
    run_tick(usage, launcher)
    [third] = launcher.requests
    assert third.typed["handoff"] == str(tick.handoff_path(job, job.runs[1]))
    job = settled_continuing(usage, monkeypatch)
    replaced(capsys, "j", "--brief-file", str(new_brief), "--fresh")
    replaced(capsys, "j", "--brief-file", str(new_brief))
    assert queue.FRESH not in find("j").settings
    launcher = Launcher()
    run_tick(usage, launcher)
    [fourth] = launcher.requests
    assert fourth.typed["handoff"] == str(tick.handoff_path(job, job.runs[2]))


@pytest.mark.parametrize("fresh", [True, False])
def test_fresh_leaves_out_the_hand_off_a_fix_job_took_over(tmp_path, capsys, fresh):
    usage = Usage()
    taken = write(tmp_path / "taken.md", "state: left\n\nThe old fixer's work.\n")
    tick_add(tmp_path, capsys)
    change("j", settings={queue.HANDOFF_OF: {"id": "old", "seq": 99,
                                             "handoff": str(taken)}})
    fix = rounds_brief(tmp_path, "fix")
    replaced(capsys, "j", "--brief-file", str(fix), *(("--fresh",) if fresh else ()))
    launcher = Launcher()
    run_tick(usage, launcher)
    [request] = launcher.requests
    assert request.typed.get("handoff") == (None if fresh else str(taken))


def test_a_fix_job_replaced_fresh_still_ends_at_the_session_cap(tmp_path, capsys):
    usage = Usage()
    tick_add(tmp_path, capsys)
    runs = [{"n": k, "request_id": f"old-{k}", "end": {"outcome": "left"},
             "commits": [f"c{k}"]} for k in range(1, tick.FIX_SESSIONS)]
    change("j", state="continuing", runs=runs)
    replaced(capsys, "j", "--brief-file", str(rounds_brief(tmp_path, "fix")), "--fresh")
    launcher = Launcher()
    run_tick(usage, launcher)
    [request] = launcher.requests
    assert "handoff" not in request.typed
    job = find("j")
    assert len(job.runs) == tick.FIX_SESSIONS
    write(tick.handoff_path(job, job.last_run), "state: left\n\nMore to do.\n")
    end_row(job.request_id, 0)
    run_tick(usage)
    job = find("j")
    assert (job.state, job.reason, len(job.runs)) == (
        "failed", "session-cap", tick.FIX_SESSIONS)


def test_a_pulled_job_replaced_is_neither_queued_again_nor_removed(
        rounds, brief, new_brief, capsys, monkeypatch):
    write_rotation(("c1", "claude", 1))
    monkeypatch.setattr(tick, "_settings", lambda: {"queue.enabled": False})
    rounds.rows = [row_for(brief, harness="claude")]
    tick.tick(room_api=Usage(), launch=Launcher(), rounds_api=rounds)
    [job] = [j for j in _all_jobs() if j.settings.get(queue.PULLED)]
    replaced(capsys, job.job_id, "--brief-file", str(new_brief))
    for _ in range(2):
        tick.tick(room_api=Usage(), launch=Launcher(), rounds_api=rounds)
    assert [(j.job_id, j.state) for j in _all_jobs()] == [(job.job_id, "waiting")]
    assert find(job.job_id).settings[queue.PULLED] == job.settings[queue.PULLED]
    assert find(job.job_id).brief == "Do the other work.\n"


def _all_jobs() -> list[queue_store.Job]:
    conn = store.connect()
    try:
        return queue_store.jobs(conn)
    finally:
        conn.close()
