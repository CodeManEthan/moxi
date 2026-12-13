"""The public forward reader in `moxi.files`."""

from __future__ import annotations

import builtins
import hashlib
import os

import pytest

from moxi import files


def _read(path, mark=None, **kwargs):
    with files.open_onward(path, mark, **kwargs) as onward:
        rows = list(onward.lines())
        return onward, rows, onward.mark()


def _without_ino(st: os.stat_result) -> os.stat_result:
    fields = list(st)
    fields[1] = 0
    return os.stat_result(fields)


def test_first_read_and_onward_lines_have_their_true_starts(tmp_path):
    path = tmp_path / "log"
    path.write_bytes(b"one\ntw\xc3\xb3\n")

    onward, rows, mark = _read(path)

    assert onward.same is False
    assert rows == [(0, b"one\n"), (4, b"tw\xc3\xb3\n")]
    assert mark.position == path.stat().st_size

    path.write_bytes(path.read_bytes() + b"three\n")
    onward, rows, next_mark = _read(path, mark)

    assert onward.same is True
    assert rows == [(mark.position, b"three\n")]
    assert next_mark.position == path.stat().st_size


def test_an_unfinished_line_waits_for_its_newline(tmp_path):
    path = tmp_path / "log"
    path.write_bytes(b"one\npart")

    onward, rows, mark = _read(path)

    assert rows == [(0, b"one\n")]
    assert onward.position == 4
    path.write_bytes(path.read_bytes() + b"ial\n")

    onward, rows, _mark = _read(path, mark)
    assert onward.same is True
    assert rows == [(4, b"partial\n")]


def test_a_replaced_file_is_read_from_its_start(tmp_path):
    path = tmp_path / "log"
    path.write_bytes(b"old\n")
    _onward, _rows, mark = _read(path)

    files.atomic_write(path, b"new\n")
    path.write_bytes(path.read_bytes() + b"after\n")
    onward, rows, _mark = _read(path, mark)

    assert onward.same is False
    assert rows == [(0, b"new\n"), (4, b"after\n")]


def test_zero_identity_still_checks_the_head_and_tail(tmp_path, monkeypatch):
    path = tmp_path / "log"
    path.write_bytes(b"one\n")
    _onward, _rows, real_mark = _read(path)
    path.write_bytes(path.read_bytes() + b"two\n")

    real_fstat = os.fstat
    monkeypatch.setattr(files.os, "fstat", lambda fd: _without_ino(real_fstat(fd)))

    onward, rows, zero_mark = _read(path, real_mark)
    assert onward.same is True
    assert rows == [(4, b"two\n")]
    assert zero_mark.ino == 0

    path.write_bytes(path.read_bytes() + b"three\n")
    onward, rows, _mark = _read(path, zero_mark)
    assert onward.same is True
    assert rows == [(8, b"three\n")]

    files.atomic_write(path, b"other bytes of at least the prior size\n")
    onward, _rows, _mark = _read(path, zero_mark)
    assert onward.same is False

    head = b"x" * (files.HEAD_BYTES - 1) + b"\n"
    path.write_bytes(head + b"drop\nkeep\n")
    _onward, _rows, tail_mark = _read(path)
    files.atomic_write(path, head + b"keep\npadding\n")
    onward, _rows, _mark = _read(path, tail_mark)
    assert onward.same is False

    path.write_bytes(head + b"tail-one\n")
    _onward, _rows, edit_mark = _read(path)
    with path.open("r+b") as fh:
        fh.seek(len(head))
        fh.write(b"tail-two\n")
    onward, _rows, _mark = _read(path, edit_mark)
    assert onward.same is False


def test_a_shrink_restarts_and_a_missing_file_raises(tmp_path):
    path = tmp_path / "log"
    path.write_bytes(b"one\ntwo\n")
    _onward, _rows, mark = _read(path)

    path.write_bytes(b"new\n")
    onward, rows, _mark = _read(path, mark)
    assert onward.same is False
    assert rows == [(0, b"new\n")]

    path.unlink()
    with pytest.raises(FileNotFoundError):
        with files.open_onward(path):
            pass
    assert not path.exists()


def test_bound_and_max_bytes_stop_before_a_later_line(tmp_path):
    path = tmp_path / "log"
    path.write_bytes(b"aa\nbbbb\ncc\n")

    with files.open_onward(path, bound=5) as onward:
        assert list(onward.lines()) == [(0, b"aa\n")]
        assert onward.end == 5
        assert onward.position == 3
        assert onward.complete is True

    with files.open_onward(path) as onward:
        assert list(onward.lines(max_bytes=1)) == [(0, b"aa\n")]
        assert onward.position == 3
        assert onward.complete is False

    with files.open_onward(path) as onward:
        assert list(onward.lines(max_bytes=8)) == [(0, b"aa\n"), (3, b"bbbb\n")]
        assert onward.position == 8
        assert onward.complete is False


def test_line_at_reads_only_a_complete_line_at_its_start(tmp_path):
    path = tmp_path / "log"
    path.write_bytes(b"one\ntwo\npart")

    with files.open_onward(path) as onward:
        rows = list(onward.lines())
        assert [onward.line_at(start) for start, _raw in rows] == [
            b"one\n",
            b"two\n",
        ]
        assert onward.line_at(1) == b""
        assert onward.line_at(8) == b""
        assert onward.line_at(onward.end) == b""


def test_a_mark_without_a_tail_uses_identity_size_and_head(tmp_path):
    path = tmp_path / "log"
    path.write_bytes(b"one\ntwo\n")
    st = path.stat()
    data = path.read_bytes()
    head_bytes = min(files.HEAD_BYTES, len(data))
    mark = files.Mark(
        st.st_dev,
        st.st_ino,
        st.st_size,
        st.st_size,
        head_bytes,
        hashlib.sha256(data[:head_bytes]).hexdigest(),
        0,
        "",
    )

    path.write_bytes(data + b"three\n")
    with files.open_onward(path, mark) as onward:
        assert onward.same is True
        assert list(onward.lines()) == [(len(data), b"three\n")]
        earlier = onward.mark(position=len(data))

    assert earlier.tail_bytes == 0
    assert earlier.tail == ""


class _CountedFile:
    def __init__(self, fh, reads):
        self._fh = fh
        self._reads = reads

    def __getattr__(self, name):
        return getattr(self._fh, name)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self._fh.close()

    def read(self, *args):
        data = self._fh.read(*args)
        self._reads.append(("read", len(data)))
        return data

    def readline(self, *args):
        data = self._fh.readline(*args)
        self._reads.append(("readline", len(data)))
        return data


def test_one_handle_supplies_the_checks_and_lines_then_closes(tmp_path, monkeypatch):
    path = tmp_path / "log"
    path.write_bytes(b"one\ntwo\n")
    _onward, _rows, mark = _read(path)
    path.write_bytes(path.read_bytes() + b"three\n")

    real_open = builtins.open
    opened = []
    reads = []

    def counted_open(target, mode):
        assert os.fspath(target) == os.fspath(path)
        assert mode == "rb"
        counted = _CountedFile(real_open(target, mode), reads)
        opened.append(counted)
        return counted

    monkeypatch.setattr(builtins, "open", counted_open)
    with files.open_onward(path, mark) as onward:
        assert onward.same is True
        assert list(onward.lines()) == [(mark.position, b"three\n")]

    assert len(opened) == 1
    assert opened[0].closed
    assert sum(size for _kind, size in reads) == (
        min(files.HEAD_BYTES, path.stat().st_size) + mark.tail_bytes + len(b"three\n"))
    assert {kind for kind, size in reads if size} == {"read", "readline"}

    replacement = tmp_path / "replacement"
    replacement.write_bytes(b"replaced\n")
    files.replace(replacement, path)
    path.unlink()
    assert not path.exists()
