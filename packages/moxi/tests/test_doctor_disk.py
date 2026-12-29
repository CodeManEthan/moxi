"""The doctor's disk row and its setting, `disk.min_free_gib`. Every figure here is a
stand-in's, so no test reads how full this machine is."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from moxi import cli, config, paths
from moxi.doctor import _run

GIB = 1024 ** 3


class Disks:
    """Stand-ins for the two reads `disk_row` makes. `of` maps a folder to its disk's
    name; a path is on the disk of the longest folder that holds it, else on `root`.
    `sizes` maps a disk's name to its `(total, free)` in GiB, or to an `OSError`."""

    def __init__(self, sizes, of=None):
        self.sizes = sizes
        self.of = {str(place): name for place, name in (of or {}).items()}
        self.read: list[str] = []

    def device(self, path: str) -> str:
        best = ""
        for place in self.of:
            if (path == place or Path(place) in Path(path).parents) and len(place) > len(best):
                best = place
        return self.of.get(best, "root")

    def usage(self, path: str) -> tuple[int, int, int]:
        name = self.device(path)
        self.read.append(name)
        size = self.sizes[name]
        if isinstance(size, OSError):
            raise size
        total, free = size
        return int(total * GIB), int((total - free) * GIB), int(free * GIB)


@pytest.fixture
def homes(tmp_path, monkeypatch):
    """A home folder and a Moxi home under the test's own folder: `(home, moxi_home)`."""
    home, moxi_home = tmp_path / "own-home", tmp_path / "moxi-home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("MOXI_HOME", str(moxi_home))
    return home, moxi_home


def _made(place: Path) -> Path:
    """`place`, made: one that does not exist is read at its parent."""
    place.mkdir(parents=True, exist_ok=True)
    return place


def _row(disks: Disks):
    return _run.disk_row(usage=disks.usage, device=disks.device)


def _limit(value) -> None:
    assert cli.main(["config", "set", "moxi", "disk.min_free_gib", str(value)]) == 0


def test_the_setting_ships_as_no_limit_with_its_page_fields(homes):
    schema = config._core_schema()
    key = schema.keys["disk.min_free_gib"]
    assert (key.type, key.default) == ("float", 0.0)
    assert config.load("moxi", schema)["disk.min_free_gib"] == 0.0
    assert (key.group, key.label, key.unit, key.common) == ("Disk", "Disk kept free", "GiB", None)
    assert key.line == ("In GiB; moxi doctor fails its disk line when less is free. "
                        "0 sets no limit.")
    # The page shows sections in the file's order: Disk comes right after Memory gate.
    groups = list(dict.fromkeys(k.group for k in schema.keys.values() if k.group))
    assert groups[groups.index("Memory gate") + 1] == "Disk"
    assert [name for name, k in schema.keys.items() if k.group == "Disk"] == ["disk.min_free_gib"]


def test_no_limit_is_ok_and_says_none_is_set(homes):
    row = _row(Disks({"root": (641, 81)}))
    assert (row.module, row.name, row.state) == ("moxi", "disk", "ok")
    assert row.detail == ("81.0 GiB of 641 GiB free on the disk of your home folder; "
                          "no limit is set (disk.min_free_gib)")
    assert (row.fix, row.problem) == (None, None)


def test_no_limit_never_fails_however_little_is_free(homes):
    row = _row(Disks({"root": (641, 0)}))
    assert row.state == "ok"
    assert row.detail.startswith("0.0 GiB of 641 GiB free on the disk of your home folder")


def test_a_limit_below_what_is_free_is_ok_and_names_it(homes, capsys):
    _limit(60)
    row = _row(Disks({"root": (641, 81)}))
    assert row.state == "ok"
    assert row.detail == ("81.0 GiB of 641 GiB free on the disk of your home folder; "
                          "the limit is 60 GiB")


def test_a_limit_above_what_is_free_fails_with_its_fix(homes, capsys):
    _limit(60)
    row = _row(Disks({"root": (641, 52.3)}))
    assert row.state == "fail"
    assert row.detail == ("52.3 GiB of 641 GiB free on the disk of your home folder, "
                          "under your limit of 60 GiB")
    assert row.problem == ("The disk is running out of room. When it is full, Moxi can't "
                           "save messages, records or work")
    assert row.fix_words == "Free some space on it, or lower disk.min_free_gib"
    assert row.fix == row.fix_words and row.fix_command is None


def test_free_space_level_with_the_limit_is_ok(homes, capsys):
    _limit(60)
    assert _row(Disks({"root": (641, 60)})).state == "ok"


def test_a_limit_with_a_fraction_is_shown_as_set(homes, capsys):
    _limit(0.5)
    row = _row(Disks({"root": (8, 0.25)}))
    assert row.state == "fail"
    assert row.detail.endswith("under your limit of 0.5 GiB")


def test_of_two_disks_the_line_names_the_one_with_less_room(homes, capsys):
    _, moxi_home = homes
    disks = Disks({"root": (641, 300), "small": (100, 12.5)},
                  of={_made(moxi_home / "state"): "small"})
    row = _row(disks)
    assert row.state == "ok"
    assert row.detail == ("12.5 GiB of 100 GiB free on the disk of Moxi's state folder; "
                          "no limit is set (disk.min_free_gib)")
    # One read per disk, however many folders are on it.
    assert sorted(disks.read) == ["root", "small"]
    _limit(60)
    row = _row(disks)
    assert row.state == "fail"
    assert row.detail == ("12.5 GiB of 100 GiB free on the disk of Moxi's state folder, "
                          "under your limit of 60 GiB")
    # The home folder's disk is named when it is the one with less.
    row = _row(Disks({"root": (641, 5), "small": (100, 12.5)},
                     of={moxi_home / "state": "small"}))
    assert row.detail.startswith("5.0 GiB of 641 GiB free on the disk of your home folder")


def test_places_on_one_disk_are_named_by_the_home(homes):
    home, moxi_home = homes
    disks = Disks({"root": (500, 100), "one": (641, 81)}, of={home: "one", _made(moxi_home): "one"})
    assert _row(disks).detail.startswith("81.0 GiB of 641 GiB free on the disk of your home folder")
    assert disks.read == ["one"]


def test_the_runtime_root_is_not_read(homes, tmp_path, monkeypatch):
    runtime = tmp_path / "run"
    runtime.mkdir()
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(runtime))
    _, moxi_home = homes
    disks = Disks({"root": (641, 81), "memory": (2, 0.1)},
                  of={runtime: "memory", _made(moxi_home / "runtime"): "memory"})
    assert _row(disks).detail.startswith("81.0 GiB of 641 GiB free on the disk of your home folder")
    assert disks.read == ["root"]


def test_a_place_not_made_yet_is_read_at_its_parent(homes):
    _, moxi_home = homes
    assert not moxi_home.exists()
    seen: list[str] = []

    def usage(path):
        seen.append(path)
        return 10 * GIB, 5 * GIB, 5 * GIB

    row = _run.disk_row(usage=usage, device=lambda path: path)
    assert row.state == "ok"
    assert all(Path(path).exists() for path in seen) and len(seen) == 2
    assert str(moxi_home.parent) in seen


def test_a_disk_that_cant_be_read_warns_and_keeps_the_others_figure(homes, capsys):
    _, moxi_home = homes
    disks = Disks({"root": (641, 81), "gone": OSError(5, "Input/output error")},
                  of={_made(moxi_home / "cache"): "gone"})
    row = _row(disks)
    assert row.state == "warn"
    assert row.detail.startswith(
        "81.0 GiB of 641 GiB free on the disk of your home folder; no limit is set "
        "(disk.min_free_gib); can't read the disk of Moxi's cache folder (")
    assert "Input/output error" in row.detail
    assert row.problem == ("Moxi could not read how much room a disk has, so it can't tell "
                           "when that disk runs low")
    # A disk under the limit still fails the line.
    _limit(100)
    row = _row(disks)
    assert row.state == "fail" and row.detail.endswith("under your limit of 100 GiB")


def test_no_disk_readable_warns_and_never_fails(homes, capsys):
    _limit(60)
    row = _row(Disks({"root": PermissionError(13, "Permission denied")}))
    assert row.state == "warn"
    assert row.detail.startswith("can't read the disk of your home folder (")
    assert "; of Moxi's config folder (" in row.detail
    assert row.fix is None


def test_a_limit_below_zero_fails_as_a_setting(homes):
    file = config._config_file("moxi")
    file.parent.mkdir(parents=True)
    file.write_text("[disk]\nmin_free_gib = -1\n")
    row = _row(Disks({"root": (641, 81)}))
    assert row.state == "fail"
    assert row.detail == "is -1, below 0"
    assert row.fix == "set it to 0 or more GiB"
    assert row.problem == "Moxi could not use its setting for the room a disk must keep"


def test_a_config_file_that_cant_be_read_fails_the_line(homes):
    file = config._config_file("moxi")
    file.parent.mkdir(parents=True)
    file.write_text("[disk\n")
    row = _row(Disks({"root": (641, 81)}))
    assert row.state == "fail" and row.name == "disk"
    assert row.fix


def test_the_real_reads_give_a_figure_on_this_system(homes):
    """`shutil.disk_usage` and `os.stat` as the row calls them, on whatever system runs
    the test: a figure comes, whatever it is."""
    row = _run.disk_row()
    assert row.state == "ok"
    assert " GiB free on the disk of " in row.detail
    assert row.detail.endswith("; no limit is set (disk.min_free_gib)")


def test_moxi_doctor_shows_the_disk_row_after_the_memory_rows(homes, monkeypatch, capsys):
    monkeypatch.setattr(_run, "disk_row", lambda: _run.Row("moxi", "disk", "ok", "stand-in"))
    rows = _run.run(["moxi"])
    names = [row.name for row in rows]
    assert names.count("disk") == 1
    assert names.index("disk") > names.index("memory gate")


def test_moxi_doctor_fails_on_a_disk_under_the_limit(homes, monkeypatch, capsys):
    _limit(60)
    real = _run.disk_row
    disks = Disks({"root": (641, 52.3)})
    monkeypatch.setattr(_run, "disk_row",
                        lambda: real(usage=disks.usage, device=disks.device))
    capsys.readouterr()
    assert cli.main(["doctor", "moxi", "--json"]) == 1
    rows = [row for row in json.loads(capsys.readouterr().out) if row["name"] == "disk"]
    assert [(row["state"], row["fix"]) for row in rows] == [
        ("fail", "Free some space on it, or lower disk.min_free_gib")]
    assert rows[0]["problem"].startswith("The disk is running out of room.")
    assert paths.core().config_file().is_file()
