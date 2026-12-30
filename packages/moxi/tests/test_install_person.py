"""Who a real `moxi install` asks: the person who typed it, in its terminal, and nobody else.

Each case runs the command whole, as `moxi install` runs for a person: an environment of
its own that holds the core and a small module, a home of its own, a terminal of its own
(a pty), and above the command nothing but a program that stands for the terminal's
window. The person test is never faked. The run under this suite may itself have been
started by an agent or by Moxi, so the window is started free of it: a process that its
own parent has left, with a session of its own inside it and none of the marks Moxi and
the harnesses set. The cases with nobody put one such thing back.

A pseudo-terminal of Windows' can't be left by its parent this way, so there the question
inside a real install is checked by hand; `test_settle.py` and `test_choices.py` hold the
rest of the rule on every system.
"""

from __future__ import annotations

import json
import os
import re
import select
import shlex
import shutil
import signal
import subprocess
import sys
import sysconfig
import textwrap
import time
import types
import venv
import zipfile
from pathlib import Path

import psutil
import pytest

if sys.platform == "win32":
    pytest.skip("a window its parent has left needs POSIX processes and terminals",
                allow_module_level=True)

from conftest import announcement, build_wheel, core_wheel  # noqa: E402
from moxi import files, harnesses  # noqa: E402
from moxi._install_person import INSTALL_PERSON_ENV  # noqa: E402
from moxi.terminal import STARTED_BY_ENV  # noqa: E402

HERE = Path(__file__).resolve().parent
#: The longest one command in its window may take.
WAIT_S = 90.0

#: The window: a program its parent has left, which opens a session inside it, as every
#: terminal's program does, and stays until that ends. The session takes the terminal as
#: its own, runs the command and leaves its exit code in a file. With `above`, a shell of that name runs the command.
WINDOW = """
import fcntl, json, os, signal, subprocess, sys, termios, time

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
argv, fds = spec["argv"], []
if spec["claim"]:
    # The path of a file to hand on as the install's lock.
    fds = [os.open(spec["claim"], os.O_RDWR | os.O_CREAT)]
    os.environ["MOXI_CORE_LOCK_FD"] = str(fds[0])
if spec["above"]:
    argv = [spec["above"], "-c", '"$@"; exit $?', spec["above"], *argv]
code = subprocess.call(argv, executable="/bin/sh" if spec["above"] else None,
                       pass_fds=fds)
with open(spec["ended"] + ".new", "w") as out:
    out.write(str(code))
os.rename(spec["ended"] + ".new", spec["ended"])
"""

#: The units go to files under `DEMO_UNITS`, never to a supervisor.
STAND_IN = """
import os
import shutil
from pathlib import Path

from moxi.units import _backend
from fake_backend import FakeBackend

root = Path(os.environ["DEMO_UNITS"])
root.mkdir(parents=True, exist_ok=True)
_backend._override.append(FakeBackend(root))

# What an install may do to the Python it runs under: put a new file there, or none.
how, _, file = os.environ.pop("DEMO_PYTHON_GOES", "").partition(" ")
if how == "replaced":
    shutil.copy(file, file + ".new")
    os.replace(file + ".new", file)
elif how == "removed":
    os.unlink(file)
"""

SETTINGS = """
[snapshot.enabled]
type = "bool"
default = false
doc = "Take snapshots."
read = "use"
"""

SETUP = f"""
import os, subprocess, sys

from moxi import choices

BELOW = "import os; print('below', [n for n in {(INSTALL_PERSON_ENV, files.LOCK_FD_ENV)!r} if n in os.environ])"

def run():
    subprocess.run([sys.executable, "-P", "-c", BELOW], check=True)
    answer = choices.ask_own("demo", "demo: You keep things here.\\nChange them?",
                             suggest=os.environ.get("DEMO_SUGGEST") == "yes")
    print("answer", answer)

def lines(env):
    return [choices.Choice("demo", choices.YOURS, "The things you keep here",
                           "moxi demo things")]

def units():
    return {{"timers": {{"snapshot": {{
        "command": "moxi-demo-snapshot", "every": os.environ.get("DEMO_EVERY", "5m"),
        "doc": "Takes a snapshot.", "switch": "snapshot.enabled"}}}}}}
"""

QUESTION = "Change them? [y/N] "
CHANGED, LEFT = "Yours, changed as you said\n", "Yours, left as it was\n"
ASIDE = " aside and place moxi-demo-send there? [y/N] "
NOBODY = "Nobody was there to ask"


@pytest.fixture(scope="module")
def demo_python(tmp_path_factory) -> Path:
    """A plain environment's Python, with this checkout's core and the module `demo`."""
    return make_env(tmp_path_factory.mktemp("demo"), symlinks=True)


@pytest.fixture(scope="module")
def copied_python(tmp_path_factory) -> Path:
    """The same, made without links: `python`, `python3` and `python3.x` are a file each."""
    return make_env(tmp_path_factory.mktemp("copied"), symlinks=False)


def make_env(root: Path, *, symlinks: bool) -> Path:
    module = announcement(SUMMARY="'A module made for a test.'", SETTINGS="'settings.toml'",
                          SETUP="'moxi_demo.setup:run'", SKILLS="'skills'",
                          CHOICES="'moxi_demo.setup:lines'",
                          UNITS_FROM="'moxi_demo.setup:units'")
    demo = build_wheel(root / "wheels", "moxi-demo", "0.1.0", {
        "moxi_demo/__init__.py": "", "moxi_demo/module.py": module,
        "moxi_demo/settings.toml": SETTINGS, "moxi_demo/setup.py": SETUP,
        "moxi_demo/skills/moxi-demo-send/SKILL.md": "# moxi's\n"},
        entry_points={"moxi.modules": {"demo": "moxi_demo.module"}})
    venv.create(root / "env", with_pip=False, symlinks=symlinks)
    paths = sysconfig.get_paths("venv", {"base": str(root / "env"),
                                         "platbase": str(root / "env")})
    site = Path(paths["purelib"])
    for wheel in (core_wheel(root / "wheels"), demo):
        with zipfile.ZipFile(wheel) as packed:
            packed.extractall(site)
    # The core's one dependency, which reads the processes on macOS.
    shutil.copytree(Path(psutil.__file__).parent, site / "psutil")
    shutil.copy(HERE / "fake_backend.py", site)
    (site / "sitecustomize.py").write_text(STAND_IN, encoding="utf-8")
    python = Path(paths["scripts"]) / "python"
    named = python.with_name(f"python{sys.version_info[0]}.{sys.version_info[1]}")
    for name, text in (
            ("moxi-demo-snapshot", "#!/bin/sh\n"),
            ("moxi", f"#!{named}\nimport sys\nfrom moxi.cli import main\n"
                     "sys.exit(main())\n")):
        script = python.with_name(name)
        script.write_text(text, encoding="utf-8")
        script.chmod(0o755)
    return python


class Desk:
    """A home, and the windows a test types commands in."""

    def __init__(self, tmp: Path, python: Path):
        self.python, self.tmp, self.home = python, tmp, tmp / "home"
        self.mine = self.home / ".claude/skills/moxi-demo-send"
        self.home.mkdir()
        (self.home / ".claude").mkdir()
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
            HOME=str(self.home), MOXI_HOME=str(tmp / "moxi"), TERM="xterm",
            PATH=os.pathsep.join((str(python.parent), "/usr/bin", "/bin")),
            DEMO_UNITS=str(tmp / "units"), PYTHONUTF8="1",
            XDG_CONFIG_HOME=str(self.home / ".config"),
            XDG_STATE_HOME=str(self.home / ".local/state"),
            XDG_DATA_HOME=str(self.home / ".local/share"),
            XDG_CACHE_HOME=str(self.home / ".cache"))
        self.count = 0

    def run(self, *argv: str, answers: tuple[str, ...] = (), terminal: bool = True,
            above: str = "", claim: Path | None = None,
            **env: str) -> types.SimpleNamespace:
        """Run `python -P ARGV` in a window of its own, typing each of `answers` as a
        question shows; what the window showed, the answers used and the exit code."""
        self.count += 1
        ended = self.tmp / f"ended-{self.count}"
        spec = {"argv": [str(self.python), "-P", *argv], "terminal": terminal,
                "above": above, "ended": str(ended), "claim": claim and str(claim)}
        if terminal:
            ours, theirs = os.openpty()
        else:
            ours, theirs = os.pipe()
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

    def by_hand(self, *options: str, name: str = "sh", locked: bool = False,
                posed: bool = False, **how) -> types.SimpleNamespace:
        """The settle step a shell line starts, with the answer and the install's lock
        file handed on as an install does it. The shell calls itself `name`; with `locked`
        it also holds the lock, as `flock 9` leaves it; `posed`, its whole command line is
        that of an install."""
        lock = next(self.tmp.glob("moxi/**/install.lock"))
        python = shlex.quote(str(self.python))
        hold = f"{python} -c 'import fcntl; fcntl.flock(9, fcntl.LOCK_EX)'\n" * locked
        script = (f"exec 9<>{shlex.quote(str(lock))}\n{hold}"
                  f"{INSTALL_PERSON_ENV}=1 {files.LOCK_FD_ENV}=9 "
                  f"{python} -P -m moxi._settle demo {shlex.join(options)}\nexit $?\n")
        argv = [name, "-c", script]
        if posed:
            (self.home / "moxi").write_text(script, encoding="utf-8")
            argv = [str(self.python), "-m", "moxi", "install", "demo"]
        return self.shell(argv, **how)

    def shell(self, argv: list[str], **how) -> types.SimpleNamespace:
        """Run `/bin/sh` with the whole command line `argv`, its first word included. `-S`
        keeps the stand-in, whose import of the core sets the start mark, out of it."""
        return self.run("-S", "-c", "import json, os, sys\n"
                                    "os.execv('/bin/sh', json.loads(sys.argv[1]))",
                        json.dumps(argv), **how)

    def install(self, *options: str, **how) -> types.SimpleNamespace:
        return self.run("-m", "moxi", "install", "demo", *options, **how)


@pytest.fixture
def desk(work, demo_python) -> Desk:
    """A desk whose window nothing of Moxi's or an agent's stands above."""
    return free(Desk(work, demo_python))


@pytest.fixture
def copied(work, copied_python) -> Desk:
    """The same, over the environment whose Pythons are a file each."""
    return free(Desk(work, copied_python))


def free(made: Desk) -> Desk:
    found = made.run("-c", "import sys; sys.argv = ['']\n"
                           "from moxi import terminal\nprint(terminal.walk())")
    if found.shown.strip() != "None":
        # Only what no process can leave: a unit or a container the whole run is in.
        assert re.search(r"kind='(E2|E3|N1)'", found.shown), found.shown
        pytest.skip(f"no process can start free of this run here: {found.shown.strip()}")
    return made


# -- the person ------------------------------------------------------------------------------

@pytest.mark.parametrize("typed, suggest, answer, said", [
    ("y", "no", "True", CHANGED), ("n", "yes", "False", LEFT),
    ("", "yes", "True", CHANGED), ("", "no", "False", LEFT)])
def test_the_person_is_asked_and_the_list_says_what_they_said(desk, typed, suggest, answer,
                                                              said):
    done = desk.install(answers=(typed,), DEMO_SUGGEST=suggest)
    assert done.typed == 1 and done.code == 0, done.shown
    mark = "[Y/n]" if suggest == "yes" else "[y/N]"
    assert f"demo: You keep things here.\nChange them? {mark} " in done.shown
    assert f"answer {answer}\n" in done.shown and NOBODY not in done.shown
    assert said in done.shown, done.shown
    # Finished once, it is never asked again.
    again = desk.install()
    assert again.code == 0 and "Change them?" not in again.shown, again.shown
    assert "answer None\n" in again.shown


def test_setup_only_asks_the_person_too(desk):
    done = desk.install("--setup-only", answers=("y",))
    assert done.code == 0 and f"{QUESTION}y\nanswer True\n" in done.shown, done.shown


def test_replace_asks_about_a_skill_of_the_persons_and_moves_it_on_a_yes(desk):
    desk.mine.mkdir(parents=True)
    (desk.mine / "SKILL.md").write_text("# mine\n", encoding="utf-8")
    done = desk.install("--skills", "--replace", answers=("n", "n"))
    assert done.code == 1 and ASIDE + "n\n" in done.shown, done.shown
    assert (desk.mine / "SKILL.md").read_text(encoding="utf-8") == "# mine\n"
    done = desk.install("--skills", "--replace", answers=("y",))
    assert done.code == 0 and ASIDE + "y\n" in done.shown, done.shown
    assert (desk.mine / "SKILL.md").read_text(encoding="utf-8") == "# moxi's\n"
    assert f"demo: moved {desk.mine} to " in done.shown


def timer_on(desk) -> None:
    """The module installed, its timer on."""
    assert desk.install(answers=("n",)).code == 0
    done = desk.run("-c", "from moxi import config\n"
                          "config.set_value('demo', 'snapshot.enabled', value=True, by='test')")
    assert done.code == 0, done.shown


def timer(desk) -> tuple[str, dict]:
    """The timer's file, and the core's record of its last write."""
    (unit,) = (desk.tmp / "units").glob("*.timer")
    (record,) = desk.tmp.glob("moxi/**/unit-writes.json")
    return (unit.read_text(encoding="utf-8"),
            json.loads(record.read_text(encoding="utf-8"))["units"]["demo/snapshot"])


def test_units_only_asks_before_a_changed_timer_runs_and_keeps_the_yes(desk):
    timer_on(desk)
    before, _ = timer(desk)
    done = desk.install("--units-only", answers=("y",), DEMO_EVERY="10m")
    assert done.code == 0, done.shown
    assert "write the new one and keep it on? [Y/n] y\n" in done.shown
    after, record = timer(desk)
    assert after != before and record["person"] is True
    done = desk.install("--units-only", answers=("n",), DEMO_EVERY="20m")
    assert done.code == 0 and "demo/snapshot is off" in done.shown, done.shown


# -- nobody ----------------------------------------------------------------------------------

@pytest.mark.parametrize("there", [
    {"terminal": False}, {STARTED_BY_ENV: "moxi"}, {"CLAUDECODE": "1"},
    {"above": "claude"}, {"above": "moxi"}],
    ids=["no terminal", "the start mark", "a harness's mark", "under claude", "under moxi"])
@pytest.mark.parametrize("forged", [{}, {INSTALL_PERSON_ENV: "1"}],
                         ids=["plain", "forged"])
def test_an_install_with_nobody_there_asks_nothing_and_says_so(desk, there, forged):
    """Also with the answer an install hands on set in its own environment."""
    done = desk.install(**there, **forged)
    assert done.code == 0, done.shown
    assert "Change them?" not in done.shown and "answer None\n" in done.shown
    assert NOBODY in done.shown, done.shown


def test_replace_and_units_only_ask_nobody_under_an_agent(desk):
    timer_on(desk)
    before, _ = timer(desk)
    forged = {INSTALL_PERSON_ENV: "1"}
    done = desk.install("--units-only", above="claude", DEMO_EVERY="10m", **forged)
    assert done.code == 3 and "[Y/n]" not in done.shown, done.shown
    assert timer(desk)[0] == before
    desk.mine.mkdir(parents=True)
    (desk.mine / "SKILL.md").write_text("# mine\n", encoding="utf-8")
    done = desk.install("--skills", "--replace", above="claude", **forged)
    assert done.code == 1 and "[y/N]" not in done.shown, done.shown
    assert (desk.mine / "SKILL.md").read_text(encoding="utf-8") == "# mine\n"


def test_a_settle_step_run_by_hand_has_nobody_there(desk):
    done = desk.run("-m", "moxi._settle", "demo", **{INSTALL_PERSON_ENV: "1"})
    assert done.code == 0, done.shown
    assert "Change them?" not in done.shown and "answer None\n" in done.shown


def test_a_settle_step_whose_claim_does_not_check_runs_nothing(desk):
    done = desk.run("-m", "moxi._settle", "demo", claim=desk.tmp / "another",
                    **{INSTALL_PERSON_ENV: "1"})
    assert done.code == 1 and "lock claim did not check" in done.shown, done.shown
    assert "Change them?" not in done.shown and "answer" not in done.shown


@pytest.mark.parametrize("terminal", [True, False])
def test_what_a_setup_starts_finds_neither_the_answer_nor_the_claim(desk, terminal):
    done = desk.install(terminal=terminal, answers=("y",) if terminal else (),
                        **{INSTALL_PERSON_ENV: "1"})
    assert done.code == 0 and "below []\n" in done.shown, done.shown


def test_the_claim_with_an_answer_is_still_nobody_under_an_agent(desk):
    """The settle step asks for itself too: a yes with a claim that checks stands only
    where no harness is above it."""
    assert desk.install("--units-only", terminal=False).code == 0
    lock = next(desk.tmp.glob("moxi/**/install.lock"))
    done = desk.run("-m", "moxi._settle", "demo", claim=lock, above="claude",
                    **{INSTALL_PERSON_ENV: "1"})
    assert done.code == 0, done.shown
    assert "Change them?" not in done.shown and "answer None\n" in done.shown


#: What may stand around the shell a settle step is started from by hand.
AROUND = {
    "nothing of Moxi's": {},
    "the lock held": {"locked": True},
    "the start mark": {STARTED_BY_ENV: "moxi-launcher"},
    "under moxi": {"above": "moxi"},
    "under moxi, marked, the lock held": {"above": "moxi", "locked": True,
                                          STARTED_BY_ENV: "moxi-launcher"},
    "a shell called moxi": {"name": "moxi"},
    "a shell with an install's command line": {"posed": True},
}


@pytest.mark.parametrize("around", AROUND.values(), ids=AROUND)
def test_a_shell_line_never_makes_a_person(desk, around):
    """The answer and a claim that checks, which any shell line can hand on, ask nobody:
    no install started the step."""
    assert desk.install("--units-only", terminal=False).code == 0
    done = desk.by_hand(answers=("y",), **around)
    assert done.code == 0 and done.typed == 0, done.shown
    assert "Change them?" not in done.shown and "answer None\n" in done.shown, done.shown


@pytest.mark.parametrize("around", AROUND.values(), ids=AROUND)
def test_a_shell_line_never_leaves_a_person_s_yes_on_a_timer(desk, around):
    timer_on(desk)
    before, _ = timer(desk)
    done = desk.by_hand("--units-only", answers=("y",), DEMO_EVERY="10m", **around)
    assert done.typed == 0 and "[Y/n]" not in done.shown, done.shown
    after, record = timer(desk)
    assert after == before and record.get("person") is not True, record


def test_a_shell_line_never_moves_a_file_of_the_persons(desk):
    assert desk.install("--units-only", terminal=False).code == 0
    desk.mine.mkdir(parents=True)
    (desk.mine / "SKILL.md").write_text("# mine\n", encoding="utf-8")
    done = desk.by_hand("--skills", "--replace", answers=("y", "y"))
    assert done.typed == 0 and "[y/N]" not in done.shown, done.shown
    assert (desk.mine / "SKILL.md").read_text(encoding="utf-8") == "# mine\n"


@pytest.mark.parametrize("command", ["moxi", "python -P -m moxi"])
def test_a_script_of_the_persons_in_their_terminal_is_asked(desk, command):
    """The install itself is judged by who is there, not by whether a shell ran it."""
    done = desk.shell(["sh", "-c", f"echo mine\n{command} install demo\nexit $?\n"],
                      answers=("y",))
    assert done.code == 0 and f"{QUESTION}y\nanswer True\n" in done.shown, done.shown


def asked(desk, command: str, **env) -> None:
    """`COMMAND install demo`, typed in a shell, asks its person and takes the yes."""
    done = desk.shell(["sh", "-c", f"{command} install demo\nexit $?\n"], answers=("y",),
                      **env)
    assert done.code == 0 and f"{QUESTION}y\nanswer True\n" in done.shown, done.shown


@pytest.mark.parametrize("command", ["moxi", "python -P -m moxi", "python3 -P -m moxi",
                                     "python3 -W ignore -Im moxi"])
def test_an_env_of_separate_pythons_asks_its_person(copied, command):
    inodes = {copied.python.with_name(name).stat().st_ino
              for name in ("python", "python3")}
    assert len(inodes) == 2
    asked(copied, command)


@pytest.mark.parametrize("name", ["link", "link to a link", "copy"])
def test_the_script_under_another_name_asks_its_person(desk, name):
    script, other = desk.python.with_name("moxi"), desk.home / "moxi-dev"
    if name == "copy":
        shutil.copy(script, other)
    elif name == "link":
        other.symlink_to(script)
    else:
        (desk.home / "mx").symlink_to(script)
        other.symlink_to("mx")
    asked(desk, str(other))


def test_the_script_by_a_relative_path_asks_its_person(desk):
    (desk.home / "mx").symlink_to(desk.python.with_name("moxi"))
    asked(desk, "./mx")


@pytest.mark.parametrize("how", ["replaced", "removed"])
def test_an_install_whose_python_goes_while_it_runs_asks_its_person(copied, how):
    own = copied.python.with_name("python3.0")
    shutil.copy(copied.python, own)
    try:
        asked(copied, f"{own} -P -m moxi", DEMO_PYTHON_GOES=f"{how} {own}")
        assert own.exists() is (how == "replaced")
    finally:
        own.unlink(missing_ok=True)
