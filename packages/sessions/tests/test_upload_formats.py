"""The formats an upload reads with: each built-in's claim, pick and refusals, the format
interface (picks before claims, a pick to read over a pick to skip, `--format`, a format
that raises, an entry point that won't load), the limits, and the commands."""

from __future__ import annotations

import io
import json
import textwrap
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest
from conftest import write_config

SID = "11111111-2222-4333-8444-555555555555"


@pytest.fixture
def places(own_config, tmp_path):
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


def _transcript(root: Path, *, subagent: str | None = None, workflow: str | None = None):
    from moxi_sessions.testing import ClaudeTranscript

    t = ClaudeTranscript(root, session_id=SID)
    t.user("question")
    t.assistant("answer")
    if subagent is not None:
        child = t.subagent(subagent, workflow=workflow)
        child.user("look into it")
        child.assistant("found it")
    t.write()
    return t


def _upload(*paths, **kw):
    from moxi_sessions.uploads import upload_files

    return upload_files([str(p) for p in paths], **kw)


def _member(name: str, data: bytes):
    from moxi_sessions.formats import Member

    return Member(name, len(data), lambda: io.BytesIO(data), position=1)


def _refusals(result) -> dict[str, str]:
    return {m.name: m.refused for m in result.members if m.refused}


# --- claude-code -------------------------------------------------------------------------------

def test_claude_code_claims_transcript_lines_and_not_export_text_or_rollouts(tmp_path):
    from moxi_sessions.builtin_formats import ClaudeCode, Codex
    from moxi_sessions.testing import CodexRollout

    t = _transcript(tmp_path)
    fmt = ClaudeCode()
    assert fmt.claims(_member(t.path.name, t.path.read_bytes()))
    assert not fmt.claims(_member("chat.txt", b"> hello\n\nanswer\n"))
    assert not fmt.claims(_member("export.jsonl", b"plain text that is no json\n"))
    r = CodexRollout(tmp_path / "codex")
    r.turn()
    r.write()
    assert not fmt.claims(_member(r.path.name, r.path.read_bytes()))
    assert Codex().claims(_member(r.path.name, r.path.read_bytes()))


def test_a_claude_code_export_text_file_is_refused(places):
    places.export.mkdir(parents=True)
    text = places.export / "conversation.txt"
    text.write_text("> hi\n\n⏺ hello\n", encoding="utf-8")
    result = _upload(text)
    assert not result.ok
    assert _refusals(result)["conversation.txt"].startswith("not a file Moxi can read")


def test_a_subagent_file_named_only_by_its_agent_joins_its_session(places):
    t = _transcript(places.export / "src", subagent="abc123")
    flat = places.export / "flat"
    flat.mkdir(parents=True)
    (flat / t.path.name).write_bytes(t.path.read_bytes())
    sub = next((places.export / "src").rglob("agent-abc123.jsonl"))
    (flat / "agent-abc123.jsonl").write_bytes(sub.read_bytes())
    result = _upload(flat)
    assert [s.outcome for s in result.sessions] == ["added"]
    from moxi_sessions.source import uploads_dir
    assert (uploads_dir() / "claude" / "sessions" / SID / "subagents"
            / "agent-abc123.jsonl").is_file()


def test_a_subagent_file_whose_session_isnt_held_is_refused(places):
    _transcript(places.export / "src", subagent="abc123")
    sub = next((places.export / "src").rglob("agent-abc123.jsonl"))
    result = _upload(sub)
    assert [(s.outcome, s.why) for s in result.sessions] == [
        ("refused", "a subagent's file whose session this upload doesn't hold")]
    # Once the store holds its session, the same file joins it.
    t = next((places.export / "src").rglob(f"{SID}.jsonl"))
    assert _upload(t).ok
    later = _upload(sub)                     # its lines are newer than the transcript's
    assert [s.outcome for s in later.sessions] == ["updated"]
    from moxi_sessions.source import uploads_dir
    assert (uploads_dir() / "claude" / "sessions" / SID / "subagents"
            / "agent-abc123.jsonl").is_file()


def test_a_workflow_agents_id_comes_from_its_path_and_must_pass(places, tmp_path):
    from moxi_sessions.builtin_formats import ClaudeCode

    t = _transcript(tmp_path / "src", subagent="wfa1", workflow="wf_run1")
    sub = next((tmp_path / "src").rglob("agent-wfa1.jsonl")).read_bytes()
    fmt = ClaudeCode()
    got = list(fmt.read(_member(f"{SID}/subagents/workflows/wf_run1/agent-wfa1.jsonl", sub)))
    assert got[0].files[0][0] == "workflow wf_run1 wfa1"
    with pytest.raises(ValueError, match="names no workflow"):
        list(fmt.read(_member(f"{SID}/subagents/workflows/run 1/agent-wfa1.jsonl", sub)))
    plain = list(fmt.read(_member("agent-wfa1.jsonl", sub)))
    assert plain[0].files[0][0] == "subagent wfa1"
    assert t.path.is_file()


def test_a_copied_projects_dir_skips_memory_tool_results_and_sidecars(places, tmp_path):
    projects = places.export / "projects"
    t = _transcript(projects, subagent="abc123")
    project = t.path.parent
    (project / "memory").mkdir()
    (project / "memory" / "MEMORY.md").write_text("notes")
    (project / SID / "tool-results").mkdir(parents=True)
    (project / SID / "tool-results" / "out.txt").write_text("output")
    _db, export = _opencode(tmp_path)
    (projects / "export.json").write_text(json.dumps(export))
    result = _upload(projects)
    assert result.ok, result.as_dict()
    skipped = sorted(m.name.rsplit("/", 1)[-1] for m in result.members if m.skipped)
    assert skipped == ["MEMORY.md", "agent-abc123.meta.json", "out.txt"]
    assert sorted(s.harness for s in result.sessions) == ["claude", "opencode"]


def test_a_file_a_pick_skips_is_never_opened_and_a_zip_by_its_bytes_still_is(
        places, tmp_path, monkeypatch):
    import builtins

    from moxi_sessions import uploads
    from moxi_sessions.testing import ClaudeTranscript

    projects = places.export / "projects"
    t = _transcript(projects, subagent="abc123")
    project = t.path.parent
    (project / "memory").mkdir()
    (project / "memory" / "MEMORY.md").write_text("notes")
    (project / SID / "tool-results").mkdir(parents=True)
    (project / SID / "tool-results" / "out.txt").write_text("output")
    skipped_paths = {project / "memory" / "MEMORY.md", project / SID / "tool-results" / "out.txt",
                     *project.rglob("agent-*.meta.json")}
    assert len(skipped_paths) == 3
    other = "33333333-4444-4555-8666-777777777777"
    inner = ClaudeTranscript(tmp_path / "inner", session_id=other)
    inner.user("question")
    inner.assistant("answer")
    inner.write()
    with zipfile.ZipFile(projects / "bundle", "w") as zf:
        zf.write(inner.path, f"p/{other}.jsonl")
    opened = []

    def spy(path, *args, **kw):
        opened.append(Path(path))
        return builtins.open(path, *args, **kw)

    monkeypatch.setattr(uploads, "open", spy, raising=False)
    result = _upload(projects)
    assert result.ok, result.as_dict()
    assert not skipped_paths & set(opened)
    skipped = sorted(m.name.rsplit("/", 1)[-1] for m in result.members if m.skipped)
    assert skipped == ["MEMORY.md", "agent-abc123.meta.json", "out.txt"]
    assert sorted(s.id for s in result.sessions) == [SID, other]
    assert f"bundle/p/{other}.jsonl" in {m.name for m in result.members}


def test_a_pick_to_read_beats_another_formats_pick_to_skip(places, monkeypatch):
    from moxi_sessions import uploads
    from moxi_sessions.formats import FileSession, Pick, installed

    t = _transcript(places.export)
    memory = t.path.parent / "memory"
    memory.mkdir()
    (memory / "keep.jsonl").write_bytes(t.path.read_bytes())

    class Keeper:
        name = "keeper"
        doc = "reads memory files"

        def pick(self, members):
            return Pick(read=frozenset(n for n, _ in members if n.endswith("keep.jsonl")))

        def claims(self, member):
            return False

        def read(self, member):
            yield FileSession("claude", SID, (("main", member),))

    ep = SimpleNamespace(name="keeper", load=lambda: Keeper())
    monkeypatch.setattr(uploads, "installed", lambda: installed(entries=[ep]))
    result = _upload(places.export)
    kept = next(m for m in result.members if m.name.endswith("keep.jsonl"))
    assert (kept.skipped, kept.format) == (False, "keeper")


# --- codex -------------------------------------------------------------------------------------

def test_a_compressed_rollout_is_refused_with_how_to_read_it(places):
    places.export.mkdir(parents=True)
    zst = places.export / "rollout-2026-10-30T10-00-00-0190c000-0000-7000-8000-0000000c0de1.jsonl.zst"
    zst.write_bytes(b"\x28\xb5\x2f\xfd")
    result = _upload(zst)
    assert _refusals(result)[zst.name] == (
        "a compressed rollout, which sessions doesn't read: decompress it with zstd first")


def test_a_rollout_whose_first_line_disagrees_with_its_name_isnt_claimed(tmp_path):
    from moxi_sessions.builtin_formats import Codex
    from moxi_sessions.testing import CodexRollout

    r = CodexRollout(tmp_path)
    r.turn()
    r.write()
    data = r.path.read_bytes()
    fmt = Codex()
    assert fmt.claims(_member(r.path.name, data))
    assert not fmt.claims(_member(r.path.name.replace("T10-00-00", "T10-07-00"), data))
    other = "0190c000-0000-7000-8000-0000000c0de2"
    assert not fmt.claims(_member(r.path.name.replace("0c0de1", "0c0de2"), data))
    assert other not in data.decode()


# --- opencode-export ----------------------------------------------------------------------------

def _opencode(tmp: Path):
    import sqlite3

    from moxi_sessions.testing.opencode import OpenCodeDb

    db = OpenCodeDb(tmp / "oc-src")
    s = db.session(title="a session")
    s.user("hello")
    path = db.write()
    conn = sqlite3.connect(path)
    sid, created, updated = conn.execute(
        "SELECT id, time_created, time_updated FROM session").fetchone()
    messages = [{"info": {"id": mid, "sessionID": sid, **json.loads(data)},
                 "parts": [{"id": pid, "messageID": mid, "sessionID": sid,
                            **json.loads(pdata)}
                           for pid, pdata in conn.execute(
                               "SELECT id, data FROM part WHERE message_id = ?", (mid,))]}
                for mid, data in conn.execute("SELECT id, data FROM message")]
    conn.close()
    return path, {"info": {"id": sid, "title": "a session", "directory": "/work/project",
                           "version": "1.18.34", "time": {"created": created,
                                                         "updated": updated}},
                  "messages": messages}


def test_opencode_export_claims_an_export_and_not_other_json(tmp_path):
    from moxi_sessions.builtin_formats import OpenCodeExport

    _db, export = _opencode(tmp_path)
    fmt = OpenCodeExport()
    assert fmt.claims(_member("s.json", json.dumps(export).encode()))
    big = json.dumps(dict(export, padding="x" * 70000)).encode()
    assert fmt.claims(_member("s.json", big))
    assert not fmt.claims(_member("s.json", b'{"info": {"id": "abc"}, "messages": []}'))
    assert not fmt.claims(_member("s.json", b"[1, 2, 3]"))


# --- zips, names and limits ---------------------------------------------------------------------

def test_a_zip_inside_a_zip_and_a_dotdot_member_are_refused(places, tmp_path):
    bundle = tmp_path / "bundle.zip"
    with zipfile.ZipFile(bundle, "w") as zf:
        zf.writestr("inner.zip", b"PK\x03\x04")
        zf.writestr("../escape.jsonl", b"{}\n")
        zf.writestr("a/" + "x" * 1100 + ".jsonl", b"{}\n")
    result = _upload(bundle)
    refused = _refusals(result)
    assert refused["inner.zip"] == "a zip inside a zip, which an upload doesn't open"
    assert refused["../escape.jsonl"].startswith("a name that is absolute")
    assert sum(1 for why in refused.values() if why.startswith("a name that is")) == 2
    assert not result.ok


def test_a_file_past_max_file_mib_is_refused_before_it_is_read(places, monkeypatch):
    from moxi_sessions import uploads

    config = places.config / "sessions" / "config.toml"
    config.write_text(config.read_text() + "[uploads]\nmax_file_mib = 1\n")
    places.export.mkdir(parents=True)
    big = places.export / "big.jsonl"
    big.write_bytes(b"x" * (2 * 1024 * 1024))
    opened = []
    real = uploads._file_opener
    monkeypatch.setattr(uploads, "_file_opener", lambda p: opened.append(p) or real(p))
    result = _upload(big)
    assert _refusals(result) == {"big.jsonl": "past uploads.max_file_mib"}
    assert opened == []


def test_a_set_that_reads_past_max_read_mib_stops_there(places, monkeypatch):
    from moxi_sessions import formats

    _transcript(places.export)
    real = formats.Budget.__init__
    monkeypatch.setattr(formats.Budget, "__init__",
                        lambda self, limit_bytes: real(self, 10))
    result = _upload(places.export)
    assert not result.ok
    assert set(_refusals(result).values()) == {"past uploads.max_read_mib"}
    from moxi_sessions.source import uploads_dir
    assert not list(uploads_dir().rglob("*.jsonl"))


@pytest.mark.parametrize("short_bytes", [0, 1])
def test_each_byte_counts_once_and_the_members_read_whole_before_the_limit_are_kept(
        places, monkeypatch, short_bytes):
    from moxi_sessions import formats
    from moxi_sessions.source import uploads_dir
    from moxi_sessions.testing import ClaudeTranscript

    later = "22222222-3333-4444-8555-666666666666"
    sizes = []
    for session_id in (SID, later):
        t = ClaudeTranscript(places.export, session_id=session_id)
        t.user("question")
        t.assistant("answer")
        t.user("x" * 300_000)
        t.write()
        sizes.append(t.path.stat().st_size)
    assert min(sizes) > 4 * formats.HEAD_BYTES
    budgets = []
    real = formats.Budget.__init__

    def init(self, limit_bytes):
        real(self, sum(sizes) - short_bytes)
        budgets.append(self)

    monkeypatch.setattr(formats.Budget, "__init__", init)
    result = _upload(places.export)
    outcomes = {s.id: s.outcome for s in result.sessions}
    stored = {p.stem for p in uploads_dir().rglob("*.jsonl")}
    if short_bytes == 0:
        assert result.ok, result.as_dict()
        assert outcomes == {SID: "added", later: "added"}
        assert budgets[0].used == sum(sizes)
        assert stored == {SID, later}
    else:
        assert outcomes == {SID: "added", later: "refused"}
        assert [s.why for s in result.sessions if s.id == later] == [
            "past uploads.max_read_mib"]
        assert stored == {SID}


def test_members_past_the_count_are_refused(places, monkeypatch):
    from moxi_sessions import uploads

    monkeypatch.setattr(uploads, "MAX_MEMBERS", 1)
    _transcript(places.export, subagent="abc123")
    result = _upload(places.export)
    assert "past 100,000 members in one upload" in _refusals(result).values()


def test_bad_names():
    from moxi_sessions.uploads import bad_name

    for name in ("/etc/passwd", "C:\\x", "a/../b", "..", "\\\\server\\x", "x" * 1025, ""):
        assert bad_name(name), name
    for name in ("a/b.jsonl", "a..b.jsonl", "x" * 1024):
        assert not bad_name(name), name


# --- the format interface ------------------------------------------------------------------------

def test_an_installed_format_is_asked_after_the_built_ins_and_bad_ones_are_named():
    from moxi_sessions.formats import installed

    class Good:
        name = "my-format"
        doc = "a format"

        def claims(self, member):
            return False

        def read(self, member):
            return iter(())

    def boom():
        raise ImportError("no module named nowhere")

    have = installed(entries=[
        SimpleNamespace(name="z-good", load=lambda: Good()),
        SimpleNamespace(name="a-broken", load=boom),
        SimpleNamespace(name="dup", load=lambda: SimpleNamespace(
            name="codex", doc="x", claims=lambda m: False, read=lambda m: iter(()))),
        SimpleNamespace(name="bad-name", load=lambda: SimpleNamespace(
            name="Bad Name", doc="x", claims=lambda m: False, read=lambda m: iter(()))),
    ])
    assert [f.name for f in have.formats] == [
        "claude-code", "codex", "opencode-export", "claude-ai-export", "my-format",
    ]
    assert [name for name, _why in have.broken] == ["a-broken", "bad-name", "dup"]
    assert dict(have.broken)["a-broken"] == "won't load: no module named nowhere"


def test_the_formats_group_is_read_through_the_core_and_a_lost_target_is_named(monkeypatch):
    from moxi import modules

    from moxi_sessions.formats import GROUP, installed

    asked = []

    def extensions(group):
        asked.append(group)
        return [modules.Extension(module="lost", name="lost",
                                  target="moxi_sessions_nowhere:FORMAT",
                                  distribution="moxi-lost")]

    monkeypatch.setattr(modules, "extensions", extensions)
    have = installed()
    assert asked == [GROUP]
    assert [f.name for f in have.formats] == [
        "claude-code", "codex", "opencode-export", "claude-ai-export",
    ]
    assert have.broken == (("lost", "won't load: No module named 'moxi_sessions_nowhere'"),)


def test_a_raising_format_fails_only_its_member_and_a_bad_session_is_refused(places,
                                                                             monkeypatch):
    from moxi_sessions import uploads
    from moxi_sessions.formats import installed

    class Raises:
        name = "raises"
        doc = "raises"

        def claims(self, member):
            return member.base_name.endswith(".boom")

        def read(self, member):
            raise RuntimeError("it went wrong\nsecond line")

    class Odd:
        name = "odd"
        doc = "hands back a string"

        def claims(self, member):
            return member.base_name.endswith(".odd")

        def read(self, member):
            yield "not a session"

    eps = [SimpleNamespace(name="raises", load=lambda: Raises()),
           SimpleNamespace(name="odd", load=lambda: Odd())]
    monkeypatch.setattr(uploads, "installed", lambda: installed(entries=eps))
    _transcript(places.export)
    (places.export / "x.boom").write_text("x")
    (places.export / "x.odd").write_text("x")
    result = _upload(places.export)
    refused = _refusals(result)
    assert refused["x.boom"] == "it went wrong"
    assert refused["x.odd"] == "handed back something that isn't a session"
    assert [s.outcome for s in result.sessions] == ["added"]


def test_format_asks_only_that_format(places):
    _transcript(places.export)
    result = _upload(places.export, format="codex")
    assert not result.ok
    assert all(why.startswith("not a file Moxi can read (formats: codex)")
               for why in _refusals(result).values())
    with pytest.raises(ValueError, match="is not a format"):
        _upload(places.export, format="nope")


# --- the commands --------------------------------------------------------------------------------

def test_upload_prints_a_line_per_member_and_a_total(places, capsys):
    from moxi_sessions.cli import main

    _transcript(places.export, subagent="abc123")
    assert main(["upload", str(places.export)]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[-1] == ("added 1, updated 0, unchanged 0, kept 0, here 0, skipped 1, "
                       "refused 0")
    assert any(line.endswith(": skipped (claude-code)") for line in out)
    assert main(["upload", str(places.export), "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["shape"] and data["counts"]["unchanged"] == 1


def test_upload_exits_1_on_a_refusal_and_2_on_bad_arguments(places, capsys):
    from moxi_sessions.cli import main

    places.export.mkdir(parents=True)
    (places.export / "x.txt").write_text("plain")
    assert main(["upload", str(places.export / "x.txt")]) == 1
    assert main(["upload"]) == 2
    assert main(["upload", str(places.export), "--format", "nope"]) == 2
    assert main(["upload", "--formats"]) == 0
    out = capsys.readouterr().out
    assert "claude-code: " in out and "opencode-export: " in out


def test_uploads_list_and_remove(places, capsys):
    from moxi_sessions.cli import main

    _transcript(places.export)
    main(["upload", str(places.export)])
    capsys.readouterr()
    assert main(["uploads", "list", "--json"]) == 0
    listed = json.loads(capsys.readouterr().out)["sessions"]
    assert [(s["harness"], s["id"]) for s in listed] == [("claude", SID)]
    assert main(["uploads", "remove", SID]) == 0
    assert "until moxi memory reindex" in capsys.readouterr().out
    assert main(["uploads", "remove", SID]) == 1


def test_the_doctor_row_reports_the_store(places, monkeypatch):
    from moxi_sessions import uploads
    from moxi_sessions.doctor import uploads_row
    from moxi_sessions.formats import installed

    assert uploads_row().state == "off"
    _transcript(places.export)
    _upload(places.export)
    row = uploads_row()
    assert row.state == "ok" and row.detail.startswith("1 claude")
    uploads.record_path().unlink()
    row = uploads_row()
    assert row.state == "warn"
    again = ("Upload a file when you next have one: every upload writes the record again "
             "from the store")
    assert (row.problem, row.fix_words, row.fix_command) == (
        "The record of your uploads does not match the uploaded sessions that are stored",
        again, None)

    def boom():
        raise ImportError("gone")

    import moxi_sessions.formats as formats_module
    monkeypatch.setattr(formats_module, "installed",
                        lambda entries=None: installed(
                            entries=[SimpleNamespace(name="lost", load=boom)]))
    row = uploads_row()
    assert "format lost won't load: gone" in row.detail
    assert (row.problem, row.fix_words, row.fix_command) == (
        "Several things are wrong with the sessions you uploaded",
        "Install again the package that brings the format the detail names; then "
        f"{again[:1].lower()}{again[1:]}", None)
    _upload(places.export)
    row = uploads_row()
    assert (row.problem, row.fix_words, row.fix_command) == (
        "An upload format cannot be loaded, so files of that kind cannot be uploaded",
        "Install again the package that brings the format the detail names", None)
