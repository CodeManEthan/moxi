"""The start count gives the room in the start's own steps: it lists every package a
start asks, counts what comes by itself in the room the list's entries leave, and names
each package that would get no room or lose its line."""

from __future__ import annotations

import json
import os
import re
import types

import pytest

import moxi_turns as turns
import start_targets
from conftest import write_config
from moxi import modules
from moxi_turns import listeners, startcost

JOIN = listeners.JOIN
NAMES = ("alpha", "beta", "gamma", "delta")
MARK = re.compile(r"\[turns: no room for (.+); moxi help NAME shows each\]")


class Listed:
    def __init__(self, name, *, listed_only=False):
        self.name = name
        self._options = {"listed_only": True} if listed_only else {}

    def load(self):
        return types.SimpleNamespace(
            LISTENERS=[("start", f"start_targets:answer_{self.name}", self._options)])


class Preview:
    """A preview that gives what the module's `start` row answers."""

    def __init__(self, name):
        self.name = name

    def load(self):
        def preview(request):
            answer = start_targets.ANSWERS.get(self.name)
            if answer is None:
                return None
            return [startcost.StartPart(kind="text", text=answer,
                                        if_off=f"{self.name}'s notes")]
        return preview


def _text(tag, lines):
    return "\n".join(f"{tag:<5} {i:03d} " + tag[0] * 30 for i in range(lines))


def _first(tag):
    """The first words of `_text(tag, ...)`, which no other text holds."""
    return f"{tag:<5} 000"


@pytest.fixture(autouse=True)
def clear_targets():
    start_targets.ANSWERS.clear()
    start_targets.CALLS.clear()


@pytest.fixture
def launch(monkeypatch, turns_env):
    """Sets what the start and the count read: the packages with a `start` row and a
    preview that mirrors it, the constant lines announced, and turns' config."""
    held = {"order": ()}

    def set_up(names=NAMES, *, order=(), lines=None, limit=0, left_out=(), listed_only=()):
        rows = [Listed(name, listed_only=name in listed_only) for name in names]
        previews = [Preview(name) for name in names]
        monkeypatch.setattr(
            modules, "extensions",
            lambda group, **_: (list(rows) if group == listeners.GROUP
                                else list(previews) if group == startcost.GROUP else []))
        monkeypatch.setattr(modules, "present", lambda name: name in names)
        monkeypatch.setattr(listeners, "announced_lines", lambda: dict(lines or {}))
        held["order"] = tuple(order)
        write_config(turns_env, f"[start]\norder = {json.dumps(list(order))}\n"
                                f"limit_chars = {limit}\n"
                                f"left_out = {json.dumps(list(left_out))}\n")

    held["set_up"] = set_up
    return held


def _started(launch, *, limit=0, off=()):
    """What a real start gives for what the test set up, and what it logged."""
    registry = listeners.load(order=launch["order"], limit=limit)
    env = dict(os.environ)
    if off:
        env[listeners.START_TEXT_OFF_ENV] = json.dumps(list(off))
    event = turns.SessionEvent(event="start", harness="claude", session_id="s-1", env=env,
                               source="startup")
    return listeners.ask(registry, event, 5.0) or ""


def _counted(*, off=(), reached=True):
    request = startcost.PreviewRequest("claude", os.getcwd(), env=dict(os.environ))
    parts = startcost.start_parts(request)
    cost = startcost.start_cost(parts, off=off, reached=reached)
    return parts, cost


def _rows(cost):
    return {row.name: row for row in cost.rows
            if row.kind == "text" and row.route == startcost.START_LIST}


#: Lists to try the rule on: one that names no package, one like the shipped list, and
#: one with a line package in the middle.
LISTS = {
    "none": (),
    "shipped": ("alpha", "beta"),
    "line in the middle": ("alpha", "tunnel", "beta"),
}
LINES = {"browsers": "profiles to drive a browser: moxi browsers list.",
         "delta": "a line of delta, with facts under it.",
         "tunnel": "an address others can reach: moxi tunnel add."}


def _answers():
    # The two listed texts are as long as each other, so each fills its equal share.
    start_targets.ANSWERS.update(alpha=_text("alpha", 9), beta=_text("beta", 9),
                                 gamma=_text("gamma", 5), delta=_text("delta", 3))


def _whole_chars(launch, order):
    launch["set_up"](order=order, lines=LINES)
    return len(_started(launch))


def _listed_chars(launch, order):
    """The start's length with the list's entries alone."""
    launch["set_up"](tuple(name for name in NAMES if name in order), order=order)
    return len(_started(launch))


def _gone(text, order):
    """The packages that come by itself and have nothing of their own in `text`, or
    whose line is not in it."""
    gone = set()
    for name in NAMES:
        if name not in order and _first(name) not in text and name not in LINES:
            gone.add(name)
    for name, line in LINES.items():
        if f"- {name}: {line}" not in text:
            gone.add(name)
    return sorted(gone)


@pytest.mark.parametrize("which", sorted(LISTS))
@pytest.mark.parametrize("room", ["roomy", "exactly full", "one short", "half of the rest",
                                  "less than the mark"])
def test_the_count_gives_the_starts_shares_and_names_the_same_packages(launch, which, room):
    order = LISTS[which]
    _answers()
    whole = _whole_chars(launch, order)
    listed = _listed_chars(launch, order)
    limit = {"roomy": whole + 500, "exactly full": whole, "one short": whole - 1,
             "half of the rest": listed + (whole - listed) // 2,
             "less than the mark": listed + 20}[room]
    launch["set_up"](order=order, lines=LINES, limit=limit)
    start_targets.CALLS.clear()
    text = _started(launch, limit=limit)
    parts, cost = _counted()
    assert start_targets.CALLS.count("alpha") == 1          # the start's call alone
    assert JOIN.join(startcost._shared(parts, ()).texts()) == text
    assert cost.used_chars == len(text) <= cost.room_chars == limit
    mark = MARK.search(text)
    gone = _gone(text, order)
    assert list(cost.no_room) == gone
    assert sorted(row.name for row in cost.rows if row.has_no_room) == gone
    if room in ("roomy", "exactly full"):
        assert gone == [] and mark is None and cost.no_room_line_chars == 0
        assert not any(row.is_cut for row in cost.rows)
    elif room == "one short":
        # The last text to share is the first to give way: something is cut or left out.
        assert gone or any(row.is_cut for row in cost.rows)
    else:
        assert gone
    if room == "less than the mark" and order:
        assert mark is None and cost.no_room_line_chars == 0
    if mark is not None:
        assert mark.group(1).split(", ") == gone
        assert cost.no_room_line_chars == len(mark.group(0))
    # Each row holds what its package has in the start.
    rows = _rows(cost)
    for name in ("alpha", "beta", "gamma"):
        assert (rows[name].chars > 0) == (_first(name) in text), name
    for name, line in LINES.items():
        there = f"- {name}: {line}" in text
        assert (rows[name].chars > 0) == there, name
    assert cost.total_chars == cost.used_chars
    assert not cost.at_least


@pytest.mark.parametrize("which", sorted(LISTS))
def test_the_count_lists_every_package_that_is_asked(launch, which):
    order = LISTS[which]
    _answers()
    launch["set_up"](order=order, lines=LINES)
    parts, cost = _counted()
    rows = _rows(cost)
    assert sorted(rows) == ["alpha", "beta", "browsers", "delta", "gamma", "tunnel"]
    listed = [name for name in order]
    assert [row.name for row in cost.rows] == listed + sorted(set(rows) - set(listed))
    assert {name: row.is_unlisted for name, row in rows.items()} == {
        name: name not in order for name in rows}
    assert cost.unlisted == () and cost.no_room == () and cost.left_out == ()
    assert start_targets.CALLS == []                       # the count calls no row
    assert all(_first(name) in _started(launch) for name in NAMES)
    # A constant line counts as the block writes it; facts count as they stand under it.
    assert rows["tunnel"].chars == len(f"- tunnel: {LINES['tunnel']}")
    assert rows["tunnel"].note == "its line among the package lines"
    assert rows["delta"].chars == len(f"- delta: {LINES['delta']}") + len(
        "\n".join("  " + line for line in _text("delta", 3).splitlines()))
    assert rows["gamma"].chars == rows["gamma"].uncut_chars == len(_text("gamma", 5))
    assert [e.name for e in parts.listed] == listed
    assert [e.name for e in parts.by_itself] == sorted(set(rows) - set(listed))
    assert dict(parts.lines) == LINES
    assert "by_itself=" in repr(parts) and LINES["tunnel"] not in repr(parts)


def test_what_comes_by_itself_leaves_the_listed_rows_as_they_are(launch):
    _answers()
    order = ("alpha", "beta")
    limit = _listed_chars(launch, order) - 150          # the list alone is cut already
    launch["set_up"](order, order=order, limit=limit)
    _, alone = _counted()
    launch["set_up"](order=order, lines=LINES, limit=limit)
    _, cost = _counted()
    assert alone.rows == tuple(row for row in cost.rows if not row.is_unlisted)
    assert any(row.is_cut for row in alone.rows)
    assert set(cost.no_room) == {"browsers", "delta", "gamma", "tunnel"}
    assert all(row.chars == 0 and row.is_known for row in cost.rows if row.is_unlisted)
    assert cost.used_chars == alone.used_chars + cost.no_room_line_chars + (
        len(JOIN) if cost.no_room_line_chars else 0)


def test_a_package_off_the_list_is_not_off_for_every_agent_and_a_listed_only_one_is(launch):
    _answers()
    start_targets.ANSWERS["fleet"] = "text for the fleet lead"
    launch["set_up"]((*NAMES, "fleet"), order=("alpha",), listed_only=("fleet",))
    _, cost = _counted()
    assert cost.unlisted == ("fleet",)
    assert sorted(_rows(cost)) == ["alpha", "beta", "delta", "gamma"]
    assert _started(launch).count("text for the fleet lead") == 0
    launch["set_up"]((*NAMES, "fleet"), order=("alpha", "fleet"), listed_only=("fleet",))
    _, cost = _counted()
    assert cost.unlisted == () and not _rows(cost)["fleet"].is_unlisted


def test_a_name_in_left_out_shows_as_off_like_one_off_for_the_launch(launch):
    _answers()
    launch["set_up"](order=("alpha", "beta"), lines=LINES)
    _, by_launch = _counted(off=("beta", "gamma", "tunnel"))
    stamped = _started(launch, off=("beta", "gamma", "tunnel"))
    launch["set_up"](order=("alpha", "beta"), lines=LINES,
                     left_out=("beta", "gamma", "tunnel", "never"))
    text = _started(launch)
    parts, cost = _counted()
    assert text == stamped and cost.used_chars == len(text)
    assert parts.left_out == {"beta", "gamma", "tunnel", "never"}
    assert cost.left_out == ("beta", "gamma", "tunnel")
    assert by_launch.left_out == ()
    assert cost.rows == by_launch.rows
    rows = _rows(cost)
    for name in ("beta", "gamma", "tunnel"):
        assert (rows[name].is_off, rows[name].chars) == (True, 0), name
        assert rows[name].uncut_chars > 0
    assert not rows["alpha"].is_off and not rows["delta"].is_off
    # A launch cannot bring such a name back: with nothing off it is off all the same.
    assert startcost.start_cost(parts, off=()).rows == cost.rows
    assert cost.as_dict()["left_out"] == ["beta", "gamma", "tunnel"]


def test_taking_a_listed_entry_off_gives_its_room_to_what_comes_by_itself(launch):
    _answers()
    order = ("alpha", "beta")
    limit = _listed_chars(launch, order) + 20
    launch["set_up"](order=order, lines=LINES, limit=limit)
    parts, cost = _counted()
    assert "gamma" in cost.no_room and _rows(cost)["gamma"].is_cut
    without = startcost.start_cost(parts, off=("alpha",))
    gamma = _rows(without)["gamma"]
    assert "gamma" not in without.no_room and gamma.whole_by_off and not gamma.is_cut
    assert gamma.chars == gamma.uncut_chars
    assert JOIN.join(startcost._shared(parts, ("alpha",)).texts()) == _started(
        launch, limit=limit, off=("alpha",))


def test_a_launch_no_start_text_reaches_names_no_package_without_room(launch):
    _answers()
    order = ("alpha", "beta")
    limit = _listed_chars(launch, order) + 20
    launch["set_up"](order=order, lines=LINES, limit=limit)
    _, cost = _counted(reached=False)
    assert cost.no_room == () and cost.no_room_line_chars == 0 and cost.used_chars == 0
    assert all(row.chars == 0 and not row.has_no_room for row in cost.rows)


def test_the_answer_carries_the_new_figures_as_plain_json(launch):
    _answers()
    order = ("alpha", "beta")
    limit = _listed_chars(launch, order) + 80
    launch["set_up"](order=order, lines=LINES, limit=limit)
    _, cost = _counted()
    shown = cost.as_dict()
    assert json.loads(json.dumps(shown)) == shown
    assert shown["no_room"] == list(cost.no_room) != []
    assert shown["no_room_line_chars"] == cost.no_room_line_chars > 0
    row = next(row for row in shown["rows"] if row["name"] == "gamma")
    assert row["is_unlisted"] is True and row["has_no_room"] is True
    assert turns.StartCostRow is startcost.StartCostRow


def test_kept_text_of_a_package_off_the_list_counts_first_as_at_a_start(launch, monkeypatch):
    from moxi_turns.results import KeptText

    _answers()
    kept = "kept for the helpers\n" * 4
    start_targets.ANSWERS["gamma"] = KeptText(kept)
    launch["set_up"](order=("alpha", "beta"))
    real = modules.extensions

    class KeptPreview:
        name = "gamma"

        def load(self):
            return lambda request: [startcost.StartPart(kind="text", text=kept, kept=True)]

    monkeypatch.setattr(modules, "extensions", lambda group, **_: (
        [p for p in real(group) if p.name != "gamma"] + [KeptPreview()]
        if group == startcost.GROUP else real(group)))
    limit = _listed_chars(launch, ("alpha", "beta"))
    launch["set_up"](order=("alpha", "beta"), limit=limit)
    monkeypatch.setattr(modules, "extensions", lambda group, **_: (
        [p for p in real(group) if p.name != "gamma"] + [KeptPreview()]
        if group == startcost.GROUP else real(group)))
    text = _started(launch, limit=limit)
    parts, cost = _counted()
    assert text.startswith(kept) and cost.used_chars == len(text) <= limit
    rows = _rows(cost)
    assert (rows["gamma"].chars, rows["gamma"].is_unlisted) == (len(kept), True)
    assert rows["alpha"].is_cut or rows["beta"].is_cut      # the kept text took their room
    assert JOIN.join(startcost._shared(parts, ()).texts()) == text
