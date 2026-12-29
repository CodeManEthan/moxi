"""The block of package lines at a start: a row's `Line`, a constant line a package
announces, and the facts under a line."""

from __future__ import annotations

import json
import types

import pytest

import moxi_turns as turns
import start_targets
from moxi import modules
from moxi_turns import listeners, module
from moxi_turns.results import KeptText, Line

HEADER = "Moxi packages here (moxi help NAME lists a package's commands):"
NAMES = ("alpha", "beta", "gamma", "delta")
#: The reader of the announcements, taken before the suite's fence stands in for it.
ANNOUNCED_LINES = listeners.announced_lines


class Package:
    def __init__(self, name):
        self.name = name

    def load(self):
        return types.SimpleNamespace(
            LISTENERS=[("start", f"start_targets:answer_{self.name}")])


@pytest.fixture(autouse=True)
def clear_targets():
    start_targets.ANSWERS.clear()
    start_targets.CALLS.clear()


def _registry(order, *, names=NAMES, lines=None, limit=0):
    return listeners.load([Package(name) for name in names], order=order, limit=limit,
                          lines=lines or {})


def _start(registry, *, off=(), wait_s=5.0):
    env = {"HOME": "/h"}
    if off:
        env[listeners.START_TEXT_OFF_ENV] = json.dumps(list(off))
    event = turns.SessionEvent(event="start", harness="claude", session_id="s-1", env=env,
                               source="startup")
    return listeners.ask(registry, event, wait_s)


def _answers(**texts):
    start_targets.ANSWERS.update(texts)


def test_line_is_offered_beside_kept_text_at_interface_19():
    assert turns.Line is Line and "Line" in turns.__all__
    assert max(module.INTERFACES) == 19
    modules.reset()
    found = modules.load("turns", interface=19)
    assert found.state == modules.PRESENT, found.reason
    assert found.api.Line("a line").text == "a line"
    assert listeners.BLOCK_HEADER == HEADER


def test_a_line_with_plain_text_stands_as_line_and_facts_in_the_block():
    _answers(beta=[Line("a program that keeps running is registered with moxi beta add."),
                   "Registered for robot: robot-voice"])
    assert _start(_registry((), names=("beta",))) == (
        f"{HEADER}\n"
        "- beta: a program that keeps running is registered with moxi beta add.\n"
        "  Registered for robot: robot-voice")


def test_the_block_is_the_designs_shape_with_single_line_breaks():
    _answers(alpha=Line("the profiles you may use are listed by moxi alpha list."),
             beta=[Line("tracks a piece of work until it lands."),
                   "You lead: one\n\nand: two\n"],
             gamma=Line("a local program gets an address with moxi gamma add."))
    assert _start(_registry((), names=("alpha", "beta", "gamma"))) == "\n".join([
        HEADER,
        "- alpha: the profiles you may use are listed by moxi alpha list.",
        "- beta: tracks a piece of work until it lands.",
        "  You lead: one",
        "  and: two",
        "- gamma: a local program gets an address with moxi gamma add."])


def test_plain_text_with_no_line_is_an_entry_of_its_own_listed_or_not():
    _answers(alpha="text of alpha", beta=Line("line of beta"), gamma="text of gamma")
    registry = _registry(("gamma",), names=("alpha", "beta", "gamma"))
    assert _start(registry) == f"text of gamma\n\ntext of alpha\n\n{HEADER}\n- beta: line of beta"


def test_a_listed_packages_plain_text_stays_its_own_entry_beside_its_line():
    _answers(alpha="text of alpha",
             beta=[Line("line of beta"), "the lead's own lines"],
             gamma=[Line("line of gamma"), "a fact of gamma"])
    registry = _registry(("alpha", "beta"), names=("alpha", "beta", "gamma"))
    assert _start(registry) == "\n\n".join([
        "text of alpha",
        f"{HEADER}\n- beta: line of beta\n- gamma: line of gamma\n  a fact of gamma",
        "the lead's own lines"])


def test_the_block_stands_at_the_first_listed_line_package_and_keeps_the_lists_order():
    _answers(alpha="text of alpha", beta=Line("line of beta"), gamma=Line("line of gamma"),
             delta=Line("line of delta"))
    middle = _registry(("gamma", "alpha", "delta"), lines={"zeta": "line of zeta"})
    assert _start(middle) == "\n\n".join([
        "\n".join([HEADER, "- gamma: line of gamma", "- delta: line of delta",
                   "- beta: line of beta", "- zeta: line of zeta"]),
        "text of alpha"])
    after = _registry(("alpha", "delta"))
    assert _start(after) == "\n\n".join([
        "text of alpha",
        "\n".join([HEADER, "- delta: line of delta", "- beta: line of beta",
                   "- gamma: line of gamma"])])


def test_with_no_line_package_listed_the_block_comes_last():
    _answers(alpha="text of alpha", beta=Line("line of beta"), gamma="text of gamma",
             delta=[KeptText("kept of delta"), "text of delta"])
    registry = _registry(("gamma",))
    assert _start(registry) == "\n\n".join([
        "kept of delta", "text of gamma", "text of alpha", "text of delta",
        f"{HEADER}\n- beta: line of beta"])


def test_a_constant_line_is_read_from_the_announcement_and_no_code_of_the_package_runs():
    _answers(alpha="text of alpha")
    registry = _registry(("alpha",), names=("alpha",),
                         lines={"tunnel": "a local program gets an address with moxi tunnel add.",
                                "browsers": "the profiles you may use: moxi browsers list."})
    assert _start(registry) == "\n\n".join([
        "text of alpha",
        "\n".join([HEADER, "- browsers: the profiles you may use: moxi browsers list.",
                   "- tunnel: a local program gets an address with moxi tunnel add."])])
    assert start_targets.CALLS == ["alpha"]


def test_a_start_with_constant_lines_alone_is_the_block():
    registry = listeners.load([], order=(), limit=0, lines={"tunnel": "line of tunnel"})
    assert _start(registry) == f"{HEADER}\n- tunnel: line of tunnel"


def test_a_listed_constant_line_package_keeps_its_place_in_the_block():
    _answers(alpha=Line("line of alpha"), beta="text of beta")
    registry = _registry(("zeta", "beta", "alpha"), names=("alpha", "beta"),
                         lines={"zeta": "line of zeta", "eta": "line of eta"})
    assert _start(registry) == "\n\n".join([
        "\n".join([HEADER, "- zeta: line of zeta", "- alpha: line of alpha",
                   "- eta: line of eta"]),
        "text of beta"])


@pytest.mark.parametrize("announced", ["", "row", " row ", None])
def test_row_and_no_announcement_give_no_constant(announced):
    _answers(alpha=None)
    lines = {} if announced is None else {"alpha": announced}
    registry = _registry((), names=("alpha",), lines=lines)
    assert registry.lines == {}
    assert _start(registry) is None


def test_a_rows_line_counts_before_the_packages_constant():
    registry = _registry((), names=("alpha",), lines={"alpha": "the constant"})
    _answers(alpha=Line("the row's line"))
    assert _start(registry) == f"{HEADER}\n- alpha: the row's line"
    _answers(alpha="a fact")
    assert _start(registry) == f"{HEADER}\n- alpha: the constant\n  a fact"


def test_none_a_late_and_a_failing_row_give_no_line_and_no_facts():
    _answers(alpha=None, slow=[Line("too late"), "late facts"], beta=Line("line of beta"))
    registry = _registry((), names=("alpha", "beta", "raises", "slow"))
    assert _start(registry, wait_s=0.3) == f"{HEADER}\n- beta: line of beta"


@pytest.mark.parametrize("order", [("alpha", "beta", "gamma"), ("gamma",), ()],
                         ids=["listed", "partly", "unlisted"])
def test_a_name_that_is_off_takes_text_line_and_facts_and_is_still_asked(order):
    _answers(alpha=[Line("line of alpha"), "facts of alpha", KeptText("kept of alpha")],
             beta=Line("line of beta"), gamma="text of gamma")
    registry = _registry(order, names=("alpha", "beta", "gamma"),
                         lines={"tunnel": "line of tunnel"})
    text = _start(registry, off=["alpha", "tunnel"])
    assert "alpha" not in text and "tunnel" not in text
    assert sorted(text.split("\n\n")) == [f"{HEADER}\n- beta: line of beta", "text of gamma"]
    assert sorted(start_targets.CALLS) == ["alpha", "beta", "gamma"]


def test_a_line_is_read_as_one_line_and_the_first_of_several_counts():
    _answers(alpha=[Line("  two\nlines \t here "), Line("a second line"), Line(""), Line(7)])
    assert _start(_registry((), names=("alpha",))) == f"{HEADER}\n- alpha: two lines here"


def test_a_line_at_a_prompt_is_no_answer():
    registry = listeners.load([types.SimpleNamespace(name="alpha", load=lambda: (
        types.SimpleNamespace(LISTENERS=[("prompt", "start_targets:answer_alpha")])))],
        order=(), limit=0)
    _answers(alpha=Line("not for a prompt"))
    event = turns.SessionEvent(event="prompt", harness="claude", session_id="s-1",
                               env={"HOME": "/h"})
    assert listeners.ask(registry, event, 5.0) is None


def test_the_announced_lines_are_read_once_at_the_first_start(monkeypatch):
    reads = []

    def announced():
        reads.append(1)
        return {"tunnel": "line of tunnel"}

    monkeypatch.setattr(listeners, "announced_lines", announced)
    registry = listeners.Registry(order=(), lines=None)
    assert reads == []
    assert _start(registry) == f"{HEADER}\n- tunnel: line of tunnel"
    assert _start(registry) == f"{HEADER}\n- tunnel: line of tunnel"
    assert reads == [1]


def test_the_announcements_give_each_constant_line_and_skip_row_and_none(monkeypatch):
    found = {"alpha": types.SimpleNamespace(ok=True, start_line="line of alpha"),
             "beta": types.SimpleNamespace(ok=True, start_line="row"),
             "gamma": types.SimpleNamespace(ok=True, start_line=""),
             "delta": types.SimpleNamespace(ok=False, start_line="broken's line"),
             "older": types.SimpleNamespace(ok=True)}
    monkeypatch.setattr(modules, "installed",
                        lambda: [types.SimpleNamespace(name=name) for name in found])
    monkeypatch.setattr(modules, "announced", lambda name: found[name])
    assert ANNOUNCED_LINES() == {"alpha": "line of alpha"}


def test_announcements_that_cannot_be_read_give_no_line(monkeypatch, caplog):
    def fails():
        raise OSError("no metadata")

    monkeypatch.setattr(modules, "installed", fails)
    assert ANNOUNCED_LINES() == {}
    assert "start lines could not be read" in caplog.text


def test_a_registry_of_the_installed_group_reads_the_lines_and_one_of_entries_does_not():
    assert listeners.load([], order=(), limit=0).lines == {}
    assert listeners.load(order=(), limit=0).lines is None
