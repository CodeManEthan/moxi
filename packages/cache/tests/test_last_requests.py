"""`api.last_requests`: the times of a Claude session's newest requests, its main
conversation's and each subagent's, and every way the read ends `unknown`.

Every read here is against tmp paths, through sessions' own transcript builder.
"""

from __future__ import annotations

import json
import time

import pytest
from conftest import assistant_line, blocked_turn, deny_reading, transcript, user_line

from moxi_cache import api, clock, opencode

SESS = "aaaaaaaa-1111-4111-8111-111111111111"
AGENT_A = "a0190b0000000001"
AGENT_B = "a0190b0000000002"
NOW = time.time()


def built(root, main_age=None, agents=None, *, synthetic_main=False):
    """A main transcript, a request `main_age` seconds old when given, and one subagent
    file per `agents` entry, an `agent id: age` (None: a file with no request)."""
    t = transcript(SESS, root=root)
    user_line()(t)
    if main_age is not None:
        assistant_line(main_age, now=NOW)(t)
    if synthetic_main:
        t.request(model="<synthetic>").text()
    for agent_id, age in (agents or {}).items():
        child = t.subagent(agent_id)
        user_line()(child)
        if age is not None:
            assistant_line(age, now=NOW)(child)
    t.write()
    return t


def read(root, session_id=SESS, **kw):
    return api.last_requests("claude", session_id, projects_root=str(root), now=NOW, **kw)


def at(age):
    """The stamp an `age`-seconds-old line carries: whole seconds, as the builder writes."""
    return float(int(NOW - age))


def test_the_newest_request_of_the_main_and_of_each_subagent(tmp_path):
    built(tmp_path, 600, {AGENT_A: 300, AGENT_B: 900})
    got = read(tmp_path)
    assert (got.kind, got.code, got.reason) == ("read", None, None)
    assert got.main_at == pytest.approx(at(600), abs=1)
    assert [(each.agent_id, each.at) for each in got.subagents] == [
        (AGENT_A, pytest.approx(at(300), abs=1)), (AGENT_B, pytest.approx(at(900), abs=1))]
    assert got.newest_at == got.subagents[0].at


def test_each_reads_its_newest_request_of_several(tmp_path):
    t = transcript(SESS, root=tmp_path)
    for age in (900, 500):
        user_line()(t)
        assistant_line(age, now=NOW)(t)
    child = t.subagent(AGENT_A)
    for age in (800, 200):
        user_line()(child)
        assistant_line(age, now=NOW)(child)
    t.write()
    got = read(tmp_path)
    assert got.main_at == pytest.approx(at(500), abs=1)
    assert got.subagents[0].at == pytest.approx(at(200), abs=1)


def test_a_subagent_newer_than_the_main_conversation(tmp_path):
    """The clock never moves for a subagent's work: here the newest request of all is
    a subagent's."""
    built(tmp_path, 3600, {AGENT_A: 30})
    got = read(tmp_path)
    assert got.kind == "read"
    assert got.subagents[0].at > got.main_at
    assert got.newest_at == got.subagents[0].at
    assert api.read("claude", SESS, projects_root=str(tmp_path), now=NOW).age_s >= 3599


def test_no_subagents_is_a_read_with_none(tmp_path):
    built(tmp_path, 60)
    got = read(tmp_path)
    assert (got.kind, got.subagents) == ("read", ())
    assert got.newest_at == got.main_at
    assert got.as_dict() == {"kind": "read", "main_at": got.main_at, "subagents": [],
                             "reason": None, "code": None}


def test_a_file_with_no_request_reads_none_for_it(tmp_path):
    """No request yet, in the main transcript or a subagent's file: a time of None, read
    to the file's start. A synthetic request is passed over, as the clock passes it."""
    built(tmp_path, None, {AGENT_A: None}, synthetic_main=True)
    got = read(tmp_path)
    assert (got.kind, got.main_at, got.newest_at) == ("read", None, None)
    assert got.subagents == (api.SubagentRequest(AGENT_A, None),)


def test_an_unreadable_subagents_dir_is_unknown(tmp_path, monkeypatch):
    t = built(tmp_path, 60, {AGENT_A: 30})
    deny_reading(monkeypatch, t.path.parent / SESS / "subagents")
    got = read(tmp_path)
    assert (got.kind, got.code) == ("unknown", "subagents-unreadable")
    assert "could not be listed" in got.reason
    assert (got.main_at, got.subagents, got.newest_at) == (None, (), None)


def test_an_unreadable_subagent_file_is_unknown(tmp_path, monkeypatch):
    t = built(tmp_path, 60, {AGENT_A: 30})
    deny_reading(monkeypatch, t.path.parent / SESS / "subagents" / f"agent-{AGENT_A}.jsonl")
    got = read(tmp_path)
    assert (got.kind, got.code) == ("unknown", "unreadable")
    assert AGENT_A in got.reason


def test_an_unreadable_transcript_is_unknown(tmp_path, monkeypatch):
    t = built(tmp_path, 60)
    deny_reading(monkeypatch, t.path)
    got = read(tmp_path)
    assert got.kind == "unknown" and got.code in ("unreadable", "no-record")


def test_no_transcript_is_unknown_not_none(tmp_path):
    (tmp_path / "proj").mkdir()
    got = read(tmp_path)
    assert (got.kind, got.code) == ("unknown", "no-record")
    assert SESS in got.reason


@pytest.mark.parametrize("session_id,code", [("", "no-session-yet"), (None, "no-session-yet"),
                                             ("../x", "bad-id")])
def test_an_id_that_cannot_be_read(tmp_path, session_id, code):
    got = read(tmp_path, session_id=session_id)
    assert (got.kind, got.code) == ("unknown", code)


def test_a_request_stamped_in_the_future_is_unknown(tmp_path):
    built(tmp_path, 60, {AGENT_A: -3600})
    got = read(tmp_path)
    assert (got.kind, got.code) == ("unknown", "future-stamp")


@pytest.mark.parametrize("harness", ["codex", "pi", "", "nope"])
def test_only_claude_and_opencode_sessions_are_read(harness):
    got = api.last_requests(harness, SESS)
    assert (got.kind, got.code) == ("unknown", "unknown-harness")


def test_a_read_that_raises_is_unknown(tmp_path, monkeypatch):
    from moxi_cache import claude

    def boom(*args, **kwargs):
        raise RuntimeError("no")

    monkeypatch.setattr(claude, "sessions_subagents", boom)
    built(tmp_path, 60)
    got = read(tmp_path)
    assert (got.kind, got.code) == ("unknown", "read-failed")
    assert "RuntimeError" in got.reason


@pytest.mark.parametrize("terminated", [True, False], ids=["whole line", "torn last line"])
def test_a_subagent_file_with_only_a_line_that_will_not_parse_is_unknown(tmp_path,
                                                                         terminated):
    """Read to its start past a line that will not parse, with no request, a subagent's
    file is not evidence of no request, as the main transcript is not."""
    t = transcript(SESS, root=tmp_path)
    user_line()(t)
    assistant_line(60, now=NOW)(t)
    child = t.subagent(AGENT_A)
    user_line()(child)
    child.add_raw('{"type": "assist')
    t.write()
    if not terminated:
        child.write(terminated=False)
    got = read(tmp_path)
    assert (got.kind, got.code) == ("unknown", "malformed")
    assert AGENT_A in got.reason
    assert got.reason.endswith(f"; the line at byte {child.offset(2)} (16 bytes, not JSON) "
                               "will not parse")


def test_a_main_flood_of_synthetic_requests_is_limit_blocked(tmp_path, monkeypatch):
    monkeypatch.setattr(clock, "CLOCK_SCAN_LIMIT", 1024 * 1024)
    t = transcript(SESS, root=tmp_path)
    assistant_line(60, now=NOW)(t)
    for _ in range(5):
        blocked_turn(t)
    t.write()
    got = read(tmp_path)
    assert (got.kind, got.code, got.newest_at) == ("unknown", "limit-blocked", None)
    assert got.reason.startswith("limit-blocked since ")


def test_a_subagents_file_past_the_bound_says_only_what_was_read(tmp_path, monkeypatch):
    """`limit-blocked` is the main conversation's: a subagent's file with no real request
    in the bound is `scan-limit`, which says how much was read."""
    monkeypatch.setattr(clock, "CLOCK_SCAN_LIMIT", 2 * clock.CLOCK_BLOCK)
    t = built(tmp_path, 60, {AGENT_A: 30})
    child = t.subagent("a0190b0000000003")
    child.add({"type": "attachment", "pad": "x" * (4 * clock.CLOCK_BLOCK)})
    child.synthetic()
    t.write()
    got = read(tmp_path)
    assert (got.kind, got.code) == ("unknown", "scan-limit")
    assert got.reason == ("no real request in the last 128 KB of subagent a0190b0000000003's "
                          "file; older lines were not read")


def test_a_subagent_request_behind_a_torn_line_is_read(tmp_path):
    """A line that will not parse newer than a subagent's request leaves that request
    its newest, as on the main transcript."""
    t = transcript(SESS, root=tmp_path)
    user_line()(t)
    assistant_line(60, now=NOW)(t)
    child = t.subagent(AGENT_A)
    user_line()(child)
    assistant_line(500, now=NOW)(child)
    child.add_raw('{"type": "assist')
    t.write()
    child.write(terminated=False)
    got = read(tmp_path)
    assert got.kind == "read"
    assert got.subagents[0].at == pytest.approx(at(500), abs=1)


# --- OpenCode -----------------------------------------------------------------------------

def test_an_opencode_session_reads_its_clock_request_and_each_child_at_any_depth(tmp_path):
    from test_opencode_clock import NOW, oc_db, request

    pair = ("openai", "gpt-5.6-sol")
    s = oc_db(tmp_path, request(NOW - 400, *pair), model=pair)
    child = s.child(model=pair)
    request(NOW - 300, *pair)(child)
    grandchild = child.child(model=pair)
    request(NOW - 200, *pair)(grandchild)
    quiet = s.child(model=pair)
    path = str(s.db.write())
    got = api.last_requests("opencode", s.id, cache_source=path, now=NOW)
    assert got.kind == "read" and got.main_at == pytest.approx(NOW - 400, abs=0.01)
    found = {each.agent_id: each.at for each in got.subagents}
    assert set(found) == {child.id, grandchild.id, quiet.id}
    assert found[child.id] == pytest.approx(NOW - 300, abs=0.01)
    assert found[grandchild.id] == pytest.approx(NOW - 200, abs=0.01)
    assert found[quiet.id] is None, "a child with no request has none"
    assert got.newest_at == pytest.approx(NOW - 200, abs=0.01)


def test_an_opencode_session_with_no_children_or_requests(tmp_path):
    from test_opencode_clock import NOW, oc_db

    s = oc_db(tmp_path, model=("openai", "gpt-5.6-sol"))
    got = api.last_requests("opencode", s.id, cache_source=str(s.db.write()), now=NOW)
    assert (got.kind, got.main_at, got.subagents) == ("read", None, ())


def test_an_opencode_main_session_with_a_pending_revert_is_unknown(tmp_path):
    from test_opencode_clock import NOW, oc_db, request

    pair = ("openai", "gpt-5.6-sol")
    revert = json.dumps({"messageID": "msg_000000000000000TestRevert"},
                        separators=(",", ":"))
    s = oc_db(tmp_path, request(NOW - 60, *pair), model=pair, revert=revert)
    got = api.last_requests("opencode", s.id, cache_source=str(s.db.write()), now=NOW)
    assert (got.kind, got.code, got.reason) == ("unknown", "revert", opencode.REVERT)


def test_an_opencode_child_session_with_a_pending_revert_is_unknown(tmp_path):
    from test_opencode_clock import NOW, oc_db, request

    pair = ("openai", "gpt-5.6-sol")
    revert = json.dumps({"messageID": "msg_000000000000000TestRevert"},
                        separators=(",", ":"))
    s = oc_db(tmp_path, request(NOW - 120, *pair), model=pair)
    child = s.child(model=pair, revert=revert)
    request(NOW - 60, *pair)(child)
    got = api.last_requests("opencode", s.id, cache_source=str(s.db.write()), now=NOW)
    assert (got.kind, got.code, got.reason) == ("unknown", "revert", opencode.REVERT)


@pytest.mark.parametrize("case, code", [("no-source", "no-source"),
                                        ("no-session", "no-session-yet"),
                                        ("missing", "no-record"),
                                        ("future", "future-stamp")])
def test_an_opencode_read_that_cannot_rule_a_request_out_is_unknown(tmp_path, case, code):
    from test_opencode_clock import NOW, SID_B, oc_db, request

    pair = ("openai", "gpt-5.6-sol")
    s = oc_db(tmp_path, request(NOW + 60 if case == "future" else NOW - 60, *pair),
              model=pair)
    path = str(s.db.write())
    sid = {"no-session": "", "missing": SID_B}.get(case, s.id)
    got = api.last_requests("opencode", sid, now=NOW,
                            cache_source=None if case == "no-source" else path)
    assert (got.kind, got.code) == ("unknown", code)
