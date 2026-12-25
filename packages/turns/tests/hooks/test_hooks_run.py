"""`guard`, `emit`, `run` — the order, the shapes and the refusals.

The laws these serve have their named gauges in `test_hooks_law.py`. What is here is the
behaviour around them: the order inside `run`, the output shapes, the refusal path, and
the six `where` tokens reaching `on_error` from the six places they name.
"""

from __future__ import annotations

import io
import json
import signal
import sys

import pytest

from hooks_support import Collector, Recorder, wall_left
from moxi_turns.hooks.run import emit, guard, run
from moxi_turns.hooks.wire import envelope

EVENT = json.dumps({"cwd": "/w", "session_id": "s-1"})


# --- guard --------------------------------------------------------------------------

def test_guard_returns_the_bodys_value_when_nothing_goes_wrong():
    assert guard(lambda a, b: a + b, 2, 3) == 5


def test_guard_passes_its_positional_arguments_through():
    assert guard("-".join, ["a", "b"]) == "a-b"


def test_guard_returns_the_default_and_reports_where_it_was_told():
    seen = Collector()

    def boom():
        raise KeyError("k")

    assert guard(boom, on_error=seen, default="fallback", where="render") == "fallback"
    assert seen.wheres == ["render"]
    assert isinstance(seen.calls[0][0], KeyError)


def test_guard_defaults_its_where_to_body():
    seen = Collector()
    guard(lambda: 1 / 0, on_error=seen)
    assert seen.wheres == ["body"]


def test_guard_selects_no_exit_code():
    """`guard` is the separable never-raise primitive. A command composes it and keeps
    its own `main`, its own flags and every exit code it ships."""
    seen = Collector()

    def exits():
        raise SystemExit(1)

    assert guard(exits, on_error=seen, default="still here") == "still here"
    assert seen.wheres == ["body"]


def test_guard_absorbs_a_failure_with_no_on_error_at_all():
    assert guard(lambda: 1 / 0) is None


# --- emit ---------------------------------------------------------------------------

def test_emit_is_one_write_and_one_flush():
    out = Recorder()
    emit("the line", out)
    assert out.writes == ["the line\n"]
    assert out.flushes == 1


def test_emit_flushes_after_it_writes_and_before_anything_else():
    order = []

    class Ordered(Recorder):
        def write(self, chunk):
            order.append("write")
            return super().write(chunk)

        def flush(self):
            order.append("flush")
            return super().flush()

    emit("x", Ordered())
    assert order == ["write", "flush"]


def test_emit_writes_to_stdout_when_no_stream_is_given(capsys):
    emit("to the real stdout")
    assert capsys.readouterr().out == "to the real stdout\n"


# --- run: the output shapes ---------------------------------------------------------

def test_a_body_that_returns_text_gets_the_envelope():
    out = Recorder()
    assert run("SessionStart", lambda d: d["cwd"], stream=io.StringIO(EVENT),
               out=out) == 0
    assert json.loads(out.text)["hookSpecificOutput"] == {
        "hookEventName": "SessionStart",
        "additionalContext": "/w",
    }


def test_a_body_that_returns_none_is_silence_with_no_flag():
    """Silence is expressed by the body's return value rather than by an argument."""
    out = Recorder()
    assert run("PreCompact", lambda d: None, stream=io.StringIO(EVENT), out=out) == 0
    assert out.writes == []


def test_which_shape_an_event_uses_is_an_argument_and_not_a_branch():
    def bare(event, text):
        return text

    for render, expected in ((envelope, "{"), (bare, "t")):
        out = Recorder()
        run("Whatever", lambda d: "text", render=render, stream=io.StringIO(EVENT),
            out=out)
        assert out.text.startswith(expected)


# --- run: the order ------------------------------------------------------------------

def test_the_order_is_compose_render_emit_once_then_on_emitted():
    """The order, gauged as a sequence rather than trusted as prose."""
    order = []

    class Watched(Recorder):
        def write(self, chunk):
            order.append("emit")
            return super().write(chunk)

        def flush(self):
            order.append("flush")
            return super().flush()

    def body(data):
        order.append("body")
        return "x"

    def render(event, text):
        order.append("render")
        return envelope(event, text)

    def on_emitted(text):
        order.append("on_emitted")

    out = Watched()
    assert run("SessionStart", body, stream=io.StringIO(EVENT), out=out,
               render=render, on_emitted=on_emitted) == 0
    assert order == ["body", "render", "emit", "flush", "on_emitted"]


def test_on_emitted_runs_after_the_flush():
    """An ordering with a reason, not a style: a logger stuck behind a locked database
    must not hold the payload in a buffer while the session waits."""
    flushed = []
    seen = []

    class Watched(Recorder):
        def flush(self):
            flushed.append(True)
            return super().flush()

    run("SessionStart", lambda d: "x", stream=io.StringIO(EVENT), out=Watched(),
        on_emitted=lambda text: seen.append(bool(flushed)))
    assert seen == [True]


def test_on_emitted_is_called_on_the_silent_path_too():
    """A caller that logs its injections logs its no-ops as well."""
    seen = []
    out = Recorder()
    run("SessionStart", lambda d: None, stream=io.StringIO(EVENT), out=out,
        on_emitted=lambda text: seen.append(text))
    assert seen == [None]
    assert out.writes == []


def test_on_emitted_is_handed_the_text_that_was_emitted():
    seen = []
    run("SessionStart", lambda d: "the text", stream=io.StringIO(EVENT), out=Recorder(),
        on_emitted=seen.append)
    assert seen == ["the text"]


def test_a_broken_on_emitted_is_reported_and_costs_nothing():
    out = Recorder()
    seen = Collector()

    def on_emitted(text):
        raise RuntimeError("the log is down")

    assert run("SessionStart", lambda d: "x", stream=io.StringIO(EVENT), out=out,
               on_emitted=on_emitted, on_error=seen) == 0
    assert out.text.endswith("\n")
    assert seen.wheres == ["emitted"]


def test_a_body_that_raises_is_not_reported_as_an_emission():
    """One failure is logged once: `on_error` gets the exception and `on_emitted` is not
    called, so a consumer that logs both channels does not log a failure twice."""
    seen = Collector()
    emitted = []

    def body(data):
        raise ValueError("no")

    assert run("SessionStart", body, stream=io.StringIO(EVENT), out=Recorder(),
               on_error=seen, on_emitted=emitted.append) == 0
    assert seen.wheres == ["body"]
    assert emitted == []


# --- run: the refusal path and the caller errors -------------------------------------

def test_a_body_that_refuses_prints_nothing_and_still_returns_zero():
    """A caller with a hard backstop on its payload raises, and nothing is printed."""
    out = Recorder()
    seen = Collector()

    def body(data):
        raise AssertionError("this payload must not be printed")

    assert run("SessionStart", body, stream=io.StringIO(EVENT), out=out,
               on_error=seen) == 0
    assert out.writes == []
    assert seen.wheres == ["body"]


def test_a_non_string_payload_reports_render():
    """The mistake is the payload, so it reports from the render and not from the write."""
    out = Recorder()
    seen = Collector()
    assert run("SessionEnd", lambda d: 17, stream=io.StringIO(EVENT), out=out,
               on_error=seen) == 0
    assert out.writes == []
    assert seen.wheres == ["render"]
    assert isinstance(seen.calls[0][0], TypeError)


# --- run: the body sees the event dict -----------------------------------------------

def test_the_body_is_handed_the_dict_the_stream_carried():
    seen = []
    run("SessionStart", lambda d: seen.append(d) or None, stream=io.StringIO(EVENT),
        out=Recorder())
    assert seen == [{"cwd": "/w", "session_id": "s-1"}]


def test_the_body_is_handed_an_empty_dict_when_the_stream_is_garbage():
    """Degrade to `{}` and carry on; what the consumer does with an
    empty dict is the consumer's policy."""
    seen = []
    errors = Collector()
    run("SessionStart", lambda d: seen.append(d) or None,
        stream=io.StringIO("}{ not json"), out=Recorder(), on_error=errors)
    assert seen == [{}]
    assert errors.wheres == ["read"]


@pytest.mark.skipif(sys.platform == "win32", reason="Windows: no SIGALRM, so the hook kit arms no wall there")
def test_the_body_runs_under_runs_own_wall_which_comes_down_after():
    seen = []
    run("SessionStart", lambda d: seen.append(wall_left()) or None,
        stream=io.StringIO(EVENT), out=Recorder(), seconds=3.0)
    assert len(seen) == 1
    assert 0.0 < seen[0] <= 3.0
    assert wall_left() is None


def test_run_is_not_a_dispatcher():
    """One event name, one callable, no table. A caller's handler table and its
    dispatch stay in the caller, because only the caller knows what its verbs mean."""
    calls = []
    run("AnEventNobodyRegistered", lambda d: calls.append(1) or "x",
        stream=io.StringIO(EVENT), out=Recorder())
    assert calls == [1]


@pytest.mark.parametrize("where,kwargs", [
    ("read", dict(stream=io.StringIO("nonsense"), body=lambda d: None)),
    ("body", dict(stream=io.StringIO("{}"), body=lambda d: 1 / 0)),
    ("render", dict(stream=io.StringIO("{}"), body=lambda d: object())),
    ("emitted", dict(stream=io.StringIO("{}"), body=lambda d: "x")),
])
def test_each_where_token_arrives_from_the_place_it_names(where, kwargs):
    seen = Collector()
    body = kwargs.pop("body")
    extra = {}
    if where == "emitted":
        def boom(text):
            raise RuntimeError("x")
        extra["on_emitted"] = boom
    assert run("SessionStart", body, out=Recorder(), on_error=seen, **kwargs,
               **extra) == 0
    assert seen.wheres == [where]


# -- the hooks kit with no SIGALRM -----------------------------------------------------

def test_run_arms_no_wall_and_reports_nothing_without_sigalrm(monkeypatch):
    monkeypatch.delattr(signal, "SIGALRM", raising=False)
    out = Recorder()
    seen = Collector()
    assert run("SessionStart", lambda d: "x", stream=io.StringIO("{}"),
                       out=out, seconds=2.0, on_error=seen) == 0
    assert seen.wheres == []
    assert json.loads(out.text)["hookSpecificOutput"]["additionalContext"] == "x"


def test_run_still_refuses_a_non_positive_bound_without_sigalrm(monkeypatch):
    monkeypatch.delattr(signal, "SIGALRM", raising=False)
    seen = Collector()
    run("SessionStart", lambda d: "x", stream=io.StringIO("{}"), out=Recorder(),
                seconds=0, on_error=seen)
    assert seen.wheres == ["deadline"]
