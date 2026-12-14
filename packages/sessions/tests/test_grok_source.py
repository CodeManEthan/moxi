"""Grok roots, discovery, headers, and catalog reuse keys."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from moxi_sessions.catalog import Catalog
from moxi_sessions.find import corpus, find, sources
from moxi_sessions.shape import GROK, HARNESSES, UNKNOWN
from moxi_sessions.source import Source, file_header, root
from moxi_sessions.testing import GrokSession


def test_grok_root_uses_its_home_rules(monkeypatch, tmp_path):
    monkeypatch.setattr("moxi_sessions.source.sys.platform", "linux")
    assert root(GROK, {"HOME": "/home/read", "USERPROFILE": r"C:\\Users\\reader"}) \
        == Path("/home/read/.grok/sessions")
    assert root(GROK, {"GROK_HOME": str(tmp_path)}) == tmp_path / "sessions"
    monkeypatch.setattr("moxi_sessions.source.sys.platform", "win32")
    assert root(GROK, {"HOME": "/home/wrong", "USERPROFILE": r"C:\\Users\\reader"}) \
        == Path(r"C:\\Users\\reader") / ".grok" / "sessions"
    assert root(GROK, {"GROK_HOME": r"C:\\grok"}) == Path(r"C:\\grok") / "sessions"


def test_find_sources_and_corpus_use_updates_jsonl(monkeypatch, tmp_path):
    session = GrokSession(tmp_path)
    session.user()
    session.write()
    empty = GrokSession(tmp_path, session_id="0190d000-0000-7000-8000-00000000a10b")
    empty.path.parent.mkdir(parents=True)

    found = find(GROK, session.session_id, root=tmp_path)
    assert found.found and found.hits[0].source == Source(
        GROK, str(session.path), session.session_id)
    assert find(GROK, empty.session_id, root=tmp_path).probes[0].outcome == "miss"
    assert find(GROK, "../bad", root=tmp_path).probes[0].outcome.startswith("refused")
    listing = sources(GROK, root=tmp_path)
    assert [entry.source.session_id for entry in listing] == [session.session_id]
    monkeypatch.setattr("moxi_sessions.find.default_root", lambda harness: tmp_path)
    assert corpus(GROK)[0].harness == GROK


def test_summary_is_the_header_and_missing_summary_costs_only_facts(tmp_path):
    session = GrokSession(tmp_path, cwd="/work/one")
    session.user()
    session.write(title="Grok title")
    source = Source(GROK, str(session.path), session.session_id)
    with session.path.open("rb") as fh:
        header = file_header(source, fh, os.fstat(fh.fileno()).st_size)
    assert header.cwd == "/work/one" and header.title == "Grok title"
    assert header.by_program is True and header.version is UNKNOWN
    assert header.extra["current_model_id"] == "grok-model-x"

    session.path.with_name("summary.json").unlink()
    with session.path.open("rb") as fh:
        missing = file_header(source, fh, os.fstat(fh.fileno()).st_size)
    assert missing.cwd is UNKNOWN and missing.title is UNKNOWN


def test_a_changed_summary_invalidates_a_kept_catalog_head(tmp_path):
    session = GrokSession(tmp_path / "grok", cwd="/work/one")
    session.user()
    session.write()
    roots = {harness: tmp_path / harness for harness in HARNESSES}
    roots[GROK] = session.root
    cat = Catalog(roots, reuse_s=0)
    entry = next(item for item in cat.gather().entries if item.harness == GROK)
    assert cat.head(entry).work_dir == "/work/one"

    summary_path = session.path.with_name("summary.json")
    summary = json.loads(summary_path.read_text())
    summary["info"]["cwd"] = "/work/two"
    summary_path.write_text(json.dumps(summary))
    os.utime(summary_path, ns=(2_000_000_000_000_000_000,) * 2)
    entry = next(item for item in cat.gather().entries if item.harness == GROK)
    assert cat.head(entry).work_dir == "/work/two"
    assert cat.head_reads == 2
