"""Pi's folder trust: the three cases on Pi's `trust.json`, read and never written, and
the composer's argv for each."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from moxi_launcher import codex_trust, compose
from moxi_launcher.compose import Context


def env_for(tmp_path: Path) -> dict[str, str]:
    return {"PI_CODING_AGENT_DIR": str(tmp_path / "agent")}


def save(tmp_path: Path, entries) -> Path:
    path = tmp_path / "agent" / codex_trust.PI_TRUST_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(entries), encoding="utf-8")
    return path


def test_trust_cwd_on_approves_without_reading_the_file(tmp_path):
    save(tmp_path, {str(tmp_path): False})
    got = codex_trust.settle_pi(str(tmp_path), env_for(tmp_path), trust_cwd=True)
    assert (got.case, got.level) == (codex_trust.ON, codex_trust.APPROVED)


@pytest.mark.parametrize("bad", ["trusted", 1])
def test_one_bad_value_makes_the_whole_file_no_decision(tmp_path, bad):
    save(tmp_path, {str(tmp_path.resolve()): True, "/elsewhere": bad})
    got = codex_trust.settle_pi(str(tmp_path), env_for(tmp_path), trust_cwd=False)
    assert (got.case, got.level) == (codex_trust.NO_ENTRY, codex_trust.APPROVED)
    assert "written nowhere" in got.line


@pytest.mark.parametrize("decision", [True, False])
def test_a_saved_decision_for_the_launch_dir_or_a_parent_passes_nothing(tmp_path, decision):
    work = tmp_path / "repo" / "sub"
    work.mkdir(parents=True)
    path = save(tmp_path, {str((tmp_path / "repo").resolve()): decision,
                           str(work.resolve()): None})
    before = path.read_bytes()
    got = codex_trust.settle_pi(str(work), env_for(tmp_path), trust_cwd=False)
    assert (got.case, got.level) == (codex_trust.USERS, None)
    assert str((tmp_path / "repo").resolve()) in got.line
    assert path.read_bytes() == before


@pytest.mark.parametrize("entries", [None, {}, {"/elsewhere": True}, "not json", [1]])
def test_no_decision_approves_for_this_launch_only_and_writes_nothing(tmp_path, entries):
    if entries == "not json":
        path = tmp_path / "agent" / codex_trust.PI_TRUST_FILE
        path.parent.mkdir(parents=True)
        path.write_text("{", encoding="utf-8")
    elif entries is not None:
        path = save(tmp_path, entries)
    got = codex_trust.settle_pi(str(tmp_path), env_for(tmp_path), trust_cwd=False)
    assert (got.case, got.level) == (codex_trust.NO_ENTRY, codex_trust.APPROVED)
    assert "written nowhere" in got.line
    if entries is None:
        assert not (tmp_path / "agent").exists()


def test_windows_paths_match_without_case():
    saved = {"C:\\Work\\Repo": True}
    assert codex_trust.pi_decision(saved, "c:\\work\\repo\\sub", windows=True) == (
        True, "C:\\Work\\Repo")
    assert codex_trust.pi_decision({"C:\\Other": True}, "c:\\work", windows=True) == (
        None, None)


@pytest.mark.parametrize("case, level, approve", [
    (codex_trust.ON, codex_trust.APPROVED, True),
    (codex_trust.USERS, None, False),
    (codex_trust.NO_ENTRY, codex_trust.APPROVED, True),
])
def test_the_composer_passes_approve_by_the_case_and_records_it(case, level, approve):
    trust = codex_trust.Trust(case, level, "why")
    got = compose.compose({"harness": "pi", "cwd": "/work"},
                          Context(request_id="r1", session_id="s1", runs_dir="/runs",
                                  pi_trust=trust))
    assert ("--approve" in got.argv) is approve
    assert got.values["trust"] == {"case": case, "level": level, "line": "why"}
