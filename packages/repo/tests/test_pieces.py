"""Declarations, the context a piece is given, and `--set` planning, without git."""

from __future__ import annotations

import os
import shutil
import sys

import pytest

from moxi_repo import pieces
from moxi_repo.pieces import DeclarationError, HookContext, PushUpdate

GOOD = {"event": "pre-commit", "target": "pkg.mod:fn", "fail": "closed"}


def refused(entry: str, value) -> str:
    with pytest.raises(DeclarationError) as caught:
        pieces.check(entry, value)
    return caught.value.reason


def test_a_good_declaration_and_its_defaults():
    piece = pieces.check("demo.secret-gate", GOOD)
    assert (piece.id, piece.module, piece.name) == ("demo/secret-gate", "demo", "secret-gate")
    assert (piece.order, piece.doc, piece.settings) == (50, "", {})
    assert piece.registration() == {"event": "pre-commit", "target": "pkg.mod:fn",
                                    "fail": "closed", "order": "50"}
    full = dict(GOOD, order=0, doc="One line.", settings={"tag-pattern": "multi",
                                                          "x2": "one"})
    assert pieces.check("demo.gate", full).order == 0
    assert pieces.check("demo.gate", dict(GOOD, order=99)).order == 99


@pytest.mark.parametrize("entry", ["demo", "Demo.gate", "demo.Gate", "demo.gate_x",
                                   "demo.-gate", "demo.gate-", "de-mo.gate", ".gate", "demo."])
def test_bad_entry_names(entry):
    assert "is not <module>.<name>" in refused(entry, GOOD)


@pytest.mark.parametrize("value, says", [
    (["event"], "the declaration is a list, not a table"),
    (dict(GOOD, when="now"), "unknown key 'when'"),
    (dict(GOOD, event="pre-receive"), "event 'pre-receive' is not a client-side git event"),
    ({k: v for k, v in GOOD.items() if k != "event"}, "event None"),
    (dict(GOOD, target="pkg.mod.fn"), "is not package.module:function"),
    (dict(GOOD, target="pkg.mod:fn()"), "is not package.module:function"),
    (dict(GOOD, target=3), "is not package.module:function"),
    (dict(GOOD, fail="soft"), "fail 'soft' is not"),
    ({k: v for k, v in GOOD.items() if k != "fail"}, "fail None is not"),
    (dict(GOOD, order=-1), "order -1 is not a whole number from 0 to 99"),
    (dict(GOOD, order=100), "order 100 is not"),
    (dict(GOOD, order=True), "order True is not"),
    (dict(GOOD, order="5"), "order '5' is not"),
    (dict(GOOD, order=5.0), "order 5.0 is not"),
    (dict(GOOD, doc="two\nlines"), "doc is not one line"),
    (dict(GOOD, settings=["a"]), "settings is not a table"),
    (dict(GOOD, settings={"a": "many"}), "setting 'a': 'many' is not"),
    (dict(GOOD, settings={"tag_pattern": "one"}), "setting 'tag_pattern': a setting's name"),
    (dict(GOOD, settings={"9lives": "one"}), "setting '9lives'"),
    (dict(GOOD, settings={"order": "one"}), "is a key of the registration itself"),
    (dict(GOOD, settings={"recorded": "one"}), "is a key of the registration itself"),
    (dict(GOOD, settings={"enabled": "one"}), "is a key of the registration itself"),
    (dict(GOOD, settings={"tagPattern": "one"}), "setting 'tagPattern': a setting's name"),
])
def test_bad_declarations_name_the_key(value, says):
    assert says in refused("demo.gate", value)


def test_message_path_is_the_message_events_absolute_first_argument():
    ctx = HookContext("commit-msg", (".git/COMMIT_EDITMSG",))
    assert ctx.message_path == os.path.abspath(".git/COMMIT_EDITMSG")
    assert HookContext("prepare-commit-msg", ("/m", "message")).message_path == (
        os.path.abspath("/m"))
    assert HookContext("commit-msg").message_path is None
    assert HookContext("pre-commit", ("x",)).message_path is None
    assert HookContext("post-merge", ("0",)).message_path is None


def test_updates_are_pre_pushs_ref_lines():
    a, z = "a" * 40, "0" * 40
    stdin = (f"refs/heads/main {a} refs/heads/main {z}\n"
             f"(delete) {z} refs/heads/old {a}\n"
             "a short line\n").encode()
    ctx = HookContext("pre-push", ("origin", "/r.git"), stdin)
    assert ctx.updates == (PushUpdate("refs/heads/main", a, "refs/heads/main", z),
                           PushUpdate("(delete)", z, "refs/heads/old", a))
    assert HookContext("pre-push").updates == ()
    assert HookContext("post-rewrite", (), stdin).updates == ()


def test_outcomes():
    assert pieces.Outcome.ok() == pieces.Outcome("ok")
    refuse = pieces.Outcome.refuse("no", "because")
    assert (refuse.kind, refuse.lines) == ("refuse", ("no", "because"))
    assert pieces.Outcome.notice(3).lines == ("3",)
    assert pieces.Outcome.record("r") != pieces.Outcome.notice("r")


def _piece(entry: str, settings: dict) -> pieces.Piece:
    return pieces.check(entry, dict(GOOD, settings=settings))


def test_plan_sets_edges():
    gate = _piece("demo.gate", {"refused-name": "multi", "label": "one"})
    other = _piece("demo.other", {"label": "one"})
    assert pieces.plan_sets([gate], ["LABEL=x", "refused-name=a", "Refused-Name=b"]) == {
        "demo/gate": {"label": ["x"], "refused-name": ["a", "b"]}}
    assert pieces.plan_sets([gate], ["label="]) == {"demo/gate": {"label": None}}
    assert pieces.plan_sets([gate], ["label=a=b"]) == {"demo/gate": {"label": ["a=b"]}}
    assert pieces.plan_sets([gate], []) == {}
    for sets, says in [
        (["label"], "write it KEY=VALUE"),
        (["=x"], "write it KEY=VALUE"),
        (["colour=red"], "demo/gate declares no setting named colour"),
        (["label=a", "label=b"], "takes one value for label, not 2"),
        (["refused-name=", "refused-name=a"], "goes alone"),
    ]:
        with pytest.raises(pieces.SetError, match=says):
            pieces.plan_sets([gate], sets)
    with pytest.raises(pieces.SetError, match="both demo/gate and demo/other declare it"):
        pieces.plan_sets([gate, other], ["label=x"])


class _Entry:
    def __init__(self, name: str, value):
        self.name, self.value = name, value

    def load(self):
        return self.value


@pytest.mark.parametrize("copies", [2, 3, 4])
def test_an_id_two_or_more_distributions_declare_is_refused(monkeypatch, copies):
    entries = [_Entry("demo.gate", GOOD) for _ in range(copies)] + [_Entry("demo.lint", GOOD)]
    monkeypatch.setattr(pieces, "extensions", lambda: entries)
    good, bad = pieces.declared()
    assert set(good) == {"demo/lint"}
    assert bad == {"demo/gate": "two distributions declare demo/gate"}


def test_an_id_declared_twice_is_refused_even_when_one_declaration_is_bad(monkeypatch):
    entries = [_Entry("demo.gate", dict(GOOD, fail="soft")), _Entry("demo.gate", GOOD)]
    monkeypatch.setattr(pieces, "extensions", lambda: entries)
    good, bad = pieces.declared()
    assert good == {} and bad == {"demo/gate": "two distributions declare demo/gate"}


def test_a_time_limit_ends_a_hanging_call_in_time(tmp_path, monkeypatch):
    import subprocess
    import sys
    import time

    # An ssh stand-in that hangs well past the limit; nothing leaves the machine.
    hang = tmp_path / "hang.py"
    hang.write_text("import time\ntime.sleep(30)\n", encoding="utf-8")
    monkeypatch.setenv("GIT_SSH_COMMAND", f'"{sys.executable}" "{hang}"'.replace("\\", "/"))
    monkeypatch.setenv("GIT_SSH_VARIANT", "simple")
    ctx = HookContext("pre-push")
    started = time.monotonic()
    with pytest.raises(subprocess.TimeoutExpired):
        ctx.git("ls-remote", "ssh://example.invalid/r.git", timeout_s=2)
    assert time.monotonic() - started < 10


def test_a_piece_s_git_gets_a_copy_of_this_process_s_environment(monkeypatch):
    import subprocess

    seen = []
    real = subprocess.run

    def run(argv, *args, **options):
        seen.append(options.get("env"))
        return real(argv, *args, **options)

    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setenv("MOXI_PIECE_NOTE", "from-the-hook")
    assert HookContext("pre-commit").git("--version").returncode == 0
    assert seen == [dict(os.environ)] and seen[0] is not os.environ


# -- on Windows: the runner looks programs up on PATH alone ---------------------------------

ON_WINDOWS = pytest.mark.skipif(sys.platform != "win32",
                                reason="the lookup changes on Windows only")
VAR = "NoDefaultCurrentDirectoryInExePath"


def _plain_env(path: str) -> dict[str, str]:
    """This process's environment less the variable, `PATH` being `path`, git's folder and
    the system's, with an empty entry at its end."""
    system = os.environ.get("SystemRoot", r"C:\Windows")
    env = {name: value for name, value in os.environ.items() if name.upper() != VAR.upper()}
    git = os.path.dirname(shutil.which("git") or "")
    env["PATH"] = os.pathsep.join([path, git, os.path.join(system, "System32"), system, ""])
    return env


@ON_WINDOWS
def test_the_git_hook_runner_finds_programs_on_path_alone(tmp_path):
    import json
    import subprocess

    work, tools = tmp_path / "work", tmp_path / "tools"
    work.mkdir()
    tools.mkdir()
    system = os.environ.get("SystemRoot", r"C:\Windows")
    shutil.copy(os.path.join(system, "System32", "whoami.exe"), work / "madeupprog.exe")
    code = (
        "import atexit, json, os, runpy, shutil, subprocess, sys\n"
        "def report():\n"
        "    try:\n"
        "        subprocess.run(['madeupprog'], capture_output=True)\n"
        "        bare = 'ran'\n"
        "    except OSError:\n"
        "        bare = 'not found'\n"
        "    print(json.dumps({'which': shutil.which('madeupprog'), 'bare': bare,\n"
        f"                      'held': {VAR!r} in os.environ,\n"
        "                      'path': os.environ['PATH']}))\n"
        "atexit.register(report)\n"
        "sys.argv = ['run', 'post-commit']\n"
        "runpy.run_module('moxi_repo.run', run_name='__main__', alter_sys=True)\n")
    done = subprocess.run([sys.executable, "-I", "-c", code], cwd=work, capture_output=True,
                          text=True, timeout=60, env=_plain_env(str(tools)))
    seen = json.loads(done.stdout.strip().splitlines()[-1])
    assert (seen["which"], seen["bare"], seen["held"]) == (None, "not found", False)
    assert "" not in seen["path"].split(os.pathsep)


@ON_WINDOWS
@pytest.mark.parametrize("timeout_s", [None, 30])
def test_a_piece_s_git_doesn_t_hold_what_the_runner_put_for_itself(tmp_path, timeout_s):
    import subprocess
    from pathlib import Path

    holds = tmp_path / "holds.py"
    holds.write_text(f"import os, sys\nsys.exit(3 if {VAR!r} in os.environ else 0)\n",
                     encoding="utf-8")
    alias = f'alias.holds=!"{Path(sys.executable).as_posix()}" -I "{holds.as_posix()}"'
    code = ("import sys\n"
            "from moxi_repo import pieces, run\n"
            "run.path_alone()\n"
            f"done = pieces.HookContext('pre-commit').git('-c', {alias!r}, 'holds',\n"
            f"                                            timeout_s={timeout_s!r})\n"
            "sys.exit(done.returncode)\n")
    done = subprocess.run([sys.executable, "-I", "-c", code], cwd=tmp_path,
                          capture_output=True, text=True, timeout=60,
                          env=_plain_env(os.path.dirname(sys.executable)))
    assert done.returncode == 0, done.stderr
