from __future__ import annotations

import contextlib
import datetime as dt
import faulthandler
import hashlib
import io
import json
import os
import re
import secrets
import shlex
import shutil
import signal
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import unicodedata
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import NoReturn

import psutil
import pytest
from moxi import proc

from moxi_remote import far
from moxi_remote import sweep as near_sweep

SYSTEM = "windows" if sys.platform == "win32" else "macos" if sys.platform == "darwin" else "linux"
POSIX = SYSTEM != "windows"
VALUES = ['a"b', "", "x y", "$HOME `id` ;&|%PATH%!^ c\\\"d \\", "trail\n", "x\n\n", "-n",
          "€ ☃ ok", "{work}", "'single'"]


def _login_shells() -> list[list[str]]:
    if POSIX:
        shells = [["sh", "-c"], ["bash", "-c"], ["zsh", "-c"], ["fish", "-c"]]
    else:
        shells = [["cmd.exe", "/d", "/c"],
                  ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command"],
                  ["sh", "-c"]]
    return [shell for shell in shells if shutil.which(shell[0])]


LOGIN_SHELLS = _login_shells()


def shell_id(shell: list[str]) -> str:
    return Path(shell[0]).stem


def far_argv(login: list[str] | None = None) -> list[str] | str:
    return [*login, far.command(SYSTEM)] if login else far.command(SYSTEM)


def prepare_script(os_name: str = SYSTEM, *, run_name: str | None = None, **values):
    return far.script(os_name, "prepare", run_name=run_name or "r" + secrets.token_hex(4),
                      **values)


def invoke(action: str, *, tail: bytes = b"", timeout_s: float = 30,
           login: list[str] | None = None, env: dict[str, str] | None = None, **values):
    if action == "prepare":
        script = prepare_script(**values)
    else:
        script = far.script(SYSTEM, action, **values)
    return run_far(far_argv(login), shell=login is None, data=far.packet(script, tail),
                   timeout_s=timeout_s, env=env)


# Where a row waits. A wait on a far session that runs past its bound fails the row with
# every thread's stack in this process and each process under it, then kills those
# processes.

def where_it_waits(why: str) -> str:
    """`why`, every thread's stack in this process (faulthandler), and each process under
    this one with its parent, state, age, CPU time, threads and command line."""
    with tempfile.TemporaryFile("w+", encoding="utf-8") as fh:
        faulthandler.dump_traceback(file=fh, all_threads=True)
        fh.seek(0)
        stacks = fh.read().rstrip()
    lines = [why, "", f"Threads of this process ({os.getpid()}):", stacks, "",
             "Processes under this one:"]
    now = time.time()
    for child in psutil.Process().children(recursive=True):
        def read(what, child=child):
            try:
                return what(child)
            except psutil.Error as exc:
                return type(exc).__name__
        cpu = read(lambda c: f"{sum(c.cpu_times()[:2]):.2f} s")
        age = read(lambda c: f"{now - c.create_time():.1f} s")
        argv = read(lambda c: subprocess.list2cmdline(c.cmdline()))
        lines.append(f"  pid {child.pid} parent {read(psutil.Process.ppid)} "
                     f"{read(psutil.Process.status)} age {age} cpu {cpu} "
                     f"threads {read(psutil.Process.num_threads)}: {argv}")
    if lines[-1] == "Processes under this one:":
        lines.append("  none")
    return "\n".join(lines)


def kill_children() -> None:
    for child in psutil.Process().children(recursive=True):
        with contextlib.suppress(psutil.Error):
            child.kill()


def give_up(why: str, said: Callable[[], str] | None = None) -> NoReturn:
    """Fail the row with where it waits, and what `said` reads of the far side's stderr,
    once every process under this one is killed."""
    report = where_it_waits(why)
    kill_children()
    if said is not None:
        report += f"\n\nIts stderr:\n{said()}"
    pytest.fail(report)


def run_far(argv, *, shell: bool, data: bytes, timeout_s: float,
            env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    child = subprocess.Popen(argv, shell=shell, stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
    try:
        out, err = child.communicate(data, timeout=timeout_s)
        return subprocess.CompletedProcess(argv, child.returncode, out, err)
    except subprocess.TimeoutExpired:
        pass
    report = where_it_waits(f"{argv!r} still running after {timeout_s} s")
    kill_children()
    try:
        out, err = child.communicate(timeout=10)
    except subprocess.TimeoutExpired:
        out, err = b"", b"(its output stayed open after its processes were killed)"
    pytest.fail(f"{report}\n\nIts stdout:\n{out.decode(errors='replace')}\n"
                f"Its stderr:\n{err.decode(errors='replace')}")


def wait_far(child: subprocess.Popen, timeout_s: float,
             said: Callable[[], str] | None = None) -> int:
    try:
        return child.wait(timeout=timeout_s)
    except subprocess.TimeoutExpired:
        pass
    give_up(f"{child.args!r} still running after {timeout_s} s", said)


def said(done) -> str:
    return done.stderr.decode(errors="replace")


def marker(path: Path, *, made: str | None, tool: str = "moxi remote run",
           job: str = "case", extra: str = ""):
    path.mkdir(parents=True)
    made_line = "" if made is None else f"made={made}\n"
    (path / "moxi-work.marker").write_text(
        f"tool={tool}\njob={job}\n{made_line}{extra}", encoding="utf-8")


def stamp(hours: float) -> str:
    value = dt.datetime.now(dt.UTC) - dt.timedelta(hours=hours)
    return value.strftime("%Y-%m-%dT%H:%M:%SZ")


def sweep(work: Path, *, age_hours: int = 1, dry_run: bool = False, **kwargs):
    done = invoke("sweep", work_dir=str(work), age_hours=age_hours, dry_run=dry_run, **kwargs)
    assert done.returncode == 0, said(done)
    return done


def prepare(work: Path, *, job: str = "case", **kwargs) -> Path:
    done = invoke("prepare", work_dir=str(work), job=job, from_name="near", age_hours=1,
                  tar_bytes=0, **kwargs)
    assert done.returncode == 0, said(done)
    return Path(done.stdout.decode().strip().splitlines()[-1])


def children(work: Path) -> list[str]:
    return sorted(path.name for path in work.iterdir() if path.is_dir())


class FarRun:
    """One far run session held open from this side, as the near side holds it."""

    def __init__(self, tmp_path: Path, work: Path, run_dir: Path, words=(), env=(), *,
                 timeout_s: float = 60, silence_s: float = 60, login=None,
                 mode: str = "words", line: str = "", holder: bool = False):
        values = dict(work_dir=str(work), run_dir=str(run_dir), cwd=".", timeout_s=timeout_s,
                      silence_s=silence_s, system_temp=False, mode=mode, line=line,
                      env_count=len(env), arg_count=len(words), nonce="n0nce")
        for index, pair in enumerate(env):
            values[f"env_{index}"] = pair
        for index, word in enumerate(words):
            values[f"arg_{index}"] = word
        data = far.packet(far.script(SYSTEM, "run", **values), b"\n")
        name = uuid.uuid4().hex[:8]
        self.out_path = tmp_path / f"out-{name}"
        self.err_path = tmp_path / f"err-{name}"
        with open(self.out_path, "wb") as out_fh, open(self.err_path, "wb") as err_fh:
            if holder:
                # A process of its own holds the far stdin, so killing it outright is the
                # near side vanishing.
                code = ("import subprocess,sys,time\n"
                        "argv=sys.argv[2:] if sys.argv[1]=='list' else sys.argv[2]\n"
                        "c=subprocess.Popen(argv,shell=sys.argv[1]!='list',"
                        "stdin=subprocess.PIPE)\n"
                        "c.stdin.write(sys.stdin.buffer.read());c.stdin.flush()\n"
                        "time.sleep(300)\n")
                argv = far_argv(login)
                shape = ["list", *argv] if isinstance(argv, list) else ["line", argv]
                self.child = subprocess.Popen([sys.executable, "-c", code, *shape],
                                              stdin=subprocess.PIPE, stdout=out_fh,
                                              stderr=err_fh)
                self.child.stdin.write(data)
                self.child.stdin.close()
            else:
                # "direct" starts the far shell itself as this side's child (Windows).
                argv = far.command(SYSTEM) if login == "direct" else far_argv(login)
                self.child = subprocess.Popen(argv, shell=login is None,
                                              stdin=subprocess.PIPE, stdout=out_fh,
                                              stderr=err_fh)
                self.child.stdin.write(data)
                self.child.stdin.flush()

    def wait(self, timeout_s: float = 60) -> int:
        code = wait_far(self.child, timeout_s, said=self.stderr)
        if self.child.stdin and not self.child.stdin.closed:
            try:
                self.child.stdin.close()
            except BrokenPipeError:
                pass
        return code

    def close_stdin(self) -> None:
        self.child.stdin.close()

    def stderr(self) -> str:
        return self.err_path.read_bytes().decode(errors="replace")

    def exit_line(self) -> int | None:
        found = re.findall(r"moxi-remote-exit n0nce (-?\d+)", self.stderr())
        return int(found[-1]) if found else None


def wait_file(path: Path, run: FarRun, timeout_s: float = 30) -> str:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if path.exists() and path.read_text().endswith("\n"):
            return path.read_text()
        if run.child.poll() is not None:
            break
        time.sleep(0.05)
    give_up(f"{path.name} never written in {timeout_s} s", run.stderr)


def wait_gone(identities, timeout_s: float = 20) -> list:
    deadline = time.monotonic() + timeout_s
    alive = list(identities)
    while alive and time.monotonic() < deadline:
        alive = [identity for identity in alive if proc.alive(identity)]
        time.sleep(0.1)
    return alive


def kill_all(pids) -> None:
    for pid in pids:
        try:
            os.kill(pid, signal.SIGKILL if POSIX else signal.SIGTERM)
        except OSError:
            pass


# The line and the values.

def test_each_system_has_one_fixed_command_line():
    for system in ("linux", "macos", "windows"):
        assert far.command(system) == far.command(system)
        assert "value with spaces" not in far.command(system)
    assert far.command("linux") == far.command("macos")
    windows = far.command("windows")
    assert windows.startswith("powershell.exe ")
    assert len(windows) < 1000
    assert re.fullmatch(r"[A-Za-z0-9 .\-+/=]+", windows)
    quoted = far.command("linux").split("'")[1]
    assert not set(quoted) & {"'", "\\", "\n"}


def test_both_far_prepares_write_the_progress_line_the_near_side_knows():
    for os_name in ("linux", "windows"):
        script = prepare_script(os_name, work_dir="w", job="j", from_name="n",
                                age_hours=1, tar_bytes=1)
        assert far.PROGRESS_MARK in script.decode()


def test_each_session_sends_only_the_functions_it_uses():
    remove = far.script("linux", "remove", work_dir="w", run_dir="r").decode()
    assert "remote_remove() {" in remove
    assert "remote_prepare() {" not in remove and "remote_sweep() {" not in remove
    windows = far.script("windows", "sweep", work_dir="w", age_hours=1, dry_run=False).decode()
    assert "function Remote-Sweep(" in windows
    assert "function Remote-Wrapper(" not in windows and "Add-Type" not in windows


def run_values(tmp_path: Path, work: Path, login, words, env):
    run_dir = prepare(work, login=login)
    out = tmp_path / f"values-{uuid.uuid4().hex[:6]}.json"
    code = ("import json,os,sys\n"
            "env={k:os.environ.get(k) for k in sorted(os.environ) if k.startswith('ANSWER_')}\n"
            "open(sys.argv[1],'w',encoding='utf-8').write("
            "json.dumps({'args':sys.argv[2:],'env':env}))\n"
            "raise SystemExit(23)\n")
    run = FarRun(tmp_path, work, run_dir, [sys.executable, "-c", code, str(out), *words],
                 env, login=login)
    run.wait()
    assert run.exit_line() == 23, run.stderr()
    assert not run_dir.exists()
    return json.loads(out.read_text(encoding="utf-8"))


@pytest.mark.parametrize("login", LOGIN_SHELLS, ids=shell_id)
def test_values_arrive_byte_for_byte_under_each_login_shell(tmp_path, login):
    work = tmp_path / "far home" / "moxi-work"
    # Windows keeps no empty environment value: setting one removes the variable.
    env_values = [value for value in VALUES if value or POSIX]
    env = [f"ANSWER_{index}={value}" for index, value in enumerate(env_values)]
    found = run_values(tmp_path, work, login, VALUES, env)
    assert found["args"] == VALUES
    assert found["env"] == {f"ANSWER_{index}": value for index, value in enumerate(env_values)}


TREE_NAMES = ["dir with spaces/blob ☃.bin", "dir ☃/sub é/deep €.bin",
              "dir ☃/flat.bin", "plain.bin"]


@pytest.mark.parametrize("login", LOGIN_SHELLS, ids=shell_id)
def test_tree_bytes_arrive_with_the_same_sha256_under_each_login_shell(tmp_path, login):
    work = tmp_path / "moxi-work"
    bodies = {name: os.urandom(100_000) + b"\r\n\0\n" for name in TREE_NAMES}
    # Packed as the near side packs a tree for this system.
    sent, renames = far.tree_names(SYSTEM, TREE_NAMES)
    data = io.BytesIO()
    with tarfile.TarFile(fileobj=data, mode="w") as archive:
        for name, body in bodies.items():
            info = tarfile.TarInfo(sent[name])
            info.size = len(body)
            archive.addfile(info, io.BytesIO(body))
    names = {"names": renames} if renames else {}
    done = invoke("prepare", tail=data.getvalue(), login=login, work_dir=str(work),
                  job="sha", from_name="near; $x `y`", age_hours=24,
                  tar_bytes=len(data.getvalue()), **names)
    assert done.returncode == 0, said(done) + ("" if POSIX else tar_probe(tmp_path))
    run_dir = Path(done.stdout.decode().strip().splitlines()[-1])
    tree = run_dir / "tree"
    # A macOS far host's tar writes a decomposable name decomposed (NFD), and its file
    # system finds the file by either form, so names compare in NFC.
    found = sorted(unicodedata.normalize("NFC", path.relative_to(tree).as_posix())
                   for path in tree.rglob("*") if path.is_file())
    assert found == sorted(unicodedata.normalize("NFC", name) for name in TREE_NAMES)
    for name, body in bodies.items():
        assert hashlib.sha256((tree / name).read_bytes()).digest() == hashlib.sha256(body).digest()
    assert not (run_dir / "tree.tar").exists()
    assert "#< CLIXML" not in said(done)
    invoke("remove", work_dir=str(work), run_dir=str(run_dir))


GIT_TAR = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Git/usr/bin/tar.exe"


@pytest.mark.skipif(POSIX, reason="the far PowerShell's tar is Windows only")
@pytest.mark.parametrize("first", ["git-tar", "stand-in"])
def test_prepare_extracts_with_windows_own_tar_whatever_path_finds_first(tmp_path, monkeypatch,
                                                                         first):
    if first == "git-tar":
        if not GIT_TAR.exists():
            pytest.skip("no Git tar on this host")
        found_first = GIT_TAR.parent
    else:
        # A tar.exe that extracts nothing and exits non-zero.
        found_first = tmp_path / "stand-in"
        found_first.mkdir()
        system_dir = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
        shutil.copy(system_dir / "whoami.exe", found_first / "tar.exe")
    monkeypatch.setenv("PATH", f"{found_first};{os.environ['PATH']}")
    work = tmp_path / "moxi-work"
    data = io.BytesIO()
    with tarfile.TarFile(fileobj=data, mode="w") as archive:
        info = tarfile.TarInfo("shipped")
        info.size = 7
        archive.addfile(info, io.BytesIO(b"payload"))
    done = invoke("prepare", tail=data.getvalue(), work_dir=str(work), job="tar",
                  from_name="near", age_hours=24, tar_bytes=len(data.getvalue()))
    assert done.returncode == 0, said(done)
    run_dir = Path(done.stdout.decode().strip().splitlines()[-1])
    assert (run_dir / "tree" / "shipped").read_bytes() == b"payload"
    invoke("remove", work_dir=str(work), run_dir=str(run_dir))


def tar_probe(tmp_path: Path) -> str:
    """What this host's tar.exe does with a name outside its code page: its version, the
    code pages, each trial archive's header bytes, and what extracting each one gives."""
    system_dir = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
    tar = system_dir / "tar.exe"
    lines = ["", "", f"tar probe, {tar}:"]
    facts = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
         "& (Join-Path ([Environment]::SystemDirectory) 'tar.exe') --version; "
         "'file version ' + (Get-Item (Join-Path ([Environment]::SystemDirectory) "
         "'tar.exe')).VersionInfo.FileVersion; "
         "'ANSI code page ' + [Text.Encoding]::Default.CodePage; "
         "'OEM code page ' + [Globalization.CultureInfo]::CurrentCulture.TextInfo.OEMCodePage; "
         "'culture ' + (Get-Culture).Name + ', UI culture ' + (Get-UICulture).Name; "
         "'OS ' + [Environment]::OSVersion.VersionString"],
        capture_output=True, timeout=30)
    lines += [facts.stdout.decode(errors="replace").rstrip(),
              facts.stderr.decode(errors="replace").rstrip()]
    trials = [("pax, name outside the code page", "blob \u2603.bin", tarfile.PAX_FORMAT),
              ("pax, name inside cp1252", "blob \u00e9.bin", tarfile.PAX_FORMAT),
              ("gnu, raw UTF-8 name", "blob \u2603.bin", tarfile.GNU_FORMAT)]
    for index, (what, name, kind) in enumerate(trials):
        data = io.BytesIO()
        with tarfile.TarFile(fileobj=data, mode="w", format=kind) as archive:
            info = tarfile.TarInfo(name)
            info.size = 1
            archive.addfile(info, io.BytesIO(b"x"))
        archive_path = tmp_path / f"probe-{index}.tar"
        archive_path.write_bytes(data.getvalue())
        out_dir = tmp_path / f"probe-{index}"
        out_dir.mkdir()
        done = subprocess.run([str(tar), "-xf", str(archive_path), "-C", str(out_dir)],
                              capture_output=True, timeout=30)
        made = [ascii(path.name) for path in out_dir.iterdir()]
        raw = data.getvalue()
        lines += [f"- {what}: name {name.encode().hex()} (UTF-8), exit {done.returncode}, "
                  f"made {made}",
                  f"  stderr: {done.stderr.decode(errors='replace').strip()!r}",
                  f"  first header name field: {raw[:100].rstrip(bytes(1)).hex()}",
                  f"  first header type {raw[156:157]!r}, first data block: "
                  f"{raw[512:1024].rstrip(bytes(1))!r}"]
    return "\n".join(lines)


def test_prepare_writes_the_marker_first_and_receives_a_tree(tmp_path):
    work = tmp_path / "moxi-work"
    data = io.BytesIO()
    with tarfile.TarFile(fileobj=data, mode="w") as archive:
        info = tarfile.TarInfo("file with spaces")
        body = b"payload"
        info.size = len(body)
        archive.addfile(info, io.BytesIO(body))
    done = invoke("prepare", tail=data.getvalue(), work_dir=str(work), job="odd_job",
                  from_name="near", age_hours=24, tar_bytes=len(data.getvalue()))
    assert done.returncode == 0, said(done)
    run_dir = Path(done.stdout.decode().strip())
    lines = (run_dir / "moxi-work.marker").read_text(encoding="utf-8-sig").splitlines()
    assert lines[:3] == ["tool=moxi remote run", "job=odd_job", "from=near"]
    assert len(lines) == 4 and lines[3].startswith("made=")
    made = dt.datetime.strptime(lines[3][5:], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.UTC)
    assert abs((dt.datetime.now(dt.UTC) - made).total_seconds()) < 600
    assert (run_dir / "tree" / "file with spaces").read_bytes() == b"payload"
    removed = invoke("remove", work_dir=str(work), run_dir=str(run_dir))
    assert removed.returncode == 0, said(removed)
    assert not run_dir.exists()


@pytest.mark.parametrize("held_open", [True, False], ids=["stalled", "ended-short"])
def test_prepare_removes_its_run_dir_when_the_tree_stalls_or_ends_short(tmp_path, held_open):
    work = tmp_path / "moxi-work"
    script = prepare_script(work_dir=str(work), job="stall", from_name="near",
                            age_hours=24, tar_bytes=1000, silence_s=2)
    child = subprocess.Popen(far.command(SYSTEM), shell=True, stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    child.stdin.write(far.packet(script, b"x" * 10))
    child.stdin.flush()
    if not held_open:
        child.stdin.close()
    started = time.monotonic()
    try:
        wait_far(child, 30)
    finally:
        if not child.stdin.closed:
            child.stdin.close()
    assert child.returncode != 0
    assert time.monotonic() - started < 30
    assert children(work) == []


def one_tree(body: bytes = b"payload") -> bytes:
    data = io.BytesIO()
    with tarfile.TarFile(fileobj=data, mode="w") as archive:
        info = tarfile.TarInfo("file")
        info.size = len(body)
        archive.addfile(info, io.BytesIO(body))
    return data.getvalue()


def prepare_with_free(work: Path, tree: bytes, min_free_bytes: int,
                      free: str | None = None) -> subprocess.CompletedProcess:
    """Prepare `tree` under a floor of `min_free_bytes`. `free` replaces the far side's
    reading of the disk: a count of bytes, or "unread" for a disk it can't read."""
    script = prepare_script(work_dir=str(work), job="room", from_name="near",
                            age_hours=24, tar_bytes=len(tree), min_free_bytes=min_free_bytes)
    if free is not None and POSIX:
        body = "return 1" if free == "unread" else f"printf '{free}\\n'"
        script = script.replace(b"\nremote_prepare ",
                                f"\nremote_free_bytes() {{ {body}; }}\nremote_prepare "
                                .encode(), 1)
    elif free is not None:
        value = "$null" if free == "unread" else f"[uint64]{free}"
        script = script.replace(b"try { Remote-Prepare ",
                                f"function Remote-FreeBytes([string]$Path) {{ return {value} }}"
                                "\ntry { Remote-Prepare ".encode(), 1)
    return run_far(far.command(SYSTEM), shell=True, data=far.packet(script, tree),
                   timeout_s=30)


def test_prepare_stops_before_it_unpacks_when_the_disk_has_too_little_free(tmp_path):
    work = tmp_path / "moxi-work"
    done = prepare_with_free(work, one_tree(), 1 << 62)
    assert done.returncode == 125
    found = re.search(r"too little free space: free=(\d+) needed=(\d+)", said(done))
    assert found, said(done)
    assert int(found[1]) < int(found[2])
    assert children(work) == []


def test_prepare_needs_the_tree_and_the_floor_free(tmp_path):
    tree = one_tree(b"x" * 4000)
    # Windows' tar reads the tree from stdin; a POSIX prepare keeps the archive while it
    # unpacks it.
    needed = len(tree) + 500 if not POSIX else 2 * len(tree) + 500
    short = prepare_with_free(tmp_path / "a" / "moxi-work", tree, 500, free=str(needed - 1))
    assert short.returncode == 125
    assert f"too little free space: free={needed - 1} needed={needed}" in said(short)
    assert children(tmp_path / "a" / "moxi-work") == []
    enough = prepare_with_free(tmp_path / "b" / "moxi-work", tree, 500, free=str(needed))
    assert enough.returncode == 0, said(enough)
    run_dir = Path(enough.stdout.decode().strip().splitlines()[-1])
    assert (run_dir / "tree" / "file").read_bytes() == b"x" * 4000


@pytest.mark.parametrize("case", ["unread", "floor-0"])
def test_prepare_runs_as_before_on_a_disk_it_cannot_read_or_with_no_floor(tmp_path, case):
    work = tmp_path / "moxi-work"
    if case == "unread":
        done = prepare_with_free(work, one_tree(), 1 << 62, free="unread")
    else:
        done = prepare_with_free(work, one_tree(), 0, free="0")
    assert done.returncode == 0, said(done)
    run_dir = Path(done.stdout.decode().strip().splitlines()[-1])
    assert (run_dir / "tree" / "file").read_bytes() == b"payload"


def test_prepare_never_takes_over_an_existing_run_dir(tmp_path):
    work = tmp_path / "moxi-work"
    taken = work / "rdeadbeef"
    taken.mkdir(parents=True)
    (taken / "theirs").write_text("keep")
    done = invoke("prepare", work_dir=str(work), job="clash", from_name="near",
                  run_name=taken.name, age_hours=24, tar_bytes=0)
    assert done.returncode == 125
    assert (taken / "theirs").read_text() == "keep"
    assert not (taken / "moxi-work.marker").exists()


def test_prepare_beside_another_jobs_run_dir_names_its_own_for_its_own_job(tmp_path):
    work = tmp_path / "moxi-work"
    other = work / "r0badf00d"
    marker(other, made=stamp(0), job="other")
    run_dir = prepare(work, job="mine")
    assert run_dir.parent == work and re.fullmatch(r"r[0-9a-f]{8}", run_dir.name), run_dir
    lines = (run_dir / "moxi-work.marker").read_text(encoding="utf-8-sig").splitlines()
    assert lines[:2] == ["tool=moxi remote run", "job=mine"]
    done = invoke("remove", work_dir=str(work), run_dir=str(run_dir))
    assert done.returncode == 0, said(done)
    assert children(work) == [other.name]


# The lifeline.

LIFELINE = r"""
import os, subprocess, sys, time
out, run_dir, elsewhere = sys.argv[1], sys.argv[2], sys.argv[3]
pids = [os.getpid()]
code = ("import subprocess,sys,time;"
        "p=subprocess.Popen([sys.executable,'-c','import time;time.sleep(300)']);"
        "print(p.pid,flush=True);time.sleep(300)")
child = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE)
pids += [child.pid, int(child.stdout.readline())]
places = []
if hasattr(os, "fork"):
    places.append(run_dir)
    if sys.platform.startswith("linux"):
        places.append(elsewhere)
for where in places:
    read_fd, write_fd = os.pipe()
    if os.fork() == 0:
        os.setsid()
        if os.fork() == 0:
            os.chdir(where)
            null = os.open(os.devnull, os.O_RDWR)
            for fd in (0, 1, 2):
                os.dup2(null, fd)
            os.write(write_fd, str(os.getpid()).encode())
            time.sleep(300)
        os._exit(0)
    os.close(write_fd)
    pids.append(int(os.read(read_fd, 32)))
    os.close(read_fd)
    os.wait()
if sys.platform == "win32" and len(sys.argv) > 4:
    try:
        flags = 0x01000000  # CREATE_BREAKAWAY_FROM_JOB
        breakaway = subprocess.Popen([sys.executable, "-c", "import time;time.sleep(300)"],
                                     creationflags=flags)
        pids.append(breakaway.pid)
    except OSError:
        pass
with open(out, "w") as fh:
    fh.write(" ".join(map(str, pids)) + "\n")
time.sleep(300)
"""


def lifeline_run(tmp_path: Path, *, breakaway: bool = False, **kwargs):
    work = tmp_path / "moxi-work"
    run_dir = prepare(work, job="lifeline")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    pids_file = tmp_path / "pids"
    words = [sys.executable, "-c", LIFELINE, str(pids_file), str(run_dir / "tree"),
             str(elsewhere)] + (["breakaway"] if breakaway else [])
    run = FarRun(tmp_path, work, run_dir, words, **kwargs)
    pids = [int(pid) for pid in wait_file(pids_file, run).split()]
    identities = [proc.identity(pid) for pid in pids]
    assert all(identities)
    return run, run_dir, pids, identities


@pytest.mark.parametrize("end", ["stdin-closed", "holder-killed", "heartbeats-stopped",
                                 "time-limit"])
def test_lifeline_ends_the_whole_tree_and_removes_the_run_dir(tmp_path, end):
    kwargs: dict = {"silence_s": 2} if end == "heartbeats-stopped" else {}
    if end == "time-limit":
        kwargs["timeout_s"] = 3
    run, run_dir, pids, identities = lifeline_run(tmp_path, holder=end == "holder-killed",
                                                  **kwargs)
    try:
        if end == "stdin-closed":
            run.close_stdin()
        elif end == "holder-killed":
            run.child.kill()
        if end != "holder-killed":
            run.wait(timeout_s=60)
        assert wait_gone(identities, timeout_s=40) == []
        deadline = time.monotonic() + 30
        while run_dir.exists() and time.monotonic() < deadline:
            time.sleep(0.1)
        assert not run_dir.exists()
        if end == "time-limit":
            assert run.exit_line() == 124
        elif end != "holder-killed":
            assert run.exit_line() == 255
    finally:
        kill_all(pids)
        if run.child.poll() is None:
            run.child.kill()


def beat_until_done(run: FarRun, every_s: float) -> threading.Thread:
    """Send a heartbeat byte every `every_s` until the far session ends."""
    def beat():
        while run.child.poll() is None:
            time.sleep(every_s)
            try:
                run.child.stdin.write(b"\n")
                run.child.stdin.flush()
            except (OSError, ValueError):
                return
    thread = threading.Thread(target=beat, daemon=True)
    thread.start()
    return thread


@pytest.mark.parametrize("beats", [True, False], ids=["beating", "silent"])
def test_heartbeats_keep_a_run_past_its_silence_and_their_stop_ends_it(tmp_path, beats):
    work = tmp_path / "moxi-work"
    run_dir = prepare(work, job="beats")
    started = tmp_path / "started"
    words = [sys.executable, "-c",
             "import sys, time; open(sys.argv[1], 'w').write('ran\\n'); time.sleep(8); "
             "print('slept', flush=True)", str(started)]
    begun = time.monotonic()
    run = FarRun(tmp_path, work, run_dir, words, silence_s=3)
    thread = beat_until_done(run, 1) if beats else None
    wait_file(started, run)
    run.wait(timeout_s=60)
    ended_s = time.monotonic() - begun
    if thread is not None:
        thread.join(timeout=5)
    out = run.out_path.read_bytes()
    if beats:
        assert run.exit_line() == 0, run.stderr()
        assert b"slept" in out
    else:
        assert run.exit_line() == 255, run.stderr()
        assert b"slept" not in out
        assert ended_s >= 3
    assert not run_dir.exists()


@pytest.mark.skipif(not POSIX, reason="POSIX signals")
@pytest.mark.parametrize("mode", ["words", "line"])
@pytest.mark.parametrize("name", ["SIGINT", "SIGQUIT"], ids=["int", "quit"])
def test_a_far_command_ends_by_an_interrupt_it_sends_itself(tmp_path, mode, name):
    signum = getattr(signal, name)  # Windows has no SIGQUIT to name at import
    work = tmp_path / "moxi-work"
    run_dir = prepare(work, job="signal")
    # Python ends by SIGINT when its KeyboardInterrupt goes unhandled, and by SIGQUIT
    # outright; with the signal ignored it goes on to exit 7.
    words = [sys.executable, "-c",
             f"import os; os.kill(os.getpid(), {int(signum)}); raise SystemExit(7)"]
    # These tests may have been started with either signal ignored, which a child keeps. A
    # signal that has a handler here is at its default in the far shell.
    before = signal.signal(signum, lambda *_: None)
    try:
        if mode == "line":
            run = FarRun(tmp_path, work, run_dir, mode="line", line=shlex.join(words))
        else:
            run = FarRun(tmp_path, work, run_dir, words)
    finally:
        signal.signal(signum, before)
    run.wait()
    assert run.exit_line() == 128 + signum, run.stderr()
    assert not run_dir.exists()


@pytest.mark.skipif(POSIX, reason="Windows refuses to rename a folder a process is in")
def test_run_end_removes_the_run_dir_once_a_late_holder_lets_go(tmp_path):
    work = tmp_path / "moxi-work"
    run_dir = prepare(work, job="late")
    ran = tmp_path / "ran"
    # A process outside the run's job holds the run dir past the command's end.
    holder = subprocess.Popen([sys.executable, "-c", "import time;time.sleep(120)"],
                              cwd=run_dir / "tree")
    try:
        run = FarRun(tmp_path, work, run_dir,
                     [sys.executable, "-c", "import sys;open(sys.argv[1],'w').write('ran\\n')",
                      str(ran)])
        wait_file(ran, run)
        time.sleep(3)
    finally:
        holder.kill()
        holder.wait()
    run.wait()
    assert run.exit_line() == 0, run.stderr()
    assert not run_dir.exists()


@pytest.mark.skipif(POSIX, reason="the far PowerShell's job is Windows only")
def test_far_powershell_stopped_by_force_ends_every_process_of_the_job(tmp_path):
    run, run_dir, pids, identities = lifeline_run(tmp_path, breakaway=True, login="direct")
    try:
        run.child.kill()
        assert wait_gone(identities, timeout_s=30) == []
    finally:
        kill_all(pids)
        run.child.kill()


# Every cmdlet the far scripts call, the run's wrapper included, but those of the core
# that PowerShell loads at start.
FAR_CMDLETS = ["Add-Content", "Add-Type", "Get-Content", "Get-FileHash", "Get-Location",
               "Invoke-Expression", "Join-Path", "New-Object", "Select-Object", "Set-Location",
               "Start-Sleep"]
CORE_CMDLETS = {"Get-Command", "Import-Module", "Out-Null"}


def test_far_cmdlets_names_every_cmdlet_the_far_scripts_call():
    text = (Path(far.__file__).parent / "far" / "work.ps1").read_text(encoding="utf-8")
    called = set(re.findall(r"\b[A-Z][a-z]+-[A-Z][A-Za-z]+\b", text))
    assert {name for name in called if not name.startswith("Remote-")} - CORE_CMDLETS == set(
        FAR_CMDLETS)


@pytest.mark.skipif(POSIX, reason="Windows PowerShell autoloads cmdlets from PSModulePath")
def test_far_powershell_loads_no_module_from_psmodulepath(tmp_path, monkeypatch):
    # A module first on PSModulePath claims each cmdlet. Autoloading one loads it, and it
    # writes the cmdlet's name and ends the session.
    trap_dir = tmp_path / "modules" / "MoxiTrap"
    trap_dir.mkdir(parents=True)
    sprung = trap_dir / "sprung"
    (trap_dir / "MoxiTrap.psm1").write_text("".join(
        f"function {name} {{ [IO.File]::AppendAllText("
        f"[IO.Path]::Combine($PSScriptRoot, 'sprung'), '{name} '); exit 97 }}\n"
        for name in FAR_CMDLETS), encoding="utf-8")
    exported = ", ".join(f"'{name}'" for name in FAR_CMDLETS)
    (trap_dir / "MoxiTrap.psd1").write_text(
        "@{ RootModule = 'MoxiTrap.psm1'; ModuleVersion = '1.0'; "
        "GUID = '0d6f3c2a-5b4e-4f1d-9a8c-7e6b5d4c3b2a'; "
        f"FunctionsToExport = @({exported}) }}\n", encoding="utf-8")
    monkeypatch.setenv("PSModulePath",
                       f"{trap_dir.parent};{os.environ.get('PSModulePath', '')}")
    work = tmp_path / "moxi-work"; work.mkdir()
    sweep(work)
    run_dir = prepare(work)
    run = FarRun(tmp_path, work, run_dir, [sys.executable, "-c", "raise SystemExit(23)"])
    run.wait()
    assert run.exit_line() == 23, run.stderr()
    line_dir = prepare(work)
    line = FarRun(tmp_path, work, line_dir, mode="line", line="exit 24")
    line.wait()
    assert line.exit_line() == 24, line.stderr()
    assert not sprung.exists(), sprung.read_text()


# The end of a run ends what holds its run directory.

HOLDERS = r"""
import os, shutil, sys, time
out, tree, elsewhere = sys.argv[1], sys.argv[2], sys.argv[3]
env = {k: v for k, v in os.environ.items() if k != "MOXI_WORK_RUN"}
data = os.path.join(tree, "held.bin")
with open(data, "wb") as fh:
    fh.write(b"x" * 8192)
sleeper = os.path.join(tree, "held-sleep")
shutil.copy(shutil.which("sleep"), sleeper)
holders = {
    "cwd": (tree, [sys.executable, "-c", "import time;time.sleep(300)"]),
    "file": (elsewhere, [sys.executable, "-c",
                         "import sys,time;f=open(sys.argv[1]);time.sleep(300)", data]),
    "exe": (elsewhere, [sleeper, "300"]),
    "map": (elsewhere, [sys.executable, "-c",
                        "import mmap,sys,time;f=open(sys.argv[1],'rb');"
                        "m=mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ);f.close();"
                        "time.sleep(300)", data]),
}
pids = []
for name, (where, argv) in holders.items():
    read_fd, write_fd = os.pipe()
    if os.fork() == 0:
        os.setsid()
        if os.fork() == 0:
            os.chdir(where)
            null = os.open(os.devnull, os.O_RDWR)
            for fd in (0, 1, 2):
                os.dup2(null, fd)
            os.write(write_fd, str(os.getpid()).encode())
            os.execve(argv[0], argv, env)
        os._exit(0)
    os.close(write_fd)
    pids.append(int(os.read(read_fd, 32)))
    os.close(read_fd)
    os.wait()
time.sleep(1)
with open(out, "w") as fh:
    fh.write(" ".join(map(str, pids)) + "\n")
"""


@pytest.mark.skipif(not POSIX, reason="Windows ends a run's processes through its job")
def test_run_end_ends_processes_holding_the_run_dir(tmp_path):
    work = tmp_path / "moxi-work"
    run_dir = prepare(work, job="holders")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    pids_file = tmp_path / "pids"
    run = FarRun(tmp_path, work, run_dir, [sys.executable, "-c", HOLDERS, str(pids_file),
                                           str(run_dir / "tree"), str(elsewhere)])
    pids = []
    try:
        assert run.wait(timeout_s=90) == 0 and run.exit_line() == 0, run.stderr()
        pids = [int(pid) for pid in pids_file.read_text().split()]
        identities = [proc.identity(pid) for pid in pids]
        assert wait_gone([identity for identity in identities if identity], 10) == []
        assert not run_dir.exists()
    finally:
        kill_all(pids)


# The far guard.

def link_dir(link: Path, target: Path) -> None:
    if POSIX:
        link.symlink_to(target, target_is_directory=True)
    else:
        subprocess.run(["cmd.exe", "/d", "/c", "mklink", "/J", str(link), str(target)],
                       check=True, capture_output=True)


@pytest.mark.parametrize("bad", ["relative/moxi-work", "../moxi-work", "/", "~",
                                 "~/x/../moxi-work", "~/other"])
def test_far_guard_refuses_unsafe_work_dirs(tmp_path, bad):
    done = invoke("sweep", work_dir=bad, age_hours=1, dry_run=False)
    assert done.returncode != 0


@pytest.mark.parametrize("case", ["home", "ancestor", "link", "link-to-home"])
def test_far_guard_refuses_home_its_ancestors_and_links(tmp_path, case):
    old = stamp(48)
    if case == "home":
        home = tmp_path / "moxi-work"
        work = home
    elif case == "ancestor":
        work = tmp_path / "moxi-work"
        home = work / "inner"
    else:
        home = tmp_path / "far-home"
        work = tmp_path / "moxi-work"
    home.mkdir(parents=True)
    target = home if case == "link-to-home" else tmp_path / "real"
    if case.startswith("link"):
        target.mkdir(exist_ok=True)
        link_dir(work, target)
    kept = (target if case.startswith("link") else work) / "kept-old"
    marker(kept, made=old)
    env = dict(os.environ, HOME=str(home), USERPROFILE=str(home))
    for action, values in (("sweep", dict(age_hours=1, dry_run=False)),
                           ("prepare", dict(job="x", from_name="n", age_hours=1,
                                            tar_bytes=0))):
        done = invoke(action, env=env, work_dir=str(work), **values)
        assert done.returncode == 125, (action, said(done))
    assert kept.is_dir()
    assert not any(re.fullmatch(r"r[0-9a-f]{8}", path.name) for path in kept.parent.iterdir())
    assert not list(kept.parent.glob("moxi-sweep.seen*"))


# What a sweep removes and keeps.

def test_sweep_removes_only_old_marked_direct_children(tmp_path):
    work = tmp_path / "moxi-work"
    work.mkdir()
    old = work / "rdeadbeef"; marker(old, made=stamp(2), job="an old job with a long name")
    legacy = work / "old-01234567"; marker(legacy, made=stamp(2), job="old")
    young = work / "r01234567"; marker(young, made=stamp(0))
    unmarked = work / "r00000000"; unmarked.mkdir()
    other = work / "other"; marker(other, made=stamp(2), tool="another tool")
    outside = tmp_path / "outside"; marker(outside, made=stamp(2))
    sweep(work)
    assert not old.exists() and not legacy.exists()
    assert young.exists() and unmarked.exists() and other.exists() and outside.exists()


def test_sweep_keeps_held_run_dirs_and_ends_nothing(tmp_path):
    work = tmp_path / "moxi-work"
    held = work / "held"; marker(held, made=stamp(48))
    sleeper = subprocess.Popen([sys.executable, "-c", "import time;time.sleep(120)"],
                               cwd=held)
    stranger = subprocess.Popen([sys.executable, "-c", "import time;time.sleep(120)"])
    reused = work / "reused"
    marker(reused, made=stamp(48),
           extra=f"pid={stranger.pid}\nstarted=Thu Jan  1 00:00:00 1970\n")
    try:
        time.sleep(0.5)
        sweep(work)
        assert held.is_dir()
        assert not reused.exists()
        assert sleeper.poll() is None and stranger.poll() is None
    finally:
        sleeper.kill(); stranger.kill()
        sleeper.wait(); stranger.wait()


def test_sweep_takes_moxi_sweep_leftovers_and_keeps_links_and_unmarked(tmp_path):
    work = tmp_path / "moxi-work"
    taken = work / "young.moxi-sweep"; marker(taken, made=stamp(0))
    (taken / "rest").write_text("x")
    only_marker = work / "cut.moxi-sweep"; marker(only_marker, made=stamp(0))
    empty = work / "empty.moxi-sweep"; empty.mkdir()
    unmarked_sweep = work / "full.moxi-sweep"; unmarked_sweep.mkdir()
    (unmarked_sweep / "data").write_text("x")
    target = tmp_path / "target"; marker(target, made=stamp(48))
    link_dir(work / "link-child", target)
    linked_marker = work / "linked-marker"; linked_marker.mkdir()
    real_marker = tmp_path / "real.marker"
    real_marker.write_text(f"tool=moxi remote run\njob=x\nmade={stamp(48)}\n")
    try:
        (linked_marker / "moxi-work.marker").symlink_to(real_marker)
    except OSError:
        linked_marker.rmdir()
    sweep(work)
    assert children(work) == sorted(
        ["full.moxi-sweep", "link-child"] + (["linked-marker"] if linked_marker.exists() else []))
    assert (target / "moxi-work.marker").exists() and real_marker.exists()


def test_removed_run_dir_drops_links_without_touching_targets_and_long_paths(tmp_path):
    work = tmp_path / "moxi-work"
    target = tmp_path / "target"; target.mkdir(); (target / "kept").write_text("yes")
    run_dir = work / "linked"; marker(run_dir, made=stamp(2))
    link_dir(run_dir / "dir-link", target)
    if POSIX:
        (run_dir / "file-link").symlink_to(target / "kept")
    deep = run_dir
    while len(str(deep)) < 300:
        deep = deep / ("d" * 40)
    long_name = "\\\\?\\" + str(deep) if not POSIX else str(deep)
    os.makedirs(long_name)
    with open(os.path.join(long_name, "f.txt"), "w") as fh:
        fh.write("deep")
    sweep(work)
    assert not run_dir.exists()
    assert (target / "kept").read_text() == "yes"


@pytest.mark.skipif(not POSIX, reason="the rm order is read through PATH")
def test_removal_deletes_the_marker_last(tmp_path):
    work = tmp_path / "moxi-work"
    run_dir = work / "ordered"; marker(run_dir, made=stamp(2))
    for name in ("a", "b", "z"):
        (run_dir / name).mkdir()
        (run_dir / name / "f").write_text("x")
    tools = tmp_path / "tools"; tools.mkdir()
    log = tmp_path / "rm.log"
    real_rm = shutil.which("rm")
    (tools / "rm").write_text(f'#!/bin/sh\nprintf "%s\\n" "$*" >> "{log}"\nexec {real_rm} "$@"\n')
    (tools / "rm").chmod(0o755)
    env = dict(os.environ, PATH=f"{tools}{os.pathsep}{os.environ['PATH']}")
    done = invoke("sweep", env=env, work_dir=str(work), age_hours=1, dry_run=False)
    assert done.returncode == 0, said(done)
    calls = [call for call in log.read_text().splitlines() if "ordered" in call]
    assert "moxi-work.marker" in calls[-1]
    assert not any("moxi-work.marker" in call for call in calls[:-1])
    assert not run_dir.exists() and not (work / "ordered.moxi-sweep").exists()


# Age only from made.

def test_file_times_in_the_future_do_not_keep_an_old_marker(tmp_path):
    work = tmp_path / "moxi-work"; work.mkdir()
    run_dir = work / "old"; marker(run_dir, made=stamp(2))
    child = run_dir / "data"; child.write_text("x")
    young = work / "young"; marker(young, made=stamp(0))
    future = dt.datetime(2096, 10, 2, tzinfo=dt.UTC).timestamp()
    past = dt.datetime(2001, 1, 1, tzinfo=dt.UTC).timestamp()
    for path in (child, run_dir / "moxi-work.marker", run_dir):
        os.utime(path, (future, future))
    for path in (young / "moxi-work.marker", young):
        os.utime(path, (past, past))
    sweep(work)
    assert not run_dir.exists()
    assert young.exists()


def seen_lines(work: Path) -> dict[str, list[str]]:
    seen = work / "moxi-sweep.seen"
    if not seen.exists():
        return {}
    return {line.split("\t")[0]: line.split("\t")
            for line in seen.read_text(encoding="utf-8-sig").splitlines() if line}


def notes(work: Path) -> list[str]:
    """The first-seen notes a sweep writes through, or left: its own and the old shared
    name."""
    return sorted(path.name for path in work.iterdir()
                  if path.name.startswith("moxi-sweep.seen.") and path.name.endswith(".new"))


def back_in_time(work: Path, name: str) -> None:
    seen = work / "moxi-sweep.seen"
    rows = seen_lines(work)
    rows[name][2] = "1970-01-01T00:00:00.0000000+00:00" if not POSIX else "0"
    seen.write_text("".join("\t".join(row) + "\n" for row in rows.values()), encoding="utf-8")


@pytest.mark.parametrize("made", ["2096-10-02T00:00:00Z", None, "yesterday", "+11min"])
def test_unreadable_made_ages_from_first_seen(tmp_path, made):
    work = tmp_path / "moxi-work"; work.mkdir()
    if made == "+11min":
        made = stamp(-11 / 60)
    run_dir = work / "unread"; marker(run_dir, made=made)
    sweep(work)
    assert run_dir.exists() and "unread" in seen_lines(work)
    sweep(work)
    assert run_dir.exists() and "unread" in seen_lines(work)
    back_in_time(work, "unread")
    sweep(work)
    assert not run_dir.exists()
    assert "unread" not in seen_lines(work)
    assert sorted(path.name for path in work.iterdir()) == ["moxi-sweep.seen"]


def test_made_five_minutes_ahead_reads_as_written(tmp_path):
    work = tmp_path / "moxi-work"; work.mkdir()
    ahead = work / "ahead"; marker(ahead, made=stamp(-5 / 60))
    sweep(work)
    assert ahead.exists() and "ahead" not in seen_lines(work)


def test_new_marker_under_the_same_name_starts_a_new_line(tmp_path):
    work = tmp_path / "moxi-work"; work.mkdir()
    run_dir = work / "again"; marker(run_dir, made=None)
    sweep(work)
    back_in_time(work, "again")
    (run_dir / "moxi-work.marker").write_text("tool=moxi remote run\njob=other\n")
    sweep(work)
    assert run_dir.exists()
    assert seen_lines(work)["again"][2] not in ("0", "1970-01-01T00:00:00.0000000+00:00")


def test_seen_file_that_is_a_link_is_never_read_or_written(tmp_path):
    work = tmp_path / "moxi-work"; work.mkdir()
    run_dir = work / "unread"; marker(run_dir, made=None)
    target = tmp_path / "seen-target"
    target.write_text("unread\tx\t0\n")
    try:
        (work / "moxi-sweep.seen").symlink_to(target)
    except OSError as exc:
        pytest.skip(str(exc))
    sweep(work)
    sweep(work)
    assert run_dir.exists()
    assert target.read_text() == "unread\tx\t0\n"
    assert (work / "moxi-sweep.seen").is_symlink()


def test_seen_new_leftovers_are_cleared_or_left(tmp_path):
    work = tmp_path / "moxi-work"; work.mkdir()
    run_dir = work / "unread"; marker(run_dir, made=None)
    (work / "moxi-sweep.seen.new").write_text("cut write\n")
    sweep(work)
    assert sorted(path.name for path in work.iterdir()) == ["moxi-sweep.seen", "unread"]
    target = tmp_path / "new-target"; target.write_text("keep")
    try:
        (work / "moxi-sweep.seen.new").symlink_to(target)
    except OSError:
        pass
    else:
        sweep(work)
        assert target.read_text() == "keep"
        assert not (work / "moxi-sweep.seen.new").is_symlink()
    before = (work / "moxi-sweep.seen").read_bytes()
    (work / "moxi-sweep.seen.new").mkdir()
    done = sweep(work)
    assert "first-seen state was not written" not in said(done)
    assert (work / "moxi-sweep.seen.new").is_dir()
    assert (work / "moxi-sweep.seen").read_bytes() == before


# Larger than any pid Linux or macOS gives, and no process on Windows.
ENDED_PID = 999_999_996


def test_sweep_clears_notes_whose_writer_ended_and_keeps_the_rest(tmp_path):
    work = tmp_path / "moxi-work"; work.mkdir()
    ended = work / f"moxi-sweep.seen.{ENDED_PID}.0badf00d.new"; ended.write_text("cut")
    # This process stands for a sweep that is still writing its note.
    writing = work / f"moxi-sweep.seen.{os.getpid()}.0badf00d.new"
    writing.write_text("writing")
    note_dir = work / f"moxi-sweep.seen.{ENDED_PID}.d1d1d1d1.new"
    marker(note_dir, made=stamp(48))
    old_name = work / "moxi-sweep.seen.new"; old_name.write_text("cut write\n")
    target = tmp_path / "target"; target.write_text("keep")
    link: Path | None = work / f"moxi-sweep.seen.{ENDED_PID}.11111111.new"
    try:
        link.symlink_to(target)
    except OSError:
        link = None
    every = notes(work)
    done = sweep(work, dry_run=True)
    assert notes(work) == every
    assert "moxi-sweep.seen" not in done.stdout.decode()
    done = sweep(work)
    assert notes(work) == sorted([writing.name, note_dir.name])
    assert writing.read_text() == "writing"
    assert (note_dir / "moxi-work.marker").exists()
    assert target.read_text() == "keep"
    assert "moxi-sweep.seen" not in done.stdout.decode()
    if link is not None:
        assert not link.is_symlink()


def wait_path(path: Path, child: subprocess.Popen, timeout_s: float = 30) -> None:
    deadline = time.monotonic() + timeout_s
    while not path.exists():
        if child.poll() is not None or time.monotonic() >= deadline:
            give_up(f"{path.name} never made in {timeout_s} s",
                    lambda: child.stderr.read().decode(errors="replace"))
        time.sleep(0.05)


def prepare_started(work: Path, job: str, env: dict[str, str] | None = None
                    ) -> subprocess.Popen:
    script = prepare_script(work_dir=str(work), job=job, from_name="near",
                            age_hours=1, tar_bytes=0)
    child = subprocess.Popen(far.command(SYSTEM), shell=True, stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
    child.stdin.write(far.packet(script))
    child.stdin.close()
    return child


def mv_held_at_the_seen_file(tmp_path: Path) -> tuple[dict[str, str], Path, Path]:
    """An environment whose `mv` says it reached the note's rename by making `held`, then
    waits for `go` before it renames; and those two paths."""
    tools = tmp_path / "tools"; tools.mkdir()
    held = tmp_path / "held"; go = tmp_path / "go"
    real_mv = shutil.which("mv")
    assert real_mv
    (tools / "mv").write_text(
        "#!/bin/sh\n"
        f'case "$*" in *moxi-sweep.seen) : > {shlex.quote(str(held))}\n'
        f'    while [ ! -e {shlex.quote(str(go))} ]; do sleep 0.05; done ;; esac\n'
        f'exec {shlex.quote(real_mv)} "$@"\n')
    (tools / "mv").chmod(0o755)
    return dict(os.environ, PATH=f"{tools}{os.pathsep}{os.environ['PATH']}"), held, go


@pytest.mark.skipif(not POSIX, reason="the mv that holds a sweep is read through PATH")
def test_two_starts_whose_sweeps_overlap_both_succeed(tmp_path):
    work = tmp_path / "moxi-work"; work.mkdir()
    marker(work / "unread", made=None)
    env, held, go = mv_held_at_the_seen_file(tmp_path)
    first = prepare_started(work, "first", env)
    try:
        wait_path(held, first)
        written = notes(work)
        assert len(written) == 1, written
        second = prepare(work, job="second")
        assert re.fullmatch(r"r[0-9a-f]{8}", second.name)
        # The second sweep left the note the first is still writing.
        assert notes(work) == written
        go.touch()
        assert wait_far(first, 30) == 0, first.stderr.read().decode(errors="replace")
    finally:
        go.touch()
        if first.poll() is None:
            first.kill()
        first.wait()
    out = first.stdout.read().decode()
    first.stdout.close(); first.stderr.close()
    assert Path(out.strip().splitlines()[-1]) != second
    assert notes(work) == []
    assert "unread" in seen_lines(work)


@pytest.mark.skipif(not POSIX, reason="the POSIX note's write and rename")
@pytest.mark.parametrize("fails", ["write", "rename"])
def test_a_start_succeeds_when_its_note_cannot_be_written(tmp_path, fails):
    work = tmp_path / "moxi-work"; work.mkdir()
    marker(work / "unread", made=None)
    env: dict[str, str] | None = None
    script = prepare_script(work_dir=str(work), job="note", from_name="near",
                            age_hours=1, tar_bytes=0)
    if fails == "write":
        # A note named into a folder that doesn't exist can't be written.
        script = script.replace(
            b"\nremote_prepare ",
            b"\nremote_seen_new_name() { printf 'gone/moxi-sweep.seen.1.x.new\\n'; }"
            b"\nremote_prepare ", 1)
    else:
        tools = tmp_path / "tools"; tools.mkdir()
        real_mv = shutil.which("mv")
        (tools / "mv").write_text(f'#!/bin/sh\ncase "$*" in *moxi-sweep.seen) exit 1 ;; esac\n'
                                  f'exec {shlex.quote(str(real_mv))} "$@"\n')
        (tools / "mv").chmod(0o755)
        env = dict(os.environ, PATH=f"{tools}{os.pathsep}{os.environ['PATH']}")
    done = run_far(far.command(SYSTEM), shell=True, data=far.packet(script), timeout_s=30,
                   env=env)
    assert done.returncode == 0, said(done)
    assert re.fullmatch(r"r[0-9a-f]{8}", Path(done.stdout.decode().strip()).name)
    assert notes(work) == []
    assert "first-seen state was not written" in said(done)
    assert not (work / "moxi-sweep.seen").exists()


@pytest.mark.skipif(POSIX, reason="Windows refuses to replace a file another process holds")
def test_a_start_succeeds_while_another_process_holds_the_seen_file(tmp_path):
    work = tmp_path / "moxi-work"; work.mkdir()
    marker(work / "unread", made=None)
    sweep(work)
    before = (work / "moxi-sweep.seen").read_bytes()
    # Open as Python opens a file on Windows: shared for reading and writing, not for
    # deleting, so the note can be read but not replaced.
    holder = subprocess.Popen(
        [sys.executable, "-c",
         "import sys,time; f=open(sys.argv[1],'rb'); print('held', flush=True); "
         "time.sleep(120)", str(work / "moxi-sweep.seen")],
        stdout=subprocess.PIPE)
    try:
        assert holder.stdout.readline().strip() == b"held"
        done = invoke("prepare", work_dir=str(work), job="held", from_name="near",
                      age_hours=1, tar_bytes=0)
        assert done.returncode == 0, said(done)
        assert re.fullmatch(r"r[0-9a-f]{8}", Path(done.stdout.decode().strip()).name)
        assert "first-seen state was not written" in said(done)
        assert notes(work) == []
    finally:
        holder.kill()
        holder.wait()
        holder.stdout.close()
    assert (work / "moxi-sweep.seen").read_bytes() == before


def test_seen_file_is_replaced_by_each_sweep(tmp_path):
    work = tmp_path / "moxi-work"; work.mkdir()
    marker(work / "first", made=None)
    sweep(work)
    assert set(seen_lines(work)) == {"first"}
    marker(work / "second", made=None)
    sweep(work)
    assert set(seen_lines(work)) == {"first", "second"}
    assert notes(work) == []


def test_two_sweeps_at_once_write_no_wrong_line(tmp_path):
    work = tmp_path / "moxi-work"; work.mkdir()
    for index in range(4):
        marker(work / f"unread-{index}", made=None)
    scripts = [far.script(SYSTEM, "sweep", work_dir=str(work), age_hours=1, dry_run=False)
               for _ in range(2)]
    sweeps = [subprocess.Popen(far.command(SYSTEM), shell=True, stdin=subprocess.PIPE,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE)
              for _ in scripts]
    for child, script in zip(sweeps, scripts, strict=True):
        child.stdin.write(far.packet(script))
        child.stdin.close()
    for child in sweeps:
        wait_far(child, 60)
        child.stdout.close(); child.stderr.close()
    rows = seen_lines(work)
    assert set(rows) <= {f"unread-{index}" for index in range(4)}
    assert all(len(row) == 3 for row in rows.values())
    assert all(path.is_dir() for path in work.glob("unread-*"))


def test_dry_run_changes_no_work_dir_or_seen_file(tmp_path):
    work = tmp_path / "moxi-work"; work.mkdir()
    unread = work / "unread"; marker(unread, made="not-a-time")
    old = work / "old"; marker(old, made=stamp(48))
    half = work / "half.moxi-sweep"; marker(half, made=stamp(0))
    empty = work / "empty.moxi-sweep"; empty.mkdir()
    seen = work / "moxi-sweep.seen"; seen.write_bytes(b"gone\tx\t0\n")
    sweep(work, dry_run=True)
    assert unread.exists() and old.exists() and half.exists() and empty.exists()
    assert seen.read_bytes() == b"gone\tx\t0\n"
    assert notes(work) == []


# A marker written by hand.

@pytest.mark.skipif(not POSIX, reason="the POSIX interim command")
def test_hand_marker_from_the_interim_command_is_swept(tmp_path):
    work = tmp_path / "moxi-work"
    hand_dir = work / "by-hand"
    line = ("d=\"$1\"\nmkdir -p \"$d\"\nprintf 'tool=moxi remote run\\njob=%s\\nmade=%s\\n"
            "by=hand\\n' 'by-hand' \"$(date -u +%Y-%m-%dT%H:%M:%SZ)\" > \"$d/moxi-work.marker\"")
    subprocess.run(["sh", "-c", line, "sh", str(hand_dir)], check=True)
    sweep(work, age_hours=0)
    assert not hand_dir.exists()


@pytest.mark.skipif(POSIX, reason="PowerShell writes the UTF-16 marker")
def test_hand_markers_written_by_powershell_are_swept(tmp_path):
    work = tmp_path / "moxi-work"
    interim = work / "interim"
    utf16 = work / "utf16"
    script = (
        "$d = $args[0]\n"
        "New-Item -ItemType Directory -Force -Path $d | Out-Null\n"
        "$made = [DateTime]::UtcNow.ToString('s') + 'Z'\n"
        "Set-Content -Encoding ASCII -Path (Join-Path $d 'moxi-work.marker') "
        "-Value @('tool=moxi remote run', 'job=interim', \"made=$made\", 'by=hand')\n"
        "New-Item -ItemType Directory -Force -Path $args[1] | Out-Null\n"
        "@('tool=moxi remote run', 'job=utf16', \"made=$made\") | "
        "Out-File -FilePath (Join-Path $args[1] 'moxi-work.marker')\n")
    path = tmp_path / "hand.ps1"
    path.write_text(script, encoding="utf-8")
    subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                    str(path), str(interim), str(utf16)], check=True)
    assert (utf16 / "moxi-work.marker").read_bytes()[:2] == b"\xff\xfe"
    sweep(work, age_hours=0)
    assert not interim.exists() and not utf16.exists()


# The remove session.

@pytest.mark.skipif(not POSIX, reason="the Windows remove session ends no process by pid")
def test_remove_ends_no_process_whose_pid_was_reused(tmp_path):
    work = tmp_path / "moxi-work"
    run_dir = prepare(work, job="reuse")
    stranger = subprocess.Popen([sys.executable, "-c", "import time;time.sleep(120)"])
    try:
        with open(run_dir / "moxi-work.marker", "a") as fh:
            fh.write(f"pid={stranger.pid}\nstarted=Thu Jan  1 00:00:00 1970\n")
        done = invoke("remove", work_dir=str(work), run_dir=str(run_dir))
        assert done.returncode == 0, said(done)
        assert not run_dir.exists()
        time.sleep(0.5)
        assert stranger.poll() is None
    finally:
        stranger.kill()
        stranger.wait()


# The harness's own bounds.

SLEEPER = [sys.executable, "-c", "import time; time.sleep(120)"]


def test_a_far_wait_past_its_bound_fails_with_stacks_and_processes():
    child = subprocess.Popen(SLEEPER)
    try:
        with pytest.raises(pytest.fail.Exception) as failed:
            wait_far(child, 0.5)
        assert child.wait(timeout=30) is not None
    finally:
        child.kill()
        child.wait()
    text = str(failed.value)
    assert " in wait_far" in text
    assert f"pid {child.pid} parent {os.getpid()} " in text and "time.sleep(120)" in text


def test_a_far_run_past_its_bound_fails_with_what_it_said():
    code = "import sys,time; print('far side here', flush=True); time.sleep(120)"
    with pytest.raises(pytest.fail.Exception) as failed:
        run_far([sys.executable, "-c", code], shell=False, data=b"", timeout_s=2)
    text = str(failed.value)
    assert " in run_far" in text and "time.sleep(120)" in text
    assert "Its stdout:\nfar side here" in text.replace("\r\n", "\n")
    # A killed child can still be listed for a moment, as terminated on Windows.
    _, alive = psutil.wait_procs(psutil.Process().children(recursive=True), timeout=30)
    assert alive == []


# What runs leave in uv's cache. Each row makes a cache of its own and names it to the far
# side by UV_CACHE_DIR; the uv is the one on PATH.

UV = shutil.which("uv")
needs_uv = pytest.mark.skipif(UV is None, reason="no uv on PATH")


def uv_cache(tmp_path: Path) -> dict[str, Path]:
    """A cache with one editable build that keeps a copy in archive-v0, one editable entry
    that is a link, and a link inside the build, both to a folder outside the cache."""
    cache = tmp_path / "uv-cache"
    editable = cache / "sdists-v10" / "editable"
    build = editable / "0123abcd" / "rev1"
    build.mkdir(parents=True)
    copy = cache / "archive-v0" / "copy1"
    copy.mkdir(parents=True)
    (copy / "f").write_text("copy", encoding="utf-8")
    link_dir(build / "pkg", copy)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "keep").write_text("mine", encoding="utf-8")
    link_dir(build / "elsewhere", outside)
    link_dir(editable / "feedbeef", outside)
    return {"cache": cache, "build": build.parent, "copy": copy, "outside": outside,
            "entry_link": editable / "feedbeef"}


def uv_env(cache: Path, path: str | None = None) -> dict[str, str]:
    env = {**os.environ, "UV_CACHE_DIR": str(cache), "UV_OFFLINE": "1",
           "UV_PYTHON_DOWNLOADS": "never"}
    if path is not None:
        env["PATH"] = path
    return env


def uv_sweep(work: Path, cache: Path, *, dry_run: bool = False, path: str | None = None):
    work.mkdir(parents=True, exist_ok=True)
    done = invoke("sweep", env=uv_env(cache, path), timeout_s=120, work_dir=str(work),
                  age_hours=1, dry_run=dry_run, uv_cache=True)
    assert done.returncode == 0, said(done)
    return near_sweep.parse_uv(done.stdout)


def kept(made: dict[str, Path]) -> None:
    """The folder outside the cache is whole. The entry that is a link to it is the
    sweep's to leave; a later uv may take the link away itself."""
    assert (made["outside"] / "keep").read_text(encoding="utf-8") == "mine"


@needs_uv
def test_uv_clearing_removes_editable_builds_and_what_only_they_kept(tmp_path):
    made = uv_cache(tmp_path)
    found = uv_sweep(tmp_path / "moxi-work", made["cache"])
    assert found is not None and found.kind == "cleared", found
    assert found.detail.split(" ")[0] == "1"
    assert not made["build"].exists()
    assert not made["copy"].exists()
    kept(made)


@needs_uv
def test_uv_clearing_names_a_cache_that_is_a_link_and_leaves_it(tmp_path):
    made = uv_cache(tmp_path)
    link = tmp_path / "cache-link"
    link_dir(link, made["cache"])
    found = uv_sweep(tmp_path / "moxi-work", link)
    assert found == near_sweep.UvCache("link", str(link))
    assert made["build"].exists() and made["copy"].exists()
    assert os.path.lexists(made["entry_link"])
    kept(made)


@needs_uv
def test_uv_clearing_waits_while_a_run_dir_is_live(tmp_path):
    made = uv_cache(tmp_path)
    work = tmp_path / "moxi-work"
    # A marker that names no process may be a run between its prepare and its command.
    marker(work / "starting-0badf00d", made=stamp(0))
    found = uv_sweep(work, made["cache"])
    assert found == near_sweep.UvCache("live", "starting-0badf00d")
    assert made["build"].exists() and made["copy"].exists()


@needs_uv
def test_uv_clearing_goes_on_past_a_run_dir_whose_run_has_ended(tmp_path):
    made = uv_cache(tmp_path)
    work = tmp_path / "moxi-work"
    marker(work / "ended-0badf00d", made=stamp(0),
           extra="pid=999999\nstarted=2000-01-01T00:00:00.0000000Z\n")
    found = uv_sweep(work, made["cache"])
    assert found is not None and found.kind == "cleared", found
    assert not made["build"].exists()
    assert (work / "ended-0badf00d").is_dir()


@needs_uv
def test_uv_clearing_leaves_a_cache_another_uv_uses(tmp_path):
    made = uv_cache(tmp_path)
    holder = subprocess.Popen(
        [UV, "run", "--no-project", "--python", sys.executable, "python", "-c",
         "import time; print('ready', flush=True); time.sleep(60)"],
        env=uv_env(made["cache"]), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        cwd=tmp_path)
    try:
        assert holder.stdout.readline().strip() == b"ready"
        found = uv_sweep(tmp_path / "moxi-work", made["cache"])
    finally:
        holder.kill()
        holder.wait(timeout=30)
        holder.stdout.close()
    assert found == near_sweep.UvCache("in-use", "0")
    assert made["build"].exists() and made["copy"].exists()


@needs_uv
def test_uv_clearing_in_a_dry_run_says_what_it_would_do_and_changes_nothing(tmp_path):
    made = uv_cache(tmp_path)
    found = uv_sweep(tmp_path / "moxi-work", made["cache"], dry_run=True)
    assert found == near_sweep.UvCache("would-clear", "1")
    assert made["build"].exists() and made["copy"].exists()


@needs_uv
def test_uv_clearing_leaves_a_cache_of_another_make(tmp_path):
    cache = tmp_path / "uv-cache"
    (cache / "other-v1").mkdir(parents=True)
    found = uv_sweep(tmp_path / "moxi-work", cache)
    assert found == near_sweep.UvCache("other", str(cache))
    assert (cache / "other-v1").is_dir()


def test_uv_clearing_with_no_uv_there_does_nothing_and_fails_nothing(tmp_path):
    made = uv_cache(tmp_path)
    work = tmp_path / "moxi-work"
    work.mkdir()
    script = far.script(SYSTEM, "sweep", work_dir=str(work), age_hours=1, dry_run=False,
                        uv_cache=True)
    # The far side finds no uv: not on PATH and not where uv's installer puts it.
    if POSIX:
        script = script.replace(b"\nremote_sweep ", b"\nremote_uv_find() { return 1; }"
                                b"\nremote_sweep ", 1)
    else:
        script = script.replace(b"try { Remote-Sweep ", b"function Remote-UvFind() "
                                b"{ return $null }\ntry { Remote-Sweep ", 1)
    done = run_far(far.command(SYSTEM), shell=True, data=far.packet(script), timeout_s=60,
                   env=uv_env(made["cache"]))
    assert done.returncode == 0, said(done)
    assert near_sweep.parse_uv(done.stdout) == near_sweep.UvCache("no-uv", "-")
    assert made["build"].exists()


@needs_uv
def test_a_runs_start_sweep_and_a_sweep_without_the_setting_leave_uvs_cache(tmp_path):
    made = uv_cache(tmp_path)
    work = tmp_path / "moxi-work"
    done = invoke("prepare", env=uv_env(made["cache"]), work_dir=str(work), job="case",
                  from_name="near", age_hours=1, tar_bytes=0)
    assert done.returncode == 0, said(done)
    assert near_sweep.parse_uv(done.stdout) is None
    done = invoke("sweep", env=uv_env(made["cache"]), work_dir=str(work), age_hours=1,
                  dry_run=False)
    assert done.returncode == 0, said(done)
    assert near_sweep.parse_uv(done.stdout) is None
    assert made["build"].exists() and made["copy"].exists()
