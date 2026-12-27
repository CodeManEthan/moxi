"""memory with Cowork roots: folder records with held_in, session_of, audit-borne
subagent source keys and independent cursors, live-root-only rules, no project label for
Cowork, held_in on search hits and CLI/connector output, and memory's timer install
question."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from moxi.config import Schema
from moxi.paths import Layout
from moxi_sessions import api as sessions_api

from moxi_memory import cli, doctor, index, ingest, links, module, roots, search

ClaudeTranscript = sessions_api.testing.ClaudeTranscript
CoworkAudit = sessions_api.testing.CoworkAudit


SID_LIVE = "0190b000-0000-7000-8000-00000000a001"
SID_CW_TRANS = "0190b000-0000-7000-8000-00000000a002"
SID_CW_AUDIT = "0190b000-0000-7000-8000-00000000a003"


def _write_config(mod: str, text: str) -> Path:
    path = Layout(mod).config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def _walk(**kw):
    return ingest.run("walk", launcher=links.Link(links.NONE), then=lambda args: None, **kw)


@pytest.fixture
def cowork_env(tmp_path, monkeypatch):
    home = tmp_path / "h"
    home.mkdir()
    xdg_config = home / ".config"
    # Claude Desktop's folder is where the product looks for it: under the XDG config
    # folder on Linux, under Library on macOS, and under the roaming app data folder on
    # Windows, which the test puts at the home folder itself to keep paths short of 260
    # characters.
    desktop = xdg_config / "Claude"
    if sys.platform == "darwin":
        desktop = home / "Library" / "Application Support" / "Claude"
    if sys.platform == "win32":
        desktop = home / "Claude"
        monkeypatch.setenv("WIN_PD_OVERRIDE_APPDATA", str(home))
        monkeypatch.setenv("WIN_PD_OVERRIDE_LOCAL_APPDATA", str(home / "local"))
    cw_root = desktop / "local-agent-mode-sessions"
    cw_root.mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(xdg_config))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(home / ".claude"))
    _write_config("sessions", "[cowork]\nenabled = true\n")
    _write_config("memory", 'harnesses = ["claude"]\n[index]\ninclude_subagents = true\n')
    return {
        "home": home,
        "live": home / ".claude" / "projects",
        "cowork": cw_root,
    }


def test_cowork_sessions_indexed_marked_held_in_and_unlabelled(cowork_env, capsys):
    # Live session gets a project label and held_in='live'
    t_live = ClaudeTranscript(cowork_env["live"], session_id=SID_LIVE, cwd="/work/alpha-proj")
    t_live.user("live alpha lantern query", origin="human", uuid="u-live-1")
    t_live.assistant("live alpha reply")
    t_live.write()

    # Cowork transcript session gets NO project label and held_in='cowork'
    t_cw = ClaudeTranscript(
        cowork_env["cowork"] / "org" / "user" / "local_trans" / ".claude" / "projects",
        session_id=SID_CW_TRANS, cwd="/sessions/vm/mnt/outputs",
    )
    t_cw.user("cowork transcript lantern query", origin="human", uuid="u-cw-trans-1")
    t_cw.assistant("cowork transcript reply")
    t_cw.write()

    # Cowork audit-only session gets NO project label and held_in='cowork'
    a_cw = CoworkAudit(cowork_env["cowork"], session_id=SID_CW_AUDIT, local_dir="local_audit")
    a_cw.init(cwd="/sessions/vm/mnt/outputs")
    a_cw.user("cowork audit lantern query")
    a_cw.assistant("cowork audit reply")
    a_cw.write()

    report = _walk()
    assert report.unreadable == 0

    # Folder records carry held_in ('live' and 'cowork')
    with index.open_read() as reader:
        recs = roots.read(reader.conn, "claude")
    assert [(r.path, r.held_in, r.is_archive, r.answered) for r in recs] == [
        (str(cowork_env["live"]), "live", False, True),
        (str(cowork_env["cowork"]), "cowork", False, True),
    ]

    # doctor folders row mentions both roots with their kinds
    roots_row = {r.name: r for r in doctor.rows()}["folders"]
    assert roots_row.state == "ok"
    assert "claude live" in roots_row.detail and "claude cowork" in roots_row.detail

    # Search hits carry held_in, Cowork hits have no project label
    res = search.search("lantern", limit=10)
    by_sid = {h.session_id: h for h in res.hits}
    assert set(by_sid) == {SID_LIVE, SID_CW_TRANS, SID_CW_AUDIT}
    assert by_sid[SID_LIVE].held_in == "live" and by_sid[SID_LIVE].project == "alpha-proj"
    assert by_sid[SID_CW_TRANS].held_in == "cowork" and by_sid[SID_CW_TRANS].project is None
    assert by_sid[SID_CW_AUDIT].held_in == "cowork" and by_sid[SID_CW_AUDIT].project is None

    # CLI text output shows 'claude cowork' beside Cowork hits; --json carries held_in
    assert cli.main(["search", "lantern"]) == 0
    assert "claude cowork" in capsys.readouterr().out

    assert cli.main(["search", "lantern", "--json"]) == 0
    hits = json.loads(capsys.readouterr().out)["hits"]
    assert {h["session_id"]: h["held_in"] for h in hits} == {
        SID_LIVE: "live", SID_CW_TRANS: "cowork", SID_CW_AUDIT: "cowork",
    }


def test_two_subagents_of_one_audit_log_keep_separate_keys_and_cursors(cowork_env):
    a = CoworkAudit(cowork_env["cowork"], session_id=SID_CW_AUDIT, local_dir="local_subs")
    a.init()
    a.user("delegate work")
    call_a, call_b = a.assistant(
        "running both",
        tool_uses=[("Agent", {"prompt": "first"}), ("Agent", {"prompt": "second"})],
    )
    a.user("quartzalpha subagent prompt", uuid="u-sub-a-1", parent_tool_use_id=call_a)
    a.assistant("quartzalpha subagent reply", uuid="u-sub-a-2", parent_tool_use_id=call_a)
    a.user("quartzbeta subagent prompt", uuid="u-sub-b-1", parent_tool_use_id=call_b)
    a.assistant("quartzbeta subagent reply", uuid="u-sub-b-2", parent_tool_use_id=call_b)
    a.tool_result(call_a, "done a")
    a.tool_result(call_b, "done b")
    a.assistant("finished both")
    audit_path = a.write()

    _walk()

    key_a = f"{audit_path}#{call_a}"
    key_b = f"{audit_path}#{call_b}"
    assert ingest._is_subagent_key("claude", key_a)
    assert ingest._is_subagent_key("claude", key_b)
    assert not ingest._is_subagent_key("claude", str(audit_path))
    assert ingest._lookup("claude", str(cowork_env["cowork"]), key_a) == SID_CW_AUDIT
    assert not ingest.is_gone("claude", key_a)

    with index.open_read() as reader:
        source_keys = {r[0] for r in reader.conn.execute(
            "SELECT source FROM sources WHERE harness = 'claude'")}
    assert {str(audit_path), key_a, key_b} <= source_keys

    # Both subagents' rows were indexed independently
    hits_a = search.search("quartzalpha", subagents=True).hits
    hits_b = search.search("quartzbeta", subagents=True).hits
    assert any(h.agent_id == call_a and h.held_in == "cowork" for h in hits_a)
    assert any(h.agent_id == call_b and h.held_in == "cowork" for h in hits_b)

    # Removing audit.jsonl marks the subagent key gone
    audit_path.unlink()
    assert ingest.is_gone("claude", key_a)


def test_failed_cowork_read_retries_by_session_of_and_keeps_since(cowork_env, monkeypatch):
    a = CoworkAudit(cowork_env["cowork"], session_id=SID_CW_AUDIT, local_dir="local_retry")
    a.init()
    a.user("retryable cowork cobalt word")
    a.assistant("cobalt reply")
    audit_path = a.write()

    # Make the first walk fail on records_since for audit_path
    real_records_since = sessions_api.records_since
    fail_once = {"flag": True}

    def flaky(item, cursor=None, **kw):
        src = item if isinstance(item, sessions_api.Source) else item.source
        if fail_once["flag"] and str(src.path) == str(audit_path):
            fail_once["flag"] = False
            raise sessions_api.Unreadable("transient failure")
        return real_records_since(item, cursor, **kw)

    monkeypatch.setattr(sessions_api, "records_since", flaky)
    _walk()

    with index.open_read() as reader:
        recs = roots.read(reader.conn, "claude")
    cw_rec = next(r for r in recs if r.held_in == "cowork")
    assert not cw_rec.answered and str(audit_path) in cw_rec.retry
    assert cw_rec.last_walk_at is not None

    # Second walk keeps _since for the Cowork root (because session_of names SID_CW_AUDIT)
    # and retries the session cleanly.
    _walk()
    with index.open_read() as reader:
        recs2 = roots.read(reader.conn, "claude")
    cw_rec2 = next(r for r in recs2 if r.held_in == "cowork")
    assert cw_rec2.answered
    hits = search.search("cobalt").hits
    assert len(hits) >= 1 and hits[0].session_id == SID_CW_AUDIT and hits[0].held_in == "cowork"


def test_live_root_rules_apply_only_to_live_not_cowork(cowork_env, monkeypatch):
    # Live root absent, Cowork root present with a session -> first_read still finishes
    # (absent-root rule applies to live; _retest never calls _top_now on cowork).
    a = CoworkAudit(cowork_env["cowork"], session_id=SID_CW_AUDIT, local_dir="local_only")
    a.init()
    a.user("cowork without live")
    a.assistant("answer")
    a.write()

    tested_top: list[str] = []
    real_top = ingest._top_now

    def spy_top(path: str):
        tested_top.append(path)
        return real_top(path)

    monkeypatch.setattr(ingest, "_top_now", spy_top)
    _walk()

    assert str(cowork_env["cowork"]) not in tested_top
    with index.open_read() as reader:
        assert index.meta_get(reader.conn, "first_read") == "1"


def test_memory_install_asks_about_timer_and_default_stays_off():
    # The install asks a new switched timer's switch with the timer's doc and writes the
    # switch, so a question on the same key would never be asked.
    timer = module.TIMERS["ingest"]
    assert timer["switch"] == "ingest.timer.enabled"
    assert "ingest.timer.enabled" not in getattr(module, "QUESTIONS", {})
    assert "no hooks" in timer["doc"] and "Cowork" in timer["doc"]
    schema = Schema.from_resource("moxi_memory", "settings.toml")
    assert schema.keys["ingest.timer.enabled"].default is False
