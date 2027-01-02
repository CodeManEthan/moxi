"""The units' records read on Windows while another process replaces them: a read refused
for a moment is tried again (`moxi.files.windows_retry`), and one that stays refused is
still the record's error. Windows is played (`files._WINDOWS`) and the refusal forced, so
these hold on every system."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from moxi import files
from moxi.units import _load_again, _state, _written

pytestmark = pytest.mark.usefixtures("default_home")

ROW = {"digest": "d", "load_tried": {"id": "try-1", "ok": True}}


@pytest.fixture
def windows(monkeypatch):
    """Windows played for `moxi.files`, its retry polling at once."""
    monkeypatch.setattr(files, "_WINDOWS", True)
    monkeypatch.setattr(files, "POLL", 0)


def _refused(monkeypatch, target: Path, times: int | None) -> list[int]:
    """Refuse every read of `target`'s bytes or text, the first `times` of them or, for
    None, all; the list counts the tries."""
    tries: list[int] = []
    real_bytes, real_text = Path.read_bytes, Path.read_text

    def refused(self: Path) -> None:
        tries.append(1)
        if times is None or len(tries) <= times:
            raise PermissionError(13, "The process cannot access the file", str(self))

    def read_bytes(self: Path) -> bytes:
        if self == target:
            refused(self)
        return real_bytes(self)

    def read_text(self: Path, *args, **kw) -> str:
        if self == target:
            refused(self)
        return real_text(self, *args, **kw)

    monkeypatch.setattr(Path, "read_bytes", read_bytes)
    monkeypatch.setattr(Path, "read_text", read_text)
    return tries


def _write(where: Path, data: dict) -> Path:
    where.parent.mkdir(parents=True, exist_ok=True)
    where.write_text(json.dumps(data), encoding="utf-8")
    return where


def _write_record(rows: dict) -> Path:
    return _write(_written.path(), {"units": rows, "version": _written.VERSION})


def test_a_write_record_read_refused_at_first_gives_the_row(windows, monkeypatch):
    where = _write_record({"demo/relay": ROW})
    tries = _refused(monkeypatch, where, 2)
    assert _written.row("demo", "relay") == ROW
    assert len(tries) == 3


def test_a_write_record_read_that_stays_refused_is_still_a_write_record_error(
        windows, monkeypatch):
    clock = iter(range(100))
    monkeypatch.setattr(files.time, "monotonic", lambda: next(clock) * 0.3)
    where = _write_record({"demo/relay": ROW})
    tries = _refused(monkeypatch, where, None)
    with pytest.raises(_written.WriteRecordError, match="could not be read"):
        _written.row("demo", "relay")
    # Tried again until `REPLACE_RETRY` (1 s) ran out on the stepped clock, then raised.
    assert 2 <= len(tries) <= 5


def test_a_missing_write_record_is_empty_at_once(windows, monkeypatch):
    monkeypatch.setattr(files.time, "sleep", lambda _: pytest.fail("a missing file waited"))
    assert not _written.path().exists()
    assert _written.row("demo", "relay") == {}


def test_elsewhere_a_refused_write_record_read_is_an_error_at_once(monkeypatch):
    monkeypatch.setattr(files, "_WINDOWS", False)
    where = _write_record({"demo/relay": ROW})
    tries = _refused(monkeypatch, where, 1)
    with pytest.raises(_written.WriteRecordError, match="could not be read"):
        _written.row("demo", "relay")
    assert tries == [1]


def test_the_restart_wait_goes_on_past_a_refused_read(windows, monkeypatch):
    """The caller's poll meets the record refused while the detached process replaces it,
    and still reads how the try went."""
    monkeypatch.setattr(_load_again, "POLL_S", 0)
    where = _write_record({"demo/relay": {**ROW, "load_again": {"id": "mark-1"}}})
    tries = _refused(monkeypatch, where, 2)
    ran = _load_again.wait(os.getpid(), "try-1", module="demo", name="relay",
                           label="moxi.demo.relay", mark="mark-1", bootstrap=("bootstrap",))
    assert ran.ok, ran.reason
    assert len(tries) == 3


def test_the_units_table_read_refused_at_first_gives_the_entry(windows, monkeypatch):
    entry = {"digest": "d", "at": "2026-12-31T00:00:00Z"}
    _write(_state.path(), {"demo/tick": entry})
    tries = _refused(monkeypatch, _state.path(), 2)
    assert _state.recorded("demo", "tick") == "d"
    assert len(tries) == 3
