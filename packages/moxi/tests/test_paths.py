import hashlib
import os
import stat
import subprocess
import sys
import sysconfig
import time
from pathlib import Path

import pytest

from moxi import paths
from moxi.paths import Layout
from moxi_dev.testing import console_script

HOME = "/users/someone"

WINDOWS = pytest.mark.skipif(sys.platform != "win32", reason="Windows paths and access lists")
POSIX = pytest.mark.skipif(sys.platform == "win32", reason="POSIX roots and sockets")


def env(**extra):
    """An environment with a HOME and nothing else unless given."""
    return {"HOME": HOME, **extra}


@pytest.fixture
def home(tmp_path):
    """An environment whose every root is under a tmp home, through `MOXI_HOME`."""
    return {"HOME": str(tmp_path / "user"), "MOXI_HOME": str(tmp_path / "moxi")}


# -- resolving a root ------------------------------------------------------------------

@POSIX
def test_the_defaults_without_xdg():
    lay = Layout("cache")
    e = env()
    assert lay.data_dir(e) == Path(HOME, ".local/share/moxi/cache")
    assert lay.state_dir(e) == Path(HOME, ".local/state/moxi/cache")
    assert lay.cache_dir(e) == Path(HOME, ".cache/moxi/cache")
    assert lay.config_dir(e) == Path(HOME, ".config/moxi/cache")
    assert lay.config_file(e) == Path(HOME, ".config/moxi/cache/config.toml")
    # No runtime directory: under the state root.
    assert lay.runtime_dir(e) == Path(HOME, ".local/state/moxi/runtime/cache")


@POSIX
def test_the_roots_are_moxis_and_the_dirs_the_modules():
    lay = Layout("cache")
    e = env()
    assert lay.data_root(e) == Path(HOME, ".local/share/moxi")
    assert lay.state_root(e) == Path(HOME, ".local/state/moxi")
    assert lay.cache_root(e) == Path(HOME, ".cache/moxi")
    assert lay.config_root(e) == Path(HOME, ".config/moxi")
    assert lay.runtime_root(e) == Path(HOME, ".local/state/moxi/runtime")
    for root, d in [(lay.data_root, lay.data_dir), (lay.state_root, lay.state_dir),
                    (lay.cache_root, lay.cache_dir), (lay.config_root, lay.config_dir),
                    (lay.runtime_root, lay.runtime_dir)]:
        assert d(e) == root(e) / "cache"


@POSIX
def test_xdg_moves_the_defaults():
    e = env(XDG_DATA_HOME="/x/data", XDG_STATE_HOME="/x/state", XDG_CACHE_HOME="/x/cache",
            XDG_CONFIG_HOME="/x/config", XDG_RUNTIME_DIR="/run/user/1000")
    lay = Layout("cache")
    assert lay.data_dir(e) == Path("/x/data/moxi/cache")
    assert lay.state_dir(e) == Path("/x/state/moxi/cache")
    assert lay.cache_dir(e) == Path("/x/cache/moxi/cache")
    assert lay.config_dir(e) == Path("/x/config/moxi/cache")
    assert lay.runtime_dir(e) == Path("/run/user/1000/moxi/cache")


@POSIX
def test_an_empty_variable_is_unset():
    e = env(XDG_DATA_HOME="", MOXI_HOME="", MOXI_CACHE_HOME="", MOXI_CACHE_DATA_HOME="")
    assert Layout("cache").data_dir(e) == Path(HOME, ".local/share/moxi/cache")


def test_a_per_root_override_names_the_root():
    e = env(MOXI_CACHE_DATA_HOME="/d", MOXI_CACHE_STATE_HOME="/s", MOXI_CACHE_CACHE_HOME="/c",
            MOXI_CACHE_CONFIG_HOME="/f", MOXI_CACHE_RUNTIME_DIR="/r",
            XDG_RUNTIME_DIR="/run/user/1000")
    lay = Layout("cache")
    assert lay.data_dir(e) == Path("/d/cache")
    assert lay.state_dir(e) == Path("/s/cache")
    assert lay.cache_dir(e) == Path("/c/cache")
    assert lay.config_file(e) == Path("/f/cache/config.toml")
    assert lay.runtime_dir(e) == Path("/r/cache")


def test_the_modules_home_collapses_all_five_roots():
    e = env(MOXI_CACHE_HOME="/h", XDG_DATA_HOME="/x", XDG_RUNTIME_DIR="/run/user/1000")
    lay = Layout("cache")
    assert lay.data_dir(e) == Path("/h/data/cache")
    assert lay.state_dir(e) == Path("/h/state/cache")
    assert lay.cache_dir(e) == Path("/h/cache/cache")
    assert lay.config_dir(e) == Path("/h/config/cache")
    assert lay.runtime_dir(e) == Path("/h/runtime/cache")


def test_moxi_home_holds_every_modules_roots_below_the_modules_own():
    e = env(MOXI_HOME="/m", XDG_DATA_HOME="/x", XDG_RUNTIME_DIR="/run/user/1000")
    for module in ("cache", "comms"):
        lay = Layout(module)
        assert lay.data_dir(e) == Path("/m/data", module)
        assert lay.state_dir(e) == Path("/m/state", module)
        assert lay.cache_dir(e) == Path("/m/cache", module)
        assert lay.config_dir(e) == Path("/m/config", module)
        assert lay.runtime_dir(e) == Path("/m/runtime", module)
    e = env(MOXI_HOME="/m", MOXI_CACHE_HOME="/h", MOXI_CACHE_DATA_HOME="/d")
    assert Layout("cache").data_dir(e) == Path("/d/cache")
    assert Layout("cache").state_dir(e) == Path("/h/state/cache")
    assert Layout("comms").state_dir(e) == Path("/m/state/comms")


def test_a_per_root_override_wins_over_home():
    e = env(MOXI_CACHE_HOME="/h", MOXI_CACHE_DATA_HOME="/d", MOXI_CACHE_RUNTIME_DIR="/r")
    lay = Layout("cache")
    assert lay.data_dir(e) == Path("/d/cache")
    assert lay.runtime_dir(e) == Path("/r/cache")
    assert lay.config_dir(e) == Path("/h/config/cache")


@POSIX
def test_with_no_runtime_variable_runtime_follows_the_state_root():
    e = env(MOXI_CACHE_STATE_HOME="/s")
    assert Layout("cache").runtime_dir(e) == Path("/s/runtime/cache")


def test_each_module_reads_only_its_own_prefix():
    e = env(MOXI_COMMS_HOME="/comms-home", MOXI_COMMS_DATA_HOME="/comms-data")
    assert Layout("cache").data_dir(e) == Layout("cache").data_dir(env())
    assert Layout("comms").data_dir(e) == Path("/comms-data/comms")
    assert Layout("comms").config_dir(e) == Path("/comms-home/config/comms")


def test_the_prefix_is_a_parameter():
    lay = Layout("cache", "OTHER_")
    assert lay.prefix == "OTHER_"
    assert lay.data_dir(env(OTHER_HOME="/o")) == Path("/o/data/cache")
    assert Layout("cache").prefix == "MOXI_CACHE_"


def test_the_locators_are_the_modules_variables_and_moxi_home():
    assert Layout("cache").locators() == (
        "MOXI_CACHE_HOME", "MOXI_CACHE_DATA_HOME", "MOXI_CACHE_STATE_HOME",
        "MOXI_CACHE_CACHE_HOME", "MOXI_CACHE_CONFIG_HOME", "MOXI_CACHE_RUNTIME_DIR",
        "MOXI_HOME")
    # A device label moves no root.
    assert "DEVICE" not in paths.LOCATORS


def test_without_a_mapping_it_reads_the_process_env(monkeypatch, tmp_path):
    monkeypatch.setenv("MOXI_CACHE_HOME", str(tmp_path))
    for var in ("MOXI_CACHE_DATA_HOME", "MOXI_CACHE_STATE_HOME", "MOXI_CACHE_RUNTIME_DIR"):
        monkeypatch.delenv(var, raising=False)
    lay = Layout("cache")
    assert lay.data_dir() == tmp_path / "data" / "cache"
    assert lay.state_dir() == tmp_path / "state" / "cache"
    assert lay.runtime_dir() == tmp_path / "runtime" / "cache"


@POSIX
def test_the_home_in_the_mapping_is_the_one_used(monkeypatch):
    monkeypatch.setenv("HOME", "/somewhere/else")
    assert Layout("cache").data_dir({"HOME": "/mine"}) == Path("/mine/.local/share/moxi/cache")


def test_a_layout_needs_a_module_name():
    with pytest.raises(ValueError):
        Layout("Not-A-Name")
    assert Layout("cache") == Layout("cache")
    assert Layout("cache") != Layout("comms")
    assert len({Layout("cache"), Layout("cache")}) == 1


def test_windows_defaults_keep_only_config_roaming(monkeypatch):
    monkeypatch.setattr(paths, "_WINDOWS", True)
    monkeypatch.setattr(paths, "windows_dirs", lambda env=None: ("/Roaming", "/Local"))
    lay = Layout("cache")
    e = env(XDG_DATA_HOME="/x", XDG_RUNTIME_DIR="/run/user/1000")
    assert lay.data_dir(e) == Path("/Local/moxi/data/cache")
    assert lay.state_dir(e) == Path("/Local/moxi/state/cache")
    assert lay.cache_dir(e) == Path("/Local/moxi/cache/cache")
    assert lay.config_dir(e) == Path("/Roaming/moxi/config/cache")
    assert lay.runtime_dir(e) == Path("/Local/moxi/runtime/cache")
    assert lay.data_dir(env(MOXI_HOME="/m")) == Path("/m/data/cache")


@WINDOWS
def test_windows_defaults_are_the_users_application_data_dirs():
    from moxi import _win

    lay = Layout("cache")
    # The fence points the override names at the test's own folders.
    e = {k: os.environ[k] for k in ("WIN_PD_OVERRIDE_APPDATA", "WIN_PD_OVERRIDE_LOCAL_APPDATA")}
    local = os.environ["LOCALAPPDATA"]
    assert lay.data_dir(e) == Path(local, "moxi", "data", "cache")
    assert lay.config_dir(e) == Path(os.environ["APPDATA"], "moxi", "config", "cache")
    assert lay.runtime_dir(e) == Path(local, "moxi", "runtime", "cache")
    # Without them, the account's own folders, whatever USERPROFILE and LOCALAPPDATA say.
    real = _win.known_folder("local")
    assert lay.data_dir({}) == Path(real, "moxi", "data", "cache")
    assert not Path(real).is_relative_to(os.environ["USERPROFILE"])


# -- the core's own layout ---------------------------------------------------------------

@POSIX
def test_the_core_reads_only_moxi_home_and_the_defaults():
    core = paths.core()
    assert core.module == "moxi"
    assert core.state_dir(env()) == Path(HOME, ".local/state/moxi/moxi")
    e = env(MOXI_MOXI_HOME="/no", MOXI_MOXI_STATE_HOME="/no", MOXI_MOXI_DEVICE="no")
    assert core.state_dir(e) == Path(HOME, ".local/state/moxi/moxi")
    assert core.state_dir(env(MOXI_HOME="/m")) == Path("/m/state/moxi")
    assert core.locators() == ("MOXI_HOME",)
    assert paths.core_lock(env(MOXI_HOME="/m")) == Path("/m/state/moxi/install.lock")


# -- the device ----------------------------------------------------------------------------

def test_the_device_id_is_written_once(home):
    first = paths.device_id(home)
    assert len(first) == 32 and int(first, 16) >= 0
    where = Path(home["MOXI_HOME"], "state", "moxi", "device-id")
    assert where.read_text().strip() == first
    assert paths.device_id(home) == first


@POSIX
def test_the_device_ids_missing_dirs_are_each_made_0700(home):
    root = Path(home["MOXI_HOME"])
    root.mkdir()
    os.chmod(root, 0o775)
    old = os.umask(0)
    try:
        paths.device_id(home)
    finally:
        os.umask(old)
    for each in (root / "state", root / "state" / "moxi"):
        assert stat.S_IMODE(os.stat(each).st_mode) == 0o700, each
    assert stat.S_IMODE(os.stat(root).st_mode) == 0o775


def test_two_first_runs_agree_on_one_device_id(home):
    code = "from moxi.paths import device_id; print(device_id())"
    procs = [subprocess.Popen([sys.executable, "-c", code], env={**os.environ, **home},
                              stdout=subprocess.PIPE, text=True) for _ in range(6)]
    ids = {p.communicate(timeout=60)[0].strip() for p in procs}
    assert len(ids) == 1 and ids == {paths.device_id(home)}


def test_a_label_read_without_create_never_writes_the_id(home):
    where = Path(home["MOXI_HOME"], "state", "moxi", "device-id")
    assert paths.device_label("cache", home, create=False) is None
    assert Layout("cache").device(home, create=False) is None
    assert not Path(home["MOXI_HOME"]).exists()
    assert paths.device_label("cache", {**home, "MOXI_DEVICE": "all"}, create=False) == "all"
    me = paths.device_id(home)
    assert where.is_file()
    assert Layout("cache").device(home, create=False) == me == Layout("cache").device(home)


def test_two_threads_of_one_process_agree_on_one_device_id(home, monkeypatch):
    """The second thread waits for the first one's lock instead of being refused by it."""
    import threading

    from moxi import files

    barrier = threading.Barrier(2)
    real_write = files.atomic_write

    def slow_write(*args, **kwargs):
        time.sleep(0.3)             # the other thread has read no id and reached the lock
        return real_write(*args, **kwargs)

    monkeypatch.setattr(files, "atomic_write", slow_write)
    found, failed = [], []

    def first_run():
        barrier.wait()
        try:
            found.append(paths.device_id(home))
        except Exception as exc:  # noqa: BLE001 - the test reports it
            failed.append(exc)

    threads = [threading.Thread(target=first_run) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert failed == [] and len(found) == 2 and len(set(found)) == 1


def test_the_device_label(home):
    me = paths.device_id(home)
    assert paths.device_label(env=home) == me
    assert paths.device_label("cache", home) == me
    assert paths.device_label("cache", {**home, "MOXI_DEVICE": "all"}) == "all"
    e = {**home, "MOXI_DEVICE": "all", "MOXI_CACHE_DEVICE": "box"}
    assert paths.device_label("cache", e) == "box"
    assert paths.device_label("comms", e) == "all"
    assert paths.device_label(None, e) == "all"
    assert paths.device_label("cache", {**home, "MOXI_CACHE_DEVICE": ""}) == me
    assert Layout("cache").device(e) == "box"
    # A label moves no root.
    assert Layout("cache").state_dir(e) == Path(home["MOXI_HOME"], "state", "cache")


# -- live data under a host folder ---------------------------------------------------------

def test_an_old_host_dir_is_read_in_place_until_moved(home, monkeypatch):
    monkeypatch.setattr(paths, "_host_name", lambda: "thishost")
    root = Path(home["MOXI_HOME"])
    lay = Layout("cache")
    old_state = root / "state" / "thishost" / "cache"
    old_cache = root / "cache" / "thishost" / "cache"
    old_state.mkdir(parents=True)
    old_cache.mkdir(parents=True)
    assert lay.state_dir(home) == old_state
    assert lay.cache_dir(home) == old_cache
    # Only state and cache were ever keyed by host.
    (root / "data" / "thishost" / "cache").mkdir(parents=True)
    assert lay.data_dir(home) == root / "data" / "cache"
    # Once the new directory exists, it is the one.
    (root / "state" / "cache").mkdir(parents=True)
    assert lay.state_dir(home) == root / "state" / "cache"
    assert lay.cache_dir(home) == old_cache


def test_the_modules_device_variable_names_the_old_dir_first(home, monkeypatch):
    monkeypatch.setattr(paths, "_host_name", lambda: "thishost")
    root = Path(home["MOXI_HOME"])
    (root / "state" / "thishost" / "cache").mkdir(parents=True)
    (root / "state" / "box" / "cache").mkdir(parents=True)
    e = {**home, "MOXI_CACHE_DEVICE": "box", "MOXI_DEVICE": "other"}
    assert Layout("cache").state_dir(e) == root / "state" / "box" / "cache"
    assert Layout("cache").state_dir(home) == root / "state" / "thishost" / "cache"


def test_what_is_not_an_old_dir_is_passed_over(home, monkeypatch):
    monkeypatch.setattr(paths, "_host_name", lambda: "thishost")
    root = Path(home["MOXI_HOME"])
    (root / "state" / "thishost").mkdir(parents=True)
    (root / "state" / "thishost" / "cache").write_text("a file, not a directory")
    (root / "outside" / "cache").mkdir(parents=True)
    e = {**home, "MOXI_CACHE_DEVICE": "../outside"}
    assert Layout("cache").state_dir(e) == root / "state" / "cache"


@POSIX
def test_the_host_name_comes_without_the_socket_module():
    assert paths._host_name() == os.uname().nodename


# -- platform's uname, without a WMI query ------------------------------------------------

def wmi_recorder(monkeypatch):
    """`platform` with its cached uname cleared and its WMI query replaced by one that
    records each call and fails as a query that timed out does."""
    import platform

    asked = []

    def query(*keys):
        asked.append(keys)
        raise OSError("timed out")

    monkeypatch.setattr(platform, "_uname_cache", None)
    monkeypatch.setattr(platform, "_wmi_query", query, raising=False)
    return asked, query


def test_uname_fills_platform_without_a_wmi_query_and_puts_the_query_back(monkeypatch):
    import platform

    asked, query = wmi_recorder(monkeypatch)
    answer = paths.uname()
    assert asked == [] and platform._wmi_query is query
    assert platform._uname_cache is answer
    assert [platform.system(), platform.node(), platform.release(), platform.version(),
            platform.machine()] == list(answer[:5])
    if sys.platform == "win32":
        assert platform.processor() == answer.processor
    assert asked == []


def test_the_host_name_reads_platform_without_a_wmi_query(monkeypatch):
    asked, _ = wmi_recorder(monkeypatch)
    assert paths._host_name()
    assert asked == []


def test_a_requirement_marker_reads_platform_without_a_wmi_query(monkeypatch):
    from moxi import cli
    from moxi._vendor.packaging.requirements import Requirement

    asked, _ = wmi_recorder(monkeypatch)
    assert cli._applies(Requirement('x; platform_machine != "no such machine"'), "")
    assert asked == []


@WINDOWS
def test_on_windows_platform_asks_wmi_through_the_name_uname_replaces(monkeypatch):
    """The tests beside this one pass when no query is recorded, and they would pass as
    well if `platform` stopped asking through `_wmi_query` but still made the query: `uname`
    would then refuse nothing, and the query thread it exists to keep from starting would
    start. Here a plain `platform.uname()` must ask through that name."""
    import platform

    asked, _ = wmi_recorder(monkeypatch)
    platform.uname()
    assert asked, "platform.uname() made no query through platform._wmi_query"


# -- the runtime directory and sockets ----------------------------------------------------

@POSIX
def test_a_created_runtime_dir_is_private(home):
    lay = Layout("cache")
    path = lay.runtime_dir(home)
    assert not path.exists()
    assert lay.runtime_dir(home, create=True) == path
    assert stat.S_IMODE(path.stat().st_mode) == 0o700
    path.chmod(0o755)
    lay.runtime_dir(home, create=True)
    assert stat.S_IMODE(path.stat().st_mode) == 0o700


@WINDOWS
def test_a_created_runtime_dir_grants_only_this_user(home):
    from moxi import _win

    path = Layout("cache").runtime_dir(home, create=True)
    assert path.is_dir()
    assert _win._only_user(path, _win._token_sid(_win._TOKEN_USER))


@POSIX
def test_a_short_socket_path_is_in_the_runtime_dir(monkeypatch, tmp_path):
    # Short roots that need not exist: socket_path makes no runtime directory.
    monkeypatch.setattr(paths, "_SHORT_ROOT", str(tmp_path / "t"))
    monkeypatch.setenv("MOXI_CACHE_RUNTIME_DIR", "/r")
    assert paths.socket_path("cache", "daemon") == "/r/cache/daemon.sock"
    assert paths.socket_path("cache", "page") == "/r/cache/page.sock"
    monkeypatch.setenv("MOXI_HOME", "/h")
    assert paths.socket_path("moxi", "daemon") == "/h/runtime/moxi/daemon.sock"
    assert not (tmp_path / "t").exists()


@POSIX
def test_a_socket_path_follows_the_given_env(monkeypatch, tmp_path):
    monkeypatch.setattr(paths, "_SHORT_ROOT", str(tmp_path / "t"))
    monkeypatch.setenv("MOXI_CACHE_RUNTIME_DIR", "/process")
    given = {"MOXI_CACHE_RUNTIME_DIR": "/given"}
    assert paths.socket_path("cache", "daemon", given) == "/given/cache/daemon.sock"


@POSIX
def test_a_long_socket_path_is_hashed_into_a_private_dir(monkeypatch, tmp_path):
    short = tmp_path / "t"
    monkeypatch.setattr(paths, "_SHORT_ROOT", str(short))
    runtime = tmp_path / ("r" * 100)
    monkeypatch.setenv("MOXI_CACHE_RUNTIME_DIR", str(tmp_path / "process"))
    given = {"MOXI_CACHE_RUNTIME_DIR": str(runtime)}
    long = str(runtime / "cache" / "daemon.sock")
    digest = hashlib.sha256(os.fsencode(long)).hexdigest()[:16]
    got = paths.socket_path("cache", "daemon", given)
    assert got == str(short / f"moxi-{os.getuid()}" / f"{digest}.sock")
    # Under the real /tmp the hashed path is short whatever the long one was.
    real = f"/tmp/moxi-{os.getuid()}/{digest}.sock"
    assert len(os.fsencode(real)) < paths.SOCKET_MAX
    assert stat.S_IMODE((short / f"moxi-{os.getuid()}").stat().st_mode) == 0o700
    assert paths.socket_path("cache", "daemon", given) == got
    assert paths.socket_path("cache", "page", given) != got


@POSIX
def test_a_socket_name_is_one_plain_name(monkeypatch, tmp_path):
    monkeypatch.setattr(paths, "_SHORT_ROOT", str(tmp_path))
    for bad in ("", "..", "a/b"):
        with pytest.raises(ValueError):
            paths.socket_path("cache", bad)


def test_windows_has_no_socket_paths(monkeypatch):
    monkeypatch.setattr(paths, "_WINDOWS", True)
    with pytest.raises(NotImplementedError, match="named pipes"):
        paths.socket_path("cache", "daemon")


# -- this environment's programs ---------------------------------------------------------

def test_script_is_in_this_environments_scripts_dir(monkeypatch, tmp_path):
    monkeypatch.setattr(paths, "_scripts", lambda: tmp_path)
    exe = tmp_path / ("moxi-cache-watch.exe" if sys.platform == "win32" else "moxi-cache-watch")
    exe.write_text("#!/bin/sh\n")
    exe.chmod(0o755)
    assert paths.script("moxi-cache-watch") == exe
    with pytest.raises(FileNotFoundError, match="moxi-cache-gone"):
        paths.script("moxi-cache-gone")


def test_script_never_looks_on_path(monkeypatch, tmp_path):
    elsewhere = tmp_path / "bin"
    elsewhere.mkdir()
    console_script(elsewhere, "moxi-cache-watch")
    monkeypatch.setenv("PATH", str(elsewhere))
    monkeypatch.setattr(paths, "_scripts", lambda: tmp_path / "scripts")
    with pytest.raises(FileNotFoundError):
        paths.script("moxi-cache-watch")


def test_python_is_the_environments_own_path():
    scripts = Path(sysconfig.get_path("scripts"))
    own = scripts / ("python.exe" if sys.platform == "win32" else "python")
    assert own.is_file(), "the tests run in an environment with its own python"
    assert paths.python() == own


def test_python_without_one_in_the_scripts_dir_is_this_interpreter(monkeypatch,
                                                                          tmp_path):
    monkeypatch.setattr(paths, "_scripts", lambda: tmp_path)
    assert paths.python() == Path(sys.executable)


def test_script_tries_pathext_in_the_scripts_dir_only(monkeypatch, tmp_path):
    """The Windows search, by hand: each PATHEXT extension in the scripts directory, and
    never the working directory, where a file of the same name may stand."""
    scripts, here = tmp_path / "scripts", tmp_path / "here"
    scripts.mkdir()
    here.mkdir()
    (here / "moxi-cache-watch.exe").write_text("")
    monkeypatch.chdir(here)
    monkeypatch.setattr(paths, "_WINDOWS", True)
    monkeypatch.setenv("PATHEXT", ".COM;.EXE")
    monkeypatch.setattr(os, "pathsep", ";")
    monkeypatch.setattr(paths, "_scripts", lambda: scripts)
    with pytest.raises(FileNotFoundError):
        paths.script("moxi-cache-watch")
    exe = scripts / "moxi-cache-watch.exe"
    exe.write_text("")
    exe.chmod(0o755)
    assert paths.script("moxi-cache-watch") == exe
    assert paths.script("moxi-cache-watch.exe") == exe     # a name with its extension
    for bad in ("", "..", "sub/moxi-cache-watch", "sub\\moxi-cache-watch"):
        with pytest.raises(FileNotFoundError):
            paths.script(bad)


@WINDOWS
def test_script_on_windows_never_takes_a_file_in_the_working_dir(monkeypatch,
                                                                       tmp_path):
    scripts, here = tmp_path / "scripts", tmp_path / "here"
    scripts.mkdir()
    here.mkdir()
    (here / "moxi-cache-watch.exe").write_text("")
    monkeypatch.chdir(here)
    monkeypatch.setattr(paths, "_scripts", lambda: scripts)
    with pytest.raises(FileNotFoundError):
        paths.script("moxi-cache-watch")


@WINDOWS
def test_script_and_python_find_exe_files_on_windows():
    assert paths.python().name == "python.exe"
    assert paths.script("moxi").suffix.lower() == ".exe"


# -- a user's home in a given environment ---------------------------------------------------

@POSIX
def test_a_given_home_expands_only_this_users_tilde():
    import pwd

    me = pwd.getpwuid(os.getuid())
    given = {"HOME": "/home/given"}
    assert paths._expanduser("~", given) == "/home/given"
    assert paths._expanduser("~/x", given) == "/home/given/x"
    assert paths._expanduser(f"~{me.pw_name}/x", given) == os.path.join(me.pw_dir, "x")
    assert paths._expanduser("/abs/~x", given) == "/abs/~x"


@POSIX
@pytest.mark.parametrize("given", [{}, {"HOME": ""}])
def test_no_home_or_an_empty_one_expands_from_the_user_database(monkeypatch, given):
    import pwd

    monkeypatch.setenv("HOME", "/poisoned/process/home")
    account = pwd.getpwuid(os.getuid()).pw_dir
    assert paths._expanduser("~", given) == account
    assert paths._expanduser("~/x", given) == os.path.join(account, "x")
    assert paths.home(given) == Path(account)


@POSIX
def test_home_reads_the_mapping_and_the_process_only_without_one(monkeypatch):
    monkeypatch.setenv("HOME", "/the/process")
    assert paths.home({"HOME": "/the/mapping"}) == Path("/the/mapping")
    assert paths.home() == Path("/the/process")
    assert paths._expanduser("~/x", os.environ) == "/the/process/x"


def test_a_home_nothing_places_raises_and_leaves_a_tilde_as_it_is(monkeypatch):
    monkeypatch.setattr(paths, "_WINDOWS", False)
    monkeypatch.setattr(paths, "_account_home", lambda: None)
    with pytest.raises(LookupError, match="home folder"):
        paths.home({})
    assert paths._expanduser("~/.local/share", {}) == "~/.local/share"


# -- Claude Code's folder -----------------------------------------------------------------

@POSIX
@pytest.mark.parametrize("value", [None, ""])
def test_claude_home_unset_or_empty_is_the_homes_claude_dir(value):
    given = env() if value is None else env(CLAUDE_CONFIG_DIR=value)
    assert paths.claude_home(given) == Path(HOME, ".claude")


@POSIX
def test_claude_home_takes_an_absolute_value_as_given():
    assert paths.claude_home(env(CLAUDE_CONFIG_DIR="/elsewhere/cc")) == Path("/elsewhere/cc")


@POSIX
@pytest.mark.parametrize(("value", "under"), [("~", ""), ("~/x", "x"), ("~/x/y", "x/y")])
def test_claude_home_reads_a_tilde_as_the_given_environments_home(value, under, monkeypatch):
    monkeypatch.setenv("HOME", "/the/process")
    assert paths.claude_home(env(CLAUDE_CONFIG_DIR=value)) == Path(HOME, under)
    # Without a mapping, the process's own home.
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", value)
    assert paths.claude_home() == Path("/the/process", under)


@POSIX
def test_claude_home_takes_a_relative_value_as_given(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert paths.claude_home(env(CLAUDE_CONFIG_DIR="cc")) == Path("cc")
    # A folder named `~` is not a home: only a leading `~` or `~/` is.
    assert paths.claude_home(env(CLAUDE_CONFIG_DIR="cc/~/x")) == Path("cc/~/x")


@POSIX
def test_claude_home_reads_the_env_by_name_alone(monkeypatch):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", "/the/process/cc")
    assert paths.claude_home(env()) == Path(HOME, ".claude")
    assert paths.claude_home() == Path("/the/process/cc")


@pytest.mark.parametrize("value", [None, "", "~", "~/x"])
def test_claude_home_raises_when_it_needs_a_home_nothing_places(value, monkeypatch):
    monkeypatch.setattr(paths, "_WINDOWS", False)
    monkeypatch.setattr(paths, "_account_home", lambda: None)
    given = {} if value is None else {"CLAUDE_CONFIG_DIR": value}
    with pytest.raises(LookupError, match="home folder"):
        paths.claude_home(given)


def test_claude_home_needs_no_home_for_a_value_without_a_tilde(monkeypatch):
    monkeypatch.setattr(paths, "_WINDOWS", False)
    monkeypatch.setattr(paths, "_account_home", lambda: None)
    assert paths.claude_home({"CLAUDE_CONFIG_DIR": "/cc"}) == Path("/cc")


def test_claude_home_on_windows_reads_userprofile(monkeypatch):
    monkeypatch.setattr(paths, "_WINDOWS", True)
    given = {"USERPROFILE": "C:/Users/ada"}
    assert paths.claude_home(given) == Path("C:/Users/ada", ".claude")
    assert paths.claude_home({**given, "CLAUDE_CONFIG_DIR": "~\\cc"}) == Path(
        "C:/Users/ada\\cc")


@pytest.fixture(name="shell_dirs")
def shell_dirs_fixture(monkeypatch):
    """Windows as the core sees it, with the shell's known folders made up: `profile`,
    `local` and `roaming` under `/Shell`. Unset, a name the shell gives nothing for."""
    from moxi import _win

    given = {"roaming": "/Shell/Roaming", "local": "/Shell/Local", "profile": "/Shell/Me"}

    def known_folder(name):  # noqa: MX3 -- mirrors the Windows Known Folders helper
        if name not in given:
            raise OSError(f"the shell gives no {name} folder for this user")
        return given[name]

    monkeypatch.setattr(paths, "_WINDOWS", True)
    monkeypatch.setattr(_win, "known_folder", known_folder)
    return given


def test_the_windows_home_is_userprofile_then_homedrive_and_homepath_then_the_shell(
        shell_dirs, monkeypatch):
    monkeypatch.setenv("USERPROFILE", "/poisoned")
    assert paths.home({"USERPROFILE": "C:/Users/ada"}) == Path("C:/Users/ada")
    split = {"HOMEDRIVE": "D:", "HOMEPATH": "/Users/ada"}
    assert paths.home(split) == Path("D:/Users/ada")
    assert paths.home({"USERPROFILE": "", **split}) == Path("D:/Users/ada")
    assert paths.home({"USERPROFILE": "", "HOMEPATH": ""}) == Path("/Shell/Me")
    assert paths.home({"HOME": "/not/read/on/windows"}) == Path("/Shell/Me")
    assert paths._expanduser("~\\.claude", {"USERPROFILE": "C:/Users/ada"}) == (
        "C:/Users/ada\\.claude")
    del shell_dirs["profile"]
    with pytest.raises(LookupError):
        paths.home({})


def test_the_windows_dirs_are_the_overrides_else_the_shells(shell_dirs, monkeypatch):
    monkeypatch.setenv("WIN_PD_OVERRIDE_APPDATA", "/poisoned/roaming")
    monkeypatch.setenv("WIN_PD_OVERRIDE_LOCAL_APPDATA", "/poisoned/local")
    monkeypatch.setenv("APPDATA", "/poisoned/appdata")
    monkeypatch.setenv("LOCALAPPDATA", "/poisoned/localappdata")
    assert paths.windows_dirs({}) == ("/Shell/Roaming", "/Shell/Local")
    assert paths.windows_dirs({"APPDATA": "/a", "LOCALAPPDATA": "/l"}) == (
        "/Shell/Roaming", "/Shell/Local")
    assert paths.windows_dirs({"WIN_PD_OVERRIDE_APPDATA": "/r",
                                   "WIN_PD_OVERRIDE_LOCAL_APPDATA": "/l"}) == ("/r", "/l")
    # Empty or blank reads as unset, as platformdirs reads these names (it strips them).
    assert paths.windows_dirs({"WIN_PD_OVERRIDE_APPDATA": "",
                                   "WIN_PD_OVERRIDE_LOCAL_APPDATA": "  "}) == (
        "/Shell/Roaming", "/Shell/Local")
    assert paths.windows_dirs() == ("/poisoned/roaming", "/poisoned/local")
    lay = Layout("cache")
    assert lay.data_dir({"WIN_PD_OVERRIDE_LOCAL_APPDATA": ""}) == Path(
        "/Shell/Local/moxi/data/cache")
    assert lay.config_dir({"WIN_PD_OVERRIDE_APPDATA": "/r"}) == Path(
        "/r/moxi/config/cache")


def test_the_core_no_longer_needs_platformdirs():
    from importlib import metadata

    wanted = metadata.requires("moxi") or []
    assert not [line for line in wanted if line.startswith("platformdirs")]


# -- Pi's agent folder, read by Pi's own path rule -------------------------------------

#: `PI_CODING_AGENT_DIR` and the folder Pi 1.9.0's `getAgentDir` gives for it on Linux and
#: macOS with the home these tests give, as Node 22 running Pi's own code gave it.
PI_POSIX = [
    ("~", HOME),
    ("~/pa", HOME + "/pa"),
    ("~//pa", HOME + "/pa"),
    ("~/a/../pa", HOME + "/pa"),
    ("~root/pa", "~root/pa"),
    ("~\\pa", "~\\pa"),
    ("rel/pa", "rel/pa"),
    ("/abs/pa", "/abs/pa"),
    ("/c/x", "/c/x"),
    ("/mnt/c/x", "/mnt/c/x"),
    ("file:///abs/pa", "/abs/pa"),
    ("file://localhost/abs/pa", "/abs/pa"),
    ("file://LOCALHOST/abs/pa", "/abs/pa"),
    ("file:///abs/p%20a", "/abs/p a"),
    ("file:///abs/%C3%A9", "/abs/\u00e9"),
    ("file:///abs/a/../pa", "/abs/pa"),
    ("file:///abs/%2e%2E/pa", "/pa"),
    ("file:///abs/pa?q#f", "/abs/pa"),
    ("file:///abs\\pa", "/abs/pa"),
    ("file:///abs/pa ", "/abs/pa"),
    ("file:///ab\ts/pa", "/abs/pa"),
    ("file://", "/"),
    ("file:///..", "/"),
    ("file://C:/x", "/C:/x"),
    ("file:///C:/../x", "/C:/x"),
    ("~/file:///x", HOME + "/file:/x"),
]
#: Values Pi 1.9.0 refuses there: Node's `fileURLToPath` throws, so Pi doesn't start.
PI_POSIX_REFUSED = ["file://host/abs/pa", "file:///abs/a%2fb", "file:///abs/%zz",
                    "file:///abs/%C3"]
#: The same on Windows, with the profile folder at `C:\Users\you`: Pi's rule computed
#: with Node's win32 path functions and `fileURLToPath(url, {windows: true})`.
PI_WINDOWS = [
    ("~", "C:\\Users\\you"),
    ("~/pa", "C:\\Users\\you\\pa"),
    ("~\\pa", "C:\\Users\\you\\pa"),
    ("~\\a\\..\\pa", "C:\\Users\\you\\pa"),
    ("~root\\pa", "~root\\pa"),
    ("rel\\pa", "rel\\pa"),
    ("C:\\x\\pa", "C:\\x\\pa"),
    ("/c/x/pa", "C:\\x\\pa"),
    ("/C", "C:\\"),
    ("/c/", "C:\\"),
    ("/mnt/d/x", "D:\\x"),
    ("/mnt/c", "C:\\"),
    ("/cygdrive/c/x/pa", "C:\\x\\pa"),
    ("/c/x\\pa", "/c/x\\pa"),
    ("//srv/x", "//srv/x"),
    ("/cc/x", "/cc/x"),
    ("file:///C:/x/pa", "C:\\x\\pa"),
    ("file:///c:/x/a/../pa", "c:\\x\\pa"),
    ("file:///C:/../x", "C:\\x"),
    ("file:///C:/p%20a", "C:\\p a"),
    ("file:///C|/x", "C:\\x"),
    ("file://C:/x", "C:\\x"),
    ("file://localhost/C:/x", "C:\\x"),
    ("file://srv/share/pa", "\\\\srv\\share\\pa"),
    ("file://SRV/s/x", "\\\\srv\\s\\x"),
]
PI_WINDOWS_REFUSED = ["file:///x/pa", "file:///C:/a%5cb", "file://s%20v/x"]


@pytest.mark.parametrize("value, expected", PI_POSIX)
def test_pi_s_agent_dir_is_read_as_pi_reads_it(value, expected, monkeypatch):
    monkeypatch.setattr(paths, "_WINDOWS", False)
    given = env(PI_CODING_AGENT_DIR=value)
    assert paths.pi_agent_dir(given) == Path(expected)


@pytest.mark.parametrize("value", PI_POSIX_REFUSED)
def test_a_file_url_pi_refuses_places_no_agent_dir(value, monkeypatch):
    monkeypatch.setattr(paths, "_WINDOWS", False)
    with pytest.raises(LookupError, match="Pi can't read PI_CODING_AGENT_DIR="):
        paths.pi_agent_dir(env(PI_CODING_AGENT_DIR=value))


@pytest.mark.parametrize("value, expected", PI_WINDOWS)
def test_on_windows_pi_s_rule_reads_shell_drives_shares_and_backslashes(value, expected):
    assert paths._pi_path(value, lambda: "C:\\Users\\you", windows=True) == expected


@pytest.mark.parametrize("value", PI_WINDOWS_REFUSED)
def test_on_windows_a_file_url_with_no_drive_or_a_bad_host_is_refused(value):
    with pytest.raises(ValueError):
        paths._pi_path(value, lambda: "C:\\Users\\you", windows=True)


def test_on_windows_pi_s_home_is_the_profile_never_homepath(monkeypatch):
    monkeypatch.setattr(paths, "_WINDOWS", True)
    win = {"USERPROFILE": "C:\\Users\\you", "HOMEDRIVE": "D:", "HOMEPATH": "\\else"}
    assert str(paths.pi_agent_dir(win)) == str(Path("C:\\Users\\you\\.pi\\agent"))
    assert str(paths.pi_agent_dir({**win, "PI_CODING_AGENT_DIR": "/mnt/d/pa"})) == \
        str(Path("D:\\pa"))


# -- finding a program on a given PATH ----------------------------------------------------

def _program(program_dir: Path, name: str) -> Path:
    program_dir.mkdir(parents=True, exist_ok=True)
    path = program_dir / name
    path.write_text("#!/bin/sh\n")
    path.chmod(0o755)
    return path


@POSIX
def test_which_searches_the_mappings_path_alone(tmp_path, monkeypatch):
    mine = _program(tmp_path / "mine", "tool")
    poisoned = _program(tmp_path / "poisoned", "tool")
    monkeypatch.setenv("PATH", str(poisoned.parent))
    assert paths.which("tool", {"PATH": str(mine.parent)}) == str(mine)
    assert paths.which("tool") == str(poisoned)
    assert paths.which("tool", {"PATH": ""}) is None
    # No PATH at all: the system's default path, never the process's.
    assert paths.which("tool", {}) is None


def test_which_on_windows_tries_the_mappings_pathext(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "_WINDOWS", True)
    one = _program(tmp_path / "one", "tool.FOO")
    two = _program(tmp_path / "two", "tool.EXE")
    monkeypatch.setenv("PATHEXT", ".BAR")
    monkeypatch.setenv("PATH", str(two.parent))
    search = f"{one.parent};{two.parent}"
    assert paths.which("tool", {"PATH": search, "PATHEXT": ".FOO"}) == str(one)
    assert paths.which("tool", {"PATH": search, "PATHEXT": ".BAR;.EXE"}) == str(two)
    # Windows' own list without PATHEXT; nothing at all without PATH.
    assert paths.which("tool", {"PATH": search}) == str(two)
    assert paths.which("tool", {"PATHEXT": ".EXE"}) is None
    assert paths.which("tool.FOO", {"PATH": search, "PATHEXT": ".FOO"}) == str(one)


# -- the anchor ---------------------------------------------------------------------------

#: Every variable that moves one of the core's roots or the home, set at once.
EVERY_STORE_VARIABLE = dict(
    HOME="/elsewhere", MOXI_HOME="/m", MOXI_MOXI_HOME="/mm", XDG_DATA_HOME="/x/data",
    XDG_STATE_HOME="/x/state", XDG_CACHE_HOME="/x/cache", XDG_CONFIG_HOME="/x/config",
    XDG_RUNTIME_DIR="/run/user/1", USERPROFILE="C:/elsewhere", LOCALAPPDATA="/l",
    APPDATA="/a", WIN_PD_OVERRIDE_LOCAL_APPDATA="/o/local", WIN_PD_OVERRIDE_APPDATA="/o/roam")


@POSIX
def test_the_anchor_is_the_core_data_default_under_the_accounts_home(monkeypatch):
    import pwd

    account = pwd.getpwuid(os.getuid()).pw_dir
    monkeypatch.delenv("MOXI_ANCHOR_HOME")
    expected = Path(account, ".local/share/moxi/moxi")
    assert paths.anchor_dir() == expected
    assert paths.anchor_dir({}) == expected
    assert paths.terminal_record({}) == expected / "terminal.json"
    # With HOME the account's home and nothing else set, it is the core's data directory.
    assert paths.anchor_dir({"HOME": account}) == paths.core().data_dir({"HOME": account})


@POSIX
@pytest.mark.parametrize("variable", sorted(EVERY_STORE_VARIABLE))
def test_no_store_variable_and_not_home_moves_the_anchor(monkeypatch, variable):
    import pwd

    monkeypatch.delenv("MOXI_ANCHOR_HOME")
    monkeypatch.setenv(variable, EVERY_STORE_VARIABLE[variable])
    account = pwd.getpwuid(os.getuid()).pw_dir
    assert paths.anchor_dir() == Path(account, ".local/share/moxi/moxi")
    assert paths.anchor_dir(EVERY_STORE_VARIABLE) == Path(account, ".local/share/moxi/moxi")


def test_the_windows_anchor_is_under_the_shells_local_dir(shell_dirs):
    assert paths.anchor_dir({}) == Path("/Shell/Local/moxi/data/moxi")
    assert paths.anchor_dir(EVERY_STORE_VARIABLE) == Path("/Shell/Local/moxi/data/moxi")
    assert paths.anchor_dir({"MOXI_ANCHOR_HOME": "/kit"}) == Path("/kit/moxi/data/moxi")


@POSIX
def test_an_account_the_user_database_lacks_has_no_anchor(monkeypatch):
    import pwd

    def no_entry(uid):
        raise KeyError(f"getpwuid(): uid not found: {uid}")

    monkeypatch.setattr(paths, "_WINDOWS", False)
    monkeypatch.setattr(os, "getuid", lambda: 4242, raising=False)
    monkeypatch.setattr(pwd, "getpwuid", no_entry)
    with pytest.raises(paths.NoAnchor) as raised:
        paths.anchor_dir({"HOME": "/a/home/that/is/not/the/account"})
    assert raised.value.uid == 4242
    assert raised.value.cause == "the account has no entry in the user database (uid 4242)"
    assert raised.value.step == "give uid 4242 an entry in the user database"
    with pytest.raises(paths.NoAnchor):
        paths.terminal_record({})
    # The seam still places it.
    assert paths.anchor_dir({"MOXI_ANCHOR_HOME": "/kit"}) == Path(
        "/kit/.local/share/moxi/moxi")


def test_a_windows_account_with_no_local_dir_has_no_anchor(shell_dirs):
    del shell_dirs["local"]
    with pytest.raises(paths.NoAnchor) as raised:
        paths.anchor_dir({"LOCALAPPDATA": "/l", "WIN_PD_OVERRIDE_LOCAL_APPDATA": "/o"})
    assert raised.value.cause == "the shell gives no local application data folder"
    assert raised.value.step == "sign in as a user with a profile"
    assert raised.value.uid is None


def test_the_test_kits_variable_stands_in_for_the_accounts_dir(fence, monkeypatch):
    if sys.platform == "win32":
        assert paths.anchor_dir() == Path(fence.env["LOCALAPPDATA"], "moxi", "data", "moxi")
    else:
        assert paths.anchor_dir() == fence.home / ".local/share/moxi/moxi"
    # Under the fence, as for a person whose HOME is the account's and who sets no
    # MOXI_HOME (this package's conftest sets one), it is the core's data directory.
    unmoved = {k: v for k, v in os.environ.items() if k != "MOXI_HOME"}
    assert paths.anchor_dir() == paths.core().data_dir(unmoved)
    assert paths.anchor_dir({"MOXI_ANCHOR_HOME": "/kit"}) != paths.anchor_dir()
    with pytest.raises(paths.NoAnchor, match="not a full path"):
        paths.anchor_dir({"MOXI_ANCHOR_HOME": "relative/kit"})


@WINDOWS
def test_the_windows_anchor_is_the_users_real_local_dir(monkeypatch):
    from moxi import _win

    monkeypatch.delenv("MOXI_ANCHOR_HOME")
    local = _win.known_folder("local")
    assert paths.anchor_dir() == Path(local, "moxi", "data", "moxi")
    # The fence points LOCALAPPDATA and the override at the test's tmp; neither moves it.
    assert Path(os.environ["LOCALAPPDATA"]) != Path(local)
    assert paths.anchor_dir(os.environ) == Path(local, "moxi", "data", "moxi")


@WINDOWS
def test_the_windows_shell_dirs_are_the_real_ones(fence, monkeypatch):
    from moxi import _win

    # The shell expands its folders from USERPROFILE unless asked with the account's
    # token; the fence's USERPROFILE is the test's home, so these are the token's.
    real = _win.known_folder("local")
    assert not Path(real).is_relative_to(fence.home)
    monkeypatch.setenv("USERPROFILE", str(fence.home / "moved"))
    assert _win.known_folder("local") == real
    assert paths.windows_dirs({}) == (_win.known_folder("roaming"),
                                          _win.known_folder("local"))
    assert paths.home({}) == Path(_win.known_folder("profile"))
    for name in ("roaming", "local", "profile"):
        assert os.path.isabs(_win.known_folder(name))


# -- import cost --------------------------------------------------------------------------

def test_importing_paths_loads_nothing_it_defers():
    code = ("import sys, moxi.paths; "
            "print(' '.join(m for m in ('socket', 'sysconfig', 'platformdirs', 'shutil', "
            "'uuid', 'hashlib') if m in sys.modules))")
    out = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True,
                         check=True).stdout
    assert out.strip() == ""


# -- a link's target ----------------------------------------------------------------------

@pytest.mark.parametrize(("kept", "spelled"), [
    ("\\\\?\\C:\\Users\\you\\dotfiles\\CLAUDE.md", "C:\\Users\\you\\dotfiles\\CLAUDE.md"),
    ("\\\\?\\UNC\\server\\share\\notes", "\\\\server\\share\\notes"),
    ("C:/Users/you/skills/tidy", "C:\\Users\\you\\skills\\tidy"),
    ("../../skills/tidy", "..\\..\\skills\\tidy"),
    ("\\\\?\\Volume{0b1c}\\notes", "\\\\?\\Volume{0b1c}\\notes"),
])
def test_a_link_target_on_windows_is_spelled_as_windows_spells_a_path(monkeypatch, kept,
                                                                     spelled):
    monkeypatch.setattr(paths, "_WINDOWS", True)
    monkeypatch.setattr(os, "readlink", lambda path: kept)
    assert paths.link_target("link") == spelled


@POSIX
@pytest.mark.usefixtures("needs_symlinks")
def test_a_link_target_elsewhere_is_what_readlink_reads(tmp_path):
    (tmp_path / "link").symlink_to("../a/b")
    assert paths.link_target(tmp_path / "link") == "../a/b"


def test_a_links_target_reads_as_the_path_it_was_made_from(tmp_path):
    from moxi_dev.testing import need_symlinks

    need_symlinks()
    target = tmp_path / "dotfiles" / "CLAUDE.md"
    target.parent.mkdir()
    target.write_text("# rules\n")
    (tmp_path / "abs").symlink_to(target)
    (tmp_path / "rel").symlink_to(os.path.join("dotfiles", "CLAUDE.md"))
    assert paths.link_target(tmp_path / "abs") == str(target)
    assert paths.link_target(tmp_path / "rel") == os.path.join("dotfiles", "CLAUDE.md")


@WINDOWS
def test_a_junctions_target_reads_as_the_path_it_was_made_from(tmp_path):
    import _winapi

    (tmp_path / "skills").mkdir()
    _winapi.CreateJunction(str(tmp_path / "skills"), str(tmp_path / "joined"))
    assert paths.link_target(tmp_path / "joined") == str(tmp_path / "skills")


def test_a_path_that_is_no_link_raises():
    with pytest.raises(OSError):
        paths.link_target(__file__)


def test_the_link_reader_and_uname_are_public_names():
    # Other modules call both; a star import and the API reader take __all__.
    assert "link_target" in paths.__all__ and "uname" in paths.__all__
