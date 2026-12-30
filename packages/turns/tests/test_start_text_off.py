"""A launch's list of start-list entries whose text its session goes without."""

from __future__ import annotations

import json
import os
import types

import pytest

from moxi_dev.testing import console_script
import listener_targets
import moxi_turns as turns
from moxi_turns import listeners, module

OFF_ENV = "MOXI_TURNS_START_TEXT_OFF"
SOURCES = ("startup", "resume", "clear", "compact")


class Entry:
    def __init__(self, name, *targets):
        self.name = name
        self._targets = targets

    def load(self):
        return types.SimpleNamespace(LISTENERS=[("start", t) for t in self._targets])


def registry(*entries, order, limit=0):
    return listeners.load(entries, order=order, limit=limit)


def event(source="startup", *, off=None, stamp=None):
    env = {"HOME": "/h", "MOXI_HOME": os.path.join(os.environ["HOME"], "moxi")}
    if off is not None:
        stamp = json.dumps(off)
    if stamp is not None:
        env[OFF_ENV] = stamp
    return turns.SessionEvent(event="ready", harness="fake", session_id="s-1", env=env,
                              source=source)


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    listener_targets.CALLS.clear()
    monkeypatch.setattr(listeners, "_unreadable_stamps", set())


def test_the_stamp_and_its_reader_are_offered_at_interface_15(tmp_path):
    from moxi import modules

    assert turns.START_TEXT_OFF_ENV == OFF_ENV
    assert OFF_ENV in module.INTERNAL_ENV and OFF_ENV in module.SESSION_ENV
    modules.reset()
    found = modules.load("turns", interface=15)
    assert found.state == modules.PRESENT, found.reason
    env = {"MOXI_HOME": str(tmp_path / "moxi"), OFF_ENV: '["comms", "memory"]'}
    assert found.api.start_text_off(env) == {"comms", "memory"}
    assert OFF_ENV in found.session_env


@pytest.mark.parametrize("source", SOURCES)
def test_an_entry_that_is_off_is_asked_and_adds_no_text(source):
    reg = registry(Entry("comms", "listener_targets:comms"),
                   Entry("cache", "listener_targets:cache"), order=("comms", "cache"))
    assert listeners.ask(reg, event(source), 2.0) == "comms at start\n\ncache context"
    listener_targets.CALLS.clear()
    assert listeners.ask(reg, event(source, off=["comms"]), 2.0) == "cache context"
    assert sorted(c[0] for c in listener_targets.CALLS) == ["cache", "comms"]
    assert listeners.ask(reg, event(source, off=["comms", "cache"]), 2.0) is None


def test_kept_text_and_a_file_that_are_off_are_dropped_too(tmp_path, monkeypatch):
    brief = tmp_path / "brief.md"
    brief.write_text("the brief", encoding="utf-8")
    monkeypatch.setattr(listener_targets, "kept",
                        lambda event: [turns.KeptText("kept"), "plain"], raising=False)
    reg = registry(Entry("alpha", "listener_targets:kept"),
                   Entry("cache", "listener_targets:cache"),
                   order=("alpha", str(brief), "cache"))
    assert listeners.ask(reg, event(), 2.0) == "kept\n\nplain\n\nthe brief\n\ncache context"
    assert listeners.ask(reg, event(off=["alpha", str(brief)]), 2.0) == "cache context"


def test_the_entries_that_are_left_share_the_whole_room(monkeypatch):
    monkeypatch.setattr(listener_targets, "BIG", "x" * 400)
    reg = registry(Entry("alpha", "listener_targets:big"),
                   Entry("zeta", "listener_targets:big"), order=("alpha", "zeta"), limit=400)
    both = listeners.ask(reg, event(), 2.0)
    assert "[turns: alpha cut at" in both and "[turns: zeta cut at" in both
    assert listeners.ask(reg, event(off=["alpha"]), 2.0) == "x" * 400


def test_a_program_that_is_off_runs_and_is_named_as_the_list_writes_it(tmp_path):
    marker = tmp_path / "ran"
    program = console_script(tmp_path, "prog", (
        f"with open({str(marker)!r}, 'a') as fh:\n    fh.write('x')\nprint('from prog')\n"))
    entry = f"run:{program}"
    reg = registry(Entry("comms", "listener_targets:comms"), order=("comms", entry))
    assert listeners.ask(reg, event(off=[entry]), 10.0) == "comms at start"
    assert marker.read_text() == "x"
    # The path without `run:` is another name, so the text stays.
    assert "from prog" in listeners.ask(reg, event(off=[str(program)]), 10.0)


@pytest.mark.parametrize("stamp", [None, "", "  ", "[]", '["notes"]'])
def test_no_stamp_or_one_naming_nothing_listed_leaves_the_start_as_it_is(stamp, caplog):
    reg = registry(Entry("comms", "listener_targets:comms"),
                   Entry("cache", "listener_targets:cache"), order=("comms", "cache"))
    assert listeners.ask(reg, event(stamp=stamp), 2.0) == "comms at start\n\ncache context"
    assert OFF_ENV not in caplog.text


@pytest.mark.parametrize("stamp", ["comms", '"comms"', '{"comms": 1}', '["comms", 3]',
                                   "[" * 100_000], ids=["word", "text", "table", "mixed", "deep"])
def test_an_unreadable_stamp_leaves_every_text_and_is_logged_once(stamp, caplog):
    reg = registry(Entry("comms", "listener_targets:comms"), order=("comms",))
    for _ in range(3):
        assert listeners.ask(reg, event(stamp=stamp), 2.0) == "comms at start"
    assert caplog.text.count(f"{OFF_ENV} is not a JSON list of names") == 1


def test_an_endpoint_reads_the_stamp_of_its_session_at_every_start(make_endpoint):
    reg = registry(Entry("comms", "listener_targets:comms"),
                   Entry("cache", "listener_targets:cache"), order=("comms", "cache"))
    ep, _ = make_endpoint(registry=reg, env=dict(os.environ, **{OFF_ENV: '["comms"]'}))
    assert [ep.ready(source, "s-1") for source in SOURCES] == ["cache context"] * 4
    assert [c[3] for c in listener_targets.CALLS if c[0] == "comms"] == list(SOURCES)


# -- the start plan ------------------------------------------------------------------------

@pytest.fixture
def listed(monkeypatch, turns_env):
    """Three modules with a start row, the last one not on the computer's start list."""
    from conftest import write_config
    from moxi import modules

    held = [Entry("comms", "listener_targets:comms"), Entry("memory", "listener_targets:cache"),
            Entry("notes", "listener_targets:cache")]
    monkeypatch.setattr(modules, "extensions", lambda group: held)
    monkeypatch.setattr(modules, "present", lambda name: name in {e.name for e in held})
    write_config(turns_env, '[start]\norder = ["comms", "memory", "gone"]\nlimit_chars = 1000\n')


def test_the_plan_skips_the_entries_its_caller_names_and_shares_their_room(listed):
    got = turns.start_plan("claude", off=["comms", "gone", "notes", "never"])
    assert got.entries == (turns.StartEntry("memory", "listener", 1000),)
    assert got.skipped == (("gone", "not installed"), ("comms", "off for this launch"),
                           ("notes", "registers a start row but is not on start.order"))
    # A kept length given for an entry that is off takes no room either.
    assert turns.start_plan("claude", off=["comms"], kept_chars={"comms": 400}).entries \
        == got.entries
    assert turns.start_plan("claude", off=["comms", "memory"]).entries == ()
    assert listener_targets.CALLS == []


def test_the_plan_never_reads_the_stamp_of_the_session_it_is_asked_in(listed, monkeypatch):
    plain = turns.start_plan("claude")
    assert [e.name for e in plain.entries] == ["comms", "memory"]
    monkeypatch.setenv(OFF_ENV, '["comms", "memory"]')
    assert turns.start_plan("claude") == plain
    assert turns.start_plan("claude", dict(os.environ)) == plain
