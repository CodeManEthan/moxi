"""browsers' places: the account's own folders, and the refusal of a moved one.

Every test gives the account's facts in code, an `Account` or a replaced core call, so
none reads or writes the real account's folders. The Windows form runs on every system
with the core's and places' Windows switch set and the AppData folders given."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from moxi import paths

from moxi_browsers import places


@pytest.fixture
def posix(monkeypatch):
    """The Linux and macOS form, on any system."""
    monkeypatch.setattr(paths, "_WINDOWS", False)
    monkeypatch.setattr(places, "_WINDOWS", False)


@pytest.fixture
def windows(monkeypatch):
    """The Windows form, on any system."""
    monkeypatch.setattr(paths, "_WINDOWS", True)
    monkeypatch.setattr(places, "_WINDOWS", True)


@pytest.fixture
def home(tmp_path):
    """The account's home folder, made up for the test."""
    found = tmp_path / "account"
    found.mkdir()
    return found


@pytest.fixture
def facts(home):
    """The account's facts, its AppData folders under its home."""
    for name in ("Roaming", "Local"):
        (home / "AppData" / name).mkdir(parents=True)
    return places.Account(home=str(home), roaming=str(home / "AppData" / "Roaming"),
                          local=str(home / "AppData" / "Local"))


def account_env(found):
    return dict(found.env)


def home_env(home_dir):
    """The environment of an account whose home is `home_dir`."""
    return places.account_env(places.Account(home=str(home_dir)))


# -- the default folders --------------------------------------------------------------------

def test_the_default_dirs_on_linux_and_macos(posix, facts, home):
    found = places.of_account(facts)
    assert found.home == home
    assert found.config_file == home / ".config" / "moxi" / "browsers" / "config.toml"
    assert found.state_dir == home / ".local" / "state" / "moxi" / "browsers"
    assert found.data_dir == home / ".local" / "share" / "moxi" / "browsers"
    assert dict(found.env) == home_env(home)


def test_the_default_dirs_on_windows(windows, facts, home):
    found = places.of_account(facts)
    roaming, local = Path(facts.roaming), Path(facts.local)
    assert found.home == home
    assert found.config_file == roaming / "moxi" / "config" / "browsers" / "config.toml"
    assert found.state_dir == local / "moxi" / "state" / "browsers"
    assert found.data_dir == local / "moxi" / "data" / "browsers"
    assert dict(found.env) == {"USERPROFILE": str(home),
                               "WIN_PD_OVERRIDE_APPDATA": facts.roaming,
                               "WIN_PD_OVERRIDE_LOCAL_APPDATA": facts.local}


def test_the_account_is_read_from_the_system_with_an_empty_env(posix, monkeypatch, home,
                                                                 tmp_path):
    asked = []
    monkeypatch.setattr(paths, "home", lambda env=None: asked.append(env) or home)
    monkeypatch.setenv("HOME", str(tmp_path / "elsewhere"))
    monkeypatch.setenv("MOXI_ANCHOR_HOME", str(tmp_path / "anchor"))
    assert places.account() == places.Account(home=str(home))
    assert asked == [{}]


def test_the_windows_account_is_read_from_the_shell_with_an_empty_env(windows, monkeypatch,
                                                                       facts, home, tmp_path):
    asked = []
    monkeypatch.setattr(paths, "home", lambda env=None: asked.append(env) or home)
    monkeypatch.setattr(paths, "windows_dirs",
                        lambda env=None: asked.append(env) or (facts.roaming, facts.local))
    monkeypatch.setenv("WIN_PD_OVERRIDE_APPDATA", str(tmp_path / "elsewhere"))
    monkeypatch.setenv("MOXI_ANCHOR_HOME", str(tmp_path / "anchor"))
    assert places.account() == facts
    assert asked == [{}, {}]


def test_an_account_with_no_entry_refuses(posix, monkeypatch):
    def no_entry(env=None):
        raise LookupError("no entry")

    monkeypatch.setattr(paths, "home", no_entry)
    # Windows has no os.getuid, and this form's words name the uid.
    monkeypatch.setattr(os, "getuid", lambda: 1234, raising=False)
    with pytest.raises(places.NoAccount) as caught:
        places.of_account()
    assert "(uid 1234) has no home folder in the system's user database" in caught.value.reason
    assert "give the account an entry with its home folder" in caught.value.fix


def test_a_windows_account_with_no_profile_refuses(windows, monkeypatch):
    def no_profile(env=None):
        raise LookupError("no profile")

    monkeypatch.setattr(paths, "home", no_profile)
    with pytest.raises(places.NoAccount) as caught:
        places.of_account()
    assert caught.value.reason == "Windows gives this account no profile folder"
    assert caught.value.fix == "sign in to an account with a profile of its own"


def test_a_windows_account_with_no_appdata_refuses(windows, monkeypatch, home):
    def no_appdata(env=None):
        raise OSError("no known folder")

    monkeypatch.setattr(paths, "home", lambda env=None: home)
    monkeypatch.setattr(paths, "windows_dirs", no_appdata)
    with pytest.raises(places.NoAccount) as caught:
        places.account()
    assert "no AppData folders" in caught.value.reason


def test_an_account_home_that_is_not_a_dir_refuses(posix, monkeypatch, tmp_path):
    missing = tmp_path / "gone"
    monkeypatch.setattr(paths, "home", lambda env=None: missing)
    with pytest.raises(places.NoAccount) as caught:
        places.account()
    assert str(missing) in caught.value.reason and "is not a folder" in caught.value.reason


# -- a moved folder -------------------------------------------------------------------------

@pytest.mark.parametrize(("variable", "root", "kind"), [
    ("XDG_CONFIG_HOME", "xdg-config", "config"),
    ("XDG_STATE_HOME", "xdg-state", "state"),
    ("XDG_DATA_HOME", "xdg-data", "data"),
    ("MOXI_BROWSERS_CONFIG_HOME", "own-config", "config"),
    ("MOXI_BROWSERS_STATE_HOME", "own-state", "state"),
    ("MOXI_BROWSERS_DATA_HOME", "own-data", "data"),
])
def test_one_moved_dir_refuses_and_is_named(posix, facts, tmp_path, variable, root, kind):
    found = places.of_account(facts)
    env = {**account_env(found), variable: str(tmp_path / root)}
    must = {"config": found.config_file.parent, "state": found.state_dir,
            "data": found.data_dir}[kind]
    now = tmp_path / root / ("moxi/browsers" if variable.startswith("XDG_") else "browsers")
    assert places.moved(found, env) == (places.Moved(kind, now, must),)
    with pytest.raises(places.MovedFolders) as caught:
        places.refuse_moved(found, env)
    line = str(caught.value)
    assert "\n" not in line
    assert f"its {kind} folder is {now}, not the account's {must}" in line
    assert variable in caught.value.variables and variable in line
    assert [one.kind for one in caught.value.moved] == [kind]


@pytest.mark.parametrize("variable", ["MOXI_HOME", "MOXI_BROWSERS_HOME", "HOME"])
def test_a_home_variable_moves_every_dir(posix, facts, tmp_path, variable):
    found = places.of_account(facts)
    env = {**account_env(found), variable: str(tmp_path / "moved")}
    assert [one.kind for one in places.moved(found, env)] == ["config", "state", "data"]
    with pytest.raises(places.MovedFolders) as caught:
        places.for_act(env, facts=facts)
    assert variable in caught.value.variables


def test_the_refusal_names_the_variables_set_and_not_their_values(posix, facts, tmp_path):
    found = places.of_account(facts)
    elsewhere = tmp_path / "cache-elsewhere"
    env = {**account_env(found), "XDG_STATE_HOME": str(tmp_path / "moved"),
           "MOXI_BROWSERS_CACHE_HOME": str(elsewhere), "MOXI_HOME": ""}
    with pytest.raises(places.MovedFolders) as caught:
        places.refuse_moved(found, env)
    assert caught.value.variables == ("HOME", "MOXI_BROWSERS_CACHE_HOME", "XDG_STATE_HOME")
    assert str(elsewhere) not in str(caught.value)
    assert "unset the variables that move it" in caught.value.fix


def test_variables_set_to_the_default_dirs_pass(posix, facts, home):
    found = places.of_account(facts)
    env = {**account_env(found),
           "XDG_CONFIG_HOME": str(home / ".config"),
           "XDG_STATE_HOME": str(home / ".local" / "state"),
           "XDG_DATA_HOME": str(home / ".local" / "share"),
           "MOXI_BROWSERS_CONFIG_HOME": str(home / ".config" / "moxi"),
           "MOXI_BROWSERS_STATE_HOME": str(home / ".local" / "state" / "moxi"),
           "MOXI_BROWSERS_DATA_HOME": str(home / ".local" / "share" / "moxi")}
    assert places.moved(found, env) == ()
    places.refuse_moved(found, env)


def test_variables_that_move_none_of_the_three_dirs_pass(posix, facts, tmp_path):
    env = {**home_env(facts.home),
           "XDG_CACHE_HOME": str(tmp_path / "cache"),
           "XDG_RUNTIME_DIR": str(tmp_path / "run"),
           "MOXI_BROWSERS_CACHE_HOME": str(tmp_path / "own-cache"),
           "MOXI_BROWSERS_RUNTIME_DIR": str(tmp_path / "own-run"),
           "MOXI_BROWSERS_DEVICE": "desk",
           "MOXI_TURNS_HOME": str(tmp_path / "turns"),
           "APPDATA": str(tmp_path / "appdata"),
           "WIN_PD_OVERRIDE_APPDATA": str(tmp_path / "roaming"),
           "XDG_CONFIG_HOME": "", "MOXI_HOME": ""}
    assert places.for_act(env, facts=facts) == places.of_account(facts)


def test_a_home_through_a_link_passes(posix, facts, tmp_path):
    link = tmp_path / "link-to-account"
    try:
        link.symlink_to(facts.home, target_is_directory=True)
    except OSError as exc:  # Windows without the right to make links
        pytest.skip(f"this system makes no link here: {exc}")
    found = places.of_account(facts)
    assert places.moved(found, home_env(link)) == ()


@pytest.mark.skipif(sys.platform not in ("darwin", "win32"),
                    reason="only Windows and macOS fold the case of a path")
def test_a_dir_in_other_letter_case_passes_where_the_system_folds_case(facts):
    found = places.of_account(facts)
    if sys.platform == "win32":
        env = {**account_env(found),
               "WIN_PD_OVERRIDE_APPDATA": facts.roaming.swapcase(),
               "WIN_PD_OVERRIDE_LOCAL_APPDATA": facts.local.swapcase()}
    else:
        env = home_env(facts.home.swapcase())
    assert places.moved(found, env) == ()


def test_an_old_state_dir_under_a_host_label_is_not_picked_up(posix, facts, home):
    root = home / ".local" / "state" / "moxi"
    for label in (paths.uname().node, "desk"):
        (root / label / "browsers").mkdir(parents=True)
    found = places.of_account(facts)
    assert found.state_dir == root / "browsers"
    env = {**account_env(found), "MOXI_BROWSERS_DEVICE": "desk"}
    assert places.moved(found, env) == ()


def test_the_anchor_variable_changes_nothing(posix, facts, tmp_path, monkeypatch):
    monkeypatch.setenv("MOXI_ANCHOR_HOME", str(tmp_path / "anchor"))
    found = places.of_account(facts)
    assert "MOXI_ANCHOR_HOME" not in found.env
    assert found.config_file.is_relative_to(facts.home)
    env = {**account_env(found), "MOXI_ANCHOR_HOME": str(tmp_path / "anchor")}
    assert places.moved(found, env) == ()


def test_the_command_env_is_the_process_env_without_one(posix, facts, monkeypatch, tmp_path):
    found = places.of_account(facts)
    for name in places.dir_variables(os.environ):
        monkeypatch.delenv(name)
    monkeypatch.setenv("HOME", facts.home)
    assert places.moved(found) == ()
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "moved"))
    assert [one.kind for one in places.moved(found)] == ["data"]
    assert places.dir_variables() == ("HOME", "XDG_DATA_HOME")


# -- the Windows form -----------------------------------------------------------------------

@pytest.mark.parametrize(("variable", "kinds"), [
    ("WIN_PD_OVERRIDE_APPDATA", ["config"]),
    ("WIN_PD_OVERRIDE_LOCAL_APPDATA", ["state", "data"]),
    ("MOXI_HOME", ["config", "state", "data"]),
    ("MOXI_BROWSERS_STATE_HOME", ["state"]),
])
def test_a_moved_windows_dir_refuses(windows, facts, tmp_path, variable, kinds):
    found = places.of_account(facts)
    env = {**account_env(found), variable: str(tmp_path / "moved")}
    assert [one.kind for one in places.moved(found, env)] == kinds
    with pytest.raises(places.MovedFolders) as caught:
        places.refuse_moved(found, env)
    assert variable in caught.value.variables


def test_windows_home_and_xdg_variables_move_none_of_the_three_dirs(windows, facts,
                                                                       tmp_path):
    found = places.of_account(facts)
    elsewhere = str(tmp_path / "elsewhere")
    drive, rest = os.path.splitdrive(elsewhere)
    for env in ({**account_env(found), "USERPROFILE": elsewhere},
                {**account_env(found), "HOMEDRIVE": drive, "HOMEPATH": rest or "/"},
                {**account_env(found), "APPDATA": elsewhere, "LOCALAPPDATA": elsewhere},
                {**account_env(found), "XDG_CONFIG_HOME": elsewhere,
                 "XDG_STATE_HOME": elsewhere, "XDG_DATA_HOME": elsewhere}):
        assert places.moved(found, env) == ()
    assert places.dir_variables({"XDG_STATE_HOME": elsewhere, "USERPROFILE": elsewhere,
                                    "WIN_PD_OVERRIDE_APPDATA": elsewhere}) \
        == ("WIN_PD_OVERRIDE_APPDATA",)
