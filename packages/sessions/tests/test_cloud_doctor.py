"""sessions' `cloud` doctor row: what a timed pull of a cloud session will use.

A stand-in `claude` answers `auth status --json` with the text of the `auth.json` in the
config folder its `CLAUDE_CONFIG_DIR` names, where there is one, else of the `auth.json`
beside it, and keeps the environment it ran with in `env.json`. No test runs a real
`claude`.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest
from conftest import write_config
from moxi_dev.testing import console_script

from moxi import config as core_config
from moxi import paths, terminal, times, units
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
own = os.path.join(os.environ.get("CLAUDE_CONFIG_DIR") or here, "auth.json")
with open(own if os.path.isfile(own) else os.path.join(here, "auth.json"),
          encoding="utf-8") as fh:
    sys.stdout.write(fh.read())
"""

SIGNED_IN = {"loggedIn": True, "authMethod": "claude.ai", "configDirectory": "x"}


RECORD_WORDS = "Run a Moxi command in your own terminal, which records that terminal"
LIST_WORDS = "List the cloud sessions with each one's last answer"
TRY_AGAIN = ("Run moxi sessions cloud pull SESSION to try one again, or moxi sessions cloud "
             "remove SESSION to take it off the list")
NO_TIMER = ("The timer that pulls your cloud sessions is not in place, so nothing pulls "
            "them on a schedule")


def said(row):
    """A row's sentence, its remedy in words and the command it holds."""
    return row.problem, row.fix_words, row.fix_command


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


#: The names that place a terminal's folders, the core's config among them, which the
#: record of a terminal holds as that terminal has them: on Windows the core's config is
#: under `WIN_PD_OVERRIDE_APPDATA` where it is set, whatever the home says.
PLACES = (
    "HOMEDRIVE",
    "HOMEPATH",
    "PATHEXT",
    "USERPROFILE",
    "WIN_PD_OVERRIDE_APPDATA",
    "WIN_PD_OVERRIDE_LOCAL_APPDATA",
    "XDG_CACHE_HOME",
    "XDG_CONFIG_HOME",
    "XDG_DATA_HOME",
    "XDG_STATE_HOME",
)


def record_with(terminal_record, path_dir: Path, config_dir: Path) -> None:
    """The record of a terminal whose `PATH` is `path_dir` and whose Claude Code folder is
    `config_dir`, with this test's home and the folders it places."""
    env = {"PATH": str(path_dir), "HOME": os.environ["HOME"],
           "CLAUDE_CONFIG_DIR": str(config_dir)}
    for name in PLACES:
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
    assert cloudpull.NO_GIT in row.detail
    assert said(row) == (
        "Several things are wrong with the pulls of your cloud sessions",
        "Install git, or run moxi modules in the terminal that runs git; then install "
        "Claude Code, or run moxi modules in the terminal that runs claude", None)
    assert not (bin_dir / "env.json").exists()


def test_warn_naming_the_cores_step_when_there_is_no_terminal_record(enabled, timer,
                                                                     bin_dir, monkeypatch):
    monkeypatch.setenv("PATH", str(bin_dir))
    command = "moxi modules"
    assert terminal.RECORD_COMMAND == command
    monkeypatch.setattr(terminal, "RECORD_COMMAND", "display text")
    row = doctor.cloud_row()
    assert row.state == "warn"
    assert "there is no terminal record" in row.detail
    assert said(row) == (
        "Moxi has no record of your terminal, so a timed pull may not find Claude Code",
        RECORD_WORDS, command)
    assert row.fix == f"{RECORD_WORDS}. Run: {command}"
    assert not (bin_dir / "env.json").exists()


def test_warn_when_the_terminal_record_cant_be_read(enabled, timer, monkeypatch, tmp_path):
    held = terminal.Unreadable(tmp_path / "terminal.json", PermissionError(13, "denied"))
    monkeypatch.setattr(terminal, "read", lambda *a, **k: held)
    row = doctor.cloud_row()
    assert row.state == "warn"
    assert "can't be read" in row.detail
    assert said(row) == (
        "Moxi cannot read its record of your terminal, so a timed pull may not find "
        "Claude Code", RECORD_WORDS, terminal.RECORD_COMMAND)


@pytest.mark.parametrize("answer, line, problem", [
    ({"loggedIn": False}, "isn't signed in; a pull needs a claude.ai sign-in",
     "Claude Code is not signed in, and a pull of a cloud session needs a claude.ai "
     "sign-in"),
    ({"loggedIn": True, "authMethod": "api_key"},
     "is signed in with api_key, not claude.ai; a pull needs a claude.ai sign-in",
     "Claude Code is signed in another way, and a pull of a cloud session needs a "
     "claude.ai sign-in"),
    ("not json", "gave no answer sessions can read",
     "Claude Code gave no answer Moxi can read about its sign-in, so a timed pull may "
     "fail"),
])
def test_warn_when_claude_is_not_signed_in_with_claude_ai(ready, answer, line, problem):
    say_auth(ready.bin_dir, answer)
    row = doctor.cloud_row()
    assert row.state == "warn"
    assert line in row.detail
    assert doctor.SIGN_IN_FIX == (
        "Sign in to Claude Code with your claude.ai account: run claude in your own "
        "terminal and type /login")
    words = doctor.SIGN_IN_FIX if isinstance(answer, dict) else None
    assert said(row) == (problem, words, None)
    assert row.fix == words


# --- the accounts -----------------------------------------------------------------------

@pytest.fixture
def accounts(ready, tmp_path):
    """Two Claude Code accounts in the core's `accounts` setting: `spare`, listed first,
    and the default `usual`, each signed in with claude.ai in its own folder."""
    homes = {"spare": tmp_path / "spare-claude", "usual": tmp_path / "usual-claude"}
    for home in homes.values():
        home.mkdir()
        say_auth(home, SIGNED_IN)
    core_config.set_value("moxi", "accounts", [
        {"id": account_id, "harness": "claude", "name": account_id.title(),
         "home": str(home), "default": account_id == "usual"}
        for account_id, home in homes.items()], by="test")
    return homes


def test_ok_names_the_home_of_each_account_when_every_one_is_signed_in(accounts):
    row = doctor.cloud_row()
    assert row.state == "ok", row.detail
    assert (f"with the config folders {accounts['usual']} (usual, the default), "
            f"{accounts['spare']} (spare), each signed in with claude.ai") in row.detail


def test_the_accounts_are_read_where_the_terminal_places_the_core_config(
        ready, terminal_record, tmp_path, monkeypatch):
    """The terminal names a config folder of its own, which a timed pull's unit doesn't
    carry: the record's names place the core's `accounts` setting."""
    own = tmp_path / "own-config"
    monkeypatch.setenv("WIN_PD_OVERRIDE_APPDATA" if os.name == "nt" else "XDG_CONFIG_HOME",
                       str(own))
    record_with(terminal_record, ready.bin_dir, ready.config)
    homes = {"spare": tmp_path / "spare-claude", "usual": tmp_path / "usual-claude"}
    for home in homes.values():
        home.mkdir()
        say_auth(home, SIGNED_IN)
    core_config.set_value("moxi", "accounts", [
        {"id": account_id, "harness": "claude", "name": account_id.title(),
         "home": str(home), "default": account_id == "usual"}
        for account_id, home in homes.items()], by="test")
    assert paths.core().config_file().is_relative_to(own)
    say_auth(homes["spare"], {"loggedIn": False})
    row = doctor.cloud_row()
    assert row.state == "warn"
    assert row.detail.startswith(f"under the account spare, with the config folder "
                                 f"{homes['spare']}: ")


@pytest.mark.parametrize("out", ["usual", "spare"])
def test_warn_naming_the_account_that_is_not_signed_in(accounts, out):
    say_auth(accounts[out], {"loggedIn": False})
    row = doctor.cloud_row()
    assert row.state == "warn"
    which = "the default account" if out == "usual" else "the account"
    assert row.detail.startswith(f"under {which} {out}, with the config folder "
                                 f"{accounts[out]}: ")
    assert "isn't signed in; a pull needs a claude.ai sign-in" in row.detail
    assert [name for name in accounts if name in row.detail] == [out]
    assert said(row) == (
        "The default Claude Code account is not signed in with claude.ai, so pulls stop "
        "for all accounts" if out == "usual" else
        "A Claude Code account is not signed in with claude.ai, so a pull can't copy its "
        "sessions", doctor.ACCOUNTS_SIGN_IN_FIX, None)
    assert "A signed-out default account stops pulls for all accounts" in row.fix_words


def test_warn_naming_both_accounts_when_neither_is_signed_in(accounts):
    for home in accounts.values():
        say_auth(home, {"loggedIn": True, "authMethod": "api_key"})
    row = doctor.cloud_row()
    assert row.state == "warn"
    usual = f"under the default account usual, with the config folder {accounts['usual']}: "
    spare = f"under the account spare, with the config folder {accounts['spare']}: "
    assert row.detail.startswith(usual)
    assert row.detail.index(spare) > len(usual)
    assert row.detail.count("is signed in with api_key, not claude.ai") == 2
    assert said(row) == ("Several things are wrong with the pulls of your cloud sessions",
                         doctor.ACCOUNTS_SIGN_IN_FIX, None)


# --- the timer --------------------------------------------------------------------------

@pytest.mark.parametrize("state", ["missing", None])
def test_warn_when_the_core_reports_the_cloud_timer_not_written(ready, timer, state):
    timer.state = state
    row = doctor.cloud_row()
    assert row.state == "warn"
    assert "the cloud timer isn't written" in row.detail
    assert said(row) == (NO_TIMER, "Install sessions again, which writes its timer",
                         "moxi install sessions")
    assert row.fix == ("Install sessions again, which writes its timer. Run: "
                       "moxi install sessions")


def test_warn_when_no_supervisor_writes_the_timer(ready, timer):
    timer.state, timer.detail = "nobackend", "no supervisor on this system"
    row = doctor.cloud_row()
    assert row.state == "warn" and "no supervisor on this system" in row.detail
    assert said(row) == (NO_TIMER, None, None)


# --- the list ---------------------------------------------------------------------------

def test_warn_when_the_newest_pull_failed(ready):
    add_pulled(KEY_A, cloud.OK, at=NOW - 3600)
    add_pulled(KEY_B, cloud.FAILED, at=NOW, line="no copy was written")
    row = doctor.cloud_row()
    assert row.state == "warn"
    assert f"the newest pull, of {KEY_B} at {times.near(NOW)}, answered failed" in row.detail
    assert "no copy was written" in row.detail
    assert said(row) == (
        "The newest pull of a cloud session failed, so its copy here may be behind",
        LIST_WORDS, "moxi sessions cloud list")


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
    assert said(row) == (
        "A cloud session keeps failing to pull, so its copy here is behind",
        LIST_WORDS, "moxi sessions cloud list")


@pytest.mark.parametrize(("platform", "pull_dir", "command"), [
    ("linux", "/example/pull folder", "claude purge '/example/pull folder' -y"),
    ("linux", r"/example/pull\dir", r"claude purge '/example/pull\dir' -y"),
    ("win32", r"C:\example\pull folder", r"claude purge 'C:\example\pull folder' -y"),
    ("win32", r"C:\example\pull", r"claude purge C:\example\pull -y"),
])
def test_warn_while_the_leftover_copy_is_still_there(
        ready, tmp_path, monkeypatch, platform, pull_dir, command):
    quote = terminal.pasted_line
    monkeypatch.setattr(terminal, "pasted_line",
                        lambda words: quote(words, windows=platform == "win32"))
    monkeypatch.setattr(cloud, "pull_dir", lambda: pull_dir)
    left = tmp_path / "left.jsonl"
    left.write_text("{}\n", encoding="utf-8")

    def leave(path):
        def apply(doc):
            doc["leftover"] = str(path)
        cloud.change(apply)

    leave(left)
    row = doctor.cloud_row()
    assert row.state == "warn" and f"a pull's copy is still at {left}" in row.detail
    assert said(row) == (
        "A transcript that a pull copied is still in Claude Code's own folder, where it "
        "should not stay",
        "Have Claude Code purge what it keeps for the folder pulls run in, or remove the "
        "file the detail names",
        command)
    assert row.fix == f"{row.fix_words}. Run: {command}"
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
    for line in ("isn't signed in", "the cloud timer isn't written", "answered failed",
                 "failing"):
        assert line in row.detail
    assert said(row) == (
        "Several things are wrong with the pulls of your cloud sessions",
        f"{doctor.SIGN_IN_FIX}; then install sessions again, which writes its timer: "
        "moxi install sessions; then list the cloud sessions with each one's last "
        "answer: moxi sessions cloud list", None)
    assert row.fix == row.fix_words


# --- the stop, git, and sessions set aside ----------------------------------------------

@pytest.mark.parametrize("is_enabled", [True, False])
def test_fail_with_the_words_and_the_command_while_pulls_are_stopped(own_config, timer,
                                                                    is_enabled, monkeypatch):
    write_config(own_config, f"[cloud]\nenabled = {str(is_enabled).lower()}\n")
    kept = cloudstop.keep(cloudstop.begin(KEY_A, now=NOW),
                          cloudstop.Proof(free=False, why="made up", turns=1))
    row = doctor.cloud_row()
    assert row.state == "fail"
    assert row.detail == cloudstop.words(kept)
    assert said(row) == (
        "Moxi stopped copying your cloud sessions, because a copy used a model",
        "Turn copying on again once you have read what happened. This ends the stop "
        "that keeps a copy from using a model again", cloudstop.ENABLE_COMMAND)
    assert row.fix == f"{row.fix_words}. Run: {cloudstop.ENABLE_COMMAND}"
    command = "moxi sessions cloud enable"
    assert cloudstop.ENABLE_COMMAND == command
    monkeypatch.setattr(cloudstop, "ENABLE_COMMAND", "display text")
    cloudstop.keep(kept, cloudstop.Proof(free=False, why="made up"))
    row = doctor.cloud_row()
    assert row.fix_command == command
    assert row.problem == (
        "Moxi stopped copying your cloud sessions, because it could not check that a "
        "copy used no model")


def test_warn_with_no_git_on_the_records_path(ready):
    for path in ready.bin_dir.glob("git*"):
        path.unlink()
    row = doctor.cloud_row()
    assert row.state == "warn" and cloudpull.NO_GIT in row.detail
    assert said(row) == (
        "A timed pull cannot find git where your terminal looks for programs, so each "
        "one fails", "Install git, or run moxi modules in the terminal that runs git",
        None)


def test_warn_when_the_empty_repository_is_refused(ready):
    add_pulled(KEY_A, cloud.NO_CHECKOUT, at=NOW)
    row = doctor.cloud_row()
    assert row.state == "warn"
    assert "empty repository" in row.detail and KEY_A in row.detail
    assert said(row) == (
        "Claude Code refuses to copy a cloud session into the empty folder that Moxi "
        "pulls into", TRY_AGAIN, None)


def test_sessions_set_aside_are_named(ready):
    add_pulled(KEY_A, cloud.NOT_FOUND, at=NOW, times_over=cloud.IN_A_ROW)
    row = doctor.cloud_row()
    assert row.state == "ok" and f"no history of them: {KEY_A}" in row.detail
    add_pulled(KEY_B, cloud.REFUSED, at=NOW, line="made-up words",
               times_over=cloud.REFUSED_IN_A_ROW)
    row = doctor.cloud_row()
    assert row.state == "warn" and f"{KEY_B} (made-up words)" in row.detail
    assert said(row) == (
        "Claude Code kept refusing to copy a cloud session, so Moxi no longer tries it",
        TRY_AGAIN, None)


def test_warn_when_the_newest_pulls_of_several_sessions_found_none(ready):
    """What another account's folder answers for every session."""
    add_pulled(KEY_A, cloud.NOT_FOUND, at=NOW)
    assert doctor.cloud_row().state == "ok"
    add_pulled(KEY_B, cloud.NOT_FOUND, at=NOW + 60)
    row = doctor.cloud_row()
    assert row.state == "warn"
    assert f"{KEY_B}, {KEY_A}, all answered that the cloud has no such session" in row.detail
    assert "may be signed in to another account" in row.detail
    assert said(row) == (
        "The newest pulls found none of their sessions, so Claude Code may be signed in "
        "to another account",
        "Run claude auth status with that config folder to see the account, sign in to "
        "the one that has the sessions, then run moxi sessions cloud add SESSION for "
        "each one set aside", None)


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
