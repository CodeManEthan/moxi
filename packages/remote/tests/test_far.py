from __future__ import annotations

import datetime as dt
import os
import subprocess
import sys
from pathlib import Path

import pytest
from moxi import proc

from moxi_remote import far

SYSTEM = "windows" if sys.platform == "win32" else "macos" if sys.platform == "darwin" else "linux"


def invoke(action: str, *, tail: bytes = b"", timeout_s: float = 30, **values):
    script = far.script(SYSTEM, action, **values)
    return subprocess.run(far.command(SYSTEM), shell=True, input=far.packet(script, tail),
                          capture_output=True, timeout=timeout_s)


def marker(path: Path, *, made: str, tool: str = "moxi remote run", job: str = "case"):
    path.mkdir(parents=True)
    (path / "moxi-work.marker").write_text(
        f"tool={tool}\njob={job}\nmade={made}\n", encoding="utf-8")


def stamp(hours: float) -> str:
    value = dt.datetime.now(dt.UTC) - dt.timedelta(hours=hours)
    return value.strftime("%Y-%m-%dT%H:%M:%SZ")


def test_each_system_has_one_fixed_command_line():
    for system in ("linux", "macos", "windows"):
        assert far.command(system) == far.command(system)
        assert "value with spaces" not in far.command(system)
    assert "powershell.exe" in far.command("windows")
    assert far.command("linux") == far.command("macos")


def test_prepare_writes_the_marker_first_and_receives_a_tree(tmp_path):
    work = tmp_path / "moxi-work"
    import io
    import tarfile
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w") as archive_fh:
        info = tarfile.TarInfo("file with spaces")
        body = b"payload"
        info.size = len(body)
        archive_fh.addfile(info, io.BytesIO(body))
    done = invoke("prepare", tail=data.getvalue(), work_dir=str(work), job="odd_job",
                  from_name="near", age_hours=24, tar_bytes=len(data.getvalue()))
    assert done.returncode == 0, done.stderr.decode(errors="replace")
    run_dir = Path(done.stdout.decode().strip())
    text = (run_dir / "moxi-work.marker").read_text(encoding="utf-8-sig")
    assert text.splitlines()[:3] == ["tool=moxi remote run", "job=odd_job", "from=near"]
    assert (run_dir / "tree" / "file with spaces").read_bytes() == b"payload"
    removed = invoke("remove", work_dir=str(work), run_dir=str(run_dir))
    assert removed.returncode == 0, removed.stderr.decode(errors="replace")


def test_sweep_removes_only_old_marked_direct_children(tmp_path):
    work = tmp_path / "moxi-work"
    work.mkdir()
    old = work / "old"; marker(old, made=stamp(2))
    young = work / "young"; marker(young, made=stamp(0))
    unmarked = work / "unmarked"; unmarked.mkdir()
    other = work / "other"; marker(other, made=stamp(2), tool="another tool")
    outside = tmp_path / "outside"; marker(outside, made=stamp(2))
    done = invoke("sweep", work_dir=str(work), age_hours=1, dry_run=False)
    assert done.returncode == 0, done.stderr.decode(errors="replace")
    assert not old.exists()
    assert young.exists() and unmarked.exists() and other.exists() and outside.exists()


def test_dry_run_changes_no_work_dir_or_seen_file(tmp_path):
    work = tmp_path / "moxi-work"; work.mkdir()
    old = work / "old"; marker(old, made="not-a-time")
    seen = work / "moxi-sweep.seen"; seen.write_bytes(b"before\n")
    done = invoke("sweep", work_dir=str(work), age_hours=1, dry_run=True)
    assert done.returncode == 0
    assert old.exists()
    assert seen.read_bytes() == b"before\n"
    assert not (work / "moxi-sweep.seen.new").exists()


def test_unreadable_made_ages_from_first_seen_and_drops_its_line_when_removed(tmp_path):
    work = tmp_path / "moxi-work"; work.mkdir()
    run_dir = work / "future"; marker(run_dir, made="2096-10-02T00:00:00Z")
    first = invoke("sweep", work_dir=str(work), age_hours=1, dry_run=False)
    assert first.returncode == 0 and run_dir.exists()
    seen = work / "moxi-sweep.seen"
    bits = seen.read_text().strip().split("\t")
    assert bits[:2] and bits[0] == "future"
    bits[2] = "1970-01-01T00:00:00+00:00" if SYSTEM == "windows" else "0"
    seen.write_text("\t".join(bits) + "\n")
    second = invoke("sweep", work_dir=str(work), age_hours=1, dry_run=False)
    assert second.returncode == 0 and not run_dir.exists()
    assert "future\t" not in seen.read_text()


def test_file_times_in_the_future_do_not_keep_an_old_marker(tmp_path):
    work = tmp_path / "moxi-work"; work.mkdir()
    run_dir = work / "old"; marker(run_dir, made=stamp(2))
    child = run_dir / "data"; child.write_text("x")
    future = dt.datetime(2096, 10, 2, tzinfo=dt.UTC).timestamp()
    for path in (child, run_dir / "moxi-work.marker", run_dir):
        os.utime(path, (future, future), follow_symlinks=False)
    done = invoke("sweep", work_dir=str(work), age_hours=1, dry_run=False)
    assert done.returncode == 0 and not run_dir.exists()


@pytest.mark.parametrize("bad", ["relative/moxi-work", "../moxi-work", "/", "~"])
def test_far_guard_refuses_unsafe_work_dirs(tmp_path, bad):
    done = invoke("sweep", work_dir=bad, age_hours=1, dry_run=False)
    assert done.returncode != 0


@pytest.mark.skipif(not hasattr(os, "symlink"), reason="no symlink support")
def test_removed_run_dir_does_not_follow_a_link_inside_it(tmp_path):
    work = tmp_path / "moxi-work"; work.mkdir()
    target = tmp_path / "target"; target.mkdir(); (target / "kept").write_text("yes")
    run_dir = work / "linked"; marker(run_dir, made=stamp(2))
    try:
        os.symlink(target, run_dir / "link", target_is_directory=True)
    except OSError as exc:
        pytest.skip(str(exc))
    done = invoke("sweep", work_dir=str(work), age_hours=1, dry_run=False)
    assert done.returncode == 0, done.stderr.decode(errors="replace")
    assert not run_dir.exists()
    assert (target / "kept").read_text() == "yes"


def test_lifeline_end_kills_the_command_tree_and_removes_the_run_dir(tmp_path):
    work = tmp_path / "moxi-work"
    made = invoke("prepare", work_dir=str(work), job="lifeline", from_name="near",
                  age_hours=1, tar_bytes=0)
    assert made.returncode == 0, made.stderr.decode(errors="replace")
    run_dir = Path(made.stdout.decode().strip())
    pids_file = tmp_path / "pids"
    code = ("import os,subprocess,sys,time\n"
            "child=subprocess.Popen([sys.executable,'-c','import time;time.sleep(60)'])\n"
            "open(sys.argv[1],'w').write(f'{os.getpid()} {child.pid}')\n"
            "time.sleep(60)\n")
    values = dict(work_dir=str(work), run_dir=str(run_dir), cwd=".", timeout_s=30,
                  system_temp=False, mode="words", line="", env_count=0, arg_count=4,
                  arg_0=sys.executable, arg_1="-c", arg_2=code, arg_3=str(pids_file))
    script = far.script(SYSTEM, "run", **values)
    child = subprocess.Popen(far.command(SYSTEM), shell=True, stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    child.stdin.write(far.packet(script))
    child.stdin.flush()
    for _ in range(100):
        if pids_file.exists():
            break
        if child.poll() is not None:
            break
        __import__("time").sleep(0.05)
    assert pids_file.exists(), child.stderr.read().decode(errors="replace")
    identities = [proc.identity(int(pid)) for pid in pids_file.read_text().split()]
    assert all(identities)
    child.stdin.close()
    assert child.wait(timeout=30) == 255
    assert not run_dir.exists()
    assert not any(proc.alive(identity) for identity in identities)
