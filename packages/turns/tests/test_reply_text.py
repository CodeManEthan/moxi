"""Main-loop `after-tool` and `turn` events: `own` and `reply_text`, row option
validation, selective delivery to asking rows, Claude Code leg reads, headless Claude
host reads, and turn-answer fallback for harnesses without mid-turn reads."""

from __future__ import annotations

import io
import os
import sys
import threading
import time
from dataclasses import dataclass

import pytest

from fake_harness import FakeHarness
from moxi_turns import claude_endpoint, claude_host, claude_leg as leg, listeners
from moxi_turns.endpoint import Endpoint
from moxi_turns.listeners import Listener, Registry

pytestmark = pytest.mark.skipif(
    sys.platform == "win32",
    reason="these endpoint tests require the Unix-domain fake harness transport",
)

SEEN: list[tuple[str, object]] = []
LOCK = threading.Lock()


def record_asking(event):
    with LOCK:
        SEEN.append(("asking", event))
    return None


def record_plain(event):
    with LOCK:
        SEEN.append(("plain", event))
    return None


def record_declining(event):
    with LOCK:
        SEEN.append(("declining", event))
    return None


def want_yes(env):
    return env.get("WANT_REPLY", "1") == "1"


def want_no(_env):
    return False


def want_none(_env):
    return None


def want_bad(_env):
    return "yes"


def want_raises(_env):
    raise RuntimeError("boom")


@dataclass
class _Entry:
    name: str
    rows: list

    def load(self):
        return type("Mod", (), {"LISTENERS": self.rows})


def _clear():
    with LOCK:
        SEEN.clear()


def _wait_seen(count: int, *, timeout_s: float = 2.0) -> list[tuple[str, object]]:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        with LOCK:
            if len(SEEN) >= count:
                return list(SEEN)
        time.sleep(0.01)
    with LOCK:
        return list(SEEN)


# -- listener option parsing and wants_reply_text ----------------------------------------


def test_reply_text_option_loads_for_after_tool_and_turn_and_warns_otherwise():
    reg = listeners.load([
        _Entry("launcher", [
            (("after-tool",), f"{__name__}:record_asking",
             {"reply_text": f"{__name__}:want_yes"}),
            (("turn",), f"{__name__}:record_asking",
             {"reply_text": f"{__name__}:want_yes"}),
            (("after-tool", "turn"), f"{__name__}:record_plain",
             {"reply_text": f"{__name__}:want_no"}),
        ]),
    ], order=(), limit=0)
    assert reg.broken == () and reg.notices == ()
    assert [ls.reply_text for ls in reg.listeners] == [
        f"{__name__}:want_yes", f"{__name__}:want_yes", f"{__name__}:want_no",
    ]
    assert listeners.reply_text_wanted(reg, "after-tool", {"WANT_REPLY": "1"}) is True
    assert listeners.reply_text_wanted(reg, "turn", {"WANT_REPLY": "1"}) is True
    assert listeners.reply_text_wanted(reg, "after-tool", {"WANT_REPLY": "0"}) is False

    ignored = listeners.load([
        _Entry("other", [
            (("prompt",), f"{__name__}:record_plain",
             {"reply_text": f"{__name__}:want_yes"}),
        ]),
    ], order=(), limit=0)
    assert ignored.broken == ()
    assert [ls.reply_text for ls in ignored.listeners] == [None]
    assert ignored.notices and "option 'reply_text'" in ignored.notices[0].reason

    broken = listeners.load([
        _Entry("bad", [
            (("turn",), f"{__name__}:record_plain", {"reply_text": True}),
        ]),
    ], order=(), limit=0)
    assert broken.broken and "reply_text" in broken.broken[0].reason


def test_wants_reply_text_handles_none_non_bool_and_faults(caplog):
    for fn_name in ("want_none", "want_bad", "want_raises"):
        ls = Listener("m", frozenset({"turn"}), f"{__name__}:record_plain",
                      reply_text=f"{__name__}:{fn_name}")
        assert listeners.wants_reply_text(ls, {}) is False
    missing = Listener("m", frozenset({"turn"}), f"{__name__}:record_plain",
                       reply_text="no_such_module_xyz:fn")
    assert listeners.wants_reply_text(missing, {}) is False
    assert "not a bool" in caplog.text
    assert "want_raises" in caplog.text


# -- own tracking and selective reply_text delivery on Endpoint --------------------------


def _reply_registry() -> Registry:
    return Registry(listeners=(
        Listener("alpha", frozenset({"after-tool", "turn"}), f"{__name__}:record_asking",
                 reply_text=f"{__name__}:want_yes"),
        Listener("beta", frozenset({"after-tool", "turn"}), f"{__name__}:record_plain"),
        Listener("gamma", frozenset({"after-tool", "turn"}), f"{__name__}:record_declining",
                 reply_text=f"{__name__}:want_no"),
    ))


def test_own_tracks_opening_and_joining_prompts_on_after_tool_and_turn(make_endpoint):
    _clear()
    harness = FakeHarness()
    ep, _ = make_endpoint(harness, registry=_reply_registry())

    # 1. Turn opened by the person's own prompt, later joined by a non-own steer.
    ep.prompt("person question", "composer")
    ep.turn_started("t1")
    ep.after_tool("Read", tool_use_id="u1")
    ep.prompt("steered note", None, opens=False)
    ep.after_tool("Grep", tool_use_id="u2")
    ep.turn_ended("t1", "answer", answer="final 1")

    got = _wait_seen(9)
    asking = [ev for tag, ev in got if tag == "asking"]
    assert [(ev.event, ev.tool, ev.own) for ev in asking] == [
        ("after-tool", "Read", True),
        ("after-tool", "Grep", True),
        ("turn", None, True),
    ]

    # 2. Turn opened by a delivery: own is False until the person joins it.
    _clear()
    d = ep.deliver("from comms", by="comms")
    ep.prompt("from comms", None, delivery_id=d.id, opens=True)
    ep.turn_started("t2", d.id)
    ep.after_tool("Read", tool_use_id="u3")
    ep.prompt("person chimes in", "composer", opens=False)
    ep.after_tool("Grep", tool_use_id="u4")
    ep.turn_ended("t2", "answer", answer="final 2")

    got = _wait_seen(9)
    asking = [ev for tag, ev in got if tag == "asking"]
    assert [(ev.event, ev.tool, ev.own) for ev in asking] == [
        ("after-tool", "Read", False),
        ("after-tool", "Grep", True),
        ("turn", None, True),
    ]

    # 3. Turn opened by a delivery alone stays own=False through turn end.
    _clear()
    d2 = ep.deliver("wake line", by="turns")
    ep.prompt("wake line", None, delivery_id=d2.id, opens=True)
    ep.turn_started("t3", d2.id)
    ep.after_tool("Bash", tool_use_id="u5")
    ep.turn_ended("t3", "answer", answer="final 3")

    got = _wait_seen(6)
    asking = [ev for tag, ev in got if tag == "asking"]
    assert [(ev.event, ev.tool, ev.own) for ev in asking] == [
        ("after-tool", "Bash", False),
        ("turn", None, False),
    ]


def test_own_works_when_turn_starts_before_prompt_and_resets_on_clear(make_endpoint):
    _clear()
    harness = FakeHarness()
    ep, _ = make_endpoint(harness, registry=_reply_registry())

    # Codex ordering: turn_started arrives before UserPromptSubmit.
    ep.turn_started("t1")
    ep.prompt("person typed", "composer", opens=True)
    ep.after_tool("Bash", tool_use_id="u1")
    ep.turn_ended("t1", "answer", answer="done")

    got = _wait_seen(6)
    asking = [ev for tag, ev in got if tag == "asking"]
    assert [(ev.event, ev.own) for ev in asking] == [("after-tool", True), ("turn", True)]

    # A clear resets any pending own flag from a prompt whose turn never started.
    _clear()
    ep.prompt("dropped before clear", "composer", opens=True)
    ep.ready("clear", "S-2")
    ep.turn_started("t2")
    ep.turn_ended("t2", "answer", answer="after clear")

    got = _wait_seen(3)
    asking = [ev for tag, ev in got if tag == "asking"]
    assert [(ev.event, ev.own) for ev in asking] == [("turn", False)]


def test_reply_text_reaches_only_asking_rows_and_skips_subagents_and_unasked_rows(make_endpoint):
    _clear()
    calls = 0
    current = ["checking files"]

    def read_reply():
        nonlocal calls
        calls += 1
        return current[0]

    harness = FakeHarness()
    harness.reply_text = read_reply
    ep, _ = make_endpoint(harness, registry=_reply_registry())

    ep.prompt("look into this", "composer")
    ep.turn_started("t1")

    # Subagent after-tool leaves own and reply_text None and never calls harness.
    ep.after_tool("Read", tool_use_id="sub-1", agent_id="agent-7")
    assert calls == 0
    sub_events = _wait_seen(3)
    assert all(ev.own is None and ev.reply_text is None for _, ev in sub_events)

    # Filtered rows containing only the non-asking row never call harness.
    _clear()
    ep.after_tool("Read", tool_use_id="u-plain", rows=[f"{__name__}:record_plain"])
    assert calls == 0
    plain_only = _wait_seen(1)
    assert plain_only[0][1].own is True and plain_only[0][1].reply_text is None

    # Main-loop after-tool reads live once and hands reply_text only to the asking row.
    _clear()
    ep.after_tool("Read", tool_use_id="u1")
    assert calls == 1
    by_tag = dict(_wait_seen(3))
    assert by_tag["asking"].reply_text == "checking files"
    assert by_tag["plain"].reply_text is None
    assert by_tag["declining"].reply_text is None

    # Turn end reads live again (now including final text) and masks non-asking rows.
    _clear()
    current[0] = "checking files\n\nall done"
    ep.turn_ended("t1", "answer", answer="all done")
    assert calls == 2
    by_tag = dict(_wait_seen(3))
    assert by_tag["asking"].reply_text == "checking files\n\nall done"
    assert by_tag["plain"].reply_text is None
    assert by_tag["declining"].reply_text is None


def test_harness_without_mid_turn_read_gives_reply_text_on_turn_from_answer(make_endpoint):
    _clear()
    harness = FakeHarness()   # base Harness.reply_text() returns None
    ep, _ = make_endpoint(harness, registry=_reply_registry())

    ep.prompt("question", "composer")
    ep.turn_started("t1")
    ep.after_tool("Bash", tool_use_id="u1")
    ep.turn_ended("t1", "answer", answer="codex or pi final text")

    got = _wait_seen(6)
    asking = [ev for tag, ev in got if tag == "asking"]
    assert [(ev.event, ev.own, ev.reply_text) for ev in asking] == [
        ("after-tool", True, None),
        ("turn", True, "codex or pi final text"),
    ]


def test_harness_reply_text_error_logs_and_falls_back_on_turn(make_endpoint, caplog):
    _clear()
    harness = FakeHarness()

    def broken():
        raise OSError("runner busy")

    harness.reply_text = broken
    ep, _ = make_endpoint(harness, registry=_reply_registry())

    ep.prompt("question", "composer")
    ep.turn_started("t1")
    ep.after_tool("Read", tool_use_id="u1")
    ep.turn_ended("t1", "answer", answer="fallback answer")

    got = _wait_seen(6)
    asking = [ev for tag, ev in got if tag == "asking"]
    assert [(ev.event, ev.reply_text) for ev in asking] == [
        ("after-tool", None),
        ("turn", "fallback answer"),
    ]
    assert "reply_text: the harness gave none" in caplog.text


def test_held_turn_keeps_own_and_reply_text_until_released(make_endpoint):
    _clear()
    harness = FakeHarness()
    harness.reply_text = lambda: "held turn reply"
    ep, _ = make_endpoint(harness, registry=_reply_registry())

    ep.prompt("person raced ahead", "composer", opens=True)
    ep.turn_started("t-held", held=True)
    ep.turn_ended("t-held", "answer", answer="held answer")
    assert _wait_seen(1, timeout_s=0.1) == []
    ep.turn_released("t-held")

    by_tag = dict(_wait_seen(3))
    assert by_tag["asking"].own is True
    assert by_tag["asking"].reply_text == "held turn reply"
    assert by_tag["plain"].reply_text is None


# -- Claude Code leg: LINE_REPLY / PATH_REPLY on after-tool and turn.complete ------------


def test_claude_endpoint_reads_reply_text_over_the_leg_without_deadlock(turns_env, tmp_path):
    from claude_runner import FakeRunner, pipe_pair
    from conftest import end_endpoint

    _clear()
    reader, writer = pipe_pair()
    harness = claude_endpoint.ClaudeHarness(writer, pid=os.getpid(), cwd=str(tmp_path))
    ep = Endpoint(harness, registry=_reply_registry())
    ep.prepare()
    harness.serve(str(ep.dir / "mod.sock"))
    runner = FakeRunner(reader)
    assert harness.first_line()
    runner.wait_first()
    try:
        runner.session("S-claude")
        ep.open()

        runner.post(leg.PATH_CONTEXT, {
            "event": "prompt", "source": None, "session_id": "S-claude",
            "text": "check status", "origin": "composer", "opens": True,
        })
        runner.turn_start("T1")

        runner.reply_text = "first visible text"
        runner.post(leg.PATH_AFTER_TOOL, {
            "call": {"tool": "Read", "tool_use_id": "u1", "agentId": None, "is_error": False},
            "rows": [f"{__name__}:record_asking", f"{__name__}:record_plain"],
        })
        runner.reply_text = "first visible text\n\nfinal reply"
        # turn.complete runs inside ClaudeHarness.report() holding self._lock; the live
        # /reply answer uses _live_lock so it completes without deadlocking.
        runner.turn_complete("T1", answer="final reply")

        got = _wait_seen(5)
        asking = [ev for tag, ev in got if tag == "asking"]
        plain = [ev for tag, ev in got if tag == "plain"]
        assert [(ev.event, ev.own, ev.reply_text) for ev in asking] == [
            ("after-tool", True, "first visible text"),
            ("turn", True, "first visible text\n\nfinal reply"),
        ]
        assert [(ev.event, ev.own, ev.reply_text) for ev in plain] == [
            ("after-tool", True, None),
            ("turn", True, None),
        ]
    finally:
        end_endpoint(ep)
        writer.close()


def test_claude_turn_no_asked_prompt_opened_is_never_own_after_a_blocked_own_prompt(
        turns_env, tmp_path):
    from claude_runner import FakeRunner, pipe_pair
    from conftest import end_endpoint

    _clear()
    reg = Registry(listeners=(
        Listener("plain", frozenset({"turn"}), f"{__name__}:record_plain"),
    ))
    reader, writer = pipe_pair()
    harness = claude_endpoint.ClaudeHarness(writer, pid=os.getpid(), cwd=str(tmp_path))
    ep = Endpoint(harness, registry=reg)
    ep.prepare()
    harness.serve(str(ep.dir / "mod.sock"))
    runner = FakeRunner(reader)
    runner.answer_live = False
    assert harness.first_line()
    runner.wait_first()
    try:
        runner.session("S-blocked")
        ep.open()
        # The person's prompt is asked about, then another plugin's hook blocks it: no
        # turn starts. A background task's notice then opens a turn no asked prompt took.
        runner.post(leg.PATH_CONTEXT, {
            "event": "prompt", "source": None, "session_id": "S-blocked",
            "text": "blocked", "origin": "composer", "opens": True,
        })
        runner.turn_start("T1", prompted=False)
        runner.turn_complete("T1", answer="notice handled")
        # The person's next prompt opens its own turn.
        runner.post(leg.PATH_CONTEXT, {
            "event": "prompt", "source": None, "session_id": "S-blocked",
            "text": "typed", "origin": "composer", "opens": True,
        })
        runner.turn_start("T2", prompted=True)
        runner.turn_complete("T2", answer="answered")
        got = _wait_seen(2)
        assert [(ev.turn_id, ev.own) for _, ev in got] == [("T1", False), ("T2", True)]
    finally:
        end_endpoint(ep)
        writer.close()


def test_claude_endpoint_sends_no_reply_line_when_no_row_asks(turns_env, tmp_path):
    from claude_runner import FakeRunner, pipe_pair
    from conftest import end_endpoint

    _clear()
    reg = Registry(listeners=(
        Listener("plain", frozenset({"after-tool", "turn"}), f"{__name__}:record_plain"),
    ))
    reader, writer = pipe_pair()
    harness = claude_endpoint.ClaudeHarness(writer, pid=os.getpid(), cwd=str(tmp_path))
    ep = Endpoint(harness, registry=reg)
    ep.prepare()
    harness.serve(str(ep.dir / "mod.sock"))
    runner = FakeRunner(reader)
    runner.answer_live = False
    assert harness.first_line()
    runner.wait_first()
    try:
        runner.session("S-plain")
        ep.open()
        runner.turn_start("T1")
        runner.post(leg.PATH_AFTER_TOOL, {
            "call": {"tool": "Read", "tool_use_id": "u1", "agentId": None, "is_error": False},
            "rows": [f"{__name__}:record_plain"],
        })
        runner.turn_complete("T1", answer="done")
        assert runner.no_line()
        got = _wait_seen(2)
        assert [(ev.event, ev.own, ev.reply_text) for _, ev in got] == [
            ("after-tool", False, None),
            ("turn", False, None),
        ]
    finally:
        end_endpoint(ep)
        writer.close()


# -- Headless Claude host: stream assistant text on after-tool and turn ------------------


def test_claude_host_accumulates_main_loop_assistant_text_across_tools(turns_env, tmp_path):
    _clear()
    session_id = "11111111-1111-4111-8111-111111111111"
    plan = claude_host.Plan(
        cwd=str(tmp_path), session_id=session_id, claude="claude",
        first_words=["--session-id", session_id], later_words=["--resume", session_id],
        passthrough=[],
    )
    harness = claude_host.ClaudeHostHarness(plan, out=io.BytesIO())
    ep = Endpoint(harness, registry=_reply_registry(), session_id=session_id)
    ep.prepare()
    ep.open()
    try:
        run = claude_host._Run(1)
        run.session_started = True
        harness._run = run

        harness._on_line(run, {"type": "system", "subtype": "init"})
        harness._on_line(run, {
            "type": "assistant", "parent_tool_use_id": None,
            "message": {"role": "assistant", "content": [
                {"type": "thinking", "thinking": "hidden"},
                {"type": "text", "text": "step one"},
                {"type": "tool_use", "id": "tu1", "name": "Read", "input": {}},
            ]},
        })
        # A subagent assistant line must not pollute the main loop's reply_text.
        harness._on_line(run, {
            "type": "assistant", "parent_tool_use_id": "tu-sub",
            "message": {"role": "assistant", "content": [
                {"type": "text", "text": "subagent noise"},
            ]},
        })
        harness.post_tool({"tool_name": "Read", "tool_use_id": "tu1"})

        harness._on_line(run, {
            "type": "assistant", "parent_tool_use_id": None,
            "message": {"role": "assistant", "content": [
                {"type": "text", "text": "step two"},
            ]},
        })
        harness._on_line(run, {
            "type": "result", "subtype": "success", "is_error": False,
            "result": "step two",
        })

        got = _wait_seen(6)
        asking = [ev for tag, ev in got if tag == "asking"]
        assert [(ev.event, ev.own, ev.reply_text) for ev in asking] == [
            ("after-tool", False, "step one"),
            ("turn", False, "step one\n\nstep two"),
        ]
    finally:
        ep.stop("done")
