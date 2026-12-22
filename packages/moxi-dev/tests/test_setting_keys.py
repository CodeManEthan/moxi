"""`moxi_dev.setting_keys`: a guard that reads a setting it doesn't name fails."""

from __future__ import annotations

import os
import sys
import types
from dataclasses import dataclass, field

import pytest
from moxi import config
from moxi.paths import Layout

from moxi_dev.setting_keys import Sample, check_setting_keys

SCHEMA = config.Schema.parse("""
[watch.enabled]
type = "bool"
default = false
doc = "The switch."
read = "use"

[watch.limit]
type = "int"
default = 5
doc = "The limit."
read = "use"

[watch.word]
type = "string"
default = ""
doc = "A word."
read = "use"
env = "MOXI_PEER_WORD"

[rows]
type = "table"
items = "bool"
default = {}
doc = "Switches."
read = "use"
""")


@dataclass
class Guard:
    name: str = "watch"
    judge: str | None = "peer_judges:judge"
    switch: str | None = "watch.enabled"
    sessions: str | None = None


@dataclass
class Call:
    env: dict = field(default_factory=dict)
    size: int = 0


@dataclass
class Answer:
    reason: str | None = None
    line: str | None = None


def settings():
    return config.load("peer", SCHEMA)


def judge(call):
    if call.size > settings()["watch.limit"]:
        return Answer(reason="too large")
    return Answer(line="near") if call.size == 5 else None


@pytest.fixture(autouse=True)
def judges(monkeypatch):
    module = types.ModuleType("peer_judges")
    module.judge = judge
    monkeypatch.setitem(sys.modules, "peer_judges", module)
    return module


def check(keys, samples=(Sample("refuse", lambda env: Call(env, 9)),), *, guard=None, **more):
    guards = types.SimpleNamespace(GUARDS=(guard or Guard(),), SETTING_KEYS=keys)
    check_setting_keys("peer", guards, {"watch": samples}, schema=SCHEMA, **more)


NAMED = {"watch": ("watch.enabled", "watch.limit")}


def test_a_guard_that_names_what_it_reads_passes():
    check(NAMED, [Sample("refuse", lambda env: Call(env, 9)),
                  Sample("line", lambda env: Call(env, 5)),
                  Sample("pass", lambda env: Call(env, 1))])


@pytest.mark.parametrize("keys, why", [
    ({"watch": ("watch.enabled",)}, "it reads watch.limit"),
    ({"watch": ("watch.limit",)}, "it reads watch.enabled"),
    ({}, "SETTING_KEYS doesn't name it"),
    ({**NAMED, "other": ()}, "names other, which is no guard"),
    ({"watch": ["watch.enabled"]}, "not a tuple"),
    ({"watch": (*NAMED["watch"], "watch.gone")}, "watch.gone, which peer doesn't declare"),
    ({"watch": (*NAMED["watch"], "watch.word")}, "MOXI_PEER_WORD overrides"),
])
def test_it_fails_a_wrong_entry(keys, why):
    with pytest.raises(AssertionError, match=why):
        check(keys)


def test_it_fails_guards_with_no_setting_keys():
    guards = types.SimpleNamespace(GUARDS=(Guard(),))
    with pytest.raises(AssertionError, match="no SETTING_KEYS"):
        check_setting_keys("peer", guards, {}, schema=SCHEMA)


def test_a_key_left_out_needs_a_reason_and_a_reader():
    named = {"watch": ("watch.enabled",)}
    check(named, left_out={"watch": {"watch.limit": "a place on the user's machine"}})
    with pytest.raises(AssertionError, match="no reason"):
        check(named, left_out={"watch": {"watch.limit": " "}})
    with pytest.raises(AssertionError, match="no sample reads it any more"):
        check(NAMED, left_out={"watch": {"rows": "gone"}})
    with pytest.raises(AssertionError, match="named and left out"):
        check(NAMED, left_out={"watch": {"watch.limit": "both"}})


@pytest.mark.parametrize("read", [
    lambda: dict(settings().values),
    lambda: list(settings().values.items()),
    lambda: settings().source("watch.word"),
    lambda: config.load("peer", SCHEMA)["watch.word"],
])
def test_every_way_to_read_a_setting_counts(judges, read):
    def also_reads(call):
        read()
        return judge(call)

    judges.judge = also_reads
    with pytest.raises(AssertionError, match="it reads watch.word"):
        check(NAMED)


def test_the_name_alone_is_no_read(judges):
    def names_it(call):
        assert "watch.word" in settings()
        return judge(call)

    judges.judge = names_it
    check(NAMED)


def test_a_switch_tables_entry_is_read_by_its_own_name(judges):
    def reads_row(call):
        settings()["rows.backup"]
        return judge(call)

    judges.judge = reads_row
    with pytest.raises(AssertionError, match="it reads rows.backup"):
        check(NAMED)
    check({"watch": (*NAMED["watch"], "rows.backup")})


def test_the_sessions_function_and_what_runs_beside_the_judge_count(judges):
    judges.stamped = lambda env: settings()["watch.word"] == "x"
    with pytest.raises(AssertionError, match="it reads watch.word"):
        check(NAMED, guard=Guard(sessions="peer_judges:stamped"))
    with pytest.raises(AssertionError, match="it reads watch.word"):
        check(NAMED, also={"watch": [lambda call: settings()["watch.word"]]})


def test_a_sample_that_answers_something_else_fails(judges):
    with pytest.raises(AssertionError, match="should answer pass, and answered refuse"):
        check(NAMED, [Sample("pass", lambda env: Call(env, 9))])
    with pytest.raises(AssertionError, match="a judge and no sample"):
        check(NAMED, [])

    def broken(call):
        settings()["watch.limit"]
        raise OSError("no record")

    judges.judge = broken
    check(NAMED, [Sample("raise", lambda env: Call(env))])
    with pytest.raises(AssertionError, match="answered raise .OSError: no record"):
        check(NAMED)


def test_each_sample_has_a_new_home_and_the_process_gets_its_own_back():
    before = dict(os.environ)
    seen = []

    def make(env):
        path = Layout("peer").config_file()
        assert not path.exists() and dict(os.environ) == env
        path.parent.mkdir(parents=True)
        path.write_text("[watch]\nlimit = 1\n")
        seen.append(path)
        return Call(env, 2)

    check(NAMED, [Sample("refuse", make), Sample("refuse", make)])
    assert len(set(seen)) == 2 and dict(os.environ) == before
    assert config.Settings.__module__ == "moxi.config" and config.Settings.__init__ \
        is not None and config.Settings.__name__ == "Settings"
