"""Catalog, list, resume, retention, doctor, and guard behavior for Grok."""

from __future__ import annotations

from pathlib import Path

from moxi_sessions import doctor, lists, readguard, retention
from moxi_sessions.catalog import Catalog
from moxi_sessions.resume import resume
from moxi_sessions.shape import GROK, HARNESSES
from moxi_sessions.testing import GrokSession


def grok_catalog(tmp_path):
    session = GrokSession(tmp_path / "grok", cwd="/work/grok")
    session.user("hello")
    session.assistant("hi", turn_id="p1")
    session.turn_end("p1")
    session.write(headless=False)
    roots = {harness: tmp_path / harness for harness in HARNESSES}
    roots[GROK] = session.root
    return session, Catalog(roots, reuse_s=0)


def test_catalog_lists_and_facts_include_grok(tmp_path):
    session, cat = grok_catalog(tmp_path)
    [entry] = [item for item in cat.gather().entries if item.harness == GROK]
    details = cat.details(entry)
    assert details.work_dir == "/work/grok" and details.by_program is None
    answer = lists.list_sessions(cat, recent_s=3600, now=entry.changed + 1, harness=GROK)
    [row] = [row for group in answer["groups"] for row in group.get("rows", ())]
    assert row["harness"] == GROK and row["session"] == session.session_id
    facts = lists.name_sessions(cat, [(GROK, session.session_id)])
    assert list(facts["sessions"][0].values()) == [
        GROK, session.session_id, "live", None, "/work/grok", 1793354400.0]


def test_resume_uses_the_session_work_dir():
    answer = resume(GROK, "session-7", "/work/grok")
    assert answer is not None
    assert list(answer.values()) == ["grok --resume session-7", "/work/grok"]
    assert resume(GROK, "session-7") is None


def test_retention_reads_groks_cleanup_days(tmp_path):
    home = tmp_path / "grok-home"
    home.mkdir()
    (home / "config.toml").write_text("[storage]\ncleanup_ttl_days = 14\n")
    item = next(item for item in retention.retention(
        {"HOME": str(tmp_path), "GROK_HOME": str(home)}) if item.harness == GROK)
    assert item.file == str(home / "config.toml")
    assert item.key == "storage.cleanup_ttl_days" and item.value == 14
    assert item.warn is False and item.brief == "Grok Build: cleanup after 14 days"


def test_doctor_and_guard_use_the_grok_root(monkeypatch, tmp_path):
    home = tmp_path / "grok-home"
    root = home / "sessions"
    root.mkdir(parents=True)
    monkeypatch.setenv("GROK_HOME", str(home))
    assert doctor.check(GROK).state == "ok"
    roots = dict(readguard.transcript_roots({"HOME": str(tmp_path),
                                             "GROK_HOME": str(home)}))
    assert roots[GROK] == str(root)
