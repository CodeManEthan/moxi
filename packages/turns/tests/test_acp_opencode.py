"""OpenCode's ACP profile: its process config, the asks it forces and the ones it leaves."""

from __future__ import annotations

import json
import io
import os
import sys
import time
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from moxi_turns import additions, doctor, guards_ping, opencode, opencode_plugin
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

    def __call__(self, binary, args, *, env, cwd, timeout_s=30, waiting=None):
        config = json.loads(env[CONFIG_ENV])
        self.runs.append((binary, list(args), config, cwd, timeout_s, waiting))
        if self.code:
            return self.code, ""
        out = []

        def rows_of(table):
            for key, value in table.items():
                if isinstance(value, str):
                    yield key, "*", value
                else:
                    yield from ((key, pattern, action)
                                for pattern, action in value.items())

        for name, (mode, rules, own) in self.agents.items():
            given = config.get("agent", {}).get(name, {}).get("permission", {})
            top = config.get("permission", {})
            merged = {key: dict(value) for key, value in own.items()}
            for key, value in given.items():
                merged.setdefault(key, {}).update(value)
            rows = [*rules, *rows_of(top), *rows_of(merged)]
            if given and self.after:
                rows = self.after(rows)
            listed = [{"permission": p, "pattern": q, "action": a} for p, q, a in rows]
            out.append(f"{name} ({mode})\n  {json.dumps(listed, indent=2)}")
        return 0, "\n".join(out) + "\n"


def made(monkeypatch, agents, *entries, argv=ARGV, launch_env=None, plugin=True, **cli):
    ran = Cli(agents, **cli)
    monkeypatch.setattr(opencode, "run_opencode", ran)
    monkeypatch.setattr(opencode_plugin, "points", lambda _env=None: {
        "pre": plugin, "after": plugin,
        "reason": "turns' OpenCode plugin is not in the test folder" if not plugin else "",
    })
    return process_config(ProcessLaunch(argv=argv, cwd="/work",
                                        env={"A": "1", **(launch_env or {})},
                                        runtime_dir=Path("/runtime"), guards=entries)), ran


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
    assert config.unset == (CONFIG_ENV, opencode_plugin.CONTACT_ENV,
                            opencode_plugin.HOST_ENV) and not config.unforced


def test_an_empty_export_is_no_export():
    assert process_config(ProcessLaunch(argv=ARGV, cwd="/work", env={CONFIG_ENV: ""})).env == {}


def test_the_config_lays_moxis_keys_over_the_exported_object(monkeypatch):
    monkeypatch.setattr(opencode, "run_opencode", lambda *_a, **_k: pytest.fail("ran"))
    exported = {"instructions": ["/person.md"], "mcp": {"mine": {"type": "local"}},
                "permission": {"bash": {"*": "deny"}}, "theme": "mine"}
    config = process_config(ProcessLaunch(
        argv=ARGV, cwd="/work", env={CONFIG_ENV: json.dumps(exported), "TOKEN": "secret"},
        instructions=Path("/run/i.md"),
        servers={"comms": additions.McpServer("http://127.0.0.1:1/mcp", "TOKEN")}))
    sent = json.loads(config.env[CONFIG_ENV])
    assert sent["instructions"] == [str(Path("/run/i.md")), "/person.md"]
    assert sent["mcp"]["mine"] == {"type": "local"}
    assert sent["permission"]["bash"] == {"*": "deny"}
    assert sent["theme"] == "mine"


@pytest.mark.parametrize("value", ["not json", "[]", "null", '"secret words"'])
def test_a_non_object_export_is_refused_without_printing_its_value(monkeypatch, value):
    monkeypatch.setattr(opencode, "run_opencode", lambda *_a, **_k: pytest.fail("ran"))
    with pytest.raises(ValueError) as caught:
        process_config(ProcessLaunch(argv=ARGV, cwd="/work", env={CONFIG_ENV: value}))
    assert str(caught.value) == f"{CONFIG_ENV} must be a JSON object"
    assert value not in str(caught.value)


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
        assert not config.forced
        assert ("already asks" in config.unforced.get("bash", "")) is (action == "ask")


@pytest.mark.parametrize("action", ["ask", "deny"])
def test_an_exported_ask_or_deny_is_kept_and_never_loosened(monkeypatch, action):
    exported = {"permission": {"bash": action}}
    config, ran = made(monkeypatch, {"build": ("primary", BASE, {})}, BASH,
                       launch_env={CONFIG_ENV: json.dumps(exported)})
    sent = json.loads(config.env[CONFIG_ENV])
    assert sent["permission"]["bash"] == action
    assert not config.forced
    assert ("already asks" in config.unforced.get("bash", "")) is (action == "ask")
    assert ran.runs[0][2]["permission"]["bash"] == action


@pytest.mark.parametrize("mode", ["primary", "all"])
def test_an_ask_of_another_runnable_agent_prevents_any_policy_answer(monkeypatch, mode):
    agents = {
        "build": ("primary", [*BASE, ("bash", "*", "allow")], {}),
        "plan": (mode, [*BASE, ("bash", "*", "ask")], {}),
    }
    config, _ = made(monkeypatch, agents, BASH)
    assert not config.forced
    assert "plan agent already asks" in config.unforced["bash"]
    assert not profile_of.policy_allows(config, "bash", "execute")


def test_a_plain_subagents_ask_does_not_prevent_safe_primary_asks(monkeypatch):
    rules = [*BASE, ("bash", "*", "allow")]
    config, _ = made(monkeypatch, {
        "build": ("primary", rules, {}),
        "general": ("subagent", [*BASE, ("bash", "*", "ask")], {}),
        "plan": ("primary", rules, {}),
    }, BASH)
    assert config.forced == {"build": frozenset({"bash"}),
                             "plan": frozenset({"bash"})}


@pytest.mark.parametrize("agents, why", [
    ({"build": ("primary", [*BASE, ("bash", "rm *", "ask")], {})}, "already asks"),
    ({"build": ("primary", [*BASE, ("bash", "*", "deny")], {}),
      "mine": ("all", [*BASE, ("bash", "rm *", "ask")], {})}, "mine agent already asks"),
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
    rules = [*BASE, ("task", "*", "allow")]
    config, ran = made(monkeypatch, {"build": ("primary", rules, {})},
                       entry({"opencode": ("read", "comms_send", "mcp_*")}),
                       entry({"opencode": ("task",)}, who="agents"))
    assert len(ran.runs) == 1
    assert config.unforced == {"read": profile_of.NO_INPUT_WHY,
                               "comms_send": profile_of.NO_KIND_WHY,
                               "mcp_*": profile_of.NO_KIND_WHY,
                               "task": "guard t.g covers only subagents, whose calls need "
                                       "turns' OpenCode plugin"}


def test_a_name_opencode_2_gives_a_tool_is_left_out_unless_it_is_reported(monkeypatch):
    both = entry({"opencode": ("bash", "shell")}, match={"command": "rm"})
    config, _ = made(monkeypatch, {"build": ("primary", BASE, {})}, both)
    assert config.forced == {"build": frozenset({"bash"})}
    assert not config.unforced
    config, _ = made(monkeypatch, {
        "build": ("primary", [*BASE, ("shell", "*", "allow")], {})}, both)
    assert config.unforced == {"shell": profile_of.NO_KIND_WHY}


@pytest.mark.parametrize(("tool", "field"), [("bash", "workdir"),
                                                ("edit", "oldString")])
def test_a_guard_matching_a_field_the_request_lacks_is_named(monkeypatch, tool, field):
    permission = profile_of.PERMISSIONS[tool]
    kind = profile_of.KINDS[permission]
    rules = [*BASE, (permission, "*", "allow")]
    config, _ = made(monkeypatch, {"build": ("primary", rules, {})},
                     entry({"opencode": (tool,)}, match={field: "x"}))
    assert not config.forced
    assert config.unforced[tool] == (
        f"guard t.g matches {field}, which its permission request does not carry")


@pytest.mark.parametrize(("launch_env", "argv", "part", "way_out"), [
    ({}, ARGV, "not in the test folder", "moxi install turns"),
    ({"OPENCODE_PURE": "1"}, ARGV, "OPENCODE_PURE disables", "unset OPENCODE_PURE"),
    ({}, ("/bin/opencode", "--pure", "acp"), "--pure in turns' acp.commands",
     "remove --pure"),
])
def test_a_guarded_launch_refuses_when_the_plugin_will_not_load(
        monkeypatch, launch_env, argv, part, way_out):
    rules = [*BASE, ("bash", "*", "allow")]
    with pytest.raises(ValueError) as caught:
        made(monkeypatch, {"build": ("primary", rules, {})}, BASH, argv=argv,
             launch_env=launch_env, plugin=bool(launch_env) or "--pure" in argv)
    text = str(caught.value)
    assert "guard t.g" in text and "subagent's calls would go unchecked" in text
    assert part in text and way_out in text


def refusal(env, *entries, argv=ARGV, cwd="/work"):
    """The launch's refusal and the doctor's, with no OpenCode started; None for neither."""
    given = ProcessLaunch(argv=argv, cwd=cwd, env=env, guards=entries)
    said = profile_of.plugin_problem(given)
    try:
        process_config(replace(given, runtime_dir=Path("/runtime")))
    except ValueError as exc:
        assert str(exc) == said
    return said


@pytest.fixture
def placed(monkeypatch, tmp_path):
    """An environment with turns' plugin placed for it, and no OpenCode to run."""
    monkeypatch.setattr(opencode, "run_opencode", lambda *_a, **_k: (opencode.COULD_NOT_RUN, ""))
    monkeypatch.setattr(opencode_plugin, "ping_argv", lambda: ["/x/ping"])
    env = {"HOME": str(tmp_path), "XDG_CONFIG_HOME": str(tmp_path / "cfg"),
           "MOXI_HOME": str(tmp_path / "mx")}
    opencode_plugin.place(env)
    return env


def test_a_placed_plugin_lets_the_launch_go_whatever_the_configs_plugin_list_says(placed):
    assert refusal(placed, BASH) is None
    # OpenCode adds every plugin list and folder together, so a list never takes one out.
    assert refusal({**placed, CONFIG_ENV: '{"plugin": []}'}, BASH) is None
    assert refusal({**placed, "OPENCODE_PURE": "0"}, BASH) is None


@pytest.mark.parametrize("more", [
    {"XDG_CONFIG_HOME": "/elsewhere"}, {"OPENCODE_PURE": "1"}, {"OPENCODE_PURE": "true"}])
def test_the_launchs_own_env_decides_whether_the_plugin_loads(
        placed, monkeypatch, more):
    monkeypatch.setattr(opencode, "run_opencode", lambda *_a, **_k: pytest.fail("started"))
    said = refusal({**placed, **more}, BASH)
    [(name, value)] = more.items()
    assert name in said and (name == "OPENCODE_PURE" or f"set to {value} to place it" in said)


def test_a_changed_plugin_file_is_not_counted_on(placed):
    target = opencode_plugin.plugin_dir(placed) / opencode_plugin.PLUGIN_FILE
    target.write_text("export default {}", encoding="utf-8")
    assert "differs from the plugin this turns ships" in refusal(placed, BASH)


def test_every_guard_that_needs_the_plugin_is_named(monkeypatch):
    monkeypatch.setattr(opencode, "run_opencode", lambda *_a, **_k: pytest.fail("started"))
    other = replace(entry({"opencode": ("task",)}, who="agents"), id="t.other")
    kinds = replace(entry({"acp": ("read",)}), id="t.kinds")
    said = refusal({"HOME": "/nowhere"}, BASH, other, kinds)
    assert said.startswith("guards t.g, t.kinds, t.other need turns' OpenCode plugin")


def test_one_limit_covers_every_step_of_a_launch(monkeypatch):
    now = [100.0]
    monkeypatch.setattr(profile_of.time, "monotonic", lambda: now[0])
    ran = Cli({"build": ("primary", BASE, {})})

    def slow(*args, **kwargs):
        now[0] += 70
        return ran(*args, **kwargs)

    monkeypatch.setattr(opencode_plugin, "points", lambda _env=None: {"pre": True})
    monkeypatch.setattr(opencode, "run_opencode", slow)
    config = process_config(ProcessLaunch(argv=ARGV, cwd="/work", env={}, guards=(BASH,),
                                          runtime_dir=Path("/runtime")))
    assert [run[4] for run in ran.runs] == [180, 110]
    assert config.start_deadline - now[0] == 40


def test_a_list_that_passes_the_limit_ends_the_launch_with_a_plain_reason(monkeypatch):
    with pytest.raises(TimeoutError) as caught:
        made(monkeypatch, {"build": ("primary", BASE, {})}, BASH, code=opencode.TIMED_OUT)
    assert "needs the network" in str(caught.value) and "Error" not in str(caught.value)


def test_a_settings_mismatch_refuses_a_guarded_launch(monkeypatch):
    rules = [*BASE, ("bash", "*", "allow")]
    ran = Cli({"build": ("primary", rules, {})})
    monkeypatch.setattr(opencode, "run_opencode", ran)
    settings = Path("/cfg/opencode/plugins") / opencode_plugin.SETTINGS_FILE
    monkeypatch.setattr(opencode_plugin, "points", lambda _env=None: {
        "pre": False, "after": False,
        "reason": f"{settings} doesn't name this environment's ping",
    })
    with pytest.raises(ValueError) as caught:
        process_config(ProcessLaunch(argv=ARGV, cwd="/work", env={"A": "1"},
                                     runtime_dir=Path("/runtime"), guards=(BASH,)))
    text = str(caught.value)
    assert "guard t.g" in text and "subagent's calls would go unchecked" in text
    assert "doesn't name this environment's ping" in text
    assert "moxi install turns" in text


def test_a_guard_that_covers_no_reported_call_needs_no_plugin(monkeypatch):
    rules = [*BASE, ("bash", "*", "allow")]
    config, _ = made(monkeypatch, {"build": ("primary", rules, {})},
                     entry({"opencode": ("shell",)}), plugin=False)
    assert config.plugin_contact is None


def test_no_call_step_guard_needs_no_plugin(monkeypatch):
    config, ran = made(monkeypatch, {}, plugin=False)
    assert config.plugin_contact is None and not ran.runs


def test_a_guarded_launch_gets_a_fresh_plugin_contact(monkeypatch):
    rules = [*BASE, ("bash", "*", "allow")]
    config, ran = made(monkeypatch, {"build": ("primary", rules, {})}, BASH)
    assert config.plugin_contact is not None
    path, value = config.plugin_contact
    assert path == Path("/runtime/opencode-plugin-contact") and value
    sent = json.loads(config.env[opencode_plugin.CONTACT_ENV])
    assert sent == {"path": str(path), "value": value}
    assert all(run[5] == profile_of.PLUGIN_READY_LINE for run in ran.runs)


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

    def start(*, kind="execute", mode="build", title="bash", deny=(),
              contact: str | None = None, initialize_delay: float | None = None,
              session_new_delay: float | None = None,
              start_timeout_s: float = 30.0, agent_env=None):
        seen = []

        def config(given):
            seen.append(given)
            env = {"FAKE_ACP_OPTIONS": "config", **(agent_env or {})}
            plugin_contact = None
            if contact is not None:
                path = tmp_path / f"contact-{len(started)}"
                plugin_contact = (path, "right-value")
                env[opencode_plugin.CONTACT_ENV] = json.dumps(
                    {"path": str(path), "value": "right-value"})
            return ProcessConfig(env=env, unset=(CONFIG_ENV,),
                                 forced={"build": frozenset({"bash"})},
                                 unforced={"read": "why"},
                                 start_deadline=time.monotonic() + start_timeout_s,
                                 start_waiting=profile_of.PLUGIN_READY_LINE,
                                 start_timeout_failure="plugins need the network once",
                                 plugin_contact=plugin_contact,
                                 plugin_failure="guard t.g needs the plugin; the plugin is "
                                                "placed but did not load")

        for name, value in (("FAKE_ACP_KIND", kind), ("FAKE_ACP_AGENT_MODE", mode),
                            ("FAKE_ACP_CALL_TITLE", title), (CONFIG_ENV, "{}")):
            monkeypatch.setenv(name, value)
        if contact is not None:
            monkeypatch.setenv("FAKE_ACP_PLUGIN_CONTACT", contact)
        if initialize_delay is not None:
            monkeypatch.setenv("FAKE_ACP_INITIALIZE_DELAY", str(initialize_delay))
        if session_new_delay is not None:
            monkeypatch.setenv("FAKE_ACP_SESSION_NEW_DELAY", str(session_new_delay))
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


def test_a_forced_ask_is_told_to_listeners_only_as_it_closes(hosted):
    # It is asked so that the guards see the call; no person is waited for.
    _host, endpoint, _ = hosted()
    told = []
    ask = endpoint._ask  # noqa: SLF001 -- seam test

    def record(event, **kw):
        if event.event == "interaction":
            told.append(event.interaction["by"])
        return ask(event, **kw)

    endpoint._ask = record  # noqa: SLF001 -- seam test
    assert endpoint.wait(endpoint.deliver("ask-permission", by="test").id, "ended", 5).outcome \
        == "answer"
    assert told == ["policy"]


@pytest.mark.parametrize("contact", ["missing", "wrong"])
def test_a_plugin_that_does_not_make_the_right_first_contact_refuses(hosted, contact):
    with pytest.raises(ValueError) as caught:
        hosted(contact=contact)
    assert str(caught.value) == (
        "guard t.g needs the plugin; the plugin is placed but did not load")


def test_the_plugins_right_first_contact_opens_the_session(hosted):
    host, _, _ = hosted(contact="right")
    assert host.session_id


def test_a_slow_initialize_says_opencode_is_getting_plugins_ready(
        hosted, capsys, monkeypatch):
    monkeypatch.setattr("moxi_turns.acp.host.WAITING_AFTER_S", 0.1)
    hosted(contact="right", initialize_delay=1)
    assert "OpenCode is getting its plugins ready" in capsys.readouterr().err


def test_a_slow_session_new_has_the_same_plain_reason(hosted, monkeypatch):
    monkeypatch.setattr("moxi_turns.acp.host.STEP_WAIT_S", 0.2)
    with pytest.raises(TimeoutError) as caught:
        hosted(contact="right", session_new_delay=3, start_timeout_s=1)
    assert str(caught.value) == "plugins need the network once"


def test_a_plugin_install_that_misses_the_start_bound_has_a_plain_reason(hosted):
    with pytest.raises(TimeoutError) as caught:
        hosted(contact="right", initialize_delay=3, start_timeout_s=0.1)
    assert str(caught.value) == "plugins need the network once"


def test_a_start_with_no_deadline_that_is_not_answered_says_so_once(
        turns_env, tmp_path, monkeypatch):
    monkeypatch.setattr("moxi_turns.acp.host.STEP_WAIT_S", 0.5)
    profile = replace(PROFILE, command=lambda _s, _e: (sys.executable, str(FAKE)),
                      server_name="moxi-test-acp", process_config=lambda _given: ProcessConfig())
    for variable, method in (("FAKE_ACP_INITIALIZE_DELAY", "initialize"),
                             ("FAKE_ACP_SESSION_NEW_DELAY", "session/new")):
        with pytest.raises(TimeoutError) as caught:
            launch(profile, cwd=tmp_path, env={**os.environ, variable: "3"})
        assert str(caught.value) == f"ACP {method} timed out after 0.5 s"


def test_a_turn_the_plugin_judges_is_not_ended_for_a_hook_never_heard(hosted):
    host, endpoint, _ = hosted(contact="right", deny=[found({"opencode": ("task",)})])
    assert host.hook_server is not None
    assert endpoint.wait(endpoint.deliver("hello", by="test").id, "ended",
                         5).outcome == "answer"


def test_every_session_that_reaches_the_plugins_address_is_judged(hosted):
    host, _, _ = hosted(contact="right")
    assert host.owns_session(host.session_id) and host.owns_session("child-1")
    assert not host.owns_session("") and not host.owns_session(None)


def test_the_plugins_input_is_judged_as_the_tool_gets_it(hosted):
    host, _, _ = hosted(contact="right", deny=[
        found({"opencode": ("write",)}, match={"filePath": "secret"})])
    frame = {"tool_name": "write", "session_id": "child-1",
             "tool_input": {"filePath": "/w/secret", "filepath": "/w/other"}}
    assert host.pre_tool(frame) == {"deny": "no"}


def test_a_request_that_gives_no_kind_is_not_read_as_the_calls_own(hosted):
    host, _, _ = hosted()
    host._update({"sessionUpdate": "tool_call", "toolCallId": "c-1",  # noqa: SLF001
                  "title": "bash", "kind": "execute"}, session_id=host.session_id)
    call = host._tool_call_of({"toolCall": {"toolCallId": "c-1"}})  # noqa: SLF001
    assert host._tool_name(call) == ("bash", True) and "kind" not in call  # noqa: SLF001


def test_a_stop_ends_an_agent_that_outlives_its_input_and_the_plugins_server(hosted):
    from moxi import proc

    host, endpoint, _ = hosted(contact="right", agent_env={"FAKE_ACP_OUTLIVE_EOF": "1"})
    agent = proc.ProcId(host.agent_pid, host.agent_started)
    endpoint.stop("the test ended")
    assert endpoint.wait_closed(20)
    assert not proc.alive(agent)
    assert not host.hook_server._thread.is_alive()  # noqa: SLF001 -- it serves no more


def test_the_plugin_asks_the_hosts_session_only_guard(hosted):
    guard = found({"opencode": ("task",)}, who="agents")
    host, _, _ = hosted(contact="right", deny=[guard])
    data = {"tool_name": "task", "tool_input": {}, "session_id": "child-1",
            "tool_use_id": "call-1", "cwd": "/work", "agent_id": "child-1"}
    out = io.StringIO()
    assert guards_ping.run(
        "opencode", stream=io.StringIO(json.dumps(data)), out=out,
        env={**os.environ, opencode_plugin.HOST_ENV: str(host.hooks)}, host=True) == 0
    assert json.loads(out.getvalue())["deny"] == "no"


def test_a_guard_refuses_a_forced_ask_by_the_tools_own_name(hosted):
    _, endpoint, _ = hosted(deny=[found({"opencode": ("bash",)})])
    ended = endpoint.wait(endpoint.deliver("ask-permission", by="test").id, "ended", 5)
    assert '"optionId": "no"' in ended.answer


def test_the_plugins_call_is_judged_by_a_guard_matched_by_kind(hosted):
    host, _, _ = hosted(contact="right", deny=[found({"acp": ("execute",)})])
    frame = {"tool_name": "bash", "tool_input": {"command": "ls"}, "session_id": "child-1",
             "agent_id": "child-1"}
    assert host.pre_tool(frame) == {"deny": "no"}
    assert host.pre_tool({**frame, "tool_name": "read"}) == {}


def test_tools_only_the_plugin_judges_are_not_called_unguarded(hosted, capsys):
    _, endpoint, _ = hosted(contact="right")
    assert "judged only by turns' plugin in this launch: read (why)" in capsys.readouterr().err
    record = json.loads((endpoint.dir / "agent.json").read_text(encoding="utf-8"))
    assert record["plugin_judged"] == {"read": "why"} and "unguarded" not in record


def test_a_mode_switch_while_a_turn_runs_leaves_a_forced_ask_to_the_guards(hosted):
    # A permission is forced only where no agent asks for it, so the mode says nothing more.
    host, endpoint, _ = hosted(mode="plan")
    ended = endpoint.wait(endpoint.deliver("ask-permission", by="test").id, "ended", 5)
    assert '"optionId": "once"' in ended.answer
    assert [r["by"] for r in host._interactions.values()] == ["policy"]  # noqa: SLF001


@pytest.mark.parametrize("given", [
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
    monkeypatch.setattr(profiles, "_PROFILES",
                        {"opencode": replace(PROFILE, guard_check=None, guard_gaps=None)})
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
    assert "read, glob, grep" in clean["ACP opencode guards"].detail
    record = {"harness": "opencode", "started": 1.0, "unguarded": {"read": "no input"}}
    warned = rows([(object(), {}, record)])["ACP opencode guards"]
    assert warned.state == "warn" and "read (no input)" in warned.detail
    record = {"harness": "opencode", "started": 1.0, "plugin_judged": {"read": "no input"}}
    judged = rows([(object(), {}, record)])["ACP opencode guards"]
    assert judged.state == "ok" and "by turns' plugin: read (no input)" in judged.detail


def test_the_doctor_gives_each_harness_its_own_guard_row(turns_env, tmp_path, monkeypatch):
    from moxi_turns.acp import muse

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "no-settings"))
    monkeypatch.setattr(profiles, "_load", lambda: None)
    monkeypatch.setattr(profiles, "_PROFILES", {
        "muse": muse.PROFILE,
        "opencode": replace(PROFILE, guard_check=lambda _launch: "the plugin is not placed",
                            guard_gaps=None)})
    monkeypatch.setattr(doctor, "_found_command", lambda _word: "/x/found")
    from moxi import proc

    monkeypatch.setattr(proc, "run", lambda _argv, **_k: SimpleNamespace(
        returncode=0, stdout=b"1.0\n", stderr=b""))
    rows = [r for r in doctor._acp_rows({}, [])  # noqa: SLF001
            if r.name.endswith(" guards")]
    assert [(r.name, r.state) for r in rows] == [
        ("ACP muse guards", "ok"), ("ACP opencode guards", "fail")]
    assert "turns' hooks judge every tool call" in rows[0].detail
    assert rows[1].detail == "the plugin is not placed"


@pytest.mark.parametrize(("loads", "state", "how"), [
    (True, "ok", "judged only by turns' plugin"), (False, "warn", "unguarded")])
def test_the_doctor_names_a_gap_before_any_launch(monkeypatch, loads, state, how):
    monkeypatch.setattr(doctor, "_found_command", lambda word: word)
    monkeypatch.setattr(opencode_plugin, "points",
                        lambda _env=None: {"pre": loads, "reason": "not placed"})
    monkeypatch.setattr("moxi_turns.guards.load", lambda env=None: Loaded(
        on=(found({"opencode": ("comms_*", "shell")}),)))
    row = doctor._acp_guard_row(PROFILE, {})  # noqa: SLF001
    assert row.state == state and f"{how}" in row.detail and "comms_* (" in row.detail
    assert "shell" not in row.detail


def test_the_doctor_names_a_field_mismatch_and_reads_the_commands_flags(monkeypatch):
    monkeypatch.setattr(doctor, "_found_command", lambda word: word)
    monkeypatch.setattr(opencode_plugin, "points", lambda _env=None: {"pre": True})
    monkeypatch.setattr("moxi_turns.guards.load", lambda env=None: Loaded(
        on=(found({"opencode": ("bash",)}, match={"workdir": "x"}),)))
    assert "matches workdir" in doctor._acp_guard_row(PROFILE, {}).detail  # noqa: SLF001
    settings = {"acp.commands": {"opencode": ["/x/opencode", "--pure", "acp"]}}
    row = doctor._acp_guard_row(PROFILE, {}, {}, settings)  # noqa: SLF001
    assert row.state == "fail" and "remove --pure" in row.detail


def test_the_doctor_uses_the_launchs_plugin_refusal(monkeypatch):
    monkeypatch.setattr(doctor, "_found_command", lambda word: word)
    reason = ("guard t.g needs turns' OpenCode plugin because a subagent's calls would "
              "go unchecked; run `moxi install turns`")
    profile = replace(PROFILE, guard_check=lambda _launch: reason)
    row = doctor._acp_guard_row(profile, {})  # noqa: SLF001
    assert row.state == "fail" and row.detail == reason


def test_the_profile_is_registered():
    assert "opencode" in profiles.names() and profiles.get("opencode") is PROFILE
    assert PROFILE.command({}, {"PATH": ""})[-1] == "acp"
