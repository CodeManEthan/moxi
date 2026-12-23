"""The safety limit on context in the listener: the `safety` purpose, its line, its rise in
the session's file, and the one rule it keeps with the launch's notice. Sessions settle at
S 40,000 as in test_mark; NARROW's window is 200,000, so a limit of 60% sits at 120,000."""

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from moxi_sessions import api as sessions
from moxi_usage import mark, safety, thresholds

from conftest import write_config
from test_mark import (AGENT, ASSUMED, BORROWED, CONFIG, NARROW, NEWER, NOBODY, P, PERCENT,
                       QUILL, SESSION, THREAD, Codex, Handler, S, Session, notice)

#: NARROW priced with a cheaper cache read, so its restart-point marks sit further out.
SLOW = "claude-slow-4-1"
SLOW_ROW = f"""
[[model]]
id = "{SLOW}"
input = 10.0
output = 50.0
cache_read = 0.25
window = 200000
"""
AT_60 = {"MOXI_USAGE_SAFETY_AT": "60%"}
LIMIT = 120_000
#: The named marks where the test sessions settle, on NARROW's window.
ONE_X, ONE_HALF_X, SLOW_ONE_X = 75_497, 132_931, 89_599
GENERIC = "Write a handoff and end this session, or relaunch."


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    mark.reset()
    write_config(CONFIG + QUILL + PERCENT + SLOW_ROW)
    monkeypatch.setattr(thresholds, "STARTING_WEIGHT_CALLS", 10 ** 15)
    monkeypatch.setattr(mark, "handlers", lambda: [])
    for name in list(os.environ):
        if name.startswith("MOXI_USAGE_") and name.endswith(("_AT", "_HANDOFF",
                                                              "_HANDOFFS", "_WAY_OUT")):
            monkeypatch.delenv(name)
    yield
    mark.reset()


def stamped(stamps):
    return {**os.environ, **stamps}


def settled(stamps=AT_60, *, model=NARROW, session_id=SESSION):
    s = Session(session_id)
    s.settle(stamped(stamps), model=model)
    return s


def heard(s, tokens, stamps=AT_60, *, model=NARROW, **fields):
    if tokens is not None:
        s.context(tokens, model=model)
    e = s.event(env=stamped(stamps))
    for name, value in fields.items():
        setattr(e, name, value)
    return mark.on_tool(e)


def line(tokens, n=60, *, window=200_000, words=None, stamps=AT_60):
    return safety.line(tokens, window, n, words=words, env=stamped(stamps))


def on_disk(session_id=SESSION):
    return json.loads(mark.state_file("claude", session_id).read_text())


def main_fired(session_id=SESSION):
    return on_disk(session_id)["readers"].get("main", {})


def compacted(s, *, model=NARROW):
    s.t.compaction(pre_tokens=150_000)
    s.context(S, read=P, model=model)


# --- the line ---------------------------------------------------------------------------

def test_the_line_names_the_context_its_share_and_the_limit():
    assert safety.line(121_000, 200_000, 60, words=None, env={}) == (
        f"context 121k (60% of 200,000): past this machine's safety limit of 60%. {GENERIC}")
    assert safety.line(120_000, 200_000, 60, words="estimated from x; y", env={}) == (
        "context 120k (60% of 200,000): past this machine's safety limit of 60% "
        f"(estimated from x; y). {GENERIC}")


def test_the_handoff_sentence_follows_the_launchs_own_stamps():
    queue = {"MOXI_USAGE_STOP_WAY_OUT": "queue", "MOXI_USAGE_STOP_HANDOFF": "/q/job/1.md",
             "MOXI_USAGE_STOP_HANDOFFS": "/work/handoffs", "MOXI_USAGE_CROSSING_AT": "1x"}
    assert safety.handoff_sentence(queue) == (
        "Write your hand-off to /q/job/1.md and end; the queue starts a fresh run.")
    assert safety.handoff_sentence({"MOXI_USAGE_STOP_HANDOFFS": "/work/handoffs"}) == (
        "Write your handoff in /work/handoffs and relaunch with moxi launcher relaunch "
        "--self --handoff FILE.")
    assert safety.handoff_sentence({"MOXI_USAGE_CROSSING_AT": "30%"}) == (
        "Write your handoff and relaunch with moxi launcher relaunch --self --handoff FILE.")
    assert safety.handoff_sentence({"MOXI_USAGE_CROSSING_AT": "off"}) == GENERIC
    assert safety.handoff_sentence({}) == GENERIC


def test_a_queued_run_is_told_to_write_its_hand_off_file():
    stamps = {**AT_60, "MOXI_USAGE_STOP_WAY_OUT": "queue",
              "MOXI_USAGE_STOP_HANDOFF": "/q/job/1.md"}
    s = settled(stamps)
    assert heard(s, LIMIT, stamps) == (
        "context 120k (60% of 200,000): past this machine's safety limit of 60%. Write "
        "your hand-off to /q/job/1.md and end; the queue starts a fresh run.")


# --- selection and its cost -------------------------------------------------------------

def test_the_safety_is_a_percent_stamp_and_nothing_else():
    assert mark.safety_selected({"MOXI_USAGE_SAFETY_AT": "60%"}) == "60%"
    for value in (None, "", "off", "60", "1x", "0%", "91%", "060%"):
        env = {} if value is None else {"MOXI_USAGE_SAFETY_AT": value}
        assert mark.safety_selected(env) is None, value


@pytest.mark.parametrize("value", [None, "off"])
def test_no_safety_stamp_imports_nothing_and_reads_no_config(value):
    env = {} if value is None else {"MOXI_USAGE_SAFETY_AT": value}
    code = ("import sys; from types import SimpleNamespace as N; import __future__; "
            "before = set(sys.modules); import moxi_usage.mark as m; "
            "e = N(event='after-tool', harness='claude', session_id='s', agent_id=None, "
            f"env={env!r}, record_path='/nowhere'); "
            "assert m.on_tool(e) is None and m.floor(e) == m.NEVER; "
            "e.event = 'prompt'; assert m.on_prompt(e) is None; "
            "print(' '.join(sorted(set(sys.modules) - before)))")
    out = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True,
                         text=True, check=True).stdout.split()
    assert out == ["moxi_usage", "moxi_usage.mark"]


# --- firing on each window --------------------------------------------------------------

@pytest.mark.parametrize("model,at,words", [
    (NARROW, LIMIT, None), (NEWER, 600_000, BORROWED), (NOBODY, LIMIT, ASSUMED)],
    ids=["own-row", "borrowed", "assumed"])
def test_the_safety_fires_once_at_its_share_of_the_window_with_its_words(model, at, words):
    s = settled(model=model)
    window = 1_000_000 if model == NEWER else 200_000
    assert heard(s, at - 1, model=model) is None
    assert heard(s, at, model=model) == line(at, window=window, words=words)
    assert heard(s, at + 10_000, model=model) is None
    fired = main_fired()["safety"]
    assert (fired["mark"], fired["threshold"], fired["tokens"], fired["window"]) == (
        "60%", at, at, window)


def test_the_safety_goes_by_the_window_the_harness_reports():
    h = Codex(context_window=500_000)
    for _ in range(4):
        h.context(S)
    assert mark.on_tool(h.event(env=AT_60)) is None
    assert mark.on_tool(h.event(env=AT_60)) is None
    h.context(299_999)
    assert mark.on_tool(h.event(env=AT_60)) is None
    h.context(300_000)
    assert mark.on_tool(h.event(env=AT_60)) == safety.line(300_000, 500_000, 60, words=None,
                                                           env=AT_60)


def test_a_subagent_is_never_counted():
    stamps = {**AT_60, "MOXI_USAGE_WARN_AT": "off"}
    s = settled(stamps)
    s.agent_context(AGENT, 190_000, model=NARROW)
    agent = s.event(agent_id=AGENT, env=stamped(stamps))
    assert mark.on_tool(agent) is None
    assert mark.on_tool(agent) is None
    assert heard(s, None, stamps) is None
    assert AGENT not in on_disk()["readers"]


def test_the_safety_fires_only_when_its_answer_goes_out_in_time():
    s = settled()
    assert heard(s, LIMIT, deadline=time.monotonic() - 1) is None
    assert "safety" not in main_fired()
    assert heard(s, None) == line(LIMIT)
    assert heard(s, None) is None


# --- the notice beside it: each row of the design's table -------------------------------

def test_with_no_notice_the_safety_speaks_and_arms_again_below_60():
    s = settled()
    assert heard(s, LIMIT) == line(LIMIT)
    assert heard(s, 119_000) is None                  # below the threshold: armed again
    assert "safety" not in main_fired()
    assert heard(s, LIMIT) == line(LIMIT)


def test_a_notice_at_the_same_percent_gives_one_line_the_safetys():
    stamps = {**AT_60, "MOXI_USAGE_WARN_AT": "60%"}
    s = settled(stamps)
    assert heard(s, LIMIT, stamps) == line(LIMIT, stamps=stamps)
    fired = main_fired()
    assert fired["notice"]["threshold"] == fired["safety"]["threshold"] == LIMIT


def test_a_notice_5_points_above_is_covered_and_both_arm_again_below_60():
    stamps = {**AT_60, "MOXI_USAGE_WARN_AT": "65%"}
    s = settled(stamps)
    assert heard(s, LIMIT, stamps) == line(LIMIT, stamps=stamps)
    assert heard(s, 130_000, stamps) is None
    fired = main_fired()
    assert fired["notice"]["threshold"] == fired["safety"]["threshold"] == LIMIT
    assert heard(s, 119_000, stamps) is None
    assert main_fired() == {}
    assert heard(s, LIMIT, stamps) == line(LIMIT, stamps=stamps)


def test_a_notice_5_points_below_speaks_for_both_and_a_drop_above_it_tells_nothing():
    stamps = {**AT_60, "MOXI_USAGE_WARN_AT": "55%"}
    s = settled(stamps)
    said = safety.near_line(notice(110_000, "55%", NARROW), 60, env=stamped(stamps))
    assert said == (f"context 110k: past the 55% mark for {NARROW}, near this machine's "
                    f"safety limit of 60%. {GENERIC}")
    assert heard(s, 110_000, stamps) == said
    assert heard(s, LIMIT, stamps) is None
    for tokens in (124_000, 114_000, 124_000):        # 62% to 57% and back: one rise
        assert heard(s, tokens, stamps) is None
    fired = main_fired()
    assert fired["notice"]["threshold"] == fired["safety"]["threshold"] == 110_000
    assert heard(s, 109_000, stamps) is None          # below 55: both armed again
    assert main_fired() == {}
    assert heard(s, 110_000, stamps) == said


def test_a_named_notice_near_the_limit_speaks_for_both():
    stamps = {"MOXI_USAGE_SAFETY_AT": "45%", "MOXI_USAGE_WARN_AT": "1x"}
    s = settled(stamps)
    assert ONE_X * 100 / 200_000 > 35                 # 1x sits 7 points under 45%
    assert heard(s, ONE_X, stamps) == safety.near_line(notice(ONE_X, "1x", NARROW), 45,
                                                       env=stamped(stamps))
    assert heard(s, 90_000, stamps) is None


def test_a_mark_that_moves_after_the_first_firing_changes_nothing():
    stamps = {"MOXI_USAGE_SAFETY_AT": "45%", "MOXI_USAGE_WARN_AT": "1x"}
    s = settled(stamps)
    assert heard(s, ONE_X, stamps) is not None        # one line for both, at 1x
    assert heard(s, 95_000, stamps, model=SLOW) is None   # 1x moved to SLOW_ONE_X
    assert heard(s, 80_000, stamps, model=SLOW) is None   # above where both fired
    assert heard(s, 100_000, stamps, model=SLOW) is None
    fired = main_fired()
    assert fired["notice"]["threshold"] == fired["safety"]["threshold"] == ONE_X


def test_a_named_notice_far_from_the_limit_speaks_at_its_own_mark():
    stamps = {**AT_60, "MOXI_USAGE_WARN_AT": "1x"}
    s = settled(stamps)
    assert heard(s, ONE_X, stamps) == notice(ONE_X, "1x", NARROW)
    assert heard(s, LIMIT, stamps) == line(LIMIT, stamps=stamps)


def lead_seat(monkeypatch, *answers):
    handler = Handler(monkeypatch, *answers)
    stamps = {**AT_60, "MOXI_USAGE_WARN_AT": "30%", "MOXI_USAGE_CROSSING_AT": "30%"}
    return settled(stamps), stamps, handler


def test_a_30_percent_seat_gets_its_notice_and_relaunch_line_then_the_safety(monkeypatch):
    s, stamps, _handler = lead_seat(monkeypatch, "recycle")
    assert heard(s, 60_000, stamps) == f"{notice(60_000, '30%', NARROW)}. recycle"
    assert heard(s, LIMIT, stamps) == line(LIMIT, stamps=stamps)
    assert "relaunch --self" in line(LIMIT, stamps=stamps)
    assert heard(s, 100_000, stamps) is None          # the safety arms again, alone
    assert set(main_fired()) == {"notice", "crossing"}
    assert heard(s, LIMIT, stamps) == line(LIMIT, stamps=stamps)


def test_a_30_percent_seat_jumping_past_both_gets_the_safetys_line_and_the_crossings(
        monkeypatch):
    s, stamps, _handler = lead_seat(monkeypatch, "recycle")
    assert heard(s, 50_000, stamps) is None
    assert heard(s, 130_000, stamps) == f"{line(130_000, stamps=stamps)} recycle"
    fired = main_fired()
    assert (fired["notice"]["threshold"], fired["safety"]["threshold"]) == (60_000, LIMIT)


def test_a_notice_at_55_and_a_jump_past_both_give_the_safetys_line():
    stamps = {**AT_60, "MOXI_USAGE_WARN_AT": "55%"}
    s = settled(stamps)
    assert heard(s, 100_000, stamps) is None
    assert heard(s, 124_000, stamps) == line(124_000, stamps=stamps)
    fired = main_fired()
    assert fired["notice"]["threshold"] == fired["safety"]["threshold"] == 110_000


def test_a_notice_with_no_threshold_is_never_near():
    rollout = sessions.testing.CodexRollout(Path(sessions.root("codex")), thread_id=THREAD)
    rollout.turn(NARROW, context_window=200_000)
    env = {**AT_60, "MOXI_USAGE_WARN_AT": "2x"}
    said = []
    for tokens in (S, S, S, S, None, 119_999, LIMIT):
        if tokens is not None:
            rollout.user("go")
            rollout.request({"input_tokens": tokens, "output_tokens": 50,
                             "total_tokens": tokens}, context_window=200_000)
            rollout.flush()
        said.append(mark.on_tool(SimpleNamespace(
            event="after-tool", harness="codex", session_id=THREAD, env=env, agent_id=None,
            tool="Bash", tool_use_id="exec-1", is_error=False, point="after",
            record_path=str(rollout.path), cwd="/work/project")))
    assert said == [None] * 6 + [safety.line(LIMIT, 200_000, 60, words=None, env=env)]


# --- the rise ---------------------------------------------------------------------------

def test_a_stamped_sessions_first_step_writes_its_file_with_the_rise():
    s = Session()
    s.context(S, read=P, model=NARROW)
    assert mark.on_tool(s.event(env=stamped(AT_60))) is None
    doc = on_disk()
    assert doc["marks"] == {"notice": "off", "crossing": "off", "safety": "60%"}
    rise = doc[mark.ARMED_AT_KEY]
    assert rise.endswith("Z") and "T" in rise
    assert heard(s, None) is None
    assert on_disk()[mark.ARMED_AT_KEY] == rise       # written once, not at each step


def test_a_file_first_made_by_an_agents_notice_holds_the_rise_too():
    stamps = {**AT_60, "MOXI_USAGE_WARN_AT": "1x"}
    s = Session()
    s.context(S, read=P, model=NARROW)                # written, but no main call is heard
    for _ in range(4):
        s.agent_context(AGENT, S, read=P, model=NARROW)
    agent = s.event(agent_id=AGENT, env=stamped(stamps))
    assert mark.on_tool(agent) is None
    assert mark.on_tool(agent) is None
    assert not mark.state_file("claude", SESSION).exists()
    s.agent_context(AGENT, ONE_X, model=NARROW)
    assert mark.on_tool(agent) == notice(ONE_X, "1x", NARROW)   # the agent's own notice
    doc = on_disk()
    assert doc["readers"][AGENT]["notice"]["mark"] == "1x"
    assert doc[mark.ARMED_AT_KEY] and doc["marks"]["safety"] == "60%"


def test_a_session_with_no_safety_stamp_writes_nothing_more_than_before():
    s = Session()
    s.context(S, read=P, model=NARROW)
    assert mark.on_tool(s.event(env=stamped({"MOXI_USAGE_WARN_AT": "1x"}))) is None
    assert not mark.state_file("claude", SESSION).exists()
    s.settle(stamped({"MOXI_USAGE_WARN_AT": "1x"}), model=NARROW)
    assert heard(s, ONE_X, {"MOXI_USAGE_WARN_AT": "1x"}) == notice(ONE_X, "1x", NARROW)
    doc = on_disk()
    assert mark.ARMED_AT_KEY not in doc
    assert doc["marks"] == {"notice": "1x", "crossing": "off"}


def test_a_compaction_below_the_threshold_however_shallow_starts_a_new_rise():
    s = settled()
    first = on_disk()[mark.ARMED_AT_KEY]
    assert heard(s, 150_000) == line(150_000)
    assert on_disk()[mark.ARMED_AT_KEY] == first      # firing doesn't move the rise
    compacted(s)                                      # 75% to 20%
    assert heard(s, None) is None
    second = on_disk()[mark.ARMED_AT_KEY]
    assert second > first
    assert heard(s, LIMIT) == line(LIMIT)
    assert heard(s, 119_999) is None                  # a drop just under: a new rise again
    assert on_disk()[mark.ARMED_AT_KEY] > second


def test_a_restarted_endpoint_keeps_the_rise_and_says_nothing_more():
    s = settled()
    assert heard(s, LIMIT) == line(LIMIT)
    rise = on_disk()[mark.ARMED_AT_KEY]
    mark.reset()                                      # a new endpoint process
    assert heard(s, None) is None                     # its first read catches up
    assert heard(s, None) is None                     # and the fired safety holds
    assert on_disk()[mark.ARMED_AT_KEY] == rise


def test_a_resumed_session_is_told_once_more_on_a_new_rise():
    s = settled()
    assert heard(s, LIMIT) == line(LIMIT)
    rise = on_disk()[mark.ARMED_AT_KEY]
    mark.gone(s.event(env=stamped(AT_60)))
    assert not mark.state_file("claude", SESSION).exists()
    assert heard(s, None) is None                     # the first read catches up
    assert on_disk()[mark.ARMED_AT_KEY] > rise        # made again, at the first call
    assert heard(s, None) == line(LIMIT)
    assert heard(s, None) is None


def test_a_new_session_id_has_a_file_and_a_rise_of_its_own():
    other = "0190b000-0000-7000-8000-0000000004b9"
    s = settled()
    assert heard(s, LIMIT) == line(LIMIT)
    t = settled(session_id=other)
    assert heard(t, LIMIT) == line(LIMIT)
    assert mark.ARMED_AT_KEY in on_disk(other)


def test_a_rise_never_repeats():
    first = mark.rise_text(1_800_000_000.0)
    assert first == "2027-01-15T08:00:00.000000Z"
    assert mark.rise_text(1_800_000_000.0, first) == "2027-01-15T08:00:00.000001Z"
    assert mark.rise_text(1_800_000_001.0, first) == "2027-01-15T08:00:01.000000Z"
