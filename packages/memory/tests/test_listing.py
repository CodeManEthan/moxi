"""The list of an agent's or a project's past sessions: whose it is, what stays out of it,
who is calling, what it opens, the line kept for each session, and its times over a
made-up history."""

import json
import os
import subprocess
import sys
import threading
import time

import moxi.paths
import pytest
from moxi import modules, store
from moxi_dev.testing import PROC_WAIT_S, timed_slack
from moxi_sessions import api as sessions

from moxi_memory import cli, clock, index, links, listener, listing, settings, state, table

#: The ask itself, which the `comms` fixture replaces with one that waits longer.
ASK_CALLER = listing.ask_caller
#: What a list says first where comms gives no name.
NO_NAME = ("comms gives no name for this session, so this is project shop (--agent NAME "
           "lists an agent's)")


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
    """Install a fake comms link, waited for a minute, so a busy machine makes no name
    late; returns a setter."""
    monkeypatch.setattr(listing, "ask_caller", lambda: ASK_CALLER(timeout_s=60))

    def use(fake):
        monkeypatch.setattr(links, "session_names", lambda: links.Link(links.READY, fake))
        return fake
    return use


@pytest.fixture
def claim(monkeypatch):
    """comms' own claim holder, on its real socket with no daemon, holding `planner@shop`
    for this process and those it starts."""
    claimhold = pytest.importorskip("moxi_comms.claimhold")
    membership = pytest.importorskip("moxi_comms.membership")
    paths = pytest.importorskip("moxi_comms.paths")
    monkeypatch.setattr(listing, "ask_caller", lambda: ASK_CALLER(timeout_s=60))
    held = claimhold.ClaimHolder(kind="codex", key="memory-list",
                                 socket_path=paths.claim_socket("memory-list"),
                                 roots=[membership.root_of(os.getpid())])
    held.start_launch({"name": "planner", "scope": "shop", "qualified": "planner@shop"})
    held.listen()
    held.bound({})
    monkeypatch.setenv(claimhold.CLAIM_SOCKET_ENV, str(held.socket_path))
    yield held
    held.close()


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
    assert (got.total, got.is_total_capped) == (2, False)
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
    assert got.note == NO_NAME


def test_without_comms_the_caller_has_no_name(monkeypatch, conn, shop):
    monkeypatch.setattr(links, "session_names",
                        lambda: links.Link(links.NONE, reason="comms is not installed"))
    listed(conn, "claude", "s1")
    got = listing.read(cwd=shop)
    assert ids(got) == ["s1"]
    assert got.note == NO_NAME


def test_a_comms_that_cant_be_asked_is_said_not_taken_for_no_name(monkeypatch, conn, shop):
    listed(conn, "claude", "s1")
    monkeypatch.setattr(links, "session_names",
                        lambda: links.Link(links.FAILING, reason="loading comms failed"))
    got = listing.read(cwd=shop)
    assert ids(got) == ["s1"]
    assert got.note == ("comms couldn't give your name (loading comms failed), so this is "
                        "project shop (--agent NAME lists an agent's)")


@pytest.mark.parametrize("lose", [
    lambda held: held.went_offline(), lambda held: held.close(remove_file=False)],
    ids=["offline", "gone"])
def test_a_caller_whose_adapter_cant_give_its_name_is_not_told_it_has_none(claim, conn, shop,
                                                                           lose):
    listed(conn, "claude", "mine", identity="planner@shop", newest=2.0)
    listed(conn, "claude", "other", identity="builder", newest=1.0)
    got = listing.read(cwd=shop)
    assert (ids(got), got.agent, got.note) == (["mine"], "planner@shop", "")
    lose(claim)
    got = listing.read(cwd=shop)
    assert (ids(got), got.agent, got.project) == (["mine", "other"], None, "shop")
    assert got.note == NO_NAME


# -- the way to comms --------------------------------------------------------------------

@pytest.fixture
def light(monkeypatch):
    """The installed comms as these tests make it: `light(target)` has it offer that
    target in memory's group (None for no entry), under the interfaces given. The whole
    comms, asked for the name, answers `builder`."""
    whole = FakeComms("builder")
    monkeypatch.setattr(links, "comms", lambda: links.Link(links.READY, whole))
    monkeypatch.setattr(listing, "ask_caller", lambda: ASK_CALLER(timeout_s=60))

    def use(target, interfaces=(links.COMMS_INTERFACE,)):
        entries = [] if target is None else [modules.Extension(
            module="comms", name="comms", target=target, distribution="moxi-comms")]
        monkeypatch.setattr(modules, "announced", lambda name: modules.Found(
            name=name, state=modules.PRESENT, interfaces=frozenset(interfaces)))
        monkeypatch.setattr(modules, "extensions", lambda group, *, module=None: (
            entries if (group, module) == (links.SESSION_NAMES_GROUP, "comms") else []))
        return whole
    return use


def test_the_name_comes_from_the_entry_comms_offers_memory(light, monkeypatch):
    monkeypatch.setattr(sys.modules[__name__], "LIGHT", FakeComms("planner", "now"),
                        raising=False)
    whole = light(f"{__name__}:LIGHT")
    assert listing.ask_caller() == listing.Caller("planner", "now")
    assert whole.asked == []


def test_a_comms_that_offers_no_entry_is_asked_whole(light):
    whole = light(None)
    assert listing.ask_caller().name == "builder"
    assert whole.asked[0] == "caller_identity"


def test_a_comms_without_memorys_interface_is_not_asked_through_its_entry(light):
    light("no_such_module", interfaces=())
    assert listing.ask_caller().name == "builder"


def test_an_entry_that_fails_to_load_is_said_and_the_list_goes_on(light, conn, shop):
    listed(conn, "claude", "s1")
    whole = light("no_such_module_of_comms")
    got = listing.read(cwd=shop)
    assert ids(got) == ["s1"] and whole.asked == []
    assert got.note == (
        "comms couldn't give your name (loading no_such_module_of_comms failed: "
        "ModuleNotFoundError: No module named 'no_such_module_of_comms'), so this is "
        "project shop (--agent NAME lists an agent's)")


def test_the_installed_comms_gives_the_name_without_its_api(claim):
    pytest.importorskip("moxi_comms.session_names")
    code = ("import sys\n"
            "from moxi_memory import listing\n"
            "print(listing.ask_caller(timeout_s=60).name, 'moxi_comms.api' in sys.modules)")
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                          timeout=PROC_WAIT_S)
    assert (done.returncode, done.stdout.split()) == (0, ["planner@shop", "False"]), done.stderr


def test_no_name_and_no_project_names_both_options(comms, conn, tmp_path):
    comms(FakeComms(None))
    with pytest.raises(listing.NobodyNamed) as refused:
        listing.read(cwd=tmp_path.anchor)
    assert str(refused.value) == ("comms gives no name for this session, and this folder is "
                                  "in no project; give --agent NAME or --project LABEL")


# -- the wait for comms ------------------------------------------------------------------

def test_a_name_that_comes_too_late_is_said_to_be_late(comms, conn, shop, monkeypatch):
    held = threading.Event()
    comms(FakeComms("planner", "now", name_waits=held))
    monkeypatch.setattr(listing, "ask_caller", lambda: ASK_CALLER(timeout_s=0.05))
    listed(conn, "claude", "s1", identity="planner")
    try:
        with pytest.raises(listing.NameLate, match="didn't come in time; try again"):
            listing.read(cwd=shop)
    finally:
        held.set()


def test_the_wait_for_comms_is_the_lists_own_and_leaves_the_start_lists_theirs():
    assert listing.CALLER_WAIT_S == 0.75
    assert ASK_CALLER.__kwdefaults__ == {"timeout_s": 0.75}
    assert listener.IDENTITY_WAIT == 0.5


def test_a_live_session_id_that_is_late_or_fails_leaves_nothing_out(comms):
    held = threading.Event()
    comms(FakeComms("planner", "now", id_waits=held))
    try:
        assert ASK_CALLER(timeout_s=2) == listing.Caller("planner")
    finally:
        held.set()
    comms(FakeComms("planner", id_fails=RuntimeError("the daemon is offline")))
    assert ASK_CALLER(timeout_s=60) == listing.Caller("planner")
    comms(FakeComms("planner", None))
    assert ASK_CALLER(timeout_s=60) == listing.Caller("planner")
    comms(FakeComms("planner", "now"))
    assert ASK_CALLER(timeout_s=60) == listing.Caller("planner", "now")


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
    assert (got.total, got.is_total_capped) == (5, True)
    assert listing.lines(got)[-1] == "the newest 2 of 5 or more (--limit for more)"
    got = listing.read(agent="planner", limit=7)
    assert (got.total, got.is_total_capped) == (8, True)
    got = listing.read(agent="planner", limit=8)
    assert (len(got.rows), got.total, got.is_total_capped) == (8, 8, False)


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
    assert sessions.save_description("claude", "s1", "Moved the checkout form.") is True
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
        assert listing.read_descriptions([("claude", "s1")], timeout_s=PROC_WAIT_S) == {
            ("claude", "s1"): "Moved the checkout form."}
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
        NO_NAME,
        "no past sessions in project shop"]


# -- the command -------------------------------------------------------------------------

def command(capsys, *argv):
    code = cli.main(["list", *argv], prog="moxi memory")
    out, err = capsys.readouterr()
    return code, out, err


def test_the_command_lists_the_callers_own_and_exits_0(capsys, comms, conn):
    comms(FakeComms("planner", "now"))
    for n in range(3):
        listed(conn, "claude", f"s{n}", identity="planner", newest=float(n))
    listed(conn, "claude", "now", identity="planner", newest=9.0)
    code, out, err = command(capsys, "--limit", "2")
    assert (code, err) == (0, "")
    assert out.splitlines() == [f"{clock.show(2.0)}  claude  s2",
                                f"{clock.show(1.0)}  claude  s1",
                                "the newest 2 of 3 (--limit for more)"]


def test_the_command_lists_another_agent_and_a_project(capsys, conn):
    listed(conn, "claude", "s1", identity="planner")
    at = clock.show(1000.0)
    assert command(capsys, "--agent", "planner") == (0, f"{at}  claude  s1\n", "")
    assert command(capsys, "--project", "shop") == (0, f"{at}  claude  s1  planner\n", "")
    assert command(capsys, "--agent", "nobody") == (0, "no past sessions of nobody\n", "")


def test_the_commands_json(capsys, comms, conn, shop, monkeypatch):
    monkeypatch.chdir(shop)
    listed(conn, "codex", "s1", identity="planner", newest=1_700_000_000.0)
    row = {"harness": "codex", "session_id": "s1", "time": 1_700_000_000.0,
           "at": "2023-11-14T22:13:20Z", "agent": "planner", "description": None}
    code, out, _ = command(capsys, "--agent", "planner", "--json")
    assert code == 0 and json.loads(out) == {
        "agent": "planner", "project": None, "sessions": [row], "total": 1,
        "is_total_capped": False, "notes": []}
    comms(FakeComms(None))
    code, out, _ = command(capsys, "--json")
    assert code == 0 and json.loads(out) == {
        "agent": None, "project": "shop", "sessions": [row], "total": 1,
        "is_total_capped": False,
        "notes": [NO_NAME]}


@pytest.mark.parametrize("raised, kind, code", [
    (listing.NameLate, "name-late", 1), (listing.TableMissing, "missing", 1),
    (listing.TableUnreadable, "unreadable", 1), (listing.NobodyNamed, "nobody-named", 2)])
def test_a_refused_list_says_why_and_exits_by_its_kind(capsys, monkeypatch, raised, kind,
                                                       code):
    def refuse(**kwargs):
        raise raised("why it is")

    monkeypatch.setattr(listing, "read", refuse)
    assert command(capsys) == (code, "", "moxi memory list: why it is\n")
    got, out, err = command(capsys, "--json")
    assert got == code and json.loads(out) == {"error": kind, "message": "why it is"}
    assert err == "moxi memory list: why it is\n"


@pytest.mark.parametrize("argv", [
    ["--agent", "planner", "--project", "shop"], ["--agent", ""], ["--project", " "],
    ["--limit", "0"], ["planner"]])
def test_bad_arguments_exit_2(capsys, argv):
    code, out, _ = command(capsys, *argv)
    assert (code, out) == (2, "")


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
    assert (len(got.rows), got.total, got.is_total_capped) == (20, listing.COUNT_CAP, True)
    assert took < READS_MS * timed_slack(), took


#: What the whole command may take to show a list of it, its process included.
COMMAND_S = 1.0
#: What it may take to say that a name is late: its whole wait, and the rest of the command.
LATE_S = listing.CALLER_WAIT_S + 0.75


@pytest.fixture
def run_command(shop, tmp_path, monkeypatch, timed_reading):
    """`moxi memory list` as a whole process, from its start to its exit, with byte code
    there as in an install: a first run, not measured, writes it. Returns a function that
    gives the second run and its seconds, reported against `limit_s`."""
    monkeypatch.delenv("PYTHONDONTWRITEBYTECODE", raising=False)
    monkeypatch.setenv("PYTHONPYCACHEPREFIX", str(tmp_path / "pycache"))

    def run(*argv):
        return subprocess.run([str(moxi.paths.script("moxi")), "memory", "list", *argv],
                              cwd=shop, capture_output=True, text=True,
                              timeout=PROC_WAIT_S)

    def timed(*argv, limit_s=COMMAND_S):
        run(*argv)
        began = time.perf_counter()
        done = run(*argv)
        took = time.perf_counter() - began
        timed_reading(took, limit_s, "s")
        return done, took
    return timed


@pytest.mark.timed
@pytest.mark.parametrize("argv", [["--agent", "planner"], []], ids=["agent", "caller"])
def test_the_command_answers_over_a_long_history_in_time(history, argv, run_command):
    """With no option the command also loads comms, where it is installed, and asks it for
    a name this process lacks."""
    done, took = run_command(*argv)
    assert done.returncode == 0, done.stderr
    assert done.stdout.splitlines()[-1] == "the newest 20 of 1000 or more (--limit for more)"
    assert took < COMMAND_S * timed_slack(), took


@pytest.mark.timed
def test_the_command_says_a_name_is_late_in_time(history, claim, run_command):
    """An adapter that takes the ask and never answers costs the command its whole wait."""
    with claim.lock:
        done, took = run_command(limit_s=LATE_S)
    assert (done.returncode, done.stdout) == (1, ""), done.stderr
    assert "your name didn't come in time" in done.stderr
    assert took < LATE_S * timed_slack(), took


# -- the lines ---------------------------------------------------------------------------

class FakeSessions:
    """sessions' `descriptions`: `answer` for every ask, after `release` is set when one
    is given, or raising `raises`."""

    def __init__(self, answer=None, *, release=None, raises=None):
        self.answer = answer or {}
        self.release = release
        self.raises = raises
        self.asked = []

    def descriptions(self, keys, *, timeout_s):
        self.asked.append(list(keys))
        if self.release is not None:
            self.release.wait(60)
        if self.raises is not None:
            raise self.raises
        return dict(self.answer)


@pytest.fixture
def fake_sessions(monkeypatch):
    """Make `moxi.modules.load` give `fake` as sessions' API; returns a setter."""
    real = modules.load

    def use(fake):
        found = type("Found", (), {"api": fake, "state": "ok", "reason": ""})()
        monkeypatch.setattr(modules, "load", lambda name, *, interface=None: (
            found if name == "sessions" else real(name, interface=interface)))
        return fake
    return use


def reading_ends():
    from moxi_dev.testing import wait_for

    wait_for(lambda: not listing._READING.locked(), timeout=PROC_WAIT_S,
             what="the read of the lines to end")


#: How long an ask of the lines may take over its own wait.
LINES_SLACK_S = 0.5


@pytest.mark.parametrize("case", ["slow", "raises", "nothing", "not-a-mapping"])
def test_lines_that_are_late_fail_or_are_none_give_nothing_within_the_wait(
        fake_sessions, case):
    release = threading.Event()
    fake = fake_sessions({
        "slow": FakeSessions({("claude", "s1"): "late"}, release=release),
        "raises": FakeSessions(raises=RuntimeError("broken")),
        "nothing": FakeSessions({}),
        "not-a-mapping": FakeSessions(["not", "a", "mapping"]),
    }[case])
    began = time.monotonic()
    try:
        assert listing.read_descriptions([("claude", "s1")], timeout_s=0.1) == {}
        assert time.monotonic() - began < 0.1 + LINES_SLACK_S
    finally:
        release.set()
    reading_ends()
    assert fake.asked == [[("claude", "s1")]]


def test_an_older_sessions_gives_no_lines(conn):
    from memory_old_sessions import announcement

    listed(conn, "claude", "s1", identity="planner")
    assert sessions.save_description("claude", "s1", "Moved the checkout form.") is True
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(announcement, "INTERFACES", frozenset(range(2, 22)))
        modules.reset()
        try:
            assert listing.read_descriptions([("claude", "s1")], timeout_s=PROC_WAIT_S) == {}
            assert listing.lines(listing.read(agent="planner"), {})[0].endswith("s1")
        finally:
            modules.reset()
    modules.reset()
    assert listing.read_descriptions([("claude", "s1")], timeout_s=PROC_WAIT_S) == {
        ("claude", "s1"): "Moved the checkout form."}


def test_no_pairs_or_no_time_asks_nothing(fake_sessions):
    fake = fake_sessions(FakeSessions({("claude", "s1"): "a line"}))
    assert listing.read_descriptions([], timeout_s=1.0) == {}
    assert listing.read_descriptions([("claude", "s1")], timeout_s=0) == {}
    assert listing.read_descriptions([("claude", "s1")], timeout_s=-1.0) == {}
    assert fake.asked == []


def test_a_second_ask_while_the_first_read_runs_starts_none_and_one_after_it_does(
        fake_sessions):
    release = threading.Event()
    fake = fake_sessions(FakeSessions({("claude", "s1"): "a line", ("x", "y"): "not asked"},
                                      release=release))
    try:
        assert listing.read_descriptions([("claude", "s1")], timeout_s=0.05) == {}
        began = time.monotonic()
        assert listing.read_descriptions([("claude", "s1")], timeout_s=5.0) == {}
        assert time.monotonic() - began < LINES_SLACK_S
        assert fake.asked == [[("claude", "s1")]]
    finally:
        release.set()
    reading_ends()
    fake.release = None
    assert listing.read_descriptions([("claude", "s1"), ("claude", "s1")],
                                     timeout_s=PROC_WAIT_S) == {("claude", "s1"): "a line"}
    assert fake.asked == [[("claude", "s1")], [("claude", "s1")]]


def test_the_command_ends_each_row_with_its_line_for_the_caller_an_agent_and_a_project(
        capsys, comms, conn):
    comms(FakeComms("planner", "now"))
    listed(conn, "claude", "s1", identity="planner", newest=2.0)
    listed(conn, "codex", "s2", identity="planner", newest=1.0)
    at1, at2 = clock.show(2.0), clock.show(1.0)
    width = max(len(at1), len(at2))
    plain = {"caller": [f"{at1:<{width}}  claude  s1", f"{at2:<{width}}  codex   s2"],
             "agent": [f"{at1:<{width}}  claude  s1", f"{at2:<{width}}  codex   s2"],
             "project": [f"{at1:<{width}}  claude  s1  planner",
                         f"{at2:<{width}}  codex   s2  planner"]}
    argv = {"caller": [], "agent": ["--agent", "planner"], "project": ["--project", "shop"]}
    for whose in argv:
        code, out, err = command(capsys, *argv[whose])
        assert (code, out.splitlines(), err) == (0, plain[whose], "")
    assert sessions.save_description("codex", "s2", "Moved the checkout form.") is True
    for whose in argv:
        code, out, err = command(capsys, *argv[whose])
        assert (code, err) == (0, "")
        assert out.splitlines() == [plain[whose][0],
                                    f"{plain[whose][1]}  Moved the checkout form."]
        code, out, _ = command(capsys, *argv[whose], "--json")
        assert code == 0
        assert [row["description"] for row in json.loads(out)["sessions"]] == [
            None, "Moved the checkout form."]


def test_the_command_lists_without_lines_that_come_late(capsys, comms, conn,
                                                        fake_sessions):
    release = threading.Event()
    fake_sessions(FakeSessions({("claude", "s1"): "late"}, release=release))
    listed(conn, "claude", "s1", identity="planner")
    try:
        began = time.monotonic()
        code, out, _ = command(capsys, "--agent", "planner", "--json")
        took = time.monotonic() - began
    finally:
        release.set()
    reading_ends()
    assert code == 0 and json.loads(out)["sessions"][0]["description"] is None
    assert listing.DESCRIPTIONS_WAIT_S <= took < listing.DESCRIPTIONS_WAIT_S + LINES_SLACK_S
