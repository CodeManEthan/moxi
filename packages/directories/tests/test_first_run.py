"""The root's check before a backup command runs: an automatic pass runs the command only
on a root known to be the folder the last backup that worked was taken of, and the first
run by hand on any other says what it will do and goes on only with a word.

The backup command here is a made-up sync that deletes at the destination, as
`rclone sync` does: a small script this file writes, run with this interpreter. Each
test starts with three files in the backup, and the backup keeps them."""

from __future__ import annotations

import io
import json
import os
import shutil
import sys
import time

import pytest

from moxi.terminal import pasted_line
from moxi_directories import backup, cli, doctor, state

from dirs_kit import home, moxi_cmd, set_row
from test_backup import first_backup, media, media_root, records, with_files

#: A sync that makes the destination hold what the source holds and nothing else. It
#: exits with `MOXI_TEST_SYNC_EXIT` first, changing nothing, when that is set.
SYNC = """\
import os, shutil, sys
code = int(os.environ.get("MOXI_TEST_SYNC_EXIT", "0"))
if code:
    sys.exit(code)
source, destination = sys.argv[1], sys.argv[2]
os.makedirs(destination, exist_ok=True)
for name in os.listdir(destination):
    path = os.path.join(destination, name)
    if os.path.isdir(path) and not os.path.islink(path):
        shutil.rmtree(path)
    else:
        os.remove(path)
for name in os.listdir(source):
    path = os.path.join(source, name)
    if os.path.isdir(path):
        shutil.copytree(path, os.path.join(destination, name))
    else:
        shutil.copy2(path, os.path.join(destination, name))
"""

THREE = ["a.png", "b.png", "c.png"]


@pytest.fixture
def destination(tmp_path):
    """The backup's destination, with the made-up sync set as kind media's command."""
    script = tmp_path / "sync.py"
    script.write_text(SYNC, encoding="utf-8")
    remote = tmp_path / "remote"
    set_row("media.backup", json.dumps([sys.executable, str(script), "{root}",
                                        str(remote)]))
    return remote


def kept(remote) -> list[str]:
    """The files the backup holds, its marker copy left out."""
    if not remote.is_dir():
        return []
    return sorted(name for name in os.listdir(remote) if name != state.MARKER)


def three_backed_up(remote) -> None:
    """Three files in the root, backed up by hand with a word."""
    with_files(*THREE)
    assert first_backup().state == "taken"
    assert kept(remote) == THREE


def empty_root() -> None:
    """The disk that held the root is not mounted: an empty folder is left in its
    place."""
    shutil.rmtree(media_root())
    media_root().mkdir()


def at_terminal(monkeypatch, typed: str | None) -> None:
    """A terminal on both streams, whose input holds `typed`; None is an input that must
    not be read."""
    monkeypatch.setattr(cli, "_at_terminal", lambda: True, raising=False)
    if typed is None:
        monkeypatch.setattr(sys, "stdin", _NoRead())
    else:
        monkeypatch.setattr(sys, "stdin", io.StringIO(typed))


def no_terminal(monkeypatch) -> None:
    monkeypatch.setattr(cli, "_at_terminal", lambda: False, raising=False)
    monkeypatch.setattr(sys, "stdin", _NoRead())


class _NoRead(io.StringIO):
    def readline(self, *args):
        raise AssertionError("the input was read")

    read = readline


# --- the automatic pass ------------------------------------------------------------------

def test_a_new_machine_with_the_same_settings_runs_nothing_by_itself(destination):
    three_backed_up(destination)
    state.state_file("media").unlink()  # a new machine: no state of its own
    shutil.rmtree(media_root())
    with_files("new.png")  # one new file saved in the root there
    assert backup.run_pass("media", settle=False) == 0
    assert kept(destination) == THREE
    assert state.read("media")["asked"]["root"] == str(media_root())


def test_a_second_machine_with_the_same_destination_runs_nothing_by_itself(destination):
    three_backed_up(destination)
    first_state = state.state_file("media").read_bytes()
    media_root().rename(home() / "media-first")
    state.state_file("media").unlink()
    with_files("second.png")  # the second machine's own root and no state
    assert backup.run_pass("media", settle=False) == 0
    assert kept(destination) == THREE
    # The first machine goes on with no word.
    shutil.rmtree(media_root())
    (home() / "media-first").rename(media_root())
    state.state_file("media").write_bytes(first_state)
    with_files("d.png")
    assert backup.run_pass("media", settle=False) == 0
    assert kept(destination) == [*THREE, "d.png"]


def test_a_root_changed_to_an_empty_one_runs_nothing_by_itself(destination):
    three_backed_up(destination)
    set_row("media.root", "~/media-new")
    (home() / "media-new").mkdir()
    assert backup.run_pass("media", settle=False) == 0
    assert kept(destination) == THREE
    held = state.read("media")
    assert held["asked"]["root"] == str(home() / "media-new")
    assert "failed" not in held and "backup.media" not in records()
    row = {r.name: r for r in doctor.rows()}["media: backup"]
    assert row.state == "warn" and "passes run nothing until one by hand" in row.detail
    assert (row.problem, row.fix_words, row.fix_command) == (
        "The root changed after the last backup, so passes run nothing until one by hand",
        "Back it up by hand, which first shows what it will back up and asks",
        pasted_line(["moxi", "directories", "backup", "media"]))


@pytest.mark.parametrize("lost", ["empty", "gone"])
def test_an_unmounted_disk_with_an_empty_or_lost_state_file_runs_nothing(destination,
                                                                          lost):
    three_backed_up(destination)
    empty_root()
    if lost == "empty":
        state.state_file("media").write_bytes(b"")
    else:
        state.state_file("media").unlink()
    assert backup.run_pass("media", settle=False) == 0
    assert kept(destination) == THREE
    if lost == "empty":
        assert state.state_file("media").read_bytes() == b""


def test_a_failed_first_run_and_then_an_unmounted_disk_run_nothing(destination,
                                                                    monkeypatch):
    destination.mkdir()
    for name in THREE:  # the backup a run before this machine left
        (destination / name).write_text(name, encoding="utf-8")
    with_files("a.png")
    monkeypatch.setenv("MOXI_TEST_SYNC_EXIT", "1")
    assert first_backup().state == "failed"
    monkeypatch.delenv("MOXI_TEST_SYNC_EXIT")
    empty_root()
    later = time.time() + 2 * 3600  # past the retry wait
    monkeypatch.setattr(backup, "_now", lambda: later)
    assert backup.run_pass("media", settle=False) == 0
    assert kept(destination) == THREE


def test_the_refusals_fix_leads_no_one_past_the_check(destination, monkeypatch):
    three_backed_up(destination)
    empty_root()
    assert backup.run_pass("media", settle=False) == 1
    # A run by hand without the flag stops, even at a terminal with a yes typed.
    at_terminal(monkeypatch, "y\n")
    code, out, _err = moxi_cmd("directories", "backup", "media")
    assert kept(destination) == THREE
    assert code == 3
    assert os.listdir(media_root()) == []
    # The record's words say to mount the disk, and what the flag does before naming
    # it; the command stands in them whole and is no command of its own.
    record = records()["backup.media"]
    words = record["fix_words"]
    assert words == record["fix"] == backup.marker_words(media())
    assert "fix_command" not in record
    assert words.startswith("Mount the disk that holds the root, or, ")
    says, after = words.split("moxi directories backup media --new-root")
    assert "deletes at the destination" in says and after == ""
    # The refusal the command prints stays as it was.
    assert f"lacks the marker file {state.MARKER}" in out
    assert backup.marker_fix(media()) in out
    assert backup.marker_fix(media()).startswith("mount the disk that holds the root; ")


def test_a_backup_that_works_today_goes_on_with_no_word_and_no_question(destination,
                                                                        monkeypatch):
    with_files(*THREE)
    marker = "0123456789abcdef0123456789abcdef"
    (media_root() / state.MARKER).write_text(marker + "\n", encoding="utf-8")
    found = backup.walk(media_root())
    state.state_file("media").parent.mkdir(parents=True, exist_ok=True)
    state.state_file("media").write_text(json.dumps({
        "measured": {"at": 1.0, "root": str(media_root()), "files": 3,
                     "bytes": found.size_bytes},
        "taken": {"at": 1.0, "root": str(media_root()), "fingerprint": found.fingerprint,
                  "files": 3, "bytes": found.size_bytes,
                  "command": media().backup, "marker": marker},
        "seen": {str(media_root()): True}}, indent=1, sort_keys=True) + "\n",
        encoding="utf-8")
    assert backup.run_pass("media", settle=False) == 0
    assert kept(destination) == THREE
    with_files("d.png")
    at_terminal(monkeypatch, None)
    code, out, _err = moxi_cmd("directories", "backup", "media")
    assert (code, out) == (0, f"media: taken: backed up {media_root()}\n")
    assert kept(destination) == [*THREE, "d.png"]
    assert state.read("media")["taken"]["marker"] == marker


def test_a_marked_root_missing_some_files_is_backed_up_as_it_is(destination):
    three_backed_up(destination)
    (media_root() / "b.png").unlink()
    (media_root() / "c.png").unlink()
    # The marker is still there, so the root is the folder last backed up.
    assert backup.run_pass("media", settle=False) == 0
    assert kept(destination) == ["a.png"]


def test_a_root_whose_marker_could_not_be_written_runs_as_before(destination, monkeypatch):
    with_files(*THREE)

    def unwritable(root):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(state, "write_marker", unwritable)
    assert first_backup().state == "taken"
    assert state.read("media")["taken"]["marker"] is None
    with_files("d.png")
    assert backup.run_pass("media", settle=False) == 0
    assert kept(destination) == [*THREE, "d.png"]


# --- the first run by hand ---------------------------------------------------------------

def test_the_first_run_says_what_it_will_do_and_a_yes_goes_on(destination, monkeypatch):
    with_files(*THREE)
    at_terminal(monkeypatch, "y\n")
    code, out, _err = moxi_cmd("directories", "backup", "media")
    assert code == 0
    lines = out.splitlines()
    assert lines[0] == "media: no backup that worked is recorded on this machine"
    assert lines[1] == f"  the folder: {media_root()}"
    assert lines[2] == "  it holds 3 files, 15 bytes"
    assert lines[3] == "  the last backup that worked: none recorded here"
    assert "deletes at the destination, such as rclone sync, leaves only these files" \
        in lines[4]
    assert lines[5] == (f"back up {media_root()} as it is now? [y/N] media: taken: "
                        f"backed up {media_root()}")
    assert kept(destination) == THREE


@pytest.mark.parametrize("typed", ["n\n", "", "yes please\n"])
def test_a_no_or_the_end_of_the_input_stops_with_exit_3(destination, monkeypatch, typed):
    three_backed_up(destination)
    set_row("media.root", "~/media-new")
    (home() / "media-new").mkdir()
    (home() / "media-new" / "x.png").write_text("x", encoding="utf-8")
    at_terminal(monkeypatch, typed)
    code, out, _err = moxi_cmd("directories", "backup", "media")
    assert code == 3
    assert "media: the root has changed since the last backup that worked" in out
    assert f"  the last backup that worked was of {media_root()}, 3 files" in out
    assert out.rstrip().endswith("media: asked: not run: the answer was no")
    assert kept(destination) == THREE


def test_without_a_terminal_it_needs_the_flag(destination, monkeypatch):
    three_backed_up(destination)
    set_row("media.root", "~/media-new")
    (home() / "media-new").mkdir()
    no_terminal(monkeypatch)
    code, out, _err = moxi_cmd("directories", "backup", "media")
    assert code == 3
    assert "  it is empty: it holds no files" in out
    assert "leaves only these files there: it leaves the destination empty" in out
    assert "give --new-root: moxi directories backup media --new-root" in out
    assert kept(destination) == THREE
    code, out, _err = moxi_cmd("directories", "backup", "media", "--new-root")
    assert code == 0
    assert "  it is empty: it holds no files" in out
    assert out.rstrip().endswith(f"media: taken: backed up {home() / 'media-new'}")
    assert kept(destination) == []
    assert state.read("media")["taken"]["root"] == str(home() / "media-new")
    assert backup.run_pass("media", settle=False) == 0  # the new root is known now


def test_json_never_asks_and_keeps_standard_output_json(destination, monkeypatch):
    with_files(*THREE)
    at_terminal(monkeypatch, None)
    code, out, err = moxi_cmd("directories", "backup", "media", "--json")
    assert code == 3
    [result] = json.loads(out)["results"]
    assert result["state"] == "asked" and "--new-root" in result["detail"]
    assert result["notice"][1] == f"  the folder: {media_root()}"
    assert err.splitlines() == result["notice"]
    code, out, err = moxi_cmd("directories", "backup", "media", "--json", "--new-root")
    assert code == 0
    assert json.loads(out)["results"][0]["state"] == "taken"
    assert "rclone sync" in err
    assert kept(destination) == THREE


def test_the_flag_takes_one_kind_and_no_kind_stops_only_for_the_unknown_roots(
        destination, monkeypatch):
    three_backed_up(destination)
    set_row("datasets.root", "~/datasets")
    set_row("datasets.backup", json.dumps([sys.executable, "-c", "pass"]))
    (home() / "datasets").mkdir()
    (home() / "datasets" / "d.csv").write_text("d", encoding="utf-8")
    at_terminal(monkeypatch, None)
    code, out, err = moxi_cmd("directories", "backup", "--new-root")
    assert code == 2 and "--new-root goes with one KIND" in err
    with_files("d.png")
    code, out, _err = moxi_cmd("directories", "backup")
    assert code == 3
    assert f"media: taken: backed up {media_root()}" in out
    assert "datasets: no backup that worked is recorded on this machine" in out
    assert "datasets: asked: the command is not run: " in out
    assert "taken" not in state.read("datasets")
    assert kept(destination) == [*THREE, "d.png"]


def test_a_missing_marker_by_hand_takes_the_flag_and_then_writes_a_new_one(destination,
                                                                           monkeypatch):
    three_backed_up(destination)
    old = state.read("media")["taken"]["marker"]
    empty_root()
    with_files("only.png")
    no_terminal(monkeypatch)
    code, out, _err = moxi_cmd("directories", "backup", "media")
    assert code == 3 and kept(destination) == THREE
    code, out, _err = moxi_cmd("directories", "backup", "media", "--new-root")
    assert code == 0
    taken = state.read("media")["taken"]
    assert taken["marker"] == state.read_marker(media_root()) != old
    assert taken["root"] == str(media_root())
    assert kept(destination) == ["only.png"]


# --- a state file that can't be read ------------------------------------------------------

def unreadable_cases():
    yield "not JSON", b"{not json"
    yield "not an object", b"[1, 2]\n"
    yield "empty", b""


@pytest.mark.parametrize(("label", "data"), list(unreadable_cases()))
def test_a_pass_leaves_a_state_file_that_cant_be_read_as_it_is(destination, label, data):
    three_backed_up(destination)
    with_files("d.png")
    file = state.state_file("media")
    file.write_bytes(data)
    assert backup.run_pass("media", settle=False) == 0
    state.note_seen("media", media_root() / "elsewhere")
    assert file.read_bytes() == data
    assert kept(destination) == THREE
    with pytest.raises(state.Unreadable):
        state.read("media", strict=True)
    assert state.read("media") == {}
    row = {r.name: r for r in doctor.rows()}["media: backup"]
    assert row.state == "warn" and f"the state file {file} can't be read" in row.detail


@pytest.mark.skipif(os.name == "nt" or os.geteuid() == 0,
                    reason="a mode that refuses reads needs POSIX and a user not root")
def test_a_state_file_with_no_read_permission_is_left_as_it_is(destination):
    three_backed_up(destination)
    with_files("d.png")
    file = state.state_file("media")
    data = file.read_bytes()
    file.chmod(0)
    try:
        assert backup.run_pass("media", settle=False) == 0
        with pytest.raises(state.Unreadable) as exc:
            state.change("media", lambda held: held)
        assert "can't be opened" in exc.value.why
    finally:
        file.chmod(0o600)
    assert file.read_bytes() == data
    assert kept(destination) == THREE


def test_by_hand_names_the_unreadable_file_and_writes_a_fresh_one_after_a_word(
        destination, monkeypatch):
    three_backed_up(destination)
    file = state.state_file("media")
    file.write_bytes(b"{not json")
    no_terminal(monkeypatch)
    code, out, _err = moxi_cmd("directories", "backup", "media")
    assert code == 3
    assert f"media: the state file {file} can't be read (it is not JSON)" in out
    assert "  the last backup that worked is not known" in out
    assert file.read_bytes() == b"{not json"
    code, out, _err = moxi_cmd("directories", "backup", "media", "--new-root")
    assert code == 0
    assert state.read("media", strict=True)["taken"]["files"] == 3
    assert backup.by_hand("media").state == "taken"
