"""A launch for a round's step: `run`, `preview` and `queue add` with `--round`,
`--step` and `--stage` take the step's folder, work, lead and tier model from rounds'
`step_launch`; the refusals; the launch row's `round_step`; the pick passing over an
entry whose harness the tier names no model for; and the tick's pull of round work, its
matching, its removals and its refused pulls told once."""

from __future__ import annotations

import hashlib
import json
import os
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import exit as codes

import launcher_fake_turns as fake_turns
from moxi_launcher import (api, cli, queue, queue_store, rotation, round_pull, round_step,
                           scratch, store, tick)
from test_tick import Launcher, Teller, Usage, write_rotation


class Rounds:
    """rounds' read API at interface 2: `step_launch` answers from `steps`, or raises;
    with `round_dir` set, a round's own step runs there, and `make_step_scratch`
    (interface 8) makes its step's folder beside it."""

    def __init__(self, step_dir) -> None:
        self.step_dir = str(step_dir)
        self.round_dir: str | None = None
        self.models = {"antigravity": "agy-model", "claude": "opus", "codex": "sol"}
        self.default_model: str | None = None
        self.refuse: Exception | None = None
        self.asked: list[tuple] = []
        self.rows: list[dict] = []

    def queue_work(self):
        return [dict(row) for row in self.rows]

    def round_data(self, name):
        return {"name": name, "lead": "the-lead"}

    def make_step_scratch(self, name, step):
        self.asked.append(("make_step_scratch", name, step))
        made = Path(self.step_dir).parent / "step-scratch" / step
        made.mkdir(parents=True, exist_ok=True)
        return {"round": name, "step": step, "state": "open", "why": "made",
                "round_dir": self.round_dir, "scratch": str(made)}

    def step_launch(self, name, step, stage=None):
        self.asked.append((name, step, stage))
        if self.refuse is not None:
            raise self.refuse
        cwd = self.round_dir if stage is None and self.round_dir else self.step_dir
        return {"round": name, "stage": stage, "step": step, "cwd": cwd,
                "branch": "b" if stage else None, "tier": "second",
                "models": dict(self.models), "default_model": self.default_model,
                "role": "builder" if stage else "verifier", "lead": "the-lead",
                "work": "build" if step == "build" else "check"}


class Unmet:
    def __init__(self, reason: str, fix: str) -> None:
        self.reason, self.fix = reason, fix


class Refused(Exception):
    """rounds' own refusal: the unmet conditions, its text a header and two lines each."""

    def __init__(self, *unmet: Unmet) -> None:
        self.unmet = unmet or (Unmet("B9 of p/r is not commissioned",
                                     "moxi rounds next p/r"),)
        lines = ["refused, with nothing written:"]
        for one in self.unmet:
            lines += [f"  - {one.reason}", f"    run: {one.fix}"]
        super().__init__("\n".join(lines))


@pytest.fixture(autouse=True)
def quiet(monkeypatch):
    fake_turns.hide(monkeypatch)
    monkeypatch.setattr(queue, "_comms_installed", lambda comms: False)
    monkeypatch.setattr(tick, "_settings", lambda: {"queue.enabled": True})
    monkeypatch.setattr(tick, "claude_stable_prefix_supported", lambda: True)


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


@pytest.fixture
def brief(tmp_path):
    path = tmp_path / "b.md"
    path.write_text("Build it.\n")
    return path


def run(argv, capsys) -> tuple[int, str, str]:
    code = cli.main(argv)
    seen = capsys.readouterr()
    return code, seen.out, seen.err


# -- run and preview --------------------------------------------------------------------


def test_preview_runs_in_the_worktree_on_the_tiers_model(rounds, worktree, capsys,
                                                         monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    code, out, err = run(["preview", "--round", "p/r", "--stage", "B2", "--step", "build",
                          "--harness", "codex", "--target", "headless", "--brief", "go",
                          "--json"], capsys)
    assert code == codes.OK, err
    shown = json.loads(out)
    assert shown["values"]["model"] == "sol"
    assert shown["values"]["cwd"] == str(worktree)
    assert rounds.asked == [("p/r", "build", "B2")]


def test_a_typed_model_wins_and_run_records_the_steps_mark(rounds, capsys, monkeypatch,
                                                           tmp_path):
    monkeypatch.chdir(tmp_path)
    seen = {}
    monkeypatch.setattr(api, "launch", lambda request, **kw: (
        seen.setdefault("request", request),
        SimpleNamespace(exit_code=codes.OK, line="started", outcome=None))[1])
    code, _, err = run(["run", "--round", "p/r", "--step", "verify-design",
                        "--harness", "claude", "--model", "haiku"], capsys)
    assert code == codes.OK, err
    request = seen["request"]
    assert request.typed["model"] == "haiku"
    assert request.round_step == {"round": "p/r", "stage": None, "step": "verify-design",
                                  "role": "verifier"}


def test_the_launch_row_keeps_round_step_and_a_replay_drops_it():
    request = api.LaunchRequest(round_step={"round": "p/r", "stage": "B1", "step": "build",
                                            "role": "builder"})
    resolved = SimpleNamespace(children=(), sources={})
    values = api._recorded(request, resolved, {"model": "sol"})
    assert values["round_step"] == {"round": "p/r", "stage": "B1", "step": "build",
                                    "role": "builder"}
    assert "round_step" in api._NOT_REPLAYED


@pytest.mark.parametrize("argv, short", [
    (["--cwd", "."], "round-cwd"),
    (["--scratch"], "round-cwd"),
    (["--harness", "grok"], "no-tier-model"),
])
def test_preview_refuses_a_place_and_a_harness_the_tier_lacks(rounds, argv, short, capsys,
                                                               monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    code, out, err = run(["preview", "--round", "p/r", "--stage", "B2", "--step", "build",
                          "--target", "headless", "--brief", "go", *argv], capsys)
    assert code != codes.OK
    assert err.splitlines()[0].endswith(f"[{short}]"), err
    assert out == ""


def test_refusals_without_rounds_or_its_step_or_its_worktree(monkeypatch, rounds, worktree):
    monkeypatch.setattr(round_step, "rounds_api", lambda: None)
    with pytest.raises(round_step.StepRefused) as caught:
        round_step.facts("p/r", "build", "B2")
    assert caught.value.code == "needs-rounds"
    with pytest.raises(round_step.StepRefused) as caught:
        round_step.facts("p/r", None, api=rounds)
    assert caught.value.code == "needs-round-and-step"
    rounds.refuse = Refused()
    with pytest.raises(round_step.StepRefused) as caught:
        round_step.facts("p/r", "build", "B9", api=rounds)
    assert (caught.value.code, caught.value.problem, caught.value.hint) == (
        "round-refused", "B9 of p/r is not commissioned", "moxi rounds next p/r")
    rounds.refuse = Refused(Unmet("the first", "fix one"), Unmet("the second", "fix two"))
    with pytest.raises(round_step.StepRefused) as caught:
        round_step.facts("p/r", "build", "B9", api=rounds)
    assert (caught.value.problem, caught.value.hint) == ("the first", "fix one")
    rounds.refuse = RuntimeError("one line\nand a second")
    with pytest.raises(round_step.StepRefused) as caught:
        round_step.facts("p/r", "build", "B9", api=rounds)
    assert (caught.value.problem, caught.value.hint) == ("one line", "moxi rounds next p/r")
    rounds.refuse = None
    worktree.rmdir()
    with pytest.raises(round_step.StepRefused) as caught:
        round_step.facts("p/r", "build", "B2", api=rounds)
    assert caught.value.code == "no-worktree"


def test_the_cli_tells_rounds_refusal_in_one_line(rounds, capsys, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    rounds.refuse = Refused()
    code, out, err = run(["preview", "--round", "p/r", "--stage", "B9", "--step", "build",
                          "--target", "headless", "--brief", "go"], capsys)
    assert code != codes.OK and out == ""
    first = err.splitlines()[0]
    assert "B9 of p/r is not commissioned" in first and first.endswith("[round-refused]")
    assert "with nothing written" not in err and "  - " not in err


def test_a_tier_written_as_one_model_serves_every_harness(rounds):
    rounds.models, rounds.default_model = {}, "one-model"
    found = round_step.facts("p/r", "build", "B2", api=rounds)
    assert round_step.tier_model(found, "grok") == "one-model"


def test_the_brief_reader_takes_the_first_fixed_line_at_a_lines_start(tmp_path):
    brief = tmp_path / "brief.md"
    first_round = "p/first"
    lookalike_round = "p/lookalike"
    second_round = "p/second"
    brief.write_text(
        '```toml rounds\nstage = "B3"\n```\n\n'
        f"not Brief for round {lookalike_round}, stage B1, role fix; lead x; "
        "round folder /bad.\n"
        f"Brief for round {first_round}, stage B3, role build; lead lead-a; "
        "round folder /rounds/first.\n"
        f"Brief for round {second_round}, stage B4, role fix; lead lead-b; "
        "round folder /rounds/second.\n")
    assert round_step.brief_round(brief.read_text()) == round_step.BriefRound(
        round="p/first", stage="B3", role="build", lead="lead-a",
        round_dir="/rounds/first")

    round_name = "p/r"
    brief.write_text(f"prefix Brief for round {round_name}, stage B3, role build; lead x; "
                     "round folder /rounds/r.\n")
    assert round_step.brief_round(brief.read_text()) is None


# -- queue add --------------------------------------------------------------------------


def add(brief, tmp_path, **flags) -> queue_store.Job:
    said = queue.add(queue.Asked(brief_file=str(brief), caller_cwd=str(tmp_path), **flags))
    conn = store.connect()
    try:
        return queue_store.find(conn, said.data["job"]["job_id"])
    finally:
        conn.close()


def test_queue_add_takes_the_steps_place_work_lead_and_tier(rounds, worktree, brief,
                                                             tmp_path):
    write_rotation(("c1", "claude", 1), ("x1", "codex", 1))
    job = add(brief, tmp_path, round="p/r", stage="B2", step="build",
              harness="claude,codex")
    assert (job.cwd, job.work, job.notify) == (str(worktree), "build", "the-lead")
    assert job.settings["one_per"] == "repo"
    assert job.settings["round_step"] == {"round": "p/r", "stage": "B2", "step": "build",
                                          "role": "builder"}
    assert job.settings["round_tier"]["models"] == {"antigravity": "agy-model",
                                                    "claude": "opus", "codex": "sol"}


def test_a_steps_run_is_led_by_the_steps_lead(rounds, worktree, brief, tmp_path):
    from moxi_launcher import lead

    write_rotation(("c1", "claude", 1))
    job = add(brief, tmp_path, round="p/r", stage="B2", step="build", harness="claude")
    request = tick.launch_request(job, rotation.entry("c1", {"harness": "claude"}), "r1",
                                  first=True)
    assert request.notify == "the-lead"
    resolved = SimpleNamespace(identity="builder", scope=None, values={})
    assert lead.find(request, resolved, env={}, comms=None) == "the-lead"


def test_a_rounds_own_step_holds_its_place_alone_and_typed_values_win(rounds, brief,
                                                                       tmp_path):
    write_rotation(("c1", "claude", 1))
    job = add(brief, tmp_path, round="p/r", step="verify-design", harness="claude")
    assert (job.settings["one_per"], job.work) == (queue.ONE_PER[1], "check")
    typed = add(brief, tmp_path, job_id="t", round="p/r", step="verify-design",
                harness="claude", work="build", notify="someone")
    assert (typed.work, typed.notify) == ("build", "someone")
    again = add(brief, tmp_path, job_id="x", round="p/r", step="verify-design",
                harness="claude", one_per="repo")
    assert again.settings["one_per"] == "repo"


def test_queue_add_refuses_a_cwd_and_a_harness_the_tier_lacks(rounds, brief, tmp_path):
    write_rotation(("c1", "claude", 1), ("g1", "grok", 1))
    with pytest.raises(round_step.StepRefused) as caught:
        add(brief, tmp_path, round="p/r", stage="B2", step="build", cwd=str(tmp_path))
    assert caught.value.code == "round-cwd"
    with pytest.raises(round_step.StepRefused) as caught:
        add(brief, tmp_path, round="p/r", stage="B2", step="build",
            harness="claude,grok,muse")
    assert caught.value.code == "no-tier-model"
    assert "grok" in caught.value.problem and "second" in caught.value.problem
    kept = add(brief, tmp_path, round="p/r", stage="B2", step="build", harness="grok",
               model="grok-4")
    assert kept.settings["model"] == "grok-4"


def test_any_is_checked_against_the_harnesses_in_rotation_at_add(rounds, brief, tmp_path):
    write_rotation(("c1", "claude", 1), ("g1", "grok", 1))
    with pytest.raises(round_step.StepRefused) as caught:
        add(brief, tmp_path, round="p/r", stage="B2", step="build")
    assert caught.value.code == "no-tier-model" and "grok" in caught.value.problem
    write_rotation(("c1", "claude", 1), ("x1", "codex", 1))
    assert add(brief, tmp_path, round="p/r", stage="B2", step="build").harnesses is None


@pytest.mark.parametrize("harness", ["grok,claude", None])
def test_a_harness_the_job_skips_needs_no_tier_model(rounds, brief, tmp_path, harness):
    """Grok takes no add_dir, so the job skips it and the tier's missing model for it
    bears on no run; a harness left without a model is still refused."""
    write_rotation(("g1", "grok", 1), ("c1", "claude", 1))
    flags = {"round": "p/r", "stage": "B2", "step": "build", "harness": harness,
             "add_dir": (str(tmp_path),)}
    job = add(brief, tmp_path, **flags)
    assert job.settings["round_tier"]["models"]["claude"] == "opus"
    rounds.models = {"codex": "sol"}
    with pytest.raises(round_step.StepRefused) as caught:
        add(brief, tmp_path, **flags)
    assert caught.value.code == "no-tier-model" and "claude" in caught.value.problem


def test_an_again_copy_reads_its_step_from_rounds_again(rounds, brief, tmp_path):
    write_rotation(("c1", "claude", 1), ("x1", "codex", 1))
    job = add(brief, tmp_path, job_id="s", round="p/r", stage="B2", step="build",
              harness="claude", notify="someone")
    queue.remove("s")
    moved = tmp_path / "moved"
    moved.mkdir()
    rounds.step_dir = str(moved)
    rounds.asked.clear()
    copy = add(brief, tmp_path, job_id="s2", again="s")
    assert rounds.asked == [("p/r", "build", "B2")]
    assert (copy.cwd, copy.work, copy.notify) == (str(moved), job.work, "someone")
    assert copy.settings["round_step"] == job.settings["round_step"]
    with pytest.raises(round_step.StepRefused) as caught:
        add(brief, tmp_path, job_id="s3", again="s", cwd=str(tmp_path))
    assert caught.value.code == "round-cwd"
    rounds.models = {"claude": "opus"}
    with pytest.raises(round_step.StepRefused) as caught:
        add(brief, tmp_path, job_id="s4", again="s", harness="codex")
    assert caught.value.code == "no-tier-model" and "codex" in caught.value.problem
    assert add(brief, tmp_path, job_id="s5", again="s").settings["round_tier"][
        "models"] == {"claude": "opus"}


# -- the pick ---------------------------------------------------------------------------


def test_the_pick_passes_over_an_entry_the_tier_has_no_model_for(rounds, brief, tmp_path):
    write_rotation(("c1", "claude", 1), ("x1", "codex", 1))
    job = add(brief, tmp_path, round="p/r", stage="B2", step="build",
              harness="claude,codex")
    rounds.models = {"codex": "sol"}
    launcher = Launcher()
    done = tick.tick(room_api=Usage(), teller=None, launch=launcher, rounds_api=rounds)
    assert launcher.harnesses() == ["codex"], done.lines
    request = launcher.requests[0]
    assert request.typed["model"] == "sol"
    assert request.typed["cwd"] == job.cwd
    assert request.round_step["step"] == "build"
    conn = store.connect()
    try:
        kept = queue_store.find(conn, job.job_id)
    finally:
        conn.close()
    assert kept.settings["round_tier"]["models"] == {"codex": "sol"}


def two_steps(rounds, brief, tmp_path, harness: str) -> None:
    """Two jobs of one round step, `j1` and `j2`, each in a folder of its own."""
    for job_id in ("j1", "j2"):
        step_dir = tmp_path / job_id
        step_dir.mkdir()
        rounds.step_dir = str(step_dir)
        add(brief, tmp_path, job_id=job_id, round="p/r", stage="B2", step="build",
            harness=harness)
    rounds.asked.clear()


def test_rounds_is_asked_only_for_a_job_a_lane_could_take(rounds, brief, tmp_path):
    write_rotation(("c1", "claude", 1))
    two_steps(rounds, brief, tmp_path, "claude")
    launcher = Launcher()
    tick.tick(room_api=Usage(), teller=None, launch=launcher, rounds_api=rounds)
    assert launcher.harnesses() == ["claude"]
    assert rounds.asked == [("p/r", "build", "B2")], "once, for the job that started"
    rounds.asked.clear()
    tick.tick(room_api=Usage(), teller=None, launch=launcher, rounds_api=rounds)
    assert launcher.harnesses() == ["claude"] and rounds.asked == []


def test_a_lane_with_a_place_and_no_usage_room_asks_rounds_nothing(
        rounds, brief, tmp_path, monkeypatch):
    write_rotation(("c1", "claude", 1))
    two_steps(rounds, brief, tmp_path, "claude")
    monkeypatch.setattr(tick._Tick, "_room", lambda _self, _item, _job: tick.room.Answer(
        has_room=False, wrap=False, reason="limit", why="the week is used up"))
    launcher = Launcher()
    done = tick.tick(room_api=Usage(), teller=None, launch=launcher, rounds_api=rounds)
    assert launcher.requests == [] and rounds.asked == []
    assert [one["reasons"] for one in done.data["waiting"]] == [
        ["no-room c1: the week is used up"]] * 2


def test_a_launch_that_changes_the_tier_counts_for_the_next_job_of_the_same_tick(
        rounds, brief, tmp_path):
    write_rotation(("c1", "claude", 2), ("x1", "codex", 2))
    two_steps(rounds, brief, tmp_path, "claude,codex")

    class Changing(Launcher):
        def __call__(self, request, *, env=None):
            rounds.models = {"codex": "sol"}
            return super().__call__(request, env=env)

    launcher = Changing()
    done = tick.tick(room_api=Usage(), teller=None, launch=launcher, rounds_api=rounds)
    assert launcher.harnesses() == ["claude", "codex"], done.lines
    assert [one.typed["model"] for one in launcher.requests] == ["opus", "sol"]


def test_a_job_whose_new_tier_refuses_the_only_free_lane_waits(rounds, brief, tmp_path):
    write_rotation(("c1", "claude", 1))
    job = add(brief, tmp_path, job_id="j", round="p/r", stage="B2", step="build",
              harness="claude")
    rounds.models = {"codex": "sol"}
    launcher = Launcher()
    done = tick.tick(room_api=Usage(), teller=None, launch=launcher, rounds_api=rounds)
    assert launcher.requests == []
    assert done.data["waiting"] == [{"job": job.job_id, "reasons": ["no-tier-model c1"]}]


def test_a_kept_model_the_launch_cant_resolve_doesnt_hold_the_job_for_good(
        rounds, brief, tmp_path, monkeypatch):
    write_rotation(("c1", "claude", 1))
    add(brief, tmp_path, job_id="j", round="p/r", stage="B2", step="build",
        harness="claude")
    real = tick.presets.resolve

    def resolve(request, **kw):
        if request.typed.get("model") == "opus":
            raise ValueError("opus is gone")
        return real(request, **kw)

    monkeypatch.setattr(tick.presets, "resolve", resolve)
    rounds.models = {"claude": "sonnet"}
    launcher = Launcher()
    done = tick.tick(room_api=Usage(), teller=None, launch=launcher, rounds_api=rounds)
    assert [one.typed["model"] for one in launcher.requests] == ["sonnet"], done.lines


def test_a_tier_that_comes_to_name_a_model_lets_the_job_start(rounds, brief, tmp_path):
    write_rotation(("c1", "claude", 1))
    add(brief, tmp_path, job_id="j", round="p/r", stage="B2", step="build",
        harness="claude")
    rounds.models = {}
    launcher = Launcher()
    tick.tick(room_api=Usage(), teller=None, launch=launcher, rounds_api=rounds)
    assert launcher.requests == []
    rounds.models = {"claude": "opus"}
    tick.tick(room_api=Usage(), teller=None, launch=launcher, rounds_api=rounds)
    assert launcher.harnesses() == ["claude"]


def test_a_rounds_own_step_on_antigravity_reaches_its_step_scratch_dir(
        rounds, brief, tmp_path, monkeypatch):
    round_dir = tmp_path / "round"
    round_dir.mkdir()
    rounds.round_dir = str(round_dir)
    monkeypatch.setattr(round_step, "step_scratch_api", lambda: rounds)
    write_rotation(("agy", "antigravity", 1))
    rotation.save("agy", {"target": "slot"})
    job = add(brief, tmp_path, job_id="j", round="p/r", step="verify-design",
              harness="antigravity")
    assert job.cwd == str(round_dir)

    class ComposingLauncher(Launcher):
        def __init__(self):
            super().__init__()
            self.composition = None

        def __call__(self, request, *, env=None):
            self.composition = api.preview(request, env=env)
            self.argv = list(self.composition.argv)
            return super().__call__(request, env=env)

    launcher = ComposingLauncher()
    done = tick.tick(room_api=Usage(), teller=None, launch=launcher, rounds_api=rounds)
    assert launcher.harnesses() == ["antigravity"], done.lines
    assert ("make_step_scratch", "p/r", "verify-design") in rounds.asked
    step_dir = tmp_path / "step-scratch" / "verify-design"
    conn = store.connect()
    try:
        kept = queue_store.find(conn, "j")
    finally:
        conn.close()
    handoff_dir = tick.handoff_path(kept, kept.runs[0]).parent
    argv = launcher.composition.argv
    added = [argv[at + 1] for at, word in enumerate(argv) if word == "--add-dir"]
    own = scratch.place_of("x", scratch.JobOwner(kept.seq, kept.job_id, kept.created_at))
    assert added == [str(handoff_dir), str(step_dir), str(own)]
    assert launcher.composition.values["reach"]["dirs"] == [str(handoff_dir),
                                                           str(step_dir)]


def test_a_job_no_entry_can_carry_waits_with_each_no_tier_model(rounds, brief, tmp_path):
    write_rotation(("c1", "claude", 1), ("x1", "codex", 1))
    job = add(brief, tmp_path, round="p/r", stage="B2", step="build",
              harness="claude,codex")
    rounds.models = {}
    launcher = Launcher()
    tick.tick(room_api=Usage(), teller=None, launch=launcher, rounds_api=rounds)
    assert launcher.requests == []
    conn = store.connect()
    try:
        events = queue_store.events(conn, queue_store.find(conn, job.job_id).seq)
    finally:
        conn.close()
    waits = [e.detail["reason"] for e in events if e.kind == "waits"]
    assert waits == ["no-tier-model c1; no-tier-model x1"]
    assert tick._stall_words("no-tier-model c1") == "c1: no-tier-model"


# -- the pull ---------------------------------------------------------------------------


def row_for(brief, *, stage="B2", step="build", harness=None) -> dict:
    data = brief.read_bytes()
    return {"round": "p/r", "stage": stage, "step": step, "role": "builder",
            "brief": str(brief), "brief_sha256": hashlib.sha256(data).hexdigest(),
            "harness": harness}


def pulled_jobs() -> list[queue_store.Job]:
    conn = store.connect()
    try:
        return [j for j in queue_store.jobs(conn) if j.settings.get(queue.PULLED)]
    finally:
        conn.close()


def step_events(kind: str) -> list[queue_store.QueueEvent]:
    conn = store.connect()
    try:
        return [e for e in reversed(queue_store.events_log(conn)) if e.kind == kind]
    finally:
        conn.close()


def pull_tick(rounds, teller=None) -> tick.Ticked:
    return tick.tick(room_api=Usage(), teller=teller, launch=Launcher(), rounds_api=rounds)


@pytest.fixture
def off(monkeypatch):
    monkeypatch.setattr(tick, "_settings", lambda: {"queue.enabled": False})


def test_the_pull_queues_a_ready_step_once_and_its_added_event_keeps_the_key(
        rounds, worktree, brief, off):
    write_rotation(("c1", "claude", 1))
    rounds.rows = [row_for(brief, harness="claude")]
    for _ in range(3):
        pull_tick(rounds)
    [job] = pulled_jobs()
    key = round_pull.step_key(rounds.rows[0])
    assert tuple(job.settings[queue.PULLED]) == key
    assert (job.job_id, job.cwd, job.notify, job.work) == (
        "r-B2-build-1", str(worktree), "the-lead", "build")
    assert job.harnesses == ["claude"]
    [added] = [e for e in step_events("added") if e.job_seq == job.seq]
    assert added.step_key == key


def test_a_step_leaving_the_list_removes_its_unlaunched_job_and_queues_again_on_return(
        rounds, brief, off):
    write_rotation(("c1", "claude", 1))
    rounds.rows = [row_for(brief)]
    pull_tick(rounds)
    rounds.rows = []
    done = pull_tick(rounds)
    [gone] = pulled_jobs()
    assert (gone.state, gone.reason) == ("removed", round_pull.PULL_REMOVED), done.lines
    rounds.rows = [row_for(brief)]
    pull_tick(rounds)
    assert [j.state for j in pulled_jobs()] == ["removed", "waiting"]
    brief.write_text("Build it again.\n")
    rounds.rows = [row_for(brief)]
    pull_tick(rounds)
    assert [j.state for j in pulled_jobs()] == ["removed", "removed", "waiting"]


def test_a_launched_job_is_neither_removed_nor_queued_again(rounds, brief):
    write_rotation(("c1", "claude", 1))
    rounds.rows = [row_for(brief, harness="claude")]
    pull_tick(rounds)
    [job] = pulled_jobs()
    assert job.state == "running"
    rounds.rows = []
    pull_tick(rounds)
    assert [j.state for j in pulled_jobs()] == ["running"]


def test_a_refused_pull_queues_nothing_and_is_told_once_until_its_cause_changes(
        rounds, brief, tmp_path, off):
    write_rotation(("c1", "claude", 1))
    teller = Teller()
    rounds.rows = [row_for(brief, harness="grok")]
    rounds.models = {"claude": "opus"}
    for _ in range(3):
        pull_tick(rounds, teller)
    assert pulled_jobs() == []
    [refused] = step_events("pull-refused")
    assert (refused.job_seq, refused.detail["code"]) == (None, "no-tier-model")
    assert refused.step_key == round_pull.step_key(rounds.rows[0])
    told = [text for _, to, text in teller.sent if to == ["the-lead"]]
    assert len(told) == 1 and told[0].startswith("queue: p/r build B2 not queued "
                                                 "(no-tier-model): ")
    assert told[0].endswith(". It stays queued in rounds.")
    rounds.rows = [row_for(brief, harness="nope")]
    pull_tick(rounds, teller)
    pull_tick(rounds, teller)
    codes_seen = [e.detail["code"] for e in step_events("pull-refused")]
    assert len(codes_seen) == 2 and codes_seen[0] != codes_seen[1], codes_seen
    brief.write_text("A new brief.\n")
    rounds.rows = [row_for(brief, harness="nope")]
    pull_tick(rounds, teller)
    assert len(step_events("pull-refused")) == 3
    assert len([t for _, to, t in teller.sent if to == ["the-lead"]]) == 3
    rounds.rows = [row_for(brief, harness="claude")]
    pull_tick(rounds, teller)
    assert [j.state for j in pulled_jobs()] == ["waiting"]


def test_a_pull_rounds_refuses_is_told_in_one_line(rounds, brief, off):
    write_rotation(("c1", "claude", 1))
    teller = Teller()
    rounds.refuse = Refused()
    rounds.rows = [row_for(brief, stage="B9", harness="claude")]
    pull_tick(rounds, teller)
    [refused] = step_events("pull-refused")
    assert refused.detail["words"] == "B9 of p/r is not commissioned"
    [told] = [text for _, to, text in teller.sent if to == ["the-lead"]]
    assert "\n" not in told and "with nothing written" not in told
    assert told == ("queue: p/r build B9 not queued (round-refused): B9 of p/r is not "
                    "commissioned. It stays queued in rounds.")


def test_a_brief_changed_after_its_mark_is_refused(rounds, brief, off):
    write_rotation(("c1", "claude", 1))
    row = row_for(brief)
    brief.write_text("Edited in place.\n")
    rounds.rows = [row]
    pull_tick(rounds)
    assert pulled_jobs() == []
    [refused] = step_events("pull-refused")
    assert refused.detail["code"] == round_pull.BRIEF_CHANGED


def test_a_refused_notice_is_logged_and_the_step_not_told_again_for_its_code(
        rounds, brief, off):
    write_rotation(("c1", "claude", 1))
    teller = Teller()
    teller.refuse = {"the-lead"}
    rounds.rows = [row_for(brief, harness="grok")]
    for _ in range(3):
        pull_tick(rounds, teller)
    [refused] = step_events("notice-refused")
    [pulled] = step_events("pull-refused")
    [notice] = [e for e in step_events("notice") if e.detail.get("event") == pulled.id]
    assert refused.detail["event"] == notice.id and refused.step_key is None
    assert len(teller.calls) == 1


def test_without_rounds_or_its_list_the_pull_adds_and_removes_nothing(rounds, brief, off):
    write_rotation(("c1", "claude", 1))
    rounds.rows = [row_for(brief)]
    pull_tick(rounds)
    pull_tick(None)

    class Broken(type(rounds)):
        def queue_work(self):
            raise OSError("unreadable")

    done = pull_tick(Broken(rounds.step_dir))
    assert [j.state for j in pulled_jobs()] == ["waiting"]
    assert any("can't be read" in line for line in done.lines)


TIP_A = "a" * 40
TIP_B = "b" * 40


def land_row(tip: str | None = TIP_A, command=("moxi", "rounds", "finish", "p/r", "B2"),
             ) -> dict:
    """A `finish` marked with no brief: the landing command and the build's tip."""
    return {"round": "p/r", "stage": "B2", "step": "finish", "role": None, "brief": None,
            "brief_sha256": None, "harness": None,
            "command": list(command) if command is not None else [], "tip": tip}


def set_job(job: queue_store.Job, **changes) -> None:
    conn = store.connect()
    try:
        assert queue_store.update(conn, job.seq, **changes) is not None
    finally:
        conn.close()


def fix_brief(tmp_path, name: str, round_name: str = "p/r") -> Path:
    """A fix brief with rounds' fixed line."""
    path = tmp_path / f"{name}.md"
    path.write_text(f"Brief for round {round_name}, stage B2, role fix; lead the-lead; "
                    f"round folder {tmp_path / 'round'}.\n\nFix {name}.\n")
    return path


def test_a_command_row_is_a_command_job_with_its_step_key_tip_worktree_and_lead(
        rounds, worktree, off):
    rounds.rows = [land_row()]
    for _ in range(2):
        pull_tick(rounds)
    [job] = pulled_jobs()
    key = ("p/r", "B2", "finish", None, TIP_A)
    assert round_pull.step_key(rounds.rows[0]) == key
    assert tuple(job.settings[queue.PULLED]) == key
    assert job.is_command and job.command == ["moxi", "rounds", "finish", "p/r", "B2"]
    assert (job.cwd, job.notify, job.brief) == (str(worktree), "the-lead", "")
    mark = job.settings[round_step.ROUND_STEP]
    assert (mark["round"], mark["stage"], mark["step"]) == ("p/r", "B2", "finish")
    [added] = [e for e in step_events("added") if e.job_seq == job.seq]
    assert added.step_key == key


def test_a_brief_rows_key_keeps_its_four_parts(brief):
    assert len(round_pull.step_key(row_for(brief))) == 4


def test_a_new_tip_replaces_the_waiting_landing(rounds, off):
    rounds.rows = [land_row(TIP_A)]
    pull_tick(rounds)
    rounds.rows = [land_row(TIP_B)]
    pull_tick(rounds)
    assert [(j.state, j.settings[queue.PULLED][4]) for j in pulled_jobs()] == [
        ("removed", TIP_A), ("waiting", TIP_B)]


@pytest.mark.parametrize("row", [land_row(None), land_row(command=None)],
                         ids=["no-tip", "no-command"])
def test_a_command_row_with_no_tip_or_command_adds_and_removes_nothing(rounds, off, row):
    pull_tick(rounds)
    rounds.rows = [land_row(TIP_A)]
    pull_tick(rounds)
    rounds.rows = [row]
    pull_tick(rounds)
    assert [(j.state, j.settings[queue.PULLED][4]) for j in pulled_jobs()] == [
        ("waiting", TIP_A)]


def test_no_second_job_of_a_step_while_one_runs_even_at_a_new_tip(rounds, off):
    rounds.rows = [land_row(TIP_A)]
    pull_tick(rounds)
    [job] = pulled_jobs()
    set_job(job, state="running", runs=[{"n": 1, "request_id": "rq-1"}])
    rounds.rows = [land_row(TIP_B)]
    # The pull alone: a tick would settle the run, which has no launch.
    conn = store.connect()
    try:
        round_pull.pull(conn, rounds)
    finally:
        conn.close()
    assert [j.state for j in pulled_jobs()] == ["running"]


def test_a_command_job_with_a_round_step_stays_refused_for_a_person(tmp_path, capsys):
    assert cli.main(["queue", "add", "--command", "--round", "p/r", "--stage", "B2",
                     "--step", "finish", "--cwd", str(tmp_path), "--", "true"]) != codes.OK
    assert "--round" in capsys.readouterr().err


def test_a_re_queued_job_whose_row_left_the_list_stays(rounds, brief, off):
    """A build that committed reads done: its row is gone while its re-queued job still
    has work."""
    write_rotation(("c1", "claude", 1))
    rounds.rows = [row_for(brief)]
    pull_tick(rounds)
    [job] = pulled_jobs()
    set_job(job, runs=[{"n": 1, "request_id": "rq-1"}])
    rounds.rows = []
    pull_tick(rounds)
    assert [j.state for j in pulled_jobs()] == ["waiting"]


def test_a_re_queued_job_goes_once_another_row_of_its_step_is_listed(rounds, brief, off):
    write_rotation(("c1", "claude", 1))
    rounds.rows = [row_for(brief)]
    pull_tick(rounds)
    [job] = pulled_jobs()
    set_job(job, runs=[{"n": 1, "request_id": "rq-1"}])
    brief.write_text("Build it again.\n")
    rounds.rows = [row_for(brief)]
    done = pull_tick(rounds)
    gone, new = pulled_jobs()
    assert (gone.state, gone.reason, new.state) == (
        "removed", round_pull.PULL_REMOVED, "waiting"), done.lines
    # The removal is a round job's end, after its run: the next tick hands it to rounds.
    assert gone.settings[queue_store.DRIVE_OWED]["state"] == "removed"
    assert gone.settings[queue_store.DRIVE_OWED]["run"] == 2


def test_a_held_job_with_runs_and_a_persons_job_are_left_alone(rounds, brief, tmp_path,
                                                              off):
    write_rotation(("c1", "claude", 1))
    rounds.rows = [row_for(brief)]
    pull_tick(rounds)
    [job] = pulled_jobs()
    set_job(job, state="held", runs=[{"n": 1, "request_id": "rq-1"}])
    own = tmp_path / "own.md"
    own.write_text("Mine.\n")
    queue.add(queue.Asked(brief_file=str(own), caller_cwd=str(tmp_path), job_id="mine",
                          round="p/r", stage="B2", step="build", harness="claude"))
    brief.write_text("Build it again.\n")
    rounds.rows = [row_for(brief)]
    pull_tick(rounds)
    conn = store.connect()
    try:
        states = {j.job_id: j.state for j in queue_store.jobs(conn)}
    finally:
        conn.close()
    assert states["mine"] == "waiting" and states[job.job_id] == "held"


def test_a_replaced_fix_job_goes_before_the_new_one_is_added(rounds, tmp_path, off):
    write_rotation(("c1", "claude", 1))
    first = fix_brief(tmp_path, "one")
    rounds.rows = [row_for(first, step="fix")]
    pull_tick(rounds)
    rounds.rows = [row_for(fix_brief(tmp_path, "two"), step="fix")]
    done = pull_tick(rounds)
    assert [j.state for j in pulled_jobs()] == ["removed", "waiting"], done.lines
    assert step_events("pull-refused") == []


SEND = ("moxi", "rounds", "build", "p/r", "B2", "--cloud", "--wait")


def cloud_row(brief, command=SEND) -> dict:
    """A `build` whose placing stands in the cloud: its brief, and the command that sends
    it."""
    return {**row_for(brief), "place": round_pull.CLOUD,
            "command": list(command) if command is not None else []}


def agent_jobs() -> list[queue_store.Job]:
    return [j for j in pulled_jobs() if not j.is_command]


def test_a_build_placed_in_the_cloud_is_one_command_job_with_its_step_and_no_agent_job(
        rounds, worktree, brief, off):
    write_rotation(("c1", "claude", 1))
    rounds.rows = [cloud_row(brief)]
    for _ in range(3):
        pull_tick(rounds)
    [job] = pulled_jobs()
    key = (*round_pull.step_key(row_for(brief)), round_pull.CLOUD)
    assert round_pull.step_key(rounds.rows[0]) == key
    assert tuple(job.settings[queue.PULLED]) == key
    assert job.is_command and job.command == list(SEND)
    assert (job.job_id, job.cwd, job.notify, job.brief) == (
        "r-B2-build-1", str(worktree), "the-lead", "")
    mark = job.settings[round_step.ROUND_STEP]
    assert (mark["round"], mark["stage"], mark["step"]) == ("p/r", "B2", "build")
    assert agent_jobs() == []
    [added] = [e for e in step_events("added") if e.job_seq == job.seq]
    assert added.step_key == key


def test_a_build_placed_here_or_by_an_older_rounds_is_an_agents_job_as_today(
        rounds, worktree, brief, off):
    """rounds gives a build placed here, or one of a rounds that places nothing, the row
    it gave before placings: no `place` and no `command`."""
    write_rotation(("c1", "claude", 1))
    rounds.rows = [row_for(brief, harness="claude")]
    pull_tick(rounds)
    [job] = pulled_jobs()
    assert not job.is_command and len(job.settings[queue.PULLED]) == 4
    assert (job.cwd, job.notify, job.work, job.harnesses) == (
        str(worktree), "the-lead", "build", ["claude"])


def test_a_mark_taken_off_takes_the_waiting_command_out(rounds, brief, off):
    rounds.rows = [cloud_row(brief)]
    pull_tick(rounds)
    rounds.rows = []
    done = pull_tick(rounds)
    [gone] = pulled_jobs()
    assert (gone.state, gone.reason) == ("removed", round_pull.PULL_REMOVED), done.lines


def test_a_placing_that_goes_back_takes_the_waiting_job_out_for_the_other(rounds, brief,
                                                                         off):
    write_rotation(("c1", "claude", 1))
    rounds.rows = [cloud_row(brief)]
    pull_tick(rounds)
    rounds.rows = [row_for(brief)]
    pull_tick(rounds)
    assert [(j.is_command, j.state) for j in pulled_jobs()] == [
        (True, "removed"), (False, "waiting")]
    rounds.rows = [cloud_row(brief)]
    pull_tick(rounds)
    assert [(j.is_command, j.state) for j in pulled_jobs()] == [
        (True, "removed"), (False, "removed"), (True, "waiting")]
    assert step_events("pull-refused") == []


def test_a_cloud_build_that_runs_is_left_alone_when_its_placing_goes_back(rounds, brief,
                                                                         off):
    rounds.rows = [cloud_row(brief)]
    pull_tick(rounds)
    [job] = pulled_jobs()
    set_job(job, state="running", runs=[{"n": 1, "request_id": "rq-1"}])
    rounds.rows = [row_for(brief)]
    # The pull alone: a tick would settle the run, which has no launch.
    conn = store.connect()
    try:
        round_pull.pull(conn, rounds)
    finally:
        conn.close()
    assert [(j.is_command, j.state) for j in pulled_jobs()] == [(True, "running")]


def test_a_cloud_row_with_an_empty_command_adds_and_removes_nothing(rounds, brief, off):
    rounds.rows = [cloud_row(brief)]
    pull_tick(rounds)
    rounds.rows = [cloud_row(brief, command=None)]
    pull_tick(rounds)
    assert [(j.is_command, j.state) for j in pulled_jobs()] == [(True, "waiting")]


def test_a_waiting_cloud_build_leaves_the_command_count_for_the_next_job(rounds, brief,
                                                                        off):
    """The send's command asks to leave the count at its first wait; once out, the place
    it took in the count is free for another command."""
    from moxi import proc

    from moxi_launcher import counting

    rounds.rows = [cloud_row(brief)]
    pull_tick(rounds)
    [job] = pulled_jobs()
    me = proc.identity(os.getpid())
    assert me is not None
    request_id = str(uuid.uuid4())
    caps = {"queue.enabled": True, "queue.commands_max": 1, "queue.run_waits_max": 1}
    conn = store.connect()
    try:
        store.insert(conn, request_id=request_id, by="test", harness="command",
                     target="headless", cwd=job.cwd, values={}, argv=list(SEND), env={},
                     posture="")
        store.set_facts(conn, request_id, pid=me.pid, pid_started=me.started)
        queue_store.update(conn, job.seq, state="running", request_id=request_id,
                           entry="command", runs=[{"n": 1, "request_id": request_id,
                                                   "entry": "command",
                                                   "harness": "command"}])
        assert counting.counts(conn, counting.caps(caps)).full
        answer = counting.leave_count(request_id, pid=me.pid, created=me.started,
                                      waits_on="its cloud session", settings=caps)
        assert answer.outcome == counting.OUT, answer.words
        found = counting.counts(conn, counting.caps(caps))
    finally:
        conn.close()
    assert (found.in_count, found.out, found.full) == (0, 1, False)
