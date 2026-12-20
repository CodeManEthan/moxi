"""Reuse compares a comms name drawn from a name sequence as that sequence."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from test_agent_names_launch import _fake_comms
from test_page import write_presets

import launcher_fake_turns as fake_turns
from moxi_launcher import api, first, forkbase, identity, presets, slots, store

BASE_SID = "0d9e8f7a-6b5c-4d3e-9f2a-1b0c9d8e7f6a"
PRESETS = (
    '[project.kestrel]\nproject = "kestrel"\nharness = "claude"\ntarget = "headless"\n\n'
    '[project.kestrel-two]\nproject = "kestrel"\nharness = "claude"\ntarget = "headless"\n\n'
    '[project.atlas-here]\nproject = "atlas"\nharness = "claude"\ntarget = "headless"\n\n'
    '[project.loose]\nharness = "claude"\ntarget = "headless"\n')


@pytest.fixture
def work(tmp_path: Path) -> Path:
    path = tmp_path / "kestrel"
    path.mkdir()
    return path


@pytest.fixture
def held(monkeypatch, work: Path) -> dict[str, str]:
    """comms and projects on, with projects `kestrel` (lead `kestrel-lead`, whose folder
    `work` is) and `atlas`; the dict returned holds comms' answer for each name."""
    kestrel = SimpleNamespace(key="kestrel", kind="project", lead="kestrel-lead",
                              associated=(), agents=(), root=str(work))
    atlas = SimpleNamespace(key="atlas", kind="project", lead="atlas-lead",
                            associated=(), agents=(), root=str(work.parent / "atlas"))
    by_key = {"kestrel": kestrel, "atlas": atlas}
    states: dict[str, str] = {}
    comms = SimpleNamespace(**{**vars(_fake_comms(states)),
                               "HEADLESS": frozenset({"claude", "codex"})})
    projects = SimpleNamespace(list_projects=lambda: list(by_key.values()),
                               get=lambda key: by_key[key], for_path=lambda p: kestrel)
    monkeypatch.setattr(slots, "links", lambda name: name in ("comms", "projects"))
    monkeypatch.setattr(presets, "comms_api", lambda: comms)
    monkeypatch.setattr(presets, "projects_api", lambda what="this", avail=None: projects)
    monkeypatch.setattr(first, "turns_api", lambda quiet=False: None)
    fake_turns.hide(monkeypatch)
    write_presets(PRESETS)
    return states


def ask(work: Path, preset: str = "kestrel", *, fork: bool = True, **typed
        ) -> api.LaunchRequest:
    return api.LaunchRequest(
        project_preset=preset, typed={"brief": "Check it.", **typed}, cwd=str(work),
        actor="queue", stable_prefix=True,
        reuse=api.Reuse(BASE_SID, "fork") if fork else None)


def record(request: api.LaunchRequest, *, drop: tuple[str, ...] = (), **over) -> dict:
    """Record `request`'s launch as the base `BASE_SID` names, its values as a launch
    records them, less `drop`, with `over` laid over them."""
    resolved = api._resolve(request)  # noqa: SLF001 -- the launch's own resolve
    values = dict(api._recorded(request, resolved, dict(resolved.values)))  # noqa: SLF001 -- as a launch records them
    values = {**{k: v for k, v in values.items() if k not in drop}, **over}
    conn = store.connect()
    try:
        store.insert(
            conn, request_id="base", by="queue", harness="claude", target="headless",
            cwd=str(request.cwd), values=values, argv=("claude",), env={}, posture="",
            session_id=BASE_SID, preset_kind="project", preset_name=resolved.preset_name,
            project_key=resolved.project_key, identity=str(values.get("identity") or ""),
            scope=None)
    finally:
        conn.close()
    return values


def test_two_launches_drawn_from_one_sequence_match_whatever_names_they_drew(held, work):
    held["kestrel-lead"] = "held"
    base = ask(work, fork=False)
    rows = api.compared_rows(base)
    values = record(base)
    assert values["identity"] == "kestrel-helper"
    assert values[api.NAME_SEQUENCE] == "project:kestrel"
    held["kestrel-helper"] = "held"
    job = ask(work)
    assert api._resolve(job).values["identity"] == "kestrel-worker-1"  # noqa: SLF001 -- the name the job draws
    assert api.reuse_mismatch(job, "base") == ()
    assert api.compared_rows(job) == rows
    # The base's rows digest stays put while the free name moves.
    assert forkbase.rows_digest(api.compared_rows(job)) == forkbase.rows_digest(rows)


def test_a_fork_under_another_drawn_name_disowns_the_bases_name(held, work):
    held["kestrel-lead"] = "held"
    record(ask(work, fork=False))
    held["kestrel-helper"] = "held"
    got = api.preview(ask(work))
    assert got.argv[got.argv.index("--name") + 1] == "kestrel-worker-1"
    brief = got.argv[got.argv.index("--brief") + 1]
    assert f"forked from:   session {BASE_SID}, which ran as kestrel-helper;" in brief
    assert [word for word in got.argv if "kestrel-helper" in word] == [brief]
    assert "kestrel-helper" not in got.prompt_file.text
    assert not any("kestrel-helper" in f"{k}={v}" for k, v in got.env.items())


def test_two_fixed_names_compare_by_value(held, work):
    record(ask(work, fork=False, identity="one"))
    assert "identity" in api.reuse_mismatch(ask(work, identity="two"), "base")
    assert api.reuse_mismatch(ask(work, identity="one"), "base") == ()


def test_a_drawn_name_never_matches_a_fixed_one_either_way(held, work):
    held["kestrel-lead"] = "held"
    record(ask(work, fork=False))
    assert "identity" in api.reuse_mismatch(ask(work, identity="kestrel-helper"), "base")


def test_a_fixed_base_never_matches_a_drawn_job_even_under_its_name(held, work):
    record(ask(work, fork=False, identity="kestrel-lead"))
    assert api._resolve(ask(work)).values["identity"] == "kestrel-lead"  # noqa: SLF001 -- the name the job draws
    assert "identity" in api.reuse_mismatch(ask(work), "base")


def test_names_drawn_from_two_sequences_mismatch(held, work):
    record(ask(work, fork=False), **{api.NAME_SEQUENCE: "preset:other"})
    assert "identity" in api.reuse_mismatch(ask(work), "base")


def test_a_base_that_recorded_no_sequence_compares_by_name(held, work):
    held["kestrel-lead"] = "held"
    values = record(ask(work, fork=False), drop=(api.NAME_SEQUENCE,))
    assert values["sources"]["identity"] == presets.FILLED
    assert api.reuse_mismatch(ask(work), "base") == ()
    held["kestrel-helper"] = "held"
    assert "identity" in api.reuse_mismatch(ask(work), "base")


def test_a_preset_naming_no_project_records_its_own_stem_inside_a_project(held, work):
    resolved = api._resolve(ask(work, "loose", fork=False))  # noqa: SLF001 -- what the draw records
    assert resolved.project_key == "kestrel"
    assert resolved.values["identity"] == "loose-lead"
    assert resolved.name_sequence == "preset:loose"
    record(ask(work, "loose", fork=False))
    held["loose-lead"] = "held"
    assert api.reuse_mismatch(ask(work, "loose"), "base") == ()


def test_a_preset_naming_another_project_than_its_place_records_that_project(held, work):
    resolved = api._resolve(ask(work, "atlas-here", fork=False))  # noqa: SLF001 -- what the draw records
    assert resolved.values["identity"] == "atlas-lead"
    assert resolved.name_sequence == "project:atlas"


def test_two_presets_naming_one_project_draw_from_one_sequence(held, work):
    record(ask(work, fork=False))
    held["kestrel-lead"] = "held"
    assert api.reuse_mismatch(ask(work, "kestrel-two"), "base") == ()
    assert "identity" in api.reuse_mismatch(ask(work, "atlas-here"), "base")


def test_a_replay_records_no_sequence(held, work):
    assert api.NAME_SEQUENCE in api._NOT_REPLAYED  # noqa: SLF001 -- what a replay drops


def test_a_held_name_is_never_drawn_and_never_taken_by_a_fork(held, work):
    record(ask(work, fork=False))
    held["kestrel-lead"] = "held"
    assert api._resolve(ask(work)).values["identity"] == "kestrel-helper"  # noqa: SLF001 -- the name the job draws
    refusals = api.check(ask(work, fork=False, identity="kestrel-lead"))
    assert any(isinstance(refusal, identity.IdentityTaken) for refusal in refusals)
