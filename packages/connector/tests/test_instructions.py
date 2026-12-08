"""The shared identifier contract and exact instruction snapshots."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path, PurePosixPath, PureWindowsPath
from types import SimpleNamespace

import pytest

from moxi_connector import instructions
from moxi_connector.provider import (IDENTIFIER_MAX_CHARS, check_identifier,
                                     identifier_component)


@pytest.mark.parametrize("value", ["a", "a-b", "a1", "0", "x" * IDENTIFIER_MAX_CHARS])
def test_identifiers_are_exact_lowercase_ascii(value):
    assert check_identifier(value) == value
    assert identifier_component(value) == f"id-{value}"


@pytest.mark.parametrize("value", [None, "", "-a", "a-", "A", "a_b", "a.b", "a/b",
                                    "a\\b", " a", "é", "x" * 65, "C:"])
def test_invalid_identifiers_are_never_normalized(value):
    assert check_identifier(value) is None
    assert identifier_component(value) is None


@pytest.mark.parametrize("identifier", ["con", "prn", "aux", "nul", "com1", "lpt9"])
def test_the_prefix_makes_windows_device_names_ordinary(identifier):
    component = identifier_component(identifier)
    assert component == f"id-{identifier}"
    assert PureWindowsPath(component).name == component
    assert PurePosixPath(component).name == component


def test_targets_use_the_platform_config_dir_and_portable_mapping(config_file, tmp_path):
    chosen = tmp_path / "chosen"
    root = config_file("""
        [startup.instructions]
        directory = "{root}"
    """.format(root=json.dumps(str(chosen))[1:-1]))
    assert root.exists()
    assert instructions.target_path() == chosen / "global.md"
    assert instructions.target_path("alpha") == chosen / "identifiers" / "id-alpha.md"
    assert instructions.target_path("alpha", pending=True) == (
        chosen / "pending" / "identifiers" / "id-alpha.md")
    with pytest.raises(ValueError):
        instructions.target_path("../alpha")


def write(path: Path, data: bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def test_an_exact_snapshot_has_the_full_body_version_and_time(monkeypatch, tmp_path):
    monkeypatch.setattr(instructions, "_scan_exact", lambda _text: None)
    text = "Do one thing.\n" + "x" * (instructions.MAX_CHARS - 14)
    path = write(tmp_path / "global.md", text.encode())
    got = instructions.read(path)
    assert got.text == text and got.chars == instructions.MAX_CHARS
    assert len(got.version) == 64 and got.modified.tzinfo is not None


@pytest.mark.parametrize("data", [b"", b"\xef\xbb\xbfwords\n", b"words\r\n", b"\xff",
                                   b"words\x00\n"])
def test_bad_formats_are_refused_without_repair(tmp_path, data):
    with pytest.raises(instructions.InstructionError, match="bad-format"):
        instructions.read(write(tmp_path / "global.md", data))


def test_character_and_byte_overflow_are_refused(tmp_path):
    too_many = "x" * (instructions.MAX_CHARS + 1)
    with pytest.raises(instructions.InstructionError, match="bad-format"):
        instructions.read(write(tmp_path / "chars.md", too_many.encode()))
    with pytest.raises(instructions.InstructionError, match="too-large"):
        instructions.read(write(tmp_path / "bytes.md", b"x" * (instructions.MAX_BYTES + 1)))


def test_missing_and_non_regular_targets_are_distinct(tmp_path):
    with pytest.raises(instructions.InstructionMissing):
        instructions.read(tmp_path / "missing.md")
    (tmp_path / "folder").mkdir()
    with pytest.raises(instructions.InstructionError, match="open-failed|not-regular"):
        instructions.read(tmp_path / "folder")


def test_a_target_under_a_file_refuses_rather_than_reading_as_missing(tmp_path):
    not_a_dir = write(tmp_path / "instructions", b"a file\n")
    with pytest.raises(instructions.InstructionError, match="open-failed"):
        instructions.read(not_a_dir / instructions.GLOBAL_NAME)
    root = tmp_path / "root"
    root.mkdir()
    write(root / instructions.IDENTIFIERS_DIR, b"a file\n")
    with pytest.raises(instructions.InstructionError, match="open-failed"):
        instructions.read(root / instructions.IDENTIFIERS_DIR / "id-alpha.md")
    with pytest.raises(instructions.InstructionMissing):
        instructions.read(tmp_path / "absent" / "deeper" / instructions.GLOBAL_NAME)


def test_a_not_found_open_under_a_file_refuses_as_on_windows(monkeypatch, tmp_path):
    def not_found(_path, **_kwargs):
        raise FileNotFoundError(2, "The system cannot find the path specified")

    monkeypatch.setattr(instructions.files, "read_checked", not_found)
    not_a_dir = write(tmp_path / "instructions", b"a file\n")
    with pytest.raises(instructions.InstructionError, match="open-failed") as raised:
        instructions.read(not_a_dir / instructions.GLOBAL_NAME)
    assert not isinstance(raised.value, instructions.InstructionMissing)
    with pytest.raises(instructions.InstructionMissing):
        instructions.read(tmp_path / instructions.GLOBAL_NAME)


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="the platform has no FIFOs")
def test_a_fifo_is_refused_without_waiting_for_a_writer(tmp_path):
    path = tmp_path / "pipe.md"
    os.mkfifo(path)
    started = time.monotonic()
    with pytest.raises(instructions.InstructionError, match="not-regular"):
        instructions.read(path)
    assert time.monotonic() - started < 1


@pytest.mark.skipif(os.name == "nt", reason="regular-file symlink behavior is POSIX-only")
def test_regular_file_symlink_sources_and_targets_are_read(
        monkeypatch, config_file, tmp_path):
    monkeypatch.setattr(instructions, "_scan_exact", lambda _text: None)
    chosen = tmp_path / "instructions"
    config_file("""
        [startup.instructions]
        directory = "{root}"
    """.format(root=json.dumps(str(chosen))[1:-1]))
    real = write(tmp_path / "real.md", b"ordinary words\n")
    source = tmp_path / "source.md"
    source.symlink_to(real)
    assert instructions.propose(source).text == "ordinary words\n"

    active = instructions.target_path()
    active.parent.mkdir(parents=True, exist_ok=True)
    active.symlink_to(real)
    assert instructions.read_target().text == "ordinary words\n"


def test_every_scan_must_complete_unchanged(monkeypatch, tmp_path):
    path = write(tmp_path / "global.md", b"ordinary words\n")

    class Found:
        ok = True

        api = SimpleNamespace(chat_redact=lambda text: text)

    monkeypatch.setattr(instructions.modules, "load", lambda *args, **kwargs: Found())
    assert instructions.read(path).text == "ordinary words\n"
    Found.api.chat_redact = lambda text: "changed"
    with pytest.raises(instructions.InstructionError, match="scan-changed"):
        instructions.read(path)
    Found.api.chat_redact = lambda text: instructions.UNSCANNED
    with pytest.raises(instructions.InstructionError, match="scan-failed"):
        instructions.read(path)

    def broken(_text):
        raise RuntimeError("no scanner")

    Found.api.chat_redact = broken
    with pytest.raises(instructions.InstructionError, match="scan-failed"):
        instructions.read(path)


def test_a_display_value_must_pass_both_scans_unchanged(monkeypatch):
    class Found:
        ok = True

        api = SimpleNamespace(chat_redact=lambda text: text)

    monkeypatch.setattr(instructions.modules, "load", lambda *args, **kwargs: Found())
    instructions.scan_display("alpha")
    Found.api.chat_redact = lambda _text: "[REDACTED:personal-data]"
    with pytest.raises(instructions.InstructionError, match="scan-changed"):
        instructions.scan_display("4111111111111111")
    Found.api.chat_redact = lambda _text: instructions.UNSCANNED
    with pytest.raises(instructions.InstructionError, match="scan-failed"):
        instructions.scan_display("alpha")
    monkeypatch.setattr(instructions, "scrub_text", lambda _text: "changed")
    with pytest.raises(instructions.InstructionError, match="display-unsafe"):
        instructions.scan_display("alpha")

def test_a_changed_descriptor_snapshot_is_refused(monkeypatch, tmp_path):
    path = write(tmp_path / "global.md", b"ordinary words\n")
    real = instructions.files.os.fstat
    calls = 0

    def changed(fd):
        nonlocal calls
        st = real(fd)
        calls += 1
        if calls == 2:
            values = list(st)
            values[8] += 1
            return os.stat_result(values)
        return st

    monkeypatch.setattr(instructions.files.os, "fstat", changed)
    with pytest.raises(instructions.InstructionError, match="changed"):
        instructions.read(path)
