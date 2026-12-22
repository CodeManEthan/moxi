"""sessions' settings schema with its page fields, as `moxi config sessions show --json`
prints it."""

from __future__ import annotations

import json

from conftest import write_config
from moxi import cli
from moxi.config import COMMON_MAX, Schema
from moxi_sessions import settings

#: The keys the settings page shows before More, in schema order.
COMMON = ["claude.projects", "codex.sessions", "opencode.database", "muse.sessions",
          "grok.sessions", "antigravity.sessions", "guard.transcript_read"]


def show_json(capsys) -> dict:
    capsys.readouterr()
    assert cli.main(["config", "sessions", "show", "--json"]) == 0
    return {key["name"]: key for key in json.loads(capsys.readouterr().out)}


def test_the_schema_passes_the_cores_check_with_its_page_fields():
    parsed = Schema.from_resource("moxi_sessions", "settings.toml")
    assert sum(1 for key in parsed.live() if key.common) <= COMMON_MAX


def test_the_retired_account_dirs_key_is_left_out_with_its_migration_fix(own_config):
    write_config(own_config, '[claude]\naccount_dirs = ["/old-account"]\n')
    found = settings.current()
    assert "claude.account_dirs" not in found
    assert dict(found.left_out) == {
        "claude.account_dirs": "move these folders to the core accounts list"}


def test_show_json_gives_every_key_a_label_and_common_first(capsys):
    keys = show_json(capsys)
    assert "claude.account_dirs" not in keys
    assert all(key["label"] for key in keys.values())
    assert [name for name, key in keys.items() if key["common"]] == COMMON
    assert keys["claude.projects"]["label"] == "Claude Code transcripts"
    assert keys["claude.projects"]["line"] == "Not set: the folder Claude Code itself uses."
    assert keys["guard.transcript_read_escapes"]["label"] == "Commands the guard lets through"
    assert {name: key["unit"] for name, key in keys.items() if key["unit"]} == {
        "archives.answer_wait_s": "seconds", "list.recent_s": "seconds",
        "cloud.settle_days": "days", "cloud.pull_wait_s": "seconds",
        "cloud.keep_days": "days",
        "uploads.max_file_mib": "MiB", "uploads.max_read_mib": "MiB"}
    for key in keys.values():
        assert key["group"] is None and key["choices"] is None and key["pick"] is False
        assert key["terminal"] is None and key["elsewhere"] is None


def test_show_json_marks_turning_the_transcript_read_guard_off_as_able_to_hurt(capsys):
    keys = show_json(capsys)
    assert [name for name, key in keys.items() if key["hurts"]] == ["guard.transcript_read"]
    hurt = keys["guard.transcript_read"]["hurts"]
    assert (hurt["when"], hurt["says"], hurt["stays"]) == ("off", "turns this guard off", False)
    assert hurt["confirm"]


def test_pis_root_has_its_label_and_shows_under_more(capsys):
    keys = show_json(capsys)
    assert keys["pi.root"]["label"] == "Pi sessions"
    assert keys["pi.root"]["common"] is False
    assert sum(1 for key in keys.values() if key["common"]) <= COMMON_MAX
