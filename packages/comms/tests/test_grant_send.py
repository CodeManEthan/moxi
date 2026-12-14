"""A granted sender posts one report or finding to its recipient, and the hand-in
carries its invocation id and, for a finding, its kind.

`deliver` answers before it returns. A revoked grant, a wrong credential, or a send
that names anyone but the recipient posts nothing. The invocation rides on the
hand-in, and a callable that has no such parameter is called without it.
"""

from __future__ import annotations

import inspect
import logging
import threading
import time
from types import SimpleNamespace

import pytest
from conftest import wait_for_payload, wait_until
from moxi.store import transaction

from moxi_comms import api, grants, machine_line, store, wire
from moxi_comms.adapters import harness
from moxi_comms.adapters.claude_adapter import ClaudeAdapter
from moxi_comms.adapters.claude_adapter import _hand_args as claude_hand_args
from moxi_comms.adapters.claude_shim import (first_hand, invocation_of, report_kind_of,
                                             report_kw)
from moxi_comms.adapters.codex import CodexAdapter
from moxi_comms.adapters.codex import _hand_args as codex_hand_args
from moxi_comms.adapters.opencode import OpenCodeAdapter
from moxi_comms.client import DaemonClient, DaemonError, DaemonNoAnswer
from moxi_comms.paths import daemon_socket
from moxi_comms.record import AUTHOR_RESERVED, RecordError
from moxi_comms.store import open_read, open_write

NAME = "builder-subconscious@acme"
RECIPIENT = "builder@acme"
POSTED = grants.POSTED
REFUSED = grants.REFUSED
UNKNOWN = grants.UNKNOWN


def grant(launch="launch-1", unclaimed_s=60):
    return api.grant_sender(RECIPIENT, "subconscious", launch, unclaimed_s=unclaimed_s)


def claimed():
    grant_id = grant()
    return grant_id, api.claim(grant_id)


def revoke(grant_id):
    conn = open_write()
    try:
        with transaction(conn):
            conn.execute("UPDATE grants SET revoked = 1, "
                         "revoked_at = '2026-01-01T00:00:00Z' WHERE id = ?", (grant_id,))
    finally:
        conn.close()


def messages() -> int:
    if not store.path().exists():
        return 0
    conn = open_read()
    try:
        return conn.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
    finally:
        conn.close()


def posts() -> int:
    if not store.path().exists():
        return 0
    conn = open_read()
    try:
        return conn.execute("SELECT COUNT(*) FROM grant_posts").fetchone()[0]
    finally:
        conn.close()


def forbid_daemon(monkeypatch):
    def boom(*args, **kwargs):
        raise AssertionError("deliver asked the daemon")

    monkeypatch.setattr(grants, "DaemonClient", boom)


def parent(rig):
    shim = rig.shim(name="builder", scope="acme")
    assert wait_until(lambda: RECIPIENT in rig.daemon.bindings)
    return shim


def history(rig):
    return rig.record.history(rig.names_channel)


class Refused:
    def __init__(self, reason):
        self.reason = reason


class Lost:
    def __init__(self, reason):
        self.reason = reason
        self.untied = False


class Started:
    pass


class Ended:
    outcome = ""


class Turns:
    TurnsError = type("TurnsError", (Exception,), {})
    Refused = Refused
    Lost = Lost
    Started = Started
    Ended = Ended


class Box:
    """A hand-in whose waits answer at once, or after `delay_s`."""

    id = "d1"

    def __init__(self, value, *, delay_s: float = 0.0):
        self._value = value
        self._delay_s = delay_s

    def wait_started(self, timeout):
        if self._delay_s:
            time.sleep(self._delay_s)
        return self._value

    def wait_ended(self, timeout):
        if self._delay_s:
            time.sleep(self._delay_s)
        return self._value


def join_named(name: str) -> None:
    """Wait out the hand-in's thread. It answers at once, so a live one is a stall."""
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        live = [t for t in threading.enumerate() if t.name == name and t.is_alive()]
        if not live:
            return
        for thread in live:
            thread.join(0.2)
    pytest.fail(f"{name} is still running")


# --------------------------------------------------------------------------- the call


def test_deliver_takes_the_claim_the_invocation_and_the_text():
    assert list(inspect.signature(api.deliver).parameters) == [
        "claim", "invocation", "text"]
    assert "text" not in api.Delivery.__dataclass_fields__


def test_a_bad_argument_writes_nothing():
    with pytest.raises(ValueError):
        api.deliver(object(), "inv-1", "text")
    forged = api.Claim("g", "c", NAME, RECIPIENT)
    with pytest.raises(ValueError):
        api.deliver(forged, "", "text")
    with pytest.raises(ValueError):
        api.deliver(forged, "   ", "text")
    with pytest.raises(ValueError):
        api.deliver(forged, "inv-1", None)
    assert not store.path().exists()


def test_a_send_that_cannot_stand_asks_nothing_of_the_daemon(monkeypatch):
    """The grant is checked before any connection: a revocation, a wrong credential,
    a claim that names someone else, or an unknown grant posts nothing."""
    forbid_daemon(monkeypatch)
    grant_id, got = claimed()
    revoke(grant_id)
    revoked = api.deliver(got, "inv-1", "the finding")
    assert (revoked.outcome, revoked.message_id) == (REFUSED, None)
    assert revoked.reason == f"{NAME} is revoked"
    assert "the finding" not in revoked.reason

    fresh_id, got = claimed()
    wrong = api.Claim(fresh_id, "not-the-secret", got.name, got.recipient)
    refused = api.deliver(wrong, "inv-1", "the finding")
    assert refused.outcome == REFUSED and refused.message_id is None
    assert refused.reason == "posting credential refused"
    other = api.Claim(fresh_id, got.credential, got.name, "other@acme")
    refused = api.deliver(other, "inv-1", "the finding")
    assert refused.outcome == REFUSED
    assert refused.reason == f"{NAME} sends only to {RECIPIENT}"
    missing = api.Claim("missing", got.credential, NAME, RECIPIENT)
    refused = api.deliver(missing, "inv-1", "the finding")
    assert refused.outcome == REFUSED and refused.reason == "no such grant"
    assert messages() == 0 and posts() == 0


def test_a_daemon_that_is_down_posts_nothing():
    _grant_id, got = claimed()
    result = api.deliver(got, "inv-1", "the finding")
    assert result.outcome == REFUSED and result.message_id is None
    assert result.reason.startswith("comms offline")
    assert messages() == 0 and posts() == 0


def test_a_daemon_with_no_granted_senders_posts_nothing(monkeypatch):
    class Old:
        capabilities = ()

        def connect(self):
            return self

        def send(self, *args, **kwargs):
            raise AssertionError("the daemon was asked to post")

        def close(self):
            pass

    monkeypatch.setattr(grants, "DaemonClient", lambda path: Old())
    _grant_id, got = claimed()
    result = api.deliver(got, "inv-1", "the finding")
    assert result.outcome == REFUSED and result.message_id is None
    assert "no granted senders" in result.reason
    assert messages() == 0


def test_a_daemon_from_before_findings_refuses_one_and_still_posts_a_report(monkeypatch):
    """A daemon that grants sends but does not list findings must not store a finding."""
    sent = []

    class Before:
        capabilities = (grants.GRANTED_CAPABILITY,)

        def connect(self):
            return self

        def send(self, *args, **kwargs):
            sent.append(kwargs.get("report_kind"))
            return {"message_id": "m-1"}

        def close(self):
            pass

    monkeypatch.setattr(grants, "DaemonClient", lambda path: Before())
    _grant_id, got = claimed()
    finding = grants.deliver(got, "inv-1", "the streamed finding", kind="finding")
    assert finding.outcome == REFUSED and finding.message_id is None
    assert "finding" in (finding.reason or "")
    assert sent == []
    report = grants.deliver(got, "inv-1", "the report")
    assert report.outcome == POSTED and report.message_id == "m-1"
    assert sent == ["report"]


def test_a_post_that_gets_no_answer_says_so(monkeypatch):
    class Silent:
        capabilities = (grants.GRANTED_CAPABILITY,)

        def connect(self):
            return self

        def send(self, *args, **kwargs):
            raise DaemonNoAnswer("no answer")

        def close(self):
            pass

    monkeypatch.setattr(grants, "DaemonClient", lambda path: Silent())
    _grant_id, got = claimed()
    result = api.deliver(got, "inv-1", "the finding")
    assert result.outcome == UNKNOWN and result.message_id is None
    assert "may have been posted" in result.reason
    assert "the finding" not in repr(result)
    assert messages() == 0 and posts() == 0


# --------------------------------------------------------------------------- the post


@pytest.mark.parametrize("backend", ["mock", "local"], indirect=True)
def test_a_granted_send_reaches_its_recipient_with_the_invocation(rig, backend, caplog):
    shim = parent(rig)
    _grant_id, got = claimed()
    before = len(history(rig))
    with caplog.at_level(logging.DEBUG, logger="comms"):
        first = api.deliver(got, "inv-1", "the finding")
        second = api.deliver(got, "inv-2", "the next finding")
    assert (first.outcome, second.outcome) == (POSTED, POSTED)
    assert first.message_id and second.message_id and first.message_id != second.message_id
    assert "the finding" not in repr(first) and got.credential not in caplog.text
    assert got.credential not in repr(first)
    rows = history(rig)
    assert len(rows) == before + 2
    by_id = {row.id: row for row in rows}
    for invocation, result, body in (("inv-1", first, "the finding"),
                                     ("inv-2", second, "the next finding")):
        row = by_id[result.message_id]
        assert (row.author_kind, row.author_id) == (AUTHOR_RESERVED, NAME)
        assert "[no reply]" in row.content and "[interrupt]" in row.content
        assert invocation not in row.content and body in row.content
        assert got.credential not in row.content
        assert rig.record.report_of(result.message_id) == invocation
        payload = wait_for_payload(shim, result.message_id)
        assert payload["report"] == invocation
        assert payload["author"]["name"] == NAME
        assert payload["posture"] == "none" and payload["interrupt"] is True
        assert payload["text"] == body and invocation not in payload["text"]


def test_the_daemon_refuses_a_send_that_is_not_the_grant(rig):
    """A line that names anyone else, a wrong credential, or a send with no invocation
    is refused before the record gains a row. The public call always names the
    recipient and an invocation; these go straight to the daemon."""
    parent(rig)
    grant_id, got = claimed()
    before = len(history(rig))
    line = machine_line.compose(["other@acme"], "nope",
                                posture=machine_line.POSTURE_NONE, interrupt=True)
    both = machine_line.compose([RECIPIENT, "other@acme"], "nope",
                                posture=machine_line.POSTURE_NONE, interrupt=True)
    right = machine_line.compose([RECIPIENT], "nope",
                                 posture=machine_line.POSTURE_NONE, interrupt=True)
    client = DaemonClient(daemon_socket()).connect()
    try:
        assert grants.GRANTED_CAPABILITY in client.capabilities
        with pytest.raises(DaemonError) as other:
            client.send(got.name, got.credential, line, report="inv-1")
        with pytest.raises(DaemonError) as extra:
            client.send(got.name, got.credential, both, report="inv-1")
        with pytest.raises(DaemonError) as token:
            client.send(got.name, "not-the-secret", right, report="inv-1")
        with pytest.raises(DaemonError) as blank:
            client.send(got.name, got.credential, right)
        with pytest.raises(DaemonError) as spaces:
            client.send(got.name, got.credential, right, report="   ")
        revoke(grant_id)
        with pytest.raises(DaemonError) as gone:
            client.send(got.name, got.credential, right, report="inv-1")
    finally:
        client.close()
    for caught in (other, extra, token, blank, spaces, gone):
        assert caught.value.code == wire.GRANT_REFUSED
    assert "sends only to" in str(other.value) and "nothing was posted" in str(other.value)
    assert "sends only to" in str(extra.value)
    assert str(token.value) == "posting credential refused"
    assert "names none" in str(blank.value) and "names none" in str(spaces.value)
    assert str(gone.value) == f"{NAME} is revoked"
    assert len(history(rig)) == before


# --------------------------------------------------------------------------- the hand-in


def test_one_hand_in_carries_one_invocation():
    ordinary = {"message_id": "1", "text": "a"}
    first = {"message_id": "2", "text": "b", "report": "inv-1"}
    second = {"message_id": "3", "text": "c", "report": "inv-2"}
    same = {"message_id": "4", "text": "d", "report": "inv-1"}
    finding = {"message_id": "5", "text": "e", "report": "inv-1",
               "report_kind": "finding"}
    assert invocation_of(ordinary) is None
    assert invocation_of({"report": ""}) is None
    assert invocation_of(first) == "inv-1"
    take, rest = first_hand([ordinary, first, second])
    assert take == [first] and rest == [ordinary, second]
    take, rest = first_hand([first, same, second])
    assert take == [first, same] and rest == [second]
    take, rest = first_hand([first, finding, same])
    assert take == [first, same] and rest == [finding]
    assert report_kind_of(first) == "report" and report_kind_of(finding) == "finding"
    whole, left = first_hand([ordinary, {"message_id": "9", "text": "e"}])
    assert left == [] and len(whole) == 2

    def accepts(text, *, report=None):
        del text, report

    def plain(text, *, ref=None):
        del text, ref

    def stars(text, **kwargs):
        del text, kwargs

    def kinds(text, *, report=None, report_kind=None):
        del text, report, report_kind

    assert report_kw(accepts, [first]) == {"report": "inv-1"}
    assert report_kw(stars, [first]) == {"report": "inv-1"}
    assert report_kw(kinds, [first]) == {"report": "inv-1"}
    assert report_kw(kinds, [finding]) == {
        "report": "inv-1", "report_kind": "finding"}
    assert report_kw(stars, [finding]) == {
        "report": "inv-1", "report_kind": "finding"}
    assert report_kw(plain, [first]) == {}
    assert report_kw(accepts, [ordinary]) == {}


def test_adapter_hand_ins_omit_the_default_report_kind_for_older_endpoints():
    def endpoint(text, **kwargs):
        del text, kwargs

    for hand_args in (claude_hand_args, codex_hand_args):
        assert hand_args(endpoint, "r", (), "inv-1", "report") == {
            "ref": "r", "by": "comms", "senders": (), "report": "inv-1"}
        assert hand_args(endpoint, "r", (), "inv-1", "finding") == {
            "ref": "r", "by": "comms", "senders": (), "report": "inv-1",
            "report_kind": "finding"}


def test_the_claude_hand_in_passes_a_findings_invocation_and_kind_on_the_fallback():
    seen = []

    class Session:
        capabilities = {"steer"}

        def steer(self, text, *, ref=None, by=None, senders=(), report=None,
                  report_kind=None):
            seen.append(("steer", report, report_kind, ref, by, tuple(senders)))
            return Box(Refused("idle"))

        def deliver(self, text, *, ref=None, by=None, senders=(), report=None,
                    report_kind=None):
            seen.append(("deliver", report, report_kind, ref, by, tuple(senders)))
            return Box(Refused("busy"))

    shim = SimpleNamespace(
        settle_steered=lambda *args, **kwargs: None,
        on_turn_boundary=lambda *args, **kwargs: None,
        _complete_turn=lambda *args, **kwargs: None,
        _send_turn=lambda *args, **kwargs: None,
        note_turned=lambda *args, **kwargs: None,
        _clear_block=lambda *args, **kwargs: None,
    )
    adapter = ClaudeAdapter(shim, 1, turns=Turns)
    adapter.session = Session()
    adapter._handover("hello", 9, steer=True, senders=(NAME,), report="inv-1",
                      report_kind="finding")
    join_named("comms-claude-wait")
    assert seen == [
        ("steer", "inv-1", "finding", "9", "comms", (NAME,)),
        ("deliver", "inv-1", "finding", "9", "comms", (NAME,)),
    ]


def test_the_claude_hand_in_omits_the_invocation_when_the_session_has_no_parameter():
    seen = []

    class Session:
        capabilities = {"steer"}

        def steer(self, text, *, ref=None, by=None, senders=()):
            seen.append(("steer", ref, by, tuple(senders)))
            return Box(Refused("idle"))

        def deliver(self, text, *, ref=None, by=None, senders=()):
            seen.append(("deliver", ref, by, tuple(senders)))
            return Box(Refused("busy"))

    shim = SimpleNamespace(
        settle_steered=lambda *args, **kwargs: None,
        _complete_turn=lambda *args, **kwargs: None,
        _send_turn=lambda *args, **kwargs: None,
        on_turn_boundary=lambda *args, **kwargs: None,
        note_turned=lambda *args, **kwargs: None,
        _clear_block=lambda *args, **kwargs: None,
    )
    adapter = ClaudeAdapter(shim, 1, turns=Turns)
    adapter.session = Session()
    adapter._handover("hello", 9, steer=True, senders=(NAME,), report="inv-1")
    join_named("comms-claude-wait")
    assert seen == [("steer", "9", "comms", (NAME,)), ("deliver", "9", "comms", (NAME,))]


def test_the_codex_hand_in_repeats_a_findings_invocation_and_kind_on_the_fallback():
    seen = []
    wait_threads = []

    class Session:
        def steer(self, text, *, ref=None, by=None, senders=(), report=None,
                  report_kind=None):
            seen.append(("steer", report, report_kind))
            return Box(Refused("idle"), delay_s=0.05)

        def deliver(self, text, *, ref=None, by=None, senders=(), report=None,
                    report_kind=None):
            wait_threads.append(threading.current_thread().name)
            seen.append(("deliver", report, report_kind))
            return Box(Refused("busy"))

    host = SimpleNamespace(
        _lock=threading.RLock(), digest_of={"4": 4}, hands={}, session=Session(),
        log=logging.getLogger("comms.test.grant"), _stop=threading.Event(),
        gone=threading.Event(), wait_retry=0.01)
    host._wait = lambda hand: CodexAdapter._wait(host, hand)
    host._fall_back = lambda hand, reason: CodexAdapter._fall_back(host, hand, reason)
    host._live = lambda hand: CodexAdapter._live(host, hand)
    host._on_result = lambda hand, value: None
    CodexAdapter._hand_in(host, "hello", 4, ("4",), steer=True, senders=(NAME,),
                          report="inv-9", report_kind="finding")
    join_named("comms-hosted-wait")
    assert wait_threads == ["comms-hosted-wait"]
    assert seen == [("steer", "inv-9", "finding"),
                    ("deliver", "inv-9", "finding")]
    assert host.hands["4"].report == "inv-9"
    assert host.hands["4"].report_kind == "finding"


def test_a_harness_digest_carries_one_invocation_and_ordinary_mail_stays_whole():
    class Port(harness.HarnessAdapter):
        KIND = "test"

        def __init__(self):
            super().__init__(SimpleNamespace(directors=()), autoreconnect=False)
            self.got: list = []

        def open_digest(self, ids):
            return {"digest": 1, "ids": [str(i) for i in ids]}

        def deliver(self, text, high, identity, count, *, report=None):
            self.got.append((report, count, text))
            return "receipt"

    def payload(mid, report=None):
        row = {"message_id": str(mid), "channel_id": "c1", "room": "#names",
               "author": {"name": NAME, "tier": "send-only", "attribution": "verified"},
               "recipients": [RECIPIENT], "posture": "none", "backlog": False,
               "text": f"body {mid}", "reply_to": None, "audience": None,
               "audience_source": None, "timestamp": "2026-09-30T12:00:00Z",
               "interrupt": report is not None}
        if report is not None:
            row["report"] = report
        return row

    port = Port()
    port.identity = RECIPIENT
    port.offline = False
    port.replay_notice = "CATCHUP-NOTE"
    for row in (payload(5), payload(6, "inv-a"), payload(7, "inv-b")):
        port._on_push("deliver", {"payload": row})
    text = port.flush()
    assert port.got == [("inv-a", 1, text)]
    assert "CATCHUP-NOTE" not in text
    assert port.replay_notice == "CATCHUP-NOTE"
    assert [p["message_id"] for p in port.queue] == ["5", "7"]
    port.flush()
    assert port.got[-1][0] == "inv-b"
    port.flush()
    assert port.got[-1][0] is None and port.queue == []


class PlainPort(harness.HarnessAdapter):
    """A port whose `deliver` has no invocation parameter, as an older port does."""

    KIND = "test"

    def __init__(self):
        super().__init__(SimpleNamespace(directors=()), autoreconnect=False)
        self.got: list = []

    def open_digest(self, ids):
        return {"digest": 1, "ids": [str(i) for i in ids]}

    def deliver(self, text, high, identity, count):
        self.got.append(count)
        return "receipt"


def test_ordinary_mail_is_handed_without_the_invocation_parameter():
    port = PlainPort()
    port.identity = RECIPIENT
    port.offline = False
    for mid in (1, 2):
        port._on_push("deliver", {"payload": {
            "message_id": str(mid), "channel_id": "c1", "room": "#names",
            "author": {"name": "captain", "tier": "chosen", "attribution": "verified"},
            "recipients": [RECIPIENT], "posture": "open", "backlog": True,
            "text": f"body {mid}", "reply_to": None, "audience": None,
            "audience_source": None, "timestamp": "2026-09-30T12:00:00Z"}})
    assert port.flush() is not None
    assert port.got == [2] and port.queue == []


def test_opencode_posts_the_digest_text_and_keeps_the_invocation_out_of_it():
    posted = []

    class Http:
        def json(self, method, path):
            return 200, {}

        def request(self, method, path, body):
            posted.append((method, path, body))
            return 200, {}

    host = SimpleNamespace(
        session_id="sess-1", http=Http(), _lock=threading.RLock(), pending={},
        turn_open=False, failures=0, _streak_said=False,
        digest_batch=lambda high: [], digest_ids=lambda high: ("1",))
    host.ledger = SimpleNamespace(on_injected=lambda *args: None)
    host._on_succeeded = lambda: OpenCodeAdapter._on_succeeded(host)
    receipt = OpenCodeAdapter.deliver(host, "the digest", 1, RECIPIENT, 1, report="inv-9")
    assert receipt
    method, path, body = posted[0]
    assert method == "POST" and path == "/session/sess-1/prompt_async"
    assert body["parts"] == [{"type": "text", "text": "the digest"}]
    assert "inv-9" not in str(body)


# --------------------------------------------------------------------------- turns' route


def session_route():
    """The route turns loads: the entry named `session`, found through moxi.modules."""
    from moxi import modules

    chosen = [ep for ep in modules.extensions("moxi.turns.report_routes")
              if ep.name == "session"]
    assert len(chosen) == 1
    return chosen[0].load()


def test_the_route_claims_once_with_a_string():
    route = session_route()
    grant_id = grant()
    token = route.claim(grant_id)
    assert isinstance(token, str) and token.startswith(grant_id)
    with pytest.raises(grants.GrantRefused):
        route.claim(grant_id)
    with pytest.raises(grants.GrantRefused):
        route.claim("missing")


def test_the_route_refuses_with_a_reason_string(monkeypatch):
    """A revoked grant, an unknown one, a malformed claim and a bad argument each
    answer a reason string, and none of them asks the daemon."""
    forbid_daemon(monkeypatch)
    route = session_route()
    grant_id = grant()
    token = route.claim(grant_id)
    revoke(grant_id)
    assert route.deliver(token, "inv-1", "the finding") == f"{NAME} is revoked"
    fresh = route.claim(grant())
    _, _, credential = fresh.partition(".")
    for bad in ("", "no-separator", f".{credential}", "abc.", None):
        reason = route.deliver(bad, "inv-1", "the finding")
        assert isinstance(reason, str) and reason
    assert route.deliver(f"missing.{credential}", "inv-1", "x") == "no such grant"
    wrong = fresh.partition(".")[0] + ".not-the-secret"
    assert route.deliver(wrong, "inv-1", "x") == "posting credential refused"
    assert route.deliver(fresh, "", "the finding") == "invocation names the report"
    assert messages() == 0 and posts() == 0


def test_the_route_counts_a_post_with_no_answer_as_refused(monkeypatch):
    class Silent:
        capabilities = (grants.GRANTED_CAPABILITY,)

        def connect(self):
            return self

        def send(self, *args, **kwargs):
            raise DaemonNoAnswer("no answer")

        def close(self):
            pass

    monkeypatch.setattr(grants, "DaemonClient", lambda path: Silent())
    route = session_route()
    reason = route.deliver(route.claim(grant()), "inv-1", "the finding")
    assert isinstance(reason, str) and "may have been posted" in reason


def test_the_route_answers_none_when_posted(rig):
    shim = parent(rig)
    route = session_route()
    token = route.claim(grant())
    _, _, credential = token.partition(".")
    before = len(history(rig))
    assert route.deliver(token, "inv-1", "the finding") is None
    rows = history(rig)
    assert len(rows) == before + 1
    row = rows[-1]
    assert (row.author_kind, row.author_id) == (AUTHOR_RESERVED, NAME)
    assert "the finding" in row.content and credential not in row.content
    assert rig.record.report_of(row.id) == "inv-1"
    assert rig.record.report_kind_of(row.id) == "report"
    payload = wait_for_payload(shim, row.id)
    assert payload["report"] == "inv-1" and "report_kind" not in payload


def test_the_route_marks_a_finding_in_the_store_and_daemon_payload(rig):
    shim = parent(rig)
    route = session_route()
    token = route.claim(grant())
    before = len(history(rig))
    assert route.finding(token, "inv-1", "the streamed finding") is None
    rows = history(rig)
    assert len(rows) == before + 1
    row = rows[-1]
    assert rig.record.report_of(row.id) == "inv-1"
    assert rig.record.report_kind_of(row.id) == "finding"
    payload = wait_for_payload(shim, row.id)
    assert (payload["report"], payload["report_kind"]) == ("inv-1", "finding")


@pytest.mark.parametrize("backend", ["mock", "local"], indirect=True)
def test_both_records_refuse_an_unknown_granted_post_kind(rig):
    with pytest.raises(RecordError, match="kind is one of report, finding"):
        rig.record.post_as_granted(
            NAME, rig.names_channel, "the text", grant_id="grant-1",
            invocation="inv-1", kind="note")
