"""The core's write guard: the run detector, the snapshot, the real set, and what it
refuses and lets through, in children that stand in for a test's processes."""

from __future__ import annotations

import hashlib
import json
import os
import socket
import sqlite3
import subprocess
import sys
import textwrap
import uuid
from pathlib import Path

import pytest

from moxi import _guard, _guard_impl, paths, writes
from moxi_dev import testing

import walk_probe

WINDOWS = sys.platform == "win32"
POSIX = pytest.mark.skipif(WINDOWS, reason="the user database, Unix sockets and HOME")
ON_WINDOWS = pytest.mark.skipif(not WINDOWS, reason="the Windows shell gives these places")
LINUX = sys.platform.startswith("linux")

#: The variables a row's child never inherits (Proof): the kit's marker and run name,
#: the handed set, every Moxi locator, the XDG homes, the harness homes and pytest's own.
DROPPED_PREFIXES = ("MOXI_", "XDG_", "PYTEST_", "CLAUDE", "CODEX_", "OPENCODE",
                    "PI_CODING_AGENT_DIR", "WIN_PD_OVERRIDE_")
DROPPED = frozenset({"HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "HOMEDRIVE",
                     "HOMEPATH"})
#: What a child started by a test carries.
UNDER_A_TEST = {"PYTEST_CURRENT_TEST": "test_unfenced.py::row (call)"}


def built(**names: str) -> dict[str, str]:
    """An environment for a row's child: this one without `DROPPED_PREFIXES` and
    `DROPPED`, then `names`."""
    env = {key: value for key, value in os.environ.items()
           if not key.upper().startswith(DROPPED_PREFIXES) and key.upper() not in DROPPED}
    env.pop("PYTHONDONTWRITEBYTECODE", None)
    env.update(names)
    return env


def stand_in(root: Path) -> dict[str, str]:
    """A stand-in account under `root`, as a start environment (Proof)."""
    home = root / "acct"
    home.mkdir(parents=True, exist_ok=True)
    if WINDOWS:
        local, roaming = home / "AppData" / "Local", home / "AppData" / "Roaming"
        return {"USERPROFILE": str(home), "LOCALAPPDATA": str(local),
                "APPDATA": str(roaming), "WIN_PD_OVERRIDE_LOCAL_APPDATA": str(local),
                "WIN_PD_OVERRIDE_APPDATA": str(roaming),
                paths.ANCHOR_HOME_ENV: str(local)}
    return {"HOME": str(home), paths.ANCHOR_HOME_ENV: str(home)}


def handed(env: dict[str, str]) -> str:
    """The `MOXI_REAL_PLACES` value a clean process with environment `env` hands down."""
    return json.dumps([place.as_dict() for place in _guard.places_of(env, account=False)])


def child(code: str, env: dict[str, str], *args: str) -> dict:
    """Run `code` in a child with `env`; it prints one JSON object as its last line."""
    done = subprocess.run([sys.executable, "-c", textwrap.dedent(code), *args], env=env,
                          capture_output=True, text=True, timeout=120, check=False)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout.strip().splitlines()[-1])


def tree(root: Path) -> dict[str, str]:
    """Every file and folder under `root`, each file with its bytes' hash."""
    found = {}
    for top, dirs, names in os.walk(root):
        for name in dirs:
            found[os.path.join(top, name)] = "dir"
        for name in names:
            path = os.path.join(top, name)
            with open(path, "rb") as fh:
                found[path] = hashlib.sha256(fh.read()).hexdigest()
    return found


@pytest.fixture
def root():
    """A short folder for a stand-in tree, so a socket in it keeps a short path."""
    with testing.short_dir() as made:
        yield Path(os.path.realpath(made))


# --- the detector -------------------------------------------------------------------------

def test_each_pytest_variable_alone_is_a_run():
    assert paths.running_under_pytest({"PYTEST_CURRENT_TEST": "x"}) \
        == "PYTEST_CURRENT_TEST is set"
    assert paths.running_under_pytest({"PYTEST_VERSION": "9"}) == "PYTEST_VERSION is set"


def test_a_run_pid_naming_the_live_run_is_a_run():
    run = os.environ[testing.RUN_PID_ENV]
    assert paths.running_under_pytest({testing.RUN_PID_ENV: run}) \
        == f"MOXI_TEST_RUN_PID names the pytest run {run}", walk_probe.chain()


def test_this_run_s_own_frames_are_a_run():
    assert paths.running_under_pytest({}) == "pytest's session is running"


DETECTOR = """\
import json, os, sys
import _pytest.config, _pytest.main
from moxi import paths
out = {"imported": paths.running_under_pytest({}),
       "dead": paths.running_under_pytest({"MOXI_TEST_RUN_PID": "4194303999"}),
       "no pytest": paths.running_under_pytest({"MOXI_TEST_RUN_PID": str(os.getpid())}),
       "junk": paths.running_under_pytest({"MOXI_TEST_RUN_PID": "12ab"})}
def main():
    return paths.running_under_pytest({})
_pytest.config.main = main
out["entry"] = main()
_pytest.config.main = None
def wrap_session():
    return paths.running_under_pytest({})
_pytest.main.wrap_session = wrap_session
out["session"] = wrap_session()
out["after"] = paths.running_under_pytest({})
print(json.dumps(out))
"""


def test_an_imported_pytest_and_a_stale_run_pid_are_no_run_and_each_frame_is_one():
    found = child(DETECTOR, built())
    assert found == {"imported": None, "dead": None, "no pytest": None, "junk": None,
                     "entry": "pytest's session is running",
                     "session": "pytest's session is running", "after": None}


def test_the_pytest_functions_the_detector_reads_still_exist():
    import _pytest.config
    import _pytest.main

    assert callable(_pytest.config.main) and callable(_pytest.main.wrap_session)
    found = [name for module_name, name in paths._mark.PYTEST_FRAMES
             if callable(getattr(sys.modules[module_name], name, None))]
    assert "wrap_session" in found and {"main", "_main"} & set(found)
    # The command line's own run passes through one of them: this test runs inside it.
    assert paths._mark.pytest_frame()


IMPORTS_PYTEST = """\
import json, pytest
from moxi import _guard, files, paths
target = paths.Layout("launcher").config_file()
files.atomic_write(target, "written\\n")
print(json.dumps({"installed": _guard.INSTALLED, "clean": _guard.STATE.clean,
                  "text": target.read_text()}))
"""


IMPORTS_CORE_THEN_WRITES = """\
import sys
import moxi
heavy = [name for name in ("dataclasses", "inspect", "json", "moxi._guard_impl")
         if name in sys.modules]
import json, os
os.environ["PYTEST_CURRENT_TEST"] = "test_first_write.py::test_write (call)"
from pathlib import Path
try:
    Path(sys.argv[1]).write_text("changed\\n")
except Exception as exc:
    print(json.dumps({"heavy": heavy, "type": type(exc).__name__, "text": str(exc)}))
else:
    print(json.dumps({"heavy": heavy, "type": None}))
"""


@POSIX
def test_importing_the_core_stays_light_and_its_first_real_write_is_refused(root):
    env = stand_in(root)
    target = root / "acct" / ".config" / "moxi" / "launcher" / "config.toml"
    target.parent.mkdir(parents=True)
    target.write_text("sentinel\n")
    found = child(IMPORTS_CORE_THEN_WRITES, built(**env), str(target))
    assert found["heavy"] == []
    assert found["type"] == "UnfencedTest"
    assert str(target) in found["text"]
    assert target.read_text() == "sentinel\n"


WRITES_WITH_NO_RUN_THEN_STARTS_A_CHILD = """\
import os, sqlite3, subprocess, sys
import moxi
from pathlib import Path
Path(sys.argv[1], "plain.txt").write_text("written\\n")
sqlite3.connect(os.path.join(sys.argv[1], "store.db")).close()
after_writes = "moxi._guard_impl" in sys.modules
env = dict(os.environ)
subprocess.run([sys.executable, "-c", "pass"], env=env, check=True)
import json
print(json.dumps({"after_writes": after_writes,
                  "after_child": "moxi._guard_impl" in sys.modules,
                  "handed": "MOXI_REAL_PLACES" in env}))
"""


def test_a_process_with_no_run_writes_without_loading_the_judge(root):
    """With no run variable and no pytest frame, writes leave the judging half unloaded;
    starting a child still loads it and hands the child the real set."""
    work = root / "work"
    work.mkdir()
    found = child(WRITES_WITH_NO_RUN_THEN_STARTS_A_CHILD, built(**stand_in(root)),
                  str(work))
    assert found == {"after_writes": False, "after_child": True, "handed": True}


@POSIX
def test_a_child_that_imports_pytest_and_runs_none_writes_a_real_place(root):
    found = child(IMPORTS_PYTEST, built(**stand_in(root)))
    assert found == {"installed": True, "clean": True, "text": "written\n"}


# --- the snapshot ---------------------------------------------------------------------------

def test_a_snapshot_is_a_test_s_when_a_test_could_have_chosen_it():
    run = os.environ[testing.RUN_PID_ENV]
    chosen = _guard.chosen_by_test
    assert chosen({"PYTEST_CURRENT_TEST": "x"}, frame_at_start=True)
    assert chosen({testing.RUN_PID_ENV: run}, frame_at_start=True, own_pid=1), \
        walk_probe.chain()
    assert chosen({"PYTEST_VERSION": "9"}, frame_at_start=False)
    assert chosen({}, frame_at_start=False) is None
    assert chosen({"PYTEST_VERSION": "9"}, frame_at_start=True) is None
    # The run's own process names itself: that is no test's choice.
    assert chosen({testing.RUN_PID_ENV: run}, frame_at_start=True,
                  own_pid=int(run)) is None
    assert chosen({testing.RUN_PID_ENV: "4194303999"}, frame_at_start=False) is None


def test_this_run_s_first_import_was_clean():
    # moxi-dev imports the core while pytest loads its plugins, inside pytest's own frame.
    assert _guard.INSTALLED
    under_xdist = "PYTEST_XDIST_WORKER" in os.environ
    assert _guard.STATE.clean is not under_xdist


# --- the real set ---------------------------------------------------------------------------

def where(places, name: str) -> list[str]:
    return sorted(place.path for place in places if place.name == name)


def real(path: Path | str) -> str:
    return os.path.realpath(path)


@POSIX
def test_each_resolver_gives_its_default_from_a_home_alone(tmp_path):
    home = tmp_path / "h"
    places = _guard.places_of({"HOME": str(home)}, account=False)
    roots = sorted(place.path for place in places if place.group == _guard.MOXI)
    assert roots == sorted({real(home / ".local/share/moxi"), real(home / ".local/state/moxi"),
                            real(home / ".cache/moxi"), real(home / ".config/moxi"),
                            real(home / ".local/state/moxi/runtime")})
    assert where(places, "Claude Code's folder") == [real(home / ".claude")]
    assert where(places, "Claude Code's .claude.json") == [real(home / ".claude.json")]
    assert where(places, "Codex's home") == [real(home / ".codex")]
    assert where(places, "OpenCode's config folder") == [real(home / ".config/opencode")]
    assert where(places, "Pi's agent folder") == [real(home / ".pi/agent")]
    assert where(places, "Muse's config folder") == [real(home / ".config/muse")]
    assert where(places, "Antigravity's config folder") == [real(home / ".gemini/config")]
    assert where(places, "the systemd user unit folder") == [real(home / ".config/systemd/user")]
    assert where(places, "the launchd agents folder") == [real(home / "Library/LaunchAgents")]
    assert all(place.why == "HOME as this run's first process saw it" for place in places)


@POSIX
def test_each_resolver_gives_the_place_its_own_variable_names(tmp_path):
    rows = {
        "MOXI_HOME": ("Moxi's config folder", tmp_path / "m" / "config"),
        "MOXI_LAUNCHER_HOME": ("Moxi's config folder", tmp_path / "MOXI_LAUNCHER_HOME" / "config"),
        "MOXI_LAUNCHER_CONFIG_HOME": ("Moxi's config folder", tmp_path / "MOXI_LAUNCHER_CONFIG_HOME"),
        "MOXI_LAUNCHER_RUNTIME_DIR": ("Moxi's runtime folder", tmp_path / "MOXI_LAUNCHER_RUNTIME_DIR"),
        "XDG_CONFIG_HOME": ("Moxi's config folder", tmp_path / "XDG_CONFIG_HOME" / "moxi"),
        "XDG_DATA_HOME": ("Moxi's data folder", tmp_path / "XDG_DATA_HOME" / "moxi"),
        "XDG_STATE_HOME": ("Moxi's state folder", tmp_path / "XDG_STATE_HOME" / "moxi"),
        "XDG_CACHE_HOME": ("Moxi's cache folder", tmp_path / "XDG_CACHE_HOME" / "moxi"),
        "XDG_RUNTIME_DIR": ("Moxi's runtime folder", tmp_path / "XDG_RUNTIME_DIR" / "moxi"),
        "CLAUDE_CONFIG_DIR": ("Claude Code's folder", tmp_path / "CLAUDE_CONFIG_DIR"),
        "CODEX_HOME": ("Codex's home", tmp_path / "CODEX_HOME"),
        "OPENCODE_CONFIG_DIR": ("OpenCode's config folder", tmp_path / "OPENCODE_CONFIG_DIR"),
        "PI_CODING_AGENT_DIR": ("Pi's agent folder", tmp_path / "PI_CODING_AGENT_DIR"),
        paths.ANCHOR_HOME_ENV: ("the core's anchor",
                                tmp_path / paths.ANCHOR_HOME_ENV / ".local/share/moxi/moxi"),
    }
    for variable, (name, expected) in rows.items():
        value = tmp_path / ("m" if variable == "MOXI_HOME" else variable)
        env = {"HOME": str(tmp_path / "h"), variable: str(value)}
        places = _guard.places_of(env, account=False)
        found = [place for place in places if place.path == real(expected)]
        assert [(p.name, p.why) for p in found] \
            == [(name, f"{variable} as this run's first process saw it")], variable
    xdg = {"HOME": str(tmp_path / "h"), "XDG_CONFIG_HOME": str(tmp_path / "x")}
    places = _guard.places_of(xdg, account=False)
    assert real(tmp_path / "x" / "opencode") in where(places, "OpenCode's config folder")
    assert where(places, "Muse's config folder") == [real(tmp_path / "x/muse")]
    assert where(places, "the systemd user unit folder") == [real(tmp_path / "x/systemd/user")]


@POSIX
def test_pi_s_agent_dir_is_the_one_pi_reads_its_variable_as(tmp_path):
    home = tmp_path / "h"
    for value, expected in ((f"file://{tmp_path}/a%20b", tmp_path / "a b"),
                            ("~//pa", home / "pa"), ("~/x/../pa", home / "pa")):
        places = _guard.places_of({"HOME": str(home), "PI_CODING_AGENT_DIR": value},
                                  account=False)
        assert where(places, "Pi's agent folder") == [real(expected)], value
    for value in ("file://elsewhere/pa", "~root/pa"):  # Pi refuses one, reads one relative
        places = _guard.places_of({"HOME": str(home), "PI_CODING_AGENT_DIR": value},
                                  account=False)
        assert where(places, "Pi's agent folder") == [], value


@POSIX
def test_a_relative_variable_and_an_unplaced_home_give_no_place(tmp_path, monkeypatch):
    places = _guard.places_of({"HOME": str(tmp_path), "XDG_CONFIG_HOME": "rel",
                               "CODEX_HOME": "codex"}, account=False)
    assert all(os.path.isabs(place.path) for place in places)
    assert real(tmp_path / ".codex") not in [place.path for place in places]
    monkeypatch.setattr(paths, "_account_home", lambda: None)
    assert _guard.places_of({}, account=False) == []
    assert _guard.account_env() is None
    assert _guard.real_places({}, clean=True, account=_guard.account_env()) == []


@POSIX
def test_the_account_s_places_come_from_the_user_database_alone(tmp_path, monkeypatch):
    account = tmp_path / "account"
    monkeypatch.setattr(paths, "_account_home", lambda: str(account))
    env = _guard.account_env()
    assert env["HOME"] == str(account)
    assert set(env) <= {"HOME", "XDG_RUNTIME_DIR"}
    if LINUX and "XDG_RUNTIME_DIR" in env:
        assert env["XDG_RUNTIME_DIR"] == f"/run/user/{os.getuid()}"
    # A test's snapshot: its own variables, MOXI_ANCHOR_HOME among them, move nothing.
    snapshot = {"HOME": str(tmp_path / "other"), paths.ANCHOR_HOME_ENV: str(tmp_path / "a"),
                "MOXI_HOME": str(tmp_path / "m")}
    places = _guard.real_places(snapshot, clean=False, account=env)
    assert where(places, "the core's anchor") == [real(account / ".local/share/moxi/moxi")]
    assert all(not place.path.startswith(real(tmp_path / "other")) for place in places)
    assert all(not place.path.startswith(real(tmp_path / "m")) for place in places)
    assert all(place.why in ("the account's home in the user database",
                             "logind's runtime folder for this account") for place in places)


@POSIX
def test_a_test_s_snapshot_adds_the_handed_set_and_a_clean_one_ignores_it(tmp_path):
    account = {"HOME": str(tmp_path / "account")}
    given = handed({"HOME": str(tmp_path / "standin")})
    snapshot = {"HOME": str(tmp_path / "own"), paths.REAL_PLACES_ENV: given}
    as_test = _guard.real_places(snapshot, clean=False, account=account, handed=given)
    paths_of = {place.path for place in as_test}
    assert real(tmp_path / "standin/.config/moxi") in paths_of
    assert real(tmp_path / "account/.config/moxi") in paths_of
    assert not any(p.startswith(real(tmp_path / "own")) for p in paths_of)
    for value in (None, "", "not json", "{}", '[{"path": "rel", "name": "x", "why": "y"}]',
                  '[{"path": "/x", "name": 1, "why": "y"}]'):
        alone = _guard.real_places(snapshot, clean=False, account=account, handed=value)
        assert alone == _guard.places_of(account, account=True), value
    clean = _guard.real_places(snapshot, clean=True, account=account, handed=given)
    paths_of = {place.path for place in clean}
    assert real(tmp_path / "own/.config/moxi") in paths_of
    assert not any(p.startswith(real(tmp_path / "standin")) for p in paths_of)
    short = os.path.realpath(f"/tmp/moxi-{os.getuid()}")
    assert all(p != short for p in paths_of)


@POSIX
def test_a_place_is_kept_resolved_and_matched_by_whole_components(tmp_path, monkeypatch):
    (tmp_path / "real").mkdir()
    os.symlink(tmp_path / "real", tmp_path / "link")
    places = _guard.places_of({"HOME": str(tmp_path / "link")}, account=False)
    config = real(tmp_path / "real/.config/moxi")
    assert config in [place.path for place in places]
    write = real(tmp_path / "link/.config/moxi/launcher/config.toml")
    assert _guard.place_of(write, places).path == config
    assert _guard.place_of(config + "-other/x", places) is None
    monkeypatch.setattr(_guard_impl, "_CASELESS", False)
    assert _guard.place_of(write.upper(), places) is None
    monkeypatch.setattr(_guard_impl, "_CASELESS", True)
    assert _guard.place_of(write.upper(), places).path == config


@ON_WINDOWS
def test_on_windows_default_places_use_the_shell_dirs(tmp_path, monkeypatch):
    from moxi import _win

    shell = {"profile": tmp_path / "profile", "roaming": tmp_path / "roaming",
             "local": tmp_path / "local"}
    monkeypatch.setattr(_win, "known_folder", lambda name: str(shell[name]))
    places = _guard.places_of({}, account=True)
    roots = {place.path for place in places if place.group == _guard.MOXI}
    assert real(shell["roaming"] / "moxi/config") in roots
    for kind in ("data", "state", "cache", "runtime"):
        assert real(shell["local"] / "moxi" / kind) in roots
    assert where(places, "the core's anchor") == [real(shell["local"] / "moxi/data/moxi")]
    assert where(places, "Claude Code's folder") == [real(shell["profile"] / ".claude")]
    assert where(places, "Codex's home") == [real(shell["profile"] / ".codex")]
    assert where(places, "Pi's agent folder") == [real(shell["profile"] / ".pi/agent")]
    assert all(place.why == "the folder the shell gives this account" for place in places)


@ON_WINDOWS
def test_on_windows_overrides_and_home_fallbacks_place_every_clean_root(tmp_path,
                                                                        monkeypatch):
    from moxi import _win

    monkeypatch.setattr(_win, "known_folder", lambda _name: (_ for _ in ()).throw(OSError()))
    local, roaming = tmp_path / "local", tmp_path / "roaming"
    base = {"WIN_PD_OVERRIDE_LOCAL_APPDATA": str(local),
            "WIN_PD_OVERRIDE_APPDATA": str(roaming)}
    for home_env, home in (({"USERPROFILE": str(tmp_path / "profile")},
                            tmp_path / "profile"),
                           ({"HOMEDRIVE": "C:", "HOMEPATH": "\\stand-in"},
                            Path("C:\\stand-in"))):
        places = _guard.places_of({**base, **home_env}, account=False)
        roots = {place.path for place in places if place.group == _guard.MOXI}
        assert real(roaming / "moxi/config") in roots
        assert real(local / "moxi/data") in roots
        assert where(places, "Claude Code's folder") == [real(home / ".claude")]
        assert where(places, "Codex's home") == [real(home / ".codex")]
        # Pi's home is Node's os.homedir: USERPROFILE, else the profile folder, never
        # HOMEDRIVE and HOMEPATH, so with neither there is no Pi folder to place.
        pi_agent = [] if "HOMEPATH" in home_env else [real(home / ".pi/agent")]
        assert where(places, "Pi's agent folder") == pi_agent
    assert _guard.places_of({}, account=True) == []


@ON_WINDOWS
def test_on_windows_a_test_snapshot_uses_handed_places_not_its_own(tmp_path, monkeypatch):
    from moxi import _win

    shell = {"profile": tmp_path / "account", "roaming": tmp_path / "account-roaming",
             "local": tmp_path / "account-local"}
    monkeypatch.setattr(_win, "known_folder", lambda name: str(shell[name]))
    given_env = stand_in(tmp_path / "given")
    given = handed(given_env)
    own = stand_in(tmp_path / "own")
    places = _guard.real_places(own, clean=False, account=_guard.account_env(), handed=given)
    paths_of = {place.path for place in places}
    assert real(Path(given_env["WIN_PD_OVERRIDE_APPDATA"]) / "moxi/config") in paths_of
    assert real(Path(own["WIN_PD_OVERRIDE_APPDATA"]) / "moxi/config") not in paths_of
    handed_path = next(path for path in paths_of if "given" in path)
    assert _guard.place_of(handed_path.upper(), places) is not None


# --- what a test's child is refused --------------------------------------------------------

REFUSALS = """\
import json, os, shutil, socket, sqlite3, sys, tempfile
from pathlib import Path
from moxi import files, paths
outside = Path(sys.argv[1])
cfg = paths.Layout("launcher").config_dir()
target, db = cfg / "config.toml", cfg / "state.db"
results = {}
def attempt(name, action):
    try:
        action()
    except paths.UnfencedTest as exc:
        results[name] = ["refused", exc.path, str(exc)]
    except Exception as exc:
        results[name] = ["error", repr(exc)]
    else:
        results[name] = ["passed"]
attempt("open w", lambda: open(target, "w"))
attempt("open r+", lambda: open(target, "r+"))
attempt("open append", lambda: open(target, "a"))
attempt("os.open creat", lambda: os.open(cfg / "new", os.O_WRONLY | os.O_CREAT))
attempt("os.open trunc", lambda: os.open(target, os.O_RDONLY | os.O_TRUNC))
attempt("rename in", lambda: os.rename(outside / "f", cfg / "in"))
attempt("rename out", lambda: os.rename(target, outside / "out"))
attempt("replace", lambda: os.replace(outside / "f", target))
attempt("remove", lambda: os.remove(target))
attempt("unlink", lambda: os.unlink(target))
attempt("rmdir", lambda: os.rmdir(cfg / "empty"))
attempt("rmtree", lambda: shutil.rmtree(cfg / "tree"))
attempt("symlink", lambda: os.symlink(target, cfg / "link"))
attempt("link", lambda: os.link(target, cfg / "hard"))
attempt("truncate", lambda: os.truncate(target, 0))
attempt("chmod", lambda: os.chmod(target, 0o600))
attempt("chown", lambda: os.chown(target, os.getuid(), os.getgid()))
attempt("utime", lambda: os.utime(target))
if hasattr(os, "setxattr"):
    attempt("setxattr", lambda: os.setxattr(target, "user.x", b"1"))
    attempt("removexattr", lambda: os.removexattr(target, "user.x"))
attempt("copyfile", lambda: shutil.copyfile(outside / "f", cfg / "copy"))
attempt("copytree", lambda: shutil.copytree(outside / "d", cfg / "ctree"))
attempt("move", lambda: shutil.move(str(outside / "f"), str(cfg / "moved")))
attempt("sqlite", lambda: sqlite3.connect(db))
attempt("mkstemp", lambda: tempfile.mkstemp(dir=cfg))
def bind():
    with socket.socket(socket.AF_UNIX) as sock:
        sock.bind(str(cfg / "s.sock"))
attempt("bind", bind)
attempt("atomic write", lambda: files.atomic_write(target, "new\\n"))
def lock():
    with files.lock(cfg / "held.lock"):
        pass
attempt("lock", lock)
def read_only():
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        assert conn.execute("select v from t").fetchone() == ("kept",)
    finally:
        conn.close()
attempt("ro connect", read_only)
print(json.dumps(results))
"""

#: The refusal rows, each a call that writes a Moxi place.
REFUSED = ("open w", "open r+", "open append", "os.open creat", "os.open trunc", "rename in",
           "rename out", "replace", "remove", "unlink", "rmdir", "rmtree", "symlink", "link",
           "truncate", "chmod", "chown", "utime", "copyfile", "copytree", "move", "sqlite",
           "mkstemp", "bind", "atomic write", "lock")


def seeded(root: Path) -> tuple[dict[str, str], Path]:
    """A stand-in account under `root` with sentinel launcher files, and its config dir."""
    env = stand_in(root)
    cfg = paths.Layout("launcher").config_dir(env)
    (cfg / "tree").mkdir(parents=True)
    (cfg / "empty").mkdir()
    (cfg / "tree" / "f").write_text("tree\n")
    (cfg / "config.toml").write_text("sentinel\n")
    (cfg / "held.lock").write_text("")
    conn = sqlite3.connect(cfg / "state.db")
    conn.execute("create table t (v)")
    conn.execute("insert into t values ('kept')")
    conn.commit()
    conn.close()
    return env, cfg


URI_REFUSAL = """\
import json, sqlite3, sys
from pathlib import Path
from moxi import paths
target = Path(sys.argv[1])
try:
    sqlite3.connect(target.as_uri(), uri=True)
except paths.UnfencedTest as exc:
    found = {"refused": True, "path": exc.path}
else:
    found = {"refused": False}
print(json.dumps(found))
"""


def test_a_sqlite_file_uri_is_refused_at_the_native_decoded_path(root):
    env = stand_in(root)
    cfg = paths.Layout("launcher").config_dir(env)
    cfg.mkdir(parents=True)
    target = cfg / "uri database.sqlite"
    found = child(URI_REFUSAL,
                  built(**env, **UNDER_A_TEST, MOXI_REAL_PLACES=handed(env)), str(target))
    assert found == {"refused": True, "path": os.path.realpath(target)}
    assert not target.exists()


DIR_FD_REFUSAL = """\
import json, os, sys
from pathlib import Path
from moxi import paths
cfg = Path(sys.argv[1])
results = {}
def directory_fd(path):
    if os.name != "nt":
        return os.open(path, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    import ctypes, msvcrt
    from ctypes import wintypes
    create = ctypes.WinDLL("kernel32", use_last_error=True).CreateFileW
    create.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                       wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
    create.restype = wintypes.HANDLE
    handle = create(str(path), 0x80000000, 7, None, 3, 0x02000000, None)
    if handle == wintypes.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    return msvcrt.open_osfhandle(handle, os.O_RDONLY)
fd = directory_fd(cfg)
try:
    for name, action in (
            ("unlink", lambda: os.unlink("removed", dir_fd=fd)),):
        try:
            action()
        except paths.UnfencedTest as exc:
            results[name] = ["refused", exc.path]
        else:
            results[name] = ["passed"]
finally:
    os.close(fd)
print(json.dumps(results))
"""


@pytest.mark.skipif(os.unlink not in os.supports_dir_fd,
                    reason="this platform exposes no directory-relative unlink")
def test_a_dir_fd_relative_unlink_is_refused_at_the_descriptors_path(root):
    env = stand_in(root)
    cfg = paths.Layout("launcher").config_dir(env)
    cfg.mkdir(parents=True)
    (cfg / "removed").write_text("sentinel\n")
    found = child(DIR_FD_REFUSAL,
                  built(**env, **UNDER_A_TEST, MOXI_REAL_PLACES=handed(env)), str(cfg))
    assert found == {"unlink": ["refused", os.path.realpath(cfg / "removed")]}
    assert (cfg / "removed").read_text() == "sentinel\n"


CWD_EDGE = """\
import json, os, sys
from pathlib import Path
from moxi import paths
cfg = Path(sys.argv[1]).resolve()
os.chdir(cfg)
results = {}
def attempt(name, action):
    try:
        action()
    except paths.UnfencedTest as exc:
        results[name] = ["refused", exc.path]
    except Exception as exc:
        results[name] = ["error", repr(exc)]
    else:
        results[name] = ["passed"]
attempt("absolute", lambda: os.close(os.open(os.fspath(cfg / "by-absolute"),
                                              os.O_WRONLY | os.O_CREAT, 0o600)))
attempt("relative", lambda: os.close(os.open("by-relative", os.O_WRONLY | os.O_CREAT,
                                              0o600)))
print(json.dumps(results))
"""


def test_an_absolute_or_cwd_relative_write_into_a_real_place_is_still_refused(root):
    env = stand_in(root)
    cfg = paths.Layout("launcher").config_dir(env)
    cfg.mkdir(parents=True)
    found = child(CWD_EDGE, built(**env, **UNDER_A_TEST, MOXI_REAL_PLACES=handed(env)),
                  str(cfg))
    assert found["absolute"] == ["refused", os.path.realpath(cfg / "by-absolute")]
    assert found["relative"] == ["refused", os.path.realpath(cfg / "by-relative")]
    assert not (cfg / "by-absolute").exists()
    assert not (cfg / "by-relative").exists()


SYMLINK_DOT_DOT = """\
import json, os, sys
from pathlib import Path
from moxi import paths
safe, cfg, outside = map(Path, sys.argv[1:])
results = {}
try:
    os.remove(safe / "link" / ".." / "sentinel")
except paths.UnfencedTest as exc:
    results["into real"] = ["refused", exc.path]
else:
    results["into real"] = ["passed"]
try:
    os.remove(cfg / "link" / ".." / "sentinel")
except paths.UnfencedTest as exc:
    results["out of real"] = ["refused", exc.path]
else:
    results["out of real"] = ["passed"]
print(json.dumps(results))
"""


@POSIX
def test_no_follow_events_resolve_parent_symlinks_before_dot_dot(root, tmp_path):
    env = stand_in(root)
    cfg = paths.Layout("launcher").config_dir(env)
    (cfg / "sub").mkdir(parents=True)
    (cfg / "sentinel").write_text("real\n")
    safe = tmp_path / "safe"
    safe.mkdir()
    os.symlink(cfg / "sub", safe / "link")
    outside = tmp_path / "outside"
    (outside / "sub").mkdir(parents=True)
    (outside / "sentinel").write_text("outside\n")
    os.symlink(outside / "sub", cfg / "link")
    found = child(SYMLINK_DOT_DOT,
                  built(**env, **UNDER_A_TEST, MOXI_REAL_PLACES=handed(env)),
                  str(safe), str(cfg), str(outside))
    assert found["into real"] == ["refused", os.path.realpath(cfg / "sentinel")]
    assert found["out of real"] == ["passed"]
    assert (cfg / "sentinel").read_text() == "real\n"
    assert not (outside / "sentinel").exists()


LATE_SIGNAL = """\
import json, os, sys
from pathlib import Path
from moxi import files, paths
target = Path(sys.argv[1])
os.environ["PYTEST_CURRENT_TEST"] = "late.py::test_write (call)"
try:
    files.atomic_write(target, "changed\\n")
except paths.UnfencedTest as exc:
    found = {"refused": True, "path": exc.path}
else:
    found = {"refused": False}
print(json.dumps(found))
"""


def test_a_run_signal_that_appears_after_the_core_import_has_no_write_window(root):
    env = stand_in(root)
    target = paths.Layout("launcher").config_file(env)
    target.parent.mkdir(parents=True)
    target.write_text("sentinel\n")
    found = child(LATE_SIGNAL, built(**env), str(target))
    assert found["refused"] is True
    assert Path(found["path"]).parent == target.parent.resolve()
    assert target.read_text() == "sentinel\n"


OVERLAP = """\
import json, os, sys
from pathlib import Path
from moxi import paths
target = Path(sys.argv[1])
os.environ["PYTEST_CURRENT_TEST"] = "overlap.py::test_write (call)"
try:
    target.write_text("changed\\n")
except paths.UnfencedTest as exc:
    found = {"refused": True, "place": exc.place}
else:
    found = {"refused": False}
print(json.dumps(found))
"""


@pytest.mark.parametrize("same_path", [False, True])
def test_a_harness_place_never_weakens_an_enclosing_moxi_place(root, same_path):
    moxi_home = root / "moxi"
    claude = moxi_home / "config" if same_path else moxi_home / "config" / "claude"
    env = {**stand_in(root), "MOXI_HOME": str(moxi_home),
           "CLAUDE_CONFIG_DIR": str(claude)}
    target = claude / "sentinel"
    target.parent.mkdir(parents=True)
    target.write_text("sentinel\n")
    found = child(OVERLAP, built(**env), str(target))
    assert found["refused"] is True
    assert target.read_text() == "sentinel\n"


MOXI_WRITES = """\
import json, os, sys
from pathlib import Path
from moxi import files, paths
target = Path(sys.argv[1])
os.environ["PYTEST_CURRENT_TEST"] = "moxi_writes.py::test_write (call)"
try:
    files.atomic_write(target, "changed\\n")
except paths.UnfencedTest as exc:
    found = {"refused": True, "place": exc.place}
else:
    found = {"refused": False}
print(json.dumps(found))
"""


@POSIX
@pytest.mark.parametrize("by_variable", [True, False])
def test_a_write_under_pi_s_agent_dir_is_refused(root, by_variable):
    env = stand_in(root)
    if by_variable:
        agent = root / "pi-agent"
        env["PI_CODING_AGENT_DIR"] = str(agent)
    else:
        agent = root / "acct" / ".pi" / "agent"
    target = agent / "extensions" / "sentinel"
    target.parent.mkdir(parents=True)
    target.write_text("sentinel\n")
    found = child(MOXI_WRITES, built(**env), str(target))
    assert found == {"refused": True, "place": "Pi's agent folder"}
    assert target.read_text() == "sentinel\n"


@POSIX
def test_a_test_s_child_is_refused_every_write_into_a_handed_place(root, tmp_path):
    env, cfg = seeded(root)
    outside = tmp_path / "outside"
    (outside / "d").mkdir(parents=True)
    (outside / "f").write_text("outside\n")
    before = tree(root)
    found = child(REFUSALS, built(**env, **UNDER_A_TEST, MOXI_REAL_PLACES=handed(env)),
                  str(outside))
    assert tree(root) == before
    for name in REFUSED:
        assert found[name][0] == "refused", (name, found[name])
        assert found[name][1].startswith(str(root) + os.sep), (name, found[name])
    for name in ("setxattr", "removexattr"):
        assert found.get(name, ["refused"])[0] == "refused", (name, found[name])
    assert found["ro connect"] == ["passed"]
    message = found["open w"][2]
    for words in (str(cfg / "config.toml"), "launcher's config", "PYTEST_CURRENT_TEST is set",
                  "Nothing was written", "started by a test", "MOXI_HOME under the test's tmp"):
        assert words in message, words
    for words in ("MOXI_TEST_FENCED", "MOXI_REAL_PLACES"):
        assert words not in message
    assert (outside / "f").read_text() == "outside\n"


ALLOWED = """\
import json, os, sys
from pathlib import Path
from moxi import files, paths
own = Path(sys.argv[1])
cfg = paths.Layout("launcher").config_dir()
claude = paths.claude_home()
units = Path(os.environ["HOME"]) / ".config" / "systemd" / "user"
results = {}
def attempt(name, action):
    try:
        action()
    except paths.UnfencedTest as exc:
        results[name] = ["refused", exc.path]
    else:
        results[name] = ["passed"]
attempt("read", lambda: (cfg / "config.toml").read_text())
attempt("stat", lambda: (os.stat(cfg / "config.toml"), os.listdir(cfg)))
attempt("resolve", lambda: (paths.anchor_dir(), paths.terminal_record(), paths.core_lock(),
                            paths.Layout("comms").runtime_dir()))
attempt("mkdir", lambda: os.makedirs(cfg / "made" / "deep", exist_ok=True))
attempt("private dir", lambda: files.private_dir(paths.Layout("comms").state_dir()))
placed = paths.Layout("launcher").config_file({"MOXI_HOME": str(own)})
attempt("placed", lambda: files.atomic_write(placed, "x\\n"))
def test_code_writes_claude():
    with open(claude / "by-test.json", "w") as fh:
        fh.write("{}")
attempt("test code claude", test_code_writes_claude)
attempt("moxi claude", lambda: files.atomic_write(claude / "by-moxi.json", "{}"))
attempt("moxi unit", lambda: files.atomic_write(units / "moxi-x.service", "[Unit]\\n"))
attempt("moxi place", lambda: files.atomic_write(cfg / "config.toml", "x\\n"))
results["made"] = (cfg / "made" / "deep").is_dir()
print(json.dumps(results))
"""


@POSIX
def test_a_test_s_child_reads_resolves_makes_dirs_and_writes_its_own_places(root, tmp_path):
    env, cfg = seeded(root)
    (Path(env["HOME"]) / ".claude").mkdir()
    (Path(env["HOME"]) / ".config/systemd/user").mkdir(parents=True)
    under = built(**env, **UNDER_A_TEST, MOXI_REAL_PLACES=handed(env))
    found = child(ALLOWED, under, str(tmp_path / "own"))
    for name in ("read", "stat", "resolve", "mkdir", "private dir", "placed",
                 "test code claude"):
        assert found[name] == ["passed"], (name, found[name])
    assert found["made"] is True
    for name in ("moxi claude", "moxi unit", "moxi place"):
        assert found[name][0] == "refused", (name, found[name])
    assert (tmp_path / "own" / "config" / "launcher" / "config.toml").read_text() == "x\n"
    assert (cfg / "config.toml").read_text() == "sentinel\n"
    lifted = child(ALLOWED, {**under, testing.REAL_SUPERVISOR_ENV: "1"}, str(tmp_path / "o2"))
    assert lifted["moxi unit"] == ["passed"]
    assert lifted["moxi place"][0] == "refused"
    assert lifted["moxi claude"][0] == "refused"


GATEWAY = """\
import json, os
from moxi import files, paths
files.atomic_write(paths.Layout("launcher").config_file(), "x\\n")
files.atomic_write(paths.terminal_record(), "{}\\n")
device = paths.device_id()
print(json.dumps({"device": len(device)}))
"""


PATCHED_ACCOUNT = """\
import json, os, sys
folder = sys.argv[1]
from moxi import paths
if os.name == "nt":
    from moxi import _win
    real = _win.known_folder
    _win.known_folder = lambda name: folder if name == "local" else real(name)
else:
    paths._account_home = lambda: folder
from moxi.terminal import _record
_record.write(None)
record_path = paths.terminal_record()
print(json.dumps({"path": str(record_path), "exists": record_path.exists()}))
"""


def test_a_patch_after_import_does_not_move_the_real_anchor(tmp_path):
    account_dir = tmp_path / "acct"
    account_dir.mkdir()
    found = child(PATCHED_ACCOUNT, built(**UNDER_A_TEST), str(account_dir))
    assert found["exists"]
    assert Path(found["path"]).is_relative_to(account_dir)


@POSIX
def test_a_shell_built_from_nothing_writes_under_its_own_home(tmp_path):
    # The ui gateway shell's shape: PYTEST_CURRENT_TEST on purpose, its own home, the XDG
    # homes and MOXI_ANCHOR_HOME under it, and no handed set.
    home = tmp_path / "shell"
    env = built(**UNDER_A_TEST, HOME=str(home), MOXI_ANCHOR_HOME=str(home),
                XDG_CONFIG_HOME=str(home / "c"), XDG_STATE_HOME=str(home / "s"),
                XDG_DATA_HOME=str(home / "d"), XDG_CACHE_HOME=str(home / "k"))
    assert child(GATEWAY, env) == {"device": 32}
    assert (home / "c/moxi/launcher/config.toml").read_text() == "x\n"


INNER_CHILD_TEST = """\
import os, subprocess, sys
{imports}

def test_starts_a_child_with_its_own_home(tmp_path):
    code = ("from moxi import files, paths; "
            "files.atomic_write(paths.Layout('launcher').config_file(), 'x')")
    done = subprocess.run([sys.executable, "-c", code],
                          env={{**os.environ, "HOME": str(tmp_path)}},
                          capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    assert (tmp_path / ".config/moxi/launcher/config.toml").read_text() == "x"
    assert {imported} == ("moxi" in sys.modules)
"""

#: How a row runs pytest in a child, without the kit or ui's plugin.
INNER_PYTEST = (sys.executable, "-m", "pytest", "-q", "-p", "no:moxi_dev.testing",
                "-p", "no:moxi_ui", "-p", "no:cacheprovider", "-p", "no:xdist")


def inner_run(where: Path, env: dict[str, str], *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([*INNER_PYTEST, *args, str(where)], cwd=where, env=env,
                          capture_output=True, text=True, timeout=300, check=False)


@POSIX
@pytest.mark.parametrize("imported", [True, False])
def test_a_child_a_test_starts_with_a_tmp_home_writes_there(root, tmp_path, imported):
    env, _ = seeded(root)
    where = tmp_path / "run"
    where.mkdir()
    (where / "test_child.py").write_text(INNER_CHILD_TEST.format(
        imports="import moxi.paths" if imported else "", imported=imported))
    before = tree(root)
    done = inner_run(where, built(**env))
    assert done.returncode == 0, done.stdout + done.stderr
    assert tree(root) == before


INNER_CLEAN_TEST = """\
import json, os, subprocess, sys
from moxi import paths

def test_writes_the_launcher_config():
    found = {"handed": subprocess.run(
        [sys.executable, "-c", "import os; print(os.environ.get(%r, ''))"
         % paths.REAL_PLACES_ENV], capture_output=True, text=True).stdout.strip()}
    try:
        paths.Layout("launcher").config_file().write_text("x")
    except paths.UnfencedTest as exc:
        found["refused"] = [exc.path, str(exc)]
    with open(os.environ["ROW_RESULT"], "w") as fh:
        json.dump(found, fh)
"""


@POSIX
def test_a_clean_run_refuses_its_own_real_places_and_hands_them_down(root, tmp_path):
    env, cfg = seeded(root)
    where = tmp_path / "run"
    where.mkdir()
    (where / "test_clean.py").write_text(INNER_CLEAN_TEST)
    result = tmp_path / "result.json"
    before = tree(root)
    done = inner_run(where, built(**env, ROW_RESULT=str(result)))
    assert done.returncode == 0, done.stdout + done.stderr
    found = json.loads(result.read_text())
    assert tree(root) == before
    path, message = found["refused"]
    assert path == str(cfg / "config.toml")
    assert "Run the tests with moxi-dev installed" in message
    assert "HOME as this run's first process saw it" in message
    handed_down = {place["path"] for place in json.loads(found["handed"])}
    assert str(root / "acct" / ".config" / "moxi") in handed_down


INNER_CONFTEST = """\
import os
os.environ["MOXI_HOME"] = os.environ["ROW_MOXI_HOME"]
import moxi.paths
"""


@POSIX
def test_a_conftest_that_places_moxi_before_its_first_import_is_refused_there(root, tmp_path):
    env, _ = seeded(root)
    where = tmp_path / "run"
    where.mkdir()
    (where / "conftest.py").write_text(INNER_CONFTEST)
    (where / "test_clean.py").write_text(INNER_CLEAN_TEST)
    result, placed = tmp_path / "result.json", root / "placed"
    done = inner_run(where, built(**env, ROW_RESULT=str(result), ROW_MOXI_HOME=str(placed)))
    assert done.returncode == 0, done.stdout + done.stderr
    path, message = json.loads(result.read_text())["refused"]
    assert path == str(placed / "config" / "launcher" / "config.toml")
    assert "MOXI_HOME as this run's first process saw it" in message
    assert "set MOXI_HOME for the tests before Moxi was first imported" in message
    assert "set it in a fixture instead" in message
    assert not (placed / "config" / "launcher" / "config.toml").exists()


# --- the run's own checkout -----------------------------------------------------------------

def test_a_checkout_is_the_nearest_parent_with_a_git_entry(tmp_path):
    outer, inner = tmp_path / "outer", tmp_path / "outer" / "a" / "inner"
    (outer / ".git").mkdir(parents=True)
    (inner / "pkg").mkdir(parents=True)
    (inner / ".git").write_text("gitdir: elsewhere\n")
    assert _guard.checkout_of(str(inner / "pkg")) == real(inner)
    assert _guard.checkout_of(str(outer / "a")) == real(outer)
    assert _guard.checkout_of(str(tmp_path)) is None
    assert _guard.checkout_of("relative") is None
    assert _guard.checkout_of(None) is None


def test_the_run_s_prefix_is_its_own_only_inside_the_checkout(tmp_path):
    checkout = tmp_path / "tree"
    (checkout / ".git").mkdir(parents=True)
    (checkout / ".venv").mkdir()
    own = _guard.own_places(str(checkout), str(checkout / ".venv"))
    assert [(place.path, place.group) for place in own] == [
        (real(checkout), _guard.OWN), (real(checkout / ".venv"), _guard.OWN)]
    outside = _guard.own_places(str(checkout), str(tmp_path / "elsewhere"))
    assert [place.path for place in outside] == [real(checkout)]
    assert _guard.own_places(str(tmp_path), str(checkout / ".venv")) == []


def test_a_real_place_holding_the_checkout_guards_only_what_is_outside_it(tmp_path):
    cache = real(tmp_path / "cache")
    checkout = os.path.join(cache, "rounds", "trees", "abc")
    inner = os.path.join(checkout, "held")
    places = [_guard.Place(cache, "Moxi's cache folder", "test"),
              _guard.Place(inner, "Moxi's state folder", "test"),
              _guard.Place(checkout, "the run's checkout", "test", _guard.OWN)]
    assert _guard.guarding(os.path.join(checkout, "x.pyc"), places) == ()
    assert [p.path for p in _guard.guarding(os.path.join(cache, "rounds", "scratch"),
                                            places)] == [cache]
    assert [p.path for p in _guard.guarding(os.path.join(inner, "f"), places)] == [inner]
    # A real place at the checkout's own path still guards it.
    same = [_guard.Place(checkout, "Moxi's cache folder", "test"),
            _guard.Place(checkout, "the run's checkout", "test", _guard.OWN)]
    assert [p.path for p in _guard.guarding(os.path.join(checkout, "f"), same)] \
        == [checkout]


def test_own_places_are_handed_down_and_read_back(tmp_path):
    checkout = tmp_path / "tree"
    (checkout / ".git").mkdir(parents=True)
    value = json.dumps([place.as_dict() for place in _guard.own_places(str(checkout), None)])
    places = _guard.read_handed(value)
    assert places is not None
    assert [(place.path, place.group) for place in places] == [(real(checkout), _guard.OWN)]


INNER_OWN_CONFTEST = """\
import moxi.paths
"""

INNER_OWN_TEST = """\
import json, os, sys
from pathlib import Path
from moxi import paths

def test_writes_its_own_checkout_and_env_and_not_a_sibling():
    checkout, sibling = Path(os.environ["ROW_CHECKOUT"]), Path(os.environ["ROW_SIBLING"])
    found = {"prefix": sys.prefix}
    (checkout / "build").mkdir(exist_ok=True)
    (checkout / "build" / "out.txt").write_text("tree\\n")
    Path(sys.prefix, "written-by-test").write_text("env\\n")
    try:
        (sibling / "x").write_text("sibling\\n")
    except paths.UnfencedTest as exc:
        found["refused"] = [exc.path, str(exc)]
    with open(os.environ["ROW_RESULT"], "w") as fh:
        json.dump(found, fh)
"""


def _env_in(checkout: Path) -> Path:
    """A virtual environment inside `checkout` whose Python sees this run's packages:
    its site-packages adds this environment's."""
    import sysconfig

    venv = checkout / ".moxi-dev" / "env"
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(venv)],
                   check=True, capture_output=True, timeout=120)
    site_dir = Path(sysconfig.get_path("purelib", vars={"base": str(venv),
                                                         "platbase": str(venv)}))
    (site_dir / "outer.pth").write_text(
        f"import site; site.addsitedir({sysconfig.get_path('purelib')!r})\n")
    return venv / ("Scripts" if WINDOWS else "bin") / ("python.exe" if WINDOWS else "python")


@POSIX
def test_a_run_from_a_checkout_under_a_module_s_cache_writes_its_own_tree_and_env(
        root, tmp_path):
    moxi_home = tmp_path / "moxi-home"
    cache = paths.Layout("rounds").cache_dir({"MOXI_HOME": str(moxi_home)})
    checkout = cache / "lanes" / "trees" / "abc"
    sibling = cache / "scratch" / "def"
    (checkout / ".git").mkdir(parents=True)
    sibling.mkdir(parents=True)
    package = checkout / "packages" / "pkg"
    package.mkdir(parents=True)
    (package / "conftest.py").write_text(INNER_OWN_CONFTEST)
    (package / "test_own.py").write_text(INNER_OWN_TEST)
    python = _env_in(checkout)
    result = tmp_path / "result.json"
    env = built(**stand_in(root), MOXI_HOME=str(moxi_home), ROW_RESULT=str(result),
                ROW_CHECKOUT=str(checkout), ROW_SIBLING=str(sibling))
    done = subprocess.run(["env", "-u", "PYTHONDONTWRITEBYTECODE", str(python), "-m",
                           "pytest", "-q", "-p", "no:moxi_dev.testing", "-p",
                           "no:moxi_ui", "-p", "no:xdist", str(package)],
                          cwd=package, env=env, capture_output=True, text=True,
                          timeout=300, check=False)
    assert done.returncode == 0, done.stdout + done.stderr
    found = json.loads(result.read_text())
    assert _guard.checkout_of(found["prefix"]) == real(checkout)
    # pytest's own writes: the test module's rewritten bytecode and the run's cache.
    assert any(name.startswith("test_own.") for name in os.listdir(package / "__pycache__"))
    assert (package / ".pytest_cache").is_dir()
    assert (checkout / "build" / "out.txt").read_text() == "tree\n"
    assert Path(found["prefix"], "written-by-test").read_text() == "env\n"
    path, message = found["refused"]
    assert path == str(sibling / "x")
    assert f"rounds's cache ({real(moxi_home / 'cache')})" in message
    assert os.listdir(sibling) == []


# --- the guard's own edges ------------------------------------------------------------------

REENTRY = """\
import json, sys, threading
import _pytest.main
from moxi import _guard, paths
target = paths.Layout("launcher").config_file()
refusals = []
def write():
    try:
        target.write_text("x")
    except paths.UnfencedTest as exc:
        refusals.append(str(exc).splitlines()[1])
def wrap_session():
    worker = threading.Thread(target=write)
    worker.start()
    worker.join()
_pytest.main.wrap_session = wrap_session
wrap_session()
write()
print(json.dumps({"refusals": refusals, "clean": _guard.STATE.clean,
                  "text": target.read_text()}))
"""


@POSIX
def test_a_write_judged_by_reading_another_thread_s_frames_is_refused_once(root):
    env, _ = seeded(root)
    found = child(REENTRY, built(**env))
    assert found == {"refusals": ["The run: pytest's session is running."], "clean": True,
                     "text": "x"}


FENCES = """\
import json
from moxi import paths
target = paths.Layout("launcher").config_dir() / "fenced"
results = {}
for name, fence in (("raises", lambda: 1 / 0), ("none", lambda: None), ("one", lambda: 1),
                    ("true", lambda: True)):
    paths.register_fence(fence)
    try:
        target.write_text(name)
        results[name] = "passed"
    except paths.UnfencedTest:
        results[name] = "refused"
print(json.dumps(results))
"""


@POSIX
def test_a_registered_fence_that_raises_or_answers_other_than_true_is_no_fence(root):
    env, cfg = seeded(root)
    found = child(FENCES, built(**env, **UNDER_A_TEST, MOXI_REAL_PLACES=handed(env)))
    assert found == {"raises": "refused", "none": "refused", "one": "refused",
                     "true": "passed"}
    assert (cfg / "fenced").read_text() == "true"


# --- the short socket folder ----------------------------------------------------------------

SHORT_SERVES = """\
import asyncio, json, os, socket, sys
from moxi import ipc, paths
address = ipc.address("comms", "x")
def stale():
    with socket.socket(socket.AF_UNIX) as sock:
        sock.bind(address)                   # a socket file no server holds
async def echo(conn, method, params):
    return params
async def serve():
    async with await ipc.serve(address, echo):
        pass
stale()
asyncio.run(serve())                         # removes the stale socket, then binds
asyncio.run(serve())
stale()                                      # left as the next row's sentinel
print(json.dumps({"address": address, "is_socket": os.path.exists(address)}))
"""

SHORT_REFUSED = """\
import json, os, socket
from moxi import ipc, paths
address = ipc.address("comms", "x")
results = {"address": address}
def attempt(name, action):
    try:
        action()
        results[name] = "passed"
    except paths.UnfencedTest:
        results[name] = "refused"
attempt("remove", lambda: os.remove(address))
def bind():
    with socket.socket(socket.AF_UNIX) as sock:
        sock.bind(address)
attempt("bind", bind)
stray = os.path.join(os.path.dirname(address), "unresolved-" + str(os.getpid()) + ".sock")
def unresolved():
    with socket.socket(socket.AF_UNIX) as sock:
        sock.bind(stray)
    os.remove(stray)
attempt("unresolved", unresolved)
results["left"] = os.path.exists(address)
print(json.dumps(results))
"""

CLEAN_UP = """\
import json, os, sys
for path in sys.argv[1:]:
    if os.path.lexists(path):
        os.remove(path)
print(json.dumps({}))
"""


@POSIX
def test_a_socket_in_the_short_dir_is_judged_at_the_long_path_it_stands_for(root):
    env = stand_in(root)
    deep = root / ("r" * 40) / ("u" * 40) / ("n" * 40)
    deep.mkdir(parents=True)
    runtime = {"XDG_RUNTIME_DIR": str(deep)}
    long = deep / "moxi" / "comms" / "x.sock"
    assert len(os.fsencode(long)) >= paths.SOCKET_MAX
    address = ""
    try:
        served = child(SHORT_SERVES, built(**env, **runtime, **UNDER_A_TEST,
                                           MOXI_REAL_PLACES=handed(env)))
        address = served["address"]
        assert os.path.dirname(address) == os.path.join("/tmp", f"moxi-{os.getuid()}")
        assert served["is_socket"]
        real_runtime = handed({**env, **runtime})
        assert str(deep / "moxi") in {p["path"] for p in json.loads(real_runtime)}
        refused = child(SHORT_REFUSED, built(**env, **runtime, **UNDER_A_TEST,
                                             MOXI_REAL_PLACES=real_runtime))
        assert refused == {"address": address, "remove": "refused", "bind": "refused",
                           "unresolved": "passed", "left": True}
    finally:
        if address:
            child(CLEAN_UP, built(), address)
    assert not os.path.lexists(address)


def test_the_short_dir_is_never_a_place():
    if WINDOWS:
        return
    short = os.path.realpath(f"/tmp/moxi-{os.getuid()}")
    assert _guard._long_path(short) is None
    assert _guard._long_path(os.path.join(short, f"{uuid.uuid4().hex}.sock")) is None
    assert all(place.path != short for place in _guard.STATE.places)


def test_a_socket_in_a_tmp_runtime_names_no_real_place(tmp_path):
    if WINDOWS or not hasattr(socket, "AF_UNIX"):
        return
    assert _guard.place_of(str(tmp_path / "x.sock"), _guard.STATE.places) is None


# --- publication at the fence's arm -----------------------------------------------------

ARM_CHILD = """\
import json, os, sys
import moxi
handed = bool(os.environ.get("MOXI_REAL_PLACES"))
try:
    with open(sys.argv[1], "w") as fh:
        fh.write("changed")
except Exception as exc:  # noqa: BLE001 -- the child reports the refusal's type
    print(json.dumps({"child": type(exc).__name__, "handed": handed}))
else:
    print(json.dumps({"child": "allowed", "handed": handed}))
"""

ARM_PARENT = """\
import json, os, subprocess, sys
import moxi
from moxi import paths
published = paths.publish_real_places()
assert published and json.loads(published)
mode, target = sys.argv[1:]
os.environ["MOXI_HOME"] = os.environ["HOME"] + "-changed"
os.environ["PYTEST_CURRENT_TEST"] = "arm (call)"
found = {"published": bool(os.environ.get("MOXI_REAL_PLACES"))}
if mode == "direct":
    try:
        with open(target, "w") as fh:
            fh.write("changed")
    except Exception as exc:  # noqa: BLE001 -- reports the refusal's type
        found["child"] = type(exc).__name__
    else:
        found["child"] = "allowed"
elif mode == "spawn":
    pid = os.posix_spawn(sys.executable,
                         [sys.executable, "-c", CHILD, target], dict(os.environ))
    os.waitpid(pid, 0)
elif mode == "execve":
    os.execve(sys.executable, [sys.executable, "-c", CHILD, target], dict(os.environ))
else:
    env = None if mode == "inherited" else dict(os.environ)
    if mode == "copied-unmarked" and env is not None:
        env.pop("MOXI_STARTED_BY", None)
    done = subprocess.run([sys.executable, "-c", CHILD, target], env=env,
                          capture_output=True, text=True)
    found.update(json.loads(done.stdout.strip().splitlines()[-1]))
print(json.dumps(found))
""".replace("CHILD", repr(ARM_CHILD))


@POSIX
@pytest.mark.parametrize("mode", ["direct", "inherited", "copied-marked",
                                  "copied-unmarked", "spawn"])
def test_publication_at_arm_time_reaches_every_child_route(root, mode):
    env, cfg = seeded(root)
    target = cfg / "config.toml"
    code = "CHILD = " + repr(ARM_CHILD) + "\n" + ARM_PARENT
    done = subprocess.run([sys.executable, "-c", code, mode, str(target)],
                          env=built(**env), capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr
    rows = [json.loads(line) for line in done.stdout.strip().splitlines()]
    found = rows[-1]
    assert found["published"] is True
    if mode == "spawn":
        assert {"child": "UnfencedTest", "handed": True} in rows
    elif mode != "direct":
        assert found == {"published": True, "child": "UnfencedTest", "handed": True}
    else:
        assert found["child"] == "UnfencedTest"
    assert target.read_text() == "sentinel\n"


@POSIX
def test_publication_at_arm_time_reaches_an_exec_child(root):
    env, cfg = seeded(root)
    target = cfg / "config.toml"
    code = "CHILD = " + repr(ARM_CHILD) + "\n" + ARM_PARENT
    done = subprocess.run([sys.executable, "-c", code, "execve", str(target)],
                          env=built(**env), capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout.strip().splitlines()[-1]) == {
        "child": "UnfencedTest", "handed": True}
    assert target.read_text() == "sentinel\n"


def test_a_test_chosen_snapshot_never_publishes_its_own_places(tmp_path, monkeypatch):
    monkeypatch.delenv(paths.REAL_PLACES_ENV, raising=False)
    handed_value = handed(stand_in(tmp_path / "handed"))
    snapshot = {**stand_in(tmp_path / "own"), "PYTEST_CURRENT_TEST": "x (call)",
                paths.REAL_PLACES_ENV: handed_value}
    assert _guard_impl.publish_real_places(snapshot, frame_at_start=False) \
        == handed_value
    assert paths.REAL_PLACES_ENV not in os.environ
    alone = {**stand_in(tmp_path / "own"), "PYTEST_CURRENT_TEST": "x (call)"}
    assert _guard_impl.publish_real_places(alone, frame_at_start=False) is None
    assert paths.REAL_PLACES_ENV not in os.environ


def test_publication_from_a_clean_snapshot_uses_the_original_after_changes(
        tmp_path, monkeypatch):
    monkeypatch.delenv(paths.REAL_PLACES_ENV, raising=False)
    snapshot = stand_in(tmp_path / "arm-original")
    value = _guard_impl.publish_real_places(snapshot, frame_at_start=False)
    assert value is not None and os.environ[paths.REAL_PLACES_ENV] == value
    original = (tmp_path / "arm-original").resolve()
    assert any(Path(item["path"]).is_relative_to(original) for item in json.loads(value))
    # A second arm finds the published set and does not republish it.
    monkeypatch.setenv("MOXI_HOME", "/changed-home")
    assert _guard_impl.publish_real_places(snapshot, frame_at_start=False) == value
    assert os.environ[paths.REAL_PLACES_ENV] == value


@POSIX
def test_publication_keeps_the_first_set_when_a_link_moves(tmp_path, monkeypatch):
    stale = handed(stand_in(tmp_path / "stale"))
    monkeypatch.setenv(paths.REAL_PLACES_ENV, stale)
    for part in ("old", "new"):
        (tmp_path / part / "config").mkdir(parents=True)
    alias = tmp_path / "alias"
    os.symlink(tmp_path / "old", alias, target_is_directory=True)
    snapshot = {**stand_in(tmp_path / "base"), "MOXI_HOME": str(alias)}
    first = _guard_impl.publish_real_places(snapshot, frame_at_start=False)
    assert first is not None and first != stale
    assert os.environ[paths.REAL_PLACES_ENV] == first
    assert real(tmp_path / "old" / "config") in [item["path"] for item in json.loads(first)]
    alias.unlink()
    os.symlink(tmp_path / "new", alias, target_is_directory=True)
    assert _guard_impl.publish_real_places(snapshot, frame_at_start=False) == first
    assert os.environ[paths.REAL_PLACES_ENV] == first


REARM_PARENT = """\
import json, os, subprocess, sys
import moxi
from moxi import paths
from moxi import _guard_impl
root = sys.argv[1]
first = paths.publish_real_places()
parent_places = [place.path for place in _guard_impl.STATE.places]
alias = os.path.join(root, "alias")
os.unlink(alias)
os.symlink(os.path.join(root, "new"), alias)
second = paths.publish_real_places()
os.environ["PYTEST_CURRENT_TEST"] = "rearm (call)"
env = dict(os.environ)
env.pop("MOXI_STARTED_BY", None)
target = os.path.join(root, "old", "config", "sentinel")
done = subprocess.run([sys.executable, "-c", CHILD, target], env=env,
                      capture_output=True, text=True)
child_row = json.loads(done.stdout.strip().splitlines()[-1])
print(json.dumps({"same": first == second,
                  "parent_has_old": os.path.join(root, "old", "config") in parent_places,
                  "published_has_old": os.path.join(root, "old", "config") in
                  [item["path"] for item in json.loads(second)],
                  "child": child_row}))
"""


@POSIX
def test_a_second_arm_keeps_the_first_set_and_a_child_still_refuses(root):
    for part in ("old", "new"):
        (root / part / "config").mkdir(parents=True)
    target = root / "old" / "config" / "sentinel"
    target.write_text("sentinel\n")
    (root / "new" / "config" / "sentinel").write_text("sentinel\n")
    os.symlink(root / "old", root / "alias", target_is_directory=True)
    env = {**stand_in(root), "MOXI_HOME": str(root / "alias")}
    code = "CHILD = " + repr(ARM_CHILD) + "\n" + REARM_PARENT
    done = subprocess.run([sys.executable, "-c", code, str(root)],
                          env=built(**env), capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr
    found = json.loads(done.stdout.strip().splitlines()[-1])
    assert found == {"same": True, "parent_has_old": True, "published_has_old": True,
                     "child": {"child": "UnfencedTest", "handed": True}}
    assert target.read_text() == "sentinel\n"
