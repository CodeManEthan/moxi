"""The listener loads comms' wire module at a named session's start, so turns' held-code
check counts it, and loads nothing of it for a session with no comms name. Each case runs
in a Python process of its own, where nothing else has loaded the module."""

from __future__ import annotations

import os
import subprocess
import sys

import pytest

#: Runs in a fresh process: the listener's modules imported, then, with an event named,
#: `answer` asked for it; prints whether the wire module (and claimhold) were loaded.
SCRIPT = """
import os, sys
from types import SimpleNamespace
import moxi_comms.listeners
import moxi_comms.listener as listener
print("imported", "moxi_comms.wire" in sys.modules, "moxi_comms.claimhold" in sys.modules)
if len(sys.argv) > 1:
    harness, event, name = sys.argv[1:4]
    env = {k: v for k, v in os.environ.items() if not k.startswith("MOXI_COMMS_")}
    if name:
        env["MOXI_COMMS_NAME"] = name
    listener.answer(SimpleNamespace(harness=harness, event=event, env=env))
    print("answered", "moxi_comms.wire" in sys.modules)
"""


def run(*args: str) -> list[str]:
    result = subprocess.run([sys.executable, "-c", SCRIPT, *args], check=True,
                            capture_output=True, text=True, timeout=120,
                            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    return result.stdout.split("\n")


def test_the_listeners_modules_alone_load_no_wire():
    assert run()[0] == "imported False False"


@pytest.mark.parametrize("harness", ["codex", "opencode"])
def test_a_named_sessions_start_loads_the_wire_where_the_listener_answers_nothing(harness):
    assert run(harness, "start", "planner")[:2] == ["imported False False", "answered True"]


@pytest.mark.parametrize("harness", ["claude", "codex"])
def test_a_session_with_no_comms_name_loads_no_wire(harness):
    assert run(harness, "start", "")[:2] == ["imported False False", "answered False"]


def test_a_prompt_loads_no_wire_of_its_own():
    assert run("codex", "prompt", "planner")[:2] == ["imported False False",
                                                    "answered False"]


def test_a_wire_that_cannot_load_never_breaks_the_answer(monkeypatch):
    from types import SimpleNamespace

    from moxi_comms import listener

    monkeypatch.setitem(sys.modules, "moxi_comms.wire", None)
    import moxi_comms

    monkeypatch.delattr(moxi_comms, "wire", raising=False)
    listener.hold_wire()
    assert listener.answer(SimpleNamespace(harness="codex", event="start",
                                           env={"MOXI_COMMS_NAME": "planner"})) is None
