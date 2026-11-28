"""turns' OpenCode plugin file, run under node against a fake OpenCode client: it refuses
what the guards-only ping refuses, falls back to the record when the ping doesn't answer,
and its copies of the guards' cover rules and reasons equal the Python ones."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys

import pytest

from conftest import write_config
from moxi_turns import opencode_plugin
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

#: A fake OpenCode: a client whose `session.get` names a parent for a `child-` session,
#: returns an error result for an `error-` one and throws for a `throw-` one, and the
#: plugin's hook run on each case, each answer `null` (ran) or the thrown reason.
DRIVER = r"""
import { readFileSync } from 'node:fs'
import { pathToFileURL } from 'node:url'
const [plugin, casesPath] = process.argv.slice(2)
const mod = await import(pathToFileURL(plugin).href)
const client = { session: { get: async ({ path: { id } }) => {
  if (id.startsWith('throw-')) throw new Error('no server')
  if (id.startsWith('error-')) return { error: { name: 'NotFoundError' } }
  return { data: id.startsWith('child-') ? { id, parentID: 'main-1' } : { id } }
} } }
const hooks = await mod.MoxiTurnsGuards({ client, directory: process.cwd() })
const out = { exports: Object.keys(mod), answers: [] }
for (const c of JSON.parse(readFileSync(casesPath, 'utf8'))) {
  try {
    await hooks['tool.execute.before']({ tool: c.tool, sessionID: c.session, callID: 'c-1' },
                                       { args: c.args })
    out.answers.push(null)
  } catch (e) {
    out.answers.push(String(e.message))
  }
}
console.log(JSON.stringify(out))
"""

SHELL_RM = {"tool": "bash", "session": "main-1", "args": {"command": RM}}
SHELL_LS = {"tool": "bash", "session": "main-1", "args": {"command": "ls"}}
CHILD_TASK = {"tool": "task", "session": "child-1",
              "args": {"description": "d", "prompt": "p", "subagent_type": "general"}}
MAIN_TASK = {**CHILD_TASK, "session": "main-1"}
#: A task from a session whose parent can't be read: by an error result, and by a throw.
UNREAD_TASKS = [{**CHILD_TASK, "session": "error-1"}, {**CHILD_TASK, "session": "throw-1"}]


def run_plugin(tmp_path, cases, *, ping, record=None, timeout=60) -> dict:
    """Place the plugin with its settings file in a folder of its own and run `cases`."""
    plugin_dir = tmp_path / "plugin"
    plugin_dir.mkdir(exist_ok=True)
    target = plugin_dir / opencode_plugin.PLUGIN_FILE
    shutil.copyfile(opencode_plugin.plugin_source(), target)
    if ping is not False:
        opencode_plugin.write_settings(plugin_dir, ping=ping)
    if record is not None:
        seen.write_record(record)
    driver = tmp_path / "driver.mjs"
    driver.write_text(DRIVER)
    cases_path = tmp_path / "cases.json"
    cases_path.write_text(json.dumps(cases))
    done = subprocess.run([NODE, str(driver), str(target), str(cases_path)],
                          capture_output=True, text=True, timeout=timeout,
                          env=dict(os.environ), cwd=tmp_path)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout.strip().splitlines()[-1])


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


def test_its_settings_file_names_the_ping_and_the_record(tmp_path):
    path = opencode_plugin.write_settings(tmp_path, ping=["/env/bin/moxi-turns-ping", "-x"])
    assert path.name == opencode_plugin.SETTINGS_FILE
    assert json.loads(path.read_text()) == {"ping": ["/env/bin/moxi-turns-ping", "-x"],
                                            "guards_seen": str(seen.record_path())}


# -- under node --------------------------------------------------------------------------

@needs_node
def test_it_refuses_what_the_ping_refuses_and_passes_the_rest(turns_env, tmp_path):
    write_config(turns_env, "[guards]\nremoval = true\nno_nested_agents = true\n")
    out = run_plugin(tmp_path, [SHELL_RM, SHELL_LS, CHILD_TASK, MAIN_TASK], ping=REAL_PING)
    assert out["exports"] == ["MoxiTurnsGuards"]
    assert out["answers"] == [removal.HARNESS_REASONS["opencode"]["T"], None,
                              NO_NESTED_AGENTS_DENY, None]


@needs_node
@pytest.mark.parametrize("ping", [
    [sys.executable, "-c", "pass"],                        # exits without an answer
    [sys.executable, "-c", "print('not json')"],           # an answer that doesn't read
    ["/no/such/moxi-turns-ping"],                          # can't start
    False,                                                 # no settings file at all
], ids=["silent", "garbled", "cant-start", "no-settings"])
def test_a_ping_with_no_answer_refuses_only_a_covered_call_by_the_record(
        turns_env, tmp_path, ping):
    out = run_plugin(tmp_path, [SHELL_RM, SHELL_LS, CHILD_TASK, MAIN_TASK], ping=ping)
    # No record: both facts stand on.
    assert out["answers"] == [seen.STAND_IN_REASONS["removal"], None,
                              seen.STAND_IN_REASONS["no_nested_agents"], None]


@needs_node
def test_the_record_decides_which_covered_calls_are_refused(turns_env, tmp_path):
    out = run_plugin(tmp_path, [SHELL_RM, CHILD_TASK], ping=[sys.executable, "-c", "pass"],
                     record={"removal": False, "no_nested_agents": True, "ask_step": False})
    assert out["answers"] == [None, seen.STAND_IN_REASONS["no_nested_agents"]]


@needs_node
def test_a_ping_that_hangs_past_the_wall_refuses_a_covered_call(turns_env, tmp_path):
    # One call: the wall is 10 s. Past it the plugin decides as with no answer, whose
    # pass of an uncovered call the test above holds.
    hang = [sys.executable, "-c", "import time; time.sleep(60)"]
    out = run_plugin(tmp_path, [SHELL_RM], ping=hang, timeout=90)
    assert out["answers"] == [seen.STAND_IN_REASONS["removal"]]


@needs_node
def test_a_session_whose_parent_cant_be_read_counts_as_a_subagents(turns_env, tmp_path):
    write_config(turns_env, "[guards]\nno_nested_agents = true\n")
    out = run_plugin(tmp_path, UNREAD_TASKS, ping=REAL_PING)
    assert out["answers"] == [NO_NESTED_AGENTS_DENY] * 2
    # And by the record, when the ping doesn't answer.
    out = run_plugin(tmp_path, UNREAD_TASKS, ping=[sys.executable, "-c", "pass"])
    assert out["answers"] == [seen.STAND_IN_REASONS["no_nested_agents"]] * 2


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
