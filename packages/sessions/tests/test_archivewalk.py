"""Walks over scratch transcripts and stand-ins for interrupted files and folders."""

from __future__ import annotations

import builtins
import io
import json
import os
import shutil
import stat
import subprocess
import sys
import time
import uuid
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest
from conftest import THREAD, THREAD_B, assistant_line, rollout_lines, user_line, write_rollout
from moxi import proc
from moxi_dev.testing import timed_slack

from moxi_sessions import archived, archives, archivewalk, catalog, cloud
from moxi_sessions.archived import ArchiveKey
from moxi_sessions.claude import parse_timestamp
from moxi_sessions.find import _Walk

PRIVATE_MESSAGE = "a private transcript message for the privacy test"


@pytest.fixture
def old_dir(tmp_path):
    root = tmp_path / "old"
    root.mkdir()
    return root


def transcript(root, number, *, project="project", cwd=None, stamp="2026-08-25T12:00:00Z",
               title="Earlier work", entrypoint="cli"):
    session_id = str(uuid.UUID(int=number))
    first = json.loads(user_line(session_id=session_id, ts="2026-08-23T06:00:00Z"))
    first.update(cwd=str(cwd or root), entrypoint=entrypoint, version="0.0.0", promptId="p1")
    first["message"]["content"] = PRIVATE_MESSAGE
    lines = [json.dumps(first),
             assistant_line(session_id=session_id, ts="2026-08-25T10:00:00Z"),
             json.dumps({"type": "custom-title", "customTitle": title,
                         "sessionId": session_id, "timestamp": stamp})]
    path = root / project / f"{session_id}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def run(key):
    archived.sync_archives((key,))
    walk_id = uuid.uuid4().hex
    with closing(archived.connect()) as conn:
        assert archived.reserve_walk(conn, key, walk_id, time.time())
    archivewalk._run(key, walk_id)
    return archived.read_snapshot((key,))


def tree(root):
    def details(path):
        st = path.stat()
        return st.st_size, st.st_mtime_ns, st.st_ctime_ns

    return {path.relative_to(root): details(path) for path in (root, *root.rglob("*"))}


def test_claude_rows_count_agents_keep_record_times_and_leave_the_tree_alone(old_dir, tmp_path):
    key = ArchiveKey("claude", str(old_dir))
    project_dir = tmp_path / "work"
    project_dir.mkdir()
    copied = transcript(old_dir, 1, cwd=project_dir, stamp="2026-08-24T12:34:56Z",
                        title="A name", entrypoint="sdk-py")
    newer = transcript(old_dir, 2, cwd=project_dir)
    os.utime(copied, (time.time(), time.time()))
    subagents_dir = copied.with_suffix("") / "subagents"
    workflow_dir = subagents_dir / "workflows" / "wf_test"
    workflow_dir.mkdir(parents=True)
    (subagents_dir / "agent-build.jsonl").write_text("", encoding="utf-8")
    (workflow_dir / "agent-check.jsonl").write_text("", encoding="utf-8")
    alone_dir = copied.parent / str(uuid.UUID(int=3)) / "subagents"
    alone_dir.mkdir(parents=True)
    (alone_dir / "agent-alone.jsonl").write_text("", encoding="utf-8")

    before = tree(old_dir)
    snapshot = run(key)
    assert tree(old_dir) == before
    assert [row.file.session_id for row in snapshot.rows] == [newer.stem, copied.stem]
    record = snapshot.rows[1].file
    assert record.path == copied.relative_to(old_dir).as_posix()
    assert record.name == "A name"
    assert record.model == "claude-model-x"
    assert record.by_program
    assert record.started == parse_timestamp("2026-08-23T06:00:00Z")
    assert record.last_at == parse_timestamp("2026-08-24T12:34:56Z")
    assert record.work_dir == str(project_dir) and record.work_dir_exists
    assert record.subagents == 2
    assert snapshot.archives[0].status(time.time()) == ("ready", None)
    assert snapshot.archives[0].read_count == 2
    assert PRIVATE_MESSAGE.encode() not in archived.path().read_bytes()


def test_codex_fork_and_main_show_spawned_children_and_compressed_rollouts_do_not(old_dir):
    key = ArchiveKey("codex", str(old_dir))
    child = str(uuid.UUID(int=14))
    zipped = str(uuid.UUID(int=15))
    write_rollout(old_dir, THREAD)
    write_rollout(old_dir, zipped, zst=True)
    for thread, facts in (
        (THREAD_B, {"forked_from_id": THREAD}),
        (child, {"source": {"subagent": {"thread_spawn": {"parent_thread_id": THREAD}}}}),
    ):
        lines = rollout_lines(thread)
        head = json.loads(lines[0])
        head["payload"].update(facts, timestamp=head["timestamp"], cwd=str(old_dir))
        lines[0] = json.dumps(head)
        write_rollout(old_dir, thread, lines=lines)
    snapshot = run(key)
    assert {row.file.session_id: row.file.subagents for row in snapshot.rows} == {
        THREAD: 1, THREAD_B: 0,
    }
    assert snapshot.compressed == {("codex", zipped)}


def test_complete_file_stays_closed_in_a_pull_project_but_failed_reads_retry(
        old_dir, tmp_path, monkeypatch):
    key = ArchiveKey("claude", str(old_dir))
    work_dir = tmp_path / "work"
    work_dir.mkdir()
    kept = transcript(old_dir, 1, cwd=work_dir, project=cloud.PULL_DIR_NAME)
    copied = transcript(old_dir, 2, cwd=cloud.pull_dir(), project=cloud.PULL_DIR_NAME)
    retry = transcript(old_dir, 3)
    head = catalog.read_head
    tail = catalog.read_tail
    reads = []

    def read_head(item, imports):
        reads.append(Path(item.source.path))
        return head(item, imports)

    def fail_one_tail(item, *, program):
        if Path(item.source.path) == retry:
            return None
        return tail(item, program=program)

    monkeypatch.setattr(catalog, "read_head", read_head)
    monkeypatch.setattr(catalog, "read_tail", fail_one_tail)
    snapshot = run(key)
    assert set(reads) == {kept, copied, retry}
    assert {row.file.session_id for row in snapshot.rows} == {kept.stem, retry.stem}
    assert snapshot.archives[0].unreadable_count == 1
    work_dir.rmdir()
    reads.clear()
    monkeypatch.setattr(catalog, "read_tail", tail)
    snapshot = run(key)
    assert reads == [retry]
    assert all(row.file.complete for row in snapshot.rows)
    assert not any(row.file.work_dir_exists for row in snapshot.rows if row.file.session_id == kept.stem)
    assert snapshot.archives[0].unreadable_count == 0
    moved = transcript(old_dir, 4, cwd=old_dir)
    transcript(old_dir, 3, title="A longer name")
    reads.clear()
    run(key)
    assert sorted(reads) == sorted((retry, moved))


@pytest.mark.parametrize(("reader", "attrs"), [
    (archivewalk._windows_offline, {"st_file_attributes": 0x00400000}),
    (archivewalk._windows_offline, {"st_file_attributes": stat.FILE_ATTRIBUTE_OFFLINE}),
    (archivewalk._mac_offline, {"st_flags": 0x40000000}),
])
def test_placeholders_stay_closed_even_in_a_pull_project(old_dir, monkeypatch, reader, attrs):
    key = ArchiveKey("claude", str(old_dir))
    copied = transcript(old_dir, 1, cwd=cloud.pull_dir(), project=cloud.PULL_DIR_NAME)
    assert not reader(SimpleNamespace(st_flags=0, st_file_attributes=0))
    monkeypatch.setattr(archivewalk, "_not_downloaded",
                        lambda st: reader(SimpleNamespace(**attrs)))

    def forbid_file_open(open_file):
        def checked(path, *args, **kwargs):
            assert path != str(copied) and path != copied
            return open_file(path, *args, **kwargs)
        return checked

    with monkeypatch.context() as patch:
        patch.setattr(builtins, "open", forbid_file_open(builtins.open))
        patch.setattr(io, "open", forbid_file_open(io.open))
        snapshot = run(key)
    record = snapshot.rows[0].file
    assert record.session_id == copied.stem
    assert record.not_downloaded and not record.complete
    assert record.name is None
    assert record.at == copied.stat().st_mtime_ns / 1_000_000_000

    monkeypatch.setattr(archivewalk, "_not_downloaded", lambda st: False)
    assert run(key).rows == ()


@pytest.mark.parametrize(("reader", "attrs"), [
    (archivewalk._windows_offline, {"st_file_attributes": 0x00400000}),
    (archivewalk._windows_offline, {"st_file_attributes": stat.FILE_ATTRIBUTE_OFFLINE}),
    (archivewalk._mac_offline, {"st_flags": 0x40000000}),
])
def test_evicted_transcript_keeps_its_record(old_dir, monkeypatch, reader, attrs):
    key = ArchiveKey("claude", str(old_dir))
    transcript(old_dir, 1)
    (before,) = run(key).rows
    assert before.file.complete and not before.file.not_downloaded

    def forbid_read(*args, **kwargs):
        pytest.fail("the unchanged transcript was read again")

    monkeypatch.setattr(catalog, "read_head", forbid_read)
    monkeypatch.setattr(catalog, "read_tail", forbid_read)
    monkeypatch.setattr(archivewalk, "_not_downloaded",
                        lambda st: reader(SimpleNamespace(**attrs)))
    (evicted,) = run(key).rows
    assert evicted.file == replace(before.file, not_downloaded=True)
    assert evicted.file.at == before.file.at

    monkeypatch.setattr(archivewalk, "_not_downloaded", lambda st: False)
    assert run(key).rows == (before,)


@pytest.mark.parametrize("when", ["first", "last", "empty"])
def test_a_failed_answer_or_an_emptied_mount_keeps_rows(old_dir, monkeypatch, when):
    key = ArchiveKey("claude", str(old_dir))
    transcript(old_dir, 1, project="gone")
    transcript(old_dir, 2, project="still-here")
    before = run(key)
    shutil.rmtree(old_dir / "gone")
    if when == "empty":
        shutil.rmtree(old_dir / "still-here")
    real_answers = archives.archive_answers
    fresh_calls = []

    def answer(paths, *, fresh):
        assert paths == (key.root,)
        fresh_calls.append(fresh)
        if (when == "first" and len(fresh_calls) == 1
                or when == "last" and len(fresh_calls) == 2):
            return {key.root: archives.ArchiveAnswer(key.root, ok=False, reason="offline")}
        return real_answers(paths, fresh=fresh)

    monkeypatch.setattr(archives, "archive_answers", answer)
    after = run(key)
    assert fresh_calls == ([True, True] if when == "last" else [True])
    assert after.rows == before.rows
    assert after.archives[0].finished_at == before.archives[0].finished_at
    assert after.archives[0].status(time.time())[0] == "offline"


def test_a_part_that_goes_away_after_listing_keeps_its_rows(old_dir, monkeypatch):
    key = ArchiveKey("claude", str(old_dir))
    vanished = transcript(old_dir, 1, project="lost-part")
    removed = transcript(old_dir, 2, project="removed")
    before = run(key)
    shutil.rmtree(removed.parent)
    (old_dir / "keep").touch()
    entries = _Walk.entries

    def lose_part(self, target_dir, *, listed=False):
        found = entries(self, target_dir, listed=listed)
        if target_dir == old_dir:
            shutil.rmtree(vanished.parent)
        return found

    with monkeypatch.context() as patch:
        patch.setattr(_Walk, "entries", lose_part)
        after = run(key)
    assert after.rows == tuple(row for row in before.rows if row.file.session_id == vanished.stem)
    assert after.archives[0].unreadable_count == 1
    # Read a healthy part so that the empty mount test doesn't protect the missing one.
    survivor = transcript(old_dir, 3)
    assert [row.file.session_id for row in run(key).rows] == [survivor.stem]


def test_a_stopped_walk_keeps_its_batch_and_takes_up_the_rest(old_dir, monkeypatch):
    key = ArchiveKey("claude", str(old_dir))
    first = transcript(old_dir, 1)
    second = transcript(old_dir, 2)
    head = catalog.read_head
    reads = []

    def read_head(item, imports):
        path = Path(item.source.path)
        reads.append(path)
        if path == second and len(reads) == 2:
            raise KeyboardInterrupt
        return head(item, imports)

    monkeypatch.setattr(archivewalk, "_BATCH_SIZE", 1)
    monkeypatch.setattr(catalog, "read_head", read_head)
    with pytest.raises(KeyboardInterrupt):
        run(key)
    snapshot = archived.read_snapshot((key,))
    assert [row.file.session_id for row in snapshot.rows] == [first.stem]
    assert snapshot.archives[0].finished_at is None
    assert len(run(key).rows) == 2
    assert reads == [first, second, second]


def wait_for_exit(pid, timeout_s=20):
    limit = time.monotonic() + timeout_s
    while time.monotonic() < limit:
        code = proc.status(pid)
        if code is not None:
            return code
        time.sleep(0.02)
    identity = proc.identity(pid)
    if identity is not None:
        proc.end_tree(identity, grace_s=1)
    proc.status(pid)
    pytest.fail("the walk did not end")


def test_hung_walk_keeps_its_lock_while_another_walk_finishes(old_dir, tmp_path, monkeypatch):
    key = ArchiveKey("claude", str(old_dir))
    transcript(old_dir, 1)
    before = run(key)
    transcript(old_dir, 3)
    other_dir = tmp_path / "other"
    other = ArchiveKey("claude", str(other_dir))
    other_file = transcript(other_dir, 2)
    ready = tmp_path / "reading"
    script = """
import sys
from pathlib import Path
from moxi_sessions import archivewalk, catalog
from moxi_sessions.archived import ArchiveKey

def blocked(*args, **kwargs):
    Path(sys.argv[4]).touch()
    sys.stdin.buffer.read(1)
    raise OSError("test stopped the folder read")

catalog.read_head = blocked
archivewalk._run(ArchiveKey(*sys.argv[1:3]), sys.argv[3])
"""
    archived.sync_archives((key, other))
    with closing(archived.connect()) as conn:
        conn.execute("UPDATE folders SET finished_at = ? WHERE root = ?", (time.time() + 60, key.root))
    spawn = proc.spawn
    blocked = None
    pids = []

    def start(argv, *, detached):
        nonlocal blocked
        assert detached
        if argv[-2] != key.root:
            pid = spawn(argv, detached=True)
            pids.append(pid)
            return pid
        assert blocked is None
        blocked = subprocess.Popen([sys.executable, "-P", "-c", script, *argv[-3:], str(ready)],
                                   stdin=subprocess.PIPE)
        return blocked.pid

    monkeypatch.setattr(proc, "spawn", start)
    try:
        assert len(archivewalk.start_due((key, other))) == 2
        limit = time.monotonic() + 20
        while not ready.exists() and blocked.poll() is None and time.monotonic() < limit:
            time.sleep(0.02)
        assert ready.exists()
        assert wait_for_exit(pids.pop()) == 0
        now = time.time()
        with closing(archived.connect()) as conn:
            conn.execute("UPDATE folders SET progress_at = ? WHERE root = ?",
                         (now - archived.HUNG_S, key.root))
        after = archived.read_snapshot((key, other))
        assert after.archives[0].status(now)[0] == "offline"
        assert after.archives[1].status(now) == ("ready", None)
        assert {row.file.session_id for row in after.rows} == {
            before.rows[0].file.session_id, other_file.stem,
        }
        assert archivewalk.start_due((key, other)) == ()
    finally:
        if blocked is not None:
            try:
                blocked.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                blocked.kill()
                blocked.communicate(timeout=5)
        for pid in pids:
            wait_for_exit(pid)


@pytest.mark.slow
@pytest.mark.timed
def test_first_walk_of_10000_sessions(old_dir, timed_reading):
    key = ArchiveKey("claude", str(old_dir))
    for number in range(10_000):
        transcript(old_dir, number, project=f"project-{number // 100}")
    start = time.perf_counter()
    snapshot = run(key)
    elapsed_s = time.perf_counter() - start
    print(f"\nFirst walk of 10,000 sessions: {elapsed_s:.3f} s")
    timed_reading(elapsed_s, 120, "s")
    assert len(snapshot.rows) == 10_000
    assert elapsed_s < 120 * timed_slack()
