"""The table made for one call against the whole table: over many calls, sessions and
tables of guards, both cover the call with the same rows, decide it the same and answer it
the same."""

from __future__ import annotations

import io
import itertools
import json
import types
from dataclasses import replace
from functools import partial

import pytest

from moxi_turns import guards, guards_ping, run_limit, tool_list
from moxi_turns.guards import Allow, Deny, Guard
from moxi_turns.guards import kill as kill_guard
from moxi_turns.guards.run import GuardRunner, decide
from moxi_turns.guards.seen import FACTS

ME = __name__
SHELL = {"claude": "Bash", "codex": "Bash", "copilot": "Bash", "opencode": "bash",
         "grok": "run_terminal_command", "pi": "bash", "muse": "powershell",
         "antigravity": "run_command"}
ALL = tuple(SHELL)


def judge_refuses(call):
    return Deny(f"refused {call.tool}")


def judge_notes(call):
    return Allow(f"noted {call.tool}")


def judge_passes(call):
    return None


def judge_breaks(call):
    raise RuntimeError("the judge broke")


def session_on(env):
    return True


def session_off(env):
    return False


def session_breaks(env):
    raise RuntimeError("the session answer broke")


def calls(*patterns, harnesses=ALL):
    return {h: patterns for h in harnesses}


#: A module's guards: each cover rule, judge, break and way to be on or broken, once.
ROWS = (
    Guard(name="all", calls=calls("*"), judge=f"{ME}:judge_notes", switch="s.on"),
    Guard(name="main", calls=calls("*"), who="main", judge=f"{ME}:judge_passes",
          sessions=f"{ME}:session_on"),
    Guard(name="agents", calls=calls("*"), who="agents", judge=f"{ME}:judge_notes",
          switch="s.on"),
    Guard(name="shells", calls={h: (t,) for h, t in SHELL.items()}, switch="s.on",
          judge=f"{ME}:judge_breaks"),
    Guard(name="files", calls=calls("apply_patch", "Write", "wr?te*"), switch="s.on",
          judge=f"{ME}:judge_refuses"),
    Guard(name="mcp", calls=calls("mcp__*"), deny="no MCP here", switch="s.on"),
    Guard(name="deploys", calls=calls("*"), match={"command": r"\bdeploy\b"},
          match_flags="i", judge=f"{ME}:judge_refuses", switch="s.on"),
    Guard(name="paths", calls=calls("*"), match={"file_path": r"\.env$"},
          deny="no .env", switch="s.on"),
    Guard(name="strict", calls=calls("*"), match={"command": "strict"}, on_error="deny",
          judge=f"{ME}_missing:judge", switch="s.on"),
    Guard(name="other", calls=calls("*", harnesses=("claude",)), deny="Claude only",
          switch="s.on"),
    Guard(name="asks", calls=calls("*"), step="ask", judge=f"{ME}:judge_refuses",
          switch="s.on"),
    Guard(name="off", calls=calls("*"), deny="never", switch="s.off"),
    Guard(name="away", calls=calls("*"), deny="never", sessions=f"{ME}:session_off"),
    Guard(name="unsure", calls=calls("*"), deny="never", switch="s.bad"),
    Guard(name="unsaid", calls=calls("*"), deny="never", sessions=f"{ME}:session_breaks"),
    Guard(name="shape", calls=calls("*"), switch="s.on"),
    Guard(name="regex", calls=calls("*"), match={"command": "("}, deny="never",
          switch="s.on"),
    Guard(name="twice", calls=calls("Read"), judge=f"{ME}:judge_notes", switch="s.on"),
    Guard(name="twice", calls=calls("*"), deny="its id is taken", switch="s.on"),
)

FILE_PY = '''
from moxi_turns.guards import Deny, Guard
def judge(call):
    return Deny("the file's judge") if "secret" in str(call.input) else None
GUARDS = (Guard(name="own", calls={h: ("*",) for h in %r}, judge=judge,
                match={"command": "secret|public"}),)
''' % (ALL,)
FILE_TOML = "\n".join(["[[guard]]", 'name = "listed"', 'deny = "the file says no"',
                       'match = { command = "listed" }', "[guard.calls]",
                       *(f'{h} = ["{t}"]' for h, t in SHELL.items())])


def entry(name, load):
    return types.SimpleNamespace(name=name, load=load)


def broken():
    raise ImportError("this module's guards do not import")


def tables(tmp_path):
    """Each table of guards a config may give: its list, whether the guards' switches read
    on, turns' own guards, and the module's."""
    (tmp_path / "own.py").write_text(FILE_PY, encoding="utf-8")
    (tmp_path / "listed.toml").write_text(FILE_TOML, encoding="utf-8")
    (tmp_path / "bad.py").write_text("GUARDS = 1 / 0\n", encoding="utf-8")
    files = [str(tmp_path / n) for n in ("own.py", "listed.toml", "bad.py", "gone.py")]
    stamped = ("tool-list", "run-limit")
    unlisted = tuple(g for g in guards.GUARDS if g.name not in (*stamped, "removal"))
    narrow = tuple(replace(g, calls={h: (t,) for h, t in SHELL.items()})
                   if g.name in stamped else g for g in guards.GUARDS)
    return {
        "off": ([], False, guards.GUARDS, ROWS),
        "on": ([], True, guards.GUARDS, ROWS),
        "listed": (["mod.off", "mod.unsure", "mod.regex", "mod.none", "boom",
                    "turns.removal", "turns.no-nested-agents", *files], False,
                   guards.GUARDS, ROWS),
        # The guards whose missing row refuses calls are not there.
        "missing": (["turns.removal"], True, unlisted, ROWS),
        # Those the stamps turn on cover the shell alone.
        "narrow": ([], True, narrow, ()),
        # No row covers a shell command but those a `match` picks.
        "few": (["turns.kill", "turns.no-nested-agents"], False, guards.GUARDS, ()),
        # The one row that names the shell covers no call of the main loop.
        "helpers": (["mod.agents"], False, guards.GUARDS,
                    tuple(g for g in ROWS if g.name == "agents")),
    }


#: The sessions' stamps.
ENVS = {
    "plain": {},
    "launched": {"MOXI_LAUNCHER_REQUEST": "r1"},
    "tools": {tool_list.TOOLS_ENV: tool_list.stamp(["Read", "command:git status"], None)},
    "limited": {run_limit.RUN_LIMIT_ENV: run_limit.run_limit_stamp(3600, 100_000)},
}


def the_calls(harness):
    """`(tool, input)`: shell, file, unknown and MCP tools, and the commands the matches
    cover."""
    shell = SHELL[harness]
    for command in ("ls", "git status", "npm run DEPLOY", "strict", "secret", "listed",
                    "cd a && rm -rf *", "kill 5", "bash -i", "s''h", "echo bash", None, 5):
        yield shell, {} if command is None else {"command": command}
    yield "shell", {"command": "kill 5"}                    # OpenCode 2's name for bash
    yield "Bash", {"command": "rm -rf *"}
    yield "apply_patch", {"command": "*** Begin Patch"}
    yield "Write", {"file_path": "/w/.env"}
    yield "Read", {"file_path": "/w/a.txt"}
    yield "mcp__comms__send", {"text": "x"}
    yield "never_heard_of", {"command": "deploy"}
    for spawn in ("spawn_agent", "Task", "subagent", "spawn_subagent", "workflow"):
        yield spawn, {"prompt": "go"}


@pytest.fixture()
def made(tmp_path, turns_env, monkeypatch):
    """Makes the runner of one harness, table and session, as the ping makes it."""
    monkeypatch.setattr(kill_guard, "judge", judge_refuses)     # turns' reads processes
    every = tables(tmp_path)
    runners = []

    def make(harness, table, stamps):
        listed, on, own, rows = every[table]
        entries = [entry("mod", lambda: types.SimpleNamespace(GUARDS=rows)),
                   entry("boom", broken),
                   entry("turns", lambda: types.SimpleNamespace(GUARDS=own))]
        env = {"MOXI_TURNS_RUNTIME_DIR": str(turns_env), "HOME": str(tmp_path),
               "MOXI_HOME": str(tmp_path / "m"),          # the run limit keeps a mark there
               "MOXI_TURNS_CONFIG_HOME": str(turns_env / "cfg"), **ENVS[stamps]}

        def switches(module, key):
            return (False, "its config does not read") if key == "s.bad" \
                else (on and key != "s.off", None)

        monkeypatch.setattr(guards, "load",
                            partial(REAL_LOAD, entries=entries, switches=switches))
        runner = GuardRunner(harness, env=env, settings=lambda: (listed, 3000),
                             watched=False, warms=False,
                             seen_path=tmp_path / f"seen-{len(runners)}.json",
                             record=lambda *a: None, clear=lambda *a: None)
        runners.append(runner)
        return runner

    yield make
    for runner in runners:
        runner.close()


REAL_LOAD = guards.load


def outcome(runner, harness, tool, agent_id, given):
    """What a harness meets: the rows that cover the call, the decision, the answer, the
    stand-ins, and the facts for the record."""
    rows = [(e.to_leg(), e.by, e.log_only) for e in runner.entries
            if e.step == "call" and e.covers(tool, agent_id, given)]
    decision = decide(runner.entries, tool, agent_id, given)
    call = guards.ToolCall(harness, "s-1", agent_id, tool, "c-1", given, "/", None,
                           runner.env)
    runner.load_judges(call, decision.ask)
    answer = runner.ask(call, decision.ask) if decision.ask else None
    return rows, decision, answer, sorted(runner.stand_in), runner.facts


@pytest.mark.parametrize("stamps", ENVS)
@pytest.mark.parametrize("table", ["off", "on", "listed", "missing", "narrow", "few",
                                   "helpers"])
@pytest.mark.parametrize("harness", ALL)
def test_the_table_for_one_call_decides_and_answers_as_the_whole_table(
        made, harness, table, stamps):
    whole, one = made(harness, table, stamps), made(harness, table, stamps)
    whole.reload()
    skipped = 0
    for (tool, given), agent_id in itertools.product(the_calls(harness), (None, "a1")):
        one.reload((tool, agent_id, given))
        skipped += len(one.loaded.skipped)
        assert outcome(one, harness, tool, agent_id, given) == \
            outcome(whole, harness, tool, agent_id, given), (tool, agent_id, given)
    assert skipped, "no guard was left out of any call's table"


@pytest.mark.parametrize("stamps", ENVS)
@pytest.mark.parametrize("table", ["on", "listed", "missing", "few"])
@pytest.mark.parametrize("harness", ["codex", "opencode", "grok"])
def test_the_ping_answers_and_records_as_with_the_whole_table(
        made, tmp_path, harness, table, stamps):
    got = []
    for whole in (True, False):
        runner = made(harness, table, stamps)
        if whole:
            runner.reload = lambda call=None, load=runner.reload: load()
        ping_class = guards_ping.GrokPing if harness == "grok" else guards_ping.Ping
        seen_path, lines = tmp_path / f"record-{whole}.json", []
        runner.seen_path = seen_path
        for (tool, given), agent_id in itertools.product(the_calls(harness), (None, "a1")):
            data = {"session_id": "s-1", "tool_name": tool, "tool_input": given,
                    "tool_use_id": "c", "cwd": "/", "agent_id": agent_id,
                    **({"agentType": "x"} if agent_id else {})}
            out = io.StringIO()
            ping = ping_class(harness, env=runner.env, guards=runner, seen_path=seen_path,
                              out=out)
            ping.work(io.StringIO(json.dumps(data)))
            assert ping.answered
            facts = {k: v for k, v in json.loads(seen_path.read_text()).items()
                     if k in FACTS}
            lines.append((tool, agent_id, given, out.getvalue(), facts))
        got.append(lines)
    for whole, one in zip(*got, strict=True):
        assert one == whole

