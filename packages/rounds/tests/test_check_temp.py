"""The temp folder each check command gets (`check_temp`): two commands at once leave each
other's temp trees alone, a folder goes or is kept at its command's end, what a killed or
a detached command left is swept, and the folder sits in the first place short enough for
a test's Unix socket and outside Moxi's own folders. The commands are real processes, two
of them stock pytest runs of a project that never loads Moxi's test kit. Every place is in
the test's own folders."""

from __future__ import annotations

import json
import os
import socket
import stat
import subprocess
import sys
import tempfile
import textwrap
import threading
from pathlib import Path

import pytest
from moxi import files
from moxi import paths as core_paths
from moxi_dev.testing import PROC_WAIT_S, need_symlinks, wait_for
from test_check_slots import fields, lock

from moxi_rounds import check_line, check_temp, checking, paths
from moxi_rounds.errors import RoundsError

PY = sys.executable
TEMPROOT = core_paths.PYTEST_DEBUG_TEMPROOT_ENV
WINDOWS = sys.platform == "win32"
#: Writes a file in the command's own temp folder.
WRITE = f"import os, pathlib; pathlib.Path(os.environ[{TEMPROOT!r}], 'left').write_text('x')"


@pytest.fixture
def any_length(monkeypatch):
    """Every place is short enough: the test's own folders are longer than any that fits."""
    monkeypatch.setattr(core_paths, "TEST_TREE_MAX_BYTES", -100_000)


@pytest.fixture
def caller_root(tmp_path, monkeypatch, any_length) -> Path:
    """A folder of the test's own that the caller's `PYTEST_DEBUG_TEMPROOT` names."""
    root = Path(os.path.realpath(tmp_path)) / "caller"
    root.mkdir()
    monkeypatch.setenv(TEMPROOT, str(root))
    return root


def set_room(monkeypatch, longest_bytes: int) -> None:
    """A place whose resolved path is `longest_bytes` fits, and one byte more doesn't."""
    name_bytes = len("/mxc-xxxxxx")
    monkeypatch.setattr(core_paths, "TEST_TREE_MAX_BYTES",
                        core_paths.SOCKET_MAX - 1 - name_bytes - longest_bytes)


def size(path) -> int:
    return len(os.fsencode(os.path.realpath(path)))


def names(place_dir: Path) -> list[str]:
    return sorted(one.name for one in place_dir.iterdir())


def run(tmp_path: Path, argv: list[str], *, output: str = "check.log",
        timeout_s: float = 60, lock_path: Path | None = None) -> int | None:
    """Run `argv` as a check runs, under a place of the test's own check lock, or of the
    one at `lock_path`."""
    with check_line.slot(lock_path or lock(), fields()) as taken:
        code, _duration_s = checking.run_held(taken, argv, cwd=tmp_path,
                                              output=tmp_path / output,
                                              timeout_s=timeout_s)
    return code


def left_by(place_dir: Path, name: str, *, kept: str | None = None,
            lock_file: bool = True) -> Path:
    """A folder `name` holding a file in `place_dir`, as an ended command left it: with a
    free lock file, or kept at `kept`."""
    path = place_dir / name
    path.mkdir()
    (path / "left").write_text("x", encoding="utf-8")
    if kept is not None:
        path.with_name(f"{name}.kept").write_text(json.dumps({"kept": kept}),
                                                  encoding="utf-8")
    elif lock_file:
        path.with_name(f"{name}.lock").touch()
    return path


# -- two commands at once ------------------------------------------------------------------

#: A project whose pytest keeps no temp folder, so its runs' folders carry no lock of
#: pytest's: any other run's end in the same root removes them.
PROJECT = {
    "pytest.ini": "[pytest]\ntmp_path_retention_policy = none\n",
    "test_long.py": textwrap.dedent("""
        import os, pathlib, time
        def test_long(tmp_path):
            (tmp_path / "mine").write_text("x")
            out = pathlib.Path(os.environ["OUT"])
            (out / "long.tmp").write_text(str(tmp_path))
            os.replace(out / "long.tmp", out / "long")
            until = time.monotonic() + 60
            while not (out / "go").exists() and time.monotonic() < until:
                time.sleep(0.02)
            assert (out / "go").exists()
            assert (tmp_path / "mine").read_text() == "x"
        """),
    "test_quick.py": textwrap.dedent("""
        import os, pathlib
        def test_quick(tmp_path):
            (pathlib.Path(os.environ["OUT"]) / "quick").write_text(str(tmp_path))
        """),
}


@pytest.fixture
def project(tmp_path, monkeypatch) -> Path:
    """The scratch project of `PROJECT`, in the folder its tests write to."""
    root = tmp_path / "project"
    root.mkdir()
    for name, text in PROJECT.items():
        (root / name).write_text(text, encoding="utf-8")
    monkeypatch.setenv("OUT", str(root))
    monkeypatch.setenv("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
    return root


def pytest_argv(name: str) -> list[str]:
    return [PY, "-m", "pytest", "-q", "-p", "no:cacheprovider", name]


def test_two_check_commands_at_once_keep_their_temp_trees_apart(caller_root, project):
    # Two rounds processes hold two places of one check lock; one process can't, so each
    # command here has a lock of its own.
    other_lock = lock().parent / "other" / "check.lock"
    codes: list = []
    long = threading.Thread(target=lambda: codes.append(
        run(project, pytest_argv("test_long.py"), output="long.log", lock_path=other_lock)),
        daemon=True)
    long.start()
    try:
        wait_for((project / "long").exists, PROC_WAIT_S, what="the long test to start")
        assert run(project, pytest_argv("test_quick.py"), output="quick.log") == 0, (
            project / "quick.log").read_text(encoding="utf-8")
        long_tmp = Path((project / "long").read_text())
        assert (long_tmp / "mine").read_text() == "x"
    finally:
        (project / "go").touch()
        long.join(PROC_WAIT_S)

    assert codes == [0], (project / "long.log").read_text(encoding="utf-8")
    own = [Path((project / name).read_text()).relative_to(caller_root).parts[0]
           for name in ("long", "quick")]
    assert all(one.startswith(check_temp.DIR_PREFIX) for one in own)
    assert own[0] != own[1]
    assert names(caller_root) == []


def test_each_dir_goes_at_its_commands_end_and_nothing_else_does(caller_root, project,
                                                                 holder):
    live = left_by(caller_root, "mxc-other1")
    holder(live.with_name("mxc-other1.lock"))
    left_by(caller_root, "mxc-nolock", lock_file=False)
    (caller_root / "pytest-of-someone" / "pytest-7").mkdir(parents=True)
    (caller_root / "mxc-notours.lock").touch()
    before = sorted(caller_root.rglob("*"))

    for _ in range(2):
        assert run(project, pytest_argv("test_quick.py")) == 0

    assert sorted(caller_root.rglob("*")) == before


# -- a command that fails ------------------------------------------------------------------

def test_a_failing_command_keeps_its_dir_with_a_record_beside_it(caller_root, tmp_path):
    argv = [PY, "-c", WRITE + "; raise SystemExit(3)"]

    assert run(tmp_path, argv) == 3

    [name, kept] = names(caller_root)
    assert kept == f"{name}.kept"
    assert (caller_root / name / "left").read_text() == "x"
    record = json.loads((caller_root / kept).read_text(encoding="utf-8"))
    assert record.pop("kept").endswith("+00:00")
    assert record == {"argv": argv, "cwd": str(tmp_path),
                      "output": str(tmp_path / "check.log"), "place": str(caller_root)}


def test_a_failing_command_that_left_nothing_keeps_no_dir(caller_root, tmp_path):
    assert run(tmp_path, [PY, "-c", "raise SystemExit(1)"]) == 1
    assert names(caller_root) == []


def test_a_command_ended_at_its_time_limit_keeps_its_dir(caller_root, tmp_path,
                                                         monkeypatch):
    monkeypatch.setattr(checking, "GRACE_S", 1.0)
    code = WRITE + "; import time; time.sleep(120)"

    assert run(tmp_path, [PY, "-c", code], timeout_s=3) is None

    [name, _kept] = names(caller_root)
    assert (caller_root / name / "left").exists()


def test_a_place_keeps_the_newest_failed_dirs_only(caller_root, tmp_path):
    for n in range(check_temp.KEPT_DIRS):
        left_by(caller_root, f"mxc-kept0{n}", kept=f"2026-01-0{n + 1}T00:00:00.000000+00:00")

    assert run(tmp_path, [PY, "-c", WRITE + "; raise SystemExit(1)"]) == 1

    dir_names = [one for one in names(caller_root) if not one.endswith(".kept")]
    assert len(dir_names) == check_temp.KEPT_DIRS
    assert "mxc-kept00" not in dir_names and {"mxc-kept01", "mxc-kept02"} < set(dir_names)
    assert names(caller_root) == sorted(
        [*dir_names, *(f"{one}.kept" for one in dir_names)])


def test_a_command_that_cant_start_leaves_no_dir(caller_root, tmp_path):
    with pytest.raises(RoundsError, match="could not be started"):
        run(tmp_path, [str(tmp_path / "no-such-command")])
    assert names(caller_root) == []


@pytest.mark.skipif(WINDOWS, reason="a folder's mode refuses no write on Windows")
def test_a_place_that_cant_be_written_to_is_named_in_the_refusal(caller_root, tmp_path):
    caller_root.chmod(0o500)
    try:
        if os.access(caller_root, os.W_OK):
            pytest.skip("this user may write anywhere")
        with pytest.raises(RoundsError, match="Permission denied.*caller"):
            run(tmp_path, [PY, "-c", "raise SystemExit('ran')"])
    finally:
        caller_root.chmod(0o700)


# -- the sweep -----------------------------------------------------------------------------

#: Holds a folder as a check does, names it, and waits to be killed.
KILLED = textwrap.dedent("""
    import pathlib, sys, time
    from moxi import paths
    from moxi_rounds import check_temp
    paths.TEST_TREE_MAX_BYTES = -100_000
    with check_temp.held({"PYTEST_DEBUG_TEMPROOT": sys.argv[1]}) as temp:
        pathlib.Path(temp.path, "left").write_text("x")
        print(temp.path, flush=True)
        time.sleep(120)
    """)


def test_the_next_command_removes_a_killed_commands_dir(caller_root):
    child = subprocess.Popen([PY, "-c", KILLED, str(caller_root)], stdout=subprocess.PIPE,
                             text=True)
    try:
        left = Path(child.stdout.readline().strip())
        assert left.parent == caller_root
        with check_temp.held(os.environ):
            assert (left / "left").exists()
    finally:
        child.kill()
        child.wait(PROC_WAIT_S)
        child.stdout.close()

    def is_swept() -> bool:
        with check_temp.held(os.environ):
            return not left.exists()

    # On Windows the interpreter is a child of the process killed, and ends after it.
    wait_for(is_swept, PROC_WAIT_S, what="the killed command's folder to go")
    assert names(caller_root) == []


def test_a_dir_a_process_still_uses_is_left_until_it_ends(caller_root):
    left = left_by(caller_root, "mxc-inuse1")
    child = subprocess.Popen([PY, "-c", "import sys; print('up', flush=True); sys.stdin.read()"],
                             env={**os.environ, TEMPROOT: str(left)}, stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, text=True)
    try:
        assert child.stdout.readline().strip() == "up"
        check_temp.sweep(caller_root)
        assert names(caller_root) == ["mxc-inuse1", "mxc-inuse1.lock"]
    finally:
        child.communicate(timeout=PROC_WAIT_S)

    check_temp.sweep(caller_root)
    assert names(caller_root) == []


def test_the_sweep_takes_stray_files_and_spares_what_is_not_a_plain_dir(caller_root):
    (caller_root / "mxc-stray1.lock").touch()
    (caller_root / "mxc-stray2.kept").write_text("{}", encoding="utf-8")
    (caller_root / "mxc-afile1").write_text("x", encoding="utf-8")
    (caller_root / "mxc-afile1.lock").touch()

    check_temp.sweep(caller_root)

    assert names(caller_root) == ["mxc-afile1", "mxc-afile1.lock"]


def test_the_sweep_follows_no_link(caller_root, tmp_path):
    need_symlinks()
    mine = tmp_path / "mine"
    mine.write_text("keep me", encoding="utf-8")
    other = tmp_path / "other"
    other.mkdir()
    (other / "file").write_text("x", encoding="utf-8")
    (caller_root / "mxc-link01.lock").symlink_to(mine)
    (caller_root / "mxc-link02.lock").touch()
    (caller_root / "mxc-link02").symlink_to(other, target_is_directory=True)

    check_temp.sweep(caller_root)

    assert mine.read_text(encoding="utf-8") == "keep me"
    assert (other / "file").exists()


def test_read_only_files_and_dirs_go_with_the_dir(caller_root, tmp_path):
    code = textwrap.dedent(f"""
        import os, pathlib, stat
        root = pathlib.Path(os.environ[{TEMPROOT!r}])
        inner = root / "inner" / "deeper"
        inner.mkdir(parents=True)
        (inner / "file").write_text("x")
        (inner / "file").chmod(stat.S_IREAD)
        (root / "shut").mkdir()
        (root / "shut" / "file").write_text("x")
        if os.name != "nt":
            inner.chmod(0o500)
            (root / "shut").chmod(0)
        """)

    assert run(tmp_path, [PY, "-c", code]) == 0
    assert names(caller_root) == []


# -- the environment -------------------------------------------------------------------------

def test_only_pytests_temp_root_changes_in_the_commands_env(caller_root, tmp_path):
    given = {**os.environ, "MOXI_TEST_TEMP": "disk", "TMPDIR": str(tmp_path),
             "MOXI_ROUNDS_PASSED": "[]"}

    with check_temp.held(given) as temp:
        assert temp.env == {**given, TEMPROOT: str(temp.path)}
        assert temp.path.parent == caller_root and temp.path.is_dir()
        assert len(temp.path.name) == len("mxc-xxxxxx")
        if not WINDOWS:
            assert stat.S_IMODE(temp.path.stat().st_mode) == 0o700
    assert given[TEMPROOT] == str(caller_root)


def test_a_check_command_sees_the_env_it_is_given(caller_root, tmp_path, monkeypatch):
    monkeypatch.setenv("MOXI_TEST_TEMP", "disk")
    code = ("import os; print(os.environ['PYTEST_DEBUG_TEMPROOT']); "
            "print(os.environ['MOXI_TEST_TEMP']); print(os.environ['TMPDIR'])")

    assert run(tmp_path, [PY, "-c", code]) == 0

    root, mode, tmpdir = (tmp_path / "check.log").read_text(encoding="utf-8").splitlines()
    assert Path(root).parent == caller_root
    assert (mode, tmpdir) == ("disk", os.environ["TMPDIR"])


# -- where the folder sits --------------------------------------------------------------------

@pytest.fixture
def system_temp(tmp_path, monkeypatch) -> Path:
    """The system temp folder, as Python gives it, at a folder of the test's own."""
    found = Path(os.path.realpath(tmp_path)) / "system"
    found.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(found))
    return found


@pytest.mark.parametrize("given", [None, "", "missing", "cache", "home"])
def test_the_system_temp_dir_stands_in_for_a_root_that_cant_be_used(
        caller_root, system_temp, tmp_path, given):
    inside = {"cache": paths.cache_dir() / "deep", "home": core_paths.core().state_root(),
              "missing": tmp_path / "missing"}
    env = {} if given is None else {TEMPROOT: str(inside.get(given, ""))}
    if given in ("cache", "home"):
        inside[given].mkdir(parents=True, exist_ok=True)

    assert check_temp.place(env) == check_temp.Place(system_temp)
    assert check_temp.place({TEMPROOT: str(caller_root)}) == check_temp.Place(caller_root)


def test_a_command_with_every_place_inside_moxis_dirs_is_refused(any_length, tmp_path,
                                                                 monkeypatch):
    inside = paths.cache_dir() / "temp"
    inside.mkdir(parents=True)
    monkeypatch.setattr(tempfile, "tempdir", str(inside))
    monkeypatch.setattr(check_temp, "SHORT_PLACE", str(inside))
    monkeypatch.setenv(TEMPROOT, str(inside))

    with pytest.raises(RoundsError) as caught:
        run(tmp_path, [PY, "-c", "raise SystemExit('ran')"])

    assert str(inside) in caught.value.reason
    assert caught.value.fix == (f"set TMPDIR or {TEMPROOT} to a folder outside {inside}")
    assert names(inside) == [] and not (tmp_path / "check.log").exists()


def test_with_nothing_set_the_dir_is_never_in_moxis_own_places():
    with check_temp.held({}) as temp:
        (temp.path / "file").write_text("x", encoding="utf-8")
        real = os.path.realpath(temp.path)
        for root in (paths.cache_dir(), paths.state_dir(), core_paths.core().cache_root()):
            assert not Path(real).is_relative_to(os.path.realpath(root))
        path = temp.path
    assert not path.exists() and not path.with_name(f"{path.name}.lock").exists()


def test_a_root_too_long_for_a_tests_socket_gives_way(fenced, tmp_path, monkeypatch):
    place_dir = Path(os.path.realpath(fenced.short))
    at_bound, deeper = place_dir / "bbbb", place_dir / "ccccc"
    system, short = place_dir / "ss", place_dir / "t"
    for one in (at_bound, deeper, system, short):
        one.mkdir()
    set_room(monkeypatch, size(at_bound))
    monkeypatch.setattr(tempfile, "tempdir", str(system))
    monkeypatch.setattr(check_temp, "SHORT_PLACE", str(short))

    assert check_temp.place({TEMPROOT: str(at_bound)}) == check_temp.Place(at_bound)
    found = check_temp.place({TEMPROOT: str(deeper)})
    assert (found.path, found.over) == (system, str(deeper))
    assert f"{size(deeper)} bytes" in found.why and f"at most {size(at_bound)}" in found.why

    monkeypatch.setattr(tempfile, "tempdir", str(deeper))
    found = check_temp.place({})
    assert found.path == (deeper if WINDOWS else short)

    monkeypatch.setattr(check_temp, "SHORT_PLACE", str(deeper))
    monkeypatch.setattr(tempfile, "tempdir", str(place_dir / "gone"))
    if not WINDOWS:
        assert check_temp.place({}).path == deeper


def test_a_place_is_measured_in_bytes(fenced, monkeypatch):
    place_dir = Path(os.path.realpath(fenced.short))
    plain, wide = place_dir / "aaaa", place_dir / "\u00e9\u00e9\u00e9\u00e9"
    plain.mkdir()
    wide.mkdir()
    set_room(monkeypatch, size(plain))

    assert check_temp.place({TEMPROOT: str(plain)}).path == plain
    assert check_temp.place({TEMPROOT: str(wide)}).over == str(wide)


def test_a_place_is_measured_with_its_links_resolved(fenced, monkeypatch):
    need_symlinks()
    place_dir = Path(os.path.realpath(fenced.short))
    (place_dir / "much-deeper").mkdir()
    link = place_dir / "l"
    link.symlink_to(place_dir / "much-deeper", target_is_directory=True)
    set_room(monkeypatch, size(place_dir) + 4)

    assert check_temp.place({TEMPROOT: str(link)}).over == str(link)


def test_a_kept_record_says_which_place_was_too_long_and_why(fenced, tmp_path, monkeypatch):
    place_dir = Path(os.path.realpath(fenced.short))
    short = place_dir / "t"
    short.mkdir()
    set_room(monkeypatch, size(short))
    monkeypatch.setattr(tempfile, "tempdir", str(short))
    monkeypatch.setenv(TEMPROOT, str(tmp_path))

    assert run(tmp_path, [PY, "-c", WRITE + "; raise SystemExit(1)"]) == 1

    [kept] = short.glob("*.kept")
    record = json.loads(kept.read_text(encoding="utf-8"))
    assert (record["place"], record["over"]) == (str(short), str(tmp_path))
    assert "Unix socket" in record["why"]


#: Binds and connects a Unix socket in the temp folder, its whole path `argv[1]` bytes.
BIND = textwrap.dedent("""
    import os, socket, sys
    root = os.path.realpath(os.environ["PYTEST_DEBUG_TEMPROOT"])
    path = os.path.join(root, "s" * (int(sys.argv[1]) - len(os.fsencode(root)) - 1))
    assert len(os.fsencode(path)) == int(sys.argv[1])
    if hasattr(socket, "AF_UNIX"):
        with socket.socket(socket.AF_UNIX) as served, socket.socket(socket.AF_UNIX) as asked:
            served.bind(path)
            served.listen()
            asked.connect(path)
    print(len(os.fsencode(path)) - len(os.fsencode(root)))
    """)


def test_the_deepest_socket_the_bound_allows_binds_in_a_commands_dir(
        fenced, tmp_path, monkeypatch):
    place_dir = Path(os.path.realpath(fenced.short))
    short, deeper = place_dir / "t", place_dir / "uu"
    short.mkdir()
    deeper.mkdir()
    set_room(monkeypatch, size(short))
    monkeypatch.setattr(tempfile, "tempdir", str(short))
    monkeypatch.setenv(TEMPROOT, str(deeper))

    code = run(tmp_path, [PY, "-c", BIND, str(core_paths.SOCKET_MAX - 1)])

    said = (tmp_path / "check.log").read_text(encoding="utf-8")
    assert code == 0, said
    assert int(said) == core_paths.TEST_TREE_MAX_BYTES
    assert names(short) == [] and names(deeper) == []
    if not hasattr(socket, "AF_UNIX"):
        pytest.skip("Python makes no Unix sockets on this system; the lengths were checked")


def test_the_usual_short_place_leaves_room_for_moxis_own_tests():
    assert check_temp._fits("/tmp") or WINDOWS
    assert core_paths.SOCKET_MAX - core_paths.TEST_TREE_MAX_BYTES == 24


# -- two folders in one process ----------------------------------------------------------------

def test_dirs_held_at_once_by_threads_of_one_process_are_all_left(caller_root):
    with check_temp.held(os.environ) as first, check_temp.held(os.environ) as second:
        assert first.path != second.path and first.path.is_dir() and second.path.is_dir()
        check_temp.sweep(caller_root)
        assert first.path.is_dir() and second.path.is_dir()
        assert files.lock_held(first.path.with_name(f"{first.path.name}.lock"))
    assert names(caller_root) == []


def test_a_detached_command_leaves_its_dir_with_its_lock_free(caller_root):
    with check_temp.held(os.environ) as temp:
        (temp.path / "file").write_text("x", encoding="utf-8")
        temp.ended(3, detached=True)

    assert names(caller_root) == [temp.path.name, f"{temp.path.name}.lock"]
    assert not files.lock_held(temp.path.with_name(f"{temp.path.name}.lock"))
    check_temp.sweep(caller_root)
    assert names(caller_root) == []
