"""The OpenCode clock on OpenCode 2's store: the last request is the latest assistant
message's, read from `session_message`, beside or without OpenCode 1's tables, and
`STORES` names the store in the public api.

Every database is written by sessions' builder (`OpenCode2Db`, and `OpenCodeDb` for the
first store, through `moxi_sessions.api.testing`) in OpenCode 2.7.0's columns, not copied
from a live one; every read is against tmp paths.
"""

from __future__ import annotations

import pytest

from moxi_cache import api, opencode
from moxi_sessions.api import testing

NOW = 1_791_300_000.0
CLAUDE_X = ("anthropic", "claude-x")
BUILD_NULL = {"agent": "build", "model": None}

OpenCode2Db = testing.OpenCode2Db
OpenCodeDb = testing.OpenCodeDb


def session(tmp_path, *, model=CLAUDE_X, start=NOW - 3600, **kw):
    db = OpenCode2Db(tmp_path / "opencode", start=start)
    return db.session(model=model, **kw)


def turn(s, at, *, model=CLAUDE_X, done=True, finish="stop", **used):
    """A prompt at `at` - 0.5 and its one step created at `at`, completed 3 s later
    unless `done` is false."""
    s.user("hello", at=at - 0.5)
    a = s.assistant(model=model, at=at)
    a.text("hi", at=at + 1)
    if done:
        a.complete(finish=finish, at=at + 3, **used)
        s.idle("succeeded" if finish != "error" else "failed", at=at + 3.5)
    return a


def read(s, *, turned=True, new_session=False, agent_model=BUILD_NULL, now=NOW, sid=...):
    return api.read("opencode", s.id if sid is ... else sid,
                    cache_source=str(s.db.write()), turned=turned, new_session=new_session,
                    agent_model=agent_model, now=now)


def test_stores_names_opencode_2_in_the_public_api():
    assert api.STORES == ("opencode-2",) == (opencode.STORE_2,)
    assert "STORES" in api.__all__
    assert "`STORES`" in api.__doc__ and "opencode-2" in api.__doc__


def test_a_2x_session_counts_from_its_last_steps_creation(tmp_path):
    s = session(tmp_path)
    turn(s, NOW - 1000)
    turn(s, NOW - 299)
    clock = read(s)
    assert (clock.kind, clock.ttl_s, clock.key) == ("warm", 300,
                                                    "opencode anthropic/claude-x")
    assert clock.age_s == pytest.approx(299, abs=0.01)
    late = session(tmp_path / "b")
    turn(late, NOW - 300)
    assert read(late).kind == "cold"


def test_a_step_at_work_and_a_failed_step_read_by_their_start(tmp_path):
    s = session(tmp_path)
    turn(s, NOW - 1000)
    turn(s, NOW - 100, done=False)
    clock = read(s)
    assert clock.kind == "warm" and clock.age_s == pytest.approx(100, abs=0.01)
    failed = session(tmp_path / "b")
    turn(failed, NOW - 120, finish="error")
    clock = read(failed)
    assert clock.kind == "warm" and clock.age_s == pytest.approx(120, abs=0.01)


def test_a_compaction_a_subagent_and_other_rows_do_not_move_the_clock(tmp_path):
    s = session(tmp_path)
    turn(s, NOW - 400)
    s.compaction(status="completed", at=NOW - 10,
                 used={"input": 5, "output": 1, "reasoning": 0,
                       "cache": {"read": 0, "write": 0}})
    s.message("model-switched", {"model": {"id": "claude-x", "providerID": "anthropic"}},
              at=NOW - 9)
    s.message("a-later-kind", {"what": "unknown to the reader"}, at=NOW - 8)
    s.synthetic("<background-result>done</background-result>", at=NOW - 7)
    child = s.child(model=CLAUDE_X)
    turn(child, NOW - 5)
    clock = read(s)
    assert clock.kind == "cold" and clock.age_s == pytest.approx(400, abs=0.01)


def test_a_row_that_does_not_decode_is_unknown(tmp_path):
    s = session(tmp_path)
    turn(s, NOW - 100)
    s.message("assistant", "{not json", at=NOW - 50)
    clock = read(s)
    assert (clock.kind, clock.reason) == ("unknown", opencode.UNSHAPED_MESSAGE)


def test_a_changed_pair_reads_cold_and_a_free_one_no_cache(tmp_path):
    s = session(tmp_path)
    turn(s, NOW - 10, model=("openai", "gpt-5.6-sol"))
    clock = read(s)
    assert clock.kind == "cold" and clock.code == "changed"
    free = session(tmp_path / "b", model=("opencode", "big-pickle"))
    turn(free, NOW - 10, model=("opencode", "big-pickle"))
    assert read(free).kind == "no-cache"


def test_the_launchers_own_new_2x_session_is_fresh(tmp_path):
    s = session(tmp_path, model=("openai", "gpt-5.6-sol"))
    s.user("hello", at=NOW - 5)
    assert read(s, turned=False).kind == "fresh"
    assert read(s, turned=True).kind == "unknown"


def test_a_home_with_both_stores_reads_each_sessions_clock(tmp_path):
    first = OpenCodeDb(tmp_path / "opencode", start=NOW - 7200)
    old = first.session(model=CLAUDE_X)
    old.user("hello", model=CLAUDE_X, at=NOW - 1000.5)
    reply = old.assistant(model=CLAUDE_X, at=NOW - 1000)
    reply.step_start(at=NOW - 1000)
    reply.step_finish(at=NOW - 997)
    first.write()
    second = OpenCode2Db(tmp_path / "opencode", start=NOW - 3600)
    new = second.session(model=CLAUDE_X)
    turn(new, NOW - 200)
    path = str(second.write())
    for sid, kind, age in ((old.id, "cold", 1000), (new.id, "warm", 200)):
        clock = api.read("opencode", sid, cache_source=path, agent_model=BUILD_NULL,
                         now=NOW)
        assert clock.kind == kind and clock.age_s == pytest.approx(age, abs=0.01)


def test_no_session_in_a_2x_store_is_no_record(tmp_path):
    s = session(tmp_path)
    turn(s, NOW - 10)
    clock = read(s, sid="ses_0000000000000TestSessionB")
    assert (clock.kind, clock.code) == ("unknown", "no-record")


def test_last_requests_reads_the_main_session_and_its_children_on_2x(tmp_path):
    s = session(tmp_path)
    turn(s, NOW - 300)
    child = s.child(model=CLAUDE_X)
    turn(child, NOW - 60)
    grandchild = child.child(model=CLAUDE_X)
    turn(grandchild, NOW - 30)
    got = api.last_requests("opencode", s.id, cache_source=str(s.db.write()), now=NOW)
    assert got.kind == "read" and got.main_at == pytest.approx(NOW - 300)
    assert {(r.agent_id, round(r.at)) for r in got.subagents} == {
        (child.id, round(NOW - 60)), (grandchild.id, round(NOW - 30))}
