"""Every session comms launches is told in its layer one which comms to run, by absolute
path, in the same words on every harness.

Codex and OpenCode write layer one themselves and always carried the line. A Claude
session gets layer one from comms' listener: the wrapper stamps its own comms command
into the session's environment (`MOXI_COMMS_COMMAND`) and the listener renders the line
from it. A session an older wrapper started carries no stamp and gets the listener's
own install; with neither, the line is left out.
"""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
from types import SimpleNamespace

import pytest
from conftest import LAUNCHES, wait_until

import moxi_turns
from moxi_comms import context, listener
from moxi_comms.adapters import codex, codex_wrapper, session, shim_roster
from moxi_comms.adapters import opencode_wrapper
from moxi_comms.context import CONTEXT_BLOCK
from moxi_dev.testing import PROC_WAIT_S

COMMAND = "/x/bin/moxi comms"
LINE = ("Run every comms verb with /x/bin/moxi comms (this agent's own comms install). "
        "A bare `moxi comms` on your shell's PATH may be a different install.")


def event(name, *, env=None):
    return moxi_turns.SessionEvent(event=name, harness="claude", session_id="s-1",
                                   env=dict(env or {}))


def session_env(name="reviewer", sid="pl1", **extra) -> dict:
    """A launched session's environment: the stamps and its claim socket."""
    s = session.Session(sid, name=name, scope="proj-a", project="proj-a")
    s.write()
    return dict(s.env(), **extra)


# ------------------------------------------------------------------- the listener

def test_the_listener_names_the_stamped_comms_in_a_claude_sessions_layer_one(rig):
    rig.shim(name="planner", scope="proj-a")
    text = listener.answer(event("start", env=session_env(MOXI_COMMS_COMMAND=COMMAND)))
    assert "Run every comms verb with /x/bin/moxi comms" in text
    block, line, roster = text.split("\n\n", 2)
    assert (block, line) == (CONTEXT_BLOCK, LINE), "the block, then the path line"
    assert roster.startswith(shim_roster.LABEL) and "planner@proj-a" in roster


@pytest.mark.parametrize(("path_class", "reason"), [
    (context.DIFFERENT, "selects a different install"),
    (context.UNAVAILABLE, "is unavailable in this agent shell"),
])
def test_a_classified_claude_stamp_gets_the_specific_path_line(
        rig, capsys, path_class, reason):
    rig.daemon.stop()
    env = session_env(MOXI_COMMS_COMMAND=COMMAND, MOXI_COMMS_PATH_CLASS=path_class)
    text = listener.answer(event("start", env=env))
    assert f"Run every comms verb with {COMMAND}; bare `moxi` {reason}." in text
    assert "this agent's own comms install" not in text
    capsys.readouterr()


def test_a_positive_same_class_names_bare_moxi_and_adds_no_path_line(rig, capsys):
    rig.daemon.stop()
    env = session_env(MOXI_COMMS_COMMAND=context.BARE_COMMS,
                      MOXI_COMMS_PATH_CLASS=context.SAME)
    text = listener.answer(event("start", env=env))
    assert text == f"{CONTEXT_BLOCK}\n\n{shim_roster.OFFLINE}"
    capsys.readouterr()


def test_tools_only_keeps_no_shell_line_without_a_path_line():
    text = context.layer_one("roster", comms=COMMAND, form=context.TOOLS_ONLY,
                             path_class=context.DIFFERENT)
    assert text.endswith(context.NO_SHELL_LINE)
    assert "Run every comms verb" not in text


def test_the_offline_branch_carries_the_line_too(rig, capsys):
    rig.daemon.stop()
    text = listener.answer(event("start", env=session_env(MOXI_COMMS_COMMAND=COMMAND)))
    assert text == f"{CONTEXT_BLOCK}\n\n{LINE}\n\n{shim_roster.OFFLINE}"
    capsys.readouterr()


def test_the_line_follows_the_director_sentence(rig, capsys):
    rig.daemon.stop()
    env = session_env(MOXI_COMMS_COMMAND=COMMAND, MOXI_COMMS_DIRECTORS="lead")
    text = listener.answer(event("start", env=env))
    assert text == (f"{context.layer_one_block(['lead'])}\n\n{LINE}\n\n"
                    f"{shim_roster.OFFLINE}")
    capsys.readouterr()


def test_with_no_stamp_the_line_names_the_listeners_own_install(rig, capsys, monkeypatch):
    """A session an older wrapper started: the fallback is this process's comms."""
    monkeypatch.setattr(shim_roster, "own_comms", lambda: "/endpoint/bin/moxi comms")
    rig.daemon.stop()
    env = session_env()
    env.pop("MOXI_COMMS_COMMAND", None)
    text = listener.answer(event("start", env=env))
    assert "Run every comms verb with /endpoint/bin/moxi comms (" in text
    capsys.readouterr()


def test_with_neither_the_line_names_the_bare_verb(rig, capsys, monkeypatch):
    """No stamp and no moxi script: the line names `moxi comms`, as Codex's and OpenCode's do."""
    monkeypatch.setattr(shim_roster, "own_comms", lambda: None)
    rig.daemon.stop()
    env = session_env()
    env.pop("MOXI_COMMS_COMMAND", None)
    text = listener.answer(event("start", env=env))
    bare = context.MOXI_COMMS_PATH_LINE.format(comms=context.BARE_COMMS)
    assert text == f"{CONTEXT_BLOCK}\n\n{bare}\n\n{shim_roster.OFFLINE}"
    capsys.readouterr()


def test_prompt_deltas_carry_no_path_line(rig):
    rig.shim(name="planner", scope="proj-a")
    env = session_env(MOXI_COMMS_COMMAND=COMMAND)
    listener.answer(event("start", env=env))
    rig.shim(name="curator", scope="proj-a")
    delta = listener.answer(event("prompt", env=env))
    assert "curator@proj-a" in delta and "Run every comms verb" not in delta


# ------------------------------------------------------------------- one copy

def test_the_line_and_own_comms_are_held_once_in_context():
    assert codex.MOXI_COMMS_PATH_LINE is context.MOXI_COMMS_PATH_LINE
    assert codex.BARE_COMMS == opencode_wrapper.BARE_COMMS == context.BARE_COMMS == "moxi comms"
    assert context.MOXI_COMMS_PATH_LINE.format(comms=COMMAND) == LINE


def test_absolute_command_forms_are_for_the_agent_shell():
    posix = context.format_comms_command("/my env/it's/moxi", context.POSIX)
    powershell = context.format_comms_command("C:\\my env\\it's\\moxi.exe",
                                              context.POWERSHELL)
    cmd = context.format_comms_command(r"C:\my env\moxi.exe", context.CMD)
    assert posix == "'/my env/it'\"'\"'s/moxi' comms"
    assert powershell == "& 'C:\\my env\\it''s\\moxi.exe' comms"
    assert cmd == '"C:\\my env\\moxi.exe" comms'


def test_only_a_positive_same_script_identity_uses_the_bare_command(tmp_path):
    own = tmp_path / "moxi"
    own.write_text("")
    same = context.comms_command(str(own), context.POSIX, str(own))
    different = context.comms_command(str(own), context.POSIX, str(tmp_path / "other"))
    unavailable = context.comms_command(str(own), context.POSIX, None)
    assert same == context.CommsCommand(context.BARE_COMMS, context.SAME)
    assert different.path_class == context.DIFFERENT and different.command != context.BARE_COMMS
    assert unavailable.path_class == context.UNAVAILABLE


def test_codex_and_opencode_layer_one_and_its_hash_are_unchanged():
    """Pinned: neither harness's text, nor the hash a Codex thread records of it, changes
    unless layer one's own wording does."""
    assert codex.layer_one_text(None, COMMAND) == \
        f"{CONTEXT_BLOCK}\n\n{LINE}\n\n{shim_roster.OFFLINE}"
    assert codex.layer_one_hash(COMMAND) == "a8e2ddc226e8f99b"
    assert codex.layer_one_hash(COMMAND, directors=("lead",)) == "9916f40fadef7c13"
    assert codex.layer_one_hash() == "25ccbbd32bdd27d6"


# ------------------------------------------------------------------- the wrapper's stamp

def test_stamped_env_scrubs_an_inherited_comms_command():
    env = session.stamped_env({"MOXI_COMMS_COMMAND": "/other/bin/moxi comms",
                               "MOXI_COMMS_PATH_CLASS": "different",
                               "PATH": "/bin"}, name="x")
    assert "MOXI_COMMS_COMMAND" not in env
    assert "MOXI_COMMS_PATH_CLASS" not in env
    assert {"MOXI_COMMS_COMMAND", "MOXI_COMMS_PATH_CLASS"} <= \
        set(session.INHERITED_COMMS_ENV)


def test_a_session_carries_its_wrappers_command_and_never_an_inherited_one():
    s = session.Session("pl2", name="x", project="proj-a", comms=COMMAND,
                        path_class=context.DIFFERENT)
    env = s.env({"MOXI_COMMS_COMMAND": "/other/bin/moxi comms",
                 "MOXI_COMMS_PATH_CLASS": context.SAME})
    assert env["MOXI_COMMS_COMMAND"] == COMMAND
    assert env["MOXI_COMMS_PATH_CLASS"] == context.DIFFERENT
    bare = session.Session("pl3", name="x", project="proj-a")
    assert "MOXI_COMMS_COMMAND" not in bare.env({"MOXI_COMMS_COMMAND": "/other"})
    assert "MOXI_COMMS_PATH_CLASS" not in bare.env({"MOXI_COMMS_PATH_CLASS": "same"})


@pytest.fixture
def fake_claude(tmp_path):
    out = tmp_path / "claude.out"
    script = tmp_path / "claude"
    script.write_text(textwrap.dedent(f"""\
        #!/bin/sh
        echo "command $MOXI_COMMS_COMMAND" >> {out}
        echo "class $MOXI_COMMS_PATH_CLASS" >> {out}
        """))
    script.chmod(0o755)
    return script, out


@LAUNCHES
def test_the_claude_wrapper_stamps_its_own_comms_command(rig, fake_claude):
    script, out = fake_claude
    code = ("from moxi_comms.adapters import session; raise SystemExit(session.main("
            f"['--name', 'stamped', '--claude', {str(script)!r}]))")
    # The suite may start with another install's moxi first on PATH, or with none.
    scripts_dir = os.path.dirname(context.own_script())
    path = f"{scripts_dir}{os.pathsep}{os.environ.get('PATH', '')}"
    env = dict(os.environ, PATH=path, MOXI_COMMS_COMMAND="/inherited/bin/moxi comms")
    proc = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True,
                          text=True, timeout=30)
    assert proc.returncode == 0, proc.stderr
    assert wait_until(lambda: out.exists(), timeout=PROC_WAIT_S)
    assert out.read_text().splitlines() == ["command moxi comms", "class same"]


def test_claude_with_no_own_script_stamps_nothing_and_keeps_the_listener_fallback():
    assert session._claude_comms(find_script=lambda _name: (_ for _ in ()).throw(
        FileNotFoundError())) is None


@pytest.mark.parametrize(("found", "path_class"), [
    ("/other/moxi", context.DIFFERENT),
    (None, context.UNAVAILABLE),
])
def test_the_claude_wrapper_classifies_a_different_or_unavailable_moxi(
        found, path_class):
    choice = session._claude_comms(
        {"PATH": "/agent/bin"}, find_script=lambda _name: "/this/moxi",
        which=lambda _name, path=None: found)
    assert choice == context.CommsCommand("/this/moxi comms", path_class)


@pytest.mark.parametrize(("found", "path_class"), [
    ("/this/moxi", context.SAME),
    ("/other/moxi", context.DIFFERENT),
    (None, context.UNAVAILABLE),
])
def test_each_wrapper_uses_the_shared_classifier(found, path_class, monkeypatch):
    own = "/this/moxi"
    result = SimpleNamespace(shell=SimpleNamespace(kind=context.POSIX), path=found)
    monkeypatch.setattr(opencode_wrapper, "_binary", lambda _env: "opencode")
    agent = SimpleNamespace(env=lambda: {"PATH": "/bin"})
    codex_choice = codex_wrapper._codex_comms(
        agent, find_script=lambda _name: own, lookup=lambda _env: result)
    agent = SimpleNamespace(env=lambda: {"PATH": "/bin"})
    opencode_choice = opencode_wrapper._opencode_comms(
        agent, find_script=lambda _name: own, lookup=lambda _binary, _version, _env: result)
    assert codex_choice.path_class == opencode_choice.path_class == path_class
