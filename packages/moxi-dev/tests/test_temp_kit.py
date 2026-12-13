"""The kit's temp files: a top-level run chooses, records, cleans up and sweeps, and a
run nested in a test does none of it.

A top-level row starts a real child pytest with `MOXI_TEST_FENCED` taken out of its
environment and no `--basetemp`; the conftest it gets points `moxi_dev.temp` at a fake
machine under the test's tmp before the kit's configure, so it never sees a real root."""

from __future__ import annotations

import json
import os
import re
import stat
import subprocess
import sys
import time
from collections.abc import Mapping
from pathlib import Path

import pytest

from moxi_dev import temp, testing
from moxi_dev.temp import FENCED_ENV, TEMP_ENV, TEMPROOT_ENV
from moxi_dev.testing import DURATIONS_ENV

LINUX = sys.platform.startswith("linux")


def _playwright_browsers(env: Mapping[str, str], platform: str) -> str:
    """Playwright's browser directory before the test fence moves account folders."""
    if given := env.get("PLAYWRIGHT_BROWSERS_PATH"):
        return given
    if platform == "darwin":
        root = Path(env.get("HOME") or Path.home()) / "Library" / "Caches"
    elif platform == "win32":
        root = Path(env.get("LOCALAPPDATA")
                    or Path(env.get("USERPROFILE") or Path.home()) / "AppData" / "Local")
    else:
        root = Path(env.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    return str(root / "ms-playwright")


BROWSERS = _playwright_browsers(os.environ, sys.platform)


def _marked_work_ancestor(path: Path, *, stop: Path | None = None) -> Path | None:
    """The nearest real ancestor with a regular work marker before `stop`, if any."""
    current = Path(os.path.realpath(path))
    boundary = Path(os.path.realpath(stop)) if stop is not None else None
    while True:
        try:
            if stat.S_ISREG(os.lstat(current / "moxi-work.marker").st_mode):
                return current
        except OSError:
            pass
        if current == boundary:
            return None
        parent = current.parent
        if parent == current:
            return None
        current = parent


def _process_temp_env(path: Path) -> dict[str, str]:
    return {"TEMP" if os.name == "nt" else "TMPDIR": str(path)}


@pytest.mark.parametrize("depth", [0, 2])
def test_the_marked_work_predicate_finds_a_regular_marker(tmp_path, depth):
    work = tmp_path / "work"
    work.mkdir()
    (work / "moxi-work.marker").write_text("marker")
    given = work.joinpath(*(["one", "two"][:depth]))
    given.mkdir(parents=True, exist_ok=True)

    assert testing._inside_marked_work(_process_temp_env(given))


@pytest.mark.parametrize("marker_kind", ["directory", "sibling"])
def test_the_marked_work_predicate_ignores_a_non_file_marker(
        tmp_path, marker_kind):
    work = tmp_path / "work"
    given = work / "tmp"
    given.mkdir(parents=True)
    marker_parent = work if marker_kind == "directory" else tmp_path / "sibling"
    marker_parent.mkdir(exist_ok=True)
    (marker_parent / "moxi-work.marker").mkdir()

    assert not testing._inside_marked_work(_process_temp_env(given))


def test_the_marked_work_predicate_ignores_a_link_marker(tmp_path, needs_symlinks):
    work = tmp_path / "work"
    given = work / "tmp"
    given.mkdir(parents=True)
    target = tmp_path / "marker-target"
    target.write_text("marker")
    (work / "moxi-work.marker").symlink_to(target)

    assert not testing._inside_marked_work(_process_temp_env(given))


def test_the_marked_work_predicate_rejects_an_unset_temp():
    assert not testing._inside_marked_work({})


class FakeMachine:
    """Roots and /proc files under `base`, and the conftest that points a run at them."""

    def __init__(self, base: Path) -> None:
        self.base = base
        self.disk = base / "disk"
        self.ram = base / "shm"
        self.system = base / "systmp"
        for path in (self.disk, self.ram, self.system):
            path.mkdir(parents=True)
        proc = base / "proc"
        proc.mkdir()
        lines = ["1 0 0:1 / / rw - ext4 ext4 rw",
                 f"2 1 0:2 / {os.path.realpath(self.disk)} rw - ext4 ext4 rw",
                 f"3 1 0:3 / {os.path.realpath(self.ram)} rw - tmpfs tmpfs rw",
                 f"4 1 0:4 / {os.path.realpath(self.system)} rw - ext4 ext4 rw"]
        (proc / "mountinfo").write_text("\n".join(lines) + "\n")
        (proc / "meminfo").write_text("MemAvailable: 33554432 kB\n")
        (proc / "cgroup").write_text("0::/\n")
        (base / "cgroup").mkdir()
        self.places = temp.Places(platform="linux", disk_root=str(self.disk),
                                  ram_root=str(self.ram), system_temp=str(self.system),
                                  mountinfo=str(proc / "mountinfo"),
                                  meminfo=str(proc / "meminfo"), cgroup=str(proc / "cgroup"),
                                  cgroup_root=str(base / "cgroup"))

    def conftest(self) -> str:
        where = {key: value for key, value in vars(self.places).items() if key != "statvfs"}
        return (f"import os, stat\n"
                f"from pathlib import Path\n"
                f"from moxi_dev import temp, testing\n"
                f"temp.use_places(temp.Places(**{where!r}))\n"
                f"_FAKE_ROOT = Path({str(self.base)!r})\n"
                f"def _inside_fake_machine_work(env):\n"
                f"    name = 'TEMP' if os.name == 'nt' else 'TMPDIR'\n"
                f"    value = env.get(name) or (env.get('TMP') if os.name == 'nt' else None)\n"
                f"    if not value:\n"
                f"        return False\n"
                f"    current = Path(os.path.realpath(value))\n"
                f"    while current.is_relative_to(_FAKE_ROOT):\n"
                f"        try:\n"
                f"            if stat.S_ISREG(os.lstat(current / 'moxi-work.marker').st_mode):\n"
                f"                return True\n"
                f"        except OSError:\n"
                f"            pass\n"
                f"        current = current.parent\n"
                f"    return False\n"
                f"testing._inside_marked_work = _inside_fake_machine_work\n"
                f"pytest_plugins = ['moxi_dev.testing']\n")

    def leftover(self, root: Path, name: str = "mx-old000") -> Path:
        """A directory a killed run left: the kit's record beside it, free, and old."""
        path = root / name
        path.mkdir()
        (path / "data").write_bytes(b"x" * 8192)
        temp.record_of(path).write_text(json.dumps({"kit": "moxi-dev", "pid": 1,
                                                    "made": "2026-01-01T00:00:00Z"}))
        past = time.time() - temp.SWEEP_MIN_AGE_S - 60
        os.utime(path, (past, past))
        return path

    def contents(self, root: Path) -> list[str]:
        return sorted(os.listdir(root))


@pytest.fixture
def machine(tmp_path: Path) -> FakeMachine:
    return FakeMachine(tmp_path / "machine")


@pytest.fixture
def top_level_run(pytester: pytest.Pytester, machine: FakeMachine,
                  monkeypatch: pytest.MonkeyPatch):
    """Run a real child pytest as a top-level run, in the fake machine."""
    pytester.makeconftest(machine.conftest())
    monkeypatch.delenv(FENCED_ENV, raising=False)
    monkeypatch.delenv(TEMPROOT_ENV, raising=False)

    def run(*args: str, setting: str | None = None) -> pytest.RunResult:
        if setting is None:
            monkeypatch.delenv(TEMP_ENV, raising=False)
        else:
            monkeypatch.setenv(TEMP_ENV, setting)
        return pytester.run(sys.executable, "-m", "pytest", "-p", "no:cacheprovider",
                            "-p", "no:randomly", "-rA", *args, timeout=180)

    return run


#: Tests the child runs: one passes and one fails, each writing in its tmp_path; then
#: the third looks at what is left of them while the run still goes, and at the short
#: process dir its own short directory sits in, inside the run's short directory.
CHILD_TESTS = '''
import os, re
from pathlib import Path

def test_a_passes(tmp_path):
    (tmp_path / "f").write_text("x")

def test_b_fails(tmp_path):
    (tmp_path / "f").write_text("x")
    assert False, "on purpose"

def test_c_looks(tmp_path, fence):
    parent = tmp_path.parent
    print("BASETEMP", parent.parent if parent.name.startswith("popen-gw") else parent)
    in_memory = os.environ.get("CHILD_EXPECTS") == "ram"
    passed = list(Path(parent.parent).rglob("test_a_passes0"))
    failed = list(Path(parent.parent).rglob("test_b_fails0"))
    if in_memory:
        assert not passed and failed
    process_dir = Path(fence.short).parent.parent
    assert re.fullmatch(r"mx-[a-z0-9_]{6}", process_dir.name), process_dir
    assert (process_dir.parent / (process_dir.name + ".mx-owner")).is_file()
    print("PROCESS_DIR", process_dir)
'''


def _child_tests(pytester: pytest.Pytester, expects: str) -> None:
    pytester.makepyfile(test_child=CHILD_TESTS.replace(
        'os.environ.get("CHILD_EXPECTS")', repr(expects)))


def _printed(result: pytest.RunResult, key: str) -> list[Path]:
    return [Path(line.split(key, 1)[1].strip()) for line in result.outlines
            if f"{key} " in line]


BROWSER_FIXTURE_TESTS = r'''
import json, os, subprocess, sys, tempfile
from pathlib import Path
import pytest
from moxi_dev import temp as moxi_temp

PRIMARY = PRIMARY_NAME
EXPECT_MOVE = EXPECTED_MOVE
NAMES = ("TMPDIR", "TEMP", "TMP")

def snapshot():
    code = ("import json, os; names = ('TMPDIR', 'TEMP', 'TMP'); "
            "print(json.dumps({name: os.environ.get(name) for name in names}))")
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                          check=True)
    return json.loads(done.stdout)

def fresh_system_temp():
    saved = tempfile.tempdir
    tempfile.tempdir = None
    try:
        return moxi_temp.real_places().system_temp
    finally:
        tempfile.tempdir = saved

@pytest.fixture(scope="session")
def run_start():
    return {"env": {name: os.environ.get(name) for name in NAMES},
            "tempfile": tempfile.gettempdir()}

@pytest.fixture(scope="session")
def ui_browser(run_start):
    seen = snapshot()
    Path(seen[PRIMARY], "browser-left").write_text("left")
    yield seen

@pytest.fixture(scope="session")
def another_fixture(ui_browser, run_start):
    return {"child": snapshot(), "process": {name: os.environ.get(name) for name in NAMES},
            "system_temp": fresh_system_temp(), "tempfile": tempfile.gettempdir()}

def test_only_the_browser_fixture_moves(ui_browser, another_fixture, run_start, fence):
    browser_dir = Path(ui_browser[PRIMARY])
    print("BROWSER_DIR", browser_dir)
    if EXPECT_MOVE:
        assert browser_dir.name.startswith("mx-")
        assert another_fixture["tempfile"] != str(browser_dir)
    else:
        assert another_fixture["tempfile"] == str(browser_dir)
    assert another_fixture["child"] == run_start["env"]
    assert another_fixture["process"] == run_start["env"]
    assert snapshot() == {name: os.environ.get(name) for name in NAMES}
    assert another_fixture["tempfile"] == run_start["tempfile"]
    assert another_fixture["system_temp"] == run_start["tempfile"]
'''


def _browser_fixture_tests(pytester: pytest.Pytester, *, moved: bool = True) -> None:
    primary = "TEMP" if os.name == "nt" else "TMPDIR"
    body = BROWSER_FIXTURE_TESTS.replace("PRIMARY_NAME", repr(primary))
    pytester.makepyfile(test_browser=body.replace("EXPECTED_MOVE", repr(moved)))


@pytest.mark.parametrize(("platform", "env", "expected"), [
    ("linux", {"XDG_CACHE_HOME": "/cache"}, "/cache/ms-playwright"),
    ("darwin", {"HOME": "/account"}, "/account/Library/Caches/ms-playwright"),
    ("win32", {"LOCALAPPDATA": "C:/Users/ann/AppData/Local"},
     "C:/Users/ann/AppData/Local/ms-playwright"),
])
def test_playwrights_default_browser_dir_is_platform_specific(platform, env, expected):
    assert Path(_playwright_browsers(env, platform)) == Path(expected)


@pytest.mark.parametrize("starting", ["set", "unset"])
def test_only_ui_browsers_setup_gets_the_owned_temp(pytester, machine, top_level_run,
                                                     monkeypatch, starting):
    primary = "TEMP" if os.name == "nt" else "TMPDIR"
    if starting == "set":
        monkeypatch.setenv(primary, str(machine.system))
        if os.name == "nt":
            monkeypatch.setenv("TMP", str(machine.system))
    else:
        monkeypatch.delenv(primary, raising=False)
        if os.name == "nt":
            monkeypatch.delenv("TMP", raising=False)
    _browser_fixture_tests(pytester)

    result = top_level_run()

    result.assert_outcomes(passed=1)
    (browser_dir,) = _printed(result, "BROWSER_DIR")
    assert browser_dir.parent == machine.disk
    assert not browser_dir.exists() and not temp.record_of(browser_dir).exists()


@pytest.mark.parametrize("depth", [0, 2])
def test_a_marked_work_temp_keeps_the_browser_inside_it(pytester, machine, top_level_run,
                                                        monkeypatch, depth):
    primary = "TEMP" if os.name == "nt" else "TMPDIR"
    work = machine.system / "moxi-work" / "run"
    work.mkdir(parents=True)
    (work / "moxi-work.marker").write_text("tool=moxi remote run\njob=test\n")
    given = work.joinpath(*(["one", "two"][:depth]))
    given.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv(primary, str(given))
    if os.name == "nt":
        monkeypatch.setenv("TMP", str(given))
        monkeypatch.setenv("TMPDIR", str(given))
    assert os.environ.get(primary) == str(given)
    _browser_fixture_tests(pytester, moved=False)

    result = top_level_run(setting="ram")

    result.assert_outcomes(passed=1)
    assert _printed(result, "BROWSER_DIR") == [given]
    assert machine.contents(machine.disk) == []


def test_the_wrapper_keeps_a_marked_runs_temp(pytester, machine, top_level_run,
                                               monkeypatch):
    primary = "TEMP" if os.name == "nt" else "TMPDIR"
    work = machine.system / "moxi-work" / "run"
    given = work / "tmp"
    given.mkdir(parents=True)
    (work / "moxi-work.marker").write_text("tool=moxi remote run\njob=test\n")
    monkeypatch.setenv(primary, str(given))
    if os.name == "nt":
        monkeypatch.setenv("TMP", str(given))
        monkeypatch.setenv("TMPDIR", str(given))
    _browser_fixture_tests(pytester, moved=False)

    result = top_level_run()

    result.assert_outcomes(passed=1)
    assert _printed(result, "BROWSER_DIR") == [given]
    assert (given / "browser-left").is_file()


@pytest.mark.parametrize("marker_kind", ["dir", "sibling"])
def test_a_non_file_or_sibling_marker_does_not_claim_the_browser_temp(
        pytester, machine, top_level_run, monkeypatch, marker_kind):
    primary = "TEMP" if os.name == "nt" else "TMPDIR"
    work = machine.system / "moxi-work" / "run"
    given = work / "one"
    given.mkdir(parents=True)
    marker_parent = work if marker_kind == "dir" else work.with_name("sibling")
    marker_parent.mkdir(parents=True, exist_ok=True)
    marker = marker_parent / "moxi-work.marker"
    marker.mkdir() if marker_kind == "dir" else marker.write_text("marker")
    monkeypatch.setenv(primary, str(given))
    if os.name == "nt":
        monkeypatch.setenv("TMP", str(given))
    _browser_fixture_tests(pytester)

    result = top_level_run(setting="ram")

    result.assert_outcomes(passed=1)
    (browser_dir,) = _printed(result, "BROWSER_DIR")
    assert browser_dir.parent == machine.disk and not browser_dir.exists()


def test_a_link_marker_does_not_claim_the_browser_temp(pytester, machine, top_level_run,
                                                        monkeypatch, needs_symlinks):
    primary = "TEMP" if os.name == "nt" else "TMPDIR"
    work = machine.system / "moxi-work" / "run"
    given = work / "one"
    given.mkdir(parents=True)
    target = machine.base / "marker-target"
    target.write_text("marker")
    (work / "moxi-work.marker").symlink_to(target)
    monkeypatch.setenv(primary, str(given))
    if os.name == "nt":
        monkeypatch.setenv("TMP", str(given))
    _browser_fixture_tests(pytester)

    result = top_level_run(setting="ram")

    result.assert_outcomes(passed=1)
    (browser_dir,) = _printed(result, "BROWSER_DIR")
    assert browser_dir.parent == machine.disk and not browser_dir.exists()


RAISING_BROWSER_TEST = '''
import os
import pytest

PRIMARY = PRIMARY_NAME

@pytest.fixture(scope="session")
def ui_browser():
    print("BROWSER_DIR", os.environ[PRIMARY], flush=True)
    raise RuntimeError("setup failed on purpose")

def test_setup(ui_browser):
    pass
'''


def test_a_raising_browser_setup_restores_the_env(pytester, machine, top_level_run,
                                                  monkeypatch):
    primary = "TEMP" if os.name == "nt" else "TMPDIR"
    monkeypatch.setenv(primary, str(machine.system))
    if os.name == "nt":
        monkeypatch.setenv("TMP", str(machine.system))
    pytester.makeconftest(machine.conftest() + f'''\nimport os\ndef pytest_sessionfinish(session, exitstatus):\n    print("AFTER_RAISE", os.environ.get({primary!r}), flush=True)\n''')
    pytester.makepyfile(test_browser=RAISING_BROWSER_TEST.replace(
        "PRIMARY_NAME", repr(primary)))

    result = top_level_run(setting="ram")

    result.assert_outcomes(errors=1)
    assert any(f"AFTER_RAISE {machine.system}" in line for line in result.outlines)
    (browser_dir,) = _printed(result, "BROWSER_DIR")
    assert browser_dir.parent == machine.disk
    assert not browser_dir.exists() and not temp.record_of(browser_dir).exists()


HANGING_BROWSER_TEST = '''
import os, time
import pytest

PRIMARY = PRIMARY_NAME

@pytest.fixture(scope="session")
def ui_browser():
    print("BROWSER_DIR", os.environ[PRIMARY], flush=True)
    return object()

def test_hangs(ui_browser):
    time.sleep(600)
'''


def test_a_killed_run_s_browser_dir_goes_at_the_next_sweep(
        pytester, machine, top_level_run, monkeypatch):
    primary = "TEMP" if os.name == "nt" else "TMPDIR"
    pytester.makeconftest(machine.conftest())
    pytester.makepyfile(test_browser=HANGING_BROWSER_TEST.replace(
        "PRIMARY_NAME", repr(primary)))
    monkeypatch.delenv(FENCED_ENV, raising=False)
    monkeypatch.delenv(TEMPROOT_ENV, raising=False)
    assert _marked_work_ancestor(machine.system, stop=machine.base) is None
    env = {**os.environ, TEMP_ENV: "ram",
           "TEMP": str(machine.system), "TMP": str(machine.system),
           "TMPDIR": str(machine.system)}
    child = subprocess.Popen(
        [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-p", "no:randomly",
         "-s", str(pytester.path)], cwd=pytester.path, env=env, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, text=True)
    browser_dir = None
    try:
        while browser_dir is None:
            line = child.stdout.readline()
            assert line, "the child ended before its browser fixture started"
            if "BROWSER_DIR " in line:
                browser_dir = Path(line.split("BROWSER_DIR ", 1)[1].strip())
    finally:
        child.kill()
        child.communicate(timeout=60)
    assert browser_dir.parent == machine.disk
    assert browser_dir.is_dir() and temp.record_of(browser_dir).is_file()
    past = time.time() - temp.SWEEP_MIN_AGE_S - 30
    os.utime(browser_dir, (past, past))
    pytester.makepyfile(test_browser="def test_one():\n    pass\n")

    result = top_level_run(setting="ram")

    result.assert_outcomes(passed=1)
    assert not browser_dir.exists() and not temp.record_of(browser_dir).exists()


REAL_BROWSER_TEST = r'''
import json, os
from pathlib import Path
import pytest
from moxi_ui import testing as ui_testing

BROWSER_ROOT = os.environ["BROWSER_ROOT"]

def playwright_dirs(root):
    return sorted(str(path) for path in Path(root).rglob("playwright-*") if path.is_dir())

def test_the_driver_keeps_its_temp_in_the_given_root(ui_browser, request):
    context = ui_browser.new_context()
    context.tracing.start(screenshots=True, snapshots=True, sources=True)
    page = context.new_page()
    page.set_content("<p>temp</p>")
    page.screenshot()
    before = playwright_dirs(BROWSER_ROOT)
    print("PLAYWRIGHT_BEFORE", json.dumps(before), flush=True)
    assert before
    request.config.stash[ui_testing._DRIVER].end("the browser temp test")
    after = playwright_dirs(BROWSER_ROOT)
    print("PLAYWRIGHT_AFTER", json.dumps(after), flush=True)
    assert after
'''

BROWSER_PATH_HOOK = r'''
import os
import pytest

_BROWSERS = os.environ["PLAYWRIGHT_BROWSERS_PATH"]

@pytest.hookimpl(wrapper=True, tryfirst=True)
def pytest_fixture_setup(fixturedef, request):
    if fixturedef.argname != "ui_browser":
        return (yield)
    before = os.environ.get("PLAYWRIGHT_BROWSERS_PATH")
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = _BROWSERS
    try:
        return (yield)
    finally:
        if before is None:
            os.environ.pop("PLAYWRIGHT_BROWSERS_PATH", None)
        else:
            os.environ["PLAYWRIGHT_BROWSERS_PATH"] = before
'''


def _json_line(result: pytest.RunResult, key: str) -> list[str]:
    line = next(line for line in result.outlines if key in line)
    return json.loads(line.split(key, 1)[1].strip())


@pytest.mark.browser
@pytest.mark.parametrize("marked", [False, True], ids=["owned", "marked-work"])
def test_a_real_browsers_killed_driver_leaves_temp_only_in_the_owned_place(
        pytester, machine, top_level_run, monkeypatch, marked):
    primary = "TEMP" if os.name == "nt" else "TMPDIR"
    if marked:
        browser_root = machine.system / "moxi-work" / "run" / "tmp"
        browser_root.mkdir(parents=True)
        (browser_root.parent / "moxi-work.marker").write_text(
            "tool=moxi remote run\njob=test\n")
    else:
        browser_root = machine.disk
    monkeypatch.setenv("PLAYWRIGHT_BROWSERS_PATH", BROWSERS)
    given = browser_root if marked else machine.system
    monkeypatch.setenv(primary, str(given))
    if os.name == "nt":
        monkeypatch.setenv("TMP", str(given))
        monkeypatch.setenv("TMPDIR", str(given))
    monkeypatch.setenv("BROWSER_ROOT", str(browser_root))
    pytester.makeconftest(machine.conftest() + BROWSER_PATH_HOOK)
    pytester.makepyfile(test_browser=REAL_BROWSER_TEST)

    result = top_level_run(setting="ram")

    result.assert_outcomes(passed=1)
    before = [Path(path) for path in _json_line(result, "PLAYWRIGHT_BEFORE")]
    after = [Path(path) for path in _json_line(result, "PLAYWRIGHT_AFTER")]
    assert before and after
    if marked:
        assert all(path.is_relative_to(browser_root) for path in [*before, *after])
    else:
        assert all(path.parent.parent == machine.disk for path in before)
        assert machine.contents(machine.disk) == []
    assert not list(machine.system.glob("playwright-*"))


@pytest.mark.parametrize("workers", [[], ["-n", "2", "--dist", "loadfile"]], ids=["serial", "xdist"])
def test_a_memory_run_removes_its_temp(pytester, machine, top_level_run, workers):
    _child_tests(pytester, "ram")
    result = top_level_run(*workers, setting="ram")
    result.assert_outcomes(passed=2, failed=1)
    assert any(line == f"moxi-dev temp: ram, {machine.ram}; removed when the run ends, "
               "failed tests' files and browser traces included (MOXI_TEST_TEMP=disk "
               "keeps them)" for line in result.outlines), result.outlines[:8]
    basetemps = _printed(result, "BASETEMP")
    assert basetemps and all(path.is_relative_to(machine.ram) for path in basetemps)
    for path in basetemps:
        assert not path.exists() and not temp.record_of(path).exists()
    process_dirs = _printed(result, "PROCESS_DIR")
    assert process_dirs and all(path.parent == machine.ram for path in process_dirs)
    assert machine.contents(machine.ram) == []          # nothing of the run is left


def test_a_disk_run_keeps_pytests_retention(pytester, machine, top_level_run,
                                            monkeypatch, tmp_path):
    _child_tests(pytester, "disk")
    durations = tmp_path / "durations.json"
    monkeypatch.setenv(DURATIONS_ENV, str(durations))
    result = top_level_run()
    result.assert_outcomes(passed=2, failed=1)
    assert f"moxi-dev temp: disk, {machine.disk} (the default; MOXI_TEST_TEMP=ram keeps " \
           "it in memory)" in result.outlines
    (basetemp,) = _printed(result, "BASETEMP")
    assert basetemp.parent.parent == machine.disk
    assert (basetemp / "test_a_passes0" / "f").exists()          # pytest's retention
    assert not temp.record_of(basetemp).exists()                  # no record on disk
    (process_dir,) = _printed(result, "PROCESS_DIR")
    assert process_dir.parent == machine.disk
    assert not process_dir.exists() and not temp.record_of(process_dir).exists()
    assert machine.contents(machine.ram) == []
    chosen = json.loads(durations.read_text())["temp"]
    assert (chosen["mode"], chosen["root"], chosen["is_in_memory"]) == (
        "disk", str(machine.disk), False)


def test_a_top_level_run_sweeps_at_its_start(pytester, machine, top_level_run):
    gone = machine.leftover(machine.ram)
    kept = machine.disk / "mx-norec0"                  # no record: never the sweep's
    kept.mkdir()
    pytester.makepyfile(test_one="def test_one():\n    pass\n")
    result = top_level_run("-n", "2")
    result.assert_outcomes(passed=1)
    assert not gone.exists() and not temp.record_of(gone).exists()
    assert kept.is_dir()
    removed = [line for line in result.outlines if "left by runs" in line]
    assert len(removed) == 1                           # the controller swept; no worker
    assert re.fullmatch(r"moxi-dev temp: removed 1 test temp dir \([0-9]+ KiB\) left by "
                        r"runs that ended without cleaning up", removed[0])


def test_a_bad_setting_stops_the_run(pytester, machine, top_level_run):
    pytester.makepyfile(test_one="def test_one():\n    pass\n")
    result = top_level_run(setting="RAM")
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    assert "MOXI_TEST_TEMP must be disk or ram; it is 'RAM'" in result.stderr.str()


def test_a_basetemp_run_is_left_to_pytest(pytester, machine, top_level_run):
    leftover = machine.leftover(machine.ram)
    pytester.makepyfile(test_one="def test_one():\n    pass\n")
    base = machine.base / "given"
    result = top_level_run(f"--basetemp={base}", setting="ram")
    result.assert_outcomes(passed=1)
    assert f"moxi-dev temp: --basetemp {base}, left to pytest" in result.outlines
    assert leftover.is_dir()                           # no sweep
    assert base.is_dir()                               # nothing of pytest's removed


def test_a_shared_basetemp_stops_before_pytest_deletes_it(pytester, machine,
                                                          top_level_run):
    sentinel = machine.system / "another-run" / "sentinel"
    sentinel.parent.mkdir()
    sentinel.write_text("still here")
    pytester.makepyfile(test_one="def test_one():\n    pass\n")
    result = top_level_run(f"--basetemp={machine.system}")
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    assert f"--basetemp {machine.system} is the shared temp root" in result.stderr.str()
    assert sentinel.read_text() == "still here"


# --- nested runs -------------------------------------------------------------------------

NESTED_TESTS = '''
import os
from pathlib import Path
import pytest
from moxi_dev import testing

PRIMARY = PRIMARY_NAME

@pytest.fixture(scope="session")
def ui_browser():
    return os.environ.get(PRIMARY)

def test_short_dirs_go_in_the_outer_tests(fence, ui_browser):
    # An in-process run uses the outer test's short directory. A subprocess adds its
    # own run directory beneath it. Compare filesystem identity for resolved aliases.
    browser_dir = Path(ui_browser)
    assert os.path.samefile(browser_dir if DEPTH == 0 else browser_dir.parent,
                            Path(OUTER_TEMP))
    assert os.path.samefile(Path(fence.short).parents[DEPTH], Path(OUTER))
    with testing.short_dir() as where:
        assert os.path.samefile(where.parent, Path(fence.short))
'''


@pytest.mark.parametrize("how", ["in_process", "subprocess"])
def test_a_nested_run_chooses_records_and_sweeps_nothing(pytester, machine, monkeypatch,
                                                         fence, how):
    monkeypatch.setattr(temp, "_PLACES", None)         # whatever the conftest sets goes
    leftover = machine.leftover(machine.ram)
    before = {root: machine.contents(root) for root in (machine.disk, machine.ram)}
    pytester.makeconftest(machine.conftest())
    primary = "TEMP" if os.name == "nt" else "TMPDIR"
    body = NESTED_TESTS.replace("PRIMARY_NAME", repr(primary))
    body = body.replace("OUTER_TEMP", repr(os.environ.get(primary)))
    body = body.replace("OUTER", repr(str(fence.short)))
    pytester.makepyfile(test_nested=body.replace(
        "DEPTH", "0" if how == "in_process" else "1"))
    monkeypatch.setenv(TEMP_ENV, "ram")
    run = pytester.runpytest if how == "in_process" else pytester.runpytest_subprocess
    result = run("-p", "no:cacheprovider")
    result.assert_outcomes(passed=1)
    assert "moxi-dev temp: nested in a test; left to the outer run" in result.outlines
    assert leftover.is_dir() and temp.record_of(leftover).exists()
    assert {root: machine.contents(root) for root in before} == before
    assert [name for name in os.listdir(fence.short)
            if name.endswith(temp.RECORD_SUFFIX)] == []


# --- live: real roots --------------------------------------------------------------------

LIVE_TESTS = '''
import os, sys, time
from pathlib import Path

def test_shows_its_dirs(tmp_path, fence):
    parent = tmp_path.parent
    base = parent.parent if parent.name.startswith("popen-gw") else parent
    print("BASETEMP", base, flush=True)
    print("PROCESS_DIR", Path(fence.short).parent.parent, flush=True)
    if os.environ.get("LIVE_HANG"):
        time.sleep(600)
'''


def _live_child(pytester: pytest.Pytester, setting: str, *,
                hang: bool = False) -> subprocess.Popen:
    """A real top-level run: no MOXI_TEST_FENCED, no --basetemp, the real roots."""
    pytester.makeconftest("pytest_plugins = ['moxi_dev.testing']\n")
    pytester.makepyfile(test_live_child=LIVE_TESTS)
    env = {key: value for key, value in os.environ.items()
           if key not in (FENCED_ENV, TEMPROOT_ENV)}
    env[TEMP_ENV] = setting
    if hang:
        env["LIVE_HANG"] = "1"
    return subprocess.Popen([sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-s",
                             str(pytester.path)], cwd=pytester.path, env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)


def _read_dirs(child: subprocess.Popen) -> tuple[Path, Path, list[str]]:
    lines: list[str] = []
    found: dict[str, Path] = {}
    while len(found) < 2:
        line = child.stdout.readline()
        if not line:
            break
        lines.append(line.rstrip("\n"))
        for key in ("BASETEMP", "PROCESS_DIR"):
            if f"{key} " in line:                  # after pytest's progress, under -s
                found[key] = Path(line.split(f"{key} ", 1)[1].strip())
    assert len(found) == 2, "\n".join(lines)
    return found["BASETEMP"], found["PROCESS_DIR"], lines


def _ram_or_skip(lines: list[str]) -> None:
    header = next((line for line in lines if line.startswith("moxi-dev temp: ")), "")
    if not header.startswith("moxi-dev temp: ram, /dev/shm"):
        pytest.skip(f"this machine can't run in RAM now: {header}")


@pytest.mark.live
@pytest.mark.skipif(not LINUX, reason="uses Linux's live RAM temp root")
def test_live_a_ram_run_uses_shm_and_leaves_nothing(pytester):
    child = _live_child(pytester, "ram")
    basetemp, process_dir, lines = _read_dirs(child)
    rest, _ = child.communicate(timeout=120)
    _ram_or_skip(lines)
    assert child.returncode == 0, "\n".join(lines) + rest
    assert basetemp.is_relative_to("/dev/shm") and process_dir.parent == Path("/dev/shm")
    for path in (basetemp, process_dir):
        assert not path.exists() and not temp.record_of(path).exists()


@pytest.mark.live
@pytest.mark.skipif(not LINUX, reason="uses Linux's live RAM temp root")
def test_live_a_killed_run_is_swept_by_the_next(pytester):
    child = _live_child(pytester, "ram", hang=True)
    try:
        basetemp, process_dir, lines = _read_dirs(child)
        _ram_or_skip(lines)
    finally:
        child.kill()
        child.communicate(timeout=60)
    for path in (basetemp, process_dir):
        assert path.is_dir() and temp.record_of(path).is_file()
    time.sleep(temp.SWEEP_MIN_AGE_S + 2)           # the sweep's floor on a dir's age
    after = _live_child(pytester, "ram")
    out, _ = after.communicate(timeout=120)
    assert after.returncode == 0, out
    assert "left by runs that ended without cleaning up" in out
    for path in (basetemp, process_dir):
        assert not path.exists() and not temp.record_of(path).exists()


@pytest.mark.live
@pytest.mark.skipif(not LINUX, reason="uses Linux's live disk temp root")
def test_live_a_disk_runs_short_dirs_are_in_var_tmp_and_go(pytester):
    child = _live_child(pytester, "disk")
    _, process_dir, lines = _read_dirs(child)
    rest, _ = child.communicate(timeout=120)
    assert child.returncode == 0, "\n".join(lines) + rest
    assert process_dir.parent == Path("/var/tmp")
    assert not process_dir.exists() and not temp.record_of(process_dir).exists()
