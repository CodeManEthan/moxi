"""The units PATH take rule, the terminal record's cases, environment.d, plan and search_path."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from moxi import files, paths, terminal, units
from moxi.units import _backend, _path, _systemd
from moxi.units._systemd import SystemdBackend, environment_line, unquote_env_line


@pytest.fixture
def dirs(monkeypatch):
    """The directories and virtual-environment scripts directories the take rule sees."""
    existing: set[str] = set()
    venv_scripts: set[str] = set()
    monkeypatch.setattr(_path, "_is_dir", existing.__contains__)
    monkeypatch.setattr(_path, "_is_venv_scripts", venv_scripts.__contains__)
    return existing, venv_scripts


def test_take_keeps_absolute_existing_folders_in_order(dirs):  # noqa: MX3 -- pinned test name
    existing, _ = dirs
    existing.update(("/a", "/b", "/c"))
    taken = _path.take("/b:/a:/c")
    assert taken.value == "/b:/a:/c" and taken.left_out == ()


def test_take_leaves_out_relative_entries(dirs):
    existing, _ = dirs
    existing.add("/a")
    taken = _path.take(":.:~/bin:bin:/a")
    assert taken.value == "/a"
    assert taken.left_out == (("", "relative"), (".", "relative"),
                              ("~/bin", "relative"), ("bin", "relative"))


def test_take_leaves_out_a_missing_folder(dirs):  # noqa: MX3 -- pinned test name
    taken = _path.take("/gone")
    assert taken.value is None and taken.left_out == (("/gone", "missing"),)


def test_take_keeps_the_first_of_a_repeat_and_lists_no_repeat(dirs):
    existing, _ = dirs
    existing.update(("/a", "/b"))
    taken = _path.take("/a:/b:/a:/gone:/gone")
    assert taken.value == "/a:/b" and taken.left_out == (("/gone", "missing"),)


def test_take_leaves_out_a_venvs_scripts_folder(dirs):  # noqa: MX3 -- pinned test name
    existing, venv_scripts = dirs
    existing.add("/p/.venv/bin")
    venv_scripts.add("/p/.venv/bin")
    taken = _path.take("/p/.venv/bin")
    assert taken.left_out == (("/p/.venv/bin", "a venv's"),)


@pytest.mark.parametrize("character", ["\x01", "\t", "\n", "\x7f", "\ufffe", "\uffff", "\udcff"])
def test_take_leaves_out_each_unwritable_character(dirs, character):
    existing, _ = dirs
    existing.add("/a")
    entry = f"/a{character}b"
    existing.add(entry)
    taken = _path.take(f"{entry}:/a")
    assert taken.value == "/a" and taken.left_out == ((entry, "unwritable"),)


def test_take_bounds_the_value_in_bytes(dirs):
    existing, _ = dirs
    exact = "/a" + "é" * 32_767
    over = "/aa" + "é" * 32_767
    fewer_characters = "/" + "é" * 32_768
    existing.update((exact, over, fewer_characters))
    assert len(exact.encode()) == 65_536 and _path.take(exact).value == exact
    refused = _path.take(over)
    assert refused.value is None and "65537 bytes" in refused.problem
    assert len(fewer_characters) < 65_536
    assert _path.take(fewer_characters).value is None


def test_take_with_nothing_taken_says_so(dirs):
    taken = _path.take("relative:/gone")
    assert taken.value is None
    assert taken.problem == "no folder on the terminal record's PATH can be taken"
    assert taken.case == "path"


def test_recorded_path_reads_each_case(dirs, monkeypatch):
    existing, _ = dirs
    existing.add("/a")
    path = paths.terminal_record()

    assert units.recorded_path() == units.TakenPath(
        None, (), "there is no terminal record", "record")
    files.atomic_write(path, b"garbage")
    assert units.recorded_path().problem == "there is no terminal record"
    terminal.write({})
    assert units.recorded_path().problem == "the terminal record holds no PATH"
    terminal.write({"PATH": ""})
    assert units.recorded_path().problem == "the terminal record's PATH is empty"
    terminal.write({"PATH": "/a"})
    assert units.recorded_path() == units.TakenPath("/a")

    files.atomic_write(path, '{"format": 99, "moxi": "9.9", "env": {}}')
    newer = units.recorded_path()
    assert newer.problem == f"the terminal record at {path} was written by a newer moxi (9.9)"
    assert newer.case == "record"

    error = PermissionError(13, "denied")
    monkeypatch.setattr(terminal, "read", lambda: terminal.Unreadable(path, error))
    unreadable = units.recorded_path()
    assert unreadable.problem == f"the terminal record at {path} can't be read ({error})"
    assert unreadable.case == "unreadable"

    def no_anchor():
        raise paths.NoAnchor("cause words", "step")

    monkeypatch.setattr(terminal, "read", no_anchor)
    assert units.recorded_path() == units.TakenPath(
        None, (), "there is no terminal record: cause words", "record")


@pytest.mark.skipif(os.name == "nt", reason="POSIX paths and virtual environments")
def test_take_on_real_folders(tmp_path):  # noqa: MX3 -- pinned test name
    real = tmp_path / "real"
    real.mkdir()
    scripts = tmp_path / "venv" / "bin"
    scripts.mkdir(parents=True)
    (tmp_path / "venv" / "pyvenv.cfg").write_text("")
    missing = tmp_path / "missing"
    taken = _path.take(":".join(map(str, (real, missing, scripts))))
    assert taken.value == str(real)
    assert taken.left_out == ((str(missing), "missing"), (str(scripts), "a venv's"))


def systemd(tmp_path) -> SystemdBackend:
    return SystemdBackend(root=tmp_path / "unit", env_d_dir=tmp_path / "environment.d")


def test_env_d_with_no_folder_gives_none(tmp_path):  # noqa: MX3 -- pinned test name
    assert systemd(tmp_path).path_source() is None


def test_env_d_that_is_a_file_gives_none(tmp_path):
    (tmp_path / "environment.d").write_text("")
    assert systemd(tmp_path).path_source() is None


def test_env_d_with_no_path_line_gives_none(tmp_path):
    env_d_dir = tmp_path / "environment.d"
    env_d_dir.mkdir()
    (env_d_dir / "50-a.conf").write_text("FOO=1\n")
    assert systemd(tmp_path).path_source() is None


@pytest.mark.parametrize("line", ["PATH=/a", "  PATH = /a", "PATH=$PATH:/a", "\tPATH=/a\r"])
def test_env_d_path_lines_that_count(tmp_path, line):
    env_d_dir = tmp_path / "environment.d"
    env_d_dir.mkdir()
    path = env_d_dir / "50-a.conf"
    path.write_text(line)
    assert systemd(tmp_path).path_source() == units.PathSource(
        "your environment.d (50-a.conf)", None, path)


@pytest.mark.parametrize("line", [
    "#PATH=/a", ";PATH=/a", "MYPATH=/a", "export PATH=/a", "PATHS=/a", "PATH=", "PATH=  ",
])
def test_env_d_lines_that_do_not_count(tmp_path, line):
    env_d_dir = tmp_path / "environment.d"
    env_d_dir.mkdir()
    (env_d_dir / "50-a.conf").write_text(line)
    assert systemd(tmp_path).path_source() is None


def test_env_d_reads_conf_files_directly_in_the_folder_only(tmp_path):  # noqa: MX3 -- pinned test name
    env_d_dir = tmp_path / "environment.d"
    (env_d_dir / "sub").mkdir(parents=True)
    (env_d_dir / "50-a.txt").write_text("PATH=/a")
    (env_d_dir / "sub" / "50-a.conf").write_text("PATH=/a")
    (env_d_dir / ".50-a.conf").write_text("PATH=/a")
    assert systemd(tmp_path).path_source() is None


def test_env_d_skips_a_directory_named_conf(tmp_path):  # noqa: MX3 -- pinned test name
    (tmp_path / "environment.d" / "50-a.conf").mkdir(parents=True)
    assert systemd(tmp_path).path_source() is None


def test_env_d_first_file_in_name_order_names_itself(tmp_path):
    env_d_dir = tmp_path / "environment.d"
    env_d_dir.mkdir()
    (env_d_dir / "20-b.conf").write_text("PATH=/b")
    first = env_d_dir / "10-a.conf"
    first.write_text("PATH=/a")
    assert systemd(tmp_path).path_source().file == first


@pytest.mark.skipif(os.name == "nt", reason="symbolic links are POSIX fixtures")
def test_env_d_skips_a_broken_link(tmp_path):
    env_d_dir = tmp_path / "environment.d"
    env_d_dir.mkdir()
    (env_d_dir / "50-a.conf").symlink_to(env_d_dir / "missing")
    assert systemd(tmp_path).path_source() is None


@pytest.mark.skipif(os.name == "nt", reason="/dev/null is a POSIX character device")
def test_env_d_link_to_dev_null_sets_nothing(tmp_path):
    env_d_dir = tmp_path / "environment.d"
    env_d_dir.mkdir()
    (env_d_dir / "50-a.conf").symlink_to("/dev/null")
    assert systemd(tmp_path).path_source() is None


def test_env_d_that_is_not_utf8_is_unreadable_and_never_raises(tmp_path):
    env_d_dir = tmp_path / "environment.d"
    env_d_dir.mkdir()
    path = env_d_dir / "50-a.conf"
    path.write_bytes(b"PATH=/a\xff\n")
    source = systemd(tmp_path).path_source()
    assert source.source == "the user manager" and source.file == path
    assert source.problem.endswith("could not be read: it is not UTF-8")


def test_env_d_read_error_is_the_problem_case(tmp_path, monkeypatch):
    env_d_dir = tmp_path / "environment.d"
    env_d_dir.mkdir()
    path = env_d_dir / "50-a.conf"
    path.write_text("PATH=/a")
    real_read = _systemd._read_conf
    monkeypatch.setattr(_systemd, "_read_conf",
                        lambda path: (_ for _ in ()).throw(OSError(5, "Input/output error")))
    source = systemd(tmp_path).path_source()
    assert source.file == path and str(path) in source.problem
    assert "Input/output error" in source.problem
    monkeypatch.setattr(_systemd, "_read_conf", real_read)
    monkeypatch.setattr(_systemd, "_list_conf",
                        lambda env_d_dir: (_ for _ in ()).throw(
                            PermissionError(13, "Permission denied")))
    source = systemd(tmp_path).path_source()
    assert source.file == env_d_dir and str(env_d_dir) in source.problem


def test_env_d_a_file_that_sets_path_wins_over_one_that_cannot_be_read(
        tmp_path, monkeypatch):
    env_d_dir = tmp_path / "environment.d"
    env_d_dir.mkdir()
    bad = env_d_dir / "10-bad.conf"
    bad.write_text("FOO=1")
    good = env_d_dir / "20-good.conf"
    good.write_text("PATH=/a")
    real = _systemd._read_conf

    def read(path: Path) -> bytes:
        if path == bad:
            raise OSError(5, "Input/output error")
        return real(path)

    monkeypatch.setattr(_systemd, "_read_conf", read)
    assert systemd(tmp_path).path_source() == units.PathSource(
        "your environment.d (20-good.conf)", None, good)


def test_user_env_d_dir_follows_xdg_config_home_and_ignores_a_relative_one(tmp_path):
    absolute = tmp_path / "x"
    home = tmp_path / "h"
    assert _systemd.user_env_d_dir({"XDG_CONFIG_HOME": str(absolute), "HOME": str(home)}) \
        == absolute / "environment.d"
    assert _systemd.user_env_d_dir({"XDG_CONFIG_HOME": "relative/cfg", "HOME": str(home)}) \
        == home / ".config" / "environment.d"
    assert _systemd.user_env_d_dir({"HOME": str(home)}) \
        == home / ".config" / "environment.d"


@pytest.mark.parametrize("value", [
    "/a b/bin", "/a$b", "/50%/bin", "/a\\b", '/a"b', r"/a\nb", r"/a\tb",
    r"/a\x41b", r"/a\\nb",
    ":".join(("/a b/bin", "/a$b", "/50%/bin", "/a\\b", '/a"b', r"/a\nb",
              r"/a\tb", r"/a\x41b", r"/a\\nb")),
])
def test_unquote_env_line_round_trips(value):
    assert unquote_env_line(environment_line("PATH", value)) == ("PATH", value)


@pytest.mark.parametrize("line", [
    r'Environment="PATH=a\q"', 'Environment="PATH=50%x"', 'Environment="PATH=a\\"',
    "Environment=PATH=a", 'Environment="NOEQUALS"',
])
def test_unquote_env_line_refuses_what_it_cannot_decode(line):
    with pytest.raises(ValueError):
        unquote_env_line(line)


def test_systemd_split_path_takes_the_line_out(tmp_path):
    backend = systemd(tmp_path)
    plain = backend.render(_backend.Spec(
        module="demo", name="run", kind="daemon", command=("/bin/run",), doc="run",
        entry={}))[0].files[0][1]
    with_path = plain.replace("Type=simple\n", "Type=simple\n" + environment_line("PATH", "/a") + "\n")
    assert backend.split_path(with_path) == ("/a", plain)
    assert backend.split_path(plain) == (None, plain)
