"""The projects folder, projects' setting `projects_dir`: read by `settings.projects_dir()`
and written by `moxi config set projects projects_dir`, in the test's own config file."""

from __future__ import annotations

import os
import sys

import moxi.paths
import pytest
from moxi import cli, config
from moxi_dev.testing import toml_string

from moxi_projects import settings

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="Windows paths")


def config_file():
    return moxi.paths.Layout("projects").config_file()


def write_config(text: str) -> None:
    file = config_file()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text)


def config_set(capsys, *argv: str) -> tuple[int, str, str]:
    code = cli.main(["config", "set", "projects", *argv])
    out, err = capsys.readouterr()
    return code, out, err


def test_no_setting_is_no_projects_dir():
    assert settings.projects_dir() is None
    assert not config_file().exists()


def test_the_setting_is_declared_as_a_path_with_its_label_and_line():
    key = settings.schema().keys["projects_dir"]
    assert (key.type, key.default, key.read) == ("path", "", "use")
    assert key.label == "Projects folder"
    assert key.line == ("Where a new project's folder goes, under its name. Not set: the "
                        "form asks.")


def test_the_projects_dir_is_read_at_each_use_and_made_normal(tmp_path):
    write_config(f"projects_dir = {toml_string(os.path.join(tmp_path, 'projects', ''))}\n")
    assert settings.projects_dir() == str(tmp_path / "projects")
    write_config(f"projects_dir = {toml_string(tmp_path / 'other')}\n")
    assert settings.projects_dir() == str(tmp_path / "other")
    write_config('projects_dir = ""\n')
    assert settings.projects_dir() is None


def test_a_tilde_in_the_setting_is_the_home_dir():
    write_config('projects_dir = "~/projects"\n')
    assert settings.projects_dir() == os.path.join(str(moxi.paths.home()), "projects")
    write_config('projects_dir = "~"\n')
    assert settings.projects_dir() == str(moxi.paths.home())


def test_a_relative_path_in_the_file_is_refused_at_the_read():
    write_config(f"projects_dir = {toml_string(os.path.join('code', 'projects'))}\n")
    with pytest.raises(config.ConfigError) as caught:
        settings.projects_dir()
    assert caught.value.key == "projects_dir" and "relative path" in caught.value.problem
    with pytest.raises(config.ConfigError):
        settings.check_text('projects_dir = "projects"\n')
    settings.check_text('projects_dir = "~/projects"\n')


def test_config_set_takes_a_dir_and_the_read_gives_it_back(tmp_path, capsys):
    wanted = str(tmp_path / "projects")
    code, _out, err = config_set(capsys, "projects_dir", wanted)
    assert code == 0, err
    assert settings.projects_dir() == wanted
    # The folder itself is not looked at, and none is made.
    assert not os.path.lexists(wanted)
    assert [(r["key"], r["op"]) for r in config.history("projects")] == [
        ("projects_dir", "set")]


def test_config_set_keeps_a_tilde_as_typed_and_the_read_expands_it(capsys):
    code, _out, err = config_set(capsys, "projects_dir", "~/projects")
    assert code == 0, err
    assert 'projects_dir = "~/projects"' in config_file().read_text()
    assert settings.projects_dir() == os.path.join(str(moxi.paths.home()), "projects")


@pytest.mark.parametrize("typed", ["projects", os.path.join("code", "projects"), "."])
def test_config_set_refuses_a_relative_path_and_writes_nothing(capsys, typed):
    code, out, err = config_set(capsys, "projects_dir", typed)
    assert code == 2 and out == ""
    assert "key 'projects_dir': " in err and f"the relative path {typed!r}" in err
    assert "fix: give an absolute path, or one starting with ~" in err
    assert not config_file().exists() and settings.projects_dir() is None


def test_config_unset_takes_the_projects_dir_away(tmp_path, capsys):
    assert config_set(capsys, "projects_dir", str(tmp_path / "projects"))[0] == 0
    assert cli.main(["config", "unset", "projects", "projects_dir"]) == 0
    assert settings.projects_dir() is None


@windows_only
@pytest.mark.parametrize("typed, read", [
    ("D:\\projects", "D:\\projects"),
    ("d:/code/projects/", "d:\\code\\projects"),
    ("D:\\", "D:\\"),
    ("\\\\server\\share\\projects", "\\\\server\\share\\projects"),
    ("\\\\server\\share\\", "\\\\server\\share\\"),
    ("~\\projects", None),
    ("~/projects", None),
])
def test_config_set_takes_a_windows_dir_and_the_read_gives_it_as_windows_writes_it(
        capsys, typed, read):
    code, _out, err = config_set(capsys, "projects_dir", typed)
    assert code == 0, err
    assert settings.projects_dir() == (
        read if read is not None else os.path.join(str(moxi.paths.home()), "projects"))


@windows_only
@pytest.mark.parametrize("typed", ["D:", "D:projects", "projects\\web"])
def test_config_set_refuses_a_windows_path_that_is_not_whole(capsys, typed):
    code, _out, err = config_set(capsys, "projects_dir", typed)
    assert code == 2 and "relative path" in err
    assert not config_file().exists()
