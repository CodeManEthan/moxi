"""A child's `parent_refuse`: the preset check of its entries, the stamp on the parent's
launch only, and a fork of a stamped parent, whose own recall call runs."""

from __future__ import annotations

import json

import pytest
from moxi import modules
from moxi.harnesses import display_name

from moxi_launcher import api, catalog, children, parent_refuse
from moxi_launcher.compose import Context, claude, common

turns = pytest.importorskip("moxi_turns")

SID = "5f0c3a1e-7f43-4c8e-9e0a-1d2b3c4d5e6f"
RECALL = ["command:moxi memory search", "command:moxi sessions read",
          "tool:mcp__memory__search"]


@pytest.fixture(autouse=True)
def real_turns(monkeypatch):
    """turns' real guard, whatever this machine has installed."""
    monkeypatch.setattr(parent_refuse, "_api", lambda: turns)


def every(_name: str) -> bool:
    return True


def child(name="recall", **values):
    return children.check_child(
        name, {"target": ["slot"], "lifetime": "until-report", **values}, "claude",
        available=every, conditions=every)


def compose(**values):
    ctx = Context(request_id="r1", session_id=SID, actor="ann", runs_dir="/state/runs",
                  moxi="moxi", modules=frozenset({"turns"}))
    return claude.compose({"harness": "claude", "cwd": "/work", **values}, ctx)


def judged(env, command):
    guards = pytest.importorskip("moxi_turns.guards")
    tool_list = pytest.importorskip("moxi_turns.tool_list")
    answer = tool_list.judge(guards.ToolCall(
        harness="claude", session_id="s1", agent_id=None, tool="Bash",
        input={"command": command}, cwd=None, env=env))
    return None if answer is None else answer.reason


# -- the preset check ----------------------------------------------------------------------

def test_the_key_defaults_to_no_refusals_and_takes_both_forms():
    assert children.KEYS[parent_refuse.KEY].default == []
    assert child().settings[parent_refuse.KEY] == []
    assert child(parent_refuse=RECALL).settings[parent_refuse.KEY] == RECALL


@pytest.mark.parametrize("entry", ["search", "read", "command:", "tool:", "tool:a b", 3])
def test_an_entry_outside_the_form_is_refused_child_key(entry):
    with pytest.raises(children.ChildRefused) as caught:
        child(parent_refuse=["command:moxi memory search", entry])
    assert caught.value.code == "child-key"
    assert caught.value.problem.startswith(parent_refuse.KEY)


def test_refusals_need_turns_guard(monkeypatch):
    monkeypatch.setattr(parent_refuse, "_api", lambda: None)
    with pytest.raises(children.ChildRefused) as caught:
        child(parent_refuse=RECALL)
    assert caught.value.code == "child-needs"
    assert caught.value.problem == \
        f"{parent_refuse.KEY}: turns' parent-refusal guard is not installed"
    monkeypatch.undo()
    with pytest.raises(children.ChildRefused) as caught:
        children.check_child("recall", {"target": ["slot"], "lifetime": "until-report",
                                        parent_refuse.KEY: RECALL}, "claude",
                             available=lambda name: name != "turns", conditions=every)
    assert caught.value.code == "child-needs" and "parent refusals" in caught.value.problem


#: The harnesses whose parent calls turns' tool-list guard judges and turns reaches:
#: one whose traits say turns reaches no session is refused `not-yet` first, whatever
#: its guard column. Every other harness, a new one included, is refused `not-yet`
#: until its guard column is live.
JUDGED = frozenset({"claude", "pi"})


def refusals_on(harness, entries):
    got = children.check_child_problems(
        "recall", {"target": ["slot"], "lifetime": "until-report",
                   parent_refuse.KEY: entries}, harness,
        available=every, conditions=every)
    return [problem for problem in got if parent_refuse.KEY in problem.problem]


@pytest.mark.parametrize("entries", [[], RECALL], ids=["none", "refusals"])
@pytest.mark.parametrize("harness", catalog.HARNESSES)
def test_parent_refusals_are_refused_on_every_harness_the_guard_does_not_judge(
        harness, entries):
    assert (parent_refuse.unreachable(harness) is None) == (harness in JUDGED)
    got = refusals_on(harness, entries)
    if not entries or harness in JUDGED:
        assert got == []
    else:
        assert [problem.code for problem in got] == [parent_refuse.NOT_YET]
        assert display_name(harness) in got[0].problem


def test_a_plain_harness_is_unjudged_by_its_catalog():
    plain = [name for name in catalog.HARNESSES if catalog.plain(name)]
    assert plain
    for harness in plain:
        assert parent_refuse.unreachable(harness) == \
            f"turns does not reach {display_name(harness)} sessions"


def test_a_harness_without_a_live_guard_column_is_refused(monkeypatch):
    class NoColumns:
        REFUSE_ENV = turns.REFUSE_ENV
        refuse_entry_problem = staticmethod(turns.refuse_entry_problem)
        refuse_stamp = staticmethod(turns.refuse_stamp)

        @staticmethod
        def tool_map(_harness, *, env=None):
            return None

    monkeypatch.setattr(parent_refuse, "_api", lambda: NoColumns)
    got = refusals_on("claude", RECALL)
    assert [problem.code for problem in got] == [parent_refuse.NOT_YET]
    assert "tool-list guard does not judge Claude Code calls" in got[0].problem


def test_a_harness_launched_without_turns_is_refused(monkeypatch):
    monkeypatch.setattr(catalog, "linked", lambda _harness: ("comms",))
    got = refusals_on("claude", RECALL)
    assert [problem.code for problem in got] == [parent_refuse.NOT_YET]
    assert "runs without turns" in got[0].problem


# -- the stamp -----------------------------------------------------------------------------

def test_the_parents_launch_stamps_each_childs_refusals():
    kids = [child(parent_refuse=RECALL).as_json(),
            child("plain").as_json()]
    got = compose(children=kids)
    stamp = got.env[turns.REFUSE_ENV]
    assert json.loads(stamp) == {"children": [{"name": "recall", "list": RECALL}]}
    assert judged({turns.REFUSE_ENV: stamp}, "moxi memory search notes") == (
        'command:moxi memory search is refused while child recall is on: ask it with '
        '`moxi launcher child recall "<what>"`')
    assert judged({turns.REFUSE_ENV: stamp}, "git log") is None


def test_a_launch_with_no_refusing_child_stamps_nothing():
    assert turns.REFUSE_ENV not in compose().env
    assert turns.REFUSE_ENV not in compose(children=[child("plain").as_json()]).env


def test_a_childs_own_launch_never_carries_its_refusals():
    # A child's values hold its own key, not a list of children; only a parent stamps.
    own = child(parent_refuse=RECALL).settings
    assert turns.REFUSE_ENV not in compose(**{parent_refuse.KEY: own[parent_refuse.KEY]}).env


def test_the_stamp_is_a_session_stamp_the_scrub_drops():
    assert turns.REFUSE_ENV in modules.session_env()
    assert "children" in api.FORK_DROPS


def test_a_fork_of_a_stamped_parent_runs_its_own_recall():
    parent = compose(children=[child(parent_refuse=RECALL).as_json()])
    parent_env = common.child_env({"PATH": "/usr/bin"}, parent, modules.session_env(),
                                  is_windows=False)
    assert judged(parent_env, "moxi memory search notes") is not None
    # The fork starts from the parent session's environment, its children dropped.
    fork = compose()
    fork_env = common.child_env(parent_env, fork, modules.session_env(), is_windows=False)
    assert turns.REFUSE_ENV not in fork_env
    assert judged(fork_env, "moxi memory search notes") is None
    assert judged(fork_env, "moxi sessions read s1") is None
