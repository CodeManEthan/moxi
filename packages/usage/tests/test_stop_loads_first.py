"""What a check that is a process of its own imports for the stop, and when."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from moxi_usage import guards, stop

#: What the judge still imports in its own time: sessions' reader of its shipped lists,
#: which sessions' API offers no name for, and the core's own fence.
LATE = {"moxi._guard_impl", "moxi_sessions.cutlist", "moxi_sessions.settings"}

CODE = """
import json, sys
from pathlib import Path
from moxi_sessions import api as sessions
harness = json.loads(sys.argv[1])[0]
if harness == "codex":
    made = sessions.testing.CodexRollout(Path(sessions.root("codex")))
    made.turn(); made.user("go")
    made.request(sessions.testing.token_usage(input_tokens=20_000, cached=10_000))
    made.flush(); path, sid = str(made.path), "0190c000-0000-7000-8000-0000000c0de1"
else:
    root = Path(sessions.root("opencode"))
    db = sessions.testing.OpenCodeDb(root.parent, name=root.name)
    s = db.session(); s.user("go"); path, sid = str(db.write()), s.id
print(json.dumps([path, sid]))
"""

JUDGE = """
import json, sys
from pathlib import Path
from types import SimpleNamespace
from moxi_usage import stop
harness, path, sid, env = json.loads(sys.argv[1])
call = SimpleNamespace(harness=harness, session_id=sid, agent_id=None, tool="Bash",
                       tool_use_id="c", input={"command": "ls"}, cwd=str(Path(path).parent),
                       record_path=path, env=env, prompts=())
stop.load_first(call)
before = set(sys.modules)
stop.judge(call)
print(json.dumps(sorted(set(sys.modules) - before)))
"""


def run(code, *given):
    out = subprocess.run([sys.executable, "-c", code, json.dumps(given)],
                         capture_output=True, text=True, check=True, timeout=60)
    return json.loads(out.stdout.splitlines()[-1])


def test_the_guards_file_names_the_stops_function():
    assert guards.LOADS_FIRST == {"stop": "moxi_usage.stop:load_first"}


@pytest.mark.parametrize("switch", [False, True])
@pytest.mark.parametrize("harness", ["codex", "opencode"])
def test_the_stops_judge_finds_what_it_imports_loaded(harness, switch):
    path, sid = run(CODE, harness)
    env = {"MOXI_USAGE_STOP_AT": "2.5x", "MOXI_USAGE_WARN_AT": "1x"}
    if switch:
        env[stop.STOP_AT_COMMIT_ENV] = stop.SWITCH_ON
    late = {name for name in run(JUDGE, harness, path, sid, env)
            if name.startswith(("moxi", "psutil", "sqlite3"))}
    assert late <= LATE, sorted(late - LATE)
