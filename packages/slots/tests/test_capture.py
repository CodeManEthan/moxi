"""`capture` on fake tmux and WezTerm backends, and on a slot with no run pane: the run
pane's visible rows as plain text, through the same read as `read_screen`."""

from __future__ import annotations

import json

import pytest

from moxi_slots import answer, api, backend, tmux, worker, wezterm
from moxi_slots.answer import TmuxPane
from moxi_slots.model import Capture

pytestmark = pytest.mark.touches("packages/slots/src/moxi_slots/answer.py")

SCREEN = "  build ok\n\n❯ \n"


class OneBackend:
    """A backend whose only part is `open_pane`, handing out the pane class given."""

    def __init__(self, pane_class):
        self.pane_class = pane_class
        self.opened: list[tuple[int, str]] = []

    def open_pane(self, number, pane_id):
        self.opened.append((number, pane_id))
        return self.pane_class(number, pane_id)


@pytest.fixture
def slot_one(monkeypatch):
    """Slot 1 has run pane `%7` (`22` on WezTerm, set by the test)."""
    panes = {"id": "%7"}
    monkeypatch.setattr(answer, "_run_pane", lambda slot: (1, panes["id"]))
    return panes


def test_capture_on_tmux_reads_capture_pane_plain(slot_one, monkeypatch):
    calls = []

    def fake_attempt(*args, **kw):
        calls.append(args)
        return tmux.Result(args, 0, "%7\t0\t0\t80\n" + SCREEN, "")

    monkeypatch.setattr(tmux, "attempt", fake_attempt)
    with backend.use(OneBackend(TmuxPane)) as fake:
        got = api.capture(1)
    assert fake.opened == [(1, "%7")]
    assert len(calls) == 1
    assert calls[0][-4:] == ("capture-pane", "-p", "-t", "%7")
    assert "-e" not in calls[0]
    assert got == Capture(1, "%7", text=SCREEN, dead=False)
    assert got.rows == ("  build ok", "", "❯ ")
    assert got.to_json()["rows"] == ["  build ok", "", "❯ "]


def test_capture_on_tmux_keeps_a_dead_panes_last_screen(slot_one, monkeypatch):
    monkeypatch.setattr(tmux, "attempt", lambda *a, **kw: tmux.Result(
        a, 0, "%7\t1\t0\t80\nbye\n", ""))
    with backend.use(OneBackend(TmuxPane)):
        got = api.capture(1)
    assert got.text == "bye\n"
    assert got.dead is True


def test_capture_on_tmux_of_a_gone_pane_says_so(slot_one, monkeypatch):
    monkeypatch.setattr(tmux, "attempt", lambda *a, **kw: tmux.Result(
        a, 1, "", "can't find pane: %7"))
    with backend.use(OneBackend(TmuxPane)):
        got = api.capture(1)
    assert got.text is None
    assert got.rows == ()
    assert got.why == "the run pane is gone"


def test_capture_on_wezterm_reads_get_text_plain(slot_one, monkeypatch):
    slot_one["id"] = "22"
    calls = []
    panes_json = json.dumps([
        {"window_id": 1, "tab_id": 2, "pane_id": 22, "workspace": "moxi-slot-1",
         "tab_title": "a", "title": "claude", "size": {"cols": 100, "rows": 30}},
    ])

    def fake_cli(*args, timeout_s=5.0, stdin_data=None, check=True, **kw):
        calls.append(args)
        if args[0] == "list":
            return wezterm.CliResult(args, 0, panes_json, "")
        if args[0] == "get-text":
            return wezterm.CliResult(args, 0, SCREEN, "")
        raise AssertionError(f"capture made another call: {args}")

    monkeypatch.setattr(wezterm, "cli", fake_cli)
    monkeypatch.setattr(worker, "_run_child_alive", lambda number, pane_id: True)
    with backend.use(OneBackend(worker.WezTermPane)):
        got = api.capture(1)
    assert ("get-text", "--pane-id", "22") in calls
    assert not any("--escapes" in call for call in calls)
    assert got == Capture(1, "22", text=SCREEN, dead=False)


def test_capture_on_wezterm_of_a_pane_not_listed_says_so(slot_one, monkeypatch):
    slot_one["id"] = "22"
    monkeypatch.setattr(wezterm, "cli",
                        lambda *a, **kw: wezterm.CliResult(a, 0, "[]", ""))
    monkeypatch.setattr(worker, "_run_child_alive", lambda number, pane_id: True)
    with backend.use(OneBackend(worker.WezTermPane)):
        got = api.capture(1)
    assert got.text is None
    assert got.why == "the run pane is gone"


def test_capture_of_a_slot_with_no_run_pane_answers_plainly(monkeypatch):
    monkeypatch.setattr(answer, "_run_pane", lambda slot: (3, None))

    class NoOpen:
        def open_pane(self, number, pane_id):
            raise AssertionError("a pane was opened for a slot with none")

    with backend.use(NoOpen()):
        got = api.capture(3)
    assert got == Capture(3, None, why="slot 3 has no run pane")
    assert got.text is None
    assert got.to_json() == {"slot": 3, "pane_id": None, "text": None, "rows": [],
                             "dead": False, "why": "slot 3 has no run pane"}
