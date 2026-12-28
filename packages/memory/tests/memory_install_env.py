"""A real `moxi install memory` for a test: an environment that holds this checkout's
core, memory and the three modules memory requires, a home of its own, and a terminal of
its own (a pty) with nothing above the command but a program that stands for the
terminal's window. The core's `test_install_person.py` runs its small module the same way;
its module text says why the window is a process its own parent has left.

    python = make_env(root)     the environment's Python
    desk = Desk(tmp, python)    a home, and the windows commands are typed in
    desk.install(answers=("y",))        `moxi install memory`, typing each answer

The environment is a plain one, not a workspace's: `moxi install` refuses an editable
core. Each package is copied from its `src` folder with a small `dist-info`. The units go
to files under the desk, through the stand-in backend of the core's tests, never to a
supervisor, and `moxi-memory-ingest` is a script that does nothing, so the first read
that setup starts reads nothing and leaves no process behind. POSIX only.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import select
import shutil
import subprocess
import sys
import sysconfig
import time
import tomllib
import types
import venv
from pathlib import Path

PACKAGES_DIR = Path(__file__).resolve().parents[2]
#: The stand-in backend, which lives beside the core's tests.
FAKE_BACKEND = PACKAGES_DIR / "moxi" / "tests" / "fake_backend.py"
#: The packages of the environment, by folder, and the import package each holds.
HELD = {"moxi": "moxi", "memory": "moxi_memory", "secrets": "moxi_secrets",
        "sessions": "moxi_sessions", "turns": "moxi_turns"}
#: The longest one command in its window may take.
WAIT_S = 120.0

#: The window: a program its parent has left, which opens a session inside it, as every
#: terminal's program does, and stays until that ends. The session takes the terminal as
#: its own, runs the command and leaves its exit code in a file.
WINDOW = """
import fcntl, json, os, subprocess, sys, termios, time

spec, tty = json.loads(sys.argv[1]), int(sys.argv[2])
starter = os.getpid()
if os.fork():
    os._exit(0)
while os.getppid() == starter:
    time.sleep(0.01)
if inside := os.fork():
    os.close(tty)
    os.waitpid(inside, 0)
    os._exit(0)
os.setsid()
if spec["terminal"]:
    fcntl.ioctl(tty, termios.TIOCSCTTY, 0)
for fd in (0, 1, 2):
    os.dup2(tty if fd or spec["terminal"] else os.open(os.devnull, os.O_RDONLY), fd)
if tty > 2:
    os.close(tty)
code = subprocess.call(spec["argv"])
with open(spec["ended"] + ".new", "w") as out:
    out.write(str(code))
os.rename(spec["ended"] + ".new", spec["ended"])
"""

#: The units go to files under `MEMORY_TEST_UNITS`, never to a supervisor.
STAND_IN = """
import os
from pathlib import Path

from moxi.units import _backend
from fake_backend import FakeBackend

root = Path(os.environ["MEMORY_TEST_UNITS"])
root.mkdir(parents=True, exist_ok=True)
_backend._override.append(FakeBackend(root))
"""


def _dist_info(site: Path, package_dir: Path) -> list[str]:
    """Write the `dist-info` of the package in `package_dir` into `site`: its name and
    version, what it requires outright, and its entry points. Returns its scripts."""
    project = tomllib.loads((package_dir / "pyproject.toml").read_text("utf-8"))["project"]
    name, version = project["name"], project["version"]
    info = site / f"{name.replace('-', '_')}-{version}.dist-info"
    info.mkdir()
    lines = ["Metadata-Version: 2.1", f"Name: {name}", f"Version: {version}"]
    lines += [f"Requires-Dist: {req}" for req in project.get("dependencies", ())]
    (info / "METADATA").write_text("\n".join(lines) + "\n", encoding="utf-8")
    groups = {"console_scripts": project.get("scripts", {}),
              **project.get("entry-points", {})}
    (info / "entry_points.txt").write_text("".join(
        f"[{group}]\n" + "".join(f"{key} = {value}\n" for key, value in items.items())
        for group, items in groups.items() if items), encoding="utf-8")
    (info / "RECORD").write_text("", encoding="utf-8")
    return list(project.get("scripts", {}))


def make_env(root: Path) -> Path:
    """A plain environment under `root` with the core, memory, secrets, sessions and
    turns of this checkout; its Python."""
    venv.create(root / "env", with_pip=False, symlinks=True)
    paths = sysconfig.get_paths("venv", {"base": str(root / "env"),
                                         "platbase": str(root / "env")})
    site = Path(paths["purelib"])
    python = Path(paths["scripts"]) / "python"
    named = python.with_name(f"python{sys.version_info[0]}.{sys.version_info[1]}")
    scripts = {"moxi": f"#!{named}\nimport sys\nfrom moxi.cli import main\n"
                       "sys.exit(main())\n"}
    for package, held in HELD.items():
        shutil.copytree(PACKAGES_DIR / package / "src" / held, site / held,
                        ignore=shutil.ignore_patterns("__pycache__"))
        for script in _dist_info(site, PACKAGES_DIR / package):
            scripts.setdefault(script, "#!/bin/sh\n")
    # The core's one dependency, found and not imported: memory doesn't declare it.
    found = importlib.util.find_spec("psutil")
    shutil.copytree(Path(found.origin).parent, site / "psutil",
                    ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy(FAKE_BACKEND, site)
    # A path file and not `sitecustomize`, which a system Python may bring its own of.
    (site / "memory_stand_in.py").write_text(STAND_IN, encoding="utf-8")
    (site / "memory_stand_in.pth").write_text("import memory_stand_in\n", encoding="utf-8")
    for name, text in scripts.items():
        script = python.with_name(name)
        script.write_text(text, encoding="utf-8")
        script.chmod(0o755)
    return python


class Desk:
    """A home, and the windows a test types commands in."""

    def __init__(self, tmp: Path, python: Path):
        from moxi import harnesses

        self.python, self.tmp, self.home = python, tmp, tmp / "home"
        self.home.mkdir()
        anchor = tmp / "anchor"
        runtime = tmp / "runtime"
        temp = tmp / "temp"
        for path in (anchor, runtime, temp):
            path.mkdir(mode=0o700)
        #: Claude Code's user settings file, which a test writes or leaves out.
        self.settings = self.home / ".claude" / "settings.json"
        self.window = tmp / "window.py"
        self.window.write_text(WINDOW, encoding="utf-8")
        marks = {mark for row in harnesses.known().values() for mark in row.tool_marks}
        kept = ("MOXI_TEST_RUN_PID", "MOXI_REAL_PLACES")
        self.env = {name: value for name, value in os.environ.items()
                    if name not in marks
                    and (name in kept or not name.startswith(
                        ("MOXI_", "PYTEST_", "PYTHON", "XDG_", "CLAUDE", "CODEX_", "UV_",
                         "VIRTUAL_ENV", "COV_")))}
        self.env.update(
            CLAUDE_CONFIG_DIR=str(self.settings.parent),
            CODEX_HOME=str(self.home / ".codex"),
            COPILOT_HOME=str(self.home / ".copilot"),
            GROK_HOME=str(self.home / ".grok"),
            HOME=str(self.home),
            MEMORY_TEST_UNITS=str(tmp / "units"),
            MOXI_ANCHOR_HOME=str(anchor),
            MOXI_HOME=str(tmp / "moxi"),
            MUSE_SESSIONS_DIR=str(self.home / ".local/share/muse/sessions"),
            OPENCODE_CONFIG_DIR=str(self.home / ".config/opencode"),
            PATH=os.pathsep.join((str(python.parent), "/usr/bin", "/bin")),
            PI_CODING_AGENT_DIR=str(self.home / ".pi/agent"),
            PYTHON_KEYRING_BACKEND="keyring.backends.null.Keyring",
            PYTHONUTF8="1",
            TEMP=str(temp),
            TERM="xterm",
            TMP=str(temp),
            TMPDIR=str(temp),
            XDG_CACHE_HOME=str(self.home / ".cache"),
            XDG_CONFIG_HOME=str(self.home / ".config"),
            XDG_DATA_HOME=str(self.home / ".local/share"),
            XDG_RUNTIME_DIR=str(runtime),
            XDG_STATE_HOME=str(self.home / ".local/state"))
        self.count = 0

    def run(self, *argv: str, answers: tuple[str, ...] = (), terminal: bool = True,
            **env: str) -> types.SimpleNamespace:
        """Run `python -P ARGV` in a window of its own, typing each of `answers` as a
        question shows; what the window showed, the answers used and the exit code."""
        self.count += 1
        ended = self.tmp / f"ended-{self.count}"
        spec = {"argv": [str(self.python), "-P", *argv], "terminal": terminal,
                "ended": str(ended)}
        ours, theirs = os.openpty() if terminal else os.pipe()
        try:
            subprocess.run([sys.executable, "-P", str(self.window), json.dumps(spec),
                            str(theirs)], env={**self.env, **env}, cwd=self.home,
                           pass_fds=(theirs,), stdin=subprocess.DEVNULL, check=True,
                           timeout=WAIT_S)
        finally:
            os.close(theirs)
        shown, asked_to, left = "", 0, list(answers)
        deadline = time.monotonic() + WAIT_S
        try:
            while time.monotonic() < deadline:
                if select.select([ours], [], [], 0.05)[0]:
                    try:
                        part = os.read(ours, 65536)
                    except OSError:         # Linux says so once the window is gone
                        break
                    if not part:
                        break
                    shown += part.decode("utf-8", "replace").replace("\r\n", "\n")
                    if left and re.search(r"\[[Yy]/[Nn]\] $", shown[asked_to:]):
                        asked_to = len(shown)
                        os.write(ours, left.pop(0).encode() + b"\n")
                elif ended.exists():
                    break
        finally:
            os.close(ours)              # a window still open is hung up on
        while not ended.exists() and time.monotonic() < deadline:
            time.sleep(0.02)
        assert ended.exists(), f"never ended; it showed:\n{shown}"
        return types.SimpleNamespace(shown=shown, code=int(ended.read_text()),
                                     typed=len(answers) - len(left))

    def install(self, *options: str, **how) -> types.SimpleNamespace:
        return self.run("-m", "moxi", "install", "memory", *options, **how)

    def memory(self, *argv: str, **how) -> types.SimpleNamespace:
        return self.run("-m", "moxi", "memory", *argv, **how)

    def free(self) -> str | None:
        """None when nothing of Moxi's or an agent's stands above a window here, else
        what does: a unit or a container the whole run is in, which no process can
        leave."""
        found = self.run("-c", "import sys; sys.argv = ['']\n"
                               "from moxi import terminal\nprint(terminal.walk())")
        return None if found.shown.strip() == "None" else found.shown.strip()
