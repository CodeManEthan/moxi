"""The safety limit read from outside a session: `api.session_safety`, `SessionSafety` and
the interface that offers them. Sessions are test_mark's; NARROW's window is 200,000, so a
limit of 60% sits at 120,000 and the lead's mark, 70%, at 140,000."""

import pytest

from moxi import modules
from moxi_usage import api, mark, marks, safety

from test_mark_safety import AT_60, LIMIT, fresh, heard, on_disk, settled, stamped
from test_mark import NARROW, NOBODY, SESSION, Session, S, P

assert fresh                       # the autouse fixture, imported so it runs here


def read(stamps=AT_60, **kwargs):
    """The session read under the test's own environment with `stamps`."""
    return api.session_safety(SESSION, harness="claude", env=stamped(stamps), **kwargs)


def test_the_interface_offers_the_safety_limit():
    found = modules.load("usage", interface=21)
    assert found.ok, found.reason
    assert found.api.SAFETY_AT_ENV == mark.SAFETY_AT_ENV == "MOXI_USAGE_SAFETY_AT"
    assert found.api.session_safety is safety.session_safety
    assert found.api.SessionSafety is safety.SessionSafety
    assert found.api.safety_limit_percent is safety.safety_limit_percent
    assert {"SAFETY_AT_ENV", "SessionSafety", "safety_limit_percent",
            "session_safety"} <= set(found.api.__all__)
    assert "MOXI_USAGE_SAFETY_AT" in found.session_env


def test_without_a_stamp_there_is_nothing_to_read():
    Session().context(LIMIT, model=NARROW)
    assert read({}) is None
    assert read({"MOXI_USAGE_SAFETY_AT": "off"}) is None


def test_a_session_under_the_lead_mark_with_no_file_has_no_rise_and_no_fold(monkeypatch):
    s = Session()
    for tokens in (S, S, S, S, 130_000):
        s.context(tokens, read=P, model=NARROW)
    monkeypatch.setattr(marks, "session_restart_point",
                        lambda *a, **k: pytest.fail("folded under n + 10"))
    found = read()
    assert (found.limit_percent, found.lead_percent, found.tokens, found.window) == (
        60, 70, 130_000, 200_000)
    assert found.percent == 65.0 and not found.is_past_lead
    assert (found.rise, found.told, found.told_percent, found.words) == (None, None, None,
                                                                         None)


def test_only_a_session_with_no_file_goes_by_its_cycle():
    s = Session()
    for tokens in (S, S, S, S, 140_000):
        s.context(tokens, read=P, model=NARROW)
    found = read()
    cycle = api.session_restart_point(SESSION, harness="claude").point.cycle
    assert found.is_past_lead and found.rise == f"cycle-{cycle}" and found.told is None
    assert found.as_dict()["told"] is None
    assert mark.on_tool(s.event(env=stamped(AT_60))) is None     # the listener's file
    assert read().rise == on_disk()[mark.ARMED_AT_KEY]


def test_the_rise_is_the_files_time_unchanged_by_a_firing_and_a_restart():
    s = settled()
    rise = on_disk()[mark.ARMED_AT_KEY]
    found = read()
    assert (found.rise, found.told, found.is_past_lead) == (rise, False, False)
    assert heard(s, 142_000) == safety.line(142_000, 200_000, 60, words=None, env=AT_60)
    found = read()
    assert (found.rise, found.told, found.told_percent, found.is_past_lead) == (
        rise, True, 71, True)
    mark.reset()                                         # a new endpoint process
    assert heard(s, None) is None and heard(s, None) is None
    assert read().rise == rise and read().told


def test_a_compaction_from_75_to_50_percent_is_a_new_rise_not_yet_told():
    s = settled()
    assert heard(s, 150_000) is not None
    rise = read().rise
    s.t.compaction(pre_tokens=150_000)
    s.context(100_000, read=P, model=NARROW)
    assert heard(s, None) is None
    found = read()
    assert found.rise > rise and found.told is False and found.told_percent is None
    assert heard(s, 141_000) is not None
    found = read()
    assert found.told and found.told_percent == 70 and found.is_past_lead


def test_a_resume_is_a_new_rise():
    s = settled()
    assert heard(s, 150_000) is not None
    rise = read().rise
    mark.gone(s.event(env=stamped(AT_60)))
    found = read()
    assert found.rise.startswith("cycle-") and found.told is None
    assert heard(s, None) is None                        # the first read catches up
    assert read().rise > rise and read().told is False
    assert heard(s, None) is not None
    assert read().told


def test_an_assumed_window_is_read_with_its_words():
    s = settled(model=NOBODY)
    assert heard(s, 140_000, model=NOBODY) is not None
    found = read()
    assert found.window == 200_000 and found.is_past_lead and found.told
    assert found.words.startswith("estimated from an assumed 200,000-token window;")
    assert found.as_dict()["words"] == found.words


def test_a_session_that_cant_be_read_says_why():
    found = read()
    assert found.tokens is api.UNKNOWN and found.reason and not found.is_past_lead
    assert found.rise is None and found.told is None
    assert "tokens" in found.as_dict()["unknown"]
