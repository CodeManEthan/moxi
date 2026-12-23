"""A send-only name's message that takes replies: `send_as`'s `replies_until`, the one
rule both checks read (`reply_marks.takes`), `replies_to`'s read of what was kept, and
`end_replies`."""

from __future__ import annotations

import sqlite3

import moxi.terminal
import pytest
from conftest import wait_until

from moxi_comms import api, directory, reply_marks, reserved, secrets, sending, wire
from moxi_comms.adapter import frame_line
from moxi_comms.client import DaemonClient, DaemonError
from moxi_comms.paths import daemon_socket

ASKED, OTHER, READER = "planner@proj-a", "main@proj-b", "scout@proj-a"


@pytest.fixture
def backend():
    """The operator's credentialled lane is the local backend's."""
    return "local"


@pytest.fixture
def console(rig, monkeypatch):
    """`console` reserved for the launcher, its token in the configured store; the
    person test holds."""
    reserved.reconcile(declared={"launcher": ["console"]}, chain=secrets.from_config(),
                       clock=rig.clock)
    monkeypatch.setattr(moxi.terminal, "person", lambda *_a, **_k: True)
    rig.shim(name="planner", scope="proj-a")
    assert wait_until(lambda: ASKED in rig.daemon.bindings)
    return rig


def operator_env(rig) -> dict:
    return {"MOXI_COMMS_OPERATOR": rig.prov.operator_user_id}


def marked(rig, to=(ASKED,), *, for_s: float = 600.0) -> str:
    result = api.send_as("launcher", "console", list(to), "turn the timer on?",
                         replies_until=rig.clock() + for_s)
    assert result.outcome == "sent", result.lines()
    return result.message_id


def reply(rig, mid, text="yes", **who) -> tuple:
    return rig.cli(["reply", mid, text], **who)


def kept(rig, mid, author) -> list:
    return list(api.replies_to("console", mid, author))


def as_planner():
    return {"name": "planner", "scope": "proj-a"}


def console_token() -> str:
    return secrets.from_config().get(reserved.secret_id("console"),
                                     owner=reserved.owner("launcher"))["value"]


def _client():
    return DaemonClient(daemon_socket()).connect()


# --- kept -----------------------------------------------------------------------------------

def test_a_reply_from_the_one_it_was_sent_to_is_kept_and_delivered_to_nobody(console):
    mid = marked(console)
    code, out = reply(console, mid, **as_planner())
    assert code == 0, out
    assert wait_until(lambda: kept(console, mid, ASKED))
    (got,) = kept(console, mid, ASKED)
    assert got["text"] == "yes" and got["author"]["name"] == ASKED
    assert got["author"]["attribution"] == "verified" and got["person"] is False
    # Delivered to nobody: no queue row for the send-only name.
    conn = directory.connect(console.daemon.db_path, read_only=True)
    try:
        assert conn.execute("SELECT COUNT(*) FROM queue WHERE name = 'console'"
                            ).fetchone()[0] == 0
    finally:
        conn.close()


@pytest.mark.parametrize("to", [(ASKED,), ("operator",)])
def test_the_operators_own_lane_is_kept_with_the_person_mark(console, to):
    mid = marked(console, to)
    code, out = reply(console, mid, env=operator_env(console))
    assert code == 0, out
    assert wait_until(lambda: kept(console, mid, "operator"))
    (got,) = kept(console, mid, "operator")
    assert got["person"] is True and got["author"]["name"] == "operator"


def test_the_results_say_until_when_a_message_takes_replies(console):
    until = console.clock() + 600
    result = api.send_as("launcher", "console", [ASKED], "on?", replies_until=until)
    assert result.replies_until == until
    assert api.send_as("launcher", "console", [ASKED], "failed").replies_until is None
    told = api.tell("launcher", "console", ("ask", "2"), [ASKED], "on?", replies_until=until)
    assert [s.replies_until for s in told.sends] == [until]


def test_a_mark_that_could_not_be_kept_shows_on_the_results(console, monkeypatch):
    def fails(*_a, **_k):
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(reply_marks, "record", fails)
    until = console.clock() + 600
    result = api.send_as("launcher", "console", [ASKED], "on?", replies_until=until)
    assert result.outcome == "sent" and result.replies_until is None
    told = api.tell("launcher", "console", ("ask", "3"), [ASKED], "on?", replies_until=until)
    assert [(s.state, s.replies_until) for s in told.sends] == [("sent", None)]
    code, out = reply(console, result.message_id, **as_planner())
    assert code != 0 and "receives no mail" in out, out


def test_the_message_reads_in_the_chat_with_no_no_reply_mark(console):
    (shim,) = console.shims
    mid = marked(console)
    assert wait_until(lambda: any(p["message_id"] == mid for p in shim.queue))
    (payload,) = [p for p in shim.queue if p["message_id"] == mid]
    line = frame_line(payload)
    assert "[no reply]" not in line and "[reply-optional]" in line
    assert "[no reply]" not in console.record.get_message(mid).content


# --- refused --------------------------------------------------------------------------------

def test_another_agent_and_a_reader_of_the_thread_are_refused(console):
    mid = marked(console)
    code, out = console.cli(["history", "console"], name="scout", scope="proj-a")
    assert code == 0 and mid in out
    for who in ({"name": "main", "scope": "proj-b"}, {"name": "scout", "scope": "proj-a"}):
        code, out = reply(console, mid, **who)
        assert code != 0 and "receives no mail" in out, out
    assert kept(console, mid, OTHER) == [] and kept(console, mid, READER) == []


def test_the_asking_name_itself_is_refused_by_the_daemon(console):
    mid = marked(console)
    client = _client()
    try:
        with pytest.raises(DaemonError) as caught:
            client.send(as_="console", token=console_token(),
                        content=f"::to console re:{mid}\nyes")
    finally:
        client.close()
    assert caught.value.code == wire.NOT_MAILABLE


def test_the_daemons_own_check_keeps_the_lane_and_refuses_the_rest(console):
    """Past the verb, straight to the daemon's `send`: the operator's lane to the marked
    message is kept, a reply to an unmarked one is refused."""
    mid = marked(console)
    plain = api.send_as("launcher", "console", [ASKED], "relaunch failed").message_id
    client = _client()
    try:
        answer = client.send(as_="operator", token=console.operator_token,
                             content=f"::to console re:{mid}\nyes",
                             user=console.prov.operator_user_id)
        assert answer["message_id"]
        with pytest.raises(DaemonError) as caught:
            client.send(as_="operator", token=console.operator_token,
                        content=f"::to console re:{plain}\nyes",
                        user=console.prov.operator_user_id)
        assert caught.value.code == wire.NOT_MAILABLE
    finally:
        client.close()
    assert wait_until(lambda: kept(console, mid, "operator"))
    (got,) = kept(console, mid, "operator")
    assert got["person"] is False      # no person test was said to hold


@pytest.mark.parametrize("who", ["asked", "operator"])
def test_a_reply_after_the_end_time_is_refused(console, who):
    mid = marked(console, for_s=60.0)
    console.clock.advance(61)
    env = {"env": operator_env(console)} if who == "operator" else as_planner()
    code, out = reply(console, mid, **env)
    assert code != 0 and "receives no mail" in out, out


@pytest.mark.parametrize("who", ["asked", "operator"])
def test_a_reply_after_the_mark_was_taken_off_is_refused(console, who):
    mid = marked(console)
    assert api.end_replies("launcher", "console", mid) is True
    assert api.end_replies("launcher", "console", mid) is False
    env = {"env": operator_env(console)} if who == "operator" else as_planner()
    code, out = reply(console, mid, **env)
    assert code != 0 and "receives no mail" in out, out


def test_a_reply_kept_before_the_mark_ended_is_still_read(console):
    mid = marked(console)
    code, out = reply(console, mid, **as_planner())
    assert code == 0, out
    assert wait_until(lambda: kept(console, mid, ASKED))
    console.clock.advance(2)
    assert api.end_replies("launcher", "console", mid) is True
    assert len(kept(console, mid, ASKED)) == 1


def test_a_reply_to_an_unmarked_message_and_a_plain_send_are_refused(console):
    plain = api.send_as("launcher", "console", [ASKED], "relaunch failed")
    assert plain.outcome == "sent"
    code, out = reply(console, plain.message_id, **as_planner())
    assert code != 0 and "receives no mail" in out, out
    code, out = console.send(to="console", text="hello", sender=as_planner())
    assert code != 0 and "receives no mail" in out, out


def test_a_reply_after_the_name_was_freed_is_refused(console):
    mid = marked(console)
    console.clock.advance(5)
    reserved.reconcile(declared={}, chain=secrets.from_config(), clock=console.clock)
    reserved.reconcile(declared={"launcher": ["console"]}, chain=secrets.from_config(),
                       clock=console.clock)
    code, out = reply(console, mid, **as_planner())
    assert code != 0 and "receives no mail" in out, out


def test_a_mark_with_no_end_time_or_one_past_is_refused(console):
    client = _client()
    try:
        for until in (None, "soon", True, console.clock() - 1):
            with pytest.raises(DaemonError) as caught:
                client.send(as_="console", token=console_token(),
                            content=f"::to {ASKED} [reply-optional]\nturn it on?",
                            replies_until=until if until is not None else 0)
            assert caught.value.code == wire.INVALID_PARAMS
        raw = {"as": "console", "token": console_token(),
               "content": f"::to {ASKED} [reply-optional]\nx", "replies_until": None}
        with pytest.raises(DaemonError):
            client.call("send", raw)
        with pytest.raises(DaemonError):
            client.send(as_="console", token=console_token(),
                        content=f"::to {ASKED} [no reply]\nx",
                        replies_until=console.clock() + 60)
    finally:
        client.close()
    with pytest.raises(ValueError):
        api.send_as("launcher", "console", [ASKED], "x", replies_until=float("nan"))


def test_only_a_send_only_names_holder_marks_a_message(console):
    client = _client()
    try:
        with pytest.raises(DaemonError) as caught:
            client.send(as_="operator", token=console.operator_token,
                        content=f"::to {ASKED}\nx",
                        user=console.prov.operator_user_id,
                        replies_until=console.clock() + 60)
    finally:
        client.close()
    assert caught.value.code == wire.INVALID_PARAMS


# --- the read -------------------------------------------------------------------------------

def test_the_daemon_says_it_keeps_marked_replies(console):
    assert api.keeps_marked_replies() is True


def test_an_older_daemon_says_no_and_a_marked_send_is_refused(console, monkeypatch):
    class Older:
        capabilities = frozenset(wire.CAPABILITIES - {"reply-marks"})

        def close(self):
            pass

    monkeypatch.setattr(api, "_daemon", lambda deadline: Older())
    assert api.keeps_marked_replies() is False
    real = sending.Context.daemon

    def older(self):
        client = real(self)
        client.capabilities = frozenset(client.capabilities - {"reply-marks"})
        return client

    monkeypatch.setattr(sending.Context, "daemon", older)
    before = console.record.history(console.names_channel)
    result = api.send_as("launcher", "console", [ASKED], "x",
                         replies_until=console.clock() + 60)
    assert result.outcome != "sent"
    assert result.refusal.code == "protocol-mismatch"
    assert console.record.history(console.names_channel) == before


# --- the rule -------------------------------------------------------------------------------

def test_the_rule():
    mark = reply_marks.Mark("7", "console", 1, (ASKED, "operator"), "2026-01-01T00:10:00Z",
                            None)
    at = "2026-01-01T00:05:00Z"

    def takes(sender, *, operator=False, to="console", when=at, held=True, m=mark):
        return reply_marks.takes(m, to=to, sender=sender, operator=operator, at=when,
                                 name_held=held)

    assert takes(ASKED) and takes("operator", operator=True)
    assert takes("anyone", operator=True)          # the lane, wherever it was sent
    assert not takes("operator")                   # a binding of that name is no lane
    assert not takes(OTHER) and not takes("console")
    assert not takes(ASKED, to="services") and not takes(ASKED, held=False)
    assert not takes(ASKED, when="2026-01-01T00:10:00Z")
    ended = reply_marks.Mark("7", "console", 1, (ASKED,), mark.until_at,
                             "2026-01-01T00:04:00Z")
    assert not takes(ASKED, m=ended) and not takes("x", operator=True, m=ended)
    assert takes(ASKED, m=ended, when="2026-01-01T00:03:00Z")
    assert not reply_marks.takes(None, to="console", sender=ASKED, operator=True, at=at,
                                 name_held=True)


def test_the_teller_marks_its_send(console):
    told = api.tell("launcher", "console", ("ask", "1"), [ASKED], "turn it on?",
                    replies_until=console.clock() + 600)
    (mid,) = [s.message_id for s in told.sends]
    assert "[reply-optional]" in console.record.get_message(mid).content.splitlines()[0]
    code, out = reply(console, mid, **as_planner())
    assert code == 0, out
    assert wait_until(lambda: kept(console, mid, ASKED))
