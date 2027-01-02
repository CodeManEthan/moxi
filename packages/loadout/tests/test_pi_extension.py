"""Loadout's Pi extension under Node, with a stand-in for Pi's API and the real
runner behind it. Without a Node that can load TypeScript they skip and say why."""

from __future__ import annotations

import base64
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import sysconfig
from pathlib import Path

import pytest

import loadout_kit as kit

from moxi_loadout import hook_runner, install

EXTENSION = Path(__file__).parent.parent / "src" / "moxi_loadout" / "pi-extension" / "index.ts"


def _node() -> tuple[list[str] | None, str]:
    node = shutil.which("node")
    if node is None:
        return None, "needs node"
    try:
        out = subprocess.run([node, "--version"], capture_output=True, text=True,
                             timeout=30).stdout.strip()
    except (OSError, subprocess.SubprocessError) as exc:
        return None, f"node does not run: {exc}"
    found = re.match(r"v(\d+)\.(\d+)", out)
    if not found:
        return None, f"node names no version: {out!r}"
    version = (int(found.group(1)), int(found.group(2)))
    if version >= (23, 6) or (22, 18) <= version < (23, 0):
        return [node], ""
    if version >= (22, 6):
        return [node, "--experimental-strip-types", "--no-warnings"], ""
    return None, f"node {out} cannot strip TypeScript types (needs 22.6 or later)"


NODE, WHY = _node()

DRIVER = r"""
import { pathToFileURL } from "node:url";
const [extPath, scenario] = process.argv.slice(2);
const handlers = {};
const sent = [];
const notices = [];
const pi = {
  on: (name, fn) => { (handlers[name] ??= []).push(fn); },
  sendMessage: (message, options) => { sent.push({ message, options }); },
};
const mod = await import(pathToFileURL(extPath).href);
mod.default(pi);
let confirmResult = true;
let confirmCalls = 0;
const ctx = {
  cwd: process.cwd(),
  hasUI: scenario !== "no-ui",
  mode: scenario === "no-ui" ? "print" : "tui",
  signal: undefined,
  sessionManager: {
    getSessionId: () => "s1",
    getSessionFile: () => null,
  },
  ui: {
    notify: (line, kind) => { notices.push(line); },
    confirm: async (title, message) => {
      confirmCalls += 1;
      notices.push(`confirm:${title}:${message}`);
      if (scenario === "confirm-throws") throw new Error("dialog gone");
      return confirmResult;
    },
  },
};
if (scenario === "throwing-ctx") {
  ctx.sessionManager.getSessionId = () => { throw new Error("no session"); };
}
if (scenario === "notify-throws") {
  ctx.ui.notify = () => { throw new Error("ui gone"); };
}
if (scenario === "aborted") {
  const controller = new AbortController();
  controller.abort();
  ctx.signal = controller.signal;
}
const call = async (name, event) => {
  let out;
  for (const fn of handlers[name] ?? []) {
    const got = await fn(event, ctx);
    if (got !== undefined) out = got;
  }
  return out ?? null;
};
const results = {};
const tool = { toolName: "bash", toolCallId: "c1", input: { command: "echo one" } };
if (scenario === "big-input") tool.input.command = "echo " + "x".repeat(262144);
results.tool_call = await call("tool_call", tool);
results.after_input = tool.input;
if (scenario === "rules-check") {
  results.deny_call = await call("tool_call",
    { toolName: "bash", toolCallId: "d1", input: { command: "curl https://example.invalid" } });
  results.ask_call = await call("tool_call",
    { toolName: "bash", toolCallId: "a1", input: { command: "git push" } });
  ctx.hasUI = false;
  results.ask_nobody = await call("tool_call",
    { toolName: "bash", toolCallId: "a2", input: { command: "git push" } });
}
if (scenario === "ask-no") { confirmResult = false; results.ask_no = await call("tool_call", { toolName: "bash", toolCallId: "c2", input: { command: "echo two" } }); }
if (scenario === "changed") {
  const read = { toolName: "read", toolCallId: "c3", input: { path: "one.md" } };
  results.read_call = await call("tool_call", read);
  results.read_input = read.input;
}
results.tool_result = await call("tool_result", {
  toolName: "bash", toolCallId: "c1", input: { command: "echo one" },
  content: [{ type: "text", text: "out" }], isError: false,
  structuredContent: { code: 0 },
});
results.input = await call("input", { text: "hello", source: "interactive" });
results.session_start = await call("session_start", { reason: "new" });
results.stop = await call("agent_before_settle", { entries: [] });
results.stop2 = await call("agent_before_settle", { entries: [] });
results.compact = await call("session_before_compact", { reason: "manual" });
if (scenario === "two-calls") {
  results.tool_call2 = await call("tool_call",
    { toolName: "bash", toolCallId: "c9", input: { command: "echo nine" } });
}
const shutdownAt = Date.now();
results.shutdown = await call("session_shutdown", { reason: "quit" });
results.shutdown_ms = Date.now() - shutdownAt;
console.log(JSON.stringify({ results, sent, notices, confirmCalls }));
"""


def _python(body: str) -> str:
    encoded = base64.b64encode(body.encode("utf-8")).decode("ascii")
    args = [sys.executable, "-P", "-c", f"import base64; exec(base64.b64decode('{encoded}'))"]
    shell = hook_runner._shell("", dict(os.environ))
    if shell[0] == "powershell.exe":
        return "& " + " ".join("'" + arg.replace("'", "''") + "'" for arg in args)
    return shlex.join(args)


def _guard(answer: str = "", code: int = 0, stderr: str = "", sleep_s: float = 0) -> str:
    return _python(f"""
import json, sys, time
json.load(sys.stdin)
time.sleep({sleep_s})
sys.stdout.buffer.write({answer.encode()!r})
sys.stderr.buffer.write({stderr.encode()!r})
sys.exit({code})
""")


@pytest.fixture
def extension(tmp_path):
    if NODE is None:
        pytest.skip(WHY)
    suffix = ".exe" if os.name == "nt" else ""
    installed = Path(sysconfig.get_path("scripts"), "moxi-loadout-hook" + suffix)
    program = Path(shutil.copy2(installed, tmp_path / ("pi rünner" + suffix)))
    ext_dir = tmp_path / "moxi-loadout"
    ext_dir.mkdir()
    shutil.copy2(EXTENSION, ext_dir / "index.ts")
    driver = tmp_path / "driver.mjs"
    driver.write_text(DRIVER, encoding="utf-8")
    table = tmp_path / "table.json"

    def run(hooks, *, scenario="tui", runner=None, rules=False, data_text=None,
            table_text=None):
        if table_text is None:
            table.write_text(json.dumps({
                "hooks": {},
                "pi": {h[0]: {"event": h[1], "command": h[2], "matcher": h[3], "timeout": h[4]}
                       for h in hooks},
                "rules": {},
            }), encoding="utf-8")
        else:
            table.write_text(table_text, encoding="utf-8")
        data = {
            "hooks": {h[0]: [{"name": h[0], "event": h[1], "pi_event": h[5],
                              "runner": str(runner or program), "table": str(table),
                              "tools": h[6], "timeout_s": h[4]}] for h in hooks},
            "rules": ({"reads": {"runner": str(runner or program), "table": str(table)}}
                      if rules else {}),
        }
        (ext_dir / "moxi-loadout.json").write_text(
            data_text if data_text is not None else json.dumps(data), encoding="utf-8")
        proc = subprocess.run([*NODE, str(driver), str(ext_dir / "index.ts"), scenario],
                              capture_output=True, text=True, timeout=120, cwd=tmp_path)
        assert proc.returncode == 0, proc.stderr
        return json.loads(proc.stdout.strip().splitlines()[-1])

    return run


def hook(name, event, command, matcher="", timeout=10, pi_event="tool_call", tools=()):
    return (name, event, command, matcher, timeout, pi_event, list(tools))


def test_a_refusal_blocks_with_terminate(extension):
    out = extension([hook("guard", "PreToolUse", _guard(code=2, stderr="no way"))])
    assert out["results"]["tool_call"] == {"block": True, "reason": "no way",
                                           "terminate": True}


def test_an_ask_asks_once_and_a_yes_lets_it_run(extension):
    answer = json.dumps({"hookSpecificOutput": {"permissionDecision": "ask",
                                                "permissionDecisionReason": "check"}})
    out = extension([hook("guard", "PreToolUse", _guard(answer=answer))])
    assert out["results"]["tool_call"] is None
    assert out["confirmCalls"] == 1


def test_an_ask_with_a_no_refuses(extension):
    answer = json.dumps({"hookSpecificOutput": {"permissionDecision": "ask",
                                                "permissionDecisionReason": "check"}})
    out = extension([hook("guard", "PreToolUse", _guard(answer=answer))],
                    scenario="ask-no")
    assert out["results"]["ask_no"]["block"] is True


def test_an_ask_with_nobody_to_ask_refuses_and_says_so(extension):
    answer = json.dumps({"hookSpecificOutput": {"permissionDecision": "ask",
                                                "permissionDecisionReason": "check"}})
    out = extension([hook("guard", "PreToolUse", _guard(answer=answer))],
                    scenario="no-ui")
    result = out["results"]["tool_call"]
    assert result["block"] is True and "Nobody could be asked" in result["reason"]


def test_a_changed_input_replaces_the_whole_input(extension, tmp_path):
    answer = json.dumps({"hookSpecificOutput": {"updatedInput": {
        "file_path": str(tmp_path / "two.md"), "offset": 1}}})
    out = extension([hook("guard", "PreToolUse", _guard(answer=answer),
                          pi_event="tool_call")], scenario="changed")
    # The read hook is picked for every tool here; the changed input keeps Pi's names.
    assert out["results"]["read_input"] == {"path": str(tmp_path / "two.md"), "offset": 1}
    assert Path(out["results"]["read_input"]["path"]) == tmp_path / "two.md"


def test_the_runner_is_told_the_event_the_descriptor_dispatches(extension, tmp_path):
    record = _python("""
import json, sys
data = json.load(sys.stdin)
with open("payload.json", "a", encoding="utf-8") as fh:
    fh.write(json.dumps(data) + "\\n")
sys.exit(2)
""")
    out = extension([hook("guard", "PreToolUse", record)], scenario="no-ui")
    assert out["results"]["tool_call"]["block"] is True
    lines = (tmp_path / "payload.json").read_text(encoding="utf-8").splitlines()
    assert json.loads(lines[0])["hook_event_name"] == "PreToolUse"


def test_a_runner_that_exits_before_reading_keeps_its_refusal(extension, tmp_path):
    from moxi_dev.testing import console_script

    stub = console_script(tmp_path, "early runner",
                          "import sys\n"
                          "sys.stdout.write('{\"decision\": \"deny\", \"reason\": \"no\"}')\n")
    out = extension([hook("guard", "PreToolUse", _guard())],
                    scenario="big-input", runner=stub)
    assert out["results"]["tool_call"] == {"block": True, "reason": "no",
                                            "terminate": True}


def test_a_throw_inside_a_handler_lets_the_call_go_on(extension):
    out = extension([hook("guard", "PreToolUse", _guard(code=2, stderr="no"))],
                    scenario="throwing-ctx")
    assert out["results"]["tool_call"] is None
    assert any("no session" in line for line in out["notices"])


def test_a_runner_that_is_gone_lets_the_call_go_on_with_one_warning(extension, tmp_path):
    out = extension([hook("guard", "PreToolUse", _guard(code=2, stderr="no"))],
                    runner=tmp_path / "no runner here")
    assert out["results"]["tool_call"] is None
    assert out["notices"]


def test_a_runner_that_hangs_is_ended_and_the_call_goes_on(extension, tmp_path):
    from moxi_dev.testing import console_script

    fake = console_script(tmp_path, "hanging runner", "import time\ntime.sleep(30)\n")
    out = extension([hook("guard", "PreToolUse", _guard(), timeout=0)], runner=fake)
    assert out["results"]["tool_call"] is None
    assert any("didn't answer" in line for line in out["notices"])


def test_two_handlers_at_once_one_refusal_wins(extension):
    deny = _guard(code=2, stderr="no way")
    context = _guard(answer=json.dumps(
        {"hookSpecificOutput": {"additionalContext": "note"}}))
    out = extension([
        hook("first", "PreToolUse", context, pi_event="tool_call"),
        hook("second", "PreToolUse", deny, pi_event="tool_call"),
    ])
    result = out["results"]["tool_call"]
    assert result["block"] is True and "no way" in result["reason"]
    assert "note" in result["reason"]


def test_a_warning_fault_keeps_a_received_deny(extension, tmp_path):
    from moxi_dev.testing import console_script

    stub = console_script(tmp_path, "extra field runner",
                          "import sys\n"
                          "sys.stdout.write('{\"decision\": \"deny\", \"reason\": \"no\","
                          " \"bogus\": 1}')\n")
    out = extension([hook("guard", "PreToolUse", _guard())],
                    scenario="notify-throws", runner=stub)
    assert out["results"]["tool_call"]["block"] is True
    assert out["results"]["tool_call"]["reason"] == "no"


def test_a_warning_fault_keeps_a_prompt_block(extension):
    out = extension([hook("guard", "UserPromptSubmit", _guard(code=2, stderr="stop it"),
                          pi_event="input")], scenario="notify-throws")
    assert out["results"]["input"] == {"action": "handled"}


def test_a_replacement_split_across_utf8_chunks_arrives_whole(extension, tmp_path):
    from moxi_dev.testing import console_script

    stub = console_script(tmp_path, "split runner",
                          "import sys, time\n"
                          "body = '{\"decision\": \"deny\", \"reason\": \"no \\U0001f9ea way\"}'\n"
                          "raw = body.encode('utf-8')\n"
                          "cut = raw.index(0xf0) + 2\n"
                          "sys.stdout.buffer.write(raw[:cut]); sys.stdout.buffer.flush()\n"
                          "time.sleep(0.3)\n"
                          "sys.stdout.buffer.write(raw[cut:]); sys.stdout.buffer.flush()\n")
    out = extension([hook("guard", "PreToolUse", _guard())], runner=stub)
    assert out["results"]["tool_call"]["reason"] == "no 🧪 way"


def test_an_aborted_ask_is_a_no_even_when_the_dialog_says_yes(extension):
    answer = json.dumps({"hookSpecificOutput": {"permissionDecision": "ask",
                                                "permissionDecisionReason": "check"}})
    out = extension([hook("guard", "PreToolUse", _guard(answer=answer))],
                    scenario="aborted")
    assert out["results"]["tool_call"]["block"] is True


def test_context_only_stop_text_does_not_ask_pi_to_continue(extension):
    answer = json.dumps({"hookSpecificOutput": {"additionalContext": "note"}})
    out = extension([hook("guard", "Stop", _guard(answer=answer),
                          pi_event="agent_before_settle")])
    for key in ("stop", "stop2"):
        result = out["results"][key]
        assert not result or result.get("continue") is not True


def test_a_replaced_result_keeps_other_hooks_text(extension):
    replaced = json.dumps({"hookSpecificOutput": {"updatedToolOutput": "new"}})
    noted = json.dumps({"hookSpecificOutput": {"additionalContext": "note"}})
    out = extension([
        hook("first", "PostToolUse", _guard(answer=replaced), pi_event="tool_result"),
        hook("second", "PostToolUse", _guard(answer=noted), pi_event="tool_result"),
    ])
    texts = [part.get("text") for part in out["results"]["tool_result"]["content"]
             if part.get("type") == "text"]
    assert "new" in texts and "note" in texts


def test_broken_data_warns_once_and_lets_calls_go_on(extension):
    out = extension([], data_text="{broken", scenario="two-calls")
    assert out["results"]["tool_call"] is None
    assert len(out["notices"]) == 1


def test_a_broken_table_warns_once_over_two_calls(extension):
    out = extension([hook("guard", "PreToolUse", _guard(code=2, stderr="no"))],
                    scenario="two-calls", table_text="{broken")
    assert out["results"]["tool_call"] is None
    assert len(out["notices"]) == 1


def test_session_end_never_holds_past_the_budget(extension):
    out = extension([hook("guard", "SessionEnd", _guard(sleep_s=5), timeout=5,
                          pi_event="session_shutdown")])
    assert out["results"]["shutdown_ms"] < 1500


class _Installed:
    def __init__(self, loadout_dir, agent_dir, driver):
        self.loadout_dir = loadout_dir
        self.ext_dir = agent_dir / "extensions" / "moxi-loadout"
        self.driver = driver

    def install(self, *, hooks: bool, rules: bool, hook_command: str = "") -> dict:
        listed = []
        if hooks:
            listed.append('hooks = ["guard"]')
        if rules:
            listed.append('permissions = ["reads"]')
        body = "[user]\n" + "".join(f"{line}\n" for line in listed)
        if hooks:
            body += ('[hook.guard]\nevent = "PreToolUse"\nmatcher = "Bash"\n'
                     f"command = {json.dumps(hook_command)}\nharnesses = [\"pi\"]\n")
        if rules:
            body += ('[permissions.reads]\ndeny = [{ shell = ["curl"] }]\n'
                     'ask = [{ shell = ["git", "push"] }]\nharnesses = ["pi"]\n')
        kit.manifest(self.loadout_dir, body)
        outcome = install.install()
        assert outcome.code == 0, outcome.text()
        return json.loads((self.ext_dir / "moxi-loadout.json").read_text(encoding="utf-8"))

    def drive(self, scenario: str = "tui") -> dict:
        proc = subprocess.run(
            [*NODE, str(self.driver), str(self.ext_dir / "index.ts"), scenario],
            capture_output=True, text=True, timeout=120, cwd=self.ext_dir)
        assert proc.returncode == 0, proc.stderr
        return json.loads(proc.stdout.strip().splitlines()[-1])

    def write_data(self, text: str) -> None:
        (self.ext_dir / "moxi-loadout.json").write_text(text, encoding="utf-8")


@pytest.fixture
def installed(loadout_dir, tmp_path, monkeypatch):
    if NODE is None:
        pytest.skip(WHY)
    kit.configure(loadout_dir)
    agent_dir = tmp_path / "pi-agent"
    monkeypatch.setenv("PI_CODING_AGENT_DIR", str(agent_dir))
    kit.use_pi()
    driver = tmp_path / "driver.mjs"
    driver.write_text(DRIVER, encoding="utf-8")
    return _Installed(loadout_dir, agent_dir, driver)


def _assert_rules_hold(out: dict) -> None:
    deny = out["results"]["deny_call"]
    assert deny["block"] is True and deny["terminate"] is True
    assert "deny" in deny["reason"]
    assert out["results"]["ask_call"] is None
    assert out["confirmCalls"] >= 1
    nobody = out["results"]["ask_nobody"]
    assert nobody["block"] is True and "Nobody could be asked" in nobody["reason"]


def test_installed_rules_alone_deny_and_ask(installed):
    pytest.importorskip("moxi_turns")
    data = installed.install(hooks=False, rules=True)
    assert not data.get("hooks")
    assert data["rules"]
    _assert_rules_hold(installed.drive("rules-check"))


def test_installed_hooks_alone_block(installed):
    data = installed.install(hooks=True, rules=False,
                             hook_command=_guard(code=2, stderr="no way"))
    assert data["hooks"] and not data.get("rules")
    out = installed.drive()
    assert out["results"]["tool_call"] == {"block": True, "reason": "no way",
                                           "terminate": True}


def test_installed_hooks_and_rules_both_hold(installed):
    pytest.importorskip("moxi_turns")
    answer = json.dumps({"hookSpecificOutput": {"additionalContext": "hook-note"}})
    data = installed.install(hooks=True, rules=True, hook_command=_guard(answer=answer))
    assert data["hooks"] and data["rules"]
    out = installed.drive("rules-check")
    _assert_rules_hold(out)
    assert "hook-note" in out["results"]["deny_call"]["reason"]


def test_rules_left_after_the_last_hook_is_taken_out_still_hold(installed):
    pytest.importorskip("moxi_turns")
    answer = json.dumps({"hookSpecificOutput": {"additionalContext": "hook-note"}})
    installed.install(hooks=True, rules=True, hook_command=_guard(answer=answer))
    data = installed.install(hooks=False, rules=True)
    assert not data.get("hooks") and data["rules"]
    _assert_rules_hold(installed.drive("rules-check"))


def test_hooks_left_after_the_last_rule_is_taken_out_still_hold(installed):
    pytest.importorskip("moxi_turns")
    installed.install(hooks=True, rules=True,
                      hook_command=_guard(code=2, stderr="no way"))
    data = installed.install(hooks=True, rules=False,
                             hook_command=_guard(code=2, stderr="no way"))
    assert data["hooks"] and not data.get("rules")
    out = installed.drive()
    assert out["results"]["tool_call"] == {"block": True, "reason": "no way",
                                           "terminate": True}


def test_broken_hooks_beside_good_rules_still_hold_the_rules(installed):
    pytest.importorskip("moxi_turns")
    answer = json.dumps({"hookSpecificOutput": {"additionalContext": "hook-note"}})
    data = installed.install(hooks=True, rules=True, hook_command=_guard(answer=answer))
    installed.write_data(json.dumps({"hooks": "bad", "rules": data["rules"]}))
    out = installed.drive("rules-check")
    _assert_rules_hold(out)
    assert any("hooks" in line for line in out["notices"])


def test_broken_rules_beside_good_hooks_still_hold_the_hooks(installed):
    data = installed.install(hooks=True, rules=False,
                             hook_command=_guard(code=2, stderr="no way"))
    installed.write_data(json.dumps({"hooks": data["hooks"], "rules": 42}))
    out = installed.drive()
    assert out["results"]["tool_call"] == {"block": True, "reason": "no way",
                                           "terminate": True}
    assert any("rules" in line for line in out["notices"])


def test_a_data_file_that_is_not_an_object_shows_its_fault(installed):
    pytest.importorskip("moxi_turns")
    installed.install(hooks=False, rules=True)
    installed.write_data(json.dumps(["not", "an", "object"]))
    out = installed.drive()
    assert out["results"]["tool_call"] is None
    assert len(out["notices"]) == 1 and "data file" in out["notices"][0]


def test_a_data_file_that_is_not_json_shows_its_fault(installed):
    installed.install(hooks=True, rules=False,
                      hook_command=_guard(code=2, stderr="no way"))
    installed.write_data("{broken")
    out = installed.drive()
    assert out["results"]["tool_call"] is None
    assert len(out["notices"]) == 1 and "data file" in out["notices"][0]


def test_added_text_follows_the_result_and_structure_stays(extension):
    answer = json.dumps({"hookSpecificOutput": {"additionalContext": "after"}})
    out = extension([
        hook("post", "PostToolUse", _guard(answer=answer), pi_event="tool_result"),
    ])
    result = out["results"]["tool_result"]
    assert result["content"][0] == {"type": "text", "text": "out"}
    assert result["content"][-1] == {"type": "text", "text": "after"}
    assert result["structuredContent"] == {"code": 0}
