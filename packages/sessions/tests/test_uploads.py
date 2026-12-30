"""The upload store: its layout per harness, the checks before a write, one session one
copy (added, updated, unchanged, kept, here, refused), the record, removal, the lock, and
the store as a root every read reaches."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import textwrap
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest
from conftest import write_config

SID = "11111111-2222-4333-8444-555555555555"
SID2 = "22222222-3333-4444-8555-666666666666"
THREAD = "0190c000-0000-7000-8000-0000000c0de1"


@pytest.fixture
def places(own_config, tmp_path):
    """Each harness's live root in the test's folder (none of them made), and the
    folder exports are written to."""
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


def _transcript(root: Path, session_id: str = SID, *, start: float | None = None,
                turns: int = 1, subagent: str | None = None, workflow: str | None = None):
    from moxi_sessions.testing import ClaudeTranscript

    kw = {} if start is None else {"start": start}
    t = ClaudeTranscript(root, session_id=session_id, **kw)
    for n in range(turns):
        t.user(f"question {n}")
        t.assistant(f"answer {n}")
    if subagent is not None:
        child = t.subagent(subagent, workflow=workflow)
        child.user("look into it")
        child.assistant("found it")
    t.write()
    return t


def _upload(*paths, **kw):
    from moxi_sessions.uploads import upload_files

    return upload_files([str(p) for p in paths], **kw)


def _store() -> Path:
    from moxi_sessions.source import uploads_dir

    return uploads_dir()


def _outcomes(result) -> list[str]:
    return [s.outcome for s in result.sessions]


# --- the layout ------------------------------------------------------------------------------

def test_a_claude_session_is_stored_as_a_projects_root_with_its_subagents(places):
    t = _transcript(places.export, subagent="abc123")
    result = _upload(places.export)
    assert _outcomes(result) == ["added"]
    assert result.ok
    store = _store()
    assert (store / "claude" / "sessions" / f"{SID}.jsonl").read_bytes() == t.path.read_bytes()
    sub = store / "claude" / "sessions" / SID / "subagents" / "agent-abc123.jsonl"
    assert sub.is_file()
    assert not list(store.rglob("*.meta.json"))      # sidecars are skipped, never stored
    assert not list((store / ".staging").iterdir())


def test_a_workflow_agent_is_stored_under_its_workflow(places):
    _transcript(places.export, subagent="wfa1", workflow="wf_run1")
    result = _upload(places.export)
    assert result.ok
    assert (_store() / "claude" / "sessions" / SID / "subagents" / "workflows" / "wf_run1"
            / "agent-wfa1.jsonl").is_file()


def test_a_codex_rollout_is_stored_under_the_name_its_session_meta_gives(places):
    from moxi_sessions.testing import CodexRollout

    r = CodexRollout(places.export)
    r.turn()
    r.write()
    result = _upload(r.path)
    assert _outcomes(result) == ["added"]
    stored = list((_store() / "codex").rglob("rollout-*.jsonl"))
    assert [p.relative_to(_store() / "codex").as_posix() for p in stored] == [
        f"2026/10/30/rollout-2026-10-30T10-00-00-{THREAD}.jsonl"]


def test_a_rollout_named_in_local_time_is_still_recognised(places):
    from moxi_sessions.testing import CodexRollout

    r = CodexRollout(places.export)
    r.turn()
    r.write()
    local = r.path.with_name(f"rollout-2026-10-30T04-00-00-{THREAD}.jsonl")   # UTC-6
    r.path.rename(local)
    result = _upload(local)
    assert _outcomes(result) == ["added"]
    assert list((_store() / "codex").rglob(f"rollout-2026-10-30T10-00-00-{THREAD}.jsonl"))


def _opencode_export(tmp: Path, *, title: str = "fix it", extra: bool = False) -> tuple[Path, dict]:
    """One session written by the builder, and the `opencode export` JSON of it."""
    import sqlite3

    from moxi_sessions.testing.opencode import OpenCodeDb

    db = OpenCodeDb(tmp / "oc-src")
    s = db.session(title=title)
    s.user("run the tests")
    a = s.assistant()
    a.step_start()
    a.text("all green")
    a.step_finish(input_tokens=10, output=5)
    a.complete()
    if extra:
        s.user("and again")
    path = db.write()
    conn = sqlite3.connect(path)
    sess = dict(zip([c[0] for c in conn.execute("SELECT * FROM session").description],
                    conn.execute("SELECT * FROM session").fetchone()))
    info = {"id": sess["id"], "title": sess["title"], "directory": sess["directory"],
            "version": sess["version"], "agent": sess["agent"],
            "model": json.loads(sess["model"]), "cost": sess["cost"],
            "tokens": {"input": sess["tokens_input"], "output": sess["tokens_output"],
                       "reasoning": sess["tokens_reasoning"],
                       "cache": {"read": sess["tokens_cache_read"],
                                 "write": sess["tokens_cache_write"]}},
            "time": {"created": sess["time_created"], "updated": sess["time_updated"]}}
    messages = []
    for mid, created, data in conn.execute(
            "SELECT id, time_created, data FROM message ORDER BY time_created, id"):
        minfo = {"id": mid, "sessionID": sess["id"], **json.loads(data)}
        parts = [{"id": pid, "messageID": mid, "sessionID": sess["id"], **json.loads(pdata)}
                 for pid, pdata in conn.execute(
                     "SELECT id, data FROM part WHERE message_id = ? ORDER BY id", (mid,))]
        messages.append({"info": minfo, "parts": parts})
    conn.close()
    export = {"info": info, "messages": messages}
    out = tmp / f"export-{sess['id']}.json"
    out.write_text(json.dumps(export), encoding="utf-8")
    return path, export


def test_an_opencode_export_reads_from_the_store_as_from_opencodes_own_database(places,
                                                                                tmp_path):
    from moxi_sessions.read import records
    from moxi_sessions.shape import to_json
    from moxi_sessions.source import Source, upload_root

    db_path, export = _opencode_export(tmp_path)
    sid = export["info"]["id"]
    result = _upload(tmp_path / f"export-{sid}.json")
    assert _outcomes(result) == ["added"], result.as_dict()

    def plain(path):
        out = []
        with records(Source("opencode", str(path), sid)) as got:
            for rec in got:
                data = to_json(rec)
                data.pop("at", None)
                out.append(data)
        return out

    ours, theirs = plain(upload_root("opencode")), plain(db_path)
    assert len(ours) == len(theirs)
    # A step's request takes its times from its parts' rows, and an export carries no
    # part times: each part takes its message's, so those two times are all that differ.
    diffs = {(a["kind"], k) for a, b in zip(ours, theirs)
             for k in set(a) | set(b) if a.get(k) != b.get(k)}
    assert diffs <= {("request", "time"), ("request", "start_time")}


def test_opencode_rows_the_export_doesnt_bring_stay(places, tmp_path):
    import sqlite3

    from moxi_sessions.source import upload_root

    _db, export = _opencode_export(tmp_path)
    sid = export["info"]["id"]
    path = tmp_path / f"export-{sid}.json"
    assert _upload(path).ok
    first = export["messages"][0]["info"]["id"]
    newer = dict(export, info=dict(export["info"], time=dict(export["info"]["time"],
                                                             updated=export["info"]["time"]
                                                             ["updated"] + 1000)),
                 messages=export["messages"][1:])
    path.write_text(json.dumps(newer), encoding="utf-8")
    assert _outcomes(_upload(path)) == ["updated"]
    conn = sqlite3.connect(upload_root("opencode"))
    assert conn.execute("SELECT count(*) FROM message WHERE id = ?", (first,)).fetchone()[0] == 1
    columns = {row[1] for row in conn.execute("PRAGMA table_info(session)")}
    conn.close()
    from moxi_sessions.opencode import COLUMNS
    assert columns == set(COLUMNS["session"])


# --- one session, one copy -------------------------------------------------------------------

def test_a_newer_copy_updates_and_keeps_the_stored_files_it_doesnt_bring(places):
    _transcript(places.export, subagent="abc123")
    assert _outcomes(_upload(places.export)) == ["added"]
    newer = places.export / "newer"
    _transcript(newer, turns=3)                       # later lines, no subagent
    result = _upload(newer)
    assert _outcomes(result) == ["updated"]
    stored = _store() / "claude" / "sessions"
    assert (stored / SID / "subagents" / "agent-abc123.jsonl").is_file()
    assert (stored / f"{SID}.jsonl").read_text().count("answer 2") == 1


def test_the_same_copy_again_is_unchanged(places):
    _transcript(places.export)
    _upload(places.export)
    assert _outcomes(_upload(places.export)) == ["unchanged"]


def test_an_older_copy_or_the_same_time_with_other_bytes_is_kept(places):
    _transcript(places.export, turns=3)
    _upload(places.export)
    older = places.export / "older"
    _transcript(older, turns=1)
    result = _upload(older)
    assert [(s.outcome, s.why) for s in result.sessions] == [
        ("kept", "the stored copy is as new or newer")]
    assert result.ok                                  # kept is no refusal
    same_time = places.export / "same"
    t = _transcript(same_time, turns=3)
    t.path.write_text(t.path.read_text().replace("question 0", "question zero"))
    assert _outcomes(_upload(same_time)) == ["kept"]


def test_an_older_codex_rollout_of_a_thread_stays_beside_a_newer_one(places):
    from moxi_sessions.testing import CodexRollout

    a = CodexRollout(places.export / "a", start=1793354400.0)
    a.turn()
    a.write()
    _upload(a.path)
    b = CodexRollout(places.export / "b", start=1793358000.0)
    b.turn()
    b.write()
    assert _outcomes(_upload(b.path)) == ["updated"]
    assert len(list((_store() / "codex").rglob("rollout-*.jsonl"))) == 2


def test_a_session_the_live_root_holds_is_here_and_not_stored(places):
    _transcript(places.live / "claude", turns=1)
    _transcript(places.export, turns=3)
    result = _upload(places.export)
    assert [s.outcome for s in result.sessions] == ["here"]
    assert str(places.live / "claude") in result.sessions[0].why
    assert not (_store() / "claude" / "sessions" / f"{SID}.jsonl").exists()


def test_a_session_a_cowork_root_holds_is_here(places, tmp_path):
    from moxi_sessions.testing import ClaudeTranscript

    desktop = tmp_path / "desktop"
    session_dir = desktop / "local-agent-mode-sessions" / "org" / "user" / "local_abc"
    t = ClaudeTranscript(session_dir / ".claude" / "projects", session_id=SID)
    t.user("hi")
    t.assistant("hello")
    t.write()
    with open(places.config / "sessions" / "config.toml", "a", encoding="utf-8") as fh:
        fh.write(f'[cowork]\nenabled = true\ndesktop_dirs = ["{desktop.as_posix()}"]\n')
    _transcript(places.export, turns=2)
    result = _upload(places.export)
    assert [s.outcome for s in result.sessions] == ["here"]


def _archive(places, archive: Path) -> None:
    config = places.config / "sessions" / "config.toml"
    config.write_text(config.read_text().replace(
        "[claude]\n", f'[claude]\narchives = ["{archive.as_posix()}"]\n'), encoding="utf-8")


def test_an_archive_dir_older_copy_is_shadowed_and_a_newer_one_is_here(places, tmp_path):
    archive = tmp_path / "archive"
    _archive(places, archive)
    _transcript(archive, turns=1)
    _transcript(places.export, turns=3)
    assert _outcomes(_upload(places.export)) == ["added"]       # the archive copy is older
    sid2_archive = _transcript(archive, SID2, turns=4)
    _transcript(places.export / "two", SID2, turns=1)
    result = _upload(places.export / "two")
    assert [s.outcome for s in result.sessions] == ["here"]
    assert str(archive) in result.sessions[0].why
    assert sid2_archive.path.is_file()


def test_an_archive_dir_that_doesnt_answer_is_named_and_the_session_stored(places,
                                                                             tmp_path):
    from moxi_sessions.archives import ArchiveAnswer
    from moxi_sessions.testing import archive_tests

    archive = tmp_path / "archive"
    archive.mkdir()
    _archive(places, archive)
    _transcript(places.export)

    def asleep(archive_dir, *, fresh=False):
        return ArchiveAnswer(archive_dir=archive_dir, ok=False,
                             reason="no answer within 0.1 s")

    with archive_tests(stand_in=asleep):
        result = _upload(places.export)
    assert _outcomes(result) == ["added"]
    assert result.notes == [f"not compared with {archive}, which didn't answer"]


def test_a_codex_thread_is_keyed_by_its_thread_id_across_its_rollouts(places):
    from moxi_sessions.testing import CodexRollout

    live = CodexRollout(places.live / "codex", start=1793354400.0)
    live.turn()
    live.write()
    other = CodexRollout(places.export, start=1793358000.0)    # another rollout file
    other.turn()
    other.write()
    assert [s.outcome for s in _upload(other.path).sessions] == ["here"]


# --- the checks before a write ---------------------------------------------------------------

def test_a_name_that_disagrees_with_its_lines_is_refused_and_nothing_written(places):
    t = _transcript(places.export)
    wrong = t.path.with_name(f"{SID2}.jsonl")
    t.path.rename(wrong)
    result = _upload(wrong)
    assert not result.ok
    assert result.members[0].refused == "its name names another session than its lines do"
    assert not (_store() / "claude").exists()


def test_a_session_id_that_could_name_a_path_is_refused(places):
    from moxi_sessions.testing import ClaudeTranscript

    t = ClaudeTranscript(places.export, session_id="../../escape")
    t.user("hi")
    t.assistant("ok")
    t.write()
    bad = places.export / "x.jsonl"
    places.export.mkdir(parents=True, exist_ok=True)
    bad.write_bytes(t.path.read_bytes())
    result = _upload(bad)
    assert [(s.outcome, s.why) for s in result.sessions] == [
        ("refused", "its id isn't one its harness's reader takes")]
    assert not list(_store().rglob("*.jsonl"))


def test_a_format_handing_back_a_file_its_reader_cant_read_is_refused(places, monkeypatch):
    from moxi_sessions import uploads
    from moxi_sessions.formats import FileSession, installed

    class Broken:
        name = "broken"
        doc = "hands back lines that name another session"

        def claims(self, member):
            return member.base_name == "x.data"

        def read(self, member):
            yield FileSession("claude", SID, (("main", b'{"type":"user","sessionId":"'
                                               + SID2.encode() + b'","uuid":"u"}\n'),))

    ep = SimpleNamespace(name="broken", load=lambda: Broken())
    monkeypatch.setattr(uploads, "installed", lambda: installed(entries=[ep]))
    (places.export).mkdir(parents=True)
    (places.export / "x.data").write_text("anything")
    result = _upload(places.export / "x.data")
    assert [(s.outcome, s.why) for s in result.sessions] == [
        ("refused", "its lines name another session than it is stored as")]
    assert not list(_store().rglob("*.jsonl"))


def test_an_app_or_id_with_a_path_character_never_reaches_a_path():
    from moxi_sessions.uploads import _target

    for role in ("main", "subagent ../x", "workflow ../x a", "workflow wf_a/b a"):
        with pytest.raises(ValueError):
            _target("claude", "../x", role)
    with pytest.raises(ValueError):
        _target("claude", SID, "subagent a/b")
    with pytest.raises(ValueError):
        _target("codex", THREAD, f"rollout-2026-10-30T10-00-00-{SID}.jsonl")



# --- a failure fails one session ------------------------------------------------------------

def _zip_of(path: Path, src: Path) -> Path:
    """Every file under `src` in a stored (not deflated) zip, so its bytes can be damaged."""
    with zipfile.ZipFile(path, "w", zipfile.ZIP_STORED) as zf:
        for item in sorted(src.rglob("*")):
            if item.is_file():
                zf.write(item, item.relative_to(src).as_posix())
    return path


def _damage(path: Path, mark: bytes) -> None:
    data = bytearray(path.read_bytes())
    at = data.rindex(mark)
    data[at] = ord(mark[:1].upper())
    path.write_bytes(bytes(data))


@pytest.mark.parametrize("turns", [2, 400], ids=["within-its-head", "past-its-head"])
def test_a_damaged_zip_member_fails_alone_and_the_others_are_stored(places, tmp_path,
                                                                     monkeypatch, turns):
    from moxi_sessions import uploads
    from moxi_sessions.formats import HEAD_BYTES

    heard = []
    monkeypatch.setattr(uploads, "_tell_stored", lambda result: heard.append(result.written()))
    bad = _transcript(places.export, SID, turns=turns)
    assert (bad.path.stat().st_size > 2 * HEAD_BYTES) == (turns > 2)
    _transcript(places.export, SID2)
    bundle = _zip_of(tmp_path / "bundle.zip", places.export)
    _damage(bundle, f"answer {turns - 1}".encode())
    result = _upload(bundle)
    assert not result.ok
    assert [(s.id, s.outcome) for s in result.sessions if s.outcome != "refused"] == [
        (SID2, "added")]
    whys = [m.refused for m in result.members if m.refused] + [
        s.why for s in result.sessions if s.outcome == "refused"]
    assert whys and all(why.endswith("its bytes are damaged") for why in whys)
    assert not (_store() / "claude" / "sessions" / f"{SID}.jsonl").exists()
    assert not list((_store() / ".staging").iterdir())
    assert [s.id for s in uploads.uploads()] == [SID2]
    assert heard == [{"claude": [SID2]}]


def test_a_file_that_cant_be_put_in_place_fails_its_session_alone(places, monkeypatch):
    from moxi import files
    from moxi_sessions import uploads

    heard = []
    monkeypatch.setattr(uploads, "_tell_stored", lambda result: heard.append(result.written()))
    real = files.replace

    def held_open(src, dst, *args, **kw):
        if SID in str(dst):
            raise PermissionError(13, "Permission denied", str(dst))
        return real(src, dst, *args, **kw)

    _transcript(places.export, SID)
    _transcript(places.export, SID2)
    monkeypatch.setattr(files, "replace", held_open)
    result = _upload(places.export)
    assert {(s.id, s.outcome, s.why) for s in result.sessions} == {
        (SID, "refused", "couldn't be copied in or put in place: Permission denied"),
        (SID2, "added", None)}
    assert not list((_store() / ".staging").iterdir())
    record = uploads.read_record()
    assert [s["id"] for s in record["sessions"]] == [SID2]
    assert record["uploads"][-1]["counts"]["refused"] == 1
    assert heard == [{"claude": [SID2]}]


# --- the record ------------------------------------------------------------------------------

def test_the_record_keeps_counts_and_no_names(places):
    from moxi_sessions.uploads import record_path, uploads

    _transcript(places.export, subagent="abc123")
    _upload(places.export)
    text = record_path().read_text()
    record = json.loads(text)
    assert [s["id"] for s in record["sessions"]] == [SID]
    assert record["uploads"][-1]["counts"]["added"] == 1
    assert "export" not in text and "-work-project" not in text
    assert "question" not in text
    held = uploads()
    assert [(s.harness, s.format) for s in held] == [("claude", "claude-code")]
    assert held[0].own_time is not None


def test_a_lost_record_is_written_again_from_the_store(places):
    from moxi_sessions.uploads import disagreements, record_path

    _transcript(places.export)
    _upload(places.export)
    record_path().unlink()
    assert disagreements() == [f"the store holds claude {SID}, which the record doesn't name"]
    _transcript(places.export / "two", SID2)
    _upload(places.export / "two")
    assert disagreements() == []
    assert {s["id"] for s in json.loads(record_path().read_text())["sessions"]} == {SID, SID2}


def test_the_record_keeps_the_last_twenty_uploads(places):
    from moxi_sessions.uploads import KEPT_UPLOADS, read_record

    _transcript(places.export)
    for _ in range(KEPT_UPLOADS + 2):
        _upload(places.export)
    assert len(read_record()["uploads"]) == KEPT_UPLOADS



@pytest.mark.skipif(sys.platform == "win32" or os.geteuid() == 0,
                    reason="mode 000 keeps out only a user that isn't root, on POSIX")
def test_the_record_keeps_no_path_of_a_zip_it_cant_open(places, tmp_path):
    from moxi_sessions.uploads import record_path

    _transcript(places.export)
    bundle = _zip_of(tmp_path / "private-name.zip", places.export)
    bundle.chmod(0)
    try:
        result = _upload(bundle)
    finally:
        bundle.chmod(0o600)
    assert [m.refused for m in result.members] == [
        "a zip that can't be read: Permission denied"]
    text = record_path().read_text()
    assert "private-name" not in text and str(tmp_path) not in text
    assert "a zip that can't be read: Permission denied" in text


def test_an_installed_formats_own_words_are_shown_and_never_recorded(places, monkeypatch):
    from moxi_sessions import uploads
    from moxi_sessions.formats import installed
    from moxi_sessions.uploads import record_path

    class Raises:
        name = "raises"
        doc = "fails with the member's name in its words"

        def claims(self, member):
            return member.base_name == "x.data"

        def read(self, member):
            raise ValueError(f"can't parse /home/someone/private/{member.name}\nmore")

    ep = SimpleNamespace(name="raises", load=lambda: Raises())
    monkeypatch.setattr(uploads, "installed", lambda: installed(entries=[ep]))
    (places.export).mkdir(parents=True)
    (places.export / "x.data").write_text("anything")
    result = _upload(places.export / "x.data")
    assert [m.refused for m in result.members] == [
        "can't parse /home/someone/private/x.data"]
    text = record_path().read_text()
    assert "private" not in text and "x.data" not in text
    assert json.loads(text)["uploads"][-1]["files"][0]["reasons"] == [
        "its format failed on it"]


@pytest.mark.parametrize("fails_in", ["open", "read", "its-own-member"])
def test_a_source_an_installed_format_hands_back_that_raises_fails_its_session_alone(
        places, monkeypatch, fails_in):
    import io

    from moxi_sessions import uploads
    from moxi_sessions.formats import FileSession, Member, installed
    from moxi_sessions.uploads import record_path

    class Stream(io.RawIOBase):
        def readable(self):
            return True

        def readinto(self, buffer):
            raise ValueError("can't decode /home/someone/private/x.data")

    class Source:
        def open(self):
            if fails_in == "open":
                raise ValueError("can't open /home/someone/private/x.data")
            return io.BufferedReader(Stream())

    class Hands:
        name = "hands"
        doc = "hands back a source that raises"

        def claims(self, member):
            return member.base_name == "x.data"

        def read(self, member):
            source = Source()
            if fails_in == "its-own-member":
                source = Member("x", 1, Source().open, budget=member._budget)
            yield FileSession("claude", SID, (("main", source),))

    heard = []
    monkeypatch.setattr(uploads, "_tell_stored", lambda result: heard.append(result.written()))
    ep = SimpleNamespace(name="hands", load=lambda: Hands())
    monkeypatch.setattr(uploads, "installed", lambda: installed(entries=[ep]))
    _transcript(places.export, SID2)
    (places.export / "x.data").write_text("anything")
    result = _upload(places.export)
    assert {(s.id, s.outcome, s.why) for s in result.sessions} == {
        (SID, "refused", "its format failed on it"), (SID2, "added", None)}
    assert not list((_store() / ".staging").iterdir())
    text = record_path().read_text()
    assert "private" not in text and "x.data" not in text
    assert [s["id"] for s in json.loads(text)["sessions"]] == [SID2]
    assert heard == [{"claude": [SID2]}]


def _repack(path: Path, *, flag: int = 0, method: int | None = None) -> None:
    """Mark every member of a zip encrypted (`flag` 1) or packed by `method`, in its local
    and central headers, as `zip -P` or `7z -mm=PPMd` would; its bytes stay stored."""
    import struct

    data = bytearray(path.read_bytes())
    for signature, flag_at in ((b"PK\x03\x04", 6), (b"PK\x01\x02", 8)):
        at = data.find(signature)
        while at != -1:
            (flags,) = struct.unpack_from("<H", data, at + flag_at)
            struct.pack_into("<H", data, at + flag_at, flags | flag)
            if method is not None:
                struct.pack_into("<H", data, at + flag_at + 2, method)
            at = data.find(signature, at + 4)
    path.write_bytes(bytes(data))


@pytest.mark.parametrize("packing", ["encrypted", "ppmd"])
def test_a_zip_member_zipfile_cant_open_fails_alone_and_the_others_are_stored(
        places, tmp_path, monkeypatch, packing):
    from moxi_sessions import uploads

    heard = []
    monkeypatch.setattr(uploads, "_tell_stored", lambda result: heard.append(result.written()))
    _transcript(tmp_path / "zipped", SID)
    bundle = _zip_of(tmp_path / "private-name.zip", tmp_path / "zipped")
    if packing == "encrypted":
        _repack(bundle, flag=1)
    else:
        _repack(bundle, method=98)
    _transcript(places.export, SID2)
    result = _upload(places.export, bundle)
    assert [(s.id, s.outcome) for s in result.sessions] == [(SID2, "added")]
    assert [m.refused for m in result.members if m.refused] == ["can't be read"]
    text = uploads.record_path().read_text()
    assert [s["id"] for s in json.loads(text)["sessions"]] == [SID2]
    assert "private-name" not in text and SID not in text
    assert heard == [{"claude": [SID2]}]


def _hands(monkeypatch, read):
    """An installed format `hands` that claims x.data and reads it with `read`."""
    from moxi_sessions import uploads
    from moxi_sessions.formats import installed

    format_ = SimpleNamespace(name="hands", doc="hands back what the test gives",
                              claims=lambda member: member.base_name == "x.data", read=read)
    ep = SimpleNamespace(name="hands", load=lambda: format_)
    monkeypatch.setattr(uploads, "installed", lambda: installed(entries=[ep]))


@pytest.mark.parametrize("bad", ["files-not-pairs", "files-not-a-list"])
def test_a_session_whose_files_arent_role_and_source_fails_its_member_alone(
        places, tmp_path, monkeypatch, bad):
    from moxi_sessions import uploads
    from moxi_sessions.formats import FileSession

    good = _transcript(tmp_path / "theirs", SID).path.read_bytes()
    files = (("main",),) if bad == "files-not-pairs" else 7

    def read(member):
        # A good session first: the member fails whole, so it isn't stored either.
        yield FileSession("claude", SID, (("main", good),))
        yield FileSession("claude", "33333333-4444-4555-8666-777777777777", files)

    heard = []
    monkeypatch.setattr(uploads, "_tell_stored", lambda result: heard.append(result.written()))
    _hands(monkeypatch, read)
    _transcript(places.export, SID2)
    (places.export / "x.data").write_text("anything")
    result = _upload(places.export)
    assert [(s.id, s.outcome) for s in result.sessions] == [(SID2, "added")]
    assert [m.refused for m in result.members if m.refused] == [
        "handed back something that isn't a session"]
    assert not (_store() / "claude" / "sessions" / f"{SID}.jsonl").exists()
    assert [s["id"] for s in uploads.read_record()["sessions"]] == [SID2]
    assert heard == [{"claude": [SID2]}]


class Surprise(Exception):
    """An exception no code of the upload names."""


@pytest.mark.parametrize("raised_in", ["read", "files", "id", "source"])
def test_whatever_a_format_raises_fails_its_own_part_and_the_others_are_stored(
        places, monkeypatch, raised_in):
    from moxi_sessions import uploads
    from moxi_sessions.formats import FileSession, Member

    words = "/home/someone/private/x.data"

    class Id:
        def __str__(self):
            raise Surprise(words)

    def files():
        raise Surprise(words)
        yield

    def opener():
        raise Surprise(words)

    def read(member):
        if raised_in == "read":
            raise Surprise(words)
        if raised_in == "files":
            yield FileSession("claude", SID, files())
        elif raised_in == "id":
            yield FileSession("claude", Id(), (("main", b""),))
        else:
            yield FileSession("claude", SID, (("main", Member("x", 1, opener)),))

    heard = []
    monkeypatch.setattr(uploads, "_tell_stored", lambda result: heard.append(result.written()))
    _hands(monkeypatch, read)
    _transcript(places.export, SID2)
    (places.export / "x.data").write_text("anything")
    result = _upload(places.export)
    assert [(s.id, s.outcome) for s in result.sessions if s.id == SID2] == [(SID2, "added")]
    assert not result.ok
    text = uploads.record_path().read_text()
    assert [s["id"] for s in json.loads(text)["sessions"]] == [SID2]
    assert "private" not in text and "x.data" not in text
    assert not list((_store() / ".staging").iterdir())
    assert heard == [{"claude": [SID2]}]


def test_a_format_raising_an_exception_whose_words_cant_be_made_fails_its_member_alone(
        places, monkeypatch):
    from moxi_sessions import uploads

    class Wordless(Exception):
        def __str__(self):
            raise RuntimeError("no words")

    def read(member):
        raise Wordless()

    _hands(monkeypatch, read)
    _transcript(places.export, SID2)
    (places.export / "x.data").write_text("anything")
    result = _upload(places.export)
    assert [(s.id, s.outcome) for s in result.sessions] == [(SID2, "added")]
    assert [m.refused for m in result.members if m.refused] == ["Wordless"]
    record = uploads.read_record()
    assert [s["id"] for s in record["sessions"]] == [SID2]
    assert [f["reasons"] for f in record["uploads"][-1]["files"] if f["refused"]] == [
        ["its format failed on it"]]


@pytest.mark.parametrize("raised_in", ["read", "source"])
def test_an_os_error_whose_reason_cant_be_read_fails_its_own_part_alone(
        places, monkeypatch, raised_in):
    from moxi_sessions import uploads
    from moxi_sessions.formats import FileSession, Member

    class Reasonless(OSError):
        @property
        def strerror(self):
            raise RuntimeError("no reason")

    def opener():
        raise Reasonless()

    def read(member):
        if raised_in == "read":
            raise Reasonless()
        yield FileSession("claude", SID, (("main", Member("x", 1, opener)),))

    _hands(monkeypatch, read)
    _transcript(places.export, SID2)
    (places.export / "x.data").write_text("anything")
    result = _upload(places.export)
    assert not result.ok
    added = [(s.id, s.outcome) for s in result.sessions if s.outcome == "added"]
    assert added == [(SID2, "added")]
    record = uploads.read_record()
    assert [s["id"] for s in record["sessions"]] == [SID2]
    if raised_in == "read":
        assert [m.refused for m in result.members if m.refused] == ["can't be read"]
    else:
        assert [(s.id, s.outcome) for s in result.sessions if s.id == SID] == [
            (SID, "refused")]


@pytest.mark.parametrize("raised_in", ["read", "source"])
def test_an_installed_formats_os_error_words_are_shown_and_never_recorded(
        places, monkeypatch, raised_in):
    from moxi_sessions import uploads
    from moxi_sessions.formats import FileSession, Member

    words = "/home/someone/private/x.data is mine"

    def opener():
        raise OSError(5, words)

    def read(member):
        if raised_in == "read":
            raise OSError(5, words)
        yield FileSession("claude", SID, (("main", Member("x", 1, opener)),))

    _hands(monkeypatch, read)
    _transcript(places.export, SID2)
    (places.export / "x.data").write_text("anything")
    result = _upload(places.export)
    assert not result.ok
    if raised_in == "read":
        shown = [m.refused for m in result.members if m.refused]
        assert shown == [f"can't be read: {words}"]
        kept = "can't be read"
    else:
        shown = [s.why for s in result.sessions if s.id == SID]
        assert shown == [f"couldn't be copied in or put in place: {words}"]
        kept = "couldn't be copied in or put in place"
    text = uploads.record_path().read_text()
    assert "private" not in text and "is mine" not in text
    record = json.loads(text)
    assert [s["id"] for s in record["sessions"]] == [SID2]
    assert [f["reasons"] for f in record["uploads"][-1]["files"] if f["format"] == "hands"] == [
        [kept]]


@pytest.mark.parametrize("first", ["claude-code", "hands"])
def test_an_installed_formats_source_words_are_never_recorded_in_a_session_it_shares(
        places, monkeypatch, first):
    from moxi_sessions import uploads
    from moxi_sessions.formats import FileSession, Member

    words = "/home/someone/private/secret.jsonl is mine"

    def opener():
        raise OSError(5, words)

    def read(member):
        yield FileSession("claude", SID, (("subagent a1b2c3", Member("x", 1, opener)),))

    _hands(monkeypatch, read)
    built_in = places.export / "built-in"
    _transcript(built_in, SID)
    handed = places.export / "handed"
    handed.mkdir()
    (handed / "x.data").write_text("anything")
    result = _upload(*((built_in, handed) if first == "claude-code" else (handed, built_in)))
    assert [(s.id, s.outcome, s.format) for s in result.sessions] == [(SID, "refused", first)]
    assert [s.why for s in result.sessions] == [
        f"couldn't be copied in or put in place: {words}"]
    text = uploads.record_path().read_text()
    assert "private" not in text and "is mine" not in text
    record = json.loads(text)
    assert sorted(f["format"] for f in record["uploads"][-1]["files"]) == ["claude-code", "hands"]
    assert [f["reasons"] for f in record["uploads"][-1]["files"]] == [
        ["couldn't be copied in or put in place"]] * 2


@pytest.mark.parametrize("picked", ["not-iterable", "unhashable"])
def test_a_pick_that_isnt_one_picks_nothing_and_the_upload_goes_on(
        places, monkeypatch, picked):
    from moxi_sessions import uploads
    from moxi_sessions.formats import installed

    chosen = SimpleNamespace(read=7 if picked == "not-iterable" else [["x.data"]])
    format_ = SimpleNamespace(name="picks", doc="picks badly", pick=lambda listed: chosen,
                              claims=lambda member: False, read=lambda member: iter(()))
    ep = SimpleNamespace(name="picks", load=lambda: format_)
    monkeypatch.setattr(uploads, "installed", lambda: installed(entries=[ep]))
    _transcript(places.export, SID2)
    result = _upload(places.export)
    assert [(s.id, s.outcome) for s in result.sessions] == [(SID2, "added")]


def test_a_format_that_reads_past_the_limit_while_handing_back_stops_the_upload(
        places, monkeypatch):
    from moxi_sessions import uploads
    from moxi_sessions.formats import FileSession, PastBudget

    def files():
        raise PastBudget("past uploads.max_read_mib")
        yield

    _hands(monkeypatch, lambda member: iter([FileSession("claude", SID, files())]))
    _transcript(places.export, SID2)
    (places.export / "x.data").write_text("anything")
    result = _upload(places.export)
    assert [(m.name, m.refused) for m in result.members if m.name == "x.data"] == [
        ("x.data", "past uploads.max_read_mib")]
    assert [(s.id, s.outcome) for s in result.sessions] == [(SID2, "refused")]


def test_a_zip_given_that_zipfile_cant_open_is_refused_alone(places, tmp_path):
    from moxi_sessions import uploads

    bundle = tmp_path / "private-name.zip"
    with zipfile.ZipFile(bundle, "w") as zf:
        zf.writestr("aZ.jsonl", "{}\n")
    data = bytearray(bundle.read_bytes())
    central = data.find(b"PK\x01\x02")
    data[central + 9] |= 0x08  # names are UTF-8 (flag bit 11) ...
    name_at = data.find(b"aZ.jsonl", central)
    data[name_at + 1] = 0xFF  # ... and this one isn't
    bundle.write_bytes(bytes(data))
    _transcript(places.export, SID2)
    result = _upload(places.export, bundle)
    assert [(s.id, s.outcome) for s in result.sessions] == [(SID2, "added")]
    assert [m.refused for m in result.members if m.refused] == ["a zip that can't be read"]
    text = uploads.record_path().read_text()
    assert "private-name" not in text and "utf-8" not in text


def test_a_built_in_format_that_raises_past_its_own_words_records_fixed_ones(places):
    from moxi_sessions import uploads

    (places.export).mkdir(parents=True)
    deep = 200_000
    (places.export / "export-ses_x.json").write_text(
        '{"info": {"id": "ses_x"}, "messages": ' + "[" * deep + "]" * deep + "}")
    _transcript(places.export, SID2)
    result = _upload(places.export)
    assert [(s.id, s.outcome) for s in result.sessions] == [(SID2, "added")]
    assert [(m.format, m.refused) for m in result.members if m.refused] == [
        ("opencode-export", "can't be read")]
    files = json.loads(uploads.record_path().read_text())["uploads"][-1]["files"]
    assert [f["reasons"] for f in files if f["refused"]] == [["can't be read"]]


# --- removing --------------------------------------------------------------------------------

def test_removing_a_session_removes_its_files_and_never_a_dir(places):
    from moxi_sessions.uploads import remove_upload, uploads

    _transcript(places.export, subagent="abc123")
    _upload(places.export)
    removed = remove_upload("claude", SID)
    assert removed.id == SID
    store = _store()
    assert not list(store.rglob("*.jsonl"))
    assert (store / "claude" / "sessions" / SID / "subagents").is_dir()
    assert uploads() == ()
    with pytest.raises(LookupError):
        remove_upload("claude", SID)



def test_a_stored_file_that_cant_be_removed_is_reported_and_the_record_follows_the_store(
        places, monkeypatch, capsys):
    from moxi_sessions.cli import main
    from moxi_sessions.uploads import read_record

    _transcript(places.export, subagent="abc123")
    _upload(places.export)
    real = Path.unlink

    def held_open(self, *args, **kw):
        if self.name == f"{SID}.jsonl":
            raise PermissionError(13, "Permission denied", str(self))
        return real(self, *args, **kw)

    monkeypatch.setattr(Path, "unlink", held_open)
    assert main(["uploads", "remove", SID]) == 1
    assert capsys.readouterr().err.endswith(
        "a stored file of it couldn't be removed: Permission denied\n")
    [entry] = read_record()["sessions"]
    assert entry["files"] and not any("subagents" in f for f in entry["files"])


def test_removing_an_opencode_session_removes_its_rows(places, tmp_path):
    import sqlite3

    from moxi_sessions.source import upload_root
    from moxi_sessions.uploads import remove_upload

    _db, export = _opencode_export(tmp_path)
    sid = export["info"]["id"]
    _upload(tmp_path / f"export-{sid}.json")
    remove_upload("opencode", sid)
    conn = sqlite3.connect(upload_root("opencode"))
    assert conn.execute("SELECT count(*) FROM message").fetchone()[0] == 0
    conn.close()
    assert upload_root("opencode").is_file()           # an empty database stays one


# --- the store as a root ---------------------------------------------------------------------

def test_the_store_is_no_root_until_an_upload_makes_it(places):
    from moxi_sessions.source import UPLOADED, roots

    assert [hr.held_in for hr in roots("claude")] == ["live"]
    _transcript(places.export)
    _upload(places.export)
    assert [hr.held_in for hr in roots("claude")] == ["live", UPLOADED]
    assert [hr.held_in for hr in roots("codex")] == ["live"]


def test_every_harness_has_roots_and_only_the_upload_harnesses_a_store(places):
    from moxi_sessions.shape import CHAT, HARNESSES
    from moxi_sessions.source import LIVE, UPLOAD_PARTS, UPLOADED, _roots_of, root, roots

    assert set(UPLOAD_PARTS) <= set(HARNESSES)
    for harness in HARNESSES:
        got = roots(harness)
        if harness == CHAT:
            assert got == ()
            assert _roots_of(harness, existing_only=False)[0].path == root(harness)
        else:
            assert (got[0].path, got[0].held_in) == (root(harness), LIVE), harness
        every = [hr.held_in for hr in _roots_of(harness, existing_only=False)]
        assert (UPLOADED in every) == (harness in UPLOAD_PARTS), harness


def test_an_uploaded_session_is_found_listed_and_read(places, capsys):
    from moxi_sessions.cli import main
    from moxi_sessions.find import corpus, find
    from moxi_sessions.read import records

    _transcript(places.export)
    _upload(places.export)
    found = find("claude", SID)
    assert found.held_in == "uploaded"
    with records(found.hits[0].source) as got:
        assert any(getattr(r, "text", None) == "answer 0" for r in got)
    listings = corpus("claude")
    assert [(lst.held_in, len(lst)) for lst in listings] == [("live", 0), ("uploaded", 1)]
    assert main(["list", "--harness", "claude", "--json"]) == 0
    rows = json.loads(capsys.readouterr().out)["rows"]
    assert [(r["session"], r["held_in"]) for r in rows] == [(SID, "uploaded")]


def test_the_store_database_is_listed_after_opencodes_own_with_shadowing(places, tmp_path):
    from moxi_sessions.find import corpus

    _db, export = _opencode_export(tmp_path)
    sid = export["info"]["id"]
    _upload(tmp_path / f"export-{sid}.json")
    listings = corpus("opencode")
    assert [lst.held_in for lst in listings] == ["live", "uploaded"]
    assert [e.source.session_id for e in listings[1]] == [sid]


def test_the_guard_covers_the_store(places):
    from moxi_sessions.readguard import transcript_roots
    from moxi_sessions.source import upload_root

    covered = {root for _harness, root in transcript_roots()}
    assert str(upload_root("claude")) in covered
    assert str(upload_root("codex")) in covered


# --- the lock and the stored group -----------------------------------------------------------

def test_a_second_upload_waits_for_the_first_and_says_so(places):
    from moxi_sessions.uploads import lock_path

    _transcript(places.export)
    lock = lock_path()
    lock.parent.mkdir(parents=True, exist_ok=True)
    ready = lock.parent / "ready"
    holder = subprocess.Popen([sys.executable, "-c", textwrap.dedent(f"""\
        import time
        from pathlib import Path
        from moxi import files
        with files.lock({str(lock)!r}):
            Path({str(ready)!r}).write_text("1")
            time.sleep(1.0)
        """)], env=dict(os.environ))
    try:
        for _ in range(200):
            if ready.exists():
                break
            import time
            time.sleep(0.02)
        said = []
        result = _upload(places.export, say=said.append)
    finally:
        holder.wait(timeout=30)
    assert result.ok
    assert said and said[0].startswith("waiting for another upload")


def test_each_stored_entry_point_hears_the_sessions_written(places):
    from moxi_sessions.uploads import UploadResult, SessionResult, _tell_stored

    heard = []
    result = UploadResult(sessions=[SessionResult("claude", SID, "added"),
                                    SessionResult("codex", THREAD, "kept"),
                                    SessionResult("claude", SID2, "updated")])
    good = SimpleNamespace(name="a", load=lambda: lambda h, ids: heard.append((h, ids)))

    def boom(harness, ids):
        raise RuntimeError("no walk today")

    bad = SimpleNamespace(name="b", load=lambda: boom)
    _tell_stored(result, entries=[bad, good])
    assert heard == [("claude", (SID, SID2))]
    assert result.notes == ["b wasn't told of the sessions stored: no walk today"]


def test_the_stored_group_is_read_through_the_core_and_a_lost_target_is_noted(monkeypatch):
    from moxi import modules

    from moxi_sessions.formats import STORED_GROUP
    from moxi_sessions.uploads import SessionResult, UploadResult, _tell_stored

    asked = []

    def extensions(group):
        asked.append(group)
        return [modules.Extension(module="lost", name="lost",
                                  target="moxi_sessions_nowhere:stored",
                                  distribution="moxi-lost")]

    monkeypatch.setattr(modules, "extensions", extensions)
    result = UploadResult(sessions=[SessionResult("claude", SID, "added")])
    _tell_stored(result)
    assert asked == [STORED_GROUP]
    assert result.notes == ["lost wasn't told of the sessions stored: "
                            "No module named 'moxi_sessions_nowhere'"]


def test_memory_registers_a_stored_entry_point():
    pytest.importorskip("moxi_memory", reason="memory is not installed")
    from moxi import modules

    from moxi_sessions.formats import STORED_GROUP

    names = {ext.name: ext.target for ext in modules.extensions(STORED_GROUP)}
    assert names.get("memory") == "moxi_memory.start:stored"


def test_a_zip_upload_reads_its_members_as_a_stream(places, tmp_path):
    t = _transcript(places.export / "src", subagent="abc123")
    bundle = tmp_path / "bundle.zip"
    with zipfile.ZipFile(bundle, "w") as zf:
        for path in (places.export / "src").rglob("*"):
            if path.is_file():
                zf.write(path, path.relative_to(places.export / "src").as_posix())
    result = _upload(bundle)
    assert _outcomes(result) == ["added"]
    assert (_store() / "claude" / "sessions" / f"{SID}.jsonl").read_bytes() == \
        t.path.read_bytes()
