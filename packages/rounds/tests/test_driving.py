"""The driver: the rows it runs for the steps of a round decided from records alone, the
tip guard that keeps it from queueing twice at one tip, the steps it leaves to a person,
the due set and its wakes, and the `drive` verb."""

from __future__ import annotations

import json
import shlex
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import files
from test_queue_read import Launcher, stand_in
from test_queue_read import job as queue_job
from test_self_start import GOES_IN as SELF_GOES_IN
from test_self_start import LEAD as SELF_LEAD
from test_self_start import ON as SELF_START
from test_self_start import PTR as SELF_PTR
from test_self_start import ROUND as SELF_ROUND
from test_self_start import FakeComms, finished, planned, repo  # noqa: F401

import design_kit

from moxi_rounds import (builds, checking, claiming, driving, freezing, going, hand_in,
                         ideas, log, marking, opening, next_step, places, standing,
                         starting, step_launch, step_workers, verdicts)
from moxi_rounds import state as states
from moxi_rounds import settings as own
from moxi_rounds.cli import main
from moxi_rounds.errors import BadArgument

ROUND = "proj-a/a-fix"
ON = "[defaults]\ndrive = true\n"
#: The id of the report's one finding, built so no line reads as a tag.
FINDING = "L" + "1"
#: A process of its own that holds the lock at argv[1] until its stdin closes.
HOLD = ("import sys\nfrom moxi import files\nwith files.lock(sys.argv[1], timeout_s=5):\n"
        "    print('held', flush=True)\n    sys.stdin.read()\n")


@pytest.fixture
def comms():
    return FakeComms()


@pytest.fixture
def built(git_repo, tmp_path, capsys, monkeypatch, write_config):
    """`proj-a` rooted at the test's git repo with the driver on, `a-fix` opened in the
    fix flow with `planner` its lead, and B1 commissioned on `work`, which holds one
    commit. Returns the round's folder."""
    from moxi import cli

    write_config(ON)
    assert cli.main(["projects", "add", "proj-a", "--root", str(git_repo.root)]) == 0
    assert cli.main(["projects", "set", "proj-a", "--notes-root",
                     str(tmp_path / "notes")]) == 0
    opening.open_round(ROUND, description="a placeholder round", by="planner",
                       flow="fix", lead="planner")
    home = places.worktree_dir(own.load())
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    assert main(["commission", "--finished-line", "quiet", ROUND, "--repo", "proj-a", "--branch", "work",
                 "--builder", "coder", "--kind", "work"]) == 0
    tree = type(git_repo)(worktree(tmp_path / "notes" / "rounds" / "a-fix"))
    tree.commit("src/a.py", "one\ntwo\nthree")
    capsys.readouterr()
    return tmp_path / "notes" / "rounds" / "a-fix"


def folded(round_dir) -> states.State:
    return states.fold(log.read(log.round_log(round_dir)))


def current(round_dir):
    return builds.current(folded(round_dir), "B1")


def worktree(round_dir) -> Path:
    return Path(places.expand_home(next(one["worktree"] for one in log.read(
        log.round_log(round_dir)) if one["type"] == "build.commissioned")))


def events(round_dir, kind: str) -> list[dict]:
    return [one for one in log.read(log.round_log(round_dir)) if one["type"] == kind]


def handed_in(round_dir, state="done", *, verb=False):
    """B1's hand-in of `state` at its tip: through the verb with `verb`, which wakes the
    driver, else through the API, which does not."""
    (round_dir / "b1-build.md").write_text(
        f"# B1 build\n\n## Hand-in\n\nstate: {state}\n", encoding="utf-8")
    if verb:
        assert main(["hand-in", ROUND, "B1", str(round_dir / "b1-build.md")]) == 0
    else:
        hand_in.hand_in(ROUND, "B1", round_dir / "b1-build.md", by="coder")


def tip(round_dir) -> str:
    return type_of_repo(worktree(round_dir)).rev()


def type_of_repo(path):
    from conftest import GitRepo

    return GitRepo(path)


def verdict(round_dir, word="fold-first", *, name="report.md", head=None, record=True,
            fixed=False):
    """Record a build verdict of B1 at its tip, with one open finding that goes to a
    fixer when it is fold-first, or that finding listed fixed with `fixed`; without
    `record`, only write its report."""
    lines = ["# A report", "", "```toml rounds", 'kind = "build"', 'switches = "none"',
             f'verdict = "{word}"', 'pass = "full"', 'by = "critic"', 'model = "a-model"',
             'stage = "B1"', f'head = "{head or tip(round_dir)}"']
    if word == "fold-first":
        lines += ["", "[[finding]]", f'id = "{FINDING}"', 'severity = "major"', 'state = "open"',
                  'text = "a finding"', 'goes = "fix"']
    elif fixed:
        lines += ["", "[[finding]]", f'id = "{FINDING}"', 'severity = "major"',
                  'state = "fixed"', 'text = "a finding"']
    (round_dir / name).write_text("\n".join([*lines, "```", ""]), encoding="utf-8")
    if record:
        verdicts.record(ROUND, round_dir / name, by="critic")


def decision(driven, step="verify-build"):
    [one] = [d for d in driven.decisions if d.step == step]
    return one


def marks(round_dir, step="verify-build"):
    return [e for e in events(round_dir, step_workers.EVENT) if e["step"] == step]


# -- row 3 and the tip guard --------------------------------------------------------------

def test_a_hand_in_done_at_the_tip_queues_the_first_check_once(built, comms, monkeypatch):
    stand_in(monkeypatch, Launcher())
    handed_in(built)

    one = decision(driving.drive(ROUND, comms=comms))

    assert (one.row, one.act, one.key) == (3, driving.QUEUED, ("B1", "verify-build",
                                                               tip(built)))
    [marked] = marks(built)
    assert marked["queued"] is True and marked["actor"] == driving.ACTOR
    assert built / marked["brief"] == Path(one.brief) and Path(one.brief).is_file()
    [did] = events(built, driving.DID)
    assert (did["row"], did["act"], did["result"]) == (3, driving.QUEUED, driving.MARKED)
    assert did["key"] == list(one.key)

    again = decision(driving.drive(ROUND, comms=comms))
    assert again.act == driving.DECLINED and "the driver queued it" in again.why
    assert len(marks(built)) == 1 and len(events(built, driving.DID)) == 1
    assert comms.told == {}


def test_a_dry_run_says_what_it_would_queue_and_writes_nothing(built, monkeypatch):
    stand_in(monkeypatch, Launcher())
    handed_in(built)
    before = log.read(log.round_log(built))

    one = decision(driving.drive(ROUND, dry_run=True))

    assert (one.row, one.act) == (3, driving.WOULD_QUEUE)
    assert log.read(log.round_log(built)) == before


def test_the_hand_in_verb_wakes_the_driver(built, monkeypatch):
    stand_in(monkeypatch, Launcher())

    handed_in(built, verb=True)

    [did] = events(built, driving.DID)
    assert (did["row"], did["stage"], did["step"]) == (3, "B1", "verify-build")


def test_a_hand_in_that_is_not_done_or_not_at_the_tip_queues_nothing(built, comms,
                                                                     git_repo,
                                                                     monkeypatch):
    stand_in(monkeypatch, Launcher())
    handed_in(built, state="left")
    assert "state: done" in decision(driving.drive(ROUND, comms=comms)).why

    handed_in(built)
    type(git_repo)(worktree(built)).commit("src/b.py", "more")
    one = decision(driving.drive(ROUND, comms=comms))
    assert one.act == driving.DECLINED and "state: done" in one.why
    assert not marks(built) and not events(built, driving.DID)


def test_a_new_commit_or_a_freeing_mark_opens_the_key_again(built, comms, git_repo,
                                                           monkeypatch):
    stand_in(monkeypatch, Launcher())
    handed_in(built)
    first = decision(driving.drive(ROUND, comms=comms))
    assert first.act == driving.QUEUED

    assert main(["mark", ROUND, "B1", "--step", "verify-build", "--worker", "none"]) == 0
    freed = decision(driving.drive(ROUND, comms=comms))
    assert (freed.act, freed.key) == (driving.QUEUED, first.key)

    type(git_repo)(worktree(built)).commit("src/b.py", "more")
    handed_in(built)
    assert main(["mark", ROUND, "B1", "--step", "verify-build", "--worker", "none"]) == 0
    moved = decision(driving.drive(ROUND, comms=comms))
    assert moved.act == driving.QUEUED and moved.key[2] == tip(built) != first.key[2]


def test_a_job_that_ended_at_the_key_spends_it(built, comms, monkeypatch):
    stand_in(monkeypatch, Launcher())
    handed_in(built)
    key = decision(driving.drive(ROUND, comms=comms)).key
    assert main(["mark", ROUND, "B1", "--step", "verify-build", "--worker", "none"]) == 0
    ended = {"round": ROUND, "stage": "B1", "step": "verify-build", "job": "j-1",
             "run": 1, "state": "failed"}

    assert driving.record_ended(ended, settings=own.load()) is True
    assert driving.record_ended(ended, settings=own.load()) is False

    [end] = events(built, driving.ENDED)
    assert (end["job"], end["state"], end["key"]) == ("j-1", "failed", list(key))
    one = decision(driving.drive(ROUND, comms=comms))
    assert one.act == driving.DECLINED and "job j-1 ended failed" in one.why


# -- the steps left to a person ------------------------------------------------------------

def test_a_step_a_person_marked_is_left_alone(built, comms, monkeypatch):
    stand_in(monkeypatch, Launcher())
    handed_in(built)
    assert main(["mark", ROUND, "B1", "--step", "verify-build", "--worker", "critic"]) == 0

    one = decision(driving.drive(ROUND, comms=comms))

    assert one.act == driving.DECLINED and "marked verify-build for critic" in one.why
    assert not events(built, driving.DID)


def test_a_build_claimed_since_its_commission_is_left_alone(built, comms, monkeypatch):
    stand_in(monkeypatch, Launcher())
    handed_in(built)
    build = claiming.open_build_id(folded(built), "B1")
    log.append(log.round_log(built), "build.claimed",
               {"stage": "B1", "build": build, "role": "check", "act": "act-1"},
               by="critic")

    one = decision(driving.drive(ROUND, comms=comms))

    assert one.act == driving.DECLINED and "critic claimed B1" in one.why


def claimed(round_dir, launch=None, *, by="worker", role="builder"):
    """A `build.claimed` of B1 by `by`, with the run's request id `launch` where given."""
    fields = {"stage": "B1", "build": claiming.open_build_id(folded(round_dir), "B1"),
              "role": role, "act": "act-1"}
    if launch is not None:
        fields["launch"] = launch
    log.append(log.round_log(round_dir), "build.claimed", fields, by=by)


def ended(job, step, launch=None, state="done") -> dict:
    """A queue job of B1 that ended, from the run `launch`."""
    row = {"round": ROUND, "stage": "B1", "step": step, "job": job, "run": 1,
           "state": state}
    if launch is not None:
        row["launch"] = launch
    return row


def test_the_chain_of_claimed_queue_jobs_is_driven_at_each_end(built, comms, git_repo,
                                                               write_config, monkeypatch):
    stand_in(monkeypatch, Launcher())
    claimed(built, "req-build")
    handed_in(built)
    assert decision(driving.drive(ROUND, comms=comms)).act == driving.DECLINED

    driving.drive_due([ended("b-1", "build", "req-build")], comms=comms)
    [end] = events(built, driving.ENDED)
    assert end["launch"] == "req-build"
    assert [(e["row"], e["step"]) for e in events(built, driving.DID)] == [
        (3, "verify-build")]

    claimed(built, "req-check", by="critic", role="checker")
    verdict(built)
    assert decision(driving.drive(ROUND, comms=comms), "fix").act == driving.DECLINED
    driving.drive_due([ended("c-1", "verify-build", "req-check")], comms=comms)
    assert [e["row"] for e in events(built, driving.DID)] == [3, 4]

    claimed(built, "req-fix")
    type(git_repo)(worktree(built)).commit("src/b.py", "fixed")
    assert decision(driving.drive(ROUND, comms=comms)).act == driving.DECLINED
    driving.drive_due([ended("f-1", "fix", "req-fix")], comms=comms)
    assert [e["row"] for e in events(built, driving.DID)] == [3, 4, 5]

    check = shlex.join([sys.executable, "-c", "print('the check passed')"])
    write_config(LANDS + f"\n[projects.proj-a]\ncheck = {{ command = {json.dumps(check)} }}\n")
    claimed(built, "req-recheck", by="critic", role="checker")
    verdict(built, "publishable", name="recheck.md", fixed=True)
    checking.check(ROUND, "B1", by="coder")
    assert decision(driving.drive(ROUND, comms=comms), "finish").act == driving.DECLINED
    driving.drive_due([ended("c-2", "verify-build", "req-recheck")], comms=comms)
    assert [e["row"] for e in events(built, driving.DID)] == [3, 4, 5, 6]
    [marked] = marks(built, "finish")
    assert marked["queued"] is True and marked["actor"] == driving.ACTOR


@pytest.mark.parametrize("claim, end, end_first", [
    ("req-1", "req-2", False),
    (None, "req-1", False),
    ("req-1", None, False),
    ("req-1", "", False),
    ("req-1", "req-1", True),
], ids=["another-launch", "claim-with-none", "end-with-none", "end-empty",
        "claimed-after-its-end"])
def test_a_claim_no_ended_run_of_its_own_let_go_holds(built, comms, monkeypatch, claim,
                                                       end, end_first):
    stand_in(monkeypatch, Launcher())
    handed_in(built)
    if end_first:
        driving.record_ended(ended("b-1", "build", end), settings=own.load())
    claimed(built, claim)
    if not end_first:
        driving.record_ended(ended("b-1", "build", end), settings=own.load())

    one = decision(driving.drive(ROUND, comms=comms))

    assert one.act == driving.DECLINED and "worker claimed B1" in one.why
    assert not events(built, driving.DID)


def test_a_claim_whose_run_has_not_ended_holds(built, comms, monkeypatch):
    stand_in(monkeypatch, Launcher())
    handed_in(built)
    claimed(built, "req-1")

    one = decision(driving.drive(ROUND, comms=comms))

    assert one.act == driving.DECLINED and "worker claimed B1" in one.why


def test_a_freeing_mark_after_a_claim_by_hand_frees_that_step_and_no_other(built, comms,
                                                                          monkeypatch):
    stand_in(monkeypatch, Launcher())
    handed_in(built)
    claimed(built, by="planner")
    verdict(built)

    assert main(["mark", ROUND, "B1", "--step", "verify-build", "--worker", "none"]) == 0
    held = decision(driving.drive(ROUND, comms=comms), "fix")
    assert held.act == driving.DECLINED and "planner claimed B1" in held.why

    assert main(["mark", ROUND, "B1", "--step", "fix", "--worker", "none"]) == 0
    freed = decision(driving.drive(ROUND, comms=comms), "fix")
    assert (freed.row, freed.act) == (4, driving.QUEUED), freed.why


def test_a_continuing_end_lets_go_of_its_runs_claim_while_the_open_job_holds_its_step(
        built, comms, monkeypatch):
    stand_in(monkeypatch, Launcher([queue_job("check-1", "running", name=ROUND,
                                              step="verify-build")]))
    handed_in(built)
    claimed(built, "req-1", by="critic", role="checker")
    driving.record_ended(ended("check-1", "verify-build", "req-1", state="continuing"),
                         settings=own.load())

    held = decision(driving.drive(ROUND, comms=comms))
    assert held.act == driving.DECLINED and "job check-1 carries" in held.why

    stand_in(monkeypatch, Launcher())
    freed = decision(driving.drive(ROUND, comms=comms))
    assert (freed.row, freed.act) == (3, driving.QUEUED), freed.why


def test_a_verdict_recorded_while_its_claiming_run_is_open_queues_the_fix_at_its_end(
        built, comms, monkeypatch, capsys):
    stand_in(monkeypatch, Launcher())
    handed_in(built)
    claimed(built, "req-check", by="critic", role="checker")
    verdict(built, record=False)

    # The verb's own wake runs inside the checker's run, its claim still standing.
    assert main(["verdict", ROUND, str(built / "report.md")]) == 0
    assert events(built, "verdict.recorded")
    assert not events(built, driving.DID) and not marks(built, "fix")

    driving.drive_due([ended("c-1", "verify-build", "req-check")], comms=comms)

    [did] = events(built, driving.DID)
    assert (did["row"], did["step"]) == (4, "fix")


def test_a_step_an_open_job_carries_is_left_alone(built, comms, monkeypatch):
    stand_in(monkeypatch, Launcher([queue_job("check-1", "waiting", name=ROUND,
                                              step="verify-build")]))
    handed_in(built)

    one = decision(driving.drive(ROUND, comms=comms))

    assert one.act == driving.DECLINED and "job check-1" in one.why
    assert not events(built, driving.DID)


def test_with_no_launcher_the_rows_decline_and_the_lead_is_told_once(built, comms,
                                                                    monkeypatch):
    stand_in(monkeypatch, installed=False)
    handed_in(built)

    one = decision(driving.drive(ROUND, comms=comms))
    driving.drive(ROUND, comms=comms)

    assert (one.act, one.code) == (driving.TOLD, driving.NO_LAUNCHER)
    assert list(comms.told) == [("drive", ROUND, "", "", driving.NO_LAUNCHER)]
    assert comms.told[("drive", ROUND, "", "", driving.NO_LAUNCHER)].to == ["planner"]
    assert not events(built, driving.DID)


def test_a_launcher_that_cannot_be_read_declines_without_a_tell(built, comms,
                                                               monkeypatch):
    stand_in(monkeypatch, old="it is older than interface 7")
    handed_in(built)

    one = decision(driving.drive(ROUND, comms=comms))

    assert one.act == driving.DECLINED and "the queue was not read" in one.why
    assert comms.told == {}


# -- rows 4 and 5 --------------------------------------------------------------------------

def test_a_fold_first_verdict_queues_a_fix_then_a_re_check_reads_its_report(
        built, comms, git_repo, monkeypatch):
    stand_in(monkeypatch, Launcher())
    handed_in(built)
    verdict(built)

    fix = decision(driving.drive(ROUND, comms=comms), "fix")

    assert (fix.row, fix.act) == (4, driving.QUEUED), fix.why
    [marked] = marks(built, "fix")
    assert marked["queued"] is True and marked["actor"] == driving.ACTOR
    assert driving.fix_passes(folded(built), current(built)) == 1

    type(git_repo)(worktree(built)).commit("src/b.py", "fixed")
    recheck = decision(driving.drive(ROUND, comms=comms))
    assert (recheck.row, recheck.act) == (5, driving.QUEUED), recheck.why
    assert "report.md" in Path(recheck.brief).read_text(encoding="utf-8")


LOAD = "no browser tests; at most 2 test workers"


def test_the_drivers_fix_and_check_briefs_carry_the_machines_load_line(
        built, comms, git_repo, monkeypatch, write_config):
    write_config(ON + f'drive_load_line = "{LOAD}"\n')
    stand_in(monkeypatch, Launcher())
    handed_in(built)
    check = decision(driving.drive(ROUND, comms=comms))
    verdict(built)
    fix = decision(driving.drive(ROUND, comms=comms), "fix")

    for one in (check, fix):
        text = Path(one.brief).read_text(encoding="utf-8")
        section = text.split("## The machine's load line\n\n", 1)[1]
        assert section.startswith(f"This is the load line of the machine your job runs "
                                  f"on, and it holds over any other line above on which "
                                  f"tests you run and with how many workers: {LOAD}\n")


def test_with_no_load_line_set_the_drivers_briefs_carry_none(built, comms, monkeypatch):
    stand_in(monkeypatch, Launcher())
    handed_in(built)
    check = decision(driving.drive(ROUND, comms=comms))
    verdict(built)
    fix = decision(driving.drive(ROUND, comms=comms), "fix")

    for one in (check, fix):
        assert "load line" not in Path(one.brief).read_text(encoding="utf-8")


def test_past_the_fix_passes_the_lead_is_told_and_nothing_queued(built, comms,
                                                                write_config, monkeypatch):
    write_config(ON + "drive_fix_passes = 0\n")
    stand_in(monkeypatch, Launcher())
    handed_in(built)
    verdict(built)

    fix = decision(driving.drive(ROUND, comms=comms), "fix")

    assert (fix.row, fix.act, fix.code) == (4, driving.TOLD, driving.PASSES)
    assert list(comms.told) == [("drive", ROUND, "B1", "fix", driving.PASSES)]
    assert not marks(built, "fix")


# -- the lock, the due set and the verb ----------------------------------------------------

def test_a_round_another_drive_holds_is_put_back(built, comms, monkeypatch):
    stand_in(monkeypatch, Launcher())
    handed_in(built)

    holder = subprocess.Popen(
        [sys.executable, "-c", HOLD, str(driving.drive_lock("proj-a", "a-fix"))],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        assert holder.stdout.readline().strip() == "held"
        held = driving.drive(ROUND, comms=comms)
    finally:
        holder.communicate("", timeout=30)

    assert (held.put_back, held.decisions) == (driving.LOCK, ())
    assert driving.lines(held) == [f"{ROUND}: put back: another drive holds it"]
    assert not events(built, driving.DID)


def test_drive_due_drives_the_rounds_of_the_jobs_ended_up_to_per_tick(
        built, comms, write_config, monkeypatch):
    write_config(ON + "\n[drive]\nper_tick = 1\n")
    stand_in(monkeypatch, Launcher())
    handed_in(built)
    other = {"round": "proj-a/gone", "stage": "B1", "step": "build", "job": "b-2",
             "run": 1, "state": "done"}
    ended = {"round": ROUND, "stage": "B1", "step": "build", "job": "b-1", "run": 1,
             "state": "done"}

    answers = driving.drive_due([ended, other], comms=comms)

    assert [(one["job"], one["answer"]) for one in answers] == [
        ("b-1", driving.DRIVEN), ("b-2", driving.PUT_BACK)]
    assert answers[1]["reason"] == driving.PER_TICK
    assert [e["job"] for e in events(built, driving.ENDED)] == ["b-1"]
    assert events(built, driving.DID)
    due = json.loads(driving.due_file().read_text(encoding="utf-8"))
    assert "proj-a/gone" in due["rounds"] and ROUND not in due["rounds"]


def test_the_drive_verb_exits(built, monkeypatch, capsys, write_config):
    stand_in(monkeypatch, Launcher())
    handed_in(built)

    assert main(["drive", ROUND, "--dry-run"]) == 0
    assert "row 3 would-queue" in capsys.readouterr().out
    assert main(["drive", "no-slash"]) == 2
    write_config("")
    assert main(["drive", ROUND]) == 3
    assert "none of the driver's switches on" in capsys.readouterr().err


# -- drive off -----------------------------------------------------------------------------

def test_with_drive_off_a_verb_drives_nothing(built, write_config, monkeypatch):
    write_config("")
    stand_in(monkeypatch, Launcher())

    handed_in(built, verb=True)

    assert not events(built, driving.DID)
    assert driving.any_on(own.load(), "proj-a") is False


def test_drive_kept_to_other_rounds_leaves_this_one_to_hand(built, write_config, comms,
                                                            monkeypatch):
    write_config(ON + 'drive_rounds = ["another-round", "proj-a/b-fix"]\n')
    stand_in(monkeypatch, Launcher())

    handed_in(built, verb=True)

    assert not events(built, driving.DID) and not marks(built)
    assert driving.drive(ROUND, comms=comms).decisions == ()
    assert comms.told == {}


@pytest.mark.parametrize("named", ["a-fix", ROUND])
def test_drive_kept_to_named_rounds_drives_each_of_them(built, write_config, monkeypatch,
                                                        named):
    write_config(ON + f'drive_rounds = ["another-round", "{named}"]\n')
    stand_in(monkeypatch, Launcher())

    handed_in(built, verb=True)

    [did] = events(built, driving.DID)
    assert (did["row"], did["stage"], did["step"]) == (3, "B1", "verify-build")


def test_with_only_start_when_ready_on_a_verb_commissions_nothing(planned, write_config):
    own_dir = planned()
    finished(own_dir)
    written = [SimpleNamespace(where=SimpleNamespace(project="proj-a",
                                                     slug=SELF_ROUND.partition("/")[2]))]

    driving.after_writes(written, comms=FakeComms())

    assert not [e for e in log.read(log.round_log(own_dir))
                if e["type"] == "build.commissioned" and e["stage"] == "B2"]


def test_a_dry_run_says_a_parked_stage_is_passed_over_with_its_hold(planned, write_config):
    own_dir = planned()
    finished(own_dir)

    [ready] = driving.drive(SELF_ROUND, dry_run=True).decisions

    assert (ready.stage, ready.row, ready.act) == ("B2", 1, driving.WOULD_QUEUE)

    marking.set_hold(SELF_ROUND, "B2", held=True, record=SELF_PTR, by=SELF_LEAD)
    before = log.round_log(own_dir).read_bytes()

    [held] = driving.drive(SELF_ROUND, dry_run=True).decisions

    assert (held.stage, held.step, held.row, held.act) == ("B2", "commission", 1,
                                                           driving.DECLINED)
    assert held.why == (f"B2 is parked: own mark, record {SELF_PTR}; the self-start "
                        "passes it over")
    assert log.round_log(own_dir).read_bytes() == before
    [real] = starting.start_round(SELF_ROUND, by="timer", comms=FakeComms())
    assert real.outcome == starting.PASSED_OVER


def test_the_sweep_reads_the_rounds_only_when_it_is_due(built, comms, monkeypatch):
    stand_in(monkeypatch, Launcher())
    real, reads = driving.open_rounds, []

    def counted(*args, **kwargs):
        reads.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(driving, "open_rounds", counted)
    driving.drive_due((), comms=comms)
    driving.drive_due((), comms=comms)

    assert reads == [1]


def test_with_only_start_when_ready_on_the_notices_sweep_touches_nothing(
        planned, write_config, monkeypatch):
    planned()
    reads = []
    monkeypatch.setattr(driving, "open_rounds", lambda *a, **k: reads.append(1) or [])

    driving.notices_pass(by="timer", settings=own.load(), comms=FakeComms())

    assert reads == [] and not driving.due_file().exists()


# -- row 6 ---------------------------------------------------------------------------------

LANDS = ON + 'land_command = ["moxi", "rounds", "finish", "{round}", "{stage}", "--in", "{worktree}"]\n'


def test_a_finish_ready_is_queued_with_no_brief_and_the_queue_gets_the_land_command(
        built, comms, write_config, monkeypatch):
    check = shlex.join([sys.executable, "-c", "print('the check passed')"])
    write_config(LANDS + f"\n[projects.proj-a]\ncheck = {{ command = {json.dumps(check)} }}\n")
    stand_in(monkeypatch, Launcher())
    handed_in(built)
    verdict(built, "publishable")
    checking.check(ROUND, "B1", by="coder")

    one = decision(driving.drive(ROUND, comms=comms), "finish")

    assert (one.row, one.act, one.brief) == (6, driving.QUEUED, None), one.why
    [marked] = marks(built, "finish")
    assert (marked["queued"], marked["brief"], marked["actor"]) == (True, None,
                                                                    driving.ACTOR)
    [row] = [r for r in step_launch.queue_work() if r["step"] == "finish"]
    assert row["brief"] is None and row["tip"] == tip(built)
    assert row["command"] == ["moxi", "rounds", "finish", ROUND, "B1", "--in",
                              str(worktree(built))]


def test_a_finish_with_land_command_empty_is_left_to_a_person(built, comms, write_config,
                                                            monkeypatch):
    check = shlex.join([sys.executable, "-c", "print('the check passed')"])
    write_config(ON + f"\n[projects.proj-a]\ncheck = {{ command = {json.dumps(check)} }}\n")
    stand_in(monkeypatch, Launcher())
    handed_in(built)
    verdict(built, "publishable")
    checking.check(ROUND, "B1", by="coder")

    driven = driving.drive(ROUND, comms=comms)

    assert not [d for d in driven.decisions if d.step == "finish"]
    assert not marks(built, "finish")


@pytest.mark.parametrize("words, harness", [((), None), (LANDS, " ")],
                         ids=["no-land-command", "empty-harness"])
def test_a_queued_finish_with_no_brief_is_refused_unless_it_can_land(
        built, write_config, words, harness):
    write_config(ON if not words else words)

    with pytest.raises(BadArgument) as refused:
        step_workers.mark(ROUND, "finish", stage="B1", queued=True, harness=harness,
                          by="planner")

    assert ("land_command" if not words else "--harness") in refused.value.reason
    assert not marks(built, "finish")


def test_land_command_s_words_are_filled_for_the_build():
    assert driving.filled_command(["x", "{round}:{slug}", "{stage}", "{worktree}"],
                                  name="p/r", stage="B2", worktree=None) == [
        "x", "p/r:r", "B2", ""]


# -- what next says of the driver ----------------------------------------------------------

def test_next_line_says_the_driver_queued_the_step_then_that_an_end_spent_it(
        built, comms, monkeypatch):
    stand_in(monkeypatch, Launcher())
    handed_in(built)
    driving.drive(ROUND, comms=comms)

    said = next_step.next_line(ROUND, "B1")

    assert (said["step"], said["driver"], said["needs"]) == ("verify-build", True,
                                                             next_step.NEEDS_NONE)
    assert said["line"].endswith("the driver queued it")

    driving.record_ended({"round": ROUND, "stage": "B1", "step": "verify-build",
                          "job": "check-1", "run": 1, "state": "done"},
                         settings=own.load())
    said = next_step.next_line(ROUND, "B1")

    assert (said["driver"], said["needs"]) == (False, next_step.NEEDS_LEAD)
    assert (f"spent at {tip(built)[:7]} by job check-1 (done); the driver queues no "
            f"second job at one tip: commit, or moxi rounds mark {ROUND} B1 --step "
            "verify-build --worker none") in said["line"]


def test_a_reader_that_knows_no_drive_events_folds_the_log_as_it_did(built, comms,
                                                                    monkeypatch):
    stand_in(monkeypatch, Launcher())
    handed_in(built)
    driving.drive(ROUND, comms=comms)
    driving.record_ended({"round": ROUND, "stage": "B1", "step": "verify-build",
                          "job": "check-1", "run": 1, "state": "done"},
                         settings=own.load())
    written = log.read(log.round_log(built))
    known = folded(built)
    for kind in (driving.DID, driving.ENDED):
        monkeypatch.delitem(states._HANDLERS, kind)

    older = states.fold(written)

    assert {one["type"] for one in older.history} >= {driving.DID, driving.ENDED}
    assert older == known


# -- row 1 with drive off and on -------------------------------------------------------------

@pytest.mark.parametrize("drive", [False, True])
def test_the_ready_line_is_today_s_with_drive_off_and_names_the_driver_with_it_on(
        planned, write_config, drive):
    comms = FakeComms()
    own_dir = planned()
    write_config(SELF_START + ("drive = true\n" if drive else ""))
    finished(own_dir)

    [done] = driving.after_finish(SELF_ROUND, "B1", by="finisher", comms=comms)

    [told] = comms.told.values()
    block = done.block
    today = (f"{SELF_ROUND} B2 is commissioned and ready to start: its commission block "
             f"is in {block}; start its builder, or queue it with mark --step build "
             "--queued --brief")
    driven = (f"{SELF_ROUND} B2 is commissioned and ready to build: its commission block "
              f"is in {block}; the driver writes no build brief. Write its slices and "
              "queue it with mark --step build --queued --brief F, or start its builder "
              "(and claim it); the driver takes it from its hand-in: first verification, "
              "fixes, re-checks, landing")
    assert told.text == (driven if drive else today) + SELF_GOES_IN
    assert done.line == told.text


# -- the hand-in at an end ----------------------------------------------------------------

def _build_end(**fields) -> dict:
    row = {**ended("b-1", "build", "req-build"),
           "started": "2026-01-01T00:00:00.000000Z", **fields}
    return row


def test_an_end_with_a_hand_off_file_hands_in_that_file(built, comms, tmp_path, monkeypatch):
    stand_in(monkeypatch, Launcher())
    claimed(built, "req-build")
    handoff = tmp_path / "1.md"
    handoff.write_text("state: left\nleft: the second slice\n", encoding="utf-8")
    (built / "b1-build.md").write_text("# B1\n\n## Hand-in\n\nstate: done\n",
                                       encoding="utf-8")

    driving.drive_due([_build_end(state="continuing", handoff=str(handoff))], comms=comms)

    [one] = events(built, hand_in.HANDED_IN)
    assert (one["state"], one["left"], one["block"]) == ("left", "the second slice",
                                                         hand_in.HAND_OFF)


def test_a_hand_off_with_no_state_line_gives_way_to_the_report_written_after_the_start(
        built, comms, tmp_path, monkeypatch):
    stand_in(monkeypatch, Launcher())
    claimed(built, "req-build")
    handoff = tmp_path / "1.md"
    handoff.write_text("The slice is built and committed.\n", encoding="utf-8")
    (built / "b1-build.md").write_text("# B1\n\n## Hand-in\n\nstate: done\nowed: a deploy\n",
                                       encoding="utf-8")

    driving.drive_due([_build_end(state="done", handoff=str(handoff))], comms=comms)

    [one] = events(built, hand_in.HANDED_IN)
    assert (one["state"], one["owed"], one["block"]) == ("done", "a deploy", hand_in.REPORT)


def test_a_hand_off_with_no_state_line_and_no_report_hands_in_the_end_state(
        built, comms, tmp_path, monkeypatch):
    stand_in(monkeypatch, Launcher())
    claimed(built, "req-build")
    handoff = tmp_path / "1.md"
    handoff.write_text("The slice is built and committed.\n", encoding="utf-8")

    driving.drive_due([_build_end(state="done", handoff=str(handoff))], comms=comms)

    [one] = events(built, hand_in.HANDED_IN)
    assert (one["state"], one["left"], one["owed"], one["block"], one["file"]) == (
        "done", "", "", hand_in.NONE, None)


def test_an_end_with_no_hand_off_hands_in_the_report_written_after_the_start(
        built, comms, monkeypatch):
    stand_in(monkeypatch, Launcher())
    claimed(built, "req-build")
    (built / "b1-build.md").write_text("# B1\n\n## Hand-in\n\nstate: done\nowed: a deploy\n",
                                       encoding="utf-8")

    driving.drive_due([_build_end()], comms=comms)

    [one] = events(built, hand_in.HANDED_IN)
    assert (one["state"], one["owed"], one["block"]) == ("done", "a deploy", hand_in.REPORT)


def test_a_report_older_than_the_start_is_not_the_hand_in_and_the_end_state_is(
        built, comms, monkeypatch):
    stand_in(monkeypatch, Launcher())
    claimed(built, "req-build")
    (built / "b1-build.md").write_text("# B1\n\n## Hand-in\n\nstate: done\n",
                                       encoding="utf-8")

    driving.drive_due([_build_end(state="continuing", started="2999-01-01T00:00:00Z")],
                      comms=comms)

    [one] = events(built, hand_in.HANDED_IN)
    assert (one["state"], one["left"], one["owed"], one["block"], one["file"]) == (
        "left", "", "", hand_in.NONE, None)


def test_a_report_without_a_hand_in_section_leaves_the_end_state(built, comms, monkeypatch):
    stand_in(monkeypatch, Launcher())
    claimed(built, "req-build")
    (built / "b1-build.md").write_text("# B1\n\nstate: done\n", encoding="utf-8")

    driving.drive_due([_build_end(state="failed")], comms=comms)

    [one] = events(built, hand_in.HANDED_IN)
    assert (one["state"], one["block"]) == ("failed", hand_in.NONE)


@pytest.mark.parametrize("fields", [{"state": "removed"}, {"started": None},
                                    {"step": "verify-build"}])
def test_a_removed_or_never_started_or_check_end_hands_in_nothing(built, comms,
                                                                    monkeypatch, fields):
    stand_in(monkeypatch, Launcher())
    claimed(built, "req-build")

    driving.drive_due([_build_end(**fields)], comms=comms)

    assert events(built, hand_in.HANDED_IN) == []


def test_with_every_switch_off_and_no_end_the_due_file_is_not_written(
        built, comms, write_config, monkeypatch):
    write_config("[defaults]\n")
    writes = []
    real = driving._update_due
    monkeypatch.setattr(driving, "_update_due", lambda *a, **k: writes.append(1) or real(*a, **k))

    assert driving.drive_due((), comms=comms) == []

    assert writes == [] and not driving.due_file().exists()


# -- the design rows of a round with a go -------------------------------------------------

@pytest.fixture
def designed(repo, tmp_path, capsys, write_config):
    """The full-flow round of `test_self_start`, frozen and not skipped, with a go
    on its folded state. Returns its folder."""
    from test_self_start import stage_rows

    def plan():
        write_config("")
        opening.open_round(SELF_ROUND, description="a placeholder round", by="planner",
                           flow="full", lead=SELF_LEAD)
        own_dir = tmp_path / "notes" / "rounds" / "a-round"
        (own_dir / "design.md").write_text(design_kit.with_rows(
            design_kit.with_round_line(
                "# A design\n\n```toml rounds\n" + stage_rows() + "\n```\n")),
            encoding="utf-8")
        freezing.freeze(SELF_ROUND, by="scout")
        capsys.readouterr()
        return own_dir

    return plan


def _go_found(own_dir):
    state = folded(own_dir)
    state.started = {"said": "Yes, go.", "record": SELF_PTR,
                     "at": "2026-01-02T12:00:00Z", "n": 1}
    register = states.State()
    return SimpleNamespace(state=state, round_dir=own_dir, register=register,
                           project_lead=None, project="proj-a", slug="a-round",
                           name=SELF_ROUND)


def _sent_back(own_dir, found, verdict_n=None):
    (own_dir / "verify-1.md").write_text("# Check\n\nFold first.\n", encoding="utf-8")
    last_n = max(one["n"] for one in log.read(log.round_log(own_dir)))
    found.state.verdicts.append(states.Verdict(
        n=last_n if verdict_n is None else verdict_n, kind="design", pass_="full",
        verdict="fold-first", step=None,
        design=1, stage=None, head=None, merge_base=None, model=None, by="checker-1",
        report="verify-1.md", sha256=None, findings=(), flags=(), applied=(),
        not_applied=(), actor="checker-1", at="2026-01-03T12:00:00Z"))


def test_the_design_check_is_queued_with_no_worker_named(designed, comms):
    own_dir = designed()

    made = driving._design_rows(SELF_ROUND, _go_found(own_dir),
                                settings=own.load(), dry_run=False, api=comms,
                                say=None)

    [one] = [d for d in made if d.row == 2]
    assert one.act == driving.QUEUED and one.step == "verify-design"
    assert (own_dir / "brief-verify-design.md").is_file()
    queued = step_workers.queued_steps(folded(own_dir))
    assert [q.step for q in queued] == ["verify-design"] and queued[0].worker is None


def test_a_sent_back_design_is_queued_again_with_the_report(designed, comms):
    own_dir = designed()
    found = _go_found(own_dir)
    _sent_back(own_dir, found)

    made = driving._design_rows(SELF_ROUND, found, settings=own.load(),
                                dry_run=False, api=comms, say=None)

    [one] = [d for d in made if d.row == 7]
    assert one.act == driving.QUEUED
    assert "verify-1.md" in Path(one.brief).read_text(encoding="utf-8")
    assert events(own_dir, going.TRY)[-1]["how"] == "queue"


def test_standing_says_the_design_is_to_be_checked_and_sent_back(designed, comms):
    own_dir = designed()
    found = _go_found(own_dir)

    assert standing.of(found.state, SELF_ROUND, own_dir) == [
        "design to be checked, nobody on it"]
    _sent_back(own_dir, found)
    assert standing.of(found.state, SELF_ROUND, own_dir) == [
        "the check sent the design back"]


def test_after_two_returns_the_lead_is_told_and_no_job_is_queued(designed, comms):
    own_dir = designed()
    found = _go_found(own_dir)
    for number in (2, 3):
        log.append(log.round_log(own_dir), going.TRY,
                   {"step": "design", "number": number, "how": "queue"}, by="driver")
    fresh = folded(own_dir)
    fresh.started = found.state.started
    found.state = fresh
    _sent_back(own_dir, found, verdict_n=2)

    made = driving._design_rows(SELF_ROUND, found, settings=own.load(),
                                dry_run=False, api=comms, say=None)

    [one] = [d for d in made if d.row == 7]
    assert one.act == driving.TOLD and one.code == "design-returns"
    assert comms.told


def _claim(own_dir, step, session):
    log.append(log.round_log(own_dir), "step.claimed",
               {"step": step, "role": None, "session": session, "act": session,
                "harness": None, "sole": False}, by=session)


def _go_mark(own_dir):
    """The marks a real go leaves: its design `step.worker` for the queue and
    its try, then the designer's claim."""
    (own_dir / "brief-design.md").write_text("# Brief\n", encoding="utf-8")
    state = folded(own_dir)
    mark = going.worker_mark(state, "design", brief=own_dir / "brief-design.md")
    log.append(log.round_log(own_dir), mark.type, dict(mark.fields), by="go")
    tried = going.tried("design", "queue", number=1)
    log.append(log.round_log(own_dir), tried.type, dict(tried.fields), by="go")
    _claim(own_dir, "design", "designer-1")


def _found(own_dir, verdicts=()):
    found = _go_found(own_dir)
    found.state = folded(own_dir)
    found.state.started = {"said": "Yes, go.", "record": SELF_PTR,
                           "at": "2026-01-02T12:00:00Z", "n": 1}
    found.state.verdicts.extend(verdicts)
    return found


def _verdict(own_dir, design):
    """Record a sent-back design verdict through the log, as a real verdict is."""
    report = own_dir / f"verify-{design}.md"
    report.write_text(
        "# Check\n\nFold first.\n\n```toml rounds\n"
        'kind = "design"\nverdict = "fold-first"\npass = "full"\n'
        f'by = "checker-{design}"\nmodel = "a-model"\ndesign = {design}\n'
        'exists = "searched"\n```\n', encoding="utf-8")
    verdicts.record(SELF_ROUND, report, by=f"checker-{design}")
    return folded(own_dir).verdicts[-1]


def _rows(found, own_dir, comms):
    return driving._design_rows(SELF_ROUND, found, settings=own.load(),
                                dry_run=False, api=comms, say=None)


def test_the_whole_course_from_a_real_go(designed, comms):
    own_dir = designed()
    _go_mark(own_dir)

    found = _found(own_dir)
    [one] = [d for d in _rows(found, own_dir, comms) if d.row == 2]
    assert one.act == driving.QUEUED
    # The checker's brief claims as `next` prints it and names the designer.
    brief = (own_dir / "brief-verify-design.md").read_text(encoding="utf-8")
    assert "--role checker" in brief and "designer-1" in brief
    assert standing.of(_found(own_dir).state, SELF_ROUND, own_dir) == [
        "design to be checked, it is marked for the queue"]

    _claim(own_dir, "verify-design", "checker-1")
    first = _verdict(own_dir, 1)
    found = _found(own_dir)
    assert [one.n for one in found.state.verdicts] == [first.n]
    [one] = [d for d in _rows(found, own_dir, comms) if d.row == 7]
    assert one.act == driving.QUEUED and "verify-1.md" in Path(one.brief).read_text(
        encoding="utf-8")

    _claim(own_dir, "design", "designer-2")
    design = own_dir / "design.md"
    design.write_text(design.read_text(encoding="utf-8") + "\nA second pass.\n",
                      encoding="utf-8")
    freezing.freeze(SELF_ROUND, by="designer-2")
    found = _found(own_dir)
    [one] = [d for d in _rows(found, own_dir, comms) if d.row == 2]
    assert one.act == driving.QUEUED

    _claim(own_dir, "verify-design", "checker-2")
    second = _verdict(own_dir, 2)
    found = _found(own_dir)
    assert [one.n for one in found.state.verdicts] == [first.n, second.n]
    made = _rows(found, own_dir, comms)
    [one] = [d for d in made if d.row == 7]
    assert one.act == driving.TOLD and one.code == "design-returns"
    assert [key for key in comms.told if key[-1] == "design-returns"]
    made = _rows(found, own_dir, comms)
    assert not [d for d in made if d.row == 7 and d.act == driving.QUEUED]


@pytest.mark.parametrize("ended_state", ["failed", "removed", "done"])
def test_a_check_job_that_ends_with_no_verdict_is_asked_for_twice_then_told(
        repo, tmp_path, capsys, comms, write_config, monkeypatch, ended_state):
    own_dir = _disk_go_round(repo, tmp_path, capsys, write_config)
    write_config("[projects.proj-a]\nstart_when_ready = false\n")
    launcher = stand_in(monkeypatch, Launcher([]))

    def row2():
        made = driving.drive(SELF_ROUND, comms=comms)
        return [d for d in made.decisions if d.row == 2]

    def asked():
        return [one for one in events(own_dir, going.TRY)
                if one.get("step") == "verify-design"]

    def queued_marks():
        return [one for one in events(own_dir, step_workers.EVENT)
                if one.get("step") == "verify-design"]

    [one] = row2()
    assert one.act == driving.QUEUED and len(asked()) == 1 and len(queued_marks()) == 1
    launcher.jobs = [queue_job("check-1", ended_state, name=SELF_ROUND, stage=None,
                               step="verify-design")]
    [one] = row2()
    assert one.act == driving.QUEUED and len(asked()) == 2 and len(queued_marks()) == 2
    launcher.jobs = [*launcher.jobs, queue_job("check-2", ended_state,
                                               name=SELF_ROUND, stage=None,
                                               step="verify-design")]
    [one] = row2()
    assert one.act == driving.TOLD and one.code == "design-checks"
    assert len(asked()) == 2 and len(queued_marks()) == 2
    assert [key for key in comms.told if key[-1] == "design-checks"]
    for _ in range(2):
        row2()
    assert len(asked()) == 2 and len(queued_marks()) == 2
    assert len([key for key in comms.told if key[-1] == "design-checks"]) == 1

    design = own_dir / "design.md"
    design.write_text(design.read_text(encoding="utf-8") + "\nA second pass.\n",
                      encoding="utf-8")
    freezing.freeze(SELF_ROUND, by="designer-2")
    [one] = row2()
    assert one.act == driving.QUEUED and len(asked()) == 3 and len(queued_marks()) == 3


def test_a_named_worker_mark_still_holds_the_design(designed, comms):
    own_dir = designed()
    _go_mark(own_dir)
    log.append(log.round_log(own_dir), step_workers.EVENT,
               {"step": "design", "stage": None, "role": None, "worker": "coder-9",
                "queued": False, "brief": None, "brief_sha256": None, "harness": None},
               by="lead-1")
    _verdict(own_dir, 1)
    found = _found(own_dir)

    [one] = [d for d in _rows(found, own_dir, comms) if d.row == 7]
    assert one.act == driving.DECLINED and "coder-9" in one.why


def _disk_go_round(repo, tmp_path, capsys, write_config):
    """An idea round with its go in its log, its design folded, as the driver
    reads it from disk."""
    from test_self_start import stage_rows

    write_config("")
    opening.open_round(SELF_ROUND, description="a placeholder round", by="planner",
                       flow="full", lead=SELF_LEAD, idea=ideas.PERSON)
    own_dir = tmp_path / "notes" / "rounds" / "a-round"
    (own_dir / "design.md").write_text(design_kit.with_rows(
        design_kit.with_round_line(
            "# A design\n\n```toml rounds\n" + stage_rows() + "\n```\n")),
        encoding="utf-8")
    state = folded(own_dir)
    log.append(log.round_log(own_dir), "round.started",
               {"said": "Yes, go.", "record": SELF_PTR, "flow": state.flow,
                "steps": state.steps}, by="go")
    _go_mark(own_dir)
    freezing.freeze(SELF_ROUND, by="designer-1")
    capsys.readouterr()
    return own_dir


def test_a_fold_wakes_the_design_check_and_the_sweep_finds_a_go_round(
        repo, tmp_path, capsys, comms, write_config):
    own_dir = _disk_go_round(repo, tmp_path, capsys, write_config)

    assert "fold" in __import__("moxi_rounds.cli", fromlist=["_WAKES_DRIVER"])._WAKES_DRIVER
    driving.after_writes([SimpleNamespace(
        where=SimpleNamespace(project="proj-a", slug="a-round"))], comms=comms)
    assert "verify-design" in [q.step for q in step_workers.queued_steps(
        folded(own_dir))]
    assert SELF_ROUND in driving.open_rounds(own.load(), say=lambda _line: None)


def test_an_off_written_for_start_when_ready_stops_only_the_self_start(
        repo, tmp_path, capsys, comms, write_config):
    own_dir = _disk_go_round(repo, tmp_path, capsys, write_config)
    write_config("[projects.proj-a]\nstart_when_ready = false\n")

    made = driving.drive(SELF_ROUND, comms=comms)
    assert [d.row for d in made.decisions if d.act == driving.QUEUED] == [2]


def test_the_checkers_brief_says_no_designer_session_where_none_is_on_record(
        designed, comms):
    own_dir = designed()
    found = _go_found(own_dir)

    _rows(found, own_dir, comms)

    brief = (own_dir / "brief-verify-design.md").read_text(encoding="utf-8")
    assert "No designer session is on record" in brief
    assert brief.startswith(
        f"First command: `moxi rounds claim {SELF_ROUND} --step verify-design "
        "--role checker`.")
