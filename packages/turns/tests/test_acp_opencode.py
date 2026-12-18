"""OpenCode's ACP profile: its process config, the asks it forces and the ones it leaves."""

from __future__ import annotations

import json
import sys
import time
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from moxi_turns import additions, doctor, opencode
from moxi_turns.acp import opencode as profile_of
from moxi_turns.acp import profiles
from moxi_turns.acp.host import launch
from moxi_turns.acp.opencode import CONFIG_ENV, PROFILE, process_config, tool_input
from moxi_turns.acp.profiles import ProcessConfig, ProcessLaunch
from moxi_turns.guards import Found, Guard, Loaded, On
from moxi_turns.guards.run import GuardRunner, entry_for

FAKE = Path(__file__).with_name("fake_acp_agent.py")
ARGV = ("/bin/opencode", "acp")
BASE = [("*", "*", "allow"), ("external_directory", "*", "ask")]


def found(calls, **more):
    given = {"name": "g", "calls": calls, "deny": "no", **more}
    return On(Found("t.g", Guard(**given), "py", path="/g/t.py"), ("list",))


def entry(calls, **more):
    return entry_for(found(calls, **more), "opencode", 3000, reads_name=True,
                     acp_match=True)


class Cli:
    """`opencode agent list`: each agent's built-in rules, then its own permission table
    with the launch's config merged into it as OpenCode merges objects, key by key."""

    def __init__(self, agents, *, code=0, after=None):
        self.agents = agents
        self.code = code
        self.after = after
        self.runs = []

    def __call__(self, binary, args, *, env, cwd):
        config = json.loads(env[CONFIG_ENV])
        self.runs.append((binary, list(args), config, cwd))
        if self.code:
            return self.code, ""
        out = []
        for name, (mode, rules, own) in self.agents.items():
            given = config.get("agent", {}).get(name, {}).get("permission", {})
            merged = {key: dict(value) for key, value in own.items()}
            for key, value in given.items():
                merged.setdefault(key, {}).update(value)
            rows = [*rules, *((key, pattern, action) for key, value in merged.items()
                              for pattern, action in value.items())]
            if given and self.after:
                rows = self.after(rows)
            listed = [{"permission": p, "pattern": q, "action": a} for p, q, a in rows]
            out.append(f"{name} ({mode})\n  {json.dumps(listed, indent=2)}")
        return 0, "\n".join(out) + "\n"


def made(monkeypatch, agents, *entries, argv=ARGV, **cli):
    ran = Cli(agents, **cli)
    monkeypatch.setattr(opencode, "run_opencode", ran)
    return process_config(ProcessLaunch(argv=argv, cwd="/work", env={"A": "1"},
                                        guards=entries)), ran


def permission(config, agent="build"):
    return json.loads(config.env[CONFIG_ENV])["agent"][agent]["permission"]


BASH = entry({"opencode": ("bash",)})


def test_the_config_carries_the_instructions_and_servers_and_never_a_token(monkeypatch):
    monkeypatch.setattr(opencode, "run_opencode", lambda *_a, **_k: pytest.fail("ran"))
    config = process_config(ProcessLaunch(
        argv=ARGV, cwd="/work", env={"TOKEN": "s3cret"}, instructions=Path("/run/i.md"),
        servers={"comms": additions.McpServer("http://127.0.0.1:1/mcp", "TOKEN")}))
    sent = json.loads(config.env[CONFIG_ENV])
    assert sent["instructions"] == [str(Path("/run/i.md"))]
    assert sent["mcp"]["comms"]["headers"] == {"Authorization": "Bearer {env:TOKEN}"}
    assert "s3cret" not in config.env[CONFIG_ENV] and "agent" not in sent
    assert config.unset == (CONFIG_ENV,) and not config.unforced


def test_an_allowed_tool_is_asked_and_the_projects_deny_keeps_its_place(monkeypatch):
    rules = [*BASE, ("bash", "*", "allow"), ("bash", "git push *", "deny")]
    config, ran = made(monkeypatch, {"build": ("primary", rules, {}),
                                     "general": ("subagent", rules, {}),
                                     "title": ("primary", rules, {})}, BASH)
    assert list(permission(config)["bash"].items()) == [("*", "ask"), ("git push *", "deny")]
    assert list(json.loads(config.env[CONFIG_ENV])["agent"]) == ["build"]
    assert config.forced == {"build": frozenset({"bash"})} and not config.unforced
    assert [run[:2] for run in ran.runs] == [("/bin/opencode", ["agent", "list"])] * 2


def test_a_denied_or_wholly_asked_tool_needs_nothing_forced(monkeypatch):
    for action in ("deny", "ask"):
        config, _ = made(monkeypatch, {
            "build": ("primary", [*BASE, ("bash", "*", action)], {})}, BASH)
        assert not config.forced and not config.unforced


@pytest.mark.parametrize("agents, why", [
    ({"build": ("primary", [*BASE, ("bash", "rm *", "ask")], {})}, "already asks"),
    ({"mine": ("all", BASE, {})}, "may run as a subagent"),
    # Merged after the agent's own deny, a `*` would lift it.
    ({"build": ("primary", BASE, {"bash": {"git push *": "deny"}})}, "would change"),
])
def test_an_ask_that_would_change_more_is_left_out_and_named(monkeypatch, agents, why):
    config, _ = made(monkeypatch, agents, BASH)
    assert not config.forced and why in config.unforced["bash"]
    assert CONFIG_ENV not in config.env or "agent" not in json.loads(config.env[CONFIG_ENV])


def test_one_permission_that_will_not_merge_leaves_the_agents_others(monkeypatch):
    config, _ = made(monkeypatch, {
        "build": ("primary", BASE, {"bash": {"git push *": "deny"}})},
        BASH, entry({"opencode": ("write",)}))
    assert config.forced == {"build": frozenset({"edit"})}
    assert permission(config) == {"edit": {"*": "ask"}}
    assert set(config.unforced) == {"bash"}


def test_a_changed_rule_elsewhere_drops_the_agents_asks(monkeypatch):
    config, _ = made(monkeypatch, {"build": ("primary", [*BASE, ("webfetch", "*", "deny")],
                                             {})},
                     BASH, after=lambda rows: [r for r in rows if r[0] != "webfetch"])
    assert not config.forced and "bash" in config.unforced


@pytest.mark.parametrize("given", [{"code": 1}, {"argv": ("/bin/wrapper",)}])
def test_rules_that_cannot_be_read_force_nothing(monkeypatch, given):
    config, _ = made(monkeypatch, {"build": ("primary", BASE, {})}, BASH, **given)
    assert not config.forced and config.unforced == {"bash": profile_of.UNREAD}


def test_covered_tools_no_ask_can_stand_in_for_are_named(monkeypatch):
    config, ran = made(monkeypatch, {}, entry({"opencode": ("read", "comms_send", "mcp_*")}),
                       entry({"opencode": ("task",)}, who="agents"))
    assert not ran.runs
    assert config.unforced == {"read": profile_of.NO_INPUT_WHY,
                               "comms_send": profile_of.NO_KIND_WHY,
                               "mcp_*": profile_of.NO_KIND_WHY}


def test_a_guard_with_only_acp_kinds_is_matched_by_kind():
    by_kind = entry({"acp": ("execute",)})
    assert by_kind.covers("bash", None, {}, kind="execute")
    assert not by_kind.covers("execute", None, {}, kind="edit")
    wanted, _ = profile_of.covered([by_kind])
    assert wanted == {"bash": {"bash"}}
    own = entry({"acp": ("execute",), "opencode": ("write",)})
    assert not own.covers("bash", None, {}, kind="execute")


def test_an_edits_request_reads_as_the_tools_own_input():
    diff = ("Index: /w/a.txt\n====\n--- /w/a.txt\n+++ /w/a.txt\n@@ -1,2 +1,3 @@\n"
            " keep\n-old\n+new\n+++ plus\n")
    raw = {"filepath": "/w/a.txt", "diff": diff}
    assert tool_input("write", raw)["content"] == "new\n++ plus"
    assert tool_input("edit", raw)["newString"] == "new\n++ plus"
    assert tool_input("edit", raw)["filePath"] == "/w/a.txt"
    assert tool_input("bash", {"command": "ls"}) == {"command": "ls"}


def test_output_that_is_not_an_agent_list_is_unread():
    assert profile_of.parse_agents("") is None
    assert profile_of.parse_agents("build (primary)\n  oops") is None
    assert profile_of.parse_agents('build (primary)\n  [{"x": 1}]') is None


@pytest.fixture
def hosted(turns_env, tmp_path, monkeypatch):
    """A host on the fake agent under OpenCode's profile, with `bash` forced for build."""
    started = []

    def start(*, kind="execute", mode="build", title="bash", deny=()):
        seen = []

        def config(given):
            seen.append(given)
            return ProcessConfig(env={"FAKE_ACP_OPTIONS": "config"}, unset=(CONFIG_ENV,),
                                 forced={"build": frozenset({"bash"})},
                                 unforced={"read": "why"})

        for name, value in (("FAKE_ACP_KIND", kind), ("FAKE_ACP_AGENT_MODE", mode),
                            ("FAKE_ACP_CALL_TITLE", title), (CONFIG_ENV, "{}")):
            monkeypatch.setenv(name, value)
        profile = replace(PROFILE, command=lambda _s, _e: (sys.executable, str(FAKE)),
                          server_name="moxi-test-acp", process_config=config)
        host, endpoint = launch(profile, cwd=tmp_path, instructions="the seat")
        started.append(endpoint)
        host.guards = GuardRunner(
            host.name, settings=lambda: ([], 3000), reads_name=True, acp_match=True,
            load=lambda _on: Loaded(on=tuple(deny)))
        host.guards.reload()
        return host, endpoint, seen

    yield start
    for endpoint in started:
        endpoint.stop("the test ended")
        assert endpoint.wait_closed(10)


def test_a_forced_ask_is_allowed_once_by_policy(hosted):
    # An ask-step guard judges only an ask the person would see.
    host, endpoint, seen = hosted(deny=[found({"acp": ("execute",)}, step="ask")])
    assert seen[0].instructions.read_text(encoding="utf-8") == "the seat"
    ended = endpoint.wait(endpoint.deliver("ask-permission", by="test").id, "ended", 5)
    assert '"optionId": "once"' in ended.answer
    assert [r["by"] for r in host._interactions.values()] == ["policy"]  # noqa: SLF001
    record = json.loads((endpoint.dir / "agent.json").read_text(encoding="utf-8"))
    assert record["unguarded"] == {"read": "why"}


def test_a_guard_refuses_a_forced_ask_by_the_tools_own_name(hosted):
    _, endpoint, _ = hosted(deny=[found({"opencode": ("bash",)})])
    ended = endpoint.wait(endpoint.deliver("ask-permission", by="test").id, "ended", 5)
    assert '"optionId": "no"' in ended.answer


@pytest.mark.parametrize("given", [
    {"mode": "plan"},                       # nothing forced for the running agent
    {"kind": "other"},                      # a folder outside the project
    {"title": "webfetch", "kind": "fetch"},  # a tool with no forced ask
])
def test_an_ask_the_host_did_not_force_is_the_persons(hosted, given):
    host, endpoint, _ = hosted(**given)
    delivery = endpoint.deliver("ask-permission", by="test")
    deadline = time.monotonic() + 5
    while not endpoint.interactions():
        assert time.monotonic() < deadline, "no interaction opened"
        time.sleep(0.01)
    [record] = endpoint.interactions()
    assert record["closed_at"] is None
    assert host.answer_interaction(record["interaction"], {"option": "no"})
    assert endpoint.wait(delivery.id, "ended", 5).outcome == "answer"


def test_the_doctor_names_the_unguarded_tools(monkeypatch):
    monkeypatch.setattr(profiles, "_load", lambda: None)
    monkeypatch.setattr(profiles, "_PROFILES", {"opencode": PROFILE})
    monkeypatch.setattr(doctor, "_found_command", lambda _word: "/x/opencode")
    ran = []
    from moxi import proc

    monkeypatch.setattr(proc, "run", lambda argv, **_k: ran.append(argv) or SimpleNamespace(
        returncode=0, stdout=b"1.19.5\n", stderr=b""))

    def rows(records):
        return {r.name: r for r in doctor._acp_rows({}, records)}  # noqa: SLF001

    clean = rows([])
    assert clean["ACP opencode"].state == "ok" and ran == [("/x/opencode", "--version")]
    assert "path reference" in clean["ACP opencode MCP"].detail
    assert clean["ACP opencode guards"].state == "ok"
    assert "subagent" in clean["ACP opencode guards"].detail
    record = {"harness": "opencode", "started": 1.0, "unguarded": {"read": "no input"}}
    warned = rows([(object(), {}, record)])["ACP opencode guards"]
    assert warned.state == "warn" and "read (no input)" in warned.detail


def test_the_profile_is_registered():
    assert "opencode" in profiles.names() and profiles.get("opencode") is PROFILE
    assert PROFILE.command({}, {"PATH": ""})[-1] == "acp"
