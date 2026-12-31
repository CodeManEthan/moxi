"""Fixtures: rounds' config file and the projects list in the test's own Moxi home, a
second process to hold a lock, a git repo of the test's own, and the sweep's read of
open files kept to the test's own processes.

The test kit points `MOXI_ROUNDS_HOME` and `MOXI_PROJECTS_HOME` into each test's tmp, so
the config file and the projects every call reads and writes are the test's own. Every
test asks for the kit's fence by name, and the config fixtures refuse a path outside the
test's tmp, so a run the kit does not fence fails instead of writing to the real homes.
Every fixture here a test file elsewhere can borrow (by `-p conftest` or by importing it)
takes `fenced`, which checks at setup that both homes are inside the test's own tmp, so a
borrowed fixture fails before its body runs: without the kit with "fixture ... not found",
and with the kit but not its environment with `fence_in_force`'s text.
"""

from __future__ import annotations

import contextlib
import itertools
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING

import pytest

from moxi import owned
from moxi_rounds import paths

if TYPE_CHECKING:
    from lane_record import MachinesRecord


#: The variables the fence points into the test's tmp that this file's fixtures rely on:
#: rounds' home and the projects list's.
FENCED_HOMES = (paths.HOME_ENV, "MOXI_PROJECTS_HOME")


def fence_in_force(env, roots) -> str | None:
    """None when every variable of `FENCED_HOMES` is set in `env` and is inside one of
    `roots` (the test's `tmp_path` and the fence's short directory), real paths compared
    on both sides; else the text that fails the test, naming what was found."""
    real_roots = [os.path.realpath(root) for root in roots]
    found = []
    for variable in FENCED_HOMES:
        value = env.get(variable)
        if not value:
            found.append(f"{variable} is not set")
            continue
        real = Path(os.path.realpath(value))
        inside = [root for root in real_roots if real.is_relative_to(root)]
        if not inside:
            found.append(f"{variable} is {value}")
    if not found:
        return None
    return ("rounds' tests run only inside moxi-dev's test fence, which "
            "packages/rounds/conftest.py loads, and this test's MOXI_ROUNDS_HOME or "
            f"MOXI_PROJECTS_HOME is not inside its own tmp ({'; '.join(found)}). Put the "
            "test in packages/rounds/tests and run pytest from packages/rounds.")


@pytest.fixture(autouse=True)
def fenced(fence, tmp_path):
    """Every test asks for the fence by name, so a run without the test kit's plugin (a
    copy of these tests outside the package, whose root conftest.py loads it) fails each
    test at setup instead of writing to the real homes. With the kit, the test fails at
    setup unless the fence's homes are in force (`fence_in_force`). Every fixture a test
    can borrow takes this one, so the check runs before any of them. It runs once, at
    setup: a test body that moves a home afterwards is not checked here."""
    refused = fence_in_force(os.environ, (tmp_path, fence.short))
    if refused is not None:
        pytest.fail(refused, pytrace=False)
    return fence


@pytest.fixture(autouse=True)
def source_prefix(fenced, tmp_path, monkeypatch) -> Path:
    """Keep every default source-record read inside this test's temporary folder."""
    from moxi_rounds import install_steps

    prefix = tmp_path / "source-prefix"
    monkeypatch.setattr(install_steps, "sys", SimpleNamespace(prefix=str(prefix)))
    return prefix


@pytest.fixture(autouse=True)
def own_check_temp(fenced, monkeypatch) -> Path:
    """A command's temp folder goes in the test's own short directory, never the
    machine's `/tmp`, where a kept folder of a real check would be counted with a
    test's: the fence's temp folders are all too long to fit, so the short place is
    where each goes."""
    from moxi_rounds import check_temp

    monkeypatch.setattr(check_temp, "SHORT_PLACE", str(fenced.short))
    return fenced.short


def own_path(path: Path, tmp_path: Path, fence) -> Path:
    """`path`, when it is inside the test's own tmp (`tmp_path` or the fence's short
    directory); else the test fails, naming it."""
    real = Path(os.path.realpath(path))
    for root in (tmp_path, fence.short):
        if real.is_relative_to(os.path.realpath(root)):
            return path
    pytest.fail(f"the config file {path} is outside the test's own tmp "
                f"({tmp_path}, {fence.short}): the test fence is not in force",
                pytrace=False)


@pytest.fixture
def config_file(tmp_path, fenced) -> Path:
    """The test's own config file (not yet created). A path outside the test's tmp fails
    the test."""
    return own_path(paths.LAYOUT.config_file(), tmp_path, fenced)


@pytest.fixture
def write_config(config_file):
    """`write_config(text)`: write `text`, dedented, as rounds' config file; returns the
    file's path. A path outside the test's tmp fails the test before anything is
    written (through `config_file`)."""

    def write(text: str) -> Path:
        config_file.parent.mkdir(parents=True, exist_ok=True)
        config_file.write_text(textwrap.dedent(text), encoding="utf-8")
        return config_file

    return write


@pytest.fixture
def machines_record(fenced) -> MachinesRecord:
    """The test's machines record, empty until a machine is added. `lane_record` is
    imported here, not at the top, so this file loads in a folder without it."""
    from lane_record import MachinesRecord

    return MachinesRecord()


@pytest.fixture
def machines_absent(fenced, monkeypatch):
    """rounds reads machines as not installed."""
    from moxi_rounds import settings

    monkeypatch.setattr(settings, "machines_api", lambda: None)


@pytest.fixture
def add_project(fenced):
    """`add_project(key, notes_root=None)`: add the project `key` to the test's projects
    list, its root a new folder under the test's home; with no `notes_root` its record
    names no notes folder. Returns the root."""
    from moxi import cli

    def add(key: str, notes_root: Path | None = None) -> Path:
        root = Path.home() / "roots" / key
        root.mkdir(parents=True)
        assert cli.main(["projects", "add", key, "--root", str(root)]) == 0
        if notes_root is None:
            argv = ["projects", "set", key, "--no-notes-root"]
        else:
            notes_root.mkdir(parents=True, exist_ok=True)
            argv = ["projects", "set", key, "--notes-root", str(notes_root)]
        assert cli.main(argv) == 0
        return root

    return add


@pytest.fixture(autouse=True)
def page_usage_asked(fenced, monkeypatch):
    """The page's asker of usage finds no usage unless a test gives it one, so a board is
    the same whenever its gather runs; and its asks end inside the test that started them,
    so none reads a store once the test's fence is gone."""
    import threading

    from moxi_rounds import page_usage

    made = page_usage.Asker.__init__

    def without_usage(self, *, usage=lambda: None, **given):
        made(self, usage=usage, **given)

    monkeypatch.setattr(page_usage.Asker, "__init__", without_usage)
    yield
    for one in threading.enumerate():
        if one.name == "rounds page usage":
            one.join(30)


@pytest.fixture
def without_notes(fenced, monkeypatch):
    """The notes module reads as not installed."""
    from moxi import modules

    installed = modules.available
    monkeypatch.setattr(modules, "available",
                        lambda name: name != "notes" and installed(name))


_HOLDER = textwrap.dedent("""
    import os
    import sys
    from moxi import files
    with files.lock(sys.argv[1]):
        print("held", os.getpid(), flush=True)
        sys.stdin.read()
""")


@pytest.fixture
def holder(fenced):
    """`holder(path)`: a real process that holds the lock on `path` until the test ends.
    Returns the process, with `own_pid` the pid it reports itself, which is the pid the
    lock records: on Windows a venv's python.exe starts the interpreter as its child, so
    `Popen.pid` is not it. A thread can't stand in: the lock refuses a second taker in
    its own process outright."""
    procs = []

    def start(path):
        proc = subprocess.Popen([sys.executable, "-c", _HOLDER, str(path)],
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        procs.append(proc)
        said, _, pid = proc.stdout.readline().strip().partition(" ")
        assert said == "held"
        proc.own_pid = int(pid)
        return proc

    yield start
    for proc in procs:
        if not proc.stdin.closed:
            proc.communicate(timeout=30)
            continue
        # A test closed stdin to let the lock go; before Python 3.13, communicate
        # flushes stdin first and raises on a closed one.
        proc.wait(timeout=30)
        proc.stdout.close()


#: The sweep's read of open files as rounds ships it, kept before any test narrows it.
PLAIN_OPEN_FILES_READ = owned._OPEN_FILES_READ


def own_processes_read(pid: int) -> str:
    """Code put before the sweep's read of open files so it reads only the processes
    under the process `pid`, at any depth."""
    return ("import psutil as _psutil\n"
            "_every_process = _psutil.process_iter\n"
            "def _own_processes(*args, **kwargs):\n"
            f"    own = {{one.pid for one in _psutil.Process({pid}).children(recursive=True)}}\n"
            "    return [one for one in _every_process(*args, **kwargs) if one.pid in own]\n"
            "_psutil.process_iter = _own_processes\n")


@pytest.fixture(autouse=True)
def own_processes_only(fenced, monkeypatch) -> str:
    """The sweep's read of open files, which `finish`, `drop` and the sweep run, reads
    only the processes this test's process runs, so no test reads another test's. On
    Windows the read names each file handle of a process through a copy of the handle;
    while the copy is open, a git that has just written an object to a temp file can't
    rename it, and fails with "unable to write file ...: Permission denied". Under xdist
    the other workers' git processes are the user's too. Gives the read as shipped."""
    monkeypatch.setattr(owned, "_OPEN_FILES_READ",
                        own_processes_read(os.getpid()) + PLAIN_OPEN_FILES_READ)
    return PLAIN_OPEN_FILES_READ


#: Whether `GitRepo.git` traces each git command it runs (`GIT_TRACE`) and, when one
#: fails, adds `traced_failure` to the failure: on Windows, where git's writes to a
#: repo's objects have failed with "Permission denied".
TRACE_GIT = sys.platform == "win32"
#: The lines of git's trace, and the entries under the objects folder, a failure shows.
TRACE_LINES = 400


def traced_failure(repo: GitRepo, trace: Path) -> str:
    """What a failed git command of `repo`'s adds to its failure: the git version, the
    end of its trace, each entry under the repo's objects folder with its mode, its
    read-only flag and its Windows attributes, each process with a file open there, and
    each git process still running."""
    said = [f"git: {_git_out(['git', '--version'])}"]
    lines = trace.read_text(encoding="utf-8", errors="replace").splitlines() \
        if trace.exists() else []
    said.append(f"-- GIT_TRACE ({len(lines)} lines, the last {TRACE_LINES} shown):")
    said.extend(lines[-TRACE_LINES:])
    common = _git_out(["git", "-C", str(repo.root), "rev-parse", "--git-common-dir"])
    objects_dir = (repo.root / common / "objects").resolve() if common else None
    if objects_dir is None or not objects_dir.is_dir():
        said.append(f"-- no objects folder found ({common or 'git named no git dir'})")
        return "\n".join(said)
    said.append(f"-- {objects_dir}: mode, read-only, attributes, entry")
    said.extend(_entries(objects_dir)[:TRACE_LINES])
    said.append(f"-- processes with a file open under {objects_dir}, and git processes:")
    said.extend(_holders(objects_dir))
    return "\n".join(said)


def _git_out(argv: list[str]) -> str:
    done = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8",
                          check=False)
    return done.stdout.strip() or done.stderr.strip()


def _entries(top_dir: Path) -> list[str]:
    """`top_dir` and each entry under it: its mode, whether it is read-only (Windows'
    attribute, else no write bit for its owner), its Windows attributes, and its path."""
    paths = [top_dir]
    for where, dir_names, file_names in os.walk(top_dir):
        paths.extend(Path(where) / name for name in sorted(dir_names) + sorted(file_names))
    said = []
    for path in paths:
        try:
            found = path.lstat()
        except OSError as exc:
            said.append(f"  ? {path.relative_to(top_dir)}: {exc}")
            continue
        attributes = getattr(found, "st_file_attributes", None)
        read_only = (bool(attributes & stat.FILE_ATTRIBUTE_READONLY)
                     if attributes is not None else not found.st_mode & stat.S_IWUSR)
        said.append(f"  {stat.filemode(found.st_mode)} read-only={read_only} "
                    f"attributes={'-' if attributes is None else hex(attributes)} "
                    f"{path.relative_to(top_dir)}")
    return said


def _holders(top_dir: Path) -> list[str]:
    """Each process with a file open under `top_dir`, read as the sweep reads open files
    (in a child, bounded), and each git process still running."""
    import psutil

    under = os.path.normcase(str(top_dir)) + os.sep
    said = []
    try:
        done = subprocess.run([sys.executable, "-I", "-c", PLAIN_OPEN_FILES_READ,
                               str(os.getpid())], capture_output=True, text=True,
                              timeout=owned.OPEN_FILES_TIMEOUT_S, check=False)
        rows = json.loads(done.stdout) if done.returncode == 0 else None
    except (subprocess.TimeoutExpired, OSError, ValueError) as exc:
        done, rows = None, None
        said.append(f"  open files not read: {exc}")
    if done is not None and rows is None:
        said.append(f"  open files not read: {done.stderr.strip()[-400:]}")
    for pid, _made, used in rows or ():
        held = [one for one in used if os.path.normcase(one).startswith(under)]
        if held:
            said.append(f"  pid {pid}: {', '.join(held)}")
    for one in psutil.process_iter():
        try:
            name = one.name()
        except (psutil.AccessDenied, psutil.ZombieProcess):
            name = None
        except (psutil.NoSuchProcess, SystemError):
            continue
        if "git" not in (name or "").lower():
            continue
        try:
            argv = one.cmdline()
        except (psutil.AccessDenied, psutil.ZombieProcess):
            argv = None
        except (psutil.NoSuchProcess, SystemError):
            continue
        said.append(f"  git still running: {one.pid} {argv}")
    return said


@pytest.fixture
def only_git(fenced, tmp_path, monkeypatch):
    """`only_git(code)`: the only git on PATH is a stand-in that runs the Python `code`;
    with None there is no git."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()

    def stand_in(code: str | None) -> None:
        if code is not None:
            from moxi_dev.testing import console_script

            console_script(bin_dir, "git", code)
        monkeypatch.setenv("PATH", str(bin_dir))

    return stand_in


class GitRepo:
    """A git repo for one test, at `root`, with one commit on `main`. `git(...)` runs git
    there and gives what it printed, stripped. The environment is built from nothing but
    PATH, so neither the user's git config nor a `GIT_` variable of the run reaches it,
    and each commit's date is a second after the one before."""

    _clock = itertools.count(1)

    def __init__(self, root: Path):
        self.root = Path(root)

    def env(self) -> dict[str, str]:
        when = f"{1_700_000_000 + next(self._clock)} +0000"
        return {"PATH": os.environ.get("PATH", ""), "HOME": str(self.root.parent),
                "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
                "GIT_AUTHOR_NAME": "coder", "GIT_AUTHOR_EMAIL": "coder@example.test",
                "GIT_COMMITTER_NAME": "coder", "GIT_COMMITTER_EMAIL": "coder@example.test",
                "GIT_AUTHOR_DATE": when, "GIT_COMMITTER_DATE": when}

    def git(self, *args: str) -> str:
        """Run git in the repo; a failure fails the test with what git said, and where
        `TRACE_GIT` holds, with what `traced_failure` adds."""
        env = self.env()
        trace = None
        if TRACE_GIT:
            handle, trace = tempfile.mkstemp(prefix="git-trace-", suffix=".txt")
            os.close(handle)
            env["GIT_TRACE"] = trace
        try:
            done = subprocess.run(["git", "-C", str(self.root), *args], env=env,
                                  capture_output=True, text=True, encoding="utf-8",
                                  check=False)
            if done.returncode != 0:
                said = f"git {' '.join(args)}: {done.stderr}"
                if trace is not None:
                    said += "\n" + traced_failure(self, Path(trace))
                pytest.fail(said)
        finally:
            if trace is not None:
                with contextlib.suppress(OSError):
                    os.unlink(trace)
        return done.stdout.strip()

    def rev(self, ref: str = "HEAD") -> str:
        return self.git("rev-parse", f"{ref}^{{commit}}")

    def commit(self, name: str, text: str | None = None) -> str:
        """Write `text` (else `name`) to the file `name`, commit it, and give the
        commit."""
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text((name if text is None else text) + "\n", encoding="utf-8")
        self.git("add", "--", name)
        self.git("commit", "-q", "-m", f"change {name}")
        return self.rev()

    def switch(self, branch: str, *, new_from: str | None = None) -> None:
        if new_from is None:
            self.git("switch", "-q", branch)
        else:
            self.git("switch", "-q", "-c", branch, new_from)

    def merge(self, ref: str, *more: str) -> str:
        """Merge `ref` into the branch checked out with a merge commit, and give it."""
        self.git("merge", "-q", "--no-ff", "--no-edit", *more, ref)
        return self.rev()


@pytest.fixture(scope="session")
def _git_template(tmp_path_factory) -> Path:
    root = tmp_path_factory.mktemp("git-template") / "repo"
    root.mkdir()
    repo = GitRepo(root)
    repo.git("init", "-q", "-b", "main")
    repo.commit("README", "a placeholder repo")
    return root


@pytest.fixture
def git_repo(fenced, _git_template, tmp_path) -> GitRepo:
    """A git repo of the test's own, copied from one made once for the run: one commit
    on `main`, which is checked out."""
    root = tmp_path / "repo"
    shutil.copytree(_git_template, root, symlinks=True)
    return GitRepo(root)


# -- the operator's words a comms message carries ----------------------------------------

#: The relay the stand-in's messages come from, and the senders it says may carry the
#: operator's words: invented names.
RELAY = "relay-app"
SENDERS = (RELAY, "helper-relay")


def operator_words(number, said=None, asked=None, *, author=RELAY, tier="standing",
                   attribution="verified", senders=SENDERS, found=True, why=None):
    """An answer as comms' `operator_words` gives one: the message `number` carries the
    quotes `said` (with `asked`), or with `said` None none that count, for `why`
    (a missing line, by default)."""
    if said is None and why is None:
        why = "it doesn't end in a ::words line."
    return SimpleNamespace(
        found=found, senders=tuple(senders), author=author if found else None,
        tier=tier if found else None, attribution=attribution if found else None,
        timestamp="2026-01-02T03:04:05Z" if found else None,
        said=None if said is None else tuple(said), asked=asked, why=why)


class FakeComms:
    """comms' API as `heard.of_message` and a reply's test read it, answering from
    `answers` (a message's number to what `operator_words` gives) and every other message
    with no words from a counted sender; `raises`, when set, is raised by the next read
    instead. `attributed` gives a message with the person mark when its number is in
    `persons`, and with no `person` key at all when `keeps_mark` is false, as an older
    daemon does. `read` holds the numbers `operator_words` was asked, in order, and
    `calls` each read as `(function, number)`; `on_read`, when set, is called with each
    number `operator_words` is asked before it is answered."""

    class DaemonOffline(Exception):
        pass

    class DaemonError(Exception):
        pass

    def __init__(self):
        self.answers: dict[int, SimpleNamespace] = {}
        self.persons: set[int] = set()
        self.keeps_mark = True
        self.read: list[int] = []
        self.calls: list[tuple[str, int]] = []
        self.raises: Exception | None = None
        self.on_read = None

    def _raise(self) -> None:
        if self.raises is not None:
            raised, self.raises = self.raises, None
            raise raised

    def attributed(self, message_id):
        number = int(message_id)
        self.calls.append(("attributed", number))
        self._raise()
        got = self.answers.get(number) or operator_words(number)
        if not got.found:
            return None
        message = {"message_id": number,
                   "author": {"name": got.author, "tier": got.tier,
                              "attribution": got.attribution},
                   "text": "", "timestamp": got.timestamp}
        if self.keeps_mark:
            message["person"] = number in self.persons
        return message

    def operator_words(self, message_id):
        number = int(message_id)
        self.read.append(number)
        self.calls.append(("operator_words", number))
        if self.on_read is not None:
            self.on_read(number)
        self._raise()
        return self.answers.get(number) or operator_words(number)


@pytest.fixture(autouse=True)
def heard_stand_in(fenced, monkeypatch) -> SimpleNamespace:
    """Every ruling's read of a comms message, answered here: comms is `FakeComms`, and
    `ruling.rule` is wrapped so that a call with a `comms:<digits>` pointer and `said`
    has that `said` moved out of the call and made the message's one quote, with no ask,
    which `rule` then copies as it is. A call with such a pointer and no `said` reads a
    message with no words. A `said` that says nothing or is past `SAID_MAX_CHARS` stays
    in the call, for `rule` to refuse as it refuses any. Gives `fake`, the comms, and
    `rule` and `comms_api`, the functions as rounds ships them."""
    from moxi_rounds import heard, pointers, ruling

    fake = FakeComms()
    real_rule, real_comms_api = ruling.rule, heard.comms_api

    def rule(*args, **kwargs):
        record, said = kwargs.get("record"), kwargs.get("said")
        if kwargs.get("answered_by") is None and pointers.shape(record) == pointers.COMMS:
            number = pointers.number(record)
            fake.answers.pop(number, None)
            if said is not None and said.strip() and len(said) <= ruling.SAID_MAX_CHARS:
                del kwargs["said"]
                fake.answers[number] = operator_words(number, (said,))
        return real_rule(*args, **kwargs)

    monkeypatch.setattr(heard, "comms_api", lambda: (fake, ""))
    monkeypatch.setattr(ruling, "rule", rule)
    return SimpleNamespace(fake=fake, rule=real_rule, comms_api=real_comms_api)


@pytest.fixture
def real_heard(heard_stand_in, monkeypatch) -> FakeComms:
    """`ruling.rule` as rounds ships it, reading `FakeComms`, whose answers the test
    sets; gives the fake."""
    from moxi_rounds import ruling

    monkeypatch.setattr(ruling, "rule", heard_stand_in.rule)
    return heard_stand_in.fake
