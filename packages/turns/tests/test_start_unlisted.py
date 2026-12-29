"""A start asks every installed package's `start` row, on the start list or not."""

from __future__ import annotations

import json
import types

import pytest

import moxi_turns as turns
import start_targets
from moxi_dev.testing import console_script
from moxi_turns import guards, listeners

NAMES = ("alpha", "beta", "gamma", "delta")


class Package:
    def __init__(self, name, rows=None):
        self.name = name
        self._rows = rows or [("start", f"start_targets:answer_{name}")]

    def load(self):
        return types.SimpleNamespace(LISTENERS=self._rows)


@pytest.fixture(autouse=True)
def clear_targets():
    start_targets.ANSWERS.clear()
    start_targets.CALLS.clear()


def _registry(order, *, names=NAMES, limit=0):
    return listeners.load([Package(name) for name in names], order=order, limit=limit)


def _start(registry, *, off=(), wait_s=5.0):
    env = {"HOME": "/h"}
    if off:
        env[listeners.START_TEXT_OFF_ENV] = json.dumps(list(off))
    event = turns.SessionEvent(event="start", harness="claude", session_id="s-1", env=env,
                               source="startup")
    return listeners.ask(registry, event, wait_s)


def _answers(**texts):
    start_targets.ANSWERS.update(texts)


@pytest.mark.parametrize("order", [(), ("alpha",), ("beta", "alpha"),
                                   ("delta", "gamma", "beta", "alpha")],
                         ids=["none", "one", "two", "all"])
def test_every_package_is_asked_whatever_the_list_names(order):
    _answers(alpha="text of alpha", beta="text of beta", gamma="text of gamma",
             delta="text of delta")
    text = _start(_registry(order))
    assert sorted(start_targets.CALLS) == sorted(NAMES)
    by_itself = sorted(set(NAMES) - set(order))
    assert text == "\n\n".join(f"text of {name}" for name in (*order, *by_itself))


def test_a_package_off_the_list_gives_its_text_word_for_word_as_when_listed():
    words = "Line one of beta.\n\n  indented, with trailing spaces  \nLast line.\n"
    _answers(beta=words)
    listed = _start(_registry(("beta",), names=("beta",)))
    by_itself = _start(_registry((), names=("beta",)))
    assert listed == by_itself == words


def test_a_listed_package_keeps_its_place_and_the_others_follow_by_name():
    _answers(alpha="A", beta="B", gamma="G", delta="D")
    assert _start(_registry(("gamma",))) == "G\n\nA\n\nB\n\nD"
    assert _start(_registry(("delta", "beta"))) == "D\n\nB\n\nA\n\nG"
    the_plan = listeners.plan(_registry(("delta", "beta")))
    assert [e.entry for e in the_plan.entries] == ["delta", "beta"]
    assert [e.entry for e in the_plan.unlisted] == ["alpha", "gamma"]
    assert the_plan.off_list == ("alpha", "gamma")


def test_a_list_that_names_a_missing_package_changes_nothing_for_the_others():
    _answers(alpha="A", beta="B")
    registry = _registry(("notes", "beta"), names=("alpha", "beta"))
    assert _start(registry) == "B\n\nA"
    assert dict(listeners.plan(registry).skipped) == {"notes": "registers no start row"}


def test_a_listed_only_row_is_asked_only_while_its_package_is_listed():
    _answers(alpha="A", beta="B")
    packages = [Package("alpha", [("start", "start_targets:answer_alpha",
                                   {"listed_only": True})]),
                Package("beta")]
    unlisted = listeners.load(packages, order=("beta",), limit=0)
    assert [ls.listed_only for ls in unlisted.listeners] == [True, False]
    assert _start(unlisted) == "B"
    assert start_targets.CALLS == ["beta"]
    the_plan = listeners.plan(unlisted)
    assert the_plan.off_list == ("alpha",) and the_plan.unlisted == ()
    start_targets.CALLS.clear()
    assert _start(listeners.load(packages, order=("beta", "alpha"), limit=0)) == "B\n\nA"
    assert sorted(start_targets.CALLS) == ["alpha", "beta"]


def test_listed_only_false_is_a_row_like_any_other():
    _answers(alpha="A")
    registry = listeners.load([Package("alpha", [("start", "start_targets:answer_alpha",
                                                  {"listed_only": False})])],
                              order=(), limit=0)
    assert _start(registry) == "A" and registry.notices == ()


def test_an_unlisted_package_gives_only_its_rows_without_listed_only():
    _answers(alpha="always", beta="only when listed")
    rows = [("start", "start_targets:answer_beta", {"listed_only": True}),
            ("start", "start_targets:answer_alpha")]
    assert _start(listeners.load([Package("both", rows)], order=(), limit=0)) == "always"
    assert start_targets.CALLS == ["alpha"]
    listed = listeners.load([Package("both", rows)], order=("both",), limit=0)
    assert _start(listed) == "only when listed\n\nalways"


@pytest.mark.parametrize("value", ["yes", 1, 0, None, "moxi.x:y", ["start"]])
def test_a_listed_only_that_is_not_a_bool_refuses_the_row(value):
    registry = listeners.load([Package("alpha", [("start", "start_targets:answer_alpha",
                                                  {"listed_only": value})])],
                              order=("alpha",), limit=0)
    assert registry.listeners == ()
    assert "listed_only" in registry.broken[0].reason


def test_listed_only_on_a_row_that_names_no_start_is_ignored_and_named():
    registry = listeners.load([Package("alpha", [("prompt", "start_targets:answer_alpha",
                                                  {"listed_only": True})])],
                              order=(), limit=0)
    assert [ls.listed_only for ls in registry.listeners] == [False]
    assert "option 'listed_only' is for a row naming start" in registry.notices[0].reason


def test_turns_own_line_is_a_listed_only_row():
    rows = [row for row in guards.LISTENERS if "start" in row[0]]
    assert rows == [(("start",), "moxi_turns.startline:answer", {"listed_only": True})]
    read, said = listeners._rows(guards)
    assert said == []
    assert [row[-1] for row in read if "start" in row[0]] == [True]


def test_a_file_and_a_program_are_on_only_while_the_list_names_them(tmp_path):
    brief = tmp_path / "brief.md"
    brief.write_text("the brief", encoding="utf-8")
    marker = tmp_path / "ran"
    program = console_script(tmp_path, "prog", (
        f"with open({str(marker)!r}, 'a') as fh:\n    fh.write('x')\nprint('from prog')\n"))
    _answers(alpha="A")
    assert _start(_registry((), names=("alpha",)), wait_s=10.0) == "A"
    assert not marker.exists()
    listed = _registry((f"run:{program}", str(brief)), names=("alpha",))
    parts = [part.strip() for part in _start(listed, wait_s=10.0).split("\n\n")]
    assert parts == ["from prog", "the brief", "A"]
    assert marker.read_text() == "x"


def test_a_silent_a_failing_and_a_late_unlisted_row_give_nothing(caplog):
    _answers(alpha="A", beta=None, slow="too late")
    registry = _registry(("alpha",), names=("alpha", "beta", "raises", "slow"))
    assert _start(registry, wait_s=0.3) == "A"
    assert sorted(start_targets.CALLS) == ["alpha", "beta", "raises", "slow"]


def test_an_unlisted_package_that_is_off_is_asked_and_gives_no_text():
    _answers(alpha="A", beta="B", gamma="G")
    registry = _registry(("alpha",), names=("alpha", "beta", "gamma"))
    assert _start(registry, off=["beta"]) == "A\n\nG"
    assert sorted(start_targets.CALLS) == ["alpha", "beta", "gamma"]


def test_no_package_and_an_empty_list_is_no_start_text():
    assert _start(listeners.load([], order=(), limit=0)) is None


def test_only_the_lists_entries_are_recorded_as_sizes(monkeypatch):
    seen = {}
    monkeypatch.setattr(listeners.start_sizes, "record_later",
                        lambda harness, cwd, sizes, listed: seen.update(
                            sizes=dict(sizes), listed=list(listed)))
    _answers(alpha="A" * 7, beta="B" * 9)
    assert _start(_registry(("beta",), names=("alpha", "beta"))) == "B" * 9 + "\n\n" + "A" * 7
    assert seen == {"sizes": {"beta": (9, 0)}, "listed": ["beta"]}
