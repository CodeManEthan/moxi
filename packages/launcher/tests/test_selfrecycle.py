"""Whether a launch's session can recycle itself: each item of the one test, in order, on
slot, terminal, Codex, scratch, no-notes and pre-build rows."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from moxi import modules

from moxi_launcher import handoffs, selfrecycle


@pytest.fixture(autouse=True)
def without_notes(monkeypatch):
    """notes not installed, so the launcher keeps the handoffs; a test that means notes
    installed says so itself."""
    real = modules.available
    monkeypatch.setattr(modules, "available", lambda name: name != "notes" and real(name))


def row(*, harness="claude", target="slot", slot="3", **values):
    values = {"recycle_at_limit": "relaunch", "warn_at": "2x", **values}
    return SimpleNamespace(harness=harness, target=target, slot=slot, cwd="/work",
                           values={k: v for k, v in values.items() if v is not None})


def item(found_row, *, slots_here=True, told=True):
    found = selfrecycle.missing_of_row(found_row, slots_here=lambda: slots_here, told=told)
    return None if found is None else found.item


def test_a_claude_slot_launch_warned_at_a_mark_can_recycle_itself():
    assert item(row()) is None


@pytest.mark.parametrize("value, sources, expected", [
    # Only relaunch counts: off from any layer, the shipped default and a row from before
    # this build that recorded off included, opts out, as compact does.
    ("off", None, selfrecycle.OPTED_OUT),
    ("off", {"recycle_at_limit": "shipped"}, selfrecycle.OPTED_OUT),
    ("off", {"recycle_at_limit": "typed"}, selfrecycle.OPTED_OUT),
    ("off", {"recycle_at_limit": "preset"}, selfrecycle.OPTED_OUT),
    ("off", {"recycle_at_limit": "defaults"}, selfrecycle.OPTED_OUT),
    ("compact", None, selfrecycle.OPTED_OUT),
    (None, None, selfrecycle.OPTED_OUT),
])
def test_what_a_row_is_set_to_and_where_it_came_from(value, sources, expected):
    assert item(row(recycle_at_limit=value, sources=sources)) == expected


@pytest.mark.parametrize("found_row, expected", [
    (row(harness="codex"), selfrecycle.HARNESS),
    (row(target="terminal", slot=None), selfrecycle.SLOT),
    (row(target="headless", slot=None), selfrecycle.SLOT),
    (row(slot=None), selfrecycle.SLOT),
    (row(scratch=True), selfrecycle.SCRATCH),
    (row(warn_at="off"), selfrecycle.NO_MARK),
    (row(warn_at=""), selfrecycle.NO_MARK),
    (row(warn_at=None), selfrecycle.NO_MARK),
])
def test_each_launch_that_cannot_recycle_itself_names_its_item(found_row, expected):
    assert item(found_row) == expected


def test_a_slot_launch_where_slots_do_not_run_cannot():
    assert item(row(), slots_here=False) == selfrecycle.SLOTS


def test_a_launch_with_no_notes_dir_has_no_handoff_dir(monkeypatch):
    def homeless(cwd, **kw):
        raise handoffs.NoNotesDir(cwd)

    monkeypatch.setattr(handoffs, "handoff_dir", homeless)
    found = selfrecycle.missing_of_row(row(), slots_here=lambda: True)
    assert found.item == selfrecycle.HANDOFFS
    assert found.problem == ("has no notes directory (no notes_dir and none for /work), so "
                             "it has no handoffs/ to read from")


def test_an_unplaced_check_leaves_the_handoff_dir_untested(monkeypatch):
    def homeless(cwd, **kw):
        raise AssertionError("the handoff folder was looked up")

    monkeypatch.setattr(handoffs, "handoff_dir", homeless)
    r = row()
    assert selfrecycle.missing(harness="claude", target="slot", in_slot=True, cwd=None,
                               values=r.values, source=None, slots_here=lambda: True,
                               unplaced=True) is None
    # The other items are still tested.
    found = selfrecycle.missing(harness="claude", target="slot", in_slot=True, cwd=None,
                                values={**r.values, "scratch": True}, source=None,
                                slots_here=lambda: True, unplaced=True)
    assert found.item == selfrecycle.SCRATCH


def test_the_handoff_dir_is_looked_up_without_being_made(monkeypatch):
    asked = []
    monkeypatch.setattr(handoffs, "handoff_dir", lambda cwd, **kw: asked.append(kw))
    assert item(row(notes_dir="/n")) is None
    assert asked == [{"notes_dir": "/n", "env": None, "create": False, "create_own": False}]


def test_an_off_the_launcher_held_names_the_item_that_made_it_so():
    # A [defaults] relaunch held off on a launch that can't act on it: the arm names why.
    left = {"recycle_at_limit": "left-out"}
    assert item(row(recycle_at_limit="off", sources=left, target="terminal",
                    slot=None)) == selfrecycle.SLOT
    assert item(row(recycle_at_limit="off", sources=left)) == selfrecycle.OPTED_OUT



@pytest.mark.parametrize("mark", ["off", "", None])
def test_a_relaunch_launch_with_no_mark_is_armed_and_never_told(mark):
    assert item(row(warn_at=mark), told=False) is None
    assert item(row(warn_at=mark), told=True) == selfrecycle.NO_MARK


# -- what a warning mark is ---------------------------------------------------------------

#: Texts that name no warning mark: out of the percent's range, a number as text, a
#: multiple that is no named mark, a percent past 90.
BAD_MARKS = ("0%", "91%", "30", "3x", "95%")


@pytest.mark.parametrize("mark", ["1x", "1.5x", "2x", "1%", "30%", "90%"])
def test_a_named_mark_or_a_percent_of_the_window_is_a_mark(mark):
    assert selfrecycle.is_mark(mark) is True


@pytest.mark.parametrize("value", [*BAD_MARKS, " 30%", "030%", "off", "", None, 30])
def test_anything_else_is_no_mark(value):
    assert selfrecycle.is_mark(value) is False


def test_a_launch_warned_at_a_percent_can_recycle_itself_and_is_told():
    assert item(row(warn_at="30%"), told=False) is None
    assert item(row(warn_at="30%"), told=True) is None


@pytest.mark.parametrize("mark", BAD_MARKS)
def test_a_launch_warned_at_no_mark_is_armed_and_told_to_set_one(mark):
    assert item(row(warn_at=mark), told=False) is None
    found = selfrecycle.missing_of_row(row(warn_at=mark), slots_here=lambda: True,
                                       told=True)
    assert found.item == selfrecycle.NO_MARK
    assert found.problem == (f"warns at no mark (warn_at {mark}), so nothing tells it when "
                             "to recycle")
    assert found.hint == ("set warn_at to 1x, 1.5x or 2x, or to a percent of the context "
                          "window such as 30%")


def usage_of(monkeypatch, *, interface):
    """usage as old as `interface` (none at all for 0): a load asking more is refused."""
    real = modules.load
    monkeypatch.setattr(modules, "load", lambda name, **kw: (
        SimpleNamespace(ok=False, api=None)
        if name == "usage" and (interface == 0 or kw.get("interface", 1) > interface)
        else real(name, **kw)))


@pytest.mark.parametrize("interface", [19, 0])
def test_an_older_usage_or_none_knows_the_named_marks_alone(monkeypatch, interface):
    usage_of(monkeypatch, interface=interface)
    assert [selfrecycle.is_mark(m) for m in selfrecycle.MARKS] == [True, True, True]
    assert selfrecycle.is_mark("30%") is False
    assert item(row(warn_at="30%")) == selfrecycle.NO_MARK
    assert item(row(warn_at="2x")) is None


def test_a_usage_that_breaks_is_no_mark_and_raises_nothing(monkeypatch):
    def broken(name, **kw):
        raise RuntimeError("usage is broken")

    monkeypatch.setattr(modules, "load", broken)
    assert selfrecycle.is_mark("30%") is False
    assert selfrecycle.is_mark("2x") is True


@pytest.mark.parametrize("value", [*selfrecycle.MARKS, "off", "", None])
def test_the_named_marks_off_and_unset_ask_usage_nothing(monkeypatch, value):
    from moxi_launcher import catalog

    asked = []
    real = modules.load

    def load(name, **kw):
        if name == "usage" and kw.get("interface") == catalog.MARK_USAGE_INTERFACE:
            asked.append(kw)
        return real(name, **kw)

    monkeypatch.setattr(modules, "load", load)
    assert selfrecycle.is_mark(value) is (value in selfrecycle.MARKS)
    item(row(warn_at=value))
    assert asked == []
