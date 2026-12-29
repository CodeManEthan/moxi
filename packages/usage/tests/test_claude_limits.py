"""The Claude limits reader through a stand-in executable and a fenced store."""

import json
import os
import subprocess
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import pytest

from moxi import modules, paths
from moxi.config import ConfigError
from moxi_dev.testing import console_script
from moxi_usage import accounts, claude_limits, cli, index, jobs, limit_commands
from moxi_usage import limits, points, readings, settings, signin

from conftest import write_config
from test_jobs import add_file, request
from test_points import ready_account, table
from test_signin import core_accounts

NOW = 1_800_000_000.0
RESET = NOW + 3600
WEEK = readings.SEVEN_DAY
FIVE = readings.FIVE_HOUR
NO_NEW_LIMITS = (
    "Claude Code got no new limits from Anthropic; it gets none without a network, "
    "or when CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC is set"
)

_STAND_IN = """
import json
import os
import sys
from pathlib import Path

prepared = json.loads(Path({prepared!r}).read_text(encoding="utf-8"))
override = os.environ.get("CLAUDE_CONFIG_DIR")
config_dir = Path(override) if override else Path.home()
config_dir.mkdir(parents=True, exist_ok=True)
version = sys.argv[1:] == ["--version"]
call = {{"argv": sys.argv[1:], "stdin": None if version else sys.stdin.read(),
         "cwd": str(Path.cwd()), "env": {{key: os.environ[key]
                for key in {env_keys!r} if key in os.environ}}}}
with (config_dir / "calls.jsonl").open("a", encoding="utf-8") as fh:
    fh.write(json.dumps(call) + "\\n")
if version:
    print(prepared["version"])
    sys.exit(0)
if prepared["write_cache"]:
    (config_dir / ".claude.json").write_text(json.dumps({{
        "cachedUsageUtilization": {{"fetchedAtMs": prepared["fetched_at_ms"]}},
    }}), encoding="utf-8")
print("not json")
print(json.dumps({{"type": "system", "request_id": "moxi-usage"}}))
print(json.dumps({{"type": "control_response", "response": {{
    "request_id": "another", "response": {{"rate_limits_available": False}},
}}}}))
print(json.dumps({{"type": "control_response", "response": {{
    "request_id": "moxi-usage", "subtype": "success", "response": prepared["body"],
}}}}))
print("private stderr", file=sys.stderr)
sys.exit(prepared["exit_code"])
"""

_ENV_KEYS = (
    "AI_AGENT", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL",
    "CLAUDECODE", "CLAUDE_CODE_OAUTH_REFRESH_TOKEN", "CLAUDE_CODE_OAUTH_SCOPES",
    "CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_CODE_PROVIDER_MANAGED_BY_HOST",
    "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_FUTURE_PROVIDER", "CLAUDE_CONFIG_DIR",
    "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC", "DISABLE_AUTOUPDATER", "MOXI_TEST_SESSION",
)


@pytest.fixture
def stand_in(monkeypatch, tmp_path):
    state = SimpleNamespace(now=NOW, turns=True)
    available = modules.available
    monkeypatch.setattr(modules, "available",
                        lambda name: state.turns if name == "turns" else available(name))
    clock = SimpleNamespace(time=lambda: state.now)
    monkeypatch.setattr(limit_commands, "time", clock)
    monkeypatch.setattr(limits, "time", clock)
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    prepared = bin_dir / "prepared.json"
    console_script(bin_dir, "claude", _STAND_IN.format(
        prepared=str(prepared), env_keys=_ENV_KEYS))
    monkeypatch.setenv("PATH", str(bin_dir), prepend=os.pathsep)
    run = limit_commands.proc.run

    def checked_run(argv, **kw):
        assert Path(argv[0]).parent.resolve() == bin_dir.resolve()
        if argv[1] == "--version":
            assert kw.get("leave_tree") is True and "stdin_data" not in kw
        else:
            assert not kw.get("leave_tree") and kw.get("no_window") is True
            assert kw["timeout_s"] == 10
        return run(argv, **kw)

    monkeypatch.setattr(limit_commands.proc, "run", checked_run)

    def prepare(**overrides):
        data = dict(version="2.1.353", write_cache=True, fetched_at_ms=(NOW - 30) * 1000,
                    body={
                        "rate_limits_available": True,
                        "rate_limits": {
                            "five_hour": None,
                            "seven_day": {"utilization": 46, "utilization_precise": 46.3,
                                          "resets_at": RESET},
                            "limits": [{"scope": {"model": "ignore me"}}],
                        },
                    }, exit_code=0)
        data.update(overrides)
        prepared.write_text(json.dumps(data), encoding="utf-8")

    prepare()
    state.prepare = prepare
    return state


def calls(config_dir=None):
    path = (paths.home() if config_dir is None else config_dir) / "calls.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def rows(*, now=NOW, pull=True, account=None):
    return {row.label: row for row in limits.limits(
        harness="claude", now=now, pull=pull, usage_account=account).rows}


def answer_rows():
    with closing(readings.open_store()) as conn:
        return conn.execute(
            "SELECT window_minutes, used_percent, fetched_at FROM claude_answers "
            "ORDER BY usage_account_id, window_minutes").fetchall()


def session(*parts, at, session_id="s1", account="claude", reset=RESET):
    return readings.add_claude([
        {"kind": slot, "percentUsed": used, "resetsAt": reset} for slot, used in parts
    ], observed_at=at, now=at, session_id=session_id, usage_account_id=account)


def test_requests_use_the_sign_in_env_for_each_account(stand_in, monkeypatch, tmp_path):
    core_accounts(tmp_path, two=True)
    for key in _ENV_KEYS:
        monkeypatch.setenv(key, "from parent")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "ignored-home"))
    monkeypatch.setattr(modules, "session_env", lambda: frozenset({"MOXI_TEST_SESSION"}))

    result = limits.limits(harness="claude", usage_account="main", now=NOW)
    backup = limits.limits(harness="claude", usage_account="backup", now=NOW)
    assert all(row.source == readings.CLAUDE_USAGE for row in result.rows + backup.rows)
    assert not (tmp_path / "ignored-home").exists()
    for config_dir, selector in ((paths.home(), {}),
                                 (tmp_path / "backup", {
                                     "CLAUDE_CONFIG_DIR": str((tmp_path / "backup").resolve())})):
        version, usage = calls(config_dir)
        assert version["argv"] == ["--version"]
        assert usage["argv"] == [
            "-p", "--input-format", "stream-json", "--output-format", "stream-json",
            "--verbose", "--safe-mode", "--setting-sources", "",
            "--no-session-persistence", "--tools", "",
        ]
        for call in (version, usage):
            assert Path(call["cwd"]).name == "commands"
            assert call["env"] == {
                "DISABLE_AUTOUPDATER": "1",
                "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "from parent", **selector,
            }
        assert usage["stdin"].splitlines() == [usage["stdin"].removesuffix("\n")]
        assert usage["stdin"].endswith("\n")
        assert json.loads(usage["stdin"]) == {
            "type": "control_request", "request_id": "moxi-usage",
            "request": {"subtype": "get_usage", "skip_behaviors": True},
        }


def test_implicit_account_uses_the_callers_home_override(stand_in, monkeypatch, tmp_path):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "selected"))
    assert rows()["7d"].source == readings.CLAUDE_USAGE
    assert len(calls(tmp_path / "selected")) == 2
    assert not calls()


def test_a_recent_repeat_keeps_a_busy_account_from_starting_claude(stand_in):
    assert session(("seven_day", 46), at=NOW - 2 * 86400) == 1
    assert session(("seven_day", 46), at=NOW - 50) == 0
    result = rows()
    assert result["7d"].age_s == 50
    assert result["7d"].note is None
    assert not calls()


@pytest.mark.parametrize("why", (
    "no-turns-and-turned-off", "no-pull", "turned-off", "signed-out", "open-span",
))
def test_unavailable_accounts_start_nothing(stand_in, why):
    pull = why != "no-pull"
    if why == "no-turns-and-turned-off":
        stand_in.turns = False
    if why in ("no-turns-and-turned-off", "turned-off"):
        write_config("[limits]\npull_claude = false\n")
    if why == "signed-out":
        signin._store(signin.Result("claude", "claude", signin.SIGNED_OUT, NOW - 10),
                      None, env=None)
    if why == "open-span":
        with closing(readings.open_store()) as conn:
            conn.execute(
                "INSERT INTO signin_spans (usage_account_id, harness, started_at) "
                "VALUES ('claude', 'claude', ?)", (NOW - 100,))
    expected = {
        "no-turns-and-turned-off": "turns is not installed",
        "no-pull": "Claude has not reported this window",
        "turned-off": "limits.pull_claude",
        "signed-out": "sign in with `claude auth login`",
        "open-span": "folder is signed in to another account",
    }
    assert expected[why] in rows(pull=pull)["7d"].reason
    assert not calls()
    assert answer_rows() == []


def test_an_expired_sign_out_does_not_stop_a_due_read(stand_in):
    signin._store(signin.Result("claude", "claude", signin.SIGNED_OUT, NOW - 7201),
                  None, env=None)
    assert rows()["7d"].source == readings.CLAUDE_USAGE


def test_the_pull_switch_leaves_fresh_rows_without_a_note(stand_in):
    write_config("[limits]\npull_claude = false\n")
    session(("seven_day_opus", 15), at=NOW - 3600)
    session(("seven_day", 36), at=NOW - 60)
    result = rows()
    assert result["7d"].note is result["7d opus"].note is None
    assert rows(now=NOW + 600)["7d"].note.endswith("(limits.pull_claude)")
    assert not calls()


def test_the_interval_has_a_sixty_second_minimum():
    with pytest.raises(ConfigError, match="60 or more"):
        settings.check("[limits]\nclaude_pull_after_s = 59\n")
    settings.check("[limits]\nclaude_pull_after_s = 60\n")


@pytest.mark.parametrize(("overrides", "reason", "starts"), [
    ({"version": "2.1.332"}, "older than 2.1.353", 1),
    ({"body": {"rate_limits_available": False}}, "gave no plan limits", 2),
    ({"exit_code": 23}, "exited 23", 2),
    ({"fetched_at_ms": (NOW - 301) * 1000}, NO_NEW_LIMITS, 2),
    ({"body": {"rate_limits_available": True, "rate_limits": None},
      "fetched_at_ms": (NOW - 3601) * 1000}, NO_NEW_LIMITS, 2),
    ({"body": {"rate_limits_available": True, "rate_limits": None},
      "write_cache": False}, NO_NEW_LIMITS, 2),
    ({"body": {"rate_limits_available": True}}, "can't read this Claude Code's answer", 2),
    ({"fetched_at_ms": None}, "can't read this Claude Code's answer", 2),
    ({"write_cache": False}, "can't read this Claude Code's answer", 2),
    ({"body": {"rate_limits": {"five_hour": None}}}, "can't read this Claude Code's answer", 2),
    ({"body": {"rate_limits": {"five_hour": {}, "seven_day": None}}},
     "can't read this Claude Code's answer", 2),
])
def test_failed_answers_explain_why_and_do_not_refresh_a_reading(
        stand_in, overrides, reason, starts):
    stand_in.prepare(**overrides)
    session(("seven_day", 17), at=NOW - 3600)
    row = rows()["7d"]
    assert (row.used_percent, row.observed_at) == (17, NOW - 3600)
    assert reason in row.note and "private stderr" not in row.note
    assert answer_rows() == []
    assert reason in rows(now=NOW + 1)["7d"].note
    assert len(calls()) == starts


@pytest.mark.parametrize(("error", "words"), [
    (OSError("private"), "could not be started"),
    (subprocess.TimeoutExpired(["claude"], 10), "did not answer within 10 seconds"),
])
def test_start_and_deadline_failures_have_fixed_words(stand_in, monkeypatch, error, words):
    run = limit_commands.proc.run

    def fail_usage(argv, **kw):
        if argv[1] != "--version":
            raise error
        return run(argv, **kw)

    monkeypatch.setattr(limit_commands.proc, "run", fail_usage)
    assert words in rows()["7d"].reason
    assert answer_rows() == []


@pytest.mark.parametrize("retry_body", [
    {},
    {"body": {"rate_limits_available": True, "rate_limits": None}},
], ids=["remembered", "null"])
def test_a_remembered_answer_keeps_its_time_and_a_failed_retry_keeps_it(stand_in, retry_body):
    stand_in.prepare(fetched_at_ms=(NOW - 300) * 1000)
    assert rows()["7d"].age_s == 300
    expected = [(FIVE, None, NOW - 300), (WEEK, 46.3, NOW - 300)]
    assert answer_rows() == expected
    assert rows(now=NOW + 599)["7d"].observed_at == NOW - 300
    assert len(calls()) == 2
    stand_in.now += 601
    stand_in.prepare(write_cache=False, **retry_body)
    row = rows(now=stand_in.now)["7d"]
    assert NO_NEW_LIMITS in row.note
    assert row.used_percent == 46.3
    assert row.observed_at == NOW - 300 and row.age_s == 901
    assert answer_rows() == expected
    assert len(calls()) == 4


def test_a_future_cache_time_is_capped_at_now_and_falls_back_to_rounded_percent(stand_in):
    stand_in.prepare(fetched_at_ms=(NOW + 1) * 1000, body={"rate_limits": {
        "five_hour": {"utilization_precise": True, "utilization": 12,
                      "resets_at": "2027-01-15T09:00:00Z"},
        "seven_day": None,
    }})
    five = rows()["5h"]
    assert (five.observed_at, five.age_s, five.used_percent) == (NOW, 0, 12)


def test_a_span_found_later_hides_its_answer_and_a_closed_span_blocks_a_cached_answer(stand_in):
    assert rows()["7d"].used_percent == 46.3
    with closing(readings.open_store()) as conn:
        conn.execute(
            "INSERT INTO signin_spans (usage_account_id, harness, started_at, ended_at) "
            "VALUES ('claude', 'claude', ?, ?)", (NOW - 100, NOW - 5))
        conn.execute("DELETE FROM command_reads")
    assert rows(pull=False)["7d"].state == limits.UNAVAILABLE
    assert limits.window("claude", "plan", WEEK, now=NOW) is None
    assert "signed in to another account" in rows()["7d"].reason
    assert answer_rows() == [(FIVE, None, NOW - 30), (WEEK, 46.3, NOW - 30)]


def test_a_null_answer_outlives_the_history_cap_and_a_number_does_not(stand_in):
    rows()
    old = NOW + 9 * 86400
    result = rows(now=old, pull=False)
    assert (result["5h"].used_percent, result["5h"].state) == (0, limits.RESET)
    assert result["7d"].state == limits.UNAVAILABLE
    assert answer_rows() == [(FIVE, None, NOW - 30)]


def test_only_a_session_report_of_the_same_window_overrides_an_answer(stand_in):
    session(("seven_day_opus", 81), at=NOW - 901, session_id="scoped")
    session(("seven_day", 46), at=NOW - 900)
    first = rows()
    assert (first["7d"].used_percent, first["7d"].age_s) == (46.3, 30)
    assert first["7d"].opened is first["7d"].projection is first["7d"].full_at is None
    assert (first["5h"].used_percent, first["5h"].reason) == (0, claude_limits.NO_WINDOW)
    assert first["7d opus"].used_percent == 81
    found = limits.window("claude", "plan", WEEK, now=NOW)
    assert (found.row, found.last.source, found.first, found.count) == (
        first["7d"], readings.CLAUDE_USAGE, None, 0)
    assert limits.current("claude", "plan", WEEK, now=NOW) is None
    assert limits.readings("claude", "plan", WEEK, now=NOW) is None

    assert session(("seven_day", 46), at=NOW - 12) == 0
    later = rows()
    assert later["5h"] == first["5h"]
    assert (later["7d"].used_percent, later["7d"].age_s, later["7d"].source) == (
        46, 12, readings.SESSION_USAGE)
    assert limits.window("claude", "plan", WEEK, now=NOW).row == later["7d"]
    assert limits.readings("claude", "plan", WEEK, now=NOW) is not None
    session(("five_hour", 58), at=NOW - 10)
    assert rows()["5h"].used_percent == 58


def test_the_cli_reads_claude_without_turns(stand_in, capsys):
    stand_in.turns = False
    assert not modules.available("turns")
    assert cli.main(["limits", "--harness", "claude"]) == 0
    printed = capsys.readouterr().out
    assert "5h Claude reports no such window for this account now" in printed
    assert "7d 46% used, resets " in printed and "as of 30s ago" in printed
    assert "turns is not installed" not in printed
    assert len(calls()) == 2

    found = limits.window("claude", "plan", WEEK, now=NOW)
    assert found.row.used_percent == 46.3
    assert limits.readings("claude", "plan", WEEK, now=NOW) is None
    mark = {"marks": [{"window": "7d", "percent": 80}]}
    assert limits.room("claude", mark, now=NOW, pull=False).reason == "under"

    session(("seven_day", 47), at=NOW - 10)
    assert limits.readings("claude", "plan", WEEK, now=NOW).used_percent == 47


def test_a_window_claude_reports_no_longer_does_not_age_the_line(stand_in):
    rows()
    later = NOW + 1800
    session(("seven_day", 48), at=later - 60)
    result = limits.limits(harness="claude", now=later, pull=False)
    by_label = {row.label: row for row in result.rows}
    assert (by_label["5h"].reason, by_label["5h"].age_s) == (claude_limits.NO_WINDOW, 1830)
    line = cli.limits_lines(result)[0]
    assert "5h Claude reports no such window for this account now" in line
    assert "7d 48% used, resets " in line
    assert line.endswith("   as of 1m00s ago")


def test_a_line_of_only_windows_claude_reports_no_longer_keeps_its_age(stand_in):
    stand_in.prepare(body={"rate_limits_available": True,
                           "rate_limits": {"five_hour": None, "seven_day": None}})
    result = limits.limits(harness="claude", now=NOW, pull=True)
    assert {row.reason for row in result.rows} == {claude_limits.NO_WINDOW}
    assert cli.limits_lines(result)[0].endswith("   as of 30s ago")


def test_direct_answers_leave_plan_rates_job_boundaries_resets_and_projections_alone(
        stand_in, monkeypatch):
    start = NOW - 1600
    ready_account(harness="claude", start=start, reset=RESET)
    mark = {"marks": [{"window": "5h", "percent": 80}]}
    read_bound = {"five_hour": {"utilization": 0, "resets_at": RESET},
                  "seven_day": {"utilization": 13, "resets_at": RESET}}
    stand_in.prepare(body={"rate_limits": read_bound})
    # A session report before the direct answer and a lower percent after it would
    # make a false unscheduled reset if the direct answer entered the readings.
    account = accounts.by_id("work")
    monkeypatch.setattr(index, "pass_", lambda **kw: None)
    add_file(Path(account.source_root), "job-session", [request(1, NOW + 5)],
             harness="claude", account="work")
    job = jobs.begin_job("before-answer", "example", "claude", "work", "build",
                         None, NOW - 10)
    before = points._rate_frames("work", NOW, None, table())
    assert before[0].windows[0].rate is not None

    assert rows(account="work")["5h"].source == readings.CLAUDE_USAGE
    assert limits.room("claude", mark, usage_account="work", now=NOW).has_room
    assert points._rate_frames("work", NOW, None, table()) == before
    other = jobs.begin_job("after-answer", "example", "claude", "work", "build",
                           None, NOW - 10)

    session(("five_hour", 18), at=NOW + 30, account="work")
    assert jobs.finish_job(job, NOW + 9, "done", "job-session").windows == 1
    assert jobs.finish_job(other, NOW + 9, "done", "job-session").windows == 1
    with closing(readings.open_store()) as conn:
        bounds = conn.execute(
            "SELECT before_percent, after_percent, before_source, after_source "
            "FROM usage_job_windows WHERE window_minutes = 300 ORDER BY run_id").fetchall()
        assert [row[:2] for row in bounds] == [(15, 18), (15, 18)]
        assert bounds[0] == bounds[1]
        assert conn.execute("SELECT count(*) FROM account_plan_epochs").fetchone() == (1,)
        assert conn.execute("SELECT count(*) FROM unscheduled_resets").fetchone() == (0,)
        assert conn.execute(
            "SELECT count(*) FROM readings WHERE source = 'claude-usage'").fetchone() == (0,)
        after = limits.window("claude", "plan", FIVE, now=NOW + 30, usage_account="work")
        assert after.row.source == readings.SESSION_USAGE and after.count == 7
        conn.execute("DELETE FROM claude_answers")
    assert limits.window("claude", "plan", FIVE, now=NOW + 30, usage_account="work") == after
