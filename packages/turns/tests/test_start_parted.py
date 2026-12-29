"""A start row's text that holds pieces about other packages (`PartedText`): shared as its
plain text, and after the room is shared the piece of each package whose line stands in
the block taken out, with the row's sentence once in their place."""

from __future__ import annotations

import itertools
import json
import os
import types

import pytest

import moxi_turns as turns
import start_targets
from moxi import modules
from moxi_turns import listeners, module, start_sizes, startcost
from moxi_turns.results import KeptText, Line, PartedText

HEADER = listeners.BLOCK_HEADER
NAMES = ("alpha", "beta", "gamma", "delta")
INSTEAD = "Packages with a line of their own above aren't repeated."
CONSTANTS = {"tunnel": "an address others can reach: moxi tunnel add.",
             "zeta": "zeta's own line, long enough to need room of its own."}
#: alpha's list of packages: a row for each, the last one with no line break after it.
ROWS = {"beta": "- beta: what beta is for, in a row of alpha's list, said at some length\n",
        "delta": "- delta: what delta is for, in a row of alpha's list, said at some length\n",
        "gamma": "- gamma: what gamma is for, in a row of alpha's list, said at some length\n",
        "tunnel": "- tunnel: what tunnel is for, in a row of alpha's list, said at some length\n",
        "zeta": "- zeta: what zeta is for, in a row of alpha's list, said at some length"}
TEXT = "Packages of alpha:\n" + "".join(ROWS[name] for name in
                                       ("beta", "gamma", "delta", "tunnel", "zeta"))
PARTED = PartedText(TEXT, dict(ROWS), INSTEAD)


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


def _registry(order=(), *, names=NAMES, lines=None, limit=0):
    return listeners.load([Package(name) for name in names], order=order, limit=limit,
                          lines=CONSTANTS if lines is None else lines)


def _start(registry, *, off=(), wait_s=5.0):
    env = {"HOME": "/h"}
    if off:
        env[listeners.START_TEXT_OFF_ENV] = json.dumps(list(off))
    event = turns.SessionEvent(event="start", harness="claude", session_id="s-1", env=env,
                               source="startup")
    return listeners.ask(registry, event, wait_s)


def _answers(**texts):
    start_targets.ANSWERS.update(texts)


def _placed(start):
    """The names whose line stands in the block of `start`."""
    if HEADER not in start:
        return set()
    block = start[start.index(HEADER):].split(listeners.JOIN, 1)[0]
    return {line[2:].split(":", 1)[0] for line in block.splitlines()[1:]
            if line.startswith("- ")}


def _taken(start, rows, instead, placed):
    """`start` as the row's plain text gave it, with the row of each name in `placed`
    taken out where it stands whole and `instead` on its own line in the first one's
    place."""
    spans = sorted((start.find(rows[name]), name) for name in placed
                   if name in rows and start.find(rows[name]) >= 0)
    out, pos = [], 0
    for i, (at, name) in enumerate(spans):
        out.append(start[pos:at])
        if not i:
            out.append(instead + "\n")
        pos = at + len(rows[name])
    rest = start[pos:]
    if spans and not rest.split(listeners.JOIN, 1)[0]:
        out[1] = instead
    taken = "".join(out) + rest
    return taken if len(taken) <= len(start) else start


def test_parted_text_is_offered_beside_kept_text_and_line_at_interface_21():
    assert turns.PartedText is PartedText and "PartedText" in turns.__all__
    assert 21 in module.INTERFACES
    modules.reset()
    found = modules.load("turns", interface=21)
    assert found.state == modules.PRESENT, found.reason
    value = found.api.PartedText("a text", {"beta": "text"}, "instead")
    assert (value.text, dict(value.parts), value.instead) == ("a text", {"beta": "text"},
                                                             "instead")
    assert PartedText("only text").parts == {} and PartedText("only text").instead == ""


def test_the_piece_of_a_placed_constant_line_and_rows_line_go_and_the_sentence_stands_once():
    _answers(alpha=PARTED, beta=Line("beta's own line."), gamma=Line("gamma's own line."))
    text = _start(_registry())
    assert text == "\n\n".join([
        "Packages of alpha:\n"
        f"{INSTEAD}\n"
        "- delta: what delta is for, in a row of alpha's list, said at some length\n",
        "\n".join([HEADER, "- beta: beta's own line.", "- gamma: gamma's own line.",
                   f"- tunnel: {CONSTANTS['tunnel']}", f"- zeta: {CONSTANTS['zeta']}"])])
    assert text.count(INSTEAD) == 1


def test_the_sentence_stands_where_the_first_piece_was_and_not_at_a_later_one():
    _answers(alpha=PARTED, delta=Line("delta's own line."))
    text = _start(_registry(lines={}))
    assert text.startswith("Packages of alpha:\n"
                           "- beta: what beta is for, in a row of alpha's list, said at some length\n"
                           "- gamma: what gamma is for, in a row of alpha's list, said at some length\n"
                           f"{INSTEAD}\n"
                           "- tunnel: what tunnel is for, in a row of alpha's list, said at some length\n"
                           "- zeta: what zeta is for, in a row of alpha's list, said at some length")


def test_a_sentence_that_ends_in_a_line_break_gets_no_second_one():
    _answers(alpha=PartedText(TEXT, dict(ROWS), INSTEAD + "\n"), beta=Line("beta's line."))
    text = _start(_registry(lines={}))
    assert text.startswith(f"Packages of alpha:\n{INSTEAD}\n- gamma:")


def test_the_last_piece_taken_out_leaves_no_line_break_after_the_sentence():
    rows = {"beta": "- beta: the one row"}
    _answers(alpha=PartedText("Packages of alpha:\n- beta: the one row", rows, "Not here."),
             beta=Line("beta's line."))
    text = _start(_registry(lines={}))
    assert text.startswith(f"Packages of alpha:\nNot here.{listeners.JOIN}{HEADER}")


def test_a_piece_in_the_middle_of_a_line_puts_the_sentence_on_a_line_of_its_own():
    _answers(alpha=PartedText("alpha has beta and its words and more",
                              {"beta": "beta and its words "}, "B."),
             beta=Line("beta's line."))
    assert _start(_registry(lines={})).startswith("alpha has \nB.\nand more")


def test_a_taking_out_that_would_make_the_text_longer_is_not_done():
    rows = {"beta": "- beta: short\n", "gamma": "- gamma: short\n"}
    text = "list:\n- beta: short\n- gamma: short\n"
    _answers(alpha=PartedText(text, rows, INSTEAD), beta=Line("b."))
    assert _start(_registry(lines={})).startswith(text)
    _answers(gamma=Line("g."), delta=Line("d."))
    rows["delta"] = "- delta: short, and a few more words of what delta is for\n"
    _answers(alpha=PartedText(text + rows["delta"], rows, INSTEAD))
    assert _start(_registry(lines={})).startswith(f"list:\n{INSTEAD}{listeners.JOIN}")


@pytest.mark.parametrize("why", ["off", "silent", "failing", "no-line"])
def test_the_piece_stays_for_a_package_with_no_line_in_the_block(why):
    rows = {**ROWS, "raises": "- raises: what raises is for, in a row of alpha's list\n"}
    target = {"off": "gamma", "silent": "delta", "failing": "raises", "no-line": "delta"}[why]
    _answers(alpha=PartedText(TEXT + "\n" + rows["raises"], rows, INSTEAD),
             beta=Line("beta's line."), gamma=Line("gamma's line."),
             delta="delta's text, and no line" if why == "no-line" else None)
    text = _start(_registry(names=NAMES + ("raises",), lines={}),
                  off=("gamma",) if why == "off" else ())
    assert rows[target] in text
    assert target not in _placed(text)
    assert rows["beta"] not in text and text.count(INSTEAD) == 1


def test_the_piece_stays_for_a_package_whose_line_had_no_room_on_a_full_start():
    long_line = "a line that takes the room of " + "many words " * 12
    _answers(alpha=PARTED, beta=Line("beta's line."), gamma=Line(long_line))
    roomy = _start(_registry(("alpha",)))
    assert _placed(roomy) == {"beta", "gamma", "tunnel", "zeta"}
    some_out = set()
    for limit in range(len(TEXT) + 2, len(roomy) + 300, 3):
        text = _start(_registry(("alpha",), limit=limit))
        assert text.startswith("Packages of alpha:\n")
        placed = _placed(text)
        some_out |= {"beta", "gamma", "tunnel", "zeta"} - placed
        for name in ("beta", "gamma", "tunnel", "zeta"):
            assert (ROWS[name] in text) == (name not in placed), (limit, name)
    assert some_out == {"beta", "gamma", "tunnel", "zeta"}
    full = _start(_registry(("alpha",), limit=len(TEXT) + 100))
    assert _placed(full) == set()
    assert full.startswith(TEXT) and INSTEAD not in full
    assert "[turns: no room for beta, gamma, tunnel, zeta;" in full


def test_a_piece_the_cut_broke_stays_and_one_before_the_cut_goes():
    long_row = "- gamma: what gamma is for\n  " + "and more of what gamma is for " * 14 + "\n"
    rows = {"beta": ROWS["beta"], "gamma": long_row, "delta": ROWS["delta"]}
    text = "Packages of alpha:\n" + rows["beta"] + long_row + rows["delta"]
    _answers(alpha=PartedText(text, rows, INSTEAD), beta=Line("b."), gamma=Line("g."),
             delta=Line("d."))
    # A listed alpha cut in the second line of gamma's piece, which leaves the block room.
    limit = text.index(long_row) + len("- gamma: what gamma is for\n") + 300
    out = _start(_registry(("alpha",), limit=limit, lines={}))
    assert _placed(out) == {"beta", "gamma", "delta"}
    assert out.startswith("Packages of alpha:\n" + INSTEAD + "\n- gamma: what gamma is for\n"
                          "[turns: alpha cut at ")
    assert rows["beta"] not in out and out.count(INSTEAD) == 1


@pytest.mark.parametrize("order", [("alpha",), ("delta", "alpha", "beta"), (), ("gamma",)],
                         ids=["listed", "listed-after-a-line", "unlisted", "unlisted-after"])
def test_every_other_entry_and_line_is_as_with_the_rows_plain_text(order):
    others = dict(beta=[Line("beta's line."), "beta's facts\nand more of them"],
                  gamma="gamma's own text\n" * 6,
                  delta=[KeptText("delta keeps this"), Line("delta's line.")])
    names = NAMES
    whole = len(_start(_registry(order, names=names)) or "") + len(TEXT)
    for limit in itertools.chain(range(40, 400, 9), range(400, whole + 60, 17)):
        _answers(alpha=TEXT, **others)
        plain = _start(_registry(order, names=names, limit=limit)) or ""
        _answers(alpha=PARTED)
        parted = _start(_registry(order, names=names, limit=limit)) or ""
        assert parted == _taken(plain, ROWS, INSTEAD, _placed(plain)), limit
        assert len(parted) <= len(plain)


def test_two_rows_of_one_package_are_each_taken_out_by_themselves():
    class Twice(Package):
        def load(self):
            return types.SimpleNamespace(LISTENERS=[
                ("start", "start_targets:answer_alpha"),
                ("start", "start_targets:answer_gamma")])

    second = PartedText("second list:\n- beta: again\n- delta: again\n",
                        {"beta": "- beta: again\n", "delta": "- delta: again\n"}, "SECOND")
    _answers(alpha=PARTED, gamma=second, beta=Line("beta's line."))
    registry = listeners.load([Twice("alpha"), Package("beta")], order=("alpha",), limit=0,
                              lines={})
    text = _start(registry)
    assert text.startswith("\n\n".join([
        TEXT.replace(ROWS["beta"], INSTEAD + "\n"),
        "second list:\nSECOND\n- delta: again\n"]))


def test_names_pieces_that_are_not_found_and_overlapping_pieces_are_never_taken_out():
    rows = {"beta": "- beta: one\n", "gamma": "- gamma: two\n", "delta": "- delta: two\n",
            "nobody": "- nobody: three\n", "tunnel": "- tunnel: four\n",
            "zeta": "- tunnel: four\n- zeta"}
    text = "list:\n- beta: one\n- gamma: two\n- nobody: three\n- tunnel: four\n- zeta\n"
    _answers(alpha=PartedText(text, rows, "S."), beta=Line("b."), gamma=Line("g."),
             delta=Line("d."))
    out = _start(_registry(names=("alpha", "beta", "gamma", "delta")))
    # beta's and gamma's go; delta's is not in the text; nobody is no package; tunnel's
    # and zeta's overlap, so neither goes, though both lines are placed.
    assert out.startswith("list:\nS.\n- nobody: three\n"
                          "- tunnel: four\n- zeta\n")


def test_a_malformed_parted_text_is_its_text_or_nothing():
    _answers(alpha=PartedText(TEXT, None, None), beta=Line("b."))
    assert _start(_registry(lines={})).startswith(TEXT)
    _answers(alpha=PartedText(TEXT, {"beta": 7, 3: "x"}, INSTEAD))
    assert _start(_registry(lines={})).startswith(TEXT)
    _answers(alpha=PartedText("", dict(ROWS), INSTEAD))
    assert _start(_registry(lines={})) == f"{HEADER}\n- beta: b."
    _answers(alpha=PartedText(None, dict(ROWS), INSTEAD))
    assert _start(_registry(lines={})) == f"{HEADER}\n- beta: b."


def test_only_plain_text_has_parts():
    _answers(alpha=[KeptText(TEXT), PartedText("own words\n" + ROWS["beta"], ROWS, INSTEAD)],
             beta=Line("b."))
    text = _start(_registry(("alpha",), lines={}))
    assert text.startswith(f"{TEXT}{listeners.JOIN}own words\n{INSTEAD}"
                           f"{listeners.JOIN}{HEADER}")


def test_facts_under_a_line_keep_every_piece():
    _answers(alpha=[Line("alpha's line."), PARTED], beta=Line("b."))
    text = _start(_registry(lines={}))
    assert INSTEAD not in text and "  - beta: what beta is for" in text


def test_a_parted_text_at_a_prompt_is_no_answer():
    registry = listeners.load([types.SimpleNamespace(name="alpha", load=lambda: (
        types.SimpleNamespace(LISTENERS=[("prompt", "start_targets:answer_alpha")])))],
        order=(), limit=0)
    _answers(alpha=PARTED)
    event = turns.SessionEvent(event="prompt", harness="claude", session_id="s-1",
                               env={"HOME": "/h"})
    assert listeners.ask(registry, event, 5.0) is None


def test_the_record_and_the_count_take_the_whole_text(tmp_path, monkeypatch, turns_env):
    from conftest import write_config

    write_config(turns_env, '[start]\norder = ["alpha"]\n')
    _answers(alpha=PARTED, beta=Line("beta's line."))
    monkeypatch.setattr(modules, "extensions", lambda group, **_: (
        [Package("alpha"), Package("beta")] if group == listeners.GROUP else []))
    monkeypatch.setattr(modules, "present", lambda name: name in ("alpha", "beta"))
    event = turns.SessionEvent(event="start", harness="claude", session_id="s-1",
                               env=dict(os.environ), source="startup",
                               cwd=str(tmp_path / "one"))
    started = listeners.ask(listeners.load(order=["alpha"], limit=0, lines={}), event, 5.0)
    assert INSTEAD in started and ROWS["beta"] not in started
    assert start_sizes.wait_written(5.0)
    assert start_sizes.read("claude")["alpha"].chars == len(TEXT)
    request = startcost.PreviewRequest("claude", str(tmp_path / "two"), env=dict(os.environ))
    rows = {row.name: row for row in startcost.start_cost(startcost.start_parts(request)).rows}
    assert rows["alpha"].chars == len(TEXT)
