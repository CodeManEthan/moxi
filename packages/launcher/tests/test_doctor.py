"""The launcher's doctor rows: harness help, the queue timer's PATH, cache keep-warm and
the sessions cache's watcher doesn't cover."""

from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path
from threading import Barrier, Event, Lock
from types import SimpleNamespace

import pytest
from moxi import config, modules, paths, proc, terminal, units
from moxi.cli import main as moxi_main
from moxi.doctor import Row
from moxi.terminal import pasted_line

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
    monkeypatch.setattr(doctor, "cache_api_2", lambda: None)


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


def test_the_core_doctor_keeps_launcher_rows_with_an_unanswered_scratch_scan(monkeypatch, capsys):
    read = FakeHarness(every_matching())
    original = doctor.rows
    monkeypatch.setattr(doctor, "rows", lambda: original(read=read))
    expected = [row.name for row in doctor.rows()]
    entered, release, finished = Event(), Event(), Event()

    def scan():
        entered.set()
        try:
            release.wait(20)
            return Row("launcher", "scratch", "ok", "scan finished")
        finally:
            finished.set()

    queue_row = doctor.queue_row

    def queue_after_scan_started():
        assert entered.wait(5), "scratch waits for the queue row to finish"
        return queue_row()

    monkeypatch.setattr(doctor, "SCRATCH_DEADLINE_S", 0.2, raising=False)
    monkeypatch.setattr(doctor, "scratch_row", scan)
    monkeypatch.setattr(doctor, "queue_row", queue_after_scan_started)
    capsys.readouterr()
    try:
        moxi_main(["doctor", "launcher", "--json"])
        rows = [row for row in json.loads(capsys.readouterr().out) if row["module"] == "launcher"]
        names = [row["name"] for row in rows]
        assert "DOCTOR" not in names
        assert [name for name in names if name in expected and name != "scratch"] == [
            name for name in expected if name != "scratch"]
        [late] = [row for row in rows if row["name"] == "scratch"]
        assert late["state"] == "warn"
        assert "scratch scan had not finished" in late["problem"].lower()
        assert late["fix_words"] and late["fix_command"] == "moxi doctor launcher"
    finally:
        release.set()
        if entered.is_set():
            assert finished.wait(5)


def test_helps_read_ahead_diff_as_helps_read_one_by_one():
    helps = every_matching()
    helps[tuple(catalog.load("claude").helps[0].command)] += "\n  --brand-new  a flag\n"
    alone, ahead = FakeHarness(helps), FakeHarness(helps)
    readers = doctor._helps_ahead(catalog.HARNESSES, read=ahead)
    assert ([catalog.diff(harness, read=readers[harness]) for harness in catalog.HARNESSES]
            == [catalog.diff(harness, read=alone) for harness in catalog.HARNESSES])
    assert sorted(ahead.calls) == sorted(alone.calls)


@pytest.mark.parametrize("trouble", [{"missing": True}, {"fails": True}])
def test_a_help_read_ahead_that_gives_nothing_reads_as_it_does_alone(trouble):
    readers = doctor._helps_ahead(["codex"], read=FakeHarness({}, **trouble))
    assert (catalog.diff("codex", read=readers["codex"])
            == catalog.diff("codex", read=FakeHarness({}, **trouble)))


def test_the_helps_are_read_side_by_side(monkeypatch):
    monkeypatch.setattr(doctor.os, "cpu_count", lambda: 2)
    fake, both, counting = FakeHarness(every_matching()), Barrier(2), Lock()
    seen: list = []

    def read(argv):
        with counting:
            seen.append(argv)
            is_first = len(seen) <= 2
        if is_first:
            both.wait(timeout=20)       # raises unless a second read runs meanwhile
        return fake(argv)

    assert {row.state for row in doctor.rows(read=read)
            if row.name in ("catalog.claude", "catalog.codex")} == {"ok"}


def test_one_row_per_harness_and_ok_when_the_help_matches():
    helps = every_matching()
    rows = rows_for(FakeHarness(helps, version="2.1.314"))
    assert set(rows) == {"asking.claude", "asking.codex", "asking.grok", "asking.muse",
                         "asking.opencode", "catalog.antigravity", "catalog.claude", "catalog.codex",
                         "catalog.copilot", "catalog.grok", "catalog.muse",
                         "catalog.opencode", "catalog.pi", "memory cap", "queue",
                         "queue.path", "relaunch.fallback", "scratch", "usage.store"}
    assert all(row.module == "launcher" for row in rows.values())
    assert all(row.state == "ok" for name, row in rows.items()
               if name not in ("asking.muse", "memory cap", "queue", "queue.path", "usage.store"))
    assert rows["queue"].state == rows["queue.path"].state == "off"
    assert rows["catalog.codex"].detail == (
        "the catalog matches codex --help and codex exec --help and "
        "moxi-turns-acp-host --help (codex 2.1.314)")
    assert rows["catalog.muse"].detail == ("the catalog matches muse --help and muse exec "
                                           "--help and muse acp --help (muse 2.1.314)")


@pytest.mark.parametrize("reserve_mib", [0, 4096])
def test_both_doctors_suggest_the_same_memory_limit(monkeypatch, reserve_mib):
    slots_doctor = pytest.importorskip("moxi_slots.doctor")
    monkeypatch.setattr(slots_doctor.support, "system", lambda: slots_doctor.support.LINUX)
    suggested_cap = proc.suggested_cap
    # Supply a capping backend to the real calculator without probing the test machine.
    system = SimpleNamespace(platform="win32")
    monkeypatch.setattr(proc, "suggested_cap",
                        lambda: suggested_cap(total_mib=32 * 1024, system=system))
    config.set_value("moxi", "memory_gate.reserve_mib", reserve_mib, by="test")

    for row, kind in ((doctor.memory_cap_row(), "session"),
                      (slots_doctor.memory_cap_row(), "pane")):
        assert row.state == "off"
        assert "5632 MiB, and 3072 MiB of swap" in row.detail
        assert ("queue jobs may wait for it" in row.detail) == bool(reserve_mib)
        assert f"moxi config set {row.module} memory.{kind}_max_mib 5632" in row.fix
        assert f"moxi config set {row.module} memory.{kind}_swap_mib 3072" in row.fix


def test_launcher_doctor_explains_an_unavailable_memory_limit(monkeypatch):
    monkeypatch.setattr(proc, "suggested_cap",
                        lambda: proc.SuggestedCap(None, None, 8192, "no systemd user manager"))
    row = doctor.memory_cap_row()
    assert row.state == "off"
    assert row.detail == "No session memory limit can be made here (no systemd user manager)."
    assert row.fix is None


def test_launcher_doctor_says_when_the_memory_limits_cannot_be_checked(monkeypatch):
    def unread():
        raise OSError("no cgroup here")

    monkeypatch.setattr(proc, "cap_policy", unread)
    row = doctor.memory_cap_row()
    assert (row.name, row.state) == ("memory cap", "warn")
    assert row.detail == "Session memory limits could not be checked. no cgroup here"
    assert row.problem == "Session memory limits could not be checked"
    assert row.fix is None and row.fix_words is None and row.fix_command is None


def test_rows_that_cannot_read_the_launchers_settings_give_the_check(monkeypatch):
    from moxi_launcher import scratch, settings

    def unread(*args, **kwargs):
        raise config.ConfigError("settings.toml", "queue.enabled", "is no bool",
                                 "write true or false")

    monkeypatch.setattr(settings, "current", unread)
    monkeypatch.setattr(scratch, "inspect", unread)
    check = pasted_line(["moxi", "config", "launcher", "check"])
    found = {
        doctor.queue_row(): "The launcher's settings can't be read, so the run queue's "
                            "timer runs nothing",
        doctor.relaunch_fallback_row(): "The launcher's settings can't be read, so who "
                                        "hears of a failed relaunch isn't known",
        doctor.scratch_row(): "The launcher's settings can't be read, so the scratch "
                              "sweep can't tell what to remove",
    }
    assert [row.name for row in found] == ["queue", "relaunch.fallback", "scratch"]
    for row, problem in found.items():
        assert row.state == "warn" and "is no bool" in row.detail
        assert row.problem == problem
        assert row.fix_words == "Check the launcher's settings"
        assert row.fix_command == check
        assert row.fix == f"Check the launcher's settings. Run: {check}"


def test_launcher_doctor_shows_the_configured_memory_limit(monkeypatch):
    monkeypatch.setattr(proc, "suggested_cap", lambda: proc.SuggestedCap(5632, 3072, 32768))
    config.set_value("launcher", "memory.session_max_mib", 4096, by="test")
    config.set_value("launcher", "memory.session_swap_mib", 2048, by="test")
    row = doctor.memory_cap_row()
    assert row.state == "ok"
    assert "4096 MiB and 2048 MiB" in row.detail
    assert "5632 MiB, and 3072 MiB of swap" in row.detail
    assert row.fix is None


def test_usage_store_warns_when_the_queue_observed_another_store(monkeypatch):
    monkeypatch.setattr(
        usage_client, "api",
        lambda: SimpleNamespace(state_home=lambda: "/state/current"))
    monkeypatch.setattr(usage_client, "recorded_state_home", lambda: "/state/queue")
    found = doctor.usage_store_row()
    assert (found.state, found.name) == ("warn", "usage.store")
    assert "/state/current" in found.detail and "/state/queue" in found.detail
    assert found.problem == ("The run queue last found usage's store in another folder "
                             "than usage uses here")
    assert found.fix_words == ("Remove MOXI_USAGE_STATE_HOME from the launcher's service "
                               "environment and from the relaunch pass lists")
    assert found.fix_command is None and found.fix == found.fix_words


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
    listed = "Add this harness's accounts to the core's accounts list, moxi.accounts"
    assert found["account.seat.profile"].problem == (
        "A preset picks an account by profile folder, and the core's accounts list "
        "isn't set up yet")
    assert found["account.seat.named"].problem == (
        "A preset names an account still looked up through usage, not the core's "
        "accounts list")
    assert found["account.seat.profile"].fix_words == listed
    assert found["account.seat.named"].fix_words == listed
    assert found["account.rotation.queue"].problem == (
        "A queue rotation entry names one account and its preset pins another")
    assert found["account.rotation.queue"].fix_words == (
        f"{listed}, then make the entry and its preset agree")
    assert all(row.fix_command is None for row in found.values())


def test_pre_list_pins_that_disagree_and_defaults_pins_each_say_their_own(tmp_path):
    profile = tmp_path / "outside" / "profile"
    file = presets.path()
    file.parent.mkdir(parents=True, exist_ok=True)
    listed = "Add this harness's accounts to the core's accounts list, moxi.accounts"

    def rows_of(text: str) -> dict[str, Row]:
        file.write_text(text, encoding="utf-8")
        return {row.name: row for row in doctor.account_conflict_rows()}

    both = (f'profile_dir = {catalog.toml_literal(profile)}\naccount = "max"\n')
    found = rows_of(f"[defaults]\n{both}[seat.both]\n{both}"
                    '[seat.same]\naccount = "max"\n'
                    '[rotation.agree]\nharness = "claude"\nusage_account = "max"\n'
                    'preset = "seat.same"\n'
                    '[rotation.bare]\nharness = "claude"\nusage_account = "max"\n')
    assert found["account.defaults"].problem == (
        "The launch defaults pin an account and a profile folder that name different "
        "accounts")
    assert found["account.seat.both"].problem == (
        "A preset pins an account and a profile folder that name different accounts")
    for name in ("account.defaults", "account.seat.both"):
        assert found[name].state == "warn"
        assert found[name].fix_words == (
            f"{listed}, then make the two pins name the same account")
    for name in ("account.rotation.agree", "account.rotation.bare"):
        assert found[name].problem == (
            "A queue rotation entry's account is still looked up through usage, not the "
            "core's accounts list")
        assert found[name].fix_words == listed
    found = rows_of('[defaults]\naccount = "max"\n')
    assert found["account.defaults"].problem == (
        "The launch defaults name an account still looked up through usage, not the "
        "core's accounts list")
    assert found["account.defaults"].fix_words == listed
    found = rows_of(f"[defaults]\nprofile_dir = {catalog.toml_literal(profile)}\n")
    assert found["account.defaults"].problem == (
        "The launch defaults pick an account by profile folder, and the core's accounts "
        "list isn't set up yet")
    assert found["account.defaults"].fix_words == listed
    assert all(row.fix_command is None for row in found.values())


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
    assert row.problem == ("A relaunch pass list names Claude Code's folder variable, "
                           "which does not change a relaunch's account")
    assert row.fix_words == ("Take CLAUDE_CONFIG_DIR out of relaunch.pass_env, then from "
                             "relaunch.director_pass_env the same way")
    assert row.fix_command == pasted_line(
        ["moxi", "config", "set", "launcher", "relaunch.pass_env", "--remove",
         "CLAUDE_CONFIG_DIR"])
    path.write_text('[relaunch]\ndirector_pass_env = ["CLAUDE_CONFIG_DIR"]\n',
                    encoding="utf-8")
    row = doctor.account_pass_env_row()
    assert row.fix_words == "Take CLAUDE_CONFIG_DIR out of relaunch.director_pass_env"
    assert row.fix_command == pasted_line(
        ["moxi", "config", "set", "launcher", "relaunch.director_pass_env", "--remove",
         "CLAUDE_CONFIG_DIR"])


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
    assert row.problem == ("A launcher service sets Claude Code's folder, so every launch "
                           "it starts would use one profile")
    assert row.fix_words == ("Remove CLAUDE_CONFIG_DIR from that service's environment, "
                             "then install the launcher again or restart the service")
    assert row.fix_command is None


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
    assert found.problem == ("A failed relaunch of a live session would reach no awake "
                             "agent, only the operator's mail")
    assert found.fix_words == ("Name an agent to tell instead: moxi config set launcher "
                               "relaunch.fallback NAME")
    assert found.fix_command is None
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
    assert row.problem == ("Claude Code no longer has a flag the launcher sets, so a "
                           "launch that sets it would be refused")
    assert row.fix_words == ("Update moxi-launcher, or install the harness version its "
                             "catalog was checked against")
    assert row.fix_command is None


def test_a_removed_flag_fails_though_the_other_help_could_not_be_read():
    helps = every_matching()
    helps[("codex", "--help")] = help_text(expected_flags("codex", "codex") - {"-m"})
    fake = FakeHarness(helps)

    def read(argv):
        if tuple(argv) == ("codex", "exec", "--help"):
            raise OSError("permission denied")
        return fake(argv)

    row = rows_for(read)["catalog.codex"]
    assert row.state == "fail"
    assert row.problem == ("Codex no longer has a flag the launcher sets, so a launch "
                           "that sets it would be refused")
    assert row.fix_words == ("Update moxi-launcher, or install the harness version its "
                             "catalog was checked against")
    assert row.fix_command is None
    assert "codex --help no longer lists -m" in row.detail
    assert "permission denied" in row.detail


def test_an_added_flag_warns_and_names_it():
    helps = every_matching()
    helps[("codex", "exec", "--help")] = help_text(expected_flags("codex", "exec")
                                                   | {"--new-one"})
    row = rows_for(FakeHarness(helps))["catalog.codex"]
    assert row.state == "warn"
    assert "codex exec --help lists flags the catalog does not know: --new-one" in row.detail
    assert row.problem == "Codex has flags the launcher's catalog does not know yet"
    assert row.fix_words == "Nothing to do now: an unknown flag needs --off-posture"
    assert row.fix_command is None


def test_a_flag_that_differs_in_two_ways_says_so_in_one_sentence():
    def diff_of(**found):
        help_ = SimpleNamespace(command="codex --help", error=None, version=None,
                                removed=(), added=(), gone=(), mismatched=())
        help_.__dict__.update(found)
        return SimpleNamespace(harness="codex", missing=False, helps=(help_,))

    gone = doctor.catalog_row(diff_of(gone=("--old",)))
    assert gone.state == "warn" and gone.problem == (
        "Codex no longer has a flag the launcher's catalog lists, one no launch sets")
    assert gone.fix_words == "Nothing to do now"
    assert gone.fix_command is None
    other = doctor.catalog_row(diff_of(mismatched=("--shape",)))
    assert other.problem == ("Codex takes another kind of value for a flag than the "
                             "launcher's catalog holds")
    assert other.fix_words == "Nothing to do now"
    assert other.fix_command is None
    drift = doctor.catalog_row(diff_of(gone=("--old",), mismatched=("--shape",)))
    assert drift.problem == ("Codex's flags differ from the launcher's catalog in more "
                             "than one way")
    assert drift.fix_words == "Nothing to do now"
    assert drift.fix_command is None
    both = doctor.catalog_row(diff_of(gone=("--old",), added=("--new",)))
    assert both.problem == ("Codex's flags differ from the launcher's catalog in more "
                            "than one way")
    assert both.fix_words == "Nothing to do now: an unknown flag needs --off-posture"
    assert both.fix_command is None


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
    assert row.problem == ("Codex's help could not be read, so its flags were not checked "
                           "against the launcher's catalog")
    assert row.fix is None and row.fix_words is None and row.fix_command is None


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
    assert (row.name, row.state) == ("child.child", "warn")
    assert row.problem == ("A child session still runs though the session that started it "
                           "has ended")
    assert row.fix_words == "End the child session"
    assert row.fix_command == pasted_line(["moxi", "launcher", "end-child", "child"])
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
    assert row.problem == ("The queue's timer would not find a harness that your terminal "
                           "finds")
    assert row.fix_words is None and row.fix_command is None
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
    assert row.problem == ("The queue's timer would start another copy of a harness than "
                           "your terminal does")
    assert row.fix_words is None and row.fix_command is None
    assert row.detail == (f"claude on your terminal's PATH is {there}, but the queue's "
                          f"timer would start {timer}")


def test_queue_path_says_both_faults_and_keeps_the_systems_fix_whole(tmp_path, monkeypatch):
    there_dir, timer_dir, venv_dir = tmp_path / "there", tmp_path / "timer", tmp_path / "venv"
    tool(there_dir, "claude")
    tool(timer_dir, "claude")
    tool(venv_dir, "codex")
    write_path(os.pathsep.join([str(there_dir), str(venv_dir)]))
    queue_search(monkeypatch, units.SearchPath(str(timer_dir), "the user manager", None,
                                               "fix the timer PATH"))
    monkeypatch.setattr(doctor, "_rotation_commands", lambda: ["claude", "codex"])
    monkeypatch.setattr(units, "path_source", lambda: None)
    monkeypatch.setattr(
        units, "recorded_path",
        lambda: units.TakenPath(None, ((str(venv_dir), "a venv's"),), "nothing taken", "path"))
    row = doctor.queue_path_row()
    assert row.state == "warn"
    assert row.problem == ("The queue's timer would miss one harness and start another "
                           "copy of one than your terminal does")
    # The system's fix stays as it came, under the words the row writes for the folder
    # that units left out.
    assert row.fix == "fix the timer PATH" and row.fix_command is None
    assert row.fix_words == (
        "Put codex in a folder that is a full path, exists and isn't a virtual "
        f"environment's, since {venv_dir} is left out of units' PATH (a venv's), then type "
        "moxi modules in your own terminal and run moxi install launcher")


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
    assert row.problem == ("Where the queue's timer looks for programs can't be told, so "
                           "it may not find your harnesses")
    assert row.fix_words is None and row.fix_command is None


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
    assert row.problem == ("The queue's timer would not find a harness that your terminal "
                           "finds")
    assert row.fix_words == (
        "Put claude in a folder that is a full path, exists and isn't a virtual "
        f"environment's, since {bin_dir} is left out of units' PATH (a venv's), then type "
        "moxi modules in your own terminal and run moxi install launcher")
    assert row.fix == row.fix_words and row.fix_command is None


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
    monkeypatch.setattr(doctor, "cache_api_2", lambda: covering([]))
    helps = every_matching()
    names = [row.name for row in doctor.rows(read=FakeHarness(helps))]
    assert names == ["catalog.antigravity", "catalog.claude", "catalog.codex",
                     "catalog.copilot", "catalog.grok", "catalog.muse",
                     "catalog.opencode", "catalog.pi", "asking.claude",
                     "asking.codex", "asking.grok", "asking.muse",
                     "asking.opencode", "queue",
                     "queue.path", "relaunch.fallback", "memory cap", "scratch", "usage.store",
                     "keep-warm.timer", "session.clock"]


def test_the_row_is_absent_without_cache(monkeypatch):
    monkeypatch.setattr(doctor, "cache_api_2", lambda: covering([]))
    helps = every_matching()
    found = rows_for(FakeHarness(helps))
    assert "keep-warm.timer" not in found and "session.clock" not in found


def test_a_cache_without_asking_warns_to_upgrade_it_and_offers_no_restart(log):
    row = keep_warm(cache(asking=False, records=[record(SID, keyed=False)]))
    assert (row.module, row.name, row.state) == ("launcher", "keep-warm.timer", "warn")
    assert "older than 0.1.6" in row.detail and "upgrade moxi-cache" in row.detail
    assert row.problem == ("The installed cache is too old to say whether launched "
                           "sessions are kept warm")
    assert row.fix_words == "Upgrade moxi-cache, then restart its watcher"
    assert row.fix_command is None


def test_a_cache_that_answers_null_is_older_and_warns_to_upgrade_it(log):
    api = cache(expected=None, records=[record(SID, keyed=False)])
    row = keep_warm(api)
    assert row.state == "warn"
    assert row.problem == ("The installed cache is too old to keep launched sessions warm "
                           "on this system")
    assert row.fix_words == "Upgrade moxi-cache, then restart its watcher"
    assert row.fix_command is None
    assert "older than the launcher's subscriptions" in row.detail
    assert "upgrade moxi-cache" in row.detail
    assert api.asked == [{}]


def test_cache_refusing_the_subscription_warns_and_points_at_its_timers(log):
    row = keep_warm(cache(expected=("launcher.recycle-on-expiry",), records=[record(SID)]))
    assert row.state == "warn"
    assert row.problem == ("Cache refuses the launcher's keep-warm request, so no launched "
                           "session is kept warm")
    assert row.fix_words == "See the reason, listed under refused"
    assert row.fix_command == pasted_line(["moxi", "cache", "timers"])
    assert "does not take the launcher's keep-warm subscription" in row.detail


def test_a_fresh_record_without_asks_of_any_session_warns_to_restart(log):
    row = keep_warm(cache(records=[record(OTHER, keyed=False)]))
    assert row.state == "warn"
    assert row.problem == ("Cache's watcher was started before cache was upgraded, so "
                           "launched sessions are not kept warm")
    assert row.fix_words == doctor.RESTART == (
        "Restart cache's watcher, or without services stop moxi cache watch and start it "
        "again")
    assert row.fix_command == pasted_line(["moxi", "services", "restart", "cache/watch"])
    assert "started before cache was upgraded" in row.detail


def test_a_stale_record_without_asks_says_nothing_of_the_running_watcher(log):
    row = keep_warm(cache(records=[record(SID, keyed=False, ago_s=60.0)]))
    assert row.state == "ok"


def test_a_launched_session_s_record_without_the_subscription_warns_with_the_count(
        log):
    launched(log, request_id="r2", session_id=THIRD)
    row = keep_warm(cache(records=[record(SID, asks=[]), record(THIRD, asks=None),
                                   record(OTHER, asks=[])]))
    assert row.state == "warn"
    assert row.problem == ("Cache's watcher does not ask about some launched sessions, so "
                           "keep-warm does nothing for them")
    assert "does not ask about 2 launched sessions" in row.detail
    one = keep_warm(cache(records=[record(SID, asks=["launcher.recycle-on-expiry"])]))
    assert "does not ask about 1 launched session that" in one.detail
    assert one.problem == ("Cache's watcher does not ask about a launched session, so "
                           "keep-warm does nothing for it")
    for found in (row, one):
        assert found.fix_words == doctor.RESTART
        assert found.fix_command == pasted_line(
            ["moxi", "services", "restart", "cache/watch"])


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
    assert row.problem == ("The launch log could not be read, so whether launched sessions "
                           "are kept warm is not known")
    assert row.fix is None and row.fix_words is None and row.fix_command is None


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


# -- session.clock -----------------------------------------------------------------------


def covering(entries, *, records=()):
    """cache's interface 2 whose watcher reads and names `entries` as uncovered; None for
    `entries` answers as a watcher that isn't reading."""
    cache_api = modules.load("cache", interface=2).api
    return SimpleNamespace(uncovered=lambda: None if entries is None else
                           [dict(e) for e in entries],
                           clock_records=lambda: [dict(r) for r in records],
                           uncovered_fix=cache_api.uncovered_fix,
                           claude_dir_words=cache_api.claude_dir_words)


#: cache's fix for a session whose folder can be read, which the row gives as cache does.
UNLISTED_FIX = "add the folder to the core's accounts list (moxi config moxi, accounts)"


def entry(session, *, pid=4242, claude_dir="/home/you/.claude-other"):
    return {"session": session, "pid": pid, "folder": claude_dir}


@pytest.fixture
def offered(monkeypatch):
    """Every launcher row offered for every harness, so a setting a launch has can act."""
    monkeypatch.setattr(catalog.Row, "offered",
                        lambda self, available=None, harness=None: True)


@pytest.fixture
def home(monkeypatch):
    monkeypatch.setattr(paths, "home", lambda env=None: Path("/home/you"))


def own_process(conn, request_id="r1"):
    """Make the launch `request_id`'s own process this test's."""
    ident = proc.identity(os.getpid())
    conn.execute("UPDATE launches SET pid = ?, pid_started = ? WHERE request_id = ?",
                 (ident.pid, ident.started, request_id))
    return ident


def hold(conn, request_id, session_id):
    """Make the launch `request_id` hold `session_id` too, as a resume of it does."""
    conn.execute("INSERT INTO session_ids (session_id, request_id, source, seen_at) "
                 "VALUES (?, ?, 'resume', '2026-01-01T00:00:00Z')", (session_id, request_id))


def clock(api) -> Row | None:
    return doctor.session_clock_row(api)


def test_a_launch_with_keep_warm_in_an_uncovered_session_fails_with_its_dir(
        log, offered, home):
    row = clock(covering([entry(SID)]))
    assert (row.module, row.name, row.state) == ("launcher", "session.clock", "fail")
    assert "1 live launch has a setting that acts only on a session with a clock" in row.detail
    assert f"{SID} (keep-warm; folder ~/.claude-other)" in row.detail
    assert "no keep-warm nudge or handoff prompt is sent" in row.detail
    assert "no clear or compact happens by itself at expiry" in row.detail
    assert "moxi launcher clear-expired still works" in row.detail
    assert row.problem == ("Cache's watcher doesn't cover a live launch's session, so its "
                           "keep-warm or expiry setting can't act")
    # The fix is cache's own text, so it stays whole.
    assert row.fix == UNLISTED_FIX
    assert row.fix_words is None and row.fix_command is None


def test_an_act_at_expiry_alone_is_named_and_an_identity_names_the_launch(
        log, offered, home):
    launched(log, request_id="r2", session_id=THIRD,
             values={"keep_warm": "off", "recycle_on_expiry": "compact"})
    log.execute("UPDATE launches SET identity = 'ann', scope = 'moxi' WHERE request_id = 'r2'")
    row = clock(covering([entry(THIRD, claude_dir=None)]))
    assert row.state == "fail"
    assert "ann@moxi (compact at expiry; its folder can't be read)" in row.detail
    assert row.fix == ("for a session whose folder can't be read, restart it with turns' "
                       f"doctor clean, or read its record: moxi cache read {THIRD}")


def test_handoff_before_expiry_alone_counts_when_uncovered(log, offered, home):
    log.execute("UPDATE launches SET values_json = ?", ('{"handoff_before_expiry": "on"}',))
    row = clock(covering([entry(SID)]))
    assert row.state == "fail"
    assert f"{SID} (handoff before expiry; folder ~/.claude-other)" in row.detail
    assert row.fix == UNLISTED_FIX
    row = clock(covering([]))
    assert row.state == "ok" and row.fix is None
    assert ("every live launch with keep-warm on, a clear or compact at expiry set, "
            "or handoff before expiry on") in row.detail


def test_all_settings_are_named_and_both_fixes_given(log, offered, home):
    launched(log, request_id="r2", session_id=THIRD,
             values={"handoff_before_expiry": "on", "recycle_on_expiry": "clear"})
    row = clock(covering([entry(SID), entry(THIRD, claude_dir=None)]))
    assert f"{THIRD} (keep-warm and clear at expiry and handoff before expiry;" in row.detail
    assert "2 live launches have" in row.detail
    assert row.fix.startswith(UNLISTED_FIX + "; for a session whose folder")


def test_the_fix_and_claude_dir_words_are_what_cache_s_api_gives(log, offered):
    """One owner for the words: the row says what cache's own row would."""
    api = covering([entry(SID)])
    api.uncovered_fix = lambda entries: f"cache's fix for {entries[0]['session']}"
    api.claude_dir_words = lambda claude_dir: f"cache's words for {claude_dir}"
    row = clock(api)
    assert row.fix == f"cache's fix for {SID}"
    assert f"{SID} (keep-warm; cache's words for /home/you/.claude-other)" in row.detail


def test_a_watched_session_and_an_uncovered_one_of_no_launch_are_ok(log, offered):
    row = clock(covering([entry(OTHER)]))
    assert row.state == "ok" and row.fix is None
    assert row.detail.startswith("cache's watcher covers the session of every live launch")


def test_a_setting_not_offered_here_names_no_launch(log, monkeypatch):
    log.execute("UPDATE launches SET values_json = ?",
                ('{"keep_warm": "on", "handoff_before_expiry": "on"}',))
    monkeypatch.setattr(catalog.Row, "offered",
                        lambda self, available=None, harness=None: harness != "claude")
    row = clock(covering([entry(SID)]))
    assert row.state == "ok"
    assert row.detail == ("no live launch has keep-warm on, a clear or compact at expiry "
                          "set, or handoff before expiry on")


@pytest.mark.parametrize("values", [
    {"keep_warm": "off"},
    {"keep_warm": "off", "handoff_before_expiry": "off"},
])
def test_no_launch_with_a_clock_setting_has_no_row_unless_cache_answers(log, offered, values):
    log.execute("UPDATE launches SET values_json = ?", (json.dumps(values),))
    assert clock(covering([entry(SID)])).state == "ok"
    assert clock(covering(None)) is None
    assert clock(None) is None
    assert clock(SimpleNamespace(clock_records=list)) is None


def test_a_cache_without_uncovered_warns_that_it_is_not_known(log, offered):
    for api in (None, SimpleNamespace(clock_records=list)):
        row = clock(api)
        assert row.state == "warn"
        assert row.problem == ("The installed cache is too old to say whether keep-warm, "
                               "expiry or handoff settings act on live launches")
        assert row.fix_words == "Upgrade moxi-cache" and row.fix_command is None
        assert "too old to say which sessions its watcher doesn't cover" in row.detail
        assert "handoff before expiry on" in row.detail


def test_a_watcher_that_isn_t_reading_warns_and_points_at_cache_s_row(log, offered):
    row = clock(covering(None))
    assert row.state == "warn"
    assert row.problem == ("Cache's watcher isn't reading, so whether it covers the live "
                           "launches' sessions is not known")
    assert row.fix_words == "See cache's own checks, which say why"
    assert row.fix_command == pasted_line(["moxi", "cache", "doctor"])
    assert "1 live launch has keep-warm on" in row.detail
    assert "handoff before expiry on" in row.detail
    assert "cache's watcher isn't reading" in row.detail


def test_a_launch_log_that_cannot_be_read_warns_whatever_cache_says(log, offered,
                                                                    monkeypatch):
    def busy(*args, **kwargs):
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(store, "session_ids", busy)
    for api in (None, covering(None), covering([entry(SID)])):
        row = clock(api)
        assert row.state == "warn" and "disk I/O error" in row.detail
        assert "launch log could not be read" in row.detail
        assert row.problem == ("The launch log could not be read, so whether cache's "
                               "watcher covers the live launches is not known")
        assert row.fix is None and row.fix_words is None and row.fix_command is None
        assert "handoff before expiry" in row.detail


def test_no_launch_log_is_ok_when_cache_answers(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "path", lambda env=None: tmp_path / "none.db")
    assert clock(covering([entry(SID)])).state == "ok"


def test_a_resumed_id_is_named_for_the_live_launch_and_not_the_newer_one_that_ended(
        log, offered, home):
    launched(log, request_id="r2", session_id=THIRD, claimed=False)
    hold(log, "r2", SID)
    log.execute("UPDATE launches SET identity = 'gone' WHERE request_id = 'r2'")
    row = clock(covering([entry(SID)]))
    assert row.state == "fail" and "1 live launch has" in row.detail
    assert "gone" not in row.detail


def test_two_live_launches_holding_one_id_are_both_named(log, offered, home):
    launched(log, request_id="r2", session_id=THIRD)
    hold(log, "r2", SID)
    log.execute("UPDATE launches SET identity = 'second' WHERE request_id = 'r2'")
    row = clock(covering([entry(SID)]))
    assert "2 live launches have" in row.detail
    assert "second (keep-warm" in row.detail and f"{SID} (keep-warm" in row.detail


def test_a_clear_whose_new_id_the_log_has_not_learned_is_named_by_its_process(
        log, offered, home):
    ident = own_process(log)
    new = "44444444-4444-4444-8444-444444444444"
    row = clock(covering([entry(new, pid=ident.pid)]))
    assert row.state == "fail" and f"{new} (keep-warm" in row.detail
    recorded = {"session": new, "pid": ident.pid, "process_started": ident.started}
    assert clock(covering([entry(new, pid=ident.pid)], records=[recorded])).state == "fail"


def test_a_pid_whose_start_time_is_another_process_s_names_no_launch(log, offered):
    ident = own_process(log)
    new = "44444444-4444-4444-8444-444444444444"
    older = {"session": new, "pid": ident.pid, "process_started": ident.started - 600}
    assert clock(covering([entry(new, pid=ident.pid)], records=[older])).state == "ok"
    assert clock(covering([entry(new, pid=ident.pid + 1)])).state == "ok"


def test_at_most_five_launches_are_named_then_how_many_more(log, offered, home):
    for n in range(2, 8):
        sid = f"{n}{n}{n}{n}{n}{n}{n}{n}-0000-4000-8000-000000000000"
        launched(log, request_id=f"r{n}", session_id=sid)
    entries = [entry(sid) for (sid,) in log.execute("SELECT session_id FROM launches")]
    row = clock(covering(entries))
    assert "7 live launches have" in row.detail
    assert row.detail.count("(keep-warm;") == 5
    assert "and 2 more." in row.detail
