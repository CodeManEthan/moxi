"""memory's start preview: the parts it gives turns' start count are the start's texts,
its `most_chars`, what it reads and the stores it leaves as they were."""

import importlib.metadata
import json
import logging
import os
import sqlite3
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import moxi_turns as turns
import pytest
from moxi import modules, store
from moxi.paths import Layout
from moxi_turns import PreviewRequest, start_cost, start_parts

from moxi_memory import links, listener, start_preview, state, table

#: How turns joins a package's start texts.
JOIN = start_preview.START_JOIN
#: How long turns' `start_parts` waits for every preview together, in seconds.
TURNS_WAIT_S = 2.0

#: Five whole ids, newest first, and their times, each at an hour of two digits.
FIVE = (("5c1f6e2a-93d0-4c55-8f1e-2b7c9d40a611", "2026-12-24T23:56:00"),
        ("90ab3c7d-1e24-4f86-b0a9-6d5e8c2f7134", "2026-12-24T22:50:00"),
        ("11d24b8e-7a63-4d1c-9e50-c3f2a8b6d975", "2026-12-23T11:12:00"),
        ("7e3b9c10-5d2a-4f8e-a1c6-0b9d8e7f6a52", "2026-12-22T10:40:00"),
        ("c4a8e2f6-1b3d-4e5f-9a7c-2d6e8f0a1b3c", "2026-12-21T23:05:00"))
#: A line of the most characters sessions keeps, in words a redaction leaves alone.
LONGEST_LINE = " ".join(["word"] * 23 + ["words"])
#: A line kept for a session.
KEPT_LINE = "Moved the checkout form to the new layout."


@pytest.fixture
def shop(tmp_path):
    """A project folder whose label is `shop`."""
    shop_dir = tmp_path / "work" / "shop"
    (shop_dir / ".git").mkdir(parents=True)
    return str(shop_dir)


class FakeComms:
    """comms' link at a start: the name it gives the session."""

    def __init__(self, answer):
        self.answer = answer

    def caller_identity(self, env=None):
        return self.answer


@pytest.fixture
def comms(monkeypatch):
    """The start's comms gives `answer` as the session's name."""
    def use(answer):
        monkeypatch.setattr(links, "comms",
                            lambda: links.Link(links.READY, FakeComms(answer)))
    return use


@pytest.fixture
def no_comms(monkeypatch):
    """comms not installed, for the start and for the preview's look at it."""
    real = modules.announced
    monkeypatch.setattr(links, "comms",
                        lambda: links.Link(links.NONE, reason="comms is not installed"))
    monkeypatch.setattr(modules, "announced", lambda name: (
        SimpleNamespace(state=modules.ABSENT, interfaces=())
        if name == links.COMMS else real(name)))


@pytest.fixture
def conn():
    store_conn = state.connect()
    yield store_conn
    store_conn.close()


def at(stamp):
    import datetime as dt

    return dt.datetime.fromisoformat(stamp).replace(tzinfo=dt.UTC).timestamp()


def listed(conn, harness, sid, *, label="shop", identity=None, newest=1000.0):
    """A row as a child leaves it after reading a model answer."""
    table.write_start(conn, harness, sid, label, now=1.0)
    if identity is not None:
        table.write_identity(conn, harness, sid, identity, now=1.0)
    table.write_read(conn, harness, sid, newest=newest, kind=None, settled=True, now=2.0)


def own_sessions(conn, count, *, identity="planner", line=None):
    """`count` of the sessions of `FIVE`, run by `identity`, each with `line` kept."""
    from moxi_sessions import api as sessions

    for sid, stamp in FIVE[:count]:
        listed(conn, "claude", sid, identity=identity, newest=at(stamp))
        if line is not None:
            assert sessions.save_description("claude", sid, line) is True


def lines_store():
    """Where sessions keeps the sessions' lines."""
    return Layout("sessions").state_dir() / "descriptions.db"


def refusing(*entries):
    """This process's environment, as a session's whose launch refuses `entries`."""
    return {**os.environ,
            turns.REFUSE_ENV: turns.refuse_stamp([("helper", list(entries))])}


def request(cwd, *, name=None, env=None, settings=None):
    return PreviewRequest("claude", cwd, name=name, settings=dict(settings or {}),
                          env=dict(os.environ if env is None else env))


def event(cwd, env=None, sid="me", kind="start"):
    return turns.SessionEvent(kind, "claude", sid, env=dict(os.environ if env is None
                                                            else env), cwd=cwd)


def joined(parts):
    """The parts' texts as turns joins a package's start texts."""
    return JOIN.join(p.text for p in parts or () if p.text) or None


def started(ev):
    """What the start's two rows answer, joined as turns joins them."""
    return JOIN.join(t for t in (listener.start(ev), listener.lists(ev)) if t) or None


def most(parts):
    return sum(p.most_chars for p in parts)


# -- the preview is the start ----------------------------------------------------------

@pytest.mark.parametrize("count", [5, 2, 0], ids=["five", "two", "none"])
def test_an_agents_preview_is_its_start_with_five_two_and_no_past_sessions(
        comms, conn, shop, count):
    comms("planner")
    own_sessions(conn, count)
    if count == 5:
        listed(conn, "claude", "older", identity="planner", newest=at(FIVE[-1][1]) - 1)
        stored = table.agent_sessions(conn, "planner", None, limit=6)
        assert [row.session_id for row in stored] == [sid for sid, _ in FIVE] + ["older"]
    listed(conn, "codex", "theirs", identity="builder", newest=at(FIVE[0][1]))
    parts = start_preview.preview(request(shop, name="planner"))
    assert len(parts) == (2 if count else 1)
    if count:
        rows = parts[1].text.splitlines()[1:]
        assert [row.split()[1] for row in rows] == [sid for sid, _ in FIVE[:count]]
    assert joined(parts) == started(event(shop))


@pytest.mark.parametrize("with_line", [5, 2], ids=["each-with-its-line", "two-of-five"])
def test_the_preview_is_the_start_with_the_sessions_lines(comms, conn, shop, with_line):
    from moxi_sessions import api as sessions

    comms("planner")
    own_sessions(conn, 5)
    for n, (sid, _) in enumerate(FIVE[:with_line]):
        assert sessions.save_description("claude", sid, f"{KEPT_LINE} Part {n}.") is True
    parts = start_preview.preview(request(shop, name="planner"))
    rows = parts[1].text.splitlines()[1:]
    assert [row.partition(KEPT_LINE)[2] for row in rows] == [
        f" Part {n}." if n < with_line else "" for n in range(5)]
    assert joined(parts) == started(event(shop))
    assert most(parts) >= len(joined(parts))


def test_lines_that_cannot_be_read_are_left_out_as_at_the_start(comms, conn, shop):
    comms("planner")
    own_sessions(conn, 2)
    lines_store().parent.mkdir(parents=True, exist_ok=True)
    lines_store().write_bytes(b"not a database, " * 64)
    parts = start_preview.preview(request(shop, name="planner"))
    assert len(parts[1].text.splitlines()) == 3
    assert joined(parts) == started(event(shop))


@pytest.mark.parametrize("name, scope, full", [
    ("planner", "shop", "planner@shop"),
    ("planner@shop", "other", "planner@shop"),
    ("planner", "global", "planner"),
    ("planner", "", "planner"),
], ids=["scope", "scoped-name", "global", "empty"])
def test_a_scope_goes_behind_a_name_that_has_none_as_comms_writes_it(
        comms, conn, shop, name, scope, full):
    comms(full)
    own_sessions(conn, 2, identity=full)
    listed(conn, "codex", "bare", identity="planner", newest=1.0)
    parts = start_preview.preview(request(shop, name=name, settings={"scope": scope}))
    assert f"your last sessions ({full}):" in parts[1].text
    assert joined(parts) == started(event(shop))


def test_a_session_without_a_name_gets_its_projects_list_as_at_its_start(comms, conn,
                                                                          shop):
    comms(None)
    own_sessions(conn, 3)
    parts = start_preview.preview(request(shop))
    assert parts[1].text.startswith("recent sessions in shop:")
    assert joined(parts) == started(event(shop))
    assert [p.most_chars for p in parts] == [None, None]


def test_without_comms_a_name_counts_for_nothing_and_the_projects_list_shows(
        no_comms, conn, shop):
    own_sessions(conn, 3)
    parts = start_preview.preview(request(shop, name="planner"))
    assert parts[1].text.startswith("recent sessions in shop:")
    assert joined(parts) == started(event(shop))
    assert [p.if_off for p in parts] == [start_preview.IF_OFF_NAMELESS] * 2


def test_a_comms_without_memorys_interface_counts_no_name(monkeypatch, conn, shop):
    real = modules.announced
    monkeypatch.setattr(modules, "announced", lambda name: (
        SimpleNamespace(state=modules.PRESENT, interfaces=(links.COMMS_INTERFACE + 1,))
        if name == links.COMMS else real(name)))
    assert start_preview.full_name(request(shop, name="planner")) is None


REFUSALS = {"search": "command:moxi memory search", "list": "command:moxi memory list",
            "read": "command:moxi sessions read"}


@pytest.mark.parametrize("refused", [
    ("search",), ("list",), ("read",), ("search", "list"), ("search", "read"),
    ("list", "read"),
], ids="-".join)
@pytest.mark.parametrize("name", ["planner", None], ids=["named", "nameless"])
def test_each_refusal_and_each_pair_of_them_give_the_starts_texts(
        comms, conn, shop, refused, name):
    comms(name)
    own_sessions(conn, 2)
    env = refusing(*(REFUSALS[r] for r in refused))
    parts = start_preview.preview(request(shop, name=name, env=env))
    assert joined(parts) == started(event(shop, env))
    if set(refused) == {"search", "read"}:
        assert parts is None
    elif "read" in refused:
        assert len(parts) == 1


def test_the_cwd_is_the_requests_also_before_it_is_made(comms, conn, shop):
    comms(None)
    own_sessions(conn, 2)
    later = os.path.join(shop, "src", "new")
    parts = start_preview.preview(request(later))
    os.makedirs(later)
    assert joined(parts) == started(event(later))


@pytest.mark.parametrize("cwd", ["", "relative/shop"], ids=["empty", "relative"])
def test_an_empty_or_relative_cwd_gives_no_label_and_pwd_is_never_read(
        monkeypatch, comms, conn, shop, cwd):
    comms(None)
    own_sessions(conn, 2)
    monkeypatch.chdir(shop)
    parts = start_preview.preview(request(cwd, env={**os.environ, "PWD": shop}))
    assert [p.text for p in parts] == [listener.start_line(None)]


def test_a_start_text_stamp_is_not_read_by_the_preview(comms, conn, shop):
    comms("planner")
    own_sessions(conn, 2)
    env = {**os.environ, turns.START_TEXT_OFF_ENV: json.dumps(["memory"])}
    assert joined(start_preview.preview(request(shop, name="planner", env=env))) == (
        started(event(shop)))


# -- most_chars -----------------------------------------------------------------------

def test_the_line_length_held_here_is_the_one_sessions_keeps():
    """A line of `LINE_MAX_CHARS` characters is kept whole, and one more is cut."""
    from moxi_sessions import api as sessions

    longer = LONGEST_LINE + "s"
    assert len(LONGEST_LINE) == start_preview.LINE_MAX_CHARS
    assert sessions.save_description("claude", "whole", LONGEST_LINE) is True
    assert sessions.save_description("claude", "cut", longer) is True
    kept = sessions.descriptions([("claude", "whole"), ("claude", "cut")], timeout_s=5.0)
    assert kept[("claude", "whole")] == LONGEST_LINE
    assert len(kept[("claude", "cut")]) <= start_preview.LINE_MAX_CHARS
    assert kept[("claude", "cut")] != longer[:start_preview.LINE_MAX_CHARS]


def test_the_separator_held_here_is_the_one_turns_joins_two_texts_of_a_package_with(
        conn, shop):
    own_sessions(conn, 2)
    parts = start_parts(request(shop, name="planner"))
    line, listing_part = parts.answers["memory"].parts
    others = [entry.name for entry in parts.listed if entry.name != "memory"]
    cost = start_cost(parts, off=others)
    assert cost.used_chars == len(line.text) + len(JOIN) + len(listing_part.text)


def test_most_chars_is_a_real_starts_text_with_five_of_the_longest_sessions(comms, conn,
                                                                             shop):
    from moxi_dev.testing import time_settings
    from moxi_sessions import api as sessions

    time_settings("UTC", "12-hour")
    comms("planner")
    before = start_preview.preview(request(shop, name="planner"))
    assert len(before) == 1
    assert before[0].most_chars > len(before[0].text)
    own_sessions(conn, 5, line=LONGEST_LINE)
    keys = [("claude", sid) for sid, _ in FIVE]
    assert sessions.descriptions(keys, timeout_s=5.0) == dict.fromkeys(keys, LONGEST_LINE)
    whole = started(event(shop))
    after = start_preview.preview(request(shop, name="planner"))
    assert joined(after) == whole
    assert before[0].most_chars == len(whole) == most(after)
    assert after[0].most_chars == len(after[0].text)
    assert all(p.most_chars >= len(p.text) for p in after)


def test_most_chars_counts_the_join_when_the_list_exceeds_the_estimate(monkeypatch, conn,
                                                                       shop):
    from moxi_memory import listing

    lines = {}
    for sid, stamp in FIVE:
        rollout_id = f"rollout-{stamp}-{sid}"
        listed(conn, "codex", rollout_id, identity="planner", newest=at(stamp))
        lines["codex", rollout_id] = LONGEST_LINE
    asked = []

    def given(keys, *, timeout_s):
        # The rows' lines as the test gives them, whatever the read's bound leaves
        # sessions on a loaded machine.
        asked.extend(keys)
        return {key: lines[key] for key in keys if key in lines}

    monkeypatch.setattr(listing, "read_descriptions", given)
    parts = start_parts(request(shop, name="planner"), wait_s=TURNS_WAIT_S)
    assert sorted(asked) == sorted(lines)
    _, listing_part = parts.answers["memory"].parts
    assert len(listing_part.text) > start_preview.most_list_chars("planner")
    [row] = [row for row in start_cost(parts).rows if row.name == "memory"]
    assert row.most_chars == row.uncut_chars


def test_most_chars_is_the_lines_own_length_where_sessions_read_is_refused(comms, conn,
                                                                            shop):
    own_sessions(conn, 2)
    env = refusing(REFUSALS["read"])
    [part] = start_preview.preview(request(shop, name="planner", env=env))
    assert part.most_chars == len(part.text)


def test_the_rows_words_and_what_the_agent_misses_without_them(conn, shop):
    own_sessions(conn, 2)
    named = start_preview.preview(request(shop, name="planner"))
    nameless = start_preview.preview(request(shop))
    for parts, if_off in ((named, start_preview.IF_OFF),
                          (nameless, start_preview.IF_OFF_NAMELESS)):
        assert [(p.kind, p.route, p.kept, p.note, p.if_off) for p in parts] == [
            ("text", "start-list", False, "past sessions and how to search them",
             if_off)] * 2
    assert start_preview.IF_OFF == ("it won't be told that it can search past sessions, "
                                    "or which ones were its own")
    assert start_preview.IF_OFF_NAMELESS == ("it won't be told that it can search past "
                                             "sessions")
    for harness in ("codex", "opencode", "pi"):
        other = PreviewRequest(harness, shop, name="planner", env=dict(os.environ))
        assert start_preview.preview(other) == named


# -- the store ------------------------------------------------------------------------

def make_store(version, rows=()):
    """memory's store at schema `version`, as that memory left it, closed."""
    where = state.path()
    where.parent.mkdir(parents=True, exist_ok=True)
    store_conn = sqlite3.connect(where, isolation_level=None)
    try:
        store_conn.execute("PRAGMA journal_mode = WAL")
        for step in state.SCHEMA[:version]:
            store_conn.executescript(step)
        store_conn.execute(f"PRAGMA user_version = {version}")
        for sid, identity, newest in rows:
            store_conn.execute(
                "INSERT INTO sessions (harness, session_id, identity, label, kind, settled, "
                "newest, written) VALUES ('claude', ?, ?, 'shop', NULL, 1, ?, 2.0)",
                (sid, identity, newest))
    finally:
        store_conn.close()


@pytest.mark.parametrize("version", range(1, len(state.SCHEMA)))
def test_an_older_store_is_read_as_it_is_by_todays_queries(shop, version):
    make_store(version, [("old1", "planner", 20.0), ("old2", None, 10.0)])
    agent = start_preview.preview(request(shop, name="planner"))
    project = start_preview.preview(request(shop))
    assert agent[1].text == f"your last sessions (planner):\n- old1  {listener._when(20.0)}"
    assert project[1].text.splitlines()[1:] == [
        f"- old1  {listener._when(20.0)}  planner", f"- old2  {listener._when(10.0)}  claude"]
    store_conn = sqlite3.connect(state.path())
    try:
        assert store_conn.execute("PRAGMA user_version").fetchone()[0] == version
    finally:
        store_conn.close()


@pytest.mark.parametrize("kind", ["none", "empty", "newer"])
def test_no_store_no_table_or_a_newer_store_give_the_line_alone(shop, kind):
    if kind == "empty":
        make_store(0)
    elif kind == "newer":
        make_store(len(state.SCHEMA), [("own", "planner", 20.0)])
        store_conn = sqlite3.connect(state.path())
        store_conn.execute(f"PRAGMA user_version = {len(state.SCHEMA) + 1}")
        store_conn.close()
    assert [p.text for p in start_preview.preview(request(shop, name="planner"))] == [
        listener.start_line("shop")]
    assert [p.text for p in start_preview.preview(request(shop))] == [
        listener.start_line("shop")]


def test_the_store_is_the_one_the_requests_env_names(monkeypatch, conn, shop,
                                                              tmp_path):
    own_sessions(conn, 2)
    elsewhere = {**os.environ, "MOXI_MEMORY_HOME": str(tmp_path / "other-memory")}
    assert len(start_preview.preview(request(shop, name="planner"))) == 2
    assert len(start_preview.preview(request(shop, name="planner", env=elsewhere))) == 1


class Held:
    """Another process's writer holding memory's store locked, in a thread of its own."""

    def __init__(self):
        self.ready = threading.Event()
        self.done = threading.Event()

    def __enter__(self):
        threading.Thread(target=self._hold, daemon=True).start()
        assert self.ready.wait(10)
        return self

    def _hold(self):
        store_conn = sqlite3.connect(state.path(), isolation_level=None,
                                     check_same_thread=False)
        try:
            store_conn.execute("PRAGMA locking_mode = EXCLUSIVE")
            store_conn.execute("BEGIN EXCLUSIVE")
            store_conn.execute("UPDATE sessions SET written = written + 1")
            self.ready.set()
            self.done.wait(30)
            store_conn.execute("ROLLBACK")
        finally:
            store_conn.close()

    def __exit__(self, *exc):
        self.done.set()


def unreadable_store():
    where = state.path()
    where.parent.mkdir(parents=True, exist_ok=True)
    where.write_bytes(b"not a database, " * 64)


def test_a_store_locked_past_the_wait_raises_and_turns_counts_the_row_unknown(conn, shop):
    own_sessions(conn, 2)
    conn.close()
    with Held():
        began = time.monotonic()
        with pytest.raises((sqlite3.OperationalError, state.Late)):
            start_preview.preview(request(shop, name="planner"))
        assert time.monotonic() - began < TURNS_WAIT_S
        parts = start_parts(request(shop, name="planner"))
        took = time.monotonic() - began
    assert parts.answers["memory"].reason in ("its preview raised OperationalError",
                                              "its preview raised Late")
    assert took < 3 * TURNS_WAIT_S, took
    row = next(r for r in start_cost(parts).rows if r.name == "memory")
    assert not row.is_known and row.chars is None


def test_a_store_that_is_not_a_database_raises_and_turns_counts_the_row_unknown(shop):
    unreadable_store()
    with pytest.raises(sqlite3.DatabaseError):
        start_preview.preview(request(shop, name="planner"))
    began = time.monotonic()
    parts = start_parts(request(shop, name="planner"))
    assert time.monotonic() - began < 3 * TURNS_WAIT_S
    assert parts.answers["memory"].reason == "its preview raised DatabaseError"


def test_a_store_that_is_there_and_cannot_be_opened_raises(monkeypatch, conn, shop):
    """Only a store that isn't there gives no list."""
    def refused(path, **kwargs):
        raise store.StoreError(f"{path} does not exist")

    own_sessions(conn, 2)
    monkeypatch.setattr(store, "connect_read_only", refused)
    with pytest.raises(store.StoreError):
        start_preview.preview(request(shop, name="planner"))
    assert start_parts(request(shop, name="planner")).answers["memory"].reason == (
        "its preview raised StoreError")


def test_a_store_sqlite_cannot_open_raises(shop):
    state.path().mkdir(parents=True)
    with pytest.raises(sqlite3.OperationalError):
        start_preview.preview(request(shop, name="planner"))


def test_no_store_is_opened_where_no_list_can_show(monkeypatch, shop):
    unreadable_store()
    assert [p.text for p in start_preview.preview(
        request(shop, name="planner", env=refusing(REFUSALS["read"])))] == [
        listener.start_line("shop", read=False)]
    assert [p.text for p in start_preview.preview(request("", name=None))] == [
        listener.start_line(None)]


# -- through turns --------------------------------------------------------------------

def test_memory_registers_its_preview_with_turns_start_count():
    found = [e for e in importlib.metadata.entry_points(group="moxi.turns.start_previews")
             if e.name == "memory"]
    assert [e.value for e in found] == ["moxi_memory.start_preview:preview"]


def assert_notes_answers(parts):
    """The installed notes, when it has a start count entry, answers with nothing wrong;
    notes 0.1.3 has none, and then the count holds no row of it."""
    entries = importlib.metadata.entry_points(group="moxi.turns.start_previews", name="notes")
    assert ("notes" in parts.answers) is bool(entries)
    if entries:
        assert parts.answers["notes"].reason is None


def test_turns_counts_memory_and_notes_and_shows_memorys_row_off_with_its_words(conn,
                                                                                  shop):
    own_sessions(conn, 2)
    parts = start_parts(request(shop, name="planner"))
    assert parts.answers["memory"].reason is None
    assert_notes_answers(parts)
    assert joined(parts.answers["memory"].parts) == joined(
        start_preview.preview(request(shop, name="planner")))
    [on] = [r for r in start_cost(parts).rows if r.name == "memory"]
    [off] = [r for r in start_cost(parts, off=("memory",)).rows if r.name == "memory"]
    assert (on.is_off, on.chars > 0, on.note) == (False, True, start_preview.NOTE)
    assert (off.is_off, off.chars, off.if_off) == (True, 0, start_preview.IF_OFF)
    assert off.most_chars == on.most_chars == most(parts.answers["memory"].parts)


def test_the_modules_import_without_turns():
    import subprocess

    code = ("import sys; sys.modules['moxi_turns'] = None; "
            "import moxi_memory.start_preview, moxi_memory.listener; print('imported')")
    done = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True,
                          text=True, timeout=60, check=True)
    assert done.stdout.strip() == "imported"


# -- the stores stay as they were -----------------------------------------------------

def tree(*roots):
    """Every entry under `roots`, by path, with file bytes and symlink targets."""
    found = {}
    for root in roots:
        for path in sorted(root.rglob("*")):
            if path.is_symlink():
                found[str(path)] = ("link", os.readlink(path))
            elif path.is_dir():
                found[str(path)] = "dir"
            elif path.is_file():
                found[str(path)] = path.read_bytes()
            else:
                found[str(path)] = path.lstat().st_mode
    return found


@pytest.fixture
def home_tree(tmp_path, fence):
    """Snapshot the test's profile, all module homes and the runtime directory."""
    return lambda: tree(tmp_path.resolve(), fence.short)


def assert_kept(before, after):
    """The folders of `home_tree` are as `before` had them, but for SQLite's own files
    beside the two stores a preview reads: a new or a changed `-shm`, and a new, empty
    `-wal`."""
    for read in (state.path(), lines_store()):
        shm, wal = f"{read}-shm", f"{read}-wal"
        if shm in after:
            before = {**before, shm: after[shm]}
        if wal not in before and after.get(wal) == b"":
            before = {**before, wal: b""}
    assert after == before


_STARTS = []
_WATCHING = threading.Event()
_STARTED_EVENTS = ("subprocess.Popen", "os.posix_spawn", "os.fork", "os.forkpty",
                   "os.exec", "os.spawn", "os.system", "os.startfile")


def _on_audit(name, args):
    if _WATCHING.is_set() and name in _STARTED_EVENTS:
        _STARTS.append(name)


sys.addaudithook(_on_audit)


def both(req, caplog):
    """Both previews, through turns, with what they started and logged."""
    caplog.set_level(logging.DEBUG)
    caplog.clear()
    _STARTS.clear()
    _WATCHING.set()
    try:
        parts = start_parts(req)
    finally:
        _WATCHING.clear()
    assert _STARTS == []
    assert [r.getMessage() for r in caplog.records] == []
    return parts


def keep_as(kind, holders):
    """Leave the two stores as `kind` says: `closed`, with nobody at them; `held` by
    `holders`, connections whose changes aren't folded in; `left`, with such changes and
    nobody at them, as a process that was killed leaves them; or `delete`, closed and in
    DELETE mode."""
    stores = [state.path(), lines_store()]
    pending = {}
    if kind in ("held", "left"):
        for path in stores:
            pending[path] = (path.read_bytes(), Path(f"{path}-wal").read_bytes())
            assert pending[path][1]
    if kind == "held":
        return
    for holder in holders:
        holder.close()
    for path in stores:
        assert not os.path.exists(f"{path}-wal")
        if kind == "left":
            path.write_bytes(pending[path][0])
            Path(f"{path}-wal").write_bytes(pending[path][1])
        elif kind == "delete":
            in_delete_mode(path)


def in_delete_mode(path):
    store_conn = sqlite3.connect(path)
    try:
        assert store_conn.execute("PRAGMA journal_mode = DELETE").fetchone()[0] == "delete"
    finally:
        store_conn.close()


@pytest.mark.parametrize("kind", ["closed", "held", "left", "delete"])
def test_both_stores_and_their_pending_changes_keep_their_bytes(comms, conn, shop, caplog,
                                                                home_tree, kind):
    from moxi_sessions import api as sessions

    comms("planner")
    assert sessions.save_description("claude", "first", KEPT_LINE) is True
    lines_conn = sqlite3.connect(lines_store())
    try:
        lines_conn.execute("SELECT count(*) FROM descriptions").fetchone()
        own_sessions(conn, 2, line=KEPT_LINE)
        keep_as(kind, (conn, lines_conn))
        before = home_tree()
        assert str(lines_store()) in before
        parts = both(request(shop, name="planner"), caplog)
        assert_kept(before, home_tree())
        assert_notes_answers(parts)
        text = joined(parts.answers["memory"].parts)
        assert text.count(KEPT_LINE) == 2
        assert text == started(event(shop))
    finally:
        lines_conn.close()


def test_with_no_line_ever_kept_sessions_store_is_not_made(conn, shop, caplog, home_tree):
    """sessions notes the missing store at debug level, and nothing else is logged."""
    own_sessions(conn, 2)
    before = home_tree()
    caplog.set_level(logging.DEBUG)
    assert len(start_preview.preview(request(shop, name="planner"))) == 2
    assert_kept(before, home_tree())
    assert not lines_store().exists()
    assert {(r.name, r.levelno) for r in caplog.records} <= {
        ("moxi.sessions", logging.DEBUG)}


@pytest.mark.parametrize("version", [1, len(state.SCHEMA) + 1], ids=["older", "newer"])
def test_an_older_and_a_newer_store_stay_as_they_were(shop, caplog, home_tree, version):
    from moxi_sessions import api as sessions

    make_store(min(version, len(state.SCHEMA)), [("own", "planner", 20.0)])
    if version > len(state.SCHEMA):
        store_conn = sqlite3.connect(state.path())
        store_conn.execute(f"PRAGMA user_version = {version}")
        store_conn.close()
    assert sessions.save_description("claude", "own", KEPT_LINE) is True
    before = home_tree()
    parts = both(request(shop, name="planner"), caplog)
    assert len(parts.answers["memory"].parts) == (2 if version == 1 else 1)
    assert_kept(before, home_tree())


def test_no_store_at_all_stays_none(shop, caplog, home_tree):
    before = home_tree()
    parts = both(request(shop, name="planner"), caplog)
    assert len(parts.answers["memory"].parts) == 1
    assert home_tree() == before
    assert not state.path().parent.exists()


def test_a_snapshot_seats_env_writes_no_ledger(conn, shop, caplog, home_tree):
    from moxi_memory import snapshot

    own_sessions(conn, 2, line=KEPT_LINE)
    conn.close()
    run_dir = snapshot.snapshots_dir() / "0123456789ab" / snapshot.RUNS_DIR / "l1"
    run_dir.mkdir(parents=True)
    before = home_tree()
    env = {**os.environ, "MOXI_MEMORY_SNAPSHOT": str(run_dir)}
    parts = both(request(shop, name="planner", env=env), caplog)
    assert parts.answers["memory"].reason is None
    assert_kept(before, home_tree())
    assert not snapshot.ledger_path().exists()


def write_newest(store_conn, sid):
    """One more session of the planner's, newer than every other."""
    listed(store_conn, "claude", sid, identity="planner", newest=at(FIVE[0][1]) + 60)


def previewed_during(monkeypatch, req, caplog, *, before_query=None, after_query=None):
    """The list a preview gives, through turns, with a call before or after its query."""
    real = listener.listed

    def listed_meanwhile(*args, **kwargs):
        if before_query is not None:
            before_query()
        answer = real(*args, **kwargs)
        if after_query is not None:
            after_query()
        return answer

    with monkeypatch.context() as patch:
        patch.setattr(listener, "listed", listed_meanwhile)
        parts = both(req, caplog)
    assert parts.answers["memory"].reason is None
    return parts.answers["memory"].parts[1].text


@pytest.mark.parametrize("closes", [True, False], ids=["closed", "open"])
@pytest.mark.parametrize("moment", ["before_query", "after_query"])
def test_a_writer_that_commits_while_the_preview_reads_changes_nothing_in_its_answer(
        monkeypatch, conn, shop, caplog, home_tree, moment, closes):
    """The answer is whole, the one of the moment the read began, and the next has the
    change. Nothing but the writer's own change is left."""
    own_sessions(conn, 2, line=KEPT_LINE)
    conn.close()
    req = request(shop, name="planner")
    old = start_preview.preview(req)[1].text
    before = home_tree()
    writers = []

    def write():
        writers.append(state.connect(check_same_thread=False))
        write_newest(writers[0], FIVE[2][0])
        if closes:
            writers[0].close()

    try:
        text = previewed_during(monkeypatch, req, caplog, **{moment: write})
        new = start_preview.preview(req)[1].text
    finally:
        for writer in writers:
            writer.close()
    assert text == old
    assert new.splitlines()[1].startswith(f"- {FIVE[2][0]}  ")
    assert new.splitlines()[2:] == old.splitlines()[1:]
    changed = {str(state.path()), f"{state.path()}-wal", f"{state.path()}-shm",
               f"{lines_store()}-shm"}
    after = home_tree()
    assert {k: v for k, v in after.items() if k not in changed} == {
        k: v for k, v in before.items() if k not in changed}


def test_a_writer_in_delete_mode_commits_once_the_preview_has_read(monkeypatch, conn, shop,
                                                                   caplog):
    from moxi_dev.testing import PROC_WAIT_S

    own_sessions(conn, 2, line=KEPT_LINE)
    conn.close()
    in_delete_mode(state.path())
    req = request(shop, name="planner")
    old = start_preview.preview(req)[1].text
    written = threading.Event()
    failed = []

    def write():
        try:
            store_conn = sqlite3.connect(state.path(), timeout=PROC_WAIT_S,
                                         isolation_level=None)
            try:
                store_conn.execute("BEGIN IMMEDIATE")
                store_conn.execute("UPDATE sessions SET newest = newest + 86400")
                written.set()
                store_conn.execute("COMMIT")
            finally:
                store_conn.close()
        except Exception as exc:  # noqa: BLE001 - the test shows it
            failed.append(exc)
            written.set()

    writer = threading.Thread(target=write, daemon=True)

    def begin():
        writer.start()
        assert written.wait(PROC_WAIT_S)

    text = previewed_during(monkeypatch, req, caplog, before_query=begin)
    writer.join(PROC_WAIT_S)
    assert not writer.is_alive() and failed == []
    assert text == old
    assert start_preview.preview(req)[1].text != old
