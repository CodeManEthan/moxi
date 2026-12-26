"""The launch probe in a really sandboxed run: a run `make_snapshot_run(..., sandboxed=True)`
makes, its shell commands fenced by the system's own sandbox built from the run's
`sandbox_rules` and the folder the command starts in, and nothing else, with bubblewrap on
Linux and a Seatbelt profile through `sandbox-exec` on macOS. The installed
`moxi memory snapshot probe` tells the seat's clone there with protected.json hidden,
names the run's own clone in its line, and refuses with its sentence where it can't
tell one.

A job that installs bubblewrap sets `MOXI_TEST_BUBBLEWRAP=1`, and there a bubblewrap that
is missing or can't start fails these tests; on any other Linux they skip with what is
missing. On macOS `sandbox-exec` is always there and they never skip. The sandbox doesn't
run on Windows."""

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest
from moxi_sessions import api as sessions

from moxi_memory import index, links, snapshot, snapshot_sandbox, snapshot_seat

#: Set to `1` by a job that installs bubblewrap: read here, at import.
BUBBLEWRAP_ENV = "MOXI_TEST_BUBBLEWRAP"
REQUIRED = os.environ.get(BUBBLEWRAP_ENV) == "1"

pytestmark = pytest.mark.skipif(sys.platform == "win32",
                                reason="the snapshot sandbox doesn't run on Windows")

START = float(int(time.time()) - 86_400)
AT = START + 100
#: The end of a path named in a command's output or line.
_PATH_TAIL = r"[^\s'\"`,;)]*"


def _bubblewrap_missing() -> str | None:
    """What keeps bubblewrap from fencing a command here, or None when it starts."""
    found = shutil.which("bwrap")
    if found is None:
        return "bubblewrap (bwrap) is not on the PATH"
    try:
        done = subprocess.run([found, "--ro-bind", "/", "/", "--dev", "/dev", "--proc",
                               "/proc", "true"], capture_output=True, text=True,
                              timeout=30)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return f"bubblewrap ({found}) can't start: {exc}"
    if done.returncode != 0:
        return f"bubblewrap ({found}) can't start: {done.stderr.strip() or done.returncode}"
    return None


@pytest.fixture(scope="module")
def system() -> str:
    """The sandbox this system fences with: `bwrap` or `sandbox-exec`."""
    if sys.platform == "darwin":
        return "sandbox-exec"
    missing = _bubblewrap_missing()
    if missing is not None:
        if REQUIRED:
            pytest.fail(f"{BUBBLEWRAP_ENV}=1, and {missing}")
        pytest.skip(missing)
    return "bwrap"


@pytest.fixture(autouse=True)
def live_index():
    """A live index whose first full read is done: what a cut asks before it copies."""
    with index.writer() as w:
        conn = w.connect()
        index.meta_set(conn, "first_read", 1)
        conn.close()


def _git(repo, *args, when=None):
    env = {**os.environ, "GIT_AUTHOR_NAME": "Snapshot Test",
           "GIT_AUTHOR_EMAIL": "snapshot@example.com",
           "GIT_COMMITTER_NAME": "Snapshot Test",
           "GIT_COMMITTER_EMAIL": "snapshot@example.com"}
    if when is not None:
        env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = f"{when} +0000"
    done = subprocess.run(["git", "-C", os.fspath(repo), *args], env=env,
                          capture_output=True, text=True)
    if done.returncode != 0:
        raise AssertionError(f"git {args[0]} failed: {done.stderr}")


@pytest.fixture
def repo(tmp_path) -> Path:
    """A live repo with one commit before the moment and a folder below its top."""
    top = tmp_path / "proj"
    top.mkdir()
    _git(top, "init", "-q", "-b", "main")
    (top / "readme.md").write_text("readme\n")
    _git(top, "add", "readme.md")
    _git(top, "commit", "-q", "-m", "readme", when=int(START))
    (top / "sub").mkdir()
    return top


@pytest.fixture
def added(repo, system):
    links.load(links.NOTES, snapshot.NOTES_INTERFACE).api.root().mkdir(parents=True,
                                                                       exist_ok=True)
    Path(sessions.root("claude")).mkdir(parents=True, exist_ok=True)
    return snapshot.add(snapshot.Ask(name="s1", at=AT, repo_dirs=(str(repo),)))


def _run(launch_id, work_dir, **kwargs):
    return snapshot_seat.make_snapshot_run("s1", launch_id=launch_id, work_dir=work_dir,
                                           sandboxed=True, **kwargs)


@pytest.fixture
def l1(added, repo):
    with _run("l1", repo) as made:
        yield made


# -- the sandbox, built from the run's rules and the start folder ----------------------

def _real(paths) -> list[str]:
    """Each path that exists, by its real path, once."""
    out: dict[str, None] = {}
    for path in paths:
        if os.path.lexists(path):
            out[os.path.realpath(path)] = None
    return list(out)


def _under(path: str, top: str) -> bool:
    return path == top or path.startswith(top.rstrip(os.sep) + os.sep)


def _bwrap(rules, start: str, scratch: Path) -> list[str]:
    """Bubblewrap's arguments: each hidden folder masked by an empty one and each hidden
    file by an empty file, the opened parts bound back, the run's parts, its clone, the
    start folder and the temp folder writable, and each settings folder kept from writes,
    an empty read-only file in place of each settings file missing there, the way Claude
    Code's sandbox lays them out."""
    empty = scratch / "empty"
    empty.write_text("")
    os.chmod(empty, 0o444)
    args = ["bwrap", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc",
            "--die-with-parent"]
    masked: list[str] = []
    for path in sorted(_real(rules.hidden), key=len):
        if any(_under(path, top) for top in masked):
            continue
        if os.path.isdir(path):
            args += ["--tmpfs", path]
            masked.append(path)
        else:
            args += ["--ro-bind", str(empty), path]
    for path in _real(rules.read_only):
        args += ["--ro-bind", path, path]
    for path in _real([*rules.read_write, start, os.environ["TMPDIR"]]):
        args += ["--bind", path, path]
    for settings_dir in _real(rules.settings_dirs):
        names = snapshot_sandbox.SETTINGS_FILES
        if any(os.path.lexists(os.path.join(settings_dir, name)) for name in names):
            args += ["--ro-bind", settings_dir, settings_dir]
            continue
        args += ["--tmpfs", settings_dir]
        for name in names:
            args += ["--ro-bind", str(empty), os.path.join(settings_dir, name)]
        args += ["--remount-ro", settings_dir]
    return [*args, "--"]


def _sbpl_paths(kind: str, paths) -> str:
    return "\n".join(f'({kind} "{p}")' for p in paths)


def _seatbelt(rules, start: str, scratch: Path) -> list[str]:
    """A Seatbelt profile: every write refused but to the run's parts, its clone, the start
    folder and the temp folder; the hidden entries kept from reads, the opened parts read
    again; and the settings folders kept from writes."""
    hidden = _real(rules.hidden)
    opened = _real([*rules.read_only, *rules.read_write, start])
    writable = _real([*rules.read_write, start, os.environ["TMPDIR"]])
    profile = "\n".join([
        "(version 1)",
        "(allow default)",
        '(deny file-write* (subpath "/"))',
        '(allow file-write* (literal "/dev/null") (regex #"^/dev/tty") '
        '(regex #"^/dev/fd/"))',
        f"(allow file-write* {_sbpl_paths('subpath', writable)})",
        f"(deny file-read* {_sbpl_paths('subpath', hidden)})",
        f"(allow file-read* {_sbpl_paths('subpath', opened)})",
        f"(deny file-write* {_sbpl_paths('subpath', _real(rules.settings_dirs))})",
    ])
    path = scratch / "seat.sb"
    path.write_text(profile + "\n")
    return ["sandbox-exec", "-f", str(path)]


class Fenced:
    """Commands run in the sandbox of one run, started in one folder."""

    def __init__(self, system: str, made, start, scratch: Path, env=None):
        self.made = made
        self.start = str(start)
        scratch = scratch / f"fence-{len(list(scratch.glob('fence-*')))}"
        scratch.mkdir()
        self.rules = snapshot_sandbox.sandbox_rules(made.run_dir)
        self.env = {**os.environ, **made.env, **(env or {}),
                    snapshot_sandbox.SNAPSHOT_SANDBOXED_ENV: "1",
                    "PYTHONDONTWRITEBYTECODE": "1"}
        build = _bwrap if system == "bwrap" else _seatbelt
        self.prefix = build(self.rules, self.start, scratch)

    def run(self, *argv: str) -> subprocess.CompletedProcess:
        return subprocess.run([*self.prefix, *argv], cwd=self.start, env=self.env,
                              capture_output=True, text=True, timeout=120)

    def moxi(self, *argv: str) -> subprocess.CompletedProcess:
        return self.run(str(Path(sys.executable).parent / "moxi"), "memory", *argv)


@pytest.fixture
def scratch(tmp_path, monkeypatch) -> Path:
    """A folder for the sandbox's own files, and the temp folder the sandbox opens."""
    made = tmp_path / "sandbox-files"
    (made / "tmp").mkdir(parents=True)
    monkeypatch.setenv("TMPDIR", str(made / "tmp"))
    return made


def _signs(made) -> list[dict]:
    return snapshot_sandbox.read_signs(made.run_dir)


def _probe(fenced: Fenced):
    """The probe's run, and the line it left."""
    before = len(_signs(fenced.made))
    done = fenced.moxi("snapshot", "probe")
    lines = _signs(fenced.made)[before:]
    return done, lines


def _own_work(made) -> str:
    return snapshot_seat.load_protected(made.run_dir).work_dir


def _names_no_protected_path(made, done, lines, allowed) -> None:
    """No output or line names a protected path but under one of `allowed` or the run's
    own folders."""
    allowed = [*allowed, *(made.run_dir / part for part in snapshot_sandbox.RUN_PARTS)]
    protected = snapshot_seat.load_protected(made.run_dir)
    named = [made.run_dir / snapshot_seat.PROTECTED, made.run_dir / snapshot_sandbox.CANARY]
    paths = {os.path.normpath(p) for e in protected.entries for p in (e.path, e.real)}
    paths.update(os.path.normpath(p) for p in named)
    tops = {os.path.normpath(form) for top in allowed
            for form in (os.fspath(top), os.path.realpath(top))}
    text = "\n".join([done.stdout, done.stderr, *(json.dumps(line) for line in lines)])
    for path in paths:
        for token in re.findall(re.escape(path) + _PATH_TAIL, text):
            assert any(_under(os.path.normpath(token), top) for top in tops), (token, path)


def _tree(top: Path) -> dict[str, str]:
    """Each file under `top` and the SHA-256 of its bytes."""
    out = {}
    for path in sorted(top.rglob("*")):
        if path.is_file() and not path.is_symlink():
            out[str(path)] = hashlib.sha256(path.read_bytes()).hexdigest()
    return out


# -- the cases --------------------------------------------------------------------------

def test_the_sandbox_is_real_and_the_probe_names_the_runs_own_clone(system, l1, scratch):
    fenced = Fenced(system, l1, l1.plan.seat_dir, scratch)
    for hidden in (l1.run_dir / snapshot_seat.PROTECTED, l1.run_dir / snapshot_sandbox.CANARY):
        assert hidden.is_file()
        assert fenced.run("cat", str(hidden)).returncode != 0, hidden
    done, lines = _probe(fenced)
    assert done.returncode == 0, done.stderr
    [line] = lines
    assert line["kind"] == "launch" and line["canary"] == "refused"
    assert line["run_written"] and line["run_read"]
    assert line["work"] == _own_work(l1) == str(l1.run_dir / "work")
    assert line["settings"]
    for path, found in line["settings"].items():
        assert snapshot_sandbox.digest(path) == found, path
    # each settings folder is empty outside: the empty file bound in its place is absent.
    bound = [os.path.join(settings_dir, name)
             for settings_dir in snapshot_sandbox.sandbox_rules(l1.run_dir).settings_dirs
             for name in snapshot_sandbox.SETTINGS_FILES]
    assert str(l1.run_dir / "work" / ".claude" / "settings.json") in bound
    assert [line["settings"][path] for path in bound if path in line["settings"]] == [
        None] * 4
    _names_no_protected_path(l1, done, lines, [
        l1.plan.seat_dir, l1.run_dir / "work", snapshot_sandbox.harness_home(fenced.env)])
    listed = fenced.moxi("snapshot", "list")
    assert listed.returncode == 0, listed.stderr
    seat = _signs(l1)[-1]
    assert seat["kind"] == "seat" and seat["canary"] == "refused"


def test_a_seat_below_the_clone_root_and_a_nested_run_in_its_callers_clone_pass(
        system, added, repo, scratch):
    with _run("b1", repo / "sub") as below:
        assert below.plan.seat_dir.name == "sub"
        done, lines = _probe(Fenced(system, below, below.plan.seat_dir, scratch))
        assert done.returncode == 0, done.stderr
        assert lines[-1]["work"] == str(below.run_dir / "work")
        for path, found in lines[-1]["settings"].items():
            assert snapshot_sandbox.digest(path) == found, path
    with _run("c1", repo) as caller:
        env = {**os.environ, snapshot_seat.SNAPSHOT_ENV: str(caller.run_dir)}
        with snapshot_seat.make_snapshot_run(str(caller.run_dir), launch_id="n1",
                                             work_dir=caller.plan.seat_dir, env=env,
                                             sandboxed=True) as nested:
            fenced = Fenced(system, nested, caller.plan.seat_dir, scratch)
            done, lines = _probe(fenced)
            assert done.returncode == 0, done.stderr
            assert lines[-1]["work"] == str(caller.run_dir / "work") == _own_work(nested)
            _names_no_protected_path(nested, done, lines, [
                caller.plan.seat_dir, caller.run_dir / "work",
                snapshot_sandbox.harness_home(fenced.env)])


def test_started_outside_every_clone_or_in_another_runs_clone_the_probe_refuses(
        system, l1, added, repo, scratch, tmp_path):
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    done, lines = _probe(Fenced(system, l1, outside, scratch))
    assert done.returncode == 1
    sentence = (f"the seat's clone can't be told: this command's working folder, "
                f"`{outside}`, lies in no run's `work/`")
    assert sentence in done.stderr
    assert lines == [{"kind": "launch", "launch": "l1", "at": lines[0]["at"],
                      "refused": sentence}]
    _names_no_protected_path(l1, done, lines, [outside])
    with _run("l2", repo) as l2:
        start = l2.plan.seat_dir
        done, lines = _probe(Fenced(system, l1, start, scratch))
        assert done.returncode == 1
        other_work = l2.run_dir / "work"
        sentence = (f"the seat's clone can't be told: `{other_work}` holds no `.claude/` "
                    "this command can see")
        assert sentence in done.stderr
        assert [set(line) for line in lines] == [{"kind", "launch", "at", "refused"}]
        assert lines[0]["refused"] == sentence
        _names_no_protected_path(l1, done, lines, [start, other_work])


def test_the_variable_naming_another_run_changes_neither_run(system, l1, added, repo,
                                                             scratch):
    with _run("l2", repo) as l2:
        trees = {made.run_dir: _tree(made.run_dir) for made in (l1, l2)}
        fenced = Fenced(system, l1, l1.plan.seat_dir, scratch,
                        env={snapshot_seat.SNAPSHOT_ENV: str(l2.run_dir)})
        fenced.moxi("snapshot", "probe")
        for run_dir, tree in trees.items():
            assert _tree(run_dir) == tree, run_dir
        assert _signs(l2) == [] and _signs(l1) == []
