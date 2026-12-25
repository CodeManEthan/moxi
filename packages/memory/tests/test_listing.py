"""The list of an agent's or a project's past sessions: whose it is, what stays out of it,
who is calling, what it opens, and its times over a made-up history."""

import sys
import threading
import time

import pytest
from moxi import store
from moxi_dev.testing import timed_slack
from moxi_sessions import api as sessions

from moxi_memory import clock, index, links, listing, settings, state, table

ME = ("claude", "me")


class FakeComms:
    """comms' two reads. Each `*_waits` is an event its answer waits for."""

    def __init__(self, name=None, session_id=None, *, name_waits=None, id_waits=None,
                 id_fails=None):
        self.name = name
        self.session_id = session_id
        self.name_waits = name_waits
        self.id_waits = id_waits
        self.id_fails = id_fails
        self.asked = []

    def caller_identity(self, env=None):
        self.asked.append("caller_identity")
        if self.name_waits is not None:
            self.name_waits.wait(60)
        return self.name

    def session_of(self, identity, *, timeout_s=10.0):
        self.asked.append(identity)
        if self.id_waits is not None:
            self.id_waits.wait(60)
        if self.id_fails is not None:
            raise self.id_fails
        return self.session_id


@pytest.fixture
def comms(monkeypatch):
    """Install a fake comms link; returns a setter."""
    def use(fake):
        monkeypatch.setattr(links, "comms", lambda: links.Link(links.READY, fake))
        return fake
    return use


@pytest.fixture
def conn():
    c = state.connect()
    yield c
    c.close()


@pytest.fixture
def shop(tmp_path):
    """A project folder whose label is `shop`."""
    shop_dir = tmp_path / "work" / "shop"
    (shop_dir / ".git").mkdir(parents=True)
    return str(shop_dir)


def listed(conn, harness, sid, *, label="shop", identity=None, kind=None, newest=1000.0,
           settled=True):
    """A row as a child leaves it after reading a model answer."""
    table.write_start(conn, harness, sid, label, now=1.0)
    if identity is not None:
        table.write_identity(conn, harness, sid, identity, now=1.0)
    table.write_read(conn, harness, sid, newest=newest, kind=kind, settled=settled, now=2.0)


def ids(got):
    return [row.session_id for row in got.rows]


# -- whose sessions ----------------------------------------------------------------------

def test_the_callers_own_sessions_from_any_project_and_harness_without_the_live_one(
        comms, conn, shop):
    fake = comms(FakeComms("planner@shop", "now"))
    listed(conn, "codex", "older", identity="planner@shop", newest=10.0)
    listed(conn, "claude", "far", identity="planner@shop", label="garden", newest=20.0)
    listed(conn, "codex", "now", identity="planner@shop", newest=30.0)
    listed(conn, "claude", "other", identity="builder", newest=40.0)
    got = listing.read(cwd=shop)
    assert ids(got) == ["far", "older"]
    assert (got.agent, got.project, got.note) == ("planner@shop", None, "")
    assert (got.total, got.total_at_least) == (2, False)
    assert fake.asked == ["caller_identity", "planner@shop"]


def test_scratch_and_fork_launches_and_sessions_with_no_answer_read_stay_out(
        comms, conn, shop):
    comms(FakeComms("planner"))
    listed(conn, "claude", "scratch", identity="planner", kind="scratch")
    listed(conn, "claude", "fork", identity="planner", kind="fork")
    listed(conn, "claude", "unread", identity="planner", settled=False)
    listed(conn, "claude", "seat", identity="planner", kind="seat")
    listed(conn, "claude", "cloud", identity="planner", newest=2000.0)
    table.write_read(conn, "claude", "cloud", newest=2000.0, settled=True, is_cloud=True)
    assert ids(listing.read(cwd=shop)) == ["cloud", "seat"]
    assert ids(listing.read(project="shop")) == ["cloud", "seat"]


def test_a_named_agent_or_project_asks_comms_nothing(comms, conn):
    fake = comms(FakeComms("planner", "now"))
    listed(conn, "claude", "now", identity="planner", newest=2.0)
    listed(conn, "claude", "old", identity="builder", newest=1.0)
    listed(conn, "claude", "far", label="garden", newest=3.0)
    assert ids(listing.read(agent="builder")) == ["old"]
    assert ids(listing.read(agent="planner")) == ["now"]
    got = listing.read(project="shop")
    assert ids(got) == ["now", "old"]
    assert [row.identity for row in got.rows] == ["planner", "builder"]
    assert (got.agent, got.project) == (None, "shop")
    assert fake.asked == []


def test_a_caller_with_no_name_gets_its_project_and_is_told(comms, conn, shop):
    listed(conn, "claude", "s1", identity="builder")
    comms(FakeComms(None))
    got = listing.read(cwd=shop)
    assert ids(got) == ["s1"] and got.project == "shop" and got.agent is None
    assert got.note == "you have no agent name here, so this is project shop"


def test_without_comms_the_caller_has_no_name(monkeypatch, conn, shop):
    monkeypatch.setattr(links, "comms",
                        lambda: links.Link(links.NONE, reason="comms is not installed"))
    listed(conn, "claude", "s1")
    got = listing.read(cwd=shop)
    assert ids(got) == ["s1"]
    assert got.note == "you have no agent name here, so this is project shop"


def test_a_comms_that_cant_be_asked_is_said_not_taken_for_no_name(monkeypatch, conn, shop):
    listed(conn, "claude", "s1")
    monkeypatch.setattr(links, "comms",
                        lambda: links.Link(links.FAILING, reason="loading comms failed"))
    got = listing.read(cwd=shop)
    assert ids(got) == ["s1"]
    assert got.note == ("comms couldn't give your name (loading comms failed), so this is "
                        "project shop")


def test_no_name_and_no_project_names_both_options(comms, conn, tmp_path):
    comms(FakeComms(None))
    with pytest.raises(listing.NobodyNamed, match="--agent NAME or --project LABEL"):
        listing.read(cwd=tmp_path.anchor)


# -- the wait for comms ------------------------------------------------------------------

def test_a_name_that_comes_too_late_is_said_to_be_late(comms, conn, shop, monkeypatch):
    held = threading.Event()
    comms(FakeComms("planner", "now", name_waits=held))
    monkeypatch.setattr(listing, "ask_caller",
                        lambda ask=listing.ask_caller: ask(timeout_s=0.05))
    listed(conn, "claude", "s1", identity="planner")
    try:
        with pytest.raises(listing.NameLate, match="didn't come in time; try again"):
            listing.read(cwd=shop)
    finally:
        held.set()


def test_the_wait_for_comms_is_half_a_second_at_most():
    assert listing.CALLER_WAIT_S == 0.5
    assert listing.ask_caller.__kwdefaults__ == {"timeout_s": 0.5}


def test_a_live_session_id_that_is_late_or_fails_leaves_nothing_out(comms, conn):
    held = threading.Event()
    comms(FakeComms("planner", "now", id_waits=held))
    try:
        assert listing.ask_caller(timeout_s=0.3) == listing.Caller("planner")
    finally:
        held.set()
    comms(FakeComms("planner", id_fails=RuntimeError("the daemon is offline")))
    assert listing.ask_caller(timeout_s=30) == listing.Caller("planner")
    comms(FakeComms("planner", None))
    assert listing.ask_caller(timeout_s=30) == listing.Caller("planner")
    comms(FakeComms("planner", "now"))
    assert listing.ask_caller(timeout_s=30) == listing.Caller("planner", "now")


# -- how many ----------------------------------------------------------------------------

def test_the_limit_is_the_callers_past_the_start_lists_cap(conn):
    for n in range(30):
        listed(conn, "claude", f"s{n:02d}", identity="planner", newest=float(n))
    got = listing.read(agent="planner")
    assert ids(got) == [f"s{n:02d}" for n in range(29, 9, -1)]
    assert (len(got.rows), got.total) == (listing.LIMIT, 30) == (20, 30)
    assert len(listing.read(agent="planner", limit=29).rows) == 29
    assert len(listing.read(agent="planner", limit=10**30).rows) == 30
    assert listing.read(project="shop", limit=1).total == 30


def test_the_count_stops_at_its_cap(conn, monkeypatch):
    monkeypatch.setattr(listing, "COUNT_CAP", 5)
    for n in range(8):
        listed(conn, "claude", f"s{n}", identity="planner", newest=float(n))
    got = listing.read(agent="planner", limit=2)
    assert (got.total, got.total_at_least) == (5, True)
    assert listing.lines(got)[-1] == "the newest 2 of 5 or more (--limit for more)"
    got = listing.read(agent="planner", limit=7)
    assert (got.total, got.total_at_least) == (8, True)
    got = listing.read(agent="planner", limit=8)
    assert (len(got.rows), got.total, got.total_at_least) == (8, 8, False)


# -- the store ---------------------------------------------------------------------------

def test_no_table_yet_and_one_that_cant_be_read_are_told_apart():
    with pytest.raises(listing.TableMissing, match="moxi memory ingest"):
        listing.read(agent="planner")
    assert not state.path().exists()
    state.connect().close()
    for suffix in ("-wal", "-shm"):
        state.path().with_name(state.path().name + suffix).unlink(missing_ok=True)
    state.path().write_bytes(b"not a database " * 200)
    with pytest.raises(listing.TableUnreadable, match="state.db"):
        listing.read(agent="planner")


def test_the_list_is_read_beside_a_held_write_lock(conn):
    listed(conn, "claude", "s1", identity="planner")
    conn.execute("BEGIN IMMEDIATE")
    try:
        assert ids(listing.read(agent="planner")) == ["s1"]
    finally:
        conn.execute("ROLLBACK")


_opened: list[str] | None = None
_hooked = False


def _record_opens(name, args):
    if _opened is not None and name in ("open", "sqlite3.connect", "os.listdir",
                                        "os.scandir") and args:
        _opened.append(str(args[0]))


def test_it_opens_the_session_table_and_no_transcript_and_no_index(comms, conn, shop,
                                                                  monkeypatch):
    global _opened, _hooked
    comms(FakeComms("planner", "now"))
    listed(conn, "claude", "s1", identity="planner")
    roots = [str(sessions.root(harness)) for harness in ("claude", "codex", "opencode")]
    index_dir = str(settings.cache_dir())

    def refuse(*args, **kwargs):
        raise AssertionError("the list opened the index or a transcript")

    for name in ("open_read", "current"):
        monkeypatch.setattr(index, name, refuse)
    for name in ("root", "corpus"):
        monkeypatch.setattr(sessions, name, refuse)
    if not _hooked:
        sys.addaudithook(_record_opens)
        _hooked = True
    _opened = []
    try:
        assert ids(listing.read(cwd=shop)) == ["s1"]
        assert ids(listing.read(project="shop")) == ["s1"]
    finally:
        seen, _opened = _opened, None
    assert any(state.STATE_DB in path for path in seen)
    assert [path for path in seen
            if any(path.startswith(place) for place in (*roots, index_dir))] == []


def test_every_statement_reads_through_its_index(conn, monkeypatch):
    for n in range(4):
        listed(conn, "claude", f"s{n}", identity="planner", newest=float(n))
    ran = []
    opened = store.connect_read_only

    def traced(*args, **kwargs):
        c = opened(*args, **kwargs)
        c.set_trace_callback(ran.append)
        return c

    monkeypatch.setattr(store, "connect_read_only", traced)
    for asked, name in (({"agent": "planner"}, "sessions_by_identity"),
                        ({"project": "shop"}, "sessions_by_label")):
        ran.clear()
        listing.read(limit=2, **asked)
        selects = [sql for sql in ran if sql.startswith("SELECT")]
        assert len(selects) == 2, ran
        for sql in selects:
            plan = [row[3] for row in conn.execute("EXPLAIN QUERY PLAN " + sql)]
            assert any(f"USING INDEX {name}" in step for step in plan), plan
            assert not any("TEMP B-TREE" in step or "SCAN sessions" in step
                           for step in plan), plan


# -- the text ----------------------------------------------------------------------------

def test_the_lines_of_an_agents_list_and_of_a_projects(conn):
    listed(conn, "claude", "s1", identity="planner", newest=1_700_000_000.0)
    listed(conn, "opencode", "s22", newest=1_700_050_000.0)
    one, two = clock.show(1_700_000_000.0), clock.show(1_700_050_000.0)
    width = max(len(one), len(two))
    assert listing.lines(listing.read(agent="planner")) == [f"{one}  claude  s1"]
    assert listing.lines(listing.read(project="shop")) == [
        f"{two:<{width}}  opencode  s22  -",
        f"{one:<{width}}  claude    s1   planner"]
    assert listing.lines(listing.read(project="shop", limit=1)) == [
        f"{two}  opencode  s22  -", "the newest 1 of 2 (--limit for more)"]


def test_a_description_ends_its_own_sessions_line(conn):
    listed(conn, "claude", "s1", identity="planner", newest=2.0)
    listed(conn, "codex", "s1", identity="planner", newest=1.0)
    got = listing.lines(listing.read(agent="planner"),
                        {("codex", "s1"): "Moved the checkout form."})
    assert got[0].endswith("claude  s1")
    assert got[1].endswith("codex   s1  Moved the checkout form.")


def test_an_empty_list_says_whose_it_is(comms, conn, shop):
    assert listing.lines(listing.read(agent="planner")) == ["no past sessions of planner"]
    comms(FakeComms(None))
    assert listing.lines(listing.read(cwd=shop)) == [
        "you have no agent name here, so this is project shop",
        "no past sessions in project shop"]


# -- a long history ----------------------------------------------------------------------

#: How many sessions the made-up history holds, all of one project and half of one agent.
HISTORY = 200_000
#: What the table reads of one list may take over it.
READS_MS = 50


@pytest.fixture
def history(conn):
    with store.transaction(conn):
        conn.executemany(
            "INSERT INTO sessions (harness, session_id, identity, label, settled, newest, "
            "written) VALUES ('claude', ?, ?, 'shop', 1, ?, 1)",
            ((f"{n * 2654435761 % 2**32:08x}-{n:08x}", "planner" if n % 2 else None,
              float(n)) for n in range(HISTORY)))


@pytest.mark.timed
@pytest.mark.parametrize("asked", [{"agent": "planner"}, {"project": "shop"}],
                         ids=["agent", "project"])
def test_the_table_reads_of_a_long_history_in_time(history, asked, timed_reading):
    began = time.perf_counter()
    got = listing.read(**asked)
    took = (time.perf_counter() - began) * 1000
    timed_reading(took, READS_MS, "ms")
    assert (len(got.rows), got.total, got.total_at_least) == (20, listing.COUNT_CAP, True)
    assert took < READS_MS * timed_slack(), took
