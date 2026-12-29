"""turns' setting `start.left_out`: the names whose start text no session on the computer
gets, read with a launch's stamp by `start_text_off`."""

from __future__ import annotations

import json
import types

import pytest

import moxi_turns as turns
import start_targets
from conftest import write_config
from moxi.config import Schema
from moxi_turns import listeners

OFF_ENV = "MOXI_TURNS_START_TEXT_OFF"


class Package:
    def __init__(self, name):
        self.name = name

    def load(self):
        return types.SimpleNamespace(
            LISTENERS=[("start", f"start_targets:answer_{self.name}")])


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    start_targets.ANSWERS.clear()
    start_targets.CALLS.clear()
    monkeypatch.setattr(listeners, "_unreadable_configs", set())


@pytest.fixture
def env(tmp_path):
    """A session's environment whose turns config is the test's own."""
    return {"MOXI_TURNS_CONFIG_HOME": str(tmp_path / "cfg")}


def _left_out(tmp_path, names):
    write_config(tmp_path, f"[start]\nleft_out = {json.dumps(list(names))}\n")


def _start(env, order, names=("alpha", "beta", "gamma")):
    registry = listeners.load([Package(name) for name in names], order=order, limit=0)
    event = turns.SessionEvent(event="start", harness="claude", session_id="s-1",
                               env=dict(env), source="startup")
    return listeners.ask(registry, event, 5.0)


def test_the_setting_ships_empty_with_its_label_and_line():
    key = Schema.from_resource("moxi_turns", "settings.toml").keys["start.left_out"]
    assert key.default == [] and key.type == "list" and key.read == "use"
    assert key.label == "Packages that say nothing at a start"
    assert key.line == ("Names whose start text no agent on this computer gets, such as "
                        "machines.")


def test_with_no_config_the_setting_names_nothing(env):
    assert turns.start_text_off(env) == frozenset()
    assert turns.start_text_off({**env, OFF_ENV: '["comms"]'}) == {"comms"}


@pytest.mark.parametrize(("stamp", "setting", "both"), [
    (None, ["machines"], {"machines"}),
    ([], ["machines", "notes"], {"machines", "notes"}),
    (["comms"], ["machines"], {"comms", "machines"}),
    (["comms", "machines"], ["machines"], {"comms", "machines"}),
    (["comms"], [], {"comms"}),
    (None, ["launcher"], {"launcher"}),
])
def test_the_stamps_names_and_the_settings_come_together(env, tmp_path, stamp, setting, both):
    _left_out(tmp_path, setting)
    if stamp is not None:
        env[OFF_ENV] = json.dumps(stamp)
    assert turns.start_text_off(env) == both
    assert listeners.start_text_off(env) == both


def test_an_unreadable_stamp_still_leaves_the_settings_names(env, tmp_path):
    _left_out(tmp_path, ["machines"])
    assert turns.start_text_off({**env, OFF_ENV: "not json"}) == {"machines"}


def test_the_setting_is_read_at_each_ask(env, tmp_path):
    assert turns.start_text_off(env) == frozenset()
    _left_out(tmp_path, ["notes"])
    assert turns.start_text_off(env) == {"notes"}
    _left_out(tmp_path, [])
    assert turns.start_text_off(env) == frozenset()


def test_a_config_that_does_not_read_names_nothing_and_is_logged_once(env, tmp_path, caplog):
    write_config(tmp_path, "[start]\nleft_out = 3\n")
    for _ in range(3):
        assert turns.start_text_off({**env, OFF_ENV: '["comms"]'}) == {"comms"}
    assert caplog.text.count("start.left_out names nothing") == 1


@pytest.mark.parametrize("order", [("alpha", "beta", "gamma"), ("gamma",), ()],
                         ids=["listed", "partly", "unlisted"])
def test_a_name_in_the_setting_takes_the_text_and_the_package_is_still_asked(
        env, tmp_path, order):
    start_targets.ANSWERS.update(alpha="A", beta="B", gamma="G")
    _left_out(tmp_path, ["beta"])
    text = _start(env, order)
    assert sorted(text.split("\n\n")) == ["A", "G"]
    assert sorted(start_targets.CALLS) == ["alpha", "beta", "gamma"]


def test_a_launch_cannot_bring_back_a_name_the_setting_leaves_out(env, tmp_path):
    start_targets.ANSWERS.update(alpha="A", beta="B", gamma="G")
    _left_out(tmp_path, ["alpha"])
    assert _start({**env, OFF_ENV: "[]"}, ("alpha", "beta")) == "B\n\nG"
    assert _start({**env, OFF_ENV: '["gamma"]'}, ("alpha", "beta")) == "B"


def test_launcher_in_the_setting_silences_the_launchers_entry(env, tmp_path):
    start_targets.ANSWERS.update(alpha=[turns.KeptText("kept by the launcher"), "who you are"],
                                 beta="B")
    registry = listeners.load(
        [types.SimpleNamespace(name="launcher", load=lambda: types.SimpleNamespace(
            LISTENERS=[("start", "start_targets:answer_alpha")])), Package("beta")],
        order=("launcher", "beta"), limit=0)

    def start():
        event = turns.SessionEvent(event="start", harness="claude", session_id="s-1",
                                   env=dict(env), source="startup")
        return listeners.ask(registry, event, 5.0)

    assert start() == "kept by the launcher\n\nwho you are\n\nB"
    _left_out(tmp_path, ["launcher"])
    assert start() == "B"
    assert "alpha" in start_targets.CALLS
