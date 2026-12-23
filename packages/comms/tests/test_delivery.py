"""Send -> route -> digest -> inject -> complete -> cursor advance -> reply.

The one queue: mail to a name that is not bound is a row in the queue, released at the
name's next release point (at a bind, on a passing read) with `held: true` and the
`[held] sent …, waited …` mark, and deleted only when the adapter names it handled.
Nothing is replayed from the record: mail posted while the daemon is down gets its rows
from the boot rescan, which routes every message above the routed mark however many
there are (`posted_while_down`).
"""

import itertools
import re
import sqlite3
import threading
import time
import uuid

from conftest import (cursor_of, projects_root, send_ready, send_turn, store_rows,
                      wait_for_queue, wait_until, write_config, write_transcript)

from moxi_comms import cli, constants, machine_line
from moxi_comms.client import DaemonClient
from moxi_comms.daemon import WINDOW, Daemon
from moxi_comms.paths import daemon_socket
from moxi_comms.store import books as books_mod
from moxi_dev.testing import PROC_WAIT_S


def _queue(rig, q):
    """The ids with a row for `q` in the daemon's memory."""
    with rig.daemon._lock:
        return set(rig.daemon.queue.get(q, {}))


def _waiting(rig, q):
    """`agents`' `waiting` count for `q`, 0 when it has none."""
    return rig.daemon._agents_query({})["waiting"].get(q, {}).get("count", 0)


def posted_while_down(rig, monkeypatch, post):
    """Run `post` while the daemon is down, then boot it with a rescan window of one
    message, which holds only a later filler: what `post` made lies below the newest
    window and above the routed mark, the case the boot rescan must still route."""
    rig.post_as("agent-6", ["main@proj-b"], "routed live: the routed mark")
    assert wait_until(lambda: rig.daemon.books.routed_through() is not None)
    rig.daemon.stop()
    made = post()
    rig.post_as("agent-6", ["main@proj-b"], "filler: the newest message")
    monkeypatch.setattr(constants, "RESCAN_LIMIT", 1)
    rig.daemon = Daemon(rig.record, clock=rig.clock, start_trim_thread=False).start()
    return made


def test_happy_path_end_to_end(rig):
    """A sender posts a tagged message; the daemon authenticates the webhook, parses the
    machine line at position zero, routes to the bound recipient's adapter; the shim
    holds until the turn boundary, injects ONE coalesced digest, and advances the cursor
    when the turn runs to completion."""
    planner = rig.shim(name="planner", scope="proj-a")
    reviewer = rig.shim(name="reviewer", scope="proj-a")

    code, out = rig.cli(["send", "--posture", "open", "reviewer@proj-a", "please look at the parser diff"],
                        name="planner", scope="proj-a")
    assert code == 0 and "sent" in out

    wait_for_queue(reviewer, 1)
    payload = reviewer.queue[0]
    assert payload["author"] == {"name": "planner@proj-a", "tier": "chosen",
                                 "attribution": "verified"}
    assert payload["recipients"] == ["reviewer@proj-a"]
    assert payload["backlog"] is False
    assert payload["text"] == "please look at the parser diff"
    assert "::to" not in payload["text"], "the machine line is transport, never content"
    assert payload["room"] == "#names"

    # nothing is injected until the turn boundary
    assert reviewer.digests == []
    digest = reviewer.on_turn_boundary()
    assert digest is not None
    assert "[comms] from planner@proj-a · msg" in digest, "chosen+verified prints neither"
    assert "please look at the parser diff" in digest
    assert "::to" not in digest

    # the cursor only advances when the injected turn RUNS TO COMPLETION
    assert cursor_of("reviewer@proj-a") is None
    reviewer.on_turn_boundary()
    assert cursor_of("reviewer@proj-a") == payload["message_id"]

    # ...and the reply threads back in the room the question was asked in
    code, out = rig.cli(["reply", payload["message_id"], "looks good"],
                        name="reviewer", scope="proj-a")
    assert code == 0
    wait_for_queue(planner, 1)
    back = planner.queue[0]
    assert back["reply_to"] == payload["message_id"]
    assert back["author"]["name"] == "reviewer@proj-a"
    assert back["text"] == "looks good"


def test_deferral_then_bind_then_release_then_handled(rig):
    """Deferral for chosen names comes along for free: an unbound chosen name's mail is
    a row in the queue, released at its bind, and gone once the adapter
    names it handled. (The roster's rendering of `waiting` is tested with the roster;
    this reads the `agents` answer it renders.)"""
    code, out = rig.cli(["send", "--posture", "none", "--new-name", "curator@proj-a",
                         "the corpus needs a pass"],
                         name="planner", scope="proj-a")
    assert code == 0
    assert cli.NOT_BOUND_NOTE.format(name="curator@proj-a") in out

    # ...and nothing hides: waiting names and counts are visible, in the operator's view
    assert wait_until(lambda: _queue(rig, "curator@proj-a"))
    assert _waiting(rig, "curator@proj-a") == 1
    code, listing = rig.cli(["agents", "--seats"])
    assert "curator@proj-a" in listing and "1 message(s)" in listing

    curator = rig.shim(name="curator", scope="proj-a")
    wait_for_queue(curator, 1)
    assert curator.queue[0]["held"] is True and curator.queue[0]["backlog"] is False
    assert curator.queue[0]["text"] == "the corpus needs a pass"
    assert wait_until(lambda: curator.replaying is False), "replay_complete must arrive"

    delivered_id = curator.queue[0]["message_id"]
    curator.on_turn_boundary()
    curator.on_turn_boundary()
    assert cursor_of("curator@proj-a") == delivered_id
    # ...and the shim's turn frame names it handled, so it stops waiting (the cursor
    # alone deletes no row: test_cold_sends and test_queue pin that with raw frames)
    assert wait_until(lambda: _waiting(rig, "curator@proj-a") == 0)
    code, listing = rig.cli(["agents", "--seats"])
    assert "curator@proj-a" in listing and "message(s)" not in listing


def test_replay_stops_at_the_cursor(rig):
    curator = rig.shim(name="curator", scope="proj-a")
    rig.post_as("agent-6", ["curator@proj-a"], "first")
    wait_for_queue(curator, 1)
    curator.on_turn_boundary()
    curator.on_turn_boundary()
    first_cursor = cursor_of("curator@proj-a")
    curator.stop()
    wait_until(lambda: "curator@proj-a" not in rig.daemon.bindings)

    rig.post_as("agent-6", ["curator@proj-a"], "second")
    again = rig.shim(name="curator", scope="proj-a")
    wait_for_queue(again, 1)
    wait_until(lambda: again.replaying is False)
    assert [p["text"] for p in again.queue] == ["second"]
    assert int(again.queue[0]["message_id"]) > int(first_cursor)


#: A config file that no longer loads: an unclosed array, the slip an edit makes.
BROKEN_CONFIG = "block = false\n[threads]\nreply_cap = [\n"


def test_a_config_file_broken_mid_run_keeps_the_last_good_block(rig, caplog):
    """At use the daemon keeps its last good settings and reports the error once per
    change of the file. A message posted while the file is broken is routed as the last
    good `block` says, and routing goes on once the file is fixed."""
    reviewer = rig.shim(name="reviewer", scope="proj-a")
    write_config(None, "block = false\n")
    rig.post_as("agent-6", ["reviewer@proj-a"], "before")
    wait_for_queue(reviewer, 1)
    def post(text):
        rig.post_as("agent-6", ["reviewer@proj-a"], text)

    write_config(None, BROKEN_CONFIG)
    caplog.set_level("ERROR", logger="comms.daemon")
    post("while broken")
    post("still broken")
    wait_for_queue(reviewer, 3)
    kept = [r for r in caplog.records if "keeping the last good settings" in r.getMessage()]
    assert len(kept) == 1, "the error is reported once per change of the file"
    assert "config.toml" in kept[0].getMessage()

    write_config(None, "block = false\n")
    rig.post_as("agent-6", ["reviewer@proj-a"], "after the fix")
    wait_for_queue(reviewer, 4)
    assert [p["text"] for p in reviewer.queue] == [
        "before", "while broken", "still broken", "after the fix"]


def test_mid_turn_death_hands_the_whole_digest_again(rig):
    reviewer = rig.shim(name="reviewer", scope="proj-a")
    sent = [rig.post_as("agent-6", ["reviewer@proj-a"], "alpha"),
            rig.post_as("agent-6", ["reviewer@proj-a"], "beta")]
    wait_for_queue(reviewer, 2)
    digest = reviewer.on_turn_boundary()
    assert digest.count("[comms] from") == 2

    reviewer.die_mid_turn()                    # the Stop hook never fires
    wait_until(lambda: "reviewer@proj-a" not in rig.daemon.bindings)
    assert cursor_of("reviewer@proj-a") is None, "no advance without completion"
    # the unbind gives every handed, unhandled id past the cursor a row
    assert _queue(rig, "reviewer@proj-a") == {m.id for m in sent}

    again = rig.shim(name="reviewer", scope="proj-a")
    wait_for_queue(again, 2)
    wait_until(lambda: again.replaying is False)
    assert [p["text"] for p in again.queue] == ["alpha", "beta"]
    assert all(p["held"] is True for p in again.queue), "released at the bind"


def test_multicast_is_one_post_one_thread_and_per_recipient_cursors(rig):
    a = rig.shim(name="planner", scope="proj-a")
    b = rig.shim(name="reviewer", scope="proj-a")
    c = rig.shim(name="main", scope="proj-a")     # standing, mixed-tier list
    code, out = rig.cli(["send", "--posture", "none", "reviewer@proj-a,main@proj-a", "standup in five"],
                        name="planner", scope="proj-a")
    assert code == 0
    wait_for_queue(b, 1)
    wait_for_queue(c, 1)
    mid = b.queue[0]["message_id"]
    assert c.queue[0]["message_id"] == mid, "one post, one thread"
    assert len(rig.record.history(rig.names_channel)) == 1

    b.on_turn_boundary()
    b.on_turn_boundary()
    assert cursor_of("reviewer@proj-a") == mid
    assert cursor_of("main@proj-a") is None, "cursors are per recipient, never shared"
    c.on_turn_boundary()
    c.on_turn_boundary()
    assert cursor_of("main@proj-a") == mid


def test_standing_attribution_is_verified_even_replayed(rig):
    rig.shim(name="main", scope="proj-a")
    code, _ = rig.cli(["send", "--posture", "none", "--new-name", "curator@proj-a", "a note"],  name="main", scope="proj-a")
    assert code == 0
    curator = rig.shim(name="curator", scope="proj-a")
    wait_for_queue(curator, 1)
    assert curator.queue[0]["author"] == {"name": "main@proj-a", "tier": "standing",
                                          "attribution": "verified"}


def test_a_standing_identity_row_is_verified(rig):
    rig.shim(name="herald", global_=True)          # standing, live
    reviewer = rig.shim(name="reviewer", scope="proj-a")
    body = machine_line.compose(["reviewer@proj-a"], "from my identity row")
    rig.record.post_as_identity("herald", rig.names_channel, body)
    wait_for_queue(reviewer, 1)
    assert reviewer.queue[0]["author"] == {"name": "herald", "tier": "standing",
                                           "attribution": "verified"}


def test_operator_is_a_first_class_sender(rig):
    reviewer = rig.shim(name="reviewer", scope="proj-a")
    rig.post_as_operator(["reviewer@proj-a"], "ship it")
    wait_for_queue(reviewer, 1)
    assert reviewer.queue[0]["author"] == {"name": "operator", "tier": "operator",
                                           "attribution": "verified"}


def test_a_hand_typed_re_token_correlates_and_a_malformed_one_is_prose(rig):
    """The operator types the machine line by hand, `re:` and all. A bogus referent is
    routing data (spoofable like every tag); a MALFORMED token costs the whole line."""
    reviewer = rig.shim(name="reviewer", scope="proj-a")
    first = rig.post_as_operator(["reviewer@proj-a"], "question?")
    rig.post_as_operator(["reviewer@proj-a"], "answer.", reply_to=first.id)
    wait_for_queue(reviewer, 2)
    assert reviewer.queue[0]["reply_to"] is None
    assert reviewer.queue[1]["reply_to"] == first.id

    # a spoofed id points nowhere and is delivered anyway: tags are routing, not authority
    rig.post_as_operator(["reviewer@proj-a"], "spoofed", reply_to="999999999999999999")
    wait_for_queue(reviewer, 3)
    assert reviewer.queue[2]["reply_to"] == "999999999999999999"

    # a non-digit id fails line zero's grammar, so the message is prose and never routes
    rig.record.post_as_user(rig.prov.operator_user_id, rig.names_channel,
                             "::to reviewer@proj-a re:nonsense\nnever routed",
                             token=rig.operator_token)
    rig.post_as_operator(["reviewer@proj-a"], "the next real one")
    wait_for_queue(reviewer, 4)
    assert [p["text"] for p in reviewer.queue][-1] == "the next real one"
    assert len(reviewer.queue) == 4


def test_tag_shaped_prose_in_the_body_is_never_routed(rig):
    reviewer = rig.shim(name="reviewer", scope="proj-a")
    rig.record.post_as_identity(
        "ghost", rig.names_channel,
        "here is what I would send:\n::to reviewer@proj-a\nhi")
    rig.post_as("agent-6", ["reviewer@proj-a"], "the real one")
    wait_for_queue(reviewer, 1)
    assert len(reviewer.queue) == 1
    assert reviewer.queue[0]["text"] == "the real one"


def test_ephemeral_receives_live_but_never_deferred_mail(rig):
    ghost = rig.shim()                       # agent-1
    rig.post_as("agent-6", ["agent-1"], "live one")
    wait_for_queue(ghost, 1)
    assert ghost.queue[0]["text"] == "live one"
    ghost.stop()
    wait_until(lambda: "agent-1" not in rig.daemon.bindings)
    # a message to a retired agent-N is inert: it resolves to nobody, never a stranger
    rig.post_as("agent-6", ["agent-1"], "stale tag")
    successor = rig.shim()
    assert successor.identity == "agent-2"
    assert wait_until(lambda: successor.replaying is False)
    assert successor.queue == []
    assert _queue(rig, "agent-1") == set()


def test_an_old_speaker_mark_is_delivered_and_shown_as_unmarked(rig):
    reviewer = rig.shim(name="reviewer", scope="proj-a")
    rig.post_as("helper", "::to reviewer@proj-a [speaker]\nfyi only", raw=True)
    wait_for_queue(reviewer, 1)
    assert "speaker" not in reviewer.queue[0]
    digest = reviewer.on_turn_boundary()
    assert "[speaker]" not in digest and "fyi only" in digest


def test_the_record_carries_the_machine_line_at_position_zero(rig):
    """Line zero carries the send's cold-at: for a recipient that is not
    bound, `floor(t_ask)`, a time already reached."""
    rig.shim(name="planner", scope="proj-a")
    before = int(time.time())
    rig.cli(["send", "--posture", "none", "--new-name", "reviewer@proj-a", "body text"],  name="planner", scope="proj-a")
    after = int(time.time())
    msg = rig.record.history(rig.names_channel)[-1]
    zero = msg.content.splitlines()[0]
    assert re.fullmatch(r"::to reviewer@proj-a \[cold-at:\d+\] \[no reply\]", zero), zero
    ml = machine_line.parse(msg.content)
    assert ml.text == "body text"
    (cold_at,) = ml.cold_at
    assert min(before, int(rig.clock())) <= cold_at <= max(after, int(rig.clock()))




# --------------------------------------------------------------------------- the waiting view
# The rule: `waiting(q)` counts q's rows in the one queue. A row is written
# for mail to q while q is not bound, and for every id q's binding was handed and did not
# report handled when it unbinds; it is deleted only when a binding that was handed it
# names it `handled`, never by the cursor, the unbind or its age. Nothing is replayed
# from the record, and no count or age bounds a name's rows.

REVIEWER = dict(name="reviewer", scope="proj-a")
REVIEWER_Q = "reviewer@proj-a"


def _reboot(rig):
    rig.daemon.stop()
    rig.daemon = Daemon(rig.record, clock=rig.clock, start_trim_thread=False).start()
    return rig.daemon


def test_a_message_handed_before_a_restart_keeps_its_row_and_goes_once_after(rig):
    """A message is handed and queued in the shim, the daemon restarts, the boot fence
    makes its row wait, and the shim re-registers with nothing held. The bind's release
    hands it once; the row stays until the adapter names it handled."""
    shim = rig.shim(**REVIEWER, autoreconnect=True, backoff=itertools.repeat(0.5))
    msg = rig.post_as("agent-6", [REVIEWER_Q], "handed, turn not over")
    wait_for_queue(shim, 1)
    assert cursor_of(REVIEWER_Q) is None

    daemon = _reboot(rig)                 # start() runs the rescan before it returns
    assert _queue(rig, REVIEWER_Q) == {msg.id}, "the fenced row waits"
    assert wait_until(lambda: REVIEWER_Q in daemon.bindings and not shim.offline,
                      timeout=PROC_WAIT_S)
    assert wait_until(lambda: shim.replaying is False, timeout=PROC_WAIT_S)
    time.sleep(0.2)
    assert msg.id in daemon.bindings[REVIEWER_Q].delivered, "released at the bind"
    assert [p["message_id"] for p in shim.queue] == [msg.id], "not handed twice"

    assert _queue(rig, REVIEWER_Q) == {msg.id}, "in the adapter's hands, not yet handled"
    assert _waiting(rig, REVIEWER_Q) == 1
    shim.on_turn_boundary()
    shim.on_turn_boundary()
    send_turn(shim, handled=[msg.id])
    assert wait_until(lambda: _waiting(rig, REVIEWER_Q) == 0)
    code, out = rig.cli(["agents", "--seats"])
    assert REVIEWER_Q in out and "message(s)" not in out, out


def test_a_digest_open_at_a_restart_is_reopened_and_acked_once_end_to_end(rig):
    """The digest is injected and its turn hasn't ended when the daemon restarts. The
    boot fence ends the digest and its row waits; the shim rebinds with nothing queued,
    and the bind hands the message again. The shim still has it in hand, so it keeps
    that as a copy, takes the row into a digest of the new binding, and the turn's end
    acks it: it went in once. A second restart hands nothing."""
    shim = rig.shim(**REVIEWER, autoreconnect=True, backoff=itertools.repeat(0.1))
    msg = rig.post_as("agent-6", [REVIEWER_Q], "in a digest when the daemon stops")
    wait_for_queue(shim, 1)
    assert shim.on_turn_boundary(), "injected: the digest is open"
    assert shim.held_ids

    daemon = _reboot(rig)
    assert _queue(rig, REVIEWER_Q) == {msg.id}, "the fence put its row back"
    assert wait_until(lambda: REVIEWER_Q in daemon.bindings and not shim.offline,
                      timeout=PROC_WAIT_S)
    assert wait_until(lambda: msg.id in shim.in_hand.copies, timeout=PROC_WAIT_S), \
        "the bind handed it again, kept as a copy"
    assert shim.queue == []
    assert shim.on_turn_boundary() is None           # reopened, and that turn ends answered
    assert wait_until(lambda: cursor_of(REVIEWER_Q) == msg.id, timeout=PROC_WAIT_S)
    assert _queue(rig, REVIEWER_Q) == set() and _waiting(rig, REVIEWER_Q) == 0
    assert sum("in a digest when the daemon stops" in d for d in shim.digests) == 1

    daemon = _reboot(rig)
    assert wait_until(lambda: REVIEWER_Q in daemon.bindings and not shim.offline,
                      timeout=PROC_WAIT_S)
    assert wait_until(lambda: shim.replaying is False, timeout=PROC_WAIT_S)
    time.sleep(0.2)
    assert shim.queue == [] and shim.on_turn_boundary() is None


def test_a_bare_client_that_forgets_at_its_bind_still_gets_the_message_and_loses_none(
        rig):
    """A client that keeps nothing over a restart (an older adapter, a worker) opens a
    digest, and the daemon restarts in its turn. Binding again it says nothing of what
    it had; the bind hands the message again all the same, and handling it there
    deletes the row: nothing is withheld for what the client had, nothing is lost."""
    pushed: list = []
    session = str(uuid.uuid4())
    write_transcript(session, age=0)        # a warm session: its mail goes live

    def bound():
        c = DaemonClient(daemon_socket(),
                         on_push=lambda method, params: pushed.append(params)).connect()
        c.bind(**REVIEWER, adapter="claude-shim", session_id=session,
               projects_root=projects_root())
        return c

    def handed() -> list:
        return [str(p["payload"]["message_id"]) for p in pushed if "payload" in p]

    first = bound()
    try:
        msg = rig.post_as("agent-6", [REVIEWER_Q], "handed to a client that forgets")
        assert wait_until(lambda: handed() == [msg.id], timeout=PROC_WAIT_S)
        assert first.call("open_digest", {"ids": [msg.id]}, timeout=5.0)["digest"]
    finally:
        first.close()
    pushed.clear()
    _reboot(rig)
    second = bound()
    try:
        assert wait_until(lambda: handed() == [msg.id], timeout=PROC_WAIT_S), \
            "handed again at the bind"
        digest = second.call("open_digest", {"ids": [msg.id]}, timeout=5.0)["digest"]
        second.call("turn_ended", {"identity": REVIEWER_Q, "turned": True,
                                   "handled": [digest], "unhandled": []}, timeout=5.0)
        assert wait_until(lambda: _queue(rig, REVIEWER_Q) == set(), timeout=PROC_WAIT_S)
        assert cursor_of(REVIEWER_Q) == msg.id
    finally:
        second.close()


def test_a_message_acked_above_a_held_one_over_a_restart_holds_nothing_back(
        rig, monkeypatch):
    """A lower message waits flagged `--held` while a higher one goes in and is acked,
    and the lower one goes in on the release; then the daemon restarts in that turn.
    The cursor never passes the lower one while it has a row; the restart hands the
    lower one again, it goes in once and is acked, and the acked higher one never comes
    again. The bind says nothing of what the shim had: no `holding`, no id list."""
    binds: list = []
    call = DaemonClient.call

    def recording(self, method, params=None, **kw):
        if method == "bind":
            binds.append(dict(params or {}))
        return call(self, method, params, **kw)

    monkeypatch.setattr(DaemonClient, "call", recording)
    shim = rig.shim(**REVIEWER, autoreconnect=True, backoff=itertools.repeat(0.1))
    assert wait_until(lambda: not shim.offline and not shim.replaying,
                      timeout=PROC_WAIT_S)
    sender = dict(name="main", scope="proj-a")
    code, out = rig.send(REVIEWER_Q, "LOWER-HELD", "--held", sender=sender)
    assert code == 0, out
    assert wait_until(lambda: _queue(rig, REVIEWER_Q), timeout=PROC_WAIT_S)
    (low,) = _queue(rig, REVIEWER_Q)
    code, out = rig.send(REVIEWER_Q, "HIGHER-LIVE", sender=sender)
    assert code == 0, out
    wait_for_queue(shim, 1)
    assert "HIGHER-LIVE" in shim.on_turn_boundary(idle=True)
    high = max(shim.held_ids, key=int)
    assert int(low) < int(high)
    shim.on_turn_boundary(answered=True)       # acks the higher one, releases the lower
    assert wait_until(lambda: shim.queue or any("LOWER-HELD" in d for d in shim.digests),
                      timeout=PROC_WAIT_S)
    shim.on_turn_boundary(idle=True)
    assert sum("LOWER-HELD" in d for d in shim.digests) == 1
    assert _queue(rig, REVIEWER_Q) == {low}, "the higher one is acked"
    assert int(cursor_of(REVIEWER_Q) or 0) < int(low)

    _reboot(rig)
    assert wait_until(lambda: REVIEWER_Q in rig.daemon.bindings and not shim.offline,
                      timeout=PROC_WAIT_S)
    assert _queue(rig, REVIEWER_Q) == {low}
    assert int(cursor_of(REVIEWER_Q) or 0) < int(low)
    # The lower one's turn ends answered: a release point, which hands its flagged row
    # again; the shim has it answered, and the step reopens the copy and acks it.
    shim.on_turn_boundary()
    deadline = time.monotonic() + PROC_WAIT_S
    while time.monotonic() < deadline and _queue(rig, REVIEWER_Q):
        shim.reopen()
        time.sleep(0.02)
    assert _queue(rig, REVIEWER_Q) == set()
    assert int(cursor_of(REVIEWER_Q)) >= int(high)
    for _ in range(3):
        shim.on_turn_boundary(idle=True)
    assert sum("LOWER-HELD" in d for d in shim.digests) == 1
    assert sum("HIGHER-LIVE" in d for d in shim.digests) == 1
    assert len(binds) >= 2
    for frame in binds:
        assert "holding" not in frame
        assert not any(isinstance(v, (list, tuple, set)) for v in frame.values()), frame


def test_a_reader_racing_the_hand_over_writes_no_row_and_hands_nothing_twice(rig):
    """A reader that finds an id this binding was already handed writes no row for it
    (handled mail is never queued again), and a release or a rescan that reads it
    again fails its claim -- handed is handed."""
    shim = rig.shim(**REVIEWER)
    wait_until(lambda: shim.replaying is False)
    msg = rig.post_as("agent-6", [REVIEWER_Q], "live, handed")
    wait_for_queue(shim, 1)
    daemon = rig.daemon
    binding = daemon.bindings[REVIEWER_Q]
    with daemon._lock:
        daemon._queue_add(REVIEWER_Q, msg.id, None)    # a reader that raced the hand-over
        payload = (binding.window_payloads.get(msg.id)
                   or binding.overflow.get(msg.id))
    assert _queue(rig, REVIEWER_Q) == set()
    assert daemon._claim(binding, payload) == "had"     # handed is handed
    daemon._release(binding, flagged=True)
    daemon.rescan()
    assert _queue(rig, REVIEWER_Q) == set()
    time.sleep(0.2)
    assert [p["message_id"] for p in shim.queue] == [msg.id], "not handed twice"


def test_a_queued_row_a_day_old_is_still_released_at_a_first_bind(rig):
    """Mail handed to a session that unbinds with no cursor gets a row.
    Queued mail has no age limit: a first bind more than a day later still gets it, by
    release."""
    shim = rig.shim(**REVIEWER)
    old = rig.post_as("agent-6", [REVIEWER_Q], "handed, never handled")
    wait_for_queue(shim, 1)
    shim.stop()                                       # unbind, no cursor
    assert wait_until(lambda: REVIEWER_Q not in rig.daemon.bindings)
    assert _queue(rig, REVIEWER_Q) == {old.id}, "a row at unbind"
    assert _waiting(rig, REVIEWER_Q) == 1

    _reboot(rig)
    assert _queue(rig, REVIEWER_Q) == {old.id}, "the boot load keeps it"

    rig.clock.advance(25 * 3600)
    assert _waiting(rig, REVIEWER_Q) == 1, "no age limit on waiting mail"
    code, out = rig.cli(["agents", "--seats"])
    assert "1 message(s)" in out, out

    again = rig.shim(**REVIEWER)
    (payload,) = wait_for_queue(again, 1)
    assert wait_until(lambda: again.replaying is False, timeout=PROC_WAIT_S)
    assert payload["message_id"] == old.id and payload["held"] is True
    assert again.replay_notice is None, "nothing was bounded"
    assert _queue(rig, REVIEWER_Q) == {old.id}, "the row waits for handled"


def test_a_first_bind_hands_every_queued_id_and_the_unbind_keeps_the_rows(rig, monkeypatch):
    """No count bounds the queue: a first bind releases all six rows, and an unbind
    with no cursor deletes none of them."""
    posted = [rig.post_as("agent-6", ["curator@proj-a"], f"msg-{i}") for i in range(6)]
    assert wait_until(lambda: len(_queue(rig, "curator@proj-a")) == 6)
    assert _waiting(rig, "curator@proj-a") == 6

    curator = rig.shim(name="curator", scope="proj-a")
    wait_for_queue(curator, 6)
    assert wait_until(lambda: curator.replaying is False)
    assert [p["message_id"] for p in curator.queue] == [m.id for m in posted]
    assert curator.replay_notice is None
    assert _waiting(rig, "curator@proj-a") == 6, "handed, not handled"

    curator.stop()                                    # unbind with no cursor
    assert wait_until(lambda: "curator@proj-a" not in rig.daemon.bindings)
    assert _queue(rig, "curator@proj-a") == {m.id for m in posted}


def test_mail_posted_while_the_daemon_was_down_is_all_delivered_after_boot_once(
        rig, monkeypatch):
    """Every routed message holds a row until it is acked or dropped. Mail posted to
    the record while the daemon was down, more of it than the boot rescan's newest
    window and more than fifty of them, the oldest more than a day old, gets its
    rows from the boot rescan. The next bind hands every one of them, once; once acked,
    a restart and a rebind hand none of them again."""
    curator = rig.shim(name="curator", scope="proj-a")
    first = rig.post_as("agent-6", ["curator@proj-a"], "first")
    wait_for_queue(curator, 1)
    curator.on_turn_boundary()
    curator.on_turn_boundary()
    assert cursor_of("curator@proj-a") == first.id
    curator.stop()
    assert wait_until(lambda: "curator@proj-a" not in rig.daemon.bindings)

    count = 55
    owed = posted_while_down(rig, monkeypatch, lambda: [
        rig.post_as("agent-6", ["curator@proj-a"], f"owed-{i}") for i in range(count)])
    rig.age_message(owed[0].id, "2001-01-01T00:00:00Z")
    rig.clock.advance(25 * 3600)
    assert _queue(rig, "curator@proj-a") == {m.id for m in owed}, "rows from the rescan"

    again = rig.shim(name="curator", scope="proj-a")
    assert wait_until(lambda: len(again.queue) == count and again.replaying is False)
    assert [p["message_id"] for p in again.queue] == [m.id for m in owed]
    assert all(p["held"] is True for p in again.queue)
    assert again.replay_notice is None
    again.on_turn_boundary()
    again.on_turn_boundary()
    assert wait_until(lambda: _queue(rig, "curator@proj-a") == set())
    assert cursor_of("curator@proj-a") == owed[-1].id
    again.stop()
    assert wait_until(lambda: "curator@proj-a" not in rig.daemon.bindings)

    _reboot(rig)
    assert _queue(rig, "curator@proj-a") == set(), "acked mail is not routed again"
    last = rig.shim(name="curator", scope="proj-a")
    assert wait_until(lambda: last.replaying is False)
    time.sleep(0.2)
    assert last.queue == []


def test_a_failed_room_read_leaves_the_message_waiting_live_and_at_release(
        rig, monkeypatch):
    first = rig.shim(name="reviewer", scope="proj-a")
    second = rig.shim(name="planner", scope="proj-a")
    assert wait_until(lambda: first.replaying is False and second.replaying is False)

    real_channel_name = rig.record.channel_name
    fail_once = [True]

    def flaky_room(channel_id):
        if fail_once[0]:
            fail_once[0] = False
            raise RuntimeError("room lookup failed")
        return real_channel_name(channel_id)

    monkeypatch.setattr(rig.record, "channel_name", flaky_room)
    live_msg = rig.post_as("agent-6", ["reviewer@proj-a", "planner@proj-a"],
                           "live room fail")

    wait_for_queue(second, 1)
    assert [p["message_id"] for p in second.queue] == [live_msg.id]
    assert wait_until(lambda: live_msg.id in _queue(rig, REVIEWER_Q))
    assert live_msg.id not in rig.daemon.bindings[REVIEWER_Q].delivered
    assert first.queue == []

    send_ready(first, "clear")
    wait_for_queue(first, 1)
    assert [p["message_id"] for p in first.queue] == [live_msg.id]

    # At a release: one failing room read skips that row without holding up the row behind.
    held_a = rig.post_as("agent-6", [REVIEWER_Q], "release room fail", next_turn=True)
    held_b = rig.post_as("agent-6", [REVIEWER_Q], "behind room fail", next_turn=True)
    assert wait_until(lambda: {held_a.id, held_b.id} <= _queue(rig, REVIEWER_Q))
    fail_once[0] = True
    send_ready(first, "clear")
    wait_for_queue(first, 2)
    assert [p["message_id"] for p in first.queue][1:] == [held_b.id]
    assert held_a.id not in rig.daemon.bindings[REVIEWER_Q].delivered

    send_ready(first, "clear")
    wait_for_queue(first, 3)
    assert [p["message_id"] for p in first.queue][2:] == [held_a.id]


def test_a_failed_author_read_leaves_mail_waiting_and_feeds_indexes_at_release(
        rig, monkeypatch):
    sender = rig.shim(name="herald", global_=True)
    first = rig.shim(name="reviewer", scope="proj-a")
    second = rig.shim(name="planner", scope="proj-a")
    assert wait_until(lambda: not sender.replaying and not first.replaying
                      and not second.replaying)

    real_attribute = rig.daemon.attribute
    fail_for: set[str] = set()
    fail_next_live = [True]

    def flaky_attribute(msg, *, live=False):
        if live and fail_next_live[0]:
            fail_next_live[0] = False
            raise RuntimeError("author lookup failed live")
        if not live and msg.id in fail_for:
            fail_for.discard(msg.id)
            raise RuntimeError("author lookup failed at release")
        return real_attribute(msg, live=live)

    monkeypatch.setattr(rig.daemon, "attribute", flaky_attribute)
    body = machine_line.compose(["reviewer@proj-a", "planner@proj-a"],
                                "please answer", posture=machine_line.POSTURE_ONCE)
    ask_msg = rig.record.post_as_identity("herald", rig.names_channel, body)

    assert wait_until(lambda: ask_msg.id in _queue(rig, REVIEWER_Q)
                      and ask_msg.id in _queue(rig, "planner@proj-a"))
    assert ask_msg.id not in rig.daemon.sent_by_id
    assert ask_msg.id not in rig.daemon.asks

    send_ready(first, "clear")
    wait_for_queue(first, 1)
    assert [p["message_id"] for p in first.queue] == [ask_msg.id]
    assert ask_msg.id in rig.daemon.sent_by_id
    assert rig.daemon.asks[ask_msg.id]["open"] == {REVIEWER_Q}

    send_ready(second, "clear")
    wait_for_queue(second, 1)
    assert [p["message_id"] for p in second.queue] == [ask_msg.id]
    assert rig.daemon.asks[ask_msg.id]["open"] == {REVIEWER_Q, "planner@proj-a"}

    # At a release: one failing author read leaves the row waiting and delivers the next.
    held_a = rig.post_as("herald", [REVIEWER_Q], "release author fail", next_turn=True)
    held_b = rig.post_as("herald", [REVIEWER_Q], "behind author fail", next_turn=True)
    assert wait_until(lambda: {held_a.id, held_b.id} <= _queue(rig, REVIEWER_Q))
    fail_for.add(held_a.id)
    send_ready(first, "clear")
    wait_for_queue(first, 2)
    assert [p["message_id"] for p in first.queue][1:] == [held_b.id]
    assert held_a.id not in rig.daemon.bindings[REVIEWER_Q].delivered

    send_ready(first, "clear")
    wait_for_queue(first, 3)
    assert [p["message_id"] for p in first.queue][2:] == [held_a.id]


def test_a_failed_book_write_undoes_the_claim_live_and_at_release(rig, monkeypatch):
    shim = rig.shim(**REVIEWER)
    assert wait_until(lambda: shim.replaying is False)

    real_hand = rig.daemon.books.hand
    fail_live = [True]
    fail_ids: set[str] = set()

    def flaky_hand(name, message_id, binding_id):
        if name == REVIEWER_Q and fail_live[0]:
            fail_live[0] = False
            raise sqlite3.OperationalError("books locked live")
        if name == REVIEWER_Q and str(message_id) in fail_ids:
            fail_ids.discard(str(message_id))
            raise sqlite3.OperationalError("books locked at release")
        return real_hand(name, message_id, binding_id)

    monkeypatch.setattr(rig.daemon.books, "hand", flaky_hand)
    first_msg = rig.post_as("agent-6", [REVIEWER_Q], "live book fail")
    after_msg = rig.post_as("agent-6", [REVIEWER_Q], "live after book fail")

    wait_for_queue(shim, 1)
    assert [p["message_id"] for p in shim.queue] == [after_msg.id]
    binding = rig.daemon.bindings[REVIEWER_Q]
    assert first_msg.id not in binding.delivered
    assert first_msg.id not in binding.window_payloads
    assert first_msg.id not in binding.overflow
    assert first_msg.id in _queue(rig, REVIEWER_Q)

    send_ready(shim, "clear")
    wait_for_queue(shim, 2)
    assert [p["message_id"] for p in shim.queue] == [after_msg.id, first_msg.id]
    assert sum(mid == first_msg.id for mid, _, _ in store_rows(REVIEWER_Q)) == 1

    # At a release: one failed book write skips that row, delivers the next, then delivers
    # it at the following release point and counts it once.
    held_a = rig.post_as("agent-6", [REVIEWER_Q], "release book fail", next_turn=True)
    held_b = rig.post_as("agent-6", [REVIEWER_Q], "behind book fail", next_turn=True)
    assert wait_until(lambda: {held_a.id, held_b.id} <= _queue(rig, REVIEWER_Q))
    fail_ids.add(held_a.id)
    send_ready(shim, "clear")
    wait_for_queue(shim, 3)
    assert [p["message_id"] for p in shim.queue][2:] == [held_b.id]
    assert held_a.id not in binding.delivered
    assert any(mid == held_a.id and state == books_mod.WAITING
               for mid, _, state in store_rows(REVIEWER_Q))

    send_ready(shim, "clear")
    wait_for_queue(shim, 4)
    assert [p["message_id"] for p in shim.queue][3:] == [held_a.id]
    assert sum(mid == held_a.id for mid, _, _ in store_rows(REVIEWER_Q)) == 1


def test_a_binding_that_ended_before_claim_with_full_window_never_hides_mail(
        rig, monkeypatch):
    # Case 1: window full, binding ends before claim with no replacement yet.
    first = rig.shim(**REVIEWER)
    assert wait_until(lambda: first.replaying is False)
    filler = [rig.post_as("agent-6", [REVIEWER_Q], f"fill-{n}") for n in range(WINDOW)]
    wait_for_queue(first, WINDOW)
    first_binding = rig.daemon.bindings[REVIEWER_Q]
    assert len(first_binding.window) == WINDOW

    real_read = rig.daemon._read
    drop_once = [True]

    def drop_before_claim(binding, *, quiet=False):
        result = real_read(binding, quiet=quiet)
        if binding is first_binding and drop_once[0]:
            drop_once[0] = False
            first.stop()
            assert wait_until(lambda: rig.daemon.bindings.get(REVIEWER_Q) is not first_binding)
        return result

    monkeypatch.setattr(rig.daemon, "_read", drop_before_claim)
    late_msg = rig.post_as("agent-6", [REVIEWER_Q], "after unbind")
    assert wait_until(lambda: (rig.daemon.books.routed_through() or 0) >= int(late_msg.id))

    second = rig.shim(**REVIEWER)
    assert wait_until(lambda: second.replaying is False)
    second_binding = rig.daemon.bindings[REVIEWER_Q]
    assert wait_until(lambda: late_msg.id in second_binding.delivered)
    with rig.daemon._lock:
        stored = {**second_binding.window_payloads, **second_binding.overflow}
    assert late_msg.id in stored

    # Case 2: window full, binding ends before claim and a new binding is already there.
    second_binding_ref = second_binding
    assert len(second_binding_ref.window) == WINDOW
    third_box: list = []
    starters: list[threading.Thread] = []
    swap_once = [True]

    def swap_before_claim(binding, *, quiet=False):
        result = real_read(binding, quiet=quiet)
        if binding is second_binding_ref and swap_once[0]:
            swap_once[0] = False
            second.stop()
            assert wait_until(lambda: REVIEWER_Q not in rig.daemon.bindings)
            starter = threading.Thread(
                target=lambda: third_box.append(rig.shim(**REVIEWER)), daemon=True)
            starters.append(starter)
            starter.start()
            assert wait_until(lambda: REVIEWER_Q in rig.daemon.bindings)
        return result

    monkeypatch.setattr(rig.daemon, "_read", swap_before_claim)
    live_to_new = rig.post_as("agent-6", [REVIEWER_Q], "live to replacement")
    assert wait_until(lambda: len(third_box) == 1)
    for starter in starters:
        starter.join(5)
        assert not starter.is_alive()
    third_binding = rig.daemon.bindings[REVIEWER_Q]
    assert wait_until(lambda: live_to_new.id in third_binding.delivered)
    with rig.daemon._lock:
        payload = (third_binding.window_payloads.get(live_to_new.id)
                   or third_binding.overflow.get(live_to_new.id))
    assert payload is not None
    assert not payload.get("held"), "new binding took it live, not from a later release"


def test_a_digest_taking_an_id_before_push_skips_requeue_on_closed_conn_and_sets_handed_at(
        rig, monkeypatch):
    shim = rig.shim(**REVIEWER)
    assert wait_until(lambda: shim.replaying is False)
    binding = rig.daemon.bindings[REVIEWER_Q]

    real_push = rig.daemon._push
    at_push = threading.Event()
    release_push = threading.Event()
    pushed_payload: list[dict] = []

    def pause_push(target_binding, payload):
        if target_binding is binding and not pushed_payload:
            pushed_payload.append(payload)
            at_push.set()
            assert release_push.wait(5)
        return real_push(target_binding, payload)

    monkeypatch.setattr(rig.daemon, "_push", pause_push)
    msg = rig.post_as("agent-6", [REVIEWER_Q], "digest before push")
    try:
        assert at_push.wait(5)
        rig.daemon._open_digest(binding.conn, {"ids": [msg.id]})
        with rig.daemon._lock:
            rig.daemon.handed_at.pop((REVIEWER_Q, msg.id), None)
        monkeypatch.setattr(binding.conn, "_ending", True)
        release_push.set()
    finally:
        release_push.set()

    assert wait_until(lambda: (REVIEWER_Q, msg.id) in rig.daemon.handed_at)
    assert msg.id not in _queue(rig, REVIEWER_Q)
    assert msg.id in binding.delivered
    assert any(mid == msg.id and state == books_mod.IN_DIGEST
               for mid, _, state in store_rows(REVIEWER_Q))


def test_a_live_message_arriving_during_a_release_is_pushed_after_the_older_mail(
        rig, monkeypatch):
    shim = rig.shim(**REVIEWER)
    assert wait_until(lambda: shim.replaying is False)
    older_a = rig.post_as("agent-6", [REVIEWER_Q], "older a", next_turn=True)
    older_b = rig.post_as("agent-6", [REVIEWER_Q], "older b", next_turn=True)
    assert wait_until(lambda: {older_a.id, older_b.id} <= _queue(rig, REVIEWER_Q))

    real_get = rig.record.get_message
    live_box: list = []
    sent_live = False

    def post_live_mid_release(message_id):
        nonlocal sent_live
        got = real_get(message_id)
        if not sent_live and str(message_id) == older_a.id:
            sent_live = True
            worker = threading.Thread(
                target=lambda: live_box.append(
                    rig.post_as("agent-6", [REVIEWER_Q], "live during release")),
                daemon=True,
            )
            worker.start()
            time.sleep(0.05)
        return got

    monkeypatch.setattr(rig.record, "get_message", post_live_mid_release)
    send_ready(shim, "clear")
    wait_for_queue(shim, 3)
    assert len(live_box) == 1
    assert [p["message_id"] for p in shim.queue] == [
        older_a.id, older_b.id, live_box[0].id]
