"""turns' Pi extension, run under Node in a stub of Pi's extension API (`fake_pi`): the
prompt's hold placed after Pi wrote the session's file, held steers, the submit's tie,
one endpoint per process, the guards and their removal stand-in, the lines carried from
nested results, the Stop, compaction, the commands, a launch's MCP servers, and the
copies of the Python constants it keeps. Most cases talk to a fake endpoint on the leg's
own server; one runs turns' own Pi endpoint end to end. Those skip where this Python
can't serve the leg (Windows); the copies, the MCP servers, the cases with no endpoint
or one refused at its first line, and turns' own endpoint failing at its start run on
every system."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

import fake_pi
from moxi_turns import claude_leg as leg
from moxi_turns import pi_endpoint
from moxi_turns.additions import PI_MCP_ENV
from moxi_turns.guards import REMOVAL_MATCH, seen

NODE, WHY = fake_pi.node_argv()

EXTENSION = pi_endpoint.extension_path()
SOURCE = EXTENSION.read_text("utf-8")

#: A hold the fake endpoint's prompt answer names.
HOLD = {"id": "h1", "children": ["sub"], "cap_s": 10}
REPORT = "Report from sub:\nFound: it"


def js(body: str) -> str:
    """A scenario: `body` as the default export's body, given the stub as `pi`."""
    return "export default async function (pi) {\n" + body + "\n}\n"


def run(tmp_path, body, *, leg_served=True, name="pi", **kw) -> fake_pi.Run:
    """Run `body` under Node in `tmp_path / name`. A case `leg_served` talks to its
    endpoint over the leg, so it skips where turns serves no Pi leg (Windows)."""
    if NODE is None:
        pytest.skip(WHY or "needs node")
    if leg_served and not pi_endpoint.pi_leg_available():
        pytest.skip("Windows: Pi's extension runs in Node, which can't open the leg's Unix "
                    "socket there")
    return fake_pi.run(tmp_path / name, EXTENSION, js(body), **kw)


def kinds(r: fake_pi.Run) -> list[str]:
    return [b["kind"] for b in r.reports()]


def texts(request: list[dict]) -> list[str]:
    return [m["text"] for m in request]


# -- the copies ------------------------------------------------------------------------

def _const(name: str) -> str:
    found = re.search(rf"^const {name} = (.*)$", SOURCE, re.MULTILINE)
    assert found is not None, name
    return found.group(1)


def test_its_removal_match_and_reason_are_the_guards():
    assert _const("REMOVAL_MATCH") == f"String.raw`{REMOVAL_MATCH}`"
    assert json.loads(_const("REMOVAL_DENY")) == seen.STAND_IN_REASONS["removal"]
    from moxi_turns.guards import GUARDS

    by_id = {f"turns.{g.name}": g for g in GUARDS}
    assert by_id[seen.REMOVAL_ID].match == {"command": REMOVAL_MATCH}
    # Pi's shell tools, whose `command` the stand-in reads.
    assert json.loads(_const("SHELL_TOOLS")) == ["bash", "powershell"]


def test_its_leg_and_settings_file_are_the_endpoints():
    assert int(_const("LEG")) == leg.LEG
    assert json.loads(_const("SETTINGS_FILE").replace("'", '"')) == pi_endpoint.SETTINGS_FILE
    assert json.loads(_const("CUSTOM_TYPE").replace("'", '"')) == "moxi-turns"
    assert json.loads(_const("PI_MCP_ENV").replace("'", '"')) == PI_MCP_ENV


def test_it_never_returns_a_system_prompt_or_registers_a_context_handler():
    for word in ("systemPrompt", "forceSystemPrompt", "systemPromptOptions"):
        assert re.search(rf"\b{word}\s*:", SOURCE) is None, word
    assert re.search(r"pi\.on\('context", SOURCE) is None


def test_the_doctor_reads_the_extension_shipped():
    row = pi_endpoint.rows()[0]
    assert (row.name, row.state) == ("Pi extension", "ok")
    assert row.problem is None and row.fix is None
    assert EXTENSION.is_file()


def test_the_doctor_fails_when_the_extension_file_is_missing(monkeypatch, tmp_path):
    missing = tmp_path / "index.ts"
    monkeypatch.setattr(pi_endpoint, "extension_path", lambda: missing)
    row = pi_endpoint.rows()[0]
    assert row.state == "fail" and str(missing) in row.detail
    assert row.problem == "The Pi extension file is missing from this install of turns"
    assert row.fix_words == ("Reinstall the moxi-turns package with the tool that installed "
                             "Moxi; moxi install turns only runs its setup again")
    assert row.fix_command is None and row.fix == row.fix_words


def spawned(r, start: str) -> str:
    """One recorded start's arguments after the endpoint's own, with the extension copy it
    names (the one the run loaded) checked and cut."""
    args = start.split(" ", 1)[1]
    found = re.search(r" --plugin-file (.+?)(?= --|$)", args)
    assert found is not None, start
    assert Path(found[1]).resolve() == (r.work / "ext" / EXTENSION.name).resolve(), start
    return args[:found.start()] + args[found.end():]


# -- ready, reload, copies and quit ------------------------------------------------------

def test_a_start_reports_the_session_and_its_ready_context_goes_in(tmp_path, turns_env):
    r = run(tmp_path, """
        await pi.start('startup')
        await pi.until(() => pi.entries.length > 0, 3000)
        await pi.quit()
        return pi.entries.map(e => e.message)
    """, plan={"answers": {"/ask/context#ready": {"context": "turns says hello"}}})
    session = r.reports("session")
    assert len(session) == 1 and session[0]["session_id"] == "pi-s-1"
    assert session[0]["session_file"].endswith("session-1.jsonl")
    ready = r.asked(leg.PATH_CONTEXT)
    assert [(b["event"], b["source"], b["session_id"]) for b in ready] == [
        ("ready", "start", "pi-s-1")]
    assert ready[0]["session_file"] == session[0]["session_file"]
    assert [(m["role"], m["customType"], m["content"]) for m in r["result"]] == [
        ("custom", "moxi-turns", "turns says hello")]
    starts = r.starts
    assert len(starts) == 2 and spawned(r, starts[0]).endswith("--harness pi")
    assert starts[1].endswith("ended")


def test_a_reload_keeps_one_endpoint_and_reports_no_ready(tmp_path, turns_env):
    r = run(tmp_path, """
        await pi.start('startup')
        await pi.replace('reload')
        await pi.prompt('after the reload')
        await pi.idle()
        await pi.quit()
    """, copies=2)
    assert len([s for s in r.starts if not s.endswith("ended")]) == 1
    assert [b["source"] for b in r.asked(leg.PATH_CONTEXT) if b["event"] == "ready"] == [
        "start"]
    assert len(r.reports("session")) == 1
    # One copy answers: one prompt ask, one turn.
    assert [b["text"] for b in r.asked(leg.PATH_CONTEXT) if b["event"] == "prompt"] == [
        "after the reload"]
    assert kinds(r) == ["session", "turn.start", "turn.complete"]
    assert r.starts[-1].endswith("ended")


def test_print_mode_spawns_a_headless_endpoint(tmp_path, turns_env):
    r = run(tmp_path, """
        pi.mode = 'print'
        await pi.start('startup')
        await pi.quit()
    """)
    assert spawned(r, r.starts[0]).endswith("--harness pi --headless")


def test_an_endpoint_named_only_in_the_settings_file_is_spawned(tmp_path, turns_env):
    r = run(tmp_path, """
        await pi.start('startup')
        await pi.quit()
    """, endpoint="settings")
    assert spawned(r, r.starts[0]).endswith("--harness pi")
    assert len(r.reports("session")) == 1


# -- the prompt's hold -----------------------------------------------------------------

HOLD_PLAN = {
    "answers": {"/ask/context#prompt": {"context": "the row's text", "hold": HOLD},
                "/ask/hold": {"lines": [REPORT]}},
    # The endpoint hands a steer during the hold.
    "emit_on": {"/ask/hold": [{"op": "append", "delivery": "d-late", "text": "late steer"}]},
    "delay_ms": {"/ask/hold": 300},
}


def test_the_hold_is_asked_once_the_file_exists_and_its_report_is_the_first_steer(
        tmp_path, turns_env):
    r = run(tmp_path, """
        pi.model = [{ text: 'first' }, { text: 'second' }]
        await pi.start('startup')
        await pi.prompt('hi')
        await pi.idle()
        await pi.quit()
    """, plan=HOLD_PLAN)
    holds = [x for x in r.requests if x["path"] == leg.PATH_HOLD]
    assert [h["body"] for h in holds] == [{"hold": "h1"}]
    assert holds[0]["file_exists"] is True
    trace = r["trace"]
    # Pi wrote the file after the user message's handlers; the hold stood at the next
    # message's message_start, before the run's first request.
    assert trace.index("file-written") < trace.index("status:waiting for sub, up to 10 s")
    assert trace.index("status:waiting for sub, up to 10 s") < trace.index(
        "message_start:custom:end") < trace.index("request:1")
    first, second = r["requests"]
    assert REPORT in texts(first) and "late steer" not in texts(first)
    assert "late steer" in texts(second)
    assert texts(first)[:2] == ["hi", "the row's text"]
    assert r["status"] == [["moxi-turns", "waiting for sub, up to 10 s"],
                           ["moxi-turns", None]]
    assert r.asked(leg.PATH_HOLD_RELEASE) == []
    assert r.reports("append.done") == [{"seq": r.reports("append.done")[0]["seq"],
                                         "kind": "append.done", "delivery": "d-late"}]


def test_an_abort_during_the_hold_lets_it_go_and_sends_no_steer(tmp_path, turns_env):
    plan = {**HOLD_PLAN, "emit_on": {}, "delay_ms": {"/ask/hold": 5000}}
    r = run(tmp_path, """
        await pi.start('startup')
        const run = pi.prompt('hi')
        await pi.until(() => pi.asked('/ask/hold').length > 0, 5000)
        pi.controller.abort()
        const out = await run
        await pi.idle()
        await pi.quit()
        return out
    """, plan=plan)
    assert r["result"]["aborted"] is True
    releases = [x for x in r.requests if x["path"] == leg.PATH_HOLD_RELEASE]
    asked = [x for x in r.requests if x["path"] == leg.PATH_HOLD]
    assert [x["body"] for x in releases] == [{"hold": "h1", "reason": "aborted"}]
    assert releases[0]["at"] - asked[0]["at"] < 2.0          # it stopped waiting at once
    assert r["requests"] == []                                # no model request
    assert r["status"][-1] == ["moxi-turns", None]
    complete = r.reports("turn.complete")
    assert complete[0]["is_aborted"] is True and complete[0]["reason"] == "aborted"


def test_a_run_from_a_custom_message_with_no_file_lets_the_hold_go_at_once(
        tmp_path, turns_env):
    r = run(tmp_path, """
        await pi.start('startup')
        await pi.emitLine({ op: 'append', delivery: 'd1', text: 'a steer into an idle session' })
        await pi.until(() => pi.runs.length > 0, 5000)
        await pi.idle()
        await pi.quit()
    """, plan=HOLD_PLAN)
    assert r.asked(leg.PATH_HOLD) == []
    assert r.asked(leg.PATH_HOLD_RELEASE) == [{"hold": "h1", "reason": "no-file"}]
    prompt = [b for b in r.asked(leg.PATH_CONTEXT) if b["event"] == "prompt"]
    assert prompt[0]["text"] == "a steer into an idle session"
    assert prompt[0]["origin"] == "extension"
    assert r["status"] == []


# -- submits and steers ----------------------------------------------------------------

def test_a_submit_ties_its_run_by_delivery_and_the_prompt_names_it(tmp_path, turns_env):
    r = run(tmp_path, """
        await pi.start('startup')
        await pi.emitLine({ op: 'submit', delivery: 'd1', kind: 'start', text: 'go' })
        await pi.until(() => pi.runs.length > 0, 5000)
        await pi.idle()
        await pi.prompt('the person types')
        await pi.idle()
        await pi.quit()
    """)
    starts = r.reports("turn.start")
    assert starts[0]["delivery"] == "d1" and "delivery" not in starts[1]
    prompts = [b for b in r.asked(leg.PATH_CONTEXT) if b["event"] == "prompt"]
    assert [(b["text"], b["origin"], b["delivery"], b["api"], b["opens"]) for b in prompts] == [
        ("go", "extension", "d1", "anthropic-messages", True),
        ("the person types", "interactive", None, "anthropic-messages", True)]
    complete = r.reports("turn.complete")
    assert complete[0]["turn_id"] == starts[0]["turn_id"] and complete[0]["answer"] == "done"
    assert r.reports("submit.close") == []


def test_a_submit_while_streaming_drops_busy_and_one_on_a_draft_drops_draft(
        tmp_path, turns_env):
    r = run(tmp_path, """
        pi.model = [{ wait: 1500, text: 'slow' }]
        await pi.start('startup')
        const run = pi.prompt('hi')
        await pi.until(() => pi.requests.length > 0, 5000)
        await pi.emitLine({ op: 'submit', delivery: 'd1', kind: 'deliver', text: 'mail' })
        await pi.until(() => false, 300)
        await run
        await pi.idle()
        pi.editor = 'half a thought'
        await pi.emitLine({ op: 'submit', delivery: 'd2', kind: 'start', text: 'x', refuse_draft: true })
        await pi.until(() => false, 300)
        await pi.quit()
        return pi.runs.length
    """)
    closes = [(b["delivery"], b["end"], b["reason"]) for b in r.reports("submit.close")]
    assert closes == [("d1", "drop", "busy-turn"), ("d2", "drop", "draft")]
    assert r["result"] == 0                       # neither submitted anything


def test_a_steer_into_an_aborted_run_is_held_and_its_submit_ties_the_next_run(
        tmp_path, turns_env):
    r = run(tmp_path, """
        pi.model = [{ wait: 3000, text: 'slow' }, { text: 'done' }]
        await pi.start('startup')
        const run = pi.prompt('hi')
        await pi.until(() => pi.requests.length > 0, 5000)
        await pi.emitLine({ op: 'append', delivery: 'd1', text: 'the steer' })
        await pi.until(() => pi.steerQueue.length > 0, 5000)
        pi.controller.abort()
        await run
        await pi.emitLine({ op: 'submit', delivery: 'd1', kind: 'deliver', text: 'the steer', steer: true })
        await pi.until(() => pi.runs.length > 0, 5000)
        await pi.idle()
        await pi.quit()
    """)
    order = [(b["kind"], b.get("delivery")) for b in r.reports()]
    held = order.index(("append.held", "d1"))
    assert order[held + 1][0] == "turn.complete"            # ahead of the turn.complete
    assert ("append.done", "d1") not in order
    assert ("turn.start", "d1") in order[held:]
    assert texts(r["requests"][-1])[-1] == "the steer"      # its own run carried it


def test_a_held_steers_submit_that_a_request_carried_closes_carried(tmp_path, turns_env):
    r = run(tmp_path, """
        await pi.start('startup')
        await pi.emitLine({ op: 'append', delivery: 'd1', text: 'note' })
        await pi.until(() => pi.runs.length > 0, 5000)
        await pi.idle()
        await pi.emitLine({ op: 'submit', delivery: 'd1', kind: 'deliver', text: 'note', steer: true })
        await pi.until(() => false, 300)
        await pi.quit()
        return pi.runs.length
    """)
    assert [(b["delivery"], b["end"]) for b in r.reports("submit.close")] == [("d1", "carried")]
    assert r.reports("append.done")[0]["delivery"] == "d1"
    assert r.reports("append.held") == []
    assert r["result"] == 1                       # the submit started no run


# -- tool calls --------------------------------------------------------------------------

JUDGE = {"id": "t.judge", "calls": ["bash"], "who": "any", "match": {"command": "danger"},
         "match_flags": "", "judge": True, "deny": "", "on_error": "allow",
         "deadline_ms": 300, "step": "call"}


def test_guards_judge_every_call_a_nested_one_included_and_after_tool_skips_nested(
        tmp_path, turns_env):
    r = run(tmp_path, """
        pi.model = [{ tools: [
            { name: 'codemode', input: { code: 'x' }, nested: [{ name: 'bash', input: { command: 'danger now' } }] },
            { name: 'bash', input: { command: 'danger' } },
            { name: 'read', input: { path: 'a.txt' } },
          ] }, { text: 'done' }]
        await pi.start('startup')
        await pi.prompt('go')
        await pi.idle()
        await pi.quit()
        return pi.entries.filter(e => e.message.role === 'toolResult').map(e => e.message)
    """, plan={"hello": {"guards": [JUDGE], "floors": {"row.a": 0}},
               "answers": {"/ask/guard": {"deny": "no danger here"},
                           "/ask/after-tool": {"context": "after text"}}})
    by_id = {m["toolCallId"]: [b["text"] for b in m["content"]] for m in r["result"]}
    nested = next(i for i in by_id if "/" in i)
    assert by_id[nested] == ["blocked: no danger here"]
    top_bash = next(i for i in by_id if i.endswith("-bash"))
    assert by_id[top_bash] == ["blocked: no danger here"]
    assert by_id[next(i for i in by_id if i.endswith("-codemode"))] == ["ran codemode",
                                                                       "after text"]
    assert by_id[next(i for i in by_id if i.endswith("-read"))] == ["ran read", "after text"]
    guards = r.asked(leg.PATH_GUARD)
    assert [(b["call"]["tool"], b["call"]["agentId"], b["guards"]) for b in guards] == [
        ("bash", None, ["t.judge"]), ("bash", None, ["t.judge"])]
    after = r.asked(leg.PATH_AFTER_TOOL)
    assert sorted(b["call"]["tool"] for b in after) == ["codemode", "read"]
    assert all(b["rows"] == ["row.a"] for b in after)
    usage = r.asked(leg.PATH_USAGE)
    assert usage and usage[0]["usage"]["context"]["tokens"] == 1200


# -- lines on nested results -------------------------------------------------------------

#: A judge on every bash call, whose allow lines go after the call's result.
LINES_JUDGE = {**JUDGE, "id": "t.lines", "match": None}
#: A data-only guard that refuses every write.
NO_WRITES = {"id": "t.nowrite", "calls": ["write"], "who": "any", "match": None,
             "match_flags": "", "judge": False, "deny": "no writes here",
             "on_error": "allow", "deadline_ms": 300, "step": "call"}
#: The fake endpoint's plan for them: the judge's answers in the order its calls come.
LINES_PLAN = {"hello": {"guards": [LINES_JUDGE, NO_WRITES], "floors": {"row.a": 0}},
              "answers": {"/ask/guard": [{"lines": ["line A"]}, {"lines": ["line B"]},
                                         {"lines": ["line A"]}],
                          "/ask/after-tool": {"context": "after text"}}}
#: A run that returns each tool result's text by its call's id.
RESULTS_BY_ID = """
    await pi.start('startup')
    await pi.prompt('go')
    await pi.idle()
    await pi.quit()
    return Object.fromEntries(pi.entries.filter(e => e.message.role === 'toolResult')
      .map(e => [e.message.toolCallId, e.message.content.map(b => b.text)]))
"""


def test_a_nested_results_lines_reach_the_root_calls_result_once_at_every_depth(
        tmp_path, turns_env):
    r = run(tmp_path, """
        pi.model = [{ tools: [
            { name: 'codemode', input: { code: 'x' }, nested: [
                { name: 'bash', n: 1, input: { command: 'ls' } },
                { name: 'codemode', n: 2, input: { code: 'y' }, nested: [
                    { name: 'bash', n: 1, input: { command: 'ls' } }] },
                { name: 'bash', n: 3, input: { command: 'ls' } },
                { name: 'write', n: 4, input: { path: 'a.txt', content: 'x' } }] },
            { name: 'read', input: { path: 'a.txt' } },
          ] }, { text: 'done' }]
    """ + RESULTS_BY_ID, plan=LINES_PLAN)
    got = r["result"]
    root = "call-1-codemode"
    # The script's own calls keep their lines; a refused one's reason is its error.
    assert got[f"{root}/1"] == ["ran bash", "line A"]
    assert got[f"{root}/2/1"] == ["ran bash", "line B"]
    assert got[f"{root}/2"] == ["ran codemode"]
    assert got[f"{root}/3"] == ["ran bash", "line A"]
    assert got[f"{root}/4"] == ["blocked: no writes here"]
    # The model's call gets each line once, after its after-tool answer, and no refusal.
    assert got[root] == ["ran codemode", "after text", "line A", "line B"]
    # A call beside it gets none of them.
    assert got["call-1-read"] == ["ran read", "after text"]
    assert [b["call"]["tool"] for b in r.asked(leg.PATH_GUARD)] == ["bash"] * 3


#: The run-limit guard's entry, which a table holds only in a session with a run limit.
RUN_LIMIT = {"id": "turns.run-limit", "calls": ["*"], "who": "any", "match": None,
             "match_flags": "", "judge": True, "deny": "", "on_error": "deny",
             "deadline_ms": 300, "step": "call"}


def test_a_call_refused_here_is_told_to_the_run_limit_whose_words_replace_its_reason(
        tmp_path, turns_env):
    r = run(tmp_path, """
        pi.model = [{ tools: [{ name: 'write', input: { path: 'a.txt', content: 'x' } }] },
                    { tools: [{ name: 'write', input: { path: 'b.txt', content: 'x' } }] },
                    { text: 'done' }]
    """ + RESULTS_BY_ID, plan={
        "hello": {"guards": [NO_WRITES, RUN_LIMIT]},
        "answers": {"/ask/guard": [{"lines": []}, {"deny": "finish now"}]}})
    got = r["result"]
    assert got["call-1-write"] == ["blocked: no writes here"]
    assert got["call-2-write"] == ["blocked: finish now"]
    asked = r.asked(leg.PATH_GUARD)
    assert [(b["call"]["tool"], b["guards"], b["refused"]) for b in asked] == [
        ("write", ["turns.run-limit"], "no writes here")] * 2


def test_a_refused_call_leaves_no_entry_behind(tmp_path, turns_env):
    # Pi gives a refused call no tool_result, so its entries go where it is refused.
    r = run(tmp_path, """
        pi.model = [{ tools: [
            { name: 'write', input: { path: 'a.txt', content: 'x' } },
            { name: 'codemode', input: { code: 'x' }, nested: [
                { name: 'write', n: 1, input: { path: 'b.txt', content: 'x' } },
                { name: 'read', n: 2, input: { path: 'a.txt' } }] },
          ] }, { text: 'done' }]
        await pi.start('startup')
        await pi.prompt('go')
        await pi.idle()
        const s = globalThis[Symbol.for('moxi.turns.pi')]
        const kept = { blocked: [...s.blocked], toolNames: [...s.toolNames.keys()],
                       roots: [...s.roots.keys()], chains: [...s.chains.keys()] }
        await pi.quit()
        const results = Object.fromEntries(pi.entries.filter(e => e.message.role === 'toolResult')
          .map(e => [e.message.toolCallId, e.message.content.map(b => b.text)]))
        return { kept, results }
    """, plan={"hello": {"guards": [NO_WRITES]}})
    got = r["result"]
    assert got["results"]["call-1-write"] == ["blocked: no writes here"]
    assert got["results"]["call-1-codemode/1"] == ["blocked: no writes here"]
    assert got["results"]["call-1-codemode/2"] == ["ran read"]
    assert got["kept"] == {"blocked": [], "toolNames": [], "roots": [], "chains": []}


def test_a_nested_line_that_comes_after_its_root_answered_is_dropped(tmp_path, turns_env):
    r = run(tmp_path, """
        pi.model = [
          { tools: [{ name: 'codemode', input: { code: 'x' }, nested: [
              { name: 'bash', n: 1, late: true, input: { command: 'ls' } }] }] },
          { tools: [{ name: 'codemode', input: { code: 'y' }, nested: [
              { name: 'read', n: 1, input: { path: 'a.txt' } }] }] },
          { text: 'done' }]
    """ + RESULTS_BY_ID, plan=LINES_PLAN)
    got = r["result"]
    first, second = "call-1-codemode", "call-2-codemode"
    # The root answered before its nested call did: nothing of the late call reaches it,
    # nor the late call's own result, nor the next root.
    assert got[first] == ["ran codemode", "after text"]
    assert got[f"{first}/1"] == ["ran bash"]
    assert got[second] == ["ran codemode", "after text"]
    assert got[f"{second}/1"] == ["ran read"]
    # The guard was asked for the late call all the same.
    assert len(r.asked(leg.PATH_GUARD)) == 1


REMOVAL_STEPS = """
    pi.model = [{ tools: [
        { name: 'bash', input: { command: 'cd build && rm -rf *' } },
        { name: 'bash', input: { command: 'ls' } },
      ] }, { text: 'done' }]
"""


#: A run of the removal steps that returns each tool result's text.
STAND_IN_STEPS = REMOVAL_STEPS + """
    await pi.start('startup')
    await pi.prompt('go')
    await pi.idle()
    await pi.quit()
    return pi.entries.filter(e => e.message.role === 'toolResult').map(e => e.message.content[0].text)
"""


def test_with_no_endpoint_the_removal_stand_in_refuses_by_the_record(tmp_path, turns_env):
    body = STAND_IN_STEPS
    r = run(tmp_path, body, endpoint="none", leg_served=False,
            env={"MOXI_TURNS_ENDPOINT": "moxi-turns-endpoint"})
    assert r["result"] == [f"blocked: {seen.STAND_IN_REASONS['removal']}", "ran bash"]
    assert len(r["notices"]) == 1 and "not an absolute command" in r["notices"][0][0]
    assert r.starts == []
    # A record that says the removal guard was off lets the call run.
    record = tmp_path / "seen.json"
    record.write_text(json.dumps({"removal": False, "no_nested_agents": True,
                                  "ask_step": True}))
    r = run(tmp_path, body, name="pi2", endpoint="none", leg_served=False,
            env={"MOXI_TURNS_ENDPOINT": "moxi-turns-endpoint",
                 "MOXI_TURNS_GUARDS_SEEN": str(record)})
    assert r["result"] == ["ran bash", "ran bash"]


def test_a_judge_that_does_not_answer_in_time_refuses_removal_by_the_record(
        tmp_path, turns_env):
    rm_judge = {**JUDGE, "match": None, "deadline_ms": 100}
    r = run(tmp_path, REMOVAL_STEPS + """
        await pi.start('startup')
        await pi.prompt('go')
        await pi.idle()
        await pi.quit()
        return pi.entries.filter(e => e.message.role === 'toolResult').map(e => e.message.content.map(b => b.text))
    """, plan={"hello": {"guards": [rm_judge]}, "delay_ms": {"/ask/guard": 2500}})
    assert r["result"][0] == [f"blocked: {seen.STAND_IN_REASONS['removal']}"]
    ran, line = r["result"][1]
    assert ran == "ran bash" and line.startswith(
        "[turns] guard t.judge could not check this call (")


#: A run that makes one `ls` call and returns each tool result's texts.
ONE_LS = """
    pi.model = [{ tools: [{ name: 'bash', input: { command: 'ls' } }] }, { text: 'done' }]
    await pi.start('startup')
    await pi.prompt('go')
    await pi.idle()
    await pi.quit()
    return pi.entries.filter(e => e.message.role === 'toolResult').map(e => e.message.content.map(b => b.text))
"""


def test_a_late_trip_gives_no_line_for_a_log_only_guard_and_logs_it(tmp_path, turns_env):
    quiet = {**JUDGE, "id": "t.quiet", "match": None, "deadline_ms": 100, "log_only": True}
    loud = {**JUDGE, "id": "t.loud", "match": None, "deadline_ms": 100}
    r = run(tmp_path, ONE_LS, plan={"hello": {"guards": [quiet, loud]},
                                    "delay_ms": {"/ask/guard": 2500}})
    ran, *lines = r["result"][0]
    assert ran == "ran bash"
    assert len(lines) == 1 and lines[0].startswith(
        "[turns] guard t.loud could not check this call (")
    assert "moxi-turns: guard t.quiet could not check this call (" in r["stderr"]


def test_a_match_that_does_not_compile_gives_no_line_for_a_log_only_guard(
        tmp_path, turns_env):
    bad = {"command": "(?P<w>ls)"}
    quiet = {**JUDGE, "id": "t.quiet", "match": bad, "log_only": True}
    loud = {**JUDGE, "id": "t.loud", "match": bad}
    r = run(tmp_path, ONE_LS, plan={"hello": {"guards": [quiet, loud]}})
    ran, *lines = r["result"][0]
    assert ran == "ran bash"
    assert len(lines) == 1 and lines[0].startswith(
        "[turns] guard t.loud could not check this call (its match on command")
    assert "moxi-turns: guard t.quiet could not check this call (its match on command" \
        in r["stderr"]
    assert r.asked(leg.PATH_GUARD) == []


def test_a_log_only_guard_with_on_error_deny_still_refuses_a_late_trip(tmp_path, turns_env):
    quiet = {**JUDGE, "id": "t.quiet", "match": None, "deadline_ms": 100, "log_only": True,
             "on_error": "deny"}
    r = run(tmp_path, ONE_LS, plan={"hello": {"guards": [quiet]},
                                    "delay_ms": {"/ask/guard": 2500}})
    assert r["result"][0][0].startswith(
        "blocked: turns could not check this call with guard t.quiet (")


def test_a_table_naming_the_removal_stand_in_refuses_with_no_trip(tmp_path, turns_env):
    r = run(tmp_path, REMOVAL_STEPS + """
        await pi.start('startup')
        await pi.prompt('go')
        await pi.idle()
        await pi.quit()
        return pi.entries.filter(e => e.message.role === 'toolResult').map(e => e.message.content[0].text)
    """, plan={"hello": {"stand_in": ["removal"]}})
    assert r["result"] == [f"blocked: {seen.STAND_IN_REASONS['removal']}", "ran bash"]
    assert r.asked(leg.PATH_GUARD) == []



def test_a_call_the_removal_stand_in_refuses_is_told_to_the_run_limit(tmp_path, turns_env):
    removal = seen.STAND_IN_REASONS["removal"]
    words = "run limit reached (5 calls refused in this turn): finish now"
    r = run(tmp_path, """
        pi.model = [{ tools: [{ name: 'bash', input: { command: 'rm -rf build' } }] },
                    { tools: [{ name: 'bash', input: { command: 'rm -rf dist' } }] },
                    { text: 'done' }]
    """ + RESULTS_BY_ID, plan={
        "hello": {"guards": [RUN_LIMIT], "stand_in": ["removal"]},
        "answers": {"/ask/guard": [{"lines": []}, {"deny": words}]}})
    got = r["result"]
    # Under the bound the stand-in's own reason stays; at it, the words to finish.
    assert got["call-1-bash"] == [f"blocked: {removal}"]
    assert got["call-2-bash"] == [f"blocked: {words}"]
    asked = r.asked(leg.PATH_GUARD)
    assert [(b["call"]["tool_use_id"], b["guards"], b["refused"]) for b in asked] == [
        ("call-1-bash", ["turns.run-limit"], removal),
        ("call-2-bash", ["turns.run-limit"], removal)]


def test_without_a_run_limit_the_removal_stand_in_makes_no_trip(tmp_path, turns_env):
    r = run(tmp_path, """
        pi.model = [{ tools: [{ name: 'bash', input: { command: 'rm -rf build' } }] },
                    { text: 'done' }]
    """ + RESULTS_BY_ID, plan={
        "hello": {"guards": [{**JUDGE, "match": None}], "stand_in": ["removal"]}})
    assert r["result"]["call-1-bash"] == [f"blocked: {seen.STAND_IN_REASONS['removal']}"]
    assert r.asked(leg.PATH_GUARD) == []

# -- the Stop ----------------------------------------------------------------------------

def test_a_refused_stop_continues_once_and_is_asked_again(tmp_path, turns_env):
    r = run(tmp_path, """
        pi.model = [{ text: 'one' }, { text: 'two' }]
        await pi.start('startup')
        await pi.prompt('go')
        await pi.idle()
        await pi.quit()
    """, plan={"answers": {"/ask/stop": [{"reason": "check your work"}, {"reason": None}]}})
    stops = r.asked(leg.PATH_STOP)
    assert [b["stop_hook_active"] for b in stops] == [False, True]
    assert stops[0]["turn_id"] == stops[1]["turn_id"]
    settles = r["results"]["agent_before_settle"]
    assert settles == [{"entries": [{"type": "custom_message", "customType": "moxi-turns",
                                     "content": "check your work", "display": True}],
                        "continue": True}]
    assert len(r["requests"]) == 2
    assert "check your work" in texts(r["requests"][1])
    assert r.reports("turn.complete")[0]["answer"] == "two"


def test_a_turn_start_says_whether_a_prompt_ask_came_before_it(tmp_path, turns_env):
    # A typed prompt's run is prompted; a run no before_agent_start asked for (a prompt
    # another extension blocked, then a background task's notice) is not.
    r = run(tmp_path, """
        pi.model = [{ text: 'one' }]
        await pi.start('startup')
        await pi.prompt('typed')
        await pi.idle()
        await pi.emit('agent_start', {})
        await pi.until(() => pi.asked('/report').filter(b => b.kind === 'turn.start').length === 2)
        await pi.quit()
    """)
    assert [s["prompted"] for s in r.reports("turn.start")] == [True, False]


REFUSE_ONCE = {"answers": {"/ask/stop": [{"reason": "check your work"}, {"reason": None}]}}


def one_turn(r: fake_pi.Run) -> dict:
    """The run's one turn.start, after checking it is the only one and that one
    turn.complete names it."""
    starts, ends = r.reports("turn.start"), r.reports("turn.complete")
    assert len(starts) == 1, starts
    assert [e["turn_id"] for e in ends] == [starts[0]["turn_id"]]
    return starts[0]


def test_the_run_after_a_refused_stop_is_the_same_turn(tmp_path, turns_env):
    r = run(tmp_path, """
        pi.model = [{ text: 'one' }, { text: 'two' }]
        await pi.start('startup')
        await pi.prompt('go')
        await pi.idle()
        await pi.quit()
    """, plan=REFUSE_ONCE)
    trace = r["trace"]
    # Pi 1.9.0's order: the run ends, the boundary continues it, a new agent_start.
    assert trace.index("request:1") < trace.index("agent_end") < trace.index(
        "continued") < trace.index("agent_start") < trace.index("request:2")
    start = one_turn(r)
    stops = r.asked(leg.PATH_STOP)
    assert [(b["turn_id"], b["stop_hook_active"]) for b in stops] == [
        (start["turn_id"], False), (start["turn_id"], True)]
    end = r.reports("turn.complete")[0]
    assert (end["reason"], end["is_aborted"], end["answer"]) == ("answer", False, "two")


def test_a_refused_stop_on_a_delivery_tied_turn_ends_that_delivery_once(tmp_path, turns_env):
    r = run(tmp_path, """
        pi.model = [{ text: 'one' }, { text: 'two' }]
        await pi.start('startup')
        await pi.emitLine({ op: 'submit', delivery: 'd1', kind: 'start', text: 'go' })
        await pi.until(() => pi.runs.length > 0, 5000)
        await pi.idle()
        await pi.quit()
    """, plan=REFUSE_ONCE)
    start = one_turn(r)
    assert start["delivery"] == "d1"
    assert [b["stop_hook_active"] for b in r.asked(leg.PATH_STOP)] == [False, True]
    assert r.reports("turn.complete")[0]["answer"] == "two"
    assert r.reports("submit.close") == []


def test_an_abort_during_the_refused_stops_run_ends_the_turn_once_aborted(
        tmp_path, turns_env):
    r = run(tmp_path, """
        pi.model = [{ text: 'one' }, { text: 'two', wait: 5000 }]
        await pi.start('startup')
        const run = pi.prompt('go')
        await pi.until(() => pi.requests.length > 1, 5000)
        pi.controller.abort()
        const out = await run
        await pi.idle()
        await pi.quit()
        return out
    """, plan=REFUSE_ONCE)
    assert r["result"]["aborted"] is True
    one_turn(r)
    end = r.reports("turn.complete")[0]
    assert (end["reason"], end["is_aborted"]) == ("aborted", True)
    assert len(r.asked(leg.PATH_STOP)) == 1        # an aborted run is not asked


def test_the_prompt_after_a_refused_turn_is_a_turn_of_its_own(tmp_path, turns_env):
    r = run(tmp_path, """
        pi.model = [{ text: 'one' }]
        await pi.start('startup')
        await pi.prompt('go')
        await pi.idle()
        await pi.prompt('again')
        await pi.idle()
        await pi.quit()
    """, plan={"answers": {"/ask/stop": [{"reason": "check your work"}, {"reason": None},
                                         {"reason": None}]}})
    starts, ends = r.reports("turn.start"), r.reports("turn.complete")
    first, second = (s["turn_id"] for s in starts)
    assert first != second
    assert [e["turn_id"] for e in ends] == [first, second]
    assert [(b["turn_id"], b["stop_hook_active"]) for b in r.asked(leg.PATH_STOP)] == [
        (first, False), (first, True), (second, False)]


# -- compaction --------------------------------------------------------------------------

COMPACTIONS = """
    await pi.start('startup')
    const out = []
    for (const reason of ['threshold', 'overflow', 'manual'])
      out.push((await pi.emit('session_before_compact', { reason, willRetry: false })).filter(x => x !== undefined))
    await pi.quit()
    return out
"""


@pytest.mark.parametrize("value, cancelled", [
    ("off", [[{"cancel": True}], [{"cancel": True}], []]),
    (None, [[], [], []]),
    ("on", [[], [], []]),
])
def test_compaction_is_cancelled_only_when_the_launch_turned_it_off(tmp_path, turns_env,
                                                                    value, cancelled):
    env = {} if value is None else {"MOXI_TURNS_PI_COMPACTION": value}
    r = run(tmp_path, COMPACTIONS, env=env)
    assert r["result"] == cancelled


# -- commands ----------------------------------------------------------------------------

def test_compact_runs_pis_compaction_and_reports_ready_and_done(tmp_path, turns_env):
    r = run(tmp_path, """
        await pi.start('startup')
        await pi.emitLine({ op: 'command', request: 'c1', name: 'compact', stop_shells: true })
        await pi.until(() => pi.compacts > 0, 5000)
        await pi.until(() => false, 500)
        await pi.quit()
    """)
    assert r["compacts"] == 1
    ready = [b["source"] for b in r.asked(leg.PATH_CONTEXT) if b["event"] == "ready"]
    assert ready == ["start", "compact"]
    done = r.reports("command.done")
    assert [(b["request"], b["state"], b["shells"]) for b in done] == [
        ("c1", "ran", {"stopped": [], "left": [], "complete": True})]


def test_exit_reports_done_then_shuts_pi_down(tmp_path, turns_env):
    r = run(tmp_path, """
        await pi.start('startup')
        await pi.emitLine({ op: 'command', request: 'c1', name: 'exit', stop_shells: false })
        await pi.until(() => pi.shutdowns > 0, 5000)
        await pi.quit()
    """)
    assert r["shutdowns"] == 1
    assert [(b["request"], b["state"]) for b in r.reports("command.done")] == [("c1", "ran")]


def test_clear_runs_the_extensions_command_and_a_new_session_reports_its_ready(
        tmp_path, turns_env):
    r = run(tmp_path, """
        await pi.start('startup')
        await pi.emitLine({ op: 'command', request: 'c1', name: 'clear', stop_shells: false })
        await pi.until(() => pi.sessions > 1, 5000)
        await pi.until(() => false, 500)
        await pi.prompt('in the new session')
        await pi.idle()
        await pi.quit()
    """)
    assert "moxi-turns-clear" in r["commands"]
    ready = [(b["source"], b["session_id"]) for b in r.asked(leg.PATH_CONTEXT)
             if b["event"] == "ready"]
    assert ready == [("start", "pi-s-1"), ("clear", "pi-s-2")]
    assert [b["session_id"] for b in r.reports("session")] == ["pi-s-1", "pi-s-2"]
    assert [(b["state"], b["new_session_id"]) for b in r.reports("command.done")] == [
        ("ran", "pi-s-2")]
    assert len([s for s in r.starts if not s.endswith("ended")]) == 1
    assert kinds(r)[-2:] == ["turn.start", "turn.complete"]


def test_two_copies_register_one_clear_and_clear_runs_after_a_clear_and_a_reload(
        tmp_path, turns_env):
    # A launch's -e copy beside the placed one: Pi would name two registrations
    # moxi-turns-clear:1 and :2, and /moxi-turns-clear would reach the model as a prompt.
    r = run(tmp_path, """
        const names = () => pi.invocations().map(c => c.name)
        const seen = []
        await pi.start('startup')
        seen.push(names())
        await pi.emitLine({ op: 'command', request: 'c1', name: 'clear', stop_shells: false })
        await pi.until(() => pi.sessions > 1, 5000)
        await pi.until(() => false, 300)
        seen.push(names())
        await pi.replace('reload')
        seen.push(names())
        await pi.emitLine({ op: 'command', request: 'c2', name: 'clear', stop_shells: false })
        await pi.until(() => pi.sessions > 2, 5000)
        await pi.until(() => false, 300)
        seen.push(names())
        await pi.quit()
        return seen
    """, copies=2)
    assert r["error"] is None
    assert r["result"] == [["moxi-turns-clear"]] * 4
    assert [(b["request"], b["state"], b["new_session_id"])
            for b in r.reports("command.done")] == [("c1", "ran", "pi-s-2"),
                                                     ("c2", "ran", "pi-s-3")]
    assert r["requests"] == []
    assert len([s for s in r.starts if not s.endswith("ended")]) == 1


def test_live_answers_the_editor_as_the_box(tmp_path, turns_env):
    r = run(tmp_path, """
        await pi.start('startup')
        pi.editor = 'typing'
        await pi.emitLine({ op: 'live', ask: 7 })
        await pi.until(() => false, 300)
        pi.editor = ''
        await pi.emitLine({ op: 'live', ask: 8 })
        await pi.until(() => false, 300)
        await pi.quit()
    """)
    assert r.asked(leg.PATH_LIVE) == [{"ask": 7, "draft": True, "box": "draft"},
                                      {"ask": 8, "draft": False, "box": "empty"}]


def test_no_handler_returns_a_system_prompt_or_edits_the_context(tmp_path, turns_env):
    r = run(tmp_path, """
        await pi.start('startup')
        await pi.prompt('hi')
        await pi.idle()
        await pi.quit()
    """, plan={"answers": {"/ask/context#prompt": {"context": "added"}}})
    assert "context" not in r["handlers"] and "context_with_system" not in r["handlers"]
    starts = r["results"]["before_agent_start"]
    assert starts == [{"message": {"customType": "moxi-turns", "content": "added",
                                   "display": True, "details": {"event": "prompt"}}}]
    assert texts(r["requests"][0]) == ["hi", "added"]


@pytest.mark.parametrize("first, said", [
    ({"op": "hello", "leg": 5, "harness": "pi", "mod_sock": "/nowhere"}, "leg 5"),
    ({"op": "failed", "leg": 6, "error": "turns' config is broken"},
     "turns' config is broken"),
])
def test_an_endpoint_it_cannot_speak_to_is_refused_loudly(tmp_path, turns_env, first, said):
    # The fake endpoint writes this first line with no server, so the case runs where the
    # leg isn't served too; it is named by the settings file, which every system spawns.
    r = run(tmp_path, STAND_IN_STEPS, plan={"first": first}, endpoint="settings",
            leg_served=False)
    assert r.requests == []                       # nothing was sent to it
    assert len(r["notices"]) == 1 and said in r["notices"][0][0]
    assert r["notices"][0][1] == "error"
    if first["op"] == "failed":
        assert r["notices"][0][0].endswith(
            "; Pi runs without turns, and the removal guard refuses by its stand-in")
    # Pi ran on, and with no table from the endpoint the removal stand-in refuses by the
    # record (none here, so the removal guard counts as on).
    assert len(r["requests"]) == 2
    assert r["result"] == [f"blocked: {seen.STAND_IN_REASONS['removal']}", "ran bash"]


def test_turns_own_endpoint_that_cannot_serve_the_leg_leaves_pi_with_the_stand_in(
        tmp_path, turns_env):
    # As on a Python with no Unix socket server for `mod.sock`; on Windows Pi's own
    # refusal comes first.
    r = run(tmp_path, STAND_IN_STEPS, plan={"no_leg": True}, endpoint="real-settings",
            leg_served=False, timeout_s=120)
    assert len(r["notices"]) == 1
    text, level = r["notices"][0]
    assert level == "error"
    assert text.startswith("moxi-turns: turns' endpoint could not start: cannot listen on ")
    why = pi_endpoint.NO_LEG_WINDOWS if sys.platform == "win32" else pi_endpoint.NO_LEG_SERVER
    assert f"mod.sock: {why}; Pi runs without turns, and the removal " \
           "guard refuses by its stand-in" in text
    assert "Claude" not in text
    assert r["stderr"].count("moxi-turns: turns' endpoint could not start") == 1
    assert len(r["requests"]) == 2                # Pi ran on
    assert r["result"] == [f"blocked: {seen.STAND_IN_REASONS['removal']}", "ran bash"]


# -- a launch's MCP servers ---------------------------------------------------------------

#: A run with no endpoint that returns what each load registered.
MCP_RUN = """
    await pi.start('startup')
    await pi.quit()
    return pi.mcp
"""
TOKEN = "PI_TEST_TOKEN"
COMMS = {"url": "http://127.0.0.1:9/mcp", "token_env": TOKEN}
OPEN = {"url": "http://127.0.0.1:9/open", "token_env": None}


def mcp_run(tmp_path, servers, body=MCP_RUN, **kw) -> fake_pi.Run:
    """Run `body` with `servers` as the launch's MOXI_TURNS_PI_MCP (a string as given),
    where no endpoint runs, so it runs on every system."""
    value = servers if isinstance(servers, str) else json.dumps(servers)
    env = {PI_MCP_ENV: value, **kw.pop("env", {})}
    return run(tmp_path, body, endpoint="none", leg_served=False, env=env, **kw)


def mcp_notices(r: fake_pi.Run) -> list[str]:
    """The notices about the launch's servers, each said as an error."""
    said = [n for n in r["notices"] if "MCP server" in n[0] or PI_MCP_ENV in n[0]]
    assert all(level == "error" for _, level in said)
    return [text for text, _ in said]


@pytest.fixture
def no_token(monkeypatch):
    monkeypatch.delenv(TOKEN, raising=False)


def test_a_launchs_servers_are_registered_as_direct_tools_with_a_variable_reference(
        tmp_path, turns_env, no_token):
    r = mcp_run(tmp_path, {"comms": COMMS, "open": OPEN},
                env={TOKEN: "s3cret-token-value"})
    assert [(m["load"], m["name"], m["config"]) for m in r["result"]] == [
        (1, "comms", {"url": COMMS["url"], "exposure": "direct",
                      "headers": {"Authorization": "Bearer ${PI_TEST_TOKEN}"}}),
        (1, "open", {"url": OPEN["url"], "exposure": "direct"})]
    assert mcp_notices(r) == []
    # Pi expands the reference; the value is nowhere in what the extension handed on.
    assert "s3cret-token-value" not in json.dumps(r.out)


def test_a_server_whose_token_variable_is_unset_is_left_out_with_one_notice(
        tmp_path, turns_env, no_token):
    r = mcp_run(tmp_path, {"comms": COMMS, "open": OPEN})
    assert [m["name"] for m in r["result"]] == ["open"]
    assert mcp_notices(r) == ["moxi-turns: the MCP server \"comms\" is left out: its "
                              f"token's variable {TOKEN} is not in Pi's environment"]


@pytest.mark.parametrize("value", ["not json", "[1, 2]", '"comms"', "null"])
def test_a_value_that_is_not_an_object_of_servers_registers_none(tmp_path, turns_env,
                                                                 value):
    r = mcp_run(tmp_path, value)
    assert r["result"] == []
    assert mcp_notices(r) == [f"moxi-turns: {PI_MCP_ENV} is not a JSON object of servers, "
                              "so no server it names is registered"]


def test_each_malformed_entry_is_left_out_with_its_own_notice(tmp_path, turns_env):
    r = mcp_run(tmp_path, {"a": "http://127.0.0.1:9/a", "b": {"url": 3},
                           "c": {"url": "http://127.0.0.1:9/c", "token_env": "not a name"},
                           "d": {"url": "", "token_env": None}, "e": OPEN})
    assert [m["name"] for m in r["result"]] == ["e"]
    notices = mcp_notices(r)
    assert [n.split('"')[1] for n in notices] == ["a", "b", "c", "d"]
    assert all("is not {\"url\": \"<url>\", \"token_env\": \"<VAR>\" or null}" in n
               for n in notices)


def test_a_refused_registration_is_left_out_once_and_each_load_registers_again(
        tmp_path, turns_env):
    # Two copies (a launch's -e beside the placed one): only the first copy of each load
    # registers, so Pi never refuses the second for a name the first holds.
    r = mcp_run(tmp_path, {"bad name": OPEN, "comms": OPEN, "open": OPEN}, body="""
        pi.mcpRefuse = { comms: 'MCP server "comms" conflicts with registered server "co-mms"' }
        await pi.start('startup')
        await pi.replace('reload')
        await pi.replace('new')
        await pi.quit()
        return pi.mcp
    """, copies=2)
    assert [(m["load"], m["copy"], m["name"]) for m in r["result"]] == [
        (1, "1.0", "open"), (2, "2.0", "open"), (3, "3.0", "open")]
    notices = mcp_notices(r)
    assert notices == [
        'moxi-turns: the MCP server "bad name" is left out: Pi refused its registration '
        f'(Invalid MCP server registered by extension "{r.work / "ext" / EXTENSION.name}": '
        'bad name)',
        'moxi-turns: the MCP server "comms" is left out: Pi refused its registration '
        '(MCP server "comms" conflicts with registered server "co-mms")']


def test_with_no_servers_named_nothing_is_registered_or_said(tmp_path, turns_env):
    r = mcp_run(tmp_path, "")
    assert r["result"] == [] and mcp_notices(r) == []


# -- end to end --------------------------------------------------------------------------

def test_turns_own_endpoint_holds_a_prompt_and_answers_the_hold(tmp_path, turns_env):
    r = run(tmp_path, """
        await pi.start('startup')
        await pi.prompt('hi')
        await pi.idle()
        await pi.quit()
    """, endpoint="real", plan={"fire": {"invocation": "i1", "child": "sub", "wait_s": 0.5}},
        timeout_s=120)
    first = r["requests"][0]
    assert texts(first)[0] == "hi"
    assert texts(first)[1] == "[turns: waiting for a report from sub, up to 0.5 s]"
    assert texts(first)[2] == "[child sub did not report within 0.5 s]"
    assert first[2]["details"]["holdReport"]
    assert r["status"] == [["moxi-turns", "waiting for sub, up to 0.5 s"],
                           ["moxi-turns", None]]
    assert r["notices"] == []
    assert spawned(r, r.starts[0]).endswith("--harness pi")


def test_turns_own_endpoint_sees_a_refused_stop_as_one_turn_and_one_end(
        tmp_path, turns_env):
    # The stop row refuses every stop; turns holds on it only while stop_hook_active is
    # false, as Claude's loop guard does, so the turn ends on the second ask.
    r = run(tmp_path, """
        const { readFileSync, existsSync } = await import('node:fs')
        const { dirname, join } = await import('node:path')
        const listened = join(dirname(pi.sessionFile), 'listened.jsonl')
        pi.model = [{ text: 'one' }, { text: 'two' }]
        await pi.start('startup')
        await pi.prompt('go')
        await pi.idle()
        await pi.until(() => existsSync(listened) && readFileSync(listened, 'utf8').includes('"turn"'), 10000)
        await pi.quit()
    """, endpoint="real", plan={"refuse_stop": "check your work"}, timeout_s=60)
    assert len(r["requests"]) == 2
    assert "check your work" in texts(r["requests"][1])
    heard = r.listened
    assert [h["event"] for h in heard] == ["stop", "stop", "turn"]
    assert len({h["turn_id"] for h in heard}) == 1
    assert heard[-1]["outcome"] == "answer"
