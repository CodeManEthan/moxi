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
from moxi.terminal import pasted_line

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


def parts(row, problem, words, command=None):
    """`row` gives its remedy in parts: `problem`, the whole `words` and the `command`."""
    assert row.problem == problem
    assert row.fix_words == words
    assert row.fix_command == (None if command is None else pasted_line(command))
    assert row.fix == (words if command is None else f"{words}. Run: {pasted_line(command)}")


def ready_made(row, problem, fix):
    """`row` hands a fix it didn't write on whole, beside its own `problem`."""
    assert row.problem == problem and row.fix == fix
    assert row.fix_words is None and row.fix_command is None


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
    from moxi.config import ConfigError

    from moxi_cloud import settings

    write_config("cloud", "cli_wait_s = 0\n")
    row = doctor.settings_row()
    assert row.state == "fail" and "cli_wait_s" in row.detail
    with pytest.raises(ConfigError) as refused:
        settings.read()
    ready_made(row, "Cloud's settings cannot be read", refused.value.fix)


def test_a_repos_row_refused_by_hand():
    path = Layout("cloud").config_dir() / "repos.toml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('["acme/api"]\nmemory_repo = "not a repo"\n')
    row = doctor.settings_row()
    assert row.state == "fail" and row.detail.startswith("repos rows refused: acme/api ")
    parts(row, "A row of cloud's repos setting is refused",
          "Correct the refused row with moxi config set cloud repos.<owner>/<name> "
          "'{ ... }', or remove it with moxi config unset cloud repos.<owner>/<name>")
    path.write_text('["acme/api"]\nmemory_repo = "not a repo"\n'
                    '["acme/web"]\nmemory_repo = "nor this"\n')
    row = doctor.settings_row()
    assert row.state == "fail" and "acme/web" in row.detail
    parts(row, "Some rows of cloud's repos setting are refused",
          "Correct each refused row with moxi config set cloud repos.<owner>/<name> "
          "'{ ... }', or remove it with moxi config unset cloud repos.<owner>/<name>")


def test_a_settings_error_without_a_fix_sends_you_to_the_settings():
    row = doctor._unread("install_from", "fail", "broken", ValueError("no fix"),
                         "Cloud's settings cannot be read")
    parts(row, "Cloud's settings cannot be read", "See cloud's settings and what each holds",
          ["moxi", "config", "cloud"])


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
    parts(row, "The loadout folder has no remote for the loadout repo, so your changes do "
               "not reach sessions",
          "Add the loadout repo as the folder's remote origin, or under another name if "
          "origin is taken",
          ["git", "-C", row.detail.removesuffix(" has no remote for acme/loadout"), "remote",
           "add", "origin", "https://github.com/acme/loadout.git"])


def test_loadout_dir_outside_git(tmp_path):
    (tmp_path / "plain").mkdir()
    config.set_value("loadout", "source", str(tmp_path / "plain"), by="test")
    write_config("cloud", 'loadout_repo = "acme/loadout"\n')
    row = doctor.loadout_dir_row()
    assert row.state == "warn" and "is in no git work tree" in row.detail
    parts(row, "The loadout folder is not in a git clone, so a session cannot get it from "
               "GitHub", "Make the loadout folder a clone of acme/loadout")


def test_loadout_dir_without_loadout_repo():
    row = doctor.loadout_dir_row()
    assert row.state == "warn" and row.detail.startswith("loadout_repo is not set")
    parts(row, "No loadout repo is set, so a session gets no skills or global instructions",
          "Name the GitHub repo that holds your loadout folder with moxi config set cloud "
          "loadout_repo <owner>/<name>")


def test_loadout_dir_without_loadouts_source(monkeypatch):
    from moxi_cloud import script

    write_config("cloud", 'loadout_repo = "acme/loadout"\n')
    monkeypatch.setattr(script, "loadout_source", lambda: "")
    row = doctor.loadout_dir_row()
    assert (row.state, row.detail) == ("warn", "loadout's source is not set")
    parts(row, "Loadout's source setting is empty, so cloud cannot check the loadout folder",
          "Name your loadout folder with moxi config set loadout source <folder>")


def test_loadout_dir_when_loadout_does_not_load(monkeypatch):
    from moxi_cloud import script

    def gone():
        raise LookupError("loadout is broken: no module")

    write_config("cloud", 'loadout_repo = "acme/loadout"\n')
    monkeypatch.setattr(script, "loadout_source", gone)
    row = doctor.loadout_dir_row()
    assert row.detail == "loadout's settings can't be read: loadout is broken: no module"
    parts(row, "Loadout's settings cannot be read, so the loadout folder is not checked",
          "See why loadout cannot be read", ["moxi", "doctor", "loadout"])


def test_loadout_dir_when_cloud_settings_do_not_read():
    write_config("cloud", "cli_wait_s = 0\n")
    row = doctor.loadout_dir_row()
    assert row.state == "warn" and row.detail.startswith("not checked: cloud's settings")
    assert row.problem == ("Cloud's settings cannot be read, so the loadout folder is not "
                           "checked")
    assert row.fix and row.fix_words is None and row.fix_command is None


# -- loadout push ----------------------------------------------------------------------------

def test_loadout_push_off_is_a_warning_naming_the_install_line(monkeypatch):
    push_state_stub(monkeypatch, types.SimpleNamespace(
        enabled=False, why="the push needs repo and secrets, and secrets is not installed",
        fix="moxi install loadout --with secrets"))
    row = doctor.loadout_push_row()
    assert row.state == "warn"
    ready_made(row, "The loadout push is off, so the folder reaches GitHub only by your own "
                    "push, unscanned", "moxi install loadout --with secrets")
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
    ready_made(row, "The last push of the loadout folder was refused",
               "rewrite the commits that hold them, then moxi loadout push")


def test_loadout_push_off_without_a_fix_of_loadouts(monkeypatch):
    push_state_stub(monkeypatch, types.SimpleNamespace(enabled=False, why="off", fix=None))
    row = doctor.loadout_push_row()
    assert row.state == "warn"
    parts(row, "The loadout push is off, so the folder reaches GitHub only by your own push, "
               "unscanned", "Install loadout with repo and secrets, which turns its push on",
          ["moxi", "install", "loadout", "--with", "repo,secrets"])


@pytest.mark.parametrize("fix", [None, "pull first"])
def test_a_failed_last_push(monkeypatch, fix):
    last = types.SimpleNamespace(status="failed", fix=fix, line=lambda: "failed: no route",
                                 next_step=lambda: None)
    push_state_stub(monkeypatch, types.SimpleNamespace(
        enabled=True, last=last, line=lambda: "1 commit ahead of origin main"))
    row = doctor.loadout_push_row()
    assert (row.state, row.detail) == ("warn", "1 commit ahead of origin main; failed: no "
                                               "route")
    if fix:
        ready_made(row, "The last push of the loadout folder did not succeed", fix)
    else:
        parts(row, "The last push of the loadout folder did not succeed", "Try the push again",
              ["moxi", "loadout", "push"])


def test_loadout_push_when_loadout_does_not_load_or_its_state_raises(monkeypatch):
    real = modules.load
    monkeypatch.setattr(modules, "load", lambda name, **kw: types.SimpleNamespace(
        ok=False, api=None, reason="broken") if name == "loadout" else real(name, **kw))
    row = doctor.loadout_push_row()
    assert (row.state, row.detail) == ("warn", "loadout can't be loaded: broken")
    parts(row, "Loadout cannot be loaded, so the loadout push is not checked",
          "See why loadout will not load", ["moxi", "doctor", "loadout"])

    def boom(**kw):
        raise RuntimeError("boom")

    stub = types.SimpleNamespace(ok=True, reason="", api=types.SimpleNamespace(push_state=boom))
    monkeypatch.setattr(modules, "load", lambda name, **kw: stub if name == "loadout"
                        else real(name, **kw))
    row = doctor.loadout_push_row()
    assert (row.state, row.detail) == ("warn", "loadout's push state can't be read: boom")
    parts(row, "Loadout could not read whether the loadout folder can be pushed",
          "See what loadout's own rows say", ["moxi", "doctor", "loadout"])


def test_loadout_push_through_the_real_interface():
    row = doctor.loadout_push_row()
    assert row.name == "loadout push" and row.state in ("ok", "warn")


# -- notes -----------------------------------------------------------------------------------

def test_notes_is_an_information_row():
    row = doctor.notes_row()
    assert row.name == "notes"
    assert "no export rows" in row.detail or "exported" in row.detail


def notes_exports(monkeypatch, *problems):
    """notes at interface 2 with one export per problem, None for a sound one."""
    from moxi_cloud import noteslink

    exports = [types.SimpleNamespace(name=f"e{n}", repo="acme/notes", url=None, made=None,
                                     problem=problem) for n, problem in enumerate(problems)]
    api = types.SimpleNamespace(exports=lambda: exports)
    monkeypatch.setattr(noteslink, "notes_available", lambda: (api, "present", ""))


EXPORT_WORDS = "Mend each export the detail names, as notes' own rows say"
MODULES_WORDS = ("Take notes off cloud's modules setting, so a session gets notes by the "
                 "exports alone")
TOKEN_WORDS = ("Take the token out of cloud's env setting and out of the cloud "
               "environment's variables")


def test_the_notes_row_warns_of_an_export_that_cant_be_used(monkeypatch):
    notes_exports(monkeypatch, "its folder is gone", None)
    row = doctor.notes_row()
    assert row.state == "warn" and "e0: its folder is gone" in row.detail
    parts(row, "A notes export cannot be used, so a session does not get its notes",
          EXPORT_WORDS, ["moxi", "doctor", "notes"])
    notes_exports(monkeypatch, "its folder is gone", "no repo")
    parts(doctor.notes_row(), "Some notes exports cannot be used, so a session does not get "
                              "their notes", EXPORT_WORDS, ["moxi", "doctor", "notes"])


def test_the_notes_row_warns_of_notes_in_the_modules_and_a_token(monkeypatch):
    notes_exports(monkeypatch, None)
    write_config("cloud", 'modules = ["loadout", "notes"]\n')
    row = doctor.notes_row()
    assert row.state == "warn" and "modules lists notes" in row.detail
    parts(row, "Cloud's modules setting lists notes, so notes written in a session are lost "
               "with it", MODULES_WORDS)
    write_config("cloud", '[env]\nGH_TOKEN = "x"\n')
    row = doctor.notes_row()
    assert row.state == "warn" and "env sets a GitHub token" in row.detail
    parts(row, "Cloud's env setting holds a GitHub token, which widens what a session can "
               "reach", TOKEN_WORDS)


def test_the_notes_row_names_every_fault_it_finds(monkeypatch):
    notes_exports(monkeypatch, "its folder is gone")
    write_config("cloud", 'modules = ["loadout", "notes"]\n[env]\nGITHUB_TOKEN = "x"\n')
    row = doctor.notes_row()
    assert row.state == "warn"
    assert row.detail.endswith("e0: its folder is gone; modules lists notes: its notes repo "
                               "in the VM is lost with the VM; env sets a GitHub token, "
                               "which widens what a session can reach")
    parts(row, "More than one thing about notes in cloud sessions needs you",
          f"{EXPORT_WORDS}. {MODULES_WORDS}. {TOKEN_WORDS}", ["moxi", "doctor", "notes"])
    notes_exports(monkeypatch, None)
    parts(doctor.notes_row(), "More than one thing about notes in cloud sessions needs you",
          f"{MODULES_WORDS}. {TOKEN_WORDS}")


def test_the_notes_row_when_the_exports_dont_read(monkeypatch):
    from moxi_cloud import noteslink

    def boom():
        raise RuntimeError("boom")

    api = types.SimpleNamespace(exports=boom)
    monkeypatch.setattr(noteslink, "notes_available", lambda: (api, "present", ""))
    row = doctor.notes_row()
    assert (row.state, row.detail) == ("warn", "notes' exports can't be read: boom")
    parts(row, "Notes' exports cannot be read, so what a session gets of them is not checked",
          "See what notes' own rows say", ["moxi", "doctor", "notes"])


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
    one_repo_words = ("Clone the repo if needed, then name that project's folder and its clone "
                      "in memory's export.dirs setting")
    parts(row, "A project's memory repo has no export folder, so its sessions get no past "
               "sessions", one_repo_words)
    config.change_table("cloud", "repos.acme/app", "set",
                        '{ memory_repo = "acme/app-memory" }', by="test")
    parts(doctor.memory_export_row(),
          "Some projects' memory repos have no export folder, so their sessions get no past "
          "sessions",
          "Clone each repo if needed, then name each project's folder and its clone in "
          "memory's export.dirs setting")
    config.change_table("cloud", "repos.acme/app", "unset", by="test")
    clone_of(tmp_path / "exports" / "web", "git@github.com:acme/web-memory.git")
    parts(doctor.memory_export_row(), row.problem, one_repo_words)
    write_config("memory", f'[export.dirs]\n"{tmp_path / "api"}" = "{api_out}"\n'
                           f'"{tmp_path / "web"}" = "{tmp_path / "exports" / "web"}"\n')
    row = doctor.memory_export_row()
    assert row.state == "ok"
    assert row.detail == (f"acme/api-memory in {api_out}; acme/web-memory in "
                          f"{tmp_path / 'exports' / 'web'}")


@pytest.mark.skipif(os.name == "nt", reason="the doctor's memory export row is off on Windows")
def test_memory_export_when_memorys_settings_dont_read(monkeypatch):
    monkeypatch.setattr(modules, "available", lambda name: True)
    config.change_table("cloud", "repos.acme/api", "set",
                        '{ memory_repo = "acme/api-memory" }', by="test")

    def gone():
        raise LookupError("memory is broken: no module")

    monkeypatch.setattr(doctor, "_export_dirs", gone)
    row = doctor.memory_export_row()
    assert row.detail == "memory's settings can't be read: memory is broken: no module"
    parts(row, "Memory's settings cannot be read, so its exports are not checked",
          "See why memory cannot be read", ["moxi", "doctor", "memory"])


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
    parts(row, "Claude Code is not on PATH, so a cloud session starts from here only by its "
               "link", "Install Claude Code, or start sessions by their link")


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
    parts(row, "Claude Code is not signed in, so a cloud session starts from here only by its "
               "link", "Run claude and sign in")


@POSIX_ONLY
def test_terminal_start_bounds_claude_auth_status(tmp_path, monkeypatch):
    stand_in_claude(tmp_path, monkeypatch, "time.sleep(30)\n")
    monkeypatch.setattr(doctor, "AUTH_TIMEOUT_S", 1.0)
    row = doctor.terminal_start_row()
    assert row.state == "warn" and row.detail.startswith(
        "claude auth status did not answer in 1 s")
    parts(row, "Claude Code did not say whether it is signed in, so a session starts only by "
               "its link", "Check that claude runs here and is signed in")


def test_terminal_start_when_claude_auth_status_cannot_run(tmp_path, monkeypatch):
    claude = str(tmp_path / "bin" / "claude")
    monkeypatch.setattr(doctor.shutil, "which", {"claude": claude}.get)
    asked = []

    def refuse(argv, **kwargs):
        asked.append(argv)
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(proc, "run", refuse)
    row = doctor.terminal_start_row()
    assert asked == [[claude, "auth", "status"]]
    assert row.state == "warn" and row.detail.startswith("claude auth status could not run: ")
    parts(row, "Claude Code did not say whether it is signed in, so a session starts only by "
               "its link", "Check that claude runs here and is signed in")


@POSIX_ONLY
def test_terminal_start_without_a_private_terminal(tmp_path, monkeypatch):
    stand_in_claude(tmp_path, monkeypatch)
    monkeypatch.setattr(proc, "terminal_here", lambda: "this Windows has no pseudo-console "
                                                       "(Windows 10 1809 or later has one)")
    row = doctor.terminal_start_row()
    assert row.state == "warn" and row.detail.endswith(
        "so start --cli runs only from your own terminal here")
    parts(row, "Moxi cannot open a private terminal here, so a terminal start runs only in "
               "your own terminal", "Run moxi cloud start --cli from your own terminal")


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
    if state == "fail":
        parts(row, "Where sessions install Moxi from is not a git URL they can use",
              "Set a git URL with moxi config set cloud install_from "
              "git+https://github.com/<owner>/<repo>@<ref>, or empty it so sessions install "
              "released versions")
    else:
        assert row.problem is None


def test_install_from_when_the_settings_dont_read():
    write_config("cloud", "install_from = 3\n")
    row = doctor.install_from_row()
    assert row.state == "fail" and row.problem == "Cloud's settings cannot be read"
    assert row.fix and row.fix_words is None and row.fix_command is None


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
        parts(row, "Sessions install Moxi at a fixed commit, so they get no fix made after it",
              "Empty install_from so sessions install released versions, or name a branch "
              "in it, then print and paste moxi cloud script again",
              ["moxi", "config", "unset", "cloud", "install_from"])


GUARDS_OFF = ("Turn the session guards off, which leaves cloud sessions without your "
              "guards, or mend what the detail names")
OFF = ["moxi", "config", "set", "cloud", "session_guards.enabled", "false"]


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
    parts(row, "The setup script would be refused for the guards it would carry", GUARDS_OFF,
          OFF)
    made(monkeypatch, RuntimeError("boom"))
    row = doctor.session_guards_row()
    assert row.state == "warn" and "RuntimeError: boom" in row.detail
    parts(row, "Cloud could not make the setup script, so the guards it carries are not "
               "checked", "Mend what the error in the detail names, then print and paste "
                          "moxi cloud script again")


def test_the_session_guards_row_when_the_settings_dont_read():
    write_config("cloud", "cli_wait_s = 0\n")
    row = doctor.session_guards_row()
    assert row.state == "warn" and row.detail.startswith("not checked: cloud's settings")
    assert row.problem == ("Cloud's settings cannot be read, so the session guards are not "
                           "checked")
    assert row.fix and row.fix_words is None and row.fix_command is None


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
    if for_guards:
        parts(row, "The setup script would be refused for the guards it would carry",
              GUARDS_OFF, OFF)
    else:
        parts(row, "The setup script would be refused, so it cannot be printed for a new "
                   "session",
              "Mend what the detail names, then print and paste moxi cloud script again")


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


def stand_ins(monkeypatch, *, turns=True, rounds_why="", rounds=True):
    """turns present or not, rounds installed or not, and rounds' stage reader there or
    missing with `rounds_why`."""
    from moxi_cloud import gate

    real = modules.available
    monkeypatch.setattr(modules, "available", lambda name: turns if name == "turns"
                        else rounds if name == "rounds" else real(name))
    monkeypatch.setattr(gate, "stage_reader", lambda: (
        (None, rounds_why) if rounds_why else (lambda round_name, stage: {}, "")))


def test_the_gate_is_off_with_both_switches_off(monkeypatch):
    stand_ins(monkeypatch, turns=False, rounds_why="rounds is not installed")
    gate_config()
    row = doctor.trigger_gate_row()
    assert row.state == "off" and "no cloud task is judged" in row.detail
    assert row.needs is None


ROUND_OFF = ("or turn the round check off with moxi config set cloud triggers_guard.round "
             "false, which removes that guard")
TURNS = ("Turns is not installed, so the trigger gate does not run",
         "Install turns, which runs the gate", ["moxi", "install", "turns"])
ROUNDS = ("Rounds is not installed, so the trigger gate refuses every cloud build",
          f"Install rounds, {ROUND_OFF}", ["moxi", "install", "rounds"])
UNLOADED = ("The trigger gate cannot load rounds, so it refuses every cloud build",
            f"See why rounds will not load, {ROUND_OFF}", ["moxi", "doctor", "rounds"])


@pytest.mark.parametrize(("switch", "turns", "rounds_why", "words", "said"), [
    ({"round_on": True}, False, "", "turns is not installed", TURNS),
    ({"setup_on": True}, False, "", "turns is not installed", TURNS),
    ({"round_on": True}, True, "rounds is not installed",
     "rounds is not installed, so every cloud build is refused", ROUNDS),
    ({"round_on": True}, True, "rounds can't be loaded at interface 5: too old",
     "interface 5: too old", UNLOADED),
])
def test_a_switch_on_without_what_it_needs_fails(monkeypatch, switch, turns, rounds_why,
                                                 words, said):
    stand_ins(monkeypatch, turns=turns, rounds_why=rounds_why,
              rounds=rounds_why != "rounds is not installed")
    gate_config(**switch)
    row = doctor.trigger_gate_row()
    assert row.state == "fail" and words in row.detail
    parts(row, *said)


def test_the_gate_without_turns_or_rounds_names_both(monkeypatch):
    stand_ins(monkeypatch, turns=False, rounds_why="rounds is not installed", rounds=False)
    gate_config(round_on=True)
    row = doctor.trigger_gate_row()
    assert row.state == "fail" and row.detail == (
        "triggers_guard.round on; turns is not installed, so the guard doesn't run; rounds is "
        "not installed, so every cloud build is refused")
    parts(row, "The trigger gate lacks modules it needs, so it does not work as set",
          "Install turns, which runs the gate. Install rounds with moxi install rounds, "
          f"{ROUND_OFF}", ["moxi", "install", "turns"])
    stand_ins(monkeypatch, turns=False, rounds_why="rounds can't be loaded at interface 5")
    parts(doctor.trigger_gate_row(),
          "The trigger gate lacks modules it needs, so it does not work as set",
          "Install turns, which runs the gate. See why rounds will not load with moxi doctor "
          f"rounds, {ROUND_OFF}", ["moxi", "install", "turns"])


@pytest.mark.parametrize("row_of", ["trigger_gate_row", "trigger_setup_row"])
def test_the_trigger_rows_when_the_settings_dont_read(row_of):
    write_config("cloud", "cli_wait_s = 0\n")
    row = getattr(doctor, row_of)()
    assert row.state == "warn" and row.detail.startswith("not checked: cloud's settings")
    assert row.problem == ("Cloud's settings cannot be read, so the trigger gate is not "
                           "checked" if row_of == "trigger_gate_row" else
                           "Cloud's settings cannot be read, so the trigger setup checks "
                           "are not checked")
    assert row.fix and row.fix_words is None and row.fix_command is None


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


LOADOUT_CHECK = ("Name the loadout repo with moxi config set cloud loadout_repo "
                 "<owner>/<name>, which turns the check on")
ENV_CHECK = ("Set the environment's id with moxi config set cloud environment env_<id>, "
             "which turns the check on")


@pytest.mark.parametrize(("more", "words", "problem", "fix"), [
    ('environment = "env_01"\n', "loadout_repo is not set",
     "The trigger loadout check is off, because no loadout repo is set", LOADOUT_CHECK),
    ('loadout_repo = "acme/loadout"\n', "environment is not set",
     "The trigger environment check is off, because no environment id is set", ENV_CHECK),
    ('loadout_repo = "acme/loadout"\nenvironment = "default"\n',
     "environment is 'default', not an env_ id",
     "The trigger environment check is off, because the environment is not an id", ENV_CHECK),
])
def test_a_setup_check_off_for_its_setting_warns(more, words, problem, fix):
    gate_config(setup_on=True, more=more)
    row = doctor.trigger_setup_row()
    assert row.state == "warn" and words in row.detail
    parts(row, problem, fix)


def test_both_setup_checks_off_name_both_fixes():
    gate_config(setup_on=True)
    row = doctor.trigger_setup_row()
    assert row.state == "warn"
    parts(row, "Both trigger setup checks are off, because their settings are not set as they "
               "need", f"{LOADOUT_CHECK}. {ENV_CHECK}")


def test_the_setup_checks_on():
    gate_config(setup_on=True, more='loadout_repo = "acme/loadout"\n'
                                   'environment = "env_01"\n')
    row = doctor.trigger_setup_row()
    assert row.state == "ok" and "acme/loadout" in row.detail


# -- the trigger ledger --------------------------------------------------------------------------

def ledger_found(monkeypatch, **fields):
    from moxi_cloud import ledger

    found = types.SimpleNamespace(**{"triggers": {}, "last_list": None, "latest_unread": None,
                                     "dropped": 0, "last_dropped": None, **fields})
    monkeypatch.setattr(ledger, "read", lambda: found)


def test_the_ledger_row_warns_while_its_row_is_not_registered(monkeypatch):
    real = modules.available
    monkeypatch.setattr(modules, "available", lambda name: name == "turns" or real(name))
    monkeypatch.setattr(modules, "extensions", lambda group: [])
    row = doctor.trigger_ledger_row()
    assert row.state == "warn" and row.detail.startswith("cloud's after-tool row is not "
                                                         "registered with turns")
    parts(row, "Cloud's after-tool row is not registered with turns, so the trigger ledger "
               "gets nothing", "Install cloud again, which registers the row",
          ["moxi", "install", "cloud"])


def test_the_ledger_row_warns_of_an_unread_newest_line(monkeypatch):
    real = modules.available
    monkeypatch.setattr(modules, "available", lambda name: name == "turns" or real(name))
    monkeypatch.setattr(modules, "extensions",
                        lambda group: [types.SimpleNamespace(name="cloud")])
    ledger_found(monkeypatch, latest_unread="no result")
    row = doctor.trigger_ledger_row()
    assert row.state == "warn" and row.detail.startswith(
        "the trigger ledger's newest RemoteTrigger line is unread: no result; the ledger "
        "holds 0 triggers")
    parts(row, "The trigger ledger could not read the newest trigger result, so it may be "
               "out of date",
          "Run RemoteTrigger list again in a session, and if its input and result still do "
          "not reach the row, install turns again with moxi install turns")


@pytest.mark.parametrize(("dropped", "problem"), [
    (1, "A trigger list result was too large for turns, so the ledger lacks its triggers"),
    (3, "Some trigger list results were too large for turns, so the ledger lacks their "
        "triggers"),
])
def test_the_drops_row_warns_of_what_turns_dropped(monkeypatch, dropped, problem):
    ledger_found(monkeypatch, dropped=dropped)
    row = doctor.trigger_drops_row()
    assert row.state == "warn" and row.detail.endswith("the last at an unknown time")
    parts(row, problem, "Remove the triggers you no longer need, so a list page fits in 4 MiB")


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
    if warns:
        parts(row, "The notes watcher runs, but changes to notes may not be saved, or your "
                   "own pushes may go unchecked",
              "Read each warning in the detail and mend what it names")
    else:
        assert row.problem is None


@pytest.mark.parametrize(("why", "problem", "words", "command"), [
    (watch.NOT_RUNNING, "The notes watcher is not running, so notes written here stay in "
                        "this session", "Start the notes watcher", ["moxi", "cloud", "watch"]),
    ("repo is not installed", "The notes watcher is off, so notes written here stay in this "
                              "session",
     "Install the module the detail names, then start the notes watcher again with moxi "
     "cloud watch", None),
])
def test_the_notes_watcher_row_when_the_watcher_is_off(monkeypatch, why, problem, words,
                                                       command):
    monkeypatch.setattr("moxi_cloud.watch.report", lambda: [
        watch.Said(f"notes watcher: off ({why})", warns=True, off_reason=why),
        watch.Said("session-start hook: off")])
    parts(doctor.notes_watcher_row(), problem, words, command)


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
