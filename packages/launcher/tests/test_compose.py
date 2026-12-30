"""The composers against golden argv: every row in every mode it composes into, the
opening prompt before every flag, the modes each harness launches in, the identity block
and system prompt file, and what a launch records."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import modules, terminal
from moxi.paths import Layout

from moxi_launcher import catalog, compose
from moxi_launcher import first as first_mod
from moxi_launcher import presets
from moxi_launcher import store
from moxi_launcher.compose import Additions, Context, claude, codex, common

SID = "5f0c3a1e-7f43-4c8e-9e0a-1d2b3c4d5e6f"
PF = str(Path("/state/runs") / "r1.prompt.md")
HOST = "/env/bin/moxi-turns-codex-host"
CLAUDE_HEAD = ["--session-id", SID, "--append-system-prompt-file", PF]
CLAUDE_TAIL = ["--permission-mode", "default"]
CODEX_HEAD = ["-c", "check_for_update_on_startup=false", "-C", "/work"]
HOST_HEAD = ["--cwd", "/work"]
UPDATE_OPTION = ["--option", "check_for_update_on_startup=false"]
BRIEF = "Brief from launcher, launched by ann\n\nfix the build"
#: The launcher's question of a headless Codex launch's sockets, before conftest answers it.
REAL_HEADLESS_WITHOUT_SOCKETS = presets.headless_without_sockets


def ctx(**fields) -> Context:
    base = {"request_id": "r1", "session_id": SID, "actor": "ann", "runs_dir": "/state/runs",
            "moxi": "moxi"}
    base.update(fields)
    return Context(**base)


def claude_values(**values):
    return {"harness": "claude", "cwd": "/work", **values}


def codex_values(**values):
    return {"harness": "codex", "cwd": "/work", **values}


LAUNCH_MARKS = {
    "MOXI_STARTED_BY": terminal.marked({})["MOXI_STARTED_BY"],
    "MOXI_LAUNCHER_REQUEST": "r1",
}


def mark_flags(flag):
    return [word for name, value in LAUNCH_MARKS.items()
            for word in (flag, f"shell_environment_policy.set.{name}='{value}'")]


# -- Claude ---------------------------------------------------------------------------------


CLAUDE_ROWS = [
    ({}, []),
    ({"agent": "reviewer"}, ["--agent", "reviewer"]),
    ({"model": "opus"}, ["--model", "opus"]),
    ({"effort": "high"}, ["--effort", "high"]),
    ({"tools": ["Bash", "Read"]}, ["--tools", "Bash,Read"]),
    ({"allowed_tools": ["Bash(git:*)", "Read"]},
     ["--allowedTools", "Bash(git:*)", "--allowedTools", "Read"]),
    ({"disallowed_tools": ["WebFetch"]}, ["--disallowedTools", "WebFetch"]),
    ({"mcp_config": ["/m/a.json", "/m/b.json"]},
     ["--mcp-config", "/m/a.json", "--mcp-config", "/m/b.json"]),
    # A settings file's name is given as the system spells the path.
    ({"settings": "/s/role.json"}, ["--settings", str(Path("/s/role.json"))]),
    ({"strict_mcp_config": True}, ["--strict-mcp-config"]),
    ({"add_dir": ["/a", "/b"]}, ["--add-dir", "/a", "--add-dir", "/b"]),
    ({"native_name": "planner"}, ["-n", "planner"]),
]


@pytest.mark.parametrize("mode_values", [{}, {"target": "headless"}],
                         ids=["interactive", "print"])
@pytest.mark.parametrize("values, flags", CLAUDE_ROWS)
def test_each_claude_row_in_both_modes(values, flags, mode_values):
    print_ = bool(mode_values)
    got = claude.compose(claude_values(**values, **mode_values), ctx(brief="fix the build"))
    head = ["claude", "-p", BRIEF] if print_ else ["claude", BRIEF]
    assert list(got.argv) == head + CLAUDE_HEAD + flags + CLAUDE_TAIL
    assert got.mode == ("print" if print_ else "interactive")


@pytest.mark.parametrize("mode_name", ["default", "acceptEdits", "bypassPermissions", "plan"])
def test_the_claude_permission_mode_goes_last_before_the_extra_flags(mode_name):
    got = claude.compose(claude_values(permission_mode=mode_name, extra_flags=["--verbose"]),
                         ctx())
    assert list(got.argv[-3:]) == ["--permission-mode", mode_name, "--verbose"]


@pytest.mark.parametrize("value, tokens", [(True, ["--remote-control"]),
                                           ("phone", ["--remote-control=phone"])])
def test_remote_control_goes_before_the_permission_mode_with_no_bare_value(value, tokens):
    got = claude.compose(claude_values(remote_control=value), ctx())
    assert list(got.argv) == ["claude", *CLAUDE_HEAD, *tokens, *CLAUDE_TAIL]


def test_remote_control_by_default_is_left_out_of_print_and_chosen_is_refused():
    got = claude.compose(claude_values(target="headless", remote_control=True),
                         ctx(brief="b"))
    assert "--remote-control" not in got.argv and got.not_applied == ("remote_control",)
    with pytest.raises(catalog.NotTaken, match="remote_control is not taken by claude -p"):
        claude.compose(claude_values(target="headless", remote_control=True),
                       ctx(brief="b", chosen=frozenset({"remote_control"})))


def test_every_claude_row_composed_at_once_in_its_order():
    values = claude_values(
        agent="reviewer", model="opus", effort="high", tools=["Bash"],
        allowed_tools=["Read"], disallowed_tools=["WebFetch"], mcp_config=["/m.json"],
        settings="/s/role.json", strict_mcp_config=True, add_dir=["/a"],
        native_name="lead", remote_control=True,
        permission_mode="acceptEdits", extra_flags=["--verbose", "--debug=api"])
    additions = Additions(argv=("--plugin-dir", "/p/runner", "--plugin-dir", "/p/gate"),
                          env={"MOXI_TURNS_COMMANDS": "exit"})
    got = claude.compose(values, ctx(modules=frozenset({"turns"}), additions=additions,
                                     brief="b"))
    assert list(got.argv) == [
        "claude", "--session-id", SID, "--append-system-prompt-file", PF,
        "--agent", "reviewer", "--model", "opus", "--effort", "high", "--tools", "Bash",
        "--allowedTools", "Read", "--disallowedTools", "WebFetch",
        "--plugin-dir", "/p/runner", "--plugin-dir", "/p/gate", "--mcp-config", "/m.json",
        "--settings", str(Path("/s/role.json")), "--strict-mcp-config", "--add-dir", "/a",
        "-n", "lead", "--remote-control",
        "--permission-mode", "acceptEdits", "--verbose", "--debug=api"]
    # With turns the brief is the first turn, not the opening prompt.
    assert got.prompt is None and got.first == "Brief from launcher, launched by ann\n\nb"
    assert got.env == {"MOXI_TURNS_COMMANDS": "exit", "MOXI_USAGE_WARN_AT": "2x",
                       "MOXI_USAGE_CLI": "off", "MOXI_LAUNCHER_REQUEST": "r1"}


def test_the_claude_order_covers_every_row():
    names = {row.name for row in catalog.load("claude")}
    assert set(claude.ORDER) - {claude.ADDITIONS} == names


def test_resume_as_a_value_is_refused():
    with pytest.raises(catalog.Refused, match="resume"):
        claude.compose(claude_values(resume=SID), ctx())


def test_a_passed_on_flag_that_spells_an_owned_row_is_refused():
    with pytest.raises(catalog.Owned):
        claude.compose(claude_values(extra_flags=["--session-id", SID]), ctx())


def test_claude_with_comms_runs_the_wrapper_with_the_claude_argv_after_the_separator():
    values = claude_values(identity="planner", scope="moxi", director=["lead", "ops"],
                           native_name="Planner", model="opus", add_dir=["/a"],
                           extra_flags=["--verbose"])
    additions = Additions(argv=("--plugin-dir", "/p/runner"))
    got = claude.compose(values, ctx(modules=frozenset({"comms"}), additions=additions,
                                     brief="b"))
    assert list(got.argv) == [
        "moxi", "comms", "claude", "--name", "planner", "--scope", "moxi",
        "--director", "lead", "--director", "ops", "--session-id", SID,
        "--native-name", "Planner", "--",
        "Brief from launcher, launched by ann\n\nb",
        "--append-system-prompt-file", PF, "--model", "opus", "--add-dir", "/a",
        "--permission-mode", "default", "--verbose"]
    # The wrapper asks turns for the additions itself, and sets -n.
    assert "/p/runner" not in got.argv and "-n" not in got.argv


def test_an_identity_without_comms_is_ignored_with_a_warning():
    got = claude.compose(claude_values(identity="planner"), ctx())
    assert got.argv[0] == "claude"
    assert got.warnings == ("identity planner is ignored: comms is not installed",)
    assert "identity:" not in got.prompt_file.text


@pytest.mark.parametrize("target", ["terminal", "headless"])
def test_compaction_off_applies_claudes_env_and_run_settings(target):
    values = claude_values(target=target)
    got = claude.compose(values, ctx(brief="b", compaction_enabled=False))
    assert got.env[claude.DISABLE_AUTO_COMPACT_ENV] == "1"
    assert got.settings_file is not None
    assert json.loads(got.settings_file.text) == {
        "autoCompactEnabled": False,
        "idleCompaction": False,
    }
    assert list(got.argv).count("--settings") == 1
    assert got.compaction_controlled


def test_compaction_settings_override_the_launches_settings_and_merge_the_skip_key():
    values = claude_values(target="slot", permission_mode="bypassPermissions",
                           settings='{"autoCompactEnabled":true,"x":1}')
    got = claude.compose(values, ctx(compaction_enabled=False,
                                     user_settings={"autoCompactEnabled": True, "x": 1}))
    assert got.settings_file is not None
    assert json.loads(got.settings_file.text) == {
        "autoCompactEnabled": False,
        "idleCompaction": False,
        "skipDangerousModePermissionPrompt": True,
        "x": 1,
    }
    assert list(got.argv).count("--settings") == 1


def test_a_headless_claude_launch_with_an_identity_waits_on_comms():
    with pytest.raises(common.NotYet, match="headless wrapper flags"):
        claude.compose(claude_values(identity="planner", target="headless"),
                       ctx(modules=frozenset({"comms"}), brief="b"))


def test_a_headless_claude_launch_with_an_identity_runs_the_wrapper_where_comms_takes_it():
    values = claude_values(identity="planner", scope="moxi", director=["lead"],
                           native_name="Planner", target="headless",
                           headless_exit=["after=2h"], extra_flags=["--verbose"])
    got = claude.compose(values, ctx(modules=frozenset({"comms"}), comms_headless=True,
                                     brief="b"))
    assert got.mode == "print"
    assert list(got.argv) == [
        "moxi", "comms", "claude", "--name", "planner", "--scope", "moxi",
        "--director", "lead", "--session-id", SID, "--native-name", "Planner",
        "--headless", "--exit", "after=2h", "--brief",
        "Brief from launcher, launched by ann\n\nb", "--",
        "--append-system-prompt-file", PF, "--permission-mode", "default", "--verbose"]
    assert "-p" not in got.argv and first_mod.on_argv(got.argv)


FORKED = "0a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d"


@pytest.mark.parametrize("fields, passthrough", [
    ({"resume": True}, ["--resume", SID]),
    ({"fork_of": FORKED}, ["--resume", FORKED, "--fork-session"]),
], ids=["continued", "forked"])
def test_a_continued_or_forked_headless_claude_launch_passes_its_resume_to_the_wrapper(
        fields, passthrough):
    values = claude_values(identity="planner", target="headless")
    got = claude.compose(values, ctx(modules=frozenset({"comms"}), comms_headless=True,
                                     brief="b", **fields))
    assert got.mode == "print"
    at = got.argv.index("--")
    wrapper, tail = list(got.argv[:at]), list(got.argv[at + 1:])
    assert wrapper[wrapper.index("--session-id") + 1] == SID, \
        "the wrapper names the session; comms puts the id on turns' host"
    assert tail[:len(passthrough)] == passthrough
    assert "--session-id" not in tail
    assert not {"-p", "--print", "--output-format", "--input-format"} & set(got.argv), \
        "nothing turns' Claude host owns"


@pytest.mark.parametrize("target", ["terminal", "slot"])
def test_claude_is_interactive_in_this_terminal_and_a_slot(target):
    assert claude.compose(claude_values(target=target), ctx()).mode == "interactive"


def test_a_headless_launch_needs_a_brief():
    with pytest.raises(common.NoBrief):
        claude.compose(claude_values(target="headless"), ctx())
    with pytest.raises(common.NoBrief):
        codex.compose(codex_values(target="headless"), ctx(session_id=None))


def test_a_claude_launch_needs_its_session_id_and_an_absolute_dir():
    with pytest.raises(ValueError, match="session id"):
        claude.compose(claude_values(), ctx(session_id=None))
    with pytest.raises(ValueError, match="absolute"):
        claude.compose(claude_values(cwd="work"), ctx())


# -- Codex ----------------------------------------------------------------------------------


@pytest.mark.parametrize("mode_name", ["interactive", "exec", "host"])
def test_compaction_off_raises_codex_to_its_cached_full_window(mode_name):
    fields = {"mode": mode_name, "compaction_enabled": False,
              "codex_context_window": 872_000, "brief": "b"}
    if mode_name == "host":
        fields["host"] = HOST
    got = codex.compose(codex_values(target="headless" if mode_name == "exec" else "terminal"),
                        ctx(**fields))
    flag = "--option" if mode_name == "host" else "-c"
    assert _pairs(got.argv, flag) >= {
        "model_context_window=872000",
        "model_auto_compact_token_limit=872000",
    }
    assert got.compaction_controlled and got.warnings == ()


def test_compaction_off_without_a_cached_window_sets_only_the_far_limit():
    got = codex.compose(codex_values(model="future"),
                        ctx(compaction_enabled=False, codex_context_window=None))
    assert "model_context_window=872000" not in got.argv
    assert f"model_auto_compact_token_limit={codex.COMPACTION_LIMIT}" in got.argv
    assert got.warnings == (
        "Codex window not raised: model future is not in Codex's models cache",)


def test_the_codex_window_reader_prefers_the_maximum_and_falls_back(tmp_path):
    home = tmp_path / "codex"
    home.mkdir()
    cache = home / codex.MODELS_CACHE
    cache.write_text(json.dumps({"models": [
        {"slug": "maximum", "context_window": 272_000, "max_context_window": 872_000},
        {"slug": "ordinary", "context_window": 300_000},
        {"slug": "bad", "context_window": True},
    ]}), encoding="utf-8")
    env = {"CODEX_HOME": str(home)}
    assert codex.context_window("maximum", env) == 872_000
    assert codex.context_window("ordinary", env) == 300_000
    assert codex.context_window("bad", env) is None
    assert codex.context_window("missing", env) is None
    cache.write_text("not json", encoding="utf-8")
    assert codex.context_window("maximum", env) is None
    cache.unlink()
    assert codex.context_window("maximum", env) is None
    assert codex.context_window(None, env) is None


@pytest.mark.parametrize("harness", ["antigravity", "grok"])
def test_compaction_off_warns_when_a_harness_has_no_known_per_run_control(harness):
    got = compose.compose({"harness": harness, "cwd": "/work"},
                          ctx(session_id=None, compaction_enabled=False))
    assert got.warnings[-1] == (
        f"compaction stays on: {harness} has no per-run control Moxi knows")
    assert not got.compaction_controlled


def test_context_reads_the_models_cache_from_the_launch_env(
        tmp_path, monkeypatch):
    profile = tmp_path / "profile"
    profile.mkdir()
    seen = {}

    def window(model, env):
        seen.update(model=model, env=dict(env))
        return 872_000

    monkeypatch.setattr(codex, "context_window", window)
    got = compose.context(
        codex_values(cwd=str(tmp_path), model="m", profile_dir=str(profile)),
        request_id="r1", env={"CODEX_HOME": "/outer"},
        modules=frozenset())
    assert not got.compaction_enabled and got.codex_context_window == 872_000
    assert seen["model"] == "m" and seen["env"]["CODEX_HOME"] == str(profile)


@pytest.mark.parametrize("harness", ["claude", "codex", "muse"])
def test_compaction_on_keeps_each_harness_existing_composition(harness, tmp_path):
    config = Layout("launcher").config_file()
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text("[compaction]\nenabled = true\n", encoding="utf-8")
    values = {"harness": harness, "cwd": str(tmp_path)}
    context = compose.context(values, request_id="r1",
                              session_id=SID if harness == "claude" else None,
                              modules=frozenset())
    got = compose.compose(values, context)
    assert context.compaction_enabled and not got.compaction_controlled
    assert got.settings_file is None
    assert claude.DISABLE_AUTO_COMPACT_ENV not in got.env
    assert not [word for word in got.argv if "compact_token_limit" in word
                or "model_context_window" in word or "context_compaction" in word]
    assert not [warning for warning in got.warnings if "compaction" in warning]


def _pairs(argv, flag):
    return {argv[i + 1] for i, word in enumerate(argv[:-1]) if word == flag}


CODEX_ROWS = {
    "interactive": [
        ({}, ["-s", "workspace-write", "-a", "on-request"]),
        ({"model": "gpt-5"}, ["-m", "gpt-5", "-s", "workspace-write", "-a", "on-request"]),
        ({"sandbox": "read-only"}, ["-s", "read-only", "-a", "on-request"]),
        ({"approval": "never"}, ["-s", "workspace-write", "-a", "never"]),
        ({"profile": "fast"}, ["-s", "workspace-write", "-a", "on-request", "-p", "fast"]),
        ({"search": True}, ["-s", "workspace-write", "-a", "on-request", "--search"]),
        ({"add_dir": ["/a", "/b"]},
         ["-s", "workspace-write", "-a", "on-request", "--add-dir", "/a", "--add-dir", "/b"]),
        ({"config": ["model_reasoning_effort=high", "x.y=1"]},
         ["-s", "workspace-write", "-a", "on-request",
          "-c", "model_reasoning_effort=high", "-c", "x.y=1"]),
        ({"trust_cwd": True},
         ["-s", "workspace-write", "-a", "on-request",
          "-c", 'projects={"/work"={trust_level="trusted"}}']),
    ],
    "exec": [
        ({}, ["-s", "workspace-write"]),
        ({"model": "gpt-5"}, ["-m", "gpt-5", "-s", "workspace-write"]),
        ({"sandbox": "danger-full-access"}, ["-s", "danger-full-access"]),
        ({"scratch": True}, ["-s", "workspace-write", "--skip-git-repo-check"]),
        ({"profile": "fast"}, ["-s", "workspace-write", "-p", "fast"]),
        ({"add_dir": ["/a"]}, ["-s", "workspace-write", "--add-dir", "/a"]),
        ({"config": ["x.y=1"]}, ["-s", "workspace-write", "-c", "x.y=1"]),
        ({"trust_cwd": True},
         ["-s", "workspace-write", "-c", 'projects={"/work"={trust_level="trusted"}}']),
    ],
    "host": [
        ({}, ["--sandbox", "workspace-write", *UPDATE_OPTION]),
        ({"model": "gpt-5"}, ["--model", "gpt-5", "--sandbox", "workspace-write",
                              *UPDATE_OPTION]),
        ({"sandbox": "read-only"}, ["--sandbox", "read-only", *UPDATE_OPTION]),
        ({"add_dir": ["/a", "/b"]},
         ["--sandbox", "workspace-write", *UPDATE_OPTION, "--option",
          'sandbox_workspace_write.writable_roots=["/a", "/b"]']),
        ({"config": ["x.y=1"]},
         ["--sandbox", "workspace-write", *UPDATE_OPTION, "--option", "x.y=1"]),
        ({"search": True},
         ["--sandbox", "workspace-write", *UPDATE_OPTION, "--option", 'web_search="live"']),
        ({"trust_cwd": True},
         ["--sandbox", "workspace-write", *UPDATE_OPTION, "--option",
          'projects."/work".trust_level="trusted"']),
    ],
}
CODEX_CASES = [(mode, values, flags) for mode, rows in CODEX_ROWS.items()
               for values, flags in rows]


@pytest.mark.parametrize("mode, values, flags", CODEX_CASES)
def test_each_codex_row_in_each_mode(mode, values, flags):
    links = frozenset({"turns"}) if mode == "host" else frozenset()
    target = "headless" if mode == "exec" else "terminal"
    got = codex.compose(codex_values(target=target, **values),
                        ctx(session_id=None, modules=links, host=HOST, brief="fix the build"))
    assert got.mode == mode
    if mode == "interactive":
        assert list(got.argv) == ["codex", BRIEF, *CODEX_HEAD, *flags, *mark_flags("-c")]
    elif mode == "exec":
        assert list(got.argv) == ["codex", "exec", BRIEF, *CODEX_HEAD, *flags, *mark_flags("-c")]
    else:
        assert list(got.argv) == [HOST, *HOST_HEAD, *flags, *mark_flags("--option")]
        assert got.prompt is None and got.first == BRIEF


@pytest.mark.parametrize("row, value, mode", [
    ("approval", "never", "exec"), ("approval", "never", "host"),
    ("search", True, "exec"), ("profile", "fast", "host")])
def test_a_codex_row_its_mode_lacks_is_left_out_as_a_default_and_refused_when_chosen(
        row, value, mode):
    links = frozenset({"turns"}) if mode == "host" else frozenset()
    target = "headless" if mode == "exec" else "terminal"
    values = codex_values(target=target, **{row: value})
    context = ctx(session_id=None, modules=links, host=HOST, brief="b")
    got = codex.compose(values, context)
    assert row in got.not_applied and row in got.values["not_applied"]
    with pytest.raises(catalog.NotTaken, match=f"{row} is not taken by"):
        codex.compose(values, ctx(session_id=None, modules=links, host=HOST, brief="b",
                                  chosen=frozenset({row})))


def test_the_shipped_approval_default_never_reaches_exec_or_the_host():
    for target, links in (("headless", frozenset()), ("terminal", frozenset({"turns"}))):
        got = codex.compose(codex_values(target=target),
                            ctx(session_id=None, modules=links, host=HOST, brief="b"))
        assert "-a" not in got.argv
        assert got.not_applied == ("approval", "access_mode")


def test_the_codex_orders_cover_every_row():
    names = {row.name for row in catalog.load("codex")}
    assert set(codex.ORDER) == names
    assert set(codex.HOST_ORDER) == {row.name for row in catalog.load("codex")
                                     if "host" in row.modes}


@pytest.mark.parametrize("mode", ["interactive", "exec", "host"])
def test_a_codex_mcp_server_switch_composes_in_every_mode(mode):
    links = frozenset({"turns"}) if mode == "host" else frozenset()
    target = "headless" if mode == "exec" else "terminal"
    got = codex.compose(
        codex_values(target=target, config=["mcp_servers.memory.enabled=false"]),
        ctx(session_id=None, modules=links, host=HOST, brief="b"))
    flag = "--option" if mode == "host" else "-c"
    at = got.argv.index(flag)
    while got.argv[at + 1] != "mcp_servers.memory.enabled=false":
        at = got.argv.index(flag, at + 1)
    assert got.argv[at:at + 2] == (flag, "mcp_servers.memory.enabled=false")


def test_every_codex_row_composed_at_once_in_each_mode():
    values = codex_values(model="gpt-5", sandbox="read-only", approval="never",
                          profile="fast", search=True, add_dir=["/a"], config=["x=1"],
                          trust_cwd=True, extra_flags=["--image=/i.png"])
    got = codex.compose(values, ctx(session_id=None, brief="b"))
    assert list(got.argv) == [
        "codex", "Brief from launcher, launched by ann\n\nb", *CODEX_HEAD,
        "-m", "gpt-5", "-s", "read-only", "-a", "never", "-p", "fast", "--search",
        "--add-dir", "/a", "-c", "x=1", "-c", 'projects={"/work"={trust_level="trusted"}}',
        *mark_flags("-c"), "--image=/i.png"]


@pytest.mark.skipif(sys.platform == "win32", reason="the names hold a quote")
@pytest.mark.parametrize("name", ["work", "my.repo", 'a"b.c', "a=b\\c.d", "del\x7f.d"])
def test_under_the_host_trust_and_add_dir_read_back_as_one_nested_config(tmp_path, name):
    # The host reads an --option key as a TOML dotted key, so the quoted directory is one
    # part whatever it holds; turns' own reader of the host's flags says what it gets.
    found = modules.load("turns", interface=compose.TURNS_INTERFACE)
    if not found.ok:
        pytest.skip("needs a turns that offers the interface the launcher calls")
    cwd = str(tmp_path / name)
    (tmp_path / name).mkdir()
    got = codex.compose(codex_values(cwd=cwd, trust_cwd=True, add_dir=["/a", "/b.c"],
                                     config=["sandbox_workspace_write.network_access=true"]),
                        ctx(session_id=None, modules=frozenset({"turns"}), host=HOST))
    assert got.mode == "host" and got.argv[:3] == (HOST, "--cwd", cwd)
    read = found.api.codex.launch_args(list(got.argv[1:]))
    assert read["options"]["config"] == {
        "check_for_update_on_startup": False,
        "projects": {cwd: {"trust_level": "trusted"}},
        "sandbox_workspace_write": {"writable_roots": ["/a", "/b.c"],
                                    "network_access": True},
        "shell_environment_policy": {"set": LAUNCH_MARKS}}


#: The three Codex modes, as (links, host, values) for `codex.compose`.
CODEX_MODES = {
    "interactive": (frozenset(), None, {}),
    "exec": (frozenset(), None, {"target": "headless"}),
    "host": (frozenset({"turns"}), HOST, {}),
}


@pytest.mark.parametrize("mode", list(CODEX_MODES))
@pytest.mark.parametrize("values, row", [
    ({"config": ["sandbox_mode=read-only"]}, "sandbox"),
    ({"config": ["x=1", " sandbox_mode = \"danger-full-access\""]}, "sandbox"),
    ({"config": ["approval_policy=never"]}, "approval"),
    ({"extra_flags": ["--option", "sandbox_mode=read-only"]}, "sandbox"),
    ({"extra_flags": ["--option=sandbox_mode=read-only"]}, "sandbox"),
    ({"extra_flags": ["-c", "sandbox_mode=danger-full-access"]}, "sandbox"),
    ({"extra_flags": ["-csandbox_mode=danger-full-access"]}, "sandbox"),
    ({"extra_flags": ["--config", "approval_policy=never"]}, "approval"),
    ({"extra_flags": ["--config=approval_policy=never"]}, "approval"),
    ({"extra_flags": ["--dangerously-bypass-approvals-and-sandbox"]}, "sandbox"),
    ({"extra_flags": ["--approve-for-me"]}, "approval"),
    ({"extra_flags": ["--yolo"]}, "sandbox"),
    ({"extra_flags": ["--not-so-yolo"]}, "approval"),
])
def test_a_config_key_or_flag_that_sets_a_posture_row_is_refused_in_every_mode(
        mode, values, row):
    links, host, more = CODEX_MODES[mode]
    with pytest.raises(catalog.Owned) as raised:
        codex.compose(codex_values(**more, **values),
                      ctx(session_id=None, modules=links, host=host, brief="b"))
    assert raised.value.row == row and raised.value.code == "owned"
    assert raised.value.exit_code == 3
    # The hint names the row's own option only where the mode takes the row: exec and
    # the host take no approval.
    if row == "approval" and mode != "interactive":
        assert f"--{row}" not in raised.value.hint
        assert raised.value.hint.endswith(f"{catalog.COMMANDS['codex', mode]} takes no "
                                          "approval setting")
    else:
        assert f"set {row} with --{row}" in raised.value.hint


@pytest.mark.parametrize("mode", list(CODEX_MODES))
def test_a_config_key_that_only_starts_with_a_posture_key_is_another_key(mode):
    links, host, more = CODEX_MODES[mode]
    got = codex.compose(codex_values(**more, config=["sandbox_mode_x=1"],
                                     extra_flags=["-c", "approval_policy_y=2"]),
                        ctx(session_id=None, modules=links, host=host, brief="b"))
    assert got.mode == mode
    assert "sandbox_mode_x=1" in got.argv and "approval_policy_y=2" in got.argv


def test_a_codex_launch_under_the_host_passes_extra_flags_unchanged():
    got = codex.compose(codex_values(extra_flags=["--option", "y=2", "--option", "x=1"]),
                        ctx(session_id=None, modules=frozenset({"turns"}), host=HOST))
    assert list(got.argv) == [HOST, *HOST_HEAD, "--sandbox", "workspace-write",
                              *UPDATE_OPTION, *mark_flags("--option"),
                              "--option", "y=2", "--option", "x=1"]


# -- live web search --------------------------------------------------------------------------

LIVE = 'web_search="live"'


def _searched(mode, *, brief="b", **values):
    links, host, more = CODEX_MODES[mode]
    return codex.compose(codex_values(**more, **values),
                         ctx(session_id=None, modules=links, host=host, brief=brief))


def _lines(got):
    return got.warnings.count(codex.LIVE_SEARCH)


def _option_pairs(argv):
    return [i for i, word in enumerate(argv) if word == LIVE and argv[i - 1] == "--option"]


@pytest.mark.parametrize("launch", ["window", "headless", "comms"])
def test_the_search_row_under_the_host_is_one_option_and_one_line(launch):
    values = codex_values(search=True)
    fields = {"session_id": None, "modules": frozenset({"turns"}), "host": HOST,
              "brief": "b"}
    if launch == "headless":
        values["target"] = "headless"
        fields["mode"] = "host"
    elif launch == "comms":
        values["identity"] = "coder"
        fields.update(modules=frozenset({"turns", "comms"}), comms_codex=True)
    got = codex.compose(values, ctx(**fields))
    assert got.mode == "host"
    assert len(_option_pairs(got.argv)) == 1 and list(got.argv).count(LIVE) == 1
    assert _lines(got) == 1
    assert "--search" not in got.argv


def test_the_search_row_in_the_window_is_its_flag_and_one_line():
    got = _searched("interactive", search=True)
    assert list(got.argv).count("--search") == 1 and _lines(got) == 1
    with pytest.raises(catalog.NotTaken, match="search is not taken by"):
        codex.compose(codex_values(target="headless", search=True),
                      ctx(session_id=None, brief="b", chosen=frozenset({"search"})))


def test_under_the_host_the_search_row_reads_back_as_live_search(tmp_path):
    found = modules.load("turns", interface=compose.TURNS_INTERFACE)
    if not found.ok:
        pytest.skip("needs a turns that offers the interface the launcher calls")
    got = codex.compose(codex_values(cwd=str(tmp_path), search=True,
                                     config=['web_search="disabled"']),
                        ctx(session_id=None, modules=frozenset({"turns"}), host=HOST))
    read = found.api.codex.launch_args(list(got.argv[1:]))
    assert read["options"]["config"]["web_search"] == "live"


#: Each way an override can ask for live search, as its item.
LIVE_ITEMS = ["web_search=live", 'web_search="live"', "web_search='live'",
              'web_search = "live"', "web_search = 'live'", 'web_search="live" # x',
              'web_search="live', "web_search=indexed", " web_search =indexed"]
#: Each override item that asks for no live search.
NO_LIVE_ITEMS = ["web_search=disabled", 'web_search="cached"', 'web_search="LIVE"',
                 'web_search_x="live"', 'profiles.p.web_search="live"',
                 "features.web_search_request=true", "tools.web_search=true"]
#: How each mode's started program takes an override item, passed on.
PASSED_FORMS = {
    "interactive": [lambda item: ["-c", item], lambda item: [f"-c{item}"],
                    lambda item: [f"-c={item}"], lambda item: ["--config", item],
                    lambda item: [f"--config={item}"]],
    "host": [lambda item: ["--option", item], lambda item: [f"--option={item}"]],
}
PASSED_FORMS["exec"] = PASSED_FORMS["interactive"]
FORMS = [(mode, form) for mode, forms in PASSED_FORMS.items()
         for form in range(len(forms))]


@pytest.mark.parametrize("item", LIVE_ITEMS)
@pytest.mark.parametrize("mode", list(CODEX_MODES))
def test_a_config_item_asking_for_live_search_gives_the_line_once(mode, item):
    assert _lines(_searched(mode, config=[item])) == 1


@pytest.mark.parametrize("item", LIVE_ITEMS)
@pytest.mark.parametrize(("mode", "form"), FORMS)
def test_an_override_passed_on_asking_for_live_search_gives_the_line_once(mode, form,
                                                                          item):
    words = PASSED_FORMS[mode][form](item)
    assert _lines(_searched(mode, extra_flags=words)) == 1


@pytest.mark.parametrize("item", NO_LIVE_ITEMS)
@pytest.mark.parametrize("mode", list(CODEX_MODES))
def test_an_override_asking_for_no_live_search_gives_no_line(mode, item):
    assert _lines(_searched(mode, config=[item])) == 0
    words = PASSED_FORMS[mode][0](item)
    assert _lines(_searched(mode, extra_flags=words)) == 0


@pytest.mark.parametrize("mode", list(CODEX_MODES))
def test_a_quoted_key_is_web_search_only_under_the_hosts_option(mode):
    # Plain -c keeps the quotes as part of the key; the host reads a TOML dotted key.
    got = _searched(mode, config=['"web_search"="live"'])
    assert _lines(got) == (1 if mode == "host" else 0)


@pytest.mark.parametrize("mode", list(CODEX_MODES))
def test_no_line_for_a_launch_that_asks_for_no_live_search(mode):
    assert _lines(_searched(mode)) == 0
    assert _lines(_searched(mode, sandbox="danger-full-access")) == 0
    brief = "run --search, or -c web_search=live, or --option web_search=\"live\""
    assert _lines(_searched(mode, brief=brief)) == 0


@pytest.mark.parametrize("mode", list(CODEX_MODES))
def test_the_last_web_search_override_counts(mode):
    assert _lines(_searched(mode, config=[LIVE, 'web_search="disabled"'])) == 0
    assert _lines(_searched(mode, config=['web_search="disabled"', LIVE])) == 1
    flag = PASSED_FORMS[mode][0]
    assert _lines(_searched(mode, config=[LIVE],
                            extra_flags=flag('web_search="cached"'))) == 0
    assert _lines(_searched(mode, config=['web_search="cached"'],
                            extra_flags=flag(LIVE))) == 1


@pytest.mark.parametrize("words", [["--search", "-c", 'web_search="disabled"'],
                                   ["-c", 'web_search="disabled"', "--search"]])
def test_the_windows_search_beside_a_disabled_override_gives_the_line(words):
    assert _lines(_searched("interactive", extra_flags=words)) == 1


@pytest.mark.parametrize("mode", ["interactive", "host"])
def test_the_search_row_beside_a_disabled_config_item_gives_the_line(mode):
    assert _lines(_searched(mode, search=True, config=['web_search="disabled"'])) == 1


def test_an_option_passed_on_after_the_search_row_wins_under_the_host():
    got = _searched("host", search=True,
                    extra_flags=["--option", 'web_search="disabled"'])
    assert _option_pairs(got.argv) and _lines(got) == 0


@pytest.mark.parametrize(("mode", "words"), [
    ("host", ["--search"]), ("host", ["-c", LIVE]), ("host", ["--config", LIVE]),
    ("exec", ["--search"])])
def test_a_flag_the_started_program_does_not_take_gives_no_line(mode, words):
    got = _searched(mode, extra_flags=words)
    assert got.argv[-len(words):] == tuple(words) and _lines(got) == 0


def test_a_word_after_a_double_dash_is_not_read_for_live_search():
    # The launcher refuses a second `--`; the reader stops at one all the same.
    assert not codex.live_search(["--", "--search"], "interactive")
    assert not codex.live_search(["--", "-c", LIVE], "exec")


@pytest.mark.parametrize("tail", [["--resume", "thread-1"], ["--no-window"],
                                  ["--options-file", "/o.json"],
                                  ["--instructions-file=/i.md"]])
def test_a_host_flag_no_launch_passes_on_is_refused_under_the_host(tail):
    with pytest.raises(catalog.HeldFlag):
        codex.compose(codex_values(extra_flags=tail),
                      ctx(session_id=None, modules=frozenset({"turns"}), host=HOST))


@pytest.mark.parametrize("tail", [["--permissions", "dev"], ["--permissions=dev"]])
@pytest.mark.parametrize("links, host", [(frozenset({"turns"}), HOST), (frozenset(), None)])
def test_a_permissions_profile_passed_on_is_refused_like_the_sandbox_row(tail, links, host):
    # The host's --permissions sets the sandbox, as the posture row does; with no row of
    # its own the posture check can't see it, so it is refused in every mode.
    with pytest.raises(catalog.PostureFlag) as raised:
        codex.compose(codex_values(extra_flags=tail),
                      ctx(session_id=None, modules=links, host=host))
    assert raised.value.row == "sandbox" and raised.value.exit_code == 3
    assert "set sandbox with --sandbox" in raised.value.hint


def test_the_codex_host_with_comms_takes_the_hosts_flags_without_its_dir():
    values = codex_values(identity="coder", scope="moxi", director=["lead"],
                          model="gpt-5", add_dir=["/a"], sandbox="")
    got = codex.compose(values, ctx(session_id=None, modules=frozenset({"turns", "comms"}),
                                    host=HOST, comms_codex=True, brief="b"))
    assert list(got.argv) == [
        "moxi", "comms", "codex", "--name", "coder", "--scope", "moxi",
        "--director", "lead", "--model", "gpt-5", *UPDATE_OPTION,
        "--option", 'sandbox_workspace_write.writable_roots=["/a"]', *mark_flags("--option")]
    assert got.mode == "host" and got.first is not None


@pytest.mark.parametrize("tail", [["--no-window"], ["--option", "a.b=1"], ["-x"]])
def test_a_codex_launch_with_an_identity_passes_no_extra_flags_on(tail):
    # comms' Codex wrapper takes its own grammar and nothing past it.
    with pytest.raises(catalog.WrapperFlags) as raised:
        codex.compose(codex_values(identity="coder", extra_flags=tail),
                      ctx(session_id=None, modules=frozenset({"turns", "comms"}),
                          host=HOST, comms_codex=True, brief="b"))
    assert raised.value.exit_code == 3 and raised.value.row == "extra_flags"
    assert "comms' codex wrapper (moxi comms codex) takes no other flags" in \
        raised.value.hint


def test_a_codex_launch_with_an_identity_runs_the_wrapper_comms_offers():
    links = frozenset({"turns", "comms"})
    with pytest.raises(common.NotYet, match="Codex wrapper"):
        codex.compose(codex_values(identity="coder"),
                      ctx(session_id=None, modules=links, host=HOST))
    with pytest.raises(common.NotYet, match="headless wrapper flags"):
        codex.compose(codex_values(identity="coder", target="headless"),
                      ctx(session_id=None, modules=links, host=HOST, brief="b"))
    with pytest.raises(common.NotYet, match="turns' Codex host"):
        codex.compose(codex_values(identity="coder"),
                      ctx(session_id=None, modules=frozenset({"comms"}), comms_codex=True))


HEADLESS_CODEX = {"session_id": None, "modules": frozenset({"turns", "comms"}), "host": HOST,
                  "comms_codex": True, "comms_headless": True}


def test_a_headless_codex_launch_with_an_identity_runs_the_wrapper_with_its_headless_flags():
    values = codex_values(identity="coder", scope="moxi", director=["lead"], model="gpt-5",
                          sandbox="", target="headless", headless_exit=["idle=90m", "cold"])
    got = codex.compose(values, ctx(**HEADLESS_CODEX, brief="fix the build"))
    assert list(got.argv) == [
        "moxi", "comms", "codex", "--name", "coder", "--scope", "moxi",
        "--director", "lead", "--model", "gpt-5", *UPDATE_OPTION, *mark_flags("--option"),
        "--headless", "--exit", "idle=90m", "--exit", "cold", "--brief", BRIEF]
    # The brief rides the argv, so no first turn is owed, and the sender sends nothing.
    assert got.mode == "host" and got.first is None and got.prompt == BRIEF
    assert first_mod.on_argv(got.argv)
    assert "--no-window" not in got.argv and "--cwd" not in got.argv


# -- the policy directors opt-out -------------------------------------------------------------


def test_a_seat_opted_out_of_policy_directors_passes_the_flag_after_its_directors():
    values = claude_values(identity="planner", director=["lead"],
                           takes_policy_directors=False)
    got = claude.compose(values, ctx(modules=frozenset({"comms"}), comms_has_policy=True))
    assert list(got.argv[:9]) == ["moxi", "comms", "claude", "--name", "planner",
                                  "--director", "lead", "--no-policy-directors",
                                  "--session-id"]
    assert got.values["takes_policy_directors"] is False
    values = codex_values(identity="coder", takes_policy_directors=False)
    got = codex.compose(values, ctx(session_id=None, modules=frozenset({"turns", "comms"}),
                                    host=HOST, comms_codex=True, comms_has_policy=True,
                                    brief="b"))
    assert list(got.argv[:6]) == ["moxi", "comms", "codex", "--name", "coder",
                                  "--no-policy-directors"]


@pytest.mark.parametrize("taken", [True, None])
def test_a_seat_that_takes_policy_directors_passes_no_flag(taken):
    values = claude_values(identity="planner")
    if taken is not None:
        values["takes_policy_directors"] = taken
    got = claude.compose(values, ctx(modules=frozenset({"comms"}), comms_has_policy=True))
    assert "--no-policy-directors" not in got.argv


def test_an_opt_out_with_a_comms_older_than_policy_directors_is_refused():
    # Its wrapper's argparse would refuse the flag; the launch says how to fix it instead.
    with pytest.raises(common.NotYet, match="policy directors") as raised:
        claude.compose(claude_values(identity="planner", takes_policy_directors=False),
                       ctx(modules=frozenset({"comms"})))
    assert raised.value.row == "takes_policy_directors"
    assert "upgrade moxi-comms" in raised.value.hint
    with pytest.raises(common.NotYet, match="policy directors"):
        codex.compose(codex_values(identity="coder", takes_policy_directors=False),
                      ctx(session_id=None, modules=frozenset({"turns", "comms"}),
                          host=HOST, comms_codex=True, brief="b"))


def test_an_opt_out_without_an_identity_composes_no_wrapper_and_no_refusal():
    got = claude.compose(claude_values(takes_policy_directors=False), ctx())
    assert got.argv[0] == "claude" and "--no-policy-directors" not in got.argv


@pytest.mark.parametrize("api, has", [
    (None, False), (SimpleNamespace(HEADLESS=()), False),
    (SimpleNamespace(HEADLESS=(), policy_directors=lambda: ()), True)],
    ids=["no-comms", "older-comms", "comms-with-policy"])
def test_the_context_probes_comms_for_policy_directors(monkeypatch, api, has):
    monkeypatch.setattr(compose.presets, "comms_api", lambda: api)
    values = claude_values(identity="planner")
    got = compose.context(values, request_id="r1", modules=frozenset({"comms"}), env={})
    assert got.comms_has_policy is has
    # Without an identity comms' wrapper doesn't run, so nothing is probed.
    plain = compose.context(claude_values(), request_id="r1", modules=frozenset({"comms"}),
                            env={})
    assert plain.comms_has_policy is False


def test_a_headless_codex_launch_with_no_exit_rule_passes_no_exit():
    got = codex.compose(codex_values(identity="coder", target="headless"),
                        ctx(**HEADLESS_CODEX, brief="b"))
    assert list(got.argv[-3:]) == ["--headless", "--brief",
                                   "Brief from launcher, launched by ann\n\nb"]
    assert "--exit" not in got.argv


def test_a_headless_codex_launch_with_an_identity_needs_a_brief():
    with pytest.raises(common.NoBrief):
        codex.compose(codex_values(identity="coder", target="headless"),
                      ctx(**HEADLESS_CODEX))


def test_a_headless_codex_launch_with_an_identity_needs_turns_host():
    with pytest.raises(common.NotYet, match="turns' Codex host"):
        codex.compose(codex_values(identity="coder", target="headless"),
                      ctx(**{**HEADLESS_CODEX, "host": None}, brief="b"))


@pytest.mark.skipif(sys.platform == "win32", reason=(
    "Windows: Python has no Unix sockets, so a headless Codex launch is exec there "
    "(the no-Unix-sockets row covers it)"))
def test_a_headless_codex_launch_without_an_identity_runs_the_host_with_no_window():
    got = codex.compose(codex_values(target="headless"),
                        ctx(**HEADLESS_CODEX, brief="b"))
    assert got.mode == "host" and got.argv[0] == HOST and got.argv[-1] == "--no-window"
    assert got.prompt is None and got.first is not None and got.first.endswith("b")


def test_a_headless_codex_launch_where_the_host_cant_start_is_exec_and_says_so():
    got = codex.compose(codex_values(target="headless"),
                        ctx(**{**HEADLESS_CODEX, "host": None}, brief="b"))
    assert got.mode == "exec" and got.argv[:2] == ("codex", "exec")
    assert got.warnings == (codex.HOST_MISSING,)
    plain = codex.compose(codex_values(target="headless"),
                          ctx(session_id=None, brief="b"))
    assert plain.mode == "exec" and plain.warnings == ()


def no_unix_sockets(monkeypatch, *, older_turns: bool):
    """Python with no Unix sockets, as on Windows, beside a turns that answers its host's
    refusal with no reason, or beside one too old to answer it."""
    import socket

    from moxi_launcher import first

    monkeypatch.delattr(socket, "AF_UNIX", raising=False)
    monkeypatch.setattr(presets, "headless_without_sockets", REAL_HEADLESS_WITHOUT_SOCKETS)
    api = SimpleNamespace() if older_turns else SimpleNamespace(
        codex_host_refusal=lambda: None)
    monkeypatch.setattr(first, "turns_api", lambda quiet=False: api)


def test_a_headless_codex_launch_beside_an_older_turns_without_unix_sockets_is_exec(
        monkeypatch):
    """A turns with no `codex_host_refusal` runs no headless host where Python has no
    Unix sockets: such a launch is codex exec, in the words it always had."""
    no_unix_sockets(monkeypatch, older_turns=True)
    got = codex.compose(codex_values(target="headless"), ctx(**HEADLESS_CODEX, brief="b"))
    assert got.mode == "exec" and got.argv[:2] == ("codex", "exec")
    assert got.warnings == (codex.HOST_MISSING,)
    assert codex.compose(codex_values(target="terminal"),
                         ctx(**HEADLESS_CODEX)).mode == "host"


@pytest.mark.parametrize("target", ["terminal", "slot", "headless"])
@pytest.mark.parametrize("identity", ["", "coder"])
def test_beside_a_turns_with_no_reason_every_codex_launch_runs_under_the_host(
        monkeypatch, target, identity):
    """Whether or not Python has Unix sockets: a terminal, a slot or a headless launch,
    with a comms name or without, and a headless resume and fork."""
    no_unix_sockets(monkeypatch, older_turns=False)
    fields = {**HEADLESS_CODEX, "comms_headless": True, "comms_codex_resume": True}
    got = codex.compose(codex_values(target=target, identity=identity),
                        ctx(**fields, brief="b"))
    assert got.mode == "host" and got.warnings == ()
    resumed = codex.compose(codex_values(target=target, identity=identity),
                            ctx(**{**fields, "session_id": THREAD}, resume=True, brief="b"))
    assert resumed.mode == "host" and "--resume" in resumed.argv
    if not identity:
        forked = codex.compose(codex_values(target=target),
                               ctx(**fields, fork_of=THREAD, brief="b"))
        assert forked.mode == "host" and "--fork" in forked.argv


TOO_OLD = "it needs Codex 0.172.0 or later on Windows, and this one is 0.150.0"


def refusing(monkeypatch, *, extra=True):
    """turns says its Codex host can't start here, with the codex extra installed or not;
    the host then counts as absent, as turns' `codex_host_available` answers."""
    monkeypatch.setattr(presets, "codex_host_refusal", lambda: TOO_OLD)
    monkeypatch.setattr(presets, "_codex_extra_installed", lambda: extra)
    return {**HEADLESS_CODEX, "host": None}


def test_a_refused_host_refuses_a_named_codex_launch_with_turns_reason(monkeypatch):
    fields = refusing(monkeypatch)
    for target in ("terminal", "slot", "headless"):
        with pytest.raises(common.NotYet) as caught:
            codex.compose(codex_values(identity="coder", target=target),
                          ctx(**fields, brief="b"))
        assert caught.value.problem == (
            "a Codex launch with an identity runs under turns' Codex host, which can't "
            f"start here: {TOO_OLD}")
        assert caught.value.hint == codex.REFUSED_HINT
        assert "headless without an identity, which runs codex exec" in caught.value.hint


def test_a_refused_host_refuses_an_unnamed_window_while_the_extra_is_installed(
        monkeypatch):
    fields = refusing(monkeypatch)
    for target in ("terminal", "slot"):
        with pytest.raises(common.NotYet) as caught:
            codex.compose(codex_values(target=target), ctx(**fields))
        assert caught.value.problem == (
            "a Codex launch in a window runs under turns' Codex host, which can't start "
            f"here: {TOO_OLD}")
        assert caught.value.hint == (
            "run codex yourself in that folder (codex resume for an earlier session), or "
            "launch headless, which runs codex exec")


def test_an_unnamed_window_without_the_extra_still_opens_plain_codex(monkeypatch):
    fields = refusing(monkeypatch, extra=False)
    got = codex.compose(codex_values(target="terminal"), ctx(**fields))
    assert got.mode == "interactive" and got.argv[0] == "codex"
    assert any("codex extra" in w for w in got.warnings)


def test_a_refused_host_leaves_an_unnamed_headless_launch_codex_exec_with_the_reason(
        monkeypatch):
    got = codex.compose(codex_values(target="headless"),
                        ctx(**refusing(monkeypatch), brief="b"))
    assert got.mode == "exec" and got.argv[:2] == ("codex", "exec")
    assert got.warnings == (
        f"turns' Codex host can't start here: {TOO_OLD}. Launching codex exec without "
        "turns, so no steer reaches its turn",)


@pytest.mark.parametrize("rows", [{}, {"keep_warm": "on"}, {"recycle_on_expiry": "clear"}])
def test_a_refused_host_refuses_a_headless_resume_or_fork_with_the_reason(monkeypatch, rows):
    """A cache row typed beside it doesn't come first: leaving the row out wouldn't help."""
    fields = refusing(monkeypatch)
    monkeypatch.setattr(presets, "unix_sockets", lambda: False)
    with pytest.raises(common.NotYet) as caught:
        codex.compose(codex_values(target="headless", **rows),
                      ctx(**{**fields, "session_id": THREAD}, resume=True, brief="b"))
    assert (caught.value.problem, caught.value.hint) == (
        f"only turns' Codex host resumes a Codex thread, and it can't start here: {TOO_OLD}",
        "use codex resume")
    with pytest.raises(common.NotYet) as caught:
        codex.compose(codex_values(target="headless", **rows),
                      ctx(**fields, fork_of=THREAD, brief="b"))
    assert (caught.value.problem, caught.value.hint) == (
        f"only turns' Codex host forks a Codex thread, and it can't start here: {TOO_OLD}",
        "use codex fork")


def test_without_a_reason_every_codex_branch_is_as_before(monkeypatch):
    """No reason, as from a turns older than the call where Python has Unix sockets: the
    host where it is, today's words where it isn't."""
    monkeypatch.setattr(presets, "_codex_extra_installed", lambda: True)
    monkeypatch.setattr(presets, "headless_without_sockets", lambda: False)
    assert codex.compose(codex_values(target="headless"),
                         ctx(**HEADLESS_CODEX, brief="b")).mode == "host"
    got = codex.compose(codex_values(target="headless"),
                        ctx(**{**HEADLESS_CODEX, "host": None}, brief="b"))
    assert got.warnings == (codex.HOST_MISSING,)
    assert codex.compose(codex_values(target="terminal"),
                         ctx(**{**HEADLESS_CODEX, "host": None})).mode == "interactive"


def test_a_headless_codex_launch_under_the_host_needs_a_first_turn():
    with pytest.raises(common.NoBrief):
        codex.compose(codex_values(target="headless"), ctx(**HEADLESS_CODEX))


def test_the_headless_brief_on_the_argv_counts_toward_its_size_limits():
    # The first turn rides --brief, so the argv's own cap refuses one past it.
    with pytest.raises(store.TooLarge, match="argv_json"):
        codex.compose(codex_values(identity="coder", target="headless", handoff="/h.md"),
                      ctx(**HEADLESS_CODEX, handoff_text="x" * store.CAP))


# -- Codex: keep-warm and recycle on expiry ---------------------------------------------------

CACHE_ROWS = [("keep_warm", "on"), ("recycle_on_expiry", "clear"),
              ("recycle_on_expiry", "compact")]


@pytest.fixture
def sockets(monkeypatch):
    """Unix sockets for turns' Codex host on every system, Windows included."""
    from moxi_launcher import presets

    monkeypatch.setattr(presets, "unix_sockets", lambda: True)


@pytest.mark.parametrize("row, value", CACHE_ROWS)
def test_a_headless_codex_launch_under_the_host_takes_the_cache_rows(sockets, row, value):
    got = codex.compose(codex_values(target="headless", **{row: value}),
                        ctx(**HEADLESS_CODEX, brief="b"))
    assert got.mode == "host" and got.argv[-1] == "--no-window"
    assert got.values[row] == value
    named = codex.compose(codex_values(identity="coder", target="headless", **{row: value}),
                          ctx(**HEADLESS_CODEX, brief="b"))
    assert named.mode == "host" and named.argv[:3] == ("moxi", "comms", "codex")


@pytest.mark.parametrize("expiry, want", [("clear", ("exit", "clear")),
                                          ("compact", ("exit", "compact"))])
def test_a_headless_codex_host_launch_grants_what_recycle_on_expiry_names(
        sockets, monkeypatch, expiry, want):
    real, seen = common.stamps, []

    def stamps(*args, **kwargs):
        seen.append(kwargs.get("granted"))
        return real(*args, **kwargs)

    monkeypatch.setattr(common, "stamps", stamps)
    codex.compose(codex_values(target="headless", recycle_on_expiry=expiry),
                  ctx(**HEADLESS_CODEX, brief="b"))
    assert seen == [want]


@pytest.mark.parametrize("target", ["terminal", "slot"])
@pytest.mark.parametrize("row, value", CACHE_ROWS)
def test_a_codex_launch_with_a_window_refuses_the_cache_rows_naming_why(
        sockets, target, row, value):
    for values in (codex_values(target=target, **{row: value}),
                   codex_values(identity="coder", target=target, **{row: value})):
        with pytest.raises(codex.NotCarried) as caught:
            codex.compose(values, ctx(**HEADLESS_CODEX, brief="b"))
        assert caught.value.code == "not-carried" and caught.value.row == row
        assert caught.value.problem == (
            f"a Codex launch with a window can't take {row}: Codex's window doesn't show "
            "Moxi a half-typed prompt, so Moxi starts no nudge, clear or compact there")
        assert caught.value.hint == f"launch it headless, or leave {row} out"


@pytest.mark.parametrize("target, links, host", [
    ("terminal", frozenset(), None), ("headless", frozenset(), None),
    ("terminal", frozenset({"turns"}), None), ("headless", frozenset({"turns"}), None)])
@pytest.mark.parametrize("row, value", CACHE_ROWS)
def test_outside_the_codex_host_the_cache_rows_are_refused_naming_it(
        sockets, target, links, host, row, value):
    with pytest.raises(codex.NotCarried) as caught:
        codex.compose(codex_values(target=target, **{row: value}),
                      ctx(session_id=None, modules=links, host=host, brief="b"))
    assert caught.value.row == row
    assert "turns' Codex host" in caught.value.problem
    assert caught.value.hint == f"install moxi-turns with its codex extra, or leave {row} out"


@pytest.mark.parametrize("target, identity", [("headless", ""), ("headless", "coder"),
                                              ("terminal", "")])
@pytest.mark.parametrize("row, value", CACHE_ROWS)
def test_where_python_has_no_unix_sockets_the_cache_rows_are_refused(
        monkeypatch, target, identity, row, value):
    """Windows: turns' Codex host reaches its session over Unix sockets, so no Codex
    launch there can take either row, whatever its mode or target."""
    from moxi_launcher import presets

    monkeypatch.setattr(presets, "unix_sockets", lambda: False)
    with pytest.raises(codex.NotCarried) as caught:
        codex.compose(codex_values(target=target, identity=identity, **{row: value}),
                      ctx(**HEADLESS_CODEX, brief="b"))
    assert caught.value.row == row
    assert caught.value.problem == (
        f"a Codex launch can't take {row} on this system: turns' Codex host reaches its "
        "session over Unix sockets, which Python has none of here")
    assert caught.value.hint == f"leave {row} out"


@pytest.mark.parametrize("have_sockets", [True, False])
def test_the_cache_rows_off_are_taken_by_every_codex_launch(monkeypatch, have_sockets):
    from moxi_launcher import presets

    monkeypatch.setattr(presets, "unix_sockets", lambda: have_sockets)
    off = {"keep_warm": "off", "recycle_on_expiry": "off"}
    for target in ("terminal", "slot", "headless"):
        codex.compose(codex_values(target=target, **off), ctx(**HEADLESS_CODEX, brief="b"))
        codex.compose(codex_values(target=target, **off), ctx(session_id=None, brief="b"))


THREAD = "7c6d5e4f-3a2b-4c1d-9e8f-0a1b2c3d4e5f"


def test_a_codex_resume_with_an_identity_passes_the_thread_after_the_wrappers_flags():
    got = codex.compose(codex_values(identity="coder", scope="moxi", model="gpt-5",
                                     sandbox=""),
                        ctx(session_id=THREAD, resume=True,
                            modules=frozenset({"turns", "comms"}), host=HOST,
                            comms_codex=True, comms_codex_resume=True))
    assert list(got.argv) == [
        "moxi", "comms", "codex", "--name", "coder", "--scope", "moxi", "--model", "gpt-5",
        *UPDATE_OPTION, *mark_flags("--option"), "--resume", THREAD]
    assert got.mode == "host"


def test_a_codex_resume_with_an_identity_and_an_older_comms_is_not_yet():
    # The composer holds the same gate as the resume's own refusal.
    with pytest.raises(common.NotYet) as raised:
        codex.compose(codex_values(identity="coder"),
                      ctx(session_id=THREAD, resume=True,
                          modules=frozenset({"turns", "comms"}), host=HOST,
                          comms_codex=True, comms_codex_resume=False))
    assert raised.value.exit_code == 3 and raised.value.hint == "upgrade moxi-comms"
    assert "comms' Codex wrapper here can't resume a thread" in raised.value.problem


def test_codex_with_turns_but_no_host_runs_without_turns_and_says_so():
    got = codex.compose(codex_values(),
                        ctx(session_id=None, modules=frozenset({"turns"}), host=None,
                            brief="b"))
    assert got.mode == "interactive" and got.argv[0] == "codex"
    assert got.prompt is not None and got.first is None
    assert "turns' Codex host can't start here" in got.warnings[0]
    # Still a launch made with turns installed: the grant is stamped.
    assert got.env["MOXI_TURNS_COMMANDS"] == "exit"


def test_a_codex_seat_without_the_host_gets_its_posture_on_the_prompt_and_a_warning():
    got = codex.compose(codex_values(posture="go"),
                        ctx(session_id=None, brief="b", instructions="be careful"))
    assert got.prompt == "Brief from launcher, launched by ann\nstart posture: go\n\nb"
    assert any("instructions" in line for line in got.warnings)
    under_host = codex.compose(codex_values(posture="go"),
                               ctx(session_id=None, modules=frozenset({"turns"}), host=HOST,
                                   brief="b", instructions="be careful"))
    assert "start posture" not in under_host.first and not under_host.warnings


def test_a_codex_launch_has_no_system_prompt_file():
    assert codex.compose(codex_values(), ctx(session_id=None)).prompt_file is None


# -- the opening prompt ---------------------------------------------------------------------


PROMPT_CASES = [
    ("claude", {}, frozenset(), ["claude"]),
    ("claude", {"target": "headless"}, frozenset(), ["claude", "-p"]),
    ("claude", {"target": "headless", "add_dir": ["/a"], "tools": ["Bash"]},
     frozenset({"turns"}), ["claude", "-p"]),
    ("claude", {"identity": "p"}, frozenset({"comms"}),
     ["moxi", "comms", "claude", "--name", "p", "--session-id", SID, "--"]),
    ("codex", {}, frozenset(), ["codex"]),
    ("codex", {"target": "headless", "add_dir": ["/a"]}, frozenset({"turns"}),
     ["codex", "exec"]),
]


@pytest.mark.parametrize("harness, values, links, command", PROMPT_CASES)
def test_the_opening_prompt_comes_before_every_flag(harness, values, links, command):
    values = {"harness": harness, "cwd": "/work",
              "extra_flags": ["--verbose"] if harness == "claude" else ["--json"],
              "mcp_config": ["/m.json"] if harness == "claude" else [], **values}
    got = compose.compose(values, ctx(modules=links, brief="-p --not-a-flag",
                                      session_id=SID if harness == "claude" else None))
    assert list(got.argv[:len(command) + 1]) == [*command, got.prompt]
    assert got.prompt.startswith("Brief from launcher")
    assert got.prompt not in got.argv[len(command) + 1:]


def test_the_first_turn_text_is_the_first_turns_own_with_the_posture_second():
    from moxi_launcher import first

    assert common.first_turn("ann") is None
    for kwargs in ({"brief": "go"},
                   {"brief": "then this", "handoff": "/h/2026-10-30-lead.md",
                    "handoff_text": "state of play\n"}):
        assert common.first_turn("ann", **kwargs) == first.text(by="ann", **kwargs)
    assert common.first_turn("ann", brief="go", posture="operator") == (
        "Brief from launcher, launched by ann\nstart posture: operator\n\ngo")


def test_a_direct_first_turn_is_prepared_and_a_delivered_one_is_not(tmp_path):
    named = tmp_path / "notes.md"
    named.write_text("private")
    values = claude_values(cwd=str(tmp_path), target="headless")
    direct = claude.compose(values, ctx(brief=f"read @{named}"))
    assert direct.brief == f"read @{named}"
    assert direct.prompt.endswith(f"read `@{named}`")

    values = claude_values(cwd=str(tmp_path), target="slot")
    delivered = claude.compose(
        values,
        ctx(brief=f"read @{named}", modules=frozenset({"turns"})),
    )
    assert delivered.prompt is None
    assert delivered.first.endswith(f"read @{named}")


def test_a_handoff_alone_owes_a_first_turn():
    got = claude.compose(claude_values(handoff="/h/x.md"),
                         ctx(handoff_text="notes", modules=frozenset({"turns"})))
    assert got.first == "Handoff from launcher, launched by ann: /h/x.md\n\nnotes"


# -- the identity block and the system prompt file -----------------------------------------


def test_the_identity_block_shows_only_lines_with_values():
    assert common.identity_block(cwd="/work") == f"{common.HEADER}\nproject cwd:   /work"
    full = common.identity_block(cwd="/work", project_key="moxi", identity="planner",
                                 scope="moxi", handoff_dir="/h", agent_role="reviewer")
    assert full.splitlines()[1:] == [
        "project cwd:   /work", "project key:   moxi", "identity:      planner@moxi",
        "handoff dir:   /h", "agent role:    reviewer"]


def test_the_launch_lines_hold_the_session_id_then_the_posture():
    assert common.launch_lines(session_id=SID, posture="with:lead").splitlines() == [
        common.LAUNCH_HEADER, f"session id:    {SID}", "start posture: with:lead"]
    assert common.launch_lines(session_id=SID, posture="") == (
        f"{common.LAUNCH_HEADER}\nsession id:    {SID}")
    assert common.launch_lines(session_id=None, posture="") == ""


def test_the_claude_prompt_file_holds_the_block_the_instructions_then_the_launch():
    got = claude.compose(
        claude_values(identity="planner", scope="moxi", posture="go", agent="reviewer"),
        ctx(modules=frozenset({"comms"}), project_key="moxi", handoff_dir="/h",
            role_found=False, instructions="\nYou plan.\n"))
    assert got.prompt_file.path == PF
    assert got.prompt_file.text == "\n".join([
        common.HEADER, "project cwd:   /work", "project key:   moxi",
        "identity:      planner@moxi", "handoff dir:   /h",
        "agent role:    reviewer, requested, did not resolve", "",
        "You plan.", "",
        common.LAUNCH_HEADER, f"session id:    {SID}", "start posture: go"])
    # Neither the block nor the instructions is on the argv.
    assert not any("You plan." in word or common.HEADER in word for word in got.argv)


def test_the_session_id_reads_back_from_the_prompt_file_by_its_label():
    text = claude.compose(claude_values(), ctx(instructions="You plan.")).prompt_file.text
    found = [line.removeprefix("session id:").strip() for line in text.splitlines()
             if line.startswith("session id:")]
    assert found == [SID]


def test_two_launches_of_one_seat_share_their_prompt_file_up_to_the_launch_lines():
    # A harness's prompt cache reuses a prefix only while every byte matches, so what
    # changes from launch to launch closes the file.
    seat = claude_values(identity="planner", scope="moxi", posture="go", keep_warm="on")
    seat_ctx = {"modules": frozenset({"comms"}), "project_key": "moxi",
                "handoff_dir": "/h", "instructions": "You plan.\n" * 50}
    one = claude.compose(seat, ctx(**seat_ctx)).prompt_file.text
    two = claude.compose(seat, ctx(**seat_ctx, request_id="r2",
                                   session_id="0e1d2c3b-4a59-4687-9a0b-c1d2e3f40516",
                                   posture="relaunched (handoff: /h/one.md)",
                                   relaunched=True)).prompt_file.text
    assert one != two
    tail = one.index(common.LAUNCH_HEADER)
    assert two.index(common.LAUNCH_HEADER) == tail and one[:tail] == two[:tail]
    assert one[:tail].endswith("You plan.\n\n")


def test_a_stable_prefix_moves_launch_facts_into_the_first_turn():
    got = claude.compose(
        claude_values(target="headless", posture="go"),
        ctx(brief="Check it.", stable_prefix=True))
    assert "project cwd:" not in got.prompt_file.text
    assert "session id:" not in got.prompt_file.text
    assert "start posture:" not in got.prompt_file.text
    assert "project cwd:   /work" in got.prompt
    assert f"session id:    {SID}" in got.prompt
    assert "start posture: go" in got.prompt


def _pool(identity: str, **fields):
    """A headless Claude launch under the comms name `identity`, composed as the queue
    composes one."""
    return claude.compose(
        claude_values(identity=identity, target="headless", posture="go"),
        ctx(modules=frozenset({"comms"}), comms_headless=True, brief="Check it.",
            **fields))


def _brief_of(got) -> str:
    return got.argv[got.argv.index("--brief") + 1]


def test_a_stable_prefix_keeps_the_pool_name_out_of_the_system_prompt():
    one = _pool("pool-helper", stable_prefix=True)
    two = _pool("pool-worker-2", stable_prefix=True)
    assert one.prompt_file.text == two.prompt_file.text
    for got, name in ((one, "pool-helper"), (two, "pool-worker-2")):
        assert name not in got.prompt_file.text
        assert "identity:" not in got.prompt_file.text
        assert f"identity:      {name}" in _brief_of(got)
        assert "forked from:" not in _brief_of(got)


def test_without_a_stable_prefix_the_system_prompt_keeps_the_name():
    got = _pool("pool-helper")
    assert "identity:      pool-helper" in got.prompt_file.text
    assert "identity:" not in _brief_of(got)


def test_a_scoped_name_shows_with_its_scope_in_the_first_turn():
    got = claude.compose(
        claude_values(identity="planner", scope="moxi", target="headless"),
        ctx(modules=frozenset({"comms"}), comms_headless=True, brief="b",
            stable_prefix=True))
    assert "identity:      planner@moxi" in _brief_of(got)
    assert "moxi" not in got.prompt_file.text.replace("project key", "")


def test_a_shown_comms_name_comes_from_identity_shown(monkeypatch):
    # Brackets are what identity.shown returns here. A second spelling of
    # name@scope cannot satisfy this, and a missing name stays absent.
    from moxi_launcher import api, identity

    real = identity.shown

    def marked(name, scope):
        return f"[{real(name, scope)}]"

    monkeypatch.setattr(identity, "shown", marked)
    assert not hasattr(common, "shown_identity")
    assert "shown_identity" not in common.__all__

    block = common.identity_block(cwd="/work", identity="planner", scope="moxi")
    assert "identity:      [planner@moxi]" in block
    bare = common.identity_block(cwd="/work", identity="planner")
    assert "identity:      [planner]" in bare
    carried = common.identity_block(cwd="/work", identity="planner@moxi", scope="other")
    assert "identity:      [planner@moxi]" in carried
    assert "identity:" not in common.identity_block(cwd="/work")

    got = claude.compose(
        claude_values(identity="planner", scope="moxi", target="headless"),
        ctx(modules=frozenset({"comms"}), comms_headless=True, brief="b",
            stable_prefix=True))
    assert "identity:      [planner@moxi]" in _brief_of(got)

    assert api._parent_name(SimpleNamespace(identity="planner", scope="moxi")) == (
        "[planner@moxi]")
    assert api._parent_name(None) is None
    assert api._parent_name(SimpleNamespace(identity=None, scope="moxi")) is None
    assert api._parent_name(SimpleNamespace(identity="", scope="moxi")) is None

    row = SimpleNamespace(identity="planner", scope="moxi", values={})
    replayed = compose._replay(SimpleNamespace(replay=True, fork_of="base-session", row=row))
    assert replayed["fork_of_name"] == "[planner@moxi]"
    nameless = SimpleNamespace(identity=None, scope=None, values={})
    missed = compose._replay(
        SimpleNamespace(replay=True, fork_of="base-session", row=nameless))
    assert missed["fork_of_name"] is None
    blank = compose._replay(SimpleNamespace(
        replay=True, fork_of="base-session",
        row=SimpleNamespace(identity="", scope="moxi", values={})))
    assert blank["fork_of_name"] is None


BASE_SID = "0d9e8f7a-6b5c-4d3e-9f2a-1b0c9d8e7f6a"


def test_a_fork_under_another_name_disowns_the_bases_session_and_name():
    got = _pool("pool-worker-2", stable_prefix=True, fork_of=BASE_SID,
                fork_of_name="pool-helper")
    brief = _brief_of(got)
    assert "identity:      pool-worker-2\nforked from:   " in brief
    assert (f"forked from:   session {BASE_SID}, which ran as pool-helper; any THIS LAUNCH "
            f"block, comms name, roster or recent-sessions list written for {BASE_SID} or "
            "pool-helper is that session's, not yours") in brief
    at = got.argv.index("--")
    assert got.argv[got.argv.index("--name") + 1] == "pool-worker-2"
    # The base's name is in the argv only inside the first turn's forked-from line.
    assert [w for w in got.argv if "pool-helper" in w] == [brief]
    assert brief.count("pool-helper") == 2
    assert "pool-helper" not in " ".join(got.argv[at + 1:])
    assert "pool-helper" not in got.prompt_file.text
    assert not any("pool-helper" in f"{k}={v}" for k, v in got.env.items())


@pytest.mark.parametrize("base_name", ["pool-helper", None])
def test_a_fork_under_the_bases_name_or_of_a_nameless_base_disowns_the_session_only(
        base_name):
    got = _pool("pool-helper", stable_prefix=True, fork_of=BASE_SID,
                fork_of_name=base_name)
    assert (f"forked from:   session {BASE_SID}; any THIS LAUNCH block or recent-sessions "
            f"list written for {BASE_SID} is that session's, not yours") in _brief_of(got)
    assert "which ran as" not in _brief_of(got)


def test_a_fork_without_a_stable_prefix_composes_as_before():
    got = _pool("pool-worker-2", fork_of=BASE_SID, fork_of_name="pool-helper")
    plain = _pool("pool-worker-2", fork_of=BASE_SID)
    assert got.argv == plain.argv and got.prompt_file.text == plain.prompt_file.text
    assert "forked from:" not in _brief_of(got) + got.prompt_file.text
    assert "identity:      pool-worker-2" in got.prompt_file.text


def test_the_codex_listener_loads_no_composer_until_it_holds_a_launch():
    # turns imports the listener at the first start of every session, Claude's too, so
    # its import leaves the composer and the presets for the launch it holds.
    import subprocess
    import sys

    code = ("import sys, moxi_launcher.listen_codex; "
            "print(sorted(m for m in sys.modules if m.startswith('moxi_launcher.')))")
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                          check=True)
    assert done.stdout.strip() == "['moxi_launcher.listen_codex', 'moxi_launcher.listeners']"


def test_write_prompt_is_private(tmp_path):
    import os
    import stat

    target = tmp_path / "runs" / "r1.prompt.md"
    common.write_prompt(common.PromptFile(str(target), "block"))
    assert target.read_text() == "block"
    if os.name != "nt":
        assert stat.S_IMODE(target.stat().st_mode) == 0o600
        assert stat.S_IMODE(target.parent.stat().st_mode) == 0o700


# -- what a launch records -----------------------------------------------------------------


def test_the_recorded_values_carry_the_mode_and_what_was_not_applied():
    got = codex.compose(codex_values(target="headless", off_posture=True),
                        ctx(session_id=None, brief="b"))
    assert got.values["mode"] == "exec"
    assert got.values["not_applied"] == ["approval", "access_mode"]
    assert got.values["off_posture"] is True and got.values["sandbox"] == "workspace-write"
    # Rows the launcher owns are not values a user set.
    assert not {"model_auto_compact_token_limit", "model_context_window", "skip_git_check",
                "update_check"} & set(got.values)
    host = codex.compose(codex_values(),
                         ctx(session_id=None, modules=frozenset({"turns"}), host=HOST))
    assert host.values["mode"] == "host"
    assert claude.compose(claude_values(), ctx()).values["mode"] == "interactive"
    assert "session_id" not in claude.compose(claude_values(), ctx()).values


def test_the_dispatcher_picks_the_harness():
    assert compose.compose(claude_values(), ctx()).harness == "claude"
    assert compose.compose(codex_values(), ctx(session_id=None)).harness == "codex"
    with pytest.raises(ValueError):
        compose.compose({"harness": "kilo", "cwd": "/work"}, ctx())
