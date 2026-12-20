"""The teller's record: keys, the lines, the fold into `Told`, the keep and its pruning,
the write rule and the lock. Every record lives under the test's fenced comms home."""

from __future__ import annotations

import json
import threading

import pytest

from moxi import files
from moxi_comms import paths, teller

from conftest import FakeClock

MODULE = "usage"
KEY = ("acme", "limit", "5h")


@pytest.fixture
def clock(monkeypatch):
    now = FakeClock()
    monkeypatch.setattr(teller, "_clock", now)
    return now


def key_line(key=KEY, **over):
    fields = {"name": "usage", "text": "five-hour limit near", "named": ["lead"],
              "to_live_agents": False, "to_directors": False,
              "to_queue_owner": False, "split": False,
              "expires": None, "interrupt": False, "bound_s": 3600.0, "keep_days": 30,
              "retry_reserved": False, "fields": {"window": "5h"}, "why_nobody": ""}
    fields.update(over)
    return teller._new_line("key", key, **fields)


def write(*lines, module=MODULE):
    """Append each line with no rule, as a try's own outcome is written."""
    with teller._held(module) as rec:
        for each in lines:
            rec.append(each)


def one(module=MODULE, key=KEY):
    found = teller.told_records(module, key=key)
    assert len(found) == 1
    return found[0]


# ------------------------------------------------------------------------------- keys

def test_a_bare_string_is_a_key_of_one_segment():
    assert teller.as_key("weekly") == ("weekly",)
    assert teller.as_key(("a", "b:c/d")) == ("a", "b:c/d")


@pytest.mark.parametrize("bad", [(), ["a", "b"], ("a", ""), ("a\nb",), ("a\x7fb",),
                                 ("a\x85b",), ("a", 3), None,
                                 ("x" * 300, "y" * 213)])
def test_the_key_rule_refuses(bad):
    with pytest.raises(ValueError):
        teller.as_key(bad)


def test_a_prefix_selects_whole_leading_segments_only():
    assert teller.selects(("moxi",), ("moxi", "red", "a1b2"))
    assert not teller.selects(("moxi",), ("moxi-notes", "red", "a1b2"))
    assert teller.selects(("moxi", "red"), ("moxi", "red"))
    assert not teller.selects(("moxi", "red", "x"), ("moxi", "red"))


def test_a_module_must_be_a_comms_name():
    for bad in ("", "a/b", "..", ".hidden", None, "a b"):
        with pytest.raises(ValueError):
            teller.check_module(bad)


def test_the_record_lives_in_comms_state():
    assert teller.record_path("usage") == paths.state_dir() / "told" / "usage.jsonl"


# ------------------------------------------------------------------------------- the fold

def test_a_key_line_alone_reads_trying_with_no_try(clock):
    write(key_line())
    told = one()
    assert told.state == "trying"
    assert told.why == "no try recorded"
    assert told.sends == ()
    assert told.key == KEY and told.name == "usage" and told.fields == {"window": "5h"}
    assert told.first_at.tzinfo is not None


def test_a_send_posted_reads_sent_with_whom_it_reached(clock):
    write(key_line(), teller._new_line("resolved", KEY, sends=[["lead", "boss"]]),
          teller._new_line("try", KEY, send=0, n=1, pid=1),
          teller._new_line("outcome", KEY, send=0, n=1, outcome="sent", code=None, why="",
                           message_id="m1", deliveries={"lead": "live", "boss": "unbound"}))
    told = one()
    assert told.state == "sent"
    assert told.reached == ("lead", "boss")
    (send,) = told.sends
    assert send.state == "sent" and send.message_id == "m1" and len(send.tries) == 1
    assert send.deliveries == {"lead": "live", "boss": "unbound"}


def test_a_try_with_no_outcome_reads_sending_then_unknown(clock):
    write(key_line(), teller._new_line("resolved", KEY, sends=[["lead"]]),
          teller._new_line("try", KEY, send=0, n=1, pid=1))
    assert one().sends[0].state == "sending"
    assert one().state == "trying"
    clock.advance(teller.SENDING_S + 1)
    assert one().sends[0].state == "unknown"
    assert one().state == "incomplete"


def test_offline_reads_trying_inside_the_bound_and_unsent_past_it(clock):
    write(key_line(), teller._new_line("resolved", KEY, sends=[["lead"]]),
          teller._new_line("try", KEY, send=0, n=1, pid=1),
          teller._new_line("outcome", KEY, send=0, n=1, outcome="offline", code="offline",
                           why="the daemon is down", message_id=None, deliveries=None))
    assert one().sends[0].state == "trying"
    clock.advance(3600 + 1)
    send = one().sends[0]
    assert send.state == "unsent" and send.code == "offline"
    assert "the daemon is down" in send.why


def test_name_reserved_is_retried_only_when_asked(clock):
    refusal = dict(outcome="refused", code="name-reserved", why="inside a session",
                   message_id=None, deliveries=None)
    write(key_line(), teller._new_line("resolved", KEY, sends=[["lead"]]),
          teller._new_line("try", KEY, send=0, n=1, pid=1),
          teller._new_line("outcome", KEY, send=0, n=1, **refusal))
    assert one().sends[0].state == "refused"
    other = ("acme", "other")
    write(key_line(other, retry_reserved=True),
          teller._new_line("resolved", other, sends=[["lead"]]),
          teller._new_line("try", other, send=0, n=1, pid=1),
          teller._new_line("outcome", other, send=0, n=1, **refusal))
    assert one(key=other).sends[0].state == "trying"


def test_an_ended_send_and_a_refusal_read_incomplete(clock):
    write(key_line(split=True),
          teller._new_line("resolved", KEY, sends=[["lead"], ["boss"]]),
          teller._new_line("try", KEY, send=0, n=1, pid=1),
          teller._new_line("outcome", KEY, send=0, n=1, outcome="refused", code="credential",
                           why="no token", message_id=None, deliveries=None),
          teller._new_line("ended", KEY, send=1, state="unsent", why="no longer owed"))
    told = one()
    assert told.state == "incomplete"
    assert [s.state for s in told.sends] == ["refused", "unsent"]
    assert told.sends[0].code == "credential"


def test_no_recipient_reads_nobody_with_the_callers_words(clock):
    write(key_line(why_nobody="no director set"),
          teller._new_line("resolved", KEY, sends=[]))
    told = one()
    assert told.state == "nobody" and told.why == "no director set"


def test_a_recheck_s_fields_are_the_records(clock):
    write(key_line(), teller._new_line("resolved", KEY, sends=[["lead"]]),
          teller._new_line("try", KEY, send=0, n=1, pid=1, fields={"window": "7d"}))
    assert one().fields == {"window": "7d"}


def test_lines_the_fold_does_not_read_are_skipped(clock):
    write(key_line(), {"v": 2, "kind": "resolved", "key": list(KEY), "at": "x"},
          {"v": 1, "kind": "mystery", "key": list(KEY), "at": teller._stamp(clock())},
          teller._new_line("outcome", ("never", "keyed"), send=0, n=1, outcome="sent"))
    path = teller.record_path(MODULE)
    with open(path, "a", encoding="utf-8") as fh:
        fh.write("[1, 2]\n")
        fh.write('{"v": 1, "kind": "resolved", "key": ["acme"')      # torn last line
    told = one()
    assert told.state == "trying" and told.sends == ()
    assert [t.key for t in teller.told_records(MODULE)] == [KEY]


def test_a_torn_last_line_never_swallows_the_next(clock, monkeypatch):
    from moxi_comms.sending import Recipient, SendResult

    calls = []

    def send_as(module, name, to, text, *, expires, interrupt):
        calls.append(tuple(to))
        return SendResult("sent", message_id="m1",
                          recipients=tuple(Recipient(n, "live") for n in to))

    monkeypatch.setattr(teller, "_send_as", send_as)
    path = teller.record_path(MODULE)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as fh:
        fh.write('{"v": 1, "kind": "key", "key": ["acme"')            # a killed writer
    teller.tell(MODULE, "usage", KEY, "lead", "hi")
    told = one()
    assert told.state == "sent" and told.reached == ("lead",)
    assert [t.outcome for s in told.sends for t in s.tries] == ["sent"]
    assert teller.retry_told(MODULE) == ()
    assert calls == [("lead",)]


def test_a_torn_line_that_cant_be_mended_gets_nothing_appended(clock, monkeypatch):
    calls = []
    monkeypatch.setattr(teller, "_send_as", lambda *a, **k: calls.append(a))
    path = teller.record_path(MODULE)
    path.parent.mkdir(parents=True, exist_ok=True)
    torn = '{"v": 1, "kind": "key", "key": ["acme"'                 # a killed writer
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(torn)

    def refuse(*args, **kwargs):
        raise OSError("the disk said no")

    monkeypatch.setattr(teller.files, "atomic_write", refuse)
    with pytest.raises(OSError):
        teller.tell(MODULE, "usage", KEY, "lead", "hi")
    assert path.read_text(encoding="utf-8") == torn
    assert calls == []


# ------------------------------------------------------------------------------- reads

def test_told_records_selects_by_whole_key_or_prefix_newest_last(clock):
    keys = [("moxi", "red", "a1"), ("moxi-notes", "red", "a1"), ("moxi", "green")]
    for key in keys:
        write(key_line(key))
        clock.advance(1)
    assert [t.key for t in teller.told_records(MODULE)] == keys
    assert [t.key for t in teller.told_records(MODULE, prefix=("moxi",))] == [keys[0],
                                                                                keys[2]]
    assert [t.key for t in teller.told_records(MODULE, key=keys[1])] == [keys[1]]
    assert teller.told_records("nothing-here") == ()


def test_a_newer_key_line_starts_the_key_again(clock):
    write(key_line(), teller._new_line("resolved", KEY, sends=[]))
    clock.advance(31 * 86400)
    write(key_line(text="again"))
    told = one()
    assert told.text == "again" and told.state == "trying"


# ------------------------------------------------------------------------------- keep

def test_a_key_past_its_keep_reads_never_told(clock):
    write(key_line(keep_days=1), teller._new_line("resolved", KEY, sends=[]))
    clock.advance(86400 - 1)
    assert teller.told_records(MODULE)
    clock.advance(2)
    assert teller.told_records(MODULE) == ()


def test_a_write_that_finds_the_first_key_past_its_keep_prunes(clock):
    old, new = ("old",), ("new",)
    write(key_line(old, keep_days=1))
    clock.advance(2 * 86400)
    write(key_line(new))
    path = teller.record_path(MODULE)
    lines = [json.loads(raw) for raw in path.read_text(encoding="utf-8").splitlines()]
    assert [each["key"] for each in lines] == [["new"]]


def test_a_prune_that_fails_leaves_the_file_and_fails_no_write(clock, monkeypatch):
    old, new = ("old",), ("new",)
    write(key_line(old, keep_days=1))
    clock.advance(2 * 86400)

    def refuse(*_args, **_kw):
        raise PermissionError("held open by a reader")

    monkeypatch.setattr(files, "atomic_write", refuse)
    write(key_line(new))
    path = teller.record_path(MODULE)
    lines = [json.loads(raw) for raw in path.read_text(encoding="utf-8").splitlines()]
    assert [each["key"] for each in lines] == [["old"], ["new"]]
    assert [t.key for t in teller.told_records(MODULE)] == [new]


def test_a_kept_first_key_is_not_rewritten(clock, monkeypatch):
    write(key_line(("a",)))
    calls = []
    monkeypatch.setattr(files, "atomic_write", lambda *a, **k: calls.append(a))
    write(key_line(("b",)))
    assert calls == []


# ------------------------------------------------------------------------------- the rule

def test_the_write_rule_writes_only_over_the_line_its_writer_read(clock):
    write(key_line())
    with teller._held(MODULE) as rec:
        seen = teller._mark(rec.generation(KEY, clock()))
    write(teller._new_line("resolved", KEY, sends=[["lead"]]))
    with teller._held(MODULE) as rec:
        assert not rec.write(KEY, seen, teller._new_line("ended", KEY, send=None,
                                                          state="unsent", why="late"))
        fresh = teller._mark(rec.generation(KEY, clock()))
        assert rec.write(KEY, fresh, teller._new_line("try", KEY, send=0, n=1, pid=1))
    assert one().sends[0].state == "sending"


def test_a_key_line_is_written_only_over_no_lines(clock):
    with teller._held(MODULE) as rec:
        assert rec.write(KEY, teller._mark([]), key_line(), durable=True)
        assert not rec.write(KEY, teller._mark([]), key_line())
    assert len(teller.record_path(MODULE).read_text().splitlines()) == 1


def test_threads_of_one_process_queue_for_the_record():
    errors, done = [], []

    def worker(n):
        try:
            for i in range(20):
                with teller._held(MODULE) as rec:
                    rec.append(key_line((f"t{n}", str(i))))
            done.append(n)
        except Exception as exc:  # noqa: BLE001  (the test reports any)
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(n,)) for n in range(4)]
    for each in threads:
        each.start()
    for each in threads:
        each.join(30)
    assert errors == [] and sorted(done) == [0, 1, 2, 3]
    assert len(teller.told_records(MODULE)) == 80


# ------------------------------------------------------------------------------- one fold a hold

def test_the_control_characters_are_unicodes_cc():
    import sys
    import unicodedata

    cc = [c for c in range(sys.maxunicode + 1) if unicodedata.category(chr(c)) == "Cc"]
    matched = [c for c in range(sys.maxunicode + 1) if teller._CONTROL.match(chr(c))]
    assert matched == cc


def _many(count):
    """`count` keys of three lines each, written straight to the file."""
    path = teller.record_path(MODULE)
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = []
    for n in range(count):
        key = ("queue", str(n), "2026-12-12T13:04:00.000000Z")
        rows += [key_line(key), teller._new_line("resolved", key, sends=[["lead"]]),
                 teller._new_line("try", key, send=0, n=1, pid=1)]
    path.write_text("".join(json.dumps(each) + "\n" for each in rows), encoding="utf-8")
    return len(rows)


def test_a_hold_folds_its_record_once_however_many_lines_it_writes(clock, monkeypatch):
    lines = _many(700)
    checks = []
    real = teller.as_key
    monkeypatch.setattr(teller, "as_key", lambda key: checks.append(1) or real(key))
    writes = 20
    with teller._held(MODULE) as rec:
        for n in range(writes):
            key = ("new", str(n))
            assert rec.write(key, teller._mark(rec.generation(key, clock())),
                             key_line(key))
    # Each line read is checked once, and each line written once more. The bound leaves
    # one spare check a write.
    assert len(checks) <= lines + 2 * writes, len(checks)


def _same_fold(rec, module):
    """The hold's index equals a fresh index of the file: its summaries in order and its
    byte counts."""
    with teller._viewed(rec.path):
        pass
    held = teller._index_for(rec.path)
    fresh = teller._Index()
    if rec.path.exists():
        with files.open_onward(rec.path) as onward:
            fresh.refresh(onward)
    now = teller._clock()
    held.expire(now)
    fresh.expire(now)
    assert list(held.sums.items()) == list(fresh.sums.items())
    assert (held.total, held.kept, held.dead) == (fresh.total, fresh.kept, fresh.dead)
    return {key: [each["kind"] for each in rec.generation(key, now)] for key in held.sums}


def test_a_holds_fold_is_what_a_fresh_read_folds(clock, monkeypatch):
    old = ("old",)
    write(key_line(old, keep_days=1), {"v": 2, "kind": "try", "key": ["old"], "at": "x"})
    clock.advance(2 * 86400)
    with teller._held(MODULE) as rec:
        rec.append(key_line())                                    # prunes `old` first
        rec.append({"v": 1, "kind": "mystery", "key": list(KEY),
                    "at": teller._stamp(clock())})
        rec.append(teller._new_line("resolved", KEY, sends=[["lead"]]))
        rec.append(key_line(text="again"))                        # starts KEY again
        rec.append(teller._new_line("try", KEY, send=None, n=1, pid=1))
        folded = _same_fold(rec, MODULE)
        assert folded[KEY] == ["key", "try"]
        assert old not in folded

    real_atomic = teller.files.atomic_write
    real_append = teller.files.append_record
    gone, stay = ("gone",), ("stay",)
    write(key_line(gone, keep_days=1), key_line(stay), module="notes")
    clock.advance(2 * 86400)

    def refuse(*_args, **_kwargs):
        raise OSError("replace refused")

    # The rewrite raises before it replaces the file: the records stay, and the fold
    # is still a fresh fold of them.
    monkeypatch.setattr(teller.files, "atomic_write", refuse)
    with teller._held("notes") as rec:
        rec.append(key_line(("added",)))
        folded = _same_fold(rec, "notes")
        assert gone in folded and ("added",) in folded
    monkeypatch.setattr(teller.files, "atomic_write", real_atomic)

    kept, dropped = ("kept",), ("dropped",)
    write(key_line(dropped, keep_days=1), key_line(kept), module="memory")
    clock.advance(2 * 86400)

    def replace_then_fail(path, data, **kwargs):
        real_atomic(path, data, **kwargs)
        raise OSError("directory flush failed")

    # The replace landed and the flush then raised: the file holds the pruned lines,
    # and the hold's records and fold match it.
    monkeypatch.setattr(teller.files, "atomic_write", replace_then_fail)
    with teller._held("memory") as rec:
        rec.append(key_line(("landed",)))
        folded = _same_fold(rec, "memory")
        assert dropped not in folded and ("landed",) in folded
    path = teller.record_path("memory")
    file_keys = [json.loads(raw)["key"] for raw in path.read_text(encoding="utf-8").splitlines()]
    assert file_keys == [["kept"], ["landed"]]
    monkeypatch.setattr(teller.files, "atomic_write", real_atomic)

    write(key_line(("present",)), module="launcher")

    def fail_append(*_args, **_kwargs):
        raise OSError("the disk said no")

    monkeypatch.setattr(teller.files, "append_record", fail_append)
    with teller._held("launcher") as rec:
        before = _same_fold(rec, "launcher")
        with pytest.raises(OSError):
            rec.append(key_line(("nope",)))
        folded = _same_fold(rec, "launcher")
        assert folded == before and ("nope",) not in folded
    monkeypatch.setattr(teller.files, "append_record", real_append)

    torn = teller.record_path("sessions")
    torn.parent.mkdir(parents=True, exist_ok=True)
    whole = json.dumps(key_line(("whole",))) + "\n"
    body = whole.encode() + b'{"v": 1, "kind": "try"'
    torn.write_bytes(body)
    monkeypatch.setattr(teller.files, "atomic_write", refuse)
    with teller._held("sessions") as rec:
        with pytest.raises(OSError):
            rec.append(key_line(("after",)))
        folded = _same_fold(rec, "sessions")
        assert ("after",) not in folded and ("whole",) in folded
    assert torn.read_bytes() == body
