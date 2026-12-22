"""sessions' `cloud` doctor row: what a timed pull of a cloud session will use.

A stand-in `claude` answers `auth status --json` with the text of `auth.json` beside it
and keeps the environment it ran with in `env.json`. No test runs a real `claude`.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest
from conftest import write_config
from moxi_dev.testing import console_script

from moxi import terminal, times, units
from moxi_sessions import cloud, cloudpull, cloudstop, doctor

KEY_A = "session_" + "A1" * 10
KEY_B = "session_" + "B2" * 10
NOW = 1_800_000_000.0

FAKE_CLAUDE = """\
import json, os, sys
here = os.path.dirname(__file__)
if sys.argv[1:] != ["auth", "status", "--json"]:
    sys.exit(2)
with open(os.path.join(here, "env.json"), "w", encoding="utf-8") as fh:
    json.dump(dict(os.environ), fh)
with open(os.path.join(here, "auth.json"), encoding="utf-8") as fh:
    sys.stdout.write(fh.read())
"""

SIGNED_IN = {"loggedIn": True, "authMethod": "claude.ai", "configDirectory": "x"}


@pytest.fixture
def enabled(own_config):
    write_config(own_config, "[cloud]\nenabled = true\n")
    return own_config


@pytest.fixture
def timer(monkeypatch):
    """The core's unit states for sessions: the `cloud` timer `active` unless a test sets
    `timer.state` (None: no state at all)."""
    holder = SimpleNamespace(state="active", detail=None)

    def status(module, **_kwargs):
        assert module == "sessions"
        if holder.state is None:
            return []
        return [SimpleNamespace(module="sessions", name="cloud", kind="timer",
                                state=holder.state, detail=holder.detail)]

    monkeypatch.setattr(units, "status", status)
    return holder


@pytest.fixture
def bin_dir(tmp_path) -> Path:
    """A folder holding the stand-in `claude`, signed in with claude.ai."""
    claude_dir = tmp_path / "claude-bin"
    claude_dir.mkdir()
    console_script(claude_dir, "claude", FAKE_CLAUDE)
    console_script(claude_dir, "git")
    say_auth(claude_dir, SIGNED_IN)
    return claude_dir


@pytest.fixture
def empty_dir(tmp_path) -> Path:
    bare_dir = tmp_path / "no-claude"
    bare_dir.mkdir()
    return bare_dir


def say_auth(claude_dir: Path, answer) -> None:
    text = answer if isinstance(answer, str) else json.dumps(answer)
    (claude_dir / "auth.json").write_text(text, encoding="utf-8")


def ran_env(claude_dir: Path) -> dict:
    return json.loads((claude_dir / "env.json").read_text(encoding="utf-8"))


def record_with(terminal_record, path_dir: Path, config_dir: Path) -> None:
    env = {"PATH": str(path_dir), "HOME": os.environ["HOME"],
           "CLAUDE_CONFIG_DIR": str(config_dir)}
    for name in ("PATHEXT", "USERPROFILE", "HOMEDRIVE", "HOMEPATH"):
        if os.environ.get(name):
            env[name] = os.environ[name]
    terminal_record(env)


@pytest.fixture
def ready(enabled, timer, bin_dir, empty_dir, tmp_path, terminal_record, monkeypatch):
    """Everything a timed pull needs: the record's PATH holds `claude`, this shell's
    doesn't, and this shell names another config claude_dir than the record."""
    record_config = tmp_path / "record-claude"
    record_with(terminal_record, bin_dir, record_config)
    monkeypatch.setenv("PATH", str(empty_dir))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "shell-claude"))
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "from-the-shell")
    return SimpleNamespace(bin_dir=bin_dir, config=record_config)


def add_pulled(key: str, answer: str, *, at: float, line: str | None = None,
               times_over: int = 1, gap: dict | None = None,
               newest_line_at: str | None = None) -> None:
    cloud.cloud_add(key, source="hand", now=at - 60)

    def apply(doc):
        entry = doc["sessions"][cloud.HARNESS][key]
        for _ in range(times_over):
            cloud.after_pull(entry, answer, now=at, line=line, new_lines=1,
                             lines_stored=3 if answer == cloud.OK else None,
                             newest_line_at=newest_line_at, gap=gap)

    cloud.change(apply)


# --- off, and the config ----------------------------------------------------------------

def test_the_row_is_off_while_cloud_pulls_are_off(timer):
    row = doctor.cloud_row()
    assert (row.module, row.name, row.state) == ("sessions", "cloud", "off")
    assert "moxi config set sessions cloud.enabled true" in row.detail


def test_the_row_is_the_last_of_the_doctors_rows(timer):
    assert [row.name for row in doctor.rows()][-1] == "cloud"


# --- the environment a timed pull uses --------------------------------------------------

def test_ok_when_the_records_path_holds_claude_though_this_shells_does_not(ready):
    row = doctor.cloud_row()
    assert row.state == "ok", row.detail
    found = str(Path(ready.bin_dir, "claude.exe" if os.name == "nt" else "claude"))
    assert os.path.normcase(found) in os.path.normcase(row.detail)
    assert str(ready.config) in row.detail
    assert "signed in with claude.ai" in row.detail
    assert "no cloud session is recorded yet" in row.detail
    env = ran_env(ready.bin_dir)
    folded = {name.upper(): value for name, value in env.items()} if os.name == "nt" else env
    assert folded["CLAUDE_CONFIG_DIR"] == str(ready.config)
    assert folded["PATH"] == str(ready.bin_dir)
    assert "CLAUDE_CODE_OAUTH_TOKEN" not in folded
    assert "MOXI_HOME" not in folded


def test_warn_when_this_shells_path_holds_claude_and_the_records_does_not(
        enabled, timer, bin_dir, empty_dir, tmp_path, terminal_record, monkeypatch):
    record_with(terminal_record, empty_dir, tmp_path / "record-claude")
    monkeypatch.setenv("PATH", str(bin_dir))
    row = doctor.cloud_row()
    assert row.state == "warn"
    assert cloudpull.NO_CLAUDE in row.detail
    assert not (bin_dir / "env.json").exists()


def test_warn_naming_the_cores_step_when_there_is_no_terminal_record(enabled, timer,
                                                                     bin_dir, monkeypatch):
    monkeypatch.setenv("PATH", str(bin_dir))
    row = doctor.cloud_row()
    assert row.state == "warn"
    assert "there is no terminal record" in row.detail
    assert terminal.RECORD_COMMAND in row.fix
    assert not (bin_dir / "env.json").exists()


def test_warn_when_the_terminal_record_cant_be_read(enabled, timer, monkeypatch, tmp_path):
    held = terminal.Unreadable(tmp_path / "terminal.json", PermissionError(13, "denied"))
    monkeypatch.setattr(terminal, "read", lambda *a, **k: held)
    row = doctor.cloud_row()
    assert row.state == "warn"
    assert "can't be read" in row.detail and terminal.RECORD_COMMAND in row.fix


@pytest.mark.parametrize("answer, said", [
    ({"loggedIn": False}, "isn't signed in; a pull needs a claude.ai sign-in"),
    ({"loggedIn": True, "authMethod": "api_key"},
     "is signed in with api_key, not claude.ai; a pull needs a claude.ai sign-in"),
    ("not json", "gave no answer sessions can read"),
])
def test_warn_when_claude_is_not_signed_in_with_claude_ai(ready, answer, said):
    say_auth(ready.bin_dir, answer)
    row = doctor.cloud_row()
    assert row.state == "warn"
    assert said in row.detail
    if isinstance(answer, dict):
        assert row.fix == doctor.SIGN_IN_FIX


# --- the timer --------------------------------------------------------------------------

@pytest.mark.parametrize("state", ["missing", None])
def test_warn_when_the_core_reports_the_cloud_timer_not_written(ready, timer, state):
    timer.state = state
    row = doctor.cloud_row()
    assert row.state == "warn"
    assert "the cloud timer isn't written" in row.detail
    assert row.fix == "moxi install sessions"


def test_warn_when_no_supervisor_writes_the_timer(ready, timer):
    timer.state, timer.detail = "nobackend", "no supervisor on this system"
    row = doctor.cloud_row()
    assert row.state == "warn" and "no supervisor on this system" in row.detail


# --- the list ---------------------------------------------------------------------------

def test_warn_when_the_newest_pull_failed(ready):
    add_pulled(KEY_A, cloud.OK, at=NOW - 3600)
    add_pulled(KEY_B, cloud.FAILED, at=NOW, line="no copy was written")
    row = doctor.cloud_row()
    assert row.state == "warn"
    assert f"the newest pull, of {KEY_B} at {times.near(NOW)}, answered failed" in row.detail
    assert "no copy was written" in row.detail


def test_an_older_failed_pull_is_no_warning(ready):
    add_pulled(KEY_B, cloud.FAILED, at=NOW - 3600)
    add_pulled(KEY_A, cloud.OK, at=NOW)
    assert doctor.cloud_row().state == "ok"


def test_warn_when_a_session_is_failing(ready):
    add_pulled(KEY_B, cloud.FAILED, at=NOW - 3600, times_over=cloud.IN_A_ROW)
    add_pulled(KEY_A, cloud.OK, at=NOW)
    row = doctor.cloud_row()
    assert row.state == "warn"
    assert f"failing, after {cloud.IN_A_ROW} failed pulls in a row: {KEY_B}" in row.detail


def test_warn_while_the_leftover_copy_is_still_there(ready, tmp_path):
    left = tmp_path / "left.jsonl"
    left.write_text("{}\n", encoding="utf-8")

    def leave(path):
        def apply(doc):
            doc["leftover"] = str(path)
        cloud.change(apply)

    leave(left)
    row = doctor.cloud_row()
    assert row.state == "warn" and f"a pull's copy is still at {left}" in row.detail
    assert "claude purge" in row.fix
    left.unlink()
    assert doctor.cloud_row().state == "ok"


def test_ok_gives_the_counts_by_state_the_newest_pull_and_the_gaps(ready):
    gap = {"at": cloud.now_stamp(NOW - 7200), "note": "a turn lost"}
    add_pulled(KEY_A, cloud.OK, at=NOW - 7200, gap=gap)
    add_pulled(KEY_B, cloud.OK, at=NOW)

    def settle(doc):
        doc["sessions"][cloud.HARNESS][KEY_A]["state"] = cloud.SETTLED
    cloud.change(settle)

    row = doctor.cloud_row()
    assert row.state == "ok", row.detail
    assert "2 cloud sessions: 1 live, 1 settled" in row.detail
    assert f"newest pull {times.near(NOW)} (ok)" in row.detail
    assert f"gaps in {KEY_A} (1)" in row.detail


def test_every_problem_is_named_in_one_row(ready, timer):
    timer.state = "missing"
    say_auth(ready.bin_dir, {"loggedIn": False})
    add_pulled(KEY_B, cloud.FAILED, at=NOW, times_over=cloud.IN_A_ROW)
    row = doctor.cloud_row()
    assert row.state == "warn"
    for said in ("isn't signed in", "the cloud timer isn't written", "answered failed",
                 "failing"):
        assert said in row.detail
    assert doctor.SIGN_IN_FIX in row.fix and "moxi install sessions" in row.fix


# --- the stop, git, and sessions set aside ----------------------------------------------

@pytest.mark.parametrize("is_enabled", [True, False])
def test_fail_with_the_words_and_the_command_while_pulls_are_stopped(own_config, timer,
                                                                    is_enabled):
    write_config(own_config, f"[cloud]\nenabled = {str(is_enabled).lower()}\n")
    kept = cloudstop.keep(cloudstop.begin(KEY_A, now=NOW),
                          cloudstop.Proof(free=False, why="made up", turns=1))
    row = doctor.cloud_row()
    assert (row.state, row.fix) == ("fail", cloudstop.ENABLE_COMMAND)
    assert row.detail == cloudstop.words(kept)


def test_warn_with_no_git_on_the_records_path(ready):
    for path in ready.bin_dir.glob("git*"):
        path.unlink()
    row = doctor.cloud_row()
    assert row.state == "warn" and cloudpull.NO_GIT in row.detail


def test_warn_when_the_empty_repository_is_refused(ready):
    add_pulled(KEY_A, cloud.NO_CHECKOUT, at=NOW)
    row = doctor.cloud_row()
    assert row.state == "warn"
    assert "empty repository" in row.detail and KEY_A in row.detail
    assert "moxi sessions cloud pull" in row.fix


def test_sessions_set_aside_are_named(ready):
    add_pulled(KEY_A, cloud.NOT_FOUND, at=NOW, times_over=cloud.IN_A_ROW)
    row = doctor.cloud_row()
    assert row.state == "ok" and f"no history of them: {KEY_A}" in row.detail
    add_pulled(KEY_B, cloud.REFUSED, at=NOW, line="made-up words",
               times_over=cloud.REFUSED_IN_A_ROW)
    row = doctor.cloud_row()
    assert row.state == "warn" and f"{KEY_B} (made-up words)" in row.detail


def test_warn_when_the_newest_pulls_of_several_sessions_found_none(ready):
    """What another account's folder answers for every session."""
    add_pulled(KEY_A, cloud.NOT_FOUND, at=NOW)
    assert doctor.cloud_row().state == "ok"
    add_pulled(KEY_B, cloud.NOT_FOUND, at=NOW + 60)
    row = doctor.cloud_row()
    assert row.state == "warn"
    assert f"{KEY_B}, {KEY_A}, all answered that the cloud has no such session" in row.detail
    assert "may be signed in to another account" in row.detail
    assert "moxi sessions cloud add SESSION" in row.fix


def test_a_session_found_since_the_misses_is_no_warning(ready):
    add_pulled(KEY_A, cloud.NOT_FOUND, at=NOW)
    add_pulled(KEY_B, cloud.OK, at=NOW + 60)
    assert doctor.cloud_row().state == "ok"


# --- the unit's environment -------------------------------------------------------------

def test_the_timers_env_takes_no_shell_configuration():
    shell = {"USER": "you", "LANG": "C.UTF-8", "PATH": "/shell/bin",
             "CLAUDE_CONFIG_DIR": "/shell/claude", "ANTHROPIC_API_KEY": "k"}
    env = doctor.timer_env(shell, is_windows=False)
    assert {name: env[name] for name in ("USER", "LANG")} == {"USER": "you",
                                                               "LANG": "C.UTF-8"}
    for name in ("PATH", "CLAUDE_CONFIG_DIR", "ANTHROPIC_API_KEY"):
        assert name not in env


def test_on_windows_the_timers_env_holds_the_users_saved_variables():
    shell = {"SystemRoot": r"C:\Windows", "Path": r"C:\shell", "ANTHROPIC_API_KEY": "k"}
    saved = {"TEMP": r"C:\Users\you\AppData\Local\Temp", "Path": r"C:\saved"}
    env = doctor.timer_env(shell, is_windows=True, saved=saved)
    assert env["SystemRoot"] == r"C:\Windows"
    assert env["TEMP"] == saved["TEMP"] and env["Path"] == r"C:\saved"
    assert "ANTHROPIC_API_KEY" not in env
