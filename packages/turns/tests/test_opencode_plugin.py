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
from moxi_turns import doctor, harness_setup, opencode, opencode_plugin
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
const [plugin, casesPath, shape] = process.argv.slice(2)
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
      if (name === 'execute.before')
        before = (c) => fn({ tool: c.tool, input: c.args, sessionID: c.session, id: 'c-1',
                             codemode: false, agent: 'build', messageID: 'm-1' })
    } },
  }
  await def.setup(ctx)
} else {
  const client = { session: { get: async ({ path: { id } }) => {
    if (id.startsWith('throw-')) throw new Error('no server')
    if (id.startsWith('error-')) return { error: { name: 'NotFoundError' } }
    return { data: id.startsWith('child-') ? { id, parentID: 'main-1' } : { id } }
  } } }
  const hooks = await def.server({ client, directory: process.cwd() })
  const hook = hooks['tool.execute.before']
  before = (c) => hook({ tool: c.tool, sessionID: c.session, callID: 'c-1' }, { args: c.args })
}
const out = { exports: Object.keys(mod), id: def.id, keys: Object.keys(def).sort(), answers: [] }
for (const c of JSON.parse(readFileSync(casesPath, 'utf8'))) {
  try {
    await before(c)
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
#: The two hook shapes the plugin answers: OpenCode 1's and OpenCode 2's.
SHAPES = ["1", "2"]
SHAPE_IDS = ["opencode-1", "opencode-2"]
#: The same calls as OpenCode 2 names them: `shell` and `subagent`.
SHELL2_RM = {**SHELL_RM, "tool": "shell"}
SHELL2_LS = {**SHELL_LS, "tool": "shell"}
CHILD_SUBAGENT = {"tool": "subagent", "session": "child-1",
                  "args": {"agent": "general", "description": "d", "prompt": "p"}}
MAIN_SUBAGENT = {**CHILD_SUBAGENT, "session": "main-1"}


def run_plugin(tmp_path, cases, *, ping, record=None, timeout=60, shape="1") -> dict:
    """Place the plugin with its settings file in a folder of its own and run `cases` through the hook of `shape`."""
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
    done = subprocess.run([NODE, str(driver), str(target), str(cases_path), shape],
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
                          f'target={target} cause="Cause([Fail({reason})])"\n')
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
        "ping": opencode_plugin.ping_argv(), "guards_seen": str(seen.record_path())}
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
                          text=True, timeout=90, env=env, cwd=cwd,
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
        who, tmp_path):
    if (real_major() or 0) >= 2:
        pytest.skip("OpenCode 2's debug config names no plugin_origins, and turns' host "
                    "starts OpenCode 1 only; the real run below covers OpenCode 2")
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


def test_the_row_fails_on_a_loadable_plugin_other_than_this_turns_ships(
        some_opencode, opencode_cli):
    opencode_plugin.place()
    with open(plugins_dir() / opencode_plugin.PLUGIN_FILE, "a") as fh:
        fh.write("// edited\n")
    row = opencode_plugin.row()
    assert row.state == "fail" and "differs" in row.detail
    assert "identity is not confirmed" in row.detail
    assert row.fix == "moxi install turns"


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
    assert row.fix == "moxi install turns"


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
    assert row.fix == "moxi install turns"


def test_the_row_fails_when_any_plugin_setup_throws(
        some_opencode, opencode_cli, monkeypatch):
    opencode_plugin.place()
    (plugins_dir() / opencode_plugin.PLUGIN_FILE).write_text(
        'export default { id: "different.guard", '
        'setup() { throw new Error("wrong-id-failed-test") } }\n')
    opencode_cli["outcome"] = "wrong-id-throws"
    monkeypatch.setattr(shutil, "which", lambda name, path=None: None)
    row = opencode_plugin.row()
    assert row.state == "fail" and "can't be loaded" in row.detail
    assert "wrong-id-failed-test" in row.detail and "unguarded" in row.detail
    assert row.fix == "moxi install turns"


def test_the_row_fails_when_opencodes_dry_run_ends_abnormally(
        some_opencode, opencode_cli, monkeypatch):
    opencode_plugin.place()
    opencode_cli["outcome"] = "transport"
    monkeypatch.setattr(shutil, "which", lambda name, path=None: None)
    row = opencode_plugin.row()
    assert row.state == "fail" and "can't be loaded" in row.detail
    assert "Transport: ECONNRESET" in row.detail and "unguarded" in row.detail
    assert row.fix == "moxi install turns"


def test_the_row_fails_on_a_transport_error_with_exit_zero(
        some_opencode, opencode_cli, monkeypatch):
    opencode_plugin.place()
    opencode_cli["outcome"] = "transport-zero"
    monkeypatch.setattr(shutil, "which", lambda name, path=None: None)
    row = opencode_plugin.row()
    assert row.state == "fail" and "Transport: ECONNRESET" in row.detail
    assert row.fix == "moxi install turns"


def test_the_row_requires_the_loaded_path_to_match_exactly(
        some_opencode, opencode_cli, monkeypatch):
    opencode_plugin.place()
    opencode_cli["outcome"] = "prefix"
    monkeypatch.setattr(shutil, "which", lambda name, path=None: None)
    row = opencode_plugin.row()
    assert row.state == "fail" and "did not report this plugin loading" in row.detail
    assert row.fix == "moxi install turns"


def test_the_row_does_not_promote_a_loading_line_without_opencodes_end(
        some_opencode, opencode_cli, monkeypatch):
    opencode_plugin.place()
    opencode_cli["outcome"] = "early"
    monkeypatch.setattr(shutil, "which", lambda name, path=None: None)
    row = opencode_plugin.row()
    assert row.state == "fail" and "shutdown report" in row.detail
    assert row.fix == "moxi install turns"


@needs_node
def test_the_row_only_warns_when_opencode_cant_be_asked_and_node_confirms_the_shape(
        some_opencode, opencode_cli):
    opencode_plugin.place()
    opencode_cli["outcome"] = "unavailable"
    row = opencode_plugin.row()
    assert row.state == "warn" and "unconfirmed" in row.detail
    assert "moxi.turns.guards" in row.detail and "active" in row.detail
    assert row.fix == "moxi install turns"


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
    assert row.fix == "moxi install turns"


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


def test_the_row_fails_when_neither_opencode_nor_node_can_confirm_the_plugin(
        some_opencode, opencode_cli, monkeypatch):
    opencode_plugin.place()
    opencode_cli["outcome"] = "unavailable"
    monkeypatch.setattr(shutil, "which", lambda name, path=None: None)
    row = opencode_plugin.row()
    assert row.state == "fail" and "can't be confirmed loadable" in row.detail
    assert "dry run couldn't run" in row.detail and "node is not installed" in row.detail
    assert row.fix == "moxi install turns"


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
