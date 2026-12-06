"""The core's archive dirs (`moxi.archives`): the bounded answer test (absent, not a
folder, unlistable, empty and holding entries, never answering with the kill and the later
reap, kept and fresh answers, a folder that isn't absolute), `absolute`'s table on every
system, `archive_below` and `archive_related` per system, `first_holding`'s order, and the
test hold putting everything back."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from moxi import archives

#: A short answer wait, so a folder that never answers costs a test little.
WAIT_S = 0.6
#: What a call may take past one wait: starting the children and reading the dirs.
SLACK_S = 1.5


@pytest.fixture(autouse=True)
def fresh():
    archives.forget()
    yield
    archives.forget()


@pytest.fixture
def spawned(monkeypatch) -> list[str]:
    """The dirs each answer test started a child for, in order."""
    seen: list[str] = []
    real = archives._spawn

    def counting(archive_dir):
        seen.append(archive_dir)
        return real(archive_dir)

    monkeypatch.setattr(archives, "_spawn", counting)
    return seen


@pytest.fixture
def dirs(tmp_path) -> dict[str, Path]:
    made = {name: tmp_path / name for name in ("live", "one", "two", "three")}
    for path in made.values():
        path.mkdir()
    return made


def answer(path, **kw) -> archives.ArchiveAnswer:
    return archives.archive_answers([str(path)], wait_s=kw.pop("wait_s", WAIT_S),
                                    **kw)[str(path)]


# --- the answer test --------------------------------------------------------------------------

def test_a_dir_holding_entries_answers_and_an_empty_one_says_so(dirs):
    (dirs["one"] / "item").write_text("x")
    held, empty = answer(dirs["one"]), answer(dirs["two"])
    assert held.ok and not held.empty and held.reason is None
    assert empty.ok and empty.empty
    assert empty.as_dict() == {"archive_dir": str(dirs["two"]), "ok": True,
                               "reason": None, "empty": True}


def test_an_absent_dir_and_a_file_are_offline_with_their_reason(tmp_path):
    (tmp_path / "file").write_text("x")
    gone, file = answer(tmp_path / "gone"), answer(tmp_path / "file")
    assert not gone.ok and gone.reason == "does not exist"
    assert not file.ok and file.reason in ("is not a directory",
                                           # Windows lists a file as a missing folder.
                                           "does not exist", "The directory name is invalid")


@pytest.mark.skipif(os.name == "nt" or os.geteuid() == 0,
                    reason="a mode a POSIX user can't list past")
def test_a_dir_that_cant_be_listed_is_offline(dirs):
    dirs["one"].chmod(0)
    try:
        said = answer(dirs["one"])
    finally:
        dirs["one"].chmod(0o755)
    assert not said.ok and said.reason == "Permission denied"


@pytest.mark.skipif(os.name != "nt", reason="a Windows access-denied folder")
def test_a_windows_dir_denied_to_its_user_is_offline(dirs):
    target = str(dirs["one"])
    user = os.environ.get("USERNAME", "")
    subprocess.run(["icacls", target, "/deny", f"{user}:(RD)"], check=True,
                   capture_output=True)
    try:
        said = answer(target)
    finally:
        subprocess.run(["icacls", target, "/remove:d", user], check=True,
                       capture_output=True)
    assert not said.ok and said.reason


@pytest.mark.skipif(os.name != "nt", reason="Windows drive letters and UNC shares")
def test_a_drive_with_no_disk_and_an_unreachable_share_are_offline_in_one_wait(dirs):
    import string

    letter = next((each for each in reversed(string.ascii_uppercase[3:])
                   if not os.path.exists(f"{each}:\\")), None)
    if letter is None:
        pytest.skip("every drive letter has a disk")
    no_disk, share = f"{letter}:\\old", "\\\\moxi-no-such-host.invalid\\old"
    (dirs["one"] / "item").write_text("x")
    began = time.monotonic()
    said = archives.archive_answers([no_disk, share, str(dirs["one"]),
                                     dirs["two"].as_posix()], wait_s=WAIT_S)
    took = time.monotonic() - began
    assert took < WAIT_S + SLACK_S
    assert not said[no_disk].ok and said[no_disk].reason != archives.NOT_ABSOLUTE
    assert not said[share].ok and said[share].reason != archives.NOT_ABSOLUTE
    assert said[str(dirs["one"])].ok and not said[str(dirs["one"])].empty
    assert said[dirs["two"].as_posix()].ok and said[dirs["two"].as_posix()].empty


def test_a_relative_dir_is_offline_without_a_test(spawned):
    said = answer("relative/folder")
    assert not said.ok and said.reason == archives.NOT_ABSOLUTE
    assert spawned == []


def test_a_dir_that_never_answers_is_offline_within_the_wait_and_reaped_later(dirs):
    with archives.held_tests(never_answer=True):
        began = time.monotonic()
        said = archives.archive_answers([str(dirs["one"]), str(dirs["two"])],
                                        wait_s=WAIT_S)
        took = time.monotonic() - began
        assert took < WAIT_S + SLACK_S
        assert [s.reason for s in said.values()] == [f"no answer within {WAIT_S:g} s"] * 2
        left = list(archives._unreaped)
        assert len(left) == 2
    for proc in left:
        proc.wait(timeout=10)
    archives.archive_answers([str(dirs["three"])], wait_s=WAIT_S)
    assert not any(proc in archives._unreaped for proc in left)


def test_kept_answers_last_keep_s_and_fresh_tests_again(dirs, spawned, monkeypatch):
    one = str(dirs["one"])
    assert answer(one).empty
    (dirs["one"] / "item").write_text("x")
    assert answer(one).empty                       # the kept answer
    assert not answer(one, fresh=True).empty
    assert spawned == [one, one]
    monkeypatch.setattr(archives, "KEEP_S", 0.0)
    answer(one)
    assert spawned == [one, one, one]
    assert archives.KEEP_S != 60.0 and archives.WAIT_S == 5.0


def test_a_kept_answer_lasts_sixty_seconds():
    assert archives.KEEP_S == 60.0


def test_a_test_that_cant_start_is_offline(dirs, monkeypatch):
    def refused(archive_dir):
        raise OSError(24, "Too many open files")

    monkeypatch.setattr(archives, "_spawn", refused)
    said = answer(dirs["one"])
    assert not said.ok and said.reason == "its test could not start: Too many open files"


# --- absolute ---------------------------------------------------------------------------------

ABSOLUTE = [
    ("linux", "/media", True), ("linux", "/", True), ("linux", "media", False),
    ("linux", "~/media", False), ("linux", "", False), ("linux", "C:\\media", False),
    ("macos", "/Volumes/old", True), ("macos", "old", False),
    ("windows", "E:\\media", True), ("windows", "E:/media", True), ("windows", "e:\\", True),
    ("windows", "E:media", False), ("windows", "E:", False), ("windows", "\\media", False),
    ("windows", "/media", False), ("windows", "\\\\nas\\media", True),
    ("windows", "//nas/media", True), ("windows", "\\\\nas\\media\\old", True),
    ("windows", "\\\\nas\\media\\", True), ("windows", "\\\\nas", False),
    ("windows", "\\\\nas\\", False), ("windows", "\\\\nas\\\\media", False),
    ("windows", "\\\\?\\C:\\media", False), ("windows", "\\\\.\\C:\\media", False),
    ("windows", "\\\\?\\UNC\\nas\\media", False), ("windows", "1:\\media", False),
    ("windows", "media", False), ("windows", "", False),
]


@pytest.mark.parametrize(("system", "path", "expected"), ABSOLUTE)
def test_absolute_by_text_on_each_system(system, path, expected):
    assert archives.absolute(path, system=system) is expected


def test_absolute_reads_the_running_system_by_default():
    running = "windows" if os.name == "nt" else ("macos" if sys.platform == "darwin"
                                                 else "linux")
    for system, path, expected in ABSOLUTE:
        if system == running:
            assert archives.absolute(path) is expected, path


def test_an_unknown_system_is_refused():
    with pytest.raises(ValueError, match="system must be one of"):
        archives.absolute("/x", system="beos")


def test_absolute_touches_no_file(monkeypatch):
    def touched(*args, **kw):
        raise AssertionError("a file was touched")

    for name in ("stat", "lstat", "scandir", "listdir"):
        monkeypatch.setattr(os, name, touched)
    monkeypatch.setattr(os.path, "realpath", touched)
    for system, path, _ in ABSOLUTE:
        archives.absolute(path, system=system)
        archives.archive_related(path or "/", "/old", system=system)


# --- archive_below and archive_related --------------------------------------------------------

BELOW = [
    ("linux", "/mnt/old", "/mnt/old", ()),
    ("linux", "/mnt/old/a/b.txt", "/mnt/old", ("a", "b.txt")),
    ("linux", "/mnt/old/", "/mnt/old//", ()),
    ("linux", "/mnt/./old/a/../b", "/mnt/old", ("b",)),
    ("linux", "/mnt/Old/a", "/mnt/old", None),
    ("linux", "/mnt/older", "/mnt/old", None),
    ("linux", "/mnt", "/mnt/old", None),
    ("linux", "/anything", "/", ("anything",)),
    ("linux", "//mnt/old/x", "/mnt/old", ("x",)),
    ("linux", "/mnt/old/x", "//mnt/old", ("x",)),
    ("linux", "//", "/", ()),
    ("macos", "/Volumes/OLD/a", "/Volumes/old", ("a",)),
    ("macos", "/Volumes/olden", "/Volumes/old", None),
    ("macos", "//Volumes/OLD/x", "/Volumes/old", ("x",)),
    ("macos", "/Volumes/old/x", "//volumes/old", ("x",)),
    ("windows", "E:\\Old\\a", "e:/old", ("a",)),
    ("windows", "e:/old", "E:\\OLD\\", ()),
    ("windows", "F:\\old\\a", "E:\\old", None),
    ("windows", "\\\\NAS\\Media\\x\\y", "\\\\nas\\media", ("x", "y")),
    ("windows", "\\\\nas\\media2", "\\\\nas\\media", None),
    ("windows", "//nas/media/x", "\\\\nas\\media", ("x",)),
    ("windows", "//nas/media/x", "/nas/media", None),
    ("windows", "/nas/media/x", "//nas/media", None),
    ("windows", "E:\\", "E:\\", ()),
    ("windows", "E:\\a", "E:\\", ("a",)),
]


@pytest.mark.parametrize(("system", "path", "archive_dir", "expected"), BELOW)
def test_archive_below_by_text_per_system(system, path, archive_dir, expected):
    assert archives.archive_below(path, archive_dir, system=system) == expected


def test_archive_below_keeps_the_path_s_own_spelling():
    assert archives.archive_below("E:\\OLD\\Some\\Item", "e:\\old",
                                  system="windows") == ("Some", "Item")


@pytest.mark.parametrize(("system", "path", "archive_dir", "expected"), [
    ("linux", "/mnt/old/a", "/mnt/old", True),
    ("linux", "/mnt", "/mnt/old", True),
    ("linux", "/", "/mnt/old", True),
    ("linux", "/mnt/old", "/mnt/old", True),
    ("linux", "/mnt/other", "/mnt/old", False),
    ("linux", "/MNT", "/mnt/old", False),
    ("linux", "//mnt/old", "/mnt/old", True),
    ("linux", "//mnt", "/mnt/old/x", True),
    ("macos", "//MNT/old", "/mnt/old", True),
    ("macos", "/USERS/you", "/Users/you/Library/CloudStorage/x", True),
    ("windows", "C:\\Users", "c:\\users\\you\\OneDrive", True),
    ("windows", "D:\\Users", "c:\\users\\you\\OneDrive", False),
    ("windows", "//nas/media", "/nas/media", False),
    ("windows", "//nas/media", "\\\\nas\\media", True),
])
def test_archive_related_is_at_below_or_above(system, path, archive_dir, expected):
    assert archives.archive_related(path, archive_dir, system=system) is expected


# --- first_holding ----------------------------------------------------------------------------

class Asked:
    """A probe that records each folder it is asked about, holding the item in `holds`."""

    def __init__(self, *holds: Path):
        self.holds = {str(path) for path in holds}
        self.asked: list[str] = []

    def __call__(self, location_dir: str):
        self.asked.append(location_dir)
        return location_dir in self.holds, f"asked {Path(location_dir).name}"


def test_a_live_hit_starts_no_test(dirs, spawned):
    probe = Asked(dirs["live"])
    got = archives.first_holding([str(dirs["live"])], [str(dirs["one"])], probe,
                                 wait_s=WAIT_S)
    assert got.held.location_dir == str(dirs["live"]) and got.held.answer is None
    assert got.held.value == "asked live"
    assert spawned == [] and probe.asked == [str(dirs["live"])]
    assert not got.unknown and got.offline == ()


def test_the_archives_are_tested_together_then_asked_in_order(dirs, spawned):
    probe = Asked(dirs["two"], dirs["three"])
    live, one, two, three = (str(dirs[name]) for name in ("live", "one", "two", "three"))
    got = archives.first_holding([live], [one, two, three], probe, wait_s=WAIT_S)
    assert sorted(spawned) == sorted([one, two, three])
    assert probe.asked == [live, one, two]
    assert [look.location_dir for look in got.looks] == [live, one, two]
    assert [look.held for look in got.looks] == [False, False, True]
    assert got.held.location_dir == two and got.held.answer.ok
    assert not got.unknown


def test_an_offline_archive_before_a_later_hit_is_skipped_with_its_answer(dirs, tmp_path):
    gone = str(tmp_path / "gone")
    probe = Asked(dirs["one"])
    got = archives.first_holding([str(dirs["live"])], [gone, str(dirs["one"])], probe,
                                 wait_s=WAIT_S)
    assert got.held.location_dir == str(dirs["one"])
    assert got.offline == ((gone, "does not exist"),)
    assert gone not in probe.asked
    assert not got.unknown


def test_an_offline_archive_and_a_miss_give_unknown(dirs):
    probe = Asked()
    with archives.held_tests(never_answer=True):
        got = archives.first_holding([str(dirs["live"])], [str(dirs["one"])], probe,
                                     wait_s=WAIT_S)
    assert got.held is None and got.unknown
    assert got.offline == ((str(dirs["one"]), f"no answer within {WAIT_S:g} s"),)
    assert probe.asked == [str(dirs["live"])]


def test_every_dir_answering_and_none_holding_it_is_not_unknown(dirs):
    probe = Asked()
    got = archives.first_holding([str(dirs["live"])],
                                 [str(dirs["one"]), str(dirs["two"])], probe,
                                 wait_s=WAIT_S)
    assert got.held is None and not got.unknown
    assert len(got.looks) == 3


def test_no_probe_reaches_an_archive_before_its_answer(dirs, monkeypatch):
    events: list[str] = []
    real = archives._spawn

    def told(archive_dir):
        events.append(f"test {archive_dir}")
        return real(archive_dir)

    monkeypatch.setattr(archives, "_spawn", told)

    def probe(location_dir):
        events.append(f"probe {location_dir}")
        return False, None

    one, two = str(dirs["one"]), str(dirs["two"])
    archives.first_holding([], [one, two], probe, wait_s=WAIT_S)
    assert events == [f"test {one}", f"test {two}", f"probe {one}", f"probe {two}"]


def test_a_probe_error_is_the_caller_s(dirs):
    def broken(location_dir):
        raise PermissionError(13, "Permission denied")

    with pytest.raises(PermissionError):
        archives.first_holding([str(dirs["live"])], [], broken)


def test_with_no_archives_nothing_is_tested(dirs, spawned):
    got = archives.first_holding([str(dirs["live"])], [], Asked(), wait_s=WAIT_S)
    assert got.held is None and not got.unknown and spawned == []


# --- the test hold ----------------------------------------------------------------------------

def test_the_hold_reaches_first_holding_and_puts_everything_back(dirs):
    one, two = str(dirs["one"]), str(dirs["two"])
    real = (archives._argv, archives._spawn, archives.KEEP_S, archives.archive_answers)
    started: list[str] = []

    def asleep(archive_dir, *, fresh):
        return None if fresh or archive_dir != one else archives.ArchiveAnswer(
            archive_dir, ok=False, reason="asleep")

    with archives.held_tests(keep_s=0, on_test=started.append, stand_in=asleep):
        got = archives.first_holding([], [one, two], Asked(dirs["two"]), wait_s=WAIT_S)
        assert got.offline == ((one, "asleep"),) and got.held.location_dir == two
        assert started == [two]
        assert archives.archive_answers([one], fresh=True, wait_s=WAIT_S)[one].ok
        assert started == [two, one]
        archives.archive_answers([two], wait_s=WAIT_S)
        assert started == [two, one, two]                 # nothing kept
    assert (archives._argv, archives._spawn, archives.KEEP_S,
            archives.archive_answers) == real
    answer(one)
    assert archives._kept
    archives.forget()
    assert archives._kept == {}
