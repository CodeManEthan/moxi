"""Tests for the fake-harness test kits' done-mark protocol, and for what the page kit's
harness answers that is no session."""

from __future__ import annotations

import json
import shutil
import subprocess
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


@pytest.mark.parametrize("words", [["plugin", "list", "--json"], ["plugin", "marketplace", "list"]],
                         ids=["list", "other"])
def test_the_page_kits_harness_answers_a_plugin_command_at_once_and_records_no_run(
        tmp_path: Path, words: list[str]):
    """A harness that stays for a session answers a `plugin` command at once, an empty
    list for `plugin list --json`, and `runs()` holds no record of it."""
    harness = launcher_page_kit.Harness(tmp_path, stay=True)
    claude = shutil.which("claude", path=str(harness.bin))
    assert claude is not None
    done = subprocess.run([claude, *words], capture_output=True, text=True,
                          stdin=subprocess.DEVNULL, timeout=30, check=False)
    assert done.returncode == 0, done.stderr
    assert done.stdout == ("[]\n" if words[1] == "list" else "")
    assert harness.runs() == []
    assert not list(harness.seen.iterdir())


def test_the_page_kits_harness_records_a_session_run(tmp_path: Path):
    """A call that is no `plugin` command is a session's: it is recorded as before."""
    harness = launcher_page_kit.Harness(tmp_path)
    claude = shutil.which("claude", path=str(harness.bin))
    assert claude is not None
    done = subprocess.run([claude, "--print", "hi"], capture_output=True, text=True,
                          stdin=subprocess.DEVNULL, cwd=tmp_path, timeout=30, check=False)
    assert done.returncode == 0, done.stderr
    [run] = harness.runs()
    assert run["argv"][1:] == ["--print", "hi"] and run["cwd"] == str(tmp_path)
