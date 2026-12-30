"""The teller's `tell` and `retry_told`, against a fake `send_as`: once per key, at most
once per try, the write rule across threads and real processes, every end of a tell
with nothing sent (resumed) or a post not written (final), the bound and the hold."""

from __future__ import annotations

import json
import subprocess
import sys
import textwrap
import threading
from types import SimpleNamespace

import pytest

from moxi import files
from moxi_comms import teller
from moxi_comms.client import DaemonNoAnswer, DaemonOffline, DaemonTimeout
from moxi_comms.sending import Recipient, Refusal, SendResult

from conftest import FakeClock

MODULE = "usage"
KEY = ("acme", "limit", "5h")


class Crash(BaseException):
    """A process dying at this point: nothing after it runs."""


class Comms:
    """A fake `send_as`: each call takes the next scripted outcome (the last repeats)."""

    def __init__(self, *outcomes):
        self.script = list(outcomes) or ["sent"]
        self.calls = []

    def __call__(self, module, name, to, text, *, expires, interrupt):
        self.calls.append((module, name, tuple(to), text))
        word = self.script.pop(0) if len(self.script) > 1 else self.script[0]
        if callable(word):
            word = word()
        if word == "sent":
            return SendResult("sent", message_id=f"m{len(self.calls)}",
                              recipients=tuple(Recipient(n, "live") for n in to))
        outcome, _, code = word.partition(":")
        return SendResult(outcome, refusal=Refusal(code or outcome, f"{word} said"))


@pytest.fixture
def clock(monkeypatch):
    now = FakeClock()
    monkeypatch.setattr(teller, "_clock", now)
    monkeypatch.setattr(teller, "_sleep", now.advance)
    return now


@pytest.fixture
def comms(monkeypatch):
    fake = Comms()
    monkeypatch.setattr(teller, "_send_as", fake)
    return fake


def lines(module=MODULE):
    path = teller.record_path(module)
    if not path.exists():
        return []
    return [json.loads(raw) for raw in path.read_text(encoding="utf-8").splitlines()]


def kinds(module=MODULE):
    return [(each["kind"], each.get("send")) for each in lines(module)]


# ------------------------------------------------------------------------------- once

def test_a_key_is_told_once(clock, comms):
    told = teller.tell(MODULE, "usage", KEY, "lead", "near the limit")
    assert told.state == "sent" and told.reached == ("lead",) and not told.already_told
    again = teller.tell(MODULE, "usage", KEY, "lead", "near the limit")
    assert again.already_told and again.state == "sent"
    assert len(comms.calls) == 1
    assert comms.calls[0] == (MODULE, "usage", ("lead",), "near the limit")
    assert kinds() == [("key", None), ("try", None), ("resolved", None), ("try", 0),
                       ("outcome", 0)]


@pytest.mark.parametrize("code", ["keyring-locked", "keyring-timeout"])
def test_a_keyring_refusal_keeps_the_notice_owed_past_the_bound(clock, comms, code):
    comms.script = [f"failed:{code}"]
    waiting = teller.tell(MODULE, "usage", KEY, "lead", "notice", hold_s=120)
    assert waiting.state == "trying"
    assert waiting.sends[0].code == code
    assert waiting.why == f"failed:{code} said"
    assert len(comms.calls) == 1

    clock.advance(teller.TELL_BOUND_S + 1)
    (waiting,) = teller.retry_told(MODULE)
    assert waiting.state == "trying"
    comms.script = ["sent"]
    (sent,) = teller.retry_told(MODULE)
    assert sent.state == "sent"
    assert teller.retry_told(MODULE) == ()
    assert len(comms.calls) == 3


def test_ten_tells_and_their_retry_each_ask_a_silent_keyring_once(clock, monkeypatch):
    from moxi_comms import _keychain, secrets

    attempts, posts = [], []
    backend = object()
    resolver = secrets.KeychainResolver(backend)

    def request(*_args, **_kwargs):
        attempts.append(clock())
        return ("ok", "token") if len(attempts) > 2 else ("timeout", None)

    def send(_module, _name, _to, notice, **_kwargs):
        try:
            assert resolver.get("notices")["value"] == "token"
        except secrets.KeyringUnavailable as exc:
            return SendResult("failed", refusal=Refusal(exc.code, str(exc)))
        posts.append(notice)
        return SendResult("sent", message_id=notice)

    monkeypatch.setattr(_keychain, "request", request)
    monkeypatch.setattr(secrets, "time", SimpleNamespace(monotonic=clock))
    monkeypatch.setattr(secrets, "_recent_failure", None)
    monkeypatch.setattr(teller, "_send_as", send)
    for index in range(10):
        told = teller.tell(MODULE, "usage", ("pending", str(index)), "lead", str(index))
        assert told.state == "trying"
    assert len(attempts) == 1

    clock.advance(teller.TELL_BOUND_S + 1)
    assert [told.state for told in teller.retry_told(MODULE, hold_s=60)] == ["trying"] * 10
    assert len(attempts) == 2 and posts == []
    assert [told.state for told in teller.retry_told(MODULE)] == ["sent"] * 10
    assert posts == [str(index) for index in range(10)]
    assert teller.retry_told(MODULE) == ()


def test_one_send_to_all_or_one_per_name(clock, comms):
    comms.script = ["sent"]
    teller.tell(MODULE, "usage", ("one",), "lead, boss", "hi")
    assert comms.calls[-1][2] == ("lead", "boss")
    comms.script = ["refused:not-reserved", "sent"]
    told = teller.tell(MODULE, "usage", ("split",), ["lead", "boss"], "hi", split=True)
    assert [c[2] for c in comms.calls[1:]] == [("lead",), ("boss",)]
    assert [s.state for s in told.sends] == ["refused", "sent"]
    assert told.state == "incomplete" and told.reached == ("boss",)
    assert told.sends[0].code == "not-reserved"


def test_recipients_are_named_then_live_then_directors_each_once(clock, comms,
                                                                 monkeypatch):
    monkeypatch.setattr(teller, "_live_agents", lambda: ["boss", "lead@global", "dev@proj"])
    monkeypatch.setattr(teller, "_policy_directors", lambda: ("boss", "chief"))
    told = teller.tell(MODULE, "usage", KEY, "lead", "hi", to_live_agents=True,
                       to_directors=True, split=True)
    assert [s.to for s in told.sends] == [("lead",), ("boss",), ("dev@proj",),
                                          ("chief",)]


def test_queue_owner_is_first_non_expiring_and_de_duplicated(clock, monkeypatch):
    calls = []

    def send(module, name, to, text, *, expires, interrupt):
        calls.append((tuple(to), expires))
        return SendResult("sent", message_id=f"m{len(calls)}",
                          recipients=tuple(Recipient(n, "live") for n in to))

    monkeypatch.setattr(teller, "_send_as", send)
    monkeypatch.setattr(teller, "_queue_owner", lambda: "boss")
    told = teller.tell(MODULE, "usage", KEY, ["lead", "boss@global"], "hi",
                       to_queue_owner=True, expires="2h")
    assert [s.to for s in told.sends] == [("boss",), ("lead",)]
    assert calls == [(("boss",), "never"), (("lead",), "2h")]


@pytest.mark.parametrize("delivery", ["live", "unbound", "held-cold"])
def test_queue_owner_keeps_each_delivery_state(clock, monkeypatch, delivery):
    monkeypatch.setattr(teller, "_queue_owner", lambda: "owner")
    monkeypatch.setattr(teller, "_send_as", lambda *args, **kwargs: SendResult(
        "sent", message_id="m", recipients=(Recipient("owner", delivery),)))
    told = teller.tell(MODULE, "usage", KEY, None, "hi", to_queue_owner=True)
    assert told.sends[0].deliveries == {"owner": delivery}


def test_empty_queue_owner_is_nobody_not_an_argument_error(clock, comms, monkeypatch):
    monkeypatch.setattr(teller, "_queue_owner", lambda: "")
    told = teller.tell(MODULE, "usage", KEY, None, "hi", to_queue_owner=True,
                       why_nobody="no queue owner set")
    assert told.state == "nobody" and told.why == "no queue owner set"
    assert comms.calls == []


def test_no_recipient_is_nobody_and_sends_nothing(clock, comms, monkeypatch):
    monkeypatch.setattr(teller, "_policy_directors", lambda: ())
    told = teller.tell(MODULE, "usage", KEY, None, "hi", to_directors=True,
                       why_nobody="no director set")
    assert told.state == "nobody" and told.why == "no director set"
    assert comms.calls == []


@pytest.mark.parametrize("over", [dict(module="a/b"), dict(key=()), dict(to=None),
                                  dict(hold_s=7200.0), dict(keep_days=0.01),
                                  dict(expires="soon"), dict(fields=[1]),
                                  dict(fields={"x": object()}), dict(bound_s=0)])
def test_arguments_tell_refuses_write_nothing(clock, comms, over):
    args = dict(module=MODULE, name="usage", key=KEY, to="lead", text="hi")
    args.update(over)
    with pytest.raises(ValueError):
        teller.tell(args.pop("module"), args.pop("name"), args.pop("key"), args.pop("to"),
                    args.pop("text"), **args)
    assert lines() == [] and comms.calls == []


# ------------------------------------------------------------------------------- retries

def test_offline_is_retried_by_the_next_retry_told(clock, comms):
    comms.script = ["offline", "sent"]
    told = teller.tell(MODULE, "usage", KEY, "lead", "hi")
    assert told.state == "trying" and told.sends[0].state == "trying"
    clock.advance(60)
    (again,) = teller.retry_told(MODULE)
    assert again.state == "sent" and len(again.sends[0].tries) == 2
    assert teller.retry_told(MODULE) == ()
    assert len(comms.calls) == 2


def test_cache_unread_is_retried_a_refusal_is_not(clock, comms):
    comms.script = ["cache-unread", "refused:credential"]
    teller.tell(MODULE, "usage", KEY, "lead", "hi")
    (again,) = teller.retry_told(MODULE)
    assert again.sends[0].state == "refused" and again.sends[0].code == "credential"
    assert teller.retry_told(MODULE) == ()
    assert len(comms.calls) == 2


def test_unknown_is_final_but_a_sender_error_is_retried(clock, comms):
    comms.script = ["unknown"]
    told = teller.tell(MODULE, "usage", ("u",), "lead", "hi")
    assert told.sends[0].state == "unknown"

    def boom():
        raise RuntimeError("the socket broke")

    comms.script = [boom, "sent"]
    told = teller.tell(MODULE, "usage", ("e",), "lead", "hi")
    assert told.sends[0].state == "trying" and "the socket broke" in told.sends[0].why
    (again,) = teller.retry_told(MODULE)
    assert again.state == "sent" and len(again.sends[0].tries) == 2
    assert len(comms.calls) == 3


def test_name_reserved_is_retried_in_the_hold_only_when_asked(clock, comms):
    comms.script = ["refused:name-reserved"]
    told = teller.tell(MODULE, "console", ("plain",), "lead", "hi", hold_s=30.0)
    assert told.sends[0].state == "refused" and len(comms.calls) == 1
    comms.script = ["refused:name-reserved", "refused:name-reserved", "sent"]
    told = teller.tell(MODULE, "console", ("asked",), "lead", "hi", hold_s=30.0,
                       retry_reserved=True)
    assert told.state == "sent" and len(told.sends[0].tries) == 3


def test_a_hold_that_reaches_the_bound_writes_ended(clock, comms):
    comms.script = ["offline"]
    start = clock()
    told = teller.tell(MODULE, "console", KEY, "lead", "hi", hold_s=30.0, bound_s=30.0)
    send = told.sends[0]
    assert send.state == "unsent" and send.code == "offline"
    assert [round(t.at.timestamp() - start) for t in send.tries] == [0, 2, 6, 14]
    assert kinds()[-1] == ("ended", 0)
    assert told.state == "incomplete"
    assert teller.retry_told(MODULE) == ()


def test_the_bound_holds_across_a_clock_moved_past_it(clock, comms):
    comms.script = ["offline"]
    teller.tell(MODULE, "usage", KEY, "lead", "hi")
    clock.advance(10 * 3600)                 # the wall clock jumps past the bound
    (ended,) = teller.retry_told(MODULE)
    assert ended.sends[0].state == "unsent" and len(comms.calls) == 1
    assert kinds()[-1] == ("ended", 0)


def test_a_prefix_retries_whole_segments_only(clock, comms):
    comms.script = ["offline"]
    teller.tell("rounds", "rounds", ("moxi", "red", "a1"), "lead", "hi")
    teller.tell("rounds", "rounds", ("moxi-notes", "red", "a1"), "lead", "hi")
    comms.script = ["sent"]
    touched = teller.retry_told("rounds", prefix=("moxi",))
    assert [t.key for t in touched] == [("moxi", "red", "a1")]
    states = {t.key: t.state for t in teller.told_records("rounds")}
    assert states == {("moxi", "red", "a1"): "sent", ("moxi-notes", "red", "a1"): "trying"}


def test_a_live_agents_read_offline_is_retried(clock, comms, monkeypatch):
    def offline():
        raise DaemonOffline("no daemon")

    monkeypatch.setattr(teller, "_live_agents", offline)
    told = teller.tell(MODULE, "usage", KEY, None, "hi", to_live_agents=True)
    assert told.state == "trying" and told.sends == () and "no daemon" in told.why
    monkeypatch.setattr(teller, "_live_agents", lambda: ["dev"])
    (again,) = teller.retry_told(MODULE)
    assert again.state == "sent" and again.reached == ("dev",)


@pytest.mark.parametrize("silent", [DaemonNoAnswer, DaemonTimeout])
def test_a_live_agents_read_never_answered_is_retried(clock, comms, monkeypatch, silent):
    reads = []

    def live_agents():
        reads.append(1)
        if len(reads) == 1:
            raise silent("the daemon did not answer")
        return ["dev"]

    monkeypatch.setattr(teller, "_live_agents", live_agents)
    told = teller.tell(MODULE, "usage", KEY, None, "hi", to_live_agents=True)
    assert told.state == "trying" and told.sends == ()
    assert "did not answer" in told.why
    (again,) = teller.retry_told(MODULE)
    assert again.state == "sent" and again.reached == ("dev",)
    assert comms.calls == [(MODULE, "usage", ("dev",), "hi")]


# ------------------------------------------------------------------------------- recheck

def test_recheck_ends_a_send_no_longer_owed(clock, comms):
    comms.script = ["offline"]
    teller.tell("rounds", "rounds", KEY, "lead", "hi")
    seen = []
    (ended,) = teller.retry_told("rounds", recheck=lambda told, fields: (
        seen.append(told.key) or "the owner is green again"))
    assert seen == [KEY]
    assert ended.sends[0].state == "unsent"
    assert ended.sends[0].why == "the owner is green again"
    assert len(comms.calls) == 1


def test_recheck_changes_the_fields_the_try_records(clock, comms):
    comms.script = ["offline", "sent"]
    teller.tell("rounds", "rounds", KEY, "lead", "hi", fields={"member": "a"})

    def reread(told, fields):
        fields["member"] = "b"

    (again,) = teller.retry_told("rounds", recheck=reread)
    assert again.fields == {"member": "b"} and again.state == "sent"


def test_recheck_may_itself_tell(clock, comms):
    comms.script = ["offline", "sent"]
    teller.tell("rounds", "rounds", KEY, "lead", "hi")

    def reread(told, fields):
        teller.tell("rounds", "rounds", ("director", "note"), "boss", "the lead is quiet")

    teller.retry_told("rounds", recheck=reread)
    states = {t.key: t.state for t in teller.told_records("rounds")}
    assert states == {KEY: "sent", ("director", "note"): "sent"}


# ------------------------------------------------------------------------------- ends

def test_a_lock_not_free_raises_before_the_key_line(clock, comms, monkeypatch):
    monkeypatch.setattr(teller, "LOCK_WAIT_S", 0.2)
    lock_path = teller._lock_path(MODULE)
    holder = subprocess.Popen(
        [sys.executable, "-c", textwrap.dedent("""
            import sys, time
            from moxi import files
            with files.lock(sys.argv[1]):
                print("held", flush=True)
                time.sleep(20)
        """), str(lock_path)], stdout=subprocess.PIPE, text=True)
    try:
        assert holder.stdout.readline().strip() == "held"
        with pytest.raises(files.LockTimeout):
            teller.tell(MODULE, "usage", KEY, "lead", "hi")
    finally:
        holder.kill()
        holder.wait(10)
    assert lines() == [] and comms.calls == []


def test_a_record_not_written_raises_before_the_key_line(clock, comms, monkeypatch):
    def refuse(*_a, **_k):
        raise PermissionError("read-only")

    monkeypatch.setattr(files, "append_record", refuse)
    with pytest.raises(OSError):
        teller.tell(MODULE, "usage", KEY, "lead", "hi")
    assert comms.calls == []


def test_a_tell_stopped_after_its_key_line_is_resumed(clock, comms, monkeypatch):
    real = teller._write

    def fail_tries(module, key, seen, line, **kw):
        if line["kind"] == "try":
            raise OSError("disk full")
        return real(module, key, seen, line, **kw)

    monkeypatch.setattr(teller, "_write", fail_tries)
    told = teller.tell(MODULE, "usage", KEY, "lead", "hi")
    assert told.state == "trying" and told.why == "no try recorded"
    monkeypatch.setattr(teller, "_write", real)
    assert teller.retry_told(MODULE) == ()           # younger than SENDING_S: not yet
    clock.advance(teller.SENDING_S + 1)
    (again,) = teller.retry_told(MODULE)
    assert again.state == "sent" and len(comms.calls) == 1


def test_a_crash_during_the_recipients_read_is_resumed(clock, comms, monkeypatch):
    def crash():
        raise Crash()

    monkeypatch.setattr(teller, "_live_agents", crash)
    with pytest.raises(Crash):
        teller.tell(MODULE, "usage", KEY, None, "hi", to_live_agents=True)
    assert kinds() == [("key", None), ("try", None)]
    monkeypatch.setattr(teller, "_live_agents", lambda: ["dev"])
    assert teller.retry_told(MODULE) == ()
    clock.advance(teller.SENDING_S + 1)
    (again,) = teller.retry_told(MODULE)
    assert again.state == "sent"


def test_a_crash_after_resolved_before_the_first_try_is_resumed(clock, comms,
                                                                monkeypatch):
    real = teller._write

    def crash(module, key, seen, line, **kw):
        if line["kind"] == "try" and line["send"] == 0:
            raise Crash()
        return real(module, key, seen, line, **kw)

    monkeypatch.setattr(teller, "_write", crash)
    with pytest.raises(Crash):
        teller.tell(MODULE, "usage", KEY, "lead", "hi")
    monkeypatch.setattr(teller, "_write", real)
    told = teller.told_records(MODULE)[0]
    assert told.sends[0].state == "trying" and told.sends[0].why == "no try recorded"
    clock.advance(teller.SENDING_S + 1)
    (again,) = teller.retry_told(MODULE)
    assert again.state == "sent" and len(comms.calls) == 1


def test_a_crash_between_a_try_and_its_outcome_is_never_sent_again(clock, comms):
    def crash():
        raise Crash()

    comms.script = [crash]
    with pytest.raises(Crash):
        teller.tell(MODULE, "usage", KEY, "lead", "hi")
    assert teller.told_records(MODULE)[0].sends[0].state == "sending"
    clock.advance(teller.SENDING_S + 1)
    assert teller.retry_told(MODULE) == ()
    told = teller.told_records(MODULE)[0]
    assert told.sends[0].state == "unknown" and told.state == "incomplete"
    assert len(comms.calls) == 1


def test_a_post_whose_outcome_line_fails_returns_unknown_and_is_final(clock, comms,
                                                                    monkeypatch):
    real = teller._append_own

    def fail_outcome(module, line):
        if line["kind"] == "outcome":
            raise OSError("disk full")
        real(module, line)

    monkeypatch.setattr(teller, "_append_own", fail_outcome)
    told = teller.tell(MODULE, "usage", KEY, "lead", "hi")
    assert told.sends[0].state == "unknown"
    assert told.sends[0].why == "posted; its outcome could not be recorded"
    monkeypatch.setattr(teller, "_append_own", real)
    assert teller.told_records(MODULE)[0].sends[0].state == "sending"
    clock.advance(teller.SENDING_S + 1)
    assert teller.retry_told(MODULE) == ()
    assert teller.told_records(MODULE)[0].sends[0].state == "unknown"
    assert len(comms.calls) == 1


def test_an_end_that_finds_a_newer_line_writes_nothing(clock, comms, monkeypatch):
    comms.script = ["offline"]
    teller.tell(MODULE, "usage", KEY, "lead", "hi")
    clock.advance(3600 + 1)
    real = teller._snapshot
    raced = []

    def racing(module, key):
        gen = real(module, key)
        if not raced:                 # another caller posts between the read and the end
            raced.append(True)
            teller._append_own(module, teller._new_line("try", key, send=0, n=2, pid=1))
            teller._append_own(module, teller._new_line(
                "outcome", key, send=0, n=2, outcome="sent", code=None, why="",
                message_id="m9", deliveries={"lead": "live"}))
        return gen

    monkeypatch.setattr(teller, "_snapshot", racing)
    assert teller.retry_told(MODULE) == ()
    assert "ended" not in [k for k, _ in kinds()]
    assert teller.told_records(MODULE)[0].state == "sent"


# ------------------------------------------------------------------------------- concurrency

def test_two_threads_of_one_process(clock, comms):
    errors = []

    def worker(n):
        try:
            for i in range(5):
                teller.tell(MODULE, "usage", ("shared", str(i)), "lead", "hi")
                teller.tell(MODULE, "usage", ("own", str(n), str(i)), "lead", "hi")
        except Exception as exc:  # noqa: BLE001  (the test reports any)
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(n,)) for n in range(2)]
    for each in threads:
        each.start()
    for each in threads:
        each.join(60)
    assert errors == []
    shared = [c for c in comms.calls]
    assert len(shared) == 5 + 10
    assert all(t.state == "sent" for t in teller.told_records(MODULE))


CHILD = textwrap.dedent("""
    import json, sys, time
    from moxi_comms import teller
    from moxi_comms.sending import Recipient, SendResult

    log, mode, word, wait_s = sys.argv[1], sys.argv[2], sys.argv[3], float(sys.argv[4])

    def fake(module, name, to, text, *, expires, interrupt):
        with open(log, "a", encoding="utf-8") as fh:
            fh.write(json.dumps([mode, list(to)]) + "\\n")
        time.sleep(wait_s)
        if word == "sent":
            return SendResult("sent", message_id="m",
                              recipients=tuple(Recipient(n, "live") for n in to))
        return SendResult(word)

    teller._send_as = fake
    if mode == "tell":
        told = teller.tell("usage", "usage", ("acme", "limit", "5h"), "lead", "hi")
        print(json.dumps({"already": told.already_told, "state": told.state}))
    else:
        print(json.dumps({"touched": len(teller.retry_told("usage"))}))
""")


def child(tmp_path, mode, word="sent", wait_s=0.5):
    log = tmp_path / "sends.log"
    return subprocess.Popen([sys.executable, "-c", CHILD, str(log), mode, word,
                             str(wait_s)], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True)


def sends_logged(tmp_path):
    log = tmp_path / "sends.log"
    return log.read_text(encoding="utf-8").splitlines() if log.exists() else []


def finish(proc):
    out, err = proc.communicate(timeout=60)
    assert proc.returncode == 0, err
    return json.loads(out)


def test_two_processes_one_key_send_once(tmp_path):
    procs = [child(tmp_path, "tell") for _ in range(2)]
    outs = [finish(proc) for proc in procs]
    assert sorted(out["already"] for out in outs) == [False, True]
    assert len(sends_logged(tmp_path)) == 1


def test_two_processes_retrying_one_send_write_one_try(tmp_path, monkeypatch):
    comms = Comms("offline")
    monkeypatch.setattr(teller, "_send_as", comms)
    teller.tell(MODULE, "usage", KEY, "lead", "hi")
    procs = [child(tmp_path, "retry") for _ in range(2)]
    for proc in procs:
        finish(proc)
    assert len(sends_logged(tmp_path)) == 1
    told = teller.told_records(MODULE)[0]
    assert told.state == "sent" and len(told.sends[0].tries) == 2


def test_a_held_tell_stops_when_another_process_posts(tmp_path, monkeypatch, clock):
    comms = Comms("offline")
    monkeypatch.setattr(teller, "_send_as", comms)

    def wait_while_another_posts(seconds):
        if len(comms.calls) == 1:
            finish(child(tmp_path, "retry", wait_s=0))
        clock.advance(seconds)

    monkeypatch.setattr(teller, "_sleep", wait_while_another_posts)
    told = teller.tell(MODULE, "usage", KEY, "lead", "hi", hold_s=600.0)
    assert len(comms.calls) == 1 and len(sends_logged(tmp_path)) == 1
    assert told.state == "sent" and len(told.sends[0].tries) == 2


def test_a_tell_checks_each_line_it_reads_once(clock, comms, monkeypatch):
    """A tell folds each line of a read once. Counted, not timed: key checks against
    the lines json parsed."""
    path = teller.record_path(MODULE)
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = []
    for n in range(500):
        key = ("queue", str(n), "2026-12-12T13:04:00.000000Z")
        rows += [teller._new_line("key", key, name="console", text="done",
                                  named=["lead"], keep_days=30, bound_s=3600.0),
                 teller._new_line("resolved", key, sends=[["lead"]]),
                 teller._new_line("try", key, send=0, n=1, pid=1),
                 teller._new_line("outcome", key, send=0, n=1, outcome="sent")]
    path.write_text("".join(json.dumps(each) + "\n" for each in rows), encoding="utf-8")
    monkeypatch.setattr(teller, "_queue_owner", lambda: "owner")
    parsed, checks = [], []
    real_loads, real_key = json.loads, teller.as_key
    monkeypatch.setattr(json, "loads", lambda *a, **k: parsed.append(1) or real_loads(*a, **k))
    monkeypatch.setattr(teller, "as_key", lambda key: checks.append(1) or real_key(key))
    told = teller.tell(MODULE, "usage", ("queue", "new"), ["lead"], "hi", split=True,
                       to_queue_owner=True)
    assert told.state == "sent" and len(told.sends) == 2
    assert len(checks) <= len(parsed) + 40, (len(checks), len(parsed))


# ------------------------------------------------------------------------------- held

class HeldComms(Comms):
    """A fake `send_as` that also takes `held`, kept with each call."""

    def __init__(self, *outcomes):
        super().__init__(*outcomes)
        self.held = []

    def __call__(self, module, name, to, text, *, expires, interrupt, held=False):
        self.held.append(held)
        return super().__call__(module, name, to, text, expires=expires,
                                interrupt=interrupt)


@pytest.fixture
def held_comms(monkeypatch):
    fake = HeldComms()
    monkeypatch.setattr(teller, "_send_as", fake)
    places = []
    monkeypatch.setattr(teller, "_session_place", lambda: places[0] if places else None)
    fake.places = places
    return fake


def test_a_held_key_sends_held_mail_and_says_so_on_its_key_line(clock, held_comms):
    told = teller.tell("rounds", "rounds", KEY, "lead", "two are open", held=True,
                       retry_reserved=True)
    assert told.state == "sent" and held_comms.held == [True]
    assert lines("rounds")[0]["held"] is True
    teller.tell("rounds", "rounds", ("other",), "lead", "plain")
    assert held_comms.held == [True, False]
    assert "held" not in lines("rounds")[-5]


def test_held_mail_never_steers(clock, held_comms):
    with pytest.raises(ValueError, match="can't steer"):
        teller.tell("rounds", "rounds", KEY, "lead", "hi", held=True, interrupt=True)
    assert lines("rounds") == []


def test_the_text_is_read_afresh_before_the_first_try_and_kept_with_it(clock, held_comms):
    seen = []

    def reread(told, fields):
        seen.append(told.text)
        return teller.Fresh("one is open")

    told = teller.tell("rounds", "rounds", KEY, "lead", "two are open", held=True,
                       recheck=reread)
    assert told.state == "sent" and told.text == "one is open"
    assert held_comms.calls == [("rounds", "rounds", ("lead",), "one is open")]
    # Before the recipients' read, then before the send, which reads the text kept.
    assert seen == ["two are open", "one is open"]
    # The try that first read the new text keeps it; the next reads it from there.
    assert [each.get("text") for each in lines("rounds") if each["kind"] == "try"] == [
        "one is open", None]


def test_a_held_keys_recheck_runs_before_every_try(clock, held_comms):
    held_comms.script = ["offline", "sent"]
    texts = iter(["three are open", "two are open", "one is open"])
    told = teller.tell("rounds", "rounds", KEY, "lead", "four are open", held=True,
                       recheck=lambda told, fields: teller.Fresh(next(texts)))
    assert told.state == "trying"
    (again,) = teller.retry_told("rounds", recheck=lambda told, fields: teller.Fresh(
        next(texts)))
    assert again.state == "sent" and again.text == "one is open"
    assert [call[3] for call in held_comms.calls] == ["two are open", "one is open"]


def test_an_empty_fresh_text_or_a_reason_sends_nothing(clock, held_comms):
    blank = teller.tell("rounds", "rounds", KEY, "lead", "one is open", held=True,
                        recheck=lambda told, fields: teller.Fresh(" "))
    assert blank.state not in ("sent", "trying") and blank.sends == ()
    assert blank.why == "nothing is left to tell"
    gone = teller.tell("rounds", "rounds", ("b",), "lead", "one is open", held=True,
                       recheck=lambda told, fields: "it was answered")
    assert held_comms.calls == []
    assert gone.state not in ("sent", "trying") and gone.why == "it was answered"


@pytest.mark.parametrize("place", ["inside", "unplaced"])
def test_held_mail_is_tried_only_from_outside_every_session(clock, held_comms, place):
    held_comms.places.append(place)
    asked = []
    told = teller.tell("rounds", "rounds", KEY, "lead", "one is open", held=True,
                       retry_reserved=True,
                       recheck=lambda told, fields: asked.append(1))
    assert told.state == "trying" and held_comms.calls == [] and asked == []
    assert kinds("rounds") == [("key", None)]
    clock.advance(teller.SENDING_S + 1)       # past the wait for the key's own writer
    assert teller.retry_told("rounds") == ()
    assert kinds("rounds") == [("key", None)]
    held_comms.places.clear()
    (sent,) = teller.retry_told("rounds", recheck=lambda told, fields: asked.append(1))
    assert sent.state == "sent" and held_comms.held == [True] and len(asked) == 2
