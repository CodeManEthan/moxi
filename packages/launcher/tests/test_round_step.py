"""A launch for a round's step: `run`, `preview` and `queue add` with `--round`,
`--step` and `--stage` take the step's folder, work, lead and tier model from rounds'
`step_launch`; the refusals; the launch row's `round_step`; and the pick passing over an
entry whose harness the tier names no model for."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from moxi import exit as codes

import launcher_fake_turns as fake_turns
from moxi_launcher import api, cli, queue, queue_store, round_step, store, tick
from test_tick import Launcher, Usage, write_rotation


class Rounds:
    """rounds' read API at interface 2: `step_launch` answers from `steps`, or raises."""

    def __init__(self, step_dir) -> None:
        self.step_dir = str(step_dir)
        self.models = {"claude": "opus", "codex": "sol"}
        self.default_model: str | None = None
        self.refuse: Exception | None = None
        self.asked: list[tuple] = []

    def step_launch(self, name, step, stage=None):
        self.asked.append((name, step, stage))
        if self.refuse is not None:
            raise self.refuse
        return {"round": name, "stage": stage, "step": step, "cwd": self.step_dir,
                "branch": "b" if stage else None, "tier": "second",
                "models": dict(self.models), "default_model": self.default_model,
                "role": "builder" if stage else "verifier", "lead": "the-lead",
                "work": "build" if step == "build" else "check"}


class Refused(Exception):
    reason = "B9 of p/r is not commissioned"
    fix = "moxi rounds next p/r"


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
    assert (caught.value.code, caught.value.problem) == (
        "round-refused", "B9 of p/r is not commissioned")
    rounds.refuse = None
    worktree.rmdir()
    with pytest.raises(round_step.StepRefused) as caught:
        round_step.facts("p/r", "build", "B2", api=rounds)
    assert caught.value.code == "no-worktree"


def test_a_tier_written_as_one_model_serves_every_harness(rounds):
    rounds.models, rounds.default_model = {}, "one-model"
    found = round_step.facts("p/r", "build", "B2", api=rounds)
    assert round_step.tier_model(found, "grok") == "one-model"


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
    assert job.settings["round_tier"]["models"] == {"claude": "opus", "codex": "sol"}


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
