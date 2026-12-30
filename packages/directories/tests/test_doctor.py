"""Doctor's rows: the kinds file, each kind's root, backup, folders outside the root, size
and export, and the backup timer; the backup row never ok with changes not taken, and a
kind backed up elsewhere ok with no walk."""

from __future__ import annotations

import io
import shutil
from contextlib import redirect_stdout
from dataclasses import replace
from types import SimpleNamespace

import moxi.cli
import moxi.doctor
from moxi import files
from moxi.terminal import pasted_line

from moxi_directories import backup, doctor, kinds, state

from dirs_kit import home, moxi_cmd, set_row, write_kinds
from test_backup import agree, media, media_root, recorder, records, runs, with_files
from test_cli import stand_in_projects


def rows() -> dict:
    return {row.name: row for row in doctor.rows()}


def said(row) -> tuple:
    """A row's sentence, its words and its command as this system's shell line."""
    return row.problem, row.fix_words, row.fix_command


BY_HAND = pasted_line(["moxi", "directories", "backup", "media"])
ASKS = "Back it up by hand, which first shows what it will back up and asks"


def counting_walks(monkeypatch) -> list:
    walked = []
    real = backup.walk

    def walk(root):
        walked.append(root)
        return real(root)

    monkeypatch.setattr(backup, "walk", walk)
    return walked


# --- the kinds file -----------------------------------------------------------------------

def test_the_kinds_row_names_the_kinds_and_fails_on_a_file_that_cant_be_read():
    row = rows()["kinds"]
    assert (row.state, row.detail) == ("ok", "1 directory kind: media")
    write_kinds("[media\n")
    found = list(doctor.rows())
    assert [(row.name, row.state) for row in found] == [("kinds", "fail")]
    assert "can't be read" in found[0].detail
    # The ConfigError's own fix stays whole, beside the sentence.
    assert found[0].problem == ("The directory kinds file cannot be used, so no kind is read "
                                "from it")
    assert found[0].fix == "fix the file, or remove it"
    assert (found[0].fix_words, found[0].fix_command) == (None, None)


def test_a_hand_edited_clash_fails_the_kinds_row():
    write_kinds('[media]\nroot = "~"\n')
    row = rows()["kinds"]
    assert row.state == "fail"
    assert "is the home folder or holds it" in row.detail
    assert said(row) == (
        "The directory kinds file holds a value that moxi config set directories would "
        "have refused",
        "Change the setting the detail names, with moxi config set directories or in the "
        f"kinds file at {kinds.path()}", None)
    write_kinds('[media]\nroot = "~/media"\n[datasets]\nroot = "~/media/data"\n')
    row = rows()["kinds"]
    assert row.state == "fail" and "nests with kind media's root" in row.detail
    write_kinds('[media]\nroot = "~/media"\n[datasets]\nroot = "~/media/data"\n'
                '[photos]\nroot = "~/media/photos"\n')
    row = rows()["kinds"]
    assert row.detail.count("nests with") == 2
    assert said(row) == (
        "The directory kinds file holds values that moxi config set directories would "
        "have refused",
        "Change each setting the detail names, with moxi config set directories or in the "
        f"kinds file at {kinds.path()}", None)


def test_a_bad_path_value_fails_the_kinds_and_held_rows_with_no_word_of_a_clash():
    write_kinds('[media]\nroot = "relative/path"\n')
    found = rows()
    row = found["kinds"]
    assert row.state == "fail" and "is not an absolute path" in row.detail
    assert said(row) == (
        "The directory kinds file holds a value that moxi config set directories would "
        "have refused",
        "Change the setting the detail names, with moxi config set directories or in the "
        f"kinds file at {kinds.path()}", None)
    held = found["media: held"]
    assert held.state == "fail" and held.detail == row.detail
    assert said(held) == (
        "This directory kind is not used, because the detail names a setting that cannot "
        "stand as it is",
        f"Change that setting with moxi config set directories, or in the kinds file at "
        f"{kinds.path()}", None)
    for text in (row.problem, row.fix_words, held.problem, held.fix_words):
        assert "clash" not in text and "move the root" not in text
        assert "two settings" not in text


def test_the_kinds_row_says_to_unset_one_of_two_settings_only_for_a_kind_with_both():
    write_kinds(f"[media]\nbackup = {recorder()}\nbacked_up_elsewhere = true\n")
    assert said(rows()["kinds"]) == (
        "The directory kinds file holds a value that moxi config set directories would "
        "have refused",
        "Unset one of the two settings, with moxi config set directories or in the kinds "
        f"file at {kinds.path()}", None)
    write_kinds(f"[media]\nbackup = {recorder()}\nbacked_up_elsewhere = true\n"
                f"[photos]\nbackup = {recorder()}\nbacked_up_elsewhere = true\n")
    assert said(rows()["kinds"])[1] == (
        "Unset one of the two settings of each kind the detail names, with moxi config "
        f"set directories or in the kinds file at {kinds.path()}")
    write_kinds(f'[media]\nroot = "relative/path"\nbackup = {recorder()}\n'
                "backed_up_elsewhere = true\n")
    row = rows()["kinds"]
    assert row.detail.count("; kind media") == 1
    assert said(row) == (
        "The directory kinds file holds values that moxi config set directories would "
        "have refused",
        "Change each setting the detail names, and for a kind that holds both, unset one "
        "of the two, with moxi config set directories or in the kinds file at "
        f"{kinds.path()}", None)


def test_a_hand_edited_kind_with_both_fails_the_kinds_row_and_runs_no_command():
    write_kinds(f"[media]\nbackup = {recorder()}\nbacked_up_elsewhere = true\n")
    with_files("a.png")
    found = rows()
    assert found["kinds"].state == "fail"
    assert "its command is not run" in found["kinds"].detail
    assert found["media: backup"].state == "ok"
    assert "backed_up_elsewhere" in found["media: backup"].detail
    assert backup.go_round(media(), automatic=True).state == "skipped"
    assert runs() == []


def test_a_kind_turned_off_gives_one_off_row():
    set_row("datasets.root", "~/datasets")
    set_row("datasets.enabled", "false")
    found = list(doctor.rows())
    assert [row.name for row in found if row.name.startswith("datasets")] == ["datasets"]
    off = rows()["datasets"]
    assert off.state == "off" and off.fix.endswith("kinds.datasets.enabled true")


# --- root ------------------------------------------------------------------------------------

def test_the_root_row_is_ok_whether_or_not_the_root_exists():
    row = rows()["media: root"]
    assert row.state == "ok" and "not made yet" in row.detail
    with_files("a.png")
    row = rows()["media: root"]
    assert (row.state, row.detail) == ("ok", str(media_root()))


# --- backup ----------------------------------------------------------------------------------

def test_a_kind_with_neither_a_command_nor_the_setting_is_warned():
    row = rows()["media: backup"]
    assert row.state == "warn"
    assert row.detail == "not set: media is not backed up"
    assert said(row) == (
        "No backup command is set, so this directory kind is not backed up",
        "Set a command with moxi config set directories kinds.media.backup "
        "'[\"PROGRAM\", \"ARG\", \"{root}\"]', or, when you back the root up some other "
        "way, with moxi config set directories kinds.media.backed_up_elsewhere true", None)


def test_a_kind_backed_up_elsewhere_is_ok_naming_the_setting_with_no_walk(monkeypatch):
    with_files("a.png")
    moxi.doctor.record("directories", "old failure", key="backup.media")
    set_row("media.backed_up_elsewhere", "true")
    walked = counting_walks(monkeypatch)
    found = rows()
    row = found["media: backup"]
    assert (row.state, row.detail) == (
        "ok", "backed up outside Moxi, by kinds.media.backed_up_elsewhere")
    assert walked == []
    assert not any(r.state in ("warn", "fail") for r in found.values())
    assert "backup.media" not in records()


def test_a_program_not_found_is_warned():
    set_row("media.backup", '["no-such-backup-program-here", "{root}"]')
    with_files("a.png")
    row = rows()["media: backup"]
    assert row.state == "warn"
    assert "no-such-backup-program-here is not found on this PATH" in row.detail
    assert said(row) == (
        "The backup program is not found here, so a backup of this kind cannot run",
        "Install the program, or give its absolute path as the first word of "
        "kinds.media.backup", None)


def test_a_state_file_that_cant_be_read_asks_for_a_run_by_hand():
    set_row("media.backup", recorder())
    with_files("a.png")
    state.state_file("media").parent.mkdir(parents=True, exist_ok=True)
    state.state_file("media").write_text("{not json", encoding="utf-8")
    row = rows()["media: backup"]
    assert row.state == "warn" and "can't be read" in row.detail
    assert said(row) == (
        "The record of the last backup cannot be read, so passes run nothing",
        f"{ASKS}, then writes a fresh record before it runs the command", BY_HAND)


def test_the_backup_row_is_ok_only_when_a_walk_matches_the_last_taken_state():
    set_row("media.backup", recorder())
    row = rows()["media: backup"]
    assert (row.state, row.detail) == ("ok", f"nothing saved yet: {media_root()} doesn't "
                                             "exist")
    with_files("a.png")
    row = rows()["media: backup"]
    assert row.state == "warn" and "no backup has worked" in row.detail
    assert "passes run nothing until one by hand" in row.detail
    assert said(row) == (
        "No backup of this directory kind has worked here yet, so passes run nothing until "
        "one by hand", ASKS, BY_HAND)
    assert backup.by_hand("media", on_new_root=agree).state == "taken"
    row = rows()["media: backup"]
    assert row.state == "ok" and row.detail.startswith("backed up at ")
    assert said(row) == (None, None, None)
    with_files("b.png")
    row = rows()["media: backup"]
    assert row.state == "warn"
    assert "are not backed up yet" in row.detail
    assert said(row) == ("Changes since the last backup are not backed up yet",
                         "Back them up now", BY_HAND)


def test_a_root_taken_with_no_marker_and_then_gone_has_nothing_to_back_up(monkeypatch):
    set_row("media.backup", recorder())
    with_files("a.png")
    monkeypatch.setattr(state, "write_marker", _no_marker)
    backup.by_hand("media", on_new_root=agree)
    assert state.read("media")["taken"]["marker"] is None
    shutil.rmtree(media_root())
    row = rows()["media: backup"]
    assert row.state == "warn" and "are not backed up yet" in row.detail
    assert said(row) == (
        "The root folder that was backed up is missing, so passes have nothing to back up",
        "Mount the disk that holds the root, or, if its files are in another folder now, "
        "make that folder the root with moxi config set directories kinds.media.root FOLDER",
        None)


def _no_marker(root):
    raise OSError("no marker here")


def test_a_changed_command_reads_as_not_taken():
    set_row("media.backup", recorder())
    with_files("a.png")
    backup.by_hand("media", on_new_root=agree)
    set_row("media.backup", recorder("new-remote"))
    row = rows()["media: backup"]
    assert row.state == "warn"
    assert "the backup command changed" in row.detail
    assert said(row) == (
        "The backup command changed after the last backup, and the new command has not "
        "run yet", "Run the new command now", BY_HAND)


def test_a_new_root_reads_as_not_taken():
    set_row("media.backup", recorder())
    with_files("a.png")
    backup.by_hand("media", on_new_root=agree)
    set_row("media.root", "~/media-new")
    (home() / "media-new").mkdir()
    row = rows()["media: backup"]
    assert row.state == "warn"
    assert f"the root is now {home() / 'media-new'}" in row.detail
    assert said(row) == (
        "The root changed after the last backup, so passes run nothing until one by hand",
        ASKS, BY_HAND)


def test_a_root_missing_its_marker_is_warned_with_the_fix():
    set_row("media.backup", recorder())
    with_files("a.png")
    backup.by_hand("media", on_new_root=agree)
    shutil.rmtree(media_root())
    media_root().mkdir()
    row = rows()["media: backup"]
    assert row.state == "warn"
    assert state.MARKER in row.detail and "a disk not mounted?" in row.detail
    # The command that backs up the folder as it is stands in the words, after what it
    # does, and is no command of its own.
    flag = pasted_line(["moxi", "directories", "backup", "media", "--new-root"])
    assert said(row) == (
        "The root folder is not the folder last backed up, perhaps a disk not mounted, so "
        "passes run nothing",
        "Mount the disk that holds the root, or, if this folder is the root now, back it "
        "up as it is now, so that a command that deletes at the destination (such as rclone "
        f"sync) leaves only its files there: {flag}", None)
    assert backup.go_round(media(), automatic=True).state == "refused"
    record = records()["backup.media"]
    assert (record["problem"], record["fix_words"]) == (row.problem, row.fix_words)
    assert record["fix"] == row.fix and "fix_command" not in record
    shutil.rmtree(media_root())
    row = rows()["media: backup"]
    assert row.state == "warn" and "is missing, though the backup at" in row.detail
    assert said(row) == (
        "The root folder that was backed up is missing, perhaps on a disk not mounted, so "
        "passes run nothing",
        "Mount the disk that holds the root, or, if you removed it on purpose, make the "
        "folder and back it up as it is now, so that a command that deletes at the "
        f"destination (such as rclone sync) leaves only its files there: {flag}", None)


def test_a_failed_run_shows_as_the_cores_record_row(monkeypatch):
    monkeypatch.setenv("MOXI_TEST_EXIT", "3")
    set_row("media.backup", recorder())
    with_files("a.png")
    assert backup.by_hand("media", on_new_root=agree).state == "failed"
    assert rows()["media: backup"].state == "warn"
    code, out, err = moxi_cmd("doctor", "directories")
    assert "the backup failed: exited 3" in out + err
    assert "media: backup" in out + err
    assert "The last backup run of this directory kind failed" in out + err
    record = records()["backup.media"]
    assert (record["problem"], record["fix_words"], record["fix_command"]) == (
        "The last backup run of this directory kind failed",
        "Mend what the reason names, then back it up again by hand",
        ["moxi", "directories", "backup", "media"])


def test_doctor_tries_no_lock(monkeypatch):
    set_row("media.backup", recorder())
    set_row("media.cap_mib", "1")
    with_files("a.png")

    def no_lock(*args, **kwargs):
        raise AssertionError("doctor took a lock")

    monkeypatch.setattr(files, "lock", no_lock)
    assert rows()["media: backup"].state == "warn"


# --- outside the root ----------------------------------------------------------------------

def test_the_outside_root_row_is_only_for_a_kind_with_a_command_a_cap_or_the_setting():
    assert "media: outside root" not in rows()
    set_row("media.cap_mib", "10")
    row = rows()["media: outside root"]
    assert (row.state, row.detail) == ("ok", f"every folder of media is under "
                                             f"{media_root()}")


def test_the_outside_root_row_names_project_dirs_and_what_they_miss(monkeypatch):
    set_row("media.backup", recorder())
    elsewhere = home() / "big" / "alpha"
    stand_in_projects(monkeypatch, SimpleNamespace(
        key="alpha", root=str(home() / "code" / "alpha"), dirs={"media": str(elsewhere)}))
    row = rows()["media: outside root"]
    assert row.state == "warn"
    assert row.detail == f"project alpha's folder {elsewhere}: not backed up"
    one = (f"Move the project folder's files under {media_root()}, then run moxi projects "
           "set KEY --no-dir media with that project's key")
    assert said(row) == ("A project folder of this kind is outside its root, so it is not "
                         "backed up", one, None)
    set_row("media.cap_mib", "10")
    assert rows()["media: outside root"].problem == (
        "A project folder of this kind is outside its root, so it misses its backup and cap")
    set_row("media.backup", "[]")
    assert rows()["media: outside root"].problem == (
        "A project folder of this kind is outside its root, so it is not counted in its cap")
    set_row("media.cap_mib", "0")
    set_row("media.backed_up_elsewhere", "true")
    row = rows()["media: outside root"]
    assert row.state == "warn"
    assert row.detail == f"project alpha's folder {elsewhere}: outside the root {media_root()}"
    assert said(row) == ("A project folder of this kind is outside its root, so a backup of "
                         "the root made outside Moxi misses it", one, None)


def test_the_outside_root_row_has_one_sentence_for_several_project_dirs(monkeypatch):
    set_row("media.backup", recorder())
    stand_in_projects(monkeypatch, *(SimpleNamespace(
        key=key, root=str(home() / "code" / key), dirs={"media": str(home() / "big" / key)})
        for key in ("alpha", "beta")))
    row = rows()["media: outside root"]
    assert row.state == "warn"
    assert "project alpha's folder" in row.detail and "project beta's folder" in row.detail
    assert said(row) == (
        "Project folders of this kind are outside its root, so they are not backed up",
        f"Move each project folder's files under {media_root()}, then run moxi projects set "
        "KEY --no-dir media with each project's key", None)


def test_the_outside_root_row_names_an_old_root_still_holding_files():
    set_row("media.backup", recorder())
    with_files("a.png")
    backup.by_hand("media", on_new_root=agree)
    set_row("media.root", "~/media-new")
    row = rows()["media: outside root"]
    assert row.state == "warn"
    assert f"the old root {media_root()}, which still holds files" in row.detail
    assert said(row) == ("The old root of this kind still holds files, so they are not "
                         "backed up",
                         f"Move the old root's files into {home() / 'media-new'}", None)


def test_the_outside_root_row_names_project_dirs_and_an_old_root_together(monkeypatch):
    set_row("media.backup", recorder())
    with_files("a.png")
    backup.by_hand("media", on_new_root=agree)
    set_row("media.root", "~/media-new")
    elsewhere = home() / "big" / "alpha"
    stand_in_projects(monkeypatch, SimpleNamespace(
        key="alpha", root=str(home() / "code" / "alpha"), dirs={"media": str(elsewhere)}))
    row = rows()["media: outside root"]
    assert f"project alpha's folder {elsewhere}" in row.detail and "the old root" in row.detail
    new_root = home() / "media-new"
    assert said(row) == (
        "Project folders and an old root hold files outside this kind's root, so they are "
        "not backed up",
        f"Move the project folder's files under {new_root}, then run moxi projects set KEY "
        f"--no-dir media with that project's key; also move the old root's files into "
        f"{new_root}", None)


def test_the_outside_root_row_warns_when_projects_cant_be_read():
    import moxi.paths

    set_row("media.backed_up_elsewhere", "true")
    store = moxi.paths.Layout("projects").data_dir() / "projects.db"
    store.parent.mkdir(parents=True, exist_ok=True)
    store.write_bytes(b"not a database" * 100)
    row = rows()["media: outside root"]
    assert row.state == "warn"
    assert "projects could not be read" in row.detail
    assert "would go unnamed" in row.detail
    assert said(row) == ("Projects could not be read, so a project folder outside this "
                         "kind's root would go unnamed", "See why projects could not be read",
                         pasted_line(["moxi", "doctor", "projects"]))


# --- size ---------------------------------------------------------------------------------

def test_the_size_row_appears_with_a_cap_and_warns_past_it_naming_the_largest_dirs(
        monkeypatch):
    assert "media: size" not in rows()
    set_row("media.cap_mib", "1")
    assert rows()["media: size"].detail == "nothing saved yet; the cap is 1 MiB"
    for name, size in (("code/alpha/a.bin", 900_000), ("code/alpha/sub/b.bin", 300_000),
                       ("code/beta/c.bin", 200_000), ("notes/d.bin", 100_000),
                       ("misc/e.bin", 50_000)):
        target = media_root() / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"x" * size)
    row = rows()["media: size"]
    assert row.state == "warn"
    assert "past its cap of 1 MiB" in row.detail
    alpha, beta, notes = (media_root() / "code" / "alpha", media_root() / "code" / "beta",
                          media_root() / "notes")
    assert f"the largest folders: {alpha} (1.1 MiB), {beta} (0.2 MiB), {notes} (0.1 MiB)" \
        in row.detail
    assert said(row) == ("This directory kind holds more than its size cap",
                         f"Move or remove files under {media_root()}, or raise the cap with "
                         "moxi config set directories kinds.media.cap_mib MIB", None)
    set_row("media.cap_mib", "5")
    row = rows()["media: size"]
    assert (row.state, row.detail) == ("ok", "1.5 MiB of its cap of 5 MiB")


def test_each_root_is_walked_once_for_the_backup_and_size_rows(monkeypatch):
    set_row("media.cap_mib", "1")
    set_row("media.backup", recorder())
    with_files("a.png")
    backup.by_hand("media", on_new_root=agree)
    walked = counting_walks(monkeypatch)
    found = rows()
    assert found["media: backup"].state == "ok"
    assert found["media: size"].state == "ok"
    assert walked == [media_root()]


def test_a_capped_kind_backed_up_elsewhere_is_walked_once_for_its_size(monkeypatch):
    set_row("media.cap_mib", "1")
    set_row("media.backed_up_elsewhere", "true")
    (media_root()).mkdir()
    (media_root() / "big.bin").write_bytes(b"x" * 2 * state.MIB)
    walked = counting_walks(monkeypatch)
    found = rows()
    assert found["media: backup"].state == "ok"
    assert found["media: size"].state == "warn"
    assert walked == [media_root()]


def test_names_that_are_not_valid_unicode_are_counted_in_a_names_row(monkeypatch):
    with_files("a.png")
    assert "media: names" not in rows()
    real = backup.walk
    monkeypatch.setattr(backup, "walk", lambda root: replace(real(root), odd_names=2))
    set_row("media.backup", recorder())
    row = rows()["media: names"]
    assert row.state == "warn"
    assert row.detail.startswith(f"2 names under {media_root()} are not valid Unicode")
    assert said(row) == ("Some file names under this kind's root are not valid Unicode, "
                         "which a backup program can skip or refuse",
                         "Rename them in your file manager", None)
    monkeypatch.setattr(backup, "walk", lambda root: replace(real(root), odd_names=1))
    assert said(rows()["media: names"]) == (
        "A file name under this kind's root is not valid Unicode, which a backup program "
        "can skip or refuse", "Rename it in your file manager", None)
    set_row("media.backup", "[]")
    assert "media: names" not in rows()


def test_a_largest_dir_whose_name_is_not_valid_unicode_prints_escaped(monkeypatch):
    set_row("media.cap_mib", "1")
    media_root().mkdir()
    big = 3 * state.MIB
    monkeypatch.setattr(backup, "walk", lambda root: backup.Walk(
        "x", 2, 2 * big, {("big\udcff",): big, ("odd\ud800",): big}, 2))
    row = rows()["media: size"]
    assert row.state == "warn"
    assert f"{media_root() / 'big'}\\udcff (3.0 MiB)" in row.detail
    assert f"{media_root() / 'odd'}\\ud800 (3.0 MiB)" in row.detail
    out = io.TextIOWrapper(io.BytesIO(), encoding="utf-8", errors="strict")
    with redirect_stdout(out):
        moxi.cli.main(["doctor", "directories"])
    out.seek(0)
    printed = out.read()
    assert "media: size" in printed and "media: names" in printed


def test_largest_takes_the_top_dirs_that_hold_files():
    found = backup.Walk("x", 0, 0, {("code",): 30, ("code", "alpha"): 20,
                                    ("code", "alpha", "sub"): 5, ("code", "beta"): 10,
                                    ("loose",): 4})
    assert doctor.largest(found) == [(("code", "alpha"), 20), (("code", "beta"), 10),
                                     (("loose",), 4)]


# --- export and the timer ---------------------------------------------------------------

def test_export_on_is_warned():
    assert "media: export" not in rows()
    set_row("media.export", "true")
    row = rows()["media: export"]
    assert row.state == "warn" and "nothing exports directories kinds yet" in row.detail
    assert said(row) == (
        "Export is on for this directory kind, but nothing exports a kind yet",
        "Turn export off for this kind",
        pasted_line(["moxi", "config", "set", "directories", "kinds.media.export", "false"]))


def test_the_backup_timer_row_says_when_passes_run_for_a_kind_with_a_command(monkeypatch):
    from moxi_directories import settings

    assert "backup timer" not in rows()
    set_row("media.backup", recorder())
    row = rows()["backup timer"]
    assert row.state == "off" and "after session turns only" in row.detail
    assert row.fix == "moxi config set directories backup.timer true"
    code, out, err = moxi_cmd("config", "set", "directories", "backup.session_end", "false")
    assert code == 0, out + err
    assert "only moxi directories backup runs a backup" in rows()["backup timer"].detail
    # Turning a timer on is for the person at the keyboard, so the test reads it as on.
    monkeypatch.setattr(settings, "read", lambda: {"backup.timer": True,
                                                   "backup.session_end": True})
    assert rows()["backup timer"].state == "ok"


def test_the_backup_timer_row_fails_with_the_configs_own_fix(monkeypatch):
    from moxi.config import ConfigError

    from moxi_directories import settings

    set_row("media.backup", recorder())

    def unreadable():
        raise ConfigError("directories.toml", None, "is not valid TOML", "fix the file")

    monkeypatch.setattr(settings, "read", unreadable)
    row = rows()["backup timer"]
    assert row.state == "fail" and "is not valid TOML" in row.detail
    assert row.problem == ("The directories settings cannot be read, so the backup timer's "
                           "switch is not known")
    assert (row.fix, row.fix_words, row.fix_command) == ("fix the file", None, None)


def test_the_announcement_gives_the_short_line_and_the_timers_words():
    from moxi import modules, units

    from moxi_directories import module as announcement

    assert announcement.SHORT_SUMMARY == "named folders for every project, such as media"
    assert announcement.ANNOUNCES == 6
    timer = announcement.TIMERS["backup"]
    assert timer["title"] == "Directory backups"
    assert timer["purpose"] == ("Backs up each directory kind's root with the command you "
                                "set, outside agent sessions, and measures each root for its "
                                "size cap.")
    assert "needed_by" not in timer
    assert modules.words_schema_problem("TIMERS['backup']", "timer", timer, 6) is None
    found = modules.load("directories")
    assert found.ok, found.reason
    # The words ride along: no unit file and no digest changes with them.
    bare = {k: v for k, v in timer.items() if k not in ("title", "purpose")}
    assert units.digest(timer) == units.digest(bare)
