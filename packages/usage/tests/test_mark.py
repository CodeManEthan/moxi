"""The warn-at mark: turns' after-tool listener, its floor, crossings, the fired marks on
disk, `api.mark` and `moxi usage marks`. Events are plain objects shaped as turns' own
`SessionEvent`; transcripts are sessions' builders; the model rows are written into the
test's tmp. The starting growth's weight is set so large that g stays the starting
growth, and each session settles at S 40,000 and P 20,000 first, so each mark's threshold
is known exactly."""

import json
import logging
import math
import os
import subprocess
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from moxi_sessions import api as sessions
from moxi_usage import api, cli, mark, marks, stop, thresholds

from conftest import write_config

ClaudeTranscript = sessions.testing.ClaudeTranscript
usage = sessions.testing.usage

SESSION = "0190b000-0000-7000-8000-0000000004b1"
AGENT = "a0190b00000004b1"
MODEL = "claude-opus-5-5"
OTHER = "claude-fable-5-1"
#: Where every test session settles: S, P and g, with w 1.0 (no write prices).
S, P, G = 40_000, 20_000, thresholds.STARTING_GROWTH_TOKENS


def _at(mark_name, r=0.05):
    return math.ceil(thresholds.mark_exact(S, P, G, 1.0, r, mark_name))


def _floor(mark_name, r=0.05):
    return math.floor(S + (thresholds.mark_exact(S, P, G, 1.0, r, mark_name) - S) / 2)


#: The thresholds those numbers give with r 0.05 and 0.025, and the 1x floor.
ONE_X, ONE_HALF_X = _at("1x"), _at("1.5x")
OTHER_ONE_X = _at("1x", 0.025)
FLOOR_1X = _floor("1x")
CONFIG = f"""
[[model]]
id = "{MODEL}"
input = 10.0
output = 50.0
cache_read = 0.5

[[model]]
id = "{OTHER}"
input = 10.0
output = 50.0
cache_read = 0.25
"""
NOW = 1793400000.0
#: The real reader of the crossing group, which the fixture stands in for.
HANDLERS = mark.handlers


#: The name `run_handlers` gives each thread that asks a crossing handler.
ASKING = "usage-crossing-"


def _asking_threads():
    return {t for t in threading.enumerate() if t.name.startswith(ASKING)}


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    mark.reset()
    write_config(CONFIG)
    monkeypatch.setattr(thresholds, "STARTING_WEIGHT_CALLS", 10 ** 15)
    monkeypatch.setattr(mark, "handlers", lambda: [])
    before = _asking_threads()
    yield
    # A handler the test released may still be answering late on its own thread, which
    # then saves into the test's tmp: the test ends only once each such thread has.
    for thread in _asking_threads() - before:
        thread.join(20)
        assert not thread.is_alive(), f"{thread.name} still runs after its test"
    mark.reset()


def _event_env(env):
    return {**env, "MOXI_HOME": str(Path(os.environ["HOME"]) / "moxi")}


class Session:
    """A Claude session whose context the test sets call by call."""

    def __init__(self, session_id=SESSION, *, root=None):
        self.t = ClaudeTranscript(
            Path(sessions.root("claude")) if root is None else Path(root),
            session_id=session_id)
        self.agents = {}

    def context(self, tokens, *, model=MODEL, read=1000, carried=False):
        self.t.user("go")
        request = self.t.request(usage_block=usage(
            input_tokens=tokens - read, cache_read=read, cache_write=0), model=model)
        fields = ({"forkedFrom": {"sessionId": "parent", "messageUuid": "message"}}
                  if carried else {})
        request.text("ok", **fields)
        self.t.flush()                         # appended, as Claude Code writes

    def settle(self, env=None, *, model=MODEL, told=None):
        """Four calls at S with a warm read of P, read by one call (a catch-up) and
        then one more call with nothing new, which has caught up and answers `told`, the
        line for a model whose marks are estimated."""
        for _ in range(4):
            self.context(S, read=P, model=model)
        assert mark.on_tool(self.event(env=env)) is None
        assert mark.on_tool(self.event(env=env)) == told

    def agent_settle(self, agent_id, *, model=MODEL):
        for _ in range(4):
            self.agent_context(agent_id, S, read=P, model=model)
        assert mark.on_tool(self.event(agent_id=agent_id)) is None
        assert mark.on_tool(self.event(agent_id=agent_id)) is None

    def agent_context(self, agent_id, tokens, read=10, *, model=MODEL):
        child = self.agents.get(agent_id) or self.t.subagent(agent_id)
        self.agents[agent_id] = child
        child.user("look")
        child.assistant("found", usage=usage(input_tokens=tokens - read, cache_read=read,
                                             cache_write=0), model=model)
        child.flush()

    def event(self, *, agent_id=None, env=None, session_id=None):
        if env is None:
            env = {"MOXI_USAGE_WARN_AT": "1x"}
        return SimpleNamespace(
            event="after-tool", harness="claude", session_id=session_id or self.t.session_id,
            env=_event_env(env), agent_id=agent_id,
            tool="Bash", tool_use_id="toolu_1", is_error=False, point="after",
            record_path=str(self.t.path), cwd="/work/project")


def notice(tokens, mark_name="1x", model=MODEL):
    return mark.notice_line(tokens, mark_name, model)


# --- selection --------------------------------------------------------------------------

def test_the_notice_is_the_launchs_stamp_and_an_unstamped_session_is_off():
    assert mark.selected({"MOXI_USAGE_WARN_AT": "1.5x"}) == ("1.5x", None)
    assert mark.selected({}) == (None, None)
    assert mark.selected({"MOXI_USAGE_WARN_AT": ""}) == (None, None)
    assert mark.selected({"MOXI_USAGE_WARN_AT": "off"}) == (None, None)
    assert mark.selected({"MOXI_USAGE_WARN_AT": "3x"}) == (None, None)


def test_no_config_stands_in_for_a_missing_stamp():
    assert mark.selected({}) == (None, None)
    assert mark.selected({"MOXI_USAGE_CROSSING_AT": "1x", "MOXI_USAGE_WARN_AT": "off"}) == (
        None, "1x")
    assert mark.selected({"MOXI_USAGE_CROSSING_AT": "soon"}) == (None, None)
    s = Session()
    s.context(400_000)
    assert mark.on_tool(s.event(env={})) is None
    assert mark.floor(s.event(env={})) == mark.NEVER


def test_with_both_off_the_listener_reads_nothing_and_holds_no_state():
    s = Session()
    s.context(400_000)
    assert mark.on_tool(s.event(env={"MOXI_USAGE_WARN_AT": "off"})) is None
    assert mark.on_tool(s.event(env={})) is None
    assert mark._sessions == {}


def test_off_imports_nothing_beyond_the_mark_module():
    """`__future__` is every module's first line, and costs nothing."""
    env = _event_env({"MOXI_USAGE_WARN_AT": "off"})
    code = ("import sys; from types import SimpleNamespace as N; import __future__; "
            "before = set(sys.modules); import moxi_usage.mark as m; "
            "e = N(event='after-tool', harness='claude', session_id='s', agent_id=None, "
            f"env={env!r}, record_path='/nowhere'); "
            "assert m.on_tool(e) is None and m.floor(e) == m.NEVER; "
            "print(' '.join(sorted(set(sys.modules) - before)))")
    out = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True,
                         text=True, check=True).stdout.split()
    assert out == ["moxi_usage", "moxi_usage.mark"]


def test_unstamped_imports_nothing_beyond_the_mark_module():
    """With no stamp the session is off, as with a stamp of off: no config is read."""
    code = ("import sys; from types import SimpleNamespace as N; import __future__; "
            "before = set(sys.modules); import moxi_usage.mark as m; "
            "e = N(event='after-tool', harness='claude', session_id='s', agent_id=None, "
            f"env={_event_env({})!r}, record_path='/nowhere'); "
            "assert m.on_tool(e) is None and m.floor(e) == m.NEVER; "
            "print(' '.join(sorted(set(sys.modules) - before)))")
    out = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True,
                         text=True, check=True).stdout.split()
    assert out == ["moxi_usage", "moxi_usage.mark"]


# --- firing -----------------------------------------------------------------------------

def test_a_first_observation_past_the_mark_fires_once():
    s = Session()
    s.settle()
    s.context(120_000)
    assert mark.on_tool(s.event()) == notice(120_000)
    assert notice(120_000) == f"context 120k: past the 1x mark for {MODEL}"
    s.context(130_000)
    assert mark.on_tool(s.event()) is None


def test_below_the_mark_says_nothing_until_it_is_passed():
    s = Session()
    s.settle()
    s.context(50_000)
    assert mark.on_tool(s.event()) is None
    s.context(ONE_X - 1)
    assert mark.on_tool(s.event()) is None
    s.context(ONE_X)
    assert mark.on_tool(s.event()) == notice(ONE_X)


def test_the_notice_rounds_thousands_halves_up():
    assert mark.thousands(412_330) == 412
    assert mark.thousands(412_500) == 413
    assert mark.thousands(499) == 0
    assert mark.notice_line(412_330, "1x", "claude-opus-5-5") == (
        "context 412k: past the 1x mark for claude-opus-5-5")
    assert mark.notice_line(412_330, "2x", None) == (
        "context 412k: past the 2x mark for an unnamed model")


def test_after_a_compaction_the_next_rise_warns_again_with_the_crossing_on_one_line(
        monkeypatch):
    got = []
    monkeypatch.setattr(mark, "handlers", lambda: [
        SimpleNamespace(name="launcher", load=lambda: lambda c: got.append(c) or "recycle")])
    s = Session()
    env = {"MOXI_USAGE_WARN_AT": "1x", "MOXI_USAGE_CROSSING_AT": "1x"}
    s.settle(env)
    s.context(110_000)
    assert mark.on_tool(s.event(env=env)) == f"{notice(110_000)}. recycle"
    s.t.compaction(pre_tokens=110_000)
    s.context(S, read=P)                       # a new cycle, below the mark: both re-arm
    assert mark.on_tool(s.event(env=env)) is None
    assert mark.floor(s.event(env=env)) == 0   # the new cycle has not settled
    for _ in range(3):
        s.context(S)
        assert mark.on_tool(s.event(env=env)) is None
    assert mark.floor(s.event(env=env)) == FLOOR_1X
    s.context(105_000)
    assert mark.on_tool(s.event(env=env)) == f"{notice(105_000)}. recycle"
    assert len(got) == 2
    assert [(c.mark, c.tokens, c.threshold, c.model, c.session_id) for c in got] == [
        ("1x", 110_000, ONE_X, MODEL, SESSION), ("1x", 105_000, ONE_X, MODEL, SESSION)]
    assert isinstance(got[0].at, float)


def test_a_launch_with_only_the_crossing_stamp_gets_the_handlers_line_and_no_notice(
        monkeypatch):
    got = []
    monkeypatch.setattr(mark, "handlers", lambda: [
        SimpleNamespace(name="launcher", load=lambda: lambda c: got.append(c) or "relaunch")])
    s = Session()
    env = {"MOXI_USAGE_CROSSING_AT": "1.5x"}
    s.settle(env)
    s.context(200_000)
    assert mark.on_tool(s.event(env=env)) == "relaunch"
    assert got == [mark.Crossing("claude", SESSION, "1.5x", 200_000, ONE_HALF_X, MODEL,
                                 got[0].at)]


def test_the_notice_and_the_crossing_each_fire_at_their_own_mark(monkeypatch):
    monkeypatch.setattr(mark, "handlers", lambda: [
        SimpleNamespace(name="h", load=lambda: lambda c: f"crossed {c.mark}")])
    s = Session()
    env = {"MOXI_USAGE_WARN_AT": "1x", "MOXI_USAGE_CROSSING_AT": "1.5x"}
    s.settle(env)
    s.context(ONE_HALF_X - 1)
    assert mark.on_tool(s.event(env=env)) == notice(ONE_HALF_X - 1)
    s.context(ONE_HALF_X)
    assert mark.on_tool(s.event(env=env)) == "crossed 1.5x"


def test_a_model_the_table_does_not_know_fires_at_an_estimate():
    s = Session()
    env = {"MOXI_USAGE_WARN_AT": "1x", "MOXI_USAGE_STOP_AT": "1.5x"}
    s.settle(env)
    s.context(900_000, model="claude-unpriced-1")
    said = f"estimated from standing ratios; {UPDATE}"
    assert mark.on_tool(s.event(env=env)) == (
        f"{notice(900_000, model='claude-unpriced-1')} ({said})\n"
        f"{stop.stop_text(env)} The mark for claude-unpriced-1 is {said}.\n"
        f"{told_line('claude-unpriced-1', said)}")
    assert stop.latched("claude", SESSION)["estimate"] == {"model": "claude-unpriced-1",
                                                           "from": None}


def test_the_newest_calls_model_gives_r():
    s = Session()
    s.settle()
    s.context(ONE_X, model=OTHER)              # r 0.025: the 1x mark is further out
    assert mark.on_tool(s.event()) is None
    s.context(OTHER_ONE_X, model=OTHER)
    assert mark.on_tool(s.event()) == notice(OTHER_ONE_X, model=OTHER)


# --- estimated marks --------------------------------------------------------------------
# A model the table can't price fires at an estimate; NEWER's previous version is OLDER,
# priced as MODEL is, so its estimated marks sit where MODEL's do.

UPDATE = "for the real numbers run moxi usage prices update"
OLDER, NEWER, NOBODY = "claude-quill-3-1", "claude-quill-3-2", "claude-nobody-9"
QUILL = f"""
[[model]]
id = "{OLDER}"
input = 10.0
output = 50.0
cache_read = 0.5
window = 1000000
"""
BORROWED = f"estimated from {OLDER}; {UPDATE}"
STANDING = f"estimated from standing ratios; {UPDATE}"


def told_line(model, said, window=None):
    """The line that tells a session `model`'s marks are estimated, as `said`."""
    capped = (f"its {window:,}-token window" if window
              else "an assumed 200,000-token window, the stop mark aside")
    return f"context marks for {model} are {said}. They are capped at 90% of {capped}."


#: The lines for NEWER, by OLDER's window, and NOBODY, by the assumed one.
TOLD_NEWER = told_line(NEWER, BORROWED, 1_000_000)
TOLD_NOBODY = told_line(NOBODY, STANDING)


def standing_at(mark_name):
    return math.ceil(thresholds.mark_exact(S, P, G, 1.25, 0.1, mark_name))


def test_an_estimate_fires_the_notice_the_crossing_and_the_stop_at_its_mark(monkeypatch):
    write_config(CONFIG + QUILL)
    monkeypatch.setattr(mark, "handlers", lambda: [
        SimpleNamespace(name="h", load=lambda: lambda c: f"crossed {c.mark}")])
    env = {"MOXI_USAGE_WARN_AT": "1x", "MOXI_USAGE_CROSSING_AT": "1.5x", **STOP}
    s = Session()
    s.settle(env, model=NEWER, told=TOLD_NEWER)
    assert mark.floor(s.event(env=env)) == FLOOR_1X
    for tokens, heard in (
            (ONE_X - 1, None),
            (ONE_X, f"{notice(ONE_X, model=NEWER)} ({BORROWED})"),
            (ONE_HALF_X - 1, None), (ONE_HALF_X, "crossed 1.5x"), (stop_at() - 1, None),
            (stop_at(), f"{stop.stop_text(env)} The mark for {NEWER} is {BORROWED}.")):
        s.context(tokens, model=NEWER)
        assert mark.on_tool(s.event(env=env)) == heard, tokens
    assert stop.latched("claude", SESSION)["estimate"] == {"model": NEWER, "from": OLDER}
    state = api.mark(SESSION, live=False)
    assert state.purpose("notice").estimated == BORROWED
    assert state.purpose("notice").as_dict()["estimated"] == BORROWED


def test_a_standing_estimate_caps_the_notice_by_the_assumed_window_and_not_the_stop():
    env = {"MOXI_USAGE_WARN_AT": "1x", "MOXI_USAGE_STOP_AT": "5x"}
    assert standing_at("5x") > 180_000
    s = Session()
    s.settle(env, model=NOBODY, told=TOLD_NOBODY)
    s.context(standing_at("1x") - 1, model=NOBODY)
    assert mark.on_tool(s.event(env=env)) is None
    s.context(standing_at("1x"), model=NOBODY)
    assert mark.on_tool(s.event(env=env)) == (
        f"{notice(standing_at('1x'), model=NOBODY)} ({STANDING})")
    s.context(standing_at("5x") - 1, model=NOBODY)
    assert mark.on_tool(s.event(env=env)) is None
    s.context(standing_at("5x"), model=NOBODY)
    assert mark.on_tool(s.event(env=env)) == (
        f"{stop.stop_text(env)} The mark for {NOBODY} is {STANDING}.")


def test_one_mark_for_the_notice_and_the_stop_caps_only_the_notice_by_the_assumed_window():
    env = {"MOXI_USAGE_WARN_AT": "2x", "MOXI_USAGE_STOP_AT": "2x"}
    start, prefix = 90_000, 10_000             # a start so large that 2x is past the cap
    stops = math.ceil(thresholds.mark_exact(start, prefix, G, 1.25, 0.1, "2x"))
    s = Session()
    for _ in range(4):
        s.context(start, read=prefix, model=NOBODY)
    assert mark.on_tool(s.event(env=env)) is None
    assert mark.on_tool(s.event(env=env)) == TOLD_NOBODY
    assert stops > 180_000 and mark.floor(s.event(env=env)) == (start + 180_000) // 2
    s.context(180_000 - 1, model=NOBODY)
    assert mark.on_tool(s.event(env=env)) is None
    s.context(180_000, model=NOBODY)
    assert mark.on_tool(s.event(env=env)) == (
        f"context 180k: past the 2x mark for {NOBODY} ({STANDING})")
    assert api.mark(SESSION, live=False).purpose("notice").threshold == 180_000
    s.context(stops - 1, model=NOBODY)
    assert mark.on_tool(s.event(env=env)) is None
    s.context(stops, model=NOBODY)
    assert mark.on_tool(s.event(env=env)) == (
        f"{stop.stop_text(env)} The mark for {NOBODY} is {STANDING}.")


def test_an_agent_on_an_estimate_is_warned_and_its_parent_hears_the_same():
    write_config(CONFIG + QUILL)
    s = Session()
    s.settle()
    s.agent_settle(AGENT, model=NEWER)
    s.agent_context(AGENT, ONE_X - 1, model=NEWER)
    assert mark.on_tool(s.event(agent_id=AGENT)) is None
    s.agent_context(AGENT, ONE_X, model=NEWER)
    line = f"{notice(ONE_X, model=NEWER)} ({BORROWED})"
    assert mark.on_tool(s.event(agent_id=AGENT)) == line
    assert mark.on_tool(s.event()) == (f"{TOLD_NEWER}\n"
                                       f"subagent {mark.agent_label(AGENT)} {line}")


def test_a_row_for_the_model_added_while_the_session_runs_gives_the_exact_mark(capsys):
    write_config(CONFIG + QUILL)
    s = Session()
    s.settle(model=NEWER, told=TOLD_NEWER)
    s.context(ONE_X - 1, model=NEWER)
    assert mark.on_tool(s.event()) is None
    write_config(CONFIG + QUILL + QUILL.replace(OLDER, NEWER).replace("0.5", "0.25"))
    s.context(ONE_X, model=NEWER)
    assert mark.on_tool(s.event()) is None              # r 0.025: further out
    s.context(OTHER_ONE_X, model=NEWER)
    assert mark.on_tool(s.event()) == notice(OTHER_ONE_X, model=NEWER)
    assert cli.main(["marks", SESSION]) == 0
    assert "estimated" not in capsys.readouterr().out
    assert cli.main(["marks", SESSION, "--json"]) == 0
    assert "estimated" not in capsys.readouterr().out


def test_a_model_found_only_with_its_provider_fires_at_its_exact_mark():
    write_config(CONFIG + QUILL.replace(OLDER, "acme/acme-coder-2"))
    rollout = sessions.testing.CodexRollout(Path(sessions.root("codex")), thread_id=THREAD,
                                            provider="acme")
    rollout.turn("acme-coder-2", context_window=1_000_000)
    for tokens in (S, S, S, S, None, ONE_X - 1, ONE_X):
        if tokens is not None:
            rollout.user("go")
            rollout.request(sessions.testing.token_usage(input_tokens=tokens,
                                                         cached=tokens // 2),
                            context_window=1_000_000)
            rollout.flush()
        heard = mark.on_tool(event("codex", THREAD, record_path=str(rollout.path),
                                   env={"MOXI_USAGE_WARN_AT": "1x"}))
        assert heard == (notice(ONE_X, model="acme-coder-2") if tokens == ONE_X else None)


def test_calls_that_state_no_cache_read_or_a_launch_with_no_mark_get_no_estimate():
    h = Codex()
    h.r.turn(NOBODY)
    for tokens in (40_000, 41_000, 42_000, 43_000, 900_000):
        h.r.user("go")
        h.r.request({"input_tokens": tokens, "output_tokens": 50, "total_tokens": tokens})
        h.r.flush()
        assert mark.on_tool(h.event()) is None
    assert thresholds.point(reader_of("codex", THREAD).fold).estimate is None
    s = Session()
    s.context(900_000, model=NOBODY)
    assert mark.on_tool(s.event(env={})) is None
    assert mark.floor(s.event(env={})) == mark.NEVER


def test_a_priced_model_says_no_estimate_anywhere(capsys):
    env = {"MOXI_USAGE_WARN_AT": "1x", **STOP}
    s = Session()
    s.settle(env)
    s.context(ONE_X)
    assert mark.on_tool(s.event(env=env)) == notice(ONE_X)
    s.context(stop_at())
    assert mark.on_tool(s.event(env=env)) == stop.stop_text(env)
    held = json.loads(stop.latch_file("claude", SESSION).read_text())
    assert sorted(held) == ["fired_at", "harness", "mark", "model", "purpose", "schema",
                            "session_id", "threshold", "tokens"]
    assert cli.main(["marks", SESSION]) == 0
    assert "notice: 1x at" in capsys.readouterr().out
    assert cli.main(["marks", SESSION, "--json"]) == 0
    shown = json.loads(capsys.readouterr().out)
    assert sorted(shown["purposes"][0]) == ["fired_at", "mark", "purpose", "state",
                                            "threshold"]


def test_restart_point_on_a_model_the_table_cannot_price_stays_unavailable(capsys):
    write_config(CONFIG + QUILL)
    s = Session()
    for _ in range(4):
        s.context(S, read=P, model=NEWER)
    assert cli.main(["restart-point", SESSION]) == 0
    assert capsys.readouterr().out.splitlines() == [
        f"session {SESSION[:8]}… (claude, {NEWER})   context 40k, call 4, cycle 1",
        f"no restart point: the model table does not know {NEWER}"]
    assert cli.main(["restart-point", SESSION, "--json"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["reason"] == f"the model table does not know {NEWER}"
    assert (doc["S"], doc["P"], doc["g"], doc["w"], doc["r"]) == (None,) * 5
    assert "estimate" not in json.dumps(doc)


# --- agents -----------------------------------------------------------------------------

def test_an_agent_past_its_mark_while_the_parent_is_below_the_floor_is_warned_and_its_line_drains():
    s = Session()
    s.settle()
    assert mark.floor(s.event()) == FLOOR_1X
    s.agent_settle(AGENT)
    s.agent_context(AGENT, 101_000)
    agent_event = s.event(agent_id=AGENT)
    own = notice(101_000)
    assert mark.on_tool(agent_event) == own
    assert mark.floor(agent_event) == 0         # the parent's next call must come
    assert mark.floor(s.event()) == 0           # a line waits
    assert mark.on_tool(s.event()) == f"subagent agent-a0190b00… {own}"
    assert mark.on_tool(s.event()) is None      # drained once
    assert mark.floor(s.event()) == FLOOR_1X


def test_an_agent_has_no_crossing(monkeypatch):
    got = []
    monkeypatch.setattr(mark, "handlers", lambda: [
        SimpleNamespace(name="h", load=lambda: lambda c: got.append(c))])
    s = Session()
    s.context(10_000)
    s.agent_context(AGENT, 300_000)
    assert mark.on_tool(s.event(agent_id=AGENT, env={"MOXI_USAGE_CROSSING_AT": "1x"})) is None
    assert got == []


def test_each_agent_is_measured_against_its_own_context():
    s = Session()
    s.settle()
    s.agent_settle(AGENT)
    s.context(300_000)
    assert mark.on_tool(s.event()) == notice(300_000)
    s.agent_context(AGENT, 5_000)
    assert mark.on_tool(s.event(agent_id=AGENT)) is None


# --- Codex and OpenCode -----------------------------------------------------------------
#
# turns' Codex host hands the main session's events the main rollout and a subagent's
# events the subagent's own rollout as `record_path`, with the child's thread id as
# `agent_id`; its OpenCode host hands no `record_path`, and a child session's id as
# `agent_id`. The model rows are the Claude ones above, named by every harness alike.

BOTH = {"MOXI_USAGE_WARN_AT": "1x", "MOXI_USAGE_CROSSING_AT": "1x"}
THREAD = "0190c000-0000-7000-8000-0000000004d1"
CHILD = "0190c000-0000-7000-8000-0000000004d2"


def crossing_handler(monkeypatch):
    got = []
    monkeypatch.setattr(mark, "handlers", lambda: [
        SimpleNamespace(name="launcher", load=lambda: lambda c: got.append(c) or "recycle")])
    return got


def event(harness, session_id, *, agent_id=None, record_path=None, env=BOTH):
    return SimpleNamespace(
        event="after-tool", harness=harness, session_id=session_id, env=_event_env(env),
        agent_id=agent_id, tool="Bash", tool_use_id="exec-1", is_error=False,
        point="after", record_path=record_path, cwd="/work/project")


class Settles:
    """Four calls at S, read by one call (a catch-up) and one more that has caught up,
    for the session or its agent."""

    def settle(self):
        for _ in range(4):
            self.context(S)
        assert mark.on_tool(self.event()) is None
        assert mark.on_tool(self.event()) is None

    def agent_settle(self):
        for _ in range(4):
            self.agent_context(S)
        assert mark.on_tool(self.agent_event()) is None
        assert mark.on_tool(self.agent_event()) is None


class Codex(Settles):
    """A Codex thread, and a subagent it spawned, whose contexts the test sets. A
    thread's call reads half its context from cache, a subagent's none."""

    def __init__(self, *, context_window=258_400):
        self.r = sessions.testing.CodexRollout(Path(sessions.root("codex")), thread_id=THREAD)
        self.context_window = context_window
        self.r.turn(MODEL, context_window=context_window)
        self.child = None

    def context(self, tokens):
        self.r.user("go")
        self.r.request(sessions.testing.token_usage(input_tokens=tokens, cached=tokens // 2),
                       context_window=self.context_window)
        self.r.flush()

    def agent_context(self, tokens):
        if self.child is None:
            self.child = self.r.spawn(CHILD, "explore")
            self.child.turn(MODEL)
        self.child.user("look")
        self.child.request(sessions.testing.token_usage(input_tokens=tokens, cached=0))
        self.r.flush()
        self.child.flush()

    def event(self, **kw):
        return event("codex", THREAD, record_path=str(self.r.path), **kw)

    def agent_event(self, **kw):
        return event("codex", THREAD, agent_id=CHILD, record_path=str(self.child.path), **kw)


class OpenCode(Settles):
    """An OpenCode session, and a child session a task made, whose contexts the test
    sets. Each call misses the cache, so P is half the first call's context."""

    def __init__(self):
        root = Path(sessions.root("opencode"))
        self.db = sessions.testing.OpenCodeDb(root.parent, name=root.name)
        self.s = self.db.session(model=("provider", MODEL))
        self.kid = None

    @staticmethod
    def _step(session, tokens):
        session.user("go", model=("provider", MODEL))
        reply = session.assistant(model=("provider", MODEL))
        reply.step(input_tokens=tokens - 1000, cache_read=1000, output=10)
        reply.complete()

    def context(self, tokens):
        self._step(self.s, tokens)
        self.db.write()

    def agent_context(self, tokens):
        if self.kid is None:
            self.kid = self.s.child(title="look")
        self._step(self.kid, tokens)
        self.db.write()

    def event(self, **kw):
        return event("opencode", self.s.id, **kw)

    def agent_event(self, **kw):
        return event("opencode", self.s.id, agent_id=self.kid.id, **kw)


@pytest.mark.parametrize("make", [Codex, OpenCode], ids=["codex", "opencode"])
def test_a_main_session_gets_the_notice_and_the_crossing_once_per_rise(monkeypatch, make):
    got = crossing_handler(monkeypatch)
    h = make()
    h.settle()
    h.context(50_000)
    assert mark.on_tool(h.event()) is None
    assert mark.floor(h.event()) == FLOOR_1X
    h.context(110_000)
    assert mark.on_tool(h.event()) == f"{notice(110_000)}. recycle"
    assert mark.floor(h.event()) == 0
    h.context(115_000)
    assert mark.on_tool(h.event()) is None
    h.context(S)                                 # compacted: both are armed again
    assert mark.on_tool(h.event()) is None
    for _ in range(3):
        h.context(S)
        assert mark.on_tool(h.event()) is None
    h.context(105_000)
    assert mark.on_tool(h.event()) == f"{notice(105_000)}. recycle"
    harness, session_id = h.event().harness, h.event().session_id
    assert [(c.harness, c.session_id, c.tokens, c.threshold, c.model) for c in got] == [
        (harness, session_id, 110_000, ONE_X, MODEL),
        (harness, session_id, 105_000, ONE_X, MODEL)]
    assert mark.state_file(harness, session_id).is_file()


@pytest.mark.parametrize("make", [Codex, OpenCode], ids=["codex", "opencode"])
def test_a_subagent_is_warned_on_its_own_context_and_its_line_drains(monkeypatch, make):
    got = crossing_handler(monkeypatch)
    h = make()
    h.settle()
    h.agent_settle()
    h.agent_context(101_000)
    own = notice(101_000)
    assert mark.on_tool(h.agent_event()) == own
    assert got == []                             # an agent has no crossing
    assert mark.floor(h.agent_event()) == 0
    assert mark.floor(h.event()) == 0            # a line waits
    label = mark.agent_label(h.agent_event().agent_id)
    assert mark.on_tool(h.event()) == f"subagent {label} {own}"
    assert mark.on_tool(h.event()) is None
    h.agent_context(102_000)
    assert mark.on_tool(h.agent_event()) is None  # fired once per rise
    h.agent_context(S)                            # compacted: armed again
    assert mark.on_tool(h.agent_event()) is None
    for _ in range(3):
        h.agent_context(S)
        assert mark.on_tool(h.agent_event()) is None
    h.agent_context(103_000)
    again = notice(103_000)
    assert mark.on_tool(h.agent_event()) == again
    assert mark.on_tool(h.event()) == f"subagent {label} {again}"
    assert got == []


def test_a_codex_subagents_source_is_its_own_rollout():
    h = Codex()
    h.context(20_000)
    h.agent_context(150_000)
    mark.on_tool(h.agent_event())
    reader = mark._sessions[("codex", THREAD)].readers[CHILD]
    assert reader.source == sessions.Source("codex", str(h.child.path), CHILD, CHILD)


def test_a_codex_event_with_no_record_path_finds_its_rollouts_by_id():
    h = Codex()
    h.settle()
    h.agent_settle()
    h.agent_context(120_000)
    assert mark.on_tool(event("codex", THREAD, agent_id=CHILD)) == notice(120_000)
    h.context(130_000)
    assert mark.on_tool(event("codex", THREAD, env={"MOXI_USAGE_WARN_AT": "1x"})) == (
        f"{notice(130_000)}\nsubagent {mark.agent_label(CHILD)} {notice(120_000)}")


def test_an_open_opencode_step_neither_fires_nor_re_arms():
    """A step still running has no tokens yet; sessions passes over it, so a tool call
    inside it reads the last finished step."""
    one = {"MOXI_USAGE_WARN_AT": "1x"}
    h = OpenCode()
    h.settle()
    h.context(120_000)
    assert mark.on_tool(h.event(env=one)) == notice(120_000)
    h.s.user("go", model=("provider", MODEL))
    reply = h.s.assistant(model=("provider", MODEL))
    reply.step_start()
    reply.tool("bash", {"command": "ls"})
    h.db.write()
    assert mark.on_tool(h.event(env=one)) is None
    reply.step_finish(input_tokens=125_000)
    h.db.write()
    assert mark.on_tool(h.event(env=one)) is None


# --- the floor --------------------------------------------------------------------------

def test_the_floor_is_zero_before_any_reading_and_until_s_settles():
    s = Session()
    assert mark.floor(s.event()) == 0
    for n in range(3):
        s.context(S, read=P)
        mark.on_tool(s.event())
        assert mark.floor(s.event()) == 0
    s.context(S, read=P)
    mark.on_tool(s.event())
    assert mark.floor(s.event()) == FLOOR_1X
    both = {"MOXI_USAGE_WARN_AT": "2x", "MOXI_USAGE_CROSSING_AT": "1.5x"}
    assert mark.floor(s.event(env=both)) == 0      # no step has worked these marks out
    mark.on_tool(s.event(env=both))
    assert mark.floor(s.event(env=both)) == _floor("1.5x")


def test_the_floor_follows_the_newest_model():
    s = Session()
    s.settle()
    s.context(S, model=OTHER)
    mark.on_tool(s.event())
    assert mark.floor(s.event()) == _floor("1x", 0.025)
    s.context(S)                                 # a model switch
    mark.on_tool(s.event())
    assert mark.floor(s.event()) == FLOOR_1X


def test_the_floor_is_zero_while_a_main_purpose_is_fired_and_never_with_both_off():
    s = Session()
    s.settle()
    s.context(ONE_X + 1_000)
    mark.on_tool(s.event())
    assert mark.floor(s.event()) == 0                    # its re-arm must be seen
    assert mark.floor(s.event(env={"MOXI_USAGE_WARN_AT": "off"})) == mark.NEVER
    s.context(ONE_X - 1)                                 # no new cycle: below 60% only
    mark.on_tool(s.event())                              # armed again
    assert mark.floor(s.event()) == FLOOR_1X


def test_a_harness_usage_has_no_reader_for_is_never_read_and_never_fired(caplog):
    s = Session()
    for _ in range(4):
        s.context(ONE_X + 1_000)
    unknown = SimpleNamespace(**{**vars(s.event()), "harness": "madeup"})
    with caplog.at_level(logging.WARNING, logger="moxi.usage"):
        assert mark.floor(unknown) == mark.NEVER
        assert mark.on_tool(unknown) is None
        assert mark.on_tool(SimpleNamespace(**{**vars(unknown), "agent_id": "a1"})) is None
    assert caplog.text == ""
    assert mark.state_file("madeup", s.t.session_id) is None
    assert ("madeup", s.t.session_id) not in mark._sessions


def test_the_floor_is_zero_while_no_mark_is_available():
    write_config(CONFIG + '[[model]]\nid = "claude-free-1"\ninput = 0.0\noutput = 0.0\n')
    s = Session()
    for _ in range(4):
        s.context(S, model="claude-free-1")
    mark.on_tool(s.event())
    s.context(S, model="claude-free-1")
    mark.on_tool(s.event())
    assert mark.floor(s.event()) == 0


def test_the_floor_and_the_listener_take_turns_own_event():
    import dataclasses

    from moxi import modules

    session_event_type = modules.load("turns").api.SessionEvent
    s = Session()
    env = _event_env({"MOXI_USAGE_WARN_AT": "1x"})
    ready = session_event_type(event="ready", harness="claude", session_id=SESSION, env=env)
    s.settle()
    assert mark.floor(dataclasses.replace(ready, env=dict(ready.env))) == FLOOR_1X
    s.context(120_000)
    tool = session_event_type(event="after-tool", harness="claude", session_id=SESSION,
                              env=env, tool="Bash", point="after", record_path=str(s.t.path))
    assert mark.on_tool(tool) == notice(120_000)


# --- crossing handlers ------------------------------------------------------------------

def crossing():
    return mark.Crossing("claude", SESSION, "1x", 120_000, ONE_X, MODEL, NOW)


def test_a_handler_that_raises_costs_only_its_own_line(monkeypatch, caplog):
    def broken(c):
        raise RuntimeError("no")

    monkeypatch.setattr(mark, "handlers", lambda: [
        SimpleNamespace(name="a", load=lambda: broken),
        SimpleNamespace(name="b", load=lambda: lambda c: "line b"),
        SimpleNamespace(name="c", load=lambda: lambda c: 7)])
    with caplog.at_level(logging.WARNING, logger="moxi.usage"):
        assert mark.run_handlers(crossing(), wait=5.0) == ["line b"]
    assert "crossing handler a raised RuntimeError" in caplog.text
    assert "crossing handler c answered a int" in caplog.text


def test_a_handler_past_the_wait_costs_only_its_line(monkeypatch, caplog):
    release = threading.Event()
    monkeypatch.setattr(mark, "handlers", lambda: [
        SimpleNamespace(name="slow", load=lambda: lambda c: release.wait(5) and "late")])
    try:
        with caplog.at_level(logging.WARNING, logger="moxi.usage"):
            assert mark.run_handlers(crossing(), wait=0.0) == []
    finally:
        release.set()
    assert "crossing handler slow did not answer within 0 ms" in caplog.text


@pytest.mark.slow
def test_a_handler_that_overruns_marks_handler_wait_ms_costs_only_its_line(monkeypatch):
    release = threading.Event()
    write_config(CONFIG + "\n[marks]\nhandler_wait_ms = 50\n")
    monkeypatch.setattr(mark, "handlers", lambda: [
        SimpleNamespace(name="slow", load=lambda: lambda c: release.wait(5) and "late"),
        SimpleNamespace(name="quick", load=lambda: lambda c: "quick")])
    s = Session()
    s.settle()
    s.context(110_000)
    try:
        got = mark.on_tool(s.event(env={"MOXI_USAGE_CROSSING_AT": "1x"}))
    finally:
        release.set()
    assert got == "quick"


def test_the_crossing_group_is_read_through_the_cores_extensions(monkeypatch):
    import moxi.modules

    monkeypatch.setattr(mark, "handlers", HANDLERS)
    asked = []
    monkeypatch.setattr(moxi.modules, "extensions",
                        lambda group: asked.append(group) or [])
    assert mark.run_handlers(crossing(), wait=0.0) == []
    assert asked == ["moxi.usage.crossings"]


# --- the fired marks on disk ------------------------------------------------------------

def test_a_restarted_endpoint_does_not_fire_twice_and_gone_deletes_the_file():
    s = Session()
    s.settle()
    s.context(120_000)
    assert mark.on_tool(s.event()) == notice(120_000)
    path = mark.state_file("claude", SESSION)
    doc = json.loads(path.read_text())
    assert doc["readers"]["main"]["notice"]["mark"] == "1x"
    assert doc["marks"] == {"notice": "1x", "crossing": "off"}
    if os.name == "posix":  # Windows keeps no mode bits
        assert oct(path.stat().st_mode & 0o777) == "0o600"
    mark.reset()                                  # a new endpoint process
    s.context(125_000)
    assert mark.on_tool(s.event()) is None        # its first read catches up
    assert mark.on_tool(s.event()) is None        # and the fired mark on disk holds
    mark.gone(SimpleNamespace(event="gone", harness="claude", session_id=SESSION, env={}))
    assert not path.exists()
    assert mark._sessions == {}


@pytest.mark.parametrize("env", [
    {"MOXI_USAGE_WARN_AT": "1x"},
    {"MOXI_USAGE_WARN_AT": "off", "MOXI_USAGE_CROSSING_AT": "1x"}], ids=["notice", "crossing"])
def test_a_re_arm_is_written_too(env):
    s = Session()
    s.settle(env)
    s.context(120_000)
    mark.on_tool(s.event(env=env))
    s.context(10_000)
    mark.on_tool(s.event(env=env))
    doc = json.loads(mark.state_file("claude", SESSION).read_text())
    assert doc["readers"] == {}


def test_a_compaction_re_arms_the_notice_and_each_rise_warns_again():
    s = Session()
    s.settle()
    s.context(120_000)
    assert mark.on_tool(s.event()) == notice(120_000)
    for rise in (130_000, 140_000):
        s.t.compaction(pre_tokens=120_000)
        for _ in range(4):                               # a new cycle, settling at S
            s.context(S, read=P)
            assert mark.on_tool(s.event()) is None
        s.context(rise)
        assert mark.on_tool(s.event()) == notice(rise)
        assert mark.on_tool(s.event()) is None           # once per rise


def test_a_fired_mark_of_another_mark_does_not_hold_this_one():
    s = Session()
    s.settle()
    s.context(120_000)
    mark.on_tool(s.event())
    mark.reset()
    s.context(200_000)
    other = {"MOXI_USAGE_WARN_AT": "1.5x"}
    assert mark.on_tool(s.event(env=other)) is None      # the new endpoint catches up
    assert mark.on_tool(s.event(env=other)) == notice(200_000, "1.5x")


# --- fail open --------------------------------------------------------------------------

def test_every_error_is_logged_once_and_answers_none(monkeypatch, caplog):
    def broken(source, **kw):
        raise OSError("disk gone")

    monkeypatch.setattr(sessions, "records_since", broken)
    s = Session()
    s.context(120_000)
    with caplog.at_level(logging.WARNING, logger="moxi.usage"):
        assert mark.on_tool(s.event()) is None
        assert mark.on_tool(s.event()) is None
    assert caplog.text.count("could not be read for the warn-at mark") == 1


def test_a_broken_event_answers_none():
    assert mark.on_tool(object()) is None
    assert mark.floor(SimpleNamespace(env={"MOXI_USAGE_WARN_AT": "1x"})) == 0


# --- api.mark and the verb --------------------------------------------------------------

def test_api_mark_reads_the_fired_purposes_and_the_marks_recorded():
    s = Session()
    env = {"MOXI_USAGE_WARN_AT": "1x", "MOXI_USAGE_CROSSING_AT": "1.5x"}
    s.settle(env)
    s.context(120_000)
    mark.on_tool(s.event(env=env))
    s.agent_settle(AGENT)
    s.agent_context(AGENT, 150_000)
    mark.on_tool(s.event(agent_id=AGENT, env=env))
    found = api.mark(SESSION, live=False)
    assert isinstance(found, api.MarkState)
    assert (found.harness, found.tokens, found.model, found.marks_from) == (
        "claude", 120_000, MODEL, "record")
    note, cross = found.purpose("notice"), found.purpose("crossing")
    assert (note.mark, note.threshold, note.state) == ("1x", ONE_X, "fired")
    assert note.fired_at is not None
    assert (cross.mark, cross.threshold, cross.state, cross.fired_at) == (
        "1.5x", ONE_HALF_X, "armed", None)
    assert set(found.agents) == {AGENT} and set(found.agents[AGENT]) == {"notice"}
    doc = found.as_dict()
    assert doc["purposes"][0]["state"] == "fired" and "unknown" not in doc


def test_mark_and_restart_point_read_the_given_session_root(tmp_path):
    root = tmp_path / "other-projects"
    s = Session(root=root)
    env = {"MOXI_USAGE_WARN_AT": "1x"}
    s.settle(env)
    s.context(120_000)
    mark.on_tool(s.event(env=env))
    missing = api.session_restart_point(SESSION, harness="claude")
    point = api.session_restart_point(
        SESSION, harness="claude", session_roots={"claude": root})
    found = api.mark(
        SESSION, harness="claude", live=False,
        session_roots={"claude": root})
    assert not missing.found
    assert point.found and point.point is not None
    assert found.tokens == 120_000 and found.purpose("notice").state == "fired"


def test_a_forks_live_and_public_points_exclude_carried_parent_requests(monkeypatch):
    live(monkeypatch)
    s = Session()
    for tokens in (30_000, 34_000, 38_000):
        s.context(tokens, read=tokens - 2_000, carried=True)
    s.context(100_000, read=80_000)
    s.context(110_000, read=100_000)
    assert mark.on_tool(s.event(env={"MOXI_USAGE_WARN_AT": "1x"})) is None

    public = api.session_restart_point(
        SESSION, harness="claude", marks=("1x", "1.5x"))
    live_point = thresholds.point(reader_of().fold, marks=("1x", "1.5x"))
    assert public.point is not None
    assert (public.point.calls, public.point.s, public.point.p) == (2, 110_000, 80_000)
    assert (live_point.calls, live_point.s, live_point.p) == (2, 110_000, 80_000)
    assert {name: value.tokens for name, value in public.point.marks.items()} == {
        name: value.tokens for name, value in live_point.marks.items()}


def pi_session(root, own, *, parent=(30_000, 34_000, 38_000), forked=True):
    """A Pi session at `SESSION`: the parent's requests at the contexts `parent`, then
    the session's own `(context, cache read)` requests. With `forked` the session is a
    fork, so the parent's requests are its carried copy; else they are its own."""
    testing = sessions.testing

    def request(session, tokens, read):
        session.user("go")
        session.assistant("ok", model=MODEL, usage=testing.pi_usage(
            fresh=tokens - read, cache_read=read))

    first = testing.PiSession(root, session_id="pi-parent" if forked else SESSION)
    for tokens in parent:
        request(first, tokens, tokens - 2_000)
    first.write()
    session = (testing.fork(first, session_id=SESSION, at=first.tick(60)) if forked
               else first)
    for tokens, read in own:
        request(session, tokens, read)
    session.write()
    return session


def pi_event(session, env=None):
    if env is None:
        env = {"MOXI_USAGE_WARN_AT": "1x"}
    return SimpleNamespace(
        event="after-tool", harness="pi", session_id=SESSION,
        env=_event_env(env), agent_id=None,
        tool="bash", tool_use_id="call_1", is_error=False, point="after",
        record_path=str(session.path), cwd="/work/project")


@pytest.mark.parametrize("forked,calls,settled,p", [(True, 2, 110_000, 80_000),
                                                     (False, 5, 100_000, 28_000)])
def test_a_pi_forks_live_fold_and_restart_point_leave_its_carried_requests_out(
        monkeypatch, tmp_path, forked, calls, settled, p):
    live(monkeypatch)
    session = pi_session(tmp_path / "pi", ((100_000, 80_000), (110_000, 100_000)),
                         forked=forked)
    assert mark.on_tool(pi_event(session)) is None
    live_point = thresholds.point(reader_of("pi").fold, marks=("1x", "1.5x"))
    assert (live_point.calls, live_point.s, live_point.p) == (calls, settled, p)
    source = sessions.Source("pi", str(session.path), SESSION)
    restart = thresholds.point(thresholds.fold(marks._reader_calls(
        sessions, source, own_chain_only=True)), marks=("1x", "1.5x"))
    assert (restart.calls, restart.s, restart.p) == (calls, settled, p)
    assert {name: value.tokens for name, value in restart.marks.items()} == {
        name: value.tokens for name, value in live_point.marks.items()}


def test_a_pi_forks_own_cache_warming_counts_in_its_live_fold(tmp_path):
    session = pi_session(tmp_path / "pi", ((100_000, 80_000),))
    session.usage_entry(sessions.testing.pi_usage(fresh=0, output=1, cache_read=100_000))
    session.write()
    mark.on_tool(pi_event(session))
    assert reader_of("pi").fold.calls == 2


def test_only_claudes_and_pis_own_carried_facts_are_carried_requests():
    pi_marked = {"carried": {"parentSession": "/p/parent.jsonl"}}
    claude_marked = {"forkedFrom": {"sessionId": "parent", "messageUuid": "message"}}
    cases = [("pi", pi_marked, True), ("pi", claude_marked, False),
             ("claude", claude_marked, True), ("claude", pi_marked, False),
             ("codex", pi_marked, False), ("codex", claude_marked, False),
             ("opencode", pi_marked, False), ("pi", {}, False), ("pi", None, False)]
    for harness, extra, carried in cases:
        record = SimpleNamespace(harness=harness, extra=extra)
        assert mark.carried_request(record) is carried, (harness, extra)


@pytest.mark.parametrize("notice_fired,stop_fired", [
    (False, False),
    (False, True),
    (True, False),
    (True, True),
])
def test_public_fired_purposes_read_notice_and_queue_stop_independently(
        notice_fired, stop_fired):
    if notice_fired:
        s = Session()
        s.settle()
        s.context(120_000)
        assert mark.on_tool(s.event()) == notice(120_000)
    if stop_fired:
        assert stop.latch("claude", SESSION, mark="1.5x", tokens=200_000,
                          threshold=190_000, model=MODEL, at=NOW,
                          purpose=stop.QUEUE)
    found = api.fired_purposes(SESSION, harness="claude")
    assert isinstance(found, api.FiredPurposes)
    assert (found.purpose("notice").fired_at is not None) is notice_fired
    assert (found.purpose("queue-stop").fired_at is not None) is stop_fired
    assert found.as_dict()["purposes"][1]["purpose"] == "queue-stop"


def test_a_self_relaunch_stop_is_not_public_queue_stop_evidence():
    assert stop.latch("claude", SESSION, mark="2.5x", tokens=300_000,
                      threshold=290_000, model=MODEL, at=NOW)
    found = api.fired_purposes(SESSION, harness="claude")
    assert found.purpose("queue-stop").fired_at is None


def test_api_mark_with_nothing_on_disk_is_off():
    s = Session()
    s.context(50_000)
    found = api.mark(SESSION, live=False)
    assert found.marks_from == "nothing"
    assert [p.state for p in found.purposes] == ["off", "off"]


def test_api_mark_reads_a_live_sessions_own_stamps_through_turns(monkeypatch):
    s = Session()
    s.context(50_000)
    monkeypatch.setattr(marks, "_live_marks", lambda sid: {
        "MOXI_USAGE_WARN_AT": "2x", "MOXI_USAGE_CROSSING_AT": None})
    found = api.mark(SESSION)
    assert found.marks_from == "session"
    assert found.purpose("notice").mark == "2x" and found.purpose("notice").state == "armed"


def test_the_marks_verb_prints_one_session_and_every_fired_file(capsys):
    s = Session()
    s.settle()
    s.context(120_000)
    mark.on_tool(s.event())
    assert cli.main(["marks", SESSION]) == 0
    out = capsys.readouterr().out
    assert "context 120,000" in out and f"notice: 1x at {ONE_X:,}, fired" in out
    assert cli.main(["marks"]) == 0
    assert f"claude {SESSION}: notice 1x fired" in capsys.readouterr().out
    assert cli.main(["marks", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["fired"][0]["session_id"] == SESSION
    assert cli.main(["marks", "no-such-session"]) == 1


def _own_point(monkeypatch):
    """A settled session past S with the shipped weight: g blends the starting growth."""
    live(monkeypatch)
    s = Session()
    for _ in range(4):
        s.context(S, read=P)
    s.context(60_000)
    g = (thresholds.STARTING_WEIGHT_CALLS * G + 20_000) / (
        thresholds.STARTING_WEIGHT_CALLS + 4)
    return s, g


def test_restart_point_session_prints_the_sessions_own_numbers_and_marks(
        monkeypatch, capsys):
    s, g = _own_point(monkeypatch)
    assert cli.main(["restart-point", SESSION]) == 0
    head, own, every = capsys.readouterr().out.splitlines()
    assert head == f"session {SESSION[:8]}… (claude, {MODEL})   context 60k, call 5, cycle 1"
    assert own == (f"own numbers: S 40,000 at call 4, P 20,000, g {g:,.0f} a call over 4 "
                   f"calls (the starting 1,500 counts as 10), w 1.0, r 0.05")
    n_star = thresholds.optimum_calls(thresholds.restart_cost(S, P, 1.0, 0.05), 0.05, g)
    cells = "   ".join(f"{m} {math.ceil(thresholds.mark_exact(S, P, g, 1.0, 0.05, m)):,}"
                       for m in ("1x", "1.5x", "2x"))
    assert every == f"restart every {n_star:.1f} calls   {cells}"


def test_restart_point_session_json_and_the_api_give_the_same_answer(monkeypatch, capsys):
    s, g = _own_point(monkeypatch)
    assert cli.main(["restart-point", SESSION, "--harness", "claude", "--json"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert {k: doc[k] for k in ("harness", "session", "agent", "model", "context_tokens",
                                "calls", "cycle", "S", "P", "g", "g_calls",
                                "starting_growth", "w", "r")} == {
        "harness": "claude", "session": SESSION, "agent": None, "model": MODEL,
        "context_tokens": 60_000, "calls": 5, "cycle": 1, "S": S, "P": P, "g": g,
        "g_calls": 4, "starting_growth": 1500, "w": 1.0, "r": 0.05}
    assert set(doc["marks"]) == {"1x", "1.5x", "2x"}
    assert doc["marks"]["2x"]["tokens"] == math.ceil(doc["marks"]["2x"]["exact"])
    assert "reason" not in doc and doc["n_star"] > 0
    found = api.session_restart_point(SESSION)
    assert isinstance(found, api.SessionPoint) and found.as_dict() == doc
    from moxi import modules

    assert modules.load("usage", interface=4).ok


def test_restart_point_session_reads_an_agents_own_calls(monkeypatch, capsys):
    live(monkeypatch)
    s = Session()
    s.settle()
    for tokens in (30_000, 31_000, 32_000, 33_000, 50_000):
        s.agent_context(AGENT, tokens, read=15_000)
    assert cli.main(["restart-point", SESSION, "--agent", AGENT, "--json"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert (doc["agent"], doc["S"], doc["P"], doc["calls"]) == (AGENT, 33_000, 15_000, 5)
    assert cli.main(["restart-point", SESSION, "--agent", AGENT]) == 0
    assert capsys.readouterr().out.startswith(
        f"session {SESSION[:8]}… agent {AGENT[:8]}… (claude, {MODEL})")


def test_restart_point_session_refuses_as_context_does(capsys):
    Session().context(S)
    assert cli.main(["restart-point", "no-such-session"]) == 2
    assert "no session no-such-session found" in capsys.readouterr().err
    assert cli.main(["restart-point", SESSION, "--agent", "nobody"]) == 2
    assert "no agent nobody found" in capsys.readouterr().err
    assert cli.main(["restart-point", "--agent", AGENT]) == 2
    assert "give a SESSION id" in capsys.readouterr().err


def test_restart_point_session_says_why_there_is_no_point(capsys):
    s = Session()
    s.context(S, model="claude-unpriced-1")
    assert cli.main(["restart-point", SESSION]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0].startswith(f"session {SESSION[:8]}… (claude, claude-unpriced-1)")
    assert lines[-1].startswith("no restart point: ")
    assert cli.main(["restart-point", SESSION, "--json"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["reason"] and all("reason" in m for m in doc["marks"].values())


def test_marks_session_shows_the_live_thresholds_the_listener_fires_on(monkeypatch):
    live(monkeypatch)
    s = Session()
    env = {"MOXI_USAGE_WARN_AT": "2x", "MOXI_USAGE_CROSSING_AT": "1x"}
    tokens = 30_000
    for _ in range(60):
        tokens += 3_000
        s.context(tokens, read=15_000)
        mark.on_tool(s.event(env=env))
    found = api.mark(SESSION, live=False)
    own = thresholds.point(reader_of().fold)
    assert found.purpose("crossing").threshold == own.marks["1x"].tokens
    assert found.purpose("crossing").state == "fired"


# --- the sweep --------------------------------------------------------------------------

def test_the_sweep_deletes_old_fired_files_and_old_ceiling_markers():
    from moxi.paths import Layout

    s = Session()
    s.settle()
    s.context(120_000)
    mark.on_tool(s.event())
    old = mark.state_dir() / "claude-old.json"
    old.write_text('{"schema": 1}')
    os.utime(old, (NOW - 8 * 86400, NOW - 8 * 86400))
    ceiling = Layout("usage").state_dir() / "ceiling"
    stale, live = ceiling / "s1" / "a1", ceiling / "s2" / "a2"
    for where, age in ((stale, 9), (live, 1)):
        where.mkdir(parents=True)
        (where / "warn").write_text("")
        for p in (where / "warn", where):
            os.utime(p, (NOW - age * 86400, NOW - age * 86400))
    os.utime(mark.state_file("claude", SESSION), (NOW, NOW))
    swept = marks.sweep(now=NOW, marks_days=7, ceiling_days=7)
    assert (swept.marks, swept.ceiling, swept.kept, swept.problems) == (1, 1, 1, ())
    assert not old.exists() and not (ceiling / "s1").exists() and live.exists()


# --- the stop ---------------------------------------------------------------------------

#: A launch's stop stamps: the mark and its handoff folder.
STOP = {"MOXI_USAGE_STOP_AT": "2.5x", "MOXI_USAGE_STOP_HANDOFFS": "/work/handoffs"}


def stop_at(mark_name="2.5x"):
    """The stop mark's threshold for MODEL where the test sessions settle."""
    return _at(mark_name)


def test_the_stop_is_the_launchs_multiple_stamp_and_off_without_one():
    assert mark.stop_selected(STOP) == "2.5x"
    assert mark.stop_selected({"MOXI_USAGE_STOP_AT": "2x"}) == "2x"
    for value in ("", "off", "soon", "0.5x", "2.125x"):
        assert mark.stop_selected({"MOXI_USAGE_STOP_AT": value}) is None
    assert mark.stop_selected({}) is None
    s = Session()
    s.settle({"MOXI_USAGE_STOP_AT": "2.5x"})
    s.context(stop_at() + 10_000)
    assert mark.on_tool(s.event(env={"MOXI_USAGE_STOP_AT": "soon"})) is None
    assert stop.latched("claude", SESSION) is None


def test_the_stop_fires_once_with_the_stop_text_and_writes_the_latch():
    s = Session()
    s.settle(STOP)
    limit = stop_at()
    assert limit > _at("2x")                      # past the 2x mark
    s.context(limit - 1)
    assert mark.on_tool(s.event(env=STOP)) is None
    assert stop.latch_file("claude", SESSION).exists() is False
    s.context(limit)
    line = mark.on_tool(s.event(env=STOP))
    assert line == stop.stop_text(STOP)
    assert line.startswith("This session is past its stop mark (2.5x). Only wrap-up works "
                           "now: commit your work with git, write your handoff in "
                           "/work/handoffs, send what you owe on comms, then run moxi "
                           "launcher relaunch --self --handoff FILE.")
    path = stop.latch_file("claude", SESSION)
    doc = json.loads(path.read_text())
    assert (doc["mark"], doc["tokens"], doc["threshold"], doc["model"]) == (
        "2.5x", limit, limit, MODEL)
    assert doc["purpose"] == "relaunch"
    if os.name == "posix":  # Windows keeps no mode bits
        assert oct(path.stat().st_mode & 0o777) == "0o600"
    s.context(limit + 5_000)
    assert mark.on_tool(s.event(env=STOP)) is None


def test_a_queue_stop_latches_its_purpose_and_uses_queue_words(tmp_path):
    handoff = tmp_path / "queue" / "job-1" / "1.md"
    env = {"MOXI_USAGE_STOP_AT": "1.5x",
           "MOXI_USAGE_STOP_HANDOFF": str(handoff),
           "MOXI_USAGE_STOP_WAY_OUT": "queue"}
    s = Session()
    s.settle(env)
    limit = stop_at("1.5x")
    s.context(limit)
    line = mark.on_tool(s.event(env=env))
    assert line is not None and "return. The queue starts a fresh run" in line
    doc = json.loads(stop.latch_file("claude", SESSION).read_text())
    assert doc["purpose"] == "queue" and doc["fired_at"] is not None


def test_a_fired_stop_stays_latched_across_a_compaction_and_a_resume():
    s = Session()
    s.settle(STOP)
    limit = stop_at()
    s.context(limit + 1_000)
    assert mark.on_tool(s.event(env=STOP)) == stop.stop_text(STOP)
    s.t.compaction(pre_tokens=limit + 1_000)
    s.context(10_000)                             # a reading below: the stop does not re-arm
    assert mark.on_tool(s.event(env=STOP)) is None
    s.context(limit + 2_000)
    assert mark.on_tool(s.event(env=STOP)) is None
    assert stop.latched("claude", SESSION) is not None
    mark.gone(SimpleNamespace(event="gone", harness="claude", session_id=SESSION, env={}))
    assert stop.latch_file("claude", SESSION).exists()   # gone leaves the latch
    mark.reset()                                  # the resumed session's new endpoint
    s.context(limit + 3_000)
    assert mark.on_tool(s.event(env=STOP)) is None
    assert mark.on_tool(s.event(env=STOP)) is None
    assert stop.latched("claude", SESSION)["tokens"] == limit + 1_000


def test_the_notice_and_the_stop_on_one_call_are_two_lines():
    s = Session()
    env = {**STOP, "MOXI_USAGE_WARN_AT": "1x"}
    s.settle(env)
    s.context(stop_at())
    assert mark.on_tool(s.event(env=env)) == "\n".join(
        [notice(stop_at()), stop.stop_text(STOP)])


@pytest.mark.parametrize("make", [Session, Codex], ids=["claude", "codex"])
def test_one_x_warns_and_one_and_a_half_x_stops_at_the_sessions_own_marks(make):
    h = make()
    env = {"MOXI_USAGE_WARN_AT": "1x", "MOXI_USAGE_STOP_AT": "1.5x"}
    h.settle(env) if isinstance(h, Session) else h.settle()
    h.context(ONE_HALF_X)
    result = mark.on_tool(h.event(env=env))
    assert result == "\n".join([notice(ONE_HALF_X), stop.stop_text(env)])
    assert stop.latched(h.event().harness, h.event().session_id)["threshold"] == ONE_HALF_X


@pytest.mark.parametrize("reported", [True, False], ids=["reported", "model-table"])
def test_each_mark_is_bounded_at_ninety_percent_of_the_session_window(reported):
    small = "model-small-window"
    write_config(CONFIG + f'''
[[model]]
id = "{small}"
input = 10.0
output = 50.0
cache_read = 0.5
window = 80000
''')
    env = {"MOXI_USAGE_WARN_AT": "1x", "MOXI_USAGE_STOP_AT": "1.5x"}
    if reported:
        h = Codex(context_window=80_000)
        h.settle()
    else:
        h = Session()
        h.settle(env, model=small)
    h.context(72_000, **({"model": small} if isinstance(h, Session) else {}))
    session_env = env if reported else {**os.environ, **env}
    if not reported:
        from moxi_usage import models

        assert models.context_window(small, env=session_env) == 80_000
    result = mark.on_tool(h.event(env=session_env))
    assert result == "\n".join([
        notice(72_000, model=small if not reported else MODEL), stop.stop_text(env)])
    assert stop.latched(h.event().harness, h.event().session_id)["threshold"] == 72_000
    shown = api.mark(h.event().session_id, harness=h.event().harness, live=False)
    assert shown.purpose("notice").threshold == 72_000


def test_no_restart_point_has_only_the_window_bound_as_its_hard_mark():
    h = Codex(context_window=100_000)
    env = {"MOXI_USAGE_WARN_AT": "1x", "MOXI_USAGE_STOP_AT": "1.5x"}
    h.r.user("go")
    h.r.request({"input_tokens": 90_000, "output_tokens": 50,
                 "total_tokens": 90_050}, context_window=100_000)
    h.r.flush()
    assert mark.on_tool(h.event(env=env)) == stop.stop_text(env)
    assert stop.latched("codex", THREAD)["threshold"] == 90_000


def test_an_agent_has_no_stop():
    s = Session()
    s.settle(STOP)
    s.agent_settle(AGENT)
    s.agent_context(AGENT, stop_at() + 1_000)
    assert mark.on_tool(s.event(agent_id=AGENT, env=STOP)) is None
    assert stop.latched("claude", SESSION) is None


def test_the_floor_counts_the_stop_until_it_latches():
    s = Session()
    s.settle(STOP)
    assert mark.floor(s.event(env=STOP)) == _floor("2.5x")
    both = {**STOP, "MOXI_USAGE_WARN_AT": "1x"}
    mark.on_tool(s.event(env=both))
    assert mark.floor(s.event(env=both)) == FLOOR_1X
    s.context(stop_at())
    mark.on_tool(s.event(env=STOP))
    assert mark.floor(s.event(env=STOP)) == mark.NEVER
    mark.reset()                                  # read from the latch on disk
    assert mark.floor(s.event(env=STOP)) == mark.NEVER


def test_a_latch_that_cannot_be_written_fires_nothing_and_is_logged_once(monkeypatch,
                                                                         caplog):
    def broken(*args, **kwargs):
        raise OSError("read-only")

    monkeypatch.setattr(stop, "latch", broken)
    s = Session()
    s.settle(STOP)
    s.context(stop_at())
    with caplog.at_level(logging.WARNING, logger="moxi.usage"):
        assert mark.on_tool(s.event(env=STOP)) is None
        assert mark.on_tool(s.event(env=STOP)) is None
    assert [r.message for r in caplog.records] == [
        "the stop latch could not be written; the stop has not fired"]


# --- the live point on the hook path ----------------------------------------------------

def live(monkeypatch):
    """The shipped weight of the starting growth, in place of the fixture's."""
    monkeypatch.setattr(thresholds, "STARTING_WEIGHT_CALLS", 10)


def reader_of(harness=None, session_id=SESSION, agent_id=None):
    return mark._sessions[(harness or "claude", session_id)].readers[agent_id]


def whole(path, *, harness="claude", session_id=SESSION, agent_id=None):
    """The whole function's fold over a file, as `moxi usage marks` reads it: every
    request on the reader's own chain, sidechain and synthetic ones left out."""
    source = sessions.Source(harness, str(path), session_id, agent_id)
    calls = []
    for record in sessions.records(source, kinds=("request",)):
        if agent_id is None and record.sidechain is True or record.synthetic is True:
            continue
        call = thresholds.call_of(record)
        if call is not None:
            calls.append(call)
    return thresholds.fold(calls)


def same(a, b):
    return all(getattr(a, k) == getattr(b, k) for k in thresholds.Fold.__slots__)


def test_a_fresh_install_warns_a_main_session_and_an_agent_from_their_first_calls(
        monkeypatch):
    live(monkeypatch)
    from moxi.paths import Layout
    from moxi_usage import store

    assert not (Layout("usage").state_dir() / "restart-point.json").exists()

    assert not store.index_path().exists()
    s = Session()
    three = {"MOXI_USAGE_WARN_AT": "2x"}
    contexts = [30_000 + 4_000 * n for n in range(80)]
    fired = []
    for n, tokens in enumerate(contexts):
        s.context(tokens, read=15_000)
        line = mark.on_tool(s.event(env=three))
        state = reader_of().fold
        found = thresholds.point(state)
        assert set(found.marks) == {"1x", "1.5x", "2x"} and found.available
        if line is not None:
            fired.append((n, line, found.marks["2x"].tokens))
    assert len(fired) == 1
    n, line, limit = fired[0]
    assert line == notice(contexts[n], "2x") and contexts[n] >= limit and n >= 4
    s.agent_context(AGENT, 30_000, read=15_000)
    mark.on_tool(s.event(agent_id=AGENT))
    agent = thresholds.point(reader_of(agent_id=AGENT).fold)
    assert agent.available and set(agent.marks) == {"1x", "1.5x", "2x"}
    for tokens in range(34_000, 400_000, 4_000):
        s.agent_context(AGENT, tokens, read=15_000)
        line = mark.on_tool(s.event(agent_id=AGENT))
        if line is not None:
            assert line.startswith("context ") and "1x mark" in line
            break
    else:
        raise AssertionError("the agent was never warned")


def test_the_listeners_fold_is_the_whole_functions_over_the_file(monkeypatch):
    live(monkeypatch)
    s = Session()
    for n, tokens in enumerate((40_000, 52_000, 55_000, 61_000, 30_000, 33_000, 90_000)):
        s.context(tokens, read=20_000 if n % 2 else 2_000)
        mark.on_tool(s.event())
        assert same(reader_of().fold, whole(s.t.path))
    assert reader_of().fold.cycle == 2


def test_a_claude_request_handed_on_while_open_is_folded_once():
    s = Session()
    s.settle()
    s.t.user("go")
    handle = s.t.request(usage_block=usage(input_tokens=1_000, cache_read=50_000,
                                           cache_write=0), model=MODEL)
    handle.thinking()
    s.t.flush()
    mark.on_tool(s.event())
    state = reader_of()
    assert state.fold.calls == 5 and len(state.open_ids) == 1
    first = set(state.open_ids)
    handle.text("more of the same request")
    s.t.flush()
    mark.on_tool(s.event())
    assert state.fold.calls == 5
    s.context(70_000)                             # the next request ends it
    mark.on_tool(s.event())
    assert state.fold.calls == 6 and not first & state.open_ids
    assert same(state.fold, whole(s.t.path))


def test_an_opencode_message_read_at_zero_then_filled_is_folded_once():
    h = OpenCode()
    h.settle()
    h.s.user("go", model=("provider", MODEL))
    reply = h.s.assistant(model=("provider", MODEL))
    start = reply.step_start()
    h.db.write()
    mark.on_tool(h.event())
    reader = reader_of("opencode", h.s.id)
    assert reader.fold.calls == 4
    reply.step_finish(input_tokens=60_000, cache_read=1_000, output=10)
    h.db.write()
    mark.on_tool(h.event())
    assert reader.fold.calls == 5 and reader.fold.last_context == 61_000
    reply.text("and a part after the step")
    reply.step(input_tokens=61_000, cache_read=1_000, output=10)
    h.db.write()
    mark.on_tool(h.event())
    assert reader.fold.calls == 6 and start in reader.open_ids


def test_codex_calls_with_no_cache_read_fold_and_give_no_mark_until_one_states_it():
    h = Codex()
    for tokens in (40_000, 41_000, 42_000, 43_000, 200_000):
        h.r.user("go")
        h.r.request({"input_tokens": tokens, "output_tokens": 50, "total_tokens": tokens})
        h.r.flush()
        assert mark.on_tool(h.event()) is None
    reader = reader_of("codex", THREAD)
    assert reader.fold.calls == 5
    assert thresholds.point(reader.fold).reason == thresholds.NO_READS
    assert mark.floor(h.event()) == 0
    h.context(201_000)
    assert mark.on_tool(h.event()) is not None


def test_a_codex_rollout_with_no_write_split_takes_its_single_write_price_or_one():
    write_config(CONFIG + f"""
[[model]]
id = "gpt-writes-1"
input = 10.0
output = 50.0
cache_read = 0.5
cache_write_5m = 12.5
""")
    h = Codex()
    h.settle()
    assert thresholds.point(reader_of("codex", THREAD).fold).w == 1.0
    mark.reset()
    h = Codex()
    h.r.turn("gpt-writes-1")
    h.settle()
    assert thresholds.point(reader_of("codex", THREAD).fold).w == 1.25


def test_opencode_rows_fold_like_a_files(monkeypatch):
    live(monkeypatch)
    h = OpenCode()
    contexts = (40_000, 45_000, 47_000, 52_000, 20_000, 26_000)
    for tokens in contexts:
        h.context(tokens)
        mark.on_tool(h.event())
    reader = reader_of("opencode", h.s.id)
    calls = [thresholds.Call(c, 1_000, None, None, MODEL) for c in contexts]
    expected = thresholds.fold(calls)
    assert (reader.fold.calls, reader.fold.cycle, reader.fold.s, reader.fold.diff_sum) == (
        expected.calls, expected.cycle, expected.s, expected.diff_sum)


# --- catching up --------------------------------------------------------------------------

def test_a_file_past_the_read_bound_fires_nothing_until_it_has_caught_up(monkeypatch):
    s = Session()
    for _ in range(4):
        s.context(S, read=P)
    for _ in range(20):
        s.context(ONE_X + 5_000)
    bound = 3_000 / (1024 * 1024)                  # a few lines a call
    monkeypatch.setattr(mark, "READ_MAX_MIB", bound)
    lines = []
    for _ in range(40):
        lines.append(mark.on_tool(s.event()))
        reader = reader_of()
        if reader.fold.calls < 24:
            assert lines[-1] is None and mark.floor(s.event()) == 0
    assert reader.fold.calls == 24
    assert lines.count(notice(ONE_X + 5_000)) == 1
    assert same(reader.fold, whole(s.t.path))


def test_a_first_read_that_folds_more_than_one_call_fires_on_the_next():
    s = Session()
    for _ in range(4):
        s.context(S, read=P)
    s.context(120_000)
    assert mark.on_tool(s.event()) is None
    assert mark.floor(s.event()) == 0
    assert mark.on_tool(s.event()) == notice(120_000)


def test_an_opencode_readers_first_whole_read_is_a_catch_up():
    h = OpenCode()
    for tokens in (S, S, S, S, 120_000):
        h.context(tokens)
    assert mark.on_tool(h.event()) is None
    assert mark.on_tool(h.event()) == notice(120_000)


def test_a_rewritten_file_starts_the_reader_again():
    s = Session()
    s.settle()
    s.context(60_000)
    mark.on_tool(s.event())
    s.t.write()                                   # the whole file again: a reset
    assert mark.on_tool(s.event()) is None        # folded from nothing: a catch-up
    assert reader_of().fold.calls == 5
    assert same(reader_of().fold, whole(s.t.path))


# --- re-arming ----------------------------------------------------------------------------

def test_a_threshold_that_climbs_past_the_context_does_not_re_arm(monkeypatch):
    live(monkeypatch)
    s = Session()
    s.settle()
    tokens = S
    while True:
        tokens += 2_000
        s.context(tokens)
        if mark.on_tool(s.event()) is not None:
            break
    held = reader_of().purposes["notice"]
    fired_at = held.threshold
    for _ in range(1):                            # a big read: g, and the mark, climb
        tokens += 60_000
        s.context(tokens)
        assert mark.on_tool(s.event()) is None
    climbed = thresholds.point(reader_of().fold).marks["1x"].tokens
    assert climbed > fired_at
    s.context(climbed - 1)                        # under the live mark, over the fired one
    assert climbed - 1 >= 0.6 * tokens
    assert mark.on_tool(s.event()) is None
    assert held.fired_at is not None
    s.t.compaction(pre_tokens=tokens)
    s.context(fired_at // 2, read=1_000)          # a new cycle below the fired threshold
    assert mark.on_tool(s.event()) is None
    assert held.fired_at is None
    state = reader_of().fold
    assert state.cycle == 2 and state.s == fired_at // 2 and state.p == fired_at // 4


# --- calls at once ------------------------------------------------------------------------

@pytest.mark.parametrize("seed", range(12))
def test_calls_at_once_fold_each_request_once_and_fire_once(seed, monkeypatch):
    import random

    rng = random.Random(seed)
    s = Session()
    for _ in range(4):
        s.context(S, read=P)
    mark.on_tool(s.event())
    mark.on_tool(s.event())
    lines = []
    lock = threading.Lock()
    tokens = S
    busy = []
    real_read = mark._read

    def slow_read(*args, **kw):
        busy.append(1)
        found = real_read(*args, **kw)
        if rng.random() < 0.5:
            import time

            time.sleep(0.002)
        return found

    monkeypatch.setattr(mark, "_read", slow_read)

    def call():
        line = mark.on_tool(s.event())
        with lock:
            lines.append(line)

    for _ in range(12):
        for _ in range(rng.randint(1, 3)):
            tokens += rng.randint(3_000, 9_000)
            s.context(tokens)
        workers = [threading.Thread(target=call) for _ in range(4)]
        rng.shuffle(workers)
        for w in workers:
            w.start()
        for w in workers:
            w.join()
    mark.on_tool(s.event())                        # one more reads what was left
    assert same(reader_of().fold, whole(s.t.path))
    said = [line for line in lines if line]
    assert len(said) <= 1 and all(line.startswith("context ") for line in said)
    if tokens >= ONE_X:
        assert len(said) == 1 or reader_of().purposes["notice"].fired_at is not None


def test_a_call_that_finds_the_reader_busy_answers_only_the_waiting_lines():
    s = Session()
    s.settle()
    s.agent_settle(AGENT)
    s.agent_context(AGENT, 120_000)
    own = mark.on_tool(s.event(agent_id=AGENT))
    reader = reader_of()
    s.context(130_000)
    with reader.lock:                              # another call holds the main step
        line = mark.on_tool(s.event())
    assert line == f"subagent agent-a0190b00… {own}"
    assert reader.fold.calls == 4                  # nothing read, nothing folded
    assert mark.on_tool(s.event()) == notice(130_000)


# --- the floor across skipped calls and cycle starts --------------------------------------

def _ready(source, env=None):
    if env is None:
        env = {"MOXI_USAGE_WARN_AT": "1x"}
    return SimpleNamespace(event="ready", source=source, harness="claude",
                           session_id=SESSION, agent_id=None, env=_event_env(env))


def _table():
    from moxi_usage import models

    return models.table()


@pytest.mark.parametrize("seed", range(40))
def test_skipped_calls_fewer_than_three_times_the_weight_keep_the_mark_over_the_floor(
        seed, monkeypatch):
    import random

    live(monkeypatch)
    rng = random.Random(seed)
    table = _table()
    state = thresholds.Fold()
    context = rng.randint(20_000, 60_000)
    state.add(thresholds.Call(context, cache_read=context // 2, model=MODEL))
    for _ in range(3 + rng.randint(0, 60)):        # settled, with n counted pairs
        context += rng.choice((rng.randint(0, 3_000), rng.randint(0, 20_000)))
        state.add(thresholds.Call(context, cache_read=context // 2, model=MODEL))
    found = thresholds.point(state, table=table)
    floors = {m: thresholds.floor_of(each, state) for m, each in found.marks.items()}
    n = state.diff_count
    skipped = state.copy()
    for _ in range(rng.randint(1, 3 * (thresholds.STARTING_WEIGHT_CALLS + n) - 1)):
        context += rng.randint(0, int(state.growth() / 4))     # small calls
        skipped.add(thresholds.Call(context, cache_read=context // 2, model=MODEL))
        now = thresholds.point(skipped, table=table)
        assert skipped.s == state.s and skipped.p == state.p
        for m, low in floors.items():
            assert now.marks[m].tokens >= low, (m, skipped.calls)


def test_past_the_bound_calls_that_stop_growing_can_bring_the_mark_under_the_floor(
        monkeypatch):
    live(monkeypatch)
    table = _table()
    state = thresholds.fold(thresholds.Call(S + 2_000 * k, cache_read=P, model=MODEL)
                            for k in range(10))
    low = thresholds.floor_of(thresholds.point(state, table=table).marks["2x"], state)
    for _ in range(4 * (thresholds.STARTING_WEIGHT_CALLS + state.diff_count)):
        state.add(thresholds.Call(state.last_context, cache_read=P, model=MODEL))
    assert thresholds.point(state, table=table).marks["2x"].tokens < low


@pytest.mark.parametrize("source", ["compact", "clear"])
def test_a_compact_or_clear_ready_reads_0_until_a_step_begun_after_it(source):
    s = Session()
    s.settle()
    assert mark.floor(s.event()) == FLOOR_1X
    assert mark.floor(_ready("startup")) == FLOOR_1X     # another ready changes nothing
    assert mark.floor(_ready(source)) == 0
    assert mark.floor(s.event()) == 0                    # no step since
    assert mark.floor(_ready("resume")) == 0
    s.context(S, read=P)                                 # the context did not shrink
    mark.on_tool(s.event())
    assert reader_of().fold.cycle == 1
    assert mark.floor(s.event()) == FLOOR_1X             # the old floor returns


def test_a_step_already_running_at_the_ready_does_not_lift_it(monkeypatch):
    s = Session()
    s.settle()
    inside, go = threading.Event(), threading.Event()
    real_read = mark._read

    def held_read(*args, **kw):
        inside.set()
        assert go.wait(10)
        return real_read(*args, **kw)

    monkeypatch.setattr(mark, "_read", held_read)
    s.context(S, read=P)
    step = threading.Thread(target=mark.on_tool, args=(s.event(),))
    step.start()
    assert inside.wait(10)
    assert mark.floor(_ready("compact")) == 0
    go.set()
    step.join(10)
    assert reader_of().fold.calls == 5
    assert mark.floor(s.event()) == 0                    # it began before the ready
    mark.on_tool(s.event())
    assert mark.floor(s.event()) == FLOOR_1X


def test_a_new_cycle_found_after_the_ready_holds_the_floor_at_0_to_its_fourth_call():
    s = Session()
    s.settle()
    s.t.compaction(pre_tokens=S)
    assert mark.floor(_ready("compact")) == 0
    for k in range(4):
        s.context(12_000 + 1_000 * k, read=6_000)
        mark.on_tool(s.event())
        assert reader_of().fold.cycle == 2
        if k < 3:
            assert mark.floor(s.event()) == 0
    state = reader_of().fold
    expected = math.floor(state.s + (thresholds.mark_exact(state.s, state.p, G, 1.0, 0.05,
                                                           "1x") - state.s) / 2)
    assert mark.floor(s.event()) == expected < FLOOR_1X


def test_a_compaction_with_no_ready_is_folded_at_the_first_call_at_the_old_floor():
    s = Session()
    s.settle()
    old_floor = mark.floor(s.event())
    assert old_floor == FLOOR_1X
    s.t.compaction(pre_tokens=S)
    tokens, said = 12_000, []
    while not said:
        s.context(tokens, read=6_000)
        if tokens >= mark.floor(s.event()):              # turns skips the calls below it
            line = mark.on_tool(s.event())
            said.append((tokens, line))
        tokens += 4_000
    state = reader_of().fold
    new_mark = thresholds.point(state).marks["1x"].tokens
    assert state.cycle == 2 and new_mark < old_floor
    at, line = said[0]
    assert at >= old_floor and line == notice(at)         # late by at most the gap
    assert at - new_mark <= old_floor - new_mark + 4_000


# --- sent only in time ------------------------------------------------------------------
#
# turns drops an answer that comes back after the event's `deadline`; the listener marks
# a notice fired and clears waiting lines only with `COMMIT_MARGIN_S` left before it.

def late(e):
    """`e` with a deadline 10 ms away: too little left for the answer to count."""
    import time

    e.deadline = time.monotonic() + 0.01
    return e


def timely(e):
    """`e` with a deadline a minute away."""
    import time

    e.deadline = time.monotonic() + 60.0
    return e


def test_a_notice_past_the_deadline_stays_armed_and_goes_out_on_the_next_call():
    s = Session()
    s.settle()
    s.context(120_000)
    assert mark.on_tool(late(s.event())) is None
    path = mark.state_file("claude", SESSION)
    assert not path.exists()                      # nothing marked fired
    assert mark.floor(s.event()) == FLOOR_1X      # still armed: the next call reaches it
    s.context(121_000)
    assert mark.on_tool(timely(s.event())) == notice(121_000)
    assert json.loads(path.read_text())["readers"]["main"]["notice"]["tokens"] == 121_000
    assert mark.on_tool(timely(s.event())) is None


def test_an_event_with_no_deadline_commits_as_before():
    s = Session()
    s.settle()
    s.context(120_000)
    e = s.event()
    e.deadline = None
    assert mark.on_tool(e) == notice(120_000)
    assert mark.on_tool(s.event()) is None        # no deadline field at all: fired once


def test_a_crossing_past_the_deadline_acts_once_and_its_lines_go_out_next(monkeypatch):
    got = crossing_handler(monkeypatch)
    s = Session()
    s.settle(BOTH)
    s.context(110_000)
    assert mark.on_tool(late(s.event(env=BOTH))) is None
    assert len(got) == 1                          # the handlers ran, once
    doc = json.loads(mark.state_file("claude", SESSION).read_text())
    assert set(doc["readers"]["main"]) == {"crossing"}
    assert doc["waiting"] == {"lines": ["recycle"], "dropped": 0}
    assert mark.floor(s.event(env=BOTH)) == 0     # a line waits
    assert mark.on_tool(late(s.event(env=BOTH))) is None
    assert len(got) == 1
    assert mark.on_tool(timely(s.event(env=BOTH))) == f"{notice(110_000)}\nrecycle"
    assert len(got) == 1
    assert "waiting" not in json.loads(mark.state_file("claude", SESSION).read_text())
    assert mark.on_tool(timely(s.event(env=BOTH))) is None


def test_a_stop_past_the_deadline_is_latched_at_once_and_its_text_goes_out_next():
    s = Session()
    s.settle(STOP)
    s.context(stop_at())
    assert mark.on_tool(late(s.event(env=STOP))) is None
    assert stop.latched("claude", SESSION) is not None   # the stop guard refuses by it
    assert mark.on_tool(late(s.event(env=STOP))) is None
    assert mark.on_tool(timely(s.event(env=STOP))) == stop.stop_text(STOP)
    assert mark.on_tool(timely(s.event(env=STOP))) is None


def test_an_agents_notice_past_the_deadline_leaves_no_line_for_its_parent():
    s = Session()
    s.settle()
    s.agent_settle(AGENT)
    s.agent_context(AGENT, 101_000)
    assert mark.on_tool(late(s.event(agent_id=AGENT))) is None
    assert mark.on_tool(s.event()) is None        # nothing waits for the parent
    own = notice(101_000)
    assert mark.on_tool(timely(s.event(agent_id=AGENT))) == own
    assert mark.on_tool(timely(s.event())) == f"subagent agent-a0190b00… {own}"


def test_waiting_lines_past_the_main_deadline_keep_waiting():
    s = Session()
    s.settle()
    s.agent_settle(AGENT)
    s.agent_context(AGENT, 101_000)
    own = notice(101_000)
    assert mark.on_tool(s.event(agent_id=AGENT)) == own
    assert mark.on_tool(late(s.event())) is None
    assert mark.on_tool(timely(s.event())) == f"subagent agent-a0190b00… {own}"


def test_waiting_lines_outlive_an_endpoint_restart():
    s = Session()
    s.settle()
    s.agent_settle(AGENT)
    s.agent_context(AGENT, 101_000)
    own = notice(101_000)
    assert mark.on_tool(s.event(agent_id=AGENT)) == own
    doc = json.loads(mark.state_file("claude", SESSION).read_text())
    assert doc["waiting"]["lines"] == [f"subagent agent-a0190b00… {own}"]
    mark.reset()                                  # a new endpoint process
    assert mark.floor(s.event()) == 0             # read back: a line waits
    assert mark.on_tool(s.event()) == f"subagent agent-a0190b00… {own}"
    assert mark.on_tool(s.event()) is None


def test_waiting_lines_past_the_cap_keep_the_newest_with_one_cut_line():
    lines = [f"line {n} " + "x" * 993 for n in range(6)]          # 1,000 characters each
    kept, dropped = mark.waiting_cut(lines)
    assert kept == lines[3:] and dropped == 3                     # 3,002 fit, 4,003 don't
    assert mark.waiting_cut(["y" * 5000]) == (["y" * 3999 + "…"], 0)
    assert mark.cut_line(1) == (
        "usage dropped 1 older waiting line past its 4,000-character cap")
    s = Session()
    s.context(20_000)
    with mark._session("claude", SESSION).lock:
        mark._session("claude", SESSION).wait(lines[:4])
    with mark._session("claude", SESSION).lock:
        mark._session("claude", SESSION).wait(lines[4:])
    assert mark.on_tool(s.event()) == "\n".join(
        ["usage dropped 3 older waiting lines past its 4,000-character cap", *lines[3:]])
    assert mark.on_tool(s.event()) is None


def test_a_cut_is_kept_on_disk_across_a_restart():
    s = Session()
    s.settle()
    for n in range(5):
        s.agent_context(f"a{n}" + "0" * 15, 101_000)
    s.agent_settle(AGENT)
    session = mark._session("claude", SESSION)
    with session.lock:
        session.wait(["z" * 3990])
    s.agent_context(AGENT, 101_000)
    assert mark.on_tool(s.event(agent_id=AGENT)) == notice(101_000)
    doc = json.loads(mark.state_file("claude", SESSION).read_text())
    assert doc["waiting"]["dropped"] == 1 and len(doc["waiting"]["lines"]) == 1
    mark.reset()
    assert mark.on_tool(s.event()) == "\n".join([
        mark.cut_line(1), f"subagent agent-a0190b00… {notice(101_000)}"])


# --- a crossing's line, whatever went wrong the first time ------------------------------

ONLY_CROSSING = {"MOXI_USAGE_WARN_AT": "off", "MOXI_USAGE_CROSSING_AT": "1x"}


class Handler:
    """A crossing handler whose answers the test gives: text, None, or an exception to
    raise. With `held`, each ask waits for `go` first."""

    def __init__(self, monkeypatch, *answers, held=False):
        self.answers, self.got = list(answers), []
        self.go, self.threads = threading.Event(), []
        if not held:
            self.go.set()
        monkeypatch.setattr(mark, "handlers", lambda: [
            SimpleNamespace(name="launcher", load=lambda: self)])

    def __call__(self, crossing):
        self.got.append(crossing)
        self.threads.append(threading.current_thread())
        assert self.go.wait(20)
        answer = self.answers.pop(0)
        if isinstance(answer, BaseException):
            raise answer
        return answer

    def finish(self):
        """Let the held asks answer, and wait until usage has heard them."""
        self.go.set()
        for thread in self.threads:
            thread.join(20)
            assert not thread.is_alive()


def crossed(env=ONLY_CROSSING, tokens=110_000):
    s = Session()
    s.settle(env)
    s.context(tokens)
    return s


def short_wait(monkeypatch):
    monkeypatch.setattr(mark, "handler_wait", lambda: 0.01)


def on_disk():
    return json.loads(mark.state_file("claude", SESSION).read_text())


def below(s, env=ONLY_CROSSING):
    """A compaction: the next reading is under the mark."""
    s.t.compaction(pre_tokens=110_000)
    s.context(S, read=P)


def prompt(s, env=ONLY_CROSSING):
    e = s.event(env=env)
    e.event = "prompt"
    return e


def test_a_handler_that_answers_after_the_wait_is_heard_on_the_next_call(monkeypatch):
    short_wait(monkeypatch)
    handler = Handler(monkeypatch, "recycle", held=True)
    s = crossed(BOTH)
    assert mark.on_tool(timely(s.event(env=BOTH))) == notice(110_000)
    assert mark.on_tool(timely(s.event(env=BOTH))) is None       # still at work: not asked again
    handler.finish()
    assert on_disk()["waiting"] == {"lines": ["recycle"], "dropped": 0}
    assert mark.floor(s.event(env=BOTH)) == 0
    assert mark.on_tool(timely(s.event(env=BOTH))) == "recycle"
    assert mark.on_tool(timely(s.event(env=BOTH))) is None
    assert len(handler.got) == 1 and "owed" not in on_disk() and "waiting" not in on_disk()


def test_a_late_answer_outlives_an_endpoint_restart(monkeypatch):
    short_wait(monkeypatch)
    handler = Handler(monkeypatch, "recycle", held=True)
    s = crossed()
    assert mark.on_tool(s.event(env=ONLY_CROSSING)) is None
    handler.finish()
    mark.reset()                                  # a new endpoint process
    said = [mark.on_tool(s.event(env=ONLY_CROSSING)) for _ in range(3)]
    assert said == [None, "recycle", None]        # its first read catches up
    assert len(handler.got) == 1


def test_a_late_answer_after_the_context_fell_is_dropped_and_the_next_rise_asks_again(
        monkeypatch, caplog):
    short_wait(monkeypatch)
    handler = Handler(monkeypatch, "first rise", "second rise", held=True)
    s = crossed()
    assert mark.on_tool(s.event(env=ONLY_CROSSING)) is None
    below(s)
    assert mark.on_tool(s.event(env=ONLY_CROSSING)) is None      # re-armed
    handler.finish()
    assert "its line is dropped" in caplog.text
    for _ in range(4):
        s.context(S, read=P)
        assert mark.on_tool(s.event(env=ONLY_CROSSING)) is None
    monkeypatch.setattr(mark, "handler_wait", lambda: 20.0)
    s.context(120_000)
    assert mark.on_tool(s.event(env=ONLY_CROSSING)) == "second rise"
    assert [c.tokens for c in handler.got] == [110_000, 120_000]


def test_a_late_line_that_waits_when_the_context_falls_is_dropped(monkeypatch, caplog):
    short_wait(monkeypatch)
    handler = Handler(monkeypatch, "recycle", held=True)
    s = crossed()
    assert mark.on_tool(s.event(env=ONLY_CROSSING)) is None
    handler.finish()                              # it waits
    below(s)
    assert mark.on_tool(s.event(env=ONLY_CROSSING)) is None
    assert mark.on_tool(s.event(env=ONLY_CROSSING)) is None
    assert "waiting" not in on_disk() and "owed" not in on_disk()
    assert "before its line went out" in caplog.text


@pytest.mark.parametrize("source", ["compact", "clear"])
def test_a_late_line_is_held_from_a_compaction_or_clear_until_a_reading_after_it(
        monkeypatch, source):
    import time

    short_wait(monkeypatch)
    handler = Handler(monkeypatch, "recycle", held=True)
    s = crossed()
    assert mark.on_tool(s.event(env=ONLY_CROSSING)) is None
    handler.finish()
    at = reader_of().at
    monkeypatch.setattr(time, "time", lambda: at + 0.001)
    mark.floor(_ready(source, ONLY_CROSSING))
    # The harness has not written the new cycle's first request yet: the newest reading is
    # still the old cycle's, so neither a tool call nor a prompt takes the line.
    assert mark.on_prompt(prompt(s)) is None
    assert mark.on_tool(s.event(env=ONLY_CROSSING)) is None
    assert mark.on_prompt(prompt(s)) is None
    below(s)
    assert mark.on_tool(s.event(env=ONLY_CROSSING)) is None
    assert mark.on_tool(s.event(env=ONLY_CROSSING)) is None


def test_a_late_line_goes_out_when_a_compaction_left_the_context_past_the_mark(monkeypatch):
    import time

    short_wait(monkeypatch)
    handler = Handler(monkeypatch, "recycle", held=True)
    s = crossed()
    assert mark.on_tool(s.event(env=ONLY_CROSSING)) is None
    handler.finish()
    at = reader_of().at
    monkeypatch.setattr(time, "time", lambda: at + 0.001)
    mark.floor(_ready("compact", ONLY_CROSSING))
    s.context(111_000)
    assert mark.on_tool(s.event(env=ONLY_CROSSING)) == "recycle"


def test_a_late_answer_is_never_given_to_another_session(monkeypatch):
    short_wait(monkeypatch)
    handler = Handler(monkeypatch, "recycle", held=True)
    s = crossed()
    assert mark.on_tool(s.event(env=ONLY_CROSSING)) is None
    other = Session("0190b000-0000-7000-8000-0000000004b2")
    other.settle(ONLY_CROSSING)
    handler.finish()
    other.context(50_000)
    assert mark.on_tool(other.event(env=ONLY_CROSSING)) is None
    assert mark.on_prompt(prompt(other)) is None
    assert mark.on_tool(s.event(env=ONLY_CROSSING)) == "recycle"


def test_a_late_answer_after_gone_writes_no_file(monkeypatch):
    short_wait(monkeypatch)
    handler = Handler(monkeypatch, "recycle", held=True)
    s = crossed()
    assert mark.on_tool(s.event(env=ONLY_CROSSING)) is None
    mark.gone(SimpleNamespace(event="gone", harness="claude", session_id=SESSION, env={}))
    handler.finish()
    assert not mark.state_file("claude", SESSION).exists()


def test_a_handler_that_raised_is_asked_again_with_the_same_crossing(monkeypatch):
    handler = Handler(monkeypatch, RuntimeError("busy"), RuntimeError("busy"), "recycle")
    s = crossed(BOTH)
    assert mark.on_tool(s.event(env=BOTH)) == notice(110_000)
    assert mark.floor(s.event(env=BOTH)) == 0
    s.context(111_000)
    assert mark.on_tool(s.event(env=BOTH)) is None
    assert mark.on_tool(s.event(env=BOTH)) == "recycle"
    assert mark.on_tool(s.event(env=BOTH)) is None
    assert len(handler.got) == 3 and handler.got[0] == handler.got[1] == handler.got[2]


def test_a_handler_is_asked_three_times_in_all_then_one_line_says_it_is_lost(
        monkeypatch, caplog):
    handler = Handler(monkeypatch, *(RuntimeError(f"busy {n}") for n in range(9)))
    s = crossed()
    with caplog.at_level(logging.WARNING, logger="moxi.usage"):
        for _ in range(6):
            assert mark.on_tool(s.event(env=ONLY_CROSSING)) is None
    assert len(handler.got) == 3
    [said] = [r.getMessage() for r in caplog.records]
    assert "launcher" in said and "is lost" in said and "RuntimeError: busy 2" in said
    assert "owed" not in on_disk()


def test_a_handler_that_raises_after_the_wait_is_asked_again_too(monkeypatch):
    short_wait(monkeypatch)
    handler = Handler(monkeypatch, RuntimeError("busy"), "recycle", held=True)
    s = crossed()
    assert mark.on_tool(s.event(env=ONLY_CROSSING)) is None
    handler.finish()
    monkeypatch.setattr(mark, "handler_wait", lambda: 20.0)
    assert mark.on_tool(s.event(env=ONLY_CROSSING)) == "recycle"


def test_a_handler_with_nothing_to_say_is_not_asked_again(monkeypatch):
    handler = Handler(monkeypatch, None)
    s = crossed()
    for _ in range(3):
        assert mark.on_tool(s.event(env=ONLY_CROSSING)) is None
    assert len(handler.got) == 1


def test_only_the_handler_that_raised_is_asked_again(monkeypatch):
    asked, answers = [], [RuntimeError("busy"), "line b"]

    def b(c):
        asked.append("b")
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(mark, "handlers", lambda: [
        SimpleNamespace(name="a", load=lambda: lambda c: asked.append("a") or "line a"),
        SimpleNamespace(name="b", load=lambda: b)])
    s = crossed()
    assert mark.on_tool(s.event(env=ONLY_CROSSING)) == "line a"
    assert mark.on_tool(s.event(env=ONLY_CROSSING)) == "line b"
    assert asked == ["a", "b", "b"]


def test_an_ask_owed_outlives_an_endpoint_restart(monkeypatch):
    handler = Handler(monkeypatch, RuntimeError("busy"), "recycle")
    s = crossed()
    assert mark.on_tool(s.event(env=ONLY_CROSSING)) is None
    mark.reset()                                  # a new endpoint process
    said = [mark.on_tool(s.event(env=ONLY_CROSSING)) for _ in range(3)]
    assert said == [None, "recycle", None]        # its first read catches up
    assert handler.got[0] == handler.got[1]


def test_an_ask_owed_ends_when_the_context_falls(monkeypatch):
    handler = Handler(monkeypatch, RuntimeError("busy"), "recycle")
    s = crossed()
    assert mark.on_tool(s.event(env=ONLY_CROSSING)) is None
    below(s)
    assert mark.on_tool(s.event(env=ONLY_CROSSING)) is None
    assert mark.on_tool(s.event(env=ONLY_CROSSING)) is None
    assert len(handler.got) == 1 and on_disk()["readers"] == {}


def test_the_next_prompt_takes_what_waits_and_asks_what_is_owed(monkeypatch):
    short_wait(monkeypatch)
    handler = Handler(monkeypatch, "recycle", held=True)
    s = crossed()
    assert mark.on_prompt(prompt(s)) is None
    assert mark.on_tool(s.event(env=ONLY_CROSSING)) is None
    assert mark.on_prompt(prompt(s)) is None      # the handler is still at work
    handler.finish()
    assert mark.on_prompt(prompt(s)) == "recycle"
    assert mark.on_prompt(prompt(s)) is None
    assert mark.on_tool(s.event(env=ONLY_CROSSING)) is None
    assert "waiting" not in on_disk()


def test_a_prompt_asks_a_handler_that_raised_again(monkeypatch):
    Handler(monkeypatch, RuntimeError("busy"), "recycle")
    s = crossed()
    assert mark.on_tool(s.event(env=ONLY_CROSSING)) is None
    assert mark.on_prompt(prompt(s)) == "recycle"
    assert mark.on_tool(s.event(env=ONLY_CROSSING)) is None


def test_a_prompt_with_no_mark_stamped_or_of_an_agent_adds_nothing():
    s = Session()
    assert mark.on_prompt(prompt(s, env={})) is None
    assert mark._sessions == {}
    e = prompt(s)
    e.agent_id = AGENT
    assert mark.on_prompt(e) is None


@pytest.mark.parametrize("seed", range(12))
def test_a_late_answer_and_the_next_calls_at_once_send_the_line_once(seed, monkeypatch):
    import random
    import time

    rng = random.Random(seed)
    short_wait(monkeypatch)
    handler = Handler(monkeypatch, "recycle", held=True)
    s = crossed()
    said = [mark.on_tool(s.event(env=ONLY_CROSSING))]
    start = threading.Barrier(6)

    def call(pause):
        start.wait(20)
        time.sleep(pause)
        for _ in range(5):
            said.append(mark.on_tool(s.event(env=ONLY_CROSSING)))

    workers = [threading.Thread(target=call, args=(rng.random() * 0.004,))
               for _ in range(5)]
    for w in workers:
        w.start()
    start.wait(20)
    time.sleep(rng.random() * 0.004)
    handler.finish()
    for w in workers:
        w.join(20)
        assert not w.is_alive()
    said.append(mark.on_tool(s.event(env=ONLY_CROSSING)))
    assert [line for line in said if line] == ["recycle"]
    assert len(handler.got) == 1
    assert "waiting" not in on_disk() and "owed" not in on_disk()


def test_a_crossings_line_past_the_cap_is_logged_as_lost(monkeypatch, caplog):
    Handler(monkeypatch, "recycle")
    s = crossed()
    assert mark.on_tool(late(s.event(env=ONLY_CROSSING))) is None
    session = mark._session("claude", SESSION)
    with session.lock:
        session.wait(["z" * 3999])
    assert "a crossing's line of 7 characters is lost" in caplog.text
    assert "recycle" not in caplog.text                           # never the line's own words


# --- the line for a model whose marks are estimated ---------------------------------------
#
# The main session is told once per model, by its base id, at the first call past the
# catch-up that finds the model's marks estimated: by the waiting lines, so an agent's
# model reaches the main session's next call or prompt.

SECOND_AGENT = "a0190b00000004b2"


def told_models():
    path = mark.state_file("claude", SESSION)
    if not path.exists():
        return []
    return [rec["model"] for rec in json.loads(path.read_text()).get(mark.TOLD_KEY, [])]


def gone():
    mark.gone(SimpleNamespace(event="gone", harness="claude", session_id=SESSION, env={}))


@pytest.mark.parametrize("model,line,said", [(NEWER, TOLD_NEWER, BORROWED),
                                             (NOBODY, TOLD_NOBODY, STANDING)],
                         ids=["borrowed", "standing"])
def test_the_first_call_holds_the_line_and_no_later_call_does(model, line, said):
    write_config(CONFIG + QUILL)
    s = Session()
    for _ in range(4):
        s.context(S, read=P, model=model)
    assert mark.on_tool(s.event()) is None                 # a catch-up says nothing
    assert mark.on_tool(s.event()) == line
    assert mark.on_tool(s.event()) is None
    at = ONE_X if model == NEWER else standing_at("1x")
    s.context(at, model=model)
    assert mark.on_tool(s.event()) == f"{notice(at, model=model)} ({said})"
    s.t.compaction(pre_tokens=at)
    for _ in range(4):
        s.context(S, read=P, model=model)
        assert mark.on_tool(s.event()) is None
    s.context(at, model=model)
    assert mark.on_tool(s.event()) == f"{notice(at, model=model)} ({said})"
    assert told_models() == [model]


def test_a_notice_on_the_first_call_comes_first_and_the_line_after_it():
    write_config(CONFIG + QUILL)
    s = Session()
    s.settle()
    s.context(ONE_X, model=NEWER)
    assert mark.on_tool(s.event()) == (f"{notice(ONE_X, model=NEWER)} ({BORROWED})\n"
                                       f"{TOLD_NEWER}")
    assert mark.on_tool(s.event()) is None


def test_a_second_model_gets_its_own_line_and_the_first_is_not_said_again():
    write_config(CONFIG + QUILL)
    s = Session()
    s.settle(model=NEWER, told=TOLD_NEWER)
    s.context(S, model=NOBODY)
    assert mark.on_tool(s.event()) == TOLD_NOBODY
    s.context(S, model=NEWER)
    assert mark.on_tool(s.event()) is None
    for variant in (f"{NEWER}-20261220", f"{NEWER}[1m]", f"{NOBODY}-2026-12-20"):
        s.context(S, model=variant)
        assert mark.on_tool(s.event()) is None, variant
    assert told_models() == [NEWER, NOBODY]


def test_an_agents_model_is_told_at_the_main_sessions_next_call_once():
    write_config(CONFIG + QUILL)
    s = Session()
    s.settle()
    for _ in range(4):
        s.agent_context(AGENT, S, read=P, model=NEWER)
    assert mark.on_tool(s.event(agent_id=AGENT)) is None   # a catch-up
    assert mark.on_tool(s.event(agent_id=AGENT)) is None   # told, not in the agent's answer
    assert told_models() == [NEWER]
    assert mark.floor(s.event()) == 0                      # a line waits for the main loop
    assert mark.on_tool(s.event()) == TOLD_NEWER
    assert mark.on_tool(s.event()) is None
    s.agent_context(AGENT, S, model=NEWER)
    assert mark.on_tool(s.event(agent_id=AGENT)) is None
    assert mark.on_tool(s.event()) is None


def test_two_agents_on_one_model_give_one_line():
    s = Session()
    s.settle()
    s.agent_settle(AGENT, model=NOBODY)
    s.agent_settle(SECOND_AGENT, model=NOBODY)
    assert mark.on_tool(s.event()) == TOLD_NOBODY
    assert mark.on_tool(s.event()) is None
    assert told_models() == [NOBODY]


def test_an_agent_on_the_main_sessions_model_gives_no_second_line():
    write_config(CONFIG + QUILL)
    s = Session()
    s.settle(model=NEWER, told=TOLD_NEWER)
    s.agent_settle(AGENT, model=NEWER)
    assert mark.on_tool(s.event()) is None


def test_a_waiting_line_comes_at_a_prompt_before_any_tool_call():
    write_config(CONFIG + QUILL)
    s = Session()
    s.settle()
    s.agent_settle(AGENT, model=NEWER)
    e = s.event()
    e.event = "prompt"
    assert mark.on_prompt(e) == TOLD_NEWER
    assert mark.on_prompt(e) is None
    assert mark.on_tool(s.event()) is None


def test_a_call_past_its_deadline_leaves_the_line_waiting_once():
    write_config(CONFIG + QUILL)
    s = Session()
    for _ in range(4):
        s.context(S, read=P, model=NEWER)
    assert mark.on_tool(s.event()) is None
    assert mark.on_tool(late(s.event())) is None
    assert on_disk()["waiting"]["lines"] == [TOLD_NEWER]
    assert mark.on_tool(late(s.event())) is None
    assert on_disk()["waiting"]["lines"] == [TOLD_NEWER]
    assert mark.on_tool(timely(s.event())) == TOLD_NEWER
    assert mark.on_tool(timely(s.event())) is None
    assert told_models() == [NEWER]


def test_an_endpoint_that_starts_again_says_nothing_again():
    write_config(CONFIG + QUILL)
    s = Session()
    s.settle(model=NEWER, told=TOLD_NEWER)
    kept = on_disk()[mark.TOLD_KEY]
    assert [sorted(rec) for rec in kept] == [["at", "from", "model"]]
    assert (kept[0]["model"], kept[0]["from"]) == (NEWER, OLDER)
    mark.reset()                                           # a new endpoint process
    s.context(S, model=NEWER)
    assert mark.on_tool(s.event()) is None                 # its first read catches up
    s.context(S, model=NEWER)
    assert mark.on_tool(s.event()) is None
    s.context(ONE_X, model=NEWER)
    assert mark.on_tool(s.event()) == f"{notice(ONE_X, model=NEWER)} ({BORROWED})"
    assert on_disk()[mark.TOLD_KEY] == kept


def test_a_line_still_waiting_when_the_endpoint_stopped_is_sent_once():
    write_config(CONFIG + QUILL)
    s = Session()
    for _ in range(4):
        s.context(S, read=P, model=NEWER)
    assert mark.on_tool(s.event()) is None
    assert mark.on_tool(late(s.event())) is None
    mark.reset()                                           # a new endpoint process
    assert mark.on_tool(s.event()) == TOLD_NEWER           # a catch-up, which sends it
    assert mark.on_tool(s.event()) is None
    assert told_models() == [NEWER]


def test_a_session_resumed_after_its_endpoint_ended_is_told_once_more():
    write_config(CONFIG + QUILL)
    s = Session()
    s.settle(model=NEWER, told=TOLD_NEWER)
    gone()
    assert not mark.state_file("claude", SESSION).exists()
    s.context(S, model=NEWER)
    assert mark.on_tool(s.event()) is None                 # the resumed endpoint catches up
    assert mark.on_tool(s.event()) == TOLD_NEWER
    for _ in range(2):
        s.context(S, model=NEWER)
        assert mark.on_tool(s.event()) is None
    assert told_models() == [NEWER]


def test_two_readers_at_once_on_one_model_give_one_line(monkeypatch):
    from moxi_usage import estimates

    write_config(CONFIG + QUILL)
    s = Session()
    for _ in range(4):
        s.context(S, read=P, model=NEWER)
        s.agent_context(AGENT, S, read=P, model=NEWER)
    assert mark.on_tool(s.event()) is None                 # each reader's catch-up
    assert mark.on_tool(s.event(agent_id=AGENT)) is None
    both = threading.Barrier(2, timeout=20)
    real = estimates.line_of

    def together(point):
        both.wait()                                        # each reader has looked: none told
        return real(point)

    monkeypatch.setattr(estimates, "line_of", together)
    answers = {}
    threads = [threading.Thread(target=lambda key=key, e=e: answers.__setitem__(
        key, mark.on_tool(e))) for key, e in (("main", s.event()),
                                              ("agent", s.event(agent_id=AGENT)))]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
    assert not any(thread.is_alive() for thread in threads)
    assert answers["agent"] is None
    heard = [answers["main"], mark.on_tool(s.event()), mark.on_tool(s.event())]
    assert [line for line in heard if line is not None] == [TOLD_NEWER]
    assert told_models() == [NEWER]


@pytest.mark.parametrize("env", [{"MOXI_USAGE_STOP_AT": "2.5x"},
                                 {"MOXI_USAGE_CROSSING_AT": "1x"}], ids=["stop", "crossing"])
def test_with_only_a_stop_or_a_crossing_stamped_the_main_session_is_told(env):
    write_config(CONFIG + QUILL)
    s = Session()
    s.settle(env, model=NEWER, told=TOLD_NEWER)
    for _ in range(4):
        s.agent_context(AGENT, S, read=P, model=NOBODY)
    assert mark.on_tool(s.event(agent_id=AGENT, env=env)) is None
    assert mark.on_tool(s.event(agent_id=AGENT, env=env)) is None
    assert mark.on_tool(s.event(env=env)) is None          # an agent isn't read: not told
    assert told_models() == [NEWER]


def test_no_stamp_or_calls_that_state_no_cache_read_tell_nothing():
    s = Session()
    for _ in range(4):
        s.context(S, read=P, model=NOBODY)
    for _ in range(2):
        assert mark.on_tool(s.event(env={})) is None
    h = Codex()
    h.r.turn(NOBODY)
    for tokens in (40_000, 41_000, 42_000, 43_000, 44_000):
        h.r.user("go")
        h.r.request({"input_tokens": tokens, "output_tokens": 50, "total_tokens": tokens})
        h.r.flush()
        assert mark.on_tool(h.event()) is None
    assert not mark.state_dir().exists()


def test_a_model_priced_only_under_its_provider_or_at_an_input_price_of_0_tells_nothing():
    write_config(CONFIG + QUILL.replace(OLDER, "acme/acme-coder-2")
                 + '[[model]]\nid = "claude-free-1"\ninput = 0.0\noutput = 0.0\n')
    rollout = sessions.testing.CodexRollout(Path(sessions.root("codex")), thread_id=THREAD,
                                            provider="acme")
    rollout.turn("acme-coder-2", context_window=1_000_000)
    for _ in range(6):
        rollout.user("go")
        rollout.request(sessions.testing.token_usage(input_tokens=S, cached=S // 2),
                        context_window=1_000_000)
        rollout.flush()
        assert mark.on_tool(event("codex", THREAD, record_path=str(rollout.path),
                                  env={"MOXI_USAGE_WARN_AT": "1x"})) is None
    s = Session()
    for _ in range(4):
        s.context(S, read=P, model="claude-free-1")
    for _ in range(2):
        assert mark.on_tool(s.event()) is None
    assert not mark.state_dir().exists()


def test_a_priced_model_writes_and_answers_as_before():
    s = Session()
    s.settle()
    assert not mark.state_dir().exists()
    s.context(ONE_X)
    assert mark.on_tool(s.event()) == notice(ONE_X)
    assert sorted(on_disk()) == ["harness", "marks", "readers", "schema", "session_id",
                                 "updated_at"]
    assert mark._session("claude", SESSION).models_told == {}


def test_a_priced_session_imports_no_estimate_at_the_listener(tmp_path):
    s = Session()
    for _ in range(4):
        s.context(S, read=P)
    s.context(ONE_X)
    env = _event_env({"MOXI_USAGE_WARN_AT": "1x"})
    code = ("import sys; from types import SimpleNamespace as N; "
            "from moxi_usage import mark, thresholds; "
            "thresholds.STARTING_WEIGHT_CALLS = 10 ** 15; "
            "e = N(event='after-tool', harness='claude', session_id=sys.argv[1], "
            f"agent_id=None, env={env!r}, record_path=sys.argv[2]); "
            "mark.on_tool(e); print(repr(mark.on_tool(e))); "
            "print('moxi_usage.estimates' in sys.modules)")
    out = subprocess.run([sys.executable, "-c", code, SESSION, str(s.t.path)],
                         capture_output=True, text=True, check=True).stdout.splitlines()
    assert out == [repr(notice(ONE_X)), "False"]


def test_a_row_for_the_model_added_tells_nothing_more_nor_does_its_removal(capsys):
    write_config(CONFIG + QUILL)
    s = Session()
    s.settle(model=NEWER, told=TOLD_NEWER)
    assert [one.model for one in api.session_estimates(SESSION)] == [NEWER]
    write_config(CONFIG + QUILL + QUILL.replace(OLDER, NEWER))
    s.context(S, model=NEWER)
    assert mark.on_tool(s.event()) is None
    assert api.session_estimates(SESSION) == []
    write_config(CONFIG + QUILL)                           # the row taken away again
    s.context(S, model=NEWER)
    assert mark.on_tool(s.event()) is None
    assert told_models() == [NEWER]
    assert [one.model for one in api.session_estimates(SESSION)] == [NEWER]


def test_a_file_that_holds_only_the_models_told_reads_as_one_with_nothing_fired(capsys):
    write_config(CONFIG + QUILL)
    s = Session()
    s.settle(model=NEWER, told=TOLD_NEWER)
    assert "waiting" not in on_disk() and on_disk()["readers"] == {}
    assert cli.main(["marks"]) == 0
    assert capsys.readouterr().out == ""
    [kept] = marks.fired()
    assert kept.readers == {} and "told" not in json.dumps(kept.as_dict())
    state = api.mark(SESSION, live=False)
    assert [p.state for p in state.purposes] == ["armed", "off"] and state.agents == {}
    assert [p.fired_at for p in api.fired_purposes(SESSION).purposes] == [None, None]
    swept = marks.sweep(now=NOW, marks_days=7, ceiling_days=7)
    assert (swept.marks, swept.problems) == (0, ())


def _write_marks(doc):
    path = mark.state_file("claude", SESSION)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"schema": mark.SCHEMA, "harness": "claude",
                                "session_id": SESSION, **doc}))


@pytest.mark.parametrize("readers", [{}, [], "main"], ids=["dict", "list", "text"])
def test_a_file_with_malformed_entries_keeps_what_can_be_read(readers):
    write_config(CONFIG + QUILL)
    _write_marks({"readers": readers, "waiting": {"lines": ["kept"], "dropped": 0},
                  mark.TOLD_KEY: [
        "claude-quill-3-2", {"model": NOBODY, "from": 3, "at": NOW}, {"model": ""},
        {"model": NOBODY, "from": None, "at": "soon"},
        {"model": NEWER, "from": OLDER, "at": NOW}]})
    s = Session()
    for _ in range(4):
        s.context(S, read=P, model=NEWER)
    assert mark.on_tool(s.event()) == "kept"               # a catch-up sends what waits
    assert mark.on_tool(s.event()) is None                 # NEWER was told already
    s.context(S, model=NOBODY)
    assert mark.on_tool(s.event()) == TOLD_NOBODY          # no entry of it could be read
    assert told_models() == [NEWER, NOBODY]


@pytest.mark.parametrize("told", [None, "claude-quill-3-2", {"model": NEWER}],
                         ids=["missing", "text", "dict"])
def test_a_file_with_no_list_of_models_told_reads_as_none_told(told):
    write_config(CONFIG + QUILL)
    _write_marks({} if told is None else {mark.TOLD_KEY: told})
    s = Session()
    for _ in range(4):
        s.context(S, read=P, model=NEWER)
    assert mark.on_tool(s.event()) is None
    assert mark.on_tool(s.event()) == TOLD_NEWER
    assert told_models() == [NEWER]


# --- a reminder when a subagent ends while the crossing stands --------------------------

PLUGIN_CALL = "toolu_plugin_e3db16098bc14c429422deec8488290b"
SECOND = "a0190b00000004b2"
#: The call that started a subagent, as its sidecar names it, and the one a notice names.
CALL = "toolu_01Kf3qVb7d2"


def notified(*task_ids, call=CALL):
    """A prompt as Claude Code submits it with one task notification per id."""
    return "".join(
        f"<task-notification>\n<task-id>{task_id}</task-id>\n"
        f"<tool-use-id>{call}</tool-use-id>\n<status>completed</status>\n"
        f"<summary>Agent \"look\" completed</summary>\n<result>found it</result>\n"
        "</task-notification>\n" for task_id in task_ids)


def told(s, *task_ids, opens=False, call=CALL, env=ONLY_CROSSING):
    """The prompt that tells the end of `task_ids`, as turns hands it: no record path."""
    e = prompt(s, env)
    e.text, e.opens, e.record_path = notified(*task_ids, call=call), opens, None
    return e


def spawned(s, agent_id=AGENT, *, call=CALL, plugin=None):
    """A subagent of the main session that `call` started; `plugin` is its sidecar's
    `pluginSteered`, left out when None."""
    child = s.t.subagent(agent_id, tool_use_id=call)
    if plugin is not None:
        child.sidecar["pluginSteered"] = plugin
    child.user("look")
    child.flush()
    return child


def agent_call(s, response=None, *, tool="Agent", is_error=False, dropped=None,
               env=ONLY_CROSSING):
    """The after-tool event of a main-session `Agent` call, its result handed in."""
    e = s.event(env=env)
    e.tool, e.tool_use_id, e.tool_input = tool, "toolu_01Ag", {"prompt": "look"}
    e.tool_response, e.is_error, e.tool_io_dropped = response, is_error, dropped
    return e


def finished(agent_id=AGENT):
    return {"status": "completed", "agentId": agent_id,
            "content": [{"type": "text", "text": "found it"}]}


def turn_ended(outcome="answer", env=ONLY_CROSSING, session_id=SESSION):
    return SimpleNamespace(event="turn", harness="claude", session_id=session_id,
                           env=_event_env(env), agent_id=None, turn_id="turn-1",
                           outcome=outcome, own=False)


def first_line(monkeypatch, *answers):
    """A session past the crossing mark whose first line went out on a tool call, its
    handler answering `answers` after it."""
    handler = Handler(monkeypatch, "recycle", *answers)
    s = crossed()
    assert mark.on_tool(s.event(env=ONLY_CROSSING)) == "recycle"
    return s, handler


def a_sign(s):
    """A later tool call of the main session, which shows a new request."""
    assert mark.on_tool(s.event(env=ONLY_CROSSING)) is None


def reminded(handler):
    return [c for c in handler.got if c.is_reminder]


def test_a_background_end_mid_turn_asks_again_with_the_crossings_own_mark_and_time(
        monkeypatch):
    s, handler = first_line(monkeypatch, "remind")
    spawned(s)
    a_sign(s)
    assert mark.on_prompt(told(s, AGENT)) == "remind"
    first, again = handler.got
    assert not first.is_reminder and again.is_reminder
    assert ((again.mark, again.at, again.tokens, again.threshold, again.model)
            == (first.mark, first.at, first.tokens, first.threshold, first.model))
    a_sign(s)
    assert len(handler.got) == 2


def test_a_background_end_while_idle_asks_again(monkeypatch):
    s, handler = first_line(monkeypatch, "remind")
    spawned(s)
    assert mark.on_turn(turn_ended()) is None
    assert mark.on_prompt(told(s, AGENT, opens=True)) == "remind"
    assert len(reminded(handler)) == 1


@pytest.mark.parametrize("tool", ["Agent", "Task"])
@pytest.mark.parametrize("how", ["finished", "failed", "dropped"])
def test_a_foreground_end_asks_again(monkeypatch, tool, how):
    s, handler = first_line(monkeypatch, "remind")
    e = {"finished": agent_call(s, finished(), tool=tool),
         "failed": agent_call(s, "Agent type 'look' not found", tool=tool, is_error=True),
         "dropped": agent_call(s, None, tool=tool, dropped=True)}[how]
    assert mark.on_tool(e) == "remind"
    [again] = reminded(handler)
    assert (again.mark, again.at) == (handler.got[0].mark, handler.got[0].at)
    a_sign(s)
    assert len(handler.got) == 2


def test_no_reminder_under_the_limit(monkeypatch):
    handler = Handler(monkeypatch)
    s = Session()
    s.settle(ONLY_CROSSING)
    spawned(s)
    s.context(60_000)
    a_sign(s)
    assert mark.on_prompt(told(s, AGENT)) is None
    assert mark.on_tool(agent_call(s, finished())) is None
    assert handler.got == []


def test_no_reminder_after_a_compaction_brought_the_context_under_the_mark(monkeypatch):
    s, handler = first_line(monkeypatch, "remind")
    spawned(s)
    below(s)
    a_sign(s)                                     # the reading under the mark re-arms it
    assert mark.on_prompt(told(s, AGENT)) is None
    assert mark.on_tool(agent_call(s, finished())) is None
    assert len(handler.got) == 1


@pytest.mark.parametrize("env", [ONLY_CROSSING, BOTH])
def test_no_reminder_for_a_subagents_own_event(monkeypatch, env):
    s, handler = first_line(monkeypatch, "remind")
    spawned(s)
    spawned(s, SECOND)
    a_sign(s)
    e = told(s, SECOND, env=env)
    e.agent_id = AGENT
    assert mark.on_prompt(e) is None
    e = agent_call(s, finished(SECOND), env=env)
    e.agent_id = AGENT
    mark.on_tool(e)
    assert len(handler.got) == 1


def test_no_reminder_with_no_crossing_mark(monkeypatch):
    handler = Handler(monkeypatch, "remind")
    warn = {"MOXI_USAGE_WARN_AT": "1x"}
    s = Session()
    s.settle(warn)
    s.context(110_000)
    assert mark.on_tool(s.event(env=warn)) == notice(110_000)
    spawned(s)
    assert mark.on_tool(s.event(env=warn)) is None
    assert mark.on_prompt(told(s, AGENT, env=warn)) is None
    assert mark.on_tool(agent_call(s, finished(), env=warn)) is None
    assert mark.on_turn(turn_ended(env=warn)) is None
    assert handler.got == []


@pytest.mark.parametrize("agents", [True, False])
def test_no_reminder_for_a_background_shell(monkeypatch, agents):
    s, handler = first_line(monkeypatch, "remind")
    if agents:
        spawned(s)
    a_sign(s)
    assert mark.on_prompt(told(s, "bq3x9k2m1")) is None
    assert len(handler.got) == 1


@pytest.mark.parametrize("response", [
    {"status": "async_launched", "agentId": AGENT, "description": "look"}, None])
def test_no_reminder_for_a_background_start_or_a_call_with_no_result(monkeypatch, response):
    s, handler = first_line(monkeypatch, "remind")
    assert mark.on_tool(agent_call(s, response)) is None
    assert mark.on_tool(agent_call(s, response, tool="Bash")) is None
    assert len(handler.got) == 1


@pytest.mark.parametrize("call", ["toolu_01Zq9fork", PLUGIN_CALL])
def test_no_reminder_for_a_plugins_fork_or_fresh_helper(monkeypatch, call):
    s, handler = first_line(monkeypatch, "remind")
    spawned(s, call=PLUGIN_CALL, plugin=True)
    a_sign(s)
    assert mark.on_prompt(told(s, AGENT, call=call)) is None
    assert len(handler.got) == 1


@pytest.mark.parametrize("entry", ["steered later", "no field", "plugin id named twice"])
def test_a_subagent_the_main_session_started_asks_again(monkeypatch, entry):
    s, handler = first_line(monkeypatch, "remind")
    spawned(s, call={"plugin id named twice": "toolu_plugin_toolu_01Kf3"}.get(entry, CALL),
            plugin={"no field": None}.get(entry, True))
    a_sign(s)
    assert mark.on_prompt(told(s, AGENT, call=PLUGIN_CALL)) == "remind"


@pytest.mark.parametrize("listing", [
    "unreadable", "raises", "part unreadable", "no source"])
def test_a_listing_that_cannot_be_read_asks_again(monkeypatch, listing):
    s, handler = first_line(monkeypatch, "remind")
    spawned(s, call=PLUGIN_CALL, plugin=True)
    a_sign(s)
    if listing == "no source":
        monkeypatch.setattr(mark, "_main_source", lambda session, event: None)
    else:
        def broken(source):
            if listing == "raises":
                raise OSError("denied")
            if listing == "unreadable":
                return sessions.SubagentListing(source, "unreadable", reason="denied")
            return sessions.SubagentListing(source, "listed", unreadable_parts=(
                ("subagents/workflows", "denied"),))

        monkeypatch.setattr(sessions, "subagents", broken)
    assert mark.on_prompt(told(s, AGENT, call=PLUGIN_CALL)) == "remind"


# The orders the main session's events can come in.

def test_two_ends_in_one_step_mid_turn_give_one_line(monkeypatch):
    s, handler = first_line(monkeypatch, "remind", "too many")
    spawned(s)
    spawned(s, SECOND)
    a_sign(s)
    assert mark.on_prompt(told(s, AGENT)) == "remind"
    assert mark.on_prompt(told(s, SECOND)) is None
    assert len(reminded(handler)) == 1


def test_two_ends_in_one_prompt_give_one_line(monkeypatch):
    s, handler = first_line(monkeypatch, "remind", "too many")
    spawned(s)
    spawned(s, SECOND)
    a_sign(s)
    assert mark.on_prompt(told(s, AGENT, SECOND)) == "remind"
    assert len(reminded(handler)) == 1


def test_an_end_after_a_tool_call_gets_its_line_with_the_record_a_request_behind(
        monkeypatch):
    s, handler = first_line(monkeypatch, "remind", "again")
    spawned(s)
    spawned(s, SECOND)
    a_sign(s)
    assert mark.on_prompt(told(s, AGENT)) == "remind"
    a_sign(s)                                     # its request is not in the record yet
    assert mark.on_prompt(told(s, SECOND)) == "again"


@pytest.mark.parametrize("how", ["reading failed", "lock held"])
def test_the_last_end_after_a_call_that_read_nothing_gets_its_line(monkeypatch, how):
    s, handler = first_line(monkeypatch, "remind", "again", "foreground")
    spawned(s)
    spawned(s, SECOND)
    a_sign(s)
    assert mark.on_prompt(told(s, AGENT)) == "remind"
    if how == "reading failed":
        real = mark._read

        def broken(*args, **kwargs):
            raise OSError("the disk went away")

        monkeypatch.setattr(mark, "_read", broken)
        a_sign(s)
        monkeypatch.setattr(mark, "_read", real)
    else:
        lock = reader_of().lock
        assert lock.acquire(blocking=False)
        try:
            a_sign(s)
        finally:
            lock.release()
    assert mark.on_prompt(told(s, SECOND)) == "again"
    if how == "lock held":                        # a foreground end on such a call too
        lock.acquire()
        try:
            assert mark.on_tool(agent_call(s, finished())) == "foreground"
        finally:
            lock.release()


@pytest.mark.parametrize("opens", [True, False])
@pytest.mark.parametrize("outcome", ["answer", "aborted", "error"])
def test_an_end_after_a_turn_answered_with_text_only_gets_its_line(monkeypatch, outcome,
                                                                    opens):
    s, handler = first_line(monkeypatch, "remind", "again")
    spawned(s)
    spawned(s, SECOND)
    a_sign(s)
    assert mark.on_prompt(told(s, AGENT)) == "remind"
    assert mark.on_turn(turn_ended(outcome)) is None
    assert mark.on_prompt(told(s, SECOND, opens=opens)) == "again"


@pytest.mark.parametrize("order", ["queued", "late turn row", "turn between"])
def test_two_ends_that_each_open_a_turn_each_get_a_line(monkeypatch, order):
    """Two prompts queued before one turn and two prompts with a turn between whose row
    comes late hand the listener the same events: each end gets a line."""
    s, handler = first_line(monkeypatch, "remind", "again", "harmless")
    spawned(s)
    spawned(s, SECOND)
    spawned(s, "a0190b00000004b3")
    a_sign(s)
    assert mark.on_prompt(told(s, AGENT, opens=True)) == "remind"
    if order == "turn between":
        mark.on_turn(turn_ended())
    assert mark.on_prompt(told(s, SECOND, opens=True)) == "again"
    if order == "late turn row":
        mark.on_turn(turn_ended())
        # The late row is a sign after the second line: a third end gets one more.
        assert mark.on_prompt(told(s, "a0190b00000004b3")) == "harmless"
    else:
        assert mark.on_prompt(told(s, "a0190b00000004b3")) is None


def test_two_idle_ends_that_make_two_turns_each_get_a_line(monkeypatch):
    s, handler = first_line(monkeypatch, "remind", "again")
    spawned(s)
    spawned(s, SECOND)
    assert mark.on_turn(turn_ended()) is None
    assert mark.on_prompt(told(s, AGENT, opens=True)) == "remind"
    assert mark.on_turn(turn_ended()) is None
    assert mark.on_prompt(told(s, SECOND, opens=True)) == "again"


def test_an_end_after_a_request_whose_calls_were_all_refused_gets_its_line(monkeypatch):
    import time

    s, handler = first_line(monkeypatch, "remind", "again")
    spawned(s)
    spawned(s, SECOND)
    spawned(s, "a0190b00000004b3")
    a_sign(s)
    at = reader_of().at
    monkeypatch.setattr(time, "time", lambda: at + 0.5)
    assert mark.on_prompt(told(s, AGENT)) == "remind"
    assert mark.on_prompt(told(s, SECOND)) is None     # nothing new in the record yet
    s.context(111_000)                            # a request after the line, no tool call
    assert mark.on_prompt(told(s, "a0190b00000004b3")) == "again"


def test_parallel_foreground_ends_get_a_line_each(monkeypatch):
    s, handler = first_line(monkeypatch, "remind", "again")
    assert mark.on_tool(agent_call(s, finished())) == "remind"
    assert mark.on_tool(agent_call(s, finished(SECOND))) == "again"


def test_an_end_in_the_step_of_the_first_line_gets_none_and_after_a_parallel_call_one(
        monkeypatch):
    s, handler = first_line(monkeypatch, "one too many")
    spawned(s)
    spawned(s, SECOND)
    assert mark.on_prompt(told(s, AGENT)) is None
    a_sign(s)                                     # a call that ran beside the first
    assert mark.on_prompt(told(s, SECOND)) == "one too many"


def test_an_end_after_the_endpoint_was_replaced_gets_a_line(monkeypatch):
    s, handler = first_line(monkeypatch, "remind")
    spawned(s)
    mark.reset()                                  # a new endpoint process
    assert mark.on_tool(s.event(env=ONLY_CROSSING)) is None      # its first read catches up
    assert mark.on_tool(s.event(env=ONLY_CROSSING)) is None
    assert mark.on_prompt(told(s, AGENT)) == "remind"


# The first line, and an end beside it.

def test_an_end_on_the_call_that_crosses_adds_nothing(monkeypatch):
    handler = Handler(monkeypatch, "recycle", "too many")
    s = Session()
    s.settle(ONLY_CROSSING)
    s.context(110_000)
    assert mark.on_tool(agent_call(s, finished())) == "recycle"
    a_sign(s)
    assert len(handler.got) == 1


def test_an_end_while_the_first_line_is_owed_adds_nothing(monkeypatch):
    handler = Handler(monkeypatch, RuntimeError("busy"), "recycle", "too many")
    s = crossed()
    spawned(s)
    assert mark.on_tool(s.event(env=ONLY_CROSSING)) is None
    assert mark.on_prompt(told(s, AGENT)) == "recycle"
    assert reminded(handler) == [] and len(handler.got) == 2


def test_a_crossing_passed_by_the_turns_last_request_gives_its_first_line_at_the_end(
        monkeypatch):
    handler = Handler(monkeypatch, "recycle", "too many")
    s = Session()
    s.settle(ONLY_CROSSING)
    spawned(s)
    s.context(110_000)                            # the turn's last request: no tool call
    assert mark.on_prompt(prompt(s)) is None      # a prompt that tells no end reads nothing
    assert mark.on_prompt(told(s, AGENT)) == "recycle"
    [first] = handler.got
    assert not first.is_reminder and first.tokens == 110_000
    assert on_disk()["readers"]["main"]["crossing"]["tokens"] == 110_000
    assert mark.on_prompt(told(s, AGENT)) is None


# A reminder's line comes once, whatever went wrong the first time.

def test_a_reminder_whose_handler_raised_is_given_once(monkeypatch):
    s, handler = first_line(monkeypatch, RuntimeError("busy"), "remind")
    spawned(s)
    a_sign(s)
    assert mark.on_prompt(told(s, AGENT)) is None
    assert mark.on_tool(s.event(env=ONLY_CROSSING)) == "remind"
    a_sign(s)
    assert len(handler.got) == 3 and handler.got[1] == handler.got[2]


def test_a_reminder_answered_late_is_given_once(monkeypatch):
    s, handler = first_line(monkeypatch, "remind")
    spawned(s)
    a_sign(s)
    short_wait(monkeypatch)
    handler.go.clear()
    assert mark.on_prompt(told(s, AGENT)) is None
    handler.finish()
    assert on_disk()["waiting"]["lines"] == ["remind"]
    assert mark.on_tool(s.event(env=ONLY_CROSSING)) == "remind"
    assert mark.on_prompt(told(s, AGENT)) is None   # no new request since it went out
    assert len(handler.got) == 2


def test_an_endpoint_replaced_with_a_reminder_open_gives_it_once(monkeypatch):
    s, handler = first_line(monkeypatch, RuntimeError("busy"), "remind")
    spawned(s)
    a_sign(s)
    assert mark.on_prompt(told(s, AGENT)) is None
    assert on_disk()["owed"]["crossing"]["is_reminder"] is True
    mark.reset()                                  # a new endpoint process
    said = [mark.on_tool(s.event(env=ONLY_CROSSING)) for _ in range(3)]
    assert said == [None, "remind", None]         # its first read catches up
    assert len(reminded(handler)) == 2 and "owed" not in on_disk()


def test_an_endpoint_replaced_after_a_reminder_gives_none_until_the_next_end(monkeypatch):
    s, handler = first_line(monkeypatch, "remind", "again")
    spawned(s)
    spawned(s, SECOND)
    a_sign(s)
    assert mark.on_prompt(told(s, AGENT)) == "remind"
    mark.reset()
    assert [mark.on_tool(s.event(env=ONLY_CROSSING)) for _ in range(3)] == [None] * 3
    assert len(handler.got) == 2
    assert mark.on_prompt(told(s, SECOND)) == "again"


def test_an_endpoint_replaced_while_idle_gives_the_reminder_at_the_ends_prompt(monkeypatch):
    s, handler = first_line(monkeypatch, "remind")
    spawned(s)
    mark.reset()
    assert mark.on_turn(turn_ended()) is None     # not held: nothing made, nothing read
    assert mark._sessions == {}
    assert mark.on_prompt(told(s, AGENT, opens=True)) == "remind"
    assert [c.is_reminder for c in handler.got] == [False, True]


def test_a_first_read_from_before_a_compaction_does_not_count(monkeypatch):
    import time

    s, handler = first_line(monkeypatch, "remind")
    spawned(s)
    at = reader_of().at                           # the newest request's time
    mark.reset()
    monkeypatch.setattr(time, "time", lambda: at + 0.001)
    mark.floor(_ready("compact", ONLY_CROSSING))
    assert mark.on_prompt(told(s, AGENT, opens=True)) is None
    s.context(111_000)
    assert mark.on_tool(s.event(env=ONLY_CROSSING)) == "remind"


@pytest.mark.parametrize("past", [True, False])
def test_after_a_compaction_a_reminder_waits_for_a_reading(monkeypatch, past):
    import time

    s, handler = first_line(monkeypatch, "remind")
    spawned(s)
    a_sign(s)
    at = reader_of().at
    monkeypatch.setattr(time, "time", lambda: at + 0.001)
    mark.floor(_ready("compact", ONLY_CROSSING))
    assert mark.on_prompt(told(s, AGENT)) is None
    assert mark.on_prompt(prompt(s)) is None
    if past:
        s.context(111_000)
        assert mark.on_tool(s.event(env=ONLY_CROSSING)) == "remind"
        assert len(reminded(handler)) == 1
    else:
        below(s)
        assert mark.on_tool(s.event(env=ONLY_CROSSING)) is None
        assert mark.on_tool(s.event(env=ONLY_CROSSING)) is None
        assert reminded(handler) == [] and "owed" not in on_disk()


def test_a_fault_in_a_reminder_costs_only_the_reminder(monkeypatch, caplog):
    s, handler = first_line(monkeypatch, "remind")
    spawned(s)
    a_sign(s)

    def broken(text):
        raise RuntimeError("no catalog")

    monkeypatch.setattr(sessions, "ended_tasks", broken)
    session = mark._session("claude", SESSION)
    with session.lock:
        session.wait(["a line that waits"])
    assert mark.on_prompt(told(s, AGENT)) == "a line that waits"
    assert reminded(handler) == [] and "reminder" in caplog.text


def test_a_marks_file_without_a_reminder_is_as_it_was(monkeypatch):
    Handler(monkeypatch, RuntimeError("busy"), "recycle")
    s = crossed()
    assert mark.on_tool(s.event(env=ONLY_CROSSING)) is None
    text = mark.state_file("claude", SESSION).read_text()
    assert "is_reminder" not in text
    assert sorted(json.loads(text)["owed"]["crossing"]) == [
        "at", "harness", "mark", "model", "session_id", "threshold", "tokens"]


def test_a_crossing_names_a_reminder_only_when_it_is_one():
    plain = mark.Crossing("claude", SESSION, "1x", 110_000, 100_000, MODEL, NOW)
    again = mark.Crossing("claude", SESSION, "1x", 110_000, 100_000, MODEL, NOW,
                          is_reminder=True)
    assert "is_reminder" not in plain.as_dict() and not plain.is_reminder
    assert again.as_dict() == {**plain.as_dict(), "is_reminder": True}
    assert mark.Crossing(**plain.as_dict()) == plain
    assert mark.Crossing(**again.as_dict()) == again != plain
    with pytest.raises(TypeError):
        mark.Crossing("claude", SESSION, "1x", 110_000, 100_000, MODEL, NOW,
                      True)  # noqa: FBT003 -- is_reminder must refuse a position


def test_a_turns_end_makes_no_session_and_answers_none():
    assert mark.on_turn(turn_ended()) is None
    assert mark.on_turn(turn_ended(env={})) is None
    assert mark.on_turn(SimpleNamespace()) is None
    assert mark._sessions == {}


def test_an_endpoint_replaced_while_idle_gives_a_waiting_reminder_at_the_ends_prompt(
        monkeypatch):
    s, handler = first_line(monkeypatch, "remind", "too many")
    spawned(s)
    spawned(s, SECOND)
    a_sign(s)
    short_wait(monkeypatch)
    handler.go.clear()
    assert mark.on_prompt(told(s, AGENT)) is None
    handler.finish()                              # its line waits, on disk
    mark.reset()
    assert mark.on_prompt(told(s, SECOND, opens=True)) == "remind"
    assert len(reminded(handler)) == 1


# --- percent marks ----------------------------------------------------------------------
# A percent mark `<n>%` sits at n% of the window `moxi usage context` measures against.
# WIDE and NARROW are priced as MODEL is, with windows of 1,000,000 and 200,000; FREE has
# an input price of 0; BARE is priced with no window; OWN has a window and no cache-read
# price, so the table can't price it.

WIDE, NARROW, FREE = "claude-wide-4-1", "claude-narrow-4-1", "claude-free-4-1"
BARE, OWN = "claude-bare-4-1", "claude-own-4-1"
PERCENT = f"""
[[model]]
id = "{WIDE}"
input = 10.0
output = 50.0
cache_read = 0.5
window = 1000000

[[model]]
id = "{NARROW}"
input = 10.0
output = 50.0
cache_read = 0.5
window = 200000

[[model]]
id = "{FREE}"
input = 0.0
output = 0.0
cache_read = 0.0
window = 1000000

[[model]]
id = "{BARE}"
input = 10.0
output = 50.0
cache_read = 0.5

[[model]]
id = "{OWN}"
input = 10.0
output = 50.0
window = 400000
"""
AT_30 = {"MOXI_USAGE_WARN_AT": "30%"}
ASSUMED = f"estimated from an assumed 200,000-token window; {UPDATE}"
PERCENT_CROSSING = {"MOXI_USAGE_WARN_AT": "off", "MOXI_USAGE_CROSSING_AT": "30%"}


def stamped(stamps):
    """A session's environment with `stamps`: the listener reads the model table under it."""
    return {**os.environ, **stamps}


def percent_session(env=AT_30, *, model=WIDE, told=None):
    write_config(CONFIG + QUILL + PERCENT)
    s = Session()
    s.settle(stamped(env), model=model, told=told)
    return s


def test_a_percent_stamp_is_a_mark_and_other_spellings_are_not():
    assert mark.selected({"MOXI_USAGE_WARN_AT": "30%", "MOXI_USAGE_CROSSING_AT": "7%"}) == (
        "30%", "7%")
    for value in ("030%", "30.0%", " 30%", "30 %", "+30%", "30%\n", "30", "0%", "91%",
                  "95%", "٣٠%"):
        assert mark.selected({"MOXI_USAGE_WARN_AT": value}) == (None, None), value


def test_a_percent_fires_once_at_its_share_of_the_window(capsys):
    s = percent_session()
    assert mark.floor(s.event(env=stamped(AT_30))) == (S + 300_000) // 2
    s.context(299_999, model=WIDE)
    assert mark.on_tool(s.event(env=stamped(AT_30))) is None
    s.context(300_000, model=WIDE)
    assert mark.on_tool(s.event(env=stamped(AT_30))) == f"context 300k: past the 30% mark for {WIDE}"
    s.context(310_000, model=WIDE)
    assert mark.on_tool(s.event(env=stamped(AT_30))) is None
    assert api.context(SESSION).percent == 31.0
    state = api.mark(SESSION, live=False)
    notice_state = state.purpose("notice")
    assert (notice_state.mark, notice_state.threshold, notice_state.state,
            notice_state.estimated) == ("30%", 300_000, "fired", None)
    assert "estimated" not in notice_state.as_dict()
    assert on_disk()["readers"]["main"]["notice"]["threshold"] == 300_000
    assert cli.main(["marks", SESSION]) == 0
    assert "notice: 30% at 300,000, fired" in capsys.readouterr().out


def test_api_context_reads_30_percent_at_the_mark():
    s = percent_session()
    s.context(300_000, model=WIDE)
    assert mark.on_tool(s.event(env=stamped(AT_30))) == notice(300_000, "30%", WIDE)
    assert api.context(SESSION).percent == 30.0


def test_a_percent_goes_by_the_window_a_codex_record_reports():
    h = Codex(context_window=500_000)
    env = {"MOXI_USAGE_WARN_AT": "30%"}
    for _ in range(4):
        h.context(S)
    assert mark.on_tool(h.event(env=env)) is None
    assert mark.on_tool(h.event(env=env)) is None
    h.context(149_999)
    assert mark.on_tool(h.event(env=env)) is None
    h.context(150_000)
    assert mark.on_tool(h.event(env=env)) == notice(150_000, "30%")
    state = api.mark(THREAD, harness="codex", live=False).purpose("notice")
    assert (state.threshold, state.state, state.estimated) == (150_000, "fired", None)
    assert api.context(THREAD, harness="codex").percent == 30.0


def test_a_1m_id_fires_at_its_own_window_and_a_named_mark_keeps_the_base_window():
    long_id = f"{NARROW}[1m]"
    s = percent_session(model=long_id)
    s.context(60_000, model=long_id)
    assert mark.on_tool(s.event(env=stamped(AT_30))) is None
    s.context(299_999, model=long_id)
    assert mark.on_tool(s.event(env=stamped(AT_30))) is None
    s.context(300_000, model=long_id)
    assert mark.on_tool(s.event(env=stamped(AT_30))) == notice(300_000, "30%", NARROW)
    assert api.mark(SESSION, live=False).purpose("notice").threshold == 300_000
    assert api.context(SESSION).window == 1_000_000

    def named(model):
        state = thresholds.fold(thresholds.Call(S, cache_read=P, model=model)
                                for _ in range(4))
        found = thresholds.point(state, marks=("2x", "30%"))
        mark.bound_thresholds(found, hard_mark=None, reported_window=None)
        return found.marks["2x"].tokens, found.marks["30%"].tokens

    assert named(long_id) == (named(NARROW)[0], 300_000)
    assert named(NARROW) == (_at("2x"), 60_000)


@pytest.mark.parametrize("window", [None, 400_000], ids=["own-row", "reported"])
def test_an_unpriced_model_with_a_known_window_fires_exactly_and_says_nothing(window):
    write_config(CONFIG + QUILL + PERCENT)
    rollout = sessions.testing.CodexRollout(Path(sessions.root("codex")), thread_id=THREAD)
    model = OWN if window is None else NOBODY
    rollout.turn(model, context_window=window)
    env = {"MOXI_USAGE_WARN_AT": "30%"}
    heard = []
    for tokens in (S, S, S, S, None, 119_999, 120_000):
        if tokens is not None:
            rollout.user("go")
            rollout.request(sessions.testing.token_usage(input_tokens=tokens,
                                                         cached=tokens // 2),
                            context_window=window)
            rollout.flush()
        heard.append(mark.on_tool(event("codex", THREAD, record_path=str(rollout.path),
                                        env=env)))
    assert heard == [None] * 6 + [notice(120_000, "30%", model)]
    assert thresholds.point(reader_of("codex", THREAD).fold).estimate is not None
    assert api.session_estimates(THREAD, harness="codex") == []


@pytest.mark.parametrize("model,at,said", [
    (NEWER, 300_000, BORROWED), (NOBODY, 60_000, ASSUMED), (BARE, 60_000, ASSUMED)],
    ids=["borrowed", "assumed", "priced-without-window"])
def test_a_borrowed_or_assumed_window_fires_and_says_it_is_an_estimate(
        model, at, said, capsys):
    s = percent_session(model=model)
    s.context(at - 1, model=model)
    assert mark.on_tool(s.event(env=stamped(AT_30))) is None
    s.context(at, model=model)
    assert mark.on_tool(s.event(env=stamped(AT_30))) == f"{notice(at, '30%', model)} ({said})"
    s.context(at + 1, model=model)
    assert mark.on_tool(s.event(env=stamped(AT_30))) is None       # no early line, at any call
    assert mark.on_prompt(prompt(s, stamped(AT_30))) is None
    assert api.session_estimates(SESSION) == []
    assert "told" not in on_disk()
    assert cli.main(["marks", SESSION]) == 0
    out = capsys.readouterr().out
    assert f"notice: 30% at {at:,}, fired" in out and f"({said})" in out
    assert "context marks for" not in out
    assert cli.main(["marks", SESSION, "--json"]) == 0
    shown = json.loads(capsys.readouterr().out)["purposes"][0]
    assert (shown["mark"], shown["threshold"], shown["estimated"]) == ("30%", at, said)


def test_a_percent_beside_a_crossing_at_1x_keeps_the_early_line_and_its_own_words(
        monkeypatch):
    got = crossing_handler(monkeypatch)
    rollout = sessions.testing.CodexRollout(Path(sessions.root("codex")), thread_id=THREAD)
    rollout.turn(NOBODY, context_window=500_000)
    env = {"MOXI_USAGE_WARN_AT": "30%", "MOXI_USAGE_CROSSING_AT": "1x"}

    def heard(tokens):
        if tokens is not None:
            rollout.user("go")
            rollout.request(sessions.testing.token_usage(input_tokens=tokens,
                                                         cached=tokens // 2),
                            context_window=500_000)
            rollout.flush()
        return mark.on_tool(event("codex", THREAD, record_path=str(rollout.path), env=env))

    assert heard(S) == told_line(NOBODY, STANDING, 500_000)     # as today, at the first call
    assert [heard(t) for t in (S, S, S, None)] == [None] * 4
    assert heard(standing_at("1x") - 1) is None
    assert heard(standing_at("1x")) == "recycle"
    assert [c.threshold for c in got] == [standing_at("1x")]
    assert heard(149_999) is None
    assert heard(150_000) == notice(150_000, "30%", NOBODY)


@pytest.mark.parametrize("model", [FREE, "no-reads"])
def test_a_percent_needs_no_price_and_no_cache_read_where_2x_does(model):
    write_config(CONFIG + PERCENT)
    rollout = sessions.testing.CodexRollout(Path(sessions.root("codex")), thread_id=THREAD)
    rollout.turn(FREE if model == FREE else MODEL, context_window=1_000_000)
    env = {"MOXI_USAGE_WARN_AT": "30%"}
    named = {"MOXI_USAGE_WARN_AT": "2x"}

    def call(tokens):
        rollout.user("go")
        if model == FREE:
            spent = sessions.testing.token_usage(input_tokens=tokens, cached=tokens // 2)
        else:
            spent = {"input_tokens": tokens, "output_tokens": 50, "total_tokens": tokens}
        rollout.request(spent, context_window=1_000_000)
        rollout.flush()

    heard = []
    for tokens in (S, S, S, S, None, 299_999, 300_000):
        if tokens is not None:
            call(tokens)
        heard.append(mark.on_tool(event("codex", THREAD, record_path=str(rollout.path),
                                        env=env)))
    assert heard == [None] * 6 + [notice(300_000, "30%", FREE if model == FREE else MODEL)]
    mark.reset()
    for _ in range(2):
        assert mark.on_tool(event("codex", THREAD, record_path=str(rollout.path),
                                  env=named)) is None
    call(950_000)
    assert mark.on_tool(event("codex", THREAD, record_path=str(rollout.path),
                              env=named)) is None


def test_an_agent_with_a_percent_stamped_is_warned_at_2x_and_the_file_keeps_30():
    s = percent_session()
    for _ in range(4):
        s.agent_context(AGENT, S, read=P, model=NARROW)
    agent = s.event(agent_id=AGENT, env=stamped(AT_30))
    assert mark.on_tool(agent) is None
    assert mark.on_tool(agent) is None
    assert 60_000 < _at("2x") < 180_000                  # 30%, 2x and the cap apart
    for tokens in (60_000, 61_000, _at("2x") - 1):
        s.agent_context(AGENT, tokens, model=NARROW)
        assert mark.on_tool(agent) is None, tokens
    s.agent_context(AGENT, _at("2x"), model=NARROW)
    own = notice(_at("2x"), "2x", NARROW)
    assert mark.on_tool(agent) == own
    assert mark.on_tool(s.event(env=stamped(AT_30))) == f"subagent {mark.agent_label(AGENT)} {own}"
    doc = on_disk()
    assert doc["marks"] == {"notice": "30%", "crossing": "off"}
    assert doc["readers"][AGENT]["notice"]["mark"] == "2x"
    assert api.mark(SESSION, live=False).purpose("notice").mark == "30%"


def test_an_agent_with_only_a_percent_crossing_hears_nothing():
    s = percent_session(PERCENT_CROSSING)
    s.agent_context(AGENT, 900_000, model=NARROW)
    assert mark.on_tool(s.event(agent_id=AGENT, env=stamped(PERCENT_CROSSING))) is None
    assert mark.on_tool(s.event(agent_id=AGENT, env=stamped(PERCENT_CROSSING))) is None


def percent_crossed(monkeypatch, *answers):
    handler = Handler(monkeypatch, *answers)
    s = percent_session(PERCENT_CROSSING)
    s.context(300_000, model=WIDE)
    return s, handler


def test_a_percent_crossing_fires_rearms_and_fires_again(monkeypatch):
    s, handler = percent_crossed(monkeypatch, "recycle", "again")
    assert mark.on_tool(s.event(env=stamped(PERCENT_CROSSING))) == "recycle"
    [first] = handler.got
    assert (first.mark, first.tokens, first.threshold, first.model) == (
        "30%", 300_000, 300_000, WIDE)
    s.t.compaction(pre_tokens=300_000)
    s.context(S, read=P, model=WIDE)
    assert mark.on_tool(s.event(env=stamped(PERCENT_CROSSING))) is None
    assert "crossing" not in on_disk()["readers"].get("main", {})
    s.context(310_000, model=WIDE)
    assert mark.on_tool(s.event(env=stamped(PERCENT_CROSSING))) == "again"
    assert [c.mark for c in handler.got] == ["30%", "30%"]


def test_a_percent_crossing_outlives_a_replaced_endpoint_and_is_reminded(monkeypatch):
    s, handler = percent_crossed(monkeypatch, "recycle", "remind")
    assert mark.on_tool(s.event(env=stamped(PERCENT_CROSSING))) == "recycle"
    spawned(s)
    mark.reset()                                  # a new endpoint process
    assert mark.on_tool(s.event(env=stamped(PERCENT_CROSSING))) is None   # its first read catches up
    assert mark.on_tool(s.event(env=stamped(PERCENT_CROSSING))) is None   # and the fired mark holds
    assert mark.on_prompt(told(s, AGENT, env=stamped(PERCENT_CROSSING))) == "remind"
    first, again = handler.got
    assert again.is_reminder and not first.is_reminder
    assert (again.mark, again.at, again.threshold) == ("30%", first.at, 300_000)


def test_a_percent_crossings_owed_line_outlives_a_replaced_endpoint(monkeypatch):
    s, handler = percent_crossed(monkeypatch, RuntimeError("busy"), "recycle")
    assert mark.on_tool(s.event(env=stamped(PERCENT_CROSSING))) is None
    mark.reset()                                  # a new endpoint process
    said = [mark.on_tool(s.event(env=stamped(PERCENT_CROSSING))) for _ in range(3)]
    assert said == [None, "recycle", None]        # its first read catches up
    assert handler.got[0] == handler.got[1] and handler.got[0].mark == "30%"


def test_a_percent_below_s_is_not_skipped_by_the_floor():
    write_config(CONFIG + PERCENT)
    s = Session()
    env = stamped({"MOXI_USAGE_WARN_AT": "30%"})
    for _ in range(4):
        s.context(310_000, read=155_000, model=WIDE)
    assert mark.on_tool(s.event(env=env)) is None             # a catch-up
    assert mark.on_tool(s.event(env=env)) == notice(310_000, "30%", WIDE)
    s.context(290_000, model=WIDE)                            # no new cycle
    assert mark.on_tool(s.event(env=env)) is None
    assert mark.floor(s.event(env=env)) <= 300_000
    s.context(300_000, model=WIDE)
    assert mark.on_tool(s.event(env=env)) == notice(300_000, "30%", WIDE)


def test_a_percent_above_s_has_the_floor_halfway_and_2x_keeps_its_own():
    s = percent_session()
    assert mark.floor(s.event(env=stamped(AT_30))) == (S + 300_000) // 2
    s2x = stamped({"MOXI_USAGE_WARN_AT": "2x"})
    mark.reset()
    assert mark.on_tool(s.event(env=s2x)) is None
    assert mark.on_tool(s.event(env=s2x)) is None
    assert mark.floor(s.event(env=s2x)) == _floor("2x")


def test_3x_imports_nothing_beyond_the_mark_module():
    env = _event_env({"MOXI_USAGE_WARN_AT": "3x"})
    code = ("import sys; from types import SimpleNamespace as N; import __future__; "
            "before = set(sys.modules); import moxi_usage.mark as m; "
            "e = N(event='after-tool', harness='claude', session_id='s', agent_id=None, "
            f"env={env!r}, record_path='/nowhere'); "
            "assert m.on_tool(e) is None and m.floor(e) == m.NEVER; "
            "print(' '.join(sorted(set(sys.modules) - before)))")
    out = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True,
                         text=True, check=True).stdout.split()
    assert out == ["moxi_usage", "moxi_usage.mark"]
