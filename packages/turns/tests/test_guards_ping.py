"""The guards-only ping (`moxi-turns-ping --guards-only`): one call judged in its own
process for Codex and OpenCode, the answer in each harness's hook form, its wall, and its
record. Every guard is turns' own or a stub; no harness is started."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import threading
import time

import pytest

from conftest import write_config
from moxi_turns import codex_hooks, guards_ping
from moxi_turns.guards import (GUARDS, NO_NESTED_AGENTS_DENY, Found, Guard, Loaded, On,
                               removal, seen)
from moxi_turns.guards.run import GuardRunner, break_deny
from test_codex_tool_hooks import codex_selects

ME = __name__

RM = "cd build && rm -rf *"
SPAWN = {"task_name": "t", "fork_turns": "all", "message": "gAAAA-sealed"}
TASK = {"description": "d", "prompt": "p", "subagent_type": "general"}
#: Each harness's shell and spawn tool, and the spawn's input.
TOOLS = {"codex": ("Bash", "collaborationspawn_agent", SPAWN),
         "opencode": ("bash", "task", TASK)}
#: OpenCode 2's shell and spawn tool, and the spawn's input.
OPENCODE_2 = ("shell", "subagent", {"agent": "general", "description": "d", "prompt": "p"})


def payload(tool, tool_input=None, **extra) -> dict:
    return {"session_id": "s-1", "tool_name": tool, "tool_input": tool_input or {},
            "tool_use_id": "call-1", "cwd": "/work", **extra}


def ping(harness, data, **kwargs) -> dict | None:
    """Run one ping in this process; its answer as JSON, None for no output."""
    out = io.StringIO()
    stream = io.StringIO(data if isinstance(data, str) else json.dumps(data))
    assert guards_ping.run(harness, stream=stream, out=out, **kwargs) == 0
    text = out.getvalue()
    if not text.strip():
        return None
    assert text.count("\n") == 1, "one line"
    return json.loads(text)


def refusal(harness, answer) -> str | None:
    """The refusal's reason in `harness`'s form, or None when the call runs."""
    if harness == "opencode":
        assert answer is not None, "OpenCode always gets a line"
        return answer.get("deny")
    if answer is None:
        return None
    spec = answer["hookSpecificOutput"]
    return spec.get("permissionDecisionReason") \
        if spec.get("permissionDecision") == "deny" else None


# -- turns' own guards, by the config ------------------------------------------------------

@pytest.mark.parametrize("harness", ["codex", "opencode"])
def test_it_refuses_a_covered_rm_and_a_subagents_spawn_with_the_guards_reason(
        turns_env, harness):
    write_config(turns_env, "[guards]\nremoval = true\nno_nested_agents = true\n")
    shell, spawn, given = TOOLS[harness]
    assert refusal(harness, ping(harness, payload(shell, {"command": RM}))) == \
        removal.HARNESS_REASONS[harness]["T"]
    assert refusal(harness, ping(harness, payload(spawn, given, agent_id="sub-1"))) == \
        NO_NESTED_AGENTS_DENY
    # The main loop's spawn and a shell call no guard covers run.
    assert refusal(harness, ping(harness, payload(spawn, given))) is None
    assert refusal(harness, ping(harness, payload(shell, {"command": "ls"}))) is None
    assert refusal(harness, ping(harness, payload("read", {"filePath": "/x"}))) is None


def test_it_refuses_opencode_2s_shell_and_subagent_calls_as_opencode_1s(turns_env):
    write_config(turns_env, "[guards]\nremoval = true\nno_nested_agents = true\n")
    shell, spawn, given = OPENCODE_2
    assert refusal("opencode", ping("opencode", payload(shell, {"command": RM}))) == \
        removal.HARNESS_REASONS["opencode"]["T"]
    assert refusal("opencode", ping("opencode", payload(spawn, given, agent_id="sub-1"))) \
        == NO_NESTED_AGENTS_DENY
    assert refusal("opencode", ping("opencode", payload(spawn, given))) is None
    assert refusal("opencode", ping("opencode", payload(shell, {"command": "ls"}))) is None


def test_a_pass_prints_nothing_on_codex_and_an_empty_object_on_opencode(turns_env):
    write_config(turns_env, "[guards]\nremoval = true\n")
    assert ping("codex", payload("Bash", {"command": "ls"})) is None
    assert ping("opencode", payload("bash", {"command": "ls"})) == {}


def test_both_codex_spawn_names_reach_the_ping_and_meet_the_guard(turns_env):
    """The matcher of every guard's Codex patterns, on or off, selects both spawn names,
    and the ping refuses each from a subagent and passes each from the main loop."""
    every = codex_hooks.matcher(p for g in GUARDS for p in g.patterns("codex"))
    write_config(turns_env, "[guards]\nno_nested_agents = true\n")
    for tool in ("collaborationspawn_agent", "spawn_agent"):
        assert codex_selects(every, tool), tool
        assert refusal("codex", ping("codex", payload(tool, SPAWN, agent_id="sub-1"))) == \
            NO_NESTED_AGENTS_DENY, tool
        assert ping("codex", payload(tool, SPAWN)) is None, tool


@pytest.mark.parametrize("harness", ["codex", "opencode"])
def test_question_mode_is_never_in_its_table(turns_env, harness):
    write_config(turns_env, "[guards]\nquestion_mode = true\nremoval = true\n")
    p = guards_ping.Ping(harness)
    try:
        p.judge(payload("AskUserQuestion", {"questions": []}))
        ids = [e.id for e in p.entries]
        assert "turns.removal" in ids and "turns.question-mode" not in ids
        assert {e.on_error for e in p.entries if e.id == "turns.removal"} == {"deny"}
    finally:
        p.close()


@pytest.mark.parametrize("harness", ["codex", "opencode"])
def test_with_a_config_that_wont_read_it_refuses_by_the_record(turns_env, harness):
    write_config(turns_env, "[guards\n")
    shell, spawn, given = TOOLS[harness]
    seen.write_record({"removal": True, "no_nested_agents": False, "ask_step": False})
    before = seen.read_record()
    assert refusal(harness, ping(harness, payload(shell, {"command": RM}))) == \
        seen.STAND_IN_REASONS["removal"]
    assert refusal(harness, ping(harness, payload(shell, {"command": "ls"}))) is None
    assert refusal(harness, ping(harness, payload(spawn, given, agent_id="sub-1"))) is None
    # A config that doesn't read writes nothing.
    assert seen.read_record() == before


def test_with_no_record_and_no_config_every_fact_stands_in(turns_env):
    write_config(turns_env, "[guards\n")
    assert refusal("codex", ping("codex", payload(
        "collaborationspawn_agent", SPAWN, agent_id="sub-1"))) == \
        seen.STAND_IN_REASONS["no_nested_agents"]


# -- the record ------------------------------------------------------------------------

def test_it_writes_the_record_only_when_its_facts_differ(turns_env):
    write_config(turns_env, "[guards]\nremoval = true\n")
    assert seen.read_record() is None
    ping("opencode", payload("bash", {"command": "ls"}))
    first = seen.read_record()
    assert {f: first[f] for f in seen.FACTS} == {
        "removal": True, "no_nested_agents": False, "ask_step": False}
    ping("opencode", payload("bash", {"command": "ls"}))
    assert seen.read_record()["at"] == first["at"], "the same facts are not written again"
    write_config(turns_env, "[guards]\nremoval = true\nno_nested_agents = true\n")
    ping("codex", payload("Bash", {"command": "ls"}))
    assert seen.read_record()["no_nested_agents"] is True


def test_its_record_is_the_one_a_claude_endpoints_runner_writes(turns_env):
    write_config(turns_env, "[guards]\nremoval = true\n")
    ping("opencode", payload("bash", {"command": "ls"}))
    by_ping = {f: seen.read_record()[f] for f in seen.FACTS}
    seen.record_path().unlink()
    claude = GuardRunner("claude", watched=False)
    claude.reload()
    assert claude.record_facts()
    claude.close()
    assert {f: seen.read_record()[f] for f in seen.FACTS} == by_ping


# -- judges that don't answer, and the wall ------------------------------------------------

def judge_hang(call):
    time.sleep(30)


def judge_pass(call):
    return None


def stub(*founds: Found, max_wait: int = 3000, load_s: float = 0.0,
         harness: str = "codex", release: threading.Event | None = None) -> GuardRunner:
    """A runner over `founds` whose load takes `load_s`, or ends early once `release`
    is set."""
    def load(on):
        if load_s:
            (release or threading.Event()).wait(load_s)
        return Loaded(on=tuple(On(f, ("list",)) for f in founds))

    return GuardRunner(harness, settings=lambda: ([], max_wait), load=load,
                       record=lambda *a: None, clear=lambda k: None, watched=False)


def removal_like(judge: str) -> Found:
    """The removal guard's id and cover, with a judge the test names."""
    g = Guard(name="removal", calls={"codex": ("Bash",), "opencode": ("bash",)},
              who="any", match={"command": r"\brm\b"}, judge=judge)
    return Found("turns.removal", g, "module", module="turns")


@pytest.mark.parametrize("harness", ["codex", "opencode"])
def test_a_removal_judge_that_hangs_past_its_bound_refuses(turns_env, harness):
    shell = TOOLS[harness][0]
    guards = stub(removal_like(f"{ME}:judge_hang"), max_wait=200, harness=harness)
    t0 = time.monotonic()
    reason = refusal(harness, ping(harness, payload(shell, {"command": RM}), guards=guards))
    assert time.monotonic() - t0 < 3
    assert reason == break_deny("turns.removal", "it took longer than 200 ms")


@pytest.mark.parametrize("harness", ["codex", "opencode"])
def test_a_removal_judge_that_doesnt_import_refuses(turns_env, harness):
    shell = TOOLS[harness][0]
    guards = stub(removal_like(f"{ME}_no_such_module:judge"), harness=harness)
    reason = refusal(harness, ping(harness, payload(shell, {"command": RM}), guards=guards))
    assert reason is not None and reason.startswith(
        "turns could not check this call with guard turns.removal")


def test_an_other_guards_judge_that_passes_lets_the_call_run(turns_env):
    guards = stub(removal_like(f"{ME}:judge_pass"))
    assert ping("codex", payload("Bash", {"command": RM}), guards=guards) is None


@pytest.mark.parametrize("harness", ["codex", "opencode"])
def test_a_load_that_outlasts_the_wall_refuses_a_covered_call_by_the_record(
        turns_env, harness):
    shell = TOOLS[harness][0]
    seen.write_record({"removal": True, "no_nested_agents": False, "ask_step": False})
    release = threading.Event()
    try:
        t0 = time.monotonic()
        answer = ping(harness, payload(shell, {"command": RM}), wait_s=1.5,
                      guards=stub(load_s=10, harness=harness, release=release))
        assert time.monotonic() - t0 < 4
        assert refusal(harness, answer) == guards_ping.CANNOT_CHECK
        answer = ping(harness, payload(shell, {"command": "ls"}), wait_s=1.5,
                      guards=stub(load_s=10, harness=harness, release=release))
        assert refusal(harness, answer) is None
    finally:
        # The pings' workers still sleep in the load. End it, and wait for them while
        # this test's state dir is the one they write their record to.
        release.set()
        for worker in threading.enumerate():
            if worker.name == "turns-guards-ping":
                worker.join(5)
                assert not worker.is_alive(), "a ping worker outlived its test"


def test_a_payload_that_doesnt_read_refuses(turns_env):
    assert refusal("codex", ping("codex", "not json")) == guards_ping.CANNOT_CHECK
    assert refusal("opencode", ping("opencode", "")) == guards_ping.CANNOT_CHECK


# -- the console script ----------------------------------------------------------------

def test_the_ping_command_runs_in_guards_only_mode_with_no_host(turns_env):
    write_config(turns_env, "[guards]\nremoval = true\n")
    code = ("import sys; from moxi_turns.codex_hooks import main; "
            "raise SystemExit(main(sys.argv[1:]))")
    done = subprocess.run(
        [sys.executable, "-c", code, "--guards-only", "--harness", "codex"],
        input=json.dumps(payload("Bash", {"command": RM})), capture_output=True,
        text=True, timeout=60, env=dict(os.environ))
    assert done.returncode == 0, done.stderr
    assert refusal("codex", json.loads(done.stdout)) == removal.HARNESS_REASONS["codex"]["T"]


def test_guards_only_needs_a_harness_and_a_wall_past_the_margin():
    with pytest.raises(SystemExit):
        codex_hooks.main(["--guards-only"])
    with pytest.raises(SystemExit):
        codex_hooks.main(["--guards-only", "--harness", "codex", "--wait-s", "1"])


# -- OpenCode's plugin under turns' host ---------------------------------------------------

def test_the_host_ping_command_with_no_host_named_is_the_guards_only_ping(turns_env,
                                                                         monkeypatch):
    from moxi_turns.opencode_plugin import HOST_ENV

    write_config(turns_env, "[guards]\nremoval = true\n")
    env = {k: v for k, v in os.environ.items() if k != HOST_ENV}
    code = ("import sys; from moxi_turns.codex_hooks import main; "
            "raise SystemExit(main(sys.argv[1:]))")
    done = subprocess.run(
        [sys.executable, "-c", code, "--harness", "opencode", "--point", "pre"],
        input=json.dumps(payload("bash", {"command": RM})), capture_output=True,
        text=True, timeout=60, env=env)
    assert done.returncode == 0, done.stderr
    assert refusal("opencode", json.loads(done.stdout)) == \
        removal.HARNESS_REASONS["opencode"]["T"]


def test_an_after_call_with_no_host_answering_passes_and_is_never_judged(turns_env):
    from moxi_turns.opencode_plugin import HOST_ENV

    write_config(turns_env, "[guards]\nremoval = true\n")
    env = {**os.environ, HOST_ENV: "no-such-host"}
    assert ping("opencode", payload("bash", {"command": RM}), env=env, point="after",
                host=True) == {}
    # Before the call, a host that doesn't answer leaves it to the guards-only judging.
    assert refusal("opencode", ping("opencode", payload("bash", {"command": RM}), env=env,
                                    host=True)) == removal.HARNESS_REASONS["opencode"]["T"]


def test_only_opencode_asks_a_host_or_has_an_after_point():
    with pytest.raises(SystemExit):
        codex_hooks.main(["--harness", "codex"])
    with pytest.raises(SystemExit):
        codex_hooks.main(["--guards-only", "--harness", "codex", "--point", "after"])
