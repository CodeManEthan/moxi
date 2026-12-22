"""The launcher's guards name every setting they read (`guards.SETTING_KEYS`), and its
guards file loads with the lowest turns its floor admits."""

from __future__ import annotations

import dataclasses
import importlib
import os
from types import SimpleNamespace

import pytest
from moxi import modules
from moxi_dev.setting_keys import Sample, check_setting_keys

from moxi_launcher import guards, presets, queue_foreground, settings, wake
from moxi_launcher.wake import Live, Looked, Proc, Procs

ToolCall = modules.load("turns").api.ToolCall

MINE, OTHER = "s-1", "other-0002"
#: Two sessions, each with a shell under its harness process.
TABLE = [Proc(1, 0, "init"), Proc(100, 1, "claude", ("claude",)),
         Proc(110, 100, "bash", ("bash",)), Proc(200, 1, "claude", ("claude",)),
         Proc(210, 200, "python3", ("python3", "-m", "pytest"))]
LIVE = [Live(100, MINE, "claude"), Live(200, OTHER, "claude")]
#: A comms that can be asked about a name.
COMMS = SimpleNamespace(identity_state=lambda name, scope=None: None)


def call(command: str, *, tool: str = "Bash", stamped: bool = False, **tool_input):
    def make(env):
        if stamped:
            env = {**env, queue_foreground.QUEUE_JOB_ENV: "job-1"}
        return ToolCall("claude", MINE, None, tool, "t-1", {"command": command, **tool_input},
                        os.getcwd(), None, env)
    return make


@pytest.fixture
def world(monkeypatch):
    """The wake judge's process table and live sessions are `TABLE` and `LIVE`, and comms
    can be asked about a name. `look` holds the wake judge's read of a session for the
    sample that runs: a kind, an exception to raise, or None for the real read."""
    monkeypatch.setattr(wake, "Procs", lambda table=None: Procs(TABLE))
    monkeypatch.setattr(wake, "live_sessions", lambda: list(LIVE))
    monkeypatch.setattr(presets, "comms_api", lambda: COMMS)
    state = SimpleNamespace(look=None)
    real = wake.look_session

    def look(session, env):
        if state.look is None:
            return real(session, env)
        if isinstance(state.look, Exception):
            raise state.look
        return Looked(state.look)

    monkeypatch.setattr(wake, "look_session", look)
    return state


def test_each_guard_names_the_settings_it_reads(world, monkeypatch):
    # The launcher's settings reader checks the relaunch environment's keys each time,
    # only to say whether the config is valid: taken out, what a guard itself reads is left.
    monkeypatch.setattr(settings, "_check_relaunch_env", lambda *_: None)

    # taskkill: the judge reads the platform as this one, and on Windows a Bash `kill`
    # goes through unjudged.
    def killing(command: str, look):
        made = call(command)

        def make(env):
            world.look = look
            return made(env)
        return make

    check_setting_keys("launcher", guards, {
        "wake": [Sample("refuse", killing("taskkill /PID 210 /F", "cold")),
                 Sample("pass", killing("taskkill /PID 210 /F", None)),
                 Sample("pass", killing("taskkill /PID 110 /F", "cold")),
                 Sample("pass", killing("taskkill /PID $PID /F", "cold")),
                 Sample("raise", killing("taskkill /PID 210 /F",
                                         OSError("cache unreadable")))],
        "declare": [Sample("refuse", call("moxi launcher run --seat planner")),
                    Sample("pass", call("moxi launcher run --declaration d-1 --seat x"))],
        "scope-leave": [Sample("refuse", call("ssh localhost pytest")),
                        Sample("pass", call("pytest -x"))],
        "queue-foreground": [
            Sample("refuse", call("pytest", stamped=True, run_in_background=True)),
            Sample("refuse", call("", tool="Monitor", stamped=True)),
            Sample("pass", call("pytest", stamped=True, run_in_background=False)),
            Sample("pass", call("pytest", run_in_background=True))],
    })


#: The fields of turns' `Guard` in moxi-turns 0.2.11, the lowest turns the launcher's
#: requirement admits.
FLOOR_FIELDS = ("name", "calls", "who", "match", "match_flags", "judge", "deny", "wants",
                "on_error", "deadline_ms", "switch", "sessions", "doc", "step")


def floor_load(module: str) -> list:
    """The guards of `module` as moxi-turns 0.2.11's loader reads them: it imports the
    module, takes its `GUARDS`, a tuple or list of `Guard`s, and reads no other name. A
    guard that sets a field 0.2.11's `Guard` doesn't have fails, as that turns refuses the
    whole file."""
    space = importlib.import_module(module)
    rows = getattr(space, "GUARDS", None)
    assert isinstance(rows, (tuple, list)), "it defines no GUARDS tuple"
    for row in rows:
        assert dataclasses.is_dataclass(row) and type(row).__name__ == "Guard"
        unknown = [f.name for f in dataclasses.fields(row) if f.name not in FLOOR_FIELDS
                   and getattr(row, f.name) != f.default]
        assert not unknown, f"{row.name} sets {unknown}, which turns 0.2.11 doesn't know"
    return list(rows)


def test_the_guards_load_with_the_floors_turns():
    rows = floor_load("moxi_launcher.guards")
    assert [g.name for g in rows] == ["wake", "declare", "scope-leave", "queue-foreground"]
    assert set(guards.SETTING_KEYS) == {g.name for g in rows}
