"""The index: the rows a write leaves, a rebuild from the logs, reads that write nothing,
and the notice a log changed outside this machine carries."""

from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path

import pytest
from moxi import times as moxi_times

from moxi_rounds import folders, index, log, paths, write
from moxi_rounds.errors import NoLog, Unreadable

OPENED = {"description": "a placeholder round", "flow": "fix",
          "steps": [{"step": "build", "by": "builder"}]}
SHOWN = {"ids": ["S1"], "record": "comms:12"}
AT = "2026-01-02T03:04:05Z"


@pytest.fixture
def home(tmp_path) -> folders.Home:
    """The project `proj-a` with a rounds folder of the test's own, made and empty."""
    rounds_dir = tmp_path / "rounds"
    rounds_dir.mkdir()
    return folders.Home("proj-a", rounds_dir)


def where(home, slug=None) -> write.Where:
    return write.Where(home.project, home.rounds_dir, slug)


def open_round(home, slug="a-round", flow="fix") -> write.Where:
    """Open a round through the write path, as a verb would."""
    home.round_dir(slug).mkdir()
    write.record(where(home, slug), by="planner", opens=True, at=AT,
                 event=lambda view, result: write.Entry("round.opened",
                                                        {**OPENED, "flow": flow}))
    return where(home, slug)


def finish(at: write.Where, stage="B1") -> None:
    write.record(at, by="planner", at=AT, event=lambda view, result: write.Entry(
        "finish.done", {"stage": stage, "tip": "0" * 40}))


def show(home) -> None:
    write.record(where(home), by="planner", at=AT, event=lambda view, result:
                 write.Entry("ruling.shown", SHOWN, log=write.PROJECT))


def rows(*, times: bool = True) -> dict[str, list[tuple]]:
    """Every row of the index, by table; without `times`, all but when each was made."""
    conn = sqlite3.connect(paths.index_file())
    try:
        logs = "project, slug, path, length, sha256, readable, derived, changed_since"
        return {
            "logs": conn.execute(f"SELECT {logs}{', seen_at' if times else ''} FROM logs "
                                 "ORDER BY project, slug").fetchall(),
            "rounds": conn.execute("SELECT * FROM rounds ORDER BY project, slug").fetchall(),
            "items": conn.execute("SELECT * FROM items ORDER BY project, slug, position")
                         .fetchall(),
            "landings": conn.execute("SELECT * FROM landings "
                                     "ORDER BY project, slug, position").fetchall()}
    finally:
        conn.close()


def seen_at(slug="a-round") -> str:
    conn = sqlite3.connect(paths.index_file())
    try:
        return conn.execute("SELECT seen_at FROM logs WHERE slug = ?", (slug,)).fetchone()[0]
    finally:
        conn.close()


def files(*root_dirs: Path) -> dict[str, tuple[bytes, int]]:
    """Every file under the folders, with its bytes and the time it was last changed."""
    return {str(path): (path.read_bytes(), path.stat().st_mtime_ns)
            for root_dir in root_dirs for path in sorted(root_dir.rglob("*")) if path.is_file()}


@pytest.fixture(autouse=True)
def kinds_of_their_own(monkeypatch):
    """These tests are of how the index keeps and reads rows, with kinds of their
    own: the step a round is at, which every open round has, is left out of them."""
    monkeypatch.delitem(index.ITEMS, index.STEP)


def stages_done(folded):
    """A stand-in kind of item: each finished stage, with its tip."""
    return [(event["stage"], {"tip": event["tip"], "n": event["n"]})
            for event in folded.history if event["type"] == "finish.done"]


@pytest.fixture
def done_items(monkeypatch):
    monkeypatch.setitem(index.ITEMS, "done", stages_done)


def rewrite_first_line(path: Path) -> None:
    """Change bytes this machine already read, leaving a log that still reads."""
    data = path.read_bytes()
    assert b"planner" in data.split(b"\n")[0]
    path.write_bytes(data.replace(b"planner", b"curator", 1))


# -- what a write leaves -----------------------------------------------------------------

def test_every_write_runs_the_indexs_update():
    assert index.on_append in write.ON_APPEND


def test_no_index_exists_until_something_is_written(home):
    assert not paths.index_file().exists()
    open_round(home)
    assert paths.index_file().is_file()


def test_a_write_leaves_the_rounds_dir_status_and_flow_and_its_logs_digest(home):
    import hashlib

    at = open_round(home, flow="small")
    finish(at)
    data = at.round_log.read_bytes()
    found = rows(times=False)
    assert found["logs"] == [("proj-a", "a-round", str(at.round_log), len(data),
                              hashlib.sha256(data).hexdigest(), 1, index.DERIVED, None)]
    assert found["rounds"] == [("proj-a", "a-round", str(home.rounds_dir / "a-round"), "open",
                                "small", None, None, "a placeholder round")]
    assert found["items"] == []


def hold_the_index() -> sqlite3.Connection:
    """Another connection to the index, holding its write lock until it lets go."""
    holder_conn = sqlite3.connect(paths.index_file(), isolation_level=None)
    holder_conn.execute("BEGIN IMMEDIATE")
    return holder_conn


def finished(at: write.Where) -> write.Written:
    return write.record(at, by="planner", at=AT, event=lambda view, result: write.Entry(
        "finish.done", {"stage": "B1", "tip": "0" * 40}))


def noted_tries(monkeypatch, after_first=None) -> list[float]:
    """The wait of each try the index's update makes, noted as it ends; `after_first` is
    called when the first try has ended, however it ended."""
    tries: list[float] = []
    bring_up = index._bring_up

    def noted(written, *, wait_s):
        tries.append(wait_s)
        try:
            bring_up(written, wait_s=wait_s)
        finally:
            if len(tries) == 1 and after_first is not None:
                after_first()

    monkeypatch.setattr(index, "_bring_up", noted)
    return tries


def test_a_write_that_finds_the_index_locked_tries_once_more_and_brings_it_up(
        home, monkeypatch):
    at = open_round(home)
    monkeypatch.setattr(index, "WRITE_WAIT_S", 0.05)
    holder_conn = hold_the_index()
    tries = noted_tries(monkeypatch, after_first=lambda: holder_conn.execute("ROLLBACK"))
    try:
        written = finished(at)
    finally:
        holder_conn.close()

    assert written.failed == ()
    assert tries == [0.05, index.AGAIN_WAIT_S]
    [found] = rows(times=False)["logs"]
    assert found[3] == len(at.round_log.read_bytes())


def test_a_write_whose_index_stays_locked_warns_in_a_bounded_time(home, monkeypatch,
                                                                    capsys):
    import time

    from moxi_rounds import cli

    at = open_round(home)
    before = rows()
    monkeypatch.setattr(index, "WRITE_WAIT_S", 0.05)
    monkeypatch.setattr(index, "AGAIN_WAIT_S", 0.05)
    tries = noted_tries(monkeypatch)
    holder_conn = hold_the_index()
    started = time.monotonic()
    try:
        written = finished(at)
    finally:
        took_s = time.monotonic() - started
        holder_conn.close()

    assert tries == [0.05, 0.05]
    assert took_s < 3.0
    assert [(callback, str(error)) for callback, error in written.failed] == [
        (index.on_append, "database is locked")]
    assert rows() == before
    cli._warn_of(written.failed, "moxi rounds", "mark")
    assert capsys.readouterr().err == (
        "moxi rounds mark: warning: recorded, but what is kept from the record was not "
        "brought up to date (database is locked); the next command that writes does it "
        "again\n")


def test_the_second_try_waits_less_than_the_first():
    assert 0 < index.AGAIN_WAIT_S <= index.WRITE_WAIT_S


def test_an_index_error_that_is_not_a_lock_is_not_tried_again(home, monkeypatch):
    at = open_round(home)
    tries = noted_tries(monkeypatch)

    def broken(*args, **kwargs):
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(index, "_refresh", broken)
    written = finished(at)

    assert len(tries) == 1
    assert [(callback, str(error)) for callback, error in written.failed] == [
        (index.on_append, "disk I/O error")]


def test_a_write_on_one_round_leaves_the_others_rows_alone(home):
    open_round(home, "a-round")
    other = open_round(home, "b-round")
    before = [row for row in rows()["logs"] if row[1] == "a-round"]
    finish(other)
    assert [row for row in rows()["logs"] if row[1] == "a-round"] == before


def test_a_write_to_a_projects_log_is_indexed_under_the_project_alone(home):
    show(home)
    found = rows()
    assert [(row[0], row[1], row[2]) for row in found["logs"]] == [
        ("proj-a", "", str(log.project_log(home.rounds_dir)))]
    assert found["rounds"] == []


def test_a_rounds_write_that_leaves_the_projects_log_alone_leaves_its_row_alone(home):
    show(home)
    before = rows()["logs"][0]
    log.append(log.project_log(home.rounds_dir), "ruling.shown", SHOWN, by="pilot")
    open_round(home)
    assert rows()["logs"][0] == before


def test_what_a_log_holds_open_is_kept_by_kind_in_the_logs_order(home, done_items):
    at = open_round(home)
    finish(at, "B2")
    finish(at, "B1")
    assert [row[2:] for row in rows()["items"]] == [
        ("done", "B2", 0, '{"n": 2, "tip": "' + "0" * 40 + '"}'),
        ("done", "B1", 1, '{"n": 3, "tip": "' + "0" * 40 + '"}')]
    assert index.read("proj-a", home.rounds_dir, "a-round").items == (
        index.Item("done", "B2", {"tip": "0" * 40, "n": 2}),
        index.Item("done", "B1", {"tip": "0" * 40, "n": 3}))


# -- a rebuild ---------------------------------------------------------------------------

def test_a_rebuilt_index_equals_the_one_the_writes_made(home, done_items):
    at = open_round(home, "a-round")
    finish(at)
    finish(open_round(home, "b-round", flow="full"), "B4")
    show(home)
    written = rows(times=False)
    assert len(written["logs"]) == 3 and len(written["items"]) == 2

    paths.index_file().unlink()
    index.rebuild([home])
    assert rows(times=False) == written
    index.rebuild([home])
    assert rows(times=False) == written


def test_a_rebuild_takes_in_a_round_that_arrived_and_drops_one_that_left(home):
    import shutil

    open_round(home, "a-round")
    open_round(home, "b-round")
    shutil.rmtree(home.rounds_dir / "a-round")
    (home.rounds_dir / "c-round").mkdir()
    log.append(log.round_log(home.rounds_dir / "c-round"), "round.opened", OPENED,
               by="pilot")
    index.rebuild([home])
    assert [row[1] for row in rows()["rounds"]] == ["b-round", "c-round"]
    assert [row[1] for row in rows()["logs"]] == ["b-round", "c-round"]


def test_a_rebuild_drops_the_rows_of_a_project_it_was_not_given(home, tmp_path):
    open_round(home)
    other = folders.Home("proj-b", tmp_path / "other")
    other.rounds_dir.mkdir()
    open_round(other)
    index.rebuild([other])
    assert [row[0] for row in rows()["rounds"]] == ["proj-b"]


# -- reads -------------------------------------------------------------------------------

def test_a_round_is_read_from_its_rows(home):
    at = open_round(home, flow="small")
    assert index.read("proj-a", home.rounds_dir, "a-round") == index.Summary(
        "proj-a", "a-round", home.rounds_dir / "a-round", status="open", flow="small",
        description="a placeholder round")
    # The answer is the row's, not the log's: a row made to differ shows through.
    conn = sqlite3.connect(paths.index_file())
    conn.execute("UPDATE rounds SET flow = 'from-the-row'")
    conn.commit()
    conn.close()
    assert index.read("proj-a", home.rounds_dir, "a-round").flow == "from-the-row"
    assert at.round_log.is_file()


def test_a_stale_row_still_gives_a_right_read_and_nothing_on_disk_changes(
        home, done_items):
    at = open_round(home)
    # Another machine's verb: a line the index here has not seen.
    log.append(at.round_log, "finish.done", {"stage": "B1", "tip": "1" * 40}, by="pilot")
    before = files(home.rounds_dir, paths.data_dir(), paths.state_dir())

    found = index.read("proj-a", home.rounds_dir, "a-round")
    listed = index.rounds("proj-a", home.rounds_dir)
    assert found.items == (index.Item("done", "B1", {"tip": "1" * 40, "n": 2}),)
    assert found.status == "open" and found.notice is None
    assert listed == [found]
    assert index.disagreements([home]) != []
    assert files(home.rounds_dir, paths.data_dir(), paths.state_dir()) == before


def test_a_glance_takes_a_row_whose_log_keeps_its_length_and_reads_the_rounds_asked_whole(
        home, done_items):
    glanced = open_round(home, "a-round")
    asked = open_round(home, "b-round")
    finish(asked)
    rewrite_first_line(glanced.round_log)
    before = files(home.rounds_dir, paths.data_dir(), paths.state_dir())

    seen = index.glance("proj-a", home.rounds_dir,
                        whole=lambda summary: summary.slug == "b-round")

    # The first is given from its row, unread: no items, and its rewrite unseen.
    assert [(one.name, one.status) for one in seen] == [("proj-a/a-round", "open"),
                                                        ("proj-a/b-round", "open")]
    assert seen[0].items == () and seen[0].changed_since is None
    assert seen[1] == index.read("proj-a", home.rounds_dir, "b-round")
    assert seen[1].of("done")
    assert files(home.rounds_dir, paths.data_dir(), paths.state_dir()) == before


def test_a_glance_reads_a_log_whose_length_is_not_its_rows(home, done_items):
    at = open_round(home)
    log.append(at.round_log, "finish.done", {"stage": "B1", "tip": "1" * 40}, by="pilot")

    [seen] = index.glance("proj-a", home.rounds_dir, whole=lambda summary: False)

    assert seen == index.read("proj-a", home.rounds_dir, "a-round")
    assert seen.items == (index.Item("done", "B1", {"tip": "1" * 40, "n": 2}),)


def test_a_glance_with_no_index_answers_from_the_logs(home):
    open_round(home)
    paths.index_file().unlink()

    [seen] = index.glance("proj-a", home.rounds_dir, whole=lambda summary: False)

    assert seen.status == "open" and not paths.index_file().exists()


def test_a_read_with_no_index_answers_from_the_log_and_makes_none(home):
    at = open_round(home)
    paths.index_file().unlink()
    assert index.read("proj-a", home.rounds_dir, "a-round").status == "open"
    assert index.rounds("proj-a", home.rounds_dir)[0].name == "proj-a/a-round"
    assert index.disagreements([home]) == []
    assert not paths.index_file().exists()
    assert at.round_log.is_file()


def test_a_read_does_not_trust_an_index_of_another_schema(home):
    open_round(home, flow="small")
    conn = sqlite3.connect(paths.index_file())
    conn.execute("UPDATE rounds SET flow = 'from-the-row'")
    conn.execute(f"PRAGMA user_version = {len(index.STEPS) + 1}")
    conn.commit()
    conn.close()
    assert index.read("proj-a", home.rounds_dir, "a-round").flow == "small"


def test_an_index_of_the_first_schema_is_brought_up_by_the_next_write(home):
    from moxi import store

    paths.index_file().parent.mkdir(parents=True, exist_ok=True)
    conn = store.connect(paths.index_file())
    store.migrate(conn, index.STEPS[:1])
    conn.close()

    at = open_round(home)
    write.record(at, by="planner", at=AT, event=lambda view, result: write.Entry(
        "round.dropped", {"by": "operator", "record": "comms:30", "questions": {}}))

    conn = sqlite3.connect(paths.index_file())
    assert conn.execute("PRAGMA user_version").fetchone() == (len(index.STEPS),)
    [(status, ended)] = conn.execute("SELECT status, ended FROM rounds").fetchall()
    conn.close()
    assert status == "dropped"
    # This event holds no numbers, so none are kept.
    assert json.loads(ended) == {"how": "dropped", "by": "operator",
                                 "record": "comms:30", "at": AT, "numbers": None}
    assert index.disagreements([home]) == []


def test_a_row_made_before_more_was_derived_is_stale(home, monkeypatch):
    open_round(home)
    monkeypatch.setattr(index, "DERIVED", index.DERIVED + 1)
    monkeypatch.setitem(index.ITEMS, "done", lambda folded: [("B9", {})])
    assert index.read("proj-a", home.rounds_dir, "a-round").items == (
        index.Item("done", "B9", {}),)
    assert [one.problem for one in index.disagreements([home])] == [
        "has a log that changed since the index last read it"]


def test_refreshing_a_round_brings_its_row_up_to_the_log(home, done_items):
    at = open_round(home)
    log.append(at.round_log, "finish.done", {"stage": "B1", "tip": "1" * 40}, by="pilot")
    found = index.refresh("proj-a", home.rounds_dir, "a-round")
    assert found == index.read("proj-a", home.rounds_dir, "a-round")
    assert [row[3] for row in rows()["items"]] == ["B1"]
    assert index.disagreements([home]) == []


def test_the_rounds_of_a_project_are_read_by_slug(home):
    open_round(home, "b-round", flow="small")
    open_round(home, "a-round")
    (home.rounds_dir / "no-log-here").mkdir()
    assert [(one.name, one.flow) for one in index.rounds("proj-a", home.rounds_dir)] == [
        ("proj-a/a-round", "fix"), ("proj-a/b-round", "small")]


def test_a_round_with_no_log_is_not_an_empty_round(home):
    with pytest.raises(NoLog):
        index.read("proj-a", home.rounds_dir, "a-round")
    with pytest.raises(NoLog):
        index.refresh("proj-a", home.rounds_dir, "a-round")


def test_a_project_with_no_log_holds_nothing(home):
    empty = index.Summary("proj-a", None, home.rounds_dir)
    assert index.read("proj-a", home.rounds_dir) == empty
    assert index.refresh("proj-a", home.rounds_dir) == empty
    assert empty.name == "proj-a"


def test_a_projects_own_log_is_read_like_a_rounds(home, monkeypatch):
    monkeypatch.setitem(index.ITEMS, "shown", lambda folded: [
        (ruling, {}) for event in folded.history for ruling in event.get("ids", ())])
    show(home)
    found = index.read("proj-a", home.rounds_dir)
    assert (found.slug, found.log_dir, found.status) == (None, home.rounds_dir, None)
    assert found.items == (index.Item("shown", "S1", {}),)


# -- a log that can't be read ------------------------------------------------------------

@pytest.mark.parametrize("content", [b"", b'{"v":1,"n":1,"at":"2026-01-02T03:04:05Z",'
                                          b'"actor":"pilot","type":"repair"}\n'])
def test_a_log_that_opened_no_round_is_unreadable_and_no_round_with_no_status(
        home, content):
    home.round_dir("a-round").mkdir(parents=True)
    file = log.round_log(home.round_dir("a-round"))
    file.write_bytes(content)

    for found in (index.read("proj-a", home.rounds_dir, "a-round"),
                  index.refresh("proj-a", home.rounds_dir, "a-round"),
                  index.read("proj-a", home.rounds_dir, "a-round"),
                  index.rounds("proj-a", home.rounds_dir)[0]):
        assert isinstance(found.unreadable, Unreadable)
        assert (found.unreadable.file, found.unreadable.line) == (file, 1)
    assert [row[5] for row in rows()["logs"]] == [0]
    # A project's own log opens no round, and is read as it always was.
    log.project_log(home.rounds_dir).write_bytes(content)
    assert index.read("proj-a", home.rounds_dir).unreadable is None


def test_an_unreadable_log_is_shown_as_unreadable_and_not_as_an_empty_round(home):
    at = open_round(home)
    with at.round_log.open("ab") as fh:
        fh.write(b'{"v":1,"n":5,"at":"2026-01-02T03:04:05Z","actor":"pilot",'
                   b'"type":"finish.done"}\n')
    for found in (index.read("proj-a", home.rounds_dir, "a-round"),
                  index.refresh("proj-a", home.rounds_dir, "a-round"),
                  index.read("proj-a", home.rounds_dir, "a-round"),
                  index.rounds("proj-a", home.rounds_dir)[0]):
        assert isinstance(found.unreadable, Unreadable)
        assert (found.unreadable.file, found.unreadable.line) == (at.round_log, 2)
        assert found.status is None and found.name == "proj-a/a-round"
    assert [row[5] for row in rows()["logs"]] == [0]
    assert index.disagreements([home]) == []


# -- changed outside this machine --------------------------------------------------------

def test_lines_appended_elsewhere_are_read_as_events_and_give_no_notice(home, done_items):
    at = open_round(home)
    log.append(at.round_log, "finish.done", {"stage": "B1", "tip": "1" * 40}, by="pilot")
    for found in (index.read("proj-a", home.rounds_dir, "a-round"),
                  index.refresh("proj-a", home.rounds_dir, "a-round"),
                  index.read("proj-a", home.rounds_dir, "a-round")):
        assert found.changed_since is None and found.notice is None
        assert [item.id for item in found.items] == ["B1"]


def test_a_log_whose_earlier_bytes_changed_carries_the_notice_and_is_still_read(home):
    at = open_round(home)
    finish(at)
    last_seen = seen_at()
    rewrite_first_line(at.round_log)
    found = index.read("proj-a", home.rounds_dir, "a-round")
    assert found.notice == (
        f"log changed outside this machine since {moxi_times.moment(last_seen)}")
    assert found.status == "open" and found.unreadable is None


def test_a_log_that_got_shorter_carries_the_notice(home):
    at = open_round(home)
    finish(at)
    last_seen = seen_at()
    first, _rest = at.round_log.read_bytes().split(b"\n", 1)
    at.round_log.write_bytes(first + b"\n")
    found = index.read("proj-a", home.rounds_dir, "a-round")
    assert found.notice == (
        f"log changed outside this machine since {moxi_times.moment(last_seen)}")
    assert found.status == "open"


def test_a_changed_log_that_also_grew_carries_the_notice(home):
    at = open_round(home)
    last_seen = seen_at()
    rewrite_first_line(at.round_log)
    log.append(at.round_log, "finish.done", {"stage": "B1", "tip": "1" * 40}, by="pilot")
    assert index.read("proj-a", home.rounds_dir, "a-round").changed_since == last_seen


def test_the_notice_stays_through_every_read_and_rebuild_until_the_next_write_here(home):
    at = open_round(home)
    last_seen = seen_at()
    rewrite_first_line(at.round_log)
    assert index.refresh("proj-a", home.rounds_dir, "a-round").changed_since == last_seen
    index.rebuild([home])
    # The row now holds the new bytes, and still says since when they are not the old.
    assert index.disagreements([home]) == []
    assert index.read("proj-a", home.rounds_dir, "a-round").changed_since == last_seen
    assert index.rounds("proj-a", home.rounds_dir)[0].notice == (
        f"log changed outside this machine since {moxi_times.moment(last_seen)}")

    finish(at)
    assert index.read("proj-a", home.rounds_dir, "a-round").notice is None
    assert rows()["logs"][0][7] is None


def test_a_write_straight_after_the_change_ends_the_notice(home):
    at = open_round(home)
    rewrite_first_line(at.round_log)
    assert index.read("proj-a", home.rounds_dir, "a-round").notice is not None
    finish(at)
    assert index.read("proj-a", home.rounds_dir, "a-round").notice is None


def test_a_write_that_appends_nothing_keeps_the_notice(home):
    at = open_round(home)
    last_seen = seen_at()
    rewrite_first_line(at.round_log)
    write.record(at, by="planner", event=lambda view, result: None)
    assert index.read("proj-a", home.rounds_dir, "a-round").changed_since == last_seen


def test_a_projects_log_changed_outside_carries_the_notice_too(home):
    show(home)
    last_seen = seen_at("")
    rewrite_first_line(log.project_log(home.rounds_dir))
    assert index.read("proj-a", home.rounds_dir).changed_since == last_seen


# -- whether the index and the logs agree ------------------------------------------------

def test_an_index_the_writes_made_agrees_with_the_logs(home, done_items):
    finish(open_round(home))
    show(home)
    assert index.disagreements([home]) == []


def test_each_way_the_index_and_the_logs_differ_is_named(home):
    import shutil

    open_round(home, "a-round")
    open_round(home, "b-round")
    open_round(home, "c-round")
    open_round(home, "d-round")
    shutil.rmtree(home.rounds_dir / "a-round")
    log.append(log.round_log(home.rounds_dir / "b-round"), "finish.done",
               {"stage": "B1", "tip": "1" * 40}, by="pilot")
    conn = sqlite3.connect(paths.index_file())
    conn.execute("UPDATE rounds SET status = 'closed' WHERE slug = 'c-round'")
    conn.execute("DELETE FROM logs WHERE slug = 'd-round'")
    conn.commit()
    conn.close()
    assert index.disagreements([home]) == [
        index.Disagreement("proj-a/b-round",
                           "has a log that changed since the index last read it"),
        index.Disagreement("proj-a/c-round",
                           "has rows in the index that its log does not give"),
        index.Disagreement("proj-a/d-round", "has a log and no row in the index"),
        index.Disagreement("proj-a/a-round", "has a row in the index and no log")]
    index.rebuild([home])
    assert index.disagreements([home]) == []


def test_only_the_newest_logs_are_compared_whole_when_asked_and_every_one_by_its_bytes(home):
    for age_s, slug in enumerate(("a-round", "b-round", "c-round")):
        open_round(home, slug)
        path = log.round_log(home.rounds_dir / slug)
        os.utime(path, (1_700_000_000 - age_s, 1_700_000_000 - age_s))
    conn = sqlite3.connect(paths.index_file())
    conn.execute("UPDATE rounds SET status = 'closed' WHERE slug IN ('a-round', 'b-round')")
    conn.commit()
    conn.close()

    found = index.compared([home], newest=1)
    assert [one.name for one in found.differ] == ["proj-a/a-round"]
    assert (found.logs, found.whole) == (3, 1)

    path = log.round_log(home.rounds_dir / "c-round")
    log.append(path, "finish.done", {"stage": "B1", "tip": "1" * 40}, by="pilot")
    os.utime(path, (1_600_000_000, 1_600_000_000))
    assert [one.name for one in index.compared([home], newest=1).differ] == [
        "proj-a/a-round", "proj-a/c-round"]
    assert [one.name for one in index.disagreements([home])] == [
        "proj-a/a-round", "proj-a/b-round", "proj-a/c-round"]


def test_the_index_keeps_a_round_s_numbers_and_numbers_it_was_not_given_differ(home):
    at = open_round(home)
    write.record(at, by="planner", at=AT, event=lambda view, result: write.Entry(
        "round.closed", {"numbers": {"folds": 2}}))
    assert index.read("proj-a", home.rounds_dir, "a-round").ended["numbers"] == {"folds": 2}

    conn = sqlite3.connect(paths.index_file())
    conn.execute("UPDATE rounds SET ended = json_set(ended, '$.numbers.folds', 3)")
    conn.commit()
    conn.close()

    assert index.disagreements([home]) == [index.Disagreement(
        "proj-a/a-round", "has rows in the index that its log does not give")]


# -- landings ------------------------------------------------------------------------------

def commission(at: write.Where, stage="B1", *, repo="proj-a", target="main") -> None:
    write.record(at, by="planner", at=AT, event=lambda view, result: write.Entry(
        "build.commissioned", {"stage": stage, "repo": repo, "branch": f"work-{stage}",
                               "base": "a" * 40, "target": target, "builder": "coder"}))


def merged(at: write.Where, stage="B1", *, landing="c" * 40, state="ok",
           kind="merge") -> None:
    write.record(at, by="planner", at=AT, event=lambda view, result: write.Entry(
        "finish.action", {"stage": stage, "tip": "b" * 40, "id": kind, "kind": kind,
                          "state": state, "landing": landing, "target_before": "a" * 40}))


def test_a_finish_s_merge_is_kept_with_its_build_s_repo_and_target(home):
    at = open_round(home)
    commission(at)
    merged(at)
    [row] = rows()["landings"]
    assert row == ("proj-a", "a-round", 0, "B1", 2, 3, "proj-a", "main", "c" * 40,
                   "a" * 40, "b" * 40)
    [landing] = index.read("proj-a", home.rounds_dir, "a-round").landings
    assert (landing.stage, landing.landing, landing.target_before) == (
        "B1", "c" * 40, "a" * 40)


def test_only_a_merge_made_or_found_is_a_landing(home):
    at = open_round(home)
    commission(at)
    merged(at, state="failed", landing="1" * 40)
    merged(at, kind="push", landing="2" * 40)
    merged(at, state="found", landing="3" * 40)
    assert [one.landing for one in index.read("proj-a", home.rounds_dir,
                                              "a-round").landings] == ["3" * 40]


def test_a_landing_stays_after_its_build_is_dropped(home):
    at = open_round(home)
    commission(at)
    merged(at)
    write.record(at, by="planner", at=AT, event=lambda view, result: write.Entry(
        "build.dropped", {"stage": "B1", "by": "operator", "record": "comms:30"}))
    assert len(index.read("proj-a", home.rounds_dir, "a-round").landings) == 1


def test_landings_are_rebuilt_from_the_logs(home):
    at = open_round(home)
    commission(at)
    merged(at)
    written = rows(times=False)
    paths.index_file().unlink()
    index.rebuild([home])
    assert rows(times=False) == written and len(written["landings"]) == 1


def test_the_landings_of_a_repo_and_target_are_read_from_every_round_of_every_project(
        home, tmp_path):
    first = open_round(home, "a-round")
    commission(first)
    merged(first, landing="1" * 40)
    commission(first, "B2", target="release")
    merged(first, "B2", landing="2" * 40)
    other = folders.Home("proj-b", tmp_path / "other")
    other.rounds_dir.mkdir()
    second = open_round(other, "b-round")
    commission(second, "B1")
    merged(second, landing="3" * 40)
    commission(second, "B2", repo="proj-b")
    merged(second, "B2", landing="4" * 40)
    found = index.landings([home, other], repo="proj-a", target="main")
    assert [(one.round, one.landing.landing) for one in found] == [
        ("proj-a/a-round", "1" * 40), ("proj-b/b-round", "3" * 40)]


def test_a_landing_appended_elsewhere_is_read_from_the_log_and_nothing_is_written(home):
    at = open_round(home)
    commission(at)
    log.append(at.round_log, "finish.action",
               {"stage": "B1", "tip": "b" * 40, "id": "merge", "kind": "merge",
                "state": "ok", "landing": "c" * 40, "target_before": "a" * 40},
               by="pilot")
    before = files(home.rounds_dir, paths.data_dir(), paths.state_dir())
    found = index.landings([home], repo="proj-a", target="main")
    assert [one.landing.landing for one in found] == ["c" * 40]
    assert rows()["landings"] == []
    assert files(home.rounds_dir, paths.data_dir(), paths.state_dir()) == before


def test_a_landing_row_the_log_does_not_give_is_a_disagreement(home):
    at = open_round(home)
    commission(at)
    merged(at)
    conn = sqlite3.connect(paths.index_file())
    conn.execute("UPDATE landings SET landing = ?", ("d" * 40,))
    conn.commit()
    conn.close()
    assert [one.problem for one in index.disagreements([home])] == [
        "has rows in the index that its log does not give"]


# -- the round's own lead ----------------------------------------------------------------

def test_a_rounds_row_keeps_its_own_lead(home):
    open_round(home)
    write.record(where(home, "a-round"), by="planner",
                 event=lambda view, result: write.Entry(
                     "lead.changed", {"lead": "atlas-lead", "was": None}))

    assert rows()["rounds"][0][-2] == "atlas-lead"
    assert index.read("proj-a", home.rounds_dir, "a-round").lead == "atlas-lead"
    assert index.rounds("proj-a", home.rounds_dir)[0].lead == "atlas-lead"


def test_a_row_made_before_the_lead_was_kept_reads_the_lead_from_the_log(home):
    at = open_round(home)
    write.record(at, by="planner",
                 event=lambda view, result: write.Entry(
                     "lead.changed", {"lead": "atlas-lead", "was": None}))
    # As the version before left the row: no lead, made under the count before.
    conn = sqlite3.connect(paths.index_file())
    with conn:
        conn.execute("UPDATE rounds SET lead = NULL")
        conn.execute("UPDATE logs SET derived = ?", (index.DERIVED - 1,))
    conn.close()

    assert index.read("proj-a", home.rounds_dir, "a-round").lead == "atlas-lead"
    assert [one.problem for one in index.disagreements([home])] == [
        "has a log that changed since the index last read it"]


# -- a question's prepared answer --------------------------------------------------------

PREPARED = {"by": "builder-1", "model": "a-model", "recommend": "a", "sure": "low",
            "why": "a guess", "flips": "a reading", "read": ["comms:1234567"],
            "option": [{"key": "a", "costs": "time", "forecloses": "nothing"},
                       {"key": "b", "costs": "more time", "forecloses": "nothing"}]}


def ask_prepared(at: write.Where) -> None:
    write.record(at, by="planner", at=AT, event=lambda view, result: write.Entry(
        "question.asked", {"id": "Q1", "text": "Is it so?", "from": "comms:1",
                           "blocks": "all", "state": "open", "asked_by": "planner",
                           "asked_at": AT, "options": {"a": "yes", "b": "no"}}))
    write.record(at, by="helper", at=AT, event=lambda view, result: write.Entry(
        "question.changed", {"id": "Q1", "prepared": PREPARED}))


def test_a_questions_row_keeps_its_newest_prepared_answer(home):
    ask_prepared(open_round(home))

    [item] = index.read("proj-a", home.rounds_dir, "a-round").items
    prepared = item.body["prepared"]
    assert (prepared["recommend"], prepared["actor"], prepared["at"]) == (
        "a", "helper", AT)
    assert prepared["current"] is True
    assert [one["key"] for one in prepared["options"]] == ["a", "b"]


def test_a_row_made_before_prepared_answers_were_kept_reads_them_from_the_log(home):
    ask_prepared(open_round(home))
    index.read("proj-a", home.rounds_dir, "a-round")
    # As the version before left the row: no answer, made under the count before.
    conn = sqlite3.connect(paths.index_file())
    with conn:
        body = json.loads(conn.execute("SELECT body FROM items").fetchone()[0])
        body.pop("prepared", None)
        conn.execute("UPDATE items SET body = ?", (json.dumps(body),))
        conn.execute("UPDATE logs SET derived = ?", (index.DERIVED - 1,))
    conn.close()

    [item] = index.read("proj-a", home.rounds_dir, "a-round").items
    assert item.body["prepared"]["recommend"] == "a"


# -- what a round opened past the small fixes' list says is broken -------------------------

def test_a_row_made_before_what_is_broken_was_kept_reads_it_from_the_log(home):
    home.round_dir("a-round").mkdir()
    write.record(where(home, "a-round"), by="planner", opens=True, at=AT,
                 event=lambda view, result: write.Entry(
                     "round.opened", {**OPENED, "broken": "data", "proof": "comms:7"}))
    assert [(item.kind, item.body) for item in index.read(
        "proj-a", home.rounds_dir, "a-round").of(index.BROKEN)] == [
        ("broken", {"broken": "data", "proof": "comms:7"})]
    # As the version before left the row: no such item, made under the count before.
    conn = sqlite3.connect(paths.index_file())
    with conn:
        conn.execute("DELETE FROM items WHERE kind = ?", (index.BROKEN,))
        conn.execute("UPDATE logs SET derived = ?", (index.DERIVED - 1,))
    conn.close()

    found = index.read("proj-a", home.rounds_dir, "a-round")

    assert [item.body for item in found.of(index.BROKEN)] == [
        {"broken": "data", "proof": "comms:7"}]
    assert [one.problem for one in index.disagreements([home])] == [
        "has a log that changed since the index last read it"]
