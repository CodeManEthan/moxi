"""The page's upload runs (`moxi_sessions.uploadruns`) and their routes: one drop opens one
run and starts one child, the child reads the run's files as one upload, the record keeps
counts by position and no name, `--run` reads only its own run, and the stale-run sweep
removes only what no child reads."""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import textwrap
import time
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlencode

import pytest

from conftest import write_config
from test_page import LB, PORT, ROUTES, TOKEN, SERVER_ID

SID = "0190b000-0000-7000-8000-00000000c1a0"
HOUR = 3600


@pytest.fixture
def places(own_config, tmp_path):
    """Each harness's live root in the test's folder (none made), and a folder the
    files the page sends are written in first."""
    live = tmp_path / "live"
    write_config(own_config, textwrap.dedent(f"""\
        [claude]
        projects = "{(live / 'claude').as_posix()}"
        [codex]
        sessions = "{(live / 'codex').as_posix()}"
        [opencode]
        database = "{(live / 'opencode.db').as_posix()}"
        """))
    return SimpleNamespace(live=live, export=tmp_path / "export", config=own_config)


@pytest.fixture
def spawned(monkeypatch):
    """The run's child is never started: each argv given is kept, and this process's pid
    is answered."""
    from moxi_sessions import uploadruns

    argvs: list[list[str]] = []

    def spawn(argv, **kw):
        assert kw.get("detached") is True
        argvs.append(list(argv))
        return os.getpid()

    monkeypatch.setattr(uploadruns, "_spawn", spawn)
    return argvs


def _transcript(root: Path, *, subagent: str | None = None):
    from moxi_sessions.testing import ClaudeTranscript

    t = ClaudeTranscript(root, session_id=SID)
    t.user("question 0")
    t.assistant("answer 0")
    if subagent is not None:
        child = t.subagent(subagent)
        child.user("look into it")
        child.assistant("found it")
    t.write()
    return t


def _received(tmp_path: Path, src: Path) -> Path:
    """`src` copied where the upload route would leave a body: a new file in `incoming`."""
    from moxi_sessions.uploadruns import incoming_dir

    incoming_dir().mkdir(parents=True, exist_ok=True)
    body = incoming_dir() / f"body-{time.monotonic_ns()}"
    shutil.copyfile(src, body)
    return body


def _drop(tmp_path: Path, export_dir: Path) -> tuple[str, list[str]]:
    """Every file under `export_dir` sent as one run, each named by its path from
    `export_dir`'s parent, as a dropped directory's files are; the run started. Returns its
    id and the names in the order sent."""
    from moxi_sessions import uploadruns

    run = uploadruns.open_run()
    names = []
    for n, path in enumerate(sorted(p for p in export_dir.rglob("*") if p.is_file()), 1):
        name = path.relative_to(export_dir.parent).as_posix()
        uploadruns.add_file(run, n, name, _received(tmp_path, path))
        names.append(name)
    uploadruns.start_run(run)
    return run, names


def _entry(run: str) -> dict:
    from moxi_sessions.uploads import read_record

    return next(e for e in read_record()["uploads"] if e.get("run") == run)


# --- one drop, one run --------------------------------------------------------------------

def test_one_drop_opens_one_run_and_starts_one_child(places, spawned, tmp_path):
    from moxi_sessions import uploadruns

    _transcript(places.export, subagent="abc123")
    run, _names = _drop(tmp_path, places.export)
    assert uploadruns.is_run(run)
    assert len(spawned) == 1
    assert spawned[0][-4:] == ["sessions", "upload", "--run", run]
    entry = _entry(run)
    assert entry["state"] == "queued"
    assert entry["proc"]["pid"] == os.getpid()
    assert [r["run"] for r in uploadruns.runs()] == [run]


def test_a_transcript_and_its_subagent_files_dropped_together_are_one_session(
        places, spawned, tmp_path):
    from moxi_sessions import uploadruns
    from moxi_sessions.uploads import uploads

    _transcript(places.export, subagent="abc123")
    run, names = _drop(tmp_path, places.export)
    assert len(names) == 3  # the transcript, its subagent's and the subagent's meta
    result = uploadruns.run_child(run)
    assert [s.outcome for s in result.sessions] == ["added"]
    assert [(s.harness, s.id) for s in uploads()] == [("claude", SID)]
    entry = _entry(run)
    assert entry["state"] == "done"
    assert entry["counts"]["added"] == 1
    assert [f["n"] for f in entry["files"]] == [1, 2, 3]
    assert all(f["members"] == 1 and f["formats"] == ["claude-code"] for f in entry["files"])
    assert not (uploadruns.incoming_dir() / run).exists()


def test_a_codex_rollout_dropped_alone_is_recognised(places, spawned, tmp_path):
    from moxi_sessions import uploadruns
    from moxi_sessions.testing import CodexRollout

    rollout = CodexRollout(tmp_path / "codex")
    rollout.turn()
    rollout.write()
    path = rollout.path
    run = uploadruns.open_run()
    uploadruns.add_file(run, 1, path.name, _received(tmp_path, path))
    uploadruns.start_run(run)
    result = uploadruns.run_child(run)
    assert [(s.harness, s.outcome) for s in result.sessions] == [("codex", "added")]
    assert _entry(run)["files"][0]["formats"] == ["codex"]


def test_the_record_keeps_counts_by_position_and_no_name(places, spawned, tmp_path):
    from moxi_sessions import uploadruns
    _transcript(places.export, subagent="abc123")
    (places.export / "notes.txt").write_text("not a session")
    run, names = _drop(tmp_path, places.export)
    uploadruns.run_child(run)
    # The stored session's own files are named under the store; the run's entry names
    # nothing the page sent.
    text = json.dumps(_entry(run))
    for name in names:
        assert name not in text
        assert Path(name).name not in text
    assert "notes" not in text and "abc123" not in text and "question" not in text
    files = _entry(run)["files"]
    assert [f["n"] for f in files] == [1, 2, 3, 4]
    # Sent in path order: the subagent's transcript and meta, the transcript, the notes.
    assert [f["members"] for f in files] == [1, 1, 1, 1]
    assert files[0]["formats"] == files[2]["formats"] == ["claude-code"]
    assert files[3]["formats"] == [] and files[3]["skipped"] + files[3]["refused"] == 1


def test_a_run_is_read_only_once_and_only_when_queued(places, spawned, tmp_path):
    from moxi_sessions import uploadruns

    run = uploadruns.open_run()
    with pytest.raises(uploadruns.RunError):
        uploadruns.run_child(run)
    assert (uploadruns.incoming_dir() / run).is_dir()
    uploadruns.start_run(run)
    with pytest.raises(uploadruns.RunError):
        uploadruns.start_run(run)


def test_a_file_is_refused_a_bad_name_a_taken_position_or_a_started_run(
        places, spawned, tmp_path):
    from moxi_sessions import uploadruns

    src = tmp_path / "f.jsonl"
    src.write_text("{}\n")
    run = uploadruns.open_run()
    body = _received(tmp_path, src)
    for n, name in ((0, "a.jsonl"), (1, "../a.jsonl"), (1, "/abs.jsonl")):
        with pytest.raises(uploadruns.RunError) as caught:
            uploadruns.add_file(run, n, name, body)
        assert name not in str(caught.value)
    assert body.exists()
    uploadruns.add_file(run, 1, "a.jsonl", body)
    with pytest.raises(uploadruns.RunError):
        uploadruns.add_file(run, 1, "b.jsonl", _received(tmp_path, src))
    uploadruns.start_run(run)
    with pytest.raises(uploadruns.RunError):
        uploadruns.add_file(run, 2, "c.jsonl", _received(tmp_path, src))


def test_run_refuses_an_id_that_isnt_one_and_reads_only_its_own_run_dir(
        places, spawned, tmp_path, capsys):
    from moxi_sessions import uploadruns
    from moxi_sessions.cli import main
    from moxi_sessions.uploads import uploads

    for bad in ("../x", "A" * 32, "0" * 31, str(tmp_path)):
        with pytest.raises(uploadruns.RunError):
            uploadruns.run_child(bad)
        assert main(["upload", "--run", bad]) == 2
    assert main(["upload", "--run", "0" * 32, str(tmp_path)]) == 2
    capsys.readouterr()

    _transcript(places.export)
    other, _ = _drop(tmp_path, places.export)
    stray = uploadruns.incoming_dir() / "loose.jsonl"
    shutil.copyfile(next(places.export.rglob("*.jsonl")), stray)
    empty = uploadruns.open_run()
    uploadruns.start_run(empty)
    uploadruns.run_child(empty)
    assert not uploads()
    assert (uploadruns.incoming_dir() / other / "1").is_file()
    assert stray.is_file()


def test_a_child_that_fails_records_the_run_failed_and_removes_its_run_dir(
        places, spawned, tmp_path, monkeypatch):
    from moxi_sessions import uploadruns, uploads

    _transcript(places.export)
    run, _ = _drop(tmp_path, places.export)

    def boom(*a, **kw):
        raise RuntimeError("no")

    monkeypatch.setattr(uploads, "_upload", boom)
    with pytest.raises(RuntimeError):
        uploadruns.run_child(run)
    assert _entry(run)["state"] == "failed"
    assert _entry(run)["why"] == uploadruns.WHY_CHILD_FAILED
    assert not (uploadruns.incoming_dir() / run).exists()


def test_a_child_that_cant_start_fails_the_run(places, monkeypatch, tmp_path):
    from moxi_sessions import uploadruns

    def spawn(argv, **kw):
        raise OSError("no")

    monkeypatch.setattr(uploadruns, "_spawn", spawn)
    run = uploadruns.open_run()
    with pytest.raises(uploadruns.RunError):
        uploadruns.start_run(run)
    assert _entry(run)["state"] == "failed"
    assert not (uploadruns.incoming_dir() / run).exists()


# --- the sweep ----------------------------------------------------------------------------

def _set(run: str, **fields) -> None:
    from moxi_sessions import uploadruns

    uploadruns._change(run, lambda entry: entry.update(fields))


def _dead_proc() -> dict:
    """A process that has ended: a pid with a start time no process has."""
    return {"pid": os.getpid(), "started": 1.0}


def _live_proc() -> dict:
    from moxi import proc

    own = proc.identity(os.getpid())
    return {"pid": own.pid, "started": own.started}


def test_the_sweep_leaves_a_run_whose_child_is_alive_however_old(places, spawned):
    from moxi_sessions import uploadruns

    run = uploadruns.open_run()
    _set(run, state="running", opened=1.0, queued=1.0, started=1.0, proc=_live_proc())
    assert uploadruns.sweep() == []
    assert uploadruns.stale_runs() == []
    assert (uploadruns.incoming_dir() / run).is_dir()
    assert _entry(run)["state"] == "running"


def test_the_sweep_leaves_a_queued_run_with_no_child_under_an_hour(places, spawned):
    from moxi_sessions import uploadruns

    run = uploadruns.open_run()
    _set(run, state="queued", queued=time.time() - HOUR + 60)
    assert uploadruns.sweep() == []
    assert (uploadruns.incoming_dir() / run).is_dir()


@pytest.mark.parametrize("fields", [
    {"state": "open", "opened": 1.0},
    {"state": "queued", "queued": 1.0},
    {"state": "queued", "queued": time.time(), "proc": _dead_proc()},
    {"state": "running", "started": time.time(), "proc": _dead_proc()},
], ids=["old-open", "old-queued-no-child", "queued-dead-child", "running-dead-child"])
def test_the_sweep_removes_a_stale_run_and_the_doctor_warns_until_it_does(
        places, spawned, fields):
    from moxi_sessions import uploadruns
    from moxi_sessions.doctor import uploads_row

    run = uploadruns.open_run()
    _set(run, **fields)
    assert uploadruns.stale_runs() == [run]
    row = uploads_row()
    assert row.state == "warn" and run in row.detail
    assert (row.problem, row.fix_words, row.fix_command) == (
        "An upload begun on the Sessions page never finished and left its files behind",
        "Upload from the Sessions page again, which removes what the unfinished upload "
        "left", None)
    assert uploadruns.sweep() == [run]
    assert not (uploadruns.incoming_dir() / run).exists()
    assert _entry(run)["state"] == "failed"
    assert uploadruns.stale_runs() == []
    assert uploads_row().state != "warn"


def test_the_sweep_removes_stray_files_and_dirs_older_than_an_hour(places, spawned):
    from moxi_sessions import uploadruns

    top = uploadruns.incoming_dir()
    top.mkdir(parents=True, exist_ok=True)
    old_file, new_file = top / "old-body", top / "new-body"
    old_dir, new_dir = top / ("a" * 32), top / ("b" * 32)
    for path in (old_file, new_file):
        path.write_bytes(b"x")
    for path in (old_dir, new_dir):
        path.mkdir()
    past = time.time() - HOUR - 60
    for path in (old_file, old_dir):
        os.utime(path, (past, past))
    uploadruns.sweep()
    assert not old_file.exists() and not old_dir.exists()
    assert new_file.exists() and new_dir.exists()


# --- the record ---------------------------------------------------------------------------

def test_trimming_the_record_keeps_every_unfinished_run():
    from moxi_sessions.uploads import KEPT_UPLOADS, trimmed

    entries = [{"run": "r1", "state": "running"}, {"run": "r2", "state": "open"},
               *({"at": n, "state": "done"} for n in range(KEPT_UPLOADS + 5)),
               {"run": "r3", "state": "queued"}]
    kept = trimmed(entries)
    assert [e["run"] for e in kept if "run" in e] == ["r1", "r2", "r3"]
    assert [e["at"] for e in kept if "at" in e] == list(range(5, KEPT_UPLOADS + 5))


def test_the_doctor_shows_the_last_finished_upload_not_an_open_run(places, spawned,
                                                                     tmp_path):
    from moxi_sessions import uploadruns
    from moxi_sessions.doctor import uploads_row

    _transcript(places.export)
    run, _ = _drop(tmp_path, places.export)
    uploadruns.run_child(run)
    uploadruns.open_run()
    row = uploads_row()
    assert row.state == "ok"
    assert "added 1" in row.detail


# --- the routes ---------------------------------------------------------------------------

UPLOAD_ROUTES = ("/api/uploads/formats", "/api/uploads/open", "/api/uploads/file",
                 "/api/uploads/start", "/api/uploads/runs")


def test_the_upload_routes_are_declared_and_none_is_the_gateways():
    found = {r["path"]: r for r in LB.export(ROUTES)["routes"]}
    kinds = {path: found[path]["kind"] for path in UPLOAD_ROUTES}
    assert kinds == {"/api/uploads/formats": "read", "/api/uploads/open": "act",
                     "/api/uploads/file": "upload", "/api/uploads/start": "act",
                     "/api/uploads/runs": "read"}
    for path in UPLOAD_ROUTES:
        assert not (found[path]["gateway"] or found[path]["stream"]
                    or found[path]["confirmed"]), path
    assert set(found["/api/uploads/file"]["query"]) == {"run", "n", "name"}
    assert set(found["/api/uploads/start"]["body"]) == {"run"}


def _served():
    inner = LB.app(ROUTES, module="sessions", server_id=SERVER_ID, strict=True)
    profile = LB.upstream(LB.build_table(ROUTES)[0], token=TOKEN, port=PORT)
    return LB.guard(inner, lambda: profile)


async def _send(app, method: str, path: str, query: dict | None = None, body: bytes = b"",
                content_type: bytes = b"application/json") -> tuple[int, dict | None]:
    headers = [(b"host", b"127.0.0.1:%d" % PORT), (b"x-moxi-token", TOKEN.encode())]
    if method == "POST":
        headers += [(b"content-type", content_type),
                    (b"content-length", str(len(body)).encode())]
    scope = {
        "type": "http", "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1", "server": ("127.0.0.1", PORT),
        "client": ("127.0.0.1", 50000), "scheme": "http", "method": method,
        "root_path": "", "path": path, "raw_path": path.encode("ascii"),
        "query_string": urlencode(query or {}).encode(), "headers": headers, "state": {},
    }
    sent = {"status": 0, "body": b""}
    asked = [False]

    async def receive():
        if not asked[0]:
            asked[0] = True
            return {"type": "http.request", "body": body, "more_body": False}
        await asyncio.sleep(3600)

    async def send(message):
        if message["type"] == "http.response.start":
            sent["status"] = message["status"]
        elif message["type"] == "http.response.body":
            sent["body"] += message.get("body", b"")

    await app(scope, receive, send)
    return sent["status"], json.loads(sent["body"]) if sent["body"] else None


def _call(method: str, path: str, query: dict | None = None, body: bytes = b"",
          content_type: bytes = b"application/json") -> tuple[int, dict | None]:
    return asyncio.run(_send(_served(), method, path, query, body, content_type))


def test_one_drop_through_the_routes_is_one_run_read_as_one_set(places, spawned, tmp_path):
    from moxi_sessions import uploadruns

    status, formats = _call("GET", "/api/uploads/formats")
    assert status == 200, formats
    assert "claude-code" in {f["name"] for f in formats["formats"]}
    assert formats["max_file_bytes"] > 0
    status, opened = _call("POST", "/api/uploads/open", body=b"{}")
    assert status == 200, opened
    run = opened["run"]
    _transcript(places.export, subagent="abc123")
    sent = sorted(p for p in places.export.rglob("*") if p.is_file())
    for n, path in enumerate(sent, 1):
        status, answer = _call("POST", "/api/uploads/file",
                               {"run": run, "n": n,
                                "name": path.relative_to(places.export).as_posix()},
                               path.read_bytes(), b"application/octet-stream")
        assert status == 200, answer
        assert answer["size_bytes"] == path.stat().st_size
    status, answer = _call("POST", "/api/uploads/file",
                           {"run": run, "n": 9, "name": "../x.jsonl"}, b"{}",
                           b"application/octet-stream")
    assert status == 422 and "../x" not in answer["refused"]
    status, started = _call("POST", "/api/uploads/start", body=json.dumps({"run": run}).encode())
    assert status == 200, started
    assert started == {**started, "run": run, "state": "queued"}
    assert len(spawned) == 1
    uploadruns.run_child(run)
    status, listed = _call("GET", "/api/uploads/runs")
    assert status == 200, listed
    [shown] = [r for r in listed["runs"] if r["run"] == run]
    assert shown["state"] == "done" and shown["counts"]["added"] == 1
    assert [f["n"] for f in shown["files"]] == [1, 2, 3]
    assert [p for p in uploadruns.incoming_dir().iterdir()] == []


def test_a_start_for_a_run_that_isnt_open_is_refused(places, spawned):
    status, answer = _call("POST", "/api/uploads/start",
                           body=json.dumps({"run": "0" * 32}).encode())
    assert status == 422, answer
