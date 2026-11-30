"""turns' OpenCode plugin file, run under node against a fake OpenCode client: it refuses
what the guards-only ping refuses, falls back to the record when the ping doesn't answer,
and its copies of the guards' cover rules and reasons equal the Python ones.

And where turns places it: setup puts it and its settings file in the user's OpenCode
plugin folder and removal takes them out; a session typed by hand and one under turns'
host each load it from there, by OpenCode's loading rule under node and, where an
OpenCode program is on this machine, by that OpenCode's own resolved config; and the
doctor names a plugin that is missing."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys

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

#: A fake OpenCode: a client whose `session.get` names a parent for a `child-` session,
#: returns an error result for an `error-` one and throws for a `throw-` one, and the
#: plugin's hook run on each case, each answer `null` (ran) or the thrown reason.
DRIVER = r"""
import { readFileSync } from 'node:fs'
import { pathToFileURL } from 'node:url'
const [plugin, casesPath, mode] = process.argv.slice(2)
const mod = await import(pathToFileURL(plugin).href)
const client = { session: { get: async ({ path: { id } }) => {
  if (id.startsWith('throw-')) throw new Error('no server')
  if (id.startsWith('error-')) return { error: { name: 'NotFoundError' } }
  return { data: id.startsWith('child-') ? { id, parentID: 'main-1' } : { id } }
} } }
const hooks = await mod.MoxiTurnsGuards({ client, directory: process.cwd() })
const out = { exports: Object.keys(mod), answers: [] }
async function runCase(c) {
  try {
    await hooks['tool.execute.before']({ tool: c.tool, sessionID: c.session,
                                         callID: c.call ?? 'c-1' },
                                       { args: c.args })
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


def run_plugin(tmp_path, cases, *, ping, record=None, hook_results=None, settings=None,
               constants=None, mode=None, timeout=60) -> dict:
    """Place the plugin with its settings file in a folder of its own and run `cases`."""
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
    argv = [NODE, str(driver), str(target), str(cases_path)]
    if mode is not None:
        argv.append(mode)
    done = subprocess.run(argv,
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
def test_it_refuses_what_the_ping_refuses_and_passes_the_rest(turns_env, tmp_path):
    write_config(turns_env, "[guards]\nremoval = true\nno_nested_agents = true\n")
    out = run_plugin(tmp_path, [SHELL_RM, SHELL_LS, CHILD_TASK, MAIN_TASK], ping=REAL_PING)
    assert out["exports"] == ["MoxiTurnsGuards"]
    assert out["answers"] == [removal.HARNESS_REASONS["opencode"]["T"], None,
                              NO_NESTED_AGENTS_DENY, None]


@needs_node
def test_each_kind_of_refusal_is_recorded_before_it_is_thrown(turns_env, tmp_path):
    ping_reason = "refused by the ping µ"
    ping = [sys.executable, "-c",
            f"import json; print(json.dumps({{'deny': {ping_reason!r}}}))"]
    first = {**SHELL_LS, "call": "ping-call"}
    out = run_plugin(tmp_path, [first], ping=ping)
    assert out["answers"] == [ping_reason]

    second = {**CHILD_TASK, "call": "record-call"}
    out = run_plugin(tmp_path, [second], ping=[sys.executable, "-c", "pass"])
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
    assert all(isinstance(record["at"], float) for record in records)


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
def test_the_stamped_sweep_removes_the_least_recently_written_sessions(turns_env,
                                                                        tmp_path):
    results_dir = hookresults.harness_dir("opencode")
    results_dir.mkdir(parents=True)
    paths = [results_dir / name for name in
             ("old.jsonl.1", "old.jsonl", "middle.jsonl", "new.jsonl")]
    for number, path in enumerate(paths):
        path.write_bytes(b"x" * 70)
        os.utime(path, (100 + number, 100 + number))
    settings = {"guards_seen": str(seen.record_path()), "hook_results": str(results_dir)}
    run_plugin(tmp_path, [], ping=False, settings=settings,
               constants={"HARNESS_MAX_BYTES": "160"}, mode="wait-sweep")
    assert not paths[0].exists() and not paths[1].exists()
    assert paths[2].exists() and paths[3].exists()
    stamp = results_dir / hookresults.SWEEP_FILE
    assert stamp.is_file()

    later = results_dir / "later.jsonl"
    later.write_bytes(b"x" * 70)
    os.utime(later, (50, 50))
    run_plugin(tmp_path, [], ping=False, settings=settings,
               constants={"HARNESS_MAX_BYTES": "160"}, mode="wait-sweep")
    assert later.exists(), "the fresh stamp should hold the second sweep"


@needs_node
def test_settings_from_before_hook_results_write_nothing(turns_env, tmp_path):
    old_settings = {"ping": [sys.executable, "-c", "pass"],
                    "guards_seen": str(seen.record_path())}
    out = run_plugin(tmp_path, [SHELL_RM], ping=False, settings=old_settings)
    assert out["answers"] == [seen.STAND_IN_REASONS["removal"]]
    assert not hookresults.harness_dir("opencode").exists()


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


# -- where turns places it ----------------------------------------------------------------

REAL_OPENCODE = shutil.which("opencode")
needs_opencode = pytest.mark.skipif(REAL_OPENCODE is None, reason="no OpenCode on PATH")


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
        "ping": opencode_plugin.ping_argv(),
        "guards_seen": str(seen.record_path()),
        "hook_results": str(hookresults.harness_dir("opencode")),
    }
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

#: OpenCode's loading rule, under node: every `*.js`/`*.ts` at the top level of
#: `{plugin,plugins}` in the global config folder (`XDG_CONFIG_HOME`, else `.config` in
#: the home folder), with the plugins `OPENCODE_CONFIG_CONTENT` names, deduped by file URL;
#: none under `OPENCODE_PURE`. Each export is called and its `tool.execute.before` run on
#: each case, as in `DRIVER`.
LOADER = r"""
import { existsSync, readdirSync, readFileSync } from 'node:fs'
import { homedir } from 'node:os'
import { join } from 'node:path'
import { pathToFileURL } from 'node:url'
const [casesPath] = process.argv.slice(2)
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
for (const url of [...new Set(urls)]) {
  const mod = await import(url)
  for (const fn of Object.values(mod)) {
    const hooks = await fn({ client, directory: process.cwd() })
    if (hooks['tool.execute.before']) befores.push(hooks['tool.execute.before'])
  }
}
const out = { loaded: [...new Set(urls)], answers: [] }
for (const c of JSON.parse(readFileSync(casesPath, 'utf8'))) {
  try {
    for (const before of befores)
      await before({ tool: c.tool, sessionID: c.session, callID: 'c-1' }, { args: c.args })
    out.answers.push(null)
  } catch (e) {
    out.answers.push(String(e.message))
  }
}
console.log(JSON.stringify(out))
"""


def run_opencode_like(tmp_path, env, cases) -> dict:
    driver = tmp_path / "loader.mjs"
    driver.write_text(LOADER)
    cases_path = tmp_path / "cases.json"
    cases_path.write_text(json.dumps(cases))
    done = subprocess.run([NODE, str(driver), str(cases_path)], capture_output=True,
                          text=True, timeout=60, env=env, cwd=tmp_path)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout.strip().splitlines()[-1])


def hosted_env(tmp_path) -> dict:
    """The environment turns' OpenCode host gives the `opencode serve` it starts."""
    return opencode.OpenCodeHarness(tmp_path, options={"model": "x/y"}).server_env()


@needs_node
@pytest.mark.parametrize("who", ["by hand", "hosted"])
def test_a_session_typed_by_hand_and_a_hosted_one_each_refuse_a_covered_call(
        who, turns_env, tmp_path, some_opencode, capsys):
    write_config(turns_env, "[guards]\nremoval = true\n")
    assert harness_setup.setup() == 0, capsys.readouterr()
    env = dict(os.environ) if who == "by hand" else hosted_env(tmp_path)
    out = run_opencode_like(tmp_path, env, [SHELL_RM, SHELL_LS])
    # Loaded once, from the user's plugin folder: the host doesn't name it again.
    assert out["loaded"] == [(plugins_dir() / opencode_plugin.PLUGIN_FILE).as_uri()]
    assert out["answers"] == [removal.HARNESS_REASONS["opencode"]["T"], None]


@needs_node
def test_after_removal_no_session_loads_it(turns_env, tmp_path, some_opencode, capsys):
    write_config(turns_env, "[guards]\nremoval = true\n")
    assert harness_setup.setup() == 0
    assert harness_setup.teardown() == 0, capsys.readouterr()
    out = run_opencode_like(tmp_path, dict(os.environ), [SHELL_RM])
    assert out == {"loaded": [], "answers": [None]}


def resolved_plugins(env, cwd) -> list[dict]:
    """The plugins a real OpenCode resolves for `env`, from `opencode debug config`."""
    done = subprocess.run([REAL_OPENCODE, "debug", "config"], capture_output=True,
                          text=True, timeout=90, env=env, cwd=cwd,
                          stdin=subprocess.DEVNULL)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout).get("plugin_origins") or []


@needs_opencode
@pytest.mark.parametrize("who", ["by hand", "hosted"])
def test_opencode_itself_loads_the_placed_plugin_once_and_not_its_settings(
        who, tmp_path):
    opencode_plugin.place(ping=["/opt/moxi/bin/moxi-turns-ping"])
    work = tmp_path / "work"
    work.mkdir()
    env = dict(os.environ) if who == "by hand" else hosted_env(work)
    plugin_url = (plugins_dir() / opencode_plugin.PLUGIN_FILE).as_uri()
    origins = resolved_plugins(env, work)
    assert [o["spec"] for o in origins] == [plugin_url]
    assert origins[0]["scope"] == "global"
    opencode_plugin.remove()
    assert resolved_plugins(env, work) == []


# -- the doctor ----------------------------------------------------------------------------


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
    assert row.fix == "moxi install turns"


def test_the_row_passes_once_placed_and_is_among_opencodes_rows(some_opencode):
    opencode_plugin.place()
    row = opencode_plugin.row()
    assert row.state == "ok", row.detail
    assert [r.name for r in opencode.rows()] == ["OpenCode binary (experimental host)",
                                                 "OpenCode plugin"]


@pytest.mark.parametrize("settings", [None, "not json", {"ping": []},
                                      {"ping": ["/no/such/moxi-turns-ping"]}],
                         ids=["none", "garbled", "no ping", "ping gone"])
def test_the_row_fails_when_the_plugin_cant_start_its_ping(settings, some_opencode):
    opencode_plugin.place()
    path = plugins_dir() / opencode_plugin.SETTINGS_FILE
    if settings is None:
        path.unlink()
    else:
        path.write_text(settings if isinstance(settings, str) else json.dumps(settings))
    row = opencode_plugin.row()
    assert row.state == "fail" and "by the record alone" in row.detail


def test_the_row_warns_on_a_plugin_other_than_this_turns_ships(some_opencode):
    opencode_plugin.place()
    with open(plugins_dir() / opencode_plugin.PLUGIN_FILE, "a") as fh:
        fh.write("// edited\n")
    row = opencode_plugin.row()
    assert row.state == "warn" and "differs" in row.detail


def test_a_guard_on_runs_in_the_plugin_once_it_is_placed(turns_env, some_opencode):
    write_config(turns_env, "[guards]\nremoval = true\n")

    def rows():
        return {r.name: r for r in doctor.check()}

    before = rows()
    assert "plugin isn't in place for opencode" in before["guard turns.removal: opencode"].detail
    opencode_plugin.place()
    after = rows()
    assert "guard turns.removal: opencode" not in after
    assert "opencode in the plugin" in after["guards"].detail
