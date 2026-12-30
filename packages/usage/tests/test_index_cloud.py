"""The cloud lane: sessions' stored copies of cloud Claude Code sessions, counted as a
local session is, each request once, a copy's request yielding to any other lane's file,
under the project its folder gives, with no account. After every pass a test makes, the
stored claims agree with the `claimed` view."""

import json
import os
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi_dev.testing import toml_string

import moxi.store
from moxi_sessions import api as sessions
from moxi_usage import accounts, cli, doctor, index, reports, store

from conftest import write_config

ClaudeTranscript = sessions.testing.ClaudeTranscript
usage = sessions.testing.usage

NOW = 1793400000.0
#: The cloud session's own id, the id a hand teleport's transcript keeps.
CLOUD_KEY = "session_0123456789abcdefABCDEF"
SESSION = "0190b000-0000-7000-8000-0000000000c1"
LOCAL = "0190b000-0000-7000-8000-0000000000d2"


class Readings:
    def add_codex(self, records, *, now, env=None, source_root=None,
                  usage_account_id=None):
        return len(list(records))

    def prune(self, *, now, env=None):
        return 0


class Projects:
    """Stands for projects' API: `for_path` answers from a table of roots."""

    class Unreadable(Exception):
        pass

    class Project:
        def __init__(self, key):
            self.key = key

    def __init__(self, roots):
        self.roots = dict(roots)

    def for_path(self, path):
        for root, key in self.roots.items():
            if path == root or path.startswith(root.rstrip(os.sep) + os.sep):
                return self.Project(key)
        return None


def run(**kw):
    kw.setdefault("projects", None)
    kw.setdefault("now", NOW)
    kw.setdefault("workers", 1)
    result = index.pass_(readings=Readings(), **kw)
    conn = store.connect()
    try:
        assert store.check(conn) == []
    finally:
        conn.close()
    return result


def rows(sql, *args):
    conn = store.connect()
    try:
        return [dict(row) for row in conn.execute(sql, args)]
    finally:
        conn.close()


def won_by_lane():
    """Each lane's claimed output tokens."""
    return {row["lane"]: row["output"] for row in rows(
        "SELECT f.lane, sum(r.output) AS output FROM requests r JOIN files f "
        "ON f.id = r.file_id WHERE r.won = 1 GROUP BY f.lane")}


def store_id():
    return sessions.cloud.store_id(CLOUD_KEY)


def work_dir(tmp_path, name):
    path = tmp_path / name
    path.mkdir(parents=True, exist_ok=True)
    return str(path)


def copy(cwd, *, start=1_793_300_000.0, extra=0, requests=("req_one", "req_two")):
    """sessions' stored copy of the cloud session, its lines naming `cwd`: one answer per
    request id, then `extra` answers of the copy's own."""
    t = ClaudeTranscript(sessions.cloud.store_root(), session_id=store_id(),
                         project=sessions.cloud.STORE_PROJECT, cwd=cwd, start=start)
    for n, request_id in enumerate(requests):
        t.user(f"go {n}")
        t.assistant("done", usage=usage(output=10 + n), request_id=request_id)
    for n in range(extra):
        t.user(f"more {n}")
        t.assistant("more", usage=usage(output=1000), request_id=f"req_copy_{n}")
    return t


def hand(cwd, *, start=1_793_300_500.0, session=SESSION, requests=("req_one", "req_two")):
    """A transcript a person brought to this machine by hand: the same answers."""
    t = ClaudeTranscript(sessions.root("claude"), session_id=session, cwd=cwd, start=start)
    for n, request_id in enumerate(requests):
        t.user(f"go {n}")
        t.assistant("done", usage=usage(output=10 + n), request_id=request_id)
    return t


def implicit_claude():
    return next(lane for lane in index.configured_lanes() if lane.id == "claude")


# --- the lane -------------------------------------------------------------------------------

def test_the_cloud_lane_is_there_only_while_the_store_is(tmp_path):
    before = [lane.id for lane in index.configured_lanes()]
    assert index.CLOUD not in before
    result = run()
    assert index.CLOUD not in result.lanes

    sessions.cloud.store_dir(make=True)
    lanes = index.configured_lanes()
    cloud = next(lane for lane in lanes if lane.id == index.CLOUD)
    assert [lane.id for lane in lanes if lane.id != index.CLOUD] == before
    assert (cloud.harness, cloud.rank, cloud.usage_account_id) == (
        "claude", index.CLOUD_RANK, None)
    assert cloud.root == cloud.source_root == accounts.normalize(
        sessions.cloud.store_root())
    result = run()
    assert result.lanes[index.CLOUD]["state"] == index.ONLINE


def test_no_cloud_lane_with_a_sessions_that_does_not_offer_its_interface(monkeypatch):
    from moxi import modules

    sessions.cloud.store_dir(make=True)
    copy("/w").write()
    real = modules.load

    def load(name, *, interface=None):
        if name == "sessions" and interface is not None and interface >= 18:
            return SimpleNamespace(ok=False, api=None, reason="offers interfaces 2 to 17")
        return real(name, interface=interface)

    monkeypatch.setattr(modules, "load", load)
    assert index.CLOUD not in [lane.id for lane in index.configured_lanes()]
    result = run()
    assert index.CLOUD not in result.lanes and result.read == 0


# --- counted once, and the copy yields ------------------------------------------------------

def account_figures():
    """The implicit Claude account's figures over every request of the tests."""
    found = reports.account_sums(implicit_claude().usage_account_id,
                                 [(0.0, 2_000_000_000.0)])
    return found[0]


@pytest.mark.parametrize("first", ["copy", "hand"])
def test_a_copy_and_a_hand_teleport_count_once_in_the_hand_copys_file(tmp_path, first):
    """The store's copy is the larger file and starts first, and still each request it
    shares with the hand teleport counts once, in the hand copy's file, whichever is read
    first; the copy's own requests count in it. The account's figures don't move."""
    work = work_dir(tmp_path, "work")
    sessions.cloud.store_dir(make=True)
    run()
    empty = account_figures()
    stored, brought = copy(work, extra=3), hand(work)
    if first == "copy":
        stored.write()
        run()
        assert won_by_lane() == {index.CLOUD: 10 + 11 + 3000}
        brought.write()
        before = None
    else:
        brought.write()
        run()
        before = account_figures()
        stored.write()
    run()
    sizes = {row["lane"]: row for row in rows("SELECT lane, size, first_ts FROM files")}
    assert sizes[index.CLOUD]["size"] > sizes["claude"]["size"]
    assert sizes[index.CLOUD]["first_ts"] < sizes["claude"]["first_ts"]
    assert won_by_lane() == {"claude": 10 + 11, index.CLOUD: 3000}
    after = account_figures()
    assert after["requests"] == 2 and after["output"] == 21
    if before is not None:
        assert after == before
    assert empty["requests"] == 0
    assert rows("SELECT usage_account_id FROM files WHERE lane = ?", index.CLOUD) == [
        {"usage_account_id": None}]


def test_an_archives_file_counts_a_request_before_the_copy(tmp_path):
    """Against an archive's file too, the copy yields: its file is larger and earlier."""
    work = work_dir(tmp_path, "work")
    archive = tmp_path / "old-machine"
    old = ClaudeTranscript(archive / "projects", session_id=SESSION, cwd=work,
                           start=1_793_301_000.0)
    for n, request_id in enumerate(("req_one", "req_two")):
        old.user(f"go {n}")
        old.assistant("done", usage=usage(output=10 + n), request_id=request_id)
    old.write()
    write_config(f'[[claude.archive_roots]]\npath = {toml_string(archive)}\nid = "old"\n')
    sessions.cloud.store_dir(make=True)
    copy(work, extra=2).write()
    run()
    assert won_by_lane() == {"archive:old": 21, index.CLOUD: 2000}
    ranks = {row["lane"]: row["rank"] for row in rows("SELECT lane, rank FROM files")}
    assert ranks == {index.CLOUD: index.CLOUD_RANK, "archive:old": index.ARCHIVE_RANK}


def test_a_copy_is_in_the_day_model_session_and_project_reports(tmp_path):
    work = work_dir(tmp_path, "work")
    sessions.cloud.store_dir(make=True)
    copy(work).write()
    run(projects=Projects({work: "acme"}))
    conn = store.connect()
    try:
        daily = reports.daily(conn, tz="UTC")
        models = reports.models_report(conn, tz="UTC")
        found = reports.sessions(conn, tz="UTC")
        by_project = reports.projects(conn, tz="UTC")
    finally:
        conn.close()
    assert daily.total["output"] == models.total["output"] == 21
    assert [(row["session_id"], row["output"]) for row in found.rows] == [(store_id(), 21)]
    assert found.rows[0]["project"] == "acme"
    assert [(row["project"], row["output"]) for row in by_project.rows] == [("acme", 21)]


# --- the two rules of this lane alone -------------------------------------------------------

def project_of(lane):
    return [(row["cwd"], row["project"]) for row in rows(
        "SELECT cwd, project FROM files WHERE lane = ?", lane)]


def test_a_changed_cwd_moves_a_copy_and_never_a_local_session(tmp_path):
    one, two = work_dir(tmp_path, "one"), work_dir(tmp_path, "two")
    projects = Projects({one: "first", two: "second"})
    sessions.cloud.store_dir(make=True)
    copy(one).write()
    hand(one, session=LOCAL, requests=("req_local",)).write()
    run(projects=projects)
    assert project_of(index.CLOUD) == [(one, "first")]
    assert project_of("claude") == [(one, "first")]

    # sessions found the checkout elsewhere, and the person moved the local work too
    copy(two).write()
    hand(two, session=LOCAL, requests=("req_local", "req_later")).write()
    run(projects=projects)
    assert project_of(index.CLOUD) == [(two, "second")]
    assert project_of("claude") == [(two, "first")]
    conn = store.connect()
    try:
        by_project = reports.projects(conn, tz="UTC")
    finally:
        conn.close()
    assert sorted((row["project"], row["output"]) for row in by_project.rows) == [
        ("first", 10 + 11), ("second", 10 + 11)]


def doctor_index():
    """doctor's `index` row for the index as the last pass left it."""
    found = doctor.open_index()
    try:
        return doctor.index_row(found, now=NOW)
    finally:
        found.close()


def test_an_empty_store_is_an_answer_and_a_failed_listing_deletes_nothing(
        tmp_path, monkeypatch):
    """The store's folder stays when its last copy goes: the copy's tokens go with it,
    nothing is held and doctor warns of nothing. A store that can't be listed keeps
    them. Another lane that lists nothing still holds its rows."""
    work = work_dir(tmp_path, "work")
    sessions.cloud.store_dir(make=True)
    stored = copy(work)
    stored.write()
    local = hand(work, session=LOCAL, requests=("req_local",))
    local.write()
    run()
    assert won_by_lane() == {index.CLOUD: 21, "claude": 10}

    # a listing that failed: the copy's rows are held and still counted
    real = index._list

    def failing(api, lane):
        if lane.id == index.CLOUD:
            return api.Listing("claude", lane.root, ok=False, reason="no answer")
        return real(api, lane)

    with monkeypatch.context() as patched:
        patched.setattr(index, "_list", failing)
        result = run()
    assert result.lanes[index.CLOUD]["state"] == index.OFFLINE
    assert result.lanes[index.CLOUD]["held"] == 1
    assert won_by_lane() == {index.CLOUD: 21, "claude": 10}

    # the copy removed, its folder left: an empty listing that worked
    os.remove(stored.path)
    assert sessions.cloud.store_dir().is_dir()
    result = run()
    state = result.lanes[index.CLOUD]
    assert (state["state"], state["held"], state["reason"]) == (index.ONLINE, 0, None)
    assert result.deleted == 1 and rows("SELECT held FROM files WHERE held IS NOT NULL") == []
    assert won_by_lane() == {"claude": 10}
    assert doctor_index().state == "ok"

    # every other lane keeps today's rule: an empty listing holds its rows
    os.remove(local.path)
    result = run()
    assert result.lanes["claude"]["state"] == index.HELD
    assert won_by_lane() == {"claude": 10}
    found = doctor_index()
    assert found.state == "warn"
    assert (found.problem, found.fix_words, found.fix_command) == (
        "Some sessions could not be read on the last pass, so their counts are from an "
        "earlier pass",
        "Make each source the detail names readable, then index the sessions again",
        "moxi usage index")


# --- an index made before the cloud lane ----------------------------------------------------

#: The claim's order, the store's steps and the first archive rank before the cloud lane.
OLD_ORDER = "f.first_ts, f.size DESC, f.rank, f.path, f.part, f.id"
OLD_STEPS = 7
OLD_ARCHIVE_RANK = 7


def old_pass(monkeypatch, **kw):
    """A pass as the usage before the cloud lane ran it: its schema, its claim's order,
    its archive ranks and no cloud lane."""
    migrate = store.migrate
    with monkeypatch.context() as old:
        old.setattr(store, "CLAIM_ORDER", OLD_ORDER)
        old.setattr(store, "LOAD_CLAIM_ORDER", "l.copy, l.final DESC, " + OLD_ORDER)
        old.setattr(store, "migrate", lambda conn, **given: migrate(
            conn, steps=store.STEPS[:OLD_STEPS], **given))
        old.setattr(index, "ARCHIVE_RANK", OLD_ARCHIVE_RANK)
        old.setattr(index, "cloud_root", lambda env=None: None)
        return index.pass_(readings=Readings(), projects=None, now=NOW, workers=1, **kw)


def test_an_index_made_before_the_cloud_lane_keeps_its_archives_order(tmp_path, monkeypatch):
    """Two archives holding one session, indexed before the cloud lane: after the first
    pass of today's usage the archives move one rank on, keep their order, and the copy
    of the same session yields to them."""
    work = work_dir(tmp_path, "work")
    one, two = tmp_path / "b-one", tmp_path / "a-two"
    for archive in (one, two):
        old = ClaudeTranscript(archive / "projects", session_id=SESSION, cwd=work)
        old.user("go")
        old.assistant("done", usage=usage(output=10), request_id="req_one")
        old.user("more")
        old.assistant("done", usage=usage(output=11), request_id="req_two")
        old.write()
    write_config(f'[[claude.archive_roots]]\npath = {toml_string(one)}\nid = "one"\n'
                 f'[[claude.archive_roots]]\npath = {toml_string(two)}\nid = "two"\n')
    old_pass(monkeypatch)
    ranks = {row["lane"]: row["rank"] for row in rows("SELECT lane, rank FROM files")}
    assert ranks == {"archive:one": 7, "archive:two": 8}
    assert won_by_lane() == {"archive:one": 21}
    conn = store.connect()
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == OLD_STEPS
    finally:
        conn.close()

    sessions.cloud.store_dir(make=True)
    copy(work, start=1_000.0, extra=1).write()
    result = run()
    assert result.migrated == (OLD_STEPS, store.INDEX_VERSION)
    ranks = {row["lane"]: row["rank"] for row in rows("SELECT lane, rank FROM files")}
    assert ranks == {"archive:one": index.ARCHIVE_RANK, "archive:two": index.ARCHIVE_RANK + 1,
                     index.CLOUD: index.CLOUD_RANK}
    assert won_by_lane() == {"archive:one": 21, index.CLOUD: 1000}


def test_a_copy_indexed_under_an_older_rank_takes_the_lanes_rank(tmp_path, monkeypatch):
    """A copy that is not read again still takes the cloud lane's rank of now, in a pass
    of another lane too, and keeps its claims."""
    copy(work_dir(tmp_path, "w")).write()
    with monkeypatch.context() as old:
        old.setattr(index, "CLOUD_RANK", index.CLOUD_RANK - 1)
        run()
    ranks = "SELECT DISTINCT rank FROM files WHERE lane = ?"
    assert rows(ranks, index.CLOUD) == [{"rank": index.CLOUD_RANK - 1}]
    before = won_by_lane()

    run(lanes=["claude"])
    assert rows(ranks, index.CLOUD) == [{"rank": index.CLOUD_RANK}]
    assert won_by_lane() == before == {index.CLOUD: 21}


def test_the_schema_step_claims_every_key_again(tmp_path):
    """A store whose claims were settled in the order before the cloud lane yields its
    copy's keys to the other lane's file once its schema moves."""
    conn = store.connect()
    try:
        store.migrate(conn, steps=store.STEPS[:OLD_STEPS])
        with moxi.store.transaction(conn):
            ids = {}
            for lane, rank, first in ((index.CLOUD, index.CLOUD_RANK, 1.0),
                                      ("claude", 0, 2.0)):
                ids[lane] = store.upsert_file(conn, lane=lane, path=f"/{lane}/a.jsonl",
                                              touched=set(), harness="claude", rank=rank,
                                              kind="main", read_at=NOW, first_ts=first,
                                              size=10)
            for file_id in ids.values():
                conn.execute("INSERT INTO requests (file_id, key, seq, sidechain, synthetic,"
                             " won) VALUES (?, 7, 1, 0, 0, ?)",
                             (file_id, int(file_id == ids[index.CLOUD])))
        assert store.migrate(conn).after == store.INDEX_VERSION
        assert store.check(conn) == []
        won = conn.execute("SELECT file_id FROM requests WHERE won = 1").fetchall()
        assert [row[0] for row in won] == [ids["claude"]]
    finally:
        conn.close()


# --- the lower bound, said ------------------------------------------------------------------

def listed_with_a_gap():
    """The cloud session in sessions' list, its copy begun after Claude Code compacted
    its start."""
    sessions.cloud.cloud_add(CLOUD_KEY, source="hand", now=NOW)

    def gap(doc):
        entry = doc["sessions"]["claude"][CLOUD_KEY]
        entry["gaps"] = [{"since": None, "until": None,
                          "found_at": sessions.cloud.now_stamp(NOW)}]
    sessions.cloud.change(gap)
    return sessions.cloud.lacks_of(store_id())


def said(capsys, *argv):
    assert cli.main([*argv, "--no-pass"]) == 0
    return capsys.readouterr().out


def test_a_report_that_counts_a_copy_says_once_its_figures_are_a_lower_bound(
        tmp_path, capsys):
    """In sessions' words, once in a report, in its text and in its JSON; a report
    that counts no copy says what it says without one, byte for byte."""
    mine, theirs = work_dir(tmp_path, "mine"), work_dir(tmp_path, "theirs")
    hand(mine, session=LOCAL, requests=("req_local", "req_local_two")).write()
    run()
    kinds = ("daily", "monthly", "sessions", "models", "projects")
    alone = {kind: (said(capsys, kind, "--project", mine),
                    said(capsys, kind, "--project", mine, "--json")) for kind in kinds}
    assert all("lower bound" not in text for text, _ in alone.values())

    sessions.cloud.store_dir(make=True)
    copy(theirs).write()
    lacks = listed_with_a_gap()
    assert len(lacks) == 2 and lacks[1] == sessions.cloud.NO_SUBAGENTS
    run()
    for kind in kinds:
        assert (said(capsys, kind, "--project", mine),
                said(capsys, kind, "--project", mine, "--json")) == alone[kind], kind
        text = said(capsys, kind)
        assert text.count("lower bound:") == 1, kind
        assert "lower bound: these figures count 1 cloud copy" in text
        assert all(text.count(line) == 1 for line in lacks), kind
        answer = json.loads(said(capsys, kind, "--json"))
        assert answer["lower_bound"] == {"copies": 1, "lacks": lacks}
        assert len(answer["rows"]) >= 1
    rows_text = said(capsys, "sessions")
    assert rows_text.count(sessions.cloud.NO_SUBAGENTS) == 1
    # the copy's own session, by its requests, says it too; a local one doesn't
    for argv in (("requests", store_id()), ("terms", "--session", store_id())):
        assert "lower bound:" in said(capsys, *argv)
    assert "lower bound:" not in said(capsys, "requests", LOCAL)
    found = reports.read("session", session=store_id())
    assert found.lower_bound == {"copies": 1, "lacks": lacks}
    assert reports.read("session", session=LOCAL).lower_bound is None
    assert "lower_bound" not in reports.read("session", session=LOCAL).as_dict()


def test_two_copies_are_said_once_with_each_ones_gap(tmp_path, capsys):
    sessions.cloud.store_dir(make=True)
    copy(work_dir(tmp_path, "w")).write()
    other = ClaudeTranscript(sessions.cloud.store_root(), session_id=sessions.cloud.store_id(
        "session_ffffffffffffffff0000"), project=sessions.cloud.STORE_PROJECT, cwd="/w2")
    other.user("go")
    other.assistant("done", usage=usage(output=7), request_id="req_other")
    other.write()
    lacks = listed_with_a_gap()
    run()
    text = said(capsys, "sessions")
    assert text.count("lower bound: these figures count 2 cloud copies") == 1
    assert text.count(sessions.cloud.NO_SUBAGENTS) == 1 and text.count(lacks[0]) == 1
