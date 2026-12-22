"""The delivery books in comms.db: rows, digests, the ack and its cursor, release, fence."""

from __future__ import annotations

import threading

import pytest

from moxi_comms.store import books as books_mod
from moxi_comms.store.books import Books

NAME = "reviewer@proj-a"
OTHER = "planner@proj-a"


class Clock:
    def __init__(self, t: float = 1_800_000_000.0):
        self.t = t

    def __call__(self) -> float:
        return self.t


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def books(env, clock, tmp_path):
    b = Books(tmp_path / "comms.db", clock=clock)
    b.open()
    yield b
    b.close()


class Faulty:
    """A connection that raises on the first statement containing `needle`."""

    def __init__(self, conn, needle: str):
        self._conn, self._needle, self.fired = conn, needle, False

    def execute(self, sql, *args):
        if not self.fired and self._needle in sql:
            self.fired = True
            raise RuntimeError(f"fault at {self._needle!r}")
        return self._conn.execute(sql, *args)

    def __getattr__(self, attr):
        return getattr(self._conn, attr)


def state(books, name=NAME) -> dict:
    return {r.message_id: (r.state, r.digest_id) for r in books.rows(name)}


def snapshot(books) -> tuple:
    conn = books._conn
    return tuple(conn.execute(f"SELECT * FROM {t} ORDER BY 1, 2").fetchall()
                 for t in ("queue", "digests", "cursors", "dropped", "expiry_notices",
                           "hands"))


def faulted(books, needle, call):
    before = snapshot(books)
    real = books._conn
    books._conn = Faulty(real, needle)
    try:
        with pytest.raises(RuntimeError):
            call()
        assert books._conn.fired, f"no statement matched {needle!r}"
    finally:
        books._conn = real
    assert snapshot(books) == before, "a fault inside the transaction landed part of it"


# ------------------------------------------------------------------ rows

def test_a_routed_message_holds_a_row_waiting_or_handed(books):
    assert books.add(NAME, 101) is True
    assert books.add(NAME, 102, binding_id=7) is True
    assert books.add(NAME, 101) is False, "a row that exists is left as it is"
    assert state(books) == {"101": ("waiting", None), "102": ("handed", None)}
    assert books.rows(NAME, states=["handed"])[0].binding_id == 7


def test_a_push_that_failed_puts_its_row_back_to_waiting(books):
    books.hand(NAME, 101, 7)
    assert state(books) == {"101": ("handed", None)}
    assert books.add(NAME, 101) is True
    assert state(books) == {"101": ("waiting", None)}


def test_hand_takes_a_waiting_row_and_makes_one_for_a_live_send(books):
    books.add(NAME, 101)
    books.hand(NAME, 101, 3)
    books.hand(NAME, 102, 3)
    assert state(books) == {"101": ("handed", None), "102": ("handed", None)}


# ------------------------------------------------------------------ open_digest

def test_open_digest_puts_the_rows_in_one_digest(books):
    for mid in (101, 102):
        books.hand(NAME, mid, 3)
    opened = books.open_digest(NAME, 3, ["101", "102", "999"])
    assert opened.ids == ["101", "102"] and opened.dropped == []
    assert state(books) == {"101": ("in_digest", opened.digest),
                            "102": ("in_digest", opened.digest)}
    assert books.digest(opened.digest)["ids"] == ["101", "102"]
    assert {r.message_id for r in books.rows(NAME)} == {"101", "102"}
    row = books._conn.execute("SELECT digested_once FROM queue WHERE message_id = 101")
    assert row.fetchone()[0] == 1


def test_open_digest_drops_withdrawn_and_expired_rows(books, clock):
    conn = books._conn
    for mid, withdrawn, expires in ((101, "2027-01-01T00:00:00Z", None),
                                    (102, None, int(clock.t) - 1),
                                    (103, None, int(clock.t) + 60)):
        conn.execute("INSERT INTO messages(id, room_id, author_id, author_kind, author_display, "
                     "content, timestamp, withdrawn_at, expires_at) VALUES "
                     "(?, 'r', 'a', 'identity', 'a', 'x', 't', ?, ?)", (mid, withdrawn, expires))
        books.hand(NAME, mid, 3)
    opened = books.open_digest(NAME, 3, [101, 102, 103])
    assert opened.ids == ["103"]
    assert opened.dropped == [{"id": "101", "reason": "withdrawn"},
                              {"id": "102", "reason": "expired"}]
    assert state(books) == {"103": ("in_digest", opened.digest)}
    dropped = conn.execute("SELECT message_id, name, reason FROM dropped ORDER BY 1")
    assert dropped.fetchall() == [(101, NAME, "withdrawn"), (102, NAME, "expired")]
    again = books.open_digest(NAME, 3, [101])
    assert again.ids == [] and again.dropped == [{"id": "101", "reason": "withdrawn"}]


def test_a_fault_inside_open_digest_lands_nothing(books):
    books.hand(NAME, 101, 3)
    faulted(books, "UPDATE queue SET state = 'in_digest'",
            lambda: books.open_digest(NAME, 3, [101]))


# ------------------------------------------------------------------ the ack

def test_handled_deletes_rows_and_moves_the_cursor(books):
    for mid in (101, 102):
        books.hand(NAME, mid, 3)
    d = books.open_digest(NAME, 3, [101, 102]).digest
    ended = books.turn_ended(NAME, [d], [])
    assert ended.handled == ["101", "102"] and ended.cursor == "102"
    assert books.rows(NAME) == [] and books.cursor(NAME) == "102"
    assert books.digest(d)["outcome"] == "answer"


def test_unhandled_puts_rows_back_to_waiting_and_moves_nothing(books):
    books.hand(NAME, 101, 3)
    d = books.open_digest(NAME, 3, [101]).digest
    ended = books.turn_ended(NAME, [], [d])
    assert ended.unhandled == ["101"] and ended.cursor is None
    assert state(books) == {"101": ("waiting", None)}
    assert books.digest(d)["outcome"] == "unhandled"


def test_the_cursor_stays_below_a_held_row_and_never_goes_back(books):
    books.add(NAME, 100, held=True)                 # waits for a release point
    books.hand(NAME, 105, 3)
    d = books.open_digest(NAME, 3, [105]).digest
    assert books.turn_ended(NAME, [d], []).cursor == "99"
    # the acked one above the held row has no row now, and the cursor is below it
    assert [r.message_id for r in books.rows(NAME)] == ["100"]
    books.hand(NAME, 100, 3)
    d2 = books.open_digest(NAME, 3, [100]).digest
    assert books.turn_ended(NAME, [d2], []).cursor == "105", "the high-water, kept"
    books.hand(NAME, 90, 3)
    d3 = books.open_digest(NAME, 3, [90]).digest
    assert books.turn_ended(NAME, [d3], []).cursor == "105", "never back"


def test_the_high_water_survives_a_restart_and_a_turn_end_that_acks_nothing(
        books, clock, tmp_path):
    """Acked H above a held L: the cursor waits below L across a reopen of the books.
    Once L's row goes without an ack (dropped), the next turn end, even an empty one,
    carries the cursor to H."""
    books.add(NAME, 100, held=True)
    books.hand(NAME, 105, 3)
    d = books.open_digest(NAME, 3, [105]).digest
    assert books.turn_ended(NAME, [d], []).cursor == "99"
    books.close()
    again = Books(tmp_path / "comms.db", clock=clock)
    again.open()
    try:
        assert again.drop(NAME, [100]) == 1
        assert again.turn_ended(NAME, [], []).cursor == "105"
        assert again.cursor(NAME) == "105"
    finally:
        again.close()


def test_an_ack_names_only_the_names_own_open_digests(books):
    books.hand(NAME, 101, 3)
    books.hand(OTHER, 101, 4)
    mine = books.open_digest(NAME, 3, [101]).digest
    theirs = books.open_digest(OTHER, 4, [101]).digest
    assert books.turn_ended(NAME, [theirs], []).handled == []
    assert books.turn_ended(NAME, [mine], []).handled == ["101"]
    assert books.turn_ended(NAME, [mine], []).handled == [], "an ended digest is ignored"
    assert state(books, OTHER) == {"101": ("in_digest", theirs)}


def test_a_fault_inside_the_ack_lands_nothing(books):
    for mid in (101, 102):
        books.hand(NAME, mid, 3)
    a = books.open_digest(NAME, 3, [101]).digest
    b = books.open_digest(NAME, 3, [102]).digest
    faulted(books, "INSERT INTO cursors", lambda: books.turn_ended(NAME, [a], [b]))
    assert books.turn_ended(NAME, [a], [b]).cursor == "101"


def test_injected_and_started_mark_the_digest(books):
    books.hand(NAME, 101, 3)
    d = books.open_digest(NAME, 3, [101]).digest
    assert books.last_digest(NAME) is None
    assert books.injected(NAME, d, "the text") is True
    assert books.started(NAME, [d]) == 1
    got = books.last_digest(NAME)
    assert got["text"] == "the text" and got["started_at"] is not None


# ------------------------------------------------------------------ release, fence

def test_release_puts_handed_and_digested_rows_back(books):
    books.add(NAME, 100)
    books.hand(NAME, 101, 3)
    books.hand(NAME, 102, 3)
    d = books.open_digest(NAME, 3, [102]).digest
    assert books.release(NAME) == ["101", "102"]
    assert state(books) == {m: ("waiting", None) for m in ("100", "101", "102")}
    assert books.digest(d)["outcome"] == "released"


def test_an_agent_n_release_deletes_its_rows(books):
    books.hand("agent-3", 101, 3)
    assert books.release("agent-3", ephemeral=True) == []
    assert books.rows("agent-3") == []


def test_the_boot_fence_puts_every_open_row_back_and_closes_open_digests(books):
    books.hand(NAME, 101, 3)
    books.hand(OTHER, 102, 4)
    d = books.open_digest(OTHER, 4, [102]).digest
    assert books.fence() == (2, 1)
    assert state(books) == {"101": ("waiting", None)}
    assert state(books, OTHER) == {"102": ("waiting", None)}
    assert books.digest(d)["outcome"] == "fenced"


def test_a_fault_inside_the_fence_lands_nothing(books):
    books.hand(NAME, 101, 3)
    books.open_digest(NAME, 3, [101])
    faulted(books, "UPDATE digests SET ended_at", books.fence)


def test_a_fault_inside_a_release_lands_nothing(books):
    books.hand(NAME, 101, 3)
    books.open_digest(NAME, 3, [101])
    faulted(books, "UPDATE digests SET ended_at", lambda: books.release(NAME))


def test_the_books_serve_many_threads_on_one_connection(books):
    errors = []

    def work(n):
        try:
            for i in range(50):
                mid = n * 1000 + i
                books.hand(NAME, mid, n)
                d = books.open_digest(NAME, n, [mid]).digest
                books.turn_ended(NAME, [d], [])
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=work, args=(n,)) for n in range(1, 7)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == [] and books.rows(NAME) == []


def test_read_cursor_reads_from_outside_the_daemon(books, tmp_path):
    books.hand(NAME, 101, 3)
    books.turn_ended(NAME, [books.open_digest(NAME, 3, [101]).digest], [])
    got = books_mod.read_cursor(NAME, path=tmp_path / "comms.db")
    assert got["cursor"] == "101"
    assert books_mod.read_cursor(OTHER, path=tmp_path / "comms.db") is None


# ------------------------------------------------------------------ withdraw, sweep

def _message(books, mid, *, expires=None):
    books._conn.execute(
        "INSERT INTO messages(id, room_id, author_id, author_kind, author_display, "
        "content, timestamp, expires_at) VALUES (?, 'r', 'a', 'identity', 'a', 'x', 't', ?)",
        (mid, expires))


def _withdrawn_at(books, mid):
    return books._conn.execute("SELECT withdrawn_at FROM messages WHERE id = ?",
                               (mid,)).fetchone()[0]


@pytest.mark.parametrize("needle", ["DELETE FROM queue WHERE message_id",
                                    "UPDATE messages SET withdrawn_at"])
def test_a_fault_inside_withdraw_lands_nothing(books, needle):
    _message(books, 101)
    books.hand(NAME, 101, 3)
    books.add(OTHER, 101)
    faulted(books, needle, lambda: books.withdraw(101, unrouted=["third@proj-a"]))
    assert _withdrawn_at(books, 101) is None
    done = books.withdraw(101, unrouted=["third@proj-a"])
    assert done.written and done.withdrawn == sorted([NAME, OTHER, "third@proj-a"])
    assert _withdrawn_at(books, 101) is not None


def test_a_fault_inside_the_sweep_lands_nothing(books, clock):
    _message(books, 101, expires=int(clock.t) - 1)
    books.add(NAME, 101)
    books.add(OTHER, 101)
    books.add(NAME, 102)
    faulted(books, "INSERT OR IGNORE INTO dropped",
            lambda: books.sweep(clock.t, {102: int(clock.t) - 1}))
    swept = books.sweep(clock.t, {102: int(clock.t) - 1})
    assert sorted(swept) == sorted([(NAME, "101"), (NAME, "102"), (OTHER, "101")])
    assert books.rows() == []


def test_each_expired_recipient_gets_one_durable_obligation(books, clock):
    _message(books, 101, expires=int(clock.t) - 1)
    books.add(NAME, 101)
    books.add(OTHER, 101)
    assert sorted(books.sweep(clock.t)) == sorted([(NAME, "101"), (OTHER, "101")])
    notices = books.expiry_notices()
    assert sorted((n.message_id, n.expired_recipient, n.source_author, n.source_sent_at,
                   n.state) for n in notices) == [
                       ("101", OTHER, "a", "t", "pending"),
                       ("101", NAME, "a", "t", "pending")]
    assert books.sweep(clock.t) == []
    assert len(books.expiry_notices()) == 2


def test_drop_gone_and_digest_expiry_share_the_same_obligation_key(books, clock):
    _message(books, 101, expires=int(clock.t) - 1)
    books.hand(NAME, 101, 3)
    opened = books.open_digest(NAME, 3, [101])
    assert opened.dropped == [{"id": "101", "reason": "expired"}]
    assert [(n.message_id, n.expired_recipient) for n in books.expiry_notices()] == [
        ("101", NAME)]
    assert books.drop_gone(NAME, [101], books_mod.EXPIRED) == ["101"]
    assert len(books.expiry_notices()) == 1


def test_reconcile_finds_a_late_expired_drop_without_a_high_water(books):
    books._conn.execute("INSERT INTO dropped(message_id, name, reason, at) "
                        "VALUES (9, ?, 'expired', 'late')", (NAME,))
    assert books.reconcile_expiry_notices() == 1
    assert [(n.message_id, n.expired_at) for n in books.expiry_notices()] == [("9", "late")]
    assert books.reconcile_expiry_notices() == 0


def test_an_expiry_obligation_and_its_drop_land_in_the_deletion_transaction(books, clock):
    _message(books, 101, expires=int(clock.t) - 1)
    books.add(NAME, 101)
    faulted(books, "INSERT OR IGNORE INTO expiry_notices",
            lambda: books.sweep(clock.t))
    assert state(books) == {"101": ("waiting", None)}


def test_delete_racing_open_digest_ends_withdrawn_or_in_a_digest(books):
    """The author's delete and the adapter's `open_digest`, from two threads at once, a
    thousand times: every message ends either withdrawn, with no row left, or in the
    digest, with the delete answering it delivered. Never both, never neither."""
    rounds = 1000
    go = threading.Barrier(3, timeout=10)
    done = threading.Barrier(3, timeout=10)
    current: dict = {}
    errors: list = []

    def worker(act):
        try:
            for _ in range(rounds):
                go.wait()
                current[act] = (books.withdraw(current["mid"]) if act == "delete"
                                else books.open_digest(NAME, 3, [current["mid"]]))
                done.wait()
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)
            go.abort()
            done.abort()

    threads = [threading.Thread(target=worker, args=(a,), daemon=True)
               for a in ("delete", "open")]
    for t in threads:
        t.start()
    outcomes = {"withdrawn": 0, "digested": 0}
    for i in range(rounds):
        mid = 10_000 + i
        books.hand(NAME, mid, 3)
        current.clear()
        current["mid"] = mid
        go.wait()
        done.wait()
        withdrawn, opened = current["delete"], current["open"]
        rows = {r.message_id: r.state for r in books.rows(NAME)}
        if opened.ids == [str(mid)]:
            assert withdrawn.withdrawn == [] and withdrawn.delivered == [NAME], i
            assert not withdrawn.written and rows == {str(mid): "in_digest"}, i
            outcomes["digested"] += 1
        else:
            assert opened.ids == [] and withdrawn.withdrawn == [NAME], i
            assert opened.dropped == [{"id": str(mid), "reason": "withdrawn"}], i
            assert withdrawn.delivered == [] and rows == {}, i
            outcomes["withdrawn"] += 1
        # The digested message's row goes, so the next round starts on its own row.
        books.turn_ended(NAME, [opened.digest], [])
    for t in threads:
        t.join(timeout=10)
    assert errors == []
    assert sum(outcomes.values()) == rounds


# ------------------------------------------------------------------ hands

def where(books, mid, name=NAME) -> str:
    """`queue` or `hand`: a message in flight is in exactly one of them."""
    row = books.has_row(name, mid) is not None
    hand = books.open_hand(name, message_id=mid) is not None
    assert row != hand, f"{mid} is in {'both' if row else 'neither'}"
    return "queue" if row else "hand"


def _take(books, mid=101, launch="launch-1"):
    return books.take_hand(NAME, mid, launch=launch, adapter="grok", binding_id=3)


def test_a_hand_takes_the_row_and_keeps_its_first_queued_at(books, clock):
    books.add(NAME, 101)
    queued_at = books.rows(NAME)[0].queued_at
    clock.t += 600
    hand = _take(books)
    assert (hand.message_id, hand.launch, hand.adapter, hand.queued_at) == (
        "101", "launch-1", "grok", queued_at)
    assert where(books, 101) == "hand" and hand.is_open
    clock.t += 600
    moved = books.put_back(hand.id, books_mod.REFUSED, by=NAME, reason="busy")
    assert moved.moved and moved.dropped is None and where(books, 101) == "queue"
    assert books.rows(NAME)[0].queued_at == queued_at
    assert books.put_back_ids(NAME) == {"101"}


def test_a_hand_takes_no_row_in_a_digest_and_none_that_is_gone(books):
    books.hand(NAME, 101, 3)
    books.open_digest(NAME, 3, [101])
    assert _take(books) is None and _take(books, 102) is None
    assert books.open_hands() == []


@pytest.mark.parametrize("move, needle", [
    ("take", "DELETE FROM queue WHERE name"),
    ("take", "INSERT INTO hands"),
    ("seen", "UPDATE hands SET ended_at"),
    ("seen", "INSERT INTO digests"),
    ("seen", "INSERT INTO cursors"),
    ("put back", "UPDATE hands SET ended_at"),
    ("put back", "INSERT OR IGNORE INTO queue"),
    ("put back withdrawn", "DELETE FROM queue WHERE name"),
    ("put back withdrawn", "INTO dropped"),
    ("put back expired", "INTO expiry_notices"),
    ("send again", "UPDATE hands SET ended_at"),
    ("send again", "INSERT OR IGNORE INTO queue"),
    ("let go", "UPDATE hands SET ended_at"),
])
def test_a_fault_in_any_step_of_a_hand_move_leaves_it_where_it_was(books, clock, move,
                                                                    needle):
    books.add(NAME, 101)
    _message(books, 101, expires=int(clock.t) + 60)
    if move != "take":
        hand = _take(books)
    if move == "put back withdrawn":
        books.withdraw(101)
    if move == "put back expired":
        clock.t += 120
    calls = {
        "take": lambda: _take(books),
        "seen": lambda: books.end_seen(hand.id, text="t", by=NAME),
        "put back": lambda: books.put_back(hand.id, books_mod.NEVER_HAD_IT),
        "put back withdrawn": lambda: books.put_back(hand.id, books_mod.REFUSED),
        "put back expired": lambda: books.put_back(hand.id, books_mod.REFUSED),
        "send again": lambda: books.choose(NAME, 101, books_mod.SENT_AGAIN, by="lead"),
        "let go": lambda: books.choose(NAME, 101, books_mod.LET_GO, by="lead"),
    }
    before = where(books, 101)
    faulted(books, needle, calls[move])
    assert where(books, 101) == before
    calls[move]()                                  # and whole, once nothing fails
    if move == "take":
        assert where(books, 101) == "hand"
    elif move in ("put back", "send again"):
        assert where(books, 101) == "queue"
    else:
        assert books.has_row(NAME, 101) is None and books.open_hands() == []


def test_seen_writes_one_answered_digest_and_takes_the_ack(books):
    books.add(NAME, 101)
    hand = _take(books)
    moved = books.end_seen(hand.id, text="[lead] hello", by=NAME)
    assert moved.moved and moved.hand.ended == books_mod.SEEN
    digest = books.last_digest(NAME)
    assert (digest["ids"], digest["text"], digest["outcome"]) == (
        ["101"], "[lead] hello", books_mod.ANSWER)
    assert books.cursor(NAME) == "101"
    assert not books.end_seen(hand.id).moved, "an ended hand changes nothing"


def test_let_go_and_an_open_hand_move_no_cursor(books):
    books.add(NAME, 101)
    hand = _take(books)
    assert books.cursor(NAME) is None
    moved = books.choose(NAME, 101, books_mod.LET_GO, by="lead")
    assert (moved.moved, moved.hand.ended, moved.hand.ended_by) == (True, "let-go", "lead")
    assert books.cursor(NAME) is None and books.hand_of(hand.id).ended_at


def test_the_first_choice_wins_and_a_sighting_wins_over_both(books):
    books.add(NAME, 101)
    books.add(NAME, 102)
    seen = _take(books, 101)
    books.end_seen(seen.id)
    moved = books.choose(NAME, 101, books_mod.SENT_AGAIN, by="lead")
    assert (moved.moved, moved.hand.ended) == (False, books_mod.SEEN)
    _take(books, 102, launch="launch-2")
    assert books.choose(NAME, 102, books_mod.LET_GO, by="a").moved
    second = books.choose(NAME, 102, books_mod.SENT_AGAIN, by="b")
    assert (second.moved, second.hand.ended, second.hand.ended_by) == (False, "let-go", "a")
    assert books.choose(NAME, 103, books_mod.LET_GO, by="a") is None


def test_no_row_is_made_again_beside_any_hand_of_the_message(books):
    books.add(NAME, 101)
    hand = _take(books)
    assert books.add(NAME, 101) is False
    books.hand(NAME, 101, 3)
    assert books.has_row(NAME, 101) is None and books.hand_blocks(NAME, 101)
    books.end_seen(hand.id)
    assert books.add(NAME, 101) is False and books.has_row(NAME, 101) is None
    assert books.has_hand(NAME, 101) and not books.has_hand(OTHER, 101)


def test_a_withdrawal_kept_on_a_hand_drops_it_when_put_back_and_not_when_seen(books):
    for mid in (101, 102):
        _message(books, mid)
        books.add(NAME, mid)
    back, seen = _take(books, 101), _take(books, 102, launch="launch-2")
    for mid in (101, 102):
        done = books.withdraw(mid)
        assert (done.written, done.handed) == (False, [NAME])
        assert _withdrawn_at(books, mid) is None
    moved = books.put_back(back.id, books_mod.REFUSED)
    assert moved.dropped == books_mod.WITHDRAWN
    assert books.dropped_reason(NAME, 101) == books_mod.WITHDRAWN
    assert books.end_seen(seen.id).moved
    assert books.dropped_reason(NAME, 102) is None


def test_the_fence_and_a_release_leave_hands_as_they_are(books):
    books.add(NAME, 101)
    hand = _take(books)
    books.release(NAME)
    books.fence()
    assert books.open_hands() == [books.hand_of(hand.id)]
    assert books.has_row(NAME, 101) is None


def test_retention_holds_a_message_with_an_open_hand(books):
    books.add(NAME, 101)
    hand = _take(books)
    assert books.held_ids() == {"101"}
    books.end_seen(hand.id)
    assert books.held_ids() == set()


def test_a_refusal_reason_lasts_until_a_hand_of_the_message_is_seen(books):
    books.add(NAME, 101)
    first = _take(books)
    books.put_back(first.id, books_mod.REFUSED, reason="busy")
    second = _take(books)
    assert books.refused_reason(NAME, 101)[0] == "busy"
    books.put_back(second.id, books_mod.NEVER_HAD_IT)
    assert books.refused_reason(NAME, 101)[0] == "busy"
    books.end_seen(_take(books).id)
    assert books.refused_reason(NAME, 101) is None


def test_told_is_noted_once(books):
    books.add(NAME, 101)
    hand = _take(books)
    assert books.note_told(hand.id, ["lead", "herald"])
    assert not books.note_told(hand.id, [])
    assert books.hand_of(hand.id).told_to == "lead herald"
