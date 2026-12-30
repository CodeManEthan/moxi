"""Limit notices: their configuration, timer record, sends and doctor row."""

import datetime
import json
from types import SimpleNamespace

import pytest

from moxi import modules
from moxi.config import ConfigError, check_text
from moxi_usage import doctor, limits, notices, readings, settings
from moxi_usage.readings import Reading

from conftest import write_config

NOW = 1_793_400_000.0
HOUR = 3600.0
DAY = 86_400.0
WEEK = 10_080 * 60.0


@pytest.fixture(autouse=True)
def seams(monkeypatch):
    monkeypatch.setattr(limits, "_turns_available", lambda _settings: True)
    monkeypatch.setattr(notices, "_comms", lambda: None)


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
    assert parsed(text)[0].harness == "grok"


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
    assert record["firings"][0]["delivery"]["state"] == "comms-absent"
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
    assert "would record" in capsys.readouterr().out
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
        "switch": "notices.enabled", "title": "Usage limit notices",
        "purpose": "Tells those each notice row names when a usage limit passes a "
                   "configured mark or resets.",
        "doc": "announce configured limit marks and resets"}
    assert module.STORES["notices"]["path"] == "notices.json"
    assert module.RESERVED_NAMES == ["usage"]
    assert "comms" in module.OPTIONAL
    scripts = {entry.name: entry.value for entry in entry_points(group="console_scripts")}
    assert scripts["moxi-usage-notice"] == "moxi_usage.notices:main"


def attempt(outcome="sent", *, code=None, why=""):
    return SimpleNamespace(outcome=outcome, code=code, why=why)


def send(to, state="sent", outcomes=("sent",), *, code=None):
    return SimpleNamespace(to=tuple(to), state=state,
                           tries=tuple(attempt(word, code=code) for word in outcomes),
                           code=code, why="")


def told(key, sends, *, state="sent", reached=(), lines=()):
    return SimpleNamespace(key=tuple(key), sends=tuple(sends), state=state,
                           reached=tuple(reached), lines=lambda: tuple(lines))


class Teller:
    def __init__(self):
        self.calls = []
        self.retries = 0
        self.reads = 0
        self.records = ()

    def retry_told(self, module):
        assert module == "usage"
        self.retries += 1
        return ()

    def told_records(self, module):
        assert module == "usage"
        self.reads += 1
        return self.records

    def tell(self, module, name, **kw):
        self.calls.append((module, name, kw))
        names = tuple(kw["to"])
        return told(kw["key"], [send((one,)) for one in names], reached=names,
                    state="would-send" if kw.get("dry_run") else "sent",
                    lines=("preview",) if kw.get("dry_run") else ())


def test_retry_runs_first_and_tell_uses_one_send_per_recipient(monkeypatch):
    configured(GOOD.replace("tell_live_agents = true", 'to = ["one", "two"]'))
    put(reading(99, 10_080, NOW + DAY, NOW - 10))
    api = Teller()
    monkeypatch.setattr(notices, "_comms", lambda: api)
    notices.run(now=NOW)
    assert api.retries == 1 and api.reads == 1 and len(api.calls) == 1
    module, name, call = api.calls[0]
    assert (module, name) == ("usage", "usage") and call["split"] is True
    assert call["to"] == ("one", "two") and call["keep_days"] == 8
    delivery = notices.read_record()["firings"][0]["delivery"]
    assert delivery["reached"] == ["one", "two"]
    assert [one["outcomes"] for one in delivery["sends"]] == [["sent"], ["sent"]]


def test_the_record_is_written_before_send_and_a_crash_is_not_retried(monkeypatch):
    configured(GOOD)
    put(reading(99, 10_080, NOW + DAY, NOW - 10))
    api = Teller()

    def crash(*args, **kw):
        firing = notices.read_record()["firings"][0]
        assert "delivery" not in firing
        raise OSError("stopped before teller wrote its key")

    api.tell = crash
    monkeypatch.setattr(notices, "_comms", lambda: api)
    with pytest.raises(OSError, match="stopped"):
        notices.run(now=NOW)
    api.tell = lambda *args, **kw: pytest.fail("the recorded firing was sent again")
    notices.run(now=NOW + 10)
    assert "delivery" not in notices.read_record()["firings"][0]


def test_a_refused_recipient_does_not_hide_another_recipient_outcome(monkeypatch):
    configured(GOOD.replace("tell_live_agents = true", 'to = ["bad", "good"]'))
    put(reading(99, 10_080, NOW + DAY, NOW - 10))
    api = Teller()

    def mixed(module, name, **kw):
        api.calls.append((module, name, kw))
        return told(kw["key"], [send(("bad",), "refused", ("refused",),
                                          code="not-reserved"),
                                      send(("good",))], state="incomplete",
                    reached=("good",))

    api.tell = mixed
    monkeypatch.setattr(notices, "_comms", lambda: api)
    notices.run(now=NOW)
    delivery = notices.read_record()["firings"][0]["delivery"]
    assert [one["state"] for one in delivery["sends"]] == ["refused", "sent"]
    assert delivery["reached"] == ["good"]


def test_copy_follows_every_first_outcome_and_fills_told(monkeypatch):
    configured(GOOD.replace("tell_live_agents = true", 'to = ["one", "two"]') + '''
copy_to = ["copy"]
interrupt = true
copy_text = "Reached {told}; {harness} {window} {percent} {reset}"
''')
    put(reading(97.4, 10_080, NOW + DAY, NOW - 10))
    api = Teller()
    monkeypatch.setattr(notices, "_comms", lambda: api)
    notices.run(now=NOW)
    assert len(api.calls) == 2
    first, copy = api.calls
    assert first[2]["interrupt"] is True
    assert copy[2]["key"][-1] == "copy" and copy[2]["interrupt"] is False
    assert "Reached one, two" in copy[2]["text"]
    assert "weekly 97" in copy[2]["text"]
    assert "copy_delivery" in notices.read_record()["firings"][0]


def test_dry_run_uses_tellers_preview_and_writes_nothing(monkeypatch, capsys):
    configured(GOOD)
    put(reading(99, 10_080, NOW + DAY, NOW - 10))
    api = Teller()
    monkeypatch.setattr(notices, "_comms", lambda: api)
    notices.run(now=NOW, dry_run=True)
    assert api.retries == 0 and api.calls[0][2]["dry_run"] is True
    assert capsys.readouterr().out == "preview\n"
    assert not notices.path().exists()


def test_fractional_marks_that_round_alike_both_fire():
    configured(GOOD.replace("percent = 95", "percent = 95.1") + '''
[[notice]]
harness = "claude"
window = "7d"
kind = "mark"
percent = 95.2
to = ["one"]
''')
    put(reading(99, 10_080, NOW + DAY, NOW - 10))
    notices.run(now=NOW)
    firings = notices.read_record()["firings"]
    assert [item["percent"] for item in firings] == [95.1, 95.2]
    assert [item["key"][3] for item in firings] == ["95.1", "95.2"]
    assert all("99%" in item["text"] for item in firings)


def test_firing_key_keeps_the_configured_percent_exactly():
    def key(percent):
        row = settings.Notice(harness="claude", window="7d", kind="mark", percent=percent)
        return notices._firing_key(row, NOW)

    assert key(95) == key(95.0)
    assert key(95.1) != key(95.2)
    assert key(0)[3] == "0" and key(0.0) == key(0)


def teller_api():
    from moxi import modules

    return modules.load("comms", interface=4).api


def real_told(key, sends, *, state, reached=(), why="", text="x"):
    return teller_api().Told(
        key=tuple(key), module="usage", name="usage", text=text,
        first_at=datetime.datetime.fromtimestamp(NOW, datetime.timezone.utc),
        bound_s=3600.0, keep_days=8, sends=tuple(sends), state=state,
        why=why, reached=tuple(reached))


def real_send(to, *, state="sent", outcomes=("sent",)):
    api = teller_api()
    at = datetime.datetime.fromtimestamp(NOW, datetime.timezone.utc)
    return api.Send(to=tuple(to), state=state,
                    tries=tuple(api.Try(n=i + 1, at=at, outcome=word)
                                for i, word in enumerate(outcomes)))


def test_copy_waits_for_unresolved_recipients_then_follows_on_a_later_pass(monkeypatch):
    configured(GOOD.replace("tell_live_agents = true", 'to = ["one"]')
               + 'copy_to = ["copy"]\n')
    put(reading(99, 10_080, NOW + DAY, NOW - 10))

    class Delayed:
        def __init__(self):
            self.calls = []
            self.records = ()

        def retry_told(self, module):
            return ()

        def told_records(self, module):
            return self.records

        def tell(self, module, name, **kw):
            self.calls.append((module, name, kw))
            if kw["key"][-1] == "copy":
                return real_told(kw["key"], [real_send(("copy",))], state="sent",
                                 reached=("copy",), text=kw["text"])
            return real_told(kw["key"], [], state="trying", why="resolving the recipients",
                             text=kw["text"])

    api = Delayed()
    monkeypatch.setattr(notices, "_comms", lambda: api)
    notices.run(now=NOW)
    assert len(api.calls) == 1
    firing = notices.read_record()["firings"][0]
    assert firing["delivery"]["state"] == "trying" and "copy_delivery" not in firing
    key = firing["key"]
    api.records = (real_told(key, [real_send(("one",))], state="sent", reached=("one",)),)
    notices.run(now=NOW + 10)
    assert len(api.calls) == 2
    assert api.calls[1][2]["key"][-1] == "copy"
    assert "Told one." in api.calls[1][2]["text"]
    firing = notices.read_record()["firings"][0]
    assert firing["delivery"]["reached"] == ["one"] and "copy_delivery" in firing
    notices.run(now=NOW + 20)
    assert len(api.calls) == 2


def test_owed_copy_goes_when_the_same_pass_fires_a_new_period(monkeypatch):
    configured(GOOD.replace("tell_live_agents = true", 'to = ["one"]')
               + 'copy_to = ["copy"]\n')
    first_reset = NOW + 100
    put(reading(99, 10_080, first_reset, NOW - 10))

    class Rollover:
        def __init__(self):
            self.calls = []
            self.records = ()
            self.resolved = False

        def retry_told(self, module):
            return ()

        def told_records(self, module):
            return self.records

        def tell(self, module, name, **kw):
            self.calls.append((module, name, kw))
            if kw["key"][-1] == "copy":
                return real_told(kw["key"], [real_send(("copy",))], state="sent",
                                 reached=("copy",), text=kw["text"])
            if self.resolved:
                return real_told(kw["key"], [real_send(("one",))], state="sent",
                                 reached=("one",), text=kw["text"])
            return real_told(kw["key"], [], state="trying", why="resolving the recipient",
                             text=kw["text"])

    api = Rollover()
    monkeypatch.setattr(notices, "_comms", lambda: api)
    notices.run(now=NOW)
    old_key = notices.read_record()["firings"][0]["key"]
    api.records = (real_told(old_key, [real_send(("one",))], state="sent",
                             reached=("one",)),)
    api.resolved = True
    put(reading(99, 10_080, first_reset + WEEK, NOW + 290), now=NOW + 300)

    notices.run(now=NOW + 300)

    firings = notices.read_record()["firings"]
    assert len(firings) == 2
    assert all("copy_delivery" in firing for firing in firings)
    assert [call[2]["key"] for call in api.calls[1:]] == [
        tuple(old_key) + ("copy",),
        tuple(firings[1]["key"]),
        tuple(firings[1]["key"]) + ("copy",),
    ]


def test_copy_follows_a_completed_resolution_with_nobody_to_tell(monkeypatch):
    configured(GOOD.replace("tell_live_agents = true", 'to = ["one"]')
               + 'copy_to = ["copy"]\n')
    put(reading(99, 10_080, NOW + DAY, NOW - 10))

    class Nobody:
        def __init__(self):
            self.calls = []

        def retry_told(self, module):
            return ()

        def told_records(self, module):
            return ()

        def tell(self, module, name, **kw):
            self.calls.append((module, name, kw))
            if kw["key"][-1] == "copy":
                return real_told(kw["key"], [real_send(("copy",))], state="sent",
                                 reached=("copy",), text=kw["text"])
            return real_told(kw["key"], [], state="nobody", why="no recipient resolved",
                             text=kw["text"])

    api = Nobody()
    monkeypatch.setattr(notices, "_comms", lambda: api)
    notices.run(now=NOW)
    assert len(api.calls) == 2 and "Told no one." in api.calls[1][2]["text"]


def test_dry_run_previews_the_first_message_and_its_copy(monkeypatch, capsys):
    configured(GOOD + 'copy_to = ["copy"]\n')
    put(reading(99, 10_080, NOW + DAY, NOW - 10))

    class DryTeller(Teller):
        def tell(self, module, name, **kw):
            self.calls.append((module, name, kw))
            names = tuple(kw["to"])
            sends = [teller_api().Send(to=(one,), state="would-send") for one in names]
            return real_told(kw["key"], sends, state="would-send", text=kw["text"])

    api = DryTeller()
    monkeypatch.setattr(notices, "_comms", lambda: api)
    notices.run(now=NOW, dry_run=True)
    assert len(api.calls) == 2
    assert all(call[2]["dry_run"] is True for call in api.calls)
    assert api.calls[1][2]["key"][-1] == "copy"
    out = capsys.readouterr().out
    assert out.count("would tell") == 2 and "Told one" not in out
    assert not notices.path().exists()


def test_an_idle_pass_persists_pruning_past_eight_days():
    configured(GOOD)
    notices.path().parent.mkdir(parents=True, exist_ok=True)
    notices.path().write_text(json.dumps({
        "v": 1, "checks": [],
        "firings": [{"key": ["old"], "fired_epoch": NOW - 9 * DAY}]}))
    notices.run(now=NOW)
    assert notices.read_record()["firings"] == []


def test_a_pass_after_every_row_was_removed_persists_pruning():
    write_config("[notices]\nenabled = true\n")
    notices.path().parent.mkdir(parents=True, exist_ok=True)
    notices.path().write_text(json.dumps({
        "v": 1, "checks": [],
        "firings": [{"key": ["old"], "fired_epoch": NOW - 9 * DAY}]}))
    notices.run(now=NOW)
    assert notices.read_record()["firings"] == []


def test_a_later_run_recovers_an_outcome_the_teller_already_has(monkeypatch):
    configured(GOOD)
    reset = NOW + DAY
    put(reading(99, 10_080, reset, NOW - 10))
    api = Teller()
    monkeypatch.setattr(notices, "_comms", lambda: api)

    firing = notices._record(parsed()[0], notices.Candidate(reset, 99), now=NOW,
                             env=None, dry_run=False, comms_absent=False)
    api.records = (told(firing["key"], [send(("one",))], reached=("one",)),)
    notices.run(now=NOW + 10)
    record = notices.read_record()
    assert record["firings"][0]["delivery"]["reached"] == ["one"]
    assert api.calls == []


def test_time_words_follow_the_cores_non_utc_setting():
    from moxi_dev.testing import time_settings

    time_settings("Asia/Kolkata", "24-hour")
    configured(GOOD)
    reset = 1_793_508_600.0  # 2026-11-01 04:50 UTC, 10:20 in the configured zone
    put(reading(99, 10_080, reset, NOW - 10))
    notices.run(now=NOW)
    text = notices.read_record()["firings"][0]["text"]
    assert "Sun 2026-11-01 10:20" in text and "04:50" not in text


def doctor_row(monkeypatch, *, comms=True, cache=True, kind="absent"):
    states = {"comms": comms, "cache": cache}
    monkeypatch.setattr(doctor, "_optional_module",
                        lambda name, **kw: (states[name], None if states[name] else kind,
                                            "is absent"))
    return doctor.notices_row()


#: What a notices row says of comms, and of cache, for each way it can't use them.
COMMS_SAID = {
    "absent": ("comms is not installed", "Install comms",
               "moxi install usage --with comms"),
    "old": ("the installed comms is too old", "Upgrade moxi-comms", None),
    "broken": ("comms cannot be loaded", "See why comms does not load", "moxi doctor comms"),
}
CACHE_SAID = {
    "absent": ("cache is not installed", "Install cache", "moxi install cache"),
    "old": ("the installed cache is too old", "Upgrade moxi-cache", None),
    "broken": ("cache cannot be loaded", "See why cache does not load", "moxi doctor cache"),
}


@pytest.mark.parametrize("kind", COMMS_SAID)
def test_doctor_says_why_comms_cannot_send_and_what_to_do(monkeypatch, kind):
    write_config("[notices]\nenabled = true\n")
    found = doctor_row(monkeypatch, comms=False, kind=kind)
    since, words, line = COMMS_SAID[kind]
    assert found.state == "warn" and "recorded but not sent" in found.detail
    assert (found.problem, found.fix_words, found.fix_command) == (
        f"Limit notices are recorded but not sent, since {since}", words, line)


@pytest.mark.parametrize("kind", CACHE_SAID)
def test_doctor_says_why_cache_cannot_check_and_what_to_do(monkeypatch, kind):
    write_config("[notices]\nenabled = true\n")
    found = doctor_row(monkeypatch, cache=False, kind=kind)
    since, words, line = CACHE_SAID[kind]
    assert found.state == "warn" and "wake a cold session" in found.detail
    assert (found.problem, found.fix_words, found.fix_command) == (
        f"A notice may wake a session whose cache has gone cold, since {since}", words,
        line)


@pytest.mark.parametrize("kind", ["absent", "old", "broken"])
def test_the_optional_module_says_which_way_it_cannot_be_used(monkeypatch, kind):
    real = modules.load

    def load(name, *, interface=None):
        if name != "comms":
            return real(name, interface=interface)
        if kind == "absent":
            return SimpleNamespace(ok=False, state=modules.ABSENT, reason=None, api=None)
        if interface is None:
            return SimpleNamespace(ok=kind != "broken", state=modules.PRESENT
                                   if kind != "broken" else modules.BROKEN,
                                   interfaces=frozenset({1, 2, 3}), reason=None, api=None)
        return SimpleNamespace(ok=False, state=modules.BROKEN, reason="it broke", api=None)

    monkeypatch.setattr(modules, "load", load)
    api, found, _why = doctor._optional_module("comms", interface=4)
    assert api is None
    assert found == kind


def test_doctor_says_notices_are_off(monkeypatch):
    found = doctor_row(monkeypatch)
    assert found.state == "off" and "off" in found.detail


def test_doctor_says_comms_absent_means_recorded_not_sent(monkeypatch):
    write_config("[notices]\nenabled = true\n")
    found = doctor_row(monkeypatch, comms=False)
    assert found.state == "warn" and "recorded but not sent" in found.detail
    assert (found.problem, found.fix_words, found.fix_command) == (
        "Limit notices are recorded but not sent, since comms is not installed",
        "Install comms", "moxi install usage --with comms")


def test_doctor_says_cache_absent_may_wake_a_cold_session(monkeypatch):
    write_config("[notices]\nenabled = true\n")
    found = doctor_row(monkeypatch, cache=False)
    assert found.state == "warn" and "wake a cold session" in found.detail


def write_notice_record(*firings):
    notices.path().parent.mkdir(parents=True, exist_ok=True)
    notices.path().write_text(json.dumps({"v": 1, "checks": [],
                                          "firings": list(firings)}))


def test_doctor_names_a_refused_send(monkeypatch):
    write_config("[notices]\nenabled = true\n")
    write_notice_record({"harness": "claude", "window": "7d", "kind": "mark",
                         "delivery": {"state": "incomplete", "reached": [], "sends": [
                             {"state": "refused", "outcomes": ["refused"]}]}})
    found = doctor_row(monkeypatch)
    assert found.state == "warn" and "refused" in found.detail
    assert (found.problem, found.fix_words, found.fix_command) == (
        "Comms refused a limit notice, so it did not reach its recipient",
        "See what comms' own checks find", "moxi doctor comms")
    write_notice_record(*[{"harness": "claude", "window": "7d", "kind": "mark",
                           "delivery": {"state": "incomplete", "reached": [], "sends": [
                               {"state": "refused", "outcomes": ["refused"]}]}}] * 2)
    assert doctor_row(monkeypatch).problem == (
        "Comms refused some limit notices, so they did not reach their recipients")


def test_doctor_names_a_firing_with_no_outcome(monkeypatch):
    write_config("[notices]\nenabled = true\n")
    write_notice_record({"harness": "codex", "window": "5h", "kind": "reset"})
    found = doctor_row(monkeypatch)
    assert found.state == "warn" and "no outcome" in found.detail
    assert (found.problem, found.fix_words, found.fix_command) == (
        "A limit notice has no outcome from comms, so whether it arrived is unknown",
        "See what comms' own checks find", "moxi doctor comms")
    write_notice_record({"harness": "codex", "window": "5h", "kind": "reset"},
                        {"harness": "claude", "window": "7d", "kind": "reset"})
    assert doctor_row(monkeypatch).problem == (
        "Some limit notices have no outcome from comms, so whether they arrived is unknown")


def test_doctor_says_an_unreadable_notice_record_leaves_what_was_sent_unknown(monkeypatch):
    write_config("[notices]\nenabled = true\n")
    notices.path().parent.mkdir(parents=True, exist_ok=True)
    notices.path().write_text("{not json")
    found = doctor_row(monkeypatch)
    assert found.state == "warn" and "not JSON" in found.detail
    assert (found.problem, found.fix_words, found.fix_command, found.fix) == (
        "Usage's record of limit notices cannot be read, so which were sent is unknown",
        None, None, None)


def test_doctor_names_a_configured_window_the_reader_does_not_give(monkeypatch):
    configured(GOOD.replace('window = "7d"', 'window = "60m"'))
    found = doctor_row(monkeypatch)
    assert found.state == "warn" and "claude 60m" in found.detail
    assert (found.problem, found.fix_words, found.fix_command) == (
        "A notice row names a window its harness does not report, so it never fires",
        "Correct the window of each notice row the detail names, in usage's settings",
        "moxi config usage")


def test_doctor_flags_a_trying_delivery_with_no_sends(monkeypatch):
    write_config("[notices]\nenabled = true\n")
    write_notice_record({"harness": "claude", "window": "7d", "kind": "mark",
                         "delivery": {"state": "trying", "why": "resolving the recipients",
                                      "reached": [], "sends": []}})
    found = doctor_row(monkeypatch)
    assert found.state == "warn" and "no outcome" in found.detail
    assert "resolving the recipients" in found.detail
    assert found.problem == ("A limit notice has no outcome from comms, so whether it "
                             "arrived is unknown")
    assert (found.fix_words, found.fix_command) == ("See what comms' own checks find",
                                                    "moxi doctor comms")


def test_doctor_flags_a_failed_recipient_lookup_with_no_sends(monkeypatch):
    write_config("[notices]\nenabled = true\n")
    write_notice_record({"harness": "claude", "window": "7d", "kind": "mark",
                         "delivery": {"state": "incomplete",
                                      "why": "recipient lookup broke",
                                      "reached": [], "sends": []}})
    found = doctor_row(monkeypatch)
    assert found.state == "warn" and "no outcome" in found.detail
    assert "recipient lookup broke" in found.detail
    assert found.problem == ("A limit notice has no outcome from comms, so whether it "
                             "arrived is unknown")
    assert (found.fix_words, found.fix_command) == ("See what comms' own checks find",
                                                    "moxi doctor comms")


def test_doctor_does_not_flag_a_completed_nobody_delivery(monkeypatch):
    write_config("[notices]\nenabled = true\n")
    write_notice_record({"harness": "claude", "window": "7d", "kind": "mark",
                         "delivery": {"state": "nobody", "why": "no recipient resolved",
                                      "reached": [], "sends": []}})
    found = doctor_row(monkeypatch)
    assert "no outcome" not in found.detail


def test_doctor_is_ok_when_delivery_is_ready(monkeypatch):
    configured(GOOD)
    write_notice_record({"harness": "claude", "window": "7d", "kind": "mark",
                         "delivery": {"state": "sent", "reached": ["one"], "sends": [
                             {"state": "sent", "outcomes": ["sent"]}]}})
    found = doctor_row(monkeypatch)
    assert found.state == "ok" and "1 row" in found.detail and "1 firing" in found.detail


def test_doctor_counts_notice_rows_and_names_each_barred_recipient(monkeypatch):
    interrupt = GOOD + 'interrupt = true\ncopy_to = ["observer"]\n'
    directed = GOOD.replace("percent = 95", "percent = 90").replace(
        "tell_live_agents = true", 'tell_directors = true\ntell_queue_owner = true\n'
                                  'to = ["two@project"]\ninterrupt = true')
    configured(interrupt + directed + GOOD.replace("percent = 95", "percent = 80"))
    calls = []

    def check(name, routes, *, timeout_s):
        calls.append((name, routes, timeout_s))
        return (("one",), ("one", "two@project"))

    found = doctor_row(monkeypatch, comms=SimpleNamespace(check_tell_steering=check))
    assert calls == [(notices.MODULE, [
        dict(to=(), to_live_agents=True, to_directors=False),
        dict(to=("two@project",), to_live_agents=False, to_directors=True,
             to_queue_owner=True),
    ], doctor.NOTICE_STEERING_READ_S)]
    assert found.state == "warn"
    assert "2 notice rows" in found.detail and found.detail.endswith("one, two@project")
    assert '`steered_by = "anyone"`' in found.fix and "Remove `interrupt`" in found.fix


def test_doctor_does_not_check_steering_for_ordinary_notices(monkeypatch):
    configured(GOOD)

    def check(*args, **kwargs):
        pytest.fail("a notice without interrupt needs no steering check")

    found = doctor_row(monkeypatch, comms=SimpleNamespace(check_tell_steering=check))
    assert found.state == "ok"


def test_doctor_is_quiet_when_comms_reports_no_denial(monkeypatch):
    configured(GOOD + "interrupt = true\n")
    found = doctor_row(monkeypatch, comms=SimpleNamespace(
        check_tell_steering=lambda *args, **kw: ()))
    assert found.state == "ok"


def test_doctor_is_quiet_about_steering_with_an_older_comms(monkeypatch):
    configured(GOOD + "interrupt = true\n")
    found = doctor_row(monkeypatch, comms=SimpleNamespace())
    assert found.state == "ok"


def test_doctor_reports_a_missing_window_before_checking_steering(monkeypatch):
    configured(GOOD.replace('window = "7d"', 'window = "60m"') + "interrupt = true\n")

    def check(*args, **kwargs):
        pytest.fail("the missing window takes precedence")

    found = doctor_row(monkeypatch, comms=SimpleNamespace(check_tell_steering=check))
    assert found.state == "warn" and "claude 60m" in found.detail


OWNER_ONLY = GOOD.replace("tell_live_agents = true", "tell_queue_owner = true")


def test_a_row_naming_only_the_queue_owner_passes_the_check():
    settings.check(OWNER_ONLY)
    (row,) = parsed(OWNER_ONLY)
    assert row.tell_queue_owner and not row.to and not row.tell_live_agents
    (plain,) = parsed()
    assert plain.tell_queue_owner is False


def test_the_queue_owner_row_reaches_the_teller_as_to_queue_owner(monkeypatch):
    configured(OWNER_ONLY)
    put(reading(99, 10_080, NOW + DAY, NOW - 10))
    api = Teller()
    api.queue_owner = lambda: "owner"
    monkeypatch.setattr(notices, "_comms", lambda: api)
    notices.run(now=NOW)
    [(_, _, call)] = api.calls
    assert call["to_queue_owner"] is True and tuple(call["to"]) == ()


def test_a_row_without_the_queue_owner_does_not_pass_it(monkeypatch):
    configured(GOOD.replace("tell_live_agents = true", 'to = ["one"]'))
    put(reading(99, 10_080, NOW + DAY, NOW - 10))
    api = Teller()
    api.queue_owner = lambda: "owner"
    monkeypatch.setattr(notices, "_comms", lambda: api)
    notices.run(now=NOW)
    [(_, _, call)] = api.calls
    assert "to_queue_owner" not in call


def test_a_queue_owner_row_against_a_comms_without_the_route_is_recorded(monkeypatch):
    configured(OWNER_ONLY)
    put(reading(99, 10_080, NOW + DAY, NOW - 10))
    api = Teller()
    monkeypatch.setattr(notices, "_comms", lambda: api)
    notices.run(now=NOW)
    assert api.calls == []
    assert notices.read_record()["firings"][0]["delivery"]["state"] == "comms-absent"


_LOAD_COMMS = notices._comms


def test_the_teller_is_loaded_at_the_queue_owner_interface_first(monkeypatch):
    from moxi import modules

    asked = []
    api = Teller()

    def load(name, *, interface):
        asked.append((name, interface))
        return SimpleNamespace(ok=interface == 4, api=api if interface == 4 else None)

    monkeypatch.setattr(modules, "load", load)
    assert _LOAD_COMMS() is api
    assert asked == [("comms", 5), ("comms", 4)]
