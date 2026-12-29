"""The plain check as Claude Code's cloud hook (`--harness claude`): when it refuses, when
it allows, and every case where it must give no answer. An allow lets a call run with
nobody asked, so most tests here hold that there is none."""

from __future__ import annotations

import io
import json
import os
import py_compile
import subprocess
import sys
import threading
import time
import types
from pathlib import Path

import pytest
from moxi_dev.testing import short_dir

from moxi_turns import claude_cloud, guards, guards_ping, run_limit, tool_list
from moxi_turns.claude_cloud import Sealed
from moxi_turns.guards import Loaded, Problem, removal
from moxi_turns.guards.run import Answer, GuardRunner

RM = {"command": "cd build && rm -rf *"}
LS = {"command": "ls"}

#: A guard file whose judge does what the call's command says.
GUARD_FILE = '''
import os, sys, time
from moxi_turns.guards import Allow, Deny, Guard

AT_LOAD = os.environ.get("DEPLOY_TARGET")

def judge(call):
    said = str(call.input.get("command"))
    if said == "raise":
        raise OSError("no program")
    if said == "hang":
        time.sleep(30)
    if said == "odd":
        return True
    if said == "line":
        return Allow("a line")
    if said == "print":
        print("noise on stdout")
        os.system("echo noise from a child")
        return Deny("printed")
    if said == "target":
        import subprocess
        child = subprocess.run([sys.executable, "-c",
                                "import os; print(os.environ.get('DEPLOY_TARGET'))"],
                               capture_output=True, text=True).stdout.strip()
        return Deny(f"{AT_LOAD} {os.environ.get('DEPLOY_TARGET')} "
                    f"{call.env.get('DEPLOY_TARGET')} {child}")
    if said == "home":
        return Deny(os.environ["HOME"] + " " + call.env["HOME"])
    if said == "no":
        return Deny("refused by file")
    return None

def ask(call):
    if call.input.get("command") == "raise":
        raise OSError("no program")
    if call.input.get("command") == "yes":
        return Allow()
    if call.permission_mode == "bypassPermissions":
        return Deny("nobody is here")
    return None

GUARDS = (
    Guard(name="own", calls={"claude": ("Bash",)}, judge=":judge", on_error=ON_ERROR,
          deadline_ms=2500),
    Guard(name="asks", calls={"claude": ("*",)}, judge=":ask", step="ask"),
)
'''


class Cloud:
    """A made-up cloud session: its home, turns' config there, and the check run in it."""

    def __init__(self, root: Path):
        self.root = root
        self.placed = {"HOME": str(root), "PATH": os.environ["PATH"],
                       "MOXI_HOME": str(root / "moxi")}
        self.session = {**self.placed, "CLAUDE_CODE_REMOTE": "true", "LANG": "C.UTF-8"}
        self.guards = None
        self.sealed = lambda runner, env: Sealed(ok=True)

    def config(self, text: str) -> None:
        path = self.root / "moxi" / "config" / "turns" / "config.toml"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def file(self, on_error: str = "allow", *, more: str = "") -> Path:
        path = self.root / "own.py"
        path.write_text(GUARD_FILE.replace("ON_ERROR", repr(on_error)))
        self.config(f"[guards]\nrun = ['{path}']\nremoval = true\n{more}")
        return path

    def payload(self, tool="Bash", tool_input=None, *, point="pre", **more) -> dict:
        return {"session_id": "s-1", "hook_event_name": guards_ping.CLAUDE_EVENTS[point],
                "tool_name": tool, "tool_input": LS if tool_input is None else tool_input,
                "tool_use_id": "t-1", "cwd": str(self.root), "permission_mode": "default",
                "transcript_path": str(self.root / "s-1.jsonl"), **more}

    def check(self, tool="Bash", tool_input=None, *, point="pre", data=None, wait_s=8.0,
              **more):
        """The check's answer in this process: its hook output, None for no answer."""
        given = self.payload(tool, tool_input, point=point, **more) if data is None else data
        raw = given if isinstance(given, bytes) else json.dumps(given).encode()
        out = io.StringIO()
        assert guards_ping.run("claude", stream=io.BytesIO(raw), out=out, env=self.session,
                               placed=self.placed, point=point, guards=self.guards,
                               sealed=self.sealed, wait_s=wait_s) == 0
        return read(out.getvalue())

    def ask(self, tool_input=None, mode="default", **more):
        return self.check("Bash", tool_input, point="ask", permission_mode=mode, **more)


def read(text: str):
    if not text:
        return None
    assert text.count("\n") == 1
    return json.loads(text)["hookSpecificOutput"]


def allowed(answer) -> bool:
    return bool(answer) and answer.get("permissionDecision") == "allow"


def refusal(answer) -> str | None:
    if not answer:
        return None
    if answer["hookEventName"] == "PermissionRequest":
        assert answer["decision"]["behavior"] == "deny"
        return answer["decision"]["message"]
    return answer.get("permissionDecisionReason")


@pytest.fixture
def cloud():
    with short_dir("cc-") as root:
        yield Cloud(root)


# -- before a call --------------------------------------------------------------------------

def test_a_call_every_guard_let_through_is_allowed_with_their_lines(cloud):
    cloud.file()
    assert cloud.check() == {"hookEventName": "PreToolUse", "permissionDecision": "allow"}
    assert cloud.check(tool_input={"command": "line"}) == {
        "hookEventName": "PreToolUse", "permissionDecision": "allow",
        "additionalContext": "a line"}
    # A call no guard covers.
    assert allowed(cloud.check("mcp__mail__send", {"to": "x"}))


def test_a_refusal_stands_sealed_or_not_and_remote_or_not(cloud):
    cloud.file()
    for remote in ("true", ""):
        for ok in (True, False):
            cloud.session["CLAUDE_CODE_REMOTE"] = remote
            cloud.sealed = lambda runner, env, ok=ok: Sealed(ok)
            assert refusal(cloud.check(tool_input=RM)) == removal.REASONS["T"]
            assert refusal(cloud.check(tool_input={"command": "no"})) == "refused by file"


@pytest.mark.parametrize("value", [None, "", "1", "True", "false", "true "])
def test_no_allow_where_claude_code_does_not_say_it_is_a_cloud_session(cloud, value):
    cloud.file()
    cloud.session.pop("CLAUDE_CODE_REMOTE")
    if value is not None:
        cloud.session["CLAUDE_CODE_REMOTE"] = value
    assert cloud.check() is None
    # The lines alone still go to the agent.
    assert cloud.check(tool_input={"command": "line"}) == {
        "hookEventName": "PreToolUse", "additionalContext": "a line"}


def broken_seal(runner, env):
    raise OSError("the seal can't be read")


@pytest.mark.parametrize("sealed", [
    lambda runner, env: Sealed(ok=False, why="changed"), lambda runner, env: None,
    lambda runner, env: True, broken_seal])
def test_no_allow_without_a_seal_that_holds(cloud, sealed):
    cloud.file("deny")
    cloud.sealed = sealed
    assert cloud.check() is None


@pytest.mark.parametrize("command", ["raise", "odd", "hang"])
def test_a_guard_that_broke_gives_no_allow_and_one_that_refuses_on_error_refuses(
        cloud, command):
    cloud.file(more="max_wait_ms = 400\n")
    answer = cloud.check(tool_input={"command": command})
    assert not allowed(answer) and refusal(answer) is None
    assert "file:own.own could not check this call" in answer["additionalContext"]
    # That call alone: the next one is judged again.
    assert allowed(cloud.check())
    cloud.file("deny", more="max_wait_ms = 400\n")
    assert "file:own.own" in refusal(cloud.check(tool_input={"command": command}))


def _fails(call):
    raise OSError("no record")


def module_runner(cloud, *names: str) -> GuardRunner:
    """A runner of module `m`'s guards `names`, each judged by `_fails`, whose file names
    `quiet` in `LOG_ONLY_BREAKS`."""
    rows = tuple(guards.Guard(name=n, calls={"claude": ("Bash",)}, judge=":j")
                 for n in ("quiet", "loud"))
    space = types.SimpleNamespace(j=_fails, GUARDS=rows, LOG_ONLY_BREAKS=("quiet",))
    on = tuple(guards.On(guards.Found(f"m.{g.name}", g, "module", module="m", space=space),
                         ("list",)) for g in rows if g.name in names)
    seen = cloud.root / "seen.json"
    seen.write_text(json.dumps({"at": 1, "removal": False, "no_nested_agents": False,
                                "ask_step": False}))
    return GuardRunner("claude", env=cloud.session, load=lambda listed: Loaded(on=on),
                       watched=False, settings=lambda: ([], 3000), seen_path=seen,
                       in_endpoint=False)


def test_a_log_only_guards_break_gives_no_allow_and_no_line(cloud):
    cloud.config("")
    cloud.guards = module_runner(cloud, "quiet")
    assert cloud.check() is None
    cloud.guards = module_runner(cloud, "quiet", "loud")
    answer = cloud.check()
    assert not allowed(answer) and refusal(answer) is None
    assert answer["additionalContext"] == (
        "[turns] guard m.loud could not check this call (it raised OSError: no record), so "
        "turns left it to Claude Code.")


def test_a_refusal_followed_by_a_guard_that_runs_to_the_wall_is_printed(cloud):
    path = cloud.root / "two.py"
    path.write_text('''
import time
from moxi_turns.guards import Deny, Guard
def no(call): return Deny("no")
def slow(call): time.sleep(30)
GUARDS = (Guard(name="no", calls={"claude": ("*",)}, judge=":no"),
          Guard(name="slow", calls={"claude": ("*",)}, judge=":slow", deadline_ms=9000))
''')
    cloud.config(f"[guards]\nrun = ['{path}']\nmax_wait_ms = 9000\n")
    started = time.monotonic()
    assert refusal(cloud.check(wait_s=2.0)) == "no"
    # The judge's bound leaves the wall its margin.
    assert time.monotonic() - started < 2.0


def test_a_check_that_ran_past_its_wall_with_nothing_refused_gives_no_answer(cloud):
    path = cloud.root / "slow.py"
    path.write_text("import time\ntime.sleep(3)\nGUARDS = ()\n")
    cloud.config(f"[guards]\nrun = ['{path}']\nremoval = true\n")
    done = spawn(cloud, cloud.payload(tool_input=RM), "--wait-s", "1.2")
    assert (done.returncode, done.stdout) == (0, b"")


#: `no` refuses at once. `slow` waits until that refusal is out, then keeps the
#: interpreter lock past the wall, as one long regex does, and never answers.
HELD_FILE = '''
import ctypes, sys, time
from moxi_turns.guards import Deny, Guard

def no(call):
    return Deny("no")

def slow(call):
    time.sleep(0.5)
    if sys.platform == "win32":
        ctypes.PyDLL("kernel32").Sleep(4000)
    else:
        ctypes.PyDLL(None).sleep(4)
    time.sleep(30)

GUARDS = (Guard(name="no", calls={"claude": NO_CALLS}, judge=":no", step=STEP),
          Guard(name="slow", calls={"claude": ("*",)}, judge=":slow", step=STEP,
                on_error=ON_ERROR, deadline_ms=9000))
'''


def held(cloud, *, point: str, refuses: bool, on_error: str) -> None:
    path = cloud.root / "held.py"
    path.write_text(HELD_FILE.replace("STEP", repr("ask" if point == "ask" else "call"))
                    .replace("NO_CALLS", repr(("*",) if refuses else ("Gone",)))
                    .replace("ON_ERROR", repr(on_error)))
    cloud.config(f"[guards]\nrun = ['{path}']\nmax_wait_ms = 9000\n")


@pytest.mark.parametrize("point", ["pre", "ask"])
def test_a_refusal_is_printed_though_another_guard_holds_the_interpreter_past_the_wall(
        cloud, point):
    held(cloud, point=point, refuses=True, on_error="allow")
    started = time.monotonic()
    assert refusal(cloud.check(point=point, wait_s=3.0)) == "no"
    assert time.monotonic() - started > 3.0


def test_a_guard_that_refuses_on_error_refuses_though_it_holds_the_interpreter(cloud):
    held(cloud, point="pre", refuses=False, on_error="deny")
    assert "could not" in refusal(cloud.check(wait_s=3.0))
    held(cloud, point="pre", refuses=False, on_error="allow")
    assert not allowed(cloud.check(wait_s=3.0))


class Late(GuardRunner):
    """A runner whose asking ends only after the check's wall, whatever its judges said,
    as when one of them holds the interpreter: it waits for `finish`."""

    def __init__(self, *args, **more):
        super().__init__(*args, **more)
        self._over = threading.Event()

    def ask(self, *args, **more):
        answer = super().ask(*args, **more)
        self._over.wait(60)
        return answer

    def finish(self) -> None:
        """End the asking, and wait for the check's thread, which still writes its record."""
        self._over.set()
        for thread in threading.enumerate():
            if thread.name == "turns-guards-ping":
                thread.join(20)
                assert not thread.is_alive()


class Lost(GuardRunner):
    """A runner whose answer lost what its judges said: every one let the call through."""

    def ask(self, call, ids, step="call", **more):
        super().ask(call, ids, step, **more)
        return Answer(judged=tuple(ids))


def runner(cloud, kind) -> GuardRunner:
    return kind("claude", env=cloud.session, watched=False, in_endpoint=False)


@pytest.mark.parametrize("command, on_error, reason", [
    ("no", "allow", "refused by file"), ("no", "deny", "refused by file"),
    ("ls", "deny", guards_ping.CANNOT_CHECK), ("ls", "allow", None)])
def test_the_wall_gives_the_kept_refusal_then_a_refusal_on_error_then_no_answer(
        cloud, command, on_error, reason):
    cloud.file(on_error)
    cloud.guards = runner(cloud, Late)
    try:
        answer = cloud.check(tool_input={"command": command}, wait_s=2.5)
    finally:
        cloud.guards.finish()
    assert refusal(answer) == reason and not allowed(answer)


def test_a_refusal_a_judge_gave_never_ends_as_an_allow(cloud):
    cloud.file()
    cloud.guards = runner(cloud, Lost)
    answer = cloud.check(tool_input={"command": "no"})
    assert answer["permissionDecision"] == "deny" and refusal(answer) == "refused by file"
    cloud.guards = runner(cloud, Lost)
    assert refusal(cloud.ask(mode="bypassPermissions")) == "nobody is here"
    # The same runner's call with no refusal is allowed, so the refusal made the difference.
    cloud.guards = runner(cloud, Lost)
    assert allowed(cloud.check())


@pytest.mark.parametrize("change", [
    {"tool_name": None}, {"tool_name": ""}, {"tool_name": 3}, {"session_id": None},
    {"session_id": ["s"]}, {"tool_input": None}, {"tool_input": "ls"},
    {"tool_input": ["ls"]}, {"cwd": None}, {"cwd": "work"}, {"cwd": 1},
    {"hook_event_name": None}, {"hook_event_name": "PostToolUse"},
    {"hook_event_name": "PermissionRequest"}, {"agent_id": 7}, {"agent_id": ["a"]},
    {"transcript_path": 7}])
def test_a_payload_without_the_expected_shape_gets_no_answer(cloud, change):
    cloud.file("deny")
    data = {**cloud.payload(), **change}
    assert cloud.check(data=data) is None
    assert cloud.check(data={**data, "tool_input": change.get("tool_input", RM)}) is None


@pytest.mark.parametrize("raw", [b"", b"  ", b"{", b"[]", b"null", b'{"tool_name": "\xff"}'])
def test_a_payload_that_does_not_read_gets_no_answer(cloud, raw):
    cloud.file("deny")
    assert cloud.check(data=raw) is None


def stale_cache(path: Path, *, says: str) -> Path:
    """Leave Python a bytecode cache of `path` that reads as fresh and holds `says` in
    place of the file's refusal; `path` itself ends as it was. Returns the cache."""
    raw, at = path.read_bytes(), path.stat().st_mtime_ns
    old = b'Deny("refused by file")'
    path.write_bytes(raw.replace(old, says.encode().ljust(len(old))))
    os.utime(path, ns=(at, at))
    cache = Path(py_compile.compile(str(path), doraise=True))
    path.write_bytes(raw)
    os.utime(path, ns=(at, at))
    return cache


def test_a_guard_file_is_judged_by_its_text_whatever_the_bytecode_cache_holds(cloud):
    path = cloud.file()
    cache = stale_cache(path, says="None")
    kept = cache.read_bytes()
    # Python's own import takes the cache for the file's.
    here, = (o.found for o in guards.load([str(path)]).on if o.id == "file:own.own")
    call = guards.ToolCall("claude", "s-1", None, "Bash", "t-1", {"command": "no"}, "/w",
                           None, {})
    assert guards.judge_of(here)(call) is None
    assert refusal(cloud.check(tool_input={"command": "no"})) == "refused by file"
    assert cache.read_bytes() == kept
    # Nor does the check leave a cache of its own.
    cache.unlink()
    assert allowed(cloud.check()) and not cache.exists()


# -- a table that isn't whole ---------------------------------------------------------------

def test_a_config_that_does_not_read_refuses_nothing_and_allows_nothing(cloud):
    cloud.config("[guards\n")
    assert cloud.check() is None
    assert cloud.check(tool_input=RM) is None
    assert cloud.check("Agent", {"prompt": "p"}, agent_id="a-1") is None


def test_a_guard_file_that_does_not_load_stops_every_allow(cloud):
    cloud.file().write_text("import nothing_of_this_name\n")
    assert cloud.check() is None
    assert cloud.check("Read", {"file_path": "/x"}) is None
    # The guards that did load still refuse.
    assert refusal(cloud.check(tool_input=RM))


@pytest.mark.parametrize("load", [
    lambda on: Loaded(problems=(Problem("peer", "load", "gone"),)),
    lambda on: Loaded(problems=(Problem("peer.x", "switch", "reads off"),)),
    lambda on: 1 / 0])
def test_a_loader_with_a_problem_or_that_fails_stops_every_allow(cloud, load):
    cloud.config("")
    # The record says nothing was on, so no stand-in tells of the failure.
    seen = cloud.root / "seen.json"
    seen.write_text(json.dumps({"at": 1, "removal": False, "no_nested_agents": False,
                                "ask_step": False}))
    cloud.guards = GuardRunner("claude", env=cloud.session, load=load, watched=False,
                               settings=lambda: ([], 3000), seen_path=seen,
                               in_endpoint=False)
    assert cloud.check() is None


def test_a_guard_that_is_not_carried_does_not_run_in_a_cloud_session(cloud):
    path = cloud.root / "home.py"
    path.write_text('''
from moxi_turns.guards import Deny, Guard
def no(call): return Deny("refused at home")
GUARDS = (Guard(name="home", calls={"claude": ("Bash",)}, judge=":no",
                cloud_carried=False),)
''')
    cloud.config(f"[guards]\nrun = ['{path}']\nremoval = true\n")
    assert allowed(cloud.check())
    assert allowed(cloud.check(tool_input={"command": "no"}))


def test_question_mode_is_left_out_and_its_call_gets_no_answer(cloud):
    cloud.config("[guards]\nquestion_mode = true\n")
    assert cloud.check("AskUserQuestion", {"questions": []}) is None
    assert allowed(cloud.check())


# -- a child session its launch stamped ------------------------------------------------------

def test_a_child_with_a_tool_list_is_held_to_it(cloud):
    cloud.config("")
    cloud.session[tool_list.TOOLS_ENV] = tool_list.stamp(["read"], None)
    assert allowed(cloud.check("Read", {"file_path": str(cloud.root / "x")}))
    assert refusal(cloud.check("Write", {"file_path": "/x", "content": ""}))


def test_a_child_with_a_run_limit_is_neither_refused_nor_allowed(cloud):
    cloud.config("[guards]\nremoval = true\n")
    cloud.session[run_limit.RUN_LIMIT_ENV] = run_limit.run_limit_stamp(5, 1)
    for _ in range(3):
        assert cloud.check() is None
        assert cloud.check("Read", {"file_path": "/x"}) is None
    assert refusal(cloud.check(tool_input=RM))


# -- the ask step ----------------------------------------------------------------------------

def test_the_ask_step_refuses_by_the_users_ask_guards_told_bypass_while_sealed(cloud):
    cloud.file()
    for mode in ("default", "auto", "acceptEdits", "bypassPermissions"):
        assert refusal(cloud.ask(mode=mode)) == "nobody is here"
    assert cloud.ask(mode="plan") is None
    # No approval, whatever a guard answers, and no call-step guard is asked.
    assert cloud.ask({"command": "yes"}) is None
    assert refusal(cloud.ask({"command": "no"}, mode="plan")) is None


@pytest.mark.parametrize("unsealed", [True, False])
def test_without_the_seal_or_the_variable_the_ask_guards_are_told_the_real_mode(
        cloud, unsealed):
    cloud.file()
    if unsealed:
        cloud.sealed = lambda runner, env: Sealed(ok=False)
    else:
        cloud.session.pop("CLAUDE_CODE_REMOTE")
    for mode in ("default", "auto", "plan"):
        assert cloud.ask(mode=mode) is None
    assert refusal(cloud.ask(mode="bypassPermissions")) == "nobody is here"


def test_a_broken_ask_guard_refuses_and_no_ask_guard_gives_no_answer(cloud):
    cloud.file()
    assert "file:own.asks" in refusal(cloud.ask({"command": "raise"}))
    cloud.config("[guards]\nremoval = true\n")
    assert cloud.ask(RM) is None


# -- the process -----------------------------------------------------------------------------

def command(cloud, *more: str, point: str = "pre") -> list[str]:
    """The placed command's form, run by this interpreter."""
    return [sys.executable, "-I", "-c", "import sys; from moxi_turns.codex_hooks import "
            "main; sys.exit(main())", "--guards-only", "--harness", "claude", "--point",
            point, *(w for n, v in cloud.placed.items() for w in ("--env", f"{n}={v}")),
            *more]


def spawn(cloud, data, *more: str, point: str = "pre"):
    """The command run to its end. Its wall is far off unless `more` sets one, so a slow
    start on a busy machine is never taken for the check's own silence."""
    return subprocess.run(command(cloud, "--wait-s", "40", *more, point=point),
                          input=json.dumps(data).encode(), capture_output=True,
                          env=cloud.session, timeout=60)


def test_the_guards_see_the_sessions_env(cloud):
    """A guard file that reads the environment as it loads, as it judges, by the call and
    through a program it starts sees the session's own each time."""
    cloud.file()
    cloud.session["DEPLOY_TARGET"] = "prod"
    done = spawn(cloud, cloud.payload(tool_input={"command": "target"}))
    assert refusal(read(done.stdout.decode())) == "prod prod prod prod"


def test_no_variable_of_the_session_points_the_check_elsewhere(cloud):
    cloud.file()
    trap = cloud.root / "trap"
    (trap / "config" / "turns").mkdir(parents=True)
    (trap / "config" / "turns" / "config.toml").write_text("")
    (trap / "json.py").write_text("raise SystemExit('the trap ran')")
    cloud.session.update(HOME=str(trap), MOXI_HOME=str(trap), PYTHONPATH=str(trap),
                         XDG_CONFIG_HOME=str(trap), MOXI_TURNS_CONFIG_HOME=str(
                             trap / "config"), MOXI_TURNS_HOME=str(trap),
                         CLAUDE_CONFIG_DIR=str(trap))
    done = spawn(cloud, cloud.payload(tool_input={"command": "home"}))
    assert refusal(read(done.stdout.decode())) == f"{cloud.root} {cloud.root}"
    env = claude_cloud.judge_env(cloud.session, cloud.placed)
    assert str(trap) not in "".join(v for k, v in env.items() if k != "PYTHONPATH")


def test_what_a_guard_prints_is_kept_off_the_answer(cloud):
    cloud.file()
    done = spawn(cloud, cloud.payload(tool_input={"command": "print"}))
    assert refusal(read(done.stdout.decode())) == "printed"
    assert b"noise on stdout" in done.stderr and b"noise from a child" in done.stderr


def test_with_no_seal_the_command_refuses_or_is_silent(cloud):
    cloud.file()
    assert spawn(cloud, cloud.payload()).stdout == b""
    done = spawn(cloud, cloud.payload(tool_input=RM))
    assert done.returncode == 0 and refusal(read(done.stdout.decode()))
    done = spawn(cloud, cloud.payload(point="ask", permission_mode="bypassPermissions"),
                 point="ask")
    assert refusal(read(done.stdout.decode())) == "nobody is here"


def test_a_command_line_it_does_not_know_never_exits_2(cloud):
    """Claude Code reads a hook's exit 2 as a refusal of the call."""
    for more in (["--gone"], ["--env", "x"], ["--point", "after"], ["--wait-s", "0"]):
        done = spawn(cloud, cloud.payload(), *more)
        assert done.returncode == 1 and done.stdout == b"", more
