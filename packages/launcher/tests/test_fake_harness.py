"""Tests for the fake-harness test kits' done-mark protocol."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

import launcher_fake_harness
import launcher_page_kit

# Win32 CreateFile constants absent from Python 3.12's _winapi:
# DELETE = 0x00010000
WIN32_DELETE = 0x00010000
# FILE_SHARE_READ (0x1) | FILE_SHARE_WRITE (0x2) | FILE_SHARE_DELETE (0x4)
WIN32_FILE_SHARE_ALL = 0x00000007
# CREATE_NEW = 1
WIN32_CREATE_NEW = 1
# FILE_ATTRIBUTE_NORMAL = 0x80
WIN32_FILE_ATTRIBUTE_NORMAL = 0x80


@pytest.mark.parametrize(("harness_cls", "records_attr"), [
    pytest.param(launcher_fake_harness.Harness, "out", id="fake-harness"),
    pytest.param(launcher_page_kit.Harness, "seen", id="page-kit"),
])
def test_runs_ignores_an_unmarked_record_until_its_done_mark_exists(
        tmp_path: Path, harness_cls, records_attr: str):
    """A record without its done mark is never opened or listed by `runs()`; once
    released and marked, `runs()` returns it."""
    harness = harness_cls(tmp_path)
    records_dir: Path = getattr(harness, records_attr)
    record = {"argv": ["claude", "-p", "hi"], "cwd": str(tmp_path)}
    record_path = records_dir / "1234.json"
    mark_path = records_dir / "1234.done"
    payload = json.dumps(record).encode("utf-8")

    handle = None
    if sys.platform == "win32":
        import _winapi

        handle = _winapi.CreateFile(
            str(record_path),
            _winapi.GENERIC_WRITE | WIN32_DELETE,
            WIN32_FILE_SHARE_ALL,
            _winapi.NULL,
            WIN32_CREATE_NEW,
            WIN32_FILE_ATTRIBUTE_NORMAL,
            _winapi.NULL,
        )
        _winapi.WriteFile(handle, payload)
    else:
        record_path.write_bytes(payload)

    try:
        assert harness.runs() == []
    finally:
        if handle is not None:
            import _winapi

            _winapi.CloseHandle(handle)

    with open(mark_path, "x"):
        pass
    assert harness.runs() == [record]
