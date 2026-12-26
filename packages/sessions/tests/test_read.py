"""The reads over one source: `records`, `records_back`, `last_request`, `records_since`
and `window`, on Claude Code transcripts, Codex rollouts and OpenCode databases built by
the test kit."""

from __future__ import annotations

import base64
import hashlib
import json
import os
from dataclasses import replace
from pathlib import Path

import pytest

from moxi import files
from moxi_sessions import claude, cli, codex, locate
from moxi_sessions.errors import Unreadable
from moxi_sessions.opencode import MissingSession
from moxi_sessions import read as read_module
from moxi_sessions.read import (
    CURSOR_VERSION, last_request, last_turn_title, records, records_back, records_since,
    typed_title, window)
from moxi_sessions.shape import UNKNOWN, to_json
from moxi_sessions.source import Source
from moxi_sessions.testing import ClaudeTranscript, CodexRollout, OpenCodeDb
from moxi_sessions.testing.claude import usage
from moxi_sessions.testing.codex import CONTEXT_WINDOW, token_usage

from test_cut_read import AT, SESSION_A, SESSION_B, claude_session, cut, own_roots


# --- helpers -------------------------------------------------------------------------------

def plain(record, *, line: bool = True) -> str:
    """A record as sortable text; without `line`, its `at` keeps the offset alone, as a
    backward read gives it."""
    data = to_json(record)
    if not line and "line" in data.get("at", {}):
        data["at"] = {**data["at"], "line": None}
    return json.dumps(data, sort_keys=True, default=str)


def plains(recs, *, line: bool = True) -> list[str]:
    return [plain(r, line=line) for r in recs]


def requests(recs) -> list:
    return [r for r in recs if r.kind == "request"]


def agree_but_provider(back, forward) -> None:
    """A backward read's records are the forward read's, except that a request's provider
    may be `UNKNOWN` where the backward read cannot know it; a provider it gives is the
    forward read's."""
    given = {r.request_id: r.provider for r in requests(forward)}
    for r in requests(back):
        assert r.provider is UNKNOWN or r.provider == given[r.request_id], r
    blank = [replace(r, provider=UNKNOWN) if r.kind == "request" else r
             for r in back]
    blank_forward = [replace(r, provider=UNKNOWN) if r.kind == "request" else r
                     for r in forward]
    assert sorted(plains(blank, line=False)) == sorted(plains(blank_forward, line=False))


def claude_source(t: ClaudeTranscript) -> Source:
    return Source("claude", str(t.path), t.session_id, t.agent_id)


def codex_source(r: CodexRollout) -> Source:
    return Source("codex", str(r.path), r.thread_id)


def every_claude_line(t: ClaudeTranscript) -> ClaudeTranscript:
    """A transcript with a line of every kind the builder writes."""
    t.other("file-history-snapshot", messageId="m0", snapshot={})
    t.user("read the notes")
    req = t.request(usage_block=usage(input_tokens=3, cache_read=900, output=40))
    req.thinking("which file?")
    call = req.tool_use("Read", {"file_path": "/work/project/notes.md"})
    t.tool_result(call, "the notes")
    call2 = req.tool_use("Bash", {"command": "ls"})
    t.other("attachment", attachment={"type": "x"})
    t.tool_result(call2, "a b", is_error=False)
    # A `promptId` nested in a tool's result names no turn of this transcript.
    t.tool_result(call2, "c", toolUseResult={"promptId": "a-nested-prompt"})
    req.text("read them")
    t.assistant("done", usage=usage(output=12))
    t.turn_duration()
    t.title("A title")
    t.title("An ai title", ai=True)
    t.user("again", isMeta=True)
    t.synthetic()
    t.compaction()
    t.assistant("no ids", request_id=None)
    t.assistant("a side line").block({"type": "text", "text": "side"}, isSidechain=True)
    t.add_raw("{not json")
    t.add_raw("[1, 2]")
    t.add({"type": "assistant", "message": "not an object", "sessionId": t.session_id})
    t.assistant("no usage", usage=None)
    t.system("local_command", content="ls")
    t.user("third")
    t.assistant("last")
    return t


def every_codex_line(r: CodexRollout) -> CodexRollout:
    """A rollout with a line of every kind the builder writes."""
    r.settings(provider="openai")
    r.world_state()
    r.turn()
    r.user("read the notes")
    r.reasoning()
    call = r.tool_call("exec", "cat notes.md")
    r.tool_output(call, "the notes")
    r.request(token_usage(input_tokens=1200, cached=1000, output=40))
    r.request(token_usage(input_tokens=1300, cached=1200, output=5))
    r.assistant("done")
    r.token_count(info=None)
    r.turn_end()
    r.turn(model="codex-model-y")
    r.request()
    r.compaction("compacted")
    r.compaction("context_compacted")
    r.compaction("compaction")
    r.abort()
    r.rollback()
    r.add_raw("{not json")
    r.turn()
    r.request()
    r.settings(provider="other-provider")
    r.request()
    r.turn_end()
    return r


@pytest.fixture
def projects(tmp_path) -> Path:
    return tmp_path / "projects"


@pytest.fixture
def codex_root(tmp_path) -> Path:
    return tmp_path / "codex" / "sessions"


@pytest.fixture
def db(tmp_path) -> OpenCodeDb:
    return OpenCodeDb(tmp_path / "opencode")


# --- records -------------------------------------------------------------------------------

def test_records_are_the_mappings_own_forward_read(projects, codex_root):
    t = every_claude_line(ClaudeTranscript(projects))
    t.write()
    got = list(records(claude_source(t)))
    assert plains(got) == plains(claude.read_records(t.path, session_id=t.session_id))
    r = every_codex_line(CodexRollout(codex_root))
    r.write()
    got = list(records(codex_source(r), kinds={"request", "limits"}))
    assert plains(got) == plains(codex.read_records(r.path, session_id=r.thread_id,
                                                    kinds={"request", "limits"}))


def test_records_come_with_the_header_from_the_files_head(projects, codex_root):
    t = ClaudeTranscript(projects, cwd="/work/here", version="2.1.314", entrypoint="sdk-cli")
    t.user()
    t.assistant()
    t.write()
    with records(claude_source(t)) as read:
        assert read.header.cwd == "/work/here"
        assert read.header.entrypoint == "sdk-cli"
        assert len(list(read)) == 3
    r = CodexRollout(codex_root, source="vscode")
    r.turn()
    r.request()
    r.write()
    header = records(codex_source(r)).header
    assert header.codex_source == "vscode" and header.version == "0.153.0"
    assert header.session_id == r.thread_id


def test_a_rollout_of_codex_0_172_0_shows_every_line_as_recognised(codex_root):
    """The rows the Sessions page shows (`view.whole`) and the session's facts: Codex
    0.172.0's new lines are records like any other, and its new line-1 keys are listed."""
    from moxi_sessions import view

    r = CodexRollout(codex_root, cli_version="0.172.0",
                     meta_fields={"creator_user_id": "user-made-up-1",
                                  "creator_account_id": "acct-made-up-1"})
    r.turn()
    r.additional_tools()
    r.item("configuration_update", reasoning={"effort": "high"})
    r.line("retained_context", {"type": "verified_answer", "question_id": "q-1"})
    r.user("go")
    r.request()
    r.turn_end()
    r.write()
    shown = view.whole(codex_source(r))
    rows = list(shown.rows)
    assert {row.get("raw_kind") for row in rows if row["kind"] == "other"} == {
        "response_item/additional_tools", "response_item/configuration_update",
        "retained_context"}
    assert all(row.get("recognised") is not False for row in rows)
    assert not any("Unrecognised record" in line for row in rows for line in view.lines(row))
    header = shown.header_of()
    assert header.meta["unlisted_keys"] == () and header.version == "0.172.0"
    assert "acct-made-up-1" not in json.dumps(rows)


def test_an_unreadable_source_raises_unreadable_never_an_empty_read(tmp_path, codex_root):
    with pytest.raises(Unreadable) as missing:
        records(Source("claude", str(tmp_path / "gone.jsonl"), "s"))
    assert "cannot be read" in missing.value.reason
    zst = codex_root / "2026" / "10" / "30" / "rollout-x.jsonl.zst"
    zst.parent.mkdir(parents=True)
    zst.write_bytes(b"\x28\xb5\x2f\xfd")
    for read in (records, records_back, last_request, records_since, window):
        with pytest.raises(Unreadable, match="zstd"):
            read(Source("codex", str(zst), "t"))


def test_a_source_read_has_no_listed_size_bound_but_a_listing_entry_does(projects):
    class Entry:
        def __init__(self, source, size):
            self.source, self.size = source, size

    t = ClaudeTranscript(projects)
    t.user()
    t.assistant("first")
    t.write()
    listed = Entry(claude_source(t), t.path.stat().st_size)
    t.assistant("written after the listing")
    t.flush()
    assert len(requests(records(claude_source(t)))) == 2
    assert len(requests(records(listed))) == 1
    assert len(requests(records_back(listed))) == 1
    assert last_request(listed).request.request_id == requests(records(listed))[0].request_id


def test_opencode_records_read_the_session_in_one_snapshot(db):
    s = db.session(title="the title")
    s.user()
    a = s.assistant()
    a.step(input_tokens=5, output=3, text="hi")
    a.complete()
    path = db.write()
    with records(Source("opencode", str(path), s.id)) as read:
        assert read.header.title == "the title"
        kinds = [r.kind for r in read]
    assert "request" in kinds and kinds[0] == "message"
    with pytest.raises(MissingSession):
        records(Source("opencode", str(path), "ses_missing"))
    with pytest.raises(ValueError):
        records(Source("opencode", str(path), None))


def test_an_opencode_header_needs_only_the_session_table(db):
    """A caller that reads only the header (a session row's model, say) reads a database
    whose part table is gone; asking for the records then raises."""
    import sqlite3

    s = db.session(title="the title")
    s.user()
    path = db.write()
    conn = sqlite3.connect(path)
    conn.execute("DROP TABLE part")
    conn.commit()
    conn.close()
    read = records(Source("opencode", str(path), s.id))
    try:
        assert read.header.title == "the title"
        with pytest.raises(Unreadable, match="no `part` table"):
            list(read)
    finally:
        read.close()


# --- records_back --------------------------------------------------------------------------

def test_a_backward_read_gives_the_forward_records_newest_first(projects):
    t = every_claude_line(ClaudeTranscript(projects))
    t.write()
    src = claude_source(t)
    forward = list(records(src))
    back = records_back(src)
    got = list(back)
    assert back.ended == "start"
    assert sorted(plains(got, line=False)) == sorted(plains(forward, line=False))
    # One request per key, newest first, with the forward read's values and `final`.
    assert [r.request_id for r in requests(got)] == \
        [r.request_id for r in reversed(requests(forward))]
    assert plains(requests(got), line=False) == \
        plains(reversed(requests(forward)), line=False)
    offsets = [r.at["offset"] for r in got if r.kind != "request"]
    assert offsets == sorted(offsets, reverse=True)


def test_a_request_keyed_by_its_line_number_keeps_the_forward_key(projects):
    t = ClaudeTranscript(projects)
    t.user()
    t.add({"type": "assistant", "sessionId": t.session_id, "timestamp": "2026-10-30T10:00Z",
           "message": {"role": "assistant", "model": "m", "content": [],
                       "usage": usage()}})
    t.assistant("after")
    t.write()
    forward = requests(records(claude_source(t)))
    back = requests(records_back(claude_source(t)))
    assert forward[0].request_id == "line:2"
    assert back[1].request_id == "line:2" and back[1].at == {"line": 2,
                                                             "offset": t.offset(2)}
    assert back[0].at["line"] is None


def test_a_backward_codex_read_maps_each_turn_from_its_own_start(codex_root):
    for version in ("0.153.0", "0.146.0"):
        r = every_codex_line(CodexRollout(codex_root / version, cli_version=version))
        r.write()
        src = codex_source(r)
        forward = list(records(src))
        back = records_back(src)
        got = list(back)
        assert back.ended == "start"
        agree_but_provider(got, forward)
        assert [r.request_id for r in requests(got)] == \
            [r.request_id for r in reversed(requests(forward))]
        with_head = records_back(src, read_head=True)
        rest = list(with_head)
        assert [m.marker for m in with_head.first] == ["session_meta"]
        assert len(rest) == len(got) - 1


def test_a_legacy_codex_backward_read_keeps_the_repeat_rule_across_turns(codex_root):
    r = CodexRollout(codex_root, cli_version="0.145.0")
    r.turn()
    r.request()
    r.turn()
    r.token_count(info=r.info)                 # a repeat of the turn before's reading
    r.request(token_usage(input_tokens=7, output=1))
    r.write()
    forward = requests(records(codex_source(r)))
    back = requests(records_back(codex_source(r), kinds={"request"}))
    assert [q.request_id for q in back] == [q.request_id for q in reversed(forward)]
    assert len(back) == 2


def test_a_backward_read_with_kinds_gives_the_same_records_as_a_whole_one(projects,
                                                                          codex_root):
    t = every_claude_line(ClaudeTranscript(projects))
    t.write()
    r = every_codex_line(CodexRollout(codex_root))
    r.write()
    for src in (claude_source(t), codex_source(r)):
        whole = list(records_back(src))
        for kinds in ({"request"}, {"limits"}, {"marker"}, {"request", "message"}):
            assert plains(records_back(src, kinds=kinds)) == \
                plains(x for x in whole if x.kind in kinds)


def test_a_backward_read_stopped_by_its_limit_says_so(projects):
    t = ClaudeTranscript(projects)
    for n in range(20):
        t.user(f"turn {n}")
        t.assistant(f"answer {n}")
    t.write()
    back = records_back(claude_source(t), block=512, limit=1024)
    got = list(back)
    assert back.ended == "limit" and 0 < len(got) < 60
    # Lines cut off from the line that names their turn have no turn.
    assert got[-1].turn_id is UNKNOWN or got[-1].raw_kind == "user"


def test_an_unterminated_last_line_that_does_not_decode_is_malformed(projects):
    t = ClaudeTranscript(projects)
    t.user()
    t.add_raw('{"type": "assistant", "mess')
    t.write(terminated=False)
    first = next(iter(records_back(claude_source(t))))
    assert first.kind == "malformed" and first.unterminated is True


def test_opencode_records_back_is_the_exact_reverse_with_line_one_as_first(db):
    s = db.session()
    s.user("one")
    a = s.assistant()
    a.step(input_tokens=5, output=3)
    a.complete()
    s.user("two")
    path = db.write()
    src = Source("opencode", str(path), s.id)
    forward = plains(records(src))
    back = records_back(src)
    assert plains(back) == list(reversed(forward)) and back.ended == "start"
    headed = records_back(src, read_head=True)
    assert [r.kind for r in headed.first] == ["message"]
    assert plains(headed) == list(reversed(forward))[:-1]


# --- last_request --------------------------------------------------------------------------

def test_last_request_on_a_built_subagent_file_is_its_newest_request(projects):
    t = ClaudeTranscript(projects)
    t.user()
    t.assistant("main")
    sub = t.subagent("a0190b00000000aa")
    sub.user("do it")
    sub.assistant("first", usage=usage(input_tokens=5))
    newest = sub.assistant("second", usage=usage(input_tokens=9))
    t.write()
    got = last_request(claude_source(sub))
    assert got.request.request_id == newest.request_id
    assert got.request.sidechain is True and got.request.agent_id == "a0190b00000000aa"
    assert got.header.labels["agent_type"] == "general-purpose"


def test_last_request_on_a_main_transcript_passes_over_sidechain_and_synthetic(projects):
    t = ClaudeTranscript(projects)
    t.user()
    own = t.assistant("own", usage=usage(input_tokens=100))
    t.request().text("inline subagent", isSidechain=True)
    t.synthetic()
    t.write()
    src = claude_source(t)
    assert last_request(src).request.request_id == own.request_id
    assert last_request(src, synthetic=True).request.synthetic is True
    assert last_request(src).request.input_tokens == 100 + 10 + 0


#: A tool result long enough that decoding it is the read's whole cost (about 300 KB).
BIG = "y" * 300_000


def full_decode_answer(src, *, synthetic=False):
    """What last_request answers, worked out from a backward read that decodes every
    line: the newest own-chain request, synthetic ones passed over."""
    for record in records_back(src):
        if record.kind != "request":
            continue
        if src.agent_id is None and record.sidechain is True:
            continue
        if record.synthetic is True and not synthetic:
            continue
        return record
    return None


def big_decodes(monkeypatch):
    """Count the decodes of a line at least as long as BIG."""
    seen = []
    real = claude.parse_line
    real_records = claude.line_records

    def parse(line):
        if len(line) >= len(BIG):
            seen.append("parse")
        return real(line)

    def line_records(raw, **kw):
        if len(raw) >= len(BIG):
            seen.append("records")
        return real_records(raw, **kw)

    monkeypatch.setattr(claude, "parse_line", parse)
    monkeypatch.setattr(claude, "line_records", line_records)
    return seen


def test_last_request_with_a_long_tool_result_last_skips_it_and_answers_the_same(
        projects, monkeypatch):
    t = ClaudeTranscript(projects)
    t.user("go")
    call = t.request()
    call.text("reading")
    call.tool_use("Read", {"file_path": "/work/big.txt"}, call_id="toolu_big")
    t.tool_result("toolu_big", BIG)
    t.write()
    src = claude_source(t)
    want = full_decode_answer(src)
    assert want is not None and want.request_id == call.request_id
    seen = big_decodes(monkeypatch)
    got = last_request(src)
    assert seen == []
    assert plain(got.request) == plain(want) and got.ended is None


def test_last_request_after_a_long_tool_result_answers_the_same(projects):
    """The request after the tool result takes its turn from that line, so the line
    is read; the answer is the full decode's, its turn and `final` included."""
    t = ClaudeTranscript(projects)
    t.user("go")
    call = t.request()
    call.tool_use("Read", {"file_path": "/work/big.txt"}, call_id="toolu_big")
    t.tool_result("toolu_big", BIG)
    after = t.assistant("read it", usage=usage(input_tokens=7))
    t.tool_result("toolu_none", "small")
    t.write()
    src = claude_source(t)
    want = full_decode_answer(src)
    assert want.request_id == after.request_id
    got = last_request(src)
    assert plain(got.request) == plain(want)
    assert got.request.turn_id == want.turn_id and want.turn_id is not UNKNOWN


@pytest.mark.parametrize("tail", [
    "a long tool result, then a malformed long line",
    "a malformed long line that names a turn, then a request",
    "two long results in two turns, with a turn's end between",
])
def test_last_request_over_long_and_malformed_lines_answers_as_a_full_decode(
        projects, tail):
    t = ClaudeTranscript(projects)
    t.user("go")
    t.assistant("first", usage=usage(input_tokens=3))
    if tail.startswith("a long tool result"):
        t.tool_result("toolu_a", BIG)
        t.add_raw('{"type":"user","promptId":"prompt-x","message":' + '"' + BIG)
    elif tail.startswith("a malformed"):
        t.add_raw('{"type":"user","promptId":"prompt-x","message":' + '"' + BIG)
        t.assistant("second", usage=usage(input_tokens=5))
    else:
        t.tool_result("toolu_a", BIG)
        t.assistant("second", usage=usage(input_tokens=5))
        t.add_raw(json.dumps({"type": "system", "subtype": "turn_duration",
                              "durationMs": 10}))
        t.user("again")
        t.tool_result("toolu_b", BIG)
    t.write()
    src = claude_source(t)
    want = full_decode_answer(src)
    got = last_request(src)
    assert plain(got.request) == plain(want)


@pytest.mark.parametrize("seed", range(40))
def test_filtered_backward_reads_answer_as_full_decodes_over_mixed_lines(projects, seed):
    """Random runs of long and short tool results, requests, sidechain and synthetic
    ones, malformed lines, a turn's end and new prompts: last_request and a backward
    read kept to requests give what a read decoding every line gives."""
    import random

    rng = random.Random(seed)
    long = "z" * 6000                          # past the head-first length
    t = ClaudeTranscript(projects, session_id=f"0190b000-0000-7000-8000-{seed:012d}")
    for n in range(rng.randint(1, 14)):
        pick = rng.randrange(9)
        if pick == 0:
            t.user(f"prompt {n}")
        elif pick == 1:
            t.tool_result(f"toolu_{n}", long + "x" * rng.randrange(50))
        elif pick == 2:
            t.tool_result(f"toolu_{n}", "short")
        elif pick in (3, 4):
            t.assistant(f"answer {n}", usage=usage(input_tokens=n))
        elif pick == 5:
            t.request().text("inline subagent", isSidechain=True)
        elif pick == 6:
            t.synthetic()
        elif pick == 7:
            t.add_raw(rng.choice([
                '{"type":"user","promptId":"prompt-m%d","message":"%s' % (n, long),
                '{"type":"assistant","message":{"usage":' + long,
                '{"type":"user","promptId":"prompt-v%d","message":"%s"}' % (n, long)]))
        else:
            t.add_raw(json.dumps({"type": "system", "subtype": "turn_duration",
                                  "durationMs": n}))
    t.write(terminated=rng.random() < 0.8)
    src = claude_source(t)
    for synthetic in (False, True):
        want = full_decode_answer(src, synthetic=synthetic)
        got = last_request(src, synthetic=synthetic).request
        assert (got is None) == (want is None)
        if want is not None:
            assert plain(got) == plain(want)
    every = [r for r in records_back(src) if r.kind == "request"]
    assert plains(records_back(src, kinds={"request"})) == plains(every)


def test_last_request_says_how_a_read_that_found_none_ended(projects):
    t = ClaudeTranscript(projects)
    t.user()
    t.write()
    got = last_request(claude_source(t))
    assert got.request is None and got.ended == "start"
    for n in range(10):
        t.user("x" * 200)
    t.flush()
    t2 = ClaudeTranscript(projects, session_id="0190b000-0000-7000-8000-00000000c1a1")
    t2.assistant("old")
    for n in range(10):
        t2.user("x" * 200)
    t2.write()
    got = last_request(claude_source(t2), limit=600, block=200)
    assert got.request is None and got.ended == "limit"


def test_codex_last_request_carries_its_turns_model_and_provider(codex_root):
    r = CodexRollout(codex_root, provider="first")
    r.turn(model="model-a")
    r.request()
    r.turn(model="model-b")
    newest = r.request()
    r.write()
    got = last_request(codex_source(r))
    assert got.request.request_id == newest
    assert got.request.model == "model-b" and got.request.context_window == CONTEXT_WINDOW
    # A settings line before the newest turn is out of the backward read's reach, so the
    # provider is not known; a settings line in the newest turn names it.
    assert got.request.provider is UNKNOWN
    r.turn(model="model-c")
    r.settings(provider="second")
    newest = r.request()
    r.write()
    got = last_request(codex_source(r))
    assert got.request.request_id == newest and got.request.provider == "second"


def test_codex_last_request_in_the_first_turn_carries_line_1s_provider(codex_root):
    r = CodexRollout(codex_root, provider="first")
    r.turn(model="model-a")
    newest = r.request()
    r.write()
    got = last_request(codex_source(r))
    assert got.request.request_id == newest and got.request.provider == "first"


def test_a_backward_codex_read_never_gives_a_provider_the_forward_read_does_not(
        codex_root):
    """A settings line in an earlier turn sets the provider of every later request. A
    backward read that has not met it in order gives `UNKNOWN`, never line 1's."""
    r = CodexRollout(codex_root, provider="first")
    r.turn()
    r.settings(provider="azure")
    r.request()
    r.turn()                     # a new turn; its run starts after the settings line
    newest = r.request()
    r.write()
    src = codex_source(r)
    forward = requests(records(src))
    back = requests(records_back(src, kinds={"request"}))
    assert [q.provider for q in forward] == ["azure", "azure"]
    assert [(q.request_id, q.provider) for q in back] == [
        (newest, UNKNOWN), (forward[0].request_id, "azure")]
    agree_but_provider(back, forward)
    got = last_request(src)
    assert got.request.request_id == newest and got.request.provider is UNKNOWN


def test_opencode_last_request_leaves_an_open_step_out(db):
    s = db.session()
    s.user()
    a = s.assistant()
    start, _ = a.step(input_tokens=5, output=3)
    a.step_start()
    path = db.write()
    got = last_request(Source("opencode", str(path), s.id))
    assert got.request.request_id == start and got.request.final is True
    assert got.ended is None and got.header.session_id == s.id


# --- records_since: files ------------------------------------------------------------------

def cursor_of(obj: dict) -> str:
    return base64.urlsafe_b64encode(json.dumps(obj).encode()).rstrip(b"=").decode()


def open_cursor(cursor: str) -> dict:
    return json.loads(base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)))


def test_reads_in_batches_give_every_record_once_and_requests_again(projects, codex_root):
    t = every_claude_line(ClaudeTranscript(projects))
    t.write()
    r = every_codex_line(CodexRollout(codex_root))
    r.write()
    for src in (claude_source(t), codex_source(r)):
        whole = records_since(src)
        assert whole.complete and not whole.reset
        cursor, got, final = None, [], {}
        while True:
            batch = records_since(src, cursor, max_bytes=1)
            if not batch.records and batch.cursor == cursor:
                break
            cursor = batch.cursor
            for rec in batch.records:
                if rec.kind == "request":
                    final[rec.request_id] = rec
                else:
                    got.append(rec)
            for key in batch.closed:
                final[key] = replace(final[key], final=True)
        assert plains(got) == plains(x for x in whole.records if x.kind != "request")
        assert sorted(plains(final.values())) == sorted(plains(requests(whole.records)))


def test_a_claude_batch_names_each_prompt_its_lines_moved_to(projects, codex_root):
    t = ClaudeTranscript(projects)
    t.user("read the notes")
    first = t.prompt_id
    req = t.request()
    call = req.tool_use("Read")
    t.tool_result(call, "x" * (claude.HEAD_FIRST * 2))          # read by its head
    t.tool_result(call, "y", toolUseResult={"promptId": "a-nested-prompt"})
    t.user("/exit")                                              # drew no request
    last = t.prompt_id
    t.write()
    src = claude_source(t)
    for kinds in (None, {"request"}, {"request", "limits", "marker"}):
        assert records_since(src, kinds=kinds).prompt_ids == (first, last), kinds
    cursor = records_since(src, kinds={"request"}).cursor

    t.tool_result(call, "late")                                  # still the last prompt
    t.user("back", prompt_id=first)
    t.user("one more")
    newest = t.prompt_id
    t.flush()
    batch = records_since(src, cursor, kinds={"request"})
    assert batch.prompt_ids == (first, newest)
    named, cursor = [], None
    while True:
        batch = records_since(src, cursor, kinds={"request"}, max_bytes=1)
        if batch.cursor == cursor:
            break
        named.extend(batch.prompt_ids)
        cursor = batch.cursor
    assert named == [first, last, first, newest]

    r = every_codex_line(CodexRollout(codex_root))
    r.write()
    assert records_since(codex_source(r)).prompt_ids == ()


def test_a_claude_request_split_by_tool_results_comes_back_once_per_new_line(projects):
    t = ClaudeTranscript(projects)
    t.user()
    t.write()
    src = claude_source(t)
    cursor = records_since(src).cursor
    req = t.request()
    steps = []
    call = req.tool_use("Read")
    steps.append("own")
    t.tool_result(call)
    steps.append("result")
    call = req.tool_use("Bash")
    steps.append("own")
    t.tool_result(call)
    steps.append("result")
    req.text("done")
    steps.append("own")
    t.assistant("next request")
    steps.append("next")
    lines = t.lines[:]
    t.lines = lines[:1]
    for n, step in enumerate(steps, start=2):
        t.lines = lines[:n]
        t.flush()
        batch = records_since(src, cursor)
        cursor = batch.cursor
        got = [(x.kind, getattr(x, "request_id", None)) for x in batch.records]
        if step == "own":
            assert got[-1] == ("request", req.request_id)
            assert batch.records[-1].final is False
            assert [k for k, _ in got[:-1]] in (["tool_call"], ["message"])
            assert batch.closed == ()
        elif step == "result":
            assert got == [("tool_result", None)] and batch.closed == ()
        else:
            assert batch.closed == (req.request_id,)
            assert req.request_id not in [key for _, key in got]


def test_a_request_yielded_final_is_never_also_named_closed(projects, codex_root, db):
    # Claude: a request left open, then a line of another request, then the first one's
    # line again (inline subagent lines of old versions interleave like this).
    t = ClaudeTranscript(projects)
    t.user()
    a = t.request()
    a.text("a, first line")
    t.write()
    src = claude_source(t)
    cursor = records_since(src).cursor
    b = t.request()
    b.text("b")
    a.text("a, again")
    t.assistant("c")
    t.flush()
    batch = records_since(src, cursor)
    yielded = {r.request_id: r.final for r in requests(batch.records)}
    assert yielded[a.request_id] is True
    assert a.request_id not in batch.closed
    # Codex: every request is final and nothing is closed.
    r = CodexRollout(codex_root)
    r.turn()
    r.request()
    r.write()
    first = records_since(codex_source(r))
    r.request()
    r.flush()
    batch = records_since(codex_source(r), first.cursor)
    assert all(q.final for q in requests(first.records + batch.records))
    assert first.closed == batch.closed == ()
    # OpenCode: an open step comes again whole, final, once it finishes; closed stays
    # empty.
    s = db.session()
    s.user()
    m = s.assistant()
    start = m.step_start()
    path = db.write()
    src = Source("opencode", str(path), s.id)
    first = records_since(src)
    assert [q.final for q in requests(first.records)] == [False]
    m.step_finish(input_tokens=4, output=2)
    db.write()
    batch = records_since(src, first.cursor)
    assert [(q.request_id, q.final) for q in requests(batch.records)] == [(start, True)]
    assert batch.closed == ()


def test_a_file_under_4_kib_that_grows_is_not_a_rewrite(projects):
    t = ClaudeTranscript(projects)
    t.user("hi")
    t.write()
    assert t.path.stat().st_size < 4096
    src = claude_source(t)
    first = records_since(src)
    assert open_cursor(first.cursor)["fp_len"] == t.path.stat().st_size
    for n in range(30):
        t.assistant(f"answer {n}")
    t.flush()
    assert t.path.stat().st_size > 4096
    batch = records_since(src, first.cursor)
    assert batch.reset is False
    assert [x.kind for x in batch.records][:1] == ["message"]
    assert all(x.at["line"] > 1 for x in batch.records)
    assert open_cursor(batch.cursor)["fp_len"] == 4096


def test_a_rewritten_file_reads_from_the_start_with_a_reset(projects):
    t = ClaudeTranscript(projects)
    t.user("hi")
    t.assistant("there")
    t.write()
    src = claude_source(t)
    cursor = records_since(src).cursor
    # Other bytes at the start, file as long or longer: the fingerprint tells.
    t.path.write_bytes(t.path.read_bytes().replace(b"hi", b"ho") + b"\n")
    batch = records_since(src, cursor)
    assert batch.reset and batch.records[0].at["line"] == 1
    # A shorter file.
    cursor = batch.cursor
    t.path.write_bytes(t.path.read_bytes()[: t.offset(2)])
    batch = records_since(src, cursor)
    assert batch.reset and [x.at["line"] for x in batch.records] == [1]
    # Another file at the path: a sibling replaces it, so the two inodes differ.
    cursor = batch.cursor
    before = t.path.stat()
    sibling = t.path.with_name(t.path.name + ".new")
    sibling.write_bytes(t.path.read_bytes())
    os.replace(sibling, t.path)
    after = t.path.stat()
    assert (after.st_dev, after.st_ino) != (before.st_dev, before.st_ino)
    assert records_since(src, cursor).reset


def test_nothing_new_reads_nothing_and_hands_the_cursor_back(projects):
    t = ClaudeTranscript(projects)
    t.user()
    t.assistant()
    t.write()
    src = claude_source(t)
    first = records_since(src)
    assert first.header.cwd == "/work/project"
    again = records_since(src, first.cursor)
    assert again.records == () and again.cursor == first.cursor
    assert again.header is None and not again.reset and again.complete


def test_an_unterminated_last_line_is_left_for_the_next_call(projects):
    t = ClaudeTranscript(projects)
    t.user()
    t.assistant("being written")
    t.write(terminated=False)
    src = claude_source(t)
    first = records_since(src)
    assert [x.at["line"] for x in first.records] == [1] and first.complete
    assert records_since(src, first.cursor).records == ()
    t.assistant("next")
    t.flush()
    batch = records_since(src, first.cursor)
    assert {x.at["line"] for x in batch.records} == {2, 3}


def test_max_bytes_bounds_a_call_but_always_reads_a_line(projects):
    t = ClaudeTranscript(projects)
    for n in range(3):
        t.user(f"line {n}")
    t.write()
    src = claude_source(t)
    batch = records_since(src, max_bytes=1)
    assert [x.at["line"] for x in batch.records] == [1] and not batch.complete
    batch = records_since(src, batch.cursor, max_bytes=t.offset(4))
    assert [x.at["line"] for x in batch.records] == [2, 3] and batch.complete
    with pytest.raises(ValueError):
        records_since(src, max_bytes=0)


@pytest.mark.parametrize("bad", [
    "not base64 !!", cursor_of([1, 2]), "bm90IGpzb24",              # not an object; not JSON
    cursor_of({"v": 0, "harness": "claude"}),                       # an older version
    cursor_of({"v": True, "harness": "claude"}),                     # not a number
    cursor_of({"harness": "claude"}),                                # no version
    cursor_of({"v": CURSOR_VERSION, "harness": "claude"}),          # fields missing
])
def test_a_cursor_the_reader_cannot_trust_reads_as_a_reset(projects, bad):
    t = ClaudeTranscript(projects)
    t.user()
    t.write()
    batch = records_since(claude_source(t), bad)
    assert batch.reset and [x.at["line"] for x in batch.records] == [1]


def test_a_cursor_for_another_harness_or_source_reads_as_a_reset(projects, codex_root):
    t = ClaudeTranscript(projects)
    t.user()
    t.write()
    other = ClaudeTranscript(projects, session_id="0190b000-0000-7000-8000-00000000c1a2")
    other.user("other")
    other.write()
    r = CodexRollout(codex_root)
    r.turn()
    r.write()
    claude_cursor = records_since(claude_source(t)).cursor
    codex_cursor = records_since(codex_source(r)).cursor
    assert records_since(codex_source(r), claude_cursor).reset
    assert records_since(claude_source(t), codex_cursor).reset
    moved = records_since(claude_source(other), claude_cursor)
    assert moved.reset and moved.records[0].at["line"] == 1
    # A Codex cursor whose mapping state does not parse.
    obj = open_cursor(codex_cursor)
    obj["state"] = {"models": "nope"}
    assert records_since(codex_source(r), cursor_of(obj)).reset


def test_a_cursor_from_a_newer_sessions_raises_whatever_else_it_holds(projects, db):
    t = ClaudeTranscript(projects)
    t.user()
    t.write()
    path = db.write()
    for newer in ({"v": CURSOR_VERSION + 1, "harness": "claude"},
                  {"v": CURSOR_VERSION + 1, "harness": "codex"},
                  {"v": CURSOR_VERSION + 1}):
        with pytest.raises(Unreadable) as raised:
            records_since(claude_source(t), cursor_of(newer))
        assert raised.value.reason == "cursor from a newer sessions"
        with pytest.raises(Unreadable):
            records_since(Source("opencode", str(path), None), cursor_of(newer))


# A file cursor as sessions has always written one: its object, compact and with sorted
# keys, in unpadded URL-safe base64.

def cursor_as_written(obj: dict) -> str:
    text = json.dumps(obj, separators=(",", ":"), sort_keys=True)
    return base64.urlsafe_b64encode(text.encode("utf-8")).rstrip(b"=").decode("ascii")


def file_cursor(path: Path, *, size: int, offset: int, line: int, **more) -> dict:
    """The file fields of a cursor read to `offset` of a file `size` bytes long, built
    from the file's own stat and bytes."""
    st = path.stat()
    head = path.read_bytes()[:min(4096, size)]
    return {"v": 1, "harness": "claude", "dev": st.st_dev, "ino": st.st_ino,
            "size": size, "offset": offset, "line": line, "complete": True,
            "fp_len": len(head), "fp": hashlib.sha256(head).hexdigest(), **more}


def asked_and_answered(t: ClaudeTranscript, count: int) -> None:
    """`count` questions, each with its own prompt, and their answers."""
    for n in range(count):
        t.user(f"question {n} " + "x" * 200, prompt_id=f"prompt-{n:02d}")
        t.assistant(f"answer {n}")


def test_a_stored_cursor_resumes_and_the_new_cursor_is_written_as_before(projects):
    t = ClaudeTranscript(projects)
    asked_and_answered(t, 10)
    t.user("question 10 " + "x" * 200, prompt_id="prompt-10")
    cut = t.offset(22)
    t.assistant("answer 10")
    for n in range(11, 20):
        t.user(f"question {n} " + "x" * 200, prompt_id=f"prompt-{n:02d}")
        t.assistant(f"answer {n}")
    t.user("the last question", prompt_id="prompt-last")
    t.write()
    src = claude_source(t)
    size = t.path.stat().st_size
    assert cut > 4096 and size > cut
    stored = cursor_as_written(file_cursor(t.path, size=cut, offset=cut, line=21,
                                           prompt_id="prompt-10", open_key="req_0029"))
    batch = records_since(src, stored)
    assert not batch.reset and batch.complete
    lines = {x.at["line"] for x in batch.records}
    assert min(lines) == 22 and max(lines) == len(t.lines)
    whole = records_since(src)
    assert plains(batch.records) == plains(x for x in whole.records if x.at["line"] >= 22)
    want = cursor_as_written(file_cursor(t.path, size=size, offset=size,
                                         line=len(t.lines), prompt_id="prompt-last",
                                         open_key="req_0059"))
    assert batch.cursor == want
    assert whole.cursor == want


def test_a_file_whose_identity_reads_zero_is_checked_by_its_size_and_head(projects,
                                                                          monkeypatch):
    t = ClaudeTranscript(projects)
    asked_and_answered(t, 12)
    t.write()
    src = claude_source(t)
    read_to = len(t.lines)
    first = records_since(src)
    t.user("one more", prompt_id="prompt-more")
    t.flush()

    def later_only(batch) -> bool:
        return (not batch.reset and batch.records != ()
                and min(x.at["line"] for x in batch.records) == read_to + 1)

    unknown = open_cursor(first.cursor)
    unknown["ino"] = 0
    assert later_only(records_since(src, cursor_of(unknown)))

    real_fstat = os.fstat

    def without_ino(fd):
        fields = list(real_fstat(fd))
        fields[1] = 0
        return os.stat_result(fields)

    monkeypatch.setattr(files.os, "fstat", without_ino)
    assert later_only(records_since(src, first.cursor))
    assert later_only(records_since(src, cursor_of(unknown)))
    data = t.path.read_bytes()
    t.path.write_bytes(data.replace(b"question 0 ", b"QUESTION 0 ", 1))
    for cursor in (first.cursor, cursor_of(unknown)):
        batch = records_since(src, cursor)
        assert batch.reset and min(x.at["line"] for x in batch.records) == 1


#: The `json.loads` calls of a request read of `every_long_claude_line`, as sessions made
#: them before its file reads moved onto the core's forward reader.
LOADS_OF_A_REQUEST_READ = 16


def test_a_filtered_read_skips_as_before_and_a_listing_bound_holds(projects,
                                                                  monkeypatch):
    t = every_long_claude_line(ClaudeTranscript(projects))
    t.write()
    src = claude_source(t)
    real_loads = json.loads
    calls = []

    def counted(*args, **kwargs):
        calls.append(1)
        return real_loads(*args, **kwargs)

    monkeypatch.setattr(json, "loads", counted)
    records_since(src, kinds={"request"})
    monkeypatch.setattr(json, "loads", real_loads)
    assert len(calls) == LOADS_OF_A_REQUEST_READ < len(t.lines)

    class Entry:
        def __init__(self, source, size):
            self.source, self.size = source, size

    bound = t.offset(3) + 5
    batch = records_since(Entry(src, bound))
    assert {x.at["line"] for x in batch.records} <= {1, 2}
    assert all(x.at["offset"] < t.offset(3) for x in batch.records)
    stored = open_cursor(batch.cursor)
    assert (stored["size"], stored["offset"], stored["line"]) == (bound, t.offset(3), 2)
    rest = records_since(src, batch.cursor)
    assert not rest.reset and min(x.at["line"] for x in rest.records) == 3


# Every builder line, read in two batches split at each line, with and without the
# prefilter: the same records, `final` and `closed`.

KIND_SETS = ({"request"}, {"limits"}, {"marker"}, {"request", "limits"}, {"message"},
             {"tool_call", "tool_result"}, {"request", "marker", "other", "malformed"})


def two_batches(src: Source, data: bytes, cut: int, kinds):
    path = Path(src.path)
    path.write_bytes(data[:cut])
    first = records_since(src, kinds=kinds)
    with path.open("ab") as fh:
        fh.write(data[cut:])
    second = records_since(src, first.cursor, kinds=kinds)
    assert not second.reset
    return first, second


def check_prefilter(src: Source, builder) -> None:
    data = Path(src.path).read_bytes()
    cuts = [builder.offset(n) for n in range(2, len(builder.lines) + 1)]
    for cut in cuts:
        whole = two_batches(src, data, cut, None)
        for kinds in KIND_SETS:
            got = two_batches(src, data, cut, kinds)
            for full, part in zip(whole, got):
                assert plains(part.records) == \
                    plains(x for x in full.records if x.kind in kinds), (cut, kinds)
                if "request" in kinds:
                    assert part.closed == full.closed, (cut, kinds)


def test_every_claude_builder_line_reads_the_same_with_and_without_the_prefilter(projects):
    t = every_claude_line(ClaudeTranscript(projects))
    t.write()
    check_prefilter(claude_source(t), t)


LONG = 6000                    # past claude.HEAD_FIRST, so a filtered read looks at the head


def every_long_claude_line(t: ClaudeTranscript) -> ClaudeTranscript:
    """Long lines of every kind a filtered read tells apart by the head or by the bytes."""
    t.user("go")
    req = t.request()
    call = req.tool_use("Read", {"file_path": "/work/project/a"})
    # The head names the current turn: passed by, whatever the content holds.
    t.tool_result(call, 'it said "usage", "turn_duration" and "promptId" ' * 200)
    t.tool_result(call, "x" * LONG)
    req.text("long answer " * 600)                         # a long request line
    t.other("queue-operation", content="z" * LONG)         # a whole head, no promptId
    t.other("attachment", type=None, promptId=t.prompt_id, note="n" * LONG)
    t.system("turn_duration", durationMs=5, note="d" * LONG)
    t.user("a long question " * 500)                       # a new turn in the head
    t.assistant("short")
    # Another kind of line writes a new turn in its head.
    t.other("attachment", promptId="prompt-elsewhere", attachment={"text": "y" * LONG})
    t.assistant("in the other turn")
    # The head ends at a nested value before the `promptId`: read by the bytes.
    t.add({"type": "user", "toolUseResult": {"text": "b" * LONG}, "promptId": "prompt-late",
           "message": {"role": "user", "content": "late"}, "sessionId": t.session_id})
    t.assistant("in the late turn")
    # A key that is a value in the head (`cwd`), and an escaped key: read by the bytes.
    t.other("attachment", cwd="type", promptId="prompt-late", note="c" * LONG)
    escaped = json.dumps({"type": "assistant", "requestId": "req-escaped",
                          "promptId": "prompt-late",
                          "message": {"role": "assistant", "id": "msg-escaped",
                                      "content": [{"type": "text", "text": "e" * LONG}],
                                      "usage": usage(output=7)}})
    t.add_raw(escaped.replace('"type"', '"\\u0074ype"', 1))
    # Lines that will not decode, their heads naming a new turn and the current one.
    t.add_raw('{"type": "user", "promptId": "prompt-broken", "message": {"content": "'
              + "w" * LONG)
    t.add_raw('{"type": "user", "promptId": "prompt-late", "message": {"content": "'
              + "w" * LONG)
    t.title("T" * LONG)
    t.assistant("after the broken lines")
    t.tool_result("toolu_open", "o" * LONG)
    t.request().text("open at the end " * 400)
    return t


def test_every_long_claude_line_reads_the_same_with_and_without_the_prefilter(projects):
    t = every_long_claude_line(ClaudeTranscript(projects))
    t.write()
    assert sum(len(line) > claude.HEAD_FIRST for line in t.lines) >= 15
    check_prefilter(claude_source(t), t)


@pytest.mark.parametrize("build", [every_claude_line, every_long_claude_line])
def test_a_request_read_gives_the_requests_of_a_whole_read_field_for_field(projects, build):
    t = build(ClaudeTranscript(projects))
    t.write()
    src = claude_source(t)
    whole = records_since(src)
    only = records_since(src, kinds={"request"})
    assert only.records == tuple(requests(whole.records))
    assert [q.final for q in only.records] == [q.final for q in requests(whole.records)]
    assert any(not q.final for q in only.records)
    assert only.closed == whole.closed
    assert open_cursor(only.cursor) == open_cursor(whole.cursor)
    turns = {q.turn_id for q in only.records}
    if build is every_long_claude_line:
        assert {"prompt-elsewhere", "prompt-late"} <= turns and "prompt-broken" not in turns
        assert "req-escaped" in {q.request_id for q in only.records}


def test_every_codex_builder_line_reads_the_same_with_and_without_the_prefilter(
        codex_root):
    for version in ("0.153.0", "0.146.0"):
        r = every_codex_line(CodexRollout(codex_root / version, cli_version=version))
        r.write()
        check_prefilter(codex_source(r), r)


def test_legacy_codex_requests_come_through_a_request_cursor(codex_root):
    r = CodexRollout(codex_root, cli_version="0.146.0")
    r.turn()
    r.request()
    r.request()
    r.write()
    batch = records_since(codex_source(r), kinds={"request"})
    assert [q.request_id.startswith("tc:") for q in batch.records] == [True, True]


# --- records_since: OpenCode ---------------------------------------------------------------

def test_an_opencode_cursor_read_across_a_deleted_tail_and_new_rows_misses_none(db):
    s = db.session()
    kept = s.user("kept")
    tail = [s.user(f"tail {n}") for n in range(3)]
    path = db.write()
    src = Source("opencode", str(path), s.id)
    first = records_since(src)
    assert open_cursor(first.cursor)["harness"] == "opencode"
    for message in tail:
        db.delete(message.id)
    db.write()
    fresh = [s.user(f"new {n}") for n in range(2)]
    db.write()
    batch = records_since(src, first.cursor)
    read_ids = {x.at["id"] for x in batch.records if x.at["table"] == "message"}
    assert read_ids == {m.id for m in fresh} and kept.id not in read_ids
    assert batch.gone == 3 and not batch.reset and batch.complete
    again = records_since(src, batch.cursor)
    assert again.records == () and again.gone == 0
    # The read-only open can touch the write-ahead log once; after that, a call with
    # nothing new reads nothing.
    still = records_since(src, again.cursor)
    assert still.records == () and still.header is None


def test_an_opencode_cursor_for_another_session_or_with_a_bad_body_resets(db):
    s = db.session()
    s.user()
    other = db.session()
    other.user()
    path = db.write()
    cursor = records_since(Source("opencode", str(path), s.id)).cursor
    assert records_since(Source("opencode", str(path), other.id), cursor).reset
    broken = cursor_of({"v": CURSOR_VERSION, "harness": "opencode", "db": {"ino": "x"}})
    batch = records_since(Source("opencode", str(path), s.id), broken)
    assert batch.reset and batch.records
    whole = records_since(Source("opencode", str(path), None))
    assert whole.header.session_id is None and len(whole.records) == 2


# --- window --------------------------------------------------------------------------------

def page_all(src: Source, turns: int, **kw) -> list[list]:
    pages = []
    before = None
    while True:
        w = window(src, turns=turns, before=before, **kw)
        pages.append(list(w.records))
        if not w.has_earlier:
            return pages
        before = w.before


def test_window_pages_back_through_every_turn_once(projects, codex_root):
    t = ClaudeTranscript(projects)
    t.other("file-history-snapshot", messageId="m0", snapshot={})
    for n in range(5):
        t.user(f"turn {n}")
        req = t.request()
        call = req.tool_use("Read")
        t.tool_result(call)
        req.text("done")
        t.turn_duration()
    t.write()
    r = CodexRollout(codex_root)
    for n in range(5):
        r.turn()
        r.user(f"turn {n}")
        r.request()
        r.turn_end()
    r.write()
    for src in (claude_source(t), codex_source(r)):
        whole = list(records(src))
        pages = page_all(src, 2)
        assert len(pages) == 3
        assert [len({x.turn_id for x in page if x.turn_id is not UNKNOWN})
                for page in pages] == [2, 2, 1]
        flat = [x for page in reversed(pages) for x in page]
        agree_but_provider(flat, whole)
        # Oldest record first within a page.
        offsets = [x.at["offset"] for x in pages[0]]
        assert offsets == sorted(offsets)


def test_a_window_cut_by_its_limit_leaves_out_the_turn_it_cut(projects):
    t = ClaudeTranscript(projects)
    # The limit is checked before each 64 KiB block, so the file is several blocks long.
    for n in range(30):
        t.user(f"turn {n} " + "x" * 3000)
        t.assistant("y" * 3000)
    t.write()
    w = window(claude_source(t), turns=50, limit=70000)
    assert w.ended == "limit" and w.has_earlier and w.before is not None
    assert all(x.turn_id is not UNKNOWN for x in w.records)
    users = [x for x in w.records if x.kind == "message" and x.role == "user"]
    assert len(users) == len({x.turn_id for x in w.records})


def test_opencode_window_pages_by_message(db):
    s = db.session()
    for n in range(3):
        s.user(f"turn {n}")
        a = s.assistant()
        a.step(input_tokens=5, output=3)
        a.complete()
    path = db.write()
    src = Source("opencode", str(path), s.id)
    first = window(src, turns=2)
    assert first.has_earlier and isinstance(first.before, str)
    second = window(src, turns=2, before=first.before)
    assert not second.has_earlier and second.before is None
    assert sorted(plains(second.records + first.records)) == sorted(plains(records(src)))
    with pytest.raises(ValueError):
        window(src, before="msg_nothing")
    with pytest.raises(ValueError):
        window(src, turns=0)


# --- the last turn's typed title ---------------------------------------------------------------

def tool_turn(t: ClaudeTranscript, prompt: str, calls: int = 2, *, output: str = "ok",
              prompt_id: str | None = None) -> None:
    """A turn: a prompt, then `calls` tool calls each with its result, a reply and the
    turn's end."""
    t.user(prompt, prompt_id=prompt_id)
    req = t.request()
    for _ in range(calls):
        t.tool_result(req.tool_use("Read"), output)
    req.text("done")
    t.turn_duration()


def named_last(t):
    tool_turn(t, "one")
    t.user("two")
    t.title("old")
    t.title("named last")
    t.assistant()


def named_mid_turn(t):
    t.title("before any prompt")
    t.user("two")
    t.title("named mid-turn")
    req = t.request()
    t.tool_result(req.tool_use("Read"))
    t.tool_result(req.tool_use("Read"))
    req.text("done")
    t.turn_duration()


def named_after_the_turn(t):
    tool_turn(t, "one")
    t.title("named after its end")
    t.other("last-prompt", lastPrompt="one")


def named_an_earlier_turn(t):
    t.user("one")
    t.title("named in turn one")
    t.assistant()
    tool_turn(t, "two")


def named_by_the_harness(t):
    t.user("one")
    t.title("typed")
    tool_turn(t, "two")
    t.title("made up", ai=True)


def named_before_the_only_turn(t):
    t.title("given at launch")
    t.other("mode", mode="normal")
    tool_turn(t, "one")


def named_before_two_turns(t):
    t.title("given at launch")
    tool_turn(t, "one")
    tool_turn(t, "two")


def no_prompt_at_all(t):
    t.title("first")
    t.other("mode", mode="normal")
    t.title("second")
    t.assistant()


def last_turn_gives_no_record(t):
    t.user("one")
    t.title("named in turn one")
    t.assistant()
    t.user([])                                  # a prompt with no content gives no record


def edge_gives_only_a_request(t):
    usage_block = usage()

    def line(content: list) -> dict:
        return {"type": "assistant", "requestId": "req_shared",
                "sessionId": t.session_id,
                "message": {"id": "msg_shared", "model": "claude-model-x",
                            "role": "assistant", "content": content,
                            "usage": usage_block}}

    t.user("two", prompt_id="p-two")
    t.title("named early in turn two")
    t.user([], prompt_id="p-one")               # gives no record
    t.add(line([]))                             # gives only a request a newer line gives
    t.user("two again", prompt_id="p-two")
    t.add(line([{"type": "text", "text": "same request"}]))


def a_broken_line_names_the_last_turn(t):
    t.user("one", prompt_id="p-one")
    t.title("named in turn one")
    t.add_raw('{"type":"user","promptId":"p-two","message":{"role":')
    t.title("named on turn one's broken line")
    t.user("two", prompt_id="p-two")
    t.assistant()


def a_broken_line_names_another_turn(t):
    t.user("two", prompt_id="p-two")
    t.title("named in turn two")
    t.add_raw('{"type":"user","promptId":"p-one","message":')
    t.user("two again", prompt_id="p-two")
    t.assistant()


def named_unterminated(t):
    tool_turn(t, "one")
    t.title("named as the file ends")


#: Each transcript, and the name its last turn gives.
SHAPES = [
    (named_last, "named last"),
    (named_mid_turn, "named mid-turn"),
    (named_after_the_turn, "named after its end"),
    (named_an_earlier_turn, None),
    (named_by_the_harness, None),
    (named_before_the_only_turn, "given at launch"),
    (named_before_two_turns, None),
    (no_prompt_at_all, "second"),
    (last_turn_gives_no_record, "named in turn one"),
    (edge_gives_only_a_request, "named early in turn two"),
    (a_broken_line_names_the_last_turn, None),
    (a_broken_line_names_another_turn, "named in turn two"),
    (named_unterminated, "named as the file ends"),
]


@pytest.mark.parametrize(("shape", "name"), SHAPES, ids=[s.__name__ for s, _ in SHAPES])
def test_the_last_turns_typed_title_is_the_one_its_window_gives(projects, shape, name):
    t = ClaudeTranscript(projects)
    shape(t)
    t.write(terminated=shape is not named_unterminated)
    src = claude_source(t)

    assert typed_title(window(src, turns=1).records) == name
    assert last_turn_title(src) == name


def test_the_last_turns_typed_title_keeps_to_the_windows_limit(projects):
    t = ClaudeTranscript(projects)
    t.user("one")
    t.title("named early in a long turn")
    req = t.request()
    for _ in range(12):
        t.tool_result(req.tool_use("Read"), "x" * 10000)
    t.write()
    src = claude_source(t)

    assert last_turn_title(src) == "named early in a long turn"
    assert typed_title(window(src, turns=1, limit=70000).records) is None
    assert last_turn_title(src, limit=70000) is None


def test_a_codex_or_opencode_session_has_no_typed_title(codex_root, db):
    r = CodexRollout(codex_root)
    r.turn()
    r.user("one")
    r.write()
    s = db.session(title="a title")
    s.user("one")
    path = db.write()

    assert last_turn_title(codex_source(r)) is None
    assert last_turn_title(Source("opencode", str(path), s.id)) is None


def test_the_last_turns_typed_title_decodes_none_of_the_turns_tool_results(projects,
                                                                          monkeypatch):
    t = ClaudeTranscript(projects)
    t.user("one")
    t.title("named in turn one")
    t.assistant()
    tool_turn(t, "two", 40, output="x" * 2000)
    t.write()
    src = claude_source(t)
    decoded = []
    for name in ("parse_line", "line_records"):
        real = getattr(claude, name)
        monkeypatch.setattr(claude, name,
                            lambda raw, *a, _real=real, **kw: decoded.append(raw) or _real(
                                raw, *a, **kw))

    assert typed_title(window(src, turns=1).records) is None
    assert len(decoded) > 80                    # the window decodes every line of the turn
    decoded.clear()
    assert last_turn_title(src) is None
    assert len(decoded) <= 3


def test_a_last_turn_its_lines_cannot_settle_is_answered_by_its_window(projects,
                                                                       monkeypatch):
    windows = []
    real = read_module.window

    def counted(source, **kw):
        windows.append(kw)
        return real(source, **kw)

    monkeypatch.setattr(read_module, "window", counted)
    def read(shape) -> None:
        t = ClaudeTranscript(projects, project=f"-work-{shape.__name__}")
        shape(t)
        t.write()
        last_turn_title(claude_source(t))

    for shape in (named_last, named_mid_turn, named_an_earlier_turn):
        read(shape)
    assert windows == []
    for shape in (last_turn_gives_no_record, edge_gives_only_a_request,
                  a_broken_line_names_the_last_turn):
        read(shape)
    assert windows == [{"turns": 1, "limit": read_module.WINDOW_LIMIT}] * 3


# --- through a cut list ---------------------------------------------------------------------

@pytest.fixture
def cut_roots(tmp_path, monkeypatch, own_config):
    return own_roots(tmp_path, monkeypatch, own_config)


def said(recs) -> list[str]:
    return [r.text for r in recs if r.kind == "message"]


def test_a_located_entry_keeps_its_bound_in_every_read(cut_roots):
    t = claude_session(cut_roots["claude"])       # one, two | three, four after the moment
    t.write()
    cut(cut_roots)
    located = locate.locate(None, SESSION_A)
    assert located.size == t.offset(3)

    with records(located) as forward:
        assert said(forward) == ["one", "two"]
    with records_back(located) as back:
        assert said(back) == ["two", "one"]
    assert said(window(located, turns=5).records) == ["one", "two"]
    assert last_request(located).request.time < AT
    batch = records_since(located)
    assert said(batch.records) == ["one", "two"]
    assert said(records_since(located, batch.cursor).records) == []
    assert last_turn_title(located) is None


def read_cli(capsys, *argv) -> tuple[int, str, str]:
    code = cli.main(["read", *argv], prog="moxi sessions")
    out, err = capsys.readouterr()
    return code, out, err


def test_sessions_read_by_id_prints_only_up_to_the_entrys_byte(cut_roots, capsys):
    path = claude_session(cut_roots["claude"]).write()
    cut(cut_roots)

    code, out, _err = read_cli(capsys, SESSION_A, "--all")
    assert code == 0
    assert "one" in out and "two" in out and "after the moment" not in out
    code, out, _err = read_cli(capsys, SESSION_A, "--json")
    shown = json.loads(out)
    assert code == 0 and shown["header"]["held_in"] == "cut"
    assert shown["path"] == str(path)
    assert [row.get("text") for row in shown["records"] if row["kind"] == "message"] == [
        "one", "two"]


def test_sessions_read_by_id_refuses_an_entry_that_changed_and_a_session_not_in_the_list(
        cut_roots, capsys, tmp_path):
    path = claude_session(cut_roots["claude"]).write()
    claude_session(cut_roots["claude"], SESSION_B, start=AT + 10).write()
    cut(cut_roots)

    code, out, err = read_cli(capsys, SESSION_B)
    assert (code, out) == (1, "")
    assert "is not among the sessions shown here" in err and str(cut_roots["list"]) in err
    assert "cut" not in err.replace(str(cut_roots["list"]), "").replace(str(tmp_path), "")
    path.write_bytes(path.read_bytes().replace(b'"one"', b'"ONE"'))
    code, out, err = read_cli(capsys, SESSION_A)
    assert (code, out) == (1, "")
    assert f"session {SESSION_A} is listed in {cut_roots['list']} but can't be read" in err
    assert "changed since it was listed: the file's bytes before its cut differ" in err
    assert "snapshot" not in err.replace(str(cut_roots["list"]), "").replace(str(tmp_path), "")
