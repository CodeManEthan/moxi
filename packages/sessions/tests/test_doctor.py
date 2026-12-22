"""sessions' doctor rows: one per harness root, then `retention`, `guard` and `cloud`."""

from __future__ import annotations

import os
import sqlite3

import pytest
from moxi_dev.testing import toml_string
from conftest import write_config

from moxi_sessions import doctor
from moxi_sessions.testing import CodexRollout, OpenCodeDb, write_imports

THREAD = "0190c000-0000-7000-8000-0000000c0de1"


@pytest.fixture
def home(tmp_path, monkeypatch):
    """A home of the test's own, holding no harness's root yet."""
    home = tmp_path / "own-home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    if os.name == "nt":
        monkeypatch.setenv("USERPROFILE", str(home))
    for name in ("CLAUDE_CONFIG_DIR", "CODEX_HOME", "XDG_DATA_HOME", "GROK_HOME",
                 "PI_CODING_AGENT_DIR", "PI_CODING_AGENT_SESSION_DIR"):
        monkeypatch.delenv(name, raising=False)
    return home


def by_name() -> dict[str, doctor.Row]:
    """The root rows by name, without the `cowork` row, the `archives` row (see
    `test_archives.py`), the `retention` row (see `test_retention.py`), the shell tails,
    the `uploads` row (see `test_upload_formats.py`), the `guard` row (see
    `test_guard.py`), the `cut list` row and the `cloud` row (see
    `test_cloud_doctor.py`)."""
    return {row.name: row for row in doctor.rows()
            if row.name not in ("cowork", "archives", "retention", "shell tails", "uploads",
                                "guard", "cut list", "cloud")}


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
        ("sessions", "pi", "off"),
        ("sessions", "cowork", "off"), ("sessions", "archives", "off"),
        ("sessions", "retention", "ok"),
        ("sessions", "shell tails", "off"),
        ("sessions", "uploads", "off"),
        ("sessions", "guard", "off"), ("sessions", "cut list", "off"),
        ("sessions", "cloud", "off")]
    assert str(home / ".claude" / "projects") in rows[0].detail


def test_readable_roots_are_ok(home):
    (home / ".claude" / "projects").mkdir(parents=True)
    CodexRollout(home / ".codex" / "sessions").write()
    db = OpenCodeDb(home / ".local" / "share" / "opencode")
    db.session()
    db.write()
    (home / ".grok" / "sessions").mkdir(parents=True)
    (home / ".pi" / "agent" / "sessions").mkdir(parents=True)
    rows = by_name()
    assert {name: row.state for name, row in rows.items()} == {
        "claude": "ok", "codex": "ok", "opencode": "ok", "muse": "off",
        "grok": "ok", "antigravity": "off", "pi": "ok"}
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


def test_a_configured_root_that_is_missing_warns(home, own_config, tmp_path):
    write_config(own_config, f'[claude]\nprojects = {toml_string(tmp_path / "gone")}\n'
                             f'[codex]\nsessions = {toml_string(tmp_path / "gone2")}\n'
                             f'[opencode]\ndatabase = {toml_string(tmp_path / "gone.db")}\n'
                             f'[grok]\nsessions = {toml_string(tmp_path / "gone3")}\n'
                             f'[pi]\nroot = {toml_string(tmp_path / "gone4")}\n')
    rows = by_name()
    assert {name: row.state for name, row in rows.items()} == {
        "claude": "warn", "codex": "warn", "opencode": "warn", "muse": "off",
        "grok": "warn", "antigravity": "off", "pi": "warn"}
    assert rows["claude"].detail == (f"claude.projects names {tmp_path / 'gone'}, "
                                     "which does not exist")
    assert "codex.sessions names" in rows["codex"].detail
    assert "opencode.database names" in rows["opencode"].detail
    assert "grok.sessions names" in rows["grok"].detail
    assert "pi.root names" in rows["pi"].detail


def test_a_root_that_is_not_a_dir_warns(home):
    (home / ".claude").mkdir()
    (home / ".claude" / "projects").write_text("")
    row = doctor.check("claude")
    assert row.state == "warn" and "not a directory" in row.detail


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


def test_an_opencode_database_without_the_columns_warns(home):
    path = home / ".local" / "share" / "opencode" / "opencode.db"
    path.parent.mkdir(parents=True)
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE session (id TEXT PRIMARY KEY)")
    conn.commit()
    conn.close()
    row = doctor.check("opencode")
    assert row.state == "warn" and "column" in row.detail


def test_a_file_that_is_not_a_database_warns(home):
    path = home / ".local" / "share" / "opencode" / "opencode.db"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"this is not a database at all" * 100)
    assert doctor.check("opencode").state == "warn"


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
    assert all(r.fix == "moxi config sessions" for r in rows)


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
    assert [r for r in doctor.rows() if r.name == "cut list"] == [row]


def test_the_cut_list_row_warns_on_a_file_that_is_not_a_cut_list(home, own_config,
                                                                  tmp_path):
    named = tmp_path / "not-a-cut-list.jsonl"
    write_config(own_config, f"cut_list = {toml_string(str(named))}\n")
    assert doctor.cut_list_row().state == "warn"
    named.write_text("{}\n", encoding="utf-8")
    row = doctor.cut_list_row()
    assert row.state == "warn" and "is not a cut list" in row.detail
