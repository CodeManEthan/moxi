"""`moxi comms send --check` and `moxi comms reply --check`.

`--check` runs `send`'s own code to the point of posting and stops there: the ordered
checks (`cli._send_checks`, with `_reply_checks` inside it), the composed bodies
(`_bodies`) and the posting credential. A check that passes prints `would send <N>
message(s) to <names>` and the `held:` lines the post would print, exit 0, and posts,
nudges and records nothing. A check that fails prints `send`'s own refusal with `send`'s
own exit code.

The refusal table below is checked against the source: every refusal `return` in
`_send_checks`, `_reply_checks` and `_bodies` must be claimed by a row, and every row must
reach the site it claims, traced, under `--check` and under the plain send alike. A
refusal added to any of them later fails `test_every_refusal_site_has_a_row` until it has
a row.

Every rig test runs on the mock and on the local backend (`BOTH_BACKENDS`).
"""

from __future__ import annotations

import ast
import contextlib
import hashlib
import inspect
import os
import stat
import sys
import textwrap
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from conftest import send_turn, wait_for_queue, wait_until, write_config, write_transcript
from moxi_dev.testing import PROC_WAIT_S

from moxi_comms import chat_address as address
from moxi_comms import cache, claimhold, cli, name_holders, provision, reserved, secrets, sending
from moxi_comms.client import DaemonClient, DaemonOffline
from moxi_comms.daemon import Daemon, Refusal
from moxi_comms.record import RecordError
from moxi_comms.store import open as store_open

# The cold-cache fixtures (the autouse tmp-path guard among them), so a held send can be
# shown.
from test_cold_every_sender import adapters, only_tmp_paths  # noqa: F401

PLANNER = dict(name="planner")
REVIEWER = dict(name="reviewer")
P, R = "planner", "reviewer"
HOUR = 3600


# --------------------------------------------------------------------------- the sites

def _own_returns(func_node):
    """Every `return` in a function, not counting the functions nested in it."""
    found = []

    def walk(node):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
                continue
            if isinstance(child, ast.Return):
                found.append(child)
            walk(child)

    walk(func_node)
    return sorted(found, key=lambda r: r.lineno)


def _is_checks_refusal(node) -> bool:
    """`return <code>, None` in `_send_checks`."""
    v = node.value
    return (isinstance(v, ast.Tuple) and len(v.elts) == 2
            and isinstance(v.elts[1], ast.Constant) and v.elts[1].value is None)


def _is_reply_refusal(node) -> bool:
    """`return <code>` in `_reply_checks` (its pass returns a 4-tuple)."""
    return node.value is not None and not isinstance(node.value, ast.Tuple)


def _is_bodies_refusal(node) -> bool:
    """`return None` in `_bodies`."""
    return isinstance(node.value, ast.Constant) and node.value.value is None


def _is_claim_refusal(node) -> bool:
    """A `Refused` return in `claimhold.token_refusal`, which `_claim_token` says, not
    its None."""
    return (isinstance(node.value, ast.Call) and isinstance(node.value.func, ast.Name)
            and node.value.func.id == "Refused")


#: The functions whose refusals the table must cover: name -> (the function, which of its
#: returns are refusals in the source, which return values are refusals when traced).
GUARDED = {
    "token_refusal": (claimhold.token_refusal, _is_claim_refusal,
                      lambda v: v is not None),
    "_send_checks": (cli._send_checks, _is_checks_refusal,
                     lambda v: isinstance(v, tuple) and len(v) == 2 and v[1] is None
                     and v[0] is not None),
    "_reply_checks": (cli._reply_checks, _is_reply_refusal, lambda v: isinstance(v, int)),
    "_bodies": (cli._bodies, _is_bodies_refusal, lambda v: v is None),
}


def refusal_sites() -> dict:
    """{(function, line): the source from the return before it to this one}, for every
    refusal `return` in the guarded functions."""
    sites = {}
    for name, (fn, is_refusal, _traced) in GUARDED.items():
        lines, start = inspect.getsourcelines(fn)
        tree = ast.parse(textwrap.dedent("".join(lines)))
        returns = _own_returns(tree.body[0])
        prev = 0
        for node in returns:
            end = node.end_lineno
            if is_refusal(node):
                segment = "".join(lines[prev:end])
                sites[(name, start + node.lineno - 1)] = segment
            prev = end
    return sites


class Tracer:
    """Which guarded refusal `return`s ran, as (function, line).

    The line is the last `return` statement the frame ran before it returned a refusal:
    a `return` inside `try` runs its `finally` after, so the frame's own line at the
    return event can be the `finally`'s."""

    def __init__(self):
        self.codes = {fn.__code__: (name, traced)
                      for name, (fn, _src, traced) in GUARDED.items()}
        lines = {}
        for name, (fn, _src, _traced) in GUARDED.items():
            src, start = inspect.getsourcelines(fn)
            tree = ast.parse(textwrap.dedent("".join(src)))
            lines[name] = {start + r.lineno - 1 for r in _own_returns(tree.body[0])}
        self.returns = lines
        self.last: dict = {}
        self.hits: set = set()

    def __enter__(self):
        self._old = sys.gettrace()
        sys.settrace(self._global)
        return self.hits

    def __exit__(self, *exc):
        sys.settrace(self._old)

    def _global(self, frame, event, arg):
        if event == "call" and frame.f_code in self.codes:
            return self._local
        return None

    def _local(self, frame, event, arg):
        name, traced = self.codes[frame.f_code]
        if event == "line" and frame.f_lineno in self.returns[name]:
            self.last[id(frame)] = frame.f_lineno
        elif event == "return":
            line = self.last.pop(id(frame), None)
            if traced(arg):
                self.hits.add((name, line))
        return self._local


def site_of(func: str, anchor: str) -> tuple:
    """The one refusal site of `func` whose source holds `anchor`."""
    matches = [key for key, seg in refusal_sites().items()
               if key[0] == func and anchor in seg]
    assert len(matches) == 1, (func, anchor, matches)
    return matches[0]


# --------------------------------------------------------------------------- the state

def _home_files() -> dict:
    """path -> sha256 of every regular file under the test's homes."""
    out = {}
    for var in ("MOXI_COMMS_HOME", "MOXI_COMMS_HOME"):
        root = os.environ.get(var)
        if not root or not Path(root).exists():
            continue
        for path in Path(root).rglob("*"):
            try:
                st = path.lstat()
            except FileNotFoundError:
                continue
            if not stat.S_ISREG(st.st_mode) or path.name.endswith("-shm"):
                continue
            out[str(path)] = hashlib.sha256(path.read_bytes()).hexdigest()
    return out


def snapshot(rig) -> dict:
    """Everything a send writes or moves: the record, every room; the daemon's queued
    and delivered ids; each shim's queue; every file under the homes.

    A thread's first connection to the store holds `migrate.lock`, its pid written in
    the file, while it opens; the daemon's and the record's threads open theirs when
    they first need one, at any time. So the files are read under the gate every open
    takes first, between opens."""
    rooms = {name: [(m.id, m.content) for m in rig.record.history(cid)]
             for name, cid in rig.prov.rooms.items()}
    with rig.daemon._lock:
        daemon = dict(queue={k: sorted(v) for k, v in rig.daemon.queue.items() if v},
            delivered={q: sorted(b.delivered) for q, b in rig.daemon.bindings.items()})
    queues = [list(s.queue) for s in rig.shims]
    with store_open._gate:
        files = _home_files()
    return dict(rooms=rooms, daemon=daemon, queues=queues, files=files)


@pytest.fixture
def doors(monkeypatch):
    """Every post through the daemon's `send` (an agent's and the operator's alike), and
    every method handed to `notify`. `nudges` stays empty: no lane nudges any more."""
    seen = dict(posts=[], notify=[], nudges=[])
    real_send, real_notify = DaemonClient.send, DaemonClient.notify

    def send(self, as_, token, content, **kw):
        seen["posts"].append(content)
        return real_send(self, as_, token, content, **kw)

    def notify(self, method, params=None):
        seen["notify"].append(method)
        return real_notify(self, method, params)

    monkeypatch.setattr(DaemonClient, "send", send)
    monkeypatch.setattr(DaemonClient, "notify", notify)
    return seen


def with_check(argv: list) -> list:
    """`send --check ...`: the flag right after the verb, where a send-only console puts it."""
    assert argv[0] == "send"
    return ["send", "--check", *argv[1:]]


#: The ids whose routing pass the daemon has ended, its push to each recipient and its
#: own bookkeeping after it included; `routed_passes` fills it for each test.
_ROUTE_ENDED: set = set()


@pytest.fixture(autouse=True)
def routed_passes(monkeypatch):
    """Count each routing pass the daemon ends. Whatever wraps `_route` later (a test
    that slows the pump) runs inside the count, so a pass is counted only once it is
    over."""
    real = Daemon._route

    def route(self, msg, **kwargs):
        try:
            return real(self, msg, **kwargs)
        finally:
            _ROUTE_ENDED.add(str(msg.id))

    _ROUTE_ENDED.clear()
    monkeypatch.setattr(Daemon, "_route", route)
    yield _ROUTE_ENDED
    _ROUTE_ENDED.clear()


def _all_routed(rig) -> bool:
    """The daemon has ended its routing pass of the record's newest #names message."""
    newest = rig.record.history(rig.names_channel, limit=1)
    return not newest or str(newest[-1].id) in _ROUTE_ENDED


def _all_landed(rig) -> bool:
    """Every id the daemon has handed a shim's binding is held by that shim: the shim
    holds an id and queues its payload under one lock, so held is queued."""
    with rig.daemon._lock:
        handed = {q: set(b.delivered) for q, b in rig.daemon.bindings.items()}
    for shim in rig.shims:
        with shim._lock:
            if handed.get(shim.own_qualified(), set()) - shim.held_ids:
                return False
    return True


def settle(rig):
    """Wait until every message in the record has been routed and every delivery has
    landed: the daemon has ended its pass of the newest #names message, then each
    shim holds what the daemon handed its binding. A quiet spell is no proof: a pass
    that stalls before it hands anything over changes nothing anyone can see."""
    deadline = time.monotonic() + PROC_WAIT_S
    while time.monotonic() < deadline:
        if _all_routed(rig) and _all_landed(rig):
            return
        time.sleep(0.01)
    raise AssertionError(f"deliveries did not land within {PROC_WAIT_S:.0f} s")


def sent_ids(out: str) -> list:
    return [ln.split()[1] for ln in out.splitlines() if ln.startswith("sent ")]


def ok(rig, who, argv) -> str:
    """Run a send that must post; return its first message id."""
    code, out = rig.cli(argv, **who)
    assert code == 0, out
    return sent_ids(out)[0]


# --------------------------------------------------------------------------- the table

@dataclass
class Case:
    argv: list
    who: dict
    code: int
    clock: object = None         # the verb's clock, where its words read the time


@dataclass
class Row:
    """One refusal: how to reach it, the exit code send gives, and the guarded sites it
    runs through (function, a string in the site's source)."""

    id: str
    setup: object
    code: int
    sites: tuple = ()
    extra: dict = field(default_factory=dict)


def pair(rig):
    return rig.shim(**PLANNER), rig.shim(**REVIEWER)


# ---- 1. the flag checks

def s_reply_to_digits(rig, mp):
    pair(rig)
    return Case(["send", "reviewer", "x", "--reply-to", "abc"], PLANNER, 2)


def s_audience_shape(rig, mp):
    pair(rig)
    return Case(["send", "reviewer", "x", "--posture", "none", "--audience", "a b"],
                PLANNER, 2)


def s_posture_required(rig, mp):
    pair(rig)
    return Case(["send", "reviewer", "x"], PLANNER, 2)


def s_new_with_reply_to(rig, mp):
    pair(rig)
    return Case(["send", "reviewer", "x", "--new", "--reply-to", "123"], PLANNER, 2)


def s_cap_both(rig, mp):
    pair(rig)
    return Case(["send", "reviewer", "x", "--posture", "open", "--cap", "3", "--no-cap"],
                PLANNER, 2)


def s_cap_shape(rig, mp):
    pair(rig)
    return Case(["send", "reviewer", "x", "--posture", "open", "--cap", "0"], PLANNER, 2)


def s_interrupt_with_held(rig, mp):
    pair(rig)
    return Case(["send", "reviewer", "x", "--posture", "none", "--interrupt", "--held"],
                PLANNER, 2)


def s_expires_shape(rig, mp):
    pair(rig)
    return Case(["send", "reviewer", "x", "--posture", "none", "--expires", "5y"],
                PLANNER, 2)


def s_block(rig, mp):
    pair(rig)
    write_config(None, "block = true\n")

    return Case(["send", "reviewer", "x", "--posture", "none"], PLANNER, 3)


# ---- 2. the daemon block

def s_daemon_offline(rig, mp):
    pair(rig)

    def offline(self):
        raise DaemonOffline("comms daemon is not running")

    mp.setattr(cli.Context, "daemon", offline)
    return Case(["send", "reviewer", "x", "--posture", "none"], PLANNER, 75)


def s_verb_protocol(rig, mp):
    """A daemon sharing no comms wire version with the verb fails, exit 1: trying again
    won't change it."""
    pair(rig)
    mp.setattr("moxi_comms.wire.VERSIONS", (2, 2))
    return Case(["send", "reviewer", "x", "--posture", "none"], PLANNER, 1)


def s_resolve_refused(rig, mp):
    pair(rig)
    return Case(["send", "agent-99", "x", "--posture", "none"], PLANNER, 3)


def s_send_only(rig, mp):
    pair(rig)
    reserved.reconcile(declared={"launcher": ["console"]}, chain=secrets.from_config())
    return Case(["send", "console", "x", "--posture", "none"], PLANNER, 3)


def s_standing(rig, mp):
    pair(rig)
    return Case(["send", "reviewer", "x", "--posture", "none", "--standing"], PLANNER, 3)


def s_never_bound(rig, mp):
    """The daemon says the binding history has never seen the name bound (`ever_bound` false;
    the daemon's half is tested with the names), and no `--new-name`."""
    pair(rig)
    real = rig.daemon._resolve_query

    def resolve(frame):
        answer = real(frame)
        answer["ever_bound"] = answer["bound"]
        return answer

    mp.setattr(rig.daemon, "_resolve_query", resolve)
    return Case(["send", "newbie", "x", "--posture", "none"], PLANNER, 3)


def s_bound_elsewhere(rig, mp):
    """The rig's stand-in register meets another connection's binding."""
    planner, _reviewer = pair(rig)
    planner.claims.state = cli.claimfile.WAITING
    planner.claims.token = None
    return Case(["send", "reviewer", "x", "--posture", "none"], PLANNER, 3)


def s_claim_offline(rig, mp):
    planner, _reviewer = pair(rig)
    planner.claims.went_offline()
    return Case(["send", "reviewer", "x", "--posture", "none"], PLANNER, 75)


def _changed_claim(**changes):
    code = changes.pop("_code")

    def setup(rig, mp):
        planner, _reviewer = pair(rig)
        real = planner.claims.claim_answer

        def changed():
            answer = real()
            for key, value in changes.items():
                if value is _DROP:
                    answer.pop(key, None)
                else:
                    answer[key] = value
            return answer

        mp.setattr(planner.claims, "claim_answer", changed)
        return Case(["send", "reviewer", "x", "--posture", "none"], PLANNER,
                    code)
    return setup


_DROP = object()


# ---- 3. the single-reply refusal

def s_single_reply(rig, mp):
    pair(rig)
    ok(rig, PLANNER, ["send", "reviewer", "which branch?", "--posture", "once"])
    return Case(["send", "planner", "on main", "--posture", "none"], REVIEWER, 2,
                clock=rig.clock)


# ---- 4. the reply checks

def s_cap_no_thread_new(rig, mp):
    pair(rig)
    return Case(["send", "reviewer", "x", "--posture", "once", "--cap", "3"], PLANNER, 2)


def _unreadable(exc):
    def setup(rig, mp):
        pair(rig)
        ask = ok(rig, PLANNER, ["send", "reviewer", "q?", "--posture", "once"])

        def broken(message_id):
            raise exc

        mp.setattr(rig.record, "get_message", broken)
        return Case(["send", "planner", "a", "--reply-to", ask], REVIEWER, 0)
    return setup


def s_no_reply(rig, mp):
    pair(rig)
    note = ok(rig, PLANNER, ["send", "reviewer", "fyi", "--posture", "none"])
    return Case(["send", "planner", "thanks", "--reply-to", note], REVIEWER, 3)


def s_once_not_open(rig, mp):
    pair(rig)
    ask = ok(rig, PLANNER, ["send", "reviewer", "q?", "--posture", "once"])
    return Case(["send", "planner", "a", "--reply-to", ask, "--posture", "open"],
                REVIEWER, 3)


def s_closed_by_cap(rig, mp):
    pair(rig)
    root = ok(rig, PLANNER, ["send", "reviewer", "shall we?", "--posture", "open",
                             "--cap", "1"])
    last = ok(rig, REVIEWER, ["reply", root, "yes"])
    return Case(["send", "reviewer", "more", "--reply-to", last], PLANNER, 3)


def s_closed_by_none(rig, mp):
    pair(rig)
    root = ok(rig, PLANNER, ["send", "reviewer", "shall we?", "--posture", "open"])
    ok(rig, REVIEWER, ["reply", root, "done here", "--posture", "none"])
    return Case(["send", "reviewer", "more", "--reply-to", root], PLANNER, 3)


def s_cap_no_thread_reply(rig, mp):
    pair(rig)
    ask = ok(rig, PLANNER, ["send", "reviewer", "q?", "--posture", "once"])
    return Case(["send", "planner", "a", "--reply-to", ask, "--cap", "2"], REVIEWER, 2)


def s_cap_closed(rig, mp):
    """A verified once ask by someone else stays answerable in a closed thread; a cap on
    that answer is refused."""
    pair(rig)
    root = ok(rig, PLANNER, ["send", "reviewer", "shall we?", "--posture", "open"])
    ask = ok(rig, REVIEWER, ["reply", root, "which one?", "--posture", "once"])
    ok(rig, PLANNER, ["reply", root, "stop here", "--posture", "none"])
    return Case(["send", "reviewer", "this one", "--reply-to", ask, "--cap", "3"],
                PLANNER, 3)


def s_cap_not_opener(rig, mp):
    pair(rig)
    root = ok(rig, PLANNER, ["send", "reviewer", "shall we?", "--posture", "open"])
    return Case(["send", "planner", "yes", "--reply-to", root, "--cap", "3"], REVIEWER, 3)


def s_cap_below(rig, mp):
    pair(rig)
    root = ok(rig, PLANNER, ["send", "reviewer", "shall we?", "--posture", "open"])
    first = ok(rig, REVIEWER, ["reply", root, "yes"])
    return Case(["send", "reviewer", "ok", "--reply-to", first, "--cap", "1"], PLANNER, 3)


# ---- 5. the cache reads

def s_cold_refused(rig, mp):
    """A read comms cannot make refuses the whole post, exit 6."""
    pair(rig)
    real = rig.daemon._session_query

    def old(frame):
        answer = real(frame)
        for key in ("cache_kind", "age_s", "cache_reason"):
            answer.pop(key, None)
        return answer

    mp.setattr(rig.daemon, "_session_query", old)
    return Case(["send", "reviewer", "x", "--posture", "none"], PLANNER, 75)


# ---- 6. the audience table

def s_audience_changed(rig, mp):
    pair(rig)
    ask = ok(rig, PLANNER, ["send", "reviewer", "q?", "--posture", "once",
                            "--audience", "operator"])
    return Case(["send", "planner", "a", "--reply-to", ask, "--audience", "critic"],
                REVIEWER, 3)


# ---- 7. the questions

def s_ask_unrecorded(rig, mp):
    """--ask with no module that records questions."""
    from moxi_comms import asks
    mp.setattr(asks, "_entries", lambda: [])
    asks.forget()
    mp.setattr(asks, "_found", [])
    pair(rig)
    return Case(["send", "reviewer", "x", "--posture", "none", "--ask", "Which one?"],
                PLANNER, 2)


# ---- after the checks: the bodies and the credential

def s_over_the_cap(rig, mp):
    pair(rig)
    text = "x" * rig.record.max_content_length
    return Case(["send", "reviewer", text, "--posture", "none"], PLANNER, 3)


def s_words_line(rig, mp):
    pair(rig)
    return Case(["send", "reviewer", 'so\n::words {"said": ["Yes."]}', "--posture", "none"],
                PLANNER, 3)


def s_words_shape(rig, mp):
    """The command carries no operator words, so the words a message tool would pass
    are put on the verb's arguments on their way to the send."""
    pair(rig)
    real = sending.run

    def with_words(ctx, args, **kwargs):
        args.words, args.asked = ["one\ntwo"], None
        return real(ctx, args, **kwargs)

    mp.setattr(cli.sending, "run", with_words)
    return Case(["send", "reviewer", "x", "--posture", "none"], PLANNER, 3)


# ---- before the checks: who is sending (`_send`)

def s_stamp_only(rig, mp):
    rig.shim(**REVIEWER)
    return Case(["send", "reviewer", "x", "--posture", "none"],
                dict(name="planner", stamp_only=True), 3)


GOT = ("_send_checks", "return got, None")
CLAIM_GOT = ("_send_checks", "return checked, None")

ROWS = [
    # 1. the flag checks
    Row("reply-to-not-digits", s_reply_to_digits, 2,
        (("_send_checks", "is not a message id"),)),
    Row("audience-shape", s_audience_shape, 2,
        (("_send_checks", "is not a name comms can carry"),)),
    Row("posture-required", s_posture_required, 2,
        (("_send_checks", "POSTURE_REQUIRED"),)),
    Row("new-with-reply-to", s_new_with_reply_to, 2,
        (("_send_checks", "--new says this message"),)),
    Row("cap-and-no-cap", s_cap_both, 2, (("_send_checks", "CAP_BOTH"),)),
    Row("cap-shape", s_cap_shape, 2, (("_send_checks", "CAP_SHAPE"),)),
    Row("interrupt-with-held", s_interrupt_with_held, 2,
        (("_send_checks", "INTERRUPT_WITH_HELD"),)),
    Row("expires-shape", s_expires_shape, 2, (("_send_checks", "--expires:"),)),
    Row("block", s_block, 3, (("_send_checks", "block is on in comms' config"),)),
    # 2. the daemon block
    Row("daemon-offline", s_daemon_offline, 75,
        (("_send_checks", "The daemon performs tier/route"),)),
    Row("verb-protocol-mismatch", s_verb_protocol, 1,
        (("_send_checks", "except VersionMismatch as e"),)),
    Row("resolve-refused", s_resolve_refused, 3, (("_send_checks", "_refused_tag"),)),
    Row("send-only", s_send_only, 3, (("_send_checks", "send_only_refusal"),)),
    Row("standing-without-row", s_standing, 3,
        (("_send_checks", "declared standing"),)),
    Row("never-bound", s_never_bound, 3, (("_send_checks", "_never_bound_refusal"),)),
    Row("bound-by-another-session", s_bound_elsewhere, 3,
        (("token_refusal", "state != BOUND"), CLAIM_GOT)),
    Row("claim-offline", s_claim_offline, 75,
        (("token_refusal", "state == OFFLINE"), CLAIM_GOT)),
    Row("bound-without-token", _changed_claim(token=_DROP, _code=3), 3,
        (("token_refusal", "not isinstance(token, str)"), CLAIM_GOT)),
    Row("dead-adapter", _changed_claim(dead_adapter=True, _code=75), 75,
        (("token_refusal", "answer.get(\"dead_adapter\")"), CLAIM_GOT)),
    # 3. the single-reply refusal
    Row("single-reply", s_single_reply, 3, (("_send_checks", "_ask_refusal"),)),
    # 4. the reply checks
    Row("cap-on-a-new-send-opening-no-thread", s_cap_no_thread_new, 2,
        (("_send_checks", "CAP_NO_THREAD"),)),
    Row("referent-unreadable-record", _unreadable(RecordError("record read failed")), 1,
        (("_send_checks", "could not be read"),)),
    Row("referent-unreadable-offline", _unreadable(DaemonOffline("daemon down")), 75,
        (("_send_checks", "could not be read"),)),
    Row("reply-to-no-reply", s_no_reply, 3,
        (("_reply_checks", "NO_REPLY_REFUSED"), GOT)),
    Row("open-on-a-once-ask", s_once_not_open, 3,
        (("_reply_checks", "ONCE_NOT_OPEN"), GOT)),
    Row("thread-closed-by-cap", s_closed_by_cap, 3,
        (("_reply_checks", "CLOSED_BY_CAP"), GOT)),
    Row("thread-closed-by-none", s_closed_by_none, 3,
        (("_reply_checks", "CLOSED_BY_NONE"), GOT)),
    Row("cap-on-a-reply-in-no-thread", s_cap_no_thread_reply, 2,
        (("_reply_checks", "CAP_NO_THREAD"), GOT)),
    Row("cap-in-a-closed-thread", s_cap_closed, 3, (("_reply_checks", "CAP_CLOSED"), GOT)),
    Row("cap-not-the-opener", s_cap_not_opener, 3,
        (("_reply_checks", "CAP_NOT_OPENER"), GOT)),
    Row("cap-below-the-count", s_cap_below, 3, (("_reply_checks", "CAP_BELOW"), GOT)),
    # 5. the cache reads
    Row("cold-not-held", s_cold_refused, 75, (("_send_checks", "return _COLD, None"),)),
    # 6. the audience table
    Row("reply-changes-the-audience", s_audience_changed, 3,
        (("_send_checks", "_reply_audience"),)),
    # 7. the questions
    Row("ask-with-nothing-recording", s_ask_unrecorded, 2,
        (("_send_checks", "code = _question_checks("),)),
    # after the checks: the bodies
    Row("over-the-cap", s_over_the_cap, 3,
        (("_bodies", "-character cap on one message"),)),
    Row("words-line", s_words_line, 3,
        (("_bodies", "words.parse("),)),
    Row("words-shape", s_words_shape, 3,
        (("_bodies", "words.WordsRefused"),)),
    # before the checks: who is sending (`_send`, not guarded)
    Row("stamp-without-a-session", s_stamp_only, 3),
]


def test_every_refusal_site_has_a_row():
    """Each refusal `return` in `_send_checks`, `_reply_checks` and `_bodies` is claimed by
    a row, and each row's anchor names exactly one site. A refusal added later fails
    here until the table has a row that reaches it."""
    sites = refusal_sites()
    claimed = {site_of(func, anchor) for row in ROWS for func, anchor in row.sites}
    missing = {key: seg.strip().splitlines()[-2:] for key, seg in sites.items()
               if key not in claimed}
    assert not missing, f"refusals with no row in the --check table: {missing}"
    assert claimed <= set(sites)


def test_check_stop_is_immediately_before_the_post_loop():
    """No send refusal can fit between the passing `--check` stop and posting."""
    source = textwrap.dedent(inspect.getsource(cli._send_resolved))
    statements = ast.parse(source).body[0].body

    def is_check_stop(node):
        return (isinstance(node, ast.If)
                and isinstance(node.test, ast.Call)
                and isinstance(node.test.func, ast.Name)
                and node.test.func.id == "getattr"
                and len(node.test.args) >= 2
                and isinstance(node.test.args[1], ast.Constant)
                and node.test.args[1].value == "check")

    [index] = [n for n, node in enumerate(statements) if is_check_stop(node)]
    one, posting = statements[index + 1:index + 3]
    assert (isinstance(one, ast.Assign)
            and len(one.targets) == 1
            and isinstance(one.targets[0], ast.Tuple)
            and [e.id for e in one.targets[0].elts] == ["body"]
            and isinstance(one.value, ast.Name)
            and one.value.id == "bodies")
    assert (isinstance(posting, ast.If)
            and isinstance(posting.test, ast.Compare)
            and isinstance(posting.test.left, ast.Name)
            and posting.test.left.id == "operator_id"
            and isinstance(posting.body[0], ast.Assign)
            and "_post_from_claim" in ast.dump(posting.body[0].value))


def test_the_site_reader_finds_send_checks_refusals():
    """The reader's own pin: it sees the refusals the table names, so an empty read can't
    pass the table above."""
    sites = refusal_sites()
    by_func = {}
    for func, _line in sites:
        by_func[func] = by_func.get(func, 0) + 1
    assert by_func["_send_checks"] >= 20
    assert by_func["token_refusal"] == 4
    assert by_func["_reply_checks"] >= 7
    assert by_func["_bodies"] == 3


@pytest.mark.parametrize("row", ROWS, ids=[r.id for r in ROWS])
def test_check_refuses_as_send_does(rig, monkeypatch, doors, row):
    """`--check` prints send's own refusal, with send's own exit code, through the same
    site; and it posts, nudges and records nothing."""
    case = row.setup(rig, monkeypatch)
    settle(rig)
    before = snapshot(rig)
    nposts, nnudge = len(doors["posts"]), len(doors["nudges"])
    nnotify = len(doors["notify"])
    with Tracer() as checked:
        code_c, out_c = rig.cli(with_check(case.argv), **case.who, clock=case.clock)
    settle(rig)
    assert snapshot(rig) == before
    assert len(doors["posts"]) == nposts and len(doors["nudges"]) == nnudge
    assert "nudge" not in doors["notify"][nnotify:]
    with Tracer() as sent:
        code_s, out_s = rig.cli(case.argv, **case.who, clock=case.clock)
    assert code_s == row.code, out_s
    assert (code_c, out_c) == (code_s, out_s)
    assert not out_c.startswith(cli.WOULD_SEND)
    assert checked == sent
    assert checked == {site_of(func, anchor) for func, anchor in row.sites}
    assert len(doors["posts"]) == nposts, "send refused too"



#: Each row's refusal as data (`SendResult.refusal.code`): what a library caller branches
#: on in place of the text and the exit number.
CODES = {
    "reply-to-not-digits": "reply-to-shape", "audience-shape": "audience-shape",
    "posture-required": "posture-required", "new-with-reply-to": "new-with-reply-to",
    "cap-and-no-cap": "cap-both", "cap-shape": "cap-shape", "block": "blocked",
    "interrupt-with-held": "interrupt-with-held", "expires-shape": "expires-shape",
    "daemon-offline": "offline", "verb-protocol-mismatch": "protocol-mismatch",
    "resolve-refused": "resolve-refused", "send-only": "send-only",
    "standing-without-row": "not-standing", "never-bound": "never-bound",
    "bound-by-another-session": "claim-refused", "claim-offline": "offline",
    "bound-without-token": "claim-credential", "dead-adapter": "offline",
    "single-reply": "single-reply",
    "cap-on-a-new-send-opening-no-thread": "cap-no-thread",
    "referent-unreadable-record": "referent-unreadable",
    "referent-unreadable-offline": "referent-unreadable",
    "reply-to-no-reply": "no-reply", "open-on-a-once-ask": "once-not-open",
    "thread-closed-by-cap": "thread-closed", "thread-closed-by-none": "thread-closed",
    "cap-on-a-reply-in-no-thread": "cap-no-thread", "cap-in-a-closed-thread": "cap-closed",
    "cap-not-the-opener": "cap-not-opener", "cap-below-the-count": "cap-below",
    "cold-not-held": "cache-unread", "reply-changes-the-audience": "audience-differs",
    "over-the-cap": "too-long", "ask-with-nothing-recording": "asks-off",
    "stamp-without-a-session": "no-claim-socket", "words-line": "words-line",
    "words-shape": "words-shape",
}


@pytest.mark.parametrize("row", ROWS, ids=[r.id for r in ROWS])
def test_every_refusal_is_data_with_its_code(rig, monkeypatch, row):
    """The verb renders the library's result: each refusal carries its code and the
    verb's own words as data, nothing posted, and the outcome its exit code names."""
    case = row.setup(rig, monkeypatch)
    settle(rig)
    seen = []
    real = cli._render

    def spy(ctx, result):
        seen.append(result)
        return real(ctx, result)

    monkeypatch.setattr(cli, "_render", spy)
    code, out = rig.cli(case.argv, **case.who, clock=case.clock)
    (result,) = seen
    assert code == row.code == result.exit_code, out
    assert result.refusal is not None and result.refusal.code == CODES[row.id], result
    assert result.refusal.text in out and out.endswith(result.refusal.text + "\n")
    assert result.message_id is None and result.recipients == ()
    assert "\n".join(result.lines()) + "\n" == out
    assert set(CODES) == {r.id for r in ROWS}

# --------------------------------------------------------------------------- passing

@pytest.mark.parametrize("delay", [0.07, 0.6])
def test_settle_waits_for_a_delayed_delivery(rig, monkeypatch, delay):
    """The delayed-pump control: the daemon routes each message `delay` seconds late,
    and the delivery must still have landed when `settle` returns. A fixed sleep
    returns before a long stall ends, and a quiet spell before a short one does, since
    nothing moves while the pump stalls."""
    _planner, reviewer = pair(rig)
    settle(rig)
    pumped = Daemon._route

    def late(self, msg, **kwargs):
        time.sleep(delay)
        return pumped(self, msg, **kwargs)

    monkeypatch.setattr(Daemon, "_route", late)
    mid = ok(rig, PLANNER, ["send", "reviewer", "held a moment", "--posture", "none"])
    settle(rig)
    assert [p["message_id"] for p in reviewer.queue] == [mid]


def test_a_snapshot_waits_out_a_store_open_under_way(rig, monkeypatch):
    """The store-open control: another thread opens its first connection to the store,
    and its open holds `migrate.lock` a while. A snapshot taken meanwhile must read the
    files as the snapshot after the open does, not the holder's pid in the lock."""
    if rig.backend != "local":
        pytest.skip("only the local record opens the store in this process")
    pair(rig)
    settle(rig)
    real_lock = store_open._files.lock
    holding = []

    @contextlib.contextmanager
    def slow_lock(path, **kwargs):
        with real_lock(path, **kwargs):
            if Path(path).name == store_open.MIGRATE_LOCK:
                holding.append(path)
                time.sleep(0.5)
            yield

    monkeypatch.setattr(store_open._files, "lock", slow_lock)
    opener = threading.Thread(target=rig.record.max_message_id)
    opener.start()
    try:
        wait_until(lambda: holding, timeout=PROC_WAIT_S)
        during = snapshot(rig)
    finally:
        opener.join(PROC_WAIT_S)
    assert not opener.is_alive()
    assert snapshot(rig) == during


def test_a_passing_check_says_would_send_and_posts_nudges_and_records_nothing(rig, doors):
    _planner, reviewer = pair(rig)
    argv = ["send", "reviewer", "hello there", "--posture", "once"]
    settle(rig)
    before = snapshot(rig)
    code, out = rig.cli(with_check(argv), **PLANNER)
    assert (code, out) == (0, f"would send 1 message(s) to {R}\n")
    settle(rig)
    assert snapshot(rig) == before
    assert doors["posts"] == [] and doors["nudges"] == []
    assert "nudge" not in doors["notify"]
    assert reviewer.queue == []
    # The same command without --check posts, and the snapshot sees it: it is not blind.
    code, out = rig.cli(argv, **PLANNER)
    assert code == 0 and out.startswith("sent ")
    assert len(doors["posts"]) == 1 and doors["nudges"] == []
    wait_until(lambda: reviewer.queue)
    settle(rig)
    after = snapshot(rig)
    assert after["rooms"] != before["rooms"] and after["queues"] != before["queues"]
    assert after["daemon"]["delivered"] != before["daemon"]["delivered"]
    assert before["files"]
    if rig.backend == "local":
        assert after["files"] != before["files"], "the record file is in the snapshot"


def test_a_passing_check_records_no_ask_for_the_single_reply_check(rig):
    """A once check opens no ask: the recipient's plain send to the checker still goes."""
    pair(rig)
    code, out = rig.cli(with_check(["send", "reviewer", "q?", "--posture", "once"]), **PLANNER)
    assert code == 0, out
    code, out = rig.cli(["send", "planner", "unrelated", "--posture", "none"], **REVIEWER)
    assert code == 0 and out.startswith("sent "), out


def test_a_check_held_for_a_cold_recipient_prints_the_held_lines_send_prints(rig, doors):
    rig.shim(**PLANNER)
    sid = "aaaaaaaa-1111-4111-8111-111111111111"
    write_transcript(sid, 2 * HOUR)
    reviewer = rig.shim(**REVIEWER, session_id=sid)
    argv = ["send", "reviewer", "for when you are back", "--posture", "none"]
    settle(rig)
    before = snapshot(rig)
    code, out = rig.cli(with_check(argv), **PLANNER)
    settle(rig)
    assert snapshot(rig) == before and doors["posts"] == []
    assert code == 0, out
    lines = out.splitlines()
    assert lines[0] == f"would send 1 message(s) to {R}"
    assert len(lines) == 2 and lines[1].startswith("held: ")
    assert reviewer.queue == []
    code, sent = rig.cli(argv, **PLANNER)
    assert code == 0, sent
    held = [ln for ln in sent.splitlines() if ln.startswith("held: ")]
    assert lines[1:] == held


BLOCKED = "limit-blocked since 06:50: the newest requests in the last 64 MB are all synthetic"


@pytest.fixture
def unread(monkeypatch):
    """The reviewer's cache reads `unknown` with the code and reason set here; None gives
    the real read back."""
    said = {"code": "limit-blocked", "reason": BLOCKED}
    real = cache.clock_state

    def clock_state(*args, name=None, **kw):
        if name == R and said["code"] is not None:
            return cache.Clock(cache.UNKNOWN, **said)
        return real(*args, name=name, **kw)

    monkeypatch.setattr(cache, "clock_state", clock_state)
    return said


def waiting(rig) -> set:
    with rig.daemon._lock:
        return set(rig.daemon.queue.get(R, {}))


@pytest.mark.parametrize("flags,delivery", [((), "held-cold"), (("--held",), "held-flag")],
                         ids=["plain", "held"])
def test_a_send_to_a_limit_blocked_session_is_held_until_a_read_passes(rig, unread, flags,
                                                                       delivery):
    """Posted, exit 0, with a line that says why and since when. A turn end whose read is
    the same `unknown` keeps the row, and one whose read passes hands it over. The verb
    runs on the daemon's clock, as on one machine: the send's cold-at is then reached."""
    _planner, reviewer = pair(rig)
    argv = ["send", "reviewer", "for later", "--posture", "none", *flags]
    code, checked = rig.cli(with_check(argv), **PLANNER, clock=rig.clock)
    assert code == 0 and checked.startswith("would send 1 message(s)"), checked
    code, out = rig.cli(argv, **PLANNER, clock=rig.clock)
    assert code == 0, out
    (mid,) = sent_ids(out)
    (line,) = [ln for ln in out.splitlines() if ln.startswith("held: ")]
    assert line == (f"held: {R}'s session is taking no requests ({BLOCKED}). The message goes "
                    "once the session makes a real request, so there is no need to send it "
                    "again.")
    assert line in checked.splitlines()
    assert wait_until(lambda: mid in waiting(rig))
    settle(rig)
    send_turn(reviewer)
    settle(rig)
    assert waiting(rig) == {mid} and reviewer.queue == []
    unread["code"] = None
    send_turn(reviewer)
    assert [p["message_id"] for p in wait_for_queue(reviewer, 1)] == [mid]


def test_a_limit_blocked_hold_is_data(rig, monkeypatch, unread):
    pair(rig)
    seen = []
    real = cli._render
    monkeypatch.setattr(cli, "_render",
                        lambda ctx, result: (seen.append(result), real(ctx, result))[1])
    code, out = rig.cli(["send", "reviewer", "for later", "--posture", "none"], **PLANNER)
    assert code == 0, out
    (result,) = seen
    assert result.outcome == "sent"
    (recipient,) = result.recipients
    assert recipient.delivery == "held-cold" and BLOCKED in recipient.reason
    assert isinstance(recipient.cold_at, int)


@pytest.mark.parametrize("other", ["scan-limit", "malformed", "read-failed", "drift-held"])
def test_any_other_unknown_read_still_refuses_the_send(rig, unread, other):
    pair(rig)
    unread.update(code=other, reason="why it can't be read")
    code, out = rig.cli(["send", "reviewer", "for later", "--posture", "none"], **PLANNER)
    assert code == 75, out
    assert f"comms could not read {R}'s cache (why it can't be read)" in out
    assert waiting(rig) == set()


def test_a_check_to_several_names_names_them_all(rig):
    planner, reviewer = pair(rig)
    critic = rig.shim(name="critic")
    code, out = rig.cli(with_check(["send", "reviewer,critic", "hi", "--posture", "none"]), **PLANNER)
    assert (code, out) == (0, f"would send 1 message(s) to {R}, critic\n")
    settle(rig)
    assert reviewer.queue == [] and critic.queue == []


def test_a_send_only_consoles_argv_parses_and_passes(rig):
    """A send-only console's form: `send --check` first, then the flags, `--` before the
    positionals, and a text that starts with `-`."""
    pair(rig)
    code, out = rig.cli(["send", "--check", "--posture", "none", "--new", "--",
                         "reviewer", "-x is the brief"], **PLANNER)
    assert (code, out) == (0, f"would send 1 message(s) to {R}\n")
    code, out = rig.cli(["send", "--check", "--new", "--", "reviewer", "-x"], **PLANNER)
    assert code == 2 and out.strip() == cli.POSTURE_REQUIRED


def test_the_operators_lane_checks_too(rig, doors):
    if rig.backend != "local":
        pytest.skip("the mock provisions no operator credential; send refuses there too")
    reviewer = rig.shim(**REVIEWER)
    env = {"MOXI_COMMS_OPERATOR": rig.prov.operator_user_id}
    code, out = rig.cli(["send", "--check", "reviewer", "from the terminal"], env=env)
    assert (code, out) == (0, f"would send 1 message(s) to {R}\n")
    settle(rig)
    assert doors["posts"] == [] and doors["nudges"] == [] and reviewer.queue == []


def test_reply_takes_check(rig, doors):
    """`moxi comms reply --check` runs the reply's checks and stops at the
    post, as `send --check` does, after its "replying to" line."""
    assert cli.build_parser().parse_args(["reply", "1", "x", "--check"]).check
    pair(rig)
    ask = ok(rig, PLANNER, ["send", "reviewer", "q?", "--posture", "once"])
    settle(rig)
    before, nposts, nnudges = snapshot(rig), len(doors["posts"]), len(doors["nudges"])
    code, out = rig.cli(["reply", ask, "a", "--check"], **REVIEWER)
    assert (code, out.splitlines()) == (0, [f"replying to {P} (chosen, verified) in #names",
                                            f"would send 1 message(s) to {P}"])
    settle(rig)
    assert snapshot(rig) == before and len(doors["posts"]) == nposts
    assert len(doors["nudges"]) == nnudges


def test_the_help_names_the_check():
    s = cli.build_parser()._subparsers._group_actions[0].choices["send"]
    help_text = s.format_help()
    assert "--check" in help_text and "would send N message(s) to NAMES" in " ".join(
        help_text.split())


# --------------------------------------------------------------------------- the Claude apps' chat

CHAT = "claude-app"
CHAT_ID = "session_" + "a1" * 12
ASLEEP = sending.CHAT_ASLEEP_NOTE.format(name=CHAT)


def send_to_the_chat(rig, monkeypatch, ends=(), *, argv=()):
    """A send to the chat's name, bound by the connector, after startup gave an id and
    rings to it ended as `ends` (None: no id was given). Its result and what the verb
    said."""
    if ends is not None:
        address.record_session(CHAT, CHAT_ID, names=(CHAT,))
        for end in ends:
            address.update(lambda doc, end=end: (
                address.ended(doc, CHAT_ID, end, 0, "archived"), doc)[1],
                name=CHAT, names=(CHAT,))
    rig.shim(**PLANNER)
    client = DaemonClient(rig.daemon.socket_path).connect()
    seen, real = [], cli._render
    monkeypatch.setattr(cli, "_render",
                        lambda ctx, result: (seen.append(result), real(ctx, result))[1])
    try:
        client.bind(name=CHAT, global_=True, adapter="connector")
        code, out = rig.cli(["send", CHAT, "are you there?", "--posture", "none", *argv],
                            **PLANNER)
        assert code == 0, out
        settle(rig)
    finally:
        client.close()
    return seen[0], out


@pytest.mark.parametrize(("ends", "delivery"), [
    ((), "live"),                                  # untried: this send's ring settles it
    ((address.ACCEPTED,), "live"),
    ((address.ACCEPTED, address.BAD), "live"),
    ((address.BAD,), "waiting"),
    ((address.GONE,), "waiting"),
    ((address.NO_START,), "waiting"),
    (None, "waiting"),
])
def test_a_send_to_the_chat_says_whether_it_can_be_woken(rig, monkeypatch, ends, delivery):
    result, out = send_to_the_chat(rig, monkeypatch, ends)
    (recipient,) = result.recipients
    assert recipient.delivery == delivery
    assert recipient.reason == (ASLEEP if delivery == "waiting" else None)
    assert (ASLEEP in out) == (delivery == "waiting")
    assert CHAT_ID not in out and sent_ids(out)    # posted all the same


def test_a_check_of_a_send_to_a_chat_that_cant_be_woken_says_so(rig, monkeypatch):
    _result, out = send_to_the_chat(rig, monkeypatch, (address.GONE,), argv=("--check",))
    assert ASLEEP in out and not sent_ids(out)


def test_a_held_send_to_the_chat_still_reads_held(rig, monkeypatch):
    result, out = send_to_the_chat(rig, monkeypatch, (address.GONE,), argv=("--held",))
    assert result.recipients[0].delivery == "held-flag" and ASLEEP not in out


def test_with_ringing_off_a_send_to_the_chat_reads_as_before(rig, monkeypatch):
    write_config(None, "[connector]\nring_chat = false\n")
    result, out = send_to_the_chat(rig, monkeypatch, (address.GONE,))
    assert result.recipients[0].delivery == "live" and ASLEEP not in out


def test_the_chats_name_held_by_another_kind_of_session_is_no_chat(rig, monkeypatch):
    # Another kind binds the chat's name as the daemon lets it without the connector module.
    monkeypatch.setattr(name_holders, "connector_installed", lambda: False)
    address.record_session(CHAT, CHAT_ID, names=(CHAT,))
    address.update(lambda doc: (address.ended(doc, CHAT_ID, address.GONE, 0, "archived"),
                                doc)[1], name=CHAT, names=(CHAT,))
    rig.shim(**PLANNER)
    rig.shim(name=CHAT, global_=True)
    code, out = rig.cli(["send", CHAT, "are you there?", "--posture", "none"], **PLANNER)
    assert code == 0 and sent_ids(out), out
    assert ASLEEP not in out
    settle(rig)
