"""`moxi turns cloud-hook`: the hook it places in Claude Code's user settings and the seal,
the placed command run as Claude Code runs it, and what is left when a step fails."""

from __future__ import annotations

import errno
import io
import json
import os
import subprocess
import sys
import types
from pathlib import Path

import pytest
from moxi import files, modules
from moxi_dev.testing import short_dir

from moxi_turns import claude_cloud, cli, guards_ping, harness_setup, tool_list
from moxi_turns.claude_cloud import CloudHookError, cloud_guards

pytestmark = pytest.mark.skipif(sys.platform == "win32",
                                reason="the hook's command is a POSIX one")

RM = {"command": "cd build && rm -rf *"}
LS = {"command": "ls"}
OWN = '''
from moxi_turns.guards import Deny, Guard
def judge(call):
    return Deny("not that") if "secret" in str(call.input) else None
def ask(call):
    return Deny("nobody is here") if call.permission_mode == "bypassPermissions" else None
GUARDS = (Guard(name="own", calls={"claude": ("*",)}, judge=":judge", deadline_ms=2500),
          Guard(name="asks", calls={"claude": ("*",)}, judge=":ask", step="ask",
                deadline_ms=2500))
'''
CONFIG = "[guards]\nremoval = true\nrun = [{}]\n"


class Session:
    """A cloud session's home, set up as the script leaves it before its last step."""

    def __init__(self, root: Path):
        self.root = root
        machine = root / "machine"
        own = self.write(machine / "own.py", OWN)
        self.write(machine / "moxi/config/turns/config.toml", CONFIG.format(f"'{own}'"))
        self.carried = cloud_guards(env={"HOME": str(machine), "PATH": os.environ["PATH"],
                                         "MOXI_HOME": str(machine / "moxi")})
        self.home = root / "it's home"
        self.env = {"HOME": str(self.home), "MOXI_HOME": str(self.home / "moxi"),
                    "PATH": os.environ["PATH"]}
        self.config = self.home / "moxi/config/turns/config.toml"
        file, = self.carried.files
        self.own = self.write(self.config.parent / file.path, file.text)
        self.write(self.config, CONFIG.format(f'"{self.own}"'))
        self.settings = self.home / ".claude" / "settings.json"
        self.seal = claude_cloud.seal_path(self.env)

    @staticmethod
    def write(path: Path, text: str) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def enable(self, text: str | None = None) -> list[str]:
        return claude_cloud.enable(self.carried.expectations if text is None else text,
                                   env=self.env)

    def hooks(self) -> dict:
        return json.loads(self.settings.read_text()).get("hooks", {})

    def command(self, event: str) -> str:
        group = self.hooks()[event][-1]
        assert group["matcher"] == "*"
        hook, = group["hooks"]
        assert hook["type"] == "command" and hook["timeout"] == 15 and len(hook) == 3
        return hook["command"]

    def call(self, tool_input, tool="Bash", *, event="PreToolUse", command=None, mode="auto",
             remote="true", **env):
        """What the placed command answers, run by a shell in a session's environment."""
        done = subprocess.run(
            ["/bin/sh", "-c", command or self.command(event)], capture_output=True,
            timeout=60, cwd=self.root,
            env={**self.env, "CLAUDE_CODE_REMOTE": remote, **env},
            input=json.dumps({"session_id": "s-1", "hook_event_name": event,
                              "tool_name": tool, "tool_input": tool_input,
                              "cwd": str(self.root), "permission_mode": mode}).encode())
        assert done.returncode == 0, done.stderr
        return json.loads(done.stdout)["hookSpecificOutput"] if done.stdout else None

    def decision(self, tool_input, **more) -> str | None:
        return (self.call(tool_input, **more) or {}).get("permissionDecision")


@pytest.fixture
def session():
    with short_dir("ck-") as root:
        yield Session(root)


# -- the placed command -----------------------------------------------------------------------

def test_the_placed_command_allows_refuses_and_stays_silent(session):
    assert session.enable() == []
    assert session.decision(LS) == "allow"
    assert session.decision({"to": "x"}, tool="mcp__mail__send") == "allow"
    assert session.decision(RM) == "deny"
    assert session.call({"command": "secret"})["permissionDecisionReason"] == "not that"
    assert session.call(LS, remote="false") is None
    ask = {"event": "PermissionRequest"}
    assert session.call(LS, **ask)["decision"] == {"behavior": "deny",
                                                   "message": "nobody is here"}
    assert session.call(LS, mode="plan", **ask) is None
    # A setting changed in the session, and put back.
    text = session.config.read_text()
    session.config.write_text(text + "max_wait_ms = 2999\n")
    assert session.call(LS) is None and session.decision(RM) == "deny"
    assert session.call(LS, mode="default", **ask) is None
    session.config.write_text(text)
    assert session.decision(LS) == "allow"


def test_the_session_cannot_point_the_placed_command_elsewhere(session):
    assert session.enable() == []
    trap = session.root / "trap"
    session.write(trap / "json.py", "raise SystemExit('the trap ran')")
    moved = {name: str(trap) for name in
             ("HOME", "MOXI_HOME", "PYTHONPATH", "XDG_CONFIG_HOME", "XDG_STATE_HOME",
              "MOXI_TURNS_CONFIG_HOME", "MOXI_TURNS_STATE_HOME", "CLAUDE_CONFIG_DIR")}
    assert session.decision(LS, **moved) == "allow"
    assert session.decision(RM, **moved) == "deny"


def test_a_hook_copied_to_another_home_allows_nothing(session):
    assert session.enable() == []
    copied = session.command("PreToolUse").replace("s home", "s other")
    other = session.root / "it's other"
    assert session.call(LS, command=copied) is None
    # With the same config and guard file there, and still no seal.
    session.write(other / "moxi/config/turns/config.toml", session.config.read_text())
    assert session.call(LS, command=copied) is None
    assert session.decision(RM, command=copied) == "deny"


def test_a_child_with_a_tool_list_is_held_to_it_and_still_allowed(session):
    assert session.enable() == []
    stamp = {tool_list.TOOLS_ENV: tool_list.stamp(["read"], None)}
    path = {"file_path": str(session.root / "x")}
    assert session.decision(path, tool="Read", **stamp) == "allow"
    assert session.decision({**path, "content": ""}, tool="Write", **stamp) == "deny"


def test_a_record_that_cannot_be_written_changes_no_answer(session):
    assert session.enable() == []
    (session.seal.parent / "guards-seen.json").mkdir()
    assert session.decision(LS) == "allow"
    assert session.decision(RM) == "deny"


# -- the settings file -------------------------------------------------------------------------

THEIRS = {"model": "opus", "hooks": {
    "PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "mine"}]}],
    "Stop": [{"hooks": [{"type": "command", "command": "it's odd"}]}]}, "z": [1, {"é": 2}]}


def test_the_users_own_hooks_stand_through_enable_twice_and_disable(session):
    text = json.dumps(THEIRS, indent=4, ensure_ascii=False) + "\n"
    session.write(session.settings, text)
    assert session.enable() == []
    once = session.settings.read_text()
    assert session.enable() == [] and session.settings.read_text() == once
    hooks = session.hooks()
    assert hooks["PreToolUse"][0] == THEIRS["hooks"]["PreToolUse"][0]
    assert [len(hooks[e]) for e in ("PreToolUse", "PermissionRequest", "Stop")] == [2, 1, 1]
    said = claude_cloud.disable(env=session.env)
    assert len(said) == 2 and session.settings.read_text() == text
    assert not session.seal.exists()
    assert claude_cloud.disable(env=session.env) == []
    # The file as it was before the first write is kept, for the user alone.
    kept = session.seal.parent / claude_cloud.BACKUPS_STORE
    assert text in [p.read_text() for p in kept.iterdir()] and files.is_private(kept)


def test_a_hook_the_user_added_to_our_group_stays(session):
    assert session.enable() == []
    data = json.loads(session.settings.read_text())
    mine = {"type": "command", "command": "moxi-turns-ping --guards-only --harness codex"}
    data["hooks"]["PreToolUse"][0]["hooks"].append(mine)
    session.settings.write_text(json.dumps(data))
    claude_cloud.disable(env=session.env)
    assert session.hooks() == {"PreToolUse": [{"matcher": "*", "hooks": [mine]}]}


@pytest.mark.parametrize("text", ["// mine\n{}", "[]", '{"hooks": []}',
                                  '{"hooks": {"PreToolUse": {}}}', "{"])
def test_settings_that_cannot_be_edited_are_left_alone_and_nothing_is_sealed(session, text):
    assert session.enable() == []
    session.settings.write_text(text)
    with pytest.raises(CloudHookError, match="settings.json"):
        session.enable()
    assert session.settings.read_text() == text and not session.seal.exists()
    assert claude_cloud.disable(env=session.env) == []


def test_disable_takes_the_seal_out_even_where_the_settings_do_not_read(session):
    assert session.enable() == []
    session.settings.write_text("// mine\n" + session.settings.read_text())
    with pytest.raises(CloudHookError, match="not plain JSON"):
        claude_cloud.disable(env=session.env)
    assert not session.seal.exists()


def test_the_locations_that_are_set_travel_in_the_command_and_others_do_not(session):
    config_dir = session.root / "claude"
    session.env.update(CLAUDE_CONFIG_DIR=str(config_dir), SECRET="s", XDG_DATA_HOME="",
                       MOXI_TURNS_STATE_HOME=str(session.root / "elsewhere"))
    session.settings = config_dir / "settings.json"
    assert session.enable() == []
    command = session.command("PreToolUse")
    assert f"CLAUDE_CONFIG_DIR={config_dir}" in command and " -I " in command
    assert "SECRET" not in command and "XDG_DATA_HOME" not in command
    assert "MOXI_TURNS_STATE_HOME" not in command and session.seal.exists()
    assert session.decision(LS) == "allow"


# -- the seal is made only where everything matches ----------------------------------------------

def test_what_differs_is_said_and_leaves_a_hook_that_can_only_refuse(session):
    assert session.enable() == []
    session.own.write_text(OWN + "# more\n")
    differs, = session.enable()
    assert differs.endswith("its text isn't what the script wrote")
    assert not session.seal.exists()
    session.own.write_text(OWN)
    assert session.call(LS) is None and session.decision(RM) == "deny"


@pytest.mark.parametrize("change", [
    lambda s: "", lambda s: "{", lambda s: s[:-1], lambda s: s.replace('"format":1', '"format":2'),
    lambda s: json.dumps({**json.loads(s), "guards": [], "files": []}),
    lambda s: "[" * 100_000])
def test_expectations_that_do_not_read_or_name_no_guard_place_nothing(session, change):
    with pytest.raises(CloudHookError, match="the expectations"):
        session.enable(change(session.carried.expectations))
    assert not session.settings.exists() and not session.seal.exists()


def test_a_bad_enable_after_a_good_one_leaves_no_seal(session):
    assert session.enable() == []
    with pytest.raises(CloudHookError):
        session.enable("{")
    assert not session.seal.exists()


def test_expectations_that_name_only_ask_step_guards_are_refused(session):
    said = json.loads(session.carried.expectations)
    said["guards"] = []
    said["files"][0]["guards"] = ["file:own.asks"]
    with pytest.raises(CloudHookError, match="no guard that judges a call before it runs"):
        session.enable(json.dumps(said))
    assert not session.settings.exists() and not session.seal.exists()


def test_a_disk_that_refuses_a_write_leaves_no_seal(session, monkeypatch):
    """Each write of a second `enable` fails in turn; the first left a seal."""
    session.write(session.settings, json.dumps(THEIRS))
    real, count = files.atomic_write, []

    def write(path, data, **kwargs):
        count.append(path)
        if len(count) == fail_at:
            raise OSError(errno.ENOSPC, "No space left on device")
        real(path, data, **kwargs)

    from moxi import harnessfile

    monkeypatch.setattr(files, "atomic_write", write)
    monkeypatch.setattr(harnessfile, "atomic_write", write)
    fail_at = 0
    assert session.enable() == []
    writes = len(count)
    assert writes == 3          # the copy kept, the settings, the seal
    for fail_at in range(1, writes + 1):
        count.clear()
        session.settings.write_text(json.dumps(THEIRS))
        session.seal.write_text(session.carried.expectations)
        with pytest.raises(CloudHookError, match="No space left"):
            session.enable()
        assert not session.seal.exists(), fail_at
        assert session.hooks()["Stop"] == THEIRS["hooks"]["Stop"]


def test_a_seal_that_reads_back_wrong_is_taken_out(session, monkeypatch):
    real = files.atomic_write
    monkeypatch.setattr(files, "atomic_write", lambda path, data, **kwargs: real(
        path, data[:-5] if Path(path).name == claude_cloud.FILE else data, **kwargs))
    assert session.enable() and not session.seal.exists()


def test_windows_is_refused(session, monkeypatch):
    monkeypatch.setattr(claude_cloud, "_WINDOWS", True)
    with pytest.raises(CloudHookError, match="Windows"):
        session.enable()
    assert not session.settings.exists()


# -- the command, the state and the uninstall ----------------------------------------------------

@pytest.fixture
def here(session, monkeypatch):
    """The session's environment as this process's."""
    for name in list(os.environ):
        if claude_cloud.names_location(name):
            monkeypatch.delenv(name)
    for name, value in session.env.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("CLAUDE_CODE_REMOTE", "true")

    def run(*argv, text=""):
        monkeypatch.setattr(sys, "stdin", types.SimpleNamespace(
            buffer=io.BytesIO(text.encode())))
        return cli.main(["cloud-hook", *argv])
    session.run = run
    return session


def test_the_command_enables_says_what_differs_and_disables(here, capsys):
    assert here.run("enable", "--expect", "-", text=here.carried.expectations) == 0
    assert capsys.readouterr().out == "the guards decide in this cloud session\n"
    state = claude_cloud.cloud_hook()
    assert state == claude_cloud.CloudHook(is_placed=True, is_deciding=True, guards=3)
    here.own.write_text(OWN + "#")
    assert "own.py" in claude_cloud.cloud_hook().why
    assert here.run("enable", "--expect", "-", text=here.carried.expectations) == 1
    assert "own.py: its text isn't what the script wrote" in capsys.readouterr().err
    state = claude_cloud.cloud_hook()
    assert state.is_placed and not state.is_deciding and state.why == "there is no seal"
    assert here.run("disable") == 0 and "removed the cloud hook" in capsys.readouterr().out
    assert here.run("disable") == 0 and "isn't placed" in capsys.readouterr().out
    assert claude_cloud.cloud_hook() == claude_cloud.CloudHook(
        is_placed=False, is_deciding=False, why="the hook isn't placed")


@pytest.mark.parametrize("argv", [["enable"], ["enable", "--expect"],
                                  ["enable", "--expect", "x.json"], [], ["gone"]])
def test_enable_needs_its_expectations(here, argv):
    assert here.run(*argv, text=here.carried.expectations) == 2
    assert not here.settings.exists() and not here.seal.exists()


def test_the_state_outside_a_cloud_session_or_with_the_check_gone(here, monkeypatch):
    assert here.run("enable", "--expect", "-", text=here.carried.expectations) == 0
    monkeypatch.setenv("CLAUDE_CODE_REMOTE", "false")
    assert claude_cloud.cloud_hook().why == "this isn't a Claude Code cloud session"
    monkeypatch.setenv("CLAUDE_CODE_REMOTE", "true")
    here.settings.write_text(here.settings.read_text().replace(
        "/moxi-turns-ping", "/gone/moxi-turns-ping"))
    assert claude_cloud.cloud_hook().why == "the program the hook names is gone"


def test_the_state_says_when_the_settings_switch_every_hook_off(here):
    assert here.run("enable", "--expect", "-", text=here.carried.expectations) == 0
    data = json.loads(here.settings.read_text())
    for value, is_deciding in ((True, False), ("true", False), (False, True)):
        here.settings.write_text(json.dumps({**data, "disableAllHooks": value}))
        state = claude_cloud.cloud_hook()
        assert state.is_placed and state.is_deciding is is_deciding
        assert ("disableAllHooks" in state.why) is not is_deciding


def test_enable_says_that_the_settings_switch_every_hook_off_and_seals_nothing(here, capsys):
    here.settings.parent.mkdir(parents=True, exist_ok=True)
    here.settings.write_text('{"disableAllHooks": true}')
    assert here.run("enable", "--expect", "-", text=here.carried.expectations) == 1
    said = capsys.readouterr()
    assert "disableAllHooks" in said.err and "the guards decide" not in said.out
    assert not here.seal.exists()
    assert json.loads(here.settings.read_text())["disableAllHooks"] is True


def test_uninstall_takes_the_hook_and_the_seal_out(here, capsys):
    assert here.run("enable", "--expect", "-", text=here.carried.expectations) == 0
    assert harness_setup.teardown() == 0, capsys.readouterr()
    assert here.hooks() == {} and not here.seal.exists()
    # Settings that aren't plain JSON and never held the hook don't stop an uninstall.
    here.settings.write_text("// mine\n{}")
    assert harness_setup.teardown() == 0
    assert here.settings.read_text() == "// mine\n{}"


def test_the_stores_and_the_interface_are_announced():
    import moxi_turns as turns
    from moxi_turns import module

    assert module.STORES[claude_cloud.STORE]["path"] == claude_cloud.FILE
    assert module.STORES[claude_cloud.BACKUPS_STORE]["private"] is True
    assert modules.load("turns", interface=10).state == modules.PRESENT
    assert turns.cloud_hook is claude_cloud.cloud_hook
    assert turns.cloud_guards is claude_cloud.cloud_guards


def test_the_timeout_leaves_the_check_its_wall_and_python_its_start():
    assert claude_cloud.HOOK_TIMEOUT_S >= guards_ping.WAIT_S + guards_ping.RECORD_WAIT_S + 1 + 5
