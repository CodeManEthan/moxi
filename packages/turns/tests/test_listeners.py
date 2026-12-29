"""The listener group and its asking."""

from __future__ import annotations

import dataclasses
import os
import subprocess
import time
import types

import psutil
import pytest

from moxi_dev.testing import PROC_WAIT_S, console_script, toml_string
import moxi_turns as turns
from fake_harness import FakeHarness
import listener_targets
from moxi_turns import codex_hooks, listeners


class Entry:
    def __init__(self, name, rows):
        self.name = name
        self._rows = rows

    def load(self):
        if isinstance(self._rows, Exception):
            raise self._rows
        return types.SimpleNamespace(LISTENERS=self._rows)


def registry(*entries, order=("comms", "alpha", "zeta"), limit=0):
    return listeners.load(entries, order=order, limit=limit)


def event(name="ready", **kw):
    return turns.SessionEvent(event=name, harness="fake", session_id="s-1",
                              env={"HOME": "/h"}, **kw)


@pytest.fixture(autouse=True)
def clear_calls():
    listener_targets.CALLS.clear()


def test_texts_join_in_list_order_and_each_listener_gets_its_own_env():
    reg = registry(Entry("zeta", [("start", "listener_targets:comms")]),
                   Entry("alpha", [(("start", "prompt"), "listener_targets:cache")]),
                   order=("zeta", "alpha"))
    assert [ls.module for ls in reg.listeners] == ["alpha", "zeta"]
    text = listeners.ask(reg, event("ready", source="startup"), 2.0)
    assert text == "comms at start\n\ncache context"
    assert ("cache", "start", None) in listener_targets.CALLS
    assert listeners.ask(reg, event("prompt"), 2.0) == "cache context"


def test_a_late_broken_or_odd_answer_counts_as_none():
    reg = registry(Entry("a", [("prompt", "listener_targets:slow")]),
                   Entry("b", [("prompt", "listener_targets:broken")]),
                   Entry("c", [("prompt", "listener_targets:not_text")]),
                   Entry("d", [("prompt", "listener_targets:silent")]),
                   Entry("e", [("prompt", "listener_targets:cache")]),
                   Entry("f", [("prompt", "listener_targets:missing")]))
    t0 = time.monotonic()
    assert listeners.ask(reg, event("prompt"), 0.2) == "cache context"
    assert time.monotonic() - t0 < 0.6          # one bound for all, not one each
    assert listeners.ask(registry(Entry("d", [("prompt", "listener_targets:silent")])),
                         event("prompt"), 0.2) is None


def test_turn_and_gone_answers_are_ignored_and_do_not_wait():
    reg = registry(Entry("a", [(("turn", "gone"), "listener_targets:slow")]),
                   Entry("b", [("turn", "listener_targets:comms")]))
    t0 = time.monotonic()
    assert listeners.ask(reg, event("turn", turn_id="t1", outcome="answer"), 2.0) is None
    assert time.monotonic() - t0 < 0.5
    t0 = time.monotonic()
    listeners.ask(reg, event("gone", reason="bye"), 0.3, wait=True)
    assert 0.25 < time.monotonic() - t0 < 0.9


@pytest.mark.parametrize("rows, why", [
    (None, "LISTENERS"),
    ([("ready",)], "not (events, target)"),
    ([("tool", "x.y:z")], "kept for a later turns"),
    ([(("start", "tool"), "x.y:z")], "kept for a later turns"),
    ([("prompt", "x.y:z", ["floor"])], "not a table of options"),
    ([("prompt", "x.y:z", {"floor": 1})], "has floor 1"),
    ([("prompt", "x.y:z", {"floor": "no-colon"})], "has floor"),
    ([("finished", "x.y:z")], "names events"),
    ([("ready", "no-colon")], "has target"),
    (ImportError("gone"), "does not load"),
])
def test_a_bad_registration_is_broken_and_costs_only_its_module(rows, why):
    reg = registry(Entry("bad", rows), Entry("good", [("ready", "listener_targets:cache")]))
    assert [b.module for b in reg.broken] == ["bad"] and why in reg.broken[0].reason
    assert [ls.module for ls in reg.listeners] == ["good"]


def test_two_registrations_under_one_name_are_both_off():
    reg = registry(Entry("comms", [("ready", "listener_targets:comms")]),
                   Entry("comms", [("ready", "listener_targets:cache")]))
    assert reg.listeners == () and "uninstall all but one" in reg.broken[0].reason


def test_the_endpoint_asks_at_ready_and_prompt_and_tells_turn_and_gone(make_endpoint):
    reg = registry(Entry("comms", [(("start", "prompt", "turn", "gone"),
                                    "listener_targets:comms")]))
    env = dict(os.environ, SESSION_STAMP="x")
    ep, fake = make_endpoint(registry=reg, env=env)
    assert ep.ready("startup", "s-1") == "comms at start"
    assert ep.prompt() == "comms at prompt"
    fake.start_turn()
    fake.end_turn("aborted")
    ep.on_gone("the session ended")
    time.sleep(0.1)
    assert [c[:4] for c in listener_targets.CALLS] == [
        ("comms", "start", "s-1", "startup"), ("comms", "prompt", "s-1", None),
        ("comms", "turn", "s-1", None), ("comms", "gone", "s-1", None)]


def test_the_env_metadata_group_loads(monkeypatch):
    # With nothing registered in this environment, the group is empty and nothing breaks.
    reg = listeners.load()
    assert all(b.module for b in reg.broken)
    assert listeners.GROUP == "moxi.turns.listeners"


# -- the start list ------------------------------------------------------------------------

def _answer(text):
    return types.SimpleNamespace(answer=lambda event: text)


def _module(name, rows):
    return Entry(name, rows)


def test_the_default_order_is_the_schemas_and_an_uninstalled_module_is_skipped():
    assert listeners.default_order() == ("launcher", "comms", "notes", "directories",
                                         "memory", "machines", "fleet")
    reg = listeners.load([Entry("comms", [("start", "listener_targets:comms")])], order=None,
                         limit=0)
    plan = listeners.plan(reg, present=lambda name: name == "comms")
    assert [e.entry for e in plan.entries] == ["comms"]
    assert dict(plan.skipped) == {"launcher": "not installed", "notes": "not installed",
                                  "directories": "not installed",
                                  "memory": "not installed", "machines": "not installed",
                                  "fleet": "not installed"}
    assert listeners.ask(reg, event("ready", source="startup"), 2.0) == "comms at start"


def test_an_off_list_start_row_is_asked_after_the_list_and_ready_rows_are_still_told():
    reg = registry(Entry("comms", [("start", "listener_targets:comms")]),
                   Entry("other", [("start", "listener_targets:cache")]),
                   Entry("watcher", [("ready", "listener_targets:comms")]), order=("comms",))
    assert listeners.ask(reg, event("ready", source="startup"), 2.0) == (
        "comms at start\n\ncache context")
    time.sleep(0.1)
    assert ("comms", "ready", "s-1", "startup") in listener_targets.CALLS
    assert any(c[0] == "cache" for c in listener_targets.CALLS)
    the_plan = listeners.plan(reg)
    assert the_plan.off_list == ("other",)
    assert [e.entry for e in the_plan.unlisted] == ["other"]


def test_a_claude_fork_start_tells_ready_rows_and_asks_no_start_entry(tmp_path):
    ran = tmp_path / "ran"
    prog = _program(tmp_path, "entry", f"open({str(ran)!r}, 'w').write('ran')\nprint('run')")
    text = tmp_path / "start.md"
    text.write_text("file at start")
    reg = registry(Entry("comms", [("start", "listener_targets:comms")]),
                   Entry("watcher", [("ready", "listener_targets:comms")]),
                   order=("comms", str(text), f"run:{prog}"))
    fork = dataclasses.replace(event("ready", source="fork", cwd=str(tmp_path)),
                               harness="claude")
    assert listeners.is_claude_fork(fork)
    assert listeners.ask(reg, fork, 5.0) is None
    deadline = time.monotonic() + PROC_WAIT_S
    while not listener_targets.CALLS and time.monotonic() < deadline:
        time.sleep(0.01)
    assert listener_targets.CALLS == [("comms", "ready", "s-1", "fork")]
    assert not ran.exists()


def test_every_other_start_asks_the_start_list():
    reg = registry(Entry("comms", [("start", "listener_targets:comms")]), order=("comms",))
    for harness, source in (("claude", "startup"), ("claude", "resume"),
                            ("claude", "clear"), ("claude", "compact"),
                            ("codex", "fork"), ("fake", "fork")):
        got = dataclasses.replace(event("ready", source=source), harness=harness)
        assert not listeners.is_claude_fork(got)
        assert listeners.ask(reg, got, 2.0) == "comms at start", (harness, source)


def test_a_module_with_several_start_rows_gets_one_share_joined_in_declared_order():
    reg = registry(Entry("launcher", [("start", "listener_targets:silent"),
                                      ("start", "listener_targets:cache"),
                                      ("ready", "listener_targets:comms"),
                                      ("start", "listener_targets:comms")]),
                   order=("launcher",))
    assert listeners.ask(reg, event("start"), 2.0) == "cache context\n\ncomms at start"
    assert len(listeners.plan(reg).entries) == 1


def test_file_entries_are_read_and_a_missing_one_adds_nothing(tmp_path, caplog):
    brief = tmp_path / "brief.md"
    brief.write_text("the brief")
    missing = str(tmp_path / "gone.md")
    reg = registry(Entry("comms", [("start", "listener_targets:comms")]),
                   order=(str(brief), missing, "comms", "relative/file.md"))
    for _ in range(2):
        assert listeners.ask(reg, event("start"), 2.0) == "the brief\n\ncomms at start"
    logged = [r.message for r in caplog.records if "adds nothing" in r.message]
    assert len(logged) == 2                     # each bad entry once per endpoint
    assert dict(listeners.plan(reg).skipped) == {
        missing: "does not exist",
        "relative/file.md": "not an absolute path; write it from / or ~"}


def test_shares_pass_on_and_a_long_answer_is_cut_on_a_line_with_a_last_line():
    long = "\n".join(f"line {i:03d} " + "x" * 30 for i in range(100))
    out = listeners.share_out([("a", "short"), ("b", long), ("c", None)], 300)
    assert out.startswith("short\n\nline 000")
    assert len(out) <= 300
    last = out.splitlines()[-1]
    assert last.startswith("[turns: b cut at ") and last.endswith(" characters]")
    kept = out.split("\n\n", 1)[1].rsplit("\n", 1)[0]
    assert kept.endswith("x") and f"cut at {len(kept)} characters" in last
    # Equal shares when every answer is long.
    out = listeners.share_out([("a", long), ("b", long)], 400)
    assert out.count("[turns: ") == 2 and len(out) <= 400


def test_a_silent_entry_takes_no_room_wherever_it_stands(caplog):
    long = "\n".join(f"line {i:03d} " + "x" * 30 for i in range(100))
    answering = [("a", long), ("b", "short"), ("c", long), ("d", long)]
    for total in (300, 401, 9000):
        for silent in (None, ""):
            for at in range(len(answering) + 1):
                with_silent = answering[:at] + [("quiet", silent)] + answering[at:]
                assert (listeners.share_out(with_silent, total)
                        == listeners.share_out(answering, total))
    assert listeners.share_out([("a", None), ("b", "")], 300) is None
    # Every entry answering: the share is the total over all of them, as before.
    out = listeners.share_out([("a", long), ("b", long), ("c", long)], 300)
    assert out.count("[turns: ") == 3 and len(out) <= 300
    held = [r.message.rsplit("it held ", 1)[1] for r in caplog.records
            if r.message.startswith("start context of a cut")]
    assert held[-1] == "100)"


# -- kept start text -----------------------------------------------------------------------


def _lines(tag, count, width=30):
    return "\n".join(f"{tag} {i:03d} " + "x" * width for i in range(count))


def test_kept_text_is_whole_and_the_rest_is_shared_over_the_plain_texts():
    long = _lines("p", 100)
    instructions = _lines("k", 4)
    out = listeners.share_out([("a", long), ("b", long), ("c", long)], 600,
                              kept={"b": instructions})
    assert len(out) <= 600
    # b's kept text is whole, ahead of its plain text, and b keeps its place.
    a, b_kept, b_plain, c = out.split("\n\n")
    assert b_kept == instructions
    assert a.startswith("p 000") and b_plain.startswith("p 000") and c.startswith("p 000")
    assert out.count("[turns: ") == 3                    # every plain text is cut
    # The rest is shared equally: kept text and the separator before it come off the
    # total first, then each plain text holds a third less its own separator.
    left = 600 - len(instructions) - 2
    share = left // 3
    held = [share + (left - share * 3), share - 2, share - 2]
    for text, holds in zip((a, b_plain, c), held, strict=True):
        assert len(text) <= holds
        assert len(text) > holds - 40                     # cut on the last line that fits


def test_the_separator_between_an_entrys_kept_and_plain_text_comes_from_the_plain_share():
    instructions = "k" * 100
    # Kept text first in the list: no separator before it, two before its plain text.
    fits = 300 - 100 - 2
    out = listeners.share_out([("a", "p" * fits)], 300, kept={"a": instructions})
    assert out == instructions + "\n\n" + "p" * fits and len(out) == 300
    out = listeners.share_out([("a", "p" * (fits + 1))], 300, kept={"a": instructions})
    assert out.startswith(instructions + "\n\n") and "[turns: a cut at" in out
    assert len(out) <= 300
    # Kept text later in the list: the separator before it is counted with it. The 198
    # left are shared, 99 each; a answers 50 and passes 49 on, so b's plain text holds
    # 99 + 49 less the separator after its kept text.
    first = "f" * 50
    out = listeners.share_out([("a", first), ("b", "p" * 500)], 300,
                              kept={"b": instructions})
    head = first + "\n\n" + instructions + "\n\n"
    assert out.startswith(head)
    plain = out[len(head):]
    assert "[turns: b cut at" in plain and 140 < len(plain) <= 146


def test_an_entry_with_only_kept_text_takes_no_plain_share():
    long = _lines("p", 100)
    with_kept = listeners.share_out([("a", None), ("b", long)], 500, kept={"a": "kkk"})
    alone = listeners.share_out([("b", long)], 500 - 3 - 2)
    assert with_kept == "kkk\n\n" + alone
    # A kept text with nothing else is the whole answer, and no answer at all is None.
    assert listeners.share_out([("a", None)], 500, kept={"a": "kkk"}) == "kkk"
    assert listeners.share_out([("a", None)], 500, kept={"a": ""}) is None
    assert listeners.share_out([("a", None)], 500, kept={}) is None
    # An entry the list doesn't hold has no place for its kept text.
    assert listeners.share_out([("b", "plain")], 500, kept={"z": "kkk"}) == "plain"


def test_kept_texts_are_cut_only_when_together_they_pass_the_total(caplog):
    first = _lines("k", 5)
    second = _lines("m", 20)
    total = len(first) + 2 + len(second)
    # Together they fit exactly: both whole, and the plain texts are dropped.
    out = listeners.share_out([("a", "plain a"), ("b", "plain b")], total,
                              kept={"a": first, "b": second})
    assert out == first + "\n\n" + second
    assert any("dropped" in r.message for r in caplog.records)
    # One character short: the later kept text is cut on a line, in list order.
    out = listeners.share_out([("a", None), ("b", None)], total - 1,
                              kept={"a": first, "b": second})
    assert out.startswith(first + "\n\nm 000") and len(out) <= total - 1
    assert out.splitlines()[-1].startswith("[turns: b cut at ")
    # The first kept text alone passes the total: it is cut, and the second has no room.
    out = listeners.share_out([("a", None), ("b", None)], 100,
                              kept={"a": second, "b": first})
    assert out.startswith("m 000") and "[turns: a cut at " in out and len(out) <= 100
    assert "k 000" not in out


SHARES = [
    ([("a", "short"), ("b", _lines("p", 100)), ("c", None)], 300, {}),
    ([("a", _lines("p", 100)), ("b", _lines("q", 100))], 400, {"b": _lines("k", 4)}),
    ([("a", "plain a"), ("b", "plain b")], 50, {"a": _lines("k", 5), "b": _lines("m", 20)}),
    ([("a", None), ("b", None)], 100, {"a": _lines("m", 20), "b": _lines("k", 5)}),
    ([("a", None), ("b", "")], 300, {}),
    ([("a", "p" * 199)], 300, {"a": "k" * 100}),
]


@pytest.mark.parametrize(("answers", "total", "kept"), SHARES)
def test_share_out_joins_its_pieces_and_says_their_cut_lines_kept_first(
        caplog, answers, total, kept):
    caplog.set_level("DEBUG")
    pieces = listeners.share_pieces(answers, total, kept=kept)
    assert caplog.records == []
    joined = listeners.JOIN.join(t for p in pieces for t in (p.kept, p.plain) if t)
    assert listeners.share_out(answers, total, kept=kept) == (joined or None)
    said = [*(p.kept_said for p in pieces if p.kept_said),
            *(p.plain_said for p in pieces if p.plain_said)]
    assert [r.getMessage() for r in caplog.records] == [s[0] % s[1:] for s in said]
    # Each piece holds its entry's lengths before the share.
    for piece in pieces:
        plain = dict(answers).get(piece.entry) or ""
        assert (piece.kept_chars, piece.plain_chars) == (len(kept.get(piece.entry, "")),
                                                         len(plain))
    assert "p 000" not in repr(pieces) and "k 000" not in repr(pieces)


def test_cut_says_what_its_quiet_part_works_out(caplog):
    long = _lines("p", 50)
    for holds in (10, 200, len(long)):
        caplog.clear()
        fitted, said = listeners._fit(long, holds, "a")
        assert caplog.records == []
        assert listeners.cut(long, holds, "a") == fitted
        assert [r.getMessage() for r in caplog.records] == (
            [] if said is None else [said[0] % said[1:]])


def test_a_start_row_may_answer_kept_text_or_a_list_of_kept_and_plain_text():
    reg = registry(Entry("launcher", [("start", "listener_targets:kept"),
                                      ("start", "listener_targets:cache")]),
                   Entry("comms", [("start", "listener_targets:comms")]),
                   order=("comms", "launcher"))
    listener_targets.KEPT_ANSWER = turns.KeptText("keep me")
    assert (listeners.ask(reg, event("start"), 2.0)
            == "comms at start\n\nkeep me\n\ncache context")
    listener_targets.KEPT_ANSWER = [turns.KeptText("one"), "plain", 42,
                                    turns.KeptText("two"), turns.KeptText("")]
    assert (listeners.ask(reg, event("start"), 2.0)
            == "comms at start\n\none\n\ntwo\n\nplain\n\ncache context")
    listener_targets.KEPT_ANSWER = [None, 42]
    assert listeners.ask(reg, event("start"), 2.0) == "comms at start\n\ncache context"
    # Kept text wins the room: the other entries are cut by what it leaves.
    listener_targets.KEPT_ANSWER = turns.KeptText("k" * 8000)
    out = listeners.ask(reg, event("start"), 2.0)
    assert "k" * 8000 in out and len(out) <= 9000


def test_the_limit_is_clamped_to_the_harness_ceiling():
    long = "y" * 20_000
    reg = registry(Entry("comms", [("start", "listener_targets:big")]), order=("comms",),
                   limit=50_000)
    listener_targets.BIG = long
    for harness, ceiling in (("claude", 9500), ("codex", 9000), ("fake", 9000)):
        text = listeners.ask(reg, dataclasses.replace(event("start"), harness=harness), 2.0)
        assert len(text) <= ceiling and text.endswith("characters]")
    reg = registry(Entry("comms", [("start", "listener_targets:big")]), order=("comms",),
                   limit=100)
    assert len(listeners.ask(reg, event("start"), 2.0)) <= 100


def test_the_after_tool_stop_usage_and_codex_limits_events_load():
    reg = registry(Entry("usage", [(("after-tool", "stop", "usage", "codex_limits"),
                                    "listener_targets:silent")]))
    assert reg.broken == () and reg.notices == ()
    assert [ls.module for ls in reg.naming("after-tool")] == ["usage"]
    assert [ls.module for ls in reg.naming("codex_limits")] == ["usage"]
    assert [ls.module for ls in reg.naming("stop")] == ["usage"]
    assert listeners.RESERVED == ("tool",)


def test_stop_text_is_returned_in_module_order():
    reg = registry(
        Entry("zeta", [("stop", "listener_targets:comms")]),
        Entry("alpha", [("stop", "listener_targets:cache")]),
    )
    assert listeners.ask(reg, event("stop", turn_id="t-1"), 2.0) == \
        "cache context\n\ncomms at stop"


def test_a_row_naming_load_registers_beside_ready_and_gone():
    reg = registry(Entry("launcher", [(("ready", "load", "gone"),
                                       "listener_targets:silent")]))
    assert reg.broken == () and reg.notices == ()
    assert [ls.module for ls in reg.naming("load")] == ["launcher"]


def test_a_two_item_row_has_no_floor_and_a_third_item_carries_one():
    reg = registry(Entry("comms", [("start", "listener_targets:comms")]),
                   Entry("usage", [("after-tool", "listener_targets:silent",
                                    {"floor": "listener_targets:big"}),
                                   ("usage", "listener_targets:silent", {}),
                                   ("turn", "listener_targets:silent", None)]))
    by = {(ls.module, ls.target, tuple(sorted(ls.events))): ls.floor
          for ls in reg.listeners}
    assert by == {("comms", "listener_targets:comms", ("start",)): None,
                  ("usage", "listener_targets:silent", ("after-tool",)):
                      "listener_targets:big",
                  ("usage", "listener_targets:silent", ("usage",)): None,
                  ("usage", "listener_targets:silent", ("turn",)): None}
    assert reg.notices == () and reg.broken == ()


def test_an_unknown_option_is_ignored_and_named():
    reg = registry(Entry("usage", [("after-tool", "listener_targets:silent",
                                    {"floor": "listener_targets:big", "switch": "x"})]))
    assert [ls.floor for ls in reg.listeners] == ["listener_targets:big"]
    assert [n.module for n in reg.notices] == ["usage"]
    assert "doesn't know option 'switch'" in reg.notices[0].reason


def test_a_row_longer_than_three_items_loads_its_first_three_with_a_notice():
    reg = registry(Entry("comms", [("start", "listener_targets:comms",
                                    {"floor": "listener_targets:big"}, "later")]),
                   order=("comms",))
    assert [(ls.target, ls.floor) for ls in reg.listeners] == [
        ("listener_targets:comms", "listener_targets:big")]
    assert reg.notices and "older than the row" in reg.notices[0].reason
    assert "first three items" in reg.notices[0].reason


def test_a_listener_written_for_the_first_events_reads_the_longer_event():
    # Every field the after-tool and usage events add trails with a default, so the old
    # construction still works and the new fields read None.
    ev = event("prompt")
    assert (ev.cwd, ev.text, ev.origin, ev.agent_id, ev.record_path, ev.usage,
            ev.received_at, ev.payload, ev.kind, ev.is_error, ev.point, ev.tool,
            ev.tool_use_id, ev.own, ev.delivery_by, ev.delivery_senders,
            ev.opens, ev.deadline) == (None,) * 18
    names = [f.name for f in dataclasses.fields(turns.SessionEvent)]
    assert names[:8] == ["event", "harness", "session_id", "env", "source", "turn_id",
                         "outcome", "reason"]
    assert names[8:] == ["cwd", "agent_id", "tool", "tool_use_id", "is_error", "point",
                         "record_path", "text", "origin", "usage", "received_at",
                         "payload", "kind", "own", "delivery_by", "delivery_senders",
                         "opens", "deadline", "invocation", "child", "end", "recent_turns",
                         "tool_input", "tool_response", "tool_io_dropped", "api",
                         "reply_text", "interaction", "report_held", "acp_initialize"]
    full = turns.SessionEvent("after-tool", "claude", "s-1", {}, None, None, None, None,
                              "/w", "a-1", "Bash", "tu-1", is_error=False, point="after", record_path="/r.jsonl")
    assert (full.cwd, full.agent_id, full.point, full.record_path) == (
        "/w", "a-1", "after", "/r.jsonl")


def test_a_prompt_rows_wait_ms_lengthens_the_sessions_prompt_bound(caplog):
    reg = registry(
        Entry("comms", [("prompt", "listener_targets:silent",
                         {"wait_ms": "listener_targets:hold_ms"})]),
        Entry("alpha", [("prompt", "listener_targets:silent",
                         {"wait_ms": "listener_targets:bad_wait"}),
                        ("prompt", "listener_targets:silent",
                         {"wait_ms": "listener_targets:broken_wait"}),
                        ("start", "listener_targets:silent",
                         {"wait_ms": "listener_targets:hold_ms"})]))
    assert [ls.wait_ms for ls in reg.listeners if ls.module == "comms"] == [
        "listener_targets:hold_ms"]
    assert not reg.notices
    assert listeners.prompt_wait_ms(reg, {"HOLD_MS": "9000"}, 2000) == 9000
    assert listeners.prompt_wait_ms(reg, {"HOLD_MS": "500"}, 2000) == 2000
    assert listeners.prompt_wait_ms(reg, {}, 2000) == 2000       # None adds nothing
    assert "bad_wait" in caplog.text and "broken_wait" in caplog.text
    broken = registry(Entry("comms", [("prompt", "listener_targets:silent",
                                       {"wait_ms": 9000})]))
    assert broken.broken and "wait_ms" in broken.broken[0].reason


def test_the_endpoint_asks_a_prompt_within_its_prompt_bound(turns_env):
    from conftest import write_config
    from moxi_turns.endpoint import Endpoint

    reg = registry(Entry("comms", [("prompt", "listener_targets:slow",
                                    {"wait_ms": "listener_targets:hold_ms"})]))
    ep = Endpoint(FakeHarness(), registry=reg, env=dict(os.environ, HOLD_MS="1500"))
    assert (ep.listen_wait_s, ep.prompt_wait_s) == (2.0, 2.0)
    ep = Endpoint(FakeHarness(), registry=reg, env=dict(os.environ, HOLD_MS="3000"))
    assert ep.prompt_wait_s == 3.0
    write_config(turns_env, "[listen]\nwait_ms = 200\n")
    ep = Endpoint(FakeHarness(), registry=reg, env=dict(os.environ, HOLD_MS="1500"))
    assert (ep.listen_wait_s, ep.prompt_wait_s) == (0.2, 1.5)
    assert ep.prompt("hi", "composer") == "too late"     # slow answers in 1 s


# -- after-tool rows and floors ------------------------------------------------------------

def _after_reg(*entries):
    return listeners.load(entries, order=(), limit=0)


def test_after_tool_rows_join_in_module_order_and_faults_add_nothing(caplog):
    reg = _after_reg(Entry("zeta", [("after-tool", "listener_targets:after")]),
                     Entry("alpha", [("after-tool", "listener_targets:after"),
                                     ("after-tool", "listener_targets:broken"),
                                     ("after-tool", "listener_targets:not_text"),
                                     ("after-tool", "listener_targets:slow")]))
    rows = listeners.after_rows(reg)
    assert list(rows) == ["listener_targets:after", "listener_targets:broken",
                          "listener_targets:not_text", "listener_targets:slow",
                          "listener_targets:after#2"]
    at = listeners.AfterTool(rows, 0.3)
    ev = event("after-tool", tool="Bash", point="after")
    t0 = time.monotonic()
    assert at.ask(ev) == "after Bash\n\nafter Bash"
    assert time.monotonic() - t0 < 0.6
    assert at.ask(ev, ["listener_targets:after#2", "nobody"]) == "after Bash"
    assert at.ask(ev, []) is None
    # Each kind of fault is logged once per endpoint.
    at.ask(ev, ["listener_targets:broken"])
    assert sum("raised" in r.getMessage() for r in caplog.records) == 1
    at.close()


def test_an_after_tool_event_carries_its_deadline_the_arrival_plus_the_bound():
    rows = listeners.after_rows(_after_reg(Entry("u", [("after-tool",
                                                         "listener_targets:deadline")])))
    clock = iter([100.0, 100.0, 100.0, 100.0])
    at = listeners.AfterTool(rows, 0.3, clock=lambda: next(clock, 100.0))
    ev = event("after-tool", tool="Bash")
    assert ev.deadline is None
    assert at.ask(ev) == repr(100.3)
    at.close()
    # With the real clock, the deadline is ahead of the listener's own reading.
    at = listeners.AfterTool(rows, 0.3)
    before = time.monotonic()
    got = float(at.ask(ev))
    assert before + 0.3 <= got <= time.monotonic() + 0.3
    at.close()


def test_a_row_names_its_tools_as_a_list_or_one_name():
    reg = _after_reg(Entry("cloud", [("after-tool", "listener_targets:io",
                                      {"tools": ["RemoteTrigger", "Other"]}),
                                     ("after-tool", "listener_targets:io",
                                      {"tools": "RemoteTrigger"}),
                                     ("after-tool", "listener_targets:after")]))
    assert [ls.tools for ls in reg.listeners] == [
        frozenset({"RemoteTrigger", "Other"}), frozenset({"RemoteTrigger"}), frozenset()]
    assert reg.notices == () and reg.broken == ()
    at = listeners.AfterTool(listeners.after_rows(reg), 0.3)
    assert at.io_tools == ("Other", "RemoteTrigger")
    at.close()


@pytest.mark.parametrize("tools", [[""], [3], 7, {"a": 1}])
def test_tools_that_are_not_tool_names_refuse_the_row(tools):
    reg = _after_reg(Entry("cloud", [("after-tool", "listener_targets:io",
                                      {"tools": tools})]))
    assert reg.listeners == ()
    assert "tool names" in reg.broken[0].reason


@pytest.mark.parametrize("char", sorted(codex_hooks.UNSAFE_CHARS) + ["\n", "\x00"])
def test_a_tool_name_the_hook_command_cant_carry_refuses_only_its_row(char):
    reg = _after_reg(Entry("cloud", [("after-tool", "listener_targets:io",
                                      {"tools": ["RemoteTrigger", f"Remote{char}Trigger"]})]),
                     Entry("usage", [("after-tool", "listener_targets:io",
                                      {"tools": "Bash"})]))
    assert [ls.tools for ls in reg.listeners] == [frozenset({"Bash"})]
    (broken,) = reg.broken
    assert repr(char) in broken.reason and "hook command can't carry" in broken.reason
    at = listeners.AfterTool(listeners.after_rows(reg), 0.3)
    assert at.io_tools == ("Bash",)
    codex_hooks.hook_command("ping", codex_hooks.POST_TOOL, "h", 1.0,
                             io_tools=at.io_tools)
    at.close()


def test_tools_on_a_row_not_naming_after_tool_are_ignored_and_named():
    reg = _after_reg(Entry("cloud", [("usage", "listener_targets:silent",
                                      {"tools": ["RemoteTrigger"]})]))
    assert [ls.tools for ls in reg.listeners] == [frozenset()]
    assert "option 'tools' is for a row naming after-tool" in reg.notices[0].reason


def _io_rows():
    reg = _after_reg(Entry("cloud", [("after-tool", "listener_targets:io",
                                      {"tools": ["RemoteTrigger"]})]),
                     Entry("usage", [("after-tool", "listener_targets:io")]))
    return listeners.after_rows(reg)


def _io_calls():
    return sorted((c for c in listener_targets.CALLS if c[0] == "io"),
                  key=lambda c: (c[1], c[2] is None, c[4] is None))


def test_a_row_naming_a_tool_gets_its_input_and_response_and_no_other_row_does():
    rows = _io_rows()
    assert list(rows) == ["listener_targets:io", "listener_targets:io#2"]
    at = listeners.AfterTool(rows, 2.0)
    response = {"status": 200, "json": "x" * 200_000, "summary": "20 triggers"}
    at.ask(event("after-tool", tool="RemoteTrigger", tool_input={"action": "list"},
                 tool_response=response))
    at.ask(event("after-tool", tool="Bash", tool_input={"command": "ls"},
                 tool_response={"stdout": "a"}))
    _until_calls(4)
    # The row naming RemoteTrigger got it whole; the row naming nothing, and every
    # row's Bash call, got today's event.
    assert _io_calls() == [
        ("io", "Bash", None, None, None), ("io", "Bash", None, None, None),
        ("io", "RemoteTrigger", {"action": "list"}, response, None),
        ("io", "RemoteTrigger", None, None, None)]
    assert at.dropped() == {}
    at.close()


def test_a_dropped_pair_reaches_the_naming_row_flagged_logged_once_and_counted(caplog):
    rows = _io_rows()
    at = listeners.AfterTool(rows, 2.0)
    for _ in range(3):
        at.ask(event("after-tool", tool="RemoteTrigger", tool_io_dropped=True))
    _until_calls(6)
    assert _io_calls() == [("io", "RemoteTrigger", None, None, True)] * 3 \
        + [("io", "RemoteTrigger", None, None, None)] * 3
    assert sum("would not fit a message" in r.getMessage() for r in caplog.records) == 1
    assert at.dropped() == {"listener_targets:io": 3}
    at.close()


def _until_calls(n: int) -> None:
    deadline = time.monotonic() + PROC_WAIT_S
    while sum(c[0] == "io" for c in listener_targets.CALLS) < n:
        assert time.monotonic() < deadline, listener_targets.CALLS
        time.sleep(0.01)


def test_the_endpoint_forwards_a_named_tools_pair_and_counts_drops_in_session(
        make_endpoint):
    reg = _after_reg(Entry("cloud", [("after-tool", "listener_targets:io",
                                      {"tools": ["RemoteTrigger"]})]))
    ep, _ = make_endpoint(FakeHarness(), registry=reg)
    assert ep.after_tool_io == ("RemoteTrigger",)
    ep.after_tool("RemoteTrigger", tool_input={"action": "get"},
                  tool_response={"status": 200})
    ep.after_tool("RemoteTrigger", tool_input={"action": "get"},
                  tool_response={"status": 200}, tool_io_dropped=True)
    _until_calls(2)
    assert _io_calls() == [("io", "RemoteTrigger", {"action": "get"}, {"status": 200}, None),
                           ("io", "RemoteTrigger", None, None, True)]
    assert ep.session()["after_tool_dropped"] == {"listener_targets:io": 1}


def test_an_endpoint_with_no_drop_answers_session_without_the_count(make_endpoint):
    ep, _ = make_endpoint(FakeHarness(), registry=_after_reg(
        Entry("usage", [("after-tool", "listener_targets:io")])))
    assert ep.after_tool_io == ()
    assert "after_tool_dropped" not in ep.session()


def test_four_hung_calls_then_a_new_call_skips_the_row_at_once():
    listener_targets.HOLD.clear()
    rows = listeners.after_rows(_after_reg(Entry("u", [("after-tool",
                                                         "listener_targets:hang")])))
    at = listeners.AfterTool(rows, 0.2)
    ev = event("after-tool", tool="Bash")
    import concurrent.futures as cf
    with cf.ThreadPoolExecutor(8) as pool:
        # Eight at once: four are taken, four wait for a thread inside the bound and skip.
        results = list(pool.map(lambda _: at.ask(ev), range(8)))
    assert results == [None] * 8
    t0 = time.monotonic()
    assert at.ask(ev) is None                       # every thread hung: no wait
    assert time.monotonic() - t0 < 0.1
    listener_targets.HOLD.set()
    time.sleep(0.1)
    at.close()


def test_parallel_calls_each_reach_a_row():
    rows = listeners.after_rows(_after_reg(Entry("u", [("after-tool",
                                                         "listener_targets:after")])))
    at = listeners.AfterTool(rows, 0.5)
    import concurrent.futures as cf
    with cf.ThreadPoolExecutor(4) as pool:
        out = list(pool.map(lambda i: at.ask(event("after-tool", tool=f"T{i}",
                                                   agent_id=f"a{i}")), range(4)))
    assert out == [f"after T{i}" for i in range(4)]
    at.close()


def _floors(*rows, wait=0.3):
    reg = _after_reg(Entry("u", [("after-tool", "listener_targets:after", {"floor": f})
                                 if f else ("after-tool", "listener_targets:after")
                                 for f in rows]))
    sent = []
    return listeners.Floors(listeners.after_rows(reg), wait, send=sent.append), sent


def test_floors_read_at_refresh_and_after_a_call_and_are_sent_on_change_only():
    listener_targets.FLOOR["value"] = 40_000
    fl, sent = _floors("listener_targets:floor", None)
    assert fl.values() == {"listener_targets:after": 0, "listener_targets:after#2": 0}
    fl.refresh(event("ready"))
    assert sent == [{"listener_targets:after": 40_000, "listener_targets:after#2": 0}]
    fl.refresh(event("ready"))
    assert len(sent) == 1                           # nothing changed: nothing sent
    listener_targets.FLOOR["value"] = 0
    fl.after_call(fl.rows["listener_targets:after"], event("after-tool", agent_id="a1"))
    assert sent[-1]["listener_targets:after"] == 0
    fl.after_call(fl.rows["listener_targets:after#2"], event("turn"))  # no floor: no read
    assert len(sent) == 2


def _wait_for(call):
    deadline = time.monotonic() + PROC_WAIT_S
    while call not in listener_targets.CALLS:
        assert time.monotonic() < deadline, f"no {call} in {listener_targets.CALLS}"
        time.sleep(0.005)


@pytest.mark.parametrize("source", ["compact", "clear"])
def test_a_compact_or_clear_ready_reads_the_floor_of_its_own_and_keeps_the_newest(source):
    import threading

    gates = listener_targets.GATES
    gates.clear()
    listener_targets.FLOOR_BY.clear()
    listener_targets.FLOOR_BY.update({"ready": 50_000, "after-tool": 70_000})
    fl, sent = _floors("listener_targets:floor_held", wait=PROC_WAIT_S)
    row = "listener_targets:after"
    fl.refresh(event("ready", source="startup"))
    assert fl.values() == {row: 50_000}
    gates["after-tool"] = threading.Event()            # an after-tool read held open
    after = threading.Thread(target=fl.after_call,
                             args=(fl.rows[row], event("after-tool", tool="Bash")))
    after.start()
    _wait_for(("floor", "after-tool", None))
    gates["ready"] = threading.Event()                 # the ready's own read held too
    listener_targets.FLOOR_BY["ready"] = 30_000
    ready = threading.Thread(target=fl.refresh, args=(event("ready", source=source),))
    ready.start()
    _wait_for(("floor", "ready", source))              # its own read, with its own event
    assert fl.values() == {row: 0} and sent[-1] == {row: 0}   # 0 until that read answers
    gates["ready"].set()
    ready.join(PROC_WAIT_S)
    assert fl.values() == {row: 30_000}
    gates["after-tool"].set()                          # the older read finishes later
    after.join(PROC_WAIT_S)
    assert fl.values() == {row: 30_000}
    assert [v[row] for v in sent] == [50_000, 0, 30_000]
    fl.after_call(fl.rows[row], event("after-tool", tool="Bash"))
    assert fl.values() == {row: 70_000}                # a later read is the newest again


def test_another_ready_shares_a_running_read():
    import threading

    gates = listener_targets.GATES
    gates.clear()
    listener_targets.FLOOR_BY.clear()
    listener_targets.FLOOR_BY.update({"ready": 50_000, "after-tool": 70_000})
    fl, sent = _floors("listener_targets:floor_held", wait=PROC_WAIT_S)
    row = "listener_targets:after"
    gates["after-tool"] = threading.Event()
    after = threading.Thread(target=fl.after_call,
                             args=(fl.rows[row], event("after-tool", tool="Bash")))
    after.start()
    _wait_for(("floor", "after-tool", None))
    began = threading.Event()
    begin = fl._begin

    def _begin(*args):
        found = begin(*args)
        began.set()
        return found

    fl._begin = _begin
    ready = threading.Thread(target=fl.refresh, args=(event("ready", source="resume"),))
    ready.start()
    assert began.wait(PROC_WAIT_S)
    gates["after-tool"].set()
    after.join(PROC_WAIT_S)
    ready.join(PROC_WAIT_S)
    assert ("floor", "ready", "resume") not in listener_targets.CALLS
    assert fl.values() == {row: 70_000} and sent == [{row: 70_000}]


@pytest.mark.parametrize("target", ["listener_targets:floor_raises",
                                    "listener_targets:floor_text",
                                    "listener_targets:floor_slow",
                                    "listener_targets:missing"])
def test_a_floor_that_raises_overruns_or_answers_no_int_reads_0(target):
    listener_targets.FLOOR["value"] = 9
    fl, sent = _floors("listener_targets:floor", wait=0.2)
    fl.refresh(event("ready"))
    assert fl.values() == {"listener_targets:after": 9}
    bad = dataclasses.replace(fl.rows["listener_targets:after"], floor=target, _fn=None,
                              _floor_fn=None)
    fl2 = listeners.Floors({"r": bad}, 0.2, send=sent.append)
    fl2._values["r"] = 9
    t0 = time.monotonic()
    fl2.refresh(event("ready"))
    assert fl2.values() == {"r": 0}
    assert time.monotonic() - t0 < 0.5


def test_the_endpoint_asks_after_tool_rows_reads_floors_and_carries_cwd(make_endpoint):
    listener_targets.FLOOR["value"] = 5
    reg = _after_reg(Entry("usage", [("after-tool", "listener_targets:after",
                                      {"floor": "listener_targets:floor"}),
                                     (("prompt", "usage", "turn"), "listener_targets:seen")]))
    told = []

    class Fake(FakeHarness):
        record_path = "/p/S-1.jsonl"

        def floors_changed(self, values):
            told.append(values)

    ep, fake = make_endpoint(Fake(), registry=reg)
    assert ep.floors.values() == {"listener_targets:after": 0}
    ep.ready("startup", "s-1")
    assert told == [{"listener_targets:after": 5}]
    assert ep.after_tool("Bash", tool_use_id="u1", agent_id="a1", is_error=True) \
        == "after Bash"
    assert ("after", "Bash", "a1", True, "after", "/p/S-1.jsonl", fake.cwd) \
        in listener_targets.CALLS
    assert ep.after_tool("Bash", rows=[]) is None
    ep.prompt("hello", "composer")
    before = time.time()
    ep.usage({"rateLimits": [], "context": {"tokens": 3}})
    time.sleep(0.2)
    prompts = [c for c in listener_targets.CALLS if c[0] == "prompt"]
    assert prompts == [("prompt", fake.cwd, "hello", "composer", None, None)]
    (u,) = [c for c in listener_targets.CALLS if c[0] == "usage"]
    assert u[4] == {"rateLimits": [], "context": {"tokens": 3}} and u[5] >= before
    assert fake.cwd


def test_each_adapter_states_its_tool_points():
    from moxi_turns.claude_endpoint import ClaudeHarness
    from moxi_turns.codex import CodexHarness
    from moxi_turns.harness import Harness
    from moxi_turns.opencode import OpenCodeHarness

    assert Harness.tool_points() == {"pre": False, "after": False}
    assert Harness().after_tool_point() is None
    for cls in (ClaudeHarness, CodexHarness):
        assert cls.tool_points() == {"pre": True, "after": True}
    # OpenCode's are read from the plugin placed for this environment: none in a test.
    assert OpenCodeHarness.tool_points() == {"pre": False, "after": False}


def test_a_harness_with_a_pre_tool_point_and_no_after_tool_point_fires_at_pre(
        make_endpoint):
    """The pre-tool fallback: the same event fires before the call, `point` `pre`, and
    its text goes where the pre-tool point puts context."""
    listener_targets.CALLS.clear()
    reg = _after_reg(Entry("usage", [("after-tool", "listener_targets:after")]))

    class PreOnly(FakeHarness):
        @staticmethod
        def tool_points():
            return {"pre": True, "after": False}

        def pre_tool(self, tool):
            """The adapter's pre-tool hook: its context for the call."""
            point = self.after_tool_point()
            if point == "pre":
                return self.endpoint.after_tool(tool, tool_use_id="u1", point=point)
            return None

        def post_tool(self, tool):
            if self.after_tool_point() == "after":
                return self.endpoint.after_tool(tool, tool_use_id="u1")
            return None

    ep, fake = make_endpoint(PreOnly(), registry=reg)
    assert fake.after_tool_point() == "pre"
    assert fake.post_tool("Bash") is None
    assert fake.pre_tool("Bash") == "after Bash"
    assert [c[:5] for c in listener_targets.CALLS] == [("after", "Bash", None, None, "pre")]

    class Both(PreOnly):
        @staticmethod
        def tool_points():
            return {"pre": True, "after": True}

    listener_targets.CALLS.clear()
    ep, fake = make_endpoint(Both(), registry=reg)
    assert fake.after_tool_point() == "after"
    assert fake.pre_tool("Bash") is None
    assert fake.post_tool("Bash") == "after Bash"
    assert [c[:5] for c in listener_targets.CALLS] == [("after", "Bash", None, None, "after")]


# -- the start plan, read in public --------------------------------------------------------


@pytest.fixture
def installed(monkeypatch, turns_env):
    """The listener group `start_plan` reads, set by the test, and turns' config home."""
    from moxi import modules

    held = {"entries": []}
    monkeypatch.setattr(modules, "extensions", lambda group: list(held["entries"]))
    monkeypatch.setattr(modules, "present",
                        lambda name: name in {e.name for e in held["entries"]})
    return held


def test_the_start_plan_reads_the_list_shares_and_file_sizes_and_runs_nothing(
        installed, turns_env, tmp_path):
    from conftest import write_config

    brief = tmp_path / "brief.md"
    brief.write_text("b" * 1234)
    installed["entries"] = [Entry("comms", [("start", "listener_targets:comms")]),
                            Entry("launcher", [("start", "listener_targets:cache")]),
                            Entry("cache", [("start", "listener_targets:cache")])]
    write_config(turns_env, f'[start]\norder = ["launcher", {toml_string(brief)}, "comms", '
                            f'"notes", "comms", {toml_string(tmp_path / "gone.md")}]\n'
                            'limit_chars = 0\n')
    got = turns.start_plan("claude")
    assert isinstance(got, turns.StartPlan)
    assert (got.harness, got.total, got.limit, got.ceiling) == ("claude", 9500, 0, 9500)
    # 9500 over three: the first holds 3166 and the remainder 2; a later one 3166 less
    # the separator before it.
    # A module the list does not name is asked too: it follows the list's entries, with
    # what their nominal shares leave, which is nothing here.
    assert got.entries == (turns.StartEntry("launcher", "listener", 3168),
                           turns.StartEntry(str(brief), "file", 3164, 1234),
                           turns.StartEntry("comms", "listener", 3164),
                           turns.StartEntry("cache", "listener", 0, is_unlisted=True))
    assert dict(got.skipped) == {
        "notes": "not installed", "comms": "listed twice; the first counts",
        str(tmp_path / "gone.md"): "does not exist"}
    assert listener_targets.CALLS == []                  # no listener ran
    # Each share is what the start itself holds for the entry: filled to its share,
    # every entry goes in whole, and one character more is cut.
    full = [(e.name, "z" * e.share) for e in got.entries if not e.is_unlisted]
    assert len(listeners.share_out(full, got.total)) == got.total
    assert "[turns: " not in listeners.share_out(full, got.total)
    full[1] = (full[1][0], full[1][1] + "z")
    assert f"[turns: {brief} cut at" in listeners.share_out(full, got.total)


def test_the_start_plan_limits_to_the_harness_and_reads_a_file_up_to_the_total(
        installed, turns_env, tmp_path):
    from conftest import write_config

    brief = tmp_path / "brief.md"
    brief.write_text("x" * 20_000)
    write_config(turns_env, f'[start]\norder = [{toml_string(brief)}]\nlimit_chars = 50000\n')
    got = turns.start_plan("codex")
    assert (got.total, got.limit, got.ceiling) == (9000, 50000, 9000)
    assert got.entries == (turns.StartEntry(str(brief), "file", 9000, 9000),)
    write_config(turns_env, f'[start]\norder = [{toml_string(brief)}]\nlimit_chars = 100\n')
    assert turns.start_plan("opencode").entries[0] == turns.StartEntry(str(brief), "file",
                                                                       100, 100)


def test_the_start_plan_reads_the_config_from_the_env_it_is_given(installed, turns_env,
                                                                    tmp_path):
    from conftest import write_config

    other = tmp_path / "other-cfg"
    (other / "turns").mkdir(parents=True)
    (other / "turns" / "config.toml").write_text('[start]\norder = []\nlimit_chars = 10\n')
    write_config(turns_env, '[start]\norder = ["comms"]\n')
    installed["entries"] = [Entry("comms", [("start", "listener_targets:comms")])]
    assert [e.name for e in turns.start_plan("claude").entries] == ["comms"]
    got = turns.start_plan("claude", env=dict(os.environ, MOXI_TURNS_CONFIG_HOME=str(other)))
    assert got.entries == (turns.StartEntry("comms", "listener", 10, is_unlisted=True),)
    assert got.total == 10 and got.skipped == ()


def test_the_start_plan_takes_kept_lengths_from_its_caller(installed, turns_env, tmp_path):
    from conftest import write_config

    brief = tmp_path / "brief.md"
    brief.write_text("b" * 10)
    installed["entries"] = [Entry("comms", [("start", "listener_targets:comms")]),
                            Entry("launcher", [("start", "listener_targets:cache")])]
    write_config(turns_env, f'[start]\norder = ["comms", "launcher", {toml_string(brief)}]\n'
                            'limit_chars = 3000\n')
    got = turns.start_plan("claude", kept_chars={"launcher": 1000, str(brief): 500,
                                                 "notes": 400})
    # The launcher's kept 1000 and the separator before it come off first; the 1998 left
    # is split over three plain texts, each later one, and the launcher's after its own
    # kept text, less a separator. A file entry and an entry off the list keep nothing.
    assert got.entries == (turns.StartEntry("comms", "listener", 666, kept_chars=0),
                           turns.StartEntry("launcher", "listener", 664, kept_chars=1000),
                           turns.StartEntry(str(brief), "file", 664, 10))
    assert listener_targets.CALLS == []
    # Filled to its plan, the start puts every entry in whole and fills the total.
    plain = [(e.name, "z" * e.share) for e in got.entries]
    kept = {"launcher": "k" * 1000}
    out = listeners.share_out(plain, got.total, kept=kept)
    assert len(out) == got.total and "[turns: " not in out
    plain[1] = (plain[1][0], plain[1][1] + "z")
    assert "[turns: launcher cut at" in listeners.share_out(plain, got.total, kept=kept)
    # Kept lengths past the total: a kept text holds what is left, or none.
    got = turns.start_plan("claude", kept_chars={"comms": 2990, "launcher": 500})
    # The launcher's 8 left would hold no more than its cut line, so it holds none; the
    # 10 left is shared over the plain texts.
    assert [(e.share, e.kept_chars) for e in got.entries] == [(2, 2990), (1, 0), (1, 0)]
    got = turns.start_plan("claude", kept_chars={"comms": 5000})
    assert got.entries[0].kept_chars == 3000 and got.entries[0].share == 0
    # No kept lengths: the shares are as before.
    assert [e.share for e in turns.start_plan("claude").entries] == [1000, 998, 998]
    assert turns.SMALLEST_START_CHARS == min(listeners.START_CEILINGS.values())


def test_the_start_plan_refuses_a_harness_turns_does_not_know():
    with pytest.raises(ValueError, match="harness"):
        turns.start_plan("fake")


# -- run entries ---------------------------------------------------------------------------

def _program(tmp_path, name, body):
    """A program in tmp_path that runs Python; `body` is its code after the imports. Its
    path is the one returned (`name.exe` on Windows). It ends its lines with `\\n` on
    every system, so what it prints reads the same everywhere."""
    return console_script(tmp_path, name, (
        "import json, os, subprocess, sys, time\n"
        "sys.stdout.reconfigure(newline='\\n')\n"
        # A child that outlives it: a session of its own, or on Windows out of its job.
        "AWAY = ({'start_new_session': True} if os.name == 'posix' else\n"
        "        {'creationflags': subprocess.DETACHED_PROCESS\n"
        "         | subprocess.CREATE_BREAKAWAY_FROM_JOB})\n"
        "SLEEP = [sys.executable, '-c', 'import time; time.sleep(30)']\n"
        f"{body}\n"))


def _alive(pid):
    # A killed child of the program is a zombie until init reaps it.
    try:
        return psutil.Process(pid).status() != psutil.STATUS_ZOMBIE
    except psutil.Error:
        return False


def test_the_run_test_comes_before_the_file_test():
    assert listeners.is_run_entry("run:~/x") and not listeners.is_file_entry("run:~/x")
    assert listeners.is_run_entry("run:/a/b") and not listeners.is_file_entry("run:/a/b")
    assert listeners.is_file_entry("~/x") and not listeners.is_run_entry("~/x")
    assert not listeners.is_run_entry("comms") and not listeners.is_file_entry("comms")


def test_a_run_entry_adds_its_output_on_exit_0_and_gets_the_starts_facts(tmp_path):
    prog = _program(tmp_path, "facts", (
        "facts = json.load(sys.stdin)\n"
        "print(sys.argv[1], facts['harness'], facts['session_id'], facts['source'],\n"
        "      facts['cwd'] == os.getcwd(), os.environ.get('HOME'),\n"
        # Windows has no process group to read: turns starts it in a new one there too.
        "      os.getpgrp() == os.getpid() if hasattr(os, 'getpgrp') else True)"))
    reg = registry(Entry("comms", [("start", "listener_targets:comms")]),
                   order=("comms", f"run:{prog}"))
    for source in ("startup", "resume", "clear", "compact"):
        got = listeners.ask(reg, event("ready", source=source, cwd=str(tmp_path)), 5.0)
        assert got == f"comms at start\n\n{source} fake s-1 {source} True /h True\n"


def test_a_run_entry_with_a_home_path_is_expanded(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))      # what `~` reads on Windows
    hello = _program(tmp_path, "hello", "print('hello')")
    reg = registry(order=(f"run:~/{hello.name}",))
    assert listeners.ask(reg, event("start", source="startup"), 5.0) == "hello\n"


def test_empty_output_passes_its_share_on(tmp_path):
    quiet = _program(tmp_path, "quiet", "pass")
    reg = registry(Entry("comms", [("start", "listener_targets:comms")]),
                   order=(f"run:{quiet}", "comms"))
    assert listeners.ask(reg, event("start", source="startup"), 5.0) == "comms at start"


def test_a_failing_missing_unrunnable_or_non_utf8_run_entry_adds_nothing(tmp_path, caplog):
    fails = _program(tmp_path, "fails", "print('not this'); sys.exit(3)")
    binary = _program(tmp_path, "binary", "sys.stdout.buffer.write(b'\\xff\\xfe')")
    plain = tmp_path / "plain"
    plain.write_text("#!/bin/sh\necho no\n")
    missing = tmp_path / "gone"
    order = (f"run:{fails}", f"run:{binary}", f"run:{plain}", f"run:{missing}",
             "run:relative/prog", "comms")
    reg = registry(Entry("comms", [("start", "listener_targets:comms")]), order=order)
    for _ in range(2):
        assert listeners.ask(reg, event("start", source="startup"), 5.0) == "comms at start"
    logged = [r.message for r in caplog.records if "adds nothing" in r.message]
    assert len(logged) == 5                     # each bad entry once per endpoint
    assert any("exited with 3" in m for m in logged)
    assert any("not UTF-8" in m for m in logged)
    skipped = {f"run:{missing}": "does not exist",
               "run:relative/prog": "not an absolute path; write it from / or ~"}
    if os.name == "posix":
        skipped[f"run:{plain}"] = "is not executable"
    else:
        # Windows has no execute bit: the file is run, and can't start.
        assert any(m.startswith(f"start list entry run:{plain} adds nothing: it cannot start")
                   for m in logged)
    assert dict(listeners.plan(reg).skipped) == skipped


@pytest.mark.skipif(os.name != "posix", reason="a process group is killed on POSIX only; "
                    "on Windows turns stops the program alone")
def test_at_the_bound_turns_stops_waiting_and_kills_the_programs_group(tmp_path):
    pids = tmp_path / "pids"
    slow = _program(tmp_path, "slow", (
        "child = subprocess.Popen(SLEEP)\n"
        f"open({str(pids)!r}, 'w').write(f'{{os.getpid()}} {{child.pid}}')\n"
        "time.sleep(30)\nprint('too late')"))
    reg = registry(Entry("comms", [("start", "listener_targets:comms")]),
                   order=(f"run:{slow}", "comms"))
    began = time.monotonic()
    ev = event("start", source="startup")
    ev = dataclasses.replace(ev, env={**ev.env, "PATH": os.environ["PATH"]})
    assert listeners.ask(reg, ev, 0.8) == "comms at start"
    assert time.monotonic() - began < 3
    program, child = map(int, pids.read_text().split())
    deadline = time.monotonic() + PROC_WAIT_S
    while (_alive(program) or _alive(child)) and time.monotonic() < deadline:
        time.sleep(0.05)
    assert not _alive(program) and not _alive(child)


def test_a_detached_child_outlives_the_bound(tmp_path):
    done = tmp_path / "done"
    starter = _program(tmp_path, "starter", (
        "subprocess.Popen([sys.executable, '-c', 'import time, sys; time.sleep(1.2); "
        "open(sys.argv[1], \"w\").write(\"ran\")', "
        f"{str(done)!r}], stdout=subprocess.DEVNULL, "
        "stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, **AWAY)\n"
        "time.sleep(30)"))
    reg = registry(order=(f"run:{starter}",))
    assert listeners.ask(reg, event("start", source="startup"), 0.5) is None
    deadline = time.monotonic() + PROC_WAIT_S
    while not done.exists() and time.monotonic() < deadline:
        time.sleep(0.05)
    assert done.read_text() == "ran"


def test_a_program_that_exits_while_its_child_holds_stdout_is_logged_as_exited(
        tmp_path, caplog):
    pids = tmp_path / "pids"

    def holder(name, code):
        # Prints, starts a detached child that holds its stdout, and exits with `code`.
        return _program(tmp_path, name, (
            "print('kept?', flush=True)\n"
            # Its stdout given by name: Windows hands a child no handle it isn't given.
            "child = subprocess.Popen(SLEEP, stdout=sys.stdout, **AWAY)\n"
            f"open({str(pids)!r}, 'a').write(f'{{child.pid}}\\n')\n"
            f"sys.exit({code})"))

    clean, failed = holder("clean", 0), holder("failed", 3)
    running = _program(tmp_path, "running", "print('x', flush=True); time.sleep(30)")
    reg = registry(Entry("comms", [("start", "listener_targets:comms")]),
                   order=(f"run:{clean}", f"run:{failed}", f"run:{running}", "comms"))
    ev = event("start", source="startup")
    ev = dataclasses.replace(ev, env={**ev.env, "PATH": os.environ["PATH"]})
    try:
        assert listeners.ask(reg, ev, 0.6) == "comms at start"

        def logged():
            return dict(m.removeprefix("start list entry ").split(" adds nothing: ", 1)
                        for m in (r.message for r in caplog.records) if "adds nothing" in m)

        deadline = time.monotonic() + PROC_WAIT_S
        while len(logged()) < 3 and time.monotonic() < deadline:
            time.sleep(0.05)
        # A Windows exit code after the stop can't tell an exit from the stop.
        assert logged() == {
            f"run:{clean}": "it exited, but its output stayed open past 600 ms "
                            "(a process it started still holds it)",
            f"run:{failed}": "it exited with 3, and its output stayed open past 600 ms "
                             "(a process it started still holds it)"
                             if os.name == "posix" else "it ran past 600 ms and was stopped",
            f"run:{running}": "it ran past 600 ms and was stopped"}
        children = [int(p) for p in pids.read_text().split()]
        assert len(children) == 2 and all(_alive(c) for c in children)  # left to live on
    finally:
        for c in (int(p) for p in pids.read_text().split()) if pids.exists() else ():
            try:
                psutil.Process(c).kill()
            except psutil.Error:
                pass


def test_the_start_plan_lists_a_run_entry_and_runs_none(installed, turns_env, tmp_path):
    from conftest import write_config

    marker = tmp_path / "ran"
    prog = _program(tmp_path, "prog", f"open({str(marker)!r}, 'w').write('x')")
    gone = tmp_path / "gone"
    write_config(turns_env, f'[start]\norder = [{toml_string(f"run:{prog}")}, '
                            f'{toml_string(f"run:{gone}")}]\n')
    got = turns.start_plan("claude")
    assert got.entries == (turns.StartEntry(f"run:{prog}", "run", 9500),)
    assert dict(got.skipped) == {f"run:{tmp_path / 'gone'}": "does not exist"}
    time.sleep(0.2)
    assert not marker.exists()


def _seen_env(monkeypatch):
    """The env each `Popen` in this process is given, in call order."""
    seen = []
    real = subprocess.Popen

    def popen(*args, **kwargs):
        seen.append(kwargs.get("env", None))
        return real(*args, **kwargs)

    monkeypatch.setattr(subprocess, "Popen", popen)
    return seen


def test_a_run_entry_with_an_empty_env_is_given_a_copy_of_this_env(tmp_path, monkeypatch):
    """An event with an empty env starts its program with a copy of this process's env."""
    monkeypatch.setenv("MOXI_START_MARK", "from-this-process")
    seen = _seen_env(monkeypatch)
    prog = _program(tmp_path, "show",
                    "print(os.environ.get('MOXI_START_MARK', 'absent'))")
    reg = registry(order=(f"run:{prog}",))
    ev = dataclasses.replace(event("start", source="startup"), env={})
    assert listeners.ask(reg, ev, 5.0) == "from-this-process\n"
    assert len(seen) == 1
    got = seen[0]
    assert isinstance(got, dict) and got is not os.environ
    assert got == dict(os.environ)
    assert got["MOXI_START_MARK"] == "from-this-process"


def test_a_run_entry_with_an_env_is_given_that_env_alone(tmp_path, monkeypatch):
    """An event that names an env starts its program with that env and nothing else."""
    monkeypatch.setenv("MOXI_START_MARK", "from-this-process")
    seen = _seen_env(monkeypatch)
    prog = _program(tmp_path, "show",
                    "print(os.environ.get('ONLY', ''), "
                    "os.environ.get('MOXI_START_MARK', 'absent'))")
    reg = registry(order=(f"run:{prog}",))
    given = {"HOME": "/h", "ONLY": "this"}
    ev = dataclasses.replace(event("start", source="startup"), env=given)
    assert listeners.ask(reg, ev, 5.0) == "this absent\n"
    assert seen == [dict(given)]
    assert "MOXI_START_MARK" not in seen[0]
