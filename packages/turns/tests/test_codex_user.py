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
import moxi_turns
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


# -- any hook of the user's -----------------------------------------------------------------

ECHO = {"type": "command", "command": "echo x"}


@pytest.mark.parametrize("event, group, wanted", [
    ("PreToolUse", {"hooks": [ECHO]},
     "0401ee65c964c5b4a38014ed3dc84f5c12cbf172ccc68fea10e464081faffb83"),
    ("PreToolUse", {"matcher": "*", "hooks": [ECHO]},
     "6e041d787d7b37a11a7e74d1362b0f34779235f15427d69262cd12c33c90129d"),
    ("PreToolUse", {"hooks": [ECHO | {"statusMessage": "look"}]},
     "70a3823777d2335689867db5314968633ef0a9b0990c7d5f4cc469e1fb280a59"),
    ("PreToolUse", {"hooks": [ECHO | {"timeout": 0}]},
     "d9f358e5bcb1df75f81eb9d532db04e66104c6d905c2a2c5e8daa15ff25a9270"),
    ("PreToolUse", {"hooks": [ECHO | {"async": True}]},
     "0ea86ea0293d6c96d89cf6775f5b7d682d3575b470cab477538419bda2850d17"),
    ("PreToolUse", {"hooks": [ECHO | {"additionalContextLimit": 5}]},
     "1ef9373840c1b5b7199656b5b2c9038332e22c8db37cc8eeb6fb9e5f060f220b"),
    ("SessionEnd", {"hooks": [ECHO]},
     "30cf55c57f69bb37ca54777183d789082488aeb02fedd70032fcd863456db6ea"),
    ("SessionEnd", {"matcher": "exit", "hooks": [ECHO | {"timeout": 2}]},
     "ec7806808790f3a2fdd3dc65a6b98dac0d07c5928793b377540913731231aa55"),
    ("SessionEnd", {"hooks": [ECHO | {"timeout": 9}]},
     "37b81d612fa3709782ae3e64a58549b6db0354230b4a2c2365f1d463db060e03"),
])
def test_a_hooks_hash_is_codexs_own(event, group, wanted):
    """The hashes Codex 0.172.0 gave for these in its `hooks/list`."""
    assert codex_user.hook_hash(event, group) == f"sha256:{wanted}"


@pytest.mark.parametrize("event", ["Stop", "UserPromptSubmit"])
def test_a_matcher_codex_drops_is_no_part_of_the_hash(event):
    bare = {"hooks": [ECHO]}
    assert codex_user.hook_hash(event, bare | {"matcher": "x"}) == codex_user.hook_hash(
        event, bare)
    assert codex_user.hook_hash("SessionStart", bare | {"matcher": "x"}) != \
        codex_user.hook_hash("SessionStart", bare)


def test_any_hooks_trust_is_read_from_the_files():
    path = config_dir() / HOOKS_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    groups = [user_group("a"), user_group("b"), user_group("c"), user_group("d")]
    start = {"hooks": [ECHO, ECHO | {"command": "echo y"}]}
    path.write_text(json.dumps({"hooks": {"PreToolUse": groups, "SessionStart": [start]}}))
    ask = moxi_turns.codex_hook_trust
    assert ask(path, "PreToolUse", 0) == "untrusted"   # no config.toml at all
    key = toml_string(codex_user.trust_key(path, 0, 1, "SessionStart"))
    trust = (entry_line(path, 1, codex_user.group_hash(groups[1]))
             + entry_line(path, 2, codex_user.group_hash(groups[1]))
             + entry_line(path, 3, codex_user.group_hash(groups[3]), enabled=False)
             + f"[hooks.state.{key}]\ntrusted_hash = "
               f"{json.dumps(codex_user.hook_hash('SessionStart', start, 1))}\n")
    (config_dir() / CONFIG_FILE).write_text(trust)
    assert [ask(path, "PreToolUse", n) for n in range(5)] == [
        "untrusted", "trusted", "modified", "disabled", "missing"]
    assert [ask(path, "SessionStart", 0, n) for n in range(3)] == [
        "untrusted", "trusted", "missing"]
    assert ask(path, "Stop", 0) == "missing"
    (config_dir() / CONFIG_FILE).write_text(trust + "[features]\nhooks = false\n")
    assert ask(path, "PreToolUse", 1) == "hooks-off"


def test_a_hooks_trust_that_cant_be_read_raises(tmp_path):
    path = config_dir() / HOOKS_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"hooks": {"PreToolUse": [user_group("a")]}}))
    (config_dir() / CONFIG_FILE).write_text("not toml")
    with pytest.raises(codex_user.CodexConfigError):
        moxi_turns.codex_hook_trust(path, "PreToolUse", 0)
    with pytest.raises(ValueError, match="is not a hooks file"):
        moxi_turns.codex_hook_trust(tmp_path / "hooks.json", "PreToolUse", 0)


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


def _remedy(row, problem, words, command="moxi install turns"):
    """The row's sentence, and the command when one repairs it."""
    whole = words if command is None else f"{words}. Run: {command}"
    assert (row.problem, row.fix_words, row.fix_command, row.fix) == (
        problem, words, command, whole), row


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
    _remedy(row, "Turns' Codex hook command failed, so Codex runs calls unguarded",
            "Install turns again so it rewrites the Codex hook command")
    assert codex_shell.hook_shell().program in row.detail
    assert "runs the call" in row.detail


def test_the_run_row_says_when_codexs_hook_shell_wont_start(some_codex, here_ping, monkeypatch):
    codex_user.place(ping=here_ping)
    shell = codex_shell.hook_shell()

    def no_shell(*args, **kwargs):
        raise FileNotFoundError("shell is gone")

    monkeypatch.setattr(codex_shell.subprocess, "Popen", no_shell)
    row = codex_user.run_row()
    assert row.state == "fail" and f"{shell.program} did not start" in row.detail
    _remedy(row, "The shell Codex runs hooks through did not start, so calls run unguarded",
            "Get that shell to start, then try the turns checks again",
            command="moxi doctor turns")


@pytest.mark.parametrize(("ran", "detail", "problem", "words", "command"), [
    (codex_shell.Ran(1, "", "did not start: no answer within 10 s", None), "exit 1:",
     "Turns' Codex hook command failed, so Codex runs calls unguarded",
     "Install turns again so it rewrites the Codex hook command", "moxi install turns"),
    (codex_shell.Ran(None, "", "", "no answer within 10 s"), "no answer within 10 s",
     "Turns' Codex hook did not answer within the doctor's wait, so calls may run unguarded",
     "Try the turns checks again", "moxi doctor turns"),
    (codex_shell.Ran(0, "", "", None), "exit 0 with other output: nothing",
     "Turns' Codex hook did not give the answer turns expects, so calls may run unguarded",
     "Install turns again so it rewrites the Codex hook command", "moxi install turns"),
])
def test_the_run_row_describes_the_hooks_own_answer(
        some_codex, here_ping, monkeypatch, ran, detail, problem, words, command):
    codex_user.place(ping=here_ping)
    monkeypatch.setattr(codex_shell, "run_command", lambda *args, **kwargs: ran)
    row = codex_user.run_row()
    assert row.state == "fail" and detail in row.detail
    _remedy(row, problem, words, command=command)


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
    assert row.state == "fail" and "missing" in row.detail
    _remedy(row, "Turns' Codex hook is missing, so Codex runs every call unguarded",
            "Install turns again so it places the Codex hook")


def test_the_row_tells_you_to_fix_unreadable_config_before_installing(some_codex, here_ping):
    codex_user.place(ping=here_ping)
    (config_dir() / CONFIG_FILE).write_text("[broken\n")
    row = doctor_row()
    assert row.state == "fail" and CONFIG_FILE in row.detail
    _remedy(row, "Turns cannot read Codex's config, so it cannot check the hook",
            "Fix the unreadable Codex config file, then install turns again", command=None)


def test_the_row_checks_codexs_config_if_codex_does_not_list_a_placed_hook(
        some_codex, here_ping, monkeypatch):
    codex_user.place(ping=here_ping)
    monkeypatch.setattr(codex_user, "ask", lambda *args, **kwargs: {})
    row = doctor_row()
    assert row.state == "fail" and "does not list" in row.detail
    _remedy(row, "Codex does not list turns' hook, so Codex skips it",
            "Install turns again so it writes the Codex hook again, and check that "
            "hooks are not switched off in Codex's config")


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
    _remedy(row, "Codex sees turns' hook as changed since it was trusted, so Codex skips it",
            "Install turns again so it writes the hook and records it as trusted")


def test_the_row_fails_on_a_user_group_put_ahead_from_hooks_list(stub_codex, here_ping):
    codex_user.place(ping=here_ping)
    data = hooks_json()
    data["hooks"]["PreToolUse"].insert(0, user_group("ahead"))
    (config_dir() / HOOKS_FILE).write_text(json.dumps(data))
    row = doctor_row()
    assert row.state == "fail" and "'untrusted'" in row.detail, row
    _remedy(row, "Codex has not trusted turns' hook, so Codex skips it",
            "Install turns again so it writes the hook and records it as trusted")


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
    _remedy(row, "Codex has turns' hook switched off, so Codex skips it",
            "Install turns again so it turns the Codex hook back on")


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
    assert row.state == "fail", row
    _remedy(row, "Turns' Codex hook starts a program that is not there, so Codex runs "
            "every call unguarded",
            "Install turns again so its Codex hook starts the right program")
    assert "isn't there" in row.detail and PING[0] in row.detail


def test_with_no_home_the_row_fails_saying_so(monkeypatch, some_codex):
    _no_home(monkeypatch)
    row = codex_user.row(cwd=Path.cwd())
    assert row.state == "fail" and "nothing places the home folder" in row.detail, row
    assert row.problem == "Codex's config folder cannot be found"
    assert row.fix is None and row.fix_command is None


def test_the_row_fails_on_a_matcher_that_misses_a_guard_on(turns_env, tmp_path, stub_codex,
                                                           here_ping):
    codex_user.place(ping=here_ping)
    guard = tmp_path / "patch.toml"
    guard.write_text(PATCH_GUARD)
    write_config(turns_env, f"[guards]\nrun = [{json.dumps(str(guard))}]\n")
    row = doctor_row()
    assert row.state == "fail" and "apply_patch" in row.detail, row
    _remedy(row, "Turns' Codex hook leaves out a tool that a guard covers, so calls to "
            "that tool run unguarded",
            "Install turns again so its Codex hook covers every guarded tool")


@pytest.mark.parametrize("guards_unread", [False, True])
def test_the_row_offers_the_codex_extra_when_it_cannot_ask_about_a_trusted_hook(
        some_codex, here_ping, monkeypatch, guards_unread):
    codex_user.place(ping=here_ping)
    monkeypatch.setitem(sys.modules, "moxi_turns.codex_ws", None)
    if guards_unread:
        def unread(*args):
            raise OSError("guards cannot be read")

        monkeypatch.setattr(codex_user, "_unnamed", unread)
    row = doctor_row()
    assert row.state == "warn" and "codex extra is not installed" in row.detail
    if guards_unread:
        problem = ("Codex could not be asked, nor the guards read, though the files show "
                   "the hook as trusted")
    else:
        problem = "Codex could not be asked, though the files show the hook as trusted"
    _remedy(row, problem, "Install turns' Codex extra so turns can ask Codex",
            command="moxi install turns --with codex")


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
    assert row.problem == ("Codex could not be asked, though the files show the hook "
                           "as trusted")
    assert row.fix is None and row.fix_command is None
    # The trust entry's hash goes stale: the files show the hook modified.
    data = hooks_json()
    data["hooks"]["PreToolUse"][0]["matcher"] = "Bash"
    (config_dir() / HOOKS_FILE).write_text(json.dumps(data))
    row = doctor_row(timeout_s=3.0)
    assert row.state == "fail" and "modified" in row.detail, row
    _remedy(row, "Codex could not be asked and the files show the hook changed since "
            "it was trusted",
            "Install turns again so it writes the hook and records it as trusted")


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
#: turns' line as `moxi install turns` once wrote it into a config with no `[features]`.
OLD_LINE = "[features]\nunified_exec_tty = false\n"
SAID = "took turns' line unified_exec_tty = false under [features] out of"


@pytest.fixture(params=["CODEX_HOME", "home .codex"])
def codex_home(request, monkeypatch, tmp_path) -> Path:
    """Codex's config folder, once named by `CODEX_HOME` and once the home folder's
    `.codex`; made, and empty."""
    if request.param == "CODEX_HOME":
        monkeypatch.setenv(codex_user.CODEX_HOME_ENV, str(tmp_path / "codex-home"))
    else:
        monkeypatch.delenv(codex_user.CODEX_HOME_ENV, raising=False)
    config_dir().mkdir(parents=True, exist_ok=True)
    assert (config_dir().name == ".codex") is (request.param != "CODEX_HOME")
    return config_dir()


@pytest.fixture
def codex_here(monkeypatch):
    """Codex installed here, its hook command taken to run. Nothing runs Codex."""
    monkeypatch.setattr(codex_user, "find_program", lambda env=None: "/x/codex")
    monkeypatch.setattr(codex_user, "run_check", lambda env=None: (True, "it runs"))


def config_path() -> Path:
    return config_dir() / CONFIG_FILE


def real(path: Path) -> str:
    return os.path.realpath(path)


def shell_records() -> dict:
    path = codex_user.lock_path().with_name(codex_user.SWITCH_FILE)
    return json.loads(path.read_text()) if path.exists() else {}


def record(path: Path, *, made_table: bool) -> None:
    """Put `path` on turns' record of its line, as an earlier turns did."""
    where = codex_user.lock_path().with_name(codex_user.SWITCH_FILE)
    where.parent.mkdir(parents=True, exist_ok=True)
    records = shell_records()
    records[real(path)] = {"made_table": made_table}
    where.write_text(json.dumps(records, indent=2) + "\n")


def old_line(path: Path | None = None) -> Path:
    """Write turns' line into `path` (the user's `config.toml`) as an earlier turns did,
    through the core's TOML editor, and put it on record. Returns the file."""
    path = config_path() if path is None else path
    made = []
    with core_files.edit_toml(path, lock=codex_user.lock_path()) as doc:
        if "features" not in doc:
            doc["features"] = {}
            made.append(True)
        doc["features"]["unified_exec_tty"] = False
    record(path, made_table=bool(made))
    return path


def switch_row():
    row = codex_user.switch_row()
    return None if row is None else (row.state, row.detail, row.fix)


def files_of(tree_dir: Path) -> dict[str, bytes]:
    return {str(p): p.read_bytes() for p in sorted(tree_dir.rglob("*")) if p.is_file()}


@pytest.mark.parametrize("guard", [REMOVAL_ON, "", "[guards]\nremoval = false\n"])
def test_an_install_takes_turns_line_out_whatever_the_guard_and_then_changes_nothing(
        turns_env, codex_home, codex_here, capsys, guard):
    write_config(turns_env, guard)
    path = old_line()
    os.chmod(path, 0o640)
    mode = os.stat(path).st_mode
    assert harness_setup.setup() == 0
    out = capsys.readouterr().out
    assert f"{SAID} {real(path)}" in out and "put it back" in out
    assert "features" not in config() and shell_records() == {}
    assert os.stat(path).st_mode == mode
    placed, status = codex_user.files_status()
    assert placed.path == codex_home / HOOKS_FILE and status == codex_hooks.TRUSTED
    assert stub_trust()[placed.group["hooks"][0]["command"]] == "trusted"
    before = files_of(codex_home)
    assert harness_setup.setup() == 0
    assert SAID not in capsys.readouterr().out
    assert files_of(codex_home) == before
    assert codex_user.files_status()[1] == codex_hooks.TRUSTED


@pytest.mark.parametrize(("text", "left"), [
    ("", None),
    ("[features]\nhooks = true\n", {"hooks": True}),
    ("[features]\n", {}),
])
def test_turns_own_empty_table_goes_and_one_with_another_key_stays(
        turns_env, codex_home, codex_here, text, left):
    config_path().write_text(text)
    old_line()
    with core_files.edit_toml(config_path(), lock=codex_user.lock_path()) as doc:
        if left == {"hooks": True}:
            doc["features"]["hooks"] = True     # a key the user added beside turns' line
    assert harness_setup.setup() == 0
    assert config().get("features") == left
    assert ("[features]" in config_path().read_text()) is (left is not None)


@pytest.mark.parametrize(("value", "on_record"), [
    ("false", False), ("true", False), ("true", True)])
def test_a_value_of_the_users_stays_through_install_doctor_and_uninstall(
        turns_env, codex_home, codex_here, value, on_record):
    text = f"# mine\nmodel = \"x\"\n\n[features]\nunified_exec_tty = {value} # mine\n"
    config_path().write_text(text)
    if on_record:
        record(config_path(), made_table=True)
    write_config(turns_env, REMOVAL_ON)
    assert harness_setup.setup() == 0
    written = config_path().read_text()
    assert written.startswith(text) and shell_records() == {}
    placed = codex_user.find()
    assert codex_user.trust_entry(placed.key) is not None
    assert switch_row() is None
    assert config_path().read_text() == written
    assert harness_setup.teardown() == 0
    assert codex_user.find() is None
    assert config()["features"] == {"unified_exec_tty": value == "true"}
    assert _kept(config_path().read_text()) == _kept(text)


def test_a_false_the_user_wrote_after_taking_turns_line_out_is_taken_and_named(
        turns_env, codex_home, codex_here, capsys):
    path = old_line()
    path.write_text("model = \"x\"\n[features]\nunified_exec_tty = false\n")
    assert harness_setup.setup() == 0
    out = capsys.readouterr().out
    assert f"{SAID} {real(path)}" in out and "if you wrote that line yourself, put it back" \
        in out
    assert config()["model"] == "x" and "features" not in config()
    assert shell_records() == {}


@pytest.mark.parametrize("where", ["this config", "another config on record"])
@pytest.mark.parametrize("here", [True, False])
def test_a_recorded_file_that_does_not_parse_is_left_and_fails_an_install_where_codex_is(
        turns_env, codex_home, codex_here, monkeypatch, tmp_path, capsys, where, here):
    if where == "this config":
        path = old_line()
    else:
        other = tmp_path / "other"
        other.mkdir()
        path = old_line(other / CONFIG_FILE)
    path.write_text(OLD_LINE + "model = [\n")
    if not here:
        monkeypatch.setattr(codex_user, "find_program", lambda env=None: None)
    assert harness_setup.setup() == (1 if here else 0)
    err = capsys.readouterr().err
    assert (f"left turns' line unified_exec_tty = false in {real(path)} as it is" in err) \
        is here
    assert path.read_text() == OLD_LINE + "model = [\n"
    assert list(shell_records()) == [real(path)]
    row = codex_user.switch_row()
    assert row.state == "warn" and real(path) in row.detail
    assert "moxi install turns" in row.detail
    _remedy(row, "Turns could not check a Codex config file where it may still block terminal shells",
            "Fix the unreadable file, then install turns again so it takes its line out",
            command=None)


def test_the_switch_row_offers_to_remove_held_lines_from_readable_files(codex_home, tmp_path):
    held = old_line()
    other = tmp_path / "other"
    other.mkdir()
    unread = old_line(other / CONFIG_FILE)
    unread.write_text(OLD_LINE + "model = [\n")
    row = codex_user.switch_row()
    assert row.state == "warn" and real(held) in row.detail and real(unread) in row.detail
    _remedy(row, "Turns still keeps Codex agents from opening a terminal shell, and "
            "could not check every config file",
            "Install turns again so it takes its line out of the files it can read, "
            "then fix the other and install again")
    took, left = codex_user.take_switches()
    assert len(took) == len(left) == 1
    assert "unified_exec_tty" not in held.read_text() and unread.read_text().startswith(OLD_LINE)


def test_two_files_on_record_one_gone_the_other_is_cleaned_and_the_record_ends_empty(
        turns_env, codex_home, codex_here, tmp_path, capsys):
    gone_dir = tmp_path / "gone"
    gone_dir.mkdir()
    gone = old_line(gone_dir / CONFIG_FILE)
    kept = old_line()
    gone.unlink()
    assert len(shell_records()) == 2
    assert harness_setup.setup() == 0
    out = capsys.readouterr().out
    assert f"{SAID} {real(kept)}" in out and str(gone) not in out
    assert "features" not in config() and not gone.exists()
    assert shell_records() == {}


@pytest.mark.parametrize("here", [True, False])
def test_an_uninstall_straight_from_a_line_on_record_takes_out_the_hook_and_the_line(
        turns_env, codex_home, monkeypatch, tmp_path, capsys, here):
    monkeypatch.setattr(codex_user, "find_program",
                        lambda env=None: "/x/codex" if here else None)
    codex_user.place(ping=PING)
    other_dir = tmp_path / "other"
    other_dir.mkdir()
    paths = [old_line(), old_line(other_dir / CONFIG_FILE)]
    assert harness_setup.teardown() == 0
    out = capsys.readouterr().out
    assert codex_user.find() is None
    for path in paths:
        assert f"{SAID} {real(path)}" in out
        assert "features" not in tomllib.loads(path.read_text())
    assert shell_records() == {}


def test_an_uninstall_that_skips_the_teardown_leaves_the_line_for_the_next_install(
        turns_env, codex_home, codex_here):
    from moxi import modules

    path = old_line()
    # With the teardown skipped, the uninstall runs only the `moxi.installs` listeners,
    # and turns has none.
    assert "turns" not in {ext.name for ext in modules.extensions("moxi.installs")}
    assert config() == {"features": {"unified_exec_tty": False}}
    readme = (Path(__file__).resolve().parents[1] / "README.md").read_text(encoding="utf-8")
    assert "--skip-teardown" in readme and codex_user.SWITCH_FILE in readme
    assert harness_setup.setup() == 0
    assert "features" not in tomllib.loads(path.read_text()) and shell_records() == {}


def test_the_doctor_warns_while_a_recorded_line_is_in_its_file_and_asks_codex_nothing(
        turns_env, codex_home, monkeypatch):
    def never(*_args, **_kwargs):
        raise AssertionError("Codex was asked")

    for owner, name in ((codex_user, "find_program"), (codex_user, "installed"),
                        (proc, "run"), (subprocess, "run"), (subprocess, "Popen")):
        monkeypatch.setattr(owner, name, never)
    write_config(turns_env, REMOVAL_ON)
    assert switch_row() is None
    path = old_line()
    row = codex_user.switch_row()
    assert row.state == "warn" and real(path) in row.detail and "moxi install turns" in row.detail
    assert row.name == "Codex terminal shells"
    _remedy(row, "Turns still keeps Codex agents from opening a terminal shell",
            "Install turns again so it takes the line that stops them out of the Codex config")
    write_config(turns_env, "")
    assert switch_row()[0] == "warn"
    path.write_text("")
    assert switch_row() is None and shell_records() == {}


def test_the_doctor_names_the_row_among_the_codex_rows(turns_env, codex_home):
    assert codex_user.SWITCH_ROW not in [r.name for r in codex.rows()]
    old_line()
    assert codex_user.SWITCH_ROW in [r.name for r in codex.rows()]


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
@pytest.mark.parametrize("out", ["teardown", "taken twice"])
def test_every_setting_and_comment_stays_when_the_line_goes(turns_env, codex_home,
                                                           codex_here, capsys, name, out):
    text = USER_FILES[name]
    config_path().write_bytes(text.encode())
    old_line()
    assert config()["features"]["unified_exec_tty"] is False
    if out == "teardown":
        assert harness_setup.teardown() == 0
        assert capsys.readouterr().out.count(SAID) == 1
    else:
        took, left = codex_user.take_switches()
        assert len(took) == 1 and left == []
        assert codex_user.take_switches() == ([], [])
    assert shell_records() == {}
    left_lines = _kept(config_path().read_text())
    if name == "a table inside":    # an empty header of the same table may stay
        left_lines = [line for line in left_lines if line != "[features]"]
    assert left_lines == _kept(text)


def test_a_table_turns_made_stays_once_something_else_is_in_it(turns_env, codex_home):
    path = old_line()
    path.write_text(path.read_text() + "# a note\n")
    codex_user.take_switches()
    assert _kept(path.read_text()) == ["[features]", "# a note"]


def test_a_line_the_user_took_out_drops_its_record_and_nothing_is_written(turns_env,
                                                                         codex_home):
    path = old_line()
    path.write_text("model = \"x\"\n")
    assert switch_row() is None and shell_records() == {}
    theirs = "[features]\nunified_exec_tty = false\n"
    path.write_text(theirs)
    assert codex_user.take_switches() == ([], [])
    assert path.read_text() == theirs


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
    target.write_text(THEIRS)
    config_path().symlink_to(first)
    return target


@pytest.mark.parametrize("how", ["a file beside it", "nothing beside it", "a chain"])
def test_a_config_linked_under_another_name_is_the_one_file_written(
        turns_env, codex_home, codex_here, tmp_path, how):
    dotfiles = tmp_path / "dotfiles"
    target = _linked(how, dotfiles)

    def others() -> dict[Path, bytes]:
        return {path: path.read_bytes() for path in dotfiles.rglob("*")
                if path.is_file() and path.resolve() != target.resolve()}

    before = others()
    old_line(Path(real(config_path())))
    assert list(shell_records()) == [real(target)]
    assert harness_setup.setup() == 0
    assert others() == before and config_path().is_symlink()
    assert "features" not in tomllib.loads(target.read_text()) and shell_records() == {}
    assert _kept(target.read_text())[:2] == _kept(THEIRS)


def _meanwhile(monkeypatch, act) -> list:
    """Run `act` once just before the next removal first takes turns' lock. Returns a list
    that holds one entry once it ran."""
    ran: list[str] = []

    def once() -> None:
        if not ran:
            ran.append("locking")
            act()

    for name in ("lock", "edit_toml"):
        def takes(*args, _real=getattr(core_files, name), **given):
            once()
            return _real(*args, **given)

        monkeypatch.setattr(core_files, name, takes)
    return ran


def test_a_true_the_user_saves_during_a_removal_stays(turns_env, codex_home, monkeypatch):
    path = old_line()
    theirs = "[features]\nunified_exec_tty = true # mine\n"
    ran = _meanwhile(monkeypatch, lambda: path.write_text(theirs))
    assert codex_user.take_switches() == ([], [])
    assert ran == ["locking"] and path.read_text() == theirs and shell_records() == {}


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
