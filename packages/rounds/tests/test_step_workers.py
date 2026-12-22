"""`mark ROUND [B<n>] --step STEP (--worker NAME|none | --queued --brief FILE
[--harness H[,H...]])`: one worker record per step, later write wins, shown in `show`
and the round note."""

from __future__ import annotations

import hashlib
import json

import pytest

from moxi_rounds import (builds, commissioning, dropping, log, marking, on_hold,
                         opening, rendering, showing, sizing, step_workers)
from moxi_rounds import state as states
from moxi_rounds.cli import main
from moxi_rounds.errors import BadArgument, BadBlock, Refused

ROUND = "proj-a/a-round"
PTR = "comms:1234567"
SLICES = [{"id": "1a", "what": "core work", "minutes": 30},
          {"id": "1b", "what": "oversized", "minutes": 60}]


@pytest.fixture
def round_env(git_repo, tmp_path, capsys):
    """`proj-a` rooted at the test's git repo with a `full`-like round holding B1 (with
    slices, commissioned to `coder`) and B2 (not commissioned). Returns the round's
    folder."""
    from moxi import cli

    assert cli.main(["projects", "add", "proj-a", "--root", str(git_repo.root)]) == 0
    assert cli.main(["projects", "set", "proj-a", "--notes-root",
                     str(tmp_path / "notes")]) == 0
    opening.open_round(ROUND, description="a placeholder round", by="planner",
                       flow="fix")
    round_dir = tmp_path / "notes" / "rounds" / "a-round"
    log.append(log.round_log(round_dir), "stage.declared",
               {"id": "B1", "repo": "proj-a", "branch": "work", "after": [],
                "slices": SLICES}, by="planner")
    log.append(log.round_log(round_dir), "stage.declared",
               {"id": "B2", "repo": "proj-a", "branch": "more", "after": []},
               by="planner")
    commissioning.commission(ROUND, "B1", builder="coder", by="planner")
    capsys.readouterr()
    return round_dir


@pytest.fixture
def full_round(git_repo, tmp_path, capsys):
    """A `full`-flow round (has `design` and `verify-design`) with no builds yet."""
    from moxi import cli

    assert cli.main(["projects", "add", "proj-a", "--root", str(git_repo.root)]) == 0
    assert cli.main(["projects", "set", "proj-a", "--notes-root",
                     str(tmp_path / "notes")]) == 0
    opening.open_round(ROUND, description="a full round", by="planner", flow="full")
    round_dir = tmp_path / "notes" / "rounds" / "a-round"
    capsys.readouterr()
    return round_dir


def write_brief(round_dir, *keys, name="brief.md"):
    path = round_dir / name
    block = ("\n```toml rounds\n" + "\n".join(keys) + "\n```\n") if keys else ""
    path.write_text(f"# Brief\n\nWork instructions.{block}\n", encoding="utf-8")
    return path


def events(round_dir, kind=None):
    all_events = log.read(log.round_log(round_dir))
    return all_events if kind is None else [e for e in all_events if e["type"] == kind]


def show_json(capsys):
    assert main(["show", ROUND, "--json"]) == 0
    return json.loads(capsys.readouterr().out)


def show_text(capsys):
    assert main(["show", ROUND]) == 0
    return capsys.readouterr().out


# -- build step: builder field vs queued flag -------------------------------------------

def test_build_step_queued_sets_flag_empties_builder_sizes_brief_and_keeps_harness_raw(
        round_env, capsys):
    brief = write_brief(round_env, 'stage = "B1"', 'slice = "1a"', name="b1-1a.md")
    digest = hashlib.sha256(brief.read_bytes()).hexdigest()

    assert main(["mark", ROUND, "B1", "--step", "build", "--queued", "--brief",
                 str(brief), "--harness", "claude,codex", "--as", "lead-a"]) == 0
    out = capsys.readouterr().out
    assert "step build: queued" in out and "harness: claude,codex" in out

    # Brief was sized and recorded alongside the worker event.
    [sized] = events(round_env, sizing.SIZED)
    assert (sized["stage"], sized["slice"], sized["sha256"]) == ("B1", "1a", digest)
    [marked] = events(round_env, step_workers.EVENT)
    assert {k: marked[k] for k in ("step", "stage", "role", "worker", "queued", "brief",
                                   "brief_sha256", "harness")} == {
        "step": "build", "stage": "B1", "role": "builder", "worker": None,
        "queued": True, "brief": "b1-1a.md", "brief_sha256": digest,
        "harness": "claude,codex"}

    # Shown in show --json, show text, and round-note.md.
    shown = show_json(capsys)
    build = shown["builds"][0]
    assert build["builder"] is None and build["queued"] is True
    assert (build["brief"], build["brief_sha256"], build["harness"]) == (
        "b1-1a.md", digest, "claude,codex")
    assert shown["step_workers"] == []

    text = show_text(capsys)
    assert "B1: proj-a on work" in text and ", queued;" in text
    assert "queued: brief b1-1a.md, harness claude,codex" in text

    note = (round_env / rendering.NOTE_FILE).read_text(encoding="utf-8")
    assert ", queued;" in note
    assert "- queued: brief b1-1a.md, harness claude,codex" in note


def test_build_step_later_worker_replaces_queued_and_drops_brief_and_harness(
        round_env, capsys):
    brief = write_brief(round_env, 'stage = "B1"', 'slice = "1a"', name="b1-1a.md")
    assert main(["mark", ROUND, "B1", "--step", "build", "--queued", "--brief",
                 str(brief), "--harness", "codex"]) == 0
    assert main(["mark", ROUND, "B1", "--step", "build", "--worker", "alice"]) == 0
    capsys.readouterr()

    build = show_json(capsys)["builds"][0]
    assert build["builder"] == "alice" and build["queued"] is False
    assert "brief" not in build and "harness" not in build

    text = show_text(capsys)
    assert "builder alice;" in text and "queued:" not in text
    note = (round_env / rendering.NOTE_FILE).read_text(encoding="utf-8")
    assert "builder alice;" in note and "queued:" not in note


def test_a_person_can_mark_a_held_build_queued(round_env):
    brief = write_brief(round_env, 'stage = "B1"', 'slice = "1a"', name="b1-1a.md")
    marking.set_hold(ROUND, "B1", held=True, record=PTR, by="lead-a")

    marked = step_workers.mark(
        ROUND, "build", stage="B1", queued=True, brief=brief, by="lead-a")

    assert marked.queued is True
    assert on_hold.of(states.fold(events(round_env)), states.State(), "B1") is not None


def test_worker_named_queued_is_a_worker_name_not_the_queue_flag(round_env, capsys):
    assert main(["mark", ROUND, "B1", "--step", "build", "--worker", "queued"]) == 0
    capsys.readouterr()

    build = show_json(capsys)["builds"][0]
    assert build["builder"] == "queued" and build["queued"] is False


def test_worker_none_on_build_step_is_refused_needs_builder(round_env, capsys):
    before = events(round_env)
    with pytest.raises(Refused) as caught:
        step_workers.mark(ROUND, "build", stage="B1", worker="none", by="lead-a")

    assert step_workers.NEEDS_BUILDER in str(caught.value)
    assert events(round_env) == before


def test_re_commissioning_after_drop_resets_build_and_stage_step_workers(
        round_env, capsys):
    brief = write_brief(round_env, 'stage = "B1"', 'slice = "1a"', name="b1-1a.md")
    vb = write_brief(round_env, 'stage = "B1"', 'verify = "build"', name="vb.md")
    step_workers.mark(ROUND, "build", stage="B1", queued=True, brief=brief, by="lead-a")
    step_workers.mark(ROUND, "verify-build", stage="B1", queued=True, brief=vb,
                      by="lead-a")

    dropping.drop_build(ROUND, "B1", by="lead", record="comms:1234567", run_by="lead-a")
    commissioning.commission(ROUND, "B1", builder="bob", by="lead-a", existing=True)
    capsys.readouterr()

    shown = show_json(capsys)
    # New build has commission's builder and is not queued; stage step worker cleared.
    latest = shown["builds"][-1]
    assert latest["builder"] == "bob" and latest["queued"] is False
    assert shown["step_workers"] == []


# -- non-build steps: stage steps and round steps ---------------------------------------

def test_non_build_stage_step_worker_and_queued_and_withdraw(round_env, capsys):
    vb = write_brief(round_env, 'stage = "B1"', 'verify = "build"', name="vb.md")
    digest = hashlib.sha256(vb.read_bytes()).hexdigest()

    assert main(["mark", ROUND, "B1", "--step", "verify-build", "--worker",
                 "checker-1"]) == 0
    capsys.readouterr()
    shown = show_json(capsys)
    assert len(shown["step_workers"]) == 1
    assert shown["step_workers"][0]["step"] == "verify-build"
    assert shown["step_workers"][0]["stage"] == "B1"
    assert shown["step_workers"][0]["role"] == "checker"
    assert shown["step_workers"][0]["worker"] == "checker-1"
    assert shown["step_workers"][0]["queued"] is False
    assert "step worker B1 verify-build: checker-1" in show_text(capsys)
    note = (round_env / rendering.NOTE_FILE).read_text(encoding="utf-8")
    assert "- step worker B1 verify-build: checker-1" in note

    # Replace with --queued.
    assert main(["mark", ROUND, "B1", "--step", "verify-build", "--queued", "--brief",
                 str(vb), "--harness", "grok,claude"]) == 0
    capsys.readouterr()
    [record] = show_json(capsys)["step_workers"]
    assert (record["worker"], record["queued"], record["brief"], record["brief_sha256"],
            record["harness"]) == (None, True, "vb.md", digest, "grok,claude")
    assert ("step worker B1 verify-build: queued, brief vb.md, harness grok,claude"
            in show_text(capsys))

    # Withdraw with --worker none.
    assert main(["mark", ROUND, "B1", "--step", "verify-build", "--worker", "none"]) == 0
    capsys.readouterr()
    assert show_json(capsys)["step_workers"] == []
    assert "step worker B1 verify-build" not in show_text(capsys)


def test_round_own_step_worker_and_queued_without_stage(full_round, capsys):
    vd = write_brief(full_round, name="vd.md")
    digest = hashlib.sha256(vd.read_bytes()).hexdigest()

    assert main(["mark", ROUND, "--step", "verify-design", "--queued", "--brief",
                 str(vd), "--harness", "claude"]) == 0
    capsys.readouterr()

    [record] = show_json(capsys)["step_workers"]
    assert {k: record[k] for k in ("step", "stage", "role", "worker", "queued", "brief",
                                   "brief_sha256", "harness")} == {
        "step": "verify-design", "stage": None, "role": "checker", "worker": None,
        "queued": True, "brief": "vd.md", "brief_sha256": digest, "harness": "claude"}
    assert "step worker verify-design: queued, brief vd.md, harness claude" in show_text(
        capsys)
    note = (full_round / rendering.NOTE_FILE).read_text(encoding="utf-8")
    assert "- step worker verify-design: queued, brief vd.md, harness claude" in note

    # Later --worker replaces it and drops brief/harness.
    assert main(["mark", ROUND, "--step", "verify-design", "--worker", "reviewer"]) == 0
    capsys.readouterr()
    [record] = show_json(capsys)["step_workers"]
    assert record["worker"] == "reviewer" and record["queued"] is False
    assert "brief" not in record and "harness" not in record


# -- refusals ---------------------------------------------------------------------------

def test_refusals_write_nothing(round_env, tmp_path):
    brief = write_brief(round_env, 'stage = "B1"', 'slice = "1a"', name="ok.md")
    over = write_brief(round_env, 'stage = "B1"', 'slice = "1b"', name="over.md")
    wrong_stage = write_brief(round_env, 'stage = "B2"', name="b2.md")
    no_block = write_brief(round_env, name="plain.md")
    before = events(round_env)

    # Step not in flow (fix flow has no verify-design).
    with pytest.raises(Refused, match="not a step"):
        step_workers.mark(ROUND, "verify-design", worker="alice", by="lead-a")

    # Stage step without stage.
    with pytest.raises(Refused, match="needs a stage"):
        step_workers.mark(ROUND, "build", worker="alice", by="lead-a")

    # Stage not commissioned.
    with pytest.raises(Refused, match="not commissioned"):
        step_workers.mark(ROUND, "build", stage="B2", worker="alice", by="lead-a")

    # Brief fails sizing: over slice_minutes.
    with pytest.raises(Refused, match="over the limit"):
        step_workers.mark(ROUND, "build", stage="B1", queued=True, brief=over,
                          by="lead-a")

    # Brief fails sizing: wrong stage in block.
    with pytest.raises(Refused, match="names B2"):
        step_workers.mark(ROUND, "build", stage="B1", queued=True, brief=wrong_stage,
                          by="lead-a")

    # Stage brief missing data block.
    with pytest.raises(BadBlock):
        step_workers.mark(ROUND, "build", stage="B1", queued=True, brief=no_block,
                          by="lead-a")

    # Missing brief file.
    with pytest.raises(BadBlock):
        step_workers.mark(ROUND, "build", stage="B1", queued=True,
                          brief=tmp_path / "missing.md", by="lead-a")

    # --brief or --harness with --worker refused.
    with pytest.raises(BadArgument):
        step_workers.mark(ROUND, "build", stage="B1", worker="alice", brief=brief,
                          by="lead-a")
    with pytest.raises(BadArgument):
        step_workers.mark(ROUND, "build", stage="B1", worker="alice", harness="codex",
                          by="lead-a")

    # --queued without --brief refused.
    with pytest.raises(BadArgument):
        step_workers.mark(ROUND, "build", stage="B1", queued=True, by="lead-a")

    assert events(round_env) == before


def test_stage_given_for_round_step_is_refused(full_round):
    before = events(full_round)
    with pytest.raises(Refused, match="takes no stage"):
        step_workers.mark(ROUND, "design", stage="B1", worker="lead-a", by="lead-a")
    assert events(full_round) == before


def test_missing_brief_for_round_step_is_refused(full_round, tmp_path):
    before = events(full_round)
    with pytest.raises(BadBlock):
        step_workers.mark(ROUND, "design", queued=True, brief=tmp_path / "missing.md",
                          by="lead-a")
    assert events(full_round) == before


def test_cli_refuses_bad_flag_combinations(round_env, capsys):
    brief = write_brief(round_env, 'stage = "B1"', 'slice = "1a"', name="ok.md")
    assert main(["mark", ROUND, "B1", "--step", "build"]) == 2
    assert main(["mark", ROUND, "B1", "--step", "build", "--worker", "a",
                 "--queued", "--brief", str(brief)]) == 2
    assert main(["mark", ROUND, "B1", "--step", "build", "--queued"]) == 2
    assert main(["mark", ROUND, "B1", "--worker", "a"]) == 2
    assert main(["mark", ROUND, "B1", "--queued", "--brief", str(brief)]) == 2
    assert main(["mark", ROUND, "B1", "--harness", "codex"]) == 2
    # Existing standalone `mark ROUND B1 --brief FILE` still works.
    assert main(["mark", ROUND, "B1", "--brief", str(brief)]) == 0
