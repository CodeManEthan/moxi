"""A round's own step's scratch folder: made at the first ask with its marker, named
by its claim, and removed by the sweep once the round has ended."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from moxi import files, owned

from moxi_rounds import (api, claiming, log, opening, paths, places, removal,
                         step_scratch, sweeping)
from moxi_rounds import settings as own
from moxi_rounds.cli import main

ROUND = "proj-a/a-round"


@pytest.fixture
def project(git_repo, tmp_path, capsys):
    from moxi import cli

    assert cli.main(["projects", "add", "proj-a", "--root", str(git_repo.root)]) == 0
    assert cli.main(["projects", "set", "proj-a", "--notes-root",
                     str(tmp_path / "notes")]) == 0
    capsys.readouterr()
    return tmp_path / "notes" / "rounds" / "a-round"


@pytest.fixture
def opened(project):
    opening.open_round(ROUND, description="a placeholder round", by="planner",
                       flow="full")
    return project


def place(step="verify-design") -> Path:
    return places.step_scratch_place("proj-a", "a-round", step)


def test_make_creates_the_scratch_and_marker_and_gives_the_same_on_the_next_ask(opened):
    first = api.make_step_scratch(ROUND, "verify-design")

    assert first["state"] == "open" and first["round"] == ROUND
    assert first["step"] == "verify-design" and first["why"] is None
    assert first["round_dir"] == str(opened)
    assert Path(first["scratch"]) == place()
    marker = places.read_step_marker(place() / places.STEP_MARKER)
    assert marker is not None and marker.names(round=ROUND, step="verify-design")
    assert marker.host == places.host()
    before = (place() / places.STEP_MARKER).read_bytes()

    second = api.make_step_scratch(ROUND, "verify-design")

    assert second["scratch"] == first["scratch"]
    assert (place() / places.STEP_MARKER).read_bytes() == before


def test_make_sorts_stage_steps_unknown_steps_and_ended_rounds(opened):
    assert api.make_step_scratch(ROUND, "build")["state"] == "stage step"
    assert api.make_step_scratch(ROUND, "bogus-step")["state"] == "no such step"
    assert not place("build").exists() and not place("bogus-step").exists()

    log.append(log.round_log(opened), "round.dropped",
               {"by": "lead", "record": "comms:1", "questions": {}}, by="planner")

    ended = api.make_step_scratch(ROUND, "verify-design")
    assert ended["state"] == "round ended" and ended["scratch"] is None
    assert not place().exists()


def test_a_place_without_this_steps_marker_is_foreign_and_not_written_to(opened):
    place().mkdir(parents=True)
    (place() / "keep.txt").write_text("k", encoding="utf-8")

    found = api.make_step_scratch(ROUND, "verify-design")

    assert found["state"] == "foreign" and found["scratch"] is None
    assert (place() / "keep.txt").read_text(encoding="utf-8") == "k"
    assert not (place() / places.STEP_MARKER).exists()

    places.write_step_marker(place() / places.STEP_MARKER,
                             places.step_marker(round=ROUND, step="retro"))
    again = api.make_step_scratch(ROUND, "verify-design")
    assert again["state"] == "foreign"


def test_two_makers_at_once_both_read_open(opened):
    results, errors = [], []

    def ask():
        try:
            results.append(api.make_step_scratch(ROUND, "verify-design"))
        except Exception as exc:  # noqa: BLE001 -- the test names any failure
            errors.append(exc)

    threads = [threading.Thread(target=ask) for _ in range(2)]
    for one in threads:
        one.start()
    for one in threads:
        one.join(timeout=30)

    assert errors == [] and len(results) == 2
    assert {one["state"] for one in results} == {"open"}
    assert {one["scratch"] for one in results} == {str(place())}


def test_a_failed_rename_with_nothing_at_the_place_is_retried_once(opened, monkeypatch):
    real_rename, calls = os.rename, []

    def flaky(src, dst):
        calls.append(dst)
        if len(calls) == 1:
            raise OSError("busy")
        return real_rename(src, dst)

    monkeypatch.setattr(step_scratch.os, "rename", flaky)

    found = api.make_step_scratch(ROUND, "verify-design")

    assert found["state"] == "open" and len(calls) == 2


def test_a_failed_rename_that_never_lands_reads_unmade_never_foreign(opened, monkeypatch):
    def never(_src, _dst):
        raise OSError("busy")

    monkeypatch.setattr(step_scratch.os, "rename", never)

    found = api.make_step_scratch(ROUND, "verify-design")

    assert found["state"] == "unmade" and found["scratch"] is None
    assert not place().exists()


def test_a_stop_between_marking_and_the_rename_leaves_only_the_temporary_scratch(opened):
    temp = place().parent / f"{place().name}.tmp-verify-design-1-abcdef01"
    temp.mkdir(parents=True)
    places.write_step_marker(temp / places.STEP_MARKER,
                             places.step_marker(round=ROUND, step="verify-design"))

    found = api.make_step_scratch(ROUND, "verify-design")

    assert found["state"] == "open" and Path(found["scratch"]) == place()
    assert temp.is_dir()


def test_the_temporary_name_carries_the_step_pid_and_a_random_part(opened):
    temp = step_scratch._temporary(place(), "verify-design")  # noqa: SLF001 -- its name is the contract
    assert temp.parent == place().parent
    assert temp.name.startswith(f"{place().name}.tmp-verify-design-{os.getpid()}-")


def test_claim_prints_the_scratch_line_before_the_act_line(opened, capsys):
    assert main(["claim", ROUND, "--step", "verify-design", "--as", "checker-1"]) == 0

    lines = capsys.readouterr().out.splitlines()
    scratch_at = next(i for i, line in enumerate(lines)
                      if line.startswith("scratch folder for verify-design: "))
    assert lines[scratch_at] == f"scratch folder for verify-design: {place()}"
    assert scratch_at < len(lines) - 1 and "claimed verify-design" in lines[-1]


def test_claim_is_recorded_with_the_no_scratch_line_when_the_scratch_cant_be_had(
        opened, capsys):
    place().mkdir(parents=True)

    claimed = claiming.claim_step(ROUND, "verify-design", by="checker-1",
                                  caller_=claiming.acts.NO_SESSION)

    assert claimed.scratch is None
    assert claimed.scratch_line.startswith("no scratch folder for verify-design: ")
    assert [one for one in log.read(log.round_log(opened))
            if one["type"] == "step.claimed"]


def _end_round(opened) -> None:
    log.append(log.round_log(opened), "round.dropped",
               {"by": "lead", "record": "comms:1", "questions": {}}, by="planner")


def test_the_sweep_removes_an_ended_rounds_quiet_step_scratch_and_keeps_an_open_one(
        opened, monkeypatch, write_config):
    made = api.make_step_scratch(ROUND, "verify-design")
    (Path(made["scratch"]) / "probe.txt").write_text("p", encoding="utf-8")
    monkeypatch.setattr(sweeping, "_now", lambda: time.time() + 3 * 3600)

    kept = sweeping.account(settings=own.load())
    assert not any(one.candidate.kind == "step" for one in kept.leftovers)

    _end_round(opened)
    write_config("[sweep]\narmed = true\n")
    swept = sweeping.run(remove=True)

    step_left = [one for one in swept.leftovers if one.candidate.kind == "step"]
    assert len(step_left) == 1 and step_left[0].fate == "removed"
    assert step_left[0].candidate.names() == {"round": ROUND, "step": "verify-design"}
    assert not place().exists()
    rows = [one for one in sweeping._trash_log().retry(  # noqa: SLF001 -- the log's rows
        removing=False, out_of_time=lambda: False, limit_s=60)[0]]
    assert rows == []


def test_a_readable_logs_step_scratch_is_named_once_its_round_has_ended(opened, monkeypatch):
    api.make_step_scratch(ROUND, "verify-design")
    monkeypatch.setattr(sweeping, "_now", lambda: time.time() + 3 * 3600)
    path = log.round_log(opened)

    def steps(*, ended: bool) -> list:
        return [one.place for one in sweeping.account(
            settings=own.load(), readable={path: ended}).leftovers
            if one.candidate.kind == "step"]

    assert steps(ended=False) == []
    _end_round(opened)
    assert steps(ended=True) == [place()]


def test_the_sweep_keeps_a_foreign_and_a_fresh_step_scratch(opened, monkeypatch,
                                                           write_config):
    foreign = place("retro")
    foreign.mkdir(parents=True)
    (foreign / "keep.txt").write_text("k", encoding="utf-8")
    fresh = api.make_step_scratch(ROUND, "verify-design")
    _end_round(opened)
    write_config("[sweep]\narmed = true\n")

    swept = sweeping.run(remove=True)
    by_step = {one.candidate.commissioned["step"]: one for one in swept.leftovers
               if one.candidate.kind == "step"}

    assert by_step["retro"].fate == "kept" and by_step["retro"].kept.check == "A4"
    assert by_step["verify-design"].fate == "kept"
    assert by_step["verify-design"].kept.check == "E"
    assert Path(fresh["scratch"]).is_dir() and foreign.is_dir()


def test_the_sweep_removes_a_marked_temporary_scratch_older_than_an_hour(
        opened, monkeypatch, write_config):
    api.make_step_scratch(ROUND, "verify-design")
    temp = place().parent / f"{place().name}.tmp-verify-design-9-abcdef01"
    temp.mkdir(parents=True)
    places.write_step_marker(temp / places.STEP_MARKER, places.step_marker(
        round=ROUND, step="verify-design",
        at="2020-01-01T00:00:00Z"))
    _end_round(opened)
    write_config("[sweep]\narmed = true\n")
    monkeypatch.setattr(sweeping, "_now", lambda: time.time() + 90 * 60)

    swept = sweeping.run(remove=True)
    temps = [one for one in swept.leftovers if one.candidate.is_temp]

    assert len(temps) == 1 and temps[0].fate == "removed" and not temp.exists()


def test_two_step_scratches_removed_in_one_run_get_two_trash_entries(
        opened, monkeypatch, write_config):
    for step in ("verify-design", "retro"):
        api.make_step_scratch(ROUND, step)
    _end_round(opened)
    write_config("[sweep]\narmed = true\n")
    monkeypatch.setattr(sweeping, "_now", lambda: time.time() + 3 * 3600)

    swept = sweeping.run(remove=True)

    removed = [one for one in swept.leftovers if one.candidate.kind == "step"]
    assert {one.fate for one in removed} == {"removed"} and len(removed) == 2
    assert not place("verify-design").exists() and not place("retro").exists()


def test_the_step_place_is_under_the_cache_dir_the_env_gives(tmp_path):
    env = {paths.HOME_ENV: str(tmp_path / "home"),
           paths.CACHE_HOME_ENV: str(tmp_path / "cache-own")}

    assert places.step_scratch_root(env) == tmp_path / "cache-own" / "rounds" / "step-scratch"
    assert places.step_scratch_root(env) == paths.cache_dir(env) / "step-scratch"
    assert places.step_scratch_place("proj/a", "a%round", "verify/design", env) == (
        tmp_path / "cache-own" / "rounds" / "step-scratch" / "proj%2Fa" / "a%25round"
        / "verify%2Fdesign")
    other = {paths.HOME_ENV: str(tmp_path / "home"),
             paths.CACHE_HOME_ENV: str(tmp_path / "cache-other")}
    assert places.step_scratch_place("proj-a", "a-round", "verify-design", other) == (
        tmp_path / "cache-other" / "rounds" / "step-scratch" / "proj-a" / "a-round"
        / "verify-design")


def test_two_trash_entries_from_one_run_are_each_retried_as_their_own_step(
        opened, monkeypatch, write_config):
    for step in ("verify-design", "retro"):
        api.make_step_scratch(ROUND, step)
    _end_round(opened)
    write_config("[sweep]\narmed = true\n")
    monkeypatch.setattr(sweeping, "_now", lambda: time.time() + 3 * 3600)
    real_log = sweeping._log  # noqa: SLF001 -- the stopped run's log is the setup

    def log_without_delete(act, place, names, **more):  # noqa: SLF001 -- see above
        if act != sweeping.DELETED:
            real_log(act, place, names, **more)

    monkeypatch.setattr(sweeping, "_log", log_without_delete)
    real_delete = owned.delete
    monkeypatch.setattr(owned, "delete", lambda _place: None)

    first = sweeping.run(remove=True)

    assert {one.fate for one in first.leftovers
            if one.candidate.kind == "step"} == {"removed"}
    assert not place("verify-design").exists() and not place("retro").exists()
    renamed = [one for one in files.read_records(sweeping.log_file())
               if one["act"] == "renamed"]
    assert len(renamed) == 2 and len({one["entry"] for one in renamed}) == 2
    by_entry = {one["entry"]: one for one in renamed}
    assert {one["step"] for one in renamed} == {"verify-design", "retro"}
    assert all(one["round"] == ROUND and one["kind"] == "step" for one in renamed)
    assert sorted(os.listdir(removal.trash_dir())) == sorted(by_entry)

    monkeypatch.setattr(sweeping, "_log", real_log)
    monkeypatch.setattr(owned, "delete", real_delete)
    second = sweeping.run(remove=True)

    assert {one.name: one.fate for one in second.trash} == {
        entry: "deleted" for entry in by_entry}
    assert os.listdir(removal.trash_dir()) == []
    deleted = [one for one in files.read_records(sweeping.log_file())
               if one["act"] == "deleted"]
    assert len(deleted) == 2
    for one in deleted:
        assert one["round"] == ROUND and one["kind"] == "step" and one["gone"] is True
        assert one["step"] == by_entry[one["entry"]]["step"]


def test_a_dry_run_names_a_step_scratch_and_removes_nothing(
        opened, monkeypatch, write_config):
    api.make_step_scratch(ROUND, "verify-design")
    _end_round(opened)
    write_config("[sweep]\narmed = true\n")
    monkeypatch.setattr(sweeping, "_now", lambda: time.time() + 3 * 3600)

    swept = sweeping.account(settings=own.load())

    step_left = [one for one in swept.leftovers if one.candidate.kind == "step"]
    assert len(step_left) == 1 and step_left[0].fate == "would go"
    assert place().is_dir()
    assert not sweeping.log_file().exists()


def test_the_sweep_keeps_a_step_scratch_a_process_uses(
        opened, monkeypatch, write_config):
    made = api.make_step_scratch(ROUND, "verify-design")
    _end_round(opened)
    write_config("[sweep]\narmed = true\n")
    monkeypatch.setattr(sweeping, "_now", lambda: time.time() + 3 * 3600)
    code = ("import os, sys, time; os.chdir(sys.argv[1]); "
            "print('up', os.getpid(), flush=True); time.sleep(60)")
    process = subprocess.Popen(
        [sys.executable, "-c", code, made["scratch"]],
        stdout=subprocess.PIPE, text=True)
    try:
        said, own_pid = process.stdout.readline().split()
        assert said == "up"
        swept = sweeping.run(remove=True)
    finally:
        process.kill()
        process.communicate(timeout=30)

    step_left = [one for one in swept.leftovers if one.candidate.kind == "step"]
    assert len(step_left) == 1 and step_left[0].fate == "kept"
    assert step_left[0].kept.check == "D"
    assert any(line.startswith(f"pid {own_pid} ") for line in step_left[0].kept.work)
    assert place().is_dir()
