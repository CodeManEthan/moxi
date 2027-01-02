"""One batch of a queue project: the candidate built from the members' joined tips, the
ejections (a conflict, a commit hook, the publishing scan), the check and the read, the
landing re-read under the finish lock, the fast-forward of the target, each member's
records and finish, and a lander killed midway."""

from __future__ import annotations

import dataclasses
import json
import shlex
import subprocess
import sys
import threading
import time
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import modules, terminal, times as moxi_times
from test_finish import ignored_file_in, kept_write_locked

from moxi_rounds import (batching, check_line, checking, ci, commissioning, dropping,
                         finishing, joining, lander, log, opening, places, queue_ci,
                         queue_file, queue_log, queue_view, settings, telling, verdicts, write)
from moxi_rounds import state as states
from moxi_rounds.cli import main
from moxi_rounds.errors import Refused, Unmet

CANCEL_LANDED_CI = ('ci = { workflows = ["ci.yml", { path = "queue.yml", '
                    'jobs = ["gate"], reads_candidates = true }], local = "none", '
                    'cancel_landed_runs = true }')
ROUND = "proj-a/a-round"
OTHER = "proj-a/b-round"
FULL = shlex.join([sys.executable, "-c", "print('the full check')"])
SCOPED = shlex.join([sys.executable, "-c", "import sys; print(sys.argv)", "--base",
                     "{base}"])
MOVE_CI = ('ci = { workflows = ["ci.yml"], local = "none", move = { '
           'jobs = ["mac *"], label = "hosted", slots = 5, after_s = 1200, '
           'to = "other", route = ["tool", "route"], '
           'unroute = ["tool", "unroute"] } }')


@pytest.fixture(autouse=True)
def no_lander_process(monkeypatch):
    """`queue`, `next` and `finish` start no lander process here: one started would
    outlive the test and change the queue it reads."""
    monkeypatch.setattr(lander, "start", lambda repo, *, env=None, spawn=None: lander.Started(
        "session", lander.log_file(repo)))


class FakeCi:
    """The candidate's CI: what it reads (`word` for a commit pushed as a candidate, by
    its run 101, `main_word` for any other, by run 201, `words` by commit, and
    `landed_word`, when set, for the target's head as `main_of()` gives it, by run 202;
    `read_full`, the target's full run, reads `full_word` by run 303 where it is set and
    else the same, each commit it reads kept in `full_reads`), what a push says
    (`refusal` for every push, or `refuse_push(commit, ref)` for one; None for a push
    that goes), the local run's exit code (`local_code`, or
    `local_codes` by commit), and a red run's failures (`failed`, or `failed_at` by
    commit), each commit they are read at kept in `failure_reads`. While `going`, when
    set, reads true, the run is unfinished as GitHub sees it: a rerun is refused
    "already running" and a failure log read raises `ci.ReadFailed`; each rerun asked
    for is kept in `reruns` either way. With `red_holding` set to a path, a candidate
    with no word of its own reads red when its commit holds that path, else green. A
    carry's check of its merge (`check`) exits `check_code`, or `check_codes` by tip, and
    ends as `check_ended` says, or raises `check_line.NotFree` with `check_refusal`; each
    call is kept in `checks`, as `local`'s wait limit is in `local_waits`. Its start in
    the background (`start_check`, `start_local`) runs the same call in a
    `queue_ci.Background`, its place kept in the call's record as `place`: while
    `check_gate` is set to an event the run waits for it (at most `GATE_S`, and ends at
    once when it is ended), else it has ended when the start returns. A local check's
    start (`start_local`) waits so for `local_gate` alone, as a run waiting for its place
    or, with `local_begun`, as one whose command has begun (its tip kept in `begun`),
    which, when ended, gives `local_stopped_code` as its exit; each tip it starts at is
    kept in `local_starts`. A local run asked for in this thread while `local_gate` is
    shut fails the test: a pass would wait for it. The bound each
    rerun, failure log and removal is given is kept in `bounds`, by its kind, and a
    failure log raises `queue_ci.RanOut` while `log_ran_out` is set."""

    #: Far over what a few passes take on a slow, full machine: a gate that runs out
    #: ends its run as if it had been let go.
    GATE_S = 180.0

    def __init__(self):
        self.word = ci.GREEN
        self.main_word = ci.GREEN
        self.landed_word: str | None = None
        self.main_of = None
        self.words: dict[str, str] = {}
        self.refusal: str | None = None
        self.refuse_push = None
        self.local_code = 0
        self.local_codes: dict[str, int] = {}
        self.local_refusal: str | None = None
        self.failed: list[dict] = []
        self.failed_at: dict[str, list[dict]] = {}
        self.pushes: list[tuple[str, str]] = []
        self.removed: list[str] = []
        self.reruns: list[tuple[tuple[str, ...], bool]] = []
        self.rerun_refusal: str | None = None
        #: What `red_jobs` gives, each read as `(commit, reruns asked before it)`, and
        #: the words it fails with instead.
        self.red_jobs_found: list[dict] = []
        self.red_job_reads: list[tuple[str, int]] = []
        self.red_jobs_refusal: str | None = None
        self.job_reruns: list[tuple[str, str]] = []
        self.job_rerun_refusal: str | None = None
        self.jobs: list[dict] = []
        self.cancels: list[tuple[str, ...]] = []
        self.cancelled_runs: set[str] = set()
        self.cancel_refusal: str | None = None
        self.locals: list[str] = []
        self.local_values: list[dict] = []
        self.full_reads: list[str] = []
        self.full_word: str | None = None
        self.full_run_ids: dict[str, str] = {}
        self.full_read_fails = False
        self.workflows: tuple[dict, ...] = ()
        self.failure_reads: list[str] = []
        self.going = None
        self.red_holding: str | None = None
        self.check_code = 0
        self.check_codes: dict[str, int] = {}
        self.check_ended = "exit"
        self.check_refusal: str | None = None
        self.checks: list[dict] = []
        self.local_waits: list[float | None] = []
        self.check_gate = None
        self.local_gate = None
        self.local_begun = False
        self.local_stopped_code = -15
        self.begun: list[str] = []
        self.local_starts: list[str] = []
        self.started: list[queue_ci.Background] = []
        self.bounds: list[tuple[str, float | None]] = []
        self.log_ran_out = False
        self.move_checks: dict[str, queue_ci.MoveCheck] = {}
        self.move_check_calls: list[str] = []
        self.move_check_refusal: str | None = None
        self.move_wait_result = True
        self.move_wait_jobs: list[dict] = []
        self.move_wait_refusal: str | None = None
        self.routes: list[str] = []
        self.route_refusal: str | None = None
        self.unroute_refusal: str | None = None

    def _going(self, run: str) -> bool:
        return (self.going is not None and self.going()
                and run not in self.cancelled_runs)

    def push(self, place, commit, ref):
        self.pushes.append((commit, ref))
        if self.refusal is not None:
            return queue_ci.Said(1, self.refusal)
        refused = None if self.refuse_push is None else self.refuse_push(commit, ref)
        if refused is not None:
            return queue_ci.Said(1, refused)
        return queue_ci.Said(0, "")

    def remove(self, place, ref, *, timeout_s=None):
        self.bounds.append(("remove", timeout_s))
        self.removed.append(ref)
        return queue_ci.Said(0, "")

    def check(self, place, argv, values, *, timeout_s, memory_mib=None, workers=None,
              alone=False, wait_s=None, record=None):
        if record is None:
            self.checks.append({"argv": list(argv), "values": dict(values),
                                "timeout_s": timeout_s, "memory_mib": memory_mib,
                                "workers": workers, "alone": alone, "wait_s": wait_s})
        if self.check_refusal is not None:
            raise check_line.NotFree(self.check_refusal, timed_out=True)
        code = self.check_codes.get(values["tip"], self.check_code)
        return queue_ci.HeldRun(tuple(argv), code, self.check_ended, 2.5,
                                str(place / "carry.log"), {"check_lock": 1})

    def _background(self, place, argv, run, *, on_done=None, gate=None, stopped=None):
        def call(running):
            if gate is not None:
                deadline = time.monotonic() + self.GATE_S
                while not gate.wait(0.02) and time.monotonic() < deadline:
                    if running.stopped:
                        if stopped is not None:
                            return stopped()
                        raise queue_ci.Ended("the run was ended while it waited")
            return run()

        started = queue_ci.Background(place, argv, call, on_done=on_done)
        self.started.append(started)
        if gate is None:
            started.wait(self.GATE_S)
        return started

    def start_check(self, place, argv, values, *, timeout_s, memory_mib=None,
                    workers=None, alone=False, wait_s=None, command_env=None,
                    on_done=None):
        record = len(self.checks)
        self.checks.append({})
        started = self._background(
            place, argv, lambda: self.check(
                place, argv, values, timeout_s=timeout_s, memory_mib=memory_mib,
                workers=workers, alone=alone, wait_s=wait_s, record=record),
            on_done=on_done, gate=self.check_gate)
        self.checks[record].update({"argv": list(argv), "values": dict(values),
                                    "timeout_s": timeout_s, "memory_mib": memory_mib,
                                    "workers": workers, "alone": alone, "wait_s": wait_s,
                                    "place": place, "command_env": command_env})
        return started

    def start_local(self, place, values, *, wait_s=None, command_env=None,
                    on_done=None):
        tip = values["tip"]
        self.local_starts.append(tip)
        stopped = None
        if self.local_begun:
            self.begun.append(tip)
            code = self.local_stopped_code

            def stopped():
                return queue_ci.Local(("ci-local", tip), code, 0.1,
                                      str(place / "local.log"), {"check_lock": 1})
        return self._background(
            place, ("ci-local", tip), lambda: self.local(place, values, wait_s=wait_s),
            on_done=on_done, gate=self.local_gate, stopped=stopped)

    def local(self, place, values, *, wait_s=None):
        if (self.local_gate is not None and not self.local_gate.is_set()
                and threading.current_thread() is threading.main_thread()):
            raise AssertionError("a lander pass waited for a local check")
        self.local_waits.append(wait_s)
        self.locals.append(values["tip"])
        self.local_values.append(dict(values))
        if self.local_refusal is not None:
            raise check_line.NotFree(self.local_refusal, timed_out=True)
        return queue_ci.Local(("ci-local", values["tip"]),
                              self.local_codes.get(values["tip"], self.local_code), 0.5,
                              str(place / "local.log"), {"check_lock": 1})

    def read(self, place, commit):
        if self.landed_word is not None and self.main_of is not None \
                and commit == self.main_of() and commit not in self.words:
            going = ("202",) if self._going("202") else ()
            return queue_ci.Read(self.landed_word, ("202",), self.workflows,
                                 going=going)
        candidate = any(pushed == commit and "queue-" in ref for pushed, ref in self.pushes)
        runs = ("101",) if candidate else ("201",)
        if commit in self.words:
            going = runs if self._going(runs[0]) else ()
            return queue_ci.Read(self.words[commit], runs, self.workflows, going=going)
        if candidate and self.red_holding is not None:
            holds = subprocess.run(
                ["git", "-C", str(place), "cat-file", "-e", f"{commit}:{self.red_holding}"],
                capture_output=True, check=False).returncode == 0
            word = ci.RED if holds else ci.GREEN
            going = runs if self._going(runs[0]) else ()
            return queue_ci.Read(word, runs, self.workflows, going=going)
        going = runs if self._going(runs[0]) else ()
        return queue_ci.Read(self.word if candidate else self.main_word, runs,
                             self.workflows, going=going)

    def read_batch(self, place, commit, ref):
        assert (commit, ref) in self.pushes
        return self.read(place, commit)

    def read_full(self, place, commit):
        self.full_reads.append(commit)
        if self.full_read_fails:
            raise ci.ReadFailed(["gh", "run", "list"], "exited 1: no network")
        if self.full_word is not None:
            run = self.full_run_ids.get(commit, "303")
            going = (run,) if self._going(run) else ()
            return queue_ci.Read(self.full_word, (run,), self.workflows, going=going)
        read = FakeCi.read(self, place, commit)
        run = self.full_run_ids.get(commit)
        return read if run is None else queue_ci.Read(
            read.word, (run,), read.workflows, read.status_argv, read.ids_argv,
            read.jobs_argvs, read.running, read.going, read.waiting,
            read.workflow_runs, read.cancelling)

    def failures(self, place, commit, read, *, timeout_s=None):
        self.bounds.append(("failures", timeout_s))
        self.failure_reads.append(commit)
        if self.log_ran_out:
            raise queue_ci.RanOut(["gh", "run", "view", "--log-failed"], "gave no answer")
        if any(self._going(str(run)) for run in read.runs):
            raise ci.ReadFailed(["gh", "run", "view", "--log-failed"], "exited 1")
        return [dict(one) for one in self.failed_at.get(commit, self.failed)]

    def rerun(self, place, runs, *, failed, timeout_s=None):
        self.bounds.append(("rerun", timeout_s))
        self.reruns.append((tuple(runs), failed))
        if self.rerun_refusal is not None:
            return queue_ci.Said(1, self.rerun_refusal)
        if any(self._going(str(run)) for run in runs):
            return queue_ci.Said(1, f"run {runs[0]} cannot be rerun; This workflow is "
                                 "already running")
        self.cancelled_runs.difference_update(str(run) for run in runs)
        return queue_ci.Said(0, "")

    def latest_jobs(self, place, commit, runs):
        return [dict(one) for one in self.jobs if str(one.get("run")) in set(runs)]

    def red_jobs(self, place, commit, read, *, timeout_s=None):
        self.red_job_reads.append((commit, len(self.reruns)))
        if self.red_jobs_refusal is not None:
            raise ci.ReadFailed(["gh", "api", "jobs"], self.red_jobs_refusal)
        return [dict(one) for one in self.red_jobs_found]

    def move_check(self, place, commit, read, now_s):
        self.move_check_calls.append(commit)
        if self.move_check_refusal is not None:
            raise ci.ReadFailed(("move read",), self.move_check_refusal)
        return self.move_checks.get(commit, queue_ci.MoveCheck())

    def route(self, place, *, undo=False):
        kind = "unroute" if undo else "route"
        self.routes.append(kind)
        refusal = self.unroute_refusal if undo else self.route_refusal
        return queue_ci.Said(1, refusal) if refusal is not None else queue_ci.Said(0, "")

    def wait_moved(self, place, commit, runs, jobs):
        if self.move_wait_refusal is not None:
            raise ci.ReadFailed(("jobs",), self.move_wait_refusal)
        return self.move_wait_result, [dict(one) for one in self.move_wait_jobs]

    def rerun_job(self, place, run, job, *, timeout_s=None):
        self.bounds.append(("rerun job", timeout_s))
        self.job_reruns.append((run, job))
        if self.job_rerun_refusal is not None:
            return queue_ci.Said(1, self.job_rerun_refusal)
        return queue_ci.Said(0, "")

    def cancel(self, place, runs, *, timeout_s=None):
        self.bounds.append(("cancel", timeout_s))
        self.cancels.append(tuple(runs))
        if self.cancel_refusal is not None:
            return queue_ci.Said(1, self.cancel_refusal)
        self.cancelled_runs.update(str(run) for run in runs)
        return queue_ci.Said(0, "")


@pytest.fixture
def repo(git_repo, tmp_path):
    from moxi import cli

    assert cli.main(["projects", "add", "proj-a", "--root", str(git_repo.root)]) == 0
    assert cli.main(["projects", "set", "proj-a", "--notes-root",
                     str(tmp_path / "notes")]) == 0
    git_repo.git("config", "user.name", "coder")
    git_repo.git("config", "user.email", "coder@example.test")
    return git_repo


@pytest.fixture
def configure(write_config):
    def write(ci_table: str = 'ci = { workflows = ["ci.yml"], local = "none" }') -> None:
        write_config(f"[projects.proj-a]\nland = \"queue\"\n"
                     f"check = {{ command = {json.dumps(FULL)}, "
                     f"scoped = {json.dumps(SCOPED)} }}\n{ci_table}\n")

    write()
    return write


def round_log_of(tmp_path: Path, name: str) -> Path:
    return log.round_log(tmp_path / "notes" / "rounds" / name.split("/")[1])


@pytest.fixture
def ready(repo, configure, capsys, tmp_path):
    """`ready(name, branch, file, text)`: B1 of the round `name` opened, declared,
    commissioned, its branch reset to `base` when given, one commit writing `text` to
    `file` (none when `file` is None), checked, verified and joined. Seed the passing
    check result unless `run_check` asks for the whole command. Return the worktree's
    repo."""

    def make(name: str = ROUND, branch: str = "work", file: str | None = "work.txt",
             text: str | None = None, *, joins: bool = True, base: str | None = None,
             run_check: bool = False):
        opening.open_round(name, description="a placeholder round", by="planner",
                           flow="fix")
        path = round_log_of(tmp_path, name)
        log.append(path, "stage.declared",
                   {"id": "B1", "repo": "proj-a", "branch": branch, "after": []},
                   by="planner")
        made = commissioning.commission(name, "B1", builder="coder", by="planner")
        tree = type(repo)(made.worktree)
        if base is not None:
            tree.git("reset", "-q", "--hard", base)
        tip = (tree.rev() if file is None else
               tree.commit(file, text if text is not None else f"the work of {name}"))
        if run_check:
            checking.check(name, "B1", by="coder")
        else:
            conf = settings.load()
            declared = checking.as_written(conf, made.repo)
            assert declared is not None
            argv = checking.scoped(conf, made.repo) or checking.declared(conf, made.repo)
            assert argv is not None
            merge_base = tree.git("merge-base", made.target, tip)
            log.append(path, checking.RAN, {
                "stage": "B1", "step": checking.CHECK, "commit": tip,
                "merge_base": merge_base, "declared": checking.recorded_argv(declared),
                "argv": checking.recorded_argv(checking.fill_base(argv, merge_base)),
                "exit_code": 0,
            }, by="coder")
        report = path.parent / "build-report-B1.md"
        report.write_text("# report\n\n```toml rounds\n" + "\n".join([
            'kind = "build"', 'switches = "none"', 'verdict = "publishable"', 'pass = "full"',
            'by = "critic"', 'model = "a-model"', 'stage = "B1"',
            f'head = "{tip}"']) + "\n```\n", encoding="utf-8")
        verdicts.record(name, report, by="critic")
        if joins:
            joining.join(name, "B1", by="coder")
        capsys.readouterr()
        return tree

    return make


@pytest.fixture
def fake():
    """A `FakeCi`; afterwards every check it started in the background is let go and
    waited for, and the lander forgets the carry's and local checks it holds, the runs it
    holds in the check line and the tags it knows."""
    made = FakeCi()
    yield made
    for gate in (made.check_gate, made.local_gate):
        if gate is not None:
            gate.set()
    for started in made.started:
        started.wait(FakeCi.GATE_S)
    batching._CARRYING.clear()
    batching._KNOWN_TAGS.clear()
    batching._LOCAL_CHECKS.clear()
    batching._IN_LINE.clear()


@pytest.fixture
def lander_pass(fake):
    """`lander_pass(now)`: one pass of the lander, the clock reading `now`; the lines it
    said."""
    said: list[str] = []

    def run(now: float = 0.0) -> list[str]:
        start = len(said)
        batching.step("proj-a", candidate_ci=fake, comms=None, say=said.append,
                      clock=lambda: now, lock_wait_s=0)
        return said[start:]

    return run


def through(fake, lander_pass, now: float = 0.0) -> list[str]:
    """One lander pass and, when it started a carry's check, the next pass too, which
    reads that check's end first. The lines they said."""
    started = len(fake.started)
    said = list(lander_pass(now) or [])
    if len(fake.started) > started:
        said += list(lander_pass(now) or [])
    return said


def events(tmp_path: Path, name: str, kind: str) -> list[dict]:
    return [one for one in log.read_round(round_log_of(tmp_path, name))
            if one["type"] == kind]


def queue() -> queue_file.Queue:
    return queue_file.read("proj-a")


def busy_round(holder, name: str = ROUND):
    """Hold `name`'s round lock until the returned process's stdin is closed."""
    project, slug = name.split("/")
    return holder(write.round_lock(project, slug))


def release_busy(process) -> None:
    process.stdin.close()
    process.wait(timeout=30)


def forget_targets() -> None:
    """Take the recorded target out of every batch in the queue's file, as a file
    written before batches recorded one reads."""
    path = queue_file.queue_file("proj-a")
    kept = []
    for line in path.read_text(encoding="utf-8").splitlines():
        event = json.loads(line)
        if event.get("event") == queue_file.BATCH:
            event.pop("target", None)
        kept.append(json.dumps(event))
    path.write_text("\n".join(kept) + "\n", encoding="utf-8")


def read_waits(name: str = ROUND) -> list[dict]:
    """The queue's round-lock wait events of `name`'s reads, oldest first."""
    return [one for one in queue().events
            if one.get("event") == queue_file.LOCK_WAIT
            and one.get(write.ROUND) == name and one.get("action") == "read"]


def back_from(tmp_path: Path, name: str, batch: str) -> str:
    """The member's standing as its round's log reads it, which must be queued again
    after `batch` ended without it; the line `next` says."""
    standing = queue_log.standing(
        states.fold(log.read_round(round_log_of(tmp_path, name))), "B1")
    assert standing.queued and standing.last == queue_log.REQUEUED
    assert standing.fields["batch"] == batch
    return standing.line()


def rebuilt_after(tmp_path: Path, name: str, batch: str) -> bool:
    """Whether the member's round log says it went back to waiting when `batch` ended
    and was then taken into the batch built in the same pass."""
    found = [(one["type"], one.get("batch")) for one in log.read_round(
        round_log_of(tmp_path, name)) if one["type"].startswith("queue.")]
    return (found[-2] == (queue_log.REQUEUED, batch)
            and found[-1][0] == "queue.batch" and found[-1][1] != batch)


# -- take --------------------------------------------------------------------------------

def join_event(name: str, *, urgent: bool = False) -> dict:
    return {"event": queue_file.JOIN, "round": name, "stage": "B1", "tip": "a" * 40,
            "urgent": urgent}


def test_urgent_members_are_taken_alone_and_even_while_the_queue_is_paused():
    found = queue_file.fold("proj-a", [join_event("p/one"), join_event("p/two", urgent=True),
                                       {"event": queue_file.PAUSED, "reason": "a pause"}])
    assert [one.name for one in batching.take(found)] == ["p/two"]
    found = queue_file.fold("proj-a", [join_event("p/one"),
                                       {"event": queue_file.PAUSED, "reason": "a pause"}])
    assert batching.take(found) == []
    found = queue_file.fold("proj-a", [join_event("p/one"), join_event("p/two")])
    assert [one.name for one in batching.take(found)] == ["p/one", "p/two"]


def test_while_paused_a_group_with_no_urgent_member_keeps_no_urgent_member_waiting(
        repo, ready, fake, lander_pass):
    ready()
    ready(OTHER, branch="other", file="other.txt")
    lander_pass()
    batch = queue().running()
    queue_file.append("proj-a", {
        "event": queue_file.BATCH, "state": queue_file.ENDED, "id": batch.id,
        "why": batching.SPLIT_WHY, "regroups": [[list(one)] for one in batch.members]})
    queue_file.append("proj-a", {"event": queue_file.PAUSED, "reason": "a pause"})
    urgent = "proj-a/c-round"
    ready(urgent, branch="third", file="third.txt", joins=False)
    joining.join(urgent, "B1", by="coder", urgent=True)
    lander_pass()
    assert [one[:2] for one in queue().running().members] == [(urgent, "B1")]
    assert len(queue().regrouped()) == 2


# -- a batch that lands ------------------------------------------------------------------

def test_a_lone_member_lands_by_a_fast_forward_and_is_finished_as_found(
        repo, ready, fake, lander_pass, tmp_path):
    tree = ready(run_check=True)
    tip, before = tree.rev(), repo.rev("main")
    lander_pass()
    batch = queue().running()
    assert batch is not None and batch.branch == f"queue-{before[:12]}-1"
    assert fake.pushes == [(batch.candidate, batch.branch)]
    assert events(tmp_path, ROUND, "queue.batch")[-1]["candidate"] == batch.candidate

    lander_pass()
    assert repo.rev("main") == batch.candidate
    assert repo.git("rev-list", "--parents", "-n1", "main").split()[1:] == [before, tip]
    action = events(tmp_path, ROUND, finishing.ACTION)[-1]
    assert (action["state"], action["landing"], action["target_before"]) == (
        finishing.FOUND, batch.candidate, before)
    assert events(tmp_path, ROUND, finishing.DONE)[-1]["tip"] == tip
    read = events(tmp_path, ROUND, ci.READ)[-1]
    assert (read["commit"], read["candidate"], read["batch"], read["reading"]) == (
        tip, batch.candidate, batch.id, ci.GREEN)
    assert events(tmp_path, ROUND, "queue.landed")[-1]["landing"] == batch.candidate
    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert queue().running() is None and fake.removed == [batch.branch]
    assert repo.git("branch", "--list", batch.branch) == ""


def test_a_landed_member_records_what_its_finish_left(repo, ready, fake, lander_pass,
                                                      tmp_path):
    tree = ready()
    tip = tree.rev()
    ignored_file_in(repo, tree)
    lander_pass()
    said = lander_pass()

    assert events(tmp_path, ROUND, finishing.DONE)[-1]["tip"] == tip
    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    found = events(tmp_path, ROUND, finishing.KEPT)
    assert [(one["stage"], one["tip"], one["what"], one["where"]) for one in found] == [
        ("B1", tip, "worktree", places.contract_home(tree.root)),
        ("B1", tip, "branch", "work")]
    assert found[0]["why"].startswith("B3: ") and "(generated/)" in found[0]["why"]
    assert found[1]["why"] == ("its worktree was kept, and git deletes no branch a "
                               "worktree has checked out")
    assert not any("could not be recorded" in line for line in said), said


def test_a_landed_member_whose_record_of_what_it_left_fails_says_so(
        repo, ready, fake, lander_pass, tmp_path, monkeypatch, holder):
    tree = ready()
    tip = tree.rev()
    ignored_file_in(repo, tree)
    lander_pass()
    kept_write_locked(monkeypatch, holder)
    said = lander_pass()

    assert events(tmp_path, ROUND, finishing.DONE)[-1]["tip"] == tip
    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert events(tmp_path, ROUND, finishing.KEPT) == []
    (line,) = [one for one in said if "could not be recorded" in one]
    assert line.startswith(f"lander of proj-a: {ROUND} B1 finished; what the finish left "
                           "could not be recorded: ")
    assert "was still locked by pid" in line


def test_a_finish_blocked_by_the_round_lock_is_owed_then_written_and_told_once(
        repo, ready, fake, lander_pass, tmp_path, monkeypatch, holder):
    tip = ready().rev()
    lander_pass()
    batch = queue().running()
    real = batching._Pass.fast_forward
    busy = []

    def lock_after(self, *args, **kwargs):
        moved = real(self, *args, **kwargs)
        if moved and not busy:
            busy.append(busy_round(holder))
        return moved

    monkeypatch.setattr(batching._Pass, "fast_forward", lock_after)
    try:
        lander_pass()
    finally:
        release_busy(busy.pop())

    found = queue()
    assert found.batch(batch.id).why == batching.LANDED_WHY
    assert found.member(ROUND, "B1").state == queue_file.IN_BATCH
    assert events(tmp_path, ROUND, finishing.DONE) == []
    assert [one["event"] for one in found.events
            if one.get("id") == f"{batch.id}:{ROUND}:B1:{tip}"] == [
                queue_file.FINISH_OWED]
    assert any("write lock wait" in line and ROUND in line
               for line in queue_view.lines(found, lander_runs=False))

    lander_pass()
    after = queue()
    assert after.member(ROUND, "B1").state == queue_file.LANDED
    assert len(events(tmp_path, ROUND, finishing.DONE)) == 1
    assert len(events(tmp_path, ROUND, queue_log.LANDED)) == 1
    assert [one["event"] for one in after.events
            if one.get("id") == f"{batch.id}:{ROUND}:B1:{tip}"] == [
                queue_file.FINISH_OWED, queue_file.FINISH_DONE]

    lander_pass()
    assert len(events(tmp_path, ROUND, finishing.DONE)) == 1
    assert len(events(tmp_path, ROUND, queue_log.LANDED)) == 1


def test_a_mirror_blocked_by_the_round_lock_is_retried_idempotently(
        repo, ready, fake, tmp_path, holder):
    tip = ready().rev()
    lander = batching._Pass(
        "proj-a", settings=settings.load(), candidate_ci=fake, env=None, comms=None,
        say=lambda _line: None, clock=lambda: 0.0, lock_wait_s=0)
    fields = {"tip": tip, "batch": "held-back", "main": repo.rev("main"),
              "candidate": "c" * 40}
    busy = busy_round(holder)
    try:
        lander.mirror(ROUND, "B1", queue_log.BATCHED, fields)
    finally:
        release_busy(busy)
    assert any(one.get("event") == queue_file.ROUND_WRITE
               and one.get("state") == "owed" for one in queue().events)

    lander.retry_owed_round_writes()
    lander.retry_owed_round_writes()
    mirrored = [one for one in events(tmp_path, ROUND, queue_log.BATCHED)
                if one.get("batch") == "held-back"]
    assert len(mirrored) == 1
    states_seen = [one.get("state") for one in queue().events
                   if one.get("event") == queue_file.ROUND_WRITE]
    assert states_seen == ["owed", "done"]


def test_the_check_gate_accepts_a_candidate_read_green_with_its_local_run(
        repo, ready, fake, lander_pass, tmp_path, configure):
    configure('ci = { workflows = ["ci.yml"], local = { command = "ci-local" } }')
    tip = ready().rev()
    lander_pass()
    lander_pass()
    state = states.fold(log.read_round(round_log_of(tmp_path, ROUND)))
    local = events(tmp_path, ROUND, checking.RAN)[-1]
    assert local["step"] == ci.LOCAL and local["candidate"] == repo.rev("main")
    base = events(tmp_path, ROUND, "build.commissioned")[-1]["base"]
    first = repo.git("rev-list", "--first-parent", f"{base}..{tip}").split()[-1]
    assert local["first_commit_at"] == log.stamp(
        int(repo.git("log", "-1", "--format=%ct", first)))
    assert events(tmp_path, ROUND, finishing.DONE)[-1]["first_commit_at"] == local[
        "first_commit_at"]
    assert local["check_lock"] == 1 and "available_mib" not in local
    assert ci.candidate_why_not(state, "B1", tip=tip, has_local=True) is None
    without = states.fold([one for one in log.read_round(round_log_of(tmp_path, ROUND))
                           if one.get("step") != ci.LOCAL])
    assert "no check.local ran" in ci.candidate_why_not(without, "B1", tip=tip,
                                                        has_local=True)
    assert ci.candidate_why_not(without, "B1", tip=tip, has_local=False) is None


class Killed(Exception):
    """The lander killed where the stand-in raises it."""


def test_a_lander_killed_during_its_local_run_runs_it_before_landing(
        repo, ready, fake, lander_pass, tmp_path, configure):
    configure('ci = { workflows = ["ci.yml"], local = { command = "ci-local" } }')
    tip = ready().rev()
    start_local = fake.start_local

    def killed(place, values, **_more):
        raise Killed

    fake.start_local = killed
    with pytest.raises(Killed):
        lander_pass()
    fake.start_local = start_local
    batch = queue().running()
    assert [one["kind"] for one in batch.runs] == [batching.PUSHED]
    lander_pass()
    assert fake.locals == [batch.candidate]
    lander_pass()
    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    ran = events(tmp_path, ROUND, checking.RAN)[-1]
    assert (ran["step"], ran["commit"], ran["candidate"]) == (ci.LOCAL, tip,
                                                              batch.candidate)


def test_a_stalled_local_check_keeps_the_batch_for_the_next_lander_pass(
        repo, ready, fake, lander_pass, configure):
    configure('ci = { workflows = ["ci.yml"], local = { command = "ci-local" } }')
    ready()
    fake.local_refusal = "the check line made no progress for 21600 s"

    said = lander_pass() + lander_pass()

    batch = queue().running()
    assert batch is not None
    assert [one["kind"] for one in batch.runs] == [
        batching.PUSHED, batching.LOCAL_STARTED, batching.LOCAL_WAIT, batching.LOCAL_STARTED,
        batching.READ]
    assert batch.runs[2]["reason"] == fake.local_refusal
    assert queue().member(ROUND, "B1").state == queue_file.IN_BATCH
    assert any("trying again at the next pass" in line for line in said)

    fake.local_refusal = None
    lander_pass()
    lander_pass()
    assert queue().member(ROUND, "B1").state == queue_file.LANDED


def test_two_members_that_change_one_file_and_merge_cleanly_both_land_in_order(
        repo, ready, fake, lander_pass, tmp_path):
    repo.commit("shared.txt", "one\ntwo\nthree\nfour\nfive\nsix\n")
    first = ready(file="shared.txt", text="ONE\ntwo\nthree\nfour\nfive\nsix\n").rev()
    second = ready(OTHER, branch="other", file="shared.txt",
                   text="one\ntwo\nthree\nfour\nfive\nSIX\n").rev()
    lander_pass()
    assert len(queue().running().members) == 2
    lander_pass()
    landed_first = events(tmp_path, ROUND, finishing.ACTION)[-1]
    landed_second = events(tmp_path, OTHER, finishing.ACTION)[-1]
    assert landed_second["target_before"] == landed_first["landing"]
    assert landed_second["landing"] == repo.rev("main")
    assert events(tmp_path, ROUND, finishing.DONE)[-1]["tip"] == first
    assert events(tmp_path, OTHER, finishing.DONE)[-1]["tip"] == second


# -- ejections ---------------------------------------------------------------------------

def test_a_member_that_conflicts_is_ejected_naming_the_member_before_it(
        repo, ready, fake, lander_pass, tmp_path):
    ready(file="same.txt", text="the first\n")
    ready(OTHER, branch="other", file="same.txt", text="the second\n")
    lander_pass()
    ejected = events(tmp_path, OTHER, "queue.ejected")[-1]
    assert ejected["blocker"] == f"{ROUND} B1"
    assert "merge main into the branch" in ejected["reason"]
    assert [one[:2] for one in queue().running().members] == [(ROUND, "B1")]
    lander_pass()
    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert queue().member(OTHER, "B1").state == queue_file.EJECTED


def test_a_member_a_commit_hook_refuses_is_ejected_with_the_hooks_output(
        repo, ready, fake, lander_pass, tmp_path):
    hook = repo.root / ".git" / "hooks" / "pre-merge-commit"
    hook.parent.mkdir(parents=True, exist_ok=True)
    hook.write_text("#!/bin/sh\nif git diff --cached --name-only | grep -q refused.txt;"
                    " then echo 'refused.txt is not taken' >&2; exit 1; fi\n",
                    encoding="utf-8")
    hook.chmod(0o755)
    ready()
    ready(OTHER, branch="other", file="refused.txt")
    lander_pass()
    ejected = events(tmp_path, OTHER, "queue.ejected")[-1]
    assert "commit hook" in ejected["reason"]
    assert "refused.txt is not taken" in ejected["output"]
    assert [one[:2] for one in queue().running().members] == [(ROUND, "B1")]


def test_an_urgent_build_ejected_stays_urgent_and_a_plain_finish_joins_it_urgent(
        repo, ready, fake, lander_pass, tmp_path, capsys):
    ready()
    ready(OTHER, branch="other", file="secret.txt", joins=False)
    joining.join(OTHER, "B1", by="fixer", urgent=True)
    fake.refusal = "the scan refused: secret.txt holds a key"
    lander_pass()
    assert queue().member(OTHER, "B1").state == queue_file.EJECTED
    told = [one["text"] for one in queue().events
            if one.get("event") == queue_file.TOLD and one.get("about") == "ejected"]
    assert told and all("It stays urgent" in one and "moxi launcher queue add --urgent"
                        in one for one in told)
    assert joining.still_urgent(OTHER, "B1")
    capsys.readouterr()
    assert main(["queue", "--repo", "proj-a"]) == 0
    out = capsys.readouterr().out
    assert "urgent, out of the queue:" in out and f"{OTHER} B1 at" in out
    assert main(["next", OTHER]) == 0
    assert "it stays urgent" in capsys.readouterr().out
    assert main(["show", OTHER]) == 0
    out = capsys.readouterr().out
    assert "it stays urgent" in out and "(marked urgent by fixer)" in out
    fake.refusal = None
    again = joining.join(OTHER, "B1", by="coder")
    assert again.urgent and queue().member(OTHER, "B1").urgent
    assert events(tmp_path, OTHER, "queue.join")[-1]["urgent"] is True
    assert [one.name for one in queue().waiting()][0] == OTHER


def test_landing_ends_an_urgent_mark(repo, ready, fake, lander_pass):
    ready(joins=False)
    joining.join(ROUND, "B1", by="fixer", urgent=True)
    assert joining.still_urgent(ROUND, "B1")
    lander_pass()
    lander_pass()
    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert not joining.still_urgent(ROUND, "B1")


def test_a_dropped_builds_urgent_mark_ends(repo, ready, fake):
    ready(joins=False)
    joining.join(ROUND, "B1", by="fixer", urgent=True)
    dropping.drop_build(ROUND, "B1", by="operator", record="comms:7654321",
                        run_by="planner")
    assert not joining.still_urgent(ROUND, "B1")


def test_a_scan_refusal_naming_a_member_ejects_it_and_the_rest_are_rebuilt(
        repo, ready, fake, lander_pass, tmp_path):
    ready()
    ready(OTHER, branch="other", file="secret.txt")
    fake.refusal = "the scan refused: secret.txt holds a key"
    lander_pass()
    assert queue().member(OTHER, "B1").state == queue_file.EJECTED
    assert queue().batches[-1].why == batching.SCAN_WHY
    fake.refusal = None
    lander_pass()
    assert [one[:2] for one in queue().running().members] == [(ROUND, "B1")]
    assert queue().running().n == 2


def test_a_push_refusal_naming_no_member_is_tried_again_then_pauses_the_queue(
        repo, ready, fake, lander_pass):
    ready()
    fake.refusal = "the scan refused: the remote is not public"
    lander_pass()
    assert queue().paused is None and len(fake.pushes) == 1
    lander_pass()
    assert "not public" in queue().paused and len(fake.pushes) == 2
    assert queue().member(ROUND, "B1").state == queue_file.QUEUED
    lander_pass()
    assert queue().running() is None


def test_a_pause_quotes_the_refusal(repo, ready, fake, lander_pass):
    ready()
    fake.refusal = ("checking 1,200 commits for origin\nchecked 200 of 1,200 commits\n"
                    "repo: a made-up gate refused the push")
    lander_pass()
    lander_pass()
    assert queue().paused.endswith("refused twice: repo: a made-up gate refused the push")


def test_a_push_past_its_limit_gives_the_command(git_repo, tmp_path, monkeypatch):
    bare = tmp_path / "remote.git"
    git_repo.git("init", "-q", "--bare", str(bare))
    git_repo.git("remote", "add", "origin", str(bare))
    slow = tmp_path / "slow"
    slow.touch()
    hook = Path(git_repo.git("rev-parse", "--path-format=absolute", "--git-common-dir"))
    (hook / "hooks").mkdir(exist_ok=True)
    (hook / "hooks" / "pre-push").write_text(
        f"#!/bin/sh\n[ -f {shlex.quote(slow.as_posix())} ] && sleep 30\nexit 0\n")
    (hook / "hooks" / "pre-push").chmod(0o755)
    monkeypatch.setattr(queue_ci, "PUSH_TIMEOUT_S", 2)
    found = SimpleNamespace(remote="origin")
    commit = git_repo.rev("main")

    said = queue_ci.QueueCi(found, local_log=tmp_path / "local.log").push(
        git_repo.root, commit, "ci/main")

    assert said.ran_out and len(said.said.splitlines()) == 1
    lead, _, command = said.said.partition(
        "; push it once by hand, which has no time limit: ")
    assert lead.endswith("gave no answer in 2 seconds")
    assert command == (f"git -C {checking._pasted(str(git_repo.root))} push origin "
                       f"+{commit}:refs/heads/ci/main")
    slow.unlink()
    assert subprocess.run(command, shell=True, check=False).returncode == 0
    assert git_repo.git("--git-dir", str(bare), "rev-parse", "refs/heads/ci/main") == commit


# -- the landing re-read -----------------------------------------------------------------

def test_a_member_that_left_is_dropped_at_the_landing_and_the_rest_rebuilt(
        repo, ready, fake, lander_pass):
    ready()
    ready(OTHER, branch="other", file="other.txt")
    lander_pass()
    original = queue().running()
    joining.leave(OTHER, "B1", by="coder")
    lander_pass()
    assert queue().batch(original.id).why == "a member left"
    assert repo.rev("main") == queue().running().main
    assert [one[:2] for one in queue().running().members] == [(ROUND, "B1")]
    lander_pass()
    assert queue().member(ROUND, "B1").state == queue_file.LANDED


def test_a_busy_member_lock_waits_while_another_member_is_built_and_tells_once(
        repo, ready, fake, lander_pass, configure, holder):
    configure('batches_at_once = 2\n'
              'ci = { workflows = ["ci.yml"], local = "none" }')
    fake.word = ci.PENDING
    ready()
    lander_pass()
    first = queue().running()
    ready(OTHER, branch="other", file="other.txt")
    busy = busy_round(holder)
    try:
        lander_pass(0.0)
        found = queue()
        assert found.batch(first.id).ended is False
        assert len(found.running_batches()) == 2
        assert found.member(ROUND, "B1").state == queue_file.IN_BATCH

        lander_pass(batching.LOCK_NOTICE_S + 1)
        told = [one for one in queue().events
                if one.get("event") == queue_file.LOCK_WAIT
                and one.get(write.ROUND) == ROUND and one.get("told")]
        assert len(told) == 1
        line = next(line for line in queue_view.lines(queue(), lander_runs=False)
                    if ROUND in line)
        assert "read lock wait since" in line
        assert str(write.round_lock("proj-a", "a-round")) in line
        assert "pid " in line

        lander_pass(batching.LOCK_NOTICE_S + 2)
        assert len([one for one in queue().events
                    if one.get("event") == queue_file.LOCK_WAIT
                    and one.get(write.ROUND) == ROUND and one.get("told")]) == 1
    finally:
        release_busy(busy)


def test_each_member_read_helper_keeps_a_busy_member_waiting(
        repo, ready, fake, lander_pass, holder):
    fake.word = ci.PENDING
    ready()
    lander_pass()
    batch = queue().running()
    member = queue().member(ROUND, "B1")
    lander = batching._Pass(
        "proj-a", settings=settings.load(), candidate_ci=fake, env=None, comms=None,
        say=lambda _line: None, clock=lambda: 0.0, lock_wait_s=0)
    busy = busy_round(holder)
    try:
        with pytest.raises(batching._MemberWait):
            lander.read_member(member)
        with pytest.raises(batching._MemberWait):
            lander.target_of(batch)
        with pytest.raises(batching._MemberWait):
            lander.gate_problem(member)
        with pytest.raises(batching._MemberWait):
            lander.departed(batch)
        assert lander.member_gone(batch) is None
        assert lander.merge_message(ROUND, "B1") == f"Merge {ROUND} B1"
    finally:
        release_busy(busy)
    assert queue().member(ROUND, "B1").state == queue_file.IN_BATCH
    assert queue().batch(batch.id).ended is False


def test_a_gone_member_ends_the_batch_without_ending_its_waited_survivor(
        repo, ready, fake, lander_pass, holder):
    fake.word = ci.PENDING
    ready()
    ready(OTHER, branch="other", file="other.txt")
    lander_pass()
    batch = queue().running()
    joining.leave(OTHER, "B1", by="coder")
    busy = busy_round(holder)
    try:
        lander_pass()
    finally:
        release_busy(busy)
    found = queue()
    assert found.batch(batch.id).why == "a member left"
    assert found.member(ROUND, "B1").state == queue_file.QUEUED
    assert found.member(OTHER, "B1").state == queue_file.LEFT
    assert not any(one.get("event") in (queue_file.LEFT, queue_file.EJECTED)
                   and one.get(write.ROUND) == ROUND for one in found.events)


def test_a_busy_lock_at_the_local_run_of_a_batch_with_no_target_waits_for_that_batch(
        repo, ready, fake, lander_pass, configure, monkeypatch, holder):
    configure('ci = { workflows = ["ci.yml"], local = { command = "ci-local" } }')
    ready()
    real = batching._Pass.check
    busy = []

    def check_unrecorded(self, batch):
        busy.append(busy_round(holder))
        return real(self, dataclasses.replace(batch, target=None))

    monkeypatch.setattr(batching._Pass, "check", check_unrecorded)
    try:
        lander_pass()
    finally:
        release_busy(busy.pop())
    monkeypatch.setattr(batching._Pass, "check", real)

    found = queue()
    batch = found.running()
    assert batch is not None and batch.ended is False
    assert found.member(ROUND, "B1").state == queue_file.IN_BATCH
    assert any(one.get("kind") == batching.PUSHED for one in batch.runs)
    assert fake.locals == []
    assert [one.get("state") for one in read_waits()] == ["waiting"]

    lander_pass()
    assert fake.locals == [str(batch.candidate)]
    lander_pass()
    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert [one.get("state") for one in read_waits()] == ["waiting", "ready"]


def test_the_target_name_of_a_batch_with_no_target_waits_on_a_busy_lock(
        repo, ready, fake, lander_pass, holder):
    fake.word = ci.PENDING
    ready()
    lander_pass()
    forget_targets()
    lander = batching._Pass(
        "proj-a", settings=settings.load(), candidate_ci=fake, env=None, comms=None,
        say=lambda _line: None, clock=lambda: 0.0, lock_wait_s=0)
    busy = busy_round(holder)
    try:
        assert lander.target_name() is None
        lander_pass()
    finally:
        release_busy(busy)
    assert queue().member(ROUND, "B1").state == queue_file.IN_BATCH
    assert queue().running().ended is False
    assert lander.target_name() == "main"


def test_a_finish_refused_for_another_cause_lands_the_member_untold_and_says_it_once(
        repo, ready, fake, lander_pass, monkeypatch):
    tip = ready().rev()
    lander_pass()
    batch = queue().running()
    told = []
    monkeypatch.setattr(batching._Pass, "tell_landed",
                        lambda _self, *args, **_kwargs: told.append(args))

    def refuse(*_args, **_kwargs):
        raise Refused([Unmet("a gate turned", "moxi rounds finish")])

    monkeypatch.setattr(finishing, "finish_member", refuse)
    said = lander_pass()

    found = queue()
    assert found.batch(batch.id).why == batching.LANDED_WHY
    assert found.member(ROUND, "B1").state == queue_file.LANDED
    assert told == []
    assert len([line for line in said
                if "landed and is not finished" in line and "a gate turned" in line]) == 1
    record = [(one["event"], "a gate turned" in str(one.get("refused") or ""))
              for one in found.events
              if one.get("id") == f"{batch.id}:{ROUND}:B1:{tip}"]
    assert record == [(queue_file.FINISH_OWED, False), (queue_file.FINISH_DONE, True)]

    again = lander_pass()
    assert not any("is not finished" in line for line in again)
    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert told == []


def test_a_busy_lock_at_the_gate_holds_the_landing_until_a_free_pass_lands_its_run(
        repo, ready, fake, lander_pass, monkeypatch, holder):
    ready()
    lander_pass()
    batch = queue().running()
    main, pushes, reruns = repo.rev("main"), list(fake.pushes), list(fake.reruns)
    real = batching._Pass.gate_problem
    busy = []

    def gate_busy(self, member):
        if not busy:
            busy.append(busy_round(holder))
        return real(self, member)

    monkeypatch.setattr(batching._Pass, "gate_problem", gate_busy)
    try:
        lander_pass()
    finally:
        release_busy(busy.pop())
    monkeypatch.setattr(batching._Pass, "gate_problem", real)

    found = queue()
    assert found.batch(batch.id).ended is False
    assert found.member(ROUND, "B1").state == queue_file.IN_BATCH
    assert repo.rev("main") == main
    assert [one.get("state") for one in read_waits()] == ["waiting"]

    lander_pass()
    found = queue()
    assert found.batch(batch.id).why == batching.LANDED_WHY
    assert found.member(ROUND, "B1").state == queue_file.LANDED
    assert repo.rev("main") == str(batch.candidate)
    assert fake.pushes == pushes and fake.reruns == reruns


def test_each_successful_member_read_of_a_pass_parses_the_queue_once_for_its_waits(
        repo, ready, fake, lander_pass, monkeypatch):
    fake.word = ci.PENDING
    ready()
    lander_pass()
    member = queue().member(ROUND, "B1")
    lander = batching._Pass(
        "proj-a", settings=settings.load(), candidate_ci=fake, env=None, comms=None,
        say=lambda _line: None, clock=lambda: 0.0, lock_wait_s=0)
    lander.read_member(member)
    real = queue_file.read
    reads = []

    def counted(*args, **kwargs):
        reads.append(args)
        return real(*args, **kwargs)

    monkeypatch.setattr(queue_file, "read", counted)
    for _ in range(3):
        lander.read_member(member)
    assert reads == []


def test_a_member_whose_branch_moved_is_left_as_moved_at_the_landing(
        repo, ready, fake, lander_pass, tmp_path):
    ready()
    other = ready(OTHER, branch="other", file="other.txt")
    lander_pass()
    other.commit("more.txt", "a commit after joining")
    lander_pass()
    assert queue().member(OTHER, "B1").reason == queue_file.MOVED
    assert events(tmp_path, OTHER, "queue.left")[-1]["reason"] == queue_file.MOVED


INNER = "proj-a/inner-round"
OUTER = "proj-a/outer-round"


def early_commit(repo) -> str:
    """A commit on a branch of its own off the target: the inner build's work."""
    repo.git("checkout", "--quiet", "-b", "early", "main")
    early = repo.commit("inner.txt", "the inner work")
    repo.git("checkout", "--quiet", "main")
    return early


def test_a_build_the_sharing_gate_holds_is_refused_at_join(repo, ready):
    early = early_commit(repo)
    ready(INNER, branch="inner", file=None, base=early, joins=False)
    ready(OUTER, branch="outer", file="outer.txt", base=early, joins=False)
    with pytest.raises(Refused, match=f"held until {INNER} B1's work is on the target"):
        joining.join(OUTER, "B1", by="coder")
    joining.join(INNER, "B1", by="coder")
    assert queue().member(OUTER, "B1") is None


def test_a_member_held_after_joining_is_dropped_and_the_rest_and_the_inner_land(
        repo, ready, fake, lander_pass):
    early = early_commit(repo)
    ready(OUTER, branch="outer", file="outer.txt", base=early)
    ready(OTHER, branch="other", file="other.txt")
    lander_pass()
    assert [one[:2] for one in queue().running().members] == [(OUTER, "B1"),
                                                              (OTHER, "B1")]
    ready(INNER, branch="inner", file=None, base=early, joins=False)
    lander_pass()
    outer = queue().member(OUTER, "B1")
    assert outer.state == queue_file.LEFT
    assert outer.reason.startswith("gate 10:") and "held until" in outer.reason
    assert repo.rev("main") == queue().batches[-1].main
    lander_pass()
    assert [one[:2] for one in queue().running().members] == [(OTHER, "B1")]
    lander_pass()
    assert queue().member(OTHER, "B1").state == queue_file.LANDED
    joining.join(INNER, "B1", by="coder")
    lander_pass()
    lander_pass()
    assert queue().member(INNER, "B1").state == queue_file.LANDED
    assert repo.git("merge-base", "--is-ancestor", early, "main") == ""


def test_the_target_moved_by_hand_on_a_shared_path_before_the_landing_rebuilds_on_it(
        repo, ready, fake, lander_pass, tmp_path):
    ready()
    lander_pass()
    repo.commit("uv.lock", "a hand commit on main")
    hand = repo.rev("main")
    lander_pass()
    moved = queue().batches[-1]
    assert moved.why == batching.MOVED_WHY
    assert back_from(tmp_path, ROUND, moved.id).endswith(
        f"back from batch {moved.id}: {batching.MOVED_WHY}")
    lander_pass()
    assert queue().running().main == hand
    lander_pass()
    assert queue().member(ROUND, "B1").state == queue_file.LANDED


def test_a_checkout_of_the_target_not_clean_waits_and_the_landing_is_tried_again(
        repo, ready, fake, lander_pass):
    ready()
    lander_pass()
    (repo.root / "tracked.txt").write_text("not committed", encoding="utf-8")
    repo.git("add", "tracked.txt")
    lander_pass()
    lander_pass()
    assert [one for one in queue().events if one["event"] == queue_file.WAITING][-1][
        "reason"].endswith("not clean")
    assert len([one for one in queue().events if one["event"] == queue_file.WAITING]) == 1
    assert queue().running() is not None
    repo.git("rm", "--cached", "--quiet", "tracked.txt")
    (repo.root / "tracked.txt").unlink()
    lander_pass()
    assert queue().member(ROUND, "B1").state == queue_file.LANDED


def test_a_waiting_landing_does_not_go_ahead_while_the_queue_file_ends_in_half_a_line(
        repo, ready, fake, lander_pass):
    ready()
    lander_pass()
    (repo.root / "tracked.txt").write_text("not committed", encoding="utf-8")
    repo.git("add", "tracked.txt")
    lander_pass()
    lander_pass()
    repo.git("rm", "--cached", "--quiet", "tracked.txt")
    (repo.root / "tracked.txt").unlink()
    path, main = queue_file.queue_file("proj-a"), repo.rev("main")
    whole = path.read_bytes()
    path.write_bytes(whole + b'{"event": "run", "sta')

    with queue_file.kept("proj-a"):
        said = lander_pass()
        assert repo.rev("main") == main
        assert any("proj-a's queue.jsonl ends in a line with no line end" in line
                   and str(path) in line for line in said)
        path.write_bytes(whole)
        lander_pass()
    assert queue().member(ROUND, "B1").state == queue_file.LANDED


# -- a lander killed ---------------------------------------------------------------------

def test_a_candidate_on_the_target_already_is_finished_member_by_member(
        repo, ready, fake, lander_pass, tmp_path):
    tree = ready()
    lander_pass()
    batch = queue().running()
    repo.git("merge", "--ff-only", "--quiet", batch.candidate)
    tree.commit("late.txt", "a commit after the landing")
    lander_pass()
    assert events(tmp_path, ROUND, finishing.DONE)[-1]["tip"] == batch.members[0][2]
    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert repo.git("branch", "--list", "work").strip()
    assert tree.root.is_dir()


def test_a_leave_after_the_fast_forward_is_refused_and_the_member_lands(
        repo, ready, fake, lander_pass, tmp_path):
    ready()
    lander_pass()
    batch = queue().running()
    repo.git("merge", "--ff-only", "--quiet", batch.candidate)
    with pytest.raises(Refused, match="has landed on main"):
        joining.leave(ROUND, "B1", by="coder")
    lander_pass()
    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert events(tmp_path, ROUND, finishing.DONE)


def test_a_leave_the_fast_forward_overtakes_is_overruled_by_the_landing(
        repo, ready, fake, lander_pass, tmp_path):
    ready()
    ready(OTHER, branch="other", file="other.txt")
    lander_pass()
    batch = queue().running()
    repo.git("merge", "--ff-only", "--quiet", batch.candidate)
    member = queue().member(OTHER, "B1")
    queue_file.append("proj-a", {"event": queue_file.LEFT, "round": OTHER, "stage": "B1",
                                 "tip": member.tip, "reason": queue_file.BY_HAND,
                                 "by": "coder", "batch": batch.id})
    lander_pass()
    for name in (ROUND, OTHER):
        assert queue().member(name, "B1").state == queue_file.LANDED
        assert events(tmp_path, name, finishing.ACTION)[-1]["state"] == finishing.FOUND
        assert events(tmp_path, name, finishing.DONE)
    landed = events(tmp_path, OTHER, "queue.landed")[-1]
    assert landed["left_late"] is True
    assert "left_late" not in events(tmp_path, ROUND, "queue.landed")[-1]


def test_a_join_at_a_new_tip_the_fast_forward_overtakes_stays_queued_at_it(
        repo, ready, fake, lander_pass, tmp_path):
    tree = ready()
    lander_pass()
    batch = queue().running()
    old = batch.members[0][2]
    repo.git("merge", "--ff-only", "--quiet", batch.candidate)
    new = tree.commit("late.txt", "a commit after the landing")
    for event in ({"event": queue_file.LEFT, "round": ROUND, "stage": "B1", "tip": old,
                   "reason": queue_file.MOVED, "by": "coder"},
                  {"event": queue_file.JOIN, "round": ROUND, "stage": "B1", "tip": new,
                   "main": batch.main, "urgent": False, "by": "coder"}):
        queue_file.append("proj-a", event)
    lander_pass()
    assert events(tmp_path, ROUND, finishing.ACTION)[-1]["tip"] == old
    assert events(tmp_path, ROUND, finishing.DONE)[-1]["tip"] == old
    landed = events(tmp_path, ROUND, "queue.landed")[-1]
    assert (landed["tip"], landed["left_late"]) == (old, True)
    member = queue().member(ROUND, "B1")
    assert (member.state, member.tip) == (queue_file.QUEUED, new)
    assert queue().running() is None
    lander_pass()
    gone = queue().member(ROUND, "B1")
    assert gone.state == queue_file.LEFT
    assert new[:12] in gone.reason and "not on the target" in gone.reason
    assert repo.git("merge-base", "main", new) != new


# -- the read ----------------------------------------------------------------------------

def test_a_pending_run_waits(repo, ready, fake, lander_pass):
    ready()
    fake.word = ci.PENDING
    lander_pass()
    lander_pass()
    assert queue().running() is not None and fake.reruns == []


def test_an_externally_cancelled_gating_run_is_rerun_once(repo, ready, fake,
                                                          lander_pass, tmp_path):
    ready()
    fake.word = queue_ci.CANCELLED
    lander_pass()
    lander_pass()
    assert fake.reruns == [(("101",), True)]
    fake.word = ci.GREEN
    lander_pass()
    assert queue().paused is None
    member = queue().member(ROUND, "B1")
    assert member.state == queue_file.LANDED
    assert events(tmp_path, ROUND, ci.READ)[-1]["reading"] == ci.GREEN


RED_JOB = {"job": "linux", "run": "101", "url": "https://ci.example/runs/101/job/11",
           "conclusion": "failure",
           "tests": [{"test": "tests/test_a.py::test_one", "error": "AssertionError: boom"}]}


def test_a_red_attempt_is_kept_in_the_batchs_file_before_its_jobs_are_rerun(
        repo, ready, fake, lander_pass):
    ready()
    fake.word = ci.RED
    fake.red_jobs_found = [RED_JOB]
    lander_pass()
    lander_pass()
    batch = queue().running()
    path = batching.first_red_file("proj-a", batch.id)

    assert fake.reruns == [(("101",), True)]
    assert fake.red_job_reads == [(str(batch.candidate), 0)]
    assert json.loads(path.read_text(encoding="utf-8")) == {
        "batch": batch.id, "candidate": str(batch.candidate), "runs": ["101"],
        "jobs": [RED_JOB]}
    [rerun] = [one for one in batch.runs if one.get("kind") == batching.RERUN]
    assert rerun["first_red"] == path.name == f"{batch.id}.json"

    fake.word = ci.GREEN
    lander_pass()
    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert json.loads(path.read_text(encoding="utf-8"))["jobs"] == [RED_JOB]
    assert fake.red_job_reads == [(str(batch.candidate), 0)]


@pytest.mark.parametrize("refusal", [None, "exited 1: no network"])
def test_a_red_attempt_that_names_no_job_or_cant_be_read_is_rerun_with_no_file(
        repo, ready, fake, lander_pass, refusal):
    ready()
    fake.word = ci.RED
    fake.red_jobs_refusal = refusal
    lander_pass()
    said = lander_pass()
    batch = queue().running()

    assert fake.reruns == [(("101",), True)]
    assert not batching.first_red_file("proj-a", batch.id).exists()
    [rerun] = [one for one in batch.runs if one.get("kind") == batching.RERUN]
    assert "first_red" not in rerun
    kept = [line for line in said if "could not be kept before the rerun" in line]
    assert len(kept) == (0 if refusal is None else 1)
    assert all(refusal in line and f"batch {batch.id}" in line for line in kept)


@pytest.mark.parametrize("why", [batching.RED_WHY, "rebuilt without a member",
                                  batching.PAUSED_WHY])
def test_each_non_landing_batch_end_cancels_its_unfinished_candidate(
        repo, ready, fake, lander_pass, why):
    running = [True]
    fake.word = ci.PENDING
    fake.going = lambda: running[0]
    ready()
    lander_pass()
    batch = queue().running()
    lander = batching._Pass(
        "proj-a", settings=settings.load(), candidate_ci=fake, env=None, comms=None,
        say=lambda _line: None, clock=lambda: 0.0, lock_wait_s=0)
    lander.end_batch(batch, why)
    assert fake.cancels == [("101",)]
    assert queue().batch(batch.id).why == why
    assert next(one for one in reversed(queue().events)
                if one.get("event") == queue_file.CANCEL
                and one.get("batch") == batch.id)["state"] == "owed"


def test_a_failed_ended_batch_cancel_is_retried_until_the_run_is_done(
        repo, ready, fake, lander_pass):
    running = [True]
    fake.word = ci.PENDING
    fake.going = lambda: running[0]
    fake.cancel_refusal = "GitHub refused the cancel"
    ready()
    lander_pass()
    batch = queue().running()
    joining.leave(ROUND, "B1", by="coder")
    said = lander_pass()
    assert fake.cancels == [("101",)]
    assert any("GitHub refused" in line for line in said)

    fake.cancel_refusal = None
    lander_pass()
    assert fake.cancels == [("101",), ("101",)]
    running[0] = False
    fake.words[str(batch.candidate)] = queue_ci.CANCELLED
    reruns = list(fake.reruns)
    lander_pass()
    latest = next(one for one in reversed(queue().events)
                  if one.get("event") == queue_file.CANCEL
                  and one.get("batch") == batch.id)
    assert latest["state"] == "done"
    assert fake.reruns == reruns and queue().paused is None


@pytest.mark.parametrize("purpose", [batching.READ, batching.MOVE])
def test_an_ended_batch_cancel_ignores_other_cancel_records_and_stays_owed(
        purpose, repo, ready, fake, lander_pass):
    fake.word = ci.PENDING
    fake.going = lambda: True
    fake.cancel_refusal = "GitHub refused the cancel"
    ready()
    lander_pass()
    batch = queue().running()
    queue_file.append("proj-a", {
        "event": queue_file.CANCEL, "state": "done", "purpose": purpose,
        "batch": batch.id, "runs": ["101"]})

    lander = batching._Pass(
        "proj-a", settings=settings.load(), candidate_ci=fake, env=None, comms=None,
        say=lambda _line: None, clock=lambda: 1.0, lock_wait_s=0)
    lander.end_batch(batch, "a member left")
    assert fake.cancels == [("101",)]
    assert next(one for one in reversed(queue().events)
                if one.get("event") == queue_file.CANCEL
                and one.get("batch") == batch.id
                and one.get("purpose") is None)["state"] == "owed"

    queue_file.append("proj-a", {
        "event": queue_file.CANCEL, "state": "refused", "purpose": purpose,
        "batch": batch.id, "runs": ["101"]})
    fake.cancel_refusal = None
    lander_pass(2.0)
    assert fake.cancels == [("101",), ("101",)]


def test_a_failed_cancel_read_stays_owed_until_a_later_pass(
        repo, ready, fake, lander_pass):
    fake.word = ci.PENDING
    ready()
    lander_pass()
    batch = queue().running()
    read = fake.read

    def fails(_place, _commit):
        raise ci.ReadFailed(["gh", "run", "list"], "exited 1: no network")

    fake.read = fails
    joining.leave(ROUND, "B1", by="coder")
    said = lander_pass()
    assert any("could not be read for cancellation" in line for line in said)
    assert next(one for one in reversed(queue().events)
                if one.get("event") == queue_file.CANCEL
                and one.get("batch") == batch.id)["state"] == "owed"

    fake.read = read
    lander_pass()
    assert next(one for one in reversed(queue().events)
                if one.get("event") == queue_file.CANCEL
                and one.get("batch") == batch.id)["state"] == "done"


def test_a_completed_candidate_is_not_cancelled_and_a_landed_one_is_never_cancelled(
        repo, ready, fake, lander_pass):
    fake.word = ci.PENDING
    fake.going = lambda: False
    ready()
    lander_pass()
    ended = queue().running()
    joining.leave(ROUND, "B1", by="coder")
    lander_pass()
    assert fake.cancels == []
    assert next(one for one in reversed(queue().events)
                if one.get("event") == queue_file.CANCEL
                and one.get("batch") == ended.id)["state"] == "done"

    other_tip = ready(OTHER, branch="other", file="other.txt").rev()
    fake.word = ci.GREEN
    fake.going = lambda: True
    lander_pass()
    landed_batch = queue().running()
    lander_pass()
    assert queue().member(OTHER, "B1").state == queue_file.LANDED
    assert other_tip in repo.git("log", "--format=%H", "main").splitlines()
    assert fake.cancels == []
    assert not any(one.get("event") == queue_file.CANCEL
                   and one.get("batch") == landed_batch.id for one in queue().events)


@pytest.mark.parametrize("stacked", [False, True], ids=["waiting-build", "running-batch"])
def test_a_landed_run_is_cancelled_while_other_work_needs_runners(
        repo, ready, fake, lander_pass, configure, monkeypatch, stacked):
    configure(f"batches_at_once = {2 if stacked else 1}\n{CANCEL_LANDED_CI}")
    fake.word = ci.PENDING
    fake.full_word = ci.GREEN
    fake.going = lambda: True
    ready()
    lander_pass()
    first = queue().running()
    ready(OTHER, branch="other", file="other.txt")
    if stacked:
        lander_pass()
        assert queue().running().on == first.id
        assert queue().waiting() == []
    else:
        assert [member.name for member in queue().waiting()] == [OTHER]

    read_candidate = fake.read

    def read_by_commit(place, commit):
        if commit == first.candidate and repo.rev("main") == commit:
            return queue_ci.Read(ci.GREEN, ("900",), going=("900",))
        return read_candidate(place, commit)

    monkeypatch.setattr(fake, "read", read_by_commit)
    monkeypatch.setattr(fake, "read_batch",
                        lambda place, commit, _ref: read_candidate(place, commit))
    fake.words[first.candidate] = ci.GREEN
    lander_pass()

    assert queue().batch(first.id).why == batching.LANDED_WHY
    assert fake.cancels == [("101",)]


def test_a_landed_run_is_cancelled_in_an_empty_queue(
        repo, ready, fake, lander_pass, configure):
    configure(CANCEL_LANDED_CI)
    fake.going = lambda: True
    ready()
    lander_pass()
    batch = queue().running()
    lander_pass()
    assert queue().batch(batch.id).why == batching.LANDED_WHY
    assert not queue().running() and not queue().waiting()
    assert fake.cancels == [("101",)]

    lander_pass()
    assert fake.cancels == [("101",)]
    assert next(one for one in reversed(queue().events)
                if one.get("event") == queue_file.CANCEL
                and one.get("batch") == batch.id)["state"] == "done"


@pytest.mark.parametrize("failure", ["read", "cancel", "still running"])
def test_an_owed_landed_cancel_stops_retrying_in_a_paused_queue(
        repo, ready, fake, lander_pass, configure, monkeypatch, failure):
    configure(CANCEL_LANDED_CI)
    fake.going = lambda: True
    ready()
    lander_pass()
    batch = queue().running()
    reads = []
    read_batch = fake.read

    def read(place, commit, _ref):
        if (commit == batch.candidate
                and queue().batch(batch.id).why == batching.LANDED_WHY):
            reads.append(commit)
            if failure == "read":
                raise ci.ReadFailed(["gh", "run", "list"], "no network")
        return read_batch(place, commit)

    monkeypatch.setattr(fake, "read_batch", read, raising=False)
    if failure == "cancel":
        fake.cancel_refusal = "no network"
    elif failure == "still running":
        monkeypatch.setattr(fake, "_going", lambda _run: True)

    said = lander_pass()
    assert queue().batch(batch.id).why == batching.LANDED_WHY
    assert not queue().running() and not queue().waiting()
    queue_file.append("proj-a", {"event": queue_file.PAUSED, "reason": "maintenance"})
    for attempt in range(1, 7):
        said += lander_pass(attempt * (queue_ci.PUSH_TIMEOUT_S + 1))

    assert queue().paused == "maintenance"
    assert len(reads) == (4 if failure == "still running" else 3)
    assert fake.cancels == ([] if failure == "read" else [("101",)] * 3)
    [refused] = [one for one in queue().events if one.get("event") == queue_file.CANCEL
                 and one.get("batch") == batch.id and one.get("state") == "refused"]
    assert refused["attempts"] == 3
    [notice] = [line for line in said if "cancellation of unfinished candidate runs" in line]
    assert "after 3 attempts" in notice
    assert ("no network" if failure != "still running" else "101") in notice


def test_an_owed_landed_cancel_recovers_in_a_paused_queue(
        repo, ready, fake, lander_pass, configure):
    configure(CANCEL_LANDED_CI)
    fake.going = lambda: True
    fake.cancel_refusal = "no network"
    ready()
    lander_pass()
    batch = queue().running()
    lander_pass()
    assert fake.cancels == [("101",)]

    queue_file.append("proj-a", {"event": queue_file.PAUSED, "reason": "maintenance"})
    fake.cancel_refusal = None
    lander_pass()
    lander_pass()
    assert queue().paused == "maintenance"
    assert fake.cancels == [("101",), ("101",)]
    assert next(one for one in reversed(queue().events)
                if one.get("event") == queue_file.CANCEL
                and one.get("batch") == batch.id)["state"] == "done"


def test_an_absent_run_is_pushed_again_under_the_next_number_then_pauses(
        repo, ready, fake, lander_pass, tmp_path):
    ready()
    fake.word = ci.ABSENT
    lander_pass(0.0)
    lander_pass(60.0)
    assert queue().running().n == 1
    lander_pass(batching.ABSENT_S + 1)
    assert queue().batches[-1].why == batching.ABSENT_WHY
    back_from(tmp_path, ROUND, queue().batches[-1].id)
    lander_pass(batching.ABSENT_S + 2)
    assert queue().running().n == 2 and len(fake.pushes) == 2
    lander_pass(3 * batching.ABSENT_S)
    assert "absent twice" in queue().paused


def test_a_repo_with_no_ci_setting_pauses_its_queue(repo, ready, configure, capsys):
    configure("")
    ready()
    batching.step("proj-a", comms=None, say=lambda _line: None)
    assert "no ci setting" in queue().paused


def test_a_failed_read_is_tried_again_and_pauses_the_queue_after_too_many(
        repo, ready, fake, lander_pass):
    ready()
    lander_pass()

    def fails(place, commit):
        raise ci.ReadFailed(["gh", "run", "list"], "exited 1: no network")

    fake.read = fails
    for _ in range(batching.READ_FAILS_MAX - 1):
        lander_pass()
    assert queue().paused is None and queue().running() is not None
    lander_pass()
    assert "no network" in queue().paused


BAD_GATEWAY = ("exited 1: HTTP 502: Server Error (https://ci.example/runs/101/jobs)")


@pytest.fixture
def gh_host(tmp_path, monkeypatch, fake):
    """Run the real queue CI reader against a stand-in for GitHub CLI."""
    from moxi import proc

    host = SimpleNamespace(locked=False, answer=None, calls=[], probes=[])
    for name in ("GH_HOST", "GH_REPO", "GH_TOKEN", "GITHUB_TOKEN",
                 "GH_ENTERPRISE_TOKEN", "GITHUB_ENTERPRISE_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("GH_CONFIG_DIR", str(tmp_path / "gh"))

    def probe(*, timeout_s):
        host.probes.append(timeout_s)
        return host.locked

    original = proc.run

    def run(argv, **kwargs):
        if argv[0] != "gh":
            return original(argv, **kwargs)
        host.calls.append(tuple(argv))
        if host.answer is not None:
            return host.answer(argv, **kwargs)
        if host.locked is True and not (kwargs["env"].get("GH_TOKEN")
                                        or kwargs["env"].get("GITHUB_TOKEN")):
            raise subprocess.TimeoutExpired(argv, kwargs["timeout_s"])
        if argv[1:3] == ["workflow", "list"]:
            data = [{"id": 1, "path": "ci.yml"}]
        else:
            tip = argv[argv.index("--commit") + 1]
            ref = next((ref for commit, ref in reversed(fake.pushes) if commit == tip), "main")
            data = [{"headSha": tip, "workflowDatabaseId": 1, "databaseId": 101,
                     "headBranch": ref, "event": "push",
                     "status": "completed", "conclusion": "success",
                     "createdAt": "2026-01-01T12:00:00Z"}]
        return SimpleNamespace(returncode=0, stdout=json.dumps(data).encode(), stderr=b"")

    monkeypatch.setattr(terminal, "desktop_keyring_locked", probe)
    monkeypatch.setattr(proc, "run", run)
    monkeypatch.setattr(queue_ci.QueueCi, "push", lambda _ci, *args: fake.push(*args))
    monkeypatch.setattr(queue_ci.QueueCi, "remove",
                        lambda _ci, *args, **kwargs: fake.remove(*args, **kwargs))
    return host


def test_a_locked_keyring_waits_past_the_read_limit_and_then_lands(
        repo, ready, configure, gh_host, capsys):
    configure('ci = { workflows = ["ci.yml"], local = "none" }\ndirector = "director"')
    ready()
    said = []

    def step():
        outcome = batching.step("proj-a", comms=None, say=said.append, lock_wait_s=0)
        assert outcome.failed is None

    step()
    batch = queue().running()
    gh_host.calls.clear()
    gh_host.probes.clear()
    gh_host.locked = True
    passes = batching.READ_FAILS_MAX + 2
    for _ in range(passes):
        step()
        assert queue().paused is None
        assert queue().running().id == batch.id
    assert not gh_host.calls
    assert gh_host.probes == [2.0] * passes
    assert len([one for one in said if "unlock" in one.lower()]) == 1
    assert len([one for one in queue().told if "unlock" in one["text"].lower()]) == 1
    assert main(["queue", "--repo", "proj-a"]) == 0
    assert "desktop keyring" in capsys.readouterr().out
    assert main(["queue", "--repo", "proj-a", "--json"]) == 0
    assert "desktop keyring" in json.loads(capsys.readouterr().out)["repos"][0]["keyring_wait"]

    gh_host.locked = False
    step()
    assert gh_host.calls
    assert repo.rev("main") == batch.candidate
    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert any("resuming GitHub CI" in one for one in said)
    assert main(["queue", "--repo", "proj-a"]) == 0
    assert "desktop keyring" not in capsys.readouterr().out


@pytest.mark.parametrize("token", ["GH_TOKEN", "GITHUB_TOKEN"])
def test_an_env_token_reads_ci_with_a_locked_keyring(
        repo, ready, gh_host, monkeypatch, token):
    gh_host.locked = True
    monkeypatch.setenv(token, "test-token")
    ready()
    for _ in range(2):
        assert batching.step("proj-a", comms=None, lock_wait_s=0).failed is None
    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert gh_host.calls and not gh_host.probes


@pytest.mark.parametrize("action", ["cancel", "rerun"])
def test_a_github_action_waits_for_the_keyring_and_runs_once(
        repo, ready, gh_host, fake, monkeypatch, action):
    # Let the CI reads run while the action still needs gh to use the keyring.
    monkeypatch.setattr(queue_ci.QueueCi, "read_batch", lambda _ci, *args: fake.read_batch(*args))
    monkeypatch.setattr(queue_ci.QueueCi, "read_full",
                        lambda _ci, *args: fake.read_full(*args))
    monkeypatch.setattr(queue_ci.QueueCi, "latest_jobs",
                        lambda _ci, *args: fake.latest_jobs(*args))
    monkeypatch.setattr(queue_ci.QueueCi, "red_jobs",
                        lambda _ci, *args, **kwargs: fake.red_jobs(*args, **kwargs))
    ready()
    assert batching.step("proj-a", comms=None, lock_wait_s=0).failed is None
    batch = queue().running()
    fake.word = ci.RED
    fake.going = (lambda: True) if action == "cancel" else None

    def respond(argv, **_kwargs):
        assert argv[1:3] == ["run", action]
        fake.word = ci.GREEN
        fake.going = None
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    gh_host.answer = respond
    gh_host.locked = True
    for _ in range(2):
        outcome = batching.step("proj-a", comms=None, lock_wait_s=0)
        assert outcome.failed is None and queue().running().id == batch.id
    assert not gh_host.calls and queue().keyring_wait is not None

    gh_host.locked = False
    for _ in range(4):
        assert batching.step("proj-a", comms=None, lock_wait_s=0).failed is None
    assert [one[2] for one in gh_host.calls] == [action]
    assert queue().member(ROUND, "B1").state == queue_file.LANDED


def test_an_ended_batch_waits_to_cancel_once_and_then_waits_for_github(
        repo, ready, gh_host, fake, monkeypatch):
    monkeypatch.setattr(queue_ci.QueueCi, "read_batch", lambda _ci, *args: fake.read_batch(*args))
    monkeypatch.setattr(queue_ci.QueueCi, "read_full",
                        lambda _ci, *args: fake.read_full(*args))
    fake.word = ci.PENDING
    fake.going = lambda: True
    gh_host.answer = lambda *_args, **_kwargs: SimpleNamespace(
        returncode=0, stdout="", stderr="")
    ready()

    def step(now_s):
        return batching.step("proj-a", comms=None, clock=lambda: now_s, lock_wait_s=0)

    assert step(1.0).failed is None
    batch = queue().running()
    joining.leave(ROUND, "B1", by="coder")
    gh_host.locked = True
    assert step(2.0).failed is None
    assert queue().batch(batch.id).ended and not gh_host.calls
    assert queue().keyring_wait is not None

    gh_host.locked = False
    assert step(3.0).failed is None
    assert step(4.0).failed is None
    assert [one[2] for one in gh_host.calls] == ["cancel"]
    fake.going = None
    assert step(5.0).failed is None
    assert next(one for one in reversed(queue().events)
                if one.get("event") == queue_file.CANCEL
                and one.get("batch") == batch.id)["state"] == "done"


@pytest.mark.parametrize("locked", [True, None], ids=["locked", "unresponsive"])
def test_the_shared_teller_keeps_notices_owed_and_ci_reads_when_it_can(
        repo, ready, gh_host, configure, monkeypatch, locked):
    if not modules.available("comms"):
        pytest.skip("comms is not installed")
    api = telling.comms_api()
    assert api is not None
    secrets = pytest.importorskip("moxi_comms.secrets")
    teller = pytest.importorskip("moxi_comms.teller")

    configure('ci = { workflows = ["ci.yml"], local = "none" }\ndirector = "director"')
    gh_host.locked = locked
    now = [60.0]
    attempts, delivered = [], []
    result = "locked" if locked else "timeout"

    class LockedError(Exception):
        name = "org.freedesktop.Secret.Error.IsLocked"

    def read_keyring(_service, _entry):
        attempts.append(result)
        if result == "timeout":
            raise TimeoutError("the test keyring did not answer")
        if result == "locked":
            raise LockedError("the test keyring is locked")
        return "test-token"

    resolver = secrets.KeychainResolver(
        backend=SimpleNamespace(priority=1, get_password=read_keyring))

    def send(_module, _name, to, text, **_kwargs):
        try:
            assert resolver.get("notices")["value"] == "test-token"
        except secrets.KeyringUnavailable as exc:
            return api.SendResult("failed", refusal=api.Refusal(exc.code, str(exc)))
        delivered.append((tuple(to), text))
        return api.SendResult("sent", message_id=f"message-{len(delivered)}",
                              recipients=tuple(api.Recipient(name, "live") for name in to))

    monkeypatch.setattr(secrets, "_recent_failure", None)
    monkeypatch.setattr(secrets, "time", SimpleNamespace(monotonic=lambda: now[0]))
    monkeypatch.setattr(teller, "_clock", lambda: now[0])
    monkeypatch.setattr(teller, "_queue_owner", lambda: "")
    monkeypatch.setattr(teller, "_send_as", send)

    notice = telling.Teller("proj-a", comms=api)
    texts = [f"Owed notice {index}" for index in range(4)]
    for index, text in enumerate(texts):
        notice.tell("director", "owed", f"owed:{index}", text)
    assert len(attempts) == 1 and not delivered
    ready()
    gh_host.calls.clear()
    for _ in range(2):
        now[0] += 60.0
        outcome = batching.step("proj-a", comms=api, lock_wait_s=0)
        assert outcome.failed is None and queue().paused is None
    assert bool(gh_host.calls) is (locked is None)
    assert not delivered
    owed = {one.text: one.state for one in api.told_records("rounds")
            if one.text in texts}
    assert owed == dict.fromkeys(texts, "trying")

    gh_host.locked = False
    result = "ok"
    for _ in range(3):
        now[0] += 60.0
        assert batching.step("proj-a", comms=api, lock_wait_s=0).failed is None
    assert gh_host.calls
    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert Counter(text for to, text in delivered if to == ("director",)
                   and text in texts) == Counter(texts)
    assert sum("unlock the desktop keyring" in text.lower() for _, text in delivered) == (
        1 if locked else 0)


def server_error(place, commit):
    raise ci.ReadFailed(["gh", "run", "view", "101"], BAD_GATEWAY)


def test_a_read_that_fails_with_a_server_error_is_waited_out_and_the_batch_lands(
        repo, ready, fake, lander_pass):
    ready()
    lander_pass(0.0)
    batch = queue().running()
    reads = fake.read
    fake.read = server_error
    said = lander_pass(10.0)
    assert any("server error" in line for line in said)
    now = 10.0
    for served in range(1, batching.READ_FAILS_MAX):
        now += batching.server_wait_s(served)
        lander_pass(now)
    failed = [one for one in queue().running().runs if one.get("kind") == "read failed"]
    assert len(failed) == batching.READ_FAILS_MAX and now < 15 * 60.0
    assert all(one.get("is_server_error") is True for one in failed)
    assert queue().paused is None and queue().running().id == batch.id
    fake.read = reads
    lander_pass(now + batching.server_wait_s(batching.READ_FAILS_MAX))
    assert repo.rev("main") == batch.candidate
    assert queue().member(ROUND, "B1").state == queue_file.LANDED


def test_a_server_error_read_again_before_its_wait_is_not_read(
        repo, ready, fake, lander_pass):
    ready()
    lander_pass(0.0)
    calls: list[str] = []

    def counted(place, commit):
        calls.append(commit)
        server_error(place, commit)

    fake.read = counted
    lander_pass(100.0)
    lander_pass(100.0 + batching.SERVER_WAIT_S - 1)
    assert len(calls) == 1
    lander_pass(100.0 + batching.SERVER_WAIT_S)
    assert len(calls) == 2
    lander_pass(100.0 + 2 * batching.SERVER_WAIT_S)
    assert len(calls) == 2
    assert batching.server_wait_s(9) == batching.SERVER_WAIT_MAX_S


def test_a_server_error_that_lasts_past_its_minutes_pauses_the_queue_saying_so(
        repo, ready, fake, lander_pass):
    ready()
    lander_pass(0.0)
    fake.read = server_error
    bound = 15 * 60.0
    now = 1.0
    lander_pass(now)
    while now + batching.SERVER_WAIT_MAX_S < 1.0 + bound:
        now += batching.SERVER_WAIT_MAX_S
        lander_pass(now)
        assert queue().paused is None
    lander_pass(1.0 + bound)
    assert "server error on every read for 15 minutes" in queue().paused
    assert "502" in queue().paused


def test_a_server_error_counts_at_once_where_its_minutes_are_0(
        repo, ready, fake, lander_pass, configure):
    configure('ci = { workflows = ["ci.yml"], local = "none" }\nci_server_error_minutes = 0')
    ready()
    lander_pass(0.0)
    fake.read = server_error
    for now in range(batching.READ_FAILS_MAX):
        lander_pass(float(now))
    assert "could not be read 5 times in a row" in queue().paused


def test_a_read_that_goes_between_failed_reads_ends_their_run(
        repo, ready, fake, lander_pass):
    ready()
    fake.word = ci.PENDING
    lander_pass()
    reads = fake.read

    def fails(place, commit):
        raise ci.ReadFailed(["gh", "run", "list"], "exited 1: no network")

    for _ in range(3):
        fake.read = fails
        for _ in range(batching.READ_FAILS_MAX - 1):
            lander_pass()
        fake.read = reads
        lander_pass()
    assert queue().paused is None and queue().running() is not None


# -- a run still running -----------------------------------------------------------------

class Runs:
    """What `status` and `jobs` print, stood in for so a real `queue_ci.QueueCi` reads
    it: one run, `id` (101), of a workflow read by its jobs `linux` and `web`, at
    whatever commit is read. It starts going, `linux` failed and `web` still running."""

    WORKFLOW = ci.Workflow("ci.yml", ("linux", "web"))

    def __init__(self):
        self.id = 101
        self.restart()

    def restart(self) -> None:
        self.status, self.conclusion = "in_progress", ""
        self.jobs = [{"name": "linux", "status": "completed", "conclusion": "failure"},
                     {"name": "web", "status": "in_progress", "conclusion": ""}]

    def finish(self) -> None:
        self.status, self.conclusion = "completed", "failure"
        self.jobs[1] = {"name": "web", "status": "completed", "conclusion": "success"}

    def red_going(self) -> None:
        """Every gate has ended, one red, while an ungated job still runs."""
        self.status, self.conclusion = "in_progress", ""
        self.jobs = [{"name": "linux", "status": "completed", "conclusion": "failure"},
                     {"name": "web", "status": "completed", "conclusion": "success"},
                     {"name": "macos", "status": "in_progress", "conclusion": ""}]

    def green_going(self) -> None:
        """The run goes on, both jobs it is read by green and a job it is not read by,
        `macos`, still running."""
        self.status, self.conclusion = "in_progress", ""
        self.jobs = [{"name": name, "status": "completed", "conclusion": "success"}
                     for name in ("linux", "web")]
        self.jobs.append({"name": "macos", "status": "in_progress", "conclusion": ""})

    def green_cancelled(self) -> None:
        """The run was cancelled elsewhere after every gate ended green."""
        self.status, self.conclusion = "completed", "cancelled"
        self.jobs = [{"name": name, "status": "completed", "conclusion": "success"}
                     for name in ("linux", "web")]

    def read_runs(self, found, *, values, cwd, is_candidate=False, pushed_ref=None):
        run = {"databaseId": self.id, "workflowDatabaseId": 11, "headSha": values["tip"],
               "status": self.status, "conclusion": self.conclusion,
               "createdAt": "2026-11-01T10:00:00Z"}
        each, whole = ci.reading([self.WORKFLOW], {"ci.yml": 11}, [run], values["tip"],
                                 jobs_of=lambda _run: self.jobs)
        return ci.Reading(values["tip"], (), (), each, whole), (run,)


def read_through_queue_ci(fake, monkeypatch, *, main: bool = False) -> Runs:
    """Read the candidate's CI (and, with `main`, the target's full run) through a real
    `queue_ci.QueueCi` over `Runs`; the rest of `fake` stays."""
    runs = Runs()
    monkeypatch.setattr(ci, "read_runs", runs.read_runs)
    real = queue_ci.QueueCi(ci.Declared(
        workflows=(Runs.WORKFLOW,), local=None, local_timeout_s=None, remote=None,
        status=(), ids=(), status_timeout_s=1), local_log=Path("local.log"))
    fake.read = real.read
    fake.going = lambda: runs.status != "completed"
    if main:
        fake.read_full = real.read_full
    return runs


def read_events() -> list[dict]:
    return [one for one in queue().batches[-1].runs if one.get("kind") == batching.READ]


def test_a_red_job_in_a_running_run_reads_pending_and_nothing_is_rerun(
        repo, ready, fake, lander_pass, monkeypatch):
    # Guard: a pending gate keeps every workflow from the cancellation path.
    ready()
    read_through_queue_ci(fake, monkeypatch)
    lander_pass()
    said = lander_pass()
    assert fake.reruns == [] and fake.failure_reads == []
    kinds = [one.get("kind") for one in queue().batches[-1].runs]
    assert batching.READ_FAILED not in kinds and batching.RERUN not in kinds
    assert [(one["reading"], one["running"]) for one in read_events()] == [
        (ci.PENDING, ["101"])]
    batch = queue().batches[-1].id
    assert f"lander of proj-a: batch {batch}: waiting for gating jobs web" in said


def test_a_red_gating_read_cancels_ungated_work_then_reruns_in_a_later_pass(
        repo, ready, fake, lander_pass, monkeypatch):
    ready()
    fake.failed = [IN_SCOPED]
    runs = read_through_queue_ci(fake, monkeypatch)
    runs.red_going()

    lander_pass(0.0)
    lander_pass(1.0)
    assert fake.cancels == [("101",)] and fake.reruns == []
    cancel = [one for one in queue().events
              if one.get("event") == queue_file.CANCEL][-1]
    assert (cancel["state"], cancel["runs"], cancel["asked_s"]) == (
        "asked", ["101"], 1.0)

    lander_pass(2.0)
    assert fake.reruns == [] and fake.failure_reads == []
    assert read_events()[-1]["reading"] == ci.PENDING
    assert read_events()[-1]["cancelling"] == ["101"]

    runs.finish()
    lander_pass(3.0)
    assert fake.reruns == []
    assert [one["state"] for one in queue().events
            if one.get("event") == queue_file.CANCEL][-1] == "done"
    lander_pass(4.0)
    assert fake.reruns == [(("101",), True)] and fake.failure_reads == []


def test_cancelled_jobs_carried_by_the_failed_rerun_are_rerun_by_latest_job(
        repo, ready, fake, lander_pass, tmp_path):
    ready()
    fake.word = queue_ci.CANCELLED
    fake.jobs = [
        {"run": "101", "job": "1", "name": "linux",
         "status": "completed", "conclusion": "failure", "started_at": "1"},
        {"run": "101", "job": "2", "name": "macos",
         "status": "completed", "conclusion": "cancelled", "started_at": "2"},
        {"run": "101", "job": "3", "name": "windows",
         "status": "completed", "conclusion": "cancelled", "started_at": "3"},
    ]
    lander_pass()
    lander_pass()
    assert fake.reruns == [(("101",), True)]

    fake.word = ci.GREEN
    fake.jobs = [
        {"run": "101", "job": "4", "name": "linux",
         "status": "completed", "conclusion": "success", "started_at": "4"},
        {"run": "101", "job": "5", "name": "macos",
         "status": "completed", "conclusion": "cancelled", "started_at": "2"},
        {"run": "101", "job": "6", "name": "windows",
         "status": "completed", "conclusion": "cancelled", "started_at": "3"},
    ]
    lander_pass()
    assert fake.job_reruns == [("101", "5")]
    assert queue().member(ROUND, "B1").state == queue_file.IN_BATCH

    # The host has accepted the first job rerun but its attempt is not visible yet.
    lander_pass()
    assert fake.job_reruns == [("101", "5")]

    # Once visible, a running attempt holds the next job-specific rerun.
    fake.going = lambda: True
    fake.jobs = [
        {"run": "101", "job": "9", "name": "linux",
         "status": "completed", "conclusion": "success", "started_at": "9"},
        {"run": "101", "job": "7", "name": "macos",
         "status": "in_progress", "conclusion": "", "started_at": "7"},
        {"run": "101", "job": "10", "name": "windows",
         "status": "completed", "conclusion": "cancelled", "started_at": "3"},
    ]
    lander_pass()
    assert fake.job_reruns == [("101", "5")]

    fake.going = lambda: False
    fake.jobs[1].update(status="completed", conclusion="success")
    lander_pass()
    assert fake.job_reruns == [("101", "5"), ("101", "10")]
    assert queue().member(ROUND, "B1").state == queue_file.IN_BATCH

    # The last job-specific rerun must also become visible before the batch lands.
    lander_pass()
    assert queue().member(ROUND, "B1").state == queue_file.IN_BATCH

    fake.jobs = [
        {"run": "101", "job": "11", "name": "linux",
         "status": "completed", "conclusion": "success", "started_at": "11"},
        {"run": "101", "job": "12", "name": "macos",
         "status": "completed", "conclusion": "success", "started_at": "12"},
        {"run": "101", "job": "13", "name": "windows",
         "status": "completed", "conclusion": "success", "started_at": "13"},
    ]
    lander_pass()
    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    checks = [one for one in queue().batches[0].runs
              if one.get("kind") == batching.RERUN_CANCELLED]
    assert [one.get("state") for one in checks] == ["checked", "asked", "asked"]
    assert events(tmp_path, ROUND, ci.READ)[-1]["reading"] == ci.GREEN


def test_a_cancelled_job_waits_for_its_runs_new_attempt(
        repo, ready, fake, lander_pass):
    ready()
    fake.word = queue_ci.CANCELLED
    fake.read = lambda _place, _commit: queue_ci.Read(
        fake.word, ("101", "102"), going=("101", "102") if (
            fake.going is not None and fake.going()) else ())
    fake.jobs = [
        {"run": "101", "job": "1", "name": "linux",
         "status": "completed", "conclusion": "failure", "started_at": "1"},
        {"run": "102", "job": "2", "name": "macos",
         "status": "completed", "conclusion": "cancelled", "started_at": "2"},
        {"run": "102", "job": "3", "name": "linux",
         "status": "completed", "conclusion": "failure", "started_at": "3"},
    ]
    lander_pass()
    lander_pass()

    fake.word = ci.GREEN
    fake.jobs = [
        {"run": "101", "job": "4", "name": "linux",
         "status": "completed", "conclusion": "success", "started_at": "4"},
        {"run": "102", "job": "2", "name": "macos",
         "status": "completed", "conclusion": "cancelled", "started_at": "2"},
        {"run": "102", "job": "3", "name": "linux",
         "status": "completed", "conclusion": "failure", "started_at": "3"},
    ]
    lander_pass()
    assert fake.job_reruns == []

    fake.jobs = [
        {"run": "101", "job": "4", "name": "linux",
         "status": "completed", "conclusion": "success", "started_at": "4"},
        {"run": "102", "job": "5", "name": "linux",
         "status": "completed", "conclusion": "success", "started_at": "5"},
        {"run": "102", "job": "6", "name": "macos",
         "status": "completed", "conclusion": "cancelled", "started_at": "2"},
    ]
    lander_pass()
    assert fake.job_reruns == [("102", "6")]


def test_the_targets_green_rerun_retries_a_carried_cancelled_job(
        repo, fake):
    head = repo.rev("main")
    fake.full_word = queue_ci.CANCELLED
    fake.jobs = [
        {"run": "303", "job": "1", "name": "linux",
         "status": "completed", "conclusion": "failure", "started_at": "1"},
        {"run": "303", "job": "2", "name": "macos",
         "status": "completed", "conclusion": "cancelled", "started_at": "2"},
    ]
    lander = batching._Pass(
        "proj-a", settings=settings.load(), candidate_ci=fake, env=None, comms=None,
        say=lambda _line: None, clock=lambda: 1.0, lock_wait_s=0)

    assert lander.head_state(head) == (None, True)
    fake.full_word = ci.GREEN
    fake.jobs = [
        {"run": "303", "job": "3", "name": "linux",
         "status": "completed", "conclusion": "success", "started_at": "3"},
        {"run": "303", "job": "4", "name": "macos",
         "status": "completed", "conclusion": "cancelled", "started_at": "2"},
    ]
    fake.job_rerun_refusal = "the host refused"
    assert lander.head_state(head) == (None, True)
    assert fake.job_reruns == [("303", "4")]

    fake.job_rerun_refusal = None
    assert lander.head_state(head) == (None, True)
    assert fake.job_reruns == [("303", "4"), ("303", "4")]
    assert queue().main_at(head) is None

    fake.jobs = [
        {"run": "303", "job": "3", "name": "linux",
         "status": "completed", "conclusion": "success", "started_at": "3"},
        {"run": "303", "job": "5", "name": "macos",
         "status": "completed", "conclusion": "success", "started_at": "5"},
    ]
    known, going = lander.head_state(head)
    assert going is False and known is not None and known["event"] == queue_file.GREEN


# -- a job that has not had its try ------------------------------------------------------

def attempt(name: str, conclusion: str, at: int, run: str = "101") -> dict:
    """One job's attempt as `latest_jobs` lists it, its id and start time both `at`;
    still going while `conclusion` is empty."""
    return {"run": run, "job": str(at), "name": name, "started_at": str(at),
            "status": "completed" if conclusion else "in_progress",
            "conclusion": conclusion}


def untried_red(ready, fake, lander_pass, *, members: int = 2,
                second: tuple[str, str] = ("success", "failure")) -> list[str]:
    """`members` rounds in one batch whose first attempt has `linux` failed and `macos`
    cancelled before it ran, its one rerun asked and read going, and its jobs then
    ending as `second` says for `linux` and `macos`, read red (cancelled when neither
    failed). The names; the next pass reads that red."""
    names = ready_many(ready, members)
    fake.word = ci.RED
    fake.failed = [{"job": "macos", "test": "tests/test_a.py::test_one"}]
    fake.jobs = [attempt("linux", "failure", 1), attempt("macos", "cancelled", 2)]
    lander_pass(0.0)
    lander_pass(0.0)
    assert fake.reruns == [(("101",), True)]
    fake.word = ci.PENDING
    fake.jobs = [attempt("linux", "", 3), attempt("macos", "", 4)]
    lander_pass(1.0)
    fake.word = ci.RED if "failure" in second else queue_ci.CANCELLED
    fake.jobs = [attempt("linux", second[0], 3), attempt("macos", second[1], 4)]
    return names


def untried_reruns(batch_id: str) -> list[dict]:
    return [one for one in queue().batch(batch_id).runs
            if one.get("kind") == batching.RERUN and one.get("why") == batching.UNTRIED_WHY]


def kinds_of(batch_id: str) -> list[str]:
    return [one.get("kind") for one in queue().batch(batch_id).runs]


def test_a_job_cancelled_before_its_try_is_rerun_alone_and_the_batch_lands(
        repo, ready, fake, lander_pass):
    names = untried_red(ready, fake, lander_pass)
    batch = queue().running()
    said = lander_pass(2.0)
    assert fake.job_reruns == [("101", "4")]
    assert batching.FAILURES not in kinds_of(batch.id)
    assert (f"lander of proj-a: batch {batch.id}: rerunning job macos by job, 1 of 2: it "
            "ended cancelled in its attempt before, so it has not had its try") in said
    (record,) = untried_reruns(batch.id)
    assert {key: record[key] for key in ("state", "runs", "run", "job", "name",
                                          "started_at", "conclusion", "code")} == {
        "state": "asked", "runs": ["101"], "run": "101", "job": "4", "name": "macos",
        "started_at": "4", "conclusion": "failure", "code": 0}

    # The host has taken the ask, but the job's new attempt does not show yet.
    lander_pass(3.0)
    assert fake.job_reruns == [("101", "4")]
    assert not queue().batch(batch.id).ended

    fake.word = ci.GREEN
    fake.jobs = [attempt("linux", "success", 3), attempt("macos", "success", 5)]
    lander_pass(4.0)
    assert [queue().member(name, "B1").state for name in names] == [
        queue_file.LANDED, queue_file.LANDED]
    assert queue().batch(batch.id).why == batching.LANDED_WHY
    assert batching.FAILURES not in kinds_of(batch.id)
    assert fake.reruns == [(("101",), True)] and fake.job_reruns == [("101", "4")]


def test_red_again_after_the_untried_jobs_rerun_takes_the_red_path(
        repo, ready, fake, lander_pass):
    untried_red(ready, fake, lander_pass)
    batch = queue().running()
    lander_pass(2.0)
    fake.jobs = [attempt("linux", "success", 3), attempt("macos", "failure", 5)]
    lander_pass(3.0)
    assert fake.job_reruns == [("101", "4")] and fake.reruns == [(("101",), True)]
    assert batching.FAILURES in kinds_of(batch.id)
    assert queue().batch(batch.id).why == batching.HALVED_WHY


def test_a_job_cancelled_again_and_again_is_rerun_twice_then_takes_the_red_path(
        repo, ready, fake, lander_pass):
    untried_red(ready, fake, lander_pass, second=("success", "cancelled"))
    batch = queue().running()
    lander_pass(2.0)
    assert fake.job_reruns == [("101", "4")]
    fake.jobs = [attempt("linux", "success", 3), attempt("macos", "cancelled", 6)]
    said = lander_pass(3.0)
    assert fake.job_reruns == [("101", "4"), ("101", "6")]
    assert any("rerunning job macos by job, 2 of 2" in line for line in said)
    fake.jobs = [attempt("linux", "success", 3), attempt("macos", "cancelled", 8)]
    lander_pass(4.0)
    assert fake.job_reruns == [("101", "4"), ("101", "6")]
    assert batching.FAILURES in kinds_of(batch.id)
    assert queue().batch(batch.id).why == batching.HALVED_WHY


def test_a_job_that_failed_twice_beside_one_cancelled_first_reruns_nothing_more(
        repo, ready, fake, lander_pass):
    untried_red(ready, fake, lander_pass, second=("failure", "failure"))
    batch = queue().running()
    lander_pass(2.0)
    assert fake.job_reruns == [] and fake.reruns == [(("101",), True)]
    assert batching.FAILURES in kinds_of(batch.id)
    assert queue().batch(batch.id).why == batching.HALVED_WHY


def test_a_job_that_failed_after_its_cancel_is_rerun_once_and_ends_failed_again(
        repo, ready, fake, lander_pass):
    untried_red(ready, fake, lander_pass, second=("success", "failure"))
    batch = queue().running()
    lander_pass(2.0)
    fake.jobs = [attempt("linux", "success", 3), attempt("macos", "cancelled", 5)]
    lander_pass(3.0)
    assert fake.job_reruns == [("101", "4")]
    assert queue().batch(batch.id).why == batching.HALVED_WHY


def test_a_lander_restarted_after_the_ask_reads_it_and_asks_nothing_again(
        repo, ready, fake, lander_pass):
    names = untried_red(ready, fake, lander_pass)
    lander_pass(2.0)
    assert fake.job_reruns == [("101", "4")]

    # A new lander, on the same queue log and the same CI host, before the ask shows.
    again = FakeCi()
    again.pushes, again.word, again.jobs = list(fake.pushes), fake.word, fake.jobs
    for now in (3.0, 4.0):
        batching.step("proj-a", candidate_ci=again, comms=None, say=lambda _line: None,
                      clock=lambda now=now: now, lock_wait_s=0)
    assert again.job_reruns == [] and again.reruns == []
    assert not any(member.state == queue_file.LANDED
                   for member in (queue().member(name, "B1") for name in names))

    again.word = ci.GREEN
    again.jobs = [attempt("linux", "success", 3), attempt("macos", "success", 5)]
    batching.step("proj-a", candidate_ci=again, comms=None, say=lambda _line: None,
                  clock=lambda: 5.0, lock_wait_s=0)
    assert [queue().member(name, "B1").state for name in names] == [
        queue_file.LANDED, queue_file.LANDED]
    assert again.job_reruns == [] and fake.job_reruns == [("101", "4")]


def test_an_untried_jobs_rerun_is_asked_after_the_cancel_and_never_cancelled(
        repo, ready, fake, lander_pass):
    ready()
    fake.workflows = ({"path": "ci.yml", "id": 11, "reading": ci.RED,
                       "jobs": [{"name": "linux", "reading": ci.GREEN},
                                {"name": "macos", "reading": ci.RED}]},)
    fake.word = ci.RED
    fake.jobs = [attempt("linux", "failure", 1), attempt("macos", "cancelled", 2),
                 attempt("docs", "success", 3)]
    lander_pass(0.0)
    lander_pass(0.0)
    assert fake.reruns == [(("101",), True)]

    # Red again with a job that gates nothing still going: the lander cancels it first.
    fake.going = lambda: True
    fake.jobs = [attempt("linux", "success", 4), attempt("macos", "failure", 5),
                 attempt("docs", "", 6)]
    lander_pass(1.0)
    assert fake.cancels == [("101",)] and fake.job_reruns == []
    fake.jobs[2] = attempt("docs", "cancelled", 6)
    lander_pass(2.0)
    assert fake.job_reruns == []
    assert [one["state"] for one in queue().events
            if one.get("event") == queue_file.CANCEL] == ["asked", "done"]
    lander_pass(3.0)
    assert fake.job_reruns == [("101", "5")]
    batch = queue().running()
    assert batching.FAILURES not in kinds_of(batch.id)
    done_at = next(at for at, one in enumerate(queue().events)
                   if one.get("event") == queue_file.CANCEL and one.get("state") == "done")
    asked_at = next(at for at, one in enumerate(queue().events)
                    if one.get("why") == batching.UNTRIED_WHY)
    assert done_at < asked_at

    # The job's new attempt runs: the read waits on it, past the cancel's bound too.
    fake.cancelled_runs.clear()
    fake.jobs[1] = attempt("macos", "", 7)
    fake.read = lambda _place, _commit: queue_ci.Read(
        ci.PENDING, ("101",), fake.workflows, going=("101",), running=("101",),
        waiting=("macos",))
    for now in (4.0, 1.0 + queue_ci.PUSH_TIMEOUT_S, 2.0 + 2 * queue_ci.PUSH_TIMEOUT_S):
        lander_pass(now)
        assert fake.cancels == [("101",)]
        assert "cancelling" not in [one for one in queue().batch(batch.id).runs
                                    if one.get("kind") == batching.READ][-1]
    del fake.read
    fake.going = None
    fake.word = ci.GREEN
    fake.jobs[1] = attempt("macos", "success", 7)
    lander_pass(3.0 + 2 * queue_ci.PUSH_TIMEOUT_S)
    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert fake.cancels == [("101",)] and fake.job_reruns == [("101", "5")]


def test_a_log_with_no_untried_rerun_takes_the_steps_it_took(
        repo, ready, fake, lander_pass):
    # The one rerun recorded no job list, as one recorded by an older lander may not.
    names = ready_many(ready, 2)
    fake.word = ci.RED
    fake.failed = [{"job": "macos", "test": "tests/test_a.py::test_one"}]
    lander_pass(0.0)
    lander_pass(0.0)
    batch = queue().running()
    rerun = next(one for one in batch.runs if one.get("kind") == batching.RERUN)
    assert rerun["before_jobs"] == []
    fake.jobs = [attempt("linux", "success", 3), attempt("macos", "failure", 4)]
    lander_pass(batching.ABSENT_S)
    assert fake.job_reruns == []
    assert [one.get("why") for one in queue().batch(batch.id).runs
            if one.get("kind") == batching.RERUN] == [batching.RED_WHY]
    assert batching.FAILURES in kinds_of(batch.id)
    assert queue().batch(batch.id).why == batching.HALVED_WHY
    assert len(names) == 2


def test_an_untried_rerun_record_leaves_the_older_readings_as_they_were():
    # The record as the lander writes it, by its stored words, so the reading of a
    # lander that has no name for it is held too.
    built = {"event": queue_file.BATCH, "state": queue_file.BUILT, "id": "b-1", "n": 1,
             "main": "m" * 40, "branch": "queue-b-1", "members": [],
             "candidate": "c" * 40}
    first = {"event": queue_file.RUN, "batch": "b-1", "kind": batching.RERUN,
             "why": batching.RED_WHY, "runs": ["101"], "before_jobs": [], "at_s": 1.0,
             "code": 0, "said": ""}
    head_first = {"event": queue_file.RUN, "head": "h" * 40, "kind": batching.RERUN,
                  "runs": ["303"], "at_s": 1.0, "code": 0, "said": "",
                  "before_jobs": []}
    untried = {"kind": "rerun", "why": "untried", "state": "asked",
               "runs": ["101"], "run": "101", "job": "4", "name": "macos",
               "started_at": "4", "conclusion": "failure", "at_s": 2.0, "code": 0,
               "said": ""}
    without = queue_file.fold("proj-a", [built, first, head_first])
    found = queue_file.fold("proj-a", [
        built, first, {"event": queue_file.RUN, "batch": "b-1", **untried},
        head_first, {"event": queue_file.RUN, "head": "h" * 40,
                     **{**untried, "runs": ["303"], "run": "303"}}])
    runs = found.batch("b-1").runs
    assert [one.get("why") for one in runs] == [batching.RED_WHY, "untried"]
    assert batching._newest(runs, batching.RERUN, why=batching.RED_WHY) is runs[0]
    assert batching._newest(found.head_runs, batching.RERUN, why=None) is \
        found.head_runs[0]
    assert found.candidate_runs == without.candidate_runs
    assert found.mains == without.mains and found.paused == without.paused
    assert queue_view.lines(found, lander_runs=True, now_s=3.0) == queue_view.lines(
        without, lander_runs=True, now_s=3.0)


def test_a_refused_untried_rerun_is_asked_again_once_then_takes_the_red_path(
        repo, ready, fake, lander_pass):
    untried_red(ready, fake, lander_pass)
    batch = queue().running()
    fake.job_rerun_refusal = "the host refused"
    said = lander_pass(2.0)
    assert (f"lander of proj-a: batch {batch.id}: rerun of untried job macos failed: "
            "the host refused") in said
    assert batching.FAILURES not in kinds_of(batch.id)
    lander_pass(2.0)
    assert fake.job_reruns == [("101", "4"), ("101", "4")]
    assert [(one["state"], one["said"]) for one in untried_reruns(batch.id)] == [
        ("refused", "the host refused"), ("refused", "the host refused")]
    lander_pass(2.0)
    assert len(fake.job_reruns) == 2
    assert queue().batch(batch.id).why == batching.HALVED_WHY


def test_an_untried_rerun_that_never_shows_takes_the_red_path_after_absent_s(
        repo, ready, fake, lander_pass):
    untried_red(ready, fake, lander_pass)
    batch = queue().running()
    lander_pass(2.0)
    lander_pass(1.0 + batching.ABSENT_S)
    assert not queue().batch(batch.id).ended
    said = lander_pass(2.0 + batching.ABSENT_S)
    assert (f"lander of proj-a: batch {batch.id}: the rerun of untried job macos showed "
            f"no new attempt in {int(batching.ABSENT_S)} s: the run is read red") in said
    assert fake.job_reruns == [("101", "4")]
    assert queue().batch(batch.id).why == batching.HALVED_WHY


# -- moving a queued job ----------------------------------------------------------------

def movable(run: str = "101", name: str = "mac tests", wait_s: float = 1260.0
            ) -> queue_ci.MoveJob:
    return queue_ci.MoveJob(run, name, wait_s)


def test_a_waiting_job_is_cancelled_then_routed_rerun_and_unrouted(
        repo, ready, configure, fake, lander_pass):
    configure(MOVE_CI)
    ready()
    fake.word = ci.PENDING
    fake.going = lambda: True
    lander_pass()
    batch = queue().running()
    fake.move_checks[str(batch.candidate)] = queue_ci.MoveCheck(
        (movable(),), 5, to_free=True)

    lander_pass(1260.0)
    assert fake.cancels == [("101",)] and fake.routes == []
    assert any("queued-job move in flight" in line and "mac tests" in line
               for line in queue_view.lines(queue(), lander_runs=True, now_s=1260.0))
    lander_pass(1261.0)
    assert fake.routes == []
    lander_pass(1262.0)

    assert fake.routes == ["route", "unroute"]
    assert fake.reruns == [(("101",), True)]
    records = [one for one in queue().batch(batch.id).runs
               if one.get("kind") in (batching.MOVE_ROUTE, batching.MOVE_RERUN,
                                      batching.MOVE_UNROUTE, batching.MOVE)]
    assert [one["kind"] for one in records] == [
        batching.MOVE_ROUTE, batching.MOVE_RERUN, batching.MOVE_UNROUTE, batching.MOVE]
    assert records[-1]["state"] == "moved"
    assert records[-1]["jobs"] == [{"run": "101", "name": "mac tests",
                                     "wait_s": 1260.0}]
    assert records[-1]["label_count"] == 5
    assert not any(one.get("kind") == batching.RERUN for one in queue().batch(batch.id).runs)
    assert any("queued-job move: batch" in line and "moved" in line
               and "route window" in line
               for line in queue_view.lines(queue(), lander_runs=True, now_s=1262.0))

    fake.going = lambda: False
    fake.word = ci.RED
    lander_pass(1263.0)
    assert fake.reruns == [(("101",), True), (("101",), True)]
    assert any(one.get("kind") == batching.RERUN
               for one in queue().batch(batch.id).runs)
    fake.word = ci.GREEN
    lander_pass(1264.0)
    assert queue().member(ROUND, "B1").state == queue_file.LANDED


def test_a_move_that_does_not_take_is_unrouted_and_never_tried_again(
        repo, ready, configure, fake, lander_pass):
    configure(MOVE_CI)
    ready()
    fake.word = ci.PENDING
    fake.going = lambda: True
    fake.move_wait_result = False
    lander_pass()
    batch = queue().running()
    fake.move_checks[str(batch.candidate)] = queue_ci.MoveCheck(
        (movable(),), 5, to_free=True)

    for now in (1260.0, 1261.0, 1262.0, 1263.0):
        lander_pass(now)

    moves = [one for one in queue().batch(batch.id).runs
             if one.get("kind") == batching.MOVE]
    assert len(moves) == 1 and moves[0]["state"] == "did not take"
    assert fake.routes == ["route", "unroute"]
    assert fake.move_check_calls.count(str(batch.candidate)) == 1


def test_an_under_full_wait_is_recorded_once_counted_owed_and_not_moved(
        repo, ready, configure, fake, lander_pass):
    configure(MOVE_CI)
    ready()
    fake.word = ci.PENDING
    lander_pass()
    batch = queue().running()
    fake.move_checks[str(batch.candidate)] = queue_ci.MoveCheck(
        label_count=4, missed=(movable(),))

    lander_pass(1260.0)
    lander_pass(1261.0)

    waits = [one for one in queue().batch(batch.id).runs
             if one.get("kind") == batching.MOVE_WAIT]
    assert len(waits) == 1 and waits[0]["state"] == "label under full"
    assert fake.cancels == [] and fake.routes == []
    lines = queue_view.lines(queue(), lander_runs=False, now_s=1261.0)
    assert "queued-job waits owed after the switch: 1" in lines


def test_the_targets_waiting_job_is_spared_by_the_queued_job_move(
        repo, configure, fake):
    configure(MOVE_CI)
    head = repo.rev("main")
    fake.full_word = ci.PENDING
    fake.going = lambda: True
    fake.move_checks[head] = queue_ci.MoveCheck(
        (movable("303"),), 5, to_free=True)
    lander = batching._Pass(
        "proj-a", settings=settings.load(), candidate_ci=fake, env=None, comms=None,
        say=lambda _line: None, clock=lambda: 1260.0, lock_wait_s=0)

    assert lander.head_state(head) == (None, True)
    assert lander.head_state(head) == (None, True)
    assert lander.head_state(head) == (None, True)

    assert fake.cancels == []
    assert fake.routes == []


def test_a_route_left_on_is_unrouted_before_any_other_pass_work(
        repo, configure, fake):
    configure(MOVE_CI)
    queue_file.append("proj-a", {
        "event": queue_file.RUN, "batch": "old", "kind": batching.MOVE_ROUTE,
        "move": "batch:old", "code": 0, "at_s": 100.0, "runs": ["101"],
        "jobs": [{"run": "101", "name": "mac tests", "wait_s": 1260.0}],
        "label_count": 5})
    said: list[str] = []
    lander = batching._Pass(
        "proj-a", settings=settings.load(), candidate_ci=fake, env=None, comms=None,
        say=said.append, clock=lambda: 200.0, lock_wait_s=0)

    lander.run()

    assert fake.routes[0] == "unroute"
    assert any(one.get("kind") == batching.MOVE and one.get("state") == "recovered"
               for one in queue().events)
    assert any("removed a queued-job route left on" in line for line in said)


@pytest.mark.parametrize(("refusal", "state", "move_reruns"), [
    ("route", "route refused", 1),
    ("rerun", "rerun refused", 2),
])
def test_a_route_or_rerun_refusal_restores_the_run_without_spending_the_red_rerun(
        refusal, state, move_reruns, repo, ready, configure, fake, lander_pass):
    configure(MOVE_CI)
    ready()
    fake.word = ci.PENDING
    fake.going = lambda: True
    lander_pass()
    batch = queue().running()
    fake.move_checks[str(batch.candidate)] = queue_ci.MoveCheck(
        (movable(),), 5, to_free=True)
    if refusal == "route":
        fake.route_refusal = "the route refused"
    else:
        fake.rerun_refusal = "the rerun refused"

    for now in (1260.0, 1261.0, 1262.0):
        lander_pass(now)

    assert fake.routes == ["route", "unroute"]
    moves = [one for one in queue().batch(batch.id).runs
             if one.get("kind") == batching.MOVE]
    assert len(moves) == 1 and moves[0]["state"] == state

    fake.route_refusal = None
    fake.rerun_refusal = None
    fake.going = lambda: False
    if refusal == "rerun":
        fake.jobs = [{
            "run": "101", "job": "1", "name": "mac tests",
            "status": "completed", "conclusion": "cancelled", "started_at": "1",
        }]
    lander_pass(1263.0)
    batch = queue().batch(batch.id)
    assert batch is not None
    assert len([one for one in batch.runs
                if one.get("kind") == batching.MOVE_RERUN]) == move_reruns
    assert not any(one.get("kind") == batching.RERUN for one in batch.runs)

    fake.word = ci.RED
    lander_pass(1264.0)
    assert any(one.get("kind") == batching.RERUN
               and one.get("why") == batching.RED_WHY for one in queue().batch(batch.id).runs)


@pytest.mark.parametrize(("conclusion", "move_reruns", "stopped"), [
    ("success", 1, False),
    ("cancelled", 2, True),
])
def test_a_persistently_refused_move_rerun_reads_the_jobs_and_stops_once(
        conclusion, move_reruns, stopped, repo, ready, configure, fake, lander_pass):
    configure(MOVE_CI)
    ready()
    fake.word = ci.PENDING
    fake.going = lambda: True
    lander_pass()
    batch = queue().running()
    fake.move_checks[str(batch.candidate)] = queue_ci.MoveCheck(
        (movable(),), 5, to_free=True)
    fake.rerun_refusal = "the rerun refused"

    for now in (1260.0, 1261.0, 1262.0):
        lander_pass(now)

    fake.going = lambda: False
    fake.jobs = [{
        "run": "101", "job": "1", "name": "mac tests",
        "status": "completed", "conclusion": conclusion, "started_at": "1",
    }]
    said = lander_pass(1263.0) + lander_pass(1264.0)

    records = [one for one in queue().batch(batch.id).runs
               if one.get("kind") == batching.MOVE_RERUN]
    assert len([one for one in records if not one.get("observed")]) == move_reruns
    assert any(one.get("observed") for one in records) is not stopped
    assert sum("stopped restoring the run after 2 refusals" in line
               for line in said) == int(stopped)


def test_a_failed_unroute_is_retried_before_each_pass_until_it_succeeds(
        repo, ready, configure, fake, lander_pass):
    configure(MOVE_CI)
    ready()
    fake.word = ci.PENDING
    fake.going = lambda: True
    lander_pass()
    batch = queue().running()
    fake.move_checks[str(batch.candidate)] = queue_ci.MoveCheck(
        (movable(),), 5, to_free=True)
    fake.unroute_refusal = "the unroute refused"

    for now in (1260.0, 1261.0, 1262.0, 1263.0):
        lander_pass(now)
    assert fake.routes == ["route", "unroute", "unroute"]

    fake.unroute_refusal = None
    said = lander_pass(1264.0)
    assert fake.routes == ["route", "unroute", "unroute", "unroute"]
    assert any("removed a queued-job route left on" in line for line in said)


@pytest.mark.parametrize("refused", [False, True], ids=["destination-busy", "read-refused"])
def test_an_unavailable_destination_or_refused_read_is_said_once(
        refused, repo, ready, configure, fake, lander_pass):
    configure(MOVE_CI)
    ready()
    fake.word = ci.PENDING
    lander_pass()
    batch = queue().running()
    if refused:
        fake.move_check_refusal = "the runners list refused"
    else:
        fake.move_checks[str(batch.candidate)] = queue_ci.MoveCheck(
            (movable(),), 5, to_free=False)

    said = [*lander_pass(1260.0), *lander_pass(1261.0)]

    assert sum("queued-job move waits" in line for line in said) == 1
    assert fake.cancels == []


def test_a_cancel_refusal_is_retried_on_the_next_pass(
        repo, ready, fake, lander_pass):
    ready()
    fake.word = ci.RED
    fake.going = lambda: True
    fake.cancel_refusal = "the host refused"

    lander_pass(0.0)
    lander_pass(1.0)
    lander_pass(2.0)

    assert fake.cancels == [("101",), ("101",)]
    assert [one["state"] for one in queue().events
            if one.get("event") == queue_file.CANCEL][-2:] == ["refused", "refused"]


def test_an_accepted_cancel_is_retried_only_after_its_recorded_bound(
        repo, ready, fake, lander_pass, monkeypatch):
    ready()
    runs = read_through_queue_ci(fake, monkeypatch)
    runs.red_going()

    lander_pass(0.0)
    lander_pass(1.0)
    lander_pass(queue_ci.PUSH_TIMEOUT_S)
    assert fake.cancels == [("101",)]
    lander_pass(1.0 + queue_ci.PUSH_TIMEOUT_S)
    assert fake.cancels == [("101",), ("101",)]


def test_two_workflows_wait_for_the_gate_that_is_still_running_before_cancelling(
        repo, ready, fake, lander_pass):
    ready()

    def read(_place, _commit):
        return queue_ci.Read(
            ci.PENDING, ("101", "102"), going=("101", "102"),
            running=("101", "102"), waiting=("windows",))

    fake.read = read
    lander_pass()
    lander_pass()
    assert fake.cancels == [] and fake.reruns == [] and fake.failure_reads == []


def test_a_green_stacked_batch_is_read_while_the_batch_below_cancels_ungated_work(
        repo, ready, fake, lander_pass, configure):
    # Guard: a stack must not inherit the lower batch's wait for jobs that gate nothing.
    configure('batches_at_once = 2\n'
              'ci = { workflows = ["ci.yml"], local = "none" }')
    fake.word = ci.PENDING
    ready()
    lander_pass(0.0)
    lander_pass(0.0)
    first = queue().running()
    ready(OTHER, branch="other", file="other.txt")
    lander_pass(1.0)
    stacked = next(one for one in queue().running_batches() if one.id != first.id)
    assert stacked.on == first.id

    fake.word = ci.GREEN
    fake.words[str(first.candidate)] = ci.RED
    fake.going = lambda: True
    lander_pass(2.0)

    assert fake.cancels == [("101",)]
    stacked = queue().batch(stacked.id)
    assert any(one.get("kind") == batching.READ and one.get("reading") == ci.GREEN
               for one in stacked.runs)


def test_the_targets_red_run_finishes_before_the_lander_reruns_it(
        repo, fake):
    head = repo.rev("main")
    fake.full_word = ci.RED
    fake.going = lambda: True
    lander = batching._Pass(
        "proj-a", settings=settings.load(), candidate_ci=fake, env=None, comms=None,
        say=lambda _line: None, clock=lambda: 1.0, lock_wait_s=0)

    assert lander.head_state(head) == (None, True)
    assert fake.cancels == [] and fake.reruns == []
    assert lander.head_state(head) == (None, True)
    assert fake.reruns == []
    fake.going = lambda: False
    assert lander.head_state(head) == (None, True)
    assert fake.reruns == [(("303",), True)]
    assert fake.cancels == []


def test_the_own_cancel_guard_is_per_run_and_covers_every_recorded_cancel(
        repo, fake):
    lander = batching._Pass(
        "proj-a", settings=settings.load(), candidate_ci=fake, env=None, comms=None,
        say=lambda _line: None, clock=lambda: 1.0, lock_wait_s=0)
    queue_file.append("proj-a", {
        "event": queue_file.CANCEL, "state": "owed", "batch": "a-batch",
        "runs": ["101"], "asked_s": 0.0, "code": 0,
        "purpose": batching.READ})
    workflows = (
        {"id": 11, "reading": ci.CANCELLED,
         "jobs": [{"name": "linux", "reading": ci.CANCELLED}]},
        {"id": 12, "reading": ci.CANCELLED,
         "jobs": [{"name": "windows", "reading": ci.CANCELLED}]},
    )
    read = queue_ci.Read(ci.CANCELLED, ("101", "102"), workflows,
                         workflow_runs=("101", "102"))

    guarded = lander.guard_read_cancel(read, batch="a-batch")

    assert guarded.word == ci.CANCELLED
    own_only = dataclasses.replace(
        read, runs=("101",), workflows=(workflows[0],), workflow_runs=("101",))
    # A gating job the lander cancelled gave no verdict: it never reads green.
    assert lander.guard_read_cancel(own_only, batch="a-batch").word == ci.CANCELLED
    beside_red = dataclasses.replace(read, workflows=(
        workflows[0], {"id": 12, "reading": ci.RED,
                       "jobs": [{"name": "windows", "reading": ci.RED}]}))
    assert lander.guard_read_cancel(beside_red, batch="a-batch").word == ci.RED
    assert queue_ci.without_cancelled(read, {"101", "102"}) == ci.GREEN


@pytest.mark.parametrize("attempt", [None, 3])
def test_a_gating_job_the_lander_cancelled_never_lands_its_batch(
        repo, ready, fake, lander_pass, monkeypatch, attempt):
    # A repeat by hand of a red job, hit by the lander's older cancel: the job gave no
    # verdict, so the batch reruns it and doesn't land, the run's attempt known or not.
    ready()
    fake.word = ci.PENDING
    lander_pass(0.0)
    lander_pass(0.0)
    batch = queue().running()
    queue_file.append("proj-a", {
        "event": queue_file.CANCEL, "state": "done", "purpose": batching.READ,
        "batch": batch.id, "runs": ["101"], "code": 0,
        **({} if attempt is None else {"attempts": {"101": attempt}})})
    fake.word = queue_ci.CANCELLED
    fake.workflows = ({"id": 11, "reading": queue_ci.CANCELLED,
                       "jobs": [{"name": "browser", "reading": queue_ci.CANCELLED}]},)
    if attempt is not None:
        read = fake.read
        monkeypatch.setattr(fake, "read", lambda place, commit: dataclasses.replace(
            read(place, commit), attempts=(("101", attempt),)))

    lander_pass(1.0)
    lander_pass(2.0)

    assert queue().member(ROUND, "B1").state != queue_file.LANDED
    assert fake.reruns == [(("101",), True)]
    reads = [one for one in queue().batch(batch.id).runs if one.get("kind") == batching.READ]
    assert reads[-1]["reading"] == queue_ci.CANCELLED


def test_a_run_green_on_the_jobs_it_is_read_by_lands_while_other_jobs_go(
        repo, ready, fake, lander_pass, monkeypatch):
    ready()
    read_through_queue_ci(fake, monkeypatch).green_going()
    lander_pass()
    said = lander_pass()
    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert [(one["reading"], one.get("running")) for one in read_events()] == [
        (ci.GREEN, None)]
    assert not any("still running" in line for line in said)


def test_a_run_cancelled_elsewhere_after_its_gates_went_green_lands(
        repo, ready, fake, lander_pass, monkeypatch):
    ready()
    read_through_queue_ci(fake, monkeypatch).green_cancelled()
    lander_pass()
    lander_pass()
    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert fake.reruns == [] and fake.cancels == []


def test_a_running_candidate_never_counts_toward_the_read_fails(
        repo, ready, fake, lander_pass, monkeypatch):
    # GitHub refuses a rerun and a failure log while a run goes: neither is asked for.
    ready()
    fake.failed = [IN_SCOPED]
    read_through_queue_ci(fake, monkeypatch)
    for now in range(batching.READ_FAILS_MAX + 2):
        said = lander_pass(float(now))
    assert queue().paused is None and queue().running() is not None
    assert fake.reruns == [] and fake.failure_reads == []
    assert len(read_events()) == 1 and not any("still running" in line for line in said)


def test_the_red_path_runs_once_the_run_has_finished(
        repo, ready, fake, lander_pass, monkeypatch):
    ready()
    fake.failed = [IN_SCOPED]
    runs = read_through_queue_ci(fake, monkeypatch)
    lander_pass(0.0)
    lander_pass(0.0)
    assert fake.reruns == []
    runs.finish()
    lander_pass(0.0)
    assert fake.reruns == [(("101",), True)] and fake.failure_reads == []
    lander_pass(batching.ABSENT_S)
    candidate = str(queue().batches[0].candidate)
    assert fake.failure_reads == [candidate]
    assert queue().running().role == batching.CONFIRMATION
    reads = [one for one in queue().batches[0].runs
             if one.get("kind") == batching.READ]
    assert [one["reading"] for one in reads] == [ci.PENDING, ci.RED]
    assert "running" not in reads[-1]


def test_a_rerun_read_while_running_is_not_over(repo, ready, fake, lander_pass,
                                                monkeypatch):
    ready()
    fake.failed = [IN_SCOPED]
    runs = read_through_queue_ci(fake, monkeypatch)
    lander_pass(0.0)
    runs.finish()
    lander_pass(0.0)
    assert fake.reruns == [(("101",), True)]
    runs.restart()
    lander_pass(1.0)
    lander_pass(2.0)
    # the rerun goes, its linux job red already: pending, and no failures read
    assert read_events()[-1]["reading"] == ci.PENDING and fake.failure_reads == []
    assert fake.reruns == [(("101",), True)]
    runs.finish()
    lander_pass(3.0)
    assert fake.failure_reads == [str(queue().batches[0].candidate)]
    assert queue().running().role == batching.CONFIRMATION


def test_the_queue_says_a_run_is_still_running():
    main, head = "m" * 40, "h" * 40
    batch = {"event": queue_file.BATCH, "state": queue_file.BUILT, "id": "mmm-1", "n": 1,
             "main": main, "branch": "queue-mmm-1", "candidate": "c" * 40,
             "members": [{"round": ROUND, "stage": "B1", "tip": "t" * 40}]}
    read = {"event": queue_file.RUN, "batch": "mmm-1", "kind": batching.READ,
            "reading": ci.PENDING, "runs": ["101"], "running": ["101"],
            "waiting": ["linux"],
            "at": "2026-11-23T10:00:00Z"}
    head_read = {"event": queue_file.RUN, "head": head, "kind": batching.READ,
                 "reading": ci.PENDING, "runs": ["202", "203"], "running": ["202", "203"],
                 "at": "2026-11-23T10:05:00Z"}
    said = queue_view.lines(queue_file.fold("proj-a", [batch, read, head_read]),
                            lander_runs=True)
    assert (f"batch mmm-1 on {main[:12]}: 1 member(s), CI waiting for gating jobs linux, since "
            f"{moxi_times.moment('2026-11-23T10:00:00Z')}") in said
    assert (f"main's full run at {head[:12]}: still running: run 202, 203, since "
            f"{moxi_times.moment('2026-11-23T10:05:00Z')}") in said
    # an old read event with no running field reads as before; a head read since is not
    old = {key: value for key, value in read.items()
           if key not in ("running", "waiting")}
    green = {"event": queue_file.GREEN, "head": head, "run": ["202"]}
    said = queue_view.lines(queue_file.fold("proj-a", [batch, old, head_read, green]),
                            lander_runs=True)
    assert f"batch mmm-1 on {main[:12]}: 1 member(s), CI pending" in said
    assert not any("still running" in line for line in said)


# -- the landing re-read drops a member a gate now holds -----------------------------------

def _gains_a_finding(tree, tmp_path):
    report = round_log_of(tmp_path, OTHER).parent / "second.md"
    report.write_text("# second\n\n```toml rounds\n" + "\n".join([
        'kind = "build"', 'switches = "none"', 'verdict = "publishable"', 'pass = "full"', 'by = "critic"',
        'model = "a-model"', 'stage = "B1"', f'head = "{tree.rev()}"',
        "[[finding]]", 'id = "L1"', 'severity = "minor"', 'state = "open"',
        'text = "a name is unclear"', 'goes = "fix"']) + "\n```\n", encoding="utf-8")
    verdicts.record(OTHER, report, by="critic")


def _gains_a_question(tree, tmp_path):
    assert main(["ask", OTHER, "Is the page right?", "--from", "comms:1234567",
                 "--blocks", "B1", "--as", "planner"]) == 0


def _gains_a_rejected_decision(tree, tmp_path):
    report = round_log_of(tmp_path, OTHER).parent / "second.md"
    report.write_text("# second\n\n```toml rounds\n" + "\n".join([
        'kind = "build"', 'switches = "none"', 'verdict = "publishable"', 'pass = "full"',
        'by = "critic"', 'model = "a-model"', 'stage = "B1"', f'head = "{tree.rev()}"',
        "[[decision]]", 'id = "M1"', 'weight = "major"', "forecloses = false",
        'text = "the page is read again on each visit"']) + "\n```\n", encoding="utf-8")
    verdicts.record(OTHER, report, by="critic")
    assert main(["rule", OTHER, "B1.M1=reject", "--record", "comms:1234567", "--as",
                 "planner"]) == 0


@pytest.mark.parametrize("gain", [_gains_a_finding, _gains_a_question,
                                  _gains_a_rejected_decision],
                         ids=["finding", "question", "rejected-decision"])
def test_a_member_that_gained_a_finding_or_a_question_is_dropped_at_the_landing(
        repo, ready, fake, lander_pass, tmp_path, gain):
    ready()
    other = ready(OTHER, branch="other", file="other.txt")
    lander_pass()
    gain(other, tmp_path)
    lander_pass()
    member = queue().member(OTHER, "B1")
    assert member.state == queue_file.LEFT and member.reason.startswith("gate ")
    if gain is _gains_a_rejected_decision:
        assert member.reason == ("gate 2: decision B1.M1 was rejected and its fix is "
                                 "owed")
    assert queue().batches[-1].why == f"rebuilt without {OTHER} B1"
    lander_pass()
    lander_pass()
    assert queue().member(ROUND, "B1").state == queue_file.LANDED


# -- a red candidate ---------------------------------------------------------------------

#: A failed test as the candidate's scoped job and main's full job name it.
IN_SCOPED = {"job": "scoped", "test": "tests/test_a.py::test_one"}
IN_LINUX = {"job": "linux", "test": "tests/test_a.py::test_one"}
LOCAL_FAILED = {"job": batching.LOCAL_JOB, "test": None}


def test_a_red_candidate_is_rerun_once_and_lands_when_the_rerun_is_green(
        repo, ready, fake, lander_pass, tmp_path):
    ready()
    fake.word = ci.RED
    lander_pass()
    lander_pass()
    assert fake.reruns == [(("101",), True)]
    fake.word = ci.GREEN
    lander_pass()
    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert events(tmp_path, ROUND, ci.READ)[-1]["excused"] == []


def test_a_failure_mains_run_at_m_has_blames_no_member_and_lands_excused(
        repo, ready, fake, lander_pass, tmp_path):
    main_head = repo.rev("main")
    ready()
    fake.word, fake.failed = ci.RED, [IN_SCOPED]
    fake.words[main_head], fake.failed_at[main_head] = ci.RED, [IN_LINUX]
    lander_pass(0.0)
    lander_pass(0.0)
    lander_pass(0.0)
    # main's own run at M is read and rerun from the first pass, beside the candidate's
    assert sorted(fake.reruns) == [(("101",), True), (("201",), True)]
    assert queue().running() is not None
    lander_pass(batching.ABSENT_S)
    assert queue().main_at(main_head)["failures"] == [IN_LINUX]
    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert events(tmp_path, ROUND, "queue.landed")[-1]["excused"] == [IN_SCOPED]
    read = events(tmp_path, ROUND, ci.READ)[-1]
    assert (read["reading"], read["excused"]) == (ci.RED, [IN_SCOPED])
    assert events(tmp_path, ROUND, finishing.DONE)


#: A whole-tree failure (no test named) in the candidate's scoped job, which stands for
#: main's linux job.
SCOPED_WHOLE = {"job": "scoped", "test": None, "stands_for": "linux"}


@pytest.mark.parametrize("mains, result", [
    ([{"job": "linux", "test": None}], "landed"),
    ([IN_LINUX], "confirmation"),
    ([{"job": "scoped", "test": None}], "held"),
], ids=["linux-no-test", "linux-test-only", "own-name-only"])
def test_a_whole_tree_failure_in_scoped_is_excused_only_by_a_no_test_failure_in_linux(
        repo, ready, fake, lander_pass, tmp_path, mains, result):
    main_head = repo.rev("main")
    ready()
    fake.word, fake.failed = ci.RED, [SCOPED_WHOLE]
    fake.words[main_head], fake.failed_at[main_head] = ci.RED, mains
    lander_pass(0.0)
    lander_pass(0.0)
    lander_pass(0.0)
    lander_pass(batching.ABSENT_S)
    member = queue().member(ROUND, "B1")
    if result == "landed":
        assert member.state == queue_file.LANDED
        assert events(tmp_path, ROUND, "queue.landed")[-1]["excused"] == [SCOPED_WHOLE]
    elif result == "confirmation":
        assert member.state == queue_file.IN_BATCH
        assert queue().running().role == batching.CONFIRMATION
    else:
        assert member.state == queue_file.HELD


def test_main_red_before_naming_a_test_does_not_compare_a_new_test_in_scoped(
        repo, ready, fake, lander_pass, tmp_path):
    main_head = repo.rev("main")
    new_test = {**IN_SCOPED, "stands_for": "linux"}
    ready()
    fake.word, fake.failed = ci.RED, [new_test]
    fake.words[main_head], fake.failed_at[main_head] = ci.RED, [{"job": "linux",
                                                                 "test": None}]
    lander_pass(0.0)
    lander_pass(0.0)
    lander_pass(0.0)
    lander_pass(batching.ABSENT_S)
    assert queue().member(ROUND, "B1").state == queue_file.HELD


def test_a_new_failure_with_one_member_gets_one_confirmation_then_is_ejected(
        repo, ready, fake, lander_pass, tmp_path):
    ready()
    fake.word, fake.failed = ci.RED, [IN_SCOPED]
    fake.words[repo.rev("main")] = ci.GREEN
    lander_pass(0.0)
    lander_pass(0.0)
    said = lander_pass(batching.ABSENT_S)
    initial, confirmation = queue().batches
    assert initial.why == batching.CONFIRM_WHY
    assert confirmation.role == batching.CONFIRMATION
    assert any(f"testing {ROUND} B1 alone once more to confirm" in line
               for line in said)
    built = next(one for one in queue().events
                 if one.get("event") == queue_file.BATCH
                 and one.get("id") == confirmation.id)
    assert "lone_failures" not in built
    assert queue().member(ROUND, "B1").state == queue_file.IN_BATCH
    lander_pass(batching.ABSENT_S)
    lander_pass(2 * batching.ABSENT_S)
    ejected = events(tmp_path, ROUND, "queue.ejected")[-1]
    assert ejected["reason"].startswith("CI red: confirmation failed:")
    assert ejected["failures"] == [IN_SCOPED]
    assert queue().batches[-1].why == batching.RED_WHY
    assert repo.rev("main") == queue().batches[-1].main


def test_a_confirmation_after_the_target_moves_requests_its_own_second_base(
        repo, ready, fake, lander_pass):
    first_base = repo.rev("main")
    ready()
    fake.word, fake.failed = ci.RED, [IN_SCOPED]
    fake.words[first_base] = ci.GREEN
    lander_pass(0.0)
    lander_pass(0.0)
    second_base = repo.commit("main-later.txt", "main moved before confirmation")
    lander_pass(batching.ABSENT_S)
    initial, confirmation = queue().batches
    assert initial.main == first_base and initial.why == batching.CONFIRM_WHY
    assert confirmation.main == second_base
    assert confirmation.comparison == second_base
    assert first_base in fake.full_reads and second_base in fake.full_reads


def test_an_absent_confirmation_restarts_as_the_same_confirmation(
        repo, ready, fake, lander_pass):
    ready()
    fake.word, fake.failed = ci.RED, [IN_SCOPED]
    lander_pass(0.0)
    lander_pass(0.0)
    lander_pass(batching.ABSENT_S)
    first = queue().running()
    assert first.role == batching.CONFIRMATION

    fake.word = ci.ABSENT
    lander_pass(2 * batching.ABSENT_S)
    assert queue().batch(first.id).why == batching.ABSENT_WHY
    restarted = queue().running()
    assert restarted.role == batching.CONFIRMATION
    assert restarted.group_id == first.group_id


def test_a_red_candidate_waits_for_a_requested_main_run_after_main_moves(
        repo, ready, fake, lander_pass):
    ready()
    fake.word, fake.failed = ci.RED, [IN_SCOPED]
    fake.words[repo.rev("main")] = ci.PENDING
    lander_pass(0.0)
    lander_pass(0.0)
    lander_pass(batching.ABSENT_S)
    assert queue().running() is not None and queue().waiting_on is not None
    batch = queue().running()
    repo.commit("hand.txt", "a hand commit on main")
    lander_pass(batching.ABSENT_S)
    assert queue().running().id == batch.id
    assert queue().member(ROUND, "B1").state == queue_file.IN_BATCH
    assert queue().waiting_on["batch"] == batch.id


def test_a_new_failure_splits_the_batch_and_the_earlier_green_half_lands_first(
        repo, ready, fake, lander_pass, tmp_path):
    ready()
    ready(OTHER, branch="other", file="other.txt")
    fake.word, fake.failed = ci.RED, [IN_SCOPED]
    fake.words[repo.rev("main")] = ci.GREEN
    lander_pass(0.0)
    lander_pass(0.0)
    split = queue().running()
    lander_pass(batching.ABSENT_S)
    assert queue().batch(split.id).why == batching.HALVED_WHY
    for name in (ROUND, OTHER):
        assert rebuilt_after(tmp_path, name, split.id)
    first, second = queue().running_batches()
    assert [one.members[0][0] for one in (first, second)] == [ROUND, OTHER]
    assert (first.source, second.source) == ((split.id, 0), (split.id, 1))
    assert (first.role, second.role) == (batching.HALF, batching.HALF)
    assert (first.group_id, second.group_id) == (f"{split.id}:half:1", f"{split.id}:half:2")
    assert first.main == second.main == repo.rev("main")

    fake.word = ci.GREEN
    fake.words[first.candidate] = ci.PENDING
    lander_pass(batching.ABSENT_S)
    assert [one.id for one in queue().running_batches()] == [first.id, second.id]
    del fake.words[first.candidate]
    through(fake, lander_pass, batching.ABSENT_S)
    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    # The second half's change meets the first's on no path, so it is carried onto the
    # first's landing: its check starts at its carry's step and the next pass lands it.
    assert queue().member(OTHER, "B1").state == queue_file.LANDED
    assert queue().batch(second.id).why == batching.LANDED_WHY
    (carried,) = [one for one in queue().batch(second.id).runs
                  if one.get("kind") == batching.CARRY]
    assert carried["carried"] is True and carried["onto"] == str(first.candidate)


def test_a_unique_exact_path_rank_builds_the_rest_then_the_suspect(
        repo, ready, fake, lander_pass):
    ready()
    ready(OTHER, branch="other", file="other.txt")
    fake.word = ci.RED
    fake.failed = [{"job": "scoped", "test": "work.txt::test_one"}]
    lander_pass(0.0)
    parent = queue().running()
    lander_pass(0.0)
    said = lander_pass(batching.ABSENT_S)
    ended = queue().batch(parent.id)
    assert ended.why == batching.DIAGNOSING_WHY
    rest, suspect = queue().running_batches()
    assert (rest.role, suspect.role) == (batching.REST, batching.SUSPECT)
    assert [one[0] for one in rest.members] == [OTHER]
    assert [one[0] for one in suspect.members] == [ROUND]
    evidence = next(one for one in ended.runs if one["kind"] == batching.EVIDENCE)
    assert evidence["evidence"]["rank"] == "unique"
    assert any(f"pulled out {ROUND} B1 as the likely cause" in line for line in said)


def test_a_read_comparison_ranks_new_failures_without_not_compared_failures(
        repo, ready, fake, lander_pass):
    main_head = repo.rev("main")
    ready()
    ready(OTHER, branch="other", file="other.txt")
    new = {"job": "scoped", "test": "work.txt::test_one", "stands_for": "linux"}
    not_compared = {"job": "web", "test": "other.txt::test_two"}
    fake.word, fake.failed = ci.RED, [new, not_compared]
    fake.words[main_head] = ci.RED
    fake.failed_at[main_head] = [
        {"job": "linux", "test": "tests/test_main.py::test_other"}]

    lander_pass(0.0)
    parent = queue().running()
    queue_file.append("proj-a", {"event": queue_file.RED, "head": main_head,
                                  "run": ["known"],
                                  "failures": fake.failed_at[main_head],
                                  "workflows": []})
    lander_pass(0.0)
    lander_pass(batching.ABSENT_S)

    ended = queue().batch(parent.id)
    assert ended.why == batching.DIAGNOSING_WHY
    evidence = next(one for one in ended.runs if one["kind"] == batching.EVIDENCE)
    assert evidence["evidence"]["rank"] == "unique"
    assert evidence["evidence"]["suspect"] == [ROUND, "B1"]


def test_a_timed_out_job_ranks_nobody_and_halves_the_batch(
        repo, ready, fake, lander_pass):
    ready()
    ready(OTHER, branch="other", file="other.txt")
    fake.word, fake.failed = ci.RED, [{"job": "scoped", "test": None}]
    fake.words[repo.rev("main")] = ci.GREEN

    lander_pass(0.0)
    parent = queue().running()
    lander_pass(0.0)
    said = lander_pass(batching.ABSENT_S)

    ended = queue().batch(parent.id)
    assert ended.why == batching.HALVED_WHY
    evidence = next(one for one in ended.runs if one["kind"] == batching.EVIDENCE)
    assert evidence["evidence"]["rank"] == "none"
    assert [one.role for one in queue().running_batches()] == [batching.HALF] * 2
    assert any("no failure names a member: halving into 1 and 1" in line for line in said)


#: A reach command: logs its argv, then names `pkgs/<unit>` for each changed path under
#: it and every unit for `uv.lock`, less each path given as `--ignore`; with `refuse` it
#: exits 2 when given `--ignore`, as a command from before `--ignore` does.
RANK_REACH_PY = """
import json, subprocess, sys
log, refuse, args = sys.argv[1], sys.argv[2] == "refuse", sys.argv[3:]
open(log, "a", encoding="utf-8").write(json.dumps(args) + "\\n")
if refuse and "--ignore" in args:
    sys.exit(2)
base = args[args.index("--base") + 1]
ignored = {args[i + 1] for i, one in enumerate(args) if one == "--ignore"}
paths = subprocess.run(["git", "diff", "--name-only", base, "HEAD"], capture_output=True,
                       text=True, check=True).stdout.split()
units = []
for path in paths:
    if path in ignored:
        continue
    if path == "uv.lock":
        units += ["alpha", "beta"]
    elif path.startswith("pkgs/"):
        units.append(path.split("/")[1])
print(json.dumps({"packages": sorted(set(units))}))
"""

LOCK_AT = 'version = 1\n\n[[package]]\nname = "alpha"\nversion = "{}"\n'


def ranked_with_reach(repo, ready, fake, lander_pass, configure, tmp_path, *,
                      table: str = 'bookkeeping = { version_only = ["uv.lock"] }',
                      refuse: bool = False):
    """Two members ranked on a failure in a file neither changes: ROUND changes
    `pkgs/alpha/code.py`, OTHER only the version line of `uv.lock`. The reach command
    takes `{ignore}`. The parent batch, ended, and the reach's log."""
    log_file = tmp_path / "rank-reach.log"
    script = tmp_path / "rank_reach.py"
    script.write_text(RANK_REACH_PY, encoding="utf-8")
    command = shlex.join([sys.executable, str(script), str(log_file),
                          "refuse" if refuse else "answer", "--base", "{base}",
                          "{ignore}"])
    configure('ci = { workflows = ["ci.yml"], local = "none", '
              f'reach = {{ command = {json.dumps(command)} }} }}\n{table}')
    repo.commit("pkgs/alpha/test_a.py", "def test_one(): pass\n")
    repo.commit("uv.lock", LOCK_AT.format("0.1.0"))
    ready(file="pkgs/alpha/code.py")
    ready(OTHER, branch="other", file="uv.lock", text=LOCK_AT.format("0.2.0"))
    fake.word = ci.RED
    fake.failed = [{"job": "scoped", "test": "pkgs/alpha/test_a.py::test_one"}]
    fake.workflows = ({"path": ".github/workflows/ci.yml", "picked": ["alpha", "beta"]},)
    lander_pass(0.0)
    parent = queue().running()
    lander_pass(0.0)
    lander_pass(batching.ABSENT_S)
    return queue().batch(parent.id), log_file


def reach_runs(log_file: Path) -> list[list[str]]:
    return [json.loads(line) for line in log_file.read_text(encoding="utf-8").splitlines()]


def evidence_of(batch) -> dict:
    return [one for one in batch.runs if one["kind"] == batching.EVIDENCE][-1]["evidence"]


def test_a_member_that_only_bumps_a_version_is_not_named_by_its_reach(
        repo, ready, fake, lander_pass, configure, tmp_path):
    ended, log_file = ranked_with_reach(repo, ready, fake, lander_pass, configure,
                                        tmp_path)
    evidence = evidence_of(ended)
    assert (evidence["rank"], evidence["suspect"]) == ("unique", [ROUND, "B1"])
    by_key = {tuple(one["key"]): one for one in evidence["members"]}
    assert by_key[(ROUND, "B1")]["ignored"] == []
    assert by_key[(ROUND, "B1")]["reach"] == ["alpha"]
    assert by_key[(OTHER, "B1")]["ignored"] == ["uv.lock"]
    assert by_key[(OTHER, "B1")]["reach"] == []
    # `{ignore}` expands per member, and is removed where there is nothing to pass.
    runs = reach_runs(log_file)
    assert [one[2:] for one in runs] == [[], ["--ignore", "uv.lock"]]
    assert ended.why == batching.DIAGNOSING_WHY


def test_without_the_list_the_version_bump_reaches_every_unit_and_both_are_named(
        repo, ready, fake, lander_pass, configure, tmp_path):
    ended, log_file = ranked_with_reach(repo, ready, fake, lander_pass, configure,
                                        tmp_path, table="")
    assert evidence_of(ended)["rank"] == "several"
    assert all(len(one) == 2 for one in reach_runs(log_file))


def test_a_reach_that_refuses_the_paths_runs_again_without_them(
        repo, ready, fake, lander_pass, configure, tmp_path):
    ended, log_file = ranked_with_reach(repo, ready, fake, lander_pass, configure,
                                        tmp_path, refuse=True)
    evidence = evidence_of(ended)
    other = next(one for one in evidence["members"] if one["key"] == [OTHER, "B1"])
    assert (other["ignored"], other["reach"], other["reach_error"]) == (
        [], ["alpha", "beta"], None)
    assert [one[2:] for one in reach_runs(log_file)] == [[], ["--ignore", "uv.lock"], []]
    assert evidence["rank"] == "several"


def rank_again(ended, fake) -> dict:
    lander = batching._Pass("proj-a", settings=settings_now(), candidate_ci=fake,
                            env=None, comms=None, say=lambda _line: None,
                            clock=lambda: batching.ABSENT_S)
    members = [queue().member(name, stage) for name, stage, _tip in ended.members]
    return lander.rank(queue().batch(ended.id), members, list(fake.failed))


def settings_now():
    from moxi_rounds import settings

    return settings.load()


def test_a_recorded_reach_is_reused_only_while_its_ignored_paths_are_today_s(
        repo, ready, fake, lander_pass, configure, tmp_path, write_config):
    ended, log_file = ranked_with_reach(repo, ready, fake, lander_pass, configure,
                                        tmp_path)
    first = evidence_of(ended)
    assert rank_again(ended, fake) == first
    assert len(reach_runs(log_file)) == 2

    # The list changes: only the member whose paths to pass changed is reached again.
    configure('ci = { workflows = ["ci.yml"], local = "none", reach = { command = '
              + json.dumps(shlex.join([sys.executable, str(tmp_path / "rank_reach.py"),
                                       str(log_file), "answer", "--base", "{base}",
                                       "{ignore}"])) + " } }")
    again = rank_again(ended, fake)
    assert [one[2:] for one in reach_runs(log_file)[2:]] == [[]]
    assert again["rank"] == "several" and evidence_of(queue().batch(ended.id)) == again


def test_a_recorded_reach_with_no_ignored_is_reached_again_once(
        repo, ready, fake, lander_pass, configure, tmp_path):
    ended, log_file = ranked_with_reach(repo, ready, fake, lander_pass, configure,
                                        tmp_path)
    old = evidence_of(ended)
    for one in old["members"]:
        del one["ignored"]
    queue_file.append("proj-a", {"event": queue_file.RUN, "batch": ended.id,
                                 "kind": batching.EVIDENCE, "evidence": old})
    assert rank_again(ended, fake)["rank"] == "unique"
    assert len(reach_runs(log_file)) == 4
    rank_again(ended, fake)
    assert len(reach_runs(log_file)) == 4


def test_three_members_are_split_uniquely_at_most_twice(
        repo, ready, fake, lander_pass):
    third = "proj-a/c-round"
    ready()
    ready(OTHER, branch="other", file="other.txt")
    ready(third, branch="third", file="third.txt")
    first_failure = {"job": "scoped", "test": "work.txt::test_one"}
    second_failure = {"job": "scoped", "test": "other.txt::test_two"}
    fake.word, fake.failed = ci.RED, [first_failure]
    fake.words[repo.rev("main")] = ci.GREEN

    lander_pass(0.0)
    lander_pass(0.0)
    lander_pass(batching.ABSENT_S)
    first_parent = next(one for one in queue().batches
                        if one.why == batching.DIAGNOSING_WHY)
    rest = next(one for one in queue().running_batches() if one.role == batching.REST)
    suspect = next(one for one in queue().running_batches()
                   if one.role == batching.SUSPECT)
    fake.words[str(rest.candidate)] = ci.RED
    fake.failed_at[str(rest.candidate)] = [second_failure]
    fake.words[str(suspect.candidate)] = ci.PENDING

    lander_pass(batching.ABSENT_S)
    lander_pass(2 * batching.ABSENT_S)

    unique = [one for one in queue().batches if one.why == batching.DIAGNOSING_WHY]
    assert len(unique) == 2 == len(first_parent.members) - 1
    assert [len(one.members) for one in unique] == [3, 2]


# -- halving ------------------------------------------------------------------------------

def ready_many(ready, count: int) -> list[str]:
    """`count` rounds `proj-a/r<k>-round` ready and joined in order, round k's B1
    writing `m<k>.txt`."""
    names = [f"proj-a/r{index}-round" for index in range(1, count + 1)]
    for index, name in enumerate(names, start=1):
        ready(name, branch=f"b{index}", file=f"m{index}.txt")
    return names


def ended_event(batch_id: str) -> dict:
    return next(one for one in queue().events if one.get("event") == queue_file.BATCH
                and one.get("state") == queue_file.ENDED and one.get("id") == batch_id)


def halve_four(repo, ready, fake, lander_pass, failed: list[dict]):
    """Four members whose batch reads red with `failed` and is ranked; its id, the four
    names, and the batches running after (the halves, or the rest and suspect)."""
    names = ready_many(ready, 4)
    fake.word, fake.failed = ci.RED, failed
    fake.words[repo.rev("main")] = ci.GREEN
    lander_pass(0.0)
    parent = queue().running()
    lander_pass(0.0)
    said = lander_pass(batching.ABSENT_S)
    fake.word = ci.PENDING
    return parent.id, names, queue().running_batches(), said


def test_an_unpinned_red_batch_of_four_ends_halved_into_two_halves_on_one_base(
        repo, ready, fake, lander_pass):
    head = repo.rev("main")
    parent, names, running, said = halve_four(repo, ready, fake, lander_pass, [IN_SCOPED])
    assert queue().batch(parent).why == batching.HALVED_WHY
    ended = ended_event(parent)
    assert ended["rank"] == "none" and "implicated" not in ended
    assert [(one["id"], one["role"]) for one in ended["groups"]] == [
        (f"{parent}:half:1", batching.HALF), (f"{parent}:half:2", batching.HALF)]
    first, second = running
    assert first.n < second.n
    assert [[one[0] for one in half.members] for half in (first, second)] == [
        names[:2], names[2:]]
    assert (first.source, second.source) == ((parent, 0), (parent, 1))
    assert {one.role for one in running} == {batching.HALF}
    assert first.main == second.main == first.comparison == second.comparison == head
    assert fake.full_reads.count(head) >= 1
    assert any(f"batch {parent}: no failure names a member: halving into 2 and 2" in line
               for line in said)
    roles = {one.role for one in queue().batches} | {
        one.get("role") for event in queue().events for one in event.get("groups") or ()}
    assert batching.EACH_ALONE not in roles
    assert all(one.why != "each-alone" for one in queue().batches)


def test_a_several_rank_deals_the_implicated_members_across_the_halves(
        repo, ready, fake, lander_pass):
    failed = [{"job": "scoped", "test": "m1.txt::test_one"},
              {"job": "scoped", "test": "m2.txt::test_two"}]
    parent, names, running, said = halve_four(repo, ready, fake, lander_pass, failed)
    ended = ended_event(parent)
    assert (ended["why"], ended["rank"]) == (batching.HALVED_WHY, "several")
    assert ended["implicated"] == [[names[0], "B1"], [names[1], "B1"]]
    assert [[one[0] for one in half.members] for half in running] == [
        [names[0], names[3]], [names[1], names[2]]]
    assert any("several possible members: halving into 2 and 2" in line for line in said)


def test_a_red_half_whose_rank_is_unique_builds_the_rest_then_the_suspect(
        repo, ready, fake, lander_pass):
    parent, names, (first, second), _said = halve_four(repo, ready, fake, lander_pass,
                                                       [IN_SCOPED])
    fake.words[str(first.candidate)] = ci.RED
    fake.failed_at[str(first.candidate)] = [{"job": "scoped", "test": "m1.txt::test_one"}]
    lander_pass(2 * batching.ABSENT_S)
    lander_pass(3 * batching.ABSENT_S)
    assert queue().batch(first.id).why == batching.DIAGNOSING_WHY
    rest = next(one for one in queue().running_batches() if one.role == batching.REST)
    suspect = next(one for one in queue().running_batches()
                   if one.role == batching.SUSPECT)
    assert [one[0] for one in rest.members] == [names[1]]
    assert [one[0] for one in suspect.members] == [names[0]]


def test_halving_finds_the_one_bad_member_of_eight_and_lands_the_other_seven(
        repo, ready, fake, lander_pass):
    names = ready_many(ready, 8)
    bad = names[5]
    fake.red_holding, fake.failed = "m6.txt", [IN_SCOPED]
    now = 0.0
    for _turn in range(80):
        lander_pass(now)
        now += batching.ABSENT_S
        if all(queue().member(name, "B1").state not in (queue_file.IN_BATCH,
                                                          queue_file.QUEUED)
               for name in names):
            break
    assert queue().member(bad, "B1").state == queue_file.EJECTED
    assert [name for name in names
            if queue().member(name, "B1").state == queue_file.LANDED] == [
        one for one in names if one != bad]
    halvings = [one for one in queue().batches if one.why == batching.HALVED_WHY]
    assert [len(one.members) for one in halvings] == [8, 4, 2]
    moved = [one for one in queue().batches if one.why == batching.MOVED_WHY]
    assert len([one for one in queue().batches if one.source]) <= 2 * 3 + 1 + len(moved)
    assert queue().batches[-1].role == batching.CONFIRMATION
    assert not any(one.role == batching.EACH_ALONE for one in queue().batches)


def test_an_absent_half_restarts_as_the_same_half(repo, ready, fake, lander_pass):
    _parent, _names, (first, _second), _said = halve_four(repo, ready, fake, lander_pass,
                                                          [IN_SCOPED])
    fake.words[str(first.candidate)] = ci.ABSENT
    lander_pass(3 * batching.ABSENT_S)
    assert queue().batch(first.id).why == batching.ABSENT_WHY
    restarted = next(one for one in queue().running_batches() if one.n > first.n
                     and one.group_id == first.group_id)
    assert restarted.role == batching.HALF
    assert [one[:2] for one in restarted.members] == [one[:2] for one in first.members]


def test_a_half_ended_by_a_pause_keeps_its_role_until_the_queue_resumes(
        repo, ready, fake, lander_pass):
    _parent, _names, (first, _second), _said = halve_four(repo, ready, fake, lander_pass,
                                                          [IN_SCOPED])
    batching._Pass(
        "proj-a", settings=settings.load(), candidate_ci=fake, env=None, comms=None,
        say=lambda _line: None, clock=lambda: 2 * batching.ABSENT_S,
        lock_wait_s=0).pause("a test pause", first)
    paused = queue().batch(first.id)
    assert paused.why == batching.PAUSED_WHY and queue().paused
    assert (paused.regroup_roles, paused.regroup_ids) == ([batching.HALF], [first.group_id])
    queue_file.append("proj-a", {"event": queue_file.RESUMED})
    lander_pass(2 * batching.ABSENT_S + 2)
    rebuilt = next(one for one in queue().running_batches() if one.source == (first.id, 0))
    assert (rebuilt.role, rebuilt.group_id) == (batching.HALF, first.group_id)


def test_a_half_whose_carry_fails_is_rebuilt_as_the_same_half(
        repo, ready, fake, lander_pass):
    _parent, _names, (first, second), _said = halve_four(repo, ready, fake, lander_pass,
                                                         [IN_SCOPED])
    fake.check_code = 1
    repo.commit("hand.txt", "a hand commit on main")
    fake.words[str(first.candidate)] = ci.GREEN
    through(fake, lander_pass, 2 * batching.ABSENT_S)
    carried = [one for one in queue().batch(first.id).runs if one.get("kind") == batching.CARRY]
    assert carried and carried[-1]["carried"] is False
    assert queue().batch(first.id).why == batching.MOVED_WHY
    rebuilt = next(one for one in queue().running_batches() if one.source == (first.id, 0))
    assert (rebuilt.role, rebuilt.group_id) == (batching.HALF, first.group_id)
    assert rebuilt.main == repo.rev("main") != second.main


def test_each_alone_groups_recorded_before_halving_finish_as_before(
        repo, ready, fake, lander_pass):
    head = repo.rev("main")
    ready()
    ready(OTHER, branch="other", file="other.txt")
    fake.word = ci.PENDING
    lander_pass(0.0)
    parent = queue().running()
    queue_file.append("proj-a", {
        "event": queue_file.BATCH, "state": queue_file.ENDED, "id": parent.id,
        "why": "each-alone", "rank": "none",
        "groups": [{"id": f"{parent.id}:each-alone:{index}", "role": batching.EACH_ALONE,
                    "members": [list(one)]}
                   for index, one in enumerate(parent.members, start=1)]})
    lander_pass(0.0)
    first, second = queue().running_batches()
    assert (first.role, second.role) == (batching.EACH_ALONE, batching.EACH_ALONE)
    assert first.comparison == second.comparison == head and head in fake.full_reads

    fake.words[str(second.candidate)] = ci.ABSENT
    lander_pass(batching.ABSENT_S)
    restarted = next(one for one in queue().running_batches() if one.n > second.n)
    assert (restarted.role, restarted.group_id) == (batching.EACH_ALONE, second.group_id)
    del fake.words[str(second.candidate)]

    fake.words[str(first.candidate)] = ci.RED
    fake.failed = [IN_SCOPED]
    lander_pass(batching.ABSENT_S)
    lander_pass(2 * batching.ABSENT_S)
    lander_pass(3 * batching.ABSENT_S)
    assert queue().batch(first.id).why == batching.CONFIRM_WHY
    assert any(one.role == batching.CONFIRMATION for one in queue().running_batches())


def depart(how: str, tree, name: str = OTHER) -> None:
    """`name` B1, whose worktree is `tree`, goes from its batch: it leaves, its branch
    moves, or its build ends."""
    if how == "leave":
        joining.leave(name, "B1", by="coder")
    elif how == "move":
        tree.commit("moved.txt", "a commit after joining")
    else:
        dropping.drop_build(name, "B1", by="operator", record="comms:7654321",
                            run_by="planner")


DEPARTURES = ["leave", "move", "end"]


@pytest.mark.parametrize("how", DEPARTURES)
def test_a_departure_during_the_red_rerun_rebuilds_the_survivor_in_the_same_pass(
        repo, ready, fake, lander_pass, tmp_path, how):
    ready()
    other = ready(OTHER, branch="other", file="other.txt")
    fake.word, fake.failed = ci.RED, [IN_SCOPED]
    lander_pass(0.0)
    parent = queue().running()
    lander_pass(0.0)
    depart(how, other)

    lander_pass(1.0)

    assert queue().batch(parent.id).why == "a member left"
    assert queue().member(OTHER, "B1").state == queue_file.LEFT
    assert rebuilt_after(tmp_path, ROUND, parent.id)


@pytest.mark.parametrize("how", DEPARTURES)
def test_a_departure_during_the_comparison_wait_rebuilds_the_survivor_in_the_same_pass(
        repo, ready, fake, lander_pass, tmp_path, how):
    main_head = repo.rev("main")
    ready()
    other = ready(OTHER, branch="other", file="other.txt")
    fake.word, fake.failed = ci.RED, [IN_SCOPED]
    fake.words[main_head] = ci.PENDING
    queue_file.append("proj-a", {"event": queue_file.RED, "head": "f" * 40,
                                  "run": ["old"], "failures": [IN_LINUX]})
    lander_pass(0.0)
    parent = queue().running()
    lander_pass(0.0)
    lander_pass(batching.ABSENT_S)
    assert queue().waiting_on["batch"] == parent.id
    depart(how, other)

    lander_pass(batching.ABSENT_S + 1)

    assert queue().batch(parent.id).why == "a member left"
    assert queue().member(OTHER, "B1").state == queue_file.LEFT
    assert rebuilt_after(tmp_path, ROUND, parent.id)


def test_a_not_compared_lone_failure_holds_then_a_later_run_releases_it(
        repo, ready, fake, lander_pass):
    main_head = repo.rev("main")
    ready()
    fake.word, fake.failed = ci.RED, [IN_SCOPED]
    fake.words[main_head] = ci.RED
    fake.failed_at[main_head] = [{"job": "setup", "test": None}]
    lander_pass(0.0)
    lander_pass(0.0)
    lander_pass(batching.ABSENT_S)
    member = queue().member(ROUND, "B1")
    assert member.state == queue_file.HELD
    assert queue().running_batches() == [] and batching.take(queue()) == []
    said = queue_view.lines(queue(), lander_runs=False)
    assert any("comparison did not prove" in line for line in said)
    assert any("--leave" in line for line in said)

    fake.failed_at[main_head] = [IN_LINUX]
    fake.full_run_ids[main_head] = "999"
    reruns = list(fake.reruns)
    lander_pass(2 * batching.ABSENT_S)
    released = queue().running()
    assert released is not None and released.role == "released"
    assert queue().member(ROUND, "B1").state == queue_file.IN_BATCH
    assert fake.reruns == reruns


def test_a_held_member_whose_branch_moves_leaves_the_hold(
        repo, ready, fake, lander_pass):
    main_head = repo.rev("main")
    tree = ready()
    fake.word, fake.failed = ci.RED, [IN_SCOPED]
    fake.words[main_head] = ci.RED
    fake.failed_at[main_head] = [{"job": "setup", "test": None}]
    lander_pass(0.0)
    lander_pass(0.0)
    lander_pass(batching.ABSENT_S)
    assert queue().member(ROUND, "B1").state == queue_file.HELD
    tree.commit("moved.txt", "the branch moved while held")
    lander_pass(2 * batching.ABSENT_S)
    member = queue().member(ROUND, "B1")
    assert member.state == queue_file.LEFT and member.reason == queue_file.MOVED


def test_a_later_comparison_read_failure_keeps_the_same_hold(
        repo, ready, fake, lander_pass):
    main_head = repo.rev("main")
    ready()
    fake.word, fake.failed = ci.RED, [IN_SCOPED]
    fake.words[main_head] = ci.RED
    fake.failed_at[main_head] = [{"job": "setup", "test": None}]
    lander_pass(0.0)
    lander_pass(0.0)
    lander_pass(batching.ABSENT_S)
    held = queue().member(ROUND, "B1")
    assert held.state == queue_file.HELD
    batch = held.batch

    fake.full_run_ids[main_head] = "999"
    fake.full_read_fails = True
    lander_pass(2 * batching.ABSENT_S)
    held = queue().member(ROUND, "B1")
    assert held.state == queue_file.HELD and held.batch == batch
    assert queue().running_batches() == []


def test_a_failing_local_run_is_rerun_then_compared_with_local_at_m(
        repo, ready, fake, lander_pass, tmp_path, configure):
    configure('ci = { workflows = ["ci.yml"], local = { command = "ci-local" } }')
    main_head = repo.rev("main")
    ready()
    fake.local_code, fake.local_codes[main_head] = 1, 0
    lander_pass()
    candidate = queue().running().candidate
    for _ in range(4):
        lander_pass()
    confirmation = queue().running()
    assert fake.locals == [candidate, candidate, main_head, confirmation.candidate]
    for _ in range(3):
        lander_pass()
    lander_pass(batching.ABSENT_S)
    assert events(tmp_path, ROUND, "queue.ejected")[-1]["failures"] == [LOCAL_FAILED]


def test_a_stalled_local_comparison_keeps_a_moved_target_batch_for_retry(
        repo, ready, fake, lander_pass, configure):
    configure('ci = { workflows = ["ci.yml"], local = { command = "ci-local" } }')
    main_head = repo.rev("main")
    ready()
    fake.local_code = 1
    lander_pass()
    batch = queue().running()
    lander_pass()
    lander_pass()

    repo.commit("hand.txt", "a hand commit on main")
    fake.local_refusal = "check line stalled while waiting for its holder"
    lander_pass()
    lander_pass()

    found = queue()
    kept = found.batch(batch.id)
    assert found.running().id == batch.id
    assert kept.why is None and len(found.batches) == 1
    assert found.member(ROUND, "B1").state == queue_file.IN_BATCH
    waits = [one for one in kept.runs if one["kind"] == batching.LOCAL_WAIT]
    assert [one["commit"] for one in waits] == [main_head]
    assert kept.runs[-1]["kind"] == batching.LOCAL_STARTED
    assert kept.runs[-1]["head"] == main_head


def test_a_local_failure_main_has_too_lands_and_the_gate_accepts_it(
        repo, ready, fake, lander_pass, tmp_path, configure):
    configure('ci = { workflows = ["ci.yml"], local = { command = "ci-local" } }')
    ready()
    fake.local_code = 1
    for _ in range(5):
        lander_pass()
    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert events(tmp_path, ROUND, ci.READ)[-1]["excused"] == [LOCAL_FAILED]
    assert events(tmp_path, ROUND, finishing.DONE)


# -- beside a hunt ------------------------------------------------------------------------

STEP_S = batching.ABSENT_S


def join_round(ready, index: int, *, urgent: bool = False) -> str:
    """Round `proj-a/r<index>-round` ready and joined, urgent when asked, its B1 writing
    `m<index>.txt`; its name."""
    name = f"proj-a/r{index}-round"
    ready(name, branch=f"b{index}", file=f"m{index}.txt", joins=not urgent)
    if urgent:
        joining.join(name, "B1", by="coder", urgent=True)
    return name


def beside_ids() -> list[str]:
    return [one.id for one in queue().batches if one.beside]


def built_event(batch_id: str) -> dict:
    return next(one for one in queue().events if one.get("event") == queue_file.BATCH
                and one.get("state") == queue_file.BUILT and one.get("id") == batch_id)


def running_in(root_id: str) -> list[queue_file.Batch]:
    """The running batches of the tree whose root is `root_id`."""
    trees = queue().trees()
    return [one for one in trees.running if trees.root(one).id == root_id]


def state_of(name: str) -> str:
    return queue().member(name, "B1").state


def batch_of(name: str) -> queue_file.Batch | None:
    member = queue().member(name, "B1")
    return None if member.batch is None else queue().batch(member.batch)


def run_until(lander_pass, now: float, done, *, most: int = 10) -> float:
    """Passes, the clock moving `STEP_S` each, until `done()` holds; the clock after."""
    for _turn in range(most):
        if done():
            return now
        lander_pass(now)
        now += STEP_S
    assert done()
    return now


def beside_hunt(repo, ready, fake, lander_pass, *, members: int = 1):
    """A hunt (a batch of four halved) and a batch of `members` new rounds built beside
    it: the hunt's root id, its halves, the beside batch, and the clock after."""
    parent, _names, halves, _said = halve_four(repo, ready, fake, lander_pass, [IN_SCOPED])
    for index in range(5, 5 + members):
        join_round(ready, index)
    lander_pass(2 * STEP_S)
    (beside,) = beside_ids()
    return parent, halves, queue().batch(beside), 3 * STEP_S


def two_hunts(repo, ready, fake, lander_pass):
    """A hunt, and a batch of two built beside it that went red and was halved: the
    first root's id, its halves, the beside batch, its halves, and the clock after."""
    parent, halves, beside, now = beside_hunt(repo, ready, fake, lander_pass, members=2)
    fake.words[str(beside.candidate)] = ci.RED
    now = run_until(lander_pass, now, lambda: queue().batch(beside.id).ended)
    assert queue().batch(beside.id).why == batching.HALVED_WHY
    beside_halves = [one for one in queue().running_batches()
                     if one.source and one.source[0] == beside.id]
    assert len(beside_halves) == 2
    return parent, halves, beside, beside_halves, now


def test_the_trees_read_roots_through_source_and_on_and_hunts_by_root():
    def built(n: int, **fields) -> dict:
        return {"event": queue_file.BATCH, "state": queue_file.BUILT, "id": f"b-{n}",
                "n": n, "main": "m", "branch": f"queue-b-{n}", "members": [], **fields}

    def ended(n: int, why: str) -> dict:
        return {"event": queue_file.BATCH, "state": queue_file.ENDED, "id": f"b-{n}",
                "why": why}

    found = queue_file.fold("proj-a", [
        built(1), built(2, on="b-1"), ended(1, batching.DIAGNOSING_WHY),
        ended(2, "the batch below, b-1, ended: diagnosing"),
        built(3, source=["b-1", 0], role=batching.REST),
        built(4, source=["b-1", 1], role=batching.SUSPECT),
        built(5, beside=True), ended(3, batching.HALVED_WHY),
        built(6, source=["b-3", 0], role=batching.HALF),
        built(7, source=["b-3", 1], role=batching.HALF)])
    trees = found.trees()
    by_id = {one.id: one for one in found.batches}
    assert [trees.root(by_id[f"b-{n}"]).id for n in range(1, 8)] == [
        "b-1", "b-1", "b-1", "b-1", "b-5", "b-1", "b-1"]
    assert [one.beside for one in found.batches] == [False] * 4 + [True, False, False]
    # The suspect's own chain holds no halving; its root's tree does.
    assert trees.hunting(by_id["b-4"]) and not trees.hunting(by_id["b-5"])
    assert [one.id for one in trees.hunts()] == ["b-1"]
    assert [one.id for one in trees.landing_order()] == ["b-4", "b-6", "b-7", "b-5"]
    assert trees.beside_holder().id == "b-5" and not trees.beside_open()
    assert [one.id for one in trees.beside_tree()] == ["b-5"]
    stacked = queue_file.fold("proj-a", [*found.events, built(8, on="b-5")]).trees()
    assert [one.id for one in stacked.beside_tree()] == ["b-5", "b-8"]
    # A running tree that is neither the hunt nor a beside tree leaves no stack beside.
    other = queue_file.fold("proj-a", [*found.events, built(8)]).trees()
    assert other.beside_tree() == ()
    plain = queue_file.fold("proj-a", [built(1), built(2, on="b-1"), built(3)])
    assert [one.id for one in plain.trees().landing_order()] == ["b-1", "b-2", "b-3"]
    assert plain.trees().hunts() == [] and plain.trees().beside_tree() == ()


def test_one_batch_is_built_beside_a_hunt_on_the_targets_head_and_no_second(
        repo, ready, fake, lander_pass):
    head = repo.rev("main")
    _parent, halves, beside, now = beside_hunt(repo, ready, fake, lander_pass)
    built = built_event(beside.id)
    assert built["beside"] is True and "on" not in built and "source" not in built
    assert beside.main == head and beside.role is None
    assert [one[0] for one in beside.members] == ["proj-a/r5-round"]
    assert {one.id for one in queue().running_batches()} == {
        halves[0].id, halves[1].id, beside.id}
    sixth = join_round(ready, 6)
    lander_pass(now)
    assert beside_ids() == [beside.id]
    assert state_of(sixth) == queue_file.QUEUED


def test_while_a_half_waits_to_be_built_no_batch_is_built_beside(
        repo, ready, fake, lander_pass):
    ready_many(ready, 4)
    fake.word, fake.failed = ci.RED, [IN_SCOPED]
    fake.words[repo.rev("main")] = ci.GREEN
    lander_pass(0.0)
    lander_pass(0.0)
    fifth = join_round(ready, 5)
    lander_pass(STEP_S)
    fake.word = ci.PENDING
    assert any(one.why == batching.HALVED_WHY for one in queue().batches)
    assert len(queue().running_batches()) == 2 and beside_ids() == []
    assert state_of(fifth) == queue_file.QUEUED
    lander_pass(2 * STEP_S)
    assert batch_of(fifth).beside


def test_while_paused_a_half_the_pause_keeps_back_leaves_an_urgent_member_a_beside_batch(
        repo, ready, fake, lander_pass):
    _parent, _names, (first, second), _said = halve_four(repo, ready, fake, lander_pass,
                                                         [IN_SCOPED])
    batching._Pass(
        "proj-a", settings=settings.load(), candidate_ci=fake, env=None, comms=None,
        say=lambda _line: None, clock=lambda: 2 * STEP_S,
        lock_wait_s=0).pause("a test pause", first)
    assert queue().batch(first.id).why == batching.PAUSED_WHY and queue().paused
    assert not queue().batch(second.id).ended
    plain = join_round(ready, 5)
    lander_pass(3 * STEP_S)
    assert beside_ids() == [] and state_of(plain) == queue_file.QUEUED
    urgent = join_round(ready, 6, urgent=True)
    lander_pass(4 * STEP_S)
    assert batch_of(urgent).beside
    assert [one[0] for one in batch_of(urgent).members] == [urgent]
    assert state_of(plain) == queue_file.QUEUED
    assert [source for source, _members in queue().regrouped()] == [(first.id, 0)]


def test_no_batch_starts_beside_while_two_hunts_run_and_one_does_once_one_ends(
        repo, ready, fake, lander_pass):
    parent, _halves, beside, _beside_halves, now = two_hunts(repo, ready, fake,
                                                             lander_pass)
    seventh = join_round(ready, 7)
    lander_pass(now)
    now += STEP_S
    assert [one.id for one in queue().trees().hunts()] == [parent, beside.id]
    assert state_of(seventh) == queue_file.QUEUED
    said = queue_view.lines(queue(), lander_runs=False)
    assert (f"beside: 2 hunts running ({parent}, {beside.id}); members wait until one "
            "ends") in said
    for _turn in range(8):
        if not running_in(parent):
            break
        assert state_of(seventh) == queue_file.QUEUED
        for one in running_in(parent):
            fake.words[str(one.candidate)] = ci.GREEN
        lander_pass(now)
        now += STEP_S
    assert not running_in(parent)
    if state_of(seventh) == queue_file.QUEUED:
        lander_pass(now)
    assert batch_of(seventh).beside
    assert not any(line.startswith("beside:")
                   for line in queue_view.lines(queue(), lander_runs=False))


def test_a_second_hunts_green_half_waits_for_the_first_hunt_which_never_waits_for_it(
        repo, ready, fake, lander_pass):
    _parent, (first, second), _beside, beside_halves, now = two_hunts(
        repo, ready, fake, lander_pass)
    assert beside_halves[0].n > second.n
    fake.words[str(beside_halves[0].candidate)] = ci.GREEN
    fake.words[str(first.candidate)] = ci.GREEN
    lander_pass(now)
    assert queue().batch(first.id).why == batching.LANDED_WHY
    assert not queue().batch(beside_halves[0].id).ended
    fake.words[str(second.candidate)] = ci.RED
    for _turn in range(10):
        if queue().batch(second.id).ended:
            break
        assert not queue().batch(beside_halves[0].id).ended
        now += STEP_S
        lander_pass(now)
    assert queue().batch(second.id).why == batching.HALVED_WHY
    # The green half's carry started its check in the pass that halved the hunt, so that
    # pass built nothing; the next lands it and builds the halves on the head it made.
    lander_pass(now + STEP_S)
    assert queue().batch(beside_halves[0].id).why == batching.LANDED_WHY
    halves = [one for one in queue().running_batches()
              if one.source and one.source[0] == second.id]
    assert len(halves) == 2 and {one.main for one in halves} == {repo.rev("main")}


def test_a_beside_tree_ranked_unique_holds_the_beside_place_until_its_groups_end(
        repo, ready, fake, lander_pass):
    _parent, _halves, beside, now = beside_hunt(repo, ready, fake, lander_pass, members=2)
    fake.words[str(beside.candidate)] = ci.RED
    fake.failed_at[str(beside.candidate)] = [{"job": "scoped", "test": "m5.txt::test_one"}]
    now = run_until(lander_pass, now, lambda: queue().batch(beside.id).ended)
    assert queue().batch(beside.id).why == batching.DIAGNOSING_WHY
    seventh = join_round(ready, 7)
    lander_pass(now)
    now += STEP_S
    assert state_of(seventh) == queue_file.QUEUED and beside_ids() == [beside.id]
    assert (f"beside: batch {beside.id}'s tree holds the beside place; members wait "
            "until it ends") in queue_view.lines(queue(), lander_runs=False)
    for name in ("proj-a/r5-round", "proj-a/r6-round"):
        joining.leave(name, "B1", by="coder")
    run_until(lander_pass, now, lambda: state_of(seventh) != queue_file.QUEUED, most=2)
    assert not running_in(beside.id)
    assert batch_of(seventh).beside


def test_with_no_hunt_running_source_groups_take_no_batch_beside(
        repo, ready, fake, lander_pass):
    ready()
    ready(OTHER, branch="other", file="other.txt")
    fake.word = ci.RED
    fake.failed = [{"job": "scoped", "test": "work.txt::test_one"}]
    lander_pass(0.0)
    lander_pass(0.0)
    lander_pass(STEP_S)
    assert {one.role for one in queue().running_batches()} == {batching.REST,
                                                                batching.SUSPECT}
    fake.word = ci.PENDING
    third = join_round(ready, 3)
    lander_pass(2 * STEP_S)
    assert state_of(third) == queue_file.QUEUED and beside_ids() == []
    assert not any(line.startswith("beside:")
                   for line in queue_view.lines(queue(), lander_runs=False))


def test_an_each_alone_or_a_confirmation_tree_leaves_no_beside_place():
    def built(n: int, **fields) -> dict:
        return {"event": queue_file.BATCH, "state": queue_file.BUILT, "id": f"b-{n}",
                "n": n, "main": "m", "branch": f"queue-b-{n}", "members": [], **fields}

    each_alone = queue_file.fold("proj-a", [
        built(1), {"event": queue_file.BATCH, "state": queue_file.ENDED, "id": "b-1",
                   "why": "each-alone"},
        built(2, source=["b-1", 0], role=batching.EACH_ALONE)])
    confirmation = queue_file.fold("proj-a", [
        built(1), {"event": queue_file.BATCH, "state": queue_file.ENDED, "id": "b-1",
                   "why": batching.CONFIRM_WHY},
        built(2, source=["b-1", 0], role=batching.CONFIRMATION)])
    for found in (each_alone, confirmation):
        trees = found.trees()
        assert trees.hunts() == [] and trees.beside_holder().id == "b-1"
        assert not trees.beside_open()


def test_a_suspect_whose_roots_rest_was_halved_belongs_to_the_hunt(
        repo, ready, fake, lander_pass):
    names = ready_many(ready, 3)
    fake.word = ci.RED
    fake.failed = [{"job": "scoped", "test": "m1.txt::test_one"}]
    fake.words[repo.rev("main")] = ci.GREEN
    lander_pass(0.0)
    root = queue().running()
    lander_pass(0.0)
    lander_pass(STEP_S)
    fake.word = ci.PENDING
    rest = next(one for one in queue().running_batches() if one.role == batching.REST)
    suspect = next(one for one in queue().running_batches()
                   if one.role == batching.SUSPECT)
    fake.words[str(rest.candidate)] = ci.RED
    fake.failed_at[str(rest.candidate)] = [IN_SCOPED]
    now = run_until(lander_pass, 2 * STEP_S, lambda: queue().batch(rest.id).ended)
    assert queue().batch(rest.id).why == batching.HALVED_WHY
    for name in names[1:]:
        joining.leave(name, "B1", by="coder")
    fourth = join_round(ready, 4)
    now = run_until(lander_pass, now, lambda: state_of(fourth) != queue_file.QUEUED,
                    most=2)
    assert running_in(root.id) == [queue().batch(suspect.id)]
    assert queue().trees().hunting(suspect) and batch_of(fourth).beside
    fake.words[str(suspect.candidate)] = ci.RED
    fake.failed_at[str(suspect.candidate)] = [IN_SCOPED]
    run_until(lander_pass, now, lambda: queue().batch(suspect.id).ended)
    (confirmation,) = running_in(root.id)
    assert confirmation.role == batching.CONFIRMATION
    assert queue().trees().hunting(confirmation)
    assert [one.id for one in queue().trees().hunts()] == [root.id]


def test_a_hunt_half_built_after_a_beside_batch_lands_while_the_beside_batch_waits(
        repo, ready, fake, lander_pass):
    _parent, (first, second), beside, now = beside_hunt(repo, ready, fake, lander_pass)
    fifth = "proj-a/r5-round"
    fake.words[str(first.candidate)] = ci.GREEN
    fake.words[str(beside.candidate)] = ci.GREEN
    lander_pass(now)
    assert queue().batch(first.id).why == batching.LANDED_WHY
    assert not queue().batch(beside.id).ended
    fake.words[str(beside.candidate)] = ci.PENDING
    fake.words[str(second.candidate)] = ci.RED
    now = run_until(lander_pass, now + STEP_S, lambda: queue().batch(second.id).ended)
    assert queue().batch(second.id).why == batching.HALVED_WHY
    one, two = (one for one in queue().running_batches() if one.role == batching.HALF)
    assert one.n > beside.n and two.n > beside.n
    fake.words[str(beside.candidate)] = ci.GREEN
    fake.words[str(one.candidate)] = ci.GREEN
    lander_pass(now)
    assert queue().batch(one.id).why == batching.LANDED_WHY
    assert not queue().batch(beside.id).ended and state_of(fifth) == queue_file.IN_BATCH
    joining.leave(two.members[0][0], "B1", by="coder")
    through(fake, lander_pass, now + STEP_S)
    landed = queue().batch(beside.id)
    assert landed.why == batching.LANDED_WHY and state_of(fifth) == queue_file.LANDED
    (carry,) = [run for run in landed.runs if run.get("kind") == batching.CARRY]
    assert carry["carried"] is True and carry["onto"] == one.candidate
    assert not any(one.why == batching.MOVED_WHY for one in queue().batches)


def test_a_beside_batch_lands_in_the_pass_the_hunts_last_batch_ends_and_the_hunt_builds_on_it(
        repo, ready, fake, lander_pass):
    _parent, _names, (first, second), _said = halve_four(repo, ready, fake, lander_pass,
                                                         [IN_SCOPED])
    fake.words[str(first.candidate)] = ci.GREEN
    lander_pass(2 * STEP_S)
    assert queue().batch(first.id).why == batching.LANDED_WHY
    join_round(ready, 5)
    lander_pass(3 * STEP_S)
    (beside_id,) = beside_ids()
    beside = queue().batch(beside_id)
    assert beside.main == repo.rev("main")
    fake.words[str(second.candidate)] = ci.ABSENT
    lander_pass(4 * STEP_S)
    assert queue().batch(second.id).why == batching.ABSENT_WHY
    (restarted,) = running_in(_parent)
    assert restarted.group_id == second.group_id and restarted.n > beside.n
    fake.words[str(beside.candidate)] = ci.GREEN
    lander_pass(5 * STEP_S)
    assert not queue().batch(beside.id).ended
    fake.words[str(restarted.candidate)] = ci.RED
    run_until(lander_pass, 6 * STEP_S, lambda: queue().batch(restarted.id).ended)
    assert queue().batch(restarted.id).why == batching.HALVED_WHY
    landed = queue().batch(beside.id)
    assert landed.why == batching.LANDED_WHY
    assert not any(one.get("kind") == batching.CARRY for one in landed.runs)
    assert repo.rev("main") == beside.candidate
    halves = running_in(_parent)
    assert len(halves) == 2 and {one.main for one in halves} == {beside.candidate}
    assert not any(one.why == batching.MOVED_WHY for one in queue().batches)


@pytest.mark.parametrize("holds", [1, 2])
def test_a_released_hold_counts_as_a_hunt_and_lands_without_waiting_for_beside_trees(
        repo, ready, fake, lander_pass, holds):
    head = repo.rev("main")
    names = [join_round(ready, 1), join_round(ready, 2)]
    fake.word, fake.failed = ci.RED, [IN_SCOPED]
    fake.words[head] = ci.RED
    fake.failed_at[head] = [{"job": "setup", "test": None}]
    lander_pass(0.0)
    root = queue().running()
    fake.word = ci.PENDING
    fake.words[str(root.candidate)] = ci.RED
    now = run_until(lander_pass, 0.0, lambda: queue().batch(root.id).ended)
    assert queue().batch(root.id).why == batching.HALVED_WHY
    first, second = running_in(root.id)

    join_round(ready, 3)
    join_round(ready, 4)
    lander_pass(now)
    now += STEP_S
    (beside_id,) = beside_ids()
    fake.words[str(queue().batch(beside_id).candidate)] = ci.RED
    now = run_until(lander_pass, now, lambda: queue().batch(beside_id).ended)
    assert queue().batch(beside_id).why == batching.HALVED_WHY

    fake.words[str(first.candidate)] = ci.RED
    fake.words[str(second.candidate)] = ci.RED if holds == 2 else ci.GREEN
    now = run_until(lander_pass, now, lambda: not running_in(root.id))
    assert len(queue().held()) == holds
    assert [one.id for one in queue().trees().hunts()] == [beside_id]

    join_round(ready, 5)
    join_round(ready, 6)
    lander_pass(now)
    now += STEP_S
    (_first_beside, second_beside) = beside_ids()
    assert batch_of("proj-a/r5-round").id == second_beside

    fake.failed_at[head] = [IN_LINUX]
    fake.full_run_ids[head] = "999"
    lander_pass(now)
    now += STEP_S
    released = [one for one in queue().running_batches() if one.role == "released"]
    assert len(released) == holds
    assert {queue().trees().root(one).id for one in released} == {root.id}
    assert [one.id for one in queue().trees().hunts()] == [root.id, beside_id]
    # A merge made again within a second is the same commit, still red in the fake's words.
    for one in released:
        fake.words[str(one.candidate)] = ci.PENDING

    fake.words[str(queue().batch(second_beside).candidate)] = ci.RED
    fake.failed_at[str(queue().batch(second_beside).candidate)] = [
        {"job": "scoped", "test": "tests/test_b.py::test_two"}]
    now = run_until(lander_pass, now, lambda: queue().batch(second_beside).ended)
    assert queue().batch(second_beside).why == batching.HALVED_WHY
    assert [one.id for one in queue().trees().hunts()] == [root.id, beside_id,
                                                          second_beside]
    seventh = join_round(ready, 7)
    lander_pass(now)
    now += STEP_S
    assert state_of(seventh) == queue_file.QUEUED and len(beside_ids()) == 2
    for one in released:
        fake.words[str(one.candidate)] = ci.GREEN
    through(fake, lander_pass, now)
    assert all(queue().batch(one.id).why == batching.LANDED_WHY for one in released)
    assert all(state_of(name) == queue_file.LANDED for name in names[:holds])
    assert running_in(beside_id) and running_in(second_beside)


NEW_IN_LINUX = {"job": "linux", "test": "tests/test_c.py::test_three"}


def two_held_at_one_head(repo, ready, fake, lander_pass, failed: list[list[dict]]):
    """Two rounds, batched, halved and each held alone at the target's head, the first
    failing `failed[0]` and the second `failed[1]`: the head, the rounds' names and the
    clock after."""
    head = repo.rev("main")
    names = [join_round(ready, 1), join_round(ready, 2)]
    fake.word, fake.failed = ci.RED, [IN_SCOPED]
    fake.words[head] = ci.RED
    fake.failed_at[head] = [{"job": "setup", "test": None}]
    lander_pass(0.0)
    root = queue().running()
    fake.word = ci.PENDING
    fake.words[str(root.candidate)] = ci.RED
    now = run_until(lander_pass, 0.0, lambda: queue().batch(root.id).ended)
    assert queue().batch(root.id).why == batching.HALVED_WHY
    for half in running_in(root.id):
        (name, _stage, _tip) = half.members[0]
        fake.words[str(half.candidate)] = ci.RED
        fake.failed_at[str(half.candidate)] = failed[names.index(name)]
    now = run_until(lander_pass, now, lambda: not running_in(root.id))
    assert {one.name for one in queue().held()} == set(names)
    holds = [one for one in queue().events if one.get("event") == queue_file.HOLD]
    assert {one["comparison"] for one in holds} == {head}
    return head, names, now


def full_runs_at(head: str) -> list[list[str]]:
    """The runs of every full-run read the queue recorded at `head`, oldest first."""
    return [list(one.get("run") or ()) for one in queue().events
            if one.get("event") in (queue_file.RED, queue_file.GREEN)
            and one.get("head") == head]


def test_a_full_run_read_in_an_earlier_pass_is_not_recorded_again_or_released_on(
        repo, ready, fake, lander_pass):
    head, names, now = two_held_at_one_head(repo, ready, fake, lander_pass,
                                            [[IN_SCOPED], [IN_SCOPED]])
    before = full_runs_at(head)
    fake.full_run_ids[head] = "999"
    lander_pass(now)
    now += STEP_S
    assert full_runs_at(head) == [*before, ["999"]]
    assert {one.name for one in queue().held()} == set(names)

    lander_pass(now)
    now += STEP_S
    assert full_runs_at(head) == [*before, ["999"]]
    assert {one.name for one in queue().held()} == set(names)
    assert not any(one.get("event") == queue_file.RELEASED for one in queue().events)

    fake.failed_at[head] = [IN_LINUX]
    fake.full_run_ids[head] = "1000"
    lander_pass(now)
    assert full_runs_at(head) == [*before, ["999"], ["1000"]]
    released = [one for one in queue().events if one.get("event") == queue_file.RELEASED]
    assert sorted(one[write.ROUND] for one in released) == sorted(names)
    assert {one["role"] for one in released} == {"released"}
    assert queue().held() == []


def test_two_holds_at_one_head_are_each_judged_on_their_own_failures_by_one_read(
        repo, ready, fake, lander_pass):
    head, (own, new), now = two_held_at_one_head(repo, ready, fake, lander_pass,
                                                 [[IN_SCOPED], [NEW_IN_LINUX]])
    reads = len(fake.full_reads)
    fake.failed_at[head] = [IN_LINUX]
    fake.full_run_ids[head] = "999"
    lander_pass(now)
    assert fake.full_reads[reads:] == [head]
    assert full_runs_at(head)[-1] == ["999"]
    released = {one[write.ROUND]: one for one in queue().events
                if one.get("event") == queue_file.RELEASED}
    assert set(released) == {own, new}
    assert released[own]["role"] == "released"
    assert released[new]["role"] == batching.CONFIRMATION
    assert queue().held() == []


def test_two_holds_at_two_heads_released_in_one_pass_count_as_one_hunt_and_land_first(
        repo, ready, fake, lander_pass):
    first_head = repo.rev("main")
    setup = [{"job": "setup", "test": None}]
    names = [join_round(ready, 1), join_round(ready, 2), join_round(ready, 3)]
    fake.word, fake.failed = ci.RED, [IN_SCOPED]
    fake.words[first_head] = ci.RED
    fake.failed_at[first_head] = setup
    lander_pass(0.0)
    root = queue().running()
    fake.word = ci.PENDING
    fake.words[str(root.candidate)] = ci.RED
    now = run_until(lander_pass, 0.0, lambda: queue().batch(root.id).ended)
    assert queue().batch(root.id).why == batching.HALVED_WHY
    (alone,) = [one for one in running_in(root.id) if len(one.members) == 1]
    (pair,) = [one for one in running_in(root.id) if len(one.members) == 2]
    join_round(ready, 4)
    lander_pass(now)
    now += STEP_S
    (beside,) = beside_ids()

    fake.words[str(alone.candidate)] = ci.RED
    now = run_until(lander_pass, now, lambda: queue().batch(alone.id).ended)
    assert queue().batch(alone.id).why == batching.HELD_WHY
    repo.commit("hand.txt", "a hand commit on main")
    second_head = repo.rev("main")
    fake.words[second_head] = ci.RED
    fake.failed_at[second_head] = setup
    fake.words[str(pair.candidate)] = ci.RED
    now = run_until(lander_pass, now, lambda: queue().batch(pair.id).ended)
    assert queue().batch(pair.id).why == batching.HALVED_WHY
    held_half, landing_half = running_in(root.id)
    assert {held_half.main, landing_half.main} == {second_head}
    fake.words[str(held_half.candidate)] = ci.RED
    fake.words[str(landing_half.candidate)] = ci.GREEN
    now = run_until(lander_pass, now, lambda: not running_in(root.id))
    assert queue().batch(held_half.id).why == batching.HELD_WHY
    assert queue().batch(landing_half.id).why == batching.LANDED_WHY
    holds = [one["comparison"] for one in queue().events
             if one.get("event") == queue_file.HOLD]
    assert sorted(holds) == sorted([first_head, second_head])
    assert queue().trees().hunts() == [] and not queue().batch(beside).ended

    for head in (first_head, second_head):
        fake.failed_at[head] = [IN_LINUX]
        fake.full_run_ids[head] = "999"
    lander_pass(now)
    now += STEP_S
    released = [one for one in queue().running_batches() if one.role == "released"]
    assert len(released) == 2
    assert {queue().trees().root(one).id for one in released} == {root.id}
    assert [one.id for one in queue().trees().hunts()] == [root.id]
    assert len(queue().running_batches()) == 3

    fake.words[str(queue().batch(beside).candidate)] = ci.GREEN
    for one in released:
        fake.words[str(one.candidate)] = ci.GREEN
    through(fake, lander_pass, now)
    assert [queue().batch(one.id).why for one in released] == [batching.LANDED_WHY] * 2
    # The beside batch, behind the released ones, carries only once they have landed.
    through(fake, lander_pass, now)
    assert {state_of(name) for name in names} == {queue_file.LANDED}
    ended = [one["id"] for one in queue().events if one.get("event") == queue_file.BATCH
             and one.get("state") == queue_file.ENDED and one.get("why") == batching.LANDED_WHY]
    assert queue().batch(beside).n < min(one.n for one in released)
    assert ended[-3:] == [*(one.id for one in released), beside]
