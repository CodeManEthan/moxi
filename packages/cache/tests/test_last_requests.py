"""`api.last_requests`: the times of a Claude, OpenCode or Codex session's newest
requests, its main conversation's and each subagent's, and every way the read ends
`unknown`.

Every read here is against tmp paths, through sessions' own builders.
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


@pytest.mark.parametrize("harness", ["pi", "", "nope"])
def test_only_claude_codex_and_opencode_sessions_are_read(harness):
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


# --- Codex ----------------------------------------------------------------------------------
#
# Rollouts in Codex 0.153.0's shapes, through the clock tests' `Rollout`. A spawned thread's
# `token_usage_record` carries its own id at `thread_id` and its parent's at `session_id`,
# as Codex writes it; `Rollout.record(session=...)` writes that line.

CX_CHILD = "0190c000-0000-7000-8000-0000000c0de9"
CX_CHILD_B = "0190c000-0000-7000-8000-0000000c0dea"
CX_GRANDCHILD = "0190c000-0000-7000-8000-0000000c0deb"


def cx_main(age=600, model="gpt-5.6-sol"):
    """A thread the user started, its one request `age` seconds before the clock tests'
    NOW."""
    from test_codex_clock import NOW as CX_NOW
    from test_codex_clock import Rollout

    return Rollout().turn("t1", CX_NOW - age - 5, model=model)


def cx_spawn(parent, tid, t, *, depth=1, forked=False):
    """Spawn `tid` from `parent` at `t`: the spawn items in the parent's rollout, and the
    child's own `Rollout`, its line 1 naming the parent. A forked child's rollout holds
    the parent's lines from before the spawn after line 1, its `session_meta` first, as
    Codex copies them; none of them is a request."""
    from moxi_sessions.api import testing as sessions_testing
    from test_codex_clock import Rollout

    earlier = list(parent.b.lines)
    parent.at(t).spawn(tid, "explore")
    meta = sessions_testing.spawn_meta(parent.tid, depth=depth, agent_path="/root/explore")
    if not forked:
        meta["forked_from_id"] = None
    child = Rollout(tid, **meta)
    if forked:
        child.b.lines[1:1] = [text for text in earlier
                              if json.loads(text).get("type") != "token_usage_record"]
    return child


def cx_request(child, parent, turn, t, model="gpt-5.6-sol"):
    """One request of a spawned thread at `t`: its record names the parent's id at
    `session_id`."""
    child.start(turn, t - 2).context(turn, t - 1.99, model)
    child.at(t - 1).user("look")
    child.record(turn, t, session=parent.tid)
    return child


def cx_read(root, tid=None, **kw):
    from test_codex_clock import NOW as CX_NOW
    from test_codex_clock import TID

    return api.last_requests("codex", TID if tid is None else tid, now=CX_NOW,
                             cache_source=None if root is None else str(root), **kw)


@pytest.fixture
def cx_root(tmp_path):
    from test_codex_clock import sessions_root

    return sessions_root(tmp_path)


def test_a_codex_thread_with_no_subagents_reads_its_clock_request(cx_root):
    main = cx_main(600)
    main.write(cx_root)
    got = cx_read(cx_root)
    assert (got.kind, got.code, got.subagents) == ("read", None, ())
    assert got.main_at == main.end() and got.newest_at == main.end()


def test_a_codex_thread_and_one_subagent_whose_records_name_the_parent(cx_root):
    from test_codex_clock import NOW as CX_NOW

    main = cx_main(600)
    child = cx_spawn(main, CX_CHILD, CX_NOW - 500)
    cx_request(child, main, "c1", CX_NOW - 300)
    main.write(cx_root)
    child.write(cx_root)
    assert json.loads(child.b.lines[-1])["payload"]["session_id"] == main.tid
    got = cx_read(cx_root)
    assert got.kind == "read" and got.main_at == main.end()
    assert got.subagents == (api.SubagentRequest(CX_CHILD, child.end()),)
    assert got.newest_at == child.end() > got.main_at, "the subagent's is the newest"
    clock_ = api.read("codex", main.tid, cache_source=str(cx_root), now=CX_NOW)
    assert clock_.code == "no-drift-record", "the clock needs a store; the times do not"


def test_a_codex_thread_with_two_and_nested_subagents_reads_each_once(cx_root):
    from test_codex_clock import NOW as CX_NOW

    main = cx_main(900)
    first = cx_spawn(main, CX_CHILD, CX_NOW - 800)
    second = cx_spawn(main, CX_CHILD_B, CX_NOW - 790)
    cx_request(first, main, "c1", CX_NOW - 700)
    grand = cx_spawn(first, CX_GRANDCHILD, CX_NOW - 650, depth=2)
    cx_request(grand, first, "g1", CX_NOW - 100)
    cx_request(second, main, "c2", CX_NOW - 400)
    for each in (main, first, second, grand):
        each.write(cx_root)
    got = cx_read(cx_root)
    assert got.kind == "read" and got.main_at == main.end()
    found = {each.agent_id: each.at for each in got.subagents}
    assert len(got.subagents) == 3
    assert found == {CX_CHILD: first.end(), CX_CHILD_B: second.end(),
                     CX_GRANDCHILD: grand.end()}
    assert got.newest_at == grand.end()


def test_a_forked_codex_subagent_carrying_the_parents_lines(cx_root):
    from test_codex_clock import NOW as CX_NOW

    main = cx_main(600)
    child = cx_spawn(main, CX_CHILD, CX_NOW - 500, forked=True)
    lines = [json.loads(text) for text in child.b.lines]
    assert lines[1]["type"] == "session_meta" and lines[1]["payload"]["id"] == main.tid
    assert lines[0]["payload"]["forked_from_id"] == main.tid
    main.write(cx_root)
    child.write(cx_root)
    got = cx_read(cx_root)
    assert got.subagents == (api.SubagentRequest(CX_CHILD, None),), "no copied request"
    cx_request(child, main, "c1", CX_NOW - 200).write(cx_root)
    assert cx_read(cx_root).subagents == (api.SubagentRequest(CX_CHILD, child.end()),)


def test_a_codex_subagent_with_no_request_and_a_main_with_none(cx_root):
    from test_codex_clock import NOW as CX_NOW
    from test_codex_clock import Rollout

    main = Rollout().start("t1", CX_NOW - 600).context("t1", CX_NOW - 599)
    child = cx_spawn(main, CX_CHILD, CX_NOW - 500)
    child.start("c1", CX_NOW - 400).context("c1", CX_NOW - 399)
    main.write(cx_root)
    child.write(cx_root)
    got = cx_read(cx_root)
    assert (got.kind, got.main_at, got.newest_at) == ("read", None, None)
    assert got.subagents == (api.SubagentRequest(CX_CHILD, None),)


def test_a_codex_model_with_no_row_still_gives_its_times(cx_root):
    from test_codex_clock import NOW as CX_NOW

    main = cx_main(600, model="codex-model-x")
    child = cx_spawn(main, CX_CHILD, CX_NOW - 500)
    cx_request(child, main, "c1", CX_NOW - 300, model="codex-model-x")
    main.write(cx_root)
    child.write(cx_root)
    assert api.read("codex", main.tid, cache_source=str(cx_root), now=CX_NOW).code == "no-row"
    got = cx_read(cx_root)
    assert (got.kind, got.main_at) == ("read", main.end())
    assert got.subagents == (api.SubagentRequest(CX_CHILD, child.end()),)


def test_a_codex_last_line_being_written_is_skipped(cx_root):
    from test_codex_clock import NOW as CX_NOW

    main = cx_main(600)
    child = cx_spawn(main, CX_CHILD, CX_NOW - 500)
    cx_request(child, main, "c1", CX_NOW - 300)
    main.write(cx_root, tail='{"timestamp": "2026-10-05T20:55:2')
    child.write(cx_root, tail='{"timestamp": "2026-10-05T20:55:2')
    got = cx_read(cx_root)
    assert (got.kind, got.main_at) == ("read", main.end())
    assert got.subagents == (api.SubagentRequest(CX_CHILD, child.end()),)


@pytest.mark.parametrize("tid, root, code", [
    ("", "here", "no-session-yet"), ("../x", "here", "bad-id"), (None, None, "no-source"),
    (None, "missing", "source-unreadable"), (None, "empty", "no-record")])
def test_a_codex_thread_that_cannot_be_looked_up_is_unknown(tmp_path, cx_root, tid, root,
                                                            code):
    where = {"here": cx_root, None: None, "missing": tmp_path / "nowhere",
             "empty": cx_root}[root]
    if root == "here":
        cx_main().write(cx_root)
    got = cx_read(where, tid)
    assert (got.kind, got.code) == ("unknown", code)
    assert (got.main_at, got.subagents) == (None, ())


def test_a_split_or_compressed_codex_rollout_is_unknown(tmp_path):
    from test_codex_clock import sessions_root

    root = sessions_root(tmp_path / "split")
    cx_main().write(root)
    cx_main().write(root, suffix="_0190c000-1111-7000-8000-00000000000a", day="2026/10/06")
    assert cx_read(root).code == "split"
    root = sessions_root(tmp_path / "zst")
    cx_main().write(root, zst=True)
    got = cx_read(root)
    assert (got.kind, got.code) == ("unknown", "compressed")


def test_a_split_or_compressed_codex_subagent_is_unknown(tmp_path):
    from test_codex_clock import NOW as CX_NOW
    from test_codex_clock import sessions_root

    for case in ("split", "compressed"):
        root = sessions_root(tmp_path / case)
        main = cx_main()
        child = cx_spawn(main, CX_CHILD, CX_NOW - 500)
        cx_request(child, main, "c1", CX_NOW - 300)
        main.write(root)
        if case == "split":
            child.write(root)
            child.write(root, suffix="_0190c000-1111-7000-8000-00000000000b",
                        day="2026/10/06")
        else:
            child.write(root, zst=True)
        got = cx_read(root)
        assert (got.kind, got.code) == ("unknown", case), case
        assert CX_CHILD in got.reason


def test_an_unreadable_codex_rollout_is_unknown(cx_root, monkeypatch):
    from test_codex_clock import NOW as CX_NOW

    main = cx_main()
    child = cx_spawn(main, CX_CHILD, CX_NOW - 500)
    cx_request(child, main, "c1", CX_NOW - 300)
    main_path, child_path = main.write(cx_root), child.write(cx_root)
    with monkeypatch.context() as fake:
        deny_reading(fake, main_path)
        got = cx_read(cx_root)
        assert (got.kind, got.code) == ("unknown", "unreadable")
    deny_reading(monkeypatch, child_path)
    got = cx_read(cx_root)
    assert got.kind == "unknown" and got.code in ("unreadable", "subagents-unreadable")
    assert CX_CHILD in got.reason


def test_a_codex_scan_that_reaches_the_limit_is_unknown(tmp_path, monkeypatch):
    from test_codex_clock import NOW as CX_NOW
    from test_codex_clock import Rollout, sessions_root

    root = sessions_root(tmp_path / "main")
    main = Rollout().start("t1", CX_NOW - 100)
    for _n in range(300):
        main.item("reasoning", CX_NOW - 99, summary=["y" * 200])
    main.write(root)
    with monkeypatch.context() as fake:
        fake.setattr(clock, "CLOCK_SCAN_LIMIT", 4096)
        got = cx_read(root)
    assert (got.kind, got.code) == ("unknown", "scan-limit")
    root = sessions_root(tmp_path / "child")
    main = cx_main()
    child = cx_spawn(main, CX_CHILD, CX_NOW - 500)
    cx_request(child, main, "c1", CX_NOW - 300)
    for _n in range(300):
        child.item("reasoning", CX_NOW - 299, summary=["y" * 200])
    main.write(root)
    child.write(root)
    monkeypatch.setattr(clock, "CLOCK_SCAN_LIMIT", 8192)
    assert main.b.path.stat().st_size < 8192
    got = cx_read(root)
    assert (got.kind, got.code) == ("unknown", "scan-limit")
    assert CX_CHILD in got.reason


@pytest.mark.parametrize("whose", ["main", "subagent"])
def test_a_codex_request_with_no_time_or_a_future_one_is_unknown(cx_root, whose):
    from test_codex_clock import NOW as CX_NOW

    for stamp, code in (("not a time", "no-stamp"), (None, "future-stamp")):
        main = cx_main()
        child = cx_spawn(main, CX_CHILD, CX_NOW - 500)
        cx_request(child, main, "c1", CX_NOW - 300 if whose == "main" or stamp else
                   CX_NOW + 3600)
        target = main if whose == "main" else child
        if stamp is not None:
            target.edit_last("token_usage_record", timestamp=stamp)
        elif whose == "main":
            main.record("t9", CX_NOW + 3600)
        main.write(cx_root)
        child.write(cx_root)
        got = cx_read(cx_root)
        assert (got.kind, got.code) == ("unknown", code), (whose, code)


@pytest.mark.parametrize("whose", ["main", "subagent"])
def test_a_codex_line_the_reader_does_not_recognise_is_unknown(cx_root, whose):
    from test_codex_clock import NOW as CX_NOW

    main = cx_main()
    child = cx_spawn(main, CX_CHILD, CX_NOW - 500)
    cx_request(child, main, "c1", CX_NOW - 300)
    target = main if whose == "main" else child
    target.add("brand_new_kind", CX_NOW - 100, {"what": "is this"})
    main.write(cx_root)
    child.write(cx_root)
    got = cx_read(cx_root)
    assert (got.kind, got.code) == ("unknown", "unrecognised")


def test_a_codex_main_that_is_not_its_whole_history_or_has_no_own_request(tmp_path):
    from test_codex_clock import NOW as CX_NOW
    from test_codex_clock import OTHER, Rollout, sessions_root

    root = sessions_root(tmp_path / "forked")
    Rollout(forked_from_id=OTHER).turn("t1", CX_NOW - 600).write(root)
    assert cx_read(root).code == "not-whole"
    root = sessions_root(tmp_path / "other-key")
    main = Rollout().start("t1", CX_NOW - 600).context("t1", CX_NOW - 599)
    main.record("t1", CX_NOW - 500, session=OTHER).write(root)
    assert cx_read(root).code == "not-own"
    root = sessions_root(tmp_path / "older")
    old = Rollout(cli_version="0.146.0").start("t1", CX_NOW - 600)
    old.at(CX_NOW - 500).request()
    old.write(root)
    assert cx_read(root).code == "older-harness"


def test_a_codex_spawn_sessions_does_not_read_is_unknown(cx_root):
    from test_codex_clock import NOW as CX_NOW

    main = cx_main()
    main.at(CX_NOW - 500).item("function_call", id="fc_1", name="spawn_agent",
                               namespace="collaboration", call_id="call_1",
                               arguments=json.dumps({"task_name": "explore"}))
    main.write(cx_root)
    got = cx_read(cx_root)
    assert (got.kind, got.code) == ("unknown", "subagents-unreadable")


def test_a_codex_subagent_that_is_not_found_is_unknown(cx_root):
    from test_codex_clock import NOW as CX_NOW

    main = cx_main()
    child = cx_spawn(main, CX_CHILD, CX_NOW - 500)
    cx_spawn(main, CX_CHILD_B, CX_NOW - 490)          # its rollout is never written
    cx_request(child, main, "c1", CX_NOW - 300)
    main.write(cx_root)
    child.write(cx_root)
    got = cx_read(cx_root)
    assert (got.kind, got.code) == ("unknown", "subagents-unreadable")
    assert CX_CHILD_B in got.reason
