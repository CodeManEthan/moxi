"""`moxi doctor cloud`: one test or more per row, and the rows in order."""

from __future__ import annotations

import os
import stat
import subprocess
import sys
import types

import pytest
from moxi import config, modules, proc
from moxi.paths import Layout

from moxi_cloud import doctor, watch

IDENTITY = ["-c", "user.name=Test", "-c", "user.email=test@example.invalid"]
POSIX_ONLY = pytest.mark.skipif(
    os.name == "nt", reason="the stand-in claude is a script run by its #! line, which "
                            "Windows doesn't read")


@pytest.fixture(autouse=True)
def _no_keyring(monkeypatch):
    monkeypatch.setenv("PYTHON_KEYRING_BACKEND", "keyring.backends.null.Keyring")


def git(*args, cwd):
    subprocess.run(["git", *IDENTITY, *args], cwd=cwd, check=True, capture_output=True)


def write_config(module, text):
    path = Layout(module).config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def clone_of(path, url):
    path.mkdir(parents=True)
    git("init", "-q", cwd=path)
    git("remote", "add", "origin", url, cwd=path)
    return path


def stand_in_claude(tmp_path, monkeypatch, body="sys.exit(0)\n"):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    script = bin_dir / "claude"
    script.write_text(f"#!{sys.executable}\nimport sys, time\n"
                      "assert sys.argv[1:] == ['auth', 'status']\n" + body)
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")


def push_state_stub(monkeypatch, state):
    stub = types.SimpleNamespace(ok=True, reason="", state="present",
                                 api=types.SimpleNamespace(push_state=lambda **kw: state))
    real = modules.load
    monkeypatch.setattr(modules, "load", lambda name, **kw: stub if name == "loadout"
                        and kw.get("interface") == 1 else real(name, **kw))


# -- settings --------------------------------------------------------------------------------

def test_settings_ok():
    config.change_table("cloud", "repos.acme/api", "set",
                        '{ memory_repo = "acme/api-memory" }', by="test")
    row = doctor.settings_row()
    assert row.state == "ok" and "1 repos row;" in row.detail and "120 s" in row.detail


def test_settings_refused_by_hand():
    write_config("cloud", "cli_wait_s = 0\n")
    row = doctor.settings_row()
    assert row.state == "fail" and "cli_wait_s" in row.detail


def test_a_repos_row_refused_by_hand():
    path = Layout("cloud").config_dir() / "repos.toml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('["acme/api"]\nmemory_repo = "not a repo"\n')
    row = doctor.settings_row()
    assert row.state == "fail" and row.detail.startswith("repos rows refused: acme/api ")


# -- loadout folder --------------------------------------------------------------------------

def test_loadout_dir_ok(tmp_path):
    loadout_dir = clone_of(tmp_path / "loadout", "git@github.com:acme/loadout.git")
    config.set_value("loadout", "source", str(loadout_dir), by="test")
    write_config("cloud", 'loadout_repo = "acme/loadout"\n')
    row = doctor.loadout_dir_row()
    assert row.state == "ok" and row.detail.endswith("remote origin is acme/loadout")


def test_loadout_dir_without_a_remote_for_the_repo(tmp_path):
    loadout_dir = clone_of(tmp_path / "loadout", "https://github.com/acme/other.git")
    config.set_value("loadout", "source", str(loadout_dir), by="test")
    write_config("cloud", 'loadout_repo = "acme/loadout"\n')
    row = doctor.loadout_dir_row()
    assert row.state == "warn" and row.detail.endswith("has no remote for acme/loadout")
    assert "remote add origin https://github.com/acme/loadout.git" in row.fix


def test_loadout_dir_outside_git(tmp_path):
    (tmp_path / "plain").mkdir()
    config.set_value("loadout", "source", str(tmp_path / "plain"), by="test")
    write_config("cloud", 'loadout_repo = "acme/loadout"\n')
    row = doctor.loadout_dir_row()
    assert row.state == "warn" and "is in no git work tree" in row.detail


def test_loadout_dir_without_loadout_repo():
    row = doctor.loadout_dir_row()
    assert row.state == "warn" and row.detail.startswith("loadout_repo is not set")


# -- loadout push ----------------------------------------------------------------------------

def test_loadout_push_off_is_a_warning_naming_the_install_line(monkeypatch):
    push_state_stub(monkeypatch, types.SimpleNamespace(
        enabled=False, why="the push needs repo and secrets, and secrets is not installed",
        fix="moxi install loadout --with secrets"))
    row = doctor.loadout_push_row()
    assert row.state == "warn" and row.fix == "moxi install loadout --with secrets"
    assert row.detail == ("off: the push needs repo and secrets, and secrets is not "
                          "installed; the loadout folder reaches GitHub only by your own "
                          "push, which no secrets scan checks")


def test_loadout_push_on(monkeypatch):
    push_state_stub(monkeypatch, types.SimpleNamespace(
        enabled=True, last=None, line=lambda: "2 commits ahead of origin main"))
    row = doctor.loadout_push_row()
    assert row.state == "ok" and row.detail == "2 commits ahead of origin main"


def test_a_refused_last_push_names_path_line_and_rule(monkeypatch):
    last = types.SimpleNamespace(
        status="refused", fix=None,
        line=lambda: "refused: abc123 skills/x.md line 3 aws-access-key",
        next_step=lambda: "rewrite the commits that hold them, then moxi loadout push")
    push_state_stub(monkeypatch, types.SimpleNamespace(
        enabled=True, last=last, line=lambda: "never pushed to origin main; the last push "
                                              "(today): refused: 1 hit"))
    row = doctor.loadout_push_row()
    assert row.state == "warn" and row.detail.endswith(
        "; refused: abc123 skills/x.md line 3 aws-access-key")
    assert row.fix.startswith("rewrite the commits")


def test_loadout_push_through_the_real_interface():
    row = doctor.loadout_push_row()
    assert row.name == "loadout push" and row.state in ("ok", "warn")


# -- notes -----------------------------------------------------------------------------------

def test_notes_is_an_information_row():
    row = doctor.notes_row()
    assert row.name == "notes"
    assert "no export rows" in row.detail or "exported" in row.detail


# -- memory export ---------------------------------------------------------------------------

def test_memory_export_without_memory(monkeypatch):
    monkeypatch.setattr(modules, "available", lambda name: name != "memory")
    row = doctor.memory_export_row()
    assert row.state == "off" and row.needs == "memory"


def test_memory_export_is_off_on_windows(monkeypatch):
    monkeypatch.setattr(modules, "available", lambda name: True)
    monkeypatch.setattr(doctor.os, "name", "nt")
    row = doctor.memory_export_row()
    assert (row.state, row.detail) == ("off", "moxi cloud start leaves the memory export "
                                              "out on Windows, so this row is off")


@pytest.mark.skipif(os.name == "nt", reason="the doctor's memory export row is off on Windows")
def test_memory_export_dirs(tmp_path):
    config.change_table("cloud", "repos.acme/api", "set",
                        '{ memory_repo = "acme/api-memory" }', by="test")
    config.change_table("cloud", "repos.acme/web", "set",
                        '{ memory_repo = "acme/web-memory" }', by="test")
    api_out = clone_of(tmp_path / "exports" / "api", "https://github.com/acme/api-memory")
    write_config("memory", f'[export.dirs]\n"{tmp_path / "api"}" = "{api_out}"\n')
    row = doctor.memory_export_row()
    assert row.state == "warn" and "has a remote for acme/web-memory," in row.detail
    clone_of(tmp_path / "exports" / "web", "git@github.com:acme/web-memory.git")
    write_config("memory", f'[export.dirs]\n"{tmp_path / "api"}" = "{api_out}"\n'
                           f'"{tmp_path / "web"}" = "{tmp_path / "exports" / "web"}"\n')
    row = doctor.memory_export_row()
    assert row.state == "ok"
    assert row.detail == (f"acme/api-memory in {api_out}; acme/web-memory in "
                          f"{tmp_path / 'exports' / 'web'}")


def test_memory_export_with_no_memory_repo():
    if os.name == "nt":
        assert doctor.memory_export_row().state == "off"
        return
    row = doctor.memory_export_row()
    assert row.state == "ok" and row.detail == "no repos row sets a memory_repo"


# -- terminal start --------------------------------------------------------------------------

def test_terminal_start_without_claude(tmp_path, monkeypatch):
    (tmp_path / "empty").mkdir()
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    row = doctor.terminal_start_row()
    assert row.state == "warn"
    assert row.detail == ("claude is not on PATH, so start --cli can't run here; the link "
                          "still works")


@POSIX_ONLY
def test_terminal_start_ok(tmp_path, monkeypatch):
    stand_in_claude(tmp_path, monkeypatch)
    row = doctor.terminal_start_row()
    assert row.state == "ok" and "attaches each data repo with a person's approval" in \
        row.detail and "must be trusted in Claude Code first" in row.detail


@POSIX_ONLY
def test_terminal_start_not_signed_in(tmp_path, monkeypatch):
    stand_in_claude(tmp_path, monkeypatch, "sys.exit(1)\n")
    row = doctor.terminal_start_row()
    assert row.state == "warn" and row.detail == (
        "claude auth status exited 1: Claude Code is not signed in, so start --cli can't "
        "run here; the link still works")


@POSIX_ONLY
def test_terminal_start_bounds_claude_auth_status(tmp_path, monkeypatch):
    stand_in_claude(tmp_path, monkeypatch, "time.sleep(30)\n")
    monkeypatch.setattr(doctor, "AUTH_TIMEOUT_S", 1.0)
    row = doctor.terminal_start_row()
    assert row.state == "warn" and row.detail.startswith(
        "claude auth status did not answer in 1 s")


@POSIX_ONLY
def test_terminal_start_without_a_private_terminal(tmp_path, monkeypatch):
    stand_in_claude(tmp_path, monkeypatch)
    monkeypatch.setattr(proc, "terminal_here", lambda: "this Windows has no pseudo-console "
                                                       "(Windows 10 1809 or later has one)")
    row = doctor.terminal_start_row()
    assert row.state == "warn" and row.detail.endswith(
        "so start --cli runs only from your own terminal here")


# -- install_from ----------------------------------------------------------------------------

@pytest.mark.parametrize(("text", "state", "words"), [
    ("", "ok", "empty: a session installs Moxi from the package index"),
    ('install_from = "git+https://github.com/acme/moxi@main"\n', "ok",
     "a session installs Moxi from git+https://github.com/acme/moxi@main"),
    ('install_from = "https://github.com/acme/moxi"\n', "fail", "does not start with git+"),
])
def test_install_from(text, state, words):
    write_config("cloud", text)
    row = doctor.install_from_row()
    assert row.state == state and words in row.detail


# -- the session guards --------------------------------------------------------------------------

def carried(*guards: str):
    api = modules.load("turns", interface=11).api
    return api.CloudGuards(guards=guards, modules=("turns",), settings=(), files=(),
                           expectations='{"files": [{"path": "guards/1/x.py", '
                                        '"guards": ["file:x.own"]}]}')


def made(monkeypatch, found):
    from moxi_cloud import script

    asked = []

    def make(*args, **kwargs):
        asked.append(1)
        if isinstance(found, Exception):
            raise found
        return found
    monkeypatch.setattr(script, "make", make)
    return asked


def test_the_session_guards_row_is_off_with_the_switch_off(monkeypatch):
    asked = made(monkeypatch, None)
    row = doctor.session_guards_row()
    assert row.state == "off" and "session_guards.enabled is off" in row.detail
    assert row.fix == "moxi config set cloud session_guards.enabled true"
    assert asked == []


def test_the_session_guards_row_counts_the_guards_and_says_what_needs_a_paste(monkeypatch):
    from moxi_cloud import script

    write_config("cloud", 'install_from = "git+https://github.com/acme/moxi@main"\n'
                          "[session_guards]\nenabled = true\n")
    made(monkeypatch, script.Script(text="#",
                                    carried=carried("turns.removal", "cloud.triggers")))
    row = doctor.session_guards_row()
    assert row.state == "ok"
    assert row.detail == ("the script carries 3 guards into cloud sessions; a change of a "
                          "guard, its settings or its file, or turning this off, needs a new "
                          "print and paste of moxi cloud script")


@pytest.mark.parametrize(("install_from", "state"), [
    ("git+https://github.com/acme/moxi@0123abc", "warn"),
    ("git+https://github.com/acme/moxi@" + "a" * 40, "warn"),
    ("git+https://github.com/acme/moxi@main", "ok"),
    ("git+https://github.com/acme/moxi@v1.2.3", "ok"),
    ("", "ok"),
])
def test_the_session_guards_row_warns_on_a_commit(monkeypatch, install_from, state):
    from moxi_cloud import script

    write_config("cloud", f'install_from = "{install_from}"\n'
                          "[session_guards]\nenabled = true\n")
    made(monkeypatch, script.Script(text="#", carried=carried("turns.removal")))
    row = doctor.session_guards_row()
    assert row.state == state
    if state == "warn":
        ref = install_from.rpartition("@")[2]
        assert row.detail.endswith(f"; install_from ends in the commit {ref}, so sessions "
                                   "stay on that Moxi whatever is fixed later")
        assert row.detail.startswith("the script carries 2 guards")


def test_the_session_guards_row_fails_with_the_refusal_and_never_raises(monkeypatch):
    from moxi_cloud import script

    write_config("cloud", "[session_guards]\nenabled = true\n")
    made(monkeypatch, script.Script(
        refused="session_guards.enabled is on, and your guards can't go into a cloud "
                "session whole:\n  a: one\n  b: two", refused_for_guards=True))
    row = doctor.session_guards_row()
    assert row.state == "fail"
    assert row.detail == ("the script would be refused: session_guards.enabled is on, and "
                          "your guards can't go into a cloud session whole: a: one b: two")
    assert row.fix == "moxi config set cloud session_guards.enabled false"
    made(monkeypatch, RuntimeError("boom"))
    row = doctor.session_guards_row()
    assert row.state == "warn" and "RuntimeError: boom" in row.detail


@pytest.mark.parametrize("for_guards", [True, False])
def test_the_session_guards_row_fails_with_guards_that_could_be_carried(monkeypatch,
                                                                        for_guards):
    # A text too large for the box, and one refused for something that isn't the guards'.
    from moxi_cloud import script

    write_config("cloud", "[session_guards]\nenabled = true\n")
    made(monkeypatch, script.Script(refused="too large" if for_guards else
                                    "loadout_repo is not set",
                                    carried=carried("turns.removal"),
                                    refused_for_guards=for_guards))
    row = doctor.session_guards_row()
    assert row.state == "fail"
    assert row.detail.startswith("the script would be refused: ")
    assert row.fix == ("moxi config set cloud session_guards.enabled false" if for_guards
                       else "fix that, then print and paste moxi cloud script again")


def test_the_session_guards_row_with_a_real_refusal(monkeypatch):
    write_config("cloud", "[session_guards]\nenabled = true\n")
    real = modules.load
    monkeypatch.setattr(modules, "load", lambda name, *, interface=None: (
        modules.Found(name="turns", state=modules.ABSENT, reason="not installed")
        if name == "turns" else real(name, interface=interface)))
    row = doctor.session_guards_row()
    assert row.state == "fail" and "turns is not installed" in row.detail


# -- the trigger gate --------------------------------------------------------------------------

def gate_config(*, round_on=False, setup_on=False, more=""):
    write_config("cloud", f"{more}[triggers_guard]\nround = {str(round_on).lower()}\n"
                          f"setup = {str(setup_on).lower()}\n")


def stand_ins(monkeypatch, *, turns=True, rounds_why=""):
    """turns present or not, and rounds' stage reader there or missing with `rounds_why`."""
    from moxi_cloud import gate

    real = modules.available
    monkeypatch.setattr(modules, "available",
                        lambda name: turns if name == "turns" else real(name))
    monkeypatch.setattr(gate, "stage_reader", lambda: (
        (None, rounds_why) if rounds_why else (lambda round_name, stage: {}, "")))


def test_the_gate_is_off_with_both_switches_off(monkeypatch):
    stand_ins(monkeypatch, turns=False, rounds_why="rounds is not installed")
    gate_config()
    row = doctor.trigger_gate_row()
    assert row.state == "off" and "no cloud task is judged" in row.detail
    assert row.needs is None


@pytest.mark.parametrize(("switch", "turns", "rounds_why", "words", "fix"), [
    ({"round_on": True}, False, "", "turns is not installed", "moxi install turns"),
    ({"setup_on": True}, False, "", "turns is not installed", "moxi install turns"),
    ({"round_on": True}, True, "rounds is not installed",
     "rounds is not installed, so every cloud build is refused", "moxi install rounds"),
    ({"round_on": True}, True, "rounds can't be loaded at interface 5: too old",
     "interface 5: too old", "triggers_guard.round false"),
])
def test_a_switch_on_without_what_it_needs_fails(monkeypatch, switch, turns, rounds_why,
                                                 words, fix):
    stand_ins(monkeypatch, turns=turns, rounds_why=rounds_why)
    gate_config(**switch)
    row = doctor.trigger_gate_row()
    assert row.state == "fail" and words in row.detail and fix in row.fix


def test_the_setup_half_alone_needs_no_rounds(monkeypatch):
    stand_ins(monkeypatch, rounds_why="rounds is not installed")
    gate_config(setup_on=True)
    row = doctor.trigger_gate_row()
    assert row.state == "ok" and row.detail == "triggers_guard.setup on"


def test_the_gate_on_with_what_it_needs(monkeypatch):
    stand_ins(monkeypatch)
    gate_config(round_on=True, setup_on=True)
    row = doctor.trigger_gate_row()
    assert row.state == "ok"
    assert row.detail.startswith("triggers_guard.round and triggers_guard.setup on")


def test_the_setup_checks_are_off_with_the_switch(monkeypatch):
    gate_config()
    row = doctor.trigger_setup_row()
    assert row.state == "off" and "triggers_guard.setup true" in row.fix


@pytest.mark.parametrize(("more", "words", "fix"), [
    ('environment = "env_01"\n', "loadout_repo is not set", "loadout_repo <owner>/<name>"),
    ('loadout_repo = "acme/loadout"\n', "environment is not set",
     "environment env_<id>"),
    ('loadout_repo = "acme/loadout"\nenvironment = "default"\n',
     "environment is 'default', not an env_ id", "environment env_<id>"),
])
def test_a_setup_check_off_for_its_setting_warns(more, words, fix):
    gate_config(setup_on=True, more=more)
    row = doctor.trigger_setup_row()
    assert row.state == "warn" and words in row.detail and fix in row.fix


def test_both_setup_checks_off_name_both_fixes():
    gate_config(setup_on=True)
    row = doctor.trigger_setup_row()
    assert row.state == "warn" and "loadout_repo" in row.fix and "env_<id>" in row.fix


def test_the_setup_checks_on():
    gate_config(setup_on=True, more='loadout_repo = "acme/loadout"\n'
                                   'environment = "env_01"\n')
    row = doctor.trigger_setup_row()
    assert row.state == "ok" and "acme/loadout" in row.detail


# -- the rows --------------------------------------------------------------------------------

def test_the_rows_in_order(tmp_path, monkeypatch):
    (tmp_path / "empty").mkdir()
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    assert [row.name for row in doctor.rows()] == [
        "settings and repos", "loadout folder", "loadout push", "notes", "memory export",
        "terminal start", "install_from", "session guards", "trigger gate",
        "trigger setup checks", "trigger ledger", "trigger ledger drops"]


@pytest.mark.parametrize("warns", [True, False])
def test_the_notes_watcher_row_warns_by_the_lines_marks_not_their_words(monkeypatch, warns):
    monkeypatch.setattr("moxi_cloud.watch.report", lambda: [
        watch.Said("notes watcher: off, held, refused"),
        watch.Said("all well", warns=warns)])
    row = doctor.notes_watcher_row()
    assert row.state == ("warn" if warns else "ok")
    assert row.detail == "notes watcher: off, held, refused; all well"


def test_the_notes_watcher_row_is_there_in_a_cloud_session_alone(monkeypatch):
    assert "notes watcher" not in [row.name for row in doctor.rows()]
    monkeypatch.setenv("CLAUDE_CODE_REMOTE", "true")
    assert doctor.rows()[-1].name == "notes watcher"


def test_the_announcement_names_the_rows():
    found = modules.load("cloud")
    assert found.ok and found.doctor == "moxi_cloud.doctor:rows"


# -- the trigger ledger ------------------------------------------------------------------

def test_the_ledger_row_is_off_without_turns(monkeypatch):
    monkeypatch.setattr(modules, "available", lambda name: name != "turns")
    row = doctor.trigger_ledger_row()
    assert (row.state, row.needs) == ("off", "turns")


def test_the_ledger_row_warns_when_the_row_is_not_registered(monkeypatch):
    monkeypatch.setattr(modules, "extensions", lambda group: [])
    row = doctor.trigger_ledger_row()
    assert row.state == "warn" and "moxi.turns.listeners entry named cloud" in row.detail


def test_the_ledger_row_says_what_fed_it(monkeypatch):
    from moxi_cloud import ledger

    monkeypatch.setattr(modules, "extensions",
                        lambda group: [types.SimpleNamespace(name="cloud")])
    row = doctor.trigger_ledger_row()
    assert row.state == "ok" and "no RemoteTrigger list page has fed it yet" in row.detail
    assert "list returns only the newest page" in row.detail
    ledger.record("list", {"status": 200, "json": '{"data": [{"id": "trig_1", "name": "a"}]}'})
    row = doctor.trigger_ledger_row()
    assert "holds 1 trigger, and a RemoteTrigger list page last fed it" in row.detail


def test_the_ledger_row_warns_while_its_latest_result_is_unread(monkeypatch):
    from moxi_cloud import ledger

    monkeypatch.setattr(modules, "extensions",
                        lambda group: [types.SimpleNamespace(name="cloud")])
    ledger.on_tool(types.SimpleNamespace(tool="RemoteTrigger", session_id="s", env={}))
    row = doctor.trigger_ledger_row()
    assert row.state == "warn" and "newest RemoteTrigger line is unread" in row.detail
    assert "didn't reach the row" in row.detail
    ledger.record("list", {"status": 200, "json": '{"data": []}'})
    assert doctor.trigger_ledger_row().state == "ok"


def test_the_drops_row_warns_once_a_result_was_dropped():
    from moxi_cloud import ledger

    assert doctor.trigger_drops_row().state == "ok"
    for _ in range(2):
        ledger.on_tool(types.SimpleNamespace(tool="RemoteTrigger", session_id="s",
                                             env={}, tool_io_dropped=True))
    row = doctor.trigger_drops_row()
    assert row.state == "warn" and row.detail.startswith("2 RemoteTrigger results passed")
