"""The start line: one line for a launch switched on for the tracker, nothing for every
other session, and the row turns asks."""

from __future__ import annotations

import importlib
import types

import pytest

from moxi import modules
from moxi_tracker import cli, listeners, start

moxi_turns = modules.load("turns").api
turns_listeners = importlib.import_module("moxi_turns.listeners")


def event(env):
    return moxi_turns.SessionEvent("start", "claude", "me", env=env)


@pytest.mark.parametrize("env", [
    {"MOXI_TRACKER_ACCESS": "on"},
    {"MOXI_TRACKER_ACCESS": "true", "MOXI_LAUNCHER_REQUEST": "launch",
     "MOXI_STARTED_BY": "launcher"},
])
def test_a_switched_on_launch_gets_the_one_line(env):
    assert start.answer(event(env)) == start.LINE
    assert "moxi tracker now" in start.LINE and "\n" not in start.LINE
    for word in ("asleep", "driving", "age", "rather than assume"):
        assert word in start.LINE


@pytest.mark.parametrize("env", [
    {},
    {"MOXI_TRACKER_ACCESS": "off"},
    {"MOXI_TRACKER_ACCESS": "false"},
    {"MOXI_TRACKER_ACCESS": ""},
    {"MOXI_LAUNCHER_REQUEST": "launch", "MOXI_STARTED_BY": "launcher"},
    {"MOXI_LAUNCHER_QUEUE_RUN": "job", "MOXI_TRACKER_ACCESS": "on"},
])
def test_every_other_session_gets_nothing(env):
    assert start.answer(event(env)) is None


def test_the_endpoints_own_env_is_not_the_sessions(monkeypatch):
    monkeypatch.setenv("MOXI_TRACKER_ACCESS", "on")
    assert start.answer(event({})) is None
    assert start.answer(object()) is None


def test_the_line_holds_no_place_or_state():
    on = {"MOXI_TRACKER_ACCESS": "on"}
    before = start.start_line(on)
    assert cli.main(["add", "--place", "station", "--driving", "yes", "--asleep", "no"]) == 0
    assert start.start_line(on) == before == start.LINE
    assert "station" not in start.LINE


def test_the_row_is_registered_with_turns_and_answers_a_start():
    assert listeners.LISTENERS == ((("start",), "moxi_tracker.start:answer"),)
    # Only the tracker's registration, found as turns finds it: a start tells every other
    # module's `ready` rows on threads nobody joins.
    ours = [ep for ep in modules.extensions(turns_listeners.GROUP) if ep.name == "tracker"]
    registry = turns_listeners.load(ours, order=("tracker",), limit=0)
    assert [ls.module for ls in registry.listeners] == ["tracker"]
    assert turns_listeners.ask(registry, event({"MOXI_TRACKER_ACCESS": "on"}),
                               10.0) == start.LINE
    assert not turns_listeners.ask(registry, event({}), 10.0)


def request(env):
    return moxi_turns.PreviewRequest("claude", ".", env=env)


def test_the_preview_gives_the_line_answer_gives():
    on = {"MOXI_TRACKER_ACCESS": "on"}
    [part] = start.preview(request(on))
    assert isinstance(part, moxi_turns.StartPart)
    assert part.text == start.answer(event(on)) == start.LINE
    assert (part.kind, part.route, part.kept) == ("text", "start-list", False)
    assert part.if_off == start.IF_OFF


@pytest.mark.parametrize("env", [
    {}, {"MOXI_TRACKER_ACCESS": "off"},
    {"MOXI_LAUNCHER_QUEUE_RUN": "job", "MOXI_TRACKER_ACCESS": "on"},
])
def test_a_session_with_no_line_has_no_preview(env):
    assert start.preview(request(env)) is None


def test_without_turns_at_its_interface_the_preview_gives_none(monkeypatch):
    real = modules.load
    monkeypatch.setattr(modules, "load", lambda name, **kw: (
        types.SimpleNamespace(ok=False) if name == "turns" else real(name, **kw)))
    assert start.preview(request({"MOXI_TRACKER_ACCESS": "on"})) is None


def test_the_preview_is_registered_for_turns_start_count():
    [entry] = modules.extensions("moxi.turns.start_previews", module="tracker")
    assert entry.target == "moxi_tracker.start:preview"
