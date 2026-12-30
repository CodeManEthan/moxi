"""A harness's sign-in (`signin.read`), a launch from another machine reading it, the
desktop-session start of a keychain harness, the search folders, and a run's state as
the list reads it."""

from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest
from moxi import harnesses as harness_table, proc, units
from moxi_dev.testing import time_settings

import launcher_fake_turns as fake_turns
from launcher_remote_kit import write_harness
from moxi_launcher import api, catalog, listing, signin, store, targets
from moxi_launcher.api import LaunchRequest, Remote

#: The headless target's real waiter start, before the suite's in-process stand-in.
REAL_UNDER_WAITER = targets._under_waiter

posix = pytest.mark.skipif(sys.platform == "win32", reason="the stand-in harness runs by "
                           "its #! line, which Windows doesn't read")


@pytest.fixture(autouse=True)
def no_turns(monkeypatch):
    fake_turns.hide(monkeypatch)


@pytest.fixture
def bin_dir(tmp_path, monkeypatch):
    path = tmp_path / "bin"
    write_harness(path, "codex")
    write_harness(path, "claude")
    monkeypatch.setenv("PATH", f"{path}{os.pathsep}{os.path.dirname(sys.executable)}")
    return path


def env(**more):
    return {**os.environ, **more}


@pytest.fixture
def keychain(monkeypatch):
    """The keychain read answers with `answer[0]`'s exit code."""
    answer = [44]
    real = signin._ask

    def ask(argv, run_env):
        if argv[0] == signin.SECURITY:
            return answer[0], "item", ""
        return real(argv, run_env)

    monkeypatch.setattr(signin, "_ask", ask)
    return answer


@posix
@pytest.mark.parametrize("state, extra, want, why", [
    ("in", {}, signin.SIGNED_IN, None),
    ("out", {}, signin.SIGNED_OUT, "codex login status says Not logged in"),
    ("out", {"OPENAI_API_KEY": "k"}, signin.UNKNOWN,
     "signs in through its environment (OPENAI_API_KEY), which its status command doesn't "
     "judge"),
    ("hang", {}, signin.UNKNOWN, "codex login status answered no answer in 0.5 s"),
])
def test_each_reading_of_a_status_command(bin_dir, monkeypatch, state, extra, want, why):
    monkeypatch.setattr(signin, "BOUND_S", 0.5)
    got = signin.read("codex", env(FAKE_SIGNIN=state, **extra))
    assert (got.state, got.why) == (want, why)
    assert (got.fix is not None) is (want == signin.SIGNED_OUT)


@posix
@pytest.mark.parametrize("code, want", [
    (0, signin.SIGNED_IN_KEYCHAIN), (44, signin.SIGNED_OUT), (36, signin.UNKNOWN)])
def test_a_keychain_item_tells_a_locked_sign_in_from_a_sign_out(bin_dir, keychain, code,
                                                                want):
    keychain[0] = code
    got = signin.read("claude", env(FAKE_SIGNIN="out"), system="macos")
    assert got.state == want
    assert signin.read("claude", env(FAKE_SIGNIN="out"), system="linux").state == \
        signin.SIGNED_OUT


# -- a status command whose answer the core declares ------------------------------------------

#: Made-up values of an answer, none of which a reading may carry.
MADE_UP = {"email": "user@example.com", "orgName": "Made-up Org",
           "orgId": "00000000-made-up-org", "subscriptionType": "made-up-plan"}


def claude_answer(signed_in) -> str:
    """Claude Code's status answer as it prints it, over several lines."""
    return json.dumps({"loggedIn": signed_in, **MADE_UP}, indent=2)


@pytest.fixture
def status_says(bin_dir, monkeypatch):
    """Every command a reading runs is a stand-in: the status command prints `said["out"]`
    and exits `said["code"]`, the keychain read exits `said["keychain"]`."""
    write_harness(bin_dir, "pi")
    said = {"out": "", "code": 0, "keychain": signin.NO_ITEM}

    def run(argv, *, timeout_s, env):
        if argv[0] == signin.SECURITY:
            return subprocess.CompletedProcess(argv, said["keychain"], b"", b"")
        return subprocess.CompletedProcess(argv, said["code"], said["out"].encode(), b"")

    monkeypatch.setattr(signin.proc, "run", run)
    return said


def own_env(**more):
    """This environment without a harness's own sign-in names, and with `more`."""
    names = {name for harness in ("claude", "codex") for name in catalog.load(harness).signin.env}
    return {**{k: v for k, v in os.environ.items() if k not in names}, **more}


def test_claudes_status_command_is_the_one_the_core_declares_an_answer_for():
    declared = harness_table.built_in()["claude"].signin_status
    assert declared.args == catalog.load("claude").signin.status
    assert declared.signed_in == "loggedIn"


@pytest.mark.parametrize("code", [0, 1, 2])
def test_claudes_answer_signed_in_reads_signed_in_whatever_the_exit_code(status_says, code):
    status_says.update(out=claude_answer(signed_in=True), code=code)
    got = signin.read("claude", own_env())
    assert (got.state, got.why, got.fix) == (signin.SIGNED_IN, None, None)


@pytest.mark.parametrize("code", [0, 1, 2])
def test_claudes_answer_not_signed_in_reads_signed_out_whatever_the_exit_code(status_says,
                                                                              code):
    status_says.update(out=claude_answer(signed_in=False), code=code)
    got = signin.read("claude", own_env())
    assert got.state == signin.SIGNED_OUT
    assert got.why == "claude auth status says it is not signed in"
    assert got.fix.endswith("run claude auth login, then launch again")


@pytest.mark.parametrize("out, is_json", [
    pytest.param("Not logged in", False, id="no-json"),
    pytest.param(json.dumps(MADE_UP, indent=2), True, id="no-field"),
    pytest.param(claude_answer(signed_in="yes"), True, id="no-boolean"),
    pytest.param(json.dumps([MADE_UP["email"]]), True, id="no-object"),
])
def test_an_answer_that_cant_be_read_falls_back_to_the_exit_code(status_says, out, is_json):
    def why(code: int, verb: str) -> str:
        if is_json:
            return f"claude auth status exits {code} with no boolean loggedIn in its answer"
        return f"claude auth status {verb} Not logged in"

    status_says.update(out=out, code=0)
    assert signin.read("claude", own_env()).state == signin.SIGNED_IN
    status_says.update(code=1)
    got = signin.read("claude", own_env())
    assert (got.state, got.why) == (signin.SIGNED_OUT, why(1, "says"))
    status_says.update(code=2)
    got = signin.read("claude", own_env())
    assert (got.state, got.why) == (signin.UNKNOWN, why(2, "answered"))


@pytest.mark.parametrize("code", [0, 1])
@pytest.mark.parametrize("keychain, want", [
    (0, signin.SIGNED_IN_KEYCHAIN), (signin.NO_ITEM, signin.SIGNED_OUT), (36, signin.UNKNOWN)])
def test_an_answer_not_signed_in_goes_on_to_the_keychain_item(status_says, code, keychain,
                                                             want):
    status_says.update(out=claude_answer(signed_in=False), code=code, keychain=keychain)
    assert signin.read("claude", own_env(), system="macos").state == want
    assert signin.read("claude", own_env(), system="linux").state == signin.SIGNED_OUT


@pytest.mark.parametrize("code", [0, 1])
def test_an_answer_not_signed_in_with_a_sign_in_held_in_env_is_unknown(
        status_says, code):
    status_says.update(out=claude_answer(signed_in=False), code=code)
    got = signin.read("claude", own_env(CLAUDE_CODE_OAUTH_TOKEN="made-up-token"))
    assert got.state == signin.UNKNOWN
    assert got.why == ("signs in through its environment (CLAUDE_CODE_OAUTH_TOKEN), which "
                       "its status command doesn't judge")


def test_codex_and_pi_still_go_by_the_exit_code(status_says):
    status_says.update(out=claude_answer(signed_in=False), code=0)
    assert signin.read("codex", own_env()).state == signin.SIGNED_IN
    assert signin.read("pi", own_env(), model="made-up/model").state == signin.SIGNED_IN
    status_says.update(out=claude_answer(signed_in=True), code=1)
    assert signin.read("codex", own_env()).state == signin.SIGNED_OUT
    assert signin.read("pi", own_env(), model="made-up/model").state == signin.SIGNED_OUT


@pytest.mark.parametrize("answer", [True, False, "yes", None])
@pytest.mark.parametrize("code", [0, 1, 2])
def test_no_value_of_an_answer_leaves_in_a_reading(status_says, answer, code):
    status_says.update(out=claude_answer(signed_in=answer), code=code)
    for system in ("linux", "macos"):
        got = signin.read("claude", own_env(), system=system)
        shown = " ".join((json.dumps(got.as_dict()), signin.line(got), got.fix or ""))
        for value in MADE_UP.values():
            assert value not in shown
        assert "}" not in (got.why or "")


@pytest.fixture
def asked(bin_dir, monkeypatch):
    """Pi on PATH; each status command run is kept, and answers `answer[0]`."""
    write_harness(bin_dir, "pi")
    runs: list[list[str]] = []
    answer = [(0, "ready")]

    def ask(argv, run_env):
        runs.append(list(argv))
        return (*answer[0], "")

    monkeypatch.setattr(signin, "_ask", ask)
    return runs, answer


def test_pis_status_command_takes_the_launchs_model_by_its_model_flag(asked):
    runs, answer = asked
    assert catalog.load("pi").signin.model_flag == "--model"
    got = signin.read("pi", env(), model="anthropic/claude-haiku-4-5")
    assert got.state == signin.SIGNED_IN
    assert runs[-1][1:] == ["auth", "check", "--no-refresh", "--model",
                            "anthropic/claude-haiku-4-5"]
    assert got.status == "pi auth check --no-refresh --model anthropic/claude-haiku-4-5"
    answer[0] = (1, "not_ready")
    got = signin.read("pi", env(), model="anthropic/claude-haiku-4-5")
    assert got.state == signin.SIGNED_OUT
    assert got.fix.endswith("run pi auth login <provider>, then launch again")


def test_a_pi_read_with_no_model_is_unknown_and_runs_nothing(asked):
    runs, _answer = asked
    got = signin.read("pi", env())
    assert got.state == signin.UNKNOWN
    assert got.fix == "user required: pick a model, or run pi auth login <provider>"
    assert runs == []


def test_a_model_flag_that_is_no_flag_is_refused():
    with pytest.raises(catalog.CatalogError, match="model_flag"):
        catalog._signin({"status": ["s"], "login": "x login", "model_flag": "model"},
                        lambda problem: catalog.CatalogError("pi.toml", None, problem))


def test_a_harness_with_no_table_or_no_command(bin_dir):
    write_harness(bin_dir, "grok")
    got = signin.read("grok", env())
    assert got.state == signin.UNKNOWN
    assert got.why == "the launcher knows no sign-in check for grok"
    assert signin.read("muse", env()).state == signin.NOT_INSTALLED


def test_user_required_marks_only_a_step_the_person_does(bin_dir):
    out = signin.read("codex", env(FAKE_SIGNIN="out"), remote=True, where="mac-c")
    assert out.fix == ("user required: sign in to codex on mac-c as the user ssh reaches "
                       "there: run codex login there, then launch again")
    missing = signin.read("muse", env(), remote=True)
    assert "user required" not in (missing.fix or "")


# -- the search folders ---------------------------------------------------------------------


def test_search_dirs_expand_their_variables_and_home(monkeypatch):
    monkeypatch.setattr(targets, "SYSTEM", "windows")
    got = targets.search_dirs("codex", {"APPDATA": "C:\\Users\\you\\AppData\\Roaming"})
    assert got == ("C:\\Users\\you\\AppData\\Roaming\\npm",)
    assert targets.search_dirs("codex", {}) == ()
    assert targets.expand("~/.local/bin", {"HOME": "/home/you"}) == "/home/you/.local/bin"


def test_a_bad_search_table_is_refused_in_plain_words():
    from moxi_launcher import catalog

    with pytest.raises(ValueError) as raised:
        catalog._search({"linux": ["~/bin", " "]}, ValueError)
    assert str(raised.value) == "[catalog.search] linux is not a list of folders"


@posix
def test_a_command_in_a_search_dir_is_found_after_path(tmp_path):
    search_dir = tmp_path / "far-bin"
    write_harness(search_dir, "codex")
    got = targets.locate("codex", {"PATH": str(tmp_path / "empty")},
                         search_dirs=(str(search_dir),))
    assert got.search_dir == str(search_dir) and got.where() == f"in {search_dir}"
    assert targets.with_search_dir({"PATH": "/usr/bin"}, str(search_dir))["PATH"] == \
        f"{search_dir}{os.pathsep}/usr/bin"
    assert targets.locate("codex", {"PATH": ""}).path is None


# -- a launch from another machine, in this process -----------------------------------------


def remote_request(work, rid, **typed):
    typed = {"harness": "codex", "target": "headless", "brief": "b", "cwd": str(work),
             **typed}
    return LaunchRequest(typed=typed, request_id=rid, remote=Remote("box-z"))


def row(rid):
    conn = store.connect(create=False)
    try:
        return store.get(conn, rid), [(e.kind, e.detail) for e in store.events(conn, rid)]
    finally:
        conn.close()


@posix
def test_a_launch_from_another_machine_finds_its_harness_in_a_search_dir(tmp_path, monkeypatch):
    search_dir = tmp_path / "home" / ".local" / "bin"
    write_harness(search_dir, "codex")
    monkeypatch.setenv("PATH", os.path.dirname(sys.executable))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setattr(targets, "SYSTEM", "linux")
    work = tmp_path / "w"
    work.mkdir()
    result = api.launch(remote_request(work, "rz1"))
    assert result.state == "started", result.line
    found, events = row("rz1")
    assert found.values["from_machine"] == "box-z"
    assert ("harness", {"command": str(search_dir / "codex"), "found": f"in {search_dir}"}) in events
    assert result.signin["state"] == signin.SIGNED_IN
    # A launch typed here searches no search_dir.
    with pytest.raises(targets.NoCommand):
        api.launch(LaunchRequest(typed={"harness": "codex", "target": "headless",
                                        "brief": "b", "cwd": str(work)}, request_id="rz2"))


def test_not_installed_there_names_the_dirs_tried(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setattr(targets, "SYSTEM", "linux")
    with pytest.raises(api.NotInstalledThere) as raised:
        api.launch(remote_request(tmp_path, "rz3"))
    assert raised.value.code == "not-installed-there"
    assert targets.expand("~/.local/bin", os.environ) in raised.value.problem
    assert not store.path().exists() or row("rz3")[0] is None


@posix
def test_a_keychain_harness_starts_its_waiter_in_the_desktop_session(
        bin_dir, keychain, tmp_path, monkeypatch):
    keychain[0] = 0
    monkeypatch.setenv("FAKE_SIGNIN", "out")
    monkeypatch.setattr(targets, "SYSTEM", "macos")
    monkeypatch.setattr(targets, "_under_waiter", REAL_UNDER_WAITER)
    monkeypatch.setattr(units, "has_session", lambda: True)
    jobs = []

    def start_in_session(name, argv, *, env, cwd, output):
        jobs.append((name, argv))
        proc.spawn(argv, detached=True, output=output, env=env, cwd=cwd)

    monkeypatch.setattr(units, "start_in_session", start_in_session)
    result = api.launch(remote_request(tmp_path, "rk1", harness="claude"))
    assert result.state == "started", result.line
    [(name, argv)] = jobs
    assert name == "launcher-rk1" and argv[1:4] == ["launcher", "wait", "rk1"]


@posix
@pytest.mark.parametrize("target, session, code", [
    ("headless", False, "no-desktop-there"), ("slot", True, "keychain-locked-there")])
def test_a_keychain_harness_without_its_session_is_refused(
        bin_dir, keychain, tmp_path, monkeypatch, target, session, code):
    keychain[0] = 0
    monkeypatch.setenv("FAKE_SIGNIN", "out")
    monkeypatch.setattr(targets, "SYSTEM", "macos")
    monkeypatch.setattr(units, "has_session", lambda: session)
    monkeypatch.setattr(targets.Slot, "check", lambda self, resolved: [])
    with pytest.raises(api.Refusal) as raised:
        api.launch(remote_request(tmp_path, "rk2", harness="claude", target=target))
    assert raised.value.code == code
    assert ("user required" in (raised.value.hint or "")) is (code == "no-desktop-there")


# -- a run's state --------------------------------------------------------------------------


@posix
def test_a_runs_state_reads_running_ended_gone_and_none(bin_dir, tmp_path, monkeypatch):
    work = tmp_path / "w"
    work.mkdir()
    api.launch(LaunchRequest(typed={"harness": "codex", "target": "headless",
                                    "brief": "b", "cwd": str(work)}, request_id="rs1"))
    conn = store.connect()
    try:
        found = store.get(conn, "rs1")
        monkeypatch.setattr(listing.live, "alive", lambda r: True)
        assert listing.run_state(conn, found) == ("running", None)
        monkeypatch.setattr(listing.live, "alive", lambda r: False)
        assert listing.run_state(conn, found) == ("gone", None)
        store.add_event(conn, "ended", {"status": 3}, request_id="rs1")
        assert listing.run_state(conn, found) == ("ended", 3)
    finally:
        conn.close()
    from dataclasses import replace

    assert listing.run_state(store.connect(), replace(found, request_id="none",
                                                      state="failed"))[0] == "-"


@posix
def test_a_runs_state_reads_a_live_waiter_and_the_run_queues_spawning_grace(
        bin_dir, tmp_path, monkeypatch):
    from moxi_launcher import tick, waiter

    work = tmp_path / "w"
    work.mkdir()
    api.launch(LaunchRequest(typed={"harness": "codex", "target": "headless",
                                    "brief": "b", "cwd": str(work)}, request_id="rs2"))
    monkeypatch.setattr(listing.live, "alive", lambda r: False)
    me = proc.identity(os.getpid())
    conn = store.connect()
    try:
        store.add_values(conn, "rs2", **{waiter.WAITER: {"pid": os.getpid(),
                                                         "started": me.started}})
        assert listing.run_state(conn, store.get(conn, "rs2")) == ("running", None)
        store.add_values(conn, "rs2", **{waiter.WAITER: None})
        conn.execute("UPDATE launches SET state = 'spawning', pid = NULL, "
                     "pid_started = NULL, updated_at = ? WHERE request_id = 'rs2'",
                     (store.now(),))
        conn.commit()
        spawning = store.get(conn, "rs2")
        assert listing.run_state(conn, spawning) == ("-", None)
        monkeypatch.setattr(tick, "SPAWN_GRACE_S", 0.0)
        assert listing.run_state(conn, spawning) == ("gone", None)
    finally:
        conn.close()


@posix
def test_a_launch_whose_sign_in_cant_be_told_goes_ahead_with_its_warning(
        bin_dir, tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_SIGNIN", "out")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    work = tmp_path / "w"
    work.mkdir()
    with api.called("box-z"):
        result = api.launch(remote_request(work, "ru1"))
    assert result.state == "started", result.line
    assert result.signin["state"] == signin.UNKNOWN
    assert ("can't tell whether codex is signed in on box-z: signs in through its "
            "environment (OPENAI_API_KEY), which its status command doesn't judge; a "
            "launch that isn't fails in the harness, and moxi launcher log --machine "
            "box-z shows it") in result.warnings


def test_merge_keeps_a_launch_once_under_its_recorded_name():
    time_settings("Asia/Kolkata", "24-hour")
    here = [{"machine": None, "request_id": "a", "created_at": "2026-12-01T10:00:00Z"},
            {"machine": None, "request_id": "b", "created_at": "2026-12-01T09:00:00Z"}]
    there = [{"machine": "box-a", "request_id": "a", "created_at": "2026-12-01T10:00:00Z"},
             {"machine": "box-a", "request_id": "c", "created_at": "2026-12-01T11:00:00Z"}]
    got = listing.merge([here, there], limit=2)
    assert [(i["machine"], i["request_id"]) for i in got] == [("box-a", "c"), ("box-a", "a")]
    assert listing.line({**got[0], "harness": "codex", "target": "headless",
                         "state": "started", "run": "ended", "run_status": 0,
                         "cwd": "/w"}).startswith("box-a  2026-12-01 16:30:00  c  "
                                                  "codex/headless  started  ended, status 0")
    assert json.dumps(got)
