"""The launcher's doctor rows: harness help, the queue timer's PATH and cache keep-warm."""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import config, paths, terminal, units
from moxi.doctor import Row

# keep-sorted start
from moxi_launcher import catalog
from moxi_launcher import doctor
from moxi_launcher import joiner
from moxi_launcher import live
from moxi_launcher import presets
from moxi_launcher import rotation
from moxi_launcher import store
from moxi_launcher import usage_client
# keep-sorted end

from test_catalog import FakeHarness, expected_flags, help_text, matching
from test_keepwarm import SID, launched

NOW = 1_000_000.0
OTHER = "22222222-2222-4222-8222-222222222222"
THIRD = "33333333-3333-4333-8333-333333333333"
SERVICE_PROFILE_DIRS = doctor._service_profile_dirs


@pytest.fixture(autouse=True)
def no_cache(monkeypatch):
    """cache absent unless a test hands the row an API of its own."""
    monkeypatch.setattr(joiner, "cache_api", lambda: None)


@pytest.fixture(autouse=True)
def no_queue_timer(monkeypatch):
    """The queue timer is not written unless a test gives it a PATH."""
    monkeypatch.setattr(
        units, "search_path",
        lambda *args, **kwargs: units.SearchPath(None, "", units.NOT_INSTALLED))


@pytest.fixture(autouse=True)
def no_account_service_env(monkeypatch):
    """No launcher service pins an account unless its test puts one in."""
    monkeypatch.setattr(doctor, "_service_profile_dirs", lambda: [])


def every_matching() -> dict:
    """A matching `--help` for every harness's every help."""
    return {key: text for harness in catalog.HARNESSES
            for key, text in matching(harness).items()}


def rows_for(read) -> dict[str, Row]:
    return {row.name: row for row in doctor.rows(read=read)}


def test_one_row_per_harness_and_ok_when_the_help_matches():
    helps = every_matching()
    rows = rows_for(FakeHarness(helps, version="2.1.314"))
    assert set(rows) == {"asking.claude", "asking.codex", "asking.grok", "asking.muse",
                         "catalog.antigravity", "catalog.claude", "catalog.codex",
                         "catalog.copilot", "catalog.grok", "catalog.muse",
                         "catalog.opencode", "catalog.pi", "queue",
                         "queue.path", "relaunch.fallback", "usage.store"}
    assert all(row.module == "launcher" for row in rows.values())
    assert all(row.state == "ok" for name, row in rows.items()
               if name not in ("asking.muse", "queue", "queue.path", "usage.store"))
    assert rows["queue"].state == rows["queue.path"].state == "off"
    assert rows["catalog.codex"].detail == (
        "the catalog matches codex --help and codex exec --help and "
        "moxi-turns-acp-host --help (codex 2.1.314)")
    assert rows["catalog.muse"].detail == ("the catalog matches muse --help and muse exec "
                                           "--help and muse acp --help (muse 2.1.314)")


def test_usage_store_warns_when_the_queue_observed_another_store(monkeypatch):
    monkeypatch.setattr(
        usage_client, "api",
        lambda: SimpleNamespace(state_home=lambda: "/state/current"))
    monkeypatch.setattr(usage_client, "recorded_state_home", lambda: "/state/queue")
    found = doctor.usage_store_row()
    assert (found.state, found.name) == ("warn", "usage.store")
    assert "/state/current" in found.detail and "/state/queue" in found.detail
    assert "MOXI_USAGE_STATE_HOME" in found.fix


def test_pre_list_preset_and_rotation_account_pins_are_warned(tmp_path):
    profile = tmp_path / "outside" / "profile"
    file = presets.path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(
        f'[seat.profile]\nprofile_dir = {catalog.toml_literal(profile)}\n'
        '[seat.named]\naccount = "max"\n'
        '[rotation.queue]\nharness = "claude"\nusage_account = "max"\n'
        'preset = "seat.profile"\n',
        encoding="utf-8")
    found = {row.name: row for row in doctor.account_conflict_rows()}
    assert set(found) == {"account.seat.profile", "account.seat.named",
                          "account.rotation.queue"}
    assert all(row.state == "warn" for row in found.values())
    assert "profile_dir resolves to account unlisted" in found["account.seat.profile"].detail
    assert "still resolves through usage" in found["account.seat.named"].detail
    assert "the preset keeps today's launch resolution" in (
        found["account.rotation.queue"].detail)


def test_a_harness_home_in_a_relaunch_pass_env_is_one_doctor_warning():
    from moxi_launcher import settings

    path = paths.Layout("launcher").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('[relaunch]\npass_env = ["CLAUDE_CONFIG_DIR"]\n'
                    'director_pass_env = ["CLAUDE_CONFIG_DIR"]\n',
                    encoding="utf-8")
    assert settings.current()["relaunch.pass_env"] == ["CLAUDE_CONFIG_DIR"]
    row = doctor.account_pass_env_row()
    assert row is not None
    assert (row.name, row.state) == ("account.relaunch-pass-env", "warn")
    assert "relaunch.pass_env" in row.detail
    assert "relaunch.director_pass_env" in row.detail
    assert "CLAUDE_CONFIG_DIR" in row.detail
    assert row.fix is not None and "remove CLAUDE_CONFIG_DIR" in row.fix


def test_no_harness_home_in_a_relaunch_pass_env_says_nothing():
    assert doctor.account_pass_env_row() is None


def test_a_service_profile_dir_is_one_doctor_warning(monkeypatch):
    monkeypatch.setattr(
        doctor, "_service_profile_dirs",
        lambda: [("moxi-launcher-queue.service", "/accounts/old")])
    row = doctor.account_service_row()
    assert row is not None
    assert (row.name, row.state) == ("account.service-env", "warn")
    assert "CLAUDE_CONFIG_DIR=/accounts/old" in row.detail


def test_systemd_service_env_reader_uses_the_public_unit_id(monkeypatch):
    monkeypatch.setattr(doctor, "_service_profile_dirs", SERVICE_PROFILE_DIRS)
    monkeypatch.setattr(units, "backend", lambda: "systemd")
    monkeypatch.setattr(
        units, "ids",
        lambda module, name, kind: ("moxi-launcher-queue.timer",
                                    "moxi-launcher-queue.service"))
    monkeypatch.setattr(
        doctor.subprocess, "run",
        lambda *args, **kwargs: SimpleNamespace(
            returncode=0,
            stdout='"CLAUDE_CONFIG_DIR=/accounts/with space" OTHER=value\n'))
    assert doctor._service_profile_dirs() == [
        ("moxi-launcher-queue.service", "/accounts/with space")]


def launchd_plist(tmp_path, monkeypatch, variables):
    """A queue plist carrying `variables`, as launchd's writer would leave it."""
    import plistlib

    label = "moxi.launcher.queue"
    agents = tmp_path / "Library" / "LaunchAgents"
    agents.mkdir(parents=True)
    (agents / f"{label}.plist").write_bytes(plistlib.dumps(
        {"Label": label, "EnvironmentVariables": variables}))
    monkeypatch.setattr(doctor, "_service_profile_dirs", SERVICE_PROFILE_DIRS)
    monkeypatch.setattr(units, "backend", lambda: "launchd")
    monkeypatch.setattr(units, "ids", lambda module, name, kind: (label,))
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))  # what `~` reads on Windows
    return label


def test_launchd_service_env_reader_reads_the_plist(tmp_path, monkeypatch):
    label = launchd_plist(tmp_path, monkeypatch,
                          {"CLAUDE_CONFIG_DIR": "/accounts/old", "PATH": "/usr/bin"})
    assert doctor._service_profile_dirs() == [(label, "/accounts/old")]
    row = doctor.account_service_row()
    assert row is not None and "CLAUDE_CONFIG_DIR=/accounts/old" in row.detail


def test_launchd_service_without_a_profile_dir_says_nothing(tmp_path, monkeypatch):
    launchd_plist(tmp_path, monkeypatch, {"PATH": "/usr/bin"})
    assert doctor._service_profile_dirs() == []
    assert doctor.account_service_row() is None


def test_schtasks_service_env_says_nothing(monkeypatch):
    monkeypatch.setattr(doctor, "_service_profile_dirs", SERVICE_PROFILE_DIRS)
    monkeypatch.setattr(units, "backend", lambda: "schtasks")
    assert doctor._service_profile_dirs() == []
    assert doctor.account_service_row() is None


def test_relaunch_fallback_warns_when_a_live_launch_reaches_only_itself(
        log, monkeypatch):
    store.insert(log, request_id="top", by="ann", harness="claude", target="slot",
                 cwd="/work", values={"director": ["top-lead"]}, argv=["claude"],
                 env={}, posture="operator", session_id=OTHER, slot="3",
                 identity="top-lead")
    row = store.get(log, "top")
    monkeypatch.setattr(doctor.live, "live", lambda conn: [row])
    monkeypatch.setattr(doctor.modules, "available", lambda name: False)
    found = doctor.relaunch_fallback_row()
    assert found.state == "warn"
    assert found.detail == ("a failed relaunch of top-lead reaches only the operator's "
                            "mail; set relaunch.fallback")
    config.set_value("launcher", "relaunch.fallback", value="queue-owner", by="test")
    assert doctor.relaunch_fallback_row().state == "ok"


def test_relaunch_fallback_does_not_warn_for_a_launch_with_no_identity(
        log, monkeypatch):
    store.insert(log, request_id="plain-1", by="ann", harness="claude", target="slot",
                 cwd="/work", values={}, argv=["claude"], env={}, posture="operator",
                 session_id=OTHER, slot="3")
    row = store.get(log, "plain-1")
    monkeypatch.setattr(doctor.live, "live", lambda conn: [row])
    monkeypatch.setattr(doctor.modules, "available", lambda name: False)
    assert doctor.relaunch_fallback_row().state == "ok"


def test_a_removed_flag_fails_with_a_fix():
    helps = every_matching()
    helps[("claude", "--help")] = help_text(expected_flags("claude", "claude")
                                            - {"--permission-mode"})
    row = rows_for(FakeHarness(helps))["catalog.claude"]
    assert row.state == "fail"
    assert "claude --help no longer lists --permission-mode" in row.detail
    assert row.fix


def test_a_removed_flag_fails_though_the_other_help_could_not_be_read():
    helps = every_matching()
    helps[("codex", "--help")] = help_text(expected_flags("codex", "codex") - {"-m"})
    fake = FakeHarness(helps)

    def read(argv):
        if tuple(argv) == ("codex", "exec", "--help"):
            raise OSError("permission denied")
        return fake(argv)

    row = rows_for(read)["catalog.codex"]
    assert row.state == "fail" and row.fix
    assert "codex --help no longer lists -m" in row.detail
    assert "permission denied" in row.detail


def test_an_added_flag_warns_and_names_it():
    helps = every_matching()
    helps[("codex", "exec", "--help")] = help_text(expected_flags("codex", "exec")
                                                   | {"--new-one"})
    row = rows_for(FakeHarness(helps))["catalog.codex"]
    assert row.state == "warn"
    assert "codex exec --help lists flags the catalog does not know: --new-one" in row.detail


def test_many_flags_are_cut_to_a_count():
    new = {f"--new-{i:02d}" for i in range(12)}
    helps = every_matching()
    helps[("claude", "--help")] = help_text(expected_flags("claude", "claude") | new)
    row = rows_for(FakeHarness(helps))["catalog.claude"]
    assert row.detail.count("--new-") == doctor.SHOWN
    assert "and 4 more" in row.detail


def test_a_harness_not_on_path_is_off_and_one_that_cannot_run_warns():
    assert rows_for(FakeHarness({}, missing=True))["catalog.claude"].state == "off"
    row = rows_for(FakeHarness({}, fails=True))["catalog.codex"]
    assert row.state == "warn" and "could not run" in row.detail


def test_the_announcement_names_these_rows():
    from moxi_launcher import module

    assert module.DOCTOR == "moxi_launcher.doctor:rows"
    assert catalog.HARNESSES == ("antigravity", "claude", "codex", "copilot", "grok",
                                 "muse", "opencode", "pi")


def test_antigravity_off_names_its_command():
    row = rows_for(FakeHarness({}, missing=True))["catalog.antigravity"]
    assert (row.state, row.detail) == ("off", "agy is not on PATH")


def test_a_live_child_of_a_crashed_parent_offers_its_end_repair(log, monkeypatch):
    store.insert(log, request_id="parent", by="ann", harness="claude", target="slot",
                 cwd="/work", values={}, argv=["claude"], env={}, posture="operator",
                 session_id="parent-sid")
    store.insert(log, request_id="child", by="ann", harness="claude", target="slot",
                 cwd="/work", values={}, argv=["claude"], env={}, posture="operator",
                 session_id="child-sid", child_of="parent-sid", child="sub",
                 lifetime="until-report")
    log.execute("UPDATE launches SET endpoint = CASE request_id "
                "WHEN 'parent' THEN '100@1' ELSE '200@2' END "
                "WHERE request_id IN ('parent', 'child')")
    log.commit()
    monkeypatch.setattr(live, "alive", lambda row: row.request_id == "child")
    monkeypatch.setattr(store, "endpoint_gone", lambda endpoint: endpoint == "100@1")
    [row] = list(doctor.child_rows())
    assert (row.name, row.state, row.fix) == (
        "child.child", "warn", "moxi launcher end-child child")
    assert "parent session parent-sid ended" in row.detail


# -- queue.path -------------------------------------------------------------------------

def tool(bin_dir: Path, name: str) -> Path:
    bin_dir.mkdir(parents=True, exist_ok=True)
    path = bin_dir / (name + (".exe" if os.name == "nt" else ""))
    path.write_text("")
    path.chmod(0o755)
    return path


def write_path(value: str) -> None:
    env = {"PATH": value}
    if os.name == "nt":
        env["PATHEXT"] = ".EXE"
    terminal.write(env)


def queue_search(monkeypatch, search: units.SearchPath) -> None:
    monkeypatch.setattr(units, "search_path", lambda *args, **kwargs: search)
    monkeypatch.setattr(units, "path_source", lambda: units.PathSource("another source"))
    monkeypatch.setattr(doctor, "_rotation_commands", lambda: ["claude"])


def test_rotation_commands_lists_each_harness_in_rotation_once(monkeypatch):
    entries = [SimpleNamespace(harness="claude", in_rotation=True),
               SimpleNamespace(harness="claude", in_rotation=True),
               SimpleNamespace(harness="codex", in_rotation=True),
               SimpleNamespace(harness="grok", in_rotation=False)]
    monkeypatch.setattr(presets, "read", lambda: object())
    monkeypatch.setattr(rotation, "entries", lambda found: entries)
    assert doctor._rotation_commands() == ["claude", "codex"]


def test_queue_path_ok_when_the_timer_finds_the_harness(tmp_path, monkeypatch):
    bin_dir = tmp_path / "bin"
    tool(bin_dir, "claude")
    write_path(str(bin_dir))
    queue_search(monkeypatch, units.SearchPath(str(bin_dir), "the unit file", None,
                                               "moxi install launcher"))
    row = doctor.queue_path_row()
    assert (row.state, row.detail, row.fix) == (
        "ok", "the queue's timer finds claude where your terminal does", None)


def test_queue_path_warns_when_only_the_record_finds_it(tmp_path, monkeypatch):
    there_dir, timer_dir = tmp_path / "there", tmp_path / "timer"
    there = tool(there_dir, "claude")
    timer_dir.mkdir()
    write_path(str(there_dir))
    queue_search(monkeypatch, units.SearchPath(str(timer_dir), "the user manager", None,
                                               "add it to environment.d"))
    row = doctor.queue_path_row()
    assert row.state == "warn" and row.fix == "add it to environment.d"
    assert f"claude is on your terminal's PATH ({there.parent})" in row.detail
    assert "not on the PATH the queue's timer runs with (the user manager)" in row.detail


def test_queue_path_warns_when_the_timer_finds_another_file(tmp_path, monkeypatch):
    there_dir, timer_dir = tmp_path / "there", tmp_path / "timer"
    tool(there_dir, "claude")
    tool(timer_dir, "claude")
    write_path(str(there_dir))
    lookup = {"PATHEXT": ".EXE"} if os.name == "nt" else {}
    there = paths.which("claude", {"PATH": str(there_dir), **lookup})
    timer = paths.which("claude", {"PATH": str(timer_dir), **lookup})
    assert there is not None and timer is not None
    queue_search(monkeypatch, units.SearchPath(str(timer_dir), "the user manager", None,
                                               "fix the timer PATH"))
    row = doctor.queue_path_row()
    assert row.state == "warn" and row.fix == "fix the timer PATH"
    assert row.detail == (f"claude on your terminal's PATH is {there}, but the queue's "
                          f"timer would start {timer}")


def test_queue_path_stale_written_override_fixes_with_install(tmp_path, monkeypatch):
    there_dir, timer_dir = tmp_path / "there", tmp_path / "timer"
    tool(there_dir, "claude")
    timer_dir.mkdir()
    write_path(str(there_dir))
    queue_search(monkeypatch, units.SearchPath(
        str(timer_dir), "the unit file, from your terminal record", None,
        "moxi install launcher"))
    row = doctor.queue_path_row()
    assert row.state == "warn" and row.fix == "moxi install launcher"
    assert "the unit file, from your terminal record" in row.detail


def test_queue_path_is_off_when_the_timer_is_not_written():
    row = doctor.queue_path_row()
    assert (row.state, row.detail) == ("off", "the queue's timer isn't written")


def test_queue_path_is_off_with_no_record(tmp_path, monkeypatch):
    queue_search(monkeypatch, units.SearchPath(str(tmp_path), "the unit file", None,
                                               "moxi install launcher"))
    row = doctor.queue_path_row()
    assert row.state == "off"
    assert row.detail == ("no terminal record to compare with; the core's units PATH row "
                          "says why")


def test_queue_path_warns_when_the_timers_path_is_unknown(tmp_path, monkeypatch):
    write_path(str(tmp_path))
    queue_search(monkeypatch, units.SearchPath(None, "the user manager", "manager failed"))
    row = doctor.queue_path_row()
    assert (row.state, row.detail, row.fix) == (
        "warn", "the PATH the queue's timer runs with can't be told: manager failed", None)


def test_queue_path_skips_a_harness_on_neither_path(tmp_path, monkeypatch):
    there_dir, timer_dir = tmp_path / "there", tmp_path / "timer"
    there_dir.mkdir()
    timer_dir.mkdir()
    write_path(str(there_dir))
    queue_search(monkeypatch, units.SearchPath(str(timer_dir), "the unit file", None,
                                               "moxi install launcher"))
    row = doctor.queue_path_row()
    assert row.state == "ok" and row.fix is None


def test_queue_path_names_the_take_rule_that_left_a_folder_out(  # noqa: MX3 -- pinned test name
        tmp_path, monkeypatch):
    bin_dir, timer_dir = tmp_path / "venv" / "bin", tmp_path / "timer"
    tool(bin_dir, "claude")
    timer_dir.mkdir()
    write_path(str(bin_dir))
    queue_search(monkeypatch, units.SearchPath(str(timer_dir), "the unit file", None,
                                               "moxi install launcher"))
    monkeypatch.setattr(units, "path_source", lambda: None)
    monkeypatch.setattr(
        units, "recorded_path",
        lambda: units.TakenPath(None, ((str(bin_dir), "a venv's"),), "nothing taken", "path"))
    row = doctor.queue_path_row()
    assert row.state == "warn"
    assert row.fix == (f"{bin_dir} is left out of units' PATH (a venv's); put claude in a "
                       "folder that is a full path, exists and isn't a virtual environment's, "
                       "then type moxi modules in your own terminal and moxi install launcher")


def test_queue_path_is_off_when_presets_cannot_be_read(tmp_path, monkeypatch):
    write_path(str(tmp_path))
    monkeypatch.setattr(units, "search_path",
                        lambda *args, **kwargs: units.SearchPath(str(tmp_path), "unit", None))
    monkeypatch.setattr(doctor, "_rotation_commands",
                        lambda: (_ for _ in ()).throw(OSError("denied")))
    row = doctor.queue_path_row()
    assert (row.state, row.detail) == ("off", "presets.toml can't be read: denied")


# -- keep-warm.timer ---------------------------------------------------------------------


@pytest.fixture
def log(tmp_path, monkeypatch):
    """A launch log holding one launch of `SID`, where the row reads it."""
    path = tmp_path / "launcher.db"
    monkeypatch.setattr(store, "path", lambda env=None: path)
    conn = store.connect(path)
    launched(conn)
    yield conn
    conn.close()


def record(session, *, asks=("launcher.keep-warm",), ago_s=1.0, stale_after=30.0,
           keyed=True):
    found = {"v": 1, "session": session, "harness": "claude", "seen_at": NOW - ago_s,
             "stale_after": stale_after}
    if keyed:
        found["asks"] = None if asks is None else list(asks)
    return found


def cache(*, expected=("launcher.keep-warm",), records=(), asking=True):
    api = SimpleNamespace(clock_records=lambda: [dict(r) for r in records], asked=[])
    if asking:
        def ask(env):
            api.asked.append(dict(env))
            return expected
        api.asking = ask
    return api


def keep_warm(api) -> Row:
    return doctor.keep_warm_row(api, now=NOW)


def test_the_row_follows_the_harness_rows_when_cache_is_there(monkeypatch, log):
    monkeypatch.setattr(joiner, "cache_api", lambda: cache())
    helps = every_matching()
    names = [row.name for row in doctor.rows(read=FakeHarness(helps))]
    assert names == ["catalog.antigravity", "catalog.claude", "catalog.codex",
                     "catalog.copilot", "catalog.grok", "catalog.muse",
                     "catalog.opencode", "catalog.pi", "asking.claude",
                     "asking.codex", "asking.grok", "asking.muse", "queue",
                     "queue.path", "relaunch.fallback", "usage.store",
                     "keep-warm.timer"]


def test_the_row_is_absent_without_cache():
    helps = every_matching()
    assert "keep-warm.timer" not in rows_for(FakeHarness(helps))


def test_a_cache_without_asking_warns_to_upgrade_it_and_offers_no_restart(log):
    row = keep_warm(cache(asking=False, records=[record(SID, keyed=False)]))
    assert (row.module, row.name, row.state) == ("launcher", "keep-warm.timer", "warn")
    assert "older than 0.1.6" in row.detail and "upgrade moxi-cache" in row.detail
    assert row.fix is None


def test_a_cache_that_answers_null_is_older_and_warns_to_upgrade_it(log):
    api = cache(expected=None, records=[record(SID, keyed=False)])
    row = keep_warm(api)
    assert row.state == "warn" and row.fix is None
    assert "older than the launcher's subscriptions" in row.detail
    assert "upgrade moxi-cache" in row.detail
    assert api.asked == [{}]


def test_cache_refusing_the_subscription_warns_and_points_at_its_timers(log):
    row = keep_warm(cache(expected=("launcher.recycle-on-expiry",), records=[record(SID)]))
    assert row.state == "warn" and row.fix == "moxi cache timers"
    assert "does not take the launcher's keep-warm subscription" in row.detail


def test_a_fresh_record_without_asks_of_any_session_warns_to_restart(log):
    row = keep_warm(cache(records=[record(OTHER, keyed=False)]))
    assert row.state == "warn" and row.fix == doctor.RESTART
    assert row.fix.startswith("moxi services restart cache/watch, or without services ")
    assert "started before cache was upgraded" in row.detail


def test_a_stale_record_without_asks_says_nothing_of_the_running_watcher(log):
    row = keep_warm(cache(records=[record(SID, keyed=False, ago_s=60.0)]))
    assert row.state == "ok"


def test_a_launched_session_s_record_without_the_subscription_warns_with_the_count(
        log):
    launched(log, request_id="r2", session_id=THIRD)
    row = keep_warm(cache(records=[record(SID, asks=[]), record(THIRD, asks=None),
                                   record(OTHER, asks=[])]))
    assert row.state == "warn" and row.fix == doctor.RESTART
    assert "does not ask about 2 launched sessions" in row.detail
    one = keep_warm(cache(records=[record(SID, asks=["launcher.recycle-on-expiry"])]))
    assert "does not ask about 1 launched session that" in one.detail


def test_the_name_in_every_launched_record_is_ok(log):
    row = keep_warm(cache(records=[record(SID), record(OTHER, asks=[])]))
    assert row.state == "ok" and row.fix is None
    assert row.detail == "cache's timer asks about every launched session it times"


def test_a_launched_codex_session_adds_the_subagent_limit(log):
    codex = {**record(SID), "harness": "codex"}
    row = keep_warm(cache(records=[codex]))
    assert row.state == "ok"
    assert row.detail == ("cache's timer asks about every launched session it times; "
                          + doctor.CODEX_SUBAGENT_LIMIT)
    assert "gpt-5.6-sol" in row.detail and "gpt-5.6-terra" in row.detail


def test_an_unlaunched_codex_record_adds_no_limit(log):
    codex = {**record(OTHER, asks=[]), "harness": "codex"}
    row = keep_warm(cache(records=[record(SID), codex]))
    assert row.detail == "cache's timer asks about every launched session it times"


def test_no_record_at_all_is_ok_when_cache_takes_the_subscription(log):
    row = keep_warm(cache())
    assert row.state == "ok"
    assert row.detail == ("cache takes the keep-warm subscription; no launched session is "
                          "being timed")


def test_no_launch_log_is_ok(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "path", lambda env=None: tmp_path / "none.db")
    assert keep_warm(cache(records=[record(SID, asks=[])])).state == "ok"


def test_a_launch_log_that_cannot_be_read_warns_and_names_the_error(log, monkeypatch):
    def busy(*args, **kwargs):
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(store, "resolve", busy)
    row = keep_warm(cache(records=[record(SID, asks=[])]))
    assert row.state == "warn" and "disk I/O error" in row.detail


def test_every_warning_says_what_a_launch_with_keep_warm_loses_and_names_no_button(log):
    launched(log, request_id="r2", session_id=THIRD)
    rows = [keep_warm(cache(asking=False, records=[record(SID, keyed=False)])),
            keep_warm(cache(expected=None, records=[record(SID, keyed=False)])),
            keep_warm(cache(records=[record(OTHER, keyed=False)])),
            keep_warm(cache(records=[record(SID, asks=[]), record(THIRD, asks=[])]))]
    for row in rows:
        assert row.state == "warn"
        assert "launched with keep-warm" in row.detail
        assert "Keep warm" not in row.detail and "offered" not in row.detail
