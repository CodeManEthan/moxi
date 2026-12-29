"""The watcher's `HEALTH` target (`moxi_cache.health.check`): the row `moxi doctor` shows
for cache's `watch` daemon. The records and the reading are written into the test's own
cache home; the watcher's unit is read through `moxi.units.status`, which these tests
stand in for, so no supervisor is reached."""

from __future__ import annotations

import json
import os
import time

import pytest
from moxi import doctor, modules, paths, units
from moxi_dev.testing import timed_slack
from moxi_cache import health, records

#: 14:30 UTC, so in every zone the times a row words lie on the same local day.
NOW = 1_800_023_400.0
OLD = NOW - health.OLD_S - 60
YOUNG = NOW - 5 * 60
SIDS = [f"{n:08x}-1111-4111-8111-111111111111" for n in range(3)]


@pytest.fixture(autouse=True)
def unit_states(monkeypatch) -> list:
    """What `moxi.units.status` answers here: the rows a test puts in the list, read for
    module cache alone. Empty, the watcher has no unit."""
    rows: list = []

    def status(modules=None, **kw):
        assert modules == "cache" and not kw
        return list(rows)

    monkeypatch.setattr(units, "status", status)
    return rows


def _parts(row) -> tuple:
    return row.problem, row.fix_words, row.fix_command


NOT_READING = ("The cache watcher runs but cannot list Claude's sessions, so their clocks "
               "stand still")
RESTART_WORDS = ("Restart the cache watcher; without services, stop moxi cache watch and "
                 "start it again")


def _watch(state: str = "active", **kw) -> units.UnitState:
    return units.UnitState("cache", "watch", "daemon", "systemd", state, **kw)


def _reading(tick_at: float, listed_at: float | None, stale_after: float = 30,
             unread: list | None = None, uncovered: list | None = None) -> None:
    path = records.reading_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = {"v": 1, "pid": 7, "tick_at": tick_at, "listed_at": listed_at,
           "stale_after": stale_after}
    if unread is not None:
        doc["unread"] = unread
    if uncovered is not None:
        doc["uncovered"] = uncovered
    path.write_text(json.dumps(doc))


def _record(session: str, *, started: float | None = OLD, clock: bool = True,
            seen_at: float = NOW - 2, harness: str = "claude", kind: str = "unknown",
            code: str = "no-request") -> None:
    records_dir = records.record_dir()
    records_dir.mkdir(parents=True, exist_ok=True)
    rec = {"v": 1, "session": session, "harness": harness, "pid": 1,
           "kind": "warm" if clock else kind,
           "last_request": seen_at - 60 if clock else None, "ttl": 3600 if clock else None,
           "read_at": seen_at, "seen_at": seen_at,
           "code": None if clock else code, "warn_before": 900, "stale_after": 30,
           "asks": None, "process_started": started}
    (records_dir / f"{session}.json").write_text(json.dumps(rec))


def test_the_announcement_names_the_watch_daemons_health():
    found = modules.load("cache")
    assert "watch" in found.daemons
    assert found.health == {"watch": "moxi_cache.health:check"}


def test_the_announcement_gives_the_short_line_and_the_watchers_words():
    found = modules.load("cache")
    assert found.ok, found.reason
    assert (found.announces, found.short_summary) == (
        6, "when a session's prompt cache goes cold")
    watch = found.daemons["watch"]
    assert watch["title"] == "Cache watcher"
    assert watch["purpose"] == ("Keeps a clock for each live session's prompt cache, and "
                                "acts when one is about to go cold.")
    assert watch["needed_by"] == ("Session cache clocks stand still, and no session is "
                                  "kept warm or recycled when its cache expires.")
    # The words ride along: no unit file and no digest changes with them.
    bare = {k: v for k, v in watch.items() if k not in ("title", "purpose", "needed_by")}
    assert units.digest(watch) == units.digest(bare)


def test_the_doctor_runs_it_as_the_watch_daemons_row():
    now = time.time()
    _reading(now, now)
    row = doctor.health("cache", "watch")
    assert (row.module, row.name, row.state) == ("cache", "daemon watch health", "ok")


def test_a_watcher_not_reading_fails_with_the_doctors_words(unit_states):
    _reading(NOW - 2, NOW - 600)
    unit_states.append(_watch(pid=7, log="journalctl --user -u moxi-cache-watch.service"))
    row = health.check(NOW)
    assert row.state == "fail"
    assert row.detail.startswith("the watcher is running but has not listed Claude's "
                                 "sessions since ")
    assert row.detail == health.watcher_line([], records.reading(), NOW)
    words = ("Read the watcher's log to see why: journalctl --user -u "
             "moxi-cache-watch.service; where Claude Code "
             "isn't used the watcher has nothing to list: stop it with moxi "
             "services stop cache/watch until the next login, or turn it off for "
             "good with moxi uninstall cache; either one also stops keep-warm "
             "and recycle on expiry for OpenCode and Codex launches")
    assert _parts(row) == (NOT_READING, words, None)
    assert row.fix == words


def test_a_watcher_that_never_listed_fails():
    _reading(NOW - 2, None)
    row = health.check(NOW)
    assert row.state == "fail" and "has never listed Claude's sessions" in row.detail
    assert _parts(row) == (
        NOT_READING, f"Run cache's own checks to see why; {health.NO_CLAUDE_CODE}",
        "moxi cache doctor")
    assert row.fix == f"{row.fix_words}. Run: moxi cache doctor"


def test_a_stopped_watcher_fails():
    _reading(NOW - 600, NOW - 600)
    _record(SIDS[0], seen_at=NOW - 600)
    row = health.check(NOW)
    assert row.state == "fail" and row.detail.startswith("the watcher stopped at ")
    assert _parts(row) == (
        "The cache watcher has stopped, so session clocks stand still and nothing acts "
        "when a cache expires", RESTART_WORDS, "moxi services restart cache/watch")
    assert row.fix == f"{RESTART_WORDS}. Run: moxi services restart cache/watch"


def test_no_reading_warns_only_after_ten_minutes_active(unit_states):
    unit_states.append(_watch(pid=7, since=NOW - health.FIRST_READING_S + 60))
    row = health.check(NOW)
    assert row.state == "ok" and "has written no reading yet" in row.detail
    unit_states[:] = [_watch(pid=7, since=NOW - health.FIRST_READING_S - 60)]
    row = health.check(NOW)
    assert row.state == "warn"
    assert row.detail.startswith("the watcher has been active for 11m and has written no "
                                 "reading")
    assert _parts(row) == (
        "The cache watcher has run for a while without writing what it reads, so it may "
        "be stuck", RESTART_WORDS, "moxi services restart cache/watch")


def test_no_reading_with_no_start_time_is_not_judged(unit_states):
    unit_states.append(_watch())
    assert health.check(NOW).state == "ok"
    unit_states[:] = []
    assert health.check(NOW).state == "ok"


def test_two_old_records_with_no_clock_fail():
    _reading(NOW - 2, NOW - 2)
    _record(SIDS[0], clock=False)
    _record(SIDS[1], clock=False)
    row = health.check(NOW)
    assert row.state == "fail"
    assert row.detail == (f"2 live session(s) started 30 minutes ago or more and none has a "
                          f"clock (no-request), so the timer asks nothing about them: "
                          f"{SIDS[0]}, {SIDS[1]}")
    assert _parts(row) == (
        "Two long-running sessions have no cache clock, so nothing keeps them warm or "
        "acts at expiry",
        f"Read the clock record of {SIDS[0]} to see why it has no clock",
        f"moxi cache read {SIDS[0]}")
    assert row.fix == f"{row.fix_words}. Run: moxi cache read {SIDS[0]}"


def test_three_old_records_with_no_clock_fail_as_several():
    _reading(NOW - 2, NOW - 2)
    for session in SIDS:
        _record(session, clock=False)
    row = health.check(NOW)
    assert row.state == "fail"
    assert row.problem == (
        "Several long-running sessions have no cache clock, so nothing keeps them warm "
        "or acts at expiry")


@pytest.mark.parametrize("harness, kind, code", [("opencode", "no-cache", "no-row"),
                                                  ("opencode", "no-cache", "free"),
                                                  ("opencode", "unknown", "no-source"),
                                                  ("opencode", "unknown", "no-pair"),
                                                  ("codex", "unknown", "no-source"),
                                                  ("codex", "unknown", "not-whole"),
                                                  ("codex", "unknown", "no-drift-record"),
                                                  ("claude", "no-cache", "unknown-harness")])
def test_records_whose_verdict_is_the_models_or_the_hosts_take_no_part(harness, kind, code):
    _reading(NOW - 2, NOW - 2)
    _record(SIDS[0], clock=False, harness=harness, kind=kind, code=code)
    _record(SIDS[1], clock=False, harness=harness, kind=kind, code=code)
    row = health.check(NOW)
    assert (row.state, row.detail) == ("ok", "2 live clock record(s), 0 with a clock")


def test_an_unknown_claude_record_still_takes_part_beside_an_opencode_one():
    _reading(NOW - 2, NOW - 2)
    _record(SIDS[0], clock=False)
    _record(SIDS[1], clock=False, harness="opencode", code="no-source")
    row = health.check(NOW)
    assert row.state == "warn" and row.detail.endswith(f": {SIDS[0]}")


def test_unknown_codex_records_take_no_part_beside_an_old_claude_one_that_does():
    _reading(NOW - 2, NOW - 2)
    _record(SIDS[0], clock=False)
    _record(SIDS[1], clock=False, harness="codex", code="not-whole")
    _record(SIDS[2], clock=False, harness="codex", code="no-source")
    row = health.check(NOW)
    assert row.state == "warn" and row.detail.endswith(f": {SIDS[0]}")


@pytest.mark.parametrize("live", [True, False], ids=["a live codex session", "none"])
def test_with_no_claude_code_a_live_hosted_codex_session_keeps_the_row_passing(live):
    """With no Claude Code no account is ever listed: the watcher's live record of a
    hosted Codex session shows it reads; with none, it reads nothing."""
    _reading(NOW - 2, None)
    if live:
        _record(SIDS[0], harness="codex", started=YOUNG)
    row = health.check(NOW)
    if live:
        assert (row.state, row.detail) == ("ok", "1 live clock record(s), 1 with a clock")
    else:
        assert row.state == "fail" and "has never listed Claude's sessions" in row.detail
        assert records.watching(records.reading(), health.load_records(),
                                NOW).outcome == records.NOT_READING


def test_the_not_reading_fix_says_what_stopping_the_watcher_turns_off():
    assert health.NO_CLAUDE_CODE.endswith(
        "either one also stops keep-warm and recycle on expiry for OpenCode and Codex "
        "launches")


def test_one_old_record_with_no_clock_warns():
    _reading(NOW - 2, NOW - 2)
    _record(SIDS[0], clock=False)
    row = health.check(NOW)
    assert row.state == "warn"
    assert _parts(row) == (
        "A long-running session has no cache clock, so nothing keeps it warm or acts at "
        "expiry",
        f"Read the clock record of {SIDS[0]} to see why it has no clock",
        f"moxi cache read {SIDS[0]}")


def test_young_records_with_no_clock_are_ok():
    _reading(NOW - 2, NOW - 2)
    _record(SIDS[0], clock=False, started=YOUNG)
    _record(SIDS[1], clock=False, started=YOUNG)
    _record(SIDS[2], clock=False, started=None)
    row = health.check(NOW)
    assert (row.state, row.detail) == ("ok", "3 live clock record(s), 0 with a clock")


def test_one_old_clock_is_enough():
    _reading(NOW - 2, NOW - 2)
    _record(SIDS[0], clock=False)
    _record(SIDS[1], clock=False)
    _record(SIDS[2])
    row = health.check(NOW)
    assert (row.state, row.detail) == ("ok", "3 live clock record(s), 1 with a clock")


SPARE = {"account": "spare", "name": "Spare", "reason": "`claude agents --json` exited 1"}


def test_an_account_whose_list_cant_be_read_warns_with_why():
    _reading(NOW - 2, NOW - 2, unread=[SPARE])
    _record(SIDS[0])
    row = health.check(NOW)
    assert row.state == "warn"
    assert _parts(row) == (
        "The cache watcher cannot list one watched account's live sessions, so their "
        "clocks stand still",
        "Check the account's home in the core's accounts list (moxi config moxi) and that "
        "claude agents --json runs with its CLAUDE_CONFIG_DIR", None)
    assert row.fix == row.fix_words == _capital(health.UNREAD_FIX)
    assert row.detail == ("cannot list the live sessions of account spare (Spare): "
                          "`claude agents --json` exited 1; their records stand still "
                          "while the other accounts' are written")
    line = health.watcher_line(health.load_records(), records.reading(), NOW)
    assert line.endswith("; cannot list the live sessions of account spare (Spare): "
                         "`claude agents --json` exited 1")


OTHER = {"account": "other", "name": "Other", "reason": "`claude agents --json` exited 2"}


def test_two_accounts_whose_lists_cant_be_read_warn_as_two():
    _reading(NOW - 2, NOW - 2, unread=[SPARE, OTHER])
    _record(SIDS[0])
    row = health.check(NOW)
    assert row.state == "warn"
    assert row.problem == (
        "The cache watcher cannot list 2 watched accounts' live sessions, so their "
        "clocks stand still")


def test_a_reading_with_no_unread_accounts_is_ok():
    _reading(NOW - 2, NOW - 2, unread=[])
    _record(SIDS[0])
    assert health.check(NOW).state == "ok"


def _capital(text: str) -> str:
    return text[:1].upper() + text[1:]


def _away(session: str, claude_dir: str | None) -> dict:
    return {"session": session, "pid": 1, "folder": claude_dir}


WITHOUT = ("are in no watched account and have no clock, so no keep-warm and no clear or "
           "compact at expiry: ")


def test_uncovered_sessions_warn_and_never_fail():
    """Two old sessions with no clock would fail; uncovered, they warn."""
    home = str(paths.home())
    other = str(paths.home().parent / "elsewhere")
    _reading(NOW - 2, NOW - 2, uncovered=[_away(SIDS[0], os.path.join(home, ".claude-two")),
                                          _away(SIDS[1], other)])
    for session in SIDS[:2]:
        _record(session, clock=False)
    row = health.check(NOW)
    assert row.state == "warn"
    assert _parts(row) == (
        "Live Claude sessions are in no watched account, so they have no clock",
        "Add the folder to the core's accounts list (moxi config moxi, accounts)", None)
    assert row.fix == row.fix_words == _capital(health.UNLISTED_FIX)
    assert row.detail == (f"2 live Claude session(s) {WITHOUT}{SIDS[0]} (folder "
                          f"{os.path.join('~', '.claude-two')}), {SIDS[1]} (folder {other})")
    line = health.watcher_line(health.load_records(), records.reading(), NOW)
    assert line.endswith("; " + row.detail)


def test_an_uncovered_session_it_cannot_place_has_its_own_fix():
    _reading(NOW - 2, NOW - 2, uncovered=[_away(SIDS[0], None)])
    row = health.check(NOW)
    assert row.state == "warn" and "(its folder can't be read)" in row.detail
    assert _parts(row) == (
        "A live Claude session runs in an account the cache watcher does not watch, so "
        "it has no clock",
        "For a session whose folder can't be read, restart it with turns' doctor clean, "
        f"or read its record: moxi cache read {SIDS[0]}", None)
    assert row.fix == row.fix_words


def test_at_most_five_uncovered_sessions_are_named():
    _reading(NOW - 2, NOW - 2, uncovered=[_away(f"s{n}", "/else") for n in range(7)])
    detail = health.check(NOW).detail
    assert detail.startswith("7 live") and detail.endswith("s4 (folder /else), and 2 more")


def test_unread_accounts_and_uncovered_sessions_share_one_row():
    _reading(NOW - 2, NOW - 2, unread=[SPARE], uncovered=[_away(SIDS[0], "/else")])
    row = health.check(NOW)
    assert row.state == "warn"
    assert "account spare (Spare)" in row.detail and SIDS[0] in row.detail
    assert _parts(row) == (
        "The cache watcher cannot list one account's sessions, and one session runs "
        "in an account it does not watch",
        f"{_capital(health.UNREAD_FIX)}; {health.UNLISTED_FIX}", None)
    assert row.fix == row.fix_words


def test_unread_and_uncovered_with_more_than_one_each_share_one_row():
    _reading(NOW - 2, NOW - 2, unread=[SPARE, OTHER],
             uncovered=[_away(SIDS[0], "/else"), _away(SIDS[1], "/else")])
    row = health.check(NOW)
    assert row.state == "warn"
    assert row.problem == (
        "The cache watcher cannot list 2 accounts' sessions, and some sessions run "
        "in no watched account")


def test_an_uncovered_session_hides_no_watched_session_without_a_clock():
    _reading(NOW - 2, NOW - 2, uncovered=[_away(SIDS[2], "/else")])
    for session in SIDS[:2]:
        _record(session, clock=False)
    _record(SIDS[2], clock=False)
    row = health.check(NOW)
    assert row.state == "fail" and row.detail.startswith("2 live session(s) started")
    assert row.detail.endswith(f"{SIDS[2]} (folder /else)")
    assert (row.fix_words, row.fix_command) == (
        f"Read the clock record of {SIDS[0]} to see why it has no clock; "
        f"{health.UNLISTED_FIX}", f"moxi cache read {SIDS[0]}")
    assert row.fix == f"{row.fix_words}. Run: moxi cache read {SIDS[0]}"


@pytest.mark.parametrize("tick_at, listed_at, says_unread", [
    (NOW - 2, NOW - 600, True), (NOW - 600, NOW - 600, False)], ids=["not-reading", "stopped"])
def test_a_watcher_that_does_not_read_names_no_uncovered_session(tick_at, listed_at,
                                                                 says_unread):
    _reading(tick_at, listed_at, unread=[SPARE], uncovered=[_away(SIDS[0], "/else")])
    row = health.check(NOW)
    assert row.state == "fail" and SIDS[0] not in row.detail
    assert ("account spare" in row.detail) is says_unread


# The 500-record read is checked twice. The land-check test keeps every behaviour
# assertion and holds the time to `LOOSE` times `DOCTOR_S`, with no factor: a read that
# hangs fails it, and load alone doesn't. Its `_in_time` twin is `timed`, holds `DOCTOR_S`
# times `timed_slack()`, and reports its reading.
#: The doctor's bound on a health target.
DOCTOR_S = 5.0
LOOSE = 5


def _check_500_records() -> float:
    """`health.check` over 500 live records, half with a clock: the row is `ok` and counts
    them. Returns the time the check took."""
    _reading(NOW - 2, NOW - 2)
    for n in range(500):
        _record(f"{n:08x}-2222-4222-8222-222222222222", clock=n % 2 == 0)
    start = time.perf_counter()
    row = health.check(NOW)
    took = time.perf_counter() - start
    assert row.state == "ok" and row.detail == "500 live clock record(s), 250 with a clock"
    return took


def test_it_returns_well_inside_the_doctors_bound_on_500_records():
    took = _check_500_records()
    assert took < LOOSE * DOCTOR_S, took


@pytest.mark.timed
def test_it_returns_well_inside_the_doctors_bound_on_500_records_in_time(timed_reading):
    took = _check_500_records()
    timed_reading(took, DOCTOR_S, "s")
    assert took < DOCTOR_S * timed_slack(), took
