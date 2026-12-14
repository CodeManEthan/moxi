"""Archive folders on Windows: a drive folder (`E:\\old`) and a UNC folder
(`\\\\nas\\old`) are absolute by the core's rule, so sessions tests and reads them; a
rooted folder with no drive (`/old`, read as `\\old`) stays offline untested, and so does a
drive-relative one (`E:old`)."""

from __future__ import annotations

import os
import string
from pathlib import Path

import pytest
from conftest import write_config

from moxi import archives as core_archives
from moxi_sessions import archives, find
from moxi_sessions.testing import ClaudeTranscript

pytestmark = pytest.mark.skipif(os.name != "nt", reason="Windows archive folders")

TWO = "0190b000-0000-7000-8000-0000000000a2"
#: A short answer wait for the rows whose folders never answer, so they cost a test
#: little. A row whose folder answers keeps the product's wait: a slow machine can take
#: longer than this to start the child that tests a folder.
WAIT_S = 0.6


@pytest.fixture(autouse=True)
def fresh():
    archives.forget()
    yield
    archives.forget()


@pytest.fixture
def spawned(monkeypatch) -> list[str]:
    """The folders each answer test started a child for, in order."""
    seen: list[str] = []
    real = core_archives._spawn

    def counting(archive_dir):
        seen.append(archive_dir)
        return real(archive_dir)

    monkeypatch.setattr(core_archives, "_spawn", counting)
    return seen


@pytest.fixture
def home(tmp_path, monkeypatch) -> Path:
    home = tmp_path / "home"
    (home / ".claude/projects").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    return home


def configure(own_config: Path, claude: list[str], *, wait_s: float | None = None) -> None:
    """Write sessions' config with Claude's archive folders and, when `wait_s` is given,
    the answer wait; otherwise the product's default wait holds."""
    quoted = ", ".join("'" + item + "'" for item in claude)
    wait = "" if wait_s is None else f"[archives]\nanswer_wait_s = {wait_s}\n"
    write_config(own_config, f"[claude]\narchives = [{quoted}]\n{wait}")
    archives.forget()


def session(root: Path) -> Path:
    t = ClaudeTranscript(root, session_id=TWO)
    t.user("hello")
    t.assistant("hi")
    return t.write()


def free_drive() -> str | None:
    """A drive letter with no disk behind it, or None."""
    for letter in reversed(string.ascii_uppercase[3:]):
        if not os.path.exists(f"{letter}:\\"):
            return letter
    return None


def test_a_drive_archive_dir_is_tested_and_read(home, tmp_path, own_config, spawned):
    archive_dir = tmp_path / "old"
    path = session(archive_dir)
    assert archive_dir.drive                                  # a drive path, `C:\...`
    configure(own_config, [str(archive_dir)])
    found = find.find("claude", TWO, include_archives=True)
    assert found.found and found.hits[0].source.path == str(path)
    assert spawned == [str(archive_dir)]
    listings = find.corpus("claude")
    assert listings[1].ok and [e.source.session_id for e in listings[1]] == [TWO]


def test_a_drive_archive_dir_written_with_slashes_is_read(home, tmp_path, own_config):
    archive_dir = tmp_path / "old"
    session(archive_dir)
    configure(own_config, [archive_dir.as_posix()])
    assert find.find("claude", TWO, include_archives=True).found


def test_a_drive_with_no_disk_is_offline_after_its_test(home, own_config, spawned):
    letter = free_drive()
    if letter is None:
        pytest.skip("every drive letter has a disk")
    missing = f"{letter}:\\old"
    configure(own_config, [missing], wait_s=WAIT_S)
    found = find.find("claude", TWO, include_archives=True)
    assert found.unknown
    assert found.probes[-1].outcome != "unreadable: is not an absolute path"
    assert spawned == [missing]


def test_an_unreachable_unc_share_is_tested_and_offline(home, own_config, spawned):
    share = "\\\\moxi-no-such-host.invalid\\old"
    configure(own_config, [share], wait_s=WAIT_S)
    found = find.find("claude", TWO, include_archives=True)
    assert found.unknown
    assert found.probes[-1].outcome.startswith("unreadable: ")
    assert found.probes[-1].outcome != "unreadable: is not an absolute path"
    assert spawned == [share]


def test_a_unc_archive_dir_is_read(home, tmp_path, own_config):
    archive_dir = tmp_path / "old"
    path = session(archive_dir)
    drive, rest = os.path.splitdrive(str(archive_dir))
    share = f"\\\\localhost\\{drive[0]}${rest}"
    if not os.path.isdir(share):
        pytest.skip("the drive's administrative share is not open to this user")
    configure(own_config, [share])
    found = find.find("claude", TWO, include_archives=True)
    assert found.found
    assert found.hits[0].source.path.lower() == (share + str(path)[len(str(archive_dir)):]).lower()


@pytest.mark.parametrize("written", ["/old", "\\old", "E:old"])
def test_a_rooted_or_drive_relative_dir_stays_offline_untested(home, own_config, spawned,
                                                                written):
    configure(own_config, [written])
    found = find.find("claude", TWO, include_archives=True)
    assert found.probes[-1].outcome == "unreadable: is not an absolute path"
    assert spawned == []
