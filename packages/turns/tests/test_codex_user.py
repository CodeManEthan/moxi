"""turns' guards hook in the user's Codex config: where setup writes it and its trust, how
it keeps every user hook's trust through install, a rewrite and removal, the doctor's row
that asks Codex, and the host's answer that keeps a hosted call to one judge.

A user hook's trust is read by Codex's rule (the `hooks.state` entry at the group's key
against the hash of its event, handler and matcher), through the stub's `hooks/list`, and,
where a Codex program is on this machine, through that Codex's own `hooks/list`."""

from __future__ import annotations

import json
import os
import queue
import re
import shlex
import shutil
import subprocess
import sys
import threading
import time
import tomllib
from pathlib import Path

import pytest

import fake_codex
from conftest import SHELL_GUARD, write_config
from moxi import paths as core_paths
from moxi import files as core_files
from moxi import proc
from moxi_dev.testing import PROC_WAIT_S, toml_string
from moxi_turns import codex, codex_appserver, codex_hooks, codex_shell, codex_user
from moxi_turns import codex_protocol, codex_ws, guards_ping, harness_setup
from moxi_turns import protocol
from moxi_turns.codex_user import CONFIG_FILE, HOOKS_FILE
from test_codex_shell import stand_in_ping

PING = ["/opt/moxi/bin/moxi-turns-ping", "--guards-only", "--harness", "codex"]
MOVED = ["/srv/other/bin/moxi-turns-ping", "--guards-only", "--harness", "codex"]
SH = codex_shell.HookShell(codex_shell.POSIX, "/bin/sh", ("-c",))
PWSH = codex_shell.HookShell(
    codex_shell.POWERSHELL, "pwsh", ("-NoProfile", "-Command")
)
CMD = codex_shell.HookShell(codex_shell.CMD, "cmd.exe", ("/c",))
_FOUND_CODEX = shutil.which("codex")
REAL_CODEX = codex_appserver.native_program(_FOUND_CODEX) if _FOUND_CODEX else None
needs_codex = pytest.mark.skipif(REAL_CODEX is None, reason="no Codex program on PATH")
RM = "cd /tmp/x && rm -rf *"
#: A guard file of the user's own, data-only, covering Codex's patches.
PATCH_GUARD = ('[[guard]]\nname = "patch"\ndeny = "no patches"\n'
               '[guard.calls]\ncodex = ["apply_patch"]\n')


def config_dir() -> Path:
    return codex_user.codex_dir()


def config() -> dict:
    path = config_dir() / CONFIG_FILE
    return tomllib.loads(path.read_text()) if path.exists() else {}


def state() -> dict:
    return (config().get("hooks") or {}).get("state") or {}


def hooks_json() -> dict:
    return json.loads((config_dir() / HOOKS_FILE).read_text())


def user_group(command: str, matcher: str = "Bash") -> dict:
    return {"matcher": matcher, "hooks": [{"type": "command", "command": command,
                                           "timeout": 5}]}


def entry_line(path: Path, index: int, hash_value: str, **extra) -> str:
    fields = "".join(f"{k} = {json.dumps(v)}\n" for k, v in extra.items())
    return (f'[hooks.state.{toml_string(codex_user.trust_key(path, index))}]\n'
            f"trusted_hash = {json.dumps(hash_value)}\n{fields}\n")


def by_command(listed: list[dict], groups: list[dict], path: Path) -> dict[str, str]:
    """Each user command's trust status, from a `hooks/list` listing of `path`'s groups."""
    status = {h["key"]: h["trustStatus"] for h in listed}
    return {g["hooks"][0]["command"]: status.get(codex_user.trust_key(path, i))
            for i, g in enumerate(groups)}


def stub_trust() -> dict[str, str]:
    """Every `PreToolUse` command's trust by Codex's rule, from the stub's reading."""
    out = {}
    listed = {h["key"]: h["trustStatus"] for h in fake_codex.user_hooks()}
    for path, groups in _all_groups():
        for i, g in enumerate(groups):
            out[g["hooks"][0]["command"]] = listed.get(codex_user.trust_key(path, i))
    return out


def _all_groups():
    out = []
    if (config_dir() / HOOKS_FILE).exists():
        out.append((config_dir() / HOOKS_FILE,
                    hooks_json().get("hooks", {}).get("PreToolUse", [])))
    out.append((config_dir() / CONFIG_FILE, (config().get("hooks") or {}).get("PreToolUse", [])))
    return out


def hooks_list_stdio(program: str, cwd: Path, flags=()) -> list[dict]:
    """`hooks/list` through an app-server's cross-platform standard input protocol."""
    proc = subprocess.Popen(
        [program, "app-server", *flags], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    answers: queue.Queue[dict] = queue.Queue()

    def read_answers():
        for line in proc.stdout:
            try:
                answers.put(json.loads(line))
            except ValueError:
                continue

    threading.Thread(target=read_answers, daemon=True).start()
    deadline = time.monotonic() + 60

    def send(frame):
        proc.stdin.write(json.dumps(frame) + "\n")
        proc.stdin.flush()

    def answer(rid):
        while True:
            left = deadline - time.monotonic()
            if left <= 0:
                pytest.fail(f"Codex did not answer request {rid} within 60 s")
            try:
                item = answers.get(timeout=left)
            except queue.Empty:
                pytest.fail(f"Codex did not answer request {rid} within 60 s")
            if item.get("id") != rid:
                continue
            if "error" in item:
                pytest.fail(f"Codex answered request {rid} with an error: {item['error']}")
            return item.get("result") or {}

    try:
        send(codex_protocol.request(
            1, "initialize",
            codex_protocol.initialize_params(codex_ws.CLIENT_NAME, codex_ws.CLIENT_VERSION),
        ))
        answer(1)
        send(codex_protocol.notification("initialized"))
        send(codex_protocol.request(2, "hooks/list", {"cwds": [str(cwd)]}))
        result = answer(2)
        return [hook for entry in result.get("data") or []
                for hook in entry.get("hooks") or []]
    finally:
        if proc.stdin is not None:
            proc.stdin.close()
        proc.terminate()
        try:
            proc.wait(PROC_WAIT_S)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(PROC_WAIT_S)


def real_trust(tmp_path) -> dict[str, str]:
    listed = {h["key"]: h["trustStatus"] for h in hooks_list_stdio(REAL_CODEX, tmp_path)}
    out = {}
    for path, groups in _all_groups():
        for i, g in enumerate(groups):
            out[g["hooks"][0]["command"]] = listed.get(codex_user.trust_key(path, i))
    return out


# -- where and what ------------------------------------------------------------------------


def test_codex_dir_is_codex_home_canonicalised_else_dot_codex(monkeypatch, tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    (tmp_path / "link").symlink_to(real)
    assert codex_user.codex_dir({"CODEX_HOME": str(tmp_path / "link")}) == real
    home_env = {"USERPROFILE" if core_paths._WINDOWS else "HOME": str(tmp_path)}
    assert codex_user.codex_dir(home_env) == tmp_path / ".codex"


def test_the_matcher_names_every_available_guards_codex_patterns_and_the_stand_ins():
    group = codex_user.wanted(ping=PING)
    for tool in ("Bash", "spawn_agent", "collaborationspawn_agent"):
        assert codex_hooks.selects(group["matcher"], tool), tool
    assert not codex_hooks.selects(group["matcher"], "apply_patch")
    [one] = group["hooks"]
    # Codex's timeout is above the ping's own wall, so the ping answers first.
    assert one["timeout"] > guards_ping.WAIT_S
    assert codex_user.is_ours(group)


@pytest.mark.parametrize("kind", [
    codex_shell.POWERSHELL,
    codex_shell.CMD if os.name == "nt" else codex_shell.POSIX,
])
def test_turns_group_is_found_in_each_form_it_writes(kind, tmp_path):
    suffix = ".exe" if os.name == "nt" else ""
    path = tmp_path / "it's dir ü" / f"moxi-turns-ping{suffix}"
    argv = [str(path), "--guards-only", "--harness", "codex"]
    group = {"matcher": "Bash", "hooks": [
        codex_hooks.handler(codex_shell.command_line(argv, kind), 30)
    ]}
    assert codex_user.is_ours(group)
    assert not codex_user.ping_present(group)
    path.parent.mkdir(parents=True)
    path.touch()
    assert codex_user.ping_present(group)


@pytest.mark.parametrize("kind", [
    codex_shell.POWERSHELL,
    codex_shell.CMD if os.name == "nt" else codex_shell.POSIX,
])
def test_a_users_group_that_names_the_ping_as_an_argument_is_not_turns(kind, tmp_path):
    suffix = ".exe" if os.name == "nt" else ""
    path = tmp_path / "it's dir ü" / f"moxi-turns-ping{suffix}"
    argv = ["/usr/bin/env", str(path), "--guards-only", "--harness", "codex"]
    group = {"matcher": "Bash", "hooks": [
        codex_hooks.handler(codex_shell.command_line(argv, kind), 30)
    ]}
    assert not codex_user.is_ours(group)


def test_a_change_of_shell_rewrites_turns_group_where_it_stands(monkeypatch):
    config_dir().mkdir(parents=True)
    mine = user_group("mine")
    (config_dir() / HOOKS_FILE).write_text(json.dumps({
        "hooks": {"PreToolUse": [mine]}
    }))
    monkeypatch.setattr(codex_shell, "hook_shell", lambda env=None, **kw: SH)
    codex_user.place(ping=PING)
    first = codex_user.find()
    assert first.index == 1
    assert first.group["hooks"][0]["command"] == shlex.join(PING)
    first_hash = first.hash

    monkeypatch.setattr(codex_shell, "hook_shell", lambda env=None, **kw: PWSH)
    codex_user.place(ping=PING)
    placed = codex_user.find()
    assert placed.index == 1
    assert placed.group["hooks"][0]["command"].startswith("& '")
    assert state()[placed.key]["trusted_hash"] == placed.hash
    assert placed.hash != first_hash
    groups = [group for _path, values in _all_groups() for group in values]
    assert sum(codex_user.is_ours(group) for group in groups) == 1
    assert hooks_json()["hooks"]["PreToolUse"][0] == mine


def test_a_word_the_shell_cant_carry_is_refused_at_place(monkeypatch):
    monkeypatch.setattr(codex_shell, "hook_shell", lambda env=None, **kw: CMD)
    argv = ["C:\\50%\\moxi-turns-ping.exe", "--guards-only", "--harness", "codex"]
    with pytest.raises(codex_user.CodexConfigError) as caught:
        codex_user.place(ping=argv)
    assert "50%" in str(caught.value)
    assert codex_user.find() is None
    assert not (config_dir() / HOOKS_FILE).exists()


def test_setup_names_the_word_it_cannot_place(monkeypatch, some_codex, capsys):
    monkeypatch.setattr(codex_shell, "hook_shell", lambda env=None, **kw: CMD)
    argv = ["C:\\50%\\moxi-turns-ping.exe", "--guards-only", "--harness", "codex"]
    monkeypatch.setattr(codex_user, "ping_argv", lambda: argv)
    assert harness_setup.setup() == 1
    err = capsys.readouterr().err
    assert "cannot place the Codex guards hook" in err
    assert "50%" in err


def test_a_guard_file_on_the_list_adds_its_codex_patterns(turns_env, tmp_path):
    guard = tmp_path / "patch.toml"
    guard.write_text(PATCH_GUARD)
    write_config(turns_env, f"[guards]\nrun = [{json.dumps(str(guard))}]\n")
    assert codex_hooks.selects(codex_user.wanted(ping=PING)["matcher"], "apply_patch")


# -- setup's write -------------------------------------------------------------------------


def test_with_no_user_hooks_it_writes_hooks_json_and_its_trust():
    config_dir().mkdir(parents=True)
    (config_dir() / CONFIG_FILE).write_text('model = "m"  # mine\n\n[tui]\nx = 1\n')
    codex_user.place(ping=PING)
    [group] = hooks_json()["hooks"]["PreToolUse"]
    assert group == codex_user.wanted(ping=PING)
    key = codex_user.trust_key(config_dir() / HOOKS_FILE, 0)
    assert state() == {key: {"trusted_hash": codex_user.group_hash(group)}}
    text = (config_dir() / CONFIG_FILE).read_text()
    assert text.startswith('model = "m"  # mine\n\n[tui]\nx = 1\n')
    assert stub_trust() == {codex_user.command_line(PING): "trusted"}


def test_with_user_hooks_in_config_toml_it_writes_there_after_them():
    config_dir().mkdir(parents=True)
    mine = user_group("mine")
    hash_value = codex_user.group_hash(mine)
    (config_dir() / CONFIG_FILE).write_text(
        '[[hooks.PreToolUse]]\nmatcher = "Bash"\n[[hooks.PreToolUse.hooks]]\n'
        'type = "command"\ncommand = "mine"\ntimeout = 5\n\n'
        + entry_line(config_dir() / CONFIG_FILE, 0, hash_value))
    codex_user.place(ping=PING)
    assert not (config_dir() / HOOKS_FILE).exists()
    groups = config()["hooks"]["PreToolUse"]
    assert groups[0] == mine and codex_user.is_ours(groups[1])
    assert stub_trust() == {"mine": "trusted", codex_user.command_line(PING): "trusted"}


def test_a_rewrite_with_a_new_matcher_rewrites_its_trust_where_it_stands(turns_env,
                                                                         tmp_path):
    codex_user.place(ping=PING)
    before = state()
    guard = tmp_path / "patch.toml"
    guard.write_text(PATCH_GUARD)
    write_config(turns_env, f"[guards]\nrun = [{json.dumps(str(guard))}]\n")
    codex_user.place(ping=PING)
    [group] = hooks_json()["hooks"]["PreToolUse"]
    assert codex_hooks.selects(group["matcher"], "apply_patch")
    key = codex_user.trust_key(config_dir() / HOOKS_FILE, 0)
    assert list(state()) == list(before) == [key]
    assert state()[key]["trusted_hash"] == codex_user.group_hash(group) \
        != before[key]["trusted_hash"]
    assert stub_trust() == {codex_user.command_line(PING): "trusted"}


def test_a_second_place_with_nothing_new_writes_nothing():
    codex_user.place(ping=PING)
    stamps = {p: p.stat().st_mtime_ns for p in config_dir().iterdir()}
    time.sleep(0.01)
    assert "in place" in codex_user.place(ping=PING)
    assert {p: p.stat().st_mtime_ns for p in config_dir().iterdir()} == stamps


def test_a_config_toml_that_wont_read_refuses_and_changes_nothing():
    config_dir().mkdir(parents=True)
    (config_dir() / CONFIG_FILE).write_text("[broken\n")
    with pytest.raises(codex_user.CodexConfigError):
        codex_user.place(ping=PING)
    assert (config_dir() / CONFIG_FILE).read_text() == "[broken\n"
    assert not (config_dir() / HOOKS_FILE).exists()


def test_removal_takes_its_group_and_entry_and_leaves_the_users():
    config_dir().mkdir(parents=True)
    mine = user_group("mine")
    (config_dir() / HOOKS_FILE).write_text(json.dumps({"hooks": {"PreToolUse": [mine]}}))
    (config_dir() / CONFIG_FILE).write_text(entry_line(config_dir() / HOOKS_FILE, 0,
                                                   codex_user.group_hash(mine)))
    codex_user.place(ping=PING)
    assert codex_user.remove() == [f"removed the Codex hook from {config_dir() / HOOKS_FILE}"]
    assert hooks_json() == {"hooks": {"PreToolUse": [mine]}}
    assert list(state()) == [codex_user.trust_key(config_dir() / HOOKS_FILE, 0)]
    assert codex_user.remove() == []


def test_removal_of_the_only_hook_leaves_no_hooks_file():
    codex_user.place(ping=PING)
    codex_user.remove()
    assert not (config_dir() / HOOKS_FILE).exists()
    assert "hooks" not in config()


def _user_layout(form: str):
    """Two user groups before turns' (one trusted, one untrusted), turns placed, then a
    user group after it whose entry is stale (modified)."""
    config_dir().mkdir(parents=True)
    path = config_dir() / (HOOKS_FILE if form == "json" else CONFIG_FILE)
    a, b, c = user_group("trusted-a"), user_group("untrusted-b", "Edit"), \
        user_group("modified-c", "Read")
    trust = entry_line(path, 0, codex_user.group_hash(a), enabled=True)
    if form == "json":
        (config_dir() / HOOKS_FILE).write_text(json.dumps({"hooks": {"PreToolUse": [a, b]}}))
        (config_dir() / CONFIG_FILE).write_text('model = "m"\n\n' + trust)
    else:
        (config_dir() / CONFIG_FILE).write_text(
            'model = "m"\n\n' + "".join(
                f'[[hooks.PreToolUse]]\nmatcher = "{g["matcher"]}"\n'
                f'[[hooks.PreToolUse.hooks]]\ntype = "command"\n'
                f'command = "{g["hooks"][0]["command"]}"\ntimeout = 5\n\n' for g in (a, b))
            + trust)
    codex_user.place(ping=PING)
    # The user adds a group after turns', with a stale entry of its own.
    if form == "json":
        data = hooks_json()
        data["hooks"]["PreToolUse"].append(c)
        (config_dir() / HOOKS_FILE).write_text(json.dumps(data))
    else:
        text = (config_dir() / CONFIG_FILE).read_text()
        (config_dir() / CONFIG_FILE).write_text(
            text + '\n[[hooks.PreToolUse]]\nmatcher = "Read"\n[[hooks.PreToolUse.hooks]]\n'
            'type = "command"\ncommand = "modified-c"\ntimeout = 5\n')
    with open(config_dir() / CONFIG_FILE, "a") as fh:
        fh.write("\n" + entry_line(path, 3, "sha256:stale", note="mine"))
    return path


USERS = {"trusted-a": "trusted", "untrusted-b": "untrusted", "modified-c": "modified"}


@pytest.mark.parametrize("form", ["json", "toml"])
def test_install_rewrite_and_removal_keep_every_user_hooks_trust(form, turns_env, tmp_path):
    path = _user_layout(form)
    ours = codex_user.command_line(PING)
    assert stub_trust() == {**USERS, ours: "trusted"}
    # A rewrite (a moved interpreter) rewrites turns' group where it stands.
    codex_user.place(ping=MOVED)
    moved = codex_user.command_line(MOVED)
    assert stub_trust() == {**USERS, moved: "trusted"}
    assert codex_user.find().index == 2
    codex_user.remove()
    assert stub_trust() == USERS
    # The stale entry moved down one index with its fields as they were.
    assert state()[codex_user.trust_key(path, 2)] == {"trusted_hash": "sha256:stale",
                                                      "note": "mine"}
    assert codex_user.trust_key(path, 3) not in state()
    assert config()["model"] == "m"


@needs_codex
@pytest.mark.parametrize("form", ["json", "toml"])
def test_codex_itself_reads_every_user_hooks_trust_as_before(form, tmp_path):
    _user_layout(form)
    ours = codex_user.command_line(PING)
    assert real_trust(tmp_path) == {**USERS, ours: "trusted"}
    codex_user.place(ping=MOVED)
    assert real_trust(tmp_path) == {**USERS, codex_user.command_line(MOVED): "trusted"}
    codex_user.remove()
    assert real_trust(tmp_path) == USERS


def test_a_user_group_put_ahead_gets_turns_a_new_entry_and_keeps_the_old():
    codex_user.place(ping=PING)
    data = hooks_json()
    data["hooks"]["PreToolUse"].insert(0, user_group("ahead"))
    (config_dir() / HOOKS_FILE).write_text(json.dumps(data))
    old = codex_user.trust_key(config_dir() / HOOKS_FILE, 0)
    assert stub_trust()[codex_user.command_line(PING)] == "untrusted"
    codex_user.place(ping=PING)
    assert codex_user.find().index == 1
    assert old in state() and codex_user.trust_key(config_dir() / HOOKS_FILE, 1) in state()
    assert stub_trust()[codex_user.command_line(PING)] == "trusted"


@pytest.fixture
def some_codex(monkeypatch):
    """A Codex program found here, so setup counts Codex as installed. Nothing runs it."""
    monkeypatch.setattr(codex_user, "find_program", lambda env=None: "/x/codex")


@pytest.fixture
def no_opencode(monkeypatch):
    from moxi_turns import opencode

    monkeypatch.setattr(opencode, "resolve_binary", lambda path=None: None)


def test_setup_and_teardown_place_and_remove_the_hook(some_codex, capsys):
    assert harness_setup.setup() == 0
    assert "starts the ping there" in capsys.readouterr().out
    placed = codex_user.find()
    assert placed is not None and placed.path == config_dir() / HOOKS_FILE
    assert harness_setup.teardown() == 0, capsys.readouterr()
    assert codex_user.find() is None


def test_setup_without_codex_skips_its_step_and_makes_no_config_dir(no_opencode, capsys):
    assert not config_dir().exists()
    assert harness_setup.setup() == 0
    out = capsys.readouterr().out
    assert f"turns: {codex_user.SKIPPED}" in out
    assert "moxi install turns again once Codex is installed" in codex_user.SKIPPED
    assert not config_dir().exists()


def test_a_codex_program_named_but_missing_counts_as_installed(monkeypatch):
    from moxi_turns.codex_appserver import ProgramMissing

    def missing(env=None):
        raise ProgramMissing("codex.program names /no/codex, which is not a program here")

    monkeypatch.setattr(codex_user, "find_program", missing)
    assert codex_user.installed()


def test_teardown_removes_the_hook_once_codex_is_gone(monkeypatch, capsys):
    monkeypatch.setattr(codex_user, "find_program", lambda env=None: "/x/codex")
    codex_user.place(ping=PING)
    monkeypatch.setattr(codex_user, "find_program", lambda env=None: None)
    assert not codex_user.installed()
    assert harness_setup.teardown() == 0, capsys.readouterr()
    assert codex_user.find() is None
    assert "removed the Codex hook" in capsys.readouterr().out


def test_setup_that_cannot_place_the_hook_fails(some_codex, capsys):
    config_dir().mkdir(parents=True)
    (config_dir() / CONFIG_FILE).write_text("[broken\n")
    assert harness_setup.setup() == 1
    assert "cannot place the Codex guards hook" in capsys.readouterr().err


def _no_home(monkeypatch):
    def nowhere(env=None):
        raise LookupError("nothing places the home folder")

    monkeypatch.delenv(codex_user.CODEX_HOME_ENV, raising=False)
    monkeypatch.setattr("moxi.paths.home", nowhere)


def test_with_no_home_setup_says_so_and_teardown_has_nothing_to_remove(monkeypatch,
                                                                         some_codex, capsys):
    _no_home(monkeypatch)
    assert harness_setup.setup() == 1
    err = capsys.readouterr().err
    assert "cannot place the Codex guards hook: nothing places the home folder" in err
    assert "Traceback" not in err
    assert codex_user.remove() == []


def test_teardown_that_cannot_read_the_codex_config_stops(capsys):
    codex_user.place(ping=PING)
    with open(config_dir() / CONFIG_FILE, "a") as fh:
        fh.write("[broken\n")
    assert harness_setup.teardown() == 1
    assert "--skip-teardown" in capsys.readouterr().err


def test_the_announcement_names_the_setup_and_teardown():
    from moxi_turns import module

    assert module.SETUP == "moxi_turns.harness_setup:setup"
    assert module.TEARDOWN == "moxi_turns.harness_setup:teardown"


# -- the doctor ----------------------------------------------------------------------------


@pytest.fixture
def stub_codex(monkeypatch, tmp_path):
    """The stub Codex program as the one the doctor asks."""
    program = fake_codex.install(tmp_path / "stub-bin")
    monkeypatch.setattr(codex_user, "find_program", lambda env=None: str(program))
    return program


@pytest.fixture
def here_ping(tmp_path) -> list[str]:
    """A guards-only ping command whose program is there."""
    program = tmp_path / "ping-bin" / "moxi-turns-ping"
    program.parent.mkdir(parents=True)
    program.write_text("")
    return [str(program), "--guards-only", "--harness", "codex"]


def doctor_row(**kwargs):
    return codex_user.row(cwd=config_dir().parent, **kwargs)


def test_the_run_row_passes_with_the_ping_at_a_spaced_path(some_codex, tmp_path):
    codex_user.place(ping=stand_in_ping(tmp_path))
    row = codex_user.run_row()
    assert row.state == "ok", row
    assert codex_shell.hook_shell().program in row.detail


def test_the_run_row_fails_when_the_hook_names_a_missing_program(some_codex, tmp_path):
    name = "moxi-turns-ping.exe" if os.name == "nt" else "moxi-turns-ping"
    argv = [str(tmp_path / "dir with space" / name), "--guards-only", "--harness", "codex"]
    codex_user.place(ping=argv)
    row = codex_user.run_row()
    assert row.state == "fail", row
    assert row.fix == "moxi install turns"
    assert codex_shell.hook_shell().program in row.detail
    assert "runs the call" in row.detail


def test_the_run_row_is_off_without_codex_or_without_a_group(monkeypatch):
    row = codex_user.run_row()
    assert row.state == "off"
    assert row.detail.startswith(codex_user.NOT_INSTALLED)

    monkeypatch.setattr(codex_user, "find_program", lambda env=None: "/x/codex")
    row = codex_user.run_row()
    assert row.state == "off"
    assert codex_user.ROW in row.detail

    config_dir().mkdir(parents=True)
    (config_dir() / CONFIG_FILE).write_text("[broken\n")
    row = codex_user.run_row()
    assert row.state == "off"


def test_the_run_row_follows_the_hook_row(monkeypatch):
    names = [row.name for row in codex.rows()]
    assert names.index(codex_user.RUN_ROW) == names.index(codex_user.ROW) + 1


def test_setup_fails_when_the_written_hook_doesnt_run(monkeypatch, some_codex, tmp_path,
                                                       capsys):
    name = "moxi-turns-ping.exe" if os.name == "nt" else "moxi-turns-ping"
    argv = [str(tmp_path / "dir with space" / name), "--guards-only", "--harness", "codex"]
    monkeypatch.setattr(codex_user, "ping_argv", lambda: argv)
    assert harness_setup.setup() == 1
    err = capsys.readouterr().err
    assert "is written but doesn't run" in err
    assert codex_shell.hook_shell().program in err
    assert codex_user.find() is not None


def test_setup_passes_when_the_written_hook_runs(monkeypatch, some_codex, tmp_path, capsys):
    monkeypatch.setattr(codex_user, "ping_argv", lambda: stand_in_ping(tmp_path))
    assert harness_setup.setup() == 0
    assert "starts the ping there" in capsys.readouterr().out


def test_the_row_passes_when_codex_lists_the_hook_trusted(stub_codex, here_ping):
    codex_user.place(ping=here_ping)
    row = doctor_row()
    assert row.state == "ok", row
    assert "trusted" in row.detail


def test_the_row_fails_on_a_hook_missing_from_the_files(stub_codex):
    row = doctor_row()
    assert (row.state, row.fix) == ("fail", "moxi install turns")
    assert "missing" in row.detail


def test_the_row_is_off_with_no_hook_and_no_codex():
    row = doctor_row()
    assert (row.state, row.fix) == ("off", None), row
    assert row.detail.startswith("Codex is not installed here")


@pytest.mark.parametrize("files", ["as placed", "modified", "unreadable"])
def test_a_hook_left_from_before_reads_off_while_codex_is_not_installed(files):
    codex_user.place(ping=PING)
    if files == "modified":
        data = hooks_json()
        data["hooks"]["PreToolUse"][0]["matcher"] = "Bash"
        (config_dir() / HOOKS_FILE).write_text(json.dumps(data))
    elif files == "unreadable":
        (config_dir() / HOOKS_FILE).write_text("{broken")
    row = doctor_row()
    assert (row.state, row.fix) == ("off", None), row
    assert row.detail.startswith("Codex is not installed here")
    if files != "unreadable":
        assert "from before" in row.detail and str(config_dir() / HOOKS_FILE) in row.detail


def test_the_row_fails_on_a_stale_hash_from_hooks_list(stub_codex, here_ping):
    codex_user.place(ping=here_ping)
    data = hooks_json()
    data["hooks"]["PreToolUse"][0]["hooks"][0]["timeout"] = 12
    (config_dir() / HOOKS_FILE).write_text(json.dumps(data))
    row = doctor_row()
    assert row.state == "fail" and "'modified'" in row.detail, row


def test_the_row_fails_on_a_user_group_put_ahead_from_hooks_list(stub_codex, here_ping):
    codex_user.place(ping=here_ping)
    data = hooks_json()
    data["hooks"]["PreToolUse"].insert(0, user_group("ahead"))
    (config_dir() / HOOKS_FILE).write_text(json.dumps(data))
    row = doctor_row()
    assert row.state == "fail" and "'untrusted'" in row.detail, row


def test_the_row_fails_when_codex_lists_the_hook_disabled(stub_codex, here_ping):
    codex_user.place(ping=here_ping)
    key = codex_user.trust_key(config_dir() / HOOKS_FILE, 0)
    text = (config_dir() / CONFIG_FILE).read_text()
    (config_dir() / CONFIG_FILE).write_text(text.replace(
        f'[hooks.state.{toml_string(key)}]\n',
        f'[hooks.state.{toml_string(key)}]\nenabled = false\n'))
    row = doctor_row()
    assert row.state == "fail" and "disabled" in row.detail, row
    assert "moxi install turns turns it back on" in row.detail


def test_install_turns_its_own_disabled_hook_back_on_and_no_users(stub_codex, here_ping):
    config_dir().mkdir(parents=True)
    mine = user_group("mine")
    (config_dir() / HOOKS_FILE).write_text(json.dumps({"hooks": {"PreToolUse": [mine]}}))
    (config_dir() / CONFIG_FILE).write_text(entry_line(
        config_dir() / HOOKS_FILE, 0, codex_user.group_hash(mine), enabled=False))
    codex_user.place(ping=here_ping)
    users, ours = (codex_user.trust_key(config_dir() / HOOKS_FILE, i) for i in (0, 1))
    text = (config_dir() / CONFIG_FILE).read_text()
    (config_dir() / CONFIG_FILE).write_text(text.replace(
        f'[hooks.state.{toml_string(ours)}]\n',
        f'[hooks.state.{toml_string(ours)}]\nenabled = false\n'))
    assert codex_user.files_status()[1] == codex_user.DISABLED
    assert "wrote" in codex_user.place(ping=here_ping)
    assert "enabled" not in state()[ours]
    assert state()[users]["enabled"] is False
    assert doctor_row().state == "ok"
    assert "in place" in codex_user.place(ping=here_ping)


def test_the_row_fails_on_a_hook_whose_ping_isnt_there(stub_codex):
    # A hook written by an environment that has since moved: Codex still trusts it, but
    # can't start it.
    codex_user.place(ping=PING)
    row = doctor_row()
    assert (row.state, row.fix) == ("fail", "moxi install turns"), row
    assert "isn't there" in row.detail and PING[0] in row.detail


def test_with_no_home_the_row_fails_saying_so(monkeypatch, some_codex):
    _no_home(monkeypatch)
    row = codex_user.row(cwd=Path.cwd())
    assert row.state == "fail" and "nothing places the home folder" in row.detail, row


def test_the_row_fails_on_a_matcher_that_misses_a_guard_on(turns_env, tmp_path, stub_codex,
                                                           here_ping):
    codex_user.place(ping=here_ping)
    guard = tmp_path / "patch.toml"
    guard.write_text(PATCH_GUARD)
    write_config(turns_env, f"[guards]\nrun = [{json.dumps(str(guard))}]\n")
    row = doctor_row()
    assert row.state == "fail" and "apply_patch" in row.detail, row


@pytest.mark.parametrize("how", ["never answers", "errs"])
def test_with_codex_unasked_it_warns_on_trusted_files_and_fails_on_untrusted(
        how, monkeypatch, tmp_path, here_ping):
    program = fake_codex.install(tmp_path / "stub-bin")
    monkeypatch.setattr(codex_user, "find_program", lambda env=None: str(program))
    monkeypatch.setenv("FAKE_CODEX_SILENT" if how == "never answers"
                       else "FAKE_CODEX_HOOKS_ERROR", "1")
    codex_user.place(ping=here_ping)
    row = doctor_row(timeout_s=3.0)
    assert row.state == "warn" and "could not ask Codex" in row.detail, row
    # The trust entry's hash goes stale: the files show the hook modified.
    data = hooks_json()
    data["hooks"]["PreToolUse"][0]["matcher"] = "Bash"
    (config_dir() / HOOKS_FILE).write_text(json.dumps(data))
    row = doctor_row(timeout_s=3.0)
    assert row.state == "fail" and "modified" in row.detail, row


# -- one judge per call --------------------------------------------------------------------


class _Host:
    """A host's answers to the user-level hook's question, on a real hook server. A
    `mute` host takes the question and doesn't answer it in time."""

    name = "codex"

    def __init__(self, thread: str, matcher: str | None, *, mute: bool = False):
        self.session_id = thread
        self.thread = thread
        self.matcher = matcher
        self.mute = mute

    def answers_for(self, session_id, tool):
        if self.mute:
            time.sleep(2 * codex_hooks.HOLDS_WAIT_S)
        return session_id == self.thread and codex_hooks.selects(self.matcher, tool)

    def foreign_hook(self, *a):
        pass


# -- the terminal-shell line ---------------------------------------------------------------

REMOVAL_ON = "[guards]\nremoval = true\n"
LINE = {"features": {"unified_exec_tty": False}}


@pytest.fixture
def tty_codex(monkeypatch, tmp_path):
    """The stand-in Codex as the one installed, answering `features list` from the config
    file; returns a function that makes it answer another way."""
    program = str(fake_codex.install(tmp_path / "bin"))
    monkeypatch.setattr(codex_user, "find_program", lambda env=None: program)
    config_dir().mkdir(parents=True, exist_ok=True)

    def answers(how: str) -> None:
        monkeypatch.setenv("FAKE_CODEX_TTY", how)

    answers("")
    return answers


def config_path() -> Path:
    return config_dir() / CONFIG_FILE


def shell_records() -> dict:
    path = codex_user.lock_path().with_name(codex_user.SWITCH_FILE)
    return json.loads(path.read_text()) if path.exists() else {}


def switch_row():
    row = codex_user.switch_row()
    return None if row is None else (row.state, row.detail)


def test_with_the_guard_on_it_writes_the_line_once_and_says_what_is_lost(turns_env, tty_codex):
    write_config(turns_env, REMOVAL_ON)
    said, = codex_user.follow_guard()
    assert config() == LINE
    assert "can't answer a prompt or use a terminal program from now on" in said
    assert "moxi config set turns guards.removal false, then moxi install turns" in said
    before = config_path().read_bytes()
    assert codex_user.follow_guard() == []
    assert config_path().read_bytes() == before


@pytest.mark.parametrize("text", ["", "[guards]\nno_nested_agents = true\n"])
def test_with_the_guard_off_it_asks_nothing_and_writes_nothing(turns_env, tty_codex, text,
                                                               monkeypatch):
    monkeypatch.setattr(codex_user, "ask_switch", lambda env=None: pytest.fail("asked"))
    write_config(turns_env, text)
    assert codex_user.follow_guard() == []
    assert not config_path().exists() and switch_row() is None


@pytest.mark.parametrize(("text", "is_on"), [
    (REMOVAL_ON, True), ("[guards]\nrun = ['turns.removal']\n", True),
    ("[guards]\nremoval = true\nrun = ['turns.removal']\n", True), ("", False)])
def test_the_installer_and_the_doctor_read_the_guard_by_switch_or_list(turns_env, tty_codex,
                                                                      text, is_on):
    write_config(turns_env, text)
    assert codex_user.removal_guard() == (is_on, None)
    assert (switch_row() is not None) is is_on
    assert bool(codex_user.follow_guard()) is is_on


def test_another_guard_on_the_shell_tool_writes_and_says_nothing(turns_env, tty_codex,
                                                                 monkeypatch, tmp_path,
                                                                 capsys):
    monkeypatch.setattr(codex_user, "ask_switch", lambda env=None: pytest.fail("asked"))
    guard = tmp_path / "shell.toml"
    guard.write_text(SHELL_GUARD)
    write_config(turns_env, f"[guards]\nrun = [{json.dumps(str(guard))}]\n")
    assert codex_hooks.selects(codex_user.wanted(ping=PING)["matcher"], "Bash")
    assert codex_user.removal_guard() == (False, None)
    assert codex_user.follow_guard() == []
    harness_setup.on_install("turns")
    assert capsys.readouterr().out == "" and switch_row() is None
    assert not config_path().exists() and shell_records() == {}


def test_a_turns_config_that_wont_read_changes_nothing_and_is_said(turns_env, tty_codex):
    write_config(turns_env, "[guards\n")
    said, = codex_user.follow_guard()
    assert said.startswith("left the Codex config as it is") and "not valid TOML" in said
    assert not config_path().exists()
    state_, detail = switch_row()
    assert state_ == "warn" and "turns' config can't be read" in detail


@pytest.mark.parametrize(("how", "words"), [
    ("absent", "this Codex can't turn terminal shells off"),
    ("on", "Codex still has terminal shells on"),
])
def test_a_codex_that_does_not_take_it_keeps_no_line_and_it_is_said(turns_env, tty_codex,
                                                                    how, words):
    tty_codex(how)
    write_config(turns_env, REMOVAL_ON)
    for _ in range(2):      # at every install
        said, = codex_user.follow_guard()
        assert said.startswith(codex_user.UNJUDGED) and words in said
        assert config() == {} and shell_records() == {}


def test_a_line_on_record_goes_once_this_codex_has_no_such_feature(turns_env, tty_codex):
    write_config(turns_env, REMOVAL_ON)
    codex_user.follow_guard()
    tty_codex("absent")
    assert "moxi install turns takes it out" in switch_row()[1]
    took, unjudged = codex_user.follow_guard()
    assert took.startswith("took features.unified_exec_tty = false out of")
    assert unjudged.startswith(codex_user.UNJUDGED)
    assert config() == {} and shell_records() == {}


USER_FILES = {
    "comments and a table": ("# mine\nmodel = \"x\" # keep\n\n[features]\n# why\nhooks = true\n"
                             "\n# about b\n[b]\ny = 1\n"),
    "no table": "# mine\nmodel = \"x\"\n\n[b]\n# in b\ny = 1\n",
    "an empty table": "model = \"x\"\n\n[features]\n",
    "inline": "features = { hooks = true } # mine\nmodel = \"x\"\n",
    "dotted": "features.hooks = true # mine\nmodel = \"x\"\n",
    "a table inside": "[features.sub]\nx = 1\n",
    "CRLF": "# mine\r\nmodel = \"x\"\r\n\r\n[features]\r\nhooks = true\r\n",
}


def _kept(text: str) -> list[str]:
    """The lines of a config file that must stay, in order."""
    return [line for line in text.splitlines() if line.strip()]


@pytest.mark.parametrize("name", USER_FILES)
@pytest.mark.parametrize("out", ["uninstall", "guard off"])
def test_every_setting_and_comment_stays_through_install_twice_and_out(turns_env, tty_codex,
                                                                       name, out):
    text = USER_FILES[name]
    config_path().write_bytes(text.encode())
    write_config(turns_env, REMOVAL_ON)
    codex_user.follow_guard()
    codex_user.follow_guard()
    assert config()["features"]["unified_exec_tty"] is False
    if out == "uninstall":
        took, = codex_user.take_switches()
    else:
        write_config(turns_env, "")
        assert "still in" in switch_row()[1]
        took, = codex_user.follow_guard()
    assert "took" in took and shell_records() == {}
    left = _kept(config_path().read_text())
    if name == "a table inside":    # an empty header of the same table may stay
        left = [line for line in left if line != "[features]"]
    assert left == _kept(text)


def test_a_table_turns_made_stays_once_something_else_is_in_it(turns_env, tty_codex):
    write_config(turns_env, REMOVAL_ON)
    codex_user.follow_guard()
    path = config_path()
    path.write_text(path.read_text() + "# a note\n")
    codex_user.take_switches()
    assert _kept(path.read_text()) == ["[features]", "# a note"]


@pytest.mark.parametrize("value", ["true", "false"])
def test_a_value_the_user_set_stays(turns_env, tty_codex, value):
    text = f"[features]\nunified_exec_tty = {value} # mine\n"
    config_path().write_text(text)
    write_config(turns_env, REMOVAL_ON)
    said = codex_user.follow_guard()
    assert len(said) == (1 if value == "true" else 0)
    assert all("take that line out" in line for line in said)
    write_config(turns_env, "")
    assert codex_user.follow_guard() == [] == codex_user.take_switches()
    assert config_path().read_text() == text


def test_a_config_that_does_not_parse_is_left_as_it_is(turns_env, tty_codex):
    config_path().write_text("model = [\n")
    write_config(turns_env, REMOVAL_ON)
    with pytest.raises(codex_user.CodexConfigError, match="not valid TOML"):
        codex_user.follow_guard()
    assert config_path().read_text() == "model = [\n" and shell_records() == {}
    assert switch_row()[0] == "warn"


def test_one_uninstall_takes_the_line_out_of_every_config_on_record(turns_env, tty_codex,
                                                                    monkeypatch, tmp_path):
    write_config(turns_env, REMOVAL_ON)
    homes = [tmp_path / "a", tmp_path / "b"]
    for home in homes:
        home.mkdir()
        monkeypatch.setenv("CODEX_HOME", str(home))
        codex_user.follow_guard()
    assert len(shell_records()) == 2
    monkeypatch.delenv("CODEX_HOME")
    assert len(codex_user.take_switches()) == 2
    assert [tomllib.loads((h / CONFIG_FILE).read_text()) for h in homes] == [{}, {}]
    assert shell_records() == {}


@pytest.mark.parametrize("look", ["install", "doctor"])
def test_a_line_the_user_deleted_then_wrote_themselves_is_theirs(turns_env, tty_codex, look):
    write_config(turns_env, REMOVAL_ON)
    codex_user.follow_guard()
    config_path().write_text("")
    if look == "install":
        write_config(turns_env, "")
        assert codex_user.follow_guard() == []
    else:
        assert switch_row()[0] == "warn"
    assert shell_records() == {}
    theirs = "[features]\nunified_exec_tty = false\n"
    config_path().write_text(theirs)
    assert codex_user.take_switches() == []
    assert config_path().read_text() == theirs


@pytest.mark.parametrize(("text", "how", "state_", "words"), [
    ("[features]\nunified_exec_tty = false\n", "", "ok", "a profile or a launch flag"),
    ("", "", "warn", "isn't judged in runs you start by hand"),
    ("[features]\nunified_exec_tty = true\n", "", "warn", "take that line out, then run"),
    ("[features]\nunified_exec_tty = false\n", "on", "warn", "something other than"),
    ("", "absent", "warn", "To have it judged, update Codex, then run moxi install turns"),
])
def test_the_doctors_row_for_each_answer(turns_env, tty_codex, text, how, state_, words):
    write_config(turns_env, REMOVAL_ON)
    config_path().write_text(text)
    tty_codex(how)
    got, detail = switch_row()
    assert got == state_ and words in detail
    assert config_path().read_text() == text and shell_records() == {}
    assert codex_user.SWITCH_ROW in [r.name for r in codex.rows()]


def test_the_row_gives_codexs_reason_when_it_cannot_be_asked(turns_env, monkeypatch, tmp_path):
    write_config(turns_env, REMOVAL_ON)
    monkeypatch.setattr(codex_user, "find_program", lambda env=None: str(tmp_path / "codex"))
    state_, detail = switch_row()
    assert state_ == "warn" and "couldn't be asked" in detail and "did not start" in detail


def test_codex_is_asked_in_an_empty_cwd_with_no_flags(turns_env, tty_codex, monkeypatch,
                                                         tmp_path):
    monkeypatch.setenv("FAKE_CODEX_DIR", str(tmp_path))
    write_config(turns_env, REMOVAL_ON)
    switch_row()
    asked, = fake_codex.events(tmp_path, "features")
    assert asked["flags"] == [] and asked["cwd"] != os.getcwd()
    assert not Path(asked["cwd"]).exists()


@pytest.mark.skipif(proc.terminal_here() is not None, reason="no private terminal here")
@pytest.mark.parametrize("answer", ["y", "n"])
def test_an_install_follows_the_answer_to_its_question(turns_env, tty_codex, monkeypatch,
                                                       answer):
    program = codex_user.find_program()
    monkeypatch.setenv("PATH", f"{Path(program).parent}{os.pathsep}{os.environ['PATH']}")
    answered = []

    def keys(shown: str) -> str | None:
        """Answer the removal guard's question with `answer` and each other with no."""
        questions = [part for part in re.split(r"\[(?:Y/n|y/N)\]", shown)[:-1]]
        if len(questions) <= len(answered):
            return None
        answered.append(questions[len(answered)])
        return (answer if "the removal guard" in answered[-1] else "n") + "\r"

    ran = proc.run([sys.executable, "-m", "moxi._settle", "turns", "--no-skills"],
                   timeout_s=PROC_WAIT_S, terminal=True, keys=keys)
    shown = " ".join(ran.output.split())
    assert "Codex agents can't answer prompts or use terminal programs" in shown
    assert ("features" in config()) is (answer == "y"), shown
    assert shown.count("wrote features.unified_exec_tty") == (1 if answer == "y" else 0)


def test_an_install_says_once_what_this_codex_cannot_do(turns_env, tty_codex, monkeypatch,
                                                        capsys):
    tty_codex("absent")
    write_config(turns_env, REMOVAL_ON)
    monkeypatch.setattr(codex_user, "run_check", lambda env=None: (True, "it runs"))
    harness_setup.setup()
    harness_setup.on_install("comms")
    harness_setup.on_install("turns")
    assert capsys.readouterr().out.count(codex_user.UNJUDGED) == 1


def test_teardown_takes_the_line_out(turns_env, tty_codex, capsys):
    write_config(turns_env, REMOVAL_ON)
    codex_user.follow_guard()
    assert harness_setup.teardown() == 0
    assert config() == {} and "took features.unified_exec_tty" in capsys.readouterr().out


THEIRS = "# mine\nmodel = \"x\" # keep\n"
UNRELATED = "# another program's\r\n[features]\r\nx = 1"


def _linked(how: str, dotfiles: Path) -> Path:
    """Make the user's `config.toml` a link into `dotfiles`; returns the file it is."""
    target = dotfiles / "codex.toml"
    dotfiles.mkdir()
    first = target
    if how != "nothing beside it":
        (dotfiles / CONFIG_FILE).write_bytes(UNRELATED.encode())
    if how == "a chain":
        middle = dotfiles / "middle"
        middle.mkdir()
        (middle / CONFIG_FILE).write_bytes(UNRELATED.encode())
        first = middle / "link.toml"
        first.symlink_to(target)
    if how != "a missing file":
        target.write_text(THEIRS)
    config_path().symlink_to(first)
    return target


@pytest.mark.parametrize("how", ["a file beside it", "nothing beside it", "a chain",
                                 "a missing file"])
def test_a_config_linked_under_another_name_is_the_one_file_written(
        turns_env, tty_codex, monkeypatch, tmp_path, how):
    dotfiles = tmp_path / "dotfiles"
    target = _linked(how, dotfiles)
    monkeypatch.setattr(codex_user, "run_check", lambda env=None: (True, "it runs"))

    def others() -> dict[Path, bytes]:
        return {path: path.read_bytes() for path in dotfiles.rglob("*")
                if path.is_file() and path.resolve() != target.resolve()}

    def install() -> None:
        assert harness_setup.setup() == 0
        harness_setup.on_install("turns")
        assert others() == before and config_path().is_symlink()

    def line() -> object:
        return tomllib.loads(target.read_text()).get("features")

    before = others()
    write_config(turns_env, REMOVAL_ON)
    install()
    assert line() == LINE["features"]
    assert shell_records() == {str(target.resolve()): {"made_table": True}}
    written = target.read_bytes()
    install()
    assert target.read_bytes() == written
    write_config(turns_env, "")
    install()
    assert line() is None and shell_records() == {}
    write_config(turns_env, REMOVAL_ON)
    install()
    assert line() == LINE["features"]
    assert harness_setup.teardown() == 0
    assert others() == before and config_path().is_symlink()
    assert _kept(target.read_text()) == _kept("" if how == "a missing file" else THEIRS)
    assert shell_records() == {}


def _meanwhile(monkeypatch, when: str, act) -> list:
    """Run `act` once at one point of the next look at the Codex config: `looked`, after
    its first read of the file, or `locking`, just before it first takes turns' lock.
    Returns a list that holds `when` once it ran."""
    ran: list[str] = []

    def once() -> None:
        if not ran:
            ran.append(when)
            act()

    if when == "looked":
        read = codex_user._read_toml

        def reads(path):
            data = read(path)
            once()
            return data

        monkeypatch.setattr(codex_user, "_read_toml", reads)
        return ran
    for name in ("lock", "edit_toml"):
        def takes(*args, _real=getattr(core_files, name), **given):
            once()
            return _real(*args, **given)

        monkeypatch.setattr(core_files, name, takes)
    return ran


@pytest.mark.parametrize("when", ["looked", "locking"])
def test_a_doctor_beside_an_install_keeps_the_new_record(turns_env, tty_codex, monkeypatch,
                                                         when):
    write_config(turns_env, REMOVAL_ON)
    codex_user.follow_guard()
    config_path().write_text("")       # the user took the line out: its record is stale
    ran = _meanwhile(monkeypatch, when, codex_user.follow_guard)
    switch_row()
    assert ran == [when] and config() == LINE
    assert list(shell_records()) == [str(config_path().resolve())]
    assert len(codex_user.take_switches()) == 1
    assert config() == {}


@pytest.mark.parametrize("when", ["looked", "locking"])
def test_two_installs_leave_no_table_behind(turns_env, tty_codex, monkeypatch, when):
    write_config(turns_env, REMOVAL_ON)
    said = []
    ran = _meanwhile(monkeypatch, when, lambda: said.extend(codex_user.follow_guard()))
    assert codex_user.follow_guard() == [] and len(said) == 1
    assert ran == [when] and config() == LINE
    write_config(turns_env, "")
    codex_user.follow_guard()
    assert config_path().read_text().strip() == "" and shell_records() == {}


@pytest.mark.parametrize("when", ["looked", "locking"])
@pytest.mark.parametrize("value", ["true", "false"])
def test_a_value_the_user_saves_during_an_install_stays(turns_env, tty_codex, monkeypatch,
                                                        when, value):
    write_config(turns_env, REMOVAL_ON)
    theirs = f"[features]\nunified_exec_tty = {value} # mine\n"
    ran = _meanwhile(monkeypatch, when, lambda: config_path().write_text(theirs))
    said = codex_user.follow_guard()
    assert ran == [when] and config_path().read_text() == theirs and shell_records() == {}
    assert ["take that line out" in line for line in said] == [True] * (value == "true")


def test_an_install_during_a_removal_keeps_its_line_and_what_the_record_says(
        turns_env, tty_codex, monkeypatch):
    write_config(turns_env, REMOVAL_ON)
    codex_user.follow_guard()
    path = config_path()
    path.write_text(path.read_text() + "# a note\n")      # so the table stays
    # After the removal's edit, the first read is the look that may drop the record.
    ran = _meanwhile(monkeypatch, "looked",
                     lambda: codex_user._write_switch(None, codex_user._config_file(None)))
    assert len(codex_user.take_switches()) == 1
    assert ran == ["looked"] and config() == LINE
    assert list(shell_records().values()) == [{"made_table": True}]


@pytest.mark.parametrize("record", [False, True])
def test_a_broken_config_left_by_a_codex_that_is_gone_fails_no_install(
        turns_env, tty_codex, monkeypatch, capsys, record):
    if record:
        write_config(turns_env, REMOVAL_ON)
        codex_user.follow_guard()
    write_config(turns_env, "")
    config_path().write_text("model = \n")
    program = codex_user.find_program()
    monkeypatch.setattr(codex_user, "find_program", lambda env=None: None)
    assert harness_setup.setup() == 0
    capsys.readouterr()
    harness_setup.on_install("turns")
    said = capsys.readouterr()
    assert said.out == said.err == "" and config_path().read_text() == "model = \n"
    if record:      # with Codex here the install still fails with the reason
        monkeypatch.setattr(codex_user, "find_program", lambda env=None: program)
        with pytest.raises(codex_user.CodexConfigError, match="not valid TOML"):
            harness_setup.on_install("turns")


@pytest.mark.parametrize("config_text", ["[guards\n", REMOVAL_ON, ""])
def test_with_no_codex_here_there_is_no_row_and_no_word(turns_env, monkeypatch, tmp_path,
                                                        config_text):
    monkeypatch.setattr(codex_user, "find_program", codex_appserver.program)
    monkeypatch.setenv("PATH", str(tmp_path))
    write_config(turns_env, config_text)
    assert switch_row() is None and codex_user.follow_guard() == []


def test_a_turns_config_that_wont_read_is_said_where_codex_is_on_path(turns_env, tty_codex,
                                                                      monkeypatch):
    monkeypatch.setenv("PATH", str(Path(codex_user.find_program()).parent))
    monkeypatch.setattr(codex_user, "find_program", codex_appserver.program)
    write_config(turns_env, "[guards\n")
    assert switch_row()[0] == "warn" and len(codex_user.follow_guard()) == 1


@pytest.fixture
def host_server(short_runtime):
    servers = []

    def make(thread="T1", matcher="Bash|spawn_agent", *, mute=False):
        """The address of a host's hook server, of the kind the host has here."""
        host = _Host(thread, matcher, mute=mute)
        if codex_hooks.answers_over_ipc():
            server = codex_hooks.IpcHookServer(
                host, codex_hooks.hooks_name(f"codex-h{len(servers)}")).start()
        else:
            path = Path(short_runtime) / f"h{len(servers)}.sock"
            Path(short_runtime).mkdir(parents=True, exist_ok=True)
            server = codex_hooks.HookServer(host, path).start()
        servers.append(server)
        return server.address

    yield make
    for server in servers:
        server.stop()


def _payload(tool, given, session="T1"):
    return {"tool_name": tool, "tool_input": given, "session_id": session,
            "tool_use_id": "u1", "cwd": "/"}


def _ping(data, env=None):
    import io

    out = io.StringIO()
    guards_ping.run("codex", stream=io.StringIO(json.dumps(data)), out=out, env=env)
    return out.getvalue().strip() or None


def _config(turns_env, text):
    write_config(turns_env, text)


def test_a_call_the_hosts_matcher_names_is_left_to_the_host(turns_env, host_server):
    _config(turns_env, "[guards]\nremoval = true\n")
    sock = host_server()
    env = {**os.environ, codex_hooks.HOST_ENV: str(sock)}
    # The host judges it: the user-level hook passes at once.
    assert _ping(_payload("Bash", {"command": RM}), env) is None


def test_a_tool_the_hosts_matcher_doesnt_name_is_judged_by_the_ping(turns_env, tmp_path,
                                                                     host_server):
    sock = host_server(matcher="Bash")
    # A guard turned on after the host's launch, for a tool its matcher doesn't name.
    guard = tmp_path / "patch.toml"
    guard.write_text(PATCH_GUARD)
    _config(turns_env, f"[guards]\nrun = [{json.dumps(str(guard))}]\n")
    env = {**os.environ, codex_hooks.HOST_ENV: str(sock)}
    out = _ping(_payload("apply_patch", {"command": "*** Begin Patch"}), env)
    assert json.loads(out)["hookSpecificOutput"]["permissionDecision"] == "deny"


@pytest.mark.parametrize("case", ["other thread", "no answer", "no socket"])
def test_a_host_that_doesnt_answer_for_the_call_leaves_it_to_the_ping(case, turns_env,
                                                                      host_server,
                                                                      short_runtime):
    _config(turns_env, "[guards]\nremoval = true\n")
    if case == "other thread":
        sock = host_server(thread="T-other")
    elif case == "no answer" and codex_hooks.answers_over_ipc():
        sock = host_server(mute=True)
    elif case == "no socket" and codex_hooks.answers_over_ipc():
        sock = protocol.address(codex_hooks.hooks_name("codex-none"))
    elif case == "no answer":
        import socket

        sock = Path(short_runtime) / "mute.sock"
        Path(short_runtime).mkdir(parents=True, exist_ok=True)
        mute = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        mute.bind(str(sock))
        mute.listen(1)
    else:
        sock = Path(short_runtime) / "none.sock"
    env = {**os.environ, codex_hooks.HOST_ENV: str(sock)}
    started = time.monotonic()
    out = _ping(_payload("Bash", {"command": RM}), env)
    assert json.loads(out)["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert time.monotonic() - started < guards_ping.WAIT_S


def test_the_host_answers_only_for_the_thread_it_holds_and_its_matcher(short_runtime):
    from moxi_turns.codex import CodexHarness, Generation

    h = CodexHarness(short_runtime, window=False)
    h.pre_matcher = "Bash"
    assert not h.answers_for("T1", "Bash")          # no thread loaded yet
    generation = Generation(1)
    generation.thread_id = "T1"
    h.generation, h.session_id = generation, "T1"
    assert not h.answers_for("T1", "Bash")          # its load isn't accepted yet
    generation.ready.set()
    assert h.answers_for("T1", "Bash")
    assert not h.answers_for("T1", "apply_patch")
    assert not h.answers_for("T2", "Bash")
    generation.ended.set()
    assert not h.answers_for("T1", "Bash")          # its connection ended


def test_the_host_names_its_socket_to_the_hooks_on_its_app_server(short_runtime):
    from moxi_turns.codex import CodexHarness

    seen = {}

    class Server:
        def __init__(self, sock, *, env, cwd, argv):
            seen["env"] = env

    h = CodexHarness(short_runtime, window=False, binary="codex", ping=["ping"],
                     app_server_factory=Server)
    endpoint_env = {**os.environ, codex_hooks.IPC_HOST_ENV: "outer-acp-hooks"}
    endpoint = type("E", (), {"dir": Path(short_runtime) / "ep", "env": endpoint_env,
                              "name": "codex-0123456789ab",
                              "stop_wait_s": 1, "stop_bound_s": 1, "listen_wait_s": 1,
                              "prompt_wait_s": None, "after_tool_wait_s": 1,
                              "floors": type("F", (), {"rows": ()})()})()
    h.attach(endpoint)
    served = protocol.address(codex_hooks.hooks_name("codex-0123456789ab")) \
        if codex_hooks.answers_over_ipc() else h.hook_server.address
    assert seen["env"][codex_hooks.HOST_ENV] == h.hook_address == served
    assert codex_hooks.IPC_HOST_ENV not in seen["env"]
    assert codex_hooks.HOST_ENV not in h.env


# -- the host's trust key on each system ---------------------------------------------------


@needs_codex
def test_the_host_trust_key_is_the_key_codex_reports(tmp_path):
    """The host trusts its hooks by `codex_hooks.key_source()` keys; this Codex lists
    those same keys on this system as trusted."""
    config_dir().mkdir(parents=True)     # Codex starts only with its folder there
    # The address in the form this system's host gives it: a pipe's on Windows.
    address = protocol.address(codex_hooks.hooks_name("codex-0123456789ab")) \
        if codex_hooks.answers_over_ipc() else tmp_path / "h.sock"
    flags, keys = codex_hooks.session_flags(["ping"], address, pre_matcher="Bash")
    assert all('"' not in word for word in flags)
    listed = {h["key"]: h for h in hooks_list_stdio(REAL_CODEX, tmp_path, flags)
              if h.get("source") == "sessionFlags"}
    assert set(listed) == set(keys)
    assert {h["trustStatus"] for h in listed.values()} == {"trusted"}
