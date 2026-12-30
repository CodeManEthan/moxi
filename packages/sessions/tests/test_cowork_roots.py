"""Ordered harness roots, Cowork discovery, shadowing, session_of, local folder lists,
CLI root/list/read held_in, doctor cowork row, setup line, and interface 8."""

from __future__ import annotations

import builtins
import json
import os
import sys
from pathlib import Path

import pytest
from conftest import write_config

from moxi_sessions import api, catalog, cli, cowork, doctor, find, module, setup, source
from moxi_sessions.shape import CLAUDE, OPENCODE
from moxi_sessions.source import ARCHIVE, COWORK, HELD_IN, LIVE, HarnessRoot, roots
from moxi_sessions.testing import ClaudeTranscript, CoworkAudit

SID_LIVE = "0190b000-0000-7000-8000-000000001001"
SID_CW_TRANS = "0190b000-0000-7000-8000-000000001002"
SID_CW_AUDIT = "0190b000-0000-7000-8000-000000001003"
SID_CW_DITTO = "0190b000-0000-7000-8000-000000001004"
SID_CW_EXTRA = "0190b000-0000-7000-8000-000000001005"
SID_ARCHIVE = "0190b000-0000-7000-8000-000000001006"


def _make_cowork_root(desktop_dir: Path) -> Path:
    cw_root = desktop_dir / cowork.COWORK_SESSIONS_DIR
    cw_root.mkdir(parents=True, exist_ok=True)
    return cw_root


@pytest.fixture
def env_dirs(tmp_path, monkeypatch, own_config):
    home = tmp_path / "own-home"
    home.mkdir()
    claude_home = home / ".claude"
    codex_home = home / ".codex"
    xdg_config = home / ".config"
    xdg_data = home / ".local" / "share"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(xdg_config))
    monkeypatch.setenv("XDG_DATA_HOME", str(xdg_data))
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    monkeypatch.delenv("CODEX_HOME", raising=False)
    # The home and Claude Desktop's folder are where the product looks on each system: on
    # Windows the home is USERPROFILE and the folder is under the roaming folder the core
    # gives (its override); on macOS the folder is under Library.
    desktop = xdg_config / "Claude"
    if sys.platform == "win32":
        monkeypatch.setenv("USERPROFILE", str(home))
        monkeypatch.setenv("WIN_PD_OVERRIDE_APPDATA", str(xdg_config))
        monkeypatch.setenv("WIN_PD_OVERRIDE_LOCAL_APPDATA", str(home / "AppData" / "Local"))
    elif sys.platform == "darwin":
        desktop = home / "Library" / "Application Support" / "Claude"
    catalog.reset()
    try:
        yield {
            "home": home,
            "claude_projects": claude_home / "projects",
            "codex_sessions": codex_home / "sessions",
            "opencode_db": xdg_data / "opencode" / "opencode.db",
            "desktop": desktop,
            "config": own_config,
            "tmp": tmp_path,
        }
    finally:
        catalog.reset()


def test_per_system_desktop_dirs_from_fake_environments(tmp_path):
    linux = cowork.desktop_dirs({"HOME": "/home/alex"}, system="linux")
    assert linux == (Path("/home/alex/.config/Claude"), Path("/home/alex/.config/Claude-3p"))
    linux_xdg = cowork.desktop_dirs({"HOME": "/home/alex", "XDG_CONFIG_HOME": "/xdg"},
                                    system="linux")
    assert linux_xdg == (Path("/xdg/Claude"), Path("/xdg/Claude-3p"))

    mac = cowork.desktop_dirs({"HOME": "/Users/alex"}, system="darwin")
    assert mac == (Path("/Users/alex/Library/Application Support/Claude"),
                   Path("/Users/alex/Library/Application Support/Claude-3p"))

    # Windows: the roaming folder, the Store-build glob under the local folder's
    # Packages\Claude_*, and the local folder's Claude-3p
    local = tmp_path / "Local"
    roaming = tmp_path / "Roaming"
    pkg_a = local / "Packages" / "Claude_pubA"
    pkg_b = local / "Packages" / "Claude_pubB"
    other = local / "Packages" / "Other_pub"
    for p in (pkg_a, pkg_b, other):
        p.mkdir(parents=True)
    win = cowork.desktop_dirs({"WIN_PD_OVERRIDE_APPDATA": str(roaming),
                               "WIN_PD_OVERRIDE_LOCAL_APPDATA": str(local)},
                              system="win32")
    assert win == (
        roaming / "Claude",
        pkg_a / "LocalCache" / "Roaming" / "Claude",
        pkg_b / "LocalCache" / "Roaming" / "Claude",
        local / "Claude-3p",
    )


def test_windows_desktop_dirs_come_from_the_core_not_the_variables(tmp_path,
                                                                  monkeypatch):
    from moxi import paths as moxi_paths

    roaming, local = tmp_path / "Shell" / "Roaming", tmp_path / "Shell" / "Local"
    monkeypatch.setattr(moxi_paths, "windows_dirs",
                        lambda env=None: (str(roaming), str(local)))
    given = {"APPDATA": str(tmp_path / "elsewhere"),
             "LOCALAPPDATA": str(tmp_path / "elsewhere-local")}

    assert cowork.desktop_dirs(given, system="win32") == (roaming / "Claude",
                                                           local / "Claude-3p")

    def no_shell_dirs(env=None):
        raise OSError("the shell gives no folders")

    monkeypatch.setattr(moxi_paths, "windows_dirs", no_shell_dirs)
    assert cowork.desktop_dirs(given, system="win32") == ()


def test_a_tilde_is_never_this_process_home(monkeypatch):
    from moxi import paths as moxi_paths

    def no_home(env=None):
        raise LookupError("nothing places the home folder")

    monkeypatch.setattr(moxi_paths, "home", no_home)
    assert cowork.desktop_dirs({"XDG_CONFIG_HOME": "~/cfg"}, system="linux") == ()


def test_cowork_disabled_by_default_touches_nothing(env_dirs, monkeypatch):
    cw_root = _make_cowork_root(env_dirs["desktop"])
    audit = CoworkAudit(cw_root, session_id=SID_CW_AUDIT)
    audit.init()
    audit.user("should not be read")
    audit.write()

    assert cowork.cowork_dirs() == ()
    assert [r.held_in for r in roots(CLAUDE)] == [LIVE]
    assert find.find(CLAUDE, SID_CW_AUDIT).found is False
    assert doctor.cowork_row().state == "off"
    assert "cowork.enabled" in module.QUESTIONS


def test_cowork_desktop_dirs_replaces_table(env_dirs):
    # Default Desktop folder exists, but custom cowork.desktop_dirs replaces it.
    _make_cowork_root(env_dirs["desktop"])
    custom = env_dirs["tmp"] / "custom-desktop"
    custom_cw = _make_cowork_root(custom)
    write_config(env_dirs["config"],
                 f"[cowork]\nenabled = true\ndesktop_dirs = [{json.dumps(str(custom))}]\n")
    assert cowork.cowork_dirs() == (custom_cw,)
    assert roots(CLAUDE) == (
        HarnessRoot(env_dirs["claude_projects"], LIVE),
        HarnessRoot(custom_cw, COWORK),
    )


def test_a_root_handed_in_is_compared_by_its_text_never_resolved(env_dirs, monkeypatch):
    real_desktop = env_dirs["tmp"] / "real-desktop"
    real_cw = _make_cowork_root(real_desktop)
    env_dirs["desktop"].parent.mkdir(parents=True, exist_ok=True)
    env_dirs["desktop"].symlink_to(real_desktop)
    write_config(env_dirs["config"], "[cowork]\nenabled = true\n")
    off_config = env_dirs["tmp"] / "an-archive-taken-off-config"
    resolved = []
    real_realpath = os.path.realpath

    def spy_realpath(path, *args, **kwargs):
        resolved.append(os.fspath(path))
        return real_realpath(path, *args, **kwargs)

    monkeypatch.setattr(os.path, "realpath", spy_realpath)

    assert source.root_kind(CLAUDE, off_config) == LIVE
    assert source.root_kind(CLAUDE, real_cw) == COWORK
    assert str(off_config) not in resolved
    assert str(real_cw) not in resolved


def test_roots_order_and_shadowing_across_live_cowork_and_archive(env_dirs):
    live_root = env_dirs["claude_projects"]
    cw_root = _make_cowork_root(env_dirs["desktop"])
    archive_root = env_dirs["tmp"] / "archive"
    archive_root.mkdir()
    write_config(env_dirs["config"],
                 f"[claude]\narchives = [{json.dumps(str(archive_root))}]\n"
                 "[cowork]\nenabled = true\n")

    # Same session in live, cowork, and archive -> live wins.
    t_live = ClaudeTranscript(live_root, session_id=SID_LIVE, cwd="/work/live")
    t_live.user("live copy", origin="human")
    t_live.write()
    t_cw_dup = ClaudeTranscript(
        cw_root / "org" / "user" / "local_dup" / ".claude" / "projects",
        session_id=SID_LIVE, cwd="/sessions/vm/mnt/outputs",
    )
    t_cw_dup.user("cowork dup", origin="human")
    t_cw_dup.write()
    t_arch_dup = ClaudeTranscript(archive_root, session_id=SID_LIVE, cwd="/work/arch")
    t_arch_dup.user("archive dup", origin="human")
    t_arch_dup.write()

    # Session in cowork and archive -> cowork wins.
    t_cw = ClaudeTranscript(
        cw_root / "org" / "user" / "local_cw1" / ".claude" / "projects",
        session_id=SID_CW_TRANS, cwd="/sessions/vm/mnt/outputs",
    )
    t_cw.user("cowork transcript", origin="human")
    t_cw.assistant("cowork answer")
    t_cw.write()
    t_arch_cw = ClaudeTranscript(archive_root, session_id=SID_CW_TRANS, cwd="/work/arch")
    t_arch_cw.user("archive older", origin="human")
    t_arch_cw.write()

    # Session in archive only -> reached only with include_archives=True.
    t_arch = ClaudeTranscript(archive_root, session_id=SID_ARCHIVE, cwd="/work/arch")
    t_arch.user("archive only", origin="human")
    t_arch.write()

    # roots() order
    assert roots(CLAUDE) == (
        HarnessRoot(live_root, LIVE),
        HarnessRoot(cw_root, COWORK),
        HarnessRoot(archive_root, ARCHIVE),
    )

    # find() without include_archives asks live + cowork, never archive
    f_live = find.find(CLAUDE, SID_LIVE)
    assert f_live.found and f_live.held_in == LIVE
    f_cw = find.find(CLAUDE, SID_CW_TRANS)
    assert f_cw.found and f_cw.held_in == COWORK
    f_arch_off = find.find(CLAUDE, SID_ARCHIVE)
    assert not f_arch_off.found
    assert [p.held_in for p in f_arch_off.probes] == [LIVE, COWORK]
    f_arch_on = find.find(CLAUDE, SID_ARCHIVE, include_archives=True)
    assert f_arch_on.found and f_arch_on.held_in == ARCHIVE

    # corpus() lists all three in order with held_in and shadowing
    listings = find.corpus(CLAUDE, heads=False)
    assert [(lst.held_in, lst.is_archive) for lst in listings] == [
        (LIVE, False), (COWORK, False), (ARCHIVE, True),
    ]
    assert [e.source.session_id for e in listings[0]] == [SID_LIVE]
    assert [e.source.session_id for e in listings[1]] == [SID_CW_TRANS]
    assert listings[1].shadowed == 1
    assert [e.source.session_id for e in listings[2]] == [SID_ARCHIVE]
    assert listings[2].shadowed == 2

    # Lists read live + cowork, not archive; no resume for cowork; non-local folders omitted
    answer = api.sessions_list()
    rows = [r for g in answer["groups"] for r in g.get("rows", ())]
    by_id = {r["session"]: r for r in rows}
    assert set(by_id) == {SID_LIVE, SID_CW_TRANS}
    assert by_id[SID_LIVE]["held_in"] == LIVE
    assert by_id[SID_CW_TRANS]["held_in"] == COWORK

    opened_live = api.session_opened(harness=CLAUDE, session=SID_LIVE)
    opened_cw = api.session_opened(harness=CLAUDE, session=SID_CW_TRANS)
    assert opened_live["resume"] is not None
    assert opened_cw["resume"] is None and opened_cw["held_in"] == COWORK

    # session_dirs omits non-existent Cowork VM folder (/sessions/vm/mnt/outputs)
    dirs = api.session_dirs()["folders"]
    dir_paths = [d["folder"] for d in dirs]
    assert "/work/live" in dir_paths
    assert "/sessions/vm/mnt/outputs" not in dir_paths

    # session_facts includes held_in
    facts = api.session_facts([(CLAUDE, SID_LIVE), (CLAUDE, SID_CW_TRANS)])
    assert {s["session"]: s["held_in"] for s in facts["sessions"]} == {
        SID_LIVE: LIVE, SID_CW_TRANS: COWORK,
    }


def test_cowork_walk_transcript_vs_audit_and_never_touches_metadata_or_outputs(
        env_dirs, monkeypatch):
    cw_root = _make_cowork_root(env_dirs["desktop"])
    write_config(env_dirs["config"], "[cowork]\nenabled = true\n")

    # 1. Depth 3: both transcript and audit.jsonl with SAME session id -> transcript wins
    s1_dir = cw_root / "org-1" / "user-1" / "local_both_same"
    t1 = ClaudeTranscript(s1_dir / ".claude" / "projects", session_id=SID_CW_TRANS,
                          cwd="/sessions/vm/mnt/outputs")
    t1.user("from transcript", origin="human")
    t1.assistant("transcript reply")
    t1.write()
    a1 = CoworkAudit(cw_root, session_id=SID_CW_TRANS, local_dir="local_both_same")
    a1.init()
    a1.user("from audit")
    a1.write()
    # Metadata, outputs, uploads, skills-plugin
    meta_file = cw_root / "org-1" / "user-1" / "local_both_same.json"
    meta_file.write_text('{"emailAddress": "secret@example.com", "title": "private"}')
    (s1_dir / "outputs").mkdir(parents=True)
    (s1_dir / "outputs" / "secret.txt").write_text("user output")
    (s1_dir / "uploads").mkdir(parents=True)
    (s1_dir / "uploads" / "upload.pdf").write_text("user upload")
    plugin = cw_root / "skills-plugin" / "u" / "o"
    plugin.mkdir(parents=True)
    (plugin / "plugin.json").write_text("{}")

    # 2. Depth 3: audit.jsonl only
    a2 = CoworkAudit(cw_root, session_id=SID_CW_AUDIT, local_dir="local_audit_only")
    a2.init()
    a2.user("audit only prompt")
    a2.assistant("audit only reply")
    a2.write()

    # 3. Depth 4: agent/local_ditto_* with BOTH transcript and audit naming DIFFERENT ids
    s3_dir = cw_root / "org-1" / "user-1" / "agent" / "local_ditto_user1"
    t3 = ClaudeTranscript(s3_dir / ".claude" / "projects", session_id=SID_CW_DITTO,
                          cwd="/sessions/vm/mnt/outputs")
    t3.user("ditto transcript", origin="human")
    t3.write()
    a3 = CoworkAudit(cw_root, session_id=SID_CW_EXTRA, local_dir="local_ditto_user1",
                     sub_path=("org-1", "user-1", "agent"))
    a3.init()
    a3.user("ditto extra audit")
    a3.write()

    # 4. Depth 3: audit.jsonl with no system/init in 1 MiB -> unreadable
    bad_dir = cw_root / "org-1" / "user-1" / "local_no_init"
    bad_dir.mkdir(parents=True)
    (bad_dir / "audit.jsonl").write_text('{"type":"user","uuid":"u1"}\n')

    # Guard against touching metadata, outputs, uploads
    real_open = builtins.open
    real_scandir = os.scandir

    def checked_open(path, *args, **kw):
        if isinstance(path, (str, bytes, os.PathLike)):
            text = os.fspath(path)
            if isinstance(text, bytes):
                text = text.decode("utf-8", "replace")
            if str(cw_root) in text:
                assert not text.endswith(".json") or "meta.json" in text, f"opened metadata: {text}"
                assert "/outputs" not in text and "/uploads" not in text, f"opened private dir: {text}"
        return real_open(path, *args, **kw)

    def checked_scandir(path="."):
        if isinstance(path, (str, bytes, os.PathLike)):
            text = os.fspath(path)
            if isinstance(text, bytes):
                text = text.decode("utf-8", "replace")
            assert "/outputs" not in text and "/uploads" not in text, f"listed private dir: {text}"
        return real_scandir(path)

    monkeypatch.setattr(builtins, "open", checked_open)
    monkeypatch.setattr(os, "scandir", checked_scandir)

    listing = find.sources(CLAUDE, root=cw_root, heads=True)
    assert listing.ok and listing.held_in == COWORK
    mains = {e.source.session_id: e.source for e in listing if e.kind == "main"}
    assert set(mains) == {SID_CW_TRANS, SID_CW_AUDIT, SID_CW_DITTO, SID_CW_EXTRA}
    # SID_CW_TRANS came from its transcript, not its audit log
    assert not cowork.is_audit_source(mains[SID_CW_TRANS])
    # SID_CW_AUDIT and SID_CW_EXTRA came from audit logs
    assert cowork.is_audit_source(mains[SID_CW_AUDIT])
    assert cowork.is_audit_source(mains[SID_CW_EXTRA])
    # The audit log with no system/init was listed as unreadable
    assert any("local_no_init/audit.jsonl" in rel for rel, _ in listing.unreadable)

    # find(..., root=cw_root) reads by Cowork kind
    f1 = find.find(CLAUDE, SID_CW_TRANS, root=cw_root)
    assert f1.found and f1.held_in == COWORK and not cowork.is_audit_source(f1.hits[0].source)
    f2 = find.find(CLAUDE, SID_CW_AUDIT, root=cw_root)
    assert f2.found and f2.held_in == COWORK and cowork.is_audit_source(f2.hits[0].source)

    # session_of reads Cowork transcripts by text, audit logs by head, and plain roots as plain
    assert find.session_of(CLAUDE, cw_root, mains[SID_CW_TRANS].path) == SID_CW_TRANS
    assert find.session_of(CLAUDE, cw_root, mains[SID_CW_AUDIT].path) == SID_CW_AUDIT
    assert find.session_of(CLAUDE, cw_root, bad_dir / "audit.jsonl") is None
    assert find.session_of(CLAUDE, cw_root, cw_root / "org-1") is None
    unknown_root = env_dirs["tmp"] / "plain"
    assert find.session_of(CLAUDE, unknown_root,
                           unknown_root / "proj" / f"{SID_LIVE}.jsonl") == SID_LIVE
    assert find.session_of(OPENCODE, env_dirs["opencode_db"], env_dirs["opencode_db"]) is None


def test_doctor_setup_cli_root_list_and_read_json_for_cowork(env_dirs, capsys):
    cw_root = _make_cowork_root(env_dirs["desktop"])
    write_config(env_dirs["config"], "[cowork]\nenabled = true\n")

    t = ClaudeTranscript(
        cw_root / "org" / "user" / "local_t1" / ".claude" / "projects",
        session_id=SID_CW_TRANS, cwd="/sessions/vm/mnt/outputs",
    )
    t.user("cowork prompt", origin="human")
    t.assistant("cowork reply")
    t.write()

    a = CoworkAudit(cw_root, session_id=SID_CW_AUDIT, local_dir="local_a1")
    a.init()
    a.user("audit prompt")
    a.assistant("audit reply")
    a.write()

    # doctor cowork row ok with counts
    row = doctor.cowork_row()
    assert row.state == "ok"
    assert "2 sessions" in row.detail
    assert "1 from transcript" in row.detail
    assert "1 from audit log" in row.detail

    # setup line mentions memory's ingest timer command
    assert setup.setup() == 0
    setup_out = capsys.readouterr().out
    assert "moxi config set memory ingest.timer.enabled true" in setup_out

    # moxi sessions root prints cowork root with counts
    assert cli.main(["root"]) == 0
    root_out = capsys.readouterr().out
    assert "cowork:" in root_out and "1 from transcript" in root_out and "1 from audit log" in root_out

    # moxi sessions list prints cowork mark, --json carries held_in
    assert cli.main(["list"]) == 0
    list_out = capsys.readouterr().out
    assert "cowork" in list_out
    assert cli.main(["list", "--json"]) == 0
    list_data = json.loads(capsys.readouterr().out)
    assert len(list_data["rows"]) == 2
    assert all(r["held_in"] == COWORK for r in list_data["rows"])

    # moxi sessions read --json carries held_in on header
    assert cli.main(["read", SID_CW_AUDIT, "--json"]) == 0
    read_data = json.loads(capsys.readouterr().out)
    assert read_data["header"]["held_in"] == COWORK

    # unreadable audit log makes doctor cowork row warn
    bad = cw_root / "org" / "user" / "local_bad"
    bad.mkdir(parents=True)
    (bad / "audit.jsonl").write_text('{"type":"user"}\n')
    warn_row = doctor.cowork_row()
    assert warn_row.state == "warn" and "1 unreadable" in warn_row.detail
    assert (warn_row.problem, warn_row.fix_words, warn_row.fix_command) == (
        "Some of Claude Desktop's Cowork sessions cannot be read, so they are not shown",
        None, None)
    assert warn_row.fix is None


def test_doctor_cowork_reports_both_faults_across_roots(env_dirs):
    blocked_dir = env_dirs["desktop"]
    blocked = blocked_dir / cowork.COWORK_SESSIONS_DIR
    blocked_dir.mkdir(parents=True)
    blocked.write_text("")
    other_dir = env_dirs["tmp"] / "desktop"
    other = _make_cowork_root(other_dir)
    audit = other / "org" / "user" / "local_bad" / "audit.jsonl"
    audit.parent.mkdir(parents=True)
    audit.write_text('{"type":"user"}\n')
    desktop_dirs = json.dumps([str(blocked_dir), str(other_dir)])
    write_config(env_dirs["config"], f"[cowork]\nenabled = true\ndesktop_dirs = {desktop_dirs}\n")

    row = doctor.cowork_row()

    assert row.state == "warn"
    assert f"{blocked} (unreadable:" in row.detail
    assert f"{other} (0 sessions: 0 from transcript, 0 from audit log, 1 unreadable)" in row.detail
    assert (row.problem, row.fix_words, row.fix_command) == (
        "Moxi could not list some Cowork folders or read some sessions in the folders "
        "it listed",
        "Check that your account can list each Cowork folder marked unreadable. "
        "Check the folders with unreadable sessions for files your account cannot read "
        "or incomplete audit logs",
        None)


def test_doctor_cowork_warns_when_enabled_and_no_desktop_dir_exists(env_dirs):
    write_config(env_dirs["config"], "[cowork]\nenabled = true\n")
    row = doctor.cowork_row()
    assert row.state == "warn"
    assert "cowork.desktop_dirs" in row.detail
    assert (row.problem, row.fix_words, row.fix_command) == (
        "Reading Cowork sessions is on, but Moxi found no Claude Desktop folder that "
        "holds any",
        "If Claude Desktop keeps its files elsewhere, name that folder with moxi config "
        "set sessions cowork.desktop_dirs '[\"/path/to/Claude\"]', putting the folder in "
        "place of /path/to/Claude", None)


def test_interface_8_exports():
    for name in ("roots", "HarnessRoot", "cowork_dirs", "session_of",
                 "LIVE", "COWORK", "CLOUD", "UPLOADED", "ARCHIVE", "HELD_IN"):
        assert name in api.__all__
        assert hasattr(api, name)
    assert set(HELD_IN) == {LIVE, COWORK, "cloud", "uploaded", ARCHIVE, "cut"}
