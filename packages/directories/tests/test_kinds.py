"""The kinds table: shipped media, adding and removing a kind, each setting's rule, the
hook's refusals, and reading a file edited by hand."""

from __future__ import annotations

import json
import os
import sys

import moxi.doctor
import pytest
from moxi.config import ConfigError

from moxi_directories import kinds

from dirs_kit import hide_module, home, moxi_cmd, set_row, unset_row, write_kinds


def records() -> dict:
    import moxi.paths

    file = moxi.paths.Layout("directories").state_dir() / moxi.doctor.RECORDS_FILE
    return json.loads(file.read_text(encoding="utf-8")) if file.exists() else {}


def by_name() -> dict[str, kinds.KindSettings]:
    return {kind.name: kind for kind in kinds.read()}


# --- media, shipped ------------------------------------------------------------------

def test_media_is_there_with_no_file_and_ships_its_settings():
    assert not kinds.path().exists()
    media = by_name()["media"]
    assert media.shipped and media.enabled
    assert media.root == home() / "media"
    assert media.backup == () and media.backed_up_elsewhere is False
    assert (media.versioning, media.cap_mib, media.export) == ("none", 0, False)
    assert (media.backup_retry_minutes, media.backup_timeout_minutes) == (30, 240)
    assert media.start_line == kinds.MEDIA_LINE
    assert not media.runs_command and not media.wants_pass


def test_config_show_lists_every_setting_of_media_as_a_kinds_row():
    code, out, err = moxi_cmd("config", "directories", "show", "--json")
    assert code == 0, err
    items = json.loads(out)
    names = [item["name"] for item in items]
    assert [n for n in names if n.startswith("kinds.media.")] == [
        f"kinds.media.{s}" for s in kinds.SETTINGS]
    assert "backup.session_end" in names and "backup.timer" in names
    root = next(item for item in items if item["name"] == "kinds.media.root")
    assert root["value"] == str(home() / "media") and root["default"] == "~/media"


@pytest.mark.parametrize("text, parts", [
    ("~", ()), ("~/", ()), ("~/media", ("media",)), ("~/media/", ("media",)),
    ("~//media", ("media",)), ("~///a//b", ("a", "b")),
    pytest.param("~\\\\srv\\share", ("srv", "share"),
                  marks=pytest.mark.skipif(os.name != "nt", reason="Windows separator")),
    pytest.param("~/C:/x", ("C:", "x"),
                  marks=pytest.mark.skipif(os.name != "nt", reason="Windows drive")),
])
def test_a_tilde_path_stays_under_home(text, parts):
    assert kinds.expand(text) == str(home()) + "".join(os.sep + part for part in parts)


def test_a_doubled_separator_after_the_tilde_keeps_the_root_under_home():
    assert set_row("media.root", "~//media") == (True, [])
    assert by_name()["media"].root == home() / "media"
    code, out, err = moxi_cmd("config", "directories", "show", "--json")
    assert code == 0, err
    root = next(item for item in json.loads(out) if item["name"] == "kinds.media.root")
    assert root["value"] == str(home() / "media")


def test_a_set_overrides_one_setting_of_a_shipped_kind():
    assert set_row("media.cap_mib", "500") == (True, [])
    media = by_name()["media"]
    assert media.cap_mib == 500 and media.sources["cap_mib"] == "file"
    assert media.sources["root"] == "default"
    assert set_row("media.cap_mib", "500") == (False, [])


# --- adding and removing a kind ------------------------------------------------------

def test_one_set_makes_a_kind_with_every_other_setting_at_its_default():
    code, out, err = moxi_cmd("config", "set", "directories", "kinds.datasets.root",
                              "~/datasets")
    assert code == 0, out + err
    datasets = by_name()["datasets"]
    assert datasets.root == home() / "datasets" and not datasets.shipped
    assert datasets.start_line == "Datasets directory: {dir}"
    assert datasets.held == {"root": "~/datasets"}
    assert [k.name for k in kinds.read()] == ["media", "datasets"]


def test_unsetting_a_kinds_last_row_removes_it_and_a_shipped_kind_stays():
    set_row("datasets.root", "~/datasets")
    set_row("datasets.enabled", "false")
    assert by_name()["datasets"].enabled is False
    unset_row("datasets.enabled")
    unset_row("datasets.root")
    assert "datasets" not in by_name()
    assert "datasets" not in kinds.path().read_text(encoding="utf-8")
    set_row("media.enabled", "off")
    unset_row("media.enabled")
    assert by_name()["media"].enabled is True


def test_unsetting_a_row_the_file_doesnt_hold_changes_nothing():
    assert unset_row("media.backup") == (False, [])


# --- the rules -----------------------------------------------------------------------

@pytest.mark.parametrize(("row", "value", "words"), [
    ("Media2.root", "~/m", "not a directory kind's name"),
    ("a" * 33 + ".root", "~/m", "not a directory kind's name"),
    ("notes.root", "~/n", "the name notes is kept"),
    ("media.colour", "red", "the settings are enabled, root, exclude"),
    ("media.versioning", "git", kinds.GIT_REFUSED),
    ("media.versioning", "svn", "give one of none, git"),
    ("media.start_line", "Media here", "{dir}"),
    ("media.start_line", "Media {dir}\nmore", "more than one line"),
    ("media.start_line", "{dir}" + "x" * 300, "over 300"),
    ("media.backup_retry_minutes", "0", "below 1"),
    ("media.backup_timeout_minutes", "0", "below 1"),
    ("media.cap_mib", "-1", "below 0"),
    ("media.cap_mib", "lots", "not an int"),
    ("media.enabled", "maybe", "not a bool"),
    ("media.backup", "rclone sync", "not one TOML list"),
    ("media.backup", '["rclone", ""]', "empty string"),
    ("media.backup", "[1, 2]", "not a list of strings"),
    ("media.root", "media", "not an absolute path"),
    ("media.exclude", '["relative/x"]', "not an absolute path"),
])
def test_a_set_is_refused_by_its_settings_rule(row, value, words):
    with pytest.raises(ConfigError) as caught:
        set_row(row, value)
    assert words in str(caught.value)
    assert caught.value.key == f"kinds.{row}"
    assert not kinds.path().exists() or row.split(".")[0] not in kinds.raw()


def test_the_cli_refuses_a_bad_row_with_exit_2():
    code, out, err = moxi_cmd("config", "set", "directories", "kinds.media.versioning",
                              "git")
    assert code == 2
    assert kinds.GIT_REFUSED in out + err


def test_a_command_and_backed_up_elsewhere_are_refused_together_in_both_orders():
    set_row("media.backup", '["rclone", "sync", "{root}", "remote:media"]')
    with pytest.raises(ConfigError, match="unset kinds.media.backup first"):
        set_row("media.backed_up_elsewhere", "true")
    unset_row("media.backup")
    set_row("media.backed_up_elsewhere", "true")
    with pytest.raises(ConfigError, match="set kinds.media.backed_up_elsewhere false"):
        set_row("media.backup", '["restic", "backup", "{root}"]')
    assert set_row("media.backup", "[]") == (True, [])


def test_setting_backed_up_elsewhere_clears_the_kinds_backup_record():
    moxi.doctor.record("directories", "media's backup failed", key="backup.media")
    moxi.doctor.record("directories", "other", key="backup.datasets")
    set_row("media.backed_up_elsewhere", "true")
    assert set(records()) == {"backup.datasets"}


@pytest.mark.parametrize("root", ["~", "/"])
def test_a_root_that_is_or_holds_home_is_refused(root):
    if root == "/" and sys.platform == "win32":
        # There `/` is the current drive's root, which need not hold the home.
        root = home().anchor
    with pytest.raises(ConfigError, match="is the home folder or holds it"):
        set_row("media.root", root)


@pytest.mark.parametrize("root", ["~/media", "~/media/sub", "~"])
def test_a_new_kinds_root_nesting_with_medias_is_refused(root):
    with pytest.raises(ConfigError) as caught:
        set_row("datasets.root", root)
    assert "nests with kind media's root" in str(caught.value) or root == "~"
    assert "datasets" not in kinds.raw()


def test_a_root_holding_another_kinds_root_is_refused():
    set_row("datasets.root", "~/big/datasets")
    with pytest.raises(ConfigError, match="nests with kind datasets"):
        set_row("media.root", "~/big")


def test_a_new_kind_whose_default_root_nests_is_refused():
    set_row("media.root", "~/stuff")
    with pytest.raises(ConfigError, match="nests with kind media"):
        set_row("stuff.enabled", "true")


def test_a_root_nesting_with_notes_root_is_refused_while_notes_is_installed(monkeypatch):
    with pytest.raises(ConfigError, match="nests with notes' root"):
        set_row("media.root", "~/notes/media")
    hide_module(monkeypatch, "notes")
    assert set_row("media.root", "~/notes/media") == (True, [])


def test_the_page_rows_mark_a_hand_edited_value_refused():
    write_kinds('[media]\nversioning = "git"\n\n[Bad]\nroot = "~/bad"\n')
    rows = {row["name"]: row for row in kinds.TABLE.keys(os.environ)}
    assert kinds.GIT_REFUSED in rows["media.versioning"]["refused"]
    assert rows["media.root"]["refused"] is None
    assert rows["Bad.root"]["clear_only"] is True
    with pytest.raises(ConfigError, match="git versioning"):
        kinds.read()


def test_a_hand_edited_kind_with_both_reads_and_runs_no_command():
    write_kinds('[media]\nbackup = ["rclone", "sync", "{root}", "r:m"]\n'
                'backed_up_elsewhere = true\n')
    media = by_name()["media"]
    assert media.both and not media.runs_command and not media.wants_pass
    assert any("command is not run" in line for line in kinds.clashes(kinds.read()))


def test_a_file_that_is_no_toml_or_holds_a_bare_value_is_refused():
    write_kinds("[media\n")
    with pytest.raises(ConfigError, match="not valid TOML"):
        kinds.read()
    write_kinds('media = "x"\n')
    with pytest.raises(ConfigError, match="not a kind's table"):
        kinds.read()


def test_export_on_is_set_with_a_warning():
    changed, lines = set_row("media.export", "true")
    assert changed and lines == [f"kinds.media.export is on, and {kinds.NOTHING_EXPORTS}"]


def test_a_backup_program_not_on_path_is_set_with_a_warning():
    changed, lines = set_row("media.backup", '["no-such-backup-tool", "{root}"]')
    assert changed and "no-such-backup-tool is not found on this PATH" in lines[0]


def test_clashes_names_each_nesting_pair_once(monkeypatch):
    hide_module(monkeypatch, "notes")
    write_kinds('[media]\nroot = "~/a"\n\n[datasets]\nroot = "~/a/b"\n')
    assert kinds.clashes(kinds.read()) == [
        f"kind datasets: the root {home() / 'a' / 'b'} nests with kind media's root "
        f"{home() / 'a'}"]
