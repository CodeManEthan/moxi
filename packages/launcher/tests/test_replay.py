"""A stored launch made again (`api.ReplayRequest`): the replay's argv against a fresh
launch of the same values, the environment built from the row and the settings only, a
scratch launch's directory kept, the brief left out, a relaunch's handoff header and stamp
(a self relaunch's and a director's), a director's posture with no handoff, a resume's argv
and session id, and a respawn into the slot the relaunch holds."""

from __future__ import annotations

import dataclasses
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import config
from moxi import modules
from moxi.paths import Layout

import launcher_starts as starts
import launcher_fake_slots as fake
import launcher_fake_turns as fake_turns
from launcher_fake_harness import Harness
from moxi_launcher import (accounts, api, catalog, first, names, selfrecycle, slots, store,
                           targets)
from moxi_launcher.api import LaunchRequest, ReplayRequest
from moxi_launcher.compose import Context, claude, codex, common

TESTS = Path(__file__).resolve().parent
SID = "5f0c3a1e-7f43-4c8e-9e0a-1d2b3c4d5e6f"
SID2 = "0b1c2d3e-4f50-4617-8899-aabbccddeeff"
BRIEF = "Read the design and start the build."


@pytest.fixture(autouse=True)
def no_turns(monkeypatch):
    fake_turns.hide(monkeypatch)


@pytest.fixture
def harness(tmp_path, monkeypatch) -> Harness:
    return Harness.on_path(tmp_path, monkeypatch)


@pytest.fixture
def work(tmp_path) -> Path:
    path = tmp_path / "work"
    path.mkdir()
    return path


@pytest.fixture
def no_exec(monkeypatch):
    """The terminal's start stood in for: records what it was handed."""
    seen = []
    starts.stand_in(monkeypatch, lambda command, argv, env, cwd: seen.append(
        {"command": command, "argv": argv, "env": env, "cwd": cwd}))
    here = os.getcwd()
    yield seen
    os.chdir(here)


@pytest.fixture
def rig(tmp_path, monkeypatch):
    slots_dir = tmp_path / "fake-slots"
    slots_dir.mkdir()
    monkeypatch.setenv(slots.SLOTS_ENV, "launcher_fake_slots")
    monkeypatch.setenv(fake.DIR, str(slots_dir))
    monkeypatch.syspath_prepend(str(TESTS))
    fake.reset()
    script = slots_dir / "script.json"

    def plan(**keys):
        now = json.loads(script.read_text()) if script.exists() else {}
        script.write_text(json.dumps({**now, **keys}))

    return SimpleNamespace(dir=slots_dir, plan=plan,
                           calls=lambda name=None: fake.calls(slots_dir, name))


def request(work: Path, *, rid: str = "r1", sid: str | None = SID,
            **typed) -> LaunchRequest:
    return LaunchRequest(typed=typed, cwd=str(work), request_id=rid, session_id=sid,
                         actor="ann")


def row(rid: str = "r1") -> store.LaunchRow:
    conn = store.connect(create=False)
    try:
        found = store.get(conn, rid)
    finally:
        conn.close()
    assert found is not None
    return found


def ended(rid: str = "r1") -> None:
    """The launch's session has ended: its recorded process (this one, as a terminal launch
    records it) reads as not running, so a resume of it may launch."""
    conn = store.connect(create=False)
    try:
        conn.execute("UPDATE launches SET pid_started = 1.0 WHERE request_id = ?", (rid,))
    finally:
        conn.close()


def settings_file(text: str) -> None:
    path = Layout("launcher").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def without_ids(argv, *ids) -> list[str]:
    """`argv` with each id, and the system prompt file named by one, put as `<id>`.

    An id is replaced only where it stands alone, with no letter, digit or underscore on
    either side, so a short id such as `r3` is not found inside a random directory name
    like `mx-znbhhrr3` or `mx-r3_abcde`."""
    patterns = [re.compile(rf"(?<![A-Za-z0-9_]){re.escape(given)}(?![A-Za-z0-9_])")
                for given in ids]
    out = []
    for word in argv:
        for pattern in patterns:
            word = pattern.sub("<id>", word)
        out.append(word)
    return out


# -- the composers ----------------------------------------------------------------------


def ctx(**fields) -> Context:
    base = {"request_id": "r2", "session_id": SID, "actor": "ann", "runs_dir": "/state/runs",
            "moxi": "moxi"}
    return Context(**{**base, **fields})


def test_a_claude_resume_passes_resume_where_the_session_id_goes():
    got = claude.compose({"harness": "claude", "cwd": "/work", "model": "opus"},
                         ctx(resume=True))
    assert got.argv[:5] == ("claude", "--resume", SID, "--append-system-prompt-file",
                            common.prompt_path("/state/runs", "r2"))
    assert "--session-id" not in got.argv
    # The recorded values keep no owned row: a later replay resumes by its own id.
    assert "resume" not in got.values and "session_id" not in got.values


def test_a_claude_resume_with_comms_names_the_same_id_to_the_wrapper():
    got = claude.compose({"harness": "claude", "cwd": "/work", "identity": "planner"},
                         ctx(resume=True, modules=frozenset({"comms"})))
    argv = list(got.argv)
    tail = argv[argv.index("--") + 1:]
    assert argv[argv.index("--session-id") + 1] == SID
    assert tail[:2] == ["--resume", SID] and "--session-id" not in tail


def test_a_codex_resume_under_the_host_passes_the_thread_id():
    got = codex.compose({"harness": "codex", "cwd": "/work"},
                        ctx(session_id="thread-7", resume=True, mode="host",
                            host="/bin/moxi-turns-codex-host",
                            modules=frozenset({"turns"})))
    assert got.argv[-2:] == ("--resume", "thread-7")


def test_every_replay_keeps_a_recorded_stable_prefix_layout(
        work, harness, monkeypatch):
    monkeypatch.setattr(targets, "_spawn", lambda *args, **kwargs: 999999)
    flag = "--exclude-dynamic-system-prompt-sections"
    api.launch(LaunchRequest(
        typed={"target": "headless", "brief": "Start it.", "posture": "go"},
        cwd=str(work),
        request_id="r1", session_id=SID, actor="ann", append_flags=(flag,),
        stable_prefix=True))
    original = row("r1")
    handoff = work / "handoff.md"
    handoff.write_text("state: left\n\nContinue.\n")
    requests = (
        ReplayRequest(original, resume_of="r1", request_id="r2", actor="ann",
                      brief="Resume it."),
        ReplayRequest(original, relaunch_of="r1", request_id="r3", actor="ann",
                      handoff=str(handoff), posture="relaunched"),
        ReplayRequest(original, fork_of=SID, target="headless", request_id="r4",
                      actor="ann", brief="Fork it."),
    )
    for replay in requests:
        composition = api.preview(replay)
        first_turn = composition.prompt or composition.first or ""
        assert flag in composition.argv
        assert "project cwd:" not in composition.prompt_file.text
        assert "session id:" not in composition.prompt_file.text
        assert "start posture:" not in composition.prompt_file.text
        assert "project cwd:" in first_turn
        assert "session id:" in first_turn
        if replay.fork_of:
            assert composition.env["MOXI_TURNS_FORK_OF"] == SID


@pytest.mark.parametrize("fields, words", [
    ({"mode": "interactive"}, "only turns' Codex host resumes"),
    ({"mode": "host", "host": "/bin/h", "modules": frozenset({"turns", "comms"}),
      "comms_codex": True}, "can't resume a thread"),
])
def test_a_codex_resume_the_host_cant_make_is_refused(fields, words):
    values = {"harness": "codex", "cwd": "/work"}
    if "comms" in fields.get("modules", ()):
        values["identity"] = "planner"
    with pytest.raises(catalog.Refused, match=words):
        codex.compose(values, ctx(session_id="thread-7", resume=True, **fields))


def test_the_posture_a_replay_gives_shows_in_the_block_and_not_in_the_values():
    got = claude.compose({"harness": "claude", "cwd": "/work", "posture": "fresh"},
                         ctx(posture="relaunched (handoff: /h/one.md)"))
    assert "start posture: relaunched (handoff: /h/one.md)" in got.prompt_file.text
    assert got.values["posture"] == "fresh"


def test_a_relaunch_header_and_its_stamp():
    got = claude.compose(
        {"harness": "claude", "cwd": "/work", "handoff": "/h/one.md"},
        ctx(handoff_text="where it stands", relaunched=True,
            extra_stamps={common.RELAUNCH_ENV: "run1"}))
    assert got.prompt == "Handoff from launcher, relaunched by ann: /h/one.md\n\n" \
                         "where it stands"
    assert got.env[common.RELAUNCH_ENV] == "run1"
    assert first.on_argv(got.argv)


def test_the_first_turn_text_of_a_relaunch(tmp_path):
    handoff = tmp_path / "h.md"
    handoff.write_text("state\n")
    assert first.text(by="ann", handoff=handoff, relaunched=True) == \
        f"Handoff from launcher, relaunched by ann: {handoff}\n\nstate"
    assert first.text(by="ann", handoff=handoff).startswith(
        "Handoff from launcher, launched by ann: ")


# -- the environment ----------------------------------------------------------------------


def test_every_keep_list_name_is_classed_recorded_or_credential():
    # A name part 1's scrub keeps must be classed before it ships: unclassed, a replay
    # would neither record it nor know it as a credential.
    # The Claude list is the core's (`moxi.modules.CLAUDE_KEEP`), which the launcher
    # imports: every name of it is classed here.
    keep = modules.CLAUDE_KEEP | common.CODEX_KEEP
    unclassed = sorted(name for name in keep if common.env_class(name) is None)
    assert unclassed == []
    assert set(common.ENV_CLASS.values()) == {common.RECORDED, common.CREDENTIAL}


#: Words that make a name a credential by the class rule: its value can grant access or
#: route traffic. A name that ends in a file or a path holds where the secret is, not it.
CREDENTIAL_WORDS = ("TOKEN", "API_KEY", "SECRET", "PASSWORD", "PASSPHRASE", "ACCESS_KEY",
                    "BASE_URL", "PROXY", "ENDPOINT")


@pytest.mark.parametrize("name", sorted(common.ENV_CLASS))
def test_a_name_whose_value_can_grant_access_is_a_credential(name):
    looks = (any(word in name for word in CREDENTIAL_WORDS)
             and not name.endswith(("_FILE", "_TTL_MS", "_REFRESH_LOCK", "_CACHE",
                                       "_RESOLVES_HOSTS")))
    if looks:
        assert common.env_class(name) == common.CREDENTIAL, name


@pytest.mark.parametrize("name", ["CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_CODE_OAUTH_REFRESH_TOKEN",
                                  "CLAUDE_CODE_CLIENT_KEY_PASSPHRASE", "CODEX_API_KEY",
                                  "CODEX_ACCESS_TOKEN", "OPENAI_API_KEY", "ANTHROPIC_API_KEY",
                                  "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL",
                                  "AWS_SECRET_ACCESS_KEY", "AWS_BEARER_TOKEN_BEDROCK",
                                  "META_API_KEY"])
def test_the_credentials(name):
    assert common.env_class(name) == common.CREDENTIAL


@pytest.mark.parametrize("name", ["CLAUDE_CONFIG_DIR", "CLAUDE_CODE_USE_BEDROCK",
                                  "CODEX_HOME", "GROK_HOME", "OPENCODE_CONFIG_DIR",
                                  "AWS_REGION", "AWS_PROFILE",
                                  "ANTHROPIC_VERTEX_PROJECT_ID", "CLOUD_ML_REGION",
                                  "VERTEX_REGION_CLAUDE_SONNET", "OPENAI_IDENTITY_TOKEN_FILE"])
def test_recorded_names(name):
    assert common.env_class(name) == common.RECORDED


@pytest.mark.parametrize("name", ["MOXI_HOME", "MOXI_DEVICE", "MOXI_LAUNCHER_HOME",
                                  "MOXI_COMMS_STATE_HOME", "MOXI_SLOTS_RUNTIME_DIR",
                                  "MOXI_TURNS_DEVICE", "MOXI_CACHE_CONFIG_HOME"])
def test_the_cores_locators(name):
    assert common.locator(name)


@pytest.mark.parametrize("name", ["MOXI_HOMEX", "MOXI_LAUNCHER_REQUEST", "MOXI_COMMS_NAME",
                                  "FOO_HOME", "MOXI_TURNS_ENDPOINT"])
def test_names_that_are_not_locators(name):
    assert not common.locator(name)


def test_the_recorded_base_holds_each_recorded_name_set_and_no_credential():
    child = {"HOME": "/h", "PATH": "/bin", "LC_ALL": "C", "XDG_STATE_HOME": "/s",
             "MOXI_HOME": "/m", "MOXI_COMMS_STATE_HOME": "/cs", "CLAUDE_CONFIG_DIR": "/c",
             "CLAUDE_CODE_USE_BEDROCK": "1", "AWS_REGION": "eu-west-1", "CODEX_HOME": "/x",
             "CLAUDE_CODE_OAUTH_TOKEN": "tok", "AWS_SECRET_ACCESS_KEY": "sec",
             "OPENAI_API_KEY": "key", "ARMED": "1", "TERM": "xterm", "TMPDIR": "/t"}
    base = common.base_env(child, is_windows=False)
    assert base == {"HOME": "/h", "PATH": "/bin", "LC_ALL": "C", "XDG_STATE_HOME": "/s",
                    "MOXI_HOME": "/m", "MOXI_COMMS_STATE_HOME": "/cs",
                    "CLAUDE_CONFIG_DIR": "/c", "CLAUDE_CODE_USE_BEDROCK": "1",
                    "AWS_REGION": "eu-west-1", "CODEX_HOME": "/x", "TMPDIR": "/t",
                    # A credential set at launch is marked, never its value.
                    "CLAUDE_CODE_OAUTH_TOKEN": None, "AWS_SECRET_ACCESS_KEY": None,
                    "OPENAI_API_KEY": None}
    assert not {"tok", "sec", "key"} & set(base.values())


WINDOWS_CHILD = {
    "SystemRoot": "C:\\Windows", "windir": "C:\\Windows", "ComSpec": "C:\\Windows\\cmd.exe",
    "PATHEXT": ".COM;.EXE;.BAT", "USERPROFILE": "C:\\Users\\ann",
    "APPDATA": "C:\\Users\\ann\\AppData\\Roaming",
    "LOCALAPPDATA": "C:\\Users\\ann\\AppData\\Local", "TEMP": "C:\\Temp", "TMP": "C:\\Temp",
    "WIN_PD_OVERRIDE_APPDATA": "C:\\Users\\ann\\AppData\\Roaming",
    "WIN_PD_OVERRIDE_LOCAL_APPDATA": "C:\\Users\\ann\\AppData\\Local",
    "HOMEDRIVE": "C:", "HOMEPATH": "\\Users\\ann", "ProgramData": "C:\\ProgramData",
    "Path": "C:\\Windows\\system32", "SYSTEMDRIVE": "C:",
    "PROGRAMFILES": "C:\\Program Files", "ProgramFiles(x86)": "C:\\Program Files (x86)",
    "CommonProgramFiles": "C:\\Program Files\\Common Files", "USERNAME": "ann",
    "ALLUSERSPROFILE": "C:\\ProgramData", "PUBLIC": "C:\\Users\\Public",
    "NUMBER_OF_PROCESSORS": "8", "PROCESSOR_ARCHITECTURE": "AMD64", "OS": "Windows_NT",
    "COMPUTERNAME": "BOX", "API_KEY": "k", "CLAUDE_CODE_OAUTH_TOKEN": "secret",
    "MOXI_LAUNCHER_REQUEST": "r", "SESSIONNAME": "Console",
}


def test_on_windows_the_base_keeps_the_system_names_a_process_needs_to_start():
    base = common.base_env(WINDOWS_CHILD, is_windows=True)
    assert {k for k, v in base.items() if v is not None} == set(WINDOWS_CHILD) - {
        "API_KEY", "CLAUDE_CODE_OAUTH_TOKEN", "MOXI_LAUNCHER_REQUEST", "SESSIONNAME"}
    assert base["CLAUDE_CODE_OAUTH_TOKEN"] is None and "API_KEY" not in base
    # Recorded as the child's own spelling, which Windows reads without case.
    assert base["SystemRoot"] == "C:\\Windows" and base["Path"] == "C:\\Windows\\system32"


def test_a_row_with_no_base_takes_the_short_list_and_tmpdir_from_the_job():
    job = {"HOME": "/h", "PATH": "/bin", "TMPDIR": "/t", "LC_ALL": "C",
           "CLAUDE_CONFIG_DIR": "/c", "SYSTEMROOT": "C:\\Windows", "ARMED": "1"}
    assert common.short_env(job, is_windows=False) == {
        "HOME": "/h", "PATH": "/bin", "TMPDIR": "/t", "LC_ALL": "C"}


def test_on_windows_a_row_with_no_base_takes_the_start_names_from_the_job():
    short = common.short_env(WINDOWS_CHILD, is_windows=True)
    assert short["SystemRoot"] == "C:\\Windows" and short["ComSpec"].endswith("cmd.exe")
    assert short["Path"] == "C:\\Windows\\system32" and short["TEMP"] == "C:\\Temp"
    assert not {"API_KEY", "CLAUDE_CODE_OAUTH_TOKEN", "MOXI_LAUNCHER_REQUEST",
                "SESSIONNAME"} & set(short)


def test_elsewhere_the_base_leaves_the_windows_names_out():
    base = common.base_env({**WINDOWS_CHILD, "HOME": "/h", "PATH": "/bin"}, is_windows=False)
    assert base == {"HOME": "/h", "PATH": "/bin", "CLAUDE_CODE_OAUTH_TOKEN": None}


def test_a_replay_env_is_the_base_then_the_pass_list_and_nothing_else():
    caller = {"PATH": "/now/bin", "HOME": "/home/now", "MOXI_HOME": "/m", "TOKEN": "t",
              "ARMED": "1", "CLAUDE_CONFIG_DIR": "/c", "CLAUDECODE": "1", "TERM": "xterm"}
    base = {"PATH": "/then/bin", "HOME": "/home/then", "CLAUDE_CODE_OAUTH_TOKEN": None}
    got = common.replay_env(base, caller, ["TOKEN", "GONE"])
    assert got == {"PATH": "/then/bin", "HOME": "/home/then", "TOKEN": "t"}


BUS = "DBUS_SESSION_BUS_ADDRESS"


def test_a_launch_records_the_session_bus_when_its_caller_has_one():
    assert common.base_env({"HOME": "/h", BUS: "unix:path=/run/user/7/bus"},
                           is_windows=False) == {"HOME": "/h", BUS: "unix:path=/run/user/7/bus"}
    assert common.base_env({"HOME": "/h"}, is_windows=False) == {"HOME": "/h"}
    assert common.short_env({BUS: "unix:path=/b"}, is_windows=False) == {BUS: "unix:path=/b"}


def test_a_replay_takes_the_session_bus_from_its_caller_and_else_from_the_record():
    base = {"HOME": "/h", BUS: "unix:path=/run/user/7/then"}
    now = {"HOME": "/elsewhere", BUS: "unix:path=/run/user/7/now"}
    assert common.replay_env(base, now) == {"HOME": "/h", BUS: "unix:path=/run/user/7/now"}
    assert common.replay_env(base, {"HOME": "/elsewhere"}) == base
    assert common.replay_env(base, {BUS: ""}) == base
    assert common.replay_env({"HOME": "/h"}, {"HOME": "/elsewhere"}) == {"HOME": "/h"}


def test_a_replay_restores_the_session_bus_the_launch_recorded(work, harness, no_exec,
                                                               monkeypatch):
    monkeypatch.setenv(BUS, "unix:path=/run/user/7/bus")
    api.launch(request(work))
    assert row("r1").base_env[BUS] == "unix:path=/run/user/7/bus"
    # Replayed from a process with no bus: the recorded one comes back.
    monkeypatch.delenv(BUS)
    api.launch(ReplayRequest(row("r1"), relaunch_of="r1", request_id="r2", actor="ann"))
    assert no_exec[-1]["env"][BUS] == "unix:path=/run/user/7/bus"
    assert row("r2").base_env[BUS] == "unix:path=/run/user/7/bus"


def test_a_launch_with_no_session_bus_adds_none_to_its_replay(work, harness, no_exec,
                                                              monkeypatch):
    monkeypatch.delenv(BUS, raising=False)
    api.launch(request(work))
    assert BUS not in row("r1").base_env
    api.launch(ReplayRequest(row("r1"), relaunch_of="r1", request_id="r2", actor="ann"))
    assert BUS not in no_exec[-1]["env"]


def test_no_credentials_when_the_base_shows_a_sign_in_and_nothing_is_passed():
    assert common.no_credentials({"CLAUDE_CODE_OAUTH_TOKEN": None}, [])
    assert common.no_credentials({"CLAUDE_CODE_USE_VERTEX": "1"}, [])
    assert not common.no_credentials({"CLAUDE_CODE_USE_VERTEX": "0"}, [])
    assert not common.no_credentials({"CLAUDE_CODE_OAUTH_TOKEN": None}, ["TOKEN"])
    assert not common.no_credentials({"HOME": "/h", "CLAUDE_CONFIG_DIR": "/c"}, [])


# -- a replay through the launch ------------------------------------------------------------


def test_a_replay_composes_the_argv_a_fresh_launch_of_its_values_does(work, harness,
                                                                     no_exec):
    typed = {"model": "opus", "effort": "high", "add_dir": [str(work)],
             "native_name": "lead"}
    api.launch(request(work, **typed))
    replayed = api.launch(ReplayRequest(row("r1"), relaunch_of="r1", request_id="r2",
                                        actor="ann"))
    fresh = api.launch(request(work, rid="r3", sid=SID2, **typed))
    assert replayed.session_id not in (None, SID)
    assert without_ids(replayed.argv, "r2", replayed.session_id) == \
        without_ids(fresh.argv, "r3", SID2)
    new = row("r2")
    assert (new.relaunch_of, new.resume_of, new.session_id) == ("r1", None,
                                                               replayed.session_id)
    # A replay keeps the rows' values, and not the record of what the request gave.
    first = row("r1").values
    assert first["sources"]["model"] == "typed" and first["filled"] == []
    assert new.values == {k: v for k, v in first.items() if k not in ("sources", "filled")}


def test_a_replay_env_holds_no_variable_of_the_replaying_shell(work, harness, no_exec,
                                                              monkeypatch):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", "/config/then")
    then_dir = str(Path(os.path.abspath("/config/then")))
    api.launch(request(work))
    stored_path = row("r1").base_env["PATH"]
    located = {k: v for k, v in os.environ.items() if common.locator(k)}
    # The arming shell: a variable no scrub names, a session stamp, a changed PATH, and
    # the user's own names as they are now.
    monkeypatch.setenv("ARMED_IN_SHELL", "1")
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.setenv("MOXI_LAUNCHER_REQUEST", "old")
    monkeypatch.setenv("API_TOKEN", "s3cr3t-value")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", "/config/now")
    monkeypatch.setenv("CODEX_HOME", "/codex/now")
    monkeypatch.setenv("PATH", "/elsewhere/bin" + os.pathsep + stored_path)
    settings_file('[relaunch]\npass_env = ["API_TOKEN"]\n')
    got = api.launch(ReplayRequest(row("r1"), relaunch_of="r1", request_id="r2",
                                   actor="ann"))
    env = no_exec[-1]["env"]
    assert "ARMED_IN_SHELL" not in env and "CLAUDECODE" not in env
    assert env.get("CODEX_HOME") != "/codex/now"
    assert env["MOXI_LAUNCHER_REQUEST"] == "r2"
    assert env["API_TOKEN"] == "s3cr3t-value"
    # The launch's own configuration, not the replaying process's.
    assert env["CLAUDE_CONFIG_DIR"] == then_dir
    # The test fence's own home for the modules, as the launch recorded it.
    assert located and all(env[k] == v for k, v in located.items())
    assert env["PATH"] == stored_path
    assert got.base == "row"
    # The new row records the base it used and no secret.
    new = row("r2")
    assert new.base_env["PATH"] == stored_path
    assert "s3cr3t-value" not in new.base_env_json and "API_TOKEN" not in new.env_json


def test_a_replay_keeps_the_rows_profile_and_usage_roots(work, harness, no_exec,
                                                         monkeypatch, tmp_path):
    second_profile = str(tmp_path / "profiles" / "second")
    second_usage = str(tmp_path / "usage" / "second")
    replaying_profile = str(tmp_path / "profiles" / "replaying")
    replaying_usage = str(tmp_path / "usage" / "replaying")
    api.launch(request(work, profile_dir=second_profile,
                       usage_state_home=second_usage))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", replaying_profile)
    monkeypatch.setenv("MOXI_USAGE_STATE_HOME", replaying_usage)
    api.launch(ReplayRequest(row("r1"), relaunch_of="r1", request_id="r2", actor="ann"))
    env = no_exec[-1]["env"]
    assert env["CLAUDE_CONFIG_DIR"] == second_profile
    assert env["MOXI_USAGE_STATE_HOME"] == second_usage
    assert row("r2").values["profile_dir"] == second_profile
    assert row("r2").values["usage_state_home"] == second_usage


def test_a_replay_keeps_its_recorded_account_after_the_default_and_shell_move(
        work, harness, no_exec, monkeypatch, tmp_path):
    main = tmp_path / "accounts" / "main"
    backup = tmp_path / "accounts" / "backup"
    rows = [
        {"id": "main", "harness": "claude", "name": "Main", "home": str(main)},
        {"id": "backup", "harness": "claude", "name": "Backup",
         "home": str(backup), "default": True},
    ]
    config.set_value("moxi", "accounts", rows, by="test")
    api.launch(request(work))
    first_row = row("r1")
    assert first_row.values[accounts.ACCOUNT] == "backup"
    rows[0]["default"] = True
    rows[1].pop("default")
    config.set_value("moxi", "accounts", rows, by="test")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "replaying"))
    api.launch(ReplayRequest(first_row, relaunch_of="r1", request_id="r2", actor="ann"))
    assert no_exec[-1]["env"]["CLAUDE_CONFIG_DIR"] == str(backup)
    replayed = row("r2")
    assert replayed.values[accounts.ACCOUNT] == "backup"
    assert replayed.values[accounts.ACCOUNT_ENV] == {
        "CLAUDE_CONFIG_DIR": str(backup)}


def test_a_relaunch_pass_env_harness_home_does_not_beat_the_recorded_account(
        work, harness, no_exec, monkeypatch, tmp_path):
    main = tmp_path / "accounts" / "main"
    backup = tmp_path / "accounts" / "backup"
    rows = [
        {"id": "main", "harness": "claude", "name": "Main", "home": str(main)},
        {"id": "backup", "harness": "claude", "name": "Backup",
         "home": str(backup), "default": True},
    ]
    config.set_value("moxi", "accounts", rows, by="test")
    api.launch(request(work))
    first_row = row("r1")
    assert first_row.values[accounts.ACCOUNT] == "backup"
    settings_file('[relaunch]\npass_env = ["CLAUDE_CONFIG_DIR"]\n')
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "replaying"))
    api.launch(ReplayRequest(first_row, relaunch_of="r1", request_id="r2", actor="ann"))
    assert no_exec[-1]["env"]["CLAUDE_CONFIG_DIR"] == str(backup)
    replayed = row("r2")
    assert replayed.values[accounts.ACCOUNT] == "backup"
    assert replayed.values[accounts.ACCOUNT_ENV] == {
        "CLAUDE_CONFIG_DIR": str(backup)}


def test_a_replay_refuses_usage_state_home_without_usage_interface_7(
        work, harness, no_exec, monkeypatch, tmp_path):
    from types import SimpleNamespace

    from moxi import modules

    backup_usage = str(tmp_path / "usage" / "backup")
    main_usage = str(tmp_path / "usage" / "main")
    api.launch(request(work, usage_state_home=backup_usage))
    real = modules.load
    monkeypatch.setattr(modules, "load", lambda name, **kw: (
        SimpleNamespace(ok=False, api=None) if name == "usage" and kw.get("interface") == 7
        else real(name, **kw)))
    monkeypatch.setenv("MOXI_USAGE_STATE_HOME", main_usage)
    with pytest.raises(common.NotYet) as caught:
        api.launch(ReplayRequest(row("r1"), relaunch_of="r1", request_id="r2", actor="ann"))
    assert caught.value.row == "usage_state_home"
    assert len(no_exec) == 1
    conn = store.connect(create=False)
    try:
        assert store.get(conn, "r2") is None
    finally:
        conn.close()


def test_a_replay_writes_its_row_where_the_callers_env_puts_the_store(
        work, harness, no_exec, tmp_path):
    api.launch(request(work))
    caller = {**os.environ, "MOXI_LAUNCHER_STATE_HOME": str(tmp_path / "other-state")}
    api.launch(ReplayRequest(row("r1"), relaunch_of="r1", request_id="r2", actor="ann"),
               env=caller)
    # The child's environment is built from the row's recorded base, which names the
    # first store; the new row still goes where the caller's environment says.
    conn = store.connect(env=caller, create=False)
    try:
        assert store.get(conn, "r2") is not None
    finally:
        conn.close()
    conn = store.connect(create=False)
    try:
        assert store.get(conn, "r2") is None
    finally:
        conn.close()


def test_a_replayed_terminal_launch_carries_the_start_mark(work, harness, no_exec,
                                                           monkeypatch):
    from moxi import terminal

    mark = terminal.STARTED_BY_ENV
    api.launch(request(work))
    assert mark not in row("r1").base_env
    # The replaying shell's own mark is not carried over; the target adds its own.
    monkeypatch.setenv(mark, "the replaying shell")
    api.launch(ReplayRequest(row("r1"), relaunch_of="r1", request_id="r2", actor="ann"))
    assert no_exec[-1]["env"][mark] == terminal.marked({})[mark] != "the replaying shell"


def test_a_token_seat_records_that_it_had_a_token_and_never_the_token(work, harness,
                                                                     no_exec, monkeypatch):
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "tok-then")
    api.launch(request(work))
    assert no_exec[-1]["env"]["CLAUDE_CODE_OAUTH_TOKEN"] == "tok-then"
    first_row = row("r1")
    assert first_row.base_env["CLAUDE_CODE_OAUTH_TOKEN"] is None
    assert "tok-then" not in first_row.base_env_json


def test_a_director_relaunch_takes_only_the_directors_listed_names(work, harness,
                                                                   no_exec, monkeypatch):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", "/config/seat")
    seat_dir = str(Path(os.path.abspath("/config/seat")))
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "seat-token")
    api.launch(request(work))
    # The director's own shell.
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", "/config/director")
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "director-token")
    monkeypatch.setenv("SELF_ONLY", "s")
    monkeypatch.setenv("FOR_TARGET", "d")
    settings_file('[relaunch]\npass_env = ["SELF_ONLY"]\n'
                  'director_pass_env = ["FOR_TARGET"]\n')
    got = api.launch(ReplayRequest(row("r1"), relaunch_of="r1", request_id="r2",
                                   actor="boss", director=True))
    env = no_exec[-1]["env"]
    assert env["CLAUDE_CONFIG_DIR"] == seat_dir
    assert env["FOR_TARGET"] == "d"
    assert "SELF_ONLY" not in env and "CLAUDE_CODE_OAUTH_TOKEN" not in env
    # A name was passed on purpose: the replay doesn't second-guess it.
    assert got.base == "row"


def test_a_director_relaunch_with_a_handoff_is_relaunched_stamped_and_gives_it(
        work, harness, no_exec, tmp_path):
    from moxi_launcher import job, presets

    file = presets.path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text("[seat.lead]\n")
    api.launch(LaunchRequest(seat="lead", cwd=str(work), request_id="r1", session_id=SID,
                             actor="ann"))
    handoff = tmp_path / "lead-handoff.md"
    handoff.write_text("where it stands\n")
    request = dataclasses.replace(
        job.replay_request(row("r1"), "run9", mode="director", handoff=str(handoff),
                           by="boss", slot=None, hold=None, respawn=False, director=True),
        request_id="r2")
    api.launch(request)
    new = row("r2")
    assert new.relaunch_of == "r1" and new.actor == "boss"
    assert new.posture == f"relaunched (handoff: {handoff})"
    assert new.handoff_path == str(handoff)
    assert new.env[common.RELAUNCH_ENV] == "run9"
    assert no_exec[-1]["env"][common.RELAUNCH_ENV] == "run9"
    conn = store.connect(create=False)
    try:
        assert store.picked(conn, "lead") == [str(handoff)]
    finally:
        conn.close()


def test_a_token_seats_director_relaunch_with_none_passed_says_no_credentials(
        work, harness, no_exec, monkeypatch):
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "seat-token")
    api.launch(request(work))
    got = api.launch(ReplayRequest(row("r1"), relaunch_of="r1", request_id="r2",
                                   actor="boss", director=True))
    assert got.base == "no-credentials"
    assert "CLAUDE_CODE_OAUTH_TOKEN" not in no_exec[-1]["env"]
    assert api.NO_CREDENTIALS in got.warnings
    # Listed for the director, it comes back and nothing is said.
    settings_file('[relaunch]\ndirector_pass_env = ["CLAUDE_CODE_OAUTH_TOKEN"]\n')
    got = api.launch(ReplayRequest(row("r1"), relaunch_of="r1", request_id="r3",
                                   actor="boss", director=True))
    assert got.base == "row"
    assert no_exec[-1]["env"]["CLAUDE_CODE_OAUTH_TOKEN"] == "seat-token"


def test_a_row_with_no_base_takes_only_the_short_list_from_the_replaying_process(
        work, harness, no_exec, monkeypatch, tmp_path):
    api.launch(request(work))
    old = row("r1")
    legacy_values = {key: value for key, value in old.values.items()
                     if key not in (accounts.ACCOUNT, accounts.ACCOUNT_ENV,
                                    accounts.ACCOUNT_SOURCE,
                                    accounts.INHERITED_PROFILE_DIR)}
    old = dataclasses.replace(old, base_env_json=None,
                              values_json=json.dumps(legacy_values))
    monkeypatch.setenv("ARMED_IN_SHELL", "1")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "config" / "job"))
    got = api.launch(ReplayRequest(old, relaunch_of="r1", request_id="r2", actor="ann"))
    env = no_exec[-1]["env"]
    assert got.base == "job" and "ARMED_IN_SHELL" not in env
    assert env["PATH"] == os.environ["PATH"] and env["HOME"] == os.environ["HOME"]
    assert "CLAUDE_CONFIG_DIR" not in env
    assert not [k for k in env if common.locator(k)]


TERMINAL = {"TERM": "xterm-256color", "COLORTERM": "truecolor", "TERM_PROGRAM": "kitty",
            "TERM_PROGRAM_VERSION": "0.40"}


def test_a_resume_into_this_terminal_carries_the_callers_terminal_names(
        work, harness, no_exec, monkeypatch):
    for name in TERMINAL:
        monkeypatch.delenv(name, raising=False)
    api.launch(request(work))
    assert not set(TERMINAL) & set(row("r1").base_env)
    ended()
    for name, value in TERMINAL.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("ARMED_IN_SHELL", "1")
    monkeypatch.setenv("TERMINFO", "/caller/terminfo")
    api.launch(ReplayRequest(row("r1"), resume_of="r1", request_id="r2", actor="ann"))
    env = no_exec[-1]["env"]
    assert {name: env.get(name) for name in TERMINAL} == TERMINAL
    assert "ARMED_IN_SHELL" not in env and "TERMINFO" not in env


def test_a_resume_from_a_caller_with_no_terminal_names_carries_none(
        work, harness, no_exec, monkeypatch):
    for name in TERMINAL:
        monkeypatch.delenv(name, raising=False)
    api.launch(request(work))
    ended()
    api.launch(ReplayRequest(row("r1"), resume_of="r1", request_id="r2", actor="ann"))
    assert not set(TERMINAL) & set(no_exec[-1]["env"])


def test_a_relaunch_carries_no_terminal_names(work, harness, no_exec, monkeypatch):
    for name in TERMINAL:
        monkeypatch.delenv(name, raising=False)
    api.launch(request(work))
    for name, value in TERMINAL.items():
        monkeypatch.setenv(name, value)
    api.launch(ReplayRequest(row("r1"), relaunch_of="r1", request_id="r2", actor="ann"))
    assert not set(TERMINAL) & set(no_exec[-1]["env"])


def test_an_option_the_install_no_longer_offers_is_not_replayed(work, harness, no_exec):
    # Launched keeping warm and recycling on expiry; turns (which both need) is gone now.
    api.launch(request(work))
    old = row("r1")
    stored = {**old.values, "keep_warm": "on", "recycle_on_expiry": "clear"}
    got = api.launch(ReplayRequest(dataclasses.replace(old, values_json=json.dumps(stored)),
                                   relaunch_of="r1", request_id="r2", actor="ann"))
    new = row("r2").values
    assert (new["keep_warm"], new["recycle_on_expiry"]) == ("off", "off")
    assert "keep_warm on is not applied: keep_warm needs turns" in got.warnings
    assert "recycle_on_expiry clear is not applied: recycle_on_expiry needs turns" in \
        got.warnings
    env = no_exec[-1]["env"]
    assert common.KEEP_WARM_ENV not in env and common.RECYCLE_ON_EXPIRY_ENV not in env


#: The ACP host's path: a file that exists on every system, never started here.
ACP_HOST = sys.executable
BOTH_CACHE_ROWS = {"keep_warm": "on", "recycle_on_expiry": "clear"}


@pytest.fixture
def acp_rig(tmp_path, monkeypatch):
    """turns given back through its seam, cache timing Codex too, a stand-in ACP profile,
    command and host, and the host's start stood in for: records the launch it was
    handed, and the session is ready at once."""
    from moxi_launcher import presets

    turns_dir = tmp_path / "fake-turns"
    turns_dir.mkdir()
    monkeypatch.setenv(fake_turns.SEAM, "launcher_fake_turns")
    monkeypatch.setenv(fake_turns.DIR, str(turns_dir))
    monkeypatch.syspath_prepend(str(TESTS))
    monkeypatch.setattr(catalog, "cache_timed", lambda: ("claude", "opencode", "codex"))
    monkeypatch.setattr(presets, "acp_profile", lambda harness: SimpleNamespace(name=harness))
    monkeypatch.setattr(presets, "acp_command", lambda *_a: ("agent",))
    monkeypatch.setattr(presets, "acp_host", lambda: ACP_HOST)
    handed = []

    def under_waiter(launch, _argv, _output):
        handed.append(launch)
        store.set_state(launch.conn, launch.request_id, "started", pid=4242)
        return 4242

    def ready(conn, row_, *, turns, pid, timeout):
        return SimpleNamespace(session_id=SID)

    monkeypatch.setattr(targets, "_under_waiter", under_waiter)
    monkeypatch.setattr(targets, "_end_process", lambda _pid: None)
    monkeypatch.setattr(targets, "_settings", lambda: None)
    monkeypatch.setattr(first, "turns_api", lambda **_kw: object())
    monkeypatch.setattr(first, "wait_ready", ready)
    return handed


def stored_row(work: Path, harness: str, target: str, values: dict) -> store.LaunchRow:
    conn = store.connect()
    try:
        return store.insert(conn, request_id="r1", by="ann", harness=harness, target=target,
                            cwd=str(work), values={"harness": harness, "target": target,
                                                   "cwd": str(work), **values},
                            argv=[ACP_HOST, "--harness", harness], env={},
                            posture="", session_id=SID).row
    finally:
        conn.close()


def acp_reason(harness: str, row_: str) -> str:
    return (f"{harness}'s ACP launch can't take {row_}: turns' ACP host doesn't tell cache "
            "where the session is kept, so nothing would keep it warm or recycle it")


@pytest.mark.parametrize("harness", ["codex", "opencode"])
@pytest.mark.parametrize("kind", ["resume_of", "relaunch_of"])
def test_an_acp_rows_cache_settings_are_left_out_of_its_replay(work, acp_rig, harness,
                                                                kind):
    old = stored_row(work, harness, "acp", {"mode": "acp", **BOTH_CACHE_ROWS})
    got = api.launch(ReplayRequest(old, request_id="r2", session_id=SID, actor="ann",
                                   **{kind: "r1"}))
    assert got.state == "started"
    new = row("r2").values
    assert (new["keep_warm"], new["recycle_on_expiry"]) == ("off", "off")
    assert [w for w in got.warnings if " is not applied: " in w] == [
        f"keep_warm on is not applied: {acp_reason(harness, 'keep_warm')}",
        f"recycle_on_expiry clear is not applied: "
        f"{acp_reason(harness, 'recycle_on_expiry')}"]
    env = acp_rig[-1].env
    assert common.KEEP_WARM_ENV not in env and common.RECYCLE_ON_EXPIRY_ENV not in env


def test_an_acp_codex_row_replayed_where_cache_does_not_time_codex_says_so(
        work, acp_rig, monkeypatch):
    monkeypatch.setattr(catalog, "cache_timed", lambda: ("claude", "opencode"))
    old = stored_row(work, "codex", "acp", {"mode": "acp", "keep_warm": "on"})
    got = api.launch(ReplayRequest(old, request_id="r2", session_id=SID, actor="ann",
                                   resume_of="r1"))
    assert got.state == "started" and row("r2").values["keep_warm"] == "off"
    [said] = [w for w in got.warnings if w.startswith("keep_warm on is not applied: ")]
    assert "needs cache to time codex sessions" in said


@pytest.mark.parametrize("harness", ["codex", "opencode"])
@pytest.mark.parametrize("kind", ["resume_of", "relaunch_of"])
def test_a_headless_host_rows_cache_settings_are_kept_on_its_replay(
        work, acp_rig, monkeypatch, harness, kind):
    from moxi_launcher import presets

    monkeypatch.setattr(presets, "_host_installed", lambda: True)
    monkeypatch.setattr(presets, "_opencode_host_installed", lambda: True)
    monkeypatch.setattr(presets, "unix_sockets", lambda: True)
    old = stored_row(work, harness, "headless", {"mode": "host", **BOTH_CACHE_ROWS})
    replayed = api._replayed(ReplayRequest(old, request_id="r2", session_id=SID,
                                           actor="ann", **{kind: "r1"}))
    assert replayed.mode == "host"
    assert (replayed.values["keep_warm"], replayed.values["recycle_on_expiry"]) == (
        "on", "clear")
    assert not any(" is not applied: " in w for w in replayed.warnings)


@pytest.mark.parametrize("replay", [{"resume_of": "r1"}, {"relaunch_of": "r1"},
                                    {"fork_of": SID, "brief": "Fork it."}],
                         ids=["resume", "relaunch", "fork"])
def test_a_headless_codex_host_row_replays_under_the_host_without_unix_sockets(
        work, acp_rig, monkeypatch, replay):
    """Beside a turns that gives no reason, as on Windows, where Python has none."""
    from moxi_launcher import presets

    monkeypatch.setattr(presets, "_host_installed", lambda: True)
    monkeypatch.setattr(presets, "unix_sockets", lambda: False)
    old = stored_row(work, "codex", "headless", {"mode": "host"})
    replayed = api._replayed(ReplayRequest(old, request_id="r2", session_id=SID,
                                           actor="ann", **replay))
    assert replayed.mode == "host"
    assert not any("codex exec" in w for w in replayed.warnings)


def test_a_fresh_launch_reports_no_base(work, harness, no_exec):
    assert api.launch(request(work)).base is None


def test_a_scratch_replay_keeps_the_rows_dir(harness, tmp_path, no_exec, monkeypatch):
    api.launch(LaunchRequest(typed={"scratch": True}, cwd=str(tmp_path), request_id="r1",
                             session_id=SID, actor="ann"))
    where = row("r1").cwd
    assert where == str(common.scratch_dir(row("r1").values["name"]))
    ended()
    # Under another name the folder would be another; the replay keeps the row's.
    monkeypatch.setattr(names, "now", lambda: datetime(2026, 11, 9, 8, 0))
    got = api.launch(ReplayRequest(row("r1"), resume_of="r1", request_id="r2",
                                   actor="ann"))
    assert row("r2").cwd == where and no_exec[-1]["cwd"] == where
    assert row("r2").values["name"] == row("r1").values["name"]
    assert got.state == "started"


def test_a_replay_never_sends_the_brief(work, harness, no_exec):
    api.launch(request(work, brief=BRIEF))
    assert row("r1").brief == BRIEF
    got = api.launch(ReplayRequest(row("r1"), relaunch_of="r1", request_id="r2",
                                   actor="boss", posture="with:boss"))
    new = row("r2")
    assert new.brief is None and new.handoff_path is None
    assert not first.on_argv(got.argv)
    assert BRIEF not in " ".join(got.argv)
    # The director's posture is the row's column; the values keep the original's.
    assert new.posture == "with:boss"
    assert new.values.get("posture") == row("r1").values.get("posture")


def test_a_self_relaunch_carries_its_handoff_alone(work, harness, no_exec, tmp_path):
    handoff = tmp_path / "handoff.md"
    handoff.write_text("where the work stands\n")
    api.launch(request(work, brief=BRIEF))
    got = api.launch(ReplayRequest(
        row("r1"), relaunch_of="r1", request_id="r2", actor="planner",
        posture=common.RELAUNCHED.format(path=handoff), handoff=str(handoff),
        run="run1"))
    opening = got.argv[1]
    assert opening == (f"Handoff from launcher, relaunched by planner: {handoff}\n\n"
                       "where the work stands")
    assert BRIEF not in opening
    assert no_exec[-1]["env"][common.RELAUNCH_ENV] == "run1"
    new = row("r2")
    assert new.handoff_path == str(handoff) and new.brief is None
    assert new.posture == f"relaunched (handoff: {handoff})"
    assert new.env[common.RELAUNCH_ENV] == "run1"
    prompt = Path(common.prompt_path(targets.runs_dir(), "r2")).read_text()
    assert f"start posture: relaunched (handoff: {handoff})" in prompt


def test_a_relaunch_with_no_handoff_has_no_relaunch_stamp(work, harness, no_exec):
    api.launch(request(work))
    api.launch(ReplayRequest(row("r1"), relaunch_of="r1", request_id="r2", run="run1"))
    assert common.RELAUNCH_ENV not in no_exec[-1]["env"]


def test_a_resume_keeps_the_session_id_and_is_found_by_it(work, harness, no_exec):
    api.launch(request(work))
    ended()
    conn = store.connect()
    try:
        found = store.resolve(conn, SID)
    finally:
        conn.close()
    got = api.launch(ReplayRequest(found, resume_of="r1", request_id="r2", actor="ann"))
    assert got.session_id == SID
    assert list(got.argv[1:3]) == ["--resume", SID] and "--session-id" not in got.argv
    new = row("r2")
    assert (new.session_id, new.resume_of, new.relaunch_of) == (SID, "r1", None)
    conn = store.connect()
    try:
        assert store.resolve(conn, SID).request_id == "r2"
        assert store.session_ids(conn, "r2") == [(SID, "resume")]
    finally:
        conn.close()


def test_a_resume_takes_the_newest_id_the_launch_was_known_by(work, harness, no_exec):
    api.launch(request(work))
    ended()
    conn = store.connect()
    try:
        store.learn_session(conn, "r1", SID2, "clear")
        found = store.resolve(conn, SID)
    finally:
        conn.close()
    got = api.launch(ReplayRequest(found, resume_of="r1", request_id="r2"))
    assert got.session_id == SID2 and list(got.argv[1:3]) == ["--resume", SID2]


def test_a_resume_of_a_launch_with_no_session_id_is_refused(work, harness, no_exec):
    api.launch(request(work, sid=None, harness="codex", target="headless", brief=BRIEF))
    with pytest.raises(api.Refusal, match="no session id to resume"):
        api.launch(ReplayRequest(row("r1"), resume_of="r1", request_id="r2"))
    conn = store.connect()
    try:
        assert store.get(conn, "r2") is None
    finally:
        conn.close()


def test_a_preview_of_a_resume_shows_the_resumed_id(work, harness, no_exec):
    api.launch(request(work))
    shown = api.preview(ReplayRequest(row("r1"), resume_of="r1", request_id="r2"))
    assert list(shown.argv[1:3]) == ["--resume", SID]


def test_a_replay_of_a_request_id_already_logged_starts_nothing(work, harness, no_exec):
    api.launch(request(work))
    first_try = api.launch(ReplayRequest(row("r1"), relaunch_of="r1", request_id="r2"))
    again = api.launch(ReplayRequest(row("r1"), relaunch_of="r1", request_id="r2"))
    assert again.duplicate and again.session_id == first_try.session_id
    assert len(no_exec) == 2


def test_a_respawn_of_a_launch_not_in_a_slot_is_refused(work, harness, no_exec):
    api.launch(request(work))
    with pytest.raises(catalog.BadValue, match="only a slot launch is respawned"):
        api.launch(ReplayRequest(row("r1"), relaunch_of="r1", respawn=True))


# -- the slot target ------------------------------------------------------------------------


def slot_launch(work: Path, rig, number: int = 3) -> None:
    rig.plan(slots={str(number): {"state": "free", "launchable": True}})
    api.launch(LaunchRequest(typed={"target": "slot", "slot": str(number)}, cwd=str(work),
                             request_id="r1", session_id=SID, actor="ann"))


def ended_and_held(rig, number: int = 3, holder: str = "run1") -> None:
    rig.plan(slots={str(number): {"state": "ended", "launchable": False,
                                  "hold": {"holder": holder, "until": 1.9e9}}})


@pytest.mark.slot_target
def test_a_relaunch_respawns_its_slot_under_its_hold(work, harness, rig):
    slot_launch(work, rig)
    ended_and_held(rig)
    got = api.launch(ReplayRequest(row("r1"), relaunch_of="r1", request_id="r2",
                                   hold="run1", respawn=True))
    [call] = rig.calls("respawn")
    assert call["slot"] == 3 and call["hold"] == "run1"
    assert call["meta"] == {"request_id": "r2", "session_id": got.session_id,
                            "chain": "r1"}
    assert call["label"] == "launcher:r2" and call["cwd"] == str(work)
    assert len(rig.calls("start")) == 1
    assert (got.state, got.slot) == ("started", "3")
    assert row("r2").slot == "3"


@pytest.mark.slot_target
def test_the_chain_is_the_first_launch_of_the_relaunches(work, harness, rig):
    slot_launch(work, rig)
    ended_and_held(rig)
    api.launch(ReplayRequest(row("r1"), relaunch_of="r1", request_id="r2", hold="run1",
                             respawn=True))
    ended_and_held(rig, holder="run2")
    api.launch(ReplayRequest(row("r2"), relaunch_of="r2", request_id="r3", hold="run2",
                             respawn=True))
    assert [c["meta"]["chain"] for c in rig.calls("respawn")] == ["r1", "r1"]


@pytest.mark.slot_target
def test_a_resume_into_a_slot_starts_a_chain_of_its_own(work, harness, rig, monkeypatch):
    for name in TERMINAL:
        monkeypatch.delenv(name, raising=False)
    slot_launch(work, rig)
    rig.plan(slots={"5": {"state": "free", "launchable": True}})
    for name, value in TERMINAL.items():
        monkeypatch.setenv(name, value)
    api.launch(ReplayRequest(row("r1"), resume_of="r1", request_id="r2", slot=5))
    start = rig.calls("start")[-1]
    # A slot gets its terminal names from slots, none of the caller's.
    assert not set(TERMINAL) & set(start["env"])
    assert start["slot"] == 5 and start["meta"]["chain"] == "r2"
    assert start["argv"][1:3] == ["--resume", SID]


@pytest.mark.slot_target
def test_a_slot_held_by_another_is_refused_even_with_a_hold(work, harness, rig):
    slot_launch(work, rig)
    ended_and_held(rig, holder="someone")
    with pytest.raises(targets.SlotTaken, match="held by someone"):
        api.launch(ReplayRequest(row("r1"), relaunch_of="r1", request_id="r2",
                                 hold="run1", respawn=True))
    assert rig.calls("respawn") == []


@pytest.mark.slot_target
def test_a_respawn_slots_refuses_fails_the_row(work, harness, rig):
    slot_launch(work, rig)
    ended_and_held(rig)
    rig.plan(respawn="refused", refused={"reason": "live-pane", "words": "the pane is live"})
    got = api.launch(ReplayRequest(row("r1"), relaunch_of="r1", request_id="r2",
                                   hold="run1", respawn=True))
    assert (got.state, got.reason) == ("failed", "live-pane")
    assert row("r2").state == "failed"


def test_a_relaunched_row_keeps_recycle_at_limit_relaunch(work, harness, no_exec,
                                                          monkeypatch):
    monkeypatch.setattr(slots, "links", lambda module: True)
    monkeypatch.setattr(catalog, "slots_here", lambda: True)
    api.launch(request(work))
    old = row("r1")
    stored = {**old.values, "recycle_at_limit": "relaunch"}
    replayed = api._replayed(ReplayRequest(
        dataclasses.replace(old, target="slot", values_json=json.dumps(stored)),
        relaunch_of="r1", request_id="r2", actor="ann"))
    assert replayed.values["recycle_at_limit"] == "relaunch"
    assert not any("recycle_at_limit" in said for said in replayed.warnings)


def test_a_replay_of_an_older_scratch_row_set_to_relaunch_recycles_off(
        harness, tmp_path, no_exec, monkeypatch):
    monkeypatch.setattr(slots, "links", lambda module: True)
    monkeypatch.setattr(catalog, "slots_here", lambda: True)
    api.launch(LaunchRequest(typed={"scratch": True}, cwd=str(tmp_path), request_id="r1",
                             session_id=SID, actor="ann"))
    old = row("r1")
    # Recorded before a scratch launch was refused recycle_at_limit = relaunch.
    stored = {**old.values, "recycle_at_limit": "relaunch"}
    old = dataclasses.replace(old, target="slot", values_json=json.dumps(stored))
    for replay in (dict(relaunch_of="r1"), dict(resume_of="r1")):
        replayed = api._replayed(ReplayRequest(old, request_id="r2", actor="ann",
                                               **replay))
        assert replayed.values["recycle_at_limit"] == "off"
        assert ("recycle_at_limit relaunch is not applied: a scratch launch can't recycle "
                "itself") in replayed.warnings
        # So the launch check does not refuse the replay.
        assert "scratch-recycle" not in {r.code for r in api._check(replayed, {})}


#: The warning a replay of a row recorded with `recycle_at_limit = compact` carries.
COMPACT_NOT_APPLIED = ("recycle_at_limit compact is not applied: "
                       + catalog.launcher()["recycle_at_limit"].retired_values["compact"])


def test_a_replay_drops_a_stored_limit_at_and_replays_compact_as_off(
        harness, tmp_path, no_exec):
    api.launch(LaunchRequest(cwd=str(tmp_path), request_id="r1", session_id=SID,
                             actor="ann"))
    old = row("r1")
    stored = {**old.values, "recycle_at_limit": "compact", "limit_at": "1.5x",
              "sources": {"recycle_at_limit": "preset"}}
    old = dataclasses.replace(old, values_json=json.dumps(stored))
    for replay in (dict(relaunch_of="r1"), dict(resume_of="r1")):
        replay = ReplayRequest(old, request_id="r2", actor="ann", **replay)
        replayed = api._replayed(replay)
        assert replayed.values["recycle_at_limit"] == "off"
        assert "limit_at" not in replayed.values
        assert [w for w in replayed.warnings if "recycle_at_limit" in w or "limit_at" in w
                ] == [COMPACT_NOT_APPLIED]
        # The launch check does not refuse it.
        assert not [r for r in api._check(replayed, {}) if r.code == "retired"]


# -- whether a replay can recycle itself ---------------------------------------------------


@pytest.fixture
def recyclable(monkeypatch):
    """turns, usage and slots offered, slots running here and notes not installed, so a
    Claude slot launch in a folder warned at a mark can recycle itself."""
    from moxi import modules

    monkeypatch.setattr(slots, "links", lambda module: True)
    monkeypatch.setattr(catalog, "slots_here", lambda: True)
    real = modules.available
    monkeypatch.setattr(modules, "available", lambda name: name != "notes" and real(name))


def slot_row(work, **values):
    """r1 made again as a Claude slot launch in `work` warned at 2x, with `values` over
    its stored ones (a value None is left out)."""
    api.launch(request(work))
    old = row("r1")
    stored = {k: v for k, v in {**old.values, "warn_at": "2x", "target": "slot",
                                **values}.items() if v is not None}
    stored.pop("sources", None) if "sources" not in values else None
    return dataclasses.replace(old, target="slot", slot="3", values_json=json.dumps(stored))


def replayed_row(old):
    """The replay of `old` as its row records it: its values (`api._recorded`), on the
    same launch."""
    replay = ReplayRequest(old, relaunch_of="r1", request_id="r2", actor="ann")
    replayed = api._replayed(replay)
    values = api._recorded(replay, replayed, dict(replayed.values))
    return replayed, dataclasses.replace(old, values_json=json.dumps(values))


def can(found_row) -> bool:
    from moxi_launcher import selfrecycle

    return selfrecycle.missing_of_row(found_row) is None


@pytest.mark.parametrize("recycle, sources, holds", [
    ("relaunch", {"recycle_at_limit": "preset"}, True),
    ("relaunch", {"recycle_at_limit": "typed"}, True),
    ("relaunch", None, True),
    ("off", {"recycle_at_limit": "typed"}, False),
    ("off", {"recycle_at_limit": "preset"}, False),
    ("off", {"recycle_at_limit": "defaults"}, False),
    ("off", {"recycle_at_limit": "left-out"}, False),
    ("compact", {"recycle_at_limit": "preset"}, False),
    # The shipped off, recorded since or before relaunch was a setting, stays off.
    ("off", {"recycle_at_limit": "shipped"}, False),
    ("off", None, False),
])
def test_a_replay_never_changes_whether_the_launch_can_recycle_itself(
        work, harness, no_exec, recyclable, recycle, sources, holds):
    old = slot_row(work, recycle_at_limit=recycle, sources=sources)
    assert can(old) is holds
    replayed, new = replayed_row(old)
    assert can(new) is holds
    # A row recorded with the retired compact replays off, opted out as it was.
    assert replayed.values["recycle_at_limit"] == (
        "off" if recycle == "compact" else recycle)
    # And again, from the replay's own row.
    _, newer = replayed_row(new)
    assert can(newer) is holds


@pytest.mark.parametrize("sources", [None, {"recycle_at_limit": "shipped"}])
def test_a_launch_at_the_shipped_off_is_not_told_after_its_relaunch(
        work, harness, no_exec, recyclable, sources):
    old = slot_row(work, recycle_at_limit="off", sources=sources)
    replayed, _ = replayed_row(old)
    assert replayed.values["recycle_at_limit"] == "off"
    assert not any("recycle_at_limit" in said for said in replayed.warnings)
    assert common.option_stamps(replayed.values) == {"MOXI_USAGE_CLI": "off"}


def test_a_relaunch_launch_is_told_after_its_relaunch(work, harness, no_exec, recyclable):
    old = slot_row(work, recycle_at_limit="relaunch", sources={"recycle_at_limit": "preset"})
    replayed, _ = replayed_row(old)
    assert common.option_stamps(replayed.values) == {
        "MOXI_USAGE_CROSSING_AT": "2x", "MOXI_USAGE_CLI": "off",
        "MOXI_TURNS_OLD_CODE_LINE": selfrecycle.OLD_CODE_LINE}


def test_a_relaunch_goes_without_the_start_texts_its_launch_named(work, harness, no_exec):
    api.launch(request(work, start_text_off=["memory", "machines"]))
    replayed, new = replayed_row(row("r1"))
    assert list(replayed.values["start_text_off"]) == ["memory", "machines"]
    assert common.option_stamps(new.values)["MOXI_TURNS_START_TEXT_OFF"] == (
        '["memory", "machines"]')


def test_a_relaunch_the_install_can_no_longer_run_is_replayed_off(work, harness, no_exec,
                                                                  recyclable, monkeypatch):
    old = slot_row(work, recycle_at_limit="relaunch",
                   sources={"recycle_at_limit": "preset"})
    monkeypatch.setattr(catalog, "slots_here", lambda: False)
    assert not can(old)
    replayed, new = replayed_row(old)
    assert replayed.values["recycle_at_limit"] == "off"
    assert any(said.startswith("recycle_at_limit relaunch is not applied")
               for said in replayed.warnings)
    assert not can(new)


def test_a_seat_row_with_no_mark_of_its_own_replays_with_none(work, harness, no_exec,
                                                              recyclable):
    # A seat holds no warn_at unless set, and its replay keeps the row as recorded: no
    # mark, so no warning and no relaunch line, but its self relaunch stays armed, so it
    # is asked to restart after an update.
    old = slot_row(work, warn_at="", recycle_at_limit="relaunch",
                   sources={"warn_at": "shipped", "recycle_at_limit": "preset"})
    replayed, new = replayed_row(old)
    assert new.values["warn_at"] == "" and "usage" not in replayed.links
    assert common.option_stamps(replayed.values) == {
        "MOXI_USAGE_CLI": "off",
        "MOXI_TURNS_OLD_CODE_LINE": selfrecycle.OLD_CODE_LINE}
    assert can(new)



#: Texts that name no warning mark.
BAD_MARKS = ("0%", "91%", "30", "3x", "95%")
#: The hint of a `warn_at` that names no mark.
WARN_MARK_HINT = ("set it to 1x, 1.5x or 2x, to a whole percent of the context window "
                  "from 1% to 90% such as 30%, or to off")


def resumed_row(old):
    """The resume of `old` as its row records it, as `replayed_row` gives a relaunch's."""
    replay = ReplayRequest(old, resume_of="r1", request_id="r2", actor="ann")
    replayed = api._replayed(replay)
    values = api._recorded(replay, replayed, dict(replayed.values))
    return replayed, dataclasses.replace(old, values_json=json.dumps(values))


def mark_said(replayed):
    return [said for said in replayed.warnings if "warn_at" in said]


@pytest.mark.parametrize("replay", [replayed_row, resumed_row])
@pytest.mark.parametrize("mark", BAD_MARKS)
def test_a_row_recorded_at_no_mark_comes_back_unset_with_one_warning(
        work, harness, no_exec, recyclable, replay, mark):
    old = slot_row(work, warn_at=mark, recycle_at_limit="relaunch",
                   sources={"recycle_at_limit": "preset"})
    replayed, new = replay(old)
    assert replayed.values["warn_at"] == "" and new.values["warn_at"] == ""
    assert mark_said(replayed) == [
        f"warn_at {mark} is not applied: it names no mark the usage here warns at; "
        f"{WARN_MARK_HINT}"]
    assert "usage" not in replayed.links
    assert "MOXI_USAGE_CROSSING_AT" not in common.option_stamps(replayed.values)
    # Still set to relaunch, and armed.
    assert replayed.values["recycle_at_limit"] == "relaunch" and can(new)
    again, _ = replay(new)
    assert mark_said(again) == []


@pytest.mark.parametrize("replay", [replayed_row, resumed_row])
def test_a_row_recorded_at_a_percent_replays_at_it(work, harness, no_exec, recyclable,
                                                   replay):
    old = slot_row(work, warn_at="30%", recycle_at_limit="relaunch",
                   sources={"recycle_at_limit": "preset"})
    replayed, new = replay(old)
    assert new.values["warn_at"] == "30%" and "usage" in replayed.links
    assert mark_said(replayed) == []
    assert common.option_stamps(replayed.values) == {
        "MOXI_USAGE_CROSSING_AT": "30%", "MOXI_USAGE_CLI": "off",
        "MOXI_TURNS_OLD_CODE_LINE": selfrecycle.OLD_CODE_LINE}


def test_a_percent_the_usage_here_is_too_old_for_is_left_out(work, harness, no_exec,
                                                             recyclable, monkeypatch):
    old = slot_row(work, warn_at="30%", recycle_at_limit="relaunch",
                   sources={"recycle_at_limit": "preset"})
    real = modules.load
    monkeypatch.setattr(modules, "load", lambda name, **kw: (
        SimpleNamespace(ok=False, api=None) if name == "usage" and kw.get("interface") == 20
        else real(name, **kw)))
    replayed, new = replayed_row(old)
    assert new.values["warn_at"] == ""
    assert mark_said(replayed) == [
        "warn_at 30% is not applied: it names no mark the usage here warns at; set it to "
        "1x, 1.5x, 2x or off; a percent of the context window needs a newer usage: "
        "upgrade moxi-usage"]


# -- the model pin ------------------------------------------------------------------------


def events_of(rid: str, kind: str) -> list[dict]:
    conn = store.connect(create=False)
    try:
        return [e.detail for e in store.events(conn, rid) if e.kind == kind]
    finally:
        conn.close()


@pytest.mark.parametrize("harness_name, flag, sid", [("claude", "--model", SID),
                                                     ("codex", "-m", None)])
def test_a_relaunch_runs_on_the_pin_and_the_new_row_keeps_no_model(
        work, harness, no_exec, harness_name, flag, sid):
    api.launch(request(work, sid=sid, harness=harness_name))
    got = api.launch(ReplayRequest(row("r1"), relaunch_of="r1", request_id="r2",
                                   actor="ann", model_pin="claude-fable-5-2"))
    assert got.argv[got.argv.index(flag) + 1] == "claude-fable-5-2"
    assert not row("r2").values.get("model")
    assert events_of("r2", api.MODEL_PIN) == [{"model": "claude-fable-5-2",
                                               "how": "pinned"}]
    # A replay of the relaunched launch with no pin runs the row's own model: the default.
    again = api.launch(ReplayRequest(row("r2"), relaunch_of="r2", request_id="r3",
                                     actor="ann"))
    assert flag not in again.argv and "claude-fable-5-2" not in again.argv
    assert events_of("r3", api.MODEL_PIN) == []


def test_a_resume_of_a_pinned_relaunch_runs_the_rows_own_model(work, harness, no_exec):
    api.launch(request(work))
    api.launch(ReplayRequest(row("r1"), relaunch_of="r1", request_id="r2", actor="ann",
                             model_pin="claude-fable-5-2"))
    ended("r2")
    resumed = api.launch(ReplayRequest(row("r2"), resume_of="r2", request_id="r3",
                                       actor="ann"))
    assert "--resume" in resumed.argv
    assert "--model" not in resumed.argv and "claude-fable-5-2" not in resumed.argv


def test_a_row_that_names_a_model_takes_no_pin(work, harness, no_exec):
    api.launch(request(work, model="opus"))
    got = api.launch(ReplayRequest(row("r1"), relaunch_of="r1", request_id="r2",
                                   actor="ann", model_pin="claude-fable-5-2"))
    assert got.argv[got.argv.index("--model") + 1] == "opus"
    assert "claude-fable-5-2" not in got.argv
    assert row("r2").values["model"] == "opus" and events_of("r2", api.MODEL_PIN) == []


# -- the safety limit on context ------------------------------------------------------------


def test_a_replay_is_stamped_with_the_safety_limit_in_force_at_the_replay(work, harness,
                                                                        no_exec,
                                                                        monkeypatch):
    limit = {"now": 50}
    real = modules.load

    def load(name, **kw):
        if name == "usage" and kw.get("interface") == catalog.SAFETY_USAGE_INTERFACE:
            return SimpleNamespace(ok=True, api=SimpleNamespace(
                SAFETY_AT_ENV="MOXI_USAGE_SAFETY_AT",
                safety_limit_percent=lambda *, env=None: limit["now"]))
        return real(name, **kw)

    monkeypatch.setattr(modules, "load", load)
    api.launch(request(work, warn_at="off"))
    assert row("r1").env["MOXI_USAGE_SAFETY_AT"] == "50%"
    limit["now"] = 70
    api.launch(ReplayRequest(row("r1"), relaunch_of="r1", request_id="r2", actor="ann"))
    assert row("r2").env["MOXI_USAGE_SAFETY_AT"] == "70%"
    limit["now"] = 0
    api.launch(ReplayRequest(row("r1"), relaunch_of="r1", request_id="r3", actor="ann"))
    assert "MOXI_USAGE_SAFETY_AT" not in row("r3").env
