"""The clean-home install test.

Builds the wheels of comms and of every workspace package it requires, followed through
their own requirements (the core, `moxi`, and turns, each from its directory beside this
one: Moxi's members declare no sources), installs those wheels into a fresh venv inside
a temp HOME, and runs everything from that install. The index supplies only the
third-party requirements: each workspace package is installed from the wheel this tree
built, never from what is published, and the test checks the venv holds exactly those
wheels at this tree's versions. Everything runs with an environment built from nothing:
HOME and every XDG root in the temp home, TMPDIR there too, Python's bytecode cache
there too (`PYTHONPYCACHEPREFIX`), no `MOXI_COMMS_*`, so nothing in the developer's shell
can pick the backend or a root.

Part one is the documented install and nothing else. `moxi comms doctor` runs first and must
say the `local` backend by default, with no slots yet.
The core writes the daemon's unit at `moxi install comms`; a temp home has no user systemd
manager, so the test runs what that unit runs, the environment's own `moxi-comms-daemon`,
in the foreground with no backend or root set. The daemon provisions itself on first
start, and the test asserts the 6 slots it made, through `moxi comms doctor`
and the directory. Part one sets no backend or root and runs no provisioning.

Part two adds the fixtures the exchange needs, each named: an OpenCode roster for two
identities on slots part one asserted, and a stub `opencode` on PATH (turns' fake OpenCode server,
with a turn that runs `moxi comms send`). Neither sets the backend or the slots. Then:

  * two identities, each launched with the installed `moxi-comms-opencode` on its own pty
    (on Windows, which has no pty, in a console of its own, as a terminal there runs it),
    exchange a message. Only a live session holding a name sends under it, so the test
    itself sends from the operator's lane, its own terminal outside every session: the
    operator asks alice to ping bob, alice's turn (run by her stub server, which her
    wrapper spawned inside her session) sends with `moxi comms send`, bob's turn answers the
    same way, and alice's server gets the answer. A launch stamp alone is refused, and
    the test checks that too;
  * the daemon exits cleanly (status 0, socket gone) on SIGTERM (on Windows on Ctrl-Break,
    its stop there, and its pipe no longer answers), and each agent's wrapper exits 0 on
    its stop (SIGTERM; on Windows a Ctrl-C at its console, which ends the window);
  * no file is written outside the temp home. Every Python process the install runs
    carries an audit hook (a `sitecustomize` in the venv) that records each write-side
    event -- open for writing, mkdir, rename, remove, chmod, a sqlite database, a Unix
    socket bind, a temp file -- and the test fails on any path outside the home.

On Windows the home is also `USERPROFILE` and the core's two application data folders
(`WIN_PD_OVERRIDE_APPDATA`, `WIN_PD_OVERRIDE_LOCAL_APPDATA`), and the stub `opencode` is a
console-script launcher (`moxi_dev.testing.console_script`).

It needs `uv` and builds a wheel, so it is a `build` test: a plain pytest run leaves it
out, and `pytest -m build tests/test_clean_home.py` runs it. Its uv calls get the kit's
`uv_env`: the run's own uv cache and folders, and the suite's Python; everything the
install runs gets the environment built from nothing, to which the kit adds the same uv
keys.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import signal
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
import tomllib
from pathlib import Path

import pytest
from moxi import exit as moxi_exit, paths as moxi_paths
from moxi_comms.config import config_path
from moxi_comms.paths import comms_db
from moxi_dev.testing import console_script, toml_string

TESTS = Path(__file__).resolve().parent
TURNS_FAKE = Path(__file__).resolve().parents[2] / "turns" / "tests" / "fake_opencode.py"
REPO = TESTS.parent
#: The workspace's packages directory: comms and its siblings.
PACKAGES = REPO.parent
UV = shutil.which("uv")
WINDOWS = sys.platform == "win32"


def _normal(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _project(project_dir: Path) -> dict:
    with (project_dir / "pyproject.toml").open("rb") as fh:
        return tomllib.load(fh)["project"]


def workspace_members() -> dict[str, Path]:
    """Every package under packages/, by normalized name, with its directory."""
    return {_normal(_project(pyproject.parent)["name"]): pyproject.parent
            for pyproject in sorted(PACKAGES.glob("*/pyproject.toml"))}


def required_packages(members: dict[str, Path]) -> dict[str, Path]:
    """comms and every workspace package its required dependencies reach, by normalized
    name, each with its directory. Optional extras are not followed: the documented
    install is the bare package."""
    found, todo = {}, [_normal(_project(REPO)["name"])]
    while todo:
        name = todo.pop()
        if name in found:
            continue
        found[name] = members[name]
        for requirement in _project(members[name]).get("dependencies", []):
            dep = _normal(re.match(r"[A-Za-z0-9._-]+", requirement).group(0))
            if dep in members:
                todo.append(dep)
    return found


MEMBERS = workspace_members()
#: The workspace packages the install builds and installs: comms, the core and turns.
REQUIRED = required_packages(MEMBERS)

#: A change to what the wheels are built from (each built package's pyproject: its
#: requirements, build backend, entry points and scripts) or to this test puts it back
#: in moxi-dev check.
pytestmark = [pytest.mark.build,
              pytest.mark.touches(*(f"packages/{d.name}/pyproject.toml"
                                    for d in REQUIRED.values()),
                                  "packages/comms/tests/test_clean_home.py"),
              pytest.mark.skipif(UV is None, reason="the clean-home test needs uv")]

AUDIT_HOOK = r'''
import errno, os, sys, time

_path = os.environ.get("CLEAN_HOME_AUDIT")
if _path:
    _fd = os.open(_path, os.O_WRONLY | os.O_APPEND | os.O_CREAT |
                  getattr(os, "O_BINARY", 0), 0o600)
    _busy = []
    _ready = os.environ.get("CLEAN_HOME_AUDIT_READY") == "1"
    _WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC

    def _say_ready():
        global _ready
        if _ready:
            sys.stdout.write("audit-ready\n")
            sys.stdout.flush()
            _ready = False

    def _write(line):
        if sys.platform != "win32":
            os.write(_fd, line)
            _say_ready()
            return
        import msvcrt

        os.lseek(_fd, 2 ** 62, os.SEEK_SET)
        while True:
            try:
                msvcrt.locking(_fd, msvcrt.LK_NBLCK, 1)
                break
            except OSError as exc:
                if exc.errno not in (errno.EACCES, errno.EDEADLOCK):
                    raise
                _say_ready()
                time.sleep(0.002)
        try:
            os.write(_fd, line)
        finally:
            os.lseek(_fd, 2 ** 62, os.SEEK_SET)
            msvcrt.locking(_fd, msvcrt.LK_UNLCK, 1)
        _say_ready()

    def _note(event, target):
        if isinstance(target, bytes):
            target = os.fsdecode(target)
        if not isinstance(target, (str, os.PathLike)):
            return
        target = os.fspath(target)
        if not target or target == ":memory:":
            return
        try:
            target = os.path.abspath(target)
        except Exception:
            return
        line = "%s\t%d\t%s\t%s\n" % (event, os.getpid(), os.path.basename(sys.argv[0]),
                                    target)
        _write(line.encode("utf-8", "surrogateescape"))

    def _hook(event, args):
        if _busy:
            return
        _busy.append(1)
        try:
            if event == "open":
                path, mode, flags = (list(args) + [None, None, None])[:3]
                writes = (isinstance(mode, str) and any(c in mode for c in "wax+")) or \
                    (isinstance(flags, int) and flags & _WRITE_FLAGS)
                if writes:
                    _note(event, path)
            elif event in ("os.mkdir", "os.remove", "os.rmdir", "os.chmod",
                           "os.truncate", "os.utime", "os.chown", "sqlite3.connect",
                           "tempfile.mkstemp", "tempfile.mkdtemp", "os.mkfifo",
                           "os.mknod"):
                _note(event, args[0])
            elif event in ("os.rename", "os.link", "os.symlink", "shutil.copyfile",
                           "shutil.move"):
                _note(event, args[0])
                _note(event, args[1])
            elif event == "socket.bind":
                address = args[1]
                if isinstance(address, (str, bytes)) and address:
                    _note(event, address)
        finally:
            _busy.pop()

    sys.addaudithook(_hook)
'''

AUDIT_WRITE = r'''
import os, sys

sys.stdout.write("ready\n")
sys.stdout.flush()
sys.stdin.buffer.read(1)
target_dir = sys.argv[1]
for number in range(int(sys.argv[2])):
    with open(os.path.join(target_dir, "%d-%d" % (os.getpid(), number)), "wb"):
        pass
'''


def _audit_hook_env(tmp_path: Path) -> tuple[Path, Path, dict[str, str]]:
    """An interpreter environment that loads the clean-home audit hook."""
    site = tmp_path / "site"
    site.mkdir()
    (site / "sitecustomize.py").write_text(AUDIT_HOOK)
    audit = tmp_path / "audit.tsv"
    env = dict(os.environ)
    env.update({"CLEAN_HOME_AUDIT": str(audit),
                "PYTHONDONTWRITEBYTECODE": "1",
                "PYTHONPATH": str(site)})
    return site, audit, env


def test_on_windows_the_audit_hook_waits_for_its_append_byte(tmp_path):
    if not WINDOWS:
        pytest.skip("the held append byte is a Windows lock")
    import msvcrt

    _, audit, env = _audit_hook_env(tmp_path)
    target_dir = tmp_path / "targets"
    target_dir.mkdir()
    env["CLEAN_HOME_AUDIT_READY"] = "1"
    flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND | getattr(os, "O_BINARY", 0)
    audit_fd = os.open(audit, flags, 0o600)
    os.lseek(audit_fd, 2 ** 62, os.SEEK_SET)
    msvcrt.locking(audit_fd, msvcrt.LK_NBLCK, 1)
    proc = subprocess.Popen([sys.executable, "-c", AUDIT_WRITE, str(target_dir), "1"],
                            env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            text=True)
    try:
        assert proc.stdout is not None
        assert proc.stdout.readline() == "ready\n"
        assert proc.stdin is not None
        proc.stdin.write("1")
        proc.stdin.close()
        assert proc.stdout.readline() == "audit-ready\n"
        assert audit.read_bytes() == b""
    finally:
        os.lseek(audit_fd, 2 ** 62, os.SEEK_SET)
        msvcrt.locking(audit_fd, msvcrt.LK_UNLCK, 1)
        os.close(audit_fd)
        proc.wait(10)
    fields = audit.read_text(encoding="utf-8").rstrip("\n").split("\t")
    assert len(fields) == 4


def test_audit_hook_processes_write_whole_lines(tmp_path):
    _, audit, env = _audit_hook_env(tmp_path)
    target_dir = tmp_path / "targets"
    target_dir.mkdir()
    procs = [subprocess.Popen([sys.executable, "-c", AUDIT_WRITE, str(target_dir), "2000"],
                              env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              text=True)
             for _ in range(4)]
    for proc in procs:
        assert proc.stdout is not None
        assert proc.stdout.readline() == "ready\n"
    for proc in procs:
        assert proc.stdin is not None
        proc.stdin.write("1")
        proc.stdin.close()
    assert [proc.wait(60) for proc in procs] == [0, 0, 0, 0]
    lines = audit.read_text(encoding="utf-8").splitlines()
    malformed = [line for line in lines if len(line.split("\t")) != 4]
    assert len(lines) == 8000, f"{8000 - len(lines)} audit lines were lost"
    assert not malformed, f"{len(malformed)} audit lines were malformed"

#: The stub `opencode`'s turn. The stub server (`fake_opencode.py`, run by the test's own
#: interpreter, so it is no part of the install) admits each posted prompt; this turn
#: logs the prompt's text, runs `moxi comms send` when the text asks for it, and only then
#: ends, as an agent's tool call runs inside its turn. The server is the wrapper's child
#: with the session's claim socket in its environment, so the `moxi comms send` it runs is
#: inside that session and sends as the session's identity.
STUB_TURN = r'''
import importlib.util, json, os, subprocess, sys, threading
sys.dont_write_bytecode = True
_spec = importlib.util.spec_from_file_location("fake_opencode", sys.argv.pop(1))
fake_opencode = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fake_opencode)

if sys.argv[1:3] == ["models", "--refresh"]:
    raise SystemExit(0)
if sys.argv[1:3] == ["models", "--verbose"]:
    print("opencode/minimax-m3.1-flash-free")
    print(json.dumps({"id": "minimax-m3.1-flash-free", "cost": {
        "input": 0, "output": 0, "cache": {"read": 0, "write": 0}}}))
    raise SystemExit(0)
if sys.argv[1:2] == ["db"]:
    print(os.path.join(os.environ.get("HOME", "."), "opencode.db"))
    raise SystemExit(0)
if sys.argv[1:3] == ["debug", "config"]:
    print(os.environ.get("FAKE_OPENCODE_CONFIG") or json.dumps(
        {"agent": {"build": {"model": "opencode/minimax-m3.1-flash-free"}}}))
    raise SystemExit(0)

admit = fake_opencode.FakeOpenCode.prompt


def prompt(self, sid, mid, body=None, *, text=None):
    said = text if text is not None else " ".join(
        p.get("text", "") for p in (body or {}).get("parts") or [])
    admit(self, sid, mid, body, text=text)
    running = self.sessions[sid]["running"]
    if running is not None and running.get("parentID") == mid:
        threading.Thread(target=turn, args=(self, sid, said)).start()


def turn(fake, sid, said):
    name = os.environ.get("MOXI_COMMS_NAME", "?")
    home = os.environ["HOME"]
    with open(os.path.join(home, "opencode-%s.log" % name), "a") as f:
        f.write(said.replace("\n", " ") + "\n")
    for who, asked, to, text in (("alice", "please ping bob", "bob", "ping from alice"),
                                 ("bob", "ping from alice", "alice", "pong from bob")):
        if name == who and asked in said:
            sent = subprocess.run(["moxi", "comms", "send", "--posture", "none", to, text],
                                  capture_output=True, text=True)
            with open(os.path.join(home, "opencode-%s.sent" % name), "a") as f:
                f.write("exit %d\n%s%s" % (sent.returncode, sent.stdout, sent.stderr))
    fake.finish(sid)


fake_opencode.FakeOpenCode.prompt = prompt
sys.exit(fake_opencode.main(sys.argv[1:]))
'''


#: What the stub's `opencode debug config` prints: a person's config that pins the
#: default agent (`build`) to a free model. The daemon reads the agent's next request
#: from it, and a free model is a clock with no cache to lose, so a send to the agent
#: goes through though the stub keeps no `opencode.db`.
DEBUG_CONFIG = json.dumps({"agent": {"build": {"model": "opencode/minimax-m3.1-flash-free"}}})


class OnPty:
    """One `moxi-comms-opencode` on its own pty, as a terminal runs it: the window takes the
    wrapper's terminal, so it will not run without one."""

    def __init__(self, argv, env, cwd):
        import fcntl
        import termios

        master, slave = os.openpty()
        self.fd = master
        self.proc = subprocess.Popen(
            argv, env=env, cwd=cwd, stdin=slave, stdout=slave, stderr=slave,
            start_new_session=True, preexec_fn=lambda: fcntl.ioctl(0, termios.TIOCSCTTY, 0))
        os.close(slave)
        self.out = bytearray()
        self._reader = threading.Thread(target=self._read, daemon=True)
        self._reader.start()

    def _read(self):
        while True:
            try:
                chunk = os.read(self.fd, 4096)
            except OSError:
                return
            if not chunk:
                return
            self.out.extend(chunk)

    def text(self) -> str:
        return bytes(self.out).decode(errors="replace")

    def send_signal(self, sig):
        self.proc.send_signal(sig)

    def wait(self, timeout=None):
        try:
            return self.proc.wait(timeout=timeout)
        finally:
            if self.proc.poll() is not None:
                self._reader.join(timeout=2)
                try:
                    os.close(self.fd)
                except OSError:
                    pass

    def kill(self):
        if self.proc.poll() is None:
            self.proc.kill()


#: The terminal a Windows agent runs in: the first process of a new console, which turns
#: Ctrl-C back on (the ssh session a test machine runs tests under starts everything with
#: it off, and a console passes that on), runs the wrapper with the console's input and
#: its output to a file, ignores Ctrl-C itself, and exits with the wrapper's status.
TERMINAL = textwrap.dedent("""\
    import ctypes, signal, subprocess, sys
    ctypes.WinDLL("kernel32").SetConsoleCtrlHandler(None, False)
    with open("CONIN$", "r+b", buffering=0) as conin, open(sys.argv[1], "wb") as out:
        proc = subprocess.Popen(sys.argv[2:], stdin=conin, stdout=out,
                                stderr=subprocess.STDOUT)
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        sys.exit(proc.wait())
    """)

#: Run attached to an agent's console: a Ctrl-C to every process in it.
CTRL_C = textwrap.dedent("""\
    import ctypes, sys
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.FreeConsole()
    if not k.AttachConsole(int(sys.argv[1])):
        raise SystemExit(f"attach: {ctypes.get_last_error()}")
    k.SetConsoleCtrlHandler(None, True)
    if not k.GenerateConsoleCtrlEvent(0, 0):
        raise SystemExit(f"ctrl-c: {ctypes.get_last_error()}")
    """)


class OnConsole:
    """One `moxi-comms-opencode` in a console of its own (hidden: a test machine's session
    has no desktop), as a terminal runs it on Windows; it stops on a Ctrl-C there, which
    ends its window."""

    def __init__(self, argv, env, cwd, out_path):
        self.out_path = out_path
        self.proc = subprocess.Popen([sys.executable, "-c", TERMINAL, str(out_path), *argv],
                                     env=env, cwd=cwd,
                                     creationflags=subprocess.CREATE_NEW_CONSOLE)

    def text(self) -> str:
        return self.out_path.read_bytes().decode(errors="replace") \
            if self.out_path.exists() else ""

    def stop(self) -> None:
        subprocess.run([sys.executable, "-c", CTRL_C, str(self.proc.pid)], check=True,
                       timeout=30)

    def wait(self, timeout=None):
        return self.proc.wait(timeout=timeout)

    def kill(self):
        if self.proc.poll() is None:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(self.proc.pid)],
                           capture_output=True, check=False)


def run(argv, env, **kw):
    """`argv` run with `env`, its program found on `env`'s PATH: on Windows a bare name is
    otherwise found on this process's PATH."""
    argv = [shutil.which(argv[0], path=env["PATH"]) or argv[0], *argv[1:]]
    return subprocess.run(argv, env=env, capture_output=True, text=True, timeout=60, **kw)


def wait_for(predicate, timeout=20.0, what="it"):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.1)
    raise AssertionError(f"timed out waiting for {what() if callable(what) else what}")


def read(path: Path) -> str:
    return path.read_text() if path.exists() else ""


@pytest.fixture
def installed(fence, uv_env):
    # A short base, in the fence's short directory: the daemon's socket lives under the
    # home, and a Unix socket path is capped at 108 bytes.
    base = Path(tempfile.mkdtemp(prefix="och-", dir=fence.short))
    home = base / "home"
    home.mkdir()
    dist = base / "dist"
    wheels = {}
    for name, source_dir in REQUIRED.items():
        out = dist / name
        build = subprocess.run([UV, "build", "--wheel", "--out-dir", str(out),
                                str(source_dir)],
                               capture_output=True, text=True, timeout=300, env=uv_env)
        assert build.returncode == 0, build.stderr
        [wheels[name]] = out.glob("*.whl")
    wheel = wheels["moxi-comms"]
    venv = home / ".local" / "share" / "moxi-comms-venv"
    made = subprocess.run([UV, "venv", "--python", sys.executable, str(venv)],
                          capture_output=True, text=True, timeout=120, env=uv_env)
    assert made.returncode == 0, made.stderr
    bin_dir = venv / ("Scripts" if WINDOWS else "bin")
    py = bin_dir / ("python.exe" if WINDOWS else "python")
    # Every workspace package is named by its wheel's path, so uv takes it from that
    # file; the index is left only the third-party requirements.
    got = subprocess.run([UV, "pip", "install", "--python", str(py),
                          *(str(w) for w in wheels.values())],
                         capture_output=True, text=True, timeout=300, env=uv_env)
    assert got.returncode == 0, got.stderr
    listed = subprocess.run([str(py), "-c", "import importlib.metadata as m, json; print("
                             "json.dumps({d.metadata['Name']: d.version "
                             "for d in m.distributions()}))"],
                            capture_output=True, text=True, check=True).stdout
    ours = {_normal(n): v for n, v in json.loads(listed).items()
            if _normal(n) in MEMBERS}
    assert ours == {n: _project(d)["version"] for n, d in REQUIRED.items()}, ours
    site = subprocess.run([str(py), "-c", "import sysconfig; "
                           "print(sysconfig.get_path('purelib'))"],
                          capture_output=True, text=True, check=True).stdout.strip()
    (Path(site) / "sitecustomize.py").write_text(AUDIT_HOOK)

    fakebin = home / "fakebin"
    fakebin.mkdir()
    if WINDOWS:
        system_root = os.environ["SYSTEMROOT"]
        env = {
            "HOME": str(home),
            "USERPROFILE": str(home),
            "WIN_PD_OVERRIDE_APPDATA": str(home / "AppData" / "Roaming"),
            "WIN_PD_OVERRIDE_LOCAL_APPDATA": str(home / "AppData" / "Local"),
            "PATH": os.pathsep.join([str(bin_dir), str(fakebin),
                                     os.path.join(system_root, "System32"), system_root]),
            "PATHEXT": os.environ.get("PATHEXT", ".COM;.EXE;.BAT;.CMD"),
            "SYSTEMROOT": system_root,
            "TEMP": str(home / "tmp"),
            "TMP": str(home / "tmp"),
        }
    else:
        env = {
            "HOME": str(home),
            "PATH": f"{bin_dir}:{fakebin}:/usr/bin:/bin",
            "LANG": "C.UTF-8",
            "TMPDIR": str(home / "tmp"),
            "XDG_CONFIG_HOME": str(home / ".config"),
            "XDG_DATA_HOME": str(home / ".local" / "share"),
            "XDG_STATE_HOME": str(home / ".local" / "state"),
            "XDG_CACHE_HOME": str(home / ".cache"),
            "XDG_RUNTIME_DIR": str(home / "run"),
        }
    env.update({
        # A Python whose stdlib has no .pyc would write them beside the stdlib, outside
        # the home; the prefix puts every bytecode write in the home.
        "PYTHONPYCACHEPREFIX": str(home / ".cache" / "pycache"),
        "CLEAN_HOME_AUDIT": str(base / "audit.tsv"),
    })
    (home / "tmp").mkdir()
    (home / "run").mkdir(mode=0o700)
    assert not [k for k in env if k.startswith("MOXI_")]
    yield {"base": base, "home": home, "venv": venv, "bin_dir": bin_dir, "py": py,
           "env": env, "wheel": wheel}
    shutil.rmtree(base, ignore_errors=True)


@pytest.mark.skipif(not hasattr(os, "openpty"),
                    reason="the agents run on ptys, and this system has no pty; Windows "
                           "runs them in consoles in the test below")
def test_a_stranger_installs_and_two_agents_talk(installed):
    def on_pty(argv, env, cwd, name):
        return OnPty(argv, env, cwd)

    stranger_installs_and_two_agents_talk(installed, on_pty)


@pytest.mark.skipif(not WINDOWS,
                    reason="Windows' consoles; Linux and macOS run the agents on ptys in "
                           "the test above")
def test_on_windows_a_stranger_installs_and_two_agents_talk_in_consoles(installed):
    home = installed["home"]

    def on_console(argv, env, cwd, name):
        return OnConsole(argv, env, cwd, home.parent / f"{name}-console.txt")

    stranger_installs_and_two_agents_talk(installed, on_console)


def stranger_installs_and_two_agents_talk(installed, terminal):
    """The test, its agents each run by `terminal(argv, env, cwd, name)`."""
    home, env = installed["home"], installed["env"]
    bin_dir = installed["bin_dir"]
    procs = []
    stub_pids = []

    def start(*argv, spawn_env=None):
        argv = [str(bin_dir / argv[0]), *argv[1:]]
        proc = subprocess.Popen(argv, env=spawn_env or env, cwd=home,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True,
                                creationflags=subprocess.CREATE_NEW_PROCESS_GROUP
                                if WINDOWS else 0)
        procs.append(proc)
        return proc

    def stop(proc):
        """SIGTERM; on Windows an agent's Ctrl-C at its console, and the daemon's
        Ctrl-Break, the stop that reaches its handler there."""
        if isinstance(proc, OnConsole):
            proc.stop()
        else:
            proc.send_signal(signal.CTRL_BREAK_EVENT if WINDOWS else signal.SIGTERM)
        code = proc.wait(timeout=20)
        procs.remove(proc)
        return code

    def doctor_says(text):
        return text in run(["moxi", "comms", "doctor"], env, cwd=home).stdout

    try:
        # The install is the package and the workspace packages it requires, nothing
        # else: no websockets (the `codex` extra's).
        mods = run([str(installed["py"]), "-c", "import importlib.util as u; print("
                    "[m for m in ('moxi', 'websockets') if u.find_spec(m)])"],
                   env)
        assert mods.stdout.strip() == "['moxi']", mods

        # ---- Part one: the documented install, and nothing else -------------------
        # 1. `moxi comms doctor`, before anything touches the home: the local backend
        #    by default, before first-start provisioning.
        doctor = run(["moxi", "comms", "doctor"], env, cwd=home)
        assert doctor.returncode == 0, doctor.stdout + doctor.stderr
        lines = doctor.stdout.splitlines()
        assert "backend     local (the default)" in lines, doctor.stdout
        assert not any(line.startswith("slots") for line in lines), doctor.stdout
        assert str(moxi_paths.core().state_dir(env).parent) + os.sep in doctor.stdout
        assert "acme" not in doctor.stdout

        # 2. The daemon, as its unit runs it: the environment's own script, in the
        #    foreground, with no backend or root set.
        sock = home / "run" / "moxi" / "comms" / "daemon.sock"
        daemon = start("moxi-comms-daemon")
        if WINDOWS:       # a named pipe, which leaves no file
            wait_for(lambda: doctor_says("daemon      answers at "), timeout=60,
                     what="the daemon's pipe")
        else:
            wait_for(sock.exists, what="the daemon's socket")

        # 3. The daemon provisioned the names room and operator on its first start.
        doctor = run(["moxi", "comms", "doctor"], env, cwd=home)
        assert not any(line.startswith("slots") for line in doctor.stdout.splitlines())
        assert "daemon      answers at " in doctor.stdout
        # comms' one store, where comms' own path helper puts it for this environment.
        db = comms_db(env)
        assert db.is_relative_to(home), db
        conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        try:
            tables = {row[0] for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
        finally:
            conn.close()
        assert {"slots", "webhooks"}.isdisjoint(tables)

        # ---- Part two: the named fixtures the exchange needs ------------------------
        # The OpenCode roster for two identities, and the stub `opencode` on PATH,
        # where the wrapper looks for it. Neither names a backend.
        config = config_path(env).parent
        assert config.is_relative_to(home), config
        config.mkdir(parents=True, exist_ok=True)
        work = home / "work"
        work.mkdir()
        (config / "config.toml").write_text("".join(
            f'[opencode.agents."{name}"]\ncwd = {toml_string(work)}\n\n'
            for name in ("alice", "bob")))
        if WINDOWS:
            console_script(home / "fakebin", "opencode",
                           f"import sys\nsys.argv.insert(1, {str(TURNS_FAKE)!r})\n" + STUB_TURN)
        else:
            (home / "opencode_stub.py").write_text(STUB_TURN)
            stub = home / "fakebin" / "opencode"
            stub.write_text(f"#!/bin/sh\nexec {sys.executable} {home / 'opencode_stub.py'} "
                            f"{TURNS_FAKE} \"$@\"\n")
            stub.chmod(0o755)
        assert "backend" not in (config / "config.toml").read_text()

        # 4. Two OpenCode identities exchange a message through their stub servers. Each
        #    `moxi comms send` an agent makes runs inside its own session: its wrapper spawned
        #    the server with the session's claim socket. The test is the operator at
        #    their own terminal, outside every session, with the id the daemon's first
        #    start provisioned, read from the directory.
        def launch(name):
            records = home / "opencode-records" / name
            proc = terminal([str(bin_dir / "moxi-comms-opencode"), name, "--notice-hold-s", "0"],
                            {**env, "FAKE_OPENCODE_DIR": str(records),
                             "FAKE_OPENCODE_AUTO": "0", "FAKE_OPENCODE_WINDOW": "",
                             "FAKE_OPENCODE_CONFIG": DEBUG_CONFIG}, home, name)
            procs.append(proc)
            return proc, records

        def server_events(records):
            path = records / "events.jsonl"
            return [json.loads(line) for line in read(path).splitlines() if line.strip()]

        (alice, alice_rec), (bob, bob_rec) = launch("alice"), launch("bob")
        conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        try:
            [(operator_id,)] = conn.execute("SELECT user_id FROM operators").fetchall()
        finally:
            conn.close()
        operator_env = {**env, "MOXI_COMMS_OPERATOR": operator_id}
        wait_for(lambda: {"alice", "bob"} <= set(
                     run(["moxi", "comms", "agents"], env, cwd=home).stdout.split()),
                 timeout=60, what=lambda: "alice's and bob's bindings: "
                 + alice.text()[-2000:] + bob.text()[-2000:])
        for records in (alice_rec, bob_rec):
            wait_for(lambda: any(e["event"] == "window" for e in server_events(records)),
                     what=lambda: "the windows: " + alice.text()[-2000:]
                     + bob.text()[-2000:])
            stub_pids.extend(e["pid"] for e in server_events(records)
                             if e["event"] in ("serve", "window"))
        # A launch stamp alone is no live session holding a name: refused, nothing sent.
        stamped = run(["moxi", "comms", "send", "bob", "a stamp alone"],
                      {**env, "MOXI_COMMS_NAME": "alice", "MOXI_COMMS_GLOBAL": "1"},
                      cwd=home)
        assert stamped.returncode == moxi_exit.REFUSED, stamped.stdout + stamped.stderr
        assert ("this process is not inside the session that holds alice — nothing was "
                "sent.") in stamped.stdout, stamped.stdout
        sent = run(["moxi", "comms", "send", "alice", "please ping bob"], operator_env, cwd=home)
        assert sent.returncode == 0, sent.stdout + sent.stderr
        wait_for(lambda: "please ping bob" in read(home / "opencode-alice.log"),
                 what="alice's server to get the operator's message")
        wait_for(lambda: "ping from alice" in read(home / "opencode-bob.log"),
                 what=lambda: "bob's server to get alice's message: "
                 + read(home / "opencode-alice.sent"))
        wait_for(lambda: "pong from bob" in read(home / "opencode-alice.log"),
                 what=lambda: "alice's server to get bob's answer: "
                 + read(home / "opencode-bob.sent"))
        assert "a stamp alone" not in read(home / "opencode-bob.log")
        # Each sent as its own identity: the frame names the sender, not just the body
        # its turn typed.
        assert "[comms] directive from operator" in read(home / "opencode-alice.log")
        assert "[comms] from alice · msg" in read(home / "opencode-bob.log")
        assert "[comms] from bob · msg" in read(home / "opencode-alice.log")

        # 5. A clean exit on each one's stop, and everything stops.
        for proc in (alice, bob):
            assert stop(proc) == 0, proc.text()[-2000:]
        assert stop(daemon) == 0, "the daemon exits 0 on its stop"
        if WINDOWS:
            assert doctor_says("daemon      not answering at "), "and closes its pipe"
        else:
            assert not sock.exists(), "and takes its socket with it"
    finally:
        for proc in procs:
            proc.kill()
            proc.wait()
        for pid in stub_pids:
            try:
                os.kill(pid, getattr(signal, "SIGKILL", signal.SIGTERM))
            except OSError:
                pass

    # 6. Nothing outside the home. The audit log is the hook's own output, kept beside it.
    audit = installed["base"] / "audit.tsv"
    audit_lines = audit.read_text(encoding="utf-8").splitlines()
    for number, line in enumerate(audit_lines, start=1):
        fields = line.split("\t")
        before = audit_lines[number - 2] if number > 1 else None
        after = audit_lines[number] if number < len(audit_lines) else None
        assert len(fields) == 4, (f"audit line {number} has {len(fields)} fields: "
                                  f"{line!r}; before: {before!r}; after: {after!r}")
    events = [line.split("\t") for line in audit_lines]
    assert len(events) > 20, "the hook ran in the installed processes"
    # The home at its real path too: on macOS /tmp leads to /private/tmp, and a private
    # folder is made where its path leads. Windows spells a path in any case.
    allowed = tuple(os.path.normcase(p) for p in (str(home) + os.sep,
                                                  os.path.realpath(home) + os.sep,
                                                  "/dev/"))
    # The null device, and on Windows the console's own input and output, which the
    # window's terminal opens as a POSIX one opens its tty under /dev.
    devices = {os.path.abspath(name) for name in (os.devnull, *(("CONIN$", "CONOUT$")
                                                                 if WINDOWS else ()))}
    outside = sorted({(e[0], e[2], e[3]) for e in events
                      if not os.path.normcase(e[3]).startswith(allowed)
                      and e[3] not in devices | {os.devnull}})
    assert outside == [], json.dumps(outside, indent=1)
    assert not [e for e in events if "acme" in e[3]]
    # A console script on Windows is its `.exe` launcher.
    programs = {e[2].removesuffix(".exe") for e in events}
    assert {"moxi-comms-daemon", "moxi-comms-opencode", "moxi"} <= programs

    assert "moxi-comms-provision" not in programs, "the test ran no provisioning"
    assert moxi_paths.core().state_dir(env).parent.is_dir()
