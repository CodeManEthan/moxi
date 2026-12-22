"""The scheduled tick (`moxi_dev.tick`): the stamp writer, the verified copy and the tick.

Everything runs on throwaway git repositories and trees under tmp, with a stand-in `uv`
named in each run directory's `schedule.json`; no unit is written and no real run
measures anything.
"""

from __future__ import annotations

import ast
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

from moxi_dev import tick, timed
from moxi_dev.testing import need_symlinks
from test_check import git

#: The tick locks with flock, which Windows lacks, and only Linux's timer runs it.
fcntl = pytest.importorskip("fcntl", reason="Windows has no flock; the tick runs on Linux")

REPO_ROOT = Path(__file__).resolve().parents[3]


def commit_all(root, message="c"):
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", message)
    return git(root, "rev-parse", "HEAD").strip()


@pytest.fixture
def source(tmp_path):
    """A clone holding a plain file, an executable, a symlink and a nested file."""
    root = tmp_path / "source"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    (root / ".gitignore").write_text("/.moxi-dev/\n/.moxi-dev-stamp.json\n")
    (root / "a.txt").write_text("alpha\n")
    (root / "bin").mkdir()
    (root / "bin" / "run.sh").write_text("#!/bin/sh\necho run\n")
    (root / "bin" / "run.sh").chmod(0o755)
    (root / "sub" / "deep").mkdir(parents=True)
    (root / "sub" / "deep" / "d.txt").write_text("deep\n")
    need_symlinks()
    (root / "link").symlink_to("a.txt")
    commit_all(root, "start")
    return root


#: The Python `schedule.json` records in these tests.
PYTHON = "/nonexistent/python3.12"


def schedule_json(run_dir, source, **kw):
    run_dir.mkdir(parents=True, exist_ok=True)
    data = {"format": tick.SCHEDULE_FORMAT, "machine": "host-a", "source": str(source),
            "has_git": True, "record_dir": None, "slack": 1.0, "idle_line": None,
            "takes": {}, "writes_stamp": False, "uv": "/nonexistent/uv", "git": "git",
            "python": PYTHON, "python_version": "3.12.0", **kw}
    (run_dir / tick.SCHEDULE_JSON).write_text(json.dumps(data))
    return run_dir


def stamp_of(root):
    return json.loads((root / tick.STAMP_NAME).read_text())


def ls_tree(root, commit):
    out = git(root, "ls-tree", "-r", "-z", "--full-tree", commit)
    rows = []
    for item in filter(None, out.split("\0")):
        head, path = item.split("\t", 1)
        mode, kind, digest = head.split(" ")
        rows.append({"mode": mode, "type": kind, "hash": digest, "path": path})
    return rows


# --- the stamp -------------------------------------------------------------------------

def test_stamp_only_writes_mains_commit_and_its_tree_part_file_then_rename(
        source, tmp_path, monkeypatch, capsys):
    run_dir = schedule_json(tmp_path / "run", source, writes_stamp=True)
    git(source, "checkout", "-q", "-b", "side")
    (source / "a.txt").write_text("staged, not main's\n")
    git(source, "add", "a.txt")
    renamed = []
    real_replace = os.replace
    monkeypatch.setattr(tick.os, "replace",
                        lambda src, dst: (renamed.append((Path(src), Path(dst))),
                                          real_replace(src, dst))[1])
    assert tick.main(["--stamp-only"], run_dir=run_dir) == 0
    main = git(source, "rev-parse", "main").strip()
    stamp = stamp_of(source)
    assert stamp["format"] == tick.STAMP_FORMAT == 1
    assert stamp["commit"] == main and stamp["hash"] == "sha1" and stamp["written"]
    assert stamp["manifest"] == ls_tree(source, main)
    assert {row["path"] for row in stamp["manifest"]} == {
        ".gitignore", "a.txt", "bin/run.sh", "sub/deep/d.txt", "link"}
    assert renamed == [(source / ".moxi-dev" / f"stamp.{os.getpid()}.part",
                        source / tick.STAMP_NAME)]
    assert not list((source / ".moxi-dev").glob("*.part"))
    assert f"stamp written for {main[:12]}" in capsys.readouterr().out


@pytest.mark.parametrize("held", [None, "{not json", '["a list"]'])
def test_a_missing_or_unparsable_stamp_is_written(source, held):
    if held is not None:
        (source / tick.STAMP_NAME).write_text(held)
    commit, wrote = tick.write_stamp("git", source)
    assert wrote and stamp_of(source)["commit"] == commit


def test_a_stamp_naming_mains_commit_is_left_and_one_naming_another_is_rewritten(source):
    first, _ = tick.write_stamp("git", source)
    before = (source / tick.STAMP_NAME).stat()
    assert tick.write_stamp("git", source) == (first, False)
    after = (source / tick.STAMP_NAME).stat()
    assert (after.st_ino, after.st_mtime_ns) == (before.st_ino, before.st_mtime_ns)
    (source / "a.txt").write_text("beta\n")
    second = commit_all(source)
    assert tick.write_stamp("git", source) == (second, True)
    assert stamp_of(source)["commit"] == second


class FakeClock:
    """`tick._clock` and `tick._sleep`: sleeping moves the clock, and `on_sleep` runs at
    each sleep."""

    def __init__(self, on_sleep=None):
        self.now, self.sleeps, self.on_sleep = 0.0, 0, on_sleep

    def clock(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds
        self.sleeps += 1
        if self.on_sleep:
            self.on_sleep(self.sleeps)


def hold_stamp_lock(source):
    (source / ".moxi-dev").mkdir(exist_ok=True)
    fd = os.open(source / tick.STAMP_LOCK, os.O_RDWR | os.O_CREAT, 0o644)
    fcntl.flock(fd, fcntl.LOCK_EX)
    return fd


def test_with_the_stamp_lock_held_the_writer_waits_then_writes(source, monkeypatch):
    fd = hold_stamp_lock(source)
    fake = FakeClock(lambda n: n == 5 and os.close(fd))
    monkeypatch.setattr(tick, "_clock", fake.clock)
    monkeypatch.setattr(tick, "_sleep", fake.sleep)
    commit, wrote = tick.write_stamp("git", source)
    assert wrote and fake.sleeps == 5 and stamp_of(source)["commit"] == commit


def test_with_the_stamp_lock_held_60_s_the_stamp_fails_with_its_line(
        source, tmp_path, monkeypatch, capsys):
    fd = hold_stamp_lock(source)
    fake = FakeClock()
    monkeypatch.setattr(tick, "_clock", fake.clock)
    monkeypatch.setattr(tick, "_sleep", fake.sleep)
    run_dir = schedule_json(tmp_path / "run", source, writes_stamp=True)
    try:
        assert tick.main(["--stamp-only"], run_dir=run_dir) == 2
    finally:
        os.close(fd)
    assert 60 <= fake.now < 60 + 2 * tick.STAMP_POLL_S
    assert ("moxi-dev timed tick: host-a: stamp failed: another stamp writer held its "
            "lock for 60 s") in capsys.readouterr().out
    assert not (source / tick.STAMP_NAME).exists()


def test_on_windows_the_stamp_lock_is_byte_0_polled_then_written(
        source, windows_lock, monkeypatch):
    windows_lock.held = True
    fake = FakeClock(lambda n: n == 5 and setattr(windows_lock, "held", False))
    monkeypatch.setattr(tick, "_clock", fake.clock)
    monkeypatch.setattr(tick, "_sleep", fake.sleep)
    commit, wrote = tick.write_stamp("git", source)
    assert wrote and fake.sleeps == 5 and stamp_of(source)["commit"] == commit
    assert fake.now == pytest.approx(5 * tick.STAMP_POLL_S)
    assert windows_lock.calls[-1] == (Msvcrt.LK_UNLCK, 1, 0)
    assert {call[2] for call in windows_lock.calls} == {0}


def test_on_windows_a_stamp_lock_held_60_s_fails_with_its_line(
        source, windows_lock, tmp_path, monkeypatch, capsys):
    windows_lock.held = True
    fake = FakeClock()
    monkeypatch.setattr(tick, "_clock", fake.clock)
    monkeypatch.setattr(tick, "_sleep", fake.sleep)
    run_dir = schedule_json(tmp_path / "run", source, writes_stamp=True)
    assert tick.main(["--stamp-only"], run_dir=run_dir) == 2
    assert 60 <= fake.now < 60 + 2 * tick.STAMP_POLL_S
    assert ("moxi-dev timed tick: host-a: stamp failed: another stamp writer held its "
            "lock for 60 s") in capsys.readouterr().out
    assert not (source / tick.STAMP_NAME).exists()


def test_a_writer_started_at_c1_that_gets_the_lock_after_c2_was_stamped_leaves_c2(
        source, monkeypatch):
    fd = hold_stamp_lock(source)
    stamped = []

    def other_writer(n):
        if n == 1:
            (source / "a.txt").write_text("c2\n")
            stamped.append(commit_all(source, "c2"))
            stamp = {"format": 1, "commit": stamped[0], "written": "other",
                     "hash": "sha1", "manifest": ls_tree(source, stamped[0])}
            (source / tick.STAMP_NAME).write_text(json.dumps(stamp))
            os.close(fd)

    fake = FakeClock(other_writer)
    monkeypatch.setattr(tick, "_clock", fake.clock)
    monkeypatch.setattr(tick, "_sleep", fake.sleep)
    assert tick.write_stamp("git", source) == (stamped[0], False)
    assert stamp_of(source)["written"] == "other"


def test_the_repos_own_gitignore_ignores_the_stamp(source):
    (source / ".gitignore").write_text((REPO_ROOT / ".gitignore").read_text())
    tick.write_stamp("git", source)
    git(source, "check-ignore", "-q", tick.STAMP_NAME)
    assert tick.STAMP_NAME not in git(source, "status", "--porcelain")


# --- the verified copy -----------------------------------------------------------------

def sync(source, synced):
    """What a finished sync leaves: the source's files without `.git` or `.moxi-dev`."""
    if synced.exists():
        shutil.rmtree(synced)
    shutil.copytree(source, synced, symlinks=True,
                    ignore=shutil.ignore_patterns(".git", ".moxi-dev"))
    return synced


def snapshot(root, *, kept=True):
    """Every path under `root` with what it holds; with `kept=False`, the kept names'
    directories left out."""
    out = {}
    for where in sorted(root.rglob("*")):
        rel = where.relative_to(root)
        if not kept and any(part in tick.KEPT_NAMES for part in rel.parts):
            continue
        if where.is_symlink():
            out[str(rel)] = ("link", os.readlink(where))
        elif where.is_dir():
            out[str(rel)] = ("dir",)
        else:
            out[str(rel)] = ("file", where.read_bytes(), bool(where.stat().st_mode & 0o111))
    return out


def tracked(root):
    return {path: held for path, held in snapshot(root, kept=False).items()
            if held != ("dir",)}


def committed(source, commit):
    """What a run tree at `commit` holds outside the kept names."""
    out = {}
    for row in ls_tree(source, commit):
        body = git(source, "cat-file", "blob", row["hash"]).encode()
        out[row["path"]] = (("link", body.decode()) if row["mode"] == tick.SYMLINK_MODE
                            else ("file", body, row["mode"] == tick.EXEC_MODE))
    return out


def commit_file(tree):
    return json.loads((tree / tick.TREE_COMMIT).read_text())


@pytest.fixture
def synced(source, tmp_path):
    tick.write_stamp("git", source)
    return sync(source, tmp_path / "synced")


def test_a_tree_equal_to_its_stamp_copies_and_writes_its_commit(source, synced, tmp_path):
    tree = tmp_path / "run" / "tree"
    commit = tick.copy_tree(synced, tree)
    assert commit == git(source, "rev-parse", "main").strip()
    assert tracked(tree) == committed(source, commit)
    assert os.readlink(tree / "link") == "a.txt"
    assert commit_file(tree) == {"format": 1, "commit": commit}


def test_the_run_tree_commit_file_is_the_one_the_verb_reads():
    from moxi_dev import timed
    assert tick.TREE_COMMIT == timed.TREE_TIMED_DIR / timed.COMMIT_JSON


@pytest.mark.parametrize("change, cause", [
    (lambda s: (s / "sub" / "deep" / "d.txt").write_text("half synced\n"),
     "differs sub/deep/d.txt"),
    (lambda s: (s / "bin" / "run.sh").unlink(), "missing bin/run.sh"),
    (lambda s: (s / "link").unlink() or (s / "link").write_text("a.txt"), "differs link"),
    (lambda s: (s / tick.STAMP_NAME).unlink(), "stamp missing"),
    (lambda s: (s / tick.STAMP_NAME).write_text('{"format": 1, "comm'), "stamp unreadable"),
])
def test_a_tree_not_matching_its_stamp_is_not_settled_and_writes_nothing(
        source, synced, tmp_path, change, cause):
    tree = tmp_path / "run" / "tree"
    tick.copy_tree(synced, tree)
    (tree / "stray.txt").write_text("left by hand\n")
    before = snapshot(tree)
    change(synced)
    with pytest.raises(tick.NotSettled) as caught:
        tick.copy_tree(synced, tree)
    assert str(caught.value) == cause
    assert not (tree / tick.TREE_COMMIT).exists()
    before.pop(str(tick.TREE_COMMIT))
    assert snapshot(tree) == before


def test_a_synced_file_replaced_after_the_copy_read_it_leaves_the_bytes_it_checked(
        source, synced, tmp_path, monkeypatch):
    real_verify = tick._verify

    def verify_then_sync_lands(*args):
        held = real_verify(*args)
        (synced / "a.txt").write_text("a newer commit's bytes\n")
        return held

    monkeypatch.setattr(tick, "_verify", verify_then_sync_lands)
    tree = tmp_path / "tree"
    tick.copy_tree(synced, tree)
    assert (tree / "a.txt").read_text() == "alpha\n"


def test_a_path_only_the_synced_tree_holds_is_never_copied(synced, tmp_path):
    (synced / "untracked.txt").write_text("not in the commit\n")
    (synced / "sub" / "new.py").write_text("a newer commit's file\n")
    tree = tmp_path / "tree"
    tick.copy_tree(synced, tree)
    assert not (tree / "untracked.txt").exists() and not (tree / "sub" / "new.py").exists()
    assert not (tree / tick.STAMP_NAME).exists()


def test_the_tree_comes_from_the_stamp_alone_across_c1_c2_c3(tmp_path):
    source = tmp_path / "src"
    source.mkdir()
    git(source, "init", "-q", "-b", "main")
    (source / ".gitignore").write_text("/.moxi-dev/\n/.moxi-dev-stamp.json\n")
    (source / "old").write_text("old\n")
    (source / "keep").write_text("keep\n")
    c1 = commit_all(source, "c1")
    tick.write_stamp("git", source)
    synced, tree = sync(source, tmp_path / "synced"), tmp_path / "tree"
    assert tick.copy_tree(synced, tree) == c1
    assert set(tracked(tree)) == {".gitignore", "old", "keep"}

    (source / "old").unlink()
    (source / "new").write_text("new\n")
    (source / "late").write_text("late\n")
    commit_all(source, "c2")
    tick.write_stamp("git", source)
    for name in (tick.STAMP_NAME, "new"):           # the sync has landed all but `late`
        shutil.copy2(source / name, synced / name)
    before = snapshot(tree)
    with pytest.raises(tick.NotSettled, match="^missing late$"):
        tick.copy_tree(synced, tree)
    before.pop(str(tick.TREE_COMMIT))
    assert snapshot(tree) == before

    (source / "new").unlink()
    c3 = commit_all(source, "c3")
    tick.write_stamp("git", source)
    sync(source, synced)
    assert tick.copy_tree(synced, tree) == c3
    assert tracked(tree) == committed(source, c3)
    assert set(tracked(tree)) == {".gitignore", "keep", "late"}


def test_a_file_put_in_the_run_tree_is_removed_and_the_kept_names_are_left(synced, tmp_path):
    tree = tmp_path / "tree"
    tick.copy_tree(synced, tree)
    strays = ["stray.txt", "sub/stray.txt", "sub/deep/more/stray.txt", "empty/"]
    kept = [".venv/lib/site.py", ".moxi-dev/timed/.run-lock", "sub/__pycache__/m.pyc",
            "sub/deep/.pytest_cache/v", ".ruff_cache/x", "web/node_modules/p/index.js"]
    for rel in strays + kept:
        where = tree / rel
        if rel.endswith("/"):
            where.mkdir(parents=True)
        else:
            where.parent.mkdir(parents=True, exist_ok=True)
            where.write_text("x\n")
    (tree / "dangling").symlink_to("nowhere")
    tick.copy_tree(synced, tree)
    for rel in [*strays, "sub/deep/more", "dangling"]:
        assert not (tree / rel).exists() and not (tree / rel).is_symlink(), rel
    for rel in kept:
        assert (tree / rel).read_text() == "x\n", rel


def test_a_dir_where_the_manifest_has_a_file_is_replaced_by_the_file(
        synced, tmp_path):
    tree = tmp_path / "tree"
    (tree / "a.txt" / ".venv").mkdir(parents=True)
    (tree / "a.txt" / "inner").write_text("x\n")
    (tree / "link").mkdir()
    tick.copy_tree(synced, tree)
    assert (tree / "a.txt").read_text() == "alpha\n"
    assert os.readlink(tree / "link") == "a.txt"


def edit_stamp(synced, change):
    stamp = json.loads((synced / tick.STAMP_NAME).read_text())
    change(stamp)
    (synced / tick.STAMP_NAME).write_text(json.dumps(stamp))


@pytest.mark.parametrize("change, line", [
    (lambda stamp: stamp.update(format=2),
     f"stamp format 2 unknown to tick {tick.TICK_VERSION}; run schedule again"),
    (lambda stamp: stamp["manifest"].append(
        {"mode": "100644", "type": "blob", "hash": "0" * 40, "path": "pkg/.venv/x"}),
     "tracked path under .venv: pkg/.venv/x"),
    (lambda stamp: stamp["manifest"].append(
        {"mode": "160000", "type": "commit", "hash": "0" * 40, "path": "vendor/lib"}),
     "submodule entry: vendor/lib"),
])
def test_a_stamp_the_tick_cant_copy_fails_with_its_line_and_writes_nothing(
        synced, tmp_path, change, line):
    tree = tmp_path / "tree"
    tick.copy_tree(synced, tree)
    (tree / "stray.txt").write_text("x\n")
    before = snapshot(tree)
    edit_stamp(synced, change)
    with pytest.raises(tick.CopyError) as caught:
        tick.copy_tree(synced, tree)
    assert str(caught.value) == line
    before.pop(str(tick.TREE_COMMIT))
    assert snapshot(tree) == before


def test_the_mode_comes_from_the_manifest_not_the_sync(synced, tmp_path):
    tree = tmp_path / "tree"
    tick.copy_tree(synced, tree)
    (tree / "a.txt").chmod(0o755)
    (synced / "a.txt").chmod(0o755)
    (synced / "bin" / "run.sh").chmod(0o644)
    tick.copy_tree(synced, tree)
    assert (tree / "a.txt").stat().st_mode & 0o777 == 0o644
    assert (tree / "bin" / "run.sh").stat().st_mode & 0o777 == 0o755


def test_on_windows_a_symbolic_link_entry_ends_the_copy_before_anything_is_written(
        synced, tmp_path, monkeypatch):
    tree = tmp_path / "tree"
    (tree / "stray.txt").parent.mkdir(parents=True)
    (tree / "stray.txt").write_text("x\n")
    before = snapshot(tree)
    monkeypatch.setattr(tick, "WINDOWS", True)
    with pytest.raises(tick.CopyError) as caught:
        tick.copy_tree(synced, tree)
    assert str(caught.value) == ("link is a symbolic link, which the copy doesn't make on "
                                 "Windows")
    assert snapshot(tree) == before


def test_on_windows_the_copy_compares_bytes_alone(source, tmp_path, monkeypatch):
    (source / "link").unlink()
    commit_all(source, "no link")
    tick.write_stamp("git", source)
    synced, tree = sync(source, tmp_path / "synced"), tmp_path / "tree"
    tick.copy_tree(synced, tree)
    (tree / "a.txt").chmod(0o755)               # Windows reads executable by extension
    (tree / "bin" / "run.sh").chmod(0o644)
    written = []
    monkeypatch.setattr(tick, "_put", lambda target, make: written.append(target))
    monkeypatch.setattr(tick, "WINDOWS", True)
    tick.copy_tree(synced, tree)
    assert written == [tree / tick.TREE_COMMIT]
    monkeypatch.setattr(tick, "WINDOWS", False)
    written.clear()
    tick.copy_tree(synced, tree)
    assert sorted(written) == sorted([tree / "a.txt", tree / "bin" / "run.sh",
                                      tree / tick.TREE_COMMIT])


class Refused:
    """`os.replace` for `tick`, refused (`PermissionError`) its first `times` calls."""

    def __init__(self, monkeypatch, times):
        self.times, self.calls = times, 0
        self.real = os.replace
        monkeypatch.setattr(tick.os, "replace", self)

    def __call__(self, src, dst):
        self.calls += 1
        if self.calls <= self.times:
            raise PermissionError(13, "Access is denied", str(dst))
        self.real(src, dst)


@pytest.fixture
def fake_clock(monkeypatch):
    fake = FakeClock()
    monkeypatch.setattr(tick, "_clock", fake.clock)
    monkeypatch.setattr(tick, "_sleep", fake.sleep)
    return fake


def test_on_windows_a_replace_refused_twice_then_allowed_lands(
        tmp_path, monkeypatch, fake_clock):
    monkeypatch.setattr(tick, "WINDOWS", True)
    part, target = tmp_path / "x.part", tmp_path / "x"
    part.write_text("new\n")
    refused = Refused(monkeypatch, 2)
    tick._replace(part, target)
    assert target.read_text() == "new\n" and refused.calls == 3
    assert fake_clock.now == pytest.approx(2 * tick.REPLACE_POLL_S)


def test_on_windows_a_replace_refused_past_1_s_fails_as_before(
        tmp_path, monkeypatch, fake_clock):
    monkeypatch.setattr(tick, "WINDOWS", True)
    part = tmp_path / "x.part"
    part.write_text("new\n")
    Refused(monkeypatch, 10_000)
    with pytest.raises(PermissionError):
        tick._replace(part, tmp_path / "x")
    assert tick.REPLACE_RETRY_S <= fake_clock.now < tick.REPLACE_RETRY_S + 2 * tick.REPLACE_POLL_S
    assert part.exists()


def test_off_windows_a_refused_replace_is_not_tried_again(tmp_path, monkeypatch, fake_clock):
    part = tmp_path / "x.part"
    part.write_text("new\n")
    refused = Refused(monkeypatch, 1)
    with pytest.raises(PermissionError):
        tick._replace(part, tmp_path / "x")
    assert refused.calls == 1 and fake_clock.sleeps == 0


def test_the_copy_the_stamp_and_the_tick_file_each_replace_through_the_retry(
        source, synced, tmp_path, monkeypatch):
    replaced = []
    real = tick._replace
    monkeypatch.setattr(tick, "_replace",
                        lambda src, dst: (replaced.append(Path(dst).name), real(src, dst))[1])
    (source / "a.txt").write_text("a2\n")
    commit_all(source)
    tick.write_stamp("git", source)
    assert replaced == [tick.STAMP_NAME]
    sync(source, synced)
    tick.copy_tree(synced, tmp_path / "tree")
    assert "a.txt" in replaced and replaced[-1] == "commit.json"
    run = tick.Tick(tick.read_settings(schedule_json(
        tmp_path / "run", source, record_dir=str(tmp_path / "rec"))), by_hand=False, slack=1)
    replaced.clear()
    where = run.write_tick_file(0)
    assert replaced == [where.name]


class FailAt:
    """`tick._remove` and `tick._rename`, counted; the nth raises as a full disk would."""

    def __init__(self, monkeypatch, n=None):
        self.n, self.count = n, 0
        for name in ("_remove", "_rename"):
            monkeypatch.setattr(tick, name, self.wrap(getattr(tick, name)))

    def wrap(self, real):
        def act(*args):
            self.count += 1
            if self.count == self.n:
                raise OSError(28, "No space left on device")
            return real(*args)
        return act


def test_a_copy_failing_at_any_removal_or_write_leaves_nothing_the_next_copy_trusts(
        source, synced, tmp_path, monkeypatch):
    template = tmp_path / "template"
    tick.copy_tree(synced, template)
    for rel in ("stray.txt", "sub/stray.txt"):
        (template / rel).write_text("x\n")
    (source / "a.txt").write_text("a2\n")
    (source / "bin" / "run.sh").unlink()
    (source / "sub" / "deep" / "e.txt").write_text("e\n")
    c2 = commit_all(source, "c2")
    tick.write_stamp("git", source)
    sync(source, synced)
    with monkeypatch.context() as patch:
        counted = FailAt(patch)
        shutil.copytree(template, tmp_path / "dry", symlinks=True)
        tick.copy_tree(synced, tmp_path / "dry")
    assert counted.count >= 6
    for n in range(1, counted.count + 1):
        tree = tmp_path / f"tree-{n}"
        shutil.copytree(template, tree, symlinks=True)
        with monkeypatch.context() as patch:
            FailAt(patch, n)
            with pytest.raises(tick.CopyError, match="No space left"):
                tick.copy_tree(synced, tree)
        assert not (tree / tick.TREE_COMMIT).exists(), n
        assert tick.copy_tree(synced, tree) == c2
        assert tracked(tree) == committed(source, c2), n
        assert not [p for p in tree.rglob("*") if p.name.endswith(".part")], n
        assert commit_file(tree)["commit"] == c2


# --- the tick --------------------------------------------------------------------------

STAND_UV = r'''#!{python}
import fcntl, json, os, signal, sys, time
from pathlib import Path
here = Path(__file__).resolve().parent
plan = json.loads((here / "plan.json").read_text())
kind = "take" if "take" in sys.argv else "run"
call = {{"kind": kind, "argv": sys.argv[1:], "cwd": os.getcwd(),
        "fd": os.environ.get("MOXI_TEST_TIMED_LOCK_FD"),
        "token": os.environ.get("MOXI_TEST_TIMED_LOCK_TOKEN"),
        "holder": Path(plan["lock"]).read_bytes()[1:].decode("ascii", "replace"),
        "slack": os.environ.get("MOXI_TEST_TIMED_SLACK"),
        "commit_json": Path(".moxi-dev/timed/commit.json").exists()}}
if call["fd"]:
    fd, lock = int(call["fd"]), Path(plan["lock"])
    handed, ours = os.fstat(fd), lock.stat()
    call["fd_on_lock"] = (handed.st_dev, handed.st_ino) == (ours.st_dev, ours.st_ino)
    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    other = os.open(lock, os.O_RDWR)
    try:
        fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
        call["held_by_tick"] = False
    except BlockingIOError:
        call["held_by_tick"] = True
with open(here / "calls.jsonl", "a") as fh:
    fh.write(json.dumps(call) + "\n")
step = plan.get(kind, {{}})
if step.get("ignore_int"):
    signal.signal(signal.SIGINT, signal.SIG_IGN)
time.sleep(step.get("sleep_s", 0))
code = step.get("exit", 0)
end = "\r\n" if step.get("crlf") else "\n"
if kind == "run":
    print("measuring", end=end)
    print(f"moxi-dev timed: commit 0123456789ab on host-a | passed 1, failed 0, "
          f"skipped 0, not measured {{step.get('not_measured', 0)}} | total 1.0 s | "
          f"exit {{code}}", end=end)
sys.exit(code)
'''


class Uv:
    """The stand-in `uv`: `plan` says how each kind of call ends, `calls()` what came."""

    def __init__(self, bin_dir, lock):
        bin_dir.mkdir(parents=True, exist_ok=True)
        self.dir, self.path = bin_dir, bin_dir / "uv"
        self.path.write_text(STAND_UV.format(python=sys.executable))
        self.path.chmod(0o755)
        self.plan(lock=str(lock))

    def plan(self, **kw):
        where = self.dir / "plan.json"
        data = json.loads(where.read_text()) if where.exists() else {}
        where.write_text(json.dumps({**data, **kw}))

    def calls(self, kind=None):
        where = self.dir / "calls.jsonl"
        rows = [json.loads(line) for line in where.read_text().splitlines()] \
            if where.exists() else []
        return [row for row in rows if kind in (None, row["kind"])]


class Run:
    def __init__(self, run_dir, uv, lock, record_dir, source):
        self.dir, self.uv, self.lock, self.record_dir = run_dir, uv, lock, record_dir
        self.source, self.tree = source, run_dir / "tree"

    def settings(self, **kw):
        data = json.loads((self.dir / tick.SCHEDULE_JSON).read_text())
        (self.dir / tick.SCHEDULE_JSON).write_text(json.dumps({**data, **kw}))

    def tick(self, *argv):
        return tick.main(list(argv), run_dir=self.dir)

    def tick_files(self):
        ticks = self.record_dir / "host-a" / "ticks"
        return sorted(ticks.iterdir()) if ticks.exists() else []

    def only_tick(self):
        files = self.tick_files()
        assert len(files) == 1, files
        return files[0], json.loads(files[0].read_text())

    def hold_lock(self):
        self.lock.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.lock, os.O_RDWR | os.O_CREAT, 0o644)
        fcntl.flock(fd, fcntl.LOCK_EX)
        return fd


@pytest.fixture
def clone_run(source, tmp_path):
    run_dir = tmp_path / "run"
    git(source, "worktree", "add", "-q", "--detach", str(run_dir / "tree"), "main")
    lock = source / ".git" / "moxi-dev" / "timed" / ".run-lock"
    uv = Uv(tmp_path / "bin", lock)
    schedule_json(run_dir, source, uv=str(uv.path))
    return Run(run_dir, uv, lock, source / ".git" / "moxi-dev" / "timed", source)


@pytest.fixture
def synced_run(source, synced, tmp_path):
    run_dir = tmp_path / "run"
    lock = run_dir / "tree" / tick.TREE_RUN_LOCK
    uv = Uv(tmp_path / "bin", lock)
    results = tmp_path / "results"
    schedule_json(run_dir, synced, has_git=False, git=None, record_dir=str(results),
                  uv=str(uv.path))
    return Run(run_dir, uv, lock, results, synced)


TICK_NAME = re.compile(r"[0-9]{8}T[0-9]{6}Z\.json")


def test_a_clone_tick_checks_out_main_and_runs_with_the_factor_and_the_descriptor(
        clone_run, monkeypatch, capsys):
    (clone_run.source / "a.txt").write_text("moved on\n")
    main = commit_all(clone_run.source, "moved")
    clone_run.settings(slack=3.1, idle_line=1.5)
    monkeypatch.setenv("INVOCATION_ID", "abc123")
    monkeypatch.setenv(tick.TIMED_SLACK_ENV, "9")
    assert clone_run.tick() == 0
    assert git(clone_run.tree, "rev-parse", "HEAD").strip() == main
    [call] = clone_run.uv.calls()
    assert call["argv"] == ["run", "--locked", "--python", PYTHON, "moxi-dev", "timed",
                            "--scheduled", "--machine", "host-a", "--idle-line", "1.5"]
    assert Path(call["cwd"]) == clone_run.tree
    assert call["slack"] == "3.1" and call["fd_on_lock"] and call["held_by_tick"]
    path, data = clone_run.only_tick()
    assert TICK_NAME.fullmatch(path.name)
    assert data == {
        "format": tick.TICK_FORMAT, "machine": "host-a", "started": data["started"],
        "tick_version": tick.TICK_VERSION, "commit": main,
        "steps": {"lock": "ok", "stamp": "skipped", "tree": "ok", "run": "ok",
                  "take": "skipped"},
        "failure": None, "not_settled": None,
        "summary": ("moxi-dev timed: commit 0123456789ab on host-a | passed 1, failed 0, "
                    "skipped 0, not measured 0 | total 1.0 s | exit 0"),
        "run_exit": 0, "not_measured": 0, "exit": 0, "invocation": "abc123"}
    assert path.name == data["started"].replace("-", "").replace(":", "") + ".json"
    out = capsys.readouterr().out
    assert "measuring\n" in out and out.endswith("moxi-dev timed tick: host-a: exit 0\n")


def test_the_env_names_the_tick_writes_are_the_kits():
    from moxi_dev import testing, timed
    assert tick.TIMED_LOCK_FD_ENV == testing.TIMED_LOCK_FD_ENV
    assert tick.TIMED_LOCK_TOKEN_ENV == testing.TIMED_LOCK_TOKEN_ENV
    assert tick.TIMED_SLACK_ENV == testing.TIMED_SLACK_ENV
    assert tick.TREE_RUN_LOCK == timed.TREE_TIMED_DIR / timed.RUN_LOCK
    assert tick.COMMON_RUN_LOCK == Path("moxi-dev") / "timed" / timed.RUN_LOCK


@pytest.mark.parametrize("code", [0, 1, 2])
def test_the_ticks_exit_is_the_runs_when_every_other_step_held(clone_run, code):
    clone_run.uv.plan(run={"exit": code})
    assert clone_run.tick() == code
    _, data = clone_run.only_tick()
    assert data["exit"] == code and data["run_exit"] == code
    if code == 0:
        assert data["steps"]["run"] == "ok" and data["failure"] is None
    else:
        assert data["steps"]["run"] == "failed"
        assert data["failure"] == f"moxi-dev timed tick: host-a: run failed: exit {code}"
        assert data["summary"].endswith(f"exit {code}")


def test_a_run_that_exits_3_ends_the_tick_0_and_its_tick_file_keeps_the_3_and_the_count(
        clone_run, capsys):
    clone_run.uv.plan(run={"exit": 3, "not_measured": 12})
    assert clone_run.tick() == 0
    _, data = clone_run.only_tick()
    assert data["exit"] == 0 and data["run_exit"] == 3 and data["not_measured"] == 12
    assert data["steps"]["run"] == "ok" and data["failure"] is None
    assert capsys.readouterr().out.endswith("moxi-dev timed tick: host-a: exit 0\n")


@pytest.mark.parametrize(("count", "note", "expected"), [
    (9, None, 9),
    (0, None, 0),
    (7, "already measured", None),
])
def test_the_not_measured_count_is_read_from_the_runs_own_summary_line(
        count, note, expected):
    result = timed.Result(note=note)
    result.counts["not measured"] = count
    assert tick.not_measured(result.line()) == expected


def test_a_held_lock_exits_2_with_its_line_and_leaves_a_clones_tree(clone_run, capsys):
    before = git(clone_run.tree, "rev-parse", "HEAD").strip()
    (clone_run.source / "a.txt").write_text("moved on\n")
    commit_all(clone_run.source, "moved")
    fd = clone_run.hold_lock()
    try:
        assert clone_run.tick() == 2
    finally:
        os.close(fd)
    line = ("moxi-dev timed tick: host-a: lock failed: another timed run is measuring in "
            "this clone")
    assert line in capsys.readouterr().out
    assert git(clone_run.tree, "rev-parse", "HEAD").strip() == before
    assert clone_run.uv.calls() == []
    _, data = clone_run.only_tick()
    assert data["exit"] == 2 and data["failure"] == line and data["commit"] is None
    assert data["run_exit"] is None and data["not_measured"] is None
    assert data["steps"] == {"lock": "failed", "stamp": "skipped", "tree": "skipped",
                             "run": "skipped", "take": "skipped"}


def test_a_held_lock_leaves_a_synced_run_tree_as_it_was(synced_run):
    assert synced_run.tick() == 0
    (synced_run.tree / "stray.txt").write_text("x\n")
    (synced_run.source / "a.txt").write_text("half synced\n")
    before = snapshot(synced_run.tree)
    fd = synced_run.hold_lock()
    try:
        assert synced_run.tick() == 2
    finally:
        os.close(fd)
    assert snapshot(synced_run.tree) == before
    assert (synced_run.tree / tick.TREE_COMMIT).exists()


class Msvcrt:
    """`msvcrt`'s byte-range lock, standing in: byte 0 is held by another process while
    `held`; every call is kept with the offset it locks at."""

    LK_NBLCK, LK_UNLCK = 2, 0

    def __init__(self, *, held=False):
        self.held, self.calls = held, []

    def locking(self, fd, mode, nbytes):
        self.calls.append((mode, nbytes, os.lseek(fd, 0, os.SEEK_CUR)))
        if mode == self.LK_NBLCK and self.held:
            raise PermissionError(13, "Permission denied")

    def setmode(self, fd, mode):
        self.calls.append(("setmode", mode))


@pytest.fixture
def windows_lock(monkeypatch):
    """The tick's run lock as on Windows: `msvcrt`'s, standing in, and no `fcntl`."""
    fake = Msvcrt()
    monkeypatch.setattr(tick, "fcntl", None)
    monkeypatch.setattr(tick, "msvcrt", fake)
    return fake


def test_on_windows_the_tick_locks_byte_0_and_writes_its_token_before_the_tree(
        clone_run, windows_lock, monkeypatch, tmp_path):
    clone_run.settings(takes={"host-b": str(tmp_path / "moxi-timed-host-b")})
    at_tree = []
    tree = tick.Tick.tree

    def tree_seen(self):
        at_tree.append(clone_run.lock.read_bytes())
        return tree(self)

    monkeypatch.setattr(tick.Tick, "tree", tree_seen)
    monkeypatch.setenv(tick.TIMED_LOCK_FD_ENV, "7")
    assert clone_run.tick() == 0
    run, take = clone_run.uv.calls()
    assert re.fullmatch(r"[0-9a-f]{32}", run["token"])
    assert at_tree == [b"\0" + run["token"].encode() + b"\n"]
    assert run["holder"] == run["token"] + "\n"
    # The run gets the token and no descriptor; a take gets neither.
    assert run["fd"] is None
    assert take["kind"] == "take" and take["token"] is None and take["fd"] is None
    # Byte 0 is locked without waiting, and let go of before the tick closes the file.
    assert windows_lock.calls == [(Msvcrt.LK_NBLCK, 1, 0), ("setmode", 0),
                                  (Msvcrt.LK_UNLCK, 1, 0)]
    assert clone_run.only_tick()[1]["steps"]["lock"] == "ok"


def test_on_windows_a_held_lock_exits_2_with_its_line(clone_run, windows_lock, capsys):
    windows_lock.held = True
    assert clone_run.tick() == 2
    assert ("moxi-dev timed tick: host-a: lock failed: another timed run is measuring in "
            "this clone") in capsys.readouterr().out
    assert clone_run.uv.calls() == []


def test_each_tick_writes_a_fresh_token(clone_run, windows_lock):
    assert clone_run.tick() == 0
    assert clone_run.tick() == 0
    first, second = (call["token"] for call in clone_run.uv.calls())
    assert first != second


class FakeJob:
    """A Job Object standing in: `start` starts the process plainly (no suspended start
    off Windows) and keeps what it was given; `terminate` kills that process."""

    def __init__(self, win, **kw):
        self.win, self.kw, self.proc = win, kw, None
        self.start_kw, self.terminated, self.closed = None, 0, False

    def start(self, args, **kw):
        self.start_kw = dict(kw)
        if self.win.start_raises:
            raise OSError("putting process 4242 in a job: Access is denied")
        kw.pop("creationflags")
        self.proc = subprocess.Popen(args, **kw)
        return self.proc

    def terminate(self):
        self.terminated += 1
        self.proc.kill()

    def close(self):
        self.closed = True


class FakeWin:
    """`tick_win`, standing in: its `Job` and `is_below_normal`."""

    def __init__(self):
        self.jobs, self.below, self.job_raises, self.start_raises = [], False, False, False

    def Job(self, **kw):  # noqa: N802 -- stands in for the core's class
        if self.job_raises:
            raise OSError("CreateJobObjectW: Access is denied")
        job = FakeJob(self, **kw)
        self.jobs.append(job)
        return job

    def is_below_normal(self):
        return self.below


@pytest.fixture
def windows(windows_lock, monkeypatch):
    """The tick as on Windows: `msvcrt`'s lock, the Windows forms switched on, and
    `tick_win` standing in, loaded from the run directory."""
    fake = FakeWin()
    fake.loaded = []
    monkeypatch.setattr(tick, "WINDOWS", True)
    monkeypatch.setattr(tick, "_load_win",
                        lambda run_dir: (fake.loaded.append(run_dir), fake)[1])
    return fake


def test_on_windows_the_run_starts_in_its_own_kill_on_close_job(clone_run, windows,
                                                                  monkeypatch, capsys):
    monkeypatch.setenv("INVOCATION_ID", "abc123")
    assert clone_run.tick() == 0
    assert windows.loaded == [clone_run.dir]
    [job] = windows.jobs
    assert job.kw == {"kill_on_close": True}
    assert job.start_kw["creationflags"] == tick.CREATE_NO_WINDOW
    assert job.start_kw["cwd"] == clone_run.tree
    assert job.start_kw["stdout"] == subprocess.PIPE
    assert "pass_fds" not in job.start_kw and "process_group" not in job.start_kw
    assert job.closed and job.terminated == 0
    [call] = clone_run.uv.calls()
    assert call["token"] and call["fd"] is None
    _, data = clone_run.only_tick()
    assert data["steps"]["run"] == "ok" and data["summary"].endswith("exit 0")
    assert data["invocation"] is None
    assert "measuring\n" in capsys.readouterr().out


@pytest.mark.parametrize("where", ["job", "start"])
def test_on_windows_a_run_that_cant_start_exits_2_and_the_take_and_tick_file_follow(
        clone_run, windows, tmp_path, where):
    clone_run.settings(takes={"host-b": str(tmp_path / "moxi-timed-host-b")})
    setattr(windows, f"{where}_raises", True)
    assert clone_run.tick() == 2
    assert [call["kind"] for call in clone_run.uv.calls()] == ["take"]
    _, data = clone_run.only_tick()
    assert data["steps"]["run"] == "failed" and data["steps"]["take"] == "ok"
    assert data["failure"].startswith(
        "moxi-dev timed tick: host-a: run failed: could not start: ")
    assert data["exit"] == 2
    assert all(job.closed for job in windows.jobs)


def test_on_windows_below_normal_priority_starts_no_run_and_exits_2(
        clone_run, windows, tmp_path):
    clone_run.settings(takes={"host-b": str(tmp_path / "moxi-timed-host-b")})
    windows.below = True
    assert clone_run.tick() == 2
    assert windows.jobs == []
    assert [call["kind"] for call in clone_run.uv.calls()] == ["take"]
    _, data = clone_run.only_tick()
    assert data["failure"] == ("moxi-dev timed tick: host-a: run failed: below normal "
                               "priority; run schedule again")
    assert data["steps"]["run"] == "failed" and data["exit"] == 2


def test_on_windows_a_run_past_its_bound_ends_its_job_at_once_and_exits_1(
        clone_run, windows, monkeypatch):
    monkeypatch.setattr(tick, "RUN_BOUND_S", 0.5)
    clone_run.uv.plan(run={"sleep_s": 60, "ignore_int": True})
    began = time.monotonic()
    assert clone_run.tick() == 1
    assert time.monotonic() - began < tick.KILL_GRACE_S / 3
    [job] = windows.jobs
    assert job.terminated == 1 and job.closed
    _, data = clone_run.only_tick()
    assert data["failure"] == "moxi-dev timed tick: host-a: run failed: cut at 0.00833333 minutes"
    assert data["exit"] == 1


def test_on_windows_a_missing_tick_win_py_exits_2_naming_schedule(clone_run, windows_lock,
                                                                  monkeypatch):
    monkeypatch.setattr(tick, "WINDOWS", True)
    assert clone_run.tick() == 2
    _, data = clone_run.only_tick()
    assert data["failure"].startswith(
        "moxi-dev timed tick: host-a: run failed: could not start: tick_win.py: ")
    assert data["failure"].endswith("; run schedule again")
    assert clone_run.uv.calls() == []


def test_tick_win_py_is_loaded_only_on_windows(clone_run):
    (clone_run.dir / tick.TICK_WIN).write_text("raise SystemExit('loaded')\n")
    assert clone_run.tick() == 0


def test_tick_win_py_loads_by_path_as_its_own_module(tmp_path):
    from moxi import _win
    shutil.copy2(_win.__file__, tmp_path / tick.TICK_WIN)
    loaded = tick._load_win(tmp_path)
    assert loaded is not _win and loaded.__file__ == str(tmp_path / tick.TICK_WIN)
    assert callable(loaded.Job) and callable(loaded.is_below_normal)


def test_git_and_each_take_start_with_no_window(clone_run, tmp_path, monkeypatch):
    clone_run.settings(takes={"host-b": str(tmp_path / "moxi-timed-host-b")})
    marked = []
    real = subprocess.run

    def run(cmd, **kw):
        marked.append((Path(cmd[0]).name, kw.pop("creationflags", None)))
        return real(cmd, **kw)

    monkeypatch.setattr(tick, "_NO_WINDOW", {"creationflags": tick.CREATE_NO_WINDOW})
    monkeypatch.setattr(tick.subprocess, "run", run)
    assert clone_run.tick() == 0
    assert {name for name, _ in marked} == {"git", "uv"}
    assert {flags for _, flags in marked} == {tick.CREATE_NO_WINDOW}


def test_with_no_console_every_line_lands_in_tick_log(clone_run, tmp_path, monkeypatch,
                                                      capsys):
    clone_run.settings(takes={"host-b": str(tmp_path / "moxi-timed-host-b")})
    clone_run.uv.plan(take={"exit": 2})
    monkeypatch.setattr(sys, "stdout", None)
    assert clone_run.tick() == 2
    assert sys.stdout is None
    log = (clone_run.dir / tick.TICK_LOG).read_text()
    assert "measuring\n" in log
    assert "moxi-dev timed: commit 0123456789ab on host-a" in log
    assert "moxi-dev timed tick: host-a: take failed: host-b: exit 2\n" in log
    assert log.endswith("moxi-dev timed tick: host-a: exit 2\n")
    assert capsys.readouterr().out == ""
    assert clone_run.tick() == 2
    assert (clone_run.dir / tick.TICK_LOG).read_text().count("exit 2\n") == 4


def test_tick_log_rolls_past_its_size(clone_run, monkeypatch):
    monkeypatch.setattr(tick, "TICK_LOG_ROLL_MIB", 300 / 1024 / 1024)
    monkeypatch.setattr(sys, "stdout", None)
    for _ in range(3):
        assert clone_run.tick() == 0
    log, rolled = clone_run.dir / tick.TICK_LOG, clone_run.dir / f"{tick.TICK_LOG}.1"
    assert rolled.exists() and rolled.stat().st_size > 300
    assert not log.exists() or log.stat().st_size <= 300 + 200
    assert not (clone_run.dir / f"{tick.TICK_LOG}.2").exists()


def test_a_run_past_its_bound_is_cut_and_the_tick_exits_1(clone_run, monkeypatch):
    monkeypatch.setattr(tick, "RUN_BOUND_S", 0.5)
    monkeypatch.setattr(tick, "KILL_GRACE_S", 0.5)
    for plan in ({"sleep_s": 60}, {"sleep_s": 60, "ignore_int": True}):
        clone_run.uv.plan(run=plan)
        began = time.monotonic()
        assert clone_run.tick() == 1
        assert time.monotonic() - began < 15
    for path in clone_run.tick_files():
        data = json.loads(path.read_text())
        assert data["exit"] == 1 and data["steps"]["run"] == "failed"
        assert data["failure"].startswith("moxi-dev timed tick: host-a: run failed: cut at ")


def test_a_take_runs_after_the_run_whatever_it_did_and_one_that_fails_exits_2(
        clone_run, tmp_path):
    results = tmp_path / "moxi-timed-host-b"
    clone_run.settings(takes={"host-b": str(results)})
    clone_run.uv.plan(run={"exit": 1})
    assert clone_run.tick() == 1
    assert [call["kind"] for call in clone_run.uv.calls()] == ["run", "take"]
    take = clone_run.uv.calls("take")[0]
    assert take["argv"] == ["run", "--locked", "--python", PYTHON, "moxi-dev", "timed",
                            "take", str(results / "host-b"), "--machine", "host-b"]
    assert Path(take["cwd"]) == clone_run.tree and take["fd"] is None
    clone_run.uv.plan(run={"exit": 0}, take={"exit": 2})
    time.sleep(1.1)                         # the next tick file's name is the next second
    assert clone_run.tick() == 2
    data = json.loads(clone_run.tick_files()[-1].read_text())
    assert data["exit"] == 2 and data["steps"]["take"] == "failed"
    assert data["failure"] == "moxi-dev timed tick: host-a: take failed: host-b: exit 2"


def test_a_tick_that_writes_the_stamp_writes_it_first(clone_run):
    clone_run.settings(writes_stamp=True)
    assert clone_run.tick() == 0
    assert stamp_of(clone_run.source)["commit"] == git(clone_run.source, "rev-parse",
                                                       "main").strip()
    assert clone_run.only_tick()[1]["steps"]["stamp"] == "ok"


def test_a_hand_tick_runs_unscheduled_at_its_factor_and_writes_no_tick_file(
        clone_run, tmp_path):
    clone_run.settings(writes_stamp=True, slack=3.1, takes={"host-b": str(tmp_path / "r")})
    assert clone_run.tick("--hand", "--slack", "2") == 0
    [call] = clone_run.uv.calls()
    assert call["argv"] == ["run", "--locked", "--python", PYTHON, "moxi-dev", "timed",
                            "--machine", "host-a"]
    assert call["slack"] == "2" and call["fd_on_lock"]
    assert clone_run.tick_files() == []
    assert not (clone_run.source / tick.STAMP_NAME).exists()


@pytest.mark.parametrize("by_hand", [False, True])
def test_the_runs_command_names_the_recorded_python_and_puts_scheduled_after_timed(
        clone_run, tmp_path, by_hand):
    clone_run.settings(record_dir=str(tmp_path / "records"), idle_line=1.5)
    run = tick.Tick(tick.read_settings(clone_run.dir), by_hand=by_hand, slack=1.0)
    scheduled = [] if by_hand else ["--scheduled"]
    assert run.run_cmd() == [
        str(clone_run.uv.path), "run", "--locked", "--python", PYTHON, "moxi-dev", "timed",
        *scheduled, "--machine", "host-a", "--record-dir", str(tmp_path / "records"),
        "--idle-line", "1.5"]


def test_a_run_whose_lines_end_in_crlf_leaves_no_cr_in_the_tick(clone_run, monkeypatch,
                                                                 capsys):
    clone_run.uv.plan(run={"crlf": True})
    assert clone_run.tick() == 0
    _, data = clone_run.only_tick()
    assert data["summary"] == ("moxi-dev timed: commit 0123456789ab on host-a | passed 1, "
                               "failed 0, skipped 0, not measured 0 | total 1.0 s | exit 0")
    out = capsys.readouterr().out
    assert "measuring\n" in out and "\r" not in out
    monkeypatch.setattr(sys, "stdout", None)
    time.sleep(1.1)                         # the next tick file's name is the next second
    assert clone_run.tick() == 0
    log = (clone_run.dir / tick.TICK_LOG).read_bytes()
    assert b"measuring\n" in log and b"exit 0\n" in log and b"\r" not in log
    assert "\r" not in json.loads(clone_run.tick_files()[-1].read_text())["summary"]


def test_a_synced_tick_runs_on_the_verified_copy_and_files_its_tick_in_the_results(
        synced_run, source):
    assert synced_run.tick() == 0
    [call] = synced_run.uv.calls()
    assert call["argv"][-2:] == ["--record-dir", str(synced_run.record_dir)]
    assert call["commit_json"] and call["fd_on_lock"] and call["held_by_tick"]
    main = git(source, "rev-parse", "main").strip()
    _, data = synced_run.only_tick()
    assert data["commit"] == main and data["exit"] == 0


def test_a_synced_tick_whose_tree_hasnt_settled_exits_0_with_its_cause(synced_run, capsys):
    (synced_run.source / "a.txt").write_text("half synced\n")
    assert synced_run.tick() == 0
    assert ("moxi-dev timed tick: host-a: not measured: tree not settled: differs a.txt"
            in capsys.readouterr().out)
    assert synced_run.uv.calls() == []
    _, data = synced_run.only_tick()
    assert data["not_settled"] == "differs a.txt" and data["failure"] is None
    assert data["steps"]["tree"] == "not settled" and data["exit"] == 0
    assert data["commit"] is None


def test_a_synced_tick_whose_copy_fails_exits_2_with_its_line(synced_run):
    edit_stamp(synced_run.source, lambda stamp: stamp.update(format=2))
    assert synced_run.tick() == 2
    _, data = synced_run.only_tick()
    assert data["failure"] == (f"moxi-dev timed tick: host-a: copy failed: stamp format 2 "
                               f"unknown to tick {tick.TICK_VERSION}; run schedule again")
    assert data["steps"]["tree"] == "failed" and synced_run.uv.calls() == []


def test_the_tick_runs_as_a_copy_in_its_run_dir(synced_run):
    shutil.copy2(Path(tick.__file__), synced_run.dir / "tick.py")
    proc = subprocess.run([sys.executable, "-I", str(synced_run.dir / "tick.py")],
                          capture_output=True, text=True, check=False, timeout=60)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert proc.stdout.endswith("moxi-dev timed tick: host-a: exit 0\n")
    assert synced_run.only_tick()[1]["exit"] == 0


def test_tick_imports_nothing_outside_the_standard_library():
    tree = ast.parse(Path(tick.__file__).read_text())
    names = {alias.name.split(".")[0] for node in ast.walk(tree)
             if isinstance(node, ast.Import) for alias in node.names}
    names |= {node.module.split(".")[0] for node in ast.walk(tree)
              if isinstance(node, ast.ImportFrom) and node.level == 0}
    assert names and names <= set(sys.stdlib_module_names) | {"__future__"}
    assert not [node for node in ast.walk(tree)
                if isinstance(node, ast.ImportFrom) and node.level]


#: The functions of the core's `_win.py` that may import from `moxi`: none the tick calls
#: or reaches through what it calls.
WIN_MOXI_IMPORTERS = frozenset({"private_dir"})
#: What the tick calls in `tick_win.py`, and what those reach.
TICK_REACHES = frozenset({"Job", "_bind", "_error", "is_below_normal"})


def moxi_imports(source):
    """Each import in `source` as (the top-level name it sits in, or None at module
    level; whether it imports from `moxi`, a relative import counting as one; the module
    it names)."""
    found = []

    def visit(node, outer):
        for child in ast.iter_child_nodes(node):
            inside = outer
            if outer is None and isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef,
                                                    ast.ClassDef)):
                inside = child.name
            if isinstance(child, ast.Import):
                for alias in child.names:
                    root = alias.name.split(".")[0]
                    found.append((outer, root == "moxi", root))
            elif isinstance(child, ast.ImportFrom):
                root = (child.module or "").split(".")[0]
                found.append((outer, child.level > 0 or root == "moxi",
                              "." * child.level + (child.module or "")))
            visit(child, inside)

    visit(ast.parse(source), None)
    return found


def misplaced(source):
    """The imports `source` may not have, as `_win.py`'s rule says."""
    stdlib = set(sys.stdlib_module_names) | {"__future__"}
    return [(outer, name) for outer, from_moxi, name in moxi_imports(source)
            if (from_moxi and outer not in WIN_MOXI_IMPORTERS)
            or (not from_moxi and name.split(".")[0] not in stdlib)]


def test_the_cores_win_py_imports_from_moxi_only_where_the_tick_never_reaches():
    from moxi import _win
    source = Path(_win.__file__).read_text(encoding="utf-8")
    assert misplaced(source) == []
    assert any(from_moxi for _, from_moxi, _ in moxi_imports(source))
    assert not WIN_MOXI_IMPORTERS & TICK_REACHES
    tree = ast.parse(source)
    top = {node.name for node in tree.body if isinstance(node, (ast.FunctionDef,
                                                                 ast.ClassDef))}
    assert TICK_REACHES | WIN_MOXI_IMPORTERS <= top


@pytest.mark.parametrize("source, outer", [
    ("from .files import _make_dirs\n", None),
    ("import moxi.files\n", None),
    ("class Job:\n    def start(self):\n        from .files import replace\n", "Job"),
    ("def is_below_normal():\n    from moxi import files\n", "is_below_normal"),
    ("def _bind():\n    from . import proc\n", "_bind"),
    ("import requests\n", None),
])
def test_the_win_py_rule_catches_each_import_the_copy_couldnt_make(source, outer):
    assert [found[0] for found in misplaced(source)] == [outer]


def test_the_win_py_rule_lets_private_dir_import_from_moxi():
    assert misplaced("import os\ndef private_dir(path):\n    from .files import _make_dirs\n"
                     ) == []


#: `tick.py`'s digest at this `TICK_VERSION`. A change to `tick.py` raises `TICK_VERSION`
#: and pins its new digest here, since every machine's copy is as old as its schedule.
TICK_DIGEST = (7, "4040345aba638a1c92d828d8a08e2d30174c7543dfbaa62563f8b4b886636ff7")


def test_tick_py_is_pinned_beside_its_version():
    body = Path(tick.__file__).read_bytes().replace(b"\r\n", b"\n")
    digest = hashlib.sha256(body).hexdigest()
    assert (tick.TICK_VERSION, digest) == TICK_DIGEST, (
        "tick.py changed: raise TICK_VERSION and pin the new digest in TICK_DIGEST")


#: The digest each earlier `TICK_VERSION` shipped with on main. A version names one
#: `tick.py`, so `show` can mark every machine whose copy differs from this one.
SHIPPED_TICK_DIGESTS = {
    3: "51dbe4129b55f396b9648583c8dc2df4e8f7b1756886669d17d3e07228b097bf",
    4: "921a731ae9d98b9fbecd817cbdc1efe6360a76ad567566fa1e07804a48155287",
    5: "dc26b67b846265175d80bef784d9c1ae03197869117624c516d8422c663a2c28",
    6: "c4874c5a68201f27b1272452d78d024909df4117b1d0a8c4976f05c51ca91cae",
}


def test_a_shipped_tick_version_is_never_reused_for_another_tick_py():
    body = Path(tick.__file__).read_bytes().replace(b"\r\n", b"\n")
    digest = hashlib.sha256(body).hexdigest()
    assert tick.TICK_VERSION >= max(SHIPPED_TICK_DIGESTS)
    assert SHIPPED_TICK_DIGESTS.get(tick.TICK_VERSION, digest) == digest, (
        f"TICK_VERSION {tick.TICK_VERSION} already shipped for another tick.py: raise it")


#: A `uv` whose `run ... moxi-dev ARGS` starts `moxi-dev`'s own `main` through `VERB_ENTRY`,
#: and whose every other call (the run's `uv lock --check`) fails.
UV_TO_VERB = r'''#!{python}
import os, sys
args = sys.argv[1:]
if args[:1] == ["run"]:
    rest = args[args.index("moxi-dev") + 1:]
    os.execv(sys.executable, [sys.executable, {entry!r}, *rest])
print("stand-in uv: refused", *args, flush=True)
sys.exit(1)
'''

#: The `moxi-dev` entry with `memory_cap.tests` on and the run cap made by a watch, so
#: the verb restarts itself capped on every system.
VERB_ENTRY = r'''import sys
from moxi import proc
from moxi_dev import cli
proc.cap_policy = lambda env=None: proc.Policy(tests=True)
proc.capped_here = lambda: None
proc.cap_plan = lambda cap, env=None: proc.CapPlan(cap, "watch", "test")
sys.exit(cli.main(sys.argv[1:]))
'''


@pytest.mark.skipif(os.name == "nt", reason="a tick on Windows hands on its lock's token")
def test_the_ticks_run_restarted_in_its_memory_cap_finds_the_lock_descriptor_open(
        source, tmp_path, monkeypatch, capsys):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    entry = tmp_path / "verb_entry.py"
    entry.write_text(VERB_ENTRY)
    uv = bin_dir / "uv"
    uv.write_text(UV_TO_VERB.format(python=sys.executable, entry=str(entry)))
    uv.chmod(0o755)
    run_dir = schedule_json(tmp_path / "run", source, has_git=False, git=None,
                            record_dir=str(tmp_path / "results"), uv=str(uv))
    tree = run_dir / "tree"
    (tree / ".moxi-dev" / "timed").mkdir(parents=True)
    (tree / "pyproject.toml").write_text('[tool.uv.workspace]\nmembers = []\n')
    (tree / tick.TREE_COMMIT).write_text(json.dumps({"format": 1, "commit": "a" * 40}))
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    run = tick.Tick(tick.read_settings(run_dir), by_hand=True, slack=1.0)
    try:
        assert run.lock()
        run.run()
    finally:
        os.close(run.fd)
    out = capsys.readouterr().out
    assert "is not open on" not in out, out
    assert "moxi-dev timed: uv.lock is stale" in out, out
    assert run.run_exit == 2
