"""The board's kept rows: each names every answer its making used, a row is made again
only when one of them differs, and the board after each kind of change equals the one a
new board makes from nothing."""

from __future__ import annotations

import gc
import json
import os
import sys
import threading
import weakref
from pathlib import Path

import page_kit
import pytest
from page_kit import append
from test_page_gather_work import NEEDING, TALLY, Clock, fresh, rich  # noqa: F401

from moxi_rounds import folders, kept_rows, log, opening, switches
from moxi_rounds import state as states

ph = pytest.importorskip("moxi_rounds.pagehandlers")

BUSY = page_kit.BUSY
SMALL = page_kit.SMALL
#: A second round that needs tally's B1 and cites its ruling, as `needing` does.
ALSO = "kestrel/also-needing"


@pytest.fixture
def kit(rich):
    """`rich`, with a second round that shares `needing`'s read of tally."""
    opening.open_round(ALSO, description="another round that needs tally",
                       by="planner")
    page_kit.design(rich / "also-needing", ALSO,
                    page_kit.stage("B1") + f'needs = ["{TALLY}:B1"]\n'
                    + f'[[trace]]\nid = "{TALLY}:C1"\nas = "carried"\n')
    return rich


def _plain(value: dict) -> dict:
    return {key: one for key, one in value.items() if key not in ("read_at", "mark")}


def _same(board_: ph.Board, clock: Clock, made: list | None = None) -> dict:
    """The kept board's value, asserted equal to a new board's made now; the rows the
    new board makes are left out of `made`."""
    kept = board_.current()
    assert kept["state"] == "up", kept
    had = None if made is None else len(made)
    new = ph.Board(clock=Clock()).current()
    if made is not None:
        del made[had:]
    assert _plain(kept) == _plain(new)
    return kept


@pytest.fixture
def made(monkeypatch):
    """The rounds whose row a gather made, in order."""
    names: list[str] = []
    real = kept_rows.make

    def make(name, *args, **kwargs):
        names.append(name)
        return real(name, *args, **kwargs)

    monkeypatch.setattr(kept_rows, "make", make)
    return names


# -- nothing used goes unrecorded --------------------------------------------------------

def test_every_file_a_row_read_is_on_its_list(kit, monkeypatch):
    """Each file opened, and each folder listed, while a row is made is on that row's
    list, also when it was read once for several rows."""
    opened: dict[str, set[str]] = {}
    lock = threading.Lock()
    rounds_dir = str(kit.parent)

    def hook(event, args):
        found = kept_rows.current()
        if found is None or event not in ("open", "os.listdir", "os.scandir"):
            return
        given = args[0] if args else None
        if not isinstance(given, (str, bytes, os.PathLike)):
            return
        path = os.path.abspath(os.fsdecode(given))
        if path.startswith(rounds_dir):
            with lock:
                opened.setdefault(id(found), set()).add(path)

    sys.addaudithook(hook)
    recorders: dict[int, kept_rows.Recorder] = {}
    real = kept_rows.Recorder.__init__

    def init(self):
        real(self)
        recorders[id(self)] = self

    monkeypatch.setattr(kept_rows.Recorder, "__init__", init)
    board_ = ph.Board(clock=Clock())
    assert board_.current()["state"] == "up"
    assert opened
    for key, paths in opened.items():
        listed = {one[1] for one in recorders[key].answers()
                  if one[0] in (kept_rows.FILE, kept_rows.DIR)}
        assert paths <= listed, paths - listed
    tally_log = str(log.round_log(kit / "tally"))
    for name in (NEEDING, ALSO):
        assert tally_log in {one[1] for one in board_.rows[name].answers}


def test_a_file_read_once_for_two_rows_makes_both_again(kit, made):
    board_ = ph.Board(clock=Clock())
    board_.current()
    made.clear()
    append(kit / "tally", "finish.done", stage="B1")
    _same(board_, Clock(), made)
    assert {NEEDING, ALSO, TALLY} <= set(made)


def test_a_design_written_where_none_was_gives_a_new_board_s(kit, made):
    board_ = ph.Board(clock=Clock())
    board_.current()
    made.clear()
    _design(kit, "ledger", page_kit.FRESH)
    _same(board_, Clock(), made)
    assert page_kit.FRESH in made


def _design(kit, slug: str, name: str) -> None:
    import design_kit

    page_kit.design(kit / slug, name, page_kit.stage("B1"))
    text = (kit / slug / "design.md").read_text(encoding="utf-8")
    (kit / slug / "design.md").write_text(design_kit.with_round_line(text),
                                          encoding="utf-8")


# -- the same board after each kind of change --------------------------------------------

def _module_says(monkeypatch, fresh, text: str) -> None:  # noqa: F811
    def show(module):
        fresh.append(module)
        return text

    monkeypatch.setattr(switches, "_show_module", show)


CHANGES = {
    "round's log": lambda kit, mp: page_kit.asking.ask(page_kit.FRESH, "Which?",
                                                       by="scout", origin="comms:1"),
    "project's log": lambda kit, mp: page_kit.asking.ask("kestrel", "Which repo?",
                                                         by="scout", origin="comms:1"),
    "design": lambda kit, mp: (kit / "needing" / "design.md").write_text(
        (kit / "needing" / "design.md").read_text(encoding="utf-8") + "\nMore.\n",
        encoding="utf-8"),
    "config": lambda kit, mp: page_kit.write_config(page_kit.CONFIG + "\n# changed\n"),
    "needed round's finish": lambda kit, mp: append(kit / "tally", "finish.done",
                                                    stage="B1"),
    "another round's close": lambda kit, mp: append(kit / "ledger", "round.closed"),
    "claim in another round": lambda kit, mp: append(
        kit / "tally", "build.claimed", stage="B1", build="00112233445566fe",
        role="builder", harness="claude", session="S1", act="A1"),
}


@pytest.mark.parametrize("change", sorted(CHANGES))
def test_the_board_after_a_change_is_a_new_board_s(kit, monkeypatch, change):
    clock = Clock()
    board_ = ph.Board(clock=clock)
    _same(board_, clock)
    CHANGES[change](kit, monkeypatch)
    _same(board_, clock)


def test_the_board_after_the_project_s_lead_or_place_changed_is_a_new_board_s(
        kit, monkeypatch):
    clock = Clock()
    board_ = ph.Board(clock=clock)
    _same(board_, clock)
    real_home, real_root = folders._home, folders._root

    def home(project, settings):
        found = real_home(project, settings)
        return folders.Home(found.project, found.rounds_dir, "lead-2")

    # The projects list is no file of the token's: a gather reads it at the git pass.
    monkeypatch.setattr(folders, "_home", home)
    clock.now_s += ph.GIT_PASS_S
    assert {one["lead"]["name"] for one in _same(board_, clock)["rounds"]
            if one["lead"]["from"] == "project"} == {"lead-2"}
    moved = Path.home() / "moved"
    moved.mkdir()
    monkeypatch.setattr(folders, "_root", lambda project: (
        (project, moved) if project == "osprey" else real_root(project)))
    clock.now_s += ph.GIT_PASS_S
    _same(board_, clock)


def test_git_and_the_settings_are_asked_again_on_a_git_pass(kit, monkeypatch, fresh,
                                                            made):  # noqa: F811
    clock = Clock()
    board_ = ph.Board(clock=clock)
    _same(board_, clock)
    made.clear()
    clock.now_s += ph.GIT_PASS_S
    _same(board_, clock, made)
    assert made == []
    root = folders.root("osprey")[1]
    page_kit.git(root, "switch", "-q", "branch-b1")
    page_kit.commit(root, "more")
    page_kit.git(root, "switch", "-q", "main")
    clock.now_s += ph.GIT_PASS_S
    _same(board_, clock, made)
    assert made == [SMALL]
    made.clear()
    for needs in ("lead", "operator"):
        _module_says(monkeypatch, fresh, json.dumps([
            {"name": "a.one", "value": needs == "lead", "declared": True}]))
        clock.now_s += ph.GIT_PASS_S
        _same(board_, clock, made)


def test_midnight_reaches_no_row(kit, monkeypatch, made):
    board_ = ph.Board(clock=Clock())
    first = board_.current()
    made.clear()
    real = log.stamp
    monkeypatch.setattr(log, "stamp", lambda when_s=None: real(
        when_s if when_s is not None else __import__("time").time() + 7 * 86400))
    board_.gathers = 0
    board_.git_at = -1e9
    second = board_.current()
    assert made == []
    assert [one for one in second["rounds"]] == [one for one in first["rounds"]]


# -- what is made and what is kept -------------------------------------------------------

def test_one_changed_log_makes_one_row(kit, made):
    board_ = ph.Board(clock=Clock())
    board_.current()
    made.clear()
    page_kit.asking.ask(page_kit.FRESH, "Which?", by="scout", origin="comms:1")
    board_.current()
    assert made == [page_kit.FRESH]


def test_no_fold_of_a_log_is_alive_after_a_gather(kit, monkeypatch):
    folds: list[weakref.ref] = []
    real = states.fold

    def fold(*args, **kwargs):
        found = real(*args, **kwargs)
        folds.append(weakref.ref(found))
        return found

    monkeypatch.setattr(states, "fold", fold)
    board_ = ph.Board(clock=Clock())
    board_.current()
    gc.collect()
    assert folds
    assert [one for one in folds if one() is not None] == []
