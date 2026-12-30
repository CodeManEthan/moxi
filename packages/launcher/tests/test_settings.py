"""The launcher's settings: the schema reads, and every key has its default with no file."""

from __future__ import annotations

import itertools
import json

import pytest

from moxi import cli
from moxi.config import COMMON_MAX, DEFAULT, FILE, ConfigError, Schema
from moxi.paths import Layout

from moxi_launcher import settings

DEFAULTS = {
    "ready.wait_s": 60,
    "first.wait_s": 120,
    "startup.wait_s": 20,
    "startup.trust_dialog": False,
    "startup.dev_channels_dialog": False,
    "startup.bypass_warning": False,
    "runs.keep_days": 30,
    "compaction.enabled": False,
    "relaunch.wait_s": 900,
    "relaunch.person_s": 120,
    "relaunch.dialog_s": 60,
    "relaunch.name_wait_s": 15,
    "relaunch.follow_s": 300,
    "relaunch.fallback": "",
    "relaunch.stuck": "off",
    "relaunch.pass_env": [],
    "relaunch.director_pass_env": [],
    "relaunch.notice_retry_s": 30,
    "relaunch.after_update": True,
    "wake_guard.enabled": True,
    "keep_warm.subagent_cap": 3,
    "keep_warm.director_cap": 10,
    "handoff_before_expiry.minutes": 5,
    "asks.quiet_lines": False,
    "name.template": "<date>-<time>-<project>-<agent>",
    "name.templates": {},
    "page.launch_wait_s": 600,
    "park.wait_s": 300,
    "child.end_grace_s": 15,
    "records.keep_days": 90,
    "declare.rules": [],
    "declare.names": [],
    "declare.new_name": "note",
    "declare_guard.enabled": False,
    "allow.enabled": False,
    "allow.agents": [],
    "allow.door": "connector",
    "allow.wait_hours": 24,
    "scope_guard.enabled": False,
    "queue.enabled": False,
    "queue.on_switch_off": "wrap",
    "queue.stall_notice_minutes": 60,
    "queue.keep_days": 90,
    "queue.commands_max": 4,
    "queue.run_waits_max": 0,
    "queue.watchers_max": 0,
    "queue.command_wall_clock_s": 14400,
    "queue.held_screen_end_s": 1800,
    "queue.wall_clock_cutoffs": 3,
    "queue.context_handoffs": 3,
    "queue.marked_runs": 0,
    "queue.requeue_max": 3,
    "queue.requeue_wait_s": 300,
    "queue.stop_grace_minutes": 10,
    "queue.no_notice_text": False,
    "queue.notify_default": "",
    "foreground_guard.enabled": True,
    "watch.enabled": False,
    "watch.queue_stop": True,
    "watch.queue_stop_minutes": 10,
    "watch.queue_failed_runs": 3,
    "watch.cold_notice_minutes": 10,
    "watch.queue_stop_to": [],
    "memory.job_max_mib": 0,
    "memory.job_swap_mib": 0,
    "memory.session_max_mib": 0,
    "memory.session_swap_mib": 0,
    "memory_warning.enabled": False,
    "memory_warning.low_percent": 10,
    "memory_warning.to": [],
    "scratch.enabled": True,
    "scratch.keep_days": 3,
    "scratch.done_keep_days": 0,
    "scratch.quiet_hours": 1,
    "muse.use_api_key": False,
}
#: The list settings whose defaults are texts: checked for their count only.
TEXTS = {"keep_warm.subagent_texts": 3, "keep_warm.director_texts": 2,
         "keep_warm.directing_texts": 1}


def test_with_no_file_every_key_has_its_default():
    current = settings.current()
    for key, value in DEFAULTS.items():
        assert current[key] == value
        assert current.source(key) == DEFAULT


#: The retired keys a config file may still set: each read as unset, with a warning.
LEFT_OUT = {"recycle.limit_wait_s"}


def test_the_schema_declares_exactly_these_keys():
    assert set(settings.schema().keys) == set(DEFAULTS) | set(TEXTS) | LEFT_OUT
    current = settings.current()
    for key, count in TEXTS.items():
        assert len(current[key]) == count and all(isinstance(t, str) for t in current[key])


def test_relaunch_stuck_includes_restart_but_still_ships_off():
    key = settings.schema().keys["relaunch.stuck"]
    assert key.values == ("off", "tell", "restart")
    assert key.default == "off"


def test_the_startup_keys_need_slots():
    schema = settings.schema()
    for key in ("startup.wait_s", "startup.trust_dialog", "startup.dev_channels_dialog",
                "startup.bypass_warning"):
        assert schema.keys[key].needs == "slots"


def test_a_key_set_in_the_file_wins():
    path = Layout("launcher").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("[ready]\nwait_s = 5\n\n[startup]\ntrust_dialog = true\n",
                    encoding="utf-8")
    current = settings.current()
    assert current["ready.wait_s"] == 5
    assert current.source("ready.wait_s") == FILE
    assert current["startup.trust_dialog"] is True
    assert current["first.wait_s"] == 120


@pytest.mark.parametrize("key", ["pass_env", "director_pass_env"])
def test_relaunch_cannot_pass_the_usage_state_home(key):
    text = f'[relaunch]\n{key} = ["MOXI_USAGE_STATE_HOME"]\n'
    with pytest.raises(ConfigError, match="canonical store"):
        settings.check(text)
    path = Layout("launcher").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ConfigError, match="canonical store"):
        settings.current()


@pytest.mark.parametrize("key", ["pass_env", "director_pass_env"])
def test_a_relaunch_pass_env_may_list_the_harness_home_and_still_loads(key):
    text = f'[relaunch]\n{key} = ["CLAUDE_CONFIG_DIR"]\n'
    settings.check(text)
    path = Layout("launcher").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    assert settings.current()[f"relaunch.{key}"] == ["CLAUDE_CONFIG_DIR"]


# -- page fields: how the settings page shows each key --------------------------------------

#: The keys the settings page shows before More, in schema order.
COMMON = ["startup.trust_dialog", "startup.dev_channels_dialog", "startup.bypass_warning",
          "runs.keep_days", "relaunch.fallback", "relaunch.pass_env", "records.keep_days"]
#: The sub-heads behind More, in the order they first appear, and the keys under each.
GROUPS = {
    "Waits": ["ready.wait_s", "first.wait_s", "startup.wait_s",
              "page.launch_wait_s", "park.wait_s", "child.end_grace_s"],
    "Context": ["compaction.enabled"],
    "Relaunch": ["relaunch.wait_s", "relaunch.person_s", "relaunch.dialog_s",
                 "relaunch.name_wait_s", "relaunch.follow_s", "relaunch.stuck",
                 "relaunch.director_pass_env", "relaunch.notice_retry_s",
                 "relaunch.after_update", "wake_guard.enabled"],
    "Keep warm": ["keep_warm.subagent_cap", "keep_warm.director_cap",
                  "keep_warm.subagent_texts", "keep_warm.director_texts",
                  "keep_warm.directing_texts", "handoff_before_expiry.minutes",
                  "asks.quiet_lines"],
    "Declare": ["declare.rules", "declare.names", "declare.new_name",
                "declare_guard.enabled", "allow.enabled", "allow.agents", "allow.door",
                "allow.wait_hours"],
    "Memory cap": ["scope_guard.enabled"],
    "Queue": ["queue.enabled", "queue.on_switch_off", "queue.stall_notice_minutes",
              "queue.keep_days", "queue.commands_max", "queue.run_waits_max",
              "queue.watchers_max", "queue.command_wall_clock_s",
              "queue.held_screen_end_s",
              "queue.wall_clock_cutoffs", "queue.context_handoffs",
              "queue.marked_runs", "queue.requeue_max", "queue.requeue_wait_s",
              "queue.stop_grace_minutes", "queue.no_notice_text",
              "queue.notify_default", "foreground_guard.enabled", "watch.enabled",
              "watch.queue_stop", "watch.queue_stop_minutes", "watch.queue_failed_runs",
              "watch.cold_notice_minutes", "watch.queue_stop_to"],
    "Memory caps": ["memory.job_max_mib", "memory.job_swap_mib", "memory.session_max_mib",
                    "memory.session_swap_mib"],
    "Memory warning": [
        "memory_warning.enabled",
        "memory_warning.low_percent",
        "memory_warning.to",
    ],
    "Scratch": ["scratch.enabled", "scratch.keep_days", "scratch.done_keep_days",
                "scratch.quiet_hours"],
    "Muse": ["muse.use_api_key"],
}
#: The keys edited on another page, which carry no label here.
TEMPLATES = {"name.template", "name.templates"}


def show_json(capsys) -> dict:
    """The launcher's own keys in `moxi config launcher show --json`; the launch defaults'
    rows, listed after them, are `test_defaults.py`'s."""
    capsys.readouterr()
    assert cli.main(["config", "launcher", "show", "--json"]) == 0
    return {key["name"]: key for key in json.loads(capsys.readouterr().out)
            if "table_title" not in key}


def test_show_json_lists_the_launch_defaults_after_the_launchers_own_keys(capsys):
    capsys.readouterr()
    assert cli.main(["config", "launcher", "show", "--json"]) == 0
    items = json.loads(capsys.readouterr().out)
    tabled = [i for i, key in enumerate(items) if "table_title" in key]
    assert tabled and tabled == list(range(tabled[0], len(items)))
    assert {items[i]["table_title"] for i in tabled} == {"Launch defaults"}
    assert "defaults.permission_mode" in {items[i]["name"] for i in tabled}


def test_the_schema_passes_the_cores_check_with_its_page_fields():
    parsed = Schema.from_resource("moxi_launcher", "settings.toml")
    assert sum(1 for key in parsed.live() if key.common) <= COMMON_MAX


def test_show_json_gives_every_key_but_the_templates_a_label(capsys):
    keys = show_json(capsys)
    assert {name for name, key in keys.items() if not key["label"]} == TEMPLATES
    assert keys["runs.keep_days"]["label"] == "Keep run files for"
    assert keys["runs.keep_days"]["line"] == ("A launch's prompt file, settings file and "
                                                 "headless log.")
    assert keys["ready.wait_s"]["label"] == "For a started session to be ready"
    assert keys["keep_warm.subagent_cap"]["label"] == "Nudges in a row, waiting on subagents"
    for name, key in keys.items():
        assert key["pick"] is False and key["terminal"] is None
        assert key["choices"] is None or name in (
            "declare.new_name", "queue.on_switch_off", "relaunch.stuck")
    assert keys["declare.new_name"]["label"] == "A name never launched"
    assert keys["declare.new_name"]["choices"] == [
        {"value": "note", "words": "give the mark, with a note"},
        {"value": "approval", "words": "ask for --approved"}]


def test_show_json_marks_seven_keys_common_and_groups_the_rest(capsys):
    keys = show_json(capsys)
    assert [name for name, key in keys.items() if key["common"]] == COMMON
    assert all(keys[name]["group"] is None for name in COMMON)
    first_seen = list(dict.fromkeys(key["group"] for key in keys.values() if key["group"]))
    assert first_seen == list(GROUPS)
    for group, names in GROUPS.items():
        assert [name for name, key in keys.items() if key["group"] == group] == names


def test_show_json_gives_each_wait_and_count_its_unit(capsys):
    keys = show_json(capsys)
    for name, key in keys.items():
        if name.endswith("_s"):
            assert key["unit"] == "seconds", name
        elif name.endswith("_days"):
            assert key["unit"] == "days", name
        elif name.endswith("_hours"):
            assert key["unit"] == "hours", name
        elif name.endswith(("_minutes", ".minutes")):
            assert key["unit"] == "minutes", name
        elif name.endswith("_cap"):
            assert key["unit"] == "nudges", name
        elif name.endswith("_mib"):
            assert key["unit"] == "MiB", name
        elif name.endswith("_percent"):
            assert key["unit"] == "percent", name
        else:
            assert key["unit"] is None, name


def test_show_json_marks_the_twelve_changes_that_can_hurt(capsys):
    keys = show_json(capsys)
    hurts = {name: key["hurts"] for name, key in keys.items() if key["hurts"]}
    assert set(hurts) == {"startup.trust_dialog", "startup.dev_channels_dialog",
                          "startup.bypass_warning", "relaunch.pass_env",
                          "relaunch.director_pass_env", "wake_guard.enabled",
                          "declare_guard.enabled", "scope_guard.enabled",
                          "queue.enabled", "foreground_guard.enabled",
                          "muse.use_api_key", "allow.enabled"}
    assert hurts["muse.use_api_key"]["when"] == "on"
    assert hurts["queue.enabled"]["when"] == "on"
    trust = hurts["startup.trust_dialog"]
    assert (trust["when"], trust["stays"]) == ("on", True)
    assert trust["says"] == "trusts the folder of every slot launch"
    assert "~/.claude.json" in trust["confirm"]
    bypass = hurts["startup.bypass_warning"]
    assert (bypass["when"], bypass["stays"]) == ("on", True)
    assert "~/.claude/settings.json" in bypass["confirm"]
    assert (hurts["startup.dev_channels_dialog"]["when"],
            hurts["startup.dev_channels_dialog"]["stays"]) == ("on", False)
    assert hurts["relaunch.pass_env"]["when"] == "add"
    assert hurts["relaunch.director_pass_env"]["when"] == "add"
    assert hurts["wake_guard.enabled"]["when"] == "off"
    assert hurts["declare_guard.enabled"]["when"] == "on"
    assert "moxi launcher declare" in hurts["declare_guard.enabled"]["confirm"]
    assert hurts["scope_guard.enabled"]["when"] == "on"
    assert hurts["foreground_guard.enabled"]["when"] == "off"
    assert "ssh to this machine" in hurts["scope_guard.enabled"]["confirm"]
    assert all(hurt["confirm"] for hurt in hurts.values())


def test_show_json_keeps_each_groups_keys_together_behind_more(capsys):
    # The page starts a sub-head wherever the group changes in schema order, so a group
    # whose keys were split would be drawn twice.
    keys = show_json(capsys)
    more = [key["group"] for key in keys.values()
            if not key["common"] and not key["elsewhere"]]
    runs = [group for group, _ in itertools.groupby(more) if group]
    assert len(runs) == len(set(runs)), runs


def test_a_file_still_setting_the_limit_wait_reads_with_it_left_out(tmp_path, monkeypatch):
    from moxi import config

    key = settings.schema().keys["recycle.limit_wait_s"]
    assert key.retired and key.left_out
    path = tmp_path / "config.toml"
    path.write_text("[recycle]\nlimit_wait_s = 600\n[ready]\nwait_s = 7\n")
    read = config.load("launcher", settings.schema(), path=path)
    assert read["ready.wait_s"] == 7 and "recycle.limit_wait_s" not in read
    assert list(read.left_out) == ["recycle.limit_wait_s"]
    assert "remove recycle.limit_wait_s" in read.left_out["recycle.limit_wait_s"]
    with pytest.raises(config.ConfigError, match="is retired"):
        config.set_value("launcher", "recycle.limit_wait_s", 60, by="test")


def test_the_allow_list_keys_have_no_variable_and_read_wait_hours_in_bounds(tmp_path,
                                                                           monkeypatch):
    from moxi_launcher import allow

    schema = settings.schema()
    for key in ("allow.enabled", "allow.agents", "allow.door", "allow.wait_hours"):
        assert schema.keys[key].env is None, key
    for given, read in ((0, 1), (1, 1), (7, 7), (24, 24), (25, 24), (-3, 1)):
        assert allow.wait_hours({"allow.wait_hours": given}) == read
    assert allow.wait_hours(settings.current()) == 24


def test_show_json_puts_the_allow_list_in_declare_and_warns_on_turning_it_on(capsys):
    keys = show_json(capsys)
    assert [keys[k]["group"] for k in ("allow.enabled", "allow.agents", "allow.door",
                                       "allow.wait_hours")] == ["Declare"] * 4
    assert keys["allow.wait_hours"]["unit"] == "hours"
    hurt = keys["allow.enabled"]["hurts"]
    assert hurt["when"] == "on" and "Set allow.agents and allow.door first." in \
        hurt["confirm"]
    names = list(keys)
    assert names.index("allow.enabled") == names.index("declare_guard.enabled") + 1
