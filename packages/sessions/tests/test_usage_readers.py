"""The passive token readers used by usage's account-aware index."""

from __future__ import annotations

import json

from moxi_sessions import antigravity, muse
from moxi_sessions.find import sources
from moxi_sessions.shape import ANTIGRAVITY, MUSE, Request, UNKNOWN


def test_muse_maps_one_model_completion_and_ignores_cached_tokens():
    mapper = muse.Mapper(session_id="session-1")
    entry = {
        "id": "record-1", "recorded_at": "2026-12-01T01:02:03Z",
        "payload": {"run_id": "run-1", "event": {
            "kind": "model_completed", "model": "muse-wonder-full-1.0",
            "usage": {"input_tokens": 120, "cache_read_tokens": 40,
                      "cache_write_tokens": 10, "cached_tokens": 999,
                      "output_tokens": 30, "reasoning_tokens": 20}}}}

    [request] = mapper.feed(json.dumps(entry).encode(), line=1, offset=0)
    assert isinstance(request, Request) and request.request_id == "record-1"
    assert (request.input_tokens, request.cache_read_input_tokens,
            request.cache_creation_input_tokens) == (120, 40, 10)
    assert request.output_tokens == 30 and request.reasoning_output_tokens == 20


def test_antigravity_adds_native_input_and_cache_read_once():
    mapper = antigravity.Mapper(session_id="brain-1")
    entry = {"type": "PLANNER_RESPONSE", "created_at": "2026-12-01T01:02:03Z",
             "step_index": 7, "model": "gemini-4-neon-high", "input_tokens": 12,
             "cache_read_tokens": 50, "output_tokens": 9}

    [request] = mapper.feed(json.dumps(entry).encode(), line=4, offset=100)
    assert isinstance(request, Request) and request.input_tokens == 62
    assert request.cache_read_input_tokens == 50
    assert request.cache_creation_input_tokens is UNKNOWN
    assert request.output_tokens == 9


def test_antigravity_keeps_present_counts_when_cache_read_is_absent():
    mapper = antigravity.Mapper(session_id="brain-1")
    entry = {"type": "PLANNER_RESPONSE", "created_at": "2026-12-01T01:02:03Z",
             "step_index": 7, "model": "gemini-4-neon-high", "input_tokens": 12,
             "output_tokens": 9}

    [request] = mapper.feed(json.dumps(entry).encode(), line=4, offset=100)
    assert isinstance(request, Request) and request.input_tokens == 12
    assert request.cache_read_input_tokens is UNKNOWN
    assert request.output_tokens == 9


def test_muse_and_antigravity_source_roots_are_listed(tmp_path):
    muse_root = tmp_path / "muse"
    muse_path = muse_root / "2026" / "12" / "01" / "session-1" / "session.jsonl"
    muse_path.parent.mkdir(parents=True)
    muse_path.write_text("{}\n")
    antigravity_root = tmp_path / "antigravity"
    antigravity_path = (antigravity_root / "brain" / "brain-1" / ".system_generated"
                        / "logs" / "transcript.jsonl")
    antigravity_path.parent.mkdir(parents=True)
    antigravity_path.write_text("{}\n")

    muse_listing = sources(MUSE, root=muse_root, heads=False)
    antigravity_listing = sources(ANTIGRAVITY, root=antigravity_root, heads=False)
    assert [(item.source.session_id, item.source.path) for item in muse_listing] == [
        ("session-1", str(muse_path))]
    assert [(item.source.session_id, item.source.path) for item in antigravity_listing] == [
        ("brain-1", str(antigravity_path))]
