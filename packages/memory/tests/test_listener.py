"""The listeners: the start line, the reminder, the ingest trigger, and the start lists
with the agent's kept lines, their deadline, their caps and the late identity."""

import os
import threading
import time

import moxi_turns as turns
import pytest
from moxi_dev.testing import PROC_WAIT_S, timed_slack, wait_for

from moxi_memory import (clock, index, links, listener, listeners, settings, start, state,
                         table)

HARNESSES = ("claude", "codex", "opencode")
LINE_WITH_LABEL = (
    "memory: `moxi memory search \"<words>\"` searches past sessions in every project "
    "(`--project shop` for this one). `moxi memory list` lists your own, newest first. "
    "`moxi sessions read <session>` shows part of one. Search when the task needs "
    "something from an earlier session.")
LINE_WITHOUT_LABEL = (
    "memory: `moxi memory search \"<words>\"` searches past sessions in every project. "
    "`moxi memory list` lists your own, newest first. `moxi sessions read <session>` shows "
    "part of one. Search when the task needs something from an earlier session.")
REMINDER = "memory: search past sessions if this turn needs them."


@pytest.fixture
def shop(tmp_path):
    """A project folder whose label is `shop`."""
    shop_dir = tmp_path / "work" / "shop"
    (shop_dir / ".git").mkdir(parents=True)
    return str(shop_dir)


def event(kind="start", harness="claude", sid="me", cwd=None, env=None):
    return turns.SessionEvent(kind, harness, sid, env=dict(env or {}), cwd=cwd)


class FakeComms:
    def __init__(self, answer=None, delay=0.0, block=None, check=None):
        self.answer = answer
        self.delay = delay
        self.block = block
        self.check = check
        self.asked = []

    def caller_identity(self, env=None):
        self.asked.append(env)
        if self.check is not None:
            self.check()
        if self.block is not None:
            # A blocked ask lasts a minute, past twice every loose bound below.
            self.block.wait(60)
            return None
        if self.delay:
            time.sleep(self.delay)
        return self.answer


@pytest.fixture
def comms(monkeypatch):
    """Install a fake comms link; returns a setter."""
    def use(fake):
        monkeypatch.setattr(links, "comms", lambda: links.Link(links.READY, fake))
        return fake
    return use


@pytest.fixture
def no_comms(monkeypatch):
    monkeypatch.setattr(links, "comms",
                        lambda: links.Link(links.NONE, reason="comms is not installed"))


@pytest.fixture
def conn():
    c = state.connect()
    yield c
    c.close()


def listed(conn, harness, sid, *, label="shop", identity=None, kind=None, newest=1000.0,
           settled=True):
    """A row as a child leaves it after reading a model answer."""
    table.write_start(conn, harness, sid, label, now=1.0)
    if identity is not None:
        table.write_identity(conn, harness, sid, identity, now=1.0)
    table.write_read(conn, harness, sid, newest=newest, kind=kind, settled=settled, now=2.0)


def write_config(text):
    from moxi.paths import Layout

    path = Layout("memory").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def when(newest):
    return clock.show(newest)


# -- the registration ------------------------------------------------------------------

def test_the_four_rows_in_order():
    assert listeners.LISTENERS == (
        (("start",), "moxi_memory.listener:start"),
        (("start",), "moxi_memory.listener:lists"),
        (("prompt",), "moxi_memory.listener:prompt",
         {"wait_ms": "moxi_memory.listeners:prompt_wait_ms"}),
        (("turn", "gone"), "moxi_memory.listener:fire"),
    )
    for row in listeners.LISTENERS:
        target = row[1]
        name = target.split(":")[1]
        assert callable(getattr(listener, name))


def test_the_prompt_bound_is_kept_only_when_a_note_switch_is_set():
    assert listeners.prompt_wait_ms({}) is None
    write_config("[prompt_note]\nidentities = ['seat']\nwait_ms = 900\n")
    assert listeners.prompt_wait_ms({}) == 1400
    assert listeners.kept_prompt_wait_ms() == 1400
    write_config("[prompt_note]\nidentities = []\n")
    assert listeners.prompt_wait_ms({}) is None


def test_the_registration_imports_only_the_standard_library():
    import ast
    import sys

    source = open(listeners.__file__).read()
    names = {alias.name.split(".")[0] for node in ast.walk(ast.parse(source))
             if isinstance(node, (ast.Import, ast.ImportFrom))
             for alias in getattr(node, "names", ())
             if not isinstance(node, ast.ImportFrom) or not node.module}
    names |= {node.module.split(".")[0] for node in ast.walk(ast.parse(source))
              if isinstance(node, ast.ImportFrom) and node.module}
    assert names <= set(sys.stdlib_module_names) | {"__future__"}


# -- the start line and the reminder ------------------------------------------------------

@pytest.mark.parametrize("harness", HARNESSES)
def test_the_start_line_is_the_same_for_every_harness_with_and_without_a_label(harness,
                                                                              shop):
    assert listener.start(event(harness=harness, cwd=shop)) == LINE_WITH_LABEL
    assert listener.start(event(harness=harness, cwd=os.sep)) == LINE_WITHOUT_LABEL


def test_the_start_line_takes_the_work_dir_from_pwd_when_the_event_has_none(shop):
    assert listener.start(event(env={"PWD": shop})) == LINE_WITH_LABEL


def test_a_label_a_shell_would_split_is_quoted():
    assert "(`--project 'my shop'` for this one)" in listener.start_line("my shop")


@pytest.mark.parametrize("harness", HARNESSES)
def test_the_reminder_is_the_same_for_every_harness(harness):
    assert listener.prompt(event("prompt", harness=harness)) == REMINDER


def test_the_reminder_off_sends_nothing():
    write_config("[reminder]\nenabled = false\n")
    assert settings.read()["reminder.enabled"] is False
    assert listener.prompt(event("prompt")) is None


def test_no_answer_opens_the_index(monkeypatch, shop, conn, comms):
    from moxi_sessions import api as sessions

    def refuse(*a, **k):
        raise AssertionError("a listener opened the index")

    for name in ("open_read", "writer", "rebuild_running", "current", "generations"):
        monkeypatch.setattr(index, name, refuse)
    listed(conn, "codex", "other", identity="planner")
    assert sessions.save_description("codex", "other", "Moved the checkout form.") is True
    ev = event(cwd=shop)
    assert listener.start(ev) == LINE_WITH_LABEL
    comms(FakeComms(None))
    assert listener.lists(ev) is not None
    comms(FakeComms("planner"))
    assert listener.lists(ev).endswith("  Moved the checkout form.")
    assert listener.prompt(event("prompt")) == REMINDER
    cache = settings.cache_dir()
    assert not cache.exists() or list(cache.iterdir()) == []


# -- a session refused a command ---------------------------------------------------------

LINE_SEARCH_ONLY = (
    "memory: `moxi memory search \"<words>\"` searches past sessions in every project "
    "(`--project shop` for this one). Search when the task needs something from an "
    "earlier session.")
LINE_READ_ONLY = (
    "memory: `moxi memory list` lists your own, newest first. `moxi sessions read "
    "<session>` shows part of one.")


def refusing(*entries):
    """This process's environment, as a session's whose launch refuses `entries` for a
    child `helper`: memory reads its config through the session's environment."""
    return {**os.environ,
            turns.REFUSE_ENV: turns.refuse_stamp([("helper", list(entries))])}


def test_the_start_line_drops_the_sentences_of_each_refused_command(shop):
    read_refused = refusing("command:moxi sessions read")
    search_refused = refusing("command:moxi memory search")
    assert listener.start(event(cwd=shop, env=read_refused)) == LINE_SEARCH_ONLY
    assert listener.start(event(cwd=shop, env=search_refused)) == LINE_READ_ONLY
    both = refusing("command:moxi memory", "command:moxi sessions read")
    assert listener.start(event(cwd=shop, env=both)) is None


def test_a_stamp_that_refuses_no_command_memory_names_keeps_every_text(shop):
    env = refusing("tool:mcp__memory__search", "command:moxi notes")
    assert listener.start(event(cwd=shop, env=env)) == LINE_WITH_LABEL
    assert listener.prompt(event("prompt", env=env)) == REMINDER


def test_a_refuse_stamp_that_does_not_read_keeps_every_text(shop):
    env = {**os.environ, turns.REFUSE_ENV: "not json"}
    assert listener.start(event(cwd=shop, env=env)) == LINE_WITH_LABEL
    assert listener.prompt(event("prompt", env=env)) == REMINDER


def test_without_turns_nothing_is_refused(monkeypatch, shop):
    import sys

    env = refusing("command:moxi memory search", "command:moxi sessions read")
    # Both events are made first: turns loads SessionEvent on first use, which it can't
    # once moxi_turns is hidden.
    asked, started = event(env=env), event(cwd=shop, env=env)
    monkeypatch.setitem(sys.modules, "moxi_turns", None)
    assert listener.refused(asked, listener.SEARCH_COMMAND) is False
    assert listener.start(started) == LINE_WITH_LABEL


def test_the_reminder_is_silent_only_when_memory_search_is_refused():
    assert listener.prompt(event("prompt", env=refusing("command:moxi memory"))) is None
    read_refused = refusing("command:moxi sessions read")
    assert listener.prompt(event("prompt", env=read_refused)) == REMINDER


def test_lists_are_silent_when_sessions_read_is_refused_and_the_row_is_still_written(
        comms, conn, shop):
    comms(FakeComms("planner@shop"))
    listed(conn, "claude", "own1", identity="planner@shop", newest=2000.0)
    env = refusing("command:moxi sessions read")
    assert listener.lists(event(cwd=shop, sid="me", env=env)) is None
    row = table.row(conn, "claude", "me")
    assert row.label == "shop" and row.identity == "planner@shop"
    search_refused = refusing("command:moxi memory search")
    assert listener.lists(event(cwd=shop, sid="me", env=search_refused)) is not None


# -- fire ---------------------------------------------------------------------------------

def test_the_turn_row_only_starts_a_child(monkeypatch):
    spawned = []
    monkeypatch.setattr(start, "spawn", lambda args: spawned.append(args) or 4242)
    assert listener.fire(event("turn", sid="s1")) is None
    assert listener.fire(event("gone", sid="s1")) is None
    assert listener.fire(event("prompt", sid="s1")) is None
    assert spawned == [["--turn", "claude", "s1"], ["--gone", "claude", "s1"]]
    assert not state.path().exists()
    cache = settings.cache_dir()
    assert not cache.exists() or list(cache.iterdir()) == []


# -- a snapshot seat -----------------------------------------------------------------------

def seat_run(name="0123456789ab", launch_id="l1"):
    """A seat's run folder where a snapshot keeps its runs, beside the live runs ledger."""
    from moxi_memory import snapshot

    run_dir = snapshot.snapshots_dir() / name / snapshot.RUNS_DIR / launch_id
    run_dir.mkdir(parents=True)
    return run_dir


def seat_event(kind, run_dir, sid="s1", harness="claude"):
    return event(kind, harness=harness, sid=sid, env={"MOXI_MEMORY_SNAPSHOT": str(run_dir)})


def ledger_lines():
    import json

    from moxi_memory import snapshot

    path = snapshot.ledger_path()
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def test_in_a_snapshot_seat_a_turn_starts_no_ingest_and_the_session_is_recorded(
        monkeypatch):
    from moxi_memory import snapshot

    spawned = []
    monkeypatch.setattr(start, "spawn", lambda args: spawned.append(args) or 4242)
    run_dir = seat_run()
    before = time.time()
    assert listener.fire(seat_event("turn", run_dir)) is None
    assert listener.fire(seat_event("gone", run_dir)) is None
    assert spawned == []
    [line] = ledger_lines()
    assert line["session"] == "s1" and line["harness"] == "claude"
    assert line["snapshot"] == "0123456789ab" and line["run"] == "l1"
    assert before <= line["at"] <= time.time()
    assert snapshot.ledger_sessions() == ("s1",)
    if os.name == "posix":                           # Windows keeps no POSIX mode bits
        assert snapshot.ledger_path().stat().st_mode & 0o777 == 0o600


def test_a_seat_start_records_the_session_once_and_still_answers(monkeypatch, shop):
    monkeypatch.setattr(start, "spawn", lambda args: 4242)
    run_dir = seat_run()
    started = event("start", sid="s1", cwd=shop,
                    env={"MOXI_MEMORY_SNAPSHOT": str(run_dir)})
    assert listener.start(started) == LINE_WITH_LABEL
    assert listener.start(started) == LINE_WITH_LABEL
    listener.fire(seat_event("turn", run_dir))
    # A clear gives the seat a new session id, which is recorded too.
    listener.start(seat_event("start", run_dir, sid="s2", harness="codex"))
    assert [(line["session"], line["harness"]) for line in ledger_lines()] == [
        ("s1", "claude"), ("s2", "codex")]


def test_every_seat_of_every_snapshot_writes_the_one_ledger(monkeypatch):
    monkeypatch.setattr(start, "spawn", lambda args: 4242)
    listener.fire(seat_event("turn", seat_run("aaaaaaaaaaaa", "x"), sid="a"))
    listener.fire(seat_event("turn", seat_run("bbbbbbbbbbbb", "y"), sid="b"))
    assert [(line["snapshot"], line["run"]) for line in ledger_lines()] == [
        ("aaaaaaaaaaaa", "x"), ("bbbbbbbbbbbb", "y")]


def test_outside_a_seat_nothing_is_recorded(monkeypatch, shop):
    spawned = []
    monkeypatch.setattr(start, "spawn", lambda args: spawned.append(args) or 4242)
    listener.start(event("start", cwd=shop))
    listener.fire(event("turn", sid="s1"))
    assert spawned == [["--turn", "claude", "s1"]]
    assert ledger_lines() == []


def test_a_seat_whose_run_dir_is_no_run_starts_no_ingest_and_breaks_nothing(
        monkeypatch, tmp_path, caplog):
    spawned = []
    monkeypatch.setattr(start, "spawn", lambda args: spawned.append(args) or 4242)
    with caplog.at_level("WARNING", logger="moxi.memory"):
        assert listener.fire(seat_event("turn", tmp_path / "elsewhere")) is None
    assert spawned == [] and ledger_lines() == []
    assert "runs ledger" in caplog.text


# -- the lists ------------------------------------------------------------------------------

def test_a_named_session_gets_its_own_five_and_a_nameless_one_its_projects_five(
        comms, conn, shop):
    comms(FakeComms("planner@shop"))
    # Seven of the agent's own sessions, from another project and this one.
    for i in range(7):
        listed(conn, "claude", f"own{i}", identity="planner@shop",
               label="shop" if i in (6, 4) else "elsewhere", newest=2000.0 + i)
    # Seven project sessions run by others or by no one known.
    for i in range(7):
        listed(conn, "codex", f"proj{i}", identity=None if i % 2 else "builder@shop",
               newest=1000.0 + i)
    listed(conn, "claude", "scratchy", identity="planner@shop", kind="scratch",
           newest=9000.0)
    listed(conn, "claude", "me", identity="planner@shop", newest=9999.0)

    text = listener.lists(event(cwd=shop, sid="me"))

    own = [f"- own{i}  {when(2000.0 + i)}" for i in (6, 5, 4, 3, 2)]
    assert text == "\n".join(["your last sessions (planner@shop):", *own])
    assert "scratchy" not in text and "- me " not in text

    comms(FakeComms(None))
    text = listener.lists(event(cwd=shop, sid="me"))
    proj = [f"- own{i}  {when(2000.0 + i)}  planner@shop" for i in (6, 4)]
    proj += [f"- proj{i}  {when(1000.0 + i)}  {'codex' if i % 2 else 'builder@shop'}"
             for i in (6, 5, 4)]
    assert text == "\n".join(["recent sessions in shop:", *proj])
    assert "scratchy" not in text and "- me " not in text
    assert len(text.splitlines()) <= 6 and len(text) <= 1000


def test_a_named_session_gets_no_project_list(comms, conn, shop):
    comms(FakeComms("planner"))
    for i in range(3):
        listed(conn, "claude", f"own{i}", identity="planner", newest=3000.0 + i)
    listed(conn, "claude", "other", identity="builder", newest=100.0)
    text = listener.lists(event(cwd=shop))
    assert text == "\n".join(["your last sessions (planner):",
                              *(f"- own{i}  {when(3000.0 + i)}" for i in (2, 1, 0))])


def test_the_same_qualified_identity_matches_from_another_project_and_no_other_does(
        comms, conn, shop):
    comms(FakeComms("planner@moxi"))
    listed(conn, "claude", "same", identity="planner@moxi", label="far", newest=500.0)
    listed(conn, "claude", "bare", identity="planner", label="far", newest=501.0)
    listed(conn, "claude", "scoped", identity="planner@core", label="far", newest=502.0)
    text = listener.lists(event(cwd=shop))
    assert text == f"your last sessions (planner@moxi):\n- same  {when(500.0)}"


def test_without_comms_only_the_project_list_shows_naming_harnesses(no_comms, conn, shop):
    listed(conn, "codex", "a", identity="planner", newest=10.0)
    listed(conn, "opencode", "b", newest=20.0)
    text = listener.lists(event(cwd=shop))
    assert text == "\n".join(["recent sessions in shop:", f"- b  {when(20.0)}  opencode",
                              f"- a  {when(10.0)}  planner"])
    # The session's row is written, with no identity.
    assert table.row(conn, "claude", "me").identity is None


def test_without_the_launcher_no_session_is_left_out_as_scratch(no_comms, conn, shop):
    # A child that found no launcher interface settles the kind as none.
    listed(conn, "claude", "unknown-kind", kind=None, newest=10.0)
    listed(conn, "claude", "project-kind", kind="project", newest=11.0)
    listed(conn, "claude", "seat-kind", kind="seat", newest=12.0)
    text = listener.lists(event(cwd=shop))
    for sid in ("unknown-kind", "project-kind", "seat-kind"):
        assert f"- {sid} " in text


def test_an_agent_with_no_session_of_its_own_gets_no_list_at_all(comms, conn, shop):
    comms(FakeComms("planner"))
    assert listener.lists(event(cwd=shop)) is None
    listed(conn, "claude", "p", newest=10.0)
    assert listener.lists(event(cwd=shop)) is None
    table.write_late_identity(conn, "claude", "p", "builder")
    listed(conn, "claude", "own", identity="planner", label="far", newest=11.0)
    assert listener.lists(event(cwd=shop)) == (
        f"your last sessions (planner):\n- own  {when(11.0)}")
    comms(FakeComms(None))
    assert listener.lists(event(cwd=shop)) == (
        f"recent sessions in shop:\n- p  {when(10.0)}  builder")


def test_a_session_with_no_label_gets_no_project_list(no_comms, conn):
    listed(conn, "claude", "p", label=None)
    assert listener.lists(event(cwd=os.sep)) is None


# -- settled kinds ----------------------------------------------------------------------------

def test_a_session_the_listener_wrote_but_no_child_read_is_in_no_list(comms, conn, shop):
    comms(FakeComms("planner"))
    # Another session started beside this one: its own listener wrote its row first.
    assert listener.lists(event(cwd=shop, sid="scratch-launch")) is None
    assert table.row(conn, "claude", "scratch-launch").identity == "planner"
    assert listener.lists(event(cwd=shop, sid="me")) is None
    # ... and after this session's queries, the same.
    assert listener.lists(event(cwd=shop, sid="later")) is None
    assert listener.lists(event(cwd=shop, sid="me")) is None


def test_after_a_child_read_none_is_listed_and_scratch_is_not(no_comms, conn, shop):
    listed(conn, "claude", "none-kind", kind=None, newest=10.0)
    listed(conn, "claude", "scratch-kind", kind="scratch", newest=11.0)
    listed(conn, "claude", "unsettled", kind=None, settled=False, newest=12.0)
    text = listener.lists(event(cwd=shop))
    assert "none-kind" in text
    assert "scratch-kind" not in text and "unsettled" not in text


# -- the deadline -------------------------------------------------------------------------------

def test_the_row_is_written_before_the_identity_is_asked(comms, conn, shop):
    seen = []

    def look():
        c = state.connect()
        seen.append(table.row(c, "claude", "me"))
        c.close()

    comms(FakeComms("planner", check=look))
    listener.lists(event(cwd=shop))
    assert seen and seen[0] is not None and seen[0].label == "shop"
    assert seen[0].identity is None
    assert table.row(conn, "claude", "me").identity == "planner"


# Each hang guard below is checked twice. The land-check test keeps every behaviour
# assertion and holds the time to `LOOSE` times the tight bound, with no factor: a guard
# that never fired fails it, and load alone doesn't. Its `_in_time` twin is `timed`, holds
# the tight bound times `timed_slack()`, and reports its reading.
LOOSE = 5


def _late_identity(comms, conn, shop) -> float:
    """Ask for the lists while comms answers the identity after `IDENTITY_WAIT` and the
    row holds none: no list comes, and the identity is written when it comes."""
    fake = comms(FakeComms("planner", delay=0.8))
    listed(conn, "claude", "own", identity="planner", label="far", newest=11.0)
    listed(conn, "codex", "p", newest=10.0)
    began = time.monotonic()
    text = listener.lists(event(cwd=shop, env={"MOXI_COMMS_CLAIM": "x"}))
    took = time.monotonic() - began
    assert text is None
    assert fake.asked == [{"MOXI_COMMS_CLAIM": "x"}]
    wait_for(lambda: table.row(conn, "claude", "me").identity == "planner",
             timeout=PROC_WAIT_S)
    return took


def test_a_late_identity_and_none_in_the_row_show_no_list_and_it_is_written_when_it_comes(
        comms, conn, shop):
    took = _late_identity(comms, conn, shop)
    assert took < LOOSE * listener.DEADLINE, took


@pytest.mark.timed
def test_a_late_identity_and_none_in_the_row_show_no_list_in_time(
        comms, conn, shop, timed_reading):
    took = _late_identity(comms, conn, shop)
    timed_reading(took, listener.DEADLINE, "s")
    assert took < listener.DEADLINE * timed_slack(), took


def _claim_never_answers(comms, conn, shop) -> float:
    """Ask for the lists while comms never answers the identity and the row holds none:
    no list comes, and the identity is never written."""
    hung = threading.Event()
    comms(FakeComms("planner", block=hung))
    listed(conn, "codex", "p", newest=10.0)
    began = time.monotonic()
    text = listener.lists(event(cwd=shop))
    took = time.monotonic() - began
    assert text is None
    hung.set()
    time.sleep(0.1)
    assert table.row(conn, "claude", "me").identity is None
    return took


def test_a_claim_socket_that_never_answers_costs_the_lists(comms, conn, shop):
    took = _claim_never_answers(comms, conn, shop)
    assert took < LOOSE * listener.DEADLINE, took


@pytest.mark.timed
def test_a_claim_socket_that_never_answers_costs_the_lists_in_time(
        comms, conn, shop, timed_reading):
    took = _claim_never_answers(comms, conn, shop)
    timed_reading(took, listener.DEADLINE, "s")
    assert took < listener.DEADLINE * timed_slack(), took


#: The held state store's bound: the row write's wait, one query's, and 0.2 s besides.
HELD_STORE_S = listener.ROW_WAIT + listener.QUERY_WAIT + 0.2


def _held_state_store(conn, shop) -> float:
    """Ask for the lists while another connection holds the store's write lock: the row
    isn't written, and the reads still run beside the lock."""
    listed(conn, "codex", "p", newest=10.0)
    holder = state.connect()
    holder.execute("BEGIN IMMEDIATE")
    try:
        began = time.monotonic()
        text = listener.lists(event(cwd=shop))
        took = time.monotonic() - began
    finally:
        holder.execute("ROLLBACK")
        holder.close()
    assert table.row(conn, "claude", "me") is None
    assert text == f"recent sessions in shop:\n- p  {when(10.0)}  codex"
    return took


def test_a_held_state_store_makes_lists_skip_its_write_within_its_cap(no_comms, conn,
                                                                      shop):
    took = _held_state_store(conn, shop)
    assert took < LOOSE * HELD_STORE_S, took


@pytest.mark.timed
def test_a_held_state_store_makes_lists_skip_its_write_within_its_cap_in_time(
        no_comms, conn, shop, timed_reading):
    took = _held_state_store(conn, shop)
    timed_reading(took, HELD_STORE_S, "s")
    # The write waited its 250 ms; the reads still ran beside the held write lock.
    assert took < HELD_STORE_S * timed_slack(), took


def _endless(c, *a, **k):
    """A query that never ends until it is interrupted."""
    return c.execute("WITH RECURSIVE n(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM n) "
                     "SELECT count(*) FROM n").fetchall()


def _query_past_its_bound(monkeypatch, comms, conn, shop) -> float:
    """Ask for the lists while the agent list's query never ends: it is cut at
    `QUERY_WAIT` and its list left out, and the project list doesn't take its place."""
    comms(FakeComms("planner"))
    listed(conn, "claude", "own", identity="planner", label="far", newest=11.0)
    listed(conn, "codex", "p", newest=10.0)
    monkeypatch.setattr(table, "agent_sessions", _endless)
    began = time.monotonic()
    text = listener.lists(event(cwd=shop))
    took = time.monotonic() - began
    assert listener.QUERY_WAIT <= took, took
    assert text is None
    assert table.row(conn, "claude", "me").identity == "planner"
    return took


def test_a_query_past_its_bound_is_interrupted_and_leaves_its_list_out(monkeypatch, comms,
                                                                      conn, shop):
    took = _query_past_its_bound(monkeypatch, comms, conn, shop)
    assert took < LOOSE * listener.DEADLINE, took


@pytest.mark.timed
def test_a_query_past_its_bound_is_interrupted_and_leaves_its_list_out_in_time(
        monkeypatch, comms, conn, shop, timed_reading):
    took = _query_past_its_bound(monkeypatch, comms, conn, shop)
    timed_reading(took, listener.DEADLINE, "s")
    assert took < listener.DEADLINE * timed_slack(), took


#: Every step at its cap: the deadline, and 0.1 s besides.
EVERY_CAP_S = listener.DEADLINE + 0.1


def _every_step_at_its_cap(monkeypatch, comms, shop) -> float:
    """Ask for the lists while comms never answers, the store's write lock is held, and
    the read of the row's name and the project query never end: no list comes."""
    hung = threading.Event()
    comms(FakeComms("planner", block=hung))
    holder = state.connect()
    holder.execute("BEGIN IMMEDIATE")
    monkeypatch.setattr(table, "row", _endless)
    monkeypatch.setattr(table, "project_sessions", _endless)
    try:
        began = time.monotonic()
        text = listener.lists(event(cwd=shop))
        took = time.monotonic() - began
    finally:
        holder.execute("ROLLBACK")
        holder.close()
        hung.set()
    assert text is None
    return took


def test_lists_answers_inside_its_deadline_when_every_step_reaches_its_cap(
        monkeypatch, comms, conn, shop):
    took = _every_step_at_its_cap(monkeypatch, comms, shop)
    assert took < LOOSE * EVERY_CAP_S, took


@pytest.mark.timed
def test_lists_answers_inside_its_deadline_when_every_step_reaches_its_cap_in_time(
        monkeypatch, comms, conn, shop, timed_reading):
    took = _every_step_at_its_cap(monkeypatch, comms, shop)
    timed_reading(took, EVERY_CAP_S, "s")
    assert took < EVERY_CAP_S * timed_slack(), took


def test_the_start_line_needs_nothing_lists_reads(monkeypatch, shop):
    def broken(*a, **k):
        raise RuntimeError("the store is broken")

    monkeypatch.setattr(state, "connect", broken)
    assert listener.start(event(cwd=shop)) == LINE_WITH_LABEL
    assert listener.lists(event(cwd=shop)) is None


# -- the late identity --------------------------------------------------------------------------

def test_a_late_identity_writes_only_its_own_existing_empty_row_and_never_empty(conn):
    me = ("claude", "me")
    # No row: nothing is made.
    assert listener.write_late_identity(me, "planner") is False
    assert table.row(conn, *me) is None
    # A row with no identity takes it; another session's row is untouched.
    table.write_start(conn, "claude", "me", "shop")
    table.write_start(conn, "claude", "other", "shop")
    assert listener.write_late_identity(me, "planner") is True
    assert table.row(conn, *me).identity == "planner"
    assert table.row(conn, "claude", "other").identity is None
    # A row that holds an identity keeps it; an empty answer writes nothing.
    assert listener.write_late_identity(me, "builder") is False
    assert listener.write_late_identity(("claude", "other"), "  ") is False
    assert listener.write_late_identity(("claude", "other"), None) is False
    assert table.row(conn, *me).identity == "planner"
    assert table.row(conn, "claude", "other").identity is None


# -- the start text with the agent's lines --------------------------------------------------

#: Three whole ids, newest first, and their times as Moxi's 12-hour clock shows them in UTC.
OWN = (("5c1f6e2a-93d0-4c55-8f1e-2b7c9d40a611", "2026-12-24T23:56:00",
        "Moved the checkout form to the new layout; tests pass, copy is still open."),
       ("90ab3c7d-1e24-4f86-b0a9-6d5e8c2f7134", "2026-12-24T18:50:00", None),
       ("11d24b8e-7a63-4d1c-9e50-c3f2a8b6d975", "2026-12-23T16:12:00",
        "Found why orders were sent twice; the fix is on branch order-once."))


def at(stamp):
    import datetime as dt

    return dt.datetime.fromisoformat(stamp).replace(tzinfo=dt.UTC).timestamp()


def own_sessions(conn):
    """The three sessions of `OWN`, run by planner, two of them with their kept line."""
    from moxi_sessions import api as sessions

    for sid, stamp, line in OWN:
        listed(conn, "claude", sid, identity="planner", newest=at(stamp))
        if line is not None:
            assert sessions.save_description("claude", sid, line) is True


def start_text(ev):
    return "\n".join(part for part in (listener.start(ev), listener.lists(ev)) if part)


def test_a_named_agent_reads_its_start_line_and_its_last_sessions_with_their_lines(
        comms, conn, shop):
    from moxi_dev.testing import time_settings

    time_settings("UTC", "12-hour")
    comms(FakeComms("planner"))
    own_sessions(conn)
    listed(conn, "codex", "someone-else", identity="builder", newest=at(OWN[0][1]))
    assert start_text(event(cwd=shop)) == "\n".join([
        "memory: `moxi memory search \"<words>\"` searches past sessions in every project "
        "(`--project shop` for this one). `moxi memory list` lists your own, newest first. "
        "`moxi sessions read <session>` shows part of one. Search when the task needs "
        "something from an earlier session.",
        "your last sessions (planner):",
        "- 5c1f6e2a-93d0-4c55-8f1e-2b7c9d40a611  2026-12-24 11:56 PM  Moved the checkout "
        "form to the new layout; tests pass, copy is still open.",
        "- 90ab3c7d-1e24-4f86-b0a9-6d5e8c2f7134  2026-12-24 6:50 PM",
        "- 11d24b8e-7a63-4d1c-9e50-c3f2a8b6d975  2026-12-23 4:12 PM  Found why orders were "
        "sent twice; the fix is on branch order-once."])


def test_a_session_with_no_name_reads_the_start_line_and_its_projects_list(comms, conn,
                                                                           shop):
    comms(FakeComms(None))
    own_sessions(conn)
    project = ["recent sessions in shop:",
               *(f"- {sid}  {when(at(stamp))}  planner" for sid, stamp, _ in OWN)]
    assert start_text(event(cwd=shop)) == "\n".join([LINE_WITH_LABEL, *project])


def test_a_named_session_with_no_earlier_one_reads_the_start_line_alone(comms, conn, shop):
    comms(FakeComms("planner"))
    listed(conn, "codex", "theirs", identity="builder")
    assert start_text(event(cwd=shop)) == LINE_WITH_LABEL


def test_a_late_name_counts_the_one_the_row_holds(comms, conn, shop):
    """The session started before under its name, so its row holds it: the agent's list
    comes, and the row keeps its label and its name."""
    listed(conn, "claude", "own", identity="planner", newest=11.0)
    listed(conn, "codex", "p", newest=10.0)
    table.write_start(conn, "claude", "me", "shop")
    table.write_identity(conn, "claude", "me", "planner")
    comms(FakeComms("builder", delay=0.8))
    assert listener.lists(event(cwd=shop)) == (
        f"your last sessions (planner):\n- own  {when(11.0)}")
    wait_for(lambda: not any(t.name == "memory-identity" for t in threading.enumerate()),
             timeout=PROC_WAIT_S)
    row = table.row(conn, "claude", "me")
    assert (row.label, row.identity) == ("shop", "planner")


LINE_WITHOUT_LIST = (
    "memory: `moxi memory search \"<words>\"` searches past sessions in every project "
    "(`--project shop` for this one). `moxi sessions read <session>` shows part of one. "
    "Search when the task needs something from an earlier session.")
LINE_READ_ALONE = "memory: `moxi sessions read <session>` shows part of a past session."


@pytest.mark.parametrize("entries, line, has_lists", [
    (("command:moxi memory list",), LINE_WITHOUT_LIST, True),
    (("command:moxi sessions read",), LINE_SEARCH_ONLY, False),
    (("command:moxi memory search",), LINE_READ_ONLY, True),
    (("command:moxi memory search", "command:moxi memory list"), LINE_READ_ALONE, True),
    (("command:moxi memory search", "command:moxi sessions read"), None, False),
], ids=["list", "read", "search", "search-and-list", "search-and-read"])
def test_each_refusal_takes_its_own_sentences_and_the_lists_go_with_read(
        comms, conn, shop, entries, line, has_lists):
    comms(FakeComms("planner"))
    listed(conn, "claude", "own", identity="planner", newest=11.0)
    ev = event(cwd=shop, env=refusing(*entries))
    assert listener.start(ev) == line
    shown = f"your last sessions (planner):\n- own  {when(11.0)}"
    assert listener.lists(ev) == (shown if has_lists else None)
    row = table.row(conn, "claude", "me")
    assert (row.label, row.identity) == ("shop", "planner")


class SlowSessions:
    """sessions' `descriptions`, answering after `delay` seconds."""

    def __init__(self, delay):
        self.delay = delay
        self.asked = 0

    def descriptions(self, keys, *, timeout_s):
        self.asked += 1
        time.sleep(self.delay)
        return {key: "a line too late" for key in keys}


#: A late line's bound: the lists' deadline, which the lines' wait is cut to.
LATE_LINES_S = listener.DEADLINE


def _late_lines(monkeypatch, comms, conn, shop) -> float:
    """Ask for the lists while sessions answers the lines after a second: the agent's
    list comes without them, inside the deadline."""
    from moxi import modules

    real = modules.load
    slow = SlowSessions(1.0)
    monkeypatch.setattr(modules, "load", lambda name, *, interface=None: (
        type("Found", (), {"api": slow})() if name == "sessions"
        else real(name, interface=interface)))
    comms(FakeComms("planner"))
    listed(conn, "claude", "own", identity="planner", newest=11.0)
    began = time.monotonic()
    text = listener.lists(event(cwd=shop))
    took = time.monotonic() - began
    assert text == f"your last sessions (planner):\n- own  {when(11.0)}"
    assert slow.asked == 1
    assert listener.DESCRIPTIONS_WAIT <= took, took
    wait_for(lambda: not listing_reading(), timeout=PROC_WAIT_S)
    return took


def listing_reading():
    from moxi_memory import listing

    return listing._READING.locked()


def test_lines_that_come_late_leave_the_list_without_them(monkeypatch, comms, conn, shop):
    took = _late_lines(monkeypatch, comms, conn, shop)
    assert took < LOOSE * LATE_LINES_S, took


@pytest.mark.timed
def test_lines_that_come_late_leave_the_list_without_them_in_time(
        monkeypatch, comms, conn, shop, timed_reading):
    took = _late_lines(monkeypatch, comms, conn, shop)
    timed_reading(took, LATE_LINES_S, "s")
    assert took < LATE_LINES_S * timed_slack(), took
