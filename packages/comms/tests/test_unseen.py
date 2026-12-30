"""Messages sent into a terminal that hasn't shown them: the daemon's side.

A session whose harness takes texts in its own terminal binds with `asks: true` and
asks before each step (`hand_next`, `hand_report`). These tests play that side with a
bare client on the daemon's socket, which keeps no state of its own, and read comms'
store from outside to see where each message is: in its recipient's queue row, or in an
open `hands` row, never both and never neither. Time is the rig's clock; the notices'
timer is run by hand (`Watch.check`), and the teller is a fake that keeps each key once,
as the real one does, but in the tests of a send that doesn't go, which use the real one
over a fake send."""

from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from types import SimpleNamespace

import pytest
from conftest import (as_frames, projects_root, put_cursor, store_rows, synced, wait_until,
                      warm_session, write_config, write_transcript)

from moxi import doctor as moxi_doctor, exit as moxi_exit
from moxi_comms import machine_line, name_holders, pagereads, teller, unseen, wire
from moxi_comms.client import DaemonClient, DaemonError
from moxi_comms.daemon import Daemon
from moxi_comms.mcp import tools as mcp_tools
from moxi_comms.paths import daemon_socket
from moxi_comms.store import books, open_read

RECIPIENT = "helper"
SENDER = "lead"
CONNECTOR = "herald"           # a standing global name in the rig
LAUNCH = "launch-one"
NEW_LAUNCH = "launch-two"
FIVE_MINUTES_S = unseen.NOTICE_AFTER_S
REAL_TELL = teller.tell         # before `told` puts its fake there


# --------------------------------------------------------------------------- the kit

class Terminal:
    """The session's side of a harness that takes texts in its own terminal: a bare
    client bound with `asks` (or without), keeping every push it is sent and nothing
    else."""

    def __init__(self, name: str = RECIPIENT, *, launch: str = LAUNCH, asks: bool = True,
                 session_id: str | None = None):
        self.frames: list = []
        self.client = DaemonClient(daemon_socket(), on_push=as_frames(self.frames)).connect()
        frame = {"name": name, "global": True, "adapter": "claude-shim", "claim": launch,
                 "session_id": session_id or warm_session(),
                 "projects_root": str(projects_root())}
        if asks:
            frame["asks"] = True
        self.answer = self.client.call("bind", frame)
        assert wait_until(lambda: any(f["op"] == "replay_complete" for f in self.frames))

    def pushed(self) -> list:
        """The ids the daemon pushed to this session, in order."""
        synced(self.client)
        return [f["payload"]["message_id"] for f in self.frames if f["op"] == "deliver"]

    def wait_pushed(self, mid: str, times: int = 1) -> None:
        assert wait_until(lambda: self.pushed().count(mid) >= times), (mid, self.pushed())

    def ask(self, *, can: bool = True, message_id: str | None = None, code=None,
            reason=None) -> dict:
        params: dict = {"can": can}
        for key, value in (("message_id", message_id), ("code", code), ("reason", reason)):
            if value is not None:
                params[key] = value
        return self.client.call("hand_next", params)

    def go(self, mid: str) -> dict:
        self.wait_pushed(mid)
        answer = self.ask(message_id=mid)
        assert answer["do"] == "go", answer
        return answer

    def report(self, hand, state: str, *, reason=None, text=None) -> dict:
        params: dict = {"hand": hand, "state": state}
        if reason is not None:
            params["reason"] = reason
        if text is not None:
            params["text"] = text
        return self.client.call("hand_report", params)

    def close(self) -> None:
        self.client.close()


@pytest.fixture
def terminal(rig, monkeypatch):
    """`terminal(**Terminal's keywords)`: a session that asks, closed at the end. It binds as
    the daemon lets it without the connector module, so a name the connector acts for binds
    too."""
    made: list = []

    def open_(name: str = RECIPIENT, **kwargs) -> Terminal:
        with monkeypatch.context() as absent:
            absent.setattr(name_holders, "connector_installed", lambda: False)
            t = Terminal(name, **kwargs)
        made.append(t)
        return t

    yield open_
    for t in made:
        t.close()


@pytest.fixture(autouse=True)
def told(monkeypatch) -> list:
    """Every notice told under `comms-notices`, each key once, as the teller keeps it."""
    sends: list = []
    keys: set = set()

    def tell(module, name, key, to, text, **kwargs):
        assert (module, name) == (unseen.MODULE, unseen.SENDER)
        key = tuple(key)
        if key in keys:
            return SimpleNamespace(already_told=True, state="sent", sends=())
        keys.add(key)
        sends.append(SimpleNamespace(key=key, to=list(to), text=text,
                                     fields=kwargs.get("fields")))
        return SimpleNamespace(already_told=False, state="sent", sends=())

    monkeypatch.setattr(teller, "tell", tell)
    return sends


@pytest.fixture
def posts(rig, told, monkeypatch) -> SimpleNamespace:
    """The real teller, on the rig's clock, over a fake send: `posts.outcomes` is what
    each send comes to, in order (the last one repeats), and `posts.made` who each went
    to."""
    kept = SimpleNamespace(outcomes=["sent"], made=[])

    def send_as(module, name, to, text, **kwargs):
        assert (module, name) == (unseen.MODULE, unseen.SENDER)
        outcome = kept.outcomes[min(len(kept.made), len(kept.outcomes) - 1)]
        kept.made.append(list(to))
        refusal = None if outcome == "sent" else SimpleNamespace(code=outcome, text=outcome)
        return SimpleNamespace(
            outcome=outcome, refusal=refusal, message_id="1", recipients=[
                SimpleNamespace(qualified=n, delivery="live") for n in to])

    monkeypatch.setattr(teller, "tell", REAL_TELL)
    monkeypatch.setattr(teller, "_send_as", send_as)
    monkeypatch.setattr(teller, "_clock", rig.clock)
    return kept


@pytest.fixture
def connector():
    """The operator's connector is `herald`, a standing name; no queue owner."""
    write_config(None, f'[connector]\nidentity = "{CONNECTOR}"\n[policy]\nqueue_owner = ""\n')
    return CONNECTOR


def post(rig, text: str, *, to=RECIPIENT, author=SENDER, **kw) -> str:
    return rig.record.post_as_identity(
        author, rig.names_channel, machine_line.compose([to], text, **kw)).id


def reboot(rig) -> Daemon:
    rig.daemon.stop()
    rig.daemon = Daemon(rig.record, clock=rig.clock, start_trim_thread=False).start()
    return rig.daemon


def place(mid: str, name: str = RECIPIENT) -> str:
    """Where `mid` is for `name` in the store: `queue`, `hand`, `both` or `neither`."""
    row = any(m == str(mid) for m, _, _ in store_rows(name))
    hand = bool(books.read_hands(name=name, message_id=mid))
    return {(True, False): "queue", (False, True): "hand", (True, True): "both",
            (False, False): "neither"}[(row, hand)]


def hands_of(mid: str, name: str = RECIPIENT) -> list:
    return books.read_hands(name=name, message_id=mid, open_only=False)


def tables() -> tuple:
    """The queue and hands tables as they stand, from outside the daemon."""
    conn = open_read()
    try:
        return (conn.execute("SELECT * FROM queue ORDER BY name, message_id").fetchall(),
                conn.execute("SELECT * FROM hands ORDER BY id").fetchall())
    finally:
        conn.close()


def check(rig) -> None:
    """One pass of the notices' timer, by the rig's clock."""
    rig.daemon.unseen.check()


def tell_hand_due(rig, t: Terminal, hand) -> None:
    """Past the five minutes, and the one look the notice waits for."""
    rig.clock.advance(FIVE_MINUTES_S + 1)
    check(rig)
    t.report(hand, unseen.NOT_YET)
    check(rig)


# --------------------------------------------------------------------------- the bind

def test_a_bind_that_asks_is_answered_asks_and_names_its_claim(rig, terminal):
    t = terminal()
    assert t.answer["asks"] is True
    plain = terminal("plain", launch="launch-plain", asks=False)
    assert "asks" not in plain.answer
    client = DaemonClient(daemon_socket()).connect()
    try:
        for frame in ({"name": "noclaim", "global": True, "asks": True},
                      {"name": "auto", "asks": True, "claim": "launch-auto"}):
            with pytest.raises(DaemonError) as refused:
                client.call("bind", frame)
            assert refused.value.code == wire.INVALID_PARAMS
    finally:
        client.close()


def test_a_binding_without_asks_is_refused_the_adapter_methods(rig, terminal):
    plain = terminal(asks=False)
    for method, params in (("hand_next", {"can": True}),
                           ("hand_report", {"hand": 1, "state": "shown"})):
        with pytest.raises(DaemonError) as refused:
            plain.client.call(method, params)
        assert refused.value.code == wire.INVALID_PARAMS


# --------------------------------------------------------------------------- hand_next

def test_while_the_tool_cannot_take_a_text_nothing_is_written(rig, terminal):
    t = terminal()
    mid = post(rig, "one")
    t.wait_pushed(mid)
    before = tables()
    for _ in range(3):
        assert t.ask(can=False, message_id=mid, reason="an approval is open") == {
            "do": "nothing"}
    assert t.ask() == {"do": "nothing"}
    assert tables() == before
    assert place(mid) == "queue"


def test_go_moves_the_message_to_an_open_hand_and_a_repeat_brings_the_same_hand(
        rig, terminal):
    t = terminal()
    mid = post(rig, "one")
    go = t.go(mid)
    assert go["message_id"] == mid and go["payload"]["text"] == "one"
    assert "sent_again" not in go["payload"]
    assert place(mid) == "hand"
    with rig.daemon._lock:
        b = rig.daemon.bindings[RECIPIENT]
        assert mid not in b.delivered and mid not in b.window
        assert mid not in rig.daemon.queue.get(RECIPIENT, {})
    for asked in ({}, {"message_id": mid}):
        again = t.ask(**asked)
        assert again["do"] == "look" and again["hand"] == go["hand"]
    assert len(hands_of(mid)) == 1


def test_a_hand_next_right_after_a_bind_brings_the_open_hand_back(rig, terminal):
    t = terminal()
    mid = post(rig, "one")
    hand = t.go(mid)["hand"]
    t.close()
    again = terminal()
    first = again.ask()
    assert (first["do"], first["hand"], first["message_id"]) == ("look", hand, mid)
    assert again.ask() == first


def test_an_id_with_no_row_is_dropped_and_the_next_one_goes(rig, terminal):
    t = terminal()
    first, second = post(rig, "one"), post(rig, "two")
    t.wait_pushed(second)
    rig.daemon.books.drop(RECIPIENT, [first])        # its row went (an ack elsewhere)
    dropped = t.ask(message_id=first)
    assert (dropped["do"], dropped["message_id"]) == ("drop", first)
    assert t.ask(message_id=second)["do"] == "go"


def test_an_id_this_binding_was_not_pushed_or_in_a_digest_is_dropped(rig, terminal):
    t = terminal()
    held = post(rig, "for the next turn", next_turn=True)   # queued, not pushed
    assert wait_until(lambda: place(held) == "queue")
    assert t.ask(message_id=held) == {"do": "drop", "message_id": held,
                                      "reason": "not-handed"}
    mid = post(rig, "in a digest")
    t.wait_pushed(mid)
    t.client.call("open_digest", {"ids": [mid]})
    assert t.ask(message_id=mid)["do"] == "drop"
    assert place(mid) == "queue" and place(held) == "queue"


def test_a_failed_write_answers_an_error_and_changes_nothing(rig, terminal, monkeypatch):
    t = terminal()
    mid = post(rig, "one")
    t.wait_pushed(mid)

    def broken(*args, **kwargs):
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(rig.daemon.books, "take_hand", broken)
    with pytest.raises(DaemonError):
        t.ask(message_id=mid)
    assert place(mid) == "queue"
    with rig.daemon._lock:
        assert mid in rig.daemon.bindings[RECIPIENT].delivered
    monkeypatch.undo()
    assert t.ask(message_id=mid)["do"] == "go"


# --------------------------------------------------------------------------- hand_report

def test_shown_ends_the_hand_seen_with_its_digest_and_the_ack(rig, terminal):
    t = terminal()
    mid = post(rig, "one")
    hand = t.go(mid)["hand"]
    answer = t.report(hand, unseen.SHOWN, text="[lead] one")
    assert (answer["state"], answer["moved"], answer["ended_by"]) == ("seen", True,
                                                                      RECIPIENT)
    assert place(mid) == "neither" and hands_of(mid)[0].ended == books.SEEN
    assert books.read_cursor(RECIPIENT)["cursor"] == mid
    digest = rig.daemon.books.last_digest(RECIPIENT)
    assert (digest["ids"], digest["text"], digest["outcome"]) == ([mid], "[lead] one",
                                                                  "answer")
    with rig.daemon._lock:
        assert rig.daemon.injected_through[RECIPIENT] == mid
    again = t.report(hand, unseen.REFUSED, reason="late")
    assert (again["state"], again["moved"]) == ("seen", False)


def test_a_report_counts_only_from_the_launch_of_its_hand(rig, terminal):
    t = terminal()
    mid = post(rig, "one")
    hand = t.go(mid)["hand"]
    t.close()
    other = terminal(launch=NEW_LAUNCH)
    with pytest.raises(DaemonError) as refused:
        other.report(hand, unseen.SHOWN)
    assert refused.value.code == wire.INVALID_PARAMS
    assert books.read_hands(name=RECIPIENT)[0].id == hand


def test_not_yet_changes_nothing(rig, terminal):
    t = terminal()
    mid = post(rig, "one")
    hand = t.go(mid)["hand"]
    before = tables()
    answer = t.report(hand, unseen.NOT_YET)
    assert (answer["state"], answer["moved"]) == ("open", False)
    assert tables() == before


# --------------------------------------------------------------------------- one launch

def test_an_open_hand_outlives_an_unbind_a_restart_and_a_new_launch(rig, terminal):
    t = terminal()
    mid, behind = post(rig, "one"), post(rig, "two")
    hand = t.go(mid)["hand"]
    t.wait_pushed(behind)
    assert t.ask(message_id=behind)["do"] == "look", "its own launch gets nothing else"
    t.close()
    assert wait_until(lambda: RECIPIENT not in rig.daemon.bindings)
    assert place(mid) == "hand"
    reboot(rig)
    assert place(mid) == "hand" and place(behind) == "queue"
    fresh = terminal(launch=NEW_LAUNCH)
    fresh.wait_pushed(behind)
    assert mid not in fresh.pushed()
    assert fresh.ask(message_id=behind)["do"] == "go", "a new launch gets the rest"
    assert books.read_hands(name=RECIPIENT, message_id=mid)[0].id == hand


@pytest.mark.parametrize("event, releases", [
    ("turn", True), ("answered", True), ("hand_in_failed", False),
    ("look", True), ("relook", False), ("ready", True)])
def test_a_turn_end_while_a_hand_is_open_neither_queues_nor_pushes_it(
        rig, terminal, event, releases):
    t = terminal()
    mid = post(rig, "one")
    t.go(mid)
    other = post(rig, "waits for a turn", next_turn=True)
    assert wait_until(lambda: place(other) == "queue")
    if event in ("turn", "answered", "hand_in_failed"):
        params = {"handled": [], "unhandled": [], "turned": True}
        if event != "turn":
            params[event] = True
        t.client.call("turn_ended", params)
    elif event == "ready":
        t.client.notify("ready", {"source": "startup"})
    else:
        t.client.notify(event, {})
    synced(t.client)
    rig.daemon.sweep_expired()
    if releases:
        t.wait_pushed(other)
    assert t.pushed().count(mid) == 1
    assert place(mid) == "hand"
    assert mid not in {m for m, _, _ in store_rows(RECIPIENT)}
    with rig.daemon._lock:
        assert mid not in rig.daemon.queue.get(RECIPIENT, {})


# --------------------------------------------------------------------------- the choice

@pytest.mark.parametrize("restart", ["none", "daemon", "client", "both"])
def test_after_let_go_the_next_goes_and_after_send_again_the_same_with_its_mark(
        rig, terminal, restart):
    t = terminal()
    first, second = post(rig, "one"), post(rig, "two")
    t.go(first)
    code, out = rig.cli(["unseen", "--let-go", first, RECIPIENT, "--as", SENDER])
    assert code == moxi_exit.OK and "let go" in out, out
    t = _restarted(rig, terminal, t, restart)
    t.wait_pushed(second)
    assert t.go(second)["message_id"] == second
    code, out = rig.cli(["unseen", "--send-again", second, RECIPIENT, "--as", SENDER])
    assert code == moxi_exit.OK and "sent again" in out, out
    assert place(second) == "queue"
    t = _restarted(rig, terminal, t, restart)
    again = t.go(second)
    assert again["payload"]["sent_again"] is True
    assert [h.ended for h in hands_of(second)] == [books.SENT_AGAIN, None]
    assert hands_of(first)[0].ended == books.LET_GO
    assert hands_of(first)[0].ended_by == SENDER


def _restarted(rig, terminal, t: Terminal, restart: str) -> Terminal:
    if restart in ("daemon", "both"):
        reboot(rig)
    if restart in ("client", "both", "daemon"):
        t.close()
        return terminal()
    return t


def test_a_sighting_before_a_choice_wins_and_the_first_choice_wins(rig, terminal):
    t = terminal()
    seen, chosen = post(rig, "one"), post(rig, "two")
    t.report(t.go(seen)["hand"], unseen.SHOWN)
    code, out = rig.cli(["unseen", "--send-again", seen, RECIPIENT, "--as", SENDER])
    assert code == moxi_exit.OK and "It was seen at" in out and "Nothing was changed" in out
    assert place(seen) == "neither" and hands_of(seen)[0].ended == books.SEEN
    t.go(chosen)
    code, _ = rig.cli(["unseen", "--let-go", chosen, RECIPIENT, "--as", "someone"])
    assert code == moxi_exit.OK
    code, out = rig.cli(["unseen", "--send-again", chosen, RECIPIENT, "--as", SENDER])
    assert "already let-go by someone" in out, out
    assert [h.ended for h in hands_of(chosen)] == [books.LET_GO]


def test_with_the_daemon_down_a_choice_changes_nothing_and_exits_75(rig, terminal):
    t = terminal()
    mid = post(rig, "one")
    hand = t.go(mid)["hand"]
    rig.daemon.stop()
    before = tables()
    code, out = rig.cli(["unseen", "--let-go", mid, RECIPIENT, "--as", SENDER])
    assert code == moxi_exit.TEMPFAIL == 75 and "Nothing was changed" in out, out
    assert tables() == before
    code, out = rig.cli(["unseen", "--json"])
    assert code == moxi_exit.OK
    assert [h["hand"] for h in json.loads(out)["unseen"]] == [hand]
    reboot(rig)


def test_a_choice_for_a_message_never_sent_is_refused(rig, terminal):
    terminal()
    mid = post(rig, "one")
    code, out = rig.cli(["unseen", "--let-go", mid, RECIPIENT, "--as", SENDER])
    assert code == moxi_exit.REFUSED and "never sent" in out, out
    code, _ = rig.cli(["unseen", "--let-go", mid, RECIPIENT])
    assert code == moxi_exit.USAGE


def test_the_list_says_none_and_shows_each_open_hand(rig, terminal):
    code, out = rig.cli(["unseen"])
    assert code == moxi_exit.OK and "No message" in out
    t = terminal()
    mid = post(rig, "one")
    t.go(mid)
    code, out = rig.cli(["unseen"])
    assert f"message {mid} to {RECIPIENT}" in out, out


# --------------------------------------------------------------------------- put back

def test_refused_then_able_goes_again_at_once_to_an_idle_session(rig, terminal):
    t = terminal()
    mid = post(rig, "one")
    hand = t.go(mid)["hand"]
    answer = t.report(hand, unseen.REFUSED, reason="the prompt is busy")
    assert (answer["state"], answer["refused"]) == ("refused", "the prompt is busy")
    assert place(mid) == "queue"
    t.wait_pushed(mid, times=2)
    assert t.go(mid)["hand"] != hand
    queued_at = {h.queued_at for h in hands_of(mid)}
    assert len(queued_at) == 1, "the first queued_at is kept"


def test_a_hand_written_before_its_answer_was_lost_comes_back_and_goes_again(
        rig, terminal):
    t = terminal()
    mid = post(rig, "one")
    t.wait_pushed(mid)
    # The row is written and the daemon dies before its answer reaches the session.
    rig.daemon.books.take_hand(RECIPIENT, mid, launch=LAUNCH, adapter="claude-shim")
    reboot(rig)
    t.close()
    t = terminal()
    look = t.ask()
    assert (look["do"], look["message_id"]) == ("look", mid)
    t.report(look["hand"], unseen.NEVER_HAD_IT)
    t.wait_pushed(mid)
    assert t.go(mid)["message_id"] == mid


@pytest.mark.parametrize("how", ["bind", "restart", "cold"])
def test_a_put_back_held_message_goes_at_the_next_bind_whatever_holds_it(
        rig, terminal, how):
    t = terminal()
    mid = post(rig, "for the next turn", next_turn=True)
    assert wait_until(lambda: place(mid) == "queue")
    t.client.call("turn_ended", {"handled": [], "unhandled": [], "answered": True})
    hand = t.go(mid)["hand"]
    t.close()
    assert wait_until(lambda: RECIPIENT not in rig.daemon.bindings)
    code, out = rig.cli(["unseen", "--send-again", mid, RECIPIENT, "--as", SENDER])
    assert code == moxi_exit.OK, out
    assert place(mid) == "queue" and hands_of(mid)[0].id == hand
    if how == "restart":
        reboot(rig)
    session = str(uuid.uuid4()) if how == "cold" else None     # no transcript: unknown
    t = terminal(session_id=session)
    t.wait_pushed(mid)


def test_a_put_back_message_takes_its_place_in_a_full_window(rig, terminal, monkeypatch):
    from moxi_comms import daemon as daemon_mod

    monkeypatch.setattr(daemon_mod, "WINDOW", 1)
    t = terminal()
    first, second = post(rig, "one"), post(rig, "two")
    hand = t.go(first)["hand"]
    t.wait_pushed(second)
    third = post(rig, "three")
    assert wait_until(lambda: third in rig.daemon.bindings[RECIPIENT].overflow)
    t.report(hand, unseen.NEVER_HAD_IT)
    t.wait_pushed(first, times=2)
    assert third not in t.pushed()


# --------------------------------------------------------------------------- routing

@pytest.mark.parametrize("ending", ["open", "seen", "let-go"])
def test_routing_again_below_the_mark_leaves_a_sent_message_alone(rig, terminal, ending):
    write_config(None, "block = true\n")
    skips = rig.daemon._skips
    earlier = post(rig, "kept back", to="someone-else")
    assert wait_until(lambda: rig.daemon._skips > skips), "routing met the block"
    write_config(None, "block = false\n")
    t = terminal()
    mid = post(rig, "one", expires_at=int(rig.clock()) + 600)
    hand = t.go(mid)["hand"]
    assert rig.daemon.books.routed_through() < int(earlier)
    if ending == "seen":
        t.report(hand, unseen.SHOWN)
    elif ending == "let-go":
        rig.cli(["unseen", "--let-go", mid, RECIPIENT, "--as", SENDER])
    rig.clock.advance(700)                       # and now past its expiry too
    _route_again(rig, t)
    t.close()
    fresh = terminal()                           # its bind's release has run
    assert mid not in fresh.pushed()
    assert mid not in {m for m, _, _ in store_rows(RECIPIENT)}
    assert books.read_dropped(RECIPIENT, mid) is None
    assert not rig.daemon.books.expiry_notices()


def _route_again(rig, t: Terminal) -> None:
    """A rescan in a live daemon, two at once, and a start with the mark below."""
    rig.daemon.rescan()
    assert t.pushed().count(t.pushed()[0]) == 1
    both = [threading.Thread(target=rig.daemon.rescan) for _ in range(2)]
    for thread in both:
        thread.start()
    for thread in both:
        thread.join()
    assert len(t.pushed()) == len(set(t.pushed()))
    reboot(rig)                                  # start() rescans before it returns


def test_a_kill_before_the_routed_mark_rises_routes_nothing_again(rig, terminal):
    t = terminal()
    mid = post(rig, "one")
    t.go(mid)
    rig.daemon.stop()
    held = books.Books()
    held.open()
    try:
        with held._lock, held._write() as conn:
            conn.execute("UPDATE meta SET value = ? WHERE key = ?",
                         (str(int(mid) - 1), books.META_ROUTED_THROUGH))
    finally:
        held.close()
    reboot(rig)
    assert place(mid) == "hand" and books.read_dropped(RECIPIENT, mid) is None


def test_queue_add_and_claim_look_again_under_the_lock(rig, terminal):
    t = terminal()
    mid = post(rig, "one")
    t.go(mid)
    with rig.daemon._lock:
        rig.daemon._queue_add(RECIPIENT, mid, None)
        assert mid not in rig.daemon.queue.get(RECIPIENT, {})
    payload = rig.daemon._payload_of(mid)
    assert rig.daemon._claim(rig.daemon.bindings[RECIPIENT], payload) == "had"
    assert place(mid) == "hand"


# --------------------------------------------------------------------------- the notice

def test_an_open_hand_is_told_once_to_sender_and_connector_with_the_count(
        rig, terminal, told, connector):
    t = terminal()
    mid, behind = post(rig, "one"), post(rig, "two")
    hand = t.go(mid)["hand"]
    t.wait_pushed(behind)
    tell_hand_due(rig, t, hand)
    assert len(told) == 1
    notice = told[0]
    assert notice.key == ("unseen", str(hand)) and notice.to == [SENDER, CONNECTOR]
    assert f"Message {mid} from {SENDER} to {RECIPIENT}" in notice.text
    assert "1 later message waits behind it" in notice.text
    assert f"--send-again {mid} {RECIPIENT}" in notice.text
    assert books.read_hands(name=RECIPIENT)[0].told_to == f"{SENDER} {CONNECTOR}"
    reboot(rig)
    rig.clock.advance(FIVE_MINUTES_S)
    check(rig)
    assert len(told) == 1


def test_two_senders_messages_go_one_hand_after_the_other_each_told_to_its_sender(
        rig, terminal, told, connector):
    t = terminal()
    first, second = post(rig, "one"), post(rig, "two", author="boss")
    hand = t.go(first)["hand"]
    t.wait_pushed(second)
    assert t.ask(message_id=second)["do"] == "look"     # nothing else while one is open
    tell_hand_due(rig, t, hand)
    t.report(hand, unseen.SHOWN)
    other = t.go(second)["hand"]
    assert other != hand
    tell_hand_due(rig, t, other)
    assert [(n.key, n.to) for n in told if n.key[0] == "unseen"] == [
        (("unseen", str(hand)), [SENDER, CONNECTOR]),
        (("unseen", str(other)), ["boss", CONNECTOR])]


def test_a_crash_between_telling_and_noting_tells_once(rig, terminal, told, connector,
                                                       monkeypatch):
    t = terminal()
    mid = post(rig, "one")
    hand = t.go(mid)["hand"]

    def crash(*args, **kwargs):
        raise sqlite3.OperationalError("killed")

    monkeypatch.setattr(rig.daemon.books, "note_told", crash)
    rig.clock.advance(FIVE_MINUTES_S + 1)
    t.report(hand, unseen.NOT_YET)
    with pytest.raises(sqlite3.OperationalError):
        rig.daemon.unseen._check()
    assert len(told) == 1
    reboot(rig)
    rig.clock.advance(unseen.QUIET_S + 1)
    check(rig)
    assert len(told) == 1 and books.read_hands(name=RECIPIENT)[0].told_at is not None


def test_nothing_is_told_in_the_first_minute_after_a_start_or_a_bind(
        rig, terminal, told, connector):
    t = terminal()
    mid = post(rig, "one")
    hand = t.go(mid)["hand"]
    rig.clock.advance(FIVE_MINUTES_S + 1)
    reboot(rig)
    t.close()
    t = terminal()
    t.report(hand, unseen.NOT_YET)
    check(rig)
    assert told == []
    rig.clock.advance(unseen.QUIET_S)
    check(rig)
    assert len(told) == 1


@pytest.mark.parametrize("who", ["module", "ended-agent", "notice", "no-connector",
                                 "nobody", "recipient-is-owner", "recipient-is-connector",
                                 "recipient-is-sender"])
def test_each_notice_reaches_who_it_should(rig, terminal, told, who):
    owner = RECIPIENT if who == "recipient-is-owner" else "boss"
    ident = RECIPIENT if who == "recipient-is-connector" else CONNECTOR
    if who in ("no-connector", "nobody", "recipient-is-owner"):
        ident = "nobody-bound"
    if who == "nobody":
        owner = ""
    write_config(None, f'[connector]\nidentity = "{ident}"\n'
                       f'[policy]\nqueue_owner = "{owner}"\n')
    t = terminal()
    line = machine_line.compose([RECIPIENT], "one")
    if who == "module":
        mid = rig.record.post_as_reserved("ticker", rig.names_channel, line).id
    elif who == "notice":
        mid = rig.record.post_as_reserved(unseen.SENDER, rig.names_channel, line).id
    elif who == "ended-agent":
        mid = rig.record.post_as_identity("agent-41", rig.names_channel, line).id
    elif who == "recipient-is-sender":
        mid = post(rig, "one", author=RECIPIENT)
    else:
        mid = post(rig, "one")
    hand = t.go(mid)["hand"]
    tell_hand_due(rig, t, hand)
    expected = {"module": [CONNECTOR], "ended-agent": [CONNECTOR], "notice": [CONNECTOR],
                "no-connector": [SENDER, "boss"], "nobody": [SENDER],
                "recipient-is-owner": [SENDER], "recipient-is-connector": [SENDER, "boss"],
                "recipient-is-sender": [CONNECTOR]}
    assert [n.to for n in told] == [expected[who]]


@pytest.mark.parametrize("author, ident, owner", [
    ("ticker", "nobody-bound", ""),
    (unseen.SENDER, RECIPIENT, "boss"),
    (unseen.SENDER, "nobody-bound", "boss")],
    ids=["module", "notice-to-the-connector", "notice-with-no-connector"])
def test_with_nobody_to_tell_moxi_doctor_has_a_row(rig, terminal, told, author, ident,
                                                   owner):
    write_config(None, f'[connector]\nidentity = "{ident}"\n'
                       f'[policy]\nqueue_owner = "{owner}"\n')
    t = terminal()
    line = machine_line.compose([RECIPIENT], "one")
    mid = rig.record.post_as_reserved(author, rig.names_channel, line).id
    hand = t.go(mid)["hand"]
    tell_hand_due(rig, t, hand)
    assert told == []
    rows = unseen.doctor_rows()
    assert [r.state for r in rows] == ["warn"] and mid in rows[0].detail
    assert rows[0].problem == ("A message sent into a terminal has not shown there, "
                               "and nobody was told of it")
    assert rows[0].fix_words == (f"To resend, run moxi comms unseen --send-again {mid} "
                                 f"{RECIPIENT} --as NAME, or end the message with "
                                 f"moxi comms unseen --let-go {mid} {RECIPIENT} --as NAME")
    assert rows[0].fix_command is None


def test_has_ended_is_said_only_when_the_claim_is_proved_ended(rig, terminal, told,
                                                                connector, monkeypatch):
    from moxi_comms.mcp import tokens as tokens_mod

    t = terminal()
    first, second = post(rig, "one"), post(rig, "two")
    t.go(first)
    t.close()
    assert wait_until(lambda: RECIPIENT not in rig.daemon.bindings)
    monkeypatch.setattr(tokens_mod, "claim_ended", lambda key: False)
    rig.clock.advance(FIVE_MINUTES_S + 1)
    check(rig)
    assert "isn't connected" in told[-1].text and "has ended" not in told[-1].text
    t = terminal(launch=NEW_LAUNCH)
    t.go(second)
    t.close()
    assert wait_until(lambda: RECIPIENT not in rig.daemon.bindings)
    monkeypatch.setattr(tokens_mod, "claim_ended", lambda key: key == NEW_LAUNCH)
    rig.clock.advance(FIVE_MINUTES_S + 1)
    check(rig)
    assert "Its session has ended" in told[-1].text


def test_after_a_jump_of_hours_the_first_look_comes_before_the_notice(
        rig, terminal, told, connector):
    t = terminal()
    mid = post(rig, "one")
    hand = t.go(mid)["hand"]
    rig.clock.advance(4 * 3600)
    check(rig)
    assert told == []
    t.report(hand, unseen.SHOWN)
    rig.clock.advance(unseen.LOOK_WAIT_S + 1)
    check(rig)
    assert told == []


# --------------------------------------------------------------------------- a send that fails

def notice_due(rig, terminal, kind: str):
    """A message whose notice of `kind` was due, and tried, at the last pass."""
    t = terminal()
    mid = post(rig, "one")
    if kind == unseen.KEY_UNSEEN:
        tell_hand_due(rig, t, t.go(mid)["hand"])
    else:
        t.wait_pushed(mid)
        rig.clock.advance(FIVE_MINUTES_S + 1)
        check(rig)
        t.ask(can=False, message_id=mid, reason="a sign-in screen")
        check(rig)
    return mid


def told_nobody(kind: str) -> str:
    """What `moxi doctor` says of a notice of `kind` that reached nobody, or nothing."""
    if kind == unseen.KEY_UNSEEN:
        return "".join(row.detail for row in unseen.doctor_rows())
    path = moxi_doctor._path(unseen.MODULE)
    records = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    return records.get(unseen.NOBODY_RECORD, {}).get("text", "")


@pytest.mark.parametrize("kind", [unseen.KEY_UNSEEN, unseen.KEY_UNSENT])
def test_a_notice_whose_send_did_not_go_is_tried_again_until_it_goes(
        rig, terminal, posts, connector, kind):
    posts.outcomes = ["offline", "offline", "sent"]
    mid = notice_due(rig, terminal, kind)
    assert len(posts.made) == 1
    assert all(hand.told_at is None for hand in hands_of(mid))
    check(rig)
    assert len(posts.made) == 1, "tried once a minute at most"
    for _ in range(4):
        rig.clock.advance(unseen.TICK_S + 1)
        check(rig)
    assert posts.made == [[SENDER, CONNECTOR]] * 3, "and not again once it went"
    assert told_nobody(kind) == ""
    assert all(hand.told_to == f"{SENDER} {CONNECTOR}" for hand in hands_of(mid))


@pytest.mark.parametrize("kind", [unseen.KEY_UNSEEN, unseen.KEY_UNSENT])
@pytest.mark.parametrize("outcome", ["refused", "offline"])
def test_a_notice_refused_or_not_taken_in_its_hour_is_a_doctor_row(
        rig, terminal, posts, connector, kind, outcome):
    posts.outcomes = [outcome]
    mid = notice_due(rig, terminal, kind)
    if outcome == "offline":
        assert told_nobody(kind) == ""
        rig.clock.advance(teller.TELL_BOUND_S + 1)
        check(rig)
    tries = len(posts.made)
    assert mid in told_nobody(kind)
    if kind == unseen.KEY_UNSENT:
        path = moxi_doctor._path(unseen.MODULE)
        entry = json.loads(path.read_text(encoding="utf-8"))[unseen.NOBODY_RECORD]
        assert entry["problem"] == ("Messages wait unsent for a session that asks, "
                                    "and nobody was told of them")
        assert entry["fix_words"] == ("Run moxi comms explain NAME MESSAGE-ID to "
                                      "see why each waits; comms' "
                                      "connector.identity and policy.queue_owner "
                                      "name who is told")
        assert "fix_command" not in entry
    if kind == unseen.KEY_UNSEEN:
        code, out = rig.cli(["unseen"])
        assert code == moxi_exit.OK and "; told" not in out and "known to have" in out, out
    rig.clock.advance(unseen.TICK_S + 1)
    check(rig)
    assert len(posts.made) == tries and mid in told_nobody(kind)


# --------------------------------------------------------------------------- unsent mail

def test_a_lasting_reason_gives_one_unsent_notice_over_many_tries_and_a_restart(
        rig, terminal, told, connector):
    t = terminal()
    mid = post(rig, "one")
    t.wait_pushed(mid)
    for _ in range(3):
        t.ask(can=False, message_id=mid, reason="an approval is open")
    rig.clock.advance(FIVE_MINUTES_S - 1)
    check(rig)
    assert told == []
    rig.clock.advance(2)
    check(rig)
    t.ask(can=False, message_id=mid, reason="an approval is open")
    check(rig)
    assert [(n.key, n.to) for n in told] == [(("unsent", mid, RECIPIENT),
                                              [SENDER, CONNECTOR])]
    assert "an approval is open" in told[0].text
    reboot(rig)
    t.close()
    t = terminal()
    t.ask(can=False, message_id=mid, reason="an approval is open")
    rig.clock.advance(unseen.QUIET_S + 1)
    check(rig)
    assert len(told) == 1


def test_a_turn_that_runs_keeps_the_unsent_notice_back(rig, terminal, told, connector):
    t = terminal()
    mid = post(rig, "one")
    t.wait_pushed(mid)
    rig.clock.advance(FIVE_MINUTES_S + 1)
    t.ask(can=False, message_id=mid, code=unseen.TURN_RUNS, reason="a turn runs")
    check(rig)
    assert told == []
    rig.clock.advance(unseen.TURN_RUNS_S + 1)
    check(rig)
    assert len(told) == 1


def test_a_message_that_goes_in_at_the_next_question_is_not_told(rig, terminal, told,
                                                                  connector):
    t = terminal()
    mid = post(rig, "one")
    rig.clock.advance(FIVE_MINUTES_S + 1)
    hand = t.go(mid)["hand"]
    t.report(hand, unseen.REFUSED, reason="busy")
    check(rig)                                   # due at once: its first queued_at
    t.wait_pushed(mid, times=2)
    t.go(mid)
    rig.clock.advance(unseen.LOOK_WAIT_S + 1)
    check(rig)
    assert all(n.key[0] != "unsent" for n in told)


def test_the_tools_reason_is_in_the_notice_explain_and_agents_until_it_was_seen(
        rig, terminal, told, connector):
    t = terminal()
    mid = post(rig, "one")
    hand = t.go(mid)["hand"]
    t.report(hand, unseen.REFUSED, reason="the tool is busy")

    def reasons():
        info = rig.daemon._explain_query({"identity": RECIPIENT, "message_id": mid})
        agents = rig.daemon._agents_query({})["bindings"]
        mine = next(b for b in agents if b["qualified"] == RECIPIENT)
        return info["delivery"]["unsent_reason"], mine["unsent_reason"]

    assert reasons() == ("the tool is busy", "the tool is busy")
    second = t.go(mid)["hand"]
    t.report(second, unseen.NEVER_HAD_IT)
    reboot(rig)
    t.close()
    t = terminal()
    assert reasons() == ("the tool is busy", "the tool is busy")
    t.wait_pushed(mid)
    rig.clock.advance(FIVE_MINUTES_S + 1)
    check(rig)
    rig.clock.advance(unseen.LOOK_WAIT_S + 1)
    check(rig)
    assert "the tool is busy" in told[-1].text
    t.report(t.go(mid)["hand"], unseen.SHOWN)
    assert rig.daemon.books.refused_reason(RECIPIENT, mid) is None


def test_behind_a_told_hand_only_the_sender_is_told(rig, terminal, told, connector):
    t = terminal()
    mid = post(rig, "one")
    behind = post(rig, "two", author="boss")
    hand = t.go(mid)["hand"]
    t.wait_pushed(behind)
    rig.clock.advance(FIVE_MINUTES_S + 1)
    check(rig)
    assert told == [], "the hand waits for a look, and the mail behind it for the hand"
    t.report(hand, unseen.NOT_YET)
    check(rig)
    assert [n.key[0] for n in told] == ["unseen"]
    t.ask(message_id=behind)                    # a question after it fell due
    check(rig)
    unsent = [n for n in told if n.key[0] == "unsent"]
    assert [n.to for n in unsent] == [["boss"]]


def test_a_session_that_asks_and_never_asks_is_told_not_asked(rig, terminal, told,
                                                               connector):
    t = terminal()
    mid = post(rig, "one")
    t.wait_pushed(mid)
    rig.clock.advance(FIVE_MINUTES_S + 1)
    check(rig)
    assert told == []
    rig.clock.advance(unseen.LOOK_WAIT_S)
    check(rig)
    assert [n.key for n in told] == [("unsent", mid, RECIPIENT)]
    assert unseen.NOT_ASKED in told[0].text


def test_mail_the_daemon_holds_for_a_cold_cache_is_told_with_that_reason(
        rig, terminal, told, connector):
    mid = post(rig, "one")                       # nobody bound: it waits, not held at send
    assert wait_until(lambda: place(mid) == "queue")
    cold = str(uuid.uuid4())
    write_transcript(cold, age=3 * 3600)         # its last turn three hours ago
    t = terminal(session_id=cold)
    rig.clock.advance(FIVE_MINUTES_S + 1)
    check(rig)
    assert told == []                            # a minute for a question first
    rig.clock.advance(unseen.LOOK_WAIT_S + 1)
    check(rig)
    assert mid not in t.pushed()
    assert [n.key for n in told] == [("unsent", mid, RECIPIENT)]
    assert unseen.COLD in told[0].text


def test_a_held_send_is_not_told_until_it_was_put_back(rig, terminal, told, connector):
    t = terminal()
    mid = post(rig, "held", next_turn=True)
    assert wait_until(lambda: place(mid) == "queue")
    rig.clock.advance(FIVE_MINUTES_S + unseen.LOOK_WAIT_S + 1)
    check(rig)
    t.ask()
    check(rig)
    assert told == []
    assert mid not in t.pushed() and t.ask() == {"do": "nothing"}


def test_a_binding_without_asks_is_never_told_and_nothing_of_it_changes(
        rig, terminal, told, connector):
    plain = terminal(asks=False)
    mid = post(rig, "held for hours", next_turn=True)
    assert wait_until(lambda: place(mid) == "queue")
    before = tables()
    for _ in range(3):
        rig.clock.advance(3600)
        check(rig)
    assert told == [] and tables() == before
    assert mid not in plain.pushed()


@pytest.mark.parametrize("first, notices", [("boss", 1), (CONNECTOR, 2)])
def test_two_sessions_that_can_take_no_text_stop_telling_each_other(
        rig, terminal, monkeypatch, first, notices):
    """The connector and the queue owner both ask, and neither tool can take a text. Each
    notice is mail to one of them, and its own notice stops at the connector. The first
    message's sender has no session, so what it is told is left out."""
    write_config(None, f'[connector]\nidentity = "{CONNECTOR}"\n'
                       '[policy]\nqueue_owner = "boss"\n')
    both = [terminal(CONNECTOR, launch="launch-connector"),
            terminal("boss", launch="launch-owner")]
    made: dict = {}

    def tell(module, name, key, to, text, **kwargs):
        already = tuple(key) in made
        if not already:
            made[tuple(key)] = [n for n in to if n != SENDER]
            for recipient in made[tuple(key)]:
                rig.record.post_as_reserved(name, rig.names_channel,
                                            machine_line.compose([recipient], text))
        return SimpleNamespace(already_told=already, state="sent", sends=())

    monkeypatch.setattr(teller, "tell", tell)
    post(rig, "one", to=first)
    for _ in range(notices + 3):
        posted = sum(len(to) for to in made.values()) + 1
        assert wait_until(lambda posted=posted: posted == sum(
            len(store_rows(name)) for name in (CONNECTOR, "boss")))
        rig.clock.advance(FIVE_MINUTES_S + 1)
        check(rig)
        for t in both:
            t.ask(can=False, reason="a sign-in screen")
        check(rig)
    assert list(made.values()) == [["boss"], [CONNECTOR]][-notices:]
    assert f"to {CONNECTOR}" in told_nobody(unseen.KEY_UNSENT)


# --------------------------------------------------------------------------- the readers

def test_remove_on_an_open_hand_says_sent_and_keeps_the_withdrawal(rig, terminal):
    rig.shim(name="planner")
    t = terminal()
    code, out = rig.send(RECIPIENT, "take it back", sender=dict(name="planner"))
    assert code == 0, out
    mid = rig.record.history(rig.names_channel)[-1].id
    hand = t.go(mid)["hand"]
    code, out = rig.cli(["remove", mid], name="planner")
    assert code == moxi_exit.REFUSED, out
    assert "terminal" in out and "dropped" in out
    assert rig.record.get_message(mid).withdrawn_at is None
    assert books.read_hands(name=RECIPIENT)[0].withdrawn_at is not None
    answer = t.report(hand, unseen.REFUSED, reason="no")
    assert answer["dropped"] == books.WITHDRAWN
    assert place(mid) == "neither" and hands_of(mid)[0].ended == books.REFUSED
    assert books.read_dropped(RECIPIENT, mid) == "withdrawn"


def test_a_withdrawn_message_that_is_seen_reads_as_seen(rig, terminal):
    rig.shim(name="planner")
    t = terminal()
    code, out = rig.send(RECIPIENT, "take it back", sender=dict(name="planner"))
    mid = rig.record.history(rig.names_channel)[-1].id
    hand = t.go(mid)["hand"]
    rig.cli(["remove", mid], name="planner")
    t.report(hand, unseen.SHOWN)
    assert books.read_dropped(RECIPIENT, mid) is None
    info = rig.daemon._explain_query({"identity": RECIPIENT, "message_id": mid})
    assert info["delivery"]["hand"]["state"] == "seen" and info["case"] != "withdrawn"


@pytest.mark.parametrize("ending", ["seen", "let-go"])
def test_remove_withdraws_nothing_from_a_terminal_whose_hand_has_ended(
        rig, terminal, ending):
    """Also with routing's mark below the message, and an older one still waiting, which
    keeps the name's cursor below it too."""
    write_config(None, "block = true\n")
    skips = rig.daemon._skips
    post(rig, "kept back", to="someone-else")
    assert wait_until(lambda: rig.daemon._skips > skips), "routing met the block"
    write_config(None, "block = false\n")
    rig.shim(name="planner")
    t = terminal()
    older = post(rig, "still waiting")
    code, out = rig.send(RECIPIENT, "take it back", sender=dict(name="planner"))
    assert code == 0, out
    mid = rig.record.history(rig.names_channel)[-1].id
    hand = t.go(mid)["hand"]
    if ending == "seen":
        t.report(hand, unseen.SHOWN)
    else:
        rig.cli(["unseen", "--let-go", mid, RECIPIENT, "--as", SENDER])
    assert rig.daemon.books.routed_through() < int(mid) and place(older) == "queue"
    code, out = rig.cli(["remove", mid], name="planner")
    assert code == moxi_exit.REFUSED and "nothing was withdrawn" in out, out
    assert books.read_dropped(RECIPIENT, mid) is None
    assert rig.record.get_message(mid).withdrawn_at is None
    assert hands_of(mid)[0].state == ending


@pytest.mark.parametrize("backend", ["local"], indirect=True)
def test_the_history_and_the_page_read_an_open_hand_as_waiting_and_handed(rig, terminal):
    t = terminal()
    mid = post(rig, "one")
    t.go(mid)
    conn = open_read()
    try:
        assert mcp_tools._waiting(conn, [mid]) == {mid}
        rows = pagereads.book_rows(conn, [mid])[mid]
    finally:
        conn.close()
    assert rows == [{"qualified": RECIPIENT, "state": "handed", "held": False,
                     "takeable": False}]
    queue = pagereads.queue(SimpleNamespace(query={"name": RECIPIENT}))
    assert [m["message_id"] for m in queue["messages"]] == [mid]
    state = pagereads.mail_state(SimpleNamespace(query={}))
    mine = next(q for q in state["queued"] if q["qualified"] == RECIPIENT)
    assert mine["handed"] == 1


def test_explain_names_an_open_hand_wherever_the_cursor_stands(rig, terminal):
    t = terminal()
    mid = post(rig, "one")
    t.go(mid)
    put_cursor(RECIPIENT, int(mid) + 5)
    info = rig.daemon._explain_query({"identity": RECIPIENT, "message_id": mid})
    assert info["case"] == books.UNSEEN
    assert info["cursor"]["reason"] == books.UNSEEN
    assert info["delivery"]["hand"]["launch_bound"] is True
    code, out = rig.cli(["explain", RECIPIENT, mid])
    assert books.UNSEEN in out and "not shown there yet" in out, out
    rig.daemon.stop()
    code, out = rig.cli(["explain", RECIPIENT, mid])
    assert books.UNSEEN in out and "not shown there yet" in out, out
    reboot(rig)


# --------------------------------------------------------------------------- gone mail

def test_an_expired_message_is_not_sent_again(rig, terminal):
    t = terminal()
    mid = post(rig, "one", expires_at=int(rig.clock()) + 60)
    t.go(mid)
    rig.clock.advance(120)
    rig.daemon.sweep_expired()
    code, out = rig.cli(["unseen", "--send-again", mid, RECIPIENT, "--as", SENDER])
    assert code == moxi_exit.OK and "expired" in out and "not sent again" in out, out
    assert books.read_dropped(RECIPIENT, mid) == books.EXPIRED
    assert (mid, RECIPIENT) in {(n.message_id, n.expired_recipient)
                                for n in rig.daemon.books.expiry_notices()}
    assert mid not in {m for m, _, _ in store_rows(RECIPIENT)}


def test_retention_keeps_a_message_with_an_open_hand(rig, terminal):
    t = terminal()
    mid = post(rig, "one")
    t.go(mid)
    assert mid in rig.daemon.queued_ids()
    assert mid in rig.daemon.books.held_ids()
