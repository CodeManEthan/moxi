"""The PATH shims: which programs get one, the real program past the shim folder, the run
judged by the guard's own rules on registered stores, and the person's verb that writes
them."""

from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest

from moxi_browsers import caller, cli, doctor, engines, guard, lock, settings, shim

POSIX = pytest.mark.skipif(sys.platform == "win32", reason="a sh shim and exec")
AGENT = caller.AgentSession(session="s-1", harness="claude")
PERSON = caller.Unplaced(reason=caller.NO_SESSION, detail="no session")


@pytest.fixture
def judged(guarded):
    """`guard.judge_program` over `guarded`'s account: a function of the program's name,
    its words and keywords `env`, `cwd` and `session`."""
    def judge(name, *args, env=None, cwd=None, session="s-1"):
        return guard.judge_program(name, list(args), env=env or {},
                                   cwd=str(cwd or guarded.home / "work"), session=session,
                                   places=guarded.places)
    judge.g = guarded
    return judge


def _program(program_dir, name, text="#!/bin/sh\nexit 0\n"):
    program_dir.mkdir(parents=True, exist_ok=True)
    path = program_dir / (f"{name}.cmd" if sys.platform == "win32" else name)
    path.write_text(text, encoding="utf-8")
    path.chmod(0o755)
    return path


def _live(g, *, session):
    """An open record for `work` with a live endpoint at port 9333, held by `session`."""
    from moxi.proc import ProcId

    from moxi_browsers import records

    record = records.OpenRecord(
        profile="work", generation="g1", phase="live", command=ProcId(1, 1.0),
        owner=records.Owner(kind="agent", session=session, harness="claude",
                            session_proc=ProcId(2, 2.0)),
        opened_at="2026-12-23T00:00:00Z", live_at="2026-12-23T00:00:01Z",
        endpoint="ws://127.0.0.1:9333/devtools/browser/x")
    lock.record_path(g.places, "work").parent.mkdir(parents=True, exist_ok=True)
    lock.record_path(g.places, "work").write_text(json.dumps(record.to_dict()),
                                                  encoding="utf-8")


# --- the judge: G1 on an engine's argv ------------------------------------------------------

def test_an_engine_run_on_a_registered_store_is_refused_and_a_throwaway_passes(judged):
    store = judged.g.store
    assert "moxi browsers open work" in judged("google-chrome", f"--user-data-dir={store}")
    assert judged("chromium", f"--user-data-dir={store}/Default")
    assert judged("google-chrome-stable", "--user-data-dir", str(store))
    assert judged("google-chrome", "--user-data-dir=work", cwd=store.parent)
    assert judged("google-chrome", "--user-data-dir=/tmp/throwaway") is None
    assert judged("google-chrome", "https://example.com/?a=1&b=2") is None


def test_an_engine_run_on_its_default_store_is_judged_by_the_account_and_the_env(
        judged, make_store, tmp_path):
    own = next(path for engine, path in engines.own_stores(judged.g.places)
               if engine == "chrome")
    assert judged("google-chrome") is None
    judged.g.register("mine", make_store(own, {"Default": []}))
    assert "default store" in judged("google-chrome")
    assert judged("google-chrome", "--version") is None
    assert judged("google-chrome", "--user-data-dir=/tmp/throwaway") is None


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux's config variables")
def test_an_engine_s_default_store_follows_chrome_config_home_on_linux(judged, make_store,
                                                                       tmp_path):
    moved = make_store(tmp_path / "moved" / "google-chrome", {"Default": []})
    judged.g.register("moved", moved)
    env = {"CHROME_CONFIG_HOME": str(tmp_path / "moved")}
    assert "profile moved" in judged("google-chrome", env=env)
    assert "profile moved" in judged("google-chrome", env={"XDG_CONFIG_HOME":
                                                           str(tmp_path / "moved")})
    assert judged("google-chrome", env={"CHROME_CONFIG_HOME": str(tmp_path)}) is None


def test_a_held_endpoint_s_port_on_an_engine_run_is_refused(judged):
    _live(judged.g, session="s-other")
    assert "session s-other" in judged("google-chrome", "--remote-debugging-port=9333",
                                       "--user-data-dir=/tmp/x")


# --- the judge: G2 on a driver's argv, environment and config files ---------------------------

def test_a_driver_on_a_registered_store_by_word_env_or_config_is_refused(judged, tmp_path):
    store = judged.g.store
    assert judged("playwright-cli", "open", "--profile", str(store))
    assert judged("playwright-cli", "open", "--profile=work", cwd=store.parent)
    assert judged("playwright-cli", "open", env={"PLAYWRIGHT_MCP_USER_DATA_DIR": str(store)})
    assert judged("playwright-cli", "open", env={"PLAYWRIGHT_MCP_USER_DATA_DIR": "work"},
                  cwd=store.parent)
    named = tmp_path / "named.json"
    named.write_text(json.dumps({"browser": {"userDataDir": str(store)}}), encoding="utf-8")
    assert judged("playwright-cli", "open", env={"PLAYWRIGHT_MCP_CONFIG": str(named)})
    assert judged("playwright-cli", "open", "--config", str(named))
    assert judged("playwright-cli", "open", "https://example.com") is None
    assert judged("playwright-cli", "fill", "e1", "--user-data-dir") is None


def test_a_driver_s_default_config_files_are_read(judged, tmp_path):
    store = judged.g.store
    project = tmp_path / "project"
    (project / ".playwright").mkdir(parents=True)
    (project / ".playwright" / "cli.config.json").write_text(
        json.dumps({"browser": {"userDataDir": str(store)}}), encoding="utf-8")
    assert "profile work" in judged("playwright-cli", "open", cwd=project)
    home = tmp_path / "elsewhere"
    (home / ".playwright").mkdir(parents=True)
    (home / ".playwright" / "cli.config.json").write_text(
        json.dumps({"browser": {"userDataDir": os.path.relpath(store, home / ".playwright")}}),
        encoding="utf-8")
    env = {"USERPROFILE" if sys.platform == "win32" else "HOME": str(home)}
    assert "profile work" in judged("playwright-cli", "open", env=env, cwd=tmp_path)
    assert judged("playwright-cli", "open", cwd=tmp_path) is None


def test_a_driver_s_endpoint_variable_is_judged_as_its_cdp_word(judged):
    _live(judged.g, session="s-other")
    env = {"PLAYWRIGHT_MCP_CDP_ENDPOINT": "http://127.0.0.1:9333"}
    assert "session s-other" in judged("playwright-cli", "attach", env=env)
    assert "session s-other" in judged("playwright-cli", "attach", "--cdp",
                                       "http://127.0.0.1:9333")
    _live(judged.g, session="s-1")
    assert judged("playwright-cli", "attach", env=env) is None
    assert "session s-1" in judged("playwright-cli", "attach", env=env, session=None)


def test_any_other_program_passes(judged):
    assert judged("ls", str(judged.g.store)) is None


# --- the real program past the shim folder ----------------------------------------------------

def test_the_real_program_is_found_past_the_shims_by_their_real_path(tmp_path):
    shims, real_dir = tmp_path / "shims", tmp_path / "bin"
    _program(shims, "playwright-cli")
    real = _program(real_dir, "playwright-cli")
    link = tmp_path / "link"
    link.symlink_to(shims, target_is_directory=True)
    search = os.pathsep.join([str(link), str(shims), str(real_dir)])
    found = shim.real_program("playwright-cli", shims, path=search)
    assert found is not None and os.path.samefile(found, real)
    assert shim.real_program("playwright-cli", shims, path=str(shims)) is None


def test_the_real_program_is_never_found_in_the_cwd(tmp_path, monkeypatch):
    shims, real_dir, here = tmp_path / "shims", tmp_path / "bin", tmp_path / "here"
    _program(shims, "chrome")
    real = _program(real_dir, "chrome")
    mine = _program(here, "chrome")
    search = os.pathsep.join([str(shims), str(real_dir)])
    for run_dir in (shims, here):
        monkeypatch.chdir(run_dir)
        found = shim.real_program("chrome", shims, path=search)
        assert found is not None and os.path.samefile(found, real), run_dir
        assert shim.real_program("chrome", shims, path=str(shims)) is None, run_dir
    # A current folder PATH names itself counts, unless it is the shim folder.
    found = shim.real_program("chrome", shims, path=os.curdir)
    assert found is not None and os.path.samefile(found, mine)
    monkeypatch.chdir(shims)
    assert shim.real_program("chrome", shims, path=os.curdir) is None


def test_install_leaves_out_a_program_only_the_cwd_holds(account_places, tmp_path,
                                                                    monkeypatch):
    here = tmp_path / "here"
    _program(here, "chrome")
    monkeypatch.chdir(here)
    shims, empty = shim.shims_dir(account_places), tmp_path / "empty"
    empty.mkdir()
    done = shim.install(account_places, path=os.pathsep.join([str(shims), str(empty)]))
    assert done.written == () and "chrome" in done.left_out


def test_moxi_s_own_open_finds_the_engine_without_path(account_places, tmp_path, monkeypatch):
    shims = tmp_path / "shims"
    _program(shims, "google-chrome")
    monkeypatch.setenv("PATH", os.pathsep.join([str(shims), os.environ.get("PATH", "")]))
    policy = settings.read_at(account_places)
    for engine in engines.ENGINES:
        usual = engines.usual_binaries(engine, account_places)
        assert all(not str(path).startswith(str(shims)) for path in usual)
        try:
            found = engines.binary(engine, policy, account_places)
        except engines.EngineError:
            continue
        assert not str(found).startswith(str(shims))


def test_the_open_launches_the_engine_binary_with_the_shims_first_on_path(
        account_places, make_store, tmp_path, monkeypatch, capsys):
    from moxi_browsers import launch, machine

    real_dir = tmp_path / "bin"
    real = _program(real_dir, "google-chrome")
    shims = shim.shims_dir(account_places)
    shim.install(account_places, path=os.pathsep.join([str(shims), str(real_dir)]))
    assert (shims / ("google-chrome.exe" if sys.platform == "win32" else "google-chrome")
            ).exists()
    monkeypatch.setenv("PATH", os.pathsep.join([str(shims), str(real_dir),
                                                os.environ.get("PATH", "")]))
    monkeypatch.setattr(engines, "usual_binaries", lambda *a, **k: (real,))
    monkeypatch.setattr(cli, "act_places", lambda: account_places)
    monkeypatch.setattr(cli, "read_places", lambda: account_places)
    monkeypatch.setattr(cli, "_PERSON", lambda: True)
    monkeypatch.setattr(cli, "_FIND", lambda: PERSON)
    monkeypatch.setattr(machine, "read", lambda **_: machine.MachineId("0" * 32))
    started = []

    def stop(places, **spec):
        started.append(list(spec["argv"]))
        raise launch.LaunchFailed("stopped by the test")
    monkeypatch.setattr(launch, "start_supervisor", stop)
    store = make_store(account_places.home / "stores" / "work", {"Default": ["111"]})
    assert cli.main(["add", "work", "--dir", str(store), "--engine", "chrome", "--site",
                     "example.com"]) == 0
    cli.main(["open", "work", "https://example.com/", "--person"])
    capsys.readouterr()
    assert started and started[0][0] == str(real)
    assert not started[0][0].startswith(str(shims))


# --- writing them ---------------------------------------------------------------------------

@POSIX
def test_install_writes_a_shim_only_for_a_program_on_path(account_places, tmp_path):
    real_dir = tmp_path / "bin"
    real = _program(real_dir, "playwright-cli")
    shims = shim.shims_dir(account_places)
    search = os.pathsep.join([str(shims), str(real_dir)])
    done = shim.install(account_places, path=search, python="/opt/py/bin/python3")
    assert done.written == (("playwright-cli", str(real)),)
    assert "google-chrome" in done.left_out and "chrome" in done.left_out
    text = (shims / "playwright-cli").read_text(encoding="utf-8")
    assert text.startswith("#!/bin/sh\n") and shim.MARKER in text
    assert f"exec '/opt/py/bin/python3' -P -m moxi_browsers.shim '{shims}'" in text
    assert os.access(shims / "playwright-cli", os.X_OK)
    (shims / "notes.txt").write_text("mine", encoding="utf-8")
    real.unlink()
    again = shim.install(account_places, path=search)
    assert again.written == () and again.removed == ("playwright-cli",)
    assert (shims / "notes.txt").is_file()


def test_the_path_lines_name_each_shell_s_place():
    (posix,) = shim.path_lines("/x/it's", windows=False)
    assert posix[1] == "export PATH='/x/it'\\''s':\"$PATH\""
    profile, user = shim.path_lines("C:\\Users\\a'b\\shims", windows=True)
    assert profile[1] == "$env:PATH = 'C:\\Users\\a''b\\shims' + ';' + $env:PATH"
    assert "'User'" in user[1] and "SetEnvironmentVariable" in user[1]


def test_a_cmd_program_s_words_are_quoted_for_cmd_and_its_program():
    assert shim.cmd_word("https://x.test/?a=1&b=2") == '"https://x.test/?a=1&b=2"'
    assert shim.cmd_word("50%off") == '"50"^%"off"'
    assert shim.cmd_word('say "hi"') == '"say ""hi"""'
    assert shim.cmd_word("C:\\dir\\") == '"C:\\dir\\\\"'
    assert shim.windows_command("C:\\chrome.exe", ["a b"]) == ["C:\\chrome.exe", "a b"]


def test_cmd_exe_is_started_by_its_full_path(monkeypatch):
    monkeypatch.setenv("ComSpec", "D:\\Win\\system32\\cmd.exe")
    monkeypatch.setenv("SystemRoot", "D:\\Win")
    assert shim.windows_command("C:\\npm\\playwright-cli.CMD", ["goto", "a b"]) == (
        '"D:\\Win\\system32\\cmd.exe" /d /s /c ""C:\\npm\\playwright-cli.CMD" "goto" "a b""')
    for spec in ("cmd.exe", "system32\\cmd.exe", ""):
        monkeypatch.setenv("ComSpec", spec)
        assert shim.cmd_exe() == "D:\\Win\\System32\\cmd.exe"
    monkeypatch.delenv("ComSpec")
    monkeypatch.delenv("SystemRoot")
    assert shim.cmd_exe() == "C:\\Windows\\System32\\cmd.exe"


# --- a run ----------------------------------------------------------------------------------

@pytest.fixture
def ran(guarded, tmp_path, monkeypatch, capsys):
    """Runs the shim's `main` for a program `name` whose real one sits in `bin`, over
    `guarded`'s account: returns its exit code, standard error and the exec it made."""
    shims, real_dir = tmp_path / "shims", tmp_path / "bin"
    _program(shims, "google-chrome")
    real = _program(real_dir, "google-chrome")
    monkeypatch.setenv("PATH", os.pathsep.join([str(shims), str(real_dir)]))
    monkeypatch.setattr(shim, "account_places", lambda: guarded.places)
    monkeypatch.setattr(caller, "find", lambda: AGENT)
    execs = []
    monkeypatch.setattr(os, "execv", lambda path, argv: execs.append((path, argv)) or 0)

    def run(*args):
        execs.clear()
        code = shim.main([str(shims), "google-chrome", *args])
        return code, capsys.readouterr().err, list(execs)
    run.real = str(real)
    run.shims = shims
    return run


@POSIX
def test_a_run_on_a_registered_store_is_refused_and_names_the_open(ran, guarded):
    code, err, execs = ran(f"--user-data-dir={guarded.store}")
    assert code == 3 and execs == []
    assert "moxi browsers open NAME URL" in err and "--person" in err


@POSIX
def test_a_run_that_passes_replaces_the_shim_with_the_real_program(ran):
    code, err, execs = ran("--user-data-dir=/tmp/throwaway", "https://example.com/?a&b")
    assert err == ""
    assert execs == [(ran.real, [ran.real, "--user-data-dir=/tmp/throwaway",
                                 "https://example.com/?a&b"])]


@POSIX
def test_a_run_that_can_t_be_checked_says_so_and_runs(ran, guarded):
    guarded.places.config_file.write_text("[profiles.work\n", encoding="utf-8")
    code, err, execs = ran("--user-data-dir=/tmp/throwaway")
    assert "can't check this google-chrome run" in err and len(err.splitlines()) == 1
    assert execs and execs[0][0] == ran.real


def test_a_run_whose_program_has_gone_exits_127(ran, tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(ran.shims))
    code, err, execs = ran()
    assert code == shim.NOT_FOUND and "moxi browsers shim" in err and execs == []


# --- the person's verb ------------------------------------------------------------------------

@pytest.fixture
def verb(account_places, monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(cli, "act_places", lambda: account_places)
    real_dir = tmp_path / "bin"
    _program(real_dir, "playwright-cli")
    monkeypatch.setenv("PATH", str(real_dir))

    def run(*, agent):
        monkeypatch.setattr(cli, "_PERSON", lambda: not agent)
        monkeypatch.setattr(cli, "_FIND", lambda: AGENT if agent else PERSON)
        code = cli.main(["shim"])
        out = capsys.readouterr()
        return code, out.out, out.err
    return run


def test_an_agent_s_shim_is_refused_and_changes_nothing(verb, account_places):
    code, out, err = verb(agent=True)
    assert code == 3 and "moxi browsers shim" in err and "Nothing has changed" in err
    assert not shim.shims_dir(account_places).exists()


def test_the_person_s_shim_writes_them_and_prints_the_path_line(verb, account_places):
    from moxi_browsers import audit

    code, out, err = verb(agent=False)
    assert code == 0, err
    assert "playwright-cli" in out and "needs `moxi browsers shim` again" in out
    assert str(shim.shims_dir(account_places)) in out and "edits no shell profile" in out
    lines = [one for one in audit.read_history(account_places).lines if one.act == "shim"]
    assert lines and list(lines[-1].detail["written"]) == ["playwright-cli"]


def test_the_doctor_row_says_whether_the_shims_are_first_on_path(verb, account_places,
                                                                 tmp_path, monkeypatch):
    from shutil import which

    policy = settings.read_at(account_places)
    assert doctor.check_shim(account_places, policy).state == "off"
    assert verb(agent=False)[0] == 0
    shims = shim.shims_dir(account_places)
    empty = tmp_path / "empty"
    empty.mkdir()
    monkeypatch.setenv("PATH", os.pathsep.join([str(empty), str(shims), os.environ["PATH"]]))
    found = which("playwright-cli")
    assert found is not None and os.path.samefile(os.path.dirname(found), shims)
    row = doctor.check_shim(account_places, policy)
    assert row.state == "warn" and "isn't first" in row.detail
    where, line = shim.path_lines(shims)[0]
    assert (row.problem, row.fix_words, row.fix_command) == (
        "The shims aren't first on PATH, so a browser program may run without going "
        "through them",
        f"Add `{line}` to {where}, then start a new shell of that kind", None)
    monkeypatch.setenv("PATH", os.pathsep.join([str(shims), os.environ["PATH"]]))
    assert doctor.check_shim(account_places, policy).state == "ok"


def test_the_doctor_row_finds_no_program_in_the_cwd(verb, account_places,
                                                                tmp_path, monkeypatch):
    policy = settings.read_at(account_places)
    verb(agent=False)
    shims = shim.shims_dir(account_places)
    empty = tmp_path / "empty"
    empty.mkdir()
    monkeypatch.setenv("PATH", os.pathsep.join([str(shims), str(empty)]))
    monkeypatch.chdir(tmp_path / "bin")
    row = doctor.check_shim(account_places, policy)
    assert row.state == "warn" and "no program past the shim folder for playwright-cli" in (
        row.detail)
    from moxi.terminal import pasted_line

    from moxi_browsers import requests

    again = pasted_line(["moxi", "browsers", "shim"])
    gone = "; writing them again removes each shim whose program has gone"
    monkeypatch.setattr(requests, "reach", lambda: (False, "why"))
    row = doctor.check_shim(account_places, policy)
    assert (row.problem, row.fix_words, row.fix_command) == (
        "A shim finds no browser program to run past its folder",
        f"Write the shims again with {again}: {doctor.PERSON_RUNS}{gone}", None)
    monkeypatch.setattr(requests, "reach", lambda: (True, "why"))
    row = doctor.check_shim(account_places, policy)
    write = f"Write the shims again: {doctor.PERSON_RUNS}; {doctor.AGENT_ASKS}"
    assert (row.problem, row.fix_words, row.fix_command) == (
        "A shim finds no browser program to run past its folder", write + gone, again)
    monkeypatch.setattr(shim, "current", lambda path: False)
    row = doctor.check_shim(account_places, policy)
    assert (row.problem, row.fix_words, row.fix_command) == (
        "The shims have missing browser targets and outdated Moxi references", write + gone,
        again)
    with monkeypatch.context() as patch:
        patch.setattr(shim, "real_program", lambda name, shim_dir: "/bin/true")
        row = doctor.check_shim(account_places, policy)
        assert (row.problem, row.fix_words, row.fix_command) == (
            "A shim no longer runs this install's Moxi", write, again)
    assert verb(agent=False)[0] == 0
    assert doctor.check_shim(account_places, policy).state == "off"


# --- a real shim file -------------------------------------------------------------------------

@POSIX
def test_a_real_sh_shim_becomes_its_program_and_refuses_a_registered_store(
        guarded, shim_env, tmp_path):

    real_dir = tmp_path / "bin"
    out = tmp_path / "out.txt"
    _program(real_dir, "google-chrome", f'#!/bin/sh\necho "$$ $*" > {out}\nexit 7\n')
    shims = shim.shims_dir(guarded.places)
    shim.install(guarded.places, path=os.pathsep.join([str(shims), str(real_dir)]))
    env = {**shim_env, "PATH": os.pathsep.join([str(shims), str(real_dir), "/usr/bin",
                                                "/bin"])}
    child = subprocess.Popen(["google-chrome", "--user-data-dir=/tmp/throwaway", "a&b"],
                             env=env, cwd=tmp_path, stderr=subprocess.PIPE, text=True)
    _, err = child.communicate(timeout=60)
    assert child.returncode == 7, err
    assert out.read_text(encoding="utf-8") == f"{child.pid} --user-data-dir=/tmp/throwaway a&b\n"
    out.unlink()
    refused = subprocess.run(["google-chrome", f"--user-data-dir={guarded.store}"], env=env,
                             cwd=tmp_path, capture_output=True, text=True, timeout=60)
    assert refused.returncode == 3 and "moxi browsers open NAME URL" in refused.stderr
    assert not out.exists()


@pytest.mark.parametrize(("given", "kept"), [(None, None), ("moxi", None), ("1", "1")])
def test_a_windows_shim_sets_path_alone_for_itself_and_leaves_its_env(
        given, kept, monkeypatch):
    setting = shim._PATH_ALONE
    if given is None:
        monkeypatch.delenv(setting, raising=False)
    else:
        monkeypatch.setenv(setting, given)
    monkeypatch.setenv("PATH", os.pathsep.join(["", "one", "", "two", ""]))
    put = []
    monkeypatch.setattr(os, "putenv", lambda key, value: put.append((key, value)))
    shim._path_alone()
    assert os.environ.get(setting) == kept
    assert ((setting, "moxi") in put) == (kept is None)
    assert os.environ["PATH"] == os.pathsep.join(["one", "two"])


def test_a_windows_shim_leaves_a_path_with_no_empty_entry_and_no_path_as_they_are(
        monkeypatch):
    monkeypatch.setattr(os, "putenv", lambda key, value: None)
    monkeypatch.setenv("PATH", os.pathsep.join(["one", ".", "two"]))
    shim._path_alone()
    assert os.environ["PATH"] == os.pathsep.join(["one", ".", "two"])
    monkeypatch.delenv("PATH")
    shim._path_alone()
    assert "PATH" not in os.environ
