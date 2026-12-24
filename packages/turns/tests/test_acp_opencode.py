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
from fake_opencode import debug_agents, permission_rows_2

from moxi_turns import additions, doctor, guards_ping, opencode, opencode_plugin
from moxi_turns.acp import opencode as profile_of
from moxi_turns.acp import profiles
from moxi_turns.acp.host import WORK_UPDATES, launch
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
    """`opencode agent list`, or on a 2.x `version`, which has none, `opencode
    --standalone debug agents`: each agent's built-in rules, then its own permission table
    with the launch's config merged into it as OpenCode merges objects, key by key."""

    def __init__(self, agents, *, code=0, after=None, version="1.19.5"):
        self.agents = agents
        self.code = code
        self.after = after
        self.version = version
        self.runs = []
        self.versions = []

    def __call__(self, binary, args, *, env, cwd, timeout_s=30, waiting=None):
        if list(args) == ["--version"]:
            self.versions.append((binary, timeout_s, waiting))
            if self.version is None:
                return 1, ""
            return 0, f"{self.version}\n"
        config = json.loads(env[CONFIG_ENV])
        self.runs.append((binary, list(args), config, cwd, timeout_s, waiting))
        if self.code:
            return self.code, ""
        v2 = self.version is not None and self.version.startswith("2.")
        if list(args)[-3:] != ["--standalone", "debug", "agents"] if v2 \
                else list(args)[-2:] != ["agent", "list"]:
            return 1, "the general help"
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
            own_rows = [tuple(r.values()) for r in permission_rows_2(merged)] if v2 \
                else rows_of(merged)
            rows = [*rules, *rows_of(top), *own_rows]
            if given and self.after:
                rows = self.after(rows)
            if v2:
                out.append({"id": name, "mode": mode, "hidden": False, "permissions": [
                    {"action": p, "resource": q, "effect": a} for p, q, a in rows]})
                continue
            listed = [{"permission": p, "pattern": q, "action": a} for p, q, a in rows]
            out.append(f"{name} ({mode})\n  {json.dumps(listed, indent=2)}")
        return 0, json.dumps(out) if v2 else "\n".join(out) + "\n"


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


@pytest.mark.parametrize("named", [("bash", "shell"), ("bash",), ("shell",)])
def test_on_1x_a_guard_on_either_shell_name_forces_bash_and_names_nothing_unforced(
        monkeypatch, named):
    guard = entry({"opencode": named}, match={"command": "rm"})
    for rules in (BASE, [*BASE, ("shell", "*", "allow")]):
        config, _ = made(monkeypatch, {"build": ("primary", rules, {})}, guard)
        assert config.forced == {"build": frozenset({"bash"})}
        assert not config.unforced and config.guard_warning is None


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
    assert [run[1] for run in ran.versions] == [180]
    assert [run[4] for run in ran.runs] == [110, 40]
    assert config.start_deadline - now[0] == -30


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
                     entry({"opencode": ("comms_send",)}), plugin=False)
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
              start_timeout_s: float = 30.0, agent_env=None, resume=None,
              forced=None, free=frozenset(), check=None, **fields):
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
                                 forced={"build": frozenset({"bash"})}
                                 if forced is None else forced,
                                 unforced={"read": "why"}, free=free,
                                 initialize_check=check,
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
                          server_name="moxi-test-acp", process_config=config, **fields)
        host, endpoint = launch(profile, cwd=tmp_path, instructions="the seat",
                                resume=resume)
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
        on=(found({"opencode": ("comms_*",)}),)))
    row = doctor._acp_guard_row(PROFILE, {})  # noqa: SLF001
    assert row.state == state and f"{how}" in row.detail and "comms_* (" in row.detail
    assert row.detail.endswith("turns can't tell whether these guards cover anything on "
                               "OpenCode, which may have tools turns doesn't know: "
                               "guard t.g (comms_*)")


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


# -- OpenCode's child and retry marks ----------------------------------------------------

CHILD_TITLE = "Explore the codebase"
OPTIONS = [{"optionId": "once", "name": "Allow once", "kind": "allow_once"},
           {"optionId": "always", "name": "Always allow", "kind": "allow_always"},
           {"optionId": "no", "name": "Reject", "kind": "reject_once"}]
SCHEMA = {"type": "object", "properties": {"colour": {"type": "string"}}}


def until(check, timeout_s=5.0):
    deadline = time.monotonic() + timeout_s
    while not (got := check()):
        assert time.monotonic() < deadline, "it never came"
        time.sleep(0.01)
    return got


def child_mark(parent, child="ses_child", **more):
    mark = {"id": child, "parentID": parent, "depth": 1, "title": CHILD_TITLE, **more}
    return {"opencode/child-session": {k: v for k, v in mark.items() if v is not None}}


def retry_mark(attempt, message="Rate limit exceeded"):
    return {"opencode/retry": {
        "attempt": attempt, "nextRetryAt": "2026-10-02T12:00:05.000Z",
        "error": {"type": "provider.rate-limit", "message": message, "status": 429,
                  "response": {"body": "the-response-body"}, "retryAfterMs": 5000}}}


def emit(host, update):
    host._call("test/emit", {"method": "session/update",  # noqa: SLF001 -- seam test
                             "params": {"sessionId": host.session_id, "update": update}})


def emit_request(host, number, method, params):
    host._call("test/emit", {"id": f"emitted-{number}",  # noqa: SLF001 -- seam test
                             "method": method,
                             "params": {"sessionId": host.session_id, **params}})


def chunk(text, meta=None):
    update = {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": text}}
    return update if meta is None else {**update, "_meta": meta}


def child_call(host, call="call_1", tool="read", status="pending", **more):
    """The first update of a child's call, as OpenCode sends it under the prompt's id."""
    return {"sessionUpdate": "tool_call", "toolCallId": f"ses_child:{call}",
            "title": f"{CHILD_TITLE}: {tool}", "name": tool, "kind": "read",
            "status": status, "_meta": child_mark(host.session_id), **more}


def held(hosted, **given):
    """A host whose prompt the fake agent holds until `finish`."""
    host, endpoint, _ = hosted(**given)
    delivery = endpoint.deliver("hold-me", by="test")
    until(lambda: host._pending is not None)  # noqa: SLF001
    return host, endpoint, delivery


def finish(host, endpoint, delivery, how="answer"):
    if how == "answer":
        host._call("test/finish", {})  # noqa: SLF001 -- seam test
    elif how == "cancel":
        assert host.cancel() == "sent"
    else:
        host._call("test/finish", {  # noqa: SLF001 -- seam test
            "error": {"code": -32603, "message": "the model failed"}})
    return endpoint.wait(delivery.id, "ended", 5)


def children(host):
    return {a.id: a for a in host.agents().entries}


def retry_lines(host):
    return [item for item in latest(host) if item.get("event") == "retry"]


def latest(host):
    items = {}
    for item in host.chat()["items"]:
        items[item["id"]] = item
    return list(items.values())


def answers(log, number):
    return [json.loads(line).get("result") for line in log.read_text().splitlines()
            if json.loads(line).get("id") == f"emitted-{number}"]


def opened(endpoint, count=1):
    return until(lambda: len(endpoint.interactions()) >= count and endpoint.interactions())


def test_the_marks_are_read_only_in_their_own_shape():
    mark = child_mark("ses_123")
    assert profile_of.child_of({"_meta": mark}) == ("ses_child", CHILD_TITLE, "ses_123")
    assert profile_of.agent_of({"_meta": mark}) == "ses_child"
    assert profile_of.child_of({"_meta": child_mark("ses_123", title=3)}) == (
        "ses_child", None, "ses_123")
    assert profile_of.retry_of({"_meta": retry_mark(2)}) == (2, "Rate limit exceeded")
    assert profile_of.retry_of({"_meta": {"opencode/retry": None}}) == "over"
    assert profile_of.retry_of({"_meta": {}}) is None
    assert profile_of.retry_of({"_meta": retry_mark(attempt=True)}) is None


def test_a_profile_without_the_mark_readers_has_none():
    assert profiles.test_profile(("x",)).child_of is None
    assert profiles.test_profile(("x",)).retry_of is None
    assert [p for p in profiles.names()
            if profiles.get(p).child_of or profiles.get(p).retry_of] == ["opencode"]


def test_a_marked_update_lists_its_child_as_a_running_subagent(hosted):
    host, endpoint, delivery = held(hosted)
    emit(host, child_call(host))
    child = children(host)["ses_child"]
    assert (child.kind, child.state, child.description, child.parent_id) == (
        "subagent", "running", CHILD_TITLE, None)
    assert child.busy
    deeper = child_mark("ses_child", child="ses_grandchild", title="Look closer")
    emit(host, chunk("deeper", deeper))
    assert children(host)["ses_grandchild"].parent_id == "ses_child"
    # A later mark with no title keeps the title; a call's title never replaces it.
    emit(host, chunk("more", child_mark(host.session_id, title=None)))
    emit(host, {**child_call(host, "call_2"), "title": "Something else: grep"})
    assert children(host)["ses_child"].description == CHILD_TITLE
    finish(host, endpoint, delivery)


def test_a_childs_text_is_its_own_and_not_the_answer(hosted):
    host, endpoint, delivery = held(hosted)
    late = host.late_pieces
    emit(host, chunk("main before. "))
    emit(host, chunk("child text", child_mark(host.session_id)))
    emit(host, chunk("main after."))
    ended = finish(host, endpoint, delivery)
    assert ended.answer == "main before. main after."
    texts = {item["text"]: item.get("agent_id") for item in latest(host)
             if item["kind"] == "message" and item.get("role") == "agent"}
    assert texts == {"main before. ": None, "child text": "ses_child", "main after.": None}
    assert host.late_pieces == late


def test_a_childs_updates_open_no_turn_and_are_no_late_pieces(hosted):
    host, endpoint, _ = hosted()
    ended = endpoint.wait(endpoint.deliver("hello", by="test").id, "ended", 5)
    assert ended.outcome == "answer"
    late = host.late_pieces
    emit(host, chunk("child text", child_mark(host.session_id)))
    emit(host, child_call(host))
    assert host.late_pieces == late and endpoint.ledger.open is None
    assert children(host)["ses_child"].state == "unknown"


@pytest.mark.parametrize("how", ["answer", "cancel", "error"])
def test_the_prompts_response_leaves_a_running_child_unknown(hosted, how):
    host, endpoint, delivery = held(hosted)
    emit(host, child_call(host))
    assert children(host)["ses_child"].busy
    finish(host, endpoint, delivery, how)
    child = children(host)["ses_child"]
    assert (child.state, child.final, child.busy) == ("unknown", None, False)
    idle = endpoint.deliver("next", only_if_idle=True, refuse_agents=True)
    assert endpoint.wait(idle.id, "ended", 5).outcome == "answer"


def test_a_mark_in_a_later_turn_makes_the_child_running_again(hosted):
    host, endpoint, delivery = held(hosted)
    emit(host, child_call(host))
    finish(host, endpoint, delivery)
    assert children(host)["ses_child"].state == "unknown"
    delivery = endpoint.deliver("hold-me again", by="test")
    until(lambda: host._pending is not None)  # noqa: SLF001
    emit(host, chunk("back", child_mark(host.session_id)))
    assert children(host)["ses_child"].state == "running"
    finish(host, endpoint, delivery)


def test_a_clear_forgets_a_marked_child(hosted):
    from moxi_turns.harness import CommandRequest

    host, endpoint, delivery = held(hosted)
    emit(host, child_call(host))
    finish(host, endpoint, delivery)
    host.command(CommandRequest("c1", "clear"))
    assert "ses_child" not in children(host)


@pytest.mark.parametrize("when", ["after-update", "first-sign", "after-response"])
def test_a_childs_permission_request_is_the_childs(hosted, tmp_path, when):
    log = tmp_path / "agent.jsonl"
    host, endpoint, delivery = held(hosted, agent_env={"FAKE_ACP_LOG": str(log)})
    if when == "after-update":
        emit(host, child_call(host, tool="bash", kind="execute"))
    if when == "after-response":
        finish(host, endpoint, delivery)
    emit_request(host, 1, "session/request_permission", {
        "toolCall": {"toolCallId": "ses_child:call_1", "title": "ls -la", "kind": "execute",
                     "name": "bash", "rawInput": {"command": "ls -la"},
                     "_meta": child_mark(host.session_id)},
        "options": OPTIONS})
    [record] = opened(endpoint)
    assert (record["agent_id"], record["session_id"]) == ("ses_child", host.session_id)
    assert [o["option"] for o in record["options"]] == ["once", "always", "no"]
    assert record["by"] is None
    assert children(host)["ses_child"].state == (
        "unknown" if when == "after-response" else "running")
    assert endpoint.answer_interaction(record["interaction"], {"option": "once"})
    assert until(lambda: answers(log, 1)) == [
        {"outcome": {"outcome": "selected", "optionId": "once"}}]
    if when != "after-response":
        finish(host, endpoint, delivery)


def test_a_request_without_the_mark_beside_a_running_child_is_the_main_sessions(hosted):
    host, endpoint, delivery = held(hosted)
    emit(host, child_call(host))
    emit(host, {"sessionUpdate": "tool_call", "toolCallId": "call_9", "title": "webfetch",
                "kind": "fetch", "status": "pending"})
    emit_request(host, 1, "session/request_permission", {
        "toolCall": {"toolCallId": "call_9", "title": "https://example.com",
                     "kind": "fetch"}, "options": OPTIONS})
    [record] = opened(endpoint)
    assert record["agent_id"] is None
    finish(host, endpoint, delivery)


def judged(hosted, deny, *, named=True, tool="read", kind="read"):
    """A child's request for `tool`, whose first update's title has the child's prefix:
    its interaction once it is answered or left open."""
    host, endpoint, delivery = held(hosted, deny=deny)
    update = child_call(host, tool=tool, kind=kind)
    if not named:
        update.pop("name")
    emit(host, update)
    call = {"toolCallId": "ses_child:call_1", "title": f"{CHILD_TITLE}: {tool}",
            "kind": kind, "rawInput": {}, "_meta": child_mark(host.session_id)}
    if named:
        call["name"] = tool
    emit_request(host, 1, "session/request_permission",
                 {"toolCall": call, "options": OPTIONS})
    [record] = until(lambda: list(host._interactions.values()))  # noqa: SLF001
    time.sleep(0.05)
    return host, endpoint, delivery, dict(host._interactions[record["interaction"]])  # noqa: SLF001


@pytest.mark.parametrize("named", [True, False])
def test_a_guard_on_the_tools_own_name_refuses_a_childs_request(hosted, named):
    host, endpoint, delivery, record = judged(
        hosted, [found({"opencode": ("read",)})], named=named)
    assert (record["by"], record["how"]) == ("policy", "answered")
    finish(host, endpoint, delivery)


@pytest.mark.parametrize(("who", "refused"), [("agents", True), ("main", False)])
def test_a_childs_request_is_judged_as_a_subagents_call(hosted, who, refused):
    host, endpoint, delivery, record = judged(
        hosted, [found({"opencode": ("read",)}, who=who)])
    assert (record["by"] == "policy") is refused
    if not refused:
        assert record["closed_at"] is None
        host.answer_interaction(record["interaction"], {"option": "no"})
    finish(host, endpoint, delivery)


def test_a_forced_permission_is_allowed_by_policy_only_for_the_main_agent(hosted):
    host, endpoint, delivery = held(hosted)
    emit(host, {"sessionUpdate": "tool_call", "toolCallId": "call_1", "title": "bash",
                "kind": "execute", "status": "pending"})
    emit_request(host, 1, "session/request_permission", {
        "toolCall": {"toolCallId": "call_1", "title": "ls", "kind": "execute",
                     "rawInput": {"command": "ls"}}, "options": OPTIONS})
    until(lambda: [r for r in host._interactions.values()  # noqa: SLF001
                   if r["by"] == "policy"])
    emit(host, child_call(host, call="call_2", tool="bash", kind="execute"))
    emit_request(host, 2, "session/request_permission", {
        "toolCall": {"toolCallId": "ses_child:call_2", "title": "ls", "kind": "execute",
                     "name": "bash", "rawInput": {"command": "ls"},
                     "_meta": child_mark(host.session_id)}, "options": OPTIONS})
    [record] = opened(endpoint)
    assert record["agent_id"] == "ses_child" and record["by"] is None
    host.answer_interaction(record["interaction"], {"option": "no"})
    finish(host, endpoint, delivery)


@pytest.mark.parametrize(("call", "agent"), [
    ("ses_child:call_q", "ses_child"), ("ses_child:call_unknown", None), (None, None),
    ("ended", None)])
def test_a_childs_question_goes_under_the_child_by_its_call(hosted, call, agent):
    host, endpoint, delivery = held(hosted)
    emit(host, child_call(host, call="call_q", tool="question"))
    if call == "ended":
        emit(host, {"sessionUpdate": "tool_call_update", "toolCallId": "ses_child:call_q",
                    "status": "completed", "_meta": child_mark(host.session_id)})
        call = "ses_child:call_q"
    params = {"mode": "form", "message": f"{CHILD_TITLE}: Which colour?",
              "requestedSchema": SCHEMA}
    if call is not None:
        params["toolCallId"] = call
    emit_request(host, 1, "elicitation/create", params)
    [record] = opened(endpoint)
    assert record["agent_id"] == agent and record["session_id"] == host.session_id
    host.answer_interaction(record["interaction"], {"action": "decline"})
    finish(host, endpoint, delivery)


# -- the retry line


def test_a_retry_shows_one_line_that_changes_until_it_is_over(hosted):
    host, endpoint, delivery = held(hosted)
    emit(host, {"sessionUpdate": "session_info_update", "_meta": retry_mark(1)})
    [line] = retry_lines(host)
    assert (line["kind"], line["state"], line["turn_id"], line.get("agent_id")) == (
        "moxi", "retrying", host._turn_id, None)  # noqa: SLF001
    assert line["text"] == ("OpenCode is retrying a failed request (attempt 1): "
                            "Rate limit exceeded")
    emit(host, {"sessionUpdate": "session_info_update", "_meta": retry_mark(2)})
    [again] = retry_lines(host)
    assert again["id"] == line["id"] and again["state"] == "retrying"
    assert "(attempt 2)" in again["text"]
    emit(host, {"sessionUpdate": "session_info_update", "_meta": {"opencode/retry": None}})
    [over] = retry_lines(host)
    assert (over["id"], over["state"], over["text"]) == (
        line["id"], "retried",
        "OpenCode retried a failed request (attempt 2): Rate limit exceeded")
    # A second step counts from 1 again: a new line.
    emit(host, {"sessionUpdate": "session_info_update", "_meta": retry_mark(1)})
    assert [one["state"] for one in retry_lines(host)] == ["retried", "retrying"]
    emit(host, chunk("done"))
    assert finish(host, endpoint, delivery).outcome == "answer"
    assert "the-response-body" not in json.dumps(host.chat())


@pytest.mark.parametrize("how", ["answer", "cancel", "error"])
def test_a_retry_open_when_the_response_comes_is_ended(hosted, how):
    host, endpoint, delivery = held(hosted)
    emit(host, {"sessionUpdate": "session_info_update", "_meta": retry_mark(2)})
    turn_id = host._turn_id  # noqa: SLF001
    finish(host, endpoint, delivery, how)
    [line] = retry_lines(host)
    assert (line["state"], line["turn_id"], line["text"]) == (
        "ended", turn_id, "OpenCode was retrying a failed request (attempt 2) when the "
                          "turn ended: Rate limit exceeded")


def test_a_childs_retry_is_its_own_line(hosted):
    host, endpoint, delivery = held(hosted)
    emit(host, {"sessionUpdate": "session_info_update", "_meta": retry_mark(1)})
    emit(host, {"sessionUpdate": "session_info_update",
                "_meta": {**retry_mark(3), **child_mark(host.session_id)}})
    emit(host, {"sessionUpdate": "session_info_update",
                "_meta": {"opencode/retry": None, **child_mark(host.session_id)}})
    lines = retry_lines(host)
    assert [(one.get("agent_id"), one["state"]) for one in lines] == [
        (None, "retrying"), ("ses_child", "retried")]
    assert "ses_child" in children(host)
    finish(host, endpoint, delivery)


def test_a_retry_message_is_cut_to_its_first_line(hosted):
    host, endpoint, delivery = held(hosted)
    emit(host, {"sessionUpdate": "session_info_update",
                "_meta": retry_mark(1, "first line\nsecond line")})
    emit(host, {"sessionUpdate": "session_info_update",
                "_meta": {**retry_mark(1, "x" * 500), **child_mark(host.session_id)}})
    short, long = retry_lines(host)
    assert short["text"].endswith(": first line")
    assert long["text"].endswith(": " + "x" * 200)
    finish(host, endpoint, delivery)


BAD_MARKS = [None, "a string", ["a", "list"], {}, {"title": CHILD_TITLE},
             {"id": "ses_child"}, {"parentID": "P"}, {"id": 3, "parentID": "P"},
             {"id": "", "parentID": "P"}, {"id": "ses_child", "parentID": 7},
             {"id": "ses_child", "parentID": ""}]


@pytest.mark.parametrize("meta", [None, "a string", ["a"], *(
    {"opencode/child-session": mark} for mark in BAD_MARKS)])
def test_a_child_mark_of_another_shape_is_no_mark(hosted, meta):
    host, endpoint, delivery = held(hosted)
    update = chunk("main text")
    if meta is not None:
        update["_meta"] = meta
    emit(host, update)
    call = {"toolCallId": "call_1", "title": "ls", "kind": "execute",
            "rawInput": {"command": "ls"}}
    if meta is not None:
        call["_meta"] = meta
    emit_request(host, 1, "session/request_permission", {"toolCall": call,
                                                          "options": OPTIONS})
    [record] = opened(endpoint)
    assert record["agent_id"] is None and children(host) == {}
    host.answer_interaction(record["interaction"], {"option": "no"})
    assert finish(host, endpoint, delivery).answer == "main text"


def test_a_child_mark_naming_the_session_itself_is_no_mark(hosted):
    host, endpoint, delivery = held(hosted)
    emit(host, chunk("mine", child_mark("ses_parent", child=host.session_id)))
    assert children(host) == {}
    assert finish(host, endpoint, delivery).answer == "mine"


BAD_RETRIES = ["a string", ["a"], {}, {"attempt": 1}, {"attempt": "1", "error": {
    "message": "m"}}, {"attempt": True, "error": {"message": "m"}},
    {"attempt": 0, "error": {"message": "m"}}, {"attempt": 1.5, "error": {"message": "m"}},
    {"attempt": 1, "error": "m"}, {"attempt": 1, "error": {"message": ""}},
    {"attempt": 1, "error": {"message": 5}}, {"attempt": 1, "error": {}}]


@pytest.mark.parametrize("mark", ["missing", None, *BAD_RETRIES])
def test_a_retry_mark_of_another_shape_shows_nothing(hosted, mark):
    host, endpoint, delivery = held(hosted)
    meta = {} if mark == "missing" else {"opencode/retry": mark}
    emit(host, {"sessionUpdate": "session_info_update", "_meta": meta})
    assert retry_lines(host) == []
    emit(host, chunk("done"))
    assert finish(host, endpoint, delivery).outcome == "answer"


def test_a_retry_mark_is_not_the_agent_acting_on_the_prompt(hosted):
    host, endpoint, delivery = held(hosted)
    emit(host, {"sessionUpdate": "session_info_update", "_meta": retry_mark(1)})
    assert finish(host, endpoint, delivery).KIND == "lost"
    assert [line["state"] for line in retry_lines(host)] == ["ended"]


@pytest.mark.parametrize("mark", BAD_RETRIES)
def test_a_retry_mark_of_another_shape_leaves_an_open_line(hosted, mark):
    host, endpoint, delivery = held(hosted)
    emit(host, {"sessionUpdate": "session_info_update", "_meta": retry_mark(1)})
    emit(host, {"sessionUpdate": "session_info_update", "_meta": {"opencode/retry": mark}})
    [line] = retry_lines(host)
    assert line["state"] == "retrying"
    finish(host, endpoint, delivery)


def test_a_retry_mark_with_no_prompt_running_shows_nothing(hosted):
    host, endpoint, _ = hosted()
    endpoint.wait(endpoint.deliver("hello", by="test").id, "ended", 5)
    emit(host, {"sessionUpdate": "session_info_update", "_meta": retry_mark(1)})
    assert retry_lines(host) == [] and endpoint.ledger.open is None


def test_a_replay_lists_no_child_and_shows_no_retry(hosted):
    from moxi_turns.acp.profiles import Sessions

    updates = [chunk("replayed", child_mark("ses_123")),
               {"sessionUpdate": "session_info_update",
                "_meta": {**retry_mark(1), **child_mark("ses_123")}}]
    host, endpoint, _ = hosted(resume="saved-2", agent_env={
        "FAKE_ACP_REPLAY_UPDATES": json.dumps(updates)},
        sessions=Sessions(resume=False, load=True, close=True))
    assert [item["text"] for item in latest(host)] == ["replayed"]
    assert children(host) == {} and retry_lines(host) == []
    # A replay while a prompt runs reads neither mark either.
    delivery = endpoint.deliver("hold-me", by="test")
    until(lambda: host._pending is not None)  # noqa: SLF001
    host._replaying = True  # noqa: SLF001 -- seam test
    for update in updates:
        host._update(update, session_id=host.session_id)  # noqa: SLF001
    host._replaying = False  # noqa: SLF001
    assert children(host) == {} and retry_lines(host) == []
    finish(host, endpoint, delivery)


# -- OpenCode 2's ways, by the version `initialize` reports


V2 = {"FAKE_ACP_AGENT_VERSION": json.dumps("2.4.5")}
WORK = {
    "agent_message_chunk": chunk("on its own"),
    "agent_thought_chunk": {"sessionUpdate": "agent_thought_chunk",
                            "content": {"type": "text", "text": "thinking"}},
    "plan": {"sessionUpdate": "plan", "entries": []},
    "tool_call": {"sessionUpdate": "tool_call", "toolCallId": "call_ROOT_1", "title": "bash",
                  "kind": "execute", "status": "pending"},
}
#: The main agent's call that starts a subagent, frame by frame, as OpenCode 2.4.5 sent it.
SUBAGENT_FRAMES = [
    {"sessionUpdate": "tool_call", "toolCallId": "call_ROOT_0", "name": "subagent",
     "title": "subagent", "kind": "think", "status": "pending", "locations": [],
     "rawInput": {}},
    {"sessionUpdate": "tool_call_update", "toolCallId": "call_ROOT_0",
     "status": "in_progress", "kind": "think", "title": "subagent",
     "rawInput": {"agent": "general", "description": "Look around", "prompt": "Look."}},
    {"sessionUpdate": "tool_call_update", "toolCallId": "call_ROOT_0", "status": "completed",
     "content": [{"type": "content", "content": {"type": "text", "text": "started"}}],
     "rawOutput": {"metadata": {"sessionID": "ses_CHILD", "status": "running",
                                "truncated": False}}},
]


def version_env(version):
    return {"FAKE_ACP_AGENT_VERSION": json.dumps(version)}


def own(host, update):
    """`update` as it arrives at the host from the agent, with no process between, for a
    test that sets the time the last turn closed."""
    host._update(update, session_id=host.session_id)  # noqa: SLF001 -- seam test


def tool_items(host):
    return {item["id"]: item for item in latest(host) if item["kind"] == "tool"}


def question(host, number, message, **more):
    emit_request(host, number, "elicitation/create",
                 {"mode": "form", "message": message, "requestedSchema": SCHEMA, **more})


@pytest.mark.parametrize(("version", "v2"), [
    ("2.4.5", True), ("2.0.0", True), ("2.0.0-beta.1", True), ("2.11.3+build.7", True),
    ("2.4", True), ("1.19.5", False), ("3.0.0", False), ("20.1.0", False), ("2", False),
    ("v2.4.5", False), (" 2.4.5", False), ("2.x", False), ("", False), (None, False),
    (2, False), (2.4, False)])
def test_only_a_2x_version_changes_the_profiles_fields(version, v2):
    info = {"name": "OpenCode"} if version is None else {"name": "OpenCode", "version": version}
    changed = profile_of.agent_fields(info)
    assert bool(changed) is v2
    if v2:
        assert changed == {"self_start": True, "cancel_spares_own_work": True,
                           "late_grace_ms": 500, "child_started": profile_of.child_started,
                           "children_told_in_prompt": True, "plugin_mark_late": True}


def test_the_profile_as_shipped_keeps_its_tested_ways():
    assert PROFILE.tested == "1.19.5"
    assert (PROFILE.self_start, PROFILE.cancel_spares_own_work, PROFILE.late_grace_ms,
            PROFILE.child_started, PROFILE.children_told_in_prompt) == \
        (False, False, 2000, None, False)
    assert PROFILE.agent_fields is profile_of.agent_fields
    assert [p for p in profiles.names() if profiles.get(p).agent_fields] == ["opencode"]


def test_v2_settles_its_ways_at_start_and_offers_turn_end(hosted):
    host, _endpoint, _ = hosted(agent_env=V2)
    assert host.agent_info["version"] == "2.4.5"
    assert (host.profile.self_start, host.profile.late_grace_ms,
            host.profile.children_told_in_prompt) == (True, 500, True)
    assert "turn-end" in host.can


def test_every_kind_of_work_is_one_the_v2_tests_open_a_turn_with():
    assert set(WORK) == WORK_UPDATES


@pytest.mark.parametrize("kind", sorted(WORK))
def test_v2_work_with_no_prompt_in_flight_opens_a_turn(hosted, kind):
    host, endpoint, _ = hosted(agent_env=V2)
    emit(host, WORK[kind])
    turn = until(lambda: endpoint.ledger.open)
    assert host.chat()["turn_self_started"] is True
    assert host.release(turn.turn_id)
    assert endpoint.ledger.open is None


@pytest.mark.parametrize("what", ["metadata", "tool_call_update", "child_update",
                                  "child_permission", "child_question"])
def test_v2_what_is_not_the_main_agents_work_opens_no_turn(hosted, what):
    host, endpoint, delivery = held(hosted, agent_env=V2)
    emit(host, chunk("child text", child_mark(host.session_id, title="Look around")))
    finish(host, endpoint, delivery)
    host._last_closed_at = time.monotonic() - 1  # noqa: SLF001 -- long past the grace
    if what == "metadata":
        for update in ({"sessionUpdate": "available_commands_update", "availableCommands": []},
                       {"sessionUpdate": "usage_update", "used": 5, "size": 1000},
                       {"sessionUpdate": "session_info_update", "title": "A title"},
                       {"sessionUpdate": "current_mode_update", "currentModeId": "build"}):
            emit(host, update)
    elif what == "tool_call_update":
        emit(host, {"sessionUpdate": "tool_call_update", "toolCallId": "call_ROOT_5",
                    "status": "in_progress"})
    elif what == "child_update":
        emit(host, chunk("more child text", child_mark(host.session_id, title="Look around")))
        emit(host, child_call(host))
    elif what == "child_permission":
        emit_request(host, 1, "session/request_permission", {
            "toolCall": {"toolCallId": "ses_child:call_1", "title": "ls", "kind": "execute",
                         "name": "bash", "rawInput": {"command": "ls"},
                         "_meta": child_mark(host.session_id)}, "options": OPTIONS})
    else:
        question(host, 1, "Look around: Questions")
    if what.startswith("child_"):
        assert children(host)["ses_child"].state == "unknown"
    if what in ("child_permission", "child_question"):
        [record] = opened(endpoint)
        assert (record["agent_id"], record["turn_id"]) == ("ses_child", None)
        answer = {"option": "no"} if what == "child_permission" else {"action": "decline"}
        assert endpoint.answer_interaction(record["interaction"], answer)
    assert endpoint.ledger.open is None and host._turn_id is None  # noqa: SLF001


@pytest.mark.parametrize("how", ["answer", "cancel"])
def test_v2_work_right_after_a_response_opens_its_turn_past_the_grace(hosted, how):
    host, endpoint, delivery = held(hosted, agent_env=V2)
    emit(host, chunk("answered."))
    ended = finish(host, endpoint, delivery, how)
    assert ended.outcome == ("answer" if how == "answer" else "aborted")
    # The agent goes on at once: what comes inside the grace opens no turn.
    host._last_closed_at = time.monotonic()  # noqa: SLF001 -- it closed just now
    own(host, chunk("late. "))
    host._last_closed_at = time.monotonic() - 0.4  # noqa: SLF001 -- still inside it
    own(host, {"sessionUpdate": "tool_call", "toolCallId": "call_ROOT_7", "title": "bash",
               "kind": "execute", "status": "pending"})
    assert endpoint.ledger.open is None and host.late_pieces == 0
    # Its first piece past the grace opens the turn.
    host._last_closed_at = time.monotonic() - 0.6  # noqa: SLF001 -- just past it
    own(host, chunk("own."))
    turn = endpoint.ledger.open
    assert turn is not None and turn.turn_id == host._turn_id  # noqa: SLF001
    turns = {item.get("text") or item["id"]: item.get("turn_id") for item in latest(host)
             if item["kind"] in ("message", "tool") and item.get("role") != "user"}
    assert turns == {"answered.": ended.turn_id, "late. ": None,
                     f"tool:{host.session_id}:call_ROOT_7": None, "own.": turn.turn_id}
    assert host.release(turn.turn_id)


def test_v2_a_turn_the_agent_began_takes_cancel_and_stays_open_until_release(
        hosted, tmp_path):
    log = tmp_path / "agent.jsonl"
    host, endpoint, _ = hosted(agent_env={**V2, "FAKE_ACP_LOG": str(log)})
    emit(host, chunk("on its own"))
    turn = until(lambda: endpoint.ledger.open)
    assert host.cancel() == "sent"
    until(lambda: any(json.loads(line).get("method") == "session/cancel"
                      for line in log.read_text().splitlines()))
    assert endpoint.ledger.open is not None
    assert endpoint.ledger.open.turn_id == turn.turn_id
    # Nothing is closed: Cancel is sent as for any turn, and the chat says the work goes on.
    sent = [json.loads(line).get("method") for line in log.read_text().splitlines()]
    assert "session/close" not in sent and "session/resume" not in sent
    [line] = goes_on(host)
    assert line["turn_id"] == turn.turn_id
    idle = endpoint.deliver("first", only_if_idle=True)
    assert endpoint.wait(idle.id, "ended", 5).reason == "busy-turn"
    waiting = endpoint.deliver("second", by="test")
    time.sleep(0.05)
    assert endpoint.ledger.open.turn_id == turn.turn_id
    assert host.release(turn.turn_id)
    assert endpoint.wait(waiting.id, "ended", 5).answer == "answer:second"
    idle = endpoint.deliver("third", only_if_idle=True)
    assert endpoint.wait(idle.id, "ended", 5).answer == "answer:third"


def goes_on(host):
    """The chat's lines that say a cancelled turn's own work may go on."""
    return [item for item in latest(host) if item.get("event") == "goes-on"]


def moxi_events(host):
    return [item["event"] for item in latest(host) if item["kind"] == "moxi"]


def test_v2_the_first_cancel_of_a_turn_the_agent_began_says_its_work_goes_on(hosted):
    host, endpoint, _ = hosted(agent_env=V2)
    emit(host, chunk("on its own"))
    turn = until(lambda: endpoint.ledger.open)
    assert host.cancel() == "sent"
    [line] = goes_on(host)
    assert line["text"] == "OpenCode's own work may go on after Cancel; Release ends this turn"
    assert (line["turn_id"], line["session_id"]) == (turn.turn_id, host.session_id)
    assert moxi_events(host) == ["cancel", "goes-on"]
    # A second Cancel of the same turn is sent, and says it once only.
    assert host.cancel() == "sent"
    assert moxi_events(host) == ["cancel", "goes-on", "cancel"]
    assert host.release(turn.turn_id)
    # The next turn the agent begins says it again at its own first Cancel.
    host._last_closed_at = time.monotonic() - 1  # noqa: SLF001 -- past the grace
    emit(host, chunk("again on its own"))
    second = until(lambda: endpoint.ledger.open)
    assert second.turn_id != turn.turn_id
    assert host.cancel() == "sent"
    assert [one["turn_id"] for one in goes_on(host)] == [turn.turn_id, second.turn_id]
    assert host.release(second.turn_id)


def test_v2_a_turn_a_prompt_began_is_cancelled_with_no_such_line(hosted):
    host, endpoint, delivery = held(hosted, agent_env=V2)
    assert host.cancel() == "sent"
    assert endpoint.wait(delivery.id, "ended", 5).outcome == "aborted"
    assert moxi_events(host) == ["cancel"]


@pytest.mark.parametrize("version", ["1.19.5", None])
def test_a_turn_the_agent_began_on_another_version_says_nothing_more(hosted, version):
    # A profile whose agent begins work of its own, on an OpenCode that isn't 2.x.
    host, endpoint, _ = hosted(agent_env=version_env(version), self_start=True)
    assert not host.profile.cancel_spares_own_work
    emit(host, chunk("on its own"))
    turn = until(lambda: endpoint.ledger.open)
    assert host.cancel() == "sent"
    assert moxi_events(host) == ["cancel"]
    assert host.release(turn.turn_id)


def test_no_other_profile_says_its_work_goes_on_after_cancel():
    assert [name for name in profiles.names()
            if profiles.get(name).cancel_spares_own_work] == []
    assert profiles.test_profile(("agent",)).cancel_spares_own_work is False


@pytest.mark.parametrize("how", ["answer", "cancel", "error", "release"])
def test_v2_a_subagents_open_call_is_settled_with_it(hosted, how):
    host, endpoint, delivery = held(hosted, agent_env=V2)
    if how == "release":
        finish(host, endpoint, delivery)
        host._last_closed_at = time.monotonic() - 1  # noqa: SLF001 -- past the grace
        emit(host, chunk("on its own"))
        turn = until(lambda: endpoint.ledger.open)
    emit(host, child_call(host))
    emit(host, {"sessionUpdate": "tool_call", "toolCallId": "call_ROOT_2", "title": "bash",
                "kind": "execute", "status": "in_progress"})
    assert children(host)["ses_child"].state == "running"
    if how == "release":
        assert host.release(turn.turn_id)
    else:
        finish(host, endpoint, delivery, how)
    assert children(host)["ses_child"].state == "unknown"
    items = tool_items(host)
    assert items[f"tool:{host.session_id}:ses_child:call_1"]["status"] == "unknown"
    assert items[f"tool:{host.session_id}:call_ROOT_2"]["status"] == "in_progress"
    # A later update for the settled call changes its item again.
    emit(host, {"sessionUpdate": "tool_call_update", "toolCallId": "ses_child:call_1",
                "status": "completed", "_meta": child_mark(host.session_id)})
    assert tool_items(host)[f"tool:{host.session_id}:ses_child:call_1"]["status"] == \
        "completed"
    assert endpoint.ledger.open is None


def settled(hosted, **given):
    """A 2.x host with a subagent's `bash` call the prompt's response settled."""
    host, endpoint, delivery = held(hosted, agent_env=V2, **given)
    emit(host, child_call(host, tool="bash", kind="execute"))
    finish(host, endpoint, delivery)
    assert tool_items(host)[f"tool:{host.session_id}:ses_child:call_1"]["status"] == "unknown"
    return host, endpoint


def ask_unmarked(host, number, call="ses_child:call_1"):
    """A permission request for a subagent's `bash` call that carries no child mark."""
    emit_request(host, number, "session/request_permission", {
        "toolCall": {"toolCallId": call, "title": "ls", "kind": "execute", "name": "bash",
                     "rawInput": {"command": "ls"}}, "options": OPTIONS})


def test_v2_a_settled_calls_unmarked_requests_are_still_the_subagents(hosted):
    host, endpoint = settled(hosted)
    ask_unmarked(host, 1)
    [record] = opened(endpoint)
    # The main agent's `bash` is allowed once by policy; this one waits for the person.
    assert (record["agent_id"], record["by"]) == ("ses_child", None)
    host.answer_interaction(record["interaction"], {"option": "no"})
    question(host, 2, "Which colour?", toolCallId="ses_child:call_1")
    [record] = opened(endpoint)
    assert record["agent_id"] == "ses_child"
    host.answer_interaction(record["interaction"], {"action": "decline"})
    assert endpoint.ledger.open is None


@pytest.mark.parametrize(("who", "refused"), [("agents", True), ("main", False)])
def test_v2_a_settled_calls_unmarked_request_is_judged_as_the_subagents(
        hosted, who, refused):
    host, endpoint = settled(hosted, deny=[found({"opencode": ("bash",)}, who=who)])
    ask_unmarked(host, 1)
    [record] = until(lambda: list(host._interactions.values()))  # noqa: SLF001
    if refused:
        until(lambda: host._interactions[record["interaction"]]["closed_at"])  # noqa: SLF001
    else:
        time.sleep(0.05)
    record = dict(host._interactions[record["interaction"]])  # noqa: SLF001
    assert record["agent_id"] == "ses_child"
    assert (record["by"], record["how"]) == (
        ("policy", "answered") if refused else (None, None))


def test_v2_the_settled_calls_kept_are_bounded_and_go_when_a_call_ends(hosted, monkeypatch):
    monkeypatch.setattr("moxi_turns.acp.host.SETTLED_CALLS_KEPT", 3)
    host, endpoint, _ = hosted(agent_env=V2)
    for n in range(5):
        delivery = endpoint.deliver("hold-me", by="test")
        until(lambda: host._pending is not None)  # noqa: SLF001
        emit(host, child_call(host, call=f"call_{n}"))
        finish(host, endpoint, delivery)
    assert list(host._settled_calls) == [  # noqa: SLF001
        f"ses_child:call_{n}" for n in (2, 3, 4)]
    assert host._child_calls == {}  # noqa: SLF001
    emit(host, {"sessionUpdate": "tool_call_update", "toolCallId": "ses_child:call_3",
                "status": "completed", "_meta": child_mark(host.session_id)})
    assert list(host._settled_calls) == ["ses_child:call_2", "ses_child:call_4"]  # noqa: SLF001


def test_v2_release_ends_an_open_retry_line(hosted):
    host, endpoint, _ = hosted(agent_env=V2)
    emit(host, chunk("on its own"))
    turn = until(lambda: endpoint.ledger.open)
    emit(host, {"sessionUpdate": "session_info_update", "_meta": retry_mark(1)})
    assert [line["state"] for line in retry_lines(host)] == ["retrying"]
    assert host.release(turn.turn_id)
    assert [line["state"] for line in retry_lines(host)] == ["ended"]


def test_v2_a_subagent_that_sent_nothing_is_listed_from_the_call_that_starts_it(hosted):
    host, endpoint, delivery = held(hosted, agent_env=V2)
    for frame in SUBAGENT_FRAMES[:2]:
        emit(host, frame)
    assert children(host) == {}
    emit(host, SUBAGENT_FRAMES[2])
    child = children(host)["ses_CHILD"]
    assert (child.kind, child.state, child.description, child.parent_id, child.busy) == (
        "subagent", "running", "Look around", None, True)
    finish(host, endpoint, delivery)
    child = children(host)["ses_CHILD"]
    assert (child.state, child.final, child.busy) == ("unknown", None, False)


@pytest.mark.parametrize("case", ["failed", "no-id", "id-elsewhere", "childs-call",
                                  "replay", "session-itself"])
def test_v2_a_subagent_call_that_names_no_new_subagent_lists_none(hosted, case):
    host, endpoint, delivery = held(hosted, agent_env=V2)
    frames = copy_frames()
    if case == "failed":
        frames[2]["status"] = "failed"
    elif case == "no-id":
        frames[2]["rawOutput"] = {"metadata": {"status": "running"}}
    elif case == "id-elsewhere":
        frames[2]["rawOutput"] = {"sessionID": "ses_CHILD"}
    elif case == "childs-call":
        for frame in frames:
            frame["_meta"] = child_mark(host.session_id)
    elif case == "session-itself":
        frames[2]["rawOutput"]["metadata"]["sessionID"] = host.session_id
    if case == "replay":
        host._replaying = True  # noqa: SLF001 -- seam test
        for frame in frames:
            own(host, frame)
        host._replaying = False  # noqa: SLF001
    else:
        for frame in frames:
            emit(host, frame)
    assert "ses_CHILD" not in children(host)
    assert host.session_id not in children(host)
    finish(host, endpoint, delivery)


def copy_frames():
    return json.loads(json.dumps(SUBAGENT_FRAMES))


def test_v2_a_subagent_already_listed_keeps_its_title_and_parent(hosted):
    host, endpoint, delivery = held(hosted, agent_env=V2)
    emit(host, chunk("deeper", child_mark("ses_other", child="ses_CHILD", title="Earlier")))
    for frame in SUBAGENT_FRAMES:
        emit(host, frame)
    child = children(host)["ses_CHILD"]
    assert (child.state, child.description, child.parent_id) == (
        "running", "Earlier", "ses_other")
    finish(host, endpoint, delivery)


@pytest.mark.parametrize(("titles", "message", "placed"), [
    (["Look around"], "Look around: Questions", "ses_a"),
    (["Look around", "Other"], "Look around: Questions", "ses_a"),
    (["Look: around"], "Look: around: Questions", "ses_a"),
    ([], "Look around: Questions", None),
    (["Look around", "Look around"], "Look around: Questions", None),
    (["Look", "Look: around"], "Look: around: Questions", None),
    (["Look around"], "Look around asks", None),
    (["Look around"], "look around: Questions", None),
    (["Look"], "Look around: Questions", None),
])
def test_v2_a_question_naming_no_call_is_placed_by_its_title(hosted, titles, message, placed):
    host, endpoint, delivery = held(hosted, agent_env=V2)
    for child, title in zip(("ses_a", "ses_b"), titles):
        emit(host, chunk("x", child_mark(host.session_id, child=child, title=title)))
    finish(host, endpoint, delivery)
    question(host, 1, message)
    [record] = opened(endpoint)
    assert (record["agent_id"], record["session_id"], record["turn_id"]) == (
        placed, host.session_id, None)
    assert endpoint.ledger.open is None
    assert endpoint.answer_interaction(record["interaction"], {"action": "decline"})


def test_v2_a_question_with_its_call_is_placed_by_the_call(hosted):
    host, endpoint, delivery = held(hosted, agent_env=V2)
    emit(host, child_call(host, call="call_q", tool="question"))
    emit(host, chunk("x", child_mark(host.session_id, child="ses_a", title=CHILD_TITLE)))
    question(host, 1, f"{CHILD_TITLE}: Which colour?", toolCallId="ses_child:call_q")
    [record] = opened(endpoint)
    assert record["agent_id"] == "ses_child"
    assert endpoint.answer_interaction(record["interaction"], {"action": "decline"})
    finish(host, endpoint, delivery)


@pytest.mark.parametrize("who", ["agents", "main"])
@pytest.mark.parametrize("message", ["Look around: Questions", "Questions"])
def test_v2_a_question_placed_by_its_title_is_judged_as_the_main_agents(
        hosted, who, message):
    host, endpoint, delivery = held(
        hosted, agent_env=V2, question_tool="question",
        deny=[found({"opencode": ("question",)}, who=who, step="ask")])
    emit(host, chunk("x", child_mark(host.session_id, title="Look around")))
    finish(host, endpoint, delivery)
    question(host, 1, message)
    [record] = until(lambda: list(host._interactions.values()))  # noqa: SLF001
    if who == "main":
        until(lambda: host._interactions[record["interaction"]]["closed_at"])  # noqa: SLF001
    else:
        time.sleep(0.05)
    record = dict(host._interactions[record["interaction"]])  # noqa: SLF001
    assert record["agent_id"] == ("ses_child" if ": " in message else None)
    assert (record["by"], record["how"]) == (
        ("policy", "answered") if who == "main" else (None, None))


# -- any other version keeps the tested ways


@pytest.mark.parametrize("version", ["1.19.5", None, "two", 2, "3.0.0"])
def test_any_other_version_keeps_the_tested_ways(hosted, version):
    host, endpoint, delivery = held(hosted, agent_env=version_env(version))
    assert (host.profile.self_start, host.profile.late_grace_ms, host.profile.child_started,
            host.profile.children_told_in_prompt) == (False, 2000, None, False)
    assert "turn-end" not in host.can
    for frame in SUBAGENT_FRAMES:
        emit(host, frame)
    emit(host, chunk("x", child_mark(host.session_id, title="Look around")))
    emit(host, child_call(host))
    finish(host, endpoint, delivery)
    assert "ses_CHILD" not in children(host)
    assert tool_items(host)[f"tool:{host.session_id}:ses_child:call_1"]["status"] == "pending"
    question(host, 1, "Look around: Questions")
    [record] = opened(endpoint)
    assert record["agent_id"] is None
    assert endpoint.answer_interaction(record["interaction"], {"action": "decline"})
    # Work inside the old grace is no late piece; past it, a late piece opens nothing.
    late = host.late_pieces
    host._last_closed_at = time.monotonic() - 0.6  # noqa: SLF001
    for update in WORK.values():
        own(host, update)
    assert host.late_pieces == late and endpoint.ledger.open is None
    host._last_closed_at = time.monotonic() - 2.5  # noqa: SLF001
    own(host, chunk("later"))
    assert host.late_pieces == late + 1 and endpoint.ledger.open is None
    assert host.chat()["turn_self_started"] is False


# -- one tool with two names, and guards on OpenCode 2


V1_VERSION = "1.19.5"
V2_VERSION = "2.4.5"
RM_GUARD = {"command": r"\brm\b"}


def shell_rules(version, *more):
    """An agent's rules with the shell permission under the name `version` asks by."""
    return [*BASE, ("shell" if version == V2_VERSION else "bash", "*", "allow"), *more]


def methods(log):
    return [json.loads(line).get("method")
            for line in log.read_text(encoding="utf-8").splitlines()]


@pytest.mark.parametrize("version", [V1_VERSION, V2_VERSION])
@pytest.mark.parametrize("named", ["bash", "shell"])
def test_a_guard_on_either_shell_name_forces_the_permission_the_running_version_asks_by(
        monkeypatch, version, named):
    asked = "shell" if version == V2_VERSION else "bash"
    config, ran = made(monkeypatch, {"build": ("primary", shell_rules(version), {})},
                       entry({"opencode": (named,)}, match=RM_GUARD), version=version)
    assert [run[1] for run in ran.runs] == [
        ["--standalone", "debug", "agents"] if version == V2_VERSION else ["agent", "list"]] * 2
    assert config.forced == {"build": frozenset({asked})}
    assert list(permission(config)[asked].items()) == [("*", "ask")]
    assert not config.unforced and config.guard_warning is None
    assert [run[0] for run in ran.versions] == ["/bin/opencode"]
    for tool in ("bash", "shell"):
        assert profile_of.policy_allows(config, tool, "execute")
    assert not profile_of.policy_allows(config, "shell", "other")


@pytest.mark.parametrize("named", [("bash",), ("shell",), ("task",), ("subagent",)])
def test_without_the_plugin_a_guard_on_either_name_of_a_tool_is_refused(monkeypatch, named):
    for version in (V1_VERSION, V2_VERSION):
        with pytest.raises(ValueError) as caught:
            made(monkeypatch, {"build": ("primary", shell_rules(version), {})},
                 entry({"opencode": named}), plugin=False, version=version)
        assert str(caught.value).startswith(
            "guard t.g needs turns' OpenCode plugin because a subagent's calls would go "
            "unchecked; ")


def test_the_doctor_refuses_a_guard_on_shell_alone_without_the_plugin(monkeypatch):
    monkeypatch.setattr(doctor, "_found_command", lambda word: word)
    monkeypatch.setattr(opencode_plugin, "points",
                        lambda _env=None: {"pre": False, "reason": "not placed"})
    monkeypatch.setattr("moxi_turns.guards.load", lambda env=None: Loaded(
        on=(found({"opencode": ("shell",)}),)))
    row = doctor._acp_guard_row(PROFILE, {})  # noqa: SLF001
    assert row.state == "fail" and "guard t.g needs turns' OpenCode plugin" in row.detail


def test_a_guard_on_a_tool_turns_does_not_know_is_named_at_launch_in_one_line(monkeypatch):
    config, _ = made(monkeypatch, {"build": ("primary", shell_rules(V1_VERSION), {})},
                     entry({"opencode": ("comms_send", "mcp_*", "shell", "subagent")}))
    assert config.guard_warning == (
        "turns can't tell whether these guards cover anything on OpenCode, which may have "
        "tools turns doesn't know: guard t.g (comms_send, mcp_*)")
    assert "\n" not in config.guard_warning
    known = ProcessLaunch(argv=ARGV, cwd="/work", env={},
                          guards=(entry({"opencode": ("shell", "subagent", "read", "*")}),
                                  entry({"acp": ("execute",)})))
    assert profile_of.unknown_tools(known) is None
    # Only OpenCode keeps a list of its tools, so no other harness names such a guard.
    assert [p for p in profiles.names() if profiles.get(p).guard_unknown] == ["opencode"]


@pytest.mark.parametrize(("written", "reported", "refused"), [
    (V1_VERSION, V1_VERSION, False), (V2_VERSION, "2.5.0", False),
    (V1_VERSION, V2_VERSION, True), (V2_VERSION, V1_VERSION, True),
    (None, V2_VERSION, True), (None, V1_VERSION, False), (V2_VERSION, None, False),
    (V2_VERSION, "two", False), ("0.0.0-dev-1", "0.0.0-dev-1", False)])
def test_initialize_reporting_another_major_version_than_version_is_refused(
        monkeypatch, written, reported, refused):
    config, _ = made(monkeypatch, {"build": ("primary", shell_rules(written or "1"), {})},
                     BASH, version=written)
    info = {"name": "OpenCode", **({} if reported is None else {"version": reported})}
    said = config.initialize_check(info)
    assert (said is not None) is refused
    if refused:
        assert f"initialize reports {reported}" in said and "start the session again" in said


def test_initialize_after_a_1x_version_refuses_the_launch_before_any_session(
        hosted, monkeypatch, tmp_path):
    config, _ = made(monkeypatch, {"build": ("primary", shell_rules(V1_VERSION), {})}, BASH)
    log = tmp_path / "agent.jsonl"
    with pytest.raises(ValueError) as caught:
        hosted(agent_env={**V2, "FAKE_ACP_LOG": str(log)}, check=config.initialize_check)
    assert str(caught.value).startswith(
        "`opencode --version` reported 1.19.5 before the launch, but OpenCode's initialize "
        "reports 2.4.5")
    assert methods(log) == ["initialize"]


@pytest.mark.parametrize(("printed", "v2"), [(f"opencode v{V2_VERSION}", True),
                                             (None, False)])
def test_the_version_is_read_from_the_launchs_own_opencode(
        monkeypatch, tmp_path, printed, v2):
    import fake_opencode

    stub = fake_opencode.install(tmp_path / "bin")
    monkeypatch.setattr(opencode_plugin, "points", lambda _env=None: {"pre": True})
    env = {**os.environ, **({} if printed is None else {"FAKE_OPENCODE_VERSION": printed})}
    env.pop(CONFIG_ENV, None)
    config = process_config(ProcessLaunch(argv=(str(stub), "acp"), cwd=str(tmp_path),
                                          env=env, runtime_dir=tmp_path, guards=(BASH,)))
    # The 1.x stub answers no `agent list`, so nothing is forced, but the check stands. The
    # 2.x one answers `debug agents` as 2.4.5 does, whose agents all allow the shell.
    shell = frozenset({"shell"})
    assert config.forced == ({"build": shell, "plan": shell} if v2 else {})
    assert config.free == (shell if v2 else frozenset())
    assert config.unforced == ({} if v2 else {"bash": profile_of.UNREAD})
    assert (config.initialize_check({"version": V2_VERSION}) is None) is v2
    assert (config.initialize_check({"version": "1.18.34"}) is None) is not v2


@pytest.mark.parametrize(("more", "free"), [
    ((), True),
    ((("shell", "rm *", "ask"),), False),
    ((("shell", "git push *", "deny"),), False),
])
@pytest.mark.parametrize("who", ["build", "general"])
def test_v2_a_permission_is_free_only_where_every_agent_allows_all_of_it(
        monkeypatch, more, free, who):
    # A chore agent's rules never count: it runs no session's calls.
    agents = {"build": ("primary", shell_rules(V2_VERSION), {}),
              "general": ("subagent", shell_rules(V2_VERSION), {}),
              "title": ("primary", shell_rules(V2_VERSION, ("shell", "*", "deny")), {})}
    mode, rules, own = agents[who]
    agents[who] = (mode, [*rules, *more], own)
    config, _ = made(monkeypatch, agents, BASH, version=V2_VERSION)
    if who == "build" and more and more[0][2] == "ask":
        # The main agent asks for part of it itself: nothing is forced at all.
        assert not config.forced and config.free == frozenset()
    else:
        assert config.forced == {"build": frozenset({"shell"})}
        assert (config.free == frozenset({"shell"})) is free
    assert profile_of.policy_allows(config, "shell", "execute", subagent=True) is free


def test_v2_an_agent_that_may_run_as_a_subagent_is_forced_as_a_primary_is(monkeypatch):
    agents = {"build": ("primary", shell_rules(V2_VERSION), {}),
              "mine": ("all", shell_rules(V2_VERSION), {})}
    config, _ = made(monkeypatch, agents, BASH, version=V2_VERSION)
    assert config.forced == {"build": frozenset({"shell"}), "mine": frozenset({"shell"})}
    assert config.free == frozenset({"shell"}) and not config.unforced
    config, _ = made(monkeypatch, {name: (mode, shell_rules(V1_VERSION), own)
                                   for name, (mode, _r, own) in agents.items()}, BASH)
    assert "may run as a subagent" in config.unforced["bash"]


@pytest.mark.parametrize("version", [V1_VERSION, V2_VERSION])
def test_a_list_of_agents_that_cant_be_read_forces_nothing_and_frees_nothing(
        monkeypatch, version):
    config, _ = made(monkeypatch, {"build": ("primary", shell_rules(version), {})}, BASH,
                     code=1, version=version)
    asked = "shell" if version == V2_VERSION else "bash"
    assert not config.forced and config.free == frozenset()
    assert config.unforced == {asked: profile_of.UNREAD}
    assert not profile_of.policy_allows(config, asked, "execute", subagent=True)


@pytest.mark.parametrize("text", [
    "", "the general help", "{}", "[]", '{"id": "build"}', "[1]", '[{"id": "build"}]',
    '[{"id": "build", "mode": "primary"}]',
    '[{"id": "build", "mode": "other", "permissions": []}]',
    '[{"id": 1, "mode": "primary", "permissions": []}]',
    '[{"id": "build", "mode": "primary", "permissions": [{"action": "*"}]}]',
    '[{"id": "build", "mode": "primary", "permissions": '
    '[{"action": "*", "resource": "*", "effect": "maybe"}]}]'])
def test_v2_output_that_is_not_the_list_of_agents_is_unread(text):
    assert profile_of.parse_debug_agents(text) is None


def test_v2_the_real_list_of_agents_reads_as_their_modes_and_rules():
    agents = profile_of.parse_debug_agents(debug_agents({}))
    assert {name: agent.mode for name, agent in agents.items()} == {
        "build": "primary", "explore": "subagent", "general": "subagent", "plan": "primary",
        "title": "primary"}
    assert agents["plan"].rules[3:6] == (
        ("question", "*", "allow"), ("edit", "*", "deny"),
        ("edit", "/h/.opencode/plan/*", "allow"))
    # `plan` denies the edits outside its folder and `explore` all of them.
    assert profile_of.forced(agents["plan"].rules, "edit", v2=True) == {
        "*": "deny", "/h/.opencode/plan/*": "ask"}
    assert not profile_of._free(agents, "edit", v2=True)  # noqa: SLF001
    assert profile_of._free(agents, "shell", v2=True)  # noqa: SLF001


@pytest.mark.parametrize("version", [V1_VERSION, V2_VERSION])
def test_a_call_no_rule_matches_is_an_ask_on_2x_alone(monkeypatch, version):
    v2 = version == V2_VERSION
    name = "shell" if v2 else "bash"
    part = [(name, "git *", "allow")]
    config, _ = made(monkeypatch, {"build": ("primary", part, {})}, BASH, version=version)
    assert config.forced == ({} if v2 else {"build": frozenset({"bash"})})
    assert ("build agent already asks" in config.unforced.get(name, "")) is v2
    # And so for a subagent with no rule for it: the host answers none of its calls.
    config, _ = made(monkeypatch, {"build": ("primary", shell_rules(version), {}),
                                   "mine": ("subagent", [("read", "*", "allow")], {})},
                     BASH, version=version)
    assert config.forced == {"build": frozenset({name})}
    assert config.free == (frozenset() if v2 else frozenset({name}))


# A `bash` rule of the person's on 2.x: in an agent's `permission` OpenCode reads it as
# `shell`; in its own `permissions` list it stays `bash` and decides nothing.


def test_v2_a_bash_ask_in_an_agents_permission_is_the_persons_own(monkeypatch):
    mine = {"agent": {"build": {"permission": {"bash": {"rm *": "ask"}}}}}
    config, _ = made(monkeypatch, {"build": ("primary", shell_rules(V2_VERSION), {})}, BASH,
                     launch_env={CONFIG_ENV: json.dumps(mine)}, version=V2_VERSION)
    assert not config.forced and config.free == frozenset()
    assert config.unforced == {"shell": "the build agent already asks for it"}
    for child in (False, True):
        assert not profile_of.policy_allows(config, "shell", "execute", subagent=child)


@pytest.mark.parametrize(("guard", "rule", "tool", "kind"), [
    ("bash", "bash", "shell", "execute"), ("shell", "ba*", "bash", "execute"),
    ("edit", "write", "edit", "edit"), ("write", "apply_patch", "patch", "edit")])
def test_v2_an_ask_under_a_name_2x_does_not_read_is_never_answered_by_the_host(
        monkeypatch, guard, rule, tool, kind):
    agents = {"build": ("primary", [*BASE, (rule, "rm *", "ask"), (rule, "ls", "allow")], {})}
    config, _ = made(monkeypatch, agents, entry({"opencode": (guard,)}), version=V2_VERSION)
    assert not config.forced and config.free == frozenset()
    assert "the build agent has an ask for it under another name of the tool" \
        in "; ".join(config.unforced.values())
    for child in (False, True):
        assert not profile_of.policy_allows(config, tool, kind, subagent=child)


def test_v2_a_bash_rule_hides_no_shell_rule_and_frees_nothing(monkeypatch):
    # A `bash` allow after the person's `shell` ask doesn't lift the ask.
    config, _ = made(monkeypatch, {"build": ("primary", [
        *BASE, ("shell", "*", "ask"), ("bash", "*", "allow")], {})}, BASH, version=V2_VERSION)
    assert not config.forced
    # A subagent's `bash` deny leaves the main agent's ask forced, and the permission not free.
    config, _ = made(monkeypatch, {
        "build": ("primary", BASE, {}),
        "general": ("subagent", [*BASE, ("bash", "*", "deny")], {})}, BASH, version=V2_VERSION)
    assert config.forced == {"build": frozenset({"shell"})} and config.free == frozenset()
    # A rule for every tool is no rule under another name.
    config, _ = made(monkeypatch, {"build": ("primary", [
        ("*", "*", "ask"), ("shell", "*", "allow")], {})}, BASH, version=V2_VERSION)
    assert config.forced == {"build": frozenset({"shell"})} and not config.unforced


# OpenCode 1's `apply_patch` is `patch` on 2.x, and 2.x's calls name their fields otherwise.


@pytest.mark.parametrize("version", [V1_VERSION, V2_VERSION])
@pytest.mark.parametrize("named", ["apply_patch", "patch", "pat*"])
def test_a_guard_on_either_patch_name_forces_the_edit_permission(monkeypatch, version, named):
    agents = {"build": ("primary", BASE, {})}
    guard = entry({"opencode": (named,)})
    config, _ = made(monkeypatch, agents, guard, version=version)
    assert config.forced == {"build": frozenset({"edit"})}
    assert not config.unforced and config.guard_warning is None
    for tool in ("apply_patch", "patch"):
        assert profile_of.policy_allows(config, tool, "edit")
        assert profile_of.tool_kind(tool) == "edit"
    with pytest.raises(ValueError, match="needs turns' OpenCode plugin"):
        made(monkeypatch, agents, guard, version=version, plugin=False)


GONE = ("guard t.g matches {}, which OpenCode 2 gives neither in its permission request nor "
        "in the call, so it covers none there")
LACKS = "guard t.g matches {}, which its permission request does not carry"


@pytest.mark.parametrize(("tool", "field", "v1", "v2"), [
    ("edit", "filePath", None, None), ("write", "filePath", None, None),
    ("edit", "path", LACKS, None), ("write", "path", LACKS, None),
    ("edit", "oldString", LACKS, None), ("edit", "newString", None, None),
    ("write", "content", None, None), ("apply_patch", "patchText", LACKS, None),
    ("edit", "diff", None, GONE), ("write", "diff", None, GONE),
    ("edit", "filepath", None, GONE), ("apply_patch", "filePath", None, GONE),
    ("bash", "description", LACKS, None), ("bash", "workdir", LACKS, LACKS)])
def test_a_guards_field_is_judged_by_what_the_running_versions_request_carries(
        monkeypatch, tool, field, v1, v2):
    for version, said in ((V1_VERSION, v1), (V2_VERSION, v2)):
        config, _ = made(monkeypatch, {"build": ("primary", BASE, {})},
                         entry({"opencode": (tool,)}, match={field: "x"}), version=version)
        name = {"apply_patch": "patch", "bash": "shell"}.get(tool, tool) \
            if version == V2_VERSION else tool
        assert config.unforced == ({} if said is None else {name: said.format(field)})
        assert bool(config.forced) is (said is None)


def test_the_doctor_reads_the_fields_of_the_version_that_is_installed(monkeypatch):
    from moxi import proc

    monkeypatch.setattr(profiles, "_load", lambda: None)
    monkeypatch.setattr(profiles, "_PROFILES", {"opencode": PROFILE})
    monkeypatch.setattr(doctor, "_found_command", lambda _word: "/x/opencode")
    monkeypatch.setattr(opencode_plugin, "points", lambda _env=None: {"pre": True})
    monkeypatch.setattr("moxi_turns.guards.load", lambda env=None: Loaded(
        on=(found({"opencode": ("edit",)}, match={"diff": "x"}),)))
    for printed, named in ((V1_VERSION, False), (f"opencode v{V2_VERSION}", True)):
        monkeypatch.setattr(proc, "run", lambda _argv, _said=printed, **_k: SimpleNamespace(
            returncode=0, stdout=_said.encode(), stderr=b""))
        [row] = [r for r in doctor._acp_rows({}, [])  # noqa: SLF001
                 if r.name == "ACP opencode guards"]
        assert (GONE.format("diff") in row.detail) is named


# The plugin's mark, by the version `initialize` reports.


def announced(monkeypatch):
    from moxi_turns.endpoint import Endpoint

    told = []
    identify = Endpoint.identify

    def record(self, session_id, **kw):
        told.append(time.monotonic())
        return identify(self, session_id, **kw)

    monkeypatch.setattr(Endpoint, "identify", record)
    return told


@pytest.mark.parametrize(("delay", "timeout"), [(0.3, 10.0), (1.5, 3.0)],
                         ids=["late", "just-before-the-deadline"])
def test_v2_a_plugin_mark_after_initialize_but_before_the_deadline_opens_the_session(
        hosted, tmp_path, monkeypatch, delay, timeout):
    log = tmp_path / "agent.jsonl"
    told = announced(monkeypatch)
    began = time.monotonic()
    host, endpoint, _ = hosted(contact="late", start_timeout_s=timeout, agent_env={
        **V2, "FAKE_ACP_LOG": str(log), "FAKE_ACP_PLUGIN_CONTACT_DELAY": str(delay)})
    assert host.session_id and host.profile.plugin_mark_late
    assert not (tmp_path / "contact-0").exists()
    # The session is announced only once the mark has come, and no prompt went first.
    assert told and told[0] - began >= delay
    assert methods(log)[:2] == ["initialize", "session/new"]
    assert "session/prompt" not in methods(log)
    assert endpoint.wait(endpoint.deliver("hello", by="test").id, "ended", 5).outcome \
        == "answer"


def test_v2_a_plugin_mark_that_never_comes_refuses_the_launch_unannounced_and_unprompted(
        hosted, tmp_path, monkeypatch):
    log = tmp_path / "agent.jsonl"
    told = announced(monkeypatch)
    with pytest.raises(ValueError) as caught:
        hosted(contact="missing", start_timeout_s=1.0,
               agent_env={**V2, "FAKE_ACP_LOG": str(log)})
    assert str(caught.value) == (
        "guard t.g needs the plugin; the plugin is placed but did not load")
    assert told == [] and "session/new" in methods(log)
    assert "session/prompt" not in methods(log)


def test_v2_a_wrong_plugin_mark_refuses_at_once(hosted):
    began = time.monotonic()
    with pytest.raises(ValueError):
        hosted(contact="wrong", start_timeout_s=20.0, agent_env=V2)
    assert time.monotonic() - began < 10


@pytest.mark.parametrize("first", ["", "right-"], ids=["empty", "half"])
def test_v2_a_plugin_mark_still_being_written_is_not_there_yet(
        hosted, tmp_path, monkeypatch, first):
    told = announced(monkeypatch)
    began = time.monotonic()
    env = {**V2, "FAKE_ACP_PLUGIN_CONTACT_FIRST": first}
    host, _, _ = hosted(contact="two-steps", start_timeout_s=10.0,
                        agent_env={**env, "FAKE_ACP_PLUGIN_CONTACT_DELAY": "0.5"})
    assert host.session_id and told and told[0] - began >= 0.5
    assert not (tmp_path / "contact-0").exists()
    # One that never gets whole refuses at the deadline, and its file goes.
    with pytest.raises(ValueError, match="did not load"):
        hosted(contact="two-steps", start_timeout_s=1.0, agent_env=env)
    assert not list(tmp_path.glob("contact-*"))


def test_on_1x_a_half_written_mark_refuses_as_before(hosted, tmp_path):
    log = tmp_path / "agent.jsonl"
    with pytest.raises(ValueError, match="did not load"):
        hosted(contact="two-steps", agent_env={**version_env(V1_VERSION),
                                               "FAKE_ACP_LOG": str(log)})
    assert methods(log) == ["initialize"]


def test_on_1x_a_mark_not_there_at_initialize_refuses_before_any_session(hosted, tmp_path):
    log = tmp_path / "agent.jsonl"
    with pytest.raises(ValueError) as caught:
        hosted(contact="late", agent_env={**version_env(V1_VERSION), "FAKE_ACP_LOG": str(log),
                                          "FAKE_ACP_PLUGIN_CONTACT_DELAY": "0.3"})
    assert "did not load" in str(caught.value)
    assert methods(log) == ["initialize"]


# Guards at the interaction point, a subagent's forced asks among them.


def asked(hosted, log, *, version=V2_VERSION, deny=(), forced=None, free=frozenset(),
          tool="shell", kind="execute", command="ls", child=True, session=None, raw=None):
    """One permission request for a `tool` call running `command`: a subagent's (marked)
    with `child`, else the main agent's, from `session` where given; `raw` is its input
    where it isn't a command. The option the host
    chose for the person, or "person" where the request waits for one."""
    host, endpoint, delivery = held(hosted, deny=deny, forced=forced, free=free,
                                    agent_env={**version_env(version),
                                               "FAKE_ACP_LOG": str(log)})
    call = {"toolCallId": "ses_child:call_1" if child else "call_1", "title": command,
            "kind": kind, "name": tool,
            "rawInput": {"command": command} if raw is None else raw}
    if child:
        call["_meta"] = child_mark(host.session_id)
    else:
        # The main agent's call is named by its first update's title.
        emit(host, {"sessionUpdate": "tool_call", "toolCallId": "call_1", "title": tool,
                    "kind": kind, "status": "pending"})
    emit_request(host, 1, "session/request_permission", {
        "toolCall": call, "options": OPTIONS, **({"sessionId": session} if session else {})})
    [record] = until(lambda: list(host._interactions.values()))  # noqa: SLF001
    ends = time.monotonic() + 1.0
    while time.monotonic() < ends and not answers(log, 1):
        time.sleep(0.02)
    got = answers(log, 1)
    if not got:
        record = dict(host._interactions[record["interaction"]])  # noqa: SLF001
        assert record["by"] is None and record["closed_at"] is None
        assert host.answer_interaction(record["interaction"], {"option": "no"})
        until(lambda: answers(log, 1))
    finish(host, endpoint, delivery)
    return got[0]["outcome"]["optionId"] if got else "person"


V2_FORCED = {"build": frozenset({"shell"})}
V2_FREE = frozenset({"shell"})


@pytest.mark.parametrize("named", ["bash", "shell"])
@pytest.mark.parametrize("child", [False, True], ids=["main", "subagent"])
def test_v2_a_guard_on_either_shell_name_stops_rm_and_lets_ls_run(
        hosted, tmp_path, named, child):
    guard = [found({"opencode": (named,)}, match=RM_GUARD)]
    for number, (command, wanted) in enumerate((("rm -rf build", "no"), ("ls", "once"))):
        log = tmp_path / f"agent-{number}.jsonl"
        assert asked(hosted, log, deny=guard, forced=V2_FORCED, free=V2_FREE,
                     command=command, child=child) == wanted


@pytest.mark.parametrize(("named", "match", "tool", "field"), [
    ("apply_patch", {"patchText": r"\.env"}, "patch", "patchText"),
    ("patch", {"patchText": r"\.env"}, "patch", "patchText"),
    ("edit", {"filePath": r"\.env$"}, "edit", "path"),
    ("write", {"path": r"\.env$"}, "write", "path")])
@pytest.mark.parametrize("child", [False, True], ids=["main", "subagent"])
def test_v2_a_guard_reads_an_edits_request_by_either_versions_names(
        hosted, tmp_path, named, match, tool, field, child):
    edit = frozenset({"edit"})
    guard = [found({"opencode": (named,)}, match=match)]
    for number, (path, wanted) in enumerate(((".env", "no"), ("a.txt", "once"))):
        assert asked(hosted, tmp_path / f"agent-{number}.jsonl", deny=guard,
                     forced={"build": edit}, free=edit, tool=tool, kind="edit",
                     raw={field: path}, child=child) == wanted


@pytest.mark.parametrize("named", ["bash", "shell"])
def test_on_1x_a_guard_on_either_shell_name_stops_rm_at_the_interaction_point(
        hosted, tmp_path, named):
    guard = [found({"opencode": (named,)}, match=RM_GUARD)]
    for number, (command, wanted) in enumerate((("rm -rf build", "no"), ("ls", "once"))):
        log = tmp_path / f"agent-{number}.jsonl"
        assert asked(hosted, log, version=V1_VERSION, deny=guard, tool="bash",
                     command=command, child=False) == wanted


@pytest.mark.parametrize(("given", "wanted"), [
    ({}, "once"),
    ({"free": frozenset()}, "person"),
    ({"forced": {}}, "person"),
    ({"forced": {}, "free": frozenset()}, "person"),
    ({"tool": "webfetch", "kind": "fetch"}, "person"),
    ({"deny": [found({"opencode": ("shell",)}, judge="moxi_turns.nowhere:judge")]},
     "person"),
    ({"deny": [found({"opencode": ("bash",)}, judge="moxi_turns.nowhere:judge",
                     on_error="deny")]}, "no"),
], ids=["free", "not-free", "not-forced", "agents-unread", "another-permission",
        "a-guard-could-not-judge", "a-broken-guard-that-refuses"])
def test_v2_a_subagents_forced_ask_runs_unasked_only_where_it_is_free_and_judged(
        hosted, tmp_path, given, wanted):
    given = {"forced": V2_FORCED, "free": V2_FREE, **given}
    assert asked(hosted, tmp_path / "agent.jsonl", **given) == wanted


@pytest.mark.parametrize(("free", "wanted"), [(V2_FREE, "once"), (frozenset(), "person")])
def test_v2_a_request_from_a_session_the_host_did_not_open_is_held_to_the_subagent_rule(
        hosted, tmp_path, free, wanted):
    assert asked(hosted, tmp_path / "agent.jsonl", forced=V2_FORCED, free=free,
                 child=False, session="ses_unknown") == wanted


def test_v2_the_main_agents_forced_ask_keeps_its_own_rule(hosted, tmp_path):
    assert asked(hosted, tmp_path / "agent.jsonl", forced=V2_FORCED, free=frozenset(),
                 child=False) == "once"
