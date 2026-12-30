"""The page server's digest of the call log: each file read once, then what was appended."""

from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace

from moxi_connector import calllog
from moxi_connector import uipagedigest as dg

#: 2026-12-01T10:00:00Z.
START = 1_764_583_200.0
DAY = calllog.day(START)


def line(t: float, **row) -> bytes:
    return (json.dumps({"at": calllog.stamp(t), **row}) + "\n").encode()


def call(t: float, request: str, **extra) -> bytes:
    return line(t, kind="request", request=request, route="mcp", status=200, grant="g1",
                tool="send", provider="comms", **extra)


def stranger(t: float, status: int = 401, route: str = "mcp", **extra) -> bytes:
    return line(t, kind="request", request="r", route=route, status=status, grant=None,
                **extra)


def write(log_dir: Path, name: str, *chunks: bytes, mode: str = "ab") -> Path:
    path = log_dir / f"{name}.jsonl"
    with path.open(mode) as fh:
        for chunk in chunks:
            fh.write(chunk)
    return path


def test_a_first_read_keeps_what_the_reads_need(tmp_path):
    write(tmp_path, DAY,
          call(START, "a"),
          line(START + 1, kind="tool-error", request="a", tool="send", error="Boom"),
          line(START + 2, kind="request", request="b", route="mcp", status=200, grant="g1",
               tool=None),                                   # a list, not a tool call
          stranger(START + 3),
          stranger(START + 4, refused_why="expired"),
          stranger(START + 5, status=400, route="token"),
          line(START + 60, kind="summary", **{"class": "mcp-401"}, count=7, per="minute",
               since=calllog.stamp(START)),
          line(START + 3700, kind="summary", **{"class": "mcp-401"}, count=50, per="hour",
               since=calllog.stamp(START)),
          line(START + 6, kind="register", client=None, client_name="App", kept=0,
               dropped=["https://x.example/cb"]),
          line(START + 7, kind="code-burned", misses=20, dropped=["phone"]),
          line(START + 8, kind="check", url="https://a.example/mcp", passed=False,
               unsigned_status=200),
          line(START + 9, kind="check", url="https://a.example/mcp", passed=True,
               unsigned_status=401),
          line(START + 10, kind="check", url="https://b.example/mcp", passed=True,
               unsigned_status=401),
          line(START + 11, kind="origin-changed", url="https://b.example/mcp"))
    got = dg.Digest(tmp_path).refresh()
    assert list(got) == [DAY]
    day = got[DAY]
    assert [t for t, _ in day.calls] == [START]
    assert day.errors == {"a"}
    minute = int(START // 60)
    assert day.minutes[("mcp-401", minute)] == 1 + 7
    assert day.minutes[("mcp-401-expired", minute)] == 1
    assert day.minutes[("token-400", minute)] == 1
    assert day.minutes[("register", minute)] == 1
    assert day.hours == {("mcp-401", int(START // 3600) * 3600): 50}
    assert [r["kind"] for _, r in day.events] == ["register", "code-burned"]
    assert day.events[1][1]["dropped"] == ["phone"]
    assert {url: r["passed"] for url, (_, r) in day.checks.items()} == {
        "https://a.example/mcp": True, "https://b.example/mcp": True}
    assert day.unsigned_refused == [START + 9, START + 10]


def test_the_rows_of_a_call_are_read_again_at_their_offsets(tmp_path):
    write(tmp_path, DAY, stranger(START), call(START + 1, "a", ms=12.5), call(START + 2, "b"))
    digest = dg.Digest(tmp_path)
    day = digest.refresh()[DAY]
    rows = digest.lines(day, [at for _, at in day.calls])
    assert [r["request"] for r in rows] == ["a", "b"]
    assert rows[0]["ms"] == 12.5


def test_a_second_read_takes_only_what_was_appended(tmp_path, monkeypatch):
    path = write(tmp_path, DAY, call(START, "a"), call(START + 1, "b"))
    digest = dg.Digest(tmp_path)
    digest.refresh()
    taken = []
    real = dg.Day.take
    monkeypatch.setattr(dg.Day, "take", lambda self, raw, at: (taken.append(raw),
                                                              real(self, raw, at)))
    digest.refresh()
    assert taken == []                           # nothing new: no line read
    write(tmp_path, DAY, call(START + 2, "c"))
    day = digest.refresh()[DAY]
    assert [json.loads(raw)["request"] for raw in taken] == ["c"]
    assert len(day.calls) == 3 and day.offset == path.stat().st_size


def test_a_warm_refresh_opens_only_today_and_yesterday(tmp_path, monkeypatch):
    monkeypatch.setattr(dg, "time", SimpleNamespace(time=lambda: START))
    names = [calllog.day(START - back * 86_400) for back in range(4)]
    for name in names:
        write(tmp_path, name, call(START, "a"))
    digest = dg.Digest(tmp_path)
    digest.refresh()
    opened = []
    real = Path.open

    def tracked(self, *args, **kwargs):
        opened.append(self.stem)
        return real(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", tracked)
    assert set(digest.refresh()) == set(names)
    assert opened == [names[1], names[0]]


def test_an_older_file_with_a_new_mtime_is_read_again_even_at_the_same_size(tmp_path):
    path = write(tmp_path, DAY, call(START, "a"))
    digest = dg.Digest(tmp_path)
    before = digest.refresh()[DAY]
    stat = path.stat()
    other = tmp_path / "other"
    other.write_bytes(call(START, "b"))
    os.utime(other, ns=(stat.st_atime_ns, stat.st_mtime_ns + 2_000_000_000))
    other.replace(path)
    after = digest.refresh()[DAY]
    assert after is not before and after.offset == before.offset
    assert digest.lines(after, [0])[0]["request"] == "b"


def test_a_half_written_line_is_read_whole_next_time(tmp_path):
    whole = call(START + 1, "b")
    write(tmp_path, DAY, call(START, "a"), whole[:20])
    digest = dg.Digest(tmp_path)
    day = digest.refresh()[DAY]
    assert len(day.calls) == 1
    write(tmp_path, DAY, whole[20:])
    day = digest.refresh()[DAY]
    assert len(day.calls) == 2
    assert [r["request"] for r in digest.lines(day, [at for _, at in day.calls])] == ["a", "b"]


def test_a_bad_line_is_skipped(tmp_path):
    write(tmp_path, DAY, b"not json\n", b"[1, 2]\n", line(START, kind="request"
                                                          )[:-1] + b"}\n",
          json.dumps({"kind": "request", "grant": "g", "tool": "t"}).encode() + b"\n",
          call(START, "a"))
    day = dg.Digest(tmp_path).refresh()[DAY]
    assert len(day.calls) == 1


def test_a_file_that_shrank_or_was_replaced_is_read_again_from_the_start(tmp_path):
    path = write(tmp_path, DAY, call(START, "a"), call(START + 1, "b"))
    digest = dg.Digest(tmp_path)
    assert len(digest.refresh()[DAY].calls) == 2
    write(tmp_path, DAY, call(START + 2, "c"), mode="wb")       # shrank
    day = digest.refresh()[DAY]
    assert len(day.calls) == 1
    assert digest.lines(day, [at for _, at in day.calls])[0]["request"] == "c"
    other = tmp_path / "other"
    other.write_bytes(call(START, "x") + call(START + 1, "y") + call(START + 2, "z")
                      + stranger(START + 3))
    os.replace(other, path)                                  # replaced, and longer
    day = digest.refresh()[DAY]
    assert [r["request"] for r in digest.lines(day, [at for _, at in day.calls])] == [
        "x", "y", "z"]


def test_a_pruned_file_can_be_deleted_between_two_reads_and_is_dropped(tmp_path):
    older = calllog.day(START - 86_400)
    gone = write(tmp_path, older, call(START - 86_400, "old"))
    write(tmp_path, DAY, call(START, "a"))
    digest = dg.Digest(tmp_path)
    days = digest.refresh()
    assert list(days) == [older, DAY]
    os.unlink(gone)                                          # fails on Windows if held open
    assert not gone.exists()
    assert list(digest.refresh()) == [DAY]
    assert digest.lines(days[older], [0]) is None


def test_no_file_is_held_open_after_a_read(tmp_path, monkeypatch):
    write(tmp_path, DAY, call(START, "a"))
    write(tmp_path, calllog.day(START - 86_400), call(START - 86_400, "b"))
    opened = []
    real = Path.open

    def tracked(self, *args, **kwargs):
        handle = real(self, *args, **kwargs)
        opened.append(handle)
        return handle

    monkeypatch.setattr(Path, "open", tracked)
    digest = dg.Digest(tmp_path)
    day = digest.refresh()[DAY]
    digest.lines(day, [0])
    assert len(opened) == 3 and all(handle.closed for handle in opened)


def test_a_calls_dir_that_isnt_there_holds_no_day(tmp_path):
    assert dg.Digest(tmp_path / "none").refresh() == {}


def test_only_day_files_are_read(tmp_path):
    write(tmp_path, DAY, call(START, "a"))
    (tmp_path / "notes.jsonl").write_bytes(call(START, "b"))
    (tmp_path / f"{DAY}.jsonl.tmp").write_bytes(call(START, "c"))
    assert list(dg.Digest(tmp_path).refresh()) == [DAY]


def test_a_chunk_boundary_inside_a_line_loses_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(dg, "CHUNK", 7)
    write(tmp_path, DAY, *(call(START + i, f"r{i}") for i in range(5)))
    digest = dg.Digest(tmp_path)
    day = digest.refresh()[DAY]
    assert [r["request"] for r in digest.lines(day, [at for _, at in day.calls])] == [
        f"r{i}" for i in range(5)]


def test_a_days_bounds_are_in_the_shown_zone(monkeypatch):
    from zoneinfo import ZoneInfo

    monkeypatch.setattr(dg.times, "zone", lambda: ZoneInfo("Asia/Kolkata"))
    start, end = dg.bounds("2026-12-01")
    assert calllog.stamp(start) == "2026-11-30T18:30:00.000Z"
    assert end - start == 86_400
    assert dg.files_of(start, end) == ["2026-11-30", "2026-12-01"]
    monkeypatch.setattr(dg.times, "zone", lambda: ZoneInfo("UTC"))
    start, end = dg.bounds("2026-12-01")
    assert dg.files_of(start, end) == ["2026-12-01"]


def test_the_shared_digest_reads_the_call_log():
    assert dg.shared().dir == calllog.calls_dir()
    assert dg.shared() is dg.shared()
