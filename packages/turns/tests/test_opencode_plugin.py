"""turns' OpenCode plugin file, run under node as OpenCode 1 and as OpenCode 2 hand it a call: it refuses
what the guards-only ping refuses, falls back to the record when the ping doesn't answer,
and its copies of the guards' cover rules and reasons equal the Python ones.

And where turns places it: setup puts it and its settings file in the user's OpenCode
plugin folder and removal takes them out; a session typed by hand and one under turns'
host each load it from there, by OpenCode's loading rule under node and, where an
OpenCode program is on this machine, by that OpenCode's own resolved config. The doctor
asks OpenCode, by a short dry run, whether the guard plugin is active by its id, then
falls back to importing the module with node, which can only warn that activation is
unconfirmed. Where an OpenCode program is on PATH, a run of it whose model is a local stand-in
that makes one shell call shows the placed plugin refusing that call, on OpenCode 1 and
OpenCode 2 alike."""

from __future__ import annotations

import json
import math
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from conftest import write_config
from moxi_turns import doctor, harness_setup, hookresults, opencode, opencode_plugin
from moxi_turns.guards import GUARDS, NO_NESTED_AGENTS_DENY, REMOVAL_MATCH, removal, seen

NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="needs node")

SOURCE = opencode_plugin.plugin_source().read_text("utf-8")
RM = "cd build && rm -rf *"
#: The real ping, run from this interpreter.
REAL_PING = [sys.executable, "-c",
             "import sys; from moxi_turns.codex_hooks import main; "
             "raise SystemExit(main(sys.argv[1:]))",
             "--guards-only", "--harness", "opencode"]

#: A fake OpenCode: the plugin's hook as OpenCode 1 gives it (`shape` "1": `server` with a
#: client) or OpenCode 2 (`shape` "2": `setup` with a context), whose session read names a
#: parent for a `child-` session, returns an error result (1) or no session (2) for an
#: `error-` one and throws for a `throw-` one, run on each case; each answer `null` (ran)
#: or the thrown reason.
DRIVER = r"""
import { readFileSync } from 'node:fs'
import { pathToFileURL } from 'node:url'
const [plugin, casesPath, shape, mode] = process.argv.slice(2)
const mod = await import(pathToFileURL(plugin).href)
const def = mod.default
let before
if (shape === '2') {
  const ctx = {
    location: { directory: process.cwd() },
    session: { get: async ({ sessionID }) => {
      if (sessionID.startsWith('throw-')) throw new Error('SessionNotFoundError')
      if (sessionID.startsWith('error-')) return null
      return sessionID.startsWith('child-') ? { id: sessionID, parentID: 'main-1' }
                                            : { id: sessionID }
    } },
    tool: { hook: async (name, fn) => {
      const event = (c) => ({ tool: c.tool, input: c.args, sessionID: c.session,
                              id: c.call ?? 'c-1',
                              codemode: false, agent: 'build', messageID: 'm-1' })
      if (name === 'execute.before') beforeHook = (c) => fn(event(c))
      if (name === 'execute.after') afterHook = async (c) => {
        const result = 'result' in c ? c.result : { content: [{ type: 'text', text: 'ran' }] }
        await fn({ ...event(c), result })
        throw new Error(`result: ${JSON.stringify(result)}`)
      }
    } },
  }
  let beforeHook, afterHook
  await def.setup(ctx)
  before = async (c) => {
    if (!c.after) return beforeHook(c)
    if (!afterHook) throw new Error('no after hook')
    return afterHook(c)
  }
} else {
  const client = { session: { get: async ({ path: { id } }) => {
    if (id.startsWith('throw-')) throw new Error('no server')
    if (id.startsWith('error-')) return { error: { name: 'NotFoundError' } }
    return { data: id.startsWith('child-') ? { id, parentID: 'main-1' } : { id } }
  } } }
  const hooks = await def.server({ client, directory: process.cwd() })
  const hook = hooks['tool.execute.before']
  const afterHook = hooks['tool.execute.after']
  before = async (c) => {
    if (!c.after)
      return hook({ tool: c.tool, sessionID: c.session, callID: c.call ?? 'c-1' },
                  { args: c.args })
    const output = { title: 't', output: 'ran', metadata: {} }
    await afterHook({ tool: c.tool, sessionID: c.session, callID: c.call ?? 'c-1',
                      args: c.args }, output)
    throw new Error(`output: ${output.output}`)
  }
}
const out = { exports: Object.keys(mod), id: def.id, keys: Object.keys(def).sort(), answers: [] }
async function runCase(c) {
  try {
    await before(c)
    return null
  } catch (e) {
    return String(e.message)
  }
}
const cases = JSON.parse(readFileSync(casesPath, 'utf8'))
if (mode === 'parallel') out.answers = await Promise.all(cases.map(runCase))
else for (const c of cases) out.answers.push(await runCase(c))
if (mode === 'wait-sweep') await new Promise(resolve => setTimeout(resolve, 200))
console.log(JSON.stringify(out))
"""

SHELL_RM = {"tool": "bash", "session": "main-1", "args": {"command": RM}}
SHELL_LS = {"tool": "bash", "session": "main-1", "args": {"command": "ls"}}
CHILD_TASK = {"tool": "task", "session": "child-1",
              "args": {"description": "d", "prompt": "p", "subagent_type": "general"}}
MAIN_TASK = {**CHILD_TASK, "session": "main-1"}
#: A task from a session whose parent can't be read: by an error result, and by a throw.
UNREAD_TASKS = [{**CHILD_TASK, "session": "error-1"}, {**CHILD_TASK, "session": "throw-1"}]
#: The two hook shapes the plugin answers: OpenCode 1's and OpenCode 2's.
SHAPES = ["1", "2"]
SHAPE_IDS = ["opencode-1", "opencode-2"]
#: The same calls as OpenCode 2 names them: `shell` and `subagent`.
SHELL2_RM = {**SHELL_RM, "tool": "shell"}
SHELL2_LS = {**SHELL_LS, "tool": "shell"}
CHILD_SUBAGENT = {"tool": "subagent", "session": "child-1",
                  "args": {"agent": "general", "description": "d", "prompt": "p"}}
MAIN_SUBAGENT = {**CHILD_SUBAGENT, "session": "main-1"}


def run_plugin(tmp_path, cases, *, ping, record=None, hook_results=None, settings=None,
               constants=None, mode=None, timeout=60, shape="1") -> dict:
    """Place the plugin with its settings file in a folder of its own and run `cases` through the hook of `shape`."""
    plugin_dir = tmp_path / "plugin"
    plugin_dir.mkdir(exist_ok=True)
    target = plugin_dir / opencode_plugin.PLUGIN_FILE
    source = opencode_plugin.plugin_source().read_text("utf-8")
    for name, value in (constants or {}).items():
        source, count = re.subn(rf"^const {name} = .*?$", f"const {name} = {value}", source,
                                count=1, flags=re.MULTILINE)
        assert count == 1, name
    target.write_text(source)
    if settings is not None:
        (plugin_dir / opencode_plugin.SETTINGS_FILE).write_text(json.dumps(settings))
    elif ping is not False:
        if hook_results is None:
            opencode_plugin.write_settings(plugin_dir, ping=ping)
        else:
            (plugin_dir / opencode_plugin.SETTINGS_FILE).write_text(json.dumps({
                "ping": ping,
                "guards_seen": str(seen.record_path()),
                "hook_results": str(hook_results),
            }))
    if record is not None:
        seen.write_record(record)
    driver = tmp_path / "driver.mjs"
    driver.write_text(DRIVER)
    cases_path = tmp_path / "cases.json"
    cases_path.write_text(json.dumps(cases))
    argv = [NODE, str(driver), str(target), str(cases_path), shape]
    if mode is not None:
        argv.append(mode)
    done = subprocess.run(argv,
                          capture_output=True, encoding="utf-8", timeout=timeout,
                          env=dict(os.environ), cwd=tmp_path)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout.strip().splitlines()[-1])


# -- host mode ---------------------------------------------------------------------------

#: A ping that keeps its argv and the call, and answers by its point: a refusal of `rm`
#: before, a text after.
HOST_PING = r"""
import json, sys
argv = sys.argv[1:]
call = json.loads(sys.stdin.read())
with open(sys.argv[0] + ".seen", "a") as fh:
    fh.write(json.dumps([argv, call]) + "\n")
if "--point" in argv and argv[argv.index("--point") + 1] == "after":
    print(json.dumps({"context": "told " + call["tool_name"]}))
elif "rm" in call["tool_input"].get("command", ""):
    print(json.dumps({"deny": "host says no"}))
else:
    print("{}")
"""


@needs_node
def test_under_a_host_it_asks_the_host_before_and_after_and_appends_its_text(
        turns_env, tmp_path, monkeypatch):
    script = tmp_path / "host_ping.py"
    script.write_text(HOST_PING)
    monkeypatch.setenv(opencode_plugin.HOST_ENV, "host-1")
    ping = [sys.executable, str(script), "--guards-only", "--harness", "opencode"]
    got = run_plugin(tmp_path, [SHELL_RM, SHELL_LS, {**SHELL_LS, "after": True}], ping=ping)
    assert got["answers"] == ["host says no", None, "output: ran\n\ntold bash"]
    seen_calls = [json.loads(line) for line in
                  Path(f"{script}.seen").read_text().splitlines()]
    assert [argv for argv, _ in seen_calls] == [
        ["--harness", "opencode", "--point", "pre"],
        ["--harness", "opencode", "--point", "pre"],
        ["--harness", "opencode", "--point", "after"]]
    assert {call["session_id"] for _, call in seen_calls} == {"main-1"}


@needs_node
def test_without_a_host_the_after_hook_adds_nothing_and_runs_no_ping(
        turns_env, tmp_path, monkeypatch):
    script = tmp_path / "host_ping.py"
    script.write_text(HOST_PING)
    monkeypatch.delenv(opencode_plugin.HOST_ENV, raising=False)
    ping = [sys.executable, str(script), "--guards-only", "--harness", "opencode"]
    got = run_plugin(tmp_path, [SHELL_LS, {**SHELL_LS, "after": True}], ping=ping)
    assert got["answers"] == [None, "output: ran"]
    [(argv, _)] = [json.loads(line) for line in Path(f"{script}.seen").read_text().splitlines()]
    assert argv == ["--guards-only", "--harness", "opencode"]


@needs_node
def test_on_2_under_a_host_the_after_hook_adds_its_text_to_the_results_content(
        turns_env, tmp_path, monkeypatch):
    script = tmp_path / "host_ping.py"
    script.write_text(HOST_PING)
    monkeypatch.setenv(opencode_plugin.HOST_ENV, "host-1")
    ping = [sys.executable, str(script), "--guards-only", "--harness", "opencode"]
    cases = [SHELL2_RM, {**SHELL2_LS, "after": True},
             {**SHELL2_LS, "after": True, "result": {"content": "ran"}},
             {**SHELL2_LS, "after": True, "result": {}},
             {**SHELL2_LS, "after": True, "result": {"content": 3}}]
    got = run_plugin(tmp_path, cases, ping=ping, shape="2")
    told = {"type": "text", "text": "told shell"}
    assert got["answers"][0] == "host says no"
    assert [json.loads(a.removeprefix("result: ")) for a in got["answers"][1:]] == [
        {"content": [{"type": "text", "text": "ran"}, told]},
        {"content": "ran\n\ntold shell"},
        {"content": [told]},
        {"content": 3}]
    seen_calls = [json.loads(line) for line in
                  Path(f"{script}.seen").read_text().splitlines()]
    assert [argv for argv, _ in seen_calls] == [
        ["--harness", "opencode", "--point", "pre"],
        *[["--harness", "opencode", "--point", "after"]] * 4]
    assert seen_calls[1][1]["tool_name"] == "shell"
    assert seen_calls[1][1]["tool_input"] == SHELL2_LS["args"]


@needs_node
def test_on_2_without_a_host_the_after_hook_adds_nothing_and_runs_no_ping(
        turns_env, tmp_path, monkeypatch):
    script = tmp_path / "host_ping.py"
    script.write_text(HOST_PING)
    monkeypatch.delenv(opencode_plugin.HOST_ENV, raising=False)
    ping = [sys.executable, str(script), "--guards-only", "--harness", "opencode"]
    got = run_plugin(tmp_path, [SHELL2_LS, {**SHELL2_LS, "after": True}], ping=ping,
                     shape="2")
    assert got["answers"] == [None, 'result: {"content":[{"type":"text","text":"ran"}]}']
    [(argv, _)] = [json.loads(line) for line in Path(f"{script}.seen").read_text().splitlines()]
    assert argv == ["--guards-only", "--harness", "opencode"]


# -- the points ------------------------------------------------------------------------

def _points_both(env=None):
    import moxi_turns as turns

    read = turns.opencode_points(env)
    assert opencode.OpenCodeHarness.tool_points() == {"pre": read["pre"],
                                                      "after": read["after"]}
    return read


def test_the_points_read_false_with_no_plugin_placed():
    read = _points_both(dict(os.environ))
    assert (read["pre"], read["after"]) == (False, False)
    assert "is not in" in read["reason"]


def test_the_points_read_true_only_for_this_turns_own_plugin_naming_this_ping(
        some_opencode):
    opencode_plugin.place()
    assert _points_both(dict(os.environ)) == {"pre": True, "after": True, "reason": ""}
    target = plugins_dir() / opencode_plugin.PLUGIN_FILE
    target.write_bytes(target.read_bytes() + b"\n// older\n")
    read = _points_both(dict(os.environ))
    assert (read["pre"], read["after"]) == (False, False)
    assert "differs from the plugin this turns ships" in read["reason"]
    opencode_plugin.place(ping=["/another/env/moxi-turns-ping", "--guards-only"])
    read = _points_both(dict(os.environ))
    assert (read["pre"], read["after"]) == (False, False)
    assert "doesn't name this environment's ping" in read["reason"]
    opencode_plugin.place()
    assert _points_both()["pre"] is True


def test_the_points_are_read_for_the_env_named(some_opencode, tmp_path):
    opencode_plugin.place()
    elsewhere = {**os.environ, "XDG_CONFIG_HOME": str(tmp_path / "elsewhere")}
    assert opencode_plugin.points(elsewhere)["pre"] is False
    assert opencode_plugin.points(dict(os.environ))["pre"] is True


# -- the copies ------------------------------------------------------------------------

def _const(name: str) -> str:
    found = re.search(rf'^const {name} = (.*)$', SOURCE, re.MULTILINE)
    assert found is not None, name
    return found.group(1)


def test_its_removal_match_is_the_guards():
    assert _const("REMOVAL_MATCH") == f"String.raw`{REMOVAL_MATCH}`"


def test_its_tools_are_the_guards_opencode_patterns():
    by_id = {f"turns.{g.name}": g for g in GUARDS}
    assert json.loads(_const("SHELL_TOOLS")) == list(by_id[seen.REMOVAL_ID].patterns("opencode"))
    assert json.loads(_const("SPAWN_TOOLS")) == \
        list(by_id[seen.NO_NESTED_AGENTS_ID].patterns("opencode"))
    # The cover rules it copies: removal's on `command`, no-nested-agents' from a subagent.
    assert by_id[seen.REMOVAL_ID].match == {"command": REMOVAL_MATCH}
    assert by_id[seen.NO_NESTED_AGENTS_ID].who == "agents"


def test_its_reasons_are_the_stand_ins():
    assert json.loads(_const("REMOVAL_DENY")) == seen.STAND_IN_REASONS["removal"]
    assert json.loads(_const("NESTED_DENY")) == seen.STAND_IN_REASONS["no_nested_agents"]


def test_its_hook_result_bounds_and_name_rule_are_turns_own():
    assert int(_const("TEXT_MAX_CHARS")) == hookresults.TEXT_MAX_CHARS
    assert eval(_const("FILE_MAX_BYTES"), {"__builtins__": {}}) == hookresults.FILE_MAX_BYTES
    assert eval(_const("HARNESS_MAX_BYTES"), {"__builtins__": {}}) == \
        hookresults.HARNESS_MAX_BYTES
    assert eval(_const("SWEEP_INTERVAL_S"), {"__builtins__": {}}) == \
        hookresults.SWEEP_INTERVAL_S
    assert _const("SAFE_SESSION") == f"/{hookresults.SAFE_SESSION_PATTERN}/"


def test_its_settings_file_names_the_ping_and_the_record(tmp_path):
    path = opencode_plugin.write_settings(tmp_path, ping=["/env/bin/moxi-turns-ping", "-x"])
    assert path.name == opencode_plugin.SETTINGS_FILE
    assert json.loads(path.read_text()) == {
        "ping": ["/env/bin/moxi-turns-ping", "-x"],
        "guards_seen": str(seen.record_path()),
        "hook_results": str(hookresults.harness_dir("opencode")),
    }


# -- under node --------------------------------------------------------------------------

@needs_node
@pytest.mark.parametrize("shape", SHAPES, ids=SHAPE_IDS)
def test_it_refuses_what_the_ping_refuses_and_passes_the_rest(turns_env, tmp_path, shape):
    write_config(turns_env, "[guards]\nremoval = true\nno_nested_agents = true\n")
    out = run_plugin(tmp_path, [SHELL_RM, SHELL_LS, CHILD_TASK, MAIN_TASK], ping=REAL_PING,
                     shape=shape)
    assert out["exports"] == ["default"]
    assert (out["id"], out["keys"]) == ("moxi.turns.guards", ["id", "server", "setup"])
    assert out["answers"] == [removal.HARNESS_REASONS["opencode"]["T"], None,
                              NO_NESTED_AGENTS_DENY, None]


@needs_node
@pytest.mark.parametrize("shape", SHAPES, ids=SHAPE_IDS)
def test_each_kind_of_refusal_is_recorded_before_it_is_thrown(turns_env, tmp_path, shape):
    ping_reason = "refused by the ping \u00b5"
    ping = [sys.executable, "-c",
            f"import json; print(json.dumps({{'deny': {ping_reason!r}}}))"]
    first = {**SHELL_LS, "call": "ping-call"}
    out = run_plugin(tmp_path, [first], ping=ping, shape=shape)
    assert out["answers"] == [ping_reason]

    second = {**CHILD_TASK, "call": "record-call"}
    out = run_plugin(tmp_path, [second], ping=[sys.executable, "-c", "pass"], shape=shape)
    assert out["answers"] == [seen.STAND_IN_REASONS["no_nested_agents"]]

    records = hookresults.read("opencode", "main-1") + \
        hookresults.read("opencode", "child-1")
    assert len(records) == 2
    assert [{key: record[key] for key in record if key != "at"} for record in records] == [
        {"harness": "opencode", "session_id": "main-1", "agent_id": None,
         "event": "tool.execute.before", "tool": "bash", "tool_use_id": "ping-call",
         "outcome": "refused", "text": ping_reason,
         "text_bytes": len(ping_reason.encode())},
        {"harness": "opencode", "session_id": "child-1", "agent_id": "child-1",
         "event": "tool.execute.before", "tool": "task", "tool_use_id": "record-call",
         "outcome": "refused", "text": seen.STAND_IN_REASONS["no_nested_agents"],
         "text_bytes": len(seen.STAND_IN_REASONS["no_nested_agents"].encode())},
    ]
    # A refusal stamped on a whole second is written with no fraction and reads as an int.
    assert all(isinstance(record["at"], (int, float)) and not isinstance(record["at"], bool)
               and math.isfinite(record["at"]) for record in records)


@needs_node
def test_a_call_that_runs_writes_no_hook_result(turns_env, tmp_path):
    out = run_plugin(tmp_path, [SHELL_LS], ping=[sys.executable, "-c", "print('{}')"])
    assert out["answers"] == [None]
    assert hookresults.read("opencode", "main-1") == []


@needs_node
def test_a_refusal_keeps_the_full_byte_count_and_cuts_text_by_code_points(turns_env,
                                                                          tmp_path):
    reason = chr(0x1F642) * (hookresults.TEXT_MAX_CHARS + 10)
    ping_script = tmp_path / "long_ping.py"
    ping_script.write_text(
        "import json\n"
        f"reason = chr(0x1f642) * {hookresults.TEXT_MAX_CHARS + 10}\n"
        "print(json.dumps({'deny': reason}))\n")
    ping = [sys.executable, str(ping_script)]
    out = run_plugin(tmp_path, [SHELL_LS], ping=ping)
    assert out["answers"] == [reason]
    [record] = hookresults.read("opencode", "main-1")
    assert record["text"] == reason[:hookresults.TEXT_MAX_CHARS]
    assert record["text_bytes"] == len(reason.encode())


@needs_node
def test_a_failed_hook_result_write_still_throws_the_refusal(turns_env, tmp_path):
    not_dir = tmp_path / "not-a-dir"
    not_dir.write_text("x")
    out = run_plugin(tmp_path, [SHELL_RM], ping=[sys.executable, "-c", "pass"],
                     hook_results=not_dir)
    assert out["answers"] == [seen.STAND_IN_REASONS["removal"]]


@needs_node
def test_parallel_refusals_write_whole_lines(turns_env, tmp_path):
    results_dir = hookresults.harness_dir("opencode")
    settings = {"guards_seen": str(seen.record_path()), "hook_results": str(results_dir)}
    cases = [{**SHELL_RM, "call": f"c-{number}"} for number in range(32)]
    out = run_plugin(tmp_path, cases, ping=False, settings=settings, mode="parallel")
    assert out["answers"] == [seen.STAND_IN_REASONS["removal"]] * len(cases)
    path = hookresults.record_path("opencode", "main-1")
    raw = path.read_bytes()
    assert raw.endswith(b"\n") and len(raw.splitlines()) == len(cases)
    records = [json.loads(line) for line in raw.splitlines()]
    assert {record["tool_use_id"] for record in records} == \
        {case["call"] for case in cases}


@needs_node
def test_the_session_file_rolls_once_and_a_failed_rename_writes_nothing(turns_env,
                                                                         tmp_path):
    results_dir = hookresults.harness_dir("opencode")
    settings = {"guards_seen": str(seen.record_path()), "hook_results": str(results_dir)}
    cases = [{**SHELL_RM, "call": f"c-{number}"} for number in range(12)]
    out = run_plugin(tmp_path, cases, ping=False, settings=settings,
                     constants={"FILE_MAX_BYTES": "900"})
    assert out["answers"] == [seen.STAND_IN_REASONS["removal"]] * len(cases)
    path = hookresults.record_path("opencode", "main-1")
    older = path.with_name(path.name + ".1")
    assert path.is_file() and older.is_file()
    assert not path.with_name(path.name + ".1.1").exists()
    assert all(json.loads(line)["session_id"] == "main-1"
               for file in (older, path) for line in file.read_text().splitlines())

    before = b"x" * 850
    path.write_bytes(before)
    older.unlink()
    older.mkdir()
    out = run_plugin(tmp_path, [{**SHELL_RM, "call": "lost"}], ping=False,
                     settings=settings, constants={"FILE_MAX_BYTES": "900"})
    assert out["answers"] == [seen.STAND_IN_REASONS["removal"]]
    assert path.read_bytes() == before


@needs_node
def test_an_unsafe_session_id_uses_turns_hashed_file_name(turns_env, tmp_path):
    session_id = "unsafe/session?"
    call = {**SHELL_RM, "session": session_id}
    out = run_plugin(tmp_path, [call], ping=[sys.executable, "-c", "pass"])
    assert out["answers"] == [seen.STAND_IN_REASONS["removal"]]
    path = hookresults.record_path("opencode", session_id)
    assert path.name == f"{hookresults.file_name(session_id)}.jsonl"
    assert path.is_file() and json.loads(path.read_text())["session_id"] == session_id


@needs_node
@pytest.mark.parametrize("shape", SHAPES, ids=SHAPE_IDS)
def test_the_stamped_sweep_removes_the_least_recently_written_sessions(turns_env,
                                                                        tmp_path, shape):
    results_dir = hookresults.harness_dir("opencode")
    results_dir.mkdir(parents=True)
    paths = [results_dir / name for name in
             ("old.jsonl.1", "old.jsonl", "middle.jsonl", "new.jsonl")]
    for number, path in enumerate(paths):
        path.write_bytes(b"x" * 70)
        os.utime(path, (100 + number, 100 + number))
    settings = {"guards_seen": str(seen.record_path()), "hook_results": str(results_dir)}
    run_plugin(tmp_path, [], ping=False, settings=settings,
               constants={"HARNESS_MAX_BYTES": "160"}, mode="wait-sweep", shape=shape)
    assert not paths[0].exists() and not paths[1].exists()
    assert paths[2].exists() and paths[3].exists()
    stamp = results_dir / hookresults.SWEEP_FILE
    assert stamp.is_file()

    later = results_dir / "later.jsonl"
    later.write_bytes(b"x" * 70)
    os.utime(later, (50, 50))
    run_plugin(tmp_path, [], ping=False, settings=settings,
               constants={"HARNESS_MAX_BYTES": "160"}, mode="wait-sweep", shape=shape)
    assert later.exists(), "the fresh stamp should hold the second sweep"


@needs_node
@pytest.mark.parametrize("shape", SHAPES, ids=SHAPE_IDS)
def test_a_leftover_sweep_lock_does_not_stop_later_sweeps(turns_env, tmp_path, shape):
    results_dir = hookresults.harness_dir("opencode")
    results_dir.mkdir(parents=True)
    paths = [results_dir / name for name in ("old.jsonl", "middle.jsonl", "new.jsonl")]
    for number, path in enumerate(paths):
        path.write_bytes(b"x" * 70)
        os.utime(path, (100 + number, 100 + number))
    lock = results_dir / f"{hookresults.SWEEP_FILE}.lock"
    lock.write_text("")
    os.utime(lock, (100, 100))
    settings = {"guards_seen": str(seen.record_path()), "hook_results": str(results_dir)}
    run_plugin(tmp_path, [], ping=False, settings=settings,
               constants={"HARNESS_MAX_BYTES": "160"}, mode="wait-sweep", shape=shape)
    kept = sum(path.stat().st_size for path in paths if path.exists())
    assert kept <= 160
    assert (results_dir / hookresults.SWEEP_FILE).is_file()


@needs_node
@pytest.mark.parametrize("shape", SHAPES, ids=SHAPE_IDS)
def test_a_sweep_lock_left_by_a_dead_process_is_taken_over(turns_env, tmp_path, shape):
    results_dir = hookresults.harness_dir("opencode")
    results_dir.mkdir(parents=True)
    paths = [results_dir / name for name in ("old.jsonl", "middle.jsonl", "new.jsonl")]
    for number, path in enumerate(paths):
        path.write_bytes(b"x" * 70)
        os.utime(path, (100 + number, 100 + number))
    lock = results_dir / f"{hookresults.SWEEP_FILE}.lock"
    lock.write_text("999999999\n")
    settings = {"guards_seen": str(seen.record_path()), "hook_results": str(results_dir)}
    run_plugin(tmp_path, [], ping=False, settings=settings,
               constants={"HARNESS_MAX_BYTES": "160"}, mode="wait-sweep", shape=shape)
    kept = sum(path.stat().st_size for path in paths if path.exists())
    assert kept <= 160
    assert (results_dir / hookresults.SWEEP_FILE).is_file()


@needs_node
def test_settings_from_before_hook_results_write_nothing(turns_env, tmp_path):
    old_settings = {"ping": [sys.executable, "-c", "pass"],
                    "guards_seen": str(seen.record_path())}
    out = run_plugin(tmp_path, [SHELL_RM], ping=False, settings=old_settings)
    assert out["answers"] == [seen.STAND_IN_REASONS["removal"]]
    assert not hookresults.harness_dir("opencode").exists()


@needs_node
@pytest.mark.parametrize("shape", SHAPES, ids=SHAPE_IDS)
def test_its_ping_matches_a_string_at_any_input_depth(turns_env, tmp_path, shape):
    guard = tmp_path / "any-string.toml"
    guard.write_text('[[guard]]\nname = "any-string"\ncalls = { opencode = ["*"] }\n'
                     'match = { "*" = "\\\\bagy\\\\b" }\ndeny = "no agy"\n')
    write_config(turns_env, f'[guards]\nrun = [{json.dumps(str(guard))}]\n')
    cases = [
        {"tool": "mcp", "session": "main-1",
         "args": {"request": {"command": "agy --help"}}},
        {"tool": "bash", "session": "main-1", "args": {"argv": [7, [False, "agy"]]}},
        {"tool": "bash", "session": "main-1",
         "args": {"count": 7, "ready": True, "nothing": None}},
        {"tool": "bash", "session": "main-1",
         "args": {"command": "muse", "nested": {"argv": ["--help"]}}},
    ]
    out = run_plugin(tmp_path, cases, ping=REAL_PING, shape=shape)
    assert out["answers"] == ["no agy", "no agy", None, None]


@needs_node
@pytest.mark.parametrize("shape", SHAPES, ids=SHAPE_IDS)
@pytest.mark.parametrize("ping", [
    [sys.executable, "-c", "pass"],                        # exits without an answer
    [sys.executable, "-c", "print('not json')"],           # an answer that doesn't read
    ["/no/such/moxi-turns-ping"],                          # can't start
    False,                                                 # no settings file at all
], ids=["silent", "garbled", "cant-start", "no-settings"])
def test_a_ping_with_no_answer_refuses_only_a_covered_call_by_the_record(
        turns_env, tmp_path, ping, shape):
    out = run_plugin(tmp_path, [SHELL_RM, SHELL_LS, CHILD_TASK, MAIN_TASK], ping=ping,
                     shape=shape)
    # No record: both facts stand on.
    assert out["answers"] == [seen.STAND_IN_REASONS["removal"], None,
                              seen.STAND_IN_REASONS["no_nested_agents"], None]


@needs_node
@pytest.mark.parametrize("shape", SHAPES, ids=SHAPE_IDS)
def test_the_record_decides_which_covered_calls_are_refused(turns_env, tmp_path, shape):
    out = run_plugin(tmp_path, [SHELL_RM, CHILD_TASK], ping=[sys.executable, "-c", "pass"],
                     record={"removal": False, "no_nested_agents": True, "ask_step": False},
                     shape=shape)
    assert out["answers"] == [None, seen.STAND_IN_REASONS["no_nested_agents"]]


@needs_node
def test_a_ping_that_hangs_past_the_wall_refuses_a_covered_call(turns_env, tmp_path):
    # One call: the wall is 10 s. Past it the plugin decides as with no answer, whose
    # pass of an uncovered call the test above holds.
    hang = [sys.executable, "-c", "import time; time.sleep(60)"]
    out = run_plugin(tmp_path, [SHELL_RM], ping=hang, timeout=90)
    assert out["answers"] == [seen.STAND_IN_REASONS["removal"]]


@needs_node
@pytest.mark.parametrize("shape", SHAPES, ids=SHAPE_IDS)
def test_a_session_whose_parent_cant_be_read_counts_as_a_subagents(turns_env, tmp_path, shape):
    write_config(turns_env, "[guards]\nno_nested_agents = true\n")
    out = run_plugin(tmp_path, UNREAD_TASKS, ping=REAL_PING, shape=shape)
    assert out["answers"] == [NO_NESTED_AGENTS_DENY] * 2
    # And by the record, when the ping doesn't answer.
    out = run_plugin(tmp_path, UNREAD_TASKS, ping=[sys.executable, "-c", "pass"], shape=shape)
    assert out["answers"] == [seen.STAND_IN_REASONS["no_nested_agents"]] * 2


@needs_node
@pytest.mark.parametrize("shape", SHAPES, ids=SHAPE_IDS)
def test_each_shape_gives_the_ping_the_same_call(tmp_path, shape):
    # A ping that keeps what it was given and lets the call run.
    kept = tmp_path / "calls.jsonl"
    keep = [sys.executable, "-c",
            "import sys; open(sys.argv[1], 'a', encoding='utf-8')"
            ".write(sys.stdin.read() + '\\n'); print('{}')", str(kept)]
    out = run_plugin(tmp_path, [SHELL_RM, CHILD_TASK], ping=keep, shape=shape)
    assert out["answers"] == [None, None]
    calls = [json.loads(line) for line in kept.read_text("utf-8").splitlines()]
    for call in calls:
        assert Path(call.pop("cwd")).resolve() == tmp_path.resolve()
    assert calls == [
        {"tool_name": "bash", "tool_input": SHELL_RM["args"], "session_id": "main-1",
         "tool_use_id": "c-1"},
        {"tool_name": "task", "tool_input": CHILD_TASK["args"], "session_id": "child-1",
         "tool_use_id": "c-1", "agent_id": "child-1"}]


@needs_node
def test_it_refuses_opencode_2s_shell_and_subagent_calls(turns_env, tmp_path):
    write_config(turns_env, "[guards]\nremoval = true\nno_nested_agents = true\n")
    cases = [SHELL2_RM, SHELL2_LS, CHILD_SUBAGENT, MAIN_SUBAGENT]
    out = run_plugin(tmp_path, cases, ping=REAL_PING, shape="2")
    assert out["answers"] == [removal.HARNESS_REASONS["opencode"]["T"], None,
                               NO_NESTED_AGENTS_DENY, None]
    # And by the record, when the ping doesn't answer.
    out = run_plugin(tmp_path, cases, ping=[sys.executable, "-c", "pass"], shape="2")
    assert out["answers"] == [seen.STAND_IN_REASONS["removal"], None,
                               seen.STAND_IN_REASONS["no_nested_agents"], None]


@needs_node
@pytest.mark.parametrize("named", ["bash", "shell"])
@pytest.mark.parametrize("shape", SHAPES, ids=SHAPE_IDS)
def test_a_guard_on_one_name_of_a_tool_stops_its_calls_under_either_name(
        turns_env, tmp_path, shape, named):
    spawn = "task" if named == "bash" else "subagent"
    guard = tmp_path / "one-name.toml"
    guard.write_text(
        '[[guard]]\nname = "no-rm"\n'
        f'calls = {{ opencode = ["{named}"] }}\n'
        'match = { command = "\\\\brm\\\\b" }\ndeny = "no rm"\n'
        '[[guard]]\nname = "no-spawn"\n'
        f'calls = {{ opencode = ["{spawn}"] }}\nwho = "agents"\ndeny = "no spawn"\n')
    write_config(turns_env, f'[guards]\nrun = [{json.dumps(str(guard))}]\n')
    child_rm = {**SHELL_RM, "session": "child-1"}
    cases = [SHELL_RM, SHELL_LS, child_rm, SHELL2_RM, SHELL2_LS, {**child_rm, "tool": "shell"},
             CHILD_TASK, MAIN_TASK, CHILD_SUBAGENT, MAIN_SUBAGENT]
    out = run_plugin(tmp_path, cases, ping=REAL_PING, shape=shape)
    assert out["answers"] == ["no rm", None, "no rm", "no rm", None, "no rm",
                              "no spawn", None, "no spawn", None]


@needs_node
def test_a_guard_reads_opencode_2s_patch_and_its_edits_path(turns_env, tmp_path):
    guard = tmp_path / "files.toml"
    guard.write_text(
        '[[guard]]\nname = "no-patch"\ncalls = { opencode = ["apply_patch"] }\n'
        'match = { patchText = "\\\\.env" }\ndeny = "no patch"\n'
        '[[guard]]\nname = "no-env"\ncalls = { opencode = ["edit", "write"] }\n'
        'match = { filePath = "\\\\.env$" }\ndeny = "no env"\n')
    write_config(turns_env, f'[guards]\nrun = [{json.dumps(str(guard))}]\n')

    def call(tool, **args):
        return {**SHELL2_LS, "tool": tool, "args": args}

    patch = "*** Begin Patch\n*** Add File: {}\n+hi\n*** End Patch"
    out = run_plugin(tmp_path, [
        call("patch", patchText=patch.format(".env")),
        call("patch", patchText=patch.format("a.txt")),
        call("write", path=".env", content="x"), call("write", path="a.txt", content="x"),
        call("edit", path=".env", oldString="x", newString="y")], ping=REAL_PING, shape="2")
    assert out["answers"] == ["no patch", None, "no env", None, "no env"]


@needs_node
def test_the_first_answer_line_counts_though_the_ping_runs_on_past_the_wall(
        turns_env, tmp_path):
    # It answers at once, then runs on past the 10 s wall, as a ping writing its record on
    # a slow machine may; the answer it printed is the one the plugin acts on.
    late = [sys.executable, "-c",
            "import json, time; print(json.dumps({'deny': 'refused by a guard'}), "
            "flush=True); time.sleep(11)"]
    out = run_plugin(tmp_path, [SHELL_LS], ping=late, timeout=90)
    assert out["answers"] == ["refused by a guard"]


# -- where turns places it ----------------------------------------------------------------

REAL_OPENCODE = shutil.which("opencode")
needs_opencode = pytest.mark.skipif(REAL_OPENCODE is None, reason="no OpenCode on PATH")
# A fresh fenced home makes OpenCode install its matching plugin runtime before it can
# report the resolved config. On a loaded CI runner that bootstrap can take over 90 s.
RESOLVE_CONFIG_TIMEOUT_S = 240
#: The environment the run started with, read before any test's fence moves the homes:
#: it names the real OpenCode's own config folder, where a matching install may wait.
REAL_OPENCODE_ENV = dict(os.environ)


@pytest.fixture(scope="session")
def opencode_install_seed(tmp_path_factory):
    """A matching installed plugin runtime, and one cache for the network fallback."""
    root = tmp_path_factory.mktemp("opencode-install")
    npm_cache = root / "npm-cache"
    npm_cache.mkdir()
    if REAL_OPENCODE is None:
        return None, npm_cache
    # The child runs in the fenced environment: the fence refuses one whose homes are
    # the real ones. The real config folder is found here by OpenCode's own rule instead.
    version_done = subprocess.run(
        [REAL_OPENCODE, "--version"], capture_output=True, text=True, timeout=60,
        env=dict(os.environ), stdin=subprocess.DEVNULL,
    )
    found = re.search(r"(\d+\.\d+\.\d+)", version_done.stdout)
    if version_done.returncode != 0 or found is None:
        return None, npm_cache
    version = found.group(1)
    candidates = [opencode_plugin.plugin_dir(REAL_OPENCODE_ENV).parent]
    executable = Path(REAL_OPENCODE).resolve()
    candidates.extend(executable.parents)
    for candidate in dict.fromkeys(candidates):
        package = candidate / "package.json"
        lock = candidate / "package-lock.json"
        installed = candidate / "node_modules" / "@opencode-ai" / "plugin" / "package.json"
        try:
            dependency = json.loads(package.read_text())["dependencies"]["@opencode-ai/plugin"]
            installed_version = json.loads(installed.read_text())["version"]
        except (OSError, KeyError, TypeError, ValueError):
            continue
        if dependency == installed_version == version and lock.is_file():
            return candidate, npm_cache
    return None, npm_cache


def seed_opencode_install(seed: Path | None) -> None:
    """Copy `seed`'s dependency install into this test's fenced OpenCode config."""
    if seed is None:
        return
    config_dir = plugins_dir().parent
    config_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(seed / "package.json", config_dir)
    shutil.copy2(seed / "package-lock.json", config_dir)
    shutil.copytree(seed / "node_modules", config_dir / "node_modules")


def plugins_dir():
    return opencode_plugin.plugin_dir()


def test_the_plugin_dir_is_xdg_config_home_else_dot_config(tmp_path):
    home = {"HOME": str(tmp_path / "h"), "USERPROFILE": str(tmp_path / "h")}
    assert opencode_plugin.plugin_dir({**home, "XDG_CONFIG_HOME": str(tmp_path / "x")}) == \
        tmp_path / "x" / "opencode" / "plugins"
    for unset in ({}, {"XDG_CONFIG_HOME": ""}):
        assert opencode_plugin.plugin_dir({**home, **unset}) == \
            tmp_path / "h" / ".config" / "opencode" / "plugins"


@pytest.fixture
def no_opencode(monkeypatch):
    monkeypatch.setattr(opencode, "resolve_binary", lambda path=None: None)


@pytest.fixture
def some_opencode(monkeypatch):
    monkeypatch.setattr(opencode, "resolve_binary", lambda path=None: "/x/opencode")


@pytest.fixture
def opencode_cli(monkeypatch):
    """A stand-in OpenCode whose dry run and config reports speak the current contract."""
    original_run = subprocess.run
    report = {"outcome": "loaded", "commands": []}

    def run(argv, *args, **kwargs):
        if argv[0] != "/x/opencode":
            return original_run(argv, *args, **kwargs)
        report["commands"].append(list(argv[1:]))
        if argv[1:] == ["--version"]:
            return subprocess.CompletedProcess(argv, 0, "opencode v2.4.3\n", "")
        if argv[1] == "models":
            target = plugins_dir() / opencode_plugin.PLUGIN_FILE
            loading = (f'timestamp=x level=INFO msg="loading plugin" id={target} '
                       f'entrypoint={target.as_uri()}\n')
            shutdown = 'timestamp=x level=INFO message="shutdown started" signal=SIGTERM\n'
            if report["outcome"] == "loaded":
                return subprocess.CompletedProcess(argv, 0, "models\n", loading + shutdown)
            if report["outcome"] == "named":
                reason = ("Plugin must export a default definition with an id and an "
                          "effect or setup function.")
                failed = (f'timestamp=x level=WARN message="failed to load plugin" '
                          f'target="{target}" cause="Cause([Fail({reason})])"\n')
                return subprocess.CompletedProcess(argv, 0, "", loading + failed + shutdown)
            if report["outcome"] == "invalid":
                failed = (f'timestamp=x level=WARN message="failed to load plugin" '
                          f'target={target} cause="Cause([Die(BuildMessage: Unexpected ,)])"\n')
                return subprocess.CompletedProcess(argv, 0, "", loading + failed + shutdown)
            if report["outcome"] == "setup-throws":
                failed = ('timestamp=x level=WARN message="failed to load plugin" '
                          'plugin.id=moxi.turns.guards '
                          'cause="Cause([Die(Error: setup-failed-test)])"\n')
                return subprocess.CompletedProcess(argv, 0, "", loading + failed + shutdown)
            if report["outcome"] == "wrong-id-throws":
                failed = ('timestamp=x level=WARN message="failed to load plugin" '
                          'plugin.id=different.guard '
                          'cause="Cause([Die(Error: wrong-id-failed-test)])"\n')
                return subprocess.CompletedProcess(argv, 0, "", loading + failed + shutdown)
            if report["outcome"] == "transport":
                return subprocess.CompletedProcess(
                    argv, 1, "", loading + "\x1b[91mError: \x1b[0mTransport: ECONNRESET\n")
            if report["outcome"] == "transport-zero":
                return subprocess.CompletedProcess(
                    argv, 0, "", loading + "\x1b[91mError: \x1b[0mTransport: ECONNRESET\n")
            if report["outcome"] == "bad-config":
                return subprocess.CompletedProcess(argv, 1, "", "Error: Config is not valid JSON\n")
            if report["outcome"] == "bare-exit":
                return subprocess.CompletedProcess(argv, 1, "", "")
            if report["outcome"] == "prefix":
                alternate = Path(f"{target}.alternate") / "other.js"
                loading = (f'timestamp=x level=INFO msg="loading plugin" id={alternate} '
                           f'entrypoint={alternate.as_uri()}\n')
                return subprocess.CompletedProcess(argv, 0, "models\n", loading + shutdown)
            if report["outcome"] == "early":
                return subprocess.CompletedProcess(argv, 0, "", loading)
            if report["outcome"] == "unavailable":
                raise OSError("dry run unavailable")
            return subprocess.CompletedProcess(argv, 0, "", shutdown)
        if argv[1:] == ["debug", "config"]:
            if report["outcome"] == "config":
                target = plugins_dir() / opencode_plugin.PLUGIN_FILE
                stdout = json.dumps({"plugin_origins": [
                    {"spec": target.as_uri(), "scope": "global"}]})
                return subprocess.CompletedProcess(argv, 0, stdout, "")
            return subprocess.CompletedProcess(argv, 0, "[]", "")
        raise AssertionError(argv)

    monkeypatch.setattr(subprocess, "run", run)

    def run_through_tree(binary, args, *, include_stderr=False, **_kwargs):
        try:
            done = run([binary, *args])
        except OSError:
            return opencode.COULD_NOT_RUN, ""
        output = f"{done.stderr}\n{done.stdout}" if include_stderr else done.stdout
        return done.returncode, output

    monkeypatch.setattr(opencode, "run_opencode", run_through_tree)
    return report


def test_setup_places_the_plugin_and_its_settings_and_teardown_takes_them_out(
        some_opencode, capsys):
    # OpenCode's own files in its config folder, and a plugin of the user's.
    config_dir = plugins_dir().parent
    plugins_dir().mkdir(parents=True)
    (config_dir / "package.json").write_text("{}")
    (config_dir / ".gitignore").write_text("node_modules\n")
    (config_dir / "node_modules").mkdir()
    (plugins_dir() / "mine.js").write_text("export const Mine = async () => ({})\n")
    assert harness_setup.setup() == 0, capsys.readouterr()
    assert (plugins_dir() / opencode_plugin.PLUGIN_FILE).read_bytes() == \
        opencode_plugin.plugin_source().read_bytes()
    assert json.loads((plugins_dir() / opencode_plugin.SETTINGS_FILE).read_text()) == {
        "ping": opencode_plugin.ping_argv(), "guards_seen": str(seen.record_path()),
        "hook_results": str(hookresults.harness_dir("opencode"))}
    assert "placed the OpenCode guards plugin" in capsys.readouterr().out
    # The only script of turns' there is the plugin: OpenCode loads every top-level .js.
    assert sorted(p.name for p in plugins_dir().iterdir()) == sorted(
        ["mine.js", opencode_plugin.PLUGIN_FILE, opencode_plugin.SETTINGS_FILE])
    assert harness_setup.teardown() == 0, capsys.readouterr()
    assert sorted(p.name for p in plugins_dir().iterdir()) == ["mine.js"]
    assert sorted(p.name for p in config_dir.iterdir()) == \
        [".gitignore", "node_modules", "package.json", "plugins"]


def test_a_second_place_writes_nothing_and_a_moved_ping_rewrites_the_settings():
    first = opencode_plugin.place(ping=["/a/moxi-turns-ping"])
    assert first.startswith("placed")
    assert opencode_plugin.place(ping=["/a/moxi-turns-ping"]).startswith(
        "the OpenCode guards plugin is in place")
    assert opencode_plugin.place(ping=["/b/moxi-turns-ping"]).startswith("placed")
    settings = json.loads((plugins_dir() / opencode_plugin.SETTINGS_FILE).read_text())
    assert settings["ping"] == ["/b/moxi-turns-ping"]


def test_removal_with_nothing_placed_does_nothing():
    assert opencode_plugin.remove() == []


def test_setup_without_opencode_skips_its_step_and_makes_no_config_dir(no_opencode, capsys):
    assert not plugins_dir().parent.exists()
    assert harness_setup.setup() == 0
    out = capsys.readouterr().out
    assert f"turns: {opencode_plugin.SKIPPED}" in out
    assert "moxi install turns again once OpenCode is installed" in opencode_plugin.SKIPPED
    assert not plugins_dir().parent.exists()


def test_installed_is_opencode_found_as_the_host_finds_it(monkeypatch, tmp_path):
    seen_paths = []

    def resolve(path=None):
        seen_paths.append(path)
        return None

    monkeypatch.setattr(opencode, "resolve_binary", resolve)
    assert not opencode_plugin.installed({"PATH": str(tmp_path)})
    assert seen_paths == [str(tmp_path)]
    monkeypatch.setattr(opencode, "resolve_binary", lambda path=None: "/x/opencode")
    assert opencode_plugin.installed()


def test_teardown_removes_the_plugin_once_opencode_is_gone(monkeypatch, capsys):
    opencode_plugin.place(ping=["/a/moxi-turns-ping"])
    monkeypatch.setattr(opencode, "resolve_binary", lambda path=None: None)
    assert not opencode_plugin.installed()
    assert harness_setup.teardown() == 0, capsys.readouterr()
    assert not opencode_plugin.is_placed()
    assert "removed the OpenCode guards plugin" in capsys.readouterr().out


def test_setup_that_cannot_place_the_plugin_fails(some_opencode, capsys):
    plugins_dir().parent.mkdir(parents=True)
    plugins_dir().write_text("not a folder")
    assert harness_setup.setup() == 1
    assert "cannot place the OpenCode guards plugin" in capsys.readouterr().err


# -- a session typed by hand and one under turns' host ------------------------------------

#: OpenCode's loading rules, under node: every `*.js`/`*.ts` at the top level of
#: `{plugin,plugins}` in the global config folder (`XDG_CONFIG_HOME`, else `.config` in
#: the home folder), with the plugins `OPENCODE_CONFIG_CONTENT` names, deduped by file URL;
#: none under `OPENCODE_PURE`. `rule` "1" is OpenCode 1's: a default export holding
#: `server` is the plugin, else every export is one, and each runs its
#: `tool.execute.before` on each case. `rule` "2" is OpenCode 2's: a module whose default
#: export holds no string `id` and `setup` function is refused (`failed`), else `setup`
#: runs with a context and the hook it registers runs on each case.
LOADER = r"""
import { existsSync, readdirSync, readFileSync } from 'node:fs'
import { homedir } from 'node:os'
import { join } from 'node:path'
import { pathToFileURL } from 'node:url'
const [casesPath, rule] = process.argv.slice(2)
const urls = []
if (!process.env.OPENCODE_PURE) {
  const base = join(process.env.XDG_CONFIG_HOME || join(homedir(), '.config'), 'opencode')
  for (const sub of ['plugin', 'plugins']) {
    const d = join(base, sub)
    if (!existsSync(d)) continue
    for (const f of readdirSync(d).sort())
      if (/\.(js|ts)$/.test(f)) urls.push(pathToFileURL(join(d, f)).href)
  }
  const content = JSON.parse(process.env.OPENCODE_CONFIG_CONTENT || '{}')
  for (const spec of content.plugin || []) urls.push(spec)
}
const client = { session: { get: async ({ path: { id } }) => ({ data: { id } }) } }
const befores = []
const failed = []
const ctx = {
  location: { directory: process.cwd() },
  session: { get: async ({ sessionID }) => ({ id: sessionID }) },
  tool: { hook: async (name, fn) => {
    if (name === 'execute.before')
      befores.push((c) => fn({ tool: c.tool, input: c.args, sessionID: c.session, id: 'c-1',
                               codemode: false, agent: 'build', messageID: 'm-1' }))
  } },
}
for (const url of [...new Set(urls)]) {
  const mod = await import(url)
  const plugin = mod.default
  if (rule === '2') {
    if (!plugin || typeof plugin !== 'object' || typeof plugin.id !== 'string'
        || typeof plugin.setup !== 'function') {
      failed.push(url)
      continue
    }
    await plugin.setup(ctx)
    continue
  }
  const servers = plugin && typeof plugin === 'object' && typeof plugin.server === 'function'
    ? [plugin.server] : Object.values(mod)
  for (const server of servers) {
    const hooks = await server({ client, directory: process.cwd() })
    const before = hooks && hooks['tool.execute.before']
    if (before)
      befores.push((c) => before({ tool: c.tool, sessionID: c.session, callID: 'c-1' },
                                 { args: c.args }))
  }
}
const out = { loaded: [...new Set(urls)].filter((u) => !failed.includes(u)), failed,
              answers: [] }
for (const c of JSON.parse(readFileSync(casesPath, 'utf8'))) {
  try {
    for (const before of befores) await before(c)
    out.answers.push(null)
  } catch (e) {
    out.answers.push(String(e.message))
  }
}
console.log(JSON.stringify(out))
"""


def run_opencode_like(tmp_path, env, cases, rule="1") -> dict:
    driver = tmp_path / "loader.mjs"
    driver.write_text(LOADER)
    cases_path = tmp_path / "cases.json"
    cases_path.write_text(json.dumps(cases))
    done = subprocess.run([NODE, str(driver), str(cases_path), rule], capture_output=True,
                          text=True, timeout=60, env=env, cwd=tmp_path)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout.strip().splitlines()[-1])


def hosted_env(tmp_path) -> dict:
    """The environment turns' OpenCode host gives the `opencode serve` it starts."""
    return opencode.OpenCodeHarness(tmp_path, options={"model": "x/y"}).server_env()


@needs_node
@pytest.mark.parametrize("rule", SHAPES, ids=SHAPE_IDS)
@pytest.mark.parametrize("who", ["by hand", "hosted"])
def test_a_session_typed_by_hand_and_a_hosted_one_each_refuse_a_covered_call(
        who, rule, turns_env, tmp_path, some_opencode, capsys):
    write_config(turns_env, "[guards]\nremoval = true\n")
    assert harness_setup.setup() == 0, capsys.readouterr()
    env = dict(os.environ) if who == "by hand" else hosted_env(tmp_path)
    cases = [SHELL_RM, SHELL_LS] if rule == "1" else [SHELL2_RM, SHELL2_LS]
    out = run_opencode_like(tmp_path, env, cases, rule)
    # Loaded once, from the user's plugin folder: the host doesn't name it again.
    assert out["loaded"] == [(plugins_dir() / opencode_plugin.PLUGIN_FILE).as_uri()]
    assert out["answers"] == [removal.HARNESS_REASONS["opencode"]["T"], None]


@needs_node
def test_after_removal_no_session_loads_it(turns_env, tmp_path, some_opencode, capsys):
    write_config(turns_env, "[guards]\nremoval = true\n")
    assert harness_setup.setup() == 0
    assert harness_setup.teardown() == 0, capsys.readouterr()
    out = run_opencode_like(tmp_path, dict(os.environ), [SHELL_RM])
    assert out == {"loaded": [], "failed": [], "answers": [None]}


@needs_node
def test_opencode_2s_rule_refuses_a_plugin_with_no_default_definition(
        turns_env, tmp_path, some_opencode, capsys):
    # A plugin of the user's in OpenCode 1's old form, beside turns' plugin.
    write_config(turns_env, "[guards]\nremoval = true\n")
    assert harness_setup.setup() == 0, capsys.readouterr()
    mine = plugins_dir() / "mine.js"
    mine.write_text("export const Mine = async () => ({})\n")
    ours = (plugins_dir() / opencode_plugin.PLUGIN_FILE).as_uri()
    out = run_opencode_like(tmp_path, dict(os.environ), [SHELL_RM], "2")
    assert (out["loaded"], out["failed"]) == ([ours], [mine.as_uri()])
    assert out["answers"] == [removal.HARNESS_REASONS["opencode"]["T"]]
    out = run_opencode_like(tmp_path, dict(os.environ), [SHELL_RM], "1")
    assert (out["loaded"], out["failed"]) == ([mine.as_uri(), ours], [])


def resolved_plugins(env, cwd) -> list[dict]:
    """The plugins a real OpenCode resolves for `env`, from `opencode debug config`."""
    done = subprocess.run([REAL_OPENCODE, "debug", "config"], capture_output=True,
                          text=True, timeout=RESOLVE_CONFIG_TIMEOUT_S, env=env, cwd=cwd,
                          stdin=subprocess.DEVNULL)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout).get("plugin_origins") or []


def real_major() -> int | None:
    """The major version `opencode --version` prints for the OpenCode on PATH: `1.18.34`
    on OpenCode 1, `opencode v2.4.3` on OpenCode 2. None when it can't be read."""
    try:
        done = subprocess.run([REAL_OPENCODE, "--version"], capture_output=True,
                              text=True, timeout=60, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return None
    found = re.search(r"(\d+)\.\d+\.\d+", done.stdout)
    return int(found.group(1)) if done.returncode == 0 and found else None


@needs_opencode
@pytest.mark.parametrize("who", ["by hand", "hosted"])
def test_opencode_itself_loads_the_placed_plugin_once_and_not_its_settings(
        who, tmp_path, opencode_install_seed):
    if (real_major() or 0) >= 2:
        pytest.skip("OpenCode 2's debug config names no plugin_origins, and turns' host "
                    "starts OpenCode 1 only; the real run below covers OpenCode 2")
    seed, npm_cache = opencode_install_seed
    seed_opencode_install(seed)
    opencode_plugin.place(ping=["/opt/moxi/bin/moxi-turns-ping"])
    work = tmp_path / "work"
    work.mkdir()
    env = dict(os.environ) if who == "by hand" else hosted_env(work)
    env["npm_config_cache"] = str(npm_cache)
    plugin_url = (plugins_dir() / opencode_plugin.PLUGIN_FILE).as_uri()
    origins = resolved_plugins(env, work)
    assert [o["spec"] for o in origins] == [plugin_url]
    assert origins[0]["scope"] == "global"
    opencode_plugin.remove()
    assert resolved_plugins(env, work) == []


#: The command the stand-in model has a real OpenCode run: one the removal guard refuses.
REAL_RM = "cd sub && rm -rf *"


class FakeModel(BaseHTTPRequestHandler):
    """An OpenAI-compatible chat endpoint standing in for OpenCode's model. Its first
    request that offers a shell tool (`bash` on OpenCode 1, `shell` on OpenCode 2) gets
    one call of that tool running `REAL_RM`; every other request gets the text `done`.
    The server it runs under keeps each request's body in `bodies`."""

    def log_message(self, *args):
        pass

    def do_POST(self):  # noqa: N802 -- http.server's handler name
        size = int(self.headers.get("content-length") or 0)
        body = json.loads(self.rfile.read(size) or b"{}")
        names = [t.get("function", {}).get("name") for t in body.get("tools") or []]
        shell = next((n for n in ("bash", "shell") if n in names), None)
        with self.server.lock:
            self.server.bodies.append(body)
            first = shell is not None and not self.server.called
            self.server.called = self.server.called or first
        if first:
            delta = {"role": "assistant", "tool_calls": [{
                "index": 0, "id": "call_1", "type": "function",
                "function": {"name": shell, "arguments": json.dumps(
                    {"command": REAL_RM, "description": "clean sub"})}}]}
            finish = "tool_calls"
        else:
            delta, finish = {"role": "assistant", "content": "done"}, "stop"
        self.send_response(200)
        self.send_header("content-type", "text/event-stream")
        self.end_headers()
        for choice in ({"index": 0, "delta": delta, "finish_reason": None},
                       {"index": 0, "delta": {}, "finish_reason": finish}):
            chunk = {"id": "c-1", "object": "chat.completion.chunk", "created": 0,
                     "model": "m", "choices": [choice]}
            self.wfile.write(b"data: " + json.dumps(chunk).encode() + b"\n\n")
        self.wfile.write(b"data: [DONE]\n\n")


@pytest.fixture
def fake_model():
    server = ThreadingHTTPServer(("127.0.0.1", 0), FakeModel)
    server.bodies, server.called, server.lock = [], False, threading.Lock()
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=10)


@needs_opencode
@pytest.mark.live
def test_a_real_opencode_loads_the_plugin_and_refuses_a_covered_call(
        turns_env, tmp_path, fake_model):
    # The OpenCode on PATH, in this test's home, its model the stand-in: the plugin turns
    # places refuses the shell call the removal guard covers, so nothing is removed and
    # the model reads the guard's reason. Live: OpenCode 1 installs its plugin package
    # from npm into the config folder before it loads a plugin.
    write_config(turns_env, "[guards]\nremoval = true\n")
    opencode_plugin.place(ping=REAL_PING)
    major = real_major()
    assert major is not None, "opencode --version printed no version"
    work = tmp_path / "work"
    (work / "sub").mkdir(parents=True)
    (work / "sub" / "keep.txt").write_text("keep")
    url = f"http://127.0.0.1:{fake_model.server_address[1]}/v1"
    config = {"provider": {"fake": {"npm": "@ai-sdk/openai-compatible", "name": "fake",
                                      "options": {"baseURL": url, "apiKey": "x"},
                                      "models": {"m": {"name": "m", "tool_call": True}}}},
              "model": "fake/m", "permission": {"bash": "allow"}}
    env = {**os.environ, "OPENCODE_CONFIG_CONTENT": json.dumps(config),
           "OPENCODE_DISABLE_AUTOUPDATE": "1", "OPENCODE_DISABLE_MODELS_FETCH": "1"}
    # OpenCode 2 runs this one run on a private server, not its background service.
    argv = [REAL_OPENCODE, "run", *( ["--standalone"] if major >= 2 else []), "clean sub"]
    done = subprocess.run(argv, capture_output=True, text=True, timeout=180, env=env,
                          cwd=work, stdin=subprocess.DEVNULL)
    said = (done.returncode, done.stdout[-2000:], done.stderr[-2000:])
    assert fake_model.called, said
    assert (work / "sub" / "keep.txt").is_file(), said
    told = [m for b in fake_model.bodies for m in b.get("messages") or []
            if m.get("role") == "tool"]
    assert told and "turns removal guard" in json.dumps(told), said


# -- the doctor ----------------------------------------------------------------------------


def _remedy(row, problem, words, command="moxi install turns"):
    """The row's sentence, and the command when one repairs it."""
    whole = words if command is None else f"{words}. Run: {command}"
    assert (row.problem, row.fix_words, row.fix_command, row.fix) == (
        problem, words, command, whole), row


def test_the_row_is_off_with_no_plugin_and_no_opencode(no_opencode):
    row = opencode_plugin.row()
    assert (row.name, row.state, row.fix) == ("OpenCode plugin", "off", None)
    assert row.detail.startswith("OpenCode is not installed here")


@pytest.mark.parametrize("left", ["as placed", "ping gone", "edited"])
def test_a_plugin_left_from_before_reads_off_while_opencode_is_not_installed(
        left, no_opencode):
    opencode_plugin.place(ping=["/no/such/moxi-turns-ping"] if left == "ping gone" else None)
    if left == "edited":
        with open(plugins_dir() / opencode_plugin.PLUGIN_FILE, "a") as fh:
            fh.write("// edited\n")
    row = opencode_plugin.row()
    assert (row.state, row.fix) == ("off", None), row
    assert row.detail.startswith("OpenCode is not installed here")
    assert "from before" in row.detail and str(plugins_dir()) in row.detail


def test_the_row_names_a_missing_plugin_where_opencode_is(some_opencode):
    row = opencode_plugin.row()
    assert row.state == "fail" and "missing" in row.detail and str(plugins_dir()) in row.detail
    _remedy(row, "Turns' OpenCode guards plugin is missing or cannot be read, "
            "so every call runs unguarded",
            "Install turns again so it places the guards plugin")


def test_the_row_passes_once_opencode_reports_it_active_without_node(
        some_opencode, opencode_cli, monkeypatch):
    opencode_plugin.place()
    monkeypatch.setattr(shutil, "which", lambda name, path=None: None)
    row = opencode_plugin.row()
    assert row.state == "ok", row.detail
    assert row.detail == f"in {plugins_dir()}; every OpenCode run loads it but one started with --pure"
    assert [r.name for r in opencode.rows()] == ["OpenCode binary (experimental host)",
                                                 "OpenCode plugin"]
    assert ["models", "--standalone", "--print-logs", "--log-level", "info"] \
        in opencode_cli["commands"]


@pytest.mark.parametrize("settings", [None, "not json", {"ping": []},
                                      {"ping": ["/no/such/moxi-turns-ping"]}],
                         ids=["none", "garbled", "no ping", "ping gone"])
def test_the_row_fails_when_the_plugin_cant_start_its_ping(
        settings, some_opencode, opencode_cli):
    opencode_plugin.place()
    path = plugins_dir() / opencode_plugin.SETTINGS_FILE
    if settings is None:
        path.unlink()
    else:
        path.write_text(settings if isinstance(settings, str) else json.dumps(settings))
    row = opencode_plugin.row()
    assert row.state == "fail" and "by the record alone" in row.detail
    if settings == {"ping": ["/no/such/moxi-turns-ping"]}:
        problem = ("The program turns' OpenCode plugin checks calls with is not there, "
                   "so guards cannot judge them")
    else:
        problem = ("Turns' OpenCode plugin has no program to check calls with, so the "
                   "guards cannot judge them")
    _remedy(row, problem, "Install turns again so its OpenCode plugin starts the right program")


def test_the_row_fails_on_a_loadable_plugin_other_than_this_turns_ships(
        some_opencode, opencode_cli):
    opencode_plugin.place()
    with open(plugins_dir() / opencode_plugin.PLUGIN_FILE, "a") as fh:
        fh.write("// edited\n")
    row = opencode_plugin.row()
    assert row.state == "fail" and "differs" in row.detail
    assert "identity is not confirmed" in row.detail
    _remedy(row, "The placed OpenCode plugin is not the one this turns ships",
            "Install turns again so it replaces the guards plugin")


def test_the_row_fails_on_a_named_export_only_plugin_opencode_2_reports_rejected(
        some_opencode, opencode_cli, monkeypatch):
    opencode_plugin.place()
    (plugins_dir() / opencode_plugin.PLUGIN_FILE).write_text(
        "export const MoxiTurnsGuards = async ({ client, directory }) => ({})\n")
    opencode_cli["outcome"] = "named"
    monkeypatch.setattr(shutil, "which", lambda name, path=None: None)
    row = opencode_plugin.row()
    assert row.state == "fail" and "can't be loaded" in row.detail
    assert "must export a default definition" in row.detail and "unguarded" in row.detail
    _remedy(row, "OpenCode cannot load turns' guards plugin, so every call runs unguarded",
            "Install turns again so it replaces the guards plugin")


def test_the_row_fails_when_opencode_reports_its_setup_threw(
        some_opencode, opencode_cli, monkeypatch):
    opencode_plugin.place()
    (plugins_dir() / opencode_plugin.PLUGIN_FILE).write_text(
        'export default { id: "moxi.turns.guards", '
        'setup() { throw new Error("setup-failed-test") } }\n')
    opencode_cli["outcome"] = "setup-throws"
    monkeypatch.setattr(shutil, "which", lambda name, path=None: None)
    row = opencode_plugin.row()
    assert row.state == "fail" and "can't be loaded" in row.detail
    assert "setup-failed-test" in row.detail and "unguarded" in row.detail
    _remedy(row, "OpenCode cannot load turns' guards plugin, so every call runs unguarded",
            "Install turns again so it replaces the guards plugin")


def test_the_row_points_to_the_other_plugin_when_its_setup_throws(
        some_opencode, opencode_cli, monkeypatch):
    opencode_plugin.place()
    opencode_cli["outcome"] = "wrong-id-throws"
    monkeypatch.setattr(shutil, "which", lambda name, path=None: None)
    row = opencode_plugin.row()
    assert row.state == "fail" and "can't be loaded" in row.detail
    assert "wrong-id-failed-test" in row.detail and "unguarded" in row.detail
    _remedy(row, "An OpenCode plugin did not load, which can keep turns' guards plugin from working",
            "Find the plugin that fails with opencode models --standalone --print-logs "
            "--log-level info, then fix or remove it", command=None)


@pytest.mark.parametrize(("outcome", "reason"), [
    ("transport", "Transport: ECONNRESET"),
    ("transport-zero", "Transport: ECONNRESET"),
    ("bad-config", "Config is not valid JSON"),
    ("bare-exit", "OpenCode's dry run exited 1"),
])
def test_the_row_fails_when_opencodes_dry_run_ends_abnormally(
        some_opencode, opencode_cli, monkeypatch, outcome, reason):
    opencode_plugin.place()
    opencode_cli["outcome"] = outcome
    monkeypatch.setattr(shutil, "which", lambda name, path=None: None)
    row = opencode_plugin.row()
    assert row.state == "fail" and "can't be loaded" in row.detail
    assert reason in row.detail and "unguarded" in row.detail
    _remedy(row, "Turns' test run of OpenCode failed, so turns cannot tell whether its guards work there",
            "Check that OpenCode itself starts, then try the turns checks again",
            command="moxi doctor turns")


def test_the_row_requires_the_loaded_path_to_match_exactly(
        some_opencode, opencode_cli, monkeypatch):
    opencode_plugin.place()
    opencode_cli["outcome"] = "prefix"
    monkeypatch.setattr(shutil, "which", lambda name, path=None: None)
    row = opencode_plugin.row()
    assert row.state == "fail" and "did not report this plugin loading" in row.detail
    _remedy(row, "OpenCode did not report turns' guards plugin loading, so every call "
            "runs unguarded",
            "Install turns again so it replaces the guards plugin")


def test_the_row_does_not_promote_a_loading_line_without_opencodes_end(
        some_opencode, opencode_cli, monkeypatch):
    opencode_plugin.place()
    opencode_cli["outcome"] = "early"
    monkeypatch.setattr(shutil, "which", lambda name, path=None: None)
    row = opencode_plugin.row()
    assert row.state == "fail" and "shutdown report" in row.detail
    _remedy(row, "Turns' test run of OpenCode ended early, so turns cannot tell "
            "whether its guards work there",
            "Check that OpenCode itself starts, then try the turns checks again",
            command="moxi doctor turns")


@needs_node
def test_the_row_only_warns_when_opencode_cant_be_asked_and_node_confirms_the_shape(
        some_opencode, opencode_cli):
    opencode_plugin.place()
    opencode_cli["outcome"] = "unavailable"
    row = opencode_plugin.row()
    assert row.state == "warn" and "unconfirmed" in row.detail
    assert "moxi.turns.guards" in row.detail and "active" in row.detail
    _remedy(row, "OpenCode has not confirmed that turns' guards plugin is active",
            "Check that OpenCode itself starts, then try the turns checks again",
            command="moxi doctor turns")


@pytest.mark.parametrize("unconfirmed", [False, True])
@pytest.mark.parametrize("settings", ["command", "record", "both"])
def test_the_row_names_settings_that_do_not_match(
        some_opencode, opencode_cli, monkeypatch, unconfirmed, settings):
    opencode_plugin.place()
    path = plugins_dir() / opencode_plugin.SETTINGS_FILE
    data = json.loads(path.read_text())
    if settings in {"command", "both"}:
        data["ping"].append("--different-argument")
    if settings in {"record", "both"}:
        del data["guards_seen"]
    path.write_text(json.dumps(data))
    if unconfirmed:
        opencode_cli["outcome"] = "unavailable"
        monkeypatch.setattr(opencode_plugin, "_node_loadability", lambda *args: (True, ""))
    row = opencode_plugin.row()
    assert row.state == "warn"
    if unconfirmed:
        problem = ("OpenCode has not confirmed turns' plugin, and its settings do "
                   "not match this install of turns")
    elif settings == "both":
        problem = "The settings of turns' OpenCode plugin do not match this install of turns"
    elif settings == "command":
        problem = ("Turns' OpenCode plugin checks calls with a different command "
                   "than this install of turns would")
    else:
        problem = ("Turns' OpenCode plugin does not name the file where turns notes "
                   "which guards are on")
    _remedy(row, problem, "Install turns again so it rewrites the plugin and its settings")


def test_the_row_fails_on_invalid_javascript_opencode_reports_without_node(
        some_opencode, opencode_cli, monkeypatch):
    opencode_plugin.place()
    (plugins_dir() / opencode_plugin.PLUGIN_FILE).write_text(
        "export default { id: , setup() {} }\n")
    opencode_cli["outcome"] = "invalid"
    monkeypatch.setattr(shutil, "which", lambda name, path=None: None)
    row = opencode_plugin.row()
    assert row.state == "fail" and "can't be loaded" in row.detail
    assert "Unexpected ," in row.detail and "unguarded" in row.detail
    _remedy(row, "OpenCode cannot load turns' guards plugin, so every call runs unguarded",
            "Install turns again so it replaces the guards plugin")


@needs_node
def test_the_row_fails_on_invalid_javascript_through_the_node_fallback(
        some_opencode, opencode_cli):
    opencode_plugin.place()
    (plugins_dir() / opencode_plugin.PLUGIN_FILE).write_text(
        "export default { id: , setup() {} }\n")
    opencode_cli["outcome"] = "unavailable"
    row = opencode_plugin.row()
    assert row.state == "fail" and "can't be confirmed loadable" in row.detail
    assert "SyntaxError:" in row.detail and "unguarded" in row.detail
    _remedy(row, "Turns could not load its OpenCode plugin, so calls may run unguarded",
            "Install turns again so it replaces the guards plugin")


@needs_node
def test_the_node_fallback_reads_the_module_not_a_commented_default_export(
        some_opencode, opencode_cli):
    opencode_plugin.place()
    (plugins_dir() / opencode_plugin.PLUGIN_FILE).write_text(
        "// export default\nexport const MoxiTurnsGuards = async () => ({})\n")
    opencode_cli["outcome"] = "unavailable"
    row = opencode_plugin.row()
    assert row.state == "fail" and "can't be confirmed loadable" in row.detail
    assert "no default export" in row.detail and "unguarded" in row.detail
    _remedy(row, "Turns could not load its OpenCode plugin, so calls may run unguarded",
            "Install turns again so it replaces the guards plugin")


def test_the_row_fails_when_neither_opencode_nor_node_can_confirm_the_plugin(
        some_opencode, opencode_cli, monkeypatch):
    opencode_plugin.place()
    opencode_cli["outcome"] = "unavailable"
    monkeypatch.setattr(shutil, "which", lambda name, path=None: None)
    row = opencode_plugin.row()
    assert row.state == "fail" and "can't be confirmed loadable" in row.detail
    assert "dry run couldn't run" in row.detail and "node is not installed" in row.detail
    _remedy(row, "Turns could not tell whether its OpenCode plugin loads, so calls may run unguarded",
            "Check that OpenCode itself starts, then try the turns checks again",
            command="moxi doctor turns")


def test_a_guard_on_runs_in_the_plugin_once_it_is_placed(
        turns_env, some_opencode, opencode_cli):
    write_config(turns_env, "[guards]\nremoval = true\n")

    def rows():
        return {r.name: r for r in doctor.check()}

    before = rows()
    assert "plugin isn't in place for opencode" in before["guard turns.removal: opencode"].detail
    opencode_plugin.place()
    after = rows()
    assert "guard turns.removal: opencode" not in after
    assert "opencode in the plugin" in after["guards"].detail
