"""Cold sends: the rule, from every sender.

No agent may send another agent a message live while the recipient's cache is expired,
and every sender counts as an agent. A message reaches a bound agent live only when comms has read its cache as warm, or as
fresh on positive evidence. Everything else is held or refused, whoever sent it and by
whatever path.

A cold recipient of every adapter is posted and held, a row in the one queue, never
refused; a read comms cannot make (unknown, a name that unbound mid-check, a failed
`session` query) refuses the post at the send, exit 6, nothing posted, "Nothing was
sent." first and last; an adapter with no clock reads `no-cache` and goes live. `--cold`
is no flag: argparse's exit 2 from every sender. Past the verb, the daemon's `unknown`
read is decided by the send's `[cold-at:…]` on line zero: `-` or a time still ahead
delivers, a time reached or no token at all makes a row. A row goes out only at a
release point: a `turn` carrying `handled` on a passing read, a `ready` with a source, a
register (unflagged rows) on a passing read. Never with another message: no piggyback.
There is no gate file and no `never_held`.

Sections: (a) `clock_state`, (b) the verb with no exemption, (c) `--cold`, (d) the
daemon's gate, past the verb, (e) the race, (f) a turn's read and a session id two
bindings report, (g) `never_held` retired, (h) `moxi comms cache`, (i) the wrong root
holds, (j) the shim's evidence, and (k) `turned` across a respawn.

Every rig test runs on both backends (BOTH_BACKENDS), never Discord. The cache
clock reads fixture transcripts under the rig's tmp projects root (`CLAUDE_CONFIG_DIR`, set by
`conftest.env`). The `only_tmp_paths` guard fails a test whose comms paths leave tmp.
Nothing here calls `monkeypatch.undo()`.
"""

from __future__ import annotations

import io
import os
import shutil
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from conftest import (assistant_line, cache_absent, cache_api, projects_root, put_cursor,
                      raw_connection,
                      record_rows, send_turn, settle, store_rows, synced, wait_for_queue,
                      unreadable, wait_until, write_transcript)

from moxi import exit as moxi_exit, paths as core_paths
from moxi_comms.store import books as books_mod
from moxi_comms import cache, cli, machine_line, paths
from moxi_comms.adapters.claude_shim import ACTIVITY_METHODS, ClaudeShim
from moxi_comms.client import DaemonClient
from moxi_comms.daemon import Daemon
from moxi_comms.paths import daemon_socket
from moxi_comms.provision import NAMES
from moxi_comms.sender import SenderIdentity
from moxi_dev.testing import PROC_WAIT_S

# Fixtures shared with test_cold_sends.py. Imported, so pytest finds them here too.
from test_cold_sends import bind, reboot  # noqa: F401

import shim_drive

PLANNER = dict(name="planner", scope="proj-a")
REVIEWER = dict(name="reviewer", scope="proj-a")
REVIEWER_Q = "reviewer@proj-a"
HELPER_Q = "helper@proj-a"            # a bare claude-shim binding (`bare_shim`)
CODER_Q = "coder@proj-a"              # a codex agent

SESS_A = "aaaaaaaa-1111-4111-8111-111111111111"
SESS_B = "bbbbbbbb-2222-4222-8222-222222222222"
SESS_C = "cccccccc-3333-4333-8333-333333333333"
SESS_D = "dddddddd-4444-4444-8444-444444444444"
SESS_BLANK = "eeeeeeee-5555-4555-8555-555555555555"

HOUR = 3600

AS_AGENT = dict(name=PLANNER["name"], scope=PLANNER["scope"], env=None)
AS_OPERATOR = dict(name=None, scope=None, env={"MOXI_COMMS_OPERATOR": "900001"})
AS_CONSOLE = dict(name="console", scope="acme", env=None)
LANES = [AS_AGENT, AS_OPERATOR, AS_CONSOLE]
LANE_IDS = ["agent", "operator", "console"]


def held_last(q=REVIEWER_Q):
    """A held send's last line for one chosen name."""
    return (f"Sent and held: {q} reads this after its own next turn, or when its session "
            "is cleared, compacted or restarted. Nothing wakes it for this message alone.")


HELD_LAST = held_last()


# ------------------------------------------------------------------------ the guard

#: How a Windows named pipe's address starts; such an address is a name, not a file.
PIPE_PREFIX = "\\\\.\\pipe\\"


def _live_paths():
    return {
        "socket": paths.daemon_socket(),
        "store": paths.comms_db(),
        "tokens": paths.tokens_dir(),
        "cursors": paths.cursors_dir(),
        "claude projects": Path(cache_api().projects_root(None)),
        "shim root": Path(cache_api().projects_root(os.environ)),
    }


def assert_all_under(found, roots, when):
    """Fails unless every path in `found` (a name -> path mapping) resolves under one of
    `roots`. The guard's check, kept apart from the fixture so a test can drive it
    (a test-temp guard accepts the run's own pytest base temp
    or `tempfile.gettempdir()`, and nothing else).

    A Windows pipe address is checked by its name and never resolved, since resolving
    one opens the pipe: it passes only as the address `moxi.ipc` gives comms' daemon
    under the current environment, whose runtime folder is then checked as a path."""
    from moxi import ipc

    roots = [Path(root).resolve() for root in roots]
    for what, path in found.items():
        if str(path).startswith(PIPE_PREFIX):
            expected = ipc.address("comms", "daemon")
            assert str(path) == expected, (
                f"{when}: the {what} pipe {path} is not {expected}, the daemon's pipe "
                "under this test's runtime folder; this test could reach live comms state")
            what, path = f"{what} pipe's runtime", paths.runtime_dir()
        resolved = Path(path).resolve()
        assert any(resolved.is_relative_to(root) for root in roots), (
            f"{when}: the {what} path {resolved} is under neither "
            f"{' nor '.join(str(root) for root in roots)}; this test could reach live "
            "comms state")


@pytest.fixture(autouse=True)
def only_tmp_paths(tmp_path_factory):
    """Fails the test if any path comms resolves -- the socket, STATE, the record, the
    gate file, the transcripts the clock reads -- is not test temp, before the test and
    again after it (a mid-test `monkeypatch.undo()` puts the live paths back, and a
    name could then bind on a live daemon). Test temp is the run's own pytest
    base temp, which `PYTEST_DEBUG_TEMPROOT` may put outside /tmp, or
    `tempfile.gettempdir()`, where the suites' short socket dirs stay."""
    roots = (tmp_path_factory.getbasetemp(), tempfile.gettempdir())
    assert_all_under(_live_paths(), roots, "before the test")
    yield
    assert_all_under(_live_paths(), roots, "after the test")


def test_the_guard_passes_a_path_under_either_root(tmp_path_factory):
    base = tmp_path_factory.getbasetemp()
    gettemp = Path(tempfile.gettempdir())
    assert_all_under({"base": base / "x", "gettempdir": gettemp / "x"},
                     (base, gettemp), "probe")


def test_the_guard_fails_a_path_outside_both_roots_and_names_both(tmp_path_factory):
    base = tmp_path_factory.getbasetemp().resolve()
    gettemp = Path(tempfile.gettempdir()).resolve()
    outside = Path("/proc/self/x")       # under neither root, whatever $HOME or TMPDIR is
    with pytest.raises(AssertionError) as raised:
        assert_all_under({"socket": outside}, (base, gettemp), "probe")
    said = str(raised.value)
    assert "probe: the socket path" in said
    assert str(base) in said and str(gettemp) in said


@pytest.fixture
def a_pipe(monkeypatch):
    """The daemon's address as a Windows pipe, on every system, and a `resolve` that
    fails the test if it is ever asked to resolve a pipe."""
    from moxi import ipc

    pipe = PIPE_PREFIX + "moxi-comms-daemon-0123abcd"
    monkeypatch.setattr(ipc, "address", lambda module, name, env=None: pipe)
    resolve = Path.resolve

    def resolve_no_pipe(self, *args, **kwargs):
        assert not str(self).startswith(PIPE_PREFIX), f"the guard resolved {self}"
        return resolve(self, *args, **kwargs)

    monkeypatch.setattr(Path, "resolve", resolve_no_pipe)
    return pipe


def test_the_guard_passes_the_daemons_pipe_by_name_without_resolving_it(
        tmp_path_factory, a_pipe):
    roots = (tmp_path_factory.getbasetemp(), tempfile.gettempdir())
    assert_all_under({"socket": a_pipe}, roots, "probe")


def test_the_guard_fails_a_pipe_of_another_name(tmp_path_factory, a_pipe):
    roots = (tmp_path_factory.getbasetemp(), tempfile.gettempdir())
    other = PIPE_PREFIX + "moxi-comms-daemon-ffffffff"
    with pytest.raises(AssertionError) as raised:
        assert_all_under({"socket": other}, roots, "probe")
    assert f"probe: the socket pipe {other} is not {a_pipe}" in str(raised.value)


def test_the_guard_fails_the_pipe_when_its_runtime_dir_is_outside(
        tmp_path_factory, a_pipe, monkeypatch):
    base = tmp_path_factory.getbasetemp()
    with monkeypatch.context() as patched, pytest.raises(AssertionError) as raised:
        patched.setattr(paths, "runtime_dir", lambda env=None: Path("/proc/self/x"))
        assert_all_under({"socket": a_pipe}, (base, tempfile.gettempdir()), "probe")
    assert "probe: the socket pipe's runtime path" in str(raised.value)


# --------------------------------------------------------------------------- helpers

def posted(rig):
    return rig.record.history(rig.names_channel)


def held_of(rig, q=REVIEWER_Q):
    """The ids waiting in `q`'s queue: one queue holds offline, cold and flagged mail
    alike."""
    with rig.daemon._lock:
        return set(rig.daemon.queue.get(q, {}))


def queued_ids(shim_or_queue):
    queue = getattr(shim_or_queue, "queue", shim_or_queue)
    return [p["message_id"] for p in queue]


def nudge(rig):
    if hasattr(rig.record, "nudge"):
        rig.record.nudge()


def post(rig, recipients, text="past the verb", *, next_turn=False,
         display="planner@proj-a", cold_at=None):
    """A stamped setup row past the verb, then a nudge: what a process that skips
    `comms send` does. Line zero carries no
    `[cold-at:…]` token unless `cold_at` gives its values."""
    msg = rig.post_as(display, list(recipients), text, next_turn=next_turn,
                      cold_at=cold_at)
    nudge(rig)
    return msg


def raw_activity(pushes, q, **fields):
    """An `activity` frame on a bare binding's own connection (a bare claude-shim, a codex or an
    opencode agent bound by `adapters`): the release points ride
    these frames, whichever adapter code sends them."""
    kind = fields.pop("kind", None)
    pushes.client.notify(ACTIVITY_METHODS.get(kind, "activity"), {"identity": q, **fields})


def raw_turn(pushes, q, handled=(), unhandled=()):
    """A turn end on a bare binding's own connection, as the adapters send it: one
    digest opened for the `handled` message ids and one for the `unhandled` ones, then
    `turn_ended` naming them."""
    def opened(ids) -> list:
        ids = [str(i) for i in ids]
        if not ids:
            return []
        return [pushes.client.call("open_digest", {"ids": ids}, timeout=5.0)["digest"]]

    handled_d, unhandled_d = opened(handled), opened(unhandled)
    return pushes.client.call("turn_ended", {"identity": q, "turned": True,
                                             "handled": handled_d,
                                             "unhandled": unhandled_d}, timeout=5.0)


def raw_ready(pushes, q, source):
    raw_activity(pushes, q, kind="ready", source=source)


def send(rig, to, text="hello", *flags, who=AS_AGENT):
    return rig.send(to, text, *flags, sender=who)


class Pushes:
    """A bare adapter binding that records what the daemon pushes to it."""

    def __init__(self):
        self.frames = []

    def __call__(self, method, params):
        self.frames.append({"op": method, **params})

    def delivered(self):
        return [f["payload"] for f in self.frames if f.get("op") == "deliver"]

    def ids(self):
        return [p["message_id"] for p in self.delivered()]


@pytest.fixture
def adapters():
    """Bare bindings (a claude-shim, a codex agent, the operator) that record
    deliveries. Closed at the end of the test."""
    made = []

    def _bind(**kw):
        pushes = Pushes()
        c = DaemonClient(daemon_socket(), on_push=pushes).connect()
        c.bind(**kw)
        # The daemon answers a bind before it runs the bind's replay and release
        # point, and it serves one connection's messages in order: a read answered on
        # this connection means both have run, and `synced` then waits for what they
        # pushed to reach the handler. Without it, a release point that runs late reads
        # whatever the test has set up since (a transcript warmed after a post was
        # held) and hands a row the test means to keep.
        synced(c)
        made.append(c)
        pushes.client = c
        return pushes

    yield _bind
    for c in made:
        c.close()


def bare_shim(adapters, name="helper", sid=SESS_D, age=None, **kw):
    """`helper@proj-a` held by a bare claude-shim binding on session `sid` (`""`: a
    session that has made no request yet, `fresh`), with a transcript `age` seconds old
    when given. The bare binding reports its own root, so its mail is read by the same
    clock as a shim's, and records what the daemon pushes."""
    if sid and age is not None:
        write_transcript(sid, age)
    return adapters(name=name, scope="proj-a", adapter="claude-shim",
                    session_id=sid or SESS_BLANK, projects_root=str(projects_root()),
                    turned=bool(sid))


def shim(rig, sid=SESS_A, *, age="none", **kw):
    """reviewer's shim with session `sid`; `age` a number writes a transcript whose last
    request is that old, None writes one with no assistant line, "none" writes nothing
    (a session that has not been prompted)."""
    if age is None:
        write_transcript(sid, None)
    elif age != "none":
        write_transcript(sid, age)
    return rig.shim(**{**REVIEWER, **kw}, session_id=sid)


# ============================================================ (a) clock_state
# The transcript reader itself is the cache module's, and its pure reads are tested in
# its suite. What stays is comms' seam: what reads without the module, and
# that a read never raises.

@pytest.mark.parametrize("adapter", ["something-new", None, "harness-kind", "person-kind"])
def test_an_adapter_with_no_clock_reads_no_cache(adapter):
    """No clock, live: an adapter comms has no clock for reads
    `no-cache`, a passing read, with the reason naming the adapter; never `unknown`, so
    its mail is never refused nor queued for lack of a clock. (codex and opencode have a
    clock of their own, `test_cache_clock.py`; a module's kind, `test_cache_seam.py`.)"""
    clock = cache.clock_state(adapter, SESS_A)
    assert clock.kind == "no-cache" and clock.kind in cache.PASSING
    assert clock.code == cache.NO_CLOCK
    assert clock.reason == f"comms has no cache clock for {adapter or 'unknown'} agents"


def test_a_shim_with_no_id_is_unknown():
    cache_api()
    clock = cache.clock_state("claude-shim", None, projects_root="/tmp", turned=False)
    assert (clock.kind, clock.code) == ("unknown", "no-session-yet")


def test_a_warm_and_a_cold_clock_through_the_seam(tmp_path):
    cache_api()
    write_transcript(SESS_A, 30)
    write_transcript(SESS_B, 2 * HOUR)
    root = str(projects_root())
    assert cache.clock_state("claude-shim", SESS_A, projects_root=root).kind == "warm"
    cold = cache.clock_state("claude-shim", SESS_B, projects_root=root)
    assert (cold.kind, cold.ttl_s) == ("cold", HOUR)
    fresh = cache.clock_state("claude-shim", SESS_C, projects_root=root, turned=False)
    assert fresh.kind == "fresh", "no transcript, on the session's own word"


def test_clock_state_never_raises(monkeypatch):
    monkeypatch.setattr(cache_api(), "read", lambda *a, **k: 1 / 0)
    clock = cache.clock_state("claude-shim", SESS_A, projects_root="/tmp", turned=False)
    assert clock.kind == "unknown" and "ZeroDivisionError" in clock.reason
    assert clock.code == cache.READ_FAILED


# ================================================= (b) the verb, with no exemption

def _hold_state(rig, adapters, state, tmp_path=None):
    """Bind the recipient for one state that does not pass; returns the tag to send
    to."""
    if state in ("codex cold", "opencode cold"):
        kind = state.split()[0]
        adapters(name="coder", scope="proj-a", adapter=kind,
                 report=cold_harness_report(kind, tmp_path))
        return CODER_Q
    if state == "cold":
        shim(rig, SESS_A, age=2 * HOUR)
        return "reviewer@proj-a"
    if state == "no session id":
        rig.shim(**REVIEWER, session_id=None)
        return "reviewer@proj-a"
    if state == "unreadable":
        unreadable(write_transcript(SESS_A, 60))
        shim(rig, SESS_A)
        return "reviewer@proj-a"
    if state == "no evidence":
        s = shim(rig, SESS_A)               # no transcript ...
        s.note_turned()                     # ... and a turn already seen
        s.notify_activity(None)
        wait_until(lambda: rig.daemon.bindings[REVIEWER_Q].turned)
        return "reviewer@proj-a"
    if state == "bare cold":
        bare_shim(adapters, sid=SESS_D, age=3 * HOUR)
        return HELPER_Q
    if state in ("codex", "opencode"):
        adapters(name="coder", scope="proj-a", adapter=state)
        return CODER_Q
    raise AssertionError(state)


#: A cold read, on every adapter: posted and held, a row.
HELD_STATES = ["cold", "bare cold", "codex cold", "opencode cold"]
#: A read comms cannot make, on every adapter: refused, exit 6, nothing posted.
#: A codex or opencode binding that reported no session reads unknown.
REFUSED_STATES = ["no session id", "unreadable", "no evidence", "codex", "opencode"]


def _bind_lane(bind, who):
    """The console's lane holds a binding of its own, as a module's own process does, so
    a post that goes has a credential to go with."""
    if who is AS_CONSOLE:
        bind(name="console", scope="acme")


@pytest.mark.parametrize("state", HELD_STATES + REFUSED_STATES)
@pytest.mark.parametrize("who", LANES, ids=LANE_IDS)
def test_every_sender_is_held_or_refused_in_every_state_that_does_not_pass(
        rig, adapters, bind, tmp_path, who, state):
    """The operator's lane and the console are checked like any agent, for every state that is not warm, fresh or no-cache. A cold recipient of any
    adapter is posted and held, exit 0, a row and no delivery; a read comms cannot
    make refuses the post, exit 6, nothing posted, whatever the adapter."""
    if who is AS_OPERATOR and state in HELD_STATES and rig.backend != "local":
        pytest.skip("a held post on the operator's lane needs local's operator credential")
    if state in HELD_STATES:
        _bind_lane(bind, who)
    to = _hold_state(rig, adapters, state, tmp_path)
    try:
        code, out = send(rig, to, "may this go?", who=who)
    finally:
        for p in projects_root().rglob("*.jsonl"):
            p.chmod(0o600)
    lines = out.splitlines()
    if state in HELD_STATES:
        assert code == 0, out
        (msg,) = posted(rig)
        assert lines[0].startswith(f"sent {msg.id} ") and lines[1].startswith("held: ")
        assert lines[-1].startswith(held_last(to)), out
        assert wait_until(lambda: msg.id in held_of(rig, to))
        time.sleep(0.1)
        assert msg.id not in rig.daemon.bindings[to].delivered, "held, not delivered"
    else:
        assert code == moxi_exit.TEMPFAIL, out
        assert lines[0].startswith(f"Nothing was sent: comms could not read {to}'s cache ("), out
        assert lines[1:] == ["Send it again in a moment; a read that succeeds holds or "
                             "delivers it.", "Nothing was sent."], out
        assert posted(rig) == [] and held_of(rig, to) == set()
    assert "--cold" not in out


def test_warm_and_fresh_are_sent(rig, adapters):
    """(A free model's `no-cache` goes live too: `test_cache_clock.py`.)"""
    shim(rig, SESS_A, age=60)
    assert send(rig, REVIEWER_Q)[0] == 0
    bare_shim(adapters, sid="")                       # no request yet: fresh
    assert send(rig, HELPER_Q)[0] == 0


def test_a_never_prompted_session_reads_fresh_and_is_sent(rig):
    s = shim(rig, SESS_B)                     # no transcript, own root, no prompt
    code, out = send(rig, REVIEWER_Q, "first task")
    assert code == 0, out
    wait_for_queue(s, 1)


def test_a_small_cold_context_is_held(rig):
    shim(rig, SESS_A, age=HOUR + 12 * 60)
    write_transcript(SESS_A, HOUR + 12 * 60)
    code, out = send(rig, REVIEWER_Q)
    assert code == 0 and len(posted(rig)) == 1
    assert out.splitlines()[1].startswith("held: reviewer@proj-a's cache went cold 12m ago")


def test_a_failed_session_query_refuses_the_post(rig, monkeypatch):
    """A `session` query that fails refuses the post, exit 6."""
    shim(rig, SESS_A, age=60)
    real = DaemonClient.call

    def broken(self, kind, params=None, **kw):
        if kind == "session":
            from moxi_comms.client import DaemonError
            raise DaemonError("the daemon fell over")
        return real(self, kind, params, **kw)

    monkeypatch.setattr(DaemonClient, "call", broken)
    code, out = send(rig, REVIEWER_Q)
    assert code == moxi_exit.TEMPFAIL and posted(rig) == []
    assert out.splitlines()[0] == ("Nothing was sent: comms could not ask the daemon about "
                                   "reviewer@proj-a (the session query failed (the daemon "
                                   "fell over)).")
    assert out.splitlines()[-1] == "Nothing was sent."


@pytest.mark.parametrize("older", ["no session query", "no verdict"])
def test_a_session_answer_with_no_verdict_refuses_the_post(rig, monkeypatch, older):
    """There is no old-daemon reason and no version check: a `session` query refused as an unknown kind is a failed query, and an
    answer with no verdict reads `unknown`. Each refuses the post, exit 6, as a read
    comms could not make."""
    from moxi_comms.daemon import Refusal
    shim(rig, SESS_A, age=60)
    real = rig.daemon._session_query

    def old(frame):
        if older == "no session query":
            raise Refusal("unknown query kind 'session'")
        answer = real(frame)
        for key in ("cache_kind", "age_s", "cache_reason"):
            answer.pop(key)
        return answer

    monkeypatch.setattr(rig.daemon, "_session_query", old)
    code, out = send(rig, REVIEWER_Q)
    assert code == moxi_exit.TEMPFAIL and posted(rig) == []
    assert out.splitlines()[0] == {
        "no session query": ("Nothing was sent: comms could not ask the daemon about "
                             "reviewer@proj-a (the session query failed (unknown query "
                             "kind 'session'))."),
        "no verdict": ("Nothing was sent: comms could not read reviewer@proj-a's cache "
                       "(no reason given)."),
    }[older]
    assert "older than this comms" not in out
    assert out.splitlines()[-1] == "Nothing was sent."


def test_an_unbound_recipient_waits_and_is_told_what_releases_it(rig):
    """Not bound: posted, a row, and the NOTE says what releases mail for a name
    that is not bound."""
    code, out = send(rig, "nobody-yet", "hello", "--new-name")
    assert code == 0 and len(posted(rig)) == 1
    (msg,) = posted(rig)
    (q,) = [line.split()[1] for line in out.splitlines() if line.startswith("NOTE: ")]
    assert out.splitlines()[-1] == cli.NOT_BOUND_NOTE.format(name=q)
    assert wait_until(lambda: msg.id in held_of(rig, q))


def test_held_reads_the_cache_and_a_cold_recipient_waits_as_flagged(rig):
    """`--held` reads the recipient's cache like any send: a cold read posts and the
    message waits as flagged (the flag, not the read, makes the row), with the cold
    recipient's `held:` line and the `--held` NOTE."""
    s = shim(rig, SESS_A, age=9 * HOUR)
    code, out = send(rig, REVIEWER_Q, "later", "--held")
    assert code == 0, out
    (msg,) = posted(rig)
    assert cli.HELD_NOTE.format(name=REVIEWER_Q) in out.splitlines()
    assert [line for line in out.splitlines() if line.startswith("held: ")] == [
        out.splitlines()[1]], out
    assert wait_until(lambda: msg.id in held_of(rig))
    time.sleep(0.1)
    assert s.queue == []


def test_held_to_a_recipient_comms_cannot_read_is_refused(rig):
    """An unknown read refuses a flagged send too; it is not held."""
    rig.shim(**REVIEWER, session_id=None)
    code, out = send(rig, REVIEWER_Q, "later", "--held")
    assert code == moxi_exit.TEMPFAIL and posted(rig) == [], out
    assert out.splitlines()[0] == ("Nothing was sent: comms could not read "
                                   "reviewer@proj-a's cache (no session id reported yet).")
    assert held_of(rig) == set()


def test_the_hold_text_for_an_agent(rig):
    shim(rig, SESS_A, age=2 * HOUR + 600)
    write_transcript(SESS_A, 2 * HOUR + 600)
    code, out = send(rig, REVIEWER_Q)
    lines = out.splitlines()
    assert code == 0 and lines[0].startswith("sent ")
    # "went cold" is the age less the lifetime: last turn 2h10m ago, cold for 1h10m.
    assert lines[1].startswith("held: reviewer@proj-a's cache went cold 1h10m ago (last "
                               "turn ")
    assert lines[1].endswith(")."), lines[1]       # the line ends after its cold sentence
    assert lines[2:] == [HELD_LAST]


def test_the_hold_text_on_the_operators_lane(rig):
    if rig.backend != "local":
        pytest.skip("the credentialled operator lane is local's; the hold comes first, "
                    "but the lane needs the store to be the lane at all")
    shim(rig, SESS_A, age=2 * HOUR)
    code, out = send(rig, REVIEWER_Q, who=AS_OPERATOR)
    assert code == 0, out
    assert out.splitlines()[-1] == (HELD_LAST + " To reach it now, type into its session "
                                    "yourself.")


def test_the_refusal_text_for_an_unreadable_codex_recipient(rig, adapters):
    """A codex agent comms cannot read refuses the whole post, the
    cold reviewer beside it included; "Nothing was sent." first and last, the way to
    reach the others, the retry, and no `held:` line and no re-run line."""
    shim(rig, SESS_A, age=2 * HOUR)
    adapters(name="coder", scope="proj-a", adapter="codex")
    code, out = send(rig, "reviewer@proj-a,coder@proj-a")
    assert code == moxi_exit.TEMPFAIL and posted(rig) == []
    assert out.splitlines() == [
        "Nothing was sent: comms could not read coder@proj-a's cache (no thread id "
        "reported yet).",
        "To reach the other recipients now, send it again without coder@proj-a.",
        "Send it again in a moment; a read that succeeds holds or delivers it.",
        "Nothing was sent.",
    ]
    assert held_of(rig) == set() and held_of(rig, CODER_Q) == set()


def test_a_caller_past_the_verb_is_still_held(rig):
    """In-process, as a caller inside a session calls the verb (holding the
    sender, through its claim socket): `_send` is held -- posted, exit 0, and kept by the daemon
    for the recipient's own next turn."""
    shim(rig, SESS_A, age=2 * HOUR)
    args = SimpleNamespace(to=REVIEWER_Q, text="round the verb",
                           held=False, standing=False, audience=None,
                           posture="none", new=False, reply_to=None)
    out = io.StringIO()
    planner = SenderIdentity(qualified="planner@proj-a", scope="proj-a", name="planner")
    with rig.session_holding(planner) as claim_socket:
        ctx = cli.Context(record=rig.record, db_path=paths.comms_db(),
                          socket_path=paths.daemon_socket(),
                          env={"MOXI_COMMS_PROJECT": "proj-a",
                               "MOXI_COMMS_CLAIM_SOCKET": claim_socket}, out=out)
        code = cli._send(args, ctx, tags=[REVIEWER_Q], reply_to=None, channel_room=NAMES)
    assert code == 0, out.getvalue()
    assert out.getvalue().splitlines()[-1] == HELD_LAST
    (msg,) = posted(rig)
    assert wait_until(lambda: msg.id in held_of(rig))


# ================================================================== (c) --cold

def _lane_posts(rig, who):
    if who is AS_OPERATOR and rig.backend != "local":
        pytest.skip("a post on the operator's lane needs local's operator credential")


@pytest.mark.parametrize("who", LANES, ids=LANE_IDS)
def test_send_cold_is_argparses_error_from_every_sender(rig, bind, who):
    """`--cold` is no flag, so from every sender it is argparse's
    "unrecognized arguments", exit 2, and nothing is posted."""
    _lane_posts(rig, who)
    _bind_lane(bind, who)
    shim(rig, SESS_A, age=60)
    with pytest.raises(SystemExit) as exc:
        send(rig, REVIEWER_Q, "anyway", "--cold", who=who)
    assert exc.value.code == 2
    assert posted(rig) == []


@pytest.mark.parametrize("who", LANES, ids=LANE_IDS)
def test_reply_cold_is_argparses_error_from_every_sender(rig, bind, who):
    _lane_posts(rig, who)
    _bind_lane(bind, who)
    shim(rig, SESS_A, age=60)
    ask = rig.post_as(REVIEWER_Q, ["planner@proj-a"], "q?")
    with pytest.raises(SystemExit) as exc:
        rig.cli(["reply", ask.id, "a.", "--cold"],
                name=who["name"], scope=who["scope"], env=who["env"])
    assert exc.value.code == 2
    assert posted(rig) == [ask]


@pytest.mark.parametrize("verb", ["send", "reply"])
def test_help_does_not_teach_cold(verb, capsys):
    with pytest.raises(SystemExit):
        cli.build_parser().parse_args([verb, "--help"])
    assert "--cold" not in capsys.readouterr().out


def test_the_cure_never_carries_cold():
    """It carries `--held` (every recipient takes it), never
    `--cold`."""
    args = SimpleNamespace(cold=True, held=True, standing=False, posture=None)
    assert cli._cure_flags(args) == " --held"


# ========================================================== (d) the daemon's gate

def test_a_cold_shim_recipient_is_held_then_released_by_its_own_warm_turn(rig):
    """Cold-held: a row. A turn that ends on a cold read releases
    nothing; the turn that warms the cache does, `held: true`. The row stays until a
    `turn` names the id handled."""
    s = shim(rig, SESS_A, age=2 * HOUR)
    msg = post(rig, [REVIEWER_Q])
    wait_until(lambda: msg.id in held_of(rig))
    time.sleep(0.1)
    assert s.queue == [] and held_of(rig) == {msg.id}
    send_turn(s)                               # a turn end while still cold
    time.sleep(0.2)
    assert s.queue == []
    write_transcript(SESS_A, 5)                # its own turn: the clock is warm again
    send_turn(s)                               # the Stop of that turn
    (payload,) = wait_for_queue(s, 1)
    assert payload["message_id"] == msg.id and payload["held"] is True
    assert held_of(rig) == {msg.id}, "the row stays until the adapter names it handled"
    send_turn(s, handled=[msg.id])
    assert wait_until(lambda: held_of(rig) == set())
    assert wait_until(lambda: record_rows(rig.record, REVIEWER_Q) == set())


def test_cold_held_mail_waits_while_newer_mail_goes_once_warm(rig):
    """No piggyback: once the cache is warm again, a newer message goes alone;
    the cold-held row waits for the name's next release point, its own turn."""
    s = shim(rig, SESS_A, age=2 * HOUR)
    first = post(rig, [REVIEWER_Q], "first")
    wait_until(lambda: first.id in held_of(rig))
    write_transcript(SESS_A, 5)
    second = post(rig, [REVIEWER_Q], "second")
    wait_for_queue(s, 1)
    time.sleep(0.2)
    assert queued_ids(s) == [second.id] and held_of(rig) == {first.id}
    send_turn(s)
    assert queued_ids(wait_for_queue(s, 2)) == [second.id, first.id]


def test_a_cold_bare_binding_is_held_and_released_by_its_own_warm_turn(rig, adapters):
    """A bare binding is no branch. Cold, its mail is a row, never refused. A
    newer message on a warm read goes alone, a rescan hands nothing more, and the
    binding's next turn on the warm read releases the row."""
    helper = bare_shim(adapters, sid=SESS_D, age=3 * HOUR)
    msg = post(rig, [HELPER_Q])
    assert wait_until(lambda: msg.id in held_of(rig, HELPER_Q))
    write_transcript(SESS_D, 5)                # warm now
    newer = post(rig, [HELPER_Q], "newer")
    wait_until(lambda: helper.ids())
    rig.daemon.rescan()
    time.sleep(0.1)
    assert helper.ids() == [newer.id], "the row waits for a release point, not other mail"
    raw_turn(helper, HELPER_Q)
    wait_until(lambda: len(helper.ids()) == 2)
    assert helper.ids() == [newer.id, msg.id]
    assert helper.delivered()[1]["held"] is True
    raw_turn(helper, HELPER_Q, handled=[newer.id, msg.id])
    assert wait_until(lambda: held_of(rig, HELPER_Q) == set())


def cold_harness_report(kind, tmp_path) -> dict:
    """A codex or opencode binding's report over a cache that reads cold: a rollout
    whose last request was 3 hours ago, an opencode session whose last request on a
    5-minute row was 10 minutes ago (`test_cache_clock.py` builds both)."""
    from test_cache_clock import (BUILD_NULL, SID, TID, real_oc, real_rollout,
                                  sessions_root)
    if kind == "codex":
        root = sessions_root(tmp_path)
        real_rollout(root, 3 * HOUR)
        return {"session_id": TID, "cache_source": str(root), "turned": True}
    db = real_oc(tmp_path, 600)
    return {"session_id": SID, "cache_source": str(db.path), "turned": True,
            "agent_model": BUILD_NULL}


@pytest.mark.parametrize("kind", ["codex", "opencode"])
def test_a_codex_or_opencode_recipient_is_held(rig, adapters, kind, tmp_path):
    """A cold codex or opencode agent is held like any, a row, not refused. Its
    compaction (`ready source=compact`) releases the row with no read."""
    coder = adapters(name="coder", scope="proj-a", adapter=kind,
                     report=cold_harness_report(kind, tmp_path))
    assert rig.daemon._read(rig.daemon.bindings[CODER_Q]).kind == "cold"
    msg = post(rig, [CODER_Q])
    assert wait_until(lambda: msg.id in held_of(rig, CODER_Q))
    time.sleep(0.1)
    assert coder.ids() == []
    raw_ready(coder, CODER_Q, "compact")
    wait_until(lambda: coder.ids())
    assert coder.ids() == [msg.id] and coder.delivered()[0]["held"] is True


def test_a_model_with_no_lifetime_row_reads_no_cache_and_goes_live(rig, adapters,
                                                                    tmp_path):
    """No lifetime row, live: an opencode model comms knows no
    lifetime for reads `no-cache`, with the reason saying so, and its mail is delivered
    live, never queued for the missing row."""
    from test_cache_clock import BUILD_NULL, SID, real_oc
    db = real_oc(tmp_path, 3 * HOUR, provider="nowhere", model="unlisted-model")
    coder = adapters(name="coder", scope="proj-a", adapter="opencode",
                     report={"session_id": SID, "cache_source": str(db.path),
                             "turned": True, "agent_model": BUILD_NULL})
    clock = rig.daemon._read(rig.daemon.bindings[CODER_Q])
    assert (clock.kind, clock.code) == ("no-cache", cache.NO_ROW), clock
    msg = post(rig, [CODER_Q])
    assert wait_until(lambda: coder.ids() == [msg.id])
    assert held_of(rig, CODER_Q) == set()


def test_deferred_mail_at_a_bind_into_a_cold_resumed_session_is_held(rig):
    """Offline mail is a row; a register into a cold resumed session releases
    nothing, and the first turn on a warm read does."""
    msg = post(rig, [REVIEWER_Q], "while you were away")
    assert wait_until(lambda: msg.id in held_of(rig))
    s = shim(rig, SESS_A, age=5 * HOUR)        # `--resume`: the old transcript, cold
    wait_until(lambda: not s.replaying)
    time.sleep(0.1)
    assert s.queue == [] and held_of(rig) == {msg.id}
    write_transcript(SESS_A, 5)
    send_turn(s)
    (payload,) = wait_for_queue(s, 1)
    assert payload["message_id"] == msg.id and payload["held"] is True


@pytest.mark.parametrize("kind", ["codex", "opencode"])
def test_held_mail_at_a_codex_bind_waits_for_a_real_boundary(rig, adapters, kind,
                                                             tmp_path):
    """Every adapter takes held mail: a flagged row waits through a codex or
    opencode register, never refused, and goes at its session start."""
    held = post(rig, [CODER_Q], "later", next_turn=True)
    assert wait_until(lambda: held.id in held_of(rig, CODER_Q))
    coder = adapters(name="coder", scope="proj-a", adapter=kind,
                     report=cold_harness_report(kind, tmp_path))
    time.sleep(0.2)
    assert coder.ids() == [] and held_of(rig, CODER_Q) == {held.id}
    raw_ready(coder, CODER_Q, "startup")
    wait_until(lambda: coder.ids())
    assert coder.ids() == [held.id] and coder.delivered()[0]["held"] is True


@pytest.mark.parametrize("anchor,released", [("", True), ("cold", False)],
                         ids=["fresh", "cold"])
def test_held_mail_at_a_bare_binding_bind(rig, adapters, anchor, released):
    """A flagged row waits through a bare binding's register on any read; its
    next turn releases it on a passing read (a transcript with no request reads fresh)
    and not on a cold one."""
    held = post(rig, [HELPER_Q], "later", next_turn=True)
    assert wait_until(lambda: held.id in held_of(rig, HELPER_Q))
    helper = bare_shim(adapters, sid="" if anchor == "" else SESS_D,
                    age=None if anchor == "" else 2 * HOUR)
    wait_until(lambda: HELPER_Q in rig.daemon.bindings)
    time.sleep(0.2)
    assert helper.ids() == [] and held_of(rig, HELPER_Q) == {held.id}
    if anchor == "":
        write_transcript(SESS_BLANK, None)    # a turn, and still no request: fresh
    raw_turn(helper, HELPER_Q)
    if released:
        assert wait_until(lambda: helper.ids() == [held.id])
        assert helper.delivered()[0]["held"] is True
    else:
        time.sleep(0.2)
        assert helper.ids() == [] and held_of(rig, HELPER_Q) == {held.id}


def test_the_binds_cursor_never_passes_a_cold_held_id(rig):
    put_cursor(REVIEWER_Q, "1")
    before = post(rig, [REVIEWER_Q], "while unbound")
    assert wait_until(lambda: before.id in held_of(rig))
    write_transcript(SESS_A, 3 * HOUR)
    pushes = Pushes()
    c = DaemonClient(daemon_socket(), on_push=pushes).connect()
    try:
        c.bind(name="reviewer", scope="proj-a", adapter="claude-shim",
                   session_id=SESS_A, projects_root=str(projects_root()), turned=True)
        wait_until(lambda: any(f.get("op") == "replay_complete" for f in pushes.frames))
        (done,) = [f for f in pushes.frames if f.get("op") == "replay_complete"]
        assert pushes.delivered() == []
        assert done["cursor"] == "1" and int(done["cursor"]) < int(before.id)
        assert held_of(rig) == {before.id}
    finally:
        c.close()


def test_a_cold_row_survives_a_restart_and_a_shim_that_registers_at_once(rig, reboot):
    """The row is in the record, not a gate file: the restarted daemon loads it
    before the socket listens, and the cold shim's reconnect hands nothing."""
    s = shim(rig, SESS_A, age=2 * HOUR, autoreconnect=True,
             backoff=iter(lambda: 0.02, None))
    msg = post(rig, [REVIEWER_Q])
    assert wait_until(lambda: msg.id in held_of(rig))
    assert wait_until(lambda: record_rows(rig.record, REVIEWER_Q) == {msg.id})
    daemon = reboot(rig)
    assert held_of(rig) == {msg.id}, "loaded before the socket listened"
    wait_until(lambda: REVIEWER_Q in daemon.bindings and not s.offline)
    wait_until(lambda: not s.replaying)
    time.sleep(0.2)
    assert s.queue == [] and held_of(rig) == {msg.id}


def test_row_ids_are_skipped_by_the_rescan(rig, adapters):
    """Only a release point hands a row id; a rescan on a warm read skips it."""
    helper = bare_shim(adapters, sid=SESS_D, age=3 * HOUR)
    msg = post(rig, [HELPER_Q])
    assert wait_until(lambda: msg.id in held_of(rig, HELPER_Q))
    write_transcript(SESS_D, 5)
    for _ in range(3):
        rig.daemon.rescan()
    time.sleep(0.1)
    assert helper.ids() == [] and held_of(rig, HELPER_Q) == {msg.id}


@pytest.mark.parametrize("anchor", [SESS_D, ""], ids=["warm", "blank"])
def test_a_cold_bare_bindings_row_survives_its_unbind_and_a_restart_and_goes_at_the_next_bind(
        rig, adapters, reboot, anchor):
    """A row is never deleted at unbind nor by a restart. The next binding's
    register releases it (an unflagged row, on a passing read), `held: true`,
    whether the session now reads warm or has made no request."""
    helper = bare_shim(adapters, sid=SESS_D, age=3 * HOUR)
    msg = post(rig, [HELPER_Q])
    assert wait_until(lambda: msg.id in held_of(rig, HELPER_Q))
    helper.client.close()
    wait_until(lambda: HELPER_Q not in rig.daemon.bindings)
    assert held_of(rig, HELPER_Q) == {msg.id}
    write_transcript(SESS_D, 5)                       # warm, for the SESS_D round
    reboot(rig)
    assert held_of(rig, HELPER_Q) == {msg.id}
    again = bare_shim(adapters, sid=anchor)
    assert wait_until(lambda: again.ids() == [msg.id]), anchor
    assert again.delivered()[0]["held"] is True


def test_the_daemon_refuses_to_start_when_the_queue_load_raises(rig, monkeypatch):
    """A daemon without its rows would hand nothing at any release point and write rows
    over an empty memory: a queue read that raises stops the start."""
    rig.daemon.stop()

    def broken(*args, **kwargs):
        raise RuntimeError("the record's queue could not be read")

    monkeypatch.setattr(books_mod.Books, "rows", broken)
    daemon = Daemon(rig.record, clock=rig.clock, start_trim_thread=False)
    with pytest.raises(RuntimeError, match="queue could not be read"):
        daemon.start()
    assert daemon.host is None and not daemon_socket().exists()


def test_the_trim_keeps_a_cold_bare_bindings_row_and_takes_the_message_once_handled(
        rig, adapters):
    """A row keeps its message past retention; once the adapter names it handled
    the row goes, and the trim takes the message like any other."""
    if rig.backend != "local":
        pytest.skip("only the local record trims")
    rig.record.retain_days = 90
    helper = bare_shim(adapters, sid=SESS_D, age=3 * HOUR)
    msg = post(rig, [HELPER_Q])
    assert wait_until(lambda: record_rows(rig.record, HELPER_Q) == {msg.id})
    rig.age_message(msg.id, time.strftime("%Y-%m-%dT%H:%M:%SZ",
                                          time.gmtime(rig.clock() - 200 * 86400)))
    rig.daemon.trim_record()
    assert rig.record.get_message(msg.id) is not None
    write_transcript(SESS_D, 5)
    raw_turn(helper, HELPER_Q)
    assert wait_until(lambda: helper.ids() == [msg.id])
    raw_turn(helper, HELPER_Q, handled=[msg.id])
    assert wait_until(lambda: record_rows(rig.record, HELPER_Q) == set())
    rig.daemon.trim_record()
    assert rig.record.get_message(msg.id) is None


def test_a_cursor_past_a_cold_held_id_leaves_its_row(rig):
    """A row is never deleted by comparing its id with the cursor; a rescan keeps
    it, in memory and in the record."""
    shim(rig, SESS_A, age=2 * HOUR)
    msg = post(rig, [REVIEWER_Q])
    wait_until(lambda: msg.id in held_of(rig))
    put_cursor(REVIEWER_Q, msg.id)
    rig.daemon.rescan()
    assert held_of(rig) == {msg.id}
    assert wait_until(lambda: record_rows(rig.record, REVIEWER_Q) == {msg.id})


def test_a_delivered_message_re_read_after_the_recipient_went_cold_writes_no_row(
        rig, adapters):
    """A rescan re-reading ordinary mail a binding was
    already handed is no delivery: no row."""
    helper = bare_shim(adapters, sid=SESS_D, age=60)
    msg = post(rig, [HELPER_Q])
    wait_until(lambda: helper.ids() == [msg.id])
    write_transcript(SESS_D, 3 * HOUR)                  # it went cold since
    rig.daemon.rescan()
    time.sleep(0.1)
    assert held_of(rig, HELPER_Q) == set()
    assert store_rows(HELPER_Q) == [(msg.id, HELPER_Q, "handed")], "its row stays handed"
    assert helper.ids() == [msg.id]


@pytest.mark.parametrize("who", ["shim", "bare"])
def test_a_gate_that_raises_reads_unknown_and_the_sends_cold_at_decides(
        rig, adapters, monkeypatch, who):
    """A read that raises is `unknown`; the message is posted and never dropped.
    The send's cold-at decides it: `-` or a time still ahead of the daemon's
    clock delivers; a time reached, or no `[cold-at:…]` token at all, makes a
    row and no delivery."""
    def broken(*a, **kw):
        raise RuntimeError("the clock fell over")

    monkeypatch.setattr(cache, "clock_state", broken)
    if who == "shim":
        s = shim(rig, SESS_A, age=60)
        q, got = REVIEWER_Q, (lambda: queued_ids(s))
    else:
        helper = bare_shim(adapters, sid=SESS_D, age=60)
        q, got = HELPER_Q, helper.ids
    now = int(rig.clock())
    none = post(rig, [q], "no token")
    reached = post(rig, [q], "reached", cold_at=(now,))
    ahead = post(rig, [q], "ahead", cold_at=(now + HOUR,))
    dash = post(rig, [q], "dash", cold_at=(machine_line.COLD_AT_LIVE,))
    assert wait_until(lambda: held_of(rig, q) == {none.id, reached.id})
    assert wait_until(lambda: len(got()) == 2)
    time.sleep(0.1)
    assert got() == [ahead.id, dash.id]
    assert held_of(rig, q) == {none.id, reached.id}


def test_the_trim_keeps_cold_held_ids(rig):
    if rig.backend != "local":
        pytest.skip("only the local record trims")
    rig.record.retain_days = 90
    shim(rig, SESS_A, age=2 * HOUR)
    msg = post(rig, [REVIEWER_Q])
    # The trim keeps queued ids only: the row must be in before it runs.
    assert wait_until(lambda: msg.id in held_of(rig))
    rig.age_message(msg.id, time.strftime("%Y-%m-%dT%H:%M:%SZ",
                                          time.gmtime(rig.clock() - 200 * 86400)))
    rig.daemon.trim_record()
    assert rig.record.get_message(msg.id) is not None


def test_comms_explain_names_a_cold_shims_and_a_cold_bare_bindings_mail_waiting(rig, adapters):
    """One queue, one case: cold-held mail is `waiting`, on every adapter."""
    shim(rig, SESS_A, age=2 * HOUR)
    held = post(rig, [REVIEWER_Q])
    bare_shim(adapters, sid=SESS_D, age=3 * HOUR)
    other = post(rig, [HELPER_Q])
    wait_until(lambda: held.id in held_of(rig) and other.id in held_of(rig, HELPER_Q))
    for name, q, mid in ((REVIEWER_Q, REVIEWER_Q, held.id), (HELPER_Q, HELPER_Q, other.id)):
        code, out = rig.cli(["explain", name, mid], **PLANNER)
        assert code == 0 and out.splitlines()[0].startswith(f"{q}   {books_mod.WAITING}"), out
        assert ("This message waits in the name's rows for its next release point"
                in out.replace("\n  ", " "))


def test_comms_agents_counts_cold_held_mail(rig):
    """`agents` answers `waiting: {q: {count, oldest}}` from the queue, and `pending`
    always empty. How the roster renders `waiting` is tested with the roster."""
    shim(rig, SESS_A, age=2 * HOUR)
    post(rig, [REVIEWER_Q], "one")
    post(rig, [REVIEWER_Q], "two")
    wait_until(lambda: len(held_of(rig)) == 2)
    c = DaemonClient(daemon_socket()).connect()
    try:
        view = c.call("agents")
    finally:
        c.close()
    assert view["waiting"][REVIEWER_Q]["count"] == 2
    assert view["pending"] == {} and "held" not in view
    code, out = rig.cli(["agents", "--seats"], **PLANNER)
    assert f"  {'reviewer@proj-a':<24} 2 message(s), oldest waiting " in out


# ================================================================ (e) the race

def test_checked_warm_and_cold_at_delivery_is_held(rig, monkeypatch):
    """The verb reads warm; the clock crosses the hour before the daemon routes the
    post. The daemon's gate holds it, after the sender was told `sent`."""
    s = shim(rig, SESS_A, age=60)
    real = DaemonClient.send

    def late(*a, **kw):
        write_transcript(SESS_A, HOUR + 5)          # the hour passes in between
        return real(*a, **kw)

    monkeypatch.setattr(DaemonClient, "send", late)
    code, out = send(rig, REVIEWER_Q, "just in time?")
    assert code == 0 and out.startswith("sent ")
    mid = out.split()[1]
    wait_until(lambda: mid in held_of(rig))
    time.sleep(0.1)
    assert s.queue == []


# =========================================== (f) a turn's read, a shared session id

def test_a_turn_on_a_cold_recipient_releases_nothing(rig):
    """A `turn` releases on a passing read only: a forged turn end over a cold
    transcript releases nothing; once a genuine turn wrote its fresh line, it does.
    (The frames are sent raw: the Claude shim's own `handled` is tested with the shim.)"""
    s = shim(rig, SESS_A, age=2 * HOUR)
    held = post(rig, [REVIEWER_Q], "later", next_turn=True)
    wait_until(lambda: held.id in held_of(rig))
    send_turn(s)                                          # a forged Stop: still cold
    time.sleep(0.2)
    assert s.queue == [] and held_of(rig) == {held.id}
    write_transcript(SESS_A, 3)                           # a genuine Stop's fresh line
    send_turn(s)
    assert queued_ids(wait_for_queue(s, 1)) == [held.id]


def test_a_fresh_read_passes_at_a_turn(rig):
    """A release point's read
    passes on `warm`, `fresh` and `no-cache` alike (`cache.PASSING`), so a `turn` over a
    transcript with no request yet releases the row."""
    s = shim(rig, SESS_A, age=None)            # a transcript with no request yet
    held = post(rig, [REVIEWER_Q], "later", next_turn=True)
    wait_until(lambda: held.id in held_of(rig))
    assert rig.daemon._read(rig.daemon.bindings[REVIEWER_Q]).kind == "fresh"
    send_turn(s)
    assert queued_ids(wait_for_queue(s, 1)) == [held.id]


def test_a_second_binding_reporting_a_held_session_id_is_refused(rig, caplog):
    first = shim(rig, SESS_A, age=60)
    with caplog.at_level("WARNING", logger="comms.daemon"):
        other = rig.shim(name="main", scope="proj-a", session_id=SESS_A)
    assert rig.daemon.bindings[REVIEWER_Q].session_id == SESS_A, "the first keeps it"
    assert rig.daemon.bindings["main@proj-a"].session_id is None
    assert "held by the live binding reviewer@proj-a" in caplog.text
    other.note_session(SESS_A)                           # and on an activity too
    other.notify_activity(None)
    time.sleep(0.1)
    assert rig.daemon.bindings["main@proj-a"].session_id is None
    code, out = send(rig, "main@proj-a")
    assert code == moxi_exit.TEMPFAIL and posted(rig) == [], "no id: unknown, and refused"
    assert out.splitlines()[0] == ("Nothing was sent: comms could not read main@proj-a's "
                                   "cache (no session id reported yet).")
    assert first.identity == REVIEWER_Q


# ===================================================== (g) never_held, retired

def _policy_table(body):
    from moxi_comms import config
    path = config.config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("[policy]\n" + body)


def test_comms_doctor_prints_no_never_held_line(rig):
    """No doctor row for the `[policy]` table. A retired
    key, such as `never_held`, now fails the load (`test_cold_sends.py`)."""
    _policy_table('cache_callers = ["x@y"]\n')
    code, out = rig.cli(["doctor"])
    assert not [x for x in out.splitlines() if x.startswith("policy")]


# =========================================================== (h) moxi comms cache

def test_comms_cache_reads_its_kind_from_the_daemon(rig, monkeypatch):
    shim(rig, SESS_A, age=60)                 # the transcript is warm ...
    real = rig.daemon._session_query

    def says_cold(frame):
        return {**real(frame), "cache_kind": "cold", "age_s": 3 * HOUR}

    monkeypatch.setattr(rig.daemon, "_session_query", says_cold)   # ... the daemon's not
    code, out = rig.cli(["cache", "reviewer@proj-a"], env={"MOXI_COMMS_OPERATOR": "900001"})
    assert code == 0 and out.startswith("reviewer@proj-a: cache expired 2 hours ago."), out


def test_comms_cache_reads_a_raw_id_in_process(rig):
    write_transcript(SESS_B, 120)
    code, out = rig.cli(["cache", SESS_B, SESS_C], env={"MOXI_COMMS_OPERATOR": "900001"})
    lines = out.splitlines()
    assert code == 0 and lines[0].startswith(f"{SESS_B}: cache warm, last turn 2 minutes")
    assert lines[1].startswith(f"{SESS_C}: cache state not known (no transcript for "
                               f"session {SESS_C}")


# ====================================================== (i) the wrong root holds

def _old_shim_register(session_id, **extra):
    """A register as an older shim sends it: a session id, no root."""
    pushes = Pushes()
    c = DaemonClient(daemon_socket(), on_push=pushes).connect()
    c.bind(name="reviewer", scope="proj-a", adapter="claude-shim",
               session_id=session_id, **extra)
    pushes.client = c
    return pushes


@pytest.mark.parametrize("daemon_root", ["empty", "missing"])
def test_an_older_shims_binding_under_a_wrong_daemon_root_is_held(rig, monkeypatch,
                                                                  reboot, tmp_path,
                                                                  daemon_root):
    elsewhere = tmp_path / "elsewhere"
    write_transcript(SESS_A, 3 * HOUR, root=elsewhere)
    cfg = tmp_path / "daemon-claude"              # the daemon's own CLAUDE_CONFIG_DIR
    if daemon_root == "empty":
        (cfg / "projects").mkdir(parents=True)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(cfg))
    for _ in range(2):
        old = _old_shim_register(SESS_A)
        msg = post(rig, [REVIEWER_Q])
        wait_until(lambda: msg.id in held_of(rig))
        time.sleep(0.1)
        assert old.ids() == []
        old.client.close()
        wait_until(lambda: REVIEWER_Q not in rig.daemon.bindings)
        reboot(rig)                                       # and again after a restart


def test_a_shim_whose_reported_root_lacks_its_transcript_is_held_after_a_prompt(
        rig, tmp_path):
    write_transcript(SESS_A, 3 * HOUR, root=tmp_path / "real")   # where it really is
    s = rig.shim(**REVIEWER, session_id=SESS_A)                  # reports the rig root
    assert rig.daemon._read(rig.daemon.bindings[REVIEWER_Q]).kind == "fresh"
    shim_drive.turn_started(s)
    # The prompt alone reaches the daemon: no Stop, no idle tick, no other frame.
    wait_until(lambda: rig.daemon.bindings[REVIEWER_Q].turned)
    msg = post(rig, [REVIEWER_Q])
    wait_until(lambda: msg.id in held_of(rig))
    assert s.queue == []


def test_a_prompt_alone_tells_the_daemon_and_releases_nothing(rig, monkeypatch):
    """A turn's start sends an `activity` with no `kind`, so the daemon's
    `turned` is set at the prompt and held next-turn mail stays held until the turn
    ends."""
    s = shim(rig, SESS_B)                     # never prompted: fresh
    held = post(rig, [REVIEWER_Q], "after your turn", next_turn=True)
    wait_until(lambda: held.id in held_of(rig))
    frames = []
    real_notify = s._client.notify
    monkeypatch.setattr(s._client, "notify",
                        lambda op, params=None: frames.append((op, params or {}))
                        or real_notify(op, params))
    shim_drive.turn_started(s)
    wait_until(lambda: rig.daemon.bindings[REVIEWER_Q].turned)
    assert rig.daemon._read(rig.daemon.bindings[REVIEWER_Q]).kind == "unknown"
    (activity,) = [kw for op, kw in frames if op == "activity"]
    assert "kind" not in activity and activity["turned"] is True
    time.sleep(0.1)
    assert held.id in held_of(rig) and s.queue == []


def test_a_never_prompted_shim_is_delivered_and_again_after_a_restart(rig, reboot):
    s = shim(rig, SESS_B, autoreconnect=True, backoff=iter(lambda: 0.02, None))
    first = post(rig, [REVIEWER_Q], "first task")
    wait_for_queue(s, 1)
    daemon = reboot(rig)
    # The new bind's catch-up hands `first` again; `second` is posted once it has, or it
    # can be handed live ahead of the catch-up.
    wait_until(lambda: REVIEWER_Q in daemon.bindings and not s.offline
               and not s.replaying)
    second = post(rig, [REVIEWER_Q], "second")
    assert queued_ids(wait_for_queue(s, 2)) == [first.id, second.id]


# ===================================================== (j) the shim's evidence

def test_projects_root_comes_from_the_shims_own_env(monkeypatch, tmp_path):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "cfg"))
    s = ClaudeShim(name="x", scope="y", session_id=SESS_A)
    assert s.projects_root == str(tmp_path / "cfg" / "projects")
    monkeypatch.delenv("CLAUDE_CONFIG_DIR")
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    if core_paths._WINDOWS:
        monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    assert Path(cache.projects_root(os.environ)) == tmp_path / "home" / ".claude" / "projects"


def test_with_cache_absent_the_shim_states_no_root(monkeypatch, tmp_path):
    # Nothing would read it: with no cache module every agent reads `no-cache`.
    cache_absent(monkeypatch)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "cfg"))
    assert ClaudeShim(name="x", scope="y", session_id=SESS_A).projects_root is None


def test_turned_is_false_at_spawn_and_set_by_a_prompt_and_a_turn_end(rig):
    s = shim(rig, SESS_A, age=60)
    assert s.turned is False and rig.daemon.bindings[REVIEWER_Q].turned is False
    for op in (shim_drive.PROMPT, shim_drive.TURN_BOUNDARY, shim_drive.TURN_FAILED):
        with s._lock:
            s.turned = False
        shim_drive.drive(s, op)
        assert s.turned is True, op


def test_the_idle_tick_sets_no_turned_before_any_prompt(rig):
    """The idle tick injecting mail into a never-prompted session is
    not a turn. Its notify carries no `kind`, so the daemon reads no `turned` from it."""
    s = shim(rig, SESS_B)                                   # never prompted, no file
    msg = post(rig, [REVIEWER_Q], "first task")
    wait_for_queue(s, 1)
    deadline = time.monotonic() + PROC_WAIT_S
    while not s.injected and time.monotonic() < deadline:
        shim_drive.idle(s)
        time.sleep(0.05)
    assert s.injected and msg.id in s.injected[0]
    time.sleep(0.1)
    assert s.turned is False and rig.daemon.bindings[REVIEWER_Q].turned is False
    second = post(rig, [REVIEWER_Q], "second, before the injected turn writes anything")
    assert second.id in queued_ids(wait_for_queue(s, 1)), "still fresh, so delivered"


def test_a_clear_naming_a_new_id_lowers_turned(rig):
    s = shim(rig, SESS_A, age=60)
    s.note_turned()
    shim_drive.ready(s, "clear", SESS_B)
    assert (s.session_id, s.turned) == (SESS_B, False)
    wait_until(lambda: rig.daemon.bindings[REVIEWER_Q].session_id == SESS_B)
    assert rig.daemon.bindings[REVIEWER_Q].turned is False


@pytest.mark.parametrize("source", ["fork", "resume", "startup", None])
def test_a_new_id_that_is_not_a_clear_keeps_turned_raised(rig, source):
    """A new id minted by a fork (or `/branch`) carries its parent's
    context, so it must never read `fresh` before its first prompt. Only a `/clear`
    starts empty; any other new id sets `turned`."""
    s = shim(rig, SESS_A, age=60)
    s.note_session(SESS_C, source)
    assert s.turned is True
    s.notify_activity("ready")
    wait_until(lambda: rig.daemon.bindings[REVIEWER_Q].session_id == SESS_C)
    assert rig.daemon.bindings[REVIEWER_Q].turned is True
    msg = post(rig, [REVIEWER_Q])                      # no transcript for SESS_C yet
    wait_until(lambda: msg.id in held_of(rig))


def test_both_fields_ride_register_and_every_activity(rig):
    s = shim(rig, SESS_A, age=60)
    b = rig.daemon.bindings[REVIEWER_Q]
    assert b.projects_root == str(projects_root()) and b.turned is False
    with s._lock:
        s.projects_root, s.turned = "/tmp/elsewhere", True
    s.notify_activity("ready")
    wait_until(lambda: b.projects_root == "/tmp/elsewhere" and b.turned)


def test_the_daemon_takes_them_only_from_the_bindings_own_connection(rig):
    shim(rig, SESS_A, age=60)
    with raw_connection() as conn:
        conn.notify("turn_ended", {"identity": REVIEWER_Q, "session_id": SESS_A,
                                   "projects_root": "/tmp/forged", "turned": True,
                                   "seq": 1})
        settle(conn)
    b = rig.daemon.bindings[REVIEWER_Q]
    assert b.projects_root == str(projects_root()) and b.turned is False


def test_a_kind_turn_sets_turned_whatever_the_frame_says(rig):
    s = shim(rig, SESS_A, age=60)
    s._client.notify("turn_ended", {"identity": REVIEWER_Q, "session_id": SESS_A, "turned": False})
    wait_until(lambda: rig.daemon.bindings[REVIEWER_Q].turned)


def test_a_frame_with_neither_field_leaves_projects_root_unset(rig):
    old = _old_shim_register(SESS_A)
    wait_until(lambda: REVIEWER_Q in rig.daemon.bindings)
    assert rig.daemon.bindings[REVIEWER_Q].projects_root is None
    old.client.notify("activity", {"identity": REVIEWER_Q, "session_id": SESS_A})
    time.sleep(0.1)
    assert rig.daemon.bindings[REVIEWER_Q].projects_root is None
    old.client.close()


# =================================================== (k) `turned` across a respawn

def test_the_daemon_never_lowers_turned_for_a_session_it_has_seen_turn(rig):
    """A shim respawned in a session that has had turns starts
    `turned` false. The daemon keeps it raised for that id, so a transcript its root
    does not hold reads `unknown` (held), not `fresh`."""
    first = shim(rig, SESS_A)                         # never prompted, no file yet
    first.note_turned()
    first.notify_activity("turn")
    wait_until(lambda: rig.daemon.bindings[REVIEWER_Q].turned)
    first.stop()
    wait_until(lambda: REVIEWER_Q not in rig.daemon.bindings)
    respawned = shim(rig, SESS_A)                     # an MCP reconnect: turned false
    assert respawned.turned is False
    assert rig.daemon.bindings[REVIEWER_Q].turned is True
    msg = post(rig, [REVIEWER_Q])
    wait_until(lambda: msg.id in held_of(rig))
    assert respawned.queue == []
