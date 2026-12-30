"""`moxi launcher queue add|show|hold|release|remove`: a job's settings checked at add with
nothing written on a refusal, the id taken from the brief, `--after` bound at add,
`--again` copying an ended job, and the hand verbs on a job's state."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from moxi import exit as codes

from moxi_launcher import (api, cli, folder_trust, presets, queue, queue_store, quota,
                           rotation, store, targets, tick)

PRESETS = """\
[defaults]
model = "opus"

[project.codex-queue]
harness = "codex"
sandbox = "danger-full-access"

[project.plain]
harness = "claude"

[rotation.claude]
harness = "claude"

[rotation.codex]
harness = "codex"
"""


@pytest.fixture(autouse=True)
def no_comms(monkeypatch):
    """comms is not installed unless a test says so."""
    monkeypatch.setattr(queue, "_comms_installed", lambda comms: False)


@pytest.fixture(autouse=True)
def entries():
    """The presets hold an entry for each harness the tests name, so a job can run."""
    write_presets()


@pytest.fixture
def brief(tmp_path):
    path = tmp_path / "fix-typo.md"
    path.write_text("Fix the typo on the about page.\n")
    return path


def write_presets(text: str = PRESETS) -> None:
    file = presets.path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text)


def rounds_brief(tmp_path: Path, name: str, *, round_name: str = "moxi/site",
                 stage: str = "B2", role: str = "fix") -> Path:
    """Write a brief with rounds' fixed line."""
    path = tmp_path / f"{name}.md"
    path.write_text(
        f"Brief for round {round_name}, stage {stage}, role {role}; lead site-lead; "
        f"round folder {tmp_path / 'round'}.\n\nDo the work.\n")
    return path


def job_state(job_id: str, state: str, *, runs=(), held_from: str | None = None
              ) -> queue_store.Job:
    """Put a test job in `state`, with its optional runs, and return it."""
    conn = store.connect()
    try:
        job = queue_store.find(conn, job_id)
        assert job is not None
        settings = dict(job.settings)
        if held_from is not None:
            settings["held_from"] = held_from
        changed = queue_store.update(conn, job.seq, state=state, runs=list(runs),
                                     settings=settings)
        assert changed is not None
        return changed
    finally:
        conn.close()


def left_handoff(job: queue_store.Job) -> Path:
    """Write `state: left` for a test job's newest run."""
    path = tick.handoff_path(job, job.last_run or {"n": 1})
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("state: left\n\nContinue the fix.\n")
    return path


def run(*argv: str) -> int:
    return cli.main(["queue", *argv])


def jobs() -> list[queue_store.Job]:
    conn = store.connect()
    try:
        return queue_store.jobs(conn)
    finally:
        conn.close()


def added(capsys, *argv: str) -> dict:
    assert run("add", *argv, "--json") == codes.OK
    return json.loads(capsys.readouterr().out)["job"]


def refused(capsys, *argv: str, code: str, exit_code: int = codes.REFUSED) -> str:
    before = len(jobs())
    assert run(*argv) == exit_code
    err = capsys.readouterr().err
    assert f"[{code}]" in err
    assert len(jobs()) == before
    return err


def test_a_job_is_queued_with_its_brief_copied_and_an_id_from_the_brief(
        brief, tmp_path, capsys):
    assert run("add", "--brief-file", str(brief), "--cwd", str(tmp_path)) == codes.OK
    assert capsys.readouterr().out == "queued fix-typo-1 (work build, any harness); " \
                                      "0 ahead of it\n"
    brief.write_text("Something else.\n")
    second = added(capsys, "--brief-file", str(brief), "--harness", "codex")
    [first, _] = jobs()
    assert (first.job_id, first.brief, first.state, first.cwd) == (
        "fix-typo-1", "Fix the typo on the about page.\n", "waiting", str(tmp_path))
    assert (first.chain, first.harness, first.settings["one_per"]) == (
        "fix-typo-1", "any", "repo")
    assert (second["job_id"], second["harness"]) == ("fix-typo-2", "codex")


def test_the_build_flags_are_kept_with_the_job_and_copied_by_again(tmp_path, capsys):
    round_name, text = "p/r", "role build; lead planner; round folder /rounds/r.\n"
    path = tmp_path / "slice.md"
    path.write_text(f"Brief for round {round_name}, stage B1, {text}")
    job = added(capsys, "--brief-file", str(path), "--hand-in-root", str(tmp_path),
                "--stop-at-commit")
    want = {"hand_in_root": str(tmp_path), "stop_at_commit": True}
    assert {k: job["settings"][k] for k in want} == want
    assert run("remove", job["job_id"]) == codes.OK
    capsys.readouterr()
    again = added(capsys, "--again", job["job_id"])
    assert {k: again["settings"][k] for k in want} == want
    plain = added(capsys, "--brief-file", str(path), "--id", "plain")
    assert not set(want) & set(plain["settings"])


def test_typed_rows_are_checked_by_the_catalog(brief, capsys):
    job = added(capsys, "--brief-file", str(brief), "--harness", "claude", "--model",
                "opus", "--effort", "high", "--target", "slot")
    assert {k: job["settings"][k] for k in ("model", "effort", "target")} == {
        "model": "opus", "effort": "high", "target": "slot"}
    refused(capsys, "add", "--brief-file", str(brief), "--model", "opus",
            code="needs-one-harness", exit_code=codes.USAGE)
    refused(capsys, "add", "--brief-file", str(brief), "--harness", "codex", "--effort",
            "high", code="bad-value", exit_code=codes.USAGE)
    refused(capsys, "add", "--brief-file", str(brief), "--harness", "claude", "--effort",
            "loud", code="bad-value", exit_code=codes.USAGE)
    refused(capsys, "add", "--brief-file", str(brief), "--harness", "nope",
            code="bad-value", exit_code=codes.USAGE)


@pytest.mark.parametrize("argv, code, exit_code", [
    (["--target", "terminal"], "no-terminal", codes.USAGE),
    (["--harness", "codex", "--run-limit-s", "60"], "run-limit-unreachable", codes.REFUSED),
    (["--harness", "claude", "--run-limit-s", "-1"], "bad-value", codes.USAGE),
    (["--wall-clock-s", "59"], "bad-value", codes.USAGE),
    (["--wall-clock-s", "86401"], "bad-value", codes.USAGE),
    (["--cwd", "no-such-folder-here"], "no-cwd", codes.REFUSED),
    (["--id", "has space"], "bad-value", codes.USAGE),
    (["--one-per", "machine"], "bad-value", codes.USAGE),
    (["--harness", "claude", "--preset", "project.missing"], "no-preset", codes.REFUSED),
    (["--preset", "project.plain"], "needs-one-harness", codes.USAGE),
    (["--harness", "claude", "--preset", "project.codex-queue"], "preset-harness",
     codes.REFUSED),
])
def test_a_bad_setting_is_refused_with_nothing_written(brief, capsys, argv, code,
                                                       exit_code):
    write_presets()
    refused(capsys, "add", "--brief-file", str(brief), *argv, code=code,
            exit_code=exit_code)


def test_a_missing_or_empty_brief_is_refused(tmp_path, capsys):
    refused(capsys, "add", code="no-brief", exit_code=codes.USAGE)
    refused(capsys, "add", "--brief-file", str(tmp_path / "none.md"), code="no-brief")
    empty = tmp_path / "empty.md"
    empty.write_text("  \n")
    refused(capsys, "add", "--brief-file", str(empty), code="no-brief")


def test_pre_merge_needs_git_and_is_kept(brief, tmp_path, capsys):
    refused(capsys, "add", "--brief-file", str(brief), "--cwd", str(tmp_path),
            "--pre-merge", "topic", code="pre-merge-needs-git")
    refused(capsys, "add", "--brief-file", str(brief), "--pre-merge=--strategy=ours",
            code="bad-value", exit_code=codes.USAGE)
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    subprocess.run(["git", "-C", str(repo_dir), "init", "-q"], check=True,
                   env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t"})
    job = added(capsys, "--brief-file", str(brief), "--cwd", str(repo_dir),
                "--pre-merge", "one", "--pre-merge", "two")
    assert job["settings"]["pre_merge"] == ["one", "two"]


def test_pre_merge_with_no_cwd_is_checked_at_the_pick_not_at_add(
        brief, tmp_path, capsys):
    outside = tmp_path / "not-git"
    outside.mkdir()
    said = queue.add(queue.Asked(brief_file=str(brief), pre_merge=("topic",),
                                 caller_cwd=str(outside)))
    assert said.data["job"]["settings"]["pre_merge"] == ["topic"]


@pytest.mark.parametrize("job_id", [".", "..", "job.", "CON", "nul", "Aux.txt", "com1",
                                    "LPT9.log", "COM0"])
def test_an_id_that_cant_name_a_path_everywhere_is_refused(brief, capsys, job_id):
    refused(capsys, "add", "--brief-file", str(brief), "--id", job_id, code="bad-value",
            exit_code=codes.USAGE)


def test_a_minted_id_is_safe_as_a_path_name(tmp_path, capsys):
    names = ("con.md", "nul.x.md", "trail..md")
    # Windows opens a file named for a device as that device, so no brief file can carry
    # such a name there; the id is minted from the brief's name alone.
    held = [name for name in names if sys.platform != "win32"
            or name.split(".", 1)[0].upper() not in queue.DEVICE_NAMES]
    for name in held:
        path = tmp_path / name
        path.write_text("Do it.\n")
        job = added(capsys, "--brief-file", str(path))
        assert not job["job_id"].endswith(".")
        assert job["job_id"].split(".", 1)[0].upper() not in queue.DEVICE_NAMES
    conn = store.connect()
    try:
        minted = [queue._default_id(conn, str(tmp_path / name), None)
                  for name in names if name not in held]
    finally:
        conn.close()
    assert sorted([j.job_id for j in jobs()] + minted) == [
        "job-con-1", "job-nul.x-1", "trail-1"]


def test_an_id_held_by_a_job_not_yet_ended_is_refused(brief, capsys):
    added(capsys, "--brief-file", str(brief), "--id", "one")
    refused(capsys, "add", "--brief-file", str(brief), "--id", "one", code="id-in-use")
    # Windows and macOS name folders without case, so the hand-off folder is shared.
    refused(capsys, "add", "--brief-file", str(brief), "--id", "ONE", code="id-in-use")
    assert run("remove", "one") == codes.OK
    capsys.readouterr()
    assert added(capsys, "--brief-file", str(brief), "--id", "one")["job_id"] == "one"


@pytest.mark.parametrize(("state", "runs", "held_from", "left", "hint"), [
    ("waiting", (), None, False, "write one brief with every open finding"),
    ("held", (), "waiting", False, "write one brief with every open finding"),
    ("launching", ({"n": 1},), None, False, "once it has ended"),
    ("running", ({"n": 1},), None, False, "once it has ended"),
    ("continuing", ({"n": 1},), None, True, "then add yours with --handoff-of fix-1"),
    ("held", ({"n": 1},), "continuing", True, "add yours with --handoff-of fix-1"),
])
def test_a_second_fix_job_for_one_build_is_refused_in_every_unended_state(
        tmp_path, capsys, state, runs, held_from, left, hint):
    first = rounds_brief(tmp_path, "first")
    second = rounds_brief(tmp_path, "second")
    added(capsys, "--brief-file", str(first), "--id", "fix-1")
    job = job_state("fix-1", state, runs=runs, held_from=held_from)
    if left:
        left_handoff(job)
    err = refused(capsys, "add", "--brief-file", str(second), "--id", "fix-2",
                  code="fixer-in-queue")
    assert f"fix-1 ({state})" in err
    assert hint in err


@pytest.mark.parametrize("state", ["continuing", "held"])
def test_a_fix_job_whose_newest_run_left_no_hand_off_is_to_be_removed(
        tmp_path, capsys, state):
    fixed = rounds_brief(tmp_path, "fix")
    added(capsys, "--brief-file", str(fixed), "--id", "fix-1")
    job = job_state("fix-1", state, runs=({"n": 1}, {"n": 2}),
                    held_from="continuing" if state == "held" else None)
    earlier = tick.handoff_path(job, {"n": 1})
    earlier.parent.mkdir(parents=True, exist_ok=True)
    earlier.write_text("state: left\n\nFrom the run before.\n")
    err = refused(capsys, "add", "--brief-file", str(fixed), "--id", "fix-2",
                  code="fixer-in-queue")
    assert "left no state: left hand-off" in err
    assert "remove it (moxi launcher queue remove fix-1), then add yours" in err
    assert "--handoff-of" not in err
    assert run("remove", "fix-1") == codes.OK
    capsys.readouterr()
    assert added(capsys, "--brief-file", str(fixed), "--id", "fix-2")["state"] == "waiting"


@pytest.mark.parametrize("role", ["build", "merge", "check"])
def test_a_job_of_another_role_in_the_stage_does_not_block_a_fix(tmp_path, capsys, role):
    added(capsys, "--brief-file", str(rounds_brief(tmp_path, role, role=role)),
          "--id", role)
    fixed = rounds_brief(tmp_path, "fix")
    assert added(capsys, "--brief-file", str(fixed), "--id", "fix")["state"] == "waiting"


@pytest.mark.parametrize("ended", ["done", "failed", "removed"])
def test_an_ended_fix_job_does_not_block_the_next_one(tmp_path, capsys, ended):
    first = rounds_brief(tmp_path, "first")
    second = rounds_brief(tmp_path, "second")
    added(capsys, "--brief-file", str(first), "--id", "fix-1")
    job_state("fix-1", ended)
    assert added(capsys, "--brief-file", str(second), "--id", "fix-2")["state"] == \
        "waiting"


def test_only_a_fix_brief_of_the_same_round_and_stage_is_guarded(tmp_path, capsys):
    first = rounds_brief(tmp_path, "first")
    added(capsys, "--brief-file", str(first), "--id", "fix-1")
    candidates = [
        rounds_brief(tmp_path, "other-stage", stage="B3"),
        rounds_brief(tmp_path, "other-round", round_name="moxi/other"),
        rounds_brief(tmp_path, "build", role="build"),
        rounds_brief(tmp_path, "merge", role="merge"),
        rounds_brief(tmp_path, "check", role="check"),
    ]
    plain = tmp_path / "plain.md"
    plain.write_text("Fix this without a rounds line.\n")
    candidates.append(plain)
    for n, candidate in enumerate(candidates, start=2):
        assert added(capsys, "--brief-file", str(candidate), "--id", f"job-{n}")[
            "state"] == "waiting"


def test_a_split_fixs_next_group_waits_until_the_first_has_ended(tmp_path, capsys):
    group_1 = rounds_brief(tmp_path, "group-1")
    group_2 = rounds_brief(tmp_path, "group-2")
    added(capsys, "--brief-file", str(group_1), "--id", "group-1")
    err = refused(capsys, "add", "--brief-file", str(group_2), "--id", "group-2",
                  "--after", "group-1", code="fixer-in-queue")
    assert "for a split on purpose" in err
    job_state("group-1", "failed")
    assert added(capsys, "--brief-file", str(group_2), "--id", "group-2",
                 "--after", "group-1")["state"] == "waiting"


@pytest.mark.parametrize("source_state", ["continuing", "held"])
def test_handoff_of_replaces_a_fix_job_and_moves_its_waiters(
        tmp_path, capsys, source_state):
    plain = tmp_path / "plain.md"
    plain.write_text("Wait for the fix.\n")
    fixed = rounds_brief(tmp_path, "fix")
    added(capsys, "--brief-file", str(plain), "--id", "wait-by-id",
          "--after", "old-fix")
    added(capsys, "--brief-file", str(fixed), "--id", "old-fix", "--chain",
          "fix-chain", "--notify", "site-lead")
    added(capsys, "--brief-file", str(plain), "--id", "wait-by-seq",
          "--after", "old-fix")
    old = job_state("old-fix", source_state, runs=({"n": 1},),
                    held_from="continuing" if source_state == "held" else None)
    handoff = left_handoff(old)

    assert run("add", "--brief-file", str(fixed), "--id", "new-fix", "--handoff-of",
               "old-fix") == codes.OK
    out = capsys.readouterr().out
    assert f"handed off from old-fix: {handoff}" in out
    assert "moved after old-fix to new-fix: wait-by-id, wait-by-seq" in out
    found = {job.job_id: job for job in jobs()}
    new = found["new-fix"]
    assert (new.chain, new.settings[queue.HANDOFF_OF]) == (
        "fix-chain", {"id": "old-fix", "seq": old.seq, "handoff": str(handoff)})
    shown = queue.show("new-fix")
    assert shown.data["job"]["settings"][queue.HANDOFF_OF] == \
        new.settings[queue.HANDOFF_OF]
    assert any(item["name"] == queue.HANDOFF_OF for item in shown.data["shown_settings"])
    assert (found["old-fix"].state, found["old-fix"].reason) == (
        "removed", "handed-off")
    for job_id in ("wait-by-id", "wait-by-seq"):
        assert found[job_id].settings["after"] == [
            {"id": "new-fix", "seq": new.seq, "end": None}]
    conn = store.connect()
    try:
        old_events = queue_store.events(conn, old.seq)
    finally:
        conn.close()
    assert any(event.kind == "removed" and event.detail["job"] == "new-fix"
               for event in old_events)
    assert any(event.kind == "notice" and event.detail["to"] == ["site-lead"]
               and "handed off to new-fix" in event.detail["text"]
               for event in old_events)

    job_state("new-fix", "done")
    copied = added(capsys, "--again", "new-fix", "--id", "copy")
    assert queue.HANDOFF_OF not in copied["settings"]


def test_a_failed_handoff_add_leaves_the_source_and_waiters_unchanged(tmp_path, capsys):
    fixed = rounds_brief(tmp_path, "fix")
    plain = tmp_path / "plain.md"
    plain.write_text("Wait.\n")
    added(capsys, "--brief-file", str(fixed), "--id", "old-fix")
    added(capsys, "--brief-file", str(plain), "--id", "waiter", "--after", "old-fix")
    added(capsys, "--brief-file", str(plain), "--id", "taken")
    old = job_state("old-fix", "continuing", runs=({"n": 1},))
    left_handoff(old)
    refused(capsys, "add", "--brief-file", str(fixed), "--id", "taken",
            "--handoff-of", "old-fix", code="id-in-use")
    found = {job.job_id: job for job in jobs()}
    assert found["old-fix"].state == "continuing"
    assert found["waiter"].settings["after"] == [
        {"id": "old-fix", "seq": old.seq, "end": None}]


def test_again_is_guarded_against_another_unended_fix_job(tmp_path, capsys):
    fixed = rounds_brief(tmp_path, "fix")
    added(capsys, "--brief-file", str(fixed), "--id", "ended")
    job_state("ended", "done")
    added(capsys, "--brief-file", str(fixed), "--id", "active")
    refused(capsys, "add", "--again", "ended", "--id", "copy",
            code="fixer-in-queue")


@pytest.mark.parametrize(("state", "runs", "left", "said", "hint"), [
    ("waiting", (), False, "job old has never run; it is not a hand-off",
     "remove old and add the new job without --handoff-of"),
    ("held", (), False, "job old has never run; it is not a hand-off",
     "remove old and add the new job without --handoff-of"),
    ("launching", ({"n": 1},), True, "job old is launching; its run is going",
     "wait for its run to end"),
    ("running", ({"n": 1},), True, "job old is running; its run is going",
     "wait for its run to end"),
    ("waiting", ({"n": 1},), True, "job old is waiting, not waiting from a finished run",
     "remove old and add the new job without --handoff-of"),
    ("continuing", ({"n": 1},), False, "job old's newest run left no state: left hand-off",
     "remove old and add the new job without --handoff-of"),
    ("held", ({"n": 1},), False, "job old's newest run left no state: left hand-off",
     "remove old and add the new job without --handoff-of"),
    ("done", ({"n": 1},), True, "job old is unknown or has ended; there is nothing to hand "
     "off from", "leave --handoff-of off"),
])
def test_handoff_of_names_what_keeps_the_old_job_from_being_handed_off(
        tmp_path, capsys, state, runs, left, said, hint):
    fixed = rounds_brief(tmp_path, "fix")
    added(capsys, "--brief-file", str(fixed), "--id", "old")
    old = job_state("old", state, runs=runs)
    if left:
        left_handoff(old)
    err = refused(capsys, "add", "--brief-file", str(fixed), "--id", "new",
                  "--handoff-of", "old", code="not-a-handoff")
    assert said in err
    assert hint in err
    [kept] = jobs()
    assert (kept.state, kept.reason) == (state, old.reason)


def test_handoff_of_names_what_is_wrong_with_the_new_job_or_the_pair(tmp_path, capsys):
    fixed = rounds_brief(tmp_path, "fix")
    plain = tmp_path / "plain.md"
    plain.write_text("Plain work.\n")
    err = refused(capsys, "add", "--brief-file", str(fixed), "--id", "new",
                  "--handoff-of", "missing", code="not-a-handoff")
    assert "job missing is unknown or has ended; there is nothing to hand off from" in err
    assert "leave --handoff-of off" in err

    added(capsys, "--brief-file", str(fixed), "--id", "old")
    left_handoff(job_state("old", "continuing", runs=({"n": 1},)))
    added(capsys, "--brief-file", str(rounds_brief(tmp_path, "build", role="build")),
          "--id", "build")
    left_handoff(job_state("build", "continuing", runs=({"n": 1},)))
    other_stage = rounds_brief(tmp_path, "other-stage", stage="B3")
    other_round = rounds_brief(tmp_path, "other-round", round_name="moxi/other")
    new_build = rounds_brief(tmp_path, "new-build", role="build")
    for path, source, said in (
            (other_stage, "old", "job old is not a fix job of moxi/site B3"),
            (other_round, "old", "job old is not a fix job of moxi/other B2"),
            (fixed, "build", "job build is not a fix job of moxi/site B2"),
            (new_build, "old", "the new brief is not a rounds fix brief"),
            (plain, "old", "the new brief is not a rounds fix brief")):
        err = refused(capsys, "add", "--brief-file", str(path), "--id", "new",
                      "--handoff-of", source, code="not-a-handoff")
        assert said in err
        assert "leave --handoff-of off" in err

    for same in ("old", "OLD"):
        err = refused(capsys, "add", "--brief-file", str(fixed), "--id", same,
                      "--handoff-of", "old", code="not-a-handoff")
        assert f"the new job has the hand-off job's id {same}" in err
        assert "give the new job its own id; old's id would clear old's hand-off" in err
    refused(capsys, "add", "--command", "--id", "cmd", "--handoff-of", "old", "--",
            "true", code="command-takes-no-handoff-of", exit_code=codes.USAGE)


def test_a_hand_off_is_refused_while_another_fix_job_of_the_build_is_queued(
        tmp_path, capsys):
    fixed = rounds_brief(tmp_path, "fix")
    other_stage = rounds_brief(tmp_path, "other-stage", stage="B3")
    added(capsys, "--brief-file", str(fixed), "--id", "old")
    left_handoff(job_state("old", "continuing", runs=({"n": 1},)))
    added(capsys, "--brief-file", str(other_stage), "--id", "third")
    conn = store.connect()
    try:
        # A queue can hold two fix jobs of one build added before the guard.
        conn.execute("UPDATE queue_jobs SET brief = ? WHERE job_id = 'third'",
                     (fixed.read_text(),))
        conn.commit()
    finally:
        conn.close()
    err = refused(capsys, "add", "--brief-file", str(fixed), "--id", "new",
                  "--handoff-of", "old", code="fixer-in-queue")
    assert "not yet ended: third (waiting)" in err
    assert {job.job_id: job.state for job in jobs()} == {
        "old": "continuing", "third": "waiting"}


@pytest.mark.parametrize("after", ["old", "OLD"])
def test_a_replacement_cannot_wait_after_the_job_it_replaces(tmp_path, capsys, after):
    fixed = rounds_brief(tmp_path, "fix")
    added(capsys, "--brief-file", str(fixed), "--id", "old")
    left_handoff(job_state("old", "continuing", runs=({"n": 1},)))
    err = refused(capsys, "add", "--brief-file", str(fixed), "--id", "new",
                  "--handoff-of", "old", "--after", "other", "--after", after,
                  code="after-its-handoff", exit_code=codes.USAGE)
    assert "leave --after old out" in err
    [kept] = jobs()
    assert kept.state == "continuing"


def test_two_fix_adds_racing_for_one_build_leave_one_waiting(tmp_path):
    first = rounds_brief(tmp_path, "first")
    second = rounds_brief(tmp_path, "second")
    gate = Barrier(2)

    def attempt(path: Path, job_id: str) -> str:
        gate.wait()
        try:
            queue.add(queue.Asked(brief_file=str(path), job_id=job_id,
                                  caller_cwd=str(tmp_path)))
        except queue.QueueRefused as exc:
            return exc.code
        return "queued"

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = (pool.submit(attempt, first, "first"),
                   pool.submit(attempt, second, "second"))
        outcomes = sorted(future.result() for future in futures)
    assert outcomes == ["fixer-in-queue", "queued"]
    assert len([job for job in jobs() if not job.ended]) == 1


def test_an_antigravity_job_in_a_slot_is_queued(brief, capsys):
    rotation.save("antigravity", {"harness": "antigravity"})
    job = added(capsys, "--brief-file", str(brief), "--harness", "antigravity",
                "--target", "slot")
    assert (job["harness"], job["settings"]["target"]) == ("antigravity", "slot")


def test_an_antigravity_job_starts_in_a_slot_with_its_brief_as_the_first_turn(
        brief, capsys, monkeypatch, tmp_path):
    rotation.save("antigravity", {"harness": "antigravity"})
    added(capsys, "--brief-file", str(brief), "--harness", "antigravity",
          "--target", "slot", "--cwd", str(tmp_path))
    monkeypatch.setattr(tick, "_settings", lambda: {"queue.enabled": True})
    monkeypatch.setattr(api.parks, "discover_before_launch", lambda **kw: None)
    monkeypatch.setattr(targets.Slot, "check", lambda self, resolved: [])
    monkeypatch.setattr(targets.shutil, "which", lambda command, path=None: "/bin/agy")
    monkeypatch.setattr(tick, "start_slot_waiter", lambda request_id, **kw: None)
    git_paths = folder_trust.GitDirs(
        (str(tmp_path / ".git"),), (str(tmp_path / "gitdir"),),
        (str(tmp_path / "common"),), "git: test paths")
    monkeypatch.setattr(folder_trust, "git_dirs",
                        lambda cwd: (git_paths, git_paths.line))
    started = []

    def start(_self, launch):
        started.append(launch)
        store.set_state(launch.conn, launch.request_id, "started",
                        reason=targets.READY_UNKNOWN, leaving=("spawning",), slot="7")
        return targets.Started("started", codes.OK, reason=targets.READY_UNKNOWN,
                               slot="7", line="the child start was stubbed")

    monkeypatch.setattr(targets.Slot, "start", start)
    tick.tick(room_api=None, teller=None, rounds_api=None, check_api=None)
    [job] = jobs()
    assert (job.state, job.reason) == ("running", None)
    [launch] = started
    prompt = launch.composition.prompt
    assert prompt is not None and brief.read_text().strip() in prompt
    assert launch.argv[:3] == ("agy", "--prompt-interactive", prompt)
    assert launch.composition.settings_file is None
    assert launch.argv[3] == "--settings"
    settings = json.loads(launch.argv[4])
    assert settings["trustedWorkspaces"] == [str(tmp_path)]
    assert settings["showFeedbackSurvey"] is False
    assert settings["permissions"]["allow"] == [
        f"read_file({tmp_path / '.git'})", f"read_file({tmp_path / 'common'})"]
    assert launch.composition.brief_file is None


def test_an_entrys_own_preset_is_refused_on_a_job(brief, capsys):
    write_presets()
    refused(capsys, "add", "--brief-file", str(brief), "--harness", "codex", "--preset",
            "project.codex-queue", code="off-posture-preset")
    rotation.save("codex", {"preset": "project.codex-queue", "off_posture": True})
    err = refused(capsys, "add", "--brief-file", str(brief), "--harness", "codex",
                  "--preset", "project.codex-queue", code="entry-preset")
    assert "applies wherever it lands" in err
    job = added(capsys, "--brief-file", str(brief), "--harness", "claude", "--preset",
                "project.plain")
    assert job["settings"]["preset"] == "project.plain"


def test_the_queue_takes_a_preset_with_known_settings_content(brief, capsys, tmp_path):
    given = tmp_path / "settings.json"
    given.write_text('{"apiKeyHelper": "helper"}', encoding="utf-8")
    write_presets(
        f'[project.helper]\nharness = "claude"\nsettings = {json.dumps(str(given))}\n'
        '\n[rotation.claude]\nharness = "claude"\n')
    added(capsys, "--brief-file", str(brief), "--harness", "claude", "--preset",
          "project.helper")
    [job] = jobs()
    found = presets.read()
    [item] = rotation.entries(found)
    assert tick.row_refused(job, item, found) is None


def test_where_comms_is_installed_a_job_names_who_is_told(brief, capsys, monkeypatch):
    monkeypatch.setattr(queue, "_comms_installed", lambda comms: True)
    monkeypatch.setattr(queue, "_queue_owner", lambda comms: "")
    monkeypatch.setattr(queue, "_notify_default", lambda: "")
    refused(capsys, "add", "--brief-file", str(brief), code="no-notify")
    assert added(capsys, "--brief-file", str(brief), "--notify", "site-lead")[
        "notify"] == "site-lead"
    monkeypatch.setattr(queue, "_notify_default", lambda: "ops")
    assert added(capsys, "--brief-file", str(brief))["notify"] == "ops"

    monkeypatch.setattr(queue, "_notify_default", lambda: "")
    monkeypatch.setattr(queue, "_queue_owner", lambda comms: "queue-owner")
    assert added(capsys, "--brief-file", str(brief))["notify"] is None


def test_a_declaration_at_add_is_warned_and_not_kept(brief, capsys):
    conn = store.connect()
    try:
        mark = store.add_declaration(conn, name="ops-helper", by="ann", owner="none",
                                     kind="one-off", seat=False, new=True).declaration_id
    finally:
        conn.close()
    assert run("add", "--brief-file", str(brief), "--declaration", mark, "--json") == codes.OK
    result = json.loads(capsys.readouterr().out)
    assert "declaration" not in result["job"]["settings"]
    assert result["warnings"] == [{"code": "declaration-not-used",
                                   "said": queue.DECLARATION_WARNING}]
    conn = store.connect()
    try:
        assert store.get_declaration(conn, mark).request_id is None
    finally:
        conn.close()


def test_again_leaves_behind_the_declaration_an_older_job_kept(brief, capsys):
    added(capsys, "--brief-file", str(brief), "--id", "one")
    conn = store.connect()
    try:
        job = queue_store.find(conn, "one")
        queue_store.update(conn, job.seq, state="done", settings={
            **job.settings, "declaration": "0123456789ab", "declared_name": "ops-helper"})
    finally:
        conn.close()
    again = added(capsys, "--again", "one")
    assert again["settings"]["again_of"] == "one"
    assert "declaration" not in again["settings"]
    assert "declared_name" not in again["settings"]


def test_after_binds_to_the_job_holding_the_id_then(brief, capsys):
    added(capsys, "--brief-file", str(brief), "--id", "first")
    job = added(capsys, "--brief-file", str(brief), "--after", "first", "--after", "later")
    [first, _] = jobs()
    assert job["settings"]["after"] == [
        {"id": "first", "seq": first.seq, "end": None},
        {"id": "later", "seq": None, "end": None}]


def test_notify_on_failed_is_kept_for_an_agent_and_a_command_job(brief, tmp_path, capsys):
    job = added(capsys, "--brief-file", str(brief), "--id", "a-1", "--notify", "lead",
                "--notify-on", "failed")
    assert job["settings"][queue.NOTIFY_ON] == "failed"
    assert run("add", "--json", "--command", "--id", "c-1", "--cwd", str(tmp_path),
               "--notify", "lead", "--notify-on", "failed", "--", "true") == codes.OK
    command = json.loads(capsys.readouterr().out)["job"]
    assert command["settings"][queue.NOTIFY_ON] == "failed"
    plain = added(capsys, "--brief-file", str(brief), "--id", "p-1")
    assert queue.NOTIFY_ON not in plain["settings"]
    assert run("remove", "a-1") == codes.OK
    capsys.readouterr()
    again = added(capsys, "--again", "a-1", "--id", "a-2")
    assert again["settings"][queue.NOTIFY_ON] == "failed"


def test_a_bad_notify_on_is_refused_with_nothing_written(brief, tmp_path, capsys):
    with pytest.raises(SystemExit) as caught:
        run("add", "--brief-file", str(brief), "--notify-on", "always")
    assert caught.value.code == codes.USAGE
    assert "--notify-on" in capsys.readouterr().err
    for asked in (queue.Asked(brief_file=str(brief), caller_cwd=str(tmp_path),
                              notify_on="always"),
                  queue.Asked(command=True, argv=("true",), caller_cwd=str(tmp_path),
                              notify_on="done")):
        with pytest.raises(queue.QueueRefused) as refusal:
            queue.add(asked)
        assert (refusal.value.code, refusal.value.exit_code) == ("bad-value", codes.USAGE)
    assert jobs() == []


def test_again_copies_an_ended_job_under_the_flags_given(brief, tmp_path, capsys):
    added(capsys, "--brief-file", str(brief), "--harness", "claude", "--effort", "high",
          "--cwd", str(tmp_path), "--id", "trial-1")
    refused(capsys, "add", "--again", "trial-1", code="not-ended")
    assert run("remove", "trial-1") == codes.OK
    capsys.readouterr()
    refused(capsys, "add", "--again", "trial-1", "--harness", "codex", code="bad-value",
            exit_code=codes.USAGE)
    job = added(capsys, "--again", "trial-1", "--model", "sonnet", "--work", "trial")
    assert (job["job_id"], job["harness"], job["work"], job["cwd"]) == (
        "trial-2", "claude", "trial", str(tmp_path))
    assert job["settings"]["model"] == "sonnet"
    assert job["brief"] == "Fix the typo on the about page.\n"
    assert job["settings"]["again_of"] == "trial-1"
    assert job["settings"]["effort"] == "high"


def test_a_job_no_entry_takes_on_its_harness_is_refused_naming_who_takes_it(
        brief, tmp_path, capsys):
    rotation.save("claude", {"accepts": ["merge"]})
    rotation.save("codex", {"accepts": ["build"], "in_rotation": False})
    err = refused(capsys, "add", "--brief-file", str(brief), "--work", "merge",
                  "--harness", "codex", code="no-entry-accepts")
    assert "no entry takes work merge on harness codex; it is taken by claude (claude)" \
        in err
    err = refused(capsys, "add", "--brief-file", str(brief), "--work", "draft",
                  code="no-entry-accepts")
    assert "no entry of the presets takes work draft, on any harness" in err
    assert "add the work to an entry's accepts in the presets file" in err
    assert "add a rotation entry" not in err
    assert run("add", "--json", "--command", "--work", "draft", "--", "true") == codes.OK
    assert json.loads(capsys.readouterr().out)["job"]["work"] == "draft"
    added(capsys, "--brief-file", str(brief), "--work", "merge", "--id", "m-1")
    assert run("remove", "m-1") == codes.OK
    capsys.readouterr()
    rotation.save("claude", {"accepts": ["check"]})
    err = refused(capsys, "add", "--again", "m-1", code="no-entry-accepts")
    assert "no entry of the presets takes work merge, on any harness" in err


def test_a_job_refused_when_the_presets_hold_no_entry_is_told_to_add_one(brief, capsys):
    write_presets(PRESETS.split("[rotation.claude]")[0])
    err = refused(capsys, "add", "--brief-file", str(brief), "--work", "draft",
                  code="no-entry-accepts")
    assert "no entry of the presets takes work draft, on any harness" in err
    assert "add a rotation entry that accepts the work to the presets file" in err
    assert "an entry's accepts" not in err


def test_a_job_only_entries_out_of_rotation_take_is_added_with_a_warning(brief, capsys):
    rotation.save("codex", {"in_rotation": False})
    assert run("add", "--brief-file", str(brief), "--harness", "codex", "--id", "x") \
        == codes.OK
    assert capsys.readouterr().out.splitlines() == [
        "queued x (work build, harness codex); 0 ahead of it",
        "warning: only entries out of rotation take work build on harness codex: "
        "codex (codex); the job waits until one is put back in rotation"]
    data = json.loads(_json_add(capsys, "--brief-file", str(brief), "--harness", "codex"))
    assert [(w["code"], w["entries"]) for w in data["warnings"]] == [
        ("only-out-of-rotation", [{"name": "codex", "harness": "codex"}])]
    assert [j.job_id for j in jobs()] == ["x", "fix-typo-1"]
    data = json.loads(_json_add(capsys, "--brief-file", str(brief)))
    assert data["warnings"] == []


def _json_add(capsys, *argv: str) -> str:
    assert run("add", *argv, "--json") == codes.OK
    return capsys.readouterr().out


def test_hold_release_and_show(brief, capsys):
    added(capsys, "--brief-file", str(brief), "--id", "j")
    assert run("hold", "j", "--reason", "waiting on review") == codes.OK
    assert jobs()[0].state == "held"
    refused(capsys, "hold", "j", code="not-waiting")
    assert run("release", "j") == codes.OK
    assert (jobs()[0].state, jobs()[0].reason) == ("waiting", None)
    refused(capsys, "release", "j", code="not-held")
    capsys.readouterr()
    assert run("show", "j") == codes.OK
    out = capsys.readouterr().out
    assert out.startswith("j  waiting\n")
    assert "held  waiting on review" in out and "brief: Fix the typo" in out
    refused(capsys, "show", "nope", code="no-job")


def test_release_room_clears_the_hold_for_a_shared_usage_account(brief, capsys):
    for name in ("neon-one", "neon-two"):
        rotation.save(
            name,
            {"harness": "antigravity", "usage_account": "neon"},
            check_account=lambda harness, account: [],
        )
    added(capsys, "--brief-file", str(brief), "--harness", "antigravity", "--id", "j")
    room_at = datetime.now(timezone.utc) + timedelta(hours=1)
    conn = store.connect()
    try:
        job = queue_store.find(conn, "j")
        assert job is not None
        queue_store.add_event(
            conn,
            job,
            quota.EVENT,
            quota.detail(
                harness="antigravity",
                usage_account="neon",
                entry="neon-one",
                room_at=room_at.timestamp(),
                seen_at=store.now(),
                slot="3",
                request_id="r-1",
                card_text="Individual quota reached",
            ),
        )
    finally:
        conn.close()

    assert run("release", "--room", "neon-two") == codes.OK
    assert "released room for neon-two" in capsys.readouterr().out
    conn = store.connect()
    try:
        job = queue_store.find(conn, "j")
        assert job is not None
        cleared = [event for event in queue_store.events(conn, job.seq)
                   if event.kind == quota.CLEARED_EVENT]
    finally:
        conn.close()
    assert len(cleared) == 1
    assert cleared[0].detail["entry"] == "neon-two"
    refused(capsys, "release", "--room", "neon-two", code="no-quota-card")
    refused(capsys, "release", "--room", "missing", code="no-entry")


def test_removing_a_waiting_job_keeps_its_end_and_chain_notices(brief, capsys):
    job = added(capsys, "--brief-file", str(brief), "--id", "j", "--notify", "lead")
    assert run("remove", "j") == codes.OK
    capsys.readouterr()

    conn = store.connect()
    try:
        events = queue_store.events(conn, job["seq"])
    finally:
        conn.close()
    removed = [event for event in events if event.kind == "removed"]
    notices = [event for event in events if event.kind == "notice"]
    assert len(removed) == 1 and len(notices) == 1
    assert [event.detail for event in notices] == [
        {"to": ["lead"], "text": "queue: j: j ended removed.", "needs": None},
    ]
    assert removed[0].id < notices[0].id


def test_a_running_job_is_removed_only_with_end(brief, capsys, monkeypatch):
    added(capsys, "--brief-file", str(brief), "--id", "j")
    conn = store.connect()
    try:
        job = queue_store.find(conn, "j")
        queue_store.update(conn, job.seq, state="running", request_id="r-1",
                           runs=[{"n": 1, "request_id": "r-1"}])
    finally:
        conn.close()
    refused(capsys, "remove", "j", code="running")
    asked = []
    monkeypatch.setattr(queue, "end_tree", lambda row: asked.append(row.request_id))
    assert run("remove", "j", "--end") == codes.OK
    [job] = jobs()
    assert (job.state, job.runs[-1]["ended_by_hand"]) == ("removed", True)
    assert "removed j" in capsys.readouterr().out
    refused(capsys, "remove", "j", code="ended")


def test_a_job_names_its_harnesses_in_the_order_it_prefers_them(brief, capsys):
    assert run("add", "--brief-file", str(brief), "--harness", "claude,codex",
               "--id", "two") == codes.OK
    assert capsys.readouterr().out == "queued two (work build, harness claude, then " \
                                      "codex); 0 ahead of it\n"
    [job] = jobs()
    assert (job.harness, job.settings["harness"], job.harnesses) == (
        "claude,codex", ["claude", "codex"], ["claude", "codex"])
    one = added(capsys, "--brief-file", str(brief), "--harness", "codex")
    assert (one["harness"], one["settings"]["harness"]) == ("codex", ["codex"])
    anyone = added(capsys, "--brief-file", str(brief), "--harness", "any")
    assert (anyone["harness"], anyone["settings"]["harness"]) == ("any", None)
    assert run("show", "two") == codes.OK
    assert "work build, harness claude, then codex, chain two" in capsys.readouterr().out


@pytest.mark.parametrize("harness", ["claude,nope", "claude,claude", "any,codex",
                                     "codex,any", "claude,"])
def test_a_bad_harness_list_is_refused(brief, capsys, harness):
    refused(capsys, "add", "--brief-file", str(brief), "--harness", harness,
            code="bad-value", exit_code=codes.USAGE)


def test_a_model_or_a_preset_takes_one_harness(brief, capsys):
    write_presets()
    refused(capsys, "add", "--brief-file", str(brief), "--harness", "claude,codex",
            "--model", "opus", code="needs-one-harness", exit_code=codes.USAGE)
    refused(capsys, "add", "--brief-file", str(brief), "--harness", "claude,codex",
            "--preset", "project.plain", code="needs-one-harness", exit_code=codes.USAGE)
    job = added(capsys, "--brief-file", str(brief), "--harness", "claude", "--preset",
                "project.plain")
    assert job["settings"]["preset"] == "project.plain"


def test_a_job_and_an_again_copy_refuse_a_presets_prompt_words(brief, capsys):
    unsafe = PRESETS + '\n[project.unsafe]\nharness = "claude"\n' \
        'extra_flags = ["build it"]\n'
    write_presets(unsafe)
    err = refused(capsys, "add", "--brief-file", str(brief), "--harness", "claude",
                  "--preset", "project.unsafe", code="passed-prompt")
    assert "preset project.unsafe" in err

    write_presets()
    added(capsys, "--brief-file", str(brief), "--harness", "claude", "--preset",
          "project.plain", "--id", "old")
    assert run("remove", "old") == codes.OK
    capsys.readouterr()
    write_presets(PRESETS.replace('[project.plain]\nharness = "claude"',
                                  '[project.plain]\nharness = "claude"\n'
                                  'extra_flags = ["build it"]'))
    err = refused(capsys, "add", "--again", "old", code="passed-prompt")
    assert "preset project.plain" in err


def test_a_row_one_harness_cannot_do_skips_it_with_a_warning(brief, capsys):
    data = json.loads(_json_add(capsys, "--brief-file", str(brief), "--harness",
                                "claude,codex", "--max-budget-usd", "5"))
    assert data["job"]["settings"]["max_budget_usd"] == 5.0
    assert [(warning["harness"], warning["row"], warning["reason"])
            for warning in data["warnings"]] == [
                ("codex", "max_budget_usd", "codex takes no max_budget_usd")]
    data = json.loads(_json_add(capsys, "--brief-file", str(brief), "--harness",
                                "codex,claude", "--effort", "high"))
    assert data["job"]["settings"]["effort"] == "high"
    assert [(warning["harness"], warning["row"])
            for warning in data["warnings"]] == [("codex", "effort")]
    data = json.loads(_json_add(capsys, "--brief-file", str(brief), "--harness",
                                "claude,codex", "--run-limit-calls", "9"))
    assert [(warning["harness"], warning["row"])
            for warning in data["warnings"]] == [("codex", "run_limit_calls")]
    err = refused(capsys, "add", "--brief-file", str(brief), "--harness", "claude,codex",
                  "--model", "opus", code="needs-one-harness", exit_code=codes.USAGE)
    job = added(capsys, "--brief-file", str(brief), "--harness", "claude",
                "--max-budget-usd", "5")
    assert job["settings"]["max_budget_usd"] == 5.0


def test_the_adds_entry_check_reads_only_the_harnesses_left(brief, capsys):
    """A harness the job skips is no harness that can run it: the add's word on entries
    is the one the harnesses left would get alone."""
    write_presets(PRESETS + "\n[rotation.grok]\nharness = \"grok\"\n")
    argv = ("--brief-file", str(brief), "--add-dir", str(brief.parent))
    rotation.save("claude", {"in_rotation": False})
    data = json.loads(_json_add(capsys, *argv, "--harness", "grok,claude"))
    assert [warning["code"] for warning in data["warnings"]] == [
        "harness-setting-skip", "only-out-of-rotation"]
    assert data["warnings"][1]["entries"] == [{"name": "claude", "harness": "claude"}]
    rotation.save("claude", {"accepts": ["check"]})
    err = refused(capsys, "add", *argv, "--harness", "grok,claude",
                  code="no-entry-accepts")
    assert "no entry takes work build on harness claude" in err
    assert "the job skips grok: grok takes no add_dir" in err
    assert len(jobs()) == 1


@pytest.mark.parametrize("harness", [("--harness", "claude,codex"), ()])
def test_a_skipped_harnesss_bound_does_not_refuse_the_add(brief, capsys, harness):
    """Codex can't take a run limit, so its entry's short bound bears on no run of it."""
    rotation.save("codex", {"wall_clock_s": 600})
    data = json.loads(_json_add(capsys, "--brief-file", str(brief), *harness,
                                "--run-limit-s", "3600"))
    assert data["job"]["settings"]["run_limit_s"] == 3600
    assert [(warning["code"], warning["harness"]) for warning in data["warnings"]] == [
        ("harness-setting-skip", "codex")]
    rotation.save("claude", {"wall_clock_s": 600})
    err = refused(capsys, "add", "--brief-file", str(brief), *harness,
                  "--run-limit-s", "3600", code="wall-clock-under-run-limit",
                  exit_code=codes.USAGE)
    assert "rotation entry claude" in err


def test_a_row_no_harness_can_do_is_refused_naming_each(brief, capsys):
    add_dir = str(brief.parent)
    err = refused(capsys, "add", "--brief-file", str(brief), "--harness", "grok",
                  "--add-dir", add_dir, code="bad-value", exit_code=codes.USAGE)
    assert "no harness the job may run on" in err and "grok takes no add_dir" in err
    err = refused(capsys, "add", "--brief-file", str(brief), "--harness",
                  "muse,opencode", "--add-dir", add_dir, code="bad-value",
                  exit_code=codes.USAGE)
    assert "muse takes no add_dir" in err and "opencode takes no add_dir" in err


def test_harness_can_checks_the_targets_mode():
    settings = {"max_budget_usd": 5.0}
    assert queue.harness_can("claude", settings, "slot") == (
        "max_budget_usd", "claude takes no max_budget_usd in slot")
    assert queue.harness_can("claude", settings, "headless") is None
    assert queue.harness_can("grok", {"add_dir": ["/work"]}, None) == (
        "add_dir", "grok takes no add_dir")


def test_an_any_job_is_checked_on_the_harnesses_rotation_gives_its_work(brief, capsys):
    data = json.loads(_json_add(capsys, "--brief-file", str(brief), "--effort", "high"))
    assert data["job"]["settings"]["effort"] == "high"
    assert [warning["harness"] for warning in data["warnings"]] == ["codex"]
    rotation.save("codex", {"accepts": ["check"]})
    rotation.save("claude", {"accepts": ["check"]})
    data = json.loads(_json_add(capsys, "--brief-file", str(brief), "--effort", "high",
                                "--work", "check"))
    assert [warning["harness"] for warning in data["warnings"]] == ["codex"]
    rotation.save("codex", {"in_rotation": False})
    job = added(capsys, "--brief-file", str(brief), "--effort", "high", "--work", "check")
    assert job["settings"]["effort"] == "high"
    refused(capsys, "add", "--brief-file", str(brief), "--effort", "loud", "--work",
            "check",
            code="bad-value", exit_code=codes.USAGE)


def test_again_copies_the_list_and_a_harness_given_replaces_it(brief, capsys):
    added(capsys, "--brief-file", str(brief), "--harness", "codex,claude", "--id", "t-1")
    assert run("remove", "t-1") == codes.OK
    capsys.readouterr()
    job = added(capsys, "--again", "t-1")
    assert (job["harness"], job["settings"]["harness"]) == (
        "codex,claude", ["codex", "claude"])
    job = added(capsys, "--again", "t-1", "--harness", "claude", "--effort", "high")
    assert (job["harness"], job["settings"]["harness"]) == ("claude", ["claude"])


# -- the wall-clock bound -----------------------------------------------------------------


def test_a_jobs_wall_clock_is_its_own_copied_by_again_and_shown(brief, capsys):
    job = added(capsys, "--brief-file", str(brief), "--id", "w-1", "--wall-clock-s", "900")
    assert job["settings"]["wall_clock_s"] == 900
    assert run("show", "w-1") == codes.OK
    assert "wall clock: 900 s, the job's own" in capsys.readouterr().out
    assert run("remove", "w-1") == codes.OK
    capsys.readouterr()
    assert added(capsys, "--again", "w-1")["settings"]["wall_clock_s"] == 900
    assert added(capsys, "--again", "w-1", "--wall-clock-s", "60"
                 )["settings"]["wall_clock_s"] == 60
    plain = added(capsys, "--brief-file", str(brief), "--id", "p")
    assert "wall_clock_s" not in plain["settings"]
    assert run("show", "p") == codes.OK
    assert "wall clock: its entry's wall_clock_s" in capsys.readouterr().out


def test_show_prints_each_runs_bound_its_source_and_ends_by(brief, capsys):
    from moxi_dev.testing import time_settings

    time_settings("Asia/Kolkata", "12-hour")
    added(capsys, "--brief-file", str(brief), "--id", "j")
    conn = store.connect()
    try:
        job = queue_store.find(conn, "j")
        queue_store.update(conn, job.seq, state="continuing", runs=[
            {"n": 1, "request_id": "r-1", "entry": "e", "bound_s": 600,
             "bound_from": "entry", "ends_by": "2026-01-01T00:10:00.000000Z",
             "end": {"outcome": "cut-off", "reason": "wall-clock"}}])
    finally:
        conn.close()
    assert run("show", "j") == codes.OK
    out = capsys.readouterr().out
    assert ("wall clock 600 s from its entry, ends by 2026-01-01 5:40:00 AM; "
            "cut-off (wall-clock)") in out


def test_show_prints_each_runs_hand_off_and_its_first_line(brief, capsys):
    from moxi_launcher import tick

    added(capsys, "--brief-file", str(brief), "--id", "j")
    conn = store.connect()
    try:
        job = queue_store.find(conn, "j")
        job = queue_store.update(conn, job.seq, state="continuing", runs=[
            {"n": 1, "request_id": "r-1", "entry": "e"},
            {"n": 2, "request_id": "r-2", "entry": "e"}])
    finally:
        conn.close()
    first = tick.handoff_path(job, job.runs[0])
    first.parent.mkdir(parents=True, exist_ok=True)
    first.write_text("\ufeffstate: left\n\nThe rest.\n", encoding="utf-8")
    assert run("show", "j") == codes.OK
    out = capsys.readouterr().out
    assert f"    hand-off {first}: state: left\n" in out
    second = tick.handoff_path(job, job.runs[1])
    assert f"    hand-off {second}: none written\n" in out
    assert run("show", "j", "--json") == codes.OK
    shown = json.loads(capsys.readouterr().out)["handoffs"]
    assert shown == [{"run": 1, "path": str(first), "first_line": "state: left"},
                     {"run": 2, "path": str(second), "first_line": None}]


def test_a_run_limit_the_bound_would_cut_short_is_refused(tmp_path):
    """The check behind `wall-clock-under-run-limit`, run directly: each side the job's
    own where it sets it, else the entry's; a job that sets neither is not refused."""
    write_presets(PRESETS + "\n[project.limited]\nharness = \"claude\"\nrun_limit_s = 900\n"
                  "\n[rotation.short]\nharness = \"codex\"\nwall_clock_s = 600\n"
                  "\n[rotation.long]\nharness = \"claude\"\nwall_clock_s = 3600\n"
                  "\n[rotation.warned]\nharness = \"claude\"\npreset = \"project.limited\"\n"
                  "wall_clock_s = 900\n")
    check = queue._bound_over_run_limit
    with pytest.raises(queue.QueueRefused) as own:
        check({"run_limit_s": 900, "wall_clock_s": 900}, ["claude"], "build", None)
    assert own.value.code == "wall-clock-under-run-limit"
    assert "rotation entry claude" in str(own.value)
    check({"run_limit_s": 900, "wall_clock_s": 901}, ["claude"], "build", None)
    with pytest.raises(queue.QueueRefused) as entry:
        check({"run_limit_s": 900}, None, "build", None)
    assert "rotation entry short" in str(entry.value)
    with pytest.raises(queue.QueueRefused) as warned:
        check({"run_limit_s": 900}, ["claude"], "build", None)
    assert "rotation entry warned" in str(warned.value)
    check({"run_limit_s": 600, "wall_clock_s": 901}, ["claude"], "build", None)
    check({"wall_clock_s": 901}, ["claude"], "build", None)
    with pytest.raises(queue.QueueRefused):
        check({"wall_clock_s": 900}, ["claude"], "build", None)
    with pytest.raises(queue.QueueRefused):
        check({"preset": "project.limited"}, ["claude"], "build", None)
    check({"run_limit_s": 0}, None, "build", None)
    check({}, None, "build", None)


def test_remove_end_keeps_a_job_whose_run_still_runs_until_its_end(brief, capsys,
                                                                    monkeypatch, tmp_path):
    """The job holds its folder until the run is really gone; its one end settles it
    removed."""
    import os

    from moxi_launcher import targets, tick

    added(capsys, "--brief-file", str(brief), "--id", "j")
    conn = store.connect()
    try:
        store.insert(conn, request_id="r-1", by="queue", harness="codex", target="headless",
                     cwd=str(tmp_path), values={}, argv=["x"], env={}, posture="go")
        targets._on_started(conn, "r-1", os.getpid())
        job = queue_store.find(conn, "j")
        queue_store.update(conn, job.seq, state="running", request_id="r-1",
                           runs=[{"n": 1, "request_id": "r-1"}])
    finally:
        conn.close()
    monkeypatch.setattr(queue, "end_tree", lambda row: "ended")
    monkeypatch.setattr(queue, "end_run", lambda conn, job, env=None: (
        queue_store.update(conn, job.seq, runs=[{**job.runs[-1], "ended_by_hand": True}]),
        "asked")[1])
    assert run("remove", "j", "--end") == codes.OK
    assert "stays running until its run ends" in capsys.readouterr().out
    [job] = jobs()
    assert (job.state, job.runs[-1]["ended_by_hand"]) == ("running", True)
    assert run("show", "j") == codes.OK
    assert "j  running  (ended by hand; its session still runs)" in capsys.readouterr().out
    conn = store.connect()
    try:
        new = tick.settle(conn, job, store.get(conn, "r-1"), {"status": -15, "signal": 15})
    finally:
        conn.close()
    assert (new.state, new.reason) == ("removed", "removed by hand")


# -- the listing's reads -----------------------------------------------------------------


def _listed_store(brief, tmp_path) -> None:
    """200 ended jobs, ended a second apart, but `e150` at the moment `e199` ended; two
    waiting jobs and a held one."""
    conn = store.connect()
    try:
        for n in range(200):
            job = queue_store.add(
                conn, job_id=f"e{n}", by="test", work="draft", harness="claude",
                chain=f"e{n}", notify=None, cwd=str(tmp_path), brief=str(brief),
                settings={}, at="2026-01-01T00:00:00Z")
            ended_s = 199 if n == 150 else n
            queue_store.update(
                conn, job.seq, state=("done", "failed", "removed")[n % 3],
                at=f"2026-01-01T01:{ended_s // 60:02d}:{ended_s % 60:02d}Z")
        for job_id in ("w1", "w2", "h1"):
            queue_store.add(conn, job_id=job_id, by="test", work="draft", harness="claude",
                            chain=job_id, notify=None, cwd=str(tmp_path), brief=str(brief),
                            settings={}, at="2026-01-01T02:00:00Z")
    finally:
        conn.close()
    job_state("h1", "held", held_from="waiting")


def test_the_listing_reads_the_open_jobs_and_the_last_ended_alone(brief, tmp_path,
                                                                  monkeypatch):
    _listed_store(brief, tmp_path)
    real = queue_store._job
    made: list[str] = []

    def counted(values):
        job = real(values)
        if job is not None:
            made.append(job.job_id)
        return job

    monkeypatch.setattr(queue_store, "_job", counted)
    listed = tick.listing()
    shown = ["e150", "e199", "e198", "e197", "e196", "e195", "e194", "e193", "e192", "e191"]
    assert sorted(made) == sorted(["w1", "w2", "h1", *shown])
    assert [row["job_id"] for row in listed.data["ended"]] == shown
    assert [row["job_id"] for row in listed.data["waiting"]] == ["w1", "w2", "h1"]
    lines = list(listed.lines)
    ended = lines[lines.index("ended:") + 1:]
    assert [line.split()[0] for line in ended] == shown
    assert ended[0].startswith("  e150  done, ") and ended[1].startswith("  e199  failed, ")
    assert ended[2].startswith("  e198  done, ") and ended[3].startswith("  e197  removed, ")


def test_the_last_ended_are_those_a_sort_of_every_job_gives(brief, tmp_path):
    _listed_store(brief, tmp_path)
    everything = jobs()
    want = sorted((j for j in everything if j.ended), key=lambda j: j.ended_at or "",
                  reverse=True)[:tick.LIST_ENDED]
    conn = store.connect()
    try:
        assert queue_store.last_ended(conn, tick.LIST_ENDED) == want
        assert queue_store.jobs(conn, queue_store.OPEN) == [j for j in everything
                                                            if not j.ended]
    finally:
        conn.close()
