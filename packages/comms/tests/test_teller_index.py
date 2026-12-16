"""The teller's index of a told log: a call parses the lines written since this process
last read the log and the lines of the keys it answers about, and keeps only numbers
between calls. Cost rows count `json.loads` calls and the bytes read from the told log
through the builtin `open`, never time, and each asserts a floor above zero."""

from __future__ import annotations

import builtins
import gc
import json
import os
import random
import subprocess
import sys
import tracemalloc
import types

import pytest

from moxi import files
from moxi_comms import teller
from moxi_comms.sending import Recipient, SendResult

from conftest import FakeClock

APPEND = ("import sys\n"
          "with open(sys.argv[1], 'ab') as fh:\n"
          "    fh.write(sys.stdin.buffer.read())\n")


@pytest.fixture
def clock(monkeypatch):
    now = FakeClock()
    monkeypatch.setattr(teller, "_clock", now)
    monkeypatch.setattr(teller, "_sleep", now.advance)
    return now


@pytest.fixture
def sent(monkeypatch):
    calls = []

    def send_as(module, name, to, text, *, expires, interrupt):
        calls.append(tuple(to))
        return SendResult("sent", message_id=f"m{len(calls)}",
                          recipients=tuple(Recipient(n, "live") for n in to))

    monkeypatch.setattr(teller, "_send_as", send_as)
    monkeypatch.setattr(teller, "_heads_up_name", lambda: "watcher")
    return calls


class _Counted:
    """A file object the builtin `open` returned for the told log, counting what its
    `read` and `readline` return."""

    def __init__(self, fh, seam):
        self._fh = fh
        self._seam = seam

    def read(self, *args):
        data = self._fh.read(*args)
        self._seam.bytes += len(data)
        return data

    def readline(self, *args):
        data = self._fh.readline(*args)
        self._seam.bytes += len(data)
        return data

    def __getattr__(self, name):
        return getattr(self._fh, name)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self._fh.close()


class Seam:
    """The two seams every cost row counts through: `json.loads` calls, and the bytes
    read from `path` through file objects the builtin `open` returned."""

    def __init__(self, monkeypatch):
        self.target = None
        self.handles = []
        self.reset()
        real_loads, real_open = json.loads, builtins.open

        def loads(*args, **kwargs):
            self.loads += 1
            return real_loads(*args, **kwargs)

        def opener(file, *args, **kwargs):
            fh = real_open(file, *args, **kwargs)
            if (self.target is not None and isinstance(file, (str, os.PathLike))
                    and os.path.abspath(file) == self.target):
                fh = _Counted(fh, self)
                self.handles.append(fh)
            return fh

        monkeypatch.setattr(json, "loads", loads)
        monkeypatch.setattr(builtins, "open", opener)

    def watch(self, path):
        self.target = os.path.abspath(path)
        self.reset()

    def reset(self):
        self.loads = 0
        self.bytes = 0


@pytest.fixture
def seam(monkeypatch):
    return Seam(monkeypatch)


def settled_rows(key, text="done", **head):
    return [teller._new_line("key", key, name="console", text=text, named=["lead"],
                             keep_days=head.pop("keep_days", 30), bound_s=3600.0, **head),
            teller._new_line("resolved", key, sends=[["lead"]]),
            teller._new_line("try", key, send=0, n=1, pid=1),
            teller._new_line("outcome", key, send=0, n=1, outcome="sent",
                             deliveries={"lead": "live"})]


def dumped(rows) -> bytes:
    return "".join(json.dumps(each) + "\n" for each in rows).encode()


def fill(module, count, *, text="done", extra=()):
    """`count` settled keys of four lines each, then `extra`, written straight to the
    file; its path and its longest line."""
    path = teller.record_path(module)
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = [row for n in range(count) for row in settled_rows(("queue", f"{n:05}"), text)]
    data = dumped([*rows, *extra])
    path.write_bytes(data)
    return path, max(len(raw) for raw in data.splitlines(keepends=True))


def floor(seam, longest):
    assert seam.loads >= 1 and seam.bytes >= longest


def append_from_another_process(path, data: bytes):
    subprocess.run([sys.executable, "-c", APPEND, str(path)], input=data, check=True,
                   timeout=60)


def fresh_index(path):
    fresh = teller._Index()
    with files.open_onward(path) as onward:
        fresh.refresh(onward)
    return fresh


def same_as_fresh(module):
    """The long-lived index and its answers equal a fresh index's of the file."""
    path = teller.record_path(module)
    answers = teller.told_records(module)
    held, fresh = teller._index_for(path), fresh_index(path)
    now = teller._clock()
    held.expire(now)
    fresh.expire(now)
    assert list(held.sums.items()) == list(fresh.sums.items())
    assert (held.total, held.kept, held.dead) == (fresh.total, fresh.kept, fresh.dead)
    teller._drop(path)
    assert teller.told_records(module) == answers
    return answers


def write(module, *lines):
    with teller._held(module) as rec:
        for each in lines:
            rec.append(each)


# ------------------------------------------------------------------------------- T1

def test_a_tells_cost_does_not_grow_with_the_logs_age(clock, sent, seam):
    costs = []
    for module, count in (("young", 200), ("old", 5000)):
        path, longest = fill(module, count)
        teller.told_records(module)
        seam.watch(path)
        told = teller.tell(module, "console", ("new",), "lead", "hi")
        assert told.state == "sent"
        floor(seam, longest)
        costs.append((seam.loads, seam.bytes, longest))
    (loads_a, bytes_a, longest), (loads_b, bytes_b, _) = costs
    assert loads_a == loads_b
    assert abs(bytes_a - bytes_b) <= longest


# ------------------------------------------------------------------------------- T2

def _random_lines(rng, now, keys):
    out = []
    for _ in range(rng.randint(3, 7)):
        key = list(rng.choice(keys))
        at = teller._stamp(now + rng.choice([0, 60, 3600, 1.5 * 86400]))
        kind = rng.choice(["key", "resolved", "try", "outcome", "ended", "v2", "junk"])
        if kind == "key":
            line = {"v": 1, "kind": "key", "key": key, "at": at, "name": "n", "text": "t",
                    "named": ["lead"], "keep_days": rng.choice([1, 30]), "bound_s": 3600.0}
        elif kind == "resolved":
            line = {"v": 1, "kind": "resolved", "key": key, "at": at, "sends": [["lead"]]}
        elif kind == "try":
            line = {"v": 1, "kind": "try", "key": key, "at": at, "send": 0, "n": 1}
        elif kind == "outcome":
            line = {"v": 1, "kind": "outcome", "key": key, "at": at, "send": 0, "n": 1,
                    "outcome": rng.choice(["sent", "offline"])}
        elif kind == "ended":
            line = {"v": 1, "kind": "ended", "key": key, "at": at, "send": 0, "why": "w"}
        elif kind == "v2":
            line = {"v": 2, "kind": "try", "key": key, "at": at}
        else:
            out.append(b"[1, 2]\n")
            continue
        out.append(json.dumps(line).encode() + b"\n")
    return b"".join(out)


def test_the_tail_fold_and_the_full_fold_agree(clock, sent):
    rng = random.Random(20261213)
    module = "agree"
    keys = [("k", str(n)) for n in range(5)]
    path = teller.record_path(module)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"")
    for step in range(9):
        clock.advance(rng.choice([1, 3600, 86400]))
        data = _random_lines(rng, clock(), keys)
        if step % 3 == 0:
            append_from_another_process(path, data)
        elif step % 3 == 1:
            whole, torn = data[:-9], data[-9:]
            with open(path, "ab") as fh:
                fh.write(whole)
            same_as_fresh(module)
            with open(path, "ab") as fh:
                fh.write(torn)
        else:
            with open(path, "ab") as fh:
                fh.write(b'{"v": 1, "kind"')                # torn, then mended
            same_as_fresh(module)
            clock.advance(2 * 86400)                         # keys expire: a rewrite
            write(module, teller._new_line("key", ("w", str(step)), name="n", text="t",
                                           named=["lead"], keep_days=30, bound_s=3600.0))
        same_as_fresh(module)


def test_a_back_dated_tail_line_revives_an_expired_summary(clock):
    module, key = "revived", ("queue", "revived")
    path = teller.record_path(module)
    path.parent.mkdir(parents=True, exist_ok=True)
    started = clock()
    path.write_bytes(dumped(settled_rows(key, keep_days=1)[:2]))
    assert teller.told_records(module, key=key)
    held = teller._index_for(path)

    clock.advance(1.5 * 86400)
    held.expire(clock())
    assert held.sums[key].counted_dead

    line = teller._new_line("try", key, send=0, n=1, pid=1)
    line["at"] = teller._stamp(started + 0.75 * 86400)
    with open(path, "ab") as fh:
        fh.write(dumped([line]))
    assert teller.told_records(module, key=key)

    fresh = fresh_index(path)
    held.expire(clock())
    fresh.expire(clock())
    assert held.sums[key] == fresh.sums[key]
    assert (held.total, held.kept, held.dead) == (fresh.total, fresh.kept, fresh.dead)


# ------------------------------------------------------------------------------- T3 to T5, T8

def _full_read_after(module, path, seam, change):
    fill(module, 40)
    assert len(teller.told_records(module)) == 40
    change(path)
    seam.watch(path)
    teller.told_records(module, key=("absent",))
    return seam.loads, path.read_bytes().count(b"\n")


def test_a_replace_by_another_process_gives_a_full_read(clock, seam):
    def replace(path):
        files.atomic_write(path, dumped(settled_rows(("other",))))
        with open(path, "ab") as fh:
            fh.write(dumped(settled_rows(("more",))) * 20)
    loads, lines = _full_read_after("replace", teller.record_path("replace"), seam,
                                    replace)
    assert loads == lines
    assert [t.key for t in teller.told_records("replace")] == [("other",), ("more",)]


def test_a_replace_with_no_file_id_is_caught_by_the_tail_check(clock, seam, monkeypatch):
    real_fstat = os.fstat

    def no_ino(fd):
        st = real_fstat(fd)
        return types.SimpleNamespace(st_dev=st.st_dev, st_ino=0, st_size=st.st_size)

    monkeypatch.setattr(files.os, "fstat", no_ino)

    def drop_one(path):
        lines = path.read_bytes().splitlines(keepends=True)
        del lines[-6]                                      # past the head, before the end
        files.atomic_write(path, b"".join(lines))
        with open(path, "ab") as fh:
            fh.write(dumped(settled_rows(("late",))) * 3)
    path = teller.record_path("noid")
    loads, lines = _full_read_after("noid", path, seam, drop_one)
    assert loads == lines


def test_a_shrunk_or_removed_log_reads_whole_or_empty(clock, seam):
    path = teller.record_path("shrink")

    def shrink(path):
        path.write_bytes(dumped(settled_rows(("queue", "00000"))))
    loads, lines = _full_read_after("shrink", path, seam, shrink)
    assert loads == lines == 4
    assert [t.key for t in teller.told_records("shrink")] == [("queue", "00000")]
    path.unlink()
    assert teller.told_records("shrink") == ()
    assert not path.exists()


def test_a_same_size_edit_of_the_last_read_line_gives_a_full_read(clock, seam):
    def edit(path):
        data = path.read_bytes()
        assert data.endswith(b'"outcome": "sent", "deliveries": {"lead": "live"}}\n')
        path.write_bytes(data[:-40] + data[-40:].replace(b'"live"', b'"cold"'))
    path = teller.record_path("edit")
    loads, lines = _full_read_after("edit", path, seam, edit)
    assert loads == lines
    told = teller.told_records("edit", key=("queue", "00039"))[0]
    assert told.sends[0].deliveries == {"lead": "cold"}


# ------------------------------------------------------------------------------- T6, T7

def test_an_append_by_another_process_is_read_by_a_tail_read(clock, seam):
    module, key = "tail", ("queue", "00007")
    path, _ = fill(module, 100)
    teller.told_records(module)
    line = teller._new_line("ended", key, send=0, state="unsent", why="w")
    append_from_another_process(path, dumped([line]))
    seam.watch(path)
    told = teller.told_records(module, key=key)[0]
    assert told.sends[0].state == "unsent"
    assert 1 <= seam.loads <= 2 * 5 + 1                  # the new line and the key's own
    assert len(teller._index_for(path).heap) == 100      # one entry per generation
    with teller._held(module) as rec:
        seen = teller._mark(rec.generation(key, clock()))
        append_from_another_process(path, dumped([teller._new_line(
            "try", key, send=0, n=2, pid=1)]))
        assert not rec.write(key, seen, line)


def test_a_torn_line_waits_for_its_writer_and_a_mend_ends_it(clock, sent):
    module, key = "torn", ("queue", "00001")
    path, _ = fill(module, 3)
    teller.told_records(module)
    position = teller._index_for(path).mark.position
    whole = dumped([teller._new_line("ended", key, send=0, state="unsent", why="w")])
    with open(path, "ab") as fh:
        fh.write(whole[:20])
    assert teller.told_records(module, key=key)[0].sends[0].state == "sent"
    assert teller._index_for(path).mark.position == position
    with open(path, "ab") as fh:
        fh.write(whole[20:])
    assert teller.told_records(module, key=key)[0].sends[0].state == "unsent"
    with open(path, "ab") as fh:
        fh.write(whole[:20])
    told = teller.tell(module, "console", ("after",), "lead", "hi")
    assert told.state == "sent"
    assert teller.told_records(module, key=("after",))[0].state == "sent"
    same_as_fresh(module)


# ------------------------------------------------------------------------------- T9

def test_a_line_after_its_keep_starts_nothing(clock, sent):
    module, key = "late", ("queue", "late")
    write(module, *settled_rows(key, keep_days=1)[:2])
    clock.advance(1.5 * 86400)
    path = teller.record_path(module)
    with open(path, "ab") as fh:
        fh.write(dumped([teller._new_line("try", key, send=0, n=1, pid=1)]))
    assert teller.told_records(module) == ()
    teller._drop(path)
    assert teller.told_records(module) == ()
    told = teller.tell(module, "console", key, "lead", "again")
    assert not told.already_told and told.text == "again"
    teller._drop(path)
    assert [t.text for t in teller.told_records(module)] == ["again"]


# ------------------------------------------------------------------------------- T10

def test_the_rewrite_waits_for_a_quarter_dead(clock, monkeypatch):
    real_atomic = files.atomic_write
    calls = []

    def counted(path, data, **kwargs):
        calls.append(path)
        real_atomic(path, data, **kwargs)

    monkeypatch.setattr(teller.files, "atomic_write", counted)
    path = teller.record_path("trigger")
    write("trigger", *settled_rows(("a",)))                     # a new file
    path.write_bytes(b"")
    write("trigger", *settled_rows(("a",)))                     # an empty file
    write("trigger", *settled_rows(("b",)))                     # wholly kept
    assert calls == []
    path.write_bytes(b"")
    short = [("s", str(n)) for n in range(4)]
    write("trigger", *settled_rows(short[0], keep_days=1),
          *[row for key in short[1:] for row in settled_rows(key, keep_days=3)])
    kept = [("k", str(n)) for n in range(10)]
    write("trigger", *[row for key in kept for row in settled_rows(key)])
    unread = {"v": 2, "kind": "try", "key": ["k", "9"], "at": "x"}
    late = teller._new_line("try", short[0], send=0, n=2, pid=1)
    clock.advance(2 * 86400)
    late["at"] = teller._stamp(clock())
    with open(path, "ab") as fh:
        fh.write(dumped([unread, late]) + b"[1, 2]\n")
    write("trigger", *settled_rows(("c",)))                     # dead under a quarter
    assert calls == []
    clock.advance(2 * 86400)

    def refuse(*_args, **_kwargs):
        calls.append("failed")
        raise OSError("replace refused")

    monkeypatch.setattr(teller.files, "atomic_write", refuse)
    before = path.read_bytes()
    write("trigger", *settled_rows(("d",)))
    assert calls == ["failed"]
    after = path.read_bytes()
    assert after.startswith(before)
    assert [json.loads(raw) for raw in after[len(before):].splitlines()] == settled_rows(
        ("d",))
    monkeypatch.setattr(teller.files, "atomic_write", counted)
    write("trigger", *settled_rows(("e",)))                     # tried again
    assert calls == ["failed", path]
    expected = [row for key in kept for row in settled_rows(key)]
    got = [json.loads(raw) for raw in path.read_bytes().splitlines()]
    keys = [tuple(each["key"]) for each in got]
    assert keys == ([tuple(r["key"]) for r in expected] + [("k", "9")]
                    + [("c",)] * 4 + [("d",)] * 4 + [("e",)] * 4)
    assert got[40] == unread


# ------------------------------------------------------------------------------- T11

def test_a_dot_one_beside_the_log_reads_both_whole(clock, seam):
    path, _ = fill("rolled", 5)
    older = path.with_name(path.name + ".1")
    older.write_bytes(dumped(settled_rows(("older",))))
    want = files.read_records(path)
    seam.watch(path)
    for _ in range(2):
        seam.reset()
        found = teller.told_records("rolled")
        assert seam.loads == len(want)
    now = clock()
    assert found == tuple(teller._told("rolled", gen, now)
                          for gen in teller._generations(want).values())
    assert found[0].key == ("older",)


# ------------------------------------------------------------------------------- T12, T13

def test_an_append_reads_the_same_bytes_on_any_log(clock, seam):
    costs = []
    for module, count in (("young", 200), ("old", 5000)):
        path, longest = fill(module, count)
        with teller._held(module) as rec:
            rec.generation(("new",), clock())
            seam.watch(path)
            rec.append(settled_rows(("new",))[0])
            floor(seam, longest)
            costs.append((seam.loads, seam.bytes, longest))
    (loads_a, bytes_a, longest), (loads_b, bytes_b, _) = costs
    assert loads_a == loads_b
    assert abs(bytes_a - bytes_b) <= longest


def test_one_keys_read_costs_the_same_on_any_log(clock, seam):
    costs = []
    for module, count in (("young", 200), ("old", 5000)):
        path, longest = fill(module, count)
        teller.told_records(module)
        seam.watch(path)
        assert teller.told_records(module, key=("queue", "00100"))
        floor(seam, longest)
        costs.append((seam.loads, seam.bytes))
    assert costs[0] == costs[1]


# ------------------------------------------------------------------------------- T14

def _open_keys():
    flight, retried, owed = ("open", "flight"), ("open", "retried"), ("open", "owed")
    rows = settled_rows(flight)[:3]
    rows += settled_rows(retried)[:3] + [teller._new_line(
        "outcome", retried, send=0, n=1, outcome="offline", code="offline")]
    rows += settled_rows(owed, heads_up="subject")[:3] + [teller._new_line(
        "outcome", owed, send=0, n=1, outcome="sent",
        deliveries={teller._as_comms_reads("lead"): "held-cold"})]
    return retried, rows


def test_retry_told_reads_only_the_keys_that_owe(clock, sent, seam):
    costs = []
    for module, count in (("young", 200), ("old", 5000)):
        retried, rows = _open_keys()
        path, longest = fill(module, count, extra=rows)
        teller.told_records(module, key=("absent",))
        seam.watch(path)
        got = teller.retry_told(module)
        floor(seam, longest)
        costs.append(seam.loads)
        now = clock()
        gens = teller._generations(files.read_records(path))
        assert got == (teller._told(module, gens[retried], now),)
        assert got[0].state == "sent"
        assert ("open", "owed", "heads-up", "lead") in gens
    assert costs[0] == costs[1]


def _random_gen(rng, now):
    key = ["p"]
    gen = [{"v": 1, "kind": "key", "key": key, "at": teller._stamp(now), "named": ["a"],
            "bound_s": 3600.0, "retry_reserved": rng.random() < 0.3}]
    later = now
    if rng.random() < 0.3:
        for n in range(rng.randint(0, 2)):
            later += rng.choice([1, 200])
            gen.append({"v": 1, "kind": "try", "key": key, "at": teller._stamp(later),
                        "send": None, "n": n + 1})
            if rng.random() < 0.6:
                gen.append({"v": 1, "kind": "outcome", "key": key, "send": None,
                            "at": teller._stamp(later), "n": n + 1,
                            "outcome": rng.choice(["offline", "error", "sent"])})
        if rng.random() < 0.4:
            gen.append({"v": 1, "kind": "ended", "key": key, "send": None,
                        "at": teller._stamp(later)})
        return gen
    sends = rng.randint(0, 3)
    gen.append({"v": 1, "kind": "resolved", "key": key, "at": teller._stamp(now),
                "sends": [["a"]] * sends})
    for index in range(sends):
        for n in range(rng.randint(0, 2)):
            later += rng.choice([1, 200])
            gen.append({"v": 1, "kind": "try", "key": key, "at": teller._stamp(later),
                        "send": index, "n": n + 1})
            if rng.random() < 0.7:
                gen.append({"v": 1, "kind": "outcome", "key": key, "send": index,
                            "at": teller._stamp(later), "n": n + 1,
                            "outcome": rng.choice(["sent", "offline", "error",
                                                   teller._REFUSED_OUTCOMES[0], "unknown",
                                                   "cache-unread"]),
                            "code": rng.choice([None, teller.NAME_RESERVED])})
        if rng.random() < 0.3:
            gen.append({"v": 1, "kind": "ended", "key": key, "send": index,
                        "at": teller._stamp(later)})
    return gen


def test_a_settled_key_owes_nothing_at_any_later_time():
    rng = random.Random(7)
    now = 1_800_000_000.0
    settled = 0
    for _ in range(3000):
        fold = teller._fold_lines(_random_gen(rng, now))
        if not teller._settled(fold):
            continue
        settled += 1
        for at in (now + 500, now + 500 + teller.SENDING_S, now + 3600 * 2):
            assert teller._next_step(fold, at, [], set()) is None
    assert settled > 300


# ------------------------------------------------------------------------------- T15, T16

def _held_bytes(module):
    gc.collect()
    tracemalloc.start()
    try:
        before = tracemalloc.get_traced_memory()[0]
        teller.told_records(module, key=("absent",))
        gc.collect()
        return tracemalloc.get_traced_memory()[0] - before
    finally:
        tracemalloc.stop()


def test_the_index_keeps_no_lines_text(clock):
    fill("short", 2000)
    fill("long", 2000, text="done " * 200)
    short, long = _held_bytes("short"), _held_bytes("long")
    assert short >= 2000 * 100 and long >= 2000 * 100
    assert abs(short - long) < 0.1 * short, (short, long)


def test_nothing_handed_out_is_shared(clock):
    key = ("shared",)
    write("shared", teller._new_line("key", key, name="n", text="t", named=["lead"],
                                     keep_days=30, bound_s=3600.0,
                                     fields={"window": {"h": 5}}),
          *settled_rows(key)[1:])
    first = teller.told_records("shared")[0]
    first.fields["window"]["h"] = 6
    first.sends[0].deliveries["lead"] = "gone"
    again = teller.told_records("shared")[0]
    assert again.fields == {"window": {"h": 5}}
    assert again.sends[0].deliveries == {"lead": "live"}


# ------------------------------------------------------------------------------- T29

def test_a_hold_writes_with_none_of_its_read_handles_open(clock, seam, monkeypatch):
    real_atomic, real_append = files.atomic_write, files.append_record
    ran = []

    def wrap_write(name, real):
        def wrapped(*args, **kwargs):
            assert all(each.closed for each in seam.handles), name
            ran.append(name)
            return real(*args, **kwargs)
        return wrapped

    monkeypatch.setattr(teller.files, "atomic_write", wrap_write("atomic_write", real_atomic))
    monkeypatch.setattr(teller.files, "append_record",
                        wrap_write("append_record", real_append))
    path, _ = fill("handles", 3)
    seam.watch(path)
    with open(path, "ab") as fh:
        fh.write(b'{"v": 1')                                  # torn: the hold mends
    write("handles", *settled_rows(("one",), keep_days=1))
    clock.advance(2 * 86400)
    write("handles", *settled_rows(("two",)))                 # dead: the hold rewrites
    assert ran.count("atomic_write") == 2 and ran.count("append_record") == 8
    assert seam.handles
