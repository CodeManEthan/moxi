"""`moxi usage room HARNESS`: the room answer, its exit code, and a refused rule's shape.

No test starts Codex. A pull through turns is the fake `turns` fixture.
"""

import json
import time
from types import SimpleNamespace

import pytest

from moxi_usage import cli, limits, readings
from moxi_usage.readings import Reading

from conftest import write_config

HOUR = 3600.0


@pytest.fixture(autouse=True)
def turns(monkeypatch):
    """turns installed, with a pull that must not be reached unless a test says so."""
    state = SimpleNamespace(available=True, calls=[], answer=None, why=None)

    def pull(*, timeout_s):
        state.calls.append(timeout_s)
        if isinstance(state.answer, BaseException):
            raise state.answer
        return state.answer

    def puller():
        if state.why is not None:
            return None, state.why
        return pull, None

    monkeypatch.setattr(limits, "_turns_available", lambda: state.available)
    monkeypatch.setattr(limits, "_puller", puller)
    return state


def put(*found):
    now = time.time()
    conn = readings.open_store()
    try:
        readings.store(conn, found, now=now, days=8)
    finally:
        conn.close()


def claude(used, observed, *, minutes=300, resets_in=2 * HOUR):
    now = time.time()
    slot = {300: "five_hour", 10080: "seven_day"}[minutes]
    return Reading("claude", "plan", minutes, slot, used, now + resets_in, observed,
                   "session-usage", "s1")


def codex(used, observed, *, minutes=300):
    now = time.time()
    slot = {300: "primary", 10080: "secondary"}[minutes]
    return Reading("codex", "codex", minutes, slot, used, now + 2 * HOUR, observed,
                   "rollout", "t1")


def test_no_marks_is_room_and_reads_no_store(capsys):
    assert cli.main(["room", "claude"]) == 0
    assert capsys.readouterr().out == "claude has no limit rule, so it has room.\n"
    assert not readings.path().exists()
    assert cli.main(["room", "claude", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["has_room"] is True and data["reason"] == "no-rule"
    assert data["wrap"] is False and data["windows"] == []
    assert not readings.path().exists()


def test_no_marks_does_not_need_a_readable_config(capsys):
    write_config("[limits]\nhistory_days = 'eight'\n")
    assert cli.main(["room", "claude"]) == 0
    assert capsys.readouterr().out == "claude has no limit rule, so it has room.\n"


def test_an_over_mark_exits_1_and_a_wrap_mark_prints_wrap(capsys):
    now = time.time()
    put(claude(95.0, now - 60))
    assert cli.main(["room", "claude", "--mark", "5h=90", "--wrap", "5h=92",
                     "--no-pull"]) == 1
    lines = capsys.readouterr().out.splitlines()
    assert "at or past 90%" in lines[0]
    assert lines[1] == "wrap"


def test_room_with_a_wrap_mark_over_exits_0_and_prints_wrap(capsys):
    now = time.time()
    put(claude(93.0, now - 60))
    assert cli.main(["room", "claude", "--mark", "5h=97", "--wrap", "5h=92",
                     "--no-pull"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0].startswith("claude has room.")
    assert lines[1] == "wrap"


def test_a_refused_shape_exits_2_and_prints_every_problem(capsys):
    assert cli.main(["room", "claude", "--mark", "5h=200", "--pace", "7d=0",
                     "--json"]) == 2
    said = capsys.readouterr()
    assert said.out == ""
    assert said.err.splitlines() == [
        "marks[0].percent: a percent is a number from 0 to 100",
        "marks[1].pace: a pace is a number above 0",
    ]


def test_a_flag_that_is_not_a_pair_is_refused_with_the_other_problems(capsys):
    assert cli.main(["room", "claude", "--mark", "5h", "--wrap", "7d=200"]) == 2
    assert capsys.readouterr().err.splitlines() == [
        "mark: '5h' is not WINDOW=NUMBER",
        "wrap_marks[0].percent: a percent is a number from 0 to 100",
    ]


def test_a_harness_with_no_reader_is_no_room(capsys):
    assert cli.main(["room", "grok", "--mark", "5h=90", "--no-pull"]) == 1
    said = capsys.readouterr()
    assert said.err == ""
    assert said.out == "grok has no reader, so a limit rule cannot be read\n"
    assert not readings.path().exists()


def test_an_unread_window_says_the_harness_has_not_reported_it(capsys):
    assert cli.main(["room", "claude", "--mark", "5h=90", "--no-pull"]) == 1
    assert capsys.readouterr().out == (
        "claude 5h: no Claude session has reported this window in the last 8 days, "
        "so there is no room until it reports.\n")
    assert cli.main(["room", "codex", "--mark", "7d=90", "--no-pull"]) == 1
    assert "no Codex reading of this window in the last 8 days" in capsys.readouterr().out


def test_go_on_a_stale_reading_that_is_under_has_room(capsys):
    now = time.time()
    put(claude(10.0, now - 1000))
    assert cli.main(["room", "claude", "--mark", "5h=90", "--when-unknown", "go",
                     "--no-pull", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["has_room"] is True and data["reason"] == "stale"
    assert "The rule says go, so it has room." in data["why"]


def test_wait_on_a_stale_reading_that_is_under_has_no_room(capsys):
    now = time.time()
    put(claude(10.0, now - 1000))
    assert cli.main(["room", "claude", "--mark", "5h=90", "--no-pull"]) == 1
    out = capsys.readouterr().out
    assert "past limits.max_age_s" in out
    assert "There is no room until a newer reading." in out


def test_mark_flags_keep_the_order_they_were_given(capsys):
    assert cli.main(["room", "claude", "--pace", "7d=2.8", "--wrap", "5h=92",
                     "--mark", "5h=90", "--no-pull", "--json"]) == 1
    data = json.loads(capsys.readouterr().out)
    assert [(item["window"], item["kind"], item["pace"], item["percent"])
            for item in data["windows"]] == [
                ("7d", "mark", 2.8, None),
                ("5h", "mark", None, 90.0),
                ("5h", "wrap", None, 92.0),
            ]


def test_no_pull_leaves_a_due_codex_reading_and_a_pull_refreshes_it(capsys, turns):
    now = time.time()
    put(codex(5.0, now - 700))
    assert cli.main(["room", "codex", "--mark", "5h=10", "--no-pull"]) == 0
    assert turns.calls == []
    assert "has room" in capsys.readouterr().out
    turns.answer = SimpleNamespace(
        payload={"rateLimits": {"limitId": "codex", "planType": "pro",
                                "primary": {"usedPercent": 12.0, "windowDurationMins": 300,
                                            "resetsAt": now + HOUR},
                                "secondary": {"usedPercent": 33.0,
                                              "windowDurationMins": 10080,
                                              "resetsAt": now + 24 * HOUR}}},
        received_at=now - 1, via="host")
    assert cli.main(["room", "codex", "--mark", "5h=10"]) == 1
    assert turns.calls == [3.0]
    assert "at or past 10%" in capsys.readouterr().out


def test_a_bad_config_exits_2_when_the_rule_is_read(capsys):
    write_config("[limits]\nhistory_days = 'eight'\n")
    assert cli.main(["room", "claude", "--mark", "5h=90", "--no-pull"]) == 2
    assert "history_days" in capsys.readouterr().err


def test_a_readings_store_newer_than_this_usage_exits_3(capsys):
    import moxi.store

    now = time.time()
    put(claude(10.0, now - 60))
    conn = moxi.store.connect(readings.path(), create=False)
    try:
        conn.execute("PRAGMA user_version = 99")
        conn.commit()
    finally:
        conn.close()
    assert cli.main(["room", "claude", "--mark", "5h=90", "--no-pull"]) == 3
    assert "newer" in capsys.readouterr().err


def test_a_missing_harness_or_a_bad_when_unknown_is_argparse(capsys):
    with pytest.raises(SystemExit) as missing:
        cli.main(["room"])
    assert missing.value.code == 2
    with pytest.raises(SystemExit) as later:
        cli.main(["room", "claude", "--when-unknown", "later"])
    assert later.value.code == 2
    capsys.readouterr()
