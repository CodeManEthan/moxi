"""The Claude clock: the transcript's last request, what each ending of the read means,
the tier read past the clock line, and the evidence for `fresh`.

Every read here is against tmp paths. `api.read` is interface 1; `claude.last_request`
is the reader beneath it.
"""

from __future__ import annotations

import pytest
from conftest import (HOUR, SPELLINGS, add_lines, deny_reading, spelled, assistant_line,
                      blocked_turn, claude_config, made_up_stamps, stamp, transcript, user_line,
                      write_cache_config, write_sessions_config, write_transcript)

from moxi import times
from moxi_cache import api, claude, clock
from moxi_sessions.api import Request

SESS_A = "aaaaaaaa-1111-4111-8111-111111111111"
SESS_B = "bbbbbbbb-2222-4222-8222-222222222222"


def read(session_id, root=None, **kw):
    """A read with the caller naming the root as the session's own (`projects_root`),
    which with `turned` left True is a reader's root: a missing file is `unknown`."""
    if root is not None:
        kw.setdefault("projects_root", str(root))
    return api.read("claude", session_id, **kw)


# ============================================================ the clock and its kinds

def test_a_warm_and_a_cold_clock(tmp_path):
    write_transcript(SESS_A, 60, root=tmp_path)
    write_transcript(SESS_B, 2 * HOUR, root=tmp_path)
    warm = read(SESS_A, tmp_path)
    cold = read(SESS_B, tmp_path)
    assert warm.kind == "warm" and 55 <= warm.age_s <= 120
    assert cold.kind == "cold" and cold.age_s >= 2 * HOUR
    assert warm.code is None and cold.code is None


def test_fresh_on_each_kind_of_evidence(tmp_path):
    """(1) a transcript read whole with no line that meets the rule; (2) the caller's
    word that its next delivery starts a new session, with no id; (3) no transcript under
    the session's own readable root with no prompt seen."""
    write_transcript(SESS_A, None, root=tmp_path)
    assert read(SESS_A, tmp_path).kind == "fresh"
    write_transcript(SESS_A, None, root=tmp_path, lines=[])       # empty file: read whole
    assert read(SESS_A, tmp_path).kind == "fresh"
    for empty in ("", None):
        assert api.read("claude", empty, new_session=True).kind == "fresh"
    assert read(SESS_B, tmp_path, turned=False).kind == "fresh"


@pytest.mark.parametrize("empty", ["", None])
def test_an_empty_id_without_the_callers_word_is_unknown(empty):
    clock = api.read("claude", empty, new_session=False, projects_root="/tmp",
                     turned=False)
    assert (clock.kind, clock.code) == ("unknown", "no-session-yet")
    assert clock.reason == "no session id reported yet"


def test_new_session_with_an_id_reads_the_transcript(tmp_path):
    """The caller's word is about an empty id only: a session id is read by its
    transcript."""
    write_transcript(SESS_A, 2 * HOUR, root=tmp_path)
    assert read(SESS_A, tmp_path, new_session=True).kind == "cold"


@pytest.mark.parametrize("age,kind", [(60, "warm"), (3 * HOUR, "cold")])
def test_an_id_from_someones_record_is_read_from_its_transcript(tmp_path, age, kind):
    """An id taken from a kind's evidence (a record of a session someone ran) is passed
    with `projects_root=None` and `turned=True`: read under the reader's root."""
    write_sessions_config(tmp_path, f"[claude]\nprojects = '{tmp_path}'\n")
    write_transcript(SESS_B, age, root=tmp_path)
    clock = api.read("claude", SESS_B, projects_root=None, turned=True)
    assert clock.kind == kind and clock.age_s >= age - 1


def test_an_id_from_someones_record_with_no_transcript_is_unknown(tmp_path):
    write_sessions_config(tmp_path, f"[claude]\nprojects = '{tmp_path}'\n")
    clock = api.read("claude", SESS_B, projects_root=None, turned=True)
    assert (clock.kind, clock.code) == ("unknown", "no-record")


@pytest.mark.parametrize("case", ["no root reported", "root missing", "root unreadable",
                                  "turned"])
def test_no_transcript_without_the_sessions_own_evidence_is_unknown(tmp_path, monkeypatch,
                                                                     case):
    root = tmp_path / "projects"
    root.mkdir()
    kw = dict(projects_root=str(root), turned=False)
    if case == "no root reported":
        write_sessions_config(tmp_path, f"[claude]\nprojects = '{root}'\n")
        kw = dict(turned=False)
    elif case == "root missing":
        kw["projects_root"] = str(tmp_path / "nowhere")
    elif case == "turned":
        kw["turned"] = True
    with monkeypatch.context() as fake:
        if case == "root unreadable":
            deny_reading(fake, root)
        clock = api.read("claude", SESS_B, **kw)
    assert (clock.kind, clock.code) == ("unknown", "no-record"), case
    assert f"no transcript for session {SESS_B} under" in clock.reason
    assert "nothing shows it has made no request" in clock.reason


def test_the_default_for_turned_holds_a_missing_transcript(tmp_path):
    """A caller that passes no evidence gets unknown."""
    assert read(SESS_B, tmp_path).kind == "unknown"


def test_a_session_that_stated_no_root_reads_under_sessions_root(tmp_path):
    """The reader's root is sessions' (config `claude.projects`, else the rule over the
    reader's environment); cache has no root setting of its own."""
    default = claude_config() / "projects"
    write_transcript(SESS_A, 60, root=default)
    assert api.read("claude", SESS_A).kind == "warm"
    other = tmp_path / "elsewhere"
    write_transcript(SESS_A, 2 * HOUR, root=other)
    write_sessions_config(tmp_path, f"[claude]\nprojects = '{other}'\n")
    assert api.read("claude", SESS_A).kind == "cold"


def test_a_sessions_config_that_cannot_be_read_is_unknown(tmp_path):
    write_sessions_config(tmp_path, "[claude\n")
    clock = api.read("claude", SESS_A)
    assert (clock.kind, clock.code) == ("unknown", "config-error")


def test_synthetic_sidechain_and_usage_less_lines_are_skipped(tmp_path):
    real = assistant_line(2 * HOUR)
    newer = [assistant_line(10, message={"model": "<synthetic>", "usage": {}}),
             assistant_line(10, isSidechain=True),
             assistant_line(10, message={"model": "claude-model-x"}),     # no usage
             {"type": "user", "timestamp": "2026-10-05T00:00:00Z"}]
    write_transcript(SESS_A, root=tmp_path, lines=[real, *newer])
    assert read(SESS_A, tmp_path).kind == "cold", \
        "the clock is the main conversation's last request"


def test_a_final_line_longer_than_one_block(tmp_path):
    big = assistant_line(30, pad="x" * (3 * clock.CLOCK_BLOCK))
    write_transcript(SESS_A, root=tmp_path, lines=[assistant_line(2 * HOUR), big])
    assert read(SESS_A, tmp_path).kind == "warm"
    tail = {"type": "user", "pad": "y" * (3 * clock.CLOCK_BLOCK)}
    write_transcript(SESS_B, root=tmp_path, lines=[assistant_line(30), tail])
    assert read(SESS_B, tmp_path).kind == "warm"


# ============================================================ the endings of the read

def test_a_read_that_ends_at_the_limit_is_unknown_never_fresh(tmp_path, monkeypatch):
    """A file whose only request is in its first block reads by its clock when the read
    reaches it, and `unknown` when the limit stops it first: a long tail with no request
    is not evidence of no request."""
    tail = [{"type": "user", "pad": "x" * 1000} for _ in range(400)]       # ~400 KB
    path = write_transcript(SESS_A, root=tmp_path, lines=[assistant_line(2 * HOUR), *tail])
    assert read(SESS_A, tmp_path).kind == "cold"
    monkeypatch.setattr(clock, "CLOCK_SCAN_LIMIT", 2 * clock.CLOCK_BLOCK)
    got = read(SESS_A, tmp_path)
    assert (got.kind, got.code) == ("unknown", "scan-limit")
    assert got.reason.startswith("no request in the last 128 KB of a ")
    assert " KB transcript; older lines were not read" in got.reason
    assert "no request found" not in got.reason
    assert claude.last_request(path).outcome == "limit"


def both_reads(root, **kw):
    """`read`'s answer and `last_requests`', which share the clock request's read."""
    return (read(SESS_A, root, **kw),
            api.last_requests("claude", SESS_A, projects_root=str(root), **kw))


def test_a_flood_of_synthetic_requests_past_the_bound_reads_limit_blocked(tmp_path):
    """A session a usage limit has stopped, over the real bound: a real request, then 64 MB
    of turns whose only request Claude Code made up. The real request starts between one
    and two blocks past the bound, so a read that took more than the bound and one block
    would date the clock by it."""
    t = transcript(SESS_A, root=tmp_path)
    assistant_line(2 * HOUR)(t)
    real = len(t.lines[0]) + 1
    tail = transcript(SESS_A, root=tmp_path)
    blocked_turn(tail)
    cycle = len(tail.text())
    for _ in range(clock.CLOCK_SCAN_LIMIT // cycle - 1):
        blocked_turn(tail)
    reach = clock.CLOCK_SCAN_LIMIT + clock.CLOCK_BLOCK * 3 // 2
    filler = '{"type": "attachment", "pad": "%s"}'
    t.add_raw(filler % ("x" * (reach - real - len(tail.text()) - len(filler % "") - 1)))
    t.lines += tail.lines
    path = t.write()
    assert path.stat().st_size == reach
    stamps = made_up_stamps(t, clock.CLOCK_SCAN_LIMIT)
    now = stamps[0] + 60
    for got in both_reads(tmp_path, now=now):
        assert (got.kind, got.code) == ("unknown", "limit-blocked")
        assert got.reason == (f"limit-blocked since {times.near(stamps[-1], now=now)}: the "
                              "newest requests in the last 64 MB are all synthetic")
    beyond = claude.last_request(path, limit=clock.CLOCK_SCAN_LIMIT + 2 * clock.CLOCK_BLOCK)
    assert beyond.outcome == "clock", "the real request is just past what the read takes"


def test_a_flood_past_a_lowered_bound_names_the_oldest_synthetic_it_passed(tmp_path,
                                                                           monkeypatch):
    monkeypatch.setattr(clock, "CLOCK_SCAN_LIMIT", 1024 * 1024)
    t = transcript(SESS_A, root=tmp_path)
    assistant_line(2 * HOUR)(t)
    for _ in range(12):
        blocked_turn(t)
    path = t.write()
    stamps = made_up_stamps(t, clock.CLOCK_SCAN_LIMIT)
    assert 1 < len(stamps) < 12
    found = claude.last_request(path)
    assert (found.outcome, found.synthetic, found.since) == ("synthetic", len(stamps),
                                                             stamps[-1])
    for got in both_reads(tmp_path):
        assert (got.kind, got.code) == ("unknown", "limit-blocked")
        assert "in the last 1 MB are all synthetic" in got.reason


def test_a_flood_with_no_readable_stamp_says_no_time(tmp_path, monkeypatch):
    monkeypatch.setattr(clock, "CLOCK_SCAN_LIMIT", 2 * clock.CLOCK_BLOCK)
    made_up = assistant_line(10, message={"model": "<synthetic>", "usage": {}},
                             timestamp="not a time")
    pad = {"type": "attachment", "pad": "x" * 200_000}
    write_transcript(SESS_A, root=tmp_path, lines=[pad, made_up])
    got = read(SESS_A, tmp_path)
    assert got.code == "limit-blocked"
    assert got.reason.startswith("limit-blocked: the newest requests in the last 128 KB")


def test_synthetic_requests_inside_the_bound_are_passed_over(tmp_path, monkeypatch):
    """An interrupt leaves a synthetic request too, so a few of them with a real request
    behind them never read as blocked: the clock is the real one's."""
    monkeypatch.setattr(clock, "CLOCK_SCAN_LIMIT", 4 * clock.CLOCK_BLOCK)
    t = transcript(SESS_A, root=tmp_path)
    t.add({"type": "attachment", "pad": "x" * (8 * clock.CLOCK_BLOCK)})
    add_lines(t, [user_line(), assistant_line(60)])
    for _ in range(3):
        t.user("hello")
        t.synthetic()
    t.write()
    got, requests = both_reads(tmp_path)
    assert got.kind == "warm" and 55 <= got.age_s <= 120
    assert requests.kind == "read" and requests.main_at is not None


def test_a_bound_with_no_request_of_any_kind_says_only_what_it_read(tmp_path, monkeypatch):
    monkeypatch.setattr(clock, "CLOCK_SCAN_LIMIT", 1024 * 1024)
    blobs = [{"type": "api-request-blob", "blob": "b" * 306_000} for _ in range(10)]
    write_transcript(SESS_A, root=tmp_path, lines=[assistant_line(60), *blobs])
    for got in both_reads(tmp_path):
        assert (got.kind, got.code) == ("unknown", "scan-limit")
        assert got.reason == ("no request in the last 1 MB of a 3 MB transcript; older lines "
                              "were not read")


@pytest.mark.parametrize("bad,terminated,words", [
    ('{"type": "assistant", "mess', False, "27 bytes, not JSON"),
    ("z" * 300 * 1024, True, "300 KB, not JSON"),
    ('["a", "list"]', True, "13 bytes, not a JSON object"),
    ('{"type": "assistant", "message": "text"}', True, "40 bytes, assistant"),
], ids=["cut mid-record", "a long line", "not an object", "a wrong shape"])
@pytest.mark.parametrize("bounded", [False, True], ids=["to the start", "to the bound"])
def test_an_unknown_read_names_the_newest_line_that_will_not_parse(
        tmp_path, monkeypatch, bad, terminated, words, bounded):
    """By its byte offset, with no line number: a backward read counts no lines."""
    t = transcript(SESS_A, root=tmp_path)
    add_lines(t, ["{ an older one", user_line()])
    if bounded:
        monkeypatch.setattr(clock, "CLOCK_SCAN_LIMIT", 8 * clock.CLOCK_BLOCK)
        t.add({"type": "attachment", "pad": "x" * (16 * clock.CLOCK_BLOCK)})
    number = t.add_raw(bad)
    t.write(terminated=terminated)
    for got in both_reads(tmp_path):
        assert (got.kind, got.code) == ("unknown", "scan-limit" if bounded else "malformed")
        assert got.reason.endswith(
            f"; the line at byte {t.offset(number)} ({words}) will not parse")


def test_a_read_to_the_start_with_no_request_is_fresh(tmp_path):
    path = write_transcript(SESS_A, root=tmp_path,
                            lines=[user_line(), {"type": "system", "subtype": "x"}])
    assert claude.last_request(path).outcome == "none"
    assert read(SESS_A, tmp_path).kind == "fresh"


@pytest.mark.parametrize("lines", [
    ["{ this will not parse", {"type": "user", "timestamp": "2026-10-05T00:00:00Z"}],
    [{"type": "assistant", "timestamp": "2026-10-05T00:00:00Z", "message": "text"}],
    ['["a", "list"]'],
], ids=["bad json", "message not an object", "not an object"])
def test_a_read_to_the_start_past_a_line_that_will_not_parse_is_unknown(tmp_path, lines):
    """No qualifying line in a file with lines that cannot be read is not evidence of no
    request, so it is unknown, never fresh."""
    write_transcript(SESS_A, root=tmp_path, lines=lines)
    got = read(SESS_A, tmp_path)
    assert (got.kind, got.code) == ("unknown", "malformed")
    assert "lines that will not parse and no request" in got.reason


def test_an_unterminated_last_line_is_judged_like_any_other(tmp_path):
    """sessions hands the unterminated last line with its flag; the clock judges it. One
    that meets the rule is the clock; one that will not parse is a line that will not
    parse, and an older request behind it is the clock."""
    write_transcript(SESS_A, root=tmp_path,
                     lines=[assistant_line(2 * HOUR), assistant_line(60)],
                     newline_at_end=False)
    assert read(SESS_A, tmp_path).kind == "warm"
    write_transcript(SESS_B, root=tmp_path,
                     lines=[assistant_line(2 * HOUR), '{"type": "assist'],
                     newline_at_end=False)
    assert read(SESS_B, tmp_path).kind == "cold"
    write_transcript(SESS_B, root=tmp_path, lines=[user_line(), '{"type": "assist'],
                     newline_at_end=False)
    assert read(SESS_B, tmp_path).code == "malformed"


@pytest.mark.parametrize("stamp", [None, "", "not a time", 1759622400],
                         ids=["no stamp", "blank", "garbled", "a number"])
def test_a_last_request_with_no_readable_stamp_is_unknown(tmp_path, stamp):
    """An older stamped request behind it does not stand in for it: unknown, not cold
    and not warm."""
    if stamp is None:
        last = assistant_line(10, without=("timestamp",))
    else:
        last = assistant_line(10, timestamp=stamp)
    write_transcript(SESS_A, root=tmp_path, lines=[assistant_line(2 * HOUR), last])
    got = read(SESS_A, tmp_path)
    assert (got.kind, got.code) == ("unknown", "no-stamp")
    assert got.reason == "the transcript's last request has no readable time"


@pytest.mark.parametrize("sid", ["*", "?" * 36, "[ab]*", "../proj/" + SESS_A, ".hidden",
                                 "proj/" + SESS_A],
                         ids=["star", "question marks", "class", "parent", "dot", "slash"])
def test_a_session_id_that_cannot_be_looked_up_is_unknown(tmp_path, sid):
    """An id with a glob character, a path separator or a leading dot is never searched
    for. Without the guard `*` would glob `*/*.jsonl` and read the newest transcript on
    the box, here a warm one, as this session's."""
    write_transcript(SESS_A, 30, root=tmp_path)
    got = read(sid, tmp_path)
    assert (got.kind, got.code) == ("unknown", "bad-id")
    assert got.reason == f"the session id {sid!r} is not one that can be looked up"
    reported = read(sid, tmp_path, turned=False)
    assert reported.kind == "unknown", "and never fresh on the session's own word"


def test_an_unreadable_file_is_unknown(tmp_path, monkeypatch):
    path = write_transcript(SESS_A, 30, root=tmp_path)
    with monkeypatch.context() as fake:
        deny_reading(fake, path)
        got = read(SESS_A, tmp_path)
    assert (got.kind, got.code) == ("unknown", "unreadable")
    assert "could not be read" in got.reason


def test_a_stamp_in_the_future_is_unknown(tmp_path):
    write_transcript(SESS_A, -60, root=tmp_path)
    got = read(SESS_A, tmp_path)
    assert (got.kind, got.code) == ("unknown", "future-stamp")
    assert "stamped in the future" in got.reason
    write_transcript(SESS_A, -4, root=tmp_path)
    got = read(SESS_A, tmp_path)
    assert (got.kind, got.age_s, got.ttl_s) == ("warm", 0.0, 3600)


# ============================================================ the lifetime: the tier

@pytest.mark.parametrize("tier,ttl", [("1h", 3600), ("5m", 300), ("both", 300)])
def test_the_clock_lines_tier_is_the_lifetime(tmp_path, tier, ttl):
    write_transcript(SESS_A, root=tmp_path, lines=[assistant_line(ttl - 30, tier=tier)])
    got = read(SESS_A, tmp_path)
    assert (got.kind, got.ttl_s, got.ttl_source) == ("warm", ttl, "tier")
    write_transcript(SESS_A, root=tmp_path, lines=[assistant_line(ttl, tier=tier)])
    assert read(SESS_A, tmp_path).kind == "cold"


def test_a_five_minute_user_reads_cold_past_five_minutes(tmp_path):
    """The reason for the tier rule: on the five-minute tier a 10-minute-old request is
    cold, where the old constant hour read it warm for 55 more minutes."""
    write_transcript(SESS_A, root=tmp_path, lines=[assistant_line(600, tier="5m")])
    got = read(SESS_A, tmp_path)
    assert (got.kind, got.ttl_s) == ("cold", 300)


@pytest.mark.parametrize("untiered", ["none", None], ids=["wrote-nothing", "no-field"])
def test_a_clock_line_with_no_tier_reads_on_past_it_to_one(tmp_path, untiered):
    """A request that only read the cache wrote no tier; it carries the tier of the write
    it read, so the read goes on past the clock line to the newest tiered line."""
    lines = [assistant_line(4000, tier="1h"), assistant_line(3000, tier="5m"),
             user_line(), assistant_line(100, tier=untiered),
             assistant_line(90, tier="1h", isSidechain=True)]
    path = write_transcript(SESS_A, root=tmp_path, lines=lines)
    got = read(SESS_A, tmp_path)
    assert (got.ttl_s, got.ttl_source) == (300, "tier"), \
        "the newest tiered line at or before the clock line; a sidechain's does not count"
    assert 95 <= got.age_s <= 160, "the clock is still the newest request"
    assert got.kind == "warm" and claude.last_request(path).tier == 300


def test_lines_after_the_clock_line_name_no_tier(tmp_path):
    """Only lines at or before the clock line count: a newer sidechain or synthetic line
    that names a tier is not one."""
    lines = [assistant_line(400, tier="1h"),
             assistant_line(10, tier="5m", isSidechain=True)]
    write_transcript(SESS_A, root=tmp_path, lines=lines)
    got = read(SESS_A, tmp_path)
    assert (got.kind, got.ttl_s) == ("warm", 3600)


def test_no_tiered_line_to_the_start_uses_the_config(tmp_path, own_roots):
    write_transcript(SESS_A, root=tmp_path, lines=[assistant_line(2000, tier="none"),
                                                   assistant_line(1000)])
    got = read(SESS_A, tmp_path)
    assert (got.kind, got.ttl_s, got.ttl_source) == ("warm", 3600, "config")
    write_cache_config(own_roots, "[claude]\nttl_s = 900\n")
    got = read(SESS_A, tmp_path)
    assert (got.kind, got.ttl_s, got.ttl_source) == ("cold", 900, "config")


def test_the_tier_read_that_ends_at_the_limit_uses_the_config(tmp_path, monkeypatch):
    """The tier read is the same backward read, within the same limit: past the clock
    line it may stop at the limit with no tiered line, and the config's lifetime applies."""
    tail = [{"type": "user", "pad": "x" * 1000} for _ in range(400)]
    lines = [assistant_line(4000, tier="5m"), *tail, assistant_line(1000, tier="none")]
    path = write_transcript(SESS_A, root=tmp_path, lines=lines)
    assert read(SESS_A, tmp_path).ttl_s == 300
    monkeypatch.setattr(clock, "CLOCK_SCAN_LIMIT", 2 * clock.CLOCK_BLOCK)
    found = claude.last_request(path)
    assert (found.outcome, found.tier, found.tier_ended) == ("clock", None, "limit")
    got = read(SESS_A, tmp_path)
    assert (got.kind, got.ttl_s, got.ttl_source) == ("warm", 3600, "config")


def test_a_config_that_cannot_be_read_holds_only_the_reads_that_need_it(tmp_path,
                                                                      own_roots):
    write_cache_config(own_roots, "[claude\n")
    write_transcript(SESS_A, root=tmp_path, lines=[assistant_line(100, tier="1h")])
    assert read(SESS_A, tmp_path).kind == "warm"
    write_transcript(SESS_B, root=tmp_path, lines=[assistant_line(100)])
    got = read(SESS_B, tmp_path)
    assert (got.kind, got.code) == ("unknown", "config-error")


# ============================================================ response_s

NOW = 1_800_000_000.0


def at(age: float) -> dict:
    """The line fields that stamp a line `age` seconds before `NOW`."""
    return {"timestamp": stamp(NOW - age)}


def response(path_root, build) -> clock.Clock:
    t = transcript(SESS_A, root=path_root)
    build(t)
    t.write()
    return read(SESS_A, path_root, now=NOW)


def test_response_s_runs_from_the_prompt_to_a_one_line_response(tmp_path):
    def build(t):
        t.user("hello", **at(130))
        t.request().text("Done.", **at(100))

    got = response(tmp_path, build)
    assert got.response_s == 30
    assert (got.kind, got.age_s, got.ttl_s) == ("warm", 100, 3600)


def test_response_s_runs_to_the_newest_line_of_a_many_line_response(tmp_path):
    """One request writes a line per content block; the clock is its newest line, and the
    input is the newest tool result before its first."""
    def build(t):
        t.user("hello", **at(300))
        first = t.request()
        call = first.tool_use("Read", **at(290))
        t.tool_result(call, **at(280))
        t.tool_result(call, **at(250))
        second = t.request()
        second.thinking(**at(240))
        second.text(**at(220))
        second.text("More.", **at(200))

    got = response(tmp_path, build)
    assert (got.kind, got.age_s) == ("warm", 200)
    assert got.response_s == 50


def test_a_tool_result_among_the_requests_own_lines_is_passed_over(tmp_path):
    """A tool that ran while the response streamed writes its result between two lines of
    the request; the request had started before it, so the input is older."""
    def build(t):
        t.user("hello", **at(400))
        req = t.request()
        call = req.tool_use("Read", **at(390))
        t.tool_result(call, **at(389))
        req.tool_use("Read", **at(380))

    assert response(tmp_path, build).response_s == 20


def test_meta_and_injected_user_lines_are_input_too(tmp_path):
    """Anything Claude Code writes as the user before the request is written before the
    request is sent; the newest of them is the input."""
    def build(t):
        t.user("hello", **at(500))
        t.user("<local-command-stdout>ok</local-command-stdout>", isMeta=True, **at(450))
        t.request().text(**at(440))

    assert response(tmp_path, build).response_s == 10


@pytest.mark.parametrize("case", ["no input", "input before the request before"])
def test_no_input_before_the_request_is_none(tmp_path, case):
    """With no prompt or tool result between the clock request and the one before it, the
    read finds none; the clock reads as it does without it."""
    def build(t):
        if case == "input before the request before":
            t.user("hello", **at(500))
            t.request().text(**at(450))
        t.request().text(**at(100))

    got = response(tmp_path, build)
    assert got.response_s is None
    assert (got.kind, got.age_s, got.ttl_s) == ("warm", 100, 3600)


def test_a_subagents_lines_are_not_the_input(tmp_path):
    def build(t):
        t.user("hello", **at(500))
        t.user("from a subagent", isSidechain=True, agentId="a01", **at(450))
        t.request().text(**at(400))

    assert response(tmp_path, build).response_s == 100


def test_a_read_that_ends_at_the_limit_before_the_request_before_finds_none(tmp_path,
                                                                           monkeypatch):
    pad = [{"type": "attachment", "pad": "x" * 1000} for _ in range(400)]

    def build(t):
        t.user("hello", **at(500))
        for line in pad:
            t.add(line)
        t.request().text(**at(100))

    assert response(tmp_path, build).response_s == 400
    monkeypatch.setattr(clock, "CLOCK_SCAN_LIMIT", 2 * clock.CLOCK_BLOCK)
    got = read(SESS_A, tmp_path, now=NOW)
    assert got.response_s is None and (got.kind, got.age_s) == ("warm", 100)


def test_an_input_stamped_after_the_request_is_none(tmp_path):
    def build(t):
        t.user("hello", **at(50))
        t.request().text(**at(100))

    assert response(tmp_path, build).response_s is None


def typed_mid_turn(t, age: float) -> int:
    """A prompt the person typed while the agent worked, as Claude Code writes it: an
    attachment stamped with the typing time, standing where the prompt joined."""
    return t.attachment({"type": "queued_command", "prompt": "a word typed mid-turn",
                         "origin": {"kind": "human"}, "timestamp": stamp(NOW - age)},
                        **at(age))


@pytest.mark.parametrize("case", ["after the tool result", "before the tool result",
                                  "two after the tool result", "after the request",
                                  "among the request's lines", "none"])
def test_a_prompt_typed_mid_turn_does_not_stretch_the_response(tmp_path, case):
    """A ten-minute tool call, a prompt typed 30 s into it, the tool result, and the clock
    request 4 s after the result. The prompt's line carries its typing time wherever it
    stands, so the input is the newest stamp, not the first input met."""
    def build(t):
        t.user("hello", **at(700))
        call = t.request().tool_use("Bash", **at(690))
        if case == "before the tool result":
            typed_mid_turn(t, 660)
        t.tool_result(call, **at(90))
        if case in ("after the tool result", "two after the tool result"):
            typed_mid_turn(t, 660)
        if case == "two after the tool result":
            typed_mid_turn(t, 400)
        last = t.request()
        if case == "among the request's lines":
            last.thinking(**at(88))
            typed_mid_turn(t, 87)
        last.text(**at(86))
        if case == "after the request":
            typed_mid_turn(t, 80)

    got = response(tmp_path, build)
    assert (got.kind, got.age_s) == ("warm", 86)
    assert got.response_s == 4


def test_tier_of_reads_counts_above_zero():
    def request(**counts):
        return Request(harness="claude", **counts)

    assert claude.tier_of(request(cache_creation_1h_input_tokens=0,
                                  cache_creation_5m_input_tokens=0)) is None
    assert claude.tier_of(request(cache_creation_1h_input_tokens=3)) == 3600
    assert claude.tier_of(request(cache_creation_1h_input_tokens=True)) is None
    assert claude.tier_of(request()) is None


# ============================================================ never raises

def test_the_read_never_raises(monkeypatch):
    def boom(*a, **k):
        raise ZeroDivisionError("division by zero")

    monkeypatch.setattr(claude, "find", boom)
    got = api.read("claude", SESS_A, projects_root="/tmp", turned=False)
    assert (got.kind, got.code) == ("unknown", "read-failed")
    assert "ZeroDivisionError" in got.reason


@pytest.mark.parametrize("form", SPELLINGS)
def test_a_root_reads_the_same_in_each_spelling_of_its_path(tmp_path, form):
    write_transcript(SESS_A, 60, root=tmp_path)
    write_transcript(SESS_B, 2 * HOUR, root=tmp_path)
    root = spelled(tmp_path, form)
    assert (read(SESS_A, root).kind, read(SESS_B, root).kind) == ("warm", "cold")
