"""usage's config: the whole schema, and the `[[model]]` rows the schema cannot check."""

import json

import pytest

from moxi import cli
from moxi.config import COMMON_MAX, ConfigError, Schema, check_text
from moxi_usage import settings

from conftest import write_config

#: Every key the schema declares, with its default.
DEFAULTS = {
    "claude.archive_roots": [],
    "usage_account": [],
    "model": [],
    "prices.url": "https://raw.githubusercontent.com/BerriAI/litellm/main/"
                  "model_prices_and_context_window.json",
    "prices.fetch_unknown": False,
    "prices.max_age_days": 120,
    "index.workers": 0,
    "index.wait_s": 30.0,
    "limits.claude_pull_after_s": 600,
    "limits.codex_pull_after_s": 600,
    "limits.grok_pull_after_s": 3600,
    "limits.pull_grok": True,
    "limits.muse_pull_after_s": 600,
    "limits.pull_muse": True,
    "limits.max_age_s": 900,
    "limits.antigravity_pull_after_s": 600,
    "limits.pull_antigravity": True,
    "limits.pull_claude": True,
    "limits.history_days": 8,
    "points.history_days": 90,
    "points.burn_hours": 24,
    "limits.projection_minutes": 60,
    "notices.enabled": False,
    "notice": [],
    "marks.max_age_days": 7,
    "marks.safety_limit_percent": 0,
    "marks.handler_wait_ms": 200,
    "stop.allow_commands": [],
    "ceiling.enabled": False,
    "ceiling.warn_tokens": 0,
    "ceiling.hard_tokens": 0,
    "ceiling.scopes": [],
    "ceiling.return_tools": ["StructuredOutput"],
    "ceiling.handoff_roots": [],
    "ceiling.work_roots": [],
    "ceiling.allow_commands": [["moxi", "repo", "rules"]],
    "ceiling.max_age_days": 7,
}


def test_every_key_and_default():
    current = settings.current()
    keys = set(current)
    assert keys == set(DEFAULTS) | {"ceiling.warning_text", "ceiling.deny_text",
                                    "stop.deny_text"}
    for key, value in DEFAULTS.items():
        assert current[key] == value, key
    for key in ("ceiling.warning_text", "ceiling.deny_text"):
        assert current[key] and "~" not in current[key] and "/" not in current[key]
    assert {"{growth}", "{current}", "{hard}"} <= {
        part for part in ("{growth}", "{current}", "{hard}")
        if part in current["ceiling.warning_text"]}
    stop_text = current["stop.deny_text"]
    assert "{mark}" in stop_text and "{folder}" in stop_text and "~" not in stop_text


ROW = '[[model]]\nid = "m-1"\ninput = 1\noutput = 2\n'


def test_a_good_row_reads():
    text = ('[[model]]\nid = "m-1"\ninput = 1\n' 'output = 2.5\nwindow = 128000\nmatch = "exact"\nprovider = "openai"\n'
                  'from = 2026-09-01\nto = "2026-11-01T12:00:00Z"\nnote = "n"\n'
                  'tiers.fast = {input = 2, output = 5, speed = "fast"}\n')
    settings.check(text)
    (row,) = settings.overrides(check_text("usage", settings.schema(), text))
    assert row.prices == {"input": 1.0, "output": 2.5} and row.limits == {"window": 128000}
    assert row.dated and row.as_dict()["from"] == "2026-09-01"
    assert row.as_dict()["to"] == "2026-11-01T12:00:00Z"
    assert row.tiers == {"fast": {"input": 2.0, "output": 5.0, "speed": "fast"}}


@pytest.mark.parametrize("text, said", [
    ('model = [1]\n', "not a table"),
    ('[[model]]\ninput = 1\n', "no id"),
    (ROW + 'inptu = 2\n', "unknown keys"),
    (ROW + 'match = "fuzzy"\n', "match"),
    ('[[model]]\nid = "claude-"\nmatch = "prefix"\ninput = 1\n', "no digit"),
    ('[[model]]\nid = "m-1"\ninput = -1\n', "input"),
    ('[[model]]\nid = "m-1"\ninput = "cheap"\n', "input"),
    (ROW + 'window = 0\n', "window"),
    (ROW + 'from = "soon"\n', "from"),
    (ROW + 'from = 2026-11-01\nto = 2026-10-01\n', "earlier"),
    (ROW + 'tiers = {fast = {inptu = 1}}\n', "tier"),
    ('[[model]]\nid = "m-1"\nnote = "only a note"\n', "no fact"),
    ('[[model]]\nid = "m-1"\noutput = 2\n', "no input;"),
    ('[[model]]\nid = "m-1"\ninput = 1\ncache_read = 0.1\n', "no output;"),
    ('[[model]]\nid = "m-1"\ntiers.fast = {input = 2, output = 5}\n', "no input and output"),
])
def test_config_check_refuses_what_the_loader_refuses(text, said):
    with pytest.raises(ConfigError, match=said) as caught:
        settings.check(text)
    assert caught.value.key == "model"


def test_a_row_of_limits_or_provider_alone_needs_no_price():
    settings.check('[[model]]\nid = "m-1"\nwindow = 1000\n')
    settings.check('[[model]]\nid = "m-1"\nprovider = "openai"\nmax_output = 10\n')


def test_config_check_runs_the_schema_first():
    with pytest.raises(ConfigError):
        settings.check('[marks]\nmax_age_days = "soon"\n')
    settings.check('[marks]\nmax_age_days = 3\n')


def test_the_default_mark_is_refused_saying_where_a_mark_is_set():
    # A session is warned only at the mark its launch stamps; no config stands in.
    with pytest.raises(ConfigError) as caught:
        settings.check('[marks]\ndefault = "2x"\n')
    assert caught.value.key == "marks.default"
    assert caught.value.fix.startswith("remove it:") and "warn_at" in caught.value.fix


@pytest.mark.parametrize("text, key, said", [
    ("[limits]\nhistory_days = 0\n", "limits.history_days", "every limits reading"),
    ("[points]\nhistory_days = 0\n", "points.history_days", "every ended job"),
    ("[limits]\nprojection_minutes = 0\n", "limits.projection_minutes", "projection off"),
    ("[limits]\ncodex_pull_after_s = -1\n", "limits.codex_pull_after_s", "stale"),
    ("[limits]\nmax_age_s = -1\n", "limits.max_age_s", "below 0"),
    ("[limits]\nmuse_pull_after_s = -1\n", "limits.muse_pull_after_s", "stale"),
    ("[limits]\nantigravity_pull_after_s = -1\n", "limits.antigravity_pull_after_s", "stale"),
    ("[limits]\ngrok_pull_after_s = 899\n", "limits.grok_pull_after_s", "15 minutes"),
    ("[marks]\nmax_age_days = 0\n", "marks.max_age_days", "said again"),
    ("[marks]\nmax_age_days = -3\n", "marks.max_age_days", "said again"),
    ("[ceiling]\nmax_age_days = 0\n", "ceiling.max_age_days", "latched"),
    ("[ceiling]\nwarn_tokens = 200\nhard_tokens = 200\n", "ceiling.warn_tokens", "never"),
    ("[ceiling]\nwarn_tokens = 300\nhard_tokens = 200\n", "ceiling.warn_tokens", "never"),
])
def test_config_check_refuses_a_value_that_destroys_state_or_switches_off(text, key, said):
    with pytest.raises(ConfigError, match=said) as caught:
        settings.check(text)
    assert caught.value.key == key and caught.value.fix


@pytest.mark.parametrize("text, old, new", [
    ("[index]\nwait_seconds = 5\n", "index.wait_seconds", "index.wait_s"),
    ("[limits]\ncodex_pull_after = 120\n", "limits.codex_pull_after",
     "limits.codex_pull_after_s"),
    ("[ceiling]\non = true\n", "ceiling.on", "ceiling.enabled"),
])
def test_a_renamed_key_is_refused_naming_the_new_one(text, old, new):
    with pytest.raises(ConfigError) as caught:
        settings.check(text)
    assert caught.value.key == old
    assert caught.value.fix == f"renamed: set {new} instead"


RETIRED_RESTART_POINT = ("[restart_point]\ndays = 21\ninteractive_only = true\n"
                         "interactive_originators = [\"codex-tui\"]\n"
                         "measure_weekly = true\n[marks]\nmax_age_days = 3\n")


def test_the_measures_retired_keys_are_read_as_left_out_and_say_so(tmp_path):
    from moxi import config

    path = tmp_path / "config.toml"
    path.write_text(RETIRED_RESTART_POINT)
    read = config.load("usage", settings.schema(), path=path)
    retired = ["restart_point.days", "restart_point.interactive_only",
               "restart_point.interactive_originators", "restart_point.measure_weekly"]
    assert sorted(read.left_out) == sorted(retired)
    assert read["marks.max_age_days"] == 3
    for key in retired:
        assert key not in read
        assert "worked out live in each session" in read.left_out[key]
        assert "remove it" in read.left_out[key]
    settings.check(RETIRED_RESTART_POINT)
    with pytest.raises(config.ConfigError, match="is retired"):
        config.set_value("usage", "restart_point.measure_weekly", value=True, by="test")


@pytest.mark.parametrize("text", [
    "[limits]\nhistory_days = 1\nprojection_minutes = 1\ncodex_pull_after_s = 0\n"
    "max_age_s = 0\n",
    "[marks]\nmax_age_days = 1\n[ceiling]\nmax_age_days = 1\n",
    "[ceiling]\nwarn_tokens = 100\nhard_tokens = 200\n",
    "[ceiling]\nwarn_tokens = 300\nhard_tokens = 0\n",
    "[ceiling]\nwarn_tokens = 0\nhard_tokens = 200\n",
])
def test_config_check_takes_the_least_values(text):
    settings.check(text)


def test_a_pass_may_wait_part_of_a_second():
    settings.check("[index]\nwait_s = 2.5\n")


# -- page fields: how the settings page shows each key --------------------------------------

#: The keys the settings page shows before More, in schema order.
COMMON = ["claude.archive_roots", "usage_account", "prices.max_age_days", "ceiling.enabled",
          "ceiling.warn_tokens", "ceiling.hard_tokens"]
#: The sub-heads behind More, in the order they first appear, and the keys under each.
GROUPS = {
    "Prices": ["model", "prices.url", "prices.fetch_unknown"],
    "Reading": ["index.workers", "index.wait_s"],
    "Limits": [
        "limits.claude_pull_after_s",
        "limits.pull_claude",
        "limits.codex_pull_after_s",
        "limits.muse_pull_after_s",
        "limits.pull_muse",
        "limits.antigravity_pull_after_s",
        "limits.pull_antigravity",
        "limits.grok_pull_after_s",
        "limits.pull_grok",
        "limits.max_age_s",
        "limits.history_days",
        "limits.projection_minutes",
        "points.history_days",
        "points.burn_hours",
        "notices.enabled",
        "notice",
    ],
    "Marks": ["marks.max_age_days", "marks.safety_limit_percent", "marks.handler_wait_ms",
              "stop.deny_text",
              "stop.allow_commands"],
    "Worker ceiling": ["ceiling.scopes", "ceiling.return_tools", "ceiling.warning_text",
                       "ceiling.deny_text",
                       "ceiling.handoff_roots", "ceiling.work_roots",
                       "ceiling.allow_commands", "ceiling.max_age_days"],
}
#: The unit each key with one carries.
UNITS = {"prices.max_age_days": "days", "index.wait_s": "seconds",
         "limits.claude_pull_after_s": "seconds",
         "limits.codex_pull_after_s": "seconds", "limits.muse_pull_after_s": "seconds",
         "limits.antigravity_pull_after_s": "seconds",
         "limits.grok_pull_after_s": "seconds", "limits.max_age_s": "seconds",
         "limits.history_days": "days", "points.history_days": "days",
         "points.burn_hours": "hours",
         "limits.projection_minutes": "minutes", "marks.max_age_days": "days",
         "marks.handler_wait_ms": "ms", "marks.safety_limit_percent": "percent",
         "ceiling.warn_tokens": "tokens", "ceiling.hard_tokens": "tokens",
         "ceiling.max_age_days": "days"}


def show_json(capsys) -> dict:
    capsys.readouterr()
    assert cli.main(["config", "usage", "show", "--json"]) == 0
    return {key["name"]: key for key in json.loads(capsys.readouterr().out)}


def test_the_schema_passes_the_cores_check_with_its_page_fields():
    parsed = Schema.from_resource("moxi_usage", "settings.toml")
    assert sum(1 for key in parsed.live() if key.common) <= COMMON_MAX


def test_show_json_gives_every_key_a_label(capsys):
    keys = show_json(capsys)
    assert all(key["label"] for key in keys.values())
    assert keys["ceiling.enabled"]["label"] == "Worker ceiling"
    assert keys["limits.history_days"]["line"] == "They cannot be rebuilt."
    for key in keys.values():
        assert key["choices"] is None and key["pick"] is False and key["terminal"] is None
        assert key["elsewhere"] is None


def test_show_json_marks_the_common_keys_and_groups_the_rest(capsys):
    keys = show_json(capsys)
    assert [name for name, key in keys.items() if key["common"]] == COMMON
    assert all(keys[name]["group"] is None for name in COMMON)
    first_seen = list(dict.fromkeys(key["group"] for key in keys.values() if key["group"]))
    assert first_seen == list(GROUPS)
    for group, names in GROUPS.items():
        assert [name for name, key in keys.items() if key["group"] == group] == names


def test_show_json_gives_each_amount_its_unit(capsys):
    keys = show_json(capsys)
    assert {name: key["unit"] for name, key in keys.items() if key["unit"]} == UNITS


def test_show_json_marks_turning_the_worker_ceiling_off_as_able_to_hurt(capsys):
    keys = show_json(capsys)
    assert [name for name, key in keys.items() if key["hurts"]] == ["ceiling.enabled"]
    hurt = keys["ceiling.enabled"]["hurts"]
    assert (hurt["when"], hurt["says"], hurt["stays"]) == (
        "off", "turns this guard off", False)
    assert hurt["confirm"]


# --- the safety limit -------------------------------------------------------------------

@pytest.mark.parametrize("value", [0, 1, 60, 80])
def test_a_safety_limit_from_0_to_80_is_taken_by_check_and_by_the_read(value):
    from moxi_usage import api

    text = f"[marks]\nsafety_limit_percent = {value}\n"
    settings.check(text)
    write_config(text)
    assert api.safety_limit_percent() == value


def test_the_safety_limit_ships_0():
    from moxi_usage import api

    assert api.safety_limit_percent() == 0


@pytest.mark.parametrize("value", ["81", "-1", '"60"', "60.0", "true"])
def test_a_safety_limit_outside_0_to_80_is_refused_by_check_and_by_the_read(value):
    from moxi_usage import api

    text = f"[marks]\nsafety_limit_percent = {value}\n"
    with pytest.raises(ConfigError) as caught:
        settings.check(text)
    assert caught.value.key == "marks.safety_limit_percent" and caught.value.fix
    write_config(text)
    with pytest.raises(ConfigError) as caught:
        api.safety_limit_percent()
    assert caught.value.key == "marks.safety_limit_percent"


def test_the_ceiling_s_line_stands_away_from_the_settings_page():
    """The list an install ends with prints its first sentence alone, with no other
    setting beside it."""
    line = settings.schema().keys["ceiling.enabled"].line
    assert line.startswith("Warns a subagent") and "below" not in line
