"""Fleet supplies the whole list and turns takes out summaries for lines it places."""

from __future__ import annotations

import json
import os
from importlib import import_module
from types import SimpleNamespace

import moxi_turns as turns
import pytest
from moxi import catalogue, modules
from moxi.modules import Entry, Found

from moxi_fleet import api, belt, start

INSTEAD = "Packages with a line of their own aren't repeated; moxi modules lists all.\n"
OWN_LINE = "Reach for this package when you need to inspect a running task."
SUMMARIES = {
    "alpha": "Tracks running tasks and gives a detailed explanation of each task's state and outcome.",
    "beta": "Shows the configuration available to the session.",
    "gamma": "Lists workspace files.",
}
ROWS = {name: f"- {name}: {summary}" for name, summary in SUMMARIES.items()}


@pytest.fixture
def inventory(monkeypatch):
    """A constant line, a row that can be silent, and a package without a line."""
    announced = {"alpha": OWN_LINE, "beta": "row"}
    entries = [Entry(name=name, distribution=f"moxi-{name}", version="1", target="x")
               for name in SUMMARIES]
    monkeypatch.setattr(modules, "installed", lambda: entries)
    monkeypatch.setattr(modules, "announced", lambda name: Found(
        name=name, state="present", summary=SUMMARIES[name], start_line=announced.get(name, "")))
    return announced


def lead_event(*off):
    env = {**os.environ, api.LEAD_ENV: "1"}
    env.pop(turns.START_TEXT_OFF_ENV, None)
    if off:
        env[turns.START_TEXT_OFF_ENV] = json.dumps(off)
    return turns.SessionEvent("start", "claude", "s1", env=env, source="startup")


@pytest.mark.parametrize("missing", [(), ("delta",)], ids=["no-footer", "footer"])
def test_the_row_gives_exact_parts_of_the_whole_text(inventory, monkeypatch, missing):
    listed = catalogue.Catalogue(1, tuple(catalogue.Entry(name, f"moxi-{name}", "")
                                         for name in missing), "shipped")
    monkeypatch.setattr(catalogue, "load", lambda env=None: listed)
    event = lead_event()
    answer = start.answer(event)
    assert isinstance(answer, turns.PartedText)
    assert answer.text == api.text(event.env)
    assert answer.parts == {
        "alpha": ROWS["alpha"] + "\n",
        "beta": ROWS["beta"] + "\n",
        "gamma": ROWS["gamma"] + ("\n" if missing else ""),
    }
    assert all(piece in answer.text for piece in answer.parts.values())
    assert answer.instead == INSTEAD and INSTEAD.strip() not in answer.text


@pytest.mark.parametrize("interfaces", [(), (15, 16, 20)], ids=["absent", "older"])
def test_the_row_gives_the_whole_plain_text_without_interface_21(inventory, monkeypatch,
                                                             interfaces):
    real_load = modules.load

    def load(name, *, interface=None):
        if name != "turns":
            return real_load(name, interface=interface)
        if interface in interfaces:
            return SimpleNamespace(ok=True, api=SimpleNamespace(start_text_off=lambda env: ()))
        return SimpleNamespace(ok=False, api=None)

    monkeypatch.setattr(modules, "load", load)
    event = lead_event()
    answer = start.answer(event)
    assert isinstance(answer, str)
    assert answer == api.text(event.env)
    assert all(row in answer for row in ROWS.values())
    assert INSTEAD.strip() not in answer


@pytest.mark.parametrize("off", [(), ("alpha",)], ids=["fresh", "stamped"])
def test_embedded_instructions_keep_every_summary_with_any_off_stamp(inventory, off):
    event = lead_event(*off)
    instructions = api.instructions(event.env)
    _, heading, tools = instructions.partition("Moxi here as of this launch")
    assert heading and tools.splitlines()[1:4] == list(ROWS.values())
    assert INSTEAD.strip() not in instructions


def silent_row(_event):
    return None


@pytest.mark.parametrize("placement", ["placed", "off", "no-room"])
def test_turns_takes_out_only_the_summary_of_a_line_it_places(inventory, monkeypatch, placement):
    # Drive turns' start dispatcher in this test without launching a harness.
    listeners = import_module("moxi_turns.listeners")
    start_sizes = import_module("moxi_turns.start_sizes")
    entries = [modules.extensions(listeners.GROUP, module="fleet")[0],
               SimpleNamespace(name="beta", load=lambda: SimpleNamespace(
                   LISTENERS=[("start", f"{__name__}:silent_row")]))]
    event = lead_event("alpha") if placement == "off" else lead_event()
    limit = len(api.text(event.env)) if placement == "no-room" else 0
    registry = listeners.load(entries, order=("fleet",), limit=limit, lines=inventory)
    monkeypatch.setattr(start_sizes, "record_later", lambda *args: None)

    answer = listeners.ask(registry, event, 10.0)

    block_line = f"- alpha: {OWN_LINE}"
    assert answer is not None
    assert ROWS["beta"] in answer and ROWS["gamma"] in answer
    if placement == "placed":
        assert ROWS["alpha"] not in answer and block_line in answer
        assert answer.count(INSTEAD) == 1
        assert f"{belt.HEADER}\n{INSTEAD}{ROWS['beta']}" in answer
    else:
        assert ROWS["alpha"] in answer
        assert block_line not in answer and INSTEAD.strip() not in answer
