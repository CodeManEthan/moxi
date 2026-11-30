"""Limit notices: their configuration, timer record, sends and doctor row."""

import pytest

from moxi.config import ConfigError, check_text
from moxi_usage import settings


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
