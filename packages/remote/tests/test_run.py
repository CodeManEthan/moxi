from __future__ import annotations

import dataclasses
import hashlib
import io
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tarfile
import threading
import time
import unicodedata
from pathlib import Path

import pytest
from moxi import paths
from moxi_dev.testing import console_script

from moxi_remote import cli, far, run

FAKE_SSH = Path(__file__).with_name("fake_ssh.py")
# Read when the file is collected, before the fence empties the environment: the ssh host
# of a Windows machine the live row runs on, and the agent ssh signs in with.
LIVE_REAL = {key: os.environ[key] for key in ("MOXI_TEST_REMOTE_WINDOWS", "SSH_AUTH_SOCK")
             if key in os.environ}


def write(module: str, text: str) -> Path:
    path = paths.Layout(module).config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def configured(tmp_path: Path, *modes: str) -> tuple[Path, Path]:
    log = tmp_path / "ssh.log"
    work_dir = tmp_path / "far-home" / "moxi-work"
    system = ("windows" if sys.platform == "win32" else
              "macos" if sys.platform == "darwin" else "linux")
    shell = "powershell" if system == "windows" else "posix"
    ssh = json.dumps([sys.executable, str(FAKE_SSH), *modes, str(log)])
    write("machines", f"[machines.box]\nos = {system!r}\nshell = {shell!r}\n"
                      f"ssh = {ssh}\n")
    write("remote", f"[machines.box]\nwork_dir = {str(work_dir)!r}\n"
                    "[sweep]\nage_hours = 1\n")
    return work_dir, log


@pytest.mark.parametrize("job", ["a job", "a long job \u2603 " * 20 + "\nmade=fake"])
def test_no_tree_run_streams_output_and_removes_its_run_dir(tmp_path, capfd, job):
    work_dir, log = configured(tmp_path)
    answer = "a b '$`;&|%!^\nnon-ascii-\u2603"
    # The command writes UTF-8 itself: Windows' Python writes a pipe in the ANSI code
    # page, which has no snowman.
    code = cli.main(["run", "box", "--job", job, "--no-tree",
                     "--env", f"ANSWER={answer}", "--env", "RUN_HOME={work}",
                     "--", sys.executable, "-c",
                     "import os, pathlib, sys; sys.stdout.reconfigure(encoding='utf-8'); "
                     "print(repr(os.environ['ANSWER'])); "
                     "work = pathlib.Path(os.environ['RUN_HOME']); "
                     "print(work); "
                     "print((work / 'moxi-work.marker').read_text(encoding='utf-8')); "
                     "print(os.environ.get('TMPDIR') or os.environ['TEMP'])"])
    assert code == 0
    out, err = capfd.readouterr()
    assert repr(answer) in out
    path = Path(out.splitlines()[1])
    assert path.parent == work_dir.resolve()
    assert re.fullmatch(r"r[0-9a-f]{8}", path.name)
    assert len(str(path)) == len(str(work_dir.resolve())) + 10
    label = next(line.removeprefix("job=") for line in out.splitlines() if line.startswith("job="))
    assert json.loads(f'"{label}"') == job
    assert f"{path} (job={label})" in err
    assert "folder removed" in err
    assert "moxi-remote-exit" not in err
    assert not path.exists()
    calls = [json.loads(line) for line in log.read_text().splitlines()]
    assert len(calls) == 3
    commands = [call[-1] for call in calls]
    assert len(set(commands)) == 1


def test_failing_command_returns_its_code_and_still_removes(tmp_path):
    work_dir, _ = configured(tmp_path)
    code = cli.main(["run", "box", "--no-tree", "--", sys.executable, "-c",
                     "raise SystemExit(23)"])
    assert code == 23
    assert not [path for path in work_dir.iterdir() if path.is_dir()]


def test_line_form_uses_the_far_shell(tmp_path, capfd):
    configured(tmp_path)
    line = ("Write-Output line-ok" if sys.platform == "win32" else "printf 'line-ok\\n'")
    assert cli.main(["run", "box", "--no-tree", "--line", line]) == 0
    assert "line-ok" in capfd.readouterr().out


def test_far_time_limit_returns_124_and_removes_the_run_dir(tmp_path):
    work_dir, _ = configured(tmp_path)
    code = cli.main(["run", "box", "--no-tree", "--timeout-s", "0.2", "--",
                     sys.executable, "-c", "import time; time.sleep(60)"])
    assert code == 124
    assert not [path for path in work_dir.iterdir() if path.is_dir()]


def test_tree_contains_tracked_and_unignored_files_only(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    (repo / ".gitignore").write_text("ignored\n")
    (repo / "tracked").write_text("old")
    (repo / "untracked").write_text("new")
    (repo / "ignored").write_text("no")
    subprocess.run(["git", "-C", str(repo), "add", ".gitignore", "tracked"], check=True)
    request = run.Request(name="box", job=None, from_dir=str(repo), no_tree=False, env=(),
                          system_temp=False, timeout_s=1, command=("true",), line=None,
                          cwd=str(repo))
    tree = run._tree(request, "linux")
    with tarfile.open(fileobj=tree.archive_fh) as archive_fh:
        assert set(archive_fh.getnames()) == {".gitignore", "tracked", "untracked"}
    tree.archive_fh.close()


def test_tree_leaves_out_a_tracked_file_deleted_in_the_worktree(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    (repo / "kept").write_text("a")
    (repo / "deleted").write_text("b")
    subprocess.run(["git", "-C", str(repo), "add", "kept", "deleted"], check=True)
    (repo / "deleted").unlink()
    request = run.Request(name="box", job=None, from_dir=str(repo), no_tree=False, env=(),
                          system_temp=False, timeout_s=1, command=("true",), line=None,
                          cwd=str(repo))
    tree = run._tree(request, "linux")
    with tarfile.open(fileobj=tree.archive_fh) as archive_fh:
        assert archive_fh.getnames() == ["kept"]
    tree.archive_fh.close()


NON_ASCII = ["dir ☃/blob ☃.bin", "dir ☃/sub é/deep €.bin", "café.txt"]


def body(name: str) -> bytes:
    """A file's bytes, ASCII so the archive holds a name's bytes only where the name is."""
    return name.encode("unicode_escape") + b"\r\n\0"


def committed_repo(tmp_path: Path, names: list[str]) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    for name in names:
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body(name))
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
    return repo


@pytest.mark.parametrize("system", ["windows", "linux", "macos"])
def test_tree_for_windows_ships_ascii_names_and_the_renames_that_restore_them(tmp_path,
                                                                             system):
    names = [*NON_ASCII, "plain.txt"]
    repo = committed_repo(tmp_path, names)
    request = run.Request(name="box", job=None, from_dir=str(repo), no_tree=False, env=(),
                          system_temp=False, timeout_s=1, command=("true",), line=None,
                          cwd=str(repo))
    tree = run._tree(request, system)
    raw = tree.archive_fh.read()
    tree.archive_fh.seek(0)
    with tarfile.open(fileobj=tree.archive_fh) as archive_fh:
        members = {member.name: archive_fh.extractfile(member).read()
                   for member in archive_fh.getmembers()}
    tree.archive_fh.close()
    if system != "windows":
        assert tree.names == ""
        assert sorted(members) == sorted(names)
        return
    assert all(name.isascii() for name in members)
    assert "☃".encode() not in raw and "é".encode() not in raw
    # The renames, last pair first, as the far side applies them.
    pairs = tree.names.split("\0")
    restored = dict(members)
    for index in range(len(pairs) - 2, -1, -2):
        stand_in, real = pairs[index], pairs[index + 1]
        parent = stand_in.rpartition("/")[0]
        renamed = "/".join(filter(None, [parent, real]))
        restored = {(renamed + name[len(stand_in):] if name == stand_in or
                     name.startswith(stand_in + "/") else name): data
                    for name, data in restored.items()}
    assert sorted(restored) == sorted(names)
    assert all(data == body(name) for name, data in restored.items())


def tree_request(source_dir: Path) -> run.Request:
    return run.Request(name="box", job=None, from_dir=str(source_dir), no_tree=False, env=(),
                       system_temp=False, timeout_s=1, command=("true",), line=None,
                       cwd=str(source_dir))


def no_tree_from(source_dir: Path) -> run.RemoteError:
    """The refusal of a run from `source_dir`."""
    with pytest.raises(run.RemoteError) as caught:
        run._tree(tree_request(source_dir), "linux")
    assert caught.value.exit_code == 125
    return caught.value


def stand_in_git(tmp_path: Path, monkeypatch, source: str) -> None:
    """The only git on PATH runs `source`."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    console_script(bin_dir, "git", source)
    monkeypatch.setenv("PATH", str(bin_dir))


def test_a_git_that_hangs_ends_the_run_with_that_reason(tmp_path, monkeypatch, capfd):
    configured(tmp_path)
    source_dir = tmp_path / "source"
    source_dir.mkdir()
    stand_in_git(tmp_path, monkeypatch, "import time; time.sleep(120)")
    assert run.GIT_TIMEOUT_S == 300
    monkeypatch.setattr(run, "GIT_TIMEOUT_S", 0.5)
    started = time.monotonic()
    code = cli.main(["run", "box", "--from", str(source_dir), "--", "true"])
    assert time.monotonic() - started < 60
    err = capfd.readouterr().err
    assert code == 125
    assert f"git could not read {source_dir.resolve()}: git gave no answer in 0.5 seconds" in err
    assert "not in a git worktree" not in err


def test_only_a_place_without_a_repository_is_said_to_be_outside_git(tmp_path, monkeypatch):
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.resolve()))
    outside_dir = tmp_path / "outside"
    outside_dir.mkdir()
    said = no_tree_from(outside_dir)
    assert said.reason.startswith(f"{outside_dir.resolve()} is not in a git worktree: ")
    assert "--from DIR" in said.fix

    broken = committed_repo(tmp_path, ["a.txt"])
    (broken / ".git" / "config").write_text("[broken\n")
    said = no_tree_from(broken)
    assert said.reason.startswith(f"git could not read {broken.resolve()}: git exited 128: ")
    assert "config" in said.reason and "not in a git worktree" not in said.reason


def test_a_git_that_fails_has_all_its_words_shown(tmp_path, monkeypatch):
    stand_in_git(tmp_path, monkeypatch, """
import sys
sys.stderr.write("fatal: the first line\\n" + "x" * 500 + "\\nthe last line\\n")
sys.exit(3)
""")
    said = no_tree_from(tmp_path)
    assert [line.rstrip() for line in said.reason.splitlines()] == [
        f"git could not read {tmp_path.resolve()}: git exited 3: fatal: the first line",
        "x" * 500, "the last line"]


def test_a_git_that_was_ended_is_said_to_be_that(tmp_path, monkeypatch):
    stand_in_git(tmp_path, monkeypatch, """
import os, signal, sys
print("half", file=sys.stderr, flush=True)
if sys.platform == "win32":
    import ctypes
    ctypes.windll.kernel32.ExitProcess(ctypes.c_uint(0xC000013A))
os.kill(os.getpid(), signal.SIGTERM)
""")
    said = no_tree_from(tmp_path)
    how = "with code 0xC000013A" if sys.platform == "win32" else "by SIGTERM"
    assert said.reason == f"git could not read {tmp_path.resolve()}: git was ended {how}: half"
    assert "again" in said.fix


def test_a_machine_without_git_is_told_to_install_it(tmp_path, monkeypatch):
    empty_dir = tmp_path / "nothing-here"
    empty_dir.mkdir()
    monkeypatch.setenv("PATH", str(empty_dir))
    said = no_tree_from(tmp_path)
    assert said.reason == f"git could not read {tmp_path.resolve()}: no git is on PATH"
    assert said.fix == "install git, or use --no-tree"


def test_the_place_given_decides_the_worktree_not_the_shells_git_dir(tmp_path, monkeypatch):
    repo = committed_repo(tmp_path, ["mine.txt"])
    other = tmp_path / "other"
    subprocess.run(["git", "init", "-q", str(other)], check=True)
    (other / "theirs.txt").write_text("b")
    subprocess.run(["git", "-C", str(other), "add", "."], check=True)
    monkeypatch.setenv("GIT_DIR", str(other / ".git"))
    monkeypatch.setenv("GIT_WORK_TREE", str(other))
    tree = run._tree(tree_request(repo), "linux")
    with tarfile.open(fileobj=tree.archive_fh) as archive_fh:
        assert archive_fh.getnames() == ["mine.txt"]
    tree.archive_fh.close()


@pytest.mark.skipif(sys.platform != "linux", reason="other systems refuse a name that isn't UTF-8")
def test_names_that_are_not_utf_8_are_shipped_byte_for_byte(tmp_path):
    repo = tmp_path / os.fsdecode(b"caf\xe9 dir")
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    (repo / os.fsdecode(b"na\xefve")).write_text("a")
    tree = run._tree(tree_request(repo), "linux")
    assert tree.source_dir == repo.resolve()
    with tarfile.open(fileobj=tree.archive_fh) as archive_fh:
        assert [os.fsencode(name) for name in archive_fh.getnames()] == [b"na\xefve"]
    tree.archive_fh.close()


def test_tree_names_outside_ascii_arrive_intact_on_the_far_side(tmp_path, capfd):
    configured(tmp_path)
    names = [*NON_ASCII, "plain.txt"]
    repo = committed_repo(tmp_path, names)
    code = cli.main(["run", "box", "--from", str(repo), "--", sys.executable, "-c",
                     "import json, pathlib; "
                     "print(json.dumps(sorted([p.as_posix(), p.read_bytes().hex()] "
                     "for p in pathlib.Path('.').rglob('*') if p.is_file())))"])
    out, err = capfd.readouterr()
    assert code == 0, err
    # A macOS far host's tar writes a decomposable name decomposed (NFD), and its file
    # system finds the file by either form, so names compare in NFC.
    found = sorted([unicodedata.normalize("NFC", name), data]
                   for name, data in json.loads(out.strip().splitlines()[-1]))
    assert found == sorted([unicodedata.normalize("NFC", name), body(name).hex()]
                           for name in names)

def test_a_run_on_a_disk_with_too_little_free_stops_and_says_what_to_do(tmp_path, capfd,
                                                                         monkeypatch):
    work_dir, _ = configured(tmp_path)
    path = paths.Layout("remote").config_file()
    path.write_text(path.read_text(encoding="utf-8") + "[run]\nmin_free_gib = 1048576\n",
                    encoding="utf-8")
    monkeypatch.setattr(run, "_session", lambda *args: pytest.fail("opened run session"))
    code = cli.main(["run", "box", "--no-tree", "--", sys.executable, "-c", "pass"])
    assert code == 125
    err = capfd.readouterr().err
    assert "moxi remote run: box has " in err and " GiB free on the disk of " in err
    assert "this run needs 1048576.00 GiB: 0.00 GiB for its shipped tree and the floor " \
           "run.min_free_gib, 1048576.00 GiB" in err
    assert "fix: free room there: moxi remote sweep box removes stale work; or lower " \
           "run.min_free_gib" in err
    assert not [path for path in work_dir.iterdir() if path.is_dir()]


@pytest.mark.parametrize("value", ["-1", "inf", "true", "2097152"])
def test_a_floor_out_of_range_is_refused_before_anything_ships(tmp_path, capfd, value):
    work_dir, log = configured(tmp_path)
    path = paths.Layout("remote").config_file()
    path.write_text(path.read_text(encoding="utf-8") + f"[run]\nmin_free_gib = {value}\n",
                    encoding="utf-8")
    code = cli.main(["run", "box", "--no-tree", "--", sys.executable, "-c", "pass"])
    assert code == 125
    wanted = "is a bool, not a float" if value == "true" else "not a number of GiB from 0"
    assert wanted in capfd.readouterr().err
    assert not log.exists()


def test_prepare_failure_never_opens_the_run_session(tmp_path, monkeypatch):
    configured(tmp_path)
    monkeypatch.setattr(run, "_prepare", lambda *args: (_ for _ in ()).throw(
        run.RemoteError("prepare failed", exit_code=1)))
    monkeypatch.setattr(run, "_session", lambda *args: pytest.fail("opened run session"))
    request = run.Request(name="box", job=None, from_dir=None, no_tree=True, env=(),
                          system_temp=False, timeout_s=1, command=("true",), line=None,
                          cwd=os.getcwd())
    with pytest.raises(run.RemoteError):
        run.run(request)


@pytest.mark.parametrize("answer", [
    "/far/moxi-work/r0badf00d",
    "C:\\far\\moxi-work\\r0badf00d",
    "/far/rdeadbeef/moxi-work/r0badf00d",
    "/far/moxi-work/rdeadbeef00",
], ids=["posix", "windows", "name-in-a-parent", "name-a-prefix"])
def test_prepare_refuses_a_run_dir_named_for_another_run(tmp_path, monkeypatch, answer):
    configured(tmp_path)
    monkeypatch.setattr(run.secrets, "token_hex", lambda size: "deadbeef")
    far_side = "import sys; sys.stdin.buffer.read(); print(sys.argv[1])"
    monkeypatch.setattr(run, "_argv", lambda machine: [sys.executable, "-c", far_side, answer])
    monkeypatch.setattr(run, "_session", lambda *args: pytest.fail("opened run session"))
    request = run.Request(name="box", job="mine", from_dir=None, no_tree=True, env=(),
                          system_temp=False, timeout_s=30, command=("true",), line=None,
                          cwd=os.getcwd())
    with pytest.raises(run.RemoteError) as raised:
        run.run(request)
    assert raised.value.reason == f"prepare returned a folder named for another run: {answer}"
    assert raised.value.fix == "run it again; the sweep removes that folder after 1 h"
    assert raised.value.exit_code == 125


def test_remove_session_runs_from_the_near_side_finally(tmp_path, monkeypatch):
    configured(tmp_path)
    monkeypatch.setattr(run, "_prepare", lambda *args: "/made/moxi-work/r12345678")
    monkeypatch.setattr(run, "_session", lambda *args: 19)
    removed = []
    monkeypatch.setattr(run, "_remove", lambda *args: (removed.append(args) or (True, "")))
    request = run.Request(name="box", job=None, from_dir=None, no_tree=True, env=(),
                          system_temp=False, timeout_s=1, command=("true",), line=None,
                          cwd=os.getcwd())
    assert run.run(request) == 19
    assert len(removed) == 1


def test_exit_code_survives_a_login_shell_that_collapses_it(tmp_path, capfd):
    work_dir, _ = configured(tmp_path, "--fake-collapse")
    assert cli.main(["run", "box", "--no-tree", "--", sys.executable, "-c",
                     "raise SystemExit(23)"]) == 23
    assert cli.main(["run", "box", "--no-tree", "--timeout-s", "1", "--",
                     sys.executable, "-c", "import time; time.sleep(60)"]) == 124
    assert "moxi-remote-exit" not in capfd.readouterr().err
    assert not [path for path in work_dir.iterdir() if path.is_dir()]


def test_lost_run_session_returns_255_and_still_removes(tmp_path, capfd):
    work_dir, log = configured(tmp_path, "--fake-drop-call=2")
    assert cli.main(["run", "box", "--no-tree", "--", sys.executable, "-c", "pass"]) == 255
    assert "exit 255, folder removed" in capfd.readouterr().err
    assert len(log.read_text().splitlines()) == 3
    assert not [path for path in work_dir.iterdir() if path.is_dir()]


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
@pytest.mark.parametrize("signum", [signal.SIGINT, signal.SIGTERM], ids=["int", "term"])
def test_interrupt_here_returns_130_after_the_remove_session(tmp_path, signum):
    work_dir, _ = configured(tmp_path)
    near = subprocess.Popen(
        [sys.executable, "-c",
         "import sys; from moxi_remote import cli; sys.exit(cli.main(sys.argv[1:]))",
         "run", "box", "--no-tree", "--", sys.executable, "-c",
         "import time; print('started', flush=True); time.sleep(60)"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        assert near.stdout.readline() == b"started\n"
        near.send_signal(signum)
        _, err = near.communicate(timeout=60)
    finally:
        if near.poll() is None:
            near.kill()
    assert near.returncode == 130
    assert b"exit 130, folder removed" in err
    assert not [path for path in work_dir.iterdir() if path.is_dir()]


def test_heartbeat_is_written_while_the_session_runs(tmp_path, monkeypatch):
    received = tmp_path / "stdin"
    code = ("import sys\n"
            "data = b''\n"
            "while data.count(b'\\n') < 4:\n"
            "    chunk = sys.stdin.buffer.read1(64)\n"
            "    if not chunk:\n"
            "        break\n"
            "    data += chunk\n"
            "open(sys.argv[1], 'wb').write(data)\n")
    monkeypatch.setattr(run, "_argv", lambda machine: [sys.executable, "-c", code,
                                                       str(received)])
    monkeypatch.setattr(run, "HEARTBEAT_S", 0.1)
    started = time.monotonic()
    assert run._session(object(), b"script", 30, "n0") == 255
    assert received.read_bytes() == b"6\nscript\n\n\n"
    assert time.monotonic() - started < 20


@pytest.mark.live
def test_a_far_windows_command_outlives_the_silence_while_the_heartbeat_runs(monkeypatch,
                                                                             capfd):
    """Through the real sshd of the Windows machine `MOXI_TEST_REMOTE_WINDOWS` names: a
    command of 40 s outlives a 25 s silence, which is longer than the heartbeat's 10 s,
    so only heartbeats the far side reads after the first keep it running."""
    host = LIVE_REAL.get("MOXI_TEST_REMOTE_WINDOWS")
    if not host:
        pytest.skip("set MOXI_TEST_REMOTE_WINDOWS to the ssh host of a Windows machine")
    if "SSH_AUTH_SOCK" in LIVE_REAL:
        monkeypatch.setenv("SSH_AUTH_SOCK", LIVE_REAL["SSH_AUTH_SOCK"])
    write("machines", f"[machines.far]\nos = \"windows\"\nshell = \"powershell\"\n"
                      f"host = {json.dumps(host)}\nssh = [\"ssh\"]\n")
    monkeypatch.setattr(far, "SILENCE_S", 25)
    assert run.HEARTBEAT_S < far.SILENCE_S
    started = time.monotonic()
    code = cli.main(["run", "far", "--no-tree", "--line",
                     "Start-Sleep 40; Write-Output slept-through"])
    out, err = capfd.readouterr()
    assert code == 0, err
    assert "slept-through" in out
    assert time.monotonic() - started >= 40


def test_exit_line_is_taken_out_of_stderr_across_chunks():
    out = io.BytesIO()
    exit_filter = run._ExitFilter("abc", out)
    text = (b"err one\nmoxi-remote-exit wrong 9\npartial moxi-remote-exit abc 23\r\n"
            b"tail moxi-remote-ex")
    for index in range(len(text)):
        exit_filter.feed(text[index:index + 1])
    assert out.getvalue() == b"err one\nmoxi-remote-exit wrong 9\npartial tail "
    exit_filter.close()
    assert exit_filter.code == 23
    assert out.getvalue().endswith(b"tail moxi-remote-ex")


def big_repo(tmp_path: Path, size: int) -> tuple[Path, str]:
    """A git worktree holding one tracked file of `size` random bytes, and its sha256."""
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    body = os.urandom(size)
    (repo / "blob.bin").write_bytes(body)
    subprocess.run(["git", "-C", str(repo), "add", "blob.bin"], check=True)
    return repo, hashlib.sha256(body).hexdigest()


class _PacedArchive:
    """An archive that hands out its bytes in chunks, waiting `pause_s` before each chunk
    after the first `free` ones, and holding forever (until released) from chunk `stop`."""

    def __init__(self, archive_fh, *, pause_s: float = 0, free: int = 1,
                 stop: int | None = None):
        self._archive_fh = archive_fh
        self._pause_s = pause_s
        self._free = free
        self._stop = stop
        self._count = 0
        self.released = threading.Event()

    def read(self, size: int = -1) -> bytes:
        self._count += 1
        if self._stop is not None and self._count >= self._stop:
            self.released.wait(60)
            return b""
        if self._count > self._free:
            time.sleep(self._pause_s)
        return self._archive_fh.read(min(size, 64 * 1024))

    def close(self) -> None:
        self.released.set()
        self._archive_fh.close()


def paced(monkeypatch, **kwargs) -> list[_PacedArchive]:
    made: list[_PacedArchive] = []
    tree_of = run._tree

    def tree(request, os_name):
        found = tree_of(request, os_name)
        made.append(_PacedArchive(found.archive_fh, **kwargs))
        return dataclasses.replace(found, archive_fh=made[-1])

    monkeypatch.setattr(run, "_tree", tree)
    return made


def sha_command(name: str) -> list[str]:
    return ["--", sys.executable, "-c",
            f"import hashlib; print(hashlib.sha256(open({name!r}, 'rb').read()).hexdigest())"]


def test_a_tree_larger_than_the_pipe_and_socket_buffers_ships_whole(tmp_path, capfd):
    configured(tmp_path)
    repo, digest = big_repo(tmp_path, 6 * 1024 * 1024)
    code = cli.main(["run", "box", "--from", str(repo), *sha_command("blob.bin")])
    out, err = capfd.readouterr()
    assert code == 0, err
    assert digest in out
    assert "moxi-remote-progress" not in out + err


def test_a_sender_that_stops_mid_tree_fails_with_the_stall_after_the_silence(
        tmp_path, monkeypatch):
    configured(tmp_path)
    repo, _ = big_repo(tmp_path, 1024 * 1024)
    monkeypatch.setattr(far, "SILENCE_S", 3)
    made = paced(monkeypatch, stop=3)
    request = run.Request(name="box", job=None, from_dir=str(repo), no_tree=False, env=(),
                          system_temp=False, timeout_s=30, command=("true",), line=None,
                          cwd=str(repo))
    started = time.monotonic()
    try:
        with pytest.raises(run.RemoteError) as raised:
            run.run(request)
    finally:
        made[0].released.set()
    took_s = time.monotonic() - started
    assert "the shipped tree stalled for 3 seconds" in raised.value.reason
    assert "moxi-remote-progress" not in raised.value.reason
    assert 3 <= took_s < 60


def test_a_tree_that_keeps_arriving_slowly_past_the_prepare_bound_ships(
        tmp_path, monkeypatch, capfd):
    configured(tmp_path)
    repo, digest = big_repo(tmp_path, 8 * 64 * 1024)
    monkeypatch.setattr(run, "PREPARE_SILENCE_S", 2)
    paced(monkeypatch, pause_s=0.5)
    started = time.monotonic()
    code = cli.main(["run", "box", "--from", str(repo), *sha_command("blob.bin")])
    out, err = capfd.readouterr()
    assert code == 0, err
    assert digest in out
    assert time.monotonic() - started > 2


def test_prepare_ends_after_its_silence_when_the_far_side_says_nothing(tmp_path, monkeypatch):
    configured(tmp_path)
    repo, _ = big_repo(tmp_path, 1024)
    monkeypatch.setattr(run, "PREPARE_SILENCE_S", 2)
    monkeypatch.setattr(far, "SILENCE_S", 60)
    made = paced(monkeypatch, stop=1)
    request = run.Request(name="box", job=None, from_dir=str(repo), no_tree=False, env=(),
                          system_temp=False, timeout_s=30, command=("true",), line=None,
                          cwd=str(repo))
    started = time.monotonic()
    try:
        with pytest.raises(run.RemoteError) as raised:
            run.run(request)
    finally:
        made[0].released.set()
    assert raised.value.reason == "prepare showed no progress for 2 s"
    assert 2 <= time.monotonic() - started < 30


def slow_tar(tmp_path: Path, monkeypatch, before: str) -> None:
    """Put a `tar` first on PATH that runs the shell lines `before` when it extracts,
    then hands its words to the real tar."""
    real = shutil.which("tar")
    assert real
    bin_dir = tmp_path / "slow-bin"
    bin_dir.mkdir()
    fake = bin_dir / "tar"
    fake.write_text(f'#!/bin/sh\ncase "$1" in -x*) {before} ;; esac\n'
                    f'exec {shlex.quote(real)} "$@"\n', encoding="utf-8")
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")


@pytest.mark.skipif(sys.platform == "win32",
                    reason="on Windows the far tar.exe's progress lines come from its I/O")
@pytest.mark.parametrize(("before", "silence_s"), [
    ("for n in 1 2 3 4 5 6 7 8 9 10; do echo entry-$n; sleep 1; done", 5),
    ("echo one-large-entry; sleep 16", 8),
], ids=["listing-grows", "one-slow-entry"])
def test_far_progress_lines_keep_prepare_waiting_past_its_silence(
        tmp_path, monkeypatch, capfd, before, silence_s):
    configured(tmp_path)
    repo, digest = big_repo(tmp_path, 64 * 1024)
    slow_tar(tmp_path, monkeypatch, before)
    monkeypatch.setattr(run, "PREPARE_SILENCE_S", silence_s)
    started = time.monotonic()
    code = cli.main(["run", "box", "--from", str(repo), *sha_command("blob.bin")])
    out, err = capfd.readouterr()
    assert code == 0, err
    assert digest in out
    assert time.monotonic() - started > silence_s


def _assert_copy_of_this_env(env) -> None:
    """`env` is a mapping, a copy of this process's env."""
    assert isinstance(env, dict)
    assert env is not os.environ
    assert env == dict(os.environ)


def test_the_ssh_starts_of_a_run_are_given_a_copy_of_this_env(tmp_path, monkeypatch):
    """prepare, the run session and remove each get a copy of this process's env.

    `subprocess.run` calls `Popen`, so the remove start is counted at `run.py` only.
    """
    work_dir, _log = configured(tmp_path)
    seen = []
    real_popen = subprocess.Popen
    real_run = subprocess.run

    def _run_caller() -> str | None:
        import traceback
        frame = traceback.extract_stack()[-3]
        path = frame.filename.replace("\\", "/")
        if path.endswith("moxi_remote/run.py") and frame.name in {
                "_prepare", "_session", "_remove"}:
            return frame.name
        return None

    def popen(argv, *args, **kwargs):
        caller = _run_caller()
        if caller is not None:
            seen.append((caller, kwargs.get("env", None)))
        return real_popen(argv, *args, **kwargs)

    def run(argv, *args, **kwargs):
        caller = _run_caller()
        if caller is not None:
            seen.append((caller, kwargs.get("env", None)))
        return real_run(argv, *args, **kwargs)

    monkeypatch.setattr(subprocess, "Popen", popen)
    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setenv("MOXI_START_MARK", "from-this-process")
    code = cli.main(["run", "box", "--no-tree", "--", sys.executable, "-c",
                     "raise SystemExit(0)"])
    assert code == 0
    assert [name for name, _env in seen] == ["_prepare", "_session", "_remove"]
    for _name, env in seen:
        _assert_copy_of_this_env(env)
        assert env["MOXI_START_MARK"] == "from-this-process"
    assert not [path for path in work_dir.iterdir() if path.is_dir()]
