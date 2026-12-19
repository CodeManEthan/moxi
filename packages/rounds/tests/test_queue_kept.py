"""The kept queue events: only what was appended is parsed, and a kept read matches
a full read after appends, cuts, replacements and half-written lines."""

from __future__ import annotations

import copy
import json
import os
import random
import subprocess
import sys

import pytest

from moxi_rounds import queue_file

REPO = "proj-a"
AT = "2026-11-08T19:12:30Z"


def _line(event: dict) -> bytes:
    return (json.dumps(event) + "\n").encode("utf-8")


def _join(name: str, tip: str) -> dict:
    return {"event": queue_file.JOIN, "at": AT, "round": name, "stage": "B1",
            "tip": tip, "main": "m0", "urgent": False, "by": "tester"}


def _expected(path) -> list[dict]:
    """The complete lines of the file at `path`, parsed as a full read parses them."""
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        return []
    end = data.rfind(b"\n") + 1
    return [json.loads(line) for line in data[:end].splitlines() if line.strip()]


def _assert_matches(path) -> None:
    found = queue_file.read(REPO)
    expected = _expected(path)
    assert found.events == expected
    fresh = queue_file.fold(REPO, copy.deepcopy(expected))
    assert found.members == fresh.members
    assert found.batches == fresh.batches


def _edit_in_place(path, rng) -> None:
    """Change one character of one tip, the length the same and the time of change on."""
    data = path.read_bytes()
    spots = [at for at in range(len(data)) if data.startswith(b'"tip": "', at)]
    if not spots:
        return
    at = rng.choice(spots) + len(b'"tip": "')
    stamp = path.stat()
    path.write_bytes(data[:at] + (b"T" if data[at:at + 1] == b"t" else b"t")
                     + data[at + 1:])
    os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns + 1_000_000_000))


def test_kept_reads_match_a_full_read_after_random_steps(tmp_path):
    path = queue_file.queue_file(REPO)
    path.parent.mkdir(parents=True, exist_ok=True)
    rng = random.Random(11)
    made = 0
    with queue_file.kept(REPO):
        for _step in range(3000):
            partly = path.exists() and path.stat().st_size > 0 \
                and not path.read_bytes().endswith(b"\n")
            if partly:
                pick = rng.choice((5, 6, 7))
                if pick == 5:
                    data = path.read_bytes()
                    path.write_bytes(data[: data.rfind(b"\n") + 1])
                    _assert_matches(path)
                    continue
            else:
                pick = rng.randrange(8)
            if pick <= 2:
                made += 1
                with path.open("ab") as fh:
                    fh.write(_line(_join(f"round-{made % 5}", f"tip-{made}")))
            elif pick == 3:
                queue_file.append(REPO, _join(f"round-{made % 5}", f"tip-x{made}"))
                made += 1
            elif pick == 4:
                with path.open("ab") as fh:
                    fh.write(b'{"event": "join", "rou')
            elif pick == 5 and path.exists():
                data = path.read_bytes()
                cut = data[: max(0, len(data) - rng.randrange(1, 30))]
                path.write_bytes(cut)
            elif pick == 6:
                path.write_bytes(_line(_join("round-new", "tip-new")))
                made += 1
            elif pick == 7 and path.exists() and rng.random() < 0.5:
                path.unlink()
            elif pick == 7 and path.exists():
                _edit_in_place(path, rng)
            _assert_matches(path)


def test_a_kept_read_gives_its_own_queue_and_shares_its_events():
    queue_file.append(REPO, _join("round-a", "tip-1"))
    with queue_file.kept(REPO):
        first = queue_file.read(REPO)
        first.member("round-a", "B1").state = queue_file.LEFT
        second = queue_file.read(REPO)
    assert second.member("round-a", "B1").state == queue_file.QUEUED
    assert first.events[0] is second.events[0]


def test_a_same_length_edit_with_a_new_time_of_change_is_read_whole():
    path = queue_file.queue_file(REPO)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [_line(_join(f"round-{n}", "tip-aaaa")) for n in range(80)]
    path.write_bytes(b"".join(lines))
    with queue_file.kept(REPO):
        assert queue_file.read(REPO).member("round-40", "B1").tip == "tip-aaaa"
        changed = list(lines)
        changed[40] = _line(_join("round-40", "tip-bbbb"))
        assert len(changed[40]) == len(lines[40])
        path.write_bytes(b"".join(changed))
        stamp = path.stat()
        os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns + 1_000_000_000))
        assert queue_file.read(REPO).member("round-40", "B1").tip == "tip-bbbb"


def test_an_append_over_a_half_written_line_is_refused_and_writes_nothing():
    path = queue_file.queue_file(REPO)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(_line(_join("round-a", "tip-1")) + b'{"event": "join", "rou')
    before = path.read_bytes()
    with queue_file.kept(REPO):
        assert [one["round"] for one in queue_file.read(REPO).events] == ["round-a"]
        with pytest.raises(ValueError):
            queue_file.append(REPO, _join("round-b", "tip-2"))
    assert path.read_bytes() == before


def test_an_append_over_a_line_with_no_line_end_is_refused_without_kept():
    path = queue_file.queue_file(REPO)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(_line(_join("round-a", "tip-1")).rstrip(b"\n"))
    before = path.read_bytes()
    with pytest.raises(ValueError):
        queue_file.append(REPO, _join("round-b", "tip-2"))
    assert path.read_bytes() == before


@pytest.mark.parametrize("mark", ["\u2028", "\u2029", "\u0085"])
def test_a_line_mark_inside_a_text_does_not_split_an_event(mark):
    event = {**_join("round-a", "tip-1"), "by": f"one{mark}two"}
    queue_file.append(REPO, event)
    with queue_file.kept(REPO):
        assert queue_file.read(REPO).events == [event]
    assert queue_file.read(REPO).events == [event]


def test_a_half_written_line_is_read_once_its_writer_finishes_it():
    path = queue_file.queue_file(REPO)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(_line(_join("round-a", "tip-1")) + b'{"event": "join", "rou')
    with queue_file.kept(REPO):
        assert [one["round"] for one in queue_file.read(REPO).events] == ["round-a"]
        with path.open("ab") as fh:
            fh.write(b'nd": "round-b", "stage": "B1", "tip": "tip-2",'
                     b' "main": "m0", "urgent": false, "by": "tester"}\n')
        assert [one["round"] for one in queue_file.read(REPO).events] == [
            "round-a", "round-b"]


def test_two_processes_appending_at_once_lose_no_event():
    path = queue_file.queue_file(REPO)
    path.parent.mkdir(parents=True, exist_ok=True)
    code = (
        "import sys\n"
        "from moxi_rounds import queue_file\n"
        "who = sys.argv[1]\n"
        "for n in range(15):\n"
        "    queue_file.append('proj-a', {'event': queue_file.JOIN, 'round': who,"
        " 'stage': 'B1', 'tip': f'tip-{n}', 'main': 'm0', 'urgent': False,"
        " 'by': 'tester'})\n")
    procs = [subprocess.Popen([sys.executable, "-c", code, f"round-{who}"],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
             for who in range(2)]
    with queue_file.kept(REPO):
        while any(proc.poll() is None for proc in procs):
            before = _expected(path)
            found = queue_file.read(REPO).events
            assert found[:len(before)] == before
            assert found == _expected(path)[:len(found)]
        _assert_matches(path)
    for proc in procs:
        _out, err = proc.communicate(timeout=120)
        assert proc.returncode == 0, err
    assert len(queue_file.read(REPO).events) == 30
