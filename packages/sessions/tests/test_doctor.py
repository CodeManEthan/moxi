"""sessions' doctor rows: one per harness root, then `retention`, `guard` and `cloud`."""

from __future__ import annotations

import os
import sqlite3
from contextlib import closing
from types import SimpleNamespace

import pytest
from moxi_dev.testing import toml_string
from conftest import write_config

from moxi_sessions import archived, doctor, source
from moxi_sessions.testing import CodexRollout, OpenCodeDb, write_imports

CONFIG_WORDS = "Show sessions' settings to see what is wrong with their file, then correct it"
UPDATE_FOR_CODEX = ("Update Moxi to its newest release, which may know what this Codex "
                    "version writes")


def said(row):
    """A row's sentence, its remedy in words and the command it holds."""
    return row.problem, row.fix_words, row.fix_command

THREAD = "0190c000-0000-7000-8000-0000000c0de1"


@pytest.fixture
def home(tmp_path, monkeypatch):
    """A home of the test's own, holding no harness's root yet."""
    home = tmp_path / "own-home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    if os.name == "nt":
        monkeypatch.setenv("USERPROFILE", str(home))
    for name in ("CLAUDE_CONFIG_DIR", "CODEX_HOME", "COPILOT_HOME", "XDG_DATA_HOME",
                 "GROK_HOME", "PI_CODING_AGENT_DIR", "PI_CODING_AGENT_SESSION_DIR"):
        monkeypatch.delenv(name, raising=False)
    return home


def by_name() -> dict[str, doctor.Row]:
    """The harness root rows by name."""
    return {row.name: row for row in doctor.rows() if row.name in doctor.HARNESSES}


def test_the_rows_are_the_cores_doctor_rows():
    import moxi.doctor

    assert doctor.Row is moxi.doctor.Row
    assert all(isinstance(row, moxi.doctor.Row) for row in doctor.rows())


def test_one_row_per_harness_off_when_no_root_is_there(home):
    rows = list(doctor.rows())
    assert [(r.module, r.name, r.state) for r in rows] == [
        ("sessions", "claude", "off"), ("sessions", "codex", "off"),
        ("sessions", "opencode", "off"), ("sessions", "muse", "off"),
        ("sessions", "grok", "off"), ("sessions", "antigravity", "off"),
        ("sessions", "pi", "off"), ("sessions", "copilot", "off"),
        ("sessions", "chat", "off"), ("sessions", "cowork", "off"), ("sessions", "archives", "off"),
        ("sessions", "older sessions index", "off"),
        ("sessions", "older sessions walk", "off"),
        ("sessions", "retention", "ok"),
        ("sessions", "shell tails", "off"),
        ("sessions", "uploads", "off"),
        ("sessions", "guard", "off"), ("sessions", "cut list", "off"),
        ("sessions", "cloud", "off")]
    assert str(home / ".claude" / "projects") in rows[0].detail


@pytest.fixture
def archive_key(home, own_config):
    root = home / "backup"
    write_config(own_config, f"[claude]\narchives = [{toml_string(str(root))}]\n")
    return archived.ArchiveKey("claude", str(root))


def test_older_sessions_doctor_does_not_start_a_walk(archive_key):
    index, walk = doctor._older_sessions_rows()
    assert index.state == walk.state == "off"
    assert f"{archive_key.root} is waiting for its first walk" in walk.detail
    assert not archived.path().exists()


def test_older_sessions_doctor_reads_index_and_progress(archive_key, monkeypatch):
    assert archived.sync_archives((archive_key,))
    now = 1793613600.0
    monkeypatch.setattr(doctor, "time", SimpleNamespace(time=lambda: now))
    with closing(archived.connect()) as conn:
        assert archived.reserve_walk(conn, archive_key, "first", now)
        assert archived.write_batch(conn, archive_key, "first", (), 3, now)
        index, walk = doctor._older_sessions_rows()
        assert index.state == walk.state == "ok"
        assert "is reading (3 files seen)" in walk.detail

        now += archived.HUNG_S
        _, walk = doctor._older_sessions_rows()
        assert walk.state == "warn"
        assert "stopped making progress" in walk.detail
        assert said(walk) == (
            "The walk of an archive folder failed or stopped, so its older sessions may "
            "be missing or out of date",
            "Make the folder the detail names answer, for example by connecting its "
            "drive. The next walk then reads it again", None)

        archived.finish_walk(conn, archive_key, "first", unreadable_count=1)
        _, walk = doctor._older_sessions_rows()
        assert walk.state == "warn"
        assert "is ready (3 files seen)" in walk.detail
        assert "Last completed walk" in walk.detail
        assert "Unreadable files or folders: 1" in walk.detail
        assert said(walk) == (
            "Some files or folders in an archive folder could not be read, so their "
            "older sessions are missing",
            "Check that your account may read every file and folder under the archive "
            "folder the detail names", None)

        assert archived.reserve_walk(conn, archive_key, "retry", now)
        archived.finish_walk(conn, archive_key, "retry", reason="the folder did not answer")
        _, walk = doctor._older_sessions_rows()
        assert walk.state == "warn"
        assert "the folder did not answer" in walk.detail
        assert "Last completed walk" in walk.detail
        assert said(walk)[0] == (
            "The walk of an archive folder failed or stopped, so its older sessions may "
            "be missing or out of date")


@pytest.mark.parametrize("contents", [b"", b"not a database"])
def test_older_sessions_doctor_leaves_an_unreadable_index_in_place(archive_key, contents):
    assert archived.configured_archives() == (archive_key,)
    archived.path().parent.mkdir(parents=True, exist_ok=True)
    archived.path().write_bytes(contents)
    index, walk = doctor._older_sessions_rows()
    assert index.state == walk.state == "warn"
    assert str(archived.path()) in index.detail
    assert said(index) == ((
        "Moxi cannot read its index of older sessions, so older sessions are not listed",
        "Check that your account may read the file the detail names. The index holds "
        "nothing a walk of the archive folders cannot build again", None) if contents else (
        "The index of older sessions is not one this Moxi can use as it is, so older "
        "sessions are not listed",
        "Wait for the next walk of the archive folders, which builds the index again",
        None))
    assert said(walk) == (
        "How the walks of the archive folders went is not known, because their index "
        "cannot be read",
        "Put the index right first, as the row for the index says", None)
    assert archived.path().read_bytes() == contents


def test_older_sessions_doctor_reports_an_index_from_a_newer_moxi(archive_key):
    db_path = archived.path()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(db_path)) as conn:
        conn.execute(f"PRAGMA user_version = {archived.SCHEMA + 1}")
    contents = db_path.read_bytes()

    index, walk = doctor._older_sessions_rows()

    assert index.state == walk.state == "warn"
    assert str(db_path) in index.detail
    assert said(index) == (
        "A newer Moxi wrote the index of older sessions, so this Moxi cannot list them",
        "Update Moxi to a version that can read the index", None)
    assert db_path.read_bytes() == contents


def test_readable_roots_are_ok(home):
    (home / ".claude" / "projects").mkdir(parents=True)
    CodexRollout(home / ".codex" / "sessions").write()
    db = OpenCodeDb(home / ".local" / "share" / "opencode")
    db.session()
    db.write()
    (home / ".grok" / "sessions").mkdir(parents=True)
    (home / ".pi" / "agent" / "sessions").mkdir(parents=True)
    (home / ".copilot" / "session-state").mkdir(parents=True)
    rows = by_name()
    assert {name: row.state for name, row in rows.items()} == {
        "claude": "ok", "codex": "ok", "opencode": "ok", "muse": "off",
        "grok": "ok", "antigravity": "off", "pi": "ok", "copilot": "ok", "chat": "off"}
    assert "nothing was imported" in rows["codex"].detail
    assert "read only" in rows["opencode"].detail


def test_a_codex_imports_file_that_parses_is_ok_and_one_that_does_not_warns(home):
    root = home / ".codex" / "sessions"
    root.mkdir(parents=True)
    write_imports(root, [THREAD])
    row = doctor.check("codex")
    assert row.state == "ok" and "lists 1 threads" in row.detail
    write_imports(root, text="{not json")
    row = doctor.check("codex")
    assert row.state == "warn" and row.detail.startswith("imports file unreadable")
    assert said(row) == (
        "Moxi cannot read Codex's list of imported threads, so it cannot tell which "
        "sessions were imported",
        "Look at the file the detail names: Codex writes it, and Moxi only reads it",
        None)


# --- what a later Codex writes -------------------------------------------------------------

#: A Codex version later than those sessions' mapping was checked against, made up.
LATER = "0.190.0"
#: 2026-11-02T10:00:00Z, the first made-up rollout's start.
DAY = 1793613600.0


def later_rollout(home, n=0, *, version=LATER, kinds=(), keys=None, start=None,
                  **kw) -> CodexRollout:
    """A thread under the home's Codex sessions root, `n` minutes after DAY unless `start`
    says when: one turn and one request, then a line of each of `kinds` and `keys` set on
    line 1."""
    r = CodexRollout(home / ".codex" / "sessions",
                     thread_id=f"0190c000-0000-7000-8000-0000000c0d{n:02x}",
                     cli_version=version, start=DAY + 60 * n if start is None else start,
                     meta_fields=keys, **kw)
    r.turn()
    r.request()
    for kind in kinds:
        r.line(kind, {"note": "made-up-content-7"})
    r.write()
    return r


def codex_row() -> doctor.Row:
    [row] = [r for r in doctor.rows() if r.name == "codex"]
    return row


def test_a_later_codex_with_an_unknown_line_kind_warns(home):
    later_rollout(home, kinds=["brand_new_kind"])
    row = codex_row()
    assert row.state == "warn"
    assert "nothing was imported" in row.detail
    assert f"Codex {LATER}" in row.detail and "line kinds brand_new_kind" in row.detail
    assert "line-1 keys" not in row.detail
    assert "cache reads such sessions as unknown" in row.detail
    assert "keep-warm and recycle on expiry" in row.detail
    assert said(row) == (
        "A newer Codex writes records this Moxi does not know, so the cache module "
        "leaves such sessions alone", UPDATE_FOR_CODEX, None)
    assert row.fix == UPDATE_FOR_CODEX


def test_a_later_codex_with_an_unknown_line_one_key_warns(home):
    later_rollout(home, keys={"brand_new_key": "made-up-value-9"})
    row = codex_row()
    assert row.state == "warn" and "line-1 keys brand_new_key" in row.detail
    assert "line kinds" not in row.detail


def test_both_and_three_sessions_give_one_row_naming_both(home):
    for n in range(3):
        later_rollout(home, n, kinds=["brand_new_kind"], start=DAY + 86400 * n,
                      keys={"brand_new_key": 1})
    later_rollout(home, 3, kinds=["event_msg"])     # no payload type: malformed, not counted
    rows = [r for r in doctor.rows() if r.name == "codex"]
    assert len(rows) == 1 and rows[0].state == "warn"
    assert "line kinds brand_new_kind; line-1 keys brand_new_key" in rows[0].detail


def test_at_most_five_names_are_listed(home):
    later_rollout(home, kinds=[f"kind_{n}" for n in range(7)])
    row = codex_row()
    assert "line kinds kind_0, kind_1, kind_2, kind_3, kind_4, and 2 more" in row.detail
    assert "kind_5" not in row.detail


def test_a_later_codex_whose_lines_are_all_known_is_ok(home):
    r = later_rollout(home, keys={"account_scoped": True,
                                  "creator_account_id": "acct-made-up-1"})
    r.additional_tools()
    r.line("retained_context", {"type": "verified_answer"})
    r.write()
    assert codex_row().state == "ok"


@pytest.mark.parametrize("version", ["0.153.0", "0.172.0", "0.150.0", "0.145.0"],
                         ids=["listed", "listed-newer", "older", "older-legacy"])
def test_a_listed_or_older_version_gives_no_warning(home, version):
    later_rollout(home, version=version, kinds=["brand_new_kind"],
                  keys={"brand_new_key": 1})
    assert codex_row().state == "ok"


def test_a_later_codexs_spawned_thread_is_ok(home):
    from moxi_sessions.testing import spawn_meta

    keys = {**spawn_meta("0190c000-0000-7000-8000-0000000c0dff", agent_path="/root/look"),
            "attached_thread": True, "forked_from_ordinal_exclusive": 4,
            "history_base": {"end_ordinal_exclusive": 3}, "memory_mode": "disabled",
            "dynamic_tools": [], "selected_capability_roots": [], "agent_role": "explorer"}
    later_rollout(home, keys=keys, kinds=["inter_agent_communication_metadata"])
    assert codex_row().state == "ok"


def test_the_newest_of_a_listed_version_is_ok_whatever_older_ones_hold(home):
    for n in range(3):
        later_rollout(home, n, kinds=["brand_new_kind"])
    later_rollout(home, 3, version="0.172.0")
    assert codex_row().state == "ok"


def test_only_the_newest_files_and_the_bound_are_read(home, monkeypatch):
    from moxi_sessions import codex

    # Seven of the later version: the newest five are looked at, the oldest holds the
    # unknown kind, and the newest holds one past the bound.
    later_rollout(home, 0, kinds=["kind_too_old"])
    for n in range(1, 6):
        later_rollout(home, n)
    newest = later_rollout(home, 6)
    newest.user("x" * (codex._NEWEST_READ_BYTES + 10))
    newest.line("kind_past_the_bound", {})
    newest.write()
    opened, read = [], []
    real_open = open

    class Counted:
        def __init__(self, fh):
            self.fh = fh

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self.fh.close()

        def read(self, size=-1):
            data = self.fh.read(size)
            read.append(len(data))
            return data

    def counting(path, *args, **kw):
        opened.append(path)
        return Counted(real_open(path, *args, **kw))

    monkeypatch.setattr(codex, "open", counting, raising=False)
    assert codex_row().state == "ok"
    assert len(opened) == 5 and newest.path in opened
    assert max(read) == codex._NEWEST_READ_BYTES and sum(read) <= 5 * max(read)


def test_a_compressed_newest_file_is_passed_over(home):
    later_rollout(home, 0, kinds=["brand_new_kind"])
    packed = later_rollout(home, 1, version="0.172.0").path
    packed.rename(packed.with_name(packed.name + ".zst"))
    row = codex_row()
    assert row.state == "warn" and "brand_new_kind" in row.detail


def test_a_line_that_does_not_decode_and_an_empty_file_raise_nothing(home):
    r = later_rollout(home, 0)
    r.add_raw("{not json")
    r.write()
    with r.path.open("ab") as fh:
        fh.write(b"\xff\xfe{\n")
    assert codex_row().state == "ok"
    empty = later_rollout(home, 1).path
    empty.write_bytes(b"")
    assert codex_row().state == "ok"


def test_an_odd_name_is_not_printed_and_no_line_content_is(home):
    later_rollout(home, version="0.190.0<b>", kinds=["kind<b>x", "plain_kind"],
                  keys={"key with spaces": "made-up-value-9"})
    row = codex_row()
    assert row.state == "warn"
    assert "a Codex version with an unusual name" in row.detail
    assert "line kinds one with an unusual name, plain_kind" in row.detail
    assert "line-1 keys one with an unusual name" in row.detail
    text = f"{row.detail} {row.fix}"
    assert "<b>" not in text and "key with spaces" not in text
    assert "made-up-content-7" not in text and "made-up-value-9" not in text


def test_the_imports_warning_still_shows_first(home):
    root = home / ".codex" / "sessions"
    later_rollout(home, kinds=["brand_new_kind"])
    write_imports(root, text="{not json")
    row = codex_row()
    assert row.state == "warn" and row.detail.startswith("imports file unreadable")
    assert "brand_new_kind" in row.detail
    assert said(row) == (
        "Codex's list of imported threads cannot be read, and a newer Codex writes "
        "records Moxi does not know",
        "Look at the file the detail names: Codex writes it, and Moxi only reads it. "
        f"{UPDATE_FOR_CODEX}", None)


def test_a_configured_root_that_is_missing_warns(home, own_config, tmp_path):
    write_config(own_config, f'[claude]\nprojects = {toml_string(tmp_path / "gone")}\n'
                             f'[codex]\nsessions = {toml_string(tmp_path / "gone2")}\n'
                             f'[opencode]\ndatabase = {toml_string(tmp_path / "gone.db")}\n'
                             f'[grok]\nsessions = {toml_string(tmp_path / "gone3")}\n'
                             f'[pi]\nroot = {toml_string(tmp_path / "gone4")}\n'
                             f'[copilot]\nsessions = {toml_string(tmp_path / "gone5")}\n')
    rows = by_name()
    assert {name: row.state for name, row in rows.items()} == {
        "claude": "warn", "codex": "warn", "opencode": "warn", "muse": "off",
        "grok": "warn", "antigravity": "off", "pi": "warn", "copilot": "warn", "chat": "off"}
    assert rows["claude"].detail == (f"claude.projects names {tmp_path / 'gone'}, "
                                     "which does not exist")
    assert "codex.sessions names" in rows["codex"].detail
    assert "opencode.database names" in rows["opencode"].detail
    assert "grok.sessions names" in rows["grok"].detail
    assert "pi.root names" in rows["pi"].detail
    assert said(rows["claude"]) == (
        "Sessions' settings name a folder for Claude Code that does not exist, so no "
        "Claude Code session is shown",
        "If that folder is on a drive that is not connected, connect the drive. If it "
        "has moved, set claude.projects in sessions' settings to the folder that holds "
        "them, or remove the setting so that Moxi looks where Claude Code keeps its "
        "sessions by default",
        None)
    assert said(rows["opencode"]) == (
        "Sessions' settings name a database for OpenCode that does not exist, so no "
        "OpenCode session is shown",
        "If that database is on a drive that is not connected, connect the drive. If it "
        "has moved, set opencode.database in sessions' settings to the database that holds "
        "them, or remove the setting so that Moxi looks where OpenCode keeps its "
        "sessions by default",
        None)
    assert "set pi.root in sessions' settings" in rows["pi"].fix_words
    assert {rows[name].fix_command for name in ("claude", "codex", "opencode", "grok",
                                                "pi", "copilot")} == {None}
    assert rows["claude"].fix == rows["claude"].fix_words


def test_a_root_that_is_not_a_dir_warns(home):
    path = home / ".claude" / "projects"
    path.parent.mkdir()
    path.write_text("")
    row = doctor.check("claude")
    assert row.state == "warn"
    assert f"{path} is not a directory" in row.detail
    assert said(row) == (
        "The place Claude Code should keep its sessions in is not a folder, so none is "
        "shown",
        f"Look at what is at {path}. Claude Code keeps its sessions in a folder there",
        None)


@pytest.mark.skipif(os.name != "posix" or os.geteuid() == 0,
                    reason="Windows has no POSIX modes to take a read away with, and "
                           "permission bits do not hold for root")
def test_a_root_that_cannot_be_listed_warns(home):
    root = home / ".claude" / "projects"
    root.mkdir(parents=True)
    os.chmod(root, 0)
    try:
        row = doctor.check("claude")
    finally:
        os.chmod(root, 0o755)
    assert row.state == "warn" and "cannot be listed" in row.detail
    assert said(row) == (
        "Moxi cannot list the folder Claude Code keeps its sessions in, so they are not "
        "shown", "Check that your account may read the path the detail names", None)


def test_chat_doctor_explains_upload_store_failures(home, own_config, monkeypatch):
    path = source.root("chat")
    path.parent.mkdir(parents=True)
    path.write_text("", encoding="utf-8")
    row = doctor.check("chat")
    assert (row.module, row.name, row.state) == ("sessions", "chat", "warn")
    assert row.detail == f"the chat upload store {path} is not a directory"
    assert said(row) == (
        "The place Moxi keeps uploaded chats in is not a folder, so none is shown",
        f"Look at what is at {path}. Moxi keeps uploaded chats in a folder there", None)

    path.unlink()
    path.mkdir()

    def denied(named):
        assert named == path
        raise PermissionError("access denied")

    access_words = "Check that your account may read the path the detail names"
    with monkeypatch.context() as patch:
        patch.setattr(doctor, "os", SimpleNamespace(stat=denied))
        row = doctor.check("chat")
    assert row.state == "warn"
    assert row.detail == f"the chat upload store {path} cannot be read: access denied"
    assert said(row) == (
        "Moxi cannot read the folder it keeps uploaded chats in, so they are not shown",
        access_words, None)

    with monkeypatch.context() as patch:
        patch.setattr(doctor, "os", SimpleNamespace(stat=os.stat, scandir=denied))
        row = doctor.check("chat")
    assert row.state == "warn"
    assert row.detail == f"the chat upload store {path} cannot be listed: access denied"
    assert said(row) == (
        "Moxi cannot list the folder it keeps uploaded chats in, so they are not shown",
        access_words, None)

    config = write_config(own_config, "[claude]\nunknown = 1\n")
    row = doctor.check("chat")
    assert row.state == "warn"
    assert "the chat upload store cannot be named: the config file cannot be read" in row.detail
    assert str(config) in row.detail
    assert said(row) == (
        "Sessions' settings cannot be read, so Moxi cannot tell where it keeps uploaded chats",
        CONFIG_WORDS, "moxi config sessions")


def test_an_opencode_database_without_the_columns_warns(home):
    path = home / ".local" / "share" / "opencode" / "opencode.db"
    path.parent.mkdir(parents=True)
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE session (id TEXT PRIMARY KEY)")
    conn.commit()
    conn.close()
    row = doctor.check("opencode")
    assert row.state == "warn" and "column" in row.detail
    assert said(row) == (
        "OpenCode's database is laid out in a way this Moxi does not know, so its "
        "sessions are not shown",
        "Update Moxi to its newest release, which may know what this OpenCode version "
        "writes", None)


def test_a_file_that_is_not_a_database_warns(home):
    path = home / ".local" / "share" / "opencode" / "opencode.db"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"this is not a database at all" * 100)
    row = doctor.check("opencode")
    assert row.state == "warn"
    assert said(row) == (
        "Moxi cannot read OpenCode's database, so OpenCode sessions are not shown",
        "Check that your account may read the path the detail names", None)


def test_shell_tails_reports_both_generations(home, monkeypatch, tmp_path):
    state = tmp_path / "state"
    monkeypatch.setenv("MOXI_SESSIONS_STATE_HOME", str(state))
    store = state / "sessions" / "shell-tails.jsonl"
    store.parent.mkdir(parents=True)
    store.write_bytes(b"x" * 1200)
    store.with_name(store.name + ".1").write_bytes(b"y" * 2300)
    row = doctor.shell_tails_row()
    assert (row.module, row.name, row.state) == ("sessions", "shell tails", "ok")
    assert row.detail == "3,500 bytes in shell-tails.jsonl and its older generation"


def test_a_config_file_that_cannot_be_read_warns_on_every_row(home, own_config):
    write_config(own_config, "[claude]\nunknown = 1\n")
    rows = list(doctor.rows())[:3]
    assert [r.state for r in rows] == ["warn"] * 3
    assert all("config file cannot be read" in r.detail for r in rows)
    assert [said(r) for r in rows] == [
        (f"Sessions' settings cannot be read, so Moxi cannot tell where {who} keeps its "
         "sessions", CONFIG_WORDS, "moxi config sessions")
        for who in ("Claude Code", "Codex", "OpenCode")]
    assert all(r.fix == f"{CONFIG_WORDS}. Run: moxi config sessions" for r in rows)
    index, walk = doctor._older_sessions_rows()
    assert said(index) == (
        "Sessions' settings cannot be read, so the index of older sessions cannot be "
        "checked", CONFIG_WORDS, "moxi config sessions")
    assert said(walk) == (
        "Sessions' settings cannot be read, so Moxi cannot tell which archive folders "
        "to walk", CONFIG_WORDS, "moxi config sessions")


def test_the_cut_list_row_counts_the_entries_that_no_longer_check_out(
        home, own_config, tmp_path, monkeypatch):
    from moxi_sessions import api
    from moxi_sessions.testing import ClaudeTranscript

    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    sessions = []
    for number in range(3):
        t = ClaudeTranscript(tmp_path / "claude" / "projects",
                             session_id=f"0190b000-0000-7000-8000-00000000d00{number}")
        t.user("one")
        t.assistant("two")
        sessions.append(t.write())
    cut = tmp_path / "cut-list.jsonl"
    api.make_cut_list(t.clock + 60, cut)
    write_config(own_config, f"cut_list = {toml_string(str(cut))}\n")

    row = doctor.cut_list_row()
    assert (row.name, row.state) == ("cut list", "ok")
    assert "each of the 3 files" in row.detail

    sessions[0].write_bytes(b"rewritten")
    sessions[1].unlink()
    row = doctor.cut_list_row()
    assert row.state == "warn"
    assert "2 of the 3 files" in row.detail and "1 changed, 1 gone" in row.detail
    assert said(row) == (
        "Files on the cut list changed or went away after the cut, so reads of them are "
        "refused",
        "Make a new cut list if those sessions should be read as they are now", None)
    assert [r for r in doctor.rows() if r.name == "cut list"] == [row]


def test_the_cut_list_row_warns_on_a_file_that_is_not_a_cut_list(home, own_config,
                                                                  tmp_path):
    named = tmp_path / "not-a-cut-list.jsonl"
    write_config(own_config, f"cut_list = {toml_string(str(named))}\n")
    row = doctor.cut_list_row()
    assert row.state == "warn"
    assert said(row) == (
        "The cut list set in sessions' settings cannot be read, so past sessions cannot "
        "be read",
        "Make that file readable, or set cut_list in sessions' settings to another cut "
        "list", None)
    named.write_text("{}\n", encoding="utf-8")
    row = doctor.cut_list_row()
    assert row.state == "warn" and "is not a cut list" in row.detail
    assert said(row) == (
        "The file set as the cut list in sessions' settings is not one, so past "
        "sessions cannot be read",
        "Set cut_list in sessions' settings to a file that "
        "moxi_sessions.api.make_cut_list wrote", None)
