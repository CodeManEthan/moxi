"""The kit's fence: the environment it leaves, the writes and connects it refuses."""

from __future__ import annotations

import dataclasses
import ntpath
import os
import re
import shutil
import socket
import socketserver
import sqlite3
import subprocess
import sys
import tempfile
import threading
import uuid
import warnings
from importlib import metadata
from importlib.util import find_spec
from pathlib import Path, PurePosixPath, PureWindowsPath
from unittest import mock

import pytest

from moxi import paths, writes

from moxi_dev import temp, testing
from moxi_dev.testing import FenceError

#: The tests that need a POSIX name: the password database, Unix sockets or /tmp.
POSIX = pytest.mark.skipif(sys.platform == "win32",
                           reason="the password database, Unix sockets and /tmp are POSIX")
COPIED_NO_CONFTEST = Path(__file__).parent / "fixtures" / "copied-no-conftest"
#: The tests that need launcher and memory, which moxi-dev's dev group installs: a
#: release test, which installs no workspace member of that group, skips them.
DEV_MEMBERS = pytest.mark.skipif(
    find_spec("moxi_launcher") is None or find_spec("moxi_memory") is None,
    reason="needs moxi-launcher and moxi-memory, which only the dev group installs")
#: The tests that import every pytest plugin in the workspace, moxi-ui's among them. A
#: release install of moxi-dev's requirements leaves the dev group out, so these skip.
UI_PLUGIN = pytest.mark.skipif(
    find_spec("moxi_ui") is None,
    reason="needs moxi-ui, which a release install of the requirements leaves out")


def real_home() -> Path:
    """The user's real home, read from the password database: the fence moves only
    $HOME. POSIX only."""
    import pwd

    return Path(pwd.getpwuid(os.getuid()).pw_dir)


def refused(action) -> str:
    """Run `action`, which the fence must refuse; take the refusal off the record, so
    this test can go on to pass, and return its message."""
    start = len(testing._GUARD.breaches)
    with pytest.raises(FenceError) as caught:
        action()
    assert len(testing._GUARD.breaches) == start + 1
    del testing._GUARD.breaches[start:]
    return str(caught.value)


def stray() -> Path:
    """A name in the real home that nothing else uses."""
    return real_home() / f".moxi-dev-fence-probe-{uuid.uuid4().hex}"


# --- the environment -------------------------------------------------------------------

def test_the_env_is_what_the_fence_says(fence, tmp_path):
    current = {k: v for k, v in os.environ.items() if k != "PYTEST_CURRENT_TEST"}
    assert current == {k: v for k, v in fence.env.items() if k != "PYTEST_CURRENT_TEST"}
    modules = testing._modules()
    assert modules, "the workspace installs Moxi modules; none found"
    expected = set(testing.HARNESS_HOMES) | {"XDG_RUNTIME_DIR", "TMPDIR",
                                              testing.ANCHOR_HOME_ENV,
                                              testing.FENCED_ENV,
                                              testing.KEYRING_BACKEND_ENV} | {
        f"MOXI_{m.upper()}_HOME" for m in modules} | {*testing.CHILD_ENV,
                                                      testing.BROWSERS_ENV}
    kept = set(testing.KEPT_ENV)
    if testing.WINDOWS:
        expected |= set(testing.WINDOWS_HOMES) | {"HOMEDRIVE", "HOMEPATH", "TEMP", "TMP"}
        kept |= set(testing.WINDOWS_KEPT_ENV)
    for key in os.environ:
        assert (key in expected or key in kept or key.startswith("LC_")), key
    assert expected <= set(os.environ)
    assert "PATH" in os.environ
    assert os.environ["HOME"] == str(tmp_path / "home") == str(fence.home)
    assert fence.home.is_dir()
    for key, rel in testing.HARNESS_HOMES.items():
        assert Path(os.environ[key]) == fence.home / rel
        assert Path(os.environ[key]).is_relative_to(tmp_path)
    assert os.environ["XDG_RUNTIME_DIR"] == str(fence.runtime)
    assert os.environ["TMPDIR"] == str(fence.short) == tempfile.gettempdir()
    assert os.environ[testing.KEYRING_BACKEND_ENV] == testing.NULL_KEYRING
    # The run's child keys and browsers folder, carried as the run set them.
    assert {key: os.environ[key] for key in testing._RUN.carried} == testing._RUN.carried
    assert os.environ[testing.UV_PYTHON_ENV] == sys.executable
    assert os.environ[testing.NO_BYTE_CODE_ENV] == "1"
    # The test's short directory is in the run's.
    assert fence.short.parent == Path(testing._RUN.short)
    # The mark a run started from this test reads as nested in it.
    assert os.environ[testing.FENCED_ENV] == str(fence.short)
    assert fence.runtime.is_dir()
    if not testing.WINDOWS:         # Windows keeps no POSIX mode: the profile's ACL does
        assert (fence.runtime.stat().st_mode & 0o777) == 0o700
    for module in modules:
        home = Path(os.environ[f"MOXI_{module.upper()}_HOME"])
        assert home == fence.module_home(module)
        assert home.parent == (Path(os.environ["LOCALAPPDATA"]) / "moxi" if testing.WINDOWS
                               else fence.short)
    # The account's folder, which places the core's anchor, is the test's own.
    anchor = Path(os.environ[testing.ANCHOR_HOME_ENV])
    assert anchor == fence.anchor_home
    assert anchor == (Path(os.environ["LOCALAPPDATA"]) if testing.WINDOWS else fence.home)
    # Short enough that a socket a few directories under it fits in sun_path, where
    # Python has Unix sockets (not on Windows).
    if hasattr(socket, "AF_UNIX"):
        assert len(str(fence.runtime)) < 40


_KEYRING_READ = ("import keyring, keyring.backends.null; "
                 "print(isinstance(keyring.get_keyring(), keyring.backends.null.Keyring))")


def test_no_keychain_is_reached_in_a_child_of_the_test():
    pytest.importorskip("keyring")
    out = subprocess.run([sys.executable, "-c", _KEYRING_READ], capture_output=True,
                         text=True, check=True, timeout=60).stdout
    assert out.strip() == "True"


KEYRING_LEFT = """\
import keyring.core

def test_a_left_backend():
    keyring.core._keyring_backend = object()

def test_the_next_reads_the_variable_again():
    assert keyring.core._keyring_backend is None
"""


def test_a_backend_a_test_left_is_cleared_for_the_next(pytester):
    """keyring keeps the backend it first chose for the process; the next test's fence
    clears it, so the null backend the variable names is read again."""
    pytest.importorskip("keyring")
    pytester.makepyfile(test_left=KEYRING_LEFT)
    result = pytester.runpytest_subprocess("-p", "no:cacheprovider", "-p", "no:randomly")
    result.assert_outcomes(passed=2)



def _declare(site: Path, distribution: str, entries: list[str], *,
             metadata_lines: tuple[str, ...] | None = None) -> None:
    """Install, as metadata only, `distribution` declaring `entries` as Moxi modules."""
    info = site / f"{distribution}-1.0.dist-info"
    info.mkdir(parents=True)
    if metadata_lines is None:
        metadata_lines = ("Metadata-Version: 2.1", f"Name: {distribution}", "Version: 1.0")
    (info / "METADATA").write_text("\n".join(metadata_lines) + "\n", encoding="utf-8")
    (info / "entry_points.txt").write_text(
        "[moxi.modules]\n" + "".join(f"{name} = {name.lower()}_mod\n" for name in entries),
        encoding="utf-8")


def _hand_read() -> list[str]:
    """The installed modules as the fence once read them: the raw group, by its names."""
    found = {ep.name for ep in metadata.entry_points(group="moxi.modules")}
    return sorted(name for name in found if re.fullmatch(r"[a-z0-9]+", name))


def test_the_fence_finds_modules_as_their_entry_points_declare(fence, tmp_path, monkeypatch):
    one, two = tmp_path / "one", tmp_path / "two"
    _declare(one, "moxi_fence_one", ["alpha", "Alpha-Bad"])
    _declare(two, "moxi_fence_two", ["alpha", "beta"])
    installed = _hand_read()
    monkeypatch.syspath_prepend(str(two))
    monkeypatch.syspath_prepend(str(one))
    assert testing._modules() == _hand_read() == sorted({*installed, "alpha", "beta"})
    # With nothing else on the path, the two distributions' modules and nothing more.
    monkeypatch.setattr(sys, "path", [str(one), str(two)])
    assert testing._modules() == ["alpha", "beta"]


def test_a_module_whose_distribution_lacks_its_name_and_version_still_counts(
        fence, tmp_path, monkeypatch):
    _declare(tmp_path, "moxi_fence_bare", ["gamma"], metadata_lines=("Metadata-Version: 2.1",))
    monkeypatch.setattr(sys, "path", [str(tmp_path)])
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert _hand_read() == ["gamma"]
        assert testing._modules() == ["gamma"]


def _assert_fenced_values(fence) -> None:
    module_name = next(name for name in fence.env
                       if name.startswith("MOXI_") and name.endswith("_HOME")
                       and name not in (testing.ANCHOR_HOME_ENV, testing.REAL_PLACES_ENV))
    assert os.environ["HOME"] == str(fence.home)
    assert os.environ[testing.FENCED_ENV] == str(fence.short)
    assert os.environ[module_name] == fence.env[module_name]


def test_monkeypatch_undo_restores_the_fences_values(fence, monkeypatch):
    monkeypatch.setenv("HOME", "elsewhere")
    monkeypatch.setenv(testing.FENCED_ENV, "elsewhere")
    monkeypatch.undo()
    _assert_fenced_values(fence)


def test_monkeypatch_delenv_and_undo_restore_the_fences_values(fence, monkeypatch):
    monkeypatch.delenv("HOME")
    monkeypatch.delenv(testing.FENCED_ENV)
    monkeypatch.undo()
    _assert_fenced_values(fence)


def test_monkeypatch_context_restores_the_fences_values(fence, monkeypatch):
    with monkeypatch.context() as patch:
        patch.setenv("HOME", "elsewhere")
        patch.delenv(testing.FENCED_ENV)
    _assert_fenced_values(fence)


def test_patch_dict_restores_the_fences_values(fence):
    with mock.patch.dict(os.environ, {"HOME": "elsewhere"}, clear=True):
        assert os.environ == {"HOME": "elsewhere"}
    _assert_fenced_values(fence)


AUTOLOAD_PROBE = """\
import os

def test_the_fence_is_armed():
    assert os.environ["MOXI_TEST_FENCED"]
    assert os.environ["HOME"] != {outside!r}
"""


def _autoload_probe(pytester, outside: str, *, explicit: bool = False) -> None:
    if explicit:
        pytester.makeconftest('pytest_plugins = ["moxi_dev.testing"]\n')
    pytester.makepyfile(test_armed=AUTOLOAD_PROBE.format(outside=outside))
    result = pytester.runpytest_subprocess("-p", "no:cacheprovider")
    result.assert_outcomes(passed=1)


def test_installing_moxi_dev_arms_a_run_with_no_conftest(pytester):
    _autoload_probe(pytester, os.environ["HOME"])


def test_entrypoint_and_explicit_loading_register_the_fence_once(pytester):
    _autoload_probe(pytester, os.environ["HOME"], explicit=True)


def test_explicit_loading_arms_with_plugin_autoload_disabled(pytester, monkeypatch):
    monkeypatch.setenv("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
    _autoload_probe(pytester, os.environ["HOME"], explicit=True)


def test_a_local_fence_fixture_does_not_replace_the_arming_fixture(pytester):
    pytester.makeconftest('''
import pytest
pytest_plugins = ["moxi_dev.testing"]

@pytest.fixture
def fence():
    return "local"
''')
    pytester.makepyfile(test_local='''
import os

def test_local(fence):
    assert fence == "local"
    assert os.environ["MOXI_TEST_FENCED"]
''')
    result = pytester.runpytest_subprocess("-p", "no:cacheprovider")
    result.assert_outcomes(passed=1)


def test_an_autouse_monkeypatch_fixture_runs_inside_the_fence_and_restores_the_run(
        pytester):
    report = pytester.path / "restored"
    pytester.makeconftest(f'''
import os
from pathlib import Path
import pytest

pytest_plugins = ["moxi_dev.testing"]

@pytest.fixture(scope="session", autouse=True)
def run_env():
    before = dict(os.environ)
    yield
    Path({str(report)!r}).write_text(str(os.environ == before))

@pytest.fixture(autouse=True)
def changes_home(monkeypatch):
    assert os.environ["MOXI_TEST_FENCED"]
    monkeypatch.setenv("HOME", "fixture-home")
''')
    pytester.makepyfile(test_order='''
import os

def test_the_later_fixture_wins_during_the_test():
    assert os.environ["HOME"] == "fixture-home"
''')
    result = pytester.runpytest_subprocess("-p", "no:cacheprovider")
    result.assert_outcomes(passed=1)
    assert report.read_text() == "True"


def test_the_run_s_real_places_are_published_before_the_first_test(pytester):
    pytester.makeconftest('pytest_plugins = ["moxi_dev.testing"]\n')
    pytester.makepyfile(test_first=(
        "import json, os\n"
        "def test_first():\n"
        "    places = json.loads(os.environ['MOXI_REAL_PLACES'])\n"
        "    assert places and all(os.path.isabs(place['path']) for place in places)\n"))
    result = pytester.runpytest_subprocess("-p", "no:cacheprovider")
    result.assert_outcomes(passed=1)


def test_a_child_carries_the_run_s_real_places(fence):
    expected = os.environ[testing.REAL_PLACES_ENV]
    done = subprocess.run(
        [sys.executable, "-c",
         "import os; print(os.environ['MOXI_REAL_PLACES'])"],
        env=dict(os.environ), capture_output=True, text=True, check=True)
    assert done.stdout.strip() == expected == fence.env[testing.REAL_PLACES_ENV]


def _stand_in_start_env(root: Path) -> dict[str, str]:
    home = root / "account"
    env = {name: os.environ[name] for name in (
        "PATH", "LANG", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "PATHEXT",
        "OS", "PROCESSOR_ARCHITECTURE", "NUMBER_OF_PROCESSORS", "USERNAME")
           if name in os.environ}
    env.update({
        "HOME": str(home),
        "XDG_CONFIG_HOME": str(home / ".config"),
        "XDG_DATA_HOME": str(home / ".local/share"),
        "XDG_STATE_HOME": str(home / ".local/state"),
        "XDG_CACHE_HOME": str(home / ".cache"),
        "XDG_RUNTIME_DIR": str(root / "run"),
        "MOXI_ANCHOR_HOME": str(home),
        "PYTHON_KEYRING_BACKEND": "keyring.backends.null.Keyring",
        "MOXI_TEST_REAL_SUPERVISOR": "1",
    })
    if testing.WINDOWS:
        local = home / "AppData/Local"
        roaming = home / "AppData/Roaming"
        env.update({"USERPROFILE": str(home), "LOCALAPPDATA": str(local),
                    "APPDATA": str(roaming),
                    "WIN_PD_OVERRIDE_LOCAL_APPDATA": str(local),
                    "WIN_PD_OVERRIDE_APPDATA": str(roaming)})
    return env


def _tree_bytes(root: Path) -> dict[str, bytes]:
    return {path.relative_to(root).as_posix(): path.read_bytes()
            for path in root.rglob("*") if path.is_file()}


def test_a_swallowed_real_place_refusal_is_recorded_as_fence_error(pytester, tmp_path):
    stand_in = tmp_path / "stand-in-swallowed"
    env = _stand_in_start_env(stand_in)
    target = paths.Layout("launcher").config_file(env)
    target.parent.mkdir(parents=True)
    target.write_text("sentinel\n")
    pytester.makepyfile(test_swallowed=f'''\
from pathlib import Path
from moxi import paths
from moxi_dev.testing import FenceError

def test_swallows_the_real_place_refusal():
    try:
        Path({str(target)!r}).write_text("changed\\n")
    except Exception as exc:
        assert isinstance(exc, FenceError)
        assert not isinstance(exc, paths.UnfencedTest)
    else:
        raise AssertionError("the write was not refused")
''')
    before = _tree_bytes(stand_in)
    with mock.patch.dict(os.environ, env, clear=True):
        result = pytester.runpytest_subprocess("-p", "no:cacheprovider")
    result.assert_outcomes(failed=1)
    assert "the test fence refused, and the test went on" in result.stdout.str()
    assert _tree_bytes(stand_in) == before


@DEV_MEMBERS
def test_a_copied_test_dir_without_a_conftest_is_fenced_or_refused(
        pytester, tmp_path, tmp_path_factory):
    shutil.copytree(COPIED_NO_CONFTEST, pytester.path, dirs_exist_ok=True)
    stand_in = tmp_path / "stand-in"
    env = _stand_in_start_env(stand_in)
    config_dir = paths.Layout("launcher").config_dir(env)
    config_dir.mkdir(parents=True)
    (config_dir / "config.toml").write_bytes(b"[ready]\nwait_s = 41\n")
    (config_dir / "presets.toml").write_bytes(b"[defaults]\neffort = 'low'\n")
    before = _tree_bytes(stand_in)

    # The inner runs' temp folders sit at the top of this session's: one under this
    # test's own long folder puts the memory lock an inner test writes past Windows'
    # 260 characters.
    base = tmp_path_factory.getbasetemp()
    fenced_dir = tmp_path_factory.mktemp("f")
    with mock.patch.dict(os.environ, env, clear=True):
        fenced = pytester.runpytest_subprocess("-p", "no:cacheprovider",
                                               "--basetemp", str(fenced_dir))
    fenced.assert_outcomes(passed=2)
    assert _tree_bytes(stand_in) == before
    # Every path the inner run left, counted from the session's temp folder, leaves
    # 120 characters of Windows' 260 for the temp folder itself.
    assert max(len(str(path.relative_to(base))) for path in fenced_dir.rglob("*")) <= 140

    without_plugin = {**env, "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"}
    with mock.patch.dict(os.environ, without_plugin, clear=True):
        refused_run = pytester.runpytest_subprocess(
            "-p", "no:cacheprovider", "--basetemp", str(tmp_path_factory.mktemp("u")),
            "-k", "incident_s_writes")
    refused_run.assert_outcomes(failed=1, deselected=1)
    text = refused_run.stdout.str()
    assert "UnfencedTest" in text and str(config_dir) in text
    assert _tree_bytes(stand_in) == before


def test_an_xdist_worker_keeps_the_controllers_custom_real_places(pytester, tmp_path):
    stand_in = tmp_path / "stand-in-xdist"
    env = {**_stand_in_start_env(stand_in),
           "CLAUDE_CONFIG_DIR": str(stand_in / "custom claude")}
    launcher = paths.Layout("launcher").config_file(env)
    claude = Path(env["CLAUDE_CONFIG_DIR"]) / "sentinel"
    for target in (launcher, claude):
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("sentinel\n")
    before = _tree_bytes(stand_in)
    pytester.makeconftest(f'''\
import json
import os
from pathlib import Path
import pytest
from moxi import files, paths

pytest_plugins = ["moxi_dev.testing"]

@pytest.hookimpl(optionalhook=True)
def pytest_configure_node(node):
    node.workerinput["controller_places"] = os.environ[paths.REAL_PLACES_ENV]

@pytest.fixture(scope="module", autouse=True)
def writes_in_a_wider_fixture(request):
    handed = os.environ[paths.REAL_PLACES_ENV]
    assert handed == request.config.workerinput["controller_places"]
    assert {str(Path(env["CLAUDE_CONFIG_DIR"]).resolve())!r} in {{
        place["path"] for place in json.loads(handed)}}
    targets = (paths.Layout("launcher").config_file(),
               Path(os.environ["CLAUDE_CONFIG_DIR"]) / "sentinel")
    roots = (Path(os.environ["HOME"]), Path(os.environ["MOXI_TEST_FENCED"]))
    for target in targets:
        files.atomic_write(target, "changed\\n")
        assert any(target.resolve().is_relative_to(root.resolve()) for root in roots)
''')
    probe = "def test_the_worker_runs(worker_id):\n    assert worker_id != 'master'\n"
    pytester.makepyfile(test_worker_one=probe, test_worker_two=probe)
    with mock.patch.dict(os.environ, env, clear=True):
        done = under_claude(pytester.path, "-n", "2", "--dist", "loadfile")
    passed(done, 2)
    assert _tree_bytes(stand_in) == before


#: A Windows user's own environment, as a test process there inherits it.
WINDOWS_SOURCE = {
    "PATH": "C:\\Windows\\system32;C:\\Users\\ann\\.local\\bin", "SYSTEMROOT": "C:\\Windows",
    "SYSTEMDRIVE": "C:", "WINDIR": "C:\\Windows",
    "COMSPEC": "C:\\Windows\\system32\\cmd.exe", "PATHEXT": ".COM;.EXE;.BAT;.CMD",
    "OS": "Windows_NT", "PROCESSOR_ARCHITECTURE": "AMD64", "NUMBER_OF_PROCESSORS": "4",
    "USERNAME": "ann", "USERDOMAIN": "PC", "COMPUTERNAME": "PC",
    "USERPROFILE": "C:\\Users\\ann", "HOMEDRIVE": "C:", "HOMEPATH": "\\Users\\ann",
    "APPDATA": "C:\\Users\\ann\\AppData\\Roaming",
    "LOCALAPPDATA": "C:\\Users\\ann\\AppData\\Local",
    "TEMP": "C:\\Users\\ann\\AppData\\Local\\Temp",
    "TMP": "C:\\Users\\ann\\AppData\\Local\\Temp",
    "ONEDRIVE": "C:\\Users\\ann\\OneDrive", "PUBLIC": "C:\\Users\\Public",
    "PROGRAMDATA": "C:\\ProgramData", "PSMODULEPATH": "C:\\Users\\ann\\Documents\\ps",
    "WIN_PD_OVERRIDE_APPDATA": "C:\\Users\\ann\\AppData\\Roaming",
    "ANTHROPIC_API_KEY": "k"}


def test_the_fence_clears_everything_else(monkeypatch):
    monkeypatch.setattr(testing, "WINDOWS", False)
    env = testing._fenced_env(
        {"PATH": "/bin", "LANG": "C.UTF-8", "LC_ALL": "C", "OPENCODE_CONFIG_CONTENT": "{}",
         "OPENCODE_SERVER_PASSWORD": "x", "MOXI_COMMS_STATE_HOME": "/real",
         "ANTHROPIC_API_KEY": "k", "SSH_AUTH_SOCK": "/run/agent", "GIT_DIR": "/repo",
         # Off Windows, Windows's own variables are cleared like any other.
         **{k: v for k, v in WINDOWS_SOURCE.items() if k != "PATH"}},
        PurePosixPath("/t/home"), PurePosixPath("/s/run"), PurePosixPath("/s"), ["comms"])
    assert env == {
        "PATH": "/bin", "LANG": "C.UTF-8", "LC_ALL": "C",
        "HOME": "/t/home", "XDG_CONFIG_HOME": "/t/home/.config",
        "XDG_DATA_HOME": "/t/home/.local/share", "XDG_STATE_HOME": "/t/home/.local/state",
        "XDG_CACHE_HOME": "/t/home/.cache", "CLAUDE_CONFIG_DIR": "/t/home/.claude",
        "CODEX_HOME": "/t/home/.codex", "COPILOT_HOME": "/t/home/.copilot",
        "GROK_HOME": "/t/home/.grok",
        "PI_CODING_AGENT_DIR": "/t/home/.pi/agent", "XDG_RUNTIME_DIR": "/s/run",
        "PYTHON_KEYRING_BACKEND": "keyring.backends.null.Keyring",
        "MOXI_COMMS_HOME": "/s/comms", "MOXI_ANCHOR_HOME": "/t/home"}


@pytest.mark.parametrize("value", ["1", "0", ""])
def test_the_real_supervisor_opt_in_passes_the_fence_unchanged(monkeypatch, value):
    monkeypatch.setattr(testing, "WINDOWS", False)
    source = {"PATH": "/bin", testing.REAL_SUPERVISOR_ENV: value}
    env = testing._fenced_env(source, PurePosixPath("/t/home"), PurePosixPath("/s/run"),
                              PurePosixPath("/s"), [])
    assert env[testing.REAL_SUPERVISOR_ENV] == value


def test_the_real_supervisor_opt_in_stays_unset_when_unset(monkeypatch):
    monkeypatch.setattr(testing, "WINDOWS", False)
    env = testing._fenced_env({"PATH": "/bin"}, PurePosixPath("/t/home"),
                              PurePosixPath("/s/run"), PurePosixPath("/s"), [])
    assert testing.REAL_SUPERVISOR_ENV not in env


#: A fenced test that reports what it sees of the real-supervisor opt-in at call time.
SUPERVISOR_PROBE = """
import os


def test_reads_the_opt_in():
    print("opt-in:", repr(os.environ.get("MOXI_TEST_REAL_SUPERVISOR")))
"""


@pytest.mark.parametrize("value", ["1", None])
def test_a_fenced_test_sees_the_real_supervisor_opt_in_as_pytest_started(
        pytester, monkeypatch, value):
    if value is None:
        monkeypatch.delenv(testing.REAL_SUPERVISOR_ENV, raising=False)
    else:
        monkeypatch.setenv(testing.REAL_SUPERVISOR_ENV, value)
    pytester.makeconftest('pytest_plugins = ["moxi_dev.testing"]\n')
    pytester.makepyfile(test_probe=SUPERVISOR_PROBE)
    result = pytester.runpytest_subprocess("-p", "no:cacheprovider", "-s")
    result.assert_outcomes(passed=1)
    result.stdout.fnmatch_lines([f"*opt-in: {value!r}"])


def test_on_windows_the_fence_moves_the_user_s_dirs_and_keeps_the_system_s(
        monkeypatch):
    monkeypatch.setattr(testing, "WINDOWS", True)
    home, short = PureWindowsPath("D:/t/home"), PureWindowsPath("D:/s")
    env = testing._fenced_env(WINDOWS_SOURCE, home, short / "run", short, ["comms"])
    assert env == {
        "PATH": WINDOWS_SOURCE["PATH"], "SYSTEMROOT": "C:\\Windows", "SYSTEMDRIVE": "C:",
        "WINDIR": "C:\\Windows", "COMSPEC": "C:\\Windows\\system32\\cmd.exe",
        "PATHEXT": ".COM;.EXE;.BAT;.CMD", "OS": "Windows_NT",
        "PROCESSOR_ARCHITECTURE": "AMD64", "NUMBER_OF_PROCESSORS": "4", "USERNAME": "ann",
        "PROGRAMDATA": "C:\\ProgramData", "HOME": "D:\\t\\home", "XDG_CONFIG_HOME": "D:\\t\\home\\.config",
        "XDG_DATA_HOME": "D:\\t\\home\\.local\\share",
        "XDG_STATE_HOME": "D:\\t\\home\\.local\\state",
        "XDG_CACHE_HOME": "D:\\t\\home\\.cache", "CLAUDE_CONFIG_DIR": "D:\\t\\home\\.claude",
        "CODEX_HOME": "D:\\t\\home\\.codex", "COPILOT_HOME": "D:\\t\\home\\.copilot",
        "GROK_HOME": "D:\\t\\home\\.grok",
        "PI_CODING_AGENT_DIR": "D:\\t\\home\\.pi\\agent", "XDG_RUNTIME_DIR": "D:\\s\\run",
        "PYTHON_KEYRING_BACKEND": "keyring.backends.null.Keyring",
        "MOXI_COMMS_HOME": "D:\\t\\home\\AppData\\Local\\moxi\\comms",
        "USERPROFILE": "D:\\t\\home", "HOMEDRIVE": "D:", "HOMEPATH": "\\t\\home",
        "LOCALAPPDATA": "D:\\t\\home\\AppData\\Local",
        "APPDATA": "D:\\t\\home\\AppData\\Roaming",
        "WIN_PD_OVERRIDE_LOCAL_APPDATA": "D:\\t\\home\\AppData\\Local",
        "WIN_PD_OVERRIDE_APPDATA": "D:\\t\\home\\AppData\\Roaming",
        "WIN_PD_OVERRIDE_USER_PROGRAM_FILES": "D:\\t\\home\\AppData\\Local\\Programs",
        "WIN_PD_OVERRIDE_PROGRAMS":
            "D:\\t\\home\\AppData\\Roaming\\Microsoft\\Windows\\Start Menu\\Programs",
        "WIN_PD_OVERRIDE_TEMPLATES":
            "D:\\t\\home\\AppData\\Roaming\\Microsoft\\Windows\\Templates",
        "WIN_PD_OVERRIDE_PERSONAL": "D:\\t\\home\\Documents",
        "WIN_PD_OVERRIDE_DOWNLOADS": "D:\\t\\home\\Downloads",
        "WIN_PD_OVERRIDE_DESKTOPDIRECTORY": "D:\\t\\home\\Desktop",
        "WIN_PD_OVERRIDE_MYPICTURES": "D:\\t\\home\\Pictures",
        "WIN_PD_OVERRIDE_MYVIDEO": "D:\\t\\home\\Videos",
        "WIN_PD_OVERRIDE_MYMUSIC": "D:\\t\\home\\Music",
        "TEMP": "D:\\s", "TMP": "D:\\s",
        "MOXI_ANCHOR_HOME": "D:\\t\\home\\AppData\\Local"}
    # Only PATH, kept as it is everywhere, still names the real profile; and `~` is the
    # test's home, the way Python on Windows finds it.
    assert {k for k, v in env.items() if "\\users\\ann" in v.lower()} == {"PATH"}
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    assert ntpath.expanduser("~\\x") == "D:\\t\\home\\x"
    monkeypatch.delenv("USERPROFILE")
    assert ntpath.expanduser("~\\x") == "D:\\t\\home\\x"      # from HOMEDRIVE + HOMEPATH


@pytest.mark.skipif(sys.platform == "win32", reason="a POSIX symlink stands for macOS's /tmp")
def test_on_macos_every_dir_the_fence_gives_is_its_real_path(monkeypatch, tmp_path):
    # macOS's /tmp is a link to /private/tmp; a link in tmp_path stands for it.
    monkeypatch.setattr(testing, "MACOS", True)
    real = tmp_path / "private" / "tmp"
    real.mkdir(parents=True)
    tmp = tmp_path / "tmp"
    tmp.symlink_to(real)
    home, short = tmp / "pytest-of-r" / "t0" / "home", tmp / "mx-abcdef" / "a"
    for made in (home, short / "run"):
        made.mkdir(parents=True)
    env = testing._fenced_env({}, home, short / "run", short, ["comms"])
    assert env["HOME"] == str(real / "pytest-of-r" / "t0" / "home")
    assert env["XDG_RUNTIME_DIR"] == str(real / "mx-abcdef" / "a" / "run")
    assert env["MOXI_COMMS_HOME"] == str(real / "mx-abcdef" / "a" / "comms")
    assert testing._spelled_long(short) == real / "mx-abcdef" / "a"
    monkeypatch.setattr(testing, "MACOS", False)        # Linux: as given
    assert testing._spelled_long(short) == short


def test_on_windows_every_module_home_is_in_the_tests_profile_spelled_long(monkeypatch):
    # The runner's TEMP, which the short directory inherits, spelled with an 8.3 name;
    # Windows's realpath gives each part's long name.
    monkeypatch.setattr(testing, "WINDOWS", True)
    monkeypatch.setattr(ntpath, "realpath",
                        lambda path: ntpath.normpath(os.fspath(path)).replace("RUNNER~1", "runneradmin"))
    temp = PureWindowsPath("C:/Users/RUNNER~1/AppData/Local/Temp")
    home, short = temp / "pytest-of-r" / "pytest-0" / "t0" / "home", temp / "mx-1"
    modules = ["comms", "turns", "ui"]
    env = testing._fenced_env(WINDOWS_SOURCE, home, short / "run", short, modules)
    local = PureWindowsPath(env["LOCALAPPDATA"])
    assert local == PureWindowsPath(
        "C:/Users/runneradmin/AppData/Local/Temp/pytest-of-r/pytest-0/t0/home/AppData/Local")
    for module in modules:
        module_home = PureWindowsPath(env[f"MOXI_{module.upper()}_HOME"])
        assert module_home == local / "moxi" / module
    assert not [key for key, value in env.items() if "~1" in value]
    assert env["TEMP"] == env["TMP"] == "C:\\Users\\runneradmin\\AppData\\Local\\Temp\\mx-1"
    assert env["XDG_RUNTIME_DIR"] == env["TEMP"] + "\\run"


def test_a_profile_dir_is_new_and_in_the_tests_own_profile(fence):
    store = fence.profile_dir("store")
    assert store.is_dir() and store.parent == fence.home
    if testing.WINDOWS:
        assert store.parent == Path(os.environ["USERPROFILE"])
    with pytest.raises(FileExistsError):
        fence.profile_dir("store")


def test_the_real_accounts_anchor_is_never_the_tests(fence):
    from moxi import paths, writes

    assert paths.anchor_dir().is_relative_to(fence.anchor_home)
    assert paths.terminal_record().is_relative_to(fence.home.parent)


# --- the terminal record ---------------------------------------------------------------

def test_terminal_record_writes_the_recorded_names_under_the_tests_anchor(
        fence, terminal_record, monkeypatch):
    import json
    import stat
    from importlib import metadata

    from moxi import paths, writes

    monkeypatch.setenv("ANTHROPIC_API_KEY", "a-token")
    monkeypatch.setenv("MOXI_PROJECTS_DATA_HOME", "")
    path = terminal_record()
    assert path == paths.terminal_record() and path.is_relative_to(fence.anchor_home)
    body = json.loads(path.read_text())
    assert body["format"] == testing.RECORD_FORMAT == 1
    from moxi import terminal

    assert terminal.read(path).env == body["env"] and terminal.FORMAT == 1
    assert body["moxi"] == metadata.version("moxi")
    recorded = body["env"]
    assert recorded["HOME"] == os.environ["HOME"] and recorded["PATH"] == os.environ["PATH"]
    assert recorded["MOXI_PROJECTS_DATA_HOME"] == ""          # empty is kept as empty
    assert "ANTHROPIC_API_KEY" not in recorded and "TMPDIR" not in recorded
    assert testing.ANCHOR_HOME_ENV not in recorded and "LANG" not in recorded
    if not testing.WINDOWS:
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    given = terminal_record({"HOME": "/h", "MOXI_HOME": "/m", "SECRET": "x"}, version="9.9")
    assert json.loads(given.read_text()) == {
        "format": 1, "moxi": "9.9", "env": {"HOME": "/h", "MOXI_HOME": "/m"}}


# --- uv in a child ---------------------------------------------------------------------

def test_uv_env_is_the_fenced_env_with_the_child_keys(fence, uv_env):
    def but_the_phase(env):
        return {k: v for k, v in env.items() if k != "PYTEST_CURRENT_TEST"}

    assert but_the_phase(uv_env) == but_the_phase(os.environ)
    assert {key: uv_env[key] for key in testing.CHILD_ENV} == testing._RUN.child
    assert uv_env["HOME"] == str(fence.home)
    for key in testing.UV_DIRS_ENV:
        assert testing._in_roots(uv_env[key]), key


# --- writes ----------------------------------------------------------------------------

@POSIX
def test_a_write_to_the_real_home_fails():
    target = stray()
    assert "outside the test's tmp" in refused(lambda: target.write_text("x"))
    assert not target.exists()
    refused(lambda: os.open(target, os.O_WRONLY | os.O_CREAT))
    refused(lambda: os.mkdir(target))
    refused(lambda: os.remove(target))
    refused(lambda: sqlite3.connect(target))
    refused(lambda: tempfile.mkstemp(dir=real_home()))
    assert not target.exists()


def test_a_write_in_the_tmp_goes_through(tmp_path):
    (tmp_path / "a").write_text("x")
    os.rename(tmp_path / "a", tmp_path / "b")
    (tmp_path / "tree" / "deep").mkdir(parents=True)
    (tmp_path / "tree" / "deep" / "f").write_text("x")
    if testing.can_symlink():        # no link on Windows without the right to make one
        os.symlink(tmp_path / "b", tmp_path / "tree" / "link")
    shutil.rmtree(tmp_path / "tree")             # removes by dir_fd, name by name
    fd, name = tempfile.mkstemp()
    os.close(fd)
    os.remove(name)
    sqlite3.connect(tmp_path / "db.sqlite").close()
    sqlite3.connect(":memory:").close()
    with open(os.devnull, "w") as fh:
        fh.write("x")
    assert (tmp_path / "b").read_text() == "x"


#: Each spelling a write to Windows's `nul` resolves to, which Windows opens as the
#: null device.
WINDOWS_NULLS = ("\\\\.\\nul", "\\\\.\\NUL", "C:\\work\\nul", "C:\\work\\NUL",
                 "C:/work/nul", "\\\\server\\share\\nul")
#: Paths that only look like it: a `\\?\` or `\\.\` path creates a file named nul, and
#: the rest are other names.
WINDOWS_NOT_NULLS = ("\\\\?\\C:\\work\\nul", "\\\\.\\C:\\work\\nul", "\\\\?\\nul",
                     "C:\\work\\nul.txt", "C:\\work\\nul:", "C:\\work\\annul",
                     "C:\\work\\null", "C:\\work\\nul\\x", "\\\\.\\con", "/dev/null")


def test_on_windows_the_null_device_goes_through_in_each_spelling(monkeypatch):
    monkeypatch.setattr(testing, "WINDOWS", True)
    for path in WINDOWS_NULLS:
        assert testing._allowed(path), path
    for path in WINDOWS_NOT_NULLS:
        assert not testing._allowed(path), path


def test_off_windows_the_null_device_is_os_devnull_alone(monkeypatch):
    monkeypatch.setattr(testing, "WINDOWS", False)
    assert testing._allowed(os.devnull)
    for path in (*WINDOWS_NULLS, "/work/nul", "/dev/null2", "/dev/nul"):
        assert not testing._allowed(path), path


#: Allowed roots on Windows, and paths inside them in long form.
WINDOWS_ROOTS = ("C:\\t\\base", "\\\\srv\\share\\short")
WINDOWS_LONG_INSIDE = ("\\\\?\\C:\\t\\base", "\\\\?\\C:\\t\\base\\gw0\\basetemp",
                       "\\\\?\\UNC\\srv\\share\\short\\x", "\\\\?\\unc\\srv\\share\\short")
#: Long forms that name a place outside, or no plain path at all.
WINDOWS_LONG_OUTSIDE = ("\\\\?\\C:\\t\\elsewhere", "\\\\?\\C:\\t\\base2\\x",
                        "\\\\?\\C:\\t\\base\\..\\out", "\\\\?\\C:\\t\\base\\.\\x",
                        "\\\\?\\C:\\t\\base/x", "\\\\?\\C:\\t\\base\\",
                        "\\\\?\\UNC\\srv\\share\\other",
                        "\\\\?\\GLOBALROOT\\Device\\C:\\t\\base\\x",
                        "\\\\?\\Volume{0}\\t\\base\\x", "\\\\.\\C:\\t\\base\\x")


def test_on_windows_a_long_form_path_is_judged_by_the_path_it_names(monkeypatch):
    monkeypatch.setattr(testing, "WINDOWS", True)
    monkeypatch.setattr(writes, "WINDOWS", True)
    for path in WINDOWS_LONG_INSIDE:
        assert testing._under(path, WINDOWS_ROOTS), path
    for path in WINDOWS_LONG_OUTSIDE:
        assert not testing._under(path, WINDOWS_ROOTS), path
    # A root that is itself in long form matches its plain paths.
    assert testing._under("C:\\t\\base\\x", ["\\\\?\\C:\\t\\base"])
    # The long form of nul in the tmp is a file there, and outside it is still refused.
    assert not testing._allowed("\\\\?\\C:\\work\\nul")


def test_off_windows_a_long_form_path_is_a_name_like_any_other(monkeypatch):
    monkeypatch.setattr(testing, "WINDOWS", False)
    monkeypatch.setattr(writes, "WINDOWS", False)
    for path in WINDOWS_LONG_INSIDE:
        assert not testing._under(path, WINDOWS_ROOTS), path
    assert testing._under(os.path.join("/t/base", "x"), ["/t/base"])   # this system's sep
    assert not testing._under("/t/base2", ["/t/base"])


def test_reading_outside_the_tmp_is_not_a_write():
    with open(testing.__file__, "rb") as fh:
        assert fh.read(1)
    os.close(os.open(testing.__file__, os.O_RDONLY))


@POSIX
@pytest.mark.usefixtures("needs_symlinks")
def test_a_link_out_of_the_tmp_is_outside(tmp_path):
    os.symlink(real_home(), tmp_path / "out")
    refused(lambda: (tmp_path / "out" / stray().name).write_text("x"))
    os.remove(tmp_path / "out")                  # the link itself is inside


@POSIX
def test_a_rename_out_of_the_tmp_fails(tmp_path):
    (tmp_path / "a").write_text("x")
    refused(lambda: os.rename(tmp_path / "a", stray()))
    refused(lambda: shutil.move(str(tmp_path / "a"), str(stray())))
    assert (tmp_path / "a").exists()


@POSIX
def test_another_thread_is_fenced_too():
    errors = []

    def write():
        try:
            stray().write_text("x")
        except FenceError as exc:
            errors.append(exc)

    start = len(testing._GUARD.breaches)
    thread = threading.Thread(target=write)
    thread.start()
    thread.join()
    del testing._GUARD.breaches[start:]
    assert len(errors) == 1


# --- byte code and the narrow roots ---------------------------------------------------

@pytest.fixture(scope="module")
def outside():
    """A directory outside every test's tmp, made unfenced (a wider-scoped fixture is),
    with a module in it never imported and no `__pycache__`, one `__pycache__` that is
    there already, and a listening socket like another process's in the short root."""
    where = Path(tempfile.mkdtemp(prefix="mxd-out-", dir=testing.short_root()))
    name = f"fresh_{uuid.uuid4().hex}"
    (where / "src").mkdir()
    (where / "src" / f"{name}.py").write_text("VALUE = 7\n")
    (where / "cached" / "__pycache__").mkdir(parents=True)
    listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    listener.bind(str(where / "sock"))
    listener.listen()
    try:
        yield where, name
    finally:
        listener.close()
        shutil.rmtree(where, ignore_errors=True)


@POSIX
def test_a_module_first_imported_in_a_test_writes_no_byte_code(outside, monkeypatch):
    where, name = outside
    import importlib
    import sys

    assert sys.dont_write_bytecode
    monkeypatch.syspath_prepend(str(where / "src"))
    monkeypatch.delitem(sys.modules, name, raising=False)
    assert importlib.import_module(name).VALUE == 7
    assert not (where / "src" / "__pycache__").exists()


LEFT_THREAD_CONFTEST = '''
import os
import sys
import threading

import pytest

pytest_plugins = ["moxi_dev.testing"]
sys.path.insert(0, {src!r})

#: The first test's fence is down: the importer may go.
GAP = threading.Event()
#: The importer is at its first write toward the byte code, or has ended without one.
SETTLED = threading.Event()
#: The second test's fence is up.
ARMED = threading.Event()


def hold(event, args):
    """Hold the importer's first write until the second test's fence is up."""
    if threading.current_thread().name != "importer":
        return
    if event == "os.mkdir" or (event == "open" and isinstance(args[2], int)
                               and args[2] & os.O_CREAT):
        SETTLED.set()
        ARMED.wait(30)


sys.addaudithook(hold)


@pytest.fixture
def importer():
    return {{"gap": GAP, "settled": SETTLED, "armed": ARMED}}


def pytest_runtest_logfinish(nodeid, location):
    if nodeid.endswith("test_leaves_an_importer"):
        GAP.set()
        SETTLED.wait(30)
'''

LEFT_THREAD_TESTS = '''
import importlib
import threading


def test_leaves_an_importer(importer):
    def run():
        importer["gap"].wait(30)
        try:
            importlib.import_module("fresh_import")
        finally:
            importer["settled"].set()

    threading.Thread(target=run, name="importer", daemon=True).start()


def test_runs_while_the_importer_finishes(importer):
    importer["armed"].set()
    for thread in threading.enumerate():
        if thread.name == "importer":
            thread.join(30)
'''


def test_a_thread_a_test_left_importing_writes_no_byte_code_into_a_later_test(pytester):
    src = pytester.path / "src"
    src.mkdir()
    (src / "fresh_import.py").write_text("VALUE = 7\n")
    pytester.makeconftest(LEFT_THREAD_CONFTEST.format(src=str(src)))
    pytester.makepyfile(test_left=LEFT_THREAD_TESTS)
    result = pytester.runpytest_subprocess("-p", "no:cacheprovider")
    result.assert_outcomes(passed=2)
    assert not (src / "__pycache__").exists()


LATE_WRITE_CONFTEST = '''
import sys
import threading
import types

import pytest

pytest_plugins = ["moxi_dev.testing"]

#: Somebody waits for the writes: only then do they go.
WAITED = threading.Event()
THREADS = []


def write_later(path):
    def run():
        WAITED.wait(30)
        path.write_text("late")

    THREADS.append(threading.Thread(target=run, daemon=True))
    THREADS[-1].start()


def wait_written(timeout_s):
    WAITED.set()
    for thread in THREADS:
        thread.join(timeout_s)
    WAITED.clear()
    return True


writer = types.ModuleType("moxi_turns.start_sizes")
writer.wait_written = wait_written
sys.modules[writer.__name__] = writer


@pytest.fixture
def later():
    return write_later


@pytest.fixture(scope="module")
def wide(tmp_path_factory):
    path = tmp_path_factory.mktemp("wide") / "record"
    write_later(path)
    return path
'''

LATE_WRITE_TESTS = '''
LEFT = []


def test_asks_for_a_write(later, tmp_path):
    LEFT.append(tmp_path / "record")
    later(LEFT[0])


def test_the_write_is_over_before_the_next_test():
    assert LEFT[0].read_text() == "late"


def test_a_wider_fixtures_write_is_over_before_the_fence_goes_up(wide):
    assert wide.read_text() == "late"
'''


def test_a_write_a_module_finishes_later_ends_inside_its_own_tests_fence(pytester):
    pytester.makeconftest(LATE_WRITE_CONFTEST)
    pytester.makepyfile(test_late=LATE_WRITE_TESTS)
    result = pytester.runpytest_subprocess("-p", "no:cacheprovider")
    result.assert_outcomes(passed=3)


def test_the_run_gets_its_byte_code_switch_back_at_its_end(pytester):
    pytester.makeconftest('pytest_plugins = ["moxi_dev.testing"]\n')
    pytester.makepyfile(test_switch='''
import sys

def test_off():
    assert sys.dont_write_bytecode
''')
    pytester.makepyfile(run_it=f'''
import sys
import pytest

before = sys.dont_write_bytecode
code = pytest.main(["-p", "no:cacheprovider", "--basetemp", {str(pytester.path / "bt")!r},
                    "test_switch.py"])
print("switch", before == sys.dont_write_bytecode, int(code))
''')
    result = pytester.run(sys.executable, "run_it.py")
    assert "switch True 0" in result.outlines, result.outlines + result.errlines


def test_a_run_inside_a_test_leaves_byte_code_off_for_the_outer_run(pytester):
    pytester.makeconftest('pytest_plugins = ["moxi_dev.testing", "pytester"]\n')
    pytester.makepyfile(test_outer='''
import sys


def test_runs_a_run_inside(pytester):
    pytester.makeconftest('pytest_plugins = ["moxi_dev.testing"]\\n')
    pytester.makepyfile(test_inner="def test_inner():\\n    pass\\n")
    pytester.runpytest_inprocess("-p", "no:cacheprovider").assert_outcomes(passed=1)
    assert sys.dont_write_bytecode


def test_after_the_inner_run():
    assert sys.dont_write_bytecode
''')
    pytester.makepyfile(run_it=f'''
import sys
import pytest

sys.dont_write_bytecode = False
code = pytest.main(["-p", "no:cacheprovider", "--basetemp", {str(pytester.path / "bt")!r},
                    "test_outer.py"])
print("switch", sys.dont_write_bytecode, int(code))
''')
    result = pytester.run(sys.executable, "run_it.py")
    assert "switch False 0" in result.outlines, result.outlines + result.errlines


@POSIX
def test_a_write_into_a_pycache_outside_the_tmp_fails(outside):
    where, _ = outside
    refused(lambda: (where / "cached" / "__pycache__" / "x.cpython-312.pyc").write_bytes(b""))
    refused(lambda: os.mkdir(where / "src" / "__pycache__"))


@POSIX
def test_the_rest_of_the_temp_dirs_is_outside(outside, fence, tmp_path_factory):
    where, _ = outside
    refused(lambda: (where / "f").write_text("x"))             # another process's, in /tmp
    basetemp = tmp_path_factory.getbasetemp()
    refused(lambda: (basetemp.parent / f"stray-{uuid.uuid4().hex}").write_text("x"))
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        refused(lambda: s.connect(str(where / "sock")))
    assert fence.roots == (basetemp.resolve(), fence.short.resolve())


def test_temp_files_land_in_the_test_s_short_dir(fence):
    fd, name = tempfile.mkstemp()
    os.close(fd)
    # Resolved on both sides: on macOS /tmp is a link to /private/tmp.
    assert Path(name).parent.resolve() == fence.short.resolve()
    with testing.short_dir() as where:
        assert where.parent.resolve() == fence.short.resolve()
        if hasattr(socket, "AF_UNIX"):          # a Unix socket's bound; Windows has none
            # /var/tmp/mx-<6>/<1>/<1>/mx-<8>/sock: the test's short dir is in the
            # run's, which is in its process's short process dir.
            assert len(str(where / "sock")) < 44


def test_a_test_s_short_dir_has_a_one_character_name(fence):
    assert len(fence.short.name) == 1
    assert fence.env["TMPDIR"] == str(fence.short)


def test_no_short_name_repeats_in_a_turn_and_one_that_exists_is_passed_over(fence,
                                                                             monkeypatch):
    names = testing._SHORT_NAME_CHARS
    root = fence.short / "names"
    root.mkdir()
    monkeypatch.setattr(testing, "_SHORT_NAMES", [])
    given = []
    for _ in names:                                  # made and removed, as a test's is
        made = testing._make_test_short_dir(str(root))
        given.append(made.name)
        made.rmdir()
    assert sorted(given) == sorted(names)           # one turn: 36 distinct names
    (root / given[0]).mkdir()                        # one left behind
    # The next turn's 35 gives: the existing name is passed over each time it comes up.
    made = {testing._make_test_short_dir(str(root)).name for _ in names[1:]}
    assert made == {*names} - {given[0]}
    longer = testing._make_test_short_dir(str(root))    # every one-character name is taken
    assert longer.parent == root and len(longer.name) > 1 and longer.is_dir()


#: How macOS's realpath spells `/tmp`, the short root its kit uses: the longer spelling.
MACOS_TMP = "/private/tmp"

#: comms' claim socket name, `claim-` and a key as long as a UUID: the longest name a
#: module gives `moxi.paths.socket_path`.
CLAIM_NAME = f"claim-{uuid.UUID(int=0)}"

#: macOS's limit on a Unix socket's path, in bytes.
MACOS_SUN_PATH = 104


@pytest.mark.skipif(sys.platform == "win32", reason="Unix socket paths")
def test_on_macos_a_fenced_test_s_sockets_fit_under_the_process_and_run_dirs(fence):
    darwin = temp.Places(platform="darwin", system_temp="/var/folders/q2/abc/T")
    assert darwin.macos_short_root == "/tmp"
    # The kit's macOS branch, on a stand-in for /tmp the fence lets this test write.
    stand_in = fence.short / "tmp"
    stand_in.mkdir()
    choice = temp.choose({}, where=dataclasses.replace(darwin,
                                                       macos_short_root=str(stand_in)))
    assert choice.short_root == str(stand_in)
    process = temp.make_process_dir(choice.short_root)
    try:
        run = testing._make_test_short_dir(str(process.path))
        short = testing._make_test_short_dir(str(run))
        on_macos = PurePosixPath(MACOS_TMP, process.path.name, run.name, short.name)
    finally:
        process.release()
    straight = PurePosixPath(MACOS_TMP, "mx-" + "x" * 8)    # one made straight in /tmp
    assert len(str(on_macos)) == len(str(straight)) + 2 == 26

    # Each module's runtime dir, as moxi.paths builds it from the fenced environment.
    modules = sorted({"comms", *testing._modules()})
    env = testing._fenced_env({}, PurePosixPath("/Users/runner/home"), on_macos / "run",
                              on_macos, modules)
    for module in modules:
        runtime = str(paths.Layout(module).runtime_dir(env))
        assert runtime == f"{on_macos}/{module}/runtime/{module}"
    claim = f"{paths.Layout('comms').runtime_dir(env)}/{CLAIM_NAME}.sock"
    assert len(os.fsencode(claim)) < paths.SOCKET_MAX < MACOS_SUN_PATH, (len(claim), claim)


@pytest.fixture(scope="module")
def module_server():
    """A server a wider-scoped fixture serves, its socket in a short_dir made unfenced."""
    class Server(socketserver.UnixStreamServer):
        pass

    with testing.served(lambda path: Server(str(path), _Echo)) as server:
        yield server


@POSIX
def test_a_test_reaches_a_server_a_wider_fixture_serves(module_server):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as c:
        c.settimeout(5)
        c.connect(module_server.server_address)
        c.sendall(b"ping")
        assert c.recv(64) == b"ping"


# --- the run-level clear ---------------------------------------------------------------

#: An agent's session as a harness and Moxi's modules stamp it, and what a run needs.
SESSION_SOURCE = {
    "CLAUDECODE": "1", "CLAUDE_CODE_SESSION_ID": "s", "CLAUDE_PID": "1",
    "CLAUDE_CONFIG_DIR": "/real/.claude", "CODEX_SANDBOX": "seatbelt",
    "CODEX_HOME": "/real/.codex", "OPENCODE": "1", "OPENCODE_CONFIG_CONTENT": "{}",
    "AI_AGENT": "claude-code", "GIT_EDITOR": "true", "COREPACK_ENABLE_AUTO_PIN": "0",
    "NoDefaultCurrentDirectoryInExePath": "1",
    "GROK_AGENT": "1", "GROK_SESSION_ID": "g", "GROK_SANDBOX": "workspace",
    "PAGER": "cat", "GIT_PAGER": "cat", "NO_COLOR": "1", "FORCE_COLOR": "1",
    "GIT_TERMINAL_PROMPT": "0", "PIP_PROGRESS_BAR": "on",
    "MUSE_SESSION_ID": "m", "MUSE_THREAD_ID": "t", "MUSE_HUMAN_CONFIRMATION": "1",
    "MUSE_RELEASE_INFO": "{}",
    "PI_CODING_AGENT": "true", "PI_SESSION_ID": "p", "PI_SESSION_FILE": "/real/p.jsonl",
    "PI_PROVIDER": "x", "PI_MODEL": "m", "PI_CODING_AGENT_DIR": "/real/.pi/agent",
    "TRACEPARENT": "00-0-0-01", "TRACESTATE": "m=1",
    "MOXI_COMMS_NAME": "agent", "MOXI_COMMS_SOCKET": "/run/s", "MOXI_NOTES_DIR": "/n",
    "MOXI_DEV_SCOPE": "u", "MOXI_X_OTHER": "o", "MOXI_X_INPUT": "i",
}
#: What the clear keeps of it.
RUN_SOURCE = {
    "PATH": "/bin", "HOME": "/home/you", "LANG": "C.UTF-8", "OPENCLAW": "1",
    "TERM": "xterm-256color", "GPG_TTY": "", "GRADLE_OPTS": "-Dx=1", "MAVEN_OPTS": "-Dx=1",
    "GROKKED": "1", "MUSEUM": "1", "PIXEL": "1",
    "MOXI_TEST_WORKERS": "2", "MOXI_TEST_TEMP": "disk", "MOXI_STARTED_BY": "moxi-dev",
    "MOXI_HOME": "/m", "MOXI_COMMS_HOME": "/m/comms", "MOXI_ANCHOR_HOME": "/home/you",
    "MOXI_COMMS_STATE_HOME": "/m/s", "MOXI_COMMS_RUNTIME_DIR": "/run/m",
    "MOXI_RUN_TAG": "check-7", "MOXI_LIFELINE_FD": "5", "MOXI_CORE_LOCK_FD": "6",
    "MOXI_REAL_PLACES": "[]",
}


def test_the_clear_takes_the_session_and_keeps_what_the_run_needs(monkeypatch):
    monkeypatch.setattr(testing, "WINDOWS", False)
    found = testing.cleared_names({**SESSION_SOURCE, **RUN_SOURCE}, ["MOXI_X_INPUT"])
    assert sorted(found) == sorted(set(SESSION_SOURCE) - {"MOXI_X_INPUT"})


def test_the_clear_keeps_generic_names_without_a_harness_marker():
    env = {name: "from-person" for name in ("NO_COLOR", "FORCE_COLOR", "PAGER",
                                              "TRACEPARENT")}
    assert testing.cleared_names(env) == []


@pytest.mark.parametrize("marker", testing.HARNESS_MARKER_ENV)
def test_the_clear_takes_generic_names_with_each_harness_marker(marker):
    generic = ("NO_COLOR", "FORCE_COLOR", "PAGER", "TRACEPARENT")
    env = {marker: "set", **dict.fromkeys(generic, "from-harness")}
    assert sorted(testing.cleared_names(env)) == sorted((marker, *generic))


@pytest.mark.parametrize("marker", testing.HARNESS_MARKER_ENV)
def test_an_empty_harness_marker_does_not_clear_generic_names(marker):
    generic = ("NO_COLOR", "FORCE_COLOR", "PAGER", "TRACEPARENT")
    env = {marker: "", **dict.fromkeys(generic, "from-person")}
    assert testing.cleared_names(env) == [marker]


@pytest.mark.parametrize("marker", (None, *testing.HARNESS_MARKER_ENV))
def test_the_clear_always_takes_claude_code_s_names(marker):
    env = dict.fromkeys(testing.AGENT_ENV_NAMES, "from-claude")
    if marker is not None:
        env[marker] = "set"
    assert set(testing.AGENT_ENV_NAMES) <= set(testing.cleared_names(env))


def test_on_windows_the_clear_matches_names_without_case(monkeypatch):
    monkeypatch.setattr(testing, "WINDOWS", True)
    env = {"claudecode": "1", "GIT_editor": "true", "Codex_Home": "c",
           "grok_agent": "1", "Muse_Session_Id": "m", "TraceParent": "t",
           "moxi_comms_name": "a", "moxi_test_workers": "2", "Moxi_Comms_Home": "/m",
           "moxi_x_input": "i", "Path": "C:\\bin"}
    assert sorted(testing.cleared_names(env, ["MOXI_X_INPUT"])) == sorted(
        ["claudecode", "GIT_editor", "Codex_Home", "grok_agent", "Muse_Session_Id",
         "TraceParent", "moxi_comms_name"])
    monkeypatch.setattr(testing, "WINDOWS", False)
    assert testing.cleared_names(env) == []


def test_the_clear_has_a_prefix_for_each_harness_the_agent_test_knows_and_grok_s_and_muse_s():
    harnesses = pytest.importorskip("moxi.harnesses")

    prefixes = {prefix.rstrip("_").lower() for prefix in testing.AGENT_ENV_PREFIXES}
    marked = {name for name, facts in harnesses.built_in().items() if facts.tool_marks}
    assert prefixes >= {*marked, "grok", "muse"}


def test_each_prefix_the_clear_takes_is_a_harness_the_agent_test_knows():
    harnesses = pytest.importorskip("moxi.harnesses")

    assert {prefix.rstrip("_").lower() for prefix in testing.AGENT_ENV_PREFIXES} <= set(
        harnesses.built_in())


def test_the_clear_takes_every_tool_mark_a_built_in_harness_ships():
    harnesses = pytest.importorskip("moxi.harnesses")

    marks = {mark for facts in harnesses.built_in().values() for mark in facts.tool_marks}
    assert marks
    assert sorted(testing.cleared_names({mark: "1" for mark in marks})) == sorted(marks)

def test_a_plugin_s_inputs_are_its_declared_names():
    class Plugin:
        RUN_INPUT_ENV = ("MOXI_X_INPUT", 3)

    class Broken:
        def __getattr__(self, name):
            raise RuntimeError(name)

    module = type(sys)("plugin")
    module.RUN_INPUT_ENV = ["MOXI_Y_INPUT"]
    assert testing.run_inputs([Plugin(), module, Broken(), object()]) == {
        "MOXI_X_INPUT", "MOXI_Y_INPUT"}


def _workspace_plugins() -> list[object]:
    """Every pytest plugin in the workspace's `src/` folders, imported: a file defining a
    top-level `pytest_*` function."""
    import ast
    import importlib

    root = Path(__file__).resolve().parents[3] / "packages"
    if not root.is_dir():
        pytest.skip("not run from the repository (an sdist has no workspace)")
    found = []
    for path in sorted(root.glob("*/src/**/*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        if not any(isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef))
                   and stmt.name.startswith("pytest_") for stmt in tree.body):
            continue
        parts = path.relative_to(root).parts[2:]        # under <package>/src/
        dotted = ".".join(parts).removesuffix(".py").removesuffix(".__init__")
        found.append(importlib.import_module(dotted))
    return found


@DEV_MEMBERS
@UI_PLUGIN
def test_every_module_s_session_variables_are_cleared_and_no_plugin_keeps_one():
    from moxi import modules

    stamps = modules.session_env()
    assert stamps, "the workspace installs Moxi modules that stamp a session; none found"
    plugins = _workspace_plugins()
    assert any(getattr(plugin, "RUN_INPUT_ENV", ()) for plugin in plugins)
    inputs = testing.run_inputs(plugins)
    for key in stamps:
        name = key + "X" if key.endswith("_") else key
        assert testing.cleared_names({name: "1"}, inputs) == [name], key
        assert not any(one == key or (key.endswith("_") and one.startswith(key))
                       for one in inputs), key


#: A Python child's report: the names in its environment and the core's agent test.
#: Source that defines `chain()`: the asking process's interpreter, then each process from
#: it up as the walk's process view reads it (its program and whether it is a pytest run,
#: as the walk reads them, the system's name for it, the file it runs, its argv), for a
#: row's failure message.
CHAIN = """\
def chain(limit=8):
    import os, sys
    import psutil
    from moxi.terminal import _view, _walk
    view = _view.default_view()
    walker = _walk._Walk(view, _walk.Run(0, "", "", None),
                         is_windows=bool(getattr(view, "windows", False)))
    lines = [f"here: executable {sys.executable!r} real "
             f"{os.path.realpath(sys.executable)!r} orig_argv "
             f"{list(getattr(sys, 'orig_argv', []))!r} launcher "
             f"{os.environ.get('__PYVENV_LAUNCHER__')!r}"]
    pid = os.getpid()
    while pid > 0 and len(lines) <= limit:
        try:
            found = view.read(pid)
        except Exception as exc:
            lines.append(f"{pid}: {type(exc).__name__} {exc}")
            break
        try:
            exe = psutil.Process(pid).exe()
        except Exception as exc:
            exe = f"<{type(exc).__name__}>"
        argv = list(found.argv or ())
        lines.append(f"{pid}: program {walker.program(found)!r} pytest run "
                     f"{walker.pytest_run(argv)} name {found.name!r} exe {exe!r} "
                     f"argv {repr(argv)[:400]}")
        pid = found.parent
    return chr(10).join(lines)
"""

CHILD_REPORT = (CHAIN + "import json, os, moxi.terminal as t\n"
                "print(json.dumps({'names': sorted(os.environ), 'agent': t.agent(), "
                "'chain': chain()}))")

RUN_PROBE = """\
import json, os, subprocess, sys
import pytest
from moxi import terminal

CLEARED = {cleared!r}
KEPT = {kept!r}
REPORT = {report!r}
exec({chain!r})
#: The harness homes the per-test fence points into the test's tmp.
HOMES = {homes!r}
#: The kept homes the run's fence points under its own roots, with the values given.
MOVED = {moved!r}
#: Module locators whose real values no run or test receives.
LOCATORS = {locators!r}
#: Every way a test builds a Python child's environment, with whether it copies this one.
COPYING = {{"copied": True, "pythonpath": True, "isolated": True, "path": False,
           "path-and-name": False}}
AT_COLLECTION = terminal.agent()


def child(kind):
    env, argv = dict(os.environ), [sys.executable, "-c", REPORT]
    if kind == "pythonpath":
        env["PYTHONPATH"] = os.getcwd()
    elif kind == "isolated":
        argv.insert(1, "-I")
    elif kind.startswith("path"):
        env = {{name: os.environ[name] for name in ("PATH", "SYSTEMROOT")
               if name in os.environ}}
        if kind == "path-and-name":
            env[terminal.TEST_RUN_PID_ENV] = os.environ[terminal.TEST_RUN_PID_ENV]
    done = subprocess.run(argv, env=env, capture_output=True, text=True, check=True)
    return json.loads(done.stdout)


# Each kind of child's report, this scope's own answer, and the names this scope's
# environment keeps: the run's (a wider fixture's) or the fence's (a test's).
def children():
    kept = set(KEPT) & set(os.environ) | {{terminal.TEST_RUN_PID_ENV}}
    return {{kind: child(kind) for kind in COPYING}}, terminal.agent(), kept


@pytest.fixture(scope="session")
def run_env():
    return dict(os.environ)


@pytest.fixture(scope="module")
def module_children():
    return children()


def test_the_run_and_its_children_hold_no_session_variable_and_ask_as_in_ci(
        run_env, module_children):
    # The run points a harness's homes under its own, as a test's fence does under the
    # test's: a session's value is gone from every scope.
    fenced = set(CLEARED) - set(HOMES)
    assert not set(run_env) & fenced, sorted(set(run_env) & fenced)
    for name in set(CLEARED) & set(HOMES) & set(run_env):
        assert os.path.commonpath([run_env[name], run_env["HOME"]]) == run_env["HOME"], name
    assert set(KEPT) - set(MOVED) <= set(run_env), sorted(set(KEPT) - set(run_env))
    assert not [name for name, given in MOVED.items() if run_env.get(name) == given]
    assert run_env[terminal.TEST_RUN_PID_ENV] == str(os.getpid())
    assert AT_COLLECTION is None
    for (seen, own, kept), cleared in ((module_children, fenced), (children(), fenced)):
        assert own is None, chain()
        for kind, copies in COPYING.items():
            names = set(seen[kind]["names"])
            assert not names & cleared, (kind, sorted(names & cleared))
            if copies:
                assert kept <= names, (kind, sorted(kept - names))
            assert seen[kind]["agent"] == ("claude" if kind == "path" else None), (
                kind, seen[kind]["chain"])


def test_no_real_module_locator_reaches_a_session_fixture_or_test(run_env):
    assert not set(run_env) & set(LOCATORS), sorted(set(run_env) & set(LOCATORS))
    assert not set(os.environ) & set(LOCATORS), sorted(set(os.environ) & set(LOCATORS))
"""

INPUT_PLUGIN = """\
import os

RUN_INPUT_ENV = ("MOXI_X_INPUT",)


def pytest_collection_finish(session):
    print("at collection:", os.environ.get("MOXI_X_INPUT"), os.environ.get("MOXI_X_OTHER"))
"""

#: A Python script that runs its arguments as a command and exits with its status.
START = """\
import subprocess, sys
sys.exit(subprocess.run(sys.argv[1:], timeout=300).returncode)
"""
#: The interpreter a macOS framework build's `bin/python3.x` starts, giving it this path
#: as its first argument in place of its own.
FRAMEWORK_PYTHON = re.compile(r"(.*/)?Python\.app/Contents/MacOS/Python")
FRAMEWORK = ("/Library/Frameworks/Python.framework/Versions/3.12/Resources/Python.app/"
             "Contents/MacOS/Python")


def stand_in_python() -> str:
    """The interpreter a stand-in harness runs on, so the first argument it is given is
    what the agent test reads: where this run's Python is a macOS framework build's
    `Python.app/Contents/MacOS/Python`, that program as this run's command line gives it;
    else `sys.executable`."""
    first = sys.orig_argv[0] if sys.orig_argv else ""
    return first if FRAMEWORK_PYTHON.fullmatch(first) else sys.executable


@pytest.mark.parametrize("first, framework", [(FRAMEWORK, True),
                                              ("/Users/ada/work/.venv/bin/python", False),
                                              ("python3", False)])
def test_a_stand_in_runs_on_a_framework_pythons_own_program(monkeypatch, first, framework):
    monkeypatch.setattr(sys, "orig_argv", [first, "-m", "pytest"])
    assert stand_in_python() == (FRAMEWORK if framework else sys.executable)


def under_claude(where: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """Run pytest in `where`, with `args`, below a Python process named `claude` (its
    first argument says so, as a harness sets its title), so the core's agent test finds
    a harness above the run here and in CI alike."""
    claude = os.path.join(os.path.dirname(sys.executable), "claude")
    return subprocess.run(
        [claude, "-c", START, sys.executable, "-mpytest", "-p", "no:cacheprovider",
         f"--basetemp={where / 'inner'}", *args],
        executable=stand_in_python(), cwd=where, env=dict(os.environ), capture_output=True,
        text=True, timeout=300)


def passed(done: subprocess.CompletedProcess[str], count: int) -> None:
    assert done.returncode == 0, done.stdout + done.stderr
    assert f" {count} passed" in done.stdout.splitlines()[-1], done.stdout


def test_a_run_clears_the_session_for_every_scope_and_child_and_keeps_its_inputs(
        pytester, monkeypatch, tmp_path):
    kept = {"MOXI_TEST_WORKERS": "2", "MOXI_STARTED_BY": "moxi-dev",
            "MOXI_HOME": str(tmp_path / "m"), "MOXI_COMMS_HOME": str(tmp_path / "c"),
            "MOXI_X_INPUT": "given", "MOXI_RUN_TAG": "check-7"}
    real_dir = tmp_path / "real"
    real_dir.mkdir()
    locators = {"MOXI_COMMS_STATE_HOME": str(real_dir / "state"),
                "MOXI_COMMS_RUNTIME_DIR": str(real_dir / "run"),
                "MOXI_FOO_BAR_HOME": str(real_dir / "foo-bar")}
    for path in locators.values():
        Path(path).mkdir()
    for name, value in {**SESSION_SOURCE, **kept, **locators}.items():
        if name != "NoDefaultCurrentDirectoryInExePath" or not testing.WINDOWS:
            monkeypatch.setenv(name, value)
    monkeypatch.setenv(testing.RUN_PID_ENV, "1")         # inherited, and named over
    cleared = sorted(set(SESSION_SOURCE) - {"MOXI_X_INPUT"})
    pytester.makeconftest('pytest_plugins = ["moxi_dev.testing"]\n')
    pytester.makepyfile(xinput=INPUT_PLUGIN)
    pytester.makepyfile(test_probe=RUN_PROBE.format(
        cleared=cleared, kept=sorted(kept), report=CHILD_REPORT, chain=CHAIN,
        homes=sorted(testing.HARNESS_HOMES),
        moved={name: kept[name] for name in ("MOXI_HOME", "MOXI_COMMS_HOME")},
        locators=sorted(locators)))
    done = under_claude(pytester.path, "-p", "xinput", "-s")
    passed(done, 2)
    assert "at collection: given None" in done.stdout


XDIST_PROBE = """\
import json, os, subprocess, sys
from moxi import terminal

REPORT = {report!r}


def test_a_workers_child_asks_as_in_ci(worker_id):
    assert worker_id != "master"
    assert os.environ["MOXI_REAL_PLACES"]
    done = subprocess.run([sys.executable, "-c", REPORT], env=dict(os.environ),
                          capture_output=True, text=True, check=True)
    assert "MOXI_REAL_PLACES" in json.loads(done.stdout)["names"]
    assert json.loads(done.stdout)["agent"] is None
    assert terminal.agent() is None


test_a_second_worker_too = test_a_workers_child_asks_as_in_ci
"""


def test_under_xdist_a_worker_and_its_child_ask_as_in_ci(pytester, monkeypatch):
    monkeypatch.setenv("CLAUDECODE", "1")
    pytester.makeconftest('pytest_plugins = ["moxi_dev.testing"]\n')
    pytester.makepyfile(test_probe=XDIST_PROBE.format(report=CHILD_REPORT))
    passed(under_claude(pytester.path, "-n", "2"), 2)


NO_KIT_PROBE = """\
import json, os, subprocess, sys

REPORT = {report!r}


def test_a_child_names_the_harness():
    done = subprocess.run([sys.executable, "-c", REPORT], env=dict(os.environ),
                          capture_output=True, text=True, check=True)
    report = json.loads(done.stdout)
    assert report["agent"] == "claude", report["chain"]
"""


def test_a_run_with_plugin_autoload_off_and_no_conftest_leaves_the_agent_test_as_it_is(
        tmp_path, monkeypatch):
    monkeypatch.setenv("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
    (tmp_path / "test_probe.py").write_text(NO_KIT_PROBE.format(report=CHILD_REPORT))
    passed(under_claude(tmp_path), 1)


def test_a_run_s_controller_names_itself_over_what_it_inherited(monkeypatch):
    monkeypatch.setenv(testing.RUN_PID_ENV, "1")
    assert testing.name_run() == str(os.getpid()) == os.environ[testing.RUN_PID_ENV]


def test_the_fence_keeps_the_run_s_name_and_the_core_reads_the_kit_s():
    from moxi import terminal

    assert testing.RUN_PID_ENV in testing.KEPT_ENV
    assert testing.REAL_PLACES_ENV in testing.KEPT_ENV
    assert testing.REAL_PLACES_ENV in testing.KEPT_MOXI_ENV
    assert terminal.TEST_RUN_PID_ENV == testing.RUN_PID_ENV
    assert os.environ[testing.RUN_PID_ENV].isdigit()


# --- a pytest run inside a test --------------------------------------------------------

@POSIX
def test_an_in_process_run_puts_the_outer_fence_back(pytester):
    pytester.makeconftest('pytest_plugins = ["moxi_dev.testing"]\n')
    pytester.makepyfile(test_inner=(
        "import os, tempfile\n"
        "def test_inner(tmp_path, fence):\n"
        "    (tmp_path / 'f').write_text('x')\n"
        "    assert tempfile.gettempdir() == str(fence.short)\n"))
    roots, short, session = testing._GUARD.roots, testing._GUARD.short, dict(testing._SESSION)
    start = len(testing._GUARD.breaches)
    with pytest.raises(FenceError):
        stray().write_text("x")                  # a refusal of the outer test's own
    result = pytester.runpytest("-p", "no:cacheprovider")
    result.assert_outcomes(passed=1)
    assert testing._GUARD.active and testing._GUARD.network
    assert (testing._GUARD.roots, testing._GUARD.short) == (roots, short)
    assert testing._SESSION == session
    assert len(testing._GUARD.breaches) == start + 1, "the outer refusal is still recorded"
    del testing._GUARD.breaches[start:]
    refused(lambda: stray().write_text("x"))


# --- the network -----------------------------------------------------------------------

@pytest.mark.parametrize("host", ["192.0.2.1", "8.8.8.8", "10.0.0.1"])
def test_a_connect_off_the_machine_fails(host):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        assert "not a loopback address" in refused(lambda: s.connect((host, 9)))
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as u:
        refused(lambda: u.sendto(b"x", (host, 9)))


@POSIX
def test_a_connect_to_a_socket_outside_the_tmp_fails():
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        refused(lambda: s.connect(f"/run/user/{os.getuid()}/moxi-dev-probe.sock"))
        refused(lambda: s.bind(str(stray())))


class _Echo(socketserver.BaseRequestHandler):
    def handle(self):
        self.request.sendall(self.request.recv(64))


def _loopbacks():
    hosts = ["127.0.0.1", "localhost"]
    if socket.has_ipv6:
        try:
            with socket.socket(socket.AF_INET6) as s:
                s.bind(("::1", 0))
            hosts.append("::1")
        except OSError:
            pass
    return hosts


@pytest.mark.parametrize("host", _loopbacks())
def test_a_loopback_connect_works(host):
    family = socket.AF_INET6 if ":" in host else socket.AF_INET

    class Server(socketserver.TCPServer):
        address_family = family
        allow_reuse_address = True

    bind = "::1" if family == socket.AF_INET6 else "127.0.0.1"
    with testing.served(lambda _: Server((bind, 0), _Echo)) as server:
        port = server.server_address[1]
        with socket.create_connection((host, port), timeout=5) as c:
            c.sendall(b"ping")
            assert c.recv(64) == b"ping"


# --- a run of its own: what fails, what passes ----------------------------------------

PROBES = '''
import os, pwd, socket, uuid
from pathlib import Path

import pytest

REAL_HOME = Path(pwd.getpwuid(os.getuid()).pw_dir)


def stray():
    return REAL_HOME / f".moxi-dev-fence-probe-{uuid.uuid4().hex}"


def test_writes_to_the_real_home():
    stray().write_text("x")


def test_swallows_the_refusal():
    try:
        stray().write_text("x")
    except OSError:
        pass


def test_connects_off_the_machine():
    with socket.create_connection(("192.0.2.1", 9), timeout=0.5):
        pass


@pytest.fixture
def leaky():
    yield
    try:
        stray().write_text("x")
    except OSError:
        pass


def test_a_fixture_writes_out_in_teardown(leaky):
    pass


def test_writes_in_its_tmp(tmp_path):
    (tmp_path / "f").write_text("x")


def test_sees_only_the_fenced_environment(fence):
    assert "OPENCODE_CONFIG_CONTENT" not in os.environ
    assert "MOXI_DEV_PROBE_SECRET" not in os.environ
    assert os.environ["HOME"] == str(fence.home)


@pytest.mark.live
def test_live():
    from moxi_dev import testing
    assert testing._GUARD.network is False
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        with pytest.raises(OSError) as caught:     # lifted: the kernel answers
            s.connect(f"/run/user/{os.getuid()}/moxi-dev-probe-{uuid.uuid4().hex}.sock")
        assert not isinstance(caught.value, testing.FenceError)


@pytest.mark.live
def test_live_still_fences_files():
    stray().write_text("x")
'''


@pytest.fixture
def probes(pytester, monkeypatch):
    monkeypatch.setenv("OPENCODE_CONFIG_CONTENT", "{}")
    monkeypatch.setenv("MOXI_DEV_PROBE_SECRET", "x")
    monkeypatch.delenv("MOXI_TEST_LIVE", raising=False)
    pytester.makeconftest('pytest_plugins = ["moxi_dev.testing"]\n')
    pytester.makepyfile(test_probes=PROBES)
    return pytester


@POSIX
def test_a_probe_run_fails_what_breaks_the_fence(probes):
    result = probes.runpytest_subprocess("-p", "no:cacheprovider", "-rA")
    result.assert_outcomes(failed=3, errors=1, passed=3, skipped=2)
    lines = set(result.outlines)
    for word, name in (("FAILED", "test_writes_to_the_real_home"),
                       ("FAILED", "test_swallows_the_refusal"),
                       ("FAILED", "test_connects_off_the_machine"),
                       ("ERROR", "test_a_fixture_writes_out_in_teardown"),
                       ("PASSED", "test_writes_in_its_tmp"),
                       ("PASSED", "test_sees_only_the_fenced_environment")):
        assert any(line.startswith(f"{word} test_probes.py::{name}") for line in lines), \
            (word, name)
    text = result.stdout.str()
    assert "the test fence refused, and the test went on" in text     # the swallowed one
    assert "outside the test's call" in text                         # the teardown one
    assert "not a loopback address" in text
    assert "a live test runs only with MOXI_TEST_LIVE=1" in text
    assert not list(real_home().glob(".moxi-dev-fence-probe-*"))


@POSIX
def test_a_live_probe_runs_with_the_word(probes, monkeypatch):
    monkeypatch.setenv("MOXI_TEST_LIVE", "1")
    result = probes.runpytest_subprocess("-p", "no:cacheprovider", "-k", "live")
    result.assert_outcomes(failed=1, passed=1, deselected=6)
    assert "test_live_still_fences_files" in result.stdout.str()


#: A child that imports what other packages' tests take from moxi-dev with each of its
#: requirements that neither the core nor the test tools bring made unimportable, as a
#: release test's fence (moxi-dev installed without its requirements) leaves them, and runs
#: the parts those tests run.
WITHOUT_REQUIREMENTS = """\
import sys
for name in ("deptry", "importlinter", "moxi_publishing", "moxi_secrets", "ruff"):
    sys.modules[name] = None
from moxi_dev import keep_sorted, machine_text, pronouns, testing
from moxi_dev.check import cpu_count
assert [hit.line for hit in keep_sorted.headings("README.md", "# 1. a\\n```\\n# 2. b\\n```\\n")] == [1]
assert machine_text.check_text("a.md", "plain text\\n") == []
assert cpu_count() >= 1
print("imported")
"""


def test_what_other_packages_tests_take_from_moxi_dev_imports_without_its_requirements():
    done = subprocess.run([sys.executable, "-c", WITHOUT_REQUIREMENTS], env=dict(os.environ),
                          capture_output=True, text=True, timeout=60)
    assert (done.returncode, done.stdout) == (0, "imported\n"), done.stderr


#: A child pytest run of the session variables test with moxi-ui made unimportable and its
#: plugin not loaded, as a venv with moxi-dev's dev group and no moxi-ui leaves it.
WITHOUT_UI = """\
import sys
sys.modules["moxi_ui"] = None
import pytest
sys.exit(pytest.main(["-p", "no:moxi_ui", "-p", "no:cacheprovider", "-q", "-rs",
                      sys.argv[1] + "::test_every_module_s_session_variables_are_cleared"
                      "_and_no_plugin_keeps_one"]))
"""


def test_the_session_variables_test_skips_without_moxi_ui():
    done = subprocess.run([sys.executable, "-c", WITHOUT_UI, __file__], env=dict(os.environ),
                          cwd=Path(__file__).parents[1], capture_output=True, text=True,
                          timeout=120)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "1 skipped" in done.stdout, done.stdout
