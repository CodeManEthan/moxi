"""What a check that is a process of its own imports for the stop and the ceiling, and
when."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from moxi_usage import guards, stop

import test_ceiling_grok_muse as records
from conftest import write_config

#: What a judge still imports in its own time: sessions' reader of its shipped lists,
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


def test_the_guards_file_names_each_judges_function():
    assert guards.LOADS_FIRST == {"ceiling": "moxi_usage.ceiling:load_first",
                                  "stop": "moxi_usage.stop:load_first"}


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


CHILD = """
import json, sys
from pathlib import Path
from moxi_sessions import api as sessions
harness, prompt = json.loads(sys.argv[1])
usage = sessions.testing.token_usage(input_tokens=20_000, cached=10_000)
if harness == "codex":
    made = sessions.testing.CodexRollout(Path(sessions.root("codex")))
    made.turn(); made.user(prompt); made.request(usage); made.flush()
    path, sid, agent = str(made.path), "s", "0190c000-0000-7000-8000-0000000c0de1"
elif harness == "claude":
    made = sessions.testing.ClaudeTranscript(Path(sessions.root("claude")))
    made.user("go"); child = made.subagent("a0190b00000004c1"); child.user(prompt)
    child.assistant("ok", usage=sessions.testing.usage(input_tokens=20_000, cache_read=10,
                                                       cache_write=0))
    made.write(); path, sid, agent = str(made.path), made.session_id, "a0190b00000004c1"
else:
    root = Path(sessions.root("opencode"))
    db = sessions.testing.OpenCodeDb(root.parent, name=root.name)
    main = db.session(); main.user("go"); kid = db.session(parent=main.id); kid.user(prompt)
    path, sid, agent = str(db.write()), kid.id, kid.id
print(json.dumps([path, sid, agent]))
"""

CEILING = """
import json, sys
from pathlib import Path
from types import SimpleNamespace
from moxi_usage import ceiling
harness, path, sid, agent, tool = json.loads(sys.argv[1])
call = SimpleNamespace(harness=harness, session_id=sid, agent_id=agent, tool=tool,
                       tool_use_id="c", input={"command": "ls"}, cwd=str(Path.cwd()),
                       record_path=path, env={}, prompts=())
start = set(sys.modules)
ceiling.load_first(call)
before = set(sys.modules)
if tool == "Bash":
    try:
        ceiling.judge(call)
    except ceiling.Unchecked:
        if harness != "grok":                    # a scope there is one it can't check
            raise
print(json.dumps([sorted(before - start), sorted(set(sys.modules) - before)]))
"""


def child_of(harness, prompt):
    """The record path, session id and agent id of a subagent that has made one request."""
    if harness not in ("grok", "muse"):
        return run(CHILD, harness, prompt)
    made = records.Grok(prompt) if harness == "grok" else records.Muse(prompt=prompt)
    made.context(20_000)
    ids = (records.PARENT, records.CHILD) if harness == "grok" \
        else (records.M_PARENT, records.M_AGENT)
    return None, *ids


PLAIN = "[ceiling]\nenabled = true\nwarn_tokens = 500000\nhard_tokens = 600000\n"
SCOPE = """[[ceiling.scopes]]
name = "build"
match = "Brief for .+"
warn_at = "1x"
stop_at = "1.5x"
"""


@pytest.mark.parametrize("rules,git", [(PLAIN, False), (PLAIN + SCOPE, False),
                                       (PLAIN + SCOPE + "stop_at_commit = true\n", True)])
@pytest.mark.parametrize("harness", ["claude", "codex", "grok", "muse", "opencode"])
def test_the_ceilings_judge_finds_what_it_imports_loaded(tmp_path, monkeypatch, harness,
                                                         rules, git):
    write_config(rules)
    monkeypatch.setenv("MUSE_SESSIONS_DIR", str(tmp_path / "m"))     # Windows' path limit
    path, sid, agent = child_of(harness, "Brief for a build")
    first, late = run(CEILING, harness, path, sid, agent, "Bash")
    late = {name for name in late if name.startswith(("moxi", "psutil", "sqlite3"))}
    assert late <= LATE, sorted(late - LATE)
    assert "moxi_sessions.api" in first and ("moxi.git" in first) is git


@pytest.mark.parametrize("rules,agent,tool", [
    ("[ceiling]\nwarn_tokens = 0\nhard_tokens = 0\n", "a1", "Bash"),
    (PLAIN + SCOPE, None, "Bash"),
    (PLAIN + SCOPE + "\n", "a1", "SubagentReturn"),
])
def test_a_call_the_ceiling_does_not_judge_loads_no_reader(tmp_path, rules, agent, tool):
    if tool == "SubagentReturn":
        rules = rules.replace("enabled = true", f'enabled = true\nreturn_tools = ["{tool}"]')
    write_config(rules)
    first, late = run(CEILING, "codex", str(tmp_path / "r.jsonl"), "s", agent, tool)
    assert not [name for name in first + late if name.startswith("moxi_sessions")]
