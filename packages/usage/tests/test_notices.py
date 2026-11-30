"""Limit notices: their configuration, timer record, sends and doctor row."""

import json

import pytest

from moxi.config import ConfigError, check_text
from moxi_usage import limits, notices, readings, settings
from moxi_usage.readings import Reading

from conftest import write_config

NOW = 1_793_400_000.0
HOUR = 3600.0
DAY = 86_400.0
WEEK = 10_080 * 60.0


@pytest.fixture(autouse=True)
def turns(monkeypatch):
    monkeypatch.setattr(limits, "_turns_available", lambda: True)


def reading(used, minutes, reset, observed, *, harness="claude", seen=None):
    limit_id = "plan" if harness == "claude" else "codex"
    slot = {300: "five_hour", 10_080: "seven_day"}[minutes]
    return Reading(harness, limit_id, minutes, slot, used, reset, observed,
                   "session-usage" if harness == "claude" else "rollout", "s1",
                   seen_at=seen)


def put(*found, now=NOW):
    conn = readings.open_store()
    try:
        return readings.store(conn, found, now=now, days=8)
    finally:
        conn.close()


def configured(body):
    write_config("[notices]\nenabled = true\n" + body)


GOOD = '''
[[notice]]
harness = "claude"
window = "7d"
kind = "mark"
percent = 95
tell_live_agents = true
'''


def parsed(text=GOOD):
    found = check_text("usage", settings.schema(), text)
    return settings.notices(found)


def test_notice_defaults_and_every_field_read():
    (row,) = parsed(GOOD + '''
max_age_s = 21600
to = ["one"]
tell_directors = true
interrupt = true
expires = "12h"
copy_to = ["copy"]
''')
    assert row.harness == "claude" and row.window == "7d" and row.kind == "mark"
    assert row.percent == 95 and row.max_age_s == 21600
    assert row.to == ("one",) and row.tell_live_agents and row.tell_directors
    assert row.interrupt and row.expires == "12h" and row.copy_to == ("copy",)
    assert row.text == settings.MARK_TEXT
    assert row.copy_text == settings.MARK_COPY_TEXT and "{told}" in row.copy_text
    (reset,) = parsed('''
[[notice]]
harness = "codex"
window = "5h"
kind = "reset"
to = ["one"]
''')
    assert reset.percent is None and reset.text == settings.RESET_TEXT
    assert reset.copy_text == settings.RESET_COPY_TEXT


@pytest.mark.parametrize(("text", "said"), [
    (GOOD.replace('window = "7d"', 'window = "soon"'), "window"),
    (GOOD.replace('tell_live_agents = true', 'tell_live_agents = false'), "no recipient"),
    (GOOD.replace("percent = 95", "percent = -1"), "percent"),
    (GOOD.replace("percent = 95", "percent = 101"), "percent"),
    (GOOD.replace('kind = "mark"', 'kind = "reset"'), "reset row with percent"),
    (GOOD + GOOD, "repeats"),
])
def test_config_check_refuses_each_notice_rule(text, said):
    with pytest.raises(ConfigError, match=said) as caught:
        settings.check(text)
    assert caught.value.key == "notice" and caught.value.fix


def test_notice_uses_the_window_rules_for_the_harness():
    text = GOOD.replace('harness = "claude"', 'harness = "grok"')
    with pytest.raises(ConfigError, match="no reader"):
        settings.check(text)


def test_notice_defaults_are_in_the_schema():
    current = settings.current()
    assert current["notices.enabled"] is False and current["notice"] == []


def test_mark_fires_once_per_period_and_first_check_at_the_mark_fires():
    configured(GOOD)
    reset = NOW + HOUR
    put(reading(95, 10_080, reset, NOW - 60, seen=NOW - 20))
    notices.run(now=NOW)
    record = notices.read_record()
    assert len(record["firings"]) == 1
    assert record["firings"][0]["key"][-1] == limits.iso(reset)
    assert "95%" in record["firings"][0]["text"]
    notices.run(now=NOW + 10)
    assert len(notices.read_record()["firings"]) == 1


@pytest.mark.parametrize("used, age_s", [(None, 10), (95, 901)])
def test_mark_does_not_fire_on_a_missing_or_stale_reading(used, age_s):
    configured(GOOD)
    if used is not None:
        put(reading(used, 10_080, NOW + DAY, NOW - age_s))
    notices.run(now=NOW)
    assert notices.read_record()["firings"] == []


def test_a_row_max_age_overrides_the_shared_age():
    configured(GOOD + "max_age_s = 100\n")
    put(reading(99, 10_080, NOW + DAY, NOW - 101))
    notices.run(now=NOW)
    assert notices.read_record()["firings"] == []


RESET = '''
[[notice]]
harness = "claude"
window = "7d"
kind = "reset"
to = ["one"]
'''


def test_reset_first_check_records_its_time_and_fires_nothing():
    configured(RESET)
    put(reading(30, 10_080, NOW - HOUR, NOW - 2 * DAY))
    notices.run(now=NOW)
    record = notices.read_record()
    assert record["firings"] == [] and record["checks"][0]["checked_at"] == NOW


def test_reset_fires_for_a_used_opened_period_after_the_previous_check():
    configured(RESET)
    start = NOW - WEEK + HOUR + 10
    put(reading(5, 10_080, NOW + HOUR, start))
    notices.run(now=NOW)
    put(reading(5, 10_080, NOW + HOUR, start), now=NOW + 2 * HOUR)
    # The stored period reset is now past the later check.
    notices.run(now=NOW + 2 * HOUR)
    record = notices.read_record()
    assert len(record["firings"]) == 1 and record["firings"][0]["kind"] == "reset"


def test_reset_skips_an_unused_period():
    configured(RESET)
    notices.run(now=NOW - 2 * HOUR)
    put(reading(0, 10_080, NOW - HOUR, NOW - DAY))
    notices.run(now=NOW)
    assert notices.read_record()["firings"] == []


def test_reset_skips_codexs_moving_zero_period():
    configured(RESET.replace('harness = "claude"', 'harness = "codex"'))
    notices.run(now=NOW - 2 * HOUR)
    put(reading(0, 10_080, NOW - HOUR, NOW - 90 * 60, harness="codex"),
        reading(0, 10_080, NOW - 30 * 60, NOW - HOUR, harness="codex"))
    notices.run(now=NOW)
    assert notices.read_record()["firings"] == []


def test_reset_skips_a_period_that_passed_before_the_previous_check():
    configured(RESET)
    start = NOW - WEEK - DAY
    put(reading(10, 10_080, NOW - DAY, start))
    notices.run(now=NOW)
    notices.run(now=NOW + HOUR)
    assert notices.read_record()["firings"] == []


def test_dry_run_writes_nothing(capsys):
    configured(GOOD)
    put(reading(99, 10_080, NOW + DAY, NOW - 10))
    before = readings.path().read_bytes()
    notices.run(now=NOW, dry_run=True)
    assert "would tell" in capsys.readouterr().out
    assert not notices.path().exists() and readings.path().read_bytes() == before


def test_firings_and_checks_older_than_eight_days_are_pruned():
    configured(GOOD)
    notices.path().parent.mkdir(parents=True, exist_ok=True)
    notices.path().write_text(json.dumps({
        "v": 1,
        "checks": [{"identity": ["claude", "7d", "reset", None],
                    "checked_at": NOW - 9 * DAY}],
        "firings": [{"key": ["old"], "fired_epoch": NOW - 9 * DAY}],
    }))
    put(reading(99, 10_080, NOW + DAY, NOW - 10))
    notices.run(now=NOW)
    record = notices.read_record()
    assert len(record["firings"]) == 1 and record["checks"] == []


def test_timer_and_store_are_announced_and_the_script_is_installed():
    from importlib.metadata import entry_points

    from moxi_usage import module

    assert module.TIMERS["notice"] == {
        "command": "moxi-usage-notice", "args": [], "every": "5m",
        "switch": "notices.enabled", "doc": "announce configured limit marks and resets"}
    assert module.STORES["notices"]["path"] == "notices.json"
    scripts = {entry.name: entry.value for entry in entry_points(group="console_scripts")}
    assert scripts["moxi-usage-notice"] == "moxi_usage.notices:main"
